"""占用带宽特征：发射段平均功率谱 −10 dB 占用带宽（kHz）与相对分析带宽占比（纯函数，R185）——重写规约与签名意图详见 fn_docs/responsibility.md。

R185（演进轮⑭）：在既有 131 维联合特征之后追加细刻度（块长 ≤64 样本@1 MHz）
占用带宽特征——统计发射段平均功率谱中不低于峰值 −10 dB 的频点数量，乘以单 bin
频率分辨率得占用带宽（kHz），并计算相对于分析带宽的占比。支持线性功率谱（默认）
与 dB 功率谱、单边正频率半轴（默认）与双边全带宽谱，纯函数、确定性、不改输入。
"""
from __future__ import annotations

import math
from numbers import Real

import numpy as np

__all__ = ["occupied_bandwidth_feature"]

#: −10 dB 门限对应的线性功率比（10^(-10/10)）。
_THRESHOLD_LINEAR_FACTOR = 0.1

#: dB 谱模式下的峰值回落门限（dB）。
_THRESHOLD_DB_DROP = 10.0

#: 可接受的实数 ndarray dtype 类别（有符号/无符号整数、浮点；拒收 bool/复数/object/字符串）。
_REAL_DTYPE_KINDS = frozenset("iuf")


def _positive_finite_real(value: object, name: str) -> float:
    """域校验：有限正实数（拒绝 bool/非实数/NaN/inf/≤0），合格则归一成 float。"""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise ValueError(f"{name} 须为有限正实数，收到 {value!r}")
    try:
        fval = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} 须为有限正实数，收到 {value!r}") from exc
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"{name} 须为有限正实数（> 0），收到 {value!r}")
    return fval


def _coerce_psd(psd: object, *, is_db: bool) -> np.ndarray:
    """将 psd 规整为非空一维有限 float64 数组；线性模式下要求全元素非负。"""
    if psd is None or isinstance(psd, (str, bytes, dict, bool, np.bool_)):
        raise ValueError(f"psd 须为非空一维实数数组，收到 {type(psd).__name__}")
    if isinstance(psd, (list, tuple)) and any(isinstance(v, (bool, np.bool_)) for v in psd):
        raise ValueError("psd 不能包含 bool 元素")

    arr = np.asarray(psd)
    if arr.ndim != 1:
        raise ValueError(f"psd 须为一维实数数组，收到 shape={arr.shape}")
    if arr.size == 0:
        raise ValueError("psd 不能为空数组")
    if arr.dtype.kind not in _REAL_DTYPE_KINDS:
        raise ValueError(
            f"psd 须为实数数值数组（拒绝 bool/complex/str/object），收到 dtype={arr.dtype}"
        )

    arr_f = arr.astype(np.float64)
    if not bool(np.isfinite(arr_f).all()):
        raise ValueError("psd 含非有限值（NaN/inf）")
    if not is_db and bool(np.any(arr_f < 0.0)):
        raise ValueError("psd 为线性功率谱（is_db=False）时元素须全为非负（>= 0.0）")
    return arr_f


def occupied_bandwidth_feature(
    psd: np.ndarray,
    analysis_bw_hz: float,
    fs_hz: float,
    *,
    is_db: bool = False,
    one_sided: bool = True,
) -> dict:
    """占用带宽特征：发射段平均功率谱 −10 dB 占用带宽（kHz）与相对占比（纯函数，R185）（详见 fn_docs/responsibility.md）。

    输入: psd（非空一维实数功率谱数组）、analysis_bw_hz（分析带宽，Hz，有限正实数）、
        fs_hz（采样率，Hz，有限正实数）、is_db（默认 False 线性功率谱；True 表示 dB 谱）、
        one_sided（默认 True 表示单边正频率半轴 fs/2；False 表示双边全带宽 fs） /
    输出: 恰含两键的 dict：``{"occupied_khz": float, "occupied_ratio": float}``。
        全零线性功率谱返回 ``{"occupied_khz": 0.0, "occupied_ratio": 0.0}``；
        ``occupied_ratio = occupied_hz / analysis_bw_hz`` 如实输出非负有限 float /
    错误: psd 非一维/空/含 bool/complex/str/object/NaN/inf 或线性谱含负值，或
        analysis_bw_hz / fs_hz 非有限正实数 → ValueError，消息点名出错参数。
    """
    arr = _coerce_psd(psd, is_db=bool(is_db))
    bw_hz = _positive_finite_real(analysis_bw_hz, "analysis_bw_hz")
    fs = _positive_finite_real(fs_hz, "fs_hz")

    span_hz = fs / 2.0 if one_sided else fs
    df_hz = span_hz / float(arr.size)

    peak = float(np.max(arr))
    if not is_db:
        if peak <= 0.0:
            return {"occupied_khz": 0.0, "occupied_ratio": 0.0}
        count = int(np.count_nonzero(arr >= peak * _THRESHOLD_LINEAR_FACTOR))
    else:
        count = int(np.count_nonzero(arr >= peak - _THRESHOLD_DB_DROP))

    occupied_hz = float(count) * df_hz
    return {
        "occupied_khz": float(occupied_hz / 1000.0),
        "occupied_ratio": float(occupied_hz / bw_hz),
    }
