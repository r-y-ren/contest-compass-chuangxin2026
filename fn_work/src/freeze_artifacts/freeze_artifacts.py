"""把工作模型与标定表复制为受跟踪副本并重算 SHA256SUMS（R194）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def freeze_artifacts(repo_root: str | None = None) -> dict:
    """把工作模型与标定表复制为受跟踪副本并重算 SHA256SUMS（R194）。repo_root 缺省按本文件位置上溯到仓库根（与当前目录无关）。"""
    raise NotImplementedError("unimplemented:fn:freeze_artifacts")
