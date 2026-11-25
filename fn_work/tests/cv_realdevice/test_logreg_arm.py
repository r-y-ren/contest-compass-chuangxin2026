"""logreg_arm 单测（R187，演进轮⑭ B106 波 A）：三类留出预测正确／单类训练集拒收／
留出特征维度不匹配透传拒收。

全部合成小数据（中心＋高斯噪声，种子固定），纯函数直测——不碰硬件、不读写在库
模型、不落盘。
"""
from __future__ import annotations

import numpy as np
import pytest

from src.cv_realdevice.logreg_arm import logreg_arm


def _three_class(n_per_class: int, sigma: float, seed: int):
    """三类线性可分：one-hot 中心×6＋高斯噪声→(X, y)。"""
    names = ["pulse", "tone", "chirp"]
    centers = {"chirp": [6.0, 0.0, 0.0], "pulse": [0.0, 6.0, 0.0], "tone": [0.0, 0.0, 6.0]}
    rng = np.random.default_rng(seed)
    y = names * n_per_class
    X = np.array([centers[t] + rng.normal(0.0, sigma, 3) for t in y])
    return X, y


def test_three_class_heldout_predictions_correct():
    """训练折每类 10 条、留出折每类 5 条（另一组噪声实现）→留出预测逐条正确；
    返回与 test_X 的行一一对应。"""
    train_X, train_y = _three_class(10, 0.3, 0)
    test_X, test_y = _three_class(5, 0.3, 99)
    pred = logreg_arm(train_X, train_y, test_X)
    assert pred == test_y
    assert all(isinstance(p, str) for p in pred)
    order = [14, 0, 7, 3, 11]
    assert logreg_arm(train_X, train_y, test_X[order]) == [test_y[i] for i in order]


def test_single_class_training_set_rejected():
    """训练集类别数不足 2→ValueError，消息点名类别数。"""
    with pytest.raises(ValueError, match="y 类别数须 ≥ 2"):
        logreg_arm(np.array([[0.0], [1.0]]), ["tone", "tone"], np.array([[0.5]]))


def test_feature_dimension_mismatch_propagates():
    """留出特征列数与训练特征不一致→ValueError（predict_logreg 的维度校验透传）。"""
    train_X = np.array([[0.0, 1.0], [1.0, 0.0], [0.0, 0.9], [1.1, 0.1]])
    with pytest.raises(ValueError, match=r"X 列数 1 与模型特征维 2 不一致"):
        logreg_arm(train_X, ["a", "b", "a", "b"], np.array([[0.5]]))
    with pytest.raises(ValueError, match="X 须为二维矩阵"):
        logreg_arm(train_X[:, 0], ["a", "b", "a", "b"], np.array([[0.5]]))
