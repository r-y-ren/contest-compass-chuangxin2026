"""跨页跳转返回运行页恢复最近一次运行三路曲线与状态的单测与端到端测试。"""
from __future__ import annotations

import json
import socket
import threading
import time

import pytest

from src.stream_realtime_console.load_latest_realtime import get_latest_realtime_snapshot

try:
    from fastapi.testclient import TestClient
    from src.serve_console.serve_console import serve_console

    _HAS_FASTAPI = True
except ImportError:
    _HAS_FASTAPI = False

try:
    import uvicorn
    from playwright.sync_api import sync_playwright

    _HAS_E2E = True
except ImportError:
    _HAS_E2E = False

needs_fastapi = pytest.mark.skipif(not _HAS_FASTAPI, reason="环境缺 fastapi")
needs_e2e = pytest.mark.skipif(not (_HAS_FASTAPI and _HAS_E2E), reason="环境缺 playwright/uvicorn")


def test_snapshot_empty_report_root(tmp_path):
    res = get_latest_realtime_snapshot(str(tmp_path))
    assert res["has_run"] is False
    assert res["frames"] == []
    assert res["run"] is None


def test_snapshot_reads_latest_disk_run_and_hub_fallback(tmp_path):
    rdir = tmp_path / "20261128-120000"
    rdir.mkdir()
    (rdir / "kpi.csv").write_text(
        "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note,sent_delta,lost_delta,err_delta,exposed\n"
        "1000,nrf24,nrf24,0.0,0.0,,5,,25,0,,1\n"
        "2000,nrf24,nrf24,0.2,0.2,,120,,20,4,,1\n",
        encoding="utf-8",
    )
    (rdir / "monitor.csv").write_text(
        "timestamp_ms,freq_mhz,power_db,confidence,subscan_segment,subscan_center_mhz\n"
        "1000,2475.5,-80.0,ok,,\n"
        "1000,2476.0,-52.0,ok,,\n",
        encoding="utf-8",
    )
    (rdir / "events.jsonl").write_text(
        json.dumps({"type": "protocol_start", "ts": 900}) + "\n"
        + json.dumps({"type": "failure_level", "step": 1, "ts_ms": 2000}) + "\n",
        encoding="utf-8",
    )
    (rdir / "result.json").write_text(
        json.dumps({"status": "completed", "backend": "B210Backend", "clock_ref": "software"}),
        encoding="utf-8",
    )

    out = get_latest_realtime_snapshot(str(tmp_path))
    assert out["has_run"] is True
    assert out["dir_id"] == "20261128-120000"
    kinds = {f["type"] for f in out["frames"]}
    assert kinds == {"kpi", "spectrum", "event"}
    assert out["run"]["status"] == "done"
    assert out["run"]["backend"] == "B210Backend"


def test_snapshot_sorts_kpi_and_decimates_spectrum_uniformly(tmp_path):
    rdir = tmp_path / "20261128-130000"
    rdir.mkdir()
    # 模拟 post-ladder 行在前、judge_sink 阶梯行在后的乱序 kpi.csv
    (rdir / "kpi.csv").write_text(
        "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note\n"
        "5000,nrf24,nrf24,0.0,0.0,,1,\n"
        "1000,nrf24,nrf24,0.0,0.0,,1,\n"
        "3000,nrf24,nrf24,0.2,0.2,,5,\n",
        encoding="utf-8",
    )
    # 600 个时间块的 monitor.csv（> _MAX_SPECTRUM_ROWS=512）：应均匀覆盖首末全时段抽样至 512 帧
    mon_rows = ["timestamp_ms,freq_mhz,power_db,confidence"]
    for i in range(600):
        ts = 1000 + i * 100
        mon_rows.append(f"{ts},2475.5,-90.0,ok")
        mon_rows.append(f"{ts},2476.0,{-60.0 + i * 0.2:.2f},ok")
    (rdir / "monitor.csv").write_text("\n".join(mon_rows) + "\n", encoding="utf-8")

    out = get_latest_realtime_snapshot(str(tmp_path))
    kpis = [f for f in out["frames"] if f["type"] == "kpi"]
    specs = [f for f in out["frames"] if f["type"] == "spectrum"]
    assert [f["ts_ms"] for f in kpis] == [1000.0, 3000.0, 5000.0]
    assert len(specs) == 512
    assert specs[0]["ts_ms"] == 1000.0
    assert specs[-1]["ts_ms"] == 1000.0 + 599 * 100


