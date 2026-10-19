"""verify_report_traceability 对抗测试（R46 顶层，slug=report_traceability；
R105 改造：聚合值事件重算 + make_disclaimer_block 固定整句精确白名单）：
全可溯 passed、虚构数字（手改 99.9 dBm）检出、固定整句精确相等才 contextual
（无通配/动态上下文/任意后缀；零宽/同义/伪标题不豁免）、数字词界回查（'5.0'
不命中 '-5.0'/'15.03'，'2.4' 不命中 '2.4e9'，'1' 不命中 '1e-3'）、等值候选
（整数形态/科学计数双形——无舍入变体，0.25≠0.2）、空报告 0 数字 passed、
报告不存在/为目录拒绝、run_dir 不存在/为文件拒绝、输出键集合恰为六键（含
status）、traced+contextual+mismatch 混合计数、无数据文件全差异、build_report
生成报告全回路 passed（失效表/结论的 median/min/max 从 events 的 failure_level
事件同源重算比对，计入 n_traced）、篡改 median/min/max → passed=False 且点名
行号、events 缺失含聚合行 → status='unverifiable' 且 passed=False（不假绿）、
NFKC + 全类 Cf/FE00–FE0F/U+00AD 剥离后的结构规则 fail-closed（任何非读数
`>` 行带 dB/竖线均按聚合处理，未知标签/不可见变体不得走普通回查）、EMC 读数
与稳定注释仅靠 result.json 命中通过（无 contextual 兜底）。"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from src.build_report.build_report import build_report
from src.shared.make_disclaimer_block import make_disclaimer_block
from src.verify_report_traceability.verify_report_traceability import (
    _is_static_footnote_line,
    _normalize_for_detection,
    _sci_forms,
    verify_report_traceability,
)

KPI_HEADER = "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note"
MONITOR_HEADER = "timestamp_ms,freq_mhz,power_db,confidence"


def _write_run_files(
    run_dir: Path,
    *,
    kpi: bool = True,
    events: bool = True,
    monitor: bool = True,
) -> None:
    if kpi:
        (run_dir / "kpi.csv").write_text(
            KPI_HEADER + "\n150,downlink,sim,0.08,0.10,-62.5,0,\n", encoding="utf-8"
        )
    if events:
        (run_dir / "events.jsonl").write_text(
            '{"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0}\n',
            encoding="utf-8",
        )
    if monitor:
        (run_dir / "monitor.csv").write_text(
            MONITOR_HEADER + "\n1000,2412.5,-62.5,0.90\n", encoding="utf-8"
        )


def _write_report(run_dir: Path, text: str) -> str:
    path = run_dir / "report.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _write_full_run(run_dir: Path) -> None:
    """完整三路数据夹具（与 build_report 测试同形：数字均为 float 文本形态）。"""
    (run_dir / "kpi.csv").write_text(
        KPI_HEADER + "\n150,downlink,sim,0.08,0.10,-62.5,0,\n350,downlink,sim,0.29,0.30,-63.0,1,\n",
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


def test_report_traceability_all_traced_passed(tmp_path):
    """① 全可溯：报告数字在数据文件原文同值存在→passed、无差异。"""
    _write_run_files(tmp_path)
    report = _write_report(
        tmp_path, "事件电平 -10.0 dBm（events.jsonl 回查）\n监测频点 2412.5 MHz（monitor.csv 回查）\n"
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
    """③ 精确静态整句（真实 make_disclaimer_block 句）→豁免、不算差异。

    固定声明句本身不含「数字+单位」，故 contextual 计数为 0；豁免以
    mismatches 为空、passed=True 体现（同时直接验证精确白名单判定）。
    """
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
    """③a 固定整句逐句登记：原句命中；追加任意后缀（如 10 MHz）或插入零宽
    字符均不得豁免（无通配/无动态上下文/无任意后缀）。"""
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
    """③b 静态标记必须整句精确相等——带前缀/改写/子串的相似行不豁免，
    数字照常回查。"""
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
    """④ 判据/阈值/目标字样行不再整行豁免（B18 高#2）：正文测量行数字一律
    回查——数据文件无同值 → mismatch（白名单仅 '>' 脚注/引用行）。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_contextual"] == 0
    assert len(result["mismatches"]) == 1
    assert result["mismatches"][0]["unit"] in ("dB",)
    assert result["passed"] is False


