"""test_calibrate_confidence：R164（演进轮⑫）置信度校准（temperature scaling）。

用例族（R164 验收①）：
- T=1 退化锚（合成均匀 logits——平坦 NLL 任意 T 同优→锚定 1.0）+ 解析锚
  （2 类 f=0.8 正确率、gap z=logit(0.8)→T*=1 / z=2logit(0.8)→T*=2）；
- 合成过自信 logits→T>1；
- 校准集零交断言（训练索引/考卷清单 run_id 排除——e2e 合成语料）；
- 校准集不足（<6）→TrainError 如实拒；模型缺/无模板→TrainError；
- 模型 calibration 节写回（与 weights/train_meta 平级，_load_model 兼容）。
"""
from __future__ import annotations

import shutil
import json
import os

import numpy as np
import pytest

from src.calibrate_confidence.calibrate_confidence import (
    _fit_temperature,
    _model_templates,
    calibrate_confidence,
)
from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.predict_style.predict_style import _load_model
from src.train_classifier.train_classifier import TrainError, _scoped_profile

_LOGIT_08 = float(np.log(0.8 / 0.2))  # logit(0.8)：80% 正确率的解析锚基


def _two_class_rows(gap: float, n: int = 100, frac_correct: float = 0.8) -> tuple:
    """合成两类 logits：全部样本 logits=(gap, 0)，frac_correct 比例真类=0、
    其余真类=1（模型对 80% 样本以 σ(gap) 置信正确、20% 同置信错误——
    NLL 最优温度解析可解：T*=gap/logit(frac_correct)）。"""
    rows = np.tile([gap, 0.0], (n, 1))
    n_correct = int(round(n * frac_correct))
    y = np.array([0] * n_correct + [1] * (n - n_correct))
    return rows, y


# ---------------------------------------------------------------------------
# ① T=1 退化锚（合成均匀 logits→T≈1）
# ---------------------------------------------------------------------------
def test_fit_temperature_uniform_logits_degenerate_anchor_one():
    """均匀 logits（各类同值）：softmax 与 T 无关——NLL 平坦，任意 T 同优，
    如实返回 T=1 退化锚（不虚报搜索器随机停靠点）。"""
    rows = np.zeros((12, 7))
    y = np.arange(12) % 7
    assert _fit_temperature(rows, y) == 1.0


def test_fit_temperature_well_calibrated_anchor_one():
    """解析锚：正确率 0.8、置信 σ(logit(0.8))=0.8（置信恰等于正确率）→
    T*=gap/logit(0.8)=1.0（精确构造，优化器误差 ~1e-8 量级）。"""
    rows, y = _two_class_rows(_LOGIT_08)
    assert _fit_temperature(rows, y) == pytest.approx(1.0, abs=1e-6)


# ---------------------------------------------------------------------------
# ② 合成过自信 logits→T>1
# ---------------------------------------------------------------------------
def test_fit_temperature_overconfident_logits_shrinks_to_two():
    """过自信：正确率 0.8 而置信 σ(2·logit(0.8))≈0.94 → NLL 最优
    T*=2·logit(0.8)/logit(0.8)=2.0（解析可解锚）。"""
    rows, y = _two_class_rows(2.0 * _LOGIT_08)
    assert _fit_temperature(rows, y) == pytest.approx(2.0, abs=1e-6)


def test_fit_temperature_overconfidence_direction():
    """方向锁：同一正确率下 gap 越大（越过度自信）→ T* 越大（软化越深）。"""
    rows_a, y = _two_class_rows(1.5 * _LOGIT_08)
    rows_b, _ = _two_class_rows(3.0 * _LOGIT_08)
    t_a = _fit_temperature(rows_a, y)
    t_b = _fit_temperature(rows_b, y)
    assert t_a > 1.0 and t_b > t_a


