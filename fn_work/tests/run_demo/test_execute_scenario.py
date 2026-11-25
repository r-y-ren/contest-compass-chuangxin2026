"""execute_scenario 对抗用例：B21 单场景执行阶段分派器（slug=demo_pipeline 子路）。

全 mock tmp（FakeBackend 假后端 + sim 事件流注入 + tmp run_dir + dwell 0）：
- 四路分派（gb42590/distance/custom/emc）各就各位互不串台（monkeypatch 计数）；
- distance：真 map_distance_to_loss 档计划 + 每档 judge_min_samples 个样本拉取计数
  （sim 事件按 samples_per_event=1 精确配给，拉空即 n_samples 如实）；
- custom：ladder 参数/dwell 透传 + failure_cb 判据接线同 gb 口径（jsr=+10 →
  悬崖模型 per≈0.5 ≥ 0.10 判失效）；
- ScenarioError（ValueError 子类）域：未知/缺失 scenario_type、ctx 缺 scenario、
  非 dict 形状；统一返回键集 {'status','result','streams_note'} 与结果嵌套透传。
"""
from __future__ import annotations

import csv
import json

import pytest

import src.run_demo.execute_scenario as es_mod
from src.run_demo.execute_scenario import ScenarioError, execute_scenario

RESULT_KEYS = {"status", "result", "streams_note"}
#: R108②：distance 结果增 insufficient_count（样本不足/衰减不可达档计数——
# KPI/result/events 三处一致的 result 落点，完成不静默）。
DISTANCE_RESULT_KEYS = {"status", "distance_plan", "kpi_rows", "insufficient_count"}
#: 缺省衰减可达域顶 50dB（粗 30 + 细 20）——60dB 档即不可达见证点。
MODEL_PARAMS = {"d0_m": 1.0, "l0_db": 20.0, "n": 2.0, "x_sigma": 0.0}


class FakeBackend:
    """发射/衰减假后端：set_attenuation 记档值，stop_tx 供停发射链路。"""

    def __init__(self):
        self.att_calls: list[float] = []
        self.start_calls = 0
        self.stop_calls = 0

    def start_tx(self, iq_blocks, effects=None):
        self.start_calls += 1

    def set_attenuation(self, db):
        self.att_calls.append(float(db))

    def stop_tx(self):
        self.stop_calls += 1
        return {"status": "stopped"}


def sim_events(n, jsr=-20.0):
    """sim 注入事件流（jsr_db 直给口径；samples_per_event=1 时一事件一样本）。"""
    return [{"type": "power_step", "jsr_db": jsr, "ts": float(i)} for i in range(n)]


def make_ctx(tmp_path, scenario=None, backend=None, n_events=16, jsr=-20.0, **extra):
    ctx = {
        "run_dir": str(tmp_path),
        "backend": backend if backend is not None else FakeBackend(),
        "scenario": scenario,
        "dut": {"source": "sim", "samples_per_event": 1},
        "sim_events": sim_events(n_events, jsr=jsr),
        "link_power_db": -20.0,
    }
    ctx.update(extra)
    return ctx


def gb_scenario(**over):
    scenario = {"scenario_type": "gb42590", "style": "noise", "fs": 1e6}
    scenario.update(over)
    return scenario


def distance_scenario(distances, **over):
    scenario = {
        "scenario_type": "distance",
        "distances": list(distances),
        "model_params": dict(MODEL_PARAMS),
    }
    scenario.update(over)
    return scenario


def custom_scenario(**over):
    scenario = {
        "scenario_type": "custom",
        "ladder": {"start_db": -6.0, "step_db": 3.0, "max_steps": 2},
        "dwell_s": 0.0,
        "judge_min_samples": 2,
    }
    scenario.update(over)
    return scenario


# ---------- ① gb42590 分派：透传 + 键集 + ctx['scenario'] 回落 ----------


def test_gb42590_dispatch_passthrough(tmp_path, monkeypatch):
    sentinel = {
        "status": "failed",
        "plan": {"steps": [{"deep": [1, 2, 3]}]},
        "failure_levels": [{"k": "v"}],
        "steps_executed": 2,
        "baseline": {"passed": True},
        "stopped_at": 1,
        "note": "x",
    }
    calls = []

    def fake_gb(ctx, scenario):
        calls.append((ctx, scenario))
        return sentinel

    monkeypatch.setattr(es_mod, "execute_gb42590_protocol", fake_gb)
    scenario = gb_scenario()
    out = execute_scenario(make_ctx(tmp_path, scenario), scenario)

    assert len(calls) == 1
    assert calls[0][1] is scenario  # 分派入参即原 scenario 对象
    assert out["result"] is sentinel  # 结果原对象透传（嵌套完整）
    assert out["status"] == "failed"  # 外层状态取内层 status
    assert set(out) == RESULT_KEYS
    assert isinstance(out["streams_note"], str)
    assert "record_run_streams" in out["streams_note"]


def test_gb42590_scenario_falls_back_to_ctx(tmp_path, monkeypatch):
    count = {"n": 0}

    def fake_gb(ctx, scenario):
        count["n"] += 1
        assert scenario["scenario_type"] == "gb42590"
        return {"status": "completed"}

    monkeypatch.setattr(es_mod, "execute_gb42590_protocol", fake_gb)
    out = execute_scenario(make_ctx(tmp_path, gb_scenario()))  # scenario 参数缺省
    assert count["n"] == 1
    assert out["status"] == "completed"


# ---------- ② distance 分派：档计划 + 每档采样计数 ----------


