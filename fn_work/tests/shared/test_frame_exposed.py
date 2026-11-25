"""frame_exposed 单测（R176，演进轮⑭ B98+ 波 A）：样本无帧到达时刻按模式兜底／无发射区间为
False／已闭合发射区间的重叠边界／发射中终点取此刻／给了上一帧到达时刻则不回推标称帧周期／
非法入参拒收。

纯函数直测，时间戳一律为主机单调毫秒（与 record_emission_span 同域）。发射中的终点
「此刻」取自模块的 time.monotonic()：用受控时钟对象换掉模块的 time（写法同
test_make_failure_cb_window 的 _TickClock），用例不依赖真实时钟读数。
"""
from __future__ import annotations

import re
import time

import pytest

from src.shared import frame_exposed as frame_module
from src.shared.frame_exposed import frame_exposed

#: 已闭合的发射区间 [1000, 1500]（主机单调毫秒）——重叠边界用例的基准。
_CLOSED = {"tx_start_ts": 1000.0, "tx_stop_ts": 1500.0}

#: 非法入参清单：(出错字段, 坏值)。基准入参合法（frame_ts=1000、上一帧缺、发射区间
#: _CLOSED、burst），只把点名的字段换成坏值。
_BAD_VALUES = [
    # 非法模式：归一后不在白名单（大小写/空白变体救不了拼错的值）；非 str 同样
    # ValueError，不抛 TypeError。
    (
        "mode",
        ("quantum", "", " windows", "burstx", None, 1, True, b"window", ["window"]),
    ),
    # frame_ts 非有限实数。
    (
        "frame_ts",
        (True, False, float("nan"), float("inf"), float("-inf"), "x", [1000.0]),
    ),
    # prev_frame_ts：大于 frame_ts，或非有限实数。
    ("prev_frame_ts", (1000.5, True, float("nan"), float("inf"), "x")),
    # span 非 dict。
    ("span", (123, "x", [], [1000.0, 1500.0])),
    # span 缺 tx_start_ts。
    ("span", ({}, {"tx_stop_ts": 1500.0})),
    # tx_start_ts 非有限实数。
    ("tx_start_ts", (True, float("nan"), float("inf"), "1000", None)),
    # tx_stop_ts 非有限实数（None 合法＝发射中，不在列）。
    ("tx_stop_ts", (True, float("nan"), float("inf"), float("-inf"), "1500")),
]


def _tag(value: object) -> str:
    """坏值压成用例 id 里的短标记（repr 去符号，负号记作 neg）；id 另带全局序号。"""
    raw = repr(value)
    head = "neg-" if raw.startswith("-") else ""
    text = re.sub(r"[^A-Za-z0-9]+", "-", raw).strip("-")
    return head + (text or "empty")


def _bad_rows() -> list:
    """把 _BAD_VALUES 展开成参数行：每行一个坏值。"""
    rows = []
    for field, values in _BAD_VALUES:
        for value in values:
            rows.append(
                pytest.param(field, value, id=f"{len(rows):02d}-{field}-{_tag(value)}")
            )
    return rows


class _Clock:
    """受控时钟：monotonic 读数由用例给定（主机单调毫秒），其余属性透传真 time。"""

    def __init__(self, now_ms: float) -> None:
        self.now_ms = now_ms

    def monotonic(self) -> float:
        return self.now_ms / 1000.0

    def __getattr__(self, name: str):
        return getattr(time, name)


@pytest.mark.parametrize(
    "mode, expected",
    [
        ("window", True),
        (" Window ", True),
        ("WINDOW", True),
        ("wInDoW", True),
        ("burst", False),
        (" Burst ", False),
        ("BURST", False),
        ("bUrSt", False),
    ],
)
@pytest.mark.parametrize("span", [None, _CLOSED], ids=["no_span", "closed_span"])
def test_frame_exposed_no_frame_ts_follows_mode(span, mode, expected):
    """样本无帧到达时刻（frame_ts 为 None）无从判重叠，按模式兜底：window→True、
    burst→False；模式的大小写／空白变体同样归一。有无发射区间不改变这一兜底。"""
    assert frame_exposed(None, None, span, mode) is expected


@pytest.mark.parametrize(
    "frame_ts, prev_frame_ts",
    [(1200.0, None), (1200.0, 1100.0), (900.0, None)],
    ids=["inside", "inside_with_prev", "before_tx_start"],
)
@pytest.mark.parametrize("mode", ["window", "burst"])
def test_frame_exposed_no_span_is_false(mode, frame_ts, prev_frame_ts):
    """无发射区间（span 为 None）→False，与模式无关：window 的兜底只在样本无帧到达
    时刻时才生效——帧有到达时刻而无发射区间即不暴露，到达时刻落在「若有发射区间
    本会重叠」的位置与否结论同。"""
    assert frame_exposed(frame_ts, prev_frame_ts, None, mode) is False


