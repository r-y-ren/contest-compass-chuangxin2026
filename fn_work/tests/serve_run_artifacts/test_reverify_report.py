"""R125 报告页「重新校验」测试：_reverify_report 只读复算合约（未改动报告
passed=True / 手改报告 mismatches 点名 / run 或报告缺失 NotFound 标记 /
unverifiable 六键形状保持 / run 目录字节与 mtime 零变化——只读不写）+
POST /api/runs/{run_id}/reverify wired 路由合约（200 六键 / 404 / 400 穿越）。

生成时快照默认行为不变（打开页面仍读 result.json 快照）由报告页 e2e 用例
（test_report_view_e2e_reverify_ 前缀族）承载——本文件只钉端点与核心函数。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from src.serve_run_artifacts.serve_run_artifacts import _reverify_report
from src.shared.render_failure_section import (
    FAILURE_SECTION_TITLE,
    failure_section_body,
)

try:  # TestClient 同源依赖 fastapi+httpx——任一缺失即 wired 族 skip
    from fastapi.testclient import TestClient

    from src.serve_console.serve_console import serve_console

    _HAS_TESTCLIENT = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_TESTCLIENT = False

needs_fastapi = pytest.mark.skipif(
    not _HAS_TESTCLIENT, reason="环境缺 fastapi/httpx——TestClient 不可用"
)

#: 失效节夹具（与 verify_report_traceability 对抗测试同源口径）：tone 中位 -4
#: （-5/-3）、pulse 中位 -7；重生成节+events 在位→passed=True。
_ENTRIES = [
    {"step": 1, "style": "tone", "failure_level_db": -5.0, "freq_mhz": 2412.5},
    {"step": 2, "style": "tone", "failure_level_db": -3.0, "freq_mhz": 2412.5},
    {"step": 3, "style": "pulse", "failure_level_db": -7.0, "freq_mhz": 5760.0},
]

_RUN_ID = "20261028-120000"


def _make_verifiable_run(root: Path) -> Path:
    """造一个可通过溯源校验的最小 run 目录（events 三事件+重生成失效节报告）。"""
    run_dir = root / _RUN_ID
    run_dir.mkdir(parents=True)
    (run_dir / "events.jsonl").write_text(
        "\n".join(
            json.dumps({"type": "failure_level", **entry}, ensure_ascii=False)
            for entry in _ENTRIES
        )
        + "\n",
        encoding="utf-8",
    )
    body = "\n".join(failure_section_body(_ENTRIES))
    (run_dir / "report.md").write_text(
        f"# Run Report\n\n{FAILURE_SECTION_TITLE}\n\n{body}\n", encoding="utf-8"
    )
    return run_dir


def _snapshot(run_dir: Path) -> dict:
    """run 目录全文件字节+mtime 快照（只读不写断言用）。"""
    snap = {}
    for path in sorted(run_dir.rglob("*")):
        if path.is_file():
            stat = path.stat()
            snap[str(path.relative_to(run_dir))] = (
                path.read_bytes(),
                stat.st_mtime_ns,
            )
    return snap


# ---- _reverify_report 核心合约 ----


def test_reverify_untouched_report_passed_true(tmp_path):
    """未改动报告重校验：passed=True、status='ok'、mismatches 空、六键齐。"""
    run_dir = _make_verifiable_run(tmp_path)
    out = _reverify_report(str(run_dir))
    assert out["passed"] is True
    assert out["status"] == "ok"
    assert out["mismatches"] == []
    assert set(out) == {
        "n_numbers",
        "n_traced",
        "n_contextual",
        "mismatches",
        "passed",
        "status",
    }


def test_reverify_tampered_report_mismatches_named(tmp_path):
    """手改报告（失效节中位数行数字篡改）：passed=False+mismatches 点名到行。"""
    run_dir = _make_verifiable_run(tmp_path)
    report = run_dir / "report.md"
    text = report.read_text(encoding="utf-8")
    assert "-7.0" in text  # 夹具锚：pulse 中位 -7 在节内
    report.write_text(text.replace("-7.0", "-70.0"), encoding="utf-8")
    out = _reverify_report(str(run_dir))
    assert out["passed"] is False
    assert out["mismatches"], "手改报告未被点名（mismatches 空）"
    assert all(isinstance(m, dict) and "line_no" in m for m in out["mismatches"])


def test_reverify_read_only_no_write(tmp_path):
    """只读不写：重校验前后 run 目录全文件字节与 mtime 零变化。"""
    run_dir = _make_verifiable_run(tmp_path)
    before = _snapshot(run_dir)
    _reverify_report(str(run_dir))
    assert _snapshot(run_dir) == before


def test_reverify_missing_run_not_found_marker(tmp_path):
    """run 目录缺失：NotFound 型标记 {'ok': False, 'error': 'not_found', 404}。"""
    out = _reverify_report(str(tmp_path / "20990101-000000"))
    assert out["ok"] is False and out["error"] == "not_found"
    assert out["status"] == 404


def test_reverify_missing_report_not_found_marker(tmp_path):
    """report.md 缺失：NotFound 型标记（重校验需报告在位）。"""
    run_dir = tmp_path / _RUN_ID
    run_dir.mkdir()
    (run_dir / "events.jsonl").write_text("", encoding="utf-8")
    out = _reverify_report(str(run_dir))
    assert out["ok"] is False and out["error"] == "not_found"
    assert out["status"] == 404


def test_reverify_shape_error_keeps_six_key_unverifiable(tmp_path, monkeypatch):
    """校验自身异常（ValueError 族）：六键形状保持+passed=False+status=
    unverifiable+error 原文——不 500 不反杀端点。"""
    run_dir = _make_verifiable_run(tmp_path)

    def _boom(report_path, run):
        raise ValueError("占位报告：无可校验正文")

    monkeypatch.setattr(
        "src.verify_report_traceability.verify_report_traceability."
        "verify_report_traceability",
        _boom,
    )
    out = _reverify_report(str(run_dir))
    assert out["passed"] is False
    assert out["status"] == "unverifiable"
    assert "占位报告" in out["error"]
    assert set(out) == {
        "n_numbers",
        "n_traced",
        "n_contextual",
        "mismatches",
        "passed",
        "status",
        "error",
    }


def test_reverify_non_utf8_kpi_csv_keeps_six_key_unverifiable(tmp_path):
    """kpi.csv 不是 UTF-8（B103 起验证器读它判真串口形态，读不了抛 UnicodeDecodeError——
    ValueError 子类，被端点的 except ValueError 接住）：如实 unverifiable、六键形状保持、
    error 带异常类名，不 500 不反杀端点。"""
    run_dir = _make_verifiable_run(tmp_path)
    (run_dir / "kpi.csv").write_bytes(b"timestamp_ms,link,source,per\n150,sim,sim,\xff\n")

    out = _reverify_report(str(run_dir))

    assert out["passed"] is False
    assert out["status"] == "unverifiable"
    assert out["error"].startswith("UnicodeDecodeError:")
    assert set(out) == {
        "n_numbers",
        "n_traced",
        "n_contextual",
        "mismatches",
        "passed",
        "status",
        "error",
    }


# ---- wired：POST /api/runs/{run_id}/reverify 路由合约 ----


@needs_fastapi
def test_wired_reverify_endpoint_contract(tmp_path):
    """wired 合约：POST /api/runs/{id}/reverify 200 六键（未改动 passed=True）→
    手改 report.md 再 POST → passed=False+mismatches 点名；端点只读（手改后的
    字节与 mtime 在 POST 前后零变化）。"""
    run_dir = _make_verifiable_run(tmp_path / "reports")
    cfg = {
        "scenario_dir": str(tmp_path / "scenarios"),
        "report_root": str(tmp_path / "reports"),
        "port": 18140,
        "host": "127.0.0.1",
        "dry_run": True,
        "stop_flag": {"flag": False},
    }
    os.makedirs(cfg["scenario_dir"], exist_ok=True)
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        first = client.post(f"/api/runs/{_RUN_ID}/reverify")
        assert first.status_code == 200
        payload = first.json()
        assert payload["passed"] is True and payload["status"] == "ok"

        # 手改报告 → 再 POST → 翻红点名；POST 前后字节+mtime 零变化（只读）
        report = run_dir / "report.md"
        report.write_text(
            report.read_text(encoding="utf-8").replace("-7.0", "-70.0"),
            encoding="utf-8",
        )
        before = _snapshot(run_dir)
        second = client.post(f"/api/runs/{_RUN_ID}/reverify")
        assert _snapshot(run_dir) == before  # 只读不写
        assert second.status_code == 200
        payload = second.json()
        assert payload["passed"] is False
        assert payload["mismatches"]


@needs_fastapi
def test_wired_reverify_error_mapping(tmp_path):
    """wired 错误映射：运行不存在→404；run_id 穿越形态→400。"""
    cfg = {
        "scenario_dir": str(tmp_path / "scenarios"),
        "report_root": str(tmp_path / "reports"),
        "port": 18141,
        "host": "127.0.0.1",
        "dry_run": True,
        "stop_flag": {"flag": False},
    }
    os.makedirs(cfg["scenario_dir"], exist_ok=True)
    os.makedirs(cfg["report_root"], exist_ok=True)
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        no_run = client.post("/api/runs/20990101-000000/reverify")
        dots = client.post("/api/runs/%2E%2E/reverify")  # 编码 ..
    assert no_run.status_code == 404
    assert dots.status_code == 400 and "run_id" in dots.json()["detail"]
