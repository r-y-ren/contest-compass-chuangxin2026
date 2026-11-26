"""fit_logreg 单测（R187，演进轮⑭ B106 波 A）：线性可分三类训练集全对／尺度悬殊两列标准化
生效／l2 越大权重范数越小／两次拟合逐位相同／零方差列不崩／非法入参拒收／返回参数确在
最优点（一阶梯度＋与独立参照比最优损失）／求解器只迭代一步时该校验必红（判别力自证）／
未收敛由 converged 如实带出、不抛／求解后参数含非有限数拒收。

全部合成小数据（中心＋高斯噪声，种子固定），纯函数直测——不碰硬件、不读写在库模型、
不落盘。"训练集全对"由 W／b／mean／std 手算得分判定，不经 predict_logreg（它的用例在
test_predict_logreg.py）。最优点校验用的损失函数与梯度按 fit_logreg docstring 的口径在
测试侧独立重写，不取实现里的 objective 闭包。
"""
from __future__ import annotations

import functools
import warnings

import numpy as np
import pytest
from scipy.optimize import approx_fprime, minimize

import src.cv_realdevice.fit_logreg as fit_mod
from src.cv_realdevice.fit_logreg import fit_logreg

#: 最优点校验的三个阈值（依据见 test_returned_parameters_are_at_the_optimum）。
#: 梯度无穷范数上限：scipy L-BFGS-B 缺省一阶停机准则 gtol＝1e-5（投影梯度逐分量）；
#: 函数值准则 ftol＝2.22e-9 先停机时残差略超 gtol——四组数据×三档 l2 实测收敛残差
#: ≤ 4.1e-5，取 1e-3（约 24 倍余量）；缺省 l2 下只迭代一步的残差 ≥ 1.6e-2（16 倍间隔）。
_GRAD_TOL = 1e-3
#: 离参照最优的损失差上限：实测收敛解 ≤ 4.1e-10（与缺省 ftol＝2.22e-9 同量级以内），
#: 取 1e-8；只迭代一步的解在全部数据×l2 上 ≥ 5.4e-7。
_OPTIMALITY_GAP_TOL = 1e-8
#: 测试侧解析梯度与数值差分的最大分量差：前向差分步长 1e-6，截断误差 O(步长)，
#: 实测 ≤ 6.1e-7，取 1e-5。
_GRAD_CHECK_TOL = 1e-5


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
    """线性可分三类：训练集全对；返回恰六键（模型五键＋converged），classes＝
    sorted(set(y))，形状自洽；求解器收敛 → converged 为 True（bool）。"""
    X, y = _three_class()
    model = fit_logreg(X, y)
    assert set(model) == {"W", "b", "mean", "std", "classes", "converged"}
    assert model["converged"] is True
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


# --- 返回参数确在最优点（一阶梯度＋与独立参照比最优损失） ---


def _loss_and_grad(model: dict, X: np.ndarray, y: list, l2: float):
    """按 fit_logreg docstring 的口径在测试侧独立重写→(损失, 梯度)：特征按 model 的
    mean／std 列标准化→线性得分→softmax；损失＝平均交叉熵＋l2×0.5×‖W‖²_F（L2 只罚
    W）；梯度＝(P−Y)ᵀz／n＋l2·W 与 (P−Y) 的列和。"""
    z = (X - model["mean"]) / model["std"]
    logits = z @ model["W"].T + model["b"]
    logits -= logits.max(axis=1, keepdims=True)
    prob = np.exp(logits)
    prob /= prob.sum(axis=1, keepdims=True)
    target = np.array([model["classes"].index(label) for label in y])
    n = len(y)
    loss = float(
        -np.log(prob[np.arange(n), target]).mean() + 0.5 * l2 * np.sum(model["W"] ** 2)
    )
    grad = prob.copy()
    grad[np.arange(n), target] -= 1.0
    grad /= n
    grad_w = grad.T @ z + l2 * model["W"]
    grad_b = grad.sum(axis=0)
    return loss, np.concatenate([grad_w.ravel(), grad_b])


