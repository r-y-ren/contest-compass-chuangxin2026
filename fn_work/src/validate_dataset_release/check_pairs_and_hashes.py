"""逐条核对 meta 与 data 成对、文件 sha256 与 SHA256SUMS 一致（R197）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

__all__ = ["check_pairs_and_hashes"]


def _sha256_file(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _parse_sha256sums(sha_path: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    """解析 SHA256SUMS → ({relpath: expected_hex}, malformed_list)。"""
    expected: dict[str, str] = {}
    malformed: list[dict[str, str]] = []
    text = sha_path.read_text(encoding="utf-8")
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            malformed.append(
                {
                    "path": "SHA256SUMS",
                    "line": str(line_no),
                    "reason": f"格式错误: {raw_line}",
                }
            )
            continue
        digest, rel = parts[0].lower(), parts[1].lstrip("*").strip()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) or not rel:
            malformed.append(
                {
                    "path": rel or "SHA256SUMS",
                    "line": str(line_no),
                    "reason": f"非法 sha256 摘要或路径: {raw_line}",
                }
            )
            continue
        expected[Path(rel).as_posix()] = digest
    return expected, malformed


def check_pairs_and_hashes(dataset_dir: str) -> dict[str, Any]:
    """逐条核对 meta 与 data 成对、文件 sha256 与 SHA256SUMS 一致（R197）。"""
    missing: list[str] = []
    hash_mismatch: list[dict[str, Any]] = []

    root = Path(dataset_dir)
    if not root.is_dir():
        return {"missing": [str(dataset_dir)], "hash_mismatch": []}

    metas: set[str] = set()
    datas: set[str] = set()
    sigmf_files: set[str] = set()

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel.endswith(".sigmf-meta"):
            metas.add(rel[: -len(".sigmf-meta")])
            sigmf_files.add(rel)
        elif rel.endswith(".sigmf-data"):
            datas.add(rel[: -len(".sigmf-data")])
            sigmf_files.add(rel)

    for stem in sorted(metas - datas):
        missing.append(f"{stem}.sigmf-data")
    for stem in sorted(datas - metas):
        missing.append(f"{stem}.sigmf-meta")

    sha_path = root / "SHA256SUMS"
    if not sha_path.is_file():
        missing.append("SHA256SUMS")
    else:
        expected_map, malformed = _parse_sha256sums(sha_path)
        hash_mismatch.extend(malformed)

        for rel, expected_hex in sorted(expected_map.items()):
            target = root / rel
            if not target.is_file():
                if rel not in missing:
                    missing.append(rel)
                continue
            actual_hex = _sha256_file(target)
            if actual_hex != expected_hex:
                hash_mismatch.append(
                    {
                        "path": rel,
                        "expected": expected_hex,
                        "actual": actual_hex,
                        "reason": "sha256_mismatch",
                    }
                )

        required_in_manifest = set(sigmf_files)
        if (root / "index.json").is_file():
            required_in_manifest.add("index.json")
        for rel in sorted(required_in_manifest):
            if rel not in expected_map:
                hash_mismatch.append(
                    {
                        "path": rel,
                        "reason": "unlisted_in_SHA256SUMS",
                    }
                )

    index_path = root / "index.json"
    if index_path.is_file():
        try:
            index_data = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            index_data = None
        if isinstance(index_data, dict) and isinstance(index_data.get("entries"), list):
            for entry in index_data["entries"]:
                if not isinstance(entry, dict):
                    continue
                for key in ("meta_path", "data_path"):
                    rel_val = entry.get(key)
                    if isinstance(rel_val, str) and rel_val.strip():
                        rel_norm = Path(rel_val).as_posix()
                        if not (root / rel_norm).is_file() and rel_norm not in missing:
                            missing.append(rel_norm)
                data_rel = entry.get("data_path")
                entry_sha = entry.get("sha256")
                if isinstance(data_rel, str) and data_rel.strip() and isinstance(entry_sha, str):
                    target = root / Path(data_rel).as_posix()
                    if target.is_file():
                        actual_hex = _sha256_file(target)
                        if actual_hex != entry_sha.lower():
                            hash_mismatch.append(
                                {
                                    "path": Path(data_rel).as_posix(),
                                    "expected": entry_sha.lower(),
                                    "actual": actual_hex,
                                    "reason": "index_sha256_mismatch",
                                }
                            )

    return {"missing": missing, "hash_mismatch": hash_mismatch}
