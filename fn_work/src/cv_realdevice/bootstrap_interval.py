"""录音级／组级自助区间：准确率与宏 F1 的 95% 区间（固定种子，R186）——重写规约与签名意图详见 fn_docs/responsibility.md。

两套重采样单位（与 2026-11-24 的 /tmp 探针 part_a_cv.py 的 boot() 同口径）：
- 录音级（groups 不给）：对逐条下标有放回重采样——每次抽 n 个下标（n＝序列长）；
- 组级（groups 给了，如配置级）：对"组"有放回重采样——每次抽 G 个组（G＝组数），
  被选中的组整组并入（各组条数不等时每次并入的条数不同，准确率按当次条数算）。

每次重采样出准确率与宏 F1，各取 2.5／97.5 百分位（保留 4 位小数，快照稳定）。
宏 F1 只读复用平台 grouped_cv_evaluate 模块的 _confusion_matrix／_macro_f1：标签集＝
真值与预测里出现过的类的并集、排序（与 grouped_cv_evaluate 汇总口径一致）；某次
重采样里某类缺失时零除记 0 并计入分母——平台函数既有口径，不另造。随机源
np.random.default_rng(seed)：同输入两次结果逐位相同。

〔B106 签名微调〕脚手架桩原为 (correct, truth, …)——只有逐条对错算不出宏 F1；改为收
(truth, predicted)，另增 groups（配置级整组重采样）——记账见
fn_docs/implementation/tracker.md B106 Ruling①。
"""
from __future__ import annotations

import numpy as np

from src.grouped_cv_evaluate.grouped_cv_evaluate import _confusion_matrix, _macro_f1

__all__ = ["bootstrap_interval"]

#: 95% 区间取的两个百分位。
_CI_PERCENTILES = (2.5, 97.5)


def _as_sequence(values, name: str) -> np.ndarray:
    """标签／分组键序列 → 一维数组（str 标量、多维、不可成数组 → ValueError）。"""
    if isinstance(values, str):
        raise ValueError(f"{name} 须为序列，得到 str")
    try:
        arr = np.asarray(values)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 须为一维序列: {exc}") from exc
    if arr.ndim != 1:
        raise ValueError(f"{name} 须为一维序列，实际 ndim={arr.ndim}")
    return arr


def bootstrap_interval(
    truth, predicted, resamples: int = 2000, seed: int = 0, *, groups=None
) -> dict:
    """自助 95% 区间：准确率与宏 F1（固定种子，确定性）。

    输入:
        truth／predicted: 等长的标签序列（list／tuple／ndarray）；
        resamples: 重采样次数（正 int，bool 拒）；
        seed: 随机种子（int）——np.random.default_rng(seed)；
        groups: 分组键序列（可选；给了即组级重采样——对组有放回、整组并入）。
    输出:
        {'accuracy_ci95': [lo, hi], 'macro_f1_ci95': [lo, hi]}——各为 2.5／97.5
        百分位、保留 4 位小数的 Python float。
    错误:
        ValueError —— truth 与 predicted 长度不一致／序列为空／groups 给了但长度
            不一致／resamples 非正 int（bool 拒）／seed 非 int；种子越界等由
            numpy 原样上抛。
    """
    truth_arr = _as_sequence(truth, "truth").astype(str)
    pred_arr = _as_sequence(predicted, "predicted").astype(str)
    if truth_arr.size != pred_arr.size:
        raise ValueError(
            f"truth 与 predicted 长度不一致: {truth_arr.size} vs {pred_arr.size}"
        )
    if truth_arr.size == 0:
        raise ValueError("truth 与 predicted 序列为空")
    if (
        isinstance(resamples, bool)
        or not isinstance(resamples, (int, np.integer))
        or resamples <= 0
    ):
        raise ValueError(f"resamples 须为正 int，得到 {resamples!r}")
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
        raise ValueError(f"seed 须为 int，得到 {seed!r}")
    # 组级单位：组表按组名排序（探针同款 np.unique），逐组记成员下标——重采样时整组并入。
    group_members = None
    if groups is not None:
        group_arr = _as_sequence(groups, "groups")
        if group_arr.size != truth_arr.size:
            raise ValueError(
                f"groups 长度 {group_arr.size} 与 truth 长度 {truth_arr.size} 不一致"
            )
        group_members = [
            np.flatnonzero(group_arr == group) for group in np.unique(group_arr)
        ]

    truth_list = truth_arr.tolist()
    pred_list = pred_arr.tolist()
    correct = truth_arr == pred_arr
    labels = sorted(set(truth_list) | set(pred_list))
    n = int(truth_arr.size)

    def _one(idx: np.ndarray) -> tuple[float, float]:
        """一次重采样的 (准确率, 宏 F1)——宏 F1 只读复用平台的混淆矩阵与宏 F1 函数。"""
        pairs = [(truth_list[i], pred_list[i]) for i in idx]
        return float(np.mean(correct[idx])), _macro_f1(_confusion_matrix(pairs, labels))

    rng = np.random.default_rng(seed)
    accs: list[float] = []
    f1s: list[float] = []
    for _ in range(resamples):
        if group_members is None:  # 录音级：对下标有放回抽 n 个
            idx = rng.integers(0, n, n)
        else:  # 组级：对组有放回抽 G 个，被选中的组整组并入
            pick = rng.integers(0, len(group_members), len(group_members))
            idx = np.concatenate([group_members[j] for j in pick])
        acc, f1 = _one(idx)
        accs.append(acc)
        f1s.append(f1)
    return {
        "accuracy_ci95": [
            round(float(np.percentile(accs, pct)), 4) for pct in _CI_PERCENTILES
        ],
        "macro_f1_ci95": [
            round(float(np.percentile(f1s, pct)), 4) for pct in _CI_PERCENTILES
        ],
    }
