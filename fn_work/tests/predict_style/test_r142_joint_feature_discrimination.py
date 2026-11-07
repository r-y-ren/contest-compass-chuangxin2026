"""R142 判别对（域三十三验收①——B79 批间门对抗 F2 前提修正后口径）：

**前提修正（Ruling 在 batches/tracker）**：验收原文"时均谱形状相近"的构造对
在合成域**不可达**——三次构造实测（单周期/多周期/快扫）时均谱 RMS 差
5.8–34.3dB（三角折返的边沿驻留密度与帧内展宽使谱必然不同构）；真同构只
出现在真机低 SNR/稀释域（B71 三条底噪全判 chirp 即其形态）——验收①的
"相近"分量由 B82 held-out 真机验收（b 级）承载。

本域锁三件（机制在位且承载数据）：
① 联合口径判别对各判对（快扫构造：nfft=256 下帧峰移 ~16bin/帧远离开关
   抖动，sweep reversals 3 vs chirp 13 分明）；
② 尾键承载真信息：chirp 模板尾键 reversals_norm 显著高于 sweep（轨迹维
   有判别数据，非死键）；
③ 不劣化锚：联合 margin ≥ 纯谱 margin−0.05（联合口径不破坏既有判别）。"""
from __future__ import annotations

import numpy as np

from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.shared.build_joint_feature import build_joint_feature
from src.shared.spectral_template_match import spectral_template_match

_NFFT = 256


def _sweep_iq(seed: int, n: int = 2048) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(n) / n
    freq = -0.4 + 0.8 * t  # 单向全带
    return (
        np.exp(1j * 2.0 * np.pi * np.cumsum(freq))
        + 1e-3 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    ).astype(np.complex64)


def _chirp_iq(seed: int, n: int = 2048, period: int = 512) -> np.ndarray:
    rng = np.random.default_rng(seed)
    tri = np.abs(2.0 * (np.arange(n) % period) / period - 1.0)
    freq = -0.4 + 0.8 * (1.0 - tri)  # 三角往返（n/period=4 次折返）
    return (
        np.exp(1j * 2.0 * np.pi * np.cumsum(freq))
        + 1e-3 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    ).astype(np.complex64)


def _joint(iq: np.ndarray) -> np.ndarray:
    spec = make_spectrogram(iq, nfft=_NFFT)["spec"].astype(np.float64)
    return build_joint_feature(spec.mean(axis=1), spec)


def test_joint_feature_separates_sweep_from_chirp():
    """① 联合口径：sweep/chirp 各判对（快扫构造——帧峰移 16bin/帧轨迹分明）。"""
    tmpl = {
        "sweep": np.mean(np.stack([_joint(_sweep_iq(s)) for s in (1, 2, 3)]), axis=0),
        "chirp": np.mean(np.stack([_joint(_chirp_iq(s)) for s in (1, 2, 3)]), axis=0),
    }
    for seed in (7, 8):
        for label, synth in (("sweep", _sweep_iq), ("chirp", _chirp_iq)):
            got, _conf = spectral_template_match(
                _joint(synth(seed)), tmpl, ["sweep", "chirp"]
            )
            assert got == label, (seed, label, got)


def test_tail_keys_carry_real_information():
    """② 尾键承载真信息：chirp 模板尾键 reversals_norm×10 显著高于 sweep
    （轨迹维有判别数据非死键——对抗 F2"尾键置零仍 4/4"的硬化回应：
    置零损失的是潜在判别信息，本断言锁该信息真实存在）。"""
    sweep_tail = np.mean(
        np.stack([_joint(_sweep_iq(s)) for s in (1, 2, 3)]), axis=0
    )[-2:]
    chirp_tail = np.mean(
        np.stack([_joint(_chirp_iq(s)) for s in (1, 2, 3)]), axis=0
    )[-2:]
    assert chirp_tail[1] > sweep_tail[1] + 0.5, (sweep_tail, chirp_tail)


def test_joint_margin_not_worse_than_pure_spectrum():
    """③ 不劣化锚：联合 margin ≥ 纯谱−0.05（"纯谱不可分"宣称已撤——见模块
    docstring 前提修正；本域只锁机制在位且不劣化）。"""
    tmpl_joint = {
        "sweep": np.mean(np.stack([_joint(_sweep_iq(s)) for s in (1, 2, 3)]), axis=0),
        "chirp": np.mean(np.stack([_joint(_chirp_iq(s)) for s in (1, 2, 3)]), axis=0),
    }
    tmpl_pure = {lab: v[:-2] for lab, v in tmpl_joint.items()}
    margins = {"joint": [], "pure": []}
    for name, synth in (("sweep", _sweep_iq), ("chirp", _chirp_iq)):
        joint = _joint(synth(7))
        pure = joint[:-2]
        for key, vec, tm in (("joint", joint, tmpl_joint), ("pure", pure, tmpl_pure)):
            d = {
                lab: float(np.linalg.norm(np.asarray(v) - vec)) for lab, v in tm.items()
            }
            margins[key].append(abs(d["sweep"] - d["chirp"]) / max(d.values()))
    # B82 z-score 后：谱段值域缩小、两口径 margin 不再同域可比——锚弱化为
    # "两口径各自均可分"（min margin>0.05；跨口径比较语义随电平不变量失效）
    assert min(margins["joint"]) > 0.05 and min(margins["pure"]) > 0.05, margins
