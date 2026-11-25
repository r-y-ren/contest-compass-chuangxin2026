"""build_recording_facts 的 R188、R189 增键对抗测试（演进轮⑭ B109）。

口径：既有九键取值零变——window 沿既有 dict 形状 {"start_ts","end_ts"}、经
_valid_window（列表等非法形状规范化成 None，别按列表传）；另带三键——
emission_spans（{档序号: {tx_start_ts, tx_stop_ts}}，取自带档序号的 judge_window
事件，没有即空 dict）、judge_windows（同类事件的 dict 拷贝，按档序号升序）、
kpi_source（场景 dut.source，取不到 None）。
"""
from __future__ import annotations

import copy

import pytest

from src.shared.build_recording_facts import build_recording_facts

#: 既有九键（改前就在）＋R188、R189 增三键——facts 键集恰此十二键。
_LEGACY_KEYS = (
    "style",
    "backend",
    "freq_hz",
    "sample_rate",
    "run_id",
    "clock_ref",
    "power_steps",
    "window",
    "params",
)
_NEW_KEYS = ("emission_spans", "judge_windows", "kpi_source")
_FACTS_KEYS = frozenset(_LEGACY_KEYS + _NEW_KEYS)

#: 场景带 dut.source（逐档 KPI 的被测源）。
_SCENARIO = {
    "fs": 1e6,
    "freq_hz": 2.4e9,
    "style": "pulsed",
    "dut": {"source": "nrf24"},
}

#: 改前就存在的用例夹具（test_gb_full_facts_and_power_steps_sorted_filtered 同款）：
#: 既有九键的期望值逐值照该用例的断言抄——增键不得改动其中任何一个。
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


def _judge(level_index, start, stop, **extra):
    """judge_window 事件（summarize_judge_window 的 14 键取其与发射区间相关的几个）。"""
    event = {
        "type": "judge_window",
        "level_index": level_index,
        "tx_start_ts": start,
        "tx_stop_ts": stop,
        "per_mean": 0.25,
    }
    event.update(extra)
    return event


#: 乱序事件流：档 2、功率档、基线窗、其他事件、档 0、非 dict、档 1（发射中——终点 None）。
_EVENTS = [
    _judge(2, 700.5, 900.25),
    {"type": "power_step", "step": 0, "target_db": -10.0, "ts": 100},
    _judge(None, 50.0, 60.0),
    {"type": "protocol_start", "ts": 10},
    _judge(0, 300.0, 420.0),
    "not-a-dict",
    {"type": "baseline", "passed": True},
    _judge(1, 500.0, None),
]


def _events():
    """事件夹具的独立深拷贝——用例要改事件时用它（list() 浅拷贝会连模块级夹具一起改）。"""
    return copy.deepcopy(_EVENTS)


def test_r188_leveled_windows_out_of_order_yield_spans_and_sorted_windows():
    """基线窗＋三档＋其他事件乱序给：emission_spans 恰三档（基线窗不进）、
    judge_windows 三条按档序号升序、window 透传、kpi_source 取自 dut.source；
    键集恰既有九键＋新三键；入参事件不被改动。"""
    events = _events()
    pristine = _events()
    window = {"start_ts": 100.0, "end_ts": 1000.0}
    facts = build_recording_facts(_SCENARIO, None, "internal", events, window=window)

    assert set(facts) == _FACTS_KEYS
    assert facts["emission_spans"] == {
        0: {"tx_start_ts": 300.0, "tx_stop_ts": 420.0},
        1: {"tx_start_ts": 500.0, "tx_stop_ts": None},  # 发射中：终点如实为 None
        2: {"tx_start_ts": 700.5, "tx_stop_ts": 900.25},
    }
    assert all(type(level) is int for level in facts["emission_spans"])
    assert [event["level_index"] for event in facts["judge_windows"]] == [0, 1, 2]
    assert facts["window"] == window
    assert facts["kpi_source"] == "nrf24"
    # 既有键照旧收敛（其他类型事件不计进功率档）。
    assert facts["power_steps"] == [{"step": 0, "target_db": -10.0, "ts": 100}]
    assert events == pristine