@needs_fastapi
def test_endpoint_realtime_latest_empty(tmp_path):
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    rdir = tmp_path / "reports"
    rdir.mkdir()
    srv = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(rdir),
            "port": 18129,
            "host": "127.0.0.1",
            "dry_run": True,
            "stop_flag": {"flag": False},
        }
    )
    with TestClient(srv["app"]) as client:
        resp = client.get("/api/realtime/latest")
    assert resp.status_code == 200
    assert resp.json()["has_run"] is False


@needs_e2e
def test_index_page_preserves_charts_and_result_across_navigation(tmp_path):
    """运行场景→跳转至其他页（/pages/overview）→再返回 /pages/index：上次运行结果、KPI 速览与三路图区自动恢复不清空。"""
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    (sdir / "gb_fast.yaml").write_text(
        "style: tone\nfs: 1.0e6\nfreq_hz: 2.4e9\npower_dbm: -10\nduration_s: 0.005\n"
        "backend: sim\nscenario_type: gb42590\njudge_min_samples: 2\ndwell_s: 0.0\n"
        "baseline_samples: 10\nrecord: false\nbands:\n  - [2400.0, 2483.5]\n"
        "shielded_box: true\ndut_scope: self_built\n",
        encoding="utf-8",
    )
    rdir = tmp_path / "reports"
    rdir.mkdir()

    res = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(rdir),
            "port": 18130,
            "host": "127.0.0.1",
            "dry_run": True,
            "stop_flag": {"flag": False},
        }
    )
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    server = uvicorn.Server(uvicorn.Config(res["app"], host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(50):
        if getattr(server, "started", False):
            break
        time.sleep(0.05)

    base = f"http://127.0.0.1:{port}"
    errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console",
                lambda m: errors.append(m.text)
                if m.type == "error" and not m.text.startswith("Failed to load resource")
                else None,
            )

            # 1. 打开运行页并点击启动按钮跑完一个场景
            page.goto(f"{base}/pages/index", wait_until="load", timeout=10_000)
            page.wait_for_selector("#scenario-grid button:has-text('启动运行')", timeout=10_000)
            page.click("#scenario-grid button:has-text('启动运行')")
            page.wait_for_function("() => !!document.getElementById('run-result')", timeout=30_000)
            page.wait_for_function("() => window.__TSCHARTS_STATS__ && window.__TSCHARTS_STATS__.kpi > 0", timeout=20_000)
            first_result = page.locator("#run-result").inner_text()
            assert "status=completed" in first_result

            # 2. 跳转到总览页（模拟用户点击导航跳走）
            page.click("a[href='/pages/overview']")
            page.wait_for_url("**/pages/overview", timeout=10_000)

            # 3. 跳转回运行页（模拟点回“运行”）
            page.click("a[href='/pages/index']")
            page.wait_for_url("**/pages/index", timeout=10_000)
            page.wait_for_function("() => !!document.getElementById('run-result')", timeout=10_000)
            page.wait_for_function(
                "() => { const el = document.getElementById('tscharts-run-tag'); return el && !el.hidden && el.textContent.includes('已保留上次运行结果'); }",
                timeout=10_000,
            )
            restored_result = page.locator("#run-result").inner_text()
            assert "status=completed" in restored_result
            kpi_count = page.evaluate("() => window.__CONSOLE_APP__.kpiSeries.length")
            assert kpi_count > 0
            browser.close()
    finally:
        server.should_exit = True
        th.join(timeout=5)
    assert errors == []
