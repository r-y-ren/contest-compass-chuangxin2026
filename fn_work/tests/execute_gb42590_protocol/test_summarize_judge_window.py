"""summarize_judge_window 单测（R176 ②、R174，演进轮⑭ B99 波 A）：键集与顺序钉死／nrf24 窗的包级求和
（带注记的帧可判但不求和）／可判帧门槛／ESP32 的 err_delta／sim 行的帧级区间与模式兜底／
counter_reset 与 delta_overflow 不入任何和／强制不可比／空窗／基线窗／档窗的发射起止与
暴露帧／混合来源走样本数口径／非法入参拒收。

纯函数直测：行用 _row 手搭（normalize_kpi 的产出形状，本文件不调归一），发射区间是
写死的主机单调毫秒，不碰硬件、不读时钟、不落盘。区间断言直接调 wilson_interval 算
期望值（它的数值由 test_wilson_interval 对外部参考值钉住）。
"""
from __future__ import annotations

import re

import pytest

from src.execute_gb42590_protocol.summarize_judge_window import summarize_judge_window
from src.shared.frame_exposed import frame_exposed
from src.shared.wilson_interval import wilson_interval

#: 事件体键集（R176 ② 的 13 键＋exposed_frames）——断言用的就是这份顺序。
_KEYS = [
    "level_index",
    "level_db",
    "n_frames",
    "n_judged",
    "n_sent",
    "n_lost",
    "per_mean",
    "wilson95",
    "ci_basis",
    "comparable",
    "incomparable_reason",
    "tx_start_ts",
    "tx_stop_ts",
    "exposed_frames",
]

#: 档窗的档信息与已闭合的发射区间 [1000, 1500]（主机单调毫秒）。
_LEVEL = {"level_index": 3, "level_db": -60.0}
_CLOSED = {"tx_start_ts": 1000.0, "tx_stop_ts": 1500.0}

#: 基线窗：无档、无发射。
_BASELINE = {"level_index": None, "level_db": None}

#: nrf24 窗 7 行正常行各自的丢包增量（每行发 25）。
_NORMAL_LOSSES = (0, 1, 0, 2, 0, 0, 3)

#: 非法入参清单：(出错字段, 坏值)。基准入参合法（1 行 nrf24 正常行、_LEVEL、_CLOSED、
#: min_judged=1、burst），只把点名的字段换成坏值；10**400 是超出 float 范围的超大 int。
_BAD_VALUES = [
    # samples 非 list，或元素不是 dict。
    ("samples", ((), {}, None, "x", [1], [None], [{"judge_per": 0.0}, "x"])),
    # level 非 dict，或缺 level_index／level_db 键。
    ("level", (None, [], "x", {}, {"level_index": 0}, {"level_db": -60.0})),
    # level_index：bool、负数、float、非数值。
    ("level_index", (True, False, -1, 1.0, 0.0, "0", [0])),
    # level_db 非有限实数（None 合法，不在列）。
    (
        "level_db",
        (True, False, float("nan"), float("inf"), float("-inf"), "-60", [-60.0], 10**400),
    ),
    # span 非 dict，或缺 tx_start_ts。
    ("span", (123, "x", [], [1000.0, 1500.0], {}, {"tx_stop_ts": 1500.0})),
    # tx_start_ts 非有限实数。
    ("tx_start_ts", (None, True, float("nan"), float("inf"), "1000", 10**400)),
    # tx_stop_ts 非有限实数（None 合法＝发射中，不在列）。
    ("tx_stop_ts", (True, float("nan"), float("inf"), float("-inf"), "1500", 10**400)),
    # min_judged 非 int 或为负。
    ("min_judged", (True, -1, 1.0, "1", None)),
    # per_mean 非有限实数或在 [0, 1] 外（None 合法，不在列）。
    ("per_mean", (True, False, float("nan"), float("inf"), -0.1, 1.1, "0.1", [0.1], 10**400)),
    # incomparable_reason 空串或非 str。
    ("incomparable_reason", ("", 0, 1.5, [True], b"tx_aborted")),
    # 非法模式：由 frame_exposed 拒收（归一后不在白名单；非 str 同样 ValueError）。
    ("mode", ("quantum", "", " windows", "burstx", None, 1, True, b"window", ["window"])),
]


