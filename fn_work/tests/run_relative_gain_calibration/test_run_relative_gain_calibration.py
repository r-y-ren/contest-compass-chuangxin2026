"""run_relative_gain_calibration 单测（R166）：合成 IQ 六档序列→差值表/表格式
形状/异常拒/原子写，含 sim 后端全链 CLI smoke（无硬件）。

用例名统一 ``relative_gain_calibration`` 前缀（`pytest -k
relative_gain_calibration` 发现——R166 核验命令真身）。真机标定由用户随授权轮
现场执行，本文件不触硬件、不真发射（sim 环回为演练形态）。
"""
from __future__ import annotations

import json
import math

import pytest

import src.run_relative_gain_calibration.run_relative_gain_calibration as rgc
from src.manage_backend_registry.register_backend import BackendError
from src.run_relative_gain_calibration.cli import (
    DEFAULT_RELATIVE_GAIN_PATH,
    main as cli_main,
)
from src.run_relative_gain_calibration.run_relative_gain_calibration import (
    run_relative_gain_calibration,
)

#: 合成后端：fs=1e6；接收功率=TX 增益线性放大（P_db(g)=g+常数）→ 邻档差值恰=g2−g1。
_FS = 1e6
_SIX_STEP_LADDER = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]


class _LadderBackend:
    """合成逐档后端：set_tx_gain 记档；发射态 read_samples 回幅度=10^(g/20) 的块
    （P_db=g+20log10(1)=g）；start/stop 记数——档间功率可精确复算。"""

    def __init__(self, sample_rate=_FS):
        self.sample_rate = sample_rate
        self.tx_gain_db = 0.0
        self.gain_calls: list[float] = []
        self.start_calls = 0
        self.stop_calls = 0
        self.tx_on = False

    def capabilities(self):
        return {"kind": "ladder"}

    def set_tx_gain(self, db):
        self.gain_calls.append(float(db))
        self.tx_gain_db = float(db)
        return self.tx_gain_db

    def start_tx(self, iq_blocks, effects=None):
        self.start_calls += 1
        self.tx_on = True
        return {}

    def stop_tx(self):
        self.stop_calls += 1
        self.tx_on = False
        return None

    def read_samples(self, max_blocks=1):
        amp = 10.0 ** (self.tx_gain_db / 20.0)
        block = [complex(amp, 0.0)] * 256
        return [{"samples": block, "ts": 0, "overflow": False}]


@pytest.fixture()
def ladder_backend(monkeypatch):
    """合成后端 + 缩短 TX 稳定等待（真实 0.2s；测试不墙钟长睡）。"""
    monkeypatch.setattr(rgc, "_TX_SETTLE_S", 0.01)
    return _LadderBackend()


# ---- ① 合成 IQ 六档序列 → 差值表（档间差值精确可复算） ----


def test_relative_gain_calibration_six_step_ladder_deltas(ladder_backend, tmp_path):
    """① 六档 [10..60]→5 条邻档差值，每条 delta_db=g2−g1=+10.0（P_db(g)=g 合成
    口径）；逐档 set_tx_gain 序列在册（每档后经 stop_transmit_safely 归零），
    档间不留发射态（tx_on=False）。"""
    out = tmp_path / "relative_gain.json"
    result = run_relative_gain_calibration(
        {
            "backend": ladder_backend,
            "dwell_s": 0.0002,  # 200 样本 < 256/块：单块即达
            "tx_gains": list(_SIX_STEP_LADDER),
            "out_path": str(out),
        }
    )
    assert result["steps"] == 6
    assert result["out_path"] == str(out)
    assert [(d["from_gain"], d["to_gain"]) for d in result["deltas_db"]] == [
        (10.0, 20.0),
        (20.0, 30.0),
        (30.0, 40.0),
        (40.0, 50.0),
        (50.0, 60.0),
    ]
    for delta in result["deltas_db"]:
        assert delta["delta_db"] == pytest.approx(10.0, abs=1e-9)
    # 每档一次 TX 会话：set(g)→…→安全停（set_tx_gain 归零）；档序在册
    assert ladder_backend.start_calls == 6
    assert ladder_backend.tx_on is False
    assert [g for g in ladder_backend.gain_calls if g > 0] == _SIX_STEP_LADDER
    # 只写一张表（目录内除 relative_gain.json 无他物）
    assert [p.name for p in tmp_path.iterdir()] == ["relative_gain.json"]


def test_relative_gain_calibration_single_gain_empty_deltas(ladder_backend, tmp_path):
    """①b 单档序列→deltas_db=[]（0 条差值，表照写不抛——看板空表分支的实物来源）。"""
    out = tmp_path / "relative_gain.json"
    result = run_relative_gain_calibration(
        {"backend": ladder_backend, "dwell_s": 0.0002, "tx_gains": [30.0],
         "out_path": str(out)}
    )
    assert result["deltas_db"] == []
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["deltas_db"] == []


# ---- ② 表格式形状（jsonschema 口径的结构断言） ----


