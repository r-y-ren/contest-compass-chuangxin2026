"""drive_esp32_link 对抗单测（slug=dut_esp32 的 B11 顶层：ESP32 链路驱动，lines 注入）
+R156 serial 源读线程接入（mock 句柄注入——真线程行为经 shared 单测承载）
+A1/R158 per-tick 消费（静默口多 tick 停检照常/复活续流，消费形态锁定手动 next）
+A8 read_timeout_s 形状错调用即 LinkError 不停发射+MUT2 停发射先于 join 交错断言。
+R176（演进轮⑭ B98）样本带原始增量与帧到达时刻（串口源 StampedLine 行：
sent_delta/err_delta 原值＋frame_ts＝arrival_ts；lines 源不带 frame_ts；
六种窗情形增量键原值）。"""
import queue
import sys
import threading
import time
import types

import pytest

from src.drive_esp32_link.drive_esp32_link import LinkError, drive_esp32_link
from src.shared.start_serial_line_reader import StampedLine

# 既有 8 键（R176 起正常样本另带 _DELTA_KEYS 两键；per_note/seq_rollback 为条件附加键）
_BASE_KEYS = {
    "timestamp_ms",
    "link",
    "seq",
    "per_raw",
    "per_cum",
    "retries",
    "rssi_dbm",
    "source",
}
# 演进轮⑭ B98/R176 样本增带的两增量键（窗增量原值入账）；串口源 StampedLine 行
# 另带 frame_ts（见文末 R176 用例）——既有键集断言随此如实改写，其余断言不放松。
_DELTA_KEYS = {"sent_delta", "err_delta"}


def _frame(seq, sent, err, retries=0, rssi="-62.5"):
    """构造一行合法 ESP32 帧：ESP,<seq>,<sent>,<err>,<retries>,<rssi>。"""
    return f"ESP,{seq},{sent},{err},{retries},{rssi}"


def _lines_cfg(lines, **extra):
    cfg = {"source": "lines", "lines": lines}
    cfg.update(extra)
    return cfg


class _FakeBackend:
    """记录停发射调用序的鸭子后端（stop_transmit_safely 依序调 stop_tx→set_tx_gain(0)）。"""

    def __init__(self):
        self.calls = []

    def stop_tx(self):
        self.calls.append("stop_tx")
        return {"status": "no_tx"}

    def set_tx_gain(self, gain):
        self.calls.append(f"set_tx_gain:{gain}")
        return {"status": "no_tx"}


class _ExplodingLines:
    """先吐若干行再抛 OSError（模拟串口读取中途断开）。"""

    def __init__(self, items):
        self._items = list(items)

    def __iter__(self):
        return self

    def __next__(self):
        if self._items:
            return self._items.pop(0)
        raise OSError("device disconnected")


def _fake_serial_module(monkeypatch, serial_impl):
    """把假 serial 模块塞进 sys.modules（覆盖真实 pyserial 存在与否的环境差异）。"""
    fake = types.ModuleType("serial")

    class _FakeSerialException(Exception):
        pass

    fake.SerialException = _FakeSerialException
    fake.Serial = serial_impl
    monkeypatch.setitem(sys.modules, "serial", fake)
    return fake


def test_dut_esp32_normal_three_frames_per_incremental():
    lines = [_frame(1, 100, 1), _frame(2, 200, 4), _frame(3, 300, 4)]
    samples = list(drive_esp32_link(_lines_cfg(lines)))
    assert [s["seq"] for s in samples] == [1, 2, 3]
    # 增量口径：本帧 err−上帧 err / 本帧 sent−上帧 sent（首帧以 0 为基线）
    assert samples[0]["per_raw"] == pytest.approx(1 / 100)
    assert samples[1]["per_raw"] == pytest.approx(3 / 100)  # (4-1)/(200-100)
    assert samples[2]["per_raw"] == pytest.approx(0.0)  # (4-4)/(300-200)
    # 累计口径：本帧 err/sent
    assert samples[0]["per_cum"] == pytest.approx(1 / 100)
    assert samples[1]["per_cum"] == pytest.approx(4 / 200)
    assert samples[2]["per_cum"] == pytest.approx(4 / 300)
    assert all(s["link"] == "esp32" and s["source"] == "esp32" for s in samples)
    assert all(s["retries"] == 0 and s["rssi_dbm"] == -62.5 for s in samples)
    assert all("per_note" not in s for s in samples)


