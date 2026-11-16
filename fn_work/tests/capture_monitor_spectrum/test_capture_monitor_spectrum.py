"""capture_monitor_spectrum 行为用例：验收 slug=monitor_capture（FFT 谱 bin+限带收窄+自漏扣除+流异常透传）。

〔域三十二 R139 新语义改写（2026-11-05）：device_bw 语义=真实采集带宽（backend
fs，调用方注入）；旧 56MHz 两段轮转计划（换段只轮转标签不调谐、sim 与真机全
错标）作废——带宽不足改收窄单窗+plan meta 声明；缺省不再落 56 假值（未注入时
按 target_band 宽作单段全覆盖轴）。轴断言族随新语义改写，其余行为用例零回归。〕

〔B77 I-1 追加（2026-11-05）：带宽足够=宽度足够且窗套带——窄带不含 LO
（宽度足但真实窗与带交集空）→ 调用时 ValueError 拒收不产块（旧口径全轴
窗外错标）。〕
"""
import math

import numpy as np
import pytest

from src.calibrate_leakage.calibrate_leakage import CalibrationWarn, calibrate_leakage
from src.capture_monitor_spectrum.capture_monitor_spectrum import (
    MonitorError,
    capture_monitor_spectrum,
)
from src.manage_backend_registry.register_backend import BackendError

DEV_BW = 56.0  # 真实采集带宽注入用（模拟 backend fs=56MHz 的真值注入口径）
BAND_SINGLE = (2400.0, 2408.0)  # 8 MHz 单段带


def _tone_samples(offset_mhz=7.0, n=64, fs_mhz=DEV_BW):
    """单音复基带样本：offset_mhz 取 fs/nfft 的整数倍（7.0 = 8 bin × 0.875）时正好落在 bin 中心。"""
    phase = 2.0 * np.pi * offset_mhz * np.arange(n) / fs_mhz
    return np.exp(1j * phase).tolist()


def _block(samples, ts=0, overflow=False):
    return {"samples": samples, "ts": ts, "overflow": overflow}


def test_monitor_capture_tone_bin_peak_freq_follows_injected_real_bw():
    """域三十二 R139：注入 device_bw=56（真实 fs 口径）→ 频轴=段中心±28MHz、
    峰 bin=2404+7.0（单音块 fs=56 合成，nfft=64 频偏 7.0 恰为 bin 中心）——
    轴随注入真值而非旧 56 常量/带宽带宽。"""
    params = {"target_band": BAND_SINGLE, "nfft": 64, "device_bw_mhz": DEV_BW}
    blocks = list(capture_monitor_spectrum(None, [_block(_tone_samples(7.0))], params))
    assert len(blocks) == 1
    bins = blocks[0]["bins"]
    assert len(bins) == 64
    assert bins[0]["freq_mhz"] == pytest.approx(2404.0 - DEV_BW / 2.0)  # 轴=中心±fs/2
    peak = max(bins, key=lambda row: row["power_db"])
    assert peak["freq_mhz"] == pytest.approx(2404.0 + 7.0, abs=1e-6)
    others = [row["power_db"] for row in bins if row is not peak]
    assert peak["power_db"] > max(others) + 10.0  # 单音能量集中，显著高于旁瓣


def test_monitor_capture_default_no_device_bw_axis_is_band_width():
    """域三十二 R139：缺省不落 56 假值——device_bw 未注入时按 target_band 宽作
    单段全覆盖轴（轴宽=带宽=全覆盖标签，至少不谎标窗外）。"""
    params = {"target_band": BAND_SINGLE, "nfft": 64}
    blocks = list(capture_monitor_spectrum(None, [_block(_tone_samples(1.0, 64, 8.0))], params))
    plan = blocks[0]["plan"]
    assert plan["limited"] is False  # 轴宽=带宽：带全覆盖，无收窄声明
    assert plan["note"] is None
    freqs = [row["freq_mhz"] for row in blocks[0]["bins"]]
    assert freqs[0] == pytest.approx(2400.0)  # 轴=带下界
    assert freqs[-1] == pytest.approx(2408.0 - 8.0 / 64.0)  # 步长=带宽/nfft，不越带顶
    assert max(freqs) <= 2408.0 + 1e-9
    assert min(freqs) >= 2400.0 - 1e-9


