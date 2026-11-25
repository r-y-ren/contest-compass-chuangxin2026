"""R200（域四十一，2026-11-25 B101）阶梯不再失效即停：判据触发后继续扫描，走完全部档位。

承载面＝run_power_ladder 改造：
- 每档都征询——触发后各档照常下发、每档发射钩子、power_step 事件、dwell、判据；
  档位执行记录各留自己的 failed／failure_detail；
- stopped_at＝首个触发档（之后各档再触发不改写）；ladder_stop 在末档之后，其
  failure_detail 取首个触发档的；judge_warning 留痕逻辑不动；
- 终止原因词汇不动：触发过即 'failure'（即使走完全部档位），否则沿既有判法；
- 返回在既有五键外增 levels_scanned（==len(executed)）与 stopped_early（恒 False）；
- 异常路径不变（判据回调抛错：先停发射再透传）；
- 公开函数 read_stopped_early：新 run 读 stopped_early、存量 run 以 stopped_at 推定
  ——含存量 run 20261117-180842 的回读。

档序号口径：档序号＝rung['step']，自 0 起；「第 N 档」＝自 1 数的第 N 个档位
（第 3 档的档序号是 2、第 6 档的是 5）。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest.mock import Mock, call

import pytest

import src.run_power_ladder.run_power_ladder as pl_module
from src.run_power_ladder.run_power_ladder import read_stopped_early, run_power_ladder

#: GB 缺省口径（ladder_params=None）、link=−20 的六档计划：[−25 … 0]，档序号 0–5。
_GB_SIX = {"ladder_params": None, "link_power_db": -20.0}
_SIX_TARGETS = [-25.0, -20.0, -15.0, -10.0, -5.0, 0.0]
#: 上述各档下发到衰减器形态后端的 set_attenuation 实参，按档序。首档 −25 请求衰减
#: 25 dB——细档域顶 20 不及，粗档 30 dB 模块接入（实达 30、残差 −5）；其余档细档
#: 直给（衰减量=|target_db|）。组合择档归 set_channel_attenuation，这里只用它钉
#: 「六档按序各下发一次」。
_SIX_ATTEN = [30.0, 20.0, 15.0, 10.0, 5.0, 0.0]
_SIX_STEPS = [0, 1, 2, 3, 4, 5]

#: 存量 run 20261117-180842 的协议结果（result.json 的 scenario_result.result）原样提取。
#: 出处：fn_work/runs/20261117-180842/result.json（run 目录不入库）的
#: scenario_result.result，来源文件
#: sha256=f68dbe32b79fe488c061f067861df206f246ce21b25442ee845b2b333c786a6b，
#: 2026-11-25 提取。
_FN_WORK = Path(__file__).resolve().parents[2]
_LEGACY_FIXTURE = _FN_WORK / "tests" / "fixtures" / "runs" / "20261117-180842_scenario_result.json"
#: 夹具守卫：文件被悄悄改动即红。
_LEGACY_FIXTURE_SHA256 = "bce7325569f35a56c07d62b7c8c60e3cf3ff8d3f0e9d5d9b7743db13f6252be9"
_LEGACY_ORIGIN = _FN_WORK / "runs" / "20261117-180842" / "result.json"


def _reject_constant(name: str) -> None:
    """严格解析哨兵：行内出现 NaN/Infinity/-Infinity 字面量即判失败。"""
    raise ValueError(f"非法 JSON 字面量: {name}")


def _read_events(run_dir) -> list[dict]:
    """逐行严格读回 events.jsonl。"""
    raw = (run_dir / "events.jsonl").read_text(encoding="utf-8")
    return [json.loads(line, parse_constant=_reject_constant) for line in raw.splitlines()]


def _ctx(tmp_path, backend) -> dict:
    return {"backend": backend, "run_dir": str(tmp_path)}


def _power_steps(events: list[dict]) -> list[dict]:
    return [event for event in events if event["type"] == "power_step"]


def _spy_stop_transmit(monkeypatch) -> list[dict]:
    """在阶梯模块的 stop_transmit_safely 名字上挂透传探针（转调真函数），记每次调用的
    context——收尾次数与 context reason 的见证。"""
    contexts: list[dict] = []
    real = pl_module.stop_transmit_safely

    def _spy(backend=None, context=None, run_token=None):
        contexts.append(context)
        return real(backend, context=context, run_token=run_token)

    monkeypatch.setattr(pl_module, "stop_transmit_safely", _spy)
    return contexts


# ---- ① 每档照常征询、执行记录各留 failed／failure_detail；② stopped_at 取首个触发档 ----


def test_r200_third_rung_over_threshold_scans_all_six_rungs(tmp_path, monkeypatch):
    """六档计划、第 3 档（档序号 2）超阈且之后各档也超阈：判据被征询 6 次；executed
    六档、第 3–6 档 failed=True 且各有自己的 failure_detail；stopped_at==第 3 档序号 2；
    reason 'failure'；levels_scanned 6；stopped_early False（read_stopped_early 回读亦
    False）；ladder_stop 在 6 条 power_step 之后、failure_detail 是第 3 档的。触发后
    各档照常「下发→发射钩子→power_step→dwell→判据」，收尾停发射只此一次。"""
    journal: list = []
    events_path = tmp_path / "events.jsonl"
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    backend.set_attenuation.side_effect = lambda atten: journal.append(("set", atten))
    backend.stop_tx.side_effect = lambda: journal.append(("stop_tx",))
    stop_contexts = _spy_stop_transmit(monkeypatch)

    def _rung_tx_cb():
        events = _read_events(tmp_path) if events_path.exists() else []
        # 钩子时刻已落盘的 power_step 数=已完成档数（本档事件尚未盖戳）
        journal.append(("tx", sum(1 for event in events if event.get("type") == "power_step")))
        return {"samples_sent": 1}

    def _dwell(seconds: float) -> None:
        journal.append(("dwell", seconds))

    def _cb(info):
        journal.append(("judge", info["step"]))
        if info["step"] < 2:  # 第 3 档（档序号 2）起超阈，之后各档也超阈
            return {"failed": False}
        return {"failed": True, "detail": f"per_mean=0.{info['step'] + 1}"}

    result = run_power_ladder(
        _ctx(tmp_path, backend),
        failure_cb=_cb,
        dwell_s=0.0,
        dwell_cb=_dwell,
        rung_tx_cb=_rung_tx_cb,
        **_GB_SIX,
    )

    # 计划六档；判据被征询 6 次（触发后不中断）
    assert [rung["target_db"] for rung in result["plan"]["steps"]] == _SIX_TARGETS
    assert [entry[1] for entry in journal if entry[0] == "judge"] == _SIX_STEPS
    # 全程次序：六档逐一「下发→发射钩子→（power_step 落盘）→dwell→判据」，
    # 末档征询之后才停发射（只此一次）
    expected_journal = []
    for step, atten in zip(_SIX_STEPS, _SIX_ATTEN):
        expected_journal += [("set", atten), ("tx", step), ("dwell", 0.0), ("judge", step)]
    expected_journal.append(("stop_tx",))
    assert journal == expected_journal
    assert backend.set_attenuation.call_args_list == [call(atten) for atten in _SIX_ATTEN]
    backend.stop_tx.assert_called_once()
    assert stop_contexts == [{"origin": "run_power_ladder", "reason": "failure"}]
    steps = _power_steps(_read_events(tmp_path))
    assert [event["step"] for event in steps] == _SIX_STEPS

    # 执行记录：六档齐；第 1–2 档无 failed／failure_detail 键，第 3–6 档各带自己的
    assert [rec["step"] for rec in result["executed"]] == _SIX_STEPS
    assert all("failed" not in rec and "failure_detail" not in rec for rec in result["executed"][:2])
    assert [rec.get("failed") for rec in result["executed"][2:]] == [True] * 4
    assert [rec["failure_detail"] for rec in result["executed"][2:]] == [
        "per_mean=0.3",
        "per_mean=0.4",
        "per_mean=0.5",
        "per_mean=0.6",
    ]
    assert result["stopped_at"] == 2 == result["executed"][2]["step"]  # 首个触发档=第 3 档
    assert result["reason"] == "failure"
    assert result["levels_scanned"] == 6 == len(result["executed"])
    assert result["stopped_early"] is False and read_stopped_early(result) is False

    # 终止事件：6 条 power_step 之后、事件流末行；failure_detail 是第 3 档的
    events = _read_events(tmp_path)
    stop_event = events[-1]
    assert stop_event["type"] == "ladder_stop"
    assert all(event["type"] != "ladder_stop" for event in events[:-1])
    assert stop_event["reason"] == "failure" and stop_event["stopped_at"] == 2
    assert stop_event["steps_executed"] == 6
    assert stop_event["failure_detail"] == "per_mean=0.3"  # 不是末个触发档的 0.6
    assert "judge_warning" not in stop_event


def test_r200_only_sixth_rung_over_threshold_scans_all_six(tmp_path):
    """只第 6 档（档序号 5）超阈：判据被征询 6 次、阶梯走完六档——stopped_at==第 6 档
    序号 5、reason 'failure'（GB 计划触红线的 'truncated' 让位给「触发过」）、
    levels_scanned 6、stopped_early False；触发标记只在第 6 档，ladder_stop 在 6 条
    power_step 之后、带第 6 档的 failure_detail。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    consulted: list[int] = []

    def _cb(info):
        consulted.append(info["step"])
        if info["step"] != 5:
            return {"failed": False}
        return {"failed": True, "detail": "per_mean=0.6"}

    result = run_power_ladder(
        _ctx(tmp_path, backend), failure_cb=_cb, dwell_s=0.0, **_GB_SIX
    )

    assert consulted == _SIX_STEPS
    assert result["plan"]["truncated_at"] == 6  # 计划本身触红线：仍判 'failure'
    assert result["stopped_at"] == 5 == result["executed"][5]["step"]
    assert result["reason"] == "failure"
    assert result["levels_scanned"] == 6 == len(result["executed"])
    assert result["stopped_early"] is False
    assert [rec["step"] for rec in result["executed"] if rec.get("failed")] == [5]
    assert result["executed"][5]["failure_detail"] == "per_mean=0.6"
    assert all("failed" not in rec for rec in result["executed"][:5])
    events = _read_events(tmp_path)
    assert [event["step"] for event in _power_steps(events)] == _SIX_STEPS
    stop_event = events[-1]
    assert stop_event["type"] == "ladder_stop" and stop_event["reason"] == "failure"
    assert stop_event["stopped_at"] == 5 and stop_event["failure_detail"] == "per_mean=0.6"
    assert stop_event["steps_executed"] == 6
    backend.stop_tx.assert_called_once()


