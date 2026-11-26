"""freeze_artifacts 与 write_sha_manifest 单元测试（R194）。"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from src.freeze_artifacts import freeze_artifacts as freeze_mod
from src.freeze_artifacts.__main__ import main as freeze_main
from src.freeze_artifacts.freeze_artifacts import (
    REQUIRED_CALIBRATIONS,
    REQUIRED_MODELS,
    freeze_artifacts,
)
from src.freeze_artifacts.write_sha_manifest import (
    MANIFEST_FILENAME,
    write_sha_manifest,
)


def _seed_working_repo(root: Path) -> None:
    """在临时仓库根写入 R194 所需的 3 个模型与 2 个标定表。"""
    models_dir = root / "fn_work" / "models"
    cals_dir = root / "fn_work" / "calibrations"
    models_dir.mkdir(parents=True, exist_ok=True)
    cals_dir.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED_MODELS:
        (models_dir / name).write_text(
            json.dumps({"model": name, "n_samples": 26}), encoding="utf-8"
        )
    for name in REQUIRED_CALIBRATIONS:
        (cals_dir / name).write_text(
            json.dumps({"calibration": name, "status": "ok"}), encoding="utf-8"
        )


def test_write_sha_manifest_sorted_format_and_excludes_self(tmp_path: Path):
    """清单按相对路径排序、采用 sha256sum -c 双空格格式且排除 SHA256SUMS 自身。"""
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "two.txt").write_bytes(b"beta")
    (tmp_path / "a.txt").write_bytes(b"alpha")
    # 预先放入旧 SHA256SUMS，确认不会被计入清单条目
    (tmp_path / MANIFEST_FILENAME).write_text("stale\n", encoding="utf-8")

    manifest_path = Path(write_sha_manifest(str(tmp_path)))
    assert manifest_path == tmp_path / MANIFEST_FILENAME

    lines = manifest_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert lines[0] == f"{hashlib.sha256(b'alpha').hexdigest()}  a.txt"
    assert lines[1] == f"{hashlib.sha256(b'beta').hexdigest()}  b/two.txt"

    if shutil.which("sha256sum"):
        proc = subprocess.run(
            ["sha256sum", "-c", MANIFEST_FILENAME],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr


def test_write_sha_manifest_empty_dir_and_missing_dir_errors(tmp_path: Path):
    """空目录写出空清单；不存在或非目录路径抛出 OSError。"""
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    manifest_path = Path(write_sha_manifest(str(empty_dir)))
    assert manifest_path.read_text(encoding="utf-8") == ""

    with pytest.raises(OSError):
        write_sha_manifest(str(tmp_path / "missing"))

    not_a_dir = tmp_path / "plain.txt"
    not_a_dir.write_text("x", encoding="utf-8")
    with pytest.raises(OSError):
        write_sha_manifest(str(not_a_dir))


def test_write_sha_manifest_unreadable_dir_raises_oserror(tmp_path: Path):
    """不可读目录直接上抛 OSError（root 环境下跳过）。"""
    if os.geteuid() == 0:
        pytest.skip("root 进程不受 chmod 000 读权限限制")
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "secret.json").write_text("{}", encoding="utf-8")
    locked.chmod(0o000)
    try:
        with pytest.raises(OSError):
            write_sha_manifest(str(locked))
    finally:
        locked.chmod(0o755)


def test_freeze_artifacts_copies_all_required_files_and_manifest(tmp_path: Path):
    """正常冻结：5 个工作产物进入 artifacts/ 且 SHA256SUMS 逐字节吻合。"""
    _seed_working_repo(tmp_path)

    result = freeze_artifacts(repo_root=str(tmp_path))

    artifacts_dir = tmp_path / "fn_work" / "artifacts"
    assert Path(result["artifacts_dir"]) == artifacts_dir
    assert Path(result["manifest_path"]) == artifacts_dir / MANIFEST_FILENAME
    assert result["count"] == 5
    assert result["models"] == sorted(REQUIRED_MODELS)
    assert result["calibrations"] == sorted(REQUIRED_CALIBRATIONS)

    for name in REQUIRED_MODELS:
        src_bytes = (tmp_path / "fn_work" / "models" / name).read_bytes()
        dst_bytes = (artifacts_dir / "models" / name).read_bytes()
        assert dst_bytes == src_bytes
    for name in REQUIRED_CALIBRATIONS:
        src_bytes = (tmp_path / "fn_work" / "calibrations" / name).read_bytes()
        dst_bytes = (artifacts_dir / "calibrations" / name).read_bytes()
        assert dst_bytes == src_bytes

    manifest_lines = (artifacts_dir / MANIFEST_FILENAME).read_text(encoding="utf-8").splitlines()
    assert len(manifest_lines) == 5
    paths_in_manifest = [line.split("  ", 1)[1] for line in manifest_lines]
    assert paths_in_manifest == sorted(
        [f"calibrations/{n}" for n in REQUIRED_CALIBRATIONS]
        + [f"models/{n}" for n in REQUIRED_MODELS]
    )


def test_freeze_artifacts_missing_source_fails_atomically(tmp_path: Path):
    """缺任一必需源文件时原子拒绝，不落任何半截副本到 artifacts/。"""
    _seed_working_repo(tmp_path)
    (tmp_path / "fn_work" / "models" / "style_classifier_sim.json").unlink()

    with pytest.raises(FileNotFoundError, match="style_classifier_sim.json"):
        freeze_artifacts(repo_root=str(tmp_path))

    assert not (tmp_path / "fn_work" / "artifacts").exists()


def test_freeze_artifacts_preserves_existing_artifacts_on_failure(tmp_path: Path):
    """已有 artifacts/ 时若再次冻结失败，原有 artifacts/ 保持完整不被破坏。"""
    _seed_working_repo(tmp_path)
    freeze_artifacts(repo_root=str(tmp_path))
    manifest_before = (
        tmp_path / "fn_work" / "artifacts" / MANIFEST_FILENAME
    ).read_bytes()

    (tmp_path / "fn_work" / "calibrations" / "relative_gain.json").unlink()
    with pytest.raises(FileNotFoundError, match="relative_gain.json"):
        freeze_artifacts(repo_root=str(tmp_path))

    assert (
        tmp_path / "fn_work" / "artifacts" / MANIFEST_FILENAME
    ).read_bytes() == manifest_before


def test_freeze_artifacts_default_repo_root_ignores_cwd(tmp_path: Path, monkeypatch):
    """缺省 repo_root 锚定 __file__ 上溯根，不受当前工作目录影响。"""
    monkeypatch.chdir(tmp_path)
    expected_root = Path(freeze_mod.__file__).resolve().parents[3]
    assert freeze_mod._DEFAULT_REPO_ROOT == expected_root


def test_freeze_artifacts_cli_module_invocation(tmp_path: Path):
    """CLI `python -m src.freeze_artifacts` 与 main()：成功返回 0，缺源返回非零。"""
    _seed_working_repo(tmp_path)
    assert freeze_main(["--repo-root", str(tmp_path)]) == 0
    assert (tmp_path / "fn_work" / "artifacts" / MANIFEST_FILENAME).is_file()

    (tmp_path / "fn_work" / "models" / "demo.json").unlink()
    assert freeze_main(["--repo-root", str(tmp_path)]) != 0

    fn_work_dir = Path(__file__).resolve().parents[2]
    proc = subprocess.run(
        [sys.executable, "-m", "src.freeze_artifacts", "--repo-root", str(tmp_path)],
        cwd=str(fn_work_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert "ERR" in proc.stderr
