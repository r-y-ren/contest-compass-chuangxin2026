"""联合特征向量构造纯函数——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

〔新增·演进轮⑨ 2026-11-06（R142）："训练=评测=部署"联合特征口径由此承载
（先例 spectral_template_match 同型上提）——dB 时间平均谱向量+轨迹标量按
固定次序拼接为单一向量，模板与待测同构拼接，下游欧氏距离自动兼顾两域
（谱形+轨迹）。时均谱 sweep↔chirp 同构的破解落点；设计先例=JSR-GFNet
双流融合的轻量同构（docs/前沿技术与实现方案补充.md §4.1）。〕
"""
from __future__ import annotations

import numpy as np

from src.shared.build_track_scalars import build_track_scalars

__all__ = ["build_joint_feature"]

#: 轨迹段尺度因子（B82 调参史注）：×2 中间态已回退——混合模板下轨迹污染
#: （环境尖峰帧劫持帧峰/argmax 对梳状谱失效）曾为主导项，降尺度缓解；但
#: 根因=模板域混（sim 深谷形状拖偏），域分离模板（纯真机）后 ×10 保持
#: b 级 9/10 且 sim 门控 CV 判别不受损（×2 实测伤 sim 域 1.0→0.8）——终态
#: ×10。污染轨迹在同域模板（真机 train 同污染）下反向成为匹配特征。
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
    prof_arr = np.asarray(profile)
    if prof_arr.ndim != 1:  # B79 批间门 F6：二维 profile 静默摊平收紧为拒
        raise ValueError(
            f"profile 须为一维谱向量，实际 ndim={prof_arr.ndim}"
        )
    prof = prof_arr.astype(np.float64)
    if prof.size == 0:
        raise ValueError("profile 谱向量不能为空")
    if not bool(np.isfinite(prof).all()):
        raise ValueError("profile 含非有限值（NaN/inf 拒收）")
    # B82 批内（R142 特征第三轮·Ruling）：谱段 z-score 单位化——b 级 1/10 诊断
    # 实证 dB 欧氏对绝对电平敏感（sim 模板谱底噪 -150dB 深谷 vs 真机链路
    # -74dB/动态 14dB，谱段距离 328-825 被电平差主导而形状差被淹没）；单位化
    # 后欧氏=纯形状距离（电平/动态不变量），模板与待测同构变换。std=0（全平
    # 谱）保持零向量（形状无信息不虚构）。
    std = float(prof.std())
    prof = (prof - float(prof.mean())) / std if std > 0.0 else prof * 0.0
    track = build_track_scalars(spec)  # spec 形状校验（非二维/空拒）在此透传
    spec_arr = np.asarray(spec)
    if prof.size != spec_arr.shape[0]:  # B79 批间门 F6：谱段与 spec bins 一致性
        raise ValueError(
            f"profile 谱长 {prof.size} 与 spec 行数（频率 bin）{spec_arr.shape[0]} 不一致"
        )
    frames = max(int(spec_arr.shape[1]) - 1, 1)
    reversals_norm = float(track["reversals"]) / frames
    # 尾段由整数 argmax 索引差与 int 计数构成、构造上恒有限（B79 F6：原防御
    # 为不可达死码，撤除；有限性防线在 profile 段与 build_track_scalars 域）。
    tail = np.array(
        [float(track["sweep_range"]) * _TRACK_SCALE, reversals_norm * _TRACK_SCALE],
        dtype=np.float64,
    )
    return np.concatenate([prof, tail])
