"""leave_one_out_evaluate 单测（R186、R187，演进轮⑭ B106 波 A）：两臂折划分逐折一致／
template 臂与直调平台 grouped_cv_evaluate 逐值相同／留出类在训练折缺失的折计数并跳过
（含三折全跳——零评估样本时 accuracy 与宏 F1 同记 None、仅被预测的类召回为 None）／
未知臂名与长度不一致拒收。
全部合成小数据（中心＋高斯噪声，种子固定；确定性读数用例直接写死数值），纯函数直测
——不碰硬件、不读写在库模型、不落盘。平台的 grouped_cv_evaluate 与
make_predict_style_callbacks 在本文件只作对照与打桩的锚点，读数对照不靠它们自证：
跳折用例的期望矩阵是手算的。
"""
from __future__ import annotations

import random

import numpy as np
import pytest

from src.cv_realdevice import leave_one_out_evaluate as loo_mod
from src.cv_realdevice.leave_one_out_evaluate import leave_one_out_evaluate
from src.grouped_cv_evaluate.grouped_cv_evaluate import grouped_cv_evaluate
from src.grouped_cv_evaluate.make_predict_style_callbacks import (
    make_predict_style_callbacks,
)


def _rows(label: str, center: list, group: str, n: int, sigma: float, seed: int):
    """合成样本行 (label, 特征向量, 分组键)：中心＋高斯噪声，种子确定性。"""
    rng = random.Random(seed)
    return [(label, [v + rng.gauss(0.0, sigma) for v in center], group) for _ in range(n)]


def _two_class_rows(plan: list, sigma: float = 0.1) -> list:
    """两类样本行：plan＝每组的 (A 条数, B 条数)，A 在 (5,0) 区、B 在 (−5,0) 区。"""
    rows, seed = [], 100
    for gi, (n_a, n_b) in enumerate(plan):
        rows += _rows("A", [5.0, 0.0], f"g{gi}", n_a, sigma, seed)
        seed += 1
        rows += _rows("B", [-5.0, 0.0], f"g{gi}", n_b, sigma, seed)
        seed += 1
    return rows


def _six_two_class_three_groups() -> list:
    """六条样本、三组：每组 A、B 各一条——任一组留出后训练折仍有 A、B（无折被跳过）。"""
    return _two_class_rows([(1, 1)] * 3)


def _unpack(rows: list):
    """样本行→(特征矩阵, 真值列表, 分组键列表)。"""
    X = np.array([row[1] for row in rows], dtype=float)
    return X, [row[0] for row in rows], [row[2] for row in rows]


def _platform_samples(X, truth, groups) -> list:
    """平台 grouped_cv_evaluate 的样本口径（特征向量用 list，分组键走 batch_key）。"""
    return [
        {"label": t, "features": x.tolist(), "batch_key": g}
        for x, t, g in zip(X, truth, groups)
    ]


def _row_index(X: np.ndarray) -> dict:
    """特征行→样本下标（合成特征带噪声，各行互不相同）。"""
    lookup = {tuple(row): i for i, row in enumerate(X.tolist())}
    assert len(lookup) == len(X)
    return lookup


@pytest.mark.parametrize(
    "plan",
    [
        [(1, 1), (1, 1), (1, 1)],  # 均匀：三组各 2 条
        [(2, 1), (0, 1), (1, 1)],  # 不均匀：3／1／2 条——折数＝组数时各折仍恰留一组
    ],
)
def test_two_arms_share_identical_folds(plan, monkeypatch):
    """六条样本、三组、两臂：打桩记下两臂各自拿到的每一折——训练集与留出下标逐折
    一致；每折恰留出一个组、三折的留出样本合起来恰是全部六条。"""
    X, truth, groups = _unpack(_two_class_rows(plan))
    lookup = _row_index(X)
    template_folds, logreg_folds = [], []

    real_factory = loo_mod.make_predict_style_callbacks

    def spy_factory(*args, **kwargs):
        """包住平台对齐回调：记每折的训练集与逐条留出样本（折序＝调用序）。"""
        train_fn, predict_fn = real_factory(*args, **kwargs)

        def spy_train(samples):
            template_folds.append(
                {"train": {lookup[tuple(s["features"])] for s in samples}, "test": []}
            )
            return train_fn(samples)

        def spy_predict(model, sample):
            template_folds[-1]["test"].append(lookup[tuple(sample["features"])])
            return predict_fn(model, sample)

        return spy_train, spy_predict

    real_arm = loo_mod.logreg_arm

    def spy_arm(train_X, train_y, test_X, l2=1.0):
        logreg_folds.append(
            {
                "train": {lookup[tuple(r)] for r in train_X.tolist()},
                "test": [lookup[tuple(r)] for r in test_X.tolist()],
            }
        )
        return real_arm(train_X, train_y, test_X, l2=l2)

    monkeypatch.setattr(loo_mod, "make_predict_style_callbacks", spy_factory)
    monkeypatch.setattr(loo_mod, "logreg_arm", spy_arm)

    result = leave_one_out_evaluate(X, truth, groups, ["template", "logreg"])

    assert result["folds"] == 3 and result["skipped_folds"] == 0
    assert len(template_folds) == len(logreg_folds) == 3
    assert logreg_folds == template_folds
    held = [i for fold in logreg_folds for i in fold["test"]]
    assert sorted(held) == list(range(6))
    for fold in logreg_folds:
        assert len({groups[i] for i in fold["test"]}) == 1
        assert fold["train"] == set(range(6)) - set(fold["test"])


