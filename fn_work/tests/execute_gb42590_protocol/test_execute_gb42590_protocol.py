"""execute_gb42590_protocol 对抗用例：B13 顶层（GB 42590 §5.11 编排，slug=gb42590_executor）。

全 mock（DUT lines/sim 注入 + FakeJamBackend 假后端 + tmp run_dir + dwell 2ms）：
- 基线窗口经 record_run_streams 采无干扰段（backend 不发射——start_tx 计数见证）；
- 阶梯判据路本函数自管 DUT 采集：sim 事件流/esp32 lines 行流注入（lines 须可重复
  迭代——基线与判据路各起一份驱动）；
- 失效档电平口径：ladder 组合 achieved_db 为衰减量，条目 failure_level_db 取负
  （满增益 0dBm 口径），target_db/achieved 两值入 kpi_snapshot 溯源。
"""
from __future__ import annotations

import cmath
import json
import math
import os

import pytest

from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    ProtocolError,
    _baseline_rows,
    _build_style_params,
    _check_bandwidth,
    _drain_queue,
    _make_failure_cb,
    _serial_backlog_source,
    execute_gb42590_protocol,
)

RESULT_KEYS = {
    "status",
    "plan",
    "failure_levels",
    "steps_executed",
    "baseline",
    "stopped_at",
    "note",
    # 演进轮⑭ B99（R174）增键（如实更新）：可比档计数（judge_window.comparable 为真的档数）
    "comparable_levels",
    # 演进轮⑭ B101（R200）增键（如实更新）：实际扫描档数、计划末档之前是否被终止（新 run 恒 False）
    "levels_scanned",
    "stopped_early",
}
BASELINE_KEYS = {
    "passed",
    "per_mean",
    "n_samples",
    "n_judged",
    "violations",
    "stop_reason",
    "advice",
    # A6/R158 增键（如实更新）：_baseline_rows 透传 kpi.csv source 列后，
    # run_baseline_check 行带 source → 报告恒附观察键 dut_source/window_basis
    # （判据语义零变——sim 沿样本数口径；真串口链行翻帧数口径，见 A6 用例族）。
    "dut_source",
    "window_basis",
}
PLAN_KEYS = {"steps", "truncated_at", "redline_hit", "note"}
MONITOR_PARAMS = {"target_band": (2400.0, 2440.0), "nfft": 64, "max_bins": 4}


class FakeJamBackend:
    """发射/衰减/采集假后端：read_samples 遵真实 list[块] 契约（耗尽恒 []）。"""

    def __init__(self, blocks=None, fail_set_attenuation=False):
        self._blocks = list(blocks or [])
        self._fail = fail_set_attenuation
        self.log = []
        self.start_tx_calls = 0

    def start_tx(self, iq_blocks, effects=None):
        self.start_tx_calls += 1
        self.log.append("start_tx")

    def read_samples(self, max_blocks=1):
        self.log.append("read")
        if self._blocks:
            return [self._blocks.pop(0)]
        return []

    def set_attenuation(self, db):
        self.log.append(f"set_attenuation:{db}")
        if self._fail:
            raise RuntimeError("boom: attenuator lost")

    def stop_tx(self):
        self.log.append("stop_tx")
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        self.log.append(f"set_tx_gain:{gain}")
        return {"status": "stopped"}


def iq_block(ts, n=8, seed=0):
    """监测原始 IQ 块：n 个复样本 + 块时间戳 ts（ms）。"""
    return {"samples": [complex(seed + 0.1 * i, -0.05 * i) for i in range(n)], "ts": float(ts)}


def make_backend():
    return FakeJamBackend([iq_block(60 + 100 * i, seed=i) for i in range(3)])


def sim_events(n, jsr=-40.0):
    """sim 注入事件流（jsr_db 直给口径，每事件 spe 个样本）。"""
    return [{"type": "power_step", "jsr_db": jsr, "ts": float(i)} for i in range(n)]


def sim_scenario(**over):
    """噪声样式三档低电平场景（dwell 2ms，判据永不触发）。

    R138 接线后 scenario['dwell_s'] 兼任发射时长满档缺省源（无显式
    n_samples/duration_s 时波形长度=round(dwell_s×fs)，非正 dwell 发射前拒）——
    测试提速用小正 dwell（0.002s → n_samples=2000）而非 0（demo_failure.yaml
    同值先例）。显式定长/None 回落路径由 ⑱ R138 用例族与 ⑭⑮ 各自见证。
    """
    scenario = {
        "style": "noise",
        "fs": 1e6,
        "victim_bw_hz": 1e3,
        "freq_mhz": 2420.0,
        "signal_power_db": -20.0,
        "dwell_s": 0.002,
        "ladder": {"start_db": -25.0, "step_db": 5.0, "max_steps": 3},
    }
    scenario.update(over)
    return scenario


def sim_ctx(tmp_path, backend=None, scenario=None, n_events=3, dut=None, **extra):
    ctx = {
        "run_dir": str(tmp_path),
        "backend": backend if backend is not None else make_backend(),
        "scenario": scenario if scenario is not None else sim_scenario(),
        "dut": dut
        if dut is not None
        else {"source": "sim", "samples_per_event": 10},
        "monitor": dict(MONITOR_PARAMS),
        "link_power_db": -20.0,
        "sim_events": sim_events(n_events),
    }
    ctx.update(extra)
    return ctx


def esp32_lines(healthy=10, high=10, tail=10):
    """esp32 帧行：healthy 帧低错包（per 0）→ high 帧高错包（per 0.5）→ tail 帧回落。

    帧给累计 sent/err：healthy 段 err 恒 0（增量 per_raw=0），high 段 err 每帧 +5
    （sent +10 → per_raw=0.5），tail 段 err 持平（per_raw=0）。
    """
    lines = []
    total = healthy + high + tail
    for i in range(1, total + 1):
        if i <= healthy:
            err = 0
        elif i <= healthy + high:
            err = 5 * (i - healthy)
        else:
            err = 5 * high
        lines.append(f"ESP,{i},{i * 10},{err},0,-55")
    return lines