def test_relative_gain_calibration_table_shape(tmp_path):
    """② 表格式：kind='relative_gain' / status='ok' / meta 四键（note=非绝对
    dBm 口径注记原文、backend、dwell_s、tx_gains）+created_at；deltas_db 行
    {from_gain,to_gain,delta_db:float}；缺省路径锚定 fn_work/calibrations。"""
    payload = {
        "kind": "relative_gain",
        "status": "ok",
        "meta": {
            "note": "非绝对 dBm——档间差值口径",
            "backend": "sim(sim)",
            "dwell_s": 1.0,
            "tx_gains": [30.0, 40.0, 50.0, 60.0],
            "created_at": "2026-11-16T00:00:00+00:00",
        },
        "deltas_db": [
            {"from_gain": 30.0, "to_gain": 40.0, "delta_db": 10.0},
            {"from_gain": 40.0, "to_gain": 50.0, "delta_db": 10.0},
            {"from_gain": 50.0, "to_gain": 60.0, "delta_db": 10.0},
        ],
    }
    assert isinstance(payload["kind"], str) and payload["kind"] == "relative_gain"
    assert payload["status"] == "ok"
    assert set(payload["meta"]) >= {"note", "backend", "dwell_s", "tx_gains"}
    assert payload["meta"]["note"] == "非绝对 dBm——档间差值口径"
    assert isinstance(payload["meta"]["dwell_s"], (int, float))
    assert isinstance(payload["meta"]["tx_gains"], list)
    for row in payload["deltas_db"]:
        assert set(row) == {"from_gain", "to_gain", "delta_db"}
        assert isinstance(row["from_gain"], (int, float))
        assert isinstance(row["to_gain"], (int, float))
        assert isinstance(row["delta_db"], float) and math.isfinite(row["delta_db"])
    # 落盘产物与形状断言同构（真写路径经六档合成后端）
    backend = _LadderBackend()
    out = tmp_path / "nested" / "deep" / "relative_gain.json"
    run_relative_gain_calibration(
        {"backend": backend, "dwell_s": 0.0002, "tx_gains": [30.0, 40.0],
         "out_path": str(out)}
    )
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["kind"] == "relative_gain" and written["status"] == "ok"
    assert written["meta"]["note"] == "非绝对 dBm——档间差值口径"
    assert written["meta"]["tx_gains"] == [30.0, 40.0]
    assert written["meta"]["backend"].startswith("_LadderBackend")
    assert [set(r) for r in written["deltas_db"]] == [
        {"from_gain", "to_gain", "delta_db"}
    ]


def test_relative_gain_calibration_table_write_is_atomic_on_failure(
    ladder_backend, tmp_path, monkeypatch
):
    """②b 原子写：写中途失败→旧表原样保留、无 .tmp 残留（临时文件+os.replace）。"""
    out = tmp_path / "relative_gain.json"
    out.write_text('{"old": true}', encoding="utf-8")

    def _bad_dump(payload, handle, **kwargs):
        handle.write('{"partial": ')
        raise RuntimeError("disk full")

    monkeypatch.setattr(rgc.json, "dump", _bad_dump)
    with pytest.raises(RuntimeError, match="disk full"):
        run_relative_gain_calibration(
            {"backend": ladder_backend, "dwell_s": 0.0002, "tx_gains": [30.0, 40.0],
             "out_path": str(out)}
        )
    assert json.loads(out.read_text(encoding="utf-8")) == {"old": True}
    assert not list(tmp_path.glob("relative_gain.json.tmp.*"))


def test_relative_gain_calibration_default_out_path_repo_anchored():
    """②c 缺省输出路径锚定 fn_work/calibrations（cwd 无关，与看板同落点）。"""
    import os

    assert os.path.isabs(DEFAULT_RELATIVE_GAIN_PATH)
    assert DEFAULT_RELATIVE_GAIN_PATH.endswith(
        os.path.join("fn_work", "calibrations", "relative_gain.json")
    )
    assert "/src/" not in DEFAULT_RELATIVE_GAIN_PATH


# ---- ③ 异常拒（域错/后端不可用/线程失败/零样本） ----


def test_relative_gain_calibration_domain_errors(ladder_backend, tmp_path):
    """③ request 非 dict / dwell_s / tx_gains / out_path / backend 域错 →
    ValueError（先于任何发射与写表）。"""
    out = str(tmp_path / "rg.json")
    with pytest.raises(ValueError, match="request"):
        run_relative_gain_calibration("nope")
    for bad_dwell in (0, -1.0, float("nan"), True):
        with pytest.raises(ValueError, match="dwell_s"):
            run_relative_gain_calibration(
                {"backend": ladder_backend, "dwell_s": bad_dwell, "out_path": out}
            )
    for bad_gains in ([], "30", [30.0, 100.0], [30.0, True]):
        with pytest.raises(ValueError, match="tx_gains"):
            run_relative_gain_calibration(
                {"backend": ladder_backend, "tx_gains": bad_gains, "out_path": out}
            )
    with pytest.raises(ValueError, match="out_path"):
        run_relative_gain_calibration({"backend": ladder_backend, "out_path": ""})
    with pytest.raises(ValueError, match="backend"):
        run_relative_gain_calibration({"backend": "esp32", "out_path": out})
    with pytest.raises(ValueError, match="backend"):
        run_relative_gain_calibration({"backend": None, "out_path": out})
    assert not (tmp_path / "rg.json").exists()