def test_monitor_capture_narrowed_plan_single_window_declared_in_meta():
    """域三十二 R139：83.5MHz 带 @ 真实 fs=1MHz、LO center=2450 → 收窄单窗计划
    [2449.5,2450.5]（旧两段轮转 [2400,2456]/[2456,2483.5] 作废——换段不调谐全
    错标）；plan 首块声明 limited=True + note='bandwidth_narrowed'+实际窗，
    产出块恒段 0、中心=窗中心。"""
    params = {
        "target_band": (2400.0, 2483.5),
        "device_bw_mhz": 1.0,
        "center_mhz": 2450.0,
    }
    stream = [_block(_tone_samples()) for _ in range(3)]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    plan = blocks[0]["plan"]
    assert plan["limited"] is True
    assert "bandwidth_narrowed" in plan["note"]
    assert len(plan["segments"]) == 1
    assert plan["segments"][0]["covers"] == (2449.5, 2450.5)  # 实际窗入声明
    assert [b["segment"] for b in blocks] == [0, 0, 0]  # 单窗：无段轮转
    assert all(b["center_mhz"] == pytest.approx(2450.0) for b in blocks)
    assert "plan" not in blocks[1]  # 计划只附首块


def test_monitor_capture_real_fs_1mhz_axis_center_half_mhz_step_976hz():
    """域三十二 R139 验收①口径：fs=1MHz/nfft=1024 → 轴=中心±0.5MHz、步长=
    fs/1024=0.9765625kHz、块 bins 值域全落真实窗 [2449.5,2450.5] 且唯一频点
    数=1024（旧口径轴=56MHz 两段错标，作废）。"""
    params = {
        "target_band": (2400.0, 2483.5),
        "nfft": 1024,
        "device_bw_mhz": 1.0,
        "center_mhz": 2450.0,
    }
    rng = np.random.default_rng(13)
    samples = (rng.standard_normal(1024) + 1j * rng.standard_normal(1024)).tolist()
    blocks = list(capture_monitor_spectrum(None, [_block(samples)], params))
    bins = blocks[0]["bins"]
    freqs = [row["freq_mhz"] for row in bins]
    assert len(bins) == 1024
    assert len(set(freqs)) == 1024  # 唯一频点数=nfft
    assert freqs[0] == pytest.approx(2449.5)  # 中心−fs/2
    assert freqs[-1] == pytest.approx(2450.5 - 1.0 / 1024.0)
    steps = [b - a for a, b in zip(freqs, freqs[1:])]
    assert all(s == pytest.approx(1.0 / 1024.0, rel=1e-9) for s in steps)  # 步长=fs/1024≈0.9765625kHz
    assert all(2449.5 - 1e-9 <= f <= 2450.5 + 1e-9 for f in freqs)  # 值域全落真实窗


def test_monitor_capture_narrowed_span_below_bw_offsets_scaled_in_window():
    """域三十二 R139：收窄段 span<device_bw 时 offsets 等比缩放（沿既有收窄
    末段手法）——带 (5900,6000)、fs=44、center=5910 → 设备窗 [5888,5932] 与带
    交集 [5900,5932]（span=32<44）→ 频轴=窗中心±16，全落实际窗、不越带缘。"""
    params = {
        "target_band": (5900.0, 6000.0),
        "nfft": 64,
        "device_bw_mhz": 44.0,
        "center_mhz": 5910.0,
    }
    stream = [_block(_tone_samples()) for _ in range(2)]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    plan = blocks[0]["plan"]
    assert plan["limited"] is True
    assert plan["segments"][0]["covers"] == (5900.0, 5932.0)
    assert blocks[0]["center_mhz"] == pytest.approx(5916.0)  # 窗中心
    freqs = [row["freq_mhz"] for row in blocks[0]["bins"]]
    assert freqs[0] == pytest.approx(5900.0)  # 频轴=窗中心±span/2
    assert freqs[-1] == pytest.approx(5932.0 - 32.0 / 64.0)
    assert max(freqs) <= 5932.0 + 1e-9  # 不越实际窗顶
    assert min(freqs) >= 5900.0 - 1e-9  # 不越带缘（不谎标窗外）
    assert freqs == sorted(freqs)


