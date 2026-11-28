"""record_run_streams 对抗用例：B12 顶层（三路采集编排，验收 slug=align_streams）。

全 mock/lines/sim 注入 + 一例真 SimBackend 端到端（无真实硬件）：监测路假后端
read_samples 遵真实契约（list[块 dict]，耗尽恒 []——与 SimBackend/B210Backend
同构），另以真 open_sim_backend（start_tx 喂两块再采集）锚死后端契约防再漂移；
DUT 路以 sim 事件流或 esp32 lines 行流注入，run_dir 用 pytest tmp_path。

口径锚点：
- kpi.csv 表头精确（timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,
  per_note；R176 演进轮⑭ 2026-11-25 起尾部追加 sent_delta,lost_delta,err_delta,
  exposed 四列——前 8 列逐字不变、sim 行四列空串，逐字锚见 KPI_HEADER_LINE），
  行数 = sim 事件数 × samples_per_event（DUT/监测 1:1 交错不影响
  DUT 总产出——单路耗尽后继续 drain 另一路）；
- monitor.csv bin 行六列（timestamp_ms,freq_mhz,power_db,confidence,
  subscan_segment,subscan_center_mhz——B93 补审 F2 尾部追加，非子扫轮两列空串），
  统计行
  另存 monitor_stats.jsonl（逐行可 json.loads）；
- 对齐：kpi/monitor 样本钟由注入 ts 控制——sim 仿真钟 0/100/…ms，监测块 ts
  60/160/…ms，事件 ts_ms 50/150/…ms → kpi 时延恒 50ms、监测时延恒 10ms，
  ≥5 对 → P50 有限且精确可断言；
- 安全铁律：LinkError（esp32 lines 坏帧超阈）/ BackendError（监测路断流）→
  backend.stop_tx 先于异常透传被调用（drive 内停 + 编排层幂等不重复实停）；
- 协作停惰性：停检在每路拉取之间——两块后置 flag 则 read_samples 恰调 2 次。
"""
import json
import math
import os
import queue
import threading
import time

import pytest

from src.drive_esp32_link.drive_esp32_link import LinkError
from src.manage_backend_registry.register_backend import BackendError
from src.normalize_kpi.normalize_kpi import normalize_kpi
from src.open_sim_backend.open_sim_backend import open_sim_backend
from src.record_run_streams.record_run_streams import (
    KPI_HEADER,
    _recording_ctx,
    append_kpi_rows,
    record_run_streams,
)
from src.shared import record_emission_span as span_module
from src.shared.record_emission_span import record_emission_span
from src.shared.start_serial_line_reader import StampedLine

#: kpi.csv 表头逐字锚。R176（演进轮⑭ 2026-11-25）：如实增尾部四列（前 8 列
#: 逐字不变）——用例 ⑫ 钉的是写出的表头全文，加列后如实改写。
KPI_HEADER_LINE = (
    "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note,"
    "sent_delta,lost_delta,err_delta,exposed"
)
#: R176 追加前的表头 8 列（逐字）。
_KPI_HEADER_BEFORE_R176 = (
    "timestamp_ms",
    "link",
    "source",
    "per",
    "judge_per",
    "rssi_dbm",
    "retries",
    "per_note",
)
#: R176 追加的尾部四列。
_KPI_HEADER_R176_TAIL = ("sent_delta", "lost_delta", "err_delta", "exposed")
MONITOR_HEADER_LINE = (
    "timestamp_ms,freq_mhz,power_db,confidence,subscan_segment,subscan_center_mhz"
)
RESULT_KEYS = {
    "kpi_rows",
    "monitor_blocks",
    "stats_rows",
    "alignment",
    "recording",
    "streams_note",
}
ALIGNMENT_KEYS = {
    "pairs",
    "kpi_delay_p50_ms",
    "kpi_delay_p95_ms",
    "monitor_delay_p50_ms",
    "monitor_delay_p95_ms",
    "kpi_delay_note",
    "monitor_delay_note",
    "n_events",
    "n_paired_kpi",
    "n_paired_monitor",
    "unpaired_events",
}
MONITOR_PARAMS = {"target_band": (2400.0, 2440.0), "nfft": 64, "max_bins": 4}


class FakeMonitorBackend:
    """监测路假后端：一次性块列表 + read_samples 调用计数 + 停发射日志。

    read_samples 遵真实后端契约（SimBackend/B210Backend 同构）：返回 list[块 dict]
    （无数据恒 []）——与 sim/B210 的轮询式块弹出口径一致，防 mock 契约漂移。
    """

    def __init__(self, blocks=None, on_read=None):
        self._blocks = list(blocks or [])
        self._on_read = on_read
        self.log = []
        self.read_calls = 0

    def read_samples(self, max_blocks: int = 1):
        self.read_calls += 1
        self.log.append("read")
        if self._on_read is not None:
            self._on_read(self)
        if self._blocks:
            return [self._blocks.pop(0)]
        return []

    def stop_tx(self):
        self.log.append("stop_tx")
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        self.log.append(f"set_tx_gain:{gain}")
        return {"status": "stopped"}


class FailingBackend:
    """第 2 次 read_samples 起 BackendError（监测路断流注入，真实 list 契约）。"""

    def __init__(self, blocks):
        self._blocks = list(blocks)
        self.log = []
        self.read_calls = 0

    def read_samples(self, max_blocks: int = 1):
        self.read_calls += 1
        if self.read_calls == 1 and self._blocks:
            return [self._blocks.pop(0)]
        raise BackendError("rx stream lost")

    def stop_tx(self):
        self.log.append("stop_tx")
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        self.log.append("set_tx_gain")
        return {"status": "stopped"}


class StopAfterFrames:
    """esp32 lines 行流：出 n 帧后置协作停 flag 并耗尽（StopIteration）。"""

    def __init__(self, n_frames, stop):
        self._n_frames = n_frames
        self._i = 0
        self._stop = stop

    def __iter__(self):
        return self

    def __next__(self):
        if self._i >= self._n_frames:
            self._stop["flag"] = True  # DUT 拉取内协作停：此后不得再读监测块
            raise StopIteration
        self._i += 1
        return f"ESP,{self._i},{self._i * 10},{self._i - 1},0,-55"


def iq_block(ts, n=8, seed=0):
    """监测原始 IQ 块：n 个复样本 + 块时间戳 ts（ms）。"""
    return {
        "samples": [complex(seed + 0.1 * i, -0.05 * i) for i in range(n)],
        "ts": float(ts),
    }


def sim_events(n, jsr=6.0):
    """sim 注入事件流（jsr_db 直给口径）。"""
    return [{"type": "power_step", "jsr_db": jsr, "ts": i} for i in range(n)]


def jam_events(n, first=50, step=100):
    """对齐共享事件（ts_ms 口径，compute_alignment_error 消费形状）。"""
    return [{"ts_ms": first + step * i, "type": "power_step"} for i in range(n)]


def endless_esp_frames():
    i = 0
    while True:
        i += 1
        yield f"ESP,{i},{i * 10},{i - 1},0,-55"


def make_ctx(
    run_dir,
    backend,
    dut=None,
    monitor_params=None,
    sim_events_src=None,
    jam=None,
    record=False,
    stop=None,
    reference=None,
    events_sink=None,
    facts=None,
    tx_window_blocks=None,
):
    ctx = {
        "run_dir": str(run_dir),
        "backend": backend,
        "scenario": {"style": "noise", "freq_mhz": 2420.0, "signal_power_db": -20.0},
        "dut": dut if dut is not None else {"source": "sim"},
        "monitor": monitor_params if monitor_params is not None else dict(MONITOR_PARAMS),
        "record": record,
    }
    if sim_events_src is not None:
        ctx["sim_events"] = sim_events_src
    if jam is not None:
        ctx["jam_events"] = jam
    if stop is not None:
        ctx["stop"] = stop
    if reference is not None:
        ctx["reference"] = reference
    if events_sink is not None:
        ctx["events_sink"] = events_sink
    if facts is not None:
        ctx["facts"] = facts
    if tx_window_blocks is not None:
        ctx["tx_window_blocks"] = tx_window_blocks
    return ctx


