"""联合采集轮机读对账编排：配对 run、逐档暴露、每类配置数、标注 KPI 对账、日志轮数五项写成 JSON（R190）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config_signature_count import (
    config_signature_count,
    config_signature_count_from_runs,
)
from .exposure_check import exposure_check
from .paired_runs_by_link import paired_runs_by_link
from .verify_annotation_kpi import verify_annotation_kpi

__all__ = ["verify_capture_round"]


def _run_ids_from_capture_log(capture_log: dict) -> list[str]:
    rounds = capture_log.get("rounds")
    if not isinstance(rounds, list):
        return []
    ids: list[str] = []
    seen: set[str] = set()
    for row in rounds:
        if not isinstance(row, dict):
            continue
        rid = row.get("run_id")
        if isinstance(rid, str) and rid and rid not in seen:
            seen.add(rid)
            ids.append(rid)
    return ids


def _count_log_runs_on_disk(runs_root: str, run_ids: list[str]) -> int:
    count = 0
    for run_id in run_ids:
        run_dir = os.path.join(runs_root, run_id)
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

    capture_log = _load_capture_log(capture_log_path)
    log_run_ids = _run_ids_from_capture_log(capture_log)
    log_rounds = _log_round_count(capture_log)

    paired_all = paired_runs_by_link(runs_root)
    # 仅对采集日志内的 run 做暴露/KPI 对账；配对统计仍报全库，并附日志子集
    log_id_set = set(log_run_ids)
    paired = {
        "by_link": {
            link: [rid for rid in ids if rid in log_id_set]
            for link, ids in paired_all["by_link"].items()
            if any(rid in log_id_set for rid in ids)
        },
        "pair_counts": {},
        "total_pairs": 0,
        "skipped": [rid for rid in paired_all.get("skipped", []) if rid in log_id_set],
        "all_runs_pair_counts": paired_all.get("pair_counts", {}),
    }
    paired["pair_counts"] = {k: len(v) for k, v in paired["by_link"].items()}
    paired["total_pairs"] = sum(paired["pair_counts"].values())
    paired_ids = [rid for ids in paired["by_link"].values() for rid in ids]
    # 日志内但未进配对的仍做暴露/KPI 抽检
    check_ids = list(dict.fromkeys([*paired_ids, *log_run_ids]))

    exposure = {
        run_id: exposure_check(os.path.join(runs_root, run_id))
        for run_id in check_ids
        if os.path.isdir(os.path.join(runs_root, run_id))
    }

    index_path = _resolve_index_path(runs_root)
    if log_run_ids:
        config_counts = config_signature_count_from_runs(runs_root, log_run_ids)
        config_source = "capture_log_scenario_yaml"
    elif index_path:
        config_counts = config_signature_count(index_path)
        config_source = "index.json"
    else:
        config_counts = {"by_style": {}, "total_entries": 0}
        config_source = "empty"

    annotation_kpi = {
        run_id: verify_annotation_kpi(os.path.join(runs_root, run_id))
        for run_id in check_ids
        if os.path.isdir(os.path.join(runs_root, run_id))
    }

    runs_on_disk = _count_log_runs_on_disk(runs_root, log_run_ids)

    result = {
        "runs_root": runs_root,
        "capture_log_path": capture_log_path,
        "index_path": index_path,
        "config_source": config_source,
        "paired_runs": paired,
        "exposure_by_run": exposure,
        "config_signature_count": config_counts,
        "annotation_kpi_by_run": annotation_kpi,
        "capture_log_rounds": log_rounds,
        "runs_on_disk": runs_on_disk,
        "log_rounds_match_disk": log_rounds == runs_on_disk and log_rounds == len(log_run_ids),
    }

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result