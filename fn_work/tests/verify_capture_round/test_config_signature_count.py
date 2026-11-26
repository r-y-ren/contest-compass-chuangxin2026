"""config_signature_count 单测（R190）。"""
from __future__ import annotations

import json

import yaml

from src.verify_capture_round.config_signature_count import (
    config_signature_count,
    config_signature_count_from_runs,
)


def test_counts_signatures_per_style(tmp_path):
    index_path = tmp_path / "index.json"
    sig_a = '{"bandwidth_hz": 500000, "style": "bandlimited_noise"}'
    sig_b = '{"freq_hz": 2476000000.0, "style": "tone"}'
    payload = {
        "version": 1,
        "entries": [
            {
                "run_id": "a1",
                "path": "x",
                "style": "bandlimited_noise",
                "freq_mhz": 2476.0,
                "date": "20261126",
                "backend": "b210",
                "config_signature": sig_a,
            },
            {
                "run_id": "a2",
                "path": "y",
                "style": "bandlimited_noise",
                "freq_mhz": 2476.0,
                "date": "20261126",
                "backend": "b210",
                "config_signature": sig_a,
            },
            {
                "run_id": "t1",
                "path": "z",
                "style": "tone",
                "freq_mhz": 2476.0,
                "date": "20261126",
                "backend": "b210",
                "config_signature": sig_b,
            },
        ],
    }
    index_path.write_text(json.dumps(payload), encoding="utf-8")
    out = config_signature_count(str(index_path))
    assert out["by_style"]["bandlimited_noise"][sig_a] == 2
    assert out["by_style"]["tone"][sig_b] == 1
    assert out["total_entries"] == 3


def test_counts_from_run_scenario_yaml(tmp_path):
    runs = tmp_path / "runs"
    for run_id, style, extra in (
        ("r_tone", "tone", {"freq_hz": 2.476e9}),
        ("r_bln_a", "bandlimited_noise", {"bandwidth_hz": 500000}),
        ("r_bln_b", "bandlimited_noise", {"bandwidth_hz": 500000}),
        ("r_missing", "tone", {"freq_hz": 2.45e9}),
    ):
        run_dir = runs / run_id
        run_dir.mkdir(parents=True)
        payload = {"style": style, **extra, "backend": "b210"}
        (run_dir / "scenario.yaml").write_text(yaml.safe_dump(payload), encoding="utf-8")
    # r_missing 故意不建目录外的 id，确认被跳过
    out = config_signature_count_from_runs(
        str(runs), ["r_tone", "r_bln_a", "r_bln_b", "no_such_run"]
    )
    assert out["total_entries"] == 3
    assert len(out["by_style"]["tone"]) == 1
    assert out["by_style"]["bandlimited_noise"]
    assert sum(out["by_style"]["bandlimited_noise"].values()) == 2