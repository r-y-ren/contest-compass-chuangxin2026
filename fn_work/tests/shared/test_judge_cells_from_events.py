"""judge_cells_from_events 单测（R177、R189，演进轮⑭ B102 先行叶）：正常 run 乱序取格（升序、逐键照抄、
键序钉住、结果与事件顺序无关）／不可比档照抄不改／存量 run 与部分缺档标 cells_absent／levels_expected
的取法（ladder_stop 优先、protocol_stop 兜底、皆无或读数非 int 为 None）／同档重复保留先出现的／
缺档序号、档序号不合格与非 dict 事件计入 skipped／events 非 list 拒收／入参只读、格不与事件共用列表。

合成事件直测（judge_window 事件体的形状同 summarize_judge_window 的 14 键，另带 type 与盖戳键
ts、wallclock），不碰硬件、不落盘。仓内真实 run 的读数只是冒烟（run 目录随环境增减），不作断言。
"""
from __future__ import annotations

import copy
import random

import pytest

from src.shared.judge_cells_from_events import judge_cells_from_events

#: 格单元的键与顺序。
_CELL_KEYS = [
    "level_index",
    "level_db",
    "per_mean",
    "n_frames",
    "n_judged",
    "n_sent",
    "n_lost",
    "wilson95",
    "ci_basis",
    "comparable",
    "incomparable_reason",
]

#: 六档各自的读数（下标＝档序号）：(level_db, n_sent, n_lost, per_mean, wilson95, ci_basis)。
#: per_mean 与区间端点取双精度全长有效数字的值，四舍五入到任何有限位都会变；两档没有包级
#: 计数（n_sent／n_lost 为 None，区间走帧级口径）。
_LEVEL_READINGS = [
    (-25.0, 50, 0, 0.0, [0.0, 0.07134933187758336], "packets"),
    (-20.0, 30, 2, 0.06666666666666667, [0.01863370441071487, 0.2120307387068702], "packets"),
    (-15.0, None, None, 0.1111111111111111, [0.006163235416113671, 0.4328189347536228], "frames"),
    (-10.0, 40, 7, 0.30000000000000004, [0.16332135100057193, 0.48127820435195255], "packets"),
    (-5.0, None, None, 0.7, [0.3968209773054199, 0.8922346073203018], "frames"),
    (0.0, 40, 40, 1.0, [0.9124999290302901, 1.0], "packets"),
]

#: 盖戳键的取值（append_event 落盘的形态：单调钟毫秒与 ISO 墙钟）。
_WALL = "2026-11-25T20:52:19.787"

#: 乱序给法：_run_events() 的下标顺序（两种停止事件与协议起点都不在原位、夹在判据窗中间）。
_SHUFFLED = [14, 7, 5, 15, 1, 2, 11, 6, 3, 0, 4, 8, 13, 9, 10, 12]


def _judge_window(index: int, **overrides) -> dict:
    """合成一条带档序号的 judge_window 事件：形状同 summarize_judge_window 的 14 键，另带盖戳键；
    读数取 _LEVEL_READINGS[index]，overrides 覆盖任意键。"""
    level_db, n_sent, n_lost, per_mean, wilson95, ci_basis = _LEVEL_READINGS[index]
    tx_start = 1000.5 * (index + 1)
    event = {
        "type": "judge_window",
        "level_index": index,
        "level_db": level_db,
        "n_frames": 10,
        "n_judged": 10,
        "n_sent": n_sent,
        "n_lost": n_lost,
        "per_mean": per_mean,
        "wilson95": list(wilson95),
        "ci_basis": ci_basis,
        "comparable": True,
        "incomparable_reason": None,
        "tx_start_ts": tx_start,
        "tx_stop_ts": tx_start + 3664.5,
        "exposed_frames": 10,
        "ts": int(tx_start) + 3665,
        "wallclock": _WALL,
    }
    event.update(overrides)
    return event


