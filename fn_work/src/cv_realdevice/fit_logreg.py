"""拟合多类逻辑回归参数（标准化、L2、固定初值；R187）——重写规约与签名意图详见 fn_docs/responsibility.md。

R187（演进轮⑭ 2026-11-25，B106 波 A）：离线对照臂 logreg_arm 的拟合主体——只出
数字、不接平台识别链（predict_style 默认路径与在库模型不动）。numpy＋scipy 实现，
不新增依赖。

口径：
- 类序＝sorted(set(y))，记入返回值的 classes；W 第 k 行、b 第 k 个分量对应 classes[k]。
- 特征按列标准化：减列均值、除列标准差（总体标准差 ddof=0）；标准差为 0 的列按 1
  处理（不除零）——mean／std 原样记入返回值，predict_logreg 用同一组数做同样的变换。
- 目标函数＝平均多类 softmax 交叉熵＋l2×0.5×‖W‖²_F：L2 只罚权重 W、不罚偏置 b；
  交叉熵按样本数取平均，故 l2 的约束力度不随样本数变化。
- 求解＝scipy.optimize.minimize（L-BFGS-B，解析梯度，固定全零初值）——无随机性，
  同一输入两次拟合的结果逐位相同。求解器的收敛信息如实带出：返回值 converged
  取 scipy 结果的 success；未收敛不抛（取的是迭代停止处的参数，由 converged 标
  出）。求解后参数（W／b／mean／std）任一含非有限数 → ValueError，不出带 NaN 的
  模型。
"""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import minimize

__all__ = ["fit_logreg"]

#: 模型里 predict_logreg 逐键取用的五个键（fit_logreg 的返回值另带 converged）。
_MODEL_KEYS = ("W", "b", "mean", "std", "classes")


def _as_matrix(X: object, name: str) -> np.ndarray:
    """X → float64 二维矩阵（样本×特征）：一维／非二维、非数值、NaN／inf 逐项拒。

    三个入参位（fit 的 X、predict 的 X、留一评估的 features）共用同一套形状与
    有限性口径；消息点名出错的参数。元素须本就是数值（bool／int／float）：字符串
    形式的数字、None、object 数组一律拒，不做静默解析。"""
    try:
        raw = np.asarray(X)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{name} 须为数值矩阵（样本×特征），收到无法排成矩阵的内容：{exc}"
        ) from exc
    if raw.dtype.kind == "c":
        raise ValueError(f"{name} 须为实数矩阵（样本×特征），收到复数")
    if raw.dtype.kind not in "biuf":
        raise ValueError(
            f"{name} 须为实数数值矩阵（样本×特征），收到 dtype={raw.dtype}"
        )
    arr = raw.astype(np.float64)
    if arr.ndim != 2:
        raise ValueError(f"{name} 须为二维矩阵（样本×特征），实际 ndim={arr.ndim}")
    if arr.size and not bool(np.isfinite(arr).all()):
        raise ValueError(f"{name} 含 NaN／inf（须全为有限实数）")
    return arr


def _as_labels(y: object, name: str) -> list[str]:
    """y → 标签列表：一维标签序列、元素须为 str（np.str_ 规整为 str）。"""
    if isinstance(y, (str, bytes)) or not isinstance(y, (list, tuple, np.ndarray)):
        raise ValueError(f"{name} 须为标签序列（list[str]），收到 {type(y).__name__}")
    if isinstance(y, np.ndarray) and y.ndim != 1:
        raise ValueError(f"{name} 须为一维标签序列，实际 ndim={y.ndim}")
    labels = list(y)
    if any(not isinstance(label, str) for label in labels):
        bad = next(label for label in labels if not isinstance(label, str))
        raise ValueError(
            f"{name} 的标签须全为 str，收到 {type(bad).__name__}: {bad!r}"
        )
    return [str(label) for label in labels]


