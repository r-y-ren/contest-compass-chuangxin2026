"""overview_page_e2e：R104 总览页四块真实数据 Playwright 端到端
（用例名统一 ``test_overview_page_e2e_`` 前缀——pytest -k "overview" 发现本族）。

载体：uvicorn 线程内起 serve_console dry_run 装配的真 app（缺省七页产出，即
overview 页真实注入路径）；chromium 单实例复用。播种两轮运行 + 临时清单文件，
断言四块非空、清单/近期运行/时钟数字与 API 响应一致、多 run 取最近并注明；
无运行记录时后端/时钟显示 unavailable。后端探测以 monkeypatch 固定为无设备
（确定性 + 不依赖现场 UHD 工具；真实探测路径由 tests/get_status_backend 覆盖）。
"""
from __future__ import annotations

import json
import shutil
import socket
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

try:
    from playwright.sync_api import sync_playwright

    _HAS_PLAYWRIGHT = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_PLAYWRIGHT = False

try:  # uvicorn+fastapi 同源依赖——任一缺失即整族 skip
    import uvicorn

    from src.serve_console.serve_console import serve_console

    _HAS_SERVER = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_SERVER = False

needs_e2e = pytest.mark.skipif(
    not (_HAS_PLAYWRIGHT and _HAS_SERVER),
    reason="环境缺 playwright/uvicorn/fastapi——e2e 不可用",
)

_LEDGER_TEXT = """# 总览 e2e 清单
| 编号 | 功能 | 状态 | 备注 |
| --- | --- | --- | --- |
| A1 | 已完成一 | ✅ 10-20 fn(done_one) | r1 |
| A2 | 已完成二 | ✅ 10-20 fn(done_two) | r2 |
| A3 | 未完成 | 待开 | r3 |
| A4 | 未完成 | 待开 | r4 |
"""

_BODY_IDS = (
    "ov-backend-body",
    "ov-clock-body",
    "ov-ledger-body",
    "ov-recent-runs-body",
)

_WAIT_LOADED_JS = """() => {
  return ["ov-backend-body", "ov-clock-body", "ov-ledger-body", "ov-recent-runs-body"]
    .every(function (id) {
      var el = document.getElementById(id);
      return el && el.textContent.indexOf('载入中') < 0;
    });
}"""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _seed_run(
    root: Path,
    run_id: str,
    started_at: float,
    clock_ref: str,
    scenario_name: str,
    failure_levels: list,
) -> None:
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": "done",
        "started_at": started_at,
        "backend": "SimBackend",
        "clock_ref": clock_ref,
        "scenario_result": {
            "status": "completed",
            "result": {"failure_levels": failure_levels},
        },
    }
    (run_dir / "result.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    (run_dir / "scenario.yaml").write_text(
        f"name: {scenario_name}\nstyle: tone\n", encoding="utf-8"
    )


def _seed_two_runs(root: Path) -> None:
    _seed_run(
        root,
        "20260101-000001",
        100.0,
        "software",
        "旧场景",
        [],
    )
    _seed_run(
        root,
        "20260102-000002",
        200.0,
        "gpsdo",
        "新场景",
        [{"style": "tone", "failure_level_db": -7.0}],
    )


def _clear_runs(root: Path) -> None:
    for child in root.iterdir():
        if child.is_dir():
            shutil.rmtree(child)


