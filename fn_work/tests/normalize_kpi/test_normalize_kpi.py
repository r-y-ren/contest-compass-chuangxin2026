"""normalize_kpi 对抗测试（slug=kpi_model）：三源归一/口径元数据/异源冲突拒/判据 PER。"""
from __future__ import annotations

import time

import pytest

from src.normalize_kpi.normalize_kpi import KpiError, normalize_kpi
from src.shared import record_emission_span as span_module
from src.shared.record_emission_span import record_emission_span

#: 归一行键集。R176（演进轮⑭ 2026-11-25）：如实增四个新键（尾部追加）——原断言
#: `set(row) == _ROW_KEYS` 钉的是行键集，加键后如实改写；键的名与序由下方
#: _ROW_KEYS_BEFORE_R176 / _ROW_KEYS_R176 另行钉死。
_ROW_KEYS = {
    "timestamp_ms",
    "link",
    "source",
    "per",
    "retries",
    "rssi_dbm",
    "judge_per",
    "rpd",
    "jsr_db",
    "meta",
    "sent_delta",
    "lost_delta",
    "err_delta",
    "exposed",
}


def test_kpi_model_esp32_rssi_passthrough_rpd_none():
    row = normalize_kpi(
        {
            "timestamp_ms": 1234.5,
            "per_raw": 0.02,
            "retries": 7,
            "rssi_dbm": -58.5,
            "seq": 42,
        },
        "esp32",
    )
    assert set(row) == _ROW_KEYS
    assert row["rssi_dbm"] == -58.5
    assert row["rpd"] is None and row["jsr_db"] is None
    assert row["source"] == "esp32" and row["per"] == 0.02 and row["retries"] == 7


def test_kpi_model_esp32_missing_rssi_becomes_none():
    row = normalize_kpi({"per_raw": 0.0}, "esp32")
    assert row["rssi_dbm"] is None


def test_kpi_model_nrf24_rssi_none_rpd_passthrough():
    row = normalize_kpi(
        {"per_raw": 0.05, "retries": 3, "rpd": True}, "nrf24"
    )
    assert row["rssi_dbm"] is None  # nrf24 无 RSSI 口径
    assert row["rpd"] is True
    assert row["jsr_db"] is None


def test_kpi_model_nrf24_with_rssi_key_conflict_rejected():
    with pytest.raises(KpiError) as exc:
        normalize_kpi({"per_raw": 0.05, "rssi_dbm": -60.0}, "nrf24")
    msg = str(exc.value)
    assert "nrf24" in msg and "rssi_dbm" in msg  # 指明源与字段


def test_kpi_model_sim_jsr_passthrough_per_model_in_meta():
    row = normalize_kpi(
        {"per_raw": 0.3, "per_model": 0.28, "jsr_db": 6.5}, "sim"
    )
    assert row["jsr_db"] == 6.5
    assert row["rssi_dbm"] is None and row["rpd"] is None
    assert row["per"] == 0.3
    assert row["meta"]["per_model"] == 0.28  # sim 模型 PER 落 meta


def test_kpi_model_sim_rssi_passthrough_when_present():
    assert normalize_kpi({"per_raw": 0.1, "rssi_dbm": -70.0}, "sim")[
        "rssi_dbm"
    ] == -70.0


def test_kpi_model_missing_per_raw_rejected():
    with pytest.raises(KpiError, match="per_raw"):
        normalize_kpi({"retries": 1, "rssi_dbm": -60.0}, "esp32")


def test_kpi_model_non_dict_sample_rejected():
    with pytest.raises(KpiError, match="dict"):
        normalize_kpi([("per_raw", 0.1)], "esp32")  # type: ignore[arg-type]


def test_kpi_model_unknown_source_rejected_with_source_list():
    with pytest.raises(KpiError) as exc:
        normalize_kpi({"per_raw": 0.1}, "lte")
    msg = str(exc.value)
    for name in ("esp32", "nrf24", "sim"):
        assert name in msg


def test_kpi_model_retries_default_zero():
    assert normalize_kpi({"per_raw": 0.01}, "nrf24")["retries"] == 0


def test_kpi_model_timestamp_link_passthrough():
    row = normalize_kpi(
        {"timestamp_ms": 99.9, "link": "bench-a", "per_raw": 0.0}, "esp32"
    )
    assert row["timestamp_ms"] == 99.9 and row["link"] == "bench-a"


