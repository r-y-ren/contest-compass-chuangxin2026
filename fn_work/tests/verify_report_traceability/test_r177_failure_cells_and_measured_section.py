"""verify_report_traceability 的 R177 后半测试（失效节新增六格受整节比对保护＋实测对照节整节
重生成比对＋R174 无可比档注；演进轮⑭ B103）。

全部无硬件：合成真串口 run（kpi.csv／events.jsonl／scenario.yaml／monitor.csv／result.json），
judge_window 事件照 summarize_judge_window 的形状手工合成，先经 build_report 出报告、再做
篡改（读 report.md 改写后落回）后调 verify_report_traceability。覆盖：
- 新报告 passed；篡改失效表六格里任一数字（区间下限／上限、发包数、丢包数、可判帧数、判据窗 PER）→
  fail 且 mismatches 点名该行行号；把「—」改成数字、把「不可比」改成数字、改原因码 → fail；表头被改、
  多出或少掉一列 → fail；无可比档注被删／被伪造 → fail；
- 存量真串口 run（无 judge_window 事件）六格全「—」且 passed；sim-only 报告照常 passed、读数不变；
- 实测对照节：带真串口行的 run 报告 passed；篡改该节任一格（区间下限／上限、发包数、丢包数、
  可判帧数、判据窗 PER）→ fail 并点名行号；删掉该节 → fail；阶梯口径行与 result.json 的协议结果
  同源；标题伪装／重复节 → fail；该节的数字不回流普通回查；sim-only 报告不做这项比对。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import src.build_report.build_report as build_report_module
import src.verify_report_traceability.verify_report_traceability as verify_module
from src.build_report.build_report import build_report
from src.shared.judge_cells_from_events import judge_cells_from_events
from src.shared.wilson_interval import wilson_interval
from src.verify_report_traceability.verify_report_traceability import (
    _failure_entries_from_events,
    verify_report_traceability,
)

KPI_HEADER = "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note"
FAILURE_TITLE = "## 失效电平对比"
MEASURED_TITLE = "## 实测链路质量对照（实测 PER vs sim 模型 PER）"
NO_COMPARABLE_NOTE = "> 无可比档：整轮没有任何可比的判据窗（不判通过也不判失效）"
NOT_EARLY_LINE = "阶梯口径：判据触发后继续扫描到末档（未早停）"
EARLY_LINE = "阶梯口径：判据触发即停（存量早停 run）"
_EN_DASH = "–"  # U+2013

_STEPS = [
    {"type": "power_step", "ts": 1000, "step": 1, "target_db": -15.0},
    {"type": "power_step", "ts": 2000, "step": 2, "target_db": -10.0},
    {"type": "power_step", "ts": 3000, "step": 3, "target_db": -5.0},
]
_REAL_KPI = [
    "900,nrf24,nrf24,0.00,0.00,,2,",
    "1100,nrf24,nrf24,0.10,0.10,,2,",
    "1200,nrf24,nrf24,0.30,0.30,,3,",
    "2500,nrf24,nrf24,0.50,0.50,,4,",
    "3500,nrf24,nrf24,0.60,0.60,,5,",
]
_SIM_KPI = [
    "150,sim,sim,0.08,0.10,-62.5,0,",
    "350,sim,sim,0.29,0.30,-63.0,1,",
]
_FAILURES = [
    {"step": 1, "ts": 1500, "style": "tone", "failure_level_db": -15.0, "freq_mhz": 2412.5},
    {"step": 2, "ts": 2500, "style": "pulse", "failure_level_db": -10.0, "freq_mhz": 5760.0},
    {"step": 3, "ts": 3500, "style": "bln", "failure_level_db": -5.0, "freq_mhz": 2437.0},
]

#: 区间读数取 shared wilson_interval 的真实产出（summarize_judge_window 落盘的就是它）。
_CI_2_OF_40 = wilson_interval(2, 40)
_CI_FRAME = wilson_interval(0.1111111111111111 * 4, 4)
_LEVEL1_CI = f"{_CI_2_OF_40[0]:.4f}{_EN_DASH}{_CI_2_OF_40[1]:.4f}"

#: 失效表三行的六格期望文本（档 1 可比、档 2 不可比带原因码、档 3 可比无包级计数）。
_TONE_CELLS = ["10/10", "40", "2", "0.2000", _LEVEL1_CI, "可比"]
_PULSE_CELLS = ["不可比"] * 5 + ["不可比（insufficient_judged_frames）"]
# bln 档的格 ci_basis=frames：区间格带「（帧级）」后缀（与实测对照节、卡片同一判据）。
_BLN_CELLS = ["4/4", "—", "—", "0.1111", f"{_CI_FRAME[0]:.4f}{_EN_DASH}{_CI_FRAME[1]:.4f}（帧级）", "可比"]

#: 协议结果信封的两种形态（result.json 的 scenario_result）。
_NOT_EARLY = {"status": "failed", "result": {"stopped_early": False, "stopped_at": 1}}
_LEGACY_EARLY = {
    "status": "failed",
    "result": {"stopped_at": 4, "steps_executed": 5, "plan": {"steps": [{"step": 0}]}},
}


def _judge_window(**overrides) -> dict:
    """合成一条带档序号的 judge_window 事件（14 键形状＋盖戳键 ts）；缺省＝档 1 的可比窗。"""
    event = {
        "type": "judge_window",
        "level_index": 1,
        "level_db": -15.0,
        "n_frames": 10,
        "n_judged": 10,
        "n_sent": 40,
        "n_lost": 2,
        "per_mean": 0.2,
        "wilson95": list(_CI_2_OF_40),
        "ci_basis": "packets",
        "comparable": True,
        "incomparable_reason": None,
        "tx_start_ts": 1000.5,
        "tx_stop_ts": 4664.5,
        "exposed_frames": 10,
        "ts": 4665,
    }
    event.update(overrides)
    return event


def _level_events(
    *, none_comparable: bool = False, pulse_reason="insufficient_judged_frames"
) -> list[dict]:
    """三档 judge_window 事件：none_comparable=True 时三档全不可比；否则档 1、3 可比、档 2 不可比
    （原因码取 pulse_reason）。"""
    return [
        _judge_window(level_index=1, comparable=not none_comparable),
        _judge_window(
            level_index=2,
            level_db=-10.0,
            n_judged=6,
            comparable=False,
            incomparable_reason=pulse_reason,
        ),
        _judge_window(
            level_index=3,
            level_db=-5.0,
            n_frames=4,
            n_judged=4,
            n_sent=None,
            n_lost=None,
            per_mean=0.1111111111111111,
            wilson95=list(_CI_FRAME),
            ci_basis="frames",
            comparable=not none_comparable,
        ),
    ]


def _ladder_stop(ts) -> dict:
    return {
        "type": "ladder_stop",
        "reason": "completed",
        "stopped_at": None,
        "steps_executed": 3,
        "stop_status": "completed",
        "ts": ts,
    }


def _no_global_model(monkeypatch, tmp_path) -> None:
    """全局模型目录锚隔离（真 fn_work/models 不被触碰）。"""
    global_models = tmp_path / "global-models"
    global_models.mkdir(exist_ok=True)
    monkeypatch.setattr(
        build_report_module, "resolve_models_dir", lambda repo_root=None: global_models
    )


def _write_run(
    run_dir: Path,
    *,
    kpi_lines: list[str],
    events: list[dict],
    scenario_result: object = None,
    write_result_json: bool = True,
    failure_levels=None,
) -> Path:
    """合成 run 并出报告，返回 report.md 路径。scenario_result 给了就既传给 build_report 又
    落盘 result.json（主流程里两者是同一个对象）；write_result_json=False 只传内存。"""
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "kpi.csv").write_text(
        KPI_HEADER + "\n" + "\n".join(kpi_lines) + "\n", encoding="utf-8"
    )
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    (run_dir / "scenario.yaml").write_text(
        "style: tone\nfs: 1000000.0\nfreq_hz: 2476000000.0\n"
        "signal_power_db: -20.0\nbackend: sim\n",
        encoding="utf-8",
    )
    (run_dir / "monitor.csv").write_text(
        "timestamp_ms,freq_mhz,power_db,confidence\n1000,2412.5,-62.5,0.90\n", encoding="utf-8"
    )
    # 三 PNG 齐备：曲线段走复用的固定文本（不重绘——不依赖本机字体）。
    plots = run_dir / "plots"
    plots.mkdir(exist_ok=True)
    for name in (
        "curve_a_per_vs_level.png",
        "curve_b_throughput_vs_per.png",
        "curve_c_event_timeline.png",
    ):
        (plots / name).write_bytes(b"\x89PNG\r\n\x1a\n")
    result = {
        "run_id": "RUN-B103",
        "backend": "sim",
        "clock_ref": "monotonic",
        "failure_levels": [dict(entry) for entry in _FAILURES] if failure_levels is None else failure_levels,
    }
    if scenario_result is not None:
        result["scenario_result"] = scenario_result
    if write_result_json:
        payload = {"backend": "sim", "clock_ref": "monotonic"}
        if scenario_result is not None:
            payload["scenario_result"] = scenario_result
        (run_dir / "result.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
    return Path(build_report(str(run_dir), result))


def _new_real_run(run_dir: Path, **kwargs) -> Path:
    """新 run：真串口 kpi 行＋三样式失效条目＋三档 judge_window 格＋ladder_stop＋协议结果在位。"""
    return _write_run(
        run_dir,
        kpi_lines=_REAL_KPI,
        events=_STEPS
        + [{"type": "failure_level", **entry} for entry in _FAILURES]
        + _level_events(
            none_comparable=kwargs.pop("none_comparable", False),
            pulse_reason=kwargs.pop("pulse_reason", "insufficient_judged_frames"),
        )
        + [_ladder_stop(4000)],
        scenario_result=kwargs.pop("scenario_result", _NOT_EARLY),
        **kwargs,
    )


def _cells_of(line: str) -> list[str]:
    """表行 → 逐格 strip（去 '> ' 与首尾竖线；用于不含转义竖线的行）。"""
    return [cell.strip() for cell in line.strip().lstrip("> ").strip().strip("|").split("|")]


def _line_no(path: Path, prefix: str) -> int:
    """报告里以 prefix 开头（整行非空）的第一行的 1 起行号。"""
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1):
        if line.startswith(prefix):
            return number
    raise AssertionError(f"报告里找不到以 {prefix!r} 开头的行")


def _rewrite_line(path: Path, line_no: int, old: str, new: str) -> None:
    """把第 line_no 行里的 old（首次出现）换成 new 后写回；old 不在该行则断言失败（防假绿）。"""
    assert old != new
    lines = path.read_text(encoding="utf-8").split("\n")
    assert old in lines[line_no - 1], (line_no, lines[line_no - 1])
    lines[line_no - 1] = lines[line_no - 1].replace(old, new, 1)
    path.write_text("\n".join(lines), encoding="utf-8")


def _assert_fails_naming_line(verdict: dict, line_no: int) -> None:
    """passed=False、差异非空、且 mismatches 里有记录点名 line_no。"""
    assert verdict["passed"] is False
    assert verdict["mismatches"], "差异必须点名、不得静默"
    assert any(item["line_no"] == line_no for item in verdict["mismatches"]), (
        line_no,
        verdict["mismatches"],
    )


def _section_range(lines: list[str], title: str) -> tuple[int, int]:
    """标题行到下一条二级标题之前（半开；0 起下标）。"""
    start = lines.index(title)
    end = next(idx for idx in range(start + 1, len(lines)) if lines[idx].startswith("## "))
    return start, end


# ------------------------------ 失效节：新增六格受整节比对保护 ------------------------------


def test_new_real_serial_report_passes(tmp_path, monkeypatch):
    """带 judge_window 的真串口 run 新报告：失效表六格逐格等于事件值，溯源 passed。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    report = _new_real_run(run_dir)
    lines = report.read_text(encoding="utf-8").split("\n")

    assert _cells_of(lines[_line_no(report, "> | tone |") - 1])[5:] == _TONE_CELLS
    assert _cells_of(lines[_line_no(report, "> | pulse |") - 1])[5:] == _PULSE_CELLS
    assert _cells_of(lines[_line_no(report, "> | bln |") - 1])[5:] == _BLN_CELLS

    verdict = verify_report_traceability(str(report), str(run_dir))

    assert verdict["passed"] is True
    assert verdict["status"] == "ok"
    assert verdict["mismatches"] == []


