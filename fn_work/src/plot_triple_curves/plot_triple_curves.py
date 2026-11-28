"""三元曲线三图绘制（中文字体零缺字，缺数据降级出图）——B13 顶层，R25；调用方 build_report。

职责口径（重写规约）：
- 输入 ``data``（build_curve_frames 的三路入参形状 ``{'kpi','events',
  'failure_levels'}``）、``out_dir``（plots/ 落盘目录，不存在自动建）、
  ``run_label``（图标题后缀，拼入三图标题形如「（RUN-xx）」）。
- 链路：build_curve_frames 出帧 → matplotlib（延迟 import，Agg 后端）绘三图：
  图A PER–干扰电平（折线+失效档红点，y 轴限 0–1；失效窗无判据样本时红点按
  PER=1 失效上界口径落点）；图B 相对吞吐–PER（y 轴标「相对吞吐（1−PER 等效）」
  代理口径注记）；图C 事件时间线（事件/KPI/失效三类散点+中文图例）。
- 中文字体：候选 ``['Noto Sans CJK SC','WenQuanYi Zen Hei','SimHei']`` 按
  font_manager 注册表精确探测；命中→rcParams 指定（保留 DejaVu 兜底字形）+
  unicode_minus 关闭→``font='cjk'``；全缺→rcParams 不设，各图右下角 fallback
  标注（中文渲染缺字警告不炸）→``font='fallback'``。
- 落盘：三 PNG（150 dpi：curve_a_per_vs_level.png / curve_b_throughput_vs_per.png
  / curve_c_event_timeline.png）+ ``curves_data.json``（三帧+绘制参数，报告溯源）。
- 降级：部分缺数据→已得图照出（空帧出标题+「partial：无数据」轴注；图A 有窗
  （x 非空）但判据样本全缺（y 全 None）→空轴+「partial：无判据数据」轴注，
  B13 复审低#4），``partial=True`` 且 ``missing`` 列缺项帧名、``partial_reason``
  注明成因（'no_judged_windows'=有窗无判据样本 | 'insufficient_frames'=帧数据
  不足（缺帧/可绘点<2）| None=非 partial）；三路全空→:class:`CurvesError`。
- 返回：``{'png_paths': [三路径], 'data_path': str, 'partial': bool,
  'partial_reason': 'no_judged_windows'|'insufficient_frames'|None,
  'font': 'cjk'|'fallback', 'missing': [帧名]}``。
- 错误：matplotlib 缺（消息含 ``pip install matplotlib`` 提示）/三路全空/
  ``out_dir`` 不可写→:class:`CurvesError`；``data`` 形状错→
  :class:`ValueError` 透传 build_curve_frames（本函数不拦截）。
"""
from __future__ import annotations

import json
import math
import os

from .build_curve_frames import build_curve_frames


class CurvesError(RuntimeError):
    """三元曲线绘制不可恢复错误（matplotlib 缺/三路数据全空/落盘目录不可写）。"""


#: 中文字体候选（按优先序；font_manager 注册表精确名匹配）。
_CJK_FONT_CANDIDATES = ("Noto Sans CJK SC", "WenQuanYi Zen Hei", "SimHei")

#: 三图文件名（png_paths 顺序：A/B/C）。
_PNG_NAMES = (
    "curve_a_per_vs_level.png",
    "curve_b_throughput_vs_per.png",
    "curve_c_event_timeline.png",
)

#: 落盘分辨率（dpi）。
_DPI = 150

#: 统一视觉配色（主蓝/健康绿/失效红/警示橙/中性灰）。
_COLOR_PRIMARY = "#2563EB"
_COLOR_HEALTH = "#059669"
_COLOR_FAIL = "#DC2626"
_COLOR_BLOCKED = "#991B1B"
_COLOR_WARN = "#D97706"
_COLOR_EVENT = "#0284C7"
_COLOR_MUTED = "#64748B"

#: 帧C三类散点样式：类别码→（中文图例名, 颜色）。
_KIND_STYLES = {
    0: ("事件", _COLOR_EVENT),
    1: ("KPI", _COLOR_HEALTH),
    2: ("失效", _COLOR_FAIL),
}