def read_lines(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().splitlines()


# ---------------------------------------------------------------------------
# ① sim 事件流：kpi.csv 行数 = 事件 × samples_per_event；对齐 P50 有限精确
# （走查环 F2 新真值：sim 源 kpi 行主机单调钟盖戳——与事件/监测块同域可配对）
# ---------------------------------------------------------------------------
def test_align_streams_sim_events_kpi_rows_and_alignment_p50_finite(tmp_path):
    host_base = time.monotonic() * 1000.0
    # 事件时刻整体置于采集起点之前（base-550..base-50，步 100ms）——kpi 行盖戳
    # 于拉取时刻（base 后数毫秒内），每个事件都能配上其后首个 kpi 样本；监测块
    # ts=事件 ts+10（精确 10ms 时延构造）。
    event_ts = [host_base - 550.0 + 100.0 * i for i in range(6)]
    backend = FakeMonitorBackend([iq_block(ts + 10.0, seed=i) for i, ts in enumerate(event_ts)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(6),
        # 对齐事件与监测块均落主机单调毫秒域（kpi 行盖戳后三路同域——旧仿真钟
        # 0/100/… 与事件钟不交的口径随走查环 F2 修复作废）
        jam=[
            {"type": "power_step", "ts_ms": ts} for ts in event_ts
        ],
        dut={"source": "sim", "samples_per_event": 3},
    )
    result = record_run_streams(ctx)

    # kpi.csv：1 表头 + 6 事件 × 3 样本 = 19 行；link/source 均为 sim
    kpi_lines = read_lines(os.path.join(str(tmp_path), "kpi.csv"))
    assert len(kpi_lines) == 1 + 6 * 3
    assert result["kpi_rows"] == 6 * 3
    body = kpi_lines[1].split(",")
    assert body[1] == "sim" and body[2] == "sim"
    float(body[3])  # per 数值在位

    assert result["monitor_blocks"] == 6
    assert result["stats_rows"] == 6

    # 走查环 F2 新真值：kpi 行 ts 为主机单调毫秒盖戳（>host_base、非仿真钟
    # 0/100/… 域），行序非降
    kpi_ts = [float(line.split(",")[0]) for line in kpi_lines[1:]]
    assert all(ts >= host_base for ts in kpi_ts)
    assert kpi_ts == sorted(kpi_ts)

    # 对齐：事件/监测块/kpi 三路同域（主机单调毫秒）——6 事件两路皆可配对，
    # 监测时延恒 10ms（块 ts=事件 ts+10 精确构造）；kpi 时延=拉取时刻−事件
    # 时刻 ≥0 有限（拉取序非精确构造，不再断言 50ms 恒值）
    alignment = result["alignment"]
    assert alignment["n_events"] == 6
    assert alignment["n_paired_kpi"] == 6
    assert alignment["n_paired_monitor"] == 6
    assert alignment["unpaired_events"] == []
    assert alignment["kpi_delay_p50_ms"] is not None
    assert alignment["kpi_delay_p50_ms"] >= 0
    assert math.isfinite(alignment["kpi_delay_p50_ms"])
    assert alignment["kpi_delay_p95_ms"] >= alignment["kpi_delay_p50_ms"]
    assert alignment["monitor_delay_p50_ms"] == pytest.approx(10.0)
    assert alignment["monitor_delay_p95_ms"] == pytest.approx(10.0)
    assert alignment["kpi_delay_note"] is None
    assert alignment["monitor_delay_note"] is None


# ---------------------------------------------------------------------------
# ② 监测 mock 流（read_samples 出 2 块）：monitor_blocks=2 + 统计行 + bin 四列
# ---------------------------------------------------------------------------
def test_align_streams_monitor_mock_two_blocks_stats_and_bin_columns(tmp_path):
    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
    )
    result = record_run_streams(ctx)

    assert set(result) == RESULT_KEYS
    assert result["monitor_blocks"] == 2
    assert result["kpi_rows"] == 4

    # monitor.csv：表头 + 2 块 × max_bins=4 行，每行恰 4 列，confidence 缺省 ok
    import csv as _csv

    with open(os.path.join(str(tmp_path), "monitor.csv"), newline="", encoding="utf-8") as fh:
        rows = list(_csv.reader(fh))
    assert rows[0] == MONITOR_HEADER_LINE.split(",")
    assert len(rows) == 1 + 2 * 4
    for row in rows[1:]:
        assert len(row) == 6  # B93 补审 F2：尾部两列（非子扫轮空串）
        assert row[3] == "ok"
        assert row[4] == "" and row[5] == ""
        float(row[1]) and float(row[2])  # 频点/功率数值在位

    # 统计行另存 monitor_stats.jsonl（不混 bin 行）：2 行可逐行解析
    stats_lines = read_lines(os.path.join(str(tmp_path), "monitor_stats.jsonl"))
    assert len(stats_lines) == 2
    parsed = [json.loads(line) for line in stats_lines]
    assert [row["timestamp_ms"] for row in parsed] == [60.0, 160.0]
    assert all(row["mode"] == "power_only" for row in parsed)  # 无参考 → 底噪口径


# ---------------------------------------------------------------------------
# ③ record=True：recordings/ 下 SigMF 对（num_samples>0）且监测照出（tee 双消费）
# ---------------------------------------------------------------------------
def test_align_streams_record_true_tees_raw_iq_to_sigmf_pair(tmp_path):
    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    facts = {
        "style": "noise",
        "backend": "simu",
        "freq_hz": 2.42e9,
        "sample_rate": 1e6,
        "run_id": "rec-test",
    }
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
        record=True,
        facts=facts,
    )
    result = record_run_streams(ctx)

    # tee 双消费：原始 IQ 进录制（2 块 × 8 样本）且谱/统计照常产出
    recording = result["recording"]
    assert recording is not None
    assert recording["num_samples"] == 2 * 8
    assert recording["bytes_written"] == recording["num_samples"] * 8
    assert result["monitor_blocks"] == 2
    assert result["stats_rows"] == 2

    recordings_dir = os.path.join(str(tmp_path), "recordings")
    names = sorted(os.listdir(recordings_dir))
    assert names == ["rec-test.sigmf-data", "rec-test.sigmf-meta"]
    assert os.path.getsize(recording["data_path"]) == recording["num_samples"] * 8
    with open(recording["meta_path"], encoding="utf-8") as fh:
        meta = json.load(fh)
    assert meta["global"]["core:num_samples"] == recording["num_samples"]
    assert meta["global"]["core:datatype"] == "cf32_le"

    # 监测路未被录制分叉抢占（同流分叉双消费）
    assert len(read_lines(os.path.join(str(tmp_path), "monitor.csv"))) == 1 + 2 * 4


# ---------------------------------------------------------------------------
# ④ record=False：无录制
# ---------------------------------------------------------------------------
def test_align_streams_record_false_writes_no_recording(tmp_path):
    backend = FakeMonitorBackend([iq_block(60)])
    ctx = make_ctx(
        tmp_path, backend, sim_events_src=sim_events(1), dut={"source": "sim"}
    )
    result = record_run_streams(ctx)

    assert result["recording"] is None
    assert not os.path.exists(os.path.join(str(tmp_path), "recordings"))
    assert result["monitor_blocks"] == 1


# ---------------------------------------------------------------------------
# ⑤ stop 协作：三路收尾，返回含 note；记帐事件落 events.jsonl 并镜像 sink
# ---------------------------------------------------------------------------
def test_align_streams_cooperative_stop_drains_and_notes(tmp_path):
    stop = {"flag": False}

    def on_read(backend):
        if backend.read_calls == 2:
            stop["flag"] = True  # 第 2 块读出后协作停：不得再读第 3 块

    backend = FakeMonitorBackend(
        [iq_block(60), iq_block(160, seed=1), iq_block(260, seed=2)], on_read=on_read
    )
    sink = []
    ctx = make_ctx(
        tmp_path,
        backend,
        dut={"source": "esp32", "serial_config": {"source": "lines", "lines": endless_esp_frames()}},
        stop=stop,
        events_sink=sink,
    )
    result = record_run_streams(ctx)

    assert "cooperative_stop" in result["streams_note"]
    assert backend.read_calls == 2
    assert result["kpi_rows"] == 2  # DUT 路 1:1 交错各拉 2 次
    assert result["monitor_blocks"] == 2

    # 记帐事件：events.jsonl 一行 streams_stopped，并镜像 events_sink
    events_lines = read_lines(os.path.join(str(tmp_path), "events.jsonl"))
    assert len(events_lines) == 1
    entry = json.loads(events_lines[0])
    assert entry["type"] == "streams_stopped"
    assert entry["reason"] == "cooperative_stop"
    assert len(sink) == 1 and sink[0]["type"] == "streams_stopped"