def esp32_ctx(tmp_path, backend=None, lines=None, scenario=None, **extra):
    ctx = {
        "run_dir": str(tmp_path),
        "backend": backend if backend is not None else make_backend(),
        "scenario": scenario if scenario is not None else sim_scenario(),
        "dut": {
            "source": "esp32",
            "serial_config": {"source": "lines", "lines": lines if lines is not None else esp32_lines()},
        },
        "monitor": dict(MONITOR_PARAMS),
        "link_power_db": -20.0,
    }
    ctx.update(extra)
    return ctx


def read_events(tmp_path):
    """events.jsonl 逐行解析（坏行即测试失败——事件是测量真值须严格可解析）。"""
    path = os.path.join(str(tmp_path), "events.jsonl")
    assert os.path.isfile(path), f"events.jsonl 未生成: {path}"
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def event_types(events):
    return [event["type"] for event in events]


# ---------------------------------------------------------------------------
# ① 全流程 sim：三档低电平不失效 → completed + 空失效表 + 每档事件
# ---------------------------------------------------------------------------
def test_gb42590_executor_full_flow_sim_completed(tmp_path):
    result = execute_gb42590_protocol(sim_ctx(tmp_path, n_events=3))

    assert result["status"] == "completed"
    assert result["failure_levels"] == []
    assert result["steps_executed"] == 3
    assert result["stopped_at"] is None
    assert result["baseline"]["passed"] is True
    assert result["plan"]["note"] == "custom"

    events = read_events(tmp_path)
    steps = [e for e in events if e["type"] == "power_step"]
    assert len(steps) == 3
    assert [s["step"] for s in steps] == [0, 1, 2]
    assert [s["target_db"] for s in steps] == [-25.0, -20.0, -15.0]
    assert event_types(events)[-1] == "protocol_stop"


# ---------------------------------------------------------------------------
# ② 第 2 档 PER 超 0.1（lines 注入高错包）→ failed + stopped_at=1 + 条目含 target/achieved
# ---------------------------------------------------------------------------
def test_gb42590_executor_step2_per_failure_records_level(tmp_path):
    """第 2 档 PER 超阈→failed＋失效电平条目。R200（演进轮⑭ B101，2026-11-25 如实改写）：
    阶梯不再失效即停——第 2 档判据触发后仍走完第 3 档，steps_executed＝计划档数 3、每档
    发射共 3 次；stopped_at 与失效电平条目仍取首个触发档（step 1——末档 step 2 不超阈、
    不改写），failure_level 事件仍只一条，ladder_stop 在末档之后。帧脚本不变（lines 注入源
    是静态回放源，R181 的连通等待不适用）。"""
    backend = make_backend()
    result = execute_gb42590_protocol(esp32_ctx(tmp_path, backend=backend))

    assert result["status"] == "failed"
    assert result["stopped_at"] == 1
    assert result["steps_executed"] == 3  # R200：判据触发后继续扫描到计划末档
    assert result["levels_scanned"] == 3 and result["stopped_early"] is False

    entry = result["failure_levels"][0]
    # 第 2 档 target −20dBm → 请求衰减 20dB → 实达衰减 20 → 实达电平 −20（满增益 0dBm 口径）
    assert entry["failure_level_db"] == pytest.approx(-20.0)
    assert entry["level_basis"] == "achieved"
    assert entry["step"] == 1
    snapshot = entry["kpi_snapshot"]
    assert snapshot["target_db"] == pytest.approx(-20.0)
    assert snapshot["achieved_attenuation_db"] == pytest.approx(20.0)
    assert entry["per_at_failure"] == pytest.approx(0.5)
    # 域三十一 R137 新语义改写：每档重发——R200 起失效后也走完计划，三档即 3 次每档发射
    # （旧口径=失效前 2 档执行即 2 次；更早的开场单次 start_tx_calls==1 随 R137 作废）。
    assert backend.start_tx_calls == 3
    assert len(result["failure_levels"]) == 1
    types = event_types(read_events(tmp_path))
    assert types.count("failure_level") == 1
    assert types.count("power_step") == 3
    assert types.index("ladder_stop") > max(
        index for index, kind in enumerate(types) if kind == "power_step"
    )
    assert types[-1] == "protocol_stop"


# ---------------------------------------------------------------------------
# ③ 基线 PER 高 → baseline_rejected 不进阶梯（start_tx 未调）
# ---------------------------------------------------------------------------
def test_gb42590_executor_baseline_high_per_rejected_no_tx(tmp_path):
    backend = make_backend()
    # 全程高错包：基线窗口（首 10 行 per=0.5）均值超 0.05 阈
    lines = [f"ESP,{i},{i * 10},{5 * i},0,-55" for i in range(1, 31)]
    result = execute_gb42590_protocol(esp32_ctx(tmp_path, backend=backend, lines=lines))

    assert result["status"] == "baseline_rejected"
    assert result["baseline"]["passed"] is False
    assert result["baseline"]["stop_reason"] == "baseline_per_exceeded"
    assert result["steps_executed"] == 0
    assert result["failure_levels"] == []
    assert backend.start_tx_calls == 0  # 不进阶梯：干扰发射从未起
    types = event_types(read_events(tmp_path))
    assert "power_step" not in types
    assert types[-1] == "protocol_stop"


# ---------------------------------------------------------------------------
# ④ 带宽不足 → ProtocolError（附两值），未起发射未落事件
# ---------------------------------------------------------------------------
def test_gb42590_executor_bandwidth_insufficient_protocol_error(tmp_path):
    backend = make_backend()
    scenario = sim_scenario(bandwidth_hz=500.0)  # 干扰带宽 500 < 链路带宽 1000
    with pytest.raises(ProtocolError) as excinfo:
        execute_gb42590_protocol(sim_ctx(tmp_path, backend=backend, scenario=scenario))
    assert excinfo.value.jam_bw_hz == pytest.approx(500.0)
    assert excinfo.value.victim_bw_hz == pytest.approx(1000.0)
    assert "500" in str(excinfo.value) and "1000" in str(excinfo.value)
    assert backend.start_tx_calls == 0
    assert not os.path.isfile(os.path.join(str(tmp_path), "events.jsonl"))