def test_monitor_capture_narrowed_empty_intersection_raises_value_error():
    """域三十二 R139：设备窗与带交集空（center 距带过远）→ 调用时 ValueError
    拒收（不产出任何错标块）。"""
    with pytest.raises(ValueError):
        capture_monitor_spectrum(
            None,
            [],
            {
                "target_band": (2400.0, 2410.0),
                "device_bw_mhz": 1.0,
                "center_mhz": 2450.0,
            },
        )


def test_monitor_capture_width_sufficient_band_outside_window_raises_no_blocks():
    """B77 I-1：窄带 (2400,2401) @ fs=2MHz、LO center=2450——带宽足（1MHz ≤
    2MHz）但真实采集窗 [2449,2451] 不含带 → 调用时 ValueError 拒收、不产块
    （旧口径单段带中点计划 covers=(2400,2401) limited=False，monitor.csv 全部
    bin 行标在真实窗外且 run completed 静默错标；生产经 scenario.monitor.
    target_band+backend 真值注入触达）。"""
    consumed = []

    def stream():
        consumed.append("pulled")  # pragma: no cover — 拒收在流消费前

        yield _block(_tone_samples())

    with pytest.raises(ValueError):
        capture_monitor_spectrum(
            None,
            stream(),
            {
                "target_band": (2400.0, 2401.0),
                "device_bw_mhz": 2.0,
                "center_mhz": 2450.0,
            },
        )
    assert consumed == []  # 计划在调用时即拒收：流从未被拉取，零块产出


def test_monitor_capture_scenario_explicit_keys_reach_plan():
    """域三十二 R139：params 三级优先透传——场景显式 device_bw_mhz/center_mhz
    直达计划（上游 record 注入 setdefault 不覆盖显式键的配套口径）。"""
    params = {
        "target_band": (2400.0, 2483.5),
        "device_bw_mhz": 2.0,
        "center_mhz": 2410.0,
    }
    blocks = list(capture_monitor_spectrum(None, [_block(_tone_samples())], params))
    assert blocks[0]["plan"]["segments"][0]["covers"] == (2409.0, 2411.0)


def test_monitor_capture_ts_passthrough():
    """流块 ts 透传为 timestamp_ms。"""
    params = {"target_band": BAND_SINGLE, "nfft": 64}
    stream = [_block(_tone_samples(), ts=101), _block(_tone_samples(), ts=202)]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    assert [b["timestamp_ms"] for b in blocks] == [101, 202]


def test_monitor_capture_ts_missing_falls_back_to_block_index():
    """ts 键缺失→产出块序号兜底（0,1,…，跳过块不占号）。"""
    params = {"target_band": BAND_SINGLE, "nfft": 64}
    stream = [{"samples": _tone_samples()}, {"samples": _tone_samples()}]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    assert [b["timestamp_ms"] for b in blocks] == [0, 1]


def test_monitor_capture_overflow_passthrough():
    """流块 overflow 标志透传到块 meta；缺省 False。"""
    params = {"target_band": BAND_SINGLE, "nfft": 64}
    stream = [_block(_tone_samples(), overflow=True), _block(_tone_samples())]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    assert blocks[0]["overflow"] is True
    assert blocks[1]["overflow"] is False


