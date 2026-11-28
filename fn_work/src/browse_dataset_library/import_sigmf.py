"""自定义 SigMF 录音导入与上传识别助手（零第三方 multipart 依赖，供操控台 /pages/datasets 与 /pages/ai 共用）。"""
from __future__ import annotations

import base64
import binascii
from datetime import datetime, timezone
import json
import math
import os
import shutil
import tempfile

from src.index_dataset.index_dataset import index_dataset
from src.infer_style_entry.infer_style_entry import infer_style_entry

__all__ = [
    "MAX_UPLOAD_DATA_BYTES",
    "import_sigmf_to_dataset",
    "infer_uploaded_sigmf",
    "list_local_sigmf_candidates",
    "parse_sigmf_upload",
    "resolve_local_sigmf_pair",
]

#: HTTP JSON+base64 上传单次 .sigmf-data 上限（64 MiB；超大本地文件建议走本机路径直选/导入）。
MAX_UPLOAD_DATA_BYTES = 64 * 1024 * 1024

#: 合法 run_id 禁用字符（与 create_console_app 场景名安全口径对齐）。
_FORBIDDEN_ID_CHARS = ("/", "\\", ".", "#", "?", "\x00", " ")


def _sanitize_run_id(run_id: object) -> str:
    """校验或生成安全的导入运行目录名。"""
    if run_id is None or (isinstance(run_id, str) and not run_id.strip()):
        return datetime.now().strftime("custom_%Y%m%d-%H%M%S")
    if not isinstance(run_id, str):
        raise ValueError(f"run_id 必须为 str，实际: {type(run_id).__name__}")
    cleaned = run_id.strip()
    if any(ch in cleaned for ch in _FORBIDDEN_ID_CHARS):
        raise ValueError(
            f"run_id 不能包含空格、路径分隔符或特殊字符 {list(_FORBIDDEN_ID_CHARS)}: {cleaned!r}"
        )
    return cleaned


def _safe_filename(name: object, default: str) -> str:
    """提取安全单段文件名（防路径穿越）。"""
    if not isinstance(name, str) or not name.strip():
        return default
    base = os.path.basename(name.strip())
    return base or default


def parse_sigmf_upload(body: dict) -> "tuple[dict, bytes, str]":
    """解析 JSON 上传载荷中的 .sigmf-meta 与 .sigmf-data，返回 (meta_dict, data_bytes, display_name)。"""
    if not isinstance(body, dict):
        raise ValueError("上传请求体必须为 JSON 对象")
    meta_name = _safe_filename(body.get("meta_name"), "uploaded.sigmf-meta")
    meta_text = body.get("meta_text")
    meta_b64 = body.get("meta_base64")
    if isinstance(meta_text, str) and meta_text.strip():
        raw_meta_text = meta_text
    elif isinstance(meta_b64, str) and meta_b64.strip():
        try:
            raw_meta_text = base64.b64decode(meta_b64, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError) as exc:
            raise ValueError(f".sigmf-meta base64/UTF-8 解码失败: {exc}") from exc
    else:
        raise ValueError("缺少必填的 .sigmf-meta 内容（meta_text 或 meta_base64）")

    try:
        meta_obj = json.loads(raw_meta_text)
    except ValueError as exc:
        raise ValueError(f".sigmf-meta 不是合法 JSON: {exc}") from exc
    if not isinstance(meta_obj, dict):
        raise ValueError(".sigmf-meta 根对象必须为 JSON dict")

    data_b64 = body.get("data_base64")
    if not isinstance(data_b64, str) or not data_b64.strip():
        raise ValueError("缺少必填的 .sigmf-data 内容（data_base64）")
    # 兼容 data:...;base64, 前缀
    if "," in data_b64[:64] and "base64," in data_b64[:64]:
        data_b64 = data_b64.split("base64,", 1)[1]
    try:
        raw_data = base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f".sigmf-data base64 解码失败: {exc}") from exc
    if not raw_data:
        raise ValueError(".sigmf-data 数据为空，无法识别或导入")
    if len(raw_data) > MAX_UPLOAD_DATA_BYTES:
        raise ValueError(
            f".sigmf-data 体积 {len(raw_data)} 字节超过浏览器上传上限 "
            f"{MAX_UPLOAD_DATA_BYTES // (1024 * 1024)} MiB，请改用「本机路径」导入"
        )
    return meta_obj, raw_data, meta_name


