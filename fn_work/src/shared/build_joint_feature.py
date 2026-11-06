"""联合特征向量构造纯函数——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

〔新增·演进轮⑨ 2026-11-06（R142）："训练=评测=部署"联合特征口径由此承载
（先例 spectral_template_match 同型上提）——dB 时间平均谱向量+轨迹标量按
固定次序拼接为单一向量，模板与待测同构拼接，下游欧氏距离自动兼顾两域
（谱形+轨迹）。时均谱 sweep↔chirp 同构的破解落点；设计先例=JSR-GFNet
双流融合的轻量同构（docs/前沿技术与实现方案补充.md §4.1）。〕
"""
from __future__ import annotations

import math

import numpy as np

from src.shared.build_track_scalars import build_track_scalars

__all__ = ["build_joint_feature"]

#: 轨迹段尺度因子（拼接向量单一真值之一）：sweep_range/reversals_norm 原域 [0,1]，
#: 乘 10 后与 dB 谱段典型类间距离（~10dB 量级）可比——轨迹项在"谱近平"时起
#: 仲裁作用（sweep vs chirp 时均谱同构、谱段距离≈0，轨迹段 3–7 的贡献成为
#: 判别主导），谱形悬殊时谱段主导（轨迹 0–10 不干扰几十 dB 的谱差）。
_TRACK_SCALE = 10.0


def build_joint_feature(profile: np.ndarray, spec: np.ndarray) -> np.ndarray:
    """dB 时间平均谱向量 + scope 谱矩阵 → 谱+轨迹联合特征向量（一维 float）。

    - profile：scope 口径 dB 时间平均谱一维向量（调用方算好——训练侧
      _scoped_profile/部署侧 _predict_one 既有门控骨架产物）；
    - spec：与 profile 同 scope 的 dB 谱矩阵（行=频率 bin、列=帧）——内部调
      shared build_track_scalars 出轨迹标量（不重复实现）；
    - 拼接次序（单一真值）：[谱段原值 dB … | sweep_range×10 | reversals/
      max(frames−1,1)×10]——向量长度=谱长+2；模板与待测同构拼接；
    - 错误：非数值/NaN/inf/一维谱向量空/谱矩阵形状非法 → ValueError（沿
      shared/_numeric_vector 同域——有限值逐元素拒收；谱形状校验经
      build_track_scalars 透传）。
    """
    prof = np.asarray(profile, dtype=np.float64).reshape(-1)
    if prof.size == 0:
        raise ValueError("profile 谱向量不能为空")
    if not bool(np.isfinite(prof).all()):
        raise ValueError("profile 含非有限值（NaN/inf 拒收）")
    track = build_track_scalars(spec)
    frames = max(int(np.asarray(spec).shape[1]) - 1, 1)
    reversals_norm = float(track["reversals"]) / frames
    tail = np.array(
        [float(track["sweep_range"]) * _TRACK_SCALE, reversals_norm * _TRACK_SCALE],
        dtype=np.float64,
    )
    joint = np.concatenate([prof, tail])
    if not all(math.isfinite(float(v)) for v in tail):  # 防御：NaN 轨迹不入向量
        raise ValueError("轨迹标量非有限值")
    return joint
