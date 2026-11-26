"""wait_for_link_ready 单测（R181、演进轮⑭ B101；B105·R182 判据加固）：流首帧不作连通帧、只定
计数基线（绝对计数／增量 0／counter_reset 一律跳过）／陈旧突发后连通／首帧之后流终结或一直
空拍到截止→未连通／零增量前缀后连通／计数回退注记跳过／恒出零增量帧到超时／活跃串口流空等
后连通与一直无帧到超时／帧流终结立即未连通／坏 sent_delta 按不满足计／非 dict 帧
TypeError／入参校验先于取帧／取帧异常原样上抛／返回键集恰两个。

无硬件：dut 流一律是合成对象（脚本流、per-tick 串口流），不开串口、不发射。计时用例用
短超时；下界靠行为本身保证（到截止才返回、帧到了才返回），上界留调度余量，不依赖精确
计时。小睡节拍（至多 0.05 秒、不越过截止）另用假时钟做确定性验证。

B105·R182（2026-11-26）判据加固——流首帧不作连通帧：串口驱动给流首帧带的是绝对计数
（流首基线取 0），开串口瞬间又常先到一段“陈旧突发”（同一条 KPI 行重复几百遍，流首帧带
绝对计数），改前它恰好满足连通判据→假连通，随后的基线窗被突发里增量 0 的不可判帧填满
而拒收。受检帧（计数回退注记帧、坏 sent_delta 帧、其余注记帧）因此一律放在第二位起——
放在流首帧位的话它被无条件跳过，用例就不再检验它了。
"""
from __future__ import annotations

import inspect
import itertools
import math
import time
from collections.abc import Iterable, Iterator

import pytest

import src.wait_for_link_ready.wait_for_link_ready as _wait_module
from src.wait_for_link_ready.wait_for_link_ready import wait_for_link_ready

#: 短超时（秒）：验“到截止才返回”的用例。
_SHORT_TIMEOUT_S = 0.3
#: 长超时（秒）：验“远早于超时就返回”的用例。
_LONG_TIMEOUT_S = 2.0
#: “立即返回”的上界（秒）：远小于 _LONG_TIMEOUT_S，留出调度抖动。
_FAST_S = 0.3
#: 截止类断言的上界余量（秒）：实际经过时长可略超超时值，覆盖调度抖动。
_SLACK_S = 0.3
#: 浮点比较余量（秒）：截止时刻经一次浮点加法，实际经过时长可能比超时值小几个 ulp。
_EPS_S = 1e-6
#: 活跃串口流首帧延迟（秒）。
_WAKE_S = 0.3
#: 防挂死阀门（秒）：合成流建流后晚于它仍被取帧即抛 AssertionError——被测函数没按预期
#: 返回时用例变红，而不是挂死整套。
_VALVE_S = 5.0
#: 两条链路的参数化 id（与 _FRAME_MAKERS 一一对应）。
_LINK_IDS = ["nrf24", "esp32"]
#: 流首帧的绝对计数（驱动流首基线取 0：首帧增量即其绝对读数）——B105·R182 的现场形态。
_ABS_COUNT = 12345
#: 陈旧突发里重复的 KPI 行数（现场实测约 5.4 KB、同一条行重复几百遍；这里取有代表性的 20）。
_STALE_BURST_ROWS = 20


def _nrf_frame(sent_delta: int, per_note: str | None = None) -> dict:
    """nrf24 链路的原始 KPI 样本（键集镜像 drive_nrf24_link：per_note 仅有注记时带键）。"""
    frame = {
        "timestamp_ms": 1000.0,
        "link": "nrf24",
        "per_raw": 0.0,
        "retries": 0,
        "rpd": True,
        "sent_delta": sent_delta,
        "lost_delta": 0,
        "frame_ts": 1.0,
    }
    if per_note is not None:
        frame["per_note"] = per_note
    return frame


def _esp_frame(sent_delta: int, per_note: str | None = None) -> dict:
    """esp32 链路的原始 KPI 样本（键集镜像 drive_esp32_link：per_note 仅有注记时带键）。"""
    frame = {
        "timestamp_ms": 1000.0,
        "link": "esp32",
        "seq": 1,
        "per_raw": 0.0,
        "per_cum": 0.0,
        "retries": 0,
        "rssi_dbm": -50.0,
        "source": "esp32",
        "sent_delta": sent_delta,
        "err_delta": 0,
        "frame_ts": 1.0,
    }
    if per_note is not None:
        frame["per_note"] = per_note
    return frame


_FRAME_MAKERS = [_nrf_frame, _esp_frame]


