"""判据窗事件与可判帧门槛的接线用例（演进轮⑭ B99，R174、R176；2026-11-25）。

前半（c1–c8）直调 _make_failure_cb：每档落一条 judge_window 事件（burst＋样本数口径的
事件形状／帧数口径带登记发射区间／可判帧不足的不可比窗／可比档照常判失效／样本不足
的不可比窗／窗内发射中断也留事件／run_dir 为 None 不落事件／kpi_rows 落账零变）。
后半（d1–d6）走完整的 execute_gb42590_protocol：R174 验收三条（基线仅 7 帧可判→拒收；
8 帧可判且 PER<5%→放行；某档仅 6 帧可判→该档不可比、阶梯继续、后续可比档照常判
失效）、整轮无可比档、_baseline_rows 回读三格增量、sim 路径读数不变。

无硬件：判据帧流一律是内存迭代器（直调）或协议模块名字空间里被打桩的判据源
（_open_dut_source／record_run_streams），不碰串口驱动。发射区间状态是
record_emission_span 的模块级单一状态：用例之间经 autouse fixture 在锁内置回 None。
判据状态字典自建小工厂（写法参考同目录 test_make_failure_cb_window 的 _state，不跨
测试文件 import）。
"""
from __future__ import annotations

import json
import math
import os
import time

import pytest

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    _baseline_rows,
    _make_failure_cb,
    execute_gb42590_protocol,
)
from src.manage_backend_registry.register_backend import BackendError
from src.shared import record_emission_span as span_module
from src.shared.record_emission_span import record_emission_span

#: 判据窗帧数（与 test_make_failure_cb_window._MIN_SAMPLES 同值）。
_MIN_SAMPLES = 10
#: 帧数口径可判帧门槛：ceil(0.8 × 10)（R174）。
_MIN_JUDGED = 8
#: 每档判据记录（ladder 传给 failure_cb 的档记录形状）。
_RECORD = {"step": 0, "target_db": -25.0}
#: 回调返回键集（R174、R176：failed／detail 之外增 comparable 与 incomparable_reason）。
_VERDICT_KEYS = {"failed", "detail", "comparable", "incomparable_reason"}
#: judge_window 事件键集：summarize_judge_window 的 14 键（R176 ② 的 13 键＋exposed_frames）
#: 加 append_event 盖的 type／ts／wallclock。
_EVENT_KEYS = {
    "type",
    "ts",
    "wallclock",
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
}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _sim_sample(per_raw, sent: int = 10, err: int = 0) -> dict:
    """sim 口径判据样本（带 sent／err 整数计数）；per_raw=None＝不可判样本（不带计数）。"""
    if per_raw is None:
        return {"per_raw": None, "per_note": "no_delta"}
    return {"per_raw": per_raw, "sent": sent, "err": err}


def _link_sample(per_raw, seq: int, *, sent: int = 10, lost: int = 0, frame_ts=None) -> dict:
    """真串口链口径判据帧（per_raw 直给＋该帧增量原值）；per_raw=None＝不可判帧
    （no_delta：per_raw 与三格增量都不带）。frame_ts 可选（帧到达时刻，主机单调毫秒）。"""
    sample = {"timestamp_ms": 1000.0 * seq, "seq": seq, "per_raw": per_raw}
    if per_raw is None:
        sample["per_note"] = "no_delta"
    else:
        sample["sent_delta"] = sent
        sample["lost_delta"] = lost
    if frame_ts is not None:
        sample["frame_ts"] = frame_ts
    return sample


def _state(frames, **extra) -> dict:
    """判据状态（键集照 test_make_failure_cb_window._state；source 缺省取真串口链 nrf24）。"""
    state = {
        "dut_iter": iter(frames),
        "source": "nrf24",
        "min_samples": _MIN_SAMPLES,
        "threshold": 0.10,
        "failure": None,
        "kpi_rows": [],
        "kpi_sink": None,
    }
    state.update(extra)
    return state


def _read_events(run_dir) -> list[dict]:
    """events.jsonl 逐行解析（事件是测量真值，坏行即测试失败）。"""
    path = os.path.join(str(run_dir), "events.jsonl")
    assert os.path.isfile(path), f"events.jsonl 未生成: {path}"
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


