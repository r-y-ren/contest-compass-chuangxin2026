"""读取当前发射区间（record_emission_span 的只读入口：返回 dict 副本或 None）——R173、R176——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def current_emission_span() -> dict | None:
    """读取当前发射区间（返回 {tx_start_ts, tx_stop_ts} 副本或 None；详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:current_emission_span")
