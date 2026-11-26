"""帧间谱相关特征：相邻 STFT 帧功率谱皮尔逊相关的中位数（纯函数，R185）——重写规约与签名意图详见 fn_docs/responsibility.md。

R185（演进轮⑭）：在既有 131 维联合特征之后追加细刻度（块长 ≤64 样本@1 MHz）
帧间谱相关特征——对发射段 IQ 按不补零完整帧分帧、加周期 hann 窗并做全复 FFT
得到每帧功率谱，计算全部相邻帧功率谱的皮尔逊相关系数并取中位数。恒定包络单音
接近 1.0，宽带复高斯噪声显著更低（接近 0）。纯函数、确定性、不改输入。
"""
from __future__ import annotations

from numbers import Integral, Real

import numpy as np

__all__ = ["frame_spectral_correlation"]

#: STFT 窗长上下界（与 make_spectrogram 保持同口径）。
_MIN_NFFT = 8
_MAX_NFFT = 2 ** 16

#: R185 细刻度默认参数：块长 64 样本（≤64）、75% 重叠（hop=16）。
_DEFAULT_NFFT = 64
_DEFAULT_HOP = 16

#: 分块 STFT 批大小（O(1) 峰值内存，避免千万级样本构造完整帧索引矩阵触发 GB 级分配）。
_CHUNK_FRAMES = 16384

#: 可接受的 IQ 数组 dtype 类别（整数、浮点、复数；拒绝 bool/object/str 等）。
_COMPLEX_DTYPE_KINDS = frozenset("iufc")
#: (N, 2) 双列实矩阵允许的 dtype 类别（仅实数）。
_REAL_DTYPE_KINDS = frozenset("iuf")


def _hann(n: int) -> np.ndarray:
    """周期口径 hann 窗（纯 numpy 实现，与 make_spectrogram._hann 一致）。"""
    k = np.arange(n, dtype=np.float64)
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * k / float(n))


def _validate_int_param(value: object, name: str, *, min_val: int, max_val: int | None = None) -> int:
    """校验整型参数（拒绝 bool/float/str 等非整数与越界值），返回 Python int。"""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Integral):
        raise ValueError(f"{name} 须为整数，收到 {value!r}")
    ival = int(value)
    if ival < min_val or (max_val is not None and ival > max_val):
        bound = f"[{min_val}, {max_val}]" if max_val is not None else f">= {min_val}"
        raise ValueError(f"{name}={ival} 越界（要求 {bound}）")
    return ival


def _coerce_iq(iq: object) -> np.ndarray:
    """将 iq 规整为非空、有限的一维 complex128 ndarray（接受一维数值数组与 (N, 2) 实矩阵）。"""
    if iq is None or isinstance(iq, (str, bytes, dict, bool, np.bool_)):
        raise ValueError(f"iq 须为一维数值数组或 (N, 2) 实矩阵，收到 {type(iq).__name__}")

    if isinstance(iq, np.ndarray):
        if iq.ndim == 1:
            if iq.dtype.kind not in _COMPLEX_DTYPE_KINDS:
                raise ValueError(
                    f"iq 须为数值型数组（拒绝 bool/object/str），收到 dtype={iq.dtype}"
                )
            x = iq.astype(np.complex128)
        elif iq.ndim == 2 and iq.shape[1] == 2:
            if iq.dtype.kind not in _REAL_DTYPE_KINDS:
                raise ValueError(
                    f"iq 为 (N, 2) 实矩阵时须为实数类型，收到 dtype={iq.dtype}"
                )
            x = iq[:, 0].astype(np.float64) + 1j * iq[:, 1].astype(np.float64)
        else:
            raise ValueError(f"iq 须为一维数组或 (N, 2) 实矩阵，收到 shape={iq.shape}")
    elif isinstance(iq, (list, tuple)):
        if len(iq) == 0:
            raise ValueError("iq 不能为空")
        first = iq[0]
        if isinstance(first, (list, tuple)):
            # (N, 2) 二元组序列路径：逐元素验证，拒绝 bool 与非实数。
            pairs = []
            for elem in iq:
                if not isinstance(elem, (list, tuple)) or len(elem) != 2:
                    raise ValueError("iq 二维序列须全部为 (I, Q) 二元组")
                re_v, im_v = elem
                if (
                    isinstance(re_v, (bool, np.bool_))
                    or isinstance(im_v, (bool, np.bool_))
                    or not isinstance(re_v, Real)
                    or not isinstance(im_v, Real)
                ):
                    raise ValueError("iq (I, Q) 二元组元素须为实数（拒绝 bool/非数值）")
                pairs.append(complex(float(re_v), float(im_v)))
            x = np.asarray(pairs, dtype=np.complex128)
        else:
            vals = []
            for elem in iq:
                if isinstance(elem, (bool, np.bool_)):
                    raise ValueError("iq 不能包含 bool 元素")
                if isinstance(elem, (complex, np.complexfloating)):
                    vals.append(complex(elem))
                elif isinstance(elem, Real):
                    vals.append(complex(float(elem), 0.0))
                else:
                    raise ValueError(
                        f"iq 序列包含非数值元素（拒绝 str/object/嵌套结构）: {elem!r}"
                    )
            x = np.asarray(vals, dtype=np.complex128)
    else:
        raise ValueError(f"iq 须为一维数值数组或 (N, 2) 实矩阵，收到 {type(iq).__name__}")

    if x.size == 0:
        raise ValueError("iq 不能为空")
    if not bool(np.isfinite(x).all()):
        bad = ~np.isfinite(x)
        raise ValueError(
            f"iq 含非有限值（NaN/inf）：首个坏样本位置 {int(bad.argmax())}，"
            f"共 {int(bad.sum())}/{int(x.size)} 个样本非有限"
        )
    return x


