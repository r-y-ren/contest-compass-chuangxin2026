"""train_classifier 对抗单测：tmp_path+合成谱特征数据集（index_dataset register 造条目+临时 SigMF cf32 单音/噪声对）——slug=train_classifier；远程路径全 mock 不触真 subprocess。

走查 C1+I4 追加（2026-10-15）：跳段归因分列（style 缺失 vs 段长/数据不可读）
单测 + record:true 真产物（manage_run 全生命周期落盘）→rebuild→train 用户路径
端到端封堵用例。
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pytest

import src.train_classifier.train_classifier as mod
from src.index_dataset.index_dataset import index_dataset
from src.manage_run.manage_run import manage_run
from src.train_classifier.dispatch_remote_training import RemoteError
from src.train_classifier.train_classifier import TrainError, train_classifier

DEGRADE_HINT = "where='local'"


# --- 合成数据集：临时 SigMF cf32 对（单音/带限噪声）+ index_dataset register ---


def _tone_iq(n=512):
    """0.1fs 单音（complex64，长度 ≥ nfft=64 出有效谱）。"""
    return np.exp(1j * 2.0 * np.pi * 0.1 * np.arange(n)).astype(np.complex64)


def _noise_iq(n=512, seed=11):
    """复高斯噪声（complex64）。"""
    rng = np.random.default_rng(seed)
    return (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64)


def _register(tmp_path, index_path, run_id, style, iq, date="20260101", backend="sim"):
    """写 run_id/recordings/rec.sigmf-{data,meta} 对并登记索引（backend 可参
    ——B84 域隔离用例以两形形态登记条目）。"""
    rec_dir = tmp_path / "runs_root" / run_id / "recordings"
    rec_dir.mkdir(parents=True)
    np.asarray(iq, dtype=np.complex64).tofile(str(rec_dir / "rec.sigmf-data"))
    meta = {
        "global": {
            "core:sample_rate": 1e6,
            "core:datatype": "cf32_le",
            "core:num_samples": int(np.asarray(iq).size),
        },
        "captures": [{"core:sample_start": 0}],
        "annotations": [],
    }
    (rec_dir / "rec.sigmf-meta").write_text(json.dumps(meta), encoding="utf-8")
    index_dataset(
        "register",
        record={
            "run_id": run_id,
            "path": str(rec_dir),
            "style": style,
            "freq_mhz": 100.0,
            "date": date,
            "backend": backend,
        },
        index_path=str(index_path),
        runs_root=str(tmp_path / "runs_root"),
    )


def _dataset(tmp_path, per_class=12, classes=("tone", "bandlimited_noise")):
    """两类×per_class 条登记 → (index_path, 条目总数)。IQ 长 512 ≥ nfft=64 全有效。"""
    index_path = tmp_path / "index.json"
    total = 0
    for cls_idx, style in enumerate(classes):
        for i in range(per_class):
            iq = (
                _tone_iq()
                if style == "tone"
                else _noise_iq(seed=100 + cls_idx * 50 + i)
            )
            _register(tmp_path, index_path, f"run{cls_idx:02d}{i:03d}", style, iq)
            total += 1
    return index_path, total


def _hp(tmp_path, index_path, **over):
    """基础超参：tmp 索引/落点+nfft=64（IQ 512 段全有效）。"""
    hp = {
        "index_path": str(index_path),
        "runs_root": str(tmp_path / "runs_root"),
        "nfft": 64,
        "out_path": str(tmp_path / "models" / "style_classifier.json"),
    }
    hp.update(over)
    return hp


def _patch_dispatch(monkeypatch, behavior):
    """哨兵替换 train_classifier 模块内的 dispatch_remote_training；behavior:
    ('return', dict) → 返回该 dict 副本；('raise', RemoteError) → 抛出。返回调用记录列表。"""
    calls = []

    def fake_dispatch(task_package, *, dry_run=False):
        calls.append({"task_package": task_package, "dry_run": dry_run})
        if behavior[0] == "raise":
            raise behavior[1]
        return dict(behavior[1])

    monkeypatch.setattr(mod, "dispatch_remote_training", fake_dispatch)
    return calls


# --- ⑤ local：dummy 训练器产模型文件 ---


def test_train_classifier_local_dummy_model_labels_and_mean_spectra(tmp_path):
    """① local 训练→模型文件存在+labels 含两类+class_mean_spectra 键与 labels 齐且长度=nfft//2+1+2
    （R142·域三十三联合口径：谱段+尾两键 sweep_range×10/reversals_norm×10——
    语义升级非放松，等价断言随新维度）。"""
    index_path, _ = _dataset(tmp_path, per_class=12)
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams=_hp(tmp_path, index_path),
        where="local",
    )
    assert result["where"] == "local"
    assert set(result["labels"]) == {"tone", "bandlimited_noise"}
    assert Path(result["model_path"]).is_file()
    model = json.loads(Path(result["model_path"]).read_text(encoding="utf-8"))
    assert set(model["class_mean_spectra"]) == set(result["labels"])
    for label, spec in model["class_mean_spectra"].items():
        assert isinstance(spec, list) and len(spec) == 64 // 2 + 1 + 5  # R185 v2 联合维度
        assert all(np.isfinite(spec))
    assert result["train_meta"]["feature_version"] == "v2"
    assert model["train_meta"]["feature_version"] == "v2"


def test_train_classifier_model_json_parses_with_kind_and_labels(tmp_path):
    """⑬ 模型 json 可解析含 kind='cnn_dummy' 与 labels（min_samples 覆盖为小阈值走通）。"""
    index_path, _ = _dataset(tmp_path, per_class=3)
    out = tmp_path / "nested" / "model.json"
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams=_hp(tmp_path, index_path, min_samples=6, out_path=str(out)),
        where="local",
    )
    model = json.loads(out.read_text(encoding="utf-8"))
    assert model["kind"] == "cnn_dummy"
    assert model["labels"] == result["labels"]
    assert set(model["train_meta"]) >= {"n_samples", "nfft", "per_class"}


def test_train_classifier_custom_out_path_auto_creates_directory(tmp_path):
    """⑥ out_path 自定义+父目录不存在→目录自动建且文件落位，model_path 原样返回。"""
    index_path, _ = _dataset(tmp_path, per_class=3)
    out = tmp_path / "deep" / "a" / "b" / "cls.json"
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams=_hp(tmp_path, index_path, min_samples=6, out_path=str(out)),
        where="local",
    )
    assert result["model_path"] == str(out)
    assert out.parent.is_dir()
    assert out.is_file()


# --- ③ 样本量/类别覆盖校验（不足拒训） ---


def test_train_classifier_insufficient_samples_below_default_20(tmp_path):
    """② 有效样本 10 < 缺省 min_samples=20 → TrainError 附 10 与 20 两数。"""
    index_path, _ = _dataset(tmp_path, per_class=5)
    with pytest.raises(TrainError) as excinfo:
        train_classifier(
            {"style": ["tone", "bandlimited_noise"]},
            hyperparams=_hp(tmp_path, index_path),
            where="local",
        )
    msg = str(excinfo.value)
    assert "10" in msg and "20" in msg


def test_train_classifier_zero_matched_rejected_with_count(tmp_path):
    """①b 查询零匹配（未知样式）→ TrainError 完整原文「样本不足拒训：查询匹配 0 条」
    （R102：改文案即红——原先仅断含 "0"）。"""
    index_path, _ = _dataset(tmp_path, per_class=12)
    with pytest.raises(TrainError) as excinfo:
        train_classifier(
            {"style": "no_such_style"}, hyperparams=_hp(tmp_path, index_path), where="local"
        )
    assert "样本不足拒训：查询匹配 0 条" in str(excinfo.value)


def test_train_classifier_all_segments_skipped_rejected(tmp_path):
    """⑦ 全跳（IQ 段 32 < nfft 64）→ TrainError 附有效数 0 与阈值 20。"""
    index_path = tmp_path / "index.json"
    for i in range(6):
        style = "tone" if i % 2 == 0 else "bandlimited_noise"
        _register(tmp_path, index_path, f"short{i:03d}", style, _tone_iq(n=32))
    with pytest.raises(TrainError) as excinfo:
        train_classifier(
            {"style": ["tone", "bandlimited_noise"]},
            hyperparams=_hp(tmp_path, index_path),
            where="local",
        )
    msg = str(excinfo.value)
    assert "0" in msg and "20" in msg


def test_train_classifier_single_class_rejected(tmp_path):
    """③ 单类（22 条全 tone）→ TrainError 类别覆盖不足。"""
    index_path = tmp_path / "index.json"
    for i in range(22):
        _register(tmp_path, index_path, f"one{i:03d}", "tone", _tone_iq())
    with pytest.raises(TrainError) as excinfo:
        train_classifier({"style": "tone"}, hyperparams=_hp(tmp_path, index_path), where="local")
    assert "类别" in str(excinfo.value)


# --- 计数口径 ---


def test_train_classifier_n_samples_equals_matched_minus_skipped(tmp_path):
    """⑨ 混 3 条短段：n_samples = matched(27) - skipped(3)，skipped 计数透传。"""
    index_path, total = _dataset(tmp_path, per_class=12)
    for i in range(3):
        _register(tmp_path, index_path, f"tail{i:03d}", "tone", _tone_iq(n=32))
    total += 3
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams=_hp(tmp_path, index_path),
        where="local",
    )
    assert total == 27
    assert result["skipped"] == 3
    assert result["n_samples"] == 27 - 3


def test_train_classifier_train_meta_per_class_counts(tmp_path):
    """⑩ train_meta.per_class 每类计数与 nfft 透传正确。"""
    index_path, _ = _dataset(tmp_path, per_class=12)
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams=_hp(tmp_path, index_path),
        where="local",
    )
    assert result["train_meta"]["per_class"] == {"tone": 12, "bandlimited_noise": 12}
    assert result["train_meta"]["nfft"] == 64
    assert result["train_meta"]["n_samples"] == 24


# --- ④ remote：mock 派发（不触真 subprocess） ---


def test_train_classifier_remote_dry_run_no_real_dispatch(tmp_path, monkeypatch):
    """④ remote dry_run→dispatch mock 哨兵：只调一次且 dry_run=True 透传、
    包形状合法（code_root 存在/data_paths=24/entrypoint str），返回 dispatched=False 且不写模型。"""
    index_path, _ = _dataset(tmp_path, per_class=12)
    out = tmp_path / "remote_model.json"
    calls = _patch_dispatch(
        monkeypatch,
        ("return", {"dispatched": False, "dry_run": True, "runner_found": False, "package_summary": {}}),
    )
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams=_hp(tmp_path, index_path, out_path=str(out)),
        where="remote",
        dry_run=True,
    )
    assert len(calls) == 1
    assert calls[0]["dry_run"] is True
    package = calls[0]["task_package"]
    assert Path(package["code_root"]).is_dir()
    assert len(package["data_paths"]) == 24
    assert isinstance(package["entrypoint"], str) and package["entrypoint"]
    assert isinstance(package["hyperparams"], dict)
    assert result["where"] == "remote"
    assert result["dispatched"] is False  # dispatched False 透传
    assert result["train_meta"]["dispatch"]["dry_run"] is True
    assert not out.exists()  # remote 路径不落本地模型


def test_train_classifier_remote_error_wrapped_with_local_hint(tmp_path, monkeypatch):
    """⑤ remote RemoteError（mock）→ TrainError 含原文与 where='local' 降级提示。"""
    index_path, _ = _dataset(tmp_path, per_class=12)
    _patch_dispatch(
        monkeypatch, ("raise", RemoteError("远程算力不可达——探活退出码 127"))
    )
    with pytest.raises(TrainError) as excinfo:
        train_classifier(
            {"style": ["tone", "bandlimited_noise"]},
            hyperparams=_hp(tmp_path, index_path),
            where="remote",
        )
    msg = str(excinfo.value)
    assert "探活退出码 127" in msg  # 原文包装
    assert DEGRADE_HINT in msg  # 降级提示


# --- 形状错先拒（ValueError） ---


def test_train_classifier_hyperparams_non_dict_rejected(tmp_path):
    """⑪ hyperparams 非 dict（且非 None）→ ValueError。"""
    index_path, _ = _dataset(tmp_path, per_class=3)
    with pytest.raises(ValueError):
        train_classifier(
            {"style": "tone"},
            hyperparams=[("nfft", 64), ("index_path", str(index_path))],
            where="local",
        )


def test_train_classifier_invalid_where_rejected(tmp_path):
    """⑫ where 非法（'gpu'）→ ValueError。"""
    index_path, _ = _dataset(tmp_path, per_class=3)
    with pytest.raises(ValueError):
        train_classifier(
            {"style": "tone"}, hyperparams=_hp(tmp_path, index_path), where="gpu"
        )


def test_train_classifier_query_non_dict_rejected():
    """query 形状错（list）→ ValueError（先于任何取数）。"""
    with pytest.raises(ValueError):
        train_classifier([("style", "tone")], hyperparams={}, where="local")


def test_train_classifier_unknown_query_field_wrapped_as_train_error(tmp_path):
    """⑧ query 未知字段（'foo'）→ QueryError 包装 TrainError，消息含原文字段名。"""
    index_path, _ = _dataset(tmp_path, per_class=12)
    with pytest.raises(TrainError) as excinfo:
        train_classifier(
            {"style": "tone", "foo": 1}, hyperparams=_hp(tmp_path, index_path), where="local"
        )
    assert "foo" in str(excinfo.value)


# --- 走查 I4 修复：跳段归因分列（style 缺失 vs 段长/数据不可读） ---


def _write_sigmf_pair(rec_dir, iq):
    """往 recordings 目录写 SigMF cf32 对（rec.sigmf-{data,meta}，与 _register 同形状）。"""
    rec_dir.mkdir(parents=True, exist_ok=True)
    np.asarray(iq, dtype=np.complex64).tofile(str(rec_dir / "rec.sigmf-data"))
    meta = {
        "global": {
            "core:sample_rate": 1e6,
            "core:datatype": "cf32_le",
            "core:num_samples": int(np.asarray(iq).size),
        },
        "captures": [{"core:sample_start": 0}],
        "annotations": [],
    }
    (rec_dir / "rec.sigmf-meta").write_text(json.dumps(meta), encoding="utf-8")


def test_train_classifier_skip_attribution_separates_missing_style_from_data(tmp_path):
    """I4：数据面完好（IQ 段充足可读）仅条目缺 style（rebuild 条目真跑口径：
    result.json 无 style 且无场景副本）→ 拒训消息归因「style 缺失 N 条」，
    不再误报「IQ 段长不足窗长或数据不可读」。"""
    runs_root = tmp_path / "runs_root"
    for i in range(2):
        run_dir = runs_root / f"20260101-00000{i}"
        _write_sigmf_pair(run_dir / "recordings", _tone_iq())  # 512 点段充足
        (run_dir / "result.json").write_text(
            json.dumps({"status": "done", "backend": "sim"}), encoding="utf-8"
        )  # 真跑 finalize 键集：无 style
    index_path = tmp_path / "index.json"
    index_dataset("rebuild", index_path=str(index_path), runs_root=str(runs_root))
    with pytest.raises(TrainError) as excinfo:
        train_classifier(
            {},
            hyperparams={
                "index_path": str(index_path),
                "runs_root": str(runs_root),
                "nfft": 64,
                "min_samples": 2,
            },
            where="local",
        )
    message = str(excinfo.value)
    assert "style 缺失 2 条" in message  # 归因如实分列
    assert "段长不足" not in message  # 数据面无恙：不得误报段长/不可读


def test_train_classifier_skip_attribution_lists_both_categories(tmp_path):
    """I4：混合跳段（1 条缺 style + 1 条段长 32 < nfft 64）→ 拒训消息两类
    分列各附计数。"""
    runs_root = tmp_path / "runs_root"
    rec_a = runs_root / "a" / "recordings"
    _write_sigmf_pair(rec_a, _tone_iq())  # 段充足但条目 style=None
    rec_b = runs_root / "b" / "recordings"
    _write_sigmf_pair(rec_b, _tone_iq(n=32))  # style 在但短段
    entries = [
        {
            "run_id": "a",
            "path": str(rec_a),
            "style": None,  # 缺失口径（list 读路径不做必填校验）
            "freq_mhz": 100.0,
            "date": "20260101",
            "backend": "sim",
        },
        {
            "run_id": "b",
            "path": str(rec_b),
            "style": "tone",
            "freq_mhz": 100.0,
            "date": "20260101",
            "backend": "sim",
        },
    ]
    index_path = tmp_path / "index.json"
    index_path.write_text(
        json.dumps({"version": 1, "entries": entries}, ensure_ascii=False), encoding="utf-8"
    )
    with pytest.raises(TrainError) as excinfo:
        train_classifier(
            {},
            hyperparams={
                "index_path": str(index_path),
                "runs_root": str(runs_root),
                "nfft": 64,
                "min_samples": 2,
            },
            where="local",
        )
    message = str(excinfo.value)
    assert "style 缺失 1 条" in message
    assert "IQ 段长不足窗长或数据不可读 1 条" in message


# --- 走查 C1+I4 用户路径端到端封堵：record:true 真产物 → rebuild → train ---


def _manage_record_true_run(runs_root, style, iq):
    """manage_run 真落一个 record:true 形状运行目录（不走手写 result.json 捷径）：

    八件套骨架+场景副本由 create_run_workspace 落盘，result.json 由 finalize_run
    落盘——其固定键集不含 style/freq_mhz（C1 断链现场）；execute 回调把 SigMF
    cf32 对写进 recordings/（record_run_streams record=true 的落盘形状）。
    返回 run_dir。
    """
    scenario = {
        "style": style,
        "fs": 1.0e6,
        "freq_hz": 2.4e9,
        "power_dbm": -10.0,
        "duration_s": 0.005,
        "backend": "sim",
        "bands": [[2400.0, 2483.5]],
        "shielded_box": True,
        "dut_scope": "self_built",
    }

    def execute(ctx):
        _write_sigmf_pair(
            Path(ctx["run_dir"]) / "recordings", iq
        )

    record = manage_run(dict(scenario), execute, runs_root=str(runs_root))
    assert record["status"] == "done"
    assert record["result"]["finalized"] is True
    return record["run_dir"]


def test_defect_c1_i4_record_true_run_rebuild_then_train(tmp_path):
    """C1+I4 端到端：record:true 真产物（manage_run 全生命周期，finalize_run 落盘
    的 result.json 无 style/freq_mhz）→ index_dataset('rebuild') → 条目自场景副本
    补全 style 非 None → train_classifier（/api/ai/train 同款底层入口）演练有效
    样本 > 0——「样本不足拒训：有效谱样本 0」的用户断链不再复现。"""
    runs_root = tmp_path / "runs_root"
    _manage_record_true_run(runs_root, "tone", _tone_iq())
    _manage_record_true_run(runs_root, "bandlimited_noise", _noise_iq())
    index_path = str(tmp_path / "index.json")

    rebuilt = index_dataset("rebuild", index_path=index_path, runs_root=str(runs_root))
    assert rebuilt == {"rebuilt": 2, "skipped": 0}
    entries = index_dataset("list", index_path=index_path)["entries"]
    assert len(entries) == 2
    for entry in entries:
        assert entry["style"] in ("tone", "bandlimited_noise")  # 副本补全非 None
        assert entry["freq_mhz"] == 2400.0  # 副本 freq_hz→MHz

    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams={
            "index_path": index_path,
            "runs_root": str(runs_root),
            "nfft": 64,
            "min_samples": 2,
        },
        where="local",
        dry_run=True,
    )
    assert result["n_samples"] == 2  # 用户路径终点：可训（此前恒 0）
    assert result["skipped"] == 0
    assert set(result["labels"]) == {"tone", "bandlimited_noise"}


# --- 走查 C1 修复：门控感知 scope——门控条目训练特征=长 on 段拼接谱 ---


def _ladder_tone_iq(on=770, off=1390, segments=4, freq=0.1):
    """阶梯录音型门控 tone（与 tests/predict_style 同型构造）：on 段 770 ≥
    3×nfft（64×3=192）触发训练侧 scope 切换；占空 770/2160≈0.356 <0.9 显著
    通断；周期 2160×freq 为整数周期（216/226.8）——on 段拼接后相位连续，段内
    谱形纯净。"""
    idx = np.arange(segments * (on + off))
    on_mask = (idx % (on + off)) < on
    return (np.exp(1j * 2.0 * np.pi * freq * idx) * on_mask).astype(np.complex64)


def _r184_ladder_tone_pair(freq, on=16640, off=30720, segments=4, noise=1e-3, seed=3):
    """块对齐的阶梯 tone（on＝65 块、off＝120 块，均为 256 块长的整数倍；带低噪
    1e-3）及其「同 IQ 连续版」（on 段样本直连）→ (门控 IQ, 连续 IQ)。
    R184 说明：原输入 _ladder_tone_iq（770/1390）在块功率门（256 块长、零功率块
    min−30 dB）下边界块混入零样本，实测 cos(tmpl_gated, tmpl_cont)=0.9398 略低于
    cos(tmpl_full_legacy, tmpl_cont)=0.9420，故本对照锚用例需块对齐输入。"""
    idx = np.arange(segments * (on + off))
    on_mask = (idx % (on + off)) < on
    rng = np.random.default_rng(seed)
    gated = np.exp(1j * 2.0 * np.pi * freq * idx) * on_mask + noise * (
        rng.standard_normal(idx.size) + 1j * rng.standard_normal(idx.size)
    )
    return gated.astype(np.complex64), gated[on_mask].astype(np.complex64)


def _cos(a, b):
    """dB 谱向量余弦相似度。"""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


def _train_two_class_model(tmp_path, tag, tone_iqs):
    """两类数据集（给定 tone 段 + 等量噪声段）→ local 训练，返回模型 dict。"""
    root = tmp_path / tag
    root.mkdir()
    index_path = root / "index.json"
    for i, iq in enumerate(tone_iqs):
        _register(tmp_path, index_path, f"{tag}tone{i:03d}", "tone", iq)
    for i in range(len(tone_iqs)):
        _register(
            tmp_path, index_path, f"{tag}noise{i:03d}", "bandlimited_noise",
            _noise_iq(seed=700 + i),
        )
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams=_hp(
            tmp_path, index_path, min_samples=6, out_path=str(root / "model.json")
        ),
        where="local",
    )
    assert result["skipped"] == 0  # 门控条目照常有效（scope 不改变有效性）
    return json.loads(Path(result["model_path"]).read_text(encoding="utf-8"))


def test_train_classifier_gated_entry_scope_matches_continuous_template(tmp_path):
    """C1：门控 IQ 条目（块对齐阶梯 tone，on 段 16640≥3×nfft → 训练侧 scope 切换
    为长 on 段拼接谱）训练的 tone 模板，与「同 IQ 连续版（无底噪间隙）」训练的
    tone 模板近似——cos>0.9 且两模型 tone 模板互为对方最近类；对照锚：门控模板
    与连续模板的相似度高于与旧全段口径模板（scope 真切换）；维度回归：模板长度
    恒 nfft//2+1+2=35（R142 联合口径；scope 只换样本集不换 nfft）。
    〔R184 说明：原输入 770/1390 非 256 整数倍，拼接混入边界零使对照锚实测
    0.9398 < 0.9420，故改用块对齐 _r184_ladder_tone_pair。〕"""
    from src.make_spectrogram.make_spectrogram import make_spectrogram
    from src.shared.spectral_template_match import spectral_template_match

    pairs = [
        _r184_ladder_tone_pair(freq=freq, seed=3 + i)
        for freq in (0.1, 0.105)
        for i in range(4)
    ]
    gated_iqs = [gated for gated, _continuous in pairs]
    continuous_iqs = [continuous for _gated, continuous in pairs]
    model_gated = _train_two_class_model(tmp_path, "gated", gated_iqs)
    model_cont = _train_two_class_model(tmp_path, "cont", continuous_iqs)

    tmpl_gated = model_gated["class_mean_spectra"]["tone"]
    tmpl_cont = model_cont["class_mean_spectra"]["tone"]
    # 维度回归：模板长度恒 nfft//2+1+5（R185 v2；scope 只换样本集不换 nfft）
    assert len(tmpl_gated) == len(tmpl_cont) == 64 // 2 + 1 + 5  # R185 v2 联合维度
    assert all(np.isfinite(tmpl_gated)) and all(np.isfinite(tmpl_cont))

    # 谱形同源：门控训练模板 ≈ 连续版训练模板
    similarity = _cos(tmpl_gated, tmpl_cont)
    assert similarity > 0.9, f"cos(gated, cont)={similarity}"
    # 互为最近类：门控模型的 tone 模板在连续模型类集中最近 tone（反向同理）
    lab_g, _ = spectral_template_match(
        np.asarray(tmpl_gated, dtype=np.float64), model_cont["class_mean_spectra"]
    )
    lab_c, _ = spectral_template_match(
        np.asarray(tmpl_cont, dtype=np.float64), model_gated["class_mean_spectra"]
    )
    assert lab_g == "tone" and lab_c == "tone"

    # 对照锚：旧全段口径模板（修复前特征=全段谱）与连续模板的相似度更低——
    # 门控条目训练确已切换为 on 段拼接谱口径。
    from src.shared.build_joint_feature import build_joint_feature

    full_profiles = [
        build_joint_feature(
            (spec := make_spectrogram(iq, nfft=64)["spec"].astype(np.float64)).mean(
                axis=1
            ),
            spec,
            iq=iq,
            feature_version="v2",
        )
        for iq in gated_iqs
    ]
    tmpl_full_legacy = np.mean(np.stack(full_profiles), axis=0)  # R142：同联合维度对照
    assert similarity > _cos(tmpl_full_legacy, tmpl_cont)


# --- B84·域三十五 R152：域隔离三件（缺省 out_path 域推导/train_meta.domain/
# --- 跨域覆写拒绝/真机在库模型零变）——models_dir 一律 tmp 注入，不写真 fn_work/models ---


def _domain_dataset(tmp_path, backend, per_class=3):
    """两类×per_class 条登记（backend 可参）→ index_path（B84 域隔离用例）。"""
    index_path = tmp_path / f"index-{backend}.json"
    for cls_idx, style in enumerate(("tone", "bandlimited_noise")):
        for i in range(per_class):
            iq = (
                _tone_iq()
                if style == "tone"
                else _noise_iq(seed=900 + cls_idx * 40 + i)
            )
            _register(
                tmp_path, index_path, f"b84{backend}{cls_idx}{i:03d}", style, iq,
                backend=backend,
            )
    return index_path


def _domain_hp(tmp_path, index_path, models_dir, **over):
    """域隔离用例基础超参：无 out_path（走缺省域推导）+tmp models_dir 注入锚。"""
    hp = {
        "index_path": str(index_path),
        "runs_root": str(tmp_path / "runs_root"),
        "nfft": 64,
        "min_samples": 6,
        "models_dir": str(models_dir),
    }
    hp.update(over)
    return hp


def test_train_classifier_default_out_path_and_domain_sim_query(tmp_path):
    """R152①②：sim 域 query（backend 小写形 'sim'——两形归一）未显式给
    out_path → 缺省落注入锚 style_classifier_sim.json，train_meta.domain='sim'
    （返回与产物 json 同键）；不触真机域文件名。"""
    index_path = _domain_dataset(tmp_path, "sim")
    md = tmp_path / "md"
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"], "backend": "sim"},
        hyperparams=_domain_hp(tmp_path, index_path, md),
        where="local",
    )
    expected = md / "style_classifier_sim.json"
    assert result["model_path"] == str(expected)
    assert expected.is_file()
    assert not (md / "style_classifier.json").exists()  # 不落真机域文件
    assert result["train_meta"]["domain"] == "sim"
    model = json.loads(expected.read_text(encoding="utf-8"))
    assert model["train_meta"]["domain"] == "sim"


def test_train_classifier_default_out_path_and_domain_b210_query(tmp_path):
    """R152①②：B210Backend query（类名形）→ 缺省落注入锚 style_classifier.json
    （真机域文件名零动），train_meta.domain='b210'。"""
    index_path = _domain_dataset(tmp_path, "B210Backend")
    md = tmp_path / "md"
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"], "backend": "B210Backend"},
        hyperparams=_domain_hp(tmp_path, index_path, md),
        where="local",
    )
    expected = md / "style_classifier.json"
    assert result["model_path"] == str(expected)
    assert expected.is_file()
    assert not (md / "style_classifier_sim.json").exists()
    assert result["train_meta"]["domain"] == "b210"
    model = json.loads(expected.read_text(encoding="utf-8"))
    assert model["train_meta"]["domain"] == "b210"


def test_train_classifier_default_domain_b210_without_backend_key(tmp_path):
    """R152②：query 无 backend 键 → 缺省真机域文件+train_meta.domain='b210'
    （推导取 query 键而非条目 backend——条目 sim 亦真机域缺省）。"""
    index_path = _domain_dataset(tmp_path, "sim")  # 条目 backend='sim'
    md = tmp_path / "md2"
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},  # 无 backend 键
        hyperparams=_domain_hp(tmp_path, index_path, md),
        where="local",
    )
    assert result["model_path"] == str(md / "style_classifier.json")
    assert (md / "style_classifier.json").is_file()
    assert result["train_meta"]["domain"] == "b210"


def test_train_classifier_cross_domain_out_path_rejected_no_write(tmp_path):
    """R152③正例：sim query + 显式 out_path=另一域（b210）正典文件（注入锚
    同目录同名）→ ValueError（消息含两域名与路径），域文件一个都不写。"""
    index_path = _domain_dataset(tmp_path, "sim")
    md = tmp_path / "md"
    target = md / "style_classifier.json"
    with pytest.raises(ValueError) as excinfo:
        train_classifier(
            {"style": ["tone", "bandlimited_noise"], "backend": "sim"},
            hyperparams=_domain_hp(tmp_path, index_path, md, out_path=str(target)),
            where="local",
        )
    msg = str(excinfo.value)
    assert "sim" in msg and "b210" in msg
    assert "style_classifier.json" in msg  # 指名路径
    assert not target.exists()  # 不写文件
    assert not (md / "style_classifier_sim.json").exists()  # 缺省域文件也不落


def test_train_classifier_explicit_out_path_unrelated_allowed_and_priority(tmp_path):
    """R152③负例+显式优先：sim query + 无关 tmp out_path → 放行且显式落点
    优先（不落域缺省文件）；sim query + 本域正典文件显式给出 → 同域放行。"""
    index_path = _domain_dataset(tmp_path, "sim")
    md = tmp_path / "md"
    unrelated = tmp_path / "unrelated" / "m.json"
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"], "backend": "sim"},
        hyperparams=_domain_hp(tmp_path, index_path, md, out_path=str(unrelated)),
        where="local",
    )
    assert result["model_path"] == str(unrelated)  # 显式落点优先
    assert unrelated.is_file()
    assert not (md / "style_classifier_sim.json").exists()  # 域缺省不落
    canonical = md / "style_classifier_sim.json"  # 本域正典文件：同域放行
    result2 = train_classifier(
        {"style": ["tone", "bandlimited_noise"], "backend": "sim"},
        hyperparams=_domain_hp(tmp_path, index_path, md, out_path=str(canonical)),
        where="local",
    )
    assert result2["model_path"] == str(canonical) and canonical.is_file()


def test_train_classifier_sim_training_leaves_in_repo_b210_model_untouched(tmp_path):
    """真机在库模型零变断言：训练 sim query（tmp 注入锚落 tmp）前后，
    fn_work/models/style_classifier.json 哈希逐位同（域隔离不触真机域文件）。"""
    real_model = Path(__file__).resolve().parents[2] / "models" / "style_classifier.json"
    before = hashlib.sha256(real_model.read_bytes()).hexdigest()
    index_path = _domain_dataset(tmp_path, "sim")
    train_classifier(
        {"style": ["tone", "bandlimited_noise"], "backend": "sim"},
        hyperparams=_domain_hp(tmp_path, index_path, tmp_path / "md"),
        where="local",
    )
    after = hashlib.sha256(real_model.read_bytes()).hexdigest()
    assert after == before  # 逐位同


def test_train_classifier_default_nfft_produces_134_dims_and_v2_meta(tmp_path):
    """R185：缺省 nfft=256 训练产出 134 维（131+3）模板，且 train_meta.feature_version == 'v2'。"""
    index_path, _ = _dataset(tmp_path, per_class=3)
    out = tmp_path / "model_256.json"
    result = train_classifier(
        {"style": ["tone", "bandlimited_noise"]},
        hyperparams={
            "index_path": str(index_path),
            "runs_root": str(tmp_path / "runs_root"),
            "min_samples": 6,
            "out_path": str(out),
        },
        where="local",
    )
    assert result["train_meta"]["feature_version"] == "v2"
    model = json.loads(out.read_text(encoding="utf-8"))
    assert model["train_meta"]["feature_version"] == "v2"
    for vec in model["class_mean_spectra"].values():
        assert len(vec) == 134
        assert all(np.isfinite(vec))
