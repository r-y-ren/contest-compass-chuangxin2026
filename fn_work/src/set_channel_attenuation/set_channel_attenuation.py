"""目标衰减→粗档(30dB 两态)×软件增益细档组合下发+事件——重写规约与签名意图详见 fn_docs/responsibility.md。

编排职责（纯计算归 plan_attenuator_combo，落盘归 append_event，本函数只做编排）：
- 固定衰减基线叠加（R109）：ctx['fixed_atten_db'] 在场（run_demo._apply_fixed_
  attenuation_baseline 编排前写入；直调/测试不植键即零扰动）时，**请求值=档位值+
  基线**（显式口径）——对叠加后的请求择档/下发/记账：achieved_db/residual_db/
  tx_gain_db 全按叠加后请求如实（B210 形态 tx_gain=基准−实达(含基线) 随叠加值
  变化是正确语义非回归），事件体与返回增列 fixed_atten_db=基线值（0 也带——
  口径一致；键不在场则不增列，B52 键集钉住反断言的零扰动前提）。
- 档位标定口径：cal_table 由调用方直传（细档标称→实际衰减），缺省取 ctx['attenuator_cal']；
  本函数不读文件标定表——gain 表口径是档位→功率、link_loss 表口径是频点→dB，均不适用
  档位级衰减标定（load_calibration_table 由上游构建后经 ctx/参数注入）。
- 下发：backend 鸭子四形态互斥择一（R95/R97）——①有 set_attenuation（程控衰减器
  后端）→ set_attenuation(achieved_db) 全量实达值、applied=True、applied_via=
  'set_attenuation'（仪器形态语义不变：粗+细全量由仪器承载；applied_via 进事件体
  ——返回已有、事件补齐=如实对称，R97）；②有 set_tx_gain+get_tx_gain（B210 形态）
  → 正增益映射：粗档 30dB 两态折进增益预算（不再由操作面手调——"手调两态由操作面
  执行"旧句至此失真废除），target=resolve_base_tx_gain()−achieved_db（基准 60−粗档
  预算−细档；resolve_base_tx_gain 越界 ValueError 透传）；target≥0 → set_tx_gain(
  target)、applied=True、applied_via='tx_gain'；target<0 → 增益地板：set_tx_gain(0)、
  applied='partial'+applied_detail='gain_floor'，实际衰减=基准（achieved_db=基准、
  residual_db=target_db−基准、fine_actual_db=基准−粗档，实达组合如实改写，事件与
  返回不虚报）；形态②事件与返回增 tx_gain_db（实际下发增益=物理换算值）与
  coarse_semantics='gain_budget'（粗档=增益预算记账分量而非执行器动作——外置 30dB
  无源衰减器恒串=固定安全余量不进档位语义），applied_via='tx_gain' 进事件体
  （R95 验收②字面达成，B51 门 I1 承接）；③仅有 set_tx_gain 无 get_tx_gain
  （SimBackend 名义模型，有意保留）→ 旧相对增量路径 set_tx_gain(−fine_step_db)、
  applied='unknown_gain'（sim 零改变=演进轮⑤范围外硬约束，逐字节保留；事件体
  零变化=applied_via 仅返回携带，unknown_gain=名义模型口径非缺陷，演进轮⑤登记
  防误判；R109：sim 无物理衰减但事件如实——fixed_atten_db 列照带（键在场时），
  下发路径本身零改变）；④backend 缺或两方法皆缺→'applied': False+'reason': 'no_backend'。
  后端方法自身异常不捕获，原样透传（操作面失败由调用方处置）。
- 事件：ctx['run_dir'] 存在（非 None）时 append_event(run_dir, {'type': 'attenuation',
  'target_db', **combo, 'applied'}，形态①②附 applied_via、形态②另经实达组合摊开
  附 tx_gain_db/coarse_semantics，未下发附 reason)；run_dir 缺省 None→纯计算模式
  跳过事件。事件是测量真值：append_event 失败（EventWriteError）透传，由调用方走
  停发射路径。
- 名义/物理口径三分列（R97）：target_db=名义档位 dBm（GB 42590 口径，未标定）、
  achieved_db=名义实达衰减 dB、tx_gain_db=物理下发增益 dB——物理列=resolve_base_
  tx_gain()−实达衰减 的换算值（未标定换算，非实测功率），仅形态②事件与返回携带。
  R109 叠加口径下 target_db=叠加后请求值（档位值+基线），基线分量经 fixed_atten_db
  列可回溯（档位值=target_db−fixed_atten_db）。**返回组合同携 target_db**
  （B63/F1：此前仅事件体有该列，execute_scenario 的 _ATTENUATION_KEYS 从返回取
  target_db 恒 None——组合补列后距离档 KPI/事件 attenuation.target_db 有真值）。
  调用方如需自己的名义档位（如 run_power_ladder 的 dBm 档位），须在 `**combo`
  之后显式覆盖，勿被本列改写。
- 不可达（plan 返回 None，含 +inf target）→AttenuationError（本文件定义）附可达域
  [0, 粗档顶值+细档实际顶值]；target/domain/cal_table 形状错→ValueError 透传（plan 抛出）。
"""
from __future__ import annotations

