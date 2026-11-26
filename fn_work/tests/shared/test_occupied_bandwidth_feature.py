"""occupied_bandwidth_feature 单测（R185，演进轮⑭ B108）：

覆盖：
① 正常物理谱：单音窄谱、不同宽度的矩形谱、STFT 单音/宽带噪声平均功率谱对比；
② 边界条件：−10 dB 精确阈值界线（线性 & dB）、is_db 与线性同义一致性、
   one_sided=True/False、全零线性谱→0.0、全平正谱覆盖全 span、ratio>1.0 不截断；
③ 确定性与纯函数：重复调用逐位相等、只读输入可计算、不改入参；
④ 非法入参：psd / analysis_bw_hz / fs_hz 各类坏值按参数名抛 ValueError。
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from src.shared.occupied_bandwidth_feature import occupied_bandwidth_feature

_FS = 1_000_000.0
_BW = 500_000.0


def test_return_schema_and_three_arg_positional_call():
    """三参数位置调用返回恰含两键的 dict，值为有限非负 Python float。"""
    psd = np.array([0.0, 1.0, 10.0, 1.0, 0.0], dtype=np.float64)
    res = occupied_bandwidth_feature(psd, _BW, _FS)
    assert set(res.keys()) == {"occupied_khz", "occupied_ratio"}
    assert type(res["occupied_khz"]) is float
    assert type(res["occupied_ratio"]) is float
    assert math.isfinite(res["occupied_khz"]) and res["occupied_khz"] >= 0.0
    assert math.isfinite(res["occupied_ratio"]) and res["occupied_ratio"] >= 0.0


def test_single_bin_peak_and_flat_spectrum():
    """单根谱峰只计 1 个 bin；全平正谱占满单边/双边频谱宽度。"""
    n_bins = 500
    df_hz = (_FS / 2.0) / n_bins  # 1000 Hz

    spike = np.zeros(n_bins, dtype=np.float64)
    spike[100] = 5.0
    res_spike = occupied_bandwidth_feature(spike, _BW, _FS)
    assert math.isclose(res_spike["occupied_khz"], df_hz / 1000.0, rel_tol=1e-12)
    assert math.isclose(res_spike["occupied_ratio"], df_hz / _BW, rel_tol=1e-12)

    flat = np.full(n_bins, 2.5, dtype=np.float64)
    res_one_sided = occupied_bandwidth_feature(flat, _BW, _FS, one_sided=True)
    assert math.isclose(res_one_sided["occupied_khz"], 500.0, rel_tol=1e-12)
    assert math.isclose(res_one_sided["occupied_ratio"], 1.0, rel_tol=1e-12)

    res_two_sided = occupied_bandwidth_feature(flat, _FS, _FS, one_sided=False)
    assert math.isclose(res_two_sided["occupied_khz"], 1000.0, rel_tol=1e-12)
    assert math.isclose(res_two_sided["occupied_ratio"], 1.0, rel_tol=1e-12)


def test_wideband_exceeds_narrowband_on_stft_spectra():
    """物理波形验证：宽带复高斯噪声的平均功率谱占用带宽显著大于单音。"""
    nfft = 64
    rng = np.random.default_rng(123)
    t = np.arange(4096, dtype=np.float64) / _FS
    tone = np.exp(1j * 2.0 * np.pi * 125_000.0 * t)
    noise = rng.standard_normal(4096) + 1j * rng.standard_normal(4096)

    def _mean_psd(sig: np.ndarray) -> np.ndarray:
        frames = sig.reshape(-1, nfft)
        win = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(nfft) / float(nfft))
        power = np.abs(np.fft.fft(frames * win[None, :], axis=1)) ** 2.0
        return power.mean(axis=0)

    obw_tone = occupied_bandwidth_feature(_mean_psd(tone), _FS, _FS, one_sided=False)
    obw_noise = occupied_bandwidth_feature(_mean_psd(noise), _FS, _FS, one_sided=False)
    assert obw_noise["occupied_khz"] > obw_tone["occupied_khz"] * 5.0
    assert obw_noise["occupied_ratio"] > 0.7
    assert obw_tone["occupied_ratio"] < 0.15


def test_minus_10db_threshold_boundary_linear_and_db():
    """−10 dB 门限精确界线：线性 0.1×peak 计入、0.099×peak 排除；dB 谱 peak−10.0 计入、−10.01 排除。"""
    # 10 个 bin，one_sided=True 下 span=500 kHz → 每 bin 50 kHz
    psd_lin = np.array([10.0, 1.0, 0.99, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float64)
    res_lin = occupied_bandwidth_feature(psd_lin, _BW, _FS)
    # 10.0 与 1.0 共 2 个 bin 达标 → 2 * 50 kHz = 100 kHz
    assert math.isclose(res_lin["occupied_khz"], 100.0, rel_tol=1e-12)
    assert math.isclose(res_lin["occupied_ratio"], 0.2, rel_tol=1e-12)

    psd_db = np.array([-20.0, -30.0, -30.01, -80.0, -80.0, -80.0, -80.0, -80.0, -80.0, -80.0])
    res_db = occupied_bandwidth_feature(psd_db, _BW, _FS, is_db=True)
    assert math.isclose(res_db["occupied_khz"], 100.0, rel_tol=1e-12)
    assert math.isclose(res_db["occupied_ratio"], 0.2, rel_tol=1e-12)


def test_linear_and_db_equivalence_and_zero_psd():
    """线性谱与对应 dB 谱结果一致；全零线性谱返回 0.0；全平负 dB 谱覆盖全带宽。"""
    psd_lin = np.array([0.001, 0.2, 2.0, 0.5, 0.05, 0.001], dtype=np.float64)
    psd_db = 10.0 * np.log10(psd_lin)
    assert occupied_bandwidth_feature(psd_lin, _BW, _FS) == pytest.approx(
        occupied_bandwidth_feature(psd_db, _BW, _FS, is_db=True)
    )

    zero_res = occupied_bandwidth_feature(np.zeros(32), _BW, _FS)
    assert zero_res == {"occupied_khz": 0.0, "occupied_ratio": 0.0}

    flat_neg_db = np.full(16, -95.0, dtype=np.float64)
    res_neg = occupied_bandwidth_feature(flat_neg_db, _BW, _FS, is_db=True)
    assert math.isclose(res_neg["occupied_khz"], 500.0, rel_tol=1e-12)
    assert math.isclose(res_neg["occupied_ratio"], 1.0, rel_tol=1e-12)


def test_ratio_unclipped_when_span_exceeds_analysis_bw():
    """当占用带宽超过 analysis_bw_hz 时，occupied_ratio 如实大于 1.0 不截断。"""
    psd = np.ones(64, dtype=np.float64)
    res = occupied_bandwidth_feature(psd, analysis_bw_hz=200_000.0, fs_hz=1_000_000.0)
    assert math.isclose(res["occupied_khz"], 500.0, rel_tol=1e-12)
    assert math.isclose(res["occupied_ratio"], 2.5, rel_tol=1e-12)


def test_determinism_readonly_and_immutability():
    """确定性、支持整数/list/只读数组输入、不改输入数组。"""
    psd = np.array([1, 5, 10, 5, 1, 0, 0, 0], dtype=np.int64)
    psd.setflags(write=False)
    before = psd.copy()

    r1 = occupied_bandwidth_feature(psd, _BW, _FS)
    r2 = occupied_bandwidth_feature(psd, _BW, _FS)
    r3 = occupied_bandwidth_feature([1.0, 5.0, 10.0, 5.0, 1.0, 0.0, 0.0, 0.0], _BW, _FS)

    assert r1 == r2
    assert r1 == r3
    assert np.array_equal(psd, before)
    assert not psd.flags.writeable


@pytest.mark.parametrize(
    "bad_psd",
    [
        None,
        "1,2,3",
        1.0,
        np.array(1.0),
        np.zeros((2, 4)),
        np.zeros(0, dtype=np.float64),
        [],
        np.array([True, False, True]),
        [1.0, True],
        np.array([1.0 + 0j, 2.0 + 0j]),
        np.array(["1.0", "2.0"]),
        np.array([1.0, None], dtype=object),
        np.array([1.0, np.nan]),
        np.array([1.0, np.inf]),
        np.array([1.0, -np.inf]),
        np.array([1.0, -0.1]),  # 线性谱不允许负值
    ],
)
def test_invalid_psd_raises_value_error(bad_psd):
    """非法 psd 均抛 ValueError 且消息点名 psd。"""
    with pytest.raises(ValueError, match="psd"):
        occupied_bandwidth_feature(bad_psd, _BW, _FS)


@pytest.mark.parametrize("param_name", ["analysis_bw_hz", "fs_hz"])
@pytest.mark.parametrize(
    "bad_val",
    [
        0,
        0.0,
        -1000.0,
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        False,
        np.bool_(True),
        "500000",
        None,
        1 + 2j,
        10 ** 400,
    ],
)
def test_invalid_scalar_params_raise_value_error(param_name, bad_val):
    """非法 analysis_bw_hz / fs_hz 均抛 ValueError 且消息点名参数。"""
    psd = np.array([1.0, 2.0, 3.0])
    kwargs = {"analysis_bw_hz": _BW, "fs_hz": _FS}
    kwargs[param_name] = bad_val
    with pytest.raises(ValueError, match=param_name):
        occupied_bandwidth_feature(psd, kwargs["analysis_bw_hz"], kwargs["fs_hz"])
