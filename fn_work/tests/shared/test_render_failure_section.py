"""shared render_failure_section 测试（R105-B″ 单一渲染＋R177 后半逐格增列＋R174 无可比档；演进轮⑭ B103）。

- cells 缺省（None）：对一组夹具的输出与增列前**逐字相同**——金文本是在测试外用改前模块
  （提交 9ecf57d 的 render_failure_section.py）在同一组夹具上生成的原文；
- cells 给了（＝真串口形态的 run）：对比表右起增六列；该行样式的条目恰一条且其档序号有同号格时
  六格逐格等于格值（含 wilson95 是列表、不可比档写「不可比」不出数字）；条目数≠1／无合格
  档序号／无同号格 → 六格全「—」；条目↔格只认档序号、不按位置；
- 无可比档行只在 cells 非空且没有一格 comparable 为 True 时出现；没有条目仍是单行注、不出表。
"""
from __future__ import annotations

import pytest

from src.shared.render_failure_section import (
    FAILURE_SECTION_TITLE,
    NO_COMPARABLE_NOTE,
    NO_FAILURE_NOTE,
    _judge_cell_for_step,
    failure_section_body,
)
from src.shared.wilson_interval import wilson_interval

_EN_DASH = "–"  # U+2013

_OLD_HEADER = (
    "> | 样式 | 失效电平中位数 (dB) | 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |"
)
_OLD_SEPARATOR = "> | --- | --- | --- | --- | --- |"
_NEW_HEADER_CELLS = [
    "可判帧数/帧数",
    "发包数",
    "丢包数",
    "判据窗 PER",
    "置信区间",
    "是否可比",
]
_NEW_HEADER = _OLD_HEADER + " " + " | ".join(_NEW_HEADER_CELLS) + " |"
_NEW_SEPARATOR = _OLD_SEPARATOR + " " + " | ".join(["---"] * 6) + " |"
_DASHES = ["—"] * 6

#: 失效档判据窗表（B103 批内合入时补）的标题行与表头行。
_FAILURE_CELL_TITLE = "> 失效档判据窗（逐格取自 judge_window 事件；没有该档事件的写“—”，不回算）："
_FAILURE_CELL_HEADER = (
    "> | 样式 | 档序号 | 失效电平 (dB) | 可判帧数/帧数 | 发包数 | 丢包数 | 判据窗 PER | 置信区间 | 是否可比 |"
)

