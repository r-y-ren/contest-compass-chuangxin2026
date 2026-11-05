"""enforce_bandwidth_limit 对抗测试：带宽边界（B10 叶子，上游 capture_monitor_spectrum）。

〔域三十二 R139 新语义改写（2026-11-05）：device_bw=真实采集带宽；带宽不足不再
多段轮转（换段只轮转标签不调谐、全错标），改收窄单窗=target_band 与
[center±bw/2] 的交集（center_mhz 缺省=带中点），交集空 ValueError 拒收。旧
多段/ceil 计数/无缝衔接用例随语义作废，改收窄用例；单段（带宽足）零回归用例
原样保留。〕

〔B77 I-1+M-1 追加（2026-11-05）：「带宽足够」=宽度足够且窗套带——宽度足
路径补窗套带校验（窄带不含 LO 交集空→拒收、部分相交→交集收窄、center=带
中点零回归）；收窄 note 补步长口径 axis_step_mhz=span/nfft（≠fs/nfft）。〕
"""
import pytest

from src.capture_monitor_spectrum.enforce_bandwidth_limit import (
    MonitorError,
    enforce_bandwidth_limit,
)


def test_single_5mhz_channel_inside_58g_band_is_one_segment():
    # 5.8G 5725-5829 频段内的单信道 5MHz -> 单段，不限带（零回归：带宽足）
    plan = enforce_bandwidth_limit((5725.0, 5730.0))
    assert plan["limited"] is False
    assert plan["note"] is None
    assert len(plan["segments"]) == 1
    seg = plan["segments"][0]
    assert seg["center_mhz"] == pytest.approx(5727.5)
    assert seg["span_mhz"] == pytest.approx(5.0)
    assert seg["covers"] == (5725.0, 5730.0)


def test_ism2400_band_83_5mhz_at_1mhz_narrows_to_single_window():
    """域三十二 R139：83.5MHz 带 @ 真实带宽 1MHz、center=2450（backend 真值
    注入口径）→ 收窄单窗 [2449.5, 2450.5]（旧语义两段 [2400,2456]/[2456,2483.5]
    轮转——换段不调谐全错标，作废）。"""
    plan = enforce_bandwidth_limit(
        (2400.0, 2483.5), device_bw_mhz=1.0, center_mhz=2450.0
    )
    assert plan["limited"] is True
    assert len(plan["segments"]) == 1
    seg = plan["segments"][0]
    assert seg["covers"] == (2449.5, 2450.5)
    assert seg["span_mhz"] == pytest.approx(1.0)
    assert seg["center_mhz"] == pytest.approx(2450.0)


def test_narrowed_window_always_within_target_band_no_out_of_band_labeling():
    """域三十二 R139 轴如实核心：收窄窗 ⊆ target_band 且 ⊆ [center±bw/2]——
    绝不把窗外频点错标成带内观测（旧 56MHz 两段计划把窄窗内容标满全带）。"""
    band = (2400.0, 2483.5)
    for center in (2401.0, 2441.75, 2450.0, 2483.0):
        plan = enforce_bandwidth_limit(band, device_bw_mhz=1.0, center_mhz=center)
        lo, hi = plan["segments"][0]["covers"]
        assert band[0] <= lo < hi <= band[1]  # 窗在带内（交集语义）
        assert lo >= center - 0.5 - 1e-12 and hi <= center + 0.5 + 1e-12  # 窗在设备窗内


def test_center_mhz_default_is_band_midpoint_compat():
    """center 缺省 None=带中点（兼容既有调用）：带宽不足时窗以带中点对称。"""
    plan = enforce_bandwidth_limit((2400.0, 2483.5), device_bw_mhz=10.0)
    assert plan["limited"] is True
    seg = plan["segments"][0]
    assert seg["covers"] == (2436.75, 2446.75)  # 2441.75 ± 5
    assert seg["center_mhz"] == pytest.approx(2441.75)


def test_full_58g_band_104mhz_at_1mhz_narrows_around_center():
    plan = enforce_bandwidth_limit(
        (5725.0, 5829.0), device_bw_mhz=1.0, center_mhz=5777.0
    )
    assert plan["limited"] is True
    assert len(plan["segments"]) == 1
    assert plan["segments"][0]["covers"] == (5776.5, 5777.5)


def test_center_near_band_edge_clips_window_by_band_edge():
    """center 靠带缘：窗被带缘截短（span<bw，交集语义），不越带。"""
    plan = enforce_bandwidth_limit(
        (2400.0, 2483.5), device_bw_mhz=2.0, center_mhz=2400.5
    )
    seg = plan["segments"][0]
    assert seg["covers"] == (2400.0, 2401.5)  # 设备窗 [2399.5,2401.5] 与带交集
    assert seg["span_mhz"] == pytest.approx(1.5)