def test_report_traceability_criterion_keyword_traced_when_in_data(tmp_path):
    """④b 判据字样行的数字若真实可溯回数据文件 → traced（不因字样豁免也不误杀）。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "判据：门限电平 -10.0 dB（events.jsonl 回查）\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 1
    assert result["mismatches"] == []
    assert result["passed"] is True


def test_report_traceability_body_target_fabricated_number_detected(tmp_path):
    """④c 正文含「目标」虚构数字（77.7 不在数据文件）→ mismatch（关键词旁路封死）。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "目标：目标电平 77.7 dB（手改虚构）\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"][0]["value"] == 77.7
    assert result["n_contextual"] == 0


def test_report_traceability_word_boundary_blocks_substring_hit(tmp_path):
    """⑤ 数字词界回查（B18 高#1）：数据仅 15.03 时报告 5.0 dB 不算可溯——
    '5.0' 是 '15.03' 的子串但前后有数字，命中被 (?<![\\d.])/(?![\\d.]) 拦下。"""
    (tmp_path / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,15.03,-62.5,0.90\n", encoding="utf-8"
    )
    report = _write_report(tmp_path, "电平 5.0 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"] == [
        {
            "value": 5.0,
            "unit": "dB",
            "line_no": 1,
            "context": "电平 5.0 dB",
        }
    ]