# ---------------------------------------------------------------------------
# ③ e2e 合成语料：校准集零交断言 + calibration 节写回
# ---------------------------------------------------------------------------
def _make_recording(base: str, run_id: str, style: str) -> str:
    """单条 sim 语料：recordings 目录（.sigmf-meta+.sigmf-data cf32）。
    tone=100kHz 单音、bandlimited_noise=带限白噪（频谱可分——类模板可辨）。"""
    rec_dir = os.path.join(base, run_id, "recordings")
    os.makedirs(rec_dir, exist_ok=True)
    fs, n = 1e6, 4096
    t = np.arange(n) / fs
    if style == "tone":
        rng = np.random.default_rng(abs(hash(run_id)) % (2**32))
        phase = rng.uniform(0, 2 * np.pi)
        iq = np.exp(2j * np.pi * 1e5 * t + 1j * phase)
    else:
        rng = np.random.default_rng(abs(hash(run_id)) % (2**32))
        iq = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    np.asarray(iq, dtype=np.complex64).tofile(os.path.join(rec_dir, "rec.sigmf-data"))
    with open(os.path.join(rec_dir, "rec.sigmf-meta"), "w", encoding="utf-8") as fh:
        json.dump({"global": {"sample_rate": fs}, "captures": []}, fh)
    return rec_dir


def _profile_of(rec_dir: str, nfft: int = 256) -> np.ndarray:
    """部署同源特征（门控感知联合向量）——测试内组模板用。"""
    iq = np.fromfile(os.path.join(rec_dir, "rec.sigmf-data"), dtype="<c8")
    spec_res = make_spectrogram(iq, nfft=nfft)
    return _scoped_profile(iq, np.asarray(spec_res["spec"], dtype=np.float64), nfft)


def _build_corpus(tmp_path, n_per_class=5):
    """10 条 sim 语料（tone/bandlimited_noise 各 5）+ 索引/训练索引/考卷清单。

    run_id 布局：cal-0001..cal-0010；训练索引占 0001/0002、考卷清单占 0003
    （三者应零交排除）——校准池=0004..0010 共 7 条（≥6 可校准）。"""
    base = str(tmp_path / "runs")
    entries = []
    for index in range(1, 2 * n_per_class + 1):
        run_id = f"cal-{index:04d}"
        style = "tone" if index <= n_per_class else "bandlimited_noise"
        entries.append(
            {
                "run_id": run_id,
                "path": _make_recording(base, run_id, style),
                "failed": False,
                "backend": "SimBackend",
                "status": "done",
                "style": style,
                "freq_mhz": 100.0,
                "date": "20261116",
            }
        )
    index_path = str(tmp_path / "index.json")
    with open(index_path, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "entries": entries}, fh)
    train_index_path = str(tmp_path / "index_train.json")
    with open(train_index_path, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "version": 1,
                "entries": [
                    {"run_id": "cal-0001", "style": "tone"},
                    {"run_id": "cal-0002", "style": "tone"},
                ],
            },
            fh,
        )
    exam_manifest_path = str(tmp_path / "exam.json")
    with open(exam_manifest_path, "w", encoding="utf-8") as fh:
        json.dump(
            {"held_out": [["tone", "cal-0003"]], "train": []}, fh
        )
    return entries, index_path, train_index_path, exam_manifest_path


def _build_model(tmp_path, entries, name="model.json"):
    """合成模型：类模板=语料特征的类均值（train_classifier local 产物形态——
    顶层 class_mean_spectra+labels+train_meta）。"""
    buckets: dict = {"tone": [], "bandlimited_noise": []}
    for entry in entries:
        buckets[entry["style"]].append(_profile_of(entry["path"]))
    model = {
        "kind": "cnn_dummy",
        "labels": ["tone", "bandlimited_noise"],
        "class_mean_spectra": {
            style: [float(v) for v in np.mean(np.stack(vecs), axis=0)]
            for style, vecs in buckets.items()
        },
        "train_meta": {
            "n_samples": len(entries),
            "nfft": 256,
            "domain": "sim",
            "feature_version": "v2",
        },
    }
    model_path = str(tmp_path / name)
    with open(model_path, "w", encoding="utf-8") as fh:
        json.dump(model, fh)
    return model_path


def _request(tmp_path, model_path, index_path, train_path, exam_path, **over):
    request = {
        "model_path": model_path,
        "index_path": index_path,
        "domain": "sim",
        "train_index_path": train_path,
        "exam_manifest_path": exam_path,
    }
    request.update(over)
    return request


