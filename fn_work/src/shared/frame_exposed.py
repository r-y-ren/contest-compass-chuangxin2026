"""帧是否暴露：帧时间区间与发射区间有重叠即 True（纯函数，R176）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def frame_exposed(frame_ts: float | None, prev_frame_ts: float | None, span: dict | None, mode: str = "burst") -> bool:
    """帧是否暴露：帧时间区间与发射区间有重叠即 True（纯函数，R176）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:frame_exposed")
