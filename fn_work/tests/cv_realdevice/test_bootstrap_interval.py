"""bootstrap_interval 单测（R186）：合成标签序列（无硬件、不依赖不入库真数据）——两套重采样
单位、固定种子确定性、与探针 boot() 同口径的下标序列、百分位口径与非法输入。被测实现口径见
src/cv_realdevice/bootstrap_interval.py 模块 docstring。
"""
from __future__ import annotations

import numpy as np
import pytest

from src.cv_realdevice.bootstrap_interval import bootstrap_interval
from src.grouped_cv_evaluate.grouped_cv_evaluate import _confusion_matrix, _macro_f1

_SIX = ("sweep", "tone", "chirp", "bandlimited_noise", "partial_band", "pulse")


def _mixed():
    """六类各 3 条、错 4 条的混合序列（真值, 预测）——两类指标都有取值散布。"""
    truth = list(_SIX) * 3
    predicted = list(truth)
    for position, wrong in ((1, "chirp"), (7, "bandlimited_noise"), (11, "pulse"), (16, "tone")):
        predicted[position] = wrong
    return truth, predicted


# --- 退化序列：全对／全错 ---


def test_bootstrap_all_correct_interval_is_unit():
    """全对序列：准确率与宏 F1 的区间均为 [1, 1]（每次重采样都全对）。"""
    truth = ["tone"] * 10
    assert bootstrap_interval(truth, list(truth)) == {
        "accuracy_ci95": [1.0, 1.0],
        "macro_f1_ci95": [1.0, 1.0],
    }


def test_bootstrap_all_correct_multiclass_counts_absent_class_as_zero():
    """六类全对：准确率 [1, 1]；宏 F1 下界 <1——标签集固定为真值∪预测，某次重采样
    整类缺席时该类 F1 记 0 计入分母（平台 _macro_f1 零除口径，不另造）。"""
    truth = list(_SIX) * 3
    result = bootstrap_interval(truth, list(truth))
    assert result["accuracy_ci95"] == [1.0, 1.0]
    assert result["macro_f1_ci95"][1] == 1.0
    assert 0.6667 <= result["macro_f1_ci95"][0] < 1.0


def test_bootstrap_all_wrong_interval_is_zero():
    """全错序列（预测整体错一类）：区间均为 [0, 0]——宏 F1 的零除类记 0 计入分母。"""
    truth = list(_SIX) * 3
    predicted = [_SIX[(i + 1) % 6] for i in range(18)]
    assert bootstrap_interval(truth, predicted) == {
        "accuracy_ci95": [0.0, 0.0],
        "macro_f1_ci95": [0.0, 0.0],
    }


# --- 确定性（固定种子） ---


def test_bootstrap_same_seed_bitwise_identical():
    """同输入两次结果逐位相同（repr 亦同）；区间落在 [0, 1] 内且下界 ≤ 上界。"""
    truth, predicted = _mixed()
    first = bootstrap_interval(truth, predicted)
    for _ in range(2):
        again = bootstrap_interval(truth, predicted)
        assert again == first
        assert repr(again) == repr(first)
    assert list(first) == ["accuracy_ci95", "macro_f1_ci95"]
    for lo, hi in first.values():
        assert 0.0 <= lo <= hi <= 1.0
        assert all(type(bound) is float for bound in (lo, hi))


def test_bootstrap_group_level_same_seed_bitwise_identical():
    """组级重采样同样固定种子确定：同输入两次逐位相同。"""
    truth, predicted = _mixed()
    groups = [f"cfg{i % 5}" for i in range(18)]
    first = bootstrap_interval(truth, predicted, seed=7, groups=groups)
    again = bootstrap_interval(truth, predicted, seed=7, groups=groups)
    assert again == first
    assert repr(again) == repr(first)


def test_bootstrap_changing_seed_changes_the_draw():
    """换种子可以不同：单次重采样即一次随机抽样——8 个种子的结果不止一种。"""
    truth, predicted = _mixed()
    outcomes = {
        repr(bootstrap_interval(truth, predicted, resamples=1, seed=seed))
        for seed in range(8)
    }
    assert len(outcomes) >= 2


# --- 口径锚：与探针 part_a_cv.py 的 boot() 同一套下标序列 ---


def test_bootstrap_recording_level_resamples_indices_with_replacement():
    """录音级口径锚（resamples=1 即首个重采样）：下标取
    np.random.default_rng(seed).integers(0, n, n)——对下标有放回抽 n 个；宏 F1 经
    平台 _confusion_matrix／_macro_f1（标签集=真值∪预测排序）。"""
    truth, predicted = _mixed()
    truth_arr = np.asarray(truth)
    pred_arr = np.asarray(predicted)
    labels = sorted(set(truth) | set(predicted))
    for seed in (0, 3):
        idx = np.random.default_rng(seed).integers(0, len(truth), len(truth))
        pairs = [(truth[i], predicted[i]) for i in idx]
        expected = {
            "accuracy_ci95": [round(float(np.mean(truth_arr[idx] == pred_arr[idx])), 4)] * 2,
            "macro_f1_ci95": [round(_macro_f1(_confusion_matrix(pairs, labels)), 4)] * 2,
        }
        assert bootstrap_interval(truth, predicted, resamples=1, seed=seed) == expected