def test_dut_esp32_no_sent_delta_per_none_with_note():
    lines = [_frame(1, 100, 2), _frame(2, 100, 2), _frame(3, 100, 5)]
    samples = list(drive_esp32_link(_lines_cfg(lines)))
    assert samples[0]["per_raw"] == pytest.approx(2 / 100)
    assert "per_note" not in samples[0]
    # sent 增量 0 且 err 跳变→blocked（B91：完全阻断区 per_raw=1.0，旧 no_delta
    # 随批改写——测量盲区修复：sent 冻结+err 增长=最有价值的干扰读数）
    assert samples[1]["per_raw"] is None
    assert samples[1]["per_note"] == "no_delta"
    assert samples[2]["per_raw"] == 1.0
    assert samples[2]["per_note"] == "blocked"


def test_dut_esp32_seq_rollback_annotated_not_raised():
    lines = [_frame(10, 100, 1), _frame(3, 50, 0), _frame(11, 60, 0)]
    samples = list(drive_esp32_link(_lines_cfg(lines)))  # 回退不抛
    assert [s["seq"] for s in samples] == [10, 3, 11]
    assert "seq_rollback" not in samples[0]
    assert samples[1]["seq_rollback"] is True  # 3 < 10：计数器重置场景
    assert "seq_rollback" not in samples[2]
    # 重置帧 sent 回退（50<100）→ counter_reset（B91 补审 I2 随语义对齐改写：
    # 旧 no_delta 口径把 sent 回退窗与真 0/0 混同——对齐 nrf 判序后回退窗
    # 单列注记，不可比窗按 None+注）；后续帧以重置值为新基线
    assert samples[1]["per_raw"] is None and samples[1]["per_note"] == "counter_reset"
    assert samples[2]["per_raw"] == pytest.approx(0.0)  # (0-0)/(60-50)
    # R176（演进轮⑭ B98）键集如实改写：另带两增量键（其余断言不放松）
    assert set(samples[1]) - _BASE_KEYS == {"per_note", "seq_rollback"} | _DELTA_KEYS


def test_dut_esp32_sent_rollback_with_err_growth_is_counter_reset_not_blocked():
    """B91 补审 I2 主断言：sent 回退（100→98=设备复位/回绕）+ err 增长（5→10）
    修前落入 blocked 分支误判 per_raw=1.0（100% 阻断假读数）——修后优先归
    counter_reset（per_raw=None），与 drive_nrf24_link 同型异常两链口径一致。"""
    lines = [_frame(1, 100, 5), _frame(2, 98, 10)]
    samples = list(drive_esp32_link(_lines_cfg(lines)))
    assert samples[0]["per_raw"] == pytest.approx(5 / 100)
    assert "per_note" not in samples[0]
    assert samples[1]["per_raw"] is None
    assert samples[1]["per_note"] == "counter_reset"
    assert set(samples[1]) - _BASE_KEYS == {"per_note"} | _DELTA_KEYS  # R176：另带两增量键


def test_dut_esp32_delta_overflow_annotated_not_fatal():
    lines = [_frame(1, 100, 1), _frame(2, 110, 25), _frame(3, 210, 30)]
    samples = list(drive_esp32_link(_lines_cfg(lines)))  # 不杀流
    assert samples[0]["per_raw"] == pytest.approx(1 / 100)
    # err 增量 24 > sent 增量 10：物理不可能→per_raw=None+delta_overflow 注
    assert samples[1]["per_raw"] is None
    assert samples[1]["per_note"] == "delta_overflow"
    assert samples[1]["per_cum"] == pytest.approx(25 / 110)  # 累计口径照实
    # 流继续：后续窗恢复数值口径 (30-25)/(210-110)
    assert samples[2]["per_raw"] == pytest.approx(5 / 100)
    assert "per_note" not in samples[2]


def test_dut_esp32_cum_overflow_flagged_same_window():
    lines = [_frame(1, 100, 5), _frame(2, 200, 250)]
    samples = list(drive_esp32_link(_lines_cfg(lines)))
    # err 增量 245>100 → delta_overflow；同窗 per_cum=250/200>1 → cum_overflow 标记
    assert samples[1]["per_note"] == "delta_overflow"
    assert samples[1]["per_raw"] is None
    assert samples[1]["per_cum"] == pytest.approx(1.25)
    assert samples[1]["cum_overflow"] is True
    assert "cum_overflow" not in samples[0]  # 正常窗不带标记