# ---------------------------------------------------------------------------
# ⑤ 多音 composite 合成 + 带宽两倍校验过
# ---------------------------------------------------------------------------
def test_gb42590_executor_multitone_composite_double_bandwidth_passes(tmp_path):
    scenario = sim_scenario(style="multi_tone", tone_separation_hz=2e3)
    result = execute_gb42590_protocol(
        sim_ctx(tmp_path, scenario=scenario, n_events=3)
    )

    assert result["status"] == "completed"
    events = read_events(tmp_path)
    assert events[0]["type"] == "protocol_start"
    assert events[0]["style"] == "composite"  # 多音=composite 两单音
    assert events[0]["jam_bw_hz"] == pytest.approx(2e3)  # 两倍链路带宽校验过
    assert events[0]["victim_bw_hz"] == pytest.approx(1e3)
    assert result["steps_executed"] == 3


# ---------------------------------------------------------------------------
# ⑥ jsr 缺（无 jsr_est / 无标定表）→ 条目 jsr unknown
# ---------------------------------------------------------------------------
def test_gb42590_executor_jsr_missing_entry_unknown(tmp_path):
    # 第 2 档高 JSR → 失效；ctx 无 jsr_est / gain_calibration → 条目 jsr_db unknown
    events = sim_events(2, jsr=-40.0)
    events[1] = {"type": "power_step", "jsr_db": 20.0, "ts": 1.0}
    ctx = sim_ctx(tmp_path, n_events=2)
    ctx["sim_events"] = events
    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "failed"
    entry = result["failure_levels"][0]
    assert entry["jsr_db"] == "unknown"
    assert "jsr_db" in entry["missing_fields"]
    assert entry["per_at_failure"] >= 0.9  # 悬崖右端高 PER


# ---------------------------------------------------------------------------
# ⑦ 下发异常（set_attenuation 抛）→ 先停发射（stop_tx 序）再透传
# ---------------------------------------------------------------------------
def test_gb42590_executor_exception_stops_tx_first_then_propagates(tmp_path):
    backend = FakeJamBackend(fail_set_attenuation=True)
    with pytest.raises(RuntimeError, match="boom"):
        execute_gb42590_protocol(sim_ctx(tmp_path, backend=backend, n_events=3))

    log = backend.log
    att_calls = [entry for entry in log if entry.startswith("set_attenuation:")]
    assert att_calls == ["set_attenuation:30.0"]  # 第 1 档（target 25 → 实达组合 30）即炸
    assert "stop_tx" in log
    assert log.index("stop_tx") > log.index("set_attenuation:30.0")  # 先停发射
    # 域三十一 R137 新语义改写：每档「先增益后发射」——首档下发即炸，该档发射
    # 从未发生（旧口径开场 start_tx 在 ladder 之前、log 有 start_tx 行，随 R137
    # 语义作废；stop_tx 先于透传的停发射序仍成立=防御性实停）。
    assert "start_tx" not in log
    # B13 复审低#3：阶梯异常透传前补 protocol_stop aborted（error 摘要）
    events = read_events(tmp_path)
    assert events[-1]["type"] == "protocol_stop"
    assert events[-1]["status"] == "aborted"
    assert "RuntimeError" in events[-1]["error"] and "boom" in events[-1]["error"]


# ---------------------------------------------------------------------------
# ⑧ dwell 透传 ladder（power_step 事件 dwell_s 见证）
# ---------------------------------------------------------------------------
def test_gb42590_executor_dwell_passthrough_to_ladder(tmp_path):
    result = execute_gb42590_protocol(
        sim_ctx(
            tmp_path,
            scenario=sim_scenario(dwell_s=0.25, ladder={"max_steps": 2}),
            n_events=2,
        )
    )
    assert result["status"] == "completed"
    steps = [e for e in read_events(tmp_path) if e["type"] == "power_step"]
    assert len(steps) == 2
    assert all(s["dwell_s"] == 0.25 for s in steps)


# ---------------------------------------------------------------------------
# ⑨ scenario=None 取 ctx['scenario']
# ---------------------------------------------------------------------------
def test_gb42590_executor_scenario_none_falls_back_to_ctx(tmp_path):
    ctx = sim_ctx(tmp_path, scenario=sim_scenario(ladder={"max_steps": 2}), n_events=2)
    assert "scenario" in ctx
    result = execute_gb42590_protocol(ctx)  # scenario 参数缺省
    assert result["status"] == "completed"
    assert result["steps_executed"] == 2


# ---------------------------------------------------------------------------
# ⑩ 返回键集（精确口径）+ plan/baseline 形状
# ---------------------------------------------------------------------------
def test_gb42590_executor_result_key_set(tmp_path):
    result = execute_gb42590_protocol(sim_ctx(tmp_path, n_events=3))
    assert set(result) == RESULT_KEYS
    assert set(result["plan"]) == PLAN_KEYS
    assert set(result["baseline"]) == BASELINE_KEYS
    assert isinstance(result["failure_levels"], list)
    assert isinstance(result["steps_executed"], int)
    # 演进轮⑭ B101（R200）：两新键的类型与取值——从未失效的完整计划，扫描档数＝执行档数。
    assert result["levels_scanned"] == result["steps_executed"] == 3
    assert result["stopped_early"] is False


# ---------------------------------------------------------------------------
# ⑪ 基线 insufficient（判据样本 < min_samples）→ 保守拒绝
# ---------------------------------------------------------------------------
def test_gb42590_executor_baseline_insufficient_rejected(tmp_path):
    backend = make_backend()
    # 基线窗口 3 行 < run_baseline_check min_samples=10 → 保守拒绝不进阶梯
    scenario = sim_scenario(baseline_samples=3)
    result = execute_gb42590_protocol(
        sim_ctx(tmp_path, backend=backend, scenario=scenario, n_events=3)
    )
    assert result["status"] == "baseline_rejected"
    assert result["baseline"]["stop_reason"] == "insufficient_baseline_samples"
    assert result["baseline"]["n_judged"] == 3
    assert backend.start_tx_calls == 0


