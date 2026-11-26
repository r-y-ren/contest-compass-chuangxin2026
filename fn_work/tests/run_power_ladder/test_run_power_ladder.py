"""run_power_ladder 对抗测试：验收 slug=power_ladder（步进序列、事件时间线、判据触发后继续扫描（R200）、
异常先停发射再透传、判据形状口径、dwell 域、返回结构与 stop_result 落位）。"""
from __future__ import annotations

import json
from unittest.mock import Mock, call

import pytest

import src.run_power_ladder.run_power_ladder as pl_module
import src.set_channel_attenuation.set_channel_attenuation as sca
from src.run_power_ladder.run_power_ladder import (
    AttenuationError,
    EventWriteError,
    PlanError,
    run_power_ladder,
)
from src.shared.stop_transmit_safely import stop_transmit_safely

#: 返回键集：既有五键＋R200 增的 levels_scanned／stopped_early（七键精确集）。
_RETURN_KEYS = {
    "executed",
    "stopped_at",
    "reason",
    "plan",
    "stop_result",
    "levels_scanned",
    "stopped_early",
}
_POWER_STEP_KEYS = {
    "type",
    "step",
    "target_db",
    "dwell_s",
    "coarse",
    "coarse_db",
    "fine_step_db",
    "fine_actual_db",
    "achieved_db",
    "residual_db",
    "fine_from",
    "applied",
}

#: power_step 事件公共底盘（含 append_event 自然戳 ts/wallclock；B57 后
#: run_demo 恒写 fixed_atten_db（0 也带）→ 生产形态公共底盘含该键）。
_POWER_STEP_BASE_KEYS = _POWER_STEP_KEYS | {"ts", "wallclock", "fixed_atten_db"}

#: R99 六形态精确键集（2026-10-20 实跑采集写死；B57 后生产形态计数
#: 18/19/19/16/16/16——原 17/18/18/15/15/15 未含 fixed_atten_db）。
#: 条件键锚定：applied_detail=增益地板、cal_unused=cal_table 0 命中、reason=无 backend。
_POWER_STEP_KEYSETS = {
    "b210_normal": _POWER_STEP_BASE_KEYS
    | {"tx_gain_db", "coarse_semantics", "applied_via"},
    "b210_floor": _POWER_STEP_BASE_KEYS
    | {"tx_gain_db", "coarse_semantics", "applied_via", "applied_detail"},
    "b210_cal_unused": _POWER_STEP_BASE_KEYS
    | {"tx_gain_db", "coarse_semantics", "applied_via", "cal_unused"},
    "attenuator": _POWER_STEP_BASE_KEYS | {"applied_via"},
    "sim": _POWER_STEP_BASE_KEYS | {"applied_via"},
    "no_backend": _POWER_STEP_BASE_KEYS | {"reason"},
}


def _reject_constant(name: str) -> None:
    """严格解析哨兵：行内出现 NaN/Infinity/-Infinity 字面量即判失败。"""
    raise ValueError(f"非法 JSON 字面量: {name}")


def _read_events(run_dir) -> list[dict]:
    """逐行严格读回 events.jsonl（parse_constant 拒绝非标准字面量）。"""
    raw = (run_dir / "events.jsonl").read_text(encoding="utf-8")
    return [json.loads(line, parse_constant=_reject_constant) for line in raw.splitlines()]


def _power_steps(events: list[dict]) -> list[dict]:
    return [event for event in events if event["type"] == "power_step"]


def _ctx(tmp_path, backend, **extra):
    ctx = {"backend": backend, "run_dir": str(tmp_path)}
    ctx.update(extra)
    return ctx


def test_power_ladder_full_walk_complete_reason_and_step_event_sequence(tmp_path):
    """① 全档走完：reason complete、executed/power_step 事件 step 序连续+target_db 序。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    result = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -20.0, "step_db": 10.0, "stop_db": -10.0},
        failure_cb=lambda info: {"failed": False},
        dwell_s=0.0,
        link_power_db=-30.0,
    )
    assert result["reason"] == "complete" and result["stopped_at"] is None
    assert [rec["step"] for rec in result["executed"]] == [0, 1]
    assert [rec["target_db"] for rec in result["executed"]] == [-20.0, -10.0]
    # 衰减口径：target −20→衰减 20、−10→衰减 10，按档序下发
    assert backend.set_attenuation.call_args_list == [call(20.0), call(10.0)]
    steps = _power_steps(_read_events(tmp_path))
    assert [event["step"] for event in steps] == [0, 1]
    assert [event["target_db"] for event in steps] == [-20.0, -10.0]


def test_power_ladder_failure_at_second_rung_stops_before_final_event(tmp_path):
    """② 判据第 2 档触发：stopped_at=1 reason failure；stop_tx 调用先于事件流末行。

    R200（域四十一，2026-11-25 B101 如实改写；原断言「停在第 2 档：executed 2 档、
    power_step [0, 1]」）：判据触发不再中断阶梯——GB 缺省六档全部走完才收尾。
    判据被征询 6 次、executed／power_step 各 6 档；触发标记只落在第 2 档（其余档
    无 failed 键）；stop_tx 仍在末档征询之后、事件流末行（ladder_stop）之前各恰一次。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    lines_at_stop: list[int] = []
    consulted: list[int] = []
    consulted_at_stop: list[int] = []

    def _snapshot_event_count():
        lines_at_stop.append(len((tmp_path / "events.jsonl").read_text(encoding="utf-8").splitlines()))
        consulted_at_stop.append(len(consulted))

    backend.stop_tx.side_effect = _snapshot_event_count

    def _cb(info):
        consulted.append(info["step"])
        return {"failed": info["step"] == 1, "detail": "PER=12%>10%"}

    result = run_power_ladder(_ctx(tmp_path, backend), None, failure_cb=_cb, dwell_s=0.0, link_power_db=-20.0)
    assert result["reason"] == "failure" and result["stopped_at"] == 1
    assert consulted == [0, 1, 2, 3, 4, 5]  # 每档都征询：触发后不中断
    assert len(result["executed"]) == 6
    assert result["levels_scanned"] == 6 and result["stopped_early"] is False
    assert [rec["step"] for rec in result["executed"]] == [0, 1, 2, 3, 4, 5]
    assert result["executed"][1]["failed"] is True
    assert result["executed"][1]["failure_detail"] == "PER=12%>10%"
    # 触发标记只落在第 2 档：其余各档无 failed／failure_detail 键
    assert [rec["step"] for rec in result["executed"] if rec.get("failed")] == [1]
    assert all("failure_detail" not in rec for rec in result["executed"] if rec["step"] != 1)
    backend.stop_tx.assert_called_once()
    assert consulted_at_stop == [6]  # 停发射发生在末档（第 6 档）征询之后
    events = _read_events(tmp_path)
    # 停发射时刻事件行数 = 终态行数−1：末行（ladder_stop）写于 stop_tx 之后
    assert lines_at_stop == [len(events) - 1]
    assert events[-1]["type"] == "ladder_stop"
    assert events[-1]["reason"] == "failure" and events[-1]["stopped_at"] == 1
    assert events[-1]["steps_executed"] == 6
    assert events[-1]["failure_detail"] == "PER=12%>10%"
    assert events[-2]["type"] == "power_step" and events[-2]["step"] == 5  # 末档事件在先
    assert [event["step"] for event in _power_steps(events)] == [0, 1, 2, 3, 4, 5]


