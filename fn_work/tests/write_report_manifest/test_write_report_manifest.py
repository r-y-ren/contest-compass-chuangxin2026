"""write_report_manifest 单测（R105-B′）：list[int] 形状、升序去重、空清单、
``{"version": 1, "derived_lines": [...]}`` 形状、原子写与失败清理。"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import src.write_report_manifest.write_report_manifest as manifest_module
from src.write_report_manifest.write_report_manifest import write_report_manifest


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_write_report_manifest_valid_roundtrip(tmp_path):
    """合法行号 → JSON 落盘、返回路径、version/derived_lines 形状固定。"""
    out = tmp_path / "report_derived.json"
    returned = write_report_manifest([24, 26, 27], out)

    assert returned == str(out)
    assert out.is_file()
    assert _load(out) == {"version": 1, "derived_lines": [24, 26, 27]}


def test_write_report_manifest_sorts_and_dedupes(tmp_path):
    """乱序/重复行号 → 升序去重后落盘。"""
    out = tmp_path / "report_derived.json"
    write_report_manifest([27, 24, 24, 26], out)

    assert _load(out) == {"version": 1, "derived_lines": [24, 26, 27]}


def test_write_report_manifest_empty_list_valid(tmp_path):
    """空清单合法：写空 derived_lines（清单存在=生成代次戳）。"""
    out = tmp_path / "report_derived.json"
    write_report_manifest([], out)

    assert out.is_file()
    assert _load(out) == {"version": 1, "derived_lines": []}


def test_write_report_manifest_pathlike_out_path(tmp_path):
    """os.PathLike 输出路径 → 返回 str 路径。"""
    out = tmp_path / "report_derived.json"
    returned = write_report_manifest([], Path(out))

    assert returned == str(out)
    assert isinstance(returned, str)


def test_write_report_manifest_atomic_replace_in_same_dir(tmp_path, monkeypatch):
    """原子写：临时文件与目标同目录，最终经 os.replace 落到目标路径。"""
    out = tmp_path / "report_derived.json"
    calls: list[tuple[str, str]] = []
    real_replace = os.replace

    def _record(src, dst):
        calls.append((str(src), str(dst)))
        assert os.path.dirname(str(src)) == str(tmp_path)
        return real_replace(src, dst)

    monkeypatch.setattr(manifest_module.os, "replace", _record)
    write_report_manifest([26], out)

    assert len(calls) == 1
    assert calls[0][1] == str(out)
    assert out.is_file()
    assert list(tmp_path.glob(".report_derived.*.tmp")) == []


@pytest.mark.parametrize(
    "bad_lines",
    [
        None,
        26,
        "26",
        {"derived_lines": [26]},
        [None],
        [26.0],
        ["26"],
        [True],
        [0],
        [-1],
        [[26]],
    ],
)
def test_write_report_manifest_invalid_shape_rejected(tmp_path, bad_lines):
    """形状非法 → ValueError，且不产生目标文件/临时件。"""
    out = tmp_path / "report_derived.json"
    with pytest.raises(ValueError):
        write_report_manifest(bad_lines, out)

    assert not out.exists()
    assert list(tmp_path.glob(".report_derived.*.tmp")) == []


def test_write_report_manifest_replace_failure_cleans_temp_and_keeps_old(
    tmp_path, monkeypatch
):
    """os.replace 失败 → OSError；临时件清理、既有目标文件不被破坏。"""
    out = tmp_path / "report_derived.json"
    out.write_text('{"old": true}', encoding="utf-8")

    def _boom(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr(manifest_module.os, "replace", _boom)
    with pytest.raises(OSError, match="replace failed"):
        write_report_manifest([26], out)

    assert out.read_text(encoding="utf-8") == '{"old": true}'
    assert list(tmp_path.glob(".report_derived.*.tmp")) == []


def test_write_report_manifest_serialize_failure_cleans_temp(tmp_path, monkeypatch):
    """JSON 序列化失败 → OSError + 临时件清理。"""
    out = tmp_path / "report_derived.json"

    def _boom(payload, handle, **kwargs):
        raise TypeError("not serializable")

    monkeypatch.setattr(manifest_module.json, "dump", _boom)
    with pytest.raises(OSError, match="写入派生值清单失败"):
        write_report_manifest([26], out)

    assert not out.exists()
    assert list(tmp_path.glob(".report_derived.*.tmp")) == []


def test_write_report_manifest_missing_parent_is_oserror(tmp_path):
    """目标目录不存在 → OSError（不虚构目录/临时件）。"""
    out = tmp_path / "missing" / "report_derived.json"
    with pytest.raises(OSError):
        write_report_manifest([], out)

    assert not out.exists()
