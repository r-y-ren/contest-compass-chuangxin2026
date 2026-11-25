"""annotation_energy_ratio 单测（R188，演进轮⑭ B109）：噪声里的强信号按块计比例／全覆盖与全噪声／跨度
越过录音末尾只数录音内的块／跨度在录音外、为空、全静音→0.0／噪声底是 10 分位而非中位数／有信号门限
是高出噪声底 6 dB／块长随采样率走且至少 1 个样本／末尾残样本不参与／实数数组也收／确定、不改入参／
分块处理不影响读数／各类非法入参按参数名拒收。

纯函数直测，数据全部合成：复高斯噪声取固定种子（块长 1000 样本时噪声块功率的相对起伏约 3%，
离 6 dB 门限极远——噪声块不会被误判，块对齐的用例读数恰是有信号块数除以跨度块数）；
需要精确块功率的用例用"整块同一个样本值"的合成录音。不碰硬件、不落盘。
"""
from __future__ import annotations

import math
import re

import numpy as np
import pytest

from src.shared.annotation_energy_ratio import annotation_energy_ratio

#: 基准采样率 1e6（每毫秒 1000 样本＝一块）；录音 100 块＝100000 样本＝100 毫秒。
_FS = 1e6
_BLOCK = 1000
_N_BLOCKS = 100

#: 强信号幅度：噪声每样本平均功率约 2（实虚部各单位方差），均方根幅度 √2；幅度取它的 100 倍
#: 即高出 40 dB，块功率高出 40 dB。
_STRONG = 100.0 * 2 ** 0.5

#: 非法入参清单：(出错参数, 坏值)。基准入参合法，只把点名的参数换成坏值。
_BAD_VALUES = [
    # iq：非数组、二维、空、bool／object／字符串数组。
    (
        "iq",
        (
            [[1j, 2j]],
            None,
            "noise",
            np.zeros((4, 10), dtype=np.complex64),
            np.zeros(0, dtype=np.complex64),
            np.array([True, False, True]),
            np.array([1j, None, 2j], dtype=object),
            np.array(["a", "b", "c"]),
        ),
    ),
    # sample_start／sample_count：负数、bool、float、str、None。
    ("sample_start", (-1, True, 1000.0, "1000", None)),
    ("sample_count", (-1, False, 5000.0, "5000", None)),
    # sample_rate：≤0、NaN／±inf、bool、非数值。
    ("sample_rate", (0, -1e6, float("nan"), float("inf"), float("-inf"), True, "1e6", None)),
]


def _tag(value: object) -> str:
    """坏值压成用例 id 里的短标记（repr 只留字母数字，超长截断）。"""
    text = re.sub(r"[^A-Za-z0-9]+", "-", repr(value)).strip("-")[:24]
    return text or "empty"


def _bad_params() -> list:
    """把 _BAD_VALUES 展开成参数行：每行一个坏值。"""
    rows = []
    for name, values in _BAD_VALUES:
        for value in values:
            rows.append(pytest.param(name, value, id=f"{len(rows):02d}-{name}-{_tag(value)}"))
    return rows


def _noise(n_blocks: int = _N_BLOCKS, seed: int = 11) -> np.ndarray:
    """复高斯噪声录音（complex64，实虚部各单位方差）：n_blocks 块 × 1000 样本。"""
    rng = np.random.default_rng(seed)
    n = n_blocks * _BLOCK
    return (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64)


def _flat_blocks(level_powers, block: int = _BLOCK) -> np.ndarray:
    """逐块等模的合成录音：块 b 的每个样本都是 √(level_powers[b])，块功率恰为给定值。"""
    pieces = [np.full(block, math.sqrt(power) + 0j, dtype=np.complex128) for power in level_powers]
    return np.concatenate(pieces)


def _ratio(iq, sample_start: int, sample_count: int, sample_rate: float = _FS) -> float:
    """按签名直呼，缺省采样率取基准值。"""
    return annotation_energy_ratio(iq, sample_start, sample_count, sample_rate)


def test_strong_signal_on_sixty_percent_of_span():
    """噪声里一段强信号（幅度高 40 dB）占跨度的 60%：块 [10, 40) 有信号、跨度取块
    [10, 60) → 占比 ≈0.6（块对齐，读数恰是 30/50）。"""
    iq = _noise()
    iq[10 * _BLOCK:40 * _BLOCK] = _STRONG

    ratio = _ratio(iq, 10 * _BLOCK, 50 * _BLOCK)

    assert abs(ratio - 0.6) <= 0.05
    assert ratio == 30 / 50


