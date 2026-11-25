"""wilson_interval 单测（R176，演进轮⑭ B99 波 A）：已知值对照／n=0 得 [None, None]／端点恰等／
对称、随 k 单调、同样本比例下样本越多越窄／置信水平越高越宽／非法入参拒收。

已知值表的参考值是外部独立算好后抄进来的，本文件不自写一份 Wilson 公式自证：整数 k
的出自 scipy.stats.binomtest(k, n).proportion_ci(method="wilson")（12 位有效数字）；实数
k 的由「二次方程求根」这一代数上不同的写法独立算出。纯函数直测，不碰硬件、不落盘。
"""
from __future__ import annotations

import math
import re

import pytest

from src.shared.wilson_interval import wilson_interval

#: 已知值对照表（整数 k）：(k, n, confidence, [下限, 上限])——参考值出自 scipy 的
#: binomtest 比例区间（Wilson 法）；端点的 0／1 是夹紧后的值。
_KNOWN_INT = [
    (0, 10, 0.95, [0.0, 0.277532799863]),
    (0, 28, 0.95, [0.0, 0.120643304766]),
    (28, 28, 0.95, [0.879356695234, 1.0]),
    (1, 10, 0.95, [0.0178762130951, 0.404150026795]),
    (3, 29, 0.95, [0.0358148913507, 0.263850810908]),
    (5, 50, 0.95, [0.0434757649319, 0.213602314375]),
    (0, 250, 0.95, [0.0, 0.0151332994954]),
    (12, 100, 0.95, [0.0699940643702, 0.198120994267]),
    (2, 7, 0.9, [0.0995658435623, 0.591332454489]),
    (1, 10, 0.99, [0.011851503411, 0.507231771233]),
    (99, 100, 0.99, [0.920198871465, 0.998824854573]),
    (10, 10, 0.95, [0.722467200137, 1.0]),
    (1, 3, 0.8, [0.105775636122, 0.67881735217]),
]

#: 已知值对照表（实数 k——帧级口径的「等效命中数」）：(k, n, confidence, [下限, 上限])。
_KNOWN_REAL = [
    (0.4, 10, 0.95, [0.00348337704111, 0.331846798833]),
    (0.05, 10, 0.95, [6.34424263799e-05, 0.284694029438]),
    (0.2, 7, 0.95, [0.00135191703386, 0.389873921743]),
    (2.5, 8, 0.9, [0.122101134369, 0.597670214665]),
]

#: 非法入参清单：(出错参数, 坏值)。基准入参合法（k=1、n=10、confidence=0.95），只把点名的
#: 参数换成坏值；10**400 是超出 float 范围的超大 int。
_BAD_VALUES = [
    # n：bool、负数、float（10.0 也不行——n 须是 int）、非数值。
    ("n", (True, False, -1, 10.0, 0.0, "10", None, [10])),
    # k：bool、负数、大于 n、NaN／±inf、非数值、超大 int。
    (
        "k",
        (
            True,
            False,
            -1,
            -0.5,
            11,
            10.5,
            float("nan"),
            float("inf"),
            float("-inf"),
            "3",
            None,
            [3],
            10**400,
        ),
    ),
    # confidence：bool、0／1／越界、NaN／±inf、非数值、超大 int。
    (
        "confidence",
        (
            True,
            False,
            0,
            0.0,
            1,
            1.0,
            -0.1,
            1.1,
            float("nan"),
            float("inf"),
            float("-inf"),
            "0.9",
            None,
            [0.9],
            10**400,
        ),
    ),
]


def _tag(value: object) -> str:
    """坏值压成用例 id 里的短标记（repr 去符号，负号记作 neg；超长截断）。"""
    raw = repr(value)
    head = "neg-" if raw.startswith("-") else ""
    text = re.sub(r"[^A-Za-z0-9]+", "-", raw).strip("-")[:16]
    return head + (text or "empty")


