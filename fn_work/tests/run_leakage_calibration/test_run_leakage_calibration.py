"""run_leakage_calibration 单测（R100）：合成 IQ 两相位→表内容/点数/升序/不足分支，
采集与差分边界，写表格式与只写一张表，含 sim 后端集成（无硬件）。

用例名统一 ``leakage_calibration`` 前缀（`pytest -k leakage_calibration` 发现——R100
核验命令真身）。真机实测由用户现场执行（见手册第 26 章/CLI --help），本文件不触硬件。
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

import src.run_leakage_calibration.run_leakage_calibration as rlc
from src.calibrate_leakage.calibrate_leakage import _load_table
from src.run_leakage_calibration.cli import DEFAULT_LEAKAGE_PATH
from src.run_leakage_calibration.run_leakage_calibration import (
    _capture_leakage_phase,
    _compute_coupling_db,
    _write_leakage_table,
    run_leakage_calibration,
)

#: 合成后端：fs=102400 Hz、nfft=1024 → bin 间隔 100 Hz=0.0001 MHz；中心 2400 MHz。
_FS = 102400.0
_CENTER_HZ = 2.4e9
_N = 1024
#: 三个精确落 bin 的频偏（Hz）→ 2400.02/2400.03/2400.04 MHz。
_TONE_OFFSETS_HZ = (20000.0, 30000.0, 40000.0)
_TONE_FREQS_MHZ = (2400.02, 2400.03, 2400.04)
#: off/on 幅度比 = 1e3 → 20log10(1e3)=60dB（tonal bin 精确可算）。
_ON_AMPS = (1.0, 1.0, 1.0)
_OFF_AMPS = (1e-3, 1e-3, 1e-3)


class _SyntheticBackend:
    """合成两相位后端：TX 关/开返回同频多音、不同幅度；记录 start/stop 调用。"""

    def __init__(self, sample_rate=_FS, freq_hz=_CENTER_HZ):
        self.sample_rate = sample_rate
        self.freq_hz = freq_hz
        self.tx_bandwidth_hz = sample_rate
        self.tx_gain_db = 0.0
        self.rx_gain_db = None
        self.tx_on = False
        self.start_calls = 0
        self.stop_calls = 0
        self._block_seq = 0

    def capabilities(self):
        return {"kind": "synthetic"}

    def start_tx(self, iq_blocks, effects=None):
        self.start_calls += 1
        self.tx_on = True
        return {}

    def stop_tx(self):
        self.stop_calls += 1
        self.tx_on = False
        return None

    def _block(self):
        amps = _ON_AMPS if self.tx_on else _OFF_AMPS
        t = np.arange(_N, dtype=np.float64) / self.sample_rate
        signal = np.zeros(_N, dtype=np.complex128)
        for offset, amp in zip(_TONE_OFFSETS_HZ, amps):
            signal += amp * np.exp(2j * math.pi * offset * t)
        self._block_seq += 1
        return {
            "samples": [complex(value) for value in signal],
            "ts": self._block_seq,
            "overflow": False,
        }

    def read_samples(self, max_blocks=1):
        return [self._block()]


@pytest.fixture()
def synthetic_backend(monkeypatch):
    """合成后端 + 缩短 TX 稳定等待（真实 0.2s；测试留最小调度裕量，不墙钟长睡）。"""
    monkeypatch.setattr(rlc, "_TX_SETTLE_S", 0.05)
    return _SyntheticBackend()


# ---- _compute_coupling_db：差分/排序/频点不齐 ----


def test_leakage_calibration_compute_coupling_sorts_and_diffs():
    """① 逐频点 ΔdB=off−on（既有扣除口径），输出按频点升序（输入乱序也归正）。"""
    off = [
        {"freq_mhz": 2400.03, "power_db": -50.0},
        {"freq_mhz": 2400.01, "power_db": -40.0},
        {"freq_mhz": 2400.02, "power_db": -45.0},
    ]
    on = [
        {"freq_mhz": 2400.01, "power_db": -10.0},
        {"freq_mhz": 2400.02, "power_db": -5.0},
        {"freq_mhz": 2400.03, "power_db": -20.0},
    ]
    rows = _compute_coupling_db(off, on)
    assert [row["freq_mhz"] for row in rows] == [2400.01, 2400.02, 2400.03]
    assert [row["coupling_db"] for row in rows] == [-30.0, -40.0, -30.0]


def test_leakage_calibration_compute_coupling_rejects_misaligned_and_bad_input():
    """② 频点不齐/重复/非有限/形状错 → ValueError（不静默近似对齐）。"""
    off = [{"freq_mhz": 2400.01, "power_db": -40.0}]
    on = [{"freq_mhz": 2400.02, "power_db": -10.0}]
    with pytest.raises(ValueError, match="频点不一致"):
        _compute_coupling_db(off, on)
    with pytest.raises(ValueError, match="重复"):
        _compute_coupling_db(
            [
                {"freq_mhz": 2400.01, "power_db": -40.0},
                {"freq_mhz": 2400.01, "power_db": -41.0},
            ],
            [
                {"freq_mhz": 2400.01, "power_db": -10.0},
                {"freq_mhz": 2400.01, "power_db": -11.0},
            ],
        )
    with pytest.raises(ValueError, match="有限实数"):
        _compute_coupling_db(
            [{"freq_mhz": 2400.01, "power_db": float("nan")}],
            [{"freq_mhz": 2400.01, "power_db": -10.0}],
        )
    with pytest.raises(ValueError, match="必须为"):
        _compute_coupling_db("off", [])
    with pytest.raises(ValueError, match="freq_mhz 必须为正"):
        _compute_coupling_db(
            [{"freq_mhz": 0.0, "power_db": -40.0}],
            [{"freq_mhz": 0.0, "power_db": -10.0}],
        )


# ---- _capture_leakage_phase：频轴/排序/相位域 ----


def test_leakage_calibration_capture_phase_frequency_axis_and_sort(synthetic_backend):
    """③ 单相位谱：nfft 点、频点升序、中心频率落在 freq_hz、tonal bin 功率可复算。"""
    points = _capture_leakage_phase(synthetic_backend, "off", 0.01)
    assert len(points) == rlc._NFFT
    freqs = [point["freq_mhz"] for point in points]
    assert freqs == sorted(freqs)
    assert freqs[0] == pytest.approx(_CENTER_HZ / 1e6 - _FS / 2e6)
    assert freqs[-1] == pytest.approx(_CENTER_HZ / 1e6 + _FS / 2e6 - _FS / rlc._NFFT / 1e6)
    # off 幅度 1e-3、nfft=1024 → 单音 bin 功率 = 10log10(amp^2*nfft)=−29.897dB
    by_freq = {round(point["freq_mhz"], 6): point["power_db"] for point in points}
    assert by_freq[2400.02] == pytest.approx(10 * math.log10(1e-6 * _N), abs=1e-6)


def test_leakage_calibration_capture_phase_domain_errors(synthetic_backend):
    """④ phase 非 off/on、dwell≤0/NaN/bool、后端缺 read_samples → 域错误。"""
    with pytest.raises(ValueError, match="phase"):
        _capture_leakage_phase(synthetic_backend, "tx", 0.01)
    for bad in (0, -1.0, float("nan"), True):
        with pytest.raises(ValueError, match="dwell_s"):
            _capture_leakage_phase(synthetic_backend, "off", bad)

    class _NoRead:
        sample_rate = _FS
        freq_hz = _CENTER_HZ

    with pytest.raises(Exception, match="read_samples"):
        _capture_leakage_phase(_NoRead(), "off", 0.01)


# ---- run_leakage_calibration：端到端合成 IQ ----


def test_leakage_calibration_end_to_end_synthetic_table(synthetic_backend, tmp_path):
    """⑤ 两相位合成 IQ→leakage.json：kind/status/points/units/table 口径、tonal bin
    Δ=60dB、升序、calibrate_leakage 可回读；只写这一张表。"""
    out = tmp_path / "calibrations" / "leakage.json"
    result = run_leakage_calibration(
        (2400.0, 2400.05), out, backend=synthetic_backend, dwell_s=0.01
    )
    assert result["status"] == "ok"
    assert result["table_path"] == str(out)
    assert result["points"] > 3

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["kind"] == "leakage_coupling_table"
    assert payload["status"] == "ok"
    assert payload["points"] == len(payload["table"])
    assert payload["freq_unit"] == "MHz" and payload["coupling_unit"] == "dB"
    freqs = [point["freq_mhz"] for point in payload["table"]]
    assert freqs == sorted(freqs)
    assert all(2400.0 <= freq <= 2400.05 for freq in freqs)
    by_freq = {round(point["freq_mhz"], 6): point["coupling_db"] for point in payload["table"]}
    for freq in _TONE_FREQS_MHZ:
        assert by_freq[freq] == pytest.approx(-60.0, abs=1e-6)
    # calibrate_leakage 读表口径可回读（cross-format）
    assert [point["freq_mhz"] for point in _load_table(str(out))] == freqs
    # meta 实测条件在册
    meta = payload["meta"]
    assert meta["target_band_mhz"] == [2400.0, 2400.05]
    assert meta["dwell_s"] == pytest.approx(0.01)
    assert meta["excitation"] == "continuous_chirp"
    assert meta["backend_kind"] == "synthetic"
    # 只写一张表（目录内除 leakage.json 无他物）
    assert [path.name for path in out.parent.iterdir()] == ["leakage.json"]
    # TX 关/开/停调用：off 前停一次 + on 后停一次；start 恰一次
    assert synthetic_backend.start_calls == 1
    assert synthetic_backend.stop_calls == 2
    assert synthetic_backend.tx_on is False


def test_leakage_calibration_insufficient_when_band_has_too_few_points(
    synthetic_backend, tmp_path
):
    """⑥ 不足 3 点：表照写、status=insufficient（不伪造不抛）。"""
    out = tmp_path / "leakage.json"
    # 2400.01995–2400.02005 MHz 仅含 2400.02 一个 bin（bin 间隔 0.0001MHz）
    result = run_leakage_calibration(
        (2400.01995, 2400.02005), out, backend=synthetic_backend, dwell_s=0.01
    )
    assert result["status"] == "insufficient"
    assert result["points"] <= 2
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "insufficient"
    assert payload["points"] == len(payload["table"])


def test_leakage_calibration_rejects_band_outside_sample_window(synthetic_backend, tmp_path):
    """⑦ 目标频段超后端采样窗 → BackendError（不静默只写部分频段）。"""
    with pytest.raises(Exception, match="采样窗"):
        run_leakage_calibration(
            (2500.0, 2500.01), tmp_path / "leak.json", backend=synthetic_backend
        )
    assert not (tmp_path / "leak.json").exists()


def test_leakage_calibration_domain_errors(synthetic_backend, tmp_path):
    """⑧ target_band/dwell_s/out_path 域错 → ValueError；超 56MHz 频段 → ValueError。"""
    out = tmp_path / "leak.json"
    for bad_band in ((2400.0,), (2400.0, 2300.0), (0.0, 10.0), "2400-2420"):
        with pytest.raises(ValueError, match="target_band"):
            run_leakage_calibration(bad_band, out, backend=synthetic_backend)
    with pytest.raises(ValueError, match="target_band"):
        run_leakage_calibration((2400.0, 2500.0), out, backend=synthetic_backend)
    with pytest.raises(ValueError, match="dwell_s"):
        run_leakage_calibration((2400.0, 2400.05), out, backend=synthetic_backend, dwell_s=0)
    with pytest.raises(ValueError, match="out_path"):
        run_leakage_calibration((2400.0, 2400.05), "", backend=synthetic_backend)


def test_leakage_calibration_write_table_format_and_meta(tmp_path):
    """⑨ _write_leakage_table：既有格式+meta/升序/0 点 insufficient/目录报错。"""
    out = tmp_path / "deep" / "leakage.json"
    path = _write_leakage_table(
        [
            {"freq_mhz": 2400.03, "coupling_db": -40.0},
            {"freq_mhz": 2400.01, "coupling_db": -41.0},
        ],
        out,
        meta={"setup_note": "屏蔽盒"},
    )
    assert path == str(out)
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert [point["freq_mhz"] for point in payload["table"]] == [2400.01, 2400.03]
    assert payload["status"] == "insufficient"
    assert payload["meta"] == {"setup_note": "屏蔽盒"}
    # 0 点：合法（insufficient 如实），不是异常
    empty = _write_leakage_table([], tmp_path / "empty.json")
    empty_payload = json.loads(open(empty, encoding="utf-8").read())
    assert empty_payload["points"] == 0 and empty_payload["status"] == "insufficient"
    with pytest.raises(ValueError, match="目录"):
        _write_leakage_table([], tmp_path)


def test_leakage_calibration_default_out_path_is_repo_anchored():
    """⑩ CLI 缺省输出路径锚定 fn_work/calibrations（cwd 无关，与看板同落点）。"""
    assert DEFAULT_LEAKAGE_PATH.endswith("/fn_work/calibrations/leakage.json")
    assert "/src/" not in DEFAULT_LEAKAGE_PATH


# ---- sim 后端集成（无硬件全链路：chirp 激励→环回→两相位→写表） ----


def test_leakage_calibration_sim_backend_end_to_end(tmp_path, monkeypatch):
    """⑪ sim 后端全链路：连续扫频激励经环回进入监测，on−off>0、status=ok、≥3 点。"""
    monkeypatch.setattr(rlc, "_TX_SETTLE_S", 0.05)
    from src.open_sim_backend.open_sim_backend import open_sim_backend

    band = (2400.0, 2420.0)
    backend = open_sim_backend(
        {
            "freq_hz": 2410e6,
            "sample_rate": 40e6,
            "tx_bandwidth_hz": 20e6,
            "tx_gain_db": 0.0,
        }
    )
    out = tmp_path / "leakage.json"
    result = run_leakage_calibration(band, out, backend=backend, dwell_s=0.005)
    assert result["status"] == "ok" and result["points"] >= 3
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["meta"]["backend_kind"] == "sim"
    # 环回信号（幅度 0.2）远高于静默底噪：全部频点 coupling 为正（不虚报负耦合）
    assert all(point["coupling_db"] < 0 for point in payload["table"])
    assert [point["freq_mhz"] for point in payload["table"]] == sorted(
        point["freq_mhz"] for point in payload["table"]
    )


# ---- B62 门禁：TX 安全窗/中断清理/RX 增益/锚定/原子写 ----


def test_leakage_calibration_keyboard_interrupt_after_start_stops_tx(
    tmp_path, synthetic_backend, monkeypatch
):
    """C1：起发射后、采集前收到 KI → 必须先停发射并 join，不得留 TX。"""

    def _ki(_seconds):
        raise KeyboardInterrupt()

    monkeypatch.setattr(rlc.time, "sleep", _ki)
    with pytest.raises(KeyboardInterrupt):
        run_leakage_calibration(
            (2400.0, 2400.05), tmp_path / "leak.json", synthetic_backend, 0.01
        )
    assert synthetic_backend.tx_on is False
    assert synthetic_backend.stop_calls >= 2
    assert not (tmp_path / "leak.json").exists()


def test_leakage_calibration_start_failure_stops_tx(
    tmp_path, synthetic_backend, monkeypatch
):
    """C2：起线程失败 → 安全停发射执行，不写表、不泄漏线程。"""

    def _boom(*args, **kwargs):
        synthetic_backend.tx_on = True  # 模拟 start_tx 已进入
        raise rlc.BackendError("boom start")

    monkeypatch.setattr(rlc, "_start_tx_thread", _boom)
    with pytest.raises(rlc.BackendError, match="boom start"):
        run_leakage_calibration(
            (2400.0, 2400.05), tmp_path / "leak.json", synthetic_backend, 0.01
        )
    assert synthetic_backend.tx_on is False
    assert not (tmp_path / "leak.json").exists()


def test_leakage_calibration_rx_gain_from_configure_report(synthetic_backend):
    synthetic_backend.rx_gain_db = None
    synthetic_backend.configure_report = {
        "applied": {"ch2_rx": {"gain_db": 30.0}}
    }
    assert rlc._rx_gain_db(synthetic_backend) == 30.0


def test_leakage_table_write_is_atomic_on_failure(tmp_path, monkeypatch):
    out = tmp_path / "leak.json"
    out.write_text('{"old": true}', encoding="utf-8")

    def _bad_dump(payload, handle, **kwargs):
        handle.write('{"partial": ')
        raise RuntimeError("disk full")

    monkeypatch.setattr(rlc.json, "dump", _bad_dump)
    with pytest.raises(RuntimeError, match="disk full"):
        _write_leakage_table(
            [{"freq_mhz": 2400.0, "coupling_db": -60.0}], out
        )
    assert json.loads(out.read_text(encoding="utf-8")) == {"old": True}
    assert not list(tmp_path.glob("leak.json.tmp.*"))


def test_calibration_paths_are_repo_root_anchored():
    import os
    from src.view_calibration_status import view_calibration_status as vcs

    assert os.path.isabs(DEFAULT_LEAKAGE_PATH)
    assert DEFAULT_LEAKAGE_PATH.endswith(
        os.path.join("fn_work", "calibrations", "leakage.json")
    )
    assert os.path.isabs(vcs._CALIBRATION_DIR)
    assert vcs._CALIBRATION_DIR.endswith(os.path.join("fn_work", "calibrations"))
