"""联合特征向量构造纯函数——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

〔新增·演进轮⑨ 2026-11-06（R142）："训练=评测=部署"联合特征口径由此承载
（先例 spectral_template_match 同型上提）——dB 时间平均谱向量+轨迹标量按
固定次序拼接为单一向量，模板与待测同构拼接，下游欧氏距离自动兼顾两域
（谱形+轨迹）。时均谱 sweep↔chirp 同构的破解落点；设计先例=JSR-GFNet
双流融合的轻量同构（docs/前沿技术与实现方案补充.md §4.1）。〕
"""
from __future__ import annotations

import numpy as np

__all__ = ["build_joint_feature"]


def build_joint_feature(profile: np.ndarray, spec: np.ndarray) -> np.ndarray:
    """dB 时间平均谱向量 + scope 谱矩阵 → 谱+轨迹联合特征向量（一维 float）。

    - profile：scope 口径 dB 时间平均谱一维向量（调用方算好——训练侧
      _scoped_profile/部署侧 _predict_one 既有门控骨架产物）；
    - spec：与 profile 同 scope 的 dB 谱矩阵（行=频率 bin、列=帧）——内部调
      shared build_track_scalars 出轨迹标量（不重复计算）；
    - 拼接次序+轨迹段归一化域（标量→无量纲，归一化常量）为本函数单一
      真值——模板与待测同构拼接；向量长度=谱长+轨迹键数（联合模板维度）；
    - 错误：非数值/NaN/inf/形状非法 → ValueError（沿 shared/_numeric_vector
      同域——有限值逐元素拒收）。
    """
    raise NotImplementedError("unimplemented:fn:build_joint_feature")