#: 改前模块（提交 9ecf57d）在同一组夹具上的输出原文（cells 缺省——逐字零变面）。
_PRE_CHANGE_GOLDEN = {
    "empty": ([], [NO_FAILURE_NOTE]),
    "multi": (
        [
            {"step": 1, "style": "tone", "failure_level_db": -5.0, "freq_mhz": 2412.5},
            {"step": 0, "style": "pulse", "failure_level_db": -3.0, "freq_mhz": 5760.0},
        ],
        [
            _OLD_HEADER,
            _OLD_SEPARATOR,
            "> | tone | -5.0 dB | 1 | -5.0 dB | -5.0 dB |",
            "> | pulse | -3.0 dB | 1 | -3.0 dB | -3.0 dB |",
            "",
            "> 结论：跨样式对比（按失效电平中位数升序）：最薄弱样式为 tone（失效电平中位数 -5.0 dB）；最薄弱频点为 2412.5 MHz（失效电平中位数 -5.0 dB）。",
        ],
    ),
    "single": (
        [
            {"step": 1, "style": "tone", "failure_level_db": -5.0},
            {"step": 2, "style": "tone", "failure_level_db": -3.0},
        ],
        [
            "> 结论：单样式数据——无跨样式对比；样式 tone 失效电平中位数 -4.0 dB（有效 2 条（按条目计））。",
        ],
    ),
    "unknown": (
        [
            {"step": 1, "style": "tone", "failure_level_db": "unknown"},
            {"step": 2, "style": "pulse", "failure_level_db": "unknown"},
        ],
        [
            "> 结论：全部 2 条条目失效电平均为 unknown——无法定位薄弱样式/频点。",
        ],
    ),
    "mixed": (
        [
            {"step": 1, "style": "tone", "failure_level_db": -5.0, "freq_mhz": 2412.5},
            {"step": 2, "style": "tone", "failure_level_db": "unknown"},
            {"step": 3, "style": "pulse", "failure_level_db": -7.0, "freq_mhz": "5760"},
            {"step": 4, "style": "bln", "failure_level_db": -7, "freq_mhz": 2437.0},
        ],
        [
            _OLD_HEADER,
            _OLD_SEPARATOR,
            "> | bln | -7 dB | 1 | -7 dB | -7 dB |",
            "> | pulse | -7.0 dB | 1 | -7.0 dB | -7.0 dB |",
            "> | tone | -5.0 dB | 1 | -5.0 dB | -5.0 dB |",
            "",
            "> 结论：跨样式对比（按失效电平中位数升序）：最薄弱样式为 bln（失效电平中位数 -7 dB）；最薄弱中位数并列，按样式名字典序取先；最薄弱频点为 2437.0 MHz（失效电平中位数 -7 dB）；另有 1 条 unknown 电平条目未纳入数值统计。",
        ],
    ),
    "tie": (
        [
            {"step": 1, "style": "zeta", "failure_level_db": -4.0},
            {"step": 2, "style": "alpha", "failure_level_db": -4.0},
        ],
        [
            _OLD_HEADER,
            _OLD_SEPARATOR,
            "> | alpha | -4.0 dB | 1 | -4.0 dB | -4.0 dB |",
            "> | zeta | -4.0 dB | 1 | -4.0 dB | -4.0 dB |",
            "",
            "> 结论：跨样式对比（按失效电平中位数升序）：最薄弱样式为 alpha（失效电平中位数 -4.0 dB）；最薄弱中位数并列，按样式名字典序取先。",
        ],
    ),
    "no_style": (
        [
            {"step": 1, "failure_level_db": -5.0},
            {"step": 2, "style": None, "failure_level_db": -3.0},
        ],
        [
            "> 结论：单样式数据——无跨样式对比；样式 None 失效电平中位数 -4.0 dB（有效 2 条（按条目计））。",
        ],
    ),
    "injected": (
        [
            {"step": 1, "style": "a|b\nc", "failure_level_db": -5.0},
            {"step": 2, "style": "pulse", "failure_level_db": -7.0},
        ],
        [
            _OLD_HEADER,
            _OLD_SEPARATOR,
            "> | pulse | -7.0 dB | 1 | -7.0 dB | -7.0 dB |",
            "> | a\\|b / c | -5.0 dB | 1 | -5.0 dB | -5.0 dB |",
            "",
            "> 结论：跨样式对比（按失效电平中位数升序）：最薄弱样式为 pulse（失效电平中位数 -7.0 dB）。",
        ],
    ),
}

#: 三样式各一条失效条目（档 1／2／3），每行的有效条目数都是 1。
_THREE_STYLES = [
    {"step": 1, "style": "tone", "failure_level_db": -15.0, "freq_mhz": 2412.5},
    {"step": 2, "style": "pulse", "failure_level_db": -10.0, "freq_mhz": 5760.0},
    {"step": 3, "style": "bln", "failure_level_db": -5.0, "freq_mhz": 2437.0},
]

_CI_2_OF_40 = wilson_interval(2, 40)
_CI_12_OF_36 = wilson_interval(12, 36)


def _cell(level_index: int, **overrides) -> dict:
    """合成一格：形状同 judge_cells_from_events 的 11 键。缺省＝可比窗（40 包丢 2）。"""
    cell = {
        "level_index": level_index,
        "level_db": -15.0 + 5 * (level_index - 1),
        "per_mean": 0.2,
        "n_frames": 10,
        "n_judged": 10,
        "n_sent": 40,
        "n_lost": 2,
        "wilson95": list(_CI_2_OF_40),
        "ci_basis": "packets",
        "comparable": True,
        "incomparable_reason": None,
    }
    cell.update(overrides)
    return cell


def _ci_text(bounds: list) -> str:
    """区间格的期望文本：下限四位小数＋en dash＋上限四位小数。"""
    return f"{bounds[0]:.4f}{_EN_DASH}{bounds[1]:.4f}"


def _cells_of(line: str) -> list[str]:
    """对比表行 → 逐格 strip（不含首尾竖线、不含 '> '）。"""
    return [cell.strip() for cell in line.strip().lstrip("> ").strip().strip("|").split("|")]


# ------------------------------ cells 缺省：与增列前逐字相同 ------------------------------


@pytest.mark.parametrize("name", sorted(_PRE_CHANGE_GOLDEN))
def test_cells_default_is_byte_identical_to_pre_change(name):
    """cells 缺省（不传／显式 None）：输出与改前模块在同一夹具上的输出逐字相同。"""
    entries, golden = _PRE_CHANGE_GOLDEN[name]

    assert failure_section_body(entries) == golden
    assert failure_section_body(entries, None) == golden


