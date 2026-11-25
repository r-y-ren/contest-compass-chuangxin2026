"""run_baseline_check 可判帧门槛测试（演进轮⑭ B99/R174）：真串口链帧数口径下
min_judged = ceil(0.8 × min_frames)——帧数足而可判帧不足 →
insufficient_baseline_judged；既有原因码语义、样本数口径与报告形状零变。

行用小工厂手搭（归一产出的子集：judge_per/rssi_dbm/source 三键），只钉门槛
判定逻辑；经 normalize_kpi 归一的口径由 test_run_baseline_check.py 覆盖。
"""
from __future__ import annotations

import pytest

from src.run_baseline_check.run_baseline_check import run_baseline_check

#: 带 source 的行（帧数口径；带 source 的样本数口径行同此键集）报告键集 9 键。
_SOURCE_KEYS = {
    "passed",
    "per_mean",
    "n_samples",
    "n_judged",
    "violations",
    "stop_reason",
    "advice",
    "dut_source",
    "window_basis",
}

#: 不带 source 键的行（CSV 回读形态）报告键集 7 键。
_SOURCELESS_KEYS = _SOURCE_KEYS - {"dut_source", "window_basis"}

_ADVICE_INSUFFICIENT = "延长基线采集窗口"
_ADVICE_PER_EXCEEDED = "排查环境噪声或链路自身故障后再测"


def _row(per, source="nrf24"):
    """手搭归一行：judge_per（None=不可比帧，计帧不计判据）、rssi_dbm 恒 None。"""
    return {"judge_per": per, "rssi_dbm": None, "source": source}


def _frames(judged, total=10, per=0.01, source="nrf24"):
    """total 帧窗：前 judged 帧可判（judge_per=per），其余为不可比帧。"""
    return [
        _row(per if index < judged else None, source) for index in range(total)
    ]


def _csv_rows(count, per=0.01):
    """CSV 回读形态行（不带 source 键的旧形状；execute_gb42590_protocol._baseline_rows 自 B99 起每行另带 source 与三格增量、exposed）。"""
    return [{"judge_per": per, "rssi_dbm": None} for _ in range(count)]


# ---------------------------------------------------------------------------
# (a) R174 验收三项（帧数口径）
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("source", ["nrf24", "esp32"])
def test_baseline_gate_seven_of_ten_judged_rejected(source):
    """10 帧仅 7 帧可判（3 帧 judge_per=None）→ 不放行，原因码为新增的
    insufficient_baseline_judged；已可判的均值仍随报告透出供对照。"""
    result = run_baseline_check(_frames(7, source=source))
    assert result["passed"] is False
    assert result["stop_reason"] == "insufficient_baseline_judged"
    assert result["violations"] == ["insufficient_baseline_judged"]
    assert result["n_judged"] == 7 and result["n_samples"] == 10
    assert result["per_mean"] == pytest.approx(0.01)
    assert result["advice"] == _ADVICE_INSUFFICIENT


def test_baseline_gate_eight_of_ten_judged_passes():
    """10 帧里 8 帧可判且均值 < 0.05 → 放行（缺省门槛恰 ceil(0.8 × 10) = 8）。"""
    result = run_baseline_check(_frames(8))
    assert result["passed"] is True
    assert result["stop_reason"] is None
    assert result["violations"] == []
    assert result["n_judged"] == 8 and result["n_samples"] == 10
    assert result["per_mean"] == pytest.approx(0.01)
    assert "基线健康" in result["advice"]


@pytest.mark.parametrize("per", [0.05, 0.2])
def test_baseline_gate_judged_enough_but_per_exceeded_still_rejected(per):
    """10 帧全可判但均值 ≥ 0.05 → 仍是 baseline_per_exceeded（门槛不改变既有
    超阈判定；均值恰等阈同样按超阈）。"""
    result = run_baseline_check(_frames(10, per=per))
    assert result["passed"] is False
    assert result["stop_reason"] == "baseline_per_exceeded"
    assert result["violations"] == ["baseline_per_exceeded"]
    assert result["advice"] == _ADVICE_PER_EXCEEDED


def test_baseline_gate_judged_gate_precedes_per_threshold():
    """可判帧不足且均值超阈 → 报可判帧不足（判定序：帧数→全窗不可比→可判帧
    门槛→均值超阈）。"""
    result = run_baseline_check(_frames(7, per=0.2))
    assert result["passed"] is False
    assert result["stop_reason"] == "insufficient_baseline_judged"
    assert result["violations"] == ["insufficient_baseline_judged"]


# ---------------------------------------------------------------------------
# (b) 语义不变的边界：既有原因码不被新码顶替
# ---------------------------------------------------------------------------
def test_baseline_gate_all_incomparable_keeps_samples_reason():
    """10 帧全不可判（n_judged=0）→ 仍是 insufficient_baseline_samples（全窗
    不可比语义不变，不落新码）。"""
    result = run_baseline_check(_frames(0))
    assert result["passed"] is False
    assert result["n_judged"] == 0 and result["per_mean"] is None
    assert result["stop_reason"] == "insufficient_baseline_samples"
    assert result["violations"] == ["insufficient_baseline_samples"]
    assert result["advice"] == _ADVICE_INSUFFICIENT


