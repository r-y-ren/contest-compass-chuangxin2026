"""落盘 run 同构目录（kpi.csv、events.jsonl、result.json、scenario.yaml、recordings/），返回 run 目录（R183）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def write_probe_run_dir(out_dir: str, events: list[dict], kpi_rows: list[dict], scenario: dict) -> str:
    """落盘 run 同构目录（kpi.csv、events.jsonl、result.json、scenario.yaml、recordings/），返回 run 目录（R183）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:write_probe_run_dir")
