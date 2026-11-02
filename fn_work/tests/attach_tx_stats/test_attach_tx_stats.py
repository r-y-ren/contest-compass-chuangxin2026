"""attach_tx_stats 用例（域三十 R135，B75）：三族——sim null / dict 原样 / 容错不抛。

继承 R135 验收（fn_docs/requirements.md 域三十）：
①sim 轮（backend 无 last_tx_stats / None）→ result.json 顶层 tx_stats 为 null（键恒在）；
②假后端 dict 四字段 → 原样逐项（含异常路径 partial 同构形态）；
③result.json 缺失/坏 JSON/非 dict 顶层 → 容错不抛（run.log WARN 留痕——键缺失≠sim-null）。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from src.attach_tx_stats.attach_tx_stats import attach_tx_stats

_STATS = {
    "samples_sent": 5000,
    "blocks": 2,
    "underruns": 0,
    "invalid_zeroed": 0,
}


def _write_result(tmp_path, payload: dict) -> str:
    path = tmp_path / "result.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def _read_tx_stats(path: str):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)["tx_stats"]


def test_sim_or_absent_stats_writes_null_key_always_present(tmp_path):
    """①sim/未发射：无 last_tx_stats 属性或 None → tx_stats=null 且键恒在。"""
    run_dir = tmp_path
    path = _write_result(run_dir, {"status": "done"})
    for backend in (
        SimpleNamespace(),  # sim/未发射：缺属性
        SimpleNamespace(last_tx_stats=None),  # 显式 None
    ):
        attach_tx_stats({"run_dir": str(run_dir), "result": {"result_path": path}}, backend)
        assert _read_tx_stats(path) is None
    with open(path, encoding="utf-8") as handle:
        assert "tx_stats" in json.load(handle)  # 键恒在（不是缺键）


def test_stats_dict_persisted_verbatim(tmp_path):
    """②四键 dict（含异常路径 partial 同构）→ 原样逐项落顶层 tx_stats。"""
    path = _write_result(tmp_path, {"status": "done", "backend": "b210"})
    attach_tx_stats(
        {"run_dir": str(tmp_path), "result": {"result_path": path}},
        SimpleNamespace(last_tx_stats=dict(_STATS)),
    )
    assert _read_tx_stats(path) == _STATS
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    assert payload["backend"] == "b210"  # 既有键不动，仅增 tx_stats


def test_non_four_key_stats_falls_to_null(tmp_path):
    """②边界：非 dict / 缺键 / 多键 → null 如实（不把半截数据当好数据）。"""
    path = _write_result(tmp_path, {"status": "done"})
    for raw in ("garbage", {"samples_sent": 1}, {**_STATS, "extra": 1}):
        attach_tx_stats(
            {"run_dir": str(tmp_path), "result": {"result_path": path}},
            SimpleNamespace(last_tx_stats=raw),
        )
        assert _read_tx_stats(path) is None


def test_missing_result_json_no_raise_and_warn_logged(tmp_path):
    """③result.json 缺失→不抛+run.log WARN 留痕（键缺席≠sim-null 可区分）。"""
    attach_tx_stats({"run_dir": str(tmp_path)}, SimpleNamespace(last_tx_stats=dict(_STATS)))
    log_path = tmp_path / "run.log"
    assert log_path.exists()
    line = json.loads(log_path.read_text(encoding="utf-8").splitlines()[-1])
    assert line["level"] == "WARN"
    assert "attach_tx_stats" in line["msg"]
    assert line["ctx"]["origin"] == "attach_tx_stats"


def test_non_dict_top_level_payload_treated_as_failure(tmp_path):
    """③顶层非 dict（坏 JSON 形态等价）→ WARN 留痕放弃，原文件字节不被破坏性改写。"""
    path = tmp_path / "result.json"
    raw = '[1, 2, 3]'
    path.write_text(raw, encoding="utf-8")
    attach_tx_stats(
        {"run_dir": str(tmp_path), "result": {"result_path": path}},
        SimpleNamespace(last_tx_stats=dict(_STATS)),
    )
    assert path.read_text(encoding="utf-8") == raw  # 未被改写
    assert (tmp_path / "run.log").exists()  # WARN 已留痕
