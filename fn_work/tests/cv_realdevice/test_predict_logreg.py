"""predict_logreg 单测（R187，演进轮⑭ B106 波 A）：平手取类序最小／维度不匹配拒收／
标签与类序、行序一致／model 与 X 的其他非法入参拒收／model 的 W／b／mean／std 含
NaN／inf 拒收并点名键。

全部合成小数据，纯函数直测——不碰硬件、不读写在库模型、不落盘。
"""
from __future__ import annotations

import numpy as np
import pytest

from src.cv_realdevice.fit_logreg import fit_logreg
from src.cv_realdevice.predict_logreg import predict_logreg


def _tie_model(classes: list[str]) -> dict:
    """各类得分恒相等的手工模型：W 各行相同、b 全零——任何样本都是平手。"""
    size = len(classes)
    return {
        "W": [[1.0, 0.0]] * size,
        "b": [0.0] * size,
        "mean": [0.0, 0.0],
        "std": [1.0, 1.0],
        "classes": list(classes),
    }


def _three_class(n_per_class: int, sigma: float, seed: int):
    """三类线性可分：one-hot 中心×6＋高斯噪声→(X, y)。"""
    names = ["pulse", "tone", "chirp"]
    centers = {"chirp": [6.0, 0.0, 0.0], "pulse": [0.0, 6.0, 0.0], "tone": [0.0, 0.0, 6.0]}
    rng = np.random.default_rng(seed)
    y = names * n_per_class
    X = np.array([centers[t] + rng.normal(0.0, sigma, 3) for t in y])
    return X, y


def test_tie_takes_smallest_in_class_order():
    """平手样本（各类得分逐位相同）→取 classes 里次序最前的一类；把类序换成 b 在
    前，同样的平手样本改取 b——"类序最小"认的是 classes 的次序。"""
    X = [[0.0, 0.0], [3.0, 0.0], [-2.5, 7.0]]
    assert predict_logreg(_tie_model(["a", "b", "c"]), X) == ["a", "a", "a"]
    assert predict_logreg(_tie_model(["b", "a", "c"]), X) == ["b", "b", "b"]


def test_dimension_mismatch_rejected():
    """X 列数与模型特征维不一致→ValueError，消息点名两边的维数。"""
    train_X, y = _three_class(6, 0.3, 0)
    model = fit_logreg(train_X, y)
    with pytest.raises(ValueError, match=r"X 列数 2 与模型特征维 3 不一致"):
        predict_logreg(model, train_X[:, :2])
    with pytest.raises(ValueError, match=r"X 列数 4 与模型特征维 3 不一致"):
        predict_logreg(model, np.hstack([train_X, train_X[:, :1]]))


def test_labels_follow_class_order_and_row_order():
    """拟合-预测一致：行序打乱后，返回列表逐行对应 X 的行、标签取自类序 classes。"""
    train_X, train_y = _three_class(8, 0.3, 0)
    model = fit_logreg(train_X, train_y)
    test_X, test_y = _three_class(5, 0.3, 99)
    order = [14, 0, 7, 3, 11, 1, 9]
    preds = predict_logreg(model, test_X[order])
    assert preds == [test_y[i] for i in order]
    assert all(isinstance(p, str) for p in preds)
    assert model["classes"] == sorted(set(train_y))
    assert set(preds) <= set(model["classes"])


def test_empty_batch_gives_empty_list():
    """零行批：返回空列表（形状校验照做——列数仍须匹配）。"""
    train_X, y = _three_class(4, 0.3, 0)
    model = fit_logreg(train_X, y)
    assert predict_logreg(model, train_X[:0]) == []
    with pytest.raises(ValueError, match="X 列数 1 与模型特征维 3 不一致"):
        predict_logreg(model, np.zeros((0, 1)))


