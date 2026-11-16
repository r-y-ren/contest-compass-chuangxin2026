"""R164·域三十七 predict_style cal_conf 键用例：模型 calibration 节（T）→
模板路结果行附 cal_conf=softmax(logits/T)。

- 有/无 calibration 节两态（无节不落键——存量模型零变）；
- T=1 退化锚：cal_conf==conf 逐位（同式同输入复算）；
- T≠1：cal_conf 与独立换算的 softmax(logits/T) top-1 一致、conf 保留未校准
  原值、confidence_note 改写已校准口径；
- 规则路（裸模型）即便带 calibration 节也不落 cal_conf（仅模板路口径）。
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pytest

from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.predict_style.predict_style import (
    _calibration_temperature,
    predict_style,
)
from src.shared.build_joint_feature import build_joint_feature

#: 合成单音（恒包络——duty_on=1.0 全段 scope，特征确定可复算）。
_FS = 1e6
_NFFT = 256


def _tone_iq(freq_hz: float = 1e5, n: int = 4096) -> np.ndarray:
    t = np.arange(n) / _FS
    return np.exp(2j * np.pi * freq_hz * t)


def _profile_of(iq: np.ndarray) -> np.ndarray:
    """与 _predict_one 模板路同式特征（全段 scope：恒包络无门控）。"""
    spec_res = make_spectrogram(iq, nfft=_NFFT)
    spec = np.asarray(spec_res["spec"], dtype=np.float64)
    return build_joint_feature(spec.mean(axis=1), spec)


def _template_model(profile: np.ndarray, temperature=None, sweep_gap=10.0) -> dict:
    """模板模型：真类 tone 模板=待测特征本体（距离 0）、sweep 模板=逐元偏移
    sweep_gap（欧氏距离=sweep_gap·√维度——logit 差确定可独立换算）。"""
    model = {
        "kind": "cnn_dummy",
        "labels": ["tone", "sweep"],
        "class_mean_spectra": {
            "tone": [float(v) for v in profile],
            "sweep": [float(v) + sweep_gap for v in profile],
        },
    }
    if temperature is not None:
        model["calibration"] = {"T": temperature}
    return model


def _expected_conf(gap: float, temperature: float = 1.0) -> float:
    """两类 softmax top-1 期望（logits=[0, −gap/√dim]/T——与部署 RMS 归一同式）。"""
    dim = _NFFT // 2 + 1 + 2  # 联合向量维度（谱+轨迹两键）
    logit_gap = -gap * math.sqrt(dim) / math.sqrt(dim)  # = −gap（RMS 归一消 √dim）
    logits = np.array([0.0, logit_gap]) / temperature
    exp = np.exp(logits - logits.max())
    return float(exp.max() / exp.sum())


def test_template_path_without_calibration_no_cal_conf_key():
    """无 calibration 节 → 结果行不落 cal_conf 键（存量模型零变）+ note 未校准。"""
    iq = _tone_iq()
    row = predict_style(iq, model=_template_model(_profile_of(iq)), nfft=_NFFT)
    assert row["status"] == "ok" and row["label"] == "tone"
    assert "cal_conf" not in row
    assert "未校准" in row["features"]["confidence_note"]


def test_template_path_calibration_t_one_cal_conf_equals_conf_bitwise():
    """T=1 退化锚：cal_conf==conf 逐位（同式同输入——softmax(z/1) 位级一致）。"""
    iq = _tone_iq()
    row = predict_style(
        iq, model=_template_model(_profile_of(iq), temperature=1.0), nfft=_NFFT
    )
    assert row["status"] == "ok" and row["label"] == "tone"
    assert "cal_conf" in row
    assert row["cal_conf"] == row["confidence"]  # 逐位（float == 位级相等）


def test_template_path_calibration_t_two_cal_conf_rescaled():
    """T=2：cal_conf=softmax(logits/2) top-1（独立换算一致）、conf 保留未校准
    原值、note 改写已校准口径（原 conf 保留并注）。"""
    iq = _tone_iq()
    profile = _profile_of(iq)
    gap = 10.0  # sweep 模板逐元偏移 → 欧氏距离=10·√dim → RMS 归一 logit 差=10
    row = predict_style(
        iq, model=_template_model(profile, temperature=2.0, sweep_gap=gap),
        nfft=_NFFT,
    )
    assert row["status"] == "ok" and row["label"] == "tone"
    assert row["confidence"] == pytest.approx(_expected_conf(gap, 1.0))
    assert row["cal_conf"] == pytest.approx(_expected_conf(gap, 2.0))
    assert row["cal_conf"] < row["confidence"]  # 软化：T>1 置信降温
    assert "已校准" in row["features"]["confidence_note"]
    assert "T=2" in row["features"]["confidence_note"]


def test_template_path_calibration_node_with_bad_t_defaults_one():
    """calibration 节在而 T 缺/非法（负数/字符串/bool）→ 缺省 1.0（cal_conf==
    conf 逐位）——节在即落键、T 域缺省退化。"""
    iq = _tone_iq()
    profile = _profile_of(iq)
    for bad_t in (None, -1.0, "hot", True):
        row = predict_style(
            iq,
            model=_template_model(profile, temperature=None) | {
                "calibration": {"T": bad_t}
            },
            nfft=_NFFT,
        )
        assert row["status"] == "ok"
        assert row["cal_conf"] == row["confidence"]


def test_rule_path_bare_model_with_calibration_node_no_cal_conf():
    """规则路（裸模型无模板）即便带 calibration 节也不落 cal_conf——键仅
    模板路口径（规则路无 logits 可缩放）。"""
    iq = _tone_iq()
    model = {
        "kind": "cnn_dummy",
        "labels": ["tone", "sweep"],
        "calibration": {"T": 2.0},
    }
    row = predict_style(iq, model=model, nfft=_NFFT)
    assert row["status"] == "ok" and row["recognized"] is True
    assert "cal_conf" not in row
    assert "无模板数据" in row["features"]["note"]


def test_model_file_calibration_node_loaded(tmp_path):
    """模型文件路径形态：顶层 class_mean_spectra+calibration 节 JSON →
    _load_model 透出校准节（cal_conf 落键）；model_version 不含校准指纹
    （calibration 不入 weights 哈希——同模型去节/带节版本串一致）。"""
    iq = _tone_iq()
    profile = _profile_of(iq)
    model_path = str(tmp_path / "model_cal.json")
    with open(model_path, "w", encoding="utf-8") as fh:
        json.dump(_template_model(profile, temperature=3.0), fh)
    row = predict_style(iq, model=model_path, nfft=_NFFT)
    assert row["status"] == "ok"
    assert row["cal_conf"] == pytest.approx(_expected_conf(10.0, 3.0))

    bare_path = str(tmp_path / "model_bare.json")
    with open(bare_path, "w", encoding="utf-8") as fh:
        json.dump(_template_model(profile), fh)
    row_bare = predict_style(iq, model=bare_path, nfft=_NFFT)
    assert row_bare["model_version"] == row["model_version"]  # 校准不入指纹


def test_calibration_temperature_unit_variants():
    """_calibration_temperature 直测：无节/非 dict 节→None；T 合法→值；
    T 缺/非法（负/字符串/bool）→1.0。"""
    assert _calibration_temperature({}) is None
    assert _calibration_temperature({"calibration": "junk"}) is None
    assert _calibration_temperature({"calibration": []}) is None
    assert _calibration_temperature({"calibration": {}}) == 1.0
    assert _calibration_temperature({"calibration": {"T": 2.5}}) == 2.5
    assert _calibration_temperature({"calibration": {"T": 0.05}}) == 0.05
    assert _calibration_temperature({"calibration": {"T": -1.0}}) == 1.0
    assert _calibration_temperature({"calibration": {"T": float("nan")}}) == 1.0
    assert _calibration_temperature({"calibration": {"T": True}}) == 1.0