class _FakeStream:
    """合成 dut 流的公共部分（无硬件）：取帧计数与防挂死阀门。

    calls 记 next() 被调的次数（含空取），consumed 记真正给出的帧数。晚于 stop_at 还被
    取帧即抛 AssertionError（stop_at 缺省＝建流后 _VALVE_S 秒）。
    """

    def __init__(self, stop_at: float | None = None) -> None:
        self.calls = 0
        self.consumed = 0
        self._stop_at = time.monotonic() + _VALVE_S if stop_at is None else stop_at

    def __iter__(self) -> "_FakeStream":
        return self

    def _admit(self) -> None:
        """每次 next() 的入口：计数并查阀门。"""
        self.calls += 1
        if time.monotonic() > self._stop_at:
            raise AssertionError("被测函数过了截止仍在取帧：没有按预期返回")


class _ScriptStream(_FakeStream):
    """脚本流（镜像 lines/sim 生成器流的耗尽语义，不带 per_tick_idle）。

    逐次 next() 给出 frames 的下一帧，取完恒抛 StopIteration；frames 可以是无限流。
    """

    def __init__(self, frames: Iterable[object], stop_at: float | None = None) -> None:
        super().__init__(stop_at)
        self._frames: Iterator[object] = iter(frames)

    def __next__(self) -> object:
        self._admit()
        frame = next(self._frames)
        self.consumed += 1
        return frame


class _SerialIdleStream(_FakeStream):
    """活跃串口流（per-tick 语义，镜像驱动 _LinkSampleStream）。

    首拍起 delay_s 秒内每拍 next() 都抛 StopIteration 且 per_tick_idle 在位（本拍无帧、
    流还活着），到点后给出 frames 的下一帧；delay_s 给 inf 即一直无帧。
    """

    per_tick_idle = True

    def __init__(
        self, frames: Iterable[object], delay_s: float, stop_at: float | None = None
    ) -> None:
        super().__init__(stop_at)
        self._frames: Iterator[object] = iter(frames)
        self._delay_s = delay_s
        self._ready_at: float | None = None  # 首拍才起算（镜像驱动：首次取帧才开串口）

    def __next__(self) -> object:
        self._admit()
        now = time.monotonic()
        if self._ready_at is None:
            self._ready_at = now + self._delay_s
        if now < self._ready_at:
            raise StopIteration
        frame = next(self._frames)
        self.consumed += 1
        return frame


class _SerialEndStream(_FakeStream):
    """终结的串口流（镜像驱动 _finish 的收尾）。

    先交出 frames 的帧（缺省没有），再空等 idle_ticks 拍（每拍抛 StopIteration、
    per_tick_idle 在位），随后把 per_tick_idle 翻 False 再抛 StopIteration，此后恒如此。
    """

    def __init__(
        self, idle_ticks: int, frames: Iterable[object] = (), stop_at: float | None = None
    ) -> None:
        super().__init__(stop_at)
        self._frames: list[object] = list(frames)
        self._next_index = 0  # 下一帧在 _frames 里的下标（＝已交出的帧数）
        self._idle_ticks = idle_ticks
        self.per_tick_idle = True

    def __next__(self) -> object:
        self._admit()
        if self._next_index < len(self._frames):
            frame = self._frames[self._next_index]
            self._next_index += 1
            self.consumed += 1
            return frame
        if self.calls > self._next_index + self._idle_ticks:
            self.per_tick_idle = False  # 终态（交完帧之后再空等满 idle_ticks 拍）
        raise StopIteration


class _SerialGapStream(_FakeStream):
    """首帧之后有空拍的活跃串口流（per_tick_idle 恒在位，镜像“陈旧突发在缓冲里、正常帧
    还在路上”）。

    第 1 拍即给出 frames 的首帧；随后 gap_ticks 拍每拍抛 StopIteration（本拍无帧、流还
    活着）；之后逐帧交出余下的 frames（用尽后恒为空拍）。
    """

    per_tick_idle = True

    def __init__(
        self, frames: Iterable[object], gap_ticks: int, stop_at: float | None = None
    ) -> None:
        super().__init__(stop_at)
        self._frames: Iterator[object] = iter(frames)
        self._gap_ticks = gap_ticks

    def __next__(self) -> object:
        self._admit()
        if self.consumed == 1 and self.calls <= 1 + self._gap_ticks:
            raise StopIteration  # 流首帧之后的那几拍空拍
        frame = next(self._frames)
        self.consumed += 1
        return frame


def _endless(frame: dict, interval_s: float) -> Iterator[dict]:
    """恒出同一帧的流：相邻两帧隔 interval_s 秒（0＝取多快出多快），永不终结。"""
    while True:
        time.sleep(interval_s)
        yield frame


class _FakeClock:
    """假时钟（顶替被测模块的 time）：monotonic() 给读数，sleep() 只拨表并记下请求的时长。"""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        assert seconds >= 0.0  # 负时长真 time.sleep 会抛 ValueError
        self.sleeps.append(seconds)
        self.now += seconds


def _raises(error: BaseException, frames: list[dict]) -> Iterator[dict]:
    """先给 frames 的帧、随后抛 error 的流（镜像驱动 __next__ 在读线程出错时抛链路错误）。"""
    yield from frames
    raise error


