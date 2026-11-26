"""frame_spectral_correlation 单测（R185，演进轮⑭ B108）：

覆盖：
① 物理直觉：恒定包络正/负频单音接近 1.0（>0.9），宽带复高斯噪声显著更低（<0.5）；
② 边界条件：恰好 2 帧合法、末尾不足整帧样本不参与补零、全零信号/混合静音帧返回有限值
   且不产生 NaN 或除零警告、多种合法 IQ 形态（复/实 ndarray、(N, 2) 实矩阵、list/tuple）；
③ 确定性与纯函数：同输入两次结果逐位相同、支持只读输入、不改输入数组；
④ 非法入参：iq / nfft / hop 坏值及帧数不足 2 均抛 ValueError 且消息点名对应问题。
"""
from __future__ import annotations

import math
import warnings

import numpy as np
import pytest

from src.shared.frame_spectral_correlation import frame_spectral_correlation

_FS = 1_000_000.0


def test_constant_envelope_tones_near_one_and_noise_much_lower():
    """正/负频恒定包络单音帧间谱相关接近 1.0；宽带复高斯噪声显著更低。"""
    t = np.arange(4096, dtype=np.float64) / _FS
    pos_tone = np.exp(1j * 2.0 * np.pi * 123_456.0 * t)
    neg_tone = np.exp(-1j * 2.0 * np.pi * 123_456.0 * t)

    rng = np.random.default_rng(7)
    noise_75 = rng.standard_normal(4096) + 1j * rng.standard_normal(4096)

    c_pos = frame_spectral_correlation(pos_tone, 64, 16)
    c_neg = frame_spectral_correlation(neg_tone, 64, 16)
    c_noise_overlap = frame_spectral_correlation(noise_75, 64, 16)
    c_noise_disjoint = frame_spectral_correlation(noise_75, 64, 64)

    assert type(c_pos) is float
    assert 0.9 < c_pos <= 1.0
    assert 0.9 < c_neg <= 1.0
    assert -1.0 <= c_noise_overlap < 0.5
    assert abs(c_noise_disjoint) < 0.25
    assert c_pos > c_noise_overlap + 0.3


def test_real_valued_iq_and_two_column_matrix_and_sequences():
    """支持实数一维数组、(N, 2) 实矩阵、list/tuple 标量及 (I, Q) 二元组序列。"""
    t = np.arange(512, dtype=np.float64) / _FS
    sig = np.exp(1j * 2.0 * np.pi * 80_000.0 * t)

    c_complex = frame_spectral_correlation(sig)  # 测试默认参数 (64, 16)
    mat_2col = np.column_stack([sig.real, sig.imag]).astype(np.float32)
    c_2col = frame_spectral_correlation(mat_2col, 64, 16)
    c_pairs = frame_spectral_correlation(
        [(float(z.real), float(z.imag)) for z in sig], 64, 16
    )
    c_list = frame_spectral_correlation(sig.tolist(), 64, 16)

    assert math.isclose(c_complex, c_list, rel_tol=1e-12)
    assert math.isclose(c_complex, c_pairs, rel_tol=1e-12)
    assert math.isclose(c_complex, c_2col, rel_tol=1e-5)

    real_tone = np.cos(2.0 * np.pi * 100_000.0 * t)
    c_real = frame_spectral_correlation(real_tone, 64, 16)
    assert 0.9 < c_real <= 1.0


def test_exact_two_frames_and_no_zero_padding_tail():
    """恰好 2 帧（nfft + hop 样本）合法；末尾不足整帧的残余样本不参与。"""
    rng = np.random.default_rng(19)
    nfft, hop = 32, 8
    base = rng.standard_normal(nfft + hop) + 1j * rng.standard_normal(nfft + hop)
    with_tail = np.concatenate([base, np.array([999.0 + 0j, -888.0 + 0j, 777.0 + 0j])])

    c_exact = frame_spectral_correlation(base, nfft, hop)
    c_tail = frame_spectral_correlation(with_tail, nfft, hop)
    assert -1.0 <= c_exact <= 1.0
    assert c_exact == c_tail