@pytest.fixture(scope="module")
def overview_server(tmp_path_factory):
    """真服务：缺省七页装配（overview 注入 run-overview 区块）；清单 path 与
    后端探测在模块生命周期内替换为确定性桩（探针不碰真机、清单数字可预期）。"""
    tmp = tmp_path_factory.mktemp("overview_page_e2e")
    sdir = tmp / "scenarios"
    sdir.mkdir()
    rroot = tmp / "reports"
    rroot.mkdir()
    ledger = tmp / "ledger.md"
    ledger.write_text(_LEDGER_TEXT, encoding="utf-8")

    no_device = {
        "devices": [],
        "raw": "",
        "available": False,
        "error": "binary_missing",
    }
    ledger_patcher = patch(
        "src.serve_console.create_console_app.DEFAULT_LEDGER_PATH", str(ledger)
    )
    probe_patcher = patch(
        "src.get_status_backend.get_status_backend.probe_uhd_devices",
        lambda: dict(no_device),
    )
    ledger_patcher.start()
    probe_patcher.start()
    server = None
    thread = None
    try:
        result = serve_console(
            {
                "scenario_dir": str(sdir),
                "report_root": str(rroot),
                "port": 18123,
                "host": "127.0.0.1",
                "dry_run": True,
                "runner": lambda scenario: {"echo": scenario},
                "stop_flag": {"flag": False},
            }
        )
        port = _free_port()
        server = uvicorn.Server(
            uvicorn.Config(
                result["app"], host="127.0.0.1", port=port, log_level="warning"
            )
        )
        thread = threading.Thread(
            target=server.run, daemon=True, name="overview-e2e-server"
        )
        thread.start()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not server.started:
            time.sleep(0.02)
        if not server.started:
            pytest.fail("uvicorn 未能在 10s 内启动（e2e 前置失败）")
        yield {
            "base": f"http://127.0.0.1:{port}",
            "report_root": rroot,
            "ledger": ledger,
        }
    finally:
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout=5)
        ledger_patcher.stop()
        probe_patcher.stop()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        instance = p.chromium.launch(args=["--no-sandbox"])
        yield instance
        instance.close()


def _open_page(browser, base: str):
    """新 context/page：记 console error 与非本源请求（零外链账本）。"""
    context = browser.new_context()
    page = context.new_page()
    errors: list = []
    requests: list = []
    page.on(
        "console",
        lambda msg: errors.append(msg.text) if msg.type == "error" else None,
    )
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    page.on("request", lambda req: requests.append(req.url))
    return context, page, errors, requests


@needs_e2e
def test_overview_page_e2e_four_blocks_match_api(overview_server, browser):
    """① 播种两轮：四块非空；清单/最近运行/时钟数字与 API 一致；多 run 取最近并注明。"""
    root = overview_server["report_root"]
    _clear_runs(root)
    _seed_two_runs(root)
    context, page, errors, requests = _open_page(browser, overview_server["base"])
    try:
        resp = page.goto(
            overview_server["base"] + "/pages/overview",
            wait_until="load",
            timeout=10_000,
        )
        assert resp is not None and resp.status == 200
        page.wait_for_function(_WAIT_LOADED_JS, timeout=10_000)
        for body_id in _BODY_IDS:
            assert page.locator(f"#{body_id}").inner_text().strip(), body_id

        # 后端：无设备→不可用（不假绿）
        backend_text = page.locator("#ov-backend-body").inner_text()
        assert "不可用" in backend_text and "unavailable" in backend_text
        assert "sim" in backend_text

        # 时钟：取最近一轮（新 run 的 gpsdo，不是旧 run 的 software）
        clock_text = page.locator("#ov-clock-body").inner_text()
        clock_api = page.evaluate("() => fetch('/api/status/clock').then(r => r.json())")
        assert clock_api["clock_ref"] == "gpsdo"
        assert clock_api["run_id"] == "20260102-000002"
        assert clock_api["source"] == "最近运行"
        assert "gpsdo" in clock_text
        assert "最近运行" in clock_text
        assert "20260102-000002" in clock_text
        assert "非实时" in clock_text

        # 清单：done/total 与 /api/ledger 响应一致（不另算）
        ledger_api = page.evaluate("() => fetch('/api/ledger').then(r => r.json())")
        assert ledger_api["done"] == 2 and ledger_api["total"] == 4
        ledger_text = page.locator("#ov-ledger-body").inner_text()
        assert "2" in ledger_text and "4" in ledger_text
        assert f"done {ledger_api['done']} / total {ledger_api['total']}" in ledger_text

        # 近期运行：取 API 首行（最近一轮），注明总轮数，状态/失效与 API 一致
        summaries_api = page.evaluate(
            "() => fetch('/api/runs/summaries').then(r => r.json())"
        )
        assert summaries_api["count"] == 2
        latest = summaries_api["summaries"][0]
        assert latest["run_id"] == "20260102-000002"
        assert latest["status"] == "completed"
        recent_text = page.locator("#ov-recent-runs-body").inner_text()
        assert "20260102-000002" in recent_text
        assert "共 2 轮" in recent_text
        assert "completed" in recent_text
        assert "新场景" in recent_text
        assert "-7" in recent_text
        assert "旧场景" not in recent_text  # 多 run 不聚合，只显示最近一轮

        # 零外链 + 无 console error
        external = [
            url
            for url in requests
            if not url.startswith(overview_server["base"])
            and not url.startswith("data:")
        ]
        assert external == []
        assert errors == []
    finally:
        context.close()


