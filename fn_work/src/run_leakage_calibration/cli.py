"""自漏标定入口 CLI（R100）——`python -m src.run_leakage_calibration`。

入口不自动运行：仅本命令/`run_leakage_calibration` 显式调用时打开设备、发射并写表。
只写 `--out` 指向的 leakage.json（缺省锚定 fn_work/calibrations/leakage.json），
不写其它标定表。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .run_leakage_calibration import run_leakage_calibration

__all__ = ["DEFAULT_LEAKAGE_PATH", "main"]

#: 缺省输出路径：仓库内 fn_work/calibrations/leakage.json（本文件 parents[2]=fn_work，
#: cwd 无关锚定——与看板 view_calibration_status 的 _CALIBRATION_DIR 同落点）。
DEFAULT_LEAKAGE_PATH = str(
    Path(__file__).resolve().parents[2] / "calibrations" / "leakage.json"
)

#: 后端采样率上限（B210 瞬时带宽口径，MHz）。
_MAX_SAMPLE_RATE_HZ = 56e6


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_leakage_calibration",
        description=(
            "自漏标定（两相位 TX 关/开）：目标频段内发射连续扫频音，逐频点算 "
            "ΔdB 写 leakage.json；不足 3 点如实标注 insufficient。"
        ),
    )
    parser.add_argument(
        "--band",
        nargs=2,
        type=float,
        required=True,
        metavar=("LO_MHZ", "HI_MHZ"),
        help="目标频段 MHz（须 ≤56MHz；示例：--band 2400 2420）",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_LEAKAGE_PATH,
        help=f"输出表路径（缺省 {DEFAULT_LEAKAGE_PATH}）",
    )
    parser.add_argument(
        "--dwell",
        type=float,
        default=1.0,
        help="每相位累计采样时长秒（缺省 1.0）",
    )
    parser.add_argument(
        "--backend",
        choices=("b210", "sim"),
        default="b210",
        help="后端（缺省 b210 真机；sim 为无硬件演练/测试）",
    )
    parser.add_argument(
        "--sample-rate",
        type=float,
        default=None,
        help="采样率 Hz（缺省=1.2×频段宽，封顶 56MHz；须 ≥ 频段宽）",
    )
    parser.add_argument(
        "--tx-gain-db",
        type=float,
        default=None,
        help="TX 增益 dB（缺省=resolve_base_tx_gain()，既有 60dB 基准；"
        "外置 30dB 衰减器须保持串接）",
    )
    parser.add_argument(
        "--rx-gain-db",
        type=float,
        default=None,
        help="RX 监测增益 dB（可选；缺省不设置，沿用设备当前值）",
    )
    parser.add_argument(
        "--setup-note",
        default="",
        help="实测条件备注（屏蔽盒/天线位置/间距等——写入表 meta.setup_note）",
    )
    return parser


def _open_backend(args) -> object:
    """按 CLI 参数打开后端（b210/sim），参数口径与 open_* 工厂一致。"""
    lo, hi = float(args.band[0]), float(args.band[1])
    width_hz = (hi - lo) * 1e6
    if width_hz <= 0:
        raise ValueError(f"--band 须满足 LO < HI，收到 ({lo}, {hi})")
    if width_hz > _MAX_SAMPLE_RATE_HZ:
        raise ValueError(
            f"--band 宽度 {hi - lo:g} MHz 超 56MHz 瞬时带宽——请分段标定"
        )
    sample_rate = args.sample_rate
    if sample_rate is None:
        sample_rate = min(_MAX_SAMPLE_RATE_HZ, max(1e6, width_hz * 1.2))
    if sample_rate < width_hz:
        raise ValueError(
            f"--sample-rate {sample_rate:g} Hz 小于频段宽度 {width_hz:g} Hz"
            "（无法逐频点覆盖目标频段）"
        )
    if sample_rate > _MAX_SAMPLE_RATE_HZ:
        raise ValueError(
            f"--sample-rate {sample_rate:g} Hz 超 B210 上限 {_MAX_SAMPLE_RATE_HZ:g} Hz"
        )
    params = {
        "freq_hz": (lo + hi) / 2.0 * 1e6,
        "sample_rate": sample_rate,
        "tx_bandwidth_hz": width_hz,
    }
    if args.tx_gain_db is not None:
        params["tx_gain_db"] = args.tx_gain_db
    else:
        from src.shared.resolve_base_tx_gain import resolve_base_tx_gain

        params["tx_gain_db"] = resolve_base_tx_gain()
    if args.rx_gain_db is not None:
        params["rx_gain_db"] = args.rx_gain_db
    if args.backend == "sim":
        from src.open_sim_backend.open_sim_backend import open_sim_backend

        params.pop("rx_gain_db", None)  # sim 无 RX 增益旋钮（忽略该键）
        backend = open_sim_backend(params)
    else:
        from src.open_b210_backend.open_b210_backend import open_b210_backend

        backend = open_b210_backend(params)
    # 实测条件备注经后端实例携带给 run_leakage_calibration（不改函数签名）
    if args.setup_note:
        try:
            setattr(backend, "_leakage_setup_note", args.setup_note)
        except (AttributeError, TypeError):  # 只读后端（鸭子）不阻断标定
            pass
    return backend


def main(argv: list[str] | None = None) -> int:
    """CLI 主入口：0=status ok / 1=insufficient / 2=参数或运行错误。"""
    parser = _parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse 用法错（2）/--help（0）转退出码
        return int(exc.code or 0)

    backend = None
    try:
        backend = _open_backend(args)
        result = run_leakage_calibration(
            (float(args.band[0]), float(args.band[1])),
            args.out,
            backend=backend,
            dwell_s=args.dwell,
        )
    except Exception as exc:  # noqa: BLE001 - CLI 边界：一切失败转退出码 2
        print(
            f"run_leakage_calibration: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2
    finally:
        if backend is not None:
            close = getattr(backend, "close", None)
            if callable(close):
                try:
                    close()
                except Exception as exc:  # noqa: BLE001 - 关闭失败如实上屏
                    print(
                        f"run_leakage_calibration: 后端关闭失败: "
                        f"{type(exc).__name__}: {exc}",
                        file=sys.stderr,
                    )

    print(
        f"leakage calibration: status={result['status']} "
        f"points={result['points']} table={result['table_path']}"
    )
    if result["status"] != "ok":
        print(
            "run_leakage_calibration: 测点不足 3 点——已如实标注 insufficient"
            "（检查目标频段/采样率/增益/天线与发射链路）",
            file=sys.stderr,
        )
        return 1
    return 0