@pytest.mark.parametrize("noisy", [True, False])
def test_template_arm_equals_platform_grouped_cv_evaluate(noisy):
    """template 臂与直接调平台 grouped_cv_evaluate（同一对对齐回调、k＝组数、
    aligned_template）的混淆矩阵与 macro F1 逐值相同；准确率＝逐折 accuracy 按留出
    数加权、各类召回＝对角／行和。noise=False 的一档写死一条错分，比较不是空转。"""
    if noisy:
        X, truth, groups = _unpack(_six_two_class_three_groups())
    else:
        # 末条真值 B 却落在 A 区：留出 g2 时训练折里 A、B 模板都远在两侧→必被判成 A。
        X = np.array([[5.0, 0.1], [-5.0, 0.2], [5.1, -0.1], [-4.9, 0.3], [4.8, 0.0], [5.3, 0.4]])
        truth = ["A", "B"] * 3
        groups = ["g0", "g0", "g1", "g1", "g2", "g2"]
    train_fn, predict_fn = make_predict_style_callbacks()
    expected = grouped_cv_evaluate(
        _platform_samples(X, truth, groups),
        k=3,
        train_fn=train_fn,
        predict_fn=predict_fn,
        eval_protocol="aligned_template",
    )

    result = leave_one_out_evaluate(X, truth, groups, ["template"])

    assert list(result) == ["folds", "skipped_folds", "template"]
    assert result["folds"] == 3 and result["skipped_folds"] == 0
    arm = result["template"]
    assert list(arm) == ["confusion", "accuracy", "macro_f1", "recall_by_class"]
    assert arm["confusion"] == expected["confusion"]
    assert arm["confusion"]["labels"] == ["A", "B"]
    assert arm["macro_f1"] == expected["macro_f1"]
    n_test = sum(fold["n_test"] for fold in expected["per_fold"])
    weighted = sum(fold["accuracy"] * fold["n_test"] for fold in expected["per_fold"])
    assert arm["accuracy"] == weighted / n_test
    matrix = arm["confusion"]["matrix"]
    assert arm["recall_by_class"] == {
        c: matrix[i][i] / sum(matrix[i]) for i, c in enumerate(["A", "B"])
    }
    if not noisy:
        assert matrix == [[3, 0], [1, 2]]
        assert arm["accuracy"] == 5 / 6


def test_logreg_arm_readings_on_shared_folds():
    """只开 logreg 臂：六条三组全对，读数形状与 template 臂同口径。

    第二列取常数（标准差恰为 0，拟合时按 1 处理）——不用带噪声的第二列：每折
    训练集只有 4 条，按列标准化会把训练集上偶然与类别同向的低方差噪声列放大到
    与信号列同量级，读数就随噪声实现而变。"""
    X = np.array([[5.0, 0.0], [-5.0, 0.0], [5.2, 0.0], [-5.1, 0.0], [4.8, 0.0], [-4.9, 0.0]])
    truth = ["A", "B"] * 3
    groups = ["g0", "g0", "g1", "g1", "g2", "g2"]
    result = leave_one_out_evaluate(X, truth, groups, ["logreg"])
    assert result == {
        "folds": 3,
        "skipped_folds": 0,
        "logreg": {
            "confusion": {"labels": ["A", "B"], "matrix": [[3, 0], [0, 3]]},
            "accuracy": 1.0,
            "macro_f1": 1.0,
            "recall_by_class": {"A": 1.0, "B": 1.0},
        },
    }


def _unseen_class_rows():
    """六条样本、三组：g2 组带一条 C 类（其余组没有）——留出 g2 时训练折没有 C。
    各行互不相同（供行→下标反查）。A 在 (5,0) 区、B 在 (−5,0) 区、C 在 (0,9)。"""
    X = np.array(
        [[5.0, 0.0], [5.1, 0.1], [5.2, 0.1], [-5.1, 0.2], [-4.9, -0.2], [0.0, 9.0]]
    )
    truth = ["A", "A", "A", "B", "B", "C"]
    groups = ["g0", "g0", "g1", "g1", "g2", "g2"]
    return X, truth, groups


