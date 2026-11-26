"""把工作模型与标定表复制为受跟踪副本并重算 SHA256SUMS（R194）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from .write_sha_manifest import write_sha_manifest

__all__ = ["REQUIRED_CALIBRATIONS", "REQUIRED_MODELS", "freeze_artifacts"]

#: 缺省仓库根：本文件上溯（freeze_artifacts → src → fn_work → repo_root），与 cwd 无关。
_DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[3]

#: R194 必需的工作模型与标定表文件名（缺任一即原子拒绝，不写半截副本）。
REQUIRED_MODELS: tuple[str, ...] = (
    "demo.json",
    "style_classifier.json",
    "style_classifier_sim.json",
)
REQUIRED_CALIBRATIONS: tuple[str, ...] = (
    "leakage.json",
    "relative_gain.json",
)


def _collect_json_sources(src_dir: Path, required: tuple[str, ...], kind: str) -> list[Path]:
    """校验来源目录与必需文件均在位且可读，返回按名排序的待冻结 .json 列表。"""
    if not src_dir.is_dir():
        raise FileNotFoundError(f"缺少{kind}工作目录: {src_dir}")
    missing = [name for name in required if not (src_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"{kind}工作目录缺少必需文件 {missing}（目录: {src_dir}）"
        )
    files = sorted(
        (p for p in src_dir.iterdir() if p.is_file() and p.suffix == ".json"),
        key=lambda p: p.name,
    )
    # 预读验证可读性，确保阶段拷贝前即可暴露权限等 OSError
    for path in files:
        if not os.access(path, os.R_OK):
            raise PermissionError(f"源文件不可读: {path}")
    return files


def _swap_staging_dir(stage_dir: Path, target_dir: Path, parent_dir: Path) -> None:
    """用临时暂存目录原子替换目标目录；若中途失败则尽量恢复原目录并清理。"""
    backup_dir: Path | None = None
    if target_dir.exists():
        backup_dir = Path(
            tempfile.mkdtemp(prefix=".artifacts_backup_", dir=str(parent_dir))
        )
        # mkdtemp 创建了空目录，先移除以便 os.replace/rename 接管原目录
        backup_dir.rmdir()
        os.replace(target_dir, backup_dir)
    try:
        os.replace(stage_dir, target_dir)
    except Exception:
        if backup_dir is not None and backup_dir.exists() and not target_dir.exists():
            os.replace(backup_dir, target_dir)
        raise
    if backup_dir is not None and backup_dir.exists():
        shutil.rmtree(backup_dir, ignore_errors=True)


def freeze_artifacts(repo_root: str | None = None) -> dict:
    """把工作模型与标定表复制为受跟踪副本并重算 SHA256SUMS（R194）。

    repo_root 缺省按本文件位置上溯到仓库根（与当前目录无关）。
    采用暂存目录校验+拷贝+算清单后再原子替换，任何必需文件缺失或复制失败
    均不写半截副本到 ``fn_work/artifacts/``。
    """
    root = Path(repo_root).resolve() if repo_root is not None else _DEFAULT_REPO_ROOT
    fn_work_dir = root / "fn_work"
    models_src = fn_work_dir / "models"
    calibrations_src = fn_work_dir / "calibrations"

    model_files = _collect_json_sources(models_src, REQUIRED_MODELS, "模型")
    cal_files = _collect_json_sources(calibrations_src, REQUIRED_CALIBRATIONS, "标定表")

    artifacts_dir = fn_work_dir / "artifacts"
    stage_dir = Path(
        tempfile.mkdtemp(prefix=".artifacts_stage_", dir=str(fn_work_dir))
    )
    try:
        stage_models = stage_dir / "models"
        stage_cals = stage_dir / "calibrations"
        stage_models.mkdir(parents=True, exist_ok=True)
        stage_cals.mkdir(parents=True, exist_ok=True)

        for src in model_files:
            shutil.copy2(src, stage_models / src.name)
        for src in cal_files:
            shutil.copy2(src, stage_cals / src.name)

        write_sha_manifest(str(stage_dir))
        _swap_staging_dir(stage_dir, artifacts_dir, fn_work_dir)
    except Exception:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise

    rel_files = sorted(
        [f"models/{p.name}" for p in model_files]
        + [f"calibrations/{p.name}" for p in cal_files]
    )
    return {
        "artifacts_dir": str(artifacts_dir),
        "manifest_path": str(artifacts_dir / "SHA256SUMS"),
        "models": [p.name for p in model_files],
        "calibrations": [p.name for p in cal_files],
        "files": rel_files,
        "count": len(rel_files),
    }