import math

from .plan_attenuator_combo import (
    _DEFAULT_COARSE_DB,
    _DEFAULT_FINE_STEPS_DB,
    plan_attenuator_combo,
)
from src.shared.append_event import EventWriteError, append_event
from src.shared.resolve_base_tx_gain import resolve_base_tx_gain

#: EventWriteError 随错误契约一并重导出（本函数透传不捕获，调用方可就地导入）。
__all__ = ["AttenuationError", "EventWriteError", "set_channel_attenuation"]


#: 形态②粗档记账口径标注值（R97）：粗档=增益预算记账分量而非执行器动作——
#: 外置 30dB 无源衰减器恒串=固定安全余量不进档位语义。
_COARSE_SEMANTICS_GAIN_BUDGET = "gain_budget"

#: 固定衰减基线域上限（R109）：与 schema atten_db 0–50 同源（等号通过）。
_FIXED_ATTEN_MAX_DB = 50.0


def _baseline_db(ctx: dict) -> "float | None":
    """ctx['fixed_atten_db'] → 基线 dB（键不在场→None=无基线语义，零扰动）。

    R109：run_demo._apply_fixed_attenuation_baseline 在编排前写入该键（缺省
    0.0 也写——「0 也带」口径一致）；直调/测试不植键即完全旧行为（B52 键集
    钉住反断言的零扰动前提）。本函数做第二道值域防线（bool/非数值/NaN/±inf/
    越界 0–50 → ValueError）——第一道在 schema（exit 2），此处挡直调手植键。
    """
    if "fixed_atten_db" not in ctx:
        return None
    value = ctx["fixed_atten_db"]
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
    ):
        raise ValueError(
            f"ctx['fixed_atten_db'] 必须为 0–{_FIXED_ATTEN_MAX_DB} dB 的有限数值，"
            f"收到 {value!r}"
        )
    number = float(value)
    if not 0.0 <= number <= _FIXED_ATTEN_MAX_DB:
        raise ValueError(
            f"ctx['fixed_atten_db'] 超出固定衰减基线域 [0, {_FIXED_ATTEN_MAX_DB}] dB"
            f"（等号通过），实际值 {number!r}"
        )
    return number


class AttenuationError(RuntimeError):
    """目标衰减超出档位可达域（粗档顶值+细档实际顶值之外），附可达域结构化信息。"""

    def __init__(
        self,
        message: str,
        *,
        reachable_max_db: float,
        coarse_top_db: float,
        fine_top_db: float,
        reachable_min_db: float = 0.0,
    ) -> None:
        super().__init__(message)
        self.reachable_min_db = reachable_min_db
        self.reachable_max_db = reachable_max_db
        self.coarse_top_db = coarse_top_db
        self.fine_top_db = fine_top_db