def _baseline_window(**overrides) -> dict:
    """合成基线窗的 judge_window 事件（level_index 与 level_db 皆 None；无发射，区间与暴露帧为空）。"""
    event = {
        "type": "judge_window",
        "level_index": None,
        "level_db": None,
        "n_frames": 10,
        "n_judged": 10,
        "n_sent": None,
        "n_lost": None,
        "per_mean": 0.0,
        "wilson95": [0.0, 0.27753279986288915],
        "ci_basis": "frames",
        "comparable": True,
        "incomparable_reason": None,
        "tx_start_ts": None,
        "tx_stop_ts": None,
        "exposed_frames": 0,
        "ts": 221463552,
        "wallclock": _WALL,
    }
    event.update(overrides)
    return event


def _power_step(step: int) -> dict:
    """合成一条 power_step 事件（与取格无关的其他类型事件）。"""
    return {
        "type": "power_step",
        "step": step,
        "dwell_s": 5.0,
        "target_db": -25.0 + 5.0 * step,
        "ts": 1000 * (step + 1),
        "wallclock": _WALL,
    }


def _stop(kind: str, steps, stopped_at=None, **fields) -> dict:
    """合成一条停止事件（ladder_stop 或 protocol_stop）：steps 给 steps_executed 的读数。"""
    return {"type": kind, "stopped_at": stopped_at, "steps_executed": steps, **fields}


def _run_events() -> list:
    """一轮正常 run 的事件（协议起点、基线窗、六档各一条 judge_window 与 power_step、ladder_stop、
    protocol_stop），按运行中的先后排列。"""
    return [
        {"type": "protocol_start", "style": "bln", "ts": 1, "wallclock": _WALL},
        _baseline_window(),
        *(_judge_window(index) for index in range(6)),
        *(_power_step(step) for step in range(6)),
        _stop("ladder_stop", 6, reason="truncated", stop_status="stopped"),
        _stop("protocol_stop", 6, status="completed"),
    ]


def _normal_run() -> list:
    """同一轮事件乱序给（下标顺序见 _SHUFFLED）。"""
    events = _run_events()
    return [events[index] for index in _SHUFFLED]


def _judge_indexes(events: list) -> list:
    """judge_window 事件的档序号按列表顺序排出（基线窗为 None）。"""
    return [
        event.get("level_index")
        for event in events
        if isinstance(event, dict) and event.get("type") == "judge_window"
    ]


def test_normal_run_shuffled_gives_sorted_verbatim_cells():
    """正常 run（基线一条＋六档各一条，乱序给）：cells 六条按 level_index 升序、键序钉住、逐键
    等于事件且类型不变；基线窗计入 skipped；六档齐全故 cells_absent 为 False、levels_expected 6。"""
    events = _normal_run()
    assert _judge_indexes(events) == [5, 3, None, 0, 4, 1, 2]  # 夹具确为乱序

    result = judge_cells_from_events(events)

    assert list(result) == ["cells", "skipped", "cells_absent", "levels_expected"]
    assert [cell["level_index"] for cell in result["cells"]] == [0, 1, 2, 3, 4, 5]
    assert result["skipped"] == 1
    assert result["cells_absent"] is False
    assert result["levels_expected"] == 6
    for cell in result["cells"]:
        source = next(
            event
            for event in events
            if event.get("type") == "judge_window"
            and event.get("level_index") == cell["level_index"]
        )
        assert list(cell) == _CELL_KEYS
        for key in _CELL_KEYS:
            assert cell[key] == source[key], key
            assert type(cell[key]) is type(source[key]), key


@pytest.mark.parametrize("seed", range(16))
def test_result_does_not_depend_on_event_order(seed):
    """任意顺序结果相同：同一轮事件再按种子乱排，输出与按运行先后给法逐位相等。"""
    shuffled = _run_events()
    random.Random(seed).shuffle(shuffled)

    assert judge_cells_from_events(shuffled) == judge_cells_from_events(_run_events())


