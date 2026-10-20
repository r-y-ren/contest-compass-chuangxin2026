"""verify_report_traceability 对抗测试（R46 顶层，slug=report_traceability；
R105-B′：report_derived.json 只登记派生值行号 + 结构重算 + 普通回查）。

覆盖：
- 普通回查仍保持数字词界/等值候选/固定整句精确白名单口径；
- 合法 build_report 报告+行号清单 → passed/status=ok；
- 篡改表格 median/min/max/n_runs、列互换、样式改 FAKE、频点改、结论 median
  改 → fail（mismatch 或 unverifiable）；
- 清单缺失/缺行/行号漂移/行号非派生/越界/重复/坏形状 → unverifiable；
- 报告派生行不在清单、两同值行号互换（重复+缺行）→ unverifiable；
- EMC 段内数字（有/无 result.json）不误报，段外虚构数字仍检出；
- 34 份失效 + 23 份 EMC 存量报告：临时目录重建新格式清单后全部 passed
  （不读取仓内旧清单）。
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from src.build_report.build_report import build_report
from src.shared.make_disclaimer_block import make_disclaimer_block
from src.verify_report_traceability.report_structure import (
    derived_line_numbers,
    is_derived_line,
)
from src.verify_report_traceability.verify_report_traceability import (
    REPORT_MANIFEST_FILENAME,
    _is_static_footnote_line,
    _load_manifest_lines,
    _sci_forms,
    verify_report_traceability,
)
from src.write_report_manifest.write_report_manifest import write_report_manifest

KPI_HEADER = "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note"
MONITOR_HEADER = "timestamp_ms,freq_mhz,power_db,confidence"

#: 仓内存量报告目录（tests/verify_report_traceability → fn_work/runs）。
_RUNS_DIR = Path(__file__).resolve().parents[2] / "runs"


# --------------------------------------------------------------------- 夹具 ---


def _write_run_files(
    run_dir: Path,
    *,
    kpi: bool = True,
    events: bool = True,
    monitor: bool = True,
) -> None:
    if kpi:
        (run_dir / "kpi.csv").write_text(
            KPI_HEADER + "\n150,downlink,sim,0.08,0.10,-62.5,0,\n",
            encoding="utf-8",
        )
    if events:
        (run_dir / "events.jsonl").write_text(
            '{"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0}\n',
            encoding="utf-8",
        )
    if monitor:
        (run_dir / "monitor.csv").write_text(
            MONITOR_HEADER + "\n1000,2412.5,-62.5,0.90\n",
            encoding="utf-8",
        )


def _write_report(run_dir: Path, text: str) -> str:
    path = run_dir / "report.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _write_full_run(run_dir: Path) -> None:
    """完整三路数据夹具（两样式各 1 条失效条目、两频点）。"""
    (run_dir / "kpi.csv").write_text(
        KPI_HEADER
        + "\n150,downlink,sim,0.08,0.10,-62.5,0,\n"
        + "350,downlink,sim,0.29,0.30,-63.0,1,\n",
        encoding="utf-8",
    )
    events = [
        {"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0},
        {"type": "power_step", "ts_ms": 300, "step": 1, "target_db": -5.0},
        {
            "type": "failure_level",
            "ts_ms": 320,
            "step": 1,
            "style": "tone",
            "failure_level_db": -5.0,
            "freq_mhz": 2412.5,
        },
        {
            "type": "failure_level",
            "ts_ms": 340,
            "step": 0,
            "style": "pulse",
            "failure_level_db": -3.0,
            "freq_mhz": 5760.0,
        },
    ]
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    (run_dir / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,2412.5,-62.5,0.90\n1100,5760.0,-58.0,0.85\n",
        encoding="utf-8",
    )


def _full_result() -> dict:
    return {
        "run_id": "RUN-07",
        "backend": "sim",
        "clock_ref": "monotonic",
        "failure_levels": [
            {
                "step": 1,
                "ts_ms": 320,
                "style": "tone",
                "failure_level_db": -5.0,
                "freq_mhz": 2412.5,
            },
            {
                "step": 0,
                "ts_ms": 340,
                "style": "pulse",
                "failure_level_db": -3.0,
                "freq_mhz": 5760.0,
            },
        ],
    }


def _write_aggregate_run(run_dir: Path) -> None:
    """聚合夹具：每样式 2 条失效条目——中位数为均值聚合（-6.0/-4.0）。"""
    (run_dir / "kpi.csv").write_text(
        KPI_HEADER + "\n150,downlink,sim,0.08,0.10,-62.5,0,\n", encoding="utf-8"
    )
    events = [
        {"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0},
        {
            "type": "failure_level", "ts_ms": 320, "step": 1, "style": "tone",
            "failure_level_db": -5.0, "freq_mhz": 2412.5,
        },
        {
            "type": "failure_level", "ts_ms": 340, "step": 1, "style": "tone",
            "failure_level_db": -7.0, "freq_mhz": 2412.5,
        },
        {
            "type": "failure_level", "ts_ms": 360, "step": 0, "style": "pulse",
            "failure_level_db": -3.0, "freq_mhz": 5760.0,
        },
        {
            "type": "failure_level", "ts_ms": 380, "step": 0, "style": "pulse",
            "failure_level_db": -5.0, "freq_mhz": 5760.0,
        },
    ]
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    (run_dir / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,2412.5,-62.5,0.90\n1100,5760.0,-58.0,0.85\n",
        encoding="utf-8",
    )


def _aggregate_result() -> dict:
    failure_levels = [
        {
            "step": 1, "ts_ms": 320, "style": "tone",
            "failure_level_db": -5.0, "freq_mhz": 2412.5,
        },
        {
            "step": 1, "ts_ms": 340, "style": "tone",
            "failure_level_db": -7.0, "freq_mhz": 2412.5,
        },
        {
            "step": 0, "ts_ms": 360, "style": "pulse",
            "failure_level_db": -3.0, "freq_mhz": 5760.0,
        },
        {
            "step": 0, "ts_ms": 380, "style": "pulse",
            "failure_level_db": -5.0, "freq_mhz": 5760.0,
        },
    ]
    return {
        "run_id": "RUN-08",
        "backend": "sim",
        "clock_ref": "monotonic",
        "failure_levels": failure_levels,
    }


def _build_aggregate_report(
    tmp_path: Path, tamper: tuple[str, str] | None = None
) -> str:
    """生成合法聚合报告；tamper=(原文片段, 篡改后) 时替换报告文本。"""
    _write_aggregate_run(tmp_path)
    report = build_report(str(tmp_path), _aggregate_result())
    if tamper is not None:
        old, new = tamper
        text = Path(report).read_text(encoding="utf-8")
        assert old in text
        Path(report).write_text(text.replace(old, new), encoding="utf-8")
    return report


def _build_single_style_report(tmp_path: Path) -> str:
    """单样式夹具：一条 tone -15.0 dB 失效条目 → 单样式结论行。"""
    (tmp_path / "kpi.csv").write_text(
        KPI_HEADER + "\n150,downlink,sim,0.08,0.10,-62.5,0,\n", encoding="utf-8"
    )
    event = {
        "type": "failure_level", "ts_ms": 320, "style": "tone",
        "failure_level_db": -15.0, "freq_mhz": 2412.5,
    }
    (tmp_path / "events.jsonl").write_text(
        json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (tmp_path / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,2412.5,-62.5,0.90\n", encoding="utf-8"
    )
    return build_report(
        str(tmp_path),
        {
            "run_id": "RUN-SINGLE",
            "backend": "sim",
            "clock_ref": "monotonic",
            "failure_levels": [event],
        },
    )


def _manifest_path(report: str) -> Path:
    return Path(report).with_name(REPORT_MANIFEST_FILENAME)


def _manifest_of(report: str) -> dict:
    return json.loads(_manifest_path(report).read_text(encoding="utf-8"))


def _save_lines(report: str, lines: list[int]) -> None:
    write_report_manifest(lines, _manifest_path(report))


def _write_raw_manifest(report: str, payload) -> None:
    _manifest_path(report).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def _line_no_of(report: str, prefix: str) -> int:
    for line_no, line in enumerate(
        Path(report).read_text(encoding="utf-8").splitlines(), start=1
    ):
        if line.startswith(prefix):
            return line_no
    raise AssertionError(f"报告缺 {prefix!r} 行")


# ------------------------------------------------------- 普通回查（保留口径） ---


def test_report_traceability_all_traced_passed(tmp_path):
    """① 全可溯：报告数字在数据文件原文同值存在→passed、无差异。"""
    _write_run_files(tmp_path)
    report = _write_report(
        tmp_path,
        "事件电平 -10.0 dBm（events.jsonl 回查）\n"
        "监测频点 2412.5 MHz（monitor.csv 回查）\n",
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_numbers"] == 2
    assert result["n_traced"] == 2
    assert result["n_contextual"] == 0
    assert result["mismatches"] == []
    assert result["passed"] is True


def test_report_traceability_fabricated_number_detected(tmp_path):
    """② 虚构数字：手改 99.9 dBm（数据文件无此值）→检出差异条目。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "实测功率 99.9 dBm\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"] == [
        {
            "value": 99.9,
            "unit": "dBm",
            "line_no": 1,
            "context": "实测功率 99.9 dBm",
        }
    ]