def test_report_traceability_full_number_still_traced_at_word_boundary(tmp_path):
    """⑤b 数据 15.03、报告 15.03 → 仍 traced（词界只拦子串，不拦全值命中）。"""
    (tmp_path / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,15.03,-62.5,0.90\n", encoding="utf-8"
    )
    report = _write_report(tmp_path, "电平 15.03 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 1
    assert result["passed"] is True


def test_report_traceability_round_variant_not_matched(tmp_path):
    """⑥ 舍入候选已去除（B18 中#5）：数据 0.25、报告 0.2 → mismatch（0.2 是
    0.25 的舍入形态而非等值形态——不再因 .1f 变体误判可溯）。"""
    (tmp_path / "events.jsonl").write_text(
        '{"type": "power_step", "ts_ms": 100, "step": 0, "target_db": 0.25}\n',
        encoding="utf-8",
    )
    report = _write_report(tmp_path, "电平 0.2 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"][0]["value"] == 0.2


def test_report_traceability_exact_and_integer_forms_traced(tmp_path):
    """⑥b 等值形态仍互认：str(0.3)↔0.3 与整数形态 2412.0↔'2412' 可溯。"""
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
    """⑥c 尾零形态不再自动互认（无舍入候选的代价，如实收紧）：数据 0.300、
    报告 0.3 → mismatch（'0.3' 后随 '0' 被词界拦下；数据应写等值原文 0.3）。"""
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
        # F3 符号前后缀：5.0 不得命中 -5.0；-5.0 自身仍可命中
        (-5.0, "电平 5.0 dB", False),
        (-5.0, "电平 -5.0 dB", True),
        # F3 指数后缀：2.4 不得命中 2.4e9；2.4 自身仍可命中
        ("2.4e9", "电平 2.4 dB", False),
        (2.4, "电平 2.4 dB", True),
        # F3 指数后缀：1 不得命中 1e-3；1 自身仍可命中
        ("1e-3", "电平 1 dB", False),
        (1, "电平 1 dB", True),
    ],
)
def test_report_traceability_sign_and_exponent_boundaries(
    tmp_path, data_value, report_line, should_pass
):
    """⑤c R105 F3：词界同时排除符号与指数前后缀——'-5.0' 不供正号 5.0 命中、
    '2.4e9' 不供 2.4 命中、'1e-3' 不供 1 命中；同值原文仍命中（正负成对）。"""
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
    """⑦ 科学计数双形互认（B18 中#6）：数据 2.4e9/2.4E+09/2.4e+09，报告
    2.4e9 Hz → 候选集科学计数变体命中可溯。"""
    (tmp_path / "events.jsonl").write_text(data_text, encoding="utf-8")
    report = _write_report(tmp_path, "载波 2.4e9 Hz\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 1
    assert result["passed"] is True


def test_report_traceability_scientific_report_uppercase_traced(tmp_path):
    """⑦b 报告写 2.4E9、数据写 2400000000（整数形态）→ 候选整数形态命中可溯。"""
    (tmp_path / "events.jsonl").write_text(
        '{"type": "carrier", "freq_hz": 2400000000}\n', encoding="utf-8"
    )
    report = _write_report(tmp_path, "载波 2.4E9 Hz\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_traced"] == 1
    assert result["passed"] is True


def test_report_traceability_empty_report_zero_numbers_passed(tmp_path):
    """⑦ 空报告：0 数字、无差异、passed（空集口径）。"""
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
    """⑫ 输出键集合恰为六键（n_numbers/n_traced/n_contextual/mismatches/
    passed/status——R105 新增 status）。"""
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
    """⑬ 混合：可溯 + 精确静态整句 + 虚构数字并立→静态句无差异（该句无
    「数字+单位」，contextual=0）、可溯 1、虚构 1、passed False。"""
    _write_run_files(tmp_path)
    static_line = make_disclaimer_block("report").splitlines()[1]
    assert _is_static_footnote_line(static_line) is True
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
    """⑭ run_dir 无任何数据文件：报告数字全部列差异（可回查面如实缩小）。"""
    report = _write_report(tmp_path, "电平 1.5 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["n_numbers"] == 1
    assert result["n_traced"] == 0
    assert result["mismatches"][0]["value"] == 1.5
    assert result["passed"] is False


def test_report_traceability_generated_report_full_loop(tmp_path):
    """⑮ 全回路：build_report 生成的完整报告→溯源校验 passed（数字纪律闭环）。
    R105：失效对比表+结论的 median/min/max 从 events 的 failure_level 事件同源
    重算比对，一致值计入 n_traced（不再按 '>' 行整行豁免）；静态声明行均无
    「数字+单位」，故 contextual 为 0。"""
    _write_full_run(tmp_path)
    report = build_report(str(tmp_path), _full_result())
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_traced"] == 11  # 表格 6 + 结论 3 + 频点段 2
    assert result["n_contextual"] == 0  # 静态声明行无数字（不为凑数放宽）


def _write_aggregate_run(run_dir: Path) -> None:
    """聚合夹具：每样式 2 条失效条目——中位数为均值聚合（-6.0/-4.0），
    不以原文形态出现在任何数据文件（专测聚合值自噬修复，B18 中#7）。"""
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


def test_report_traceability_full_loop_with_aggregate_medians_passed(tmp_path):
    """⑯ 聚合中位数全回路（B18 中#7 回归 + R105）：两样式各 2 条 → 中位数
    -6.0/-4.0 为聚合值、不以原文出现在数据文件；R105 从 failure_level 事件
    同源重算比对 → 聚合值计入 n_traced（非 contextual），全回路 passed。"""
    _write_aggregate_run(tmp_path)
    report = build_report(str(tmp_path), _aggregate_result())
    report_text = Path(report).read_text(encoding="utf-8")
    result = verify_report_traceability(report, str(tmp_path))

    # 报告确含聚合中位数（非数据原文值）且在引用块行上
    assert "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |" in report_text
    assert "> | pulse | -4.0 dB | 2 | -5.0 dB | -3.0 dB |" in report_text
    assert "> 结论：" in report_text
    for blob_name in ("kpi.csv", "events.jsonl", "monitor.csv"):
        assert "-6.0" not in (tmp_path / blob_name).read_text(encoding="utf-8")

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_traced"] == 11  # 表格 6 + 结论 3 + 频点段 2
    assert result["n_contextual"] == 0  # 静态声明行无数字（不为凑数放宽）


def _build_aggregate_report(tmp_path: Path, tamper: tuple[str, str] | None = None) -> str:
    """生成合法聚合报告；tamper=(原文行片段, 篡改后) 时替换后返回路径。"""
    _write_aggregate_run(tmp_path)
    report = build_report(str(tmp_path), _aggregate_result())
    if tamper is not None:
        old, new = tamper
        text = Path(report).read_text(encoding="utf-8")
        assert old in text
        Path(report).write_text(text.replace(old, new), encoding="utf-8")
    return report


def _tone_row_line_no(report: str) -> int:
    """报告中 tone 聚合表格行的 1-based 行号。"""
    for line_no, line in enumerate(
        Path(report).read_text(encoding="utf-8").splitlines(), start=1
    ):
        if line.startswith("> | tone |"):
            return line_no
    raise AssertionError("报告缺 tone 聚合表格行")


@pytest.mark.parametrize(
    ("old", "new", "expected_value"),
    [
        # ① median 篡改（-6.0 → -99.0）
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -99.0 dB | 2 | -7.0 dB | -5.0 dB |",
            -99.0,
        ),
        # ②a min 篡改（-7.0 → -77.0）
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -6.0 dB | 2 | -77.0 dB | -5.0 dB |",
            -77.0,
        ),
        # ②b max 篡改（-5.0 → -55.0）
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -6.0 dB | 2 | -7.0 dB | -55.0 dB |",
            -55.0,
        ),
    ],
)
def test_report_traceability_tampered_aggregate_value_detected(
    tmp_path, old, new, expected_value
):
    """⑰ R105 负向：篡改聚合表 median/min/max → passed=False，mismatch 点名
    篡改值与正确行号（逐值重算比对，不得假绿）。"""
    report = _build_aggregate_report(tmp_path, (old, new))
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["status"] == "ok"
    assert result["mismatches"] == [
        {
            "value": expected_value,
            "unit": "dB",
            "line_no": _tone_row_line_no(report),
            "context": new,
        }
    ]