#: sent_delta 不满足连通条件的帧（per_note 干净——只验 sent_delta 这一个条件）。
_BAD_SENT_DELTA_FRAMES = [
    pytest.param({}, id="missing-key"),
    pytest.param({"per_note": "no_delta"}, id="missing-key-with-note"),
    pytest.param({"sent_delta": None}, id="None"),
    pytest.param({"sent_delta": True}, id="bool-True"),
    pytest.param({"sent_delta": False}, id="bool-False"),
    pytest.param({"sent_delta": 0}, id="zero"),
    pytest.param({"sent_delta": -3}, id="negative"),
    pytest.param({"sent_delta": math.nan}, id="nan"),
    pytest.param({"sent_delta": math.inf}, id="inf"),
    pytest.param({"sent_delta": -math.inf}, id="neg-inf"),
    pytest.param({"sent_delta": "5"}, id="str"),
    pytest.param({"sent_delta": 5.0 + 0j}, id="complex"),
    pytest.param({"sent_delta": 10**400}, id="huge-int"),
]

#: 不合法的 timeout_s：0、负数、bool、字符串、None、NaN、±inf、超大 int、非数。
_BAD_TIMEOUTS = [
    pytest.param(0, id="zero"),
    pytest.param(-1, id="negative"),
    pytest.param(True, id="True"),
    pytest.param(False, id="False"),
    pytest.param("5", id="str"),
    pytest.param(None, id="None"),
    pytest.param(math.inf, id="inf"),
    pytest.param(-math.inf, id="neg-inf"),
    pytest.param(math.nan, id="nan"),
    pytest.param(10**400, id="huge-int"),
    pytest.param([5], id="list"),
]


class _NoNext:
    """没有 __next__ 的普通对象。"""


class _DeadNext:
    """有 __next__ 属性但不可调用。"""

    __next__ = 5


