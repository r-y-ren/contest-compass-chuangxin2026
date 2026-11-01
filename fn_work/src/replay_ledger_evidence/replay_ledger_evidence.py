"""台账证据重放工具顶层（R133）。

定位 tracker 步骤行→提取「证据: 」列→分离宣称输出→剥壳→仓库根执行→重放报告。
CLI 入口 `-m src.replay_ledger_evidence`（薄壳见 __main__.py）。
"""

import re
import subprocess
from pathlib import Path

from src.replay_ledger_evidence._extract_evidence_command import (
    _extract_evidence_command,
)

__all__ = ["replay_ledger_evidence"]

_DATE_SUFFIX = re.compile(r"\s*\(\d{2}-\d{2}\)\s*$")


def _split_evidence(text: str) -> tuple[str, str]:
    """行文本→(命令部分, 宣称输出)。无「证据: 」→ValueError；无「→」宣称为空。"""
    if " — 证据: " not in text:
        raise ValueError("行无「证据: 」列（未勾行只有预告）")
    ev = text.split(" — 证据: ", 1)[1]
    if " → " in ev:
        cmd_part, claimed = ev.rsplit(" → ", 1)
    else:
        cmd_part, claimed = ev, ""
    # 剥尾注：〔勘正注…〕（B72/B73 起主力格式）与「（预告存档: …）」（B72
    # 改格式行带），再剥行尾日期括注（对抗 I1：勘正注不剥则带注行比对恒 false）
    claimed = claimed.split("〔")[0]
    claimed = claimed.split("（预告存档: ")[0]
    claimed = _DATE_SUFFIX.sub("", claimed).strip()
    return cmd_part.strip(), claimed


def replay_ledger_evidence(
    tracker_path,
    line_no=None,
    ident=None,
    dry_run=False,
):
    """重放一行台账证据命令并给出报告。

    输入: tracker 路径 + 行号（1-based）或步骤标识（二选一，标识须唯一命中）+ dry_run
    输出: 报告 dict（ident/command/exit/output_tail/matches_claimed/parsed_only）
    错误: 行定位失败（0 命中/标识多命中/非步骤行/无证据列）→ValueError；壳识别失败由叶上抛
    """
    if (line_no is None) == (ident is None):
        raise ValueError("line_no 与 ident 二选一")
    lines = Path(tracker_path).read_text(encoding="utf-8").splitlines()
    if line_no is not None:
        if not (1 <= int(line_no) <= len(lines)):
            raise ValueError(f"行号越界: {line_no}")
        row = lines[int(line_no) - 1]
        if not row.startswith("- ["):
            raise ValueError(f"行 {line_no} 不是步骤行: {row[:30]}")
        m = re.match(r"^- \[.\] (.+?) — ", row)
        row_ident = m.group(1) if m else f"line_{line_no}"
    else:
        hits = [
            ln
            for ln in lines
            if ln.startswith(f"- [x] {ident} — ") or ln.startswith(f"- [ ] {ident} — ")
        ]
        if not hits:
            raise ValueError(f"步骤标识 0 命中: {ident}")
        if len(hits) > 1:
            raise ValueError(f"步骤标识多命中 {len(hits)} 处: {ident}")
        row = hits[0]
        row_ident = ident
    cmd_part, claimed = _split_evidence(row)
    command = _extract_evidence_command(cmd_part)
    if dry_run:
        return {
            "ident": row_ident,
            "command": command,
            "claimed": claimed,
            "exit": None,
            "output_tail": None,
            "matches_claimed": None,
            "parsed_only": True,
        }
    # 仓库根执行：tracker 在 <root>/fn_docs/implementation/ 下，上溯两级；
    # 用 bash 而非 /bin/sh——台账命令含 bashism（如 <(...) 进程替换）
    root = Path(tracker_path).resolve().parents[2]
    proc = subprocess.run(
        command,
        shell=True,
        executable="/bin/bash",
        cwd=str(root),
        capture_output=True,
        text=True,
        errors="replace",  # 历史命令输出可能含坏字节（B74 实案：git log 旧 commit message）——替换不崩、比对仍真
    )
    combined = (proc.stdout + proc.stderr).strip()
    output_tail = combined.splitlines()[-1] if combined else ""
    matches_claimed = (claimed in combined) if claimed else None
    return {
        "ident": row_ident,
        "command": command,
        "claimed": claimed,
        "exit": proc.returncode,
        "output_tail": output_tail,
        "matches_claimed": matches_claimed,
        "parsed_only": False,
    }
