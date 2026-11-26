#!/usr/bin/env python3
"""存量 ESP 阻断 run 回填 failure_levels 并重生成 report.md（D1① 2026-11-26）。

对指定 run_id：读 events.jsonl 的 judge_window（level_index≥0），找首个
n_frames≥8 且 n_judged==0 的档，按 link_blocked 写入
scenario_result.result.failure_levels；再经 build_report 重写 report.md。
不删 recordings／kpi／events。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

# 允许直接 `python scripts/regen_link_blocked_failures.py`（cwd=fn_work 或仓库根）。
_FN_WORK = Path(__file__).resolve().parents[1]
if str(_FN_WORK) not in sys.path:
    sys.path.insert(0, str(_FN_WORK))

from src.build_report.build_report import build_report  # noqa: E402

RUN_IDS = (
    "20261126-190719",
    "20261126-192841",
    "20261126-193001",
)
#: 满窗门槛：存量窗为 10；兼容 min_judged=8 口径用 ≥8。
_MIN_FRAMES_FULL = 8


def _runs_root() -> Path:
    return _FN_WORK / "runs"


def _load_judge_windows(run_dir: Path) -> list[dict]:
    events_path = run_dir / "events.jsonl"
    windows: list[dict] = []
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("type") != "judge_window":
            continue
        level_index = event.get("level_index")
        if isinstance(level_index, bool) or not isinstance(level_index, int):
            continue
        if level_index < 0:
            continue
        windows.append(event)
    windows.sort(key=lambda item: item["level_index"])
    return windows


def _power_step_by_index(run_dir: Path) -> dict[int, dict]:
    mapping: dict[int, dict] = {}
    for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("type") != "power_step":
            continue
        step = event.get("step")
        if isinstance(step, int) and not isinstance(step, bool):
            mapping[step] = event
    return mapping


def _first_link_blocked(windows: list[dict]) -> dict | None:
    for window in windows:
        n_frames = window.get("n_frames")
        n_judged = window.get("n_judged")
        if not isinstance(n_frames, int) or isinstance(n_frames, bool):
            continue
        if not isinstance(n_judged, int) or isinstance(n_judged, bool):
            continue
        if n_frames >= _MIN_FRAMES_FULL and n_judged == 0:
            return window
    return None


def _failure_entry(
    *,
    style: str,
    window: dict,
    power_step: dict | None,
    threshold: float,
) -> dict:
    """与 record_failure_level 条目同形；per_at_failure=null（阻断 PER 不适用）。"""
    step = window["level_index"]
    target_db = window.get("level_db")
    if power_step is not None:
        if power_step.get("target_db") is not None:
            target_db = power_step["target_db"]
        achieved_att = power_step.get("achieved_db")
    else:
        achieved_att = None
    if isinstance(achieved_att, (int, float)) and not isinstance(achieved_att, bool):
        achieved_level = -float(achieved_att)
        level_basis = "achieved"
        missing = ["jsr_db"]
    elif target_db is not None:
        achieved_level = float(target_db)
        level_basis = "target_fallback"
        missing = ["achieved_db", "jsr_db"]
        achieved_att = None
    else:
        achieved_level = "unknown"
        level_basis = "unknown"
        missing = ["achieved_db", "target_db", "jsr_db"]

    n_frames = window.get("n_frames")
    detail = (
        f"link_blocked: n_frames={n_frames} 且 n_judged=0——"
        f"整档零接收（包增量全空），按阻断失效（PER 不适用；threshold={threshold})"
    )
    ts_ms = window.get("ts")
    if not isinstance(ts_ms, int) or isinstance(ts_ms, bool):
        ts_ms = 0
        missing.append("ts_ms")

    return {
        "style": style,
        "step": step,
        "failure_level_db": achieved_level,
        "level_basis": level_basis,
        "jsr_db": "unknown",
        "per_at_failure": None,
        "kpi_snapshot": {
            "target_db": target_db,
            "achieved_attenuation_db": (
                float(achieved_att)
                if isinstance(achieved_att, (int, float))
                and not isinstance(achieved_att, bool)
                else None
            ),
            "achieved_level_db": (
                achieved_level if achieved_level != "unknown" else None
            ),
            "per_result": {
                "per": None,
                "n_error": None,
                "n_total": n_frames,
                "window": {"type": "interval", "last_n": n_frames},
                "available": False,
                "samples_note": "link_blocked",
                "judge_basis": "link_blocked",
            },
            "verdict_detail": detail,
            "failure_basis": "link_blocked",
        },
        "ts_ms": ts_ms,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "missing_fields": missing,
    }


def _report_payload(run_dir: Path, result: dict, scenario: dict) -> dict:
    """对齐 run_demo._report_payload 的最小形状（供 build_report）。"""
    execute_result = result.get("scenario_result")
    inner = (
        execute_result.get("result")
        if isinstance(execute_result, dict)
        else None
    )
    failure_levels = (
        inner.get("failure_levels")
        if isinstance(inner, dict) and isinstance(inner.get("failure_levels"), list)
        else []
    )
    backend = result.get("backend")
    payload = {
        "run_id": run_dir.name,
        "backend": backend,
        "clock_ref": result.get("clock_ref"),
        "failure_levels": failure_levels,
        "scenario_result": execute_result,
    }
    if backend == "sim":
        payload["simulated_parts"] = ["sim 后端全流程（模拟链路演示）"]
    # scenario 仅用于形态判别；本脚本不改 scenario。
    _ = scenario
    return payload


def regen_one(run_id: str) -> dict:
    run_dir = _runs_root() / run_id
    if not run_dir.is_dir():
        return {"run_id": run_id, "ok": False, "error": "run_dir missing"}

    result_path = run_dir / "result.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    scenario = yaml.safe_load((run_dir / "scenario.yaml").read_text(encoding="utf-8"))
    style = scenario.get("style") or "unknown"
    threshold = float(scenario.get("judge_per_threshold") or 0.10)

    windows = _load_judge_windows(run_dir)
    blocked = _first_link_blocked(windows)
    if blocked is None:
        return {
            "run_id": run_id,
            "ok": False,
            "error": "no link_blocked window (n_frames>=8 & n_judged==0)",
            "windows": len(windows),
        }

    steps = _power_step_by_index(run_dir)
    entry = _failure_entry(
        style=style,
        window=blocked,
        power_step=steps.get(blocked["level_index"]),
        threshold=threshold,
    )

    execute_result = result.get("scenario_result")
    if not isinstance(execute_result, dict):
        return {"run_id": run_id, "ok": False, "error": "scenario_result missing"}
    inner = execute_result.get("result")
    if not isinstance(inner, dict):
        return {"run_id": run_id, "ok": False, "error": "scenario_result.result missing"}

    inner["failure_levels"] = [entry]
    result_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    report_path = build_report(str(run_dir), _report_payload(run_dir, result, scenario))
    failure_level_db = entry["failure_level_db"]
    return {
        "run_id": run_id,
        "ok": True,
        "blocked_level_index": blocked["level_index"],
        "n_frames": blocked.get("n_frames"),
        "n_judged": blocked.get("n_judged"),
        "failure_level_db": failure_level_db,
        "per_at_failure": entry["per_at_failure"],
        "report_path": report_path,
        "recordings_kept": (run_dir / "recordings").is_dir(),
        "kpi_kept": (run_dir / "kpi.csv").is_file(),
    }


def main(argv: list[str] | None = None) -> int:
    run_ids = list(argv) if argv else list(RUN_IDS)
    summaries = [regen_one(run_id) for run_id in run_ids]
    for summary in summaries:
        if summary.get("ok"):
            print(
                f"{summary['run_id']}: link_blocked @ level {summary['blocked_level_index']} "
                f"(n_frames={summary['n_frames']}, n_judged={summary['n_judged']}) "
                f"→ failure_level_db={summary['failure_level_db']} "
                f"per_at_failure={summary['per_at_failure']!r} "
                f"report={summary['report_path']}"
            )
        else:
            print(f"{summary['run_id']}: FAIL {summary.get('error')}")
    return 0 if all(item.get("ok") for item in summaries) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