def test_r188_judge_windows_are_copies_not_shared_with_input():
    """judge_windows 是拷贝：事后改入参事件不波及 facts、改 facts 不波及入参，
    两侧无共用事件对象。"""
    events = _events()
    facts = build_recording_facts(_SCENARIO, None, None, events)
    copied = facts["judge_windows"]

    # 入参 → facts 方向：三处都改，facts 不动。
    events[4]["level_index"] = 7
    events[4]["per_mean"] = 0.99
    events[4]["tx_start_ts"] = -1.0
    assert [event["level_index"] for event in copied] == [0, 1, 2]
    assert copied[0]["per_mean"] == 0.25
    assert facts["emission_spans"][0] == {"tx_start_ts": 300.0, "tx_stop_ts": 420.0}

    # facts → 入参方向：改 facts 的条目与区间，入参不动。
    fresh_events = _events()
    pristine = _events()
    other = build_recording_facts(_SCENARIO, None, None, fresh_events)
    other["judge_windows"][0]["level_index"] = 99
    other["judge_windows"][0]["per_mean"] = None
    other["emission_spans"][0]["tx_start_ts"] = -5.0
    other["emission_spans"][9] = {"tx_start_ts": 0.0, "tx_stop_ts": 0.0}
    assert fresh_events[4] == _judge(0, 300.0, 420.0)
    assert fresh_events == pristine

    # 无共用事件对象（facts 的条目逐个都不是入参里的那几个 dict）。
    assert not any(entry is source for entry in copied for source in events)


@pytest.mark.parametrize(
    "events",
    [
        None,
        [],
        [{"type": "power_step", "step": 0, "target_db": -10.0, "ts": 100}],
        [_judge(None, 50.0, 60.0)],  # 只有基线窗
        [{"type": "protocol_start", "ts": 10}, "not-a-dict", 42],
    ],
)
def test_r188_no_leveled_judge_window_yields_empty(events):
    """没有带档序号的 judge_window 事件（含 events None）→ emission_spans 空 dict、
    judge_windows 空列表。"""
    facts = build_recording_facts(_SCENARIO, None, None, events)
    assert facts["emission_spans"] == {}
    assert facts["judge_windows"] == []


@pytest.mark.parametrize(
    "level_index",
    [None, True, False, -1, 0.0, 1.0, "1", [1], "缺键"],
)
def test_r188_only_non_negative_int_counts_as_leveled(level_index):
    """档序号只认非负 int：基线窗的 None、bool、负数、float、字符串、缺键都不带档。"""
    event = {"type": "judge_window", "tx_start_ts": 1.0, "tx_stop_ts": 2.0}
    if level_index != "缺键":
        event["level_index"] = level_index
    facts = build_recording_facts(_SCENARIO, None, None, [event])
    assert facts["emission_spans"] == {}
    assert facts["judge_windows"] == []


def test_r188_duplicate_level_keeps_first_span_and_keeps_both_windows_in_order():
    """同档序号重复：emission_spans 保留先出现的那条；judge_windows 两条都留、
    同档保持事件出现序（"先出现"按入参顺序，不因升序重排而变）。"""
    events = [
        _judge(1, 10.0, 20.0, per_mean=0.1),
        _judge(0, 1.0, 2.0),
        _judge(1, 11.0, 21.0, per_mean=0.2),
    ]
    facts = build_recording_facts(_SCENARIO, None, None, events)
    assert facts["emission_spans"] == {
        0: {"tx_start_ts": 1.0, "tx_stop_ts": 2.0},
        1: {"tx_start_ts": 10.0, "tx_stop_ts": 20.0},
    }
    assert [(e["level_index"], e["per_mean"]) for e in facts["judge_windows"]] == [
        (0, 0.25),
        (1, 0.1),
        (1, 0.2),
    ]