# ---------------------------------------------------------------------------
# ⑪b A6/R158：_baseline_rows 透传 kpi.csv source 列——真串口链行（esp32/nrf24）
# 帧数口径翻正（B71 拒收形态在 GB 路径翻正）+ sim 行样本数口径零回归
# ---------------------------------------------------------------------------
def test_gb42590_executor_baseline_rows_carry_source_column(tmp_path):
    """_baseline_rows 直测：source 列随行透传（judge_per/rssi_dbm 沿旧口径；
    空列归 None=CSV 回读形态沿样本数口径，兼容既有输出形状）。"""
    with open(
        os.path.join(str(tmp_path), "kpi.csv"), "w", newline="", encoding="utf-8"
    ) as handle:
        handle.write(
            "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note\n"
        )
        handle.write("1.0,esp32,esp32,0.0,0.0,-55,0,\n")
        handle.write("2.0,nrf24,nrf24,,,-60,,no_delta\n")
        handle.write("3.0,sim,sim,0.1,0.1,,0,\n")
        handle.write("4.0,sim,sim,0.2,0.2,,0,\n")
    rows = _baseline_rows(str(tmp_path))
    assert [row["source"] for row in rows] == ["esp32", "nrf24", "sim", "sim"]
    assert rows[0]["judge_per"] == 0.0 and rows[0]["rssi_dbm"] == -55.0
    assert rows[1]["judge_per"] is None  # 空列→None（不可比窗不计判据）
    assert rows[2]["rssi_dbm"] is None
    assert _baseline_rows(str(tmp_path / "nonexistent")) == []


def test_gb42590_executor_baseline_serial_rows_flip_to_frames_basis(tmp_path):
    """A6 翻正判据：真串口链行（esp32 样本 source 恒 'esp32'——lines 注入与真
    串口同源值）基线帧数 < min_frames=10 → insufficient_baseline_frames
    （旧行读回丢 source 列，恒落样本数口径 insufficient_baseline_samples——
    B71 拒收形态在该路径翻正）。"""
    backend = make_backend()
    result = execute_gb42590_protocol(
        esp32_ctx(
            tmp_path,
            backend=backend,
            lines=esp32_lines(healthy=3, high=3, tail=3),
            scenario=sim_scenario(baseline_samples=3),
        )
    )
    assert result["status"] == "baseline_rejected"
    base = result["baseline"]
    assert base["stop_reason"] == "insufficient_baseline_frames"
    assert base["dut_source"] == "esp32"
    assert base["window_basis"] == "frames"
    assert base["n_samples"] == 3  # 帧数=消费行总数
    assert backend.start_tx_calls == 0  # 不进阶梯


def test_gb42590_executor_baseline_sim_rows_sample_basis_unchanged(tmp_path):
    """A6 回归锁：sim 行零回归——样本数口径逐位不变（dut_source/window_basis
    为新透出的观察键，判据语义零变）。"""
    backend = make_backend()
    result = execute_gb42590_protocol(
        sim_ctx(
            tmp_path,
            backend=backend,
            scenario=sim_scenario(baseline_samples=3),
            n_events=3,
        )
    )
    assert result["status"] == "baseline_rejected"
    base = result["baseline"]
    assert base["stop_reason"] == "insufficient_baseline_samples"
    assert base["n_judged"] == 3
    assert base["dut_source"] == "sim"
    assert base["window_basis"] == "samples"
    assert backend.start_tx_calls == 0


# ---------------------------------------------------------------------------
# ⑫ ladder truncated 红线 → completed + note truncated
# ---------------------------------------------------------------------------
def test_gb42590_executor_ladder_truncated_redline_completed(tmp_path):
    scenario = sim_scenario()  # 无 'ladder' 键 → GB 缺省：link −20 → −25 起 5dB 步
    scenario.pop("ladder")
    result = execute_gb42590_protocol(
        sim_ctx(tmp_path, scenario=scenario, n_events=6)  # 6 档 × 10 样本
    )
    assert result["status"] == "completed"
    assert "truncated" in result["note"]
    assert result["stopped_at"] is None
    assert result["steps_executed"] == 6
    assert result["plan"]["truncated_at"] == 6
    assert result["plan"]["redline_hit"] is True
    assert result["failure_levels"] == []


# ---------------------------------------------------------------------------
# ⑬ 事件序 baseline→steps→failure→stop，JSONL 逐行可解析
# ---------------------------------------------------------------------------
def test_gb42590_executor_event_order_jsonl_parseable(tmp_path):
    result = execute_gb42590_protocol(esp32_ctx(tmp_path))  # 第 2 档失效流
    assert result["status"] == "failed"

    events = read_events(tmp_path)  # 逐行 json.loads（read_events 内断言）
    types = event_types(events)
    assert types.index("protocol_start") < types.index("baseline")
    assert types.index("baseline") < types.index("power_step")
    assert types.index("power_step") < types.index("ladder_stop")
    assert types.index("ladder_stop") < types.index("failure_level")
    assert types.index("failure_level") < types.index("protocol_stop")
    assert types[-1] == "protocol_stop"


# ---------------------------------------------------------------------------
# ⑭ 嵌套 params 合并（B13 复审中#1）：n_samples/freq_offset_hz 生效——
#    start_tx 实收 64 点 + 频偏对；protocol_start 的 n_samples 反映实际合成
# ---------------------------------------------------------------------------
class CaptureBackend(FakeJamBackend):
    """探针后端：start_tx 捕获 IQ 块，见证实际装载的合成波形。"""

    def __init__(self):
        super().__init__()
        self.captured = []

    def start_tx(self, iq_blocks, effects=None):
        self.captured.extend(iq_blocks)
        super().start_tx(iq_blocks, effects)