def _paired_data_path(meta_path: str, meta_obj: dict) -> str:
    """定位 .sigmf-meta 对应的 .sigmf-data 文件路径。"""
    if meta_path.endswith(".sigmf-meta"):
        stem_data = meta_path[: -len(".sigmf-meta")] + ".sigmf-data"
    else:
        stem_data = os.path.splitext(meta_path)[0] + ".sigmf-data"
    if os.path.isfile(stem_data):
        return stem_data
    g = meta_obj.get("global") if isinstance(meta_obj.get("global"), dict) else {}
    dataset_rel = g.get("core:dataset")
    if isinstance(dataset_rel, str) and dataset_rel.strip():
        cand = os.path.join(os.path.dirname(meta_path), os.path.basename(dataset_rel.strip()))
        if os.path.isfile(cand):
            return cand
    return stem_data


def resolve_local_sigmf_pair(sigmf_path: object) -> "tuple[str, str, dict]":
    """校验本机 .sigmf-meta 与配对非空 .sigmf-data，返回 (abs_meta, abs_data, meta_dict)。"""
    if not isinstance(sigmf_path, str) or not sigmf_path.strip():
        raise ValueError("sigmf_path 必须为非空本机 .sigmf-meta 路径")
    abs_meta = os.path.abspath(os.path.expanduser(sigmf_path.strip()))
    if not os.path.isfile(abs_meta):
        raise ValueError(f"找不到 .sigmf-meta 文件: {abs_meta}")
    try:
        with open(abs_meta, "r", encoding="utf-8") as fh:
            meta_obj = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError(f".sigmf-meta 读取或解析失败: {abs_meta} ({exc})") from exc
    if not isinstance(meta_obj, dict):
        raise ValueError(f".sigmf-meta 根对象必须为 JSON dict: {abs_meta}")

    data_path = _paired_data_path(abs_meta, meta_obj)
    if not os.path.isfile(data_path) or os.path.getsize(data_path) == 0:
        raise ValueError(f"缺少非空配对 .sigmf-data 文件: {data_path}")
    return abs_meta, data_path, meta_obj


def _extract_meta_hints(meta_obj: dict) -> dict:
    """从 SigMF meta 提取频率 MHz、数据类型与可选真值样式。"""
    g = meta_obj.get("global") if isinstance(meta_obj.get("global"), dict) else {}
    captures = meta_obj.get("captures") if isinstance(meta_obj.get("captures"), list) else []
    freq_mhz = None
    if captures and isinstance(captures[0], dict):
        freq_hz = captures[0].get("core:frequency")
        if isinstance(freq_hz, (int, float)) and not isinstance(freq_hz, bool) and math.isfinite(freq_hz):
            freq_mhz = round(float(freq_hz) / 1e6, 6)
    truth_style = None
    annots = meta_obj.get("annotations") if isinstance(meta_obj.get("annotations"), list) else []
    for ann in annots:
        if isinstance(ann, dict) and isinstance(ann.get("jam:style"), str) and ann["jam:style"].strip():
            truth_style = ann["jam:style"].strip()
            break
    return {
        "freq_mhz": freq_mhz,
        "datatype": g.get("core:datatype") if isinstance(g.get("core:datatype"), str) else None,
        "truth_style": truth_style,
    }


