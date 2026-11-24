"""逐档 KPI 并入标注：按档序号把 judge_window 事件挂到标注上，返回（标注列表, 未能配对的标注数）（纯函数，R189）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def attach_kpi_to_annotations(annotations: list[dict], events: list[dict]) -> tuple[list[dict], int]:
    """逐档 KPI 并入标注：按档序号把 judge_window 事件挂到标注上，返回（标注列表, 未能配对的标注数）（纯函数，R189）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:attach_kpi_to_annotations")