def test_monitor_capture_leakage_table_corrects_power(tmp_path):
    """ctx 含 leakage_table_path（5 点平坦表 -10dB）→逐 bin corrected=原功率-10 且标注 True。"""
    points = [{"freq_mhz": f, "coupling_db": -10.0} for f in (2400.0, 2425.0, 2450.0, 2475.0, 2500.0)]
    table_path = tmp_path / "leak5.json"
    calibrate_leakage(session_data={"points": points, "out_path": str(table_path)})
    rng = np.random.default_rng(7)
    samples = (rng.standard_normal(64) + 1j * rng.standard_normal(64)).tolist()
    params = {"target_band": BAND_SINGLE, "nfft": 64}
    raw = list(capture_monitor_spectrum(None, [_block(samples)], params))[0]
    corrected = list(
        capture_monitor_spectrum({"leakage_table_path": str(table_path)}, [_block(samples)], params)
    )[0]
    assert raw["leak_corrected"] is False
    assert corrected["leak_corrected"] is True
    for raw_row, cor_row in zip(raw["bins"], corrected["bins"]):
        assert cor_row["freq_mhz"] == pytest.approx(raw_row["freq_mhz"])
        assert cor_row["power_db"] == pytest.approx(raw_row["power_db"] - 10.0, abs=1e-9)


def test_monitor_capture_leakage_table_missing_marks_false_no_raise(tmp_path):
    """表文件缺失→不抛异常、不扣不改（与无表基线完全一致），标注 False。"""
    params = {
        "target_band": BAND_SINGLE,
        "nfft": 64,
        "leakage_table_path": str(tmp_path / "absent.json"),
    }
    blocks = list(capture_monitor_spectrum(None, [_block(_tone_samples())], params))
    assert blocks[0]["leak_corrected"] is False
    baseline = list(
        capture_monitor_spectrum(None, [_block(_tone_samples())], {"target_band": BAND_SINGLE, "nfft": 64})
    )[0]
    assert blocks[0]["bins"] == baseline["bins"]


def test_monitor_capture_leakage_table_empty_no_deduct_no_raise(tmp_path):
    """空标定表（标定会话 points=[] 真实产出 "table": []）→不抛不扣：
    leak_corrected=False、bins 与无表基线一致，块 meta 附 leak_note='empty_table'。"""
    table_path = tmp_path / "leak_empty.json"
    with pytest.raises(CalibrationWarn):  # 0 点 < 3：表已写出（insufficient）并抛警告
        calibrate_leakage(session_data={"points": [], "out_path": str(table_path)})
    params = {
        "target_band": BAND_SINGLE,
        "nfft": 64,
        "leakage_table_path": str(table_path),
    }
    blocks = list(capture_monitor_spectrum(None, [_block(_tone_samples())], params))
    assert blocks[0]["leak_corrected"] is False
    assert blocks[0]["leak_note"] == "empty_table"
    baseline = list(
        capture_monitor_spectrum(None, [_block(_tone_samples())], {"target_band": BAND_SINGLE, "nfft": 64})
    )[0]
    assert blocks[0]["bins"] == baseline["bins"]
    assert "leak_note" not in baseline  # 有表可扣/无表时不出现空表标注


def test_monitor_capture_nan_block_skipped_and_counted():
    """IQ 含 NaN 的块跳过不产出，计数透传到下一产出块 invalid_blocks_so_far。"""
    params = {"target_band": BAND_SINGLE, "nfft": 64}
    bad = [complex(np.nan, 0.5)] * 64
    stream = [_block(_tone_samples()), _block(bad), _block(_tone_samples())]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    assert len(blocks) == 2
    assert blocks[0]["invalid_blocks_so_far"] == 0
    assert blocks[1]["invalid_blocks_so_far"] == 1


def test_monitor_capture_empty_block_skipped():
    """空样本块/缺 samples 键的块跳过不产出、不计无效。"""
    params = {"target_band": BAND_SINGLE, "nfft": 64}
    stream = [
        _block(_tone_samples()),
        _block([]),
        {"ts": 9},  # 缺 samples 键
        _block(_tone_samples()),
    ]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    assert len(blocks) == 2
    assert all(b["invalid_blocks_so_far"] == 0 for b in blocks)