def frame_spectral_correlation(
    iq: np.ndarray,
    nfft: int = _DEFAULT_NFFT,
    hop: int = _DEFAULT_HOP,
) -> float:
    """帧间谱相关特征：相邻 STFT 帧功率谱皮尔逊相关的中位数（纯函数，R185）（详见 fn_docs/responsibility.md）。

    输入: iq（一维复/实 IQ 序列或 (N, 2) 实矩阵）、nfft（STFT 窗长，正整数且 >= 8，
        默认 64）、hop（帧跳步长，正整数，默认 16） /
    输出: float，[-1.0, 1.0]——相邻完整 STFT 帧（周期 hann 窗 + 全复 FFT 功率谱）
        皮尔逊相关系数的中位数；若相邻两帧中任一帧去均值后范数为 0（如全零帧），
        对应相邻相关计为 0.0（不产生 NaN） /
    错误: iq 非法/空/含 NaN/inf，nfft/hop 非法，或完整帧数不足 2 → ValueError，
        消息点名出错参数或帧数不足。
    """
    nfft_i = _validate_int_param(nfft, "nfft", min_val=_MIN_NFFT, max_val=_MAX_NFFT)
    hop_i = _validate_int_param(hop, "hop", min_val=1)
    x = _coerce_iq(iq)

    n_samples = int(x.size)
    if n_samples < nfft_i + hop_i:
        n_frames = 0 if n_samples < nfft_i else 1 + (n_samples - nfft_i) // hop_i
        raise ValueError(
            f"iq 帧数不足 2：当前仅 {n_frames} 帧"
            f"（样本数 {n_samples} < nfft+hop={nfft_i + hop_i}）"
        )

    n_frames = 1 + (n_samples - nfft_i) // hop_i
    win = _hann(nfft_i)
    win_row = win[None, :]
    nfft_bins = np.arange(nfft_i, dtype=np.int64)[None, :]

    corrs = np.zeros(n_frames - 1, dtype=np.float64)
    prev_centered: np.ndarray | None = None
    prev_norm = 0.0

    for start_f in range(0, n_frames, _CHUNK_FRAMES):
        end_f = min(start_f + _CHUNK_FRAMES, n_frames)
        starts = np.arange(start_f, end_f, dtype=np.int64) * hop_i
        idx = starts[:, None] + nfft_bins
        # 复基带信号的单音可能落在负频率半轴，故使用全 nfft 点复 FFT 功率谱。
        spec = np.fft.fft(x[idx] * win_row, n=nfft_i, axis=1)
        power = spec.real ** 2 + spec.imag ** 2
        centered = power - power.mean(axis=1, keepdims=True)
        norms = np.linalg.norm(centered, axis=1)

        if prev_centered is not None:
            b_denom = float(prev_norm * norms[0])
            if b_denom > 0.0:
                corrs[start_f - 1] = float(
                    np.clip(float(np.dot(prev_centered, centered[0])) / b_denom, -1.0, 1.0)
                )

        if end_f - start_f >= 2:
            dots = np.sum(centered[:-1] * centered[1:], axis=1)
            denoms = norms[:-1] * norms[1:]
            valid = denoms > 0.0
            c_slice = corrs[start_f : end_f - 1]
            c_slice[valid] = np.clip(dots[valid] / denoms[valid], -1.0, 1.0)

        prev_centered = centered[-1]
        prev_norm = float(norms[-1])

    med = float(np.median(corrs))
    return float(np.clip(med, -1.0, 1.0))