@pytest.mark.parametrize(
    "name, old, new",
    [
        ("interval-lower", _LEVEL1_CI, f"{_CI_2_OF_40[0] + 0.001:.4f}{_EN_DASH}{_CI_2_OF_40[1]:.4f}"),
        ("interval-upper", _LEVEL1_CI, f"{_CI_2_OF_40[0]:.4f}{_EN_DASH}{_CI_2_OF_40[1] + 0.001:.4f}"),
        ("n-sent", "| 40 |", "| 41 |"),
        ("n-lost", "| 2 |", "| 3 |"),
        ("n-judged", "10/10", "9/10"),
        ("per", "| 0.2000 |", "| 0.2001 |"),
    ],
)
def test_failure_table_cell_tamper_fails_and_names_line(tmp_path, monkeypatch, name, old, new):
    """篡改失效表六格里任一数字（区间下限／上限、发包数、丢包数、可判帧数、判据窗 PER）→ fail
    且点名被改的那一行。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / name
    report = _new_real_run(run_dir)
    tone_line = _line_no(report, "> | tone |")

    _rewrite_line(report, tone_line, old, new)

    _assert_fails_naming_line(verify_report_traceability(str(report), str(run_dir)), tone_line)


@pytest.mark.parametrize(
    "name, prefix, old, new",
    [
        ("dash-to-number", "> | bln |", "| 4/4 | — | — |", "| 4/4 | 40 | — |"),
        ("word-to-number", "> | pulse |", "| 不可比 | 不可比 |", "| 9/10 | 36 |"),
        ("reason", "> | pulse |", "insufficient_judged_frames", "tx_aborted"),
        ("comparable-flag", "> | tone |", "| 可比 |", "| 不可比 |"),
    ],
)
def test_failure_table_dash_word_or_reason_replaced_fails(
    tmp_path, monkeypatch, name, prefix, old, new
):
    """把「—」改成数字、把「不可比」改成数字、改原因码、改是否可比 → fail 并点名该行。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / name
    report = _new_real_run(run_dir)
    row_line = _line_no(report, prefix)

    _rewrite_line(report, row_line, old, new)

    _assert_fails_naming_line(verify_report_traceability(str(report), str(run_dir)), row_line)


