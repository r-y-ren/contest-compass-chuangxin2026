"""read_scenario 行为测试（R103）：原文逐字返回、双后缀口径与错误如实上报。

用例名统一 test_read_scenario_ 前缀。
"""
from __future__ import annotations

import pytest

from src.read_scenario.read_scenario import read_scenario

#: 含注释/CRLF/行内空格的原文——读回必须逐字一致（不解析、不重排、不译换行）。
_RAW = (
    "# desc: 原样保留\r\n"
    "style: tone  # 行内注释\r\n"
    "fs: 1.0e6\r\n"
    "power_dbm: -20\r\n"
    "bands:\r\n"
    "  - [2400.0, 2483.5]\r\n"
    "shielded_box: true\r\n"
    "dut_scope: self_built\r\n"
)


def _write(path, text, encoding="utf-8"):
    path.write_bytes(text.encode(encoding))
    return path


def test_read_scenario_yaml_returns_exact_text(tmp_path):
    """① .yaml 命中：content 与落盘字节逐字一致（CRLF/注释/行内空格全保留）。"""
    _write(tmp_path / "tone_demo.yaml", _RAW)
    result = read_scenario(tmp_path, "tone_demo")
    assert result == {"name": "tone_demo", "content": _RAW}
    assert "\r\n" in result["content"]  # newline='' 未翻译换行


def test_read_scenario_yml_suffix_found(tmp_path):
    """② .yml 后缀与列表扫描同口径：只有 .yml 也能读到。"""
    _write(tmp_path / "legacy.yml", "style: sweep\nfs: 1000000\n")
    result = read_scenario(str(tmp_path), "legacy")
    assert result["content"] == "style: sweep\nfs: 1000000\n"


def test_read_scenario_yaml_preferred_when_both_suffixes(tmp_path):
    """③ 双后缀并存：.yaml 优先（确定性口径，文档登记）。"""
    _write(tmp_path / "both.yaml", "style: tone\n")
    _write(tmp_path / "both.yml", "style: sweep\n")
    assert read_scenario(tmp_path, "both")["content"] == "style: tone\n"


def test_read_scenario_empty_file_is_legal(tmp_path):
    """④ 空文件合法：content=''（读侧不替调用方判内容合法性）。"""
    _write(tmp_path / "empty.yaml", "")
    assert read_scenario(tmp_path, "empty") == {"name": "empty", "content": ""}


def test_read_scenario_missing_raises_filenotfound_naming_suffixes(tmp_path):
    """⑤ 缺失→FileNotFoundError，消息点名已查 .yaml/.yml（路由据此 404）。"""
    with pytest.raises(FileNotFoundError) as ei:
        read_scenario(tmp_path, "no_such")
    message = str(ei.value)
    assert "no_such" in message and ".yaml" in message and ".yml" in message


@pytest.mark.parametrize(
    "bad_name",
    ["", "   ", "../evil", "a/b", "a\\b", "demo.yaml", ".", "..", "\x00x", 123, None],
)
def test_read_scenario_invalid_name_rejected(tmp_path, bad_name):
    """⑥ 非法名（空/穿越/非纯 stem/NUL/非 str）→ValueError，不触文件读取。"""
    with pytest.raises(ValueError):
        read_scenario(tmp_path, bad_name)


def test_read_scenario_non_utf8_file_raises_unicode_decode_error(tmp_path):
    """⑦ 损坏文件（非 UTF-8）如实抛 UnicodeDecodeError，不做替换掩盖。"""
    (tmp_path / "broken.yaml").write_bytes(b"style: tone\n\xff\xfe\n")
    with pytest.raises(UnicodeDecodeError):
        read_scenario(tmp_path, "broken")


def test_read_scenario_invalid_scenario_dir_rejected():
    """⑧ scenario_dir 非 str/PathLike 或空→ValueError。"""
    for bad_dir in (None, 42, ""):
        with pytest.raises(ValueError):
            read_scenario(bad_dir, "x")


def test_read_scenario_accepts_pathlike_dir(tmp_path):
    """⑨ pathlib.Path 目录入参合法（os.fspath 口径）。"""
    _write(tmp_path / "p.yaml", "style: tone\n")
    assert read_scenario(tmp_path, "p")["content"] == "style: tone\n"
