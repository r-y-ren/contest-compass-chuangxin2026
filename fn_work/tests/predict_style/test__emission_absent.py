"""_emission_absent 单测（域三十三 R141）——判据正负四面+层内契约：

①纯底噪（合成复高斯，env_cv≈Rayleigh 0.523 物理指纹+底噪能量级）→ True；
②含发射段（同底噪叠加 1% 强音调——B71 tone 条 1.1% 占比同构）→ False；
③强平稳信号（连续强带限噪声——env_cv 同为 Rayleigh 但能量信号级，副闸放行）
  → False（防 bandlimited_noise 误拒）；
④层内契约：缺键 KeyError 自然抛；n_samples<=0 ValueError。
标定锚=B71 三条实测（sweep 纯底噪 env_cv 0.601/pwr 4.32e-08；tone 1.473；
chirp 6.887——见 _emission_absent.py docstring 标定表）。"""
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
    """① 纯底噪（真机量级幅度 1e-4）→ 拒识（B71 sweep 条同构：0 发射块）。"""
    iq = _synth_noise(65536, 1e-4)
    assert _emission_absent(_feats(iq), iq.size) is True


def test_emission_present_returns_false():
    """② 底噪叠加 1% 强音调（发射段存在，占比与 B71 tone 条 1.1% 同构）→ 不拒。"""
    n = 65536
    iq = _synth_noise(n, 1e-4)
    on = slice(int(n * 0.99), n)  # 末 1% = 发射段
    tone = np.exp(1j * 2.0 * np.pi * 0.1 * np.arange(on.stop - on.start))
    iq[on] += tone.astype(np.complex128)
    assert _emission_absent(_feats(iq), iq.size) is False


def test_strong_flat_noise_returns_false():
    """③ 强平稳信号（连续强噪声，能量信号级）→ 不拒（bandlimited_noise 防误拒）。"""
    iq = _synth_noise(65536, 1.0)
    assert _emission_absent(_feats(iq), iq.size) is False


def test_missing_key_raises_keyerror():
    """④a 层内契约：缺键 KeyError 自然抛（先例沿 _rule_decision）。"""
    with pytest.raises(KeyError):
        _emission_absent({"env_cv": 0.5}, 100)


def test_nonpositive_n_samples_raises():
    """④b n_samples<=0 → ValueError（长度归一除子防御）。"""
    with pytest.raises(ValueError):
        _emission_absent({"env_cv": 0.5, "pwr_sum": 1.0}, 0)
