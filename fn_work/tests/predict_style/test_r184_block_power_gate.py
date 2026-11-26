"""R184 发射段门控三态单测（域四十二；B107）：_extract_gate_segments 三态判定与短段合并、
_signal_features 透出三键与块掩码分工（规则路 duty_on／gate 保持逐点包络算法）、
结果行 gate／gate_duty、训练＝识别同源断言、R184 验收①，以及块功率门读数锚
（短周期脉冲仍判 pulse／短段阶梯／周期大于块长的低占空脉冲串）。合成 IQ、无硬件；
门限取 R184 初值。被测实现口径见 src/predict_style/predict_style.py 的
_extract_gate_segments／_signal_features docstring。
"""
from __future__ import annotations

import numpy as np
import pytest

import src.predict_style._block_power_gate as bpg
import src.predict_style.predict_style as ps
from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.predict_style._block_power_gate import _block_power_gate
from src.predict_style.predict_style import (
    _extract_gate_segments,
    _signal_features,
    predict_style,
)
from src.shared.build_joint_feature import build_joint_feature
from src.synthesize_style.gen_pulse import gen_pulse
import src.train_classifier.train_classifier as tc
from src.train_classifier.train_classifier import _scoped_profile

_B = int(bpg.GATE_BLOCK_SIZE)
_TEMPLATE_NBINS_256 = 129  # nfft=256 的谱维（nfft//2+1）
_BARE = {"kind": "cnn_dummy", "labels": list(ps.SEVEN_STYLE_LABELS)}
_RULE_KEYS = {"centroid_hz", "bandwidth_3db", "note"}  # 规则路连续路（零扩键）的键集


def _tone(n, freq=0.1):
    return np.exp(1j * 2.0 * np.pi * freq * np.arange(n))


def _noise(n, amp=1e-3, seed=11):
    rng = np.random.default_rng(seed)
    return amp * (rng.standard_normal(n) + 1j * rng.standard_normal(n))


def _with_noise(iq, amp=1e-3, seed=3):
    iq = np.asarray(iq, dtype=np.complex128)
    return iq + _noise(iq.size, amp, seed)


def _framed(emission, lead=1024, trail=1024, seed=11):
    """发射段前后各垫 lead/trail 样本底噪 → (IQ, 发射段真值区间)。"""
    emission = np.asarray(emission, dtype=np.complex128)
    iq = np.concatenate(
        [_noise(lead, 1e-3, seed), emission + _noise(emission.size, 1e-3, seed + 1),
         _noise(trail, 1e-3, seed + 2)]
    )
    return iq, (lead, lead + emission.size)


def _bandlimited_noise(n, band=0.2, seed=7):
    """带限复高斯噪声（|f|<band，平均功率归一到 1——Rayleigh 起伏包络）。"""
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n) + 1j * rng.standard_normal(n)
    noise = np.fft.ifft(np.fft.fft(white) * (np.abs(np.fft.fftfreq(n)) < band))
    return noise / np.sqrt(float((np.abs(noise) ** 2).mean()))


def _pulse_train(pulse_width_s, repeat_hz, n=8192):
    emission, _meta = gen_pulse(pulse_width_s, repeat_hz, n, carrier_hz=0.1e6, fs=1e6)
    return emission


def _feats_of(iq, nfft=256):
    x = np.asarray(iq, dtype=np.complex128)
    return _signal_features(x, make_spectrogram(x, nfft=nfft)["spec"])


def _template_model(n_bins=33):
    """模板路模型（nfft=64 → 33 维）：七类平铺模板、tone 单峰（与 tests/predict_style 同型）。"""
    templates = {
        label: np.concatenate([np.full(n_bins, -90.0), [0.0, 0.0]])
        for label in ps.SEVEN_STYLE_LABELS
    }
    tone = np.concatenate([np.full(n_bins, -60.0), [0.0, 0.0]])
    tone[6] = 0.0
    templates["tone"] = tone
    return {"kind": "cnn_dummy", "labels": list(ps.SEVEN_STYLE_LABELS),
            "weights": {"class_mean_spectra": templates}}


def _three_states():
    """三态各一的合成 IQ（连续发射／前后带底噪的 tone 发射／周期 > 块长的低占空脉冲
    串）。状态按缺省 nfft=256 计——fallback_full 判据是最长开段 < 3×nfft，随窗长而变
    （见 test_fallback_full_depends_on_nfft）。"""
    return [
        (_with_noise(_tone(8192)), "contiguous", 0.0),
        (_framed(_tone(8192))[0], "gated", 0.8),
        (_framed(_pulse_train(100e-6, 1e3))[0], "fallback_full", 0.325),
    ]


# --- _extract_gate_segments：恰四键与三态判定 ---


