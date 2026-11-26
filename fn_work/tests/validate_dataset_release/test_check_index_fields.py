"""check_index_fields 单元测试（R197）：必备字段、枚举值、不可解析索引异常。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.validate_dataset_release.check_index_fields import check_index_fields


def test_check_index_fields_passes_for_valid_entries(tmp_path: Path):
    idx_path = tmp_path / "index.json"
    idx_path.write_text(
        json.dumps(
            {
                "version": 1,
                "entries": [
                    {
                        "run_id": "r1",
                        "subset": "paired",
                        "style": "sweep",
                        "config_signature": "cfg1",
                        "kpi_source": "nrf24",
                        "sha256": "a" * 64,
                    },
                    {
                        "run_id": "r2",
                        "subset": "corpus",
                        "style": "tone",
                        "config_signature": "cfg2",
                        "kpi_source": "sim",
                        "sha256": "b" * 64,
                    },
                    {
                        "run_id": "r3",
                        "subset": "legacy",
                        "style": "chirp",
                        "config_signature": "cfg3",
                        "kpi_source": None,
                        "sha256": "c" * 64,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    res = check_index_fields(str(idx_path))
    assert res == {"bad_entries": []}


def test_check_index_fields_flags_bad_entries(tmp_path: Path):
    idx_path = tmp_path / "index.json"
    idx_path.write_text(
        json.dumps(
            {
                "version": 1,
                "entries": [
                    {"run_id": "ok", "subset": "paired", "style": "tone", "config_signature": "c", "kpi_source": "esp32", "sha256": "d" * 64},
                    {"run_id": "", "subset": "unknown_subset", "style": "tone", "config_signature": "c", "kpi_source": "zigbee", "sha256": "e" * 64},
                    {"run_id": "paired_no_kpi_src", "subset": "paired", "style": "tone", "config_signature": "c", "kpi_source": None, "sha256": "f" * 64},
                    {"run_id": "missing_sha", "subset": "corpus", "style": "tone", "config_signature": "c", "kpi_source": "nrf24"},
                ],
            }
        ),
        encoding="utf-8",
    )
    res = check_index_fields(str(idx_path))
    bad = res["bad_entries"]
    assert [item["index"] for item in bad] == [1, 2, 3]


def test_check_index_fields_raises_on_unparseable_or_missing_index(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        check_index_fields(str(tmp_path / "missing.json"))

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError):
        check_index_fields(str(corrupt))

    wrong_shape = tmp_path / "wrong.json"
    wrong_shape.write_text(json.dumps({"version": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="entries"):
        check_index_fields(str(wrong_shape))
