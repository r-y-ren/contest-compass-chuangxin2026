"""R151·域三十五识别链域感知与域模型分派验收（B85）：

- 域分派族（tmp models_dir 注入法——resolve_domain_model.resolve_models_dir 打向
  tmp，真 fn_work/models 零触碰）：dataset query 路 sim 条目→domain='sim' 且真
  消费 sim 域文件；B210 条目→domain='b210' 且消费真机域文件；backend 缺失→
  undetermined+note（不加载任何域模型——真机域缺省文件在位不消费，B84 保守
  口径）；sim 域文件缺失→no_model+domain='sim'+note"sim 域模型未在库"。
- _from_sigmf jam:backend 含/不含/小写形三形透出；_from_dataset_query 条目
  backend 直取透出；str 直给路分派（jam:backend 语境）；批量+None 逐源分派。
- 显式 model（dict/str）零扰动断言：改前基线（2026-11-09 实跑留值，
  /tmp/b85_baseline/explicit_baseline.json 采集口径）逐位对照——含 model=None
  裸 IQ 形态（不分派，R32 no_model 口径逐位同）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pytest

import src.shared.resolve_domain_model as rdm_module
from src.index_dataset.index_dataset import index_dataset
from src.predict_style.predict_style import _from_dataset_query, _from_sigmf, predict_style

_LABELS = [
    "tone",
    "sweep",
    "chirp",
    "bandlimited_noise",
    "partial_band",
    "pulse",
    "composite",
]

_BARE = {"kind": "cnn_dummy", "labels": list(_LABELS)}


def _tone_iq(n=4096):
    """0.1fs 单音（已知 tone 样本——tmp 录音内容）。"""
    return np.exp(1j * 2.0 * np.pi * 0.1 * np.arange(n)).astype(np.complex64)


def _template_model(vec_by_label):
    """tmp 域模型（模板路形态——每类独立向量，指纹随内容唯一）。"""
    return {
        "kind": "cnn_dummy",
        "labels": list(_LABELS),
        "weights": {
            "class_mean_spectra": {
                label: list(vec) + [0.0, 0.0]  # R142 联合维度尾两键
                for label, vec in vec_by_label.items()
            }
        },
    }


def _tone_template_vec(nbins=129):
    """V 形谷模板（峰在两端）——与平铺模板在 z-score 形状域可分。"""
    return np.abs(np.arange(nbins, dtype=np.float64) - (nbins - 1) / 2.0)


def _flat_template_vec(nbins=129):
    return np.full(nbins, 10.0)


def _make_run(runs_root, run_id, *, backend="SimBackend", style="tone"):
    """造带 SigMF 录音对的运行目录+result.json 标注（无 jam:backend——query 路域
    语境=索引条目 backend 字段直取）。"""
    rec_dir = os.path.join(str(runs_root), run_id, "recordings")
    os.makedirs(rec_dir, exist_ok=True)
    iq = _tone_iq()
    np.asarray(iq, dtype=np.complex64).tofile(os.path.join(rec_dir, "rec.sigmf-data"))
    meta = {
        "global": {
            "core:sample_rate": 1e6,
            "core:datatype": "cf32_le",
            "core:num_samples": int(iq.size),
        },
        "captures": [{"core:sample_start": 0}],
        "annotations": [],
    }
    with open(os.path.join(rec_dir, "rec.sigmf-meta"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    result = {"status": "done", "style": style, "freq_mhz": 100.0, "date": run_id[:8]}
    if backend is not None:
        result["backend"] = backend
    with open(
        os.path.join(str(runs_root), run_id, "result.json"), "w", encoding="utf-8"
    ) as fh:
        json.dump(result, fh)
    return rec_dir


def _rebuild_and_chdir(tmp_path, runs_root, monkeypatch):
    """rebuild 到 tmp 缺省索引落点并 chdir（query 路缺省相对索引解析进 tmp）。"""
    index_dataset(
        "rebuild",
        index_path=str(tmp_path / "fn_work" / "dataset" / "index.json"),
        runs_root=str(runs_root),
    )
    monkeypatch.chdir(tmp_path)


def _inject_models_dir(tmp_path, monkeypatch, *, sim=None, b210=None):
    """tmp models_dir 注入（R151 测试隔离法——不写真 fn_work/models）：预置
    sim/b210 域模型文件并把 resolve_domain_model 的 resolve_models_dir 打向 tmp。"""
    models_dir = tmp_path / "injected-models"
    models_dir.mkdir(exist_ok=True)
    if sim is not None:
        (models_dir / "style_classifier_sim.json").write_text(
            json.dumps(sim), encoding="utf-8"
        )
    if b210 is not None:
        (models_dir / "style_classifier.json").write_text(
            json.dumps(b210), encoding="utf-8"
        )
    monkeypatch.setattr(rdm_module, "resolve_models_dir", lambda: models_dir)
    return models_dir


# ---- R151 验收①：dataset query 路域分派族 ----


def test_r151_query_sim_entry_consumes_sim_domain_model(tmp_path, monkeypatch):
    """①a sim 条目（query {'backend':'SimBackend'}）+model=None → domain='sim' 且
    **真消费** tmp 注入的 sim 域文件——model_version 与同内容显式 dict 模型逐位同
    （指纹=内容消费证明）；b210 域文件同时在位（不同向量）指纹不同——分派没拿错
    文件；真 fn_work/models 全程零触碰（resolve_models_dir 打向 tmp）。"""
    runs_root = tmp_path / "runs"
    _make_run(runs_root, "20260101-000001", backend="SimBackend")
    _rebuild_and_chdir(tmp_path, runs_root, monkeypatch)
    sim_model = _template_model(
        {"tone": _tone_template_vec(), "bandlimited_noise": _flat_template_vec()}
    )
    b210_model = _template_model(
        {"tone": _flat_template_vec(), "bandlimited_noise": _tone_template_vec()}
    )
    _inject_models_dir(tmp_path, monkeypatch, sim=sim_model, b210=b210_model)

    row = predict_style({"backend": "SimBackend"}, model=None)
    explicit = predict_style(_tone_iq(), model=json.loads(json.dumps(sim_model)))
    explicit_b210 = predict_style(_tone_iq(), model=json.loads(json.dumps(b210_model)))
    assert row["status"] == "ok" and row["recognized"] is True
    assert row["domain"] == "sim"
    assert row["features"]["template_path"] is True  # 模板路真走（消费的是模型内容）
    assert row["model_version"] == explicit["model_version"]  # 真消费：指纹逐位同
    assert row["model_version"] != "cnn_dummy-dummy"
    assert row["model_version"] != explicit_b210["model_version"]  # 未误拿 b210 域文件


def test_r151_query_sim_entry_missing_sim_model_no_model_with_domain(
    tmp_path, monkeypatch
):
    """①b sim 条目+model=None+sim 域文件缺失（B86 训练落库前缺省态）→ 沿既有
    no_model 口径+domain='sim'+note 指名"sim 域模型未在库"（不阻塞）；真机域
    style_classifier.json 单独在位不消费（域隔离真身——B82 域分离题源）。"""
    runs_root = tmp_path / "runs"
    _make_run(runs_root, "20260101-000001", backend="SimBackend")
    _rebuild_and_chdir(tmp_path, runs_root, monkeypatch)
    _inject_models_dir(
        tmp_path, monkeypatch, b210=_template_model({"tone": _flat_template_vec()})
    )  # 仅真机域文件在位

    row = predict_style({"backend": "SimBackend"}, model=None)
    assert row["status"] == "no_model" and row["recognized"] is False
    assert row["domain"] == "sim"  # 域语境如实（no_model 行同附）
    assert "sim 域模型未在库" in row["note"]
    assert "style_classifier_sim.json" in row["note"]


def test_r151_query_b210_entry_consumes_b210_model(tmp_path, monkeypatch):
    """①c B210 条目（query {'backend':'B210Backend'}）+model=None → domain='b210'
    且真消费 tmp 注入的真机域文件（指纹=同内容显式 dict 逐位同）；sim 文件同时在
    位指纹不同——不误拿。"""
    runs_root = tmp_path / "runs"
    _make_run(runs_root, "20260101-000002", backend="B210Backend")
    _rebuild_and_chdir(tmp_path, runs_root, monkeypatch)
    b210_model = _template_model(
        {"tone": _tone_template_vec(), "bandlimited_noise": _flat_template_vec()}
    )
    sim_model = _template_model(
        {"tone": _flat_template_vec(), "bandlimited_noise": _tone_template_vec()}
    )
    _inject_models_dir(tmp_path, monkeypatch, sim=sim_model, b210=b210_model)

    row = predict_style({"backend": "B210Backend"}, model=None)
    explicit = predict_style(_tone_iq(), model=json.loads(json.dumps(b210_model)))
    explicit_sim = predict_style(_tone_iq(), model=json.loads(json.dumps(sim_model)))
    assert row["status"] == "ok" and row["recognized"] is True
    assert row["domain"] == "b210"
    assert row["model_version"] == explicit["model_version"]
    assert row["model_version"] != explicit_sim["model_version"]


def test_r151_query_entry_backend_missing_undetermined_no_model(
    tmp_path, monkeypatch
):
    """①d backend 缺失（result.json 无 backend 键→索引条目缺字段）→ domain 推断
    undetermined：**不加载任何域模型**（真机域缺省文件在位不消费——B84 build_report
    Ruling 保守口径同款：防无域语境误消费在库真机模板），no_model+域未定 note 不抛
    不拒；undetermined 不落 domain 键（无域语境不虚构——推断归上游语境，如
    infer_style_entry 的 setdefault 透传）。"""
    runs_root = tmp_path / "runs"
    _make_run(runs_root, "20260101-000003", backend=None)  # result.json 无 backend 键
    _rebuild_and_chdir(tmp_path, runs_root, monkeypatch)
    _inject_models_dir(
        tmp_path, monkeypatch, b210=_template_model({"tone": _flat_template_vec()})
    )  # 真机域文件在位——不消费即证明

    row = predict_style({"style": "tone"}, model=None)
    assert row["status"] == "no_model" and row["recognized"] is False
    assert "域未定" in row["note"] and "不阻塞" in row["note"]
    assert "domain" not in row  # undetermined 不落键（上游语境推断不覆写）


# ---- _from_sigmf/_from_dataset_query 透出直测（R151 验收①含/不含两形） ----


def _write_sigmf_pair(directory, iq, jam_backend=None):
    os.makedirs(directory, exist_ok=True)
    np.asarray(iq, dtype=np.complex64).tofile(os.path.join(directory, "rec.sigmf-data"))
    glob = {
        "core:sample_rate": 1e6,
        "core:datatype": "cf32_le",
        "core:num_samples": int(np.asarray(iq).size),
    }
    if jam_backend is not None:
        glob["jam:backend"] = jam_backend
    meta = {"global": glob, "captures": [{"core:sample_start": 0}], "annotations": []}
    meta_path = os.path.join(directory, "rec.sigmf-meta")
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    return meta_path


@pytest.mark.parametrize(
    "jam,expected",
    [("sim", "sim"), ("b210", "b210"), ("SimBackend", "SimBackend"), (None, None)],
)
def test_r151_from_sigmf_jam_backend_forms(tmp_path, jam, expected):
    """②a _from_sigmf jam:backend 含（sim/b210 小写形、类名形原样）/不含（None）
    四形透出——R140 全块拼接与摘要零变（#blocks[1/4096] 在位、无失败行）。"""
    meta = _write_sigmf_pair(str(tmp_path / f"rec_{jam}"), _tone_iq(), jam_backend=jam)
    iq, summary, backend, fail = _from_sigmf(meta)
    assert fail is None
    assert int(iq.size) == 4096
    assert "#blocks[1/4096]" in summary
    assert backend == expected


