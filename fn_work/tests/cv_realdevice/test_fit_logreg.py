"""fit_logreg 单测（R187，演进轮⑭ B106 波 A）：线性可分三类训练集全对／尺度悬殊两列标准化
生效／l2 越大权重范数越小／两次拟合逐位相同／零方差列不崩／非法入参拒收。

全部合成小数据（中心＋高斯噪声，种子固定），纯函数直测——不碰硬件、不读写在库模型、
不落盘。"训练集全对"由 W／b／mean／std 手算得分判定，不经 predict_logreg（它的用例在
test_predict_logreg.py）。
"""
from __future__ import annotations

import numpy as np
import pytest

from src.cv_realdevice.fit_logreg import fit_logreg


def _argmax_labels(model: dict, X: np.ndarray) -> list[str]:
    """按 model 的口径手算：列标准化→线性得分→逐行取最大→查类序。"""
    scores = ((X - model["mean"]) / model["std"]) @ model["W"].T + model["b"]
    return [model["classes"][int(k)] for k in np.argmax(scores, axis=1)]


def _three_class(n_per_class: int = 12, sigma: float = 0.3, seed: int = 0):
    """三类线性可分：one-hot 中心×6＋高斯噪声→(X, y)。

    行序按 pulse／tone／chirp 轮转，与类序（字典序 chirp／pulse／tone）不同——
    classes 须取 sorted(set(y)) 而不是行序首现。"""
    names = ["pulse", "tone", "chirp"]
    centers = {"chirp": [6.0, 0.0, 0.0], "pulse": [0.0, 6.0, 0.0], "tone": [0.0, 0.0, 6.0]}
    rng = np.random.default_rng(seed)
    y = names * n_per_class
    X = np.array([centers[t] + rng.normal(0.0, sigma, 3) for t in y])
    return X, y


def _overlapping_two_class(seed: int = 11):
    """两类有重叠（不可分）：第二列是带噪声的类指示→权重范数有有限最优。"""
    rng = np.random.default_rng(seed)
    y = ["A", "B"] * 20
    X = np.stack(
        [
            rng.normal(0.0, 1.0, 40),
            np.array([1.0 if t == "A" else -1.0 for t in y]) + rng.normal(0.0, 2.0, 40),
        ],
        axis=1,
    )
    return X, y


def test_three_class_separable_fits_training_set():
    """线性可分三类：训练集全对；返回恰五键，classes＝sorted(set(y))，形状自洽。"""
    X, y = _three_class()
    model = fit_logreg(X, y)
    assert set(model) == {"W", "b", "mean", "std", "classes"}
    assert model["classes"] == sorted(set(y)) == ["chirp", "pulse", "tone"]
    assert model["W"].shape == (3, 3) and model["b"].shape == (3,)
    assert model["mean"].shape == (3,) and model["std"].shape == (3,)
    assert all(model[key].dtype == np.float64 for key in ("W", "b", "mean", "std"))
    assert _argmax_labels(model, X) == y


def test_standardization_survives_wildly_different_column_scales():
    """尺度悬殊的两列：列 0 是与类别无关的噪声（尺度 1e6）、列 1 是类指示（尺度
    1e-3）——判别信号只在小尺度列。标准化后两列同量级→仍可分；mean／std 即逐列
    均值与总体标准差。"""
    rng = np.random.default_rng(7)
    y = ["bandlimited_noise", "partial_band"] * 15
    X = np.stack(
        [
            rng.normal(5.0e5, 1.0e5, len(y)),
            [1.0e-3 if t == "partial_band" else -1.0e-3 for t in y],
        ],
        axis=1,
    )
    model = fit_logreg(X, y)
    assert np.allclose(model["mean"], X.mean(axis=0))
    assert np.allclose(model["std"], X.std(axis=0))
    assert _argmax_labels(model, X) == y


def test_larger_l2_gives_smaller_weight_norm():
    """l2 越大权重范数越小（0.1＞1.0＞10.0，严格单调）。"""
    X, y = _overlapping_two_class()
    norms = [
        float(np.linalg.norm(fit_logreg(X, y, l2=l2)["W"]))
        for l2 in (0.1, 1.0, 10.0)
    ]
    assert norms[0] > norms[1] > norms[2]


def test_fit_is_deterministic_bitwise():
    """固定全零初值＋确定性求解器：同输入两次拟合，W／b／mean／std 逐位相同。"""
    X, y = _three_class()
    first, second = fit_logreg(X, y), fit_logreg(X, y)
    for key in ("W", "b", "mean", "std"):
        assert first[key].tobytes() == second[key].tobytes()
    assert first["classes"] == second["classes"]


def test_zero_std_column_is_recorded_as_one_and_does_not_crash():
    """常数列（标准差为 0）：std 该列记 1.0（不除零）、mean 记常数本身；拟合不崩、
    参数全有限、训练集仍全对。"""
    X, y = _three_class()
    X = np.hstack([X, np.full((len(y), 1), 7.0)])
    model = fit_logreg(X, y)
    assert model["mean"][-1] == 7.0 and model["std"][-1] == 1.0
    assert np.isfinite(model["W"]).all() and np.isfinite(model["b"]).all()
    assert _argmax_labels(model, X) == y


_X, _Y = _three_class(n_per_class=4)
_X_NAN = _X.copy()
_X_NAN[2, 1] = np.nan
_X_INF = _X.copy()
_X_INF[5, 0] = np.inf


@pytest.mark.parametrize(
    "kwargs, match",
    [
        # 行数与 len(y) 不一致。
        ({"X": _X[:4], "y": _Y}, r"X 行数 4 与 y 长度 12 不一致"),
        # 单类。
        ({"X": _X, "y": ["tone"] * 12}, "y 类别数须 ≥ 2"),
        # NaN／inf。
        ({"X": _X_NAN, "y": _Y}, "X 含 NaN／inf"),
        ({"X": _X_INF, "y": _Y}, "X 含 NaN／inf"),
        # 一维 X。
        ({"X": _X[0], "y": _Y}, r"X 须为二维矩阵.*ndim=1"),
        # 零列、非数值（字符串形式的数字、None、object 数组都不做静默解析）、复数。
        ({"X": np.zeros((12, 0)), "y": _Y}, "X 特征维度不能为 0"),
        ({"X": _X.astype(str), "y": _Y}, "X 须为实数数值矩阵"),
        ({"X": _X.astype(complex), "y": _Y}, "复数"),
        (
            {
                "X": np.array([[v, None] for v in _X[:, 0]], dtype=object),
                "y": _Y,
            },
            "X 须为实数数值矩阵",
        ),
        # y 非标签序列。
        ({"X": _X, "y": "tone"}, "y 须为标签序列"),
        ({"X": _X, "y": list(range(12))}, "y 的标签须全为 str"),
        # l2 非法。
        ({"X": _X, "y": _Y, "l2": -1.0}, "l2 须为非负有限实数"),
        ({"X": _X, "y": _Y, "l2": np.nan}, "l2 须为非负有限实数"),
        ({"X": _X, "y": _Y, "l2": True}, "l2 须为非负有限实数"),
        # 超出 float 范围的超大 int：按非有限拒，不裸抛 OverflowError。
        ({"X": _X, "y": _Y, "l2": 10**400}, "l2 须为非负有限实数"),
    ],
)
def test_invalid_inputs_are_rejected(kwargs, match):
    """非法输入→ValueError，消息点名出错的参数。"""
    with pytest.raises(ValueError, match=match):
        fit_logreg(**kwargs)
