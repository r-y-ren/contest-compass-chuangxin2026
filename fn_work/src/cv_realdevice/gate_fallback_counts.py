"""门控回退统计：六类 fallback_full 条数与在库模型对训练集的 in-sample 命中数（R186）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def gate_fallback_counts(index_path: str, model_path: str | None = None) -> dict:
    """门控回退统计：六类 fallback_full 条数与在库模型对训练集的 in-sample 命中数（R186）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:gate_fallback_counts")
