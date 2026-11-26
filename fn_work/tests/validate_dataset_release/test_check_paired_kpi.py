"""check_paired_kpi 单元测试（R197）：paired 逐条标注含 KPI 数值，legacy/corpus 不作要求。"""
from __future__ import annotations

import json
from pathlib import Path

from src.validate_dataset_release.check_paired_kpi import check_paired_kpi


def _write_meta(path: Path, annotations: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "global": {"core:datatype": "cf32_le", "core:sample_rate": 1000.0},
                "captures": [{"core:sample_start": 0}],
                "annotations": annotations,
            }
        ),
        encoding="utf-8",
    )


def test_check_paired_kpi_passes_and_ignores_legacy_corpus_without_kpi(tmp_path: Path):
    _write_meta(
        tmp_path / "paired" / "p1.sigmf-meta",
        [
            {
                "core:sample_start": 0,
                "core:sample_count": 100,
                "jam:kpi_source": "nrf24",
                "jam:per": 0.1,
                "jam:n_judged": 10,
                "jam:n_frames": 10,
                "jam:n_sent": 10,
                "jam:n_lost": 1,
                "jam:comparable": True,
            }
        ],
    )
    _write_meta(
        tmp_path / "corpus" / "c1.sigmf-meta",
        [{"core:sample_start": 0, "core:sample_count": 100, "jam:style": "tone"}],
    )
    _write_meta(
        tmp_path / "legacy" / "l1.sigmf-meta",
        [{"core:sample_start": 0, "core:sample_count": 100, "jam:style": "sweep"}],
    )
    res = check_paired_kpi(str(tmp_path))
    assert res == {"entries_without_kpi": []}


def test_check_paired_kpi_allows_link_blocked_na_fields(tmp_path: Path):
    """D1①：comparable=False 且 n_judged=0 时 per/n_sent/n_lost 可为 None。"""
    _write_meta(
        tmp_path / "paired" / "esp_blocked.sigmf-meta",
        [
            {
                "core:sample_start": 0,
                "core:sample_count": 100,
                "jam:kpi_source": "esp32",
                "jam:per": None,
                "jam:n_judged": 0,
                "jam:n_frames": 10,
                "jam:n_sent": None,
                "jam:n_lost": None,
                "jam:comparable": False,
            }
        ],
    )
    assert check_paired_kpi(str(tmp_path)) == {"entries_without_kpi": []}


def test_check_paired_kpi_flags_missing_or_sim_or_non_numeric_kpi(tmp_path: Path):
    _write_meta(
        tmp_path / "paired" / "bad_missing.sigmf-meta",
        [{"core:sample_start": 0, "core:sample_count": 100, "jam:kpi_source": "nrf24"}],
    )
    _write_meta(
        tmp_path / "paired" / "bad_sim.sigmf-meta",
        [
            {
                "core:sample_start": 0,
                "core:sample_count": 100,
                "jam:kpi_source": "sim",
                "jam:per": 0.0,
                "jam:n_judged": 8,
                "jam:n_frames": 8,
                "jam:n_sent": 8,
                "jam:n_lost": 0,
                "jam:comparable": True,
            }
        ],
    )
    _write_meta(
        tmp_path / "paired" / "bad_empty.sigmf-meta",
        [],
    )
    res = check_paired_kpi(str(tmp_path))
    flagged = {item["run_id"] for item in res["entries_without_kpi"]}
    assert flagged == {"bad_missing", "bad_sim", "bad_empty"}
