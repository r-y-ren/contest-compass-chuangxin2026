"""record_run_streams 的 R188、R189 facts 接线对抗用例（演进轮⑭ B109）。

全假采集（监测路假后端照 test_record_run_streams.FakeMonitorBackend 的契约；DUT 路走
sim 事件流——不碰串口驱动）。打桩 write_sigmf_recording 截获录制 ctx：facts 是同一对象，
采集收束后读到的即终态；随后转交真实实现照常落盘，便于核对 meta。

口径：
- 真机（facts['backend'] == "b210"）录音才写 facts['window']（既有 dict 形状
  {"start_ts","end_ts"}，主机单调毫秒）：进入录制分支前记起点（终点先等于起点——写入层
  前置干跑据此建 captures），采集收束处把终点补成采集结束时刻；
- sim／replay 录音 facts['window'] 保持 None（R188"sim 录音 meta 与改前逐字相同"）；
- 调用方在 ctx 里自带 facts 的既有路径不动（不替它写窗口、不替它补键）；
- facts 另带 emission_spans／judge_windows（取自 events.jsonl 里带档序号的 judge_window
  事件）与 kpi_source（场景 dut.source；场景没声明时回填本函数校验过的
  ctx['dut']['source']——被测源经 ctx 直给的 run 才带得上正确来源）。
"""
from __future__ import annotations

import json
import time

import pytest

import src.record_run_streams.record_run_streams as rrs
from src.record_run_streams.record_run_streams import record_run_streams
from src.write_sigmf_recording.annotate_truth_labels import annotate_truth_labels
from src.write_sigmf_recording.write_sigmf_recording import write_sigmf_recording

_WINDOW_KEYS = {"start_ts", "end_ts"}
_B210 = {"backend": "b210", "decision": "explicit"}
_SIM = {"backend": "SimBackend", "decision": "explicit"}


class _FakeMonitorBackend:
    """监测路假后端：一次性块列表；read_samples 返回 list[块 dict]、无数据恒 []
    （与 SimBackend/B210Backend 同构）；on_read 在每次读块时回调（记读块时刻）。"""

    def __init__(self, blocks, on_read=None):
        self._blocks = list(blocks)
        self._on_read = on_read
        self.read_calls = 0

    def read_samples(self, max_blocks: int = 1):
        self.read_calls += 1
        if self._on_read is not None:
            self._on_read(self)
        if self._blocks:
            return [self._blocks.pop(0)]
        return []

    def stop_tx(self):
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        return {"status": "stopped"}


def _iq_block(ts, n=8, seed=0):
    """监测原始 IQ 块：n 个复样本 + 块时间戳 ts（ms）。"""
    return {
        "samples": [complex(seed + 0.1 * i, -0.05 * i) for i in range(n)],
        "ts": float(ts),
    }


def _ctx(run_dir, backend, selection, facts=None):
    """录制用 ctx（record=True）：场景带 fs；DUT 路为 sim 事件流（2 事件 × 1 样本）。"""
    ctx = {
        "run_dir": str(run_dir),
        "backend": backend,
        "scenario": {
            "style": "noise",
            "freq_hz": 2.42e9,
            "fs": 1e6,
            "signal_power_db": -20.0,
        },
        "dut": {"source": "sim", "samples_per_event": 1},
        "monitor": {"target_band": (2400.0, 2440.0), "nfft": 64, "max_bins": 4},
        "record": True,
        "sim_events": [{"type": "power_step", "jsr_db": 6.0, "ts": i} for i in range(2)],
        "selection": selection,
    }
    if facts is not None:
        ctx["facts"] = facts
    return ctx


def _write_events(run_dir, events):
    """调用前预写 run 目录的 events.jsonl。"""
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
    )


def _load_meta(result) -> dict:
    return _read_json(result["recording"]["meta_path"])


def _read_json(path) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _without_window_start(capture: dict) -> dict:
    """captures 段去掉 jam:window_start_ts（对照时它本就该不同）。"""
    return {key: value for key, value in capture.items() if key != "jam:window_start_ts"}


