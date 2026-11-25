"""帧是否暴露：帧时间区间与发射区间有重叠即 True（纯函数，R176）——重写规约与签名意图详见 fn_docs/responsibility.md。

R176（演进轮⑭ 2026-11-25）：kpi 行 exposed 列与 judge_window 事件 exposed_frames 的判定
主体。帧的时间区间＝上一帧到达时刻到本帧到达时刻，缺上一帧则从本帧到达时刻按标称帧
周期回推（_KPI_FRAME_PERIOD_S——与装载校验同源常量，不另写 500 这个数）；发射区间
[tx_start_ts, tx_stop_ts 或此刻] 由调用方从 current_emission_span 取得后传入，本函数
不读区间状态（读写归 record_emission_span 与 current_emission_span）。时间戳一律是主机
单调毫秒。两个闭区间有重叠即暴露，等号通过（帧恰在发射终点到达算暴露）。
「此刻」只在终点暂空（发射中）时取，故发射未闭合时同一帧的判定随时钟走，闭合后完全
确定。样本无帧到达时刻（sim）无从判重叠，按模式兜底：window 档发射贯穿判据窗，视为
暴露；burst 档只在档首发一次，视为未暴露。
"""
from __future__ import annotations

import math
import time

from src.load_scenario.validate_scenario_schema import (
    _KPI_FRAME_PERIOD_S,
    EMISSION_SPAN_WHITELIST,
)


def _finite_real(value: object, name: str) -> float:
    """域校验：有限实数（bool 拒、须 int/float 且有限），合格则归一成 float。"""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f"{name} 须为有限实数（主机单调毫秒），收到 {value!r}")
    return float(value)


def frame_exposed(frame_ts: float | None, prev_frame_ts: float | None, span: dict | None, mode: str = "burst") -> bool:
    """帧是否暴露：帧时间区间与发射区间有重叠即 True（纯函数，R176）（详见 fn_docs/responsibility.md）。

    输入: frame_ts（本帧到达时刻，主机单调毫秒；None＝样本无帧到达时刻）、
        prev_frame_ts（上一帧到达时刻，可空——给了就用，缺则按标称帧周期回推）、
        span（发射区间 {tx_start_ts, tx_stop_ts}，即 current_emission_span 的返回值；
        None＝无发射区间；tx_stop_ts 为 None＝发射中，终点取此刻）、mode（"burst"
        或 "window"——strip().lower() 后比对 EMISSION_SPAN_WHITELIST） /
    输出: bool——帧时间区间 [prev_frame_ts 或 frame_ts − 标称帧周期, frame_ts] 与发射
        区间 [tx_start_ts, tx_stop_ts 或此刻] 两个闭区间有重叠→True；无发射区间→False；
        样本无帧到达时刻→window 为 True、burst 为 False /
    错误: mode 归一后不在白名单→ValueError；frame_ts 非有限实数（bool、NaN、inf、str
        等）→ValueError；prev_frame_ts 非有限实数或大于 frame_ts→ValueError；span 非
        dict、缺 tx_start_ts、tx_start_ts／tx_stop_ts 非有限实数→ValueError——均不读时钟。
    """
    # 模式归一归本层（口径同 start_level_emission）：大小写与空白变体（" Window "）
    # 归一后比对白名单；非 str 入参经 str() 同样落到 ValueError，不抛 TypeError。
    emission_mode = str(mode).strip().lower()
    if emission_mode not in EMISSION_SPAN_WHITELIST:
        raise ValueError(
            f"mode 须为 {sorted(EMISSION_SPAN_WHITELIST)} 之一，收到 {mode!r}"
        )

    # 样本无帧到达时刻：无从判重叠，按模式兜底。
    if frame_ts is None:
        return emission_mode == "window"

    # 域校验先于判定（口径同 record_emission_span 的 ts：bool 拒、须 int/float 且有限）；
    # 判定用归一后的 float——比较结果恒为 bool（int 入参、float 子类入参同理）。
    frame_arrival = _finite_real(frame_ts, "frame_ts")
    prev_arrival = (
        None if prev_frame_ts is None else _finite_real(prev_frame_ts, "prev_frame_ts")
    )
    if prev_arrival is not None and prev_arrival > frame_arrival:
        raise ValueError(
            f"prev_frame_ts 不得大于 frame_ts，收到 {prev_arrival!r} > {frame_arrival!r}"
        )

    # 无发射区间：不暴露（与模式无关——模式的兜底只在样本无帧到达时刻时生效）。
    if span is None:
        return False
    if not isinstance(span, dict) or "tx_start_ts" not in span:
        raise ValueError(f"span 须为含 tx_start_ts 的 dict，收到 {span!r}")
    tx_start_ts = _finite_real(span["tx_start_ts"], "tx_start_ts")
    if span.get("tx_stop_ts") is None:
        # 终点暂空＝发射中：终点取此刻（主机单调毫秒）。
        tx_stop_ts = time.monotonic() * 1000.0
    else:
        tx_stop_ts = _finite_real(span["tx_stop_ts"], "tx_stop_ts")

    # 帧时间区间：给了上一帧到达时刻就用它，否则按标称帧周期回推。
    frame_start = (
        frame_arrival - _KPI_FRAME_PERIOD_S * 1000.0 if prev_arrival is None else prev_arrival
    )
    # 两个闭区间有重叠：帧区间起点 ≤ 发射终点 且 帧到达时刻 ≥ 发射起点（等号通过）。
    return frame_start <= tx_stop_ts and frame_arrival >= tx_start_ts