def _finite_real(value) -> float | None:
    """有限实数转 float（bool/非数/NaN/inf → None）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    return val if math.isfinite(val) else None


def _ev_ts(item: dict) -> float | None:
    """与 build_curve_frames 同源的事件时间读取：ts_ms 优先，ts 兜底。"""
    for key in ("ts_ms", "ts"):
        val = _finite_real(item.get(key))
        if val is not None:
            return val
    return None


def _extract_plot_context(data: dict, frames: dict) -> dict:
    """从三路原始数据提取绘图增强上下文（不改变 build_curve_frames/curves_data 契约）。"""
    events = data.get("events") if isinstance(data.get("events"), list) else []
    failure_levels = data.get("failure_levels") if isinstance(data.get("failure_levels"), list) else []
    kpi_rows = data.get("kpi") if isinstance(data.get("kpi"), list) else []

    steps = sorted(
        (ev for ev in events if isinstance(ev, dict) and ev.get("type") == "power_step" and _ev_ts(ev) is not None),
        key=lambda ev: _ev_ts(ev),  # type: ignore[arg-type,return-value]
    )
    step_times = [_ev_ts(ev) for ev in steps]
    step_targets = [_finite_real(ev.get("target_db")) for ev in steps]
    step_by_idx: dict[int, tuple[int, float | None, float | None]] = {}
    for pos, ev in enumerate(steps):
        s_idx = ev.get("step")
        if isinstance(s_idx, int) and not isinstance(s_idx, bool):
            step_by_idx.setdefault(s_idx, (pos, _ev_ts(ev), _finite_real(ev.get("target_db"))))

    stop_ts: float | None = None
    for ev in events:
        if isinstance(ev, dict) and ev.get("type") in ("ladder_stop", "protocol_stop"):
            ts = _ev_ts(ev)
            if ts is not None and (stop_ts is None or ts < stop_ts):
                stop_ts = ts

    blocked_indices: set[int] = set()
    low_conf_indices: set[int] = set()
    window_summaries: list[dict] = []
    window_end_by_step: dict[int, float] = {}
    jw_packets_by_step: dict[int, tuple[float | None, float | None, str | None]] = {}
    for ev in events:
        if not isinstance(ev, dict) or ev.get("type") != "judge_window":
            continue
        idx = ev.get("level_index")
        ev_t = _ev_ts(ev)
        if not (isinstance(idx, int) and not isinstance(idx, bool)):
            continue
        incomp = ev.get("incomparable_reason")
        incomp_str = str(incomp) if isinstance(incomp, str) and incomp.strip() else None
        n_sent_ev = _finite_real(ev.get("n_sent"))
        n_lost_ev = _finite_real(ev.get("n_lost"))
        n_judged_ev = _finite_real(ev.get("n_judged"))
        per_mean = _finite_real(ev.get("per_mean"))
        jw_packets_by_step[idx] = (n_sent_ev, n_lost_ev, incomp_str)

        pos_info = step_by_idx.get(idx)
        pos = pos_info[0] if pos_info is not None else (idx if 0 <= idx < len(steps) else None)

        # link_blocked 恒按阻断；insufficient_judged_frames 若无包计数且判据 ≤1 帧全失（如 9 帧 overflow + 1 帧 blocked=1.0）
        # 亦属实质阻断/无有效收包，避免图表在阻断区画成虚假“100%正常判据点”或“0 吞吐”柱。
        effectively_blocked = incomp_str == "link_blocked" or (
            incomp_str in ("insufficient_judged_frames", "partial_link_blocked")
            and n_sent_ev is None
            and (
                per_mean is None
                or (per_mean >= 1.0 - 1e-9 and n_judged_ev is not None and n_judged_ev <= 1.0)
            )
        )
        if pos is not None:
            if effectively_blocked:
                blocked_indices.add(pos)
            elif incomp_str in ("insufficient_judged_frames", "partial_link_blocked"):
                low_conf_indices.add(pos)

        start_ts = _finite_real(ev.get("tx_start_ts"))
        if start_ts is None and pos is not None:
            start_ts = step_times[pos]
        end_ts = _finite_real(ev.get("tx_stop_ts")) or ev_t
        if end_ts is not None:
            window_end_by_step[idx] = end_ts
        lvl_db = _finite_real(ev.get("level_db"))
        if lvl_db is None and pos is not None and pos < len(step_targets):
            lvl_db = step_targets[pos]
        if start_ts is not None and end_ts is not None and end_ts > start_ts:
            window_summaries.append(
                {
                    "step": idx,
                    "pos": pos,
                    "level_db": lvl_db,
                    "start_ts": start_ts,
                    "end_ts": end_ts,
                    "per": per_mean,
                    "blocked": effectively_blocked,
                    "low_conf": (not effectively_blocked and incomp_str is not None),
                }
            )

    failure_details: list[dict] = []
    for entry in failure_levels:
        if not isinstance(entry, dict):
            continue
        snap = entry.get("kpi_snapshot")
        step = entry.get("step")
        if isinstance(snap, dict) and snap.get("failure_basis") == "link_blocked":
            if isinstance(step, int) and not isinstance(step, bool):
                pos_info = step_by_idx.get(step)
                pos = pos_info[0] if pos_info is not None else (step if 0 <= step < len(steps) else None)
                if pos is not None:
                    blocked_indices.add(pos)
        f_ts = _ev_ts(entry)
        if f_ts is not None:
            failure_details.append(
                {
                    "ts": f_ts,
                    "step": step if isinstance(step, int) and not isinstance(step, bool) else None,
                    "db": _finite_real(entry.get("failure_level_db")),
                    "per": _finite_real(entry.get("per_at_failure")),
                    "judge_ts": window_end_by_step.get(step) if isinstance(step, int) else None,
                }
            )

    # 关键阶段事件标签（避免同刻多类事件标签互相覆盖）
    _milestone_names = {
        "protocol_start": "开测",
        "link_ready": "就绪",
        "baseline": "基线",
        "ladder_stop": "停测",
        "protocol_stop": "收尾",
    }
    milestones: list[tuple[float, str]] = []
    seen_milestone_kinds: set[str] = set()
    for ev in events:
        if not isinstance(ev, dict):
            continue
        etype = ev.get("type")
        if etype not in _milestone_names:
            continue
        ts = _ev_ts(ev)
        if ts is None or etype in seen_milestone_kinds:
            continue
        seen_milestone_kinds.add(etype)
        milestones.append((ts, _milestone_names[etype]))

    # 提取并按时间戳聚合统计 KPI 行三态（防止同刻 9 条 overflow + 1 条 1.0 掩盖阻断事实）。
    kpi_points: list[tuple[float, float]] = []
    ts_counts: dict[float, list[int]] = {}  # [ok_cnt, hi_cnt, bad_cnt]
    for row in kpi_rows:
        if not isinstance(row, dict):
            continue
        ts = None
        for key in ("ts_ms", "timestamp_ms", "ts"):
            ts = _finite_real(row.get(key))
            if ts is not None:
                break
        if ts is None:
            continue
        cnt = ts_counts.setdefault(ts, [0, 0, 0])
        per = _finite_real(row.get("judge_per"))
        per_note = str(row.get("per_note") or "").strip().lower()
        if per is not None and per_note not in ("blocked", "delta_overflow", "no_delta"):
            kpi_points.append((ts, per))
            if per >= 0.10:
                cnt[1] += 1
            else:
                cnt[0] += 1
        else:
            cnt[2] += 1

    ok_kpi_ts: set[float] = set()
    high_per_ts: set[float] = set()
    bad_kpi_ts: set[float] = set()
    for ts_val, (c_ok, c_hi, c_bad) in ts_counts.items():
        if c_bad > (c_ok + c_hi):
            bad_kpi_ts.add(ts_val)
        elif c_hi > 0:
            high_per_ts.add(ts_val)
        elif c_ok > 0:
            ok_kpi_ts.add(ts_val)
        elif c_bad > 0:
            bad_kpi_ts.add(ts_val)

    # 若原始 judge_window 明确记为 link_blocked，且某档只因混入 ladder_stop 之后
    # 停发射恢复帧才出现 y!=None，绘图层优先按阻断口径呈现（避免 0 dBm 倒挂假象）。
    raw_y = list(frames["frame_a"]["y"])
    display_y: list[float | None] = []
    for idx, val in enumerate(raw_y):
        if idx in blocked_indices:
            display_y.append(None)
        else:
            display_y.append(val)

    last_idx = len(display_y) - 1
    if (
        last_idx >= 0
        and last_idx not in blocked_indices
        and stop_ts is not None
        and len(step_times) == len(display_y)
        and step_times[last_idx] is not None
        and kpi_points
    ):
        has_post_stop = any(ts >= stop_ts for ts, _ in kpi_points)
        if has_post_stop:
            bounded = [
                per
                for ts, per in kpi_points
                if step_times[last_idx] <= ts < stop_ts  # type: ignore[operator]
            ]
            display_y[last_idx] = (sum(bounded) / len(bounded)) if bounded else None

    # 按档统计实测包吞吐（成功收包/丢包或错包）与硬件重传代价 retries，供图B 双轴可视化
    step_telemetry: list[dict] = []
    if step_times:
        step_idx_by_pos: dict[int, int] = {}
        for s_idx, (pos_val, _, _) in step_by_idx.items():
            step_idx_by_pos[pos_val] = s_idx
        for pos, st in enumerate(step_times):
            if st is None:
                step_telemetry.append({"pos": pos, "has_packets": False, "mean_retries": None})
                continue
            hi = (
                step_times[pos + 1]
                if pos + 1 < len(step_times) and step_times[pos + 1] is not None
                else (stop_ts if stop_ts is not None and stop_ts > st else float("inf"))
            )
            sub_rows: list[dict] = []
            for row in kpi_rows:
                if not isinstance(row, dict):
                    continue
                rts = None
                for key in ("ts_ms", "timestamp_ms", "ts"):
                    rts = _finite_real(row.get(key))
                    if rts is not None:
                        break
                if rts is not None and st <= rts < hi:  # type: ignore[operator]
                    sub_rows.append(row)

            retries_vals = [
                v for r in sub_rows if (v := _finite_real(r.get("retries"))) is not None
            ]
            sent_vals = [
                v for r in sub_rows if (v := _finite_real(r.get("sent_delta"))) is not None
            ]
            lost_vals = [
                v for r in sub_rows if (v := _finite_real(r.get("lost_delta"))) is not None
            ]
            err_vals = [
                v for r in sub_rows if (v := _finite_real(r.get("err_delta"))) is not None
            ]

            s_idx = step_idx_by_pos.get(pos, pos)
            jw_sent, jw_lost, incomp_str = jw_packets_by_step.get(s_idx, (None, None, None))
            is_blk = pos in blocked_indices
            has_overflow_note = any(
                str(r.get("per_note") or "") in ("delta_overflow", "blocked") for r in sub_rows
            )
            all_overflow = has_overflow_note and all(
                r.get("judge_per") is None
                or str(r.get("per_note") or "") in ("delta_overflow", "blocked")
                for r in sub_rows
            )
            n_sent: float | None = None
            n_lost: float | None = None
            if is_blk or all_overflow:
                is_blk = True
                blocked_indices.add(pos)
                display_y_blk = True
                n_sent, n_lost = 0.0, 0.0
            else:
                display_y_blk = False
                if jw_sent is not None:
                    n_sent = jw_sent
                    n_lost = jw_lost if jw_lost is not None else 0.0
                elif sent_vals and incomp_str != "insufficient_judged_frames":
                    n_sent = sum(sent_vals)
                    if lost_vals:
                        n_lost = sum(lost_vals)
                    elif err_vals:
                        n_lost = sum(err_vals)
                    else:
                        n_lost = 0.0
            if display_y_blk and pos < len(display_y):
                display_y[pos] = None

            n_ok = None if n_sent is None else max(0.0, n_sent - (n_lost or 0.0))
            step_telemetry.append(
                {
                    "pos": pos,
                    "target_db": step_targets[pos] if pos < len(step_targets) else None,
                    "blocked": is_blk,
                    "has_packets": (n_sent is not None),
                    "n_sent": n_sent,
                    "n_ok": n_ok,
                    "n_lost": n_lost,
                    "mean_retries": (sum(retries_vals) / len(retries_vals)) if retries_vals else None,
                    "max_retries": max(retries_vals) if retries_vals else None,
                }
            )

    return {
        "step_times": step_times,
        "step_targets": step_targets,
        "stop_ts": stop_ts,
        "blocked_indices": blocked_indices,
        "low_conf_indices": low_conf_indices,
        "display_y": display_y,
        "ok_kpi_ts": ok_kpi_ts,
        "high_per_ts": high_per_ts,
        "bad_kpi_ts": bad_kpi_ts,
        "window_summaries": window_summaries,
        "failure_details": failure_details,
        "milestones": milestones,
        "step_telemetry": step_telemetry,
    }


def _style_axes(ax) -> None:
    """统一现代图表风格：去上/右边框、浅灰虚线网格、清晰刻度。"""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(colors="#334155", labelsize=9.5)
    ax.grid(True, linestyle="--", linewidth=0.6, color="#CBD5E1", alpha=0.6)
    ax.set_axisbelow(True)


def _import_pyplot():
    """延迟 import matplotlib（Agg 后端）；缺库→CurvesError 附 pip 提示。"""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager as fm
    except Exception as exc:  # ImportError 及后端初始化异常一并归口 CurvesError
        raise CurvesError(
            f"matplotlib 不可用（{exc}）；绘图依赖缺失，安装：pip install matplotlib"
        ) from exc
    return plt, fm


def _find_cjk_font(fm) -> str | None:
    """候选中文字体精确探测（font_manager 注册表）；全缺→None。"""
    installed = {entry.name for entry in fm.fontManager.ttflist}
    for name in _CJK_FONT_CANDIDATES:
        if name in installed:
            return name
    return None


def _apply_font(plt, fm) -> str:
    """命中候选→rcParams 注册（'cjk'）；全缺→不动 rcParams（'fallback'）。"""
    font = _find_cjk_font(fm)
    if font is None:
        return "fallback"
    sans = plt.rcParams["font.sans-serif"]
    if not sans or sans[0] != font:  # 重复调用不致候选反复前插
        plt.rcParams["font.sans-serif"] = [font, *sans]
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["axes.unicode_minus"] = False
    return "cjk"


def _fallback_note(fig, font_mode: str) -> None:
    """字体 fallback 时图右下角标注（缺字可见但渲染不炸）。"""
    if font_mode == "fallback":
        fig.text(
            0.99,
            0.01,
            "字体 fallback：未找到中文字体，中文标注可能缺字",
            ha="right",
            va="bottom",
            fontsize=8,
            color="0.45",
        )


def _annotate_empty(ax) -> None:
    """空帧轴注：partial 降级在图上可见。"""
    ax.text(
        0.5,
        0.5,
        "partial：无数据",
        ha="center",
        va="center",
        transform=ax.transAxes,
        color="0.4",
    )


def _annotate_no_judged(ax) -> None:
    """有窗无判据轴注：x 非空但 y 全 None 的 partial 降级在图A上可见（B13 复审低#4）。"""
    ax.text(
        0.5,
        0.5,
        "partial：无判据数据",
        ha="center",
        va="center",
        transform=ax.transAxes,
        color="0.4",
    )