def test_dut_esp32_err_rollback_counter_reset_err_then_recovered():
    lines = [_frame(1, 100, 10, retries=2), _frame(2, 200, 3, retries=7),
             _frame(3, 300, 8)]
    samples = list(drive_esp32_link(_lines_cfg(lines)))  # 不杀流
    assert samples[0]["per_raw"] == pytest.approx(10 / 100)
    # err 回退（3<10）而 sent 仍在涨（200>100）：err 计数回退=设备复位/回绕，与
    # drive_nrf24_link 的 counter_reset 语义对齐——per_raw=None+counter_reset_err 注，
    # 不得以 0.0 冒充零丢包判据证据；retries 照常透出、累计口径照实
    assert samples[1]["per_raw"] is None
    assert samples[1]["per_note"] == "counter_reset_err"
    assert samples[1]["per_cum"] == pytest.approx(3 / 200)
    assert samples[1]["retries"] == 7
    assert set(samples[1]) - _BASE_KEYS == {"per_note"} | _DELTA_KEYS  # R176：另带两增量键
    # 后续窗以回退后的 err=3 为新基线恢复正常数值口径 (8-3)/(300-200)
    assert samples[2]["per_raw"] == pytest.approx(5 / 100)
    assert "per_note" not in samples[2]


def test_dut_esp32_counter_reset_err_exclusive_with_no_delta_and_overflow():
    # 三态互斥构造：no_delta（sent 增量 0）/ counter_reset_err（err 回退而 sent 涨）/
    # delta_overflow（err 增量>sent 增量），每窗恰落一种、不叠加
    lines = [
        _frame(1, 100, 5),   # 首帧基线窗：正常数值
        _frame(2, 100, 5),   # sent 增量 0 且 err 增量 0 → no_delta（非 counter_reset_err）
        _frame(3, 200, 3),   # err 增量 -2<0 且 sent 增量 100>0 → counter_reset_err
        _frame(4, 210, 80),  # err 增量 77>sent 增量 10 → delta_overflow
    ]
    samples = list(drive_esp32_link(_lines_cfg(lines)))
    assert samples[0]["per_raw"] == pytest.approx(5 / 100)
    assert "per_note" not in samples[0]
    assert samples[1]["per_note"] == "no_delta"
    assert samples[2]["per_note"] == "counter_reset_err"
    assert samples[3]["per_note"] == "delta_overflow"
    # 每窗 per_note 与 per_raw=None 恰同现同缺（数值在位不带注，带注必为 None）
    for s in samples:
        assert ("per_note" in s) == (s["per_raw"] is None)


def test_dut_esp32_consecutive_bad_frames_stop_tx_before_link_error():
    backend = _FakeBackend()
    lines = [_frame(1, 100, 1)] + ["garbage,not,a,frame"] * 5
    gen = drive_esp32_link(_lines_cfg(lines), {"backend": backend})
    got = []
    with pytest.raises(LinkError) as excinfo:
        for sample in gen:
            got.append(sample)
    # 坏帧不产出样本；首帧好样本已产出
    assert [s["seq"] for s in got] == [1]
    # 事件序：LinkError 抛出时 stop_tx 已先于 set_tx_gain(0) 调用过
    assert backend.calls == ["stop_tx", "set_tx_gain:0"]
    assert "5" in str(excinfo.value)  # 默认阈 5（与 drive_nrf24_link 同缺省）


def test_dut_esp32_sparse_bad_frames_counter_reset_continues():
    lines = (
        ["nope"] * 4
        + [_frame(1, 100, 1)]
        + ["nope"] * 4
        + [_frame(2, 200, 2)]
    )
    samples = list(drive_esp32_link(_lines_cfg(lines)))  # 4<5 不抛
    assert [s["seq"] for s in samples] == [1, 2]
    assert samples[1]["per_raw"] == pytest.approx(1 / 100)


def test_dut_esp32_lines_exhaustion_ends_normally():
    gen = drive_esp32_link(_lines_cfg([_frame(1, 10, 0)]))
    assert next(gen)["seq"] == 1
    with pytest.raises(StopIteration):  # 耗尽=正常结束，不是错误
        next(gen)
    assert list(drive_esp32_link(_lines_cfg([]))) == []


def test_dut_esp32_invalid_source_value_error():
    for bad_source in ("usb", "", None, 123):
        with pytest.raises(ValueError, match="source"):
            drive_esp32_link({"source": bad_source, "lines": []})


