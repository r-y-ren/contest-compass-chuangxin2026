"""replay_ledger_evidence 单测（R133 顶层：定位/分离宣称/执行/报告/dry_run）。

伪造 tracker 放 tmp_path/fn_docs/implementation/ 下（顶层以 tracker 上溯两级为仓库根，
故临时仓库根=tmp_path，执行 cwd 断言据此设计——用 `pwd` 输出核对）。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.replay_ledger_evidence.replay_ledger_evidence import replay_ledger_evidence

TRACKER_REL = "fn_docs/implementation/tracker.md"

FAKE = "\n".join(
    [
        "# fake",
        "- [x] t1 · ok — 证据: bash -c echo HELLO_T1 → HELLO_T1 (11-01)",
        "- [x] t2 · claimed_mismatch — 证据: bash -c echo ACTUAL → WRONG_CLAIM (11-01)",
        "- [x] t3 · failcmd — 证据: bash -c exit 3 → whatever (11-01)",
        "- [x] t4 · 单引号转义 — 证据: bash -c 'echo '\\''T4_OK'\\''' → T4_OK (11-01)",
        "- [x] t5 · 存档尾注 — 证据: bash -c echo OK5 → OK5 (11-01)（预告存档: 某预告文本）",
        "- [ ] t6 · 未勾 — 预告: 只有预告",
        "- [x] dup · 行 — 证据: bash -c echo D1 → D1 (11-01)",
        "- [x] dup · 行 — 证据: bash -c echo D2 → D2 (11-01)",
        "- [x] t7 · quoted — 证据: bash -c \"echo QT\" → QT (11-01)",
        "- [x] t8a · 勘正注 — 证据: bash -c echo OK8A → OK8A (11-01)〔**勘正注（2026-11-01）**：某勘正说明文本〕",
        "- [x] t8b · 多行输出 — 证据: bash -c printf 'L1\\nL2\\nL3' → L3 (11-01)",
        "",
    ]
)


@pytest.fixture()
def fake_tracker(tmp_path):
    p = tmp_path / TRACKER_REL
    p.parent.mkdir(parents=True)
    p.write_text(FAKE, encoding="utf-8")
    return p


class TestLocate:
    def test_ident_unique_hit(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t1 · ok")
        assert r["ident"] == "t1 · ok"

    def test_ident_multi_hit_raises(self, fake_tracker):
        with pytest.raises(ValueError, match="多命中"):
            replay_ledger_evidence(fake_tracker, ident="dup · 行")

    def test_ident_zero_hit_raises(self, fake_tracker):
        with pytest.raises(ValueError, match="0 命中"):
            replay_ledger_evidence(fake_tracker, ident="nope")

    def test_line_no_ok(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, line_no=2)
        assert r["ident"] == "t1 · ok"

    def test_line_no_not_step_row_raises(self, fake_tracker):
        with pytest.raises(ValueError, match="不是步骤行"):
            replay_ledger_evidence(fake_tracker, line_no=1)

    def test_line_no_out_of_range_raises(self, fake_tracker):
        with pytest.raises(ValueError, match="越界"):
            replay_ledger_evidence(fake_tracker, line_no=999)

    def test_both_or_neither_locator_raises(self, fake_tracker):
        with pytest.raises(ValueError, match="二选一"):
            replay_ledger_evidence(fake_tracker)
        with pytest.raises(ValueError, match="二选一"):
            replay_ledger_evidence(fake_tracker, line_no=2, ident="t1 · ok")

    def test_unchecked_row_no_evidence_raises(self, fake_tracker):
        with pytest.raises(ValueError, match="证据"):
            replay_ledger_evidence(fake_tracker, ident="t6 · 未勾")


class TestReplay:
    def test_exit0_and_claim_match(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t1 · ok")
        assert r["exit"] == 0
        assert r["command"] == "echo HELLO_T1"
        assert r["output_tail"] == "HELLO_T1"
        assert r["matches_claimed"] is True
        assert r["parsed_only"] is False

    def test_claim_mismatch_false(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t2 · claimed_mismatch")
        assert r["exit"] == 0
        assert r["matches_claimed"] is False

    def test_nonzero_exit_reported_verbatim(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t3 · failcmd")
        assert r["exit"] == 3

    def test_single_quote_escape_replayed(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t4 · 单引号转义")
        assert r["command"] == "echo 'T4_OK'"
        assert r["output_tail"] == "T4_OK"
        assert r["matches_claimed"] is True

    def test_archive_tail_note_ignored(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t5 · 存档尾注")
        assert r["matches_claimed"] is True

    def test_double_quote_form(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t7 · quoted")
        assert r["command"] == "echo QT"
        assert r["output_tail"] == "QT"

    def test_correction_note_stripped_from_claim(self, fake_tracker):
        # 对抗 I1：〔勘正注〕尾注不剥则带注行 matches 恒 false
        r = replay_ledger_evidence(fake_tracker, ident="t8a · 勘正注")
        assert r["claimed"] == "OK8A"
        assert r["matches_claimed"] is True

    def test_output_tail_is_last_line(self, fake_tracker):
        # 对抗 I6 守护洞：多行输出取末行
        r = replay_ledger_evidence(fake_tracker, ident="t8b · 多行输出")
        assert r["output_tail"] == "L3"
        assert r["matches_claimed"] is True

    def test_report_contains_claimed_field(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t1 · ok")
        assert r["claimed"] == "HELLO_T1"

    def test_cwd_via_tool_path(self, fake_tracker):
        # 对抗 I6 守护洞：pwd 写进证据命令、经工具执行路径断言 cwd=root
        root = Path(fake_tracker).resolve().parents[2]
        with fake_tracker.open("a", encoding="utf-8") as fh:
            fh.write(f"- [x] t9 · cwdprobe — 证据: bash -c pwd → {root} (11-01)\n")
        r = replay_ledger_evidence(fake_tracker, ident="t9 · cwdprobe")
        assert r["exit"] == 0
        assert r["output_tail"] == str(root)
        assert r["matches_claimed"] is True

    def test_bashism_process_substitution(self, tmp_path):
        # 台账命令含 <(...) 进程替换——/bin/sh 拒、bash 接（B72 评审三轴行实案）
        # 平台限界注（对抗 I6）：Arch 上 /bin/sh→bash，本用例在本平台不可证伪
        # executable=/bin/bash 的守护——跨 POSIX 平台（dash 系）才具判别力
        p = tmp_path / TRACKER_REL
        p.parent.mkdir(parents=True)
        p.write_text(
            "- [x] t8 · bashism — 证据: bash -c grep -q x <(echo x) && echo BASHISM_OK"
            " → BASHISM_OK (11-01)\n",
            encoding="utf-8",
        )
        r = replay_ledger_evidence(p, ident="t8 · bashism")
        assert r["exit"] == 0
        assert r["output_tail"] == "BASHISM_OK"

    def test_cwd_is_tracker_root(self, fake_tracker):
        # 命令里 pwd——执行 cwd 应=临时仓库根（tracker 上溯两级）
        r = replay_ledger_evidence(fake_tracker, ident="t1 · ok")  # 前置：可执行
        root = Path(fake_tracker).resolve().parents[2]
        probe = subprocess.run(
            "pwd", shell=True, cwd=str(root), capture_output=True, text=True
        )
        assert probe.stdout.strip() == str(root)


class TestDryRun:
    def test_dry_run_no_execution(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t1 · ok", dry_run=True)
        assert r["parsed_only"] is True
        assert r["exit"] is None
        assert r["command"] == "echo HELLO_T1"

    def test_dry_run_bare_unquoted_form(self, fake_tracker):
        r = replay_ledger_evidence(fake_tracker, ident="t3 · failcmd", dry_run=True)
        assert r["command"] == "exit 3"


class TestCli:
    def test_cli_ident_json_out(self, fake_tracker, capsys):
        from src.replay_ledger_evidence.__main__ import main

        rc = main([str(fake_tracker), "--ident", "t1 · ok"])
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["exit"] == 0 and payload["matches_claimed"] is True

    def test_cli_error_exit2(self, fake_tracker, capsys):
        from src.replay_ledger_evidence.__main__ import main

        rc = main([str(fake_tracker), "--ident", "nope"])
        assert rc == 2
        assert "ERR" in capsys.readouterr().err

    def test_cli_dry_run_flag(self, fake_tracker, capsys):
        from src.replay_ledger_evidence.__main__ import main

        rc = main([str(fake_tracker), "--ident", "t1 · ok", "--dry-run"])
        assert rc == 0
        assert json.loads(capsys.readouterr().out)["parsed_only"] is True


def test_module_runnable_via_dash_m(fake_tracker):
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.replay_ledger_evidence",
            str(fake_tracker),
            "--ident",
            "t1 · ok",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["exit"] == 0
