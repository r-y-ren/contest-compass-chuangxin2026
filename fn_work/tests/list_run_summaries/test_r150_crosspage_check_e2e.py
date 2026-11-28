"""R150 e2e（域三十四 B83）：表格勾选跨页保留——真 chromium 实走。

判据：①第一页勾选 1 条→翻页再翻回，勾选仍在（持久集恢复）；②状态行披露
"已勾选 1 条（跨页保留）"；③勾选两条（跨页）→对比区消费 checked 集正常
（POST /api/runs/compare 发起——对比按钮点击后状态行变化即消费面在位）。"""
import json
import socket
import threading
import time

import pytest

try:
    from playwright.sync_api import sync_playwright

    _HAS_PLAYWRIGHT = True
except ImportError:  # pragma: no cover
    _HAS_PLAYWRIGHT = False

try:
    import uvicorn

    from src.serve_console.serve_console import serve_console

    _HAS_SERVER = True
except ImportError:  # pragma: no cover
    _HAS_SERVER = False

needs_e2e = pytest.mark.skipif(
    not (_HAS_PLAYWRIGHT and _HAS_SERVER),
    reason="环境缺 playwright/uvicorn/fastapi——e2e 不可用",
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def runs_server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("r150_e2e")
    sdir = tmp / "scenarios"
    sdir.mkdir()
    root = tmp / "runs"
    root.mkdir()
    for i in range(25):  # 两页
        run = root / f"20261107-{1000 + i}"
        run.mkdir()
        (run / "result.json").write_text(
            json.dumps({"status": "done", "backend": "SimBackend", "started_at": 1700000000.0 + i}),
            encoding="utf-8",
        )
        (run / "report.md").write_text("# r\n", encoding="utf-8")
    result = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(root),
            "port": 18130,
            "host": "127.0.0.1",
            "dry_run": True,
            "runner": lambda scenario: {"status": "completed"},
            "stop_flag": {"flag": False},
        }
    )
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(result["app"], host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True, name="r150-e2e")
    thread.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not server.started:
        time.sleep(0.02)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=2)
        pytest.fail("uvicorn 未能在 10s 内启动")
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@needs_e2e
def test_checkbox_retained_across_pages(runs_server):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(runs_server + "/pages/reports", wait_until="load")
        page.wait_for_selector("#run-list tbody tr")
        page.locator("#run-list tbody tr").first.locator(
            "input.run-select"
        ).check()  # 第一页勾 1 条
        page.wait_for_function(
            "document.querySelector('#rla-status').textContent.includes('已勾选 1 条')"
        )
        page.click("#rla-next")  # 翻页
        page.wait_for_function(
            "document.querySelectorAll('#run-list tbody tr').length === 5"
        )
        page.click("#rla-prev")  # 翻回
        page.wait_for_function(
            "document.querySelectorAll('#run-list tbody tr').length === 20"
        )
        assert page.locator("#run-list tbody tr").first.locator(
            "input.run-select"
        ).is_checked()  # ①勾选仍在
        # ③对比区消费面：点击对比按钮（勾选集→POST /api/runs/compare）
        # ③对比消费面（B83 批间门 F1/F2 修复后口径）：跨页双勾（页1 两条+
        # 页2 一条）→停在页 2 点对比——**抓 POST 体断言 3 条全在**（旧断言
        # 恒真已被对抗实锤：初始文案本含"对比"字样零点击即绿）。
        page.locator("#run-list tbody tr").nth(1).locator(
            "input.run-select"
        ).check()  # 页 1 第二条
        page.click("#rla-next")
        page.wait_for_function(
            "document.querySelectorAll('#run-list tbody tr').length === 5"
        )
        page.locator("#run-list tbody tr").first.locator(
            "input.run-select"
        ).check()  # 页 2 第一条
        with page.expect_request(lambda r: "/api/runs/compare" in r.url) as req_info:
            page.click("#cmp-run")
        body = req_info.value.post_data
        assert body is not None and body.count("2026110") == 3, body  # 3 条全消费
        browser.close()


@needs_e2e
def test_timezone_selector_switches_display_and_keeps_selection(runs_server):
    """报告列表时区选择器：默认北京时间 UTC+8，切换 UTC/东京/美东即时刷新时间且保留勾选与 localStorage。"""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(runs_server + "/pages/reports", wait_until="load")
        page.wait_for_selector("#run-list tbody tr")
        assert page.locator("#rla-tz").input_value() == "Asia/Shanghai"
        page.locator("#run-list tbody tr").first.locator("input.run-select").check()
        bj_cell = page.locator("#run-list tbody tr").first.locator("td").nth(1).text_content()
        assert bj_cell and bj_cell.endswith("UTC+8") and "06:13:44" in bj_cell, bj_cell

        page.select_option("#rla-tz", "UTC")
        utc_cell = page.locator("#run-list tbody tr").first.locator("td").nth(1).text_content()
        assert utc_cell and utc_cell.endswith("UTC") and "22:13:44" in utc_cell, utc_cell
        assert page.locator("#run-list tbody tr").first.locator("input.run-select").is_checked()

        page.select_option("#rla-tz", "America/New_York")
        et_cell = page.locator("#run-list tbody tr").first.locator("td").nth(1).text_content()
        assert et_cell and et_cell.endswith("ET"), et_cell
        assert page.evaluate("window.localStorage.getItem('rf_console_tz')") == "America/New_York"
        browser.close()
