"""发射区间→样本跨度：由发射起止与录制窗口起点换算 sample_start 与 sample_count，并标标注质量（纯函数，R188）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def annotation_span_from_tx(tx_start_ts: float, tx_stop_ts: float, recording_start_ts: float, sample_rate: float, energy_ratio: float) -> dict:
    """发射区间→样本跨度：由发射起止与录制窗口起点换算 sample_start 与 sample_count，并标标注质量（纯函数，R188）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:annotation_span_from_tx")
