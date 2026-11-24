"""start_serial_line_reader 单测（R156 验收①读线程族）——非侵入开串口配方/
慢生产者不阻塞/stop→join 次序/队列满丢旧+drop 计数/读期异常留档/错误契约；
A1/R158 serial_queue_lines 按 tick 行迭代器（本 tick 空 StopIteration 可复活/
stop_event 置位自然收尾真耗尽/留档异常原样上抛）；
演进轮⑭ B98/R176 入队行带到达时刻（StampedLine.arrival_ts：入队行类型/有限/
按行序单调不减/落在读窗内；str 语义零变且经 serial_queue_lines 原样透出）。

无真串口环境（B89 纯代码批纪律）：serial 设备层全 mock（假 Serial 按
时刻表吐字节块/注异常），真机 smoke 归 B91 授权轮。
"""
from __future__ import annotations

import math
import copy
import pickle
import queue
import sys
import threading
import time
import types

import pytest

from src.drive_esp32_link.parse_esp32_frame import parse_esp32_frame
from src.drive_nrf24_link.parse_nrf24_frame import parse_nrf24_frame
from src.shared.start_serial_line_reader import (
    LinkError,
    StampedLine,
    serial_queue_lines,
    start_serial_line_reader,
)


class _FakeSerial:
    """模拟串口设备层：按相对时刻表吐字节块（Exception 项=read 时上抛）。

    逐块超时语义与真 pyserial 对齐：无到期块时最多睡到 self.timeout 即返回
    b""——读线程的 deadline 由逐块 read 承载这一契约由此可测。
    """

    instances: list["_FakeSerial"] = []

    def __init__(self, **kwargs) -> None:
        self.constructor_kwargs = dict(kwargs)
        self.timeout = kwargs.get("timeout")
        self.port = None
        self.rts = None
        self.dtr = None
        self.open_count = 0
        self.close_count = 0
        self.rts_at_open = None
        self.dtr_at_open = None
        self._lock = threading.Lock()
        self._base = time.monotonic()
        self._schedule: list[tuple[float, object]] = []
        self._idx = 0
        _FakeSerial.instances.append(self)

    def set_schedule(self, entries: list[tuple[float, object]]) -> None:
        """时刻表（相对当下秒，升序）：到期块逐次 read 返回/上抛。"""
        with self._lock:
            self._schedule = sorted(entries, key=lambda e: e[0])
            self._idx = 0
            self._base = time.monotonic()

    def open(self) -> None:
        self.open_count += 1
        self.rts_at_open = self.rts
        self.dtr_at_open = self.dtr

    def close(self) -> None:
        self.close_count += 1

    def in_waiting(self) -> int:
        now = time.monotonic() - self._base
        with self._lock:
            return sum(
                len(c)
                for t, c in self._schedule[self._idx:]
                if t <= now and isinstance(c, (bytes, bytearray))
            )

    def read(self, size: int = 1) -> bytes:
        deadline = time.monotonic() + (self.timeout or 0.0)
        while True:
            now = time.monotonic() - self._base
            with self._lock:
                if self._idx < len(self._schedule) and self._schedule[self._idx][0] <= now:
                    _, chunk = self._schedule[self._idx]
                    self._idx += 1
                    if isinstance(chunk, BaseException):
                        raise chunk
                    return bytes(chunk)
            if time.monotonic() >= deadline:
                return b""
            time.sleep(0.005)


@pytest.fixture()
def fake_serial(monkeypatch):
    """把假 serial 模块塞进 sys.modules，返回实例登记表（每测清零）。"""
    _FakeSerial.instances = []
    module = types.ModuleType("serial")
    module.Serial = _FakeSerial
    monkeypatch.setitem(sys.modules, "serial", module)
    return _FakeSerial.instances


def _last_serial() -> _FakeSerial:
    return _FakeSerial.instances[-1]


