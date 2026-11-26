"""Run 目录只读助手（verify_capture_round 专用，不写 run）。"""
from __future__ import annotations

import json
import os
from pathlib import Path

from src.build_report.build_report import _has_real_serial_rows, _read_kpi_rows
from src.index_dataset.index_dataset import _read_scenario_copy

_HARDWARE_LINKS = frozenset({"nrf24", "esp32"})


def list_run_dirs(runs_root: str) -> list[tuple[str, str]]:
    """返回 [(run_id, run_dir)]，仅含子目录。"""
    root = Path(runs_root)
    if not root.is_dir():
        return []
    out: list[tuple[str, str]] = []
    for name in sorted(os.listdir(root)):
        run_dir = root / name
        if run_dir.is_dir():
            out.append((name, str(run_dir)))
    return out


def read_events(run_dir: str) -> list[dict]:
    path = os.path.join(run_dir, "events.jsonl")
    if not os.path.isfile(path):
        return []
    events: list[dict] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                events.append(payload)
    return events


def run_link(run_dir: str) -> str | None:
    """链路键：优先 scenario dut.source，否则 kpi 真串口行的 link。"""
    scenario = _read_scenario_copy(run_dir)
    dut = scenario.get("dut") if isinstance(scenario.get("dut"), dict) else {}
    source = dut.get("source") if isinstance(dut, dict) else None
    if isinstance(source, str) and source.strip() in _HARDWARE_LINKS:
        return source.strip()
    rows = _read_kpi_rows(os.path.join(run_dir, "kpi.csv")) or []
    for row in rows:
        link = (row.get("link") or "").strip()
        if link in _HARDWARE_LINKS:
            return link
    return None


def has_real_serial_kpi(run_dir: str) -> bool:
    rows = _read_kpi_rows(os.path.join(run_dir, "kpi.csv"))
    return _has_real_serial_rows(rows)


def _first_sigmf_meta(run_dir: str) -> str | None:
    rec = Path(run_dir) / "recordings"
    if not rec.is_dir():
        return None
    metas = sorted(rec.glob("*.sigmf-meta"))
    return str(metas[0]) if metas else None


def has_annotated_recording(run_dir: str) -> bool:
    meta_path = _first_sigmf_meta(run_dir)
    if not meta_path:
        return False
    try:
        meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    annotations = meta.get("annotations") if isinstance(meta, dict) else None
    return isinstance(annotations, list) and len(annotations) > 0 and any(
        isinstance(a, dict) for a in annotations
    )


def load_sigmf_meta(run_dir: str) -> dict | None:
    meta_path = _first_sigmf_meta(run_dir)
    if not meta_path:
        return None
    try:
        meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None


def is_sim_only_run(run_dir: str) -> bool:
    rows = _read_kpi_rows(os.path.join(run_dir, "kpi.csv")) or []
    if not rows:
        scenario = _read_scenario_copy(run_dir)
        dut = scenario.get("dut") if isinstance(scenario.get("dut"), dict) else {}
        source = dut.get("source") if isinstance(dut, dict) else None
        return source == "sim" or scenario.get("backend") == "sim"
    return not _has_real_serial_rows(rows)