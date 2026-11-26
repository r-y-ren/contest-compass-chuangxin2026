"""短文数字复算：按“数字→命令”对照表逐行执行并比对期望值，输出逐行结果（R199）——重写规约与签名意图详见 fn_docs/responsibility.md。

读入 TSV 对照表（``label\\tcommand\\texpected``，跳过空行、``#`` 注释行与可选表头行
``label\\tcommand\\texpected``），在仓库根目录下逐行执行 shell 命令并比对输出，
不因单行失败中断其余行。任一行失败或总行数为 0 时汇总 ``passed=False``。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

__all__ = ["verify_note_numbers"]

#: 仓库根目录（``fn_work/src/verify_note_numbers/verify_note_numbers.py`` 向上 4 层）。
_REPO_ROOT = Path(__file__).resolve().parents[3]

#: 单行命令超时上限（秒），防止异常命令挂死整个核验流程。
_COMMAND_TIMEOUT_S = 30.0

#: 允许跳过的文件首行表头三列。
_HEADER_COLS = ("label", "command", "expected")


def _parse_trace_rows(trace_file: Path) -> list[tuple[str, str, str]]:
    """解析 TSV 对照表，返回 ``[(label, command, expected), ...]``。"""
    text = trace_file.read_text(encoding="utf-8")
    rows: list[tuple[str, str, str]] = []
    saw_data_or_header = False

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or raw_line.lstrip().startswith("#"):
            continue
        parts = raw_line.split("\t")
        if len(parts) != 3:
            raise ValueError(
                f"对照表第 {line_no} 行格式错误（需 3 列制表符分隔 label\\tcommand\\texpected），"
                f"实际 {len(parts)} 列: {raw_line!r}"
            )
        label, command, expected = (col.strip() for col in parts)
        if not saw_data_or_header and (label, command, expected) == _HEADER_COLS:
            saw_data_or_header = True
            continue
        saw_data_or_header = True
        if not label or not command:
            raise ValueError(
                f"对照表第 {line_no} 行存在空 label 或空 command: {raw_line!r}"
            )
        rows.append((label, command, expected))

    return rows


def _run_trace_row(
    label: str, command: str, expected: str, cwd: Path
) -> dict:
    """在 ``cwd`` 下执行单行命令并与 ``expected`` 逐字比对（去首尾空白）。"""
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=_COMMAND_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return {
            "label": label,
            "command": command,
            "expected": expected,
            "actual": "",
            "returncode": -1,
            "passed": False,
            "stderr": f"command timed out after {_COMMAND_TIMEOUT_S}s",
        }

    actual = proc.stdout.strip()
    passed = proc.returncode == 0 and actual == expected
    return {
        "label": label,
        "command": command,
        "expected": expected,
        "actual": actual,
        "returncode": proc.returncode,
        "passed": passed,
        "stderr": proc.stderr.strip(),
    }


def verify_note_numbers(trace_path: str) -> dict:
    """短文数字复算：按“数字→命令”对照表逐行执行并比对期望值，输出逐行结果（R199）（详见 fn_docs/responsibility.md）。"""
    if isinstance(trace_path, os.PathLike):
        trace_path = os.fspath(trace_path)
    if not isinstance(trace_path, str) or not trace_path.strip():
        raise ValueError(f"trace_path 须为非空路径字符串，实际为 {trace_path!r}")

    trace_file = Path(trace_path)
    if not trace_file.is_file():
        raise FileNotFoundError(f"对照表文件不存在: {trace_path}")

    entries = _parse_trace_rows(trace_file)
    rows = [
        _run_trace_row(label, command, expected, _REPO_ROOT)
        for label, command, expected in entries
    ]

    total = len(rows)
    n_passed = sum(1 for row in rows if row["passed"])
    n_failed = total - n_passed
    return {
        "passed": total > 0 and n_failed == 0,
        "total": total,
        "n_passed": n_passed,
        "n_failed": n_failed,
        "rows": rows,
    }
