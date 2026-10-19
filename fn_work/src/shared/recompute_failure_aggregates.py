"""失效电平聚合重算（共享，R105）——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

按 ``style`` 分组从 failure_level 事件条目重算失效电平聚合：

- 输入须为 list，元素须为 dict；``style`` 须为非空 str；``failure_level_db``
  须为有限数值（int/float 且非 bool——bool 是 int 子类，电平口径拒；NaN/±inf
  拒）。缺失或非法一律 :class:`ValueError`，**不静默跳过**；
- 分组内 ``median_db`` = ``statistics.median``、``min_db``/``max_db`` 取极值、
  ``n_runs`` = 该样式有效条目数（按条目计，非轮次数）——数值口径与
  compare_failure_boundaries 同源；
- 重复 ``style`` 的条目合并入同一分组统计；空 list → ``{}``；
- 纯计算：不读文件、不做频点维、不产结论文案。输出键名严格为
  ``{style: {'median_db', 'min_db', 'max_db', 'n_runs'}}``。
"""
from __future__ import annotations

import math
import statistics

__all__ = ["recompute_failure_aggregates"]


def _is_finite_number(value: object) -> bool:
    """有限数值判定：int/float 且非 bool；float 须 math.isfinite（NaN/±inf 拒）。

    bool 先拒（``True``/``False`` 是 int 子类，不得被当作 1/0 计入失效电平）；
    超大 int 数学上有限，直接接受（不转 float，避免溢出误判）。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    return True


def recompute_failure_aggregates(entries: list) -> dict:
    """按 style 分组重算失效电平 median/min/max/n_runs（R105）。

    Args:
        entries: failure_level 事件条目 list[dict]，每条含 ``style``（非空 str）
            与 ``failure_level_db``（有限数值，int/float，非 bool；NaN/±inf 拒）。

    Returns:
        dict: ``{style: {'median_db': float|int, 'min_db': float|int,
        'max_db': float|int, 'n_runs': int}}``。空输入返回 ``{}``；重复 style
        合并统计，``n_runs`` 为该样式有效条目数（按条目计，非轮次数）。

    Raises:
        ValueError: ``entries`` 非 list；元素非 dict；``style`` 缺失/非 str/
            空白；``failure_level_db`` 缺失/非数值/bool/NaN/±inf。
    """
    if not isinstance(entries, list):
        raise ValueError(
            f"entries 必须为 list，实际 {type(entries).__name__}: {entries!r}"
        )

    levels_by_style: dict[str, list[int | float]] = {}
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(
                f"entries[{idx}] 必须为 dict，实际 {type(entry).__name__}: {entry!r}"
            )
        style = entry.get("style")
        if not isinstance(style, str) or not style.strip():
            raise ValueError(
                f"entries[{idx}] 缺有效 style（须非空 str），实际: {style!r}"
            )
        level = entry.get("failure_level_db")
        if not _is_finite_number(level):
            raise ValueError(
                f"entries[{idx}] failure_level_db 须为有限数值"
                f"（int/float 且非 bool，拒 NaN/±inf），实际: {level!r}"
            )
        levels_by_style.setdefault(style, []).append(level)

    return {
        style: {
            "median_db": statistics.median(levels),
            "min_db": min(levels),
            "max_db": max(levels),
            "n_runs": len(levels),
        }
        for style, levels in levels_by_style.items()
    }