@pytest.mark.parametrize("judged", [0, 2, 9])
def test_baseline_gate_insufficient_frames_reason_wins(judged):
    """帧数不足（9 帧 < min_frames=10）→ 仍是 insufficient_baseline_frames，
    可判帧多少都不改变（帧数判定先于可判帧门槛）。"""
    result = run_baseline_check(_frames(judged, total=9))
    assert result["passed"] is False
    assert result["stop_reason"] == "insufficient_baseline_frames"
    assert result["violations"] == ["insufficient_baseline_frames"]
    assert result["advice"] == _ADVICE_INSUFFICIENT


# ---------------------------------------------------------------------------
# (c) 缺省门槛 = ceil(0.8 × min_frames) 与显式覆盖
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("min_frames", "judged_rejected", "judged_passed"),
    [(10, 7, 8), (20, 15, 16)],  # 缺省门槛 = ceil(0.8 × min_frames)
)
def test_baseline_gate_default_min_judged_is_eighty_percent_of_min_frames(
    min_frames, judged_rejected, judged_passed
):
    """缺省门槛随 min_frames 走：min_frames=10 → 8（7 可判拒、8 可判放）；
    显式 min_frames=20 → 16（15 可判拒、16 可判放）。"""
    threshold = {"min_frames": min_frames}
    rejected = run_baseline_check(_frames(judged_rejected, total=min_frames), threshold)
    assert rejected["passed"] is False
    assert rejected["stop_reason"] == "insufficient_baseline_judged"
    passed = run_baseline_check(_frames(judged_passed, total=min_frames), threshold)
    assert passed["passed"] is True and passed["stop_reason"] is None
    assert passed["violations"] == []


def test_baseline_gate_explicit_min_judged_loosens_default():
    """显式 min_judged=5：7 帧可判即放行（覆盖缺省的 8）；门槛未达仍拒。"""
    threshold = {"min_judged": 5}
    loosened = run_baseline_check(_frames(7), threshold)
    assert loosened["passed"] is True and loosened["stop_reason"] is None
    assert loosened["violations"] == []
    below = run_baseline_check(_frames(4), threshold)
    assert below["passed"] is False
    assert below["stop_reason"] == "insufficient_baseline_judged"


def test_baseline_gate_zero_min_judged_needs_one_judged_frame():
    """min_judged=0：只要有一帧可判且均值达标即放行；全窗不可比仍按既有
    insufficient_baseline_samples 拒（空判据不因门槛为 0 而放行）。"""
    threshold = {"min_judged": 0}
    one_judged = run_baseline_check(_frames(1), threshold)
    assert one_judged["passed"] is True and one_judged["stop_reason"] is None
    none_judged = run_baseline_check(_frames(0), threshold)
    assert none_judged["passed"] is False
    assert none_judged["stop_reason"] == "insufficient_baseline_samples"


# ---------------------------------------------------------------------------
# (d) 样本数口径逐位不变（sim/replay/不带 source 的行）：min_judged 不参与判定
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("min_judged", [None, 5, 100])
def test_baseline_gate_sample_tier_ignores_min_judged(min_judged):
    """同一批 sim 行：threshold 不给／给 min_judged=5／给 100，返回逐位相等——
    10 判据样本的健康窗照放（100 不拒），仅 7 判据样本的窗（行数已足）仍
    insufficient_baseline_samples（min_judged=5 小于 7 也不松绑）。"""
    threshold = None if min_judged is None else {"min_judged": min_judged}
    healthy = run_baseline_check(_frames(10, source="sim"), threshold)
    assert healthy["window_basis"] == "samples"
    assert healthy["passed"] is True and healthy["stop_reason"] is None
    assert healthy == run_baseline_check(_frames(10, source="sim"))
    few_judged = run_baseline_check(_frames(7, source="sim"), threshold)
    assert few_judged["window_basis"] == "samples"
    assert few_judged["passed"] is False
    assert few_judged["n_samples"] == 10 and few_judged["n_judged"] == 7
    assert few_judged["stop_reason"] == "insufficient_baseline_samples"
    assert few_judged["violations"] == ["insufficient_baseline_samples"]
    assert few_judged == run_baseline_check(_frames(7, source="sim"))


def test_baseline_gate_sourceless_csv_rows_unchanged_by_min_judged():
    """不带 source 键的 CSV 回读形态行（仅判据两键）：样本数口径——10 行帧数
    已足而判据样本不足 10 仍 insufficient_baseline_samples；min_judged 给 0／
    5／100 返回逐位相等（与不带门槛的缺省调用同比）。"""
    csv_rows = _csv_rows(3) + _csv_rows(7, per=None)
    expected = run_baseline_check(csv_rows)
    assert expected["passed"] is False
    assert expected["n_samples"] == 10 and expected["n_judged"] == 3
    assert expected["stop_reason"] == "insufficient_baseline_samples"
    for min_judged in (0, 5, 100):
        assert run_baseline_check(csv_rows, {"min_judged": min_judged}) == expected


