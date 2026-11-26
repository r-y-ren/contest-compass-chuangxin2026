"""标注 KPI 对账：标注的 jam:per 等七键逐条等于同序号 judge_window 事件（R189、R190）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import os

from src.shared.judge_cells_from_events import judge_cells_from_events
from src.validate_dataset_release.check_paired_kpi import NUMERIC_KPI_KEYS, PAIRED_KPI_SOURCES

from src.verify_capture_round._run_io import is_sim_only_run, load_sigmf_meta, read_events

__all__ = ["verify_annotation_kpi"]

_KPI_FIELD_MAP = (
    ("jam:per", "per_mean"),
    ("jam:n_judged", "n_judged"),
    ("jam:n_frames", "n_frames"),
    ("jam:n_sent", "n_sent"),
    ("jam:n_lost", "n_lost"),
    ("jam:comparable", "comparable"),
)


def _values_equal(left, right) -> bool:
    if left is None and right is None:
        return True
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    return left == right


def verify_annotation_kpi(run_dir: str) -> dict:
    """标注 KPI 对账（R189、R190）：jam:kpi_source∈{nrf24,esp32} 且数值与同档 judge_window 一致。

    稀疏档无 KPI 键不算失败；sim-only run 的标注不得带 KPI 数值键。
    """
    run_id = os.path.basename(os.path.normpath(run_dir))
    meta = load_sigmf_meta(run_dir)
    annotations = []
    if meta:
        raw = meta.get("annotations")
        if isinstance(raw, list):
            annotations = raw

    if is_sim_only_run(run_dir):
        mismatches: list[dict] = []
        for idx, ann in enumerate(annotations):
            if not isinstance(ann, dict):
                continue
            for key in NUMERIC_KPI_KEYS:
                if key in ann:
                    mismatches.append(
                        {
                            "annotation_index": idx,
                            "field": key,
                            "reason": "sim-only run 不应带 KPI 数值",
                            "annotation_value": ann.get(key),
                        }
                    )
        return {"run_id": run_id, "checked": 0, "mismatches": mismatches, "ok": not mismatches}

    events = read_events(run_dir)
    cells = judge_cells_from_events(events)["cells"]
    cells_by_level = {cell["level_index"]: cell for cell in cells}
    mismatches: list[dict] = []
    checked = 0

    for ann_index, ann in enumerate(annotations):
        if not isinstance(ann, dict):
            continue
        kpi_src = ann.get("jam:kpi_source")
        if kpi_src is None:
            continue  # 稀疏档无 KPI 键
        if kpi_src not in PAIRED_KPI_SOURCES:
            mismatches.append(
                {
                    "annotation_index": ann_index,
                    "field": "jam:kpi_source",
                    "reason": f"非法 jam:kpi_source: {kpi_src!r}",
                    "annotation_value": kpi_src,
                }
            )
            continue
        cell = cells_by_level.get(ann_index)
        if cell is None:
            mismatches.append(
                {
                    "annotation_index": ann_index,
                    "field": "*",
                    "reason": "标注有条目 KPI 但无同档 judge_window 格",
                }
            )
            continue
        checked += 1
        for ann_key, cell_key in _KPI_FIELD_MAP:
            ann_val = ann.get(ann_key)
            cell_val = cell.get(cell_key)
            if not _values_equal(ann_val, cell_val):
                mismatches.append(
                    {
                        "annotation_index": ann_index,
                        "field": ann_key,
                        "reason": f"与 judge_window.{cell_key} 不一致",
                        "annotation_value": ann_val,
                        "event_value": cell_val,
                    }
                )

    return {
        "run_id": run_id,
        "checked": checked,
        "mismatches": mismatches,
        "ok": len(mismatches) == 0,
    }