@pytest.mark.parametrize(
    "name, old, new",
    [
        ("percent-header", "置信区间", "95% 区间"),
        ("renamed-header", "发包数", "发送数"),
        ("extra-column", "是否可比 |", "是否可比 | 备注 |"),
        ("missing-column", "判据窗 PER | 置信区间 |", "判据窗 PER |"),
    ],
)
def test_failure_table_header_changed_fails(tmp_path, monkeypatch, name, old, new):
    """表头被改（「置信区间」改成带百分号的写法／列名改字）、多出一列、少掉一列 → fail 并点名表头行。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / name
    report = _new_real_run(run_dir)
    header_line = _line_no(report, "> | 样式 | 失效电平中位数 (dB) |")

    _rewrite_line(report, header_line, old, new)

    _assert_fails_naming_line(verify_report_traceability(str(report), str(run_dir)), header_line)


def test_no_comparable_note_passes_removed_fails_forged_fails(tmp_path, monkeypatch):
    """整轮没有可比的判据窗：报告写无可比档注、溯源 passed；这一行被删 → fail 并点名节尾；
    有可比的档却写上这一行（伪造结论）→ fail。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "none"
    report = _new_real_run(run_dir, none_comparable=True)
    lines = report.read_text(encoding="utf-8").split("\n")
    note_line = _line_no(report, NO_COMPARABLE_NOTE)
    assert lines[note_line - 2].startswith("> 结论：")
    assert verify_report_traceability(str(report), str(run_dir))["passed"] is True

    del lines[note_line - 1]
    report.write_text("\n".join(lines), encoding="utf-8")
    verdict = verify_report_traceability(str(report), str(run_dir))
    assert verdict["passed"] is False
    assert verdict["mismatches"][-1]["line_no"] == note_line - 1  # 期望多出的一行落在节尾之后

    forged_dir = tmp_path / "forged"
    forged = _new_real_run(forged_dir)
    forged_lines = forged.read_text(encoding="utf-8").split("\n")
    conclusion = next(i for i, line in enumerate(forged_lines) if line.startswith("> 结论："))
    forged_lines.insert(conclusion + 1, NO_COMPARABLE_NOTE)
    forged.write_text("\n".join(forged_lines), encoding="utf-8")
    forged_verdict = verify_report_traceability(str(forged), str(forged_dir))
    assert forged_verdict["passed"] is False
    assert any(item["line_no"] == conclusion + 2 for item in forged_verdict["mismatches"])


