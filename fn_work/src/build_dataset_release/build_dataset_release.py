"""数据集第一版构建编排：三个子集的录音裁到标注窗并生成索引（R197）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from src.shared.resolve_domain_model import resolve_domain_model

from .trim_to_annotations import trim_to_annotations
from .write_dataset_index import write_dataset_index

__all__ = ["ALLOWED_SUBSETS", "build_dataset_release"]

ALLOWED_SUBSETS: tuple[str, ...] = ("paired", "corpus", "legacy")

# 与 cv_realdevice._NON_WAVE_KEYS 对齐：构造波形配置签名时剔除与波形无关的键
_NON_WAVE_KEYS: frozenset[str] = frozenset(
    {
        "fs",
        "power_dbm",
        "backend",
        "judge_per_threshold",
        "record",
        "record_max_blocks",
        "baseline_samples",
        "ladder_params",
        "shielded_box",
        "dut_scope",
        "rx_channel",
        "bands",
        "dut",
        "dut_freq_hz",
        "channel_note",
    }
)
_PULSE_KEYS: tuple[str, ...] = ("pulse_width_s", "repeat_hz")


def _sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _sanitize_stem(raw: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw or "")).strip("._")
    return safe or "recording"


def _resolve_pair_paths(source: dict[str, Any]) -> tuple[str, str]:
    """从来源条目解析 (src_meta, src_data) 路径。"""
    meta_path = source.get("meta_path")
    data_path = source.get("data_path")
    if isinstance(meta_path, (str, os.PathLike)) and str(meta_path).strip():
        meta_str = str(meta_path)
        if isinstance(data_path, (str, os.PathLike)) and str(data_path).strip():
            return meta_str, str(data_path)
        if meta_str.endswith(".sigmf-meta"):
            return meta_str, meta_str[: -len(".sigmf-meta")] + ".sigmf-data"
        return meta_str, os.path.splitext(meta_str)[0] + ".sigmf-data"

    raw_path = source.get("path") or source.get("run_dir")
    if isinstance(raw_path, (str, os.PathLike)) and str(raw_path).strip():
        p = str(raw_path)
        if p.endswith(".sigmf-meta"):
            return p, p[: -len(".sigmf-meta")] + ".sigmf-data"
        if p.endswith(".sigmf-data"):
            return p[: -len(".sigmf-data")] + ".sigmf-meta", p
        if os.path.isdir(p):
            rec_dir = os.path.join(p, "recordings")
            search_dir = rec_dir if os.path.isdir(rec_dir) else p
            metas = sorted(
                f for f in os.listdir(search_dir) if f.endswith(".sigmf-meta")
            )
            if metas:
                chosen_meta = os.path.join(search_dir, metas[0])
                return chosen_meta, chosen_meta[: -len(".sigmf-meta")] + ".sigmf-data"
            stem = os.path.basename(os.path.normpath(p)) or "recording"
            return (
                os.path.join(search_dir, f"{stem}.sigmf-meta"),
                os.path.join(search_dir, f"{stem}.sigmf-data"),
            )
        return p + ".sigmf-meta", p + ".sigmf-data"

    raise ValueError(f"来源条目缺少 meta_path/path/run_dir: {source!r}")


def _is_sim_source(source: dict[str, Any], meta_global: dict[str, Any] | None = None) -> bool:
    """判定条目是否属于 sim 域（sim 域不收）。"""
    if source.get("domain") == "sim" or source.get("kpi_source") == "sim":
        return True
    for candidate in (
        source.get("backend"),
        meta_global.get("jam:backend") if meta_global else None,
    ):
        if candidate is not None:
            domain, _ = resolve_domain_model(candidate, models_dir="")
            if domain == "sim":
                return True
    return False


def _derive_config_signature(source: dict[str, Any], meta: dict[str, Any], style: str) -> str:
    explicit = source.get("config_signature")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()

    scenario = source.get("scenario")
    if isinstance(scenario, dict) and scenario:
        if scenario.get("style") == "pulse":
            keep = {k: scenario[k] for k in _PULSE_KEYS if k in scenario}
            keep.setdefault("style", "pulse")
        else:
            keep = {k: v for k, v in scenario.items() if k not in _NON_WAVE_KEYS}
        return json.dumps(keep, sort_keys=True, ensure_ascii=False, default=str)

    annotations = meta.get("annotations") or []
    first_ann = annotations[0] if annotations and isinstance(annotations[0], dict) else {}
    captures = meta.get("captures") or []
    first_cap = captures[0] if captures and isinstance(captures[0], dict) else {}
    sig_obj = {
        "style": style,
        "frequency": first_cap.get("core:frequency", first_cap.get("frequency")),
        "params": first_ann.get("jam:params", {}),
    }
    return json.dumps(sig_obj, sort_keys=True, ensure_ascii=False, default=str)


def _derive_style(source: dict[str, Any], meta: dict[str, Any]) -> str:
    explicit = source.get("style")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    for ann in meta.get("annotations") or []:
        if isinstance(ann, dict) and isinstance(ann.get("jam:style"), str) and ann["jam:style"].strip():
            return ann["jam:style"].strip()
    return "unknown"


def _derive_kpi_source(source: dict[str, Any], meta: dict[str, Any]) -> str | None:
    explicit = source.get("kpi_source")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    for ann in meta.get("annotations") or []:
        if isinstance(ann, dict) and isinstance(ann.get("jam:kpi_source"), str) and ann["jam:kpi_source"].strip():
            return ann["jam:kpi_source"].strip()
    return None


def _write_sha256sums(dataset_dir: str) -> str:
    """按相对路径排序为数据集目录下除 SHA256SUMS 外的所有文件生成 SHA256SUMS。"""
    root = Path(dataset_dir)
    files: list[Path] = []
    for path in root.rglob("*"):
        if path.is_file() and path.name != "SHA256SUMS":
            files.append(path)
    files.sort(key=lambda p: p.relative_to(root).as_posix())

    sha_path = root / "SHA256SUMS"
    lines = [
        f"{_sha256_file(str(path))}  {path.relative_to(root).as_posix()}\n"
        for path in files
    ]
    sha_path.write_text("".join(lines), encoding="utf-8")
    return str(sha_path)


def _unique_stem(base_stem: str, subset: str, used: set[tuple[str, str]]) -> str:
    candidate = base_stem
    counter = 2
    while (subset, candidate) in used:
        candidate = f"{base_stem}_{counter}"
        counter += 1
    used.add((subset, candidate))
    return candidate


def build_dataset_release(sources: list[dict[str, Any]], out_dir: str) -> dict:
    """数据集第一版构建编排：三个子集的录音裁到标注窗并生成索引（R197）。"""
    if not isinstance(sources, list) or any(not isinstance(s, dict) for s in sources):
        raise ValueError("sources 必须为 dict 列表")
    if not isinstance(out_dir, (str, os.PathLike)) or not str(out_dir).strip():
        raise ValueError(f"out_dir 须为非空路径，收到: {out_dir!r}")

    out_root = str(out_dir)
    resolved_candidates: list[tuple[dict[str, Any], str, str, str]] = []
    excluded_sim: list[str] = []
    missing_files: list[str] = []

    for idx, source in enumerate(sources):
        subset = source.get("subset")
        if subset not in ALLOWED_SUBSETS:
            raise ValueError(
                f"sources[{idx}]['subset'] 须属于 {ALLOWED_SUBSETS}，收到: {subset!r}"
            )
        if _is_sim_source(source):
            excluded_sim.append(str(source.get("run_id") or source.get("meta_path") or idx))
            continue

        src_meta, src_data = _resolve_pair_paths(source)
        item_missing = False
        if not os.path.isfile(src_meta):
            missing_files.append(src_meta)
            item_missing = True
        if not os.path.isfile(src_data):
            missing_files.append(src_data)
            item_missing = True
        if not item_missing:
            resolved_candidates.append((source, subset, src_meta, src_data))

    if missing_files:
        raise FileNotFoundError(
            "来源录音缺失 meta 或 data 文件: " + ", ".join(missing_files)
        )

    os.makedirs(out_root, exist_ok=True)

    used_stems: set[tuple[str, str]] = set()
    index_entries: list[dict[str, Any]] = []
    counts_by_subset: dict[str, int] = {subset: 0 for subset in ALLOWED_SUBSETS}
    trim_reports: list[dict[str, Any]] = []

    for source, subset, src_meta, src_data in resolved_candidates:
        with open(src_meta, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        glob = meta.get("global") if isinstance(meta, dict) else None
        if not isinstance(glob, dict):
            glob = {}

        if _is_sim_source(source, glob):
            run_label = str(source.get("run_id") or glob.get("jam:run_id") or src_meta)
            excluded_sim.append(run_label)
            continue

        default_stem = os.path.basename(src_meta)
        if default_stem.endswith(".sigmf-meta"):
            default_stem = default_stem[: -len(".sigmf-meta")]
        run_id = str(source.get("run_id") or glob.get("jam:run_id") or default_stem)
        stem = _unique_stem(_sanitize_stem(run_id), subset, used_stems)

        rel_meta = f"{subset}/{stem}.sigmf-meta"
        rel_data = f"{subset}/{stem}.sigmf-data"
        dst_meta = os.path.join(out_root, subset, f"{stem}.sigmf-meta")
        dst_data = os.path.join(out_root, subset, f"{stem}.sigmf-data")

        trim_info = trim_to_annotations(src_meta, src_data, dst_meta, dst_data, margin_s=0.1)
        trim_reports.append(trim_info)

        style = _derive_style(source, meta)
        config_signature = _derive_config_signature(source, meta, style)
        kpi_source = _derive_kpi_source(source, meta)
        data_sha256 = _sha256_file(dst_data)

        index_entries.append(
            {
                "run_id": run_id,
                "subset": subset,
                "style": style,
                "config_signature": config_signature,
                "kpi_source": kpi_source,
                "sha256": data_sha256,
                "meta_path": rel_meta,
                "data_path": rel_data,
            }
        )
        counts_by_subset[subset] += 1

    datasheet_src = Path(__file__).with_name("DATASHEET.md")
    datasheet_dst: str | None = None
    if datasheet_src.is_file():
        dst_ds = Path(out_root) / "DATASHEET.md"
        shutil.copyfile(datasheet_src, dst_ds)
        datasheet_dst = str(dst_ds)

    index_path = write_dataset_index(out_root, index_entries)
    sha256sums_path = _write_sha256sums(out_root)

    return {
        "out_dir": out_root,
        "index_path": index_path,
        "sha256sums_path": sha256sums_path,
        "datasheet_path": datasheet_dst,
        "count": len(index_entries),
        "counts_by_subset": counts_by_subset,
        "excluded_sim": excluded_sim,
        "trim_reports": trim_reports,
        "entries": index_entries,
    }