def test_gate_segments_returns_exactly_four_keys_in_order():
    """返回恰四键（键序 state／segments／duty／reason）：掩码 [1,0,1,1,1]、动态范围 40 dB、
    nfft=64 → gated、段表 [(0,256),(512,1280)]、duty 0.8、reason 为非空判据短句。"""
    out = _extract_gate_segments(np.array([1, 0, 1, 1, 1], dtype=bool), 40.0, nfft=64)
    assert list(out) == ["state", "segments", "duty", "reason"]
    assert out["state"] == "gated"
    assert out["segments"] == [(0, 256), (512, 1280)]
    assert out["duty"] == pytest.approx(0.8)
    assert isinstance(out["reason"], str) and out["reason"]
    assert all(type(start) is int and type(end) is int for start, end in out["segments"])


def test_gate_segments_contiguous_when_mask_nearly_all_on():
    """contiguous 判据一：开块占比 ≥0.9（沿用 _GATED_CONTINUOUS_MIN）→ 整段即发射段，
    动态范围再大也不出段表；占比 0.889（差一块）则不触发。"""
    assert ps._GATED_CONTINUOUS_MIN == 0.9
    out = _extract_gate_segments([1] * 9 + [0], 60.0)
    assert out["state"] == "contiguous"
    assert out["segments"] == [(0, 10 * _B)]
    assert out["duty"] == pytest.approx(0.9)
    assert "开块占比 0.90" in out["reason"]
    below = _extract_gate_segments([1] * 8 + [0], 60.0)
    assert below["state"] == "gated"
    assert below["segments"] == [(0, 8 * _B)]


def test_gate_segments_contiguous_when_dynamic_range_below_six_db():
    """contiguous 判据二：动态范围 <6 dB（块功率无显著双峰）→ 整段即发射段；reason 写明
    读数（如"动态范围 3.1 dB 不足 6 dB"）。恰 6.0 dB 不触发。"""
    assert ps._GATE_CONTIGUOUS_RANGE_DB == 6.0
    out = _extract_gate_segments([1, 0, 1, 0], 3.1)
    assert out["state"] == "contiguous"
    assert out["segments"] == [(0, 4 * _B)]
    assert "动态范围 3.1 dB 不足 6 dB" in out["reason"]
    edge = _extract_gate_segments([1, 0, 1, 0], 6.0)
    assert edge["state"] == "fallback_full"  # 最长开段 256 < 3×nfft
    just_below = _extract_gate_segments([1, 0, 1, 0], 5.999)
    assert just_below["state"] == "contiguous"


def test_gate_segments_contiguous_takes_precedence_over_fallback():
    """判定次序：contiguous 先于 fallback_full——动态范围不足时即使最长开段不足 3×nfft
    也判 contiguous（整段即发射段，不算回退）。"""
    out = _extract_gate_segments([0, 0, 0, 0], 0.5)
    assert out["state"] == "contiguous"
    assert out["duty"] == 0.0


def test_gate_segments_fallback_full_when_longest_run_too_short():
    """fallback_full：最长开段（合并前，按样本计）不足 3×nfft → 退回整段谱；恰达 3×nfft
    即 gated；全关掩码（动态范围足够大）亦 fallback_full。"""
    out = _extract_gate_segments([1, 0, 1, 0, 1, 0], 40.0)
    assert out["state"] == "fallback_full"
    assert out["segments"] == [(0, 6 * _B)]
    assert out["duty"] == pytest.approx(0.5)
    assert "最长开段 256 样本不足 768 样本" in out["reason"]
    assert _extract_gate_segments([1, 1, 1, 0], 40.0)["state"] == "gated"
    assert _extract_gate_segments([1, 1, 1, 0], 40.0)["segments"] == [(0, 768)]
    off = _extract_gate_segments([0] * 6, 40.0)
    assert off["state"] == "fallback_full" and off["duty"] == 0.0
    assert "最长开段 0 样本" in off["reason"]
    # 窗长注入：nfft=64 → 3×nfft=192，单块开段（256）即达标
    assert _extract_gate_segments([1, 0, 1, 0, 1, 0], 40.0, nfft=64)["state"] == "gated"


