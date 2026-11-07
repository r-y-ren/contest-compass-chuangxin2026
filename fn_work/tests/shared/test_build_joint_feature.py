"""build_joint_feature 单测（域三十三 R142）——拼接次序+尺度+有限拒+长度+形状透传：

①拼接次序：尾两键=sweep_range×10 与 reversals_norm×10（谱段原值在前）；
②尺度：构造谱使 sweep_range=1.0、单帧谱 reversals=0 → 尾段 [10.0, 0.0]；
③NaN/inf profile → ValueError；空 profile → ValueError；
④长度=谱长+2；谱形状非法经 build_track_scalars ValueError 透传。"""
from __future__ import annotations

import numpy as np
import pytest

from src.shared.build_joint_feature import build_joint_feature


def test_concat_order_and_scale():
    """谱峰从 bin0 扫到 bin 末（sweep_range=1.0）单帧（reversals=0）→ 尾段 [10,0]。"""
    nbins = 64
    spec = np.zeros((nbins, 1))
    spec[0, 0] = 5.0
    spec[-1, 0] = 3.0  # 单帧两峰取 argmax=bin0，但 min/max 峰位由帧序定——改用两帧
    # 两帧：帧 0 峰在 bin0、帧 1 峰在 bin 末 → sweep_range=1.0、无折返
    spec = np.zeros((nbins, 2))
    spec[0, 0] = 5.0
    spec[nbins - 1, 1] = 5.0
    profile = np.full(nbins, -80.0)
    joint = build_joint_feature(profile, spec)
    assert joint.size == nbins + 2
    # B82 z-score 语义：常数谱 std=0 → 零谱段（形状无信息不虚构）
    assert np.allclose(joint[:nbins], 0.0)
    assert joint[-2] == pytest.approx(10.0)  # sweep_range=1.0 ×10（×2 调参已回退——域分离后无必要）
    assert joint[-1] == pytest.approx(0.0)  # reversals=0


def test_nan_profile_rejected():
    spec = np.zeros((8, 2))
    with pytest.raises(ValueError):
        build_joint_feature(np.array([0.0, np.nan, 1.0]), spec)


def test_inf_profile_rejected():
    spec = np.zeros((8, 2))
    with pytest.raises(ValueError):
        build_joint_feature(np.array([0.0, np.inf, 1.0]), spec)


def test_empty_profile_rejected():
    with pytest.raises(ValueError):
        build_joint_feature(np.zeros(0), np.zeros((8, 2)))


def test_bad_spec_shape_passthrough():
    """谱形状非法经 build_track_scalars ValueError 透传。"""
    with pytest.raises(ValueError):
        build_joint_feature(np.zeros(8), np.zeros(8))


def test_spectrum_segment_zscore_normalized():
    """B82 Ruling：谱段 z-score 单位化——电平/动态不变量（b 级域差距修复）。
    同形状不同电平的两谱（+40dB 平移）→ 谱段逐位相同；形状不同→距离非零。"""
    spec = np.zeros((64, 2))
    spec[0, 0] = 5.0
    spec[63, 1] = 5.0
    p1 = np.full(64, -80.0); p1[0] = -60.0
    p2 = np.full(64, -40.0); p2[0] = -20.0  # p1 +40dB 平移
    j1 = build_joint_feature(p1, spec); j2 = build_joint_feature(p2, spec)
    assert np.allclose(j1[:-2], j2[:-2])  # 平移（电平）不变量
    # 动态不变量（B82 对抗 I-3 补——封 min-max 变异：同形状动态×2 拉伸谱段
    # 逐位同；min-max 归一化无此不变量会被本断言抓红）
    p3 = p1 + (p1 - p1.mean()) * 1.0  # 同形状动态加倍（span×2）
    j3 = build_joint_feature(p3, spec)
    assert np.allclose(j1[:-2], j3[:-2])  # 尺度（动态）不变量
    p3 = np.full(64, -80.0); p3[32] = -60.0  # 不同形状（峰在 bin32）
    j3 = build_joint_feature(p3, spec)
    assert float(np.linalg.norm(j1[:-2] - j3[:-2])) > 0.1  # 形状可分