def test_bootstrap_group_level_merges_whole_groups():
    """组级口径锚（resamples=1）：组表按组名排序，对组有放回抽 G 个、被选中的组整组并入。"""
    truth = ["a", "a", "b", "b", "b"]
    predicted = ["a", "x", "b", "b", "y"]
    groups = np.asarray(["g2", "g2", "g1", "g1", "g1"])  # 组名序 g1<g2，成员数 3／2 不等
    members = [np.flatnonzero(groups == name) for name in ("g1", "g2")]
    seed = 5
    pick = np.random.default_rng(seed).integers(0, 2, 2)
    idx = np.concatenate([members[j] for j in pick])
    expected = round(float((np.asarray(truth)[idx] == np.asarray(predicted)[idx]).mean()), 4)
    result = bootstrap_interval(truth, predicted, resamples=1, seed=seed, groups=groups)
    assert result["accuracy_ci95"] == [expected] * 2


def test_bootstrap_group_level_takes_only_whole_group_values():
    """两组各两条、一组全对一组全错：组级重采样的准确率只可能取 0／0.5／1（整组并入——
    按条重采样才会出 0.25／0.75），区间端点自然也只落在这三值上；2000 次里两组都
    被单独抽到过 → 下界 0、上界 1。"""
    truth = ["a", "a", "b", "b"]
    predicted = ["a", "a", "c", "c"]
    grouped = bootstrap_interval(truth, predicted, seed=0, groups=["g1", "g1", "g2", "g2"])
    assert set(grouped["accuracy_ci95"]) <= {0.0, 0.5, 1.0}
    assert grouped["accuracy_ci95"] == [0.0, 1.0]


def test_bootstrap_group_level_differs_from_recording_level():
    """六组各两条（四组全对、两组全错）：组级准确率 k/6、k~Bin(6, 2/3)——2.5 百分位
    2/6（F(1/6)=0.018<0.025≤F(2/6)=0.100）、97.5 百分位 1（F(5/6)=0.912）；同一数据按
    录音级（不给 groups）k/12、k~Bin(12, 2/3)——5/12 与 11/12。两套单位区间不同。"""
    truth = ["a"] * 8 + ["b"] * 4
    predicted = ["a"] * 8 + ["c"] * 4
    groups = [f"g{i // 2}" for i in range(12)]
    grouped = bootstrap_interval(truth, predicted, resamples=8000, seed=0, groups=groups)
    assert grouped["accuracy_ci95"] == [0.3333, 1.0]
    per_item = bootstrap_interval(truth, predicted, resamples=8000, seed=0)
    assert per_item["accuracy_ci95"] == [0.4167, 0.9167]


def test_bootstrap_uses_2p5_and_97p5_percentiles():
    """百分位口径：40 条对 20 条——准确率 k/40、k~Bin(40, 0.5)。2.5／97.5 百分位是
    第 14／26 个次序统计量（F(13)=0.019<0.025≤F(14)=0.040；对称上侧）→ [0.35, 0.65]；
    换成 5／95 则是第 15／25 个 → [0.375, 0.625]。"""
    truth = ["a"] * 20 + ["b"] * 20
    predicted = ["a"] * 40
    result = bootstrap_interval(truth, predicted, resamples=8000, seed=0)
    assert result["accuracy_ci95"] == [0.35, 0.65]


def test_bootstrap_accepts_ndarray_labels():
    """ndarray 标签与 list 标签同结果。"""
    truth, predicted = _mixed()
    expected = bootstrap_interval(truth, predicted)
    assert bootstrap_interval(np.asarray(truth), np.asarray(predicted)) == expected


# --- 非法输入 ---


@pytest.mark.parametrize(
    "kwargs",
    [
        {"resamples": 0},
        {"resamples": -5},
        {"resamples": True},
        {"resamples": 2.0},
        {"seed": "x"},
        {"seed": True},
    ],
)
def test_bootstrap_rejects_bad_resamples_and_seed(kwargs):
    """resamples 非正 int（bool／float 拒）与 seed 非 int → ValueError。"""
    truth, predicted = _mixed()
    with pytest.raises(ValueError):
        bootstrap_interval(truth, predicted, **kwargs)


def test_bootstrap_rejects_length_mismatch_empty_and_group_mismatch():
    """truth 与 predicted 长度不一致／序列为空／groups 给了但长度不一致 → ValueError。"""
    truth, predicted = _mixed()
    with pytest.raises(ValueError, match="长度不一致"):
        bootstrap_interval(truth, predicted[:-1])
    with pytest.raises(ValueError, match="为空"):
        bootstrap_interval([], [])
    with pytest.raises(ValueError, match="长度"):
        bootstrap_interval(truth, predicted, groups=[f"g{i % 3}" for i in range(17)])