def test_legacy_real_serial_report_dashes_and_passed(tmp_path, monkeypatch):
    """存量真串口 run（无 judge_window 事件、result.json 无协议结果）：失效表六格全「—」、没有
    无可比档注，溯源 passed。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    report = _write_run(
        run_dir,
        kpi_lines=_REAL_KPI,
        events=_STEPS + [{"type": "failure_level", **entry} for entry in _FAILURES],
    )
    lines = report.read_text(encoding="utf-8").split("\n")

    for prefix in ("> | tone |", "> | pulse |", "> | bln |"):
        assert _cells_of(lines[_line_no(report, prefix) - 1])[5:] == ["—"] * 6
    assert NO_COMPARABLE_NOTE not in lines
    verdict = verify_report_traceability(str(report), str(run_dir))
    assert verdict["passed"] is True and verdict["mismatches"] == []

    # 存量报告里把「—」改成数字（回算出来的值）→ fail。
    tone_line = _line_no(report, "> | tone |")
    _rewrite_line(report, tone_line, "| — | — | — | — | — | — |", "| 10/10 | 40 | 2 | 0.2000 | x | 可比 |")
    _assert_fails_naming_line(verify_report_traceability(str(report), str(run_dir)), tone_line)


def test_sim_only_report_passes_with_unchanged_readings(tmp_path, monkeypatch):
    """sim-only 报告照常 passed：失效表不增列（哪怕 events 里有全不可比的 judge_window 格）、没有
    无可比档注、读数账不变（九个读数全部回查命中）。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    report = _write_run(
        run_dir,
        kpi_lines=_SIM_KPI,
        events=_STEPS
        + [{"type": "failure_level", **entry} for entry in _FAILURES]
        + _level_events(none_comparable=True)
        + [_ladder_stop(4000)],
        scenario_result=_NOT_EARLY,
    )
    lines = report.read_text(encoding="utf-8").split("\n")
    assert _cells_of(lines[_line_no(report, "> | 样式 |") - 1]) == [
        "样式", "失效电平中位数 (dB)", "有效条目数（按条目计）", "最小 (dB)", "最大 (dB)",
    ]
    assert NO_COMPARABLE_NOTE not in lines and MEASURED_TITLE not in lines

    verdict = verify_report_traceability(str(report), str(run_dir))

    assert verdict["passed"] is True and verdict["status"] == "ok"
    assert verdict["mismatches"] == []
    # 读数账：失效表 9（三行的中位数/最小/最大）＋结论 3（中位数、频点、频点的中位数）
    # ＋频点图谱位 1，全部回查命中。
    assert verdict["n_numbers"] == verdict["n_traced"] == 13


