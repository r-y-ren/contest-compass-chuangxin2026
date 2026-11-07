"""R147 e2e（域三十四 B83）：运行页分页+搜索框——真 chromium 实走。

判据：①加载默认 runs≤20+翻页控件在位（首页上一页禁用）；②下一页点击后
列表变化且范围文案联动（25 条→第二页 5 条）；③搜索框输入子串收窄+总数联动；
④清空恢复全量。服务夹具沿 cards_refresh e2e 同款（uvicorn 线程+随机端口）。"""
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
    tmp = tmp_path_factory.mktemp("r147_e2e")
    sdir = tmp / "scenarios"
    sdir.mkdir()
    root = tmp / "runs"
    root.mkdir()
    for i in range(25):  # 25 目录→两页（20+5）
        (root / f"20261107-{1000 + i}").mkdir()
    result = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(root),
            "port": 18127,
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
    thread = threading.Thread(target=server.run, daemon=True, name="r147-e2e")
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
def test_runs_page_pagination_and_search(runs_server):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(runs_server + "/pages/index", wait_until="load", timeout=10000)
        page.wait_for_selector("#report-center li")
        assert page.locator("#report-center li").count() == 20  # ①默认每页 20
        assert page.locator(".runs-pager button").first.is_disabled()  # 首页禁用
        assert "共 25 条" in page.locator(".runs-pager span").inner_text()
        page.locator(".runs-pager button").nth(1).click()  # ②下一页
        page.wait_for_function(
            "document.querySelector('.runs-pager span').textContent.includes('21–25')"
        )
        assert page.locator("#report-center li").count() == 5
        page.fill("input[aria-label='搜索运行编号']", "1002")  # ③搜索收窄
        page.wait_for_function(
            "document.querySelector('.runs-pager span').textContent.includes('共 1 条')"
        )
        assert page.locator("#report-center li").count() == 1
        page.fill("input[aria-label='搜索运行编号']", "")  # ④清空恢复
        page.wait_for_function(
            "document.querySelector('.runs-pager span').textContent.includes('共 25 条')"
        )
        assert page.locator("#report-center li").count() == 20
        browser.close()
