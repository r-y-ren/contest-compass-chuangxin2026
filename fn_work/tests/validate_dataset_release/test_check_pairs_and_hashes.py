"""check_pairs_and_hashes 单元测试（R197）：成对核对、SHA256SUMS 校验与反例。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.validate_dataset_release.check_pairs_and_hashes import check_pairs_and_hashes


def _setup_valid_dir(root: Path) -> None:
    sub = root / "corpus"
    sub.mkdir(parents=True)
    meta = sub / "r1.sigmf-meta"
    data = sub / "r1.sigmf-data"
    meta.write_text('{"global": {}, "captures": [], "annotations": []}', encoding="utf-8")
    data.write_bytes(b"\x00" * 16)
    data_sha = hashlib.sha256(data.read_bytes()).hexdigest()
    index = root / "index.json"
    index.write_text(
        json.dumps(
            {
                "version": 1,
                "entries": [
                    {
                        "run_id": "r1",
                        "subset": "corpus",
                        "style": "tone",
                        "config_signature": "cfg",
                        "kpi_source": None,
                        "sha256": data_sha,
                        "meta_path": "corpus/r1.sigmf-meta",
                        "data_path": "corpus/r1.sigmf-data",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    lines = []
    for p in sorted([meta, data, index], key=lambda x: x.relative_to(root).as_posix()):
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{digest}  {p.relative_to(root).as_posix()}\n")
    (root / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")


def test_check_pairs_and_hashes_passes_when_valid(tmp_path: Path):
    _setup_valid_dir(tmp_path)
    res = check_pairs_and_hashes(str(tmp_path))
    assert res == {"missing": [], "hash_mismatch": []}


def test_check_pairs_and_hashes_detects_unpaired_and_tampered_data(tmp_path: Path):
    _setup_valid_dir(tmp_path)
    # Remove data file of an extra pair
    orphan_meta = tmp_path / "legacy" / "orphan.sigmf-meta"
    orphan_meta.parent.mkdir(parents=True)
    orphan_meta.write_text("{}", encoding="utf-8")
    # Tamper r1.sigmf-data
    (tmp_path / "corpus" / "r1.sigmf-data").write_bytes(b"\xff" * 16)

    res = check_pairs_and_hashes(str(tmp_path))
    assert "legacy/orphan.sigmf-data" in res["missing"]
    assert any(m["path"] == "corpus/r1.sigmf-data" for m in res["hash_mismatch"])
    assert any(m["path"] == "legacy/orphan.sigmf-meta" for m in res["hash_mismatch"])


def test_check_pairs_and_hashes_detects_missing_manifest_or_missing_dir(tmp_path: Path):
    _setup_valid_dir(tmp_path)
    (tmp_path / "SHA256SUMS").unlink()
    res = check_pairs_and_hashes(str(tmp_path))
    assert "SHA256SUMS" in res["missing"]

    missing_dir = check_pairs_and_hashes(str(tmp_path / "does_not_exist"))
    assert missing_dir["missing"]
