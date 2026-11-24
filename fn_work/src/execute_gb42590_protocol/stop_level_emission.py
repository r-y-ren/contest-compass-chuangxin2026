"""停本档发射并取发射终点：置停旗、join、上抛 worker 异常、登记终点、撤看门狗（幂等，R173）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def stop_level_emission(handle: dict | None) -> dict:
    """停本档发射并取发射终点：置停旗、join、上抛 worker 异常、登记终点、撤看门狗（幂等，R173）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:stop_level_emission")