def _wait_until(predicate, timeout_s: float = 2.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("条件在时限内未成立（读线程未按预期推进）")


# ---------------------------------------------------------------------------
# ① 慢生产者：帧间隔 > 消费 tick——消费者 get(timeout=短) 不阻塞
# ---------------------------------------------------------------------------
def test_reader_slow_producer_consumer_get_times_out_then_receives(fake_serial):
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    assert handle["port"] == "/dev/ttyFAKE0"
    # 时刻表：首帧 0.2s、次帧 0.6s（帧间隔 0.4s > 消费 tick 0.1s）
    ser.set_schedule([
        (0.2, b"NRF,1,10,0,0,0\n"),
        (0.6, b"NRF,2,20,1,1,1\n"),
    ])
    start = time.monotonic()
    with pytest.raises(queue.Empty):  # 无帧期：get(timeout=0.1) 按时超时，不挂死
        handle["queue"].get(timeout=0.1)
    assert time.monotonic() - start < 0.18
    line1 = handle["queue"].get(timeout=1.0)  # 首帧到达即取到（≤0.2s+缓冲）
    assert line1 == "NRF,1,10,0,0,0\n"
    line2 = handle["queue"].get(timeout=1.5)  # 帧间隔 0.4s 期再度空窗循环后取到
    assert line2 == "NRF,2,20,1,1,1\n"
    # 非侵入配方（B69）：rts/dtr 在 open 时均为 False（防板卡自动复位清计数）
    assert ser.rts_at_open is False and ser.dtr_at_open is False
    assert ser.open_count == 1 and ser.port == "/dev/ttyFAKE0"
    handle["stop_event"].set()
    handle["join"]()
    assert handle["alive"]() is False


# ---------------------------------------------------------------------------
# ② stop→join：线程退出、不再入队、串口恰关（关失败吞错另证）
# ---------------------------------------------------------------------------
def test_reader_stop_join_thread_exits_and_no_further_enqueue(fake_serial):
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"}, max_queue=10)
    ser = _last_serial()
    ser.set_schedule([
        (0.05, b"first,1\n"),
        (30.0, b"never,2\n"),  # 远期块：stop 后不得再入队
    ])
    assert handle["queue"].get(timeout=1.0) == "first,1\n"
    handle["stop_event"].set()
    join_start = time.monotonic()
    handle["join"](timeout=3.0)  # 逐块超时 0.1s：收尾远快于远期块
    join_elapsed = time.monotonic() - join_start
    assert handle["alive"]() is False
    assert join_elapsed < 1.5
    with pytest.raises(queue.Empty):  # stop→join 后不再入队
        handle["queue"].get(timeout=0.3)
    assert ser.close_count >= 1  # 关串口责任归句柄 join 流程
    handle["join"]()  # 幂等：重复 join 不抛
    with pytest.raises(queue.Empty):
        handle["queue"].get(timeout=0.1)


def test_reader_join_swallows_close_failure_not_masking(fake_serial):
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    ser.close_count = 0
    original_close = ser.close

    def _boom_close():
        original_close()
        raise OSError("close failed")

    ser.close = _boom_close
    handle["join"](timeout=2.0)  # 关失败吞错：join 正常返回不掩盖主流程
    assert handle["alive"]() is False


# ---------------------------------------------------------------------------
# ③ 队列界内丢最旧行 + dropped 计数
# ---------------------------------------------------------------------------
def test_reader_queue_full_drops_oldest_and_counts(fake_serial):
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"}, max_queue=3)
    ser = _last_serial()
    ser.set_schedule([(0.0, b"l1\nl2\nl3\nl4\nl5\nl6\n")])  # 单块 6 行洪泛
    _wait_until(lambda: handle["queue"].qsize() == 3 and handle["dropped"]() == 3)
    kept = [handle["queue"].get_nowait() for _ in range(3)]
    assert kept == ["l4\n", "l5\n", "l6\n"]  # 丢最旧：界内保留最新 3 行
    assert handle["dropped"]() == 3
    handle["join"](timeout=2.0)


# ---------------------------------------------------------------------------
# 补充契约：窗尾残行跨块缓冲/读期异常留档/错误族/形状校验
# ---------------------------------------------------------------------------
def test_reader_partial_line_buffered_across_chunks(fake_serial):
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    ser.set_schedule([(0.0, b"NRF,1,"), (0.15, b"2,3,4,0\n")])
    assert handle["queue"].get(timeout=1.0) == "NRF,1,2,3,4,0\n"  # 残行拼成完整行
    with pytest.raises(queue.Empty):
        handle["queue"].get(timeout=0.2)  # 不产半行
    handle["join"](timeout=2.0)


def test_reader_read_error_recorded_and_thread_ends(fake_serial):
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    ser.set_schedule([
        (0.0, b"ok,1\n"),
        (0.1, OSError("device disconnected")),
    ])
    assert handle["queue"].get(timeout=1.0) == "ok,1\n"
    _wait_until(lambda: not handle["alive"]())
    assert isinstance(handle["error"](), OSError)  # 首个读期异常留档供消费方处置
    with pytest.raises(queue.Empty):
        handle["queue"].get(timeout=0.1)
    handle["join"](timeout=2.0)


def test_reader_missing_pyserial_link_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "serial", None)
    with pytest.raises(LinkError) as excinfo:
        start_serial_line_reader({"port": "/dev/ttyUSB0"})
    assert "pyserial" in str(excinfo.value) and "pip install" in str(excinfo.value)


