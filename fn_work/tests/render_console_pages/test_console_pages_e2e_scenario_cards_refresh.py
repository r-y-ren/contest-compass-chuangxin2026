"""console_pages_e2e 场景卡刷新族（R110）：playwright+chromium 端到端。

用例名统一 ``test_console_pages_e2e_scenario_cards_refresh_`` 前缀——
``pytest -k console_pages_e2e`` 整体发现本族（R110 验收继承命令）。

验收链路（serve_console dry_run 缺省装配：运行页+编辑器同页，真实装配路径）：
- 初始空场景目录→运行页空态可见；
- 编辑器提交缺安全声明→400（失败不派发 scenarios-updated）；
- 补全声明保存成功→编辑器派发事件→运行页去抖后 fetch('/api/scenarios')
  出现新卡、空态隐藏；新卡「启动运行」可直接提交（runner 捕获场景名）；
- 全程 WS 连接计数不增、已推送的 KPI 曲线帧保留、页面哨兵仍在（不整页
  reload/不重建 Vue）；
- 删除目标→卡片消失、空态恢复；再次新建→卡片重现（空态两向）。

环境缺 playwright/uvicorn/fastapi 时整族 skip。
"""
import socket
import threading
import time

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


def _free_port() -> int:
    """取一个当前空闲的本地端口（bind(0) 后立即释放）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def cards_server(tmp_path_factory):
    """真服务（uvicorn 线程，随机端口）：**空** scenario_dir（空态起点）+
    runner 捕获提交场景名（新卡可启动的实证）。"""
    tmp_path = tmp_path_factory.mktemp("scenario_cards_refresh_e2e")
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    rroot = tmp_path / "reports"
    rroot.mkdir()
    captured: list[dict] = []
    result = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(rroot),
            "port": 18126,  # dry_run 不真占用，仅形状合法
            "host": "127.0.0.1",
            "dry_run": True,
            "runner": lambda scenario: captured.append(scenario)
            or {"status": "completed", "exit_code": 0, "run_dir": None},
            "stop_flag": {"flag": False},
        }
    )
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(result["app"], host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True, name="cards-refresh-e2e")
    thread.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not server.started:
        time.sleep(0.02)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=2)
        pytest.fail("uvicorn 未能在 10s 内启动（e2e 前置失败）")
    yield {"base": f"http://127.0.0.1:{port}", "captured": captured}
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module")
def browser():
    """chromium 单实例（模块级复用）。"""
    with sync_playwright() as p:
        instance = p.chromium.launch(args=["--no-sandbox"])
        yield instance
        instance.close()


def _wait_captured(captured: list, name: str, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(item.get("name") == name for item in captured):
            return
        time.sleep(0.05)
    raise AssertionError(f"runner 未在 {timeout}s 内捕获场景 {name!r}: {captured!r}")


@needs_e2e
def test_console_pages_e2e_scenario_cards_refresh_full_flow(cards_server, browser):
    """R110 主链路：空态→保存出新卡可启动→删除卡消失回空态→再建重现；
    期间 WS/曲线/页面哨兵原样保留（不 reload）。"""
    page = browser.new_page()
    errors: list = []

    def _on_console(msg):
        if msg.type == "error" and not msg.text.startswith("Failed to load resource"):
            errors.append(msg.text)

    page.on("console", _on_console)
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    base = cards_server["base"]
    captured = cards_server["captured"]
    try:
        page.goto(f"{base}/pages/index", wait_until="load", timeout=10_000)
        page.wait_for_function("() => !!window.__CONSOLE_APP__", timeout=5_000)
        page.wait_for_function(
            "() => (window.__CONSOLE_WS_CONNECTS__ || 0) >= 1", timeout=5_000
        )
        # 初始空目录：运行页空态可见、0 卡
        page.locator("#empty-state").wait_for(state="visible", timeout=5_000)
        assert page.locator("#scenario-grid .card").count() == 0

        # 页面哨兵/KPI 曲线帧：后续断言刷新路径不整页 reload、不重建 Vue
        page.evaluate("window.__R110_SENTINEL__ = 'alive'")
        page.evaluate("window.__R110_EVENTS__ = 0")
        page.evaluate(
            "window.addEventListener('scenarios-updated', "
            "() => { window.__R110_EVENTS__ += 1; })"
        )
        page.evaluate("window.__CONSOLE_APP__.onKpiFrame({value: 0.5})")
        connects_before = page.evaluate("window.__CONSOLE_WS_CONNECTS__")
        series_before = page.evaluate("window.__CONSOLE_APP__.kpiSeries.length")
        assert series_before >= 1

        # ---- 失败路径：缺安全声明→400，不派发 scenarios-updated ----
        page.fill("#editor-name", "r110_bad")
        page.click("#editor-btn-form-save")
        page.wait_for_selector("#editor-errors li", timeout=5_000)
        assert page.evaluate("window.__R110_EVENTS__") == 0
        assert page.locator("#scenario-grid .card").count() == 0

        # ---- 成功保存：新卡出现在运行页，空态隐藏 ----
        page.fill("#editor-name", "r110_new")
        page.check("#editor-f-shield")
        page.check("#editor-f-dut")
        page.click("#editor-btn-form-save")
        page.wait_for_selector("#editor-status.ok", timeout=5_000)
        page.wait_for_function(
            "() => window.__R110_EVENTS__ >= 1", timeout=5_000
        )
        page.wait_for_selector(
            "#scenario-grid .card:has-text('r110_new')", timeout=5_000
        )
        new_card = page.locator("#scenario-grid .card", has_text="r110_new")
        assert new_card.count() == 1
        assert page.locator("#empty-state").count() == 0  # v-if 移除空态

        # ---- 刷新路径保留 WS/曲线/Vue 实例（不重建、不 reload） ----
        assert page.evaluate("window.__CONSOLE_WS_CONNECTS__") == connects_before
        assert page.evaluate("window.__CONSOLE_APP__.kpiSeries.length") == series_before
        assert page.evaluate("window.__R110_SENTINEL__") == "alive"

        # ---- 新卡可直接启动（runner 收到场景名） ----
        new_card.locator("button", has_text="启动运行").click()
        _wait_captured(captured, "r110_new")

        # ---- 删除：卡片消失、空态恢复（有→无） ----
        page.select_option("#editor-target", "r110_new")
        page.click("#editor-btn-delete")
        page.wait_for_function(
            "() => document.getElementById('editor-status').textContent.includes('已删除')",
            timeout=5_000,
        )
        page.wait_for_function(
            "() => document.querySelectorAll('#scenario-grid .card').length === 0",
            timeout=5_000,
        )
        page.locator("#empty-state").wait_for(state="visible", timeout=5_000)

        # ---- 再次新建：空态→卡片（无→有第二向） ----
        page.select_option("#editor-target", "")
        page.click("#editor-btn-mode-form")  # 删除后编辑器仍处 YAML 模式，切回表单
        page.fill("#editor-name", "r110_again")
        page.click("#editor-btn-form-save")
        page.wait_for_selector(
            "#scenario-grid .card:has-text('r110_again')", timeout=5_000
        )
        assert page.locator("#empty-state").count() == 0
        assert page.evaluate("window.__CONSOLE_WS_CONNECTS__") == connects_before
        assert page.evaluate("window.__R110_SENTINEL__") == "alive"
        assert errors == []
    finally:
        page.close()
