"""线性扫频 IQ（相位连续，f0→f1 线性过渡，可重复）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import math
from numbers import Integral

import numpy as np


def _as_finite_real(name: str, value: object) -> float:
    """域校验：有限实数（拒 bool/NaN/±inf/非数值型），返回 float。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite real number, got {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite real number, got {value!r}")
    return number


def gen_sweep(
    f0: float,
    f1: float,
    duration_s: float,
    repeats: int = 1,
    fs: float = 1.0,
    amplitude: float = 1.0,
    n_samples: int | None = None,
) -> np.ndarray:
    """线性扫频 IQ（相位连续）。

    单次扫频相位累积 phase[n] = 2π*(f0*t + 0.5*k*t²)，k=(f1-f0)/duration_s，
    t = n/fs；每次 repeats 重复相位重置为 0；恒包络 amplitude，dtype
    complex64。f0>f1 为下扫，同样允许。

    输出长度（R138 域三十一：六类生成器统一口径）：显式 n_samples（正
    Integral，bool 拒）直接定长——n_samples*repeats；未给时回落既有
    duration_s 口径 max(1, round(duration_s*fs))*repeats（任何 duration>0
    至少 1 样本/次——银行家舍入 duration_s*fs=0.5→0 的空输出已堵死，
    B7中#2）。两者都给 n_samples 优先（仅定长；扫频率 k=(f1-f0)/duration_s
    仍由 duration_s 定义——R138 接线注入 n_samples=round(duration_s×fs) 时
    与仅 duration_s 的旧行为逐点一致）。

    repeats 接受任意 Integral（np.int64 过，bool 仍拒，B7低#12）；
    amplitude 须 >0 且 ∈[1e-30, 1e30]（输出 complex64 表示域，B7中#4）。
    duration_s 须 >0（n_samples 定长时仍参与 k 计算，域校验不豁免）。
    """
    f0 = _as_finite_real("f0", f0)
    f1 = _as_finite_real("f1", f1)
    duration_s = _as_finite_real("duration_s", duration_s)
    if duration_s <= 0:
        raise ValueError(f"duration_s must be > 0, got {duration_s!r}")
    if isinstance(repeats, bool) or not isinstance(repeats, Integral) or repeats < 1:
        raise ValueError(f"repeats must be a positive int, got {repeats!r}")
    repeats_n = int(repeats)
    fs = _as_finite_real("fs", fs)
    if fs <= 0:
        raise ValueError(f"fs must be > 0, got {fs!r}")
    amplitude = _as_finite_real("amplitude", amplitude)
    if amplitude <= 0:
        raise ValueError(f"amplitude must be a finite real > 0, got {amplitude!r}")
    if not 1e-30 <= amplitude <= 1e30:
        raise ValueError(
            f"amplitude out of numeric range: require 1e-30 <= amplitude <= 1e30"
            f" (output complex64 domain: float32 overflow ~3.4e38 / underflow ~1.2e-38),"
            f" got {amplitude!r}"
        )

    # R138（域三十一）：显式 n_samples 定长（六类生成器统一口径）；未给回落
    # duration_s 旧口径（兼容既有调用零断）。两者都给 n_samples 优先。
    if n_samples is None:
        n_per = max(1, int(round(duration_s * fs)))  # B7中#2：duration>0 至少 1 样本
    else:
        if isinstance(n_samples, bool) or not isinstance(n_samples, Integral):
            raise ValueError(
                f"n_samples must be a positive int, got {n_samples!r}"
            )
        n_per = int(n_samples)
        if n_per < 1:
            raise ValueError(f"n_samples must be a positive int, got {n_samples!r}")
    t = np.arange(n_per, dtype=np.float64) / fs
    k = (f1 - f0) / duration_s
    phase = 2.0 * np.pi * (f0 * t + 0.5 * k * t * t)
    one_shot = amplitude * np.exp(1j * phase)
    return np.ascontiguousarray(np.tile(one_shot, repeats_n), dtype=np.complex64)