@pytest.fixture
def recorder_calls(monkeypatch):
    """打桩 write_sigmf_recording：截获录制 ctx 后转交真实实现（照常落盘）。"""
    real = rrs.write_sigmf_recording
    calls = []

    def spy(iq_stream, record_ctx):
        calls.append(record_ctx)
        return real(iq_stream, record_ctx)

    monkeypatch.setattr(rrs, "write_sigmf_recording", spy)
    return calls


# ---------------------------------------------------------------------------
# ① 真机（b210）录音：facts['window'] 是实际采集起止的主机单调毫秒
# ---------------------------------------------------------------------------
def test_r188_b210_recording_window_brackets_actual_acquisition(
    tmp_path, recorder_calls
):
    """window 恰 start_ts/end_ts 两键、皆 float；起点取在进入录制分支处（不晚于首次
    读块）、终点取在采集收束处（不早于末次读块），整体落在调用前后取的单调毫秒之间；
    captures 的 jam:window_start_ts 即该起点（同一次取值）。"""
    read_stamps = []
    backend = _FakeMonitorBackend(
        [_iq_block(60.0), _iq_block(160.0, seed=1)],
        on_read=lambda _backend: read_stamps.append(time.monotonic() * 1000.0),
    )
    ctx = _ctx(tmp_path, backend, _B210)

    before = time.monotonic() * 1000.0
    result = record_run_streams(ctx)
    after = time.monotonic() * 1000.0

    assert len(recorder_calls) == 1
    window = recorder_calls[0]["facts"]["window"]
    assert set(window) == _WINDOW_KEYS
    assert type(window["start_ts"]) is float and type(window["end_ts"]) is float
    assert before <= window["start_ts"] <= read_stamps[0]
    assert read_stamps[-1] <= window["end_ts"] <= after
    assert window["end_ts"] >= window["start_ts"]
    assert _load_meta(result)["captures"][0]["jam:window_start_ts"] == window["start_ts"]


def test_r188_b210_facts_carry_prewritten_leveled_judge_window(tmp_path, recorder_calls):
    """调用前预写一条带档序号的 judge_window（外加一条基线窗）：facts 的
    emission_spans／judge_windows 取得到它、基线窗不进；kpi_source 取场景 dut.source。"""
    _write_events(
        tmp_path,
        [
            {"type": "power_step", "step": 1, "target_db": -10.0, "ts": 90.0},
            {
                "type": "judge_window",
                "level_index": 1,
                "tx_start_ts": 80.0,
                "tx_stop_ts": 88.0,
                "per_mean": 0.5,
            },
            {
                "type": "judge_window",
                "level_index": None,
                "tx_start_ts": 1.0,
                "tx_stop_ts": 2.0,
            },
        ],
    )
    ctx = _ctx(tmp_path, _FakeMonitorBackend([_iq_block(60.0)]), _B210)
    ctx["scenario"]["dut"] = {"source": "nrf24"}
    record_run_streams(ctx)

    facts = recorder_calls[0]["facts"]
    assert facts["emission_spans"] == {1: {"tx_start_ts": 80.0, "tx_stop_ts": 88.0}}
    assert facts["judge_windows"] == [
        {
            "type": "judge_window",
            "level_index": 1,
            "tx_start_ts": 80.0,
            "tx_stop_ts": 88.0,
            "per_mean": 0.5,
        }
    ]
    assert facts["kpi_source"] == "nrf24"


# ---------------------------------------------------------------------------
# ② sim（非 b210）录音：window 保持 None，captures 的 jam:window_start_ts 仍为 None
# ---------------------------------------------------------------------------
def test_r188_non_b210_recording_keeps_window_none(tmp_path, recorder_calls):
    ctx = _ctx(tmp_path, _FakeMonitorBackend([_iq_block(60.0), _iq_block(160.0)]), _SIM)
    result = record_run_streams(ctx)

    facts = recorder_calls[0]["facts"]
    assert facts["backend"] == "SimBackend"
    assert facts["window"] is None
    # 新三键在位（无带档序号的 judge_window → 空；场景无 dut → kpi_source 回填 ctx 给的 sim）
    assert facts["emission_spans"] == {}
    assert facts["judge_windows"] == []
    assert facts["kpi_source"] == "sim"
    assert _load_meta(result)["captures"][0]["jam:window_start_ts"] is None


