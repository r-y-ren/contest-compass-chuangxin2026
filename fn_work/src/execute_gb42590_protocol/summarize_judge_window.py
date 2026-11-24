"""把一个判据窗的样本汇总为 judge_window 事件体（帧数、可判帧、发包与丢包、均值、暴露帧、区间、可比性、发射起止；纯函数，R176）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def summarize_judge_window(samples: list[dict], level: dict, span: dict | None, min_judged: int, mode: str = "burst") -> dict:
    """把一个判据窗的样本汇总为 judge_window 事件体（帧数、可判帧、发包与丢包、均值、暴露帧、区间、可比性、发射起止；纯函数，R176）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:summarize_judge_window")
