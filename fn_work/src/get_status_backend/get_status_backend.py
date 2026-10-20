"""后端状态端点（R104）——重写规约与签名意图详见 fn_docs/responsibility.md 域二十六。

只读口径（R104 边界「探测不得打开/占用设备」）：``autodetect_backend`` 的自动
路径在探测命中后会调用 ``open_b210_backend`` 真打开设备（占用 USB/会话），不能
用于状态端点；本函数复用其**只读探测层** ``probe_uhd_devices``（仅枚举
``uhd_find_devices`` 的 CLI 输出，不建立 UHD 会话），并镜像同一决策口径：
探测命中→``probe_hit``/``b210``；无设备/探测失败/结果自相矛盾→
``auto_fallback`` 或 ``error``/``sim``（与 ``autodetect_backend`` 的降级原因
同源，但不真去打开 sim）。无设备不假绿：``available=False`` 且
``status='unavailable'`` 原样返回，绝不抛异常。
"""
from __future__ import annotations

from src.autodetect_backend.probe_uhd_devices import probe_uhd_devices

__all__ = ["get_status_backend"]

#: 探测来源口径（供页面/日志如实标注：只读枚举，不是打开设备后的在位证明）。
PROBE_SOURCE = "probe_uhd_devices（uhd_find_devices 只读枚举，不打开/占用设备）"

#: 设备摘要长度上限（防异常工具输出撑爆 note，量级同 autodetect_backend）。
_DEVICE_SUMMARY_MAX = 300

#: 设备公开字段（只回传解析后的最小事实，不回传 raw CLI 全文）。
_DEVICE_KEYS = ("index", "serial", "product", "type")


def _public_devices(devices: object) -> list:
    """探测设备段公开化：只取 index/serial/product/type，非法条目丢弃。"""
    if not isinstance(devices, list):
        return []
    public: list = []
    for device in devices:
        if not isinstance(device, dict):
            continue
        row = {}
        for key in _DEVICE_KEYS:
            value = device.get(key)
            if value is not None and not isinstance(value, (str, int, float, bool)):
                value = str(value)
            row[key] = value
        public.append(row)
    return public


def _device_summary(devices: list) -> str:
    """设备段紧凑摘要（index/serial/product/type），超长截断。"""
    parts = [
        f"#{device.get('index')} serial={device.get('serial')} "
        f"product={device.get('product')} type={device.get('type')}"
        for device in devices
    ]
    summary = "; ".join(parts)
    if not summary:
        return "无设备段"
    if len(summary) > _DEVICE_SUMMARY_MAX:
        return summary[:_DEVICE_SUMMARY_MAX] + "...(截断)"
    return summary


def _unavailable(note: str, decision: str, devices: list) -> dict:
    """不可用返回式：无设备/探测失败不假绿，backend 标降级目标 sim。"""
    return {
        "backend": "sim",
        "kind": "sim",
        "available": False,
        "status": "unavailable",
        "source": PROBE_SOURCE,
        "decision": decision,
        "devices": devices,
        "note": note,
    }


def get_status_backend() -> dict:
    """只读探测后端在位状态（不打开/占用设备）——详见 fn_docs/responsibility.md。

    Returns:
        dict：``{'backend', 'kind', 'available', 'status', 'source', 'decision',
        'devices', 'note'}``。探测命中→``backend='b210'``/``available=True``/
        ``status='available'``/``decision='probe_hit'``；无设备→``backend='sim'``
        （自动决策降级目标）/``available=False``/``status='unavailable'``；
        探测 CLI 失败→同不可用且 ``decision='error'``（原因进 note）。``source``
        恒为只读探测口径（``uhd_find_devices`` 枚举，未建立设备会话）。

    错误:
        不抛出——探测异常/返回形状异常一律收敛为 ``available=False`` 的
        ``status='unavailable'`` 结果并附原因。
    """
    try:
        probe = probe_uhd_devices()
    except Exception as exc:  # noqa: BLE001 - 状态端点承诺不反杀
        return _unavailable(
            f"探测异常，后端不可用: {type(exc).__name__}: {exc}"
            "（只读枚举路径，未打开/占用设备）",
            decision="error",
            devices=[],
        )
    if not isinstance(probe, dict):
        return _unavailable(
            f"探测结果形状异常（应为 dict，实际 {type(probe).__name__}），"
            "后端不可用（只读枚举路径，未打开/占用设备）",
            decision="error",
            devices=[],
        )

    devices = _public_devices(probe.get("devices"))
    error = probe.get("error")
    # 与 autodetect_backend._autodetect_via_probe 同序决策：CLI 错误优先，
    # 其次 available，再次设备段空（矛盾态）。
    if error:
        reason = f"探测失败: {error}"
        decision = "error"
    elif not probe.get("available"):
        reason = "未探测到设备（no_device）"
        decision = "auto_fallback"
    elif not devices:
        reason = "探测结果自相矛盾（available=True 但无设备段，probe_inconsistent）"
        decision = "auto_fallback"
    else:
        summary = _device_summary(devices)
        return {
            "backend": "b210",
            "kind": "b210",
            "available": True,
            "status": "available",
            "source": PROBE_SOURCE,
            "decision": "probe_hit",
            "devices": devices,
            "note": (
                f"探测命中 B210 在位（{summary}）——自动决策将选择 b210；"
                "只读枚举，未打开/占用设备"
            ),
        }
    return _unavailable(
        f"{reason}——自动决策将降级 sim；只读枚举，未打开/占用设备",
        decision=decision,
        devices=devices,
    )
