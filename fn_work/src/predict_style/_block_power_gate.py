"""块功率门：分块对数功率、分位底噪、滞回开合的通断掩码与动态范围（纯函数，R184）——重写规约与签名意图详见 fn_docs/responsibility.md（域四十二 predict_style 改造承载块）。

门控与门限只在本模块实现一处（R184：训练＝评测＝部署同源）——识别侧
predict_style._signal_features 与训练侧 train_classifier._scoped_profile（经
_signal_features）消费同一函数、同一组常量。初值＝R184 原文（开=底噪+4 dB、关=
底噪+2 dB、底噪=块对数功率 10 分位、块长 256 样本）；**不为任何具体录音调参**——
校准由主会话在存量 41 条真机录音上回放后决定，改下方模块常量即三处同时生效。
"""
from __future__ import annotations

from numbers import Real
from typing import Any

import numpy as np

__all__ = ["_block_power_gate"]

#: R184 初值（校准落点——改这里即训练＝评测＝部署同源生效）。
#: 块长（样本）：按块算平均功率的最小粒度。
GATE_BLOCK_SIZE = 256
#: 开／关门限相对底噪的增量（dB）：开 > 关即滞回带宽（两门限之间保持原状态）。
GATE_OPEN_DB = 4.0
GATE_CLOSE_DB = 2.0
#: 底噪分位：块对数功率的 floor_quantile 分位即底噪 floor_db。
GATE_FLOOR_QUANTILE = 0.10

#: 动态范围的两端分位（B107 41 条真机回放校准 0.90→0.99：6 档真机录音活跃段占比约 7–11%，
#: 90 分位落在底噪平台使 sweep 6/6 与部分 tone/bln 误判 contiguous，改取 99 分位−10 分位；
#: 滞回开/关门限保持 R184 原值 +4/+2 dB 与底噪 10 分位）——与底噪分位各自独立。
RANGE_LOW_QUANTILE = 0.10
RANGE_HIGH_QUANTILE = 0.99

#: 零功率块（power == 0 / block_db == -inf）计入分位时的代换偏移（dB）：
#: 最小有限块对数功率 − 30 dB（R184 修订口径——让段间为精确零的合成信号也可出门限）。
ZERO_BLOCK_OFFSET_DB = 30.0

#: 一维数值数组的 dtype 种类（整数/无符号/浮点/复数——bool/对象/字符串不收）。
_NUMERIC_KINDS = "iufc"


def _positive_int(name: str, value: Any) -> int:
    """正整数校验（bool 不算 int；numpy 整数按 int 收）：非正或非整 → ValueError。"""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} 须为正整数，收到 {value!r}")
    if int(value) <= 0:
        raise ValueError(f"{name} 须为正整数，收到 {value!r}")
    return int(value)


def _finite_real(name: str, value: Any) -> float:
    """有限实数校验（bool 不算数）：非实数或非有限（NaN/±inf）→ ValueError。"""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise ValueError(f"{name} 须为有限实数，收到 {value!r}")
    number = float(value)
    if not np.isfinite(number):
        raise ValueError(f"{name} 须为有限实数，收到 {value!r}")
    return number


def _hysteresis_scan(block_db: np.ndarray, open_level: float, close_level: float) -> np.ndarray:
    """滞回扫描：初始关；功率 ≥ 开门限→开；已开时功率 < 关门限→关；两门限之间
    保持原状态。向量化口径——"开事件"(≥开) 与"关事件"(<关) 互斥（开 > 关），两类
    事件合起来即全部状态翻转点，其余块沿用最近一次事件后的状态：searchsorted 右
    插定位每个块之前（含自身）最近的事件、取其状态；首个事件之前恒关。与逐块
    顺序扫描逐位同构（单测以朴素循环为参照锁定）。"""
    turn_on = block_db >= open_level
    events = np.flatnonzero(turn_on | (block_db < close_level))
    if events.size == 0:
        return np.zeros(block_db.size, dtype=bool)
    # 右插：last = 每个块之前（含自身）的事件个数 − 1 = 最近事件的下标；−1 = 尚无事件
    last = np.searchsorted(events, np.arange(block_db.size), side="right") - 1
    return np.where(last >= 0, turn_on[events][np.maximum(last, 0)], False).astype(bool)