def _flat_to_model(flat: np.ndarray, n_classes: int, dim: int, mean, std, classes) -> dict:
    """扁平参数向量→模型 dict（W 在前、b 在后，同 fit_logreg 的打包次序）。"""
    return {
        "W": flat[: n_classes * dim].reshape(n_classes, dim),
        "b": flat[n_classes * dim :],
        "mean": mean,
        "std": std,
        "classes": classes,
    }


def _reference_loss(X: np.ndarray, y: list, l2: float) -> float:
    """独立参照的最优损失：mean／std 按 docstring 口径自算，测试侧损失函数上换三个
    非零初值、把停机容差收紧后求解，取最小。"""
    classes = sorted(set(y))
    mean = X.mean(axis=0)
    std = np.where(X.std(axis=0) == 0.0, 1.0, X.std(axis=0))
    n_classes, dim = len(classes), X.shape[1]
    best = None
    for seed in (1, 2, 3):
        x0 = np.random.default_rng(seed).normal(0.0, 0.5, n_classes * dim + n_classes)
        result = minimize(
            lambda flat: _loss_and_grad(
                _flat_to_model(flat, n_classes, dim, mean, std, classes), X, y, l2
            ),
            x0,
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": 20000, "ftol": 1e-16, "gtol": 1e-14},
        )
        best = float(result.fun) if best is None else min(best, float(result.fun))
    return best


_DATA = {"separable": _three_class, "overlapping": _overlapping_two_class}


@pytest.mark.parametrize("l2", [0.1, 1.0, 10.0])
@pytest.mark.parametrize("data", sorted(_DATA))
def test_returned_parameters_are_at_the_optimum(data, l2):
    """最优点校验：返回的 W／b 处，按 fit_logreg 自己的损失函数（测试侧独立重写）——
    ① 解析梯度的无穷范数≈0（≤ _GRAD_TOL）；② 损失与独立参照的最优损失相称（差
    ≤ _OPTIMALITY_GAP_TOL）；③ 测试侧的梯度公式与数值差分自洽（校验①用的公式没写错
    ——在一个非最优点上比：最优点处差分被舍入淹没）。两类数据（线性可分三类、有重叠
    的两类）×三档 l2。"""
    X, y = _DATA[data]()
    model = fit_logreg(X, y, l2=l2)
    loss, grad = _loss_and_grad(model, X, y, l2)
    assert np.linalg.norm(grad, ord=np.inf) <= _GRAD_TOL
    gap = loss - _reference_loss(X, y, l2)
    assert -_OPTIMALITY_GAP_TOL <= gap <= _OPTIMALITY_GAP_TOL

    n_classes, dim = model["W"].shape
    probe = _flat_to_model(
        np.random.default_rng(1).normal(0.0, 0.5, n_classes * dim + n_classes),
        n_classes, dim, model["mean"], model["std"], model["classes"],
    )
    _, analytic = _loss_and_grad(probe, X, y, l2)
    flat = np.concatenate([probe["W"].ravel(), probe["b"]])
    numeric = approx_fprime(
        flat,
        lambda v: _loss_and_grad(
            _flat_to_model(v, n_classes, dim, model["mean"], model["std"], model["classes"]),
            X, y, l2,
        )[0],
        1e-6,
    )
    assert np.max(np.abs(analytic - numeric)) <= _GRAD_CHECK_TOL


def _limit_solver_to_one_step(monkeypatch) -> None:
    """把 fit_logreg 用到的求解器限成只迭代一步（maxiter=1）——其余照旧。"""
    monkeypatch.setattr(
        fit_mod, "minimize", functools.partial(minimize, options={"maxiter": 1})
    )


