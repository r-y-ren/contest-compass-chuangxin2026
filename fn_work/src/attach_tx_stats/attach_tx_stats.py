"""R135：TX 发送统计落盘 result.json（域三十 instrumentation 先手棋）。

职责规约见 fn_docs/responsibility.md 功能块 attach_tx_stats：读回
run_record 指向的 result.json（result.result_path 优先、
run_dir/result.json 回落——_attach_traceability 同口径），把
backend.last_tx_stats（{samples_sent, blocks, underruns, invalid_zeroed}
四键 dict）原样写顶层 'tx_stats' 键；None/缺属性/非四键 dict（sim、未发射、
replay）→写 null（键恒在）；读回或补写任一失败→run.log 留一条 WARN
（append_run_log 合法字面量）后放弃、绝不抛（观察面不反杀已完成的运行）。
排版对齐 finalize：indent=2、ensure_ascii=False。
"""
from __future__ import annotations

import json
import os

from src.manage_run.append_run_log import append_run_log

# 四键齐（恰好这四键）才算发送统计真值——缺键/多键/非 dict 一律 null 如实，
# 不把半截数据当好数据落盘（键恒在：replay/测试对 tx_stats 的断言不用分形态）。
_TX_STATS_KEYS = {"samples_sent", "blocks", "underruns", "invalid_zeroed"}


def _coerce_tx_stats(raw: object) -> dict | None:
    """last_tx_stats 原始值→可落盘形态：恰好四键 dict 原样，其余（None/缺属性/
    非四键）→None。"""
    if isinstance(raw, dict) and set(raw) == _TX_STATS_KEYS:
        return raw
    return None


def attach_tx_stats(run_record: dict, backend: object) -> None:
    """result.json 就近补写顶层 tx_stats（尽力而为不抛）。

    输入: run_record（result.result_path 优先、run_dir/result.json 回落——
          _attach_traceability 同口径）+backend 实例（读 last_tx_stats）。
    输出: result.json 顶层 'tx_stats'=四键 dict 原样 或 null（键恒在）。
    错误: 不抛——读回/补写失败→run.log 留 WARN（键缺失≠sim-null 可区分）后放弃。
    """
    result = run_record.get("result")
    path = None
    if isinstance(result, dict):
        path = result.get("result_path")
    if not isinstance(path, str) or not path:
        path = os.path.join(run_record.get("run_dir", ""), "result.json")
    run_dir = run_record.get("run_dir", "")
    tx_stats = _coerce_tx_stats(getattr(backend, "last_tx_stats", None))
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError(f"result.json 顶层非 dict: {type(payload).__name__}")
        payload["tx_stats"] = tx_stats
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
    except Exception as exc:  # noqa: BLE001 - 观察面绝不反杀已完成的运行
        try:
            append_run_log(
                run_dir,
                "WARN",
                f"attach_tx_stats 补写失败（放弃，tx_stats 缺席≠sim-null）: "
                f"{type(exc).__name__}: {exc}",
                {"origin": "attach_tx_stats", "result_path": path},
            )
        except Exception:  # noqa: BLE001 - 留痕通道本身失败也不再外溢
            pass
