"""生成数据集索引 index.json，返回索引路径（R197）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import json
import os
from typing import Any

__all__ = ["write_dataset_index"]


def write_dataset_index(dataset_dir: str, entries: list[dict[str, Any]]) -> str:
    """生成数据集索引 index.json，返回索引路径（R197）。"""
    if not isinstance(dataset_dir, (str, os.PathLike)) or not str(dataset_dir).strip():
        raise ValueError(f"dataset_dir 须为非空路径，收到: {dataset_dir!r}")
    if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
        raise ValueError("entries 必须为 dict 列表")

    root = str(dataset_dir)
    os.makedirs(root, exist_ok=True)
    index_path = os.path.join(root, "index.json")

    payload = {
        "version": 1,
        "dataset": "uav-link-jamming-paired",
        "release_version": "0.1",
        "license": "CC-BY-4.0",
        "entries": [dict(entry) for entry in entries],
    }

    with open(index_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    return index_path
