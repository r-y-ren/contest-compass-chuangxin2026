"""`python -m src.run_demo` 模块入口（R44/R193 CLI）。"""
from __future__ import annotations

import sys

from .run_demo import run_demo

if __name__ == "__main__":
    sys.exit(run_demo())
