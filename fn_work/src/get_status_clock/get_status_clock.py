"""时钟状态端点（R104）——重写规约与签名意图详见 fn_docs/responsibility.md 域二十六。

来源口径（不冒充实时）：

- ``实时``：仅当调用方注入当前**已打开**的后端对象时，走
  ``resolve_clock_reference(backend)``（与 run_demo 运行期同一路径）；不新开/
  不占用设备。
- ``最近运行``：无实时后端时读 report_root 中最新一轮运行（排序与
  ``/api/runs/summaries`` 同源——``list_run_summaries`` 新建在前）的
  result.json ``clock_ref``——这是运行期记录的时基事实，不是当前实时探测。
- ``未记录``：无运行/最新运行无 result.json/未记录 clock_ref → ``unavailable``
  不假绿；不回溯更早运行、不拿 ``resolve_clock_reference(None)`` 的 software
  默认值冒充实时。

``software`` 参考如实标 ``status='degraded'``（软件钟=运行期降级结果），
``gpsdo``/``external`` 标 ``available``。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from src.list_run_summaries.list_run_summaries import list_run_summaries
from src.resolve_clock_reference.resolve_clock_reference import resolve_clock_reference

__all__ = ["get_status_clock", "DEFAULT_REPORT_ROOT"]

#: 缺省 report_root（仓库根锚定 fn_work/runs——cwd 无关；端点恒注入
#: deps['report_root']，此缺省仅供无参直调/测试）。
DEFAULT_REPORT_ROOT = str(
    Path(__file__).resolve().parents[3] / "fn_work" / "runs"
)

#: 来源口径三值（页面/日志原样展示）。
SOURCE_LIVE = "实时"
SOURCE_LATEST_RUN = "最近运行"
SOURCE_UNRECORDED = "未记录"

#: result.json 中时钟参考的字段名（finalize_run 落键）。
_CLOCK_FIELD = "clock_ref"


def _unavailable(
    note: str,
    source: str,
    run_id: str | None = None,
    warnings: list | None = None,
) -> dict:
    """不可用返回式：clock_ref=None、available=False、status='unavailable'。"""
    return {
        "clock_ref": None,
        "source": source,
        "available": False,
        "status": "unavailable",
        "note": note,
        "run_id": run_id,
        "warnings": list(warnings or []),
    }


def _clock_result(
    clock_ref: object,
    source: str,
    run_id: str | None,
    note: str,
    warnings: list | None = None,
) -> dict:
    """可用返回式：software 标 degraded（软件钟），其余标 available。"""
    ref = clock_ref.strip() if isinstance(clock_ref, str) else ""
    if not ref:
        return _unavailable(
            f"时钟参考缺失（{source}）——不假绿",
            source=source,
            run_id=run_id,
            warnings=warnings,
        )
    return {
        "clock_ref": ref,
        "source": source,
        "available": True,
        "status": "degraded" if ref == "software" else "available",
        "note": note,
        "run_id": run_id,
        "warnings": list(warnings or []),
    }


def _read_result(report_root: str, run_id: object) -> dict | None:
    """读某轮 result.json → dict|None（缺失/不可读/损坏/非对象→None，不抛）。"""
    if not isinstance(run_id, str) or not run_id:
        return None
    path = os.path.join(report_root, run_id, "result.json")
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def get_status_clock(
    report_root: str | None = None, backend: object | None = None
) -> dict:
    """返回时钟参考状态与来源（最近运行/实时）；无值→unavailable——详见责任文档。

    Args:
        report_root: 运行根目录|None（缺省 None=仓库根锚定 ``fn_work/runs``；
            端点注入 deps['report_root']）；非 str/PathLike→不抛，按不可用返回。
        backend: 当前已打开后端对象|None（仅显式注入时走实时口径；None=读最近
            运行记录，不打开/占用设备）。

    Returns:
        dict：``{'clock_ref', 'source', 'available', 'status', 'note', 'run_id',
        'warnings'}``。source ∈ 实时/最近运行/未记录；status ∈
        available/degraded/unavailable；software 参考→degraded（软件钟），
        无运行或无记录→unavailable 且 clock_ref=None。

    错误:
        不抛出——解析/读盘异常收敛为 ``available=False`` 的 unavailable 结果
        并附原因。
    """
    if backend is not None:
        try:
            resolved = resolve_clock_reference(backend)
        except Exception as exc:  # noqa: BLE001 - resolve 承诺不抛，仍兜底
            return _unavailable(
                f"实时时钟解析异常: {type(exc).__name__}: {exc}",
                source=SOURCE_LIVE,
            )
        if not isinstance(resolved, dict):
            return _unavailable(
                f"实时时钟解析结果形状异常（应为 dict，实际 "
                f"{type(resolved).__name__}）",
                source=SOURCE_LIVE,
            )
        warnings = [str(item) for item in (resolved.get("warnings") or [])]
        note = (
            "实时口径：对当前已打开后端调用 resolve_clock_reference"
            "（与 run_demo 运行期同路径，不新开/占用设备）"
        )
        if warnings:
            note += "；警告: " + "; ".join(warnings)
        return _clock_result(
            resolved.get(_CLOCK_FIELD), SOURCE_LIVE, None, note, warnings
        )

    root = DEFAULT_REPORT_ROOT if report_root is None else report_root
    if isinstance(root, os.PathLike):
        root = os.fspath(root)
    if not isinstance(root, str) or not root.strip():
        return _unavailable(
            f"report_root 形状不符（须为非空 str/PathLike|None），实际 "
            f"{type(root).__name__}: {root!r}",
            source=SOURCE_UNRECORDED,
        )

    try:
        rows = list_run_summaries(root)
    except Exception as exc:  # noqa: BLE001 - 状态端点承诺不反杀
        return _unavailable(
            f"运行记录读取失败: {type(exc).__name__}: {exc}",
            source=SOURCE_UNRECORDED,
        )
    if not rows:
        return _unavailable(
            "无运行记录（未记录时钟参考）——不拿 software 默认值冒充实时；"
            "请先跑一轮或注入实时后端",
            source=SOURCE_UNRECORDED,
        )

    latest = rows[0]
    run_id = latest.get("run_id")
    payload = _read_result(root, run_id)
    if payload is None:
        return _unavailable(
            f"最近运行 {run_id} 无 result.json 或不可读——未记录时钟参考"
            "（不回溯更早运行，不冒充实时）",
            source=SOURCE_UNRECORDED,
            run_id=run_id if isinstance(run_id, str) else None,
        )
    clock_ref = payload.get(_CLOCK_FIELD)
    if not isinstance(clock_ref, str) or not clock_ref.strip():
        return _unavailable(
            f"最近运行 {run_id} 未记录 clock_ref（不回溯更早运行，不冒充实时）",
            source=SOURCE_UNRECORDED,
            run_id=run_id if isinstance(run_id, str) else None,
        )

    note = (
        f"来源：最近运行 {run_id} 的 result.json（运行期 "
        "resolve_clock_reference 记录）；非实时探测，不冒充实时"
    )
    if clock_ref.strip() == "software":
        note += "；软件钟=运行期降级结果"
    return _clock_result(clock_ref, SOURCE_LATEST_RUN, run_id, note)
