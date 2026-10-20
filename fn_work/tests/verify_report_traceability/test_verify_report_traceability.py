"""verify_report_traceability 对抗测试（R105-B″：失效节整节重生成逐字比对）。

口径：验证器从 events.jsonl 的 failure_level 事件重建条目，用与 build_report
同一渲染器生成期望节，与报告 ``## 失效电平对比`` 节逐行逐字比对；不解析报告
数值、不依赖清单。用例覆盖：

- 合法节（多/单/全 unknown 三种降级）全 pass；
- 表格 median/min/max/n_runs、结论中位数、最薄弱样式/频点、行交换、整节删除、
  标题改写、重复节 → 全部 passed=False 且点名；
- 「报告表 vs events 空」「无失效注 vs events 有」双向不一致 → fail；
- events 文件缺失：无失效注 pass、有表 unverifiable（不诬告）；
- EMC 读数按数据文件回查（不再整段跳过）；静态口径整句精确白名单（近似句不豁免）；
- 普通回查（events/result.json 同值/同数值命中、词界、科学计数、非有限值）；
- HTML 实体/标签、Markdown 记号、多组千分位、列表符号、隐藏容器等可见形态；
- events 缺失/损坏/非法 UTF-8 → unverifiable；输入形状错（报告/目录缺失）ValueError。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.shared.render_failure_section import (
    FAILURE_SECTION_TITLE,
    NO_FAILURE_NOTE,
    failure_section_body,
)
from src.verify_report_traceability.verify_report_traceability import (
    verify_report_traceability,
)

#: 三事件两样式夹具：tone 中位 -4（-5/-3），pulse 中位 -7；最弱样式 pulse，
#: 最弱频点 5760.0（中位 -7 < 2412.5 的 -4）。
ENTRIES = [
    {"step": 1, "style": "tone", "failure_level_db": -5.0, "freq_mhz": 2412.5},
    {"step": 2, "style": "tone", "failure_level_db": -3.0, "freq_mhz": 2412.5},
    {"step": 3, "style": "pulse", "failure_level_db": -7.0, "freq_mhz": 5760.0},
]

SINGLE_ENTRIES = [
    {"step": 1, "style": "tone", "failure_level_db": -5.0},
    {"step": 2, "style": "tone", "failure_level_db": -3.0},
]

UNKNOWN_ENTRIES = [
    {"step": 1, "style": "tone", "failure_level_db": "unknown"},
    {"step": 2, "style": "pulse", "failure_level_db": "unknown"},
]


def _write_events(run_dir: Path, entries, extra_events=()) -> None:
    lines = [{"type": "failure_level", **entry} for entry in entries]
    lines.extend(extra_events)
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in lines) + "\n",
        encoding="utf-8",
    )


def _write_run(run_dir: Path, entries=ENTRIES, extra_events=(), result=None) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    _write_events(run_dir, entries, extra_events)
    if result is not None:
        (run_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )


def _write_report(run_dir: Path, body: list[str], extra_sections: str = "") -> str:
    text = (
        "# Run Report\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(body)
        + "\n"
    )
    if extra_sections:
        text += "\n" + extra_sections + "\n"
    path = run_dir / "report.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _valid_body(entries=ENTRIES) -> list[str]:
    return failure_section_body(entries)


def _tampered(body: list[str], old: str, new: str) -> list[str]:
    tampered = []
    hit = False
    for line in body:
        if old in line:
            tampered.append(line.replace(old, new))
            hit = True
        else:
            tampered.append(line)
    assert hit, f"夹具未命中替换锚: {old!r}"
    return tampered


# ------------------------------ 合法节（三种降级） ------------------------------


def test_verify_multi_style_section_matches_events_passes(tmp_path):
    _write_run(tmp_path)
    path = _write_report(tmp_path, _valid_body())

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True
    assert result["status"] == "ok"
    assert result["mismatches"] == []
    assert result["n_numbers"] == result["n_traced"] == 9


def test_verify_single_style_conclusion_passes(tmp_path):
    _write_run(tmp_path, entries=SINGLE_ENTRIES)
    path = _write_report(tmp_path, _valid_body(SINGLE_ENTRIES))

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True
    assert "单样式数据" in Path(path).read_text(encoding="utf-8")


def test_verify_all_unknown_conclusion_passes(tmp_path):
    _write_run(tmp_path, entries=UNKNOWN_ENTRIES)
    path = _write_report(tmp_path, _valid_body(UNKNOWN_ENTRIES))

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True
    assert "全部 2 条条目失效电平均为 unknown" in Path(path).read_text(
        encoding="utf-8"
    )


def test_verify_no_failure_note_passes_with_no_events(tmp_path):
    _write_run(tmp_path, entries=[])
    path = _write_report(tmp_path, [NO_FAILURE_NOTE])

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True
    assert result["n_numbers"] == 0


# ------------------------------ 节内容篡改 → fail ------------------------------


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("| -4.0 dB", "| -3.0 dB"),  # tone 中位数
        ("| -7.0 dB", "| -6.0 dB"),  # pulse 中位数
        ("| -5.0 dB | -3.0 dB |", "| -5.0 dB | -2.0 dB |"),  # tone min/max
        ("| 2 |", "| 3 |"),  # n_runs
        ("| -5.0 dB | -3.0 dB |", "| -4.5 dB | -3.0 dB |"),  # min-only
        ("最薄弱样式为 pulse（失效电平中位数 -7.0 dB）", "最薄弱样式为 pulse（失效电平中位数 -6.0 dB）"),
        ("最薄弱频点为 5760.0 MHz（失效电平中位数 -7.0 dB）", "最薄弱频点为 5760.0 MHz（失效电平中位数 -5.0 dB）"),
        ("最薄弱频点为 5760.0 MHz", "最薄弱频点为 888.8 MHz"),  # 频点值本身
    ],
)
def test_verify_tampered_section_value_fails_and_names_line(tmp_path, old, new):
    _write_run(tmp_path)
    body = _tampered(_valid_body(), old, new)
    path = _write_report(tmp_path, body)

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert result["status"] == "ok"
    assert result["mismatches"]
    # 被改行上的数字必须点名（value 非 None）。
    assert any(item["value"] is not None for item in result["mismatches"])


def test_verify_tampered_median_names_value_and_line(tmp_path):
    """S-06：中位数篡改用例断言被改值与行号（不只断 passed=False）。"""
    _write_run(tmp_path)
    body = _tampered(_valid_body(), "| tone | -4.0 dB", "| tone | -3.0 dB")
    path = _write_report(tmp_path, body)
    line_no = next(
        idx
        for idx, line in enumerate(Path(path).read_text(encoding="utf-8").split("\n"), 1)
        if "tone | -3.0 dB" in line
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(
        item["value"] == -3.0 and item["line_no"] == line_no
        for item in result["mismatches"]
    )


def test_verify_tilde_fence_hides_section_fails(tmp_path):
    """波浪线围栏内的标题同样不是可见节。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n~~~text\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n~~~\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_swapped_rows_fails(tmp_path):
    _write_run(tmp_path)
    body = _valid_body()
    row_indexes = [
        idx
        for idx, line in enumerate(body)
        if line.startswith("> | ") and "---" not in line and "| 样式 |" not in line
    ]
    body[row_indexes[0]], body[row_indexes[1]] = body[row_indexes[1]], body[row_indexes[0]]
    path = _write_report(tmp_path, body)

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"]


