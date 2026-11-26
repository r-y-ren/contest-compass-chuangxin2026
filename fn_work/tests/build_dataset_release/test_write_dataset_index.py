"""write_dataset_index 单元测试（R197）：写出 index.json、创建目录及非法入参拒绝。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.build_dataset_release.write_dataset_index import write_dataset_index


def test_write_dataset_index_creates_valid_json(tmp_path: Path):
    target_dir = tmp_path / "release_v01"
    entries = [
        {
            "run_id": "run_001",
            "subset": "paired",
            "style": "bandlimited_noise",
            "config_signature": '{"style":"bandlimited_noise"}',
            "kpi_source": "nrf24",
            "sha256": "a" * 64,
            "meta_path": "paired/run_001.sigmf-meta",
            "data_path": "paired/run_001.sigmf-data",
        }
    ]
    index_path = write_dataset_index(str(target_dir), entries)
    assert index_path == str(target_dir / "index.json")

    payload = json.loads(Path(index_path).read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["dataset"] == "uav-link-jamming-paired"
    assert payload["license"] == "CC-BY-4.0"
    assert payload["entries"] == entries


def test_write_dataset_index_rejects_invalid_inputs(tmp_path: Path):
    with pytest.raises(ValueError, match="dataset_dir"):
        write_dataset_index("", [])
    with pytest.raises(ValueError, match="entries"):
        write_dataset_index(str(tmp_path), "not-a-list")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="entries"):
        write_dataset_index(str(tmp_path), [123])  # type: ignore[list-item]