def test_kpi_model_link_default_mapped_by_source():
    assert normalize_kpi({"per_raw": 0.0}, "esp32")["link"] == "dut_esp32"
    assert normalize_kpi({"per_raw": 0.0}, "nrf24")["link"] == "dut_nrf24"
    assert normalize_kpi({"per_raw": 0.0}, "sim")["link"] == "dut_sim"


def test_kpi_model_judge_per_recomputed_low_samples_note():
    row = normalize_kpi(
        {"per_raw": 0.5, "n_error": 3, "n_total": 20}, "esp32"
    )
    assert row["per"] == 0.5  # 样本 per_raw 原样
    assert row["judge_per"] == pytest.approx(3 / 20)  # 判据 PER 经 compute_per
    assert row["meta"]["judge_note"] == "low_samples(<30)"


def test_kpi_model_judge_per_sufficient_samples_note_empty():
    row = normalize_kpi(
        {"per_raw": 0.9, "n_error": 4, "n_total": 200}, "nrf24"
    )
    assert row["judge_per"] == pytest.approx(4 / 200)
    assert row["meta"]["judge_note"] == ""
    assert row["meta"]["judge_basis"] == "compute_per(n_error,n_total)"


def test_kpi_model_judge_per_no_samples_unavailable():
    row = normalize_kpi({"per_raw": 0.4, "n_error": 0, "n_total": 0}, "sim")
    assert row["judge_per"] is None
    assert row["meta"]["judge_note"] == "no_samples"


def test_kpi_model_judge_per_per_raw_only_note():
    row = normalize_kpi({"per_raw": 0.07}, "esp32")
    assert row["judge_per"] == 0.07
    assert row["meta"]["judge_note"] == "per_raw_only"
    assert row["meta"]["judge_basis"] == "per_raw"


def test_kpi_model_per_raw_none_no_delta_esp32_judge_unavailable():
    """中#2 判据口径透传：esp32 no_delta 窗（per_raw=None）→ per/judge_per 均 None、
    judge_note='per_unavailable'（不得误标 'per_raw_only'）、per_note 透传 meta。"""
    row = normalize_kpi(
        {"per_raw": None, "per_note": "no_delta", "rssi_dbm": -60.0}, "esp32"
    )
    assert row["per"] is None
    assert row["judge_per"] is None
    assert row["meta"]["judge_note"] == "per_unavailable"
    assert row["meta"]["judge_basis"] == "per_raw"
    assert row["meta"]["per_note"] == "no_delta"


def test_kpi_model_per_raw_none_no_delta_nrf24_judge_unavailable():
    """中#2 补例（nrf24 侧 no_delta）：同口径——judge_per=None+'per_unavailable'。"""
    row = normalize_kpi(
        {"per_raw": None, "per_note": "no_delta", "retries": 2, "rpd": False}, "nrf24"
    )
    assert row["per"] is None and row["judge_per"] is None
    assert row["meta"]["judge_note"] == "per_unavailable"
    assert row["meta"]["per_note"] == "no_delta"


def test_kpi_model_per_raw_none_counter_reset_nrf24_judge_unavailable():
    """中#2 补例（nrf24 counter_reset 窗）：judge_per=None+'per_unavailable'+注记透传。"""
    row = normalize_kpi(
        {"per_raw": None, "per_note": "counter_reset", "retries": 0, "rpd": True}, "nrf24"
    )
    assert row["per"] is None and row["judge_per"] is None
    assert row["meta"]["judge_note"] == "per_unavailable"
    assert row["meta"]["per_note"] == "counter_reset"


def test_kpi_model_per_raw_none_without_note_still_unavailable():
    """per_raw=None 但样本未带 per_note：判据口径同 'per_unavailable'，meta 不设 per_note 键。"""
    row = normalize_kpi({"per_raw": None}, "esp32")
    assert row["judge_per"] is None
    assert row["meta"]["judge_note"] == "per_unavailable"
    assert "per_note" not in row["meta"]


def test_kpi_model_per_note_absent_meta_has_no_per_note_key():
    """样本无 per_note 时 meta 不设 per_note 键（数值在位场景照旧 'per_raw_only'）。"""
    meta = normalize_kpi({"per_raw": 0.1, "retries": 1}, "esp32")["meta"]
    assert "per_note" not in meta
    assert meta["judge_note"] == "per_raw_only"


