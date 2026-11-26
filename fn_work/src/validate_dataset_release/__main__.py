"""`python -m src.validate_dataset_release` 命令行入口（R197）。"""
from __future__ import annotations

import argparse
import json
import sys

from .validate_dataset_release import validate_dataset_release

_EXIT_FAILED_CHECKS = 1
_EXIT_USAGE_OR_PARSE = 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m src.validate_dataset_release",
        description="本地校验 uav-link-jamming-paired 数据集发行目录（R197）",
    )
    ap.add_argument("dataset_dir", nargs="?", help="数据集目录路径")
    ap.add_argument("--dataset", dest="dataset_flag", default=None, help="数据集目录路径")
    args = ap.parse_args(argv)

    target = args.dataset_flag or args.dataset_dir
    if not target:
        print("ERR 必须提供数据集目录路径", file=sys.stderr)
        return _EXIT_USAGE_OR_PARSE

    try:
        report = validate_dataset_release(target)
    except (OSError, ValueError) as exc:
        print(f"ERR {exc}", file=sys.stderr)
        return _EXIT_USAGE_OR_PARSE

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else _EXIT_FAILED_CHECKS


if __name__ == "__main__":
    sys.exit(main())
