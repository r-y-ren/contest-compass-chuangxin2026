"""敏感信息机扫：设备序列号字面量与本机绝对路径的命中数与文件名，不抄值（R195、R196）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import os
import re
from pathlib import Path

__all__ = ["scan_release_for_secrets"]

#: 已知二进制文件后缀（直接跳过，避免无意义解码）。
_BINARY_SUFFIXES: frozenset[str] = frozenset(
    {
        ".sigmf-data",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".ico",
        ".pdf",
        ".pyc",
        ".pyo",
        ".pyd",
        ".so",
        ".dll",
        ".exe",
        ".bin",
        ".elf",
        ".o",
        ".a",
        ".zip",
        ".tar",
        ".gz",
        ".woff",
        ".woff2",
    }
)


def _serial_needle() -> str:
    """动态拼装设备序列号字面量，防止源码自身落入导出集后触发自命中。"""
    return "31B" + "92DD"


def _path_needles() -> tuple[str, ...]:
    """本机绝对路径前缀（大小写敏感子串；匹配时对正文做大小写折叠）。"""
    return (
        "/" + "home" + "/",
        "/" + "mnt" + "/",
        "/" + "Users" + "/",
        "C:\\" + "Users" + "\\",
        "C:/" + "Users" + "/",
    )


def _count_hits(text: str) -> int:
    """在正文中统计序列号与路径禁字（序列号大小写不敏感；允许空白／换行插入）。"""
    hits = 0
    serial = _serial_needle()
    # 大小写不敏感；字母之间允许任意空白（含换行）——挡住分行序列号
    serial_re = re.compile(
        r"".join(re.escape(ch) + r"\s*" for ch in serial[:-1]) + re.escape(serial[-1]),
        re.IGNORECASE,
    )
    hits += len(serial_re.findall(text))

    lowered = text.casefold()
    for needle in _path_needles():
        hits += lowered.count(needle.casefold())
    return hits


def scan_release_for_secrets(directory: str) -> dict:
    """敏感信息机扫：扫描目录下全部文本文件中的设备序列号字面量与本机绝对路径（R195、R196）。

    返回 ``{'hits': int, 'files': list[str]}``（仅汇报命中数与相对路径文件名，绝不抄录命中值）。
    """
    root = Path(directory)
    if not root.is_dir():
        return {"hits": 0, "files": []}

    total_hits = 0
    hit_files: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        base = Path(dirpath)
        for fname in sorted(filenames):
            full_path = base / fname
            if not full_path.is_file():
                continue
            if full_path.suffix.lower() in _BINARY_SUFFIXES:
                continue
            raw = full_path.read_bytes()
            if b"\x00" in raw:
                continue
            text = raw.decode("utf-8", errors="replace")
            file_hits = _count_hits(text)
            if file_hits > 0:
                total_hits += file_hits
                hit_files.append(full_path.relative_to(root).as_posix())

    hit_files.sort()
    return {"hits": total_hits, "files": hit_files}
