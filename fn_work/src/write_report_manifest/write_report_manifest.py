"""派生值清单原子写（R105-B）——重写规约与签名意图详见 fn_docs/responsibility.md 域二十六。

清单 ``report_derived.json`` 是报告派生值的唯一结构化通道：每个条目承载
``value``/``unit``/``line_no``（1-based）/``source``/``formula``。本模块只做
形状校验与原子落盘（同目录临时文件 + :func:`os.replace`），不解释来源语义：

- 形状：entries 须为 list；条目须为 dict；``value`` 为有限数值（int/float，非
  bool，float 须有限）；``unit`` 为非空 str；``line_no`` 为正整数（非 bool）；
  ``source`` 为 dict 且含非空 ``kind``/``file``（可再带 ``key``/``value``，
  存在时类型必须是 str/数值）。空清单合法（写 ``[]``）。
- 原子写：校验通过后才在目标同目录创建临时文件，写 JSON 后 ``os.replace``；
  任一步失败清理临时件并抛 :class:`OSError`——不留下半截清单、不破坏既有文件。
"""
from __future__ import annotations

import json
import math
import os
import tempfile

__all__ = ["write_report_manifest"]


def _as_path_str(value: object, name: str) -> str:
    """路径规整：os.PathLike → str；非 str/PathLike → ValueError（消息附类型）。"""
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str):
        raise ValueError(
            f"{name} 必须为 str/os.PathLike 路径，实际 {type(value).__name__}: {value!r}"
        )
    return value


def _is_finite_number(value: object) -> bool:
    """有限数值判定：int/float 且非 bool；float 须 math.isfinite。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    return True


def _non_empty_str(value: object) -> bool:
    """非空 str（纯空白不算）。"""
    return isinstance(value, str) and bool(value.strip())


def _validate_source(source: object, idx: int) -> None:
    """source 形状校验：dict 且含非空 kind/file；可选 key/value 类型校验。"""
    if not isinstance(source, dict):
        raise ValueError(
            f"entries[{idx}].source 必须为 dict，实际 "
            f"{type(source).__name__}: {source!r}"
        )
    if not _non_empty_str(source.get("kind")):
        raise ValueError(
            f"entries[{idx}].source.kind 必须为非空 str，实际: {source.get('kind')!r}"
        )
    if not _non_empty_str(source.get("file")):
        raise ValueError(
            f"entries[{idx}].source.file 必须为非空 str，实际: {source.get('file')!r}"
        )
    if "key" in source and not _non_empty_str(source["key"]):
        raise ValueError(
            f"entries[{idx}].source.key 存在时必须为非空 str，实际: "
            f"{source['key']!r}"
        )
    if "value" in source and not _is_finite_number(source["value"]):
        raise ValueError(
            f"entries[{idx}].source.value 存在时必须为有限数值（非 bool），实际: "
            f"{source['value']!r}"
        )


def _validate_entries(entries: object) -> None:
    """清单条目形状校验（write/load 共用；空 list 合法）。

    Raises:
        ValueError: entries 非 list；条目非 dict；value/unit/line_no/source
            任一形状非法。
    """
    if not isinstance(entries, list):
        raise ValueError(
            f"entries 必须为 list，实际 {type(entries).__name__}: {entries!r}"
        )
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(
                f"entries[{idx}] 必须为 dict，实际 "
                f"{type(entry).__name__}: {entry!r}"
            )
        value = entry.get("value")
        if not _is_finite_number(value):
            raise ValueError(
                f"entries[{idx}].value 必须为有限数值（int/float 且非 bool，"
                f"拒 NaN/±inf），实际: {value!r}"
            )
        unit = entry.get("unit")
        if not _non_empty_str(unit):
            raise ValueError(
                f"entries[{idx}].unit 必须为非空 str，实际: {unit!r}"
            )
        line_no = entry.get("line_no")
        if (
            isinstance(line_no, bool)
            or not isinstance(line_no, int)
            or line_no <= 0
        ):
            raise ValueError(
                f"entries[{idx}].line_no 必须为正整数（非 bool），实际: "
                f"{line_no!r}"
            )
        if "formula" in entry and not isinstance(entry["formula"], str):
            raise ValueError(
                f"entries[{idx}].formula 存在时必须为 str，实际: "
                f"{entry['formula']!r}"
            )
        _validate_source(entry.get("source"), idx)


def write_report_manifest(entries, out_path):
    """校验派生值清单条目并原子写 report_derived.json。

    Args:
        entries: list[dict]——每项 ``{value, unit, line_no, source, formula?}``；
            形状见模块说明。空 list 合法。
        out_path: 清单落盘路径（str/os.PathLike；通常 report 同目录
            ``report_derived.json``）。

    Returns:
        str: 清单路径（out_path 的 str 形态）。

    Raises:
        ValueError: entries 非 list 或条目形状非法（校验先于任何落盘动作）。
        OSError: 创建临时文件/写 JSON/``os.replace`` 失败；已清理临时件，
            既有目标文件不被破坏。
    """
    _validate_entries(entries)
    path = _as_path_str(out_path, "out_path")
    directory = os.path.dirname(path) or "."
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            prefix=".report_derived.", suffix=".tmp", dir=directory
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
        tmp_path = None
    except Exception as exc:  # noqa: BLE001 - 统一转 OSError 并清理临时件
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        if isinstance(exc, OSError):
            raise
        raise OSError(f"写入派生值清单失败: {exc}") from exc
    return path
