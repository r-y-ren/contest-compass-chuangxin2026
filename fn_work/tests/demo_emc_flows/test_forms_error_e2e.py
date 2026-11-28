"""R118 表单错误原因上屏 e2e（Playwright+uvicorn 真装配）：EMC 三流程表单与
RFF 管道表单提交失败时，服务端错误原文显示在错误行（user-guide 已知限制
14③ 修复验收）。

- EMC：params 多传未知键（{"bogus_key_r118": 1}）→run_scenario 校验拒跑停
  validation_failed——错误行含「未知键」与键名原文（视图 run.error 上行+
  内联 JS 上屏）；
- RFF：report_root 无数据→POST /api/demo/rff 400（TrainError 拒跑）——错误
  行含服务端 detail.error 原文（「数据不足拒训」/拒跑文案，非仅 HTTP 状态）。

用例名前缀 ``test_forms_error_e2e_``——``pytest -k forms_error`` 发现（R118
验收命令）。环境缺 playwright/uvicorn/fastapi 时整族 skip（e2e 既有口径）。
两表单均在 instruments 页（serve_console 缺省装配注入），共用一个真 runner
服务（缺省 _make_default_runner——校验拒跑走 run_scenario 真路径）。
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
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def forms_server(tmp_path_factory):
    """真装配服务：缺省 runner（run_scenario 真跑——EMC 校验拒跑走真路径）+
    空 report_root（RFF 数据不足 400 拒跑）。"""
    tmp_path = tmp_path_factory.mktemp("forms_error_e2e")
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    rroot = tmp_path / "reports"
    rroot.mkdir()
    result = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(rroot),
            "port": 18129,
            "host": "127.0.0.1",
            "dry_run": True,
            "stop_flag": {"flag": False},
        }
    )
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(result["app"], host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(
        target=server.run, daemon=True, name="forms-error-e2e"
    )
    thread.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not server.started:
        time.sleep(0.02)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=2)
        pytest.fail("uvicorn 未能在 10s 内启动（e2e 前置失败）")
    yield {"base": f"http://127.0.0.1:{port}"}
    server.should_exit = True
    thread.join(timeout=5)


@needs_e2e
def test_forms_error_e2e_emc_unknown_key_shows_server_reason(forms_server):
    """R118 EMC：注入未知键→run 停 validation_failed→错误行含服务端原文
    「未知键」+键名（此前只显示笼统状态，原因不可见）。"""
    base = forms_server["base"]
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        try:
            page = browser.new_page()
            page.goto(f"{base}/pages/instruments", wait_until="load", timeout=15_000)
            page.wait_for_selector("#efa-run", state="attached", timeout=10_000)
            page.evaluate(
                """() => {
                  var box = document.getElementById('efa-params');
                  box.value = '{"bogus_key_r118": 1}';
                  document.getElementById('efa-run').click();
                }"""
            )
            page.wait_for_function(
                "() => (document.getElementById('efa-status').textContent || '')"
                ".indexOf('validation_failed') >= 0",
                timeout=20_000,
            )
            status_text = page.text_content("#efa-status") or ""
            assert "未知键" in status_text  # 服务端校验原文上屏
            assert "bogus_key_r118" in status_text  # 指错键名上屏
            assert "efa-error" in (page.get_attribute("#efa-status", "class") or "")
        finally:
            browser.close()


@needs_e2e
def test_forms_error_e2e_rff_reject_shows_server_detail(forms_server):
    """R118 RFF：空数据集提交 smoke→400 拒跑→错误行含服务端 detail.error
    原文（「数据不足拒训」），非仅 HTTP 状态码。"""
    base = forms_server["base"]
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        try:
            page = browser.new_page()
            page.goto(f"{base}/pages/instruments", wait_until="load", timeout=15_000)
            page.wait_for_selector("#rfa-run-btn", timeout=10_000)
            page.click("#rfa-run-btn")
            page.wait_for_function(
                "() => (document.getElementById('rfa-status').textContent || '')"
                ".indexOf('数据不足拒训') >= 0",
                timeout=20_000,
            )
            status_text = page.text_content("#rfa-status") or ""
            assert "[params]" in status_text  # 字段级指错前缀（field='params'）
            assert "rfa-error" in (page.get_attribute("#rfa-status", "class") or "")
        finally:
            browser.close()
