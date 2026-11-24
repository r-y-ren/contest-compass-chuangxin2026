"""drive_nrf24_link 对抗测试：正常帧流增量口径、坏帧处置（阈下清零/超阈先停发射再抛）、
断开处置（源异常先停发射）、行流耗尽自然结束、样本形状（键集/无 rssi/rpd bool/时间戳
单调）、config/ctx 即刻校验（Ruling⑰①③ 新形状：source='serial'|'lines'+lines 收迭代
器+bad_frame_limit 键）、运行级 run_token 贯通停发射、delta 溢出如实标注；
R156 serial 源读线程接入（mock 句柄注入——真线程行为经 shared 单测承载）；
A1/R158 per-tick 消费（静默口多 tick 停检照常/复活续流）+A8 read_timeout_s
形状错调用即 LinkError 不停发射+MUT2 停发射先于 join 交错断言；
R176（演进轮⑭ B98）样本带原始增量与帧到达时刻（串口源 StampedLine 行：
sent_delta/lost_delta 原值＋frame_ts＝arrival_ts；lines 源不带 frame_ts；
四分类各情形增量键原值）。"""
from __future__ import annotations

import queue
import sys
import threading
import time
import types

import pytest

from src.drive_nrf24_link.drive_nrf24_link import LinkError, drive_nrf24_link
from src.shared.start_serial_line_reader import StampedLine
from src.shared.stop_transmit_safely import stop_transmit_safely


class _RecordingBackend:
    """记录调用顺序的假停发射后端（stop_tx → set_tx_gain(0)）。"""

    def __init__(self) -> None:
        self.journal: list = []

    def stop_tx(self) -> None:
        self.journal.append("stop_tx")

    def set_tx_gain(self, gain) -> None:
        self.journal.append(("set_tx_gain", gain))


def _line(seq: int, sent: int, lost: int, retries: int, rpd: int) -> str:
    return f"NRF,{seq},{sent},{lost},{retries},{rpd}"


def _drive(lines, ctx=None, **overrides):
    """以行序列构造新形状 config（source='lines'+lines 收迭代器，port 可缺）并驱动
    （overrides 覆写 baud/bad_frame_limit 等键）。"""
    config = {"source": "lines", "lines": iter(lines)}
    config.update(overrides)
    return drive_nrf24_link(config, ctx=ctx)


def test_dut_nrf24_normal_stream_per_increments():
    """① 正常帧流：一好帧一样本，per_raw=lost 增量/sent 增量、retries 为窗增量。"""
    lines = [
        _line(1, 100, 5, 3, 1),
        _line(2, 200, 12, 8, 0),
        _line(3, 330, 20, 15, 1),
    ]
    samples = list(_drive(lines, baud=115200))
    assert len(samples) == 3
    assert all(s["link"] == "nrf24" for s in samples)
    assert samples[0]["per_raw"] == pytest.approx(5 / 100)
    assert samples[1]["per_raw"] == pytest.approx(7 / 100)
    assert samples[2]["per_raw"] == pytest.approx(8 / 130)
    assert [s["retries"] for s in samples] == [3, 5, 7]
    assert all("per_note" not in s for s in samples)


def test_dut_nrf24_no_delta_note():
    """② 无增量窗：sent 增量为 0 → per_raw=None + per_note='no_delta'，后续窗恢复。"""
    lines = [
        _line(1, 100, 5, 3, 0),
        _line(2, 100, 5, 3, 1),  # 计数原地踏步
        _line(3, 150, 9, 9, 0),
    ]
    samples = list(_drive(lines))
    assert samples[0]["per_raw"] == pytest.approx(0.05)
    assert samples[1]["per_raw"] is None
    assert samples[1]["per_note"] == "no_delta"
    assert samples[1]["retries"] == 0
    assert samples[1]["rpd"] is True  # 门限位逐帧独立，无增量窗照常透传
    assert samples[2]["per_raw"] == pytest.approx(4 / 50)
    assert "per_note" not in samples[2]