def test_power_ladder_failure_cb_none_walks_all_rungs(tmp_path):
    """③ 判据缺省 None=永不失效：3 档全走完，各档无 failed 字段。"""
    backend = Mock(spec=["set_attenuation"])
    result = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -15.0, "step_db": 5.0, "stop_db": -5.0},
        dwell_s=0.0,
    )
    assert result["reason"] == "complete" and result["stopped_at"] is None
    assert [rec["target_db"] for rec in result["executed"]] == [-15.0, -10.0, -5.0]
    assert all("failed" not in rec for rec in result["executed"])
    assert backend.set_attenuation.call_count == 3


def test_power_ladder_link_zero_gb_plan_two_rungs_truncated(tmp_path):
    """④ link=0 GB 缺省：两档 [−5, 0] 恰至红线（0dBm 恰过不截），reason truncated。"""
    backend = Mock(spec=["set_attenuation"])
    result = run_power_ladder(_ctx(tmp_path, backend), None, dwell_s=0.0, link_power_db=0.0)
    assert result["reason"] == "truncated" and result["stopped_at"] is None
    assert [rec["target_db"] for rec in result["executed"]] == [-5.0, 0.0]
    assert result["plan"]["truncated_at"] == 2 and result["plan"]["redline_hit"] is True
    assert result["plan"]["note"] == "gb42590"
    # target 0→衰减 0：末档以零衰减下发
    assert backend.set_attenuation.call_args_list == [call(5.0), call(0.0)]


def test_power_ladder_redline_truncated_distinct_link(tmp_path):
    """④b 红线截断非 link=0 特例：link=−7 → [−12, −7, −2] 三档后 +3 越线截断。"""
    backend = Mock(spec=["set_attenuation"])
    result = run_power_ladder(_ctx(tmp_path, backend), None, dwell_s=0.0, link_power_db=-7.0)
    assert result["reason"] == "truncated"
    assert [rec["target_db"] for rec in result["executed"]] == [-12.0, -7.0, -2.0]
    assert result["plan"]["truncated_at"] == 3


def test_power_ladder_unreachable_46db_rung_stops_then_propagates(tmp_path):
    """⑤ 46dB 档超可达域（细档标定压顶=10 → 域顶 40）：停发射后透传，未下发未落事件。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    capped_cal = {float(step): step * 0.5 for step in range(0, 21)}  # 细档实际值减半 → 顶 10
    with pytest.raises(AttenuationError) as excinfo:
        run_power_ladder(
            _ctx(tmp_path, backend, attenuator_cal=capped_cal),
            {"start_db": -46.0, "stop_db": -46.0},
            dwell_s=0.0,
        )
    assert excinfo.value.reachable_max_db == 40.0
    backend.set_attenuation.assert_not_called()
    backend.stop_tx.assert_called_once()  # 先停发射再透传
    assert not (tmp_path / "events.jsonl").exists()


def test_power_ladder_event_write_error_stops_then_propagates(tmp_path):
    """⑥ 事件落盘失败（run_dir 不存在）：已下发不吞副作用，停发射后透传。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    bad_dir = tmp_path / "no_such_dir"
    with pytest.raises(EventWriteError):
        run_power_ladder(
            {"backend": backend, "run_dir": str(bad_dir)},
            {"start_db": -5.0, "stop_db": -5.0},
            dwell_s=0.0,
        )
    backend.set_attenuation.assert_called_once_with(5.0)  # 下发已生效，错误不吞副作用
    backend.stop_tx.assert_called_once()


@pytest.mark.parametrize("bad_return", [{"detail": "半截判据"}, True, None])
def test_power_ladder_failure_cb_bad_shape_treated_as_not_failed(tmp_path, bad_return):
    """⑦ 判据返回形状错（缺 'failed'/非 dict）：视为未失效记 warning，全档走完。"""
    backend = Mock(spec=["set_attenuation"])
    seen: list[int] = []

    def _cb(info):
        seen.append(info["step"])
        return bad_return

    result = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -10.0, "step_db": 5.0, "stop_db": -5.0},
        failure_cb=_cb,
        dwell_s=0.0,
    )
    assert result["reason"] == "complete" and result["stopped_at"] is None
    assert seen == [0, 1]  # 每档仍被征询
    assert all("warning" in rec for rec in result["executed"])
    assert all("failed" not in rec for rec in result["executed"])
    assert "视为未失效" in result["executed"][0]["warning"]


def test_power_ladder_invalid_dwell_rejected_before_any_side_effect(tmp_path):
    """⑧ dwell_s 负/NaN/±inf/bool → ValueError（发射前拒绝）：无下发、无事件、无停发射。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    for bad in (-0.1, -1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError, match="dwell_s"):
            run_power_ladder(_ctx(tmp_path, backend), None, dwell_s=bad, link_power_db=-20.0)
    backend.set_attenuation.assert_not_called()
    backend.stop_tx.assert_not_called()
    assert not (tmp_path / "events.jsonl").exists()


def test_power_ladder_return_keyset_and_plan_payload(tmp_path):
    """⑨ 返回结构键集：executed/stopped_at/reason/plan/stop_result＋R200 的
    levels_scanned/stopped_early（七键精确集）；plan 为原计划。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    result = run_power_ladder(_ctx(tmp_path, backend), {"start_db": -10.0, "stop_db": -10.0}, dwell_s=0.0)
    assert set(result) == _RETURN_KEYS
    assert result["plan"]["note"] == "custom"
    assert [rung["target_db"] for rung in result["plan"]["steps"]] == [-10.0]
    assert isinstance(result["stop_result"], dict)
    # R200 两键：实际征询过的档数与早停标记（新 run 恒 False）
    assert result["levels_scanned"] == len(result["executed"]) == 1
    assert result["stopped_early"] is False


