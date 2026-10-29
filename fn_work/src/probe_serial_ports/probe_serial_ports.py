"""串口归属探测（R128 顶层：双 CP210x 口→ESP32/NRF24 判属）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

from collections.abc import Iterable

from ._classify_link_lines import _classify_link_lines

__all__ = ["probe_serial_ports"]

#: 串口听窗波特率（与两固件 Serial.begin(115200) 一致）
_DEFAULT_BAUD = 115200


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
    raise NotImplementedError("unimplemented:fn:probe_serial_ports")
