"""_backfill_annotation_spans 的发射区间覆盖单测（R188，演进轮⑭ B109）：不给 emission_spans 时与改前逐字相同／
给了则按档序号覆盖、跨度＝(发射区间−窗口起点)×fs／质量与占比来自 energy_ratio_fn（量的是第一次按 1.0 算出的
跨度）／量不到占比（没有函数、返回 None、抛 OSError／ValueError）→ 占比 null＋low、不加状态键／tx_stop_ts 为
None → 终点取窗口终点＋low＋tx_stop_unconfirmed／发射起点已到窗口终点（终点已登记或未确认）→ 零跨度＋
no_overlap（优先于 tx_stop_unconfirmed）／发射在录制起点之前与跨录制起点／过期状态键不残留（线性口径与块
到达序口径各一）／档序号越界或没有发射起点的档沿旧法／形状坏、发射区间不合格、缺采样率、占比越界 →
ValueError／入参不被改动；emission_spans 只认 None 与空 dict 为"不给"（走旧法），其余非 dict——
含 []、0、''、False 这类假值——一律 ValueError。

纯函数直测，数值全部合成：时间戳为主机单调毫秒、fs=1000（每毫秒 1 样本），期望值是手算的「毫秒差 × 每毫秒
样本数」抄进来的。不碰硬件、不落盘。
"""
from __future__ import annotations

import copy
import re

import numpy as np
import pytest

from src.shared.annotation_energy_ratio import annotation_energy_ratio
from src.write_sigmf_recording.annotate_truth_labels import _backfill_annotation_spans

#: 基准窗口（主机单调毫秒）与录音：1000 ms × fs=1000 → 1000 样本（每毫秒 1 样本）。
_WINDOW = {"start_ts": 1000.0, "end_ts": 2000.0}
_FS = 1000.0
_NUM = 1000

#: 三档功率档（按档 ts 升序给，下标即档序号）。旧法线性口径的跨度是 (100, 400)／(500, 300)／(800, 200)。
_STEPS = [
    {"step": 0, "target_db": -10.0, "ts": 1100.0},
    {"step": 1, "target_db": -5.0, "ts": 1500.0},
    {"step": 2, "target_db": 0.0, "ts": 1800.0},
]

#: 三档各自的发射区间（主机单调毫秒）：新法跨度 (210, 100)／(550, 50)／(700, 50)，三档互不相同。
_EMISSION = {
    0: {"tx_start_ts": 1210.0, "tx_stop_ts": 1310.0},
    1: {"tx_start_ts": 1550.0, "tx_stop_ts": 1600.0},
    2: {"tx_start_ts": 1700.0, "tx_stop_ts": 1750.0},
}

#: 旧法（线性口径）在本夹具上的完整输出——手抄的字面量，不是调被测函数得来的。
_OLD_EXPECTED = [
    {
        "core:sample_start": 100,
        "core:sample_count": 400,
        "jam:style": None,
        "jam:power_db": -10.0,
        "jam:params": {},
    },
    {
        "core:sample_start": 500,
        "core:sample_count": 300,
        "jam:style": None,
        "jam:power_db": -5.0,
        "jam:params": {},
    },
    {
        "core:sample_start": 800,
        "core:sample_count": 200,
        "jam:style": None,
        "jam:power_db": 0.0,
        "jam:params": {},
    },
]

#: 形状坏的 emission_spans：(坏值, 消息须含的片段)。
_MALFORMED = [
    ([1], "emission_spans"),  # 非 dict
    ({"0": {"tx_start_ts": 1210.0, "tx_stop_ts": 1310.0}}, "档序号"),  # 键不是 int
    ({True: {"tx_start_ts": 1210.0, "tx_stop_ts": 1310.0}}, "档序号"),  # bool 键
    ({0: "noise"}, "emission_spans[0]"),  # 条目不是 dict
    ({0: {"tx_start_ts": 1600.0, "tx_stop_ts": 1500.0}}, "emission_spans[0]"),  # 终点早于起点
    ({0: {"tx_start_ts": "x", "tx_stop_ts": 1500.0}}, "tx_start_ts"),  # 起点非数值
    ({0: {"tx_start_ts": 1400.0, "tx_stop_ts": float("nan")}}, "tx_stop_ts"),  # 终点非有限
    # 起点已到窗口终点、但终点是坏数据：不被"零跨度"的替换吞掉，照样按参数名拒。
    ({0: {"tx_start_ts": 2500.0, "tx_stop_ts": 2400.0}}, "emission_spans[0]"),  # 终点早于起点
    ({0: {"tx_start_ts": 2500.0, "tx_stop_ts": "x"}}, "tx_stop_ts"),  # 终点非数值
]


