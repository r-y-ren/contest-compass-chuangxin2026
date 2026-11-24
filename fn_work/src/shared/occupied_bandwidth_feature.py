"""占用带宽特征：发射段平均功率谱 −10 dB 占用带宽（kHz）与相对占比（纯函数，R185）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import numpy as np


def occupied_bandwidth_feature(psd: np.ndarray, analysis_bw_hz: float, fs_hz: float) -> dict:
    """占用带宽特征：发射段平均功率谱 −10 dB 占用带宽（kHz）与相对占比（纯函数，R185）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:occupied_bandwidth_feature")
