"""联合采集轮机读对账编排：配对 run、逐档暴露、每类配置数、标注 KPI 对账、日志轮数五项写成 JSON（R190）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config_signature_count import config_signature_count
from .exposure_check import exposure_check
from .paired_runs_by_link import paired_runs_by_link
from .verify_annotation_kpi import verify_annotation_kpi

__all__ = ["verify_capture_round"]


def _count_runs_on_disk(runs_root: str) -> int:
    if not os.path.isdir(runs_root):
        return 0
    count = 0
    for name in os.listdir(runs_root):
        run_dir = os.path.join(runs_root, name)
        if os.path.isdir(run_dir) and os.path.isfile(os.path.join(run_dir, "result.json")):
            count += 1
    return count


def _load_capture_log(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"采集日志须为 JSON 对象，收到 {type(data).__name__}")
    return data


def _log_round_count(capture_log: dict) -> int:
    if isinstance(capture_log.get("n_rounds"), int) and not isinstance(
        capture_log.get("n_rounds"), bool
    ):
        return capture_log["n_rounds"]
    rounds = capture_log.get("rounds")
    if isinstance(rounds, list):
        return len(rounds)
    return 0


def _resolve_index_path(runs_root: str) -> str | None:
    candidates = (
        os.path.join(runs_root, "index.json"),
        os.path.join(os.path.dirname(runs_root), "index.json"),
    )
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


def verify_capture_round(runs_root: str, capture_log_path: str, out_path: str) -> dict:
    """联合采集轮机读对账编排（R190）：五项读数汇总写 JSON 到 out_path 并返回。"""
    if not os.path.isdir(runs_root):
        raise FileNotFoundError(f"runs 根不可读: {runs_root!r}")
    if not os.path.isfile(capture_log_path):
        raise FileNotFoundError(f"采集日志不可读: {capture_log_path!r}")

    paired = paired_runs_by_link(runs_root)
    paired_ids = [rid for ids in paired["by_link"].values() for rid in ids]
    exposure = {run_id: exposure_check(os.path.join(runs_root, run_id)) for run_id in paired_ids}

    index_path = _resolve_index_path(runs_root)
    config_counts = (
        config_signature_count(index_path) if index_path else {"by_style": {}, "total_entries": 0}
    )

    annotation_kpi = {
        run_id: verify_annotation_kpi(os.path.join(runs_root, run_id)) for run_id in paired_ids
    }

    capture_log = _load_capture_log(capture_log_path)
    log_rounds = _log_round_count(capture_log)
    runs_on_disk = _count_runs_on_disk(runs_root)

    result = {
        "runs_root": runs_root,
        "capture_log_path": capture_log_path,
        "index_path": index_path,
        "paired_runs": paired,
        "exposure_by_run": exposure,
        "config_signature_count": config_counts,
        "annotation_kpi_by_run": annotation_kpi,
        "capture_log_rounds": log_rounds,
        "runs_on_disk": runs_on_disk,
        "log_rounds_match_disk": log_rounds == runs_on_disk,
    }

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result