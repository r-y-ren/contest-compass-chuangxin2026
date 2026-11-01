"""CLI 薄壳：`-m src.replay_ledger_evidence <tracker> <行号|--ident ID> [--dry-run]`。"""

import argparse
import json
import sys

from src.replay_ledger_evidence.replay_ledger_evidence import replay_ledger_evidence


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="台账证据重放工具（R133）")
    ap.add_argument("tracker", help="tracker.md 路径")
    loc = ap.add_mutually_exclusive_group(required=True)
    loc.add_argument("--line", type=int, help="行号（1-based）")
    loc.add_argument("--ident", help="步骤标识（须唯一命中）")
    ap.add_argument("--dry-run", action="store_true", help="只解析剥壳不执行")
    args = ap.parse_args(argv)
    try:
        report = replay_ledger_evidence(
            args.tracker, line_no=args.line, ident=args.ident, dry_run=args.dry_run
        )
    except (ValueError, OSError) as exc:
        # OSError 族（文件不存在/不可读等）同样如实报不抛崩（对抗 I5）
        print(f"ERR {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