def test_empty_intersection_between_device_window_and_band_raises():
    """交集空（center 距带过远，设备窗与带不相交）→ ValueError 拒收（旧语义
    无此态：多段恒有覆盖）。"""
    with pytest.raises(ValueError) as excinfo:
        enforce_bandwidth_limit(
            (2400.0, 2410.0), device_bw_mhz=1.0, center_mhz=2450.0
        )
    assert "bandwidth_narrowed" in str(excinfo.value)


@pytest.mark.parametrize(
    "bad_center", [float("nan"), float("inf"), -float("inf")]
)
def test_non_finite_or_non_numeric_center_raises(bad_center):
    """center 非有限实数（NaN/±Inf）→ ValueError（数字字符串与 device_bw 口径
    一致——float() 可解析即收）。"""
    with pytest.raises(ValueError):
        enforce_bandwidth_limit((2400.0, 2483.5), device_bw_mhz=1.0, center_mhz=bad_center)


def test_exactly_56mhz_stays_single_segment():
    plan = enforce_bandwidth_limit((2400.0, 2456.0))
    assert plan["limited"] is False
    assert plan["note"] is None
    assert len(plan["segments"]) == 1
    seg = plan["segments"][0]
    assert seg["span_mhz"] == pytest.approx(56.0)
    assert seg["center_mhz"] == pytest.approx(2428.0)
    assert seg["covers"] == (2400.0, 2456.0)


def test_55_9mhz_stays_single_segment():
    plan = enforce_bandwidth_limit((100.0, 155.9))
    assert plan["limited"] is False
    assert len(plan["segments"]) == 1
    seg = plan["segments"][0]
    assert seg["span_mhz"] == pytest.approx(55.9)
    assert seg["center_mhz"] == pytest.approx(127.95)


def test_band_fully_outside_freq_range_raises_monitor_error():
    with pytest.raises(MonitorError) as excinfo:
        enforce_bandwidth_limit((6100.0, 6200.0))
    assert "6100" in str(excinfo.value)


def test_band_partially_outside_freq_range_raises_monitor_error():
    with pytest.raises(MonitorError):
        enforce_bandwidth_limit((5900.0, 6100.0))


def test_monitor_error_is_runtime_error_subclass():
    assert issubclass(MonitorError, RuntimeError)


@pytest.mark.parametrize("band", [(2450.0, 2400.0), (100.0, 100.0)])
def test_lo_not_below_hi_raises_value_error(band):
    with pytest.raises(ValueError):
        enforce_bandwidth_limit(band)


@pytest.mark.parametrize(
    "bad_bw", [0.0, 0, -56.0, float("nan"), float("inf")]
)
def test_invalid_device_bw_raises_value_error(bad_bw):
    with pytest.raises(ValueError):
        enforce_bandwidth_limit((2400.0, 2440.0), device_bw_mhz=bad_bw)


@pytest.mark.parametrize(
    "bad_range",
    [
        (6000.0, 70.0),
        (70.0,),
        (70.0, 6000.0, 9000.0),
        (float("nan"), 6000.0),
        (70.0, float("inf")),
    ],
)
def test_invalid_freq_range_shape_raises_value_error(bad_range):
    with pytest.raises(ValueError):
        enforce_bandwidth_limit((2400.0, 2440.0), freq_range_mhz=bad_range)


def test_bad_target_band_shape_raises_value_error():
    with pytest.raises(ValueError):
        enforce_bandwidth_limit((2400.0,))
    with pytest.raises(ValueError):
        enforce_bandwidth_limit([2400.0, 2410.0, 2420.0])
    with pytest.raises(ValueError):
        enforce_bandwidth_limit((float("nan"), 2410.0))


def test_narrowed_segment_center_is_window_midpoint():
    """收窄段 center=实际窗中点（旧多段各段中点用例的收窄单窗版）。"""
    plan = enforce_bandwidth_limit(
        (2400.0, 2483.5), device_bw_mhz=1.0, center_mhz=2450.0
    )
    seg = plan["segments"][0]
    lo, hi = seg["covers"]
    assert seg["center_mhz"] == pytest.approx((lo + hi) / 2.0)
    assert seg["center_mhz"] - lo == pytest.approx(seg["span_mhz"] / 2.0)