def test_r151_from_sigmf_bad_meta_backend_none(tmp_path):
    """②b 坏 SigMF（data 缺）→ bad_iq 失败行原样（R140 错误语义零变）+backend=None
    （meta 不可解析即无域语境可言）。"""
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
    iq, summary, backend, fail = _from_sigmf(str(meta_only))
    assert fail is not None and fail["status"] == "bad_iq"
    assert backend is None
    assert int(iq.size) == 0


def test_r151_from_dataset_query_backend_passthrough(tmp_path, monkeypatch):
    """②c _from_dataset_query 条目 backend 直取透出：SimBackend 条目→'SimBackend'
    （索引条目形原样——resolve_domain_model 归一映射）；backend 缺失条目→None。"""
    runs_root = tmp_path / "runs"
    _make_run(runs_root, "20260101-000004", backend="SimBackend")
    _rebuild_and_chdir(tmp_path, runs_root, monkeypatch)
    iq, summary, backend, fail = _from_dataset_query({"backend": "SimBackend"})
    assert fail is None and backend == "SimBackend"

    runs_root2 = tmp_path / "runs2"
    _make_run(runs_root2, "20260101-000005", backend=None)
    index_dataset(
        "rebuild",
        index_path=str(tmp_path / "fn_work" / "dataset" / "index.json"),
        runs_root=str(runs_root2),
    )
    iq2, _summary2, backend2, fail2 = _from_dataset_query({"style": "tone"})
    assert fail2 is None and backend2 is None  # 条目缺 backend 字段→None


