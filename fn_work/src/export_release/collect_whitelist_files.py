"""按白名单收集文件清单（相对路径与字节数；R196）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import os
from pathlib import Path

__all__ = ["EXCLUDED_DIR_NAMES", "EXCLUDED_FILE_SUFFIXES", "collect_whitelist_files"]

#: 目录树遍历时无条件跳过的环境/缓存/工具目录名。
EXCLUDED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".venv",
        "venv",
        ".v2c",
        "__pycache__",
        ".pytest_cache",
        ".git",
        ".pio",
        "node_modules",
        ".mypy_cache",
        ".ruff_cache",
        ".tmp",
        ".flow",
    }
)

#: 遍历时无条件跳过的编译缓存与系统杂项文件后缀/文件名。
EXCLUDED_FILE_SUFFIXES: frozenset[str] = frozenset({".pyc", ".pyo", ".pyd"})
_EXCLUDED_FILE_NAMES: frozenset[str] = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})

#: 相对仓库根的禁用顶层/工作子目录前缀（防止误导出文档、运行记录、原始模型表等）。
#: 注：仅按仓库相对路径前缀匹配，避免误伤 tests/fixtures/runs 等测试夹具。
_EXCLUDED_ROOT_PREFIXES: tuple[str, ...] = (
    "fn_docs",
    "runs",
    "dist",
    "build",
    "fn_work/fn_docs",
    "fn_work/runs",
    "fn_work/dataset",
    "fn_work/models",
    "fn_work/calibrations",
)


def _raise_walk_error(err: OSError) -> None:
    """os.walk 遇到不可读子目录时立即上抛，不静默漏收。"""
    raise err


def _is_excluded_rel(rel_posix: str) -> bool:
    """判断仓库相对 POSIX 路径是否命中禁用前缀。"""
    return any(
        rel_posix == prefix or rel_posix.startswith(prefix + "/")
        for prefix in _EXCLUDED_ROOT_PREFIXES
    )


def _is_excluded_file(path: Path, rel_posix: str) -> bool:
    """判断单个文件是否应按后缀、杂项文件名或禁用前缀排除。"""
    if path.name in _EXCLUDED_FILE_NAMES or path.suffix in EXCLUDED_FILE_SUFFIXES:
        return True
    return _is_excluded_rel(rel_posix)


def collect_whitelist_files(repo_root: str, whitelist: list[str]) -> list[dict]:
    """按白名单收集文件清单（相对路径与字节数；R196）。

    白名单内任一条目不存在即抛 ``FileNotFoundError``；越界路径抛 ``ValueError``；
    返回按 ``path`` 排序的 ``[{'path': rel_posix, 'size': int}, ...]``。
    """
    root = Path(repo_root).resolve()
    if not root.exists():
        raise FileNotFoundError(f"仓库根目录不存在: {repo_root}")
    if not root.is_dir():
        raise NotADirectoryError(f"仓库根路径非目录: {repo_root}")

    collected: dict[str, int] = {}
    for raw_entry in whitelist:
        if not isinstance(raw_entry, str) or not raw_entry.strip():
            raise ValueError(f"白名单条目须为非空相对路径字符串，收到: {raw_entry!r}")
        entry_path = Path(raw_entry)
        if entry_path.is_absolute():
            raise ValueError(f"白名单条目须为相对路径，收到绝对路径: {raw_entry!r}")
        candidate = (root / entry_path).resolve()
        try:
            rel_entry = candidate.relative_to(root).as_posix()
        except ValueError as exc:
            raise ValueError(f"白名单条目越出仓库根: {raw_entry!r}") from exc

        if not candidate.exists():
            raise FileNotFoundError(f"白名单条目不存在: {raw_entry}")

        if candidate.is_file():
            if not _is_excluded_file(candidate, rel_entry):
                collected[rel_entry] = candidate.stat().st_size
            continue

        if not candidate.is_dir():
            raise ValueError(f"白名单条目既非普通文件亦非目录: {raw_entry}")

        for dirpath, dirnames, filenames in os.walk(candidate, onerror=_raise_walk_error):
            base = Path(dirpath)
            base_rel = base.relative_to(root).as_posix()
            kept_dirs: list[str] = []
            for dname in sorted(dirnames):
                if dname in EXCLUDED_DIR_NAMES:
                    continue
                sub_rel = f"{base_rel}/{dname}" if base_rel != "." else dname
                if _is_excluded_rel(sub_rel):
                    continue
                kept_dirs.append(dname)
            dirnames[:] = kept_dirs

            for fname in sorted(filenames):
                full_path = base / fname
                if not full_path.is_file():
                    continue
                rel_posix = full_path.relative_to(root).as_posix()
                if _is_excluded_file(full_path, rel_posix):
                    continue
                collected[rel_posix] = full_path.stat().st_size

    return [{"path": rel, "size": collected[rel]} for rel in sorted(collected)]
