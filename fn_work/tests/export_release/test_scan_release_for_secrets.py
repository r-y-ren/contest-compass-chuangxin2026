"""scan_release_for_secrets：R195 机扫正负例（序列号大小写／分行、本机路径变体）。"""
from __future__ import annotations

from pathlib import Path

from src.export_release.scan_release_for_secrets import scan_release_for_secrets


def _write(root: Path, rel: str, body: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def test_scan_clean_tree_zero_hits(tmp_path: Path) -> None:
    _write(tmp_path, "README.md", "no secrets here\n")
    assert scan_release_for_secrets(str(tmp_path)) == {"hits": 0, "files": []}


def test_scan_hits_uppercase_serial_and_home(tmp_path: Path) -> None:
    # 动态拼装，避免测试源自身被扫到时依赖字面量形态
    serial = "31B" + "92DD"
    _write(tmp_path, "a.txt", f"device {serial} at /" + "home" + "/alice\n")
    res = scan_release_for_secrets(str(tmp_path))
    assert res["hits"] >= 2
    assert res["files"] == ["a.txt"]


def test_scan_hits_lowercase_serial(tmp_path: Path) -> None:
    _write(tmp_path, "lower.txt", "serial=" + ("31B" + "92DD").lower() + "\n")
    res = scan_release_for_secrets(str(tmp_path))
    assert res["hits"] >= 1
    assert "lower.txt" in res["files"]


def test_scan_hits_split_serial_across_newline(tmp_path: Path) -> None:
    s = "31B" + "92DD"
    _write(tmp_path, "split.txt", s[:3] + "\n" + s[3:] + "\n")
    res = scan_release_for_secrets(str(tmp_path))
    assert res["hits"] >= 1
    assert "split.txt" in res["files"]


def test_scan_hits_users_and_windows_paths(tmp_path: Path) -> None:
    _write(tmp_path, "u.txt", "/" + "Users" + "/bob/project\n")
    _write(tmp_path, "w.txt", "C:\\" + "Users" + "\\bob\\x\n")
    _write(tmp_path, "w2.txt", "C:/" + "Users" + "/bob/y\n")
    res = scan_release_for_secrets(str(tmp_path))
    assert res["hits"] >= 3
    assert set(res["files"]) == {"u.txt", "w.txt", "w2.txt"}


def test_scan_skips_nul_binary(tmp_path: Path) -> None:
    # 字节级拼接，避免测试源码出现连续序列号字面量被导出集机扫误伤
    (tmp_path / "blob.bin").write_bytes(b"31B" + b"92DD" + b"\x00more")
    assert scan_release_for_secrets(str(tmp_path)) == {"hits": 0, "files": []}