# ---------------------------------------------------------------------------
# ③ 两段式不改落盘标注：同一段假块，b210（写窗）与 sim（不写窗）的 annotations 逐字相同
# ---------------------------------------------------------------------------
def test_r188_same_blocks_b210_and_sim_annotations_identical(tmp_path, recorder_calls):
    """b210 路径写入层前置干跑见到的是 end_ts == start_ts 的窗，各档标注初值因此与
    sim 路径不同（ts 晚于录制起点的那档初值为非零起点），但收尾按实际块窗回填重算
    ——落盘 meta 的 annotations 逐字相同，global 除 jam:backend 外相同，captures 只有
    jam:window_start_ts 不同。"""
    events = [
        {"type": "power_step", "step": 0, "target_db": -5.0, "ts": 90.0},
        {"type": "power_step", "step": 1, "target_db": -1.0, "ts": 130.0},
        {
            "type": "power_step",
            "step": 2,
            "target_db": 0.0,
            # ts 晚于录制起点（主机单调毫秒域）：干跑初值因此成为非零起点
            "ts": (time.monotonic() + 60.0) * 1000.0,
        },
    ]
    metas = {}
    windows = {}
    for label, selection in (("b210", _B210), ("sim", _SIM)):
        run_dir = tmp_path / label
        run_dir.mkdir()
        _write_events(run_dir, events)
        backend = _FakeMonitorBackend([_iq_block(60.0), _iq_block(160.0, seed=1)])
        ctx = _ctx(run_dir, backend, selection)
        ctx["scenario"]["run_id"] = "same-run"  # 两路径同名（否则 run_id 兜底取目录名）
        result = record_run_streams(ctx)
        metas[label] = _load_meta(result)
        windows[label] = recorder_calls[-1]["facts"]["window"]

    assert windows["b210"] is not None and windows["sim"] is None
    assert metas["b210"]["annotations"] == metas["sim"]["annotations"]
    # 前两档按既有线性口径落在 [5, 11]；晚于块窗的第三档定位到窗口末（16＝实写样本数）
    # ——若干跑初值（非零起点）泄漏进终值，这里就不会是这个数。
    assert [
        (a["core:sample_start"], a["core:sample_count"]) for a in metas["b210"]["annotations"]
    ] == [(5, 6), (11, 5), (16, 0)]
    global_b210 = {k: v for k, v in metas["b210"]["global"].items() if k != "jam:backend"}
    global_sim = {k: v for k, v in metas["sim"]["global"].items() if k != "jam:backend"}
    assert global_b210 == global_sim
    assert metas["b210"]["captures"][0]["jam:window_start_ts"] == windows["b210"]["start_ts"]
    assert metas["sim"]["captures"][0]["jam:window_start_ts"] is None
    assert [_without_window_start(c) for c in metas["b210"]["captures"]] == [
        _without_window_start(c) for c in metas["sim"]["captures"]
    ]


