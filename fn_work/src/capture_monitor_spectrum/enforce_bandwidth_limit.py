"""带宽边界：限带/收窄单窗计划+口径说明——重写规约与签名意图详见 fn_docs/responsibility.md。

〔域三十二 R139 监测谱轴如实（2026-11-05）：device_bw_mhz 语义=后端真实采集
带宽（如 fs=1MHz → 1.0，由调用方注入 backend 真值）；带宽不足时旧多段轮转
计划删除（换段只轮转标签不调谐，sim 与真机全错标），改收窄单窗=target_band
与 [center±bw/2] 的交集，中心由 center_mhz 入参指定（缺省 None=带中点）。〕
"""
from __future__ import annotations

import math
from collections.abc import Sequence

DEFAULT_DEVICE_BW_MHZ = 56.0
DEFAULT_FREQ_RANGE_MHZ = (70.0, 6000.0)
_NARROWED_REASON = "bandwidth_narrowed"


class MonitorError(RuntimeError):
    """目标观测频段不在设备能力域（freq_range_mhz）内时抛出。"""


def _as_finite_pair(value: object, name: str) -> tuple[float, float]:
    """把 (lo, hi) 形状参数校验为有限递增浮点对，形状非法抛 ValueError。"""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{name} must be a (lo, hi) pair, got {value!r}")
    if len(value) != 2:
        raise ValueError(f"{name} must have exactly 2 elements (lo, hi), got {len(value)}")
    lo_raw, hi_raw = value[0], value[1]
    try:
        lo = float(lo_raw)
        hi = float(hi_raw)
    except (TypeError, ValueError):
        raise ValueError(f"{name} elements must be numeric, got {value!r}") from None
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError(f"{name} elements must be finite numbers, got {value!r}")
    if lo >= hi:
        raise ValueError(f"{name} requires lo < hi, got ({lo}, {hi})")
    return lo, hi


def enforce_bandwidth_limit(
    target_band: tuple[float, float],
    device_bw_mhz: float = DEFAULT_DEVICE_BW_MHZ,
    freq_range_mhz: tuple[float, float] = DEFAULT_FREQ_RANGE_MHZ,
    center_mhz: float | None = None,
) -> dict:
    """给定目标观测频段与设备真实采集带宽，产出合法采集计划。

    〔域三十二 R139 监测谱轴如实（2026-11-05）：带宽不足不再多段轮转（换段只
    轮转标签不调谐，全错标），改收窄单窗如实——观测窗=target_band 与
    [center−bw/2, center+bw/2] 的交集，中心由 center_mhz 指定（缺省 None=带
    中点，兼容既有调用）。〕

    - 目标频段完整落在设备能力域（freq_range_mhz）内且宽度 <= device_bw_mhz·
      (1+1e-9)（恰界浮点噪声级超出按未超处理）：单段计划 [{'center_mhz': 中点,
      'span_mhz': 宽度, 'covers': (lo, hi)}]，limited=False，note=None。
    - 宽度 > device_bw_mhz·(1+1e-9)（带宽不足，bandwidth_narrowed）：**收窄
      单窗**——窗=target_band 与 [center−bw/2, center+bw/2] 的交集
      [max(lo, center−bw/2), min(hi, center+bw/2)]，单段计划 covers=该窗；
      limited=True，note 说明收窄口径（reason + target_band 原值 + 实际窗 +
      center，repr 全精度防 :g 截断失真）；交集空（center 距带过远，窗与带
      不相交）→ ValueError 拒收。
    - 目标频段超出设备能力域（整体或部分不在 freq_range_mhz 内）：MonitorError。
    - 形状/数值非法（lo>=hi、device_bw_mhz<=0 或非有限、freq_range_mhz 形状
      非法、center_mhz 非有限实数）：ValueError。

    返回：{'segments': [...], 'limited': bool, 'note': str | None}（MHz 口径）。
    """
    band_lo, band_hi = _as_finite_pair(target_band, "target_band")
    range_lo, range_hi = _as_finite_pair(freq_range_mhz, "freq_range_mhz")

    try:
        device_bw = float(device_bw_mhz)
    except (TypeError, ValueError):
        raise ValueError(f"device_bw_mhz must be a number, got {device_bw_mhz!r}") from None
    if not math.isfinite(device_bw) or device_bw <= 0.0:
        raise ValueError(
            f"device_bw_mhz must be a finite positive number, got {device_bw_mhz!r}"
        )

    if center_mhz is None:
        center = (band_lo + band_hi) / 2.0  # 缺省=带中点（兼容既有调用）
    else:
        try:
            center = float(center_mhz)
        except (TypeError, ValueError):
            raise ValueError(
                f"center_mhz must be a finite number or None, got {center_mhz!r}"
            ) from None
        if not math.isfinite(center):
            raise ValueError(
                f"center_mhz must be a finite number or None, got {center_mhz!r}"
            )

    if band_lo < range_lo or band_hi > range_hi:
        raise MonitorError(
            f"target_band ({band_lo}, {band_hi}) MHz outside device capability "
            f"freq_range_mhz ({range_lo}, {range_hi})"
        )

    width = band_hi - band_lo
    if width <= device_bw * (1.0 + 1e-9):  # 1e-9 相对容差：恰界浮点噪声不误判受限
        segments = [
            {
                "center_mhz": (band_lo + band_hi) / 2.0,
                "span_mhz": width,
                "covers": (band_lo, band_hi),
            }
        ]
        return {"segments": segments, "limited": False, "note": None}

    # 带宽不足（域三十二 R139）：收窄单窗=带与 [center±bw/2] 的交集，如实声明。
    win_lo = max(band_lo, center - device_bw / 2.0)
    win_hi = min(band_hi, center + device_bw / 2.0)
    if not win_lo < win_hi:
        raise ValueError(
            f"bandwidth_narrowed window empty: device window "
            f"[{center - device_bw / 2.0!r}, {center + device_bw / 2.0!r}] MHz "
            f"(center={center!r}, device_bw={device_bw!r}) does not intersect "
            f"target_band ({band_lo!r}, {band_hi!r}) MHz"
        )
    segments = [
        {
            "center_mhz": (win_lo + win_hi) / 2.0,
            "span_mhz": win_hi - win_lo,
            "covers": (win_lo, win_hi),
        }
    ]
    note = (
        f"{_NARROWED_REASON}: target_band ({band_lo!r}, {band_hi!r}) MHz exceeds "
        f"device real-time bandwidth {device_bw!r} MHz; narrowed to window "
        f"({win_lo!r}, {win_hi!r}) MHz around center {center!r} MHz"
    )
    return {"segments": segments, "limited": True, "note": note}
