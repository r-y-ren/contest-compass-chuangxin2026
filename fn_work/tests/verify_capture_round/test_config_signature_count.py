"""config_signature_count 单测（R190）。"""
from __future__ import annotations

import json

from src.verify_capture_round.config_signature_count import config_signature_count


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