def test_report_traceability_footnote_line_contextual(tmp_path):
    """③ 精确静态整句（真实 make_disclaimer_block 句）→豁免、不算差异。"""
    _write_run_files(tmp_path)
    static_line = make_disclaimer_block("report").splitlines()[0]
    assert _is_static_footnote_line(static_line) is True
    report = _write_report(tmp_path, static_line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_numbers"] == 0
    assert result["n_contextual"] == 0
    assert result["n_traced"] == 0
    assert result["mismatches"] == []
    assert result["passed"] is True


@pytest.mark.parametrize(
    "line",
    list(make_disclaimer_block("report").splitlines())
    + list(make_disclaimer_block("emc").splitlines()),
)
def test_report_traceability_static_sentence_exact_match_only(line):
    """③a 固定整句逐句登记：原句命中；追加后缀或插入零宽字符均不豁免。"""
    assert _is_static_footnote_line(line) is True
    assert _is_static_footnote_line(line + " 10 MHz") is False
    assert _is_static_footnote_line(line[:2] + "\u200b" + line[2:]) is False


@pytest.mark.parametrize(
    "line",
    [
        "> 补充说明 数字纪律：10 MHz",
        "> 备注 换算 10 MHz",
        "> 前注：时钟基准 10 MHz",
    ],
)
def test_report_traceability_footnote_marker_must_be_exact(tmp_path, line):
    """③b 带前缀/改写/子串的相似行不豁免，数字照常回查。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_contextual"] == 0
    assert len(result["mismatches"]) == 1
    assert result["mismatches"][0]["value"] == 10.0
    assert result["passed"] is False


@pytest.mark.parametrize(
    "line",
    [
        "判据：门限电平 -20.0 dB（平台常量）",
        "阈值：限值 40 dB",
        "目标：目标电平 5 dB 步进",
    ],
)
def test_report_traceability_criterion_keyword_lines_must_trace(tmp_path, line):
    """④ 判据/阈值/目标字样行不整行豁免：数据无同值 → mismatch。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_contextual"] == 0
    assert len(result["mismatches"]) == 1
    assert result["mismatches"][0]["unit"] in ("dB",)
    assert result["passed"] is False


def test_report_traceability_criterion_keyword_traced_when_in_data(tmp_path):
    """④b 判据字样行的数字若真实可溯 → traced。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "判据：门限电平 -10.0 dB（events.jsonl 回查）\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 1
    assert result["mismatches"] == []
    assert result["passed"] is True


def test_report_traceability_word_boundary_blocks_substring_hit(tmp_path):
    """⑤ 数据仅 15.03 时报告 5.0 dB 不算可溯（词界拦子串）。"""
    (tmp_path / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,15.03,-62.5,0.90\n", encoding="utf-8"
    )
    report = _write_report(tmp_path, "电平 5.0 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"] == [
        {"value": 5.0, "unit": "dB", "line_no": 1, "context": "电平 5.0 dB"}
    ]


def test_report_traceability_full_number_still_traced_at_word_boundary(tmp_path):
    """⑤b 数据 15.03、报告 15.03 → 仍 traced。"""
    (tmp_path / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,15.03,-62.5,0.90\n", encoding="utf-8"
    )
    report = _write_report(tmp_path, "电平 15.03 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 1
    assert result["passed"] is True


def test_report_traceability_round_variant_not_matched(tmp_path):
    """⑥ 舍入候选已去除：数据 0.25、报告 0.2 → mismatch。"""
    (tmp_path / "events.jsonl").write_text(
        '{"type": "power_step", "ts_ms": 100, "step": 0, "target_db": 0.25}\n',
        encoding="utf-8",
    )
    report = _write_report(tmp_path, "电平 0.2 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"][0]["value"] == 0.2


def test_report_traceability_exact_and_integer_forms_traced(tmp_path):
    """⑥b 等值形态互认：0.3↔0.3 与 2412.0↔'2412' 可溯。"""
    (tmp_path / "events.jsonl").write_text(
        '{"type": "power_step", "ts_ms": 100, "step": 0, "target_db": 0.3}\n',
        encoding="utf-8",
    )
    (tmp_path / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,2412,-62.5,0.90\n", encoding="utf-8"
    )
    report = _write_report(tmp_path, "电平 0.3 dB；频点 2412 MHz\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 2
    assert result["passed"] is True


def test_report_traceability_trailing_zero_form_not_matched(tmp_path):
    """⑥c 尾零形态不互认：数据 0.300、报告 0.3 → mismatch。"""
    (tmp_path / "events.jsonl").write_text(
        '{"type": "power_step", "ts_ms": 100, "step": 0, "target_db": 0.300}\n',
        encoding="utf-8",
    )
    report = _write_report(tmp_path, "电平 0.3 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"][0]["value"] == 0.3


@pytest.mark.parametrize(
    ("data_value", "report_line", "should_pass"),
    [
        (-5.0, "电平 5.0 dB", False),
        (-5.0, "电平 -5.0 dB", True),
        ("2.4e9", "电平 2.4 dB", False),
        (2.4, "电平 2.4 dB", True),
        ("1e-3", "电平 1 dB", False),
        (1, "电平 1 dB", True),
    ],
)
def test_report_traceability_sign_and_exponent_boundaries(
    tmp_path, data_value, report_line, should_pass
):
    """⑤c 词界同时排除符号与指数前后缀。"""
    (tmp_path / "events.jsonl").write_text(
        json.dumps({"type": "sample", "value": data_value}) + "\n",
        encoding="utf-8",
    )
    report = _write_report(tmp_path, report_line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is should_pass
    if should_pass:
        assert result["n_traced"] == 1
        assert result["mismatches"] == []
    else:
        assert len(result["mismatches"]) == 1


@pytest.mark.parametrize(
    "data_text",
    [
        '{"type": "carrier", "freq_hz": 2.4e9}\n',
        '{"type": "carrier", "freq_hz": 2.4E+09}\n',
        '{"type": "carrier", "freq_hz": 2.4e+09}\n',
    ],
)
def test_report_traceability_scientific_forms_traced(tmp_path, data_text):
    """⑦ 科学计数双形互认：数据 2.4e9/2.4E+09/2.4e+09，报告 2.4e9 Hz。"""
    (tmp_path / "events.jsonl").write_text(data_text, encoding="utf-8")
    report = _write_report(tmp_path, "载波 2.4e9 Hz\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 1
    assert result["passed"] is True


def test_report_traceability_scientific_report_uppercase_traced(tmp_path):
    """⑦b 报告写 2.4E9、数据写 2400000000 → 整数形态命中。"""
    (tmp_path / "events.jsonl").write_text(
        '{"type": "carrier", "freq_hz": 2400000000}\n', encoding="utf-8"
    )
    report = _write_report(tmp_path, "载波 2.4E9 Hz\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 1
    assert result["passed"] is True


def test_report_traceability_empty_report_zero_numbers_passed(tmp_path):
    """⑦ 空报告：0 数字、无差异、passed。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_numbers"] == 0
    assert result["n_traced"] == 0
    assert result["n_contextual"] == 0
    assert result["mismatches"] == []
    assert result["passed"] is True


def test_report_traceability_missing_report_rejected(tmp_path):
    """⑧ 报告不存在 → ValueError。"""
    _write_run_files(tmp_path)
    with pytest.raises(ValueError, match="报告"):
        verify_report_traceability(str(tmp_path / "nope.md"), str(tmp_path))


def test_report_traceability_report_path_is_directory_rejected(tmp_path):
    """⑨ 报告路径是目录 → ValueError。"""
    (tmp_path / "adir").mkdir()
    with pytest.raises(ValueError, match="报告"):
        verify_report_traceability(str(tmp_path / "adir"), str(tmp_path))


def test_report_traceability_missing_run_dir_rejected(tmp_path):
    """⑩ 运行目录不存在 → ValueError。"""
    report = _write_report(tmp_path, "电平 -10.0 dBm\n")
    with pytest.raises(ValueError, match="运行目录"):
        verify_report_traceability(report, str(tmp_path / "gone"))


def test_report_traceability_run_dir_is_file_rejected(tmp_path):
    """⑪ 运行目录路径是文件 → ValueError。"""
    report = _write_report(tmp_path, "电平 -10.0 dBm\n")
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir", encoding="utf-8")
    with pytest.raises(ValueError, match="运行目录"):
        verify_report_traceability(report, str(blocker))


def test_report_traceability_result_key_set_exact(tmp_path):
    """⑫ 输出键集合恰为六键。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 -10.0 dBm\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert set(result) == {
        "n_numbers",
        "n_traced",
        "n_contextual",
        "mismatches",
        "passed",
        "status",
    }
    assert isinstance(result["passed"], bool)
    assert result["status"] == "ok"


def test_report_traceability_mixed_counts(tmp_path):
    """⑬ 混合：可溯 + 精确静态整句 + 虚构数字。"""
    _write_run_files(tmp_path)
    static_line = make_disclaimer_block("report").splitlines()[1]
    report = _write_report(
        tmp_path,
        "电平 -10.0 dB\n" + static_line + "\n功率 88.8 dBm\n",
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_numbers"] == 2
    assert result["n_traced"] == 1
    assert result["n_contextual"] == 0
    assert len(result["mismatches"]) == 1
    assert result["mismatches"][0]["value"] == 88.8
    assert result["passed"] is False


def test_report_traceability_no_data_files_all_mismatch(tmp_path):
    """⑭ run_dir 无任何数据文件：报告数字全部列差异。"""
    report = _write_report(tmp_path, "电平 1.5 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_numbers"] == 1
    assert result["n_traced"] == 0
    assert result["mismatches"][0]["value"] == 1.5
    assert result["passed"] is False


def test_report_traceability_non_finite_report_number_mismatch_not_crash(tmp_path):
    """⑮ 报告含 1e999（提取为 inf）→ 转 mismatch、不崩溃、passed=False。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 1e999 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "ok"
    assert result["passed"] is False
    assert len(result["mismatches"]) == 1
    assert math.isinf(result["mismatches"][0]["value"])


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_sci_forms_rejects_non_finite(value):
    """⑯ _sci_forms 对 inf/-inf/nan 显式 ValueError。"""
    with pytest.raises(ValueError, match="非有限"):
        _sci_forms(value)


# ------------------------------------------------- 清单加载（行号形状） ---


def test_load_manifest_lines_missing_returns_none(tmp_path):
    """清单不存在 → None（报告无派生行时走普通回查）。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 -10.0 dB\n")
    assert _load_manifest_lines(report) is None


def test_load_manifest_lines_valid_returns_list(tmp_path):
    """合法 {"version": 1, "derived_lines": [...]} → 行号 list。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 -10.0 dB\n")
    _save_lines(report, [3, 5])
    assert _load_manifest_lines(report) == [3, 5]


@pytest.mark.parametrize(
    "payload",
    [
        "{not valid json",
        [],
        "not-a-dict",
        3,
        {"version": 1},
        {"derived_lines": "3,5"},
        {"derived_lines": [None]},
        {"derived_lines": [0]},
        {"derived_lines": [-1]},
        {"derived_lines": [True]},
        {"derived_lines": [3.0]},
        {"derived_lines": ["3"]},
    ],
)
def test_load_manifest_lines_invalid_raises_value_error(tmp_path, payload):
    """坏 JSON/非 dict/derived_lines 非 list/行号非正整数 → ValueError。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 -10.0 dB\n")
    path = _manifest_path(report)
    if isinstance(payload, str) and payload.startswith("{not"):
        path.write_text(payload, encoding="utf-8")
    else:
        _write_raw_manifest(report, payload)

    with pytest.raises(ValueError):
        _load_manifest_lines(report)


# ----------------------------------------------------- 派生行清单全回路 ---


def test_report_traceability_valid_aggregate_report_passed(tmp_path):
    """⑰ 合法聚合报告+行号清单 → passed=True/status='ok'。"""
    report = _build_aggregate_report(tmp_path)
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_traced"] == 11


def test_report_traceability_manifest_line_numbers_cover_derived_lines(tmp_path):
    """⑱ 清单恰覆盖报告全部派生行（升序去重、1-based）；清单只有 version/
    derived_lines，无 value/formula/source。"""
    report = _build_aggregate_report(tmp_path)
    text = Path(report).read_text(encoding="utf-8")
    manifest = _manifest_of(report)
    lines = text.splitlines()

    assert set(manifest) == {"version", "derived_lines"}
    assert manifest["version"] == 1
    assert manifest["derived_lines"] == derived_line_numbers(text)
    assert len(manifest["derived_lines"]) == 3  # tone/pulse 表行 + 结论行
    for line_no in manifest["derived_lines"]:
        assert is_derived_line(lines[line_no - 1])


def test_report_traceability_single_style_conclusion_passed(tmp_path):
    """⑲ 单样式结论行：样式/<median> 解析并重算一致 → passed。"""
    report = _build_single_style_report(tmp_path)
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["n_traced"] >= 1
    assert len(_manifest_of(report)["derived_lines"]) == 1


@pytest.mark.parametrize(
    ("old", "new", "expected_value"),
    [
        # 表格 median 篡改（-6.0 → -99.0）
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -99.0 dB | 2 | -7.0 dB | -5.0 dB |",
            -99.0,
        ),
        # 表格 min 篡改（-7.0 → -77.0）
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -6.0 dB | 2 | -77.0 dB | -5.0 dB |",
            -77.0,
        ),
        # 表格 max 篡改（-5.0 → -55.0）
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -6.0 dB | 2 | -7.0 dB | -55.0 dB |",
            -55.0,
        ),
    ],
)
def test_report_traceability_tampered_table_value_detected(
    tmp_path, old, new, expected_value
):
    """⑳ 只改报告表格 median/min/max（清单行号未变）→ mismatch、passed=False。"""
    report = _build_aggregate_report(tmp_path, (old, new))
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"] == [
        {
            "value": expected_value,
            "unit": "dB",
            "line_no": _line_no_of(report, "> | tone |"),
            "context": new,
        }
    ]


def test_report_traceability_tampered_table_n_runs_detected(tmp_path):
    """⑳b 表格 n_runs（第 3 列）篡改 → mismatch（派生计数同样重算比对）。"""
    report = _build_aggregate_report(
        tmp_path,
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -6.0 dB | 5 | -7.0 dB | -5.0 dB |",
        ),
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"] == [
        {
            "value": 5,
            "unit": "条",
            "line_no": _line_no_of(report, "> | tone |"),
            "context": "> | tone | -6.0 dB | 5 | -7.0 dB | -5.0 dB |",
        }
    ]


def test_report_traceability_table_column_swap_detected(tmp_path):
    """㉑ median 列与 min 列互换 → 两个值均与重算不符 → fail。"""
    report = _build_aggregate_report(
        tmp_path,
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -7.0 dB | 2 | -6.0 dB | -5.0 dB |",
        ),
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert {item["value"] for item in result["mismatches"]} == {-7.0, -6.0}
    assert all(item["line_no"] == _line_no_of(report, "> | tone |") for item in result["mismatches"])


def test_report_traceability_table_style_changed_fake_unverifiable(tmp_path):
    """㉒ 表格样式改 FAKE（events 无此分组）→ unverifiable、passed=False。"""
    report = _build_aggregate_report(
        tmp_path,
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | FAKE | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
        ),
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []


def test_report_traceability_conclusion_median_tamper_detected(tmp_path):
    """㉓ 结论行频点 median 篡改（-6.0 → -99.0）→ mismatch、passed=False。"""
    report = _build_aggregate_report(
        tmp_path,
        (
            "最薄弱频点为 2412.5 MHz（失效电平中位数 -6.0 dB）",
            "最薄弱频点为 2412.5 MHz（失效电平中位数 -99.0 dB）",
        ),
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"] == [
        {
            "value": -99.0,
            "unit": "dB",
            "line_no": _line_no_of(report, "> 结论："),
            "context": Path(report).read_text(encoding="utf-8").splitlines()[
                _line_no_of(report, "> 结论：") - 1
            ][:60],
        }
    ]


def test_report_traceability_conclusion_freq_changed_nonexistent_unverifiable(tmp_path):
    """㉔ 最薄弱频点改为 events 中不存在的频点 → 分组查不到 → unverifiable。"""
    report = _build_aggregate_report(
        tmp_path,
        (
            "最薄弱频点为 2412.5 MHz（失效电平中位数 -6.0 dB）",
            "最薄弱频点为 2412.0 MHz（失效电平中位数 -6.0 dB）",
        ),
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []


def test_report_traceability_conclusion_freq_changed_existing_mismatch(tmp_path):
    """㉕ 最薄弱频点改为另一实有频点（median 未同步）→ median 与分组重算不符。"""
    report = _build_aggregate_report(
        tmp_path,
        (
            "最薄弱频点为 2412.5 MHz（失效电平中位数 -6.0 dB）",
            "最薄弱频点为 5760.0 MHz（失效电平中位数 -6.0 dB）",
        ),
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["status"] == "ok"
    assert [item["value"] for item in result["mismatches"]] == [-6.0]


def test_report_traceability_single_style_median_tamper_detected(tmp_path):
    """㉖ 单样式结论 median 篡改 → mismatch、passed=False。"""
    report = _build_single_style_report(tmp_path)
    text = Path(report).read_text(encoding="utf-8")
    Path(report).write_text(
        text.replace("失效电平中位数 -15.0 dB", "失效电平中位数 -99.0 dB"),
        encoding="utf-8",
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"][0]["value"] == -99.0


def test_report_traceability_same_value_line_numbers_swapped_unverifiable(tmp_path):
    """㉗ 两同值派生行（表格 tone median 与结论频点 median 同为 -6.0）行号互换：
    清单出现重复行号且另一派生行缺失 → unverifiable（同值不能互相顶替）。"""
    report = _build_aggregate_report(tmp_path)
    manifest = _manifest_of(report)
    lines = manifest["derived_lines"]
    tone_line = _line_no_of(report, "> | tone |")
    conclusion_line = _line_no_of(report, "> 结论：")
    assert tone_line in lines and conclusion_line in lines
    # 用 tone 行号顶替结论行号（等价于两同值行号互换后的重复）
    swapped = [tone_line if line_no == conclusion_line else line_no for line_no in lines]
    _save_lines(report, swapped)

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_manifest_deleted_unverifiable(tmp_path):
    """㉘ 删除清单（报告含派生行）→ unverifiable、passed=False。"""
    report = _build_aggregate_report(tmp_path)
    _manifest_path(report).unlink()

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []


def test_report_traceability_manifest_missing_entry_unverifiable(tmp_path):
    """㉙ 清单缺一行（报告仍含该派生行）→ unverifiable、passed=False。"""
    report = _build_aggregate_report(tmp_path)
    manifest = _manifest_of(report)
    _save_lines(report, manifest["derived_lines"][:-1])

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_report_derived_line_not_in_manifest_unverifiable(tmp_path):
    """㉚ 报告派生行不在清单（清单只登记表格行）→ unverifiable。"""
    report = _build_aggregate_report(tmp_path)
    table_lines = [
        line_no
        for line_no in _manifest_of(report)["derived_lines"]
        if Path(report).read_text(encoding="utf-8").splitlines()[line_no - 1].startswith(
            "> |"
        )
    ]
    assert table_lines
    _save_lines(report, table_lines)

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_manifest_line_shift_unverifiable(tmp_path):
    """㉛ 报告行号整体漂移（前置空行、清单未同步）→ unverifiable。"""
    report = _build_aggregate_report(tmp_path)
    text = Path(report).read_text(encoding="utf-8")
    Path(report).write_text("\n" + text, encoding="utf-8")

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_manifest_line_non_derived_unverifiable(tmp_path):
    """㉜ 清单行号指向非派生行（如节标题）→ unverifiable。"""
    report = _build_aggregate_report(tmp_path)
    lines = _manifest_of(report)["derived_lines"]
    summary_line = _line_no_of(report, "## 运行概要")
    _save_lines(report, lines + [summary_line])

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []


def test_report_traceability_manifest_line_out_of_range_unverifiable(tmp_path):
    """㉝ 清单行号超出报告行数 → unverifiable。"""
    report = _build_aggregate_report(tmp_path)
    lines = _manifest_of(report)["derived_lines"]
    _save_lines(report, lines + [9999])

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_manifest_duplicate_line_unverifiable(tmp_path):
    """㉞ 清单行号重复 → unverifiable（重复不做幂等豁免）。"""
    report = _build_aggregate_report(tmp_path)
    lines = _manifest_of(report)["derived_lines"]
    _write_raw_manifest(
        report, {"version": 1, "derived_lines": lines + [lines[0]]}
    )

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_manifest_empty_without_derived_passed(tmp_path):
    """㉟ 空清单 + 无派生报告 → 普通回查照常、passed=True。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 -10.0 dBm\n")
    _save_lines(report, [])

    result = verify_report_traceability(report, str(tmp_path))
    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["n_traced"] == 1


def test_report_traceability_manifest_empty_with_derived_unverifiable(tmp_path):
    """㊱ 空清单 + 报告含派生行 → unverifiable（空清单不能给派生值背书）。"""
    _write_aggregate_run(tmp_path)
    report = _write_report(
        tmp_path,
        "> | 样式 | 失效电平中位数 (dB) | 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |\n"
        "> | --- | --- | --- | --- | --- |\n"
        "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |\n",
    )
    _save_lines(report, [])

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_manifest_bad_json_unverifiable(tmp_path):
    """㊲ 清单坏 JSON → unverifiable、passed=False（不抛、不假绿）。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 -10.0 dB\n")
    _manifest_path(report).write_text("{not valid json", encoding="utf-8")

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_old_manifest_format_unverifiable(tmp_path):
    """㊳ 旧格式（value/unit/source 条目 list）不再是合法清单 → unverifiable。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 -10.0 dB\n")
    _write_raw_manifest(
        report,
        [
            {
                "value": -10.0,
                "unit": "dB",
                "line_no": 1,
                "source": {"kind": "events", "file": "events.jsonl"},
                "formula": "median(failure_level_db)",
            }
        ],
    )

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


@pytest.mark.parametrize(
    "line",
    [
        "> | tone | nan dB | 2 | -7.0 dB | -5.0 dB |",
        "> | tone | -6.0 | 2 | -7.0 | -5.0 |",
        "> | tone | -6.0 dB | 2 | -7.0 dB |",
        "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB | 换算 |",
    ],
)
def test_report_traceability_malformed_table_manifest_line_unverifiable(tmp_path, line):
    """㊴ 结构不可解析的清单派生行（nan/去单位/缺列/多列）→ unverifiable。"""
    _write_aggregate_run(tmp_path)
    report = _write_report(tmp_path, line + "\n")
    _save_lines(report, [1])

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []


def test_report_traceability_malformed_conclusion_manifest_line_unverifiable(tmp_path):
    """㊵ 结论行 nan median 无法解析 → unverifiable。"""
    _write_aggregate_run(tmp_path)
    report = _write_report(
        tmp_path, "> 结论：最薄弱样式为 tone（失效电平中位数 nan dB）\n"
    )
    _save_lines(report, [1])

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []


# ------------------------------------------------------------- EMC 段口径 ---


def _write_emc_run(run_dir: Path, *, with_result_json: bool) -> dict:
    """EMC 传导读数 run 夹具：result.json（可选）承载 scenario_result.result。"""
    (run_dir / "kpi.csv").write_text(
        KPI_HEADER + "\n150,downlink,sim,0.08,0.10,-62.5,0,\n", encoding="utf-8"
    )
    (run_dir / "events.jsonl").write_text(
        '{"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0}\n',
        encoding="utf-8",
    )
    (run_dir / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,2412.5,-62.5,0.90\n", encoding="utf-8"
    )
    emc = {
        "readings": [
            {
                "freq_hz": 100000000.0,
                "power_dbm": -99.20818753952375,
                "power_dbuv": 7.791812460476251,
                "margin_db": 52.20818753952375,
            }
        ],
        "detector": "peak",
        "passed": True,
        "simulated": True,
    }
    if with_result_json:
        (run_dir / "result.json").write_text(
            json.dumps(
                {"scenario_result": {"result": emc}}, ensure_ascii=False
            )
            + "\n",
            encoding="utf-8",
        )
    return emc


def _emc_result(emc: dict) -> dict:
    return {
        "run_id": "RUN-EMC",
        "backend": "sim",
        "clock_ref": "monotonic",
        "emc": emc,
    }


def test_report_traceability_emc_report_with_result_json_passed(tmp_path):
    """㊶ 合法 EMC 报告（result.json 在场）：段内读数跳过、段外频点可溯 → pass。"""
    emc = _write_emc_run(tmp_path, with_result_json=True)
    report = build_report(str(tmp_path), _emc_result(emc))
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_contextual"] == 0
    assert _manifest_of(report)["derived_lines"] == []


def test_report_traceability_emc_report_without_result_json_passed(tmp_path):
    """㊷ EMC 报告但 result.json 未落盘：段内读数跳过，不再误报 → pass。"""
    emc = _write_emc_run(tmp_path, with_result_json=False)
    report = build_report(str(tmp_path), _emc_result(emc))
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_contextual"] == 0


def test_report_traceability_emc_forged_segment_numbers_skipped(tmp_path):
    """㊸ 伪造 `## EMC` 段内数字（无清单、无 result.json）→ 段内跳过、不误报。"""
    _write_run_files(tmp_path)
    report = _write_report(
        tmp_path,
        "## EMC 传导摸底（模拟）\n> 150000.0 Hz | -99.0 dB | -\n",
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_contextual"] == 0
    assert result["n_traced"] == 0  # 段内数字跳过（不计差异/contextual）


def test_report_traceability_number_outside_emc_still_checked(tmp_path):
    """㊹ EMC 段外虚构数字仍按普通回查检出 → mismatch。"""
    emc = _write_emc_run(tmp_path, with_result_json=True)
    report = build_report(str(tmp_path), _emc_result(emc))
    text = Path(report).read_text(encoding="utf-8")
    Path(report).write_text(text + "\n段外虚构读数 88.8 dBm\n", encoding="utf-8")

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "ok"
    assert result["passed"] is False
    assert [item["value"] for item in result["mismatches"]] == [88.8]


def test_report_traceability_manifest_line_in_emc_segment_unverifiable(tmp_path):
    """㊺ 清单行号指向 EMC 段内读数行（非派生行）→ 清单优先处理 → unverifiable。"""
    emc = _write_emc_run(tmp_path, with_result_json=True)
    report = build_report(str(tmp_path), _emc_result(emc))
    emc_line = _line_no_of(report, "> 100000000.0 Hz |")
    _save_lines(report, [emc_line])

    result = verify_report_traceability(report, str(tmp_path))
    assert result["status"] == "unverifiable"
    assert result["passed"] is False


# ------------------------------------------- 存量 34 失效 + 23 EMC 报告 ---


def _legacy_reports(marker: str) -> list[Path]:
    """仓内 runs/*/report.md 中含 marker 的报告（按目录名稳定排序）。"""
    reports: list[Path] = []
    if not _RUNS_DIR.is_dir():
        return reports
    for path in sorted(_RUNS_DIR.glob("*/report.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if marker in text:
            reports.append(path)
    return reports


_LEGACY_FAILURE_REPORTS = _legacy_reports("失效电平中位数")
_LEGACY_EMC_REPORTS = _legacy_reports("## EMC")


def _verify_legacy_report(report_path: Path, tmp_path: Path) -> dict:
    """临时目录重建新格式清单（报告副本）→ 原 run_dir 数据回查。"""
    text = report_path.read_text(encoding="utf-8")
    report_copy = tmp_path / "report.md"
    report_copy.write_text(text, encoding="utf-8")
    write_report_manifest(
        derived_line_numbers(text), tmp_path / REPORT_MANIFEST_FILENAME
    )
    return verify_report_traceability(
        str(report_copy), str(report_path.parent)
    )


@pytest.mark.parametrize(
    "report_path",
    _LEGACY_FAILURE_REPORTS,
    ids=lambda path: path.parent.name,
)
def test_legacy_failure_reports_pass_with_rebuilt_manifest(report_path, tmp_path):
    """㊻ 34 份存量失效报告：不读旧清单，按新格式重建行号清单 → passed。"""
    result = _verify_legacy_report(report_path, tmp_path)

    assert result["status"] == "ok"
    assert result["passed"] is True
    assert result["mismatches"] == []


@pytest.mark.parametrize(
    "report_path",
    _LEGACY_EMC_REPORTS,
    ids=lambda path: path.parent.name,
)
def test_legacy_emc_reports_pass_with_rebuilt_manifest(report_path, tmp_path):
    """㊼ 23 份存量 EMC 报告：不读旧清单，重建清单后段内数字跳过 → passed。"""
    result = _verify_legacy_report(report_path, tmp_path)

    assert result["status"] == "ok"
    assert result["passed"] is True
    assert result["mismatches"] == []