# ---- str 直给路（jam:backend 语境）分派 + 批量逐源分派 ----


def test_r151_sigmf_path_dispatch_sim_and_undetermined(tmp_path, monkeypatch):
    """③ str 直给路分派：jam:backend='sim' 的 meta+model=None → domain='sim'+真消费
    sim 域文件（tmp 注入）；同内容 meta 无 jam:backend → undetermined 不加载
    （no_model+域未定，真机文件在位不消费）——B84 infer_style_entry 留注的
    sigmf_path 直给路域语境自此由 _from_sigmf 透出自动生效。"""
    sim_model = _template_model(
        {"tone": _tone_template_vec(), "bandlimited_noise": _flat_template_vec()}
    )
    _inject_models_dir(
        tmp_path, monkeypatch, sim=sim_model, b210=sim_model
    )  # b210 同内容（undetermined 不加载与文件内容无关）
    meta_sim = _write_sigmf_pair(str(tmp_path / "rec_sim"), _tone_iq(), jam_backend="sim")
    meta_nb = _write_sigmf_pair(str(tmp_path / "rec_nb"), _tone_iq())

    row_sim = predict_style(meta_sim, model=None)
    assert row_sim["status"] == "ok"
    assert row_sim["domain"] == "sim"
    explicit = predict_style(_tone_iq(), model=json.loads(json.dumps(sim_model)))
    assert row_sim["model_version"] == explicit["model_version"]  # 真消费

    row_nb = predict_style(meta_nb, model=None)
    assert row_nb["status"] == "no_model"
    assert "域未定" in row_nb["note"]
    assert "domain" not in row_nb


