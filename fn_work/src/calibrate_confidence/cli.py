"""置信度校准入口 CLI（R164）——`python -m src.calibrate_confidence`。

B92 补审 I2 修复：responsibility R164 块声明调用方 CLI，修前模块无可执行
入口（python -m 报 "cannot be directly executed"）。本入口不自动运行——
仅显式调用时校准并写回模型 calibration 节；读数（T/ECE/校准集）以 JSON
原文打印 stdout（R164 验收②"读数原文落档"的命令行载体）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .calibrate_confidence import calibrate_confidence

__all__ = ["DEFAULT_MODEL_PATH", "DEFAULT_SIM_INDEX_PATH", "main"]

#: 缺省锚（与 _DOMAIN_EXCLUSIONS 同源口径，cwd 无关）：sim 域模型=训练侧
#: resolve_models_dir 缺省产物名、索引=语料主索引。
_FN_WORK_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = str(_FN_WORK_ROOT / "models" / "style_classifier_sim.json")
DEFAULT_SIM_INDEX_PATH = str(_FN_WORK_ROOT / "dataset" / "index.json")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="calibrate_confidence",
        description=(
            "识别置信度校准（temperature scaling）：独立校准集（与训练/考卷 "
            "run_id+sha256 双层零交）上最小化 NLL 求温度 T，写回模型 JSON "
            "calibration 节（不入 weights 指纹），读数 JSON 原文打印。"
        ),
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL_PATH,
        help=f"模型 JSON 路径（缺省 {DEFAULT_MODEL_PATH}）",
    )
    parser.add_argument(
        "--index",
        default=DEFAULT_SIM_INDEX_PATH,
        help=f"语料索引 JSON 路径（缺省 {DEFAULT_SIM_INDEX_PATH}）",
    )
    parser.add_argument(
        "--domain",
        choices=("sim", "b210"),
        default="sim",
        help="校准域（缺省 sim；b210 的缺省模型路径须显式给 --model）",
    )
    parser.add_argument(
        "--cal-size",
        type=int,
        default=12,
        help="校准集目标规模（缺省 12；可用不足 <6 拒）",
    )
    parser.add_argument(
        "--train-index",
        default=None,
        help="训练索引 JSON 覆盖（缺省域正典锚——缺失即 fail-closed 拒）",
    )
    parser.add_argument(
        "--exam-manifest",
        default=None,
        help="考卷清单 JSON 覆盖（缺省域正典锚——缺失即 fail-closed 拒）",
    )
    parser.add_argument(
        "--obs-manifest",
        default=None,
        help="观察考卷清单 JSON 覆盖（B94 门处置③：sim 域缺省第三排除锚——"
        "主索引整池校准时观察考卷条目不入校准集；缺省域正典锚）",
    )
    return parser


def main(argv: "list[str] | None" = None) -> int:
    """CLI 主入口：读数 JSON 打印 stdout，TrainError→stderr+exit 1（如实拒）。"""
    args = _parser().parse_args(argv)
    request: dict = {
        "model_path": args.model,
        "index_path": args.index,
        "domain": args.domain,
        "cal_size": args.cal_size,
    }
    if args.train_index:
        request["train_index_path"] = args.train_index
    if args.exam_manifest:
        request["exam_manifest_path"] = args.exam_manifest
    if args.obs_manifest:
        request["obs_manifest_path"] = args.obs_manifest
    try:
        result = calibrate_confidence(request)
    except Exception as exc:  # noqa: BLE001 - CLI 边界：如实转 stderr/exit 1
        reason = getattr(exc, "reason", None)
        print(
            f"calibrate_confidence: 拒（{type(exc).__name__}"
            f"{' reason=' + reason if reason else ''}）: {exc}",
            file=sys.stderr,
        )
        return 1
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0
