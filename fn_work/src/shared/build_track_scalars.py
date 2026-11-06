"""谱图时频轨迹统计纯计算——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

〔新增·演进轮⑨ 2026-11-06（R142）：自 predict_style._signal_features 现体内
逐帧峰轨迹段（peak_bins→sweep_range/reversals）上提 shared——规则路特征与
联合特征向量同源消费一份轨迹口径，防两套计算漂移。〕
"""
from __future__ import annotations

import numpy as np

__all__ = ["build_track_scalars"]


def build_track_scalars(spec: np.ndarray) -> dict:
    """dB 谱矩阵（行=频率 bin、列=帧）→ 轨迹标量 dict（sweep_range/reversals）。

    - 轨迹口径逐行沿 _signal_features 现实现原文（B47 上提零改写）：逐帧
      argmax 峰 bin 序列 peak_bins → sweep_range=(max−min)/axis（axis=max
      (freq_bins−1,1) 内部派生——bin i 折合位置 i/(freq_bins−1)、末
      bin=Nyquist=1.0，值域 [0,1]）；相邻帧峰移 diffs 滤亚 bin 抖动
      （|diffs|>0.5）后 reversals=符号翻转计数（折返次数；不足两个有效
      位移时为 0）；
    - 纯函数：不改输入；键名与 _signal_features 产物键一致（下游 13 键
      契约不增删改）；
    - 错误：非二维/空谱 → ValueError（沿 _signal_features 既有域）。
    """
    arr = np.asarray(spec)
    if arr.ndim != 2 or arr.size == 0:
        raise ValueError(
            f"spec 须为非空二维谱矩阵（行=频率 bin、列=帧），实际: shape={arr.shape}"
        )
    freq_bins = int(arr.shape[0])
    axis = max(freq_bins - 1, 1)  # bin i 折合位置 i/(freq_bins-1)：末 bin=Nyquist=1.0
    peak_bins = np.argmax(arr, axis=0).astype(np.float64)  # 逐帧谱峰 bin
    sweep_range = float(peak_bins.max() - peak_bins.min()) / axis
    diffs = np.diff(peak_bins)
    moving = diffs[np.abs(diffs) > 0.5]  # 滤除亚 bin 抖动
    reversals = int((np.diff(np.sign(moving)) != 0).sum()) if moving.size >= 2 else 0
    return {"sweep_range": sweep_range, "reversals": reversals}
