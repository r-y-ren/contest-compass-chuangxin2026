"""sim 域防泄漏回归锁（B86 落仓·B88 升级内容级·B94 口径同步）：
run_id 层（考卷∩训练=∅）+ **内容层**（train×held sigmf-data sha256 零交、训练索引
内 sha 全 unique=去重承诺）——B87 对抗 I-1 移交项（B82 纪律在 sim 同字节复制语料
上的盲区堵口）。B88 起 sim 域 R155 b 级考卷=实施-B88-novel 清单（12 条全 novel，
supersedes B86 清单）。B94（R161/R163/R169/R164）：训练索引 22→54（ladder A/C 12+
组合 C 20——宽带慢扫 4 条剔除在册）；观察考卷 18（ladder B+组合 O）与校准预留 12
并入三方零交断言面。"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
_TRAIN_INDEX = _REPO_ROOT / "fn_work" / "dataset" / "index_sim_train.json"
_HELD_MANIFEST = _REPO_ROOT / "fn_docs" / "实施-B88-novel-heldout清单-20261111.json"
_OBS_MANIFEST = _REPO_ROOT / "fn_docs" / "实施-B94-观察考卷清单-20261117.json"
_CAL_MANIFEST = _REPO_ROOT / "fn_docs" / "实施-B94-校准预留清单-20261117.json"
_RUNS = _REPO_ROOT / "fn_work" / "runs"


def _data_sha(run_id: str) -> str:
    recs = _RUNS / run_id / "recordings"
    meta = sorted(recs.glob("*.sigmf-meta"))[0]
    data = meta.parent / (meta.stem.replace(".sigmf-meta", "") + ".sigmf-data")
    return hashlib.sha256(data.read_bytes()).hexdigest()


def test_train_index_shape_and_run_id_disjoint():
    """训练索引 23 条（旧 unique 代表 11+新 T12）六类全 SimBackend；考卷 run_id 零交。"""
    idx = json.loads(_TRAIN_INDEX.read_text(encoding="utf-8"))
    held = {r for _, r in json.loads(_HELD_MANIFEST.read_text(encoding="utf-8"))["held_out"]}
    ids = {e["run_id"] for e in idx["entries"]}
    styles = {e["style"] for e in idx["entries"]}
    assert len(ids) == 54  # B94 终态（B88 22+ladder A/C 12+组合 C 20——宽带慢扫 sweep/chirp C3/C4 共 4 条剔除在册见实施-B94 txt）
    assert all(e["backend"] == "SimBackend" for e in idx["entries"])
    assert styles == {"sweep", "tone", "chirp", "pulse", "partial_band", "bandlimited_noise"}
    assert not (ids & held)  # run_id 层零交（B86 原断言延续）


def test_held_out_manifest_novel_only_six_styles_two_each():
    """考卷 12 条=六类各 2（全 novel——supersedes B86 六条清单）。"""
    held = json.loads(_HELD_MANIFEST.read_text(encoding="utf-8"))["held_out"]
    assert len(held) == 12 and set(Counter(s for s, _ in held).values()) == {2}


def test_train_index_has_version_key():
    """索引带 version 键（防 schema 判损坏→自动重建扫全量泄漏——B82 事故锁同构）。"""
    assert "version" in json.loads(_TRAIN_INDEX.read_text(encoding="utf-8"))


def test_content_level_train_held_zero_overlap():
    """内容层：train×held sigmf-data sha256 零交（B87 对抗 I-1 堵口）。"""
    idx = json.loads(_TRAIN_INDEX.read_text(encoding="utf-8"))
    held = [r for _, r in json.loads(_HELD_MANIFEST.read_text(encoding="utf-8"))["held_out"]]
    train_shas = {_data_sha(e["run_id"]) for e in idx["entries"]}
    held_shas = {_data_sha(r) for r in held}
    assert not (train_shas & held_shas)


def test_train_index_dedup_all_unique_waveforms():
    """去重承诺：训练索引内 sigmf-data sha 全 unique（sweep 39 拷贝时代终结）。"""
    idx = json.loads(_TRAIN_INDEX.read_text(encoding="utf-8"))
    shas = [_data_sha(e["run_id"]) for e in idx["entries"]]
    assert len(shas) == len(set(shas)) == 54


def test_held_out_manifest_pairwise_distinct_waveforms():
    """考卷内部 12 条波形互异（B88 门对抗 M-4 补口）。"""
    held = [r for _, r in json.loads(_HELD_MANIFEST.read_text(encoding="utf-8"))["held_out"]]
    shas = [_data_sha(r) for r in held]
    assert len(shas) == len(set(shas)) == 12


# ---------------------------------------------------------------------------
# B94 三方零交扩展（R161/R163/R169/R164 口径同步）：观察考卷 18+校准预留 12
# ---------------------------------------------------------------------------
def test_b94_observation_exam_shape_and_disjoint():
    """观察考卷 18 条（ladder B 6+组合 O 2×6）与训练 run_id/sha 双零交。"""
    idx = json.loads(_TRAIN_INDEX.read_text(encoding="utf-8"))
    obs = json.loads(_OBS_MANIFEST.read_text(encoding="utf-8"))["held_out"]
    assert len(obs) == 18 and set(Counter(s for s, _ in obs)) == {
        "sweep", "tone", "chirp", "pulse", "partial_band", "bandlimited_noise"
    }
    ids = {e["run_id"] for e in idx["entries"]}
    obs_ids = {r for _, r in obs}
    assert not (ids & obs_ids)
    train_shas = {_data_sha(e["run_id"]) for e in idx["entries"]}
    obs_shas = {_data_sha(r) for r in obs_ids}
    assert not (train_shas & obs_shas)


def test_b94_calibration_pool_three_way_zero_overlap():
    """校准预留 12 条与训练/考卷（b88+观察）三方 run_id+sha 双零交（R164 独立性）。"""
    idx = json.loads(_TRAIN_INDEX.read_text(encoding="utf-8"))
    held = {r for _, r in json.loads(_HELD_MANIFEST.read_text(encoding="utf-8"))["held_out"]}
    obs = {r for _, r in json.loads(_OBS_MANIFEST.read_text(encoding="utf-8"))["held_out"]}
    cal = json.loads(_CAL_MANIFEST.read_text(encoding="utf-8"))["held_out"]
    assert len(cal) == 12 and set(Counter(s for s, _ in cal)) == {
        "sweep", "tone", "chirp", "pulse", "partial_band", "bandlimited_noise"
    }
    cal_ids = {r for _, r in cal}
    train_ids = {e["run_id"] for e in idx["entries"]}
    assert not (cal_ids & (train_ids | held | obs))
    others = {_data_sha(r) for r in (train_ids | held | obs)}
    cal_shas = {_data_sha(r) for r in cal_ids}
    assert not (cal_shas & others)
    assert len(cal_shas) == 12