def test_power_ladder_stop_result_recorded_on_completion(tmp_path):
    """⑩ stop_result 落位：收尾停发射结果（status=stopped、stop_tx 步成功）+事件留痕。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    result = run_power_ladder(_ctx(tmp_path, backend), None, dwell_s=0.0, link_power_db=0.0)
    stop = result["stop_result"]
    assert stop["status"] == "stopped"
    assert [step["op"] for step in stop["steps"]] == ["stop_tx"]
    assert all(step["ok"] for step in stop["steps"])
    backend.stop_tx.assert_called_once()
    assert _read_events(tmp_path)[-1]["stop_status"] == "stopped"


def test_power_ladder_events_jsonl_strict_parse_power_step_fields(tmp_path):
    """⑪ 事件 JSONL 严格解析：power_step 字段齐备（组合+applied+双时间戳），ts 单调不降。"""
    backend = Mock(spec=["set_attenuation"])
    run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -10.0, "step_db": 5.0, "stop_db": -5.0},
        dwell_s=0.0,
    )
    events = _read_events(tmp_path)
    steps = _power_steps(events)
    assert len(steps) == 2
    for step_event in steps:
        assert _POWER_STEP_KEYS <= set(step_event)
        assert isinstance(step_event["ts"], int) and "T" in step_event["wallclock"]
        assert step_event["applied"] is True and step_event["dwell_s"] == 0.0
    assert all(a["ts"] <= b["ts"] for a, b in zip(events, events[1:]))
    # 逐档 attenuation 事件（set_channel_attenuation 自落）与 power_step 交替且档序一致
    atts = [event for event in events if event["type"] == "attenuation"]
    assert [event["target_db"] for event in atts] == [10.0, 5.0]


def test_power_ladder_dwell_sleep_called_per_rung(tmp_path, monkeypatch):
    """⑫ dwell 真实计时路径：每档 time.sleep(dwell_s) 一次（0 亦照调，可测可注）。"""
    sleeps: list[float] = []
    monkeypatch.setattr(pl_module.time, "sleep", lambda seconds: sleeps.append(seconds))
    backend = Mock(spec=["set_attenuation"])
    run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -10.0, "step_db": 5.0, "stop_db": -5.0},
        dwell_s=0.0,
    )
    assert sleeps == [0.0, 0.0]


def test_power_ladder_backend_method_error_stops_then_propagates(tmp_path):
    """⑬ 后端方法异常（第 2 档 set_attenuation 抛 RuntimeError）：停发射后透传。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    backend.set_attenuation.side_effect = [None, RuntimeError("visa link lost")]
    with pytest.raises(RuntimeError, match="visa link lost"):
        run_power_ladder(
            _ctx(tmp_path, backend),
            {"start_db": -10.0, "step_db": 5.0, "stop_db": -5.0},
            dwell_s=0.0,
        )
    backend.stop_tx.assert_called_once()
    assert [event["step"] for event in _power_steps(_read_events(tmp_path))] == [0]  # 第 2 档未落


def test_power_ladder_failure_cb_exception_stops_then_propagates(tmp_path):
    """⑭ 判据自身异常：与下发/落盘异常同语义——先停发射再透传。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])

    def _cb(info):
        raise ValueError("判据自身异常")

    with pytest.raises(ValueError, match="判据自身异常"):
        run_power_ladder(
            _ctx(tmp_path, backend),
            {"start_db": -5.0, "stop_db": -5.0},
            failure_cb=_cb,
            dwell_s=0.0,
        )
    backend.stop_tx.assert_called_once()


def test_power_ladder_run_dir_none_pure_execution_no_events(tmp_path, monkeypatch):
    """⑮ run_dir 缺省 None：纯执行不落任何事件（append_event 被调即失败哨兵）。"""
    def _fail(*args, **kwargs):  # noqa: ANN001 - 哨兵：无 run_dir 绝不应写事件
        raise AssertionError("run_dir=None 不应调用 append_event")

    monkeypatch.setattr(pl_module, "append_event", _fail)
    backend = Mock(spec=["set_attenuation"])
    result = run_power_ladder(
        {"backend": backend},
        {"start_db": -5.0, "stop_db": -5.0},
        dwell_s=0.0,
    )
    assert result["reason"] == "complete"
    backend.set_attenuation.assert_called_once_with(5.0)
    assert not (tmp_path / "events.jsonl").exists()


def test_power_ladder_plan_error_passthrough_without_stop(tmp_path):
    """⑯ 计划域错误（GB 口径 link>0）透传：未发射即拒，不触发停发射。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    with pytest.raises(PlanError):
        run_power_ladder(_ctx(tmp_path, backend), None, dwell_s=0.0, link_power_db=6.0)
    backend.set_attenuation.assert_not_called()
    backend.stop_tx.assert_not_called()
    assert not (tmp_path / "events.jsonl").exists()


def test_power_ladder_non_callable_failure_cb_rejected_upfront(tmp_path):
    """⑰ failure_cb 非 callable 且非 None：发射前 TypeError 拒绝。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    with pytest.raises(TypeError, match="failure_cb"):
        run_power_ladder(
            _ctx(tmp_path, backend),
            {"start_db": -5.0, "stop_db": -5.0},
            failure_cb="not-a-callable",  # type: ignore[arg-type]
            dwell_s=0.0,
        )
    backend.set_attenuation.assert_not_called()
    backend.stop_tx.assert_not_called()


# ---- B9 修复回归：每轮停发射保真 / 增益地板透传 / 判据警告留痕 / reason 细分 ----


def test_power_ladder_two_rounds_same_backend_each_round_stops(tmp_path):
    """B9中#1 每轮停发射保真：无外部 token 每轮自生成 uuid4().hex 写入 ctx——同 backend
    连续两轮第二轮仍实停（status stopped 且 stop_tx 被调），非 already_stopped。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    results = []
    tokens = []
    for index in (1, 2):
        round_dir = tmp_path / f"round{index}"
        round_dir.mkdir()
        ctx = _ctx(round_dir, backend)
        results.append(run_power_ladder(ctx, {"start_db": -10.0, "stop_db": -10.0}, dwell_s=0.0))
        tokens.append(ctx["run_token"])
    first, second = results
    assert first["stop_result"]["status"] == "stopped"
    assert second["stop_result"]["status"] == "stopped"  # 独立 token → 每轮实停
    assert backend.stop_tx.call_count == 2
    # 自生成 token 已写入 ctx：'_auto:' 前缀+uuid4 hex（复核遗留1 口径），两轮互异
    assert all(isinstance(token, str) and token.startswith("_auto:") for token in tokens)
    assert all(len(token) == len("_auto:") + 32 for token in tokens)
    assert tokens[0] != tokens[1]
    # 外部已提供 token 时不覆盖（调用方口径优先）
    third_dir = tmp_path / "round3"
    third_dir.mkdir()
    ctx3 = _ctx(third_dir, backend, run_token="caller-token")
    run_power_ladder(ctx3, {"start_db": -10.0, "stop_db": -10.0}, dwell_s=0.0)
    assert ctx3["run_token"] == "caller-token"


