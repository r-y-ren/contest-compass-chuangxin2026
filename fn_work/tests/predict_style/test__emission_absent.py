"""_emission_absent 单测（域三十三 R141；判据 B81 批间门 C-1 改写后口径）：

①纯底噪（动态≈0+能量底噪级）→ True（拒识）；
②含发射段（块级动态过线）→ False——含 **B81 真实链路形态回归锁**（发射块仅
  比底噪强 8dB、占比 ~5%——C-1 误拒形态的防回归锚：env_cv 版判据对此误拒、
  块级动态版不拒）；
③强平稳信号（恒包络能量高）→ False（防 bandlimited_noise 误拒）；
④连续平稳弱信号（1e-8 tone）→ True（限界沿 R141 原口径）；
⑤层内契约：缺键 KeyError；空 iq ValueError。"""
from __future__ import annotations

import numpy as np
import pytest

from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.predict_style._emission_absent import _emission_absent
from src.predict_style.predict_style import _signal_features


def _feats(iq: np.ndarray) -> dict:
    spec = make_spectrogram(iq, nfft=256)["spec"].astype(np.float64)
    return _signal_features(iq, spec)


def _synth_noise(n: int, amp: float, seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return amp * (rng.standard_normal(n) + 1j * rng.standard_normal(n))


def test_pure_noise_floor_returns_true():
    """① 纯底噪（真机量级 1e-4；B71 sweep 存量同构）→ 拒识。"""
    iq = _synth_noise(65536 * 2, 1e-4)
    assert _emission_absent(iq, _feats(iq)) is True


def test_emission_present_b81_realistic_margin_returns_false():
    """② B81 真实链路形态（C-1 回归锁）：发射块仅 +8dB 于底噪、占比 ~5%
    （B81 实测 7.0–14.6dB/2–8.6% 形态）→ 不拒——env_cv 版对 30/30 此形态
    误拒（对抗 C-1 实锤），块级动态版分界。"""
    n = 65536 * 3
    iq = _synth_noise(n, 1e-4, seed=11)
    sig = 1e-4 * 10 ** (8 / 20)  # +8dB 于底噪
    rng = np.random.default_rng(12)
    on = slice(65536, 65536 * 2)  # 中间块 1/3 占比
    iq[on] = iq[on] + sig * np.exp(
        1j * 2.0 * np.pi * 0.1 * np.arange(65536)
    )
    assert _emission_absent(iq, _feats(iq)) is False


def test_strong_flat_signal_returns_false():
    """③ 强平稳信号（恒包络能量信号级）→ 不拒（bandlimited_noise 防误拒）。"""
    t = np.arange(65536)
    iq = 1.0 * np.exp(1j * 2.0 * np.pi * 0.1 * t)
    assert _emission_absent(iq.astype(np.complex128), _feats(iq)) is False


def test_weak_flat_signal_returns_true():
    """④ 连续平稳弱信号（1e-8 tone，能量低于副闸）→ 拒（限界沿 R141）。"""
    t = np.arange(4096)
    iq = 1e-8 * np.exp(1j * 2.0 * np.pi * 0.1 * t)
    assert _emission_absent(iq.astype(np.complex128), _feats(iq)) is True


def test_missing_key_raises_keyerror():
    with pytest.raises(KeyError):
        _emission_absent(np.ones(65536), {"env_cv": 0.5})


def test_empty_iq_raises_valueerror():
    with pytest.raises(ValueError):
        _emission_absent(np.zeros(0, dtype=np.complex128), {"pwr_sum": 1.0})
