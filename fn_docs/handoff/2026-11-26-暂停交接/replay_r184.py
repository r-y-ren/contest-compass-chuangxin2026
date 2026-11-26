"""R184 存量回放：真机域 41 条录音逐条取门控读数（只读；产物只写到命令行给定的 out.json）。

用法（在 fn_work 下运行；想看哪棵树的门控就把 PYTHONPATH 指向那棵树的 fn_work）:
    cd fn_work && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD .venv/bin/python \
        ../fn_docs/handoff/2026-11-26-暂停交接/replay_r184.py /tmp/r184_replay.json [索引.json]

读数：每条录音的门控三态、开块占比、底噪、动态范围、块对数功率分位、零功率块占比、最长开段（样本）。
树上是新门控（_block_power_gate 已实现）时按新口径出读数；是桩时改出旧判法的 fallback_full 与最长段。
"""
import json, sys, time
from pathlib import Path
import numpy as np
from src.make_spectrogram.make_spectrogram import make_spectrogram
import src.predict_style.predict_style as ps
from src.train_classifier.train_classifier import _resolve_data_file, _read_cf32

# 索引：仓内 fn_docs/results/2026-11-26-离线交叉验证索引.json 的 real41 键（条目 path 相对 fn_work——须在 fn_work 下运行）
INDEX = Path(sys.argv[2] if len(sys.argv) > 2 else "fn_docs/results/2026-11-26-离线交叉验证索引.json")
_key = "real41"
_json = json.loads(INDEX.read_text(encoding="utf-8"))
entries = [e for e in (_json[_key] if isinstance(_json, dict) and _key in _json else _json["entries"]) if not e.get("failed")]
OUT = Path(sys.argv[1])
NFFT = 256
try:
    from src.predict_style import _block_power_gate as bpg
    import numpy as _np
    _probe = bpg._block_power_gate(_np.zeros(1024, dtype=_np.complex128))
    NEW = isinstance(_probe, dict) and "mask" in _probe
except NotImplementedError:
    NEW = False
    NEW = False
rows, skipped = [], []
t0 = time.time()
for e in entries:
    try:
        data = _resolve_data_file(e.get("path"))
        iq = _read_cf32(data)
        spec_res = make_spectrogram(iq, nfft=NFFT)
        spec = np.asarray(spec_res["spec"], dtype=np.float64)
        feats = ps._signal_features(iq, spec)
        row = {
            "run_id": e.get("run_id"), "style": e.get("style"), "n": int(iq.size),
            "duty_on": round(float(feats["duty_on"]), 4), "duty_gated": bool(feats["duty_gated"]),
            "gate_periodic": bool(feats["gate_periodic"]), "env_cv": round(float(feats["env_cv"]), 4),
        }
        if NEW:
            g = bpg._block_power_gate(iq)
            mask = np.asarray(g["mask"], dtype=bool)
            runs = []
            start = None
            for i, v in enumerate(mask.tolist() + [False]):
                if v and start is None:
                    start = i
                elif not v and start is not None:
                    runs.append(i - start); start = None
            power = (np.abs(iq[: (iq.size // 256) * 256].reshape(-1, 256)) ** 2).mean(axis=1) if iq.size >= 256 else np.zeros(0)
            with np.errstate(divide="ignore"):
                bdb = 10.0 * np.log10(power)
            fin = bdb[np.isfinite(bdb)]
            row.update({
                "gate_state": feats["gate_state"], "gate_duty": round(float(feats["gate_duty"]), 4),
                "n_segments": len(feats["gate_segments"]), "floor_db": round(float(g["floor_db"]), 2),
                "dynamic_range_db": round(float(g["dynamic_range_db"]), 2),
                "q10": round(float(np.quantile(fin, 0.10)), 2) if fin.size else None,
                "q50": round(float(np.quantile(fin, 0.50)), 2) if fin.size else None,
                "q90": round(float(np.quantile(fin, 0.90)), 2) if fin.size else None,
                "q99": round(float(np.quantile(fin, 0.99)), 2) if fin.size else None,
                "max": round(float(fin.max()), 2) if fin.size else None,
                "zero_blocks": round(float(1.0 - fin.size / max(1, power.size)), 4),
                "n_blocks": int(mask.size), "open_blocks": int(mask.sum()),
                "longest_open_run_samples": int(max(runs, default=0) * 256),
                "open_run_blocks": sorted(runs, reverse=True)[:6],
            })
        else:
            segs = ps._extract_gate_segments(feats["gate"])
            longest = max((b - a for a, b in segs if b - a >= NFFT), default=0)
            row.update({"old_fallback_full": bool(feats["duty_on"] < ps._GATED_CONTINUOUS_MIN and longest < ps._ON_SEGMENT_KFFT * NFFT),
                        "old_longest_segment": int(longest), "old_n_segments": len(segs)})
        rows.append(row)
    except Exception as exc:
        skipped.append({"run_id": e.get("run_id"), "reason": f"{type(exc).__name__}: {exc}"})
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps({"new": NEW, "n": len(rows), "skipped": skipped, "rows": rows, "elapsed_s": round(time.time() - t0, 1)}, ensure_ascii=False, indent=1), encoding="utf-8")
from collections import Counter
print("new_gate:", NEW, "| rows:", len(rows), "| skipped:", len(skipped), "| elapsed", round(time.time() - t0, 1))
if NEW:
    print("state × style:", sorted(Counter((r["style"], r["gate_state"]) for r in rows).items()))
    print("fallback_full:", sum(r["gate_state"] == "fallback_full" for r in rows))
else:
    print("old fallback_full × style:", sorted(Counter(r["style"] for r in rows if r["old_fallback_full"]).items()))