@pytest.mark.parametrize("data", sorted(_DATA))
def test_one_solver_step_is_not_at_the_optimum_so_the_check_has_teeth(data, monkeypatch):
    """判别力自证：求解器只迭代一步（maxiter=1，monkeypatch）时，最优点校验的前两道
    断言必红——返回点处梯度范数远超 _GRAD_TOL、离参照最优的损失差远超
    _OPTIMALITY_GAP_TOL；同时 converged 如实为 False、不抛、参数有限。按缺省 l2=1.0
    做（l2 大时最优点靠近原点，一步之后的梯度残差只有 2e-3 上下，梯度判别弱——
    损失差判别仍成立）。"""
    _limit_solver_to_one_step(monkeypatch)
    X, y = _DATA[data]()
    model = fit_logreg(X, y)
    assert model["converged"] is False
    assert all(np.isfinite(model[key]).all() for key in ("W", "b", "mean", "std"))
    loss, grad = _loss_and_grad(model, X, y, 1.0)
    assert np.linalg.norm(grad, ord=np.inf) > _GRAD_TOL
    assert loss - _reference_loss(X, y, 1.0) > 1000 * _OPTIMALITY_GAP_TOL


class _FakeResult:
    """假求解结果：只带 fit_logreg 读的 x 与 success。"""

    def __init__(self, x, success=True):
        self.x = x
        self.success = success


def test_converged_reports_solver_success_without_raising(monkeypatch):
    """未收敛不抛：求解器报 success=False 时照常返回参数（六键齐、参数有限），converged
    如实记 False（bool）；success=True 记 True；不带标记的缺省求解 → True。"""
    X, y = _three_class()
    real_minimize = fit_mod.minimize
    for success in (True, False):
        def fake(fun, x0, jac=None, method=None, _success=success):
            return _FakeResult(real_minimize(fun, x0, jac=jac, method=method).x, _success)

        monkeypatch.setattr(fit_mod, "minimize", fake)
        model = fit_logreg(X, y)
        assert model["converged"] is success
        assert set(model) == {"W", "b", "mean", "std", "classes", "converged"}
        assert all(np.isfinite(model[key]).all() for key in ("W", "b", "mean", "std"))
    monkeypatch.setattr(fit_mod, "minimize", real_minimize)
    assert fit_logreg(X, y)["converged"] is True


def _echo_minimize(x):
    """不调目标函数、原样交回给定参数向量的假求解器（成功收场）。"""

    def fake(fun, x0, jac=None, method=None):
        return _FakeResult(np.array(x, dtype=float))

    return fake


def test_non_finite_solution_is_rejected(monkeypatch):
    """求解后参数含非有限数→ValueError，消息点名是哪些键；不出带 NaN／inf 的模型。
    W／b 坏由假求解器直接给出；mean／std 坏由合法但求均值即溢出的输入造成（全 1e308
    ——mean＝inf、std＝inf，假求解器原样交回全零的 W／b）。"""
    X, y = _three_class()
    n_weights = 3 * 3  # 类数×特征维：扁平向量里 W 在前、b 在后

    bad = np.zeros(n_weights + 3)
    bad[0] = np.nan
    monkeypatch.setattr(fit_mod, "minimize", _echo_minimize(bad))
    with pytest.raises(ValueError, match=r"求解结果含非有限数（NaN／inf）：W（"):
        fit_logreg(X, y)

    bad = np.zeros(n_weights + 3)
    bad[n_weights] = np.inf
    monkeypatch.setattr(fit_mod, "minimize", _echo_minimize(bad))
    with pytest.raises(ValueError, match=r"求解结果含非有限数（NaN／inf）：b（"):
        fit_logreg(X, y)

    bad = np.zeros(n_weights + 3)
    bad[0], bad[n_weights] = -np.inf, np.nan
    monkeypatch.setattr(fit_mod, "minimize", _echo_minimize(bad))
    with pytest.raises(ValueError, match=r"求解结果含非有限数（NaN／inf）：W、b（"):
        fit_logreg(X, y)

    monkeypatch.setattr(fit_mod, "minimize", _echo_minimize(np.zeros(n_weights + 3)))
    with pytest.raises(ValueError, match=r"求解结果含非有限数（NaN／inf）：mean、std（"):
        with warnings.catch_warnings():
            # 求均值即溢出（随后 inf/inf）：numpy 的溢出／无效值警告不是这里的被测对象
            warnings.simplefilter("ignore", RuntimeWarning)
            fit_logreg(np.full((len(y), 3), 1e308), y)