def test_calibrate_confidence_e2e_zero_overlap_and_model_writeback(tmp_path):
    """e2e：校准集与训练索引/考卷清单 run_id 零交（0001-0003 排除）+
    T/ECE 读数返回 + calibration 节写回模型文件（_load_model 兼容加载）。"""
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    model_path = _build_model(tmp_path, entries)

    result = calibrate_confidence(
        _request(tmp_path, model_path, index_path, train_path, exam_path)
    )

    # 返回形状（精确键集）
    assert set(result) == {"T", "ece_before", "ece_after", "cal_ids", "model_path"}
    assert result["model_path"] == model_path
    # 零交断言：校准集不含训练索引/考卷清单 run_id（排除即构造性保证）
    cal_ids = set(result["cal_ids"])
    assert cal_ids == {f"cal-{i:04d}" for i in range(4, 11)}  # 0004..0010 共 7 条
    assert not (cal_ids & {"cal-0001", "cal-0002", "cal-0003"})
    assert result["T"] > 0.0 and np.isfinite(result["T"])
    assert 0.0 <= result["ece_before"] <= 1.0
    assert 0.0 <= result["ece_after"] <= 1.0

    # 模型文件 calibration 节写回（与 weights/train_meta 平级——train 产物
    # 顶层 class_mean_spectra/labels 原样保留）
    with open(model_path, encoding="utf-8") as fh:
        raw = json.load(fh)
    assert set(raw) >= {
        "kind", "labels", "class_mean_spectra", "train_meta", "calibration"
    }
    node = raw["calibration"]
    assert node["T"] == pytest.approx(result["T"])
    assert node["cal_ids"] == result["cal_ids"]
    assert node["n_cal"] == 7
    assert node["domain"] == "sim"
    assert node["ece_before"] == pytest.approx(result["ece_before"])
    # _load_model 兼容：未知顶层键丢弃不破坏加载（模板仍可消费）
    loaded, model_err = _load_model(model_path)
    assert model_err is None and loaded["kind"] == "cnn_dummy"


def test_calibrate_confidence_draw_is_deterministic(tmp_path):
    """抽签纪律（B86 沿）：固定种子确定性洗牌——同语料两次独立校准
    cal_ids 序列逐位一致（可复现）。"""
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    model_a = _build_model(tmp_path, entries, name="model_a.json")
    model_b = _build_model(tmp_path, entries, name="model_b.json")

    result_a = calibrate_confidence(
        _request(tmp_path, model_a, index_path, train_path, exam_path)
    )
    result_b = calibrate_confidence(
        _request(tmp_path, model_b, index_path, train_path, exam_path)
    )
    assert result_a["cal_ids"] == result_b["cal_ids"]
    assert result_a["T"] == pytest.approx(result_b["T"])


def test_calibrate_confidence_domain_filter_excludes_other_backend(tmp_path):
    """域过滤：非目标域条目（B210Backend）不入池——全部条目异域时可用不足拒。"""
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    for entry in entries:
        entry["backend"] = "B210Backend"
    with open(index_path, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "entries": entries}, fh)
    model_path = _build_model(tmp_path, entries)
    with pytest.raises(TrainError, match="校准集不足"):
        calibrate_confidence(
            _request(tmp_path, model_path, index_path, train_path, exam_path)
        )


# ---------------------------------------------------------------------------
# ④ 校准集不足（<6 条）→TrainError 如实拒；模型缺/无模板拒
# ---------------------------------------------------------------------------
def test_calibrate_confidence_insufficient_pool_rejected(tmp_path):
    """可用池 5 条 < 6 下限 → TrainError（reason=insufficient_cal_samples）。"""
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path, n_per_class=3)
    # 6 条语料，0001/0002 训练索引+0003 考卷排除 → 池剩 3 条 < 6
    model_path = _build_model(tmp_path, entries)
    with pytest.raises(TrainError) as excinfo:
        calibrate_confidence(
            _request(tmp_path, model_path, index_path, train_path, exam_path)
        )
    assert excinfo.value.reason == "insufficient_cal_samples"


def test_calibrate_confidence_model_missing_rejected(tmp_path):
    """模型缺（文件不存在）→TrainError（模型缺族如实拒，reason 机器可读）。"""
    _, index_path, train_path, exam_path = _build_corpus(tmp_path)
    with pytest.raises(TrainError) as excinfo:
        calibrate_confidence(
            _request(
                tmp_path,
                str(tmp_path / "nope.json"),
                index_path,
                train_path,
                exam_path,
            )
        )
    assert excinfo.value.reason == "model_unreadable"


