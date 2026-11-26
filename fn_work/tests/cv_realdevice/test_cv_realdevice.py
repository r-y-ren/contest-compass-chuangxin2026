"""cv_realdevice 单测（R186、R187，演进轮⑭ B106 波 B）：tmp_path 下造最小合成录音池（SigMF cf32 对
＋run 目录场景副本 scenario.yaml＋index_dataset register 写索引，与 tests/cv_realdevice/
test_gate_fallback_counts.py 夹具同型）＋平台 train_classifier(local) 训出的同格式模型——
快照形状与键集、两臂两套读数与直调一致、配置键（无关键不拆组／pulse 只看两个旋钮／读不到
自成一组）、真值清单覆盖与缺失跳过、条目级失败进 skipped 不抛、n_used＋n_skipped＝
n_recordings、确定性、只读（模型 sha256 两次自证与 models 目录清单不变）、out_path 父目录
自动创建、缺省模型路径、特征只取一次、__main__ 的参数解析与退出码；重采样下限（R186：
≥2000）、模型目录缺位不建目录（函数与 CLI）、in-sample 命中与六类回退的逐类具体值、
零评估样本时表里宏 F1 记"—"。无硬件、不依赖不入库的真数据。

在库模型目录一律经 monkeypatch 隔离到 tmp：实现只按锚定规则算路径、不建目录，绝不落到
仓内 fn_work/models、也绝不建它。重采样下限 _MIN_RESAMPLES（2000）在模块级合成池夹具里
调小求快；下限本身与模型目录缺位的用例装回源码缺省常量、跑真实的路径算法。被测实现口径
见 src/cv_realdevice/cv_realdevice.py 模块 docstring。
"""
from __future__ import annotations

import hashlib
import json
import re
import runpy
import sys
from pathlib import Path

import numpy as np
import pytest

import src.cv_realdevice.cv_realdevice as cvr
import src.cv_realdevice.gate_fallback_counts as gfc
import src.cv_realdevice.__main__ as cli_entry  # noqa: F401 - 早于任何夹具导入：见下
import src.make_spectrogram.make_spectrogram as spectrogram_module
import src.shared.resolve_models_dir as shared_models_dir
from src.cv_realdevice.bootstrap_interval import bootstrap_interval
from src.cv_realdevice.cv_realdevice import cv_realdevice, format_table
from src.cv_realdevice.gate_fallback_counts import gate_fallback_counts
from src.cv_realdevice.leave_one_out_evaluate import leave_one_out_evaluate
from src.index_dataset.index_dataset import index_dataset
from src.shared.resolve_domain_model import resolve_domain_model
from src.shared.resolve_models_dir import resolve_models_dir
from src.train_classifier.train_classifier import train_classifier

_ARMS = ["template", "logreg"]
_SCHEMES = ["recording", "config"]
_SIX = ["sweep", "tone", "chirp", "bandlimited_noise", "partial_band", "pulse"]
_META_KEYS = [
    "index", "truth", "out", "resamples", "model_path", "model_sha256",
    "model_sha256_after", "model_unchanged", "n_recordings", "n_used", "n_skipped",
    "skipped", "generated_at",
]
_READING_KEYS = [
    "accuracy", "macro_f1", "recall_by_class", "confusion", "accuracy_ci95",
    "macro_f1_ci95", "folds", "skipped_folds",
]
_REPO_MODELS = Path(__file__).resolve().parents[2] / "models"

#: 源码里的真实件（模块导入时取——早于任何夹具的 monkeypatch）：重采样下限用例与模型
#: 目录缺位用例要在"缺省常量／真实路径算法"下跑，不随模块级合成池夹具的替换而变。
_REAL_MODELS_DIR_PATH = cvr._models_dir_path
_REAL_RESOLVE_MODELS_DIR = shared_models_dir.resolve_models_dir
_REAL_MIN_RESAMPLES = cvr._MIN_RESAMPLES
#: 模块级合成池夹具为求快把重采样下限调到的值（各用例里最小的 resamples 是 50）。
_FAST_MIN_RESAMPLES = 50
#: CLI 的 --resamples 缺省值在 __main__ 导入时从源码常量绑定（真实进程里恒等于源码
#: 下限）。上面顶层的 cli_entry 导入抢在任何夹具之前完成这次绑定——否则会话里第一次
#: 导入 __main__ 若落在夹具调小下限之后，缺省值就跟着漂移。
_REAL_CLI_DEFAULT_RESAMPLES = cli_entry._MIN_RESAMPLES


def _tone_iq(n=4096, freq=0.1):
    """连续单音（complex64）——占空 1.0，不算回退。"""
    return np.exp(1j * 2.0 * np.pi * freq * np.arange(n)).astype(np.complex64)


def _noise_iq(n=4096, seed=11):
    """复高斯噪声（complex64）。"""
    rng = np.random.default_rng(seed)
    return (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64)


def _burst_tone_iq(on=200, off=600, segments=4, freq=0.1):
    """短脉冲串单音（complex64；nfft=256）：on 段 <nfft → 门控后无段可谱分析，特征退回
    全段（fallback_full）。与 test_gate_fallback_counts.py 同型构造。"""
    idx = np.arange(segments * (on + off))
    on_mask = (idx % (on + off)) < on
    return (np.exp(1j * 2.0 * np.pi * freq * idx) * on_mask).astype(np.complex64)


def _scenario(style: str, **wave) -> dict:
    """run 目录的场景副本：波形旋钮＋一组合与波形无关的键（会被配置键去掉）。"""
    scenario = {
        "style": style,
        "fs": 1000000.0,
        "power_dbm": -15.0,
        "backend": "auto",
        "judge_per_threshold": 0.1,
        "record": True,
        "record_max_blocks": 350,
        "baseline_samples": 10,
        "ladder_params": {"max_steps": 8},
        "bands": [[2400, 2483.5]],
        "shielded_box": True,
        "dut_scope": "self_built",
        "repeats": 1,
        "duty_cycle": 0.5,
    }
    scenario.update(wave)
    return scenario


def _register(runs_root, index_path, run_id, style, iq, backend="B210Backend", scenario=None, path=None):
    """写 run_id/recordings/rec.sigmf-{data,meta} 对、run 目录场景副本并登记索引
    （path 可改——缺数据用例）。scenario 以 JSON 写入（JSON 是 YAML 的子集）。"""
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
    if scenario is not None:
        (runs_root / run_id / "scenario.yaml").write_text(
            json.dumps(scenario, ensure_ascii=False), encoding="utf-8"
        )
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


class _Pool:
    """合成池句柄：index／模型／runs 根／坏条目的 path。"""

    def __init__(self, tmp_path: Path, index_path: Path, model_path: Path, gone: str):
        self.index = str(index_path)
        self.model = str(model_path)
        self.global_models = tmp_path / "global-models"
        self.runs_root = tmp_path / "runs_root"
        self.gone = gone

    def run(self, truth_path=None, out_path=None, resamples=200) -> dict:
        """跑脚本（测试统一用小 resamples——合成池夹具把下限 _MIN_RESAMPLES 调到
        _FAST_MIN_RESAMPLES）；out_path 缺省落 tmp 下的缺省位置。"""
        return cv_realdevice(
            self.index,
            truth_path=truth_path,
            out_path=str(self.global_models.parent / "cv.json") if out_path is None else out_path,
            resamples=resamples,
        )