def test_monitor_capture_max_bins_truncates():
    """max_bins=8 截断每块 bins 数（保低频端、升序频轴不变）——缺省轴=带宽带宽
    口径下截断保留带内最低端（域三十二 R139）。"""
    params = {"target_band": BAND_SINGLE, "nfft": 32, "max_bins": 8}
    blocks = list(capture_monitor_spectrum(None, [_block(_tone_samples(n=32))], params))
    bins = blocks[0]["bins"]
    assert len(bins) == 8
    freqs = [row["freq_mhz"] for row in bins]
    assert freqs == sorted(freqs)
    assert freqs[0] == pytest.approx(2404.0 - 8.0 / 2.0)  # 截断保留频轴最低端（轴宽=带宽）


def test_monitor_capture_monitor_error_passthrough():
    """目标频段超设备能力域→enforce_bandwidth_limit 的 MonitorError 调用时透传。"""
    with pytest.raises(MonitorError):
        capture_monitor_spectrum(None, [], {"target_band": (10.0, 20.0)})


def test_monitor_capture_value_error_bad_band():
    """target_band 形状非法（lo>=hi）→调用时 ValueError 透传。"""
    with pytest.raises(ValueError):
        capture_monitor_spectrum(None, [], {"target_band": (2400.0, 2400.0)})


def test_monitor_capture_value_error_bad_device_bw():
    """device_bw 非法（0/负/NaN）→调用时 ValueError 透传（真实带宽注入域守门）。"""
    for bad in (0.0, -1.0, float("nan")):
        with pytest.raises(ValueError):
            capture_monitor_spectrum(
                None, [], {"target_band": BAND_SINGLE, "device_bw_mhz": bad}
            )


def test_monitor_capture_backend_error_passthrough():
    """流迭代抛 BackendError→生成器消费时原样透传（不吞不改型）。"""
    def breaking_stream():
        raise BackendError("CH2 失联")
        yield  # pragma: no cover

    gen = capture_monitor_spectrum(None, breaking_stream(), {"target_band": BAND_SINGLE})
    with pytest.raises(BackendError):
        list(gen)


def test_monitor_capture_non_dict_chunk_raises_monitor_error():
    """流块非 dict（流协议破坏=流中断）→迭代时 MonitorError（走停发射路径）。"""
    gen = capture_monitor_spectrum(None, ["not-a-dict"], {"target_band": BAND_SINGLE})
    with pytest.raises(MonitorError):
        list(gen)


def test_monitor_capture_meta_key_set():
    """产出块 meta 键集稳定：首块=基础键+plan，后续块=基础键。"""
    base = {
        "timestamp_ms",
        "segment",
        "center_mhz",
        "bins",
        "overflow",
        "leak_corrected",
        "invalid_blocks_so_far",
    }
    params = {"target_band": BAND_SINGLE, "nfft": 64}
    stream = [_block(_tone_samples()), _block(_tone_samples())]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    assert set(blocks[0]) == base | {"plan"}
    assert set(blocks[1]) == base
    assert isinstance(blocks[0]["segment"], int)


def test_monitor_capture_noise_power_finite():
    """纯噪声块→每 bin power_db 为有限 float，缺省频轴覆盖带宽全宽（轴宽=带宽，
    域三十二 R139：不落 56 假值）。"""
    rng = np.random.default_rng(11)
    samples = (rng.standard_normal(128) + 1j * rng.standard_normal(128)).tolist()
    params = {"target_band": BAND_SINGLE, "nfft": 128}
    blocks = list(capture_monitor_spectrum(None, [_block(samples)], params))
    bins = blocks[0]["bins"]
    assert len(bins) == 128
    assert all(isinstance(r["power_db"], float) and math.isfinite(r["power_db"]) for r in bins)
    assert bins[0]["freq_mhz"] == pytest.approx(2400.0)
    assert bins[-1]["freq_mhz"] == pytest.approx(2408.0 - 8.0 / 128.0)


# ----------------------------- B10 对抗审查回归（泄漏表单次读入；末段频轴项随 R139 改写）


