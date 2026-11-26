"""exposure_check 单测（R190）。"""
from __future__ import annotations

from src.verify_capture_round.exposure_check import exposure_check


def test_exposure_all_levels_ok(mk_run, tmp_path):
    run_dir = mk_run("exp-ok")
    out = exposure_check(str(run_dir))
    assert out["missing"] is False
    assert out["ok"] is True
    assert all(row["ok"] for row in out["levels"])
    assert {row["exposed_frames"] for row in out["levels"]} == {10}


def test_exposure_detects_mismatch(mk_run, tmp_path):
    run_dir = mk_run("exp-bad", bad_exposure=1)
    out = exposure_check(str(run_dir))
    assert out["ok"] is False
    bad = [row for row in out["levels"] if row["level_index"] == 1][0]
    assert bad["exposed_frames"] == 9
    assert bad["n_frames"] == 10
    assert bad["ok"] is False


def test_exposure_missing_events(tmp_path):
    run_dir = tmp_path / "empty-run"
    run_dir.mkdir()
    out = exposure_check(str(run_dir))
    assert out["missing"] is True
    assert out["levels"] == []
    assert out["ok"] is False