def test_power_ladder_executed_passes_through_gain_floor_status(tmp_path):
    """B9中#3→R95 executed 透传：B210 形态增益地板档 applied 'partial'/
    applied_detail 'gain_floor' 如实进入 executed 与 power_step 事件。
    R95 正增益映射改造：旧负值/相对地板语义用例随语义替换改写（2026-10-17）——
    默认域顶 30+20=50 < 基准 60 地板不可达，故经 ctx['attenuator_cal'] 把细档 20
    标定为实际 40（域顶 70）：档位 −65dBm → 衰减请求 65 → 实达 70 > 基准 60 →
    下发增益 0、partial（用例本意"地板状态透传"经构造域保留）。"""
    class _B210LikeGainBackend:
        """B210 形态假后端：get_tx_gain 在场=形态②判据；set_tx_gain 记录并持有
        下发的绝对增益值（初始增益对绝对映射不参与计算）。"""

        def __init__(self) -> None:
            self.gain_db = 80.0
            self.gain_calls: list[float] = []

        def get_tx_gain(self) -> float:
            return self.gain_db

        def set_tx_gain(self, db: float) -> None:
            self.gain_calls.append(float(db))
            self.gain_db = float(db)

    sim = _B210LikeGainBackend()
    result = run_power_ladder(
        _ctx(tmp_path, sim, attenuator_cal={20.0: 40.0}),
        {"start_db": -65.0, "stop_db": -65.0},
        dwell_s=0.0,
    )
    first = result["executed"][0]
    assert first["target_db"] == -65.0  # 衰减请求 65 → 实达 70 > 基准 60 → 地板
    assert first["applied"] == "partial" and first["applied_detail"] == "gain_floor"
    assert first["applied_via"] == "tx_gain"
    assert first["achieved_db"] == 60.0 and first["fine_actual_db"] == 30.0  # 基准−粗档
    assert sim.gain_calls == [0.0, 0.0]  # 地板下发 0 + 收尾 stop_transmit_safely 置 0
    power_first = _power_steps(_read_events(tmp_path))[0]
    assert power_first["applied"] == "partial" and power_first["applied_detail"] == "gain_floor"
    assert power_first["achieved_db"] == 60.0  # 事件真值随实达
    assert result["stop_result"]["status"] == "stopped"  # 收尾停发射成功


@pytest.mark.parametrize("garbage", ["garbage", {"detail": "缺 failed"}, None, True])
def test_power_ladder_failure_cb_garbage_warning_in_stop_event(tmp_path, garbage):
    """B9低#4 判据警告留痕：failure_cb 返回 garbage → 档记录 warning 之外，ladder_stop
    事件亦附 'judge_warning' 字段（终止语义处可追溯判据口径异常）。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    result = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -10.0, "stop_db": -10.0},
        failure_cb=lambda info: garbage,
        dwell_s=0.0,
    )
    assert result["reason"] == "complete"
    assert "warning" in result["executed"][0]  # executed 记录留痕（既有口径）
    stop_event = _read_events(tmp_path)[-1]
    assert stop_event["type"] == "ladder_stop" and "judge_warning" in stop_event
    assert "视为未失效" in stop_event["judge_warning"]


def test_power_ladder_no_warning_no_judge_warning_field(tmp_path):
    """B9低#4b 无判据警告：正常走完（判据全 False 或 None）ladder_stop 不附 judge_warning。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -10.0, "stop_db": -10.0},
        failure_cb=lambda info: {"failed": False},
        dwell_s=0.0,
    )
    stop_event = _read_events(tmp_path)[-1]
    assert stop_event["type"] == "ladder_stop" and "judge_warning" not in stop_event


def test_power_ladder_max_steps_exhausted_reason_max_steps_not_complete(tmp_path):
    """B9低#5 reason 细分：max_steps 用尽未触红线（truncated_at None 且步数==max_steps）
    → reason 'max_steps'，区别于 stop_db 命中提前收尾的 'complete'。"""
    backend = Mock(spec=["set_attenuation"])
    result = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -15.0, "step_db": 5.0, "stop_db": -5.0, "max_steps": 2},
        dwell_s=0.0,
    )
    assert result["reason"] == "max_steps"
    assert result["plan"]["truncated_at"] is None and result["plan"]["redline_hit"] is False
    assert [rec["target_db"] for rec in result["executed"]] == [-15.0, -10.0]  # 用尽 2 档
    # max_steps 放宽 → stop_db 命中提前收尾，仍为 complete
    full = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -15.0, "step_db": 5.0, "stop_db": -5.0, "max_steps": 10},
        dwell_s=0.0,
    )
    assert full["reason"] == "complete" and len(full["executed"]) == 3
    # ladder_stop 事件同步细分口径
    stops = [event for event in _read_events(tmp_path) if event["type"] == "ladder_stop"]
    assert [event["reason"] for event in stops] == ["max_steps", "complete"]


# ---- 复核遗留回归：ctx 复用 token 继承 / stop 与 max_steps 同真优先级 ----


def test_power_ladder_same_ctx_reused_two_rounds_both_actually_stop(tmp_path):
    """复核遗留1 同 ctx 跨轮复用：上轮自生成的 '_auto:' token 不被当作外部 token
    继承——每轮换新 token，两轮收尾均实停（stopped），非第二轮 already_stopped。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    ctx = _ctx(tmp_path, backend)
    first = run_power_ladder(ctx, {"start_db": -10.0, "stop_db": -10.0}, dwell_s=0.0)
    token_first = ctx["run_token"]
    second = run_power_ladder(ctx, {"start_db": -10.0, "stop_db": -10.0}, dwell_s=0.0)
    token_second = ctx["run_token"]
    assert token_first.startswith("_auto:") and token_second.startswith("_auto:")
    assert token_first != token_second  # 旧 '_auto:' token 被换新，非继承
    assert first["stop_result"]["status"] == "stopped"
    assert second["stop_result"]["status"] == "stopped"  # 若误继承旧 token 此处 already_stopped
    assert backend.stop_tx.call_count == 2


def test_power_ladder_external_token_same_ctx_two_rounds_idempotent(tmp_path):
    """复核遗留1b 外部 token 同 ctx 两轮：均不覆盖（每轮同 token）——停发射按
    (backend, token) 幂等，第二轮 already_stopped 属调用方自带 token 的既定口径。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    ctx = _ctx(tmp_path, backend, run_token="caller-token")
    first = run_power_ladder(ctx, {"start_db": -10.0, "stop_db": -10.0}, dwell_s=0.0)
    second = run_power_ladder(ctx, {"start_db": -10.0, "stop_db": -10.0}, dwell_s=0.0)
    assert ctx["run_token"] == "caller-token"  # 外部 token 两轮均不覆盖
    assert first["stop_result"]["status"] == "stopped"
    assert second["stop_result"]["status"] == "already_stopped"  # 同 token 幂等
    assert backend.stop_tx.call_count == 1