def _row(**overrides) -> dict:
    """手搭一行归一后的 KPI 行（normalize_kpi 的产出形状）：缺省是 nrf24 的正常可判行
    （发 25 丢 0、暴露、无窗注记），只换点名的键。"""
    row = {
        "judge_per": 0.0,
        "meta": {},
        "source": "nrf24",
        "sent_delta": 25,
        "lost_delta": 0,
        "exposed": True,
    }
    row.update(overrides)
    return row


def _without(row: dict, *keys: str) -> dict:
    """去掉点名键的行副本（键可缺的口径用）。"""
    return {key: value for key, value in row.items() if key not in keys}


def _sim_row(**overrides) -> dict:
    """sim 行：不带三格增量、不带帧到达时刻（exposed 为 None）；点名的键覆盖缺省。"""
    row = _row(source="sim", judge_per=0.1, exposed=None)
    row.update(overrides)
    return _without(row, "sent_delta", "lost_delta")


def _sim_window(count: int = 10) -> list[dict]:
    """count 行 sim 行。"""
    return [_sim_row() for _ in range(count)]


def _nrf24_window() -> list[dict]:
    """nrf24 窗 10 行：7 行正常（各发 25，丢包见 _NORMAL_LOSSES）＋1 行 blocked（可判、
    发 0 丢 5、带注记）＋2 行 no_delta（不可判）。"""
    rows = [_row(lost_delta=lost) for lost in _NORMAL_LOSSES]
    rows.append(
        _row(judge_per=1.0, sent_delta=0, lost_delta=5, meta={"per_note": "blocked"})
    )
    rows.extend(
        _row(judge_per=None, sent_delta=0, lost_delta=0, meta={"per_note": "no_delta"})
        for _ in range(2)
    )
    return rows


def _tag(value: object) -> str:
    """坏值压成用例 id 里的短标记（repr 去符号，负号记作 neg；超长截断）。"""
    raw = repr(value)
    head = "neg-" if raw.startswith("-") else ""
    text = re.sub(r"[^A-Za-z0-9]+", "-", raw).strip("-")[:16]
    return head + (text or "empty")


def _bad_rows() -> list:
    """把 _BAD_VALUES 展开成参数行：每行一个坏值。"""
    rows = []
    for field, values in _BAD_VALUES:
        for value in values:
            rows.append(pytest.param(field, value, id=f"{len(rows):02d}-{field}-{_tag(value)}"))
    return rows


# 可比性口径变体用到的三组行（样本数／帧数口径的边界形态）。
_UNJUDGED_SIM = [_sim_row(judge_per=None) for _ in range(3)]
_NO_SOURCE = [_without(_row(), "source")]
_UNJUDGED_NRF = [_row(judge_per=None, meta={"per_note": "no_delta"}) for _ in range(3)]


@pytest.mark.parametrize(
    "samples, level, span",
    [
        ([], _BASELINE, None),
        ([], _LEVEL, _CLOSED),
        ([_row()], _LEVEL, _CLOSED),
        ([_sim_row()], _BASELINE, None),
    ],
    ids=["empty_baseline", "empty_level", "nrf24_level", "sim_baseline"],
)
def test_judge_window_keys_are_exactly_fourteen_in_order(samples, level, span):
    """键集恰为 14 键且顺序钉死（R176 ② 键集）：空窗、基线窗、档窗一个样。"""
    event = summarize_judge_window(samples, level, span, min_judged=1, per_mean=0.1)

    assert list(event) == _KEYS
    assert len(event) == 14


def test_judge_window_nrf24_window_sums_only_ratio_valid_frames():
    """nrf24 窗 10 行：8 行可判（7 行正常＋1 行 blocked）、2 行 no_delta 不可判。包级求和
    只含那 7 行正常行（blocked 计入 n_judged、不计入 n_sent／n_lost），取包级区间；
    可判帧恰达门槛 8 → 可比。"""
    event = summarize_judge_window(_nrf24_window(), _LEVEL, dict(_CLOSED), min_judged=8)

    assert event == {
        "level_index": 3,
        "level_db": -60.0,
        "n_frames": 10,
        "n_judged": 8,
        "n_sent": 7 * 25,
        "n_lost": sum(_NORMAL_LOSSES),
        "per_mean": None,
        "wilson95": wilson_interval(sum(_NORMAL_LOSSES), 7 * 25),
        "ci_basis": "packets",
        "comparable": True,
        "incomparable_reason": None,
        "tx_start_ts": 1000.0,
        "tx_stop_ts": 1500.0,
        "exposed_frames": 10,
    }