def test_gate_segments_gated_merges_insufficient_tail():
    """gated 出段表前合并不足一块的尾巴（块级掩码上中间关段/开段恒为整数块长，短段只
    可能出现在末尾不足一块处）：
    (a) [1,1,0,1]＋真实样本数 868 → 尾开段 100 样本 <块长 → 并入关段（出表）→ [(0,512)]；
    (b) [1,0]＋真实样本数 300 → 尾关段 44 样本 <块长 → 并入最后开段 → [(0,300)]；
    (c) [1,1,1,0,1]＋1156（4×256+132）→ 中间关段 256 样本＝一个块长不填平，尾开段
        132 样本出表 → [(0,768)]；
    (d) [1,1,1,0,1,1]＋1412（5×256+132）→ 尾块与前一开块相连（开段 390 样本 ≥ 块长）
        → [(0,768),(1024,1412)]（不足一块的尾巴跟随相连的开块）。"""
    a = _extract_gate_segments([1, 1, 0, 1], 40.0, nfft=64, n_samples=868)
    assert a["state"] == "gated" and a["segments"] == [(0, 512)]
    b = _extract_gate_segments([1, 0], 40.0, nfft=64, n_samples=300)
    assert b["state"] == "gated" and b["segments"] == [(0, 300)]
    c = _extract_gate_segments([1, 1, 1, 0, 1], 40.0, n_samples=4 * _B + 132)
    assert c["state"] == "gated" and c["segments"] == [(0, 768)]
    d = _extract_gate_segments([1, 1, 1, 0, 1, 1], 40.0, n_samples=5 * _B + 132)
    assert d["state"] == "gated" and d["segments"] == [(0, 768), (1024, 1412)]


def test_gate_segments_merge_to_empty_degrades_to_fallback_full():
    """合并后无开段（仅 nfft 很小时可达：nfft=8、尾开段 88 样本 <块长）如实降
    fallback_full——不出现 gated 而段表为空。"""
    out = _extract_gate_segments([0, 0, 1], 40.0, nfft=8, n_samples=600)
    assert out["state"] == "fallback_full"
    assert out["segments"] == [(0, 600)]
    assert "无发射段" in out["reason"]


def test_gate_segments_tail_expanded_with_true_sample_count():
    """真实样本数缺省 → 末块按满块长展开；给了 n_samples → 末段 end 如实（不越界）。"""
    assert _extract_gate_segments([1, 1, 1, 1], 40.0)["segments"] == [(0, 1024)]
    real = _extract_gate_segments([1, 1, 1, 1], 40.0, n_samples=1000)
    assert real["segments"] == [(0, 1000)]
    assert real["duty"] == pytest.approx(1.0)  # duty 按块级计（与样本级可差一个块的尾巴）
    contig = _extract_gate_segments([1] * 9 + [0], 60.0, n_samples=2500)
    assert contig["segments"] == [(0, 2500)]


def test_gate_segments_duty_is_block_level_fraction():
    """duty＝开块数／块数（块级占比）。"""
    assert _extract_gate_segments([1, 0, 1, 1], 40.0, nfft=64)["duty"] == pytest.approx(0.75)
    assert _extract_gate_segments([1, 0, 0, 0, 0, 0, 0, 0], 40.0, nfft=32)["duty"] == pytest.approx(0.125)


def test_gate_segments_empty_mask_and_bad_inputs_raise():
    """空掩码 → ValueError；nfft／block_size 非正整数、n_samples 与块数不符、
    dynamic_range_db 非实数或为 NaN → ValueError（消息点名参数）。"""
    with pytest.raises(ValueError, match="mask 为空"):
        _extract_gate_segments(np.zeros(0, dtype=bool), 40.0)
    with pytest.raises(ValueError, match="nfft"):
        _extract_gate_segments([1, 0, 1], 40.0, nfft=0)
    with pytest.raises(ValueError, match="block_size"):
        _extract_gate_segments([1, 0, 1], 40.0, block_size=0)
    with pytest.raises(ValueError, match="n_samples"):
        _extract_gate_segments([1, 0], 40.0, n_samples=999)
    with pytest.raises(ValueError, match="n_samples"):
        _extract_gate_segments([1, 0], 40.0, n_samples=256)
    for bad in (float("nan"), "40", True, None):
        with pytest.raises(ValueError, match="dynamic_range_db"):
            _extract_gate_segments([1, 0, 1], bad)


def test_gate_segments_lenient_inputs_and_deterministic():
    """宽进形态（list／0-1 数组／多维摊平）同结果；纯函数——两次调用结果相等。"""
    ref = _extract_gate_segments([1, 0, 1, 0, 1, 1], 40.0, nfft=64)
    assert _extract_gate_segments(np.array([True, False, True, False, True, True]), 40.0, nfft=64) == ref
    assert _extract_gate_segments(np.array([[1, 0, 1], [0, 1, 1]]), 40.0, nfft=64) == ref
    assert _extract_gate_segments([1, 0, 1, 0, 1, 1], 40.0, nfft=64) == ref


# --- _signal_features：透出三键、gate 为块掩码展开 ---


