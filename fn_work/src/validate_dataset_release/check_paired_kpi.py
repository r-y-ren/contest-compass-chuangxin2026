"""核对 paired 子集每条录音的标注都带 KPI 数值（R197）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import json
import math
from numbers import Real
from pathlib import Path
from typing import Any

__all__ = ["NUMERIC_KPI_KEYS", "PAIRED_KPI_SOURCES", "check_paired_kpi"]

PAIRED_KPI_SOURCES: frozenset[str] = frozenset({"nrf24", "esp32"})
NUMERIC_KPI_KEYS: tuple[str, ...] = (
    "jam:per",
    "jam:n_judged",
    "jam:n_frames",
    "jam:n_sent",
    "jam:n_lost",
)


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _collect_paired_meta_paths(root: Path) -> list[tuple[str | None, Path]]:
    """收集 paired 子集所有待核对的 .sigmf-meta 路径（索引与目录并集去重）。"""
    seen: set[Path] = set()
    targets: list[tuple[str | None, Path]] = []

    index_path = root / "index.json"
    if index_path.is_file():
        try:
            index_data = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            index_data = None
        if isinstance(index_data, dict) and isinstance(index_data.get("entries"), list):
            for entry in index_data["entries"]:
                if not isinstance(entry, dict) or entry.get("subset") != "paired":
                    continue
                run_id = entry.get("run_id")
                rel_meta = entry.get("meta_path")
                if isinstance(rel_meta, str) and rel_meta.strip():
                    meta_p = root / Path(rel_meta).as_posix()
                elif isinstance(run_id, str) and run_id.strip():
                    meta_p = root / "paired" / f"{run_id}.sigmf-meta"
                else:
                    continue
                resolved = meta_p.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    targets.append((run_id, meta_p))

    paired_dir = root / "paired"
    if paired_dir.is_dir():
        for meta_p in sorted(paired_dir.rglob("*.sigmf-meta")):
            resolved = meta_p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                targets.append((meta_p.name[: -len(".sigmf-meta")], meta_p))

    return targets


def check_paired_kpi(dataset_dir: str) -> dict[str, Any]:
    """核对 paired 子集每条录音的标注都带 KPI 数值（R197）。"""
    root = Path(dataset_dir)
    if not root.is_dir():
        return {"entries_without_kpi": [{"meta_path": str(dataset_dir), "reasons": ["数据集目录不存在"]}]}

    entries_without_kpi: list[dict[str, Any]] = []
    for run_id, meta_path in _collect_paired_meta_paths(root):
        rel_display = (
            meta_path.relative_to(root).as_posix()
            if meta_path.is_relative_to(root)
            else str(meta_path)
        )
        if not meta_path.is_file():
            entries_without_kpi.append(
                {
                    "run_id": run_id,
                    "meta_path": rel_display,
                    "reasons": [f"元数据文件缺失: {rel_display}"],
                }
            )
            continue

        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            entries_without_kpi.append(
                {
                    "run_id": run_id,
                    "meta_path": rel_display,
                    "reasons": [f"元数据不可解析: {exc}"],
                }
            )
            continue

        annotations = meta.get("annotations") if isinstance(meta, dict) else None
        if not isinstance(annotations, list) or not annotations:
            entries_without_kpi.append(
                {
                    "run_id": run_id,
                    "meta_path": rel_display,
                    "reasons": ["paired 录音缺少非空 annotations 数组"],
                }
            )
            continue

        reasons: list[str] = []
        for ann_idx, ann in enumerate(annotations):
            if not isinstance(ann, dict):
                reasons.append(f"annotation[{ann_idx}] 非 dict")
                continue
            kpi_src = ann.get("jam:kpi_source")
            if kpi_src not in PAIRED_KPI_SOURCES:
                reasons.append(
                    f"annotation[{ann_idx}] jam:kpi_source 非法或缺失: {kpi_src!r}"
                )
            if "jam:comparable" not in ann or not isinstance(ann["jam:comparable"], bool):
                reasons.append(
                    f"annotation[{ann_idx}] jam:comparable 缺失或非 bool: {ann.get('jam:comparable')!r}"
                )
            # D1① link_blocked：满窗零接收时 per/n_sent/n_lost 为 N/A（None），仍须保留有限 n_judged=0 与 n_frames
            link_blocked_na = (
                ann.get("jam:comparable") is False
                and _is_finite_number(ann.get("jam:n_judged"))
                and int(ann["jam:n_judged"]) == 0
                and _is_finite_number(ann.get("jam:n_frames"))
            )
            for key in NUMERIC_KPI_KEYS:
                value = ann.get(key)
                if link_blocked_na and key in ("jam:per", "jam:n_sent", "jam:n_lost"):
                    if value is None or _is_finite_number(value):
                        continue
                    reasons.append(
                        f"annotation[{ann_idx}] {key} 在 link_blocked 下须为 None 或有限数值: {value!r}"
                    )
                    continue
                if key not in ann or not _is_finite_number(value):
                    reasons.append(
                        f"annotation[{ann_idx}] {key} 缺失或非有限数值: {value!r}"
                    )

        if reasons:
            entries_without_kpi.append(
                {
                    "run_id": run_id,
                    "meta_path": rel_display,
                    "reasons": reasons,
                }
            )

    return {"entries_without_kpi": entries_without_kpi}
