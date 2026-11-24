"""帧间谱相关特征：相邻 STFT 帧功率谱皮尔逊相关的中位数（纯函数，R185）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import numpy as np


def frame_spectral_correlation(iq: np.ndarray, nfft: int, hop: int) -> float:
    """帧间谱相关特征：相邻 STFT 帧功率谱皮尔逊相关的中位数（纯函数，R185）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:frame_spectral_correlation")