def test_dut_esp32_non_dict_config_value_error():
    with pytest.raises(ValueError, match="serial_config"):
        drive_esp32_link(["ESP,1,2,3,4,NA"])
    with pytest.raises(ValueError, match="baud"):
        drive_esp32_link(_lines_cfg([], baud=0))
    with pytest.raises(ValueError, match="bad_frame_limit"):
        drive_esp32_link(_lines_cfg([], bad_frame_limit=0))


def test_dut_esp32_lines_source_requires_lines_value_error():
    with pytest.raises(ValueError, match="lines"):
        drive_esp32_link({"source": "lines"})
    with pytest.raises(ValueError, match="lines"):
        drive_esp32_link({"source": "lines", "lines": 42})


def test_dut_esp32_missing_pyserial_link_error_with_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "serial", None)  # 模拟 pyserial 未安装
    with pytest.raises(LinkError) as excinfo:
        list(drive_esp32_link({"source": "serial", "port": "/dev/ttyUSB0"}))
    msg = str(excinfo.value)
    assert "pyserial" in msg and "pip install" in msg


def test_dut_esp32_missing_port_with_importable_serial_link_error(monkeypatch):
    def _serial_ok(port, baud):
        raise AssertionError("port 缺失时不应触达串口打开")

    _fake_serial_module(monkeypatch, _serial_ok)
    with pytest.raises(LinkError) as excinfo:
        list(drive_esp32_link({"source": "serial"}))  # port 缺省 None
    assert "port" in str(excinfo.value)


def test_dut_esp32_serial_open_failure_stops_tx_then_link_error(monkeypatch):
    # R156 起开串口走 shared start_serial_line_reader 的 probe 非侵入配方
    # （构造不连口→rts/dtr=False→open()）——打开失败在 open() 处原异常上抛。
    class _SerialOpenBoom:
        def __init__(self, **kwargs):
            pass

        def open(self):
            raise RuntimeError("could not open port '/dev/ttyUSB99'")

    _fake_serial_module(monkeypatch, _SerialOpenBoom)
    backend = _FakeBackend()
    cfg = {"source": "serial", "port": "/dev/ttyUSB99", "baud": 115200}
    with pytest.raises(LinkError) as excinfo:
        list(drive_esp32_link(cfg, {"backend": backend}))
    assert backend.calls == ["stop_tx", "set_tx_gain:0"]  # 先停发射再抛
    assert "could not open port" in str(excinfo.value)


def test_dut_esp32_stream_read_failure_stops_tx_then_link_error():
    backend = _FakeBackend()
    lines = _ExplodingLines([_frame(1, 100, 1)])
    gen = drive_esp32_link(_lines_cfg(lines), {"backend": backend})
    got = []
    with pytest.raises(LinkError) as excinfo:
        for sample in gen:
            got.append(sample)
    assert [s["seq"] for s in got] == [1]  # 断开前的好帧已产出
    assert backend.calls == ["stop_tx", "set_tx_gain:0"]  # 事件序：停发射先于抛错
    assert "OSError" in str(excinfo.value) and "disconnected" in str(excinfo.value)


def test_dut_esp32_rssi_na_passthrough_none():
    lines = [_frame(1, 50, 0, rssi="NA"), _frame(2, 100, 0, rssi="NA")]
    samples = list(drive_esp32_link(_lines_cfg(lines)))
    assert [s["rssi_dbm"] for s in samples] == [None, None]


def test_dut_esp32_timestamp_ms_monotonic():
    lines = [_frame(i, i * 10, 0) for i in range(1, 7)]
    samples = list(drive_esp32_link(_lines_cfg(lines)))
    stamps = [s["timestamp_ms"] for s in samples]
    assert all(ts > 0 for ts in stamps)
    assert all(later >= earlier for earlier, later in zip(stamps, stamps[1:]))


def test_dut_esp32_sample_key_set():
    samples = list(drive_esp32_link(_lines_cfg([_frame(1, 100, 2)])))
    # R176（演进轮⑭ B98）键集如实改写：正常样本＝既有 8 键＋两增量键，无其他附加键
    assert set(samples[0]) == _BASE_KEYS | _DELTA_KEYS
    values = samples[0]
    assert isinstance(values["timestamp_ms"], float)
    assert isinstance(values["seq"], int) and isinstance(values["per_raw"], float)
    assert isinstance(values["per_cum"], float) and isinstance(values["retries"], int)


