"""把一个判据窗的样本汇总为 judge_window 事件体（帧数、可判帧、发包与丢包、均值、暴露帧、区间、可比性、发射起止；纯函数，R176）——重写规约与签名意图详见 fn_docs/responsibility.md。

R176 ②、R174（演进轮⑭ 2026-11-25，B99）：判据回调窗与基线窗共用的汇总主体。入参是
归一后的 KPI 行（normalize_kpi 的产出），本函数不再归一、不落盘、不读时钟。
- 键集恰 14 个、顺序钉死（R176 ② 的 13 键＋exposed_frames）；
- 包级求和只对比值有效帧（可判且窗注记为空）：blocked／no_delta／counter_reset／
  counter_reset_err／delta_overflow 帧不计入 n_sent／n_lost，其中 blocked 可判、计入
  n_judged；丢包增量 lost_delta 缺时取 err_delta（ESP32 链路只有 err_delta）；
- wilson95 优先取包级区间（Σ发包 > 0），否则帧级区间（等效命中数 per_mean×n_judged），
  都没有则 [None, None]；
- exposed_frames＝exposed 为 True 的行数；exposed 为 None 的行（无帧到达时刻，如 sim
  行）按模式兜底（window→计入、burst→不计入），兜底只在窗内有发射（span 不为 None）
  时生效——无发射的基线窗没有可重叠的发射区间，恒为 0（B99 批间门处置）；
- 可比性按序判定：调用方给的强制原因 > 帧数口径（可判帧数 ≥ max(min_judged, 1)）>
  样本数口径。
帧数口径＝窗非空且所有行都来自真串口链路源（esp32／nrf24）；min_judged 只对它生效。
per_mean 是既有判据口径的均值，由调用方给（本函数只透出、不自己算）。
限界：流首样本的三格增量是计数器绝对读数，样本上无从辨识，数值上合格就会进包级求和
——属已知限界，须由上游在开窗前先消费到帧来规避，本函数不辨。
"""
from __future__ import annotations

import math

from src.shared.frame_exposed import frame_exposed
from src.shared.wilson_interval import wilson_interval

#: 帧数口径的来源——带帧到达时刻的真串口链路源；其余（sim 等、或缺 source）走样本数口径。
_FRAME_SOURCES = frozenset({"esp32", "nrf24"})