def test_dut_nrf24_delta_overflow_annotated_not_fatal():
    """中#3 delta 溢出：lost 增量>sent 增量（物理不可能）→ per_raw=None+
    'delta_overflow' 注——不杀流、重传增量照实透出，后续窗恢复数值口径。"""
    lines = [
        _line(1, 100, 5, 3, 0),
        _line(2, 110, 30, 4, 1),  # lost 增量 25 > sent 增量 10
        _line(3, 210, 35, 6, 0),
    ]
    samples = list(_drive(lines))
    assert samples[0]["per_raw"] == pytest.approx(5 / 100)
    assert samples[1]["per_raw"] is None
    assert samples[1]["per_note"] == "delta_overflow"
    assert samples[1]["retries"] == 1  # 溢出窗重传增量照实透出
    assert samples[1]["rpd"] is True
    assert samples[2]["per_raw"] == pytest.approx(5 / 100)  # (35-30)/(210-110)
    assert samples[2]["retries"] == 2
    assert "per_note" not in samples[2]


def test_dut_nrf24_bad_streak_stops_tx_before_link_error():
    """③ 坏帧超阈：先停发射（两步齐全）再抛 LinkError——异常传出即证停发射已发生。"""
    be = _RecordingBackend()
    lines = [_line(1, 50, 2, 1, 0), "garbage", "NRF,1,2", "", 123]
    gen = _drive(lines, ctx={"backend": be}, bad_frame_limit=3)
    collected = []
    with pytest.raises(LinkError) as ei:
        for sample in gen:
            collected.append(sample)
    assert len(collected) == 1  # 首个好帧已产出，随后 3 连坏触发
    assert be.journal == ["stop_tx", ("set_tx_gain", 0)]
    assert ei.value.stop_result is not None
    assert ei.value.stop_result["status"] == "stopped"
    assert "帧损坏超阈" in str(ei.value)


def test_dut_nrf24_default_bad_frame_limit_is_five():
    """Ruling⑰ 阈键统一：bad_frame_limit 缺省 5——4 连坏容忍、5 连坏断流。"""
    assert len(list(_drive(["x"] * 4 + [_line(1, 10, 0, 0, 0)]))) == 1
    be = _RecordingBackend()
    with pytest.raises(LinkError):
        list(_drive(["x"] * 5, ctx={"backend": be}))
    assert be.journal == ["stop_tx", ("set_tx_gain", 0)]


def test_dut_nrf24_sporadic_bad_frames_tolerated_and_streak_resets():
    """④ 零星坏帧：好帧将连续坏帧计数清零，阈下永不触发停发射/LinkError。"""
    be = _RecordingBackend()
    lines = [
        "x",
        _line(1, 10, 0, 0, 0),
        "y",
        _line(2, 20, 1, 1, 1),
        "z",
        _line(3, 30, 2, 2, 0),
    ]
    samples = list(_drive(lines, ctx={"backend": be}, bad_frame_limit=3))
    assert len(samples) == 3  # 坏帧只跳过不产出
    assert be.journal == []
    assert samples[2]["per_raw"] == pytest.approx(1 / 10)


def test_dut_nrf24_lines_exhausted_natural_end_no_stop():
    """⑤ 行流耗尽自然结束：正常收尾不产错、不停发射（收尾停发射归编排方）；空流空产。"""
    be = _RecordingBackend()
    samples = list(_drive([_line(1, 10, 1, 0, 0), _line(2, 25, 3, 2, 1)], ctx={"backend": be}))
    assert len(samples) == 2
    assert be.journal == []
    assert list(_drive([], ctx={"backend": be})) == []