def test_cells_default_keeps_error_contract():
    """形状错的拒绝口径不变：非 list／元素非 dict → ValueError（build_report 转缺项段）。"""
    with pytest.raises(ValueError, match="must be list"):
        failure_section_body({"a": 1})
    with pytest.raises(ValueError, match=r"entries\[0\] must be dict"):
        failure_section_body([1])
    # 给了 cells 也不改变拒绝口径。
    with pytest.raises(ValueError, match="must be list"):
        failure_section_body({"a": 1}, [])


def test_title_and_notes_are_shared_anchors():
    """标题与两条固定注是报告与验证器共用的锚，文案逐字钉住。"""
    assert FAILURE_SECTION_TITLE == "## 失效电平对比"
    assert NO_COMPARABLE_NOTE == "> 无可比档：整轮没有任何可比的判据窗（不判通过也不判失效）"
    assert NO_FAILURE_NOTE.startswith("无失效数据：result['failure_levels'] 为空")


# ------------------------------ cells 给了：对比表右起增六列 ------------------------------


def test_cells_add_six_columns_equal_to_cell_values():
    """三样式各一条条目、各有同号格：表头与分隔行右起增六列（列名与实测对照节逐字一致）；
    每行六格逐格等于格值——计数原样、PER 与区间端点按事件原值格式化到四位小数
    （wilson95 是列表；en dash 不是连字符）。"""
    cells = [
        _cell(1, level_db=-15.0, n_sent=40, n_lost=2, per_mean=0.2),
        _cell(
            2,
            level_db=-10.0,
            n_frames=10,
            n_judged=9,
            n_sent=36,
            n_lost=12,
            per_mean=0.30000000000000004,
            wilson95=list(_CI_12_OF_36),
        ),
        _cell(
            3,
            level_db=-5.0,
            n_frames=4,
            n_judged=4,
            n_sent=None,
            n_lost=None,
            per_mean=0.1111111111111111,
            wilson95=list(wilson_interval(0.1111111111111111 * 4, 4)),
            ci_basis="frames",
        ),
    ]

    lines = failure_section_body(_THREE_STYLES, cells)

    assert lines[:2] == [_NEW_HEADER, _NEW_SEPARATOR]
    assert [_cells_of(line)[:5] for line in lines[2:5]] == [
        ["tone", "-15.0 dB", "1", "-15.0 dB", "-15.0 dB"],
        ["pulse", "-10.0 dB", "1", "-10.0 dB", "-10.0 dB"],
        ["bln", "-5.0 dB", "1", "-5.0 dB", "-5.0 dB"],
    ]
    assert [_cells_of(line)[5:] for line in lines[2:5]] == [
        ["10/10", "40", "2", "0.2000", _ci_text(_CI_2_OF_40), "可比"],
        ["9/10", "36", "12", "0.3000", _ci_text(_CI_12_OF_36), "可比"],
        # 第三档的格 ci_basis=frames：区间格带「（帧级）」后缀——与实测对照节、卡片同一判据。
        [
            "4/4", "—", "—", "0.1111",
            _ci_text(wilson_interval(0.1111111111111111 * 4, 4)) + "（帧级）", "可比",
        ],
    ]
    # 既有五列与结论行不因增列改变：去掉每行右起六格、再跳过失效档判据窗表后，与缺省
    # 输出逐行相同。
    stripped = [line.rsplit(" | ", 6)[0] + " |" for line in lines[2:5]]
    conclusion_at = next(i for i, line in enumerate(lines) if line.startswith("> 结论："))
    # （缺省输出里对比表与结论行之间有一个空行。）
    assert [_OLD_HEADER, _OLD_SEPARATOR, *stripped, "", *lines[conclusion_at:]] == failure_section_body(
        _THREE_STYLES
    )
    assert _EN_DASH in lines[2] and "-" not in _cells_of(lines[2])[9]
    # 失效档判据窗表紧跟对比表（中间隔一个空行）：每个条目一行、六格与对比表同一格
    # （三样式各一条目）；表后再空一行才是结论行。
    assert lines[5] == ""
    assert lines[6:8] == [_FAILURE_CELL_TITLE, ">"]
    assert lines[8] == _FAILURE_CELL_HEADER
    assert lines[9] == "> | " + " | ".join(["---"] * 9) + " |"
    assert [_cells_of(line) for line in lines[10:13]] == [
        ["tone", "1", "-15.0 dB", *_cells_of(lines[2])[5:]],
        ["pulse", "2", "-10.0 dB", *_cells_of(lines[3])[5:]],
        ["bln", "3", "-5.0 dB", *_cells_of(lines[4])[5:]],
    ]
    assert lines[13] == "" and conclusion_at == 14


