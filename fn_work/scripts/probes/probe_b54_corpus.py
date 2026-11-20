"""B54 存量报告溯源普查（可重复证据，R105）。

遍历 runs 根下全部 ``*/report.md``，逐份调用 verify_report_traceability，
按 (status, passed) 计数并列出未通过的完整报告（unverifiable 单独计数）。
R105 时点验收「204 份存量：198 完整报告 pass + 6 占位 unverifiable、零误报」
（2026-11-20 对抗 M-2 勘正：随 run 增长实测 428 份——405 ok/True+23
unverifiable/False，历史句过时不删）——不修改任何文件。

R171（2026-11-20）逐行进度：每份复算完成后向 **stderr** 输出一行进度
（序号/总数+run 名+结论形态）——427 轮量级长跑不静默；汇总 JSON 保持
stdout 纯净（可 pipe jq）；进度行不吞不改单份复算的失败语义。

用法（fn_work 下）：
    .venv/bin/python scripts/probes/probe_b54_corpus.py [runs_root]
"""
from __future__ import annotations

import collections
import glob
import json
import os
import sys
from pathlib import Path

_FN_WORK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_FN_WORK))

from src.verify_report_traceability.verify_report_traceability import (  # noqa: E402
    verify_report_traceability,
)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    runs_root = args[0] if args else os.path.join(str(_FN_WORK), "runs")
    reports = sorted(glob.glob(os.path.join(runs_root, "*", "report.md")))
    counts: collections.Counter = collections.Counter()
    failures = []
    for index, report_path in enumerate(reports, start=1):
        run_dir = os.path.dirname(report_path)
        result = verify_report_traceability(report_path, run_dir)
        counts[(result["status"], result["passed"])] += 1
        # R171 逐行进度（stderr——汇总 JSON 保持 stdout 纯净可 pipe）：结论形态与
        # 汇总 counts 键同构；flush 保证管道/重定向下实时可见。
        print(
            f"[{index}/{len(reports)}] {os.path.basename(run_dir)} → "
            f"{result['status']}/{result['passed']}",
            file=sys.stderr,
            flush=True,
        )
        if not result["passed"] and result["status"] != "unverifiable":
            failures.append(
                {"run_dir": run_dir, "mismatches": result["mismatches"][:3]}
            )
    print(
        json.dumps(
            {
                "reports": len(reports),
                "counts": {f"{status}/{passed}": n for (status, passed), n in counts.items()},
                "complete_report_failures": failures,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
