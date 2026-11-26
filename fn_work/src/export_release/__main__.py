"""`python -m src.export_release` 入口（R196 CLI）。"""
from __future__ import annotations

import argparse
import json
import sys

from .export_release import export_release

_EXIT_CHECK_FAILED = 1
_EXIT_USAGE_OR_IO = 2


def main(argv: list[str] | None = None) -> int:
    """命令行入口：按白名单导出发布目录、执行自检并写 MANIFEST.txt。"""
    parser = argparse.ArgumentParser(
        prog="python -m src.export_release",
        description="按白名单导出精简发布仓，执行敏感机扫并生成 MANIFEST.txt（R196）",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="仓库根目录覆盖（缺省按源码位置上溯，与 cwd 无关）",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="输出目录（缺省 <repo-root>/dist/release）",
    )
    args = parser.parse_args(argv)
    try:
        result = export_release(repo_root=args.repo_root, out_dir=args.out_dir)
    except (OSError, ValueError) as exc:
        print(f"ERR {exc}", file=sys.stderr)
        return _EXIT_USAGE_OR_IO

    summary = {k: v for k, v in result.items() if k != "files"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not result["ok"]:
        print(
            "ERR 发布自检未通过: "
            f"out_of_whitelist={result['out_of_whitelist_count']}, "
            f"secret_hits={result['secret_hits']}, "
            f"manifest={result['manifest_path']}",
            file=sys.stderr,
        )
        return _EXIT_CHECK_FAILED
    return 0


if __name__ == "__main__":
    sys.exit(main())