def test_monitor_capture_leakage_table_read_once_per_call(monkeypatch, tmp_path):
    """低#5 回归：同一采集调用（生成器生命周期）泄漏表只读一次——两块同段频轴
    去重后 _load_table 计数=1（旧口径逐块逐频点重读 2×64 次）；且各块按本块
    功率扣除（corrected=本块原始读数−10 dB，非共享首块同频点的结果）。"""
    import src.calibrate_leakage.calibrate_leakage as leakage_mod

    points = [{"freq_mhz": f, "coupling_db": -10.0} for f in (2376.0, 2404.0, 2432.0)]
    table_path = tmp_path / "leak_flat.json"
    calibrate_leakage(session_data={"points": points, "out_path": str(table_path)})

    reads = {"count": 0}
    real_load = leakage_mod._load_table

    def counting_load(path):
        reads["count"] += 1
        return real_load(path)

    monkeypatch.setattr(leakage_mod, "_load_table", counting_load)

    rng_a, rng_b = np.random.default_rng(3), np.random.default_rng(5)
    samples_a = (rng_a.standard_normal(64) + 1j * rng_a.standard_normal(64)).tolist()
    samples_b = (rng_b.standard_normal(64) + 1j * rng_b.standard_normal(64)).tolist()
    params = {"target_band": BAND_SINGLE, "nfft": 64, "leakage_table_path": str(table_path)}
    corrected_blocks = list(
        capture_monitor_spectrum(None, [_block(samples_a), _block(samples_b)], params)
    )
    assert len(corrected_blocks) == 2
    assert all(b["leak_corrected"] is True for b in corrected_blocks)
    assert reads["count"] == 1  # 表只被读一次

    # 扣除语义逐块独立：corrected = 本块原始读数 − 10 dB（平坦耦合表）
    raw_blocks = list(
        capture_monitor_spectrum(
            None,
            [_block(samples_a), _block(samples_b)],
            {"target_band": BAND_SINGLE, "nfft": 64},
        )
    )
    for raw, corrected in zip(raw_blocks, corrected_blocks):
        for raw_row, cor_row in zip(raw["bins"], corrected["bins"]):
            assert cor_row["freq_mhz"] == pytest.approx(raw_row["freq_mhz"])
            assert cor_row["power_db"] == pytest.approx(raw_row["power_db"] - 10.0, abs=1e-9)


# ------------------- 域三十八 R165（B93）：subscan 段轮转四族 -------------------
#
# 形态：target_band (2448,2452)、fs=1MHz、center=2450、span=4MHz → N=ceil(4/1)=4 段
# （段宽=1MHz，段中心 2448.5/2449.5/2450.5/2451.5 均分窗内、covers 精确铺满），
# 每段块预算=1000 护栏均分（250/段），总产出=1000 块；sim 无 set_rx_freq 鸭子 →
# 谱不变如实、轴标注按段中心轮转。

_SUBSCAN_PARAMS = {
    "target_band": (2448.0, 2452.0),
    "nfft": 64,
    "device_bw_mhz": 1.0,
    "center_mhz": 2450.0,
    "subscan_span_mhz": 4.0,
}
_SUBSCAN_TOTAL = 1000  # 4 段 × 250 块/段（1000 块护栏均分）