def _block_power_gate(
    iq: np.ndarray,
    block_size: int = GATE_BLOCK_SIZE,
    open_db: float = GATE_OPEN_DB,
    close_db: float = GATE_CLOSE_DB,
    floor_quantile: float = GATE_FLOOR_QUANTILE,
) -> dict:
    """块功率门：IQ 分块平均功率 → 对数功率 → 分位底噪 → 滞回扫描 → 通断掩码。

    输入:
        iq: 一维复数（或可转复数的实数）样本数组——ndarray/list/tuple 均可
            （(N,2) 实矩阵不在此收：调用方先经 predict_style._to_complex128
            规整为复数列；本函数只收一维）。
        block_size: 块长（正整数样本数，缺省 256——R184 原文）。
        open_db/close_db: 开／关门限相对底噪的增量（dB，有限实数，open_db >
            close_db）。
        floor_quantile: 底噪分位（(0,1) 开区间）。
        四个参数的缺省值取自模块常量（GATE_BLOCK_SIZE 等）；识别/训练入口
        _signal_features 在调用时显式传入同一组常量（运行时读取——改常量或
        monkeypatch 模块属性即三处同源生效）。

    输出（恰五键）:
        'mask': 块级布尔掩码（numpy 一维 bool，每块开／关；不足一块的尾巴并入
            最后一块）；
        'floor_db': 底噪＝块对数功率的 floor_quantile 分位；
        'open_db'/'close_db': 实际门限的绝对电平（底噪＋增量）；
        'dynamic_range_db': 块对数功率的 90 分位 − 10 分位（供判 contiguous）。

    口径:
        - 块对数功率＝10·log10(块平均功率)；零功率块（``power == 0``／``block_db ==
          -inf``）按「最小有限块对数功率 − 30 dB」（``finite.min() - 30.0``）计入
          底噪（``floor_db``）与动态范围（``dynamic_range_db``）分位，且零功率块的
          掩码恒关（``False``；滞回扫描以原始 ``block_db`` 进，``-inf`` 低于一切
          有限门限并重置滞回状态）。
        - 全零 IQ（无有限功率块）：mask 全关、floor/open/close 均为 −inf、
          dynamic_range_db 记 0.0（无起伏可言；主链上先被 no_signal 拒识）。
        - 非有限样本（NaN/inf）：块功率无定义 → ValueError（主链上
          make_spectrogram 已先拒为 bad_iq）。

    错误:
        ValueError —— 空 IQ；block_size 非正整数；open_db/close_db/floor_quantile
            非有限数、open_db ≤ close_db、floor_quantile 不在 (0,1)；iq 非一维或
            不可规整；含 NaN/inf 样本。
        TypeError —— iq 不是数组形态（str/bytes/dict/set/None）或 dtype 非数值
            （bool/对象/字符串）。

    纯函数、确定性：同输入两次调用返回值逐位相同（无随机性、无全局状态）。
    """
    if isinstance(iq, (str, bytes, dict, set, frozenset)) or iq is None:
        raise TypeError(f"iq 须为一维数值数组，收到 {type(iq).__name__}")
    try:
        arr = np.asarray(iq)
    except ValueError as exc:  # 不可规整（如参差嵌套 list）
        raise ValueError(f"iq 不可规整为一维数值数组: {exc}") from exc
    if arr.dtype.kind not in _NUMERIC_KINDS:
        raise TypeError(
            f"iq 须为数值（整数/浮点/复数）样本数组，收到 dtype={arr.dtype!r}"
        )
    if arr.ndim != 1:
        raise ValueError(f"iq 须为一维数组，收到 ndim={arr.ndim} shape={arr.shape}")
    if arr.size == 0:
        raise ValueError("iq 为空数组（无样本可分块）")
    block = _positive_int("block_size", block_size)
    open_delta = _finite_real("open_db", open_db)
    close_delta = _finite_real("close_db", close_db)
    quantile = _finite_real("floor_quantile", floor_quantile)
    if open_delta <= close_delta:
        raise ValueError(
            f"open_db 须大于 close_db（滞回：开 > 关），收到 open_db={open_db!r} "
            f"close_db={close_db!r}"
        )
    if not 0.0 < quantile < 1.0:
        raise ValueError(f"floor_quantile 须在 (0,1) 开区间内，收到 {floor_quantile!r}")
    values = arr.astype(np.complex128)
    if not bool(np.all(np.isfinite(values))):
        raise ValueError("iq 含非有限样本（NaN/inf）——块功率无定义")

    n = int(values.size)
    n_blocks = -(-n // block)  # ceil：不足一块的尾巴并入最后一块
    full = n // block
    power = np.empty(n_blocks, dtype=np.float64)
    if full:
        head = np.abs(values[: full * block].reshape(full, block))
        power[:full] = (head * head).mean(axis=1)
    if n % block:
        tail = np.abs(values[full * block :])
        power[full] = float((tail * tail).mean())

    with np.errstate(divide="ignore"):
        block_db = 10.0 * np.log10(power)
    finite_mask = np.isfinite(block_db)
    finite = block_db[finite_mask]
    if finite.size == 0:
        # 全零 IQ：无有限功率块——门限无定义，如实回 −inf，掩码全关。
        return {
            "mask": np.zeros(n_blocks, dtype=bool),
            "floor_db": -np.inf,
            "open_db": -np.inf,
            "close_db": -np.inf,
            "dynamic_range_db": 0.0,
        }
    quantile_db = np.where(finite_mask, block_db, float(finite.min()) - ZERO_BLOCK_OFFSET_DB)
    floor_level = float(np.quantile(quantile_db, quantile))
    mask = _hysteresis_scan(block_db, floor_level + open_delta, floor_level + close_delta) & finite_mask
    return {
        "mask": mask,
        "floor_db": floor_level,
        "open_db": floor_level + open_delta,
        "close_db": floor_level + close_delta,
        "dynamic_range_db": float(
            np.quantile(quantile_db, RANGE_HIGH_QUANTILE) - np.quantile(quantile_db, RANGE_LOW_QUANTILE)
        ),
    }