def _failure_points(
    frame_a: dict, display_y: list[float | None] | None = None
) -> list[tuple[float, float]]:
    """失效档红点坐标：failure_x 对位窗口；窗 PER None→按失效上界 1.0 口径。"""
    x = frame_a["x"]
    y = (
        display_y
        if (display_y is not None and len(display_y) == len(x))
        else frame_a["y"]
    )
    points: list[tuple[float, float]] = []
    for failure_x in frame_a["failure_x"]:
        if failure_x not in x:
            continue
        window_y = y[x.index(failure_x)]
        points.append((failure_x, 1.0 if window_y is None else window_y))
    return points


def _draw_frame_a(
    plt, frame: dict, suffix: str, font_mode: str, plot_ctx: dict | None = None
):
    """图A：PER–干扰电平 折线+阻断标定+失效档红点（y 轴 0–1；None 窗为折线断点）。

    B13 复审低#4：x 非空但 y 全 None（有窗无判据样本）→ 出空轴+「partial：
    无判据数据」轴注（失效档红点按 PER=1 失效上界口径仍落点）。
    """
    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    _style_axes(ax)
    ax.set_xlabel("干扰电平 (dBm)", fontsize=10.5, color="#1E293B")
    ax.set_ylabel("误包率 PER", fontsize=10.5, color="#1E293B")
    ax.set_title(
        f"误包率–干扰电平{suffix}", fontsize=12, fontweight="bold", color="#0F172A", pad=10
    )

    xs = frame["x"]
    if xs:
        raw_y = frame["y"]
        display_y = (
            plot_ctx["display_y"]
            if (plot_ctx and len(plot_ctx["display_y"]) == len(xs))
            else raw_y
        )
        blocked = plot_ctx["blocked_indices"] if plot_ctx else set()
        judged_raw = any(value is not None for value in raw_y)
        valid_pts = [(xi, yi) for xi, yi in zip(xs, display_y) if yi is not None]
        blocked_pts = [(xs[i], 1.0) for i in sorted(blocked) if 0 <= i < len(xs)]

        if not judged_raw and not blocked_pts:
            _annotate_no_judged(ax)
        else:
            ax.axhline(
                0.10,
                color=_COLOR_WARN,
                linestyle="--",
                linewidth=1.2,
                alpha=0.85,
                zorder=2,
                label="10% 失效判据参考",
            )

        if valid_pts:
            ax.plot(
                xs,
                display_y,
                marker="o",
                markersize=7,
                linewidth=2.2,
                color=_COLOR_PRIMARY,
                zorder=4,
                label="实测窗口 PER 均值",
            )
            low_conf = plot_ctx.get("low_conf_indices", set()) if plot_ctx else set()
            lbl_fs = 7.6 if len(xs) > 12 else 8.2
            for idx, (xi, yi) in enumerate(zip(xs, display_y)):
                if yi is None:
                    continue
                offset_y = 9 if yi < 0.95 else -14
                txt = f"{yi:.1%}" + ("*" if idx in low_conf else "")
                ax.annotate(
                    txt,
                    (xi, yi),
                    textcoords="offset points",
                    xytext=(0, offset_y),
                    ha="center",
                    fontsize=lbl_fs,
                    color="#B45309" if idx in low_conf else "#1E3A8A",
                )
            if any(idx in low_conf for idx in range(len(xs)) if display_y[idx] is not None):
                lc_pts = [(xs[i], display_y[i]) for i in sorted(low_conf) if 0 <= i < len(xs) and display_y[i] is not None]
                ax.scatter(
                    [p[0] for p in lc_pts],
                    [p[1] for p in lc_pts],
                    facecolors="#FEF3C7",
                    edgecolors=_COLOR_WARN,
                    linewidths=1.5,
                    s=70,
                    zorder=4.4,
                    label="部分阻断/低样本 (*)",
                )

        if blocked_pts:
            # 标出链路阻断区间底色与相邻有效点连接虚线，使“通→断/抖”变化连贯可见
            half_step = abs(xs[1] - xs[0]) * 0.45 if len(xs) > 1 else 2.0
            for idx in sorted(blocked):
                if 0 <= idx < len(xs):
                    ax.axvspan(
                        xs[idx] - half_step,
                        xs[idx] + half_step,
                        color="#FEE2E2",
                        alpha=0.55,
                        zorder=1,
                    )
            for idx in range(len(xs) - 1):
                y_cur, y_nxt = display_y[idx], display_y[idx + 1]
                cur_b, nxt_b = idx in blocked, (idx + 1) in blocked
                if cur_b != nxt_b and (y_cur is not None or y_nxt is not None):
                    p0 = 1.0 if cur_b else y_cur
                    p1 = 1.0 if nxt_b else y_nxt
                    if p0 is not None and p1 is not None:
                        ax.plot(
                            [xs[idx], xs[idx + 1]],
                            [p0, p1],
                            linestyle=":",
                            linewidth=1.7,
                            color=_COLOR_BLOCKED,
                            alpha=0.8,
                            zorder=3,
                        )
            ax.scatter(
                [p[0] for p in blocked_pts],
                [p[1] for p in blocked_pts],
                marker="X",
                s=95,
                color=_COLOR_BLOCKED,
                zorder=4.5,
                label="链路阻断 (无包接收)",
            )

        failures = _failure_points(frame, display_y)
        if failures:
            failure_xs, failure_ys = zip(*failures)
            ax.scatter(
                failure_xs,
                failure_ys,
                facecolors="none",
                edgecolors=_COLOR_FAIL,
                linewidths=2.2,
                s=185,
                zorder=6,
                label="失效档",
            )
            fx0, fy0 = failures[0]
            fx_idx = xs.index(fx0) if fx0 in xs else 0
            y_off = -34 if fy0 >= 0.8 else 18
            if fx_idx == 0:
                x_off, ha = 18, "left"
            elif fx_idx >= len(xs) - 2 or fx_idx >= len(xs) // 2:
                x_off, ha = -18, "right"
            else:
                x_off, ha = 16, "left"
            ax.annotate(
                f"触发失效: {fx0:g} dBm",
                (fx0, fy0),
                textcoords="offset points",
                xytext=(x_off, y_off),
                ha=ha,
                fontsize=8.8,
                fontweight="bold",
                color=_COLOR_FAIL,
                bbox=dict(boxstyle="round,pad=0.25", fc="#FEF2F2", ec="#FCA5A5", lw=0.9),
                arrowprops=dict(arrowstyle="->", color=_COLOR_FAIL, lw=1.1),
                zorder=7,
            )

        if len(xs) <= 18:
            ax.set_xticks(xs)
            if len(xs) > 13:
                ax.tick_params(axis="x", labelsize=8.5)
        ax.set_ylim(-0.06, 1.12)
        if judged_raw or blocked_pts:
            ax.legend(
                loc="best",
                frameon=True,
                framealpha=0.92,
                edgecolor="#E2E8F0",
                fontsize=8.8,
            )
    else:
        _annotate_empty(ax)

    rect = (0, 0.04, 1, 1) if font_mode == "fallback" else None
    fig.tight_layout(pad=1.3, rect=rect)
    _fallback_note(fig, font_mode)
    return fig