def test_judge_window_below_min_judged_is_incomparable_but_interval_still_computed():
    """同样的窗只有 6 行可判（5 行正常＋blocked）、门槛 8 → 不可比，
    incomparable_reason="insufficient_judged_frames"；区间照算（可判帧门槛只管可比性）。
    窗共 8 行：6 行可判＋2 行 no_delta。"""
    full = _nrf24_window()
    window = full[:5] + full[7:]
    lost = sum(_NORMAL_LOSSES[:5])

    event = summarize_judge_window(window, _LEVEL, dict(_CLOSED), min_judged=8)

    assert event["n_frames"] == 8
    assert event["n_judged"] == 6
    assert event["n_sent"] == 5 * 25
    assert event["n_lost"] == lost
    assert event["ci_basis"] == "packets"
    assert event["wilson95"] == wilson_interval(lost, 5 * 25)
    assert event["comparable"] is False
    assert event["incomparable_reason"] == "insufficient_judged_frames"


@pytest.mark.parametrize(
    "min_judged, comparable, reason",
    [
        (0, True, None),
        (7, True, None),
        (8, True, None),
        (9, False, "insufficient_judged_frames"),
    ],
    ids=["zero", "below_n_judged", "equal_n_judged", "above_n_judged"],
)
def test_judge_window_min_judged_threshold_is_inclusive(min_judged, comparable, reason):
    """帧数口径 n_judged ≥ min_judged：恰等（8 对 8）可比，差一帧（7 对 8）不可比。"""
    event = summarize_judge_window(_nrf24_window(), _LEVEL, dict(_CLOSED), min_judged=min_judged)

    assert event["comparable"] is comparable
    assert event["incomparable_reason"] == reason


def test_judge_window_esp32_lost_delta_falls_back_to_err_delta():
    """ESP32 链路只有 err_delta：lost_delta 为 None 或缺时 n_lost = Σ err_delta；两格皆空的
    行可判但不可求和。lost_delta 在位则优先于 err_delta。"""
    rows = [
        _row(source="esp32", sent_delta=40, lost_delta=None, err_delta=3),
        _without(_row(source="esp32", sent_delta=40, err_delta=1), "lost_delta"),
        _row(source="esp32", sent_delta=50, lost_delta=None, err_delta=None),
    ]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=3)

    assert event["n_judged"] == 3
    assert event["n_lost"] == sum(row.get("err_delta") or 0 for row in rows) == 4
    assert event["n_sent"] == 80
    assert event["ci_basis"] == "packets"

    event = summarize_judge_window(
        [_row(source="esp32", sent_delta=40, lost_delta=2, err_delta=9)],
        _LEVEL,
        dict(_CLOSED),
        min_judged=1,
    )

    assert event["n_lost"] == 2


@pytest.mark.parametrize("mode", ["window", "burst"])
def test_judge_window_sim_rows_use_frame_level_interval(mode):
    """sim 行（不带增量、exposed 为 None）：n_sent／n_lost 皆 None → 帧级区间
    wilson_interval(per_mean × 10, 10)；样本数口径下 min_judged 不参与 → 可比；
    exposed 为 None 的行按模式兜底：window→计入、burst→不计入。"""
    event = summarize_judge_window(
        _sim_window(), _LEVEL, dict(_CLOSED), min_judged=8, mode=mode, per_mean=0.1
    )

    assert event["n_frames"] == 10
    assert event["n_judged"] == 10
    assert event["n_sent"] is None
    assert event["n_lost"] is None
    assert event["per_mean"] == 0.1
    assert event["ci_basis"] == "frames"
    assert event["wilson95"] == wilson_interval(0.1 * 10, 10)
    assert event["comparable"] is True
    assert event["incomparable_reason"] is None
    assert event["exposed_frames"] == (10 if mode == "window" else 0)


