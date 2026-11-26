"""verify_capture_round 编排单测（R190）。"""
from __future__ import annotations

import json
from pathlib import Path

from src.verify_capture_round.verify_capture_round import verify_capture_round


def _write_index(tmp_path, runs_root):
    index_path = runs_root / "index.json"
    payload = {
        "version": 1,
        "entries": [
            {
                "run_id": "r1",
                "path": str(runs_root / "r1" / "recordings"),
                "style": "tone",
                "freq_mhz": 2476.0,
                "date": "20261126",
                "backend": "b210",
                "config_signature": '{"style": "tone"}',
            },
        ],
    }
    index_path.write_text(json.dumps(payload), encoding="utf-8")
    return index_path


def test_verify_capture_round_orchestrates(mk_run, tmp_path):
    runs_root = tmp_path / "runs"
    mk_run("r1", link="nrf24")
    mk_run("r2", link="nrf24", with_kpi=False)
    _write_index(tmp_path, runs_root)

    log_path = tmp_path / "capture_log.json"
    log_path.write_text(
        json.dumps(
            {
                "n_rounds": 2,
                "rounds": [{"run_id": "r1"}, {"run_id": "r2"}],
            }
        ),
        encoding="utf-8",
    )
    out_path = tmp_path / "results" / "verify.json"
    result = verify_capture_round(str(runs_root), str(log_path), str(out_path))

    assert result["log_rounds_match_disk"] is True
    assert result["paired_runs"]["total_pairs"] == 1
    assert "r1" in result["exposure_by_run"]
    assert "r2" in result["exposure_by_run"]
    assert result["config_source"] == "capture_log_scenario_yaml"
    assert result["config_signature_count"]["total_entries"] == 2
    assert Path(out_path).is_file()
    on_disk = json.loads(out_path.read_text(encoding="utf-8"))
    assert on_disk["capture_log_rounds"] == 2
    assert on_disk["runs_on_disk"] == 2