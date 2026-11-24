"""写 MANIFEST.txt：文件清单、白名单外文件数、敏感命中数、导出时间与提交号，返回清单路径（R196）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations


def write_release_manifest(out_dir: str, files: list[dict], checks: dict) -> str:
    """写 MANIFEST.txt：文件清单、白名单外文件数、敏感命中数、导出时间与提交号，返回清单路径（R196）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:write_release_manifest")
