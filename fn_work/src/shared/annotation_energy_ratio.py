"""标注跨度的信号占比：录音按 1 毫秒块判"有信号"，数标注跨度内有信号块所占的比例（shared 纯函数，R188）——重写规约与签名意图详见 fn_docs/responsibility.md。

R188（演进轮⑭ 2026-11-25，B109）：录音标注窗内信号能量占比的唯一定义——生产路径
（write_sigmf_recording 回填标注时经 _backfill_annotation_spans 调用）与能量门复核脚本
（B111）共用，两处读数才是同一个数。R188 的验收线是"新录音逐条标注窗内信号占比
≥80%"；弱干扰档可能如实不过线，本函数不迎合。算法四步：
- 录音切成等长的 1 毫秒块（块长＝round(采样率 × 0.001) 个样本，至少 1 个）；末尾不足
  一块的残样本不参与——几个样本的碎块功率方差大，计入会被随机判成有信号；
- 每块取平均功率 |x|²（实数数组按 x²），float64 累计；
- 噪声底＝全录音各块功率的 10 分位（线性插值）；
- "有信号"的块＝块功率 > 噪声底 × 10^(6/10)，即高出噪声底 6 dB。
占比＝标注跨度 [sample_start, sample_start + sample_count) 与之相交的块里有信号块所占的
比例；跨度伸出录音末尾的部分不计（分母只数录音内的块）。本函数只读、确定性：不读
时钟、不改入参、不落盘。
"""
from __future__ import annotations

import math
from numbers import Real

import numpy as np

#: 块长：1 毫秒（秒）——round(采样率 × 本值) 个样本，至少 1 个。
_BLOCK_SECONDS = 0.001

#: 噪声底取全录音块功率的第几分位。
_NOISE_PERCENTILE = 10.0

#: 有信号门限：块功率须大于噪声底的多少倍（10^(6/10)，即高出 6 dB）。
_SIGNAL_POWER_FACTOR = 10 ** (6 / 10)

#: 分块处理的样本步长（约一百万个样本）：float64 中间量只占几十 MB，与录音长度无关。
_CHUNK_SAMPLES = 1 << 20

#: 可接受的 IQ dtype 类别：有符号／无符号整数、浮点、复数（bool、object、字符串等拒）。
_IQ_DTYPE_KINDS = frozenset("iufc")


def _finite_real(value: object, name: str, expect: str) -> float:
    """域校验：有限实数（bool 拒、须 int/float 等实数且有限），合格则归一成 float。"""
    ok = not isinstance(value, bool) and isinstance(value, Real)
    if ok:
        try:
            ok = math.isfinite(float(value))
        except OverflowError:
            # 超出 float 范围的超大 int 转 float 溢出：视作非有限，按参数名拒收（不裸抛 OverflowError）。
            ok = False
    if not ok:
        raise ValueError(f"{name} 须为有限实数（{expect}），收到 {value!r}")
    return float(value)


def _describe_iq(value: object) -> str:
    """iq 入参的简述（写进拒收消息）：非数组报类型名，数组报 dtype 与形状。"""
    if not isinstance(value, np.ndarray):
        return f"{type(value).__name__}"
    return f"dtype={value.dtype}, shape={value.shape}"


def annotation_energy_ratio(iq, sample_start: int, sample_count: int, sample_rate: float) -> float:
    """标注跨度的信号占比：录音按 1 毫秒块判"有信号"，数标注跨度内有信号块所占的比例（shared 纯函数，R188）（详见 fn_docs/responsibility.md）。

    输入: iq（整段录音的复数一维 ndarray；实数数组也收——功率按 x² 算）、sample_start
        （标注跨度的起点样本序号）、sample_count（标注跨度的样本数）、sample_rate（采样率，
        每秒样本数） /
    输出: float，0–1，不舍入——跨度与之相交的块里"有信号"块（块平均功率 > 全录音块功率
        10 分位 × 10^(6/10)）所占的比例；块长＝round(sample_rate × 0.001) 个样本（至少
        1），末尾不足一块的残样本不参与；跨度为空（sample_count 为 0）、与录音内的块没有
        交集（起点在录音末尾之后，或只落在残样本上，或录音不足一块）→ 0.0；全静音（噪声底
        为 0）没有块功率 > 0 → 0.0；跨度伸出录音末尾时只按录音内的块算 /
    错误: 入参不合格 → ValueError，消息点名参数——iq 不是一维非空的数值 ndarray
        （list、二维、空、bool／object／字符串数组等）、sample_start／sample_count 不是
        非负 int（bool、float、负数等拒）、sample_rate 不是正有限数（≤0、NaN、±inf、
        bool、非数值拒）。合法入参下不抛。
    """
    if (
        not isinstance(iq, np.ndarray)
        or iq.ndim != 1
        or iq.size == 0
        or iq.dtype.kind not in _IQ_DTYPE_KINDS
    ):
        raise ValueError(
            f"iq 须为一维非空的复数 ndarray（实数数组也收），收到 {_describe_iq(iq)}"
        )
    for name, value in (("sample_start", sample_start), ("sample_count", sample_count)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} 须为非负 int，收到 {value!r}")
    rate = _finite_real(sample_rate, "sample_rate", "采样率")
    if rate <= 0:
        raise ValueError(f"sample_rate 须为正数（每秒样本数），收到 {sample_rate!r}")

    block_len = max(1, round(rate * _BLOCK_SECONDS))
    recorded = (iq.size // block_len) * block_len  # 完整块覆盖的样本数（残样本不计）
    if sample_count == 0 or sample_start >= recorded:
        # 跨度为空，或与录音内的块没有交集（含录音不足一块）：没有可数的块。
        return 0.0
    # 与跨度 [sample_start, sample_start + sample_count) 相交的块：块 b 覆盖 [b×块长, (b+1)×块长)，
    # 相交即 b×块长 < 跨度终点 且 (b+1)×块长 > 跨度起点。终点先夹到录音末尾——伸出录音的
    # 部分不计。三个量都是 Python int，超大跨度也不会溢出。
    span_end = min(sample_start + sample_count, recorded)
    first_block = sample_start // block_len
    last_block = (span_end - 1) // block_len

    # 逐块平均功率：分块处理（每步约 _CHUNK_SAMPLES 个样本，边界对齐块），整段录音只留
    # 每块一个 float64——内存与录音长度无关。实数数组同样升成复数：虚部为 0，|x|²＝x²。
    n_blocks = recorded // block_len
    block_power = np.empty(n_blocks, dtype=np.float64)
    blocks_per_step = max(1, _CHUNK_SAMPLES // block_len)
    for begin in range(0, n_blocks, blocks_per_step):
        end = min(begin + blocks_per_step, n_blocks)
        values = iq[begin * block_len:end * block_len].astype(np.complex128)
        power = values.real ** 2 + values.imag ** 2
        block_power[begin:end] = power.reshape(end - begin, block_len).mean(axis=1)

    noise_floor = float(np.percentile(block_power, _NOISE_PERCENTILE, method="linear"))
    # 全静音（噪声底为 0）时门限也是 0：没有块功率 > 0，一块都不算有信号，占比自然是 0.0。
    is_signal = block_power > noise_floor * _SIGNAL_POWER_FACTOR
    n_span_blocks = last_block - first_block + 1
    return float(np.count_nonzero(is_signal[first_block:last_block + 1]) / n_span_blocks)