def _tone_freq_hz(iq) -> float:
    """复指数相位增量均值→频率（fs=1e6 口径）：f = fs·mean(Δφ)/2π。"""
    deltas = [
        cmath.phase(iq[i + 1] * iq[i].conjugate()) for i in range(len(iq) - 1)
    ]
    return 1e6 * sum(deltas) / (2.0 * math.pi * len(deltas))


def test_gb42590_executor_nested_params_n_samples_and_freq_effective(tmp_path):
    backend = CaptureBackend()
    scenario = sim_scenario(
        style="tone",
        params={"n_samples": 64, "freq_offset_hz": 125000.0},
    )

    result = execute_gb42590_protocol(
        sim_ctx(tmp_path, backend=backend, scenario=scenario, n_events=3)
    )

    assert result["status"] == "completed"
    # 域三十一 R137 新语义改写：每档重发——3 档计划=3 次装载，iq 只合成一次
    # （旧口径=开场单次装载 captured 长度 1，随 R137 语义作废；强度升：每档
    # 块同长同频=同一合成波形逐档重发）。
    assert len(backend.captured) == 3
    iq = backend.captured[0]
    assert len(iq) == 64  # 嵌套 n_samples 生效（tone 配方缺省 4096）
    assert all(len(block) == 64 for block in backend.captured)
    # 嵌套 freq_offset_hz 生效（配方缺省 1e5）：125k → 每样本相位增量 π/4
    assert _tone_freq_hz(iq) == pytest.approx(125000.0)
    assert all(
        _tone_freq_hz(block) == pytest.approx(125000.0) for block in backend.captured
    )
    # protocol_start 的 n_samples 反映实际合成（64 非 4096）
    events = read_events(tmp_path)
    assert events[0]["type"] == "protocol_start"
    assert events[0]["n_samples"] == 64


def test_gb42590_executor_nested_params_flat_keys_take_priority(tmp_path):
    backend = CaptureBackend()
    scenario = sim_scenario(
        style="tone",
        n_samples=32,  # 平铺波形键优先于嵌套 params 的 64
        params={"n_samples": 64, "freq_offset_hz": 125000.0},
    )

    result = execute_gb42590_protocol(
        sim_ctx(tmp_path, backend=backend, scenario=scenario, n_events=3)
    )

    assert result["status"] == "completed"
    assert len(backend.captured[0]) == 32  # {**params, **平铺}：平铺优先
    assert read_events(tmp_path)[0]["n_samples"] == 32


# ---------------------------------------------------------------------------
# ⑮ ctx 两级回落（B13 复审低#2）：scenario 缺键时 dwell_s/judge_min_samples
#    回落 ctx 同名键（scenario>ctx>缺省）
# ---------------------------------------------------------------------------
def test_gb42590_executor_ctx_dwell_s_zero_passthrough(tmp_path):
    scenario = sim_scenario(ladder={"max_steps": 2})
    scenario.pop("dwell_s")  # scenario 缺键 → 回落 ctx['dwell_s']
    ctx = sim_ctx(tmp_path, scenario=scenario, n_events=2, dwell_s=0.0)

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed"
    steps = [e for e in read_events(tmp_path) if e["type"] == "power_step"]
    assert len(steps) == 2
    assert all(s["dwell_s"] == 0 for s in steps)  # ctx dwell_s=0 透传（sleep 0）


def test_gb42590_executor_ctx_judge_min_samples_consulted(tmp_path):
    # scenario 缺键 → ctx['judge_min_samples'] 被读到（非法值即拒——两级回落见证）
    ctx = sim_ctx(tmp_path, scenario=sim_scenario(), n_events=3, judge_min_samples=0)
    with pytest.raises(ProtocolError, match="judge_min_samples"):
        execute_gb42590_protocol(ctx)


# ---------------------------------------------------------------------------
# ⑯ 判据回调异常（B13 复审低#3）→ events.jsonl 末行 protocol_stop aborted
# ---------------------------------------------------------------------------
def test_gb42590_executor_judge_exception_appends_aborted_stop(tmp_path, monkeypatch):
    import src.execute_gb42590_protocol.execute_gb42590_protocol as proto
    from src.normalize_kpi.normalize_kpi import KpiError

    def exploding_normalize(sample, source):
        raise KpiError("judge-side normalize exploded")

    monkeypatch.setattr(proto, "normalize_kpi", exploding_normalize)
    backend = make_backend()

    with pytest.raises(ValueError) as excinfo:  # KpiError 属 ValueError 族，透传
        execute_gb42590_protocol(sim_ctx(tmp_path, backend=backend, n_events=3))
    assert "judge-side normalize exploded" in str(excinfo.value)

    events = read_events(tmp_path)
    assert events[-1]["type"] == "protocol_stop"  # 末行终止事件
    assert events[-1]["status"] == "aborted"
    assert "KpiError" in events[-1]["error"]
    assert "judge-side normalize exploded" in events[-1]["error"]
    assert "stop_tx" in backend.log  # ladder 先停发射再透传（安全序不变）


# ---------------------------------------------------------------------------
# ⑰ tap 装配缝异常（B44 对抗 I-2）：白名单 kind='sim' 后端 capabilities() 抛
#    RuntimeError → start_tx 已起发射，须先停发射（stop_tx）再透传同异常
# ---------------------------------------------------------------------------
class ExplodingCapsSimBackend(FakeJamBackend):
    """白名单 sim 假后端：capabilities() 探测即抛 RuntimeError（装配缝注入）。

    本应为 kind='sim'（tap 启用白名单成员，read_samples 可调用——继承
    FakeJamBackend 真实契约），但 capabilities 涉 IO 抛错：tap 装配缝位于
    run_power_ladder 之前（域三十一 R137：每档重发下装配先于首档发射——
    装配期尚无发射）——若无独立保护，装配缝异常即裸透传无人停发射。
    """

    def capabilities(self):
        raise RuntimeError("boom: capabilities io exploded")


