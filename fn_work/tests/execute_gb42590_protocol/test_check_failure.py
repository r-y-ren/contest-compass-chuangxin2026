"""check_failure 对抗测试：≥口径/边界恰等/样本不足保守/阈值域/per 域/输入拒收。"""
from __future__ import annotations

import pytest

from src.execute_gb42590_protocol.check_failure import check_failure
from src.normalize_kpi.compute_per import compute_per


def test_per_above_threshold_fails():
    r = check_failure({"per": 0.12, "n_total": 100, "available": True})
    assert r["failed"] is True
    assert r["basis"] == "per_threshold"
    assert r["per"] == pytest.approx(0.12)
    assert r["threshold"] == pytest.approx(0.10)
    assert r["n_total"] == 100
    assert "0.12" in r["detail"] and "0.1" in r["detail"]


def test_per_equal_threshold_fails_ge_semantics():
    r = check_failure({"per": 0.10, "n_total": 50, "available": True})
    assert r["failed"] is True  # 恰等判失效（>= 口径）
    assert r["basis"] == "per_threshold"
    assert "0.1" in r["detail"]


def test_per_below_threshold_not_failed():
    r = check_failure({"per": 0.099, "n_total": 100, "available": True})
    assert r["failed"] is False
    assert r["basis"] == "per_threshold"
    assert r["per"] == pytest.approx(0.099)


def test_per_none_insufficient():
    r = check_failure({"per": None, "n_total": 0, "available": False})
    assert r["failed"] is False
    assert r["basis"] == "insufficient_samples"
    assert r["per"] is None


def test_available_false_insufficient_even_with_per():
    r = check_failure({"per": 0.5, "n_total": 100, "available": False})
    assert r["failed"] is False
    assert r["basis"] == "insufficient_samples"
    assert r["per"] == pytest.approx(0.5)


def test_n_total_zero_insufficient():
    r = check_failure({"per": 0.2, "n_total": 0, "available": True})
    assert r["failed"] is False
    assert r["basis"] == "insufficient_samples"
    assert r["n_total"] == 0


def test_relaxed_threshold_025():
    r = check_failure({"per": 0.12, "n_total": 100, "available": True}, threshold=0.25)
    assert r["failed"] is False
    assert r["threshold"] == pytest.approx(0.25)
    assert "0.25" in r["detail"]
    r2 = check_failure({"per": 0.25, "n_total": 100, "available": True}, threshold=0.25)
    assert r2["failed"] is True  # 恰等仍失效


def test_threshold_upper_boundary_1_valid():
    r = check_failure({"per": 1.0, "n_total": 10, "available": True}, threshold=1)
    assert r["failed"] is True
    assert r["threshold"] == pytest.approx(1.0)
    assert check_failure({"per": 0.99, "n_total": 10, "available": True}, threshold=1)["failed"] is False


def test_compute_per_full_shape_passthrough():
    r = check_failure(compute_per(3, 29))  # per=3/29≈0.1034>=0.10，low_samples 仍 available
    assert r["failed"] is True
    assert r["basis"] == "per_threshold"
    assert r["per"] == pytest.approx(3 / 29)
    assert r["n_total"] == 29