def test_r188_start_equals_end_window_only_reaches_captures_window_start_ts(tmp_path):
    """不经 record_run_streams：同一段假块分别以"start_ts == end_ts 的窗"和"完全不写
    window"喂 write_sigmf_recording——落盘 annotations 与 global 逐字相同，只有 captures
    的 jam:window_start_ts 不同（干跑初值"非零起点＋0 计数"确实存在且不同于终值，
    但不进落盘 meta）。"""
    window = {"start_ts": 10.0, "end_ts": 10.0}

    def _facts(with_window):
        facts = {
            "style": "tone",
            "backend": "b210",
            "freq_hz": 2.42e9,
            "sample_rate": 1e6,
            "run_id": "two-stage",
            "power_steps": [
                {"step": 0, "target_db": -5.0, "ts": 90.0},
                {"step": 1, "target_db": -1.0, "ts": 130.0},
            ],
        }
        if with_window:
            facts["window"] = dict(window)
        return facts

    # 干跑初值（annotate_truth_labels 的口径）：档 ts 相对窗口起点 80／120 ms，在
    # fs=1e6 下即 80000／120000 个样本；窗长 0。
    dry = annotate_truth_labels(_facts(True))["annotations"]
    assert [(a["core:sample_start"], a["core:sample_count"]) for a in dry] == [
        (80000, 0),
        (120000, 0),
    ]

    outputs = {}
    for label, with_window in (("with", True), ("without", False)):
        run_dir = tmp_path / label
        run_dir.mkdir()
        outputs[label] = write_sigmf_recording(
            iter([_iq_block(60.0), _iq_block(160.0, seed=1)]),
            {"run_dir": str(run_dir), "facts": _facts(with_window)},
        )
    with_meta = _read_json(outputs["with"]["meta_path"])
    without_meta = _read_json(outputs["without"]["meta_path"])

    # 终值按实际块窗 60..160 ms 回填（既有真值），两条路径相同且都不是干跑初值。
    expected_spans = [(5, 6), (11, 5)]
    for meta in (with_meta, without_meta):
        assert [
            (a["core:sample_start"], a["core:sample_count"]) for a in meta["annotations"]
        ] == expected_spans
    assert with_meta["annotations"] == without_meta["annotations"]
    assert with_meta["global"] == without_meta["global"]
    assert with_meta["captures"][0]["jam:window_start_ts"] == window["start_ts"]
    assert without_meta["captures"][0]["jam:window_start_ts"] is None
    assert with_meta["captures"][0].pop("jam:window_start_ts") is not None
    assert without_meta["captures"][0].pop("jam:window_start_ts") is None
    assert with_meta == without_meta


# ---------------------------------------------------------------------------
# ④ 调用方自带 facts：既有路径不动（即便是 b210、即便缺新键）
# ---------------------------------------------------------------------------
def test_r188_explicit_facts_left_untouched_even_for_b210(tmp_path, recorder_calls):
    facts = {
        "style": "noise",
        "backend": "b210",
        "freq_hz": 2.42e9,
        "sample_rate": 1e6,
        "run_id": "explicit-b210",
    }
    pristine = dict(facts)
    ctx = _ctx(tmp_path, _FakeMonitorBackend([_iq_block(60.0)]), _B210, facts=facts)
    result = record_run_streams(ctx)

    assert recorder_calls[0]["facts"] is facts
    assert facts == pristine  # 不写 window、不补新键（kpi_source 也不回填）
    assert _load_meta(result)["captures"][0]["jam:window_start_ts"] is None


# ---------------------------------------------------------------------------
# ⑤ kpi_source 回填（R189）：场景不带 dut、被测源经 ctx['dut'] 直给
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("source", ["sim", "nrf24"])
def test_r189_kpi_source_backfilled_from_ctx_when_scenario_has_no_dut(
    tmp_path, recorder_calls, monkeypatch, source
):
    """场景不带 dut → facts['kpi_source'] 回填 ctx['dut']['source']（声明 backend 为
    b210）。nrf24 一档把 drive_nrf24_link 打成假件：直接产一条 nrf24 形状的原始样本
    （只带 per_raw），不碰串口驱动——证明回填的是 ctx 给的源名而不是常量。"""

    def _fake_nrf24_driver(serial_config, ctx):
        return iter([{"per_raw": 0.0}])

    if source == "nrf24":
        monkeypatch.setattr(rrs, "drive_nrf24_link", _fake_nrf24_driver, raising=True)
    ctx = _ctx(tmp_path, _FakeMonitorBackend([_iq_block(60.0)]), _B210)
    ctx["dut"] = {"source": source, "serial_config": {"source": "serial"}}
    record_run_streams(ctx)

    facts = recorder_calls[0]["facts"]
    assert facts["kpi_source"] == source


def test_r189_scenario_declared_kpi_source_not_overridden(tmp_path, recorder_calls):
    """场景已声明 dut.source（build_recording_facts 取到、非 None）→ 不覆盖，即便它与
    ctx['dut']['source'] 不同。"""
    ctx = _ctx(tmp_path, _FakeMonitorBackend([_iq_block(60.0)]), _B210)
    ctx["scenario"]["dut"] = {"source": "esp32"}
    record_run_streams(ctx)  # ctx['dut']['source'] 为 "sim"

    assert recorder_calls[0]["facts"]["kpi_source"] == "esp32"
