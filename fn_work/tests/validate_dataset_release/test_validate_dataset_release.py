"""validate_dataset_release 集成与反例测试（R197）：三项联合校验及 CLI 退出码。"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from src.build_dataset_release.build_dataset_release import build_dataset_release
from src.validate_dataset_release.validate_dataset_release import validate_dataset_release


def _build_sample_dataset(tmp_path: Path) -> Path:
    src = tmp_path / "raw"
    src.mkdir()

    def make_pair(name: str, *, with_kpi: bool) -> dict[str, str]:
        data_p = src / f"{name}.sigmf-data"
        meta_p = src / f"{name}.sigmf-meta"
        samples = [complex(float(i), 0.0) for i in range(1000)]
        data_p.write_bytes(b"".join(struct.pack("<2f", s.real, s.imag) for s in samples))
        ann: dict = {
            "core:sample_start": 200,
            "core:sample_count": 200,
            "jam:style": "bandlimited_noise",
            "jam:params": {"bw_hz": 500000},
        }
        if with_kpi:
            ann.update(
                {
                    "jam:kpi_source": "nrf24",
                    "jam:per": 0.25,
                    "jam:n_judged": 8,
                    "jam:n_frames": 8,
                    "jam:n_sent": 8,
                    "jam:n_lost": 2,
                    "jam:comparable": True,
                }
            )
        meta = {
            "global": {
                "core:datatype": "cf32_le",
                "core:sample_rate": 1000.0,
                "core:version": "1.2.0",
                "core:num_samples": 1000,
                "jam:backend": "b210",
                "jam:run_id": name,
            },
            "captures": [{"core:sample_start": 0, "core:frequency": 2440e6}],
            "annotations": [ann],
        }
        meta_p.write_text(json.dumps(meta), encoding="utf-8")
        return {"meta_path": str(meta_p), "data_path": str(data_p)}

    p_pair = make_pair("paired_run", with_kpi=True)
    l_pair = make_pair("legacy_run", with_kpi=False)
    out_dir = tmp_path / "dataset"
    build_dataset_release(
        [
            {"subset": "paired", **p_pair},
            {"subset": "legacy", **l_pair},
        ],
        str(out_dir),
    )
    return out_dir


def test_validate_dataset_release_cli_ok_and_failure_exit_codes(tmp_path: Path):
    ds_dir = _build_sample_dataset(tmp_path)

    proc_ok = subprocess.run(
        [sys.executable, "-m", "src.validate_dataset_release", str(ds_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ok.returncode == 0, proc_ok.stderr
    report = json.loads(proc_ok.stdout)
    assert report["ok"] is True

    # Break KPI in paired meta (and leave SHA256SUMS stale too) -> non-zero exit (1)
    paired_meta = ds_dir / "paired" / "paired_run.sigmf-meta"
    meta_obj = json.loads(paired_meta.read_text(encoding="utf-8"))
    del meta_obj["annotations"][0]["jam:per"]
    paired_meta.write_text(json.dumps(meta_obj), encoding="utf-8")

    proc_fail = subprocess.run(
        [sys.executable, "-m", "src.validate_dataset_release", str(ds_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_fail.returncode == 1
    fail_report = json.loads(proc_fail.stdout)
    assert fail_report["ok"] is False
    assert fail_report["paired_kpi"]["entries_without_kpi"]
    assert fail_report["pairs_and_hashes"]["hash_mismatch"]

    # Corrupt index.json -> exit code 2
    (ds_dir / "index.json").write_text("{corrupt", encoding="utf-8")
    proc_bad_idx = subprocess.run(
        [sys.executable, "-m", "src.validate_dataset_release", str(ds_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_bad_idx.returncode == 2


def test_validate_dataset_release_rejects_empty_path():
    with pytest.raises(ValueError, match="dataset_dir"):
        validate_dataset_release("")