def test_dut_esp32_custom_bad_frame_limit_threshold():
    # 阈值 3：第 3 个连续坏帧即断流
    backend = _FakeBackend()
    with pytest.raises(LinkError):
        list(drive_esp32_link(_lines_cfg(["x"] * 3, bad_frame_limit=3), {"backend": backend}))
    assert backend.calls == ["stop_tx", "set_tx_gain:0"]
    # 阈值 4：3 个坏帧+收尾好帧——不抛且好帧照常产出
    lines = ["x"] * 3 + [_frame(9, 30, 0)]
    samples = list(drive_esp32_link(_lines_cfg(lines, bad_frame_limit=4)))
    assert [s["seq"] for s in samples] == [9]


def test_dut_esp32_auto_run_token_two_rounds_both_actually_stop():
    """三轴中#2：ctx 未提供 token 时自生成 '_auto:' 写回——同 backend+同 ctx 两轮
    错误路径均实停（若无 token 机制，第二轮会被进程级幂等吞成 already_stopped）。"""
    backend = _FakeBackend()
    ctx = {"backend": backend}
    with pytest.raises(LinkError):
        list(drive_esp32_link(_lines_cfg(["x"] * 5), ctx))  # 默认阈 5
    assert ctx["run_token"].startswith("_auto:")
    assert backend.calls == ["stop_tx", "set_tx_gain:0"]
    # 第二轮（同 ctx 复用）：旧 '_auto:' token 换新 → 停发射运行级幂等仍实停
    token_first = ctx["run_token"]
    with pytest.raises(LinkError):
        list(drive_esp32_link(_lines_cfg(["x"] * 5), ctx))
    assert ctx["run_token"] != token_first
    assert ctx["run_token"].startswith("_auto:")
    assert backend.calls == ["stop_tx", "set_tx_gain:0"] * 2  # 两轮各实停一次


def test_dut_esp32_external_run_token_not_overwritten():
    """外部 token（无 '_auto:' 前缀）不被覆盖，两轮沿用同 token。"""
    backend = _FakeBackend()
    ctx = {"backend": backend, "run_token": "caller-token"}
    with pytest.raises(LinkError):
        list(drive_esp32_link(_lines_cfg(["x"] * 5, bad_frame_limit=2), ctx))
    assert ctx["run_token"] == "caller-token"
    assert backend.calls == ["stop_tx", "set_tx_gain:0"]
    # 同外部 token 再触发：停发射幂等 already_stopped（不再实打两步）
    with pytest.raises(LinkError):
        list(drive_esp32_link(_lines_cfg(["x"] * 2, bad_frame_limit=2), ctx))
    assert ctx["run_token"] == "caller-token"
    assert backend.calls == ["stop_tx", "set_tx_gain:0"]  # 未增长


# ---------------------------------------------------------------------------
# R156：serial 源改经 start_serial_line_reader——mock 句柄注入三断言
# A1/R158：消费形态锁定手动 next（per_tick_idle StopIteration=本 tick 无帧续轮）
# A8/MUT2：read_timeout_s 形状错即拒 + 停发射先于 join 交错断言
# ---------------------------------------------------------------------------
class _FakeReaderHandle:
    """start_serial_line_reader 假句柄：后台线程按延迟表喂行，耗尽即收尾
    （alive→False=行流耗尽自然结束）；error 注入读线程留档异常语义；
    journal 在位时 join 追记 'join' 行（MUT2 停发射/收尾交错断言素材）。"""

    def __init__(self, plan, error=None, journal=None):
        # plan: list[(delay_s, line)]——逐行延迟入队（帧间隔可编排）；error: 流末留档
        self.queue = queue.Queue()
        self.stop_event = threading.Event()
        self.join_calls = 0
        self._journal = journal
        self._error = error
        self._thread = threading.Thread(target=self._produce, args=(list(plan),), daemon=True)
        self._thread.start()

    def _produce(self, plan):
        for delay, line in plan:
            if self.stop_event.wait(delay):
                return  # 停止请求即止（不再入队）
            self.queue.put(line)

    def __getitem__(self, key):  # 真句柄为 dict：订阅访问契约由本垫片承载
        return getattr(self, key)

    def dropped(self):
        return 0

    def error(self):
        return self._error

    def alive(self):
        return self._thread.is_alive()

    def join(self, timeout=None):
        self.join_calls += 1
        self.stop_event.set()
        self._thread.join(timeout)
        if self._journal is not None:
            self._journal.append("join")


