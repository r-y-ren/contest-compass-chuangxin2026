"""数据集本地校验编排：成对与哈希、索引字段、paired 子集逐档 KPI 三项检查（R197）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import os
from typing import Any

from .check_index_fields import check_index_fields
from .check_paired_kpi import check_paired_kpi
from .check_pairs_and_hashes import check_pairs_and_hashes

__all__ = ["validate_dataset_release"]


def validate_dataset_release(dataset_dir: str) -> dict[str, Any]:
    """数据集本地校验编排：成对与哈希、索引字段、paired 子集逐档 KPI 三项检查（R197）。"""
    if not isinstance(dataset_dir, (str, os.PathLike)) or not str(dataset_dir).strip():
        raise ValueError(f"dataset_dir 须为非空路径，收到: {dataset_dir!r}")

    root = str(dataset_dir)
    index_path = os.path.join(root, "index.json")

    index_fields = check_index_fields(index_path)
    pairs_and_hashes = check_pairs_and_hashes(root)
    paired_kpi = check_paired_kpi(root)

    ok = (
        not pairs_and_hashes["missing"]
        and not pairs_and_hashes["hash_mismatch"]
        and not index_fields["bad_entries"]
        and not paired_kpi["entries_without_kpi"]
    )

    return {
        "dataset_dir": root,
        "ok": ok,
        "pairs_and_hashes": pairs_and_hashes,
        "index_fields": index_fields,
        "paired_kpi": paired_kpi,
    }
