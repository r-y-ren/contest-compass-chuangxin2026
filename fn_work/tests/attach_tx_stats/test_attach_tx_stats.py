"""attach_tx_stats 占位（scaffold）：实现后替换为 tx_stats 族用例。

继承 R135 验收（fn_docs/requirements.md 域三十）：
①sim 轮（backend 无 last_tx_stats / None）→ result.json 顶层 tx_stats 为 null（键恒在）；
②假后端 dict 四字段 → 原样逐项；
③result.json 缺失/坏 JSON → 容错不抛（失败留痕路径）。
"""

import pytest


def test_attach_tx_stats_placeholder() -> None:
    pytest.skip("unimplemented:fn:attach_tx_stats")