def test_power_ladder_stale_auto_prefix_token_replaced_per_call(tmp_path):
    """复核遗留1c ctx 残留 '_auto:' 旧 token（含已被登记停发射的）：视为自家旧
    token 换新而非外部继承——本轮以新 token 实停，不落 already_stopped 陷阱。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    stale = "_auto:leftover-from-previous-round"
    # 预登记旧 token 已停：若被误当外部 token 继承，本轮收尾即 already_stopped
    stop_transmit_safely(backend, context={"origin": "seed"}, run_token=stale)
    ctx = _ctx(tmp_path, backend, run_token=stale)
    result = run_power_ladder(ctx, {"start_db": -10.0, "stop_db": -10.0}, dwell_s=0.0)
    assert ctx["run_token"] != stale and ctx["run_token"].startswith("_auto:")
    assert result["stop_result"]["status"] == "stopped"
    # stop_tx 两跳：预登记种子一次 + 本轮换新 token 重新全流程实停一次
    assert backend.stop_tx.call_count == 2


def test_power_ladder_stop_hit_at_exact_max_steps_reason_complete(tmp_path):
    """复核遗留2 stop 恰在第 max_steps 档命中：实执 [−15,−10,−5] 命中 stop−5——
    步数用尽与 stop 命中同真时 stop 优先，reason 'complete' 而非 'max_steps'。"""
    backend = Mock(spec=["set_attenuation"])
    result = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -15.0, "step_db": 5.0, "stop_db": -5.0, "max_steps": 3},
        dwell_s=0.0,
    )
    assert [rec["target_db"] for rec in result["executed"]] == [-15.0, -10.0, -5.0]
    assert result["plan"]["truncated_at"] is None and result["plan"]["redline_hit"] is False
    assert result["reason"] == "complete"  # 末档恰为 stop：命中完整计划
    assert _read_events(tmp_path)[-1]["reason"] == "complete"  # ladder_stop 事件同步
    # 同参收紧 max_steps=2 → 未及 stop 即步数用尽，维持 'max_steps'（对照例）
    tight = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -15.0, "step_db": 5.0, "stop_db": -5.0, "max_steps": 2},
        dwell_s=0.0,
    )
    assert tight["reason"] == "max_steps"
    assert [rec["target_db"] for rec in tight["executed"]] == [-15.0, -10.0]


def test_power_ladder_gb_no_endpoint_30_rungs_reason_max_steps(tmp_path):
    """复核遗留2b GB 无尽点（link 极低 30 档不触红线）：步数尽即 'max_steps'——
    stop 优先级调整不改变 GB 模式（无 stop_db 概念）的既有口径。"""
    backend = Mock(spec=["set_attenuation"])
    # 宽域标定（细档实际×7.5 → 域顶 30+157.5）：30 档全可达（145dB 跨度超缺省域顶 50）
    wide_cal = {float(step): step * 7.5 for step in range(0, 21)}
    result = run_power_ladder(
        _ctx(tmp_path, backend, attenuator_cal=wide_cal), None, dwell_s=0.0, link_power_db=-140.0
    )
    assert len(result["executed"]) == 30  # −145 起步 5dB 递增至恰 0（0dBm 恰过不截）
    assert result["plan"]["truncated_at"] is None and result["plan"]["note"] == "gb42590"
    assert result["reason"] == "max_steps"


# ---- R88 改造回归：dwell_cb 档间停留回调（注入/缺省/异常/形态四口径） ----


def test_power_ladder_dwell_cb_invoked_per_rung_with_dwell_seconds(tmp_path):
    """R88① dwell_cb 注入：逐档以规整后 dwell 秒入参被调，次数==计划档数。"""
    backend = Mock(spec=["set_attenuation"])
    ticks: list[float] = []

    def _tick(seconds: float) -> None:
        ticks.append(seconds)

    result = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -10.0, "step_db": 5.0, "stop_db": -5.0},
        dwell_s=0.25,
        dwell_cb=_tick,
    )
    assert ticks == [0.25, 0.25]  # 入参==dwell_s 规整值，逐档各一次
    assert len(ticks) == len(result["plan"]["steps"]) == len(result["executed"])
    assert result["reason"] == "complete"


def test_power_ladder_dwell_cb_default_none_still_pure_sleep(tmp_path, monkeypatch):
    """R88② 缺省 None 原语义不变：仍走 time.sleep(dwell)，monkeypatch 计数==档数。"""
    sleeps: list[float] = []
    monkeypatch.setattr(pl_module.time, "sleep", lambda seconds: sleeps.append(seconds))
    backend = Mock(spec=["set_attenuation"])
    result = run_power_ladder(
        _ctx(tmp_path, backend),
        {"start_db": -15.0, "step_db": 5.0, "stop_db": -5.0},
        dwell_s=0.5,
    )
    assert sleeps == [0.5, 0.5, 0.5]
    assert len(sleeps) == len(result["plan"]["steps"]) == len(result["executed"])


def test_power_ladder_dwell_cb_exception_stops_then_propagates(tmp_path):
    """R88③ dwell_cb 抛 RuntimeError：与下发/落盘异常同路——先停发射再透传。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])

    def _tick(seconds: float) -> None:
        raise RuntimeError("采集 tick 失联")

    with pytest.raises(RuntimeError, match="采集 tick 失联"):
        run_power_ladder(
            _ctx(tmp_path, backend),
            {"start_db": -10.0, "step_db": 5.0, "stop_db": -5.0},
            dwell_s=0.0,
            dwell_cb=_tick,
        )
    backend.stop_tx.assert_called_once()  # 异常路径先停发射（同 ⑬⑭ 口径）
    # 首档 power_step 已落、异常路径不补 ladder_stop（终止事件仅正常收尾落盘）
    events = _read_events(tmp_path)
    assert [event["step"] for event in _power_steps(events)] == [0]
    assert all(event["type"] != "ladder_stop" for event in events)


