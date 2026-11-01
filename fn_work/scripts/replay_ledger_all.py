#!/usr/bin/env python3
"""全量重放生成器（B74 入仓版——M8 口径：替代 /tmp 易失脚本）。

对 tracker.md 全部已勾步骤行逐行重放（多命中 ident 自动按行号），结果 JSONL
写盘；配套分类规则见 fn_docs/实施-B74全量回改-20261101.txt。
用法: fn_work/.venv/bin/python fn_work/scripts/replay_ledger_all.py <out.jsonl>
"""
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "fn_work" / ".venv" / "bin" / "python"
TRACKER = ROOT / "fn_docs" / "implementation" / "tracker.md"


def main() -> int:
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/replay_all.jsonl"
    lines = TRACKER.read_text(encoding="utf-8").splitlines()
    rows = [(i, l) for i, l in enumerate(lines, 1)
            if l.startswith("- [x] ") and " — 证据: " in l]
    idents = Counter(l.split(" — 证据: ")[0][len("- [x] "):] for _, l in rows)
    with open(out_path, "w", encoding="utf-8") as out:
        for ln, l in rows:
            ident = l.split(" — 证据: ")[0][len("- [x] "):]
            locator = ["--line", str(ln)] if idents[ident] > 1 else ["--ident", ident]
            try:
                p = subprocess.run(
                    [str(PY), "-m", "src.replay_ledger_evidence", str(TRACKER), *locator],
                    cwd=str(ROOT / "fn_work"), capture_output=True, text=True, timeout=300)
                rec = {"ident": ident, "line": ln, "rc": p.returncode}
                try:
                    r = json.loads(p.stdout)
                    rec["exit"] = r.get("exit"); rec["claim"] = r.get("matches_claimed")
                except Exception:
                    rec["err"] = (p.stderr or p.stdout)[:100]
            except subprocess.TimeoutExpired:
                rec = {"ident": ident, "line": ln, "rc": "timeout"}
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"DONE {len(rows)} rows -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
