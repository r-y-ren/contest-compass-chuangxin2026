"""录音级自助区间：准确率与宏 F1 的 95% 区间（固定种子，R186）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def bootstrap_interval(correct: list[bool], truth: list[str], resamples: int = 2000, seed: int = 0) -> dict:
    """录音级自助区间：准确率与宏 F1 的 95% 区间（固定种子，R186）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:bootstrap_interval")