@pytest.mark.parametrize(
    "reason, wilson95, ci_basis",
    [
        ("insufficient_judged_frames", [None, None], None),
        ("tx_aborted", [0.01863370441071487, 0.2120307387068702], "packets"),
    ],
    ids=["insufficient_judged_frames", "tx_aborted"],
)
def test_incomparable_level_is_copied_unchanged(reason, wilson95, ci_basis):
    """不可比档照抄不改：per_mean 为 None、comparable 为 False、incomparable_reason 在位；
    wilson95 与 ci_basis 是什么就是什么（[None, None] 与 None 不被改写成数字）。"""
    event = _judge_window(
        2,
        n_judged=6,
        per_mean=None,
        wilson95=wilson95,
        ci_basis=ci_basis,
        comparable=False,
        incomparable_reason=reason,
    )

    result = judge_cells_from_events([_stop("ladder_stop", 6), event])

    assert result["cells"] == [{key: event[key] for key in _CELL_KEYS}]
    assert list(result["cells"][0]) == _CELL_KEYS
    assert result["skipped"] == 0
    assert result["cells_absent"] is True  # 阶梯执行 6 档、只有这 1 条事件


def test_legacy_run_without_judge_window_marks_cells_absent():
    """存量 run（B99 之前）：ladder_stop 的 steps_executed=5、全无 judge_window 事件→cells 空、
    skipped 0（其他类型的事件不计）、cells_absent True、levels_expected 5——缺的档不补不回算。"""
    events = [
        {"type": "protocol_start", "style": "bln", "ts": 1},
        {"type": "baseline", "passed": True, "per_mean": 0.0, "n_judged": 10, "ts": 2},
        *(_power_step(step) for step in range(5)),
        {"type": "failure_level", "level_index": 4, "per": 0.1, "ts": 900},
        _stop("ladder_stop", 5, stopped_at=4, reason="failure"),
        _stop("protocol_stop", 5, stopped_at=4, status="failed"),
    ]

    assert judge_cells_from_events(events) == {
        "cells": [],
        "skipped": 0,
        "cells_absent": True,
        "levels_expected": 5,
    }


def test_partially_missing_levels_mark_cells_absent():
    """部分缺失：阶梯执行 6 档、只有第 0／2／4 档有 judge_window 事件→cells 三条（升序）、
    cells_absent True；基线窗一条计入 skipped；缺的档不补。"""
    events = [
        _stop("ladder_stop", 6),
        _judge_window(4),
        _baseline_window(),
        _judge_window(0),
        _judge_window(2),
        _stop("protocol_stop", 6),
    ]

    result = judge_cells_from_events(events)

    assert [cell["level_index"] for cell in result["cells"]] == [0, 2, 4]
    assert result["skipped"] == 1
    assert result["cells_absent"] is True
    assert result["levels_expected"] == 6


def test_more_cells_than_steps_executed_is_not_absent():
    """格数不少于 steps_executed 即不算缺档：恰等（6 对 6）与多出（3 条对 2 档的读数）都是 False。"""
    assert judge_cells_from_events(_normal_run())["cells_absent"] is False

    events = [_stop("ladder_stop", 2), _judge_window(0), _judge_window(1), _judge_window(2)]
    assert judge_cells_from_events(events)["cells_absent"] is False


@pytest.mark.parametrize(
    "stop_events, expected",
    [
        ([_stop("protocol_stop", 4, stopped_at=3, status="failed")], 4),
        (
            [_stop("protocol_stop", None, status="aborted", error="RuntimeError: x")],
            None,
        ),
        ([], None),
    ],
    ids=["protocol_stop_only", "aborted_null_steps", "no_stop_event"],
)
def test_levels_expected_falls_back_to_protocol_stop_then_none(stop_events, expected):
    """没有 ladder_stop 只有 protocol_stop→取后者；两者皆无（或 protocol_stop 的读数为 None，
    即异常中止）→None——此时即便格数不满也不标 cells_absent。"""
    result = judge_cells_from_events([*stop_events, *(_judge_window(i) for i in range(4))])

    assert [cell["level_index"] for cell in result["cells"]] == [0, 1, 2, 3]
    assert result["levels_expected"] == expected
    assert result["cells_absent"] is False


