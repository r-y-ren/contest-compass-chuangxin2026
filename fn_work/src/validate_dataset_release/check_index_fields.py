"""核对索引每条必备字段齐全且取值合法（R197）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import json
import os
from typing import Any

__all__ = ["ALLOWED_KPI_SOURCES", "ALLOWED_SUBSETS", "REQUIRED_FIELDS", "check_index_fields"]

ALLOWED_SUBSETS: frozenset[str] = frozenset({"paired", "corpus", "legacy"})
ALLOWED_KPI_SOURCES: frozenset[str] = frozenset({"nrf24", "esp32", "sim"})
REQUIRED_FIELDS: tuple[str, ...] = (
    "run_id",
    "subset",
    "style",
    "config_signature",
    "kpi_source",
    "sha256",
)


def _reject_nonfinite(literal: str) -> float:
    raise ValueError(f"index.json 含非有限数字字面量: {literal}")


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _load_index(index_path: str | os.PathLike[str] | dict[str, Any]) -> dict[str, Any]:
    if isinstance(index_path, dict):
        data = index_path
    else:
        with open(index_path, "r", encoding="utf-8") as fh:
            data = json.load(fh, parse_constant=_reject_nonfinite)
    if not isinstance(data, dict):
        raise ValueError(f"index.json 根须为 JSON 对象，收到: {type(data).__name__}")
    entries = data.get("entries")
    if not isinstance(entries, list):
        raise ValueError("index.json 缺少合法 entries 数组")
    return data


def check_index_fields(index_path: str | os.PathLike[str] | dict[str, Any]) -> dict[str, Any]:
    """核对索引每条必备字段齐全且取值合法（R197）。"""
    data = _load_index(index_path)
    bad_entries: list[dict[str, Any]] = []

    for idx, entry in enumerate(data["entries"]):
        if not isinstance(entry, dict):
            bad_entries.append({"index": idx, "reasons": ["条目须为 dict"]})
            continue

        reasons: list[str] = []
        missing = [field for field in REQUIRED_FIELDS if field not in entry]
        if missing:
            reasons.append(f"缺少必备字段: {missing}")

        for str_field in ("run_id", "style", "config_signature", "sha256"):
            if str_field in entry and not _is_nonempty_str(entry[str_field]):
                reasons.append(f"{str_field} 须为非空字符串，收到: {entry[str_field]!r}")

        subset = entry.get("subset")
        if "subset" in entry and subset not in ALLOWED_SUBSETS:
            reasons.append(
                f"subset 须属于 {sorted(ALLOWED_SUBSETS)}，收到: {subset!r}"
            )

        if "kpi_source" in entry:
            kpi_source = entry["kpi_source"]
            if subset == "paired":
                if kpi_source not in ALLOWED_KPI_SOURCES:
                    reasons.append(
                        f"paired 子集 kpi_source 须属于 {sorted(ALLOWED_KPI_SOURCES)}，收到: {kpi_source!r}"
                    )
            else:
                if kpi_source is not None and kpi_source not in ALLOWED_KPI_SOURCES:
                    reasons.append(
                        f"kpi_source 须属于 {sorted(ALLOWED_KPI_SOURCES)} 或 None，收到: {kpi_source!r}"
                    )

        for path_field in ("meta_path", "data_path"):
            if path_field in entry and not _is_nonempty_str(entry[path_field]):
                reasons.append(f"{path_field} 须为非空字符串，收到: {entry[path_field]!r}")

        if reasons:
            bad_entries.append(
                {
                    "index": idx,
                    "run_id": entry.get("run_id"),
                    "reasons": reasons,
                }
            )

    return {"bad_entries": bad_entries}