def fit_logreg(X: np.ndarray, y: list[str], l2: float = 1.0) -> dict:
    """拟合多类逻辑回归参数（标准化、L2、固定初值；R187）（详见 fn_docs/responsibility.md）。

    输入: X（特征矩阵：二维，样本×特征，行数＝len(y)，全为有限实数）、y（标签
        序列：与 X 行数等长，元素为 str，至少 2 类）、l2（L2 系数：非负有限实数，
        缺省 1.0；bool 拒） /
    输出: dict，恰六个键——
        W: float64 ndarray，形状 (类数, 特征维)，第 k 行对应 classes[k]；
        b: float64 ndarray，形状 (类数,)，第 k 个分量对应 classes[k]；
        mean: float64 ndarray，形状 (特征维,)，逐列均值；
        std: float64 ndarray，形状 (特征维,)，逐列总体标准差（标准差为 0 的列记 1.0）；
        classes: list[str]，类序＝sorted(set(y))；
        converged: bool——求解器是否收敛（scipy 结果的 success）；未收敛不抛，
            取迭代停止处的参数，由 converged 标出。
        得分＝((X−mean)/std)·Wᵀ＋b，逐行取最大即 predict_logreg 的预测 /
    错误: X 非二维／行数与 len(y) 不一致／含非数值元素或 NaN 或 inf／特征维为 0，
        y 非标签序列或含非 str 标签，类别数不足 2，l2 为负／非有限／非实数，
        求解后参数含非有限数→ValueError，消息点名出错的参数（后者点名是哪些键）。
    """
    data = _as_matrix(X, "X")
    labels = _as_labels(y, "y")
    n_samples, dim = data.shape
    if len(labels) != n_samples:
        raise ValueError(f"X 行数 {n_samples} 与 y 长度 {len(labels)} 不一致")
    classes = sorted(set(labels))
    if len(classes) < 2:
        raise ValueError(
            f"y 类别数须 ≥ 2（逻辑回归须有两类以上），实际 {len(classes)}：{classes}"
        )
    if dim == 0:
        raise ValueError("X 特征维度不能为 0（列数须 ≥ 1）")
    if isinstance(l2, bool) or not isinstance(l2, (int, float, np.integer, np.floating)):
        raise ValueError(f"l2 须为非负有限实数，收到 {l2!r}")
    try:
        strength = float(l2)
    except OverflowError:
        strength = float("nan")  # 超出 float 范围的超大 int：按非有限拒
    if not math.isfinite(strength) or strength < 0:
        raise ValueError(f"l2 须为非负有限实数，收到 {l2!r}")

    # 逐列标准化：总体标准差为 0 的列（常数列）按 1 处理，不除零。
    mean = data.mean(axis=0)
    std = data.std(axis=0)
    std = np.where(std == 0.0, 1.0, std)
    z = (data - mean) / std

    n_classes = len(classes)
    index_of = {label: k for k, label in enumerate(classes)}
    target = np.array([index_of[label] for label in labels], dtype=int)
    rows = np.arange(n_samples)

    def objective(flat: np.ndarray) -> tuple[float, np.ndarray]:
        """目标函数与解析梯度：平均 softmax 交叉熵＋l2×0.5×‖W‖²_F。"""
        w = flat[: n_classes * dim].reshape(n_classes, dim)
        b = flat[n_classes * dim :]
        logits = z @ w.T + b  # (样本数, 类数)
        logits -= logits.max(axis=1, keepdims=True)  # 减行最大值防 exp 溢出
        exp = np.exp(logits)
        prob = exp / exp.sum(axis=1, keepdims=True)
        loss = float(-np.log(prob[rows, target]).mean()) + 0.5 * strength * float(
            np.sum(w * w)
        )
        grad = prob.copy()
        grad[rows, target] -= 1.0
        grad /= n_samples
        grad_w = grad.T @ z + strength * w  # L2 只罚 W
        grad_b = grad.sum(axis=0)
        return loss, np.concatenate([grad_w.ravel(), grad_b])

    # 固定全零初值＋确定性求解器：同一输入两次拟合逐位相同。
    result = minimize(
        objective, np.zeros(n_classes * dim + n_classes), jac=True, method="L-BFGS-B"
    )
    params = {
        "W": result.x[: n_classes * dim].reshape(n_classes, dim),
        "b": result.x[n_classes * dim :],
        "mean": mean,
        "std": std,
    }
    # 求解后参数须全有限：出带 NaN／inf 的模型，下游 predict_logreg 会静默出错标签。
    nonfinite = [
        key for key, value in params.items() if not bool(np.isfinite(value).all())
    ]
    if nonfinite:
        raise ValueError(
            f"fit_logreg 求解结果含非有限数（NaN／inf）：{'、'.join(nonfinite)}"
            "（参数须全为有限数）"
        )
    return {**params, "classes": classes, "converged": bool(result.success)}
