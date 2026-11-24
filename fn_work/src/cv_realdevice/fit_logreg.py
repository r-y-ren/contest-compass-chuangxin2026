"""拟合多类逻辑回归参数（标准化、L2、固定初值；R187）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import numpy as np


def fit_logreg(X: np.ndarray, y: list[str], l2: float = 1.0) -> dict:
    """拟合多类逻辑回归参数（标准化、L2、固定初值；R187）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:fit_logreg")
