"""`python -m src.freeze_artifacts` 入口（R194 CLI）。"""
from __future__ import annotations

import argparse
import json
import sys

from .freeze_artifacts import freeze_artifacts

_EXIT_ERROR = 1


def main(argv: list[str] | None = None) -> int:
    """命令行入口：冻结工作模型与标定表到 fn_work/artifacts/ 并重算 SHA256SUMS。"""
    parser = argparse.ArgumentParser(
        prog="python -m src.freeze_artifacts",
        description="冻结 fn_work/models 与 fn_work/calibrations 到 fn_work/artifacts 并生成 SHA256SUMS（R194）",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="仓库根目录覆盖（缺省按源码位置上溯，与 cwd 无关）",
    )
    args = parser.parse_args(argv)
    try:
        result = freeze_artifacts(repo_root=args.repo_root)
    except (OSError, ValueError) as exc:
        print(f"ERR {exc}", file=sys.stderr)
        return _EXIT_ERROR
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