def test_r151_batch_none_model_per_source_dispatch(tmp_path, monkeypatch):
    """④ 批量+model=None → 逐源分派（各源域可异）：[jam:backend='b210' meta,
    裸 ndarray] → [ok+domain='b210'（tmp 真机文件消费）, no_model（裸 IQ 无域
    语境不分派——R32 口径）]；批量显式 model 路不受影响（零扰动族承载）。"""
    b210_model = _template_model(
        {"tone": _tone_template_vec(), "bandlimited_noise": _flat_template_vec()}
    )
    _inject_models_dir(tmp_path, monkeypatch, b210=b210_model)
    meta_b210 = _write_sigmf_pair(
        str(tmp_path / "rec_b210"), _tone_iq(), jam_backend="b210"
    )
    rows = predict_style([meta_b210, _tone_iq()], model=None)
    assert isinstance(rows, list) and len(rows) == 2
    assert rows[0]["status"] == "ok" and rows[0]["domain"] == "b210"
    assert rows[1]["status"] == "no_model" and "domain" not in rows[1]


# ---- 显式 model 零扰动断言（R151 验收①末项：输出与改前逐位同） ----

#: 改前基线（2026-11-09 实跑留值，采集口径 /tmp/b85_baseline/capture_baseline.py：
#: B85 动手前 predict_style 输出 JSON 原文；tmp 路径归一化 <TMP>）。断言=改后
#: 同输入重建输出逐位相等（含 model=None 裸 IQ 形态——不分派路径）。
#: 〔R184·域四十二 2026-11-26 重采：结果行增 'gate'／'gate_duty' 两键（ok 行
#: 恒有）；门控三态按块功率门判定——gated_tone_pulse（周期 200 样本短于块长
#: 256，块平均下不呈现通断）与 wide_noise（Rayleigh 起伏不再被切碎）均判
#: contiguous、不进门控段内分支（不再扩 gated／on_ratio／on_segments 三键），而
#: 规则路脉冲判据保持逐点包络四键，故 gated_tone_pulse 仍判 pulse@0.83739。
#: 失败行与其余 ok 行逐键不变。〕
_EXPLICIT_BASELINE = {
    "explicit_dict_bare__tone_ndarray": {
        "status": "ok",
        "recognized": True,
        "label": "tone",
        "confidence": 0.9434883720930233,
        "model_version": "cnn_dummy-dummy",
        "features": {
            "centroid_hz": 0.20000000054352945,
            "bandwidth_3db": 0.015503875968992248,
            "note": "无模板数据（裸模型缺 weights/class_mean_spectra），回退规则路",
        },
        "iq_source": "ndarray:complex64[4096]",
        "gate": "contiguous",
        "gate_duty": 0.0,
    },
    "explicit_dict_bare__gated_tone_pulse": {
        "status": "ok",
        "recognized": True,
        "label": "pulse",
        "confidence": 0.83739013671875,
        "model_version": "cnn_dummy-dummy",
        "features": {
            "centroid_hz": 0.2040384512371366,
            "bandwidth_3db": 0.031007751937984496,
            "note": "无模板数据（裸模型缺 weights/class_mean_spectra），回退规则路",
        },
        "iq_source": "ndarray:complex64[8192]",
        "gate": "contiguous",
        "gate_duty": 0.0,
    },
    "explicit_str_file__wide_noise": {
        "status": "ok",
        "recognized": True,
        "label": "bandlimited_noise",
        "confidence": 0.8369823961353611,
        "model_version": "cnn_dummy-dummy",
        "features": {
            "centroid_hz": 0.09712114579365097,
            "bandwidth_3db": 0.20155038759689922,
            "note": "无模板数据（裸模型缺 weights/class_mean_spectra），回退规则路",
        },
        "iq_source": "ndarray:complex64[8192]",
        "gate": "contiguous",
        "gate_duty": 0.0,
    },
    "explicit_dict_template__tone_nfft64": {
        "status": "ok",
        "recognized": True,
        "label": "tone",
        "confidence": 0.9999999999994842,
        "model_version": "cnn_dummy-8bf9e9f1",
        "features": {
            "centroid_hz": 0.20000020888596193,
            "bandwidth_3db": 0.06060606060606061,
            "confidence_note": (
                "未校准分数（softmax over negative distances；校准需独立校准集，留远期）"
            ),
            "template_path": True,
        },
        "iq_source": "ndarray:complex64[4096]",
        "gate": "contiguous",
        "gate_duty": 0.0,
    },
    "explicit_dict_bare__sigmf_tone": {
        "status": "ok",
        "recognized": True,
        "label": "tone",
        "confidence": 0.9434883720930233,
        "model_version": "cnn_dummy-dummy",
        "features": {
            "centroid_hz": 0.20000000054352945,
            "bandwidth_3db": 0.015503875968992248,
            "note": "无模板数据（裸模型缺 weights/class_mean_spectra），回退规则路",
        },
        "iq_source": "sigmf:<TMP>/sigmf_tone/rec.sigmf-meta#blocks[1/4096]",
        "gate": "contiguous",
        "gate_duty": 0.0,
    },
    "explicit_str_file__broken_sigmf": {
        "status": "bad_iq",
        "recognized": False,
        "note": "SigMF 读取失败: SigMF 数据文件不存在: <TMP>/half.sigmf-data",
        "iq_source": "sigmf:<TMP>/half.sigmf-meta",
    },
    "explicit_weights_missing_cms__tone": {
        "status": "ok",
        "recognized": True,
        "label": "tone",
        "confidence": 0.9434883720930233,
        "model_version": "cnn_dummy-dbde1ff5",
        "features": {
            "centroid_hz": 0.20000000054352945,
            "bandwidth_3db": 0.015503875968992248,
            "note": "模板路缺合规 class_mean_spectra，回退规则路",
        },
        "iq_source": "ndarray:complex64[4096]",
        "gate": "contiguous",
        "gate_duty": 0.0,
    },
    "none_model__tone_ndarray": {
        "status": "no_model",
        "recognized": False,
        "note": "未识别（无模型）——不阻塞主流程",
    },
    "explicit_dict_bare__zero_iq_no_signal": {
        "status": "no_signal",
        "recognized": False,
        "note": "不可识别（无信号）：录音中未检出可识别发射段",
        "iq_source": "ndarray:complex64[4096]",
    },
}