@pytest.fixture(scope="module")
def pool(tmp_path_factory) -> _Pool:
    """模块级合成池（脚本只读，各用例共用）。

    训练索引（另册）：tone（连续单音）×3＋bandlimited_noise（噪声）×3 → 平台
    train_classifier(local) 训出两类模板模型；同文件另拷一份到隔离的"全局模型目录"
    （缺省模型路径用例）。评测池（真机域条目 9 条＋sim 1 条）：
      r-tone-0／r-tone-1：同配置 T1（freq_hz 2450 MHz）——两条的场景副本在 fs／
        power_dbm／record_max_blocks／dut 上不同（与波形无关，不得拆组）；
      r-tone-2／r-tone-3：同配置 T2（freq_hz 2460 MHz）；r-tone-3 的 backend 是
        小写形 b210；
      r-noise-0／r-noise-1：同配置 N1（bandwidth 200 kHz；power_dbm 不同）；
      r-noise-2／r-noise-3：同配置 N2（bandwidth 400 kHz）；
      r-gone-0：path 指向不存在的目录 → 条目级失败、跳过；
      r-sim-0：sim 域 → 剔除、不计条数。
    隔离两处（monkeypatch）：模型目录路径指到 tmp 的全局模型目录——实现只算路径、
    不建目录，把"算路径"那个函数指过去，同时把 shared 模块上会建目录的
    resolve_models_dir 也指过去（实现若回退成直接调它，用例只会红、不在仓内
    fn_work/models 留下目录；平台代码都经 from-import 的名字绑定调用它，不受影响）；
    重采样下限调到 _FAST_MIN_RESAMPLES（R186 下限本身的用例另在缺省常量下跑）。
    """
    tmp_path = tmp_path_factory.mktemp("cv_pool")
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

    index_path = tmp_path / "index_like.json"
    non_wave = {"fs": 2000000.0, "power_dbm": -5.0, "record_max_blocks": 100, "dut": {"source": "nrf24"}}
    tone = _scenario("tone", freq_hz=2450e6)
    _register(runs_root, index_path, "r-tone-0", "tone", _tone_iq(), scenario=tone)
    _register(runs_root, index_path, "r-tone-1", "tone", _tone_iq(freq=0.11), scenario={**tone, **non_wave})
    tone2 = _scenario("tone", freq_hz=2460e6)
    _register(runs_root, index_path, "r-tone-2", "tone", _tone_iq(freq=0.12), scenario=tone2)
    _register(runs_root, index_path, "r-tone-3", "tone", _tone_iq(freq=0.13), backend="b210", scenario=tone2)
    noise1 = _scenario("bandlimited_noise", bandwidth_hz=200e3)
    _register(runs_root, index_path, "r-noise-0", "bandlimited_noise", _noise_iq(seed=200), scenario=noise1)
    _register(
        runs_root, index_path, "r-noise-1", "bandlimited_noise", _noise_iq(seed=201),
        scenario={**noise1, "power_dbm": -5.0},
    )
    noise2 = _scenario("bandlimited_noise", bandwidth_hz=400e3)
    _register(runs_root, index_path, "r-noise-2", "bandlimited_noise", _noise_iq(seed=202), scenario=noise2)
    _register(runs_root, index_path, "r-noise-3", "bandlimited_noise", _noise_iq(seed=203), scenario=noise2)
    gone = str(tmp_path / "nowhere" / "recordings")
    _register(runs_root, index_path, "r-gone-0", "tone", _tone_iq(), path=gone)
    _register(
        runs_root, index_path, "r-sim-0", "bandlimited_noise", _noise_iq(seed=5),
        backend="SimBackend", scenario=noise1,
    )

    handle = _Pool(tmp_path, index_path, model_path, gone)
    handle.global_models.mkdir()
    (handle.global_models / "style_classifier.json").write_bytes(model_path.read_bytes())
    patch = pytest.MonkeyPatch()
    patch.setattr(cvr, "_models_dir_path", lambda repo_root=None: handle.global_models)
    patch.setattr(
        shared_models_dir, "resolve_models_dir", lambda repo_root=None: handle.global_models
    )
    patch.setattr(cvr, "_MIN_RESAMPLES", _FAST_MIN_RESAMPLES)
    yield handle
    patch.undo()


def _snapshot(root: Path) -> dict:
    """目录树快照 {相对路径: (字节数, mtime_ns)}（root 不在位 → 空表）。"""
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _tree(root: Path) -> set:
    """目录树里全部条目的相对路径（目录与文件都算——被建出的空目录也逃不掉；
    root 不在位 → 空集）。"""
    return (
        {str(path.relative_to(root)) for path in root.rglob("*")} if root.exists() else set()
    )


def _sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _matrix_total(reading: dict) -> int:
    return sum(sum(row) for row in reading["confusion"]["matrix"])


# --- 快照形状与键集 ---


def test_cv_realdevice_snapshot_shape_and_keys(pool):
    """快照五键（meta／in_sample／fallback_full_by_class／cv／arms）与键序；meta 十三键
    （model_sha256 之后依次是 model_sha256_after、model_unchanged——运行期间模型没动：
    两次摘要相同、model_unchanged 为 True）；每套每臂读数恰八键；数值 4 位小数、混淆
    矩阵计数为 int；返回值与落盘文件逐键相同；meta 原样记 index／truth／out／
    resamples；n_used＋n_skipped＝n_recordings；六类键齐全；in-sample 具体值 8/8（这个池
    的 8 条全被在库模型判对）；录音级 8 折、配置级 4 折（T1／T2／N1／N2），跳过折 0、
    留出样本合计 8。"""
    snap = pool.run()
    assert list(snap) == ["meta", "in_sample", "fallback_full_by_class", "cv", "arms"]
    assert snap["arms"] == _ARMS
    meta = snap["meta"]
    assert list(meta) == _META_KEYS
    assert meta["index"] == pool.index
    assert meta["truth"] is None
    assert meta["out"] == str(pool.global_models.parent / "cv.json")
    assert meta["resamples"] == 200 and type(meta["resamples"]) is int
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}", meta["generated_at"])
    assert meta["n_recordings"] == 9  # 真机域 9 条（含坏条目）；sim 条目不计
    assert meta["n_used"] == 8
    assert meta["n_skipped"] == 1
    assert meta["n_used"] + meta["n_skipped"] == meta["n_recordings"]
    assert meta["skipped"] == [{"path": pool.gone, "reason": "数据文件不可解析（path 非法／不存在）"}]
    assert meta["model_path"] == str(pool.global_models / "style_classifier.json")
    assert meta["model_sha256"] == _sha256(pool.model)
    assert meta["model_sha256_after"] == meta["model_sha256"]
    assert meta["model_unchanged"] is True
    assert snap["in_sample"]["n"] == 8 and type(snap["in_sample"]["hits"]) is int
    assert snap["in_sample"] == {"hits": 8, "n": 8}
    assert list(snap["fallback_full_by_class"]) == _SIX
    assert all(type(v) is int for v in snap["fallback_full_by_class"].values())

    assert list(snap["cv"]) == _SCHEMES
    for scheme in _SCHEMES:
        assert list(snap["cv"][scheme]) == _ARMS
        for arm in _ARMS:
            reading = snap["cv"][scheme][arm]
            assert list(reading) == _READING_KEYS
            assert type(reading["accuracy"]) is float and type(reading["macro_f1"]) is float
            assert reading["accuracy"] == round(reading["accuracy"], 4)
            assert reading["macro_f1"] == round(reading["macro_f1"], 4)
            assert len(reading["accuracy_ci95"]) == 2 and len(reading["macro_f1_ci95"]) == 2
            assert reading["accuracy_ci95"][0] <= reading["accuracy_ci95"][1]
            assert reading["accuracy_ci95"] == [round(v, 4) for v in reading["accuracy_ci95"]]
            assert reading["folds"] == (8 if scheme == "recording" else 4)
            assert reading["skipped_folds"] == 0
            assert _matrix_total(reading) == 8
            assert sorted(reading["recall_by_class"]) == reading["confusion"]["labels"]
            assert all(
                v == round(v, 4) for v in reading["recall_by_class"].values() if v is not None
            )
            matrix = reading["confusion"]["matrix"]
            n = len(reading["confusion"]["labels"])
            assert len(matrix) == n and all(len(row) == n for row in matrix)
            assert all(type(count) is int for row in matrix for count in row)

    assert json.loads(Path(meta["out"]).read_text(encoding="utf-8")) == snap