def _known_ids() -> list[str]:
    """已知值对照表的用例 id：k{命中数}-n{样本数}-c{置信水平}。"""
    return [f"k{k}-n{n}-c{confidence}" for k, n, confidence, _ in _KNOWN_INT + _KNOWN_REAL]


def _bad_params() -> list:
    """把 _BAD_VALUES 展开成参数行：每行一个坏值。"""
    rows = []
    for name, values in _BAD_VALUES:
        for value in values:
            rows.append(pytest.param(name, value, id=f"{len(rows):02d}-{name}-{_tag(value)}"))
    return rows


@pytest.mark.parametrize("k, n, confidence, expected", _KNOWN_INT + _KNOWN_REAL, ids=_known_ids())
def test_wilson_known_values_match_independent_reference(k, n, confidence, expected):
    """已知值对照：整数 k 对 scipy 的 Wilson 区间参考值、实数 k 对二次方程求根写法的
    参考值，rel=1e-9 内逐端相等；两端都是 float。"""
    result = wilson_interval(k, n, confidence)

    assert result == pytest.approx(expected, rel=1e-9)
    assert len(result) == 2
    assert all(isinstance(bound, float) for bound in result)


def test_wilson_default_confidence_is_95():
    """缺省置信水平 0.95：不传 confidence 与显式传 0.95 逐位相同。"""
    expected = [0.0358148913507, 0.263850810908]

    assert wilson_interval(3, 29) == pytest.approx(expected, rel=1e-9)
    assert wilson_interval(3, 29) == wilson_interval(3, 29, 0.95)


@pytest.mark.parametrize("k", [0, 0.0], ids=["int_zero", "float_zero"])
@pytest.mark.parametrize("confidence", [0.8, 0.95])
def test_wilson_zero_samples_gives_none_pair(k, confidence):
    """n=0（此时 k 只能是 0）→ [None, None]，且返回的是 list。"""
    result = wilson_interval(k, 0, confidence)

    assert isinstance(result, list)
    assert result == [None, None]
    assert wilson_interval(0, 0) == [None, None]


@pytest.mark.parametrize("n", [1, 3, 7, 10, 28, 100, 250])
@pytest.mark.parametrize("confidence", [0.8, 0.9, 0.95, 0.99])
@pytest.mark.parametrize("as_float", [False, True], ids=["int_k", "float_k"])
def test_wilson_endpoints_are_exactly_zero_and_one(n, confidence, as_float):
    """边界恰等（用 == 不用 approx）：k=0 下限 == 0.0（且不带负号——落盘不出 -0.0），
    k=n 上限 == 1.0；另一端与整体落在 [0, 1] 内、下限不大于上限。"""
    zero, full = (0.0, float(n)) if as_float else (0, n)

    low, high = wilson_interval(zero, n, confidence)
    assert low == 0.0
    assert math.copysign(1.0, low) == 1.0
    assert 0.0 < high <= 1.0

    low, high = wilson_interval(full, n, confidence)
    assert high == 1.0
    assert 0.0 <= low < 1.0


@pytest.mark.parametrize("n, confidence", [(1, 0.95), (3, 0.8), (7, 0.9), (10, 0.95), (29, 0.95)])
def test_wilson_symmetric_about_half(n, confidence):
    """对称：下限(k) == 1 − 上限(n−k)、上限(k) == 1 − 下限(n−k)，逐个 k 成立。"""
    for k in range(n + 1):
        low, high = wilson_interval(k, n, confidence)
        mirror_low, mirror_high = wilson_interval(n - k, n, confidence)

        assert low == pytest.approx(1 - mirror_high)
        assert high == pytest.approx(1 - mirror_low)