def list_local_sigmf_candidates(search_dir: str, limit: int = 80) -> "list[dict]":
    """扫描本机目录（含两层子目录与 recordings/）中完整的 SigMF 配对文件。"""
    if not isinstance(search_dir, str) or not search_dir.strip():
        raise ValueError("dir 必须为非空目录路径")
    root = os.path.abspath(os.path.expanduser(search_dir.strip()))
    if not os.path.isdir(root):
        raise ValueError(f"目录不存在或不可读: {root}")

    found: list[dict] = []
    root_depth = root.rstrip(os.sep).count(os.sep)
    for cur_dir, dirnames, filenames in os.walk(root):
        depth = cur_dir.rstrip(os.sep).count(os.sep) - root_depth
        if depth >= 2:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fname in sorted(filenames):
            if not fname.endswith(".sigmf-meta"):
                continue
            meta_path = os.path.join(cur_dir, fname)
            try:
                _, data_path, meta_obj = resolve_local_sigmf_pair(meta_path)
                hints = _extract_meta_hints(meta_obj)
                found.append(
                    {
                        "name": fname,
                        "path": meta_path,
                        "size_bytes": int(os.path.getsize(data_path)),
                        "freq_mhz": hints["freq_mhz"],
                        "datatype": hints["datatype"],
                        "truth_style": hints["truth_style"],
                    }
                )
            except ValueError:
                continue
            if len(found) >= limit:
                return found
    return found


_BYTES_PER_SAMPLE = {"cf32_le": 8, "ci16_le": 4, "ci8_le": 2}


def _normalize_sigmf_meta(meta_obj: dict, data_size: int, dataset_filename: str) -> dict:
    """补齐内部 SigMF 解析器所需的兼容字段（core:dataset / core:num_samples / captures），不覆盖已有字段。"""
    cleaned = dict(meta_obj)
    glob = dict(cleaned.get("global")) if isinstance(cleaned.get("global"), dict) else {}
    glob["core:dataset"] = dataset_filename
    datatype = glob.get("core:datatype") or glob.get("datatype")
    if "core:num_samples" not in glob and "num_samples" not in glob:
        bps = _BYTES_PER_SAMPLE.get(str(datatype))
        if bps and data_size > 0 and data_size % bps == 0:
            glob["core:num_samples"] = data_size // bps
    cleaned["global"] = glob
    if not isinstance(cleaned.get("captures"), list) or not cleaned["captures"]:
        cleaned["captures"] = [{"core:sample_start": 0}]
    return cleaned


def infer_uploaded_sigmf(body: dict, *, index_path: str, runs_root: str) -> dict:
    """暂存上传的 SigMF 文件对并调用 infer_style_entry 完成识别（用后即删）。"""
    meta_obj, raw_data, meta_name = parse_sigmf_upload(body)
    stem = meta_name[:-len(".sigmf-meta")] if meta_name.endswith(".sigmf-meta") else "uploaded"
    stem = os.path.basename(stem) or "uploaded"
    cleaned_meta = _normalize_sigmf_meta(meta_obj, len(raw_data), f"{stem}.sigmf-data")

    with tempfile.TemporaryDirectory(prefix="infer_upload_") as tmp_dir:
        meta_path = os.path.join(tmp_dir, f"{stem}.sigmf-meta")
        data_path = os.path.join(tmp_dir, f"{stem}.sigmf-data")
        with open(meta_path, "w", encoding="utf-8") as fh:
            json.dump(cleaned_meta, fh, ensure_ascii=False, indent=2)
        with open(data_path, "wb") as fh:
            fh.write(raw_data)

        source: dict = {
            "sigmf_path": meta_path,
            "index_path": index_path,
            "runs_root": runs_root,
        }
        if body.get("model"):
            source["model"] = body["model"]
        if body.get("nfft") is not None:
            source["nfft"] = body["nfft"]
        result = infer_style_entry(source)
        result["iq_source"] = f"upload:{meta_name}"
        return result