def test_kpi_model_delta_overflow_note_passthrough():
    """delta_overflow 窗注记透传：judge_per=None（不可比窗不得成为判据证据）。"""
    row = normalize_kpi({"per_raw": None, "per_note": "delta_overflow"}, "esp32")
    assert row["judge_per"] is None
    assert row["meta"]["judge_note"] == "per_unavailable"
    assert row["meta"]["per_note"] == "delta_overflow"


def test_kpi_model_partial_counts_ignored_falls_back_to_per_raw():
    """低#7 半指定计数：n_error/n_total 只给其一半→忽略计数落回 per_raw 口径。"""
    row = normalize_kpi({"per_raw": 0.05, "n_error": 3}, "nrf24")  # 只有 n_error
    assert row["judge_per"] == 0.05
    assert row["meta"]["judge_note"] == "partial_counts_ignored"
    assert row["meta"]["judge_basis"] == "per_raw"
    row2 = normalize_kpi({"per_raw": 0.02, "n_total": 100}, "esp32")  # 只有 n_total
    assert row2["judge_per"] == 0.02
    assert row2["meta"]["judge_note"] == "partial_counts_ignored"
    assert row2["meta"]["judge_basis"] == "per_raw"


def test_kpi_model_full_counts_still_win_over_partial_paths():
    """n_error/n_total 双全时仍经 compute_per 重算（半指定口径不侵蚀全指定路径）。"""
    row = normalize_kpi({"per_raw": 0.5, "n_error": 3, "n_total": 20}, "esp32")
    assert row["judge_per"] == pytest.approx(3 / 20)
    assert row["meta"]["judge_note"] == "low_samples(<30)"


def test_kpi_model_invalid_counts_wrapped_kpierror():
    with pytest.raises(KpiError, match="n_error"):
        normalize_kpi({"per_raw": 0.1, "n_error": 5, "n_total": 2}, "esp32")


def test_kpi_model_meta_style_declares_ber_caliber():
    style = normalize_kpi({"per_raw": 0.0}, "sim")["meta"]["style"]
    for fragment in ("PER 包级", "EN 300 328", "PER≤10%", "BER", "F13", "R21"):
        assert fragment in style


def test_kpi_model_meta_source_fields_records_sample_keys():
    sample = {"timestamp_ms": 1.0, "per_raw": 0.1, "seq": 3, "rssi_dbm": -60.0}
    meta = normalize_kpi(sample, "esp32")["meta"]
    assert set(meta["source_fields"]) == set(sample)


def test_kpi_model_cross_source_conflicts_generalized():
    with pytest.raises(KpiError) as exc:
        normalize_kpi({"per_raw": 0.1, "rpd": True}, "esp32")
    assert "esp32" in str(exc.value) and "rpd" in str(exc.value)
    with pytest.raises(KpiError) as exc:
        normalize_kpi({"per_raw": 0.1, "jsr_db": 3.0}, "nrf24")
    assert "nrf24" in str(exc.value) and "jsr_db" in str(exc.value)


# ---------------------------------------------------------------------------
# R176（演进轮⑭ 2026-11-25）：kpi 行尾部四键——既有键名/顺序逐字不变；三格增量
# 取样本同名键原值；exposed 仅在样本带帧到达时刻时经 frame_exposed 判定
# ---------------------------------------------------------------------------

#: R176 追加前的行键序（逐字）——既有键的名与顺序不得因追加四键而变。
_ROW_KEYS_BEFORE_R176 = (
    "timestamp_ms",
    "link",
    "source",
    "per",
    "retries",
    "rssi_dbm",
    "judge_per",
    "rpd",
    "jsr_db",
    "meta",
)

#: R176 追加的四键（尾序）。
_ROW_KEYS_R176 = ("sent_delta", "lost_delta", "err_delta", "exposed")


