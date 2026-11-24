"""联合采集轮机读对账编排：配对 run、逐档暴露、每类配置数、标注 KPI 对账、日志轮数五项写成 JSON（R190）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def verify_capture_round(runs_root: str, capture_log_path: str, out_path: str) -> dict:
    """联合采集轮机读对账编排：配对 run、逐档暴露、每类配置数、标注 KPI 对账、日志轮数五项写成 JSON（R190）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:verify_capture_round")
