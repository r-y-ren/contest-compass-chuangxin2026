"""把一条录音裁成只含标注窗的 SigMF 对（前后各留余量，标注与样本序号相应平移；R197）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def trim_to_annotations(src_meta: str, src_data: str, dst_meta: str, dst_data: str, margin_s: float = 0.1) -> dict:
    """把一条录音裁成只含标注窗的 SigMF 对（前后各留余量，标注与样本序号相应平移；R197）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:trim_to_annotations")
