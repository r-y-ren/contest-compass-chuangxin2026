"""被测通信链路设备连接状态探测（USB 串口 / NRF24 / ESP32）。

默认采取只读非侵入方式枚举 ``/dev/ttyUSB*``、``/dev/ttyACM*`` 及场景/历史上下文，
绝不在页面载入时抢占或复位正在运行的串口；仅在用户显式触发 ``identify=True`` 且
无在途实验运行时，才复用 ``probe_serial_ports``（``rts=False, dtr=False`` 防复位）
听窗判别各串口究竟接的是 NRF24 还是 ESP32。
"""
from __future__ import annotations

from glob import glob
import os
import time

__all__ = [
    "PROBE_SOURCE_ACTIVE",
    "PROBE_SOURCE_ENUM",
    "clear_probe_cache",
    "get_status_dut_links",
]

PROBE_SOURCE_ENUM = "list_ports（只读枚举 /dev/ttyUSB*|/dev/ttyACM* 与场景配置，不打开串口）"
PROBE_SOURCE_ACTIVE = "probe_serial_ports（115200bps rts=False/dtr=False 听窗判属 NRF24/ESP32）"

#: 按需听窗结果缓存：(ports_signature) -> {"ts": float, "by_port": dict[str, dict]}
_PROBE_CACHE: dict[tuple[tuple[str, str], ...], dict] = {}
_CACHE_TTL_S = 600.0


def clear_probe_cache() -> None:
    """清空按需听窗判属缓存（主要供测试隔离调用）。"""
    _PROBE_CACHE.clear()


def _enumerate_serial_devices() -> list[dict]:
    """只读枚举当前系统 USB 串口设备（不打开设备、不写串口）。"""
    nodes = sorted(set(glob("/dev/ttyUSB*") + glob("/dev/ttyACM*")))
    meta_by_dev: dict[str, dict] = {}
    try:
        import serial.tools.list_ports as list_ports  # type: ignore

        for info in list_ports.comports():
            dev = getattr(info, "device", None)
            if not isinstance(dev, str):
                continue
            if dev.startswith("/dev/ttyUSB") or dev.startswith("/dev/ttyACM"):
                meta_by_dev[dev] = {
                    "description": getattr(info, "description", None),
                    "manufacturer": getattr(info, "manufacturer", None),
                    "product": getattr(info, "product", None),
                    "serial_number": getattr(info, "serial_number", None),
                    "location": getattr(info, "location", None),
                    "hwid": getattr(info, "hwid", None),
                }
                if dev not in nodes:
                    nodes.append(dev)
    except Exception:
        pass

    by_id_map: dict[str, str] = {}
    for link_path in sorted(glob("/dev/serial/by-id/*")):
        try:
            target = os.path.realpath(link_path)
            by_id_map.setdefault(target, os.path.basename(link_path))
        except OSError:
            continue

    devices: list[dict] = []
    for dev in sorted(set(nodes)):
        meta = meta_by_dev.get(dev, {})
        real = dev
        try:
            real = os.path.realpath(dev)
        except OSError:
            pass
        desc_parts = [
            p
            for p in (
                meta.get("product") or meta.get("description"),
                meta.get("manufacturer"),
            )
            if isinstance(p, str) and p.strip() and p.strip().lower() != "n/a"
        ]
        # 去重保持顺序
        dedup_parts: list[str] = []
        for p in desc_parts:
            if p not in dedup_parts:
                dedup_parts.append(p)
        devices.append(
            {
                "port": dev,
                "usb_label": " · ".join(dedup_parts) if dedup_parts else "USB 串口设备",
                "serial_number": meta.get("serial_number"),
                "location": meta.get("location"),
                "hwid": meta.get("hwid") or "",
                "by_id": by_id_map.get(real),
                "rw_access": bool(os.access(dev, os.R_OK | os.W_OK)),
            }
        )
    return devices