@pytest.mark.parametrize(
    "n, confidence, hits",
    [
        (10, 0.95, list(range(11))),
        (29, 0.95, list(range(30))),
        (7, 0.9, list(range(8))),
        # 实数 k（步长 0.25）：等效命中数在 [0, n] 上连续取值时同样单调不减。
        (20, 0.95, [step / 4 for step in range(0, 81)]),
    ],
    ids=["int_n10", "int_n29", "int_n7", "real_n20_quarter_step"],
)
def test_wilson_bounds_monotonic_in_k(n, confidence, hits):
    """随 k 单调不减：下限与上限各自对 k 不减。"""
    bounds = [wilson_interval(k, n, confidence) for k in hits]

    lows = [low for low, _ in bounds]
    highs = [high for _, high in bounds]
    assert all(before <= after for before, after in zip(lows, lows[1:]))
    assert all(before <= after for before, after in zip(highs, highs[1:]))


@pytest.mark.parametrize(
    "confidence, pairs",
    [
        # 同一比例 0（k=0）：n 越大上限越低。
        (0.95, [(0, 10), (0, 28), (0, 250)]),
        # 同一比例 0.2。
        (0.95, [(1, 5), (2, 10), (4, 20), (10, 50), (20, 100)]),
        # 同一比例 0.12。
        (0.95, [(3, 25), (6, 50), (12, 100)]),
        # 同一比例 0.5，另一置信水平。
        (0.9, [(2, 4), (4, 8), (8, 16)]),
    ],
    ids=["ratio_0", "ratio_0.2", "ratio_0.12", "ratio_0.5_c90"],
)
def test_wilson_narrows_with_more_samples_at_same_ratio(confidence, pairs):
    """同一比例下 n 越大区间越窄（宽度严格递减）。"""
    widths = []
    for k, n in pairs:
        low, high = wilson_interval(k, n, confidence)
        widths.append(high - low)

    assert all(wide > narrow for wide, narrow in zip(widths, widths[1:]))


@pytest.mark.parametrize("k, n", [(0, 10), (1, 3), (3, 29), (5, 50), (12, 100), (10, 10)])
def test_wilson_higher_confidence_is_wider(k, n):
    """置信水平越高区间越宽：0.8 < 0.9 < 0.95 < 0.99，且 0.99 严格宽于 0.95。"""
    widths = {}
    for confidence in (0.8, 0.9, 0.95, 0.99):
        low, high = wilson_interval(k, n, confidence)
        widths[confidence] = high - low

    assert widths[0.8] < widths[0.9] < widths[0.95] < widths[0.99]
    assert widths[0.99] > widths[0.95]


@pytest.mark.parametrize("name, bad", _bad_params())
def test_wilson_rejects_bad_inputs(name, bad):
    """非法入参→ValueError 且消息点名出错参数与收到的值：bool 的 k／n／confidence、负 n、
    k>n、NaN／±inf 的 k 或 confidence、confidence 为 0／1／越界、非数值（"0.9"、None、
    list）、n 为 float、超出 float 范围的超大 int。基准入参合法，只换点名参数。"""
    assert wilson_interval(1, 10, 0.95) == pytest.approx(
        [0.0178762130951, 0.404150026795], rel=1e-9
    )

    args = {"k": 1, "n": 10, "confidence": 0.95}
    args[name] = bad

    with pytest.raises(ValueError) as excinfo:
        wilson_interval(**args)

    assert name in str(excinfo.value)
    assert str(bad) in str(excinfo.value)


@pytest.mark.parametrize(
    "confidence",
    [0.0, 1.0, 1.5, -0.5, float("nan"), float("inf"), True, "0.9"],
    ids=["zero", "one", "above_one", "negative", "nan", "inf", "bool", "str"],
)
def test_wilson_zero_samples_still_rejects_bad_confidence(confidence):
    """校验先于早返回：n=0 而 confidence 不合格照样拒（消息点名 confidence）。"""
    with pytest.raises(ValueError) as excinfo:
        wilson_interval(0, 0, confidence)

    assert "confidence" in str(excinfo.value)


def test_wilson_zero_samples_still_rejects_nonzero_k():
    """n=0 时 k 只能是 0：k=0.4 照样拒（消息点名 k）——早返回不在校验之前。"""
    with pytest.raises(ValueError) as excinfo:
        wilson_interval(0.4, 0)

    assert "k" in str(excinfo.value)