# --- 两臂两套都在，且与直调一致 ---


def test_cv_realdevice_two_arms_two_schemes_match_direct_calls(pool):
    """两臂×两套读数齐；逐套逐臂与直调一致——读数（准确率、宏 F1、混淆矩阵、各类召回、
    折数、跳过折数）＝在共用循环取到的同一批特征上直调 leave_one_out_evaluate；区间＝
    bootstrap_interval（录音级不传 groups、配置级传配置键）作用于重放的逐条预测；
    in-sample 与六类回退＝直调 gate_fallback_counts。"""
    snap = pool.run()
    for scheme in _SCHEMES:
        assert sorted(snap["cv"][scheme]) == sorted(_ARMS)

    rows = gfc._collect_entry_features(gfc._load_entries(pool.index))["rows"]
    features = np.vstack([row["feature"] for row in rows])
    truth = [row["style"] for row in rows]
    for scheme, grouped in (("recording", False), ("config", True)):
        keys = [
            cvr._config_key(row["entry"]) if grouped else row["entry"]["run_id"]
            for row in rows
        ]
        report = leave_one_out_evaluate(features, truth, keys, arms=_ARMS)
        for arm in _ARMS:
            reading, direct = snap["cv"][scheme][arm], report[arm]
            assert reading["accuracy"] == round(direct["accuracy"], 4)
            assert reading["macro_f1"] == round(direct["macro_f1"], 4)
            assert reading["confusion"] == direct["confusion"]
            assert reading["recall_by_class"] == {
                label: round(v, 4) for label, v in direct["recall_by_class"].items()
            }
            assert reading["folds"] == report["folds"]
            assert reading["skipped_folds"] == report["skipped_folds"]
            predicted, _ = cvr._replay_predictions(features, truth, keys, arm)
            assert reading["accuracy"] == round(
                float(np.mean([t == p for t, p in zip(truth, predicted)])), 4
            )
            interval = bootstrap_interval(
                truth, predicted, 200, groups=keys if grouped else None
            )
            assert reading["accuracy_ci95"] == interval["accuracy_ci95"]
            assert reading["macro_f1_ci95"] == interval["macro_f1_ci95"]
    counts = gate_fallback_counts(pool.index, pool.model)
    assert snap["in_sample"] == {"hits": counts["in_sample_hits"], "n": len(rows)}
    assert snap["fallback_full_by_class"] == counts["fallback_full_by_class"]
    assert snap["meta"]["skipped"] == counts["skipped"]


def test_cv_realdevice_check_replay_raises_on_drift(pool):
    """重放把关：读数与重放逐条预测对不上（跳过折数／labels／矩阵任一不同）→
    RuntimeError；对得上 → 不抛。"""
    truth = ["a", "a", "b", "b"]
    predicted = ["a", "a", "b", "a"]
    good = {
        "skipped_folds": 0,
        "logreg": {"confusion": {"labels": ["a", "b"], "matrix": [[2, 0], [1, 1]]}},
    }
    cvr._check_replay(good, "logreg", truth, predicted, 0)
    with pytest.raises(RuntimeError, match="不一致"):
        cvr._check_replay(good, "logreg", truth, predicted, 1)
    with pytest.raises(RuntimeError, match="不一致"):
        cvr._check_replay(good, "logreg", truth, ["a", "a", "a", "a"], 0)
    with pytest.raises(RuntimeError, match="不一致"):
        cvr._check_replay(
            {**good, "logreg": {"confusion": {"labels": ["a", "b"], "matrix": [[2, 0], [0, 2]]}}},
            "logreg", truth, predicted, 0,
        )


# --- 配置键：无关键不拆组、pulse 只看两个旋钮、读不到自成一组 ---


def test_cv_realdevice_config_key_pulse_keeps_only_two_knobs(tmp_path, monkeypatch):
    """配置键逐条直测（run 目录在 tmp，path 为相对路径——按平台口径相对 cwd）：
    ①两条 pulse 只差 duty_cycle／period_s／power_dbm → 键相同，且恰是两个旋钮的
    JSON 串；②pulse 的 repeat_hz 不同 → 键不同；③非 pulse（chirp）的 duty_cycle
    不同 → 键不同（duty_cycle 留在签名里）；④非 pulse 只差无关键（fs／power_dbm／
    dut／dut_freq_hz／channel_note）→ 键相同；⑤读不到 scenario.yaml（缺失／损坏／
    非映射）→ "unknown|<run_id>"，各自成一组、互不相同，也不与任何读得到的键相同。"""
    monkeypatch.chdir(tmp_path)

    def make(run_id: str, scenario) -> dict:
        (tmp_path / "runs" / run_id / "recordings").mkdir(parents=True)
        if scenario is not None:
            body = scenario if isinstance(scenario, str) else json.dumps(scenario)
            (tmp_path / "runs" / run_id / "scenario.yaml").write_text(body, encoding="utf-8")
        return {"run_id": run_id, "path": f"runs/{run_id}/recordings"}

    pulse = _scenario("pulse", pulse_width_s=0.0005, repeat_hz=1000, duty_cycle=0.5, period_s=0.001)
    p0 = make("p0", pulse)
    p1 = make("p1", {**pulse, "duty_cycle": 0.9, "period_s": 0.002, "power_dbm": -5.0})
    p2 = make("p2", {**pulse, "repeat_hz": 2000})
    c0 = make("c0", _scenario("chirp", freq_hz=2450e6))
    c1 = make("c1", _scenario("chirp", freq_hz=2450e6, duty_cycle=0.9))
    t0 = make("t0", _scenario("tone", freq_hz=2450e6))
    t1 = make(
        "t1",
        _scenario("tone", freq_hz=2450e6, fs=2000000.0, power_dbm=-5.0, dut={"source": "nrf24"},
                  dut_freq_hz=2476e6, channel_note="同信道"),
    )
    u0 = make("u0", None)
    u1 = make("u1", "{not yaml")
    u2 = make("u2", "- just\n- a list\n")
    key = cvr._config_key
    assert key(p0) == key(p1) == json.dumps({"pulse_width_s": 0.0005, "repeat_hz": 1000}, sort_keys=True)
    assert key(p0) != key(p2)
    assert key(c0) != key(c1)
    assert key(t0) == key(t1)
    assert len({key(c0), key(t0), key(p0)}) == 3
    assert [key(entry) for entry in (u0, u1, u2)] == ["unknown|u0", "unknown|u1", "unknown|u2"]


def test_cv_realdevice_config_key_run_dir_resolution(tmp_path, monkeypatch):
    """run 目录定位：条目 'run_dir' 显式键优先于 path 的父目录；path 直指数据文件时
    再上一级；run_id 缺时未知形配置键与录音键都用 path。"""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "runs" / "x" / "recordings").mkdir(parents=True)
    scenario = _scenario("tone", freq_hz=2450e6)
    (tmp_path / "runs" / "x" / "scenario.yaml").write_text(json.dumps(scenario), encoding="utf-8")
    data = tmp_path / "runs" / "x" / "recordings" / "rec.sigmf-data"
    data.write_bytes(b"\0" * 8)
    expected = json.dumps(
        {k: v for k, v in scenario.items() if k not in cvr._NON_WAVE_KEYS}, sort_keys=True
    )
    assert cvr._config_key({"run_id": "x", "path": str(data)}) == expected
    explicit = {"run_id": "y", "path": "runs/elsewhere/recordings", "run_dir": "runs/x"}
    assert cvr._config_key(explicit) == expected
    assert cvr._config_key({"path": "runs/none/recordings"}) == "unknown|runs/none/recordings"
    assert cvr._recording_key({"path": "runs/none/recordings"}) == "runs/none/recordings"
    assert cvr._recording_key({"run_id": "r", "path": "runs/r/recordings"}) == "r"