def test_relative_gain_calibration_backend_open_failure_passthrough(tmp_path, monkeypatch):
    """③b 后端打不开→BackendError 透传（原文不吞、无表落盘）——b210 打开失败
    （无设备/注入失败）原样上抛。"""
    def _boom(params):
        raise BackendError("B210 无设备：探测为空")

    monkeypatch.setattr(
        "src.open_b210_backend.open_b210_backend.open_b210_backend", _boom
    )
    out = tmp_path / "rg.json"
    with pytest.raises(BackendError, match="B210 无设备"):
        run_relative_gain_calibration({"out_path": str(out)})
    assert not out.exists()


def test_relative_gain_calibration_duck_missing_backend_error(tmp_path):
    """③c 注入后端缺鸭子方法（read_samples）→ BackendError 如实拒。"""
    class _NoRead:
        sample_rate = _FS

        def start_tx(self, blocks):
            return {}

        def stop_tx(self):
            return None

        def set_tx_gain(self, db):
            return db

    with pytest.raises(BackendError, match="read_samples"):
        run_relative_gain_calibration(
            {"backend": _NoRead(), "dwell_s": 0.01, "out_path": str(tmp_path / "rg.json")}
        )


def test_relative_gain_calibration_tx_start_failure_stops_tx(tmp_path, monkeypatch):
    """③d 起线程失败/发射异常→先安全停发射再透传（不写表、不留发射态）。"""
    monkeypatch.setattr(rgc, "_TX_SETTLE_S", 0.01)
    backend = _LadderBackend()

    def _boom(*args, **kwargs):
        backend.tx_on = True  # 模拟 start_tx 已进入
        raise BackendError("tx start boom")

    monkeypatch.setattr(rgc, "_start_tx_thread", _boom)
    out = tmp_path / "rg.json"
    with pytest.raises(BackendError, match="tx start boom"):
        run_relative_gain_calibration(
            {"backend": backend, "dwell_s": 0.01, "out_path": str(out)}
        )
    assert backend.tx_on is False
    assert backend.stop_calls >= 1  # finally 兜底停发射已执行
    assert not out.exists()


def test_relative_gain_calibration_zero_samples_rejected(tmp_path, monkeypatch):
    """③e dwell 期内零样本→BackendError 如实拒（不伪造功率、不写表）。"""
    monkeypatch.setattr(rgc, "_TX_SETTLE_S", 0.01)

    class _SilentBackend(_LadderBackend):
        def read_samples(self, max_blocks=1):
            return []

    out = tmp_path / "rg.json"
    with pytest.raises(BackendError, match="零样本"):
        run_relative_gain_calibration(
            {"backend": _SilentBackend(), "dwell_s": 0.01, "out_path": str(out)}
        )
    assert not out.exists()


# ---- ④ sim 全链 smoke（--backend sim 出表，无硬件演练形态） ----


def test_relative_gain_calibration_sim_backend_cli_smoke(tmp_path, monkeypatch, capsys):
    """④ CLI `--backend sim` 全链：环回自发自收逐档（sim 环回增益线性放大→
    邻档差值=+10dB/档精确）、exit 0、relative_gain.json 落盘、口径注记上屏。"""
    monkeypatch.setattr(rgc, "_TX_SETTLE_S", 0.02)
    out = tmp_path / "relative_gain.json"
    code = cli_main(["--backend", "sim", "--dwell", "0.01", "--out", str(out)])
    assert code == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["kind"] == "relative_gain"
    assert payload["status"] == "ok"
    assert payload["meta"]["note"] == "非绝对 dBm——档间差值口径"
    assert payload["meta"]["tx_gains"] == [30.0, 40.0, 50.0, 60.0]
    assert "sim" in payload["meta"]["backend"]
    assert len(payload["deltas_db"]) == 3  # 缺省四档→三条邻档差值
    for delta in payload["deltas_db"]:
        # sim 环回=TX 增益线性放大：邻档差值恰=档差 +10dB（幅度 0.2 距底噪余量足）
        assert delta["delta_db"] == pytest.approx(10.0, abs=1e-3)
    stdout = capsys.readouterr().out
    assert "steps=4" in stdout and "deltas=3" in stdout


def test_relative_gain_calibration_cli_bad_args_exit_two(tmp_path):
    """④b CLI 参数域错（未知后端/超域增益）→ argparse/入口转退出码 2、无表。"""
    code = cli_main(["--backend", "esp32"])
    assert code == 2
    code = cli_main(["--tx-gains", "30", "95", "--out", str(tmp_path / "rg.json")])
    assert code == 2
    assert not (tmp_path / "rg.json").exists()