def _raising(exc: BaseException):
    """打桩的 energy_ratio_fn：一调用就抛 exc（模拟读数据文件失败）。"""

    def fn(sample_start, sample_count):
        raise exc

    return fn


def _stub(ratio: float):
    """打桩的 energy_ratio_fn：恒返回 ratio，并记下每次调用拿到的 (sample_start, sample_count)。"""
    calls = []

    def fn(sample_start, sample_count):
        calls.append((sample_start, sample_count))
        return ratio

    fn.calls = calls
    return fn


def _spans(annotations: list) -> list:
    """各档的 (core:sample_start, core:sample_count)。"""
    return [(a["core:sample_start"], a["core:sample_count"]) for a in annotations]


def _with_emission(emission_spans=_EMISSION, steps=_STEPS, **kwargs) -> list:
    """新法便捷入口：基准窗口、fs、录音长度，发射区间与占比函数由用例给。"""
    return _backfill_annotation_spans(
        steps, _NUM, dict(_WINDOW), emission_spans=emission_spans, sample_rate=_FS, **kwargs
    )


def test_without_emission_spans_result_is_old_result_verbatim():
    """不给 emission_spans → 与改前逐字相同：等于手抄的旧法字面量（含键序）；显式给 None、
    给空 dict，甚至多给了采样率与占比函数，结果都一样——没有发射区间就一律旧法。"""
    plain = _backfill_annotation_spans(_STEPS, _NUM, dict(_WINDOW))

    assert plain == _OLD_EXPECTED
    assert [list(a) for a in plain] == [
        ["core:sample_start", "core:sample_count", "jam:style", "jam:power_db", "jam:params"]
    ] * 3
    extra = {"sample_rate": _FS, "energy_ratio_fn": _stub(0.1)}
    for empty in (None, {}):
        assert (
            _backfill_annotation_spans(
                _STEPS, _NUM, dict(_WINDOW), emission_spans=empty, **extra
            )
            == plain
        )
    # 块到达序口径同理。
    tx_blocks = [(1050.0, 300), (1450.0, 700)]
    old_block = _backfill_annotation_spans(_STEPS, _NUM, dict(_WINDOW), tx_blocks=tx_blocks)
    assert (
        _backfill_annotation_spans(
            _STEPS, _NUM, dict(_WINDOW), tx_blocks=tx_blocks, emission_spans=None, **extra
        )
        == old_block
    )


@pytest.mark.parametrize("shift", [0.0, 5_000_000.0], ids=["small_clock", "uptime_clock"])
def test_emission_spans_override_each_level_by_level_index(shift):
    """按档序号覆盖：第 k 条标注的跨度＝(该档发射区间 − 窗口起点) × fs——(210, 100)／
    (550, 50)／(700, 50)，旧法的 (100, 400)／(500, 300)／(800, 200) 全被换掉；占比函数
    打桩返回 1.0 → jam:energy_ratio=1.0、质量 good。窗口、功率档 ts 与发射区间同加一个
    偏移（单调钟读数是开机以来的大数）结果不变。"""
    window = {"start_ts": _WINDOW["start_ts"] + shift, "end_ts": _WINDOW["end_ts"] + shift}
    steps = [{**step, "ts": step["ts"] + shift} for step in _STEPS]
    emission = {
        index: {key: value + shift for key, value in span.items()}
        for index, span in _EMISSION.items()
    }

    annotations = _backfill_annotation_spans(
        steps,
        _NUM,
        window,
        emission_spans=emission,
        sample_rate=_FS,
        energy_ratio_fn=_stub(1.0),
    )

    assert _spans(annotations) == [(210, 100), (550, 50), (700, 50)]
    assert [a["jam:annotation_quality"] for a in annotations] == ["good"] * 3
    assert [a["jam:energy_ratio"] for a in annotations] == [1.0] * 3
    assert all("jam:annotation_status" not in a for a in annotations)
    # 样式／功率／参数是旧法条目原有的，照留；新四键接在其后。
    assert [a["jam:power_db"] for a in annotations] == [-10.0, -5.0, 0.0]
    assert list(annotations[0]) == [
        "core:sample_start",
        "core:sample_count",
        "jam:style",
        "jam:power_db",
        "jam:params",
        "jam:annotation_quality",
        "jam:energy_ratio",
    ]


