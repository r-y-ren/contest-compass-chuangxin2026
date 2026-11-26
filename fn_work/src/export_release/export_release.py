"""精简发布仓导出编排：白名单收集、敏感信息机扫、写发布目录与 MANIFEST（R196）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .collect_whitelist_files import collect_whitelist_files
from .scan_release_for_secrets import scan_release_for_secrets
from .write_release_manifest import MANIFEST_FILENAME, write_release_manifest

__all__ = ["DEFAULT_WHITELIST", "OPTIONAL_ARTIFACTS_ENTRY", "export_release"]

#: 缺省仓库根：本文件上溯（export_release → src → fn_work → repo_root），与 cwd 无关。
_DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[3]

#: R196 发布白名单（相对仓库根；样例回放数据位于 fn_work/tests/fixtures/sample_replay/ 内）。
DEFAULT_WHITELIST: tuple[str, ...] = (
    "fn_work/src",
    "fn_work/firmware",
    "fn_work/scenarios",
    "fn_work/tests",
    "fn_work/requirements.txt",
    "fn_work/pytest.ini",
    "README.en.md",
    "LICENSE",
    "LICENSE-DATA",
)

#: R194 冻结产物目录（仓库中存在时一并纳入导出白名单）。
OPTIONAL_ARTIFACTS_ENTRY = "fn_work/artifacts"


def _resolve_git_commit(repo_root: Path) -> str:
    """尽力读取仓库 HEAD 提交号，非 git 目录或命令不可用时返回 'unknown'。"""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if proc.returncode != 0:
        return "unknown"
    return proc.stdout.strip() or "unknown"


def _list_exported_relpaths(out_dir: Path) -> set[str]:
    """枚举导出目录中除 MANIFEST.txt 外的全部实际文件相对 POSIX 路径。"""
    actual: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(out_dir):
        dirnames.sort()
        base = Path(dirpath)
        for fname in filenames:
            full_path = base / fname
            if not full_path.is_file():
                continue
            rel = full_path.relative_to(out_dir).as_posix()
            if rel == MANIFEST_FILENAME:
                continue
            actual.add(rel)
    return actual


def _is_path_under(child: Path, parent: Path) -> bool:
    """判断 child 是否等于 parent 或其子路径（经 resolve）。"""
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _assert_safe_export_target(root: Path, target: Path, files: list[dict]) -> None:
    """拒绝会毁掉白名单源文件或误清空无关目录的输出路径。

    - 输出不可是仓库根或其父目录；
    - 清空 target 前，任一白名单源路径不得位于 target 之下（防 rmtree 删源）；
    - 已存在的非空目录仅允许覆盖「上一份发布」（含 MANIFEST.txt），避免误删无关内容。
    """
    if target == root or target in root.parents:
        raise ValueError(f"输出目录不可指向仓库根或其父目录: {target}")

    for item in files:
        src = (root / item["path"]).resolve()
        if _is_path_under(src, target):
            raise ValueError(
                f"输出目录与白名单源路径重叠，拒绝清空以免毁掉源文件: "
                f"out_dir={target} 覆盖 {src}"
            )

    if not target.exists():
        return
    if not target.is_dir():
        raise ValueError(f"输出路径已存在且不是目录: {target}")
    children = list(target.iterdir())
    if not children:
        return
    if (target / MANIFEST_FILENAME).is_file():
        return
    raise ValueError(
        f"输出目录已存在且非空、亦非上一份发布（缺 {MANIFEST_FILENAME}），"
        f"拒绝清空以免误删: {target}"
    )


def export_release(repo_root: str | None = None, out_dir: str | None = None) -> dict:
    """精简发布仓导出编排：白名单收集、敏感信息机扫、写发布目录与 MANIFEST（R196）。

    repo_root 缺省按本文件位置上溯到仓库根（与当前目录无关），
    out_dir 缺省取 ``<仓库根>/dist/release``。
    """
    root = Path(repo_root).resolve() if repo_root is not None else _DEFAULT_REPO_ROOT
    target = (
        Path(out_dir).resolve()
        if out_dir is not None
        else (root / "dist" / "release").resolve()
    )

    whitelist = list(DEFAULT_WHITELIST)
    if (root / OPTIONAL_ARTIFACTS_ENTRY).exists():
        whitelist.append(OPTIONAL_ARTIFACTS_ENTRY)

    files = collect_whitelist_files(str(root), whitelist)
    _assert_safe_export_target(root, target, files)

    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)

    for item in files:
        rel = item["path"]
        src_path = root / rel
        dst_path = target / rel
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dst_path)

    expected_paths = {item["path"] for item in files}
    actual_paths = _list_exported_relpaths(target)
    out_of_whitelist_files = sorted(actual_paths - expected_paths)
    out_of_whitelist_count = len(out_of_whitelist_files)

    secret_scan = scan_release_for_secrets(str(target))
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    commit = _resolve_git_commit(root)

    checks = {
        "out_of_whitelist_count": out_of_whitelist_count,
        "out_of_whitelist_files": out_of_whitelist_files,
        "secret_hits": int(secret_scan["hits"]),
        "secret_files": list(secret_scan["files"]),
        "timestamp": timestamp,
        "commit": commit,
    }
    manifest_path = write_release_manifest(str(target), files, checks)

    ok = out_of_whitelist_count == 0 and int(secret_scan["hits"]) == 0
    return {
        "ok": ok,
        "repo_root": str(root),
        "out_dir": str(target),
        "manifest_path": manifest_path,
        "file_count": len(files),
        "files": files,
        "out_of_whitelist_count": out_of_whitelist_count,
        "out_of_whitelist_files": out_of_whitelist_files,
        "secret_hits": int(secret_scan["hits"]),
        "secret_files": list(secret_scan["files"]),
        "commit": commit,
        "timestamp": timestamp,
    }
