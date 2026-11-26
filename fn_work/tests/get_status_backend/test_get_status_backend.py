"""get_status_backend 单测（R104）：只读探测口径/无设备不假绿/异常收敛/端点合约。

用例名统一 ``test_status_backend_`` 前缀（pytest -k status_backend 发现本族）。
只读性证据：探测命中用例同时把 autodetect_backend 的 open_b210_backend/
open_sim_backend 替换为记录器——端点返回 available=True 时打开函数零调用
（复用只读探测层 probe_uhd_devices，不建立设备会话）。
"""
from __future__ import annotations

import pytest

from src.get_status_backend import get_status_backend as status_backend_module
from src.get_status_backend.get_status_backend import PROBE_SOURCE, get_status_backend

try:  # 端点合约用——fastapi 缺库环境整组端点用例 skip
    from fastapi.testclient import TestClient

    from src.serve_console.create_console_app import create_console_app

    _HAS_FASTAPI = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_FASTAPI = False

needs_fastapi = pytest.mark.skipif(
    not _HAS_FASTAPI, reason="环境缺 fastapi/httpx——TestClient 不可用"
)

#: 状态端点输出键集（页面/契约消费面）。
RESULT_KEYS = {
    "backend",
    "kind",
    "available",
    "status",
    "source",
    "decision",
    "devices",
    "note",
}


def _probe(devices=None, available=False, error=None) -> dict:
    """构造 probe_uhd_devices 形状的探测结果。"""
    return {
        "devices": list(devices or []),
        "raw": "",
        "available": available,
        "error": error,
    }


def _device() -> dict:
    return {"index": 0, "serial": "MOCKB210", "product": "B210", "type": "b200"}


def _make_client(tmp_path):
    """最小 create_console_app 装配（状态端点不消费 runner/report_root 内容）。"""
    sdir = tmp_path / "scenarios"
    sdir.mkdir(exist_ok=True)
    rroot = tmp_path / "reports"
    rroot.mkdir(exist_ok=True)
    app = create_console_app(
        {
            "runner": lambda scenario: {},
            "stop_flag": {"flag": False},
            "scenario_dir": str(sdir),
            "report_root": str(rroot),
            "static_pages": {},
        }
    )
    return TestClient(app)


# ---- 只读探测与三态 ----


def test_status_backend_probe_hit_reports_b210_without_opening_device(monkeypatch):
    """① 探测命中→b210/available/probe_hit；打开函数零调用（不占用设备）。"""
    opened: list = []
    from src.autodetect_backend import autodetect_backend as autodetect_module

    monkeypatch.setattr(
        autodetect_module, "open_b210_backend", lambda params: opened.append(params)
    )
    monkeypatch.setattr(
        autodetect_module, "open_sim_backend", lambda params: opened.append(params)
    )
    monkeypatch.setattr(
        status_backend_module,
        "probe_uhd_devices",
        lambda: _probe([_device()], available=True),
    )

    result = get_status_backend()
    assert set(result) == RESULT_KEYS
    assert result["backend"] == "b210" and result["kind"] == "b210"
    assert result["available"] is True and result["status"] == "available"
    assert result["decision"] == "probe_hit"
    assert result["source"] == PROBE_SOURCE
    assert "uhd_find_devices" in result["source"] and "不打开" in result["source"]
    assert result["devices"] == [_device()]
    assert "MOCKB210" in result["note"] and "未打开/占用设备" in result["note"]
    assert opened == []  # 只读探测：未调用任何后端打开函数


def test_status_backend_no_device_is_unavailable_not_fake_green(monkeypatch):
    """② 无设备→backend=sim（降级目标）/available=False/status=unavailable。"""
    monkeypatch.setattr(
        status_backend_module, "probe_uhd_devices", lambda: _probe([], available=False)
    )
    result = get_status_backend()
    assert set(result) == RESULT_KEYS
    assert result["backend"] == "sim" and result["kind"] == "sim"
    assert result["available"] is False and result["status"] == "unavailable"
    assert result["decision"] == "auto_fallback"
    assert "no_device" in result["note"] and "sim" in result["note"]
    assert result["devices"] == []


def test_status_backend_probe_cli_error_is_unavailable(monkeypatch):
    """③ CLI 失败（binary_missing）→unavailable+decision=error，原因进 note。"""
    monkeypatch.setattr(
        status_backend_module,
        "probe_uhd_devices",
        lambda: _probe([], available=False, error="binary_missing"),
    )
    result = get_status_backend()
    assert result["available"] is False and result["status"] == "unavailable"
    assert result["decision"] == "error"
    assert "binary_missing" in result["note"]


def test_status_backend_inconsistent_probe_is_unavailable(monkeypatch):
    """④ 自相矛盾（available=True 但设备段空）→unavailable，不假绿。"""
    monkeypatch.setattr(
        status_backend_module, "probe_uhd_devices", lambda: _probe([], available=True)
    )
    result = get_status_backend()
    assert result["available"] is False and result["status"] == "unavailable"
    assert result["decision"] == "auto_fallback"
    assert "probe_inconsistent" in result["note"]


def test_status_backend_probe_exception_is_unavailable(monkeypatch):
    """⑤ 探测抛异常→unavailable 含原因（不反杀）。"""
    def boom():
        raise RuntimeError("uhd cli exploded")

    monkeypatch.setattr(status_backend_module, "probe_uhd_devices", boom)
    result = get_status_backend()
    assert set(result) == RESULT_KEYS
    assert result["available"] is False and result["status"] == "unavailable"
    assert "RuntimeError" in result["note"] and "uhd cli exploded" in result["note"]
    assert result["devices"] == []


def test_status_backend_non_dict_probe_is_unavailable(monkeypatch):
    """⑥ 探测返回非 dict→unavailable 含形状原因（不抛）。"""
    monkeypatch.setattr(status_backend_module, "probe_uhd_devices", lambda: ["bad"])
    result = get_status_backend()
    assert result["available"] is False and result["status"] == "unavailable"
    assert "list" in result["note"]


# ---- 端点合约（GET /api/status/backend） ----


@needs_fastapi
def test_status_backend_endpoint_shape_hit(monkeypatch, tmp_path):
    """⑦ TestClient：GET /api/status/backend 200 且形状/命中事实与函数一致。"""
    monkeypatch.setattr(
        status_backend_module,
        "probe_uhd_devices",
        lambda: _probe([_device()], available=True),
    )
    with _make_client(tmp_path) as client:
        resp = client.get("/api/status/backend")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == RESULT_KEYS
    assert body["backend"] == "b210" and body["available"] is True
    assert body["devices"][0]["serial"] == "MOCKB210"


@needs_fastapi
def test_status_backend_endpoint_no_device_unavailable(monkeypatch, tmp_path):
    """⑧ TestClient：无设备→200 unavailable（不是 500/假绿）。"""
    monkeypatch.setattr(
        status_backend_module, "probe_uhd_devices", lambda: _probe([], available=False)
    )
    with _make_client(tmp_path) as client:
        resp = client.get("/api/status/backend")
    assert resp.status_code == 200
    assert resp.json()["available"] is False
    assert resp.json()["status"] == "unavailable"