def test_failure_entries_from_events_attaches_nothing():
    """_failure_entries_from_events：只去掉 type 键，不附任何别的键——与 build_report 消费的
    result['failure_levels'] 同形（B103 批间门处置：此前给条目附的 judge_cell 是没有读取方的
    死键，已删；条目↔格的对应只在共享渲染器 _judge_cell_for_step 一处）。"""
    events = [{"type": "failure_level", **entry} for entry in _FAILURES] + [
        {"type": "power_step", "ts": 1, "step": 1}
    ]

    entries = _failure_entries_from_events(events)

    assert entries == [
        {key: value for key, value in item.items() if key != "type"}
        for item in events
        if item["type"] == "failure_level"
    ]
    assert all("judge_cell" not in entry and "type" not in entry for entry in entries)


#: 节外伪造「失效档判据窗」表用的表头与数据行（数字全部取自本 run 的数据文件——单靠数字回查拦不住）。
_FORGED_CELL_HEADER = (
    "样式 | 档序号 | 失效电平 (dB) | 可判帧数/帧数 | 发包数 | 丢包数 | 判据窗 PER | 置信区间 | 是否可比 |"
)
_FORGED_CELL_ROW = "tone | 1 | -15.0 dB | 10/10 | 40 | 2 | 0.2000 | 0.0505–0.4754 | 可比"


@pytest.mark.parametrize("prefix", ["> | ", "| "], ids=["quoted", "plain"])
@pytest.mark.parametrize("split_header", [False, True], ids=["one-line", "split-header"])
def test_forged_failure_cell_table_outside_section_fails(tmp_path, prefix, split_header):
    """B103 批间门·对抗 F-01：失效节之外伪造一张「失效档判据窗」表（表头与真表相同、数字取自本
    run 数据文件、档序号改掉）→ 结构 mismatch 点名表头行。引用块里的表、plain 表、表头拆到相邻
    两行都认（此前结构防伪只认跨样式对比表的表头，这一张不设防）。"""
    run_dir = tmp_path / "run"
    report = _write_run(
        run_dir,
        kpi_lines=_SIM_KPI,
        events=_STEPS + [{"type": "failure_level", **entry} for entry in _FAILURES],
        scenario_result=_NOT_EARLY,
    )
    assert verify_report_traceability(str(report), str(run_dir))["passed"] is True

    if split_header:
        header_lines = [
            prefix + "样式 | 档序号 |",
            prefix + "失效电平 (dB) | 可判帧数/帧数 | 发包数 | 丢包数 | 判据窗 PER | 置信区间 | 是否可比 |",
        ]
    else:
        header_lines = [prefix + _FORGED_CELL_HEADER]
    forged = [
        *header_lines,
        prefix + " | ".join(["---"] * 9) + " |",
        prefix + _FORGED_CELL_ROW,
    ]
    text = report.read_text(encoding="utf-8")
    report.write_text(
        text.rstrip("\n") + "\n\n## 其他\n\n" + "\n".join(forged) + "\n",
        encoding="utf-8",
    )
    # 原文 N 行之后依次是：空行、「## 其他」、空行、伪造的各行（表头在最后一条表头行上被点名；
    # 拆行表头的窗口判据还会点名其后的分隔行与数据行——与跨样式对比表的既有判据同口径）。
    block_first = len(text.rstrip("\n").split("\n")) + 4
    flagged_line_no = block_first + len(header_lines) - 1
    assert len(forged) >= 3

    verdict = verify_report_traceability(str(report), str(run_dir))

    assert verdict["passed"] is False
    structural = [item for item in verdict["mismatches"] if "结构可疑" in item["context"]]
    assert structural[0]["line_no"] == flagged_line_no
    assert structural[0]["context"] == "失效节外出现失效表表头/结论行（结构可疑：伪造表或搬移节）"
    # 拆行表头的窗口判据点名的是窗口末行（表头之后至多 3 行）——与跨样式对比表的既有判据
    # 同口径；点名不越过表头之前，也不隔很远。
    assert structural[-1]["line_no"] <= flagged_line_no + 3


