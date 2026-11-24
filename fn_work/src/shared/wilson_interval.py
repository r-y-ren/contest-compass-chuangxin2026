"""Wilson 得分区间：命中数 k 与样本数 n 的置信区间，n=0 得 [None, None]（纯函数，R176、R177）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def wilson_interval(k: int, n: int, confidence: float = 0.95) -> list[float | None]:
    """Wilson 得分区间：命中数 k 与样本数 n 的置信区间，n=0 得 [None, None]（纯函数，R176、R177）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:wilson_interval")
