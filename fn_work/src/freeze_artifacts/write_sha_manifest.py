"""对目录下全部文件按路径排序算 sha256 写 SHA256SUMS，返回清单路径（R194）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

__all__ = ["MANIFEST_FILENAME", "write_sha_manifest"]

#: 清单文件名（与 GNU sha256sum -c 标准文件名一致）。
MANIFEST_FILENAME = "SHA256SUMS"
_CHUNK_BYTES = 65536


def _raise_walk_error(err: OSError) -> None:
    """os.walk 遇到不可读子目录时立即上抛 OSError，不静默跳过。"""
    raise err


def _sha256_file(path: Path) -> str:
    """分块计算单个文件的 SHA-256 十六进制摘要。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def write_sha_manifest(directory: str) -> str:
    """对目录下全部文件按路径排序算 sha256 写 SHA256SUMS，返回清单路径（R194）。

    输出格式为 ``<64-hex>  <relpath>\\n``（两个空格分隔，兼容 ``sha256sum -c``），
    清单自身（``SHA256SUMS``）不计入条目；目录不存在/非目录/不可读抛出 ``OSError``。
    """
    root = Path(directory)
    if not root.exists():
        raise FileNotFoundError(f"目录不存在: {directory}")
    if not root.is_dir():
        raise NotADirectoryError(f"路径非目录: {directory}")
    # 提前验证根目录可读性（不可读直接抛 PermissionError/OSError）
    os.listdir(root)

    entries: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root, onerror=_raise_walk_error):
        dirnames.sort()
        filenames.sort()
        base = Path(dirpath)
        for fname in filenames:
            full_path = base / fname
            rel_posix = full_path.relative_to(root).as_posix()
            if rel_posix == MANIFEST_FILENAME:
                continue
            if not full_path.is_file():
                continue
            # 换行会破坏 sha256sum -c 逐行格式，拒绝而非写出不可校验清单。
            if "\n" in rel_posix or "\r" in rel_posix:
                raise ValueError(
                    f"相对路径含换行，无法写入兼容 sha256sum -c 的清单: {rel_posix!r}"
                )
            entries.append((rel_posix, full_path))

    entries.sort(key=lambda item: item[0])
    lines = [f"{_sha256_file(path)}  {rel}\n" for rel, path in entries]

    manifest_path = root / MANIFEST_FILENAME
    manifest_path.write_text("".join(lines), encoding="utf-8", newline="\n")
    return str(manifest_path)