def _scan_scenario_bindings(scenario_dir: str | None) -> dict[str, list[dict]]:
    """从 scenario_dir 读取各场景配置中声明的 DUT 串口与链路类型。"""
    bindings: dict[str, list[dict]] = {}
    if not isinstance(scenario_dir, str) or not scenario_dir.strip() or not os.path.isdir(scenario_dir):
        return bindings
    try:
        import yaml
    except ImportError:
        return bindings

    for name in sorted(os.listdir(scenario_dir)):
        if not (name.endswith(".yaml") or name.endswith(".yml")):
            continue
        path = os.path.join(scenario_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fh:
                doc = yaml.safe_load(fh)
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        dut = doc.get("dut")
        if not isinstance(dut, dict):
            continue
        source = dut.get("source")
        if source not in ("nrf24", "esp32"):
            continue
        scfg = dut.get("serial_config")
        port = scfg.get("port") if isinstance(scfg, dict) else None
        if not isinstance(port, str) or not port.strip():
            continue
        bindings.setdefault(port.strip(), []).append(
            {
                "scenario": os.path.splitext(name)[0],
                "link": source,
            }
        )
    return bindings


def _scan_latest_real_run(report_root: str | None) -> dict | None:
    """读取最近一次真实串口运行所使用的链路与串口，辅助未听窗时标注参考信息。"""
    if not isinstance(report_root, str) or not report_root.strip() or not os.path.isdir(report_root):
        return None
    try:
        import yaml
    except ImportError:
        yaml = None  # type: ignore[assignment]

    candidates = sorted(
        (
            d
            for d in os.listdir(report_root)
            if os.path.isdir(os.path.join(report_root, d)) and not d.startswith(".")
        ),
        reverse=True,
    )
    for run_id in candidates[:12]:
        rdir = os.path.join(report_root, run_id)
        scen_path = os.path.join(rdir, "scenario.yaml")
        if not os.path.isfile(scen_path) or yaml is None:
            continue
        try:
            with open(scen_path, "r", encoding="utf-8") as fh:
                doc = yaml.safe_load(fh)
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        dut = doc.get("dut")
        if not isinstance(dut, dict):
            continue
        src = dut.get("source")
        if src not in ("nrf24", "esp32"):
            continue
        scfg = dut.get("serial_config")
        port = scfg.get("port") if isinstance(scfg, dict) else None
        if isinstance(port, str) and port.strip():
            return {"run_id": run_id, "link": src, "port": port.strip()}
    return None


def _summarize_bindings(items: list[dict]) -> str:
    if not items:
        return "未在场景中显式绑定"
    # 优先突出 showcase_* 场景，再统计总数
    links = sorted({x["link"] for x in items})
    showcases = [x for x in items if x["scenario"].startswith("showcase_")]
    head = showcases[:2] if showcases else items[:2]
    names = ", ".join(f"{x['scenario']}({x['link']})" for x in head)
    if len(items) > len(head):
        names += f" 等 {len(items)} 个场景"
    return f"{'/'.join(links)}: {names}"


def get_status_dut_links(
    *,
    report_root: str | None = None,
    scenario_dir: str | None = None,
    identify: bool = False,
    busy: bool = False,
) -> dict:
    """探测要测试的通信链路设备（NRF24 / ESP32 USB 串口）连接与识别状态。"""
    try:
        devices = _enumerate_serial_devices()
    except Exception as exc:  # noqa: BLE001 - 状态端点承诺不反杀
        return {
            "available": False,
            "status": "unavailable",
            "source": PROBE_SOURCE_ENUM,
            "connected_count": 0,
            "identified_links": [],
            "ports": [],
            "missing_configured_ports": [],
            "latest_real_run": None,
            "busy": bool(busy),
            "note": f"串口枚举异常，链路设备状态不可用: {type(exc).__name__}: {exc}",
        }

    bindings = _scan_scenario_bindings(scenario_dir)
    latest_run = _scan_latest_real_run(report_root)

    sig = tuple((d["port"], d.get("hwid", "")) for d in devices)
    now = time.time()
    cached_entry = _PROBE_CACHE.get(sig)
    if cached_entry and (now - cached_entry["ts"]) > _CACHE_TTL_S:
        cached_entry = None

    active_note: str | None = None
    probe_source = PROBE_SOURCE_ENUM
    if identify and devices:
        if busy:
            active_note = "当前有实验正在运行，为防串口冲突跳过听窗识别（保留只读枚举与缓存结果）"
        else:
            from src.probe_serial_ports.probe_serial_ports import probe_serial_ports

            port_names = [d["port"] for d in devices]
            probed = probe_serial_ports(
                ports=port_names,
                source="serial",
                read_timeout_s=1.8,
                max_lines=15,
            )
            by_port = {row["port"]: row for row in probed if isinstance(row, dict) and row.get("port")}
            cached_entry = {"ts": now, "by_port": by_port}
            _PROBE_CACHE.clear()
            _PROBE_CACHE[sig] = cached_entry
            probe_source = PROBE_SOURCE_ACTIVE
    elif cached_entry and devices:
        probe_source = f"{PROBE_SOURCE_ENUM} + 最近听窗缓存"

    by_port_probe = cached_entry["by_port"] if cached_entry else {}
    ports_out: list[dict] = []
    identified_links: list[str] = []

    for dev in devices:
        port = dev["port"]
        pinfo = by_port_probe.get(port, {})
        link = pinfo.get("link") if isinstance(pinfo, dict) else None
        reason = pinfo.get("reason") if isinstance(pinfo, dict) else None
        ev_lines = pinfo.get("evidence") if isinstance(pinfo, dict) else None
        preview = ""
        if isinstance(ev_lines, list) and ev_lines:
            preview = str(ev_lines[0]).strip()[:120]

        if link in ("nrf24", "esp32") and link not in identified_links:
            identified_links.append(link)

        bind_items = bindings.get(port, [])
        bind_text = _summarize_bindings(bind_items)
        if latest_run and latest_run["port"] == port:
            ref_hint = f"最近实测: {latest_run['run_id']} ({latest_run['link']})"
        else:
            ref_hint = ""

        if link in ("nrf24", "esp32"):
            dev_note = f"已识别为 {link.upper()} 链路设备（{reason or 'frame_match'}）"
        elif reason == "no_frames":
            dev_note = "端口在线，听窗内未收到主动帧（可能是 TX 发射端、未上电或非连续上报固件）"
        elif isinstance(reason, str) and reason.startswith("open_error:"):
            dev_note = f"端口存在但打开失败: {reason}"
        elif reason:
            dev_note = f"已听窗（{reason}），未匹配 NRF24/ESP32 帧前缀"
        elif not dev["rw_access"]:
            dev_note = "已接入 USB，当前进程无读写权限（请检查 dialout/容器设备映射）"
        else:
            dev_note = "已接入 USB（只读枚举未开串口；可点「听窗识别」确认 NRF24 / ESP32）"

        ports_out.append(
            {
                "port": port,
                "usb_label": dev["usb_label"],
                "serial_number": dev["serial_number"],
                "location": dev["location"],
                "by_id": dev["by_id"],
                "rw_access": dev["rw_access"],
                "link": link or "unprobed",
                "probe_reason": reason,
                "evidence_preview": preview,
                "configured_for": bind_text,
                "recent_ref": ref_hint,
                "note": dev_note,
            }
        )

    present_set = {d["port"] for d in devices}
    missing_configured = [
        {"port": p, "summary": _summarize_bindings(items)}
        for p, items in sorted(bindings.items())
        if p not in present_set
    ]

    if not devices:
        summary_note = (
            "未检测到 USB 串口被测链路设备（/dev/ttyUSB* / /dev/ttyACM*）——真链路测试不可用（仅支持 sim 仿真）"
        )
    elif identified_links:
        summary_note = (
            f"检测到 {len(devices)} 个 USB 串口设备，已识别链路: "
            + " / ".join(x.upper() for x in identified_links)
        )
    else:
        summary_note = (
            f"检测到 {len(devices)} 个 USB 串口设备（未执行主动听窗，不占用运行串口）；点击「听窗识别类型」可判别 NRF24 / ESP32"
        )
    if active_note:
        summary_note = active_note

    return {
        "available": len(devices) > 0,
        "status": "available" if devices else "unavailable",
        "source": probe_source,
        "connected_count": len(devices),
        "identified_links": identified_links,
        "ports": ports_out,
        "missing_configured_ports": missing_configured,
        "latest_real_run": latest_run,
        "busy": bool(busy),
        "note": summary_note,
    }
