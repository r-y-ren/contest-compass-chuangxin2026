"""零发射真串口预演：sim 后端（不碰 B210、零发射）＋NRF 真串口链，经正式编排 run_demo 跑一遍。
统计串口打开次数、看 link_ready／基线／逐档判据窗、kpi 行来源与溯源结果。
用法: run_rehearsal.py <场景路径> <out_dir>"""
import collections
import contextlib
import copy
import io
import json
import os
import pathlib
import re
import shutil
import sys
import time

scenario_path, out = sys.argv[1], pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
fn_work = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../..", "fn_work"))
os.chdir(fn_work)
sys.path.insert(0, fn_work)
import serial

opens = []
_Orig = serial.Serial


class CountingSerial(_Orig):
    def __init__(self, *args, **kwargs):
        opens.append({"t": round(time.monotonic(), 3), "baud": kwargs.get("baudrate")})
        super().__init__(*args, **kwargs)

    def open(self):
        opens.append({"t": round(time.monotonic(), 3), "open": self.port})
        return super().open()


serial.Serial = CountingSerial
from src.run_demo.run_demo import run_demo
import src.run_demo.run_demo as rd

print("code_tree =", rd.__file__)
print("date", time.strftime("%F %T"), "｜发射：sim 后端，零射频发射；只读串口")
t0 = time.monotonic()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc = run_demo([scenario_path, "--backend", "sim", "--no-ledger"])
elapsed = round(time.monotonic() - t0, 1)
text = buf.getvalue()
(out / "stdout.txt").write_text(text, encoding="utf-8")
m = re.search(r"run_dir=(\S+)", text)
run_dir = pathlib.Path(m.group(1)) if m else None
print(f"rc={rc} 耗时 {elapsed}s run_dir={run_dir}")
print("摘要行:", [ln for ln in text.splitlines() if "run_dir=" in ln][:1])
rel = [o for o in opens if "open" in o]
print(f"串口打开次数: {len(rel)} → {[(o['open'], round(o['t'] - t0, 2)) for o in rel]}")
if run_dir is None:
    sys.exit(1)
for name in ("events.jsonl", "kpi.csv", "result.json", "report.md", "scenario.yaml", "run.log"):
    if (run_dir / name).exists():
        shutil.copy(run_dir / name, out / name)
events = [json.loads(ln) for ln in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
start = next((e["ts"] for e in events if e.get("type") == "protocol_start"), None)
print("事件类型计数:", dict(collections.Counter(e.get("type") for e in events)))
for e in events:
    if e.get("type") in ("protocol_start", "link_ready", "baseline", "ladder_stop", "protocol_stop", "failure_level", "tx_watchdog"):
        body = {k: v for k, v in e.items() if k not in ("ts", "wallclock", "recorded_at", "ts_ms")}
        print(f"  +{(e.get('ts') or start) - start:8.0f} ms  {json.dumps(body, ensure_ascii=False)[:230]}")
for e in events:
    if e.get("type") == "judge_window":
        body = {k: e.get(k) for k in ("level_index", "n_frames", "n_judged", "n_sent", "n_lost", "per_mean", "comparable", "incomparable_reason", "ci_basis", "exposed_frames")}
        print(f"  +{e['ts'] - start:8.0f} ms  judge_window {json.dumps(body, ensure_ascii=False)}")
rows = list(__import__("csv").DictReader(open(run_dir / "kpi.csv", encoding="utf-8")))
print("kpi 行数:", len(rows), "｜link 分布:", dict(collections.Counter(r.get("link") for r in rows)), "｜source 分布:", dict(collections.Counter(r.get("source") for r in rows)))
print("kpi 表头:", list(rows[0]) if rows else None)
res = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
pr = (res.get("scenario_result") or {}).get("result") or {}
print("协议结果:", {k: pr.get(k) for k in ("status", "steps_executed", "comparable_levels", "levels_scanned", "stopped_early", "stopped_at")}, "｜baseline:", {k: (pr.get("baseline") or {}).get(k) for k in ("passed", "per_mean", "n_judged", "stop_reason")})
tr = res.get("traceability") or {}
print("溯源:", {k: tr.get(k) for k in ("passed",)} , "mismatches:", (tr.get("mismatches") or [])[:3])
print("顶层 status/exit_semantics/backend:", res.get("status"), res.get("exit_semantics"), res.get("backend"), "｜tx_stats:", res.get("tx_stats"))