def _reachable_top(domain: dict | None, cal_table: dict | None) -> tuple[float, float, float]:
    """复算 (粗档顶值, 细档实际顶值, 可达域顶值=粗+细顶)。

    仅在 plan_attenuator_combo 判不可达后调用：此时 domain/cal_table 形状已过 plan 校验，
    按 plan 同一口径合并缺省（缺键用默认、细档缺标定键按标称值）复算，不再抛出。
    """
    if domain is None:
        coarse_db = _DEFAULT_COARSE_DB
        fine_steps = list(_DEFAULT_FINE_STEPS_DB)
    else:
        coarse_db = float(domain.get("coarse_db", _DEFAULT_COARSE_DB))
        fine_steps = [float(step) for step in domain.get("fine_steps_db", _DEFAULT_FINE_STEPS_DB)]
    cal = cal_table if cal_table is not None else {}
    fine_top = max((float(cal.get(step, step)) for step in fine_steps), default=0.0)
    return coarse_db, fine_top, coarse_db + fine_top


def _dispatch_backend(
    backend: object, combo: dict, target_db: float
) -> tuple[dict, bool | str, str | None, str | None, str | None]:
    """鸭子下发四形态互斥择一：①set_attenuation 全量；②B210 正增益映射；③sim 旧路径；④no_backend。

    返回 (实达组合, applied, applied_via, applied_detail, reason)：backend 缺或两方法
    皆缺/不可调用→(combo, False, None, None, 'no_backend')。形态互斥择一
    （set_attenuation 已承载全量实达值，再调 set_tx_gain 会重复计细档）；后端方法
    自身异常不捕获原样透传，resolve_base_tx_gain 的 ValueError 同样透传。

    R109 基线并入口径（改造承载）：固定衰减基线在**调用侧上游**已并入下发请求
    （set_channel_attenuation 把 request=target_db+baseline 交 plan 择档，combo 即
    叠加后实达组合），本函数收到的 target_db/combo 已含基线——四形态语义因此
    保持不变：形态② tx_gain=基准−实达(含基线) 随叠加值变化是正确语义非回归；
    combo 携带的 fixed_atten_db 记账列经 dict(combo) 拷贝路径（形态② enriched/
    floored、其余原样透传）原样传播进事件与返回，不在此重复计算。

    形态②（set_tx_gain+get_tx_gain 双在，B210，R95）：正增益映射——粗档折进增益
    预算，target=resolve_base_tx_gain()−achieved_db（基准−粗档预算−细档）；get_tx_gain
    在场兼作形态判据（R96 鸭子特征名），绝对映射无需先读当前增益。target≥0 →
    set_tx_gain(target)、applied=True、applied_via='tx_gain'；target<0 → 增益地板：
    set_tx_gain(0)、applied='partial'+applied_detail='gain_floor'，实际衰减=基准
    （achieved_db=基准、residual_db=target_db−基准、fine_actual_db=基准−粗档，
    实达组合如实改写，事件与返回不虚报）。R97 记账如实化：形态②实达组合（进而
    事件与返回）增 tx_gain_db（实际下发增益=物理换算值，地板档=0.0）与
    coarse_semantics='gain_budget'（粗档=增益预算记账分量而非执行器动作——外置
    30dB 无源衰减器恒串=固定安全余量不进档位语义）；名义/物理三分列=target_db
    （名义档位 dBm，未标定）/achieved_db（名义实达衰减 dB）/tx_gain_db（物理下发
    增益 dB，=resolve_base_tx_gain()−实达衰减 的换算值，未标定换算非实测功率）。

    形态③（仅有 set_tx_gain 无 get_tx_gain，SimBackend）：旧相对增量路径逐字节保留
    ——set_tx_gain(−fine_step_db)、applied='unknown_gain'、applied_via='set_tx_gain'
    （有意保留=名义模型口径非缺陷，演进轮⑤登记防误判）；实达组合不增任何键，
    事件体逐字节零变化（applied_via 仅返回携带，硬约束见 set_channel_attenuation
    事件段——applied=='unknown_gain' 时不向事件体附 applied_via）。R109 唯一例外：
    combo 的 fixed_atten_db 记账列（键在场才有）随组合透传——sim 无物理衰减但
    事件如实带列，下发路径零改变。
    """
    if backend is not None:
        set_attenuation = getattr(backend, "set_attenuation", None)
        if callable(set_attenuation):
            set_attenuation(float(combo["achieved_db"]))
            return combo, True, "set_attenuation", None, None
        set_tx_gain = getattr(backend, "set_tx_gain", None)
        if callable(set_tx_gain):
            get_tx_gain = getattr(backend, "get_tx_gain", None)
            if not callable(get_tx_gain):
                # 无增益可读：地板是否夹 0 无法判定——下发照做，applied 如实标不确定。
                # 有意保留 unknown_gain=名义模型口径非缺陷（演进轮⑤登记防误判）；
                # 实达组合零增键=事件体逐字节零变化的硬约束之本。
                set_tx_gain(-float(combo["fine_step_db"]))
                return combo, "unknown_gain", "set_tx_gain", None, None
            # 形态②（B210）：正增益映射——粗档折进增益预算，下发绝对增益=基准−实达衰减
            base_db = resolve_base_tx_gain()  # 基准 60−粗档预算−细档；ValueError 透传
            target_gain_db = base_db - float(combo["achieved_db"])
            if target_gain_db < 0.0:
                # 增益地板：请求实达 > 基准 → 增益 0 封底，实际衰减=基准（组合如实改写）
                set_tx_gain(0)
                floored = dict(combo)
                floored["fine_actual_db"] = base_db - float(combo["coarse_db"])
                floored["achieved_db"] = base_db
                floored["residual_db"] = float(target_db) - base_db
                # R97 记账增列：物理换算列（地板=下发增益 0）+粗档记账口径标注
                floored["tx_gain_db"] = 0.0
                floored["coarse_semantics"] = _COARSE_SEMANTICS_GAIN_BUDGET
                return floored, "partial", "tx_gain", "gain_floor", None
            set_tx_gain(target_gain_db)
            # R97 记账增列（事件与返回同携，经实达组合摊开）：tx_gain_db=物理下发
            # 增益换算值（未标定，非实测功率）；coarse_semantics=增益预算记账分量。
            enriched = dict(combo)
            enriched["tx_gain_db"] = target_gain_db
            enriched["coarse_semantics"] = _COARSE_SEMANTICS_GAIN_BUDGET
            return enriched, True, "tx_gain", None, None
    return combo, False, None, None, "no_backend"


