"""`python -m src.build_dataset_release` 命令行入口（R197）。"""
from __future__ import annotations

import argparse
import json
import sys

from .build_dataset_release import build_dataset_release

_EXIT_ERROR = 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m src.build_dataset_release",
        description="构建 uav-link-jamming-paired v0.1 本地数据集发行目录（R197）",
    )
    ap.add_argument(
        "--sources",
        required=True,
        help="来源清单 JSON 文件路径（列表或 {\"sources\": [...]}）",
    )
    ap.add_argument("--out", required=True, help="数据集输出根目录")
    args = ap.parse_args(argv)

    try:
        with open(args.sources, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict) and "sources" in raw:
            sources = raw["sources"]
        else:
            sources = raw
        report = build_dataset_release(sources, args.out)
    except (OSError, ValueError) as exc:
        print(f"ERR {exc}", file=sys.stderr)
        return _EXIT_ERROR

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