def test_signal_features_exposes_gate_keys_and_block_expanded_mask():
    """透出三键（gate_state／gate_duty／gate_segments）由 _block_power_gate →
    _extract_gate_segments 算出，而 gate／duty_on 保持逐点包络口径（峰值 −20 dB）。
    对 Rayleigh 起伏的带限噪声发射段：逐点包络门会打碎（duty_on < gate_duty），
    块功率门三态稳健检出一整段（gate_state='gated'，gate_duty=0.8）。"""
    iq, truth = _framed(_bandlimited_noise(8192))
    feats = _feats_of(iq)
    assert set(feats) == {
        "centroid", "bandwidth_3db", "ripple20", "env_cv", "duty_on", "duty_off",
        "duty_gated", "gate_periodic", "gate", "sweep_range", "reversals", "spec_span",
        "pwr_sum", "gate_state", "gate_duty", "gate_segments",
    }
    gate_res = _block_power_gate(iq)
    assert feats["gate_state"] == "gated"
    assert feats["gate_duty"] == pytest.approx(gate_res["mask"].mean())
    assert feats["gate_duty"] == pytest.approx(0.8)
    assert feats["gate_segments"] == [(truth[0], truth[1])]
    # 逐点包络门与块功率门口径不同：Rayleigh 起伏下逐点占空低于块级开占比
    assert feats["duty_on"] < feats["gate_duty"]
    assert feats["gate"].shape == iq.shape and feats["gate"].dtype == np.bool_
    assert feats["duty_on"] == pytest.approx(feats["gate"].mean())


def test_signal_features_insufficient_tail_keeps_duties_within_one_block():
    """尾巴不足一块（发射一直持续到录音结束）：gate_segments 末段 end 如实＝样本数；
    gate_duty 为块级占比（33/41 块），duty_on 为逐点包络占比（与 gate.mean() 一致）。"""
    # 前导底噪 8 块（占 19.5%——底噪块不足 10% 时 10 分位会落到发射段上）
    iq = np.concatenate([_noise(_B * 8), _tone(8292) + _noise(8292, 1e-3, 5)])
    feats = _feats_of(iq)
    assert iq.size == 40 * _B + 100
    assert feats["gate"].size == iq.size
    assert feats["gate_duty"] == pytest.approx(33 / 41)
    assert feats["duty_on"] == pytest.approx(feats["gate"].mean())
    assert feats["gate_segments"] == [(2048, iq.size)]
    assert all(end <= iq.size for _start, end in feats["gate_segments"])


def test_signal_features_emission_over_ninety_percent_reads_contiguous():
    """发射块占比 >90%（底噪块不足 10%）的已知限界：10 分位落到发射段上 → 掩码全关、
    动态范围≈0 → contiguous（整段即发射段，gate_duty 读 0），而逐点包络 duty_on≈0.90
    保持不变。"""
    iq = np.concatenate([_noise(_B * 4), _tone(9316) + _noise(9316, 1e-3, 5)])  # 底噪 4/41 块
    feats = _feats_of(iq)
    assert feats["gate_state"] == "contiguous"
    assert feats["gate_duty"] == 0.0 and feats["gate_segments"] == [(0, iq.size)]
    assert feats["duty_on"] == pytest.approx(9316 / iq.size, abs=0.01)


def test_signal_features_isolated_insufficient_tail_emission_is_dropped():
    """孤立的不足一块发射尾巴（尾随底噪之后再来 100 样本发射）：块功率门掩码末块开，
    但 _extract_gate_segments 并入关段、不成段——段表只含主发射段，末段 end 不越界。"""
    iq = np.concatenate([_framed(_tone(8192))[0], _tone(100) + _noise(100, 1e-3, 5)])
    feats = _feats_of(iq)
    assert feats["gate"].size == iq.size == 41 * _B - 156
    assert bool(_block_power_gate(iq)["mask"][-1]) is True
    assert feats["gate_segments"] == [(1024, 9216)]


def test_signal_features_agrees_with_direct_gate_call():
    """同源：透出的三键与手工 _block_power_gate → _extract_gate_segments 逐值相同（三态
    各一；门限取同一组模块常量）。"""
    for iq, state, _duty in _three_states():
        feats = _feats_of(iq)
        gate_res = _block_power_gate(
            iq, block_size=_B, open_db=bpg.GATE_OPEN_DB, close_db=bpg.GATE_CLOSE_DB,
            floor_quantile=bpg.GATE_FLOOR_QUANTILE,
        )
        info = _extract_gate_segments(
            gate_res["mask"], gate_res["dynamic_range_db"], nfft=256, block_size=_B,
            n_samples=iq.size,
        )
        assert feats["gate_state"] == state == info["state"], state
        assert feats["gate_duty"] == info["duty"]
        assert feats["gate_segments"] == info["segments"]