def test_note_carries_reason_target_band_window_and_center():
    """域三十二 R139：note 附 bandwidth_narrowed + target_band 原值 + 实际窗 +
    center（旧 note 只携 reason+requested 宽度，作废）。"""
    plan = enforce_bandwidth_limit(
        (2400.0, 2483.5), device_bw_mhz=1.0, center_mhz=2450.0
    )
    note = plan["note"]
    assert isinstance(note, str)
    assert "bandwidth_narrowed" in note
    assert "2400.0" in note and "2483.5" in note  # target_band 原值
    assert "2449.5" in note and "2450.5" in note  # 实际窗
    assert "2450.0" in note  # center
    unlimited = enforce_bandwidth_limit((2400.0, 2430.0))
    assert unlimited["note"] is None


@pytest.mark.parametrize("width", [56.1, 83.5, 104.0, 112.0, 168.0])
def test_any_over_bw_band_yields_exactly_one_narrowed_segment(width):
    """域三十二 R139：超带宽恒收窄单段（旧 ceil 分段计数公式随多段语义作废）。"""
    plan = enforce_bandwidth_limit((1000.0, 1000.0 + width), device_bw_mhz=30.0)
    assert plan["limited"] is True
    assert len(plan["segments"]) == 1
    seg = plan["segments"][0]
    assert seg["span_mhz"] <= 30.0 * (1.0 + 1e-9)  # 窗宽 ≤ 设备带宽


def test_custom_widened_freq_range_admits_formerly_out_of_range_band():
    plan = enforce_bandwidth_limit(
        (6100.0, 6200.0), freq_range_mhz=(70.0, 7000.0), device_bw_mhz=1.0,
        center_mhz=6150.0,
    )
    segs = plan["segments"]
    assert plan["limited"] is True  # 100MHz > 1MHz → 收窄单窗
    assert len(segs) == 1
    assert segs[0]["covers"] == (6149.5, 6150.5)


def test_output_and_segment_shape():
    plan = enforce_bandwidth_limit(
        (2400.0, 2483.5), device_bw_mhz=1.0, center_mhz=2450.0
    )
    assert set(plan) == {"segments", "limited", "note"}
    for seg in plan["segments"]:
        assert set(seg) == {"center_mhz", "span_mhz", "covers"}
        assert isinstance(seg["covers"], tuple)


def test_integer_inputs_accepted():
    plan = enforce_bandwidth_limit((2400, 2456), device_bw_mhz=56)
    assert plan["limited"] is False
    assert plan["segments"][0]["span_mhz"] == pytest.approx(56.0)


def test_narrowed_window_width_capped_by_device_bw():
    """收窄窗宽恒 ≤ device_bw（交集语义上界；旧「分段全覆盖带」口径作废——
    带宽不足时**如实承认**只看得到窗内）。"""
    lo, hi = 950.0, 1075.5
    plan = enforce_bandwidth_limit((lo, hi), device_bw_mhz=30.0, center_mhz=1000.0)
    seg = plan["segments"][0]
    assert plan["limited"] is True
    assert seg["covers"] == (985.0, 1015.0)
    assert seg["span_mhz"] == pytest.approx(30.0)


# ---------------------------------- B10 对抗审查回归（恰界容差/note 精度）
# （域三十二 R139 新语义改写：多段回归项改收窄口径，容差语义不变）


def test_just_over_bw_within_relative_tolerance_stays_single_segment():
    """低#3 回归：宽度=56·(1+1e-12)（浮点噪声级超出，≤1e-9 相对容差）→ 单段
    limited=False 且完整覆盖带顶（口径不随 R139 变——恰界噪声不误判受限）。"""
    lo = 2400.0
    hi = lo + 56.0 * (1.0 + 1e-12)
    assert hi - lo > 56.0  # 前置：确属"恰界超出一丝"
    plan = enforce_bandwidth_limit((lo, hi))
    assert plan["limited"] is False
    assert plan["note"] is None
    assert len(plan["segments"]) == 1
    seg = plan["segments"][0]
    assert seg["covers"] == (lo, hi)  # 完整覆盖，不丢带顶
    assert seg["span_mhz"] == pytest.approx(hi - lo, rel=1e-12)
    assert seg["center_mhz"] == pytest.approx((lo + hi) / 2.0)


def test_clearly_over_bw_just_above_tolerance_narrows_single_window():
    """低#3 对照（R139 改写）：56.001 MHz（超 1e-9 容差）→ 收窄单窗 56.0 宽
    （默认 center=带中点，设备窗完整在带内），limited=True。"""
    plan = enforce_bandwidth_limit((2400.0, 2456.001))
    assert plan["limited"] is True
    assert len(plan["segments"]) == 1
    seg = plan["segments"][0]
    assert seg["span_mhz"] == pytest.approx(56.0)
    assert seg["covers"][0] == pytest.approx(2400.0 + 0.0005)
    assert seg["covers"][1] == pytest.approx(2456.0005)