@pytest.fixture
def clean_emission_span():
    """用例前后在锁内把发射区间状态置回 None（模块级单一状态，避免用例间串
    状态——写法参照 tests/shared/test_record_emission_span.py；只给登记区间的
    用例用）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


def test_r176_new_keys_appended_after_existing_keys():
    """R176：sim 样本归一后既有键的名与序逐字不变，末尾恰为四个新键、取值均为
    None（sim 行不带逐帧增量与帧到达时刻——新列空值）。"""
    row = normalize_kpi({"per_raw": 0.1, "jsr_db": 3.0, "per_model": 0.08}, "sim")

    keys = list(row)
    assert keys[: len(_ROW_KEYS_BEFORE_R176)] == list(_ROW_KEYS_BEFORE_R176)
    assert keys[len(_ROW_KEYS_BEFORE_R176) :] == list(_ROW_KEYS_R176)
    assert set(row) == _ROW_KEYS
    assert [row[key] for key in _ROW_KEYS_R176] == [None, None, None, None]


def test_r176_deltas_pass_through_and_exposed_follows_span(clean_emission_span):
    """R176：三格增量取样本同名键原值透出（负数如实）；exposed 跟随当前登记的
    发射区间——无登记 False、登记与该帧时间区间重叠的区间 True、换成早得多且
    不重叠的区间 False。"""
    now = time.monotonic() * 1000.0
    sample = {
        "per_raw": 0.05,
        "sent_delta": 100,
        "lost_delta": -3,
        "err_delta": 5,
        "frame_ts": now,
    }

    row = normalize_kpi(sample, "nrf24")  # 无发射区间登记
    assert (row["sent_delta"], row["lost_delta"], row["err_delta"]) == (100, -3, 5)
    assert row["exposed"] is False

    # 与该帧时间区间（止于到达时刻 now）重叠的发射区间 [now-200, now+100]
    record_emission_span("start", now - 200.0)
    record_emission_span("stop", now + 100.0)
    row = normalize_kpi(sample, "nrf24")
    assert (row["sent_delta"], row["lost_delta"], row["err_delta"]) == (100, -3, 5)
    assert row["exposed"] is True

    # 早得多、不重叠的发射区间 [now-100000, now-99000]
    record_emission_span("start", now - 100_000.0)
    record_emission_span("stop", now - 99_000.0)
    row = normalize_kpi(sample, "nrf24")
    assert row["exposed"] is False


def test_r176_sample_without_frame_ts_has_empty_exposed():
    """R176：样本带增量但不带帧到达时刻（lines 注入源形态）→ 增量照常透出，
    exposed 为 None（无从判重叠——新列空值，不冒充未暴露）。"""
    row = normalize_kpi(
        {"per_raw": 0.02, "sent_delta": 40, "err_delta": 1, "retries": 2}, "esp32"
    )
    assert (row["sent_delta"], row["lost_delta"], row["err_delta"]) == (40, None, 1)
    assert row["exposed"] is None


def test_r176_bad_frame_ts_raises_kpi_error():
    """B98+ 主会话处置：样本 frame_ts 在位但非有限实数 → KpiError（归一函数自己的
    错误族；frame_exposed 的域校验包入，不裸抛 ValueError——责任块"错误沿既有"）。
    帧到达时刻在位才校验；不带 frame_ts 的样本照常归一。"""
    for bad in ("x", float("nan"), float("inf"), True):
        with pytest.raises(KpiError) as ei:
            normalize_kpi({"per_raw": 0.0, "sent_delta": 1, "frame_ts": bad}, "nrf24")
        assert "frame_ts" in str(ei.value)
        assert isinstance(ei.value.__cause__, ValueError)  # 原域校验异常留在因果链上
    assert normalize_kpi({"per_raw": 0.0, "sent_delta": 1}, "nrf24")["exposed"] is None


def test_r176_frame_ts_zero_is_a_valid_arrival(clean_emission_span):
    """B98+ 批间门处置（对抗 H6）：frame_ts=0.0 是合法到达时刻、不是“缺键”——照常
    判重叠（无登记区间 False；登记的发射区间与帧时间区间 [-500, 0] 重叠则 True）。
    把“frame_ts is None”写成“not frame_ts”的变异体在补本例前全绿。"""
    assert normalize_kpi({"per_raw": 0.0, "frame_ts": 0.0}, "nrf24")["exposed"] is False
    record_emission_span("start", -200.0)
    record_emission_span("stop", 100.0)
    assert normalize_kpi({"per_raw": 0.0, "frame_ts": 0.0}, "nrf24")["exposed"] is True