def test_signal_features_thresholds_reach_the_gate_through_module_constants(monkeypatch):
    """门限可注入到 _signal_features 路径：运行时改 _block_power_gate 模块常量即改变
    透出的门控三态结果（门控与门限只实现一处——训练侧同经此路）；而逐点包络 duty_on
    不受块功率门门限影响。发射＝底噪+10 dB：缺省门限（开 +4）→ gated（0.7）；
    注入开 +12 dB → fallback_full（0.0）。"""
    seq = np.array([-60.0] * 6 + [-50.0] * 14)
    iq = np.repeat(np.sqrt(10.0 ** (seq / 10.0)), _B).astype(np.complex128)
    default = _feats_of(iq)
    assert (default["gate_state"], default["gate_duty"]) == ("gated", pytest.approx(0.7))
    monkeypatch.setattr(bpg, "GATE_OPEN_DB", 12.0)
    injected = _feats_of(iq)
    assert injected["gate_state"] == "fallback_full"
    assert injected["gate_duty"] == 0.0
    assert injected["gate_segments"] == [(0, iq.size)]
    assert injected["duty_on"] == pytest.approx(default["duty_on"])


def test_signal_features_zero_floor_recording_is_gated_by_min_minus_30_db():
    """零功率块新口径：发射段前后为严格零的合成录音（零功率块 8/24=33.3%）按
    finite.min()−30 dB 计入分位 → 底噪 -30 dB、动态范围 30 dB → 三态 gated、
    gate_duty=16/24、段表精确切出中间发射段 [(4*_B, 20*_B)]。"""
    iq = np.concatenate([np.zeros(4 * _B), _tone(16 * _B), np.zeros(4 * _B)])
    feats = _feats_of(iq)
    assert feats["gate_state"] == "gated"
    assert feats["gate_duty"] == pytest.approx(16 / 24)
    assert feats["gate_segments"] == [(4 * _B, 20 * _B)]
    assert feats["duty_on"] == pytest.approx(16 / 24)


def test_signal_features_rejects_empty_iq():
    """空 IQ 经 _block_power_gate 拒为 ValueError（本层对空输入不承诺——主链由
    short_iq 先拒）。"""
    spec = np.zeros((129, 1), dtype=np.float64)
    with pytest.raises(ValueError):
        _signal_features(np.zeros(0, dtype=np.complex128), spec)


# --- _predict_one／predict_style：结果行两键与三条路径 ---


@pytest.mark.parametrize(
    "make, state, duty",
    [
        (lambda: _with_noise(_tone(8192)), "contiguous", 0.0),  # 连续发射合成 IQ
        (lambda: _framed(_tone(8192))[0], "gated", 0.8),  # 发射占 32/40 块
        (lambda: _framed(_pulse_train(100e-6, 1e3))[0], "fallback_full", 0.325),
    ],
    ids=["contiguous", "gated", "fallback_full"],
)
def test_result_row_has_gate_and_gate_duty(make, state, duty):
    """成功行恒有 'gate'（三态之一）与 'gate_duty'（float，0–1）两键；三态各一例（缺省
    nfft=256 的规则路与模板路）。"""
    for model in (_BARE, _template_model(_TEMPLATE_NBINS_256)):
        row = predict_style(make(), model=model, nfft=256)
        assert row["status"] == "ok" and row["recognized"] is True
        assert row["gate"] == state
        assert type(row["gate"]) is str
        assert row["gate_duty"] == pytest.approx(duty)
        assert type(row["gate_duty"]) is float
        assert 0.0 <= row["gate_duty"] <= 1.0


def test_fallback_full_row_is_emitted_and_flagged_on_both_paths():
    """fallback_full 不得静默：规则路与模板路都照常出结果行、gate 如实写 fallback_full；
    规则路扩门控三键（无段可谱分析 on_segments==0），模板路 scope 不切换、不扩三键。"""
    iq = _framed(_pulse_train(100e-6, 1e3))[0]
    rule = predict_style(iq, model=_BARE)
    assert rule["status"] == "ok" and rule["gate"] == "fallback_full"
    assert rule["label"] == "pulse"  # 全段规则一：块级开占比 0.325 落脉冲窗+周期峰
    assert rule["features"]["gated"] is True
    assert rule["features"]["on_segments"] == 0
    template = predict_style(iq, model=_template_model(_TEMPLATE_NBINS_256))
    assert template["status"] == "ok" and template["recognized"] is True
    assert template["gate"] == "fallback_full"
    assert template["features"]["template_path"] is True
    assert "gated" not in template["features"]
    # 判据随窗长：nfft=64 时 3×nfft=192，脉冲开段（1–2 块＝256–512 样本）已达标 →
    # 同一录音判 gated（规则路与模板路同口径）。
    small = predict_style(iq, model=_BARE, nfft=64)
    assert small["gate"] == "gated" and small["gate_duty"] == pytest.approx(0.325)
    assert small["features"]["on_segments"] > 0