def test_note_reports_full_precision_values_without_truncation():
    """低#3 回归（R139 口径）：note 全精度 repr——target_band 真值 1100.0000001
    不被 :g 截成 1100（target_band 原值/实际窗全精度入 note）。"""
    plan = enforce_bandwidth_limit(
        (1000.0, 1100.0000001), device_bw_mhz=100.0, center_mhz=1050.0
    )
    note = plan["note"]
    assert "bandwidth_narrowed" in note
    assert "100.0000001" in note


# --------------------- B77 对抗回归（I-1：带宽足够路径的窗套带校验 + M-1 步长口径）


def test_width_sufficient_band_outside_device_window_empty_intersection_raises():
    """B77 I-1：窄带 (2400,2401) @ bw=2、center=2450——宽度足但真实采集窗
    [2449,2451] 与带交集空 → ValueError 拒收（旧口径恒取带中点单段
    limited=False covers=(2400,2401)，monitor.csv 全部 bin 行标在真实窗外且
    run completed 静默错标）。"""
    with pytest.raises(ValueError) as excinfo:
        enforce_bandwidth_limit(
            (2400.0, 2401.0), device_bw_mhz=2.0, center_mhz=2450.0
        )
    assert "bandwidth_narrowed" in str(excinfo.value)


def test_width_sufficient_window_partially_overlapping_narrows_to_intersection():
    """B77 I-1：带宽足、真实窗与带部分相交 → 按交集收窄单窗+声明（语义同
    带宽不足分支复用）：带 (2400,2401) @ bw=2、center=2401.5 → 窗
    [2400.5,2402.5] 与带交集 (2400.5,2401.0)。"""
    plan = enforce_bandwidth_limit(
        (2400.0, 2401.0), device_bw_mhz=2.0, center_mhz=2401.5
    )
    assert plan["limited"] is True
    assert len(plan["segments"]) == 1
    seg = plan["segments"][0]
    assert seg["covers"] == (2400.5, 2401.0)
    assert seg["span_mhz"] == pytest.approx(0.5)
    assert seg["center_mhz"] == pytest.approx(2400.75)
    note = plan["note"]
    assert "bandwidth_narrowed" in note
    assert "2400.5" in note and "2401.0" in note  # 实际窗入声明
    assert "2401.5" in note  # center


def test_width_sufficient_center_at_band_midpoint_zero_regression():
    """B77 I-1 零回归：center 显式=带中点（窗恒套带）→ 单段全宽 limited=False
    （兼容口径不动——与 center 缺省输出完全一致）。"""
    explicit = enforce_bandwidth_limit(
        (5725.0, 5730.0), device_bw_mhz=56.0, center_mhz=5727.5
    )
    default = enforce_bandwidth_limit((5725.0, 5730.0), device_bw_mhz=56.0)
    assert explicit == default
    assert explicit["limited"] is False
    assert explicit["note"] is None
    assert explicit["segments"][0]["covers"] == (5725.0, 5730.0)
    assert explicit["segments"][0]["center_mhz"] == pytest.approx(5727.5)


def test_width_sufficient_window_fully_covering_offcenter_band_stays_full():
    """B77 I-1：带宽足且真实窗套带（center 偏移但带全落窗内）→ 不收窄
    （窗套带即满足，不要求 center=带中点）。"""
    plan = enforce_bandwidth_limit(
        (2400.0, 2408.0), device_bw_mhz=20.0, center_mhz=2406.0
    )
    assert plan["limited"] is False
    assert plan["note"] is None
    seg = plan["segments"][0]
    assert seg["covers"] == (2400.0, 2408.0)
    assert seg["center_mhz"] == pytest.approx(2404.0)  # 段中心=带中点（原口径不动）


@pytest.mark.parametrize(
    "band, bw, center",
    [
        ((2400.0, 2483.5), 1.0, 2450.0),   # 带宽不足成因（宽度超）
        ((2400.0, 2401.0), 2.0, 2401.5),   # 窗不套带成因（宽度足、部分相交）
    ],
)
def test_narrowed_note_states_axis_step_convention(band, bw, center):
    """B77 M-1：bandwidth_narrowed note 附步长口径 axis_step_mhz=span/nfft
    （收窄段步长=span/nfft≠fs/nfft，防读数者按全带宽轴误换算）——两种收窄
    成因（带宽不足/窗不套带）同口径。"""
    plan = enforce_bandwidth_limit(band, device_bw_mhz=bw, center_mhz=center)
    assert "axis_step_mhz=span/nfft" in plan["note"]
    assert "fs/nfft" in plan["note"]
