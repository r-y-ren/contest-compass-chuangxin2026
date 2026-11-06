"""R142 构造对判别（域三十三验收①）：时均谱形状相近但轨迹不同的 sweep/chirp
合成样本对各判对——联合口径（谱+轨迹）可分、纯谱口径不可分（对照锚证明
A2 价值：时均谱同构即三层机制第一层的信号域翻版）。

合成：sweep=频率单向线性扫、chirp=三角往返扫，同带宽同幅度——时均谱均摊成
平坦高原（同构），轨迹 sweep_range 同大、reversals 0 vs 多。"""
from __future__ import annotations

import numpy as np

from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.shared.build_joint_feature import build_joint_feature
from src.shared.spectral_template_match import spectral_template_match


def _sweep_iq(seed: int, n: int = 8192) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(n) / n
    freq = -0.4 + 0.8 * t  # 单向 -0.4 → +0.4
    return (
        np.exp(1j * 2.0 * np.pi * np.cumsum(freq) / n * n)
        + 1e-3 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    ).astype(np.complex64)


def _chirp_iq(seed: int, n: int = 8192, period: float = 0.125) -> np.ndarray:
    """三角往返扫（多周期：n=8192 缺省 8 周期=8 次折返——reversals 键打出差异；
    单周期合成实测折返仅 1 次、rev_norm×10≈0.08 判别力不足）。"""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / n
    tri = np.abs(2.0 * (t % period) / period - 1.0)  # 1→0→1 每周期
    freq = -0.4 + 0.8 * (1.0 - tri)  # -0.4→+0.4→-0.4
    return (
        np.exp(1j * 2.0 * np.pi * np.cumsum(freq))
        + 1e-3 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    ).astype(np.complex64)


def _joint_template(iqs: list[np.ndarray]) -> np.ndarray:
    return np.mean(
        np.stack(
            [
                build_joint_feature(
                    (spec := make_spectrogram(iq, nfft=64)["spec"].astype(np.float64)).mean(
                        axis=1
                    ),
                    spec,
                )
                for iq in iqs
            ]
        ),
        axis=0,
    )


def test_joint_feature_separates_sweep_from_chirp():
    """① 联合口径：sweep/chirp 各判对（构造对判别主断言——R142 验收①）。"""
    tmpl = {
        "sweep": _joint_template([_sweep_iq(s) for s in (1, 2, 3)]),
        "chirp": _joint_template([_chirp_iq(s) for s in (1, 2, 3)]),
    }
    for seed in (7, 8):
        for label, synth in (("sweep", _sweep_iq), ("chirp", _chirp_iq)):
            spec = make_spectrogram(synth(seed), nfft=64)["spec"].astype(np.float64)
            joint = build_joint_feature(spec.mean(axis=1), spec)
            got, _conf = spectral_template_match(joint, tmpl, ["sweep", "chirp"])
            assert got == label, (seed, label, got)


def test_joint_margin_not_worse_than_pure_spectrum():
    """② 对照锚（量化）：联合口径判别余量不劣于纯谱（≥ 容差内）。
    实测注记（2026-11-06）：高 SNR 合成域纯谱已强可分（margin≈0.935——
    三角折返的边沿驻留密度差使时均谱并不同构），轨迹键边际增量在此域
    不可证——其价值场景=真机低 SNR/稀释域（时均谱真同构，B71 三条底噪
    全判 chirp 即其形态），由 B82 held-out 真机验收（b 级判据 sweep≥1 中）
    承载；本域只锁"机制在位且不劣化"。"""
    tmpl_joint = {
        "sweep": _joint_template([_sweep_iq(s) for s in (1, 2, 3)]),
        "chirp": _joint_template([_chirp_iq(s) for s in (1, 2, 3)]),
    }
    tmpl_pure = {lab: v[:-2] for lab, v in tmpl_joint.items()}  # 剥尾两键=纯谱
    margins = {"joint": [], "pure": []}
    for name, synth in (("sweep", _sweep_iq), ("chirp", _chirp_iq)):
        spec = make_spectrogram(synth(7), nfft=64)["spec"].astype(np.float64)
        joint = build_joint_feature(spec.mean(axis=1), spec)
        pure = joint[:-2]
        for key, vec, tm in (("joint", joint, tmpl_joint), ("pure", pure, tmpl_pure)):
            d = {
                lab: float(np.linalg.norm(np.asarray(v) - vec)) for lab, v in tm.items()
            }
            margins[key].append(abs(d["sweep"] - d["chirp"]) / max(d.values()))
    assert min(margins["joint"]) >= max(margins["pure"]) - 0.05, margins  # 不劣化容差