@pytest.mark.parametrize(
    "frame_ts, prev_frame_ts, expected",
    [
        (900.0, None, False),  # 回推区间 [400, 900]：整段早于发射起点
        (1200.0, None, True),  # 回推区间 [700, 1200]：跨过发射起点
        (1500.0, None, True),  # 回推区间 [1000, 1500]：帧恰在发射终点到达，等号通过
        (1501.0, 1490.0, True),  # 给了上一帧：区间 [1490, 1501] 与发射区间有重叠
        (1600.0, 1550.0, False),  # 给了上一帧：区间 [1550, 1600] 整段晚于发射终点
        # 钉住回推长度恰为标称帧周期 500 ms（B98+ 主会话补，子代理指出原用例不钉长度——
        # 回推成 250 ms 也照样绿）：到达 2000 的回推区间 [1500, 2000] 触到发射终点→True；
        # 到达 2001 的回推区间 [1501, 2001] 差一毫秒够不着→False。
        (2000.0, None, True),
        (2001.0, None, False),
    ],
    ids=[
        "before_tx_start",
        "crosses_tx_start",
        "arrives_at_tx_stop",
        "prev_overlaps",
        "after_tx_stop",
        "nominal_lookback_touches_tx_stop",
        "nominal_lookback_misses_tx_stop",
    ],
)
def test_frame_exposed_closed_interval_overlap(frame_ts, prev_frame_ts, expected):
    """发射区间 [1000, 1500]（已闭合）下按闭区间判重叠：缺上一帧按标称帧周期 500 ms
    回推；帧恰在发射终点到达算暴露（等号通过）；给了上一帧到达时刻则以其为区间起点。"""
    assert frame_exposed(frame_ts, prev_frame_ts, dict(_CLOSED)) is expected


@pytest.mark.parametrize(
    "frame_ts, prev_frame_ts, now_ms, expected",
    [
        (900.0, None, 1200.0, False),
        (1300.0, 1100.0, 1050.0, False),
        (1300.0, 1100.0, 1100.0, True),
        (1300.0, 1100.0, 1200.0, True),
        (1300.0, 1100.0, 1400.0, True),
    ],
    ids=[
        "frame_before_tx_start",
        "now_before_frame_interval",
        "now_at_frame_interval_start",
        "now_inside_frame_interval",
        "now_after_frame_arrival",
    ],
)
def test_frame_exposed_open_span_uses_now(monkeypatch, frame_ts, prev_frame_ts, now_ms, expected):
    """发射中（tx_stop_ts 为 None）：发射终点取此刻（模块 time 的 monotonic 读数，由
    受控时钟给定）。帧到达 900 早于发射起点 1000→False（此刻已过起点也不算）。帧区间
    固定为 [1100, 1300]（发射起点 1000 在其前，结论只由「此刻」决定）：此刻 1050 早于
    区间起点→False；此刻到了区间起点（1100，等号通过）或之后（1200、1400）→True。"""
    monkeypatch.setattr(frame_module, "time", _Clock(now_ms))

    assert (
        frame_exposed(frame_ts, prev_frame_ts, {"tx_start_ts": 1000.0, "tx_stop_ts": None})
        is expected
    )


def test_frame_exposed_prev_frame_gap_wins_over_nominal():
    """给了 prev_frame_ts 时帧区间以其为起点，不再按标称帧周期回推。"""
    # 正例：帧到达 1600、上一帧 1100——区间 [1100, 1600] 与发射区间 [1000, 1500] 有
    # 重叠→True（按回推恰同为此区间，本例不辨两者）。
    assert frame_exposed(1600.0, 1100.0, dict(_CLOSED)) is True

    # 结论相反的一例把「用上一帧、不回推」锁住：发射 [1000, 1050]，帧到达 1300——
    # 回推区间 [800, 1300] 与发射区间重叠→True；给了上一帧 1100 则区间 [1100, 1300]
    # 整段晚于发射终点→False。
    short = {"tx_start_ts": 1000.0, "tx_stop_ts": 1050.0}
    assert frame_exposed(1300.0, None, short) is True
    assert frame_exposed(1300.0, 1100.0, short) is False


@pytest.mark.parametrize("field, bad", _bad_rows())
def test_frame_exposed_rejects_bad_inputs(field, bad):
    """非法入参→ValueError 且消息点名出错字段：非法模式、frame_ts 非有限实数（bool、
    NaN、inf、"x"）、prev_frame_ts 大于 frame_ts 或非有限实数、span 非 dict、span 缺
    tx_start_ts 或其非有限实数、tx_stop_ts 非有限实数。基准入参合法，只换点名字段。
    对照（等号不拒）：上一帧到达时刻恰等于本帧——冻结时钟下相邻两帧同戳即此形态。"""
    assert frame_exposed(1000.0, 1000.0, dict(_CLOSED)) is True

    args = {"frame_ts": 1000.0, "prev_frame_ts": None, "span": dict(_CLOSED), "mode": "burst"}
    if field in ("tx_start_ts", "tx_stop_ts"):
        args["span"][field] = bad
    else:
        args[field] = bad

    with pytest.raises(ValueError) as excinfo:
        frame_exposed(**args)

    assert field in str(excinfo.value)