def test_reader_missing_port_link_error_without_touching_serial(fake_serial):
    before = list(_FakeSerial.instances)
    with pytest.raises(LinkError, match="port"):
        start_serial_line_reader({})  # port 缺省 None
    assert _FakeSerial.instances == before  # 缺 port 不触达串口构造/打开


def test_reader_open_failure_reraises_raw_exception(monkeypatch):
    class _OpenBoom(_FakeSerial):
        def open(self) -> None:
            raise RuntimeError("could not open port")

    _FakeSerial.instances = []
    module = types.ModuleType("serial")
    module.Serial = _OpenBoom
    monkeypatch.setitem(sys.modules, "serial", module)
    with pytest.raises(RuntimeError) as excinfo:
        start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    assert not isinstance(excinfo.value, LinkError)  # 打开失败原异常（非基建 LinkError）
    assert "could not open port" in str(excinfo.value)


def test_reader_invalid_shapes_value_error(fake_serial):
    for bad_config in (None, "/dev/ttyUSB0", [], {"baud": 0}, {"baud": "115200"},
                       {"port": "/dev/x", "read_timeout_s": 0},
                       {"port": "/dev/x", "read_timeout_s": float("nan")}):
        with pytest.raises(ValueError):
            start_serial_line_reader(bad_config)
    with pytest.raises(ValueError):
        start_serial_line_reader({"port": "/dev/x"}, max_queue=0)


# ---------------------------------------------------------------------------
# A1/R158：serial_queue_lines 按 tick 行迭代器——手动 next 消费形态锁定
# ---------------------------------------------------------------------------
def test_serial_queue_lines_idle_tick_stop_iteration_then_frame_revival(fake_serial):
    """A1 判据①：本 tick 无帧 raise StopIteration（per_tick_idle=True 在位），
    帧到达后 next() 再取到行（自定义类可复活——生成器不可）；消费形态=手动
    next 非 for 循环（for 会把本 tick 空当流终）。"""
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    # 帧 0.25s 后到（>消费 tick 0.05s）：首 tick 必空
    ser.set_schedule([(0.25, b"NRF,1,10,0,0,0\n")])
    it = serial_queue_lines(handle, timeout_s=0.05)
    assert it.per_tick_idle is True
    with pytest.raises(StopIteration):
        next(it)  # 本 tick 无帧：按时归还，不内部续轮挂死
    assert it.per_tick_idle is True  # 空 tick≠真耗尽（分档键在位）
    # 多个空 tick 后帧到达：迭代器照常复活消费（手动 next 跨 tick 续轮）
    line = None
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        try:
            line = next(it)
            break
        except StopIteration:
            assert it.per_tick_idle is True  # 每个空 tick 分档键均在位
    assert line == "NRF,1,10,0,0,0\n"
    with pytest.raises(StopIteration):
        next(it)  # 消费后再空 tick：仍可复活
    assert it.per_tick_idle is True
    handle["join"](timeout=2.0)


