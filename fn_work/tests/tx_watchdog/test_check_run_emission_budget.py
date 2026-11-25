"""check_run_emission_budget 单测（R178、演进轮⑭ B100）：未超限／恰等于上限（超限）／
超过上限三种判定、total_s 的求和与类型、三个入参各自的非法取值（bool、负数、NaN、
±inf、非数、None；run_limit_s 另含 0）→ValueError 且消息点名参数并带收到的值。

纯函数：无硬件、无线程、无文件。
"""
from __future__ import annotations

import math

import pytest

from src.tx_watchdog.check_run_emission_budget import check_run_emission_budget

#: 非法取值样本（三个入参共用）：bool、负数、NaN、±inf、非数、None。
_BAD_COMMON = [
    True,
    False,
    -0.1,
    -1,
    math.nan,
    math.inf,
    -math.inf,
    "1",
    None,
]
#: run_limit_s 另拒 0（非正）——与 _BAD_COMMON 合成上限参数的非法样本。
_BAD_LIMIT = [0, 0.0] + _BAD_COMMON


@pytest.mark.parametrize(
    ("emitted_s", "level_elapsed_s", "run_limit_s", "exceeded", "total_s"),
    [
        (1.0, 2.0, 10.0, False, 3.0),  # 未超限
        (0.0, 0.0, 10.0, False, 0.0),  # 零账面
        (5.0, 5.0, 10.0, True, 10.0),  # 恰等于上限：算超限
        (0.0, 3.0, 3.0, True, 3.0),  # 本档时长恰达上限：算超限
        (8.5, 3.0, 10.0, True, 11.5),  # 超过上限
    ],
)
def test_check_run_emission_budget_verdict(
    emitted_s: float,
    level_elapsed_s: float,
    run_limit_s: float,
    exceeded: bool,
    total_s: float,
) -> None:
    """三种判定：exceeded 为 bool、恰等于上限算超限。"""
    result = check_run_emission_budget(emitted_s, level_elapsed_s, run_limit_s)

    assert result == {"exceeded": exceeded, "total_s": total_s}
    assert type(result["exceeded"]) is bool
    assert type(result["total_s"]) is float


def test_check_run_emission_budget_key_order() -> None:
    """返回键序：exceeded 在前、total_s 在后，且只有这两键。"""
    result = check_run_emission_budget(1.0, 2.0, 10.0)

    assert list(result) == ["exceeded", "total_s"]


def test_check_run_emission_budget_total_is_sum() -> None:
    """total_s＝emitted_s＋level_elapsed_s：int 入参也转成 float 相加。"""
    assert check_run_emission_budget(2, 3, 10)["total_s"] == 5.0
    assert type(check_run_emission_budget(2, 3, 10)["total_s"]) is float
    # 小数相加按浮点实际值逐位相等（不取整、不截断）。
    assert check_run_emission_budget(0.1, 0.2, 1.0)["total_s"] == 0.1 + 0.2
    assert check_run_emission_budget(0.1, 0.2, 1.0)["total_s"] == pytest.approx(0.3)


def test_check_run_emission_budget_int_limit() -> None:
    """int 型上限照常参与比较（恰等于上限仍算超限）。"""
    assert check_run_emission_budget(7, 3, 10) == {"exceeded": True, "total_s": 10.0}
    assert check_run_emission_budget(7, 2, 10) == {"exceeded": False, "total_s": 9.0}


@pytest.mark.parametrize("value", _BAD_COMMON, ids=repr)
def test_check_run_emission_budget_bad_emitted(value: object) -> None:
    """emitted_s 非法→ValueError，消息点名 emitted_s 并带收到的值。"""
    with pytest.raises(ValueError) as excinfo:
        check_run_emission_budget(value, 0.0, 10.0)

    message = str(excinfo.value)
    assert "emitted_s" in message
    assert repr(value) in message


@pytest.mark.parametrize("value", _BAD_COMMON, ids=repr)
def test_check_run_emission_budget_bad_level_elapsed(value: object) -> None:
    """level_elapsed_s 非法→ValueError，消息点名 level_elapsed_s 并带收到的值。"""
    with pytest.raises(ValueError) as excinfo:
        check_run_emission_budget(0.0, value, 10.0)

    message = str(excinfo.value)
    assert "level_elapsed_s" in message
    assert repr(value) in message


@pytest.mark.parametrize("value", _BAD_LIMIT, ids=repr)
def test_check_run_emission_budget_bad_run_limit(value: object) -> None:
    """run_limit_s 非法（另含 0）→ValueError，消息点名 run_limit_s 并带收到的值。"""
    with pytest.raises(ValueError) as excinfo:
        check_run_emission_budget(0.0, 0.0, value)

    message = str(excinfo.value)
    assert "run_limit_s" in message
    assert repr(value) in message