def test_failure_cell_table_inside_section_still_passes(tmp_path):
    """对照：真表留在失效节里照常 passed（F-01 的结构判据不误伤节内的失效档判据窗表）。"""
    run_dir = tmp_path / "run"
    report = _new_real_run(run_dir)

    lines = report.read_text(encoding="utf-8").split("\n")

    assert "> | 样式 | 档序号 | 失效电平 (dB) | 可判帧数/帧数 | 发包数 | 丢包数 | 判据窗 PER | 置信区间 | 是否可比 |" in lines
    verdict = verify_report_traceability(str(report), str(run_dir))
    assert verdict["passed"] is True and verdict["mismatches"] == []


def test_verify_non_utf8_kpi_csv_raises_unicode_decode_error(tmp_path):
    """kpi.csv 不是 UTF-8：验证器不吞、不猜——抛 UnicodeDecodeError（ValueError 子类；B103 起验证器
    要读 kpi.csv 判真串口形态，改前不读这个文件）。调用方的兜底各有用例：run_demo
    test_demo_pipeline_traceability_mismatch_not_fatal、端点
    test_reverify_non_utf8_kpi_csv_keeps_six_key_unverifiable。"""
    run_dir = tmp_path / "run"
    report = _write_run(run_dir, kpi_lines=_SIM_KPI, events=[], failure_levels=[])
    assert verify_report_traceability(str(report), str(run_dir))["passed"] is True
    (run_dir / "kpi.csv").write_bytes(
        b"timestamp_ms,link,source,per\n150,sim,sim,\xff\xfe\n"
    )

    with pytest.raises(UnicodeDecodeError):
        verify_report_traceability(str(report), str(run_dir))


# ------------------------------ 实测对照节：整节重生成比对 ------------------------------


def test_measured_section_passes(tmp_path, monkeypatch):
    """带真串口行的 run 报告：实测对照节与重生成一致 → passed；新增六格等于事件值。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    report = _new_real_run(run_dir)
    lines = report.read_text(encoding="utf-8").split("\n")

    assert _cells_of(lines[_line_no(report, "| -15.0 dBm |") - 1])[4:] == _TONE_CELLS
    assert _line_no(report, NOT_EARLY_LINE) > _line_no(report, MEASURED_TITLE)

    verdict = verify_report_traceability(str(report), str(run_dir))

    assert verdict["passed"] is True and verdict["status"] == "ok"
    assert verdict["mismatches"] == []


@pytest.mark.parametrize(
    "name, old, new",
    [
        ("interval-lower", _LEVEL1_CI, f"{_CI_2_OF_40[0] + 0.001:.4f}{_EN_DASH}{_CI_2_OF_40[1]:.4f}"),
        ("interval-upper", _LEVEL1_CI, f"{_CI_2_OF_40[0]:.4f}{_EN_DASH}{_CI_2_OF_40[1] + 0.001:.4f}"),
        ("n-sent", "| 40 |", "| 41 |"),
        ("n-lost", "| 40 | 2 |", "| 40 | 3 |"),
        ("n-judged", "10/10", "9/10"),
        ("per", f"| 0.2000 | {_LEVEL1_CI} |", f"| 0.2001 | {_LEVEL1_CI} |"),
        ("legacy-sample-count", "| 0.2000 | 2 | 10/10 |", "| 0.2000 | 3 | 10/10 |"),
    ],
)
def test_measured_section_cell_tamper_fails_and_names_line(
    tmp_path, monkeypatch, name, old, new
):
    """篡改实测对照节任一格（区间下限／上限、发包数、丢包数、可判帧数、判据窗 PER，另有既有
    「样本数」列）→ fail 并点名该行行号。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / name
    report = _new_real_run(run_dir)
    row_line = _line_no(report, "| -15.0 dBm |")

    _rewrite_line(report, row_line, old, new)

    _assert_fails_naming_line(verify_report_traceability(str(report), str(run_dir)), row_line)


def test_measured_section_caliber_ladder_line_and_row_order_tamper_fails(
    tmp_path, monkeypatch
):
    """改实测节口径行文字、删掉阶梯口径行、把「—」格改成数字、两档行互换 → fail 并点名行号。"""
    _no_global_model(monkeypatch, tmp_path)

    def _tampered(name: str, mutate) -> tuple[Path, Path, int]:
        run_dir = tmp_path / name
        report = _new_real_run(run_dir)
        named = mutate(report)
        return run_dir, report, named

    def _caliber(report: Path) -> int:
        line = _line_no(report, "口径：实测层=")
        _rewrite_line(report, line, "两层分列呈现", "两层混同呈现")
        return line

    def _ladder(report: Path) -> int:
        lines = report.read_text(encoding="utf-8").split("\n")
        line = lines.index(NOT_EARLY_LINE) + 1
        del lines[line - 1]
        report.write_text("\n".join(lines), encoding="utf-8")
        return line

    def _baseline_dash(report: Path) -> int:
        line = _line_no(report, "| 基线（首档前） |")
        _rewrite_line(report, line, "| — | — | — | — | — | — |", "| 9/10 | 40 | 2 | 0.0000 | x | 可比 |")
        return line

    def _swap_rows(report: Path) -> int:
        lines = report.read_text(encoding="utf-8").split("\n")
        first = next(i for i, item in enumerate(lines) if item.startswith("| -15.0 dBm |"))
        second = next(i for i, item in enumerate(lines) if item.startswith("| -10.0 dBm |"))
        lines[first], lines[second] = lines[second], lines[first]
        report.write_text("\n".join(lines), encoding="utf-8")
        return first + 1

    for name, mutate in (
        ("caliber", _caliber),
        ("ladder", _ladder),
        ("baseline-dash", _baseline_dash),
        ("swap", _swap_rows),
    ):
        run_dir, report, named = _tampered(name, mutate)
        _assert_fails_naming_line(verify_report_traceability(str(report), str(run_dir)), named)


