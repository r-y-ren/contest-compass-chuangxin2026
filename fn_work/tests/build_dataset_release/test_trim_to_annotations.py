"""trim_to_annotations 单元测试（R197）：标注窗裁剪、±0.1s 余量、样本平移、越界夹取与负例。"""
from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from src.build_dataset_release.trim_to_annotations import trim_to_annotations
from src.open_replay_backend.read_sigmf_timeline import read_sigmf_timeline


def _write_cf32_sigmf(
    directory: Path,
    stem: str,
    samples: list[complex],
    annotations: list[dict],
    *,
    sample_rate: float = 1000.0,
    captures: list[dict] | None = None,
    extra_global: dict | None = None,
) -> tuple[str, str]:
    directory.mkdir(parents=True, exist_ok=True)
    data_path = directory / f"{stem}.sigmf-data"
    meta_path = directory / f"{stem}.sigmf-meta"
    raw = b"".join(struct.pack("<2f", s.real, s.imag) for s in samples)
    data_path.write_bytes(raw)
    glob = {
        "core:datatype": "cf32_le",
        "core:sample_rate": sample_rate,
        "core:version": "1.2.0",
        "core:num_samples": len(samples),
        "jam:backend": "b210",
        "jam:run_id": stem,
    }
    if extra_global:
        glob.update(extra_global)
    meta = {
        "global": glob,
        "captures": captures
        if captures is not None
        else [{"core:sample_start": 0, "core:frequency": 2440e6, "jam:window_start_ts": 1000.0}],
        "annotations": annotations,
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return str(meta_path), str(data_path)


def test_trim_disjoint_annotations_preserves_samples_and_shifts_indices(tmp_path: Path):
    # 5000 samples @ 1000 Hz => margin 0.1s = 100 samples
    samples = [complex(float(i), float(-i)) for i in range(5000)]
    annotations = [
        {
            "core:sample_start": 500,
            "core:sample_count": 200,
            "jam:style": "sweep",
            "jam:power_db": -10,
            "jam:kpi_source": "nrf24",
            "jam:per": 0.05,
        },
        {
            "core:sample_start": 3000,
            "core:sample_count": 300,
            "jam:style": "sweep",
            "jam:power_db": 0,
            "jam:kpi_source": "nrf24",
            "jam:per": 0.25,
        },
    ]
    src_meta, src_data = _write_cf32_sigmf(tmp_path / "src", "run_a", samples, annotations)
    dst_meta = str(tmp_path / "dst" / "run_a.sigmf-meta")
    dst_data = str(tmp_path / "dst" / "run_a.sigmf-data")

    report = trim_to_annotations(src_meta, src_data, dst_meta, dst_data, margin_s=0.1)

    # Kept windows: [400, 800) (400 samples) + [2900, 3400) (500 samples) = 900 samples
    assert report["src_samples"] == 5000
    assert report["dst_samples"] == 900
    assert report["clamped_annotations"] == 0
    assert report["segments"] == [[400, 800], [2900, 3400]]

    out_meta = json.loads(Path(dst_meta).read_text(encoding="utf-8"))
    assert out_meta["global"]["core:num_samples"] == 900
    assert out_meta["global"]["jam:backend"] == "b210"
    assert out_meta["global"]["jam:run_id"] == "run_a"

    anns = out_meta["annotations"]
    assert len(anns) == 2
    assert anns[0]["core:sample_start"] == 100
    assert anns[0]["core:sample_count"] == 200
    assert anns[0]["jam:per"] == 0.05
    assert anns[1]["core:sample_start"] == 500
    assert anns[1]["core:sample_count"] == 300
    assert anns[1]["jam:per"] == 0.25

    # Read back with read_sigmf_timeline and check exact sample values inside each annotation
    blocks = list(read_sigmf_timeline(dst_meta, block_size=2048))
    trimmed_iq = blocks[0]["samples"]
    assert len(trimmed_iq) == 900
    assert trimmed_iq[100:300] == samples[500:700]
    assert trimmed_iq[500:800] == samples[3000:3300]
    assert out_meta["captures"][0]["core:sample_start"] == 0
    assert out_meta["captures"][1]["core:sample_start"] == 400


def test_trim_overlapping_padded_windows_merge_and_ci16_supported(tmp_path: Path):
    # ci16_le: 1000 Hz, margin 0.1s = 100 samples
    # Ann 0: [200, 300) -> padded [100, 400)
    # Ann 1: [450, 550) -> padded [350, 650) => merges to [100, 650) (550 samples)
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    total = 1000
    raw = b"".join(struct.pack("<2h", i, -i) for i in range(total))
    src_data = src_dir / "ci16_run.sigmf-data"
    src_data.write_bytes(raw)
    src_meta = src_dir / "ci16_run.sigmf-meta"
    src_meta.write_text(
        json.dumps(
            {
                "global": {
                    "core:datatype": "ci16_le",
                    "core:sample_rate": 1000.0,
                    "core:version": "1.2.0",
                    "core:num_samples": total,
                },
                "captures": [{"core:sample_start": 0, "core:frequency": 2412e6}],
                "annotations": [
                    {"core:sample_start": 200, "core:sample_count": 100, "jam:style": "tone"},
                    {"core:sample_start": 450, "core:sample_count": 100, "jam:style": "tone"},
                ],
            }
        ),
        encoding="utf-8",
    )

    dst_meta = str(tmp_path / "out" / "ci16_run.sigmf-meta")
    dst_data = str(tmp_path / "out" / "ci16_run.sigmf-data")
    report = trim_to_annotations(str(src_meta), str(src_data), dst_meta, dst_data)

    assert report["dst_samples"] == 550
    assert report["segments"] == [[100, 650]]
    out_meta = json.loads(Path(dst_meta).read_text(encoding="utf-8"))
    assert len(out_meta["captures"]) == 1
    assert out_meta["annotations"][0]["core:sample_start"] == 100
    assert out_meta["annotations"][1]["core:sample_start"] == 350
    blocks = list(read_sigmf_timeline(dst_meta, block_size=1024))
    assert len(blocks[0]["samples"]) == 550


def test_trim_clamps_out_of_bounds_annotations_and_counts_without_raising(tmp_path: Path):
    samples = [complex(float(i), 0.0) for i in range(500)]
    annotations = [
        {"core:sample_start": -50, "core:sample_count": 150, "jam:style": "pulse"},  # [0, 100)
        {"core:sample_start": 420, "core:sample_count": 200, "jam:style": "pulse"},  # [420, 500)
        {"core:sample_start": 600, "core:sample_count": 50, "jam:style": "pulse"},   # [500, 500)
    ]
    src_meta, src_data = _write_cf32_sigmf(tmp_path / "src", "clamp", samples, annotations)
    dst_meta = str(tmp_path / "dst" / "clamp.sigmf-meta")
    dst_data = str(tmp_path / "dst" / "clamp.sigmf-data")

    report = trim_to_annotations(src_meta, src_data, dst_meta, dst_data, margin_s=0.1)
    assert report["clamped_annotations"] == 3
    out_meta = json.loads(Path(dst_meta).read_text(encoding="utf-8"))
    anns = out_meta["annotations"]
    assert anns[0]["core:sample_start"] == 0
    assert anns[0]["core:sample_count"] == 100
    assert anns[1]["core:sample_count"] == 80
    assert anns[2]["core:sample_count"] == 0
    # Readable by read_sigmf_timeline without errors
    blocks = list(read_sigmf_timeline(dst_meta, block_size=1024))
    assert sum(len(b["samples"]) for b in blocks) == report["dst_samples"]


def test_trim_empty_annotations_writes_zero_samples(tmp_path: Path):
    samples = [1 + 2j] * 200
    src_meta, src_data = _write_cf32_sigmf(tmp_path / "src", "empty", samples, [])
    dst_meta = str(tmp_path / "dst" / "empty.sigmf-meta")
    dst_data = str(tmp_path / "dst" / "empty.sigmf-data")

    report = trim_to_annotations(src_meta, src_data, dst_meta, dst_data)
    assert report["dst_samples"] == 0
    assert Path(dst_data).stat().st_size == 0
    assert list(read_sigmf_timeline(dst_meta)) == []


def test_trim_rejects_missing_files_and_bad_metadata(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        trim_to_annotations(
            str(tmp_path / "missing.sigmf-meta"),
            str(tmp_path / "missing.sigmf-data"),
            str(tmp_path / "out.sigmf-meta"),
            str(tmp_path / "out.sigmf-data"),
        )

    samples = [1 + 0j] * 100
    src_meta, src_data = _write_cf32_sigmf(tmp_path / "src", "bad", samples, [])
    with pytest.raises(ValueError, match="margin_s"):
        trim_to_annotations(src_meta, src_data, str(tmp_path / "o.m"), str(tmp_path / "o.d"), margin_s=-0.1)

    # Corrupt num_samples mismatch
    meta = json.loads(Path(src_meta).read_text(encoding="utf-8"))
    meta["global"]["core:num_samples"] = 999
    Path(src_meta).write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="num_samples"):
        trim_to_annotations(src_meta, src_data, str(tmp_path / "o.m"), str(tmp_path / "o.d"))


def test_trim_rejects_same_path_inplace_to_avoid_data_loss(tmp_path: Path):
    """同源同目标会截断源数据——契约拒绝，源字节保持不变。"""
    samples = [complex(float(i), 0.0) for i in range(1000)]
    annotations = [{"core:sample_start": 100, "core:sample_count": 100}]
    src_meta, src_data = _write_cf32_sigmf(tmp_path / "src", "same", samples, annotations)
    size_before = Path(src_data).stat().st_size

    with pytest.raises(ValueError, match="dst_data 不可与 src_data"):
        trim_to_annotations(src_meta, src_data, src_meta, src_data)
    assert Path(src_data).stat().st_size == size_before

    dst_data_ok = str(tmp_path / "dst" / "same.sigmf-data")
    with pytest.raises(ValueError, match="dst_meta 不可与 src_meta"):
        trim_to_annotations(src_meta, src_data, src_meta, dst_data_ok)
    assert Path(src_data).stat().st_size == size_before