def test_incomparable_cell_prints_words_not_numbers():
    """不可比档（comparable 为 False）：前五格一律「不可比」不出数字（事件里计数在位也不出），
    是否可比格写「不可比（原因码）」；原因码缺只写「不可比」；原因码消毒（竖线转义、换行折叠）。"""
    cells = [
        _cell(1),
        _cell(2, comparable=False, incomparable_reason="insufficient_judged_frames"),
        _cell(3, comparable=False, incomparable_reason=None),
    ]

    lines = failure_section_body(_THREE_STYLES, cells)

    assert [_cells_of(line)[5:] for line in lines[2:5]] == [
        ["10/10", "40", "2", "0.2000", _ci_text(_CI_2_OF_40), "可比"],
        ["不可比"] * 5 + ["不可比（insufficient_judged_frames）"],
        ["不可比"] * 5 + ["不可比"],
    ]
    assert not any(cell.isdigit() for line in lines[3:5] for cell in _cells_of(line)[5:9])

    injected = failure_section_body(
        _THREE_STYLES,
        [
            _cell(1),
            _cell(2),
            _cell(3, comparable=False, incomparable_reason="a|b\nc"),
        ],
    )
    # 原因码里的换行没有多出一行：与原因码干净的同一输入行数相同，第三数据行照常收尾。
    clean = failure_section_body(
        _THREE_STYLES, [_cell(1), _cell(2), _cell(3, comparable=False, incomparable_reason="abc")]
    )
    assert len(injected) == len(clean) == 15
    assert injected[4].endswith("| 不可比（a\\|b / c） |")


@pytest.mark.parametrize(
    "name, tone_row, pulse_row",
    [
        # 同样式两条数值条目：聚合值（中位数）对应不到单一档——tone 行「—」。
        (
            "two-entries-same-style",
            _DASHES,
            ["10/10", "40", "2", "0.2000", "<CI>", "可比"],
        ),
        # 同样式一条数值、一条 unknown：表里有效条目数是 1，但该样式的条目不是一条——不猜。
        (
            "numeric-plus-unknown-same-style",
            _DASHES,
            ["10/10", "40", "2", "0.2000", "<CI>", "可比"],
        ),
        # 条目没有合格档序号（缺键／None／负／bool／float／str）——同号格在位也不取。
        ("no-step-key", ["10/10", "40", "2", "0.2000", "<CI>", "可比"], _DASHES),
        ("step-none", ["10/10", "40", "2", "0.2000", "<CI>", "可比"], _DASHES),
        ("step-negative", ["10/10", "40", "2", "0.2000", "<CI>", "可比"], _DASHES),
        ("step-bool", ["10/10", "40", "2", "0.2000", "<CI>", "可比"], _DASHES),
        ("step-float", ["10/10", "40", "2", "0.2000", "<CI>", "可比"], _DASHES),
        ("step-str", ["10/10", "40", "2", "0.2000", "<CI>", "可比"], _DASHES),
        # 没有同号格（档序号 9 没有格；档 1 的格在位不拿来顶）。
        ("no-same-level-cell", ["10/10", "40", "2", "0.2000", "<CI>", "可比"], _DASHES),
    ],
)
def test_no_matching_cell_prints_dashes(name, tone_row, pulse_row):
    """条目数不是 1／条目没有合格档序号（非负 int 才算）／没有同号格 → 该行六格全「—」；
    另一行照常按自己的格填（证明「—」不是因为没给格）。"""
    pulse = {"step": 2, "style": "pulse", "failure_level_db": -10.0}
    entries = [
        {"step": 1, "style": "tone", "failure_level_db": -15.0},
        pulse,
    ]
    if name == "two-entries-same-style":
        entries.append({"step": 3, "style": "tone", "failure_level_db": -13.0})
    elif name == "numeric-plus-unknown-same-style":
        entries.append({"step": 3, "style": "tone", "failure_level_db": "unknown"})
    elif name == "no-step-key":
        del pulse["step"]
    elif name in ("step-none", "step-negative", "step-bool", "step-float", "step-str"):
        pulse["step"] = {
            "step-none": None,
            "step-negative": -1,
            "step-bool": True,
            "step-float": 2.0,
            "step-str": "2",
        }[name]
    elif name == "no-same-level-cell":
        pulse["step"] = 9
    cells = [_cell(1), _cell(2)]

    lines = failure_section_body(entries, cells)

    # tone 中位数 -15.0／-14.0、pulse -10.0：tone 行在前。
    assert [_cells_of(line)[0] for line in lines[2:4]] == ["tone", "pulse"]
    expect = lambda row: [_ci_text(_CI_2_OF_40) if item == "<CI>" else item for item in row]  # noqa: E731
    assert _cells_of(lines[2])[5:] == expect(tone_row)
    assert _cells_of(lines[3])[5:] == expect(pulse_row)


