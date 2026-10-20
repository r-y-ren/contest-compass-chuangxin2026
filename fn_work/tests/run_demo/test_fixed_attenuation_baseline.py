"""R109 固定衰减基线测试族（B57，slug=fixed_atten）：_apply_fixed_attenuation_baseline
真值（分形态下发/值域 ValueError）+ run_scenario 编排前接线（atten_db 叠加进
阶梯衰减请求、事件列 fixed_atten_db（0 也带）、缺省 0 不扰 sim 基线、越界 exit 2）。

用例名统一 ``test_fixed_atten_`` 前缀（`pytest -k fixed_atten` 发现——R109 核验
命令针 "atten_db or fixed_atten" 的 fixed_atten 半边；atten_db 半边在
tests/load_scenario/test_validate_scenario_schema.py 承载）。
"""
from __future__ import annotations

import json
import os
from unittest.mock import Mock

import pytest

from src.run_demo.run_demo import _apply_fixed_attenuation_baseline, run_scenario

#: 最小 gb 场景（sim 快路径）——atten_db 由用例覆盖注入。
_BASE_SCENARIO = {
    "style": "tone",
    "fs": 1.0e6,
    "freq_hz": 2.4e9,
    "power_dbm": -10.0,
    "duration_s": 0.005,
    "backend": "sim",
    "judge_per_threshold": 0.10,
    "scenario_type": "gb42590",
    "judge_min_samples": 2,
    "dwell_s": 0.0,
    "baseline_samples": 10,
    "bands": [[2400.0, 2483.5]],
    "shielded_box": True,
    "dut_scope": "self_built",
}


def _events_of(run_dir: str) -> list:
    with open(os.path.join(run_dir, "events.jsonl"), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


# ---------- ① _apply_fixed_attenuation_baseline 直调：分形态 + 值域 ----------


def test_fixed_atten_instrument_backend_dispatches_once():
    """程控衰减器形态：set_attenuation(atten_db) 物理下发一次，记录 applied=True。"""
    backend = Mock(spec=["set_attenuation"])
    record = _apply_fixed_attenuation_baseline(backend, 12.5)
    backend.set_attenuation.assert_called_once_with(12.5)
    assert record == {
        "atten_db": 12.5,
        "applied": True,
        "applied_via": "set_attenuation",
    }


def test_fixed_atten_b210_and_sim_forms_overlay_only():
    """B210/sim/无后端形态：不独立驱动硬件——记账叠加（applied=False/
    overlay_only；后续档位请求经 set_channel_attenuation 叠加承载）。"""
    b210 = Mock(spec=["set_tx_gain", "get_tx_gain"])
    sim = Mock(spec=["set_tx_gain"])
    for backend in (b210, sim, None):
        record = _apply_fixed_attenuation_baseline(backend, 30.0)
        assert record["atten_db"] == 30.0
        assert record["applied"] is False and record["reason"] == "overlay_only"


def test_fixed_atten_zero_baseline_no_hardware_touch():
    """零基线：不触碰硬件（applied=False/zero_baseline）——缺省 0 不扰口径。"""
    backend = Mock(spec=["set_attenuation"])
    record = _apply_fixed_attenuation_baseline(backend, 0.0)
    backend.set_attenuation.assert_not_called()
    assert record == {"atten_db": 0.0, "applied": False, "reason": "zero_baseline"}


@pytest.mark.parametrize("bad", [50.5, -1.0, 51, True, "30", None, float("nan")])
def test_fixed_atten_out_of_range_or_bad_shape_valueerror(bad):
    """值域/形状防线：0–50 外与 bool/str/NaN → ValueError（schema 之后的第二道）。"""
    with pytest.raises(ValueError, match="atten_db"):
        _apply_fixed_attenuation_baseline(None, bad)


@pytest.mark.parametrize("edge", [0.0, 50.0])
def test_fixed_atten_domain_edges_pass(edge):
    """域边界等号通过（0/50 均合法）。"""
    record = _apply_fixed_attenuation_baseline(None, edge)
    assert record["atten_db"] == edge


# ---------- ② run_scenario 接线：叠加记账 / 事件列 / 缺省不扰 / 越界 ----------


def test_fixed_atten_run_scenario_overlays_baseline_into_ladder(tmp_path):
    """接线正路：atten_db=10 经 gb 阶梯衰减请求叠加——首档 |−25|+10=35 请求，
    attenuation/power_step 事件 fixed_atten_db=10、achieved_db 随叠加值变化
    （sim 形态 unknown_gain 事件体带 fixed_atten_db 列——sim 无物理衰减但事件
    如实）；编排前 attenuation_baseline 事件在册。"""
    scenario = dict(_BASE_SCENARIO, atten_db=10.0)
    result = run_scenario(scenario, out_root=str(tmp_path))
    assert result["status"] == "completed" and result["exit_code"] == 0
    events = _events_of(result["run_dir"])

    baselines = [e for e in events if e.get("type") == "attenuation_baseline"]
    assert len(baselines) == 1  # 编排前一次
    assert baselines[0]["atten_db"] == 10.0
    assert baselines[0]["reason"] == "overlay_only"  # sim 形态：记账叠加

    atts = [e for e in events if e.get("type") == "attenuation"]
    assert atts, "阶梯衰减事件缺失"
    assert atts[0]["target_db"] == pytest.approx(35.0)  # 首档 |−25|+基线 10
    assert atts[0]["achieved_db"] == pytest.approx(35.0)
    assert atts[0]["fixed_atten_db"] == pytest.approx(10.0)  # 事件列（sim 如实带）
    steps = [e for e in events if e.get("type") == "power_step"]
    assert steps and all(e.get("fixed_atten_db") == pytest.approx(10.0) for e in steps)


def test_fixed_atten_run_scenario_default_zero_no_perturbation(tmp_path):
    """缺省不扰：无 atten_db 键——无 attenuation_baseline 事件；attenuation 事件
    照带 fixed_atten_db=0.0（0 也带——口径一致）但请求值与无基线完全一致
    （首档 target_db=25 不变；sim 判据路行为不变——completed 同基线）。"""
    result = run_scenario(dict(_BASE_SCENARIO), out_root=str(tmp_path))
    assert result["status"] == "completed" and result["exit_code"] == 0
    events = _events_of(result["run_dir"])
    assert [e for e in events if e.get("type") == "attenuation_baseline"] == []
    atts = [e for e in events if e.get("type") == "attenuation"]
    assert atts[0]["target_db"] == pytest.approx(25.0)  # 首档 |−25| 无叠加
    assert atts[0]["fixed_atten_db"] == 0.0  # 0 也带（口径一致）


@pytest.mark.parametrize("bad", [50.5, -1.0])
def test_fixed_atten_run_scenario_out_of_range_exit2(bad, tmp_path):
    """R109 验收：atten_db 越界 → run_scenario validation_failed（exit_code 2，
    schema 第一道防线）；错误消息含键名。"""
    result = run_scenario(dict(_BASE_SCENARIO, atten_db=bad), out_root=str(tmp_path))
    assert result["status"] == "validation_failed"
    assert result["exit_code"] == 2
    assert "atten_db" in result["error"]
    assert result["run_dir"] is None  # 校验失败不建运行目录
