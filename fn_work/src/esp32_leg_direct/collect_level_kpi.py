"""读本档窗内 KPI 帧并经 summarize_judge_window 汇总成事件体（R183）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

from typing import Iterator


def collect_level_kpi(dut_iter: Iterator[dict], window_s: float, span: dict | None) -> dict:
    """读本档窗内 KPI 帧并经 summarize_judge_window 汇总成事件体（R183）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:collect_level_kpi")