def _is_finite_real(value: object) -> bool:
    """有限实数：int 或 float（bool 拒）且有限；超出 float 范围的超大 int 同样不合格。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        # 超大 int 转 float 溢出：归入 ValueError（由调用方按参数名拒收），不裸抛 OverflowError。
        return False


def summarize_judge_window(
    samples: list[dict],
    level: dict,
    span: dict | None,
    min_judged: int,
    mode: str = "burst",
    *,
    per_mean: float | None = None,
    incomparable_reason: str | None = None,
) -> dict:
    """把一个判据窗的样本汇总为 judge_window 事件体（帧数、可判帧、发包与丢包、均值、暴露帧、区间、可比性、发射起止；纯函数，R176）（详见 fn_docs/responsibility.md）。

    输入: samples（归一后的 KPI 行 list——用到 judge_per、meta.per_note、sent_delta／
        lost_delta／err_delta、exposed、source，后几者可缺）、level（档信息
        {"level_index": 非负 int 或 None, "level_db": 有限实数或 None}——基线窗两者皆
        None）、span（发射区间 {"tx_start_ts", "tx_stop_ts"}，tx_stop_ts 为 None＝发射中；
        None＝无发射，即基线窗——此时 exposed 为 None 的行不按模式兜底、暴露帧恒不
        计入）、min_judged（可判帧门槛，非负 int，只对帧数口径生效——可比另须至少一帧可判）、
        mode（"burst" 或 "window"，合法值与归一方式同 frame_exposed）、per_mean（仅关键
        字：既有判据口径的均值，None＝没有可用均值；只透出、不自己算）、
        incomparable_reason（仅关键字：强制不可比原因，None 或非空 str——纯空白拒；不写死枚举） /
    输出: dict，键恰 14 个、顺序为 level_index、level_db、n_frames、n_judged、n_sent、
        n_lost、per_mean、wilson95、ci_basis、comparable、incomparable_reason、
        tx_start_ts、tx_stop_ts、exposed_frames /
    错误: 入参不合格→ValueError，消息点名参数；mode 经 frame_exposed 校验，非法模式由它
        抛出、原样上抛。合法入参下不抛（空窗照常返回 comparable=False、
        incomparable_reason="insufficient_samples"）。
    """
    # ---- 域校验（口径同 frame_exposed：bool 拒、须 int/float 且有限）----
    if not isinstance(samples, list):
        raise ValueError(f"samples 须为 list，收到 {type(samples).__name__}: {samples!r}")
    for index, row in enumerate(samples):
        if not isinstance(row, dict):
            raise ValueError(
                f"samples 的第 {index} 行须为 dict，收到 {type(row).__name__}: {row!r}"
            )

    if not isinstance(level, dict):
        raise ValueError(f"level 须为 dict，收到 {type(level).__name__}: {level!r}")
    for key in ("level_index", "level_db"):
        if key not in level:
            raise ValueError(f"level 须含 {key} 键，收到键集 {sorted(level, key=repr)}")
    level_index = level["level_index"]
    if level_index is not None and (
        isinstance(level_index, bool) or not isinstance(level_index, int) or level_index < 0
    ):
        raise ValueError(
            f"level_index 须为非负 int 或 None，收到 {type(level_index).__name__}: {level_index!r}"
        )
    level_db = level["level_db"]
    if level_db is not None and not _is_finite_real(level_db):
        raise ValueError(f"level_db 须为有限实数或 None，收到 {level_db!r}")

    tx_start_ts = None
    tx_stop_ts = None
    if span is not None:
        if not isinstance(span, dict) or "tx_start_ts" not in span:
            raise ValueError(f"span 须为含 tx_start_ts 的 dict 或 None，收到 {span!r}")
        tx_start_ts = span["tx_start_ts"]
        if not _is_finite_real(tx_start_ts):
            raise ValueError(f"tx_start_ts 须为有限实数（主机单调毫秒），收到 {tx_start_ts!r}")
        tx_stop_ts = span.get("tx_stop_ts")
        if tx_stop_ts is not None and not _is_finite_real(tx_stop_ts):
            raise ValueError(
                f"tx_stop_ts 须为有限实数（主机单调毫秒）或 None，收到 {tx_stop_ts!r}"
            )

    if isinstance(min_judged, bool) or not isinstance(min_judged, int) or min_judged < 0:
        raise ValueError(
            f"min_judged 须为非负 int，收到 {type(min_judged).__name__}: {min_judged!r}"
        )
    if per_mean is not None and not _is_finite_real(per_mean):
        raise ValueError(
            f"per_mean 须为 [0, 1] 内的有限实数或 None，收到 {type(per_mean).__name__}: {per_mean!r}"
        )
    if per_mean is not None and not (0 <= per_mean <= 1):
        raise ValueError(f"per_mean 须在 [0, 1] 内，收到 {per_mean!r}")
    if incomparable_reason is not None and (
        not isinstance(incomparable_reason, str) or not incomparable_reason.strip()
    ):
        raise ValueError(
            f"incomparable_reason 须为非空 str 或 None，收到 "
            f"{type(incomparable_reason).__name__}: {incomparable_reason!r}"
        )

    # 模式经 frame_exposed 校验（非法模式由它抛 ValueError，原样上抛）。样本无帧到达时刻
    # 的行（exposed 为 None）按这次调用的返回值兜底：window→计入、burst→不计入——
    # frame_ts 为 None 时它不读时钟、不看发射区间，调一次与逐行调结论相同。兜底只在
    # 窗内有发射（span 不为 None）时生效：frame_exposed 在 frame_ts 为 None 时先按模式
    # 返回、轮不到看 span，无发射的窗（基线窗）须在这里自己把住——否则 window 模式下
    # 基线事件会把暴露帧数报成全部帧数（B99 批间门处置·对抗 I-1）。
    mode_fallback = frame_exposed(None, None, span, mode)
    none_exposed = mode_fallback if span is not None else False

    n_frames = len(samples)
    n_judged = 0
    n_summable = 0
    sent_sum = 0
    lost_sum = 0
    exposed_frames = 0
    # 帧数口径：窗非空且所有行都来自真串口链路源；混入 sim 行（或缺 source）即改走样本数口径。
    frame_basis = n_frames > 0
    for row in samples:
        source = row.get("source")
        if not (isinstance(source, str) and source in _FRAME_SOURCES):
            frame_basis = False

        # 暴露帧：True 计入、False 不计入、None（样本无帧到达时刻）按模式兜底（仅窗内有
        # 发射时，见上方 none_exposed）；键缺同 None。
        exposed = row.get("exposed")
        if exposed is True:
            exposed_frames += 1
        elif exposed is None:
            exposed_frames += none_exposed

        # 可判行：judge_per 不为 None（no_delta／counter_reset 等不可比窗的行 judge_per 为 None）。
        if row.get("judge_per") is None:
            continue
        n_judged += 1

        # 比值有效行：窗注记为空（缺、None 或空串）。带注记的行（blocked／counter_reset／
        # counter_reset_err／delta_overflow……）可判，但不参与包级求和。
        meta = row.get("meta")
        if isinstance(meta, dict) and meta.get("per_note"):
            continue

        # 丢包增量：lost_delta 在位则用之，否则取 err_delta（ESP32 链路只有 err_delta）。
        sent = row.get("sent_delta")
        lost = row.get("lost_delta")
        if lost is None:
            lost = row.get("err_delta")
        # 可求和：两个增量都是 int（bool 不算）、sent ≥ 0、0 ≤ lost ≤ sent；否则该行跳过。
        if (
            isinstance(sent, bool)
            or not isinstance(sent, int)
            or sent < 0
            or isinstance(lost, bool)
            or not isinstance(lost, int)
            or not (0 <= lost <= sent)
        ):
            continue
        n_summable += 1
        sent_sum += sent
        lost_sum += lost

    # 一行可求和的都没有 → n_sent 与 n_lost 都是 None。
    n_sent = sent_sum if n_summable > 0 else None
    n_lost = lost_sum if n_summable > 0 else None

    if n_sent is not None and n_sent > 0:
        # 包级口径：合并比（k＝Σ丢包、n＝Σ发包）。
        wilson95 = wilson_interval(n_lost, n_sent)
        ci_basis = "packets"
    elif n_judged > 0 and per_mean is not None:
        # 帧级口径：等效命中数 k＝per_mean×n_judged、n＝n_judged。
        wilson95 = wilson_interval(per_mean * n_judged, n_judged)
        ci_basis = "frames"
    else:
        wilson95 = [None, None]
        ci_basis = None

    # 可比性按序判定：① 调用方给的强制原因最高；② 帧数口径看可判帧门槛；③ 样本数口径。
    if incomparable_reason is not None:
        comparable = False
    elif frame_basis:
        # 门槛至少按 1 计：可判帧为 0 的窗不可比（min_judged=0 也不放行——否则会出现
        # comparable=True 而 wilson95=[None, None] 的自相矛盾事件；主会话 B99 处置）。
        comparable = n_judged >= max(min_judged, 1)
        incomparable_reason = None if comparable else "insufficient_judged_frames"
    else:
        comparable = n_judged > 0 and per_mean is not None
        incomparable_reason = None if comparable else "insufficient_samples"

    return {
        "level_index": level_index,
        "level_db": level_db,
        "n_frames": n_frames,
        "n_judged": n_judged,
        "n_sent": n_sent,
        "n_lost": n_lost,
        "per_mean": per_mean,
        "wilson95": wilson95,
        "ci_basis": ci_basis,
        "comparable": comparable,
        "incomparable_reason": incomparable_reason,
        "tx_start_ts": tx_start_ts,
        "tx_stop_ts": tx_stop_ts,
        "exposed_frames": exposed_frames,
    }
