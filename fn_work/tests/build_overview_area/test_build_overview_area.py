"""build_overview_area 单测（R104）：四块容器/端点接线/零外链/XSS 口径/
serve_console 缺省装配注入位置与端点注册。

用例名统一 ``test_overview_area_`` 前缀（pytest -k overview 发现本族）。
"""
from __future__ import annotations

import pytest

from src.build_overview_area.build_overview_area import (
    BACKEND_BLOCK_ID,
    BACKEND_ENDPOINT,
    CLOCK_BLOCK_ID,
    CLOCK_ENDPOINT,
    DUT_LINKS_BLOCK_ID,
    DUT_LINKS_ENDPOINT,
    LEDGER_BLOCK_ID,
    LEDGER_ENDPOINT,
    OVERVIEW_SECTION_ID,
    RECENT_RUNS_BLOCK_ID,
    RECENT_RUNS_ENDPOINT,
    _render_backend_block,
    _render_clock_block,
    _render_dut_links_block,
    _render_ledger_block,
    _render_recent_runs_block,
    build_overview_area,
)

try:  # 装配/端点用例——fastapi 缺库环境整组 skip
    from fastapi.testclient import TestClient

    from src.serve_console.serve_console import serve_console

    _HAS_FASTAPI = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_FASTAPI = False

needs_fastapi = pytest.mark.skipif(
    not _HAS_FASTAPI, reason="环境缺 fastapi/httpx——TestClient 不可用"
)

#: 五块 (渲染函数, 区块 id, 端点) 清单（L1 叶子独立成块）。
_BLOCKS = (
    (_render_dut_links_block, DUT_LINKS_BLOCK_ID, DUT_LINKS_ENDPOINT),
    (_render_backend_block, BACKEND_BLOCK_ID, BACKEND_ENDPOINT),
    (_render_clock_block, CLOCK_BLOCK_ID, CLOCK_ENDPOINT),
    (_render_ledger_block, LEDGER_BLOCK_ID, LEDGER_ENDPOINT),
    (_render_recent_runs_block, RECENT_RUNS_BLOCK_ID, RECENT_RUNS_ENDPOINT),
)


def _base_config(tmp_path):
    sdir = tmp_path / "scenarios"
    sdir.mkdir(exist_ok=True)
    rroot = tmp_path / "reports"
    rroot.mkdir(exist_ok=True)
    return {
        "scenario_dir": str(sdir),
        "report_root": str(rroot),
        "port": 8123,
        "host": "127.0.0.1",
        "dry_run": True,
        "runner": lambda scenario: {},
        "stop_flag": {"flag": False},
    }


# ---- 静态区块资产 ----


def test_overview_area_static_four_blocks_and_endpoints():
    """① 区块根/四块容器/四个同源端点/四次 fetch；零外链、无 innerHTML 数据注入。"""
    block = build_overview_area()
    assert isinstance(block, str) and block
    assert f'id="{OVERVIEW_SECTION_ID}"' in block
    for _, block_id, endpoint in _BLOCKS:
        assert f'id="{block_id}"' in block, block_id
        assert endpoint in block, endpoint
    assert block.count("fetch(") == 5  # 五块各自 fetch，单块失败互不牵连
    assert "http://" not in block and "https://" not in block  # 零外链
    assert "innerHTML" not in block  # 数据只用 textContent 上屏
    assert "textContent" in block
    assert "unavailable" in block and "不冒充实时" in block
    assert "不打开/占用设备" in block
    assert "NRF24" in block and "ESP32" in block


def test_overview_area_leaf_blocks_are_independent():
    """② L1 叶子各自成块：端点/容器/catch 齐备，且组合后各出现一次。"""
    combined = build_overview_area()
    for render, block_id, endpoint in _BLOCKS:
        piece = render()
        assert isinstance(piece, str) and piece
        assert f'id="{block_id}"' in piece
        assert endpoint in piece and "fetch(" in piece
        assert ".catch(" in piece  # 单块错误在本块收敛
        assert "http://" not in piece and "https://" not in piece
        assert combined.count(block_id) == 1
        assert combined.count(endpoint) >= 1


def test_overview_area_ledger_and_recent_runs_fields_match_api():
    """③ 清单块透显 done/total（不重算）；近期运行块消费 summaries/failure_levels。"""
    block = build_overview_area()
    assert "data.done" in block and "data.total" in block
    assert "与 /api/ledger 一致" in block
    assert "data.summaries" in block and "data.count" in block
    assert "row.failure_levels" in block and "row.status" in block
    assert "无记录（0 轮）" in block
    assert "最近一轮" in block and "共 ' + count + ' 轮" in block


def test_overview_area_clock_block_marks_source(tmp_path):
    """④ 时钟块标明来源口径（最近运行/实时）且不冒充实时。"""
    piece = _render_clock_block()
    assert CLOCK_ENDPOINT in piece
    assert "来源口径" in piece and "最近运行" in piece and "实时" in piece
    assert "不冒充实时" in piece
    assert "data.source" in piece and "data.clock_ref" in piece


# ---- serve_console 缺省装配注入与端点注册 ----


@needs_fastapi
def test_overview_area_injected_into_overview_page_only(tmp_path):
    """⑤ 缺省装配：overview 页注入 run-overview 区块；index/reports 不注入。"""
    result = serve_console(_base_config(tmp_path))
    with TestClient(result["app"]) as client:
        overview = client.get("/pages/overview").text
        index = client.get("/pages/index").text
        reports = client.get("/pages/reports").text
    assert f'id="{OVERVIEW_SECTION_ID}"' in overview
    for _, block_id, endpoint in _BLOCKS:
        assert block_id in overview and endpoint in overview
    assert "http://" not in overview and "https://" not in overview
    assert OVERVIEW_SECTION_ID not in index  # 运行页不被新区块破坏
    assert OVERVIEW_SECTION_ID not in reports
    # 原有骨架挂载点仍在（R56 骨架不被替换）
    for mount_id in ("backend", "clock", "ledger", "recent-runs"):
        assert f'id="{mount_id}"' in overview


@needs_fastapi
def test_overview_area_not_injected_for_explicit_static_pages(tmp_path):
    """⑥ 显式 static_pages 直通不注入（同 R57/R60 口径）。"""
    cfg = _base_config(tmp_path)
    cfg["static_pages"] = {"overview.html": "<html><body>x</body></html>"}
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        page = client.get("/pages/overview").text
    assert OVERVIEW_SECTION_ID not in page


@needs_fastapi
def test_overview_area_status_endpoints_registered(tmp_path):
    """⑦ 两个状态端点经 mount_console_extensions 注册（路由表在位）。"""
    result = serve_console(_base_config(tmp_path))
    paths = {getattr(route, "path", None) for route in result["app"].routes}
    assert BACKEND_ENDPOINT in paths
    assert CLOCK_ENDPOINT in paths
