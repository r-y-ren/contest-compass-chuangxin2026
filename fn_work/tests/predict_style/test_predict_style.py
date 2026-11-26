"""predict_style 对抗测试（slug=infer_service）：识别推理入口——模型缺失不阻塞、
SigMF/直给/批量 IQ 取数、dummy 规则分类、结果行契约（B14 顶层/R32）。"""
from __future__ import annotations

import json
import re

import numpy as np
import pytest

from src.index_dataset.index_dataset import index_dataset
from src.predict_style.predict_style import predict_style
from src.synthesize_style.gen_pulse import gen_pulse

#: 七类样式标签域（六生成样式 + composite）——dummy 分类器的匹配名集
_LABELS = [
    "tone",
    "sweep",
    "chirp",
    "bandlimited_noise",
    "partial_band",
    "pulse",
    "composite",
]


def _dummy_model(weights=None):
    """本批实现的规则分类器模型（可携带 weights 参与 model_version 摘要）。"""
    model = {"kind": "cnn_dummy", "labels": list(_LABELS)}
    if weights is not None:
        model["weights"] = weights
    return model


def _tone_iq():
    """0.1fs 单音（质心特征主导：正频率轴折合位置 0.2）。"""
    return np.exp(1j * 2.0 * np.pi * 0.1 * np.arange(4096)).astype(np.complex64)


def _wide_noise_iq():
    """宽带噪声（带宽特征主导：占 Nyquist 200k/500k=0.4）。"""
    rng = np.random.default_rng(7)
    n = 8192
    white = rng.standard_normal(n) + 1j * rng.standard_normal(n)
    spec = np.fft.fft(white)
    freqs = np.fft.fftfreq(n, d=1.0 / 1e6)
    return np.fft.ifft(spec * (np.abs(freqs) < 100e3)).astype(np.complex64)


def _pulse_iq(duty, repeat_hz=5e3, carrier_hz=0.1e6, n=8192, fs=1e6):
    """周期脉冲串 IQ：给定占空比/重复率（载波 0.1fs），gen_pulse 物理口径合成。"""
    iq, _meta = gen_pulse(
        duty / repeat_hz, repeat_hz, n, carrier_hz=carrier_hz, fs=fs
    )
    return iq


def _write_sigmf_pair(directory, iq, fs=1e6):
    """tmp 下写 cf32 单音 SigMF 对（meta+data），返回 meta 路径。"""
    stem = directory / "rec"
    np.asarray(iq, dtype=np.complex64).tofile(str(stem) + ".sigmf-data")
    meta = {
        "global": {
            "core:sample_rate": fs,
            "core:datatype": "cf32_le",
            "core:num_samples": int(np.asarray(iq).size),
        },
        "captures": [{"core:sample_start": 0}],
        "annotations": [],
    }
    (directory / "rec.sigmf-meta").write_text(
        json.dumps(meta), encoding="utf-8"
    )
    return str(directory / "rec.sigmf-meta")


def test_infer_service_no_model_unrecognized_not_blocking():
    """① 无模型 → no_model 结果行（R32 规约原文 note），不抛异常。"""
    result = predict_style(_tone_iq(), model=None)
    assert result["status"] == "no_model"
    assert result["recognized"] is False
    assert "不阻塞" in result["note"]


def test_infer_service_unreadable_model_path_no_model(tmp_path):
    """② 模型路径坏（文件缺失 / 根非 JSON 对象）→ no_model 语义 + note 含'模型文件不可读'。"""
    missing = predict_style(_tone_iq(), model="/nonexistent/model.json")
    assert missing["status"] == "no_model"
    assert missing["recognized"] is False
    assert "模型文件不可读" in missing["note"]

    not_object = tmp_path / "list_model.json"
    not_object.write_text("[1, 2, 3]", encoding="utf-8")
    listed = predict_style(_tone_iq(), model=str(not_object))
    assert listed["status"] == "no_model"
    assert "模型文件不可读" in listed["note"]


def test_infer_service_corrupt_model_file_no_model(tmp_path):
    """②b 模型文件存在但损坏（非法 JSON）→ no_model + note。"""
    bad = tmp_path / "bad_model.json"
    bad.write_text("{not json", encoding="utf-8")
    result = predict_style(_tone_iq(), model=str(bad))
    assert result["status"] == "no_model"
    assert result["recognized"] is False
    assert "模型文件不可读" in result["note"]