def test_judge_window_reset_and_overflow_rows_never_enter_sums():
    """counter_reset 行（增量为负）与 delta_overflow、counter_reset_err 行（judge_per 皆
    None）不计入任何和：n_judged、n_sent、n_lost 只含那 1 行正常行。"""
    rows = [
        _row(lost_delta=1),
        _row(
            judge_per=None, sent_delta=-3, lost_delta=-1, meta={"per_note": "counter_reset"}
        ),
        _row(
            judge_per=None, sent_delta=10, lost_delta=25, meta={"per_note": "delta_overflow"}
        ),
        _row(
            judge_per=None,
            source="esp32",
            sent_delta=-5,
            err_delta=-2,
            meta={"per_note": "counter_reset_err"},
        ),
    ]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=1)

    assert event["n_frames"] == 4
    assert event["n_judged"] == 1
    assert event["n_sent"] == 25
    assert event["n_lost"] == 1
    assert event["wilson95"] == wilson_interval(1, 25)


@pytest.mark.parametrize(
    "note", ["blocked", "no_delta", "counter_reset", "counter_reset_err", "delta_overflow"]
)
def test_judge_window_noted_judged_row_is_judged_but_not_summed(note):
    """带窗注记的行可判、但不进包级求和。这一行故意给成数值上完全可求和（发 40 丢 20）
    且 judge_per 在位——只有窗注记这一条规则能把它挡在求和之外。"""
    rows = [
        _row(lost_delta=1),
        _row(judge_per=0.5, sent_delta=40, lost_delta=20, meta={"per_note": note}),
    ]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=2)

    assert event["n_judged"] == 2
    assert event["n_sent"] == 25
    assert event["n_lost"] == 1


@pytest.mark.parametrize(
    # None＝该行不带 meta 键。
    "meta",
    [{}, {"per_note": ""}, {"per_note": None}, None],
    ids=["no_per_note_key", "empty_string", "none", "no_meta_key"],
)
def test_judge_window_falsy_per_note_counts_as_ratio_valid(meta):
    """窗注记为假（缺键、空串、None）或 meta 整个缺 → 该行是比值有效行，照常求和。"""
    row = _without(_row(lost_delta=4), "meta") if meta is None else _row(lost_delta=4, meta=meta)

    event = summarize_judge_window([row], _LEVEL, dict(_CLOSED), min_judged=1)

    assert event["n_sent"] == 25
    assert event["n_lost"] == 4


@pytest.mark.parametrize(
    "overrides",
    [
        {"sent_delta": None},
        {"sent_delta": 10, "lost_delta": 25},
        {"sent_delta": -1, "lost_delta": 0},
        {"lost_delta": -1},
        {"sent_delta": 25.0, "lost_delta": 0},
        {"sent_delta": 25, "lost_delta": True},
        {"sent_delta": True, "lost_delta": 0},
    ],
    ids=[
        "no_sent_delta",
        "lost_above_sent",
        "negative_sent",
        "negative_lost",
        "float_delta",
        "bool_lost",
        "bool_sent",
    ],
)
def test_judge_window_rows_without_valid_integer_deltas_are_not_summed(overrides):
    """比值有效行还要「两个增量都是 int（bool 不算）、sent ≥ 0、0 ≤ lost ≤ sent」才进包级
    求和；不满足的行可判照计，只是不求和。"""
    rows = [_row(lost_delta=1), _row(judge_per=0.5, **overrides)]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=2)

    assert event["n_judged"] == 2
    assert event["n_sent"] == 25
    assert event["n_lost"] == 1


def test_judge_window_no_summable_row_gives_none_sums():
    """一行可求和的都没有 → n_sent／n_lost 皆 None；有 per_mean 则落帧级区间。"""
    rows = [_row(sent_delta=None), _row(sent_delta=10, lost_delta=25)]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=2, per_mean=0.25)

    assert event["n_sent"] is None
    assert event["n_lost"] is None
    assert event["ci_basis"] == "frames"
    assert event["wilson95"] == wilson_interval(0.25 * 2, 2)


