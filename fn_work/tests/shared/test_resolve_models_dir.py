"""shared resolve_models_dir 单测（R107）：仓库根锚定 cwd 无关+repo_root 覆盖
+目录自动建+创建失败 OSError 透传。用例名统一 ``test_models_dir_`` 前缀
（`pytest -k models_dir` 发现——R107 核验命令真身：两 cwd 解析同值）。

被测实现口径见 src/shared/resolve_models_dir.py 模块 docstring
（锚定/覆盖/创建语义）。
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from src.shared.resolve_models_dir import resolve_models_dir

#: 仓库根（测试锚——与实现同源上溯：本文件 → shared → tests → fn_work → 仓库根）。
_REPO_ROOT = Path(__file__).resolve().parents[3]


def test_models_dir_anchored_absolute_under_repo():
    """① 缺省锚：返回绝对 Path，恰为仓库根下 fn_work/models（目录在位）。"""
    resolved = resolve_models_dir()
    assert isinstance(resolved, Path)
    assert resolved.is_absolute()
    assert resolved == _REPO_ROOT / "fn_work" / "models"
    assert resolved.is_dir()  # 目录自动建/既已在位


def test_models_dir_same_value_from_repo_and_fn_work_cwd(tmp_path, monkeypatch):
    """② R107 验收真身：从仓库根与 fn_work 两个 cwd 解析同值（cwd 无关）。"""
    from_repo_root = None
    from_fn_work = None
    monkeypatch.chdir(_REPO_ROOT)
    from_repo_root = resolve_models_dir()
    monkeypatch.chdir(_REPO_ROOT / "fn_work")
    from_fn_work = resolve_models_dir()
    assert from_repo_root == from_fn_work == _REPO_ROOT / "fn_work" / "models"


def test_models_dir_repo_root_override(tmp_path):
    """③ repo_root 覆盖生效：显式给根 → 根/fn_work/models（测试隔离锚，
    不触碰真目录）；str 与 Path 两形态同值。"""
    by_path = resolve_models_dir(repo_root=tmp_path)
    by_str = resolve_models_dir(repo_root=str(tmp_path))
    assert by_path == by_str == tmp_path / "fn_work" / "models"
    assert by_path.is_dir()  # 覆盖锚下目录同样自动建


def test_models_dir_creates_missing_directory(tmp_path):
    """④ 目录不存在时创建（多层父目录一并建——makedirs exist_ok 口径）；
    已存在时幂等不炸。"""
    target = tmp_path / "deep" / "repo" / "fn_work" / "models"
    assert not target.exists()
    first = resolve_models_dir(repo_root=tmp_path / "deep" / "repo")
    second = resolve_models_dir(repo_root=tmp_path / "deep" / "repo")
    assert first == second == target and target.is_dir()


def test_models_dir_creation_failure_oserror_propagates(tmp_path):
    """⑤ 创建失败 → OSError 族透传不包装：根路径被普通文件占用 →
    NotADirectoryError（OSError 子类）原样上抛。"""
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir", encoding="utf-8")
    with pytest.raises(OSError):
        resolve_models_dir(repo_root=blocker)