@pytest.mark.parametrize("first_over", _SIX_STEPS)
def test_r200_first_trigger_at_any_rung_is_the_stopped_at(tmp_path, first_over):
    """首个触发档落在任意一档（档序号 0–5——含真值为假的 0 与末档 5）、其后各档也
    超阈：stopped_at 与 ladder_stop 的 failure_detail 都取首个触发档（之后各档再
    触发不改写，不变成末个触发档 5）；执行记录自该档起各带自己的 failure_detail，
    之前各档无 failed 键；六档全部征询、走完。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    consulted: list[int] = []

    def _cb(info):
        consulted.append(info["step"])
        return {"failed": info["step"] >= first_over, "detail": f"D{info['step']}"}

    result = run_power_ladder(
        _ctx(tmp_path, backend), failure_cb=_cb, dwell_s=0.0, **_GB_SIX
    )

    assert consulted == _SIX_STEPS
    assert result["stopped_at"] == first_over
    assert result["reason"] == "failure"
    assert result["levels_scanned"] == 6 == len(result["executed"])
    assert result["stopped_early"] is False
    # 触发档 failed=True；未触发档不带 failed 键（get 得 None——不是 False）
    assert [rec.get("failed") for rec in result["executed"]] == [
        True if step >= first_over else None for step in _SIX_STEPS
    ]
    assert [
        rec["failure_detail"] for rec in result["executed"] if "failure_detail" in rec
    ] == [f"D{step}" for step in _SIX_STEPS if step >= first_over]
    stop_event = _read_events(tmp_path)[-1]
    assert stop_event["type"] == "ladder_stop" and stop_event["stopped_at"] == first_over
    assert stop_event["failure_detail"] == f"D{first_over}"
    assert stop_event["steps_executed"] == 6


def test_r200_first_trigger_without_detail_not_backfilled_by_later_trigger(tmp_path):
    """首个触发档（第 3 档）不带 detail、其后触发档带 detail：ladder_stop 不附
    failure_detail（取首个触发档的，不拿后来档的顶上）；各档执行记录仍各留自己的。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])

    def _cb(info):
        if info["step"] == 2:
            return {"failed": True}  # 首个触发档无 detail
        if info["step"] >= 3:
            return {"failed": True, "detail": f"D{info['step']}"}
        return {"failed": False}

    result = run_power_ladder(
        _ctx(tmp_path, backend), failure_cb=_cb, dwell_s=0.0, **_GB_SIX
    )

    assert result["stopped_at"] == 2 and result["reason"] == "failure"
    assert result["executed"][2]["failed"] is True
    assert "failure_detail" not in result["executed"][2]
    assert [rec["failure_detail"] for rec in result["executed"][3:]] == ["D3", "D4", "D5"]
    stop_event = _read_events(tmp_path)[-1]
    assert stop_event["type"] == "ladder_stop" and stop_event["stopped_at"] == 2
    assert "failure_detail" not in stop_event


