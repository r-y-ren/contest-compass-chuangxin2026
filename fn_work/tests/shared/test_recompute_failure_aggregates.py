"""recompute_failure_aggregates 单测（shared，R105）：按 style 分组重算
median/min/max/n_runs——单样式/多样式/偶数中位数/重复 style 合并/空输入；
非法输入（非 list、非 dict 元素、缺或空 style、非数值、bool、NaN/±inf）必须
ValueError 且不静默跳过。数值口径对齐 compare_failure_boundaries。"""
from __future__ import annotations

import math

import pytest

from src.shared.recompute_failure_aggregates import recompute_failure_aggregates


def _entry(style, level):
    """构造 failure_level 事件条目（仅本函数关心的两键）。"""
    return {"style": style, "failure_level_db": level}


def test_single_style_aggregates():
    """① 单样式：奇数条 → 中位数取中间值，min/max 取极值，n_runs 按条目计。"""
    entries = [_entry("GB", 10.0), _entry("GB", 30.0), _entry("GB", 20.0)]
    result = recompute_failure_aggregates(entries)
    assert result == {
        "GB": {"median_db": 20.0, "min_db": 10.0, "max_db": 30.0, "n_runs": 3}
    }
    # 输出键名严格（不多不少）。
    assert set(result["GB"]) == {"median_db", "min_db", "max_db", "n_runs"}


def test_multiple_styles_grouped_independently():
    """② 多样式分组：各样式独立求统计，偶数条中位数取中间两值均值。"""
    entries = [
        _entry("A", 10.0),
        _entry("B", 5.0),
        _entry("A", 30.0),
        _entry("B", 15.0),
        _entry("B", 40.0),
    ]
    result = recompute_failure_aggregates(entries)
    assert result == {
        "A": {"median_db": 20.0, "min_db": 10.0, "max_db": 30.0, "n_runs": 2},
        "B": {"median_db": 15.0, "min_db": 5.0, "max_db": 40.0, "n_runs": 3},
    }


def test_even_count_median_is_mean_of_middle_values():
    """②b 偶数条：statistics.median 口径 = 中间两值均值（与 compare_failure_boundaries 同源）。"""
    entries = [_entry("A", 1.0), _entry("A", 2.0), _entry("A", 3.0), _entry("A", 10.0)]
    result = recompute_failure_aggregates(entries)
    assert result["A"]["median_db"] == pytest.approx(2.5)
    assert result["A"]["n_runs"] == 4


def test_repeated_style_merged_into_one_group():
    """③ 重复 style 合并：分散出现的同 style 条目进同一分组，n_runs 为总有效条目数。"""
    entries = [
        _entry("A", 1),
        _entry("B", 100),
        _entry("A", 3),
        _entry("A", 2),
    ]
    result = recompute_failure_aggregates(entries)
    assert result["A"] == {
        "median_db": 2,
        "min_db": 1,
        "max_db": 3,
        "n_runs": 3,
    }
    assert result["B"]["n_runs"] == 1
    assert list(result) == ["A", "B"]  # 按首次出现顺序，不丢样式


def test_empty_list_returns_empty_dict():
    """④ 空 list → {}（无数据不等于错误）。"""
    assert recompute_failure_aggregates([]) == {}


def test_int_levels_accepted():
    """⑤ int 电平合法（有限数值），聚合保持原数值口径。"""
    result = recompute_failure_aggregates([_entry("A", 5), _entry("A", 7)])
    assert result["A"] == {
        "median_db": 6.0,
        "min_db": 5,
        "max_db": 7,
        "n_runs": 2,
    }


@pytest.mark.parametrize("bad_entries", [None, {}, (), "entries", 3.5])
def test_non_list_rejected(bad_entries):
    """⑥ 输入非 list（None/dict/tuple/str/float）→ ValueError。"""
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates(bad_entries)
    assert "list" in str(exc_info.value)


@pytest.mark.parametrize("bad_element", [None, ("A", 1.0), ["A", 1.0], "A", 7])
def test_non_dict_element_rejected(bad_element):
    """⑦ 元素非 dict → ValueError（点名下标，不静默跳过）。"""
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates([_entry("A", 1.0), bad_element])
    assert "entries[1]" in str(exc_info.value)
    assert "dict" in str(exc_info.value)


@pytest.mark.parametrize("bad_style", [None, 123, 1.0, "", "   ", ["A"]])
def test_missing_or_invalid_style_rejected(bad_style):
    """⑧ style 缺失/非 str/空白 → ValueError（不静默跳过）。"""
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates([_entry(bad_style, 10.0)])
    assert "entries[0]" in str(exc_info.value)
    assert "style" in str(exc_info.value)


def test_entry_missing_style_key_rejected():
    """⑧b 条目完全没有 style 键 → ValueError（按缺失处理）。"""
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates([{"failure_level_db": 10.0}])
    assert "style" in str(exc_info.value)


@pytest.mark.parametrize(
    "bad_level",
    [
        None,
        "unknown",
        "",
        [10.0],
        {"db": 10.0},
        object(),
    ],
)
def test_non_numeric_level_rejected(bad_level):
    """⑨ failure_level_db 非数值（None/'unknown'/容器/对象）→ ValueError；
    与 compare_failure_boundaries 的 unknown 静默计数不同，本函数按规约拒绝。"""
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates([_entry("A", bad_level)])
    assert "entries[0]" in str(exc_info.value)
    assert "failure_level_db" in str(exc_info.value)


def test_missing_level_key_rejected():
    """⑨b 条目缺 failure_level_db 键 → ValueError。"""
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates([{"style": "A"}])
    assert "failure_level_db" in str(exc_info.value)


@pytest.mark.parametrize("bad_level", [True, False])
def test_bool_level_rejected(bad_level):
    """⑩ bool 是 int 子类但不算数值：True/False 拒（对齐全仓 _is_real 口径）。"""
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates([_entry("A", bad_level)])
    assert "failure_level_db" in str(exc_info.value)


@pytest.mark.parametrize("bad_level", [math.nan, math.inf, -math.inf])
def test_nan_or_inf_level_rejected(bad_level):
    """⑪ NaN/±inf 非有限 → ValueError，不得进入 median/min/max。"""
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates([_entry("A", bad_level)])
    assert "failure_level_db" in str(exc_info.value)


def test_invalid_entry_after_valid_ones_still_raises():
    """⑫ 已积累合法分组的后续条目非法 → 整体 ValueError（不部分返回）。"""
    entries = [_entry("A", 1.0), _entry("B", 2.0), _entry("A", "unknown")]
    with pytest.raises(ValueError) as exc_info:
        recompute_failure_aggregates(entries)
    assert "entries[2]" in str(exc_info.value)
