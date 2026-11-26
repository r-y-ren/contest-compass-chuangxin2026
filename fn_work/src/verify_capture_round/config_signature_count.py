"""每类波形配置计数：按样式归并录音的场景旋钮签名（R190）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import json
import os
from pathlib import Path

from src.build_dataset_release.build_dataset_release import _derive_config_signature
from src.index_dataset.index_dataset import _read_scenario_copy

__all__ = ["config_signature_count", "config_signature_count_from_runs"]


def _load_index(index_path: str) -> list[dict]:
    path = Path(index_path)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict)]


def _meta_for_entry(entry: dict) -> dict:
    meta_path = entry.get("meta_path")
    if isinstance(meta_path, str) and meta_path.strip():
        p = Path(meta_path)
        if p.is_file():
            try:
                meta = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            return meta if isinstance(meta, dict) else {}
    path_field = entry.get("path")
    if isinstance(path_field, str) and path_field.strip():
        rec = Path(path_field)
        if rec.is_dir():
            metas = sorted(rec.glob("*.sigmf-meta"))
            if metas:
                try:
                    meta = json.loads(metas[0].read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    return {}
                return meta if isinstance(meta, dict) else {}
    run_id = entry.get("run_id")
    if isinstance(run_id, str):
        run_dir = entry.get("run_dir")
        if not isinstance(run_dir, str):
            run_dir = None
        if run_dir and os.path.isdir(run_dir):
            rec = Path(run_dir) / "recordings"
            metas = sorted(rec.glob("*.sigmf-meta")) if rec.is_dir() else []
            if metas:
                try:
                    meta = json.loads(metas[0].read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    return {}
                return meta if isinstance(meta, dict) else {}
    return {}


def _style_for_entry(entry: dict, meta: dict) -> str:
    style = entry.get("style")
    if isinstance(style, str) and style.strip():
        return style.strip()
    for ann in meta.get("annotations") or []:
        if isinstance(ann, dict) and isinstance(ann.get("jam:style"), str) and ann["jam:style"].strip():
            return ann["jam:style"].strip()
    scenario = entry.get("scenario")
    if isinstance(scenario, dict) and isinstance(scenario.get("style"), str):
        return scenario["style"].strip()
    return "unknown"


def _count_entries(entries: list[dict]) -> dict:
    by_style: dict[str, dict[str, int]] = {}
    for entry in entries:
        meta = _meta_for_entry(entry)
        style = _style_for_entry(entry, meta)
        source = dict(entry)
        if "scenario" not in source:
            run_dir = None
            if isinstance(entry.get("run_dir"), str):
                run_dir = entry["run_dir"]
            elif isinstance(entry.get("path"), str):
                run_dir = str(Path(entry["path"]).parent)
            if run_dir:
                scenario = _read_scenario_copy(run_dir)
                if scenario:
                    source["scenario"] = scenario
        signature = _derive_config_signature(source, meta, style)
        by_style.setdefault(style, {})
        by_style[style][signature] = by_style[style].get(signature, 0) + 1
    return {
        "by_style": by_style,
        "total_entries": sum(sum(sigmap.values()) for sigmap in by_style.values()),
    }


def config_signature_count(index_path: str) -> dict:
    """每类波形配置计数：按样式归并录音的场景旋钮签名（R190）（详见 fn_docs/responsibility.md）。

    返回 {样式: {配置签名: 条数}}，外加 total_entries。
    """
    return _count_entries(_load_index(index_path))


def config_signature_count_from_runs(runs_root: str, run_ids: list[str]) -> dict:
    """从各 run 的 scenario.yaml 旋钮签名计数（计划 C3：无 index.json 时的路径）。"""
    entries: list[dict] = []
    root = Path(runs_root)
    for run_id in run_ids:
        run_dir = root / run_id
        if not run_dir.is_dir():
            continue
        scenario = _read_scenario_copy(str(run_dir)) or {}
        style = scenario.get("style") if isinstance(scenario.get("style"), str) else "unknown"
        entries.append(
            {
                "run_id": run_id,
                "run_dir": str(run_dir),
                "path": str(run_dir / "recordings"),
                "style": style,
                "scenario": scenario,
            }
        )
    return _count_entries(entries)