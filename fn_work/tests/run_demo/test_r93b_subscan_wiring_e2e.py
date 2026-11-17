"""B93 补审 F1/F2/F3 修复回归：subscan 生产链路接线三件。

- F1：record_run_streams `_inject_backend_monitor_truth` 注入 backend 句柄本体
  （修前只注两数值键——capture 唯一生产调用点 ctx=None，set_rx_freq 鸭子探测
  在编排面永不可达，B210 物理换频是死代码）；
- F2：monitor.csv 尾部两列 subscan_segment/subscan_center_mhz 随 bin 行落盘
  （修前 _process_monitor_block 丢弃两键——R165"monitor.csv 逐段标注"验收面
  失效，段信息只活在 monitor_stats.jsonl 首行 plan 里）；
- F3：子扫窗与 target_band 零交集 → ValueError（单窗口径
  enforce_bandwidth_limit 同型拒收——修前静默产出窗外轴）。

e2e 真跑 run_scenario（sim）：监测 subscan_span_mhz=4 → 段 0 中心 2448.5 落
monitor.csv 两新列；sim 无 set_rx_freq 鸭子 → plan 如实声明 label_rotation
（F1 注入句柄对 sim 零扰动）。
"""
from __future__ import annotations

import csv
import json
import os

import pytest

from src.record_run_streams.record_run_streams import _inject_backend_monitor_truth
from src.run_demo.run_demo import run_scenario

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
    "bands": [[2448.0, 2452.0]],
    "shielded_box": True,
    "dut_scope": "self_built",
    "monitor": {"target_band": [2448.0, 2452.0], "subscan_span_mhz": 4.0},
}


@pytest.fixture(scope="module")
def r93b_run(tmp_path_factory):
    """真跑一轮 sim 子扫场景（模块级复用），返回 run_dir。"""
    root = tmp_path_factory.mktemp("r93b_subscan")
    result = run_scenario(dict(_SCENARIO), out_root=str(root))
    assert result["status"] == "completed" and result["exit_code"] == 0, result
    return result["run_dir"]


def _monitor_rows(run_dir):
    with open(os.path.join(run_dir, "monitor.csv"), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_r93b_monitor_csv_carries_subscan_columns(r93b_run):
    """F2 主断言：monitor.csv 表头含两新列且子扫轮次两列非空——段 0 中心
    2448.5（span=4/N=4 段、段宽 1MHz 的首段中心）。"""
    rows = _monitor_rows(r93b_run)
    assert rows, "monitor.csv 无数据行（监测路未产出）"
    assert set(rows[0]) >= {
        "timestamp_ms", "freq_mhz", "power_db", "confidence",
        "subscan_segment", "subscan_center_mhz",
    }
    assert all(row["subscan_segment"] != "" for row in rows)
    centers = {float(row["subscan_center_mhz"]) for row in rows}
    assert 2448.5 in centers


def test_r93b_plan_declares_label_rotation_for_sim(r93b_run):
    """F1 伴证：sim 无 set_rx_freq 鸭子 → 句柄注入后仍如实声明 label_rotation
    （谱不变口径）；stats 首行 plan_actual_band_mhz 铺满 [2448, 2452] 窗。"""
    with open(os.path.join(r93b_run, "monitor_stats.jsonl"), encoding="utf-8") as fh:
        first = json.loads(fh.readline())
    assert "label_rotation" in first["plan_note"]
    covers = [tuple(c) for c in first["plan_actual_band_mhz"]]
    assert covers[0][0] == pytest.approx(2448.0) and covers[-1][1] == pytest.approx(2452.0)


class _FakeB210:
    """鸭子 B210：数值属性 + set_rx_freq（探测可达）。"""

    sample_rate = 1.0e6
    freq_hz = 2.45e9

    def set_rx_freq(self, hz):
        return hz


def test_r93b_inject_backend_handle_always_injected():
    """F1 单元：句柄恒注入（数值属性缺也不影响——修前 replay/鸭子后端无属性
    时连注入机会都没有）；显式 backend 键优先不被覆盖（setdefault）。"""
    class _Bare:
        pass

    injected = _inject_backend_monitor_truth({"target_band": (1.0, 2.0)}, _Bare())
    assert injected["backend"] is not None and isinstance(injected["backend"], _Bare)
    fake = _FakeB210()
    injected = _inject_backend_monitor_truth({}, fake)
    assert injected["backend"] is fake
    assert injected["device_bw_mhz"] == pytest.approx(1.0)
    assert injected["center_mhz"] == pytest.approx(2450.0)
    injected = _inject_backend_monitor_truth({"backend": "explicit"}, fake)
    assert injected["backend"] == "explicit"


def test_r93b_subscan_disjoint_window_rejected():
    """F3 主断言：子扫窗与 target_band 零交集 → ValueError（对抗实证：target_band
    2448–2452、窗 2418–2420 被静默产出全窗外轴——修前无此校验）。"""
    from src.capture_monitor_spectrum.capture_monitor_spectrum import _build_subscan_plan

    with pytest.raises(ValueError, match="零交集"):
        _build_subscan_plan(
            (2448.0, 2452.0), 2.0, 1.0, 2419.0, (70.0, 6000.0), retune_active=False
        )
    # 邻接窗（窗底恰=band 顶不算相交；窗与 band 有交则过）
    plan = _build_subscan_plan(
        (2448.0, 2452.0), 2.0, 1.0, 2450.0, (70.0, 6000.0), retune_active=False
    )
    assert plan["subscan"]["segment_count"] == 2
