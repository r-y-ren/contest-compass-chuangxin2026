"""_extract_evidence_command 单测（R133 叶：三形态剥壳+转义+不闭合+非 bash -c 四族）。

输入约定：本叶接收证据列的**命令部分**（顶层已分离「→ 宣称输出」尾巴）。
"""

import pytest

from src.replay_ledger_evidence._extract_evidence_command import (
    _extract_evidence_command,
)


class TestBareForm:
    """① 裸串形态（bash -c 后无包裹引号——历史 fn-step-done $* 落盘形态）。"""

    def test_plain_chain(self):
        assert (
            _extract_evidence_command("bash -c grep -q x f && echo OK")
            == "grep -q x f && echo OK"
        )

    def test_inner_double_quotes_kept(self):
        # B72 真实行形态：裸串内含 " 子串（test "$(...)" = "..."）
        src = 'bash -c test "$(ls | wc -l)" = 0 && echo OK'
        assert _extract_evidence_command(src) == 'test "$(ls | wc -l)" = 0 && echo OK'

    def test_empty_after_prefix_raises(self):
        with pytest.raises(ValueError):
            _extract_evidence_command("bash -c   ")


class TestSingleQuoteForm:
    """② 单引号整串形态（R134 回改目标形态；闭引号后尾随文本不属于命令）。"""

    def test_plain(self):
        assert (
            _extract_evidence_command("bash -c 'cd fn_work && pytest -q'")
            == "cd fn_work && pytest -q"
        )

    def test_escaped_quote_restored(self):
        # `'\''` 还原为单引号——还原形=原命令（单层 shell 可执行）
        assert (
            _extract_evidence_command("bash -c 'echo '\\''X'\\'''")
            == "echo 'X'"
        )

    def test_trailing_text_after_close_ignored(self):
        src = "bash -c 'echo OK' → OK (11-01)"
        assert _extract_evidence_command(src) == "echo OK"

    def test_unclosed_raises(self):
        with pytest.raises(ValueError):
            _extract_evidence_command("bash -c 'echo x")


class TestDoubleQuoteForm:
    """③ 双引号形态：引号内原样（$ 展开交执行层 shell）。"""

    def test_plain(self):
        assert _extract_evidence_command('bash -c "echo hi"') == "echo hi"

    def test_inner_expansion_kept_verbatim(self):
        src = 'bash -c "test \\"$(date +%s)\\" -gt 0 && echo T"'
        assert _extract_evidence_command(src) == 'test "$(date +%s)" -gt 0 && echo T'

    def test_unclosed_raises(self):
        with pytest.raises(ValueError):
            _extract_evidence_command('bash -c "echo x')


class TestNonBashC:
    """④ 非 bash -c 证据文本：原样返回。"""

    def test_script_path(self):
        assert (
            _extract_evidence_command("bash /tmp/verify_dualfix.sh")
            == "bash /tmp/verify_dualfix.sh"
        )

    def test_bare_pytest(self):
        assert (
            _extract_evidence_command("pytest -q tests/x.py")
            == "pytest -q tests/x.py"
        )

    def test_whitespace_stripped(self):
        assert _extract_evidence_command("  bash -c echo ok  ") == "echo ok"
