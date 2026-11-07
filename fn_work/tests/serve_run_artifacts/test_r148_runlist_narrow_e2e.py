"""R148 e2e（域三十四 B83）：报告页运行清单收窄——真 chromium 实走。

判据：①无搜索时清单≤20 项+总数行（共 25 条/最近 20）；②搜索子串命中集
渲染（共 1 条）；③点链接带 ?run= 正常加载报告主路径（既有流程零回归）。"""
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
def reports_server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("r148_e2e")
    sdir = tmp / "scenarios"
    sdir.mkdir()
    root = tmp / "runs"
    root.mkdir()
    for i in range(25):
        run = root / f"20261107-{1000 + i}"
        run.mkdir()
        (run / "report.md").write_text("# 报告\n正文。", encoding="utf-8")
    result = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(root),
            "port": 18128,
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
    thread = threading.Thread(target=server.run, daemon=True, name="r148-e2e")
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
def test_runlist_narrow_and_report_link(reports_server):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(reports_server + "/pages/reports", wait_until="load")
        # R148 终态=run_list_area 表格前端分页（快速通道勘正后 li 断言废止）
        page.wait_for_selector("#run-list tbody tr")
        assert page.locator("#run-list tbody tr").count() == 20  # ①默认每页 20
        assert page.locator("#rla-next").is_enabled()  # 还有第二页
        page.click("#rla-next")  # ②翻页→5 行
        page.wait_for_function(
            "document.querySelectorAll('#run-list tbody tr').length === 5"
        )
        assert "共 25 条" in page.locator("#rla-range").inner_text()
        page.fill("input[aria-label='搜索运行']", "1012")  # ③搜索收窄
        page.wait_for_function(
            "document.querySelectorAll('#run-list tbody tr').length === 1"
        )
        # ④点"查看报告"链接加载报告主路径（既有流程零回归）
        page.click("#run-list tbody tr a.view-report-link")
        page.wait_for_selector("#report-view #report-html", timeout=10000)
        assert "报告" in page.locator("#report-html").inner_text()
        browser.close()