def test_threshold_domain_rejected():
    for bad in (0, 1.5, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            check_failure({"per": 0.05, "n_total": 100, "available": True}, threshold=bad)


def test_threshold_non_numeric_rejected():
    with pytest.raises(ValueError):
        check_failure({"per": 0.05, "n_total": 100, "available": True}, threshold="0.1")


def test_per_domain_rejected():
    for bad_per in (-0.1, 1.2, float("nan")):
        with pytest.raises(ValueError):
            check_failure({"per": bad_per, "n_total": 100, "available": True})


def test_per_non_numeric_rejected():
    with pytest.raises(ValueError):
        check_failure({"per": "0.1", "n_total": 100, "available": True})


def test_non_dict_per_result_rejected():
    for bad in ([0.12], "per=0.12", None, 0.12):
        with pytest.raises(ValueError):
            check_failure(bad)


def test_missing_per_key_rejected():
    with pytest.raises(ValueError):
        check_failure({"n_total": 100, "available": True})


def test_return_shape_and_detail_values():
    r = check_failure({"per": 0.12, "n_total": 100, "available": True})
    assert set(r) == {"failed", "basis", "per", "threshold", "n_total", "detail"}
    assert isinstance(r["failed"], bool)
    assert isinstance(r["detail"], str)
    assert "100" in r["detail"]


def test_insufficient_detail_contains_values():
    r = check_failure({"per": None, "n_total": 0, "available": False})
    assert "insufficient_samples" in r["detail"]
    assert "n_total=0" in r["detail"]
    assert not r["failed"]


def test_zero_per_below_threshold_not_failed():
    r = check_failure(compute_per(0, 100))
    assert r["failed"] is False
    assert r["basis"] == "per_threshold"
    assert r["per"] == 0.0 and r["n_total"] == 100


# ---- 演进轮⑭ B99（R174）：可判帧门槛 judged（以下均为追加用例，上方既有用例零改动）----

_SIX_KEYS = ["failed", "basis", "per", "threshold", "n_total", "detail"]
_EIGHT_KEYS = set(_SIX_KEYS) | {"comparable", "incomparable_reason"}
_PER_FAIL = {"per": 1.0, "n_total": 100, "available": True}
_PER_OK = {"per": 0.05, "n_total": 100, "available": True}
_PER_NONE = {"per": None, "n_total": 0, "available": False}


@pytest.mark.parametrize(
    "per_result, threshold",
    [
        (_PER_FAIL, 0.10),
        (_PER_OK, 0.10),
        (_PER_NONE, 0.10),
        ({"per": 0.5, "n_total": 100, "available": False}, 0.25),
        ({"per": 0.2, "n_total": 0, "available": True}, 0.10),
        (compute_per(3, 29), 0.10),
    ],
)
def test_judged_default_bitwise_identical_six_keys(per_result, threshold):
    r_default = check_failure(per_result, threshold)
    r_explicit = check_failure(per_result, threshold, judged=None)
    assert r_default == r_explicit
    assert list(r_default) == list(r_explicit) == _SIX_KEYS  # 六键，含键序
    assert set(r_default) == set(r_explicit) == set(_SIX_KEYS)


@pytest.mark.parametrize("per_result", [_PER_FAIL, _PER_OK, _PER_NONE])
@pytest.mark.parametrize(
    "judged", [{"n_judged": 6, "min_judged": 8}, {"n_judged": 7, "min_judged": 8}]
)
def test_judged_insufficient_judged_frames_not_failed(per_result, judged):
    # per=1.0 本会判失效、per=None 本会落样本不足——可判帧不足时一律不判失效，且先于样本不足判定
    r = check_failure(per_result, judged=judged)
    assert set(r) == _EIGHT_KEYS
    assert r["failed"] is False
    assert r["basis"] == "insufficient_judged_frames"
    assert r["comparable"] is False
    assert r["incomparable_reason"] == "insufficient_judged_frames"
    assert r["per"] == per_result["per"]
    assert r["n_total"] == per_result["n_total"]
    assert r["threshold"] == pytest.approx(0.10)
    n_judged, min_judged = judged["n_judged"], judged["min_judged"]
    assert r["detail"].startswith(
        f"insufficient_judged_frames: n_judged={n_judged} < min_judged={min_judged}"
    )
    assert "不参与失效判定" in r["detail"]


# 恰等于门槛（n_judged=8 与 min_judged=8）也算过；min_judged=0 即无门槛
@pytest.mark.parametrize(
    "judged",
    [
        {"n_judged": 8, "min_judged": 8},
        {"n_judged": 12, "min_judged": 8},
        {"n_judged": 0, "min_judged": 0},
    ],
)
@pytest.mark.parametrize("per, failed", [(1.0, True), (0.10, True), (0.099, False), (0.0, False)])
def test_judged_enough_frames_per_threshold_comparable(judged, per, failed):
    per_result = {"per": per, "n_total": 100, "available": True}
    r = check_failure(per_result, judged=judged)
    assert set(r) == _EIGHT_KEYS
    assert r["failed"] is failed
    assert r["basis"] == "per_threshold"
    assert r["comparable"] is True
    assert r["incomparable_reason"] is None
    assert {k: r[k] for k in _SIX_KEYS} == check_failure(per_result)  # 六键走既有判定


# 可判帧够（0 ≥ 0 也算够）但 per_result 落到既有样本不足
@pytest.mark.parametrize(
    "per_result",
    [_PER_NONE, {"per": 0.5, "n_total": 100, "available": False}, {"per": 0.2, "n_total": 0}],
)
@pytest.mark.parametrize(
    "judged", [{"n_judged": 0, "min_judged": 0}, {"n_judged": 8, "min_judged": 8}]
)
def test_judged_enough_frames_insufficient_samples_not_comparable(per_result, judged):
    r = check_failure(per_result, judged=judged)
    assert set(r) == _EIGHT_KEYS
    assert r["failed"] is False
    assert r["basis"] == "insufficient_samples"
    assert r["comparable"] is False
    assert r["incomparable_reason"] == "insufficient_samples"
    assert {k: r[k] for k in _SIX_KEYS} == check_failure(per_result)  # 六键走既有判定


_JUDGED_BAD = [
    # 非 dict
    (8, "judged must be dict, got int: 8"),
    ([8], "judged must be dict, got list: [8]"),
    ("n_judged=8", "judged must be dict, got str: 'n_judged=8'"),
    # 缺键
    ({}, "got keys: []"),
    ({"n_judged": 8}, "got keys: ['n_judged']"),
    ({"min_judged": 8}, "got keys: ['min_judged']"),
    # 多键
    (
        {"n_judged": 8, "min_judged": 8, "extra": 1},
        "got keys: ['extra', 'min_judged', 'n_judged']",
    ),
    ({"n_judged": 8, "other": 8}, "got keys: ['n_judged', 'other']"),
    # 值为 bool／负数／float／str（两键各测）
    ({"n_judged": True, "min_judged": 8}, "judged['n_judged'] must be int >= 0, got bool: True"),
    ({"n_judged": 8, "min_judged": True}, "judged['min_judged'] must be int >= 0, got bool: True"),
    ({"n_judged": False, "min_judged": 8}, "got bool: False"),
    ({"n_judged": -1, "min_judged": 8}, "judged['n_judged'] must be int >= 0, got -1"),
    ({"n_judged": 8, "min_judged": -1}, "judged['min_judged'] must be int >= 0, got -1"),
    ({"n_judged": 8.0, "min_judged": 8}, "got float: 8.0"),
    ({"n_judged": 8, "min_judged": 8.0}, "got float: 8.0"),
    ({"n_judged": "8", "min_judged": 8}, "judged['n_judged'] must be int >= 0, got str: '8'"),
    ({"n_judged": 8, "min_judged": "8"}, "judged['min_judged'] must be int >= 0, got str: '8'"),
]


@pytest.mark.parametrize("per_result", [_PER_OK, _PER_NONE])
@pytest.mark.parametrize("bad_judged, expected_in_message", _JUDGED_BAD)
def test_judged_rejected(per_result, bad_judged, expected_in_message):
    # 校验先于判定：per_result 本会判失效／落样本不足，都不影响 judged 被拒收
    with pytest.raises(ValueError) as excinfo:
        check_failure(per_result, judged=bad_judged)
    assert "judged" in str(excinfo.value)
    assert expected_in_message in str(excinfo.value)


def test_existing_input_validation_precedes_judged_validation():
    bad_judged = "not-a-dict"
    for per_result, kwargs, expected in [
        # 坏 threshold ＋ 坏 judged → 报 threshold
        (_PER_OK, {"threshold": 0, "judged": bad_judged}, "threshold must be in (0, 1]"),
        (_PER_OK, {"threshold": True, "judged": bad_judged}, "threshold must be a number"),
        ("per=0.05", {"judged": bad_judged}, "per_result must be dict"),
        ({"n_total": 100}, {"judged": bad_judged}, "per_result must contain 'per' key"),
        ({"per": 1.2, "n_total": 100}, {"judged": bad_judged}, "per must be in [0, 1]"),
        ({"per": "0.1", "n_total": 100}, {"judged": bad_judged}, "per must be float|None"),
    ]:
        with pytest.raises(ValueError) as excinfo:
            check_failure(per_result, **kwargs)
        assert expected in str(excinfo.value)
        assert "judged" not in str(excinfo.value)


def test_judged_is_keyword_only():
    with pytest.raises(TypeError):
        check_failure(_PER_OK, 0.10, {"n_judged": 8, "min_judged": 8})
