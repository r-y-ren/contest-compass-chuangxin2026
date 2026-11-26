"""verify_capture_round 夹具：合成 run 目录。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
import yaml


def _write_kpi(run_dir: Path, *, link: str = "nrf24", rows: int = 3) -> None:
    path = run_dir / "kpi.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["timestamp_ms", "link", "source", "per", "judge_per"],
        )
        writer.writeheader()
        for idx in range(rows):
            writer.writerow(
                {
                    "timestamp_ms": 1000 + idx,
                    "link": link,
                    "source": link,
                    "per": 0.1,
                    "judge_per": 0.1,
                }
            )


def _write_events(run_dir: Path, *, levels: int = 2, bad_exposure: int | None = None) -> list[dict]:
    events: list[dict] = []
    for level in range(levels):
        exposed = 9 if level == bad_exposure else 10
        events.append(
            {
                "type": "judge_window",
                "level_index": level,
                "level_db": -20.0 + 5.0 * level,
                "n_frames": 10,
                "n_judged": 10,
                "n_sent": 40,
                "n_lost": 1,
                "per_mean": 0.025,
                "exposed_frames": exposed,
                "comparable": True,
            }
        )
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n",
        encoding="utf-8",
    )
    return events


def _write_meta(
    run_dir: Path,
    *,
    kpi_source: str = "nrf24",
    levels: int = 2,
    mismatch_level: int | None = None,
) -> None:
    rec = run_dir / "recordings"
    rec.mkdir(parents=True, exist_ok=True)
    annotations = []
    for level in range(levels):
        ann = {
            "core:sample_start": level * 1000,
            "core:sample_count": 500,
            "jam:style": "tone",
        }
        if kpi_source in ("nrf24", "esp32"):
            ann.update(
                {
                    "jam:kpi_source": kpi_source,
                    "jam:per": 0.5 if level == mismatch_level else 0.025,
                    "jam:n_judged": 10,
                    "jam:n_frames": 10,
                    "jam:n_sent": 40,
                    "jam:n_lost": 1,
                    "jam:comparable": True,
                }
            )
        elif kpi_source == "sim":
            ann["jam:kpi_source"] = "sim"
        annotations.append(ann)
    meta = {"global": {}, "captures": [], "annotations": annotations}
    (rec / f"{run_dir.name}.sigmf-meta").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _write_scenario(run_dir: Path, *, link: str = "nrf24", style: str = "tone") -> None:
    payload = {
        "style": style,
        "freq_hz": 2.476e9,
        "dut": {"source": link},
        "backend": "b210",
    }
    (run_dir / "scenario.yaml").write_text(yaml.safe_dump(payload), encoding="utf-8")


@pytest.fixture
def mk_run(tmp_path):
    """factory(run_id, **opts) -> run_dir"""

    def factory(
        run_id: str,
        *,
        link: str = "nrf24",
        style: str = "tone",
        levels: int = 2,
        with_recording: bool = True,
        with_kpi: bool = True,
        bad_exposure: int | None = None,
        kpi_mismatch: int | None = None,
        sim_only: bool = False,
    ) -> Path:
        run_dir = tmp_path / "runs" / run_id
        run_dir.mkdir(parents=True)
        (run_dir / "result.json").write_text(
            json.dumps({"status": "done", "style": style}), encoding="utf-8"
        )
        if with_kpi:
            if sim_only:
                _write_kpi(run_dir, link="sim", rows=2)
                _write_scenario(run_dir, link="sim", style=style)
            else:
                _write_kpi(run_dir, link=link, rows=2)
                _write_scenario(run_dir, link=link, style=style)
        else:
            _write_scenario(run_dir, link=link, style=style)
        _write_events(run_dir, levels=levels, bad_exposure=bad_exposure)
        if with_recording:
            ks = "sim" if sim_only else link
            _write_meta(
                run_dir,
                kpi_source=ks,
                levels=levels,
                mismatch_level=kpi_mismatch,
            )
        return run_dir

    return factory