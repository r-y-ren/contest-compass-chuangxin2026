"""把一条录音裁成只含标注窗的 SigMF 对（前后各留余量，标注与样本序号相应平移；R197）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import json
import math
import os
from numbers import Real
from typing import Any

__all__ = ["trim_to_annotations"]

# datatype -> 每复样本字节数（兼容仓内 read_sigmf_timeline 及常见 SigMF 复数格式）
_BYTES_PER_SAMPLE: dict[str, int] = {
    "cf32_le": 8,
    "ci16_le": 4,
    "ci8_le": 2,
    "cf64_le": 16,
    "ci32_le": 8,
    "cu16_le": 4,
    "cu8_le": 2,
}

_COPY_CHUNK_BYTES = 1024 * 1024


def _reject_nonfinite(literal: str) -> float:
    raise ValueError(f"SigMF 元数据包含非有限数字字面量: {literal}")


def _field(obj: dict[str, Any], name: str) -> Any:
    if f"core:{name}" in obj:
        return obj[f"core:{name}"]
    return obj.get(name)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_real(value: Any) -> bool:
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """合并重叠或相邻半开区间 [start, end)。"""
    valid = sorted((s, e) for s, e in intervals if e > s)
    if not valid:
        return []
    merged: list[tuple[int, int]] = [valid[0]]
    for start, end in valid[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _build_trimmed_captures(
    src_captures: list[dict[str, Any]],
    segment_offsets: list[tuple[int, int, int]],
    dst_samples: int,
    sample_rate: float,
) -> list[dict[str, Any]]:
    """根据保留片段偏移重建严格升序的 captures 数组。"""
    if dst_samples == 0:
        return []
    if not src_captures:
        return [{"core:sample_start": 0}]

    parsed_caps: list[tuple[int, dict[str, Any]]] = []
    for cap in src_captures:
        if not isinstance(cap, dict):
            raise ValueError(f"capture 条目必须为 dict: {cap!r}")
        cap_start = _field(cap, "sample_start")
        if not _is_int(cap_start) or cap_start < 0:
            raise ValueError(f"capture.sample_start 非法: {cap_start!r}")
        parsed_caps.append((cap_start, cap))
    parsed_caps.sort(key=lambda item: item[0])

    new_captures: list[dict[str, Any]] = []
    for seg_start, seg_end, dst_offset in segment_offsets:
        active_start, active_cap = parsed_caps[0]
        for cap_start, cap in parsed_caps:
            if cap_start <= seg_start:
                active_start, active_cap = cap_start, cap
            else:
                break

        cap_copy = dict(active_cap)
        cap_copy.pop("sample_start", None)
        cap_copy["core:sample_start"] = dst_offset
        if "jam:window_start_ts" in cap_copy and _is_finite_real(
            cap_copy["jam:window_start_ts"]
        ):
            delta_ms = (seg_start - active_start) * 1000.0 / sample_rate
            cap_copy["jam:window_start_ts"] = float(cap_copy["jam:window_start_ts"]) + delta_ms
        new_captures.append(cap_copy)

        for cap_start, cap in parsed_caps:
            if seg_start < cap_start < seg_end:
                inner_copy = dict(cap)
                inner_copy.pop("sample_start", None)
                inner_copy["core:sample_start"] = dst_offset + (cap_start - seg_start)
                new_captures.append(inner_copy)

    return new_captures


def _map_annotation_start(
    c_start: int,
    c_len: int,
    segment_offsets: list[tuple[int, int, int]],
    dst_samples: int,
    total_samples: int,
) -> int:
    """将原文件样本坐标映射到裁剪后数据流坐标。"""
    for seg_start, seg_end, dst_offset in segment_offsets:
        if c_len > 0 and seg_start <= c_start and c_start + c_len <= seg_end:
            return dst_offset + (c_start - seg_start)
        if c_len == 0 and seg_start <= c_start <= seg_end:
            return dst_offset + (c_start - seg_start)
    if c_start >= total_samples:
        return dst_samples
    return 0


def trim_to_annotations(
    src_meta: str,
    src_data: str,
    dst_meta: str,
    dst_data: str,
    margin_s: float = 0.1,
) -> dict:
    """把一条录音裁成只含标注窗的 SigMF 对（前后各留余量，标注与样本序号相应平移；R197）。"""
    if not _is_finite_real(margin_s) or float(margin_s) < 0:
        raise ValueError(f"margin_s 须为非负有限实数，收到: {margin_s!r}")
    margin = float(margin_s)

    if not os.path.isfile(src_meta):
        raise FileNotFoundError(f"源 SigMF 元数据文件不存在: {src_meta}")
    if not os.path.isfile(src_data):
        raise FileNotFoundError(f"源 SigMF 数据文件不存在: {src_data}")

    # 同源同目标会先以 "wb" 截断数据文件再读，造成不可恢复的数据丢失。
    src_meta_abs = os.path.realpath(src_meta)
    src_data_abs = os.path.realpath(src_data)
    dst_meta_abs = os.path.realpath(os.path.abspath(dst_meta))
    dst_data_abs = os.path.realpath(os.path.abspath(dst_data))
    if src_data_abs == dst_data_abs:
        raise ValueError(
            f"dst_data 不可与 src_data 指向同一路径（会截断源数据）: {src_data_abs}"
        )
    if src_meta_abs == dst_meta_abs:
        raise ValueError(
            f"dst_meta 不可与 src_meta 指向同一路径（就地覆写非本函数契约）: {src_meta_abs}"
        )

    with open(src_meta, "r", encoding="utf-8") as fh:
        meta = json.load(fh, parse_constant=_reject_nonfinite)
    if not isinstance(meta, dict):
        raise ValueError(f"SigMF 元数据根必须为 JSON 对象: {src_meta}")

    glob = meta.get("global")
    if not isinstance(glob, dict):
        raise ValueError(f"SigMF 元数据缺少 global 对象: {src_meta}")

    sample_rate_raw = _field(glob, "sample_rate")
    if not _is_finite_real(sample_rate_raw) or float(sample_rate_raw) <= 0:
        raise ValueError(f"global.sample_rate 缺失或非法: {sample_rate_raw!r}")
    sample_rate = float(sample_rate_raw)

    datatype = _field(glob, "datatype")
    if not isinstance(datatype, str) or datatype not in _BYTES_PER_SAMPLE:
        raise ValueError(f"不支持的 SigMF datatype: {datatype!r}")
    bytes_per_sample = _BYTES_PER_SAMPLE[datatype]

    file_bytes = os.path.getsize(src_data)
    if file_bytes % bytes_per_sample != 0:
        raise ValueError(
            f"数据文件字节数 {file_bytes} 不能被样本字节数 {bytes_per_sample} 整除: {src_data}"
        )
    total_samples = file_bytes // bytes_per_sample

    declared_num = _field(glob, "num_samples")
    if declared_num is not None:
        if not _is_int(declared_num) or declared_num < 0:
            raise ValueError(f"global.num_samples 非法: {declared_num!r}")
        if declared_num != total_samples:
            raise ValueError(
                f"global.num_samples={declared_num} 与数据文件样本数 {total_samples} 不符: {src_data}"
            )

    raw_annotations = meta.get("annotations", [])
    if not isinstance(raw_annotations, list):
        raise ValueError(f"SigMF annotations 必须为数组: {src_meta}")

    src_captures = meta.get("captures", [])
    if not isinstance(src_captures, list):
        raise ValueError(f"SigMF captures 必须为数组: {src_meta}")

    margin_samples = int(round(margin * sample_rate))
    clamped_count = 0
    clamped_records: list[tuple[dict[str, Any], int, int]] = []
    raw_windows: list[tuple[int, int]] = []

    for ann in raw_annotations:
        if not isinstance(ann, dict):
            raise ValueError(f"annotation 条目必须为 JSON 对象: {ann!r}")
        orig_start = _field(ann, "sample_start")
        orig_count = _field(ann, "sample_count")
        if not _is_int(orig_start) or not _is_int(orig_count):
            raise ValueError(
                f"annotation sample_start/sample_count 须为整数: {orig_start!r}/{orig_count!r}"
            )

        raw_end = orig_start + max(0, orig_count)
        out_of_bounds = orig_start < 0 or orig_count < 0 or raw_end > total_samples
        if out_of_bounds:
            clamped_count += 1

        c_start = max(0, min(orig_start, total_samples))
        c_end = max(c_start, min(raw_end, total_samples))
        c_len = c_end - c_start
        clamped_records.append((ann, c_start, c_len))

        if c_len > 0 or not out_of_bounds:
            win_start = max(0, c_start - margin_samples)
            win_end = min(total_samples, c_end + margin_samples)
            if win_end > win_start:
                raw_windows.append((win_start, win_end))

    kept_segments = _merge_intervals(raw_windows)
    segment_offsets: list[tuple[int, int, int]] = []
    dst_samples = 0
    for seg_start, seg_end in kept_segments:
        segment_offsets.append((seg_start, seg_end, dst_samples))
        dst_samples += seg_end - seg_start

    new_annotations: list[dict[str, Any]] = []
    for ann, c_start, c_len in clamped_records:
        new_start = _map_annotation_start(
            c_start, c_len, segment_offsets, dst_samples, total_samples
        )
        ann_copy = dict(ann)
        ann_copy.pop("sample_start", None)
        ann_copy.pop("sample_count", None)
        ann_copy["core:sample_start"] = new_start
        ann_copy["core:sample_count"] = c_len
        new_annotations.append(ann_copy)

    new_captures = _build_trimmed_captures(
        src_captures, segment_offsets, dst_samples, sample_rate
    )

    new_global = dict(glob)
    new_global.pop("num_samples", None)
    new_global["core:num_samples"] = dst_samples

    new_meta = dict(meta)
    new_meta["global"] = new_global
    new_meta["captures"] = new_captures
    new_meta["annotations"] = new_annotations

    dst_data_dir = os.path.dirname(os.path.abspath(dst_data))
    dst_meta_dir = os.path.dirname(os.path.abspath(dst_meta))
    os.makedirs(dst_data_dir, exist_ok=True)
    os.makedirs(dst_meta_dir, exist_ok=True)

    with open(src_data, "rb") as src_fh, open(dst_data, "wb") as dst_fh:
        for seg_start, seg_end, _ in segment_offsets:
            src_fh.seek(seg_start * bytes_per_sample)
            remaining = (seg_end - seg_start) * bytes_per_sample
            while remaining > 0:
                chunk = src_fh.read(min(_COPY_CHUNK_BYTES, remaining))
                if not chunk:
                    raise OSError(f"读取源数据提前到达 EOF: {src_data}")
                dst_fh.write(chunk)
                remaining -= len(chunk)

    with open(dst_meta, "w", encoding="utf-8") as meta_fh:
        json.dump(new_meta, meta_fh, ensure_ascii=False, indent=2)
        meta_fh.write("\n")

    return {
        "meta_path": str(dst_meta),
        "data_path": str(dst_data),
        "src_samples": total_samples,
        "dst_samples": dst_samples,
        "num_annotations": len(new_annotations),
        "clamped_annotations": clamped_count,
        "segments": [[s, e] for s, e in kept_segments],
    }
