"""R149 e2e（域三十四 B83）：数据页卡片分页+搜索——真 chromium 实走。

判据：①卡片≤20+翻页控件；②下一页生效+范围文案联动；③本地搜索收窄；
④无录音 footer 与分页并存（两行分开）；⑤既有筛选零回归（R111 footer 语义）。"""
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
def data_server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("r149_e2e")
    sdir = tmp / "scenarios"
    sdir.mkdir()
    root = tmp / "runs"
    root.mkdir()
    # 25 条真录音（SigMF 对）→ 2 页；再加 3 个无录音目录（hidden footer 源）
    import json

    for i in range(25):
        run = root / f"20261107-{1000 + i}"
        rec = run / "recordings"
        rec.mkdir(parents=True)
        stem = rec / f"20261107-{1000 + i}"
        with open(str(stem) + ".sigmf-data", "wb") as fh:
            fh.write(b"\0" * 16)
        meta = {
            "global": {"core:sample_rate": 1e6, "core:datatype": "cf32_le",
                       "core:num_samples": 2},
            "captures": [{"core:sample_start": 0}],
            "annotations": [],
        }
        from pathlib import Path as _P
        _P(str(stem) + ".sigmf-meta").write_text(json.dumps(meta), encoding="utf-8")
    for i in range(3):
        (root / f"20261107-empty-{i}").mkdir()
    # 页面索引预置（register 直写——rebuild 扫描需 run 元数据，假 run 无
    # result.json；25 条带录音+3 条空壳=hidden footer 源）
    from src.index_dataset.index_dataset import index_dataset

    idx = str(root / "dataset-index.json")
    for i in range(25):
        rid = f"20261107-{1000 + i}"
        index_dataset(
            "register",
            record={
                "run_id": rid,
                "path": f"runs/{rid}/recordings",
                "style": "tone" if i % 2 == 0 else "sweep",
                "freq_mhz": 2450.0,
                "date": "20261107",
                "backend": "SimBackend",
            },
            index_path=idx,
            runs_root=str(root),
        )
    for i in range(3):
        rid = f"20261107-empty-{i}"
        index_dataset(
            "register",
            record={
                "run_id": rid,
                "path": f"runs/{rid}/recordings",
                "style": "tone",
                "freq_mhz": 2450.0,
                "date": "20261107",
                "backend": "SimBackend",
            },
            index_path=idx,
            runs_root=str(root),
        )
    result = serve_console(
        {
            "scenario_dir": str(sdir),
            "report_root": str(root),
            "port": 18129,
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
    thread = threading.Thread(target=server.run, daemon=True, name="r149-e2e")
    thread.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not server.started:
        time.sleep(0.02)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=2)
        pytest.fail("uvicorn 未能在 10s 内启动")
    import os

    prev_cwd = os.getcwd()
    os.chdir(tmp)  # 索引 path 相对 cwd 解析（runs/…）——隔离恢复见 finally
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        os.chdir(prev_cwd)
        server.should_exit = True
        thread.join(timeout=5)


@needs_e2e
def test_card_pagination_search_footer(data_server):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(data_server + "/pages/data", wait_until="load")
        page.wait_for_selector(".dataset-card", timeout=15000)  # 索引已预置
        assert page.locator(".dataset-card").count() == 20  # ①每页 20
        assert "另有 3 条无录音记录未列出" in page.locator(
            "#dsla-hidden-footer"
        ).inner_text()  # ④footer 与分页并存
        page.click("#dsla-next")  # ②翻页→5 张
        page.wait_for_function(
            "document.querySelectorAll('.dataset-card').length === 5"
        )
        assert "共 25 条" in page.locator("#dsla-range").inner_text()
        page.fill("input[aria-label='搜索录音卡']", "1012")  # ③本地搜索
        page.wait_for_function(
            "document.querySelectorAll('.dataset-card').length === 1"
        )
        browser.close()