def test_span_fully_covered_by_signal_is_one():
    """跨度内每块都有信号 → 1.0（float，0–1）。"""
    iq = _noise()
    iq[10 * _BLOCK:60 * _BLOCK] = _STRONG

    ratio = _ratio(iq, 10 * _BLOCK, 50 * _BLOCK)

    assert isinstance(ratio, float)
    assert ratio == 1.0


def test_span_of_pure_noise_is_zero():
    """跨度内全是噪声 → 0.0（噪声块功率离 6 dB 门限极远，一块都不会被判有信号）。"""
    iq = _noise()

    assert _ratio(iq, 20 * _BLOCK, 50 * _BLOCK) == 0.0
    assert _ratio(iq, 0, iq.size) == 0.0


def test_span_crossing_recording_end_counts_only_recorded_blocks():
    """跨度越过录音末尾：分母只数录音内的块——信号占末尾 10 块、跨度 [90000, 120000)
    → 1.0；信号只占末尾 5 块 → 5/10＝0.5（不是 5/30）。"""
    iq = _noise()
    iq[90 * _BLOCK:100 * _BLOCK] = _STRONG
    assert _ratio(iq, 90 * _BLOCK, 30 * _BLOCK) == 1.0

    iq = _noise()
    iq[95 * _BLOCK:100 * _BLOCK] = _STRONG
    assert _ratio(iq, 90 * _BLOCK, 30 * _BLOCK) == 0.5


def test_span_entirely_outside_recording_is_zero():
    """跨度完全在录音之外（起点恰在末尾、更靠后）→ 0.0。"""
    iq = _noise()
    iq[80 * _BLOCK:100 * _BLOCK] = _STRONG

    assert _ratio(iq, 100 * _BLOCK, 5 * _BLOCK) == 0.0
    assert _ratio(iq, 250 * _BLOCK, 5 * _BLOCK) == 0.0


def test_empty_span_is_zero():
    """sample_count 为 0 → 0.0（即使起点落在信号区里）。"""
    iq = _noise()
    iq[10 * _BLOCK:60 * _BLOCK] = _STRONG

    assert _ratio(iq, 20 * _BLOCK, 0) == 0.0


def test_all_silent_recording_is_zero():
    """全零录音：噪声底为 0，没有块功率 > 0 → 0.0（不会因门限为 0 把静音判成信号）。"""
    iq = np.zeros(_N_BLOCKS * _BLOCK, dtype=np.complex64)

    assert _ratio(iq, 0, iq.size) == 0.0
    assert _ratio(iq, 30 * _BLOCK, 10 * _BLOCK) == 0.0


def test_noise_floor_is_tenth_percentile_not_median():
    """噪声底取 10 分位：信号占多数时（60 块功率 16、40 块功率 1）中位数落在信号上、
    10 分位仍在噪声上——门限 10^(6/10)＜16，信号块照判，占比 1.0。"""
    iq = _flat_blocks([1.0] * 40 + [16.0] * 60)

    assert _ratio(iq, 40 * _BLOCK, 60 * _BLOCK) == 1.0


@pytest.mark.parametrize(
    "level_power, expected",
    [(3.9, 0.0), (4.1, 1.0)],
    ids=["below_6dB_5.9dB_not_counted", "above_6dB_6.1dB_counted"],
)
def test_signal_gate_is_six_db_above_noise_floor(level_power, expected):
    """有信号门限＝高出噪声底 6 dB：90 块功率 1（噪声底 1.0）、10 块功率 3.9（5.9 dB）
    不算有信号；功率 4.1（6.1 dB）算。"""
    iq = _flat_blocks([1.0] * 90 + [level_power] * 10)

    assert _ratio(iq, 90 * _BLOCK, 10 * _BLOCK) == expected


def test_block_length_follows_sample_rate():
    """块长＝采样率 × 0.001 个样本：同一段录音（10000 样本，样本 [2000, 4000) 有信号）、
    同一跨度 [1950, 4050)——fs=1e5（块 100）相交块 19..40 共 22 块、20 块有信号 → 20/22；
    fs=1e6（块 1000）相交块 1..4 共 4 块、2 块有信号 → 0.5。"""
    iq = _noise(n_blocks=10)
    iq[2000:4000] = _STRONG

    assert _ratio(iq, 1950, 2100, 1e5) == 20 / 22
    assert _ratio(iq, 1950, 2100, 1e6) == 0.5


