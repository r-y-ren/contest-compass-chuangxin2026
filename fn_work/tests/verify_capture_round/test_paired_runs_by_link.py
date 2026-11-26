"""paired_runs_by_link 单测（R190）。"""
from __future__ import annotations

from src.verify_capture_round.paired_runs_by_link import paired_runs_by_link


def test_paired_counts_per_link(mk_run, tmp_path):
    runs_root = tmp_path / "runs"
    mk_run("r-esp-1", link="esp32")
    mk_run("r-esp-2", link="esp32")
    mk_run("r-nrf-1", link="nrf24")
    mk_run("r-no-rec", link="nrf24", with_recording=False)
    mk_run("r-sim", sim_only=True)

    result = paired_runs_by_link(str(runs_root))
    assert result["by_link"]["esp32"] == ["r-esp-1", "r-esp-2"]
    assert result["by_link"]["nrf24"] == ["r-nrf-1"]
    assert result["pair_counts"] == {"esp32": 2, "nrf24": 1}
    assert result["total_pairs"] == 3
    assert set(result["skipped"]) == {"r-no-rec", "r-sim"}


def test_empty_runs_root():
    result = paired_runs_by_link("/nonexistent/runs")
    assert result == {
        "by_link": {},
        "pair_counts": {},
        "total_pairs": 0,
        "skipped": [],
    }