@pytest.fixture(autouse=True)
def _clean_span():
    """每例前后在锁内把发射区间状态置回 None（模块级单一状态，避免用例间串状态）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


# ---------------------------------------------------------------------------
# 前半：_make_failure_cb 直调
# ---------------------------------------------------------------------------
def test_r174_burst_sample_basis_writes_one_judge_window_event(tmp_path):
    """c1) burst＋样本数口径（state 无 min_judged）：events.jsonl 恰一条 judge_window——
    键集恰为 14 键＋type／ts／wallclock；档信息取自档记录；n_frames＝n_judged＝样本数；
    无包级计数（n_sent／n_lost 为 None）→ ci_basis=frames；comparable=True；sim 样本不带
    帧到达时刻、burst 模式 → exposed_frames=0。回调返回恰四键，comparable_levels 变 1。"""
    frames = [_sim_sample(0.0) for _ in range(_MIN_SAMPLES)]
    state = _state(frames, source="sim", run_dir=str(tmp_path))

    verdict = _make_failure_cb(state)(_RECORD)

    events = _read_events(tmp_path)
    assert [event["type"] for event in events] == ["judge_window"]
    event = events[0]
    assert set(event) == _EVENT_KEYS
    assert event["level_index"] == 0 and event["level_db"] == -25.0
    assert event["n_frames"] == _MIN_SAMPLES
    assert event["n_judged"] == _MIN_SAMPLES
    assert event["n_sent"] is None and event["n_lost"] is None
    assert event["ci_basis"] == "frames"
    assert event["per_mean"] == 0.0
    assert event["comparable"] is True
    assert event["incomparable_reason"] is None
    assert event["exposed_frames"] == 0
    assert event["tx_start_ts"] is None and event["tx_stop_ts"] is None
    assert set(verdict) == _VERDICT_KEYS
    assert verdict["failed"] is False
    assert verdict["comparable"] is True and verdict["incomparable_reason"] is None
    assert state["comparable_levels"] == 1


def test_r174_frame_basis_window_event_carries_registered_span(tmp_path):
    """c2) 帧数口径可比窗（min_judged=8、nrf24 帧、样本带该帧增量与帧到达时刻）：先登记
    一个闭合发射区间——事件 ci_basis=packets（包级区间以 Σsent_delta 计）、tx_start_ts／
    tx_stop_ts 等于登记值、comparable=True；回调同样判可比、计入 comparable_levels。"""
    record_emission_span("start", 1000.0)
    record_emission_span("stop", 2000.0)
    frames = [
        _link_sample(0.0, seq, sent=10, lost=0, frame_ts=1500.0)
        for seq in range(_MIN_SAMPLES)
    ]
    state = _state(frames, run_dir=str(tmp_path), min_judged=_MIN_JUDGED)

    verdict = _make_failure_cb(state)(_RECORD)

    events = _read_events(tmp_path)
    assert [event["type"] for event in events] == ["judge_window"]
    event = events[0]
    assert set(event) == _EVENT_KEYS
    assert event["ci_basis"] == "packets"
    assert event["tx_start_ts"] == 1000.0 and event["tx_stop_ts"] == 2000.0
    assert event["n_frames"] == _MIN_SAMPLES and event["n_judged"] == _MIN_SAMPLES
    assert event["n_sent"] == 10 * _MIN_SAMPLES and event["n_lost"] == 0
    assert event["comparable"] is True and event["incomparable_reason"] is None
    assert set(verdict) == _VERDICT_KEYS
    assert verdict["failed"] is False
    assert verdict["comparable"] is True and verdict["incomparable_reason"] is None
    assert state["comparable_levels"] == 1


def test_r174_frame_basis_insufficient_judged_frames_is_incomparable(tmp_path):
    """c3) 帧数口径不可比窗（10 帧里 6 帧可判、min_judged=8）：返回 comparable=False、
    incomparable_reason=insufficient_judged_frames、failed=False——可判帧均值 1.0 超阈也
    不判失效（state['failure'] 不登记）；事件同样写入且如实记 n_judged=6、不可比；
    comparable_levels 不变。"""
    frames = [_link_sample(1.0, seq, sent=10, lost=10) for seq in range(6)]
    frames += [_link_sample(None, seq) for seq in range(6, _MIN_SAMPLES)]
    state = _state(frames, run_dir=str(tmp_path), min_judged=_MIN_JUDGED)
    state["comparable_levels"] = 0

    verdict = _make_failure_cb(state)(_RECORD)

    assert set(verdict) == _VERDICT_KEYS
    assert verdict["comparable"] is False
    assert verdict["incomparable_reason"] == "insufficient_judged_frames"
    assert verdict["failed"] is False
    assert "n_judged=6 < min_judged=8" in verdict["detail"]
    assert state["failure"] is None
    events = _read_events(tmp_path)
    assert [event["type"] for event in events] == ["judge_window"]
    event = events[0]
    assert event["n_frames"] == _MIN_SAMPLES and event["n_judged"] == 6
    assert event["per_mean"] == 1.0  # 已可判的 6 帧均值仍如实透出
    assert event["comparable"] is False
    assert event["incomparable_reason"] == "insufficient_judged_frames"
    assert state["comparable_levels"] == 0


def test_r174_frame_basis_comparable_window_still_fails_on_per(tmp_path):
    """c4) 可比档照常判失效（min_judged=8、10 帧全可判且 per_raw 全为 1.0）：failed=True、
    comparable=True、incomparable_reason=None；state['failure'] 照旧登记（basis=
    per_threshold）；事件 comparable=True、计入 comparable_levels。"""
    frames = [_link_sample(1.0, seq, sent=10, lost=10) for seq in range(_MIN_SAMPLES)]
    state = _state(frames, run_dir=str(tmp_path), min_judged=_MIN_JUDGED)

    verdict = _make_failure_cb(state)(_RECORD)

    assert set(verdict) == _VERDICT_KEYS
    assert verdict["failed"] is True
    assert verdict["comparable"] is True and verdict["incomparable_reason"] is None
    assert state["failure"]["record"] == _RECORD
    assert state["failure"]["verdict"]["basis"] == "per_threshold"
    event = _read_events(tmp_path)[0]
    assert event["n_frames"] == _MIN_SAMPLES and event["n_judged"] == _MIN_SAMPLES
    assert event["n_sent"] == 10 * _MIN_SAMPLES and event["n_lost"] == 10 * _MIN_SAMPLES
    assert event["per_mean"] == 1.0
    assert event["comparable"] is True and event["incomparable_reason"] is None
    assert state["comparable_levels"] == 1


def test_r174_sample_basis_insufficient_samples_is_incomparable(tmp_path):
    """c5) 样本数口径的样本不足（样本全不可比：per_raw=None）：返回 comparable=False、
    incomparable_reason=insufficient_samples、failed=False；事件同样不可比（无可判行
    → 无区间，ci_basis 为 None）；comparable_levels 不变。"""
    frames = [_sim_sample(None) for _ in range(3)]
    state = _state(frames, source="sim", run_dir=str(tmp_path))
    state["comparable_levels"] = 0

    verdict = _make_failure_cb(state)(_RECORD)

    assert set(verdict) == _VERDICT_KEYS
    assert verdict["failed"] is False
    assert verdict["comparable"] is False
    assert verdict["incomparable_reason"] == "insufficient_samples"
    assert state["failure"] is None
    events = _read_events(tmp_path)
    assert [event["type"] for event in events] == ["judge_window"]
    event = events[0]
    assert event["n_frames"] == 3 and event["n_judged"] == 0
    assert event["per_mean"] is None and event["ci_basis"] is None
    assert event["comparable"] is False
    assert event["incomparable_reason"] == "insufficient_samples"
    assert state["comparable_levels"] == 0


def _tx_aborted_error() -> BackendError:
    """窗内发射中断的 BackendError（reason 属性同 stop_level_emission 的挂法）。"""
    error = BackendError("窗内发射中断: RuntimeError('USRP 流 send 失败'): tx_aborted_in_window")
    error.reason = "tx_aborted_in_window"
    return error


@pytest.mark.parametrize(
    "breaker",
    ["none", "event_write", "normalize"],
    ids=["event", "write-fails", "normalize-fails"],
)
def test_r174_window_tx_abort_records_judge_window_then_reraises(tmp_path, monkeypatch, breaker):
    """c6) 发射中断：window 模式下 stop_level_emission 一调即抛 BackendError
    （reason=tx_aborted_in_window；协议模块里的名字被打桩）——原异常照常上抛。
    - event：events.jsonl 里有该档的 judge_window 事件（comparable=False、
      incomparable_reason=tx_aborted、per_mean=None、用已拉到的 10 帧生成、发射区间
      取登记值），comparable_levels 不变；
    - write-fails：run_dir 指向不存在的目录（落事件自身出错）仍上抛原 BackendError；
    - normalize-fails：已拉到的样本里有归一不了的样本（缺 per_raw）→ 跳过落事件，
      仍上抛原 BackendError。"""
    error = _tx_aborted_error()

    def _stop(handle):
        raise error

    monkeypatch.setattr(protocol_module, "stop_level_emission", _stop)
    record_emission_span("start", 1000.0)
    record_emission_span("stop", 2000.0)  # 真停发射在抛出前已登记终点
    frames = [_link_sample(0.0, seq) for seq in range(_MIN_SAMPLES)]
    if breaker == "normalize":
        frames[3] = {"seq": 3}  # 缺 per_raw：normalize_kpi 抛 KpiError
    run_dir = tmp_path / "missing" if breaker == "event_write" else tmp_path
    state = _state(
        frames,
        run_dir=str(run_dir),
        min_judged=_MIN_JUDGED,
        emission_mode="window",
        level_handle={"stub": True},
    )
    state["comparable_levels"] = 0

    with pytest.raises(BackendError) as excinfo:
        _make_failure_cb(state)(_RECORD)

    assert excinfo.value is error
    assert state["comparable_levels"] == 0
    assert state["failure"] is None
    if breaker != "none":
        assert not run_dir.exists() or not os.path.exists(
            os.path.join(str(run_dir), "events.jsonl")
        )
        return
    events = _read_events(tmp_path)
    assert [event["type"] for event in events] == ["judge_window"]
    event = events[0]
    assert set(event) == _EVENT_KEYS
    assert event["level_index"] == 0 and event["level_db"] == -25.0
    assert event["n_frames"] == _MIN_SAMPLES and event["n_judged"] == _MIN_SAMPLES
    assert event["per_mean"] is None
    assert event["comparable"] is False
    assert event["incomparable_reason"] == "tx_aborted"
    assert event["tx_start_ts"] == 1000.0 and event["tx_stop_ts"] == 2000.0


def test_r174_no_run_dir_writes_no_event_and_keeps_bookkeeping(tmp_path):
    """c7) run_dir 为 None（旧式直调）：不落事件（run 目录下没有 events.jsonl），其余
    照常——kpi_rows 落账并镜像给 sink、回调返回四键、comparable_levels 计数。"""
    frames = [_sim_sample(0.0) for _ in range(_MIN_SAMPLES)]
    sink: list[dict] = []
    state = _state(frames, source="sim", kpi_sink=sink)

    verdict = _make_failure_cb(state)(_RECORD)

    assert not os.path.exists(os.path.join(str(tmp_path), "events.jsonl"))
    assert len(state["kpi_rows"]) == _MIN_SAMPLES
    assert sink == state["kpi_rows"]
    assert sink[0] is state["kpi_rows"][0]  # 镜像的是同一批行对象
    assert set(verdict) == _VERDICT_KEYS
    assert verdict["failed"] is False
    assert verdict["comparable"] is True and verdict["incomparable_reason"] is None
    assert state["comparable_levels"] == 1


def test_r174_kpi_rows_bookkeeping_unchanged(tmp_path):
    """c8) kpi_rows 落账零变：kpi_rows 在位时条数＝样本数、每行带 timestamp_ms（主机
    单调钟毫秒的浮点盖戳），行是归一产出的 14 键（盖戳只改 timestamp_ms 的值）；
    kpi_rows 不在位（None）时不落账、判定照常。"""
    frames = [_sim_sample(0.0) for _ in range(_MIN_SAMPLES)]
    state = _state(frames, source="sim", run_dir=str(tmp_path))
    before_ms = time.monotonic() * 1000.0

    verdict = _make_failure_cb(state)({"step": 1, "target_db": -20.0})

    rows = state["kpi_rows"]
    after_ms = time.monotonic() * 1000.0
    assert len(rows) == _MIN_SAMPLES
    assert all(isinstance(row["timestamp_ms"], float) for row in rows)
    # 盖戳口径（既有写法不动）：毫秒下取整再减 1µs——落在调用前后时刻之间，至多早 1 毫秒。
    assert all(
        before_ms - 1.0 <= row["timestamp_ms"] <= after_ms
        and row["timestamp_ms"] == pytest.approx(math.floor(row["timestamp_ms"]) + 0.999)
        for row in rows
    )
    assert list(rows[0]) == [
        "timestamp_ms",
        "link",
        "source",
        "per",
        "retries",
        "rssi_dbm",
        "judge_per",
        "rpd",
        "jsr_db",
        "meta",
        "sent_delta",
        "lost_delta",
        "err_delta",
        "exposed",
    ]
    assert [row["judge_per"] for row in rows] == [0.0] * _MIN_SAMPLES
    assert verdict["failed"] is False

    bare = _state(list(frames), source="sim", kpi_rows=None)
    bare_verdict = _make_failure_cb(bare)(_RECORD)
    assert bare["kpi_rows"] is None
    assert bare_verdict["failed"] is False


# ---------------------------------------------------------------------------
# 后半：execute_gb42590_protocol 全流程（假件：内存判据帧流＋假发射后端＋打桩的基线采集）
# ---------------------------------------------------------------------------
#: 监测采集参数（与 test_execute_gb42590_protocol.MONITOR_PARAMS 同值）。
_MONITOR_PARAMS = {"target_band": (2400.0, 2440.0), "nfft": 64, "max_bins": 4}
#: 阶梯档数（−25／−20／−15 三档）。
_LEVELS = 3
#: kpi.csv 表头（record_run_streams 写出的 12 列——前 8 列名与顺序逐字不变，R176 ①）。
_KPI_HEADER = (
    "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note,"
    "sent_delta,lost_delta,err_delta,exposed"
)
#: 协议结果键集（既有七键＋comparable_levels，R174）。
_RESULT_KEYS = {
    "status",
    "plan",
    "failure_levels",
    "steps_executed",
    "baseline",
    "stopped_at",
    "note",
    "comparable_levels",
    # 演进轮⑭ B101（R200）增键（如实更新）：实际扫描档数、计划末档之前是否被终止（新 run 恒 False）
    "levels_scanned",
    "stopped_early",
}
#: sim 运行的事件类型序列（burst）：基线一条 judge_window 紧随 baseline、每档一条落在
#: 该档 power_step 之后（判据回调在 dwell 之后被阶梯征询）。
_SIM_RUN_TYPES = [
    "protocol_start",
    "baseline",
    "judge_window",
    "attenuation",
    "power_step",
    "judge_window",
    "attenuation",
    "power_step",
    "judge_window",
    "attenuation",
    "power_step",
    "judge_window",
    "ladder_stop",
    "protocol_stop",
]


class _FakeJamBackend:
    """发射/衰减/采集假后端（同目录 test_execute_gb42590_protocol.FakeJamBackend 同形）：
    read_samples 恒空读，方法序记入 log。"""

    def __init__(self) -> None:
        self.log: list[str] = []
        self.start_tx_calls = 0

    def start_tx(self, iq_blocks, effects=None):
        self.start_tx_calls += 1
        self.log.append("start_tx")

    def read_samples(self, max_blocks=1):
        self.log.append("read")
        return []

    def set_attenuation(self, db):
        self.log.append(f"set_attenuation:{db}")

    def stop_tx(self):
        self.log.append("stop_tx")
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        self.log.append(f"set_tx_gain:{gain}")
        return {"status": "stopped"}


def _scenario(**over) -> dict:
    """三档低电平场景（显式定长 4000 点的带限噪声；dwell 2ms 提速——波形长度由显式
    duration_s 定，与 dwell 无关）。"""
    scenario = {
        "style": "noise",
        "fs": 1e6,
        "victim_bw_hz": 1e3,
        "freq_mhz": 2420.0,
        "signal_power_db": -20.0,
        "seed": 7,
        "duration_s": 0.004,
        "dwell_s": 0.002,
        "ladder": {"start_db": -25.0, "step_db": 5.0, "max_steps": _LEVELS},
    }
    scenario.update(over)
    return scenario


def _kpi_row(seq: int, per_raw, sent=None, lost=None) -> tuple:
    """kpi.csv 一行（nrf24 口径，_KPI_HEADER 各列的取值）：per_raw 数值在位 → per／
    judge_per 同值、带发包／丢包增量；per_raw=None → 不可判帧（per／judge_per 空、
    per_note=no_delta、增量为空）。"""
    if per_raw is None:
        return (1000.0 * seq, "nrf24", "nrf24", "", "", "", 0, "no_delta", "", "", "", "")
    return (1000.0 * seq, "nrf24", "nrf24", per_raw, per_raw, "", 0, "", sent, lost, "", "")


def _stub_baseline(monkeypatch, rows) -> list[dict]:
    """把协议模块里的 record_run_streams 换成「往 run_dir 写一份指定内容的 kpi.csv」
    （基线采集不打真采集）；返回采集调用记录（每次的关键字实参）。"""
    calls: list[dict] = []

    def _record(ctx, **kwargs):
        calls.append(dict(kwargs))
        path = os.path.join(ctx["run_dir"], "kpi.csv")
        with open(path, "w", newline="", encoding="utf-8") as handle:
            handle.write(_KPI_HEADER + "\n")
            handle.writelines(
                ",".join(str(cell) for cell in row) + "\n" for row in rows
            )

    monkeypatch.setattr(protocol_module, "record_run_streams", _record)
    return calls


def _stub_judge_source(monkeypatch, frames) -> None:
    """把协议模块里的 _open_dut_source 换成返回（内存样本迭代器, "nrf24"）；两个串口
    驱动名打成「一调即败」的哨兵（本机有串口设备在线，任何路径都不得走到真驱动）。"""

    def _forbidden(*args, **kwargs):
        raise AssertionError("测试不得打开串口：真串口驱动被调用")

    monkeypatch.setattr(
        protocol_module,
        "_open_dut_source",
        lambda ctx, scenario: (iter(frames), "nrf24"),
    )
    monkeypatch.setattr(protocol_module, "drive_esp32_link", _forbidden)
    monkeypatch.setattr(protocol_module, "drive_nrf24_link", _forbidden)


def _link_ctx(run_dir, **extra) -> dict:
    """真串口链（nrf24）判据路的协议上下文：DUT 源与基线采集都由上面的桩供给。"""
    ctx = {
        "run_dir": str(run_dir),
        "backend": _FakeJamBackend(),
        "scenario": _scenario(),
        "dut": {"source": "nrf24"},
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
    }
    ctx.update(extra)
    return ctx


def _sim_ctx(run_dir, backend, n_events: int = 3) -> dict:
    """sim 判据路的协议上下文（基线采集与判据源都走真模块，同既有 sim 协议用例）。"""
    return {
        "run_dir": str(run_dir),
        "backend": backend,
        "scenario": _scenario(),
        "dut": {"source": "sim", "samples_per_event": 10},
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
        "sim_events": [
            {"type": "power_step", "jsr_db": -40.0, "ts": float(index)}
            for index in range(n_events)
        ],
    }


def _level_frames(per_judged, n_judged: int) -> list[dict]:
    """一档的判据帧：n_judged 帧可判（per_raw=per_judged、发包 10／丢包随 per）＋其余
    不可判帧，合计 judge_min_samples 帧。"""
    lost = int(round(10 * per_judged))
    frames = [
        _link_sample(per_judged, seq, sent=10, lost=lost) for seq in range(n_judged)
    ]
    frames += [_link_sample(None, seq) for seq in range(n_judged, _MIN_SAMPLES)]
    return frames


def test_r174_baseline_insufficient_judged_frames_is_rejected(tmp_path, monkeypatch):
    """d1) R174 验收一：基线 10 帧仅 7 帧可判 → 协议 status=baseline_rejected、
    baseline.stop_reason=insufficient_baseline_judged、protocol_stop 事件 status=
    baseline_rejected（不进阶梯：干扰发射零次）；基线的 judge_window 事件在不放行的
    提前返回之前已落盘——level_index／level_db 为 None、n_frames=10、n_judged=7、
    comparable=False、incomparable_reason=insufficient_judged_frames；
    comparable_levels=0。"""
    ctx = _link_ctx(tmp_path)
    # DUT 源是打桩的静态源（不是真实串口）：声明为注入源（lines），R181 的链路连通等待不适用——流程与 R181
    # 之前一致（演进轮⑭ B101 第二波，2026-11-25 如实处置）。
    ctx["dut"]["serial_config"] = {"source": "lines"}
    baseline_calls = _stub_baseline(
        monkeypatch,
        [_kpi_row(seq, 0.0, 10, 0) for seq in range(7)]
        + [_kpi_row(seq, None) for seq in range(7, 10)],
    )

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "baseline_rejected"
    assert result["baseline"]["stop_reason"] == "insufficient_baseline_judged"
    assert result["baseline"]["n_samples"] == 10 and result["baseline"]["n_judged"] == 7
    assert result["comparable_levels"] == 0
    assert ctx["backend"].start_tx_calls == 0
    assert [call["max_kpi_rows"] for call in baseline_calls] == [10]
    events = _read_events(tmp_path)
    assert [event["type"] for event in events] == [
        "protocol_start",
        "baseline",
        "judge_window",
        "protocol_stop",
    ]
    assert events[-1]["status"] == "baseline_rejected"
    assert events[1]["passed"] is False
    window = events[2]
    assert window["level_index"] is None and window["level_db"] is None
    assert window["n_frames"] == 10 and window["n_judged"] == 7
    assert window["comparable"] is False
    assert window["incomparable_reason"] == "insufficient_judged_frames"
    assert window["tx_start_ts"] is None and window["tx_stop_ts"] is None


def test_r174_baseline_eight_judged_frames_low_per_passes(tmp_path, monkeypatch):
    """d2) R174 验收二：基线 10 帧里 8 帧可判且 PER<5% → 放行（status 不是
    baseline_rejected，阶梯走完三档）；基线 judge_window 事件 comparable=True、
    n_judged=8。另：threshold_cfg 原样传给 run_baseline_check（基线门槛由其缺省承担，
    协议侧不注入）——调用方传入的 baseline dict 不被改写。"""
    scenario = _scenario(baseline={"min_frames": 10})
    ctx = _link_ctx(tmp_path, scenario=scenario)
    backend = ctx["backend"]
    _stub_baseline(
        monkeypatch,
        [_kpi_row(seq, 0.0, 10, 0) for seq in range(8)]
        + [_kpi_row(seq, None) for seq in range(8, 10)],
    )
    _stub_judge_source(
        monkeypatch,
        [_link_sample(0.0, seq) for seq in range(_MIN_SAMPLES * _LEVELS)],
    )

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed"
    assert result["baseline"]["passed"] is True
    assert result["baseline"]["n_judged"] == 8 and result["baseline"]["per_mean"] == 0.0
    assert result["comparable_levels"] == _LEVELS
    assert result["steps_executed"] == _LEVELS
    assert backend.start_tx_calls == _LEVELS
    assert scenario["baseline"] == {"min_frames": 10}  # 调用方的 dict 未被改写
    windows = [event for event in _read_events(tmp_path) if event["type"] == "judge_window"]
    assert [window["level_index"] for window in windows] == [None, 0, 1, 2]
    assert all(window["comparable"] is True for window in windows)
    assert windows[0]["n_frames"] == 10 and windows[0]["n_judged"] == 8


def test_r174_incomparable_level_is_skipped_and_ladder_continues(tmp_path, monkeypatch):
    """d3) R174 验收三：第 0 档仅 6 帧可判（且那 6 帧 per 全 1.0——当成可比档即判失效）
    → 该档 judge_window 事件 comparable=False、failed 不被该档触发、阶梯继续到后面
    的档；第 1 档 10 帧全可判且 PER 超阈 → 照常判失效。
    R200（演进轮⑭ B101，2026-11-25 如实改写）：阶梯不再失效即停——第 1 档判据触发后
    照常走完第 2 档（10 帧全可判、同样超阈），steps_executed＝计划档数 3、每档发射 3 次；
    stopped_at 与失效电平条目仍取首个触发档（step 1）、failure_level 事件仍只一条；
    comparable_levels=2（第 1、2 档可比）。"""
    frames = _level_frames(1.0, 6) + _level_frames(1.0, _MIN_SAMPLES)
    frames += _level_frames(1.0, _MIN_SAMPLES)  # 第 2 档：R200 起照常被征询
    ctx = _link_ctx(tmp_path)
    backend = ctx["backend"]
    _stub_baseline(
        monkeypatch, [_kpi_row(seq, 0.0, 10, 0) for seq in range(_MIN_SAMPLES)]
    )
    _stub_judge_source(monkeypatch, frames)

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "failed"
    assert result["stopped_at"] == 1
    assert result["steps_executed"] == 3  # R200：判据触发后继续扫描到计划末档
    assert result["levels_scanned"] == 3 and result["stopped_early"] is False
    assert result["comparable_levels"] == 2
    assert [entry["step"] for entry in result["failure_levels"]] == [1]  # 只记首个触发档
    assert backend.start_tx_calls == 3
    events = _read_events(tmp_path)
    assert [event["step"] for event in events if event["type"] == "power_step"] == [0, 1, 2]
    assert [event["step"] for event in events if event["type"] == "failure_level"] == [1]
    ladder_stop = [event for event in events if event["type"] == "ladder_stop"][0]
    assert ladder_stop["reason"] == "failure" and ladder_stop["stopped_at"] == 1
    assert ladder_stop["steps_executed"] == 3  # ladder_stop 在末档之后
    assert [event["type"] for event in events][-2:] == ["failure_level", "protocol_stop"]
    assert events[-1]["status"] == "failed" and events[-1]["stopped_at"] == 1
    assert events[-1]["steps_executed"] == 3
    windows = [event for event in events if event["type"] == "judge_window"]
    assert [window["level_index"] for window in windows] == [None, 0, 1, 2]
    assert windows[1]["n_frames"] == _MIN_SAMPLES and windows[1]["n_judged"] == 6
    assert windows[1]["comparable"] is False
    assert windows[1]["incomparable_reason"] == "insufficient_judged_frames"
    assert windows[2]["n_judged"] == _MIN_SAMPLES
    assert windows[2]["comparable"] is True
    assert windows[2]["incomparable_reason"] is None
    assert windows[2]["per_mean"] == 1.0
    # 第 2 档（R200 起被征询）：全可判、同样超阈——如实在盘，不改写已登记的首个触发档。
    assert windows[3]["n_frames"] == _MIN_SAMPLES
    assert windows[3]["n_judged"] == _MIN_SAMPLES
    assert windows[3]["comparable"] is True
    assert windows[3]["incomparable_reason"] is None
    assert windows[3]["per_mean"] == 1.0


def test_r174_run_without_comparable_levels_completes(tmp_path, monkeypatch):
    """d4) 整轮无可比档（三档都只有 6 帧可判，可判帧 per 全 1.0）→ status=completed、
    comparable_levels=0、无 failure_level 事件、失效电平表为空、三档都走到。"""
    frames = _level_frames(1.0, 6) * _LEVELS
    ctx = _link_ctx(tmp_path)
    backend = ctx["backend"]
    _stub_baseline(
        monkeypatch, [_kpi_row(seq, 0.0, 10, 0) for seq in range(_MIN_SAMPLES)]
    )
    _stub_judge_source(monkeypatch, frames)

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed"
    assert result["comparable_levels"] == 0
    assert result["failure_levels"] == [] and result["stopped_at"] is None
    assert result["steps_executed"] == _LEVELS
    assert backend.start_tx_calls == _LEVELS
    events = _read_events(tmp_path)
    assert "failure_level" not in [event["type"] for event in events]
    assert events[-1]["type"] == "protocol_stop" and events[-1]["status"] == "completed"
    windows = [
        event
        for event in events
        if event["type"] == "judge_window" and event["level_index"] is not None
    ]
    assert [window["level_index"] for window in windows] == [0, 1, 2]
    assert all(
        window["comparable"] is False
        and window["incomparable_reason"] == "insufficient_judged_frames"
        for window in windows
    )


def test_r174_baseline_rows_parse_frame_deltas(tmp_path):
    """d5) _baseline_rows 直测：12 列 kpi.csv——负增量（-2）、带空格的整数（" 3 "）、
    带正号（+5）落值；纯空格、非整数（3.5／1e3／3.0）与 int() 会放宽接受的写法（1_0、
    全角数字）归 None（只认 ASCII 数字，可带首尾空白与正负号——B99 批间门处置）；第 12
    列 exposed（"1"／"0"／其他）回读为 True／False／None（B99 批间门处置·对抗 I-1）；
    既有三键（judge_per／rssi_dbm／source）取值不变。8 列旧文件（无末尾四列）→
    新四键都是 None。"""
    with open(
        os.path.join(str(tmp_path), "kpi.csv"), "w", newline="", encoding="utf-8"
    ) as handle:
        handle.write(_KPI_HEADER + "\n")
        handle.write("1.0,nrf24,nrf24,0.0,0.0,,0,,10,0,,0\n")
        handle.write("2.0,nrf24,nrf24,0.1,0.1,,0,no_delta,-2, 3 ,+5,1\n")
        handle.write("3.0,esp32,esp32,0.2,0.2,-55,0,,3.5, ,1e3,\n")
        handle.write("4.0,nrf24,nrf24,0.0,0.0,,0,,1_0,３,3.0,x\n")
    rows = _baseline_rows(str(tmp_path))

    assert rows == [
        {
            "judge_per": 0.0,
            "rssi_dbm": None,
            "source": "nrf24",
            "sent_delta": 10,
            "lost_delta": 0,
            "err_delta": None,
            "exposed": False,
        },
        {
            "judge_per": 0.1,
            "rssi_dbm": None,
            "source": "nrf24",
            "sent_delta": -2,
            "lost_delta": 3,
            "err_delta": 5,
            "exposed": True,
        },
        {
            "judge_per": 0.2,
            "rssi_dbm": -55.0,
            "source": "esp32",
            "sent_delta": None,
            "lost_delta": None,
            "err_delta": None,
            "exposed": None,
        },
        {
            "judge_per": 0.0,
            "rssi_dbm": None,
            "source": "nrf24",
            "sent_delta": None,
            "lost_delta": None,
            "err_delta": None,
            "exposed": None,
        },
    ]

    legacy = tmp_path / "legacy"
    legacy.mkdir()
    with open(
        os.path.join(str(legacy), "kpi.csv"), "w", newline="", encoding="utf-8"
    ) as handle:
        handle.write(
            "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note\n"
        )
        handle.write("1.0,esp32,esp32,0.0,0.0,-55,0,\n")
        handle.write("2.0,nrf24,nrf24,,,-60,,no_delta\n")
    assert _baseline_rows(str(legacy)) == [
        {
            "judge_per": 0.0,
            "rssi_dbm": -55.0,
            "source": "esp32",
            "sent_delta": None,
            "lost_delta": None,
            "err_delta": None,
            "exposed": None,
        },
        {
            "judge_per": None,
            "rssi_dbm": -60.0,
            "source": "nrf24",
            "sent_delta": None,
            "lost_delta": None,
            "err_delta": None,
            "exposed": None,
        },
    ]

def test_r174_sim_run_adds_judge_window_events_with_sample_basis(tmp_path):
    """d6) sim 路径读数不变：既有判读（completed、三档走完、未失效、基线样本数口径）
    照旧；events 里新增基线一条＋每档一条 judge_window（样本数口径：ci_basis=
    frames、comparable=True、n_sent 与 n_lost 为 None）；结果字典多了
    comparable_levels（＝档数）。"""
    backend = _FakeJamBackend()

    result = execute_gb42590_protocol(_sim_ctx(tmp_path, backend, n_events=3))

    assert result["status"] == "completed"
    assert result["failure_levels"] == [] and result["stopped_at"] is None
    assert result["steps_executed"] == _LEVELS
    assert set(result) == _RESULT_KEYS
    assert result["comparable_levels"] == _LEVELS
    assert result["baseline"]["passed"] is True
    assert result["baseline"]["window_basis"] == "samples"
    assert backend.start_tx_calls == _LEVELS
    events = _read_events(tmp_path)
    assert [event["type"] for event in events] == _SIM_RUN_TYPES
    windows = [event for event in events if event["type"] == "judge_window"]
    assert [window["level_index"] for window in windows] == [None, 0, 1, 2]
    assert [window["level_db"] for window in windows] == [None, -25.0, -20.0, -15.0]
    for window in windows:
        assert window["n_frames"] == _MIN_SAMPLES
        assert window["n_judged"] == _MIN_SAMPLES
        assert window["ci_basis"] == "frames"
        assert window["comparable"] is True
        assert window["incomparable_reason"] is None
        assert window["n_sent"] is None and window["n_lost"] is None
    assert windows[0]["per_mean"] == 0.0
    assert windows[0]["tx_start_ts"] is None  # 基线段不发射
    assert all(
        window["tx_start_ts"] is not None and window["tx_stop_ts"] is not None
        for window in windows[1:]
    )  # 各档：事件落在该档突发闭合之后


# ---------------------------------------------------------------------------
# B99 批间门处置补例（2026-11-25）：判据 PER 取精确均值／基线事件暴露帧数／门槛接线值／
# 启动失败也留事件／基线事件可比性／畸形配置早拒
# ---------------------------------------------------------------------------
def _ratio_frames(per_values: list) -> list[dict]:
    """一档的真串口链判据帧：per_values 逐帧给 per_raw（None＝不可判帧）；发包 100。"""
    frames = []
    for seq, per in enumerate(per_values):
        if per is None:
            frames.append(_link_sample(None, seq))
        else:
            frames.append(_link_sample(per, seq, sent=100, lost=int(round(100 * per))))
    return frames


@pytest.mark.parametrize(
    "per_values, failed",
    [
        ([0.06] * 10, False),  # 旧口径：比值和 0.6 取整成 1 → per=10% 而判失效
        ([0.04] * 10, False),  # 旧口径：0.4 取整成 0 → 事件均值落在自身区间外
        ([0.09] * 8 + [None] * 2, False),  # 旧口径：round(0.72)=1、per=1/8=12.5% 判失效
        ([0.099] * 10, False),  # 旧口径：round(0.99)=1 → 10% 判失效
        ([0.10] * 10, True),  # 恰等判失效（≥ 口径不变）
        ([0.11] * 10, True),
        ([0.02] * 9 + [1.0], True),  # 均值 0.118
    ],
    ids=["06", "04", "09x8+2", "099", "10", "11", "mixed"],
)
def test_r174_ratio_window_judge_uses_exact_mean(tmp_path, per_values, failed):
    """c9) B99 批间门处置·对抗 I-2：真串口链窗（比值路）的判据 PER 取可判帧比值的精确
    均值——判据阈值 10% 按字面生效；事件 per_mean 与判定同值；失效登记里的 per_result
    记 judge_basis=mean_of_frame_ratios、计数两键不再用（n_error=None、n_total=可判帧数）。"""
    judged = [per for per in per_values if per is not None]
    mean = math.fsum(judged) / len(judged)
    state = _state(
        _ratio_frames(per_values), run_dir=str(tmp_path), min_judged=_MIN_JUDGED
    )
    state["comparable_levels"] = 0

    verdict = _make_failure_cb(state)(_RECORD)

    assert verdict["comparable"] is True
    assert verdict["failed"] is failed
    assert state["comparable_levels"] == 1
    event = _read_events(tmp_path)[0]
    assert event["per_mean"] == pytest.approx(mean)
    if failed:
        per_result = state["failure"]["per_result"]
        assert per_result["per"] == pytest.approx(mean)
        assert per_result["judge_basis"] == "mean_of_frame_ratios"
        assert per_result["n_error"] is None
        assert per_result["n_total"] == len(judged)
    else:
        assert state["failure"] is None


def test_r174_count_path_judge_unchanged_for_sim_samples(tmp_path):
    """c10) 计数路（sim：样本带 sent／err 整数计数）不走精确均值改写：per 仍＝Σerr／Σsent、
    per_result 无 judge_basis 键（sim 读数零变）。10 个样本各发 10、其中 5 个错 1 → 5/100。"""
    samples = [_sim_sample(0.1, sent=10, err=1) for _ in range(5)]
    samples += [_sim_sample(0.0, sent=10, err=0) for _ in range(5)]
    state = _state(samples, run_dir=str(tmp_path))
    state["source"] = "sim"

    verdict = _make_failure_cb(state)(_RECORD)

    assert verdict["failed"] is False and verdict["comparable"] is True
    assert state["failure"] is None
    event = _read_events(tmp_path)[0]
    assert event["per_mean"] == pytest.approx(0.05)


def test_r174_window_mode_baseline_event_reports_zero_exposed_frames(tmp_path, monkeypatch):
    """d7) B99 批间门处置·对抗 I-1：window 模式下基线段不发射——基线 judge_window 事件的
    exposed_frames 必须为 0（此前按模式兜底报成 n_frames）；各档事件在 sim／无帧到达时刻
    的帧上仍为 exposed_frames == n_frames（R173 ② 在 sim 上的读数）。"""
    scenario = _scenario(emission_span="window", dwell_s=5.0)
    ctx = _link_ctx(tmp_path, scenario=scenario)
    baseline_rows = [_kpi_row(seq, 0.0, 10, 0) for seq in range(_MIN_SAMPLES)]
    _stub_baseline(monkeypatch, baseline_rows)
    _stub_judge_source(
        monkeypatch,
        [_link_sample(0.0, seq) for _ in range(_LEVELS) for seq in range(_MIN_SAMPLES)],
    )

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed"
    windows = [event for event in _read_events(tmp_path) if event["type"] == "judge_window"]
    assert [window["level_index"] for window in windows] == [None, 0, 1, 2]
    baseline_window = windows[0]
    assert baseline_window["n_frames"] == _MIN_SAMPLES
    assert baseline_window["exposed_frames"] == 0
    assert baseline_window["tx_start_ts"] is None and baseline_window["tx_stop_ts"] is None
    for window in windows[1:]:
        assert window["exposed_frames"] == window["n_frames"] == _MIN_SAMPLES


def test_r174_level_gate_is_eighty_percent_of_judge_min_samples(tmp_path, monkeypatch):
    """d8) B99 批间门处置·对抗 I-4：协议侧各档门槛的接线值 ceil(0.8×judge_min_samples) 钉住
    ——judge_min_samples=20 → 门槛 16：第 0 档 15 帧可判（全 1.0）不可比、阶梯继续；
    第 1 档 16 帧可判（全 1.0）即 Comparable、照常判失效。比例改成 1.0（门槛 20：第 1 档
    也不可比）或 0.7（门槛 14：第 0 档就判失效）本例必红。
    R200（演进轮⑭ B101，2026-11-25 如实改写）：第 1 档判据触发后阶梯继续到第 2 档——帧源
    只给了两档，第 2 档 n_judged=0、不可比（期望序列如实加长）；stopped_at 与 failure_level
    仍只取首个触发档（step 1）。"""
    frames = _ratio_frames([1.0] * 15 + [None] * 5) + _ratio_frames([1.0] * 16 + [None] * 4)
    scenario = _scenario(judge_min_samples=20)
    ctx = _link_ctx(tmp_path, scenario=scenario)
    _stub_baseline(monkeypatch, [_kpi_row(seq, 0.0, 10, 0) for seq in range(_MIN_SAMPLES)])
    _stub_judge_source(monkeypatch, frames)

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "failed" and result["stopped_at"] == 1
    assert result["comparable_levels"] == 1
    assert result["steps_executed"] == result["levels_scanned"] == _LEVELS  # R200：走到末档
    assert result["stopped_early"] is False
    assert [entry["step"] for entry in result["failure_levels"]] == [1]
    windows = [event for event in _read_events(tmp_path) if event["type"] == "judge_window"]
    assert [(window["level_index"], window["n_judged"]) for window in windows[1:]] == [
        (0, 15),
        (1, 16),
        (2, 0),  # R200：帧源耗尽的档 n_judged=0、不可比
    ]
    assert windows[1]["comparable"] is False
    assert windows[2]["comparable"] is True
    assert windows[3]["comparable"] is False
    assert windows[3]["incomparable_reason"] == "insufficient_judged_frames"


@pytest.mark.parametrize("n_judged, passed", [(4, True), (3, False)], ids=["4of5", "3of5"])
def test_r174_baseline_gate_follows_non_default_min_frames(tmp_path, monkeypatch, n_judged, passed):
    """d9) B99 批间门处置（三轴 M6）：非缺省 min_frames=5 → 缺省门槛 ceil(0.8×5)=4——
    基线 5 帧里 4 帧可判放行、3 帧可判拒收（insufficient_baseline_judged）；基线
    judge_window 事件的可比性与之一致（两处门槛算式同值的跨模块对照）。"""
    scenario = _scenario(baseline={"min_frames": 5})
    ctx = _link_ctx(tmp_path, scenario=scenario)
    # DUT 源是打桩的静态源（不是真实串口）：声明为注入源（lines），R181 的链路连通等待不适用——流程与 R181
    # 之前一致（演进轮⑭ B101 第二波，2026-11-25 如实处置）。
    ctx["dut"]["serial_config"] = {"source": "lines"}
    _stub_baseline(
        monkeypatch,
        [_kpi_row(seq, 0.0, 10, 0) for seq in range(n_judged)]
        + [_kpi_row(seq, None) for seq in range(n_judged, 5)],
    )
    _stub_judge_source(
        monkeypatch, [_link_sample(0.0, seq) for _ in range(_LEVELS) for seq in range(_MIN_SAMPLES)]
    )

    result = execute_gb42590_protocol(ctx)

    assert result["baseline"]["passed"] is passed
    assert result["baseline"]["stop_reason"] == (
        None if passed else "insufficient_baseline_judged"
    )
    baseline_window = _read_events(tmp_path)[2]
    assert baseline_window["type"] == "judge_window"
    assert baseline_window["n_frames"] == 5 and baseline_window["n_judged"] == n_judged
    assert baseline_window["comparable"] is passed


def test_r174_tx_thread_start_failure_records_incomparable_judge_window(tmp_path, monkeypatch):
    """d10) B99 批间门处置·对抗 M-1：window 模式下发射线程启动失败（BackendError
    reason=tx_thread_start_failed）——该档也留一条 judge_window 事件（R173“该档
    judge_window.comparable=false”：空窗、comparable=False、原因码 tx_start_failed、档信息
    取阶梯计划同序号的档），随后原异常照常上抛、protocol_stop(aborted) 在盘。"""
    scenario = _scenario(emission_span="window", dwell_s=5.0)
    ctx = _link_ctx(tmp_path, scenario=scenario)
    _stub_baseline(monkeypatch, [_kpi_row(seq, 0.0, 10, 0) for seq in range(_MIN_SAMPLES)])
    _stub_judge_source(monkeypatch, [_link_sample(0.0, seq) for seq in range(30)])

    def _start_failure(*args, **kwargs):
        error = BackendError("发射线程启动失败: tx_thread_start_failed")
        error.reason = "tx_thread_start_failed"
        raise error

    monkeypatch.setattr(protocol_module, "start_level_emission", _start_failure)

    with pytest.raises(BackendError):
        execute_gb42590_protocol(ctx)

    events = _read_events(tmp_path)
    assert events[-1]["type"] == "protocol_stop" and events[-1]["status"] == "aborted"
    windows = [event for event in events if event["type"] == "judge_window"]
    assert len(windows) == 2
    failed_window = windows[1]
    assert failed_window["level_index"] == 0 and failed_window["level_db"] == -25.0
    assert failed_window["n_frames"] == 0 and failed_window["n_judged"] == 0
    assert failed_window["comparable"] is False
    assert failed_window["incomparable_reason"] == "tx_start_failed"


def test_r174_baseline_insufficient_frames_marks_baseline_event_incomparable(tmp_path, monkeypatch):
    """d11) B99 批间门处置·对抗 M-2：基线 9 帧全可判——基线因帧数不足拒收（既有
    insufficient_baseline_frames），基线 judge_window 事件随之不可比（原因码按窗口径映射为
    insufficient_judged_frames；此前事件记 comparable=True，与基线结论并读易误）。"""
    ctx = _link_ctx(tmp_path)
    # DUT 源是打桩的静态源（不是真实串口）：声明为注入源（lines），R181 的链路连通等待不适用——流程与 R181
    # 之前一致（演进轮⑭ B101 第二波，2026-11-25 如实处置）。
    ctx["dut"]["serial_config"] = {"source": "lines"}
    _stub_baseline(monkeypatch, [_kpi_row(seq, 0.0, 10, 0) for seq in range(9)])

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "baseline_rejected"
    assert result["baseline"]["stop_reason"] == "insufficient_baseline_frames"
    baseline_window = _read_events(tmp_path)[2]
    assert baseline_window["n_frames"] == 9 and baseline_window["n_judged"] == 9
    assert baseline_window["comparable"] is False
    assert baseline_window["incomparable_reason"] == "insufficient_judged_frames"


def test_r174_negative_min_frames_rejected_before_any_event(tmp_path, monkeypatch):
    """d12) B99 批间门处置·对抗 M-3：真串口链下 baseline.min_frames 为负（畸形配置）——
    在任何事件落盘之前即被拒（ValueError）：改前静默放行，本批初版则是在落完
    protocol_start／baseline 两条事件后才抛、事件留半截。"""
    scenario = _scenario(baseline={"min_frames": -4})
    ctx = _link_ctx(tmp_path, scenario=scenario)
    _stub_baseline(monkeypatch, [_kpi_row(seq, 0.0, 10, 0) for seq in range(_MIN_SAMPLES)])

    with pytest.raises(ValueError):
        execute_gb42590_protocol(ctx)

    assert not os.path.exists(os.path.join(str(tmp_path), "events.jsonl"))