def test_fold_with_unseen_heldout_class_is_counted_and_skipped():
    """g2 组带 C 类（其余组没有）：留出 g2 时训练折没有 C→该折计数并跳过、不抛；
    g0／g1 两折照常评估，期望矩阵手算（A 三条、B 一条，全对）。"""
    X, truth, groups = _unseen_class_rows()
    result = leave_one_out_evaluate(X, truth, groups, ["template", "logreg"])
    assert result["folds"] == 3 and result["skipped_folds"] == 1
    for arm in ("template", "logreg"):
        assert result[arm]["confusion"] == {"labels": ["A", "B"], "matrix": [[3, 0], [0, 1]]}
        assert result[arm]["accuracy"] == 1.0
        assert result[arm]["macro_f1"] == 1.0
        assert result[arm]["recall_by_class"] == {"A": 1.0, "B": 1.0}


def test_skipped_fold_samples_stay_in_other_folds_training_sets(monkeypatch):
    """跳过只是"不作为留出折评估"：被跳过组的样本仍是其余各折的训练样本
    （训练集＝除本折留出组以外的全部样本，与无跳过时同一口径）。"""
    X, truth, groups = _unseen_class_rows()
    lookup = _row_index(X)
    seen = []
    real_arm = loo_mod.logreg_arm

    def spy_arm(train_X, train_y, test_X, l2=1.0):
        seen.append(({lookup[tuple(r)] for r in train_X.tolist()}, sorted(train_y)))
        return real_arm(train_X, train_y, test_X, l2=l2)

    monkeypatch.setattr(loo_mod, "logreg_arm", spy_arm)
    leave_one_out_evaluate(X, truth, groups, ["logreg"])
    # 折序 g0、g1（g2 的折被跳过）；两个保留折的训练集都含 g2 的第 4、5 两行。
    assert [s[0] for s in seen] == [{2, 3, 4, 5}, {0, 1, 4, 5}]
    assert [s[1] for s in seen] == [["A", "B", "B", "C"], ["A", "A", "B", "C"]]


def test_class_only_predicted_has_none_recall_and_hand_computed_matrix():
    """跳折后只作为预测出现的类：C 的留出样本全在被跳过的折里，但保留折里有一条
    落在 C 区→C 进 labels（列有计数、行和为 0）→召回记 None；矩阵、准确率、
    macro F1 全部手算。"""
    X = np.array([[5.0, 0.0], [5.1, 0.1], [0.2, 8.8], [-5.0, 0.1], [-4.9, -0.1], [0.0, 9.1]])
    truth = ["A", "A", "A", "B", "B", "C"]
    groups = ["g0", "g0", "g1", "g1", "g2", "g2"]
    result = leave_one_out_evaluate(X, truth, groups, ["template"])
    assert result["folds"] == 3 and result["skipped_folds"] == 1
    arm = result["template"]
    # 留出 g0：训练折的 A 模板被 (0.2, 8.8) 拉到 C 区——(5.0, 0.0) 离 B 模板更近、
    # 判成 B，(5.1, 0.1) 仍判 A；
    # 留出 g1：标 A 的 (0.2, 8.8) 落在 C 模板旁、判成 C，B 判对；g2 跳过。
    assert arm["confusion"] == {"labels": ["A", "B", "C"], "matrix": [[1, 1, 1], [0, 1, 0], [0, 0, 0]]}
    assert arm["accuracy"] == 2 / 4
    # 逐类 F1：A＝2·1·(1/3)/(1+1/3)＝1/2；B＝2·(1/2)·1/(1/2+1)＝2/3；C 零除记 0。
    assert arm["macro_f1"] == pytest.approx(7 / 18)
    assert arm["recall_by_class"] == {"A": pytest.approx(1 / 3), "B": 1.0, "C": None}


def test_all_folds_skipped_reports_none_accuracy_and_macro_f1():
    """三组各只有一类：任一组留出后训练折都缺留出类→三折全跳过、不抛；没有可评估
    的留出样本→混淆矩阵为空、accuracy 与 macro F1 同记 None（零评估不出"测得的"
    数——平台 _macro_f1 对空矩阵给 0.0，那是它的零除口径，不照搬成读数）、各类召回
    为空表；folds 与 skipped_folds 都记 3。"""
    X = np.array([[5.0, 0.0], [5.0, 0.0], [-5.0, 0.0], [-5.0, 0.0], [0.0, 9.0], [0.0, 9.0]])
    truth = ["A", "A", "B", "B", "C", "C"]
    groups = ["g0", "g0", "g1", "g1", "g2", "g2"]
    empty = {
        "confusion": {"labels": [], "matrix": []},
        "accuracy": None,
        "macro_f1": None,
        "recall_by_class": {},
    }
    assert leave_one_out_evaluate(X, truth, groups, ["template", "logreg"]) == {
        "folds": 3,
        "skipped_folds": 3,
        "template": empty,
        "logreg": empty,
    }