def test_monitor_capture_subscan_axes_within_each_segment_window():
    """R165 族①（每段轴窗内+段标注）：子扫 4 段——产出块 subscan_segment 按
    250 块/段顺序轮转，每块频轴=段中心±段宽/2（=±fs/2，全落本段窗内不越邻段），
    covers 跨段铺满 [2448,2452]；同一样本逐段功率不变（sim 谱不变如实——只有
    轴标注轮转）。"""
    samples = _tone_samples(0.0, 64, 1.0)  # DC 单音：全部 64 bin 功率逐块可复算
    stream = [_block(samples) for _ in range(_SUBSCAN_TOTAL)]
    blocks = list(capture_monitor_spectrum(None, stream, dict(_SUBSCAN_PARAMS)))
    assert len(blocks) == _SUBSCAN_TOTAL  # 预算尽收尾：流余量不再产出
    for k, blk in enumerate(blocks):
        expected_seg = k // 250
        expected_center = 2448.5 + expected_seg
        assert blk["segment"] == expected_seg
        assert blk["subscan_segment"] == expected_seg
        assert isinstance(blk["subscan_segment"], int)
        assert blk["subscan_center_mhz"] == pytest.approx(expected_center, abs=1e-9)
        assert isinstance(blk["subscan_center_mhz"], float)
        assert blk["center_mhz"] == pytest.approx(expected_center, abs=1e-9)
        freqs = [row["freq_mhz"] for row in blk["bins"]]
        # 轴=段中心±段宽/2（段宽=fs=1）：全落本段窗内、不越邻段
        assert all(
            expected_center - 0.5 - 1e-9 <= f <= expected_center + 0.5 + 1e-9
            for f in freqs
        )
        assert freqs == sorted(freqs)
    # 段界翻转实证：249→250 块处段 0→1（轴起点 2448.0→2449.0）
    first_freqs = [r["freq_mhz"] for r in blocks[0]["bins"]]
    second_freqs = [r["freq_mhz"] for r in blocks[250]["bins"]]
    assert first_freqs[0] == pytest.approx(2448.0, abs=1e-9)
    assert second_freqs[0] == pytest.approx(2449.0, abs=1e-9)
    # sim 谱不变如实：同一样本流每块功率逐 bin 一致（谱不随段标注变）
    for blk in blocks[1:]:
        assert [r["power_db"] for r in blk["bins"]] == pytest.approx(
            [r["power_db"] for r in blocks[0]["bins"]]
        )


def test_monitor_capture_subscan_plan_declared_in_first_block_meta():
    """R165 族②（subscan 声明）：plan 首块附 'subscan' 形态——subscan_span_mhz
    +段数+段宽+每段块预算+retuned=False（无鸭子=label_rotation 如实）；segments
    covers 精确铺满 [2448,2452]；声明只附首块。"""
    samples = _tone_samples(0.0, 64, 1.0)
    stream = [_block(samples) for _ in range(2)]
    blocks = list(capture_monitor_spectrum(None, stream, dict(_SUBSCAN_PARAMS)))
    plan = blocks[0]["plan"]
    assert plan["subscan"] == {
        "subscan_span_mhz": 4.0,
        "segment_count": 4,
        "segment_bw_mhz": 1.0,
        "blocks_per_segment": 250,
        "retuned": False,
        "segment_count_narrowed": False,
    }
    assert "subscan" in plan["note"] and "label_rotation" in plan["note"]
    assert plan["limited"] is False  # 未触护栏收窄
    covers = [tuple(seg["covers"]) for seg in plan["segments"]]
    assert covers == pytest.approx(
        [
            (2448.0, 2449.0),
            (2449.0, 2450.0),
            (2450.0, 2451.0),
            (2451.0, 2452.0),
        ],
        abs=1e-9,
    )
    assert "plan" not in blocks[1]  # 声明只附首块


def test_monitor_capture_subscan_backend_set_rx_freq_duck_retunes_per_segment():
    """R165 族②b（B210 鸭子换频）：backend 有 set_rx_freq → retuned=True、段切换
    先物理换频再拉块——调用序=4 段中心×1e6（Hz 口径），BackendError 透传。"""
    class _RetuneBackend:
        def __init__(self):
            self.calls: list[float] = []

        def set_rx_freq(self, hz):
            self.calls.append(float(hz))
            return float(hz)

    retuner = _RetuneBackend()
    samples = _tone_samples(0.0, 64, 1.0)
    stream = [_block(samples) for _ in range(_SUBSCAN_TOTAL)]
    blocks = list(
        capture_monitor_spectrum(
            None, stream, dict(_SUBSCAN_PARAMS), backend=retuner
        )
    )
    assert len(blocks) == _SUBSCAN_TOTAL
    assert retuner.calls == pytest.approx(
        [2448.5e6, 2449.5e6, 2450.5e6, 2451.5e6]
    )  # 每段恰一次（250 块段内不重调）
    assert blocks[0]["plan"]["subscan"]["retuned"] is True

    # 换频失败（BackendError 族）→ 生成器原样透传（流错误契约沿）
    from src.manage_backend_registry.register_backend import BackendError as _BE

    def _boom(hz):
        raise _BE("tune rejected")

    retuner.set_rx_freq = _boom
    gen = capture_monitor_spectrum(
        None,
        [_block(samples) for _ in range(3)],
        dict(_SUBSCAN_PARAMS),
        backend=retuner,
    )
    with pytest.raises(_BE):
        list(gen)