def test_distance_dispatch_plan_and_per_step_sampling(tmp_path):
    backend = FakeBackend()
    # 2 个可达档 × 每档 3 样本 = 6 事件（samples_per_event=1，恰好配给不冗余）
    ctx = make_ctx(tmp_path, backend=backend, n_events=6)
    scenario = distance_scenario([1.0, 10.0], judge_min_samples=3)
    out = execute_scenario(ctx, scenario)

    assert out["status"] == "completed"
    res = out["result"]
    assert set(res) == DISTANCE_RESULT_KEYS
    plan = res["distance_plan"]
    assert [p["d_m"] for p in plan["points"]] == [1.0, 10.0]
    assert [p["loss_db"] for p in plan["points"]] == pytest.approx([20.0, 40.0])
    assert plan["unreachable_count"] == 0

    rows = res["kpi_rows"]
    assert len(rows) == 2  # 每可达档一行
    assert [r["n_samples"] for r in rows] == [3, 3]  # 每档恰拉 judge_min_samples 个样本
    assert [r["d_m"] for r in rows] == [1.0, 10.0]
    assert [r["judge_per_mean"] for r in rows] == pytest.approx([0.0, 0.0])  # jsr=-20 无退化
    assert backend.att_calls == [20.0, 40.0]  # 逐档衰减下发（实达值口径）
    assert "distance" in out["streams_note"]


def test_distance_unreachable_point_skipped(tmp_path):
    backend = FakeBackend()
    ctx = make_ctx(tmp_path, backend=backend, n_events=4)  # 仅够 1 可达档 × 4 样本
    scenario = distance_scenario([1.0, 100.0], judge_min_samples=4)  # 100m→60dB 超域
    out = execute_scenario(ctx, scenario)

    res = out["result"]
    plan = res["distance_plan"]
    assert plan["points"][1]["reachable"] is False
    assert plan["points"][1]["combo"] is None
    assert plan["unreachable_count"] == 1
    assert len(res["kpi_rows"]) == 1  # 不可达点不产 KPI 行
    assert res["kpi_rows"][0]["n_samples"] == 4
    assert backend.att_calls == [20.0]  # 不可达档不下发衰减
    assert out["status"] == "completed"  # 容忍口径：跳过不抛


