"""登记当前发射区间的起点或终点（start 或 stop）——进程内线程安全的单一状态（R173、R176）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def record_emission_span(edge: str, ts: float) -> None:
    """登记当前发射区间的起点或终点（start 或 stop）——进程内线程安全的单一状态（R173、R176）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:record_emission_span")