def _draw_frame_b(
    plt, frame: dict, suffix: str, font_mode: str, plot_ctx: dict | None = None
):
    """图B：优先绘制真实有效包吞吐（成功/丢包堆叠柱）+硬件重传 retries 双轴图；
    无实测包计数数据时平滑回退 1−PER 等效吞吐图。
    """
    fig, ax = plt.subplots(figsize=(8.8, 4.8))
    _style_axes(ax)

    step_telemetry = plot_ctx.get("step_telemetry", []) if plot_ctx else []
    has_real_packets = bool(step_telemetry) and any(
        item.get("has_packets") and not item.get("blocked") for item in step_telemetry
    )

    if has_real_packets:
        retry_vals = [item["mean_retries"] for item in step_telemetry if item.get("mean_retries") is not None]
        has_retries = any(val > 0 for val in retry_vals)
        title_core = "有效吞吐与重传代价–干扰电平" if has_retries else "有效包吞吐–干扰电平"
        ax.set_title(f"{title_core}{suffix}", fontsize=12, fontweight="bold", color="#0F172A", pad=10)
        ax.set_xlabel("干扰电平 (dBm)", fontsize=10.5, color="#1E293B")
        ax.set_ylabel("窗口包数 (成功 / 丢弃)", fontsize=10.5, color="#1E293B")

        n = len(step_telemetry)
        xs_pos = list(range(n))
        labels = [
            f"{item['target_db']:g}" if item.get("target_db") is not None else f"#{item['pos']}"
            for item in step_telemetry
        ]
        ok_heights = [float(item["n_ok"] or 0.0) if not item.get("blocked") else 0.0 for item in step_telemetry]
        lost_heights = [float(item["n_lost"] or 0.0) if not item.get("blocked") else 0.0 for item in step_telemetry]
        totals = [o + l for o, l in zip(ok_heights, lost_heights)]
        max_pkt = max([t for t in totals] + [1.0])

        # 健康基准包数：优先取前 5 档无高丢包步骤的中位数，避开单窗边界抖动（如 300 包）拉偏基准
        from statistics import median

        display_y_ctx = plot_ctx.get("display_y", []) if plot_ctx else []
        healthy_ok = [
            float(item["n_ok"])
            for idx_h, item in enumerate(step_telemetry[:5])
            if not item.get("blocked")
            and item.get("n_ok") is not None
            and item["n_ok"] > 0
            and (idx_h >= len(display_y_ctx) or display_y_ctx[idx_h] is None or display_y_ctx[idx_h] < 0.05)
        ]
        if not healthy_ok:
            healthy_ok = [
                float(item["n_ok"])
                for item in step_telemetry[:3]
                if not item.get("blocked") and item.get("n_ok") is not None and item["n_ok"] > 0
            ]
        ref_ok = float(median(healthy_ok)) if healthy_ok else None

        blocked_pos = [i for i, item in enumerate(step_telemetry) if item.get("blocked")]
        for bp in blocked_pos:
            ax.axvspan(bp - 0.45, bp + 0.45, color="#FEE2E2", alpha=0.55, zorder=0)

        ax.bar(
            xs_pos,
            ok_heights,
            width=0.58,
            color="#10B981",
            alpha=0.88,
            edgecolor="#047857",
            linewidth=0.7,
            zorder=3,
            label="有效收包 (成功)",
        )
        if any(l > 0 for l in lost_heights):
            ax.bar(
                xs_pos,
                lost_heights,
                bottom=ok_heights,
                width=0.58,
                color="#F59E0B",
                alpha=0.88,
                edgecolor="#B45309",
                linewidth=0.7,
                zorder=3,
                label="丢包 / 错包",
            )
        if blocked_pos:
            ax.scatter(
                blocked_pos,
                [0.0] * len(blocked_pos),
                marker="X",
                s=95,
                color=_COLOR_BLOCKED,
                zorder=5,
                label="链路阻断 (吞吐=0)",
            )
            for bp in blocked_pos:
                ax.text(
                    bp,
                    max_pkt * 0.06,
                    "阻断",
                    ha="center",
                    va="bottom",
                    fontsize=8.0,
                    fontweight="bold",
                    color=_COLOR_BLOCKED,
                )

        if ref_ok is not None and ref_ok > 0:
            ax.axhline(
                ref_ok,
                color="#059669",
                linestyle=":",
                linewidth=1.1,
                alpha=0.65,
                zorder=2,
                label=f"初段均值 ({ref_ok:.0f}包=100%吞吐)",
            )

        # 失效档垂直高亮标牌
        failure_details = plot_ctx.get("failure_details", []) if plot_ctx else []
        fail_labeled = False
        for fd in failure_details:
            f_step = fd.get("step")
            if isinstance(f_step, int) and 0 <= f_step < n:
                ax.axvline(
                    f_step,
                    color=_COLOR_FAIL,
                    linestyle="--",
                    linewidth=1.3,
                    alpha=0.8,
                    zorder=2.5,
                    label=None if fail_labeled else "触发失效档",
                )
                fail_labeled = True

        ax.set_xticks(xs_pos)
        ax.set_xticklabels(labels)
        if n > 14:
            ax.tick_params(axis="x", labelsize=8.5)
        ax1_ymax = max_pkt * 1.24
        ax.set_ylim(0, ax1_ymax)

        ax2 = None
        ax2_ymax = 1.0
        r_by_pos: dict[int, float] = {}
        if has_retries:
            ax2 = ax.twinx()
            ax2.spines["top"].set_visible(False)
            ax2.spines["left"].set_visible(False)
            ax2.spines["right"].set_color("#6366F1")
            ax2.tick_params(axis="y", colors="#4F46E5", labelsize=9.2)
            ax2.set_ylabel("平均硬件重传 (retries / 样本)", fontsize=10.2, color="#4338CA")
            r_x = [i for i, item in enumerate(step_telemetry) if item.get("mean_retries") is not None]
            r_y = [float(step_telemetry[i]["mean_retries"]) for i in r_x]
            r_by_pos = dict(zip(r_x, r_y))
            r_max = [float(step_telemetry[i]["max_retries"]) for i in r_x if step_telemetry[i].get("max_retries") is not None]
            peak_r = max((r_max or r_y) + [1.0])
            ax2_ymax = peak_r * 1.18
            ax2.plot(
                r_x,
                r_y,
                color="#4F46E5",
                marker="s",
                markersize=5.8,
                linewidth=2.2,
                zorder=6,
                label="平均重传 retries",
            )
            if len(r_max) == len(r_x):
                ax2.fill_between(
                    r_x,
                    r_y,
                    r_max,
                    color="#6366F1",
                    alpha=0.12,
                    zorder=1,
                    label="重传峰值区间",
                )
            ax2.set_ylim(0, ax2_ymax)

            # 标注 PER 尚正常阶段（如前几档 2 倍基准以上重传）或最终重传值，提示早期链路恶化
            base_r_vals = [step_telemetry[i]["mean_retries"] for i in range(min(3, len(step_telemetry))) if step_telemetry[i].get("mean_retries") is not None]
            base_r = (sum(base_r_vals) / len(base_r_vals)) if base_r_vals else 0.0
            display_y = plot_ctx.get("display_y", []) if plot_ctx else []
            warn_idx = None
            for i in r_x:
                per_i = display_y[i] if i < len(display_y) else None
                rv = step_telemetry[i]["mean_retries"]
                if per_i is not None and per_i < 0.10 and rv is not None and rv >= max(base_r * 3.0, 40.0):
                    warn_idx = i
            if warn_idx is not None:
                wy = float(step_telemetry[warn_idx]["mean_retries"])
                w_left = warn_idx <= 2
                ax2.annotate(
                    f"PER 仍<10% 时重传已升至 {wy:.0f}",
                    (warn_idx, wy),
                    textcoords="offset points",
                    xytext=(12, 18) if w_left else (-10, 18),
                    ha="left" if w_left else "right",
                    fontsize=7.9,
                    fontweight="bold",
                    color="#4338CA",
                    bbox=dict(boxstyle="round,pad=0.22", fc="#EEF2FF", ec="#A5B4FC", lw=0.8),
                    arrowprops=dict(arrowstyle="->", color="#4F46E5", lw=1.0),
                    zorder=7,
                )

        # 柱内/柱顶清晰标注（已获 ax2 坐标比例，若柱顶与重传点高度撞车自动上抬避让）
        lbl_top_fs = 6.8 if n > 13 else 7.4
        for i, item in enumerate(step_telemetry):
            if item.get("blocked"):
                continue
            if item.get("n_ok") is None:
                ax.text(
                    i,
                    max_pkt * 0.04,
                    "无包计数",
                    ha="center",
                    va="bottom",
                    fontsize=7.0,
                    color=_COLOR_MUTED,
                )
                continue
            ok_v = ok_heights[i]
            lost_v = lost_heights[i]
            tot_v = totals[i]
            pct_line = (
                f"\n吞吐{ok_v / ref_ok:.0%}"
                if (ref_ok and ref_ok > 0 and ok_v / ref_ok < 0.85)
                else ""
            )

            top_y = tot_v + max_pkt * 0.022
            if has_retries and i in r_by_pos:
                norm_r = r_by_pos[i] / ax2_ymax
                norm_t = top_y / ax1_ymax
                if -0.02 <= (norm_r - norm_t) <= 0.08:
                    top_y = (norm_r + 0.05) * ax1_ymax

            if lost_v <= 0:
                ax.text(
                    i,
                    top_y,
                    f"{ok_v:.0f}{pct_line}",
                    ha="center",
                    va="bottom",
                    fontsize=7.6,
                    fontweight="bold" if pct_line else "normal",
                    color="#B45309" if pct_line else "#065F46",
                    bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.82),
                    zorder=8,
                )
            else:
                green_labeled = False
                if ok_v >= max_pkt * 0.13:
                    ax.text(
                        i,
                        ok_v * 0.5,
                        f"收{ok_v:.0f}",
                        ha="center",
                        va="center",
                        fontsize=7.4,
                        fontweight="bold",
                        color="#FFFFFF",
                        zorder=4,
                    )
                    green_labeled = True

                orange_labeled = False
                if lost_v >= max_pkt * 0.14:
                    ax.text(
                        i,
                        ok_v + lost_v * 0.5,
                        f"失{lost_v:.0f}",
                        ha="center",
                        va="center",
                        fontsize=7.4,
                        fontweight="bold",
                        color="#78350F",
                        zorder=4,
                    )
                    orange_labeled = True

                extra_parts = []
                if not green_labeled:
                    extra_parts.append(f"收{ok_v:.0f}")
                if not orange_labeled:
                    extra_parts.append(f"失{lost_v:.0f}")
                detail_head = (
                    f"总{tot_v:.0f} ({'/'.join(extra_parts)})"
                    if extra_parts
                    else f"总{tot_v:.0f}"
                )
                ax.text(
                    i,
                    top_y,
                    f"{detail_head}{pct_line}",
                    ha="center",
                    va="bottom",
                    fontsize=7.3,
                    fontweight="bold",
                    color="#334155",
                    bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.86),
                    zorder=8,
                )

        h1, l1 = ax.get_legend_handles_labels()
        h2, l2 = ax2.get_legend_handles_labels() if ax2 is not None else ([], [])
        handles, labels_leg = h1 + h2, l1 + l2
        ax.legend(
            handles,
            labels_leg,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.15),
            ncol=min(max(len(handles), 1), 7),
            columnspacing=0.9,
            handletextpad=0.4,
            frameon=True,
            edgecolor="#E2E8F0",
            fontsize=7.9,
        )
    elif frame["x"]:
        ax.set_xlabel("误包率 PER", fontsize=10.5, color="#1E293B")
        ax.set_ylabel("相对吞吐（1−PER 等效）", fontsize=10.5, color="#1E293B")
        ax.set_title(
            f"相对吞吐–误包率{suffix}", fontsize=12, fontweight="bold", color="#0F172A", pad=10
        )
        ax.plot(
            [0.0, 1.0],
            [1.0, 0.0],
            linestyle=":",
            linewidth=1.2,
            color=_COLOR_MUTED,
            alpha=0.75,
            zorder=1,
            label="理想线性参考 (1−PER)",
        )

        blocked = plot_ctx["blocked_indices"] if plot_ctx else set()
        step_targets = plot_ctx["step_targets"] if plot_ctx else []
        display_y = plot_ctx["display_y"] if plot_ctx else []

        valid_records: list[tuple[float, float, float | None]] = []
        blocked_targets: list[float] = []
        if plot_ctx and display_y:
            for idx, per in enumerate(display_y):
                tgt = step_targets[idx] if idx < len(step_targets) else None
                if idx in blocked:
                    if tgt is not None:
                        blocked_targets.append(tgt)
                elif per is not None:
                    valid_records.append((per, 1.0 - per, tgt))
        if not valid_records and not blocked:
            valid_records = [(xi, yi, None) for xi, yi in zip(frame["x"], frame["y"])]

        if valid_records:
            vx = [r[0] for r in valid_records]
            vy = [r[1] for r in valid_records]
            ax.plot(
                vx,
                vy,
                marker="o",
                markersize=7.5,
                linewidth=2.0,
                color=_COLOR_HEALTH,
                zorder=4,
                label="实测有效档",
            )
            grouped: dict[tuple[float, float], list[float]] = {}
            for xi, yi, tgt in valid_records:
                if tgt is None:
                    continue
                key = (round(xi, 2), round(yi, 2))
                grouped.setdefault(key, []).append(tgt)
            placed_coords: list[tuple[float, float]] = []
            for idx, ((gx, gy), tgts) in enumerate(grouped.items()):
                if len(tgts) == 1:
                    db_txt = f"{tgts[0]:g} dBm"
                else:
                    db_txt = f"{min(tgts):g}~{max(tgts):g} dBm"
                near_prev = sum(1 for px, py in placed_coords if abs(gx - px) < 0.14 and abs(gy - py) < 0.14)
                placed_coords.append((gx, gy))
                if gx <= 0.15 and gy >= 0.85:
                    offset, ha, va = (14, 2 - near_prev * 28), "left", "center"
                elif gx >= 0.95 and gy <= 0.05:
                    offset, ha, va = (-12, 8 + near_prev * 26), "right", "bottom"
                elif gx >= 0.70 and gy <= 0.25:
                    offset, ha, va = (-12, -6 - near_prev * 26), "right", "top"
                elif idx % 2 == 0:
                    offset, ha, va = (10, -14 - near_prev * 26), "left", "top"
                else:
                    offset, ha, va = (10, 8 + near_prev * 26), "left", "bottom"
                ax.annotate(
                    f"{db_txt}\n({gy:.0%})",
                    (gx, gy),
                    textcoords="offset points",
                    xytext=offset,
                    ha=ha,
                    va=va,
                    fontsize=8.2,
                    color="#065F46",
                )

        if blocked:
            if valid_records:
                lx, ly, _ = valid_records[-1]
                ax.annotate(
                    "",
                    xy=(1.0, 0.0),
                    xytext=(lx, ly),
                    arrowprops=dict(
                        arrowstyle="->",
                        linestyle="--",
                        lw=1.4,
                        color=_COLOR_BLOCKED,
                        alpha=0.75,
                    ),
                    zorder=2,
                )
            ax.scatter(
                [1.0],
                [0.0],
                marker="X",
                s=115,
                color=_COLOR_BLOCKED,
                zorder=5,
                label="链路阻断 (吞吐=0)",
            )
            if blocked_targets:
                if len(blocked_targets) == 1:
                    b_label = f"{blocked_targets[0]:g} dBm\n阻断 (0%)"
                else:
                    b_label = f"{min(blocked_targets):g}~{max(blocked_targets):g} dBm\n阻断 (0%)"
                ax.annotate(
                    b_label,
                    (1.0, 0.0),
                    textcoords="offset points",
                    xytext=(4, 40),
                    ha="right",
                    va="bottom",
                    fontsize=8.5,
                    fontweight="bold",
                    color=_COLOR_BLOCKED,
                    bbox=dict(boxstyle="round,pad=0.25", fc="#FEF2F2", ec="#FCA5A5", lw=0.9),
                )

        ax.set_xlim(-0.07, 1.08)
        ax.set_ylim(-0.09, 1.10)
        ax.legend(
            loc="best",
            frameon=True,
            framealpha=0.92,
            edgecolor="#E2E8F0",
            fontsize=8.8,
        )
    else:
        ax.set_xlabel("干扰电平 (dBm)", fontsize=10.5, color="#1E293B")
        ax.set_ylabel("窗口包数 / 相对吞吐", fontsize=10.5, color="#1E293B")
        ax.set_title(
            f"有效吞吐与重传代价{suffix}", fontsize=12, fontweight="bold", color="#0F172A", pad=10
        )
        _annotate_empty(ax)

    rect = (0, 0.04, 1, 1) if font_mode == "fallback" else None
    fig.tight_layout(pad=1.3, rect=rect)
    _fallback_note(fig, font_mode)
    return fig