#: 不具备可调用 __next__ 的 dut_iter（list／dict 可迭代但不是迭代器）。
_BAD_DUT_ITERS = [
    pytest.param(None, id="None"),
    pytest.param(5, id="int"),
    pytest.param([{"sent_delta": 1}], id="list"),
    pytest.param({"sent_delta": 1}, id="dict"),
    pytest.param("NRF", id="str"),
    pytest.param(_NoNext(), id="no-next"),
    pytest.param(_DeadNext(), id="next-not-callable"),
]


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
def test_first_frame_only_sets_count_baseline(make_frame) -> None:
    """（1）流首帧带绝对计数（12345）、随后是正常增量帧：流首帧只定计数基线、不作连通帧
    （B105·R182）——第二帧才判连通：ready True、waited_s≈0、恰消费 2 帧（其后的帧不再
    取）。改前（流首帧可作连通帧）本例只消费 1 帧。"""
    stream = _ScriptStream([make_frame(_ABS_COUNT), make_frame(6), make_frame(7)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert 0.0 <= result["waited_s"] < _FAST_S
    assert stream.consumed == 2
    assert stream.calls == 2


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
def test_waited_s_covers_upto_second_frame(monkeypatch, make_frame) -> None:
    """（1 续，假时钟）流首帧即到、第二帧隔 4 个空拍才到（每拍小睡 0.05 秒）：连通在第二帧，
    waited_s 恰覆盖到第二帧的到达（0.2 秒）——不是流首帧到达的时刻（改前 waited_s 为 0）。"""
    clock = _FakeClock()
    monkeypatch.setattr(_wait_module, "time", clock)
    stream = _SerialGapStream(
        [make_frame(_ABS_COUNT), make_frame(6), make_frame(7)], gap_ticks=4
    )

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert result["waited_s"] == pytest.approx(0.05 * 4, abs=1e-9)
    assert clock.sleeps == [0.05] * 4
    assert stream.consumed == 2
    assert stream.calls == 6


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
def test_zero_prefix_then_connected(make_frame) -> None:
    """（2）先若干 sent_delta=0 帧、后连通帧：ready True、消费帧数＝前缀＋1。前缀的第一帧是
    流首帧（只定计数基线），其余前缀帧逐帧按“不满足连通”略过——零增量帧没有一帧被判连通。"""
    prefix = [make_frame(0, "no_delta") for _ in range(4)]
    stream = _ScriptStream(prefix + [make_frame(4), make_frame(5)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert stream.consumed == len(prefix) + 1
    assert stream.calls == len(prefix) + 1


def test_plain_generator_stream_stops_at_connected_frame() -> None:
    """生成器流（脚本流的真实形态）：流首帧（零增量）只定基线，取到其后的连通帧即止，再
    后面的帧原样留在生成器里。"""
    frames = [_nrf_frame(0, "no_delta"), _nrf_frame(3), _nrf_frame(4)]
    stream = (frame for frame in frames)

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert list(stream) == [frames[2]]


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
@pytest.mark.parametrize("note", ["counter_reset", "counter_reset_err"])
def test_counter_reset_note_frames_skipped(make_frame, note) -> None:
    """（3）sent_delta>0 但 per_note 为 counter_reset／counter_reset_err 的帧被跳过，之后的干净帧
    才判连通。受检帧放在第二位（流首帧只定计数基线、不受检）：三帧全被消费。"""
    stream = _ScriptStream([make_frame(1), make_frame(7, note), make_frame(9)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert stream.consumed == 3
    assert stream.calls == 3


@pytest.mark.parametrize("note", ["counter_reset", "counter_reset_err"])
def test_counter_reset_note_frame_alone_not_connected(note) -> None:
    """（3 续）流首帧之后只有计数回退注记帧、随后流终结：不算连通。"""
    stream = _ScriptStream([_esp_frame(1), _esp_frame(7, note)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is False
    assert stream.consumed == 2


@pytest.mark.parametrize("interval_s", [0.0, 0.05], ids=["flood", "20fps"])
def test_endless_zero_frames_times_out(interval_s) -> None:
    """（4）恒出 sent_delta=0 帧（流不终结）：流首帧只定计数基线，其余零增量帧逐帧按不满足
    略过——到超时才 ready False，waited_s≈超时。"""
    stream = _ScriptStream(_endless(_nrf_frame(0, "no_delta"), interval_s))

    result = wait_for_link_ready(stream, timeout_s=_SHORT_TIMEOUT_S)

    assert result["ready"] is False
    assert _SHORT_TIMEOUT_S - _EPS_S <= result["waited_s"] < _SHORT_TIMEOUT_S + _SLACK_S
    assert stream.consumed >= 2  # 帧在路上取过（不是靠流空等挨到超时）


def test_active_serial_stream_idle_then_connected() -> None:
    """（5）活跃串口流（per_tick_idle=True）先一直空等、约 0.3 秒后才给帧：先到的流首帧只定
    计数基线，其后的帧才判连通——ready True、waited_s≈0.3、恰消费 2 帧。"""
    stream = _SerialIdleStream([_esp_frame(3), _esp_frame(5)], delay_s=_WAKE_S)

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert _WAKE_S - _EPS_S <= result["waited_s"] < _WAKE_S + _SLACK_S
    assert stream.calls >= 2  # 空等的那几拍都取过
    assert stream.consumed == 2


def test_active_serial_stream_silent_times_out() -> None:
    """（5 续）活跃串口流一直无帧：空等到截止才 ready False，waited_s≈超时（不提前判未连通）。"""
    stream = _SerialIdleStream([], delay_s=math.inf)

    result = wait_for_link_ready(stream, timeout_s=_SHORT_TIMEOUT_S)

    assert result["ready"] is False
    assert _SHORT_TIMEOUT_S - _EPS_S <= result["waited_s"] < _SHORT_TIMEOUT_S + _SLACK_S
    assert stream.calls >= 2  # 空等的每一拍都在取，直到截止
    assert stream.consumed == 0
    assert stream.per_tick_idle is True  # 流没被当成终态：分档键原样在位


def test_exhausted_script_stream_returns_immediately() -> None:
    """（6a）不带 per_tick_idle、首拍就 StopIteration 的耗尽流（超时 2 秒）：立即 ready False、waited_s 远小于超时，next() 只调一次。"""
    stream = _ScriptStream([])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is False
    assert 0.0 <= result["waited_s"] < _FAST_S
    assert stream.calls == 1


@pytest.mark.parametrize("idle_ticks", [2, 0], ids=["idle-2-then-end", "ended-at-once"])
def test_ended_serial_stream_returns_immediately(idle_ticks: int) -> None:
    """（6b）带 per_tick_idle=True 的流先空等若干拍、随后置 False 再抛 StopIteration（超时 2 秒）：立即 ready False、waited_s 远小于超时。"""
    stream = _SerialEndStream(idle_ticks)

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is False
    assert 0.0 <= result["waited_s"] < _FAST_S
    assert stream.calls == idle_ticks + 1  # 空等的每一拍都取过；终结那一拍之后不再取
    assert stream.per_tick_idle is False


def test_idle_sleep_capped_and_stops_at_deadline(monkeypatch) -> None:
    """（5 续，假时钟）活跃流空等：每次小睡至多 0.05 秒且不越过截止（末步只睡剩余时间），到截止即判未连通。"""
    clock = _FakeClock()
    monkeypatch.setattr(_wait_module, "time", clock)
    timeout_s = 0.12

    result = wait_for_link_ready(_SerialIdleStream([], delay_s=math.inf), timeout_s=timeout_s)

    assert result["ready"] is False
    assert result["waited_s"] == pytest.approx(timeout_s, abs=1e-9)
    assert max(clock.sleeps) <= 0.05
    assert sum(clock.sleeps) == pytest.approx(timeout_s, abs=1e-9)
    assert clock.sleeps[-1] < 0.05  # 末步只睡到截止


def test_ended_stream_returns_without_further_sleep(monkeypatch) -> None:
    """（6b 续，假时钟）流终结的那一拍立即返回：此后不小睡、不再取帧。"""
    clock = _FakeClock()
    monkeypatch.setattr(_wait_module, "time", clock)
    stream = _SerialEndStream(idle_ticks=2)

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is False
    assert stream.calls == 3
    assert clock.sleeps == [0.05, 0.05]  # 只在空等的两拍各睡一次
    assert result["waited_s"] == pytest.approx(0.1)


@pytest.mark.parametrize("frame", _BAD_SENT_DELTA_FRAMES)
def test_unqualified_sent_delta_not_connected(frame) -> None:
    """（7）sent_delta 缺键／None／bool／零／负数／NaN／±inf／字符串／超大 int：按不满足计，其后
    的连通帧才判连通。坏帧放在第二位（流首帧只定计数基线、不受检）：三帧全被消费。"""
    stream = _ScriptStream([_nrf_frame(9), frame, _nrf_frame(1)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert stream.consumed == 3
    assert stream.calls == 3


def test_only_unqualified_frames_never_connected() -> None:
    """（7 续）全是 sent_delta 不满足的帧（循环出、流不终结）：流首帧只定计数基线，其余每一种
    坏帧逐帧按不满足略过——到超时仍未连通。"""
    bad_frames = [case.values[0] for case in _BAD_SENT_DELTA_FRAMES]
    stream = _ScriptStream(itertools.cycle(bad_frames))

    result = wait_for_link_ready(stream, timeout_s=_SHORT_TIMEOUT_S)

    assert result["ready"] is False
    assert _SHORT_TIMEOUT_S - _EPS_S <= result["waited_s"] < _SHORT_TIMEOUT_S + _SLACK_S
    assert stream.consumed >= len(bad_frames)  # 每一种坏帧都被略过，没有一个被判连通


@pytest.mark.parametrize(
    "frame",
    [
        pytest.param(None, id="None"),
        pytest.param("NRF,1,5,0,0,1", id="str"),
        pytest.param(7, id="int"),
        pytest.param(True, id="bool"),
        pytest.param([{"sent_delta": 1}], id="list"),
        pytest.param(("sent_delta", 1), id="tuple"),
        pytest.param(object(), id="object"),
    ],
)
def test_non_dict_frame_raises_type_error(frame) -> None:
    """（8）取到的帧不是 dict→TypeError（消息带类型名），且不再继续取帧。坏帧放在流首帧
    （只定计数基线的零增量帧）之后。"""
    stream = _ScriptStream([_nrf_frame(0, "no_delta"), frame, _nrf_frame(1)])

    with pytest.raises(TypeError) as exc_info:
        wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert type(frame).__name__ in str(exc_info.value)
    assert stream.calls == 2  # 非 dict 帧之后的帧不再取
    assert stream.consumed == 2


@pytest.mark.parametrize("timeout_s", _BAD_TIMEOUTS)
def test_invalid_timeout_s_rejected_before_pulling(timeout_s) -> None:
    """（9）timeout_s 非法→ValueError（消息点名 timeout_s、带收到的值；超大 int 不漏 OverflowError），且先于取帧。"""
    stream = _ScriptStream([_nrf_frame(1)])

    with pytest.raises(ValueError) as exc_info:
        wait_for_link_ready(stream, timeout_s=timeout_s)

    assert "timeout_s" in str(exc_info.value)
    assert repr(timeout_s) in str(exc_info.value)
    assert stream.calls == 0


@pytest.mark.parametrize("dut_iter", _BAD_DUT_ITERS)
def test_dut_iter_without_callable_next_raises_type_error(dut_iter) -> None:
    """（9）dut_iter 不具备可调用的 __next__→TypeError（消息点名 dut_iter、带类型名）。"""
    with pytest.raises(TypeError) as exc_info:
        wait_for_link_ready(dut_iter, timeout_s=1.0)

    assert "dut_iter" in str(exc_info.value)
    assert type(dut_iter).__name__ in str(exc_info.value)


def test_timeout_s_checked_before_dut_iter() -> None:
    """（9 续）两项都不合格：先报 timeout_s（ValueError）。"""
    with pytest.raises(ValueError) as exc_info:
        wait_for_link_ready(None, timeout_s=0)

    assert "timeout_s" in str(exc_info.value)


def test_instance_level_next_attribute_accepted() -> None:
    """（9 续）__next__ 只挂在实例上（类型上没有槽，内置 next() 不认）：属性可调用即合格——校验与取帧走同一入口。"""
    stream = _NoNext()
    stream.__next__ = iter([_nrf_frame(_ABS_COUNT), _nrf_frame(1)]).__next__

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True


@pytest.mark.parametrize("timeout_s", [1, 1.5, 10**308], ids=["int", "float", "huge-int"])
def test_valid_timeout_s_accepted(timeout_s) -> None:
    """（9 续）合法超时（int、float、仍在 float 域内的超大 int）照常工作。"""
    stream = _ScriptStream([_nrf_frame(_ABS_COUNT), _nrf_frame(1)])

    result = wait_for_link_ready(stream, timeout_s=timeout_s)

    assert result["ready"] is True


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(RuntimeError("读线程异常"), id="RuntimeError"),
        pytest.param(OSError("设备断开"), id="OSError"),
        pytest.param(ValueError("链路错误"), id="ValueError"),
    ],
)
def test_pull_error_propagates_unchanged(error) -> None:
    """（10）取帧抛出的异常原样上抛（同一个异常对象）：不重试、不吞、不换成别的类型。异常
    出在流首帧（只定计数基线的零增量帧）之后的第二次取帧上。"""
    stream = _ScriptStream(_raises(error, [_nrf_frame(0, "no_delta")]))

    with pytest.raises(type(error)) as exc_info:
        wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert exc_info.value is error
    assert stream.calls == 2
    assert stream.consumed == 1


def test_default_timeout_is_20s() -> None:
    """（11）签名：timeout_s 缺省 20.0。"""
    parameter = inspect.signature(wait_for_link_ready).parameters["timeout_s"]

    assert parameter.default == 20.0
    assert type(parameter.default) is float


@pytest.mark.parametrize(
    "make_stream, ready",
    [
        pytest.param(
            lambda: _ScriptStream([_nrf_frame(_ABS_COUNT), _nrf_frame(1)]), True, id="connected"
        ),
        pytest.param(
            lambda: _ScriptStream(_endless(_nrf_frame(0, "no_delta"), 0.0)),
            False,
            id="timed-out",
        ),
        pytest.param(lambda: _ScriptStream([]), False, id="ended"),
    ],
)
def test_result_has_exactly_two_keys(make_stream, ready) -> None:
    """（12）三条返回路径的键集恰为 {"ready", "waited_s"}（被消费的帧不回传）；ready 是 bool、waited_s 是 float。"""
    result = wait_for_link_ready(make_stream(), timeout_s=_SHORT_TIMEOUT_S)

    assert set(result) == {"ready", "waited_s"}
    assert result["ready"] is ready
    assert type(result["waited_s"]) is float
    assert result["waited_s"] >= 0.0


def test_no_output_no_files(capsys, monkeypatch, tmp_path) -> None:
    """不打印、不落盘：连通与未连通两条路径返回后 stdout/stderr 为空、当前目录没有新文件。"""
    monkeypatch.chdir(tmp_path)

    connected = wait_for_link_ready(
        _ScriptStream([_nrf_frame(_ABS_COUNT), _nrf_frame(1)]), timeout_s=_SHORT_TIMEOUT_S
    )
    ended = wait_for_link_ready(_ScriptStream([]), timeout_s=_SHORT_TIMEOUT_S)

    assert connected["ready"] is True
    assert ended["ready"] is False
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "per_note",
    [None, "", "no_delta", "blocked", "delta_overflow"],
    ids=["missing-key", "empty", "no_delta", "blocked", "delta_overflow"],
)
def test_other_per_notes_do_not_block(per_note) -> None:
    """sent_delta>0 时只有两类计数回退注记拦连通：缺键（按空串对待）与其余注记照常判连通。
    受检帧放在第二位（流首帧只定计数基线）：第二帧即连通、第三帧不再取。"""
    stream = _ScriptStream([_nrf_frame(9), _nrf_frame(3, per_note), _nrf_frame(4)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert stream.consumed == 2
    assert stream.calls == 2


# ===========================================================================
# B105·R182（2026-11-26）判据加固：流首帧不作连通帧、只定计数基线
# 现场形态（主会话零发射真串口预演实测）：开串口瞬间先到一段“陈旧突发”——同一条 KPI 行
# 重复几百遍（约 5.4 KB），流首帧带绝对计数；之后才是板子的复位横幅与正常帧，复位后的第一个
# 真实帧计数回退、驱动标 per_note=counter_reset。改前流首帧（绝对计数）恰好满足连通判据，
# 18 毫秒就判“已连通”，随后的基线窗被突发里增量 0 的不可判帧填满而拒收。
# ===========================================================================
def _stale_burst(make_frame) -> list[dict]:
    """陈旧突发：流首帧带绝对计数（驱动流首基线取 0），其后是重复的同一条 KPI 行（增量 0）。"""
    return [make_frame(_ABS_COUNT)] + [
        make_frame(0, "no_delta") for _ in range(_STALE_BURST_ROWS)
    ]


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
def test_stale_burst_then_counter_reset_then_connected(make_frame) -> None:
    """①陈旧突发后连通：流首帧绝对计数、随后 20 帧增量 0、一帧 counter_reset（负增量原值）、
    再一帧增量 25 → ready True，等连通共消费 23 帧（1＋20＋1＋1）。改前在流首帧假连通、
    只消费 1 帧。"""
    reset = make_frame(25 - _ABS_COUNT, "counter_reset")  # 复位后计数回到 25：负增量原值
    stream = _ScriptStream(_stale_burst(make_frame) + [reset, make_frame(25), make_frame(26)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert 0.0 <= result["waited_s"] < _FAST_S
    assert stream.consumed == 1 + _STALE_BURST_ROWS + 1 + 1 == 23
    assert stream.calls == 23


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
@pytest.mark.parametrize("reset_sent_delta", [7, 0, -3], ids=["positive", "zero", "negative"])
def test_counter_reset_after_stale_burst_is_not_connected(make_frame, reset_sent_delta) -> None:
    """①续：突发之后那帧 counter_reset 无论带什么增量（正／零／负）都不作连通帧——计数回退窗
    的计数器在回退，连通要等它之后首个干净的正增量帧（第 23 帧）。"""
    reset = make_frame(reset_sent_delta, "counter_reset")
    stream = _ScriptStream(_stale_burst(make_frame) + [reset, make_frame(25), make_frame(26)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert stream.consumed == 23
    assert stream.calls == 23


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
def test_stale_burst_without_fresh_frame_times_out(make_frame) -> None:
    """①对照：陈旧突发之后链路一直没通（恒出增量 0 帧、流不终结）——突发里没有一帧被判
    连通，到截止才 ready False、waited_s≈超时。改前在流首帧假连通（ready True）。"""
    frames = itertools.chain(_stale_burst(make_frame), _endless(make_frame(0, "no_delta"), 0.0))
    stream = _ScriptStream(frames)

    result = wait_for_link_ready(stream, timeout_s=_SHORT_TIMEOUT_S)

    assert result["ready"] is False
    assert _SHORT_TIMEOUT_S - _EPS_S <= result["waited_s"] < _SHORT_TIMEOUT_S + _SLACK_S
    assert stream.consumed > 1 + _STALE_BURST_ROWS  # 整段突发都被略过，之后还在取帧直到截止


@pytest.mark.parametrize("first_note", [None, "no_delta", "counter_reset", "counter_reset_err"])
@pytest.mark.parametrize(
    "first_sent_delta", [_ABS_COUNT, 0, -3], ids=["absolute", "zero", "negative"]
)
def test_first_frame_never_connects_whatever_it_carries(first_sent_delta, first_note) -> None:
    """①续：流首帧无论带绝对计数、增量 0 还是 counter_reset／counter_reset_err——一律只定计数
    基线、不判连通；其后流即终结 → 未连通（消费 1 帧）。改前“绝对计数＋干净注记”等形态
    在流首帧即判连通。"""
    stream = _ScriptStream([_nrf_frame(first_sent_delta, first_note)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is False
    assert 0.0 <= result["waited_s"] < _FAST_S
    assert stream.consumed == 1
    assert stream.calls == 2  # 首帧之后又取了一拍才知道流终结；终结之后不再取


@pytest.mark.parametrize(
    "make_stream",
    [
        pytest.param(lambda: _ScriptStream([_nrf_frame(_ABS_COUNT)]), id="script-stream-ended"),
        pytest.param(
            lambda: _SerialEndStream(idle_ticks=0, frames=[_nrf_frame(_ABS_COUNT)]),
            id="serial-ended-at-once",
        ),
        pytest.param(
            lambda: _SerialEndStream(
                idle_ticks=2, frames=[_nrf_frame(_ABS_COUNT, "counter_reset")]
            ),
            id="serial-idle-2-then-end",
        ),
    ],
)
def test_stream_ends_after_first_frame_returns_not_ready_at_once(make_stream) -> None:
    """②流首帧之后流就终结 → ready False、立即返回（waited_s 远小于超时 2 秒）；终结的那
    一拍之后不再取帧。三种形态：不带 per_tick_idle 的脚本流耗尽；串口流给完首帧即终态；
    串口流给完首帧再空等 2 拍才终态（空等期间不提前判未连通）。"""
    stream = make_stream()

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is False
    assert 0.0 <= result["waited_s"] < _FAST_S
    assert stream.consumed == 1


@pytest.mark.parametrize("first_sent_delta", [_ABS_COUNT, 25], ids=["absolute", "fresh-increment"])
def test_only_first_frame_then_idle_until_deadline(first_sent_delta) -> None:
    """③只有流首帧（哪怕它是干净的正增量帧）、随后一直空拍到截止 → ready False、waited_s≈
    超时（活跃流空拍不提前判未连通）。"""
    stream = _SerialIdleStream([_nrf_frame(first_sent_delta)], delay_s=0.0)

    result = wait_for_link_ready(stream, timeout_s=_SHORT_TIMEOUT_S)

    assert result["ready"] is False
    assert _SHORT_TIMEOUT_S - _EPS_S <= result["waited_s"] < _SHORT_TIMEOUT_S + _SLACK_S
    assert stream.consumed == 1  # 只有流首帧；没有第二帧可判
    assert stream.calls >= 2  # 之后每一拍都在取，直到截止
    assert stream.per_tick_idle is True


def test_only_first_frame_then_idle_sleep_capped_upto_deadline(monkeypatch) -> None:
    """③续（假时钟）：流首帧之后的空拍按既有节拍小睡——每次至多 0.05 秒、不越过截止，到
    截止即判未连通；恰好取 1 帧。"""
    clock = _FakeClock()
    monkeypatch.setattr(_wait_module, "time", clock)
    timeout_s = 0.12
    stream = _SerialIdleStream([_nrf_frame(_ABS_COUNT)], delay_s=0.0)

    result = wait_for_link_ready(stream, timeout_s=timeout_s)

    assert result["ready"] is False
    assert result["waited_s"] == pytest.approx(timeout_s, abs=1e-9)
    assert clock.sleeps and max(clock.sleeps) <= 0.05
    assert sum(clock.sleeps) == pytest.approx(timeout_s, abs=1e-9)
    assert stream.consumed == 1


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
@pytest.mark.parametrize("note", ["counter_reset", "counter_reset_err"])
@pytest.mark.parametrize("first_sent_delta", [-3, 7], ids=["negative", "positive"])
def test_first_frame_counter_reset_second_frame_connects(
    make_frame, note, first_sent_delta
) -> None:
    """④流首帧自身是 counter_reset／counter_reset_err（负增量或正增量）、第二帧是正常增量 →
    在第二帧连通：ready True、恰消费 2 帧。"""
    stream = _ScriptStream([make_frame(first_sent_delta, note), make_frame(4), make_frame(5)])

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert 0.0 <= result["waited_s"] < _FAST_S
    assert stream.consumed == 2
    assert stream.calls == 2


@pytest.mark.parametrize("make_frame", _FRAME_MAKERS, ids=_LINK_IDS)
@pytest.mark.parametrize("note", ["counter_reset", "counter_reset_err"])
@pytest.mark.parametrize("reset_sent_delta", [7, -3], ids=["positive", "negative"])
def test_first_frame_absolute_then_counter_reset_connects_on_third(
    make_frame, note, reset_sent_delta
) -> None:
    """⑤流首帧绝对计数、第二帧 counter_reset（正或负增量）、第三帧正常增量 → 在第三帧连通：
    ready True、恰消费 3 帧。"""
    stream = _ScriptStream(
        [make_frame(_ABS_COUNT), make_frame(reset_sent_delta, note), make_frame(4), make_frame(5)]
    )

    result = wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert result["ready"] is True
    assert 0.0 <= result["waited_s"] < _FAST_S
    assert stream.consumed == 3
    assert stream.calls == 3


@pytest.mark.parametrize(
    "frame",
    [
        pytest.param(None, id="None"),
        pytest.param("NRF", id="str"),
        pytest.param(7, id="int"),
    ],
)
def test_non_dict_first_frame_raises_type_error(frame) -> None:
    """流首帧不是 dict 同样 TypeError（“非 dict 帧 TypeError”不因首帧只定基线而放宽）：消息带
    类型名，首帧之后不再取。"""
    stream = _ScriptStream([frame, _nrf_frame(1)])

    with pytest.raises(TypeError) as exc_info:
        wait_for_link_ready(stream, timeout_s=_LONG_TIMEOUT_S)

    assert "dut_iter" in str(exc_info.value)
    assert type(frame).__name__ in str(exc_info.value)
    assert stream.calls == 1
    assert stream.consumed == 1


@pytest.mark.parametrize(
    "make_stream, ready",
    [
        pytest.param(
            lambda: _ScriptStream(
                _stale_burst(_nrf_frame)
                + [_nrf_frame(-40, "counter_reset"), _nrf_frame(25), _nrf_frame(26)]
            ),
            True,
            id="stale-burst-then-connected",
        ),
        pytest.param(
            lambda: _ScriptStream([_nrf_frame(_ABS_COUNT)]), False, id="ended-after-first-frame"
        ),
        pytest.param(
            lambda: _SerialIdleStream([_nrf_frame(_ABS_COUNT)], delay_s=0.0),
            False,
            id="only-first-frame-until-deadline",
        ),
        pytest.param(
            lambda: _ScriptStream([_nrf_frame(-3, "counter_reset"), _nrf_frame(4)]),
            True,
            id="first-frame-counter-reset",
        ),
        pytest.param(
            lambda: _ScriptStream(
                [_nrf_frame(_ABS_COUNT), _nrf_frame(7, "counter_reset_err"), _nrf_frame(4)]
            ),
            True,
            id="counter-reset-on-second-frame",
        ),
    ],
)
def test_result_has_exactly_two_keys_after_criterion_hardening(make_stream, ready) -> None:
    """⑥判据加固后返回仍是恰两键 {'ready', 'waited_s'}（被消费的帧不回传）；ready 是 bool、
    waited_s 是 float。"""
    result = wait_for_link_ready(make_stream(), timeout_s=_SHORT_TIMEOUT_S)

    assert set(result) == {"ready", "waited_s"}
    assert result["ready"] is ready
    assert type(result["waited_s"]) is float
    assert result["waited_s"] >= 0.0