def test_calibrate_confidence_model_without_templates_rejected(tmp_path):
    """模型无可消费模板（裸模型）→TrainError（校准需模板路 logits）。"""
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    model_path = str(tmp_path / "bare.json")
    with open(model_path, "w", encoding="utf-8") as fh:
        json.dump({"kind": "cnn_dummy", "labels": ["tone"]}, fh)
    with pytest.raises(TrainError) as excinfo:
        calibrate_confidence(
            _request(tmp_path, model_path, index_path, train_path, exam_path)
        )
    assert excinfo.value.reason == "model_form"


def test_model_templates_weights_form_parsed():
    """weights 内 class_mean_spectra 形态（_load_model 规整前形态）同解析。"""
    raw = {
        "kind": "cnn_dummy",
        "labels": ["tone", "sweep"],
        "weights": {"class_mean_spectra": {"tone": [1.0, 2.0], "sweep": [3.0, 4.0]}},
    }
    parsed = _model_templates(raw)
    assert parsed is not None
    templates, labels, nfft = parsed
    assert set(templates) == {"tone", "sweep"}
    assert labels == ["tone", "sweep"]
    assert nfft == 256  # train_meta 缺省 256（与训练缺省一致）


# ---------------------------------------------------------------------------
# ⑤ request 形状错先拒（ValueError——发射前形状错先例沿）
# ---------------------------------------------------------------------------
def test_calibrate_confidence_request_shape_errors(tmp_path):
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    model_path = _build_model(tmp_path, entries)
    with pytest.raises(ValueError):
        calibrate_confidence("not-a-dict")
    with pytest.raises(ValueError):
        calibrate_confidence(
            _request(tmp_path, "", index_path, train_path, exam_path)
        )
    with pytest.raises(ValueError):
        calibrate_confidence(
            _request(
                tmp_path, model_path, index_path, train_path, exam_path, domain="x"
            )
        )
    with pytest.raises(ValueError):
        calibrate_confidence(
            _request(
                tmp_path, model_path, index_path, train_path, exam_path, cal_size=0
            )
        )


# ---------------------------------------------------------------------------
# ⑥ B92 补审 C1/I2 修复回归：sha 双层零交 + 排除锚 fail-closed + CLI 入口
# ---------------------------------------------------------------------------
def test_calibrate_confidence_sha_layer_excludes_byte_identical_entry(tmp_path):
    """C1 主断言：池内条目与训练条目**字节级相同但 run_id 不同**（B87 实证
    47 组重复形态）→ sha 层排除（修前 run_id 单层放行——真实池 11/12 泄漏）。"""
    import hashlib

    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    model_path = _build_model(tmp_path, entries)
    # cal-0004 的录音字节复制到新 run cal-0004-dup（同字节异 run_id）
    dup_dir = _make_recording(str(tmp_path / "runs"), "cal-0004-dup", "tone")
    src = os.path.join(entries[3]["path"], "rec.sigmf-data")
    shutil.copyfile(src, os.path.join(dup_dir, "rec.sigmf-data"))
    # 训练索引补一条指向 cal-0004 原 path 的条目（sha 层排除源）
    with open(train_path, "r", encoding="utf-8") as fh:
        train_index = json.load(fh)
    train_index["entries"].append(
        {"run_id": "cal-0004-source", "style": "tone", "path": entries[3]["path"]}
    )
    with open(train_path, "w", encoding="utf-8") as fh:
        json.dump(train_index, fh)
    # 池索引追加 dup 条目（run_id 不在训练索引——只可能被 sha 层拦）
    entries.append(
        {
            "run_id": "cal-0004-dup",
            "path": dup_dir,
            "failed": False,
            "backend": "SimBackend",
            "status": "done",
            "style": "tone",
            "freq_mhz": 100.0,
            "date": "20261116",
        }
    )
    with open(index_path, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "entries": entries}, fh)

    result = calibrate_confidence(
        _request(tmp_path, model_path, index_path, train_path, exam_path)
    )
    assert "cal-0004-dup" not in result["cal_ids"]
    assert "cal-0004" not in result["cal_ids"]  # 原 run_id 层排除（训练索引在册）
    # dup 与源字节相同（构造自证）
    assert hashlib.sha256(
        open(os.path.join(dup_dir, "rec.sigmf-data"), "rb").read()).hexdigest() == \
        hashlib.sha256(open(src, "rb").read()).hexdigest()