def test_serial_queue_lines_stop_event_natural_winddown_terminal(fake_serial):
    """A1 判据②：stop_event 置位→读线程自然收尾→join 后队列排空无错=真耗尽
    （per_tick_idle 翻 False，此后恒 StopIteration——终态与空 tick 可区分）。"""
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    ser.set_schedule([(0.0, b"one,1\n")])
    it = serial_queue_lines(handle, timeout_s=0.05)
    assert next(it) == "one,1\n"
    handle["stop_event"].set()
    handle["join"](timeout=2.0)
    assert handle["alive"]() is False
    with pytest.raises(StopIteration):
        next(it)
    assert it.per_tick_idle is False  # 真耗尽：分档键翻 False
    with pytest.raises(StopIteration):
        next(it)  # 终态恒 StopIteration
    assert it.per_tick_idle is False


def test_serial_queue_lines_reader_error_reraised_then_terminal(fake_serial):
    """A1 判据③：读线程留档异常在队列排空后原样上抛（交上层先停发射再包
    LinkError——沿旧消费侧语义）；此后恒 StopIteration（终态）。"""
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    ser.set_schedule([
        (0.0, b"ok,1\n"),
        (0.05, OSError("device disconnected")),
    ])
    it = serial_queue_lines(handle, timeout_s=0.05)
    assert next(it) == "ok,1\n"
    _wait_until(lambda: not handle["alive"]())
    with pytest.raises(OSError, match="device disconnected"):
        next(it)
    assert it.per_tick_idle is False  # 异常终态
    with pytest.raises(StopIteration):
        next(it)  # 镜像旧生成器「异常后流亡」语义
    handle["join"](timeout=2.0)


# ---------------------------------------------------------------------------
# 演进轮⑭ B98/R176：入队行带到达时刻（StampedLine.arrival_ts）
# ---------------------------------------------------------------------------
def test_reader_enqueued_line_is_stamped_with_arrival_ts(fake_serial):
    """R176 判据①：读线程入队的每一行是 StampedLine、arrival_ts 是有限数、
    按行序单调不减、且落在读窗的起止时刻之间（主机单调毫秒——与
    time.monotonic()*1000.0 同一个钟）；跨块残行的戳不早于其末块可取时刻
    （戳取在该行被读线程完整读完、即将入队的那一刻）。"""
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    window_start_ms = time.monotonic() * 1000.0  # 读窗起点：时刻表设定之前
    ser.set_schedule([
        (0.0, b"NRF,1,10,0,0,0\nNRF,2,20,1,1,1\n"),  # 单块两行
        (0.0, b"ESP,3,"),  # 残行首块：不完整不成行
        (0.15, b"300,4,0,-60\n"),  # 末块 0.15s 后才可取——行此刻才读完
    ])
    lines = [handle["queue"].get(timeout=2.0) for _ in range(3)]
    window_end_ms = time.monotonic() * 1000.0  # 读窗终点：三行均已入队取出
    handle["join"](timeout=2.0)

    assert lines == ["NRF,1,10,0,0,0\n", "NRF,2,20,1,1,1\n", "ESP,3,300,4,0,-60\n"]
    assert all(isinstance(line, StampedLine) for line in lines)  # 入队的是带戳行
    stamps = [line.arrival_ts for line in lines]
    assert all(isinstance(ts, float) and math.isfinite(ts) for ts in stamps)
    assert all(later >= earlier for earlier, later in zip(stamps, stamps[1:]))  # 行序单调不减
    assert all(window_start_ms <= ts <= window_end_ms for ts in stamps)  # 落在读窗内
    # 跨块残行：末块在其时刻表 0.15s 后才可取——戳不早于「读窗起点+0.15s」
    # （戳若取在首块到达时即红）
    assert stamps[2] >= window_start_ms + 150.0


