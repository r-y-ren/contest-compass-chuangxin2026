"""留一交叉验证：按分组键逐折留出，各模型臂共用同一折划分，汇总混淆矩阵与各类召回（R186）——重写规约与签名意图详见 fn_docs/responsibility.md。

R186、R187（演进轮⑭ 2026-11-25，B106 波 A）：真机域离线交叉验证的评测主体，被
cv_realdevice 以录音级与配置级两套分组键各调一次。平台函数只读复用、不复制实现：
折划分＝make_group_splits；模板臂＝make_predict_style_callbacks 对齐回调（类均值
模板＋spectral_template_match，与部署模板路同源）；汇总＝grouped_cv_evaluate 及其
模块里的 _confusion_matrix／_macro_f1。逻辑回归臂＝本批 logreg_arm，只出数字、不接
平台识别链。

两臂共用同一折划分：划分只做一次，两臂在同一组 (train_idx, test_idx) 上各自训练
与预测——读数之差只来自模型，不来自折。
"""
from __future__ import annotations

import numpy as np

from src.cv_realdevice.fit_logreg import _as_labels, _as_matrix
from src.cv_realdevice.logreg_arm import logreg_arm
from src.grouped_cv_evaluate.grouped_cv_evaluate import (
    _confusion_matrix,
    _macro_f1,
    _run_folds,
    grouped_cv_evaluate,
)
from src.grouped_cv_evaluate.make_group_splits import make_group_splits
from src.grouped_cv_evaluate.make_predict_style_callbacks import (
    make_predict_style_callbacks,
)

__all__ = ["leave_one_out_evaluate"]

#: 合法模型臂名：template＝平台模板路（make_predict_style_callbacks 对齐回调）；
#: logreg＝逻辑回归对照臂（logreg_arm）。
_TEMPLATE = "template"
_LOGREG = "logreg"
_ARMS = (_TEMPLATE, _LOGREG)


def _confusion_of(pairs: list) -> dict:
    """(真值, 预测) 对 → 混淆矩阵（labels＝真值∪预测并集排序，与平台同口径）。"""
    labels = sorted({truth for truth, _ in pairs} | {pred for _, pred in pairs})
    return {"labels": labels, "matrix": _confusion_matrix(pairs, labels)}


def _arm_report(confusion: dict, macro_f1: float | None) -> dict:
    """一臂的同口径读数：混淆矩阵原样，准确率与各类召回由矩阵推出。

    零评估样本（矩阵总和为 0——全部折被跳过）：accuracy 与 macro_f1 同口径记 None
    ——没有一个样本被评估，就不出一个"测得的"宏 F1。传入的 macro_f1 此时是平台
    _macro_f1 对空矩阵给的 0.0（它的零除口径，不是读数），不取用；各类召回为空表。"""
    matrix = confusion["matrix"]
    total = sum(sum(row) for row in matrix)
    if not total:
        return {"confusion": confusion, "accuracy": None, "macro_f1": None, "recall_by_class": {}}
    correct = sum(matrix[i][i] for i in range(len(matrix)))
    recall = {}
    for i, label in enumerate(confusion["labels"]):
        n_true = sum(matrix[i])
        recall[label] = matrix[i][i] / n_true if n_true else None
    return {
        "confusion": confusion,
        "accuracy": correct / total if total else None,
        "macro_f1": macro_f1,
        "recall_by_class": recall,
    }


