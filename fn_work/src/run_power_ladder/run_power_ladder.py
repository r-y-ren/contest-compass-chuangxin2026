"""功率阶梯执行：计划→逐档衰减下发+事件→判据触发后继续扫描→末档后收尾停发射——重写规约与签名意图详见 fn_docs/responsibility.md。

编排职责（计划归 plan_ladder_steps、档位下发归 set_channel_attenuation、落盘归
append_event、停发射归 stop_transmit_safely，本函数只做编排）：
- 衰减／增益映射口径：阶梯档位 target_db ≤ 0（常规/红线以内）按「衰减量=−target_db」交
  set_channel_attenuation 下发（−5dB→衰减 5dB、0dB→衰减 0dB）；若审计豁免（R52
  power_waiver）抬高 redline_db 使 target_db > 0（如 +5/+10 dBm），走正向增益增幅
  （target_gain_db = resolve_base_tx_gain() + target_db − fixed_atten_db，不超过
  _MAX_BASE_TX_GAIN_DB=80dB），不再对正目标取 abs() 误转成反向衰减。
- 逐档次序：下发→rung_tx_cb（可选每档发射钩子，缺省 None=既有调用方零变，
  R137 域三十一）→power_step 事件（step/target_db/dwell_s+组合字段）→dwell
  （time.sleep(dwell_s)，0 合法可测）→failure_cb(该档记录的副本)。每档都征询：
  返回 {'failed': True} 不再中断阶梯（R200 域四十一）——该档执行记录记 failed
  （detail 非 None 另记 failure_detail），照常走下一档直到计划末档，收尾只此一次；
  返回形状错（非 dict 或缺 'failed' 键）视为未失效并在该档执行记录记 warning；
  failure_cb 自身异常与下发/落盘/每档发射钩子异常同走「先停发射再透传」。
- 终止留痕：判据触发过与从未触发同走完全部档位，收尾均在停发射之后追加
  ladder_stop 事件（事件流末行见证 stop_tx 先于终止记录——安全动作先于终止语义
  落盘；事件的 stopped_at 与 failure_detail 取首个触发档，之后各档再触发不改写）；
  判据形状错 warning 留痕于该档执行记录与 ladder_stop 事件（'judge_warning' 字段，
  B9低#4）；异常路径不补终止事件（落盘本身可能即失败源），仅停发射后原样透传。
- reason 口径：'failure'=判据触发过（已走完全部档位——不再表示早停，早停由返回的
  stopped_early 表达；stopped_at=首个触发档索引）；'truncated'=计划被
  0dBm 红线截断（truncated_at 非 None，截断档未执行）；'complete'=stop_db 命中的
  完整计划——含 stop 恰在第 max_steps 档命中（两条件同真时 stop 命中优先，复核遗留2）；
  'max_steps'=max_steps 用尽且未命中 stop_db 的完整步数（GB 模式无 stop 概念，
  步数尽即 max_steps，B9低#5）。
- 汇总键（R200）：levels_scanned=实际征询过的档数（==len(executed)）、stopped_early
  恒 False（阶梯不再早停）；R200 之前的存量早停 run（结果无 stopped_early 键）的
  读回口径见 read_stopped_early——以 stopped_at 非 None 推定早停。
- 每轮停发射保真（B9中#1）：ctx 未提供 run_token（缺键或 None）时每次调用自生成
  '_auto:'+uuid4().hex 写入 ctx 并贯通 set_channel_attenuation（经 ctx）/
  stop_transmit_safely（经参数）链路——同 backend 连续多轮阶梯各配独立 token，停发射按
  (backend, token) 运行级幂等，每轮收尾均实际停发射（缺省 None 会退化为进程级幂等，
  二轮 already_stopped 即漏停）。ctx 复用防误继承（复核遗留1）：再次进入时
  ctx['run_token'] 为 '_auto:' 前缀 str 视为自家上轮旧 token 一律换新——同 ctx 跨轮
  复用每轮仍实停；外部 token（无前缀）不覆盖，调用方口径优先。
- 发射前拒绝（无需停发射）：dwell_s 为 bool/非实数/NaN/±inf/负 → ValueError；
  计划域错误（PlanError/ValueError）与 failure_cb 不可调用（TypeError）在发射前透传。
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable
from numbers import Real
from uuid import uuid4

from .plan_ladder_steps import _DEFAULT_MAX_STEPS, PlanError, plan_ladder_steps
from src.set_channel_attenuation.set_channel_attenuation import (
    _COARSE_SEMANTICS_GAIN_BUDGET,
    AttenuationError,
    _baseline_db,
    set_channel_attenuation,
)
from src.shared.append_event import EventWriteError, append_event
from src.shared.resolve_base_tx_gain import _MAX_BASE_TX_GAIN_DB, resolve_base_tx_gain
from src.shared.stop_transmit_safely import stop_transmit_safely

#: 自生成 run_token 内部前缀：识别自家上轮旧 token——ctx 跨轮复用时换新防误继承
#: （外部 token 无此前缀，不覆盖；前缀含 ':' 保证与常规 hex/业务 token 空间不相交）。
_AUTO_TOKEN_PREFIX = "_auto:"

#: 错误契约随本函数透传不捕获，重导出供调用方就地导入。
__all__ = [
    "AttenuationError",
    "EventWriteError",
    "PlanError",
    "read_stopped_early",
    "run_power_ladder",
]


def _dwell_seconds(dwell_s: float) -> float:
    """dwell_s 规整校验：拒 bool/非实数/NaN/±inf/负数，返回非负 float。"""
    if isinstance(dwell_s, bool) or not isinstance(dwell_s, Real):
        raise ValueError(f"dwell_s 必须为实数（bool/非数值一律拒绝）：{dwell_s!r}")
    dwell = float(dwell_s)
    if not math.isfinite(dwell):
        raise ValueError(f"dwell_s 必须为有限数（拒 NaN/±inf）：{dwell_s!r}")
    if dwell < 0.0:
        raise ValueError(f"dwell_s 不能为负（档间停留时长），实际: {dwell}")
    return dwell


def _apply_positive_target_rung(ctx: dict, target_power_db: float) -> dict:
    """R52 审计豁免正向功率档（target_db > 0 dBm）下发：提升 TX 增益而非反向取 abs 衰减。

    保持与 set_channel_attenuation 同形事件与返回结构，避免对 +5/+10 dBm 误下发
    5/10 dB 衰减（导致增益比 0 dBm 更低）。
    """
    if not isinstance(ctx, dict):
        raise ValueError(f"ctx 必须为 dict，实际: {type(ctx).__name__}")
    baseline = _baseline_db(ctx)
    request_db = -float(target_power_db) + (baseline if baseline is not None else 0.0)
    combo: dict = {
        "coarse": "bypass",
        "coarse_db": 0.0,
        "fine_step_db": 0.0,
        "fine_actual_db": 0.0,
        "achieved_db": request_db,
        "residual_db": 0.0,
        "fine_from": "direct_gain",
    }
    if baseline is not None:
        combo["fixed_atten_db"] = baseline

    backend = ctx.get("backend")
    applied: bool | str = False
    applied_via: str | None = None
    applied_detail: str | None = None
    reason: str | None = None
    dispatched = combo

    if backend is not None:
        set_attenuation = getattr(backend, "set_attenuation", None)
        if callable(set_attenuation):
            if request_db < 0.0:
                raise AttenuationError(
                    f"正目标档 +{target_power_db:g} dBm 需增益提升（等效衰减 {request_db:g} dB），"
                    "程控衰减器无法提供负衰减",
                    reachable_max_db=0.0,
                    coarse_top_db=0.0,
                    fine_top_db=0.0,
                    reachable_min_db=0.0,
                )
            att_ctx = {k: v for k, v in ctx.items() if k != "fixed_atten_db"}
            res = set_channel_attenuation(att_ctx, request_db)
            if baseline is not None:
                res["fixed_atten_db"] = baseline
            return res

        set_tx_gain = getattr(backend, "set_tx_gain", None)
        if callable(set_tx_gain):
            get_tx_gain = getattr(backend, "get_tx_gain", None)
            if not callable(get_tx_gain):
                set_tx_gain(-request_db)
                applied = "unknown_gain"
                applied_via = "set_tx_gain"
            else:
                base_db = resolve_base_tx_gain()
                target_gain_db = base_db - request_db
                if target_gain_db > _MAX_BASE_TX_GAIN_DB:
                    raise AttenuationError(
                        f"正目标档 +{target_power_db:g} dBm 所需增益 {target_gain_db:g} dB "
                        f"超出硬上限 {_MAX_BASE_TX_GAIN_DB:g} dB",
                        reachable_max_db=base_db,
                        coarse_top_db=0.0,
                        fine_top_db=base_db,
                    )
                dispatched = dict(combo)
                if target_gain_db < 0.0:
                    set_tx_gain(0.0)
                    dispatched["achieved_db"] = base_db
                    dispatched["residual_db"] = request_db - base_db
                    dispatched["tx_gain_db"] = 0.0
                    dispatched["coarse_semantics"] = _COARSE_SEMANTICS_GAIN_BUDGET
                    applied = "partial"
                    applied_via = "tx_gain"
                    applied_detail = "gain_floor"
                else:
                    set_tx_gain(target_gain_db)
                    dispatched["tx_gain_db"] = target_gain_db
                    dispatched["coarse_semantics"] = _COARSE_SEMANTICS_GAIN_BUDGET
                    applied = True
                    applied_via = "tx_gain"
        else:
            reason = "no_backend"
    else:
        reason = "no_backend"

    run_dir = ctx.get("run_dir")
    if run_dir is not None:
        event: dict = {
            "type": "attenuation",
            "target_db": float(request_db),
            **dispatched,
            "applied": applied,
        }
        if applied_detail is not None:
            event["applied_detail"] = applied_detail
        if applied_via is not None and applied != "unknown_gain":
            event["applied_via"] = applied_via
        if reason is not None:
            event["reason"] = reason
        append_event(run_dir, event)

    result = dict(dispatched)
    result["target_db"] = float(request_db)
    result["applied"] = applied
    if applied_via is not None:
        result["applied_via"] = applied_via
    if applied_detail is not None:
        result["applied_detail"] = applied_detail
    if reason is not None:
        result["reason"] = reason
    return result


def _consult_failure_cb(failure_cb: Callable | None, record: dict) -> dict:
    """征询失效判据：返回 {'failed', 'detail', 'warning'}（形状错→未失效+warning）。

    判据以该档记录的**副本**入参（判据侧改写不污染执行记录）；返回非 dict 或缺
    'failed' 键视为形状错——按未失效处理并在 warning 中如实记录原始返回值，
    不让半截判据静默当作"未失效"而无痕。
    """
    if failure_cb is None:
        return {"failed": False, "detail": None, "warning": None}
    verdict = failure_cb(dict(record))
    if not isinstance(verdict, dict) or "failed" not in verdict:
        return {
            "failed": False,
            "detail": None,
            "warning": (
                f"failure_cb 返回形状错（非 dict 或缺 'failed' 键），视为未失效: {verdict!r}"
            ),
        }
    return {"failed": bool(verdict["failed"]), "detail": verdict.get("detail"), "warning": None}


def run_power_ladder(
    ctx: dict,
    ladder_params: dict | None,
    failure_cb: Callable | None = None,
    dwell_s: float = 1.0,
    dwell_cb: Callable[[float], None] | None = None,
    link_power_db: float = 0.0,
    rung_tx_cb: Callable[[], dict] | None = None,
) -> dict:
    """执行功率阶梯：计划展开→逐档（下发+事件+dwell+判据）→判据触发后继续扫描，走完全部档位后收尾停发射。

    :param ctx: 运行上下文（backend/run_dir/run_token/attenuator_cal 等，直传
        set_channel_attenuation；run_dir 亦为本函数事件落盘目录，缺省 None=纯执行不落事件；
        未提供 run_token（缺键或 None）时自生成 '_auto:'+uuid4().hex 写入 ctx 并贯通
        下发/停发射链路——每轮独立 token 保证同 backend 连续多轮每轮实停（B9中#1）；
        ctx 跨轮复用时 '_auto:' 前缀旧 token 每轮换新防误继承（复核遗留1），
        外部 token（无前缀）不覆盖）
    :param ladder_params: 梯度参数（start_db/step_db/stop_db/max_steps），None=GB 缺省口径
    :param failure_cb: 失效判据回调，每档都以该档记录 dict 征询，返回
        {'failed': bool, 'detail': …}；返回 {'failed': True} 不再中断阶梯（R200：
        该档记录记 failed，detail 非 None 另记 failure_detail，之后照常走下一档）；
        None=永不失效；形状错视为未失效记 warning（该档记录与 ladder_stop 事件
        'judge_warning' 字段均留痕，B9低#4）
    :param dwell_s: 档间停留时长（秒），负/bool/非实数/NaN/±inf → ValueError（发射前拒绝）
    :param dwell_cb: 档间停留回调（R88 交错缝：发射窗监测采集 tick 的承载位，
        None=纯睡眠 time.sleep(dwell)）；逐档以规整后 dwell 秒入参调用，其异常与下发/
        落盘异常同走「先停发射再透传」；非 callable 且非 None → TypeError（发射前拒绝）
    :param link_power_db: 被测链路发射功率（dBm），GB 缺省口径的阶梯基准
    :param rung_tx_cb: 可选每档发射钩子（R137 域三十一：每档重发），None=既有
        调用方行为零变（不调发射）；在位时每档恰调用一次，次序=该档
        set_channel_attenuation 之后、power_step 事件之前（发射=档内动作先于
        事件盖戳，事件时序即「该档发射中」）；返回值不并入档记录/事件（阶梯
        返回结构不变）；其异常与下发/落盘异常同走「先停发射再透传」；
        非 callable 且非 None → TypeError（发射前拒绝）
    :return: ``{'executed': [各档记录（触发档各带 failed／failure_detail）],
        'stopped_at': 首个触发档索引|None, 'reason': 'complete'|'failure'|'truncated'|'max_steps',
        'plan': 计划, 'stop_result': 停发射结果, 'levels_scanned': 实际征询过的档数,
        'stopped_early': False}``
    :raises PlanError/ValueError/TypeError: 发射前拒绝（计划域/停留时长/判据与停留及发射钩子形态），透传不停发射
    :raises AttenuationError/EventWriteError/Exception: 档间任何异常（含后端方法与判据自身
        异常）——先 stop_transmit_safely 再原样透传
    """
    dwell = _dwell_seconds(dwell_s)
    if failure_cb is not None and not callable(failure_cb):
        raise TypeError(f"failure_cb 必须为可调用或 None，实际: {type(failure_cb).__name__}")
    if dwell_cb is not None and not callable(dwell_cb):
        raise TypeError(f"dwell_cb 必须为可调用或 None，实际: {type(dwell_cb).__name__}")
    # R137（域三十一）：每档发射钩子形态预检同 failure_cb/dwell_cb 口径（发射前拒绝）。
    if rung_tx_cb is not None and not callable(rung_tx_cb):
        raise TypeError(f"rung_tx_cb 必须为可调用或 None，实际: {type(rung_tx_cb).__name__}")

    # ① 计划：PlanError/ValueError 透传（尚未发射，无需停发射路径）
    plan = plan_ladder_steps(link_power_db, ladder_params)

    # ctx 形状容错取键：异常路径停发射需要 backend/run_token；ctx 非 dict 时取 None
    # （set_channel_attenuation 会对非 dict ctx 显式 ValueError，届时同样走停发射透传）
    ctx_fields = ctx if isinstance(ctx, dict) else {}
    backend = ctx_fields.get("backend")
    run_dir = ctx_fields.get("run_dir")
    # 每轮停发射保真（B9中#1 + 复核遗留1）：未提供 token 时自生成 '_auto:' 前缀
    # token 写入 ctx——同 backend 连续多轮各配独立 token，停发射按 (backend, token)
    # 运行级幂等每轮实停（缺省 None 退化为进程级幂等，二轮 already_stopped 即漏停）；
    # 再次进入时识别到自家旧 '_auto:' token（同 ctx 跨轮复用残留）一律换新——
    # 外部 token（无前缀的 str 或其他值）不覆盖，调用方口径优先。
    run_token = ctx_fields.get("run_token")
    if run_token is None or (
        isinstance(run_token, str) and run_token.startswith(_AUTO_TOKEN_PREFIX)
    ):
        run_token = f"{_AUTO_TOKEN_PREFIX}{uuid4().hex}"
        ctx_fields["run_token"] = run_token

    executed: list[dict] = []
    stopped_at: int | None = None
    failure_detail = None
    judge_warning: str | None = None

    # ② 逐档：下发→每档发射钩子→power_step 事件→dwell→判据；任何异常先停发射再透传
    # （R200：判据触发不中断，计划内每一档都走到判据这一步）
    try:
        for rung in plan["steps"]:
            target_db = float(rung["target_db"])
            if target_db <= 0.0:
                atten_db = 0.0 if target_db == 0.0 else -target_db
                combo = set_channel_attenuation(ctx, atten_db)
            else:
                combo = _apply_positive_target_rung(ctx, target_db)
            # R137（域三十一）每档重发：发射钩子在档增益下发之后、power_step 事件
            # 之前每档恰一次（先增益后发射；事件盖戳即「该档发射中」）。返回值
            # 不并入记录/事件（阶梯返回结构不变）；异常沿本 try 既有
            # 「先停发射再透传」链透传（停发射兜底归编排层既有链）。
            if rung_tx_cb is not None:
                rung_tx_cb()
            record: dict = {
                "step": rung["step"],
                "dwell_s": dwell,
                **combo,
                # B63/F1：combo 现携 target_db=衰减请求值（正 dB）；power_step 的
                # target_db 口径仍是名义档位 dBm（负值档），显式覆盖保既有语义。
                "target_db": rung["target_db"],
            }
            executed.append(record)
            if run_dir is not None:
                append_event(run_dir, {"type": "power_step", **record})
            dwell_cb(dwell) if dwell_cb is not None else time.sleep(dwell)
            verdict = _consult_failure_cb(failure_cb, record)
            if verdict["warning"] is not None:
                record["warning"] = verdict["warning"]
                judge_warning = verdict["warning"]  # 终止事件留痕（B9低#4）
            if verdict["failed"]:
                # R200（域四十一）：判据触发不再中断阶梯——不 break，照常走下一档直到
                # 计划末档再统一收尾。执行记录各档留各自的 failed／failure_detail；
                # stopped_at 与终止事件的 failure_detail 只认首个触发档（失效电平表
                # 取法不变，之后各档再触发不改写）。档序号自 0 起，判 None 不判真值。
                record["failed"] = True
                if verdict["detail"] is not None:
                    record["failure_detail"] = verdict["detail"]
                if stopped_at is None:
                    stopped_at = rung["step"]
                    failure_detail = verdict["detail"]
    except BaseException as exc:  # noqa: BLE001 - 先停发射再透传（含 KI/SystemExit 族）
        stop_transmit_safely(
            backend,
            context={
                "origin": "run_power_ladder",
                "reason": "error",
                "error": f"{type(exc).__name__}: {exc}",
            },
            run_token=run_token,
        )
        raise

    # ③ reason 判定：判据触发 > 红线截断 > stop_db 命中 > max_steps 用尽。
    # stop 与步数同真优先级（复核遗留2）：stop 恰在第 max_steps 档命中时
    # 「步数==max_steps」与「末档 target_db==stop_db」两条件同真——以 stop 命中
    # 优先判 'complete'；仅步数==max_steps 且未命中 stop 才判 'max_steps'。
    # GB 模式无 stop_db（无尽点口径），维持步数尽即 max_steps 的既有判法。
    # R200：判据触发过即 'failure'——词汇与判定不动（含义=判据触发过并已走完全程，
    # 不再表示早停）。
    if stopped_at is not None:
        reason = "failure"
    elif plan["truncated_at"] is not None:
        reason = "truncated"
    else:
        params = ladder_params if isinstance(ladder_params, dict) else {}
        max_steps = params.get("max_steps", _DEFAULT_MAX_STEPS)
        stop_db = params.get("stop_db")
        stop_hit = (
            stop_db is not None
            and bool(plan["steps"])
            and math.isclose(
                plan["steps"][-1]["target_db"], float(stop_db), rel_tol=0.0, abs_tol=1e-9
            )
        )
        reason = "complete" if stop_hit or len(plan["steps"]) != max_steps else "max_steps"

    # 统一收尾（R200：判据触发过与从未触发同样走完计划全部档位才到此）：先停发射，
    # 终止语义其后落盘（末行见证停发射在先）
    stop_result = stop_transmit_safely(
        backend,
        context={"origin": "run_power_ladder", "reason": reason},
        run_token=run_token,
    )
    if run_dir is not None:
        stop_event: dict = {
            "type": "ladder_stop",
            "reason": reason,
            "stopped_at": stopped_at,
            "steps_executed": len(executed),
            "stop_status": stop_result["status"],
        }
        if failure_detail is not None:
            stop_event["failure_detail"] = failure_detail
        if judge_warning is not None:
            stop_event["judge_warning"] = judge_warning
        append_event(run_dir, stop_event)

    # ④ 返回（R200 增两键：levels_scanned=实际征询过的档数、stopped_early 恒 False）
    return {
        "executed": executed,
        "stopped_at": stopped_at,
        "reason": reason,
        "plan": plan,
        "stop_result": stop_result,
        "levels_scanned": len(executed),
        "stopped_early": False,
    }


def read_stopped_early(protocol_result: dict) -> bool:
    """协议结果的 stopped_early 读回口径：新 run 读 stopped_early，存量 run 以 stopped_at 推定早停。

    入参是协议结果字典（result.json 的 scenario_result.result，或
    execute_gb42590_protocol 的返回值；run_power_ladder 的返回值同带两键）：
    - 带 'stopped_early' 键（R200 起的新 run）：键值须为 bool，原样返回；
    - 不带该键（R200 之前的存量 run——当时判据触发即中断阶梯）：以 'stopped_at'
      非 None 推定早停（触发过即停在触发档，未走完计划）。

    :param protocol_result: 协议结果字典
    :return: 该 run 是否早停（计划末档之前被终止）
    :raises TypeError: 入参非 dict
    :raises ValueError: 'stopped_early' 在位但不是 bool（如 1／"false"／None——
        结果被改坏或口径不符，不猜、不强制转换）
    """
    if not isinstance(protocol_result, dict):
        raise TypeError(
            f"protocol_result 必须为 dict（协议结果字典），实际: {type(protocol_result).__name__}"
        )
    if "stopped_early" in protocol_result:
        stopped_early = protocol_result["stopped_early"]
        if not isinstance(stopped_early, bool):
            raise ValueError(f"stopped_early 必须为 bool，实际: {stopped_early!r}")
        return stopped_early
    stopped_at = protocol_result.get("stopped_at")
    if stopped_at is None:
        return False
    # 存量 run 的边界（B101 批间门处置）：首个触发档恰是计划的末档——旧阶梯在这一档
    # 中断，但计划本就走到了末档，没有早停。计划取 plan.steps（档序号自 0 起）；计划
    # 缺失或形状不认识时无从判断，仍按“触发过即早停”推定。
    plan = protocol_result.get("plan")
    steps = plan.get("steps") if isinstance(plan, dict) else None
    if isinstance(steps, list) and steps:
        last_step = steps[-1].get("step") if isinstance(steps[-1], dict) else None
        if (
            isinstance(last_step, int)
            and not isinstance(last_step, bool)
            and stopped_at == last_step
        ):
            return False
    return True
