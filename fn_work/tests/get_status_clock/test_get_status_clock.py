"""get_status_clock 单测（R104）：最近运行口径/未记录不假绿/实时分支/端点合约。

用例名统一 ``test_status_clock_`` 前缀（pytest -k status_clock 发现本族）。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.get_status_clock import get_status_clock as status_clock_module
from src.get_status_clock.get_status_clock import (
    DEFAULT_REPORT_ROOT,
    SOURCE_LATEST_RUN,
    SOURCE_LIVE,
    SOURCE_UNRECORDED,
    get_status_clock,
)

try:  # 端点合约用——fastapi 缺库环境整组端点用例 skip
    from fastapi.testclient import TestClient

    from src.serve_console.create_console_app import create_console_app

    _HAS_FASTAPI = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_FASTAPI = False

needs_fastapi = pytest.mark.skipif(
    not _HAS_FASTAPI, reason="环境缺 fastapi/httpx——TestClient 不可用"
)

RESULT_KEYS = {
    "clock_ref",
    "source",
    "available",
    "status",
    "note",
    "run_id",
    "warnings",
}


def _seed_run(
    root: Path,
    run_id: str,
    started_at: float,
    clock_ref: str | None = "gpsdo",
    *,
    status: str = "done",
    scenario_status: str | None = "completed",
    scenario_name: str = "演示场景",
    style: str = "tone",
    failure_levels: list | None = None,
) -> Path:
    """播种一轮运行：result.json（result 契约）+ scenario.yaml（摘要补缺源）。"""
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": status,
        "started_at": started_at,
        "backend": "SimBackend",
    }
    if clock_ref is not None:
        payload["clock_ref"] = clock_ref
    if scenario_status is not None:
        payload["scenario_result"] = {
            "status": scenario_status,
            "result": {"failure_levels": list(failure_levels or [])},
        }
    (run_dir / "result.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    (run_dir / "scenario.yaml").write_text(
        f"name: {scenario_name}\nstyle: {style}\n", encoding="utf-8"
    )
    return run_dir


def _make_client(tmp_path, report_root, run_ctx=None):
    # 控制台侧目录与 report_root 分离：scenario_dir 若落进 report_root 会被
    # list_run_summaries 当成 no_result 运行目录（mtime 兜底排序可能抢首行）。
    sdir = tmp_path / "console" / "scenarios"
    sdir.mkdir(parents=True, exist_ok=True)
    deps = {
        "runner": lambda scenario: {},
        "stop_flag": {"flag": False},
        "scenario_dir": str(sdir),
        "report_root": str(report_root),
        "static_pages": {},
    }
    if run_ctx is not None:
        deps["run_ctx"] = run_ctx
    return TestClient(create_console_app(deps))


# ---- 最近运行口径 ----


def test_status_clock_uses_latest_run_and_marks_source(tmp_path):
    """① 多 run：取最近一轮 clock_ref，source=最近运行，注明非实时。"""
    _seed_run(tmp_path, "20260101-000001", 100.0, "software")
    _seed_run(tmp_path, "20260102-000002", 200.0, "gpsdo")
    result = get_status_clock(str(tmp_path))
    assert set(result) == RESULT_KEYS
    assert result["clock_ref"] == "gpsdo"
    assert result["source"] == SOURCE_LATEST_RUN
    assert result["available"] is True and result["status"] == "available"
    assert result["run_id"] == "20260102-000002"
    assert "最近运行" in result["note"] and "非实时" in result["note"]


def test_status_clock_software_record_is_degraded(tmp_path):
    """② 记录为 software→available=True 但 status=degraded（软件钟不假绿）。"""
    _seed_run(tmp_path, "20260101-000001", 100.0, "software")
    result = get_status_clock(str(tmp_path))
    assert result["clock_ref"] == "software"
    assert result["available"] is True and result["status"] == "degraded"
    assert "软件钟" in result["note"]


def test_status_clock_no_runs_unavailable(tmp_path):
    """③ 无运行记录→unavailable/source=未记录/clock_ref=None（不拿默认 software 冒充）。"""
    result = get_status_clock(str(tmp_path))
    assert result["available"] is False and result["status"] == "unavailable"
    assert result["clock_ref"] is None and result["source"] == SOURCE_UNRECORDED
    assert "无运行记录" in result["note"] and "冒充" in result["note"]


def test_status_clock_latest_without_clock_ref_no_fallback(tmp_path):
    """④ 最新一轮未记 clock_ref→unavailable（不回溯更早 run 的 gpsdo）。"""
    _seed_run(tmp_path, "20260101-000001", 100.0, "gpsdo")
    _seed_run(tmp_path, "20260102-000002", 200.0, None)
    result = get_status_clock(str(tmp_path))
    assert result["available"] is False and result["status"] == "unavailable"
    assert result["run_id"] == "20260102-000002"
    assert result["clock_ref"] is None
    assert "不回溯" in result["note"]


def test_status_clock_latest_without_result_json_unavailable(tmp_path):
    """⑤ 最新目录无 result.json（no_result 行）→unavailable 含原因。"""
    (tmp_path / "20260103-000003").mkdir()
    result = get_status_clock(str(tmp_path))
    assert result["available"] is False
    assert result["run_id"] == "20260103-000003"
    assert "result.json" in result["note"]


def test_status_clock_read_failure_is_unavailable(monkeypatch, tmp_path):
    """⑥ 运行记录读取异常→unavailable 含原因（不反杀）。"""
    def boom(root):
        raise OSError("report root unreadable")

    monkeypatch.setattr(status_clock_module, "list_run_summaries", boom)
    result = get_status_clock(str(tmp_path))
    assert result["available"] is False and result["status"] == "unavailable"
    assert "OSError" in result["note"] and "report root unreadable" in result["note"]


def test_status_clock_invalid_report_root_is_unavailable():
    """⑦ report_root 形状不符→unavailable 含形状原因（不抛）。"""
    result = get_status_clock(123)  # type: ignore[arg-type]
    assert result["available"] is False and result["status"] == "unavailable"
    assert "report_root" in result["note"]


# ---- 实时分支（显式已打开后端；不新开设备） ----


def test_status_clock_realtime_backend_uses_resolver(monkeypatch):
    """⑧ 显式后端→resolve_clock_reference 实时口径，来源标注实时。"""
    seen: list = []

    def fake_resolve(backend):
        seen.append(backend)
        return {
            "clock_ref": "external",
            "basis": {},
            "discipline_applied": False,
            "warnings": [],
        }

    monkeypatch.setattr(status_clock_module, "resolve_clock_reference", fake_resolve)
    sentinel = object()
    result = get_status_clock(backend=sentinel)
    assert seen == [sentinel]
    assert result["clock_ref"] == "external" and result["source"] == SOURCE_LIVE
    assert result["available"] is True and result["status"] == "available"
    assert "实时" in result["note"]


def test_status_clock_realtime_resolver_exception_unavailable(monkeypatch):
    """⑨ 实时解析异常→unavailable（source=实时，原因进 note）。"""
    def boom(backend):
        raise RuntimeError("resolver exploded")

    monkeypatch.setattr(status_clock_module, "resolve_clock_reference", boom)
    result = get_status_clock(backend=object())
    assert result["available"] is False and result["status"] == "unavailable"
    assert result["source"] == SOURCE_LIVE
    assert "resolver exploded" in result["note"]


# ---- 端点合约（GET /api/status/clock） ----


@needs_fastapi
def test_status_clock_endpoint_latest_run(tmp_path):
    """⑩ TestClient：端点读 deps['report_root'] 最新一轮（与摘要排序同源）。"""
    runs = tmp_path / "runs"
    _seed_run(runs, "20260101-000001", 100.0, "software")
    _seed_run(runs, "20260102-000002", 200.0, "gpsdo")
    with _make_client(tmp_path, runs) as client:
        resp = client.get("/api/status/clock")
    assert resp.status_code == 200
    body = resp.json()
    assert body["clock_ref"] == "gpsdo" and body["source"] == SOURCE_LATEST_RUN
    assert body["run_id"] == "20260102-000002"


@needs_fastapi
def test_status_clock_endpoint_no_record_unavailable(tmp_path):
    """⑪ TestClient：空 report_root→200 unavailable（不冒充实时）。"""
    runs = tmp_path / "runs"
    runs.mkdir()
    with _make_client(tmp_path, runs) as client:
        resp = client.get("/api/status/clock")
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is False and body["status"] == "unavailable"
    assert body["source"] == SOURCE_UNRECORDED


@needs_fastapi
def test_status_clock_endpoint_does_not_touch_live_backend(monkeypatch, tmp_path):
    """⑫ TestClient：run_ctx 在途后端在场时端点仍只读最近运行记录——
    不调用 resolve_clock_reference（避免状态查询重新驯服时钟/扰动在途运行）。"""
    runs = tmp_path / "runs"
    _seed_run(runs, "20260104-000004", 300.0, "external")

    def must_not_run(backend):
        raise AssertionError("状态端点不应在在途后端上执行 resolve_clock_reference")

    monkeypatch.setattr(status_clock_module, "resolve_clock_reference", must_not_run)
    with _make_client(tmp_path, runs, run_ctx={"backend": object()}) as client:
        resp = client.get("/api/status/clock")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == SOURCE_LATEST_RUN and body["clock_ref"] == "external"
    assert body["run_id"] == "20260104-000004"
    assert body["available"] is True
