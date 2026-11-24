"""真串口链等链路连通：逐帧取 KPI 帧到首帧有新发包为止，超时返回未连通；只消费帧、不发射、不落盘（R181）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

from typing import Iterator


def wait_for_link_ready(dut_iter: Iterator[dict], timeout_s: float = 20.0) -> dict:
    """真串口链等链路连通：逐帧取 KPI 帧到首帧有新发包为止，超时返回未连通；只消费帧、不发射、不落盘（R181）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:wait_for_link_ready")