def test_calibrate_confidence_missing_exclusion_anchor_fails_closed(tmp_path):
    """C1 半项：排除锚缺失 fail-closed（修前缺位静默空集——零交防线在锚点
    缺失的部署上失效）；空排除集须显式写空清单。"""
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    model_path = _build_model(tmp_path, entries)
    with pytest.raises(TrainError) as excinfo:
        calibrate_confidence(
            _request(
                tmp_path, model_path, index_path,
                str(tmp_path / "nonexistent-train.json"), exam_path,
            )
        )
    assert excinfo.value.reason == "exclusion_anchor_missing"
    # 显式空清单=合法（隔离场景诚实形态）
    empty_train = str(tmp_path / "empty_train.json")
    with open(empty_train, "w", encoding="utf-8") as fh:
        json.dump({"entries": []}, fh)
    result = calibrate_confidence(
        _request(tmp_path, model_path, index_path, empty_train, exam_path)
    )
    assert "cal-0001" in result["cal_ids"]  # 空训练排除集只放行训练侧 run_id


def test_calibrate_confidence_cli_entrypoint_runs_and_prints(tmp_path, capsys):
    """I2 修复：python -m 入口可达（修前 cannot be directly executed）——
    main(argv) 真跑合成语料：exit 0+stdout JSON 读数+模型 calibration 节写回。"""
    from src.calibrate_confidence.cli import main

    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    model_path = _build_model(tmp_path, entries)
    rc = main(
        [
            "--model", model_path,
            "--index", index_path,
            "--domain", "sim",
            "--train-index", train_path,
            "--exam-manifest", exam_path,
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"T", "ece_before", "ece_after", "cal_ids", "model_path"}
    with open(model_path, "r", encoding="utf-8") as fh:
        written = json.load(fh).get("calibration")
    assert written is not None and written["T"] == payload["T"]


def test_calibrate_confidence_default_anchors_exclude_observation_exam(tmp_path):
    """B94 门处置③（对抗 F3）：sim 域缺省排除锚含观察考卷清单——主索引整池
    校准时观察考卷条目不得被抽入（修前缺省重跑 cal∩obs 非空且 T 漂移）。"""
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path, n_per_class=8)
    model_path = _build_model(tmp_path, entries)
    # 观察考卷清单锚（缺省形态：与主索引入口同 run 池——被排除的考卷条目）
    obs_path = str(tmp_path / "obs.json")
    with open(obs_path, "w", encoding="utf-8") as fh:
        json.dump({"held_out": [["tone", "cal-0004"], ["tone", "cal-0005"]], "train": []}, fh)
    import src.calibrate_confidence.calibrate_confidence as mod

    defaults_backup = dict(mod._DOMAIN_EXCLUSIONS["sim"])
    mod._DOMAIN_EXCLUSIONS["sim"] = {
        "train_index_path": train_path,
        "exam_manifest_path": exam_path,
        "obs_manifest_path": obs_path,
    }
    try:
        result = calibrate_confidence(
            {"model_path": model_path, "index_path": index_path, "domain": "sim"}
        )
    finally:
        mod._DOMAIN_EXCLUSIONS["sim"] = defaults_backup
    assert "cal-0004" not in result["cal_ids"] and "cal-0005" not in result["cal_ids"]


def test_calibrate_confidence_legacy_v1_model_without_feature_version(tmp_path):
    """R185 兼容：无 feature_version 键的旧版 131 维模板模型仍可正常校准。"""
    entries, index_path, train_path, exam_path = _build_corpus(tmp_path)
    buckets: dict = {"tone": [], "bandlimited_noise": []}
    for entry in entries:
        iq = np.fromfile(os.path.join(entry["path"], "rec.sigmf-data"), dtype="<c8")
        spec = np.asarray(make_spectrogram(iq, nfft=256)["spec"], dtype=np.float64)
        buckets[entry["style"]].append(_scoped_profile(iq, spec, 256, feature_version="v1"))
    model_path = str(tmp_path / "legacy_v1.json")
    with open(model_path, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "kind": "cnn_dummy",
                "labels": ["tone", "bandlimited_noise"],
                "class_mean_spectra": {
                    s: [float(v) for v in np.mean(np.stack(vs), axis=0)]
                    for s, vs in buckets.items()
                },
                "train_meta": {"n_samples": len(entries), "nfft": 256, "domain": "sim"},
            },
            fh,
        )
    result = calibrate_confidence(
        _request(tmp_path, model_path, index_path, train_path, exam_path)
    )
    assert result["T"] > 0.0 and np.isfinite(result["T"])
    assert len(result["cal_ids"]) == 7