def test_zero_norm_frames_return_zero_without_nan_or_warning():
    """全零 IQ 及含零帧的混合 IQ 不产生 NaN 或 RuntimeWarning。"""
    zeros = np.zeros(256, dtype=np.complex128)
    t = np.arange(128, dtype=np.float64) / _FS
    tone = np.exp(1j * 2.0 * np.pi * 100_000.0 * t)
    mixed = np.concatenate([zeros, tone, zeros])

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        c_zero = frame_spectral_correlation(zeros, 64, 16)
        c_mixed = frame_spectral_correlation(mixed, 64, 16)

    assert c_zero == 0.0
    assert math.isfinite(c_mixed) and -1.0 <= c_mixed <= 1.0
    assert not caught


def test_determinism_readonly_and_immutability():
    """确定性（同输入两次结果逐位相同）、支持只读输入、不改入参。"""
    rng = np.random.default_rng(42)
    iq = (rng.standard_normal(512) + 1j * rng.standard_normal(512)).astype(np.complex64)
    iq.setflags(write=False)
    before = iq.copy()

    c1 = frame_spectral_correlation(iq, 64, 16)
    c2 = frame_spectral_correlation(iq, 64, 16)

    assert c1 == c2
    assert np.array_equal(iq, before)
    assert not iq.flags.writeable


@pytest.mark.parametrize(
    "bad_iq",
    [
        None,
        "iq_data",
        1.0 + 0j,
        True,
        np.array(1.0 + 0j),
        np.zeros(0, dtype=np.complex128),
        [],
        np.zeros((10, 3), dtype=np.float64),
        np.zeros((10, 2), dtype=np.complex128),
        np.zeros((2, 4, 2), dtype=np.float64),
        np.array([True, False] * 50),
        [1.0, True] * 50,
        [(1.0, True)] * 100,
        np.array(["1", "2"] * 50),
        np.array([1.0, None] * 50, dtype=object),
        np.concatenate([np.ones(100, dtype=np.complex128), np.array([np.nan + 0j])]),
        np.concatenate([np.ones(100, dtype=np.complex128), np.array([1.0 + 1j * np.inf])]),
    ],
)
def test_invalid_iq_raises_value_error(bad_iq):
    """非法 iq 均抛 ValueError 且消息点名 iq。"""
    with pytest.raises(ValueError, match="iq"):
        frame_spectral_correlation(bad_iq, 64, 16)


@pytest.mark.parametrize(
    "bad_nfft",
    [True, False, np.bool_(True), 64.0, "64", None, 0, -16, 7, 2 ** 16 + 1],
)
def test_invalid_nfft_raises_value_error(bad_nfft):
    """非法 nfft 抛 ValueError 且消息点名 nfft。"""
    iq = np.ones(256, dtype=np.complex128)
    with pytest.raises(ValueError, match="nfft"):
        frame_spectral_correlation(iq, bad_nfft, 16)


@pytest.mark.parametrize(
    "bad_hop",
    [True, False, np.bool_(False), 16.0, "16", None, 0, -4],
)
def test_invalid_hop_raises_value_error(bad_hop):
    """非法 hop 抛 ValueError 且消息点名 hop。"""
    iq = np.ones(256, dtype=np.complex128)
    with pytest.raises(ValueError, match="hop"):
        frame_spectral_correlation(iq, 64, bad_hop)


@pytest.mark.parametrize("length", [10, 64, 79])
def test_insufficient_frames_raises_value_error(length):
    """完整帧数不足 2（样本数 < nfft + hop）抛 ValueError 且消息点名帧数不足 2。"""
    iq = np.ones(length, dtype=np.complex128)
    with pytest.raises(ValueError, match="帧数不足 2"):
        frame_spectral_correlation(iq, 64, 16)