# --- 真值清单：覆盖与缺失跳过 ---


def test_cv_realdevice_truth_list_overrides_entry_style(pool, tmp_path):
    """真值清单 {run_id: style} 覆盖条目真值：把一条 tone 改记 chirp 后，录音级混淆
    矩阵的 labels 出现 chirp（chirp 从此是折内训练类——在库模型只有 tone／
    bandlimited_noise 两类模板，索引真值里也没有 chirp，出现在 labels 里只能来自被
    覆盖的真值）；该条自己留出的那一折因训练折没有 chirp 而跳过（留一评估既有口径：
    录音级留出样本合计 7、跳过 1 折；配置级整组 T2 留出同样跳过：合计 6）；meta.truth
    原样记清单路径；n_used 仍 8、跳过仍 1。"""
    entries = json.loads(Path(pool.index).read_text(encoding="utf-8"))["entries"]
    truth_map = {e["run_id"]: e["style"] for e in entries if e["backend"] != "SimBackend"}
    truth_map["r-tone-2"] = "chirp"
    truth_path = tmp_path / "truth_override.json"
    truth_path.write_text(json.dumps(truth_map), encoding="utf-8")
    snap = pool.run(truth_path=str(truth_path), out_path=str(tmp_path / "override.json"))
    assert snap["meta"]["truth"] == str(truth_path)
    assert snap["meta"]["n_used"] == 8 and snap["meta"]["n_skipped"] == 1
    for arm in _ARMS:
        assert "chirp" in snap["cv"]["recording"][arm]["confusion"]["labels"]
        assert _matrix_total(snap["cv"]["recording"][arm]) == 7
        assert snap["cv"]["recording"][arm]["skipped_folds"] == 1
        assert _matrix_total(snap["cv"]["config"][arm]) == 6
        assert snap["cv"]["config"][arm]["skipped_folds"] == 1
    assert "chirp" not in pool.run()["cv"]["recording"]["template"]["confusion"]["labels"]


def test_cv_realdevice_truth_list_missing_entry_skipped(pool, tmp_path):
    """清单里查不到真值的真机域条目 → 跳过并进 skipped（不拿条目 style 顶替、不猜）：
    清单缺 r-tone-3（好条目）与 r-gone-0（本就跳过的坏条目）→ n_used 7、n_skipped 2，
    原因都写明查不到（真值在取数之前查；按索引序）；n_used＋n_skipped 仍＝n_recordings。"""
    entries = json.loads(Path(pool.index).read_text(encoding="utf-8"))["entries"]
    truth_map = {
        e["run_id"]: e["style"]
        for e in entries
        if e["backend"] != "SimBackend" and e["run_id"] not in ("r-tone-3", "r-gone-0")
    }
    truth_path = tmp_path / "truth_missing.json"
    truth_path.write_text(json.dumps(truth_map), encoding="utf-8")
    snap = pool.run(truth_path=str(truth_path), out_path=str(tmp_path / "missing.json"))
    assert snap["meta"]["n_used"] == 7
    assert snap["meta"]["n_skipped"] == 2
    assert snap["meta"]["n_used"] + snap["meta"]["n_skipped"] == snap["meta"]["n_recordings"] == 9
    assert snap["meta"]["skipped"] == [
        {
            "path": str(pool.runs_root / "r-tone-3" / "recordings"),
            "reason": "真值清单里查不到该条目的真值（run_id='r-tone-3'）",
        },
        {"path": pool.gone, "reason": "真值清单里查不到该条目的真值（run_id='r-gone-0'）"},
    ]


# --- 条目级失败：跳过并如实报告（不抛、不短路） ---


def test_cv_realdevice_entry_level_failures_skipped_not_raised(pool, tmp_path, monkeypatch):
    """坏条目三条（空文件／缺 style／帧规模超限）混在好条目里：逐条跳过不抛，skipped
    按索引序带 path 与原因；n_used＋n_skipped＝n_recordings；in_sample.n＝n_used；
    录音级留出样本合计＝n_used。这个池的配置级每组只有一个类（T1 只有 tone、N1 只有
    noise）→ 两折都因留出类在训练折里不存在而跳过：零评估样本——读数 accuracy、
    macro_f1 与两个区间皆为 None（宏 F1 不出 0.0 这种像是测得的数）、folds＝
    skipped_folds＝2，不抛；终端表里该套两行的读数格全记"—"。索引与录音在本用例
    内另造，在库模型目录与重采样下限借模块级合成池夹具的隔离（显式声明——不靠
    "夹具恰好还在位"）。帧规模超限只把平台常量 _MAX_SPEC_ELEMENTS 调低（monkeypatch，
    用后还原）——走平台 make_spectrogram 的真实拒收路径。"""
    runs_root = tmp_path / "runs_root"
    index_path = tmp_path / "index_mixed.json"
    tone = _scenario("tone", freq_hz=2450e6)
    noise = _scenario("bandlimited_noise", bandwidth_hz=200e3)
    _register(runs_root, index_path, "m-tone-0", "tone", _tone_iq(), scenario=tone)
    _register(runs_root, index_path, "m-tone-1", "tone", _tone_iq(freq=0.1), scenario=tone)
    _register(runs_root, index_path, "m-noise-0", "bandlimited_noise", _noise_iq(seed=7), scenario=noise)
    _register(runs_root, index_path, "m-noise-1", "bandlimited_noise", _noise_iq(seed=8), scenario=noise)
    _register(runs_root, index_path, "m-empty-0", "tone", _tone_iq(), scenario=tone)
    (runs_root / "m-empty-0" / "recordings" / "rec.sigmf-data").write_bytes(b"")
    _register(runs_root, index_path, "m-nostyle-0", "tone", _tone_iq(), scenario=tone)
    _register(runs_root, index_path, "m-cap-0", "tone", _tone_iq(n=8192), scenario=tone)
    data = json.loads(index_path.read_text(encoding="utf-8"))
    del data["entries"][5]["style"]  # 登记后再改成缺 style
    index_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(spectrogram_module, "_MAX_SPEC_ELEMENTS", 8000)

    snap = cv_realdevice(str(index_path), out_path=str(tmp_path / "mixed.json"), resamples=100)
    assert snap["meta"]["n_recordings"] == 7
    assert snap["meta"]["n_used"] == 4
    assert snap["meta"]["n_skipped"] == 3
    assert snap["meta"]["n_used"] + snap["meta"]["n_skipped"] == snap["meta"]["n_recordings"]
    assert snap["in_sample"]["n"] == 4

    def rec_dir(run_id: str) -> str:
        return str(runs_root / run_id / "recordings")

    brief = [(s["path"], s["reason"].split("（")[0].split(":")[0]) for s in snap["meta"]["skipped"]]
    assert brief == [
        (rec_dir("m-empty-0"), "数据文件不可读或为空"),
        (rec_dir("m-nostyle-0"), "缺 style"),
        (rec_dir("m-cap-0"), "谱图帧规模超上限"),
    ]
    for arm in _ARMS:
        assert _matrix_total(snap["cv"]["recording"][arm]) == 4
        reading = snap["cv"]["config"][arm]
        assert _matrix_total(reading) == 0 and reading["accuracy"] is None
        assert reading["macro_f1"] is None  # 零评估样本：与 accuracy 同口径，不是 0.0
        assert reading["accuracy_ci95"] is None and reading["macro_f1_ci95"] is None
        assert reading["folds"] == 2 and reading["skipped_folds"] == 2

    # 终端表：四行里配置级（第 2、4 行）的读数格全是"—"，不出"0.0000"——准确率、宏 F1
    # 各一格，两个召回格（bandlimited_noise、tone）各一格，共四格（读数缺时区间不另占格）。
    lines = format_table(snap).splitlines()
    rows = [line.split() for line in lines[1:5]]
    assert [(row[0], row[1]) for row in rows] == [
        (arm, scheme) for arm in _ARMS for scheme in _SCHEMES
    ]
    for row in (rows[1], rows[3]):
        assert row[2:] == ["—"] * 4
    for row in (rows[0], rows[2]):  # 录音级照常出数
        assert re.fullmatch(r"\d\.\d{4}", row[2]) and re.fullmatch(r"\d\.\d{4}", row[5])