def _wide_noise_iq():
    rng = np.random.default_rng(7)
    n = 8192
    white = rng.standard_normal(n) + 1j * rng.standard_normal(n)
    spec = np.fft.fft(white)
    freqs = np.fft.fftfreq(n, d=1.0 / 1e6)
    return np.fft.ifft(spec * (np.abs(freqs) < 100e3)).astype(np.complex64)


def _gated_tone_iq(duty=0.25, period=200, n=8192, freq=0.1):
    idx = np.arange(n)
    on = (idx % period) < int(round(duty * period))
    return (np.exp(1j * 2.0 * np.pi * freq * idx) * on).astype(np.complex64)


def _norm_tmp(row, tmp):
    """tmp 路径归一化（iq_source/note 含绝对路径——与基线采集口径同款替换）。"""
    if isinstance(row, list):
        return [_norm_tmp(item, tmp) for item in row]
    out = dict(row)
    for key in ("iq_source", "note"):
        if isinstance(out.get(key), str):
            out[key] = out[key].replace(str(tmp), "<TMP>")
    return out


def test_r151_explicit_model_zero_perturbation_bit_identical(tmp_path):
    """⑤ 显式 model（dict/str）+model=None 裸 IQ 形态 → 输出与基线**逐位同**（基线
    按 R184 重采：行增 gate／gate_duty 两键，见 _EXPLICIT_BASELINE 注），
    （9 形态：裸 dict 规则路两 IQ/str 文件路/模板路 dict/SigMF 显式/坏 SigMF/
    非合规 weights 回退/裸 IQ+None 不分派/全零 no_signal——零扰动断言承载：
    R151 分派只在 model=None+str/dict 源开，其余路径行结构含 domain 键零出现）。"""
    tmpl_model = {
        "kind": "cnn_dummy",
        "labels": list(_LABELS),
        "weights": {
            "class_mean_spectra": {
                label: np.concatenate(
                    [np.full(33, -90.0), [0.0, 0.0]]
                )  # R142 联合维度
                for label in _LABELS
            }
        },
    }
    tone_vec = np.concatenate([np.full(33, -60.0), [0.0, 0.0]])
    tone_vec[6] = 0.0
    tmpl_model["weights"]["class_mean_spectra"]["tone"] = tone_vec

    model_file = tmp_path / "model_file.json"
    model_file.write_text(json.dumps(_BARE), encoding="utf-8")
    meta_tone = _write_sigmf_pair(str(tmp_path / "sigmf_tone"), _tone_iq())
    bad_meta = tmp_path / "half.sigmf-meta"
    bad_meta.write_text(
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

    cases = {
        "explicit_dict_bare__tone_ndarray": predict_style(
            _tone_iq(), model=dict(_BARE)
        ),
        "explicit_dict_bare__gated_tone_pulse": predict_style(
            _gated_tone_iq(), model=dict(_BARE)
        ),
        "explicit_str_file__wide_noise": predict_style(
            _wide_noise_iq(), model=str(model_file)
        ),
        "explicit_dict_template__tone_nfft64": predict_style(
            _tone_iq(), model=tmpl_model, nfft=64
        ),
        "explicit_dict_bare__sigmf_tone": predict_style(meta_tone, model=dict(_BARE)),
        "explicit_str_file__broken_sigmf": predict_style(str(bad_meta), model=str(model_file)),
        "explicit_weights_missing_cms__tone": predict_style(
            _tone_iq(),
            model={
                "kind": "cnn_dummy",
                "labels": list(_LABELS),
                "weights": {"dense": [[0.1, 0.2]]},
            },
        ),
        "none_model__tone_ndarray": predict_style(_tone_iq(), model=None),
        "explicit_dict_bare__zero_iq_no_signal": predict_style(
            np.zeros(4096, dtype=np.complex64), model=dict(_BARE)
        ),
    }
    assert set(cases) == set(_EXPLICIT_BASELINE)
    for name, row in cases.items():
        assert _norm_tmp(row, tmp_path) == _EXPLICIT_BASELINE[name], name


def test_r151_explicit_batch_model_shared_once_bit_identical(tmp_path):
    """⑤b 批量+显式 model → 逐源结果与基线逐位同（基线按 R184 重采；批量清单三行 ok/no_iq/ok——
    基线 explicit_dict_bare__batch 原文；模型只载入一次共享的既有口径不变）。"""
    baseline = [
        {
            "status": "ok",
            "recognized": True,
            "label": "tone",
            "confidence": 0.9434883720930233,
            "model_version": "cnn_dummy-dummy",
            "features": {
                "centroid_hz": 0.20000000054352945,
                "bandwidth_3db": 0.015503875968992248,
                "note": "无模板数据（裸模型缺 weights/class_mean_spectra），回退规则路",
            },
            "iq_source": "ndarray:complex64[4096]",
            "gate": "contiguous",
            "gate_duty": 0.0,
        },
        {
            "status": "no_iq",
            "recognized": False,
            "note": "iq_source 为 None（无输入段）",
            "iq_source": "None",
        },
        {
            "status": "ok",
            "recognized": True,
            "label": "bandlimited_noise",
            "confidence": 0.8369823961353611,
            "model_version": "cnn_dummy-dummy",
            "features": {
                "centroid_hz": 0.09712114579365097,
                "bandwidth_3db": 0.20155038759689922,
                "note": "无模板数据（裸模型缺 weights/class_mean_spectra），回退规则路",
            },
            "iq_source": "ndarray:complex64[8192]",
            "gate": "contiguous",
            "gate_duty": 0.0,
        },
    ]
    rows = predict_style([_tone_iq(), None, _wide_noise_iq()], model=dict(_BARE))
    assert rows == baseline


def test_batch_none_bare_iq_rows_keep_r32_short_note(tmp_path):
    """⑤c B85 批间门 F1 回归锁：批量+model=None 的**裸 IQ 元素**沿 R32 短 note
    （无"域未定+真机缺省路径"长 note）——与改前（ffc6d9c^）批量/单源两路逐位同；
    str/dict 元素照常域分派（混批各走各路）。"""
    import numpy as np
    from src.predict_style.predict_style import predict_style
    tone = np.exp(2j * np.pi * 0.10 * np.arange(4096))
    rows = predict_style([tone, None], model=None)
    assert rows[1]["status"] == "no_model"
    note = rows[1].get("note", "")
    assert "识别域未定" not in note and "真机域缺省模型不加载" not in note, note
    assert note == "未识别（无模型）——不阻塞主流程", note  # R32 原文
    assert "domain" not in rows[1]  # 裸 IQ 无域语境不落键