def test_dut_nrf24_rpd_passthrough_bool():
    """⑥ rpd 门限位透传：0/1 → bool False/True；bytes 行与 \\r\\n 行尾同径解析。"""
    lines = [
        b"NRF,1,10,0,0,0\r\n",
        "NRF,2,20,1,1,1",
        b"NRF,3,30,3,2,0",
    ]
    samples = list(_drive(lines))
    assert [s["rpd"] for s in samples] == [False, True, False]
    assert all(isinstance(s["rpd"], bool) for s in samples)


def test_dut_nrf24_sample_has_no_rssi_key():
    """⑦ 口径断言：NRF24 样本不含 rssi/rssi_dbm 键（无 RSSI 口径）。"""
    lines = [
        _line(1, 10, 1, 0, 1),
        _line(2, 10, 1, 0, 0),  # 无增量窗同样不带
        _line(3, 20, 2, 1, 1),
    ]
    for sample in list(_drive(lines)):
        assert "rssi" not in sample
        assert "rssi_dbm" not in sample


def test_dut_nrf24_invalid_config_rejected_eagerly():
    """⑧ config 非法即刻拒（ValueError，调用时抛出不消费行流）——新形状口径。"""
    bad_configs = [
        None,
        "/dev/ttyUSB0",
        7,
        {"source": "usb"},  # source 非法
        {"source": "usb", "lines": []},
        {"port": "/dev/x", "source": iter([_line(1, 1, 0, 0, 0)])},  # 旧形态：source 直收迭代器
        {"port": "/dev/x", "source": []},  # 旧形态：source 收列表
        {"source": "lines"},  # lines 模式缺 lines
        {"source": "lines", "lines": 42},  # lines 不可迭代
        {"source": "lines", "lines": [], "baud": 0},
        {"source": "lines", "lines": [], "baud": True},
        {"source": "lines", "lines": [], "baud": "115200"},
        {"source": "lines", "lines": [], "baud": 115200.0},
        {"source": "serial", "port": 3},  # port 非 str|None
        {"source": "lines", "lines": [], "bad_frame_limit": 0},
        {"source": "lines", "lines": [], "bad_frame_limit": True},
        {"source": "lines", "lines": [], "bad_frame_limit": 2.5},
    ]
    for config in bad_configs:
        with pytest.raises(ValueError):
            drive_nrf24_link(config)


def test_dut_nrf24_old_source_iterator_shape_rejected_with_migration_hint():
    """Ruling⑰①③ 不兼容历史包袱：旧「source 直收迭代器」形态拒收，消息含迁移提示。"""
    with pytest.raises(ValueError, match="source='lines'"):
        drive_nrf24_link({"port": "/dev/ttyUSB0", "source": iter([b"NRF,1,2,3,4,0"])})


def test_dut_nrf24_lines_mode_port_optional():
    """lines 模式 port 可缺（新形状）：无 port 照常驱动出样本。"""
    samples = list(drive_nrf24_link({"source": "lines", "lines": iter([_line(1, 10, 1, 0, 0)])}))
    assert len(samples) == 1 and samples[0]["link"] == "nrf24"


def test_dut_nrf24_invalid_ctx_rejected_eagerly():
    """⑧b ctx 非 dict/None 即刻拒（ValueError）。"""
    with pytest.raises(ValueError):
        drive_nrf24_link({"source": "lines", "lines": []}, ctx=123)


def test_dut_nrf24_timestamps_monotonic_nondecreasing():
    """⑨ 时间戳：float 单调钟 ms，严格非降且恒正。"""
    lines = [_line(i, i * 10, i, 0, 0) for i in range(1, 7)]
    timestamps = [s["timestamp_ms"] for s in list(_drive(lines))]
    assert all(isinstance(t, float) and t > 0 for t in timestamps)
    assert all(later >= earlier for earlier, later in zip(timestamps, timestamps[1:]))


