"""build_track_scalars 单测（域三十三 R142）——构造对判别+口径锁+形状拒：

①单向扫谱（峰 bin 随帧线性走）→ sweep_range 大、reversals=0；
②折返扫谱（三角走）→ reversals≥2；
③口径锁：与 _signal_features 产物两键逐值相等（上提零改写锚）；
④形状拒：非二维/空 → ValueError。"""
from __future__ import annotations

import numpy as np
import pytest

from src.predict_style.predict_style import _signal_features
from src.shared.build_track_scalars import build_track_scalars


def _sweep_spec(nbins: int = 64, frames: int = 32) -> np.ndarray:
    """单向扫：帧 f 的峰在 bin f mod nbins 线性走（行=bin 列=帧）。"""
    spec = np.zeros((nbins, frames))
    for f in range(frames):
        spec[(2 * f) % nbins, f] = 10.0
    return spec


def _chirp_spec(nbins: int = 64, frames: int = 32) -> np.ndarray:
    """折返扫：三角波走位（frames 帧走两周期=≥2 次折返）。"""
    spec = np.zeros((nbins, frames))
    half = frames // 4  # 每半周期帧数（单程时长）
    for f in range(frames):
        phase = (f % (2 * half)) / half  # ∈[0,2)
        tri = (1.0 - abs(1.0 - phase)) * (nbins - 1)  # 三角 0→顶→0
        spec[int(tri), f] = 10.0
    return spec


def test_unidirectional_sweep_large_range_zero_reversals():
    out = build_track_scalars(_sweep_spec())
    assert out["sweep_range"] > 0.5
    assert out["reversals"] == 0


def test_triangle_chirp_has_reversals():
    out = build_track_scalars(_chirp_spec())
    assert out["reversals"] >= 2
    assert out["sweep_range"] > 0.5


def test_value_equivalence_with_signal_features():
    """上提零改写锚：随机谱上两实现两键逐值相等。"""
    rng = np.random.default_rng(7)
    spec = rng.standard_normal((129, 40))
    feats = _signal_features(
        rng.standard_normal(40 * 256) + 1j * rng.standard_normal(40 * 256), spec
    )
    out = build_track_scalars(spec)
    assert out["sweep_range"] == feats["sweep_range"]
    assert out["reversals"] == feats["reversals"]


def test_shape_rejection():
    with pytest.raises(ValueError):
        build_track_scalars(np.zeros(10))  # 一维
    with pytest.raises(ValueError):
        build_track_scalars(np.zeros((0, 0)))  # 空
