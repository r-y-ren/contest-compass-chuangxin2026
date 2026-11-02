"""R138：发射时长旋钮解析（域三十一——duration_s→n_samples 全生成器接线的解析叶）。

职责规约见 fn_docs/responsibility.md 域三十一功能块：三档优先级
**显式 n_samples > round(显式 duration_s×fs) > round(dwell_s×fs)**输出样本数
（发射时长旋钮首次接线——dwell 满档缺省即"每档波形覆盖驻留期"）；
输出 >2^26 → ValueError（防病态时长内存炸，与 make_spectrogram 帧上限同量级）；
三源全无 → None（调用方回落配方缺省）。仅数值解析、不触碰场景 dict。
"""
from __future__ import annotations

import math
from numbers import Integral, Real

__all__ = ["resolve_tx_n_samples"]

_MAX_TX_SAMPLES = 2**26  # 与 make_spectrogram 帧上限同量级的防呆护栏


def _positive_real(name: str, value: object) -> float:
    """正有限实数校验（拒 bool/NaN/±inf/非数值/非正/超 float 域大整数），返回 float。"""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} 须为正数（非数值拒），收到 {value!r}")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        raise ValueError(
            f"{name} 数值超出 float 可表示范围，收到 {value!r}"
        ) from None
    if not math.isfinite(number):
        raise ValueError(f"{name} 须为有限正数（拒 NaN/±inf），收到 {value!r}")
    if number <= 0.0:
        raise ValueError(f"{name} 须为正数（非正拒），收到 {value!r}")
    return number


def _samples_from_seconds(
    label: str, seconds: float, fs_hz: float
) -> int:
    """时长×采样率 → 样本数（Python round 取整；乘积须有限、结果须 ≥1）。"""
    product = seconds * fs_hz
    if not math.isfinite(product):
        raise ValueError(
            f"{label}×fs 乘积非有限（病态时长），收到 {label}={seconds!r}, fs={fs_hz!r}"
        )
    resolved = round(product)  # Python round（银行家舍入；float 单参 → int）
    if resolved < 1:
        raise ValueError(
            f"{label}×fs 解析样本数非正（{resolved}）——发射时长旋钮不能定出 0 样本波形"
        )
    return resolved


def _check_cap(label: str, resolved: int) -> int:
    """上限护栏：>2^26 拒（防病态时长内存炸），通过则原样返回。"""
    if resolved > _MAX_TX_SAMPLES:
        raise ValueError(
            f"{label} 解析样本数 {resolved} 超上限 {_MAX_TX_SAMPLES}（2^26，"
            f"防病态时长内存炸，与 make_spectrogram 帧上限同量级）"
        )
    return resolved


def resolve_tx_n_samples(
    n_samples: object, duration_s: object, dwell_s: object, fs: object
) -> int | None:
    """时长三源→样本数（三档优先级）；None=回落配方缺省。

    输入: n_samples/duration_s/dwell_s（场景值或 None）、fs（>0）
    输出: int|None（round(时长×fs) 取整；三源全无 → None）
    错误: fs 非正/非数值；选定源非正/非数值（bool/NaN/±inf 拒）；显式
    n_samples 非正整数（拒 bool/非整型/分数——样本数语义同 gen_tone 口径）；
    时长×fs 乘积非有限或取整后 <1（0 样本波形病态）；解析结果 >2^26 →
    ValueError。仅数值解析、不触碰场景 dict。
    """
    fs_hz = _positive_real("fs", fs)
    if n_samples is not None:
        if isinstance(n_samples, bool) or not isinstance(n_samples, Integral):
            raise ValueError(
                f"n_samples 须为正整数（拒 bool/非整型），收到 {n_samples!r}"
            )
        resolved = int(n_samples)
        if resolved < 1:
            raise ValueError(f"n_samples 须为正整数（非正拒），收到 {n_samples!r}")
        return _check_cap("n_samples", resolved)
    if duration_s is not None:
        seconds = _positive_real("duration_s", duration_s)
        return _check_cap(
            "duration_s×fs", _samples_from_seconds("duration_s", seconds, fs_hz)
        )
    if dwell_s is not None:
        seconds = _positive_real("dwell_s", dwell_s)
        return _check_cap(
            "dwell_s×fs", _samples_from_seconds("dwell_s", seconds, fs_hz)
        )
    return None
