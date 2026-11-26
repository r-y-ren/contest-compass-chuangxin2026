"""`python -m src.run_demo` 模块入口测试（消除无 __main__.py 的 CLI 直觉断点）。"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

_FN_WORK = Path(__file__).resolve().parents[2]


def test_python_m_src_run_demo_help_and_demo_replay():
    """python -m src.run_demo --help 正常输出；带 --no-ledger --backend replay 回放 fixture 退出 0。"""
    help_proc = subprocess.run(
        [sys.executable, "-m", "src.run_demo", "--help"],
        cwd=str(_FN_WORK),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert help_proc.returncode == 0
    assert "run_demo" in help_proc.stdout or "usage" in help_proc.stdout.lower()

    replay_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.run_demo",
            "tests/fixtures/sample_replay/sample_replay.yaml",
            "--backend",
            "replay",
            "--no-ledger",
        ],
        cwd=str(_FN_WORK),
        capture_output=True,
        text=True,
        timeout=60,
    )
    try:
        assert replay_proc.returncode == 0, replay_proc.stderr
        assert "status=completed" in replay_proc.stdout
    finally:
        m = re.search(r"run_dir=(\S+)", replay_proc.stdout)
        if m:
            run_path = Path(m.group(1))
            if not run_path.is_absolute():
                run_path = _FN_WORK / run_path
            if run_path.is_dir():
                shutil.rmtree(run_path, ignore_errors=True)