def _patch_reader(monkeypatch, handle):
    monkeypatch.setattr(
        "src.drive_esp32_link.drive_esp32_link.start_serial_line_reader",
        lambda serial_config, max_queue=1000: handle,
    )


def _drain(gen):
    """手动 next 消费（A1/R158 消费形态锁定——非 for 循环）：per_tick_idle
    StopIteration=本 tick 无帧续轮（静默口不终止流）；终态 StopIteration/异常止。"""
    out = []
    while True:
        try:
            out.append(next(gen))
        except StopIteration:
            if getattr(gen, "per_tick_idle", False):
                continue
            return out


def test_dut_esp32_serial_queue_consumes_slow_frames_without_blocking(monkeypatch):
    """① serial 源消费路径：帧间隔 0.7s>queue.get tick 0.5s——空窗 tick 以
    StopIteration+per_tick_idle 归还（手动 next 续轮不阻塞编排），慢帧照常
    产出且样本口径零变；耗尽自然结束（不算错误）；收尾恰一次 stop→join。"""
    backend = _FakeBackend()
    handle = _FakeReaderHandle([
        (0.0, _frame(1, 100, 1)),
        (0.7, _frame(2, 200, 4)),  # 帧间隔>tick：必经本 tick 空轮
    ])
    _patch_reader(monkeypatch, handle)
    gen = drive_esp32_link(
        {"source": "serial", "port": "/dev/ttyUSB0"}, {"backend": backend}
    )
    start = time.monotonic()
    samples = _drain(gen)
    elapsed = time.monotonic() - start
    assert [s["seq"] for s in samples] == [1, 2]  # 慢帧未丢：本 tick 空不终止流
    assert samples[0]["per_raw"] == pytest.approx(1 / 100)
    assert samples[1]["per_raw"] == pytest.approx(3 / 100)
    # R176（演进轮⑭ B98）键集如实改写：既有 8 键零变＋两增量键；本垫片喂的是
    # 普通 str 行（无 arrival_ts）→ 不带 frame_ts（带戳行键集见文末 R176 用例）
    assert set(samples[0]) == _BASE_KEYS | _DELTA_KEYS
    assert 1.0 <= elapsed < 4.0  # 等到慢帧（0.7s+尾轮空窗）且不挂死
    assert backend.calls == []  # 自然耗尽不停发射
    assert gen.per_tick_idle is False  # 终态翻 False（真耗尽）
    with pytest.raises(StopIteration):
        next(gen)  # 终态恒 StopIteration
    assert handle.join_calls == 1  # 收尾：置 stop→join 恰一次
    assert handle.stop_event.is_set()


def test_dut_esp32_serial_queue_bad_streak_stops_tx_then_link_error(monkeypatch):
    """② serial 源坏帧超阈：经行队列路径语义零变——先停发射再抛 LinkError；
    MUT2 交错断言：journal 时序锁死停发射（stop_tx→set_tx_gain(0)）先于
    handle join 完成。"""
    backend = _FakeBackend()
    handle = _FakeReaderHandle(
        [(0.0, _frame(1, 100, 1))] + [(0.0, "garbage,not,a,frame")] * 5,
        journal=backend.calls,
    )
    _patch_reader(monkeypatch, handle)
    gen = drive_esp32_link(
        {"source": "serial", "port": "/dev/ttyUSB0"}, {"backend": backend}
    )
    got = [next(gen)]  # 首拉：开串口+耗好帧（boot 窗起点建立）
    gen._serial_opened_at -= 3600.0  # 出 boot 豁免窗（同 nrf24 新语义）
    with pytest.raises(LinkError) as excinfo:
        while True:
            got.append(next(gen))
    assert [s["seq"] for s in got] == [1]  # 首好帧已产出，随后 5 连坏断流
    # MUT2：停发射两步先于 join 完成（同 journal 调用序比对——次序可变异即红）
    assert backend.calls[:2] == ["stop_tx", "set_tx_gain:0"]
    assert backend.calls.index("stop_tx") < backend.calls.index("join")
    assert backend.calls[-1] == "join"
    assert handle.join_calls == 1
    assert "5" in str(excinfo.value)
    assert gen.per_tick_idle is False  # 错误终态：不再续流


