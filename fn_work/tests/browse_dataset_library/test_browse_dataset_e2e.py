"""browse_dataset_e2e（R111）：数据页只列可回放录音+页脚隐藏计数+旧录音标注。

用例名前缀 ``test_browse_dataset_e2e_``——``pytest -k browse_dataset`` 发现本族
（R111 验收继承命令）。真实装配路径：serve_console dry_run（data 页缺省注入
build_dataset_area），浏览器点「重建索引」→ 卡片网格/页脚/旧口径提示读真值。

夹具：3 条运行——1 条正常 SigMF 录音、1 条 R88 前近零能量录音（旧口径）、
1 条无录音记录；页面应只出 2 张卡（均 replayable），页脚 1 条未列出，旧口径
卡带提示且回放按钮可点。
"""
import json
import os
import socket
import struct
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

_SCENARIO_BODY = """\
style: {style}
fs: 1.0e6
freq_hz: 2.4e9
power_dbm: -10
duration_s: 0.005
backend: sim
bands:
  - [2400.0, 2483.5]
shielded_box: true
dut_scope: self_built
"""


def _make_run(runs_root, name, *, with_sigmf=True, data_payload=None):
    run_dir = os.path.join(str(runs_root), name)
    recordings = os.path.join(run_dir, "recordings")
    os.makedirs(recordings)
    with open(os.path.join(run_dir, "scenario.yaml"), "w", encoding="utf-8") as fh:
        fh.write(_SCENARIO_BODY.format(style="tone"))
    if with_sigmf:
        stem = os.path.join(recordings, name)
        with open(stem + ".sigmf-meta", "w", encoding="utf-8") as fh:
            json.dump({"global": {"jam:backend": "sim", "core:datatype": "cf32_le"}}, fh)
        with open(stem + ".sigmf-data", "wb") as fh:
            fh.write(
                data_payload
                if data_payload is not None
                else struct.pack("<4f", 0.5, -0.5, 0.5, -0.5)
            )
    with open(os.path.join(run_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(
            {"status": "done", "backend": "sim", "date": name[:8]}, fh
        )
    return run_dir


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def dataset_server(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("browse_dataset_e2e")
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    rroot = tmp_path / "reports"
    rroot.mkdir()
    _make_run(rroot, "20261016-120000")  # 正常录音（R88 后）
    _make_run(  # R88 前近零能量→旧口径（无发射段）
        rroot,
        "20261014-093000",
        data_payload=struct.pack("<4f", 0.0, 1e-6, -1e-6, 0.0),
    )
    _make_run(rroot, "20261016-130000", with_sigmf=False)  # 无录音记录
    result = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(rroot),
            "port": 18127,
            "host": "127.0.0.1",
            "dry_run": True,
            "runner": lambda scenario: {"echo": scenario},
            "stop_flag": {"flag": False},
        }
    )
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(result["app"], host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True, name="browse-dataset-e2e")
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
def test_browse_dataset_e2e_replayable_only_footer_and_legacy_note(dataset_server):
    """R111：只列可回放卡、页脚隐藏计数、旧口径卡带提示且回放按钮可点。"""
    base = dataset_server["base"]
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        try:
            page = browser.new_page()
            errors: list = []
            page.on(
                "console",
                lambda msg: errors.append(msg.text)
                if msg.type == "error"
                and not msg.text.startswith("Failed to load resource")
                else None,
            )
            page.goto(f"{base}/pages/data", wait_until="load", timeout=10_000)
            page.wait_for_function(
                "() => document.getElementById('dsla-status') && "
                "document.getElementById('dsla-status').textContent.indexOf('未建') >= 0",
                timeout=10_000,
            )
            page.click("#dsla-rebuild")
            page.wait_for_function(
                "() => document.querySelectorAll('#dataset-grid .dataset-card').length === 2",
                timeout=10_000,
            )
            cards = page.locator("#dataset-grid .dataset-card")
            assert cards.count() == 2  # 无录音记录条目不出卡
            assert (
                page.locator(
                    "#dataset-grid .dataset-card[data-run='20261016-130000']"
                ).count()
                == 0
            )
            # 页脚如实显示隐藏条数
            footer = page.locator("#dsla-hidden-footer").text_content()
            assert footer == "另有 1 条无录音记录未列出"
            # 旧口径卡保留回放+提示；正常卡无提示
            legacy = page.locator(
                "#dataset-grid .dataset-card[data-run='20261014-093000']"
            )
            assert "旧口径（无发射段）" in legacy.text_content()
            normal = page.locator(
                "#dataset-grid .dataset-card[data-run='20261016-120000']"
            )
            assert "旧口径" not in normal.text_content()
            # 回放入口仅对可回放卡启用（在列卡片全部可点）
            for index in range(cards.count()):
                assert cards.nth(index).locator("button.replay-btn").is_enabled()
            assert errors == []
        finally:
            browser.close()


@needs_e2e
def test_browse_dataset_e2e_date_filter_field_error_on_screen(dataset_server):
    """R117：日期过滤字段级错误上屏——date_from='2026-10-19'（非 YYYYMMDD）→
    服务端 400 detail.error 原文（"必须为 8 位数字日期"）经内联 JS 解析后显示
    在错误行（此前只显示通用"400=条件非法"）；随后改回合法 '20261016' → 过滤
    正常（20261016 起始→该日卡可见）。"""
    base = dataset_server["base"]
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        try:
            page = browser.new_page()
            page.goto(f"{base}/pages/data", wait_until="load", timeout=10_000)
            # 索引就绪前置（模块内前一用例已重建→直接等卡；单独跑本用例时
            # 未建→先点重建）——顺序无关
            page.wait_for_function(
                "() => document.getElementById('dsla-status')", timeout=10_000
            )
            if "未建" in (page.text_content("#dsla-status") or ""):
                page.click("#dsla-rebuild")
            page.wait_for_selector("#dataset-grid .dataset-card", timeout=10_000)
            # 非法日期（带连字符）→ 服务端原文上屏（字段级指错）
            page.fill("#dsla-date-from", "2026-10-19")
            page.click("#dsla-apply")
            page.wait_for_function(
                "() => (document.getElementById('dsla-status').textContent || '')"
                ".indexOf('必须为 8 位数字日期') >= 0",
                timeout=10_000,
            )
            status_text = page.text_content("#dsla-status") or ""
            assert "dsla-error" in (page.get_attribute("#dsla-status", "class") or "")
            assert "2026-10-19" in status_text  # 服务端原文含得到的非法值
            # 合法 YYYYMMDD → 过滤恢复正常。B65 修订轮（对抗 F-1）：仅等 1016
            # 卡出现是空转断言（400 后旧卡未清，陈旧卡立即满足 wait）——改为
            # ①等过滤前可见的 20261014 卡**消失**（date_from=20261016 真生效的
            # 判别信号）②等状态行出现成功路径独有的计数文案③断言计数真值。
            page.fill("#dsla-date-from", "20261016")
            page.click("#dsla-apply")
            page.wait_for_selector(
                "#dataset-grid .dataset-card[data-run='20261014-093000']",
                state="detached",
                timeout=10_000,
            )
            page.wait_for_function(
                "() => (document.getElementById('dsla-status').textContent || '')"
                ".indexOf('可回放录音匹配当前筛选') >= 0",
                timeout=10_000,
            )
            status_after = page.text_content("#dsla-status") or ""
            assert "dsla-error" not in (page.get_attribute("#dsla-status", "class") or "")
            assert "共 1 条可回放" in status_after  # R149 分页文案（date_from=20261016→当日一条；旧"共 1 /"文案随分页改写）
            assert page.query_selector(
                "#dataset-grid .dataset-card[data-run='20261016-120000']"
            ) is not None
        finally:
            browser.close()