def test_gb42590_executor_tap_assembly_error_stops_tx_first_then_propagates(tmp_path):
    backend = ExplodingCapsSimBackend()

    with pytest.raises(RuntimeError, match="capabilities io exploded"):
        execute_gb42590_protocol(sim_ctx(tmp_path, backend=backend, n_events=3))

    log = backend.log
    # 域三十一 R137 新语义改写：装配先于首档发射（首档发射发生在装配后）——
    # 装配期发射从未起（start_tx_calls==0，旧口径开场 start_tx==1 随语义作废）；
    # 异常透传前仍先停发射（防御性幂等 stop_transmit_safely 全流程含增益归零）。
    assert backend.start_tx_calls == 0
    assert "start_tx" not in log
    assert "stop_tx" in log
    assert "set_tx_gain:0" in log  # stop_transmit_safely 全流程（含增益归零）
    # 未进阶梯：tap 装配缝异常在 run_power_ladder 之前
    assert [e for e in log if e.startswith("set_attenuation:")] == []


# ---------------------------------------------------------------------------
# ⑱ R138 发射时长旋钮接线（域三十一）：_build_style_params 三档优先级注入
#    params["n_samples"]（显式 n_samples > round(duration_s×fs) > round(dwell_s×fs)）
# ---------------------------------------------------------------------------
def test_build_style_params_duration_s_only_converted():
    """场景只 duration_s → params n_samples=round(duration_s×fs)（五类静默丢弃修复）。"""
    canonical, params = _build_style_params(
        {"style": "tone", "fs": 1e6, "duration_s": 0.5}
    )
    assert canonical == "tone"
    assert params["n_samples"] == 500000  # round(0.5×1e6)


def test_build_style_params_dwell_s_only_full_window():
    """只 dwell_s（无显式长度）→ 满档缺省 round(dwell_s×fs)。"""
    canonical, params = _build_style_params(
        {"style": "sweep", "fs": 1e6, "dwell_s": 0.25}
    )
    assert params["n_samples"] == 250000  # round(0.25×1e6)


def test_build_style_params_explicit_n_samples_scenario_key_not_overwritten():
    """显式 n_samples 场景键 → 原样保留不被覆盖（duration/dwell 双在场亦然）。"""
    _, params = _build_style_params(
        {
            "style": "tone",
            "fs": 1e6,
            "n_samples": 64,
            "duration_s": 0.5,
            "dwell_s": 0.25,
        }
    )
    assert params["n_samples"] == 64


def test_build_style_params_n_samples_wins_over_duration_s():
    """duration_s+n_samples 双给 → n_samples 胜（接线不换算覆盖显式值）。"""
    _, params = _build_style_params(
        {"style": "sweep", "fs": 1e6, "n_samples": 64, "duration_s": 0.5}
    )
    assert params["n_samples"] == 64


def test_build_style_params_nested_n_samples_counts_as_explicit():
    """嵌套 params 的 n_samples 同为显式携带 → 不注入（dwell 在场不覆盖 64）。"""
    _, params = _build_style_params(
        {"style": "tone", "fs": 1e6, "dwell_s": 0.25, "params": {"n_samples": 64}}
    )
    assert params["n_samples"] == 64


def test_build_style_params_all_sources_absent_no_injection():
    """三源全无 → 不注入 n_samples 键（回落配方缺省由 synthesize_style 合并）。"""
    _, params = _build_style_params({"style": "tone", "fs": 1e6})
    assert "n_samples" not in params


def test_build_style_params_ctx_level_dwell_not_a_waveform_source():
    """ctx 级 dwell 仅阶梯节奏回落——_build_style_params 只读 scenario 顶层键：
    scenario 无 dwell_s/duration_s/n_samples 时即便 ctx 有 dwell 也不注入。"""
    _, params = _build_style_params({"style": "tone", "fs": 1e6})
    assert "n_samples" not in params  # ctx 读取不归本函数（签名只收 scenario）


def test_build_style_params_pathological_duration_rejected_pre_tx():
    """病态 duration_s 巨值（×fs 超 2^26）→ 发射前 ProtocolError（包装口径见证）。"""
    with pytest.raises(ProtocolError, match="duration_s"):
        _build_style_params({"style": "sweep", "fs": 1e6, "duration_s": 1e9})


def test_build_style_params_nonpositive_dwell_rejected_pre_tx():
    """dwell_s=0（阶梯节奏合法值）在无显式长度情形下作时长源非正 → 发射前拒。"""
    with pytest.raises(ProtocolError, match="dwell_s"):
        _build_style_params({"style": "tone", "fs": 1e6, "dwell_s": 0.0})


def test_build_style_params_junk_duration_rejected_pre_tx():
    """duration_s 非数值（字符串）→ 发射前 ProtocolError（域校验前置）。"""
    with pytest.raises(ProtocolError, match="duration_s"):
        _build_style_params({"style": "tone", "fs": 1e6, "duration_s": "0.5s"})


# ---------------------------------------------------------------------------
# ⑲ B76（F2）显式档护栏：显式 n_samples 与 resolve 同一 2^26 上限/正 Integral
#     判定（check_explicit_n_samples 就近复用，MAX_TX_SAMPLES 常量同源）
# ---------------------------------------------------------------------------
def test_build_style_params_explicit_n_samples_over_cap_rejected_pre_tx():
    """显式 n_samples=2^26+1（平铺）→ 发射前 ProtocolError（不再绕护栏直入
    合成内存炸——旧路径显式档唯一不过上限校验的裂缝）。"""
    with pytest.raises(ProtocolError, match="n_samples.*超上限"):
        _build_style_params(
            {"style": "tone", "fs": 1e6, "n_samples": 2**26 + 1}
        )