def test_r200_judge_warning_logic_unchanged_alongside_first_trigger(tmp_path):
    """judge_warning 留痕那行逻辑不动：形状错 warning 仍逐档覆写、ladder_stop 带最后
    一条；与首个触发档的 failure_detail 并存互不干扰（形状错档仍按未失效）。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])

    def _cb(info):
        step = info["step"]
        if step == 0:
            return {"detail": "半截判据@0"}  # 形状错（缺 failed 键）
        if step == 3:
            return "garbage@3"  # 形状错（非 dict）——最后一条 warning
        return {"failed": step in (2, 4), "detail": f"D{step}" if step in (2, 4) else None}

    result = run_power_ladder(
        _ctx(tmp_path, backend), failure_cb=_cb, dwell_s=0.0, **_GB_SIX
    )

    assert result["reason"] == "failure" and result["stopped_at"] == 2
    assert "半截判据@0" in result["executed"][0]["warning"]
    assert "garbage@3" in result["executed"][3]["warning"]
    assert "failed" not in result["executed"][3]  # 形状错档按未失效
    assert result["executed"][4]["failure_detail"] == "D4"
    stop_event = _read_events(tmp_path)[-1]
    assert "garbage@3" in stop_event["judge_warning"]  # 最后一条 warning（既有逻辑）
    assert stop_event["failure_detail"] == "D2"  # 首个触发档
    assert stop_event["stopped_at"] == 2


# ---- ③ reason 词汇不动：触发过即 failure，否则沿既有 complete／max_steps／truncated ----


_REASON_SHAPES = [
    pytest.param(
        {"start_db": -30.0, "step_db": 5.0, "stop_db": -5.0}, "complete", 6, id="complete"
    ),
    pytest.param(
        {"start_db": -30.0, "step_db": 5.0, "stop_db": -5.0, "max_steps": 3},
        "max_steps",
        3,
        id="max_steps",
    ),
    pytest.param(None, "truncated", 6, id="truncated"),
]


@pytest.mark.parametrize(("ladder_params", "reason", "n_rungs"), _REASON_SHAPES)
@pytest.mark.parametrize("last_rung_over", [False, True], ids=["never_over", "last_rung_over"])
def test_r200_reason_failure_whenever_triggered_else_existing(
    tmp_path, monkeypatch, ladder_params, reason, n_rungs, last_rung_over
):
    """从未超阈→走完全程、reason 沿既有判法（complete／max_steps／truncated）、
    stopped_at None、stopped_early False、无 failed 标记；末档超阈→同一计划的 reason
    一律 'failure'（即使走完了全部档位）。两变体判据都每档征询一次、levels_scanned
    ==计划档数、收尾停发射只此一次且 context reason 与 ladder_stop 同词。"""
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    consulted: list[int] = []
    stop_contexts = _spy_stop_transmit(monkeypatch)

    def _cb(info):
        consulted.append(info["step"])
        if last_rung_over and info["step"] == n_rungs - 1:
            return {"failed": True, "detail": "D-last"}
        return {"failed": False}

    result = run_power_ladder(
        _ctx(tmp_path, backend),
        ladder_params,
        failure_cb=_cb,
        dwell_s=0.0,
        link_power_db=-20.0,
    )

    assert len(result["plan"]["steps"]) == n_rungs
    assert consulted == list(range(n_rungs))
    assert [rec["step"] for rec in result["executed"]] == list(range(n_rungs))
    assert result["levels_scanned"] == n_rungs == len(result["executed"])
    assert result["stopped_early"] is False
    assert len(stop_contexts) == 1 and stop_contexts[0]["origin"] == "run_power_ladder"
    assert stop_contexts[0]["reason"] == result["reason"]
    stop_event = _read_events(tmp_path)[-1]
    assert stop_event["type"] == "ladder_stop"
    assert stop_event["reason"] == result["reason"]
    assert stop_event["stopped_at"] is result["stopped_at"]
    if last_rung_over:
        assert result["reason"] == "failure"
        assert result["stopped_at"] == n_rungs - 1
        assert [rec["step"] for rec in result["executed"] if rec.get("failed")] == [n_rungs - 1]
        assert stop_event["failure_detail"] == "D-last"
    else:
        assert result["reason"] == reason
        assert result["stopped_at"] is None
        assert all("failed" not in rec for rec in result["executed"])
        assert "failure_detail" not in stop_event
    assert len(_power_steps(_read_events(tmp_path))) == n_rungs  # ladder_stop 在全部档位之后


# ---- ⑤ 异常路径不变：判据回调抛错，先停发射再透传 ----


def test_r200_failure_cb_raises_at_fourth_rung_stops_tx_then_propagates(tmp_path, monkeypatch):
    """判据回调在第 4 档（档序号 3）抛错——第 3 档已触发过、阶梯照常走到第 4 档才抛：
    异常路径语义不变，先停发射再原样透传（stop_transmit_safely 的 context reason
    'error' 不动）；前四档已征询、第 5–6 档不再下发，异常路径不补 ladder_stop。"""
    journal: list = []
    backend = Mock(spec=["set_attenuation", "stop_tx"])
    backend.stop_tx.side_effect = lambda: journal.append("stop_tx")
    stop_contexts = _spy_stop_transmit(monkeypatch)

    def _cb(info):
        journal.append(f"judge{info['step']}")
        if info["step"] == 3:  # 第 4 档（档序号 3）抛错
            raise RuntimeError("判据在第 4 档抛错")
        if info["step"] == 2:  # 第 3 档已触发：阶梯不中断，照常走到第 4 档
            return {"failed": True, "detail": "per_mean=0.3"}
        return {"failed": False}

    with pytest.raises(RuntimeError, match="判据在第 4 档抛错"):
        run_power_ladder(_ctx(tmp_path, backend), failure_cb=_cb, dwell_s=0.0, **_GB_SIX)
    journal.append("caller_resumed")

    assert journal == ["judge0", "judge1", "judge2", "judge3", "stop_tx", "caller_resumed"]
    backend.stop_tx.assert_called_once()  # 先停发射（第 4 档征询时）再透传到调用方
    assert backend.set_attenuation.call_args_list == [call(atten) for atten in _SIX_ATTEN[:4]]  # 第 5–6 档未下发
    assert stop_contexts == [
        {
            "origin": "run_power_ladder",
            "reason": "error",
            "error": "RuntimeError: 判据在第 4 档抛错",
        }
    ]
    events = _read_events(tmp_path)
    assert [event["step"] for event in _power_steps(events)] == [0, 1, 2, 3]
    assert all(event["type"] != "ladder_stop" for event in events)


# ---- ⑥ read_stopped_early：新 run 读键，存量 run 以 stopped_at 推定 ----


def test_r200_read_stopped_early_exported_in_all():
    """公开函数登记：read_stopped_early 在模块 __all__ 里且可调用。"""
    assert "read_stopped_early" in pl_module.__all__
    assert pl_module.__all__.count("read_stopped_early") == 1
    assert callable(read_stopped_early)


@pytest.mark.parametrize("value", [False, True])
def test_r200_read_stopped_early_new_run_reads_key(value):
    """新 run（带 stopped_early 键）：原样读回键值 False／True——键在位即以键为准，
    不看 stopped_at（全程扫描的失效 run：stopped_at 非 None 而不早停）。"""
    fresh = {"status": "failed", "stopped_at": 2, "stopped_early": value}
    assert read_stopped_early(fresh) is value
    assert type(read_stopped_early(fresh)) is bool


def test_r200_read_stopped_early_legacy_without_key_infers_from_stopped_at():
    """存量 run（无 stopped_early 键）：以 stopped_at 非 None 推定早停——触发过即
    True；从未触发（stopped_at None，连键都没有亦然）False。"""
    early = {"status": "failed", "stopped_at": 4, "steps_executed": 5}
    assert "stopped_early" not in early
    assert read_stopped_early(early) is True
    completed = {"status": "completed", "stopped_at": None, "steps_executed": 6}
    assert read_stopped_early(completed) is False
    assert read_stopped_early({"status": "completed"}) is False


@pytest.mark.parametrize(
    "bad", [None, 42, "x", b"{}", [{}], ("a",), {"stopped_early", "x"}], ids=repr
)
def test_r200_read_stopped_early_non_dict_rejected(bad):
    """入参非 dict→TypeError（不按 Mapping 宽容：口径写明 dict）。"""
    with pytest.raises(TypeError, match="protocol_result"):
        read_stopped_early(bad)


@pytest.mark.parametrize(
    "bad", [1, 0, 1.0, 0.0, "false", "true", None, [], {}], ids=repr
)
def test_r200_read_stopped_early_non_bool_value_rejected(bad):
    """stopped_early 在位但非内置 bool（1／0／"false"／"true"／None／容器）→ValueError：
    不猜、不强制转换，也不回落到 stopped_at 推定。"""
    with pytest.raises(ValueError, match="stopped_early"):
        read_stopped_early({"stopped_early": bad, "stopped_at": 4})


def test_r200_legacy_early_stopped_run_reads_back_true():
    """存量 run 回读：run 20261117-180842（R200 之前——判据于档序号 4 触发即停，
    六档计划只执行了 5 档，第 6 档从未下发）的协议结果无 stopped_early 键、
    stopped_at=4 → read_stopped_early 为 True。

    夹具 fn_work/tests/fixtures/runs/20261117-180842_scenario_result.json 是该 run 的
    result.json 里 scenario_result.result 的原样提取（2026-11-25 提取；来源文件
    sha256=f68dbe32b79fe488c061f067861df206f246ce21b25442ee845b2b333c786a6b，
    run 目录不入库）。先核夹具 sha256（防被悄悄改动）；原文件在盘时再断言其
    scenario_result.result 与夹具逐值相等——缺则不断言这一条，用例本身不 skip。"""
    raw = _LEGACY_FIXTURE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == _LEGACY_FIXTURE_SHA256
    legacy = json.loads(raw)
    # 存量早停形态：六档计划只走 5 档、判据于档序号 4 触发、无 stopped_early 键
    assert "stopped_early" not in legacy
    assert legacy["stopped_at"] == 4 and legacy["steps_executed"] == 5
    assert [rung["step"] for rung in legacy["plan"]["steps"]] == _SIX_STEPS
    assert read_stopped_early(legacy) is True
    if _LEGACY_ORIGIN.exists():
        origin = json.loads(_LEGACY_ORIGIN.read_bytes())
        assert origin["scenario_result"]["result"] == legacy


# ---------------------------------------------------------------------------
# 主会话补（B101 批间门处置，2026-11-26；对抗审查 A5）：存量 run 读回的末档边界
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "stopped_at, expected",
    [(5, False), (4, True), (0, True)],
    ids=["trigger-at-last-planned-step", "before-last", "first-level"],
)
def test_r200_legacy_first_trigger_at_last_planned_step_is_not_early(stopped_at, expected):
    """存量 run 的首个触发档恰是计划末档（六档计划的第 5 档）——旧阶梯在这一档中断，但
    计划本就走到了末档，没有早停，回读为 False；触发在末档之前才是 True。"""
    legacy = {
        "status": "failed",
        "plan": {"steps": [{"step": index} for index in range(6)]},
        "stopped_at": stopped_at,
        "steps_executed": stopped_at + 1,
    }
    assert read_stopped_early(legacy) is expected


def test_r200_legacy_without_usable_plan_still_infers_from_stopped_at():
    """计划缺失或形状不认识时无从判断末档——仍按“触发过即早停”推定；没触发过为 False。"""
    assert read_stopped_early({"status": "failed", "stopped_at": 4}) is True
    assert read_stopped_early({"status": "failed", "stopped_at": None}) is False
    assert read_stopped_early({"status": "failed", "plan": {"steps": "坏形状"}, "stopped_at": 5}) is True
    assert read_stopped_early({"status": "failed", "plan": {"steps": [{"step": True}]}, "stopped_at": 1}) is True
    assert read_stopped_early({"status": "failed", "plan": {"steps": []}, "stopped_at": 0}) is True


def test_r200_new_run_key_wins_over_the_legacy_inference():
    """新 run 带 stopped_early 键时只读键：哪怕 stopped_at 恰是计划末档，键说 False 就是
    False；键为 True（理论上不会出现）也照读。"""
    base = {"status": "failed", "plan": {"steps": [{"step": index} for index in range(6)]}}
    assert read_stopped_early({**base, "stopped_at": 5, "stopped_early": False}) is False
    assert read_stopped_early({**base, "stopped_at": None, "stopped_early": True}) is True
