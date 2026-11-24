"""单档持续辐射：经共享循环发射持续到本档时长结束，返回发射起止（R183）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

from typing import Any

import numpy as np


def stream_level_emission(backend: Any, iq: np.ndarray, duration_s: float) -> dict:
    """单档持续辐射：经共享循环发射持续到本档时长结束，返回发射起止（R183）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:stream_level_emission")