def test_fallback_full_depends_on_nfft():
    """fallback_full 判据＝最长开段不足 3×nfft（样本）——随窗长而变：同一块级掩码在
    nfft=256 下 fallback_full、nfft=128 下 gated。块级掩码的开段 ≥ 一个块长（256），
    故 nfft ≤ 85（3×nfft ≤ 255）时只要有开块即 gated。"""
    mask = [1, 0, 0, 1, 1, 0, 0, 1, 0]  # 最长开段 2 块＝512 样本
    assert _extract_gate_segments(mask, 40.0, nfft=256)["state"] == "fallback_full"
    assert _extract_gate_segments(mask, 40.0, nfft=128)["state"] == "gated"
    assert _extract_gate_segments([1, 0, 0, 0], 40.0, nfft=85)["state"] == "gated"
    assert _extract_gate_segments([1, 0, 0, 0], 40.0, nfft=86)["state"] == "fallback_full"


def test_gated_row_switches_scope_on_both_paths():
    """gated：规则路与模板路都取开段拼接谱为 scope、扩门控三键（on_ratio＝样本级开占比、
    on_segments＝段长 ≥nfft 的段数）；行级 gate_duty 为块级占比。"""
    idx = np.arange(4 * 185 * _B)
    on_mask = (idx % (185 * _B)) < 65 * _B  # 块对齐阶梯：65 块开、120 块关
    iq = _with_noise(_tone(idx.size) * on_mask, seed=3)
    feats = _feats_of(iq)
    assert feats["gate_state"] == "gated" and len(feats["gate_segments"]) == 4
    rule = predict_style(iq, model=_BARE)
    assert rule["gate"] == "gated" and rule["label"] == "tone"
    assert rule["features"]["gated"] is True
    assert rule["features"]["on_segments"] == 4
    assert rule["features"]["on_ratio"] == pytest.approx(260 / 740)
    assert rule["gate_duty"] == pytest.approx(260 / 740)
    template = predict_style(iq, model=_template_model(), nfft=64)
    assert template["gate"] == "gated" and template["label"] == "tone"
    assert template["features"]["gated"] is True
    assert template["features"]["on_segments"] == 4


def test_contiguous_row_takes_full_segment_without_gate_keys():
    """contiguous：整段即发射段——规则路不扩门控三键（键集＝两基础键＋裸模型 note）、
    模板路 scope＝全段（不扩三键）。连续发射合成 IQ 的标签与改前同（tone）。"""
    for model, nfft in ((_BARE, 256), (_template_model(), 64)):
        row = predict_style(_with_noise(_tone(8192)), model=model, nfft=nfft)
        assert row["gate"] == "contiguous" and row["gate_duty"] == 0.0
        assert row["label"] == "tone"
        assert "gated" not in row["features"]
    rule = predict_style(_with_noise(_tone(8192)), model=_BARE)
    assert set(rule["features"]) == _RULE_KEYS


def test_no_signal_path_unchanged():
    """no_signal 路径不变：纯底噪（R184 验收①）与全零 IQ → status no_signal、
    recognized False、行不扩 gate 两键（失败行结构同改前）。"""
    for iq in (_noise(8192, amp=1e-4), np.zeros(8192, dtype=np.complex64)):
        row = predict_style(iq, model=_BARE)
        assert row["status"] == "no_signal"
        assert row["recognized"] is False
        assert set(row) == {"status", "recognized", "note", "iq_source"}


def test_failure_rows_do_not_carry_gate_keys():
    """模型缺失／无输入／段长不足等失败行同样不扩 gate 两键（R184 只给成功行增键）。"""
    assert "gate" not in predict_style(_tone(4096), model=None)
    assert "gate" not in predict_style(None, model=_BARE)
    assert "gate" not in predict_style(_tone(100), model=_BARE)


def test_same_iq_same_model_gives_identical_rows():
    """确定性：同 IQ 加同模型两次结果行深相等（三态各一 × 规则路／模板路）。"""
    for iq, _state, _duty in _three_states():
        for model, nfft in ((_BARE, 256), (_template_model(), 64)):
            first = predict_style(iq, model=model, nfft=nfft)
            assert first == predict_style(iq, model=model, nfft=nfft)


def test_batch_rows_carry_gate_keys_per_source():
    """批量：逐源结果各自带 gate 两键（三态混批）。"""
    rows = predict_style([iq for iq, _s, _d in _three_states()], model=_BARE)
    assert [row["gate"] for row in rows] == ["contiguous", "gated", "fallback_full"]


