"""全局 pytest 收集钩子：自动为 Playwright E2E 文件打上 `e2e` 标记，便于无浏览器环境 `-m "not e2e"` 跳过。"""
from __future__ import annotations

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """对文件名包含 `_e2e` 的浏览器端到端测试用例追加 `e2e` marker。"""
    e2e_marker = pytest.mark.e2e
    for item in items:
        if "_e2e" in item.path.name:
            item.add_marker(e2e_marker)