def test_build_style_params_nested_n_samples_over_cap_rejected_pre_tx():
    """嵌套 params 的 n_samples=2^26+1（合并后在 params）→ 同一护栏拒
    （显式档判定对平铺/嵌套合并后统一生效）。"""
    with pytest.raises(ProtocolError, match="n_samples.*超上限"):
        _build_style_params(
            {"style": "tone", "fs": 1e6, "params": {"n_samples": 2**26 + 1}}
        )


def test_build_style_params_explicit_n_samples_exactly_cap_passes():
    """恰 2^26=MAX_TX_SAMPLES 过（严格大于才拒——边界内不误伤；本函数只构参
    不合成，无内存分配）。"""
    from src.execute_gb42590_protocol.resolve_tx_n_samples import MAX_TX_SAMPLES

    _, params = _build_style_params(
        {"style": "tone", "fs": 1e6, "n_samples": MAX_TX_SAMPLES}
    )
    assert params["n_samples"] == MAX_TX_SAMPLES == 2**26


def test_build_style_params_explicit_n_samples_bad_shape_rejected_pre_tx():
    """显式 n_samples 非 Integral（4096.5）/bool（True）/非正（0）→ 发射前
    ProtocolError（与 resolve 显式档同判口径——非整型/bool/非正拒）。"""
    for bad in (4096.5, True, 0, -64):
        with pytest.raises(ProtocolError, match="n_samples"):
            _build_style_params({"style": "tone", "fs": 1e6, "n_samples": bad})


# ---------------------------------------------------------------------------
# ⑳ B92 判据帧消费修复（B91 遗留）：真串口队列基线积压旧帧排空——
#     failure_cb 消费 dwell 期新帧而非基线期旧帧
# ---------------------------------------------------------------------------
class SerialLikeFrameStream:
    """模拟真串口帧流（B92 合成场景）：内置帧缓冲按序产出，缓冲空即
    StopIteration（per_tick_idle=False——排空/拉取立即终止，不引入重试等待；
    drain 判据走 state['drain_backlog']，与该属性无关）。"""

    per_tick_idle = False

    def __init__(self, frames):
        self._frames = list(frames)
        self.pulled = 0

    def __iter__(self):
        return self

    def __next__(self):
        if not self._frames:
            raise StopIteration
        self.pulled += 1
        return self._frames.pop(0)


def _frame(per_raw, seq):
    """esp32 口径判据样本（per_raw 直给——ratio 路聚合）。"""
    return {
        "timestamp_ms": 1000.0 * seq,
        "link": "esp32",
        "seq": seq,
        "per_raw": per_raw,
        "per_cum": per_raw,
        "retries": 0,
        "rssi_dbm": -55.0,
        "source": "esp32",
    }


def _serial_state(stream, drain=True):
    return {
        "dut_iter": stream,
        "source": "esp32",
        "min_samples": 10,
        "threshold": 0.10,
        "failure": None,
        "drain_backlog": drain,
        "kpi_rows": [],
        "kpi_sink": None,
    }


def test_drain_queue_keeps_only_last_frames():
    """_drain_queue 直测：7 帧缓冲排空只留最近 5 帧（前 2 帧弃置）。"""
    frames = [_frame(0.1 * i, i) for i in range(7)]
    stream = SerialLikeFrameStream(frames)
    kept = _drain_queue(stream, keep=5)
    assert [f["seq"] for f in kept] == [2, 3, 4, 5, 6]  # 最近 5 帧


def test_drain_queue_empty_buffer_returns_empty():
    """空缓冲 → []（无帧可留），不抛。"""
    assert _drain_queue(SerialLikeFrameStream([]), keep=5) == []


def test_drain_queue_cap_on_flood_stream():
    """持续有帧（不枯竭）→ keep×3 安全上限防排空不收敛（恒终止、只留最近 keep）。"""
    class FloodStream(SerialLikeFrameStream):
        def __next__(self):
            self.pulled += 1
            return _frame(0.0, self.pulled)  # 永不 StopIteration

    stream = FloodStream([])
    kept = _drain_queue(stream, keep=5)
    assert len(kept) == 5
    assert stream.pulled == 16  # 1 + keep×3：第 16 帧后触发上限 break


def test_failure_cb_drains_backlog_and_consumes_fresh_frames():
    """B92 主判据（合成场景）：前 20 帧 PER=0（基线积压）+ 后 10 帧 PER=0.5
    （干扰期）——排空启用时第 1 档判据窗仍是积压尾段（保守不失效），第 2 档
    判据窗全为干扰期新帧 → 失效触发（PER=0.5 帧）；消费的是后段新帧非前 20
    旧帧。"""
    stream = SerialLikeFrameStream(
        [_frame(0.0, i) for i in range(20)] + [_frame(0.5, 100 + i) for i in range(10)]
    )
    state = _serial_state(stream, drain=True)
    cb = _make_failure_cb(state)

    verdict0 = cb({"step": 0, "target_db": -25.0})
    assert verdict0["failed"] is False  # 窗=积压尾段 9 帧+首帧新帧：PER 未达阈
    verdict1 = cb({"step": 1, "target_db": -20.0})
    assert verdict1["failed"] is True  # 窗=最近 5 帧全为干扰期 PER=0.5 帧

    # 判据窗消费见证：第 2 档窗（kpi_rows 后 5 行）全为新帧（seq≥100）——
    # 非 0-19 的基线积压旧帧。
    rung1_rows = state["kpi_rows"][10:]
    assert len(rung1_rows) == 5
    assert all(row["per"] == pytest.approx(0.5) for row in rung1_rows)


def test_failure_cb_without_drain_stale_backlog_symptom_reproduced():
    """反事实锁（B91 症状复现）：同帧序列不排空 → 两档判据窗全为基线积压
    旧帧（PER=0 恒不失效），干扰期 10 帧 PER=0.5 永不被消费——编排场景
    kpi 全 0 的根因形态。"""
    stream = SerialLikeFrameStream(
        [_frame(0.0, i) for i in range(20)] + [_frame(0.5, 100 + i) for i in range(10)]
    )
    state = _serial_state(stream, drain=False)
    cb = _make_failure_cb(state)

    assert cb({"step": 0, "target_db": -25.0})["failed"] is False
    assert cb({"step": 1, "target_db": -20.0})["failed"] is False
    assert state["failure"] is None
    # 消费见证：两窗 20 行全为旧帧（seq<20），新帧（seq≥100）零消费。
    assert all(row["per"] == pytest.approx(0.0) for row in state["kpi_rows"])
    assert stream.pulled == 20


