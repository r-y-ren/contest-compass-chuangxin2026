"""`python -m src.verify_note_numbers` 入口：读 TSV 对照表并逐行复算验证（R199）。"""
from __future__ import annotations

import argparse
import json
import sys

from src.verify_note_numbers.verify_note_numbers import verify_note_numbers

_EXIT_USAGE = 2


def main(argv: list[str] | None = None) -> int:
    """命令行入口：全部行通过（且行数 > 0）返回 0，否则返回非零退出码。"""
    parser = argparse.ArgumentParser(
        prog="python -m src.verify_note_numbers",
        description="按数字→命令对照表（TSV）逐行复算并核对期望值（R199）",
    )
    parser.add_argument("trace_tsv", help="对照表 TSV 路径（label\\tcommand\\texpected）")
    parser.add_argument(
        "--json",
        action="store_true",
        help="以 JSON 格式输出完整核验结果",
    )
    args = parser.parse_args(argv)

    try:
        result = verify_note_numbers(args.trace_tsv)
    except (OSError, ValueError) as exc:
        print(f"ERR {exc}", file=sys.stderr)
        return _EXIT_USAGE

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for row in result["rows"]:
            status = "PASS" if row["passed"] else "FAIL"
            print(
                f"[{status}] {row['label']}: expected={row['expected']!r} "
                f"actual={row['actual']!r} rc={row['returncode']}"
            )
            if not row["passed"] and row.get("stderr"):
                print(f"       stderr: {row['stderr']}")
        print(
            f"Summary: {result['n_passed']}/{result['total']} passed "
            f"(passed={result['passed']})"
        )

    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