def test_dut_nrf24_sample_key_set_exact():
    """⑩ 键集：常规样本恰 7 键（既有 5 键＋R176 增 sent_delta/lost_delta 两增量键）；
    不可比窗恰 7 键+per_note，别无他键。

    〔R176（演进轮⑭ B98）如实改写：原断言「常规样本恰 5 键」随样本增带窗增量
    原值改写为「恰 7 键」，其余断言不放松；本用例走 lines 源普通字符串行——
    无到达时刻，不带 frame_ts（串口源键集见下方 R176 串口源用例）。〕"""
    lines = [
        _line(1, 100, 5, 3, 1),
        _line(2, 100, 5, 3, 0),  # 无增量窗
        _line(3, 150, 9, 9, 1),
    ]
    samples = list(_drive(lines))
    base = {"timestamp_ms", "link", "per_raw", "retries", "rpd", "sent_delta", "lost_delta"}
    assert set(samples[0]) == base
    assert set(samples[1]) == base | {"per_note"}
    assert set(samples[2]) == base


def test_dut_nrf24_counter_regression_rebaselines():
    """⑪ 计数回退（复位/回绕）：per_note='counter_reset'、per_raw=None、重定基线后恢复。"""
    lines = [
        _line(1, 100, 5, 3, 0),
        _line(2, 50, 2, 1, 0),  # sent/lost/retries 全回退
        _line(3, 120, 6, 4, 1),
    ]
    samples = list(_drive(lines))
    assert samples[1]["per_raw"] is None
    assert samples[1]["per_note"] == "counter_reset"
    assert samples[1]["retries"] == 0  # 回退窗不硬算负增量
    assert samples[2]["per_raw"] == pytest.approx(4 / 70)  # 以回退后读数为新基线
    assert samples[2]["retries"] == 3


def test_dut_nrf24_sent_frozen_lost_growth_is_blocked():
    """⑪b B91 补审补测（修前零覆盖）：sent 冻结（增量 0）+ lost 增长 →
    blocked（per_raw=1.0）——完全阻断区读数（TX 干扰强到 ESB 零包送达），
    与真 0/0（no_delta）区分；与 esp32 侧 blocked 语义对称。"""
    lines = [
        _line(1, 100, 5, 3, 0),
        _line(2, 100, 12, 3, 0),  # sent 冻结 + lost 增长 7 → blocked
        _line(3, 100, 12, 3, 0),  # 真 0/0（无发包活动）→ no_delta
    ]
    samples = list(_drive(lines))
    assert samples[0]["per_raw"] == pytest.approx(5 / 100)
    assert "per_note" not in samples[0]
    assert samples[1]["per_raw"] == 1.0
    assert samples[1]["per_note"] == "blocked"
    assert samples[1]["retries"] == 0  # retries 增量 0 照常透出
    assert samples[2]["per_raw"] is None
    assert samples[2]["per_note"] == "no_delta"


def test_dut_nrf24_source_exception_stops_then_link_error():
    """⑫ 断开处置：行流迭代抛异常 → 已产出样本保留，先停发射再 LinkError（链上原异常）。"""
    be = _RecordingBackend()

    def _src():
        yield _line(1, 50, 2, 1, 0)
        yield _line(2, 80, 5, 2, 0)
        raise RuntimeError("serial disconnect")

    gen = drive_nrf24_link({"source": "lines", "lines": _src()}, ctx={"backend": be})
    collected = []
    with pytest.raises(LinkError) as ei:
        for sample in gen:
            collected.append(sample)
    assert len(collected) == 2
    assert isinstance(ei.value.__cause__, RuntimeError)
    assert "serial disconnect" in str(ei.value.__cause__)
    assert be.journal == ["stop_tx", ("set_tx_gain", 0)]
    assert ei.value.stop_result["status"] == "stopped"


def test_dut_nrf24_lazy_until_first_next():
    """⑬ 惰性：调用只做校验不消费行流，返回迭代器，首个 next 才开始读行。"""
    consumed: list = []

    def _src():
        for text in [_line(1, 10, 1, 0, 0), _line(2, 20, 2, 1, 1)]:
            consumed.append(text)
            yield text

    gen = drive_nrf24_link({"source": "lines", "lines": _src()})
    assert consumed == []
    assert hasattr(gen, "__next__")
    first = next(gen)
    assert len(consumed) == 1
    assert first["link"] == "nrf24"