# --- 训练＝识别同源 ---


def test_scoped_profile_equals_inference_side_profile(monkeypatch):
    """同源断言：训练侧 _scoped_profile 对同一录音取到的联合特征与识别侧模板路送进
    build_joint_feature 的 scope 在 v1（旧模型 35 维）与 v2（新模型 38 维）下均逐值相同
    （三态各一——contiguous／gated／fallback_full 各走各的 scope）。"""
    captured = []
    real = ps.build_joint_feature

    def spy(mean_spec, spec_matrix, **kwargs):
        captured.append((np.array(mean_spec), np.array(spec_matrix), dict(kwargs)))
        return real(mean_spec, spec_matrix, **kwargs)

    monkeypatch.setattr(ps, "build_joint_feature", spy)
    v2_templates = {
        label: np.concatenate([vec, [0.0, 0.0, 0.0]])
        for label, vec in _template_model()["weights"]["class_mean_spectra"].items()
    }
    v2_model = {
        "kind": "cnn_dummy",
        "labels": list(ps.SEVEN_STYLE_LABELS),
        "weights": {"class_mean_spectra": v2_templates},
        "train_meta": {"feature_version": "v2"},
    }
    for iq, state, _duty in _three_states():
        spec = np.asarray(make_spectrogram(iq, nfft=64)["spec"], dtype=np.float64)

        # 旧模型（v1 缺省）：35 维同源
        captured.clear()
        row_v1 = predict_style(iq, model=_template_model(), nfft=64)
        assert row_v1["status"] == "ok" and len(captured) == 1
        trained_v1 = _scoped_profile(iq, spec, 64, feature_version="v1")
        assert trained_v1.shape == (33 + 2,)
        assert np.array_equal(
            real(captured[0][0], captured[0][1], **captured[0][2]), trained_v1
        ), state

        # 新模型（v2 缺省）：38 维同源
        captured.clear()
        row_v2 = predict_style(iq, model=v2_model, nfft=64)
        assert row_v2["status"] == "ok" and len(captured) == 1
        trained_v2 = _scoped_profile(iq, spec, 64)
        assert trained_v2.shape == (33 + 5,)
        assert np.array_equal(
            real(captured[0][0], captured[0][1], **captured[0][2]), trained_v2
        ), state
        assert np.array_equal(captured[0][0], _hand_scope_spec(iq, spec, 64).mean(axis=1)), state
        assert row_v2["gate"] == _signal_features(iq, spec)["gate_state"]


def _hand_scope_spec(iq, spec, nfft):
    """训练侧 scope 的手算复刻：读 _signal_features 透出的三键定 scope，返回 scope 谱。"""
    feats = _signal_features(iq, spec)
    if feats["gate_state"] != "gated":
        return spec
    segments = [(s, e) for s, e in feats["gate_segments"] if e - s >= nfft]
    return np.asarray(make_spectrogram(iq[np.r_[tuple(slice(s, e) for s, e in segments)]], nfft=nfft)["spec"], dtype=np.float64)


def test_training_and_inference_call_the_same_gate_function(monkeypatch):
    """训练与识别调用同一门控函数（R184 验收①）：_scoped_profile 与 predict_style 路径上
    被调用的都是 predict_style._signal_features 透出的同一份 _block_power_gate 结果——
    以调用计数证明两侧各经 _signal_features（不另算门控）。"""
    calls = []
    real = ps._signal_features

    def counting(iq, spec):
        calls.append(np.asarray(iq).size)
        return real(iq, spec)

    monkeypatch.setattr(ps, "_signal_features", counting)
    monkeypatch.setattr(tc, "_signal_features", counting)  # 训练侧 import 到自己模块的同名叶
    iq = _framed(_tone(8192))[0]
    spec = np.asarray(make_spectrogram(iq, nfft=64)["spec"], dtype=np.float64)
    train_side = np.array(_scoped_profile(iq, spec, 64))
    n_train = len(calls)
    assert n_train == 1
    predict_style(iq, model=_template_model(), nfft=64)
    assert len(calls) == n_train + 2  # 全段一次＋gated 的 on 段 scope 一次
    monkeypatch.setattr(ps, "_signal_features", real)
    assert np.array_equal(train_side, _scoped_profile(iq, spec, 64))




# --- R184 验收① ---


