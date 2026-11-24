"""逻辑回归对照臂：特征标准化加 L2 的多类逻辑回归，在同一折划分上训练并预测留出特征（R187）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import numpy as np


def logreg_arm(train_X: np.ndarray, train_y: list[str], test_X: np.ndarray, l2: float = 1.0) -> list[str]:
    """逻辑回归对照臂：特征标准化加 L2 的多类逻辑回归，在同一折划分上训练并预测留出特征（R187）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:logreg_arm")