def test_dut_nrf24_missing_pyserial_link_error_with_install_hint(monkeypatch):
    """serial 源 pyserial 缺失→LinkError（含安装提示；链路从未建立不停发射）。"""
    monkeypatch.setitem(sys.modules, "serial", None)
    with pytest.raises(LinkError) as ei:
        list(drive_nrf24_link({"source": "serial", "port": "/dev/ttyUSB0"}))
    msg = str(ei.value)
    assert "pyserial" in msg and "pip install" in msg
    assert ei.value.stop_result is None  # 未建链：无停发射结果


def test_dut_nrf24_missing_port_link_error_serial_source(monkeypatch):
    """serial 源 port 缺失→LinkError（含配置提示），且不触达串口打开。"""
    def _serial_ok(port, baud):
        raise AssertionError("port 缺失时不应触达串口打开")

    fake = types.ModuleType("serial")
    fake.SerialException = type("SerialException", (Exception,), {})
    fake.Serial = _serial_ok
    monkeypatch.setitem(sys.modules, "serial", fake)
    with pytest.raises(LinkError) as ei:
        list(drive_nrf24_link({"source": "serial"}))  # port 缺省 None
    assert "port" in str(ei.value)


def test_dut_nrf24_external_run_token_threaded_to_stop():
    """⑭ token 贯通：外部 run_token 原样用于停发射——同 token 再停 already_stopped、
    换 token 重实停（运行级幂等，未被 '_auto:' 覆盖）。"""
    be = _RecordingBackend()
    with pytest.raises(LinkError):
        list(_drive(["a", "b", "c"], ctx={"backend": be, "run_token": "tok-1"}, bad_frame_limit=3))
    assert stop_transmit_safely(be, run_token="tok-1")["status"] == "already_stopped"
    assert stop_transmit_safely(be, run_token="tok-2")["status"] == "stopped"


def test_dut_nrf24_auto_run_token_two_rounds_both_actually_stop():
    """'_auto:' 机制：同 backend+同 ctx 两轮错误路径均实停（旧 '_auto:' token 换新）。"""
    be = _RecordingBackend()
    ctx = {"backend": be}
    with pytest.raises(LinkError):
        list(_drive(["x"] * 5, ctx=ctx))  # 默认阈 5
    assert ctx["run_token"].startswith("_auto:")
    assert be.journal == ["stop_tx", ("set_tx_gain", 0)]
    token_first = ctx["run_token"]
    with pytest.raises(LinkError):
        list(_drive(["x"] * 5, ctx=ctx))
    assert ctx["run_token"] != token_first and ctx["run_token"].startswith("_auto:")
    assert be.journal == ["stop_tx", ("set_tx_gain", 0)] * 2  # 两轮各实停一次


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
        "src.drive_nrf24_link.drive_nrf24_link.start_serial_line_reader",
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