def test_verify_table_header_rewrite_fails_without_number(tmp_path):
    """表头纯文字改动（该行无 dB 数字）→ 结构化差异记录（value=None）仍 fail。"""
    _write_run(tmp_path)
    body = _tampered(_valid_body(), "> | 样式 |", "> | 类型 |")
    path = _write_report(tmp_path, body)

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] is None for item in result["mismatches"])


def test_verify_weakest_style_name_rewrite_fails(tmp_path):
    _write_run(tmp_path)
    body = _tampered(_valid_body(), "最薄弱样式为 pulse", "最薄弱样式为 tone")
    path = _write_report(tmp_path, body)

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert result["mismatches"]


def test_verify_placeholder_report_unverifiable(tmp_path):
    """占位报告（运行在收尾前失败）→ unverifiable，不诬告为篡改。"""
    _write_run(tmp_path)
    report = tmp_path / "report.md"
    report.write_text(
        "# Run Report\n\n> 占位：正文由 build_report 在收尾阶段生成。\n",
        encoding="utf-8",
    )

    result = verify_report_traceability(str(report), str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_deleted_section_fails(tmp_path):
    _write_run(tmp_path)
    path = tmp_path / "report.md"
    path.write_text("# Run Report\n\n## 其它\n\n无\n", encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False
    assert any("缺少失效电平对比节" in item["context"] for item in result["mismatches"])


def test_verify_renamed_heading_fails(tmp_path):
    _write_run(tmp_path)
    path = tmp_path / "report.md"
    path.write_text(
        "# Run Report\n\n## 失效电平对比（篡改）\n\n"
        + "\n".join(_valid_body())
        + "\n",
        encoding="utf-8",
    )

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_zwsp_duplicate_visible_section_fails(tmp_path):
    """C-1：定义形 decoy + 零宽字符伪装的可见重复节（数字已改）→ fail。"""
    _write_run(tmp_path)
    body = _valid_body()
    tampered = [line.replace("-7.0 dB", "-2400.0 dB") for line in body]
    text = (
        "# Run Report\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(body)
        + "\n\n"
        + FAILURE_SECTION_TITLE
        + "\u200b\n\n"
        + "\n".join(tampered)
        + "\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_section_hidden_in_code_fence_fails(tmp_path):
    """C-2：真节搬进 fenced code block（可见处无失效节）→ fail。"""
    _write_run(tmp_path)
    body = _valid_body()
    text = (
        "# Run Report\n\n```text\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(body)
        + "\n## 结束\n```\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_fabricated_table_outside_section_fails(tmp_path):
    """C-3：失效节外出现失效表表头（伪造表）→ 结构 mismatch。"""
    _write_run(tmp_path, entries=[])
    fabricated = [
        "> | 样式 | 失效电平中位数 (dB) | 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |",
        "> | --- | --- | --- | --- | --- |",
        "> | tone | 2400.0 dB | 9 | 2400.0 dB | 2400.0 dB |",
    ]
    path = _write_report(
        tmp_path,
        [NO_FAILURE_NOTE],
        extra_sections="## 其他\n\n" + "\n".join(fabricated),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("结构可疑" in item["context"] for item in result["mismatches"])


def test_verify_u2028_line_separator_fails(tmp_path):
    """C-4：用 U+2028 替换节内换行（splitlines 会还原、Markdown 不还原）→ fail。"""
    _write_run(tmp_path)
    body = _valid_body()
    merged = "\u2028".join(body)
    path = tmp_path / "report.md"
    path.write_text(
        "# Run Report\n\n" + FAILURE_SECTION_TITLE + "\n\n" + merged + "\n",
        encoding="utf-8",
    )

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_subheading_variant_fails(tmp_path):
    """### 标题 / blockquote 标题等变体不得充当节锚。"""
    _write_run(tmp_path)
    body = _valid_body()
    path = tmp_path / "report.md"
    path.write_text(
        "# Run Report\n\n### 失效电平对比\n\n" + "\n".join(body) + "\n",
        encoding="utf-8",
    )

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_traditional_chinese_heading_variant_fails(tmp_path):
    """繁体/同形变体标题（无定义形标题）不得充当节锚。"""
    _write_run(tmp_path)
    body = _valid_body()
    path = tmp_path / "report.md"
    path.write_text(
        "# Run Report\n\n## 失效電平對比\n\n" + "\n".join(body) + "\n",
        encoding="utf-8",
    )

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_style_line_break_variants_roundtrip_passes(tmp_path):
    """F06–F08：style 含 CR/U+2028/NEL 时两侧同用 sanitize_cell → 不假红。"""
    entries = [
        {"step": 1, "style": "to\rne", "failure_level_db": -5.0},
        {"step": 2, "style": "to\u2028ne", "failure_level_db": -3.0},
        {"step": 3, "style": "to\x85ne", "failure_level_db": -7.0},
    ]
    _write_run(tmp_path, entries=entries)
    path = _write_report(tmp_path, _valid_body(entries))

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_handwritten_expected_multi_style_passes(tmp_path):
    """独立手写期望文本（不经渲染器）→ pass——防两侧同源漂移自证。"""
    _write_run(tmp_path)
    body = [
        "> | 样式 | 失效电平中位数 (dB) | 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |",
        "> | --- | --- | --- | --- | --- |",
        "> | pulse | -7.0 dB | 1 | -7.0 dB | -7.0 dB |",
        "> | tone | -4.0 dB | 2 | -5.0 dB | -3.0 dB |",
        "",
        "> 结论：跨样式对比（按失效电平中位数升序）：最薄弱样式为 pulse"
        "（失效电平中位数 -7.0 dB）；最薄弱频点为 5760.0 MHz"
        "（失效电平中位数 -7.0 dB）。",
    ]
    path = _write_report(tmp_path, body)

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_empty_section_body_names_title_line(tmp_path):
    """节标题在位、正文清空 → 差异行号指向节标题（不是报告第 1 行）。"""
    _write_run(tmp_path)
    path = tmp_path / "report.md"
    text = "# Run Report\n\n" + FAILURE_SECTION_TITLE + "\n\n## 其他\n\n无\n"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False
    assert any(item["line_no"] == 3 for item in result["mismatches"])


def test_verify_non_hashable_style_unverifiable_not_crash(tmp_path):
    """events style 为 dict（不可哈希）→ unverifiable，不抛 TypeError。"""
    _write_run(
        tmp_path,
        extra_events=[
            {
                "type": "failure_level",
                "style": {"x": 1},
                "failure_level_db": -5.0,
            }
        ],
    )
    path = _write_report(tmp_path, [NO_FAILURE_NOTE])

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_duplicate_section_fails(tmp_path):
    _write_run(tmp_path)
    body = _valid_body()
    path = _write_report(
        tmp_path, body, extra_sections=FAILURE_SECTION_TITLE + "\n\n" + "\n".join(body)
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("重复失效电平对比节" in item["context"] for item in result["mismatches"])


def test_verify_table_replaced_by_no_failure_note_fails(tmp_path):
    _write_run(tmp_path)
    path = _write_report(tmp_path, [NO_FAILURE_NOTE])

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_table_present_but_events_empty_fails(tmp_path):
    _write_run(tmp_path, entries=[])
    path = _write_report(tmp_path, _valid_body())

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


# ------------------------------ events 缺失/坏行 ------------------------------


def test_verify_missing_events_file_with_table_unverifiable(tmp_path):
    (tmp_path / "report.md").write_text(
        "# Run Report\n\n" + FAILURE_SECTION_TITLE + "\n\n"
        + "\n".join(_valid_body()) + "\n",
        encoding="utf-8",
    )

    result = verify_report_traceability(str(tmp_path / "report.md"), str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_missing_events_file_with_no_failure_note_unverifiable(tmp_path):
    """事件源缺失时即使报告写「无失效数据」也不判 pass——无法验证≠通过。"""
    (tmp_path / "report.md").write_text(
        "# Run Report\n\n" + FAILURE_SECTION_TITLE + "\n\n" + NO_FAILURE_NOTE + "\n",
        encoding="utf-8",
    )

    result = verify_report_traceability(str(tmp_path / "report.md"), str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_malformed_event_lines_unverifiable(tmp_path):
    """S-03：非空坏行/非 dict 视为事件损坏 → unverifiable（不得跳过放行）。"""
    _write_run(tmp_path)
    with open(tmp_path / "events.jsonl", "a", encoding="utf-8") as handle:
        handle.write("{not json}\n")
        handle.write('"not a dict"\n')
    path = _write_report(tmp_path, _valid_body())

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_verify_non_finite_failure_level_unverifiable(tmp_path, bad):
    """events 含 NaN/±inf 电平 → 不可验证（fail-closed），逐字一致也不 pass。"""
    entries = [
        {"step": 1, "style": "tone", "failure_level_db": bad},
        {"step": 2, "style": "pulse", "failure_level_db": -3.0},
    ]
    _write_run(tmp_path, entries=entries)
    path = _write_report(tmp_path, _valid_body(entries))

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_extreme_level_median_overflow_unverifiable(tmp_path):
    """有限极端值导致 median 溢出 inf → 不可验证（不放行）。"""
    entries = [
        {"step": 1, "style": "tone", "failure_level_db": 1e308},
        {"step": 2, "style": "tone", "failure_level_db": 1e308},
    ]
    _write_run(tmp_path, entries=entries)
    path = _write_report(tmp_path, _valid_body(entries))

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_non_finite_freq_unverifiable(tmp_path):
    """freq_mhz 为 NaN → 不可验证（频点维不可比）。"""
    entries = [
        {"step": 1, "style": "tone", "failure_level_db": -5.0, "freq_mhz": float("nan")},
        {"step": 2, "style": "tone", "failure_level_db": -3.0, "freq_mhz": 2412.5},
    ]
    _write_run(tmp_path, entries=entries)
    path = _write_report(tmp_path, _valid_body(entries))

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_non_failure_event_types_ignored(tmp_path):
    _write_run(
        tmp_path,
        extra_events=[{"type": "power_step", "style": "tone", "failure_level_db": 100.0}],
    )
    path = _write_report(tmp_path, _valid_body())

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


# ------------------------------ 空白容忍与精确性 ------------------------------


def test_verify_section_trailing_whitespace_tolerated(tmp_path):
    _write_run(tmp_path)
    path = _write_report(tmp_path, [line + "   " for line in _valid_body()])

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_section_internal_whitespace_change_fails(tmp_path):
    _write_run(tmp_path)
    body = _tampered(_valid_body(), "（失效电平中位数", "（失效电平 中位数")
    path = _write_report(tmp_path, body)

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


# ------------------------------ EMC 与静态白名单 ------------------------------


def test_verify_emc_numbers_checked_and_missing_fails(tmp_path):
    """R105 复审 C-01：EMC 不再整段豁免——无出处的 EMC 读数照常 mismatch。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections=(
            "## EMC 传导摸底（模拟）\n\n"
            "> 150000.0 Hz | -57.0 dBm | 50.0 dBµV | 10.0 dB"
        ),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 150000.0 for item in result["mismatches"])


def test_verify_emc_numbers_traced_from_result_json(tmp_path):
    """EMC 读数在 result.json（scenario_result.emc）有出处 → pass。"""
    _write_run(
        tmp_path,
        result={
            "scenario_result": {
                "result": {
                    "emc": {
                        "readings": [
                            {
                                "freq_hz": 150000.0,
                                "power_dbm": -57.0,
                                "power_dbuv": 50.0,
                                "margin_db": 10.0,
                            }
                        ]
                    }
                }
            }
        },
    )
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections=(
            "## EMC 传导摸底（模拟）\n\n"
            "> 150000.0 Hz | -57.0 dBm | 50.0 dBµV | 10.0 dB"
        ),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_renamed_ordinary_section_to_emc_still_checked(tmp_path):
    """把普通节改名为 ## EMC ... 不能跳过回查（C-01 回归）。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections="## EMC 其他\n\n> 结果 123.25 dB",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_static_footnote_exact_line_not_whitelisted_when_extended(tmp_path):
    _write_run(tmp_path)
    footnote = "> 数字纪律：报告关键数字均可回溯至原始数据文件，不做无出处修饰。"
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections="## 口径声明\n\n" + footnote + "\n" + footnote + " 7.5 dB",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 7.5 for item in result["mismatches"])


# ------------------------------ 普通回查 ------------------------------


def test_verify_ordinary_number_traced_from_events(tmp_path):
    _write_run(tmp_path, extra_events=[{"type": "note", "level": -99.5}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 补充电平 -99.5 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_ordinary_number_traced_from_result_json(tmp_path):
    _write_run(tmp_path, result={"note_value": 123.25})
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 结果 123.25 dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_ordinary_number_missing_mismatch(tmp_path):
    _write_run(tmp_path)
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 结果 123.25 dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 123.25 for item in result["mismatches"])


def test_verify_ordinary_number_sign_boundary(tmp_path):
    _write_run(tmp_path, extra_events=[{"type": "note", "level": 55.0}])
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 补充 -55.0 dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_ordinary_scientific_notation_equivalent(tmp_path):
    _write_run(tmp_path, extra_events=[{"type": "note", "sample_rate": "2.4e9"}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 采样率 2400000000 Hz"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_non_finite_number_unverifiable_not_crash(tmp_path):
    _write_run(tmp_path)
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 异常 1e999 dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


# ------------------------------ 复审 N 系列（第二轮对抗） ------------------------------


def test_verify_zero_width_digits_normalized_and_missing_fails(tmp_path):
    """N-01：`9\u200b9\u200b9\u200b3` 可见 9993、无出处 → 不得只抽末位数字放行。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 伪造 9\u200b9\u200b9\u200b3 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 9993.0 for item in result["mismatches"])


def test_verify_zero_width_digits_traced_when_source_present(tmp_path):
    _write_run(tmp_path, extra_events=[{"type": "note", "v": 9993}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 读数 9\u200b9\u200b9\u200b3 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_section_inside_script_html_block_fails(tmp_path):
    """N-02：<script> 块内的定义形标题不是可见节 → 缺失节 fail。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n<script>\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n</script>\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_inline_html_tag_block_hidden_section_fails(tmp_path):
    """任意独占一行的开放标签（<span hidden>）内的标题也不是可见节。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n<span hidden>\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n</span>\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_fence_info_string_does_not_close_block(tmp_path):
    """N-08：```not-a-close 不是闭合 fence；其后的标题仍在代码块内 → fail。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n```text\n```not-a-close\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_plain_table_outside_section_fails(tmp_path):
    """N-03：plain Markdown 失效表（无 > 前缀）也不得绕过结构检测。"""
    _write_run(tmp_path, entries=[])
    rows = [
        "| 样式 | 失效电平中位数 (dB) | 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |",
        "| --- | --- | --- | --- | --- |",
        "| tone | 2400.0 dB | 9 | 2400.0 dB | 2400.0 dB |",
    ]
    path = _write_report(
        tmp_path,
        [NO_FAILURE_NOTE],
        extra_sections="## 其他\n\n" + "\n".join(rows),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("结构可疑" in item["context"] for item in result["mismatches"])


def test_verify_split_table_header_outside_section_fails(tmp_path):
    """N-03c：表头两标记拆到相邻两行也不得绕过结构检测。"""
    _write_run(tmp_path, entries=[])
    rows = [
        "| 样式 | 失效电平中位数 (dB) |",
        "| 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |",
        "| --- | --- | --- | --- | --- |",
        "| tone | 2400.0 dB | 9 | 2400.0 dB | 2400.0 dB |",
    ]
    path = _write_report(
        tmp_path,
        [NO_FAILURE_NOTE],
        extra_sections="## 其他\n\n" + "\n".join(rows),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("结构可疑" in item["context"] for item in result["mismatches"])


@pytest.mark.parametrize(
    "text",
    ["－2412.5 dB", "- 2412.5 dB", "-\u200b2412.5 dB", "–2412.5 dB"],
)
def test_verify_sign_variants_do_not_match_positive_token(tmp_path, text):
    """N-04：全角/空格/零宽负号归一后仍按负数回查，不得命中正 token。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": 2412.5}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 电平 " + text
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_sign_normalized_matches_negative_source(tmp_path):
    _write_run(tmp_path, extra_events=[{"type": "note", "v": -2412.5}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 电平 －2412.5 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_traceability_field_in_result_json_not_a_source(tmp_path):
    """SELF-1：失败值写回 result.json 的 traceability 后重验不得自愈。"""
    _write_run(tmp_path)
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 结果 123.25 dB")
    first = verify_report_traceability(path, str(tmp_path))
    assert first["passed"] is False

    (tmp_path / "result.json").write_text(
        json.dumps({"traceability": first}, ensure_ascii=False), encoding="utf-8"
    )
    second = verify_report_traceability(path, str(tmp_path))

    assert second["passed"] is False


def test_verify_events_jsonl_with_bom_passes(tmp_path):
    """N-09：首行 BOM 不得把首条事件判坏。"""
    _write_run(tmp_path)
    raw = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    (tmp_path / "events.jsonl").write_text("\ufeff" + raw, encoding="utf-8")
    path = _write_report(tmp_path, _valid_body())

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_unreadable_events_unverifiable(tmp_path):
    """N-07：events.jsonl 存在但不可读 → unverifiable（不得当空文件放行）。"""
    _write_run(tmp_path)
    path = _write_report(tmp_path, [NO_FAILURE_NOTE])
    events = tmp_path / "events.jsonl"
    events.chmod(0)
    try:
        result = verify_report_traceability(path, str(tmp_path))
    finally:
        events.chmod(0o600)

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_unrelated_heading_with_failure_word_not_flagged(tmp_path):
    """N-13：合法标题只含「失效」但不含「对比」时不得误判为伪装节标题。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 失效原因分析\n\n见上表。"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_nan_text_reading_unverifiable(tmp_path):
    """N-14：可见 "nan dB" 文本无数字条目也不得放行。"""
    _write_run(tmp_path)
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 读数 nan dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_style_named_inf_or_nan_passes(tmp_path):
    """N-10：style 名恰为 inf/nan 不得被有限性扫描误伤。"""
    entries = [
        {"step": 1, "style": "inf", "failure_level_db": -5.0},
        {"step": 2, "style": "inf", "failure_level_db": -3.0},
        {"step": 3, "style": "nan", "failure_level_db": -7.0},
    ]
    _write_run(tmp_path, entries=entries)
    path = _write_report(tmp_path, _valid_body(entries))

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_setext_heading_variant_fails(tmp_path):
    """Setext 标题（下划线式）同样不得充当节锚。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n失效电平对比\n===\n\n"
        + "\n".join(_valid_body())
        + "\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_entity_heading_variant_fails(tmp_path):
    """HTML 实体拼写的标题变体不得充当节锚。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n## &#22833;效电平对比\n\n"
        + "\n".join(_valid_body())
        + "\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_data_explicit_plus_sign_traced(tmp_path):
    """N-12：数据写 +7.0、报告写 7.0 → 等值命中。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": "+7.0"}])
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 电平 7.0 dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_data_sign_space_normalized(tmp_path):
    """数据写 '- 7.0'、报告写 -7.0 → 归一后命中。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": "- 7.0"}])
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 电平 -7.0 dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


# ------------------------------ 三轮复核（C3/S 系列） ------------------------------


def test_verify_html_entity_digits_normalized_and_missing_fails(tmp_path):
    """C3-01：实体数字渲染为 9993、无出处 → fail。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections="## 其他\n\n> 伪造 &#57;&#57;&#57;&#51; dB",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 9993.0 for item in result["mismatches"])


def test_verify_html_entity_unit_normalized(tmp_path):
    _write_run(tmp_path)
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections="## 其他\n\n> 伪造 9993 d&#66;",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 9993.0 for item in result["mismatches"])


def test_verify_inline_tags_inside_digits_joined(tmp_path):
    """C3-01：行内标签拆分数字（9<span></span>9…）按可见文本 9993 校验。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections="## 其他\n\n> 伪造 9<span></span>9<span></span>9<span></span>3 dB",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 9993.0 for item in result["mismatches"])


@pytest.mark.parametrize(
    "markup",
    ["9*9*9*3 dB", "9`9`9`3 dB", "9~~9~~9~~3 dB"],
)
def test_verify_markdown_markup_digits_not_bypass(tmp_path, markup):
    """M7–M9：强调/代码/删除线记号不得把 9993 拆成末位数字放行。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 伪造 " + markup
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_numeric_multiplication_not_traced(tmp_path):
    """3*4 dB 是乘式不是读数 → unverifiable（防记号剥离合并成 34）。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": 34}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 读数 3*4 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


@pytest.mark.parametrize("tag", ["script", "style", "pre", "textarea"])
def test_verify_section_inside_raw_html_block_fails(tmp_path, tag):
    """原始 HTML 块内的标题不是可见节 → 缺失节 fail。"""
    _write_run(tmp_path)
    text = (
        f"# Run Report\n\n<{tag}>\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + f"\n</{tag}>\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_section_inside_html_comment_fails(tmp_path):
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n<!--\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n-->\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_infinite_freq_unverifiable(tmp_path):
    entries = [
        {"step": 1, "style": "tone", "failure_level_db": -5.0, "freq_mhz": float("inf")},
        {"step": 2, "style": "tone", "failure_level_db": -3.0, "freq_mhz": 2412.5},
    ]
    _write_run(tmp_path, entries=entries)
    path = _write_report(tmp_path, _valid_body(entries))

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


@pytest.mark.parametrize(
    "prefix",
    [
        "</div><div hidden>",
        '</div><div style="display:none">',
    ],
)
def test_verify_unbalanced_close_before_hidden_container_fails(tmp_path, prefix):
    """U1/U2：前导多余闭合不得抵消其后的 hidden 开标签。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n"
        + prefix
        + "\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_excess_closes_inside_container_not_cancel_reopen(tmp_path):
    """U3/U4：容器内过量闭合后重新打开 hidden，仍须保持隐藏态。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n<div><div>\n"
        "</div></div></div><div hidden>\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_nested_html_container_not_closed_early(tmp_path):
    """同名嵌套容器只闭一层时外层仍隐藏后续内容 → 缺失节 fail。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n<div><div>\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n</div>\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_nested_mixed_container_not_closed_early(tmp_path):
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n<div><template>\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n</div>\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


def test_verify_div_hidden_across_blank_line_fails(tmp_path):
    """C3-02/S-04：未闭合 <div hidden> 跨空行仍隐藏后续内容 → 缺失节 fail。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n<div hidden>\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n</div>\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        ("2,400,000.0", 2400000.0),
        ("9,150,000.0", 9150000.0),
        ("1, 234.5", 1234.5),
        ("1 234.5", 1234.5),
        ("2_400.0", 2400.0),
        ("2'400.0", 2400.0),
    ],
)
def test_verify_multi_group_numbers_fully_normalized(tmp_path, number, expected):
    """C3-03：多组/空格/下划线/撇号千分位不得只校验末段。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections=f"## 其他\n\n> 伪造 {number} dB",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == expected for item in result["mismatches"])


def test_verify_list_bullet_is_positive(tmp_path):
    """C3-04：行首 `- 7.0 dB` 渲染为项目符号正数，不得按 -7.0 回查。"""
    _write_run(tmp_path)  # 数据只有 -7.0（pulse），没有 +7.0
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n- 7.0 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_entity_minus_normalized(tmp_path):
    """I3-01：`&#8722;` 实体负号按 -2412.5 校验。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": 2412.5}])
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections="## 其他\n\n> 电平 &#8722;2412.5 dB",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_events_only_bad_lines_unverifiable(tmp_path):
    """I3-02：events 非空但全为坏行/非 dict → 事件损坏 unverifiable。"""
    _write_run(tmp_path)
    (tmp_path / "events.jsonl").write_text(
        "{bad}\n[1, 2]\n", encoding="utf-8"
    )
    path = _write_report(tmp_path, [NO_FAILURE_NOTE])

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_invalid_utf8_events_unverifiable_not_crash(tmp_path):
    """M3-02：events 非法 UTF-8 → unverifiable，不抛 UnicodeDecodeError。"""
    _write_run(tmp_path)
    (tmp_path / "events.jsonl").write_bytes(b"\xff\xfe not utf8")
    path = _write_report(tmp_path, [NO_FAILURE_NOTE])

    result = verify_report_traceability(path, str(tmp_path))

    assert result["status"] == "unverifiable"
    assert result["passed"] is False


def test_verify_csv_field_commas_not_merged(tmp_path):
    """I3-03：CSV 字段分隔逗号不得合成不存在的千分位 token。"""
    _write_run(tmp_path)
    (tmp_path / "kpi.csv").write_text(
        "timestamp_ms,judge_per\n123,456.7\n", encoding="utf-8"
    )
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 读数 123456.7 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_nested_traceability_not_source(tmp_path):
    """I3-04：任意层级 traceability 的值都不得作为数据源。"""
    _write_run(tmp_path)
    (tmp_path / "result.json").write_text(
        json.dumps(
            [
                {
                    "traceability": {
                        "mismatches": [{"value": 123.25, "unit": "dB"}]
                    }
                }
            ]
        ),
        encoding="utf-8",
    )
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 结果 123.25 dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_scientific_rounding_not_equivalent(tmp_path):
    """S-02：2400000001 Hz 不得因 `.6e` 舍入命中 2.4e9。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "sample_rate": "2.4e9"}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 采样率 2400000001 Hz"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


def test_verify_data_trailing_zeros_numeric_equivalent(tmp_path):
    """S-07：数据 7.00 与报告 7.0 数值等值 → pass。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": "7.00"}])
    path = _write_report(tmp_path, _valid_body(), extra_sections="## 其他\n\n> 电平 7.0 dB")

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_japanese_table_outside_section_fails(tmp_path):
    """S-01：日文/繁体同形表头也纳入结构防伪。"""
    _write_run(tmp_path, entries=[])
    rows = [
        "| 樣式 | 失效電平中位数 | 有効条目数 | 最小 (dB) | 最大 (dB) |",
        "| --- | --- | --- | --- | --- |",
        "| pulse | -3.0 dB | 99 | -3.0 dB | -3.0 dB |",
    ]
    path = _write_report(
        tmp_path,
        [NO_FAILURE_NOTE],
        extra_sections="## 他の\n\n" + "\n".join(rows),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("结构可疑" in item["context"] for item in result["mismatches"])


def test_verify_three_line_split_header_with_tags_fails(tmp_path):
    """C3-05：三行拆表头 + 行内标签/实体也不得绕过结构检测。"""
    _write_run(tmp_path, entries=[])
    lines = [
        "| 樣式 | 失效<span></span>電平中位数 |",
        "| &#26377;効条目数 |",
        "| 最小 (dB) | 最大 (dB) |",
        "| --- | --- | --- |",
        "| pulse | -3.0 dB | 99 | -3.0 dB | -3.0 dB |",
    ]
    path = _write_report(
        tmp_path,
        [NO_FAILURE_NOTE],
        extra_sections="## 他の\n\n" + "\n".join(lines),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("结构可疑" in item["context"] for item in result["mismatches"])


def test_verify_four_line_split_header_fails(tmp_path):
    """C3-05 延伸：4 行拆表头也不得绕过（窗口 2–4 行）。"""
    _write_run(tmp_path, entries=[])
    lines = [
        "| 樣式 |",
        "| 失效電平中位数 |",
        "| 有効条目数 |",
        "| 最小 (dB) | 最大 (dB) |",
        "| --- | --- | --- | --- |",
        "| pulse | -3.0 dB | 99 | -3.0 dB | -3.0 dB |",
    ]
    path = _write_report(
        tmp_path,
        [NO_FAILURE_NOTE],
        extra_sections="## 他の\n\n" + "\n".join(lines),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("结构可疑" in item["context"] for item in result["mismatches"])


def test_verify_indented_next_heading_ends_section(tmp_path):
    """M3-05：3 空格缩进的下一 `##` 标题按 CommonMark 结束失效节。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n\n   ## 其他\n\n无\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is True


def test_verify_extra_trailing_blank_lines_fail(tmp_path):
    """S-08：失效节后额外空行（构建器只留一个节间空行）→ fail。"""
    _write_run(tmp_path)
    text = (
        "# Run Report\n\n"
        + FAILURE_SECTION_TITLE
        + "\n\n"
        + "\n".join(_valid_body())
        + "\n\n\n\n## 其他\n\n无\n"
    )
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


# ------------------------------ 四轮复核（C4/T 系列） ------------------------------


@pytest.mark.parametrize(
    "markup",
    [
        "**2400.0** dB",
        "2400.0 **dB**",
        "*2400.0* dB",
        "`2400.0` dB",
        "[2400.0](http://x) dB",
        "2400.0 (dB)",
    ],
)
def test_verify_ascii_markdown_wrapped_value_checked(tmp_path, markup):
    """C4-1/C4-2：纯 ASCII Markdown 包裹/括号单位仍须抽取并回查。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 伪造 " + markup
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 2400.0 for item in result["mismatches"])


def test_verify_split_value_and_unit_lines_checked(tmp_path):
    """C4-2：值与单位分处两行（可见相邻）仍须回查。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections="## 其他\n\n> 伪造 2400.0\n> dB",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 2400.0 for item in result["mismatches"])


def test_verify_table_cell_unit_checked(tmp_path):
    _write_run(tmp_path)
    path = _write_report(
        tmp_path,
        _valid_body(),
        extra_sections="## 其他\n\n| pulse | 2400.0 | dB |",
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 2400.0 for item in result["mismatches"])


@pytest.mark.parametrize(
    "body",
    [
        "<div hidden>\n<!-- </div> -->\n## 失效电平对比",
        '<div hidden>\n<script>var x = "</div>";</script>\n## 失效电平对比',
    ],
)
def test_verify_html_comment_or_script_fake_close_unverifiable(tmp_path, body):
    """T-01：注释/脚本字符串里的 </div> 不得被当作真实闭合。"""
    _write_run(tmp_path)
    text = "# Run Report\n\n" + body + "\n\n" + "\n".join(_valid_body()) + "\n"
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")

    result = verify_report_traceability(str(path), str(tmp_path))

    assert result["passed"] is False


@pytest.mark.parametrize(
    "markup",
    ["9`9`9`3 dB", "9~~9~~9~~3 dB", "9_9_9_3 dB", "9\\9\\9\\3 dB", "9\\*9\\*9\\*3 dB"],
)
def test_verify_ascii_markdown_digits_not_bypass(tmp_path, markup):
    """T-02：纯 ASCII 行也不得跳过可见文本归一（只抽末位即假绿）。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": 3.0}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> " + markup
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert result["status"] == "unverifiable" or any(
        item["value"] == 9993.0 for item in result["mismatches"]
    )


def test_verify_nested_list_bullet_positive(tmp_path):
    """C4-6：嵌套列表 `- - 7.0 dB` 可见为正 7.0。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": 7.0}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n- - 7.0 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_fraction_checked(tmp_path):
    """C4-7：½ dB 按 0.5 回查（不得只取分母 2）。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 伪造 ½ dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 0.5 for item in result["mismatches"])


def test_verify_roman_numeral_checked(tmp_path):
    _write_run(tmp_path, extra_events=[{"type": "note", "v": 12.0}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 伪造 Ⅻ dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is True


def test_verify_angle_bracket_value_checked(tmp_path):
    """C4-8：可见尖括号数值 `<2400.0>` 不得被当标签删除。"""
    _write_run(tmp_path)
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 伪造 <2400.0> dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any(item["value"] == 2400.0 for item in result["mismatches"])


def test_verify_japanese_shinkei_table_outside_section_fails(tmp_path):
    """T-04：失効/有効件数同形表头也纳入结构防伪。"""
    _write_run(tmp_path, entries=[])
    rows = [
        "| 樣式 | 失効電平中位数 | 有効件数 | 最小 (dB) | 最大 (dB) |",
        "| --- | --- | --- | --- | --- |",
        "| pulse | -3.0 dB | 99 | -3.0 dB | -3.0 dB |",
    ]
    path = _write_report(
        tmp_path,
        [NO_FAILURE_NOTE],
        extra_sections="## 他の\n\n" + "\n".join(rows),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("结构可疑" in item["context"] for item in result["mismatches"])


def test_verify_table_header_synonyms_fails(tmp_path):
    """C4-5：样式/电平中位数/条目数 同义表头 + 无单位单元格 → 结构异常。"""
    _write_run(tmp_path, entries=[])
    rows = [
        "| 样式 | 电平中位数 (dB) | 条目数 |",
        "| --- | --- | --- |",
        "| pulse | 2400.0 | 1 |",
    ]
    path = _write_report(
        tmp_path,
        [NO_FAILURE_NOTE],
        extra_sections="## 其他\n\n" + "\n".join(rows),
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False
    assert any("结构可疑" in item["context"] for item in result["mismatches"])


def test_verify_data_underscore_not_synthesized(tmp_path):
    """T-03：数据侧不做分组归一（ASCII/非 ASCII 行为一致，不合成 1234.5）。"""
    _write_run(tmp_path, extra_events=[{"type": "note", "v": "1_234.5"}])
    path = _write_report(
        tmp_path, _valid_body(), extra_sections="## 其他\n\n> 读数 1234.5 dB"
    )

    result = verify_report_traceability(path, str(tmp_path))

    assert result["passed"] is False


# ------------------------------ 输入形状 ------------------------------


def test_verify_missing_report_raises_value_error(tmp_path):
    _write_run(tmp_path)
    with pytest.raises(ValueError, match="报告文件不存在"):
        verify_report_traceability(str(tmp_path / "report.md"), str(tmp_path))


def test_verify_missing_run_dir_raises_value_error(tmp_path):
    report = tmp_path / "report.md"
    report.write_text("# Run Report\n", encoding="utf-8")
    with pytest.raises(ValueError, match="运行目录不存在"):
        verify_report_traceability(str(report), str(tmp_path / "missing"))


def test_verify_accepts_pathlike_inputs(tmp_path):
    _write_run(tmp_path)
    path = _write_report(tmp_path, _valid_body())

    result = verify_report_traceability(Path(path), tmp_path)

    assert result["passed"] is True
