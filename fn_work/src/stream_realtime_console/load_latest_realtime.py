"""读取最近一次运行的三路实时流快照（供 /pages/index 页面跳转返回后恢复图表与状态）。"""
from __future__ import annotations

import json
import os

from .stream_realtime_console import (
    EVENTS_FILENAME,
    KPI_FILENAME,
    MONITOR_FILENAME,
    RESULT_FILENAME,
    _csv_rows,
    _event_frames,
    _kpi_frames,
    _spectrum_frames,
)

__all__ = ["get_latest_realtime_snapshot"]

_MAX_KPI_FRAMES = 600
_MAX_SPECTRUM_ROWS = 512
_MAX_SPECTRUM_BINS = 192
_MAX_EVENTS = 64


def _downsample_bins(powers: list[float], cap: int = _MAX_SPECTRUM_BINS) -> list[float]:
    """峰值保持降采样单帧功率谱，控制跨页恢复载荷大小同时保留信号峰值特征。"""
    n = len(powers)
    if n <= cap:
        return powers
    out: list[float] = []
    for i in range(cap):
        b0 = (i * n) // cap
        b1 = max(b0 + 1, ((i + 1) * n) // cap)
        out.append(max(powers[b0:b1]))
    return out


def _read_lines(path: str) -> list[str]:
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return [line for line in fh.read().splitlines() if line.strip()]
    except OSError:
        return []


def _find_latest_run_dir(report_root: str | None) -> str | None:
    if not isinstance(report_root, str) or not report_root.strip() or not os.path.isdir(report_root):
        return None
    try:
        names = sorted(
            (
                n
                for n in os.listdir(report_root)
                if not n.startswith(".") and os.path.isdir(os.path.join(report_root, n))
            ),
            reverse=True,
        )
    except OSError:
        return None
    for name in names:
        rdir = os.path.join(report_root, name)
        if any(
            os.path.isfile(os.path.join(rdir, fn))
            for fn in (KPI_FILENAME, MONITOR_FILENAME, EVENTS_FILENAME, RESULT_FILENAME)
        ):
            return name
    return None


def _read_result_json(run_dir: str) -> dict | None:
    path = os.path.join(run_dir, RESULT_FILENAME)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _build_last_run_payload(
    dir_id: str | None,
    disk_result: dict | None,
    active_entry: dict | None,
) -> dict | None:
    if active_entry is not None:
        entry = dict(active_entry)
        entry.setdefault("dir_id", dir_id)
        return entry
    if dir_id is None or disk_result is None:
        return None
    raw_status = str(disk_result.get("status") or "").lower()
    mapped_status = "done" if raw_status in ("done", "completed", "ok") else (
        "failed" if raw_status in ("failed", "error") else (raw_status or "done")
    )
    sr = disk_result.get("scenario_result")
    sr_res = sr.get("result") if isinstance(sr, dict) and isinstance(sr.get("result"), dict) else {}
    failures = disk_result.get("failure_levels")
    if failures is None:
        failures = sr_res.get("failure_levels")
    return {
        "run_id": dir_id,
        "dir_id": dir_id,
        "status": mapped_status,
        "backend": disk_result.get("backend"),
        "result": {
            "status": disk_result.get("status") or mapped_status,
            "backend": disk_result.get("backend"),
            "clock_ref": disk_result.get("clock_ref"),
            "link": disk_result.get("link"),
            "failure_levels": failures if failures is not None else [],
            "report_path": disk_result.get("report_path"),
            "run_dir": dir_id,
        },
    }


def get_latest_realtime_snapshot(
    report_root: str | None,
    *,
    runs_map: dict | None = None,
    hub: dict | None = None,
) -> dict:
    """汇总最近一次运行的摘要与三路流帧（KPI / 频谱瀑布 / 事件），供切换页面返回后恢复现场。"""
    active_entry: dict | None = None
    if isinstance(runs_map, dict) and runs_map:
        # 优先选取仍在运行中的条目，其次取最后提交的一条
        running = [v for v in runs_map.values() if isinstance(v, dict) and v.get("status") == "running"]
        if running:
            active_entry = running[-1]
        else:
            all_entries = [v for v in runs_map.values() if isinstance(v, dict)]
            if all_entries:
                active_entry = all_entries[-1]

    latest_dir = _find_latest_run_dir(report_root)
    disk_result = None
    if latest_dir and report_root:
        disk_result = _read_result_json(os.path.join(report_root, latest_dir))

    frames: list[dict] = []
    if latest_dir and report_root:
        rdir = os.path.join(report_root, latest_dir)
        kpi_lines = _read_lines(os.path.join(rdir, KPI_FILENAME))
        if kpi_lines:
            # _kpi_frames 按表头列顺序解码，这里只需前 8 列即可准确还原 per/judge_per/rssi_dbm/retries
            kpi_frames = _kpi_frames(_csv_rows(kpi_lines), 0.0)
            kpi_frames.sort(key=lambda f: f.get("ts_ms") if f.get("ts_ms") is not None else 0.0)
            kpi_frames = kpi_frames[-_MAX_KPI_FRAMES:]
            frames.extend(kpi_frames)

        mon_lines = _read_lines(os.path.join(rdir, MONITOR_FILENAME))
        if mon_lines:
            spec_frames = _spectrum_frames(_csv_rows(mon_lines), 0.0, 0.0)
            if len(spec_frames) > _MAX_SPECTRUM_ROWS:
                # 均匀抽取覆盖全运行起止的 128 帧，保留完整功率阶梯演进跨页恢复视图
                n_spec = len(spec_frames)
                spec_frames = [
                    spec_frames[(i * (n_spec - 1)) // (_MAX_SPECTRUM_ROWS - 1)]
                    for i in range(_MAX_SPECTRUM_ROWS)
                ]
            for sf in spec_frames:
                sf["powers_db"] = _downsample_bins(sf["powers_db"])
            frames.extend(spec_frames)

        ev_lines = _read_lines(os.path.join(rdir, EVENTS_FILENAME))
        if ev_lines:
            ev_frames = _event_frames(ev_lines, 0.0)[-_MAX_EVENTS:]
            frames.extend(ev_frames)

    # 若磁盘帧为空（或运行中刚起测未落盘），补充 hub['history'] 中的最近实时帧
    if isinstance(hub, dict):
        hist = list(hub.get("history") or [])
        if hist and (not frames or (active_entry and active_entry.get("status") == "running")):
            seen = {
                (f.get("type"), f.get("ts_ms"), f.get("label"))
                for f in frames
            }
            for hf in hist:
                if not isinstance(hf, dict):
                    continue
                if hf.get("type") not in ("kpi", "spectrum", "event", "emergency_stopped"):
                    continue
                sig = (hf.get("type"), hf.get("ts_ms"), hf.get("label"))
                if sig not in seen:
                    seen.add(sig)
                    copy_f = dict(hf)
                    if copy_f.get("type") == "spectrum" and isinstance(copy_f.get("powers_db"), list):
                        copy_f["powers_db"] = _downsample_bins([float(x) for x in copy_f["powers_db"]])
                    frames.append(copy_f)

    run_payload = _build_last_run_payload(latest_dir, disk_result, active_entry)
    if run_payload is not None and latest_dir and not run_payload.get("dir_id"):
        run_payload["dir_id"] = latest_dir

    # 如果磁盘 result 没有 report_path 键但文件在位，补齐展示字段
    if (
        run_payload
        and isinstance(run_payload.get("result"), dict)
        and not run_payload["result"].get("report_path")
        and latest_dir
        and report_root
        and os.path.isfile(os.path.join(report_root, latest_dir, "report.md"))
    ):
        run_payload["result"]["report_path"] = os.path.join(report_root, latest_dir, "report.md")

    has_run = bool(frames or run_payload is not None)
    return {
        "has_run": has_run,
        "run": run_payload,
        "dir_id": latest_dir,
        "frames": frames,
    }