@needs_e2e
def test_overview_page_e2e_no_record_backend_clock_unavailable(
    overview_server, browser
):
    """② 无运行记录+无设备：后端/时钟都显示 unavailable；清单仍出数字、近期运行空态。"""
    root = overview_server["report_root"]
    _clear_runs(root)
    context, page, errors, requests = _open_page(browser, overview_server["base"])
    try:
        resp = page.goto(
            overview_server["base"] + "/pages/overview",
            wait_until="load",
            timeout=10_000,
        )
        assert resp is not None and resp.status == 200
        page.wait_for_function(_WAIT_LOADED_JS, timeout=10_000)

        backend_text = page.locator("#ov-backend-body").inner_text()
        assert "不可用" in backend_text and "unavailable" in backend_text
        clock_text = page.locator("#ov-clock-body").inner_text()
        assert "不可用" in clock_text and "unavailable" in clock_text
        assert "未记录" in clock_text
        assert "无运行记录" in clock_text or "未记录时钟参考" in clock_text

        ledger_text = page.locator("#ov-ledger-body").inner_text()
        assert "done 2 / total 4" in ledger_text
        recent_text = page.locator("#ov-recent-runs-body").inner_text()
        assert "无记录（0 轮）" in recent_text
        assert errors == []
        assert [u for u in requests if not u.startswith(overview_server["base"])] == []
    finally:
        context.close()


@needs_e2e
def test_overview_page_e2e_single_block_failure_isolated(overview_server, browser):
    """③ 单块端点 500：仅后端块显示错误，其余三块照常填充（单块失败不牵连）。"""
    root = overview_server["report_root"]
    _clear_runs(root)
    _seed_two_runs(root)
    context, page, errors, requests = _open_page(browser, overview_server["base"])
    try:
        page.route(
            "**/api/status/backend",
            lambda route: route.fulfill(
                status=500,
                content_type="application/json",
                body='{"detail": "probe boom"}',
            ),
        )
        resp = page.goto(
            overview_server["base"] + "/pages/overview",
            wait_until="load",
            timeout=10_000,
        )
        assert resp is not None and resp.status == 200
        page.wait_for_function(_WAIT_LOADED_JS, timeout=10_000)

        backend_text = page.locator("#ov-backend-body").inner_text()
        assert "不可用" in backend_text and "HTTP 500" in backend_text
        assert "gpsdo" in page.locator("#ov-clock-body").inner_text()
        assert "done 2 / total 4" in page.locator("#ov-ledger-body").inner_text()
        assert "20260102-000002" in page.locator(
            "#ov-recent-runs-body"
        ).inner_text()
        # 500 是故意注入的 HTTP 资源失败（浏览器会记一条 Failed to load
        # resource 控制台日志）；除此之外不得有 JS/pageerror——本块 catch 已消费。
        assert [
            item for item in errors if not item.startswith("Failed to load resource")
        ] == []
        external = [
            url
            for url in requests
            if not url.startswith(overview_server["base"])
            and not url.startswith("data:")
        ]
        assert external == []
    finally:
        context.close()