def test_infer_service_single_tone_label_tone():
    """③ 0.1fs 单音 IQ → label='tone'（质心特征主导，折合位置≈0.2）。"""
    result = predict_style(_tone_iq(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["recognized"] is True
    assert result["label"] == "tone"
    assert abs(result["features"]["centroid_hz"] - 0.2) < 0.05


def test_infer_service_wideband_noise_label_bandlimited_noise():
    """④ 宽带噪声 IQ → label='bandlimited_noise'（带宽特征宽，>0.1 正频率轴）。"""
    result = predict_style(_wide_noise_iq(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "bandlimited_noise"
    assert result["features"]["bandwidth_3db"] > 0.1


def test_infer_service_none_iq_status_no_iq():
    """⑤ iq_source=None（模型有效）→ no_iq，不抛。"""
    result = predict_style(None, model=_dummy_model())
    assert result["status"] == "no_iq"
    assert result["recognized"] is False


def test_infer_service_sigmf_path_recognizes_tone(tmp_path):
    """⑥ SigMF meta 路径（tmp cf32 单音对）→ ok+tone，iq_source 摘要带 sigmf 前缀。"""
    meta_path = _write_sigmf_pair(tmp_path, _tone_iq())
    result = predict_style(meta_path, model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert result["iq_source"].startswith("sigmf:")


def test_infer_service_multiblock_sigmf_emission_in_second_block(tmp_path):
    """R140（域三十三）：多块 SigMF（块 0 底噪+块 1 音调，read_sigmf_timeline 缺省
    block_size=65536 恰切两块）→ 识别吃**全块**——修复前 blk0 只读首块底噪、发射
    段永远进不了特征。断言两面：①两块拼接后音调段被门控切出 → tone+摘要
    #blocks[2/；②同底噪单块对照（=修复前 blk0 实际吃到的内容）→ 非 tone
    （发射段缺失时不得命中该类）。"""
    block = 65536
    rng = np.random.default_rng(11)
    noise = 1e-4 * (
        rng.standard_normal(block) + 1j * rng.standard_normal(block)
    ).astype(np.complex64)
    tone = np.exp(
        1j * 2.0 * np.pi * 0.1 * np.arange(block), dtype=np.complex64
    )
    # ① 发射段在非首块：blk0=底噪、blk1=音调
    (tmp_path / "two").mkdir()
    meta_two = _write_sigmf_pair(tmp_path / "two", np.concatenate([noise, tone]))
    result_two = predict_style(meta_two, model=_dummy_model())
    assert result_two["status"] == "ok"
    assert result_two["label"] == "tone"
    assert "#blocks[2/" in result_two["iq_source"]
    # ② 纯底噪单块对照（修复前部署实际消费的等价内容）→ R141 拒识不冒充
    (tmp_path / "noise_only").mkdir()
    meta_noise = _write_sigmf_pair(tmp_path / "noise_only", noise)
    result_noise = predict_style(meta_noise, model=_dummy_model())
    assert result_noise["status"] == "no_signal"
    assert result_noise["recognized"] is False


def test_infer_service_cnn_kind_unsupported():
    """⑦ kind='cnn'（真网络归远期）→ unsupported_model，recognized=False，不抛。"""
    inline = predict_style(_tone_iq(), model={"kind": "cnn", "labels": list(_LABELS)})
    assert inline["status"] == "unsupported_model"
    assert inline["recognized"] is False
    assert "not_implemented_yet" in inline["note"]

    unknown = predict_style(_tone_iq(), model={"kind": "svm"})
    assert unknown["status"] == "unsupported_model"


def test_infer_service_batch_list_per_item_results():
    """⑧ 批量 list[单源] → 结果 list 且逐源独立（ok/no_iq/ok）。"""
    results = predict_style(
        [_tone_iq(), None, _wide_noise_iq()], model=_dummy_model()
    )
    assert isinstance(results, list)
    assert len(results) == 3
    assert results[0]["status"] == "ok" and results[0]["label"] == "tone"
    assert results[1]["status"] == "no_iq"
    assert results[2]["status"] == "ok" and results[2]["label"] == "bandlimited_noise"


def test_infer_service_confidence_within_unit_range():
    """⑨ confidence ∈ [0,1]（tone 与宽带噪声两路）。"""
    for iq in (_tone_iq(), _wide_noise_iq()):
        result = predict_style(iq, model=_dummy_model())
        assert 0.0 <= result["confidence"] <= 1.0


def test_infer_service_features_key_set_and_range():
    """⑩ features 键集={centroid_hz, bandwidth_3db}+裸模型 note（R113），
    两个相对量纲值均在 [0,1]。"""
    result = predict_style(_tone_iq(), model=_dummy_model())
    assert set(result["features"]) == {"centroid_hz", "bandwidth_3db", "note"}
    assert "无模板数据" in result["features"]["note"]
    for key in ("centroid_hz", "bandwidth_3db"):
        value = result["features"][key]
        assert isinstance(value, float)
        assert 0.0 <= value <= 1.0


def test_infer_service_model_version_format():
    """⑪ model_version：有 weights → kind-8 位十六进制摘要且同 weights 稳定；
    无 weights → 'cnn_dummy-dummy'。"""
    with_weights = predict_style(_tone_iq(), model=_dummy_model({"rule": "v1"}))
    assert re.fullmatch(r"cnn_dummy-[0-9a-f]{8}", with_weights["model_version"])
    again = predict_style(_tone_iq(), model=_dummy_model({"rule": "v1"}))
    assert again["model_version"] == with_weights["model_version"]
    changed = predict_style(_tone_iq(), model=_dummy_model({"rule": "v2"}))
    assert changed["model_version"] != with_weights["model_version"]

    bare = predict_style(_tone_iq(), model=_dummy_model())
    assert bare["model_version"] == "cnn_dummy-dummy"


def test_infer_service_invalid_nfft_value_error():
    """⑫ nfft 非法（0 / <8）→ ValueError 透传（make_spectrogram 域校验）。"""
    with pytest.raises(ValueError):
        predict_style(_tone_iq(), model=_dummy_model(), nfft=0)
    with pytest.raises(ValueError):
        predict_style(_tone_iq(), model=_dummy_model(), nfft=4)


def test_infer_service_broken_sigmf_bad_iq(tmp_path):
    """⑬ 坏 SigMF（meta 在 data 缺 / 路径不存在）→ bad_iq，recognized=False，不抛。"""
    meta_only = tmp_path / "half.sigmf-meta"
    meta_only.write_text(
        json.dumps(
            {
                "global": {
                    "core:sample_rate": 1e6,
                    "core:datatype": "cf32_le",
                    "core:num_samples": 16,
                },
                "captures": [{"core:sample_start": 0}],
                "annotations": [],
            }
        ),
        encoding="utf-8",
    )
    truncated = predict_style(str(meta_only), model=_dummy_model())
    assert truncated["status"] == "bad_iq"
    assert truncated["recognized"] is False

    missing = predict_style(str(tmp_path / "nope.sigmf-meta"), model=_dummy_model())
    assert missing["status"] == "bad_iq"
    assert missing["recognized"] is False


def test_infer_service_short_iq_status():
    """⑭ 段长不足一个窗长（16 < nfft=256）→ short_iq，不参与分类。"""
    result = predict_style(np.zeros(16, dtype=np.complex64), model=_dummy_model())
    assert result["status"] == "short_iq"
    assert result["recognized"] is False


def test_infer_service_list_iq_direct():
    """⑮ list 形态 IQ（complex 样本 list）直用 → 单段 ok（非批量路径）。"""
    result = predict_style(_tone_iq().tolist(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert result["iq_source"].startswith("list[")


def test_infer_service_dataset_query_optional_path(tmp_path, monkeypatch):
    """⑯ 可选数据集取数路径：dict 检索条件 → 索引命中 recordings 内 SigMF → tone。

    chdir 到 tmp 使 index_dataset 缺省相对索引落点（fn_work/dataset/index.json）
    解析在 tmp 下，不触碰真实目录（与 index_dataset 测试同口径）。
    """
    runs_root = tmp_path / "fn_work" / "dataset" / "runs"
    rec_dir = runs_root / "20260101-000000" / "recordings"
    rec_dir.mkdir(parents=True)
    _write_sigmf_pair(rec_dir, _tone_iq())
    (runs_root / "20260101-000000" / "result.json").write_text(
        json.dumps(
            {
                "status": "done",
                "style": "tone",
                "freq_mhz": 100.0,
                "backend": "sim",
                "date": "20260101",
            }
        ),
        encoding="utf-8",
    )
    index_dataset(
        "rebuild",
        index_path=str(tmp_path / "fn_work" / "dataset" / "index.json"),
        runs_root=str(runs_root),
    )
    monkeypatch.chdir(tmp_path)

    result = predict_style({"style": "tone"}, model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert result["iq_source"].startswith("sigmf:")


# --- B14 中#3 脉冲盲区：门控判据全段口径重标定（短周期/中占空比不再漏检） ---


@pytest.mark.parametrize("duty", [0.05, 0.3, 0.5])
def test_infer_service_pulse_duty_band_three_points(duty):
    """5kHz 重复率下 duty 0.05/0.3/0.5 三点全命中 pulse——旧 128 块量化口径在
    周期 200 样本时块均值永不下探 20dB 阈值（duty 0.5 关断段 100<128 必漏检）；
    R184 修订保留规则路脉冲判据四键的逐点包络算法，三点保持判 pulse。"""
    result = predict_style(_pulse_iq(duty), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["recognized"] is True
    assert result["label"] == "pulse"
    assert result["confidence"] > 0.5


def test_infer_service_pulse_short_period_20khz():
    """短周期 20kHz（50 样本/周期，远小于旧 128 块粒度）→ 仍判 pulse。"""
    result = predict_style(_pulse_iq(0.1, repeat_hz=20e3), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "pulse"


def test_infer_service_pulse_recap_sweep_params_20us_5khz_carrier():
    """重标定验收例（审查 sweep 口径）：20µs 脉宽/5kHz 重复/0.1MHz 载波（duty=0.1）→
    pulse；且配方注册表 pulse 默认参数（100µs/1kHz/无载波）不回归。"""
    iq, _meta = gen_pulse(20e-6, 5e3, 8192, carrier_hz=0.1e6, fs=1e6)
    result = predict_style(iq, model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "pulse"


def test_infer_service_pulse_default_recipe_params_not_regressed():
    """六类默认参数 sweep 中 pulse 行：RECIPES['pulse'] 默认（100µs/1kHz/fs=1e6）→ pulse。"""
    from src.switch_style.lookup_style_recipe import RECIPES

    iq, _meta = RECIPES["pulse"]["generator"](
        **dict(RECIPES["pulse"]["defaults"])
    )
    result = predict_style(iq, model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "pulse"


def test_infer_service_constant_envelope_tone_not_stolen_by_pulse_gate():
    """反例护栏：恒包络 tone 占空比≈1.0 落在脉冲窗外 → 仍判 tone（重标定不抢道）。"""
    result = predict_style(_tone_iq(), model=_dummy_model())
    assert result["label"] == "tone"


# --- B14 低#4 零能量退化：全零 IQ 不冒充高置信分类 ---


def test_infer_service_zero_energy_iq_degenerate_annotation():
    """全零 IQ（谱全平坦且总能量<1e-12）→ **no_signal 拒识**（R141·域三十三
    2026-11-06 语义升级：全零=无发射段极端形态，此前 ok+conf 钳 0.1+兜底
    composite 冒充类标签；拒识不冒充——recognized=False 既有透传）。"""
    result = predict_style(np.zeros(4096, dtype=np.complex64), model=_dummy_model())
    assert result["status"] == "no_signal"
    assert result["recognized"] is False


def test_infer_service_tiny_but_nonzero_signal_not_flagged_degenerate():
    """微幅 tone（幅度 1e-8、平均功率 ~1e-16——比真机底噪级 4.32e-08 低 8 个
    量级）→ **no_signal 拒识**（R141·域三十三：恒包络平稳+能量低于副闸 1e-6=
    连续平稳弱信号与底噪物理不可分，如实拒识——判据已知限界在
    _emission_absent.py docstring 在册；此前 ok+tone，谱形判据标定推翻）。"""
    result = predict_style(
        1e-8 * _tone_iq(), model=_dummy_model()
    )
    assert result["status"] == "no_signal"
    assert result["recognized"] is False


# --- B47 _signal_features 特征纯函数（R91）：合成 IQ 直测特征值 + 等价性锚 ---

from src.make_spectrogram.make_spectrogram import make_spectrogram  # noqa: E402
from src.predict_style.predict_style import _signal_features  # noqa: E402

#: 13 键特征契约（与后续 _rule_decision 共用——键名定死，不得增删改）。
#: R184 门控三键（_signal_features 在 13 键之外透出；_rule_decision 不读）。
_R184_GATE_KEYS = {"gate_state", "gate_duty", "gate_segments"}

_FEATURE_KEYS = {
    "centroid",
    "bandwidth_3db",
    "ripple20",
    "env_cv",
    "duty_on",
    "duty_off",
    "duty_gated",
    "gate_periodic",
    "gate",
    "sweep_range",
    "reversals",
    "spec_span",
    "pwr_sum",
}


def _feats_of(iq, nfft=256):
    """合成 IQ → make_spectrogram 谱 + _signal_features 特征 dict（complex128 直测口径，
    与 predict_style 全流程的 _to_complex128 规整一致）。"""
    x = np.asarray(iq, dtype=np.complex128)
    return _signal_features(x, make_spectrogram(x, nfft=nfft)["spec"])


def _gated_tone_iq(duty=0.25, period=200, n=8192, freq=0.1):
    """numpy 直构周期门控 tone：每 period 样本开 round(duty·period) 个（载波 freq·fs）。"""
    idx = np.arange(n)
    on = (idx % period) < int(round(duty * period))
    return (np.exp(1j * 2.0 * np.pi * freq * idx) * on).astype(np.complex64)


def _with_noise(iq, noise=1e-3, seed=3):
    """合成 IQ 加复高斯底噪（幅度 noise）。"""
    rng = np.random.default_rng(seed)
    return (iq + noise * (rng.standard_normal(np.asarray(iq).size)
                           + 1j * rng.standard_normal(np.asarray(iq).size))).astype(np.complex64)


def _r184_ladder_tone_iq(on=16640, off=30720, segments=4, freq=0.1):
    """块对齐的阶梯录音型门控 tone（用于规则路要求纯包络判 tone 的用例）：
    on＝65 块、off＝120 块（段长与间隙都是 256 样本块长的整数倍）；载波 0.1fs 下
    段长/间隙各为 1664/3072 个整周期（段拼接后接缝相位连续，段内谱形纯净）；
    占空 65/185≈0.351 落脉冲窗。改前的 770/1390（段长非 256 整倍数）在 256
    样本块功率门下边界块混入部分零样本，导致段内拼接后 env_cv≥0.15、规则路改判
    partial_band（如实读数见 test_r184_short_segment_ladder_*）。"""
    idx = np.arange(segments * (on + off))
    return _with_noise(
        np.exp(1j * 2.0 * np.pi * freq * idx) * ((idx % (on + off)) < on)
    )


def test_signal_features_tone_narrow_band_constant_envelope():
    """① 单音合成 IQ（0.1fs tone）→ bandwidth_3db 极窄（≤0.03）且 env_cv 低（<0.15）。"""
    feats = _feats_of(_tone_iq())
    assert feats["bandwidth_3db"] <= 0.03
    assert feats["env_cv"] < 0.15


def test_signal_features_wideband_noise_rayleigh_env_cv():
    """② 宽带噪声 → env_cv∈[0.3,0.8]（包络 Rayleigh≈0.52）且 bandwidth_3db 宽（>0.1）。"""
    feats = _feats_of(_wide_noise_iq())
    assert 0.3 <= feats["env_cv"] <= 0.8
    assert feats["bandwidth_3db"] > 0.1


def test_signal_features_gated_tone_duty_periodic_and_key_contract():
    """③ 周期门控 tone（占空≈0.25）→ duty_on≈0.25、duty_gated/gate_periodic 均 True；
    特征 dict 键集恰为 13 键契约＋R184 门控三键（共 16 键）。"""
    feats = _feats_of(_gated_tone_iq(duty=0.25))
    assert set(feats) == _FEATURE_KEYS | _R184_GATE_KEYS
    assert feats["duty_on"] == pytest.approx(0.25, abs=0.01)
    assert feats["duty_gated"] is True
    assert feats["gate_periodic"] is True


def test_signal_features_constant_envelope_full_duty_not_gated():
    """④ 连续恒包络 tone → 逐点包络 duty_on≈1.0、duty_off≈0.0、duty_gated/
    gate_periodic 均 False（窗外——连续信号不被脉冲窗劫持的护栏不变）；块功率门
    三态如实为 contiguous。"""
    feats = _feats_of(_tone_iq())
    assert feats["gate_state"] == "contiguous"
    assert feats["duty_on"] == pytest.approx(1.0, abs=1e-9)
    assert feats["duty_off"] == pytest.approx(0.0, abs=1e-9)
    assert feats["duty_gated"] is False
    assert feats["gate_periodic"] is False


def test_signal_features_gate_array_consistent_with_duty_on():
    """⑤ gate 数组与 duty_on 自洽：bool ndarray、shape 随 IQ、gate.mean()==duty_on（1e-9）。"""
    iq = _gated_tone_iq(duty=0.25)
    feats = _feats_of(iq)
    gate = feats["gate"]
    assert isinstance(gate, np.ndarray) and gate.dtype == np.bool_
    assert gate.shape == np.asarray(iq).shape
    assert float(gate.mean()) == pytest.approx(feats["duty_on"], abs=1e-9)


def test_signal_features_pulse_equivalence_anchor_full_pipeline():
    """⑥ 等价性核心锚：③的合成脉冲 IQ 经现 _classify_dummy 全流程（predict_style +
    裸 cnn_dummy 模型）仍判 pulse——特征计算段提出后口径未漂移的端到端证明
    （周期 200 < 块长 256，发射段三态 gate='contiguous'，规则路保持逐点包络判 pulse）。"""
    result = predict_style(_gated_tone_iq(duty=0.25), model=_dummy_model())
    assert result["gate"] == "contiguous"
    assert result["status"] == "ok"
    assert result["label"] == "pulse"


# --- B47 _extract_gate_segments 门控 on 段提取（R91）：end_exclusive 口径+边界+联动锚 ---

from src.predict_style.predict_style import _extract_gate_segments  # noqa: E402


#: 三态对照用的"动态范围足够大"取值（dB，≥ _GATE_CONTIGUOUS_RANGE_DB）；块长与窗长
#: 取 1 即把块级掩码当样本级对照（3×nfft=3 样本）。
_WIDE_DB, _BLOCK1, _NFFT1 = 20.0, 1, 1


def _segments1(mask):
    """_extract_gate_segments 的样本级对照调用（块长 1、窗长 1、动态范围 20 dB）。"""
    return _extract_gate_segments(mask, _WIDE_DB, nfft=_NFFT1, block_size=_BLOCK1)


def test_extract_gate_segments_typical_multi_segments():
    """① 典型多段 [1,1,0,1,0,0,1,1,1] → gated、段表 [(0,2),(3,4),(6,9)]（end_exclusive
    口径；1 样本间隙＝一个块长，不短于块长故不合并）；返回恰四键 state／segments／
    duty／reason。〔R184 改写：改前一元调用只返回段表列表；现三参数调用返回 dict。〕"""
    gate = np.array([1, 1, 0, 1, 0, 0, 1, 1, 1], dtype=bool)
    out = _segments1(gate)
    assert list(out) == ["state", "segments", "duty", "reason"]
    assert out["state"] == "gated"
    assert out["segments"] == [(0, 2), (3, 4), (6, 9)]
    assert out["duty"] == pytest.approx(6 / 9)


def test_extract_gate_segments_all_on_single_segment():
    """② 全开 → contiguous（掩码近乎全开）、单段 [(0, 7)]、duty 1.0。"""
    out = _segments1(np.ones(7, dtype=bool))
    assert out["state"] == "contiguous"
    assert out["segments"] == [(0, 7)]
    assert out["duty"] == 1.0


def test_extract_gate_segments_all_off_empty_table():
    """③ 全关（动态范围足够大）→ fallback_full（最长开段 0 不足 3×nfft——退回整段
    谱并如实标注）、segments 为整段 [(0, 10)]、duty 0.0。〔R184 改写：改前返回空表。〕"""
    out = _segments1(np.zeros(10, dtype=bool))
    assert out["state"] == "fallback_full"
    assert out["segments"] == [(0, 10)]
    assert out["duty"] == 0.0


def test_extract_gate_segments_empty_input_empty_table():
    """④ 空数组 → ValueError（R184：空掩码无块可出段；改前返回空表）。"""
    with pytest.raises(ValueError):
        _segments1(np.zeros(0, dtype=bool))


def test_extract_gate_segments_single_sample():
    """⑤ 单块：True → contiguous [(0,1)]（开块占比 1.0）；False → fallback_full [(0,1)]。"""
    on, off = _segments1(np.array([True])), _segments1(np.array([False]))
    assert on["state"] == "contiguous" and on["segments"] == [(0, 1)]
    assert off["state"] == "fallback_full" and off["segments"] == [(0, 1)]


def test_extract_gate_segments_leading_off_trailing_on_not_swallowed():
    """⑥ 首尾边界：首 False 尾 True 段不吞——[0,1,1,1,0,1]（最长开段 3 ≥ 3×nfft）
    → gated [(1,4),(5,6)]。〔R184 改写：原 [0,1,2] 的开段最长 2 样本，在新判据下
    不足 3×nfft 归 fallback_full，段长加 1 以仍走 gated 路核对首尾边界。〕"""
    gate = np.array([0, 1, 1, 1, 0, 1], dtype=bool)
    out = _segments1(gate)
    assert out["state"] == "gated"
    assert out["segments"] == [(1, 4), (5, 6)]


def test_extract_gate_segments_anchor_with_signal_features_gate():
    """⑦ 联动锚：阶梯 tone 合成 IQ，feats=_signal_features(...) 透出的
    feats['gate_segments']——三态 gated、段数==4（构造段数）、各段长>0、段序按出现
    顺序递增且互不重叠、每段都是块长（256）的整数倍（零功率块按 min−30 dB 计入
    分位后原输入直接成立；逐点包络 feats['gate'] 另供规则路使用）。"""
    feats = _feats_of(_ladder_tone_iq())
    assert feats["gate_state"] == "gated"
    segs = feats["gate_segments"]
    assert len(segs) == 4
    assert all(end > start for start, end in segs)  # 各段长>0
    starts = [start for start, _end in segs]
    assert starts == sorted(starts)  # 段序确定=按出现顺序
    assert all(b[0] >= a[1] for a, b in zip(segs, segs[1:]))  # 互不重叠
    assert all(start % 256 == 0 and end % 256 == 0 for start, end in segs)  # 块对齐
    total_blocks = -(-_ladder_tone_iq().size // 256)
    assert feats["gate_duty"] == pytest.approx(sum(end - start for start, end in segs) / 256 / total_blocks)


def test_extract_gate_segments_lenient_input_forms():
    """⑧ 宽进防御（不承诺项的现行为快照）：list 输入与 0/1 数值数组与 bool ndarray
    同结果（[T,T,T,F,T]：最长开段 3 ≥ 3×nfft → gated [(0,3),(4,5)]）。"""
    expected = _segments1(np.array([True, True, True, False, True]))
    assert _segments1([True, True, True, False, True]) == expected
    assert _segments1(np.array([1, 1, 1, 0, 1])) == expected
    assert expected["state"] == "gated"
    assert expected["segments"] == [(0, 3), (4, 5)]


# --- B47 _rule_decision 六规则决策序纯函数（R91）：规则直测+段内语义锚+等价锚 ---

from src.predict_style.predict_style import _rule_decision  # noqa: E402


def _rule_feats(**overrides):
    """13 键特征 dict 直构（键契约齐全；缺省态=六规则全不命中的 composite 底态），
    各规则用例覆写判据键——决策函数只取不自算，直接喂决策序。"""
    feats = {
        "centroid": 0.5,
        "bandwidth_3db": 0.5,
        "ripple20": 8.0,
        "env_cv": 0.6,
        "duty_on": 1.0,
        "duty_off": 0.0,
        "duty_gated": False,
        "gate_periodic": False,
        "gate": np.ones(16, dtype=bool),
        "sweep_range": 0.0,
        "reversals": 0,
        "spec_span": 40.0,
        "pwr_sum": 100.0,
    }
    feats.update(overrides)
    return feats


def test_rule_decision_gated_pulse_first_priority():
    """① 门控脉冲（首序）：duty_on=0.25（duty_off=0.75）/gated/periodic → pulse，
    conf=0.5+0.45*0.75=0.8375 精确断言——扫频判据键同时似然仍不抢道（首序优先）。
    〔R153·域三十五 2026-11-09 适配〕bandwidth_3db 补窄带覆写 0.02（≤0.25 护栏
    阈）——真脉冲门控段谱=载波线谱/基带脉冲窄谱；缺省 0.5（宽带）在 R153 带宽
    甄别下如实让位后续判据（bln 翻正路），不再是合法 pulse 直构形态。"""
    feats = _rule_feats(
        duty_on=0.25,
        duty_off=0.75,
        duty_gated=True,
        gate_periodic=True,
        bandwidth_3db=0.02,
        env_cv=0.1,
        sweep_range=0.3,
        reversals=5,
    )
    label, confidence = _rule_decision(feats)
    assert label == "pulse"
    assert confidence == pytest.approx(0.8375, abs=1e-12)


def test_rule_decision_chirp_many_reversals():
    """② chirp：env_cv=0.1/sweep_range=0.3/reversals=5（≥3）→ ('chirp', 0.75)。"""
    assert _rule_decision(_rule_feats(env_cv=0.1, sweep_range=0.3, reversals=5)) == (
        "chirp",
        0.75,
    )


def test_rule_decision_sweep_monotonic_track():
    """③ sweep：sweep_range>0.02 但 reversals<3（2 与 0 两点）→ ('sweep', 0.70)。"""
    assert _rule_decision(_rule_feats(env_cv=0.1, sweep_range=0.3, reversals=2)) == (
        "sweep",
        0.70,
    )
    assert _rule_decision(_rule_feats(env_cv=0.1, sweep_range=0.05, reversals=0)) == (
        "sweep",
        0.70,
    )


def test_rule_decision_tone_narrow_band_constant_envelope():
    """④ tone：bw3db=0.01/env_cv=0.1 → ('tone', 0.90+0.09*(1-0.01/0.03)=0.96)。"""
    label, confidence = _rule_decision(_rule_feats(bandwidth_3db=0.01, env_cv=0.1))
    assert label == "tone"
    assert confidence == pytest.approx(0.96, abs=1e-9)


def test_rule_decision_partial_band_moderate_bandwidth():
    """⑤ partial_band：bw3db=0.05（0.03<·≤0.06）且 env_cv=0.6 →
    ('partial_band', 0.55)。"""
    assert _rule_decision(_rule_feats(bandwidth_3db=0.05, env_cv=0.6)) == (
        "partial_band",
        0.55,
    )


def test_rule_decision_bandlimited_noise_flat_ripple():
    """⑥ bandlimited_noise：bw3db=0.5/ripple20=3.0 → ('bandlimited_noise',
    0.55+0.06*(6.0-3.0)=0.73)。"""
    label, confidence = _rule_decision(
        _rule_feats(bandwidth_3db=0.5, ripple20=3.0, env_cv=0.6)
    )
    assert label == "bandlimited_noise"
    assert confidence == pytest.approx(0.73, abs=1e-9)


def test_rule_decision_composite_uneven_wideband_fallback():
    """⑦ composite 兜底：宽带非平坦（ripple20=8.0>6.0）→ ('composite', 0.40)。"""
    assert _rule_decision(_rule_feats(ripple20=8.0)) == ("composite", 0.40)


def test_rule_decision_intra_segment_gate_also_pulse():
    """⑧ 段内两层门控语义锚：段内特征（duty_on=0.3/gated/periodic）→ 同判 pulse
    （conf=0.5+0.45*0.7=0.815）——判据本身不区分全段/段内。〔R153·域三十五
    2026-11-09 适配〕bandwidth_3db 补窄带覆写 0.02（同①——缺省 0.5 宽带在
    R153 带宽甄别下让位后续判据）。"""
    label, confidence = _rule_decision(
        _rule_feats(
            duty_on=0.3,
            duty_off=0.7,
            duty_gated=True,
            gate_periodic=True,
            bandwidth_3db=0.02,
        )
    )
    assert label == "pulse"
    assert confidence == pytest.approx(0.815, abs=1e-12)


def test_rule_decision_equivalence_anchor_against_full_pipeline():
    """⑨ 等价锚（决策链提取零漂移证明）：周期门控 tone 合成 IQ，_signal_features →
    _rule_decision 的 (label, conf) 与现 _classify_dummy 全流程 predict_style 同输入
    的 (label, confidence) 完全相等。"""
    iq = _gated_tone_iq(duty=0.25)
    feats = _feats_of(iq)
    label, confidence = _rule_decision(feats)
    result = predict_style(iq, model=_dummy_model())
    assert result["status"] == "ok"
    assert label == "pulse"
    assert result["label"] == label
    assert result["confidence"] == confidence


# --- B47 _template_classify 模板路分类组装（R92）：合成模板直测+锚域+透传锚+等价锚 ---

from src.predict_style.predict_style import _template_classify  # noqa: E402
from src.shared.spectral_template_match import spectral_template_match  # noqa: E402


def _template_weights(n=32):
    """两类合成模板模型 weights（{class_mean_spectra: {label: 模板向量}}）：
    tone 单峰=[10,0,...,0]、bandlimited_noise 平铺=[1]*n/√n 量级。"""
    tone = np.concatenate([np.zeros(n), [0.0, 0.0]])  # R142 联合维度尾两键
    tone[0] = 10.0
    noise = np.concatenate([np.full(n, 1.0 / np.sqrt(n)), [0.0, 0.0]])
    return {"class_mean_spectra": {"tone": tone, "bandlimited_noise": noise}}


def test_template_classify_template_hit_tone():
    """① 模板命中：待测 profile 近 tone 模板（+0.01 均匀扰动）→ label='tone'
    且 conf>0.5（softmax over negative distances 近邻模板主导）。"""
    weights = _template_weights()
    profile = weights["class_mean_spectra"]["tone"] + 0.01
    label, confidence, _extras = _template_classify(profile, weights, list(_LABELS))
    assert label == "tone"
    assert confidence > 0.5


def test_template_classify_labels_anchor_restricts_to_seven():
    """② labels 锚域透传：锚外模板键（mystery_style 单峰 bin1，与待测 profile
    零距离=若入域必胜）不参与匹配——结果 label 仍限七类名内。"""
    weights = _template_weights()
    mystery = np.concatenate([np.zeros(32), [0.0, 0.0]])  # R142 联合维度
    mystery[1] = 10.0
    weights["class_mean_spectra"]["mystery_style"] = mystery
    label, _confidence, _extras = _template_classify(mystery, weights, list(_LABELS))
    assert label != "mystery_style"
    assert label in _LABELS


def test_template_classify_extras_uncalibrated_note_and_template_path():
    """③ 第三项 dict 两键齐：confidence_note 含'未校准'、template_path is True。"""
    weights = _template_weights()
    _label, _confidence, extras = _template_classify(
        weights["class_mean_spectra"]["tone"], weights, list(_LABELS)
    )
    assert set(extras) == {"confidence_note", "template_path"}
    assert "未校准" in extras["confidence_note"]
    assert extras["template_path"] is True


def test_template_classify_dimension_mismatch_value_error_passthrough():
    """④ 底层形状异常透传锚：profile 维度与模板不一致（33 vs 32）→
    spectral_template_match 的 ValueError 原样透传（不吞不改）。"""
    weights = _template_weights()
    with pytest.raises(ValueError, match="维度不一致"):
        _template_classify(np.zeros(33), weights, list(_LABELS))


def test_template_classify_equivalence_anchor_with_shared_matcher():
    """⑤ 值等价锚：同输入下 (label, conf) 与直接调 spectral_template_match 完全
    相等（组装层纯转发+特征键追加，零口径漂移）。"""
    rng = np.random.default_rng(11)
    weights = _template_weights()
    for _ in range(5):
        profile = np.concatenate([rng.uniform(0.0, 10.0, 32), [0.0, 0.0]])  # R142 联合维度
        label, confidence, _extras = _template_classify(
            profile, weights, list(_LABELS)
        )
        direct = spectral_template_match(
            profile, weights["class_mean_spectra"], list(_LABELS)
        )
        assert (label, confidence) == direct


# --- B47 _classify_dummy 门控感知两级分类（R91）：阶梯录音识别+两级门控+防退化锚 ---


def _ladder_tone_iq(on=770, off=1390, segments=4, freq=0.1):
    """阶梯录音型门控 tone（R91 核心输入）：segments 段连续 tone（各 on 样本，
    相位沿全局样本序）+ 段间 off 样本零底噪间隙——占空比 on/(on+off)（缺省
    770/2160≈0.356，落脉冲占空窗：旧实现全段规则一恒判 pulse）。缺省周期
    2160 使 0.1fs 载波每间隙恰整数周期（216）——段拼接（段间直连）后相位连续，
    段内谱形纯净不冒充扫频轨迹。不复用 _gated_tone_iq（那是短周期门控，on 段
    <nfft 恒走短段兜底路）。
    〔R184·域四十二：发射段门控改 256 样本块功率门后，本构造（段长≈3 块、零底噪）
    的段边界每端模糊约半块、拼接段混入零——门控感知两级的合成复刻改用块对齐＋
    带底噪的 _r184_ladder_tone_iq；本构造的如实读数见
    test_r184_short_segment_ladder_*。〕"""
    idx = np.arange(segments * (on + off))
    on_mask = (idx % (on + off)) < on
    return (np.exp(1j * 2.0 * np.pi * freq * idx) * on_mask).astype(np.complex64)


def _ladder_noise_iq(on=770, off=1390, segments=4, band=0.1, seed=7):
    """阶梯录音型门控带限噪声：同 ladder 口径但段内为 |f|<band 带限白噪声；
    包络钳 0.5×均值（Rayleigh 深衰落会打穿门控阈值 -20dB，把 on 段切碎——
    钳衰落保段完整，段内仍是噪声包络起伏）。"""
    rng = np.random.default_rng(seed)
    total = segments * (on + off)
    white = rng.standard_normal(total) + 1j * rng.standard_normal(total)
    freqs = np.fft.fftfreq(total)
    noise = np.fft.ifft(np.fft.fft(white) * (np.abs(freqs) < band))
    env = np.abs(noise)
    floored = np.maximum(env, 0.5 * env.mean())
    idx = np.arange(total)
    on_mask = (idx % (on + off)) < on
    return (noise * (floored / env) * on_mask).astype(np.complex64)


def _ladder_nested_pulse_iq(on=1024, off=1024, segments=2, freq=0.1,
                            inner_on=50, inner_period=200):
    """两层门控：外层阶梯驻留（on/off 段）×段内短周期门控 tone（脉内 inner_on
    样本、周期 inner_period）——两层相乘的通断包络（R88 平台录音×注入 pulse
    两层嵌套的最小复刻）。"""
    idx = np.arange(segments * (on + off))
    outer = (idx % (on + off)) < on
    inner = (idx % inner_period) < inner_on
    return (np.exp(1j * 2.0 * np.pi * freq * idx) * outer * inner).astype(
        np.complex64
    )


def test_classify_dummy_ladder_tone_recognized_as_tone():
    """① 阶梯录音型门控 tone（4 段×770 样本、占空≈0.356 落脉冲窗+驻留周期峰
    ——R91 现状断点复刻，旧实现全段规则一判 pulse@0.79）→ 门控感知两级改造后
    段内分类识别 tone；features 扩 gated/on_ratio/on_segments 三键、无
    confidence_note（规则路）。〔R184 改写：输入换成块对齐＋带底噪的
    _r184_ladder_tone_iq（占空≈0.351 同落脉冲窗）——门控粒度由样本级变 256 块，
    断言不变。〕"""
    result = predict_style(_r184_ladder_tone_iq(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["recognized"] is True
    assert result["label"] == "tone"
    feats = result["features"]
    assert feats["gated"] is True
    assert "on_ratio" in feats
    assert "on_segments" in feats
    assert "confidence_note" not in feats


def test_classify_dummy_ladder_bandlimited_noise_segment_path():
    """② 同型阶梯录音但段内为带限噪声 → 段内分类 label='bandlimited_noise'
    （旧实现全段规则一判 pulse）；外发 centroid/bandwidth 为段内值（宽带）。"""
    result = predict_style(_ladder_noise_iq(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "bandlimited_noise"
    feats = result["features"]
    assert feats["gated"] is True
    assert feats["bandwidth_3db"] > 0.06  # 段内宽带（非全段门控混叠谱）


def test_classify_dummy_two_layer_gating_still_pulse():
    """③ 两层门控：外层阶梯×段内短周期门控 tone（脉内 50 样本周期 200）→
    label='pulse'（块功率门在外层阶梯切出 2 个长开段 on_segments==2，进段内重算后
    脉内短周期触发逐点包络四键仍判 pulse）。"""
    result = predict_style(_ladder_nested_pulse_iq(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["gate"] == "gated"
    assert result["label"] == "pulse"
    feats = result["features"]
    assert feats["gated"] is True
    assert feats["on_segments"] == 2  # 块功率门切出外层 2 段 1024 样本长开段


def test_classify_dummy_continuous_tone_no_gated_keys_regression():
    """④ 连续 tone 回归锚：连续 IQ（duty_on=1.0 ≥0.9 连续判据）→ tone 且
    features 无门控三键（连续路零扩键——门控感知不污染连续合成信号）；
    R113 起裸模型恒带 note（无模板数据），键集={两基础键, note}。"""
    result = predict_style(_tone_iq(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert set(result["features"]) == {"centroid_hz", "bandwidth_3db", "note"}


def test_classify_dummy_short_pulse_train_still_pulse_with_gated_keys():
    """⑤ 短脉冲串回归锚：周期门控 tone（on 段 50 样本、周期 200）→ 规则路保持
    逐点包络四键仍判 pulse（confidence=0.83739013671875）；周期短于块长 256
    使块功率门判 gate=='contiguous'，按 R184 分流口径不进门控段内分支，features
    不扩 gated／on_ratio／on_segments 三键。"""
    result = predict_style(_gated_tone_iq(duty=0.25), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["gate"] == "contiguous"
    assert result["gate_duty"] == pytest.approx(0.0, abs=1e-9)
    assert result["label"] == "pulse"
    assert result["confidence"] == pytest.approx(0.83739013671875)
    assert set(result["features"]) == {"centroid_hz", "bandwidth_3db", "note"}


def test_classify_dummy_on_ratio_and_segment_count_values():
    """⑥ 门控披露数值锚：①原输入 _ladder_tone_iq → on_ratio≈0.35±0.05、
    on_segments==构造段数 4（零功率块按 min−30 dB 计入分位后直接成立）。"""
    result = predict_style(_ladder_tone_iq(), model=_dummy_model())
    feats = result["features"]
    assert isinstance(feats["on_ratio"], float)
    assert feats["on_ratio"] == pytest.approx(0.35, abs=0.05)
    assert feats["on_segments"] == 4


def test_classify_dummy_nested_pulse_fragment_accumulation_still_pulse():
    """⑦ 负例锚（段内判据=最长单段而非拼接累计）：长驻留×脉内碎片两档几何——
    (a) 脉内 50/周期 200（外层 8000/4000 阶梯×脉内短周期：块功率门对外层 4 段
        切为 gated、on_segments=4，进段内重算后脉内 50/200 仍经逐点包络判 pulse）；
    (b) 脉内 300/周期 1024（外层 10240/5120 阶梯×40 片块对齐碎片，每片跨 2 块
        =512 样本 < 3×nfft=768、累计 20480≥3×nfft）→ 块功率门判 fallback_full、
        on_segments=0，退回全段规则一判 pulse。
    〔R184 说明：(b) 档原用 inner_period=800（非 256 块对齐），零功率块按
    min−30 dB 计入分位后部分 300 样本脉冲跨 3 块使最长开段恰达 768=3×nfft，
    触发拼接并破坏脉间占空改判 partial_band；改为块对齐周期 1024（外层等比调为
    10240/5120 保持 40 片）后仍测“碎片≥nfft 但最长单段<3×nfft 不拼接”的兜底语义。〕"""
    for on, off, inner_on, inner_period, expect_gate, expect_segs in (
        (8000, 4000, 50, 200, "gated", 4),
        (10240, 5120, 300, 1024, "fallback_full", 0),
    ):
        iq = _ladder_nested_pulse_iq(
            on=on, off=off, segments=4,
            inner_on=inner_on, inner_period=inner_period,
        )
        result = predict_style(iq, model=_dummy_model())
        assert result["status"] == "ok"
        assert result["gate"] == expect_gate, (inner_on, inner_period)
        assert result["label"] == "pulse", (inner_on, inner_period)
        feats = result["features"]
        assert feats["gated"] is True
        assert feats["on_segments"] == expect_segs, (inner_on, inner_period)


# --- B47 _predict_one 模板路分流（R92）：模板命中/门控 scope/形状回退/规则路回归/两层门控兜底 ---

#: 模板路用例小 nfft：谱向量 nfft//2+1=33 维，模板构造更简洁（①②⑤）
_TEMPLATE_NFFT = 64
_TEMPLATE_NBINS = _TEMPLATE_NFFT // 2 + 1


def _template_model(templates):
    """含模板的 cnn_dummy 模型：weights.class_mean_spectra={label: 模板向量}
    （模板路分流形态——与规则路裸 _dummy_model 互为镜像）。"""
    return {
        "kind": "cnn_dummy",
        "labels": list(_LABELS),
        "weights": {"class_mean_spectra": templates},
    }


def _seven_class_templates(n_bins, pulse=None, flat_db=-90.0):
    """七类模板库缺省形：tone=单峰向量（bin6≈0.1fs 折合峰 0dB、裙底 -60dB——
    nfft=64 时 tone 时间平均谱为 hann 裙形，裙底均值实测≈-64dB），其余类平铺
    flat_db；pulse 可传入覆写（⑤ 用平铺+单峰近似脉冲串全段谱形）。"""
    # R142·域三十三：模板随联合口径补尾两键（sweep_range×10/reversals_norm×10）
    # ——静态合成模板轨迹取 0（连续单峰/平铺谱逐帧峰不动，轨迹本就≈0）。
    templates = {
        label: np.concatenate([np.full(n_bins, flat_db), [0.0, 0.0]])
        for label in _LABELS
    }
    tone = np.concatenate([np.full(n_bins, -60.0), [0.0, 0.0]])
    tone[6] = 0.0
    templates["tone"] = tone
    if pulse is not None:
        # 覆写方自负联合维度（谱段+尾两键）——本层不重复补尾（防双重拼接）
        templates["pulse"] = np.asarray(pulse)
    return templates


def test_predict_one_template_path_tone_hit_with_seven_templates():
    """① 模板路命中：连续 tone IQ+七类模板库（tone 单峰、其余平铺）→ label='tone'、
    features 含 confidence_note/template_path（模板路标识，键集恰四键）、
    model_version 带 weights sha256 指纹（有模板自然非 dummy）。"""
    result = predict_style(
        _tone_iq(),
        model=_template_model(_seven_class_templates(_TEMPLATE_NBINS)),
        nfft=_TEMPLATE_NFFT,
    )
    assert result["status"] == "ok"
    assert result["recognized"] is True
    assert result["label"] == "tone"
    assert result["confidence"] > 0.5
    feats = result["features"]
    assert set(feats) == {
        "centroid_hz",
        "bandwidth_3db",
        "confidence_note",
        "template_path",
    }
    assert feats["template_path"] is True
    assert "未校准" in feats["confidence_note"]
    assert re.fullmatch(r"cnn_dummy-[0-9a-f]{8}", result["model_version"])


def test_predict_one_template_path_gated_ladder_tone_scope_switch():
    """② 门控录音模板路：阶梯 tone 录音型 IQ（占空≈0.356 落脉冲窗，规则路曾被
    劫持判 pulse）+tone 模板 → 模板路门控感知生效：scope=段长≥nfft 长段拼接谱、
    label='tone'、features 含 gated/on_ratio/on_segments 三键+template_path
    （门控披露与规则路同口径；零功率块按 min−30 dB 计入分位后原输入直接通过）。"""
    result = predict_style(
        _ladder_tone_iq(),
        model=_template_model(_seven_class_templates(_TEMPLATE_NBINS)),
        nfft=_TEMPLATE_NFFT,
    )
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert result["gate"] == "gated"
    feats = result["features"]
    assert feats["template_path"] is True
    assert feats["gated"] is True
    assert feats["on_segments"] == 4
    assert feats["on_ratio"] == pytest.approx(0.356, abs=0.05)


def test_predict_one_template_dimension_mismatch_falls_back_to_rule_path():
    """③ 形状回退：模板维度与谱不一致（128 维模板 vs 缺省 nfft=256 谱 129 维）→
    回退规则路：label 与规则路判定一致（阶梯构造→tone）、features 附回退标注
    note、无 template_path 键（R92 口径：不新增错误类型）。"""
    mismatched = _template_model(_seven_class_templates(256 // 2))
    ladder = _r184_ladder_tone_iq()  # R184：块对齐＋带底噪阶梯（规则路判 tone）
    result = predict_style(ladder, model=mismatched)  # 缺省 nfft=256 → 谱 129 维
    rule = predict_style(ladder, model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert result["label"] == rule["label"]  # 回退=规则路判定一致
    assert "模板路形状异常回退规则路" in result["features"]["note"]
    assert "维度不一致" in result["features"]["note"]
    assert "template_path" not in result["features"]


def test_predict_one_bare_model_rule_path_regression_no_template_keys():
    """④ 无 weights 模型走规则路回归锚：裸 cnn_dummy → 连续 tone→tone、
    model_version 'cnn_dummy-dummy'、features 无模板路键且**有裸模型 note**
    （R113：不静默冒充模板路；与模板缺失同口径）。"""
    result = predict_style(_tone_iq(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert result["model_version"] == "cnn_dummy-dummy"
    assert "template_path" not in result["features"]
    assert "confidence_note" not in result["features"]
    assert "无模板数据" in result["features"]["note"]
    assert "回退规则路" in result["features"]["note"]


def test_predict_one_bare_model_empty_weights_also_gets_note():
    """R113 边界：weights 为空 dict 的裸模型同样走规则路并带 note（无模板数据）；
    带模板模型（class_mean_spectra 非空）无该 note。"""
    bare_empty = predict_style(
        _tone_iq(), model={"kind": "cnn_dummy", "labels": list(_LABELS), "weights": {}}
    )
    assert bare_empty["status"] == "ok" and "无模板数据" in bare_empty["features"]["note"]
    templated = predict_style(
        _tone_iq(),
        model=_template_model(_seven_class_templates(_TEMPLATE_NBINS)),
        nfft=_TEMPLATE_NFFT,
    )
    assert "note" not in templated["features"]  # 模板路正常：无回退 note
    assert templated["features"]["template_path"] is True


def test_predict_one_two_layer_gating_template_scope_full_segment():
    """⑤ 两层门控模板路：阶梯×短脉冲 IQ（外层 on=1024/off=1024×脉内 50/200）+
    七类模板库 → R184 块功率门（256 块长＋零功率块 min−30 dB）把外层发射段完整
    检出（gate=='gated'，不再被脉内短脉冲包络切碎），1024≥3×nfft(64) 触发模板路
    切换外层发射段 scope（features 含 gated=True、on_segments=2），label∈七类；
    真正最长开块不足 3×nfft 时的模板路不扩 gated 语义由
    test_r184_block_power_gate.py::test_fallback_full_row_is_emitted_and_flagged_on_both_paths 锁定。"""
    # B82 z-score 语义：脉冲串全段谱=梳状（载波+谐波线，repeat 1kHz@fs 1MHz/
    # nfft 256 → 谱线间隔≈4bin）——形状域与 tone 单峰可分；旧"平铺+单峰"
    # 近似与 tone 模板仅差基座幅度，z-score 电平不变量下不可分（人为产物）。
    pulse_template = np.concatenate(
        [np.full(_TEMPLATE_NBINS, -114.0), [0.0, 0.0]]
    )  # R142 联合维度
    for k, peak_bin in enumerate(range(6, _TEMPLATE_NBINS, 4)):
        pulse_template[peak_bin] = -109.0 + 2.0 * k  # 梳状递减谐波
    model = _template_model(
        _seven_class_templates(_TEMPLATE_NBINS, pulse=pulse_template)
    )
    result = predict_style(
        _ladder_nested_pulse_iq(), model=model, nfft=_TEMPLATE_NFFT
    )
    assert result["status"] == "ok"
    assert result["gate"] == "gated"
    assert result["label"] in _LABELS
    assert result["features"]["template_path"] is True
    assert result["features"]["gated"] is True
    assert result["features"]["on_segments"] == 2


def test_predict_one_train_classifier_product_model_template_path():
    """⑥ train_classifier(local) 产物形态模型（顶层 class_mean_spectra、无
    weights 键）经 _load_model 规整进 weights → 模板路：label='tone'、features
    含 template_path、model_version 带指纹（非 '-dummy'——模型内容变指纹就该
    变；train_meta 顶层键不入 weights 不入哈希——有无 train_meta 指纹不变）。"""
    product = {
        "kind": "cnn_dummy",
        "labels": list(_LABELS),
        "class_mean_spectra": _seven_class_templates(_TEMPLATE_NBINS),
        "train_meta": {"n_samples": 12, "nfft": _TEMPLATE_NFFT, "per_class": {}},
    }
    result = predict_style(_tone_iq(), model=product, nfft=_TEMPLATE_NFFT)
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert result["features"]["template_path"] is True
    assert re.fullmatch(r"cnn_dummy-[0-9a-f]{8}", result["model_version"])
    assert result["model_version"] != "cnn_dummy-dummy"
    no_meta = predict_style(
        _tone_iq(),
        model={k: v for k, v in product.items() if k != "train_meta"},
        nfft=_TEMPLATE_NFFT,
    )
    assert no_meta["model_version"] == result["model_version"]  # train_meta 不入哈希


# --- B47 R92 端到端全链验收（追加于文件尾）：合成数据训练→模板路识别 ---

#: R92 用例参数：nfft=64（谱 33 维）与段长 2048（frames=63，短段跳过不触发）。
_R92_NFFT = 64
_R92_SEGMENT_N = 2048

#: 六类训练标签序（固定序——train_classifier 的 labels 为样本首现序，等价口径
#: 下取固定清单）。
_R92_LABELS = ["tone", "bandlimited_noise", "sweep", "chirp", "partial_band", "pulse"]


def _r92_synth(style, rng, variant):
    """R92 六样式合成段（n=2048 连续 IQ；variant∈{0,1,2} 为段内参数变体——
    训练三段与测试段同式，仅 rng 种子/变体取值不同）。

    频带布置（cycles/sample，正频率半轴 bin=f×64，33 维谱上六类两两不重叠——
    模板路最近质心可分的构造前提）：
    - tone：单频复指数 f∈{0.07,0.08,0.09}（bin≈4.5–5.8 单峰）；
    - bandlimited_noise：randn 直用（宽带——能量铺满全轴）；
    - sweep：线性调频 0.27→f1∈{0.38,0.40,0.42}（时间平均谱=平坦台面 bin 17–27）；
    - chirp：三角调频 0.42↔hi∈{0.47,0.48,0.49}（台面 bin 27–31，与 sweep 台面
      不相接）；
    - partial_band：randn 经 FFT 矩形窗截 [0.15,0.20) 窄带（bin 9.6–12.8，带通
      置放——避开 pulse 的 DC 线与 tone 峰，gen_partial_band 同款频域法）；
    - pulse：周期门控 tone 载波取 DC（门控包络本身即 tone：on≈1/off=0，谱=
      DC 线+sinc 衰减裙，period∈{180,200,220} 样本、duty=0.25——确定性波形，
      rng 不参与，段间差异由 period 变体承载）。
    """
    n = _R92_SEGMENT_N
    t = np.arange(n)
    if style == "tone":
        freq = (0.07, 0.08, 0.09)[variant]
        return np.exp(2j * np.pi * freq * t)
    if style == "bandlimited_noise":
        return rng.standard_normal(n) + 1j * rng.standard_normal(n)
    if style == "sweep":
        f0, f1 = 0.27, (0.38, 0.40, 0.42)[variant]
        rate = (f1 - f0) / n  # 瞬时频率 f0→f1 线性过渡（相位=cumsum 积分口径）
        return np.exp(2j * np.pi * np.cumsum(f0 + rate * t))
    if style == "chirp":
        lo, hi = 0.42, (0.47, 0.48, 0.49)[variant]
        period = 1024  # 半周期 512：2048 点恰两个三角扫（升/降各两次）
        pos = t % period
        half = period // 2
        freq = np.where(
            pos < half,
            lo + (hi - lo) * pos / half,
            hi - (hi - lo) * (pos - half) / half,
        )
        return np.exp(2j * np.pi * np.cumsum(freq))
    if style == "partial_band":
        white = rng.standard_normal(n) + 1j * rng.standard_normal(n)
        freqs = np.fft.fftfreq(n)  # cycles/sample [-0.5, 0.5)
        return np.fft.ifft(np.fft.fft(white) * ((freqs >= 0.15) & (freqs < 0.20)))
    if style == "pulse":
        period = (180, 200, 220)[variant]
        on = int(round(0.25 * period))  # duty=0.25（on 段 45–55<nfft 不入段表）
        return ((t % period) < on).astype(np.complex128)
    raise ValueError(f"未知样式: {style!r}")


def test_r92_end_to_end_train_then_recognize():
    """R92 端到端全链（合成数据版）：RandomState(42) 每样式合成 3 段连续 IQ
    （六样式×3=18 段）→ 逐段 make_spectrogram(nfft=64) 的 dB 时间平均谱为样本
    特征 → 手工聚合为 train_classifier 产物形态模型（顶层 class_mean_spectra）
    → predict_style(各样式**新合成**测试段（RandomState(7) 不同种子、变体取
    训练中位）, model=该模型, nfft=64) → 六样式标签全对（模板路端到端——
    训练产物被推理消费的验收语义）。

    等价口径注记：train_classifier(where='local') 的特征/聚合正是「逐条目
    make_spectrogram(nfft)→spec.mean(axis=1)→类均值」（train_classifier.py
    local 分支），其 query 面需 index_dataset 数据集树/索引检索轮转；本用例以
    合成数据手工聚合等价承载（产物形态同构：顶层 class_mean_spectra+train_meta，
    经 _load_model 规整入 weights 走模板路——与 ⑥ 产物形态用例互为印证），
    不跑 sim 场景（训练需多样本，合成更快且验收语义不变）。
    """
    train_rng = np.random.RandomState(42)
    class_mean = {}
    for style in _R92_LABELS:
        # R142·域三十三：聚合改经 shared build_joint_feature（与 train_classifier
        # _scoped_profile 新口径同源——谱+轨迹联合，模板维度 nfft//2+1 → +2）。
        from src.shared.build_joint_feature import build_joint_feature as _bjf

        profiles = [
            _bjf(
                (spec := make_spectrogram(
                    _r92_synth(style, train_rng, variant), nfft=_R92_NFFT
                )["spec"].astype(np.float64)).mean(axis=1),
                spec,
            )
            for variant in range(3)
        ]
        class_mean[style] = [float(v) for v in np.mean(np.stack(profiles), axis=0)]
    model = {
        "kind": "cnn_dummy",
        "labels": list(_R92_LABELS),
        "class_mean_spectra": class_mean,
        "train_meta": {
            "n_samples": 18,
            "nfft": _R92_NFFT,
            "per_class": {style: 3 for style in _R92_LABELS},
        },
    }

    test_rng = np.random.RandomState(7)  # 不同种子（确定性样式靠变体参数差异）
    for style in _R92_LABELS:
        result = predict_style(
            _r92_synth(style, test_rng, 1), model=model, nfft=_R92_NFFT
        )
        assert result["status"] == "ok", (style, result)
        assert result["recognized"] is True, (style, result)
        assert result["label"] == style, (
            f"测试段 {style} 识别为 {result['label']!r}"
            f"（conf={result['confidence']:.3f}）"
        )
        assert result["features"]["template_path"] is True  # 模板路标识在位
        assert "未校准" in result["features"]["confidence_note"]


# --- B47 双审发现处置（2026-10-15）：I-1 真链用例 / I-2 不合规模板回退 note / I-3 NaN-inf 拒收 ---

from src.train_classifier.train_classifier import train_classifier  # noqa: E402


def test_r92_real_chain_train_classifier_to_predict_style(tmp_path):
    """I-1 真链路端到端（与上例手工聚合替身互为镜像——本用例训练侧为真实现链）：
    真 index_dataset('rebuild') 建 runs/recordings 数据面（六样式×3 变体合成
    SigMF 录音对+result.json 标注 style）→ 真 train_classifier(where='local',
    min_samples=2, nfft=64, out_path=tmp) 训模板模型 → 读 out_path 模型 json
    （train_classifier 产物形态：顶层 class_mean_spectra、无 weights 键）→
    predict_style(model=模型文件路径, nfft=64) 识别六样式**新合成**测试段 →
    六样式标签全对（6/6）+conf=1.0（模板分好 softmax 饱和）+template_path+
    model_version 指纹（非 '-dummy'，六样式同一模型同一指纹）。"""
    runs_root = tmp_path / "runs_root"
    index_path = str(tmp_path / "index.json")
    train_rng = np.random.RandomState(42)
    for style in _R92_LABELS:
        for variant in range(3):
            run_dir = runs_root / f"run_{style}_{variant}"
            rec_dir = run_dir / "recordings"
            rec_dir.mkdir(parents=True)
            iq = _r92_synth(style, train_rng, variant).astype(np.complex64)
            iq.tofile(str(rec_dir / "rec.sigmf-data"))
            meta = {
                "global": {
                    "core:sample_rate": 1e6,
                    "core:datatype": "cf32_le",
                    "core:num_samples": int(iq.size),
                },
                "captures": [{"core:sample_start": 0}],
                "annotations": [],
            }
            (rec_dir / "rec.sigmf-meta").write_text(json.dumps(meta), encoding="utf-8")
            (run_dir / "result.json").write_text(
                json.dumps(
                    {
                        "status": "done",
                        "style": style,
                        "freq_mhz": 100.0,
                        "backend": "sim",
                        "date": "20260101",
                    }
                ),
                encoding="utf-8",
            )

    rebuilt = index_dataset("rebuild", index_path=index_path, runs_root=str(runs_root))
    assert rebuilt == {"rebuilt": 18, "skipped": 0}

    out_path = str(tmp_path / "model.json")
    trained = train_classifier(
        {"style": list(_R92_LABELS)},
        hyperparams={
            "index_path": index_path,
            "runs_root": str(runs_root),
            "nfft": _R92_NFFT,
            "min_samples": 2,
            "out_path": out_path,
        },
        where="local",
    )
    assert trained["where"] == "local"
    assert trained["n_samples"] == 18  # 六样式×3 段全有效（2048 ≥ nfft=64）
    assert set(trained["labels"]) == set(_R92_LABELS)
    with open(out_path, encoding="utf-8") as fh:
        model_raw = json.load(fh)  # 产物形态锚：顶层 class_mean_spectra、无 weights
    assert "class_mean_spectra" in model_raw
    assert set(model_raw["class_mean_spectra"]) == set(_R92_LABELS)

    test_rng = np.random.RandomState(7)  # 新合成测试段（不同种子+变体取训练中位）
    versions = set()
    for style in _R92_LABELS:
        result = predict_style(
            _r92_synth(style, test_rng, 1), model=out_path, nfft=_R92_NFFT
        )
        assert result["status"] == "ok", (style, result)
        assert result["recognized"] is True, (style, result)
        assert result["label"] == style, (
            f"真链测试段 {style} 识别为 {result['label']!r}"
            f"（conf={result['confidence']:.3f}）"
        )
        # B82 z-score 语义：形状域距离下 softmax 不再极端主导（旧 dB 电平域
        # 模板间距离悬殊 conf 恒 1.0）——label 正确+conf 显著高于均匀（六类
        # 均匀=1/6；实测最低 tone 0.45）
        assert result["confidence"] > 1.0 / 6.0, (style, result["confidence"])
        assert result["features"]["template_path"] is True
        assert "未校准" in result["features"]["confidence_note"]
        assert re.fullmatch(r"cnn_dummy-[0-9a-f]{8}", result["model_version"])
        versions.add(result["model_version"])
    assert len(versions) == 1  # 同一模型文件 → 六次识别同一指纹


def test_predict_one_weights_dict_missing_class_mean_spectra_note_fallback():
    """I-2 形态一（缺键）：weights 为非空 dict 但缺 class_mean_spectra 键 →
    回退规则路+features 附 note（'模板路缺合规 class_mean_spectra，回退规则路'
    ——原静默走规则路，双审处置后与 ValueError 回退同口径）；label 与裸模型
    规则路判定一致；对照锚：裸模型（无 weights）规则路带**另一条** note
    （R113：'无模板数据…'，与模板缺失同口径，非静默）。"""
    model = {
        "kind": "cnn_dummy",
        "labels": list(_LABELS),
        "weights": {"dense": [[0.1, 0.2]]},  # 非空 dict 但无 class_mean_spectra 键
    }
    result = predict_style(_tone_iq(), model=model)
    rule = predict_style(_tone_iq(), model=_dummy_model())
    assert result["status"] == "ok"
    assert result["label"] == "tone"
    assert result["label"] == rule["label"]  # 回退=规则路判定一致
    assert "模板路缺合规 class_mean_spectra" in result["features"]["note"]
    assert "回退规则路" in result["features"]["note"]
    assert "template_path" not in result["features"]
    assert "无模板数据" in rule["features"]["note"]  # R113：裸模型也有 note（非静默）


@pytest.mark.parametrize(
    "malformed",
    [
        pytest.param({}, id="empty_dict"),
        pytest.param([1.0, 2.0, 3.0], id="non_dict_value"),
    ],
)
def test_predict_one_class_mean_spectra_empty_or_non_dict_note_fallback(malformed):
    """I-2 形态二/三（空 dict / 键值非 dict）：weights['class_mean_spectra'] 为
    空 dict 或非 dict（list）→ 同口径回退规则路+note（三类不合规形态全归
    回退路径如实标注，不再静默）。"""
    model = {
        "kind": "cnn_dummy",
        "labels": list(_LABELS),
        "weights": {"class_mean_spectra": malformed},
    }
    result = predict_style(_tone_iq(), model=model)
    assert result["status"] == "ok"
    assert result["label"] == "tone"  # 规则路判定（tone IQ 规则路即 tone）
    assert "模板路缺合规 class_mean_spectra" in result["features"]["note"]
    assert "template_path" not in result["features"]


def test_spectral_template_match_nan_inf_rejected_value_error():
    """I-3 NaN/inf 拒收：features 或模板任一侧含 NaN/±inf → ValueError 含
    '须为有限实数'（对齐 gen_pulse._finite_real 风格）——不再走 nan 距离→
    nan 置信度的静默路径。"""
    with pytest.raises(ValueError, match="须为有限实数"):
        spectral_template_match([1.0, float("nan")], {"A": [0.0, 0.0]})
    with pytest.raises(ValueError, match="须为有限实数"):
        spectral_template_match([1.0, float("inf")], {"A": [0.0, 0.0]})
    with pytest.raises(ValueError, match="须为有限实数"):
        spectral_template_match([1.0, 2.0], {"A": [0.0, float("nan")]})
    with pytest.raises(ValueError, match="须为有限实数"):
        spectral_template_match([1.0, 2.0], {"A": [0.0, float("inf")]})
    with pytest.raises(ValueError, match="须为有限实数"):  # ndarray 侧同拒
        spectral_template_match(np.array([1.0, np.nan]), {"A": np.zeros(2)})
    with pytest.raises(ValueError, match="须为有限实数"):
        spectral_template_match(np.array([1.0, 2.0]), {"A": np.array([0.0, -np.inf])})


def test_predict_one_nan_template_falls_back_not_nan_confidence():
    """I-3 端到端锚：合规 dict 形态模板但向量含 NaN（走模板路）→
    spectral_template_match ValueError → 既有回退口径生效：label=规则路判定
    （与裸模型同输入同 nfft 完全一致）、confidence 为有限值（**不再 nan
    置信度**）、note 含回退标注。"""
    templates = _seven_class_templates(_TEMPLATE_NBINS)
    templates["tone"] = templates["tone"].copy()
    templates["tone"][3] = float("nan")
    ladder = _ladder_tone_iq()  # 规则路判定=tones（nfft=64 下稳定 tone）
    result = predict_style(
        ladder, model=_template_model(templates), nfft=_TEMPLATE_NFFT
    )
    rule = predict_style(ladder, model=_dummy_model(), nfft=_TEMPLATE_NFFT)
    assert result["status"] == "ok"
    assert result["label"] == rule["label"]  # 回退=规则路判定一致
    assert np.isfinite(result["confidence"])  # 核心：不冒出 nan 置信度
    assert "模板路形状异常回退规则路" in result["features"]["note"]
    assert "须为有限实数" in result["features"]["note"]


def test_template_path_nongated_reuses_single_fullsegment_features(monkeypatch):
    """B78 对抗 F1/F2 修复锁：模板路非 gated（连续信号）时全段特征**恰计算一次**
    ——⑤前置拒识的产物被真复用（gated 时 scope=on 段拼接系不同输入、规则路
    _classify_dummy 内部计算为 B47 既有结构，均不在本断言辖域）。"""
    import src.predict_style.predict_style as ps

    calls = {"n": 0}
    real = ps._signal_features

    def counting(iq, spec):
        calls["n"] += 1
        return real(iq, spec)

    monkeypatch.setattr(ps, "_signal_features", counting)
    template_vec = list(np.abs(np.arange(129, dtype=np.float64) - 64.0)) + [0.0, 0.0]  # R142 联合维度
    weights = {"class_mean_spectra": {lab: template_vec for lab in _LABELS}}
    model = {"kind": "cnn_dummy", "labels": list(_LABELS), "weights": weights}
    result = predict_style(_tone_iq(), model=model)  # 连续音调=非 gated
    assert result["status"] == "ok"
    assert calls["n"] == 1


def test_multiblock_emission_position_invariant(tmp_path):
    """B78 对抗 F8 覆盖缺口补：发射段位置不变性自动化（块 0/1/2 三位置同判
    tone——对抗手工证真值在案，本例入套件锁行为）。"""
    block = 65536
    rng = np.random.default_rng(5)
    noise = 1e-4 * (
        rng.standard_normal(block) + 1j * rng.standard_normal(block)
    ).astype(np.complex64)
    tone = np.exp(1j * 2.0 * np.pi * 0.1 * np.arange(block), dtype=np.complex64)
    for pos in (0, 1, 2):
        parts = [noise.copy() for _ in range(3)]
        parts[pos] = tone
        (tmp_path / f"pos{pos}").mkdir()
        meta = _write_sigmf_pair(tmp_path / f"pos{pos}", np.concatenate(parts))
        result = predict_style(meta, model=_dummy_model())
        assert result["status"] == "ok", pos
        assert result["label"] == "tone", pos


def test_load_model_exposes_feature_version_without_mutating_weights_hash(tmp_path):
    """R185：_load_model 透出 feature_version（缺省 v1、显式 v2），不污染 weights 哈希；
    非法 feature_version → unsupported_model。"""
    from src.predict_style.predict_style import _load_model, _model_version

    templates_v1 = _seven_class_templates(129)
    legacy = {
        "kind": "cnn_dummy",
        "labels": list(_LABELS),
        "class_mean_spectra": templates_v1,
        "train_meta": {"n_samples": 10, "nfft": 256},
    }
    loaded_v1, err1 = _load_model(legacy)
    assert err1 is None
    assert loaded_v1["feature_version"] == "v1"
    assert "feature_version" not in loaded_v1["weights"]
    assert "train_meta" not in loaded_v1["weights"]

    v2 = {
        **legacy,
        "train_meta": {"n_samples": 10, "nfft": 256, "feature_version": "v2"},
    }
    loaded_v2, err2 = _load_model(v2)
    assert err2 is None
    assert loaded_v2["feature_version"] == "v2"
    assert "feature_version" not in loaded_v2["weights"]
    assert _model_version("cnn_dummy", loaded_v1["weights"]) == _model_version(
        "cnn_dummy", loaded_v2["weights"]
    )

    bad = {**legacy, "train_meta": {"feature_version": "v99"}}
    loaded_bad, err_bad = _load_model(bad)
    assert loaded_bad is None
    assert err_bad["status"] == "unsupported_model"
    assert "feature_version" in err_bad["note"]


def test_predict_style_legacy_131_model_still_recognized_without_mismatch():
    """R185 验收：旧 131 维模型（无 feature_version 或 feature_version='v1'）仍可识别，
    走 131 维路径而不触发维度不一致回退。"""
    from src.make_spectrogram.make_spectrogram import make_spectrogram
    from src.shared.build_joint_feature import build_joint_feature

    iq = _tone_iq()
    spec = np.asarray(make_spectrogram(iq, nfft=256)["spec"], dtype=np.float64)
    vec_v1 = build_joint_feature(spec.mean(axis=1), spec)
    assert vec_v1.size == 131
    noise_v1 = np.zeros(131, dtype=np.float64)

    for tm in ({"n_samples": 2, "nfft": 256}, {"n_samples": 2, "nfft": 256, "feature_version": "v1"}):
        model = {
            "kind": "cnn_dummy",
            "labels": ["tone", "bandlimited_noise"],
            "class_mean_spectra": {
                "tone": vec_v1.tolist(),
                "bandlimited_noise": noise_v1.tolist(),
            },
            "train_meta": tm,
        }
        res = predict_style(iq, model=model, nfft=256)
        assert res["status"] == "ok"
        assert res["label"] == "tone"
        assert res["features"].get("template_path") is True
        assert "note" not in res["features"]
        assert res == predict_style(iq, model=model, nfft=256)  # 确定性


def test_predict_style_v2_model_134_dims_deterministic_and_gated_uses_iq_on(tmp_path):
    """R185：train_classifier 产出 134 维 v2 模型后，predict_style 确定性识别且 gated 段
    使用 iq_on 算细刻度特征。"""
    from src.make_spectrogram.make_spectrogram import make_spectrogram
    from src.train_classifier.train_classifier import _scoped_profile

    iq_cont = _tone_iq()
    spec_cont = np.asarray(make_spectrogram(iq_cont, nfft=256)["spec"], dtype=np.float64)
    vec_v2 = _scoped_profile(iq_cont, spec_cont, 256)
    assert vec_v2.size == 134

    model = {
        "kind": "cnn_dummy",
        "labels": ["tone", "bandlimited_noise"],
        "class_mean_spectra": {
            "tone": vec_v2.tolist(),
            "bandlimited_noise": np.zeros(134, dtype=np.float64).tolist(),
        },
        "train_meta": {"n_samples": 2, "nfft": 256, "feature_version": "v2"},
    }
    res1 = predict_style(iq_cont, model=model, nfft=256)
    res2 = predict_style(iq_cont, model=model, nfft=256)
    assert res1 == res2
    assert res1["status"] == "ok" and res1["label"] == "tone"
    assert res1["features"]["template_path"] is True

    # 门控录音走 SigMF（256 点）：验证 _predict_one 传给 build_joint_feature 的是 iq_on
    ladder = _r184_ladder_tone_iq()
    meta_path = _write_sigmf_pair(tmp_path, ladder, fs=1_000_000.0)
    res_gated = predict_style(meta_path, model=model, nfft=256)
    assert res_gated["status"] == "ok"
    assert res_gated["gate"] == "gated"
    assert res_gated["label"] == "tone"
    assert res_gated["features"]["template_path"] is True