def test_dut_esp32_serial_queue_reader_error_stops_tx_then_link_error(monkeypatch):
    """③ 读线程留档异常（串口断开语境）：已产出样本保留，先停发射再抛
    LinkError（链上原始异常）。"""
    backend = _FakeBackend()
    handle = _FakeReaderHandle(
        [(0.0, _frame(1, 100, 1)), (0.0, _frame(2, 200, 4))],
        error=OSError("device disconnected"),
    )
    _patch_reader(monkeypatch, handle)
    gen = drive_esp32_link(
        {"source": "serial", "port": "/dev/ttyUSB0"}, {"backend": backend}
    )
    got = []
    with pytest.raises(LinkError) as excinfo:
        while True:
            got.append(next(gen))
    assert [s["seq"] for s in got] == [1, 2]  # 断开前好帧已产出
    assert isinstance(excinfo.value.__cause__, OSError)
    assert "disconnected" in str(excinfo.value.__cause__)
    assert backend.calls == ["stop_tx", "set_tx_gain:0"]
    assert handle.join_calls == 1


def test_dut_esp32_serial_silent_port_ticks_keep_stop_checks_alive(monkeypatch):
    """A1 回归锁（电池场景正式化）：静默口（队列空、读线程存活）下 next()
    每 tick 至多等一个 get 窗即归还 StopIteration——外部停标志检查逐 tick 照常
    执行（N 次/约 2s < 3s 窗，旧 while-True 生成器此处即无限阻塞）；帧到达后
    复活消费；close() 收尾 stop→join 自然收尾。"""
    backend = _FakeBackend()
    # 远期帧（60s 后）保读线程存活=静默但开着的口
    handle = _FakeReaderHandle([(60.0, _frame(9, 90, 9))])
    _patch_reader(monkeypatch, handle)
    gen = drive_esp32_link(
        {"source": "serial", "port": "/dev/ttyUSB0"}, {"backend": backend}
    )
    stop_flag = {"flag": False}
    stop_checks = 0
    start = time.monotonic()
    for _ in range(4):  # 4 tick × 0.5s get 窗：静默期停检逐 tick 可执行
        with pytest.raises(StopIteration):
            next(gen)
        assert gen.per_tick_idle is True  # 本 tick 无帧≠真耗尽
        _ = bool(stop_flag["flag"])  # 外部停标志检查（消费方语义）照常执行
        stop_checks += 1
    elapsed = time.monotonic() - start
    assert stop_checks == 4
    assert 1.5 <= elapsed < 3.0  # 每 tick 归还（≤0.5s/tick）：静默口不挂死编排
    assert backend.calls == []  # 无帧无错：不触发停发射
    assert not handle.stop_event.is_set()  # 流未收尾：口保持开
    # 复活语义：StopIteration 后 next() 再取到帧（迟到帧照常消费）
    handle.queue.put(_frame(1, 100, 1))
    sample = next(gen)
    assert sample["seq"] == 1
    assert sample["per_raw"] == pytest.approx(1 / 100)
    assert sample["source"] == "esp32"
    # 协作停收尾：close() → stop_event 置位 → join 恰一次（serial 迭代器自然收尾）
    gen.close()
    assert handle.stop_event.is_set()
    assert handle.join_calls == 1
    with pytest.raises(StopIteration):
        next(gen)  # close 后终态恒 StopIteration


def test_dut_esp32_read_timeout_shape_rejected_before_open_link_error(monkeypatch):
    """A8：serial 源 read_timeout_s 形状错（非正有限数）调用时即 LinkError——
    打开串口前拒（链路未建立不停发射：stop journal 空），文案不含「疑似断开」；
    lines 源不消费此键零变。"""
    def _never_open(port, baud):
        raise AssertionError("形状错不得触达串口打开")

    _fake_serial_module(monkeypatch, _never_open)
    for bad in (0, -0.5, float("nan"), float("inf"), "0.5", True):
        backend = _FakeBackend()
        with pytest.raises(LinkError) as excinfo:
            drive_esp32_link(
                {"source": "serial", "port": "/dev/ttyUSB0", "read_timeout_s": bad},
                {"backend": backend},
            )
        msg = str(excinfo.value)
        assert "read_timeout_s" in msg and "疑似断开" not in msg
        assert backend.calls == []  # 链路未建立：未停发射
    # lines 源不消费该键（沿既有口径）：坏值不拒、驱动照常出样本
    samples = list(drive_esp32_link(
        _lines_cfg([_frame(1, 100, 1)], read_timeout_s=0)
    ))
    assert [s["seq"] for s in samples] == [1]