def test_invalid_feature_matrix_rejected():
    """合法模型＋非法 X（一维／含 NaN）→ValueError，消息点名 X。"""
    train_X, y = _three_class(4, 0.3, 0)
    model = fit_logreg(train_X, y)
    with pytest.raises(ValueError, match=r"X 须为二维矩阵.*ndim=1"):
        predict_logreg(model, train_X[0])
    bad = train_X[:1].copy()
    bad[0, 1] = np.nan
    with pytest.raises(ValueError, match="X 含 NaN／inf"):
        predict_logreg(model, bad)


def _hand_model(w, b, std=(1.0, 1.0, 1.0), classes=("a", "b")):
    """手工模型：W 两行三类特征维、mean 全零，便于造不自洽的形状。"""
    return {
        "W": w,
        "b": b,
        "mean": [0.0] * 3,
        "std": list(std),
        "classes": list(classes),
    }


@pytest.mark.parametrize(
    "model, match",
    [
        (None, "model 须为 fit_logreg 返回的 dict"),
        ([], "model 须为 fit_logreg 返回的 dict"),
        # 缺键。
        (
            {"W": [[0.0] * 3, [0.0] * 3], "b": [0.0, 0.0], "mean": [0.0] * 3},
            r"model 缺键 \['std', 'classes'\]",
        ),
        # W 的行数与 classes 不一致、b 的类数不一致。
        (
            _hand_model([[0.0] * 3], [0.0, 0.0]),
            "model 形状不自洽",
        ),
        (_hand_model([[0.0] * 3, [0.0] * 3], [0.0]), "model 形状不自洽"),
        # std 含 0（除零）。
        (
            _hand_model([[0.0] * 3, [0.0] * 3], [0.0, 0.0], std=(1.0, 0.0, 1.0)),
            "model 的 std 须全为正",
        ),
    ],
)
def test_invalid_model_rejected(model, match):
    """model 非 dict／缺键／形状不自洽／std 非正→ValueError，消息点名。"""
    with pytest.raises(ValueError, match=match):
        predict_logreg(model, [[0.0, 0.0, 0.0]])


def _model_with(key: str, value) -> dict:
    """合法模型（三类拟合）的拷贝，把其中一个数组的首个元素换成 value。"""
    train_X, y = _three_class(4, 0.3, 0)
    model = fit_logreg(train_X, y)
    model[key] = np.array(model[key], dtype=float, copy=True)
    model[key].flat[0] = value
    return model


@pytest.mark.parametrize("key", ["W", "b", "mean", "std"])
@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf], ids=["nan", "inf", "-inf"])
def test_non_finite_model_parameters_rejected(key, bad):
    """model 的 W／b／mean／std 任一含 NaN 或 ±inf→ValueError，消息点名是哪个键。
    不查的话：NaN 得分让 argmax 静默落到首类、inf 得分让标签失去意义——都照出标签；
    std 为 NaN 时旧检查会报"须全为正"，这里要求点名"含 NaN／inf"。"""
    model = _model_with(key, bad)
    with pytest.raises(ValueError, match=rf"model 的 {key} 含 NaN／inf"):
        predict_logreg(model, [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]])


def test_several_non_finite_model_parameters_name_every_key():
    """多个键同时含非有限数：消息把出问题的键都点名（W、b、mean、std）。"""
    model = _model_with("W", np.nan)
    model["b"] = np.array(model["b"], dtype=float, copy=True)
    model["b"][1] = np.inf
    model["mean"] = np.array(model["mean"], dtype=float, copy=True)
    model["mean"][2] = -np.inf
    model["std"] = np.array(model["std"], dtype=float, copy=True)
    model["std"][0] = np.nan
    with pytest.raises(
        ValueError, match=r"model 的 W、b、mean、std 含 NaN／inf"
    ):
        predict_logreg(model, [[0.0, 0.0, 0.0]])


def test_finite_model_is_unaffected_by_the_finiteness_check():
    """对照：全有限的合法模型照常预测（有限性检查不误伤——含数值很大的有限分量）。"""
    train_X, y = _three_class(6, 0.3, 0)
    model = fit_logreg(train_X, y)
    model["W"] = model["W"] * 1e300
    assert predict_logreg(model, train_X[:4]) == y[:4]