def test_measured_section_removed_fails(tmp_path, monkeypatch):
    """删掉实测对照节（标题到节尾整段）→ fail 并点名；只把标题改成别的名字（节文还在）→ 同样 fail。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "a"
    report = _new_real_run(run_dir)
    lines = report.read_text(encoding="utf-8").split("\n")
    start, end = _section_range(lines, MEASURED_TITLE)
    del lines[start:end]
    report.write_text("\n".join(lines), encoding="utf-8")
    verdict = verify_report_traceability(str(report), str(run_dir))
    assert verdict["passed"] is False
    assert any("缺少实测链路质量对照节" in item["context"] for item in verdict["mismatches"])

    run_dir = tmp_path / "b"
    report = _new_real_run(run_dir)
    lines = report.read_text(encoding="utf-8").split("\n")
    lines[_line_no(report, MEASURED_TITLE) - 1] = "## 实测链路质量对照（实测）"
    report.write_text("\n".join(lines), encoding="utf-8")
    verdict = verify_report_traceability(str(report), str(run_dir))
    assert verdict["passed"] is False
    assert any("缺少实测链路质量对照节" in item["context"] for item in verdict["mismatches"])


@pytest.mark.parametrize(
    "name, variant",
    [
        ("h3", "### 实测链路质量对照（实测 PER vs sim 模型 PER）"),
        ("quoted", "> ## 实测链路质量对照（实测 PER vs sim 模型 PER）"),
        ("suffixed", "## 实测链路质量对照（实测 PER vs sim 模型 PER）（修订）"),
    ],
)
def test_measured_section_disguised_title_fails(tmp_path, monkeypatch, name, variant):
    """实测节标题伪装（### 层级／引用块里的标题／后缀修订）：真节之外多出一个像标题的行 → fail
    并点名该行；把真节标题本身改成变体 → 缺节 fail。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "extra"
    report = _new_real_run(run_dir)
    lines = report.read_text(encoding="utf-8").split("\n")
    title = _line_no(report, MEASURED_TITLE)
    lines.insert(title, variant)
    report.write_text("\n".join(lines), encoding="utf-8")
    _assert_fails_naming_line(verify_report_traceability(str(report), str(run_dir)), title + 1)

    run_dir = tmp_path / "replaced"
    report = _new_real_run(run_dir)
    lines = report.read_text(encoding="utf-8").split("\n")
    lines[title - 1] = variant
    report.write_text("\n".join(lines), encoding="utf-8")
    verdict = verify_report_traceability(str(report), str(run_dir))
    assert verdict["passed"] is False
    assert any("缺少实测链路质量对照节" in item["context"] for item in verdict["mismatches"])


def test_measured_section_duplicate_fails(tmp_path, monkeypatch):
    """实测节整节重复一份（内容相同也不行）→ fail 并点名第二处标题。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    report = _new_real_run(run_dir)
    lines = report.read_text(encoding="utf-8").split("\n")
    start, end = _section_range(lines, MEASURED_TITLE)
    lines[start:start] = lines[start:end]
    report.write_text("\n".join(lines), encoding="utf-8")
    verdict = verify_report_traceability(str(report), str(run_dir))
    assert verdict["passed"] is False
    assert any(
        "重复实测链路质量对照节" in item["context"] and item["line_no"] == start + (end - start) + 1
        for item in verdict["mismatches"]
    )


def test_measured_section_ladder_line_follows_result_json(tmp_path, monkeypatch):
    """阶梯口径行与 result.json 的协议结果同源：报告与 result.json 一致 → passed（未早停／存量
    早停两种）；result.json 缺协议结果而报告有阶梯口径行 → fail 并点名该行；result.json 写的是
    早停而报告写未早停 → fail 并点名该行。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "not-early"
    report = _new_real_run(run_dir)
    assert verify_report_traceability(str(report), str(run_dir))["passed"] is True

    run_dir = tmp_path / "legacy-early"
    report = _new_real_run(run_dir, scenario_result=_LEGACY_EARLY)
    assert _line_no(report, EARLY_LINE) > 0
    assert verify_report_traceability(str(report), str(run_dir))["passed"] is True

    run_dir = tmp_path / "result-json-missing-protocol"
    report = _new_real_run(run_dir, write_result_json=False)
    (run_dir / "result.json").write_text('{"backend": "sim"}', encoding="utf-8")
    _assert_fails_naming_line(
        verify_report_traceability(str(report), str(run_dir)), _line_no(report, NOT_EARLY_LINE)
    )

    run_dir = tmp_path / "result-json-disagrees"
    report = _new_real_run(run_dir)
    payload = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    payload["scenario_result"] = _LEGACY_EARLY
    (run_dir / "result.json").write_text(json.dumps(payload), encoding="utf-8")
    _assert_fails_naming_line(
        verify_report_traceability(str(report), str(run_dir)), _line_no(report, NOT_EARLY_LINE)
    )


