"""逻辑回归对照臂：特征标准化加 L2 的多类逻辑回归，在同一折划分上训练并预测留出特征（R187）——重写规约与签名意图详见 fn_docs/responsibility.md。

R187（演进轮⑭ 2026-11-25，B106 波 A）：承载方式例外——不另立顶层，作为模型臂之一
交给 leave_one_out_evaluate（折划分由它给出，本函数只管一折的训练与预测）。只出
数字，不接平台识别链。
"""
from __future__ import annotations

import numpy as np

from src.cv_realdevice.fit_logreg import fit_logreg
from src.cv_realdevice.predict_logreg import predict_logreg

__all__ = ["logreg_arm"]


def logreg_arm(
    train_X: np.ndarray, train_y: list[str], test_X: np.ndarray, l2: float = 1.0
) -> list[str]:
    """逻辑回归对照臂：特征标准化加 L2 的多类逻辑回归，在同一折划分上训练并预测留出特征（R187）（详见 fn_docs/responsibility.md）。

    输入: train_X（训练折特征矩阵：二维，行数＝len(train_y)）、train_y（训练折
        标签序列）、test_X（留出折特征矩阵：列数须与 train_X 一致）、l2（L2 系数，
        透传 fit_logreg，缺省 1.0） /
    输出: list[str]，与 test_X 的行一一对应（留出折的预测标签） /
    错误: 训练集类别数不足 2、训练／留出特征非二维或列数不一致或含 NaN／inf、
        l2 非法→ValueError（由 fit_logreg／predict_logreg 抛出，消息点名出错的参数）。
    """
    model = fit_logreg(train_X, train_y, l2=l2)
    return predict_logreg(model, test_X)