def test_energy_ratio_from_function_drives_quality():
    """质量与占比来自 energy_ratio_fn：打桩返回 0.5 → low、jam:energy_ratio=0.5；返回 0.9 →
    good、0.9。函数量的是第一次按占比 1.0 算出的跨度——每档恰调一次，入参即该档的
    (sample_start, sample_count)。"""
    low = _stub(0.5)
    annotations = _with_emission(energy_ratio_fn=low)
    assert [a["jam:annotation_quality"] for a in annotations] == ["low"] * 3
    assert [a["jam:energy_ratio"] for a in annotations] == [0.5] * 3
    assert low.calls == [(210, 100), (550, 50), (700, 50)]
    assert all(type(call[0]) is int and type(call[1]) is int for call in low.calls)

    good = _stub(0.9)
    annotations = _with_emission(energy_ratio_fn=good)
    assert [a["jam:annotation_quality"] for a in annotations] == ["good"] * 3
    assert [a["jam:energy_ratio"] for a in annotations] == [0.9] * 3
    assert good.calls == [(210, 100), (550, 50), (700, 50)]


def test_real_energy_ratio_function_on_the_computed_span():
    """接真函数 annotation_energy_ratio：全静音的录音 → 每档占比 0.0、质量 low。"""
    iq = np.zeros(_NUM, dtype=np.complex64)

    annotations = _with_emission(
        energy_ratio_fn=lambda start, count: annotation_energy_ratio(iq, start, count, _FS)
    )

    assert [a["jam:energy_ratio"] for a in annotations] == [0.0] * 3
    assert [a["jam:annotation_quality"] for a in annotations] == ["low"] * 3


def test_tx_stop_unconfirmed_uses_window_end_and_forces_low():
    """tx_stop_ts 为 None（发射未确认停止）→ 终点取窗口终点：起点 550、计数 (2000−1550)×1
    ＝450；质量强制 low（占比函数返回 1.0／0.9 都压不住），另标 tx_stop_unconfirmed。"""
    spans = {1: {"tx_start_ts": 1550.0, "tx_stop_ts": None}}
    for ratio in (1.0, 0.9):
        stub = _stub(ratio)
        annotation = _with_emission(spans, energy_ratio_fn=stub)[1]
        assert (annotation["core:sample_start"], annotation["core:sample_count"]) == (550, 450)
        assert stub.calls == [(550, 450)]
        assert annotation["jam:annotation_quality"] == "low"
        assert annotation["jam:annotation_status"] == "tx_stop_unconfirmed"
        assert annotation["jam:energy_ratio"] == ratio

    # 没给占比函数：量不到——占比是 None、质量 low（状态键照标 tx_stop_unconfirmed）。
    annotation = _with_emission(spans)[1]
    assert annotation["jam:energy_ratio"] is None
    assert annotation["jam:annotation_quality"] == "low"
    assert annotation["jam:annotation_status"] == "tx_stop_unconfirmed"


