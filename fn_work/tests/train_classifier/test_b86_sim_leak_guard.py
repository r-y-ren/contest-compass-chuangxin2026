"""B86 sim 域防泄漏回归锁（R154——B82 test_b82_leak_guard 纪律同构落仓）：
sim 域训练索引 index_sim_train.json 与 held-out 清单（实施-B86-sim-heldout）
零交集；held-out 永不入训练集（R155 b 级考卷完整性防线）。"""
from __future__ import annotations

import json
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
_TRAIN_INDEX = _REPO_ROOT / "fn_work" / "dataset" / "index_sim_train.json"
_HELD_MANIFEST = _REPO_ROOT / "fn_docs" / "实施-B86-sim-heldout清单-20261109.json"


def test_sim_train_index_excludes_held_out():
    """索引 SimBackend 51 条不含 held-out 6 条 run_id。"""
    idx = json.loads(_TRAIN_INDEX.read_text(encoding="utf-8"))
    held = {r for _, r in json.loads(_HELD_MANIFEST.read_text(encoding="utf-8"))["held_out"]}
    ids = {e["run_id"] for e in idx["entries"]}
    assert all(e["backend"] == "SimBackend" for e in idx["entries"])
    assert len(ids) == 51 and not (ids & held)


def test_held_out_manifest_six_styles_one_each():
    """清单 6 条=每类恰 1（六类齐）。"""
    held = json.loads(_HELD_MANIFEST.read_text(encoding="utf-8"))["held_out"]
    styles = sorted(s for s, _ in held)
    assert styles == sorted(
        ["sweep", "tone", "chirp", "pulse", "partial_band", "bandlimited_noise"]
    )


def test_train_index_has_version_key():
    """索引带 version 键（防 schema 判损坏→自动重建扫全量泄漏——B82 事故锁同构）。"""
    idx = json.loads(_TRAIN_INDEX.read_text(encoding="utf-8"))
    assert "version" in idx
