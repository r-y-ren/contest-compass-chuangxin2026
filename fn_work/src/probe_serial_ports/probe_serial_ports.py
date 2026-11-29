"""串口归属探测（R128 顶层：双 CP210x 口→ESP32/NRF24 判属）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import math
import os
import time
from collections.abc import Iterable
from glob import glob

from ._classify_link_lines import _classify_link_lines

__all__ = ["probe_serial_ports", "resolve_dut_serial"]

#: 串口听窗波特率（与两固件 Serial.begin(115200) 一致）
_DEFAULT_BAUD = 115200

#: 串口设备候选 glob（CP210x 接入即 ttyUSB 节点；探测不区分 USB 芯片型号）
_TTY_GLOB = "/dev/ttyUSB*"

_VALID_SOURCES = ("serial", "lines")


def probe_serial_ports(
    ports: list[str] | None = None,
    source: str = "serial",
    lines: dict[str, Iterable[str]] | None = None,
    read_timeout_s: float = 3.0,
    max_lines: int = 20,
) -> list[dict]:
    """候选串口逐口听窗判属，汇总归属表。

    source='serial'：逐口 115200/8N1 打开→听窗收行（read_timeout_s 秒内最多
    max_lines 行）→判属；单口打不开（open_error）或听窗读期异常如设备中途
    拔出（read_error，已收行留档）→该口 'unknown'+原因，不中断其余口。
    source='lines'：lines 直供各口行序列（不依赖硬件；ports 缺省即 lines 键集；
    各口值须为可独立遍历的序列——两口共享同一生成器时第二口将因迭代器
    耗尽被标 no_frames，属用法契约）。
    """
    if source not in _VALID_SOURCES:
        raise ValueError(f"source 非法: {source!r}（要求 {' | '.join(_VALID_SOURCES)}）")
    if (
        isinstance(read_timeout_s, bool)
        or not isinstance(read_timeout_s, (int, float))
        or not math.isfinite(read_timeout_s)
        or read_timeout_s <= 0
    ):
        raise ValueError(f"read_timeout_s 须为正有限数，得到 {read_timeout_s!r}")
    if isinstance(max_lines, bool) or not isinstance(max_lines, int) or max_lines <= 0:
        raise ValueError(f"max_lines 须为正整数（bool 不算），得到 {max_lines!r}")
    if source == "lines":
        if not isinstance(lines, dict):
            raise ValueError("source='lines' 须提供 lines: dict[port, Iterable[str]]")
        if ports is None:
            ports = sorted(lines)
        missing = [p for p in ports if p not in lines]
        if missing:
            raise ValueError(f"lines 键不覆盖 ports: {missing}")
    elif ports is None:
        ports = sorted(glob(_TTY_GLOB))

    try:
        import serial  # pyserial（serial 源依赖；lines 源不触碰）
    except ImportError:
        serial = None  # type: ignore[assignment]

    results: list[dict] = []
    for port in ports:
        got: list[str] = []
        port_err: str | None = None
        if source == "serial":
            if serial is None:
                port_err = "open_error: pyserial 未安装（pip install pyserial）"
            else:
                try:
                    # rts/dtr 不断言（B69 现场修复）：pyserial 默认开即断言 DTR/RTS，
                    # 经 ESP32 自动复位电路会把板卡复位、反复开甚至卡进 bootloader
                    # （74880 波特乱码流）。非侵入监听配方=先建对象不连口、复位线
                    # 置 False 后再 open()——pyserial 构造器不收 rts/dtr kwargs。
                    ser = serial.Serial(
                        baudrate=_DEFAULT_BAUD, bytesize=8, parity="N", stopbits=1,
                        timeout=read_timeout_s,
                    )
                    ser.port = port
                    ser.rts = False
                    ser.dtr = False
                    ser.open()
                except Exception as exc:  # 单口打不开→如实登记，不中断其余口
                    port_err = f"open_error: {type(exc).__name__}: {exc}"
                else:
                    try:
                        with ser:
                            # 分块读+手工切行（B69 现场修复）：readline 在"连续字节流
                            # 无换行"时（如 open 复位触发 bootloader 74880 波特乱码）
                            # 每 1 字节读取均即时成功、永不超时——deadline 必须由
                            # 逐块 read（timeout=剩余窗）承载，不能交给 readline。
                            deadline = time.monotonic() + read_timeout_s
                            buf = bytearray()
                            while len(got) < max_lines:
                                remain = deadline - time.monotonic()
                                if remain <= 0:
                                    break
                                ser.timeout = remain
                                chunk = ser.read(ser.in_waiting or 1)
                                if not chunk:  # 听窗内无更多数据（超时返回空）
                                    break
                                buf.extend(chunk)
                                while b"\n" in buf and len(got) < max_lines:
                                    line, _, rest = bytes(buf).partition(b"\n")
                                    buf = bytearray(rest)
                                    got.append((line + b"\n").decode("utf-8", "replace"))
                            if buf and len(got) < max_lines:
                                # 窗尾残行：多段无换行内容并为一条（判属隐含条件=帧独占残行）
                                got.append(bytes(buf).decode("utf-8", "replace"))
                    except Exception as exc:  # 听窗读期异常（设备中途拔出等）→已收行留档
                        port_err = f"read_error: {type(exc).__name__}: {exc}"
        else:
            got = list(lines[port])  # type: ignore[index]（键覆盖已在上方校验）

        if port_err is not None:
            partial = got if port_err.startswith("read_error:") else []
            results.append({"port": port, "link": "unknown", "reason": port_err, "evidence": partial})
            continue
        link, _hit = _classify_link_lines(got)
        if link != "unknown":
            reason = "frame_match"
        elif not got:
            reason = "no_frames"
        else:
            reason = "no_match"
        evidence = [ln if isinstance(ln, str) else str(ln) for ln in got]
        results.append({"port": port, "link": link, "reason": reason, "evidence": evidence})
    return results


def resolve_dut_serial(dut: dict, probe_rows: list[dict] | None = None) -> dict:
    """按被测链路类型听窗选定串口。

    ``nrf24`` / ``esp32`` 且不是 ``lines`` 回放时，在 ``/dev/ttyUSB*`` 上听窗。
    听窗结果与 ``dut['source']`` 一致的口优先；场景里写的口若仍在命中列表中则保留。
    一个都对不上、且场景口已经不存在时，直接拒绝，不再空等链路超时。
    ``probe_rows`` 给定时不再打开串口（测试注入）。
    """
    if not isinstance(dut, dict):
        raise ValueError(f"dut 必须为 dict，实际: {type(dut).__name__}")
    source = dut.get("source")
    if source not in ("nrf24", "esp32"):
        return dut
    serial_config = dut.get("serial_config")
    if not isinstance(serial_config, dict):
        return dut
    if serial_config.get("source", "serial") == "lines":
        return dut

    rows = probe_rows
    if rows is None:
        rows = probe_serial_ports(read_timeout_s=2.0, max_lines=12)
    if not isinstance(rows, list):
        raise ValueError(f"串口听窗结果必须为 list，实际: {type(rows).__name__}")

    configured = serial_config.get("port")
    configured_port = configured.strip() if isinstance(configured, str) else ""
    matches = [
        row["port"]
        for row in rows
        if isinstance(row, dict)
        and row.get("link") == source
        and isinstance(row.get("port"), str)
        and row["port"]
    ]
    seen: list[str] = []
    for port in matches:
        if port not in seen:
            seen.append(port)
    if configured_port and configured_port in seen:
        chosen = configured_port
        resolution = "kept"
        note = f"场景口 {configured_port} 仍识别为 {source}"
    elif seen:
        chosen = sorted(seen)[0]
        resolution = "detected"
        note = f"听窗改用 {chosen}（{source}）；场景原写 {configured_port or '未指定'}"
    elif configured_port and os.path.exists(configured_port):
        chosen = configured_port
        resolution = "unresolved"
        note = f"听窗未认出 {source}，场景口 {configured_port} 仍在，沿用该口"
    else:
        found = [
            f"{row.get('port')}={row.get('link')}"
            for row in rows
            if isinstance(row, dict)
        ]
        raise ValueError(
            f"未找到 {source} 被测串口（场景口 {configured_port or '未指定'} 不在）。"
            f"听窗: {found or '无 /dev/ttyUSB*'}。"
        )

    updated = dict(dut)
    cfg = dict(serial_config)
    cfg["port"] = chosen
    updated["serial_config"] = cfg
    updated["serial_resolution"] = {
        "configured_port": configured_port or None,
        "port": chosen,
        "resolution": resolution,
        "note": note,
    }
    return updated