def test_partial_cells_with_null_steps_executed_are_not_marked_absent():
    """对照：同一批不满的格，steps_executed 已知时标 cells_absent、读数为 None（异常中止）时
    不标——缺档标注只认已知的档数，未知的档数不猜。"""
    partial = [_judge_window(0), _judge_window(1)]
    known = [_stop("protocol_stop", 6), *partial]
    unknown = [_stop("protocol_stop", None, status="aborted"), *partial]

    assert judge_cells_from_events(known)["cells_absent"] is True
    assert judge_cells_from_events(unknown)["cells_absent"] is False


def test_baseline_rejected_run_has_no_cells_and_nothing_absent():
    """基线被拒的 run：只有基线窗一条 judge_window 与 steps_executed=0 的 protocol_stop→无格、
    基线窗计入 skipped、levels_expected 0、cells_absent False（没有该出事件的档）。"""
    events = [
        {"type": "protocol_start", "style": "bln", "ts": 1},
        _baseline_window(),
        _stop("protocol_stop", 0, status="baseline_rejected"),
    ]

    assert judge_cells_from_events(events) == {
        "cells": [],
        "skipped": 1,
        "cells_absent": False,
        "levels_expected": 0,
    }


@pytest.mark.parametrize("reverse", [False, True], ids=["ladder_first", "protocol_first"])
def test_ladder_stop_takes_precedence_over_protocol_stop(reverse):
    """ladder_stop 在位即取它的 steps_executed（两处读数故意不同以辨取法），与两者在列表里的
    先后无关。"""
    stops = [_stop("ladder_stop", 3, reason="failure"), _stop("protocol_stop", 6)]

    events = [_judge_window(0), *(stops[::-1] if reverse else stops)]

    assert judge_cells_from_events(events)["levels_expected"] == 3


@pytest.mark.parametrize("bad_steps", [None, "6", 6.0, True], ids=["none", "str", "float", "bool"])
def test_unusable_steps_executed_is_treated_as_absent(bad_steps):
    """steps_executed 只认 int（bool 拒）：ladder_stop 的读数为 None／str／float／bool 时按没有
    处理、退到 protocol_stop；两处都不可用→None。"""
    ladder_then_protocol = [_stop("ladder_stop", bad_steps), _stop("protocol_stop", 4)]
    both_unusable = [_stop("ladder_stop", bad_steps), _stop("protocol_stop", bad_steps)]

    assert judge_cells_from_events(ladder_then_protocol)["levels_expected"] == 4
    assert judge_cells_from_events(both_unusable)["levels_expected"] is None


def test_duplicate_level_keeps_first_and_counts_later_ones():
    """同档序号多条（不应发生）：保留先出现的那条，后来者各计入 skipped；其余档照常取格。"""
    events = [
        _judge_window(0),
        _judge_window(1, per_mean=0.9, n_sent=10, n_lost=9),
        _judge_window(2),
        _judge_window(1),  # 后来者一（读数不同）
        _judge_window(1, per_mean=0.5),  # 后来者二
    ]

    result = judge_cells_from_events(events)

    assert [cell["level_index"] for cell in result["cells"]] == [0, 1, 2]
    assert result["cells"][1]["per_mean"] == 0.9
    assert result["cells"][1]["n_lost"] == 9
    assert result["skipped"] == 2


def _without_level_index() -> dict:
    """一条缺 level_index 键的 judge_window 事件。"""
    event = _judge_window(2)
    del event["level_index"]
    return event