def test_monitor_capture_subscan_guardrail_narrows_segment_count():
    """R165 族②c（护栏收窄如实）：span=1001MHz @ fs=1 → N_raw=1001 超 1000 块
    护栏 → 收窄段数 1000 如实声明（segment_count_narrowed=True+limited=True+
    note 声明 1001->1000），段宽=1001/1000=1.001、每段预算=1；产出恰 1000 块
    （流余量 5 块不再产出）。"""
    params = {
        "target_band": (2448.0, 2452.0),
        "nfft": 64,
        "device_bw_mhz": 1.0,
        "center_mhz": 2450.0,
        "subscan_span_mhz": 1001.0,
    }
    samples = _tone_samples(0.0, 64, 1.0)
    stream = [_block(samples) for _ in range(1005)]
    blocks = list(capture_monitor_spectrum(None, stream, params))
    assert len(blocks) == 1000
    plan = blocks[0]["plan"]
    assert plan["subscan"]["segment_count"] == 1000
    assert plan["subscan"]["segment_count_narrowed"] is True
    assert plan["subscan"]["segment_bw_mhz"] == pytest.approx(1.001, abs=1e-9)
    assert plan["subscan"]["blocks_per_segment"] == 1
    assert plan["limited"] is True
    assert "1001->1000" in plan["note"]
    # 每段 1 块：段号=块号（0..999 逐段轮转），段窗宽 1.001 铺满 1001MHz 窗
    assert [b["subscan_segment"] for b in blocks] == list(range(1000))


def test_monitor_capture_subscan_default_single_window_zero_regression():
    """R165 族③（单窗零回归）：subscan_span_mhz 缺省/0/None → 现状单窗路径
    逐位零变——块上不出现 subscan_segment/subscan_center_mhz 键、plan 无
    'subscan' 键、段恒 0 中心=带中点（R139 全断言族承载见上）。"""
    samples = _tone_samples(1.0, 64, 8.0)
    stream = [_block(samples), _block(samples)]
    for extra in ({}, {"subscan_span_mhz": 0}, {"subscan_span_mhz": None}):
        params = {"target_band": BAND_SINGLE, "nfft": 64}
        params.update(extra)
        blocks = list(capture_monitor_spectrum(None, stream, params))
        assert len(blocks) == 2
        for blk in blocks:
            assert "subscan_segment" not in blk
            assert "subscan_center_mhz" not in blk
            assert blk["segment"] == 0
        assert "subscan" not in blocks[0]["plan"]
        assert blocks[0]["plan"]["limited"] is False
        assert blocks[0]["center_mhz"] == pytest.approx(2404.0)


def test_monitor_capture_subscan_domain_errors():
    """R165 域错：subscan_span_mhz 负/bool/NaN/非数值 → 调用时 ValueError（流
    零消费）；子扫窗越设备能力域 → MonitorError。"""
    consumed = []

    def stream():
        consumed.append("pulled")  # pragma: no cover — 拒收在流消费前
        yield _block(_tone_samples())

    for bad in (-1.0, True, float("nan"), "4"):
        with pytest.raises(ValueError, match="subscan_span_mhz"):
            capture_monitor_spectrum(
                None,
                stream(),
                {
                    "target_band": (2448.0, 2452.0),
                    "device_bw_mhz": 1.0,
                    "center_mhz": 2450.0,
                    "subscan_span_mhz": bad,
                },
            )
    assert consumed == []  # 域错先于流消费
    with pytest.raises(MonitorError):
        capture_monitor_spectrum(
            None,
            stream(),
            {
                "target_band": (2448.0, 2452.0),
                "device_bw_mhz": 1.0,
                "center_mhz": 5998.0,  # 窗 (5993,6003) 越上界 6000
                "subscan_span_mhz": 10.0,
            },
        )
    assert consumed == []
