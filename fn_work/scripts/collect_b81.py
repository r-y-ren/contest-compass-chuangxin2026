"""B81 批量采集编排（域三十三 R144；用户授权 2026-11-06"先自行进行、允许发射"）。
逐条：run_demo（真机 auto）→ 从 run 目录取 style/backend/freq → index register
→ 分块能量可见性快检（>中位+6dB 块数）。任一条 status!=completed 或可见性=0
即停（用户"异常再调整"）。日志逐条追加 fn_docs/实施-B81采集日志.txt。"""
import json, os, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from src.index_dataset.index_dataset import index_dataset
from src.open_replay_backend.read_sigmf_timeline import read_sigmf_timeline

PLAN = [  # 六次续跑：pulse 占空 0.1→0.5（pulse_width 0.5ms；power_dbm 无效已证——阶梯增益 R95 数列固定，占空提功率是唯一物理路径）
    ("pulse", "scenarios/b81_rec_pulse.yaml", 4),
]
LOG = "../fn_docs/实施-B81采集日志.txt"


def logline(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def visibility(run_dir):
    import glob
    metas = sorted(glob.glob(os.path.join(run_dir, "recordings", "*.sigmf-meta")))
    if not metas:
        return -1, 0.0
    blocks = [b for b in read_sigmf_timeline(metas[0]) if b.get("samples")]
    pows = [10 * np.log10(float(np.mean(np.abs(np.asarray(b["samples"])) ** 2)) + 1e-30) for b in blocks]
    med = float(np.median(pows))
    return sum(1 for p in pows if p > med + 6), float(max(pows) - med)


def register(run_id, run_dir):
    scen = {}
    with open(os.path.join(run_dir, "scenario.yaml"), encoding="utf-8") as f:
        for line in f:
            if ":" in line and not line.startswith("#"):
                k, v = line.split(":", 1)
                scen[k.strip()] = v.strip()
    res = json.load(open(os.path.join(run_dir, "result.json"), encoding="utf-8"))
    freq_hz = float(scen.get("freq_hz", 2450000000))
    index_dataset(
        "register",
        record={
            "run_id": run_id,
            "path": f"runs/{run_id}/recordings",
            "style": scen["style"],
            "freq_mhz": freq_hz / 1e6,
            "date": run_id[:8],
            "backend": res["backend"],
        },
        index_path="dataset/index.json",
        runs_root="runs",
    )


logline(f"\n== B81 批量采集启动 {time.strftime('%H:%M:%S')}（首条 225424 已采在外）==")
for style, scen, n in PLAN:
    for i in range(n):
        t0 = time.time()
        proc = subprocess.run(
            [".venv/bin/python", "-c",
             "import sys; from src.run_demo.run_demo import run_demo; "
             f"sys.exit(run_demo(['{scen}', '--backend', 'auto']))"],
            capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))) and "." or ".",
        )
        out = proc.stdout + proc.stderr
        run_dir = None
        for ln in out.splitlines():
            if "run_dir=" in ln and "status=" in ln:
                run_dir = ln.split("run_dir=")[1].split()[0]
                status = ln.split("status=")[1].split()[0]
                break
        if run_dir is None or status != "completed":
            logline(f"[ABORT] {style}#{i+1} 未完成: {out[-400:]}")
            sys.exit(1)
        run_id = os.path.basename(run_dir.rstrip("/"))
        nv, dyn = visibility(run_dir)
        register(run_id, run_dir)
        logline(f"[OK] {style}#{i+1} {run_id} 含发射块={nv} 动态={dyn:.1f}dB 耗时={time.time()-t0:.0f}s")
        if nv <= 0:
            logline(f"[ABORT] {style}#{i+1} 可见性=0（发射未入录音）——停等用户")
            sys.exit(2)
logline(f"== B81 批量采集完成 {time.strftime('%H:%M:%S')} ==")
