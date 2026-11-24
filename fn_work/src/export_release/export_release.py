"""精简发布仓导出编排：白名单收集、敏感信息机扫、写发布目录与 MANIFEST（R196）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def export_release(repo_root: str | None = None, out_dir: str | None = None) -> dict:
    """精简发布仓导出编排：白名单收集、敏感信息机扫、写发布目录与 MANIFEST（R196）。repo_root 缺省按本文件位置上溯到仓库根（与当前目录无关），out_dir 缺省取 <仓库根>/dist/release。"""
    raise NotImplementedError("unimplemented:fn:export_release")