def test_block_length_is_at_least_one_sample():
    """采样率 100（0.1 样本/毫秒）→ 块长至少 1：每个样本一块，10 块里 8 块功率 1、2 块
    功率 16 → 噪声底 1.0、门限 10^(6/10)，后两块判有信号。"""
    iq = np.array([1 + 0j] * 8 + [4 + 0j] * 2, dtype=np.complex128)

    assert _ratio(iq, 8, 2, 100) == 1.0
    assert _ratio(iq, 0, 8, 100) == 0.0


def test_trailing_partial_block_is_not_counted():
    """末尾不足一块的残样本不参与：fs=1e5、录音 10550 样本＝105 整块＋50 残样本；块 104
    有信号、残样本是噪声——跨度 [10450, 10550) 只相交块 104 → 1.0；跨度只落在残样本上
    [10500, 10550) → 0.0。"""
    iq = _noise(n_blocks=11)[:10550]
    iq[10400:10500] = _STRONG

    assert _ratio(iq, 10450, 100, 1e5) == 1.0
    assert _ratio(iq, 10500, 50, 1e5) == 0.0


def test_recording_shorter_than_one_block_is_zero():
    """录音不足一块（fs=1e6 下 500 样本）→ 没有可数的块，0.0（不抛）。"""
    assert _ratio(_noise()[:500], 0, 500) == 0.0


@pytest.mark.parametrize(
    "iq",
    [
        np.array([1.0] * 90_000 + [2.0] * 10_000, dtype=np.float64),
        np.array([1.0] * 90_000 + [2.0] * 10_000, dtype=np.float32),
        np.array([1] * 90_000 + [2] * 10_000, dtype=np.int64),
    ],
    ids=["float64", "float32", "int64"],
)
def test_real_valued_recording_accepted_with_power_x_squared(iq):
    """实数数组也收，功率按 x²：90 块功率 1、10 块功率 4 → 噪声底 1.0、门限 10^(6/10)≈3.98，
    后 10 块判有信号。"""
    assert _ratio(iq, 90 * _BLOCK, 10 * _BLOCK) == 1.0


def test_read_only_recording_accepted():
    """只读数组（memmap 只读模式的形态）照常计算。"""
    iq = _noise()
    iq[10 * _BLOCK:60 * _BLOCK] = _STRONG
    iq.setflags(write=False)

    assert _ratio(iq, 10 * _BLOCK, 50 * _BLOCK) == 1.0


def test_ratio_is_deterministic():
    """确定性：同一录音反复调用、换一份内容相同的拷贝、中间夹一次别的调用，读数全同。"""
    iq = _noise()
    iq[25 * _BLOCK:55 * _BLOCK] = _STRONG

    first = _ratio(iq, 20 * _BLOCK, 50 * _BLOCK)
    _ratio(_noise(seed=99), 0, 40 * _BLOCK)
    second = _ratio(iq, 20 * _BLOCK, 50 * _BLOCK)
    third = _ratio(iq.copy(), 20 * _BLOCK, 50 * _BLOCK)

    assert first == 30 / 50
    assert second == first
    assert third == first


def test_input_recording_not_modified():
    """不改入参：调用后样本逐位相同，可写标志不变。"""
    iq = _noise()
    iq[10 * _BLOCK:40 * _BLOCK] = _STRONG
    before = iq.copy()

    _ratio(iq, 10 * _BLOCK, 50 * _BLOCK)

    assert np.array_equal(iq, before)
    assert iq.flags.writeable


def test_recording_longer_than_processing_step():
    """录音长过分块处理步长（2500 块＝2.5M 样本，跨步长边界 1024 块）：信号占块
    [1000, 2000)、跨度取块 [900, 2100) → 1000/1200＝5/6，读数与分块无关。"""
    iq = _noise(n_blocks=2500)
    iq[1000 * _BLOCK:2000 * _BLOCK] = _STRONG

    assert _ratio(iq, 900 * _BLOCK, 1200 * _BLOCK) == 1000 / 1200


@pytest.mark.parametrize("name, value", _bad_params())
def test_invalid_input_rejected_naming_parameter(name, value):
    """各类非法入参 → ValueError，消息点名出错的参数。"""
    iq = _noise(n_blocks=4)
    iq[1 * _BLOCK:2 * _BLOCK] = _STRONG
    kwargs = {"iq": iq, "sample_start": 500, "sample_count": 1500, "sample_rate": _FS}
    kwargs[name] = value

    with pytest.raises(ValueError, match=name):
        annotation_energy_ratio(
            kwargs["iq"], kwargs["sample_start"], kwargs["sample_count"], kwargs["sample_rate"]
        )