def test_judge_window_zero_sent_sum_falls_back_to_frame_level_interval():
    """可求和的行都在、但发包增量全为 0：n_sent=0（不是 None），包级区间无从算 → 帧级区间。"""
    rows = [_row(judge_per=0.0, sent_delta=0, lost_delta=0) for _ in range(4)]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=4, per_mean=0.0)

    assert event["n_sent"] == 0
    assert event["n_lost"] == 0
    assert event["ci_basis"] == "frames"
    assert event["wilson95"] == wilson_interval(0.0, 4)


@pytest.mark.parametrize("reason", ["tx_aborted", "insufficient_samples", "tx_watchdog"])
def test_judge_window_forced_incomparable_reason_wins(reason):
    """强制不可比原因最高优先：comparable=False、原因原样透出；其余汇总不变（可判帧够、
    区间照算）。原因不写死枚举——后续批的 "tx_watchdog" 照收。"""
    event = summarize_judge_window(
        _nrf24_window(), _LEVEL, dict(_CLOSED), min_judged=8, incomparable_reason=reason
    )

    assert event["comparable"] is False
    assert event["incomparable_reason"] == reason
    assert event["n_judged"] == 8
    assert event["ci_basis"] == "packets"
    assert event["wilson95"] == wilson_interval(sum(_NORMAL_LOSSES), 7 * 25)


@pytest.mark.parametrize("level", [_LEVEL, _BASELINE], ids=["level", "baseline"])
@pytest.mark.parametrize("span", [None, _CLOSED], ids=["no_span", "closed_span"])
@pytest.mark.parametrize("mode", ["burst", "window"])
def test_judge_window_empty_window_returns_zero_summary(level, span, mode):
    """空窗（samples=[]）不抛：n_frames=0、n_judged=0、n_sent／n_lost 皆 None、
    wilson95=[None, None]、ci_basis=None、comparable=False、
    incomparable_reason="insufficient_samples"。"""
    event = summarize_judge_window([], level, span, min_judged=8, mode=mode)

    assert list(event) == _KEYS
    assert event["n_frames"] == 0
    assert event["n_judged"] == 0
    assert event["n_sent"] is None
    assert event["n_lost"] is None
    assert event["per_mean"] is None
    assert event["wilson95"] == [None, None]
    assert event["ci_basis"] is None
    assert event["comparable"] is False
    assert event["incomparable_reason"] == "insufficient_samples"
    assert event["exposed_frames"] == 0


def test_judge_window_baseline_window_has_no_level_and_no_span():
    """基线窗：level 两键皆 None、无发射区间 → level_index／level_db／tx_start_ts／tx_stop_ts
    都是 None；3 行可判达门槛 3 → 可比。"""
    rows = [_row(lost_delta=1) for _ in range(3)]

    event = summarize_judge_window(rows, _BASELINE, None, min_judged=3, per_mean=1 / 3)

    assert event["level_index"] is None
    assert event["level_db"] is None
    assert event["tx_start_ts"] is None
    assert event["tx_stop_ts"] is None
    assert event["n_sent"] == 75
    assert event["n_lost"] == 3
    assert event["ci_basis"] == "packets"
    assert event["wilson95"] == wilson_interval(3, 75)
    assert event["comparable"] is True
    assert event["incomparable_reason"] is None


def test_judge_window_passes_level_and_span_through_unchanged():
    """档窗：level 与发射起止原样透出（int 不转 float，同一对象）；发射中
    （tx_stop_ts 为 None）则 tx_stop_ts 透出 None。"""
    level = {"level_index": 0, "level_db": -60}
    span = {"tx_start_ts": 1000, "tx_stop_ts": 1500}

    event = summarize_judge_window([_row()], level, span, min_judged=1)

    assert event["level_index"] == 0 and type(event["level_index"]) is int
    assert event["level_db"] == -60 and type(event["level_db"]) is int
    assert event["tx_start_ts"] is span["tx_start_ts"]
    assert event["tx_stop_ts"] is span["tx_stop_ts"]

    event = summarize_judge_window(
        [_row()], _LEVEL, {"tx_start_ts": 2000.5, "tx_stop_ts": None}, min_judged=1
    )

    assert event["tx_start_ts"] == 2000.5
    assert event["tx_stop_ts"] is None