def test_baseline_gate_mixed_source_stream_stays_sample_tier():
    """混源流（nrf24 + sim）不属"全流恒为真串口链"→样本数口径：10 行仅 7 可判
    仍 insufficient_baseline_samples（不落新码）；min_judged=0 亦不变（同样的
    行全为 nrf24 时该门槛会放行）。"""
    rows = _frames(7) + [_row(None, "sim") for _ in range(3)]
    expected = run_baseline_check(rows)
    assert expected["window_basis"] == "samples"
    assert expected["passed"] is False
    assert expected["stop_reason"] == "insufficient_baseline_samples"
    assert run_baseline_check(rows, {"min_judged": 0}) == expected
    assert run_baseline_check(_frames(7), {"min_judged": 0})["passed"] is True


# ---------------------------------------------------------------------------
# (e) 报告形状不变（返回 dict 不增键）
# ---------------------------------------------------------------------------
def test_baseline_gate_frames_tier_report_shape_unchanged():
    """帧数口径：新原因码与显式 min_judged 路径的报告键集仍是既有 9 键——
    四种拒收（帧数/判据全缺/可判帧不足/超阈）与放行逐一核对。"""
    reports = [
        run_baseline_check(_frames(9, total=9)),  # insufficient_baseline_frames
        run_baseline_check(_frames(0)),  # insufficient_baseline_samples
        run_baseline_check(_frames(7)),  # insufficient_baseline_judged
        run_baseline_check(_frames(10, per=0.2)),  # baseline_per_exceeded
        run_baseline_check(_frames(8)),  # 放行（缺省门槛）
        run_baseline_check(_frames(7), {"min_judged": 5}),  # 放行（显式门槛）
    ]
    for result in reports:
        assert set(result) == _SOURCE_KEYS
        assert result["window_basis"] == "frames"
        assert result["dut_source"] == "nrf24"


def test_baseline_gate_sample_tier_report_shape_unchanged():
    """样本数口径：不带 source 的 CSV 回读形态行沿既有 7 键；带 source 的 sim
    行沿既有 9 键（window_basis='samples'）——给不给 min_judged 都一样。"""
    assert set(run_baseline_check(_csv_rows(10))) == _SOURCELESS_KEYS
    assert set(run_baseline_check(_csv_rows(3))) == _SOURCELESS_KEYS
    assert set(run_baseline_check(_csv_rows(10), {"min_judged": 100})) == _SOURCELESS_KEYS
    sim = run_baseline_check(_frames(10, source="sim"))
    assert set(sim) == _SOURCE_KEYS and sim["window_basis"] == "samples"
    assert set(run_baseline_check(_frames(7, source="sim"))) == _SOURCE_KEYS


# ---------------------------------------------------------------------------
# (f) min_judged 形状校验（两种窗口径通用）与 threshold 非 dict 拒收不变
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [True, False, -1, 8.0, "8"])
def test_baseline_gate_invalid_min_judged_rejected(bad):
    """min_judged 为 bool／负数／float／str → ValueError，消息含 min_judged。"""
    with pytest.raises(ValueError, match="min_judged") as exc:
        run_baseline_check(_frames(10), {"min_judged": bad})
    assert "non-negative int" in str(exc.value)


def test_baseline_gate_invalid_min_judged_rejected_on_both_tiers():
    """形状校验与窗口径无关：样本数口径（sim 行／不带 source 的 CSV 回读行）
    给了非法 min_judged 同样 ValueError。"""
    with pytest.raises(ValueError, match="min_judged"):
        run_baseline_check(_frames(10, source="sim"), {"min_judged": -1})
    with pytest.raises(ValueError, match="min_judged"):
        run_baseline_check(_csv_rows(10), {"min_judged": True})


def test_baseline_gate_non_dict_threshold_rejected_as_before():
    """threshold 为非 dict：既有 ValueError 不变（消息与类型名原样）。"""
    with pytest.raises(ValueError) as exc:
        run_baseline_check(_frames(10), threshold=0.05)  # type: ignore[arg-type]
    assert str(exc.value) == "threshold must be dict or None, got float: 0.05"


@pytest.mark.parametrize("min_frames", range(0, 65))
def test_baseline_gate_default_matches_exact_integer_formula(min_frames):
    """缺省门槛＝ceil(0.8×min_frames)：与整数算式 (4n+4)//5 逐值对照（主会话补）——
    0.8 的二进制浮点表示不精确，钉住缺省值不因浮点舍入多进一位。"""
    from src.run_baseline_check.run_baseline_check import _resolve_threshold

    assert _resolve_threshold({"min_frames": min_frames})[-1] == (4 * min_frames + 4) // 5
