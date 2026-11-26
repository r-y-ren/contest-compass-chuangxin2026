"""verify_annotation_kpi 单测（R189／R190）。"""
from __future__ import annotations

from src.verify_capture_round.verify_annotation_kpi import verify_annotation_kpi


def test_annotation_kpi_ok(mk_run):
    run_dir = mk_run("kpi-ok", link="nrf24")
    out = verify_annotation_kpi(str(run_dir))
    assert out["ok"] is True
    assert out["checked"] == 2
    assert out["mismatches"] == []


def test_annotation_kpi_mismatch(mk_run):
    run_dir = mk_run("kpi-bad", link="esp32", kpi_mismatch=0)
    out = verify_annotation_kpi(str(run_dir))
    assert out["ok"] is False
    assert out["mismatches"][0]["field"] == "jam:per"


def test_sim_only_rejects_numeric_kpi(mk_run):
    run_dir = mk_run("sim-run", sim_only=True)
    # 强行给 sim 标注塞数值（夹具默认 sim 无数值；补写一条脏标注）
    meta_path = run_dir / "recordings" / f"{run_dir.name}.sigmf-meta"
    import json

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["annotations"][0]["jam:per"] = 0.1
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    out = verify_annotation_kpi(str(run_dir))
    assert out["ok"] is False
    assert any(m["field"] == "jam:per" for m in out["mismatches"])