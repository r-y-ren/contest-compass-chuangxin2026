"""run_page_params_e2e：R109④ 运行页滑杆提交体三态 Playwright 端到端（用例名统一
test_run_page_params_e2e_ 前缀——`pytest -k run_page_params_e2e` 发现本族）。

载体（B57 批表登记）：Playwright+chromium（仓内既有 e2e 先例形态照抄
tests/localize_console_assets/test_console_pages_e2e.py——uvicorn 线程内起
serve_console dry_run 装配的真 app；runner 捕获合并后的场景 dict）。

R109④ 验收断言：
- 模板层：衰减滑杆 max=50（与 atten_db 域 0–50 同源）；「应用参数」按钮不存在
  （滑杆值即下一次运行参数）；功率滑杆在位；
- 提交体三态：未触碰功率 → scenario={'name','atten_db'}（无 power_dbm 键——
  合并后运行副本保留场景文件 power_dbm=-15）；拖功率 → power_dbm 随滑值且
  合并副本覆盖；只动衰减 → atten_db 随滑值、无 power_dbm 键。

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

#: 见证场景文件（薄载荷合并源）：power_dbm=-15 是「未触碰不覆盖」的对照锚。
_SCENARIO_YAML = """\
style: tone
fs: 1000000
freq_hz: 2450000000
power_dbm: -15
duration_s: 0.005
backend: sim
bands: [[2400, 2483.5]]
shielded_box: true
dut_scope: self_built
"""

_POWER_LABEL = "#param-sliders label:has-text('发射功率') input"
_ATTEN_LABEL = "#param-sliders label:has-text('链路衰减') input"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def params_server(tmp_path_factory):
    """真服务（uvicorn 线程，随机端口）：scenario_dir 放一张见证场景卡；注入
    runner 捕获 POST /api/run 的**原始提交体**（R109④ Playwright 验收对象——
    合并保留语义的服务端断言另由 tests/serve_console 薄载荷合并用例承载）。"""
    tmp_path = tmp_path_factory.mktemp("run_page_params_e2e")
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    (sdir / "demo.yaml").write_text(_SCENARIO_YAML, encoding="utf-8")
    rroot = tmp_path / "reports"
    rroot.mkdir()
    captured: list[dict] = []
    result = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(rroot),
            "port": 18123,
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
    thread = threading.Thread(target=server.run, daemon=True, name="params-e2e-server")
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


def _set_range(page, selector: str, value: int) -> None:
    """真用户口径改滑杆：设值后派发 input 事件（Vue v-model/@input 消费路径）——
    程序化赋值不派发事件即视为「未触碰」（与用户不拖动同态，三态分型基础）。"""
    page.eval_on_selector(
        selector,
        "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input')); }",
        value,
    )


def _start_run(page, captured: list) -> dict:
    del captured[:]
    page.click("#scenario-grid button")
    page.wait_for_timeout(600)  # POST /api/run 202 + 后台 runner 落 captured（异步）
    assert captured, "提交未到达 runner（/api/run 链路异常）"
    return captured[0]


@needs_e2e
def test_run_page_params_e2e_slider_dom_and_button_removed(params_server):
    """① 模板层：衰减滑杆 max=50、功率滑杆在位、「应用参数」按钮已删（R109④）。"""
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(f"{params_server['base']}/pages/index", wait_until="load", timeout=10_000)
        power_input = page.locator(_POWER_LABEL)
        atten_input = page.locator(_ATTEN_LABEL)
        assert power_input.count() == 1  # 功率滑杆在位
        assert atten_input.get_attribute("max") == "50"  # 上限 60→50（R109④）
        assert power_input.get_attribute("min") == "-30"
        assert page.locator("#param-sliders button").count() == 0  # 应用参数按钮删除
        browser.close()


@needs_e2e
def test_run_page_params_e2e_untouched_power_keeps_scenario_power(params_server):
    """② 未触碰功率：提交体无 power_dbm 键——合并后运行副本保留场景文件
    power_dbm=-15（R109 验收「未触碰不覆盖」）；衰减滑杆缺省 0 恒随启动提交。"""
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(f"{params_server['base']}/pages/index", wait_until="load", timeout=10_000)
        merged = _start_run(page, params_server["captured"])
        browser.close()
    assert "power_dbm" not in merged  # 前端提交体不带键（三态之「未触碰」）
    assert merged.get("atten_db") == 0  # 衰减滑杆缺省 0 随启动提交
    assert set(merged) == {"name", "atten_db"}  # 提交体恰两键（name+衰减）


@needs_e2e
def test_run_page_params_e2e_dragged_power_and_atten_only_states(params_server):
    """③ 拖功率：提交体带 power_dbm=滑值且合并副本覆盖场景 -15；④ 只动衰减
    （新开页 powerTouched 复位）：atten_db 随滑值、无 power_dbm 键、场景功率保留。"""
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(f"{params_server['base']}/pages/index", wait_until="load", timeout=10_000)
        # ③ 真拖功率（input 事件 → powerTouched 置位）
        _set_range(page, _POWER_LABEL, -5)
        merged = _start_run(page, params_server["captured"])
        assert merged["power_dbm"] == -5  # 拖动后提交体带 power_dbm（覆盖合并锚）
        assert merged["atten_db"] == 0
        # ④ 只动衰减（新页=未触碰功率态）
        page2 = browser.new_page()
        page2.goto(f"{params_server['base']}/pages/index", wait_until="load", timeout=10_000)
        _set_range(page2, _ATTEN_LABEL, 30)
        merged2 = _start_run(page2, params_server["captured"])
        page2.close()
        browser.close()
    assert "power_dbm" not in merged2  # 未拖功率仍不带键（三态之「只动衰减」）
    assert merged2["atten_db"] == 30  # 滑杆值即下一次运行参数
    assert set(merged2) == {"name", "atten_db"}