def test_cv_realdevice_no_usable_recording_reports_infeasible(pool, tmp_path):
    """池里没有可用的真机域条目（全 sim 索引）：不抛——快照照出，n_used 0，两套两臂
    读数全 None 并带 error 说明（留一不可行；键＝八键＋error），终端表照印。"""
    entries = json.loads(Path(pool.index).read_text(encoding="utf-8"))["entries"]
    sim_only = tmp_path / "sim_only.json"
    sim_only.write_text(
        json.dumps({"version": 1, "entries": [e for e in entries if e["backend"] == "SimBackend"]}),
        encoding="utf-8",
    )
    snap = cv_realdevice(str(sim_only), out_path=str(tmp_path / "sim.json"), resamples=50)
    assert snap["meta"]["n_recordings"] == 0 and snap["meta"]["n_used"] == 0
    assert snap["in_sample"] == {"hits": 0, "n": 0}
    for scheme in _SCHEMES:
        for arm in _ARMS:
            reading = snap["cv"][scheme][arm]
            assert reading == {
                "accuracy": None,
                "macro_f1": None,
                "recall_by_class": {},
                "confusion": {"labels": [], "matrix": []},
                "accuracy_ci95": None,
                "macro_f1_ci95": None,
                "folds": 0,
                "skipped_folds": None,
                "error": "留一不可行：真值类别数 0 < 2；不同的组数 0 < 2",
            }
    table = format_table(snap)
    lines = table.splitlines()
    assert len(lines) == 8  # 表头＋四行＋合计行＋两条注记（每套一条）
    assert "in-sample 0/0" in lines[5]
    assert [line.split("：")[0] for line in lines[6:]] == ["注 recording", "注 config"]
    assert all("留一不可行：真值类别数 0 < 2；不同的组数 0 < 2" in line for line in lines[6:])


def test_cv_realdevice_single_config_group_reports_config_scheme_infeasible(pool, tmp_path):
    """配置级只成一个组（各条目的场景副本逐键相同）→ 配置级留一不可行：该套两臂读数
    全 None 并带 error（不同的组数 1 < 2）；录音级照常出数；不抛。"""
    runs_root = tmp_path / "runs_root"
    index_path = tmp_path / "index_one_config.json"
    same = _scenario("tone", freq_hz=2450e6)
    for i in range(3):
        _register(runs_root, index_path, f"c-tone-{i}", "tone", _tone_iq(freq=0.1 + 0.01 * i), scenario=same)
        _register(runs_root, index_path, f"c-noise-{i}", "bandlimited_noise", _noise_iq(seed=30 + i), scenario=same)
    snap = cv_realdevice(str(index_path), out_path=str(tmp_path / "one.json"), resamples=50)
    assert snap["meta"]["n_used"] == 6
    for arm in _ARMS:
        assert snap["cv"]["config"][arm]["error"] == "留一不可行：不同的组数 1 < 2"
        assert snap["cv"]["config"][arm]["folds"] == 1
        assert snap["cv"]["config"][arm]["accuracy"] is None
        assert snap["cv"]["recording"][arm]["accuracy"] is not None
        assert snap["cv"]["recording"][arm]["folds"] == 6