def import_sigmf_to_dataset(
    body: dict,
    *,
    runs_root: str,
    index_path: str,
) -> dict:
    """将自定义 SigMF 文件（上传或本机路径）导入 runs_root 并登记进数据集索引。"""
    if not isinstance(body, dict):
        raise ValueError("请求体必须为 JSON 对象")
    run_id = _sanitize_run_id(body.get("run_id"))
    run_dir = os.path.join(runs_root, run_id)
    if os.path.exists(run_dir):
        raise FileExistsError(f"运行标识已存在，请更换 run_id: {run_id!r}")

    src_data_path: str | None = None
    raw_data: bytes | None = None
    if isinstance(body.get("sigmf_path"), str) and body["sigmf_path"].strip():
        _, src_data_path, meta_obj = resolve_local_sigmf_pair(body["sigmf_path"])
    else:
        meta_obj, raw_data, _ = parse_sigmf_upload(body)

    hints = _extract_meta_hints(meta_obj)
    raw_freq = body.get("freq_mhz")
    if raw_freq is not None and str(raw_freq).strip() != "":
        try:
            freq_mhz = float(raw_freq)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"freq_mhz 必须为有限数值，实际: {raw_freq!r}") from exc
        if not math.isfinite(freq_mhz) or freq_mhz <= 0:
            raise ValueError(f"freq_mhz 必须为正有限数，实际: {raw_freq!r}")
    elif hints["freq_mhz"] is not None:
        freq_mhz = hints["freq_mhz"]
    else:
        freq_mhz = 2400.0

    power_dbm = None
    if body.get("power_dbm") is not None and str(body.get("power_dbm")).strip() != "":
        try:
            power_dbm = float(body["power_dbm"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"power_dbm 必须为数值，实际: {body.get('power_dbm')!r}") from exc
        if not math.isfinite(power_dbm):
            raise ValueError("power_dbm 不能为 NaN/Inf")

    raw_style = body.get("style")
    if isinstance(raw_style, str) and raw_style.strip() and raw_style.strip() != "未知":
        effective_style = raw_style.strip()
        has_explicit_style = True
    elif hints["truth_style"] is not None:
        effective_style = hints["truth_style"]
        has_explicit_style = True
    else:
        effective_style = "未知"
        has_explicit_style = False

    raw_backend = body.get("backend")
    effective_backend = (
        raw_backend.strip() if isinstance(raw_backend, str) and raw_backend.strip() else "B210Backend"
    )
    date_str = datetime.now().strftime("%Y%m%d")

    rec_dir = os.path.join(run_dir, "recordings")
    os.makedirs(rec_dir, exist_ok=True)
    meta_out = os.path.join(rec_dir, f"{run_id}.sigmf-meta")
    data_out = os.path.join(rec_dir, f"{run_id}.sigmf-data")

    data_bytes_len = os.path.getsize(src_data_path) if src_data_path is not None else len(raw_data or b"")
    written_meta = _normalize_sigmf_meta(meta_obj, data_bytes_len, f"{run_id}.sigmf-data")
    with open(meta_out, "w", encoding="utf-8") as fh:
        json.dump(written_meta, fh, ensure_ascii=False, indent=2)
    if src_data_path is not None:
        shutil.copyfile(src_data_path, data_out)
    else:
        assert raw_data is not None
        with open(data_out, "wb") as fh:
            fh.write(raw_data)

    # 写出最小 result.json（供 index_dataset('rebuild') 后续全量重建保留该条目）
    with open(os.path.join(run_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(
            {
                "status": "done",
                "backend": effective_backend,
                "imported": True,
                "started_at": datetime.now(timezone.utc).timestamp(),
            },
            fh,
            ensure_ascii=False,
            indent=2,
        )

    # 无标准答案时不在 scenario.yaml 写入伪造 style，让 infer_style_entry 如实返回 truth=None
    import yaml

    scenario_copy: dict = {
        "freq_hz": freq_mhz * 1e6,
        "backend": "b210" if "b210" in effective_backend.lower() else (
            "sim" if "sim" in effective_backend.lower() else effective_backend
        ),
    }
    if power_dbm is not None:
        scenario_copy["power_dbm"] = power_dbm
    if has_explicit_style:
        scenario_copy["style"] = effective_style
    with open(os.path.join(run_dir, "scenario.yaml"), "w", encoding="utf-8") as fh:
        yaml.safe_dump(scenario_copy, fh, allow_unicode=True, sort_keys=False)

    index_dataset(
        "register",
        record={
            "run_id": run_id,
            "path": rec_dir,
            "style": effective_style,
            "freq_mhz": freq_mhz,
            "date": date_str,
            "backend": effective_backend,
            "imported": True,
        },
        index_path=index_path,
        runs_root=runs_root,
        update=True,
    )
    return {
        "imported": True,
        "run_id": run_id,
        "style": effective_style,
        "has_truth": has_explicit_style,
        "freq_mhz": freq_mhz,
        "backend": effective_backend,
        "sigmf_path": meta_out,
    }
