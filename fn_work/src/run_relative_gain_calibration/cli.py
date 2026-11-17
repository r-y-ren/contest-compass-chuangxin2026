"""相对增益标定入口 CLI（R166）——`python -m src.run_relative_gain_calibration`。

入口不自动运行：仅本命令/`run_relative_gain_calibration` 显式调用时打开设备、
发射并写表。缺省 b210 真发射（发射逐次授权）；`--backend sim` 为无硬件演练
形态（TX/RX 环回，功率口径同真机）。只写 `--out` 指向的 relative_gain.json
（缺省锚定 fn_work/calibrations/relative_gain.json），不写其它标定表。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .run_relative_gain_calibration import run_relative_gain_calibration

__all__ = ["DEFAULT_RELATIVE_GAIN_PATH", "main"]

#: 缺省输出路径：仓库内 fn_work/calibrations/relative_gain.json（本文件
#: parents[2]=fn_work，cwd 无关锚定——与看板 view_calibration_status 的
#: _CALIBRATION_DIR 同落点）。
DEFAULT_RELATIVE_GAIN_PATH = str(
    Path(__file__).resolve().parents[2] / "calibrations" / "relative_gain.json"
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_relative_gain_calibration",
        description=(
            "相对增益标定（自发自收逐档）：逐档设 TX 增益→发射参考信号→采集接收"
            "功率，邻档差值写 relative_gain.json（非绝对 dBm——档间差值口径，"
            "禁止当绝对功率引用）。"
        ),
    )
    parser.add_argument(
        "--backend",
        choices=("b210", "sim"),
        default="b210",
        help="后端（缺省 b210 真发射——发射逐次授权，外置衰减器须保持串接；"
        "sim 为无硬件环回演练形态）",
    )
    parser.add_argument(
        "--dwell",
        type=float,
        default=1.0,
        help="每档累计采样时长秒（缺省 1.0）",
    )
    parser.add_argument(
        "--tx-gains",
        nargs="+",
        type=float,
        default=[30.0, 40.0, 50.0, 60.0],
        metavar="GAIN_DB",
        help="逐档 TX 增益序列 dB（缺省 30 40 50 60；域 0–89.75）",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_RELATIVE_GAIN_PATH,
        help=f"输出表路径（缺省 {DEFAULT_RELATIVE_GAIN_PATH}）",
    )
    parser.add_argument(
        "--rx-channel",
        type=int,
        choices=(0, 1),
        default=0,
        help="接收信道（0=丝印 RX1 缺省向后兼容；1=丝印 RX2——2026-11-17 定案："
        "TRX1 与丝印 RX1 相邻不能同时接天线，RX1 口空置、接收用丝印 RX2）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI 主入口：0=表落盘 / 2=参数或运行错误。"""
    parser = _parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse 用法错（2）/--help（0）转退出码
        return int(exc.code or 0)

    try:
        result = run_relative_gain_calibration(
            {
                "backend": args.backend,
                "dwell_s": args.dwell,
                "tx_gains": list(args.tx_gains),
                "out_path": args.out,
                "rx_channel": args.rx_channel,
            }
        )
    except Exception as exc:  # noqa: BLE001 - CLI 边界：一切失败转退出码 2
        print(
            f"run_relative_gain_calibration: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2

    print(
        f"relative gain calibration: steps={result['steps']} "
        f"deltas={len(result['deltas_db'])} table={result['out_path']}"
    )
    print(
        "口径注记：非绝对 dBm——档间差值口径（禁止当绝对功率引用）",
        file=sys.stderr,
    )
    return 0