def _draw_frame_c(
    plt, frame: dict, suffix: str, font_mode: str, plot_ctx: dict | None = None
):
    """图C：事件时间线（功率阶梯窗口带、KPI 三态、触发/上报失效对位、收尾尾巴折叠）。"""
    fig, ax = plt.subplots(figsize=(9.2, 5.0))
    _style_axes(ax)
    ax.grid(False, axis="y")
    ax.set_ylabel("")
    ax.set_title(
        f"事件时间线{suffix}", fontsize=12, fontweight="bold", color="#0F172A", pad=10
    )

    t, kinds = frame["t"], frame["kind"]
    if t:
        t0 = min(t)
        t_max = max(t)

        step_times = plot_ctx["step_times"] if plot_ctx else []
        step_targets = plot_ctx["step_targets"] if plot_ctx else []
        stop_ts = plot_ctx["stop_ts"] if plot_ctx else None
        blocked = plot_ctx["blocked_indices"] if plot_ctx else set()
        ok_kpi_ts = plot_ctx.get("ok_kpi_ts", set()) if plot_ctx else set()
        high_per_ts = plot_ctx.get("high_per_ts", set()) if plot_ctx else set()
        bad_kpi_ts = plot_ctx.get("bad_kpi_ts", set()) if plot_ctx else set()
        window_summaries = plot_ctx.get("window_summaries", []) if plot_ctx else []
        failure_details = plot_ctx.get("failure_details", []) if plot_ctx else []
        milestones = plot_ctx.get("milestones", []) if plot_ctx else []

        # 若 stop_ts 之后无任何业务事件/失效，且拖出较长停发射后恢复轮询尾巴，
        # 折叠 stop_ts 之后多余恢复采样，让核心实验区间占满主画幅并显式标注折叠秒数。
        has_post_stop_ev = (
            stop_ts is not None
            and any(ti > stop_ts + 500.0 for ti, ki in zip(t, kinds) if ki in (0, 2))
        )
        folded_tail_ms = 0.0
        view_max = t_max
        if stop_ts is not None and not has_post_stop_ev:
            active_span = max(stop_ts - t0, 1000.0)
            margin_end = stop_ts + max(0.11 * active_span, 3000.0)
            if t_max > margin_end + 1000.0:
                folded_tail_ms = t_max - stop_ts
                view_max = margin_end

        use_sec = (view_max - t0) >= 2000.0
        scale = 1000.0 if use_sec else 1.0

        def _rel(val: float) -> float:
            return (val - t0) / scale

        ax.set_xlabel(
            "相对开测时间 (s)" if use_sec else "相对时间 (ms)",
            fontsize=10.5,
            color="#1E293B",
        )

        total_span = max(_rel(view_max), 1e-6)
        for idx, st in enumerate(step_times):
            if st is None:
                continue
            if idx + 1 < len(step_times) and step_times[idx + 1] is not None:
                end_raw = step_times[idx + 1]
            elif stop_ts is not None and stop_ts > st:
                end_raw = stop_ts
            else:
                end_raw = view_max
            x0, x1 = _rel(st), _rel(end_raw)
            if x1 <= x0:
                continue
            if idx in blocked:
                band_color, band_alpha = "#FEE2E2", 0.45
            else:
                band_color = "#EFF6FF" if idx % 2 == 1 else "#F8FAFC"
                band_alpha = 0.85
            ax.axvspan(x0, x1, color=band_color, alpha=band_alpha, zorder=0)
            ax.axvline(x0, color="#CBD5E1", linestyle=":", linewidth=0.9, zorder=1)
            tgt = step_targets[idx] if idx < len(step_targets) else None
            if tgt is not None and (x1 - x0) / total_span >= 0.025:
                y_lbl = 2.46 if idx % 2 == 0 else 2.27
                ax.text(
                    (x0 + x1) / 2.0,
                    y_lbl,
                    f"{tgt:g} dBm",
                    ha="center",
                    va="center",
                    fontsize=7.8,
                    color=_COLOR_BLOCKED if idx in blocked else "#475569",
                    fontweight="bold" if idx in blocked else "normal",
                )

        # 在 KPI 行用水平驻留区间条把每个判定窗的实测 PER / 阻断直接对位到所在功率档内
        for win in window_summaries:
            wx0 = _rel(win["start_ts"])
            wx1 = _rel(min(win["end_ts"], view_max))
            if wx1 <= wx0:
                continue
            w_per = win["per"]
            w_blk = bool(win.get("blocked") or (win.get("pos") is not None and win["pos"] in blocked))
            if w_blk:
                seg_color, seg_ls, seg_lw, txt = _COLOR_BLOCKED, "--", 2.2, "阻断"
            elif w_per is not None and w_per >= 0.10:
                star = "*" if win.get("low_conf") else ""
                seg_color, seg_ls, seg_lw, txt = _COLOR_WARN, "-", 3.6, f"{w_per:.1%}{star}"
            else:
                seg_color, seg_ls, seg_lw = _COLOR_HEALTH, "-", 3.2
                txt = f"{w_per:.1%}" if (w_per is not None and w_per >= 0.001) else ""
            ax.plot(
                [wx0, wx1],
                [1.0, 1.0],
                color=seg_color,
                linestyle=seg_ls,
                linewidth=seg_lw,
                alpha=0.55 if not w_blk else 0.75,
                solid_capstyle="butt",
                zorder=2.2,
            )
            if txt and (wx1 - wx0) / total_span >= 0.035:
                ax.text(
                    (wx0 + wx1) / 2.0,
                    1.14,
                    txt,
                    ha="center",
                    va="bottom",
                    fontsize=7.6,
                    fontweight="bold" if (w_blk or (w_per is not None and w_per >= 0.10)) else "normal",
                    color=seg_color,
                    zorder=4,
                )

        if stop_ts is not None:
            sx = _rel(stop_ts)
            if _rel(view_max) > sx:
                ax.axvspan(sx, _rel(view_max), color="#F1F5F9", alpha=0.72, zorder=0)
                if folded_tail_ms > 0:
                    tail_s = folded_tail_ms / 1000.0
                    ax.text(
                        (sx + _rel(view_max)) / 2.0,
                        1.48,
                        f"已停发射\n(后续 {tail_s:.0f}s\n恢复轮询已折叠)",
                        ha="center",
                        va="center",
                        fontsize=7.4,
                        color="#64748B",
                    )
            ax.axvline(
                sx,
                color=_COLOR_WARN,
                linestyle="--",
                linewidth=1.5,
                zorder=2.4,
                label="停发射 / 收尾",
            )

        ts_ev = [_rel(ti) for ti, ki in zip(t, kinds) if ki == 0 and ti <= view_max]
        if ts_ev:
            ax.scatter(
                ts_ev,
                [0] * len(ts_ev),
                marker="D",
                color=_COLOR_EVENT,
                s=42,
                zorder=3,
                label="事件",
            )
        # 阶段关键节点简洁注解（开测/就绪/基线，避开与功率带重合的密集步进点）
        placed_ms_x: list[float] = []
        for m_ts, m_label in milestones:
            if m_ts > view_max or m_label in ("停测", "收尾"):
                continue
            mx = _rel(m_ts)
            near = sum(1 for px in placed_ms_x if abs(mx - px) < total_span * 0.06)
            placed_ms_x.append(mx)
            y_off = -14 if near % 2 == 0 else 12
            ax.annotate(
                m_label,
                (mx, 0),
                textcoords="offset points",
                xytext=(0, y_off),
                ha="center",
                va="top" if y_off < 0 else "bottom",
                fontsize=7.4,
                color="#0369A1",
            )

        ts_kpi_all = [ti for ti, ki in zip(t, kinds) if ki == 1 and ti <= view_max]
        has_typed_kpi = bool(ok_kpi_ts or high_per_ts or bad_kpi_ts)
        if has_typed_kpi:
            ts_kpi_ok = [_rel(ti) for ti in ts_kpi_all if ti in ok_kpi_ts and ti not in high_per_ts and ti not in bad_kpi_ts]
            ts_kpi_hi = [_rel(ti) for ti in ts_kpi_all if ti in high_per_ts]
            ts_kpi_bad = [_rel(ti) for ti in ts_kpi_all if ti in bad_kpi_ts and ti not in high_per_ts]
            if ts_kpi_ok:
                ax.scatter(
                    ts_kpi_ok,
                    [1] * len(ts_kpi_ok),
                    color=_COLOR_HEALTH,
                    s=28,
                    alpha=0.80,
                    zorder=3.1,
                    label="KPI (PER<10%)",
                )
            if ts_kpi_hi:
                ax.scatter(
                    ts_kpi_hi,
                    [1] * len(ts_kpi_hi),
                    marker="^",
                    color=_COLOR_WARN,
                    s=58,
                    alpha=0.96,
                    zorder=3.5,
                    label="KPI (PER≥10%)",
                )
            if ts_kpi_bad:
                ax.scatter(
                    ts_kpi_bad,
                    [1] * len(ts_kpi_bad),
                    marker="X",
                    color=_COLOR_BLOCKED,
                    s=56,
                    alpha=0.92,
                    zorder=3.6,
                    label="无判据 / 阻断",
                )
        elif ts_kpi_all:
            ax.scatter(
                [_rel(ti) for ti in ts_kpi_all],
                [1] * len(ts_kpi_all),
                color=_COLOR_HEALTH,
                s=30,
                alpha=0.78,
                zorder=3,
                label="KPI",
            )

        ts_fail = [_rel(ti) for ti, ki in zip(t, kinds) if ki == 2 and ti <= view_max]
        if ts_fail:
            ax.scatter(
                ts_fail,
                [2] * len(ts_fail),
                marker="*",
                color=_COLOR_FAIL,
                edgecolors="white",
                linewidths=0.6,
                s=175,
                zorder=4.2,
                label="失效上报",
            )
        # 若判定触发时刻（judge_ts）早于收尾上报星标（ts），画空心触发圈与连线，与图A“触发失效档”对齐
        for fd in failure_details:
            if fd["ts"] > view_max:
                continue
            fx = _rel(fd["ts"])
            j_ts = fd.get("judge_ts")
            db_txt = f"{fd['db']:g} dBm" if fd.get("db") is not None else (
                f"档#{fd['step']}" if fd.get("step") is not None else ""
            )
            per_txt = f" ({fd['per']:.1%})" if fd.get("per") is not None else ""
            if j_ts is not None and fd["ts"] - j_ts > 500.0 and j_ts <= view_max:
                jx = _rel(j_ts)
                ax.plot(
                    [jx, fx],
                    [2.0, 2.0],
                    linestyle="--",
                    linewidth=1.3,
                    color=_COLOR_FAIL,
                    alpha=0.75,
                    zorder=3.8,
                )
                ax.scatter(
                    [jx],
                    [2.0],
                    facecolors="#FEF2F2",
                    edgecolors=_COLOR_FAIL,
                    linewidths=1.8,
                    s=90,
                    zorder=4.1,
                    label="首个达标失效点",
                )
                j_left = jx < total_span * 0.25
                ax.annotate(
                    f"判定失效: {db_txt}{per_txt}",
                    (jx, 2.0),
                    textcoords="offset points",
                    xytext=(8, -15) if j_left else (-6, -15),
                    ha="left" if j_left else "right",
                    va="top",
                    fontsize=7.8,
                    fontweight="bold",
                    color=_COLOR_FAIL,
                    bbox=dict(boxstyle="round,pad=0.2", fc="#FEF2F2", ec="#FCA5A5", lw=0.8),
                    zorder=5,
                )
            elif db_txt:
                f_left = fx < total_span * 0.25
                ax.annotate(
                    f"失效: {db_txt}{per_txt}",
                    (fx, 2.0),
                    textcoords="offset points",
                    xytext=(8, -14) if f_left else (-8, -14),
                    ha="left" if f_left else "right",
                    va="top",
                    fontsize=7.8,
                    fontweight="bold",
                    color=_COLOR_FAIL,
                    zorder=5,
                )

        if folded_tail_ms > 0:
            ax.set_xlim(-total_span * 0.02, total_span * 1.01)

        ax.set_yticks(list(_KIND_STYLES))
        ax.set_yticklabels(
            [label for label, _ in _KIND_STYLES.values()], fontsize=10
        )
        ax.set_ylim(-0.62, 2.70)
        handles, _ = ax.get_legend_handles_labels()
        ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.15),
            ncol=min(max(len(handles), 1), 7),
            columnspacing=1.0,
            handletextpad=0.45,
            frameon=True,
            edgecolor="#E2E8F0",
            fontsize=8.0,
        )
    else:
        ax.set_xlabel("时间 (ms)", fontsize=10.5, color="#1E293B")
        _annotate_empty(ax)

    rect = (0, 0.04, 1, 1) if font_mode == "fallback" else None
    fig.tight_layout(pad=1.3, rect=rect)
    _fallback_note(fig, font_mode)
    return fig