def test_measured_section_numbers_do_not_flow_to_ordinary_lookup(tmp_path, monkeypatch):
    """该节的数字不回流普通回查：节内出现既有下划线规则会判 unverifiable 的「数字_数字」
    形态（不可比原因码是事件里的动态文本）时，只由整节重生成比对负责——一致即 passed。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    report = _new_real_run(run_dir, pulse_reason="window_1_2_short")
    lines = report.read_text(encoding="utf-8").split("\n")
    assert any("window_1_2_short" in line for line in _section_range_slice(lines, MEASURED_TITLE))

    verdict = verify_report_traceability(str(report), str(run_dir))

    assert verdict["passed"] is True, verdict
    assert verdict["status"] == "ok"


def _section_range_slice(lines: list[str], title: str) -> list[str]:
    start, end = _section_range(lines, title)
    return lines[start:end]


def test_sim_only_report_skips_measured_section_check(tmp_path, monkeypatch):
    """sim-only run（无真串口行）不做实测节重生成比对——行为与此前相同：报告里被塞进一节
    伪造的实测对照表，仍只按普通回查处理（有出处的读数照常命中，没有出处的 mismatch）。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    report = _write_run(
        run_dir,
        kpi_lines=_SIM_KPI,
        events=_STEPS + [{"type": "failure_level", **entry} for entry in _FAILURES] + _level_events(),
        scenario_result=_NOT_EARLY,
    )
    lines = report.read_text(encoding="utf-8").split("\n")
    forged = [
        MEASURED_TITLE,
        "",
        f"口径：实测层=伪造 | -15.0 dBm | 0.0000 | 1 | 10/10 | 40 | 2 | 0.2000 | {_LEVEL1_CI} | 可比",
        "",
    ]
    lines[_line_no(report, "## 样式识别") - 1 : _line_no(report, "## 样式识别") - 1] = forged
    report.write_text("\n".join(lines), encoding="utf-8")
    # 档位读数 -15.0 dBm 在 events.jsonl 里有出处 → 普通回查命中、照常 passed。
    assert verify_report_traceability(str(report), str(run_dir))["passed"] is True

    lines[_line_no(report, MEASURED_TITLE) + 2] = forged[2].replace("-15.0 dBm", "-99.0 dBm")
    report.write_text("\n".join(lines), encoding="utf-8")
    verdict = verify_report_traceability(str(report), str(run_dir))
    assert verdict["passed"] is False
    assert any(item["value"] == -99.0 for item in verdict["mismatches"])


def test_measured_section_regenerate_failure_is_unverifiable(tmp_path, monkeypatch):
    """期望节重生成不了（数据文件读不了等）：不诬告为篡改——status='unverifiable'、passed=False，
    该节的数字也不回流普通回查。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    report = _new_real_run(run_dir)

    def _boom(*args, **kwargs):
        raise OSError("kpi.csv 读不了")

    monkeypatch.setattr(verify_module, "_measured_section", _boom)
    verdict = verify_report_traceability(str(report), str(run_dir))

    assert verdict["status"] == "unverifiable"
    assert verdict["passed"] is False
    assert verdict["mismatches"] == []


def test_result_json_unparseable_is_treated_as_no_protocol_result(tmp_path, monkeypatch):
    """result.json 不可解析／非 dict：按「没有协议结果」重生成（不抛）——报告带阶梯口径行则点名该行。"""
    _no_global_model(monkeypatch, tmp_path)
    for name, text in (("broken", "{not json"), ("list", "[1, 2]")):
        run_dir = tmp_path / name
        report = _new_real_run(run_dir)
        (run_dir / "result.json").write_text(text, encoding="utf-8")
        _assert_fails_naming_line(
            verify_report_traceability(str(report), str(run_dir)), _line_no(report, NOT_EARLY_LINE)
        )
