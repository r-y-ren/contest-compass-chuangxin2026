"""build_recording_facts 对抗测试（R106 SigMF 真值）：GB/distance 两形功率档映射、
selection 实际后端优先级、fs 与 sample_rate* 回退、run_id/clock_ref/params/window
口径、非有限 ts 过滤与按 ts 升序、必填缺失/域非法 ValueError。"""
from __future__ import annotations

import math

import pytest

from src.shared.build_recording_facts import build_recording_facts

#: GB 场景样本：fs 优先于 sample_rate*；selection 为实际打开记录。
_GB_SCENARIO = {
    "style": "pulsed",
    "fs": 1_000_000,
    "freq_hz": 2_450_000_000.0,
    "run_id": "run-gb-001",
    "params": {"duty": 0.3, "hop_hz": 1200},
}
_GB_EVENTS = [
    {"type": "power_step", "step": 2, "target_db": -4.0, "ts": 3000},
    {"type": "power_step", "step": 1, "target_db": -10.0, "ts": 1000},
    {"type": "power_step", "step": 3, "target_db": -1.0, "ts": "bad"},
    {"type": "power_step", "step": 4, "target_db": -2.0, "ts": float("nan")},
    {"type": "streams_stopped", "ts": 2000},
    "not-a-dict",
]

#: distance 场景：无 fs，回退 sample_rate_hz；无 freq_hz，回退 freq_mhz。
_DISTANCE_SCENARIO = {
    "jamming_style": "tone",
    "sample_rate_hz": 2.0e6,
    "freq_mhz": 2420.0,
    "backend": "declared-backend",
}
_DISTANCE_EVENTS = [
    {"type": "distance_step", "step": 0, "achieved_db": 30.0, "ts": 10},
    {
        "type": "distance_step",
        "step": 1,
        "attenuation": {"target_db": 42.0, "achieved_db": 40.0},
        "ts": 20,
    },
    {"type": "distance_step", "step": 2, "achieved_db": 55.0, "ts": float("inf")},
]


def test_gb_full_facts_and_power_steps_sorted_filtered():
    """GB 形：style/fs/freq_hz/run_id/clock_ref/params 逐键透传；power_step 只收有限
    ts 条目，按 ts 升序，条目恰 {'step','target_db','ts'} 三键。"""
    facts = build_recording_facts(
        _GB_SCENARIO,
        {"backend": "sim", "decision": "explicit"},
        "internal",
        _GB_EVENTS,
        window={"start_ts": 500, "end_ts": 4500},
    )
    assert facts["style"] == "pulsed"
    assert facts["backend"] == "sim"
    assert facts["freq_hz"] == 2_450_000_000.0
    assert facts["sample_rate"] == 1_000_000  # fs 优先
    assert facts["run_id"] == "run-gb-001"
    assert facts["clock_ref"] == "internal"
    assert facts["params"] == {"duty": 0.3, "hop_hz": 1200}
    assert facts["window"] == {"start_ts": 500, "end_ts": 4500}
    assert facts["power_steps"] == [
        {"step": 1, "target_db": -10.0, "ts": 1000},
        {"step": 2, "target_db": -4.0, "ts": 3000},
    ]
    assert all(set(step) == {"step", "target_db", "ts"} for step in facts["power_steps"])


def test_distance_shape_maps_achieved_or_nested_target_db_and_fallbacks():
    """distance 形：jamming_style/sample_rate_hz/freq_mhz 回退生效；distance_step 的
    档电平取 achieved_db（扁平）或 attenuation.target_db（嵌套），ts 升序。"""
    facts = build_recording_facts(
        _DISTANCE_SCENARIO,
        "selection-str",
        "gpsdo",
        _DISTANCE_EVENTS,
    )
    assert facts["style"] == "tone"
    assert facts["backend"] == "selection-str"  # selection str 优先于场景声明
    assert facts["sample_rate"] == 2.0e6  # sample_rate_hz 回退
    assert facts["freq_hz"] == pytest.approx(2_420_000_000.0)  # freq_mhz 回退
    assert facts["run_id"] == "run"  # 场景/selection 均无 → 中性缺省
    assert facts["window"] is None
    assert facts["params"] == {}
    assert [step["step"] for step in facts["power_steps"]] == [0, 1]
    assert facts["power_steps"][0]["target_db"] == 30.0
    assert facts["power_steps"][1]["target_db"] == 42.0  # 嵌套 target_db 优先于 achieved_db


@pytest.mark.parametrize(
    ("selection", "expected"),
    [
        ({"backend": "b210", "name": "ignored"}, "b210"),
        ({"backend": None, "name": "SimBackend"}, "SimBackend"),
        ({"backend": "  ", "name": "SimBackend"}, "SimBackend"),
        ("replay", "replay"),
        ("", "declared-backend"),  # 空白 selection 视缺失 → 场景声明
        (None, "declared-backend"),
        (42, "declared-backend"),
    ],
)
def test_backend_prefers_selection_then_scenario(selection, expected):
    """backend 实际选择优先级：selection.backend > selection.name > 场景 backend。"""
    facts = build_recording_facts(
        {**_GB_SCENARIO, "backend": "declared-backend"}, selection, None, []
    )
    assert facts["backend"] == expected