def test_emission_after_window_is_zero_span_no_overlap():
    """发射在窗口之后（起点 2500 晚于窗口终点 2000、终点未确认）→ 以起点为终点：零跨度
    (1500, 0)、质量 low；零跨度与"发射未确认停止"同时成立，记 no_overlap（优先于
    tx_stop_unconfirmed）；不抛。"""
    stub = _stub(0.9)
    annotation = _with_emission(
        {1: {"tx_start_ts": 2500.0, "tx_stop_ts": None}}, energy_ratio_fn=stub
    )[1]

    assert (annotation["core:sample_start"], annotation["core:sample_count"]) == (1500, 0)
    assert stub.calls == [(1500, 0)]  # 占比函数量的就是要写下的零跨度
    assert annotation["jam:annotation_quality"] == "low"
    assert annotation["jam:annotation_status"] == "no_overlap"
    # 本层不夹取到录音长度（录音只有 1000 样本）：越出实录样本域归 write_sigmf_recording。
    assert annotation["core:sample_start"] == 1500


@pytest.mark.parametrize(
    "tx_start, tx_stop, expected_start",
    [(2500.0, 2600.0, 1500), (2000.0, 2100.0, 1000)],
    ids=["beyond_window_end", "exactly_at_window_end"],
)
def test_emission_starting_at_or_beyond_window_end_is_zero_span_no_overlap(
    tx_start, tx_stop, expected_start
):
    """发射起点已到窗口终点（含恰在终点）、tx_stop_ts 已登记：录音里没有这一档的信号——
    本层直接判零跨度、质量 low、no_overlap，不留给磁盘夹取去表现。占比函数量的也是这个
    零跨度（占比函数打桩返回 1.0 也压不住零跨度的 low）。"""
    stub = _stub(1.0)
    annotation = _with_emission(
        {1: {"tx_start_ts": tx_start, "tx_stop_ts": tx_stop}}, energy_ratio_fn=stub
    )[1]

    assert (annotation["core:sample_start"], annotation["core:sample_count"]) == (
        expected_start,
        0,
    )
    assert stub.calls == [(expected_start, 0)]
    assert annotation["jam:annotation_quality"] == "low"
    assert annotation["jam:annotation_status"] == "no_overlap"


def test_emission_starting_just_before_window_end_keeps_its_span():
    """边界另一侧：发射 [1990, 1995] 贴着窗口终点 2000 之前——跨度照换算 (990, 5)、质量随
    占比（0.9 → good），不判零跨度。"""
    annotation = _with_emission(
        {1: {"tx_start_ts": 1990.0, "tx_stop_ts": 1995.0}}, energy_ratio_fn=_stub(0.9)
    )[1]

    assert (annotation["core:sample_start"], annotation["core:sample_count"]) == (990, 5)
    assert annotation["jam:annotation_quality"] == "good"
    assert "jam:annotation_status" not in annotation


@pytest.mark.parametrize(
    "make_fn",
    [
        lambda: None,
        lambda: _stub(None),
        lambda: _raising(OSError("读失败")),
        lambda: _raising(ValueError("空数据")),
    ],
    ids=["no_function", "returns_none", "raises_oserror", "raises_valueerror"],
)
def test_unmeasurable_ratio_is_null_and_quality_low(make_fn):
    """量不到占比——没有占比函数、函数返回 None、或读数时抛 OSError／ValueError——→
    jam:energy_ratio 为 None（落盘即 null）、质量 low、不加状态键；跨度不受影响。"""
    annotations = _with_emission(energy_ratio_fn=make_fn())

    assert _spans(annotations) == [(210, 100), (550, 50), (700, 50)]
    assert [a["jam:energy_ratio"] for a in annotations] == [None, None, None]
    assert [a["jam:annotation_quality"] for a in annotations] == ["low"] * 3
    assert all("jam:annotation_status" not in a for a in annotations)
    assert all("jam:annotation_clamped" not in a for a in annotations)


def test_unmeasurable_ratio_is_per_level():
    """量不到只影响量不到的那一档：占比函数对第 0 档返回 0.9、第 1 档返回 None、第 2 档
    抛 OSError → good／0.9、low／null、low／null。"""

    def fn(sample_start, sample_count):
        if sample_start == 210:
            return 0.9
        if sample_start == 550:
            return None
        raise OSError("页读失败")

    annotations = _with_emission(energy_ratio_fn=fn)

    assert [(a["jam:annotation_quality"], a["jam:energy_ratio"]) for a in annotations] == [
        ("good", 0.9),
        ("low", None),
        ("low", None),
    ]
    assert all("jam:annotation_status" not in a for a in annotations)