# ---------------------------------------------------------------------------
# 演进轮⑭ B98/R176：样本带原始增量与帧到达时刻
# ---------------------------------------------------------------------------
def test_dut_esp32_r176_serial_source_sample_carries_deltas_and_frame_ts(monkeypatch):
    """R176 串口源（假队列喂 StampedLine 行）：样本带 sent_delta/err_delta 原值，
    frame_ts＝该行的 arrival_ts（读线程入队时打的到达时刻，非取走时刻）；键集＝
    既有 8 键＋两增量键＋frame_ts，别无他键；per_raw 既有口径零变。"""
    first = StampedLine(_frame(1, 100, 5), 1111.5)
    second = StampedLine(_frame(2, 125, 8), 2222.25)
    handle = _FakeReaderHandle([(0.0, first), (0.0, second)])
    _patch_reader(monkeypatch, handle)
    samples = _drain(drive_esp32_link({"source": "serial", "port": "/dev/ttyUSB0"}))
    assert [s["seq"] for s in samples] == [1, 2]
    assert [s["sent_delta"] for s in samples] == [100, 25]
    assert [s["err_delta"] for s in samples] == [5, 3]
    assert [s["frame_ts"] for s in samples] == [first.arrival_ts, second.arrival_ts]
    assert set(samples[0]) == _BASE_KEYS | _DELTA_KEYS | {"frame_ts"}
    # 既有口径零变
    assert samples[0]["per_raw"] == pytest.approx(5 / 100)
    assert samples[1]["per_raw"] == pytest.approx(3 / 25)
    assert all("per_note" not in s for s in samples)


def test_dut_esp32_r176_lines_source_sample_carries_deltas_without_frame_ts():
    """R176 lines 源（普通字符串行）：样本带两个增量键、不带 frame_ts 键。"""
    samples = list(drive_esp32_link(_lines_cfg([_frame(1, 100, 5), _frame(2, 150, 9)])))
    assert [s["seq"] for s in samples] == [1, 2]
    assert [s["sent_delta"] for s in samples] == [100, 50]
    assert [s["err_delta"] for s in samples] == [5, 4]
    assert all("frame_ts" not in s for s in samples)


def test_dut_esp32_r176_delta_keys_carry_raw_values_across_window_kinds():
    """R176 原值如实：正常、blocked、no_delta、delta_overflow、counter_reset、
    counter_reset_err 六种情形的增量键取值（负数原值——不截零不取绝对值；窗不可比
    时照涨的增量也如实带正数）；窗注记与 per_raw 既有口径零变（对照用）；回退后
    新基线恢复数值口径。"""
    lines = [
        _frame(1, 100, 5),   # 流首基线窗（首帧增量即累计读数）
        _frame(2, 125, 8),   # 正常：sent +25／err +3
        _frame(3, 125, 14),  # blocked：sent 冻结、err +6
        _frame(4, 125, 14),  # no_delta：0／0
        _frame(5, 135, 30),  # delta_overflow：err +16 > sent +10
        _frame(6, 200, 3),   # counter_reset_err：sent +65、err −27
        _frame(7, 98, 10),   # counter_reset：sent −102、err +7
        _frame(8, 128, 13),  # 回退后新基线：恢复 +30／+3
    ]
    samples = list(drive_esp32_link(_lines_cfg(lines)))
    assert [(s["sent_delta"], s["err_delta"], s.get("per_note")) for s in samples] == [
        (100, 5, None),                  # 首帧：基线取 0，增量即累计读数
        (25, 3, None),                   # 正常
        (0, 6, "blocked"),               # blocked
        (0, 0, "no_delta"),              # no_delta
        (10, 16, "delta_overflow"),      # delta_overflow：增量原值照带
        (65, -27, "counter_reset_err"),  # counter_reset_err：err 负数原值
        (-102, 7, "counter_reset"),      # counter_reset：sent 负数原值、err 照涨
        (30, 3, None),                   # 回退后恢复
    ]
    assert all(
        isinstance(s["sent_delta"], int) and isinstance(s["err_delta"], int)
        for s in samples
    )
    # 对照：既有口径零变
    assert samples[1]["per_raw"] == pytest.approx(3 / 25)
    assert samples[2]["per_raw"] == 1.0
    assert all(samples[i]["per_raw"] is None for i in (3, 4, 5, 6))
    assert samples[7]["per_raw"] == pytest.approx(3 / 30)