@pytest.mark.parametrize("name", ["tone", "bandlimited_noise", "pulse"])
def test_r184_acceptance_gated_with_edges_within_two_blocks(name):
    """R184 验收①：恒包络（tone）与起伏包络（bandlimited_noise、pulse 合成 IQ——周期 ≤
    块长）前后带底噪 → gate=gated 且发射段边界误差 ≤2 块。"""
    emissions = {
        "tone": _tone(8192),
        "bandlimited_noise": _bandlimited_noise(8192),
        "pulse": _pulse_train(20e-6, 5e3),  # 周期 200 样本 ≤ 块长
    }
    iq, truth = _framed(emissions[name])
    row = predict_style(iq, model=_BARE)
    assert row["status"] == "ok" and row["gate"] == "gated"
    segs = _feats_of(iq)["gate_segments"]
    assert len(segs) == 1
    assert abs(segs[0][0] - truth[0]) <= 2 * _B
    assert abs(segs[0][1] - truth[1]) <= 2 * _B


def test_r184_acceptance_continuous_emission_is_contiguous():
    """R184 验收①：连续发射合成 IQ → contiguous（整段即发射段）。"""
    iq = _with_noise(_tone(8192))
    feats = _feats_of(iq)
    assert feats["gate_state"] == "contiguous"
    assert feats["gate_segments"] == [(0, iq.size)]


# --- 新门口径下的如实读数锚（已知限界——改门控口径或零功率块处理时这些锚会红，属预期） ---


def test_r184_short_period_pulse_is_contiguous_but_still_classified_as_pulse():
    """短周期脉冲（周期 ≤ 块长 256）在块平均下不呈现通断 → 块功率门三态如实判
    contiguous（gate_duty=0.0、不扩门控三键），但规则路脉冲判据四键保持逐点包络
    算法（B14 中#3），三形态仍全判 pulse。"""
    gated_tone = _tone(8192) * ((np.arange(8192) % 200) < 50)
    for iq in (
        gated_tone.astype(np.complex64),  # 周期 200、占空 0.25、零底噪
        _pulse_train(0.3 / 5e3, 5e3),  # 5kHz、占空 0.3
        _pulse_train(0.1 / 20e3, 20e3),  # 20kHz、占空 0.1
    ):
        row = predict_style(iq, model=_BARE)
        assert row["status"] == "ok"
        assert row["gate"] == "contiguous" and row["gate_duty"] == 0.0
        assert "gated" not in row["features"]
        assert row["label"] == "pulse"


def test_r184_short_segment_ladder_tone_is_gated_but_not_tone():
    """短段阶梯（770/1390——段长≈3 块、零底噪；R91 的合成最小复刻）如实读数锚：
    零功率块按 min−30 dB 计入分位后三态 gated（16/34 块开）、4 段、规则路判
    partial_band（边界块混入零样本使段内拼接后 env_cv≥0.15）。块对齐的阶梯才
    恢复判 tone（见 test_predict_style.py::test_classify_dummy_ladder_tone_recognized_as_tone）。"""
    idx = np.arange(4 * 2160)
    iq = (_tone(idx.size) * ((idx % 2160) < 770)).astype(np.complex64)
    row = predict_style(iq, model=_BARE)
    assert row["status"] == "ok"
    assert row["gate"] == "gated"
    assert row["gate_duty"] == pytest.approx(16 / 34)
    assert row["features"]["on_segments"] == 4
    assert row["label"] == "partial_band"


def test_r184_long_period_low_duty_pulse_train_is_fallback_full():
    """周期 > 块长的低占空脉冲串（100µs/1kHz、占空 0.1）如实读数锚：脉冲间隙整块为底噪
    被判关 → 掩码斑驳、最长开段 2 块（512 样本）< 3×nfft → fallback_full（合并小于一个
    块长的间隙够不着：间隙约 750–900 样本）。这是 R184 验收②"pulse 回退计数归零"的
    关键读数——存量真机 pulse 录音的周期若大于块长，仍会如实记 fallback_full。"""
    iq, truth = _framed(_pulse_train(100e-6, 1e3))
    gate_res = _block_power_gate(iq)
    assert gate_res["mask"][truth[0] // _B: truth[1] // _B].any()
    assert gate_res["mask"][truth[0] // _B: truth[1] // _B].sum() < 16  # 32 块里不到半数开
    row = predict_style(iq, model=_BARE)
    assert row["gate"] == "fallback_full"
    assert row["gate_duty"] == pytest.approx(0.325)
    assert row["label"] == "pulse"


def test_r184_short_period_pulse_train_is_one_gated_emission():
    """对照：周期 ≤ 块长的脉冲串块平均功率恒定 → 整个发射段是一段 gated（边界 0 块误差）。"""
    iq, truth = _framed(_pulse_train(20e-6, 5e3))
    feats = _feats_of(iq)
    assert feats["gate_state"] == "gated"
    assert feats["gate_segments"] == [(truth[0], truth[1])]

