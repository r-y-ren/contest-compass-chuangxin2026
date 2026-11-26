"""用拟合参数对特征出标签（取最大得分，平手取类序最小者；R187）——重写规约与签名意图详见 fn_docs/responsibility.md。

口径：沿用拟合时记下的 mean／std 做同样的列标准化→线性得分＝((X−mean)/std)·Wᵀ＋b
→逐行取最大。平手取类序最小者（classes 列表里次序在前的那一类）——numpy argmax
取首个最大值下标，classes 即类序，两者同义；确定性，无随机性。
"""
from __future__ import annotations

import numpy as np

from src.cv_realdevice.fit_logreg import _MODEL_KEYS, _as_matrix

__all__ = ["predict_logreg"]


def predict_logreg(model: dict, X: np.ndarray) -> list[str]:
    """用拟合参数对特征出标签（取最大得分，平手取类序最小者；R187）（详见 fn_docs/responsibility.md）。

    输入: model（fit_logreg 的返回值：含 W／b／mean／std／classes 五键且形状自洽、
        四个数组全为有限数）、X（特征矩阵：二维，样本×特征，列数＝模型特征维，
        全为有限实数） /
    输出: list[str]，与 X 的行一一对应（第 i 行的预测在第 i 位），取值限 model 的
        类序 classes /
    错误: model 非 dict／缺键／形状不自洽／W／b／mean／std 任一含 NaN／inf／std 非
        正，X 非二维／列数与模型特征维不一致／含非数值元素或 NaN 或 inf→
        ValueError，消息点名出错的参数（非有限数点名是哪个键）。
    """
    if not isinstance(model, dict):
        raise ValueError(
            f"model 须为 fit_logreg 返回的 dict，收到 {type(model).__name__}"
        )
    missing = [key for key in _MODEL_KEYS if key not in model]
    if missing:
        raise ValueError(f"model 缺键 {missing}（须含 W／b／mean／std／classes 五键）")
    classes = list(model["classes"])
    w = np.asarray(model["W"], dtype=np.float64)
    b = np.asarray(model["b"], dtype=np.float64)
    mean = np.asarray(model["mean"], dtype=np.float64)
    std = np.asarray(model["std"], dtype=np.float64)
    if (
        w.ndim != 2
        or w.shape[0] != len(classes)
        or b.shape != (len(classes),)
        or mean.shape != (w.shape[1],)
        or std.shape != (w.shape[1],)
    ):
        raise ValueError(
            "model 形状不自洽：须 W=(类数, 特征维)、b=(类数,)、mean=std=(特征维,)，"
            f"与 classes（{len(classes)} 类）对应；实际 W={w.shape}、b={b.shape}、"
            f"mean={mean.shape}、std={std.shape}"
        )
    # 四个数组须全有限：NaN 得分会让 argmax 静默落到首类，inf 得分让标签失去意义。
    nonfinite = [
        key
        for key, arr in (("W", w), ("b", b), ("mean", mean), ("std", std))
        if arr.size and not bool(np.isfinite(arr).all())
    ]
    if nonfinite:
        raise ValueError(
            f"model 的 {'、'.join(nonfinite)} 含 NaN／inf（须全为有限数）"
        )
    if not bool((std > 0).all()):
        raise ValueError("model 的 std 须全为正（零方差列拟合时已按 1 处理）")

    data = _as_matrix(X, "X")
    if data.shape[1] != w.shape[1]:
        raise ValueError(f"X 列数 {data.shape[1]} 与模型特征维 {w.shape[1]} 不一致")
    scores = ((data - mean) / std) @ w.T + b
    # argmax 取每行首个最大值下标＝classes 里次序最小的一类（平手取类序最小者）。
    return [classes[int(k)] for k in np.argmax(scores, axis=1)]