def test_matching_is_by_step_not_position():
    """条目↔格只认档序号、不按位置：格乱序给、条目乱序给、对比表按中位数排序——每行仍取
    与自己那一条条目同号的格；同号格的 level_index 是 1.0／True 等不合格形态时不算同号。"""
    shuffled_cells = [
        _cell(3, n_sent=300, n_lost=30, per_mean=0.3),
        _cell(1, n_sent=100, n_lost=10, per_mean=0.1),
        _cell(2, n_sent=200, n_lost=20, per_mean=0.2),
    ]
    shuffled_entries = [_THREE_STYLES[2], _THREE_STYLES[0], _THREE_STYLES[1]]

    lines = failure_section_body(shuffled_entries, shuffled_cells)

    assert [_cells_of(line)[:1] + _cells_of(line)[6:7] for line in lines[2:5]] == [
        ["tone", "100"],
        ["pulse", "200"],
        ["bln", "300"],
    ]
    # 把档 2 的格换成 level_index=2.0（float）：与 step=2 不算同号 → 该行「—」。
    float_cell = dict(_cell(99), level_index=2.0)
    lines = failure_section_body(_THREE_STYLES, [_cell(1), float_cell, _cell(3)])
    assert _cells_of(lines[3])[5:] == _DASHES
    assert _cells_of(lines[2])[5:] == ["10/10", "40", "2", "0.2000", _ci_text(_CI_2_OF_40), "可比"]


def test_single_style_gets_failure_cell_table_not_comparison():
    """单样式（无跨样式对比）：不出对比表，但出失效档判据窗表——生产 run 的失效节几乎
    都是单样式，逐格数字要在这张表上才看得到（B103 批内合入时主会话口径）；每个失效
    条目一行、按档序号对格，没有同号格的条目六格全「—」；表后仍是结论行，可比格在位
    不追加无可比档行。"""
    entries = [
        {"step": 1, "style": "tone", "failure_level_db": -5.0},
        {"step": 2, "style": "tone", "failure_level_db": -3.0},
    ]

    lines = failure_section_body(entries, [_cell(1)])

    assert lines == [
        _FAILURE_CELL_TITLE,
        ">",
        _FAILURE_CELL_HEADER,
        "> | " + " | ".join(["---"] * 9) + " |",
        f"> | tone | 1 | -5.0 dB | 10/10 | 40 | 2 | 0.2000 | {_ci_text(_CI_2_OF_40)} | 可比 |",
        "> | tone | 2 | -3.0 dB | — | — | — | — | — | — |",
        "",
        *failure_section_body(entries),
    ]
    assert NO_COMPARABLE_NOTE not in lines
    # cells 缺省时不出这张表（单样式仍只有结论行）。
    assert all(not line.startswith("> |") for line in failure_section_body(entries))


def test_failure_cell_table_rows_follow_entries_by_step():
    """失效档判据窗表的行序与条目序相同、格只认档序号：条目乱序给、格乱序给，每行仍取与
    自己同号的格；档序号不合格（str）或没有同号格的条目六格全「—」；失效电平是数值时带
    dB，其余取值（如 'unknown'）原样。"""
    entries = [
        {"step": 2, "style": "pulse", "failure_level_db": -10.0},
        {"step": "1", "style": "noise", "failure_level_db": -15.0},
        {"step": 1, "style": "tone", "failure_level_db": "unknown"},
        {"step": 7, "style": "bln", "failure_level_db": -5.0},
    ]
    cells = [_cell(2, n_sent=200, n_lost=20, per_mean=0.2), _cell(1, n_sent=100, n_lost=10)]

    lines = failure_section_body(entries, cells)
    table_at = lines.index(_FAILURE_CELL_HEADER)

    assert [_cells_of(line) for line in lines[table_at + 2: table_at + 6]] == [
        ["pulse", "2", "-10.0 dB", "10/10", "200", "20", "0.2000", _ci_text(_CI_2_OF_40), "可比"],
        ["noise", "1", "-15.0 dB", *_DASHES],
        ["tone", "1", "unknown", "10/10", "100", "10", "0.2000", _ci_text(_CI_2_OF_40), "可比"],
        ["bln", "7", "-5.0 dB", *_DASHES],
    ]


