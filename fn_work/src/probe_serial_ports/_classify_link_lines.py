"""行序列→链路判属纯分类叶（R128：ESP/NRF 帧前缀互斥，任一解析器接受即定属）。"""
from __future__ import annotations

from collections.abc import Iterable

from ..drive_esp32_link.parse_esp32_frame import FrameError as _EspFrameError
from ..drive_esp32_link.parse_esp32_frame import parse_esp32_frame
from ..drive_nrf24_link.parse_nrf24_frame import FrameError as _NrfFrameError
from ..drive_nrf24_link.parse_nrf24_frame import parse_nrf24_frame

__all__ = ["_classify_link_lines"]


def _classify_link_lines(lines: Iterable[str]) -> tuple[str, str | None]:
    """逐行先试 ESP 解析器、FrameError 再试 NRF 解析器——任一成功定属返回
    (link, 定属行原文)；全失败 ('unknown', None)。无 I/O、不抛解析异常。

    两帧前缀（ESP,/NRF,）互斥，任一行至多被一个解析器接受，无歧义；
    定属行原样返回（含行尾空白——听窗证据口径），不做清洗。非 str 项跳过
    （签名口径 Iterable[str]；bytes/病态对象由调用方归一——防解析器错误
    消息构造期 __str__ 逃逸击穿"不抛"承诺）。
    """
    for line in lines:
        if not isinstance(line, str):
            continue
        try:
            parse_esp32_frame(line)
            return ("esp32", line)
        except _EspFrameError:
            try:
                parse_nrf24_frame(line)
                return ("nrf24", line)
            except _NrfFrameError:
                continue
    return ("unknown", None)