def leave_one_out_evaluate(
    features: np.ndarray, truth: list[str], groups: list[str], arms: list[str]
) -> dict:
    """留一交叉验证：按分组键逐折留出，各模型臂共用同一折划分，汇总混淆矩阵与各类召回（R186）（详见 fn_docs/responsibility.md）。

    输入: features（特征矩阵：二维，样本×特征，全为有限实数）、truth（真值标签
        序列：与 features 行数等长，元素为 str，至少 2 类）、groups（分组键序列：
        与 features 行数等长，元素为 str|None——录音级或配置级的键，至少 2 个不同
        的组）、arms（模型臂名列表："template" 与／或 "logreg"） /
    输出: dict——
        folds: int，折数（＝不同的组数，含被跳过的折）；
        skipped_folds: int，留出折的类别在训练折里不存在而跳过的折数；
        其后每个请求的臂各一键（按 arms 里的次序，臂名即键名），值为同口径读数：
            confusion: {'labels': [类…], 'matrix': [[int…]]}——行＝真值、列＝预测，
                labels＝保留折上真值∪预测标签并集的排序（平台 grouped_cv_evaluate
                同口径；两臂的 labels 可以不同，被跳光且未被预测到的类不出现）；
            accuracy: float|None——保留折留出样本的总体准确率（对角和／矩阵总和）；
                保留折一条留出样本都没有（全部折被跳过）时为 None；
            macro_f1: float|None——平台 _macro_f1（零除类 F1＝0，计入分母）；与
                accuracy 同口径：零评估样本（全部折被跳过）时为 None，不出"测得的"数；
            recall_by_class: {类: float|None}——逐类召回（对角／行和）；该类在保留
                折上没有留出真值样本（行和为 0，只作为预测出现）时为 None；零评估
                样本时为空表 /
    错误: features／truth／groups 长度不一致，features 非二维或含非数值元素或
        NaN／inf，truth 类别数不足 2，groups 的不同键数不足 2（留出后训练集为
        空），arms 为空或含未知臂名→ValueError，消息点名出错的参数；分组键类型
        非法由平台
        make_group_splits 拒（它的消息里参数名作 group_keys）。留出折的类别在
        训练折里不存在不抛：该折计数并跳过。
    """
    data = _as_matrix(features, "features")
    labels = _as_labels(truth, "truth")
    n_samples = data.shape[0]
    if len(labels) != n_samples:
        raise ValueError(
            f"features 行数 {n_samples} 与 truth 长度 {len(labels)} 不一致"
        )
    if isinstance(groups, (str, bytes)) or not isinstance(
        groups, (list, tuple, np.ndarray)
    ):
        raise ValueError(
            f"groups 须为分组键序列（list[str]），收到 {type(groups).__name__}"
        )
    keys = list(groups)
    if len(keys) != n_samples:
        raise ValueError(
            f"features 行数 {n_samples} 与 groups 长度 {len(keys)} 不一致"
        )
    if len(set(labels)) < 2:
        raise ValueError(
            f"truth 类别数须 ≥ 2（留一评估须有两类以上），实际 {len(set(labels))}"
        )
    if isinstance(arms, (str, bytes)) or not isinstance(arms, (list, tuple)):
        raise ValueError(f"arms 须为模型臂名列表，收到 {type(arms).__name__}")
    if not arms:
        raise ValueError("arms 至少须含一个模型臂（template／logreg）")
    unknown = [arm for arm in arms if not (isinstance(arm, str) and arm in _ARMS)]
    if unknown:
        raise ValueError(
            f"arms 含未知模型臂 {unknown!r}，合法取值 {list(_ARMS)}"
        )

    # 折划分只做一次、两臂共用：k 取样本数——键数不超过样本数，不足即降为键数，
    # 每折恰留出一个组（留一）；折的顺序与成员由平台 make_group_splits 决定。
    splits = make_group_splits(keys, k=n_samples)
    n_groups = splits["effective_k"]
    if n_groups < 2:
        raise ValueError(
            f"groups 仅 {n_groups} 个不同的组，留一不可行（留出后训练集为空）"
        )
    kept: list = []
    skipped = 0
    for fold in splits["folds"]:
        train_labels = {labels[i] for i in fold["train_idx"]}
        if any(labels[i] not in train_labels for i in fold["test_idx"]):
            skipped += 1  # 留出折的类别在训练折里不存在：计数并跳过（如实报、不抛）
            continue
        kept.append((fold["train_idx"], fold["test_idx"]))

    samples = [
        {"label": labels[i], "features": data[i].tolist(), "batch_key": keys[i]}
        for i in range(n_samples)
    ]
    report: dict = {"folds": n_groups, "skipped_folds": skipped}
    for arm in dict.fromkeys(arms):
        if arm == _TEMPLATE:
            train_fn, predict_fn = make_predict_style_callbacks()
            if not skipped:
                # 没有折被跳过：平台 grouped_cv_evaluate 直接给出混淆矩阵与 macro F1
                # （同一分组键、同一折数→划分与上面逐折相同），原样取用、不重算。
                rep = grouped_cv_evaluate(
                    samples,
                    k=n_groups,
                    train_fn=train_fn,
                    predict_fn=predict_fn,
                    eval_protocol="aligned_template",
                )
                confusion, macro_f1 = rep["confusion"], rep["macro_f1"]
            else:
                # 有折被跳过：grouped_cv_evaluate 不能只跑保留折，改用平台的 _run_folds
                # 在保留折上跑同一对回调。被跳过折的样本仍留在其余折的训练集里
                # （它们不是留出样本）。
                pairs, _ = _run_folds(samples, kept, train_fn, predict_fn)
                confusion = _confusion_of(pairs)
                macro_f1 = _macro_f1(confusion["matrix"])
        else:
            pairs = []
            for train_idx, test_idx in kept:
                pred = logreg_arm(
                    data[train_idx], [labels[i] for i in train_idx], data[test_idx]
                    )
                pairs.extend(zip((labels[i] for i in test_idx), pred))
            confusion = _confusion_of(pairs)
            macro_f1 = _macro_f1(confusion["matrix"])
        # 零评估样本（kept 为空）时上面的平台 _macro_f1 给空矩阵的 0.0；读数里记 None
        # 的判定只在 _arm_report 一处做（与 accuracy 同口径）。
        report[arm] = _arm_report(confusion, macro_f1)
    return report