@pytest.mark.parametrize("arm", ["template", "logreg"])
def test_all_folds_skipped_single_arm_matches(arm):
    """零评估样本单开一臂同样如此（不靠另一臂牵带）：该臂 macro_f1 is None——与
    accuracy 同口径，不是 0.0、也不是 0。"""
    X = np.array([[5.0, 0.0], [5.0, 0.0], [-5.0, 0.0], [-5.0, 0.0], [0.0, 9.0], [0.0, 9.0]])
    truth = ["A", "A", "B", "B", "C", "C"]
    groups = ["g0", "g0", "g1", "g1", "g2", "g2"]
    result = leave_one_out_evaluate(X, truth, groups, [arm])
    assert list(result) == ["folds", "skipped_folds", arm]
    assert result["folds"] == 3 and result["skipped_folds"] == 3
    reading = result[arm]
    assert reading["accuracy"] is None and reading["macro_f1"] is None
    assert reading["confusion"] == {"labels": [], "matrix": []}
    assert reading["recall_by_class"] == {}


def test_partially_skipped_still_reports_measured_macro_f1():
    """有折被跳过但仍有留出样本被评估：宏 F1 照常是数（与 accuracy 同口径——只有零
    评估才记 None）。三组、每组一条 A 一条 B，第三组另带一条 C：g2 的折因训练折没有
    C 而跳过，g0／g1 两折照常评估——各留出 A、B 一条，共 4 条全对→混淆矩阵
    [[2, 0], [0, 2]]，accuracy＝macro F1＝1.0。"""
    X = np.array(
        [[5.0, 0.0], [-5.0, 0.1], [5.1, -0.1], [-4.9, 0.2], [0.0, 9.0], [0.1, 8.9]]
    )
    truth = ["A", "B", "A", "B", "C", "C"]
    groups = ["g0", "g0", "g1", "g1", "g2", "g2"]
    result = leave_one_out_evaluate(X, truth, groups, ["template", "logreg"])
    assert result["folds"] == 3 and result["skipped_folds"] == 1
    for arm in ("template", "logreg"):
        assert result[arm]["confusion"] == {"labels": ["A", "B"], "matrix": [[2, 0], [0, 2]]}
        assert result[arm]["accuracy"] == 1.0 and result[arm]["macro_f1"] == 1.0
        assert result[arm]["recall_by_class"] == {"A": 1.0, "B": 1.0}


@pytest.mark.parametrize("arms", [["knn"], ["template", "svm"], ["LogReg"], ["template", 7]])
def test_unknown_arm_name_rejected(arms):
    """未知臂名→ValueError，消息点名 arms 与合法取值。"""
    X, truth, groups = _unpack(_six_two_class_three_groups())
    with pytest.raises(ValueError, match="arms 含未知模型臂"):
        leave_one_out_evaluate(X, truth, groups, arms)


@pytest.mark.parametrize("which", ["truth", "groups"])
def test_length_mismatch_rejected(which):
    """features 行数与 truth／groups 长度不一致→ValueError，消息点名两边。"""
    X, truth, groups = _unpack(_six_two_class_three_groups())
    truth, groups = (truth[:5], groups) if which == "truth" else (truth, groups[:5])
    with pytest.raises(ValueError, match=f"features 行数 6 与 {which} 长度 5 不一致"):
        leave_one_out_evaluate(X, truth, groups, ["template", "logreg"])


def test_other_invalid_inputs_rejected():
    """其余非法入参：分组键只有 1 个（留出后训练集为空）、真值不足 2 类、arms 为空、
    分组键类型非法→ValueError（末项由平台 make_group_splits 校验，消息里参数名
    作它的 group_keys）。"""
    X, truth, groups = _unpack(_six_two_class_three_groups())
    with pytest.raises(ValueError, match="groups 仅 1 个不同的组"):
        leave_one_out_evaluate(X, truth, ["g"] * 6, ["template"])
    with pytest.raises(ValueError, match="truth 类别数须 ≥ 2"):
        leave_one_out_evaluate(X, ["A"] * 6, groups, ["logreg"])
    with pytest.raises(ValueError, match="arms 至少须含一个模型臂"):
        leave_one_out_evaluate(X, truth, groups, [])
    with pytest.raises(ValueError, match=r"group_keys\[1\] 必须为 str\|None"):
        leave_one_out_evaluate(X, truth, ["g0", 3, "g0", "g1", "g1", "g2"], ["logreg"])
