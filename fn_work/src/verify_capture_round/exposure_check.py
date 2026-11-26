"""逐档暴露检查：读 judge_window 事件，断言 exposed_frames == n_frames（R190）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import os

from src.verify_capture_round._run_io import read_events

__all__ = ["exposure_check"]


def exposure_check(run_dir: str) -> dict:
    """逐档暴露检查：读 judge_window 事件，断言 exposed_frames == n_frames（R190）（详见 fn_docs/responsibility.md）。

    返回 levels 列表（带 level_index、exposed_frames、n_frames、ok）；缺事件记入 missing。
    """
    run_id = os.path.basename(os.path.normpath(run_dir))
    events = read_events(run_dir)
    judge_windows = [
        e
        for e in events
        if isinstance(e, dict)
        and e.get("type") == "judge_window"
        and isinstance(e.get("level_index"), int)
        and not isinstance(e.get("level_index"), bool)
        and e["level_index"] >= 0
    ]
    if not judge_windows:
        return {
            "run_id": run_id,
            "levels": [],
            "missing": True,
            "ok": False,
        }
    by_level: dict[int, dict] = {}
    for event in judge_windows:
        level_index = event["level_index"]
        if level_index not in by_level:
            by_level[level_index] = event
    levels: list[dict] = []
    for level_index in sorted(by_level):
        event = by_level[level_index]
        exposed = event.get("exposed_frames")
        n_frames = event.get("n_frames")
        ok = (
            isinstance(exposed, int)
            and not isinstance(exposed, bool)
            and isinstance(n_frames, int)
            and not isinstance(n_frames, bool)
            and exposed == n_frames
        )
        levels.append(
            {
                "level_index": level_index,
                "exposed_frames": exposed,
                "n_frames": n_frames,
                "ok": ok,
            }
        )
    return {
        "run_id": run_id,
        "levels": levels,
        "missing": False,
        "ok": all(row["ok"] for row in levels),
    }