def test_dut_nrf24_serial_queue_consumes_slow_frames_without_blocking(monkeypatch):
    """① serial 源消费路径：帧间隔 0.7s>queue.get tick 0.5s——空窗 tick 以
    StopIteration+per_tick_idle 归还（手动 next 续轮不阻塞编排），慢帧照常
    产出且样本口径零变；耗尽自然结束（不停发射）；收尾恰一次 stop→join。"""
    be = _RecordingBackend()
    handle = _FakeReaderHandle([
        (0.0, _line(1, 100, 5, 3, 1)),
        (0.7, _line(2, 200, 12, 8, 0)),  # 帧间隔>tick：必经本 tick 空轮
    ])
    _patch_reader(monkeypatch, handle)
    gen = drive_nrf24_link(
        {"source": "serial", "port": "/dev/ttyUSB0"}, ctx={"backend": be}
    )
    start = time.monotonic()
    samples = _drain(gen)
    elapsed = time.monotonic() - start
    assert len(samples) == 2  # 慢帧未丢：本 tick 空不终止流
    assert samples[0]["per_raw"] == pytest.approx(5 / 100)
    assert samples[1]["per_raw"] == pytest.approx(7 / 100)
    # R176（演进轮⑭ B98）键集如实改写：样本增带 sent_delta/lost_delta；本垫片喂的
    # 是普通 str 行（无 arrival_ts）→ 不带 frame_ts（带戳行的键集见下方 R176 用例）
    assert set(samples[0]) == {
        "timestamp_ms", "link", "per_raw", "retries", "rpd", "sent_delta", "lost_delta"
    }
    assert 1.0 <= elapsed < 4.0  # 等到慢帧（0.7s+尾轮空窗）且不挂死
    assert be.journal == []  # 自然耗尽不停发射（刻意口径）
    assert gen.per_tick_idle is False  # 终态翻 False（真耗尽）
    with pytest.raises(StopIteration):
        next(gen)  # 终态恒 StopIteration
    assert handle.join_calls == 1  # 收尾：置 stop→join 恰一次
    assert handle.stop_event.is_set()


def test_dut_nrf24_serial_queue_bad_streak_stops_tx_then_link_error(monkeypatch):
    """② serial 源坏帧超阈：经行队列路径语义零变——先停发射再抛 LinkError；
    MUT2 交错断言：journal 时序锁死停发射（stop_tx→set_tx_gain(0)）先于
    handle join 完成。"""
    be = _RecordingBackend()
    handle = _FakeReaderHandle(
        [(0.0, _line(1, 50, 2, 1, 0))] + [(0.0, "garbage")] * 3,
        journal=be.journal,
    )
    _patch_reader(monkeypatch, handle)
    gen = drive_nrf24_link(
        {"source": "serial", "port": "/dev/ttyUSB0", "bad_frame_limit": 3},
        ctx={"backend": be},
    )
    collected = [next(gen)]  # 首拉：开串口+耗好帧（boot 窗起点建立）
    gen._serial_opened_at -= 3600.0  # 出 boot 豁免窗（窗内坏帧只计 boot_noise——新语义）
    with pytest.raises(LinkError) as ei:
        while True:
            collected.append(next(gen))
    assert len(collected) == 1
    # MUT2：停发射两步先于 join 完成（同 journal 调用序比对——次序可变异即红）
    assert be.journal[:2] == ["stop_tx", ("set_tx_gain", 0)]
    assert be.journal.index("stop_tx") < be.journal.index("join")
    assert be.journal[-1] == "join"
    assert handle.join_calls == 1
    assert "帧损坏超阈" in str(ei.value)
    assert gen.per_tick_idle is False  # 错误终态：不再续流


def test_dut_nrf24_serial_queue_reader_error_stops_tx_then_link_error(monkeypatch):
    """③ 读线程留档异常（串口断开语境）：已产出样本保留，先停发射再抛
    LinkError（链上原始异常）。"""
    be = _RecordingBackend()
    handle = _FakeReaderHandle(
        [(0.0, _line(1, 50, 2, 1, 0)), (0.0, _line(2, 80, 5, 2, 0))],
        error=RuntimeError("serial disconnect"),
    )
    _patch_reader(monkeypatch, handle)
    gen = drive_nrf24_link(
        {"source": "serial", "port": "/dev/ttyUSB0"}, ctx={"backend": be}
    )
    collected = []
    with pytest.raises(LinkError) as ei:
        while True:
            collected.append(next(gen))
    assert len(collected) == 2  # 断开前好帧已产出
    assert isinstance(ei.value.__cause__, RuntimeError)
    assert "serial disconnect" in str(ei.value.__cause__)
    assert be.journal == ["stop_tx", ("set_tx_gain", 0)]
    assert handle.join_calls == 1