def set_channel_attenuation(
    ctx: dict,
    target_db: float,
    domain: dict | None = None,
    cal_table: dict | None = None,
) -> dict:
    """目标衰减→（粗档二态×软件增益细档）组合下发+事件；超可达域→AttenuationError。

    ctx 可含 backend/run_dir/attenuator_cal；domain/cal_table 直传（优先于 ctx）。
    R109 基线叠加：ctx['fixed_atten_db'] 在场时请求值=target_db+基线（显式口径
    ——叠加后的请求择档/下发/记账，achieved/residual/tx_gain 随叠加值变化是正确
    语义；事件与返回增列 fixed_atten_db=基线值，0 也带；键不在场零扰动）。
    返回 combo（coarse/coarse_db/fine_step_db/fine_actual_db/achieved_db/residual_db/
    fine_from/target_db；形态②另增 tx_gain_db+coarse_semantics——R97 名义/物理双列；
    基线键在场另增 fixed_atten_db）+ applied（+applied_via 或 reason）；tx_gain 下发路径
    applied 另有 'partial'（附 applied_detail='gain_floor'——B210 形态请求实达超
    基准，实际衰减=基准，实达组合如实改写）与 'unknown_gain'（sim 形态无
    get_tx_gain 无法判定地板，旧路径有意保留）两态。
    """
    if not isinstance(ctx, dict):
        raise ValueError(f"ctx 必须为 dict，实际: {type(ctx).__name__}")

    # ⓪ R109 固定衰减基线：键在场→请求值=档位值+基线（值域二道防线见 _baseline_db）。
    #    档位值形状域（bool/str/NaN/负值拒绝）先于叠加显式校验——防 float() 预转换
    #    把 '35'/True/负值洗白进叠加请求（无基线路径不预转换，plan 域拒绝原样承载）。
    baseline = _baseline_db(ctx)
    if baseline is None:
        request_db = target_db
    else:
        if (
            isinstance(target_db, bool)
            or not isinstance(target_db, (int, float))
            or not math.isfinite(float(target_db))
        ):
            raise ValueError(
                f"target_db 必须为有限数值（bool/str/NaN/±inf 拒绝），收到 {target_db!r}"
            )
        if float(target_db) < 0.0:
            raise ValueError(
                f"target_db 不能为负（衰减请求 dB，叠加基线前先拒绝），实际: {target_db!r}"
            )
        request_db = float(target_db) + baseline

    # ① 档位计算：cal_table 直传优先，缺省取 ctx['attenuator_cal']（不读文件标定表）；
    #    R109：对叠加后的请求择档（combo 即含基线的实达组合）
    effective_cal = cal_table if cal_table is not None else ctx.get("attenuator_cal")
    combo = plan_attenuator_combo(request_db, domain=domain, cal_table=effective_cal)
    if combo is None:  # ④ 不可达（含 +inf target）：拒绝并附可达域
        coarse_top, fine_top, reachable_max = _reachable_top(domain, effective_cal)
        baseline_note = (
            f"（含固定衰减基线 {baseline} dB，档位值 {float(target_db)} dB）"
            if baseline is not None
            else ""
        )
        raise AttenuationError(
            f"目标衰减 {request_db} dB{baseline_note}超出可达域 [0, {reachable_max}] dB"
            f"（粗档顶值 {coarse_top} dB + 细档顶值 {fine_top} dB）",
            reachable_max_db=reachable_max,
            coarse_top_db=coarse_top,
            fine_top_db=fine_top,
        )
    if baseline is not None:
        # R109 记账列：随组合透传（四形态 dict(combo) 拷贝路径原样传播进事件与返回；
        # sim 形态无物理衰减但事件如实带列——下发路径零改变）
        combo = dict(combo)
        combo["fixed_atten_db"] = baseline

    # ② 下发：鸭子四形态互斥择一，缺则 applied=False/reason='no_backend'（方法异常与
    #    resolve_base_tx_gain 的 ValueError 透传）；B210 正增益映射/增益地板、sim 旧
    #    路径增益不可读如实标注（R95/B9中#3）；基线已并入 request_db/combo（R109）
    dispatched, applied, applied_via, applied_detail, reason = _dispatch_backend(
        ctx.get("backend"), combo, float(request_db)
    )

    # ③ 事件：run_dir 缺省 None→纯计算模式跳过；写失败 EventWriteError 透传（测量真值）。
    #    applied_via 进事件体（R97 如实对称——返回已有、事件补齐）：形态①②携带；
    #    形态③（applied=='unknown_gain'）事件体逐字节零变化=applied_via 仅返回携带
    #    （sim 零改变硬约束）；形态④ applied_via 本就 None 不附。fixed_atten_db 经
    #    **dispatched 摊开（键在场才有——R109）。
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

    # ⑤ 返回 实达组合+applied（成功附 applied_via、地板附 applied_detail、未下发附 reason）
    result = dict(dispatched)
    # B63/F1：组合同携请求值（事件体本就有 target_db；返回补列供 KPI/事件
    # attenuation 子对象消费——此前从返回取 target_db 恒 None）。
    result["target_db"] = float(request_db)
    result["applied"] = applied
    if applied_via is not None:
        result["applied_via"] = applied_via
    if applied_detail is not None:
        result["applied_detail"] = applied_detail
    if reason is not None:
        result["reason"] = reason
    return result