@pytest.mark.parametrize("mode, expected", [("window", 4), ("burst", 2)])
def test_judge_window_counts_exposed_frames_with_mode_fallback_for_none(mode, expected):
    """exposed True／False／None 混合：True 计入、False 不计入、None（含键缺）按模式兜底
    ——window 计入、burst 不计入。"""
    rows = [
        _row(exposed=True),
        _row(exposed=False),
        _row(exposed=None),
        _row(exposed=True),
        _without(_row(), "exposed"),
    ]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=5, mode=mode)

    assert event["exposed_frames"] == expected


@pytest.mark.parametrize(
    "mode, expected",
    [
        ("window", 2),
        (" Window ", 2),
        ("WINDOW", 2),
        ("burst", 0),
        (" Burst ", 0),
        ("BURST", 0),
    ],
)
@pytest.mark.parametrize("span", [None, _CLOSED], ids=["no_emission", "closed_span"])
def test_judge_window_none_exposed_follows_normalized_mode(span, mode, expected):
    """模式的大小写／空白变体照常归一（合法值与归一方式同 frame_exposed）；无帧到达
    时刻的行按模式兜底——只在窗内有发射时：有发射区间 window→全计入、burst→不计入。
    无发射（基线窗，span=None）两种模式都是 0：基线帧不可能与任何发射区间重叠
    （B99 批间门处置·对抗 I-1：此前 window 模式下基线事件把暴露帧数报成全部帧数）。"""
    event = summarize_judge_window(
        _sim_window(2), _LEVEL, span, min_judged=0, mode=mode, per_mean=0.0
    )

    assert event["exposed_frames"] == (expected if span is not None else 0)


def test_judge_window_mixed_sources_use_sample_count_basis():
    """nrf24 行＋sim 行混合 → 样本数口径：可判帧门槛不生效（2 行可判 < 8 仍可比）。"""
    rows = [_row(), _sim_row()]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=8, per_mean=0.05)

    assert event["n_frames"] == 2
    assert event["n_judged"] == 2
    assert event["comparable"] is True
    assert event["incomparable_reason"] is None


@pytest.mark.parametrize(
    "samples, per_mean, min_judged, comparable, reason",
    [
        # 样本数口径：有可判行但没有可用均值 → 不可比。
        (_sim_window(), None, 0, False, "insufficient_samples"),
        # 样本数口径：均值在位但没有可判行 → 不可比。
        (_UNJUDGED_SIM, 0.1, 0, False, "insufficient_samples"),
        # 行缺 source：无从认定帧数口径 → 样本数口径（门槛 8 不生效；0.0 是合法均值）。
        (_NO_SOURCE, 0.0, 8, True, None),
        # 帧数口径：没有可判行 → insufficient_judged_frames（哪怕均值在位）。
        (_UNJUDGED_NRF, 0.1, 1, False, "insufficient_judged_frames"),
    ],
    ids=[
        "sample_basis_no_per_mean",
        "sample_basis_no_judged_row",
        "no_source_key_is_sample_basis",
        "frame_basis_no_judged_row",
    ],
)
def test_judge_window_comparability_basis_variants(
    samples, per_mean, min_judged, comparable, reason
):
    """可比性按口径判：样本数口径看「有可判行且有均值」，帧数口径看门槛；不可比的
    三例都没有区间（ci_basis=None、wilson95=[None, None]）。"""
    event = summarize_judge_window(samples, _LEVEL, dict(_CLOSED), min_judged, per_mean=per_mean)

    assert event["comparable"] is comparable
    assert event["incomparable_reason"] == reason
    if reason is not None:
        assert event["ci_basis"] is None
        assert event["wilson95"] == [None, None]


def test_judge_window_accepts_legal_edge_inputs():
    """合法入参不抛：整数的 level_db／发射起止（不转 float 也收）、per_mean 取 0 与 1、
    min_judged=0。"""
    level = {"level_index": 0, "level_db": -60}
    span = {"tx_start_ts": 1000, "tx_stop_ts": 1500}

    event = summarize_judge_window([_row()], level, span, min_judged=0, per_mean=0)
    assert event["per_mean"] == 0

    event = summarize_judge_window([_row()], level, span, min_judged=0, per_mean=1)
    assert event["per_mean"] == 1


