"""串口归属探测（R128 顶层：双 CP210x 口→ESP32/NRF24 判属）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

import time
from collections.abc import Iterable
from glob import glob

from ._classify_link_lines import _classify_link_lines

__all__ = ["probe_serial_ports"]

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
    max_lines 行）→判属；单口打不开→该口 'unknown'+open 错误原因，不中断其余口。
    source='lines'：lines 直供各口行序列（不依赖硬件；ports 缺省即 lines 键集）。
    """
    if source not in _VALID_SOURCES:
        raise ValueError(f"source 非法: {source!r}（要求 {' | '.join(_VALID_SOURCES)}）")
    if read_timeout_s <= 0:
        raise ValueError(f"read_timeout_s 须为正数，得到 {read_timeout_s!r}")
    if not isinstance(max_lines, int) or max_lines <= 0:
        raise ValueError(f"max_lines 须为正整数，得到 {max_lines!r}")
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
        open_err: str | None = None
        if source == "serial":
            if serial is None:
                open_err = "open_error: pyserial 未安装（pip install pyserial）"
            else:
                try:
                    ser = serial.Serial(
                        port=port, baudrate=_DEFAULT_BAUD, bytesize=8, parity="N", stopbits=1,
                        timeout=read_timeout_s,
                    )
                except Exception as exc:  # 单口打不开→如实登记，不中断其余口
                    open_err = f"open_error: {type(exc).__name__}: {exc}"
                else:
                    with ser:
                        deadline = time.monotonic() + read_timeout_s
                        while len(got) < max_lines:
                            remain = deadline - time.monotonic()
                            if remain <= 0:
                                break
                            ser.timeout = remain
                            raw = ser.readline()
                            if not raw:  # 听窗内无更多行（超时返回空）
                                break
                            got.append(raw.decode("utf-8", "replace"))
        else:
            got = list(lines[port])  # type: ignore[index]（键覆盖已在上方校验）

        if open_err is not None:
            results.append({"port": port, "link": "unknown", "reason": open_err, "evidence": []})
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