# ---------------------------------------------------------------------------
# ⑥ DUT sim 耗尽：'dut_source_exhausted' 注继续，监测路完整收完
# ---------------------------------------------------------------------------
def test_align_streams_dut_sim_exhausted_notes_and_continues(tmp_path):
    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
    )
    result = record_run_streams(ctx)

    assert "dut_source_exhausted" in result["streams_note"]
    assert result["kpi_rows"] == 2 * 2
    assert result["monitor_blocks"] == 2  # 耗尽后监测路继续收完
    assert result["stats_rows"] == 2


# ---------------------------------------------------------------------------
# ⑥b A1/R158：serial 源静默口不卡死编排——监测路照常收块、协作停逐 tick 生效
# ---------------------------------------------------------------------------
class _SilentReaderHandle:
    """静默口假句柄：读线程长驻不出帧（队列入队即「迟到帧」复活注入点）。"""

    def __init__(self):
        self.queue = queue.Queue()
        self.stop_event = threading.Event()
        self.join_calls = 0
        self._thread = threading.Thread(target=self._hold, daemon=True)
        self._thread.start()

    def _hold(self):
        self.stop_event.wait(60.0)  # 长驻：静默但开着的口

    def __getitem__(self, key):  # 真句柄为 dict：订阅访问契约由本垫片承载
        return getattr(self, key)

    def dropped(self):
        return 0

    def error(self):
        return None

    def alive(self):
        return self._thread.is_alive()

    def join(self, timeout=None):
        self.join_calls += 1
        self.stop_event.set()
        self._thread.join(timeout)


def test_align_streams_serial_silent_port_keeps_monitor_and_cooperative_stop(
    monkeypatch, tmp_path
):
    """A1 回归锁（编排层）：serial 源静默口下 _advance 逐 tick 推进——监测路
    照常收块、协作停标志逐 tick 检查生效（旧 while-True 消费生成器在首个
    next(dut_gen) 内无限阻塞：停检/监测路均饿死）；静默 tick 不记
    dut_source_exhausted（本 tick 无帧≠真耗尽）；入队迟到帧被复活消费；
    收尾 close→stop→join。"""
    handle = _SilentReaderHandle()
    monkeypatch.setattr(
        "src.drive_esp32_link.drive_esp32_link.start_serial_line_reader",
        lambda serial_config, max_queue=1000: handle,
    )
    stop = {"flag": False}

    def on_read(backend):
        if backend.read_calls == 2:  # 第 2 块读出后置协作停：下一 tick 顶检查收束
            stop["flag"] = True

    backend = FakeMonitorBackend(
        [iq_block(60), iq_block(160, seed=1)], on_read=on_read
    )
    # 迟到帧在开跑前入队：首 tick 即消费（复活消费路径的 kpi 落盘见证）
    handle.queue.put("ESP,1,100,1,0,-55")
    ctx = make_ctx(
        tmp_path,
        backend,
        dut={
            "source": "esp32",
            "serial_config": {"source": "serial", "port": "/dev/ttyUSB0"},
        },
        stop=stop,
    )
    start = time.monotonic()
    result = record_run_streams(ctx)
    elapsed = time.monotonic() - start

    assert result["streams_note"] == ["cooperative_stop"]  # 静默≠耗尽（A1 判据）
    assert result["kpi_rows"] == 1  # 迟到帧被消费（kpi.csv 落盘）
    assert result["monitor_blocks"] == 2  # 静默期监测路照常收完两块
    assert backend.read_calls == 2  # 协作停生效：不多读
    assert elapsed < 5.0  # tick 推进而非单点阻塞（含 1 静默 tick ≈0.5s）
    assert handle.stop_event.is_set()  # 收尾：close→stop→join 恰一次
    assert handle.join_calls == 1
    kpi_lines = read_lines(os.path.join(str(tmp_path), "kpi.csv"))
    assert len(kpi_lines) == 2  # 表头+1 行
    assert kpi_lines[1].split(",")[2] == "esp32"


# ---------------------------------------------------------------------------
# ⑦ DUT LinkError（lines 注入坏帧超阈）：先停发射（stop_tx 先于异常）再透传
# ---------------------------------------------------------------------------
def test_align_streams_dut_link_error_stops_tx_before_raise(tmp_path):
    backend = FakeMonitorBackend([iq_block(60)])
    ctx = make_ctx(
        tmp_path,
        backend,
        dut={
            "source": "esp32",
            "serial_config": {"source": "lines", "lines": ["GARBAGE"] * 5},
        },
    )
    with pytest.raises(LinkError):
        record_run_streams(ctx)

    # drive_esp32_link 抛 LinkError 前已实停（异常能传出即停发射已完成）；
    # 编排层同 token 幂等补停 → stop_tx 恰一次；监测路尚未开读
    assert backend.log.count("stop_tx") == 1
    assert "read" not in backend.log
    assert backend.read_calls == 0


