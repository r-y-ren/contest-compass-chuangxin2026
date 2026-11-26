"""`python -m src.cv_realdevice` 入口（R186／R187 CLI）：读录音池索引与可选真值清单 →
快照 JSON 落 out_path、终端打印两臂同口径表。错误（索引／清单／模型不可读或结构错、
模型目录缺位、--resamples 不足 R186 下限 2000）走标准错误、非零退出；不写日志文件、
不建模型目录。
"""
from __future__ import annotations

import argparse
import sys

from src.cv_realdevice.cv_realdevice import _MIN_RESAMPLES, cv_realdevice, format_table

#: 调用级错误的退出码（与 replay_ledger_evidence 入口同值）。
_EXIT_USAGE = 2


def main(argv: list | None = None) -> int:
    """命令行入口 → 退出码（成功 0；索引／清单／模型不可读或结构错、模型目录缺位、
    --resamples 不足下限 → _EXIT_USAGE）。"""
    ap = argparse.ArgumentParser(
        prog="python -m src.cv_realdevice",
        description="真机域离线交叉验证：录音级与配置级留一，模板法与逻辑回归两臂同口径（R186、R187）",
    )
    ap.add_argument("--index", required=True, help="录音池索引 JSON 路径（只统计真机域条目）")
    ap.add_argument(
        "--truth",
        default=None,
        help="真值清单 JSON（{run_id: style}），覆盖索引条目的 style；缺省取条目 style",
    )
    ap.add_argument(
        "--out", default="/tmp/cv_realdevice.json", help="快照输出路径"
    )
    ap.add_argument(
        "--resamples",
        type=int,
        default=_MIN_RESAMPLES,
        help=f"自助区间重采样次数（≥{_MIN_RESAMPLES}，R186）",
    )
    args = ap.parse_args(argv)
    try:
        snapshot = cv_realdevice(
            args.index, truth_path=args.truth, out_path=args.out, resamples=args.resamples
        )
    except (OSError, ValueError) as exc:
        # 索引缺失／非法 JSON／清单结构错／模型目录缺位／模型不可读／resamples 不足
        # 下限等调用级错误：如实报不抛崩
        print(f"ERR {exc}", file=sys.stderr)
        return _EXIT_USAGE
    print(format_table(snapshot))
    print(f"快照: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