def test_report_traceability_aggregate_row_with_conversion_suffix_not_exempt(tmp_path):
    """⑰b F1：聚合表格行尾追加「换算」不再被脚注白名单吞掉——聚合行先识别；
    行内 -99.0 无法按表格形态解析时走 fail-closed（unverifiable），passed=False。"""
    report = _build_aggregate_report(
        tmp_path,
        (
            "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |",
            "> | tone | -99.0 dB | 2 | -7.0 dB | -5.0 dB | 换算",
        ),
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["status"] == "unverifiable"


def test_report_traceability_real_line24_conclusion_tamper_with_conversion(tmp_path):
    """⑰c F1：真实报告 line24 形态（单样式结论）改 -99.0 并追加「（换算）」：
    聚合关键词命中优先于脚注分支 → 重算比对检出差值、点名 line_no=24；删除
    events 后同样 → status='unverifiable'、passed=False（不假绿）。"""
    events = [
        {
            "type": "failure_level", "ts_ms": 1, "style": "tone",
            "failure_level_db": -15.0, "freq_mhz": 2412.5,
        },
    ]
    (tmp_path / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    padded = "\n".join(f"说明行 {idx}" for idx in range(1, 24))  # 占位 1..23 行
    tampered_line = (
        "> 结论：单样式数据——无跨样式对比；样式 tone 失效电平中位数 "
        "-99.0 dB（有效 1 条（按条目计））。（换算）"
    )
    report = _write_report(tmp_path, padded + "\n" + tampered_line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["status"] == "ok"
    assert result["mismatches"] == [
        {
            "value": -99.0,
            "unit": "dB",
            "line_no": 24,
            "context": tampered_line[:60],
        }
    ]

    (tmp_path / "events.jsonl").unlink()
    ghost = verify_report_traceability(report, str(tmp_path))
    assert ghost["status"] == "unverifiable"
    assert ghost["passed"] is False


@pytest.mark.parametrize(
    "line",
    [
        # nan dB：数值不可解析
        "> | tone | nan dB | 2 | -7.0 dB | -5.0 dB |",
        # 去单位：无「数字+单位」可抽取
        "> | tone | -6.0 | 2 | -7.0 | -5.0 |",
        # 缺列：无 max 列
        "> | tone | -6.0 dB | 2 | -7.0 dB |",
        # 结论行 nan
        "> 结论：最薄弱样式为 tone（失效电平中位数 nan dB）",
    ],
)
def test_report_traceability_malformed_aggregate_line_fail_closed(tmp_path, line):
    """⑰d F4：聚合行关键词/表格形态存在但无法解析（nan dB/去单位/缺列/
    结论 nan）→ status='unverifiable' 且 passed=False，不得静默忽略。"""
    _write_aggregate_run(tmp_path)
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []


@pytest.mark.parametrize(
    "line",
    [
        "> 时钟基准 | tone | -99.0 dB | 2 | -7.0 dB | -5.0 dB |",
        "> 报告全局口径：| tone | -99.0 dB | 2 | -7.0 dB | -5.0 dB |",
    ],
)
def test_report_traceability_static_prefix_cannot_swallow_table_row(tmp_path, line):
    """⑰e 注入反例：静态声明前缀不得吞掉表格形态注入行——表格否决命中
    （含 '|' + dB + 失效表五列签名）→ 聚合行 fail-closed（unverifiable），
    绝不会整行 contextual。"""
    _write_aggregate_run(tmp_path)
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["n_contextual"] == 0
    assert result["mismatches"] == []


def test_report_traceability_zero_width_aggregate_label_not_exempt(tmp_path):
    """⑰f ZWS 注入：`失效电平中位\\u200b数` 经 NFKC+零宽剥离后仍识别为聚合
    结论行——篡改 -99.0 走事件重算比对 → passed=False（不被脚注/正文旁路）。"""
    events = [
        {"type": "failure_level", "ts_ms": 1, "style": "tone",
         "failure_level_db": -5.0, "freq_mhz": 2412.5},
        {"type": "failure_level", "ts_ms": 2, "style": "tone",
         "failure_level_db": -7.0, "freq_mhz": 2412.5},
    ]
    (tmp_path / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    line = (
        "> 结论：单样式数据——无跨样式对比；样式 tone 失效电平中位"
        "\u200b数 -99.0 dB（有效 2 条（按条目计））。"
    )
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "ok"
    assert result["passed"] is False
    assert [item["value"] for item in result["mismatches"]] == [-99.0]
    assert result["mismatches"][0]["line_no"] == 1
    assert result["n_contextual"] == 0


@pytest.mark.parametrize("label", ["中位值", "median", "最小值", "最大值"])
def test_report_traceability_aggregate_synonym_labels_fail_closed(tmp_path, label):
    """⑰g 同义标签：中位值/median/最小值/最大值 均识别为聚合行——无法按
    既有结论形态解析时 fail-closed（unverifiable、passed=False），不豁免。"""
    _write_aggregate_run(tmp_path)
    line = f"> 结论：最薄弱样式为 tone（{label} -99.0 dB）"
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["n_contextual"] == 0
    assert result["mismatches"] == []


def _write_minus_twenty_run(run_dir: Path) -> None:
    """events 含 tone -20.0：让 `-20.0 dB` 在普通回查中可命中——用于证明
    结构规则不会把伪聚合行放回普通回查通道。"""
    (run_dir / "events.jsonl").write_text(
        json.dumps(
            {
                "type": "failure_level", "ts_ms": 1, "style": "tone",
                "failure_level_db": -20.0, "freq_mhz": 2412.5,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "invisible",
    ["\u2060", "\u00ad", "\u200f", "\ufe0f"],  # WJ / SHY / RLM / VS16
)
def test_report_traceability_invisible_chars_cannot_bypass_structural_rule(
    tmp_path, invisible
):
    """⑰h 不可见字符：U+2060/U+00AD/U+200F/U+FE0F 注入 `中位` 标签，数值取
    events 已存在的 -20.0——结构规则仍判聚合、解析失败 → unverifiable，
    n_traced=0（绝不放回普通回查）。"""
    _write_minus_twenty_run(tmp_path)
    line = f"> 结论：最薄弱样式为 tone（中{invisible}位 -20.0 dB）"
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["n_traced"] == 0
    assert result["mismatches"] == []


@pytest.mark.parametrize("label", ["中位", "min", "max"])
def test_report_traceability_unknown_aggregate_labels_fail_closed(tmp_path, label):
    """⑰i 中位/min/max：数值 -20.0 虽在 events 中可命中，`>` 行带 dB 的非
    读数行仍按聚合处理——未知标签解析失败 → unverifiable、passed=False。"""
    _write_minus_twenty_run(tmp_path)
    line = f"> 结论：最薄弱样式为 tone（{label} -20.0 dB）"
    report = _write_report(tmp_path, line + "\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["n_traced"] == 0
    assert result["mismatches"] == []


@pytest.mark.parametrize(
    "invisible",
    ["\u200b", "\u2060", "\u00ad", "\u200f", "\ufe0f", "\ufeff"],
)
def test_normalize_for_detection_strips_all_cf_and_variation_selectors(invisible):
    """⑰j 归一化：全部 Cf 格式字符 + FE00–FE0F + U+00AD 通用剥离（不再只列
    4 个码点）。"""
    assert _normalize_for_detection(f"中{invisible}位") == "中位"


def test_normalize_for_detection_nfkc_fullwidth_pipe():
    """⑰k NFKC：全角竖线折叠为 ASCII '|'（表格结构检测不因全角变体绕过）。"""
    assert _normalize_for_detection("｜") == "|"


def test_report_traceability_single_style_conclusion_median_recomputed(tmp_path):
    """⑱b R105 b)：单样式结论行 median 走事件重算——合法值 passed、篡改后
    mismatch 点名（结论行不再因 '>' 前缀豁免）。"""
    events = [
        {"type": "failure_level", "ts_ms": 1, "style": "tone",
         "failure_level_db": -5.0, "freq_mhz": 2412.5},
        {"type": "failure_level", "ts_ms": 2, "style": "tone",
         "failure_level_db": -7.0, "freq_mhz": 2412.5},
    ]
    (tmp_path / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    line = (
        "> 结论：单样式数据——无跨样式对比；样式 tone 失效电平中位数 "
        "{} dB（有效 2 条（按条目计））。"
    )
    report = _write_report(tmp_path, line.format("-6.0") + "\n")
    valid = verify_report_traceability(report, str(tmp_path))
    assert valid["passed"] is True
    assert valid["status"] == "ok"
    assert valid["n_traced"] == 1

    tampered_line = line.format("-99.0")
    _write_report(tmp_path, tampered_line + "\n")
    result = verify_report_traceability(report, str(tmp_path))
    assert result["passed"] is False
    assert result["status"] == "ok"
    assert result["mismatches"] == [
        {
            "value": -99.0,
            "unit": "dB",
            "line_no": 1,
            "context": tampered_line[:60],
        }
    ]


def test_report_traceability_weakest_freq_median_tamper_detected(tmp_path):
    """⑱c R105 d)：最薄弱频点结论的 median 按 freq_mhz 分组重算——篡改后
    必检出（可区分于最薄弱样式 median）。"""
    events = [
        {"type": "failure_level", "ts_ms": 1, "style": "tone",
         "failure_level_db": -1.0, "freq_mhz": 2412.5},
        {"type": "failure_level", "ts_ms": 2, "style": "tone",
         "failure_level_db": -2.0, "freq_mhz": 2412.5},
        {"type": "failure_level", "ts_ms": 3, "style": "tone",
         "failure_level_db": -9.0, "freq_mhz": 5760.0},
        {"type": "failure_level", "ts_ms": 4, "style": "tone",
         "failure_level_db": -10.0, "freq_mhz": 5760.0},
        {"type": "failure_level", "ts_ms": 5, "style": "pulse",
         "failure_level_db": -8.0, "freq_mhz": 5760.0},
        {"type": "failure_level", "ts_ms": 6, "style": "pulse",
         "failure_level_db": -7.0, "freq_mhz": 5760.0},
    ]
    (tmp_path / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    line = (
        "> 结论：跨样式对比（按失效电平中位数升序）：最薄弱样式为 pulse"
        "（失效电平中位数 -7.5 dB）；最薄弱频点为 5760.0 MHz"
        "（失效电平中位数 {} dB）。"
    )
    report = _write_report(tmp_path, line.format("-8.5") + "\n")
    valid = verify_report_traceability(report, str(tmp_path))
    assert valid["passed"] is True
    assert valid["n_traced"] == 3  # 样式 median + 频点 median + 频点值 MHz

    tampered_line = line.format("-88.5")
    _write_report(tmp_path, tampered_line + "\n")
    result = verify_report_traceability(report, str(tmp_path))
    assert result["passed"] is False
    assert [item["value"] for item in result["mismatches"]] == [-88.5]
    assert result["mismatches"][0]["line_no"] == 1


def test_report_traceability_aggregate_without_events_unverifiable(tmp_path):
    """⑱ R105 负向：报告含失效聚合行、events.jsonl 删除 → status='unverifiable'
    且 passed=False（不得因聚合值无从重算而假绿）。"""
    report = _build_aggregate_report(tmp_path)
    (tmp_path / "events.jsonl").unlink()
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []  # 无来源≠数值差异（不虚构差异条目）
    assert result["n_traced"] < result["n_numbers"]  # 聚合值未计入 traced


def test_report_traceability_aggregate_without_failure_level_events_unverifiable(
    tmp_path,
):
    """⑱b events.jsonl 在但无 failure_level 事件 → 同样 unverifiable（不假绿）。"""
    report = _build_aggregate_report(tmp_path)
    (tmp_path / "events.jsonl").write_text(
        '{"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0}\n',
        encoding="utf-8",
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_report_traceability_valid_aggregate_report_passed(tmp_path):
    """⑲ R105 正向（防收紧后误杀）：合法聚合报告 → passed=True、status='ok'。"""
    report = _build_aggregate_report(tmp_path)
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_traced"] == 11


def _write_emc_run(run_dir: Path, *, with_result_json: bool) -> dict:
    """EMC 传导读数 run 夹具：result.json（可选）承载 scenario_result.result。

    与 run_demo 落盘形状一致——报告由 build_report 生成，result.json 只作
    verifier 回查源（R105 F5）。
    """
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


def test_report_traceability_emc_report_with_result_json_traced(tmp_path):
    """⑳ F5：合法 EMC 报告——result.json 计入回查源，模拟读数数字计 traced，
    不再是不可溯差异（23 份存量 EMC 报告误报修复的仓内化）。"""
    emc = _write_emc_run(tmp_path, with_result_json=True)
    report = build_report(str(tmp_path), _emc_result(emc))
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_contextual"] == 0
    assert result["n_traced"] == 5  # EMC 4 数字 + monitor 频点 1


def test_report_traceability_emc_report_without_result_json_fails(tmp_path):
    """⑳b 无兜底：result.json 缺失时 EMC 读数无可回查来源——4 个读数
    如实 mismatch、passed=False（不 contextual 豁免）；monitor 频点仍可溯。"""
    emc = _write_emc_run(tmp_path, with_result_json=False)
    report = build_report(str(tmp_path), _emc_result(emc))
    result = verify_report_traceability(report, str(tmp_path))

    assert result["passed"] is False
    assert result["status"] == "ok"
    assert result["n_contextual"] == 0
    assert result["n_traced"] == 1  # monitor 频点照常回查
    assert {item["value"] for item in result["mismatches"]} == {
        100000000.0,
        -99.20818753952375,
        7.791812460476251,
        52.20818753952375,
    }


def test_report_traceability_forged_emc_section_row_not_exempt(tmp_path):
    """⑳c 伪造 `## EMC` 标题 + 同形读数行（无 result.json）→ 无任何豁免，
    两数字均 mismatch、passed=False（标题不再影响判定）。"""
    _write_run_files(tmp_path)
    report = _write_report(
        tmp_path,
        "## EMC 传导摸底（模拟）\n> 150000.0 Hz | -99.0 dB | -\n",
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "ok"
    assert result["passed"] is False
    assert result["n_contextual"] == 0
    assert [item["value"] for item in result["mismatches"]] == [150000.0, -99.0]


def test_report_traceability_emc_row_with_result_json_hit_passes(tmp_path):
    """⑳d EMC 段内同形行 + result.json 命中 → 普通回查通过（traced=2，
    contextual=0）；豁免面不含任何 EMC 自由兜底。"""
    _write_run_files(tmp_path)
    (tmp_path / "result.json").write_text(
        json.dumps(
            {"emc": {"readings": [{"freq_hz": 150000.0, "power_dbm": -99.0}]}},
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    report = _write_report(
        tmp_path,
        "## EMC 传导摸底（模拟）\n> 150000.0 Hz | -99.0 dBm | -\n",
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "ok"
    assert result["passed"] is True
    assert result["mismatches"] == []
    assert result["n_contextual"] == 0
    assert result["n_traced"] == 2


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_sci_forms_rejects_non_finite(value):
    """㉑ F8：_sci_forms 对 inf/-inf/nan 显式 ValueError——不再 split('e') 崩溃。"""
    with pytest.raises(ValueError, match="非有限"):
        _sci_forms(value)


def test_report_traceability_non_finite_report_number_mismatch_not_crash(tmp_path):
    """㉑b F8：报告含 1e999（提取为 inf）→ 转 mismatch、不崩溃、passed=False。"""
    _write_run_files(tmp_path)
    report = _write_report(tmp_path, "电平 1e999 dB\n")
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "ok"
    assert result["passed"] is False
    assert len(result["mismatches"]) == 1
    assert math.isinf(result["mismatches"][0]["value"])
    assert result["mismatches"][0]["line_no"] == 1


def test_report_traceability_recompute_overflow_unverifiable(tmp_path):
    """㉑c F9：超大 int 偶数条 median 求和 OverflowError → 捕获并转
    unverifiable（events 在场，排除“缺事件”路径），不崩溃。"""
    huge = 10**400
    events = [
        {
            "type": "failure_level", "ts_ms": 1, "style": "tone",
            "failure_level_db": huge, "freq_mhz": 2412.5,
        },
        {
            "type": "failure_level", "ts_ms": 2, "style": "tone",
            "failure_level_db": huge, "freq_mhz": 2412.5,
        },
    ]
    (tmp_path / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    report = _write_report(
        tmp_path, "> | tone | -6.0 dB | 2 | -7.0 dB | -5.0 dB |\n"
    )
    result = verify_report_traceability(report, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False
    assert result["mismatches"] == []