def test_power_ladder_non_callable_dwell_cb_rejected_upfront(tmp_path):
    """R88④ dwell_cb 非 callable 且非 None：发射前 TypeError（与 failure_cb 同风格）。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    with pytest.raises(TypeError, match="dwell_cb"):
        run_power_ladder(
            _ctx(tmp_path, backend),
            {"start_db": -5.0, "stop_db": -5.0},
            dwell_s=0.0,
            dwell_cb=123,  # type: ignore[arg-type]
        )
    backend.set_attenuation.assert_not_called()  # 未发射
    backend.stop_tx.assert_not_called()
    assert not (tmp_path / "events.jsonl").exists()  # 未落事件


# ---- R99 power_step 事件键集逐形态钉住（六形态 17/18/18/15/15/15） ----


def _single_power_step(tmp_path, backend, params=None, **ctx_extra):
    """跑单档阶梯并返回唯一 power_step 事件（形态键集钉住专用）。"""
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True)
    run_power_ladder(
        {
            "backend": backend,
            "run_dir": str(run_dir),
            "fixed_atten_db": 0.0,  # B57 生产形态（run_demo 恒写，0 也带）
            **ctx_extra,
        },
        params or {"start_db": -20.0, "stop_db": -20.0},
        dwell_s=0.0,
    )
    steps = _power_steps(_read_events(run_dir))
    assert len(steps) == 1
    return steps[0]


def test_power_ladder_r99_b210_keysets_normal_floor_cal_unused(tmp_path, monkeypatch):
    """R99① B210 三形态精确键集：正常 18 / 地板 19（+applied_detail）/
    cal_unused 19（+cal_unused）；条件键触发条件各自锚定。"""
    backend = Mock(spec=["set_tx_gain", "get_tx_gain"])
    backend.get_tx_gain.return_value = 60.0

    normal = _single_power_step(tmp_path / "normal", backend)
    assert set(normal) == _POWER_STEP_KEYSETS["b210_normal"]
    assert len(normal) == 18
    assert normal["applied"] is True and normal["applied_via"] == "tx_gain"
    assert normal["coarse_semantics"] == "gain_budget"
    assert "applied_detail" not in normal and "cal_unused" not in normal

    # 增益地板：基准降到 40 → 请求衰减 46 > 基准 → target<0 → partial+gain_floor
    monkeypatch.setattr(sca, "resolve_base_tx_gain", lambda: 40.0)
    floored = _single_power_step(
        tmp_path / "floor", backend, {"start_db": -46.0, "stop_db": -46.0}
    )
    assert set(floored) == _POWER_STEP_KEYSETS["b210_floor"]
    assert len(floored) == 19
    assert floored["applied"] == "partial"
    assert floored["applied_detail"] == "gain_floor"
    assert floored["tx_gain_db"] == 0.0
    assert "cal_unused" not in floored

    # cal_unused：标定表键与细档列表 0 命中 → plan 增 cal_unused=True
    cal_unused = _single_power_step(
        tmp_path / "cal_unused", backend, attenuator_cal={0.25: 0.2}
    )
    assert set(cal_unused) == _POWER_STEP_KEYSETS["b210_cal_unused"]
    assert len(cal_unused) == 19
    assert cal_unused["cal_unused"] is True
    assert cal_unused["applied"] is True
    assert "applied_detail" not in cal_unused


def test_power_ladder_r99_attenuator_sim_no_backend_keysets(tmp_path):
    """R99② 余三形态精确键集：attenuator 16 / sim 16 / 无 backend 16（+reason）。"""
    attenuator = _single_power_step(
        tmp_path / "attenuator", Mock(spec=["set_attenuation"])
    )
    assert set(attenuator) == _POWER_STEP_KEYSETS["attenuator"]
    assert len(attenuator) == 16
    assert attenuator["applied"] is True
    assert attenuator["applied_via"] == "set_attenuation"

    sim = _single_power_step(tmp_path / "sim", Mock(spec=["set_tx_gain"]))
    assert set(sim) == _POWER_STEP_KEYSETS["sim"]
    assert len(sim) == 16
    assert sim["applied"] == "unknown_gain"
    assert sim["applied_via"] == "set_tx_gain"

    no_backend = _single_power_step(tmp_path / "no_backend", None)
    assert set(no_backend) == _POWER_STEP_KEYSETS["no_backend"]
    assert len(no_backend) == 16
    assert no_backend["applied"] is False
    assert no_backend["reason"] == "no_backend"
    assert "applied_via" not in no_backend


def test_power_ladder_r99_sim_anti_assertion_unchanged(tmp_path):
    """R99③ sim 侧反断言（与 attenuation 12 键反断言对称）：键集与各值保持改造前
    口径——unknown_gain/无 tx_gain_db/coarse_semantics/cal_unused/applied_detail/reason；
    防"修 B210 顺手改 sim"。"""
    event = _single_power_step(tmp_path, Mock(spec=["set_tx_gain"]))
    assert set(event) == _POWER_STEP_KEYSETS["sim"]
    assert event["type"] == "power_step"
    assert event["step"] == 0
    assert event["target_db"] == -20.0 and event["dwell_s"] == 0.0
    assert event["coarse"] == "bypass" and event["coarse_db"] == 0.0
    assert event["fine_step_db"] == 20.0 and event["fine_actual_db"] == 20.0
    assert event["achieved_db"] == 20.0 and event["residual_db"] == 0.0
    assert event["fine_from"] == "nominal"
    assert event["applied"] == "unknown_gain"
    assert event["applied_via"] == "set_tx_gain"  # 经返回组合摊入 power_step（非 attenuation 事件）
    assert isinstance(event["ts"], int) and isinstance(event["wallclock"], str)
    for absent in (
        "tx_gain_db",
        "coarse_semantics",
        "cal_unused",
        "applied_detail",
        "reason",
    ):
        assert absent not in event


def test_power_ladder_r99_keyset_mutation_selfproof(tmp_path):
    """R99④ 变异自证（仓内可重放）：对六形态任一钉住键做"删一键/加一键"变异，
    键集比较必红——证明 set(event)==钉住集合 的断言对漏键/杂键敏感。"""
    backend = Mock(spec=["set_tx_gain", "get_tx_gain"])
    backend.get_tx_gain.return_value = 60.0
    observed = {
        "b210_normal": _single_power_step(tmp_path / "m_normal", backend),
    }
    sim = _single_power_step(tmp_path / "m_sim", Mock(spec=["set_tx_gain"]))
    observed["sim"] = sim
    for form, event in observed.items():
        expected = _POWER_STEP_KEYSETS[form]
        assert set(event) == expected
        for key in expected:
            mutated = {k: v for k, v in event.items() if k != key}
            assert set(mutated) != expected, f"{form} 删键 {key} 未被键集断言拦下"
        assert set(event) | {"extra_key"} != expected, f"{form} 杂键未被键集断言拦下"


# ---- R121 ladder 生产 attenuation 事件键集逐形态钉住（六形态 16/17/17/14/13/14） ----
# （与 R99 power_step 键集钉住对称；经 run_power_ladder 生产路径实测采集——B57 后
#   run_demo 恒写 fixed_atten_db（0 也带），生产形态底盘含该键；已知限制 13 观察句
#   "生产 attenuation 事件实测 16 键"即 b210_normal 形态，本批转精确钉住。）

#: attenuation 事件公共底盘（append_event 自然戳 ts/wallclock + B57 fixed_atten_db）。
_ATTENUATION_BASE_KEYS = {
    "type",
    "target_db",
    "coarse",
    "coarse_db",
    "fine_step_db",
    "fine_actual_db",
    "achieved_db",
    "residual_db",
    "fine_from",
    "fixed_atten_db",
    "applied",
    "ts",
    "wallclock",
}

#: R121 六形态精确键集（2026-10-28 经 run_power_ladder 生产路径实跑采集写死：
#: 16/17/17/14/13/14）。条件键锚定：applied_detail=增益地板、cal_unused=cal_table
#: 0 命中、reason=无 backend、applied_via=形态①②（sim 形态事件体不带——R97 口径）。
_ATTENUATION_KEYSETS = {
    "b210_normal": _ATTENUATION_BASE_KEYS
    | {"tx_gain_db", "coarse_semantics", "applied_via"},
    "b210_floor": _ATTENUATION_BASE_KEYS
    | {"tx_gain_db", "coarse_semantics", "applied_via", "applied_detail"},
    "b210_cal_unused": _ATTENUATION_BASE_KEYS
    | {"tx_gain_db", "coarse_semantics", "applied_via", "cal_unused"},
    "attenuator": _ATTENUATION_BASE_KEYS | {"applied_via"},
    "sim": _ATTENUATION_BASE_KEYS,
    "no_backend": _ATTENUATION_BASE_KEYS | {"reason"},
}


def _single_attenuation(tmp_path, backend, params=None, **ctx_extra):
    """跑单档阶梯并返回唯一 attenuation 事件（生产形态键集钉住专用，R121）。"""
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True)
    run_power_ladder(
        {
            "backend": backend,
            "run_dir": str(run_dir),
            "fixed_atten_db": 0.0,  # B57 生产形态（run_demo 恒写，0 也带）
            **ctx_extra,
        },
        params or {"start_db": -20.0, "stop_db": -20.0},
        dwell_s=0.0,
    )
    events = _read_events(run_dir)
    attens = [event for event in events if event["type"] == "attenuation"]
    assert len(attens) == 1
    return attens[0]


def test_power_ladder_r121_keysets_b210_three_forms(tmp_path, monkeypatch):
    """R121① B210 三形态精确键集：正常 16（已知限制 13 实测数）/ 地板 17
    （+applied_detail）/ cal_unused 17（+cal_unused）；条件键触发条件各自锚定。"""
    backend = Mock(spec=["set_tx_gain", "get_tx_gain"])
    backend.get_tx_gain.return_value = 60.0

    normal = _single_attenuation(tmp_path / "normal", backend)
    assert set(normal) == _ATTENUATION_KEYSETS["b210_normal"]
    assert len(normal) == 16
    assert normal["applied"] is True and normal["applied_via"] == "tx_gain"
    assert normal["coarse_semantics"] == "gain_budget"
    assert normal["fixed_atten_db"] == 0.0
    assert "applied_detail" not in normal and "cal_unused" not in normal

    # 增益地板：基准降到 40 → 请求衰减 46 > 基准 → target<0 → partial+gain_floor
    monkeypatch.setattr(sca, "resolve_base_tx_gain", lambda: 40.0)
    floored = _single_attenuation(
        tmp_path / "floor", backend, {"start_db": -46.0, "stop_db": -46.0}
    )
    assert set(floored) == _ATTENUATION_KEYSETS["b210_floor"]
    assert len(floored) == 17
    assert floored["applied"] == "partial"
    assert floored["applied_detail"] == "gain_floor"
    assert floored["tx_gain_db"] == 0.0
    assert "cal_unused" not in floored

    # cal_unused：标定表键与细档列表 0 命中 → plan 增 cal_unused=True
    cal_unused = _single_attenuation(
        tmp_path / "cal_unused", backend, attenuator_cal={0.25: 0.2}
    )
    assert set(cal_unused) == _ATTENUATION_KEYSETS["b210_cal_unused"]
    assert len(cal_unused) == 17
    assert cal_unused["cal_unused"] is True
    assert cal_unused["applied"] is True
    assert "applied_detail" not in cal_unused


def test_power_ladder_r121_keysets_attenuator_sim_no_backend(tmp_path):
    """R121② 余三形态精确键集：attenuator 14 / sim 13 / 无 backend 14（+reason）。"""
    attenuator = _single_attenuation(
        tmp_path / "attenuator", Mock(spec=["set_attenuation"])
    )
    assert set(attenuator) == _ATTENUATION_KEYSETS["attenuator"]
    assert len(attenuator) == 14
    assert attenuator["applied"] is True
    assert attenuator["applied_via"] == "set_attenuation"

    sim = _single_attenuation(tmp_path / "sim", Mock(spec=["set_tx_gain"]))
    assert set(sim) == _ATTENUATION_KEYSETS["sim"]
    assert len(sim) == 13
    assert sim["applied"] == "unknown_gain"

    no_backend = _single_attenuation(tmp_path / "no_backend", None)
    assert set(no_backend) == _ATTENUATION_KEYSETS["no_backend"]
    assert len(no_backend) == 14
    assert no_backend["applied"] is False
    assert no_backend["reason"] == "no_backend"
    assert "applied_via" not in no_backend


def test_power_ladder_r121_sim_anti_assertion(tmp_path):
    """R121③ sim 形态反断言（与 power_step sim 反断言对称）：键集与各值保持
    R97/R109 口径——unknown_gain/无 applied_via/无 tx_gain_db/coarse_semantics/
    applied_detail/reason；fixed_atten_db 照带（R109）。"""
    event = _single_attenuation(tmp_path, Mock(spec=["set_tx_gain"]))
    assert set(event) == _ATTENUATION_KEYSETS["sim"]
    assert event["type"] == "attenuation"
    assert event["target_db"] == 20.0
    assert event["coarse"] == "bypass" and event["coarse_db"] == 0.0
    assert event["fine_step_db"] == 20.0 and event["fine_actual_db"] == 20.0
    assert event["achieved_db"] == 20.0 and event["residual_db"] == 0.0
    assert event["fine_from"] == "nominal"
    assert event["applied"] == "unknown_gain"
    assert event["fixed_atten_db"] == 0.0  # R109：sim 无物理衰减但事件如实带列
    assert isinstance(event["ts"], int) and isinstance(event["wallclock"], str)
    for absent in (
        "applied_via",
        "tx_gain_db",
        "coarse_semantics",
        "cal_unused",
        "applied_detail",
        "reason",
    ):
        assert absent not in event


def test_power_ladder_r121_keyset_mutation_selfproof(tmp_path, monkeypatch):
    """R121④ 变异自证（仓内可重放）：对六形态任一钉住键做"删一键/加一键"变异，
    键集比较必红——证明 set(event)==钉住集合 的断言对漏键/杂键敏感。"""
    backend = Mock(spec=["set_tx_gain", "get_tx_gain"])
    backend.get_tx_gain.return_value = 60.0
    monkeypatch.setattr(sca, "resolve_base_tx_gain", lambda: 40.0)
    observed = {
        "b210_normal": _single_attenuation(tmp_path / "m_normal", backend),
        "b210_floor": _single_attenuation(
            tmp_path / "m_floor", backend, {"start_db": -46.0, "stop_db": -46.0}
        ),
        "b210_cal_unused": _single_attenuation(
            tmp_path / "m_cal_unused", backend, attenuator_cal={0.25: 0.2}
        ),
        "attenuator": _single_attenuation(
            tmp_path / "m_attenuator", Mock(spec=["set_attenuation"])
        ),
        "sim": _single_attenuation(tmp_path / "m_sim", Mock(spec=["set_tx_gain"])),
        "no_backend": _single_attenuation(tmp_path / "m_no_backend", None),
    }
    for form, event in observed.items():
        expected = _ATTENUATION_KEYSETS[form]
        assert set(event) == expected
        for key in expected:
            mutated = {k: v for k, v in event.items() if k != key}
            assert set(mutated) != expected, f"{form} 删键 {key} 未被键集断言拦下"
        assert set(event) | {"extra_key"} != expected, f"{form} 杂键未被键集断言拦下"


# ---------- R137（域三十一）每档发射钩子：每档一次且次序=set 后事件前 ----------


def _two_rung_kwargs():
    """两档计划公共参（start −20/step 10/stop −10 → steps [-20, -10]）。"""
    return {
        "ladder_params": {"start_db": -20.0, "step_db": 10.0, "stop_db": -10.0},
        "failure_cb": lambda info: {"failed": False},
        "dwell_s": 0.0,
        "link_power_db": -30.0,
    }


def test_power_ladder_rung_tx_cb_once_per_rung_set_then_before_event(tmp_path):
    """R137① 钩子次序（记录型 fake）：每档恰一次，次序=set_channel_attenuation 之后
    →power_step 事件之前——钩子时刻 events.jsonl 已落 power_step 事件数=已完成
    档数（本档事件尚未盖戳；set_channel_attenuation 自身的 attenuation 事件在
    钩子前属正常先行），且 journal 严格 set→tx 交替；钩子返回值不并入事件/记录。"""
    journal: list = []
    events_path = tmp_path / "events.jsonl"

    backend = Mock(spec=["set_attenuation", "stop_tx"])
    backend.set_attenuation.side_effect = lambda atten: journal.append(("set", atten))

    def _rung_tx_cb():
        events = _read_events(tmp_path) if events_path.exists() else []
        n_steps = sum(1 for event in events if event.get("type") == "power_step")
        journal.append(("tx", n_steps))
        return {"samples_sent": 5000, "blocks": 1}

    result = run_power_ladder(
        _ctx(tmp_path, backend), rung_tx_cb=_rung_tx_cb, **_two_rung_kwargs()
    )
    assert result["reason"] == "complete" and result["stopped_at"] is None
    # 每档恰一次（2 档计划 → 2 次）且次序=set 后（set_attenuation 副作用先入账）；
    # tx 时刻 power_step 事件数=已完成档数（0/1）=本档 power_step 尚未落盘——事件前铁证。
    assert journal == [("set", 20.0), ("tx", 0), ("set", 10.0), ("tx", 1)]
    # 阶梯语义零变：step/target_db 序、power_step 事件数与键集不含钩子产物
    steps = _power_steps(_read_events(tmp_path))
    assert [event["step"] for event in steps] == [0, 1]
    assert [event["target_db"] for event in steps] == [-20.0, -10.0]
    assert all("samples_sent" not in event and "blocks" not in event for event in steps)
    assert [rec["step"] for rec in result["executed"]] == [0, 1]
    assert all(
        "samples_sent" not in rec and "blocks" not in rec for rec in result["executed"]
    )


def test_power_ladder_rung_tx_cb_default_none_no_hook_call(tmp_path):
    """R137② 缺省 None 零变（显式直证）：不传/显式 None 均不调发射钩子——阶梯
    全档走完、事件/记录形态与既有口径一致（既有全量用例即缺省路径回归面）。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    result = run_power_ladder(
        _ctx(tmp_path, backend), rung_tx_cb=None, **_two_rung_kwargs()
    )
    assert result["reason"] == "complete"
    assert backend.set_attenuation.call_args_list == [call(20.0), call(10.0)]
    assert len(_power_steps(_read_events(tmp_path))) == 2
    # 缺省路径 backend 仅见衰减下发与收尾停发射（stop_transmit_safely 链），
    # 无任何额外发射侧调用面（spec 之外属性访问即 AttributeError 自证）。
    assert set(c[0] for c in backend.method_calls) == {"set_attenuation", "stop_tx"}


