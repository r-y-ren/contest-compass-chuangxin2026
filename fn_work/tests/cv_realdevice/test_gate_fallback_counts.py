"""gate_fallback_counts 单测（R186／R184 验收②）：tmp_path 下造最小合成录音池（SigMF cf32 对＋index_dataset
register 写索引，与 tests/train_classifier 夹具同型）＋平台 train_classifier(local) 训出的同格式模型——
六类键齐全、回退条数与 in-sample 命中数符合构造、真机域过滤、缺省模型路径、条目级失败跳过并如实报告、
索引／模型缺失照旧上抛、只读无副作用。无硬件、不依赖不入库的真数据。被测实现口径见
src/cv_realdevice/gate_fallback_counts.py 模块 docstring。
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

import src.cv_realdevice.gate_fallback_counts as gfc
import src.make_spectrogram.make_spectrogram as spectrogram_module
from src.cv_realdevice.gate_fallback_counts import gate_fallback_counts
from src.index_dataset.index_dataset import index_dataset
from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.train_classifier.train_classifier import _DEFAULT_NFFT
from src.train_classifier.train_classifier import train_classifier

_SIX = {"sweep": 1, "tone": 0, "chirp": 0, "bandlimited_noise": 0, "partial_band": 1, "pulse": 2}
_REPO_MODELS = Path(__file__).resolve().parents[2] / "models"


# --- 合成 IQ（nfft=256：on 段 <256 的短脉冲串回退全段，≥3×256 的长段切到 on 段谱） ---


def _tone_iq(n=4096, freq=0.1):
    """连续单音（complex64）——占空 1.0，无显著通断，不算回退。"""
    return np.exp(1j * 2.0 * np.pi * freq * np.arange(n)).astype(np.complex64)


def _noise_iq(n=4096, seed=11):
    """复高斯噪声（complex64）。"""
    rng = np.random.default_rng(seed)
    return (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64)


def _burst_tone_iq(on=200, off=600, segments=4, freq=0.1):
    """短脉冲串单音：on 段 <nfft → 门控后无段可谱分析，特征退回全段（fallback_full）。"""
    idx = np.arange(segments * (on + off))
    on_mask = (idx % (on + off)) < on
    return (np.exp(1j * 2.0 * np.pi * freq * idx) * on_mask).astype(np.complex64)


def _ladder_tone_iq(on=1024, off=1024, segments=3, freq=0.1):
    """长段门控单音：on 段 1024 ≥ 3×nfft=768 → 切到 on 段拼接谱，不算回退。"""
    idx = np.arange(segments * (on + off))
    on_mask = (idx % (on + off)) < on
    return (np.exp(1j * 2.0 * np.pi * freq * idx) * on_mask).astype(np.complex64)


def _register(runs_root, index_path, run_id, style, iq, backend="B210Backend", path=None):
    """写 run_id/recordings/rec.sigmf-{data,meta} 对并登记索引（path 可改——缺数据用例）。"""
    rec_dir = runs_root / run_id / "recordings"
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
    index_dataset(
        "register",
        record={
            "run_id": run_id,
            "path": str(rec_dir) if path is None else path,
            "style": style,
            "freq_mhz": 2450.0,
            "date": "20261106",
            "backend": backend,
        },
        index_path=str(index_path),
        runs_root=str(runs_root),
    )


def _pool(tmp_path):
    """合成录音池与在库格式的模型 → (index_path, model_path)。

    训练索引（另册）：tone（连续单音）×3＋bandlimited_noise（噪声）×3 → 平台
    train_classifier(local) 训出两类模板模型（out_path／models_dir 一律 tmp，不触
    fn_work/models）。评测池（真机域条目）：
      tone×2 连续单音 → 命中 2、不回退；
      chirp×1 连续单音 → 预测 tone、不回退；
      pulse×2 短脉冲串 → 回退 2、预测非 pulse；
      partial_band：短脉冲串（on=250）→ 回退 1；长段门控 → 不回退；
      sweep×1 短脉冲串（backend 小写形 b210）→ 回退 1。
    sim 域条目（SimBackend）单列一条、path 指向不存在的目录——被剔除即不读。
    """
    runs_root = tmp_path / "runs_root"
    train_index = tmp_path / "train_index.json"
    for i in range(3):
        _register(runs_root, train_index, f"train-tone-{i}", "tone", _tone_iq())
        _register(
            runs_root, train_index, f"train-noise-{i}", "bandlimited_noise",
            _noise_iq(seed=100 + i),
        )
    model_path = tmp_path / "models" / "style_classifier.json"
    result = train_classifier(
        {},
        hyperparams={
            "index_path": str(train_index),
            "runs_root": str(runs_root),
            "nfft": 256,
            "min_samples": 2,
            "out_path": str(model_path),
            "models_dir": str(tmp_path / "models_dir_unused"),
        },
        where="local",
    )
    assert result["n_samples"] == 6  # 训练侧 6 条全部有效

    index_path = tmp_path / "index_b82_like.json"
    _register(runs_root, index_path, "r-tone-0", "tone", _tone_iq())
    _register(runs_root, index_path, "r-tone-1", "tone", _tone_iq())
    _register(runs_root, index_path, "r-chirp-0", "chirp", _tone_iq())
    _register(runs_root, index_path, "r-pulse-0", "pulse", _burst_tone_iq())
    _register(runs_root, index_path, "r-pulse-1", "pulse", _burst_tone_iq(freq=0.12))
    _register(runs_root, index_path, "r-pb-0", "partial_band", _burst_tone_iq(on=250, off=750))
    _register(runs_root, index_path, "r-pb-1", "partial_band", _ladder_tone_iq())
    _register(runs_root, index_path, "r-sweep-0", "sweep", _burst_tone_iq(), backend="b210")
    _register(
        runs_root, index_path, "r-sim-0", "bandlimited_noise", _noise_iq(seed=5),
        backend="SimBackend",
    )
    _register(
        runs_root, index_path, "r-sim-1", "bandlimited_noise", _noise_iq(seed=6),
        backend="SimBackend", path=str(tmp_path / "nowhere" / "recordings"),
    )
    return index_path, model_path


def _snapshot(root: Path) -> dict:
    """目录树快照 {相对路径: (字节数, mtime_ns)}（root 不在位 → 空表）。"""
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# --- 六类键齐全、回退条数与 in-sample 命中数符合构造 ---


def test_gate_fallback_counts_six_classes_hits_and_n_match_construction(tmp_path):
    """合成池：六类键恒齐（池里没有的 chirp／tone／bandlimited_noise 记 0）、回退条数
    按真值类别归计、in_sample_hits=2（两条连续 tone）、n_recordings=8（真机域条数），
    无条目级失败 → n_skipped=0、skipped 空清单。"""
    index_path, model_path = _pool(tmp_path)
    assert gate_fallback_counts(str(index_path), str(model_path)) == {
        "fallback_full_by_class": dict(_SIX),
        "in_sample_hits": 2,
        "n_recordings": 8,
        "n_skipped": 0,
        "skipped": [],
    }
    by_class = gate_fallback_counts(str(index_path), str(model_path))["fallback_full_by_class"]
    assert list(by_class) == [
        "sweep", "tone", "chirp", "bandlimited_noise", "partial_band", "pulse"
    ]


def test_gate_fallback_counts_only_counts_real_device_domain(tmp_path):
    """真机域过滤：sim 域条目不读数据、不计条数、不计命中——去掉 sim 条目后结果不变；
    全 sim 池 → 全 0、n_recordings=0（其数据文件缺失也不抛：根本不读）。"""
    index_path, model_path = _pool(tmp_path)
    entries = json.loads(index_path.read_text(encoding="utf-8"))["entries"]
    real_only = tmp_path / "real_only.json"
    real_only.write_text(
        json.dumps({"version": 1, "entries": [e for e in entries if e["backend"] != "SimBackend"]}),
        encoding="utf-8",
    )
    full = gate_fallback_counts(str(index_path), str(model_path))
    assert gate_fallback_counts(str(real_only), str(model_path)) == full

    sim_only = tmp_path / "sim_only.json"
    sim_only.write_text(
        json.dumps({"version": 1, "entries": [e for e in entries if e["backend"] == "SimBackend"]}),
        encoding="utf-8",
    )
    assert gate_fallback_counts(str(sim_only), str(model_path)) == {
        "fallback_full_by_class": {label: 0 for label in _SIX},
        "in_sample_hits": 0,
        "n_recordings": 0,
        "n_skipped": 0,
        "skipped": [],
    }


def test_gate_fallback_counts_default_model_path_is_platform_b210_model(tmp_path, monkeypatch):
    """model_path 缺省＝平台缺省真机域模型文件（_models_dir_path 隔离锚 tmp）——与显式
    传该文件同结果；同目录的 sim 域模型（模板对调的诱饵）不被误用。"""
    index_path, model_path = _pool(tmp_path)
    global_models = tmp_path / "global-models"
    global_models.mkdir()
    shutil.copyfile(model_path, global_models / "style_classifier.json")
    decoy = json.loads(model_path.read_text(encoding="utf-8"))
    decoy["class_mean_spectra"] = {
        "tone": decoy["class_mean_spectra"]["bandlimited_noise"],
        "bandlimited_noise": decoy["class_mean_spectra"]["tone"],
    }
    (global_models / "style_classifier_sim.json").write_text(json.dumps(decoy), encoding="utf-8")
    monkeypatch.setattr(gfc, "_models_dir_path", lambda repo_root=None: global_models)

    expected = gate_fallback_counts(str(index_path), str(global_models / "style_classifier.json"))
    assert expected["in_sample_hits"] == 2
    assert gate_fallback_counts(str(index_path)) == expected
    assert gate_fallback_counts(str(index_path), None) == expected


def test_gate_fallback_counts_is_read_only(tmp_path):
    """只读：跑前后 tmp 目录树（字节数＋mtime_ns）与仓内 fn_work/models 清单逐项不变。"""
    index_path, model_path = _pool(tmp_path)
    before, models_before = _snapshot(tmp_path), _snapshot(_REPO_MODELS)
    assert gate_fallback_counts(str(index_path), str(model_path))["n_recordings"] == 8
    assert _snapshot(tmp_path) == before
    assert _snapshot(_REPO_MODELS) == models_before


def test_gate_fallback_counts_reads_model_unchanged(tmp_path):
    """在库模型文件只读：跑前后 sha256 不变。"""
    index_path, model_path = _pool(tmp_path)
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    gate_fallback_counts(str(index_path), str(model_path))
    assert hashlib.sha256(model_path.read_bytes()).hexdigest() == digest


# --- 调用级错误（索引／模型不可读）：照旧上抛 ---


def test_gate_fallback_counts_missing_index_raises_file_not_found(tmp_path):
    """索引缺失 → FileNotFoundError（不静默当空池）。"""
    _index, model_path = _pool(tmp_path)
    with pytest.raises(FileNotFoundError):
        gate_fallback_counts(str(tmp_path / "no_such_index.json"), str(model_path))


def test_gate_fallback_counts_missing_model_raises_file_not_found(tmp_path):
    """模型缺失 → FileNotFoundError。"""
    index_path, _model = _pool(tmp_path)
    with pytest.raises(FileNotFoundError):
        gate_fallback_counts(str(index_path), str(tmp_path / "models" / "no_such_model.json"))


def test_gate_fallback_counts_invalid_index_json_raises_value_error(tmp_path):
    """索引非法 JSON → ValueError（JSONDecodeError 原样上抛）；结构错（entries 非
    dict 列表）→ ValueError。"""
    _index, model_path = _pool(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        gate_fallback_counts(str(bad), str(model_path))
    bad.write_text(json.dumps({"version": 1, "entries": ["oops"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="结构错"):
        gate_fallback_counts(str(bad), str(model_path))


# --- 条目级失败：跳过并如实报告（不抛、不短路） ---


def _all_bad_pool(tmp_path, monkeypatch):
    """六类条目级失败各一条的全坏池（索引序即期望 skipped 的顺序）→
    (index_path, model_path, 期望 skipped)。① path 指向不存在的目录 → 数据文件不可
    解析；② 数据文件被清空 → 不可读或为空；③ 条目缺 style（register 要求必填——登记
    后改写索引 JSON 去掉）；④ IQ 100 样本 < nfft 256 → 段长不足窗长；⑤ IQ 含 NaN →
    脏 IQ；⑥ 8192 样本（63 帧 × 256 = 16128）超过帧规模上限 → 帧规模超限。⑥ 只把平台
    常量 _MAX_SPEC_ELEMENTS 调低到 8000（monkeypatch，用后还原）——其余条目 31 帧 ×
    256 = 7936 不受影响，走的仍是平台 make_spectrogram 的真实拒收路径。"""
    _index, model_path = _pool(tmp_path)
    runs_root = tmp_path / "runs_root"
    index_path = tmp_path / "index_all_bad.json"
    gone = str(tmp_path / "nowhere" / "recordings")
    _register(runs_root, index_path, "r-gone-0", "tone", _tone_iq(), path=gone)
    _register(runs_root, index_path, "r-empty-0", "tone", _tone_iq())
    (runs_root / "r-empty-0" / "recordings" / "rec.sigmf-data").write_bytes(b"")
    _register(runs_root, index_path, "r-nostyle-0", "tone", _tone_iq())
    _register(runs_root, index_path, "r-short-0", "tone", _tone_iq(n=100))
    dirty = _tone_iq()
    dirty[10] = np.nan
    _register(runs_root, index_path, "r-dirty-0", "tone", dirty)
    _register(runs_root, index_path, "r-cap-0", "tone", _tone_iq(n=8192))
    data = json.loads(index_path.read_text(encoding="utf-8"))
    del data["entries"][2]["style"]  # ③ 登记后再改成缺 style
    index_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(spectrogram_module, "_MAX_SPEC_ELEMENTS", 8000)

    def rec(run_id: str) -> str:
        return str(runs_root / run_id / "recordings")

    expected = [
        {"path": gone, "reason": "数据文件不可解析（path 非法／不存在）"},
        {"path": rec("r-empty-0"), "reason": "数据文件不可读或为空"},
        {"path": rec("r-nostyle-0"), "reason": "缺 style（真值类别不可考）"},
        {"path": rec("r-short-0"), "reason": "段长不足一个窗长（samples=100 < nfft=256）"},
        {
            "path": rec("r-dirty-0"),
            "reason": "IQ 含非有限值（NaN/inf）: 首个坏样本位置 10，共 1/4096 个样本非有限",
        },
        {
            "path": rec("r-cap-0"),
            "reason": "谱图帧规模超上限: frames=63 × nfft=256 = 16128 > 8000（2**26）"
            "——请减小样本数或加大 hop（或分块处理）",
        },
    ]
    return index_path, model_path, expected


def test_gate_fallback_counts_skips_entry_level_failures_with_reason(tmp_path, monkeypatch):
    """条目级失败各一条（录音不可解析／不可读、缺 style、段长不足窗长、脏 IQ、帧规模
    超限）：逐条跳过不抛，skipped 按索引序带条目 path 与简短原因（平台拒收消息原样）、
    n_skipped 计数；n_recordings 仍含被跳过的条目；回退与命中不计被跳过的条。全部条目
    都被跳过时各计数为 0／空清单，不抛。"""
    index_path, model_path, expected = _all_bad_pool(tmp_path, monkeypatch)
    assert gate_fallback_counts(str(index_path), str(model_path)) == {
        "fallback_full_by_class": {label: 0 for label in _SIX},
        "in_sample_hits": 0,
        "n_recordings": 6,
        "n_skipped": 6,
        "skipped": expected,
    }


def test_gate_fallback_counts_good_entry_still_counted_alongside_bad_one(tmp_path):
    """一条正常＋一条坏：坏条目（数据不可解析的 pulse 短脉冲串——若被误处理会记 1 条
    回退）进 skipped，好的那条照常计入——n_recordings=2、n_skipped=1、命中 1、回退
    全 0、skipped 恰为坏条目一条。"""
    _index, model_path = _pool(tmp_path)
    runs_root = tmp_path / "runs_root"
    index_path = tmp_path / "index_one_good_one_bad.json"
    gone = str(tmp_path / "nowhere" / "recordings")
    _register(runs_root, index_path, "r-bad-0", "pulse", _burst_tone_iq(), path=gone)
    _register(runs_root, index_path, "r-good-0", "tone", _tone_iq())
    assert gate_fallback_counts(str(index_path), str(model_path)) == {
        "fallback_full_by_class": {label: 0 for label in _SIX},
        "in_sample_hits": 1,
        "n_recordings": 2,
        "n_skipped": 1,
        "skipped": [{"path": gone, "reason": "数据文件不可解析（path 非法／不存在）"}],
    }


def test_gate_fallback_counts_default_model_path_missing_dir_raises_without_creating(tmp_path, monkeypatch):
    """model_path 缺省且模型目录不在位 → FileNotFoundError（消息点名路径）；目录不被建出来
    （主会话复核时补：对抗审查 F-11 点名两个入口，子代理只修了 cv_realdevice）。"""
    index_path, _ = _pool(tmp_path)
    missing = tmp_path / "no-such-models"
    monkeypatch.setattr(gfc, "_models_dir_path", lambda repo_root=None: missing)
    with pytest.raises(FileNotFoundError, match="模型目录不在位"):
        gate_fallback_counts(str(index_path))
    assert not missing.exists()


# --- B107（R184）：_fallback_full 改读 _signal_features 透出的显式三态 ---


def _gate_feats_of(iq):
    """合成 IQ 经平台 make_spectrogram（训练缺省 nfft）与 predict_style._signal_features
    的特征——与 _entry_feature 取门控诊断量的同一条链。"""
    x = np.asarray(iq, dtype=np.complex128)
    spec = np.asarray(make_spectrogram(x, nfft=_DEFAULT_NFFT)["spec"], dtype=np.float64)
    return gfc._signal_features(x, spec)


def test_fallback_full_reads_explicit_gate_state():
    """B107（R184）：_fallback_full 读 _signal_features 透出的显式三态——fallback_full 即
    回退、contiguous／gated 不算回退；合成池四种形态的门控三态如实（块功率门口径）。"""
    cases = [
        (_tone_iq(), "contiguous", False),  # 连续单音：发射占满全程
        (_burst_tone_iq(), "fallback_full", True),  # 短脉冲串：最长开段 2 块 < 3×nfft
        (_ladder_tone_iq(), "gated", False),  # 块对齐长段门控（零功率块按 min−30 dB 计入分位）
        (_noise_iq(), "contiguous", False),  # 噪声：块功率无显著双峰
    ]
    for iq, state, expect in cases:
        feats = _gate_feats_of(iq)
        assert feats["gate_state"] == state
        assert gfc._fallback_full(feats, _DEFAULT_NFFT) is expect


def test_fallback_full_only_reads_gate_state():
    """只读 gate_state：不读 duty_on／gate 两键（只含 gate_state 的 dict 不 KeyError）；
    nfft 为保留位（换窗长不改判定）。连续单音在块功率门下掩码全关、gate_duty 读 0——
    而规则路逐点包络 duty_on=1.0；显式三态如实记 contiguous 不算回退。"""
    assert gfc._fallback_full({"gate_state": "fallback_full"}, 64) is True
    assert gfc._fallback_full({"gate_state": "contiguous"}, 64) is False
    assert gfc._fallback_full({"gate_state": "gated"}, 64) is False
    feats = _gate_feats_of(_tone_iq())
    assert feats["gate_state"] == "contiguous" and feats["gate_duty"] == 0.0
    assert gfc._fallback_full(feats, _DEFAULT_NFFT) is False
    assert gfc._fallback_full(feats, 64) is False


def test_gate_fallback_counts_pool_flags_match_explicit_gate_state(tmp_path):
    """合成池逐条的回退标志（经 _entry_feature 的公开取数链）＝显式三态为
    fallback_full：pulse×2／partial_band 短脉冲串／sweep 短脉冲串回退，其余不回退——
    与 fallback_full_by_class 的构造读数（_SIX）一致。"""
    index_path, model_path = _pool(tmp_path)
    entries = json.loads(index_path.read_text(encoding="utf-8"))["entries"]
    flags = {
        entry["run_id"]: bool(gfc._entry_feature(entry)[2])
        for entry in entries
        if entry["backend"] != "SimBackend"
    }
    assert flags == {
        "r-tone-0": False, "r-tone-1": False, "r-chirp-0": False,
        "r-pulse-0": True, "r-pulse-1": True,
        "r-pb-0": True, "r-pb-1": False,
        "r-sweep-0": True,
    }
    assert sum(flags.values()) == sum(_SIX.values()) == 4
