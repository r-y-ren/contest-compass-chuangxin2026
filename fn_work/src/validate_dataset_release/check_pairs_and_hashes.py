"""逐条核对 meta 与 data 成对、文件 sha256 与 SHA256SUMS 一致（R197）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def check_pairs_and_hashes(dataset_dir: str) -> dict:
    """逐条核对 meta 与 data 成对、文件 sha256 与 SHA256SUMS 一致（R197）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:check_pairs_and_hashes")