def test_emission_before_or_across_recording_start():
    """发射全在录制起点之前 → 零跨度 (0, 0)、low、no_overlap；发射跨录制起点 → 起点贴 0、
    计数扣掉录制起点之前的一段：(1200−900)−(1000−900)＝200，占比 0.9 → good。"""
    spans = {
        0: {"tx_start_ts": 500.0, "tx_stop_ts": 900.0},
        1: {"tx_start_ts": 900.0, "tx_stop_ts": 1200.0},
    }

    annotations = _with_emission(spans, energy_ratio_fn=_stub(0.9))

    assert _spans(annotations[:2]) == [(0, 0), (0, 200)]
    assert annotations[0]["jam:annotation_quality"] == "low"
    assert annotations[0]["jam:annotation_status"] == "no_overlap"
    assert annotations[1]["jam:annotation_quality"] == "good"
    assert "jam:annotation_status" not in annotations[1]


def test_stale_status_keys_do_not_survive_override():
    """旧法留下的状态键不残留：线性口径下第 0 档被夹（clamped）、第 1 档越窗（no_overlap）；
    覆盖后这两键清掉，只按新结果判。"""
    steps = [
        {"step": 0, "target_db": -10.0, "ts": 1900.0},  # 下一档越窗 → 跨度被夹
        {"step": 1, "target_db": -20.0, "ts": 2500.0},  # 越窗 → no_overlap
    ]
    old = _backfill_annotation_spans(steps, _NUM, dict(_WINDOW))
    assert old[0]["jam:annotation_clamped"] is True
    assert old[1]["jam:annotation_status"] == "no_overlap"

    spans = {
        0: {"tx_start_ts": 1210.0, "tx_stop_ts": 1310.0},
        1: {"tx_start_ts": 1550.0, "tx_stop_ts": 1600.0},
    }
    annotations = _with_emission(spans, steps=steps)
    assert _spans(annotations) == [(210, 100), (550, 50)]
    assert all(
        "jam:annotation_clamped" not in a and "jam:annotation_status" not in a for a in annotations
    )

    # 新结果自己该有的状态键照写：第 1 档发射未确认停止。
    spans[1] = {"tx_start_ts": 1550.0, "tx_stop_ts": None}
    annotation = _with_emission(spans, steps=steps)[1]
    assert "jam:annotation_clamped" not in annotation
    assert annotation["jam:annotation_status"] == "tx_stop_unconfirmed"


def test_override_applies_on_top_of_block_arrival_mode():
    """块到达序口径同样被覆盖：窗块样本和 1200 > 录音 1000，旧法第 0 档被夹（clamped）、
    第 1／2 档的档 ts 晚于末窗块（no_overlap）；覆盖后跨度与线性口径下的新法相同，过期的
    状态键一个不留。"""
    tx_blocks = [(1050.0, 600), (1450.0, 600)]
    old = _backfill_annotation_spans(_STEPS, _NUM, dict(_WINDOW), tx_blocks=tx_blocks)
    assert old[0]["jam:annotation_clamped"] is True
    assert [a["jam:annotation_status"] for a in old[1:]] == ["no_overlap", "no_overlap"]

    annotations = _with_emission(tx_blocks=tx_blocks)

    assert _spans(annotations) == [(210, 100), (550, 50), (700, 50)]
    assert all(
        "jam:annotation_clamped" not in a and "jam:annotation_status" not in a for a in annotations
    )