@pytest.mark.parametrize(
    "event",
    [
        _without_level_index(),
        _judge_window(2, level_index=None),
        _judge_window(2, level_index=True),
        _judge_window(2, level_index="2"),
        _judge_window(2, level_index=2.0),
        _judge_window(2, level_index=-1),
        _judge_window(2, level_index=[2]),
    ],
    ids=["missing_key", "none", "bool", "str", "float", "negative", "list"],
)
def test_unusable_level_index_is_skipped(event):
    """缺档序号或档序号不合格（缺键、None、bool、str、float、负数、list）→不进 cells、计入
    skipped、不抛（排序与按档对齐只认非负 int）；其余档照常取格。"""
    result = judge_cells_from_events([_judge_window(0), event, _judge_window(5)])

    assert [cell["level_index"] for cell in result["cells"]] == [0, 5]
    assert result["skipped"] == 1


def test_non_dict_events_are_skipped_not_raised():
    """非 dict 的事件计入 skipped、不抛：None、str、数值、bytes、list、tuple（哪怕里面装着事件
    字典）。"""
    strays = [None, "judge_window", 7, 3.5, b"judge_window", ["judge_window"], (_judge_window(1),)]
    events = [*strays, _judge_window(0)]

    result = judge_cells_from_events(events)

    assert result["cells"] == [{key: _judge_window(0)[key] for key in _CELL_KEYS}]
    assert result["skipped"] == len(strays)
    assert result["cells_absent"] is False
    assert result["levels_expected"] is None


@pytest.mark.parametrize(
    "bad",
    [None, "events", 42, {"type": "judge_window"}, (_judge_window(0),), iter([_judge_window(0)])],
    ids=["none", "str", "int", "dict", "tuple", "iterator"],
)
def test_events_not_list_raises_type_error(bad):
    """events 不是 list（tuple、迭代器也不行）→TypeError，消息点名参数与收到的类型。"""
    with pytest.raises(TypeError, match="events 须为 list") as excinfo:
        judge_cells_from_events(bad)

    assert type(bad).__name__ in str(excinfo.value)


def test_empty_events_give_empty_result():
    """空列表：无格、无跳过、levels_expected 未知、cells_absent False。"""
    assert judge_cells_from_events([]) == {
        "cells": [],
        "skipped": 0,
        "cells_absent": False,
        "levels_expected": None,
    }


def test_cell_keeps_all_keys_when_event_lacks_fields():
    """事件缺其余各键（不是 14 键形状的 judge_window）→格仍是 11 键、缺的为 None，不出 KeyError。"""
    result = judge_cells_from_events([{"type": "judge_window", "level_index": 3}])

    assert list(result["cells"][0]) == _CELL_KEYS
    assert result["cells"] == [{"level_index": 3, **{key: None for key in _CELL_KEYS[1:]}}]


def test_inputs_are_not_mutated():
    """只读性：输入列表与其中的字典（含 wilson95 列表）跑前后深拷贝相等；返回的格不与入参
    共用对象——原地改格不回写事件。"""
    events = [*_run_events(), _judge_window(3), None, "x"]
    before = copy.deepcopy(events)

    result = judge_cells_from_events(events)

    assert events == before
    first = result["cells"][0]
    first["per_mean"] = -1.0
    first["wilson95"].append(1.0)
    result["cells"].clear()
    assert events == before


def test_cell_wilson95_list_is_not_shared_with_event():
    """格的 wilson95 另给一份：取值与事件相等但不是同一个列表；事件里 wilson95 为 None 时格亦
    为 None（不改写成 [None, None]）。"""
    event = _judge_window(1)

    (cell,) = judge_cells_from_events([event])["cells"]

    assert cell["wilson95"] == event["wilson95"]
    assert cell["wilson95"] is not event["wilson95"]
    (none_cell,) = judge_cells_from_events([_judge_window(1, wilson95=None)])["cells"]
    assert none_cell["wilson95"] is None