@pytest.mark.parametrize("field, bad", _bad_rows())
def test_judge_window_rejects_bad_inputs(field, bad):
    """非法入参→ValueError 且消息点名出错字段：samples 非 list 或含非 dict 行、level 非
    dict 或缺键、level_index／level_db 非法、span 非 dict 或缺 tx_start_ts、发射起止非
    有限实数、min_judged 非 int 或为负、per_mean 非法、incomparable_reason 空或非 str、
    非法模式（经 frame_exposed 抛出）。基准入参合法，只换点名字段。"""
    args = {
        "samples": [_row()],
        "level": dict(_LEVEL),
        "span": dict(_CLOSED),
        "min_judged": 1,
        "mode": "burst",
    }
    assert summarize_judge_window(**args)["n_frames"] == 1

    if field in ("level_index", "level_db"):
        args["level"][field] = bad
    elif field in ("tx_start_ts", "tx_stop_ts"):
        args["span"][field] = bad
    else:
        args[field] = bad

    with pytest.raises(ValueError) as excinfo:
        summarize_judge_window(**args)

    assert field in str(excinfo.value)


@pytest.mark.parametrize("span", [None, _CLOSED], ids=["no_span", "closed_span"])
@pytest.mark.parametrize("bad", ["quantum", "", None, 1, True, ["window"]])
def test_judge_window_invalid_mode_is_raised_by_frame_exposed(span, bad):
    """非法模式由 frame_exposed 抛出、原样上抛：消息与直接调它逐字相同。"""
    with pytest.raises(ValueError) as direct:
        frame_exposed(None, None, span, bad)
    with pytest.raises(ValueError) as via:
        summarize_judge_window([_row()], _LEVEL, span, min_judged=1, mode=bad)

    assert str(via.value) == str(direct.value)
    assert "mode" in str(via.value)


def test_judge_window_zero_judged_is_incomparable_even_with_zero_gate():
    """主会话补（B99）：门槛为 0 时可判帧为 0 的窗仍不可比——可比至少要有一帧可判
    （否则会出现 comparable=True 而 wilson95=[None, None] 的自相矛盾事件）。"""
    silent = [_row(judge_per=None, sent_delta=0, lost_delta=0) for _ in range(10)]  # 全 no_delta

    event = summarize_judge_window(silent, _LEVEL, dict(_CLOSED), min_judged=0)

    assert event["n_frames"] == 10 and event["n_judged"] == 0
    assert event["comparable"] is False
    assert event["incomparable_reason"] == "insufficient_judged_frames"
    # 对照：门槛 0、恰一帧可判 → 可比
    one_judged = [_row()] + silent[1:]
    assert (
        summarize_judge_window(one_judged, _LEVEL, dict(_CLOSED), min_judged=0)["comparable"]
        is True
    )


@pytest.mark.parametrize("blank", ["", " ", "   ", "\t\n"])
def test_judge_window_blank_incomparable_reason_rejected(blank):
    """主会话补（B99）：强制不可比原因须为非空 str——纯空白串拒收。"""
    with pytest.raises(ValueError) as excinfo:
        summarize_judge_window(
            [_row()], _LEVEL, None, min_judged=1, incomparable_reason=blank
        )

    assert "incomparable_reason" in str(excinfo.value)


def test_judge_window_frames_interval_uses_judged_count_not_frame_count():
    """主会话补（B99 批间门处置·对抗 M-5）：帧级区间的 n 取可判帧数而不是窗内帧数——
    10 行里 6 行可判、无可求和增量、per_mean=0.2 → wilson95 == wilson_interval(0.2×6, 6)
    （把 n 换成 n_frames=10 的变异体在本例必红）。"""
    rows = [_row(judge_per=0.2, sent_delta=None, lost_delta=None) for _ in range(6)]
    rows += [_row(judge_per=None, sent_delta=0, lost_delta=0) for _ in range(4)]

    event = summarize_judge_window(rows, _LEVEL, dict(_CLOSED), min_judged=1, per_mean=0.2)

    assert event["n_frames"] == 10 and event["n_judged"] == 6
    assert event["ci_basis"] == "frames"
    assert event["wilson95"] == wilson_interval(0.2 * 6, 6)
    assert event["wilson95"] != wilson_interval(0.2 * 10, 10)