def test_serial_backlog_source_gate():
    """排空适用闸门：真串口（esp32/nrf24 serial_config source='serial' 缺省）
    True；lines 注入流与 sim 源 False（无队列积压概念，语义零变）。"""
    assert _serial_backlog_source(
        {"dut": {"source": "esp32", "serial_config": {"port": "/dev/ttyUSB0"}}},
        "esp32",
    )
    assert _serial_backlog_source(
        {"dut": {"source": "nrf24", "serial_config": {"source": "serial"}}}, "nrf24"
    )
    assert not _serial_backlog_source(
        {
            "dut": {
                "source": "esp32",
                "serial_config": {"source": "lines", "lines": ["NRF,1,10,0,0"]},
            }
        },
        "esp32",
    )
    assert not _serial_backlog_source(
        {"dut": {"source": "sim", "samples_per_event": 3}}, "sim"
    )


def test_make_failure_cb_state_without_drain_key_zero_change():
    """sim/lines 路无 drain_backlog 键 → 排空不触发（旧语义逐位——生成器耗尽
    即 break，判据窗=连拉 min_samples 帧）。"""
    stream = SerialLikeFrameStream([_frame(0.0, i) for i in range(12)])
    state = _serial_state(stream, drain=False)
    state.pop("drain_backlog")
    verdict = _make_failure_cb(state)({"step": 0, "target_db": -25.0})
    assert verdict["failed"] is False
    assert stream.pulled == 10  # 精确 min_samples 帧，无排空消费


# ---------------------------------------------------------------------------
# ㉑ R162（域三十七）partial_band 部分带合法：fraction<1 不再拒 +
#     protocol_start 事件 partial_band_occupied 键；fraction=1.0/其他样式零变
# ---------------------------------------------------------------------------
def test_gb42590_executor_partial_band_half_fraction_passes_with_occupied_key(tmp_path):
    """三族①：fraction=0.5（干扰带宽 500<链路带宽 1000，旧口径 ProtocolError）
    → R162 放行采集，protocol_start 增 partial_band_occupied 键（两值+占比%）。"""
    backend = make_backend()
    scenario = sim_scenario(style="partial_band", fraction=0.5)
    result = execute_gb42590_protocol(
        sim_ctx(tmp_path, backend=backend, scenario=scenario, n_events=3)
    )
    assert result["status"] == "completed"  # 不再拒：采集放行走完阶梯
    assert backend.start_tx_calls == 3
    start = read_events(tmp_path)[0]
    assert start["type"] == "protocol_start"
    occupied = start["partial_band_occupied"]
    assert occupied["victim_bw_hz"] == pytest.approx(1e3)
    assert occupied["jam_bw_hz"] == pytest.approx(500.0)
    assert occupied["occupancy_pct"] == pytest.approx(50.0)
    assert start["jam_bw_hz"] == pytest.approx(500.0)  # 实测占带如实上报


def test_gb42590_executor_partial_band_full_fraction_equality_zero_change(tmp_path):
    """三族②：fraction=1.0 整带——占带=链路带宽恰等号过（既有等号路径零变），
    不落 partial_band_occupied 键。"""
    scenario = sim_scenario(style="partial_band", fraction=1.0)
    result = execute_gb42590_protocol(
        sim_ctx(tmp_path, scenario=scenario, n_events=2)
    )
    assert result["status"] == "completed"
    start = read_events(tmp_path)[0]
    assert "partial_band_occupied" not in start
    assert start["jam_bw_hz"] == pytest.approx(1e3)


def test_check_bandwidth_full_fraction_below_victim_still_rejects():
    """三族②直测：fraction=1.0（或缺 fraction）的 partial_band jam<victim →
    仍 ProtocolError（放宽仅限声明 fraction<1 的部分带——整带缺宽沿旧拒）。"""
    meta_full = {"fraction": 1.0, "occupied_bw_hz": 500.0, "params": {}}
    with pytest.raises(ProtocolError) as excinfo:
        _check_bandwidth("partial_band", meta_full, {"victim_bw_hz": 1000.0})
    assert excinfo.value.jam_bw_hz == pytest.approx(500.0)
    assert excinfo.value.victim_bw_hz == pytest.approx(1000.0)
    meta_missing = {"occupied_bw_hz": 500.0, "params": {}}
    with pytest.raises(ProtocolError):
        _check_bandwidth("partial_band", meta_missing, {"victim_bw_hz": 1000.0})


def test_gb42590_executor_non_partial_band_style_no_occupied_key(tmp_path):
    """三族③：非 pb 样式零变——noise（带宽缺省回落 victim 等号过）完成流，
    protocol_start 不落 partial_band_occupied 键。"""
    result = execute_gb42590_protocol(sim_ctx(tmp_path, n_events=2))
    assert result["status"] == "completed"
    start = read_events(tmp_path)[0]
    assert start["style"] == "bandlimited_noise"
    assert "partial_band_occupied" not in start


def test_gb42590_executor_partial_band_victim_missing_skip_no_key(tmp_path):
    """victim_bw_hz 缺失跳过口径零变：partial_band fraction<1 亦不落注记键
    （占比无从算——不虚构），汇总 note 沿带宽校验跳过注记。"""
    scenario = sim_scenario(style="partial_band", fraction=0.5)
    scenario.pop("victim_bw_hz")
    result = execute_gb42590_protocol(
        sim_ctx(tmp_path, scenario=scenario, n_events=2)
    )
    assert result["status"] == "completed"
    start = read_events(tmp_path)[0]
    assert "partial_band_occupied" not in start
    assert "带宽校验跳过" in result["note"]
