"""派生值行号清单原子写（R105-B′）。

清单 ``report_derived.json`` 只登记**派生值所在行号**——不承载数值/单位/来源/
公式，结构固定为::

    {"version": 1, "derived_lines": [19, 21, 22]}

``derived_lines`` 须为 ``list[int]``：元素为正整数（非 bool）、列表升序去重后
落盘。空 list 合法（报告无派生值也留档——清单存在即生成代次戳）。本模块只做
形状校验与原子落盘（同目录临时文件 + :func:`os.replace`），不解释行号语义：

- 校验先于任何落盘动作；非法输入抛 :class:`ValueError`，不产生临时件；
- 写 JSON/``os.replace`` 失败清理临时件并抛 :class:`OSError`——不留下半截
  清单、不破坏既有文件。
"""
from __future__ import annotations

import json
import os
import tempfile

__all__ = ["write_report_manifest"]

#: 清单格式版本。
MANIFEST_VERSION = 1


def _as_path_str(value: object, name: str) -> str:
    """路径规整：os.PathLike → str；非 str/PathLike → ValueError（消息附类型）。"""
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str):
        raise ValueError(
            f"{name} 必须为 str/os.PathLike 路径，实际 {type(value).__name__}: {value!r}"
        )
    return value


def _normalize_lines(derived_lines: object) -> list[int]:
    """list[int] 正整数校验 → 升序去重 list。

    Raises:
        ValueError: 非 list；元素非 int、为 bool、<= 0。
    """
    if not isinstance(derived_lines, list):
        raise ValueError(
            f"derived_lines 必须为 list，实际 "
            f"{type(derived_lines).__name__}: {derived_lines!r}"
        )
    for idx, line_no in enumerate(derived_lines):
        if isinstance(line_no, bool) or not isinstance(line_no, int) or line_no <= 0:
            raise ValueError(
                f"derived_lines[{idx}] 必须为正整数（非 bool），实际: {line_no!r}"
            )
    return sorted(set(derived_lines))


def write_report_manifest(derived_lines, out_path):
    """校验派生值行号并原子写 report_derived.json。

    Args:
        derived_lines: list[int]——派生值行号（1-based）；允许乱序/重复，落盘前
            升序去重；空 list 合法。
        out_path: 清单落盘路径（str/os.PathLike；通常 report 同目录
            ``report_derived.json``）。

    Returns:
        str: 清单路径（out_path 的 str 形态）。

    Raises:
        ValueError: derived_lines 非 list 或元素非正整数（校验先于任何落盘动作）。
        OSError: 创建临时文件/写 JSON/``os.replace`` 失败；已清理临时件，
            既有目标文件不被破坏。
    """
    normalized = _normalize_lines(derived_lines)
    path = _as_path_str(out_path, "out_path")
    directory = os.path.dirname(path) or "."
    payload = {"version": MANIFEST_VERSION, "derived_lines": normalized}
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            prefix=".report_derived.", suffix=".tmp", dir=directory
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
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
