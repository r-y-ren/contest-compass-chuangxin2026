"""get_status_dut_links 单测：串口只读枚举、无设备 unavailable、场景绑定缺失提示、按需听窗识别与并发保护。"""
from __future__ import annotations

import importlib

import pytest

dut_mod = importlib.import_module("src.get_status_dut_links.get_status_dut_links")
from src.get_status_dut_links.get_status_dut_links import (
    PROBE_SOURCE_ACTIVE,
    PROBE_SOURCE_ENUM,
    clear_probe_cache,
    get_status_dut_links,
)

try:
    from fastapi.testclient import TestClient
    from src.serve_console.create_console_app import create_console_app

    _HAS_FASTAPI = True
except ImportError:
    _HAS_FASTAPI = False

needs_fastapi = pytest.mark.skipif(not _HAS_FASTAPI, reason="环境缺 fastapi/httpx")


@pytest.fixture(autouse=True)
def _reset_cache():
    clear_probe_cache()
    yield
    clear_probe_cache()


def test_dut_links_no_devices_is_unavailable(monkeypatch, tmp_path):
    monkeypatch.setattr(dut_mod, "_enumerate_serial_devices", lambda: [])
    res = get_status_dut_links(report_root=str(tmp_path), scenario_dir=str(tmp_path))
    assert res["available"] is False
    assert res["status"] == "unavailable"
    assert res["connected_count"] == 0
    assert res["ports"] == []
    assert "未检测到" in res["note"]


def test_dut_links_enum_with_scenario_binding_and_missing_port(monkeypatch, tmp_path):
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    (sdir / "showcase_nrf24_full.yaml").write_text(
        "dut:\n  source: nrf24\n  serial_config:\n    port: /dev/ttyUSB1\n",
        encoding="utf-8",
    )
    (sdir / "other.yaml").write_text(
        "dut:\n  source: esp32\n  serial_config:\n    port: /dev/ttyUSB9\n",
        encoding="utf-8",
    )
    fake_devs = [
        {
            "port": "/dev/ttyUSB1",
            "usb_label": "CP2102 USB to UART Bridge",
            "serial_number": "0001",
            "location": "7-1",
            "hwid": "USB VID:PID=10C4:EA60",
            "by_id": "usb-Silicon_Labs_CP2102-if00-port0",
            "rw_access": True,
        }
    ]
    monkeypatch.setattr(dut_mod, "_enumerate_serial_devices", lambda: list(fake_devs))
    res = get_status_dut_links(report_root=str(tmp_path), scenario_dir=str(sdir), identify=False)
    assert res["available"] is True
    assert res["status"] == "available"
    assert res["source"] == PROBE_SOURCE_ENUM
    assert res["connected_count"] == 1
    assert res["ports"][0]["link"] == "unprobed"
    assert "showcase_nrf24_full(nrf24)" in res["ports"][0]["configured_for"]
    assert len(res["missing_configured_ports"]) == 1
    assert res["missing_configured_ports"][0]["port"] == "/dev/ttyUSB9"


def test_dut_links_identify_calls_probe_and_respects_busy(monkeypatch, tmp_path):
    fake_devs = [
        {
            "port": "/dev/ttyUSB0",
            "usb_label": "CP2102",
            "serial_number": "0001",
            "location": "5-1",
            "hwid": "H1",
            "by_id": None,
            "rw_access": True,
        },
        {
            "port": "/dev/ttyUSB1",
            "usb_label": "CP2102",
            "serial_number": "0001",
            "location": "7-1",
            "hwid": "H2",
            "by_id": None,
            "rw_access": True,
        },
    ]
    monkeypatch.setattr(dut_mod, "_enumerate_serial_devices", lambda: list(fake_devs))

    called: list = []

    def fake_probe(ports=None, source="serial", **kwargs):
        called.append((list(ports), source))
        return [
            {"port": "/dev/ttyUSB0", "link": "unknown", "reason": "no_frames", "evidence": []},
            {"port": "/dev/ttyUSB1", "link": "nrf24", "reason": "frame_match", "evidence": ["NRF,1,25,0"]},
        ]

    import src.probe_serial_ports.probe_serial_ports as probe_pkg

    monkeypatch.setattr(probe_pkg, "probe_serial_ports", fake_probe)

    # 忙碌时跳过主动听窗
    busy_res = get_status_dut_links(identify=True, busy=True)
    assert called == []
    assert "跳过听窗" in busy_res["note"]

    # 空闲时主动听窗判属并缓存
    ok_res = get_status_dut_links(identify=True, busy=False)
    assert len(called) == 1
    assert ok_res["source"] == PROBE_SOURCE_ACTIVE
    assert ok_res["identified_links"] == ["nrf24"]
    usb1 = next(p for p in ok_res["ports"] if p["port"] == "/dev/ttyUSB1")
    assert usb1["link"] == "nrf24"
    assert usb1["evidence_preview"] == "NRF,1,25,0"

    # 后续非 identify 加载沿用缓存结果，不再重复开串口
    cached = get_status_dut_links(identify=False)
    assert len(called) == 1
    assert cached["identified_links"] == ["nrf24"]


@needs_fastapi
def test_endpoint_status_dut_links_contract(monkeypatch, tmp_path):
    monkeypatch.setattr(dut_mod, "_enumerate_serial_devices", lambda: [])
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    rroot = tmp_path / "reports"
    rroot.mkdir()
    app = create_console_app(
        {
            "runner": lambda scenario: {},
            "stop_flag": {"flag": False},
            "scenario_dir": str(sdir),
            "report_root": str(rroot),
            "static_pages": {},
        }
    )
    with TestClient(app) as client:
        resp = client.get("/api/status/dut-links")
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is False
    assert body["status"] == "unavailable"
    assert "ports" in body