_FRAME_KEYS = ("frame_a", "frame_b", "frame_c")
_DRAWERS = (_draw_frame_a, _draw_frame_b, _draw_frame_c)


def plot_triple_curves(data: dict, out_dir: str, run_label: str = "") -> dict:
    """三元曲线三图绘制：build_curve_frames 出帧→三 PNG+curves_data.json 落盘。

    输入/输出/错误口径见模块 docstring；示例::

        result = plot_triple_curves(
            {'kpi': [...], 'events': [...], 'failure_levels': [...]},
            out_dir='plots/', run_label='RUN-07',
        )
        # result['png_paths'] == ['plots/curve_a_per_vs_level.png', ...]
        # result['partial'] False / result['font'] 'cjk'

    - 部分缺数据：已得图照出+空帧轴注「partial：无数据」，``partial=True``；
      图A x 非空但 y 全 None → 空轴+轴注「partial：无判据数据」，成因入返回
      ``partial_reason``（B13 复审低#4）；
    - 三路全空→:attr:`CurvesError`；matplotlib 缺/``out_dir`` 不可写→
      :attr:`CurvesError`（缺库消息含 ``pip install matplotlib`` 提示）；
    - ``data`` 形状错→:attr:`ValueError` 透传 build_curve_frames。

    :raises CurvesError: matplotlib 缺失、三路数据全空或 ``out_dir`` 不可写。
    :raises ValueError: ``data`` 形状不合规（透传 build_curve_frames）。
    """
    frames = build_curve_frames(data)  # 形状错 ValueError 透传（本函数不拦截）
    plot_ctx = _extract_plot_context(data, frames)

    if (
        frames["n_windows"] == 0
        and frames["n_kpi_rows"] == 0
        and not frames["frame_c"]["t"]
    ):
        raise CurvesError(
            "三路数据全空（kpi/events/failure_levels 均无可绘内容），拒绝输出空图"
        )

    plt, fm = _import_pyplot()
    font_mode = _apply_font(plt, fm)

    if os.path.exists(out_dir) and not os.path.isdir(out_dir):
        raise CurvesError(f"out_dir 已被文件占用，不是可写目录: {out_dir!r}")
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as exc:
        raise CurvesError(
            f"out_dir 不可写（目录创建失败）: {out_dir!r}（{exc}）"
        ) from exc

    suffix = f"（{run_label}）" if run_label else ""
    png_paths: list[str] = []
    for name, key, draw in zip(_PNG_NAMES, _FRAME_KEYS, _DRAWERS):
        fig = draw(plt, frames[key], suffix, font_mode, plot_ctx)
        path = os.path.join(out_dir, name)
        try:
            fig.savefig(path, dpi=_DPI)
        except OSError as exc:
            plt.close(fig)
            raise CurvesError(
                f"PNG 落盘失败（out_dir 不可写?）: {path!r}（{exc}）"
            ) from exc
        plt.close(fig)
        png_paths.append(path)

    plottable_a = sum(1 for value in frames["frame_a"]["y"] if value is not None)
    plottable_b = len(frames["frame_b"]["x"])
    no_judged_windows = bool(frames["frame_a"]["x"]) and plottable_a == 0
    missing = [
        key
        for key, empty in (
            ("frame_a", plottable_a == 0),
            ("frame_b", plottable_b == 0),
            ("frame_c", not frames["frame_c"]["t"]),
        )
        if empty
    ]
    partial = bool(missing) or plottable_a < 2 or plottable_b < 2
    # B13 复审低#4：partial 成因入返回——有窗无判据样本（图A 轴注可见）优先于
    # 帧数据不足（缺帧/可绘点<2）；非 partial 恒 None。
    if no_judged_windows:
        partial_reason = "no_judged_windows"
    elif partial:
        partial_reason = "insufficient_frames"
    else:
        partial_reason = None

    data_path = os.path.join(out_dir, "curves_data.json")
    payload = {
        "frames": frames,
        "plot": {
            "dpi": _DPI,
            "png_names": list(_PNG_NAMES),
            "font": font_mode,
            "run_label": run_label,
            "partial": partial,
            "partial_reason": partial_reason,
            "missing": missing,
        },
    }
    try:
        with open(data_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        raise CurvesError(
            f"curves_data.json 落盘失败: {data_path!r}（{exc}）"
        ) from exc

    return {
        "png_paths": png_paths,
        "data_path": data_path,
        "partial": partial,
        "partial_reason": partial_reason,
        "font": font_mode,
        "missing": missing,
    }
