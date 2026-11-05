"""域三十二 R139 监测谱轴如实——sim 轮端到端验收（B77，2026-11-05）。

真跑 run_scenario（sim 场景 freq_hz=2450MHz、fs=1MHz、目标带 83.5MHz）：监测 RX
恒 LO 锁场景频率、真实覆盖仅中心 ±0.5MHz——R139 后 record_run_streams 注入
backend 真值（sample_rate→device_bw_mhz、freq_hz→center_mhz），monitor.csv 的
freq_mhz 列必须**如实**落窄窗（验收①口径）：

① 全部频点 ∈ [2449.5, 2450.5]（中心±fs/2；旧口径按 56MHz 两段计划错标全带）；
② 唯一频点数 = nfft 1024（每块全宽 bin、轴点不重不漏）；
③ 相邻步长 ≈ fs/nfft = 1/1024 MHz ≈ 0.9765625kHz。

旧缺陷（已知限制 17 历史口径）：谱轴按 56MHz 两段计划标注且换段只轮转标签
——sim 与真机全错标；R139 改收窄单窗+plan 声明（单测族见
tests/capture_monitor_spectrum/）。
"""
import csv
import os

import pytest

from src.run_demo.run_demo import run_scenario

#: R139 验收场景：freq 2450MHz / fs 1MHz（监测真实覆盖 2450±0.5MHz）、
#: 目标带 83.5MHz（2400–2483.5）——带宽不足 → 收窄单窗 [2449.5, 2450.5]。
_SCENARIO = {
    "style": "tone",
    "fs": 1.0e6,
    "freq_hz": 2.45e9,
    "power_dbm": -10.0,
    "duration_s": 0.005,
    "backend": "sim",
    "judge_per_threshold": 0.10,
    "scenario_type": "gb42590",
    "judge_min_samples": 2,
    "dwell_s": 0.1,
    "baseline_samples": 10,
    "record": False,
    "bands": [[2400.0, 2483.5]],
    "shielded_box": True,
    "dut_scope": "self_built",
}

_NFFT = 1024  # capture_monitor_spectrum 缺省 nfft（场景未显式给 → 缺省口径）
_FS_MHZ = 1.0  # 场景 fs=1MHz → 注入 device_bw_mhz=1.0
_LO_MHZ = 2450.0  # 场景 freq_hz=2.45e9 → 注入 center_mhz=2450.0
_STEP_MHZ = _FS_MHZ / _NFFT  # 0.9765625 kHz


@pytest.fixture(scope="module")
def r139_run(tmp_path_factory):
    """真跑一轮 sim 场景（模块级复用），返回 run_dir。"""
    root = tmp_path_factory.mktemp("r139_axis")
    result = run_scenario(dict(_SCENARIO), out_root=str(root))
    assert result["status"] == "completed" and result["exit_code"] == 0, result
    return result["run_dir"]


def _monitor_freqs(run_dir):
    with open(os.path.join(run_dir, "monitor.csv"), newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows, "monitor.csv 无数据行（监测路未产出）"
    return [float(row["freq_mhz"]) for row in rows]


def test_r139_sim_monitor_freqs_all_inside_real_narrow_window(r139_run):
    """验收①：monitor.csv 全部 freq_mhz ∈ [2449.5, 2450.5]（LO±fs/2 真实窗）——
    旧口径 56MHz 两段错标（频点铺满 2400–2483.5 且换段只换标签）作废。"""
    freqs = _monitor_freqs(r139_run)
    assert all(_LO_MHZ - _FS_MHZ / 2 - 1e-9 <= f <= _LO_MHZ + _FS_MHZ / 2 + 1e-9 for f in freqs), (
        f"存在窗外频点：min={min(freqs)} max={max(freqs)}（窗=[2449.5, 2450.5]）"
    )


def test_r139_sim_monitor_unique_freq_count_equals_nfft(r139_run):
    """验收②：唯一频点数 = nfft 1024（收窄单窗全宽 bin 轴，点不重不漏）。"""
    freqs = _monitor_freqs(r139_run)
    unique = sorted(set(freqs))
    assert len(unique) == _NFFT, f"唯一频点 {len(unique)} ≠ {_NFFT}"
    assert unique[0] == pytest.approx(2449.5, abs=1e-9)  # 窗下界=中心−fs/2
    assert unique[-1] == pytest.approx(2450.5 - _STEP_MHZ, abs=1e-9)  # 窗顶−一步


def test_r139_sim_monitor_axis_step_equals_fs_over_nfft(r139_run):
    """验收③：相邻频点步长 ≈ fs/nfft = 0.9765625kHz（轴绑定真实采样率）。"""
    freqs = sorted(set(_monitor_freqs(r139_run)))
    steps = [b - a for a, b in zip(freqs, freqs[1:])]
    assert all(s == pytest.approx(_STEP_MHZ, rel=1e-9) for s in steps)