def test_malformed_cell_values_print_dashes_without_raising():
    """格值照抄事件：畸形值（区间非二元列表／非有限数、PER 非数值、计数缺键）不猜不抛——
    该格如实写「—」。"""
    cells = [
        _cell(1, wilson95=[0.1], per_mean="x", n_sent=None),
        _cell(2, wilson95=[0.1, float("inf")], n_lost="7"),
        _cell(3, wilson95=None, per_mean=float("nan"), n_frames=None, comparable=1),
    ]

    lines = failure_section_body(_THREE_STYLES, cells)

    assert [_cells_of(line)[5:] for line in lines[2:5]] == [
        ["10/10", "—", "2", "—", "—", "可比"],
        ["10/10", "40", "7", "0.2000", "—", "可比"],
        ["—", "40", "2", "—", "—", "—"],
    ]


# ------------------------------ 无可比档（R174 移交项） ------------------------------


@pytest.mark.parametrize(
    "cells, expected",
    [
        ([_cell(1, comparable=False), _cell(2, comparable=False, incomparable_reason="x")], True),
        ([_cell(1, comparable=False), _cell(2, comparable=None)], True),
        ([_cell(1, comparable=None)], True),
        ([_cell(1, comparable=False), _cell(2)], False),
        ([_cell(1)], False),
        ([], False),
        (None, False),
    ],
    ids=["all-false", "false-and-none", "all-none", "has-one-true", "all-true", "empty", "none"],
)
def test_no_comparable_note_iff_cells_nonempty_and_none_comparable(cells, expected):
    """无可比档行：cells 非空且没有一格 comparable 为 True 才追加在节体末尾（结论行之后）；
    有一格可比、cells 为空（存量 run 没有判据窗事件）或缺省都不写。"""
    lines = failure_section_body(_THREE_STYLES, cells)

    assert (lines[-1] == NO_COMPARABLE_NOTE) is expected
    assert lines.count(NO_COMPARABLE_NOTE) == (1 if expected else 0)
    # 追加不动前面的行：去掉末行后与「同一 cells、全部可比」的输出仅差可比格文字（此处可比性相同）。
    if expected:
        assert lines[-2].startswith("> 结论：")


def test_no_entries_stays_single_note_without_table():
    """没有条目：仍是 NO_FAILURE_NOTE 单行、不出表；cells 给了也只多出无可比档那一句的判断。"""
    assert failure_section_body([], [_cell(1)]) == [NO_FAILURE_NOTE]
    assert failure_section_body([], []) == [NO_FAILURE_NOTE]
    assert failure_section_body([], [_cell(1, comparable=False)]) == [
        NO_FAILURE_NOTE,
        NO_COMPARABLE_NOTE,
    ]
    assert all(not line.startswith("> |") for line in failure_section_body([], [_cell(1, comparable=False)]))


# ------------------------------ 条目↔格对应助手（唯一一份对应逻辑） ------------------------------


def test_judge_cell_for_step_contract():
    """_judge_cell_for_step：档序号合格且恰有一格同号 → 该格对象本身；档序号不合格（None／
    负／bool／float／str）、cells 为 None、没有同号格、同号格多于一个（一对多不猜）→ None。"""
    first, second, third = _cell(1), _cell(2), _cell(3)
    cells = [first, second, third]

    assert _judge_cell_for_step(2, cells) is second
    assert _judge_cell_for_step(0, cells) is None
    assert _judge_cell_for_step(2, None) is None
    assert _judge_cell_for_step(2, []) is None
    for bad in (None, -1, True, False, 2.0, "2"):
        assert _judge_cell_for_step(bad, cells) is None
    # 同号格重复：不猜。
    assert _judge_cell_for_step(2, [second, dict(second)]) is None
    # 同号格的 level_index 不合格（bool／float）不算同号。
    assert _judge_cell_for_step(1, [{"level_index": True}]) is None
    assert _judge_cell_for_step(2, [{"level_index": 2.0}]) is None
    assert _judge_cell_for_step(2, ["not-a-dict"]) is None
