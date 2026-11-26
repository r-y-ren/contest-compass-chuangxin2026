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
  ctx['dut']['source']——被测源经 ctx 直给的 run 才带得上正确来源）；
- 跨两路贯通：预写的事件（形状照真实 sim 运行落盘的 power_step／judge_window）经真实的
  record_run_streams 落到 .sigmf-meta 的 annotations——第 k 条的跨度＝发射区间×fs（相对
  首块到达时刻）、质量与占比来自落盘的 IQ、KPI 七键＝事件值；同一份事件另经
  build_recording_facts 直接喂 write_sigmf_recording，两式相同。
"""
from __future__ import annotations

import json
import time

import numpy as np
import pytest

import src.record_run_streams.record_run_streams as rrs
from src.record_run_streams.record_run_streams import record_run_streams
from src.shared.build_recording_facts import build_recording_facts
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


# ---------------------------------------------------------------------------
# ⑥ 跨两路贯通（R188＋R189）：预写的事件 → facts → 落盘的 annotations
# ---------------------------------------------------------------------------
#: 首块到达时刻（主机单调毫秒——真实 run 的 ts 是开机以来的大数，带小数毫秒）。
_ARRIVAL_T0 = 268_635_102.335
_RUN_FS = 1e6
_RUN_BLOCK_SAMPLES = 20_000  # 每块 20 ms，三块共 60 ms
_RUN_STRONG = 100.0 * 2 ** 0.5  # 强信号：噪声每样本功率约 2，高出 40 dB
_WALL = "2026-11-26T09:58:31.375"

#: 两档的发射区间（相对首块到达时刻的毫秒——带小数，跨度的起点与长度都要经 fs 取整）
#: 与 nrf24 的包级读数 (起始, 终止, n_sent, n_lost)；per_mean＝n_lost／n_sent（2/30、7/60，
#: 循环小数——四舍五入到任何有限位都会变，用来钉"照抄不四舍五入"）。
_RUN_LEVELS = [
    (5.2347, 15.4321, 30, 2),
    (25.1003, 35.9876, 60, 7),
]

#: KPI 七键（并入标注时的写入顺序）。
_KPI_KEYS = [
    "jam:kpi_source",
    "jam:per",
    "jam:n_judged",
    "jam:n_frames",
    "jam:n_sent",
    "jam:n_lost",
    "jam:comparable",
]


def _run_events(t0: float) -> list[dict]:
    """合成一次两档运行的事件流，形状照真实 sim 运行（b71_rec_tone，--backend sim）落盘的
    power_step（15 键）与 judge_window（14 键＋盖戳两键 ts／wallclock）：盖戳 ts 是主机单调
    毫秒的 int，发射起止与块 ts 同属一把钟。数值合成（nrf24 的包级读数）。"""
    events = [
        {
            "type": "protocol_start",
            "style": "noise",
            "victim_bw_hz": None,
            "jam_bw_hz": None,
            "link_power_db": -20.0,
            "n_samples": 500000,
            "ts": int(t0),
            "wallclock": _WALL,
        }
    ]
    for index, (start_ms, stop_ms, n_sent, n_lost) in enumerate(_RUN_LEVELS):
        level_db = -10.0 + 5.0 * index
        attenuation = 20.0 - 5.0 * index
        n_frames = 12 - 2 * index
        events.append(
            {
                "type": "power_step",
                "step": index,
                "dwell_s": 0.5,
                "coarse": "bypass",
                "coarse_db": 0.0,
                "fine_step_db": attenuation,
                "fine_actual_db": attenuation,
                "achieved_db": attenuation,
                "residual_db": 0.0,
                "fine_from": "nominal",
                "fixed_atten_db": 0.0,
                "target_db": level_db,
                "applied": "unknown_gain",
                "applied_via": "set_tx_gain",
                "ts": int(t0 + start_ms),
                "wallclock": _WALL,
            }
        )
        events.append(
            {
                "type": "judge_window",
                "level_index": index,
                "level_db": level_db,
                "n_frames": n_frames,
                "n_judged": 12 - 3 * index,
                "n_sent": n_sent,
                "n_lost": n_lost,
                "per_mean": n_lost / n_sent,
                "wilson95": [0.0, 0.1],
                "ci_basis": "packets",
                "comparable": True,
                "incomparable_reason": None,
                "tx_start_ts": t0 + start_ms,
                "tx_stop_ts": t0 + stop_ms,
                "exposed_frames": n_frames,
                "ts": int(t0 + stop_ms) + 1,
                "wallclock": _WALL,
            }
        )
    events.append(
        {
            "type": "ladder_stop",
            "reason": "truncated",
            "stopped_at": None,
            "steps_executed": len(_RUN_LEVELS),
            "stop_status": "stopped",
            "ts": int(t0 + 40),
            "wallclock": _WALL,
        }
    )
    return events


def _run_blocks(signal_levels=()) -> list[dict]:
    """三块假采集 IQ（各 20 ms，块 ts＝到达时刻 _ARRIVAL_T0＋20i ms）：复高斯噪声；
    signal_levels 里各档的发射区间对应的样本写成强信号。"""
    rng = np.random.default_rng(2026)
    iq = (
        rng.standard_normal(3 * _RUN_BLOCK_SAMPLES)
        + 1j * rng.standard_normal(3 * _RUN_BLOCK_SAMPLES)
    ).astype(np.complex64)
    for index, (start_ms, stop_ms, _n_sent, _n_lost) in enumerate(_RUN_LEVELS):
        if index in signal_levels:
            iq[round(start_ms * _RUN_FS / 1000):round(stop_ms * _RUN_FS / 1000)] = _RUN_STRONG
    return [
        {
            "samples": iq[k * _RUN_BLOCK_SAMPLES:(k + 1) * _RUN_BLOCK_SAMPLES],
            "ts": _ARRIVAL_T0 + 20.0 * k,
        }
        for k in range(3)
    ]


def _run_ctx(run_dir, blocks) -> dict:
    """录制用 ctx：selection 声明 b210（走发射区间）、场景声明 dut.source=nrf24（写 KPI 数值）；
    DUT 路仍是 sim 事件流（2 事件 × 1 样本）——不碰串口驱动。"""
    ctx = _ctx(run_dir, _FakeMonitorBackend(blocks), _B210)
    ctx["scenario"]["dut"] = {"source": "nrf24"}
    return ctx


def _assert_spans_and_kpi_follow_the_events(annotations: list, events: list, first_ts: float) -> None:
    """落盘的第 k 条标注：core:sample_start＝round((tx_start_ts − 首块到达时刻)×fs/1000)、
    core:sample_count＝round((tx_stop_ts − tx_start_ts)×fs/1000)；功率＝同号 power_step 的
    target_db；KPI 七键逐键等于同号 judge_window 事件的值（照抄不四舍五入），接在标注尾部。"""
    windows = {e["level_index"]: e for e in events if e["type"] == "judge_window"}
    steps = {e["step"]: e for e in events if e["type"] == "power_step"}
    assert sorted(windows) == sorted(steps) == list(range(len(annotations))) != []
    for level_index, window in windows.items():
        annotation = annotations[level_index]
        assert annotation["core:sample_start"] == round(
            (window["tx_start_ts"] - first_ts) * _RUN_FS / 1000
        )
        assert annotation["core:sample_count"] == round(
            (window["tx_stop_ts"] - window["tx_start_ts"]) * _RUN_FS / 1000
        )
        assert annotation["jam:power_db"] == steps[level_index]["target_db"]
        assert {key: annotation[key] for key in _KPI_KEYS} == {
            "jam:kpi_source": "nrf24",
            "jam:per": window["per_mean"],
            "jam:n_judged": window["n_judged"],
            "jam:n_frames": window["n_frames"],
            "jam:n_sent": window["n_sent"],
            "jam:n_lost": window["n_lost"],
            "jam:comparable": window["comparable"],
        }
        assert list(annotation)[-len(_KPI_KEYS):] == _KPI_KEYS


#: 手抄的跨度字面量（fs=1e6）：5.2347 ms→5235、10.1974 ms→10197；25.1003 ms→25100、
#: 10.8873 ms→10887。旧法由 power_step 的 ts 外推会得到 (4665, …)／(24665, …)——不同。
_HAND_SPANS = [(5235, 10197), (25100, 10887)]


def test_r188_r189_record_run_streams_writes_emission_spans_and_kpi(tmp_path, recorder_calls):
    """跨两路贯通（经真实的 record_run_streams，假采集三块、各带到达时刻）：调用前预写带档
    序号的 judge_window 与 power_step 事件，落盘的 annotations 第 k 条的跨度＝发射区间×fs
    （相对首块到达时刻——另与手抄字面量对照），KPI 七键＝事件值；质量与占比来自落盘的数据
    ——档 0 的跨度里有信号时 good／1.0、档 1 是噪声 low／0.0，全换成噪声后两档都是 low／0.0
    （跨度不变：跨度取自事件，占比量的是数据）。"""
    expected_quality = {
        (0,): [("good", 1.0), ("low", 0.0)],  # 只有档 0 的跨度里是强信号
        (): [("low", 0.0), ("low", 0.0)],  # 全噪声
    }
    events = _run_events(_ARRIVAL_T0)
    for label, signal_levels in (("signal", (0,)), ("noise", ())):
        run_dir = tmp_path / label
        run_dir.mkdir()
        _write_events(run_dir, events)
        blocks = _run_blocks(signal_levels)

        result = record_run_streams(_run_ctx(run_dir, blocks))

        assert result["recording"]["num_samples"] == 3 * _RUN_BLOCK_SAMPLES
        assert result["monitor_blocks"] == 3  # 录制分叉没有抢占监测路
        facts = recorder_calls[-1]["facts"]
        assert facts["backend"] == "b210" and facts["kpi_source"] == "nrf24"
        assert facts["emission_spans"] == {
            index: {"tx_start_ts": _ARRIVAL_T0 + start_ms, "tx_stop_ts": _ARRIVAL_T0 + stop_ms}
            for index, (start_ms, stop_ms, _n_sent, _n_lost) in enumerate(_RUN_LEVELS)
        }
        annotations = _load_meta(result)["annotations"]

        assert len(annotations) == len(_RUN_LEVELS)
        _assert_spans_and_kpi_follow_the_events(annotations, events, blocks[0]["ts"])
        assert [(a["core:sample_start"], a["core:sample_count"]) for a in annotations] == _HAND_SPANS
        assert [
            (a["jam:annotation_quality"], a["jam:energy_ratio"]) for a in annotations
        ] == expected_quality[signal_levels]
        assert all("jam:annotation_status" not in a for a in annotations)
        # 逐值点验 KPI（per 是全长有效数字的 n_lost／n_sent）。
        assert [a["jam:per"] for a in annotations] == [0.06666666666666667, 0.11666666666666667]
        assert [(a["jam:n_sent"], a["jam:n_lost"]) for a in annotations] == [(30, 2), (60, 7)]


def test_r188_r189_facts_from_real_shape_events_feed_the_writer_directly(tmp_path):
    """轻量贯通（不经 record_run_streams）：同一份真实形状的事件 → build_recording_facts →
    直接喂 write_sigmf_recording，落盘 annotations 的两式与 KPI 七键同上（此时 facts 没有
    window——换算原点仍取首块到达时刻）。"""
    events = _run_events(_ARRIVAL_T0)
    blocks = _run_blocks((0, 1))
    facts = build_recording_facts(
        {"style": "noise", "freq_hz": 2.42e9, "fs": _RUN_FS, "dut": {"source": "nrf24"}},
        _B210,
        "software",
        events,
    )

    result = write_sigmf_recording(iter(blocks), {"run_dir": str(tmp_path), "facts": facts})
    annotations = _read_json(result["meta_path"])["annotations"]

    assert facts["window"] is None and facts["kpi_source"] == "nrf24"
    assert len(annotations) == len(_RUN_LEVELS)
    _assert_spans_and_kpi_follow_the_events(annotations, events, blocks[0]["ts"])
    assert [(a["core:sample_start"], a["core:sample_count"]) for a in annotations] == _HAND_SPANS
    assert [(a["jam:annotation_quality"], a["jam:energy_ratio"]) for a in annotations] == [
        ("good", 1.0),
        ("good", 1.0),
    ]
