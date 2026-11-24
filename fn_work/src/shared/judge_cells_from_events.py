"""由事件列表生成逐档格单元（judge_window 事件→格数据与 skipped 计数；纯函数，R177、R189）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def judge_cells_from_events(events: list[dict]) -> dict:
    """由事件列表生成逐档格单元（judge_window 事件→格数据与 skipped 计数；纯函数，R177、R189）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:judge_cells_from_events")