def test_cv_realdevice_call_level_errors_raise(pool, tmp_path, monkeypatch):
    """调用级错误照旧上抛、不写 out_path：索引缺失／非法 JSON／结构错；真值清单缺失／
    结构错（值非 str）；在库模型缺失；resamples 非正 int（bool 拒）。"""
    out = tmp_path / "never.json"
    with pytest.raises(FileNotFoundError):
        cv_realdevice(str(tmp_path / "no_index.json"), out_path=str(out))
    bad = tmp_path / "bad_index.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        cv_realdevice(str(bad), out_path=str(out))
    bad.write_text(json.dumps({"version": 1, "entries": ["oops"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="结构错"):
        cv_realdevice(str(bad), out_path=str(out))
    with pytest.raises(FileNotFoundError):
        cv_realdevice(pool.index, truth_path=str(tmp_path / "no_truth.json"), out_path=str(out))
    truth = tmp_path / "truth_bad.json"
    truth.write_text(json.dumps({"r-tone-0": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="真值清单结构错"):
        cv_realdevice(pool.index, truth_path=str(truth), out_path=str(out))
    empty = tmp_path / "empty-models"
    empty.mkdir()
    monkeypatch.setattr(cvr, "_models_dir_path", lambda repo_root=None: empty)
    with pytest.raises(FileNotFoundError):
        cv_realdevice(pool.index, out_path=str(out))
    monkeypatch.undo()
    for bad_resamples in (0, -1, 2.5, True):
        with pytest.raises(ValueError, match="resamples"):
            cv_realdevice(pool.index, out_path=str(out), resamples=bad_resamples)
    assert not out.exists()


# --- 确定性 ---


def test_cv_realdevice_deterministic_except_generated_at(pool, tmp_path):
    """同输入两次运行：返回值除 meta.generated_at 外逐键相同；落盘文件除
    generated_at 那一行外逐字节相同。"""
    out_path = str(tmp_path / "same" / "cv.json")
    first = pool.run(out_path=out_path)
    first_bytes = Path(out_path).read_bytes()
    second = pool.run(out_path=out_path)
    second_bytes = Path(out_path).read_bytes()
    first["meta"]["generated_at"] = second["meta"]["generated_at"] = None
    assert first == second
    pattern = re.compile(rb'"generated_at": "[^"]*"')
    assert pattern.sub(b"", first_bytes) == pattern.sub(b"", second_bytes)
    assert pattern.search(first_bytes)


# --- 只读：在库模型 sha256 与 models 目录清单不变；产物只写 out_path ---


def test_cv_realdevice_read_only_model_sha256_and_models_dir_unchanged(pool, tmp_path):
    """运行前后：模型文件 sha256 不变且与快照 meta.model_sha256（运行前的值）、
    model_sha256_after（收尾再算的值）都相同，model_unchanged 为 True；隔离模型目录与
    仓内 fn_work/models 的文件清单（字节数＋mtime_ns）逐项不变。"""
    before = hashlib.sha256(Path(pool.model).read_bytes()).hexdigest()
    models_before = _snapshot(pool.global_models)
    repo_before = _snapshot(_REPO_MODELS)
    snap = pool.run(out_path=str(tmp_path / "ro" / "cv.json"))
    after = hashlib.sha256(Path(pool.model).read_bytes()).hexdigest()
    assert after == before == snap["meta"]["model_sha256"] == snap["meta"]["model_sha256_after"]
    assert snap["meta"]["model_unchanged"] is True
    assert _snapshot(pool.global_models) == models_before
    assert _snapshot(_REPO_MODELS) == repo_before
    assert (tmp_path / "ro" / "cv.json").is_file()


def test_cv_realdevice_out_path_parent_created_and_refused_in_models_dir(pool, tmp_path, monkeypatch):
    """out_path 的父目录不存在 → 自动创建后落盘；out_path 落在模型目录之下 →
    ValueError（此时还没取特征、不写任何文件）。"""
    monkeypatch.setattr(
        gfc, "_entry_feature",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应取特征")),
    )
    with pytest.raises(ValueError, match="不得落在模型目录下"):
        cv_realdevice(pool.index, out_path=str(pool.global_models / "cv.json"), resamples=50)
    assert not (pool.global_models / "cv.json").exists()
    monkeypatch.undo()
    deep = tmp_path / "a" / "b" / "c" / "cv.json"
    assert pool.run(out_path=str(deep))["meta"]["out"] == str(deep)
    assert deep.is_file()


def test_cv_realdevice_default_model_path_matches_gate_fallback_counts(pool, monkeypatch):
    """缺省模型路径与 gate_fallback_counts 同一处（平台缺省真机域模型文件）；读数
    （in-sample／回退）与直接调它逐值相同。"""
    monkeypatch.setattr(gfc, "_models_dir_path", lambda repo_root=None: pool.global_models)
    expected = str(resolve_domain_model("b210", models_dir=str(pool.global_models))[1])
    snap = cv_realdevice(pool.index, out_path=str(pool.global_models.parent / "d.json"), resamples=50)
    assert snap["meta"]["model_path"] == expected
    counts = gate_fallback_counts(pool.index)
    assert snap["in_sample"]["hits"] == counts["in_sample_hits"]
    assert snap["fallback_full_by_class"] == counts["fallback_full_by_class"]
    assert snap["meta"]["skipped"] == counts["skipped"]


# --- 特征只取一次；两套留一各调一次 leave_one_out_evaluate ---


def test_cv_realdevice_extracts_each_recording_once(pool, monkeypatch):
    """特征只取一次：给共用循环里的单条取特征函数打计数桩——每条真机域条目恰被调用
    一次（含随后被跳过的坏条目；两臂两套留一、in-sample、区间都不再取特征），sim 条目
    不取；leave_one_out_evaluate 恰调两次，第一次收录音级键（run_id）、第二次收配置级
    键（scenario 波形旋钮签名的 JSON 串），两次都是两臂；重放把关 _check_replay 两套
    ×两臂逐臂各调一次。"""
    feature_calls: list = []
    loo_calls: list = []
    checks: list = []
    original_feature = gfc._entry_feature
    original_loo, original_check = cvr.leave_one_out_evaluate, cvr._check_replay

    def counting_feature(entry, style_of=gfc._entry_style):
        feature_calls.append(entry.get("run_id"))
        return original_feature(entry, style_of)

    def spying_loo(features, truth, groups, arms):
        loo_calls.append((list(groups), list(arms)))
        return original_loo(features, truth, groups, arms)

    monkeypatch.setattr(gfc, "_entry_feature", counting_feature)
    def spying_check(report, arm, truth, predicted, skipped):
        checks.append(arm)
        return original_check(report, arm, truth, predicted, skipped)

    monkeypatch.setattr(cvr, "leave_one_out_evaluate", spying_loo)
    monkeypatch.setattr(cvr, "_check_replay", spying_check)
    snap = pool.run()
    entries = json.loads(Path(pool.index).read_text(encoding="utf-8"))["entries"]
    real_ids = [e["run_id"] for e in entries if e["backend"] != "SimBackend"]
    assert len(feature_calls) == len(real_ids) == snap["meta"]["n_recordings"] == 9
    assert sorted(feature_calls) == sorted(real_ids)
    assert "r-sim-0" not in feature_calls
    assert [arms for _, arms in loo_calls] == [_ARMS, _ARMS]
    recording_keys, config_keys = loo_calls[0][0], loo_calls[1][0]
    assert recording_keys == [e["run_id"] for e in entries if e["run_id"] not in ("r-gone-0", "r-sim-0")]
    assert all(key.startswith("{") and key.endswith("}") for key in config_keys)
    assert len(set(config_keys)) == 4  # T1／T2／N1／N2
    assert checks == ["template", "logreg"] * 2  # 重放把关逐臂都调（两套×两臂）


# --- 终端同口径表 ---


def test_format_table_lists_both_arms_and_schemes(pool):
    """同口径表：表头一行＋四行（行＝臂×留一套别，次序 template／logreg × recording／
    config）＋ in-sample 与回退合计、跳过条数一行；列＝准确率及其区间、宏 F1 及其
    区间、各类召回（类名在表头）；不含首尾换行。"""
    table = format_table(pool.run())
    lines = table.splitlines()
    assert len(lines) == 6
    rows = [line.split() for line in lines[1:5]]
    assert [(row[0], row[1]) for row in rows] == [
        (arm, scheme) for arm in _ARMS for scheme in _SCHEMES
    ]
    for row in rows:
        accuracy, macro_f1 = row[2], row[5]
        assert re.fullmatch(r"\d\.\d{4}", accuracy) and re.fullmatch(r"\d\.\d{4}", macro_f1)
        assert re.fullmatch(r"\[\d\.\d{4},", row[3]) and re.fullmatch(r"\d\.\d{4}\]", row[4])
        assert re.fullmatch(r"\[\d\.\d{4},", row[6]) and re.fullmatch(r"\d\.\d{4}\]", row[7])
    assert "tone" in lines[0] and "bandlimited_noise" in lines[0]
    assert lines[5].startswith("in-sample ")
    assert "fallback_full 合计" in lines[5] and "跳过 1/9" in lines[5]


# --- 入口：参数解析与退出码 ---


def test_main_success_exit0_prints_table_and_snapshot_path(pool, tmp_path, capsys):
    """`main(--index … --out … --resamples …)`：退出 0；标准输出＝同口径表＋快照路径行，
    标准错误为空；快照 meta 原样记 out／resamples；--truth 给了则记清单路径并生效。"""
    from src.cv_realdevice.__main__ import main

    out = tmp_path / "cli" / "cv.json"
    rc = main(["--index", pool.index, "--out", str(out), "--resamples", "120"])
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert [(line.split()[0], line.split()[1]) for line in lines[1:5]] == [
        (arm, scheme) for arm in _ARMS for scheme in _SCHEMES
    ]
    assert lines[-1] == f"快照: {out}"
    snap = json.loads(out.read_text(encoding="utf-8"))
    assert snap["meta"]["out"] == str(out)
    assert snap["meta"]["resamples"] == 120
    assert snap["meta"]["truth"] is None

    entries = json.loads(Path(pool.index).read_text(encoding="utf-8"))["entries"]
    truth = tmp_path / "truth.json"
    truth.write_text(
        json.dumps({e["run_id"]: e["style"] for e in entries if e["backend"] != "SimBackend"}),
        encoding="utf-8",
    )
    assert main(["--index", pool.index, "--truth", str(truth), "--out", str(out)]) == 0
    snap = json.loads(out.read_text(encoding="utf-8"))
    assert snap["meta"]["truth"] == str(truth)
    assert snap["meta"]["resamples"] == 2000  # --resamples 缺省


def test_main_errors_exit_nonzero_with_message_on_stderr(pool, tmp_path, capsys):
    """索引缺失／真值清单缺失 → 非零退出，错误信息走标准错误、标准输出为空、不写快照；
    缺 --index → argparse 报错退出码 2。"""
    from src.cv_realdevice.__main__ import main

    out = tmp_path / "cli_err.json"
    rc = main(["--index", str(tmp_path / "nope.json"), "--out", str(out)])
    captured = capsys.readouterr()
    assert rc != 0
    assert captured.out == "" and "ERR" in captured.err and "nope.json" in captured.err
    rc = main(["--index", pool.index, "--truth", str(tmp_path / "no_truth.json"), "--out", str(out)])
    captured = capsys.readouterr()
    assert rc != 0
    assert captured.out == "" and "no_truth.json" in captured.err
    assert not out.exists()
    with pytest.raises(SystemExit) as exc:
        main(["--out", str(out)])
    assert exc.value.code == 2
    assert "ERR" not in capsys.readouterr().err  # argparse 自己的用法提示


def test_python_m_entry_exits_zero(pool, tmp_path, monkeypatch, capsys):
    """`python -m src.cv_realdevice` 的模块级入口（runpy 以 __main__ 名跑）：成功 →
    SystemExit(0)，标准输出末行是快照路径。"""
    out = tmp_path / "cli_mod.json"
    # 前面的用例已把 __main__ 当普通模块导入过：先从 sys.modules 摘掉，runpy 才按 __main__ 重跑
    monkeypatch.delitem(sys.modules, "src.cv_realdevice.__main__", raising=False)
    monkeypatch.setattr(
        sys, "argv", ["src.cv_realdevice", "--index", pool.index, "--out", str(out), "--resamples", "50"]
    )
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("src.cv_realdevice.__main__", run_name="__main__")
    assert exc.value.code == 0
    assert capsys.readouterr().out.splitlines()[-1] == f"快照: {out}"
    assert out.is_file()


# --- 重采样下限（R186"重采样 ≥2000 次"）：缺省常量下 1999 被拒、2000 被接受 ---


def test_cv_realdevice_resamples_floor_at_default_constant(tmp_path, monkeypatch):
    """缺省常量下（装回源码的 _MIN_RESAMPLES，不借合成池夹具——它为求快调小了下限）：
    下限＝2000；resamples=1999 → ValueError，消息点名参数 resamples、收到的值 1999、
    R186 下限 2000；2000 被接受——越过重采样这道检查（同一个缺失的索引：1999 败在
    ValueError，2000 败在索引缺失的 FileNotFoundError）。下限之下无论什么值都拒。"""
    monkeypatch.setattr(cvr, "_MIN_RESAMPLES", _REAL_MIN_RESAMPLES)
    assert _REAL_MIN_RESAMPLES == 2000
    missing = str(tmp_path / "no_index.json")
    with pytest.raises(ValueError) as exc:
        cv_realdevice(missing, resamples=1999)
    message = str(exc.value)
    assert all(part in message for part in ("resamples", "1999", "2000", "R186"))
    for rejected in (1, 50, 1998, 1999):
        with pytest.raises(ValueError, match="resamples"):
            cv_realdevice(missing, resamples=rejected)
    for accepted in (2000, 2001, 5000):
        with pytest.raises(FileNotFoundError):  # 越过重采样检查，败在索引缺失
            cv_realdevice(missing, resamples=accepted)


def test_main_resamples_floor_at_default_constant(tmp_path, monkeypatch, capsys):
    """CLI 的同一道下限，缺省常量下：--resamples 1999 → 退出码 2、ERR 行点名 resamples／
    1999／2000／R186、不写快照；--resamples 2000 与不带 --resamples（缺省）都被接受
    （败在索引缺失，ERR 行里不是 resamples）；缺省值＝源码下限。"""
    from src.cv_realdevice.__main__ import main

    monkeypatch.setattr(cvr, "_MIN_RESAMPLES", _REAL_MIN_RESAMPLES)
    assert _REAL_CLI_DEFAULT_RESAMPLES == _REAL_MIN_RESAMPLES == 2000
    missing = str(tmp_path / "no_index.json")
    out = tmp_path / "never.json"
    rc = main(["--index", missing, "--out", str(out), "--resamples", "1999"])
    captured = capsys.readouterr()
    assert rc == 2 and captured.out == ""
    assert captured.err.startswith("ERR ")
    assert all(part in captured.err for part in ("resamples", "1999", "2000", "R186"))
    assert not out.exists()
    for extra in (["--resamples", "2000"], []):
        rc = main(["--index", missing, "--out", str(out), *extra])
        captured = capsys.readouterr()
        assert rc == 2 and captured.out == ""
        assert "no_index.json" in captured.err  # 败在索引缺失
        assert not captured.err.startswith("ERR resamples")  # 不是重采样下限拒的
    assert not out.exists()


def test_cv_realdevice_resamples_2000_accepted_end_to_end(pool, tmp_path, monkeypatch):
    """下限取源码缺省值 2000 时的端到端：resamples=2000 跑通——快照落盘、meta.resamples
    记 2000、四组读数的两个区间都在位；1999 在取特征之前就被拒（特征函数打桩，断言
    没被调到）、不写 out_path。"""
    monkeypatch.setattr(cvr, "_MIN_RESAMPLES", _REAL_MIN_RESAMPLES)
    out = tmp_path / "floor" / "cv.json"
    snap = pool.run(out_path=str(out), resamples=2000)
    assert snap["meta"]["resamples"] == 2000 and out.is_file()
    for scheme in _SCHEMES:
        for arm in _ARMS:
            reading = snap["cv"][scheme][arm]
            assert len(reading["accuracy_ci95"]) == 2 and len(reading["macro_f1_ci95"]) == 2
            assert reading["accuracy_ci95"][0] <= reading["accuracy_ci95"][1]
    monkeypatch.setattr(
        gfc, "_entry_feature",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应取特征")),
    )
    never = tmp_path / "never.json"
    with pytest.raises(ValueError, match="resamples"):
        pool.run(out_path=str(never), resamples=1999)
    assert not never.exists()


# --- 模型目录缺位：只算路径、不建目录（函数与 CLI） ---


def test_models_dir_path_follows_resolve_models_dir_anchoring_without_creating(tmp_path):
    """模型目录路径与 shared resolve_models_dir 同一锚定规则、但不建目录（防两处算法
    漂移）：缺省锚＝它的缺省仓库根（文件位置上溯，cwd 无关）；显式给根则按其所指拼
    fn_work/models；把它的缺省锚指到 tmp 后，两者算出同一路径——目录不在位时本函数
    不建，目录在位后与 resolve_models_dir() 的返回值相同（此时它的 mkdir 是 no-op）。"""
    real, shared = _REAL_MODELS_DIR_PATH, shared_models_dir
    assert real() == Path(shared._DEFAULT_REPO_ROOT, "fn_work", "models")
    root = tmp_path / "repo"
    assert real(root) == root / "fn_work" / "models"
    assert not root.exists()  # 连 fn_work/ 都没建
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(shared, "_DEFAULT_REPO_ROOT", root)
        (root / "fn_work").mkdir(parents=True)
        assert real() == root / "fn_work" / "models"
        assert not (root / "fn_work" / "models").exists()
        (root / "fn_work" / "models").mkdir()
        before = _tree(root)
        assert real() == resolve_models_dir() == real(root)
        assert _tree(root) == before


def _missing_models_layout(tmp_path, fn_work_exists: bool):
    """模型目录缺位的临时布局 → (假仓库根, 索引路径, 该当报错的模型目录路径)。假仓库根下
    fn_work/ 在位与否两档（后者连 fn_work/ 都不建）；索引是合法的空条目表，放在假仓库根
    之外——根下有什么、调完还该有什么。"""
    repo = tmp_path / "fake_repo"
    if fn_work_exists:
        (repo / "fn_work").mkdir(parents=True)
    index = tmp_path / "elsewhere" / "index.json"
    index.parent.mkdir()
    index.write_text(json.dumps({"version": 1, "entries": []}), encoding="utf-8")
    return repo, index, repo / "fn_work" / "models"


def _arm_missing_models_layout(monkeypatch, repo) -> None:
    """让模型目录缺位用例跑真实的路径算法、在源码缺省常量下：缺省锚指到假仓库根，
    并装回源码真实的 _models_dir_path、shared resolve_models_dir 与重采样下限（CLI 的
    --resamples 缺省取自源码常量；都不随合成池夹具的替换而变）。"""
    monkeypatch.setattr(shared_models_dir, "_DEFAULT_REPO_ROOT", repo)
    monkeypatch.setattr(cvr, "_models_dir_path", _REAL_MODELS_DIR_PATH)
    monkeypatch.setattr(shared_models_dir, "resolve_models_dir", _REAL_RESOLVE_MODELS_DIR)
    monkeypatch.setattr(cvr, "_MIN_RESAMPLES", _REAL_MIN_RESAMPLES)


@pytest.mark.parametrize("fn_work_exists", [True, False], ids=["fn_work_in_place", "nothing_in_place"])
def test_cv_realdevice_missing_models_dir_raises_and_creates_nothing(
    tmp_path, monkeypatch, fn_work_exists
):
    """模型目录缺位：FileNotFoundError（消息点名那个路径）、不建目录——调完之后
    fn_work/models 乃至整棵假仓库根都原样（fn_work/ 本就不在位的那一档，连它也不建）；
    没取特征、没写快照。真实的路径算法全程执行，只把 shared resolve_models_dir 的
    缺省锚指到假仓库根（修复前：这里会先建出 fn_work/models，再报模型文件缺失）。"""
    repo, index, expected = _missing_models_layout(tmp_path, fn_work_exists)
    _arm_missing_models_layout(monkeypatch, repo)
    monkeypatch.setattr(
        gfc, "_entry_feature",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应取特征")),
    )
    before = _tree(repo)
    out = tmp_path / "out" / "cv.json"
    with pytest.raises(FileNotFoundError) as exc:
        cv_realdevice(str(index), out_path=str(out))
    assert "模型目录不在位" in str(exc.value) and str(expected) in str(exc.value)
    assert not expected.exists()
    assert _tree(repo) == before
    assert not out.parent.exists()


def test_main_missing_models_dir_exits_2_and_creates_nothing(tmp_path, monkeypatch, capsys):
    """CLI 同一情形：模型目录缺位 → 退出码 2、ERR 行点名那个路径、标准输出为空、不写
    快照；目录仍不存在、假仓库根原样。"""
    from src.cv_realdevice.__main__ import main

    repo, index, expected = _missing_models_layout(tmp_path, True)
    _arm_missing_models_layout(monkeypatch, repo)
    before = _tree(repo)
    out = tmp_path / "out" / "cv.json"
    rc = main(["--index", str(index), "--out", str(out)])
    captured = capsys.readouterr()
    assert rc == 2 and captured.out == ""
    assert captured.err.startswith("ERR ")
    assert "模型目录不在位" in captured.err and str(expected) in captured.err
    assert not expected.exists() and not out.exists()
    assert _tree(repo) == before


# --- 收尾自证：运行期间在库模型文件变了，如实记、不抛 ---


@pytest.mark.parametrize("action", ["rewritten", "removed"])
def test_cv_realdevice_model_touched_during_run_is_recorded_not_raised(
    pool, tmp_path, monkeypatch, action
):
    """收尾自证：取完特征之后在库模型文件变了——照常跑完、快照照出、不抛；
    meta.model_sha256 仍是运行前的摘要，model_unchanged 如实记 False。改写：
    model_sha256_after 记改写后的摘要（与运行前不同）；删除（收尾时读不到）：记 None
    （不虚构摘要）。在隔离目录里跑，不动合成池共用的模型副本。"""
    models = tmp_path / "models"
    models.mkdir()
    model_file = models / "style_classifier.json"
    model_file.write_bytes(Path(pool.model).read_bytes())
    monkeypatch.setattr(cvr, "_models_dir_path", lambda repo_root=None: models)
    untouched = hashlib.sha256(Path(pool.model).read_bytes()).hexdigest()
    real_collect = gfc._collect_entry_features

    def touch_after_collecting(entries, style_of=gfc._entry_style):
        collected = real_collect(entries, style_of)
        if action == "rewritten":
            model_file.write_bytes(model_file.read_bytes() + b"\n")
        else:
            model_file.unlink()
        return collected

    monkeypatch.setattr(cvr, "_collect_entry_features", touch_after_collecting)
    out = tmp_path / "touched" / "cv.json"
    snap = pool.run(out_path=str(out))
    meta = snap["meta"]
    assert list(meta) == _META_KEYS
    assert meta["model_path"] == str(model_file)
    assert meta["model_sha256"] == untouched
    assert meta["model_unchanged"] is False
    if action == "rewritten":
        assert meta["model_sha256_after"] == hashlib.sha256(model_file.read_bytes()).hexdigest()
        assert meta["model_sha256_after"] != untouched
    else:
        assert meta["model_sha256_after"] is None
        assert not model_file.exists()
    assert out.is_file()
    assert json.loads(out.read_text(encoding="utf-8")) == snap


# --- in-sample 命中与六类回退：含必判错条目的合成池，断言逐类具体值 ---


def test_cv_realdevice_in_sample_hits_and_fallback_counts_are_exact(pool, tmp_path):
    """in-sample 命中数与六类回退计数的具体值（不是只断言类型）——池里混着在库模型必
    判错的条目。在库模型只有 tone／bandlimited_noise 两类模板（下面断言模板键），匹配
    结果只会落在这两类里：标 chirp／pulse／partial_band／sweep 的条目无论判成哪一类都
    与真值不同→必不命中；连续单音（谱是一根谱线）判 tone→命中。期望由此算出：
      in-sample 2/7（两条连续单音 tone）；
      fallback_full：on 段 <nfft=256 的短脉冲串按真值类别计——pulse 2、partial_band 1、
      sweep 1，其余三类 0，合计 4。
    把命中改成恒计（7/7）、把回退计数改掉，这里都会红。"""
    templates = json.loads(Path(pool.model).read_text(encoding="utf-8"))["class_mean_spectra"]
    assert sorted(templates) == ["bandlimited_noise", "tone"]
    runs_root = tmp_path / "runs_root"
    index_path = tmp_path / "index_mismatch.json"
    tone_cfg = _scenario("tone", freq_hz=2450e6)
    pulse_cfg = _scenario("pulse", pulse_width_s=0.0005, repeat_hz=1000)
    _register(runs_root, index_path, "x-tone-0", "tone", _tone_iq(), scenario=tone_cfg)
    _register(runs_root, index_path, "x-tone-1", "tone", _tone_iq(freq=0.12), scenario=tone_cfg)
    _register(runs_root, index_path, "x-chirp-0", "chirp", _tone_iq(), scenario=tone_cfg)
    _register(runs_root, index_path, "x-pulse-0", "pulse", _burst_tone_iq(), scenario=pulse_cfg)
    _register(
        runs_root, index_path, "x-pulse-1", "pulse", _burst_tone_iq(freq=0.12), scenario=pulse_cfg
    )
    _register(
        runs_root, index_path, "x-partial-0", "partial_band",
        _burst_tone_iq(on=250, off=750), scenario=pulse_cfg,
    )
    _register(
        runs_root, index_path, "x-sweep-0", "sweep", _burst_tone_iq(),
        backend="b210", scenario=pulse_cfg,
    )
    snap = cv_realdevice(str(index_path), out_path=str(tmp_path / "mismatch.json"), resamples=200)
    assert snap["meta"]["n_recordings"] == 7
    assert snap["meta"]["n_used"] == 7 and snap["meta"]["n_skipped"] == 0
    assert snap["in_sample"] == {"hits": 2, "n": 7}
    assert snap["fallback_full_by_class"] == {
        "sweep": 1, "tone": 0, "chirp": 0, "bandlimited_noise": 0, "partial_band": 1, "pulse": 2,
    }
    table = format_table(snap)
    assert "in-sample 2/7" in table
    assert (
        "fallback_full 合计 4（sweep 1 / tone 0 / chirp 0 / bandlimited_noise 0 / "
        "partial_band 1 / pulse 2）"
    ) in table