# ---------------------------------------------------------------------------
# ⑧ 监测路 BackendError：先停发射再透传（编排层停——sim 路无 drive 内停）
# ---------------------------------------------------------------------------
def test_align_streams_monitor_backend_error_stops_tx_and_reraises(tmp_path):
    backend = FailingBackend([iq_block(60)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(4),
        dut={"source": "sim", "samples_per_event": 2},
    )
    with pytest.raises(BackendError):
        record_run_streams(ctx)

    assert backend.log.count("stop_tx") == 1  # 编排层异常路径实停
    # 首块已被处理落盘（异常前已得数据不回滚）
    assert len(read_lines(os.path.join(str(tmp_path), "monitor.csv"))) == 1 + 4


# ---------------------------------------------------------------------------
# ⑨ max_kpi_rows 截断：恰 10000 行，不抛
# ---------------------------------------------------------------------------
def test_align_streams_max_kpi_rows_caps_exactly_without_raise(tmp_path):
    backend = FakeMonitorBackend([iq_block(60)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(4000),  # 4000 × 3 = 12000 > 10000
        dut={"source": "sim", "samples_per_event": 3},
    )
    result = record_run_streams(ctx, max_kpi_rows=10000)

    assert result["kpi_rows"] == 10000
    assert "kpi_rows_capped" in result["streams_note"]
    kpi_lines = read_lines(os.path.join(str(tmp_path), "kpi.csv"))
    assert len(kpi_lines) == 1 + 10000


# ---------------------------------------------------------------------------
# ⑩ ctx 形状错拒：ValueError（启动前直抛，不停发射）
# ---------------------------------------------------------------------------
def test_align_streams_ctx_shape_errors_rejected_without_stop(tmp_path):
    backend = FakeMonitorBackend([])
    good = make_ctx(
        tmp_path, backend, sim_events_src=sim_events(1), dut={"source": "sim"}
    )

    with pytest.raises(ValueError):
        record_run_streams("not-a-dict")

    missing_run_dir = dict(good)
    del missing_run_dir["run_dir"]
    with pytest.raises(ValueError, match="run_dir"):
        record_run_streams(missing_run_dir)

    missing_dut = dict(good)
    del missing_dut["dut"]
    with pytest.raises(ValueError, match="dut"):
        record_run_streams(missing_dut)

    bad_source = dict(good)
    bad_source["dut"] = {"source": "zigbee"}
    with pytest.raises(ValueError, match="source"):
        record_run_streams(bad_source)

    no_events = dict(good)
    del no_events["sim_events"]
    with pytest.raises(ValueError, match="sim_events"):
        record_run_streams(no_events)

    no_serial = dict(good)
    no_serial["dut"] = {"source": "esp32"}
    with pytest.raises(ValueError, match="serial_config"):
        record_run_streams(no_serial)

    bad_monitor = dict(good)
    bad_monitor["monitor"] = {}  # 缺 target_band → capture 计划校验 ValueError
    with pytest.raises(ValueError, match="target_band"):
        record_run_streams(bad_monitor)

    with pytest.raises(ValueError, match="max_kpi_rows"):
        record_run_streams(dict(good), max_kpi_rows=0)

    # 形状错在启动前拒绝：不经停发射路径
    assert backend.log == []


# ---------------------------------------------------------------------------
# ⑪ alignment 键集与 None 口径（事件不足 → p50 None + insufficient_pairs）
# ---------------------------------------------------------------------------
def test_align_streams_alignment_keys_and_none_insufficient_calendar(tmp_path):
    backend = FakeMonitorBackend([iq_block(60)])
    ctx = make_ctx(
        tmp_path, backend, sim_events_src=sim_events(1), dut={"source": "sim"}
    )
    result = record_run_streams(ctx)

    alignment = result["alignment"]
    assert set(alignment) == ALIGNMENT_KEYS
    # 无 jam_events/events_sink/events.jsonl → 对齐事件空：分位全 None + 标记
    assert alignment["n_events"] == 0
    assert alignment["pairs"] == []
    assert alignment["unpaired_events"] == []
    for key in (
        "kpi_delay_p50_ms",
        "kpi_delay_p95_ms",
        "monitor_delay_p50_ms",
        "monitor_delay_p95_ms",
    ):
        assert alignment[key] is None
    assert alignment["kpi_delay_note"] == "insufficient_pairs"
    assert alignment["monitor_delay_note"] == "insufficient_pairs"


# ---------------------------------------------------------------------------
# ⑫ kpi.csv 表头精确
# ---------------------------------------------------------------------------
def test_align_streams_kpi_csv_header_exact(tmp_path):
    backend = FakeMonitorBackend([iq_block(60)])
    ctx = make_ctx(
        tmp_path, backend, sim_events_src=sim_events(1), dut={"source": "sim"}
    )
    record_run_streams(ctx)

    first_line = read_lines(os.path.join(str(tmp_path), "kpi.csv"))[0]
    assert first_line == KPI_HEADER_LINE


# ---------------------------------------------------------------------------
# ⑬ stats jsonl 逐行可解析；reference 在位 → full 模式
# ---------------------------------------------------------------------------
def test_align_streams_monitor_stats_jsonl_parseable_modes(tmp_path):
    power_only_dir = tmp_path / "po"
    power_only_dir.mkdir()
    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    ctx = make_ctx(
        power_only_dir,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
    )
    record_run_streams(ctx)
    rows = [json.loads(line) for line in read_lines(str(power_only_dir / "monitor_stats.jsonl"))]
    assert len(rows) == 2
    assert all(set(row) >= {"timestamp_ms", "mode", "leak_corrected", "invalid_bins"} for row in rows)
    assert all(row["mode"] == "power_only" for row in rows)
    assert all(row["noise_floor_db"] is not None for row in rows)

    full_dir = tmp_path / "full"
    full_dir.mkdir()
    reference = {
        "signal_band": (2400.0, 2410.0),
        "interference_band": (2430.0, 2440.0),
        "flatness_band": (2405.0, 2415.0),
    }
    full_params = {"target_band": (2400.0, 2440.0), "nfft": 64}
    backend2 = FakeMonitorBackend([iq_block(60)])
    ctx2 = make_ctx(
        full_dir,
        backend2,
        sim_events_src=sim_events(1),
        dut={"source": "sim"},
        monitor_params=full_params,
        reference=reference,
    )
    record_run_streams(ctx2)
    rows2 = [json.loads(line) for line in read_lines(str(full_dir / "monitor_stats.jsonl"))]
    assert len(rows2) == 1
    assert rows2[0]["mode"] == "full"
    assert "snr_db" in rows2[0]


# ---------------------------------------------------------------------------
# ⑭ 两块后 stop → 不读第三块（停检在拉取之间的惰性）
# ---------------------------------------------------------------------------
def test_align_streams_stop_after_two_blocks_is_lazy_no_third_read(tmp_path):
    stop = {"flag": False}
    backend = FakeMonitorBackend(
        [iq_block(60), iq_block(160, seed=1), iq_block(260, seed=2)]
    )
    ctx = make_ctx(
        tmp_path,
        backend,
        dut={
            "source": "esp32",
            "serial_config": {
                "source": "lines",
                "lines": StopAfterFrames(2, stop),  # 第 3 次 DUT 拉取置 flag
            },
        },
        stop=stop,
    )
    result = record_run_streams(ctx)

    assert backend.read_calls == 2  # 第 3 块存在但未被读取（惰性）
    assert result["monitor_blocks"] == 2
    assert result["kpi_rows"] == 2
    assert "cooperative_stop" in result["streams_note"]
    assert "dut_source_exhausted" in result["streams_note"]


# ---------------------------------------------------------------------------
# ⑮ 真 SimBackend 端到端（防后端契约再漂移）：start_tx 喂两块 → 拆包归一采集
# （走查环 F2 新真值：真实流尽后静默态产底噪块——2 实块 + 底噪预算块全收）
# ---------------------------------------------------------------------------
def test_align_streams_real_sim_backend_end_to_end_two_blocks(tmp_path):
    # 真 sim 后端 read_samples 契约：返回 [(samples, meta), ...]——编排层须逐块
    # 拆包并把 (samples, meta) 元组归一为块 dict，不得整单透传。
    from src.open_sim_backend.open_sim_backend import _IDLE_NOISE_BUDGET

    backend = open_sim_backend({"freq_hz": 2.44e9, "sample_rate": 1e6})
    tone = [
        complex(math.cos(2 * math.pi * i / 16), math.sin(2 * math.pi * i / 16))
        for i in range(64)
    ]
    backend.start_tx([tone, list(tone)])  # 喂两块再采集

    events = sim_events(2)
    # 对齐事件用主机单调毫秒域盖戳（三路同域——kpi 行盖戳/监测块盖戳后可配对）。
    host_jam = [
        {"type": "power_step", "ts_ms": time.monotonic() * 1000.0} for _ in range(2)
    ]
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=events,
        jam=host_jam,
        dut={"source": "sim", "samples_per_event": 1},
    )
    result = record_run_streams(ctx)

    # 两实块 + 静默态底噪预算块全收（走查环 F2：发射窗外的采集窗也有数据）
    n_total = 2 + _IDLE_NOISE_BUDGET
    assert result["monitor_blocks"] == n_total
    assert result["stats_rows"] == n_total
    assert result["kpi_rows"] == 2
    assert len(read_lines(os.path.join(str(tmp_path), "monitor.csv"))) == 1 + n_total * 4
    # 预算尽后空读超阈自然收尾不抛，注在位
    assert "monitor_source_exhausted" in result["streams_note"]
    # 归一块 ts 为主机单调毫秒盖戳（rx_ts 块号非毫秒域，不再充当时间戳）：
    # 统计行时间戳非负且逐块严格递增（首两行即真实环回块）。
    stats_rows = [
        json.loads(line)
        for line in read_lines(os.path.join(str(tmp_path), "monitor_stats.jsonl"))
    ]
    ts_values = [row["timestamp_ms"] for row in stats_rows]
    assert len(ts_values) == n_total
    assert ts_values[0] >= 0 and all(later > earlier for earlier, later in zip(ts_values, ts_values[1:]))
    # 对齐腿：三路同主机单调域——事件与监测块/kpi 行皆可配对（延迟非负有限），
    # 不再因单位错位流尽 unpaired（旧"kpi 腿 sim 仿真钟配不上"口径随走查环 F2 作废）。
    alignment = result["alignment"]
    assert alignment["n_events"] == 2
    assert alignment["n_paired_monitor"] == 2
    assert alignment["n_paired_kpi"] == 2
    assert alignment["unpaired_events"] == []
    for leg in ("kpi_delay_ms", "monitor_delay_ms"):
        for pair in alignment["pairs"]:
            assert pair[leg] is not None
            assert pair[leg] >= 0
            assert math.isfinite(pair[leg])


# ---------------------------------------------------------------------------
# ⑯ R88 发射窗前置块：前置块先行且顺序保持——monitor.csv 首批行 ts=前置块 ts
# 原值（断言不重盖：前置 ts 取小值哨兵，重盖为主机单调毫秒必 ≥ host_base）
# ---------------------------------------------------------------------------
def test_align_streams_prewindow_blocks_first_order_kept_ts_not_restamped(tmp_path):
    host_base = time.monotonic() * 1000.0
    pre_ts = [123.5, 234.5, 345.5]  # 哨兵小值：任何主机单调盖戳都 ≥ host_base
    backend = FakeMonitorBackend([iq_block(1000.0), iq_block(1100.0, seed=9)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(5),
        dut={"source": "sim", "samples_per_event": 1},
        tx_window_blocks=[iq_block(ts, seed=20 + i) for i, ts in enumerate(pre_ts)],
    )
    result = record_run_streams(ctx)

    # 3 前置块 + 2 后端块全收，顺序保持：统计行时间戳 = 前置 ts 原值在前、
    # 后端块 ts 在后（ts→timestamp_ms 由 capture 透传，逐值精确可断言）
    assert result["monitor_blocks"] == 5
    assert result["stats_rows"] == 5
    stats_rows = [
        json.loads(line)
        for line in read_lines(os.path.join(str(tmp_path), "monitor_stats.jsonl"))
    ]
    assert [row["timestamp_ms"] for row in stats_rows] == pre_ts + [1000.0, 1100.0]
    # 不重盖铁证：前置块 ts 原值（哨兵小值）远小于采集期主机单调毫秒
    assert all(ts < host_base for ts in pre_ts)

    # monitor.csv 首批行（第一前置块 × max_bins=4）ts=前置块 ts 原值
    import csv as _csv

    with open(os.path.join(str(tmp_path), "monitor.csv"), newline="", encoding="utf-8") as fh:
        rows = list(_csv.reader(fh))
    assert len(rows) == 1 + 5 * 4
    assert rows[0] == MONITOR_HEADER_LINE.split(",")
    for row in rows[1:5]:
        assert float(row[0]) == 123.5
        assert row[3] == "ok"
    # 末批行 = 后端块
    for row in rows[-4:]:
        assert float(row[0]) == 1100.0


# ---------------------------------------------------------------------------
# ⑰ R88 计数贯通：前置块计入 max_monitor_blocks 总预算——小上限+多前置块，
# 采集在后端读之前停（read_calls==0）且总块数恰为上限不超
# ---------------------------------------------------------------------------
def test_align_streams_prewindow_blocks_count_into_max_monitor_blocks_cap(tmp_path):
    pre_ts = [111.5, 222.5, 333.5, 444.5, 555.5]  # 5 前置块 > 上限 3
    backend = FakeMonitorBackend([iq_block(999.0), iq_block(998.0, seed=7)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(3),
        dut={"source": "sim", "samples_per_event": 1},
        tx_window_blocks=[iq_block(ts, seed=30 + i) for i, ts in enumerate(pre_ts)],
    )
    result = record_run_streams(ctx, max_monitor_blocks=3)

    # 防失控上限不放大：恰收 3 块（前置前 3），注在位
    assert result["monitor_blocks"] == 3
    assert result["stats_rows"] == 3
    assert "monitor_blocks_capped" in result["streams_note"]
    # 采集在后端读之前停：后端块存在但一次都未读（前置块耗尽预算）
    assert backend.read_calls == 0
    stats_rows = [
        json.loads(line)
        for line in read_lines(os.path.join(str(tmp_path), "monitor_stats.jsonl"))
    ]
    assert [row["timestamp_ms"] for row in stats_rows] == pre_ts[:3]


# ---------------------------------------------------------------------------
# ⑱ R88 缺省口径：无 'tx_window_blocks' 键 / 非 list → 空前置，行为与今日
# 完全一致（对照 ② 用例口径：2 后端块、kpi 4 行、统计 ts=后端 ts）
# ---------------------------------------------------------------------------
def test_align_streams_no_tx_window_blocks_key_behavior_unchanged(tmp_path):
    no_key_dir = tmp_path / "nokey"
    no_key_dir.mkdir()
    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    ctx = make_ctx(
        no_key_dir,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
    )  # make_ctx 缺省不设 tx_window_blocks 键
    assert "tx_window_blocks" not in ctx
    result = record_run_streams(ctx)
    assert result["monitor_blocks"] == 2
    assert result["kpi_rows"] == 4
    assert len(read_lines(os.path.join(str(no_key_dir), "monitor.csv"))) == 1 + 2 * 4
    stats_rows = [
        json.loads(line)
        for line in read_lines(os.path.join(str(no_key_dir), "monitor_stats.jsonl"))
    ]
    assert [row["timestamp_ms"] for row in stats_rows] == [60.0, 160.0]
    assert backend.read_calls > 0  # 数据仍来自后端读路径

    # 非 list 值（str）同样按空前置忽略，不抛
    bad_type_dir = tmp_path / "badtype"
    bad_type_dir.mkdir()
    backend2 = FakeMonitorBackend([iq_block(60)])
    ctx2 = make_ctx(
        bad_type_dir,
        backend2,
        sim_events_src=sim_events(1),
        dut={"source": "sim"},
        tx_window_blocks="not-a-list",
    )
    result2 = record_run_streams(ctx2)
    assert result2["monitor_blocks"] == 1
    stats_rows2 = [
        json.loads(line)
        for line in read_lines(os.path.join(str(bad_type_dir), "monitor_stats.jsonl"))
    ]
    assert [row["timestamp_ms"] for row in stats_rows2] == [60.0]


# ---------------------------------------------------------------------------
# ⑲ R88 record=True tee：前置块与后端块同走录制 tee 路径——SigMF 录音含
# 发射窗 IQ（前置块样本在前），监测照出（同流分叉双消费）
# ---------------------------------------------------------------------------
def test_align_streams_prewindow_blocks_tee_into_sigmf_recording(tmp_path):
    facts = {
        "style": "noise",
        "backend": "simu",
        "freq_hz": 2.42e9,
        "sample_rate": 1e6,
        "run_id": "prewindow-rec",
    }
    backend = FakeMonitorBackend([iq_block(2000.0, seed=9)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(3),
        dut={"source": "sim", "samples_per_event": 1},
        record=True,
        facts=facts,
        tx_window_blocks=[iq_block(101.5, seed=40), iq_block(102.5, seed=41)],
    )
    result = record_run_streams(ctx)

    # 2 前置块 + 1 后端块全部进录制 tee（3 块 × 8 样本），监测照常产出
    recording = result["recording"]
    assert recording is not None
    assert recording["num_samples"] == 3 * 8
    assert result["monitor_blocks"] == 3
    assert result["stats_rows"] == 3
    stats_rows = [
        json.loads(line)
        for line in read_lines(os.path.join(str(tmp_path), "monitor_stats.jsonl"))
    ]
    assert [row["timestamp_ms"] for row in stats_rows] == [101.5, 102.5, 2000.0]
    assert os.path.getsize(recording["data_path"]) == recording["num_samples"] * 8


# ---------------------------------------------------------------------------
# ㉑ N3（走查环 2）标注块到达序接线：record=True+tx_window_blocks+功率档 →
# .sigmf-meta 标注 span 落在窗块区 [0, K×8)，窗后块不参与（不被推到噪声区）
# ---------------------------------------------------------------------------
def test_align_streams_prewindow_blocks_annotate_by_block_arrival(tmp_path):
    """N3 端到端（编排级）：2 窗块（ts=100/200，各 8 样本）+1 后端块（ts=3000），
    两档 ts 恰为窗块拉取时刻 → 标注 [0,8)/[8,16)，绝不落尾块区 [16,24)。"""
    facts = {
        "style": "tone",
        "backend": "simu",
        "freq_hz": 2.42e9,
        "sample_rate": 1e6,
        "run_id": "prewindow-annotate",
        "power_steps": [
            {"step": 0, "target_db": -10.0, "ts": 100.0},
            {"step": 1, "target_db": 0.0, "ts": 200.0},
        ],
    }
    backend = FakeMonitorBackend([iq_block(3000.0, seed=9)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 1},
        record=True,
        facts=facts,
        tx_window_blocks=[iq_block(100.0, seed=40), iq_block(200.0, seed=41)],
    )
    result = record_run_streams(ctx)

    recording = result["recording"]
    assert recording is not None
    assert recording["num_samples"] == 3 * 8  # 2 窗块 + 1 后端块
    with open(recording["meta_path"], encoding="utf-8") as handle:
        meta = json.load(handle)
    annotations = meta["annotations"]
    assert [a["core:sample_start"] for a in annotations] == [0, 8]
    assert [a["core:sample_count"] for a in annotations] == [8, 8]
    # 全部 span 终点 ≤ 窗区 W=16（尾块区 [16,24) 无标注覆盖——N3 修复核心）
    assert max(
        a["core:sample_start"] + a["core:sample_count"] for a in annotations
    ) <= 16
    assert all("jam:annotation_status" not in a for a in annotations)


def test_recording_ctx_tx_window_ts_extracted_prefix_finite(tmp_path):
    """_recording_ctx 增 'tx_window_ts'：ctx['tx_window_blocks'] 逐块取 ts（到达序），
    首个不合格块（非 dict/非有限 ts）起截断；无键/非 list → []。"""
    facts = {
        "style": "tone",
        "backend": "sim",
        "freq_hz": 2.4e9,
        "sample_rate": 1e6,
        "run_id": "r",
    }
    ctx = {
        "facts": facts,
        "tx_window_blocks": [
            {"samples": [1j], "ts": 10.5},
            {"samples": [1j], "ts": 20.0},
            {"samples": [1j], "ts": float("nan")},  # 非有限 → 此块起截断
            {"samples": [1j], "ts": 99.0},
        ],
    }
    out = _recording_ctx(ctx, str(tmp_path), object())
    assert out["tx_window_ts"] == [10.5, 20.0]

    no_key = _recording_ctx({"facts": facts}, str(tmp_path), object())
    assert no_key["tx_window_ts"] == []
    bad_type = _recording_ctx(
        {"facts": facts, "tx_window_blocks": "not-a-list"}, str(tmp_path), object()
    )
    assert bad_type["tx_window_ts"] == []


# ---------------------------------------------------------------------------
# ⑳ R106 _recording_ctx：显式 facts 直用；缺省按 scenario/selection/
# clock_ref/events.jsonl 重建（不再落 sample_rate=1.0）；必填缺失如实上抛
# ---------------------------------------------------------------------------
def test_recording_ctx_explicit_facts_used_verbatim(tmp_path):
    """ctx['facts'] 为 dict → 原样返回（不读事件、不补值）。"""
    facts = {
        "style": "tone",
        "backend": "b210",
        "freq_hz": 2.4e9,
        "sample_rate": 1e6,
        "run_id": "explicit-run",
    }
    out = _recording_ctx({"facts": facts}, str(tmp_path), object())
    assert out["run_dir"] == str(tmp_path)
    assert out["facts"] is facts


def test_recording_ctx_builds_facts_from_scenario_selection_and_events(tmp_path):
    """缺省路径：fs/实际 selection/clock_ref/run_id 取真值；events.jsonl 的
    power_step+distance_step 收敛为按 ts 升序的功率档（坏行/非 dict 行跳过）。"""
    event_lines = [
        json.dumps({"type": "power_step", "step": 2, "target_db": -4.0, "ts": 200}),
        "{bad json",
        json.dumps(42),
        json.dumps(
            {"type": "distance_step", "step": 1, "achieved_db": 30.0, "ts": 100}
        ),
        json.dumps({"type": "protocol_start", "ts": 50}),
    ]
    (tmp_path / "events.jsonl").write_text("\n".join(event_lines) + "\n", encoding="utf-8")
    ctx = {
        "scenario": {
            "style": "pulsed",
            "fs": 2e6,
            "freq_hz": 2.45e9,
            "run_id": "run-r106",
            "params": {"duty": 0.5},
        },
        "selection": {"backend": "SimBackend", "decision": "explicit"},
        "clock_ref": "internal",
    }
    facts = _recording_ctx(ctx, str(tmp_path), object())["facts"]
    assert facts["style"] == "pulsed"
    assert facts["backend"] == "SimBackend"  # 实际 selection 而非场景声明
    assert facts["sample_rate"] == 2e6  # fs，不是 1.0
    assert facts["freq_hz"] == 2.45e9
    assert facts["run_id"] == "run-r106"
    assert facts["clock_ref"] == "internal"
    assert facts["params"] == {"duty": 0.5}
    assert facts["window"] is None  # _recording_ctx 不传窗口：由写入层用块 ts 定
    assert [step["ts"] for step in facts["power_steps"]] == [100, 200]
    assert [step["step"] for step in facts["power_steps"]] == [1, 2]


def test_recording_ctx_missing_fs_raises_valueerror_truthfully(tmp_path):
    """scenario 缺 fs 且无 sample_rate* → ValueError 上抛（绝不落 1.0 假采样率）。"""
    ctx = {
        "scenario": {"style": "tone", "freq_hz": 2.4e9},
        "selection": {"backend": "sim"},
        "clock_ref": "internal",
    }
    with pytest.raises(ValueError, match="采样率|fs|sample_rate"):
        _recording_ctx(ctx, str(tmp_path), object())


def test_recording_ctx_real_sim_meta_sample_rate_and_annotations(tmp_path):
    """真采集路（record=True，未给 facts）：meta core:sample_rate==场景 fs、
    jam:backend==实际 selection、clock_ref 非空、annotations 按事件档回填且在域内。"""
    events = [
        {"type": "power_step", "step": 0, "target_db": -5.0, "ts": 90.0},
        {"type": "power_step", "step": 1, "target_db": -1.0, "ts": 130.0},
    ]
    (tmp_path / "events.jsonl").write_text(
        "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
    )
    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
        record=True,
    )
    ctx["scenario"]["fs"] = 1e6
    ctx["selection"] = {"backend": "SimBackend", "decision": "explicit"}
    ctx["clock_ref"] = "internal"
    result = record_run_streams(ctx)

    with open(result["recording"]["meta_path"], encoding="utf-8") as handle:
        meta = json.load(handle)
    assert meta["global"]["core:sample_rate"] == 1e6
    assert meta["global"]["jam:backend"] == "SimBackend"
    assert meta["global"]["jam:clock_ref"] == "internal"
    num_samples = meta["global"]["core:num_samples"]
    assert num_samples == 16  # 2 块 × 8 样本
    annotations = meta["annotations"]
    assert len(annotations) == 2  # 每功率档一条
    for annotation in annotations:
        assert 0 <= annotation["core:sample_start"] <= num_samples
        assert 0 <= annotation["core:sample_count"] <= num_samples
        assert annotation["core:sample_start"] + annotation["core:sample_count"] <= num_samples
    # 窗口 60..160ms → 16 样本；ts=90→5，ts=130→11，跨度 6/5
    assert [a["core:sample_start"] for a in annotations] == [5, 11]
    assert [a["core:sample_count"] for a in annotations] == [6, 5]


# ---------------------------------------------------------------------------
# ⑰ 域三十二 R139 监测谱轴如实（B77，2026-11-05）：backend 真值注入
#     _inject_backend_monitor_truth——setdefault 语义/鸭子不注入/浅拷贝不写回；
#     sim 轮 monitor.csv 轴级 e2e 验收见 tests/run_demo/test_r139_monitor_axis_truthful_e2e.py
# ---------------------------------------------------------------------------

class _TruthyBackend:
    """带数值 sample_rate/freq_hz 属性的鸭子后端（SimBackend/B210Backend 同形）。"""

    sample_rate = 1e6
    freq_hz = 2.45e9


def test_r139_inject_backend_truth_setdefault_semantics():
    from src.record_run_streams.record_run_streams import _inject_backend_monitor_truth

    params = {"target_band": (2400.0, 2483.5)}
    injected = _inject_backend_monitor_truth(params, _TruthyBackend())
    assert injected["device_bw_mhz"] == pytest.approx(1.0)  # sample_rate/1e6
    assert injected["center_mhz"] == pytest.approx(2450.0)  # freq_hz/1e6
    assert "device_bw_mhz" not in params and "center_mhz" not in params  # 浅拷贝：不写回 ctx 场景 dict


def test_r139_inject_backend_truth_explicit_keys_not_overridden():
    from src.record_run_streams.record_run_streams import _inject_backend_monitor_truth

    params = {
        "target_band": (2400.0, 2483.5),
        "device_bw_mhz": 2.0,
        "center_mhz": 2410.0,
    }
    injected = _inject_backend_monitor_truth(params, _TruthyBackend())
    assert injected["device_bw_mhz"] == 2.0  # 场景显式键优先
    assert injected["center_mhz"] == 2410.0


def test_r139_inject_backend_truth_duck_backend_no_inject():
    from src.record_run_streams.record_run_streams import _inject_backend_monitor_truth

    params = {"target_band": (2400.0, 2483.5)}
    # FakeMonitorBackend 无 sample_rate/freq_hz 属性（replay/鸭子口径）→ 数值键
    # 不注入沿缺省；B93 补审 F1 后句柄本体恒注入（capture 子扫鸭子探测生产通道）
    injected = _inject_backend_monitor_truth(params, FakeMonitorBackend())
    assert "device_bw_mhz" not in injected and "center_mhz" not in injected
    assert "backend" in injected


# ---------------------------------------------------------------------------
# ⑱ 走查环 F2（2026-11-06）首块收窄声明落盘：capture 首块 'plan' 此前被
#     _process_monitor_block 丢弃——bandwidth_narrowed+实际窗只活在内存不落任何
#     产物（user-guide 已知限制 17 / 演示手册承诺不可观测）。现首块真收窄
#     （plan note 非 None）→ monitor_stats.jsonl 首行附声明键；note None（未
#     收窄）→ 既有行形态不变零噪声零回归
# ---------------------------------------------------------------------------
def test_f2_narrowed_plan_declared_on_first_stats_row(tmp_path):
    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
        # 目标带 83.5MHz > device_bw 1.0MHz、LO=2450 → 收窄单窗 [2449.5, 2450.5]
        monitor_params={
            "target_band": (2400.0, 2483.5),
            "nfft": 64,
            "max_bins": 4,
            "device_bw_mhz": 1.0,
            "center_mhz": 2450.0,
        },
    )
    result = record_run_streams(ctx)
    assert result["monitor_blocks"] == 2
    assert result["stats_rows"] == 2

    rows = [
        json.loads(line)
        for line in read_lines(os.path.join(str(tmp_path), "monitor_stats.jsonl"))
    ]
    first, second = rows
    # 首行：收窄声明附键（bandwidth_narrowed 原因 + 实际窗双口径在位）
    assert first["plan_limited"] is True
    assert "bandwidth_narrowed" in first["plan_note"]
    assert "(2449.5, 2450.5)" in first["plan_note"]  # 实际窗文本入声明
    assert first["plan_actual_band_mhz"] == [[2449.5, 2450.5]]  # 结构化实际窗
    # 首行既有统计口径不因附键劣化（mode/timestamp_ms 照旧）
    assert first["timestamp_ms"] == 60.0
    assert first["mode"] == "power_only"
    # 声明只附首行：次行（后续块）无任何 plan_* 键
    assert not any(key.startswith("plan_") for key in second)
    assert second["timestamp_ms"] == 160.0


def test_f2_unnarrowed_plan_stats_row_shape_unchanged(tmp_path):
    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
    )  # 缺省 MONITOR_PARAMS：无 device_bw 注入（鸭子后端）→ 轴宽=带宽全覆盖，note None
    result = record_run_streams(ctx)
    assert result["stats_rows"] == 2

    rows = [
        json.loads(line)
        for line in read_lines(os.path.join(str(tmp_path), "monitor_stats.jsonl"))
    ]
    # plan 存在但 note None（未收窄）→ 不附任何声明键，行形态与既往逐字一致
    assert rows[0].keys() == rows[1].keys()  # 两行同形（首行无附加键）
    assert not any(key.startswith("plan_") for row in rows for key in row)


def test_r165_center_injection_prefers_scenario_freq_over_retuned_lo():
    """授权轮 2026-11-17 修复回归：center 注入正源=场景 freq_hz 优先——GB 段
    子扫换频改写 backend.freq_hz 后，采集段注入旧口径读到被改写的 LO（R165
    真机实证子扫窗平移 −1.5MHz）；场景键在=R139"LO 中心"语义正源。"""
    from src.record_run_streams.record_run_streams import _inject_backend_monitor_truth

    class _RetunedBackend:
        sample_rate = 1.0e6
        freq_hz = 2448.5e6  # 被 GB 段段 0 调谐改写后的 LO

    out = _inject_backend_monitor_truth(
        {"target_band": (2448.0, 2452.0)}, _RetunedBackend(), scenario_freq_hz=2450e6
    )
    assert out["center_mhz"] == 2450.0  # 场景键优先，不被换频改写值劫持
    # 场景键缺（非 run 链直调/旧调用面）→ 沿 backend 属性旧口径
    out = _inject_backend_monitor_truth({"target_band": (2448.0, 2452.0)}, _RetunedBackend())
    assert out["center_mhz"] == 2448.5
    # 场景键非法 → 回落 backend 属性（不注入坏值）
    out = _inject_backend_monitor_truth(
        {"target_band": (2448.0, 2452.0)}, _RetunedBackend(), scenario_freq_hz="bad"
    )
    assert out["center_mhz"] == 2448.5


# ---------------------------------------------------------------------------
# R176（演进轮⑭ 2026-11-25）：kpi.csv 尾部四列——表头前 8 列逐字不变；三处写行
# 各写满 12 格（sim 行／缺新键的行四格空；带增量与帧到达时刻的行写增量数字与
# exposed 格 "1"/"0"）
# ---------------------------------------------------------------------------


@pytest.fixture
def clean_emission_span():
    """用例前后在锁内把发射区间状态置回 None（模块级单一状态，避免用例间串
    状态——写法参照 tests/shared/test_record_emission_span.py；只给登记区间的
    用例用）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


def test_r176_kpi_header_twelve_columns_first_eight_unchanged(tmp_path):
    """R176：KPI_HEADER 前 8 列与改前逐字相同、后 4 列恰为 sent_delta, lost_delta,
    err_delta, exposed；一次 sim 录制写出的 kpi.csv 表头与之一致、数据行恰 12 格
    且末 4 格为空（sim 行新列空值）。"""
    import csv as _csv

    header = list(KPI_HEADER)
    assert header[: len(_KPI_HEADER_BEFORE_R176)] == list(_KPI_HEADER_BEFORE_R176)
    assert header[len(_KPI_HEADER_BEFORE_R176) :] == list(_KPI_HEADER_R176_TAIL)
    assert len(header) == 12

    backend = FakeMonitorBackend([iq_block(60), iq_block(160, seed=1)])
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(2),
        dut={"source": "sim", "samples_per_event": 2},
    )
    result = record_run_streams(ctx)

    with open(os.path.join(str(tmp_path), "kpi.csv"), newline="", encoding="utf-8") as fh:
        rows = list(_csv.reader(fh))
    assert rows[0] == header
    assert len(rows) == 1 + result["kpi_rows"] == 1 + 4
    assert [len(row) for row in rows[1:]] == [12] * 4
    assert all(row[len(_KPI_HEADER_BEFORE_R176) :] == ["", "", "", ""] for row in rows[1:])


def test_r176_serial_like_rows_carry_deltas_and_exposed_cell(
    monkeypatch, tmp_path, clean_emission_span
):
    """R176：串口源形态样本（带窗增量与帧到达时刻）经真实 drive→normalize_kpi→
    _advance 落盘：kpi.csv 对应行末四格为增量数字与 exposed 格 "1"/"0"；行不带
    帧到达时刻时 exposed 为 None、末格为空。"""
    import csv as _csv

    base = time.monotonic() * 1000.0
    # 登记发射区间 [base+800, base+1200]：帧 A 到达 base+1000——帧时间区间（止于
    # 到达时刻）与之重叠→暴露；帧 B 到达 base+5000——不重叠→未暴露。
    record_emission_span("start", base + 800.0)
    record_emission_span("stop", base + 1200.0)
    handle = _SilentReaderHandle()  # 读线程基建换成假句柄：不碰串口
    handle.queue.put(StampedLine("ESP,1,100,3,0,-55\n", base + 1000.0))  # 帧 A
    handle.queue.put(StampedLine("ESP,2,150,7,0,-55\n", base + 5000.0))  # 帧 B
    handle.queue.put("ESP,3,120,9,0,-55\n")  # 帧 C：普通行无到达时刻；sent 回退
    monkeypatch.setattr(
        "src.drive_esp32_link.drive_esp32_link.start_serial_line_reader",
        lambda serial_config, max_queue=1000: handle,
    )
    stop = {"flag": False}

    def on_read(backend):
        if backend.read_calls == 3:  # 第 3 块读出后协作停：恰消费 3 帧
            stop["flag"] = True

    backend = FakeMonitorBackend(
        [iq_block(60), iq_block(160, seed=1), iq_block(260, seed=2)], on_read=on_read
    )
    ctx = make_ctx(
        tmp_path,
        backend,
        dut={
            "source": "esp32",
            "serial_config": {"source": "serial", "port": "/dev/ttyUSB0"},
        },
        stop=stop,
    )
    result = record_run_streams(ctx)

    assert result["kpi_rows"] == 3
    with open(os.path.join(str(tmp_path), "kpi.csv"), newline="", encoding="utf-8") as fh:
        rows = list(_csv.reader(fh))
    assert rows[0] == list(KPI_HEADER)
    assert len(rows) == 1 + 3
    assert [len(row) for row in rows[1:]] == [12, 12, 12]
    assert [row[2] for row in rows[1:]] == ["esp32"] * 3  # 三行均出自串口源样本
    # 末四格 = sent_delta, lost_delta, err_delta, exposed（esp32 无 lost_delta → 空）
    assert rows[1][8:] == ["100", "", "3", "1"]  # 帧 A：暴露
    assert rows[2][8:] == ["50", "", "4", "0"]  # 帧 B：未暴露
    assert rows[3][8:] == ["-30", "", "2", ""]  # 帧 C：无到达时刻→exposed 空


def test_r176_nrf_rows_carry_lost_delta_through_advance(
    monkeypatch, tmp_path, clean_emission_span
):
    """R176（B98+ 批间门处置·对抗 H1）：NRF 串口源形态样本经真实 drive_nrf24_link→
    normalize_kpi→_advance 落盘——lost_delta 格写窗增量原值。上一条端到端用例走
    ESP32 源、该格恒空，钉不住“_advance 取归一行的 lost_delta”（把该格改成恒空
    的变异体在补本例前全绿）。"""
    import csv as _csv

    base = time.monotonic() * 1000.0
    # 登记发射区间 [base+800, base+1200]：帧 A 到达 base+1000——帧时间区间（止于
    # 到达时刻）与之重叠→暴露；帧 B 到达 base+5000——不重叠→未暴露。
    record_emission_span("start", base + 800.0)
    record_emission_span("stop", base + 1200.0)
    handle = _SilentReaderHandle()  # 读线程基建换成假句柄：不碰串口
    handle.queue.put(StampedLine("NRF,1,100,5,3,1\n", base + 1000.0))  # 帧 A
    handle.queue.put(StampedLine("NRF,2,150,7,3,1\n", base + 5000.0))  # 帧 B
    handle.queue.put("NRF,3,120,9,3,1\n")  # 帧 C：普通行无到达时刻；计数回退
    monkeypatch.setattr(
        "src.drive_nrf24_link.drive_nrf24_link.start_serial_line_reader",
        lambda serial_config: handle,
    )
    stop = {"flag": False}

    def on_read(backend):
        if backend.read_calls == 3:  # 第 3 块读出后协作停：恰消费 3 帧
            stop["flag"] = True

    backend = FakeMonitorBackend(
        [iq_block(60), iq_block(160, seed=1), iq_block(260, seed=2)], on_read=on_read
    )
    ctx = make_ctx(
        tmp_path,
        backend,
        dut={
            "source": "nrf24",
            "serial_config": {"source": "serial", "port": "/dev/ttyUSB1"},
        },
        stop=stop,
    )
    result = record_run_streams(ctx)

    assert result["kpi_rows"] == 3
    with open(os.path.join(str(tmp_path), "kpi.csv"), newline="", encoding="utf-8") as fh:
        rows = list(_csv.reader(fh))
    assert rows[0] == list(KPI_HEADER)
    assert [len(row) for row in rows[1:]] == [12, 12, 12]
    assert [row[2] for row in rows[1:]] == ["nrf24"] * 3  # 三行均出自串口源样本
    # 末四格 = sent_delta, lost_delta, err_delta, exposed（nrf24 无 err_delta → 空）
    assert rows[1][8:] == ["100", "5", "", "1"]  # 帧 A：sent 100→lost 5，暴露
    assert rows[2][8:] == ["50", "2", "", "0"]  # 帧 B：sent 150→lost 7，未暴露
    assert rows[3][8:] == ["-30", "2", "", ""]  # 帧 C：计数回退，增量如实为负；无到达时刻


def test_r176_append_kpi_rows_writes_twelve_cells(tmp_path):
    """R176：append_kpi_rows 对缺新键的行写出 12 格（末四格空、前 8 格逐字
    不变）；对带新键的行写出对应值——三格增量原值、exposed 格 None→空／
    True→"1"／False→"0"。"""
    import csv as _csv

    legacy_row = {  # R176 追加前的归一行形态（无四个新键）
        "timestamp_ms": 1.0,
        "link": "dut_esp32",
        "source": "esp32",
        "per": 0.1,
        "judge_per": 0.1,
        "rssi_dbm": -60.0,
        "retries": 0,
        "meta": {"per_note": "no_delta"},
    }

    def _row(**new_keys):
        return {**legacy_row, "meta": {}, **new_keys}

    rows = [
        legacy_row,
        _row(sent_delta=100, lost_delta=2, err_delta=3, exposed=True),
        _row(sent_delta=50, lost_delta=-1, err_delta=0, exposed=False),
        _row(sent_delta=7, lost_delta=0, err_delta=0, exposed=None),
    ]
    assert append_kpi_rows(str(tmp_path), rows) == 4

    with open(os.path.join(str(tmp_path), "kpi.csv"), newline="", encoding="utf-8") as fh:
        lines = list(_csv.reader(fh))
    assert lines[0] == list(KPI_HEADER)
    assert [len(line) for line in lines[1:]] == [12] * 4
    assert lines[1][:8] == ["1.0", "dut_esp32", "esp32", "0.1", "0.1", "-60.0", "0", "no_delta"]
    assert [line[8:] for line in lines[1:]] == [
        ["", "", "", ""],
        ["100", "2", "3", "1"],
        ["50", "-1", "0", "0"],
        ["7", "0", "0", ""],
    ]


def test_prewindow_blocks_drain_not_throttled_by_slow_serial_and_max_seconds(
    tmp_path, monkeypatch
):
    """prewindow_blocks 在内存中已有 120 块时不被慢串口逐帧休眠拖累而卡死在 max_seconds。"""
    import src.record_run_streams.record_run_streams as rec_mod

    pre_blocks = [iq_block(1000.0 + i * 65.0, seed=10 + i) for i in range(120)]
    backend = FakeMonitorBackend([])

    class _SlowIdleSerialGen:
        per_tick_idle = True

        def __next__(self):
            time.sleep(0.05)
            raise StopIteration

        def close(self):
            return None

    monkeypatch.setattr(
        rec_mod,
        "drive_nrf24_link",
        lambda serial_config, ctx=None: _SlowIdleSerialGen(),
    )
    ctx = make_ctx(
        tmp_path,
        backend,
        dut={
            "source": "nrf24",
            "serial_config": {"source": "serial", "port": "/dev/ttyUSB1"},
        },
        tx_window_blocks=pre_blocks,
    )
    t0 = time.monotonic()
    res = record_run_streams(ctx, max_monitor_blocks=120, max_seconds=0.25)
    elapsed = time.monotonic() - t0
    assert res["monitor_blocks"] == 120
    assert res["stats_rows"] == 120
    assert elapsed < 3.0


def test_max_recording_blocks_caps_sigmf_only_while_keeping_full_monitor_blocks(
    tmp_path,
):
    """ctx['max_recording_blocks'] 仅限制 SigMF 录音样本块数，monitor.csv 保留全部发射窗块。"""
    pre_blocks = [iq_block(1000.0 + i * 50.0, seed=20 + i) for i in range(10)]
    backend = FakeMonitorBackend([])
    facts = {
        "style": "noise",
        "backend": "simu",
        "freq_hz": 2.42e9,
        "sample_rate": 1e6,
        "run_id": "rec-cap",
    }
    ctx = make_ctx(
        tmp_path,
        backend,
        sim_events_src=sim_events(1),
        dut={"source": "sim", "samples_per_event": 1},
        tx_window_blocks=pre_blocks,
        record=True,
        facts=facts,
    )
    ctx["max_recording_blocks"] = 3
    res = record_run_streams(ctx, max_monitor_blocks=50)
    assert res["monitor_blocks"] == 10
    assert res["stats_rows"] == 10
    assert res["recording"]["num_samples"] == 3 * len(pre_blocks[0]["samples"])
