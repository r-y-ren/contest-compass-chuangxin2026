"""按链路数配对 run：同时有真串口 kpi 行与带标注录音的才算配对（R190）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

from src.verify_capture_round._run_io import (
    has_annotated_recording,
    has_real_serial_kpi,
    list_run_dirs,
    run_link,
)

__all__ = ["paired_runs_by_link"]


def paired_runs_by_link(runs_root: str) -> dict:
    """按链路数配对 run：同时有真串口 kpi 行与带标注录音的才算配对（R190）（详见 fn_docs/responsibility.md）。

    返回:
        {
            "by_link": {链路: [run_id, ...]},
            "pair_counts": {链路: int},
            "total_pairs": int,
            "skipped": [未配对 run_id ...],
        }
    """
    by_link: dict[str, list[str]] = {}
    skipped: list[str] = []
    for run_id, run_dir in list_run_dirs(runs_root):
        link = run_link(run_dir)
        if link is None:
            skipped.append(run_id)
            continue
        if not (has_real_serial_kpi(run_dir) and has_annotated_recording(run_dir)):
            skipped.append(run_id)
            continue
        by_link.setdefault(link, []).append(run_id)
    pair_counts = {link: len(ids) for link, ids in by_link.items()}
    return {
        "by_link": by_link,
        "pair_counts": pair_counts,
        "total_pairs": sum(pair_counts.values()),
        "skipped": skipped,
    }