def test_power_ladder_rung_tx_cb_exception_stops_tx_then_propagates(tmp_path):
    """R137③ 钩子异常透传链：rung_tx_cb 抛 RuntimeError → 先 stop_transmit_safely
    （stop_tx 实调）再原样上抛；异常路径不补 ladder_stop 终止事件（本档
    power_step 亦未及落盘——钩子在事件前抛；set_channel_attenuation 的
    attenuation 事件先于钩子属正常先行留痕）。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])

    def _boom():
        raise RuntimeError("start_tx device lost")

    with pytest.raises(RuntimeError, match="start_tx device lost"):
        run_power_ladder(
            _ctx(tmp_path, backend), rung_tx_cb=_boom, **_two_rung_kwargs()
        )
    backend.stop_tx.assert_called_once()  # 先停发射（ladder 既有链兜底）
    events_path = tmp_path / "events.jsonl"
    if events_path.exists():  # 首档 power_step 前抛：至多 attenuation 先行事件
        types = [event["type"] for event in _read_events(tmp_path)]
        assert "power_step" not in types and "ladder_stop" not in types


def test_power_ladder_rung_tx_cb_non_callable_rejected_before_any_side_effect(tmp_path):
    """R137④ 形态预检（发射前拒绝）：非 callable 且非 None → TypeError，与
    failure_cb/dwell_cb 同口径——无下发、无事件、无停发射。"""
    for bad in (object(), "start_tx"):
        backend = Mock(spec=["set_attenuation", "stop_tx"])
        with pytest.raises(TypeError, match="rung_tx_cb"):
            run_power_ladder(
                _ctx(tmp_path / repr(type(bad)), backend),
                rung_tx_cb=bad,
                **_two_rung_kwargs(),
            )
        backend.set_attenuation.assert_not_called()
        backend.stop_tx.assert_not_called()


def test_power_ladder_positive_waiver_rungs_increase_b210_tx_gain_monotonically(tmp_path):
    """D2 正目标档（redline_db=10.0）下 B210 tx_gain_db 按 -5→0→+5→+10 dBm 单调递增 55→60→65→70 dB。"""
    backend = Mock(spec=["set_tx_gain", "get_tx_gain", "stop_tx"])
    backend.get_tx_gain.return_value = 60.0
    result = run_power_ladder(
        _ctx(tmp_path, backend, fixed_atten_db=0.0),
        {"start_db": -5.0, "step_db": 5.0, "stop_db": 10.0, "redline_db": 10.0},
        dwell_s=0.0,
        link_power_db=-20.0,
    )
    assert result["reason"] == "complete"
    assert [rec["target_db"] for rec in result["executed"]] == [-5.0, 0.0, 5.0, 10.0]
    assert [rec["tx_gain_db"] for rec in result["executed"]] == [55.0, 60.0, 65.0, 70.0]
    # set_tx_gain 包含 4 档阶梯（55, 60, 65, 70）及收尾 stop_transmit_safely 置 0
    assert backend.set_tx_gain.call_args_list == [
        call(55.0),
        call(60.0),
        call(65.0),
        call(70.0),
        call(0),
    ]
    steps = _power_steps(_read_events(tmp_path))
    assert [s["tx_gain_db"] for s in steps] == [55.0, 60.0, 65.0, 70.0]
    assert steps[2]["achieved_db"] == -5.0 and steps[2]["applied_via"] == "tx_gain"


def test_power_ladder_positive_waiver_exceeding_tx_gain_cap_stops_then_raises(tmp_path):
    """正目标档所需增益超 80 dB 硬上限（+25 dBm → 85 dB）→ 停发射后抛 AttenuationError。"""
    backend = Mock(spec=["set_tx_gain", "get_tx_gain", "stop_tx"])
    backend.get_tx_gain.return_value = 60.0
    with pytest.raises(AttenuationError, match="硬上限"):
        run_power_ladder(
            _ctx(tmp_path, backend),
            {"start_db": 25.0, "stop_db": 25.0, "redline_db": 25.0},
            dwell_s=0.0,
        )
    backend.set_tx_gain.assert_any_call(0)
    backend.stop_tx.assert_called_once()


def test_power_ladder_positive_waiver_rejects_attenuator_without_gain(tmp_path):
    """无基线衰减补偿时，仅支持 set_attenuation 的后端无法放大正目标档 → AttenuationError。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    with pytest.raises(AttenuationError, match="负衰减"):
        run_power_ladder(
            _ctx(tmp_path, backend),
            {"start_db": 5.0, "stop_db": 5.0, "redline_db": 5.0},
            dwell_s=0.0,
        )
    backend.set_attenuation.assert_not_called()
    backend.stop_tx.assert_called_once()