def test_levels_out_of_range_or_without_start_keep_old_result():
    """档序号超出标注条数（7）或为负（−1）→ 跳过；tx_start_ts 为 None → 沿旧法（不写质量与
    占比键）；只有给了合格发射区间的第 0 档被覆盖。"""
    spans = {
        7: {"tx_start_ts": 1210.0, "tx_stop_ts": 1310.0},
        -1: {"tx_start_ts": 1210.0, "tx_stop_ts": 1310.0},
        1: {"tx_start_ts": None, "tx_stop_ts": 1600.0},
        0: {"tx_start_ts": 1210.0, "tx_stop_ts": 1310.0},
    }

    annotations = _with_emission(spans)

    assert _spans(annotations) == [(210, 100), (500, 300), (800, 200)]
    assert annotations[1] == _OLD_EXPECTED[1]
    assert annotations[2] == _OLD_EXPECTED[2]


def test_no_valid_window_or_recording_still_returns_empty():
    """无有效窗口、空录音 → []（换算原点缺失，发射区间也无从换算），不抛。"""
    assert _backfill_annotation_spans(
        _STEPS, _NUM, None, emission_spans=_EMISSION, sample_rate=_FS
    ) == []
    assert _backfill_annotation_spans(
        _STEPS, 0, dict(_WINDOW), emission_spans=_EMISSION, sample_rate=_FS
    ) == []


def test_inputs_not_modified():
    """入参不被改动：功率档、发射区间、窗口调用后与调用前的深拷贝逐层相等。"""
    steps = copy.deepcopy(_STEPS)
    spans = copy.deepcopy(_EMISSION)
    window = dict(_WINDOW)

    _with_emission(spans, steps=steps, energy_ratio_fn=_stub(0.9))

    assert steps == _STEPS
    assert spans == _EMISSION
    assert window == _WINDOW


@pytest.mark.parametrize(
    "bad, phrase",
    _MALFORMED,
    ids=[
        "not_dict",
        "str_key",
        "bool_key",
        "entry_not_dict",
        "stop_before_start",
        "start_not_number",
        "stop_not_finite",
        "beyond_window_stop_before_start",
        "beyond_window_stop_not_number",
    ],
)
def test_malformed_emission_spans_rejected(bad, phrase):
    """形状坏的 emission_spans → ValueError，消息点名出处（不静默造标注）。"""
    with pytest.raises(ValueError, match=re.escape(phrase)):
        _with_emission(bad)


def test_missing_sample_rate_rejected():
    """给了发射区间却没给采样率 → ValueError，消息点名 sample_rate。"""
    with pytest.raises(ValueError, match="sample_rate"):
        _backfill_annotation_spans(_STEPS, _NUM, dict(_WINDOW), emission_spans=_EMISSION)


@pytest.mark.parametrize(
    "falsy_non_dict",
    [[], (), 0, 0.0, "", False],
    ids=["empty_list", "empty_tuple", "zero", "zero_float", "empty_str", "False"],
)
def test_falsy_non_dict_emission_spans_rejected(falsy_non_dict):
    """假值非 dict 同样拒收：[]、()、0、''、False 虽为假值，仍 ValueError 点名 emission_spans
    ——不静默走旧法（只判真假时，这类调用方形状错会悄悄得到一副看似正常的旧法标注）。"""
    assert not falsy_non_dict  # 前提：这些取值都是假值

    with pytest.raises(ValueError, match="emission_spans"):
        _with_emission(falsy_non_dict)


@pytest.mark.parametrize("empty", [None, {}], ids=["None", "empty_dict"])
def test_none_and_empty_dict_mean_no_emission_spans(empty):
    """与上一条对照：只有 None 与空 dict 等同"不给"——旧法结果原样返回（等于手抄的旧法
    字面量，逐字相同，连键序都相同）。"""
    annotations = _with_emission(empty, energy_ratio_fn=_stub(0.9))

    assert annotations == _OLD_EXPECTED
    assert [list(a) for a in annotations] == [
        ["core:sample_start", "core:sample_count", "jam:style", "jam:power_db", "jam:params"]
    ] * 3


@pytest.mark.parametrize("ratio", [1.5, -0.1, float("nan")], ids=["above_one", "negative", "nan"])
def test_energy_ratio_out_of_range_rejected(ratio):
    """占比函数返回 [0, 1] 之外的值 → ValueError，消息点名 energy_ratio。"""
    with pytest.raises(ValueError, match="energy_ratio"):
        _with_emission(energy_ratio_fn=_stub(ratio))