def test_backend_unknown_when_all_missing():
    """selection/场景均无 backend → 'unknown'（不编造具体后端）。"""
    facts = build_recording_facts(_GB_SCENARIO, None, None, [])
    assert facts["backend"] == "unknown"


def test_style_default_unspecified_and_params_default_empty():
    """style 两级回退：style > jamming_style > 'unspecified'；params 缺省空 dict。"""
    scenario = {"fs": 1e6, "freq_hz": 2.4e9, "jamming_style": "sweep"}
    assert build_recording_facts(scenario, None, None, [])["style"] == "sweep"
    scenario.pop("jamming_style")
    facts = build_recording_facts(scenario, None, None, [])
    assert facts["style"] == "unspecified"
    assert facts["params"] == {}


@pytest.mark.parametrize("key", ["sample_rate", "sample_rate_hz"])
def test_sample_rate_fallback_keys(key):
    """fs 缺失回退 sample_rate / sample_rate_hz（有限正数照收）。"""
    scenario = {"freq_hz": 2.4e9, key: 5e6}
    facts = build_recording_facts(scenario, None, None, [])
    assert facts["sample_rate"] == 5e6


@pytest.mark.parametrize(
    "scenario",
    [
        {"freq_hz": 2.4e9, "fs": 0},
        {"freq_hz": 2.4e9, "fs": -1.0},
        {"freq_hz": 2.4e9, "fs": float("nan")},
        {"freq_hz": 2.4e9, "fs": float("inf")},
        {"freq_hz": 2.4e9, "fs": "1000000"},
        {"freq_hz": 2.4e9, "fs": True},
        {"freq_hz": 2.4e9, "fs": None, "sample_rate": 0.0},
        {"freq_hz": 2.4e9},
    ],
)
def test_sample_rate_missing_or_domain_invalid_raises_valueerror(scenario):
    """fs 缺失且无有效 sample_rate* / 任何候选非有限正数 → ValueError（绝不落 1.0）。"""
    with pytest.raises(ValueError, match="采样率|fs|sample_rate"):
        build_recording_facts(scenario, None, None, [])


@pytest.mark.parametrize(
    "scenario",
    [
        {"fs": 1e6},
        {"fs": 1e6, "freq_hz": -1.0},
        {"fs": 1e6, "freq_hz": float("nan")},
        {"fs": 1e6, "freq_mhz": -2.0},
        {"fs": 1e6, "freq_mhz": "2420"},
    ],
)
def test_freq_missing_or_invalid_raises_valueerror(scenario):
    """载波频率必填：freq_hz/freq_mhz 皆缺或非有限非负数 → ValueError。"""
    with pytest.raises(ValueError, match="freq|载波"):
        build_recording_facts(scenario, None, None, [])


def test_run_id_scenario_then_selection_then_default():
    """run_id：场景 run_id > selection.run_id > 'run'。"""
    scenario = {"fs": 1e6, "freq_hz": 2.4e9}
    assert (
        build_recording_facts(scenario, {"run_id": "sel-run"}, None, [])["run_id"]
        == "sel-run"
    )
    assert (
        build_recording_facts(
            {**scenario, "run_id": "scenario-run"},
            {"run_id": "sel-run"},
            None,
            [],
        )["run_id"]
        == "scenario-run"
    )
    assert build_recording_facts(scenario, None, None, [])["run_id"] == "run"


@pytest.mark.parametrize(
    "window",
    [
        None,
        {"start_ts": 0},
        {"start_ts": 10, "end_ts": 10},
        {"start_ts": 20, "end_ts": 10},
        {"start_ts": "0", "end_ts": 10},
        {"start_ts": 0, "end_ts": float("nan")},
        [0, 10],
    ],
)
def test_invalid_window_normalized_none(window):
    """window 非法（缺字段/非数值/end≤start）→ None（不伪造窗口）。"""
    facts = build_recording_facts(
        {"fs": 1e6, "freq_hz": 2.4e9}, None, None, [], window=window
    )
    assert facts["window"] is None


def test_events_none_or_empty_yields_no_power_steps():
    """events None/空 → power_steps=[]（可选事实缺省不抛）。"""
    scenario = {"fs": 1e6, "freq_hz": 2.4e9}
    assert build_recording_facts(scenario, None, None, None)["power_steps"] == []
    assert build_recording_facts(scenario, None, None, [])["power_steps"] == []


def test_same_millisecond_steps_keep_event_order():
    """同毫秒档：稳定排序保持事件出现序（不误重排同 ts 档）。"""
    events = [
        {"type": "power_step", "step": 1, "target_db": -3.0, "ts": 100},
        {"type": "power_step", "step": 2, "target_db": -6.0, "ts": 100},
    ]
    steps = build_recording_facts(
        {"fs": 1e6, "freq_hz": 2.4e9}, None, None, events
    )["power_steps"]
    assert [step["step"] for step in steps] == [1, 2]
    assert all(math.isfinite(step["ts"]) for step in steps)