def test_dut_nrf24_serial_silent_port_ticks_keep_stop_checks_alive(monkeypatch):
    """A1 回归锁（电池场景正式化）：静默口（队列空、读线程存活）下 next()
    每 tick 至多等一个 get 窗即归还 StopIteration——外部停标志检查逐 tick 照常
    执行（N 次/约 2s < 3s 窗，旧 while-True 生成器此处即无限阻塞）；帧到达后
    复活消费；close() 收尾 stop→join 自然收尾。"""
    be = _RecordingBackend()
    # 远期帧（60s 后）保读线程存活=静默但开着的口
    handle = _FakeReaderHandle([(60.0, _line(9, 90, 9, 9, 1))])
    _patch_reader(monkeypatch, handle)
    gen = drive_nrf24_link(
        {"source": "serial", "port": "/dev/ttyUSB0"}, ctx={"backend": be}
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
    assert be.journal == []  # 无帧无错：不触发停发射
    assert not handle.stop_event.is_set()  # 流未收尾：口保持开
    # 复活语义：StopIteration 后 next() 再取到帧（迟到帧照常消费）
    handle.queue.put(_line(1, 100, 5, 3, 1))
    sample = next(gen)
    assert sample["per_raw"] == pytest.approx(5 / 100)
    assert sample["link"] == "nrf24"
    # 协作停收尾：close() → stop_event 置位 → join 恰一次（serial 迭代器自然收尾）
    gen.close()
    assert handle.stop_event.is_set()
    assert handle.join_calls == 1
    with pytest.raises(StopIteration):
        next(gen)  # close 后终态恒 StopIteration


def test_dut_nrf24_read_timeout_shape_rejected_before_open_link_error(monkeypatch):
    """A8：serial 源 read_timeout_s 形状错（非正有限数）调用时即 LinkError——
    打开串口前拒（链路未建立不停发射：stop journal 空），文案不含「疑似断开」；
    lines 源不消费此键零变。"""
    def _never_open(port, baud):
        raise AssertionError("形状错不得触达串口打开")

    fake = types.ModuleType("serial")
    fake.SerialException = type("SerialException", (Exception,), {})
    fake.Serial = _never_open
    monkeypatch.setitem(sys.modules, "serial", fake)
    for bad in (0, -0.5, float("nan"), float("inf"), "0.5", True):
        be = _RecordingBackend()
        with pytest.raises(LinkError) as ei:
            drive_nrf24_link(
                {"source": "serial", "port": "/dev/ttyUSB0", "read_timeout_s": bad},
                ctx={"backend": be},
            )
        msg = str(ei.value)
        assert "read_timeout_s" in msg and "疑似断开" not in msg
        assert be.journal == []  # 链路未建立：未停发射
    # lines 源不消费该键（沿既有口径）：坏值不拒、驱动照常出样本
    samples = list(_drive(
        [_line(1, 10, 1, 0, 0)], read_timeout_s=0
    ))
    assert len(samples) == 1


# ---------------------------------------------------------------------------
# 演进轮⑭ B98/R176：样本带原始增量与帧到达时刻
# ---------------------------------------------------------------------------
def test_dut_nrf24_r176_serial_source_sample_carries_deltas_and_frame_ts(monkeypatch):
    """R176 串口源（假队列喂 StampedLine 行）：样本带 sent_delta/lost_delta 原值，
    frame_ts＝该行的 arrival_ts（读线程入队时打的到达时刻，非取走时刻）；键集＝
    既有 5 键＋2 增量键＋frame_ts，别无他键；per_raw/retries/rpd 既有口径零变。"""
    first = StampedLine(_line(1, 100, 5, 3, 1), 1111.5)
    second = StampedLine(_line(2, 125, 8, 9, 0), 2222.25)
    handle = _FakeReaderHandle([(0.0, first), (0.0, second)])
    _patch_reader(monkeypatch, handle)
    samples = _drain(drive_nrf24_link({"source": "serial", "port": "/dev/ttyUSB0"}))
    assert len(samples) == 2
    assert [s["sent_delta"] for s in samples] == [100, 25]
    assert [s["lost_delta"] for s in samples] == [5, 3]
    assert [s["frame_ts"] for s in samples] == [first.arrival_ts, second.arrival_ts]
    assert set(samples[0]) == {
        "timestamp_ms", "link", "per_raw", "retries", "rpd",
        "sent_delta", "lost_delta", "frame_ts",
    }
    # 既有口径零变
    assert [s["per_raw"] for s in samples] == [pytest.approx(5 / 100), pytest.approx(3 / 25)]
    assert [s["retries"] for s in samples] == [3, 6]
    assert [s["rpd"] for s in samples] == [True, False]
    assert all("per_note" not in s for s in samples)


def test_dut_nrf24_r176_lines_source_sample_carries_deltas_without_frame_ts():
    """R176 lines 源（普通字符串行）：样本带两个增量键、不带 frame_ts 键。"""
    samples = list(_drive([_line(1, 100, 5, 3, 1), _line(2, 150, 9, 9, 0)]))
    assert len(samples) == 2
    assert [s["sent_delta"] for s in samples] == [100, 50]
    assert [s["lost_delta"] for s in samples] == [5, 4]
    assert all("frame_ts" not in s for s in samples)


def test_dut_nrf24_r176_delta_keys_carry_raw_values_across_window_kinds():
    """R176 原值如实：正常（25／3）、blocked（0／正）、no_delta（0／0）、
    counter_reset（负数原值——不截零不取绝对值）各情形的增量键取值；窗注记与
    per_raw 既有口径零变（对照用：counter_reset 窗 retries 按 0 计，但增量键
    不随同一处置清零）；回退后新基线恢复数值口径。"""
    lines = [
        _line(1, 100, 5, 2, 0),    # 流首基线窗（首帧增量即绝对读数）
        _line(2, 125, 8, 2, 1),    # 正常：sent +25／lost +3
        _line(3, 125, 14, 2, 0),   # blocked：sent 冻结、lost +6
        _line(4, 125, 14, 2, 1),   # no_delta：0／0
        _line(5, 10, 1, 0, 0),     # counter_reset：全回退（负数原值）
        _line(6, 40, 3, 1, 0),     # 回退后新基线：恢复数值口径
        _line(7, 20, 9, 1, 0),     # counter_reset：sent 回退而 lost 照涨（各自原值）
        _line(8, 50, 12, 2, 0),    # 回退后新基线：恢复数值口径
    ]
    samples = list(_drive(lines))
    assert [(s["sent_delta"], s["lost_delta"], s.get("per_note")) for s in samples] == [
        (100, 5, None),                # 首帧：基线取 0，增量即绝对读数
        (25, 3, None),                 # 正常
        (0, 6, "blocked"),             # blocked：0／正
        (0, 0, "no_delta"),            # no_delta：0／0
        (-115, -13, "counter_reset"),  # counter_reset：负数原值
        (30, 2, None),                 # 回退后恢复
        (-20, 6, "counter_reset"),     # counter_reset：sent 负、lost 正——各自原值
        (30, 3, None),                 # 回退后恢复
    ]
    assert all(
        isinstance(s["sent_delta"], int) and isinstance(s["lost_delta"], int)
        for s in samples
    )
    # 对照：既有口径零变
    assert samples[1]["per_raw"] == pytest.approx(3 / 25)
    assert samples[2]["per_raw"] == 1.0
    assert samples[3]["per_raw"] is None
    assert samples[4]["per_raw"] is None and samples[4]["retries"] == 0  # 回退窗重传按 0 计
    assert samples[5]["per_raw"] == pytest.approx(2 / 30)
    assert samples[6]["per_raw"] is None and samples[6]["retries"] == 0
    assert samples[7]["per_raw"] == pytest.approx(3 / 30)
