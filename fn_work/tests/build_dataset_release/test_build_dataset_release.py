"""build_dataset_release 单元测试（R197）：三子集构建、sim 域排除、缺失报错、CLI 与 datasheet。"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from src.build_dataset_release.build_dataset_release import build_dataset_release
from src.open_replay_backend.read_sigmf_timeline import read_sigmf_timeline
from src.validate_dataset_release.validate_dataset_release import validate_dataset_release


def _make_sigmf_pair(
    directory: Path,
    run_id: str,
    *,
    backend: str = "b210",
    style: str = "sweep",
    n_samples: int = 2000,
    sample_rate: float = 1000.0,
    kpi_source: str | None = None,
) -> tuple[str, str]:
    directory.mkdir(parents=True, exist_ok=True)
    data_path = directory / f"{run_id}.sigmf-data"
    meta_path = directory / f"{run_id}.sigmf-meta"
    samples = [complex(float(i % 17), float(i % 7)) for i in range(n_samples)]
    data_path.write_bytes(b"".join(struct.pack("<2f", s.real, s.imag) for s in samples))

    ann: dict = {
        "core:sample_start": 400,
        "core:sample_count": 300,
        "jam:style": style,
        "jam:power_db": -10,
        "jam:params": {"bandwidth_hz": 500000},
    }
    if kpi_source in ("nrf24", "esp32"):
        ann.update(
            {
                "jam:kpi_source": kpi_source,
                "jam:per": 0.125,
                "jam:n_judged": 16,
                "jam:n_frames": 16,
                "jam:n_sent": 16,
                "jam:n_lost": 2,
                "jam:comparable": True,
            }
        )
    elif kpi_source == "sim":
        ann["jam:kpi_source"] = "sim"

    meta = {
        "global": {
            "core:datatype": "cf32_le",
            "core:sample_rate": sample_rate,
            "core:version": "1.2.0",
            "core:num_samples": n_samples,
            "jam:backend": backend,
            "jam:run_id": run_id,
        },
        "captures": [{"core:sample_start": 0, "core:frequency": 2440e6, "jam:window_start_ts": 500.0}],
        "annotations": [ann],
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return str(meta_path), str(data_path)


def test_build_dataset_release_excludes_sim_and_passes_local_validation(tmp_path: Path):
    src_root = tmp_path / "raw_runs"
    paired_meta, paired_data = _make_sigmf_pair(
        src_root / "paired_1", "paired_nrf_01", backend="b210", style="bandlimited_noise", kpi_source="nrf24"
    )
    corpus_meta, corpus_data = _make_sigmf_pair(
        src_root / "corpus_1", "corpus_pb_01", backend="b210", style="partial_band", kpi_source=None
    )
    legacy_meta, legacy_data = _make_sigmf_pair(
        src_root / "legacy_1", "legacy_01", backend="b210", style="sweep", kpi_source=None
    )
    sim_src_meta, sim_src_data = _make_sigmf_pair(
        src_root / "sim_1", "sim_01", backend="sim", style="tone", kpi_source="sim"
    )
    # Also test sim declared in meta while source omits backend
    sim_meta_only, sim_data_only = _make_sigmf_pair(
        src_root / "sim_2", "sim_02", backend="SimBackend", style="chirp"
    )

    out_dir = tmp_path / "release"
    sources = [
        {
            "subset": "paired",
            "run_id": "paired_nrf_01",
            "meta_path": paired_meta,
            "data_path": paired_data,
            "scenario": {"style": "bandlimited_noise", "bandwidth_hz": 500000, "backend": "b210"},
        },
        {
            "subset": "corpus",
            "run_id": "corpus_pb_01",
            "meta_path": corpus_meta,
            "data_path": corpus_data,
        },
        {
            "subset": "legacy",
            "run_id": "legacy_01",
            "meta_path": legacy_meta,
            "data_path": legacy_data,
        },
        {
            "subset": "paired",
            "run_id": "sim_01",
            "backend": "sim",
            "meta_path": sim_src_meta,
            "data_path": sim_src_data,
        },
        {
            "subset": "corpus",
            "run_id": "sim_02",
            "meta_path": sim_meta_only,
            "data_path": sim_data_only,
        },
    ]

    result = build_dataset_release(sources, str(out_dir))
    assert result["count"] == 3
    assert result["counts_by_subset"] == {"paired": 1, "corpus": 1, "legacy": 1}
    assert set(result["excluded_sim"]) == {"sim_01", "sim_02"}

    # Ensure no sim files landed in output
    assert not list(out_dir.rglob("*sim_01*"))
    assert not list(out_dir.rglob("*sim_02*"))

    # Trimmed recordings are smaller (400-100..700+100 = 500 samples vs 2000) and readable
    for entry in result["entries"]:
        meta_file = out_dir / entry["meta_path"]
        assert meta_file.is_file()
        blocks = list(read_sigmf_timeline(str(meta_file)))
        assert sum(len(b["samples"]) for b in blocks) == 500

    # Datasheet shipped in output dir with Datasheets for Datasets 8 sections & legacy/license notes
    ds_text = (out_dir / "DATASHEET.md").read_text(encoding="utf-8")
    for heading in (
        "Motivation",
        "Composition",
        "Collection Process",
        "Preprocessing",
        "Uses",
        "Distribution",
        "Maintenance",
        "Limitations",
    ):
        assert heading in ds_text
    assert "CC-BY-4.0" in ds_text
    assert "single-configuration" in ds_text
    assert "legacy heuristic" in ds_text
    assert "highest attenuation step window is nearly empty" in ds_text
    assert "No Zenodo upload" in ds_text

    # Full validation passes
    validation = validate_dataset_release(str(out_dir))
    assert validation["ok"] is True

    # sha256sum -c compatibility check
    sha_proc = subprocess.run(
        ["sha256sum", "-c", "SHA256SUMS"],
        cwd=str(out_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert sha_proc.returncode == 0, sha_proc.stderr


def test_build_dataset_release_lists_all_missing_meta_or_data(tmp_path: Path):
    src_root = tmp_path / "raw"
    meta_ok, _ = _make_sigmf_pair(src_root, "only_meta")
    Path(src_root / "only_meta.sigmf-data").unlink()
    missing_meta = str(src_root / "ghost.sigmf-meta")
    missing_data = str(src_root / "ghost.sigmf-data")

    with pytest.raises(FileNotFoundError) as exc_info:
        build_dataset_release(
            [
                {"subset": "legacy", "meta_path": meta_ok},
                {"subset": "corpus", "meta_path": missing_meta, "data_path": missing_data},
            ],
            str(tmp_path / "out"),
        )
    msg = str(exc_info.value)
    assert "only_meta.sigmf-data" in msg
    assert "ghost.sigmf-meta" in msg
    assert "ghost.sigmf-data" in msg
    assert not (tmp_path / "out").exists()


def test_build_dataset_release_rejects_invalid_subset(tmp_path: Path):
    with pytest.raises(ValueError, match="subset"):
        build_dataset_release([{"subset": "sim_only", "meta_path": "a.sigmf-meta"}], str(tmp_path / "out"))


def test_build_dataset_release_cli_success_and_failure(tmp_path: Path):
    meta_p, data_p = _make_sigmf_pair(tmp_path / "raw", "cli_run", kpi_source="esp32")
    sources_file = tmp_path / "sources.json"
    sources_file.write_text(
        json.dumps([{"subset": "paired", "meta_path": meta_p, "data_path": data_p}]),
        encoding="utf-8",
    )
    out_dir = tmp_path / "cli_out"
    proc = subprocess.run(
        [sys.executable, "-m", "src.build_dataset_release", "--sources", str(sources_file), "--out", str(out_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["count"] == 1

    # Missing source file -> non-zero exit
    bad_sources = tmp_path / "bad_sources.json"
    bad_sources.write_text(
        json.dumps([{"subset": "legacy", "meta_path": str(tmp_path / "nope.sigmf-meta")}]),
        encoding="utf-8",
    )
    bad_proc = subprocess.run(
        [sys.executable, "-m", "src.build_dataset_release", "--sources", str(bad_sources), "--out", str(tmp_path / "bad_out")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_proc.returncode != 0
    assert "nope.sigmf-meta" in bad_proc.stderr
