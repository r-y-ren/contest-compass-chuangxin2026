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
    (link, 定属行原文)；全失败 ('unknown', None)。无 I/O、不抛解析异常。"""
    raise NotImplementedError("unimplemented:fn:_classify_link_lines")