def test_distance_unreachable_point_emits_skipped_event(tmp_path):
    """体验E 回归：计划级不可达点（超衰减器可达域）不再静默——

    落 type='distance_step_skipped' 事件（reason 携 map hint 与可达域，
    reachable_min/max_db 与下发口径分歧的跳档事件同形状）；可达档照常执行。
    修复前该点直接 continue，events.jsonl 无任何痕迹。
    """
    backend = FakeBackend()
    ctx = make_ctx(tmp_path, backend=backend, n_events=4)
    scenario = distance_scenario([1.0, 100.0], judge_min_samples=4)  # 100m→60dB 超域
    out = execute_scenario(ctx, scenario)

    assert out["status"] == "completed"
    with open(tmp_path / "events.jsonl", encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    skipped = [e for e in events if e.get("type") == "distance_step_skipped"]
    assert len(skipped) == 1
    assert skipped[0]["d_m"] == 100.0
    assert skipped[0]["point_index"] == 1
    assert "可达域" in skipped[0]["reason"]  # reason 含可达域（map hint+域区间）
    assert skipped[0]["reachable_min_db"] == 0.0
    assert skipped[0]["reachable_max_db"] == pytest.approx(50.0)  # 粗30+细20 缺省域顶
    # 可达档照常执行；不可达档不下发衰减
    assert [e["d_m"] for e in events if e.get("type") == "distance_step"] == [1.0]
    assert backend.att_calls == [20.0]


def test_distance_negative_loss_point_emits_skipped_event(tmp_path):
    """体验E 回归（负损耗支线）：X_σ 把损耗拉到 0 以下的不可达点同样留痕。"""
    scenario = distance_scenario(
        [1.0],
        judge_min_samples=2,
        model_params={"d0_m": 1.0, "l0_db": 2.0, "n": 0.5, "x_sigma": 30.0, "base_seed": 0},
    )  # base_seed=0：X_σ 抽样把损耗拉到 −3.52dB（负损耗无档位可表达）
    out = execute_scenario(make_ctx(tmp_path, n_events=2), scenario)
    assert out["status"] == "completed"
    assert out["result"]["distance_plan"]["unreachable_count"] == 1  # 抽样后损耗为负
    with open(tmp_path / "events.jsonl", encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    skipped = [e for e in events if e.get("type") == "distance_step_skipped"]
    assert len(skipped) == 1
    assert "可达域" in skipped[0]["reason"]  # 负损耗支线 reason 亦含可达域区间
    assert skipped[0]["reachable_max_db"] == pytest.approx(50.0)


def test_distance_sample_source_exhaustion_counted_honestly(tmp_path):
    backend = FakeBackend()
    ctx = make_ctx(tmp_path, backend=backend, n_events=2)  # 源仅 2 样本 < 每档 5
    scenario = distance_scenario([1.0], judge_min_samples=5)
    out = execute_scenario(ctx, scenario)
    row = out["result"]["kpi_rows"][0]
    assert row["n_samples"] == 2  # 耗尽如实计，不补不造
    # R108②：源耗尽不再静默——insufficient 事件（reason=source_exhausted）+
    # result 计数 + streams_note 三处一致，状态仍 completed（完成不静默口径）
    assert out["result"]["insufficient_count"] == 1
    assert "样本不足" in out["streams_note"]
    with open(tmp_path / "events.jsonl", encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    shorted = [e for e in events if e.get("type") == "distance_step_insufficient"]
    assert len(shorted) == 1
    assert shorted[0]["reason"] == "source_exhausted"
    assert shorted[0]["n_samples"] == 2 and shorted[0]["judge_min_samples"] == 5


# ---------- ②b B21 中#2/低#3：distance 落盘 + 标定反杀跳档 ----------


def test_b21_mid2_distance_step_events_and_kpi_csv_written(tmp_path):
    """中#2 回归：每可达档一条 distance_step 事件 + kpi.csv 逐档追加行。

    kpi.csv 列映射 record_run_streams 表头：per/judge_per 两列填 judge_per_mean，
    link='distance'，per_note 携档位溯源（d/loss/att/n）。
    """
    backend = FakeBackend()
    ctx = make_ctx(tmp_path, backend=backend, n_events=6)
    scenario = distance_scenario([1.0, 10.0], judge_min_samples=3)
    execute_scenario(ctx, scenario)

    # a) events.jsonl：每档一条 distance_step（d_m/loss_db/attenuation/judge_per_mean）
    with open(tmp_path / "events.jsonl", encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    steps = [e for e in events if e.get("type") == "distance_step"]
    assert [e["d_m"] for e in steps] == [1.0, 10.0]
    assert [e["loss_db"] for e in steps] == pytest.approx([20.0, 40.0])
    assert all(
        set(("d_m", "loss_db", "attenuation", "judge_per_mean")) <= set(e) for e in steps
    )
    assert steps[0]["attenuation"]["achieved_db"] == pytest.approx(20.0)
    # B63/F1：distance 事件 attenuation.target_db 不再是 None（=该档衰减请求）
    assert steps[0]["attenuation"]["target_db"] == pytest.approx(20.0)
    assert steps[1]["attenuation"]["target_db"] == pytest.approx(40.0)

    # b) kpi.csv：表头（裸目录自动补）+ 逐档行，列映射到 KPI_HEADER
    with open(tmp_path / "kpi.csv", encoding="utf-8") as handle:
        lines = [line for line in handle.read().splitlines() if line]
    assert lines[0].split(",")[:3] == ["timestamp_ms", "link", "source"]
    rows = [line.split(",") for line in lines[1:]]
    assert len(rows) == 2
    header = lines[0].split(",")
    assert all(r[header.index("link")] == "distance" for r in rows)
    assert all(
        r[header.index("per")] == r[header.index("judge_per")] for r in rows
    )  # per/judge_per 列同填 judge_per_mean
    assert all("distance_step" in r[header.index("per_note")] for r in rows)


def test_b21_low3_attenuator_cal_shrunk_domain_skips_step_not_raises(tmp_path):
    """低#3 回归（R108② 语义改写）：ctx['attenuator_cal'] 缩域致下发超域 →
    跳档+distance_step_insufficient(reason='attenuation_unreachable') 事件，不抛。

    计划按标称口径（model_params 无 cal_table）：d=20m→46.02dB 可达（≤50）；
    下发回落 ctx['attenuator_cal']（细档实际值钳 10dB → 可达域顶 40dB）→
    46.02dB 超域 → AttenuationError 被 _run_distance 消化为跳档。B21 低#3 修复
    时落 distance_step_skipped；R108② 把下发级衰减不可达重分类为
    distance_step_insufficient（reason 区分 源耗尽/衰减不可达——该档零样本即
    "样本不足"的一支），事件携带可达域结构化字段，后续档继续执行。
    """
    backend = FakeBackend()
    shrunk_cal = {float(step): float(min(step, 10)) for step in range(0, 21)}
    ctx = make_ctx(
        tmp_path, backend=backend, n_events=6, attenuator_cal=shrunk_cal
    )
    scenario = distance_scenario([1.0, 20.0], judge_min_samples=3)
    out = execute_scenario(ctx, scenario)  # 修复前此处 AttenuationError 反杀整跑

    assert out["status"] == "completed"
    rows = out["result"]["kpi_rows"]
    assert [r["d_m"] for r in rows] == [1.0]  # 缩域档跳过不产 KPI 行
    assert out["result"]["insufficient_count"] == 1  # R108②：result 计数在册
    assert backend.att_calls == [30.0]  # 20dB 档按缩域标定择粗档接入（|20-30| 最小残差）

    with open(tmp_path / "events.jsonl", encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    shorted = [e for e in events if e.get("type") == "distance_step_insufficient"]
    assert len(shorted) == 1
    assert shorted[0]["reason"] == "attenuation_unreachable"  # R108②：reason 区分
    assert shorted[0]["d_m"] == 20.0
    assert "可达域" in shorted[0]["detail"]  # detail 含可达域（exc 消息承接）
    assert shorted[0]["reachable_max_db"] == pytest.approx(40.0)
    assert [e["d_m"] for e in events if e.get("type") == "distance_step"] == [1.0]
    # 旧 distance_step_skipped 只承载计划级不可达（map 标记）——本用例不再出现
    assert [e for e in events if e.get("type") == "distance_step_skipped"] == []


# ---------- ③ custom 分派：ladder 透传（dwell/参数）+ 判据接线同 gb 口径 ----------


def test_custom_dispatch_ladder_passthrough_and_failure_cb_wiring(
    tmp_path, monkeypatch
):
    captured = {}

    def fake_ladder(ctx, ladder_params, failure_cb=None, dwell_s=1.0, link_power_db=0.0):
        captured.update(
            ladder_params=ladder_params,
            failure_cb=failure_cb,
            dwell_s=dwell_s,
            link_power_db=link_power_db,
        )
        return {
            "executed": [],
            "stopped_at": None,
            "reason": "complete",
            "plan": {"steps": []},
            "stop_result": {"status": "stopped"},
        }

    monkeypatch.setattr(es_mod, "run_power_ladder", fake_ladder)
    scenario = custom_scenario(dwell_s=0.25, judge_min_samples=4)
    # jsr=+10 → 悬崖模型 per≈0.5 ≥ 0.10：判据回调应判失效（gb 同口径见证）
    ctx = make_ctx(tmp_path, scenario=scenario, n_events=4, jsr=10.0)
    out = execute_scenario(ctx, scenario)

    assert captured["dwell_s"] == 0.25  # dwell 透传
    assert captured["ladder_params"] == scenario["ladder"]  # ladder 参数透传
    assert captured["link_power_db"] == -20.0  # ctx 阶梯基准透传
    assert callable(captured["failure_cb"])
    verdict = captured["failure_cb"]({"step": 0, "target_db": -6.0})
    assert verdict["failed"] is True  # 判据接线同 gb：拉样→归一聚合→check_failure
    assert out["status"] == "completed"  # fake reason=complete
    assert out["result"]["reason"] == "complete"


def test_custom_real_ladder_end_to_end(tmp_path):
    """自定义梯度端到端。R200（演进轮⑭ B101，2026-11-25 如实改写）：阶梯返回键集由五键
    增为七键——多 levels_scanned（实际扫描档数）与 stopped_early（新 run 恒 False）；本例
    判据永不失效、两档全部执行，两键取值 2／False。"""
    backend = FakeBackend()
    ctx = make_ctx(tmp_path, backend=backend, n_events=4)  # jsr=-20 永不失效
    out = execute_scenario(ctx, custom_scenario())

    res = out["result"]
    assert set(res) == {
        "executed",
        "stopped_at",
        "reason",
        "plan",
        "stop_result",
        "levels_scanned",  # R200 增键
        "stopped_early",  # R200 增键
    }
    assert res["reason"] == "max_steps"
    assert len(res["executed"]) == 2
    assert res["levels_scanned"] == len(res["executed"]) == 2  # R200：两档都走到判据
    assert res["stopped_early"] is False  # R200：新 run 不早停
    assert res["executed"][0]["target_db"] == -6.0
    assert res["executed"][0]["dwell_s"] == 0.0  # dwell 透传进档记录
    assert backend.att_calls == [6.0, 3.0]  # |target| 衰减逐档下发
    assert out["status"] == "completed"
    assert "custom" in out["streams_note"]


def test_custom_failure_reason_maps_to_failed_status(tmp_path, monkeypatch):
    def fake_ladder(ctx, ladder_params, failure_cb=None, dwell_s=1.0, link_power_db=0.0):
        return {"executed": [{}], "stopped_at": 0, "reason": "failure",
                "plan": {}, "stop_result": {}}

    monkeypatch.setattr(es_mod, "run_power_ladder", fake_ladder)
    out = execute_scenario(
        make_ctx(tmp_path), custom_scenario()
    )
    assert out["status"] == "failed"


def test_custom_invalid_threshold_rejected_before_ladder(tmp_path, monkeypatch):
    count = {"n": 0}

    def fake_ladder(*args, **kwargs):
        count["n"] += 1
        return {}

    monkeypatch.setattr(es_mod, "run_power_ladder", fake_ladder)
    with pytest.raises(ValueError):  # check_failure 发射前预检（per_threshold 域 (0,1]）
        execute_scenario(
            make_ctx(tmp_path), custom_scenario(per_threshold=0)
        )
    assert count["n"] == 0  # 预检即拒：ladder 未被触达


def test_custom_dwell_falls_back_to_ctx(tmp_path, monkeypatch):
    captured = {}

    def fake_ladder(ctx, ladder_params, failure_cb=None, dwell_s=1.0, link_power_db=0.0):
        captured["dwell_s"] = dwell_s
        return {"reason": "complete"}

    monkeypatch.setattr(es_mod, "run_power_ladder", fake_ladder)
    scenario = custom_scenario()  # scenario 不给 dwell_s
    del scenario["dwell_s"]
    execute_scenario(make_ctx(tmp_path, dwell_s=0.5), scenario)
    assert captured["dwell_s"] == 0.5  # 两级回落 scenario > ctx > 缺省


# ---------- ④ emc 分派：透传 ----------


def test_emc_dispatch_passthrough(tmp_path, monkeypatch):
    sentinel = {
        "points": [{"freq_hz": 1e6, "power_dbm": -120.0, "nested": {"deep": [1]}}],
        "n_points": 1,
        "n_spurious": 0,
        "simulated": True,
    }
    calls = []

    def fake_emc(ctx, scenario):
        calls.append((ctx, scenario))
        return sentinel

    monkeypatch.setattr(es_mod, "run_emc_sweep", fake_emc)
    scenario = {"scenario_type": "emc", "band": "cispr_a"}
    out = execute_scenario(make_ctx(tmp_path, scenario), scenario)

    assert len(calls) == 1
    assert out["result"] is sentinel  # 嵌套透传完整
    assert out["status"] == "completed"
    assert set(out) == RESULT_KEYS
    assert "emc" in out["streams_note"]


# ---------- ④b R68 emc 子类型分派：conduction/radiation/sweep/缺省 sweep ----------


def _emc_fakes(monkeypatch, counters, seen):
    """三路 emc 编排器假件：各记调用次数+捕获 scenario，返回形态真实负载
    （readings/spectrum/points——streams_note 子类型回推口径的判形基元）。"""
    payloads = {
        "conduction": {"readings": [{"freq_hz": 10e6, "power_dbuv": 30.0}]},
        "radiation": {"spectrum": {"freqs": [1e8], "power_db": [-40.0]}},
        "sweep": {"points": [{"freq_hz": 1e6, "power_dbm": -100.0}]},
    }
    targets = {
        "conduction": es_mod.run_emc_conduction_sim,
        "radiation": es_mod.run_emc_radiation_sim,
        "sweep": es_mod.run_emc_sweep,
    }
    for flow, target in targets.items():
        monkeypatch.setattr(
            es_mod,
            target.__name__,
            _make_emc_fake(flow, counters, seen, payloads[flow]),
        )


def _make_emc_fake(flow, counters, seen, payload):
    def _fake(ctx, scenario):
        counters[flow] = counters.get(flow, 0) + 1
        seen[flow] = scenario
        return payload

    return _fake


def test_emc_subtype_dispatch_conduction_radiation_sweep(tmp_path, monkeypatch):
    """R68 快速通道：scenario['emc_flow'] 三路分派互不串台——conduction→
    run_emc_conduction_sim、radiation→run_emc_radiation_sim、sweep→
    run_emc_sweep（ctx/scenario 原样透传）；strip().lower() 归一；streams_note
    按结果形状回推子类型（readings/spectrum/points）。"""
    counters: dict = {}
    seen: dict = {}
    _emc_fakes(monkeypatch, counters, seen)
    for raw_flow in ("conduction", "Radiation", "  SWEEP  "):
        flow = raw_flow.strip().lower()
        scenario = {"scenario_type": "emc", "emc_flow": raw_flow, "freq_hz": 10e6}
        out = execute_scenario(make_ctx(tmp_path, scenario), scenario)
        assert out["status"] == "completed"
        assert f"emc_flow={flow}" in out["streams_note"]  # 子类型回推上注
    assert counters == {"conduction": 1, "radiation": 1, "sweep": 1}  # 互不串台
    # scenario 原样透传（emc_flow 键与流程参数都在——各 sim 自取所需）
    assert seen["conduction"]["emc_flow"] == "conduction"
    assert seen["conduction"]["freq_hz"] == 10e6


def test_emc_subtype_default_sweep_keeps_legacy_behavior(tmp_path, monkeypatch):
    """缺省子类型=sweep：无 emc_flow 键→run_emc_sweep（既有行为不变），scenario
    原样（不注入缺省键）。"""
    calls = []

    def fake_sweep(ctx, scenario):
        calls.append(scenario)
        return {"points": []}

    monkeypatch.setattr(es_mod, "run_emc_sweep", fake_sweep)
    out = execute_scenario(
        make_ctx(tmp_path), {"scenario_type": "emc", "band": "cispr_a"}
    )
    assert out["status"] == "completed"
    assert len(calls) == 1
    assert calls[0] == {"scenario_type": "emc", "band": "cispr_a"}  # 原样透传
    assert "emc_flow=sweep" in out["streams_note"]  # 缺省口径上注


def test_emc_subtype_params_channel_and_top_level_priority(tmp_path, monkeypatch):
    """scenario['params'] 通道内 emc_flow 键同样消费（薄载荷透传口径）；显式
    顶层键优先于 params 通道。"""
    counters: dict = {}
    seen: dict = {}
    _emc_fakes(monkeypatch, counters, seen)
    # params 通道：params.emc_flow=radiation → radiation 路
    execute_scenario(
        make_ctx(tmp_path),
        {"scenario_type": "emc", "params": {"emc_flow": "radiation"}},
    )
    assert counters == {"radiation": 1}
    # 顶层显式键优先：emc_flow=conduction 盖过 params 内 sweep
    execute_scenario(
        make_ctx(tmp_path),
        {
            "scenario_type": "emc",
            "emc_flow": "conduction",
            "params": {"emc_flow": "sweep"},
        },
    )
    assert counters == {"radiation": 1, "conduction": 1}


def test_emc_subtype_unknown_flow_rejected(tmp_path):
    """未知 emc_flow → ScenarioError（发射前拒，在册清单进错误信息）。"""
    with pytest.raises(ScenarioError, match="未知 emc_flow"):
        execute_scenario(
            make_ctx(tmp_path), {"scenario_type": "emc", "emc_flow": "bogus"}
        )
    with pytest.raises(ScenarioError, match="未知 emc_flow"):  # 非 str 同拒
        execute_scenario(
            make_ctx(tmp_path), {"scenario_type": "emc", "emc_flow": 42}
        )


# ---------- ⑤ ScenarioError 域：未知类型 / 缺类型 / 缺 scenario / 形状错 ----------


def test_unknown_scenario_type_rejected(tmp_path):
    ctx = make_ctx(tmp_path)
    with pytest.raises(ScenarioError) as excinfo:
        execute_scenario(ctx, {"scenario_type": "quantum"})
    assert "quantum" in str(excinfo.value)
    assert isinstance(excinfo.value, ValueError)  # ScenarioError 是 ValueError 子类


def test_missing_scenario_type_defaults_gb42590_not_rejected(tmp_path):
    """契约更新：scenario_type 缺失不再拒——缺省 gb42590 分派（gb 内部再校验其余形状）。"""
    import src.run_demo.execute_scenario as es

    calls = []
    orig = es.execute_gb42590_protocol
    es.execute_gb42590_protocol = lambda ctx, sc: calls.append(1) or {"status": "completed"}
    try:
        out = execute_scenario(make_ctx(tmp_path), {"style": "noise"})
    finally:
        es.execute_gb42590_protocol = orig
    assert calls == [1] and out["status"] == "completed"


def test_ctx_missing_scenario_rejected(tmp_path):
    ctx = make_ctx(tmp_path)
    ctx.pop("scenario")
    with pytest.raises(ScenarioError):
        execute_scenario(ctx)  # 两路皆缺（参数缺省 + ctx 缺键）
    with pytest.raises(ScenarioError):
        execute_scenario(ctx, None)


def test_non_dict_shapes_rejected(tmp_path):
    with pytest.raises(ScenarioError):
        execute_scenario("not-a-ctx", gb_scenario())  # ctx 非 dict
    with pytest.raises(ScenarioError):
        execute_scenario(make_ctx(tmp_path), "not-a-scenario")  # scenario 非 dict
    with pytest.raises(ScenarioError):
        execute_scenario(
            make_ctx(tmp_path), {"scenario_type": 42}
        )  # scenario_type 非 str


# ---------- ⑥ 分派不串台 + 入参优先级 ----------


def test_dispatch_no_crosstalk(tmp_path, monkeypatch):
    counters = {"gb": 0, "ladder": 0, "emc": 0}
    monkeypatch.setattr(
        es_mod, "execute_gb42590_protocol",
        lambda ctx, scenario: counters.__setitem__("gb", counters["gb"] + 1)
        or {"status": "completed"},
    )
    monkeypatch.setattr(
        es_mod, "run_power_ladder",
        lambda ctx, p, failure_cb=None, dwell_s=1.0, link_power_db=0.0:
        counters.__setitem__("ladder", counters["ladder"] + 1) or {"reason": "complete"},
    )
    monkeypatch.setattr(
        es_mod, "run_emc_sweep",
        lambda ctx, scenario: counters.__setitem__("emc", counters["emc"] + 1)
        or {"points": []},
    )

    # a) gb42590 场景：只触 gb 编排器
    execute_scenario(make_ctx(tmp_path), gb_scenario())
    assert counters == {"gb": 1, "ladder": 0, "emc": 0}

    # b) distance 场景（真 map 路径）：三个兄弟编排器零调用
    execute_scenario(make_ctx(tmp_path, n_events=4), distance_scenario([1.0, 10.0]))
    assert counters == {"gb": 1, "ladder": 0, "emc": 0}

    # c) custom 场景：只触 ladder
    execute_scenario(make_ctx(tmp_path), custom_scenario())
    assert counters == {"gb": 1, "ladder": 1, "emc": 0}

    # d) emc 场景：只触 emc
    execute_scenario(make_ctx(tmp_path), {"scenario_type": "emc"})
    assert counters == {"gb": 1, "ladder": 1, "emc": 1}


def test_direct_scenario_param_overrides_ctx_scenario(tmp_path, monkeypatch):
    counters = {"gb": 0, "emc": 0}
    monkeypatch.setattr(
        es_mod, "execute_gb42590_protocol",
        lambda ctx, scenario: counters.__setitem__("gb", counters["gb"] + 1)
        or {"status": "completed"},
    )
    monkeypatch.setattr(
        es_mod, "run_emc_sweep",
        lambda ctx, scenario: counters.__setitem__("emc", counters["emc"] + 1)
        or {"points": []},
    )
    ctx = make_ctx(tmp_path, scenario={"scenario_type": "emc"})  # ctx 里是 emc
    execute_scenario(ctx, gb_scenario())  # 直给 gb —— 直给优先
    assert counters == {"gb": 1, "emc": 0}


def test_scenario_type_normalization(tmp_path, monkeypatch):
    count = {"n": 0}

    def fake_gb(ctx, scenario):
        count["n"] += 1
        return {"status": "completed"}

    monkeypatch.setattr(es_mod, "execute_gb42590_protocol", fake_gb)
    scenario = gb_scenario()
    scenario["scenario_type"] = "  GB42590  "  # strip+lower 归一
    out = execute_scenario(make_ctx(tmp_path, scenario), scenario)
    assert count["n"] == 1
    assert out["status"] == "completed"


def test_scenario_type_defaults_to_gb42590_when_missing():
    """缺 scenario_type 的最小场景（README 必填五项）→缺省走 gb42590 分派不出 ScenarioError。"""
    import src.run_demo.execute_scenario as es

    called = {}
    es_execute = es.execute_gb42590_protocol
    es.execute_gb42590_protocol = lambda ctx, sc: called.setdefault("r", {"status": "completed"}) or called["r"]
    try:
        out = es.execute_scenario(
            {"run_dir": "/tmp", "backend": None, "scenario": {}},
            {"style": "tone", "fs": 1e6, "bands": [[2400, 2483.5]],
             "shielded_box": True, "dut_scope": "self_built"},
        )
    finally:
        es.execute_gb42590_protocol = es_execute
    assert called.get("r") is not None and out["status"] == "completed"


# ---------- ⑦ R108：distance sim 每档重开（无显式事件源）+ 距离-JSR 耦合 ----------


def test_r108_distance_sim_reopen_per_step_supply_and_monotonic_per(tmp_path):
    """R108①③：sim 无显式事件源（ctx 不带 sim_events）→ 每档重开按需供给——
    三档（1/3/7m，l0=30 同 demo_distance 口径）各 n_samples==judge_min_samples、
    judge_per_mean 随 loss 单调爬升且不再全 0（JSR=loss−l0 链路预算：0/9.54/16.9dB
    → judge 0.0/0.4/1.0 量化档）；样本级 jsr_db 逐档=loss−l0（链路预算注记）。"""
    backend = FakeBackend()
    ctx = {
        "run_dir": str(tmp_path),
        "backend": backend,
        "scenario": None,
        "dut": {"source": "sim", "samples_per_event": 2},
        "sim_events": None,  # 不在 ctx 显式给（dict 带键 None=无源）→ 每档重开
    }
    del ctx["sim_events"]  # 键整个不在场（_run_distance 判据：ctx.get(...) is None）
    scenario = distance_scenario(
        [1.0, 3.0, 7.0],
        judge_min_samples=4,
        model_params={"d0_m": 1.0, "l0_db": 30.0, "n": 2.0, "x_sigma": 0.0},
    )
    out = execute_scenario(ctx, scenario)

    assert out["status"] == "completed"
    rows = out["result"]["kpi_rows"]
    assert len(rows) == 3  # 三档全可达（loss 30/39.54/46.9 ≤ 50 域顶）
    assert all(r["n_samples"] == 4 for r in rows)  # 每档恰供 judge_min_samples（R108①）
    per_means = [r["judge_per_mean"] for r in rows]
    assert per_means[0] < per_means[1] < per_means[2]  # 随 loss 单调爬升（R108③）
    assert any(p > 0.0 for p in per_means)  # 不再全 0（验收原文）
    assert per_means == pytest.approx([0.0, 0.4, 1.0])  # 量化档对拍（err=round(10·per)）
    assert out["result"]["insufficient_count"] == 0  # 每档重开容量恰供，无不足
    # 衰减逐档下发照旧（loss 即请求，无基线；39.54→40、46.9→47=30+17 残差最小）
    assert backend.att_calls == pytest.approx([30.0, 40.0, 47.0])
    # 每档重开的档事件经 simulate_link_degradation 落 jsr（loss−l0）与链路预算注记：
    # 通过 judge 窗样本间接断言（per 均值已对拍）；再用最小重放核 jsr 数值本身——
    # 直接构造一档事件走 simulate_link_degradation（同一推导路径 _derive_jsr）。
    from src.simulate_link_degradation.simulate_link_degradation import (
        simulate_link_degradation,
    )

    step_event = {"type": "distance_step", "loss_db": 39.542, "l0_db": 30.0, "ts": 1.0}
    sample = next(simulate_link_degradation([step_event], samples_per_event=1))
    assert sample["jsr_db"] == pytest.approx(9.542)  # loss−l0 链路预算（R108③）
    assert sample["jsr_note"] == "link_budget_from_loss"


def test_r108_distance_sim_reopen_100m_skip_unchanged(tmp_path):
    """R108 验收锚：1/3/7+100m——100 米计划级 skip 不变（distance_step_skipped
    事件 + unreachable_count，每档重开供给不扰计划级跳档口径）。"""
    ctx = {
        "run_dir": str(tmp_path),
        "backend": FakeBackend(),
        "scenario": None,
        "dut": {"source": "sim", "samples_per_event": 2},
    }
    scenario = distance_scenario(
        [1.0, 3.0, 7.0, 100.0],
        judge_min_samples=4,
        model_params={"d0_m": 1.0, "l0_db": 30.0, "n": 2.0, "x_sigma": 0.0},
    )
    out = execute_scenario(ctx, scenario)
    plan = out["result"]["distance_plan"]
    assert plan["unreachable_count"] == 1  # 100m→70dB 超域
    assert len(out["result"]["kpi_rows"]) == 3  # 其余三档照常
    with open(tmp_path / "events.jsonl", encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    skipped = [e for e in events if e.get("type") == "distance_step_skipped"]
    assert len(skipped) == 1 and skipped[0]["d_m"] == 100.0
    assert "可达域" in skipped[0]["reason"]


def test_r108_distance_explicit_sim_events_still_shared_finite_source(tmp_path):
    """R108①分型：显式 sim_events 在场（ctx 携带）→ 共享迭代器单开语义保持——
    事件电平（jsr_db 直给）照旧消费，耗尽如实计 n_samples 并落 insufficient
    （源耗尽分支的另一入口；与每档重开互不串台）。"""
    backend = FakeBackend()
    ctx = make_ctx(tmp_path, backend=backend, n_events=3, jsr=-20.0)  # 显式 3 事件
    scenario = distance_scenario([1.0, 10.0], judge_min_samples=4)
    out = execute_scenario(ctx, scenario)
    rows = out["result"]["kpi_rows"]
    assert [r["n_samples"] for r in rows] == [3, 0]  # 首档耗 3、次档 0（共享单开）
    assert [r["judge_per_mean"] for r in rows] == [0.0, None]  # jsr=-20 无退化/空窗 None
    assert out["result"]["insufficient_count"] == 2  # 两档均不足（3<4、0<4）


def test_r109_distance_baseline_overlay_pushes_step_unreachable(tmp_path):
    """R109×R108：固定衰减基线叠加后请求=loss+基线，超域档落
    distance_step_insufficient(reason='attenuation_unreachable')，可达档
    attenuation 记账带 fixed_atten_db 且 achieved=loss+基线（叠加口径如实）。"""
    backend = FakeBackend()
    ctx = make_ctx(tmp_path, backend=backend, n_events=6, fixed_atten_db=15.0)
    # loss：1m→20（+15=35 可达）、10m→40（+15=55 超域顶 50 → 不可达）
    scenario = distance_scenario([1.0, 10.0], judge_min_samples=3)
    out = execute_scenario(ctx, scenario)

    assert out["status"] == "completed"
    rows = out["result"]["kpi_rows"]
    assert [r["d_m"] for r in rows] == [1.0]  # 叠加后超域档不产 KPI 行
    att = rows[0]["attenuation"]
    assert att["achieved_db"] == pytest.approx(35.0)  # 实达=档位 20+基线 15（叠加口径）
    assert att["residual_db"] == pytest.approx(0.0)
    assert att["target_db"] == pytest.approx(35.0)  # B63/F1：KPI 行亦有请求值（20+15）
    assert att["fixed_atten_db"] == pytest.approx(15.0)  # R109：基线列随档回溯
    assert out["result"]["insufficient_count"] == 1
    with open(tmp_path / "events.jsonl", encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    shorted = [e for e in events if e.get("type") == "distance_step_insufficient"]
    assert len(shorted) == 1 and shorted[0]["reason"] == "attenuation_unreachable"
    assert shorted[0]["d_m"] == 10.0
    assert "基线" in shorted[0]["detail"]  # 超域消息注明含基线（叠加可回溯）
    # attenuation 事件体：target_db=叠加后请求值 35（档位 20+基线 15，可回溯）
    att_events = [e for e in events if e.get("type") == "attenuation"]
    assert att_events[0]["target_db"] == pytest.approx(35.0)
    assert att_events[0]["fixed_atten_db"] == pytest.approx(15.0)
    # 可达档 distance_step 事件的 attenuation 子对象同样带基线列（0 也带口径的 >0 支）
    steps = [e for e in events if e.get("type") == "distance_step"]
    assert steps[0]["attenuation"]["fixed_atten_db"] == pytest.approx(15.0)
    assert steps[0]["attenuation"]["target_db"] == pytest.approx(35.0)  # B63/F1


def test_r136_distance_assemble_log_passthrough_duck_typed(monkeypatch):
    """R136（B75）→ 域三十一 R137 新语义改写（签名变三元组，调用处适配）：
    装配期零发射（start_tx 不再于 _assemble 触达），鸭子判据发射 kwargs 经
    tx_payload 携带——有 last_tx_stats 的后端（b210 鸭子判据，R96 get_tx_gain
    同构）payload['tx_kwargs']={'log': ctx['log']}；sim 形态 payload
    ['tx_kwargs']=={}（零关键字——SimBackend.start_tx 无该参数，log=None 关键字
    同样 TypeError；kwargs 形态断言不变，消费时点移档循环）。附档循环发射点
    源契约（gb 同构先例）：变异删除展开式即红。"""
    import inspect
    from types import SimpleNamespace

    from src.run_demo import execute_scenario as es

    seen: list[dict] = []

    def make_backend(*, with_stats: bool):
        def start_tx(iq_blocks, effects=None, **kwargs):  # noqa: ANN001, ARG001
            seen.append(dict(kwargs))
            return {"samples_sent": 0, "blocks": 0, "underruns": 0, "invalid_zeroed": 0}

        namespace = SimpleNamespace(
            capabilities=lambda: {"kind": "b210" if with_stats else "sim"},
            start_tx=start_tx,
            read_samples=lambda n: {"samples": [0j] * min(n, 1)},
        )
        if with_stats:
            namespace.last_tx_stats = None
        return namespace

    def rec(level, message, context=None):
        return None

    monkeypatch.setattr(
        es,
        "tap_tx_window_blocks",
        lambda ctx: {"dwell_cb": lambda t: None, "close": lambda: None},
    )
    scenario = {
        "style": "tone",
        "fs": 1.0e6,
        "freq_hz": 2.4e9,
        "power_dbm": -10.0,
        "duration_s": 0.005,
    }
    tap_kit, backend, payload = es._assemble_distance_tx_window(
        {"backend": make_backend(with_stats=True), "log": rec}, dict(scenario)
    )
    assert tap_kit is not None  # 装配成功（三元组第一元沿旧）
    assert payload is not None and payload["tx_kwargs"] == {"log": rec}  # b210：ctx log 入发射 kwargs
    assert len(payload["iq"]) == 5000  # R138 注入 round(duration_s×fs)——iq 随 payload 携带
    assert seen == []  # R137 装配期零发射（start_tx 未触达——发射移档循环）
    tap_kit, backend, payload = es._assemble_distance_tx_window(
        {"backend": make_backend(with_stats=False), "log": rec}, dict(scenario)
    )
    assert payload is not None and payload["tx_kwargs"] == {}  # sim：零关键字（缺省路径字节不变）
    # 档循环发射点源契约：kwargs 形态逐档原样展开（变异删除该行 → 本断言红）
    source = inspect.getsource(es._run_distance)
    assert 'start_tx([tx_payload["iq"]], **tx_payload["tx_kwargs"])' in source


def test_r136_gb_call_site_log_passthrough_source_contract():
    """R136（B75 对抗 I1 守护）：gb 调用点透传形态源契约——变异删除
    execute_gb42590_protocol 的 log_cb/tx_kwargs（现有 219 用例零红的盲区）后本
    用例转红。静态契约（gb 全链直调用例不在既有测试面——functions.md B75 行
    如实登记）；行为级由 distance 同构用例+sim e2e（不崩）承载。"""
    import inspect

    from src.execute_gb42590_protocol import execute_gb42590_protocol as gb_module

    source = inspect.getsource(gb_module.execute_gb42590_protocol)
    assert 'log_cb = ctx.get("log") if hasattr(backend, "last_tx_stats") else None' in source
    assert 'tx_kwargs = {"log": log_cb} if log_cb is not None else {}' in source
    assert "start_tx([iq], **tx_kwargs)" in source


# ---------- R176（演进轮⑭ 2026-11-25）：distance 档行按 KPI_HEADER 写满 12 格 ----------


def test_r176_distance_rows_have_twelve_cells(tmp_path):
    """R176：_distance_kpi_cells 返回 12 格、末四格为空；经 append_distance_kpi_rows
    写出的行恰 12 格（距离档行是逐档汇总——没有逐帧增量与帧级暴露，新列空值；
    前 8 格逐字不变）。"""
    row = {
        "timestamp_ms": 1234,
        "d_m": 10.0,
        "loss_db": 40.0,
        "attenuation": {"achieved_db": 40.0},
        "n_samples": 3,
        "judge_per_mean": 0.05,
        "rssi_dbm_mean": -60.0,
        "source": "sim",
    }
    cells = es_mod._distance_kpi_cells(row, row["source"])
    assert len(cells) == 12
    assert cells[:8] == [
        "1234",
        "distance",
        "sim",
        "0.05",
        "0.05",
        "-60.0",
        "",
        "distance_step d=10.0m loss=40.0dB att=40.0dB n=3",
    ]
    assert cells[8:] == ["", "", "", ""]

    assert es_mod.append_distance_kpi_rows(str(tmp_path), [row]) == 1
    with open(tmp_path / "kpi.csv", newline="", encoding="utf-8") as handle:
        lines = list(csv.reader(handle))
    assert lines[0] == list(es_mod.KPI_HEADER) and len(lines[0]) == 12
    assert len(lines) == 2  # 表头 + 1 档行
    assert len(lines[1]) == 12
    assert lines[1][8:] == ["", "", "", ""]
