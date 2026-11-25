"""失效判据纯函数（默认 PER≥10%，EN 300 328 口径）——重写规约与签名意图详见 fn_docs/responsibility.md。

判据语义（样本不足不判失效——保守继续测试）：
- ``per >= threshold`` → failed=True，basis='per_threshold'（≥ 口径，恰等判失效）；
- ``available`` False / ``per`` None / ``n_total`` 0 → failed=False，basis='insufficient_samples'；
- ``per < threshold`` → failed=False，basis='per_threshold'。

可判帧门槛（演进轮⑭ B99（R174）；仅 ``judged`` 入参给定时生效，缺省时上述判定与六键输出逐位不变）：
真串口链帧数口径下 ``min_judged = ceil(0.8 × min_frames)``（min_frames=10 → 8），由调用方算出经
``judged={'n_judged', 'min_judged'}`` 传入（可判帧数不入 per_result）：
- ``n_judged < min_judged`` → failed=False，basis='insufficient_judged_frames'，comparable=False，
  该档不参与失效判定（先于样本不足判定）；
- ``n_judged >= min_judged`` → 走上述既有判定并追加 comparable／incomparable_reason：
  basis='per_threshold' → comparable=True；basis='insufficient_samples' → comparable=False、
  incomparable_reason='insufficient_samples'；
- sim 样本数口径不传 ``judged``，判定与读数逐位相同。
"""
from __future__ import annotations

import math


def check_failure(per_result: dict, threshold: float = 0.10, *, judged: dict | None = None) -> dict:
    """失效判据评估：窗口 PER 聚合对阈值比较，返回 失效/未失效+依据。

    Args:
        per_result: compute_per 口径的窗口聚合 ``{'per', 'n_error', 'n_total',
            'window', 'available', 'samples_note'}``，或直接最小形状
            ``{'per': float|None, 'n_total': int, 'available': bool}``；
            仅 ``per`` 键必填（缺 ``n_total`` 视 0、缺 ``available`` 视 True）。
        threshold: 失效阈值，域 (0, 1]，默认 0.10（EN 300 328 口径）。
        judged: 仅关键字可选入参，可判帧口径 ``{'n_judged': int, 'min_judged': int}``
            （恰含两键、两值均非负 int，bool 拒）；真串口链帧数口径下
            ``min_judged = ceil(0.8 × min_frames)``（min_frames=10 → 8），
            可判帧数由调用方另算传入、不入 per_result（演进轮⑭ B99（R174））。
            缺省 None（sim 样本数口径）：走既有判定，输出六键逐位不变。

    Returns:
        dict: ``judged`` 缺省 → ``{'failed': bool, 'basis': 'per_threshold'|'insufficient_samples',
        'per': float|None, 'threshold': float, 'n_total': int, 'detail': str}``；
        ``judged`` 给定 → 在上述六键上追加 ``'comparable': bool,
        'incomparable_reason': str|None`` 共八键，basis 多一取值 'insufficient_judged_frames'：
        可判帧不足 → failed=False、comparable=False、
        incomparable_reason='insufficient_judged_frames'；可判帧够 → basis='per_threshold'
        时 comparable=True／incomparable_reason=None，basis='insufficient_samples' 时
        comparable=False／incomparable_reason='insufficient_samples'；
        ``detail`` 文案含 per/threshold/n_total 数值（可判帧不足时含 n_judged/min_judged）。

    Raises:
        ValueError: threshold 为 bool/非数值/NaN/域外 (0,1]；per_result 非 dict
            或缺 ``per`` 键；per 为 bool/非数值/NaN/数值时域外 [0,1]；judged 非 dict／
            键集非恰含 n_judged 与 min_judged／任一值不是非负 int（bool 拒；
            校验在既有入参校验之后、判定之前）。
    """
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        raise ValueError(
            f"threshold must be a number in (0, 1], got {type(threshold).__name__}: {threshold!r}"
        )
    if math.isnan(threshold) or not (0 < threshold <= 1):
        raise ValueError(f"threshold must be in (0, 1], got {threshold!r}")

    if not isinstance(per_result, dict):
        raise ValueError(
            f"per_result must be dict, got {type(per_result).__name__}: {per_result!r}"
        )
    if "per" not in per_result:
        raise ValueError(f"per_result must contain 'per' key, got keys: {sorted(per_result)}")

    per = per_result["per"]
    if per is not None:
        if isinstance(per, bool) or not isinstance(per, (int, float)):
            raise ValueError(f"per must be float|None in [0, 1], got {type(per).__name__}: {per!r}")
        if math.isnan(per) or not (0 <= per <= 1):
            raise ValueError(f"per must be in [0, 1] when numeric, got {per!r}")

    if judged is not None:
        if not isinstance(judged, dict):
            raise ValueError(
                f"judged must be dict, got {type(judged).__name__}: {judged!r}"
            )
        if set(judged) != {"n_judged", "min_judged"}:
            # key=repr：键类型混杂时排序也不抛 TypeError，拒绝路径恒为 ValueError
            raise ValueError(
                f"judged must contain exactly keys ['n_judged', 'min_judged'], "
                f"got keys: {sorted(judged, key=repr)}"
            )
        for key in ("n_judged", "min_judged"):
            value = judged[key]
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(
                    f"judged[{key!r}] must be int >= 0, got {type(value).__name__}: {value!r}"
                )
            if value < 0:
                raise ValueError(f"judged[{key!r}] must be int >= 0, got {value!r}")

    n_total = per_result.get("n_total", 0)
    available = per_result.get("available", True)

    if judged is not None and judged["n_judged"] < judged["min_judged"]:
        n_judged, min_judged = judged["n_judged"], judged["min_judged"]
        return {
            "failed": False,
            "basis": "insufficient_judged_frames",
            "per": per,
            "threshold": float(threshold),
            "n_total": n_total,
            "detail": (
                f"insufficient_judged_frames: n_judged={n_judged} < min_judged={min_judged}"
                f"——可判帧不足不判失效，本档不参与失效判定"
            ),
            "comparable": False,
            "incomparable_reason": "insufficient_judged_frames",
        }

    if (not available) or (per is None) or (n_total == 0):
        result = {
            "failed": False,
            "basis": "insufficient_samples",
            "per": per,
            "threshold": float(threshold),
            "n_total": n_total,
            "detail": (
                f"insufficient_samples: available={available}, per={per!r}, "
                f"n_total={n_total}——样本不足不判失效，保守继续测试"
            ),
        }
        if judged is not None:
            result["comparable"] = False
            result["incomparable_reason"] = "insufficient_samples"
        return result

    failed = per >= threshold
    result = {
        "failed": failed,
        "basis": "per_threshold",
        "per": per,
        "threshold": float(threshold),
        "n_total": n_total,
        "detail": (
            f"per={per:.4g} {'>=' if failed else '<'} threshold={threshold:.4g} "
            f"(n_total={n_total}) -> {'失效' if failed else '未失效'}（EN 300 328 口径）"
        ),
    }
    if judged is not None:
        result["comparable"] = True
        result["incomparable_reason"] = None
    return result