@pytest.mark.parametrize(
    ("window", "expected"),
    [
        ({"start_ts": 500, "end_ts": 4500}, {"start_ts": 500, "end_ts": 4500}),
        ({"start_ts": 1.5, "end_ts": 2.5, "extra": "x"}, {"start_ts": 1.5, "end_ts": 2.5}),
        (None, None),
        ([100.0, 1000.0], None),  # 列表不是窗口形状：规范化成 None（别按列表传）
        ((100.0, 1000.0), None),
        ({"start_ts": 10, "end_ts": 10}, None),
        ({"start_ts": 20, "end_ts": 10}, None),
    ],
)
def test_r188_window_keeps_dict_shape(window, expected):
    """window 入参沿既有口径：合法 dict（多余键丢）→ 恰 start_ts/end_ts 两键进 facts；
    None／列表／元组／止不晚于起 → None。"""
    facts = build_recording_facts(_SCENARIO, None, None, [], window=window)
    assert facts["window"] == expected


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ({"fs": 1e6, "freq_hz": 2.4e9, "dut": {"source": "esp32"}}, "esp32"),
        ({"fs": 1e6, "freq_hz": 2.4e9, "dut": {"source": "nrf24"}}, "nrf24"),
        ({"fs": 1e6, "freq_hz": 2.4e9, "dut": {"source": "sim"}}, "sim"),
        ({"fs": 1e6, "freq_hz": 2.4e9, "dut": {"source": "custom-link"}}, "custom-link"),
        ({"fs": 1e6, "freq_hz": 2.4e9}, None),
        ({"fs": 1e6, "freq_hz": 2.4e9, "dut": {"serial_config": {}}}, None),
        ({"fs": 1e6, "freq_hz": 2.4e9, "dut": "nrf24"}, None),
        ({"fs": 1e6, "freq_hz": 2.4e9, "dut": {"source": 7}}, None),
        ({"fs": 1e6, "freq_hz": 2.4e9, "dut": {"source": None}}, None),
    ],
)
def test_r188_kpi_source_is_scenario_dut_source_or_none(scenario, expected):
    """kpi_source：场景 dut.source 是字符串就原样；dut 缺／非 dict／source 非字符串
    → None（不编造）。"""
    assert build_recording_facts(scenario, None, None, [])["kpi_source"] == expected


def test_r188_legacy_keys_equal_pre_change_values():
    """既有键取值与改前逐值相同：用改前就存在的用例夹具（GB 形、带 dict 窗口）对照，
    九键逐值等于该用例钉下的值；新三键在"无 judge_window、无 dut"时为空。"""
    facts = build_recording_facts(
        _GB_SCENARIO,
        {"backend": "sim", "decision": "explicit"},
        "internal",
        _GB_EVENTS,
        window={"start_ts": 500, "end_ts": 4500},
    )
    assert {key: facts[key] for key in _LEGACY_KEYS} == {
        "style": "pulsed",
        "backend": "sim",
        "freq_hz": 2_450_000_000.0,
        "sample_rate": 1_000_000,
        "run_id": "run-gb-001",
        "clock_ref": "internal",
        "power_steps": [
            {"step": 1, "target_db": -10.0, "ts": 1000},
            {"step": 2, "target_db": -4.0, "ts": 3000},
        ],
        "window": {"start_ts": 500, "end_ts": 4500},
        "params": {"duty": 0.3, "hop_hz": 1200},
    }
    assert facts["emission_spans"] == {}
    assert facts["judge_windows"] == []
    assert facts["kpi_source"] is None


def test_r188_one_shot_iterator_is_read_once_for_both():
    """events 给一次性迭代器：功率档与 judge_window 读同一份快照（都取得到，
    第二遍不读空）。"""
    facts = build_recording_facts(_SCENARIO, None, None, (e for e in _events()))
    assert [step["step"] for step in facts["power_steps"]] == [0]
    assert [event["level_index"] for event in facts["judge_windows"]] == [0, 1, 2]
    assert sorted(facts["emission_spans"]) == [0, 1, 2]


def test_r188_non_iterable_events_still_valueerror_after_required_facts():
    """events 不可迭代仍 ValueError（既有口径）；必填事实缺失仍先报必填（次序不变）。"""
    with pytest.raises(ValueError, match="events"):
        build_recording_facts(_SCENARIO, None, None, 42)
    with pytest.raises(ValueError, match="采样率"):
        build_recording_facts({"freq_hz": 2.4e9}, None, None, 42)