def test_stamped_line_is_plain_str_and_survives_serial_queue_lines(fake_serial):
    """R176 判据②：StampedLine 是 str 子类——与同内容普通 str 相等、len 相同、
    既有帧解析函数当普通字符串用（结果与普通行逐键相同）；经 serial_queue_lines
    取出后类型与 arrival_ts 原样保留（同一对象）。"""
    plain = "NRF,1,10,0,0,0\n"
    stamped = StampedLine(plain, 1234.5)
    assert isinstance(stamped, str)
    assert stamped == plain and plain == stamped  # 双向相等
    assert len(stamped) == len(plain)
    assert stamped.arrival_ts == 1234.5
    assert parse_nrf24_frame(stamped) == parse_nrf24_frame(plain)

    # 真读线程路径：入队行经 serial_queue_lines 取出后类型与属性原样保留
    handle = start_serial_line_reader({"port": "/dev/ttyFAKE0"})
    ser = _last_serial()
    ser.set_schedule([(0.0, b"ESP,7,300,4,0,-60\n")])
    _wait_until(lambda: handle["queue"].qsize() == 1)
    enqueued = handle["queue"].queue[0]  # 先记下入队的那一行（未取走）
    line = next(serial_queue_lines(handle, timeout_s=0.5))
    handle["join"](timeout=2.0)
    assert line is enqueued  # 原样透出：同一对象，不复制不改写
    assert type(line) is StampedLine
    assert line == "ESP,7,300,4,0,-60\n" and len(line) == len("ESP,7,300,4,0,-60\n")
    assert isinstance(line.arrival_ts, float) and math.isfinite(line.arrival_ts)
    assert parse_esp32_frame(line) == parse_esp32_frame("ESP,7,300,4,0,-60\n")


def test_stamped_line_copy_and_pickle_round_trip():
    """B98 批间门处置（对抗审查 #5）：StampedLine 可 copy／deepcopy／pickle 往返——
    类型、内容与 arrival_ts 原样（加 __getnewargs__ 之前：copy 即抛，pickle 可序列化
    但反序列化失败）。"""
    original = StampedLine("NRF,1,10,0,0,0\n", 1234.5)
    clones = (
        ("copy", copy.copy(original)),
        ("deepcopy", copy.deepcopy(original)),
        ("pickle", pickle.loads(pickle.dumps(original))),
    )
    for label, clone in clones:
        assert type(clone) is StampedLine, label
        assert clone == original and len(clone) == len(original), label
        assert clone.arrival_ts == 1234.5, label
        assert clone is not original, label


def test_reader_to_driver_integration_frame_ts_is_arrival_not_dequeue(fake_serial):
    """B98 批间门处置（对抗审查建议⑥）——真读线程→serial_queue_lines→NRF 驱动的集成
    路径，不在驱动处打桩（批内串口源用例以假句柄喂预打戳行，这一段此前无用例）。
    两帧相隔 0.2 秒到线；消费方取到首帧后闲置 0.5 秒才取第二帧——第二帧样本的
    frame_ts 仍是它的到线时刻（与首帧相差约 0.2 秒），早于取走时刻 timestamp_ms
    0.15 秒以上：取走时刻没有冒充到达时刻。"""
    from src.drive_nrf24_link.drive_nrf24_link import drive_nrf24_link

    def _line(seq: int, sent: int, lost: int, retries: int, rpd: int) -> bytes:
        return f"NRF,{seq},{sent},{lost},{retries},{rpd}\n".encode()

    gen = drive_nrf24_link({"source": "serial", "port": "/dev/ttyFAKE0"})
    scheduled: list[bool] = []

    def pull():
        """取一帧样本；驱动首次被拉才开串口——假串口实例出现后立刻排时刻表。"""
        while True:
            try:
                return next(gen)
            except StopIteration:
                if not getattr(gen, "per_tick_idle", False):
                    raise
                if _FakeSerial.instances and not scheduled:
                    _last_serial().set_schedule([
                        (0.0, _line(1, 100, 5, 3, 1)),
                        (0.2, _line(2, 125, 8, 9, 0)),
                    ])
                    scheduled.append(True)

    try:
        first = pull()
        time.sleep(0.5)  # 消费方闲置：第二帧在 0.2 秒时到线、此刻才被取走
        second = next(gen)
    finally:
        gen.close()  # 协作停收尾：读线程 stop→join→关串口

    assert first["sent_delta"] == 100 and first["lost_delta"] == 5
    assert second["sent_delta"] == 25 and second["lost_delta"] == 3
    gap_ms = second["frame_ts"] - first["frame_ts"]
    assert 150.0 <= gap_ms <= 350.0  # 到达时刻相差约 0.2 秒（留时序余量）
    assert first["timestamp_ms"] >= first["frame_ts"]
    assert second["timestamp_ms"] - second["frame_ts"] >= 150.0  # 取走明显晚于到达
