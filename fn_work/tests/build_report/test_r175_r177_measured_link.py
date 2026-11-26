"""build_report 实测链路质量对照节改造测试（R175、R177，另含 R200 移交项；演进轮⑭ B102 报告路）。

全部无硬件：合成 run 目录（kpi.csv／events.jsonl／scenario.yaml），judge_window 事件照
summarize_judge_window 的 14 键形状手工合成，经报告侧同一读回函数取数后直调
_measured_link_md；接线类用例经 build_report 出报告。覆盖：
- R175 逐档窗上界：末档后追加停机帧 → 末档样本数不含追加行、均值随之变化；无 stop 事件带
  window_end=file_end 字面；只有 protocol_stop 时来源写 protocol_stop；ladder_stop 优先、
  取第一条 ts 可解析的那条；停机后的行不进任何窗（含首档前基线窗）；非末档行逐字不变；
  无 power_step 沿既有不截断不标注；stop 不晚于末档 ts 的畸形形态末档空窗不抛；
- R177 新增六列：新 run 逐格照抄 judge_window 事件（不重算）；不可比档写「不可比」不出数字；
  存量 run 新增格「—」、区间带「（帧级）」且等于 wilson_interval(均值×n, n)；标签撞值／
  无标签／无同号格时不猜、走存量口径；表头不带百分号；sim-only 报告与改前逐字相同（金文本）；
- R200 移交项：stopped_early 三种（新 run／存量早停 run／没有协议结果）与畸形协议结果不抛。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import src.build_report.build_report as build_report_module
from src.build_report.build_report import (
    _measured_link_md,
    _read_events,
    _read_kpi_rows,
    build_report,
)
from src.shared.wilson_interval import wilson_interval

KPI_HEADER = "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note"
MONITOR_HEADER = "timestamp_ms,freq_mhz,power_db,confidence"
PNG_NAMES = (
    "curve_a_per_vs_level.png",
    "curve_b_throughput_vs_per.png",
    "curve_c_event_timeline.png",
)
_MEASURED_TITLE = "## 实测链路质量对照（实测 PER vs sim 模型 PER）"
_EN_DASH = "–"  # U+2013

#: 口径行的上界说明与阶梯口径行（逐字——全角标点）。
_LADDER_STOP_NOTE = "；末档窗上界＝ladder_stop（停机后的 kpi 行不计入）。"
_PROTOCOL_STOP_NOTE = "；末档窗上界＝protocol_stop（停机后的 kpi 行不计入）。"
_FILE_END_NOTE = "；window_end=file_end（无 ladder_stop／protocol_stop 事件，末档沿文件末）。"
_NOT_EARLY_LINE = "阶梯口径：判据触发后继续扫描到末档（未早停）"
_EARLY_LINE = "阶梯口径：判据触发即停（存量早停 run）"
_LADDER_LINE_PREFIX = "阶梯口径："

#: 表头：既有四列不动，右起增六列。列名不写带百分号的置信水平——溯源校验器把「数值＋%」
#: 抽成读数，存量 run 的数据文件里没有这个 token，会误报 mismatch。
_OLD_HEADER_CELLS = ["档位", "sim 模型 PER", "实测 PER 均值", "样本数"]
_NEW_HEADER_CELLS = [
    "可判帧数/帧数",
    "发包数",
    "丢包数",
    "判据窗 PER",
    "置信区间",
    "是否可比",
]
_DASHES = ["—"] * 6

SCENARIO_YAML = (
    "style: tone\nfs: 1000000.0\nfreq_hz: 2476000000.0\n"
    "signal_power_db: -20.0\nbackend: sim\n"
)

#: 两档功率阶梯的 power_step 事件（append_event 口径 ts 键）；第三档供三档用例追加。
_STEPS = [
    {"type": "power_step", "ts": 1000, "step": 1, "target_db": -15.0},
    {"type": "power_step", "ts": 2000, "step": 2, "target_db": -10.0},
]
_THIRD_STEP = {"type": "power_step", "ts": 3000, "step": 3, "target_db": -5.0}
#: 阶梯走完计划的 ladder_stop 事件（新 run 的阶梯口径行据此区分“走完计划”与“中途中止”）。
_LADDER_STOP_DONE = {"type": "ladder_stop", "ts": 4000, "reason": "truncated", "steps_executed": 2}

#: kpi 行：基线 1 帧（首档前）、首档窗 2 帧（均值 0.2）、末档窗 1 帧（0.5）。
_BASE_KPI = [
    "900,nrf24,nrf24,0.00,0.00,,2,",
    "1100,nrf24,nrf24,0.10,0.10,,2,",
    "1200,nrf24,nrf24,0.30,0.30,,3,",
    "2500,nrf24,nrf24,0.50,0.50,,4,",
]

#: 末档之后追加的 3 行停机帧（阶梯停机后仍在落盘的 kpi 行；并入末档则 4 行均值 0.8375）。
_STOPPED_FRAMES = [
    "2600,nrf24,nrf24,0.90,0.90,,4,",
    "2700,nrf24,nrf24,0.95,0.95,,4,",
    "2800,nrf24,nrf24,1.00,1.00,,4,",
]

#: 判据窗格的区间读数——取 shared wilson_interval 的真实产出（summarize_judge_window 落盘
#: 的就是它）：包级（Σ丢包／Σ发包）与帧级（等效命中数 per_mean×n_judged）各一。
_CI_2_OF_40 = wilson_interval(2, 40)
_CI_12_OF_36 = wilson_interval(12, 36)
_CI_FRAME_EQ_OF_4 = wilson_interval(0.1111111111111111 * 4, 4)


def _ci_text(bounds: list, suffix: str = "") -> str:
    """区间格的期望文本：下限四位小数＋en dash＋上限四位小数（端点取事件原值格式化）。"""
    return f"{bounds[0]:.4f}{_EN_DASH}{bounds[1]:.4f}{suffix}"


def _legacy_ci(mean: float, n: int) -> str:
    """存量口径区间格的期望文本：wilson_interval(均值×n, n)＋「（帧级）」后缀（shared 为 oracle）。"""
    return _ci_text(wilson_interval(mean * n, n), "（帧级）")


def _no_global_model(monkeypatch, tmp_path) -> None:
    """全局模型目录锚隔离（同 test_build_report._no_global_model——不碰真 fn_work/models）。"""
    global_models = tmp_path / "global-models"
    global_models.mkdir(exist_ok=True)
    monkeypatch.setattr(
        build_report_module,
        "resolve_models_dir",
        lambda repo_root=None: global_models,
    )


def _write_run(
    run_dir: Path,
    *,
    kpi_lines: list[str],
    events: list[dict],
    with_scenario: bool = True,
) -> None:
    """合成 run：写 kpi.csv／events.jsonl／（可选）scenario.yaml。"""
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "kpi.csv").write_text(
        KPI_HEADER + "\n" + "\n".join(kpi_lines) + "\n", encoding="utf-8"
    )
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    if with_scenario:
        (run_dir / "scenario.yaml").write_text(SCENARIO_YAML, encoding="utf-8")


def _measured(
    run_dir: Path,
    *,
    kpi_lines: list[str],
    events: list[dict],
    stopped_early: bool | None = None,
) -> str:
    """落盘合成 run，经报告侧同一读回函数取数后直调 _measured_link_md，返回实测节。"""
    _write_run(run_dir, kpi_lines=kpi_lines, events=events)
    kpi_rows = _read_kpi_rows(str(run_dir / "kpi.csv"))
    read_events = _read_events(str(run_dir / "events.jsonl"))
    return _measured_link_md(
        kpi_rows, read_events, str(run_dir), stopped_early=stopped_early
    )


def _caliber_line(section: str) -> str:
    """实测节的「口径：」行。"""
    return next(line for line in section.split("\n") if line.startswith("口径："))


def _table(section: str) -> tuple[list[str], list[list[str]]]:
    """实测节表格 → (表头格, 数据行格；逐格 strip，不含分隔行)。"""
    lines = section.split("\n")
    start = next(idx for idx, line in enumerate(lines) if line.startswith("| 档位 |"))
    assert set(lines[start + 1]) <= set("-| ")  # 紧随其后的分隔行
    rows = [line for line in lines[start + 2 :] if line.startswith("|")]

    def _cells(line: str) -> list[str]:
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    return _cells(lines[start]), [_cells(line) for line in rows]


def _judge_window(**overrides) -> dict:
    """合成一条带档序号的 judge_window 事件：形状同 summarize_judge_window 的 14 键，另带
    盖戳键 ts／wallclock（append_event 落盘形态）。缺省读数＝档序号 1 的可比窗（5 秒窗）。"""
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
        "wallclock": "2026-11-25T20:52:19.787",
    }
    event.update(overrides)
    return event


def _ladder_stop(ts, **overrides) -> dict:
    """合成 ladder_stop 事件（run_power_ladder 收尾落盘的形态）。"""
    event = {
        "type": "ladder_stop",
        "reason": "failure",
        "stopped_at": 1,
        "steps_executed": 2,
        "stop_status": "stopped",
        "ts": ts,
    }
    event.update(overrides)
    return event


def _protocol_stop(ts, **overrides) -> dict:
    """合成 protocol_stop 事件。"""
    event = {
        "type": "protocol_stop",
        "status": "failed",
        "stopped_at": 1,
        "steps_executed": 2,
        "ts": ts,
    }
    event.update(overrides)
    return event


def _write_sim_only_run(run_dir: Path) -> dict:
    """sim-only 满 run：仅 sim 源 kpi（含旧形状行 link=非 sim 名而 source=sim）、判据窗格与
    停止事件、失效条目、频点、三 PNG 齐备（曲线段走复用固定文本，不依赖本机字体）、
    协议结果在位——只差真串口 kpi 行。返回 result。"""
    run_dir.mkdir(parents=True)
    (run_dir / "kpi.csv").write_text(
        KPI_HEADER
        + "\n150,sim,sim,0.08,0.10,-62.5,0,\n350,sim,sim,0.29,0.30,-63.0,1,\n"
        "500,downlink,sim,0.40,0.41,-63.5,2,\n",
        encoding="utf-8",
    )
    events = [
        {"type": "power_step", "ts": 100, "step": 0, "target_db": -10.0},
        _judge_window(
            level_index=0,
            level_db=-10.0,
            tx_start_ts=100.5,
            tx_stop_ts=289.5,
            ts=290,
        ),
        {"type": "power_step", "ts": 300, "step": 1, "target_db": -5.0},
        {
            "type": "failure_level",
            "ts": 320,
            "step": 1,
            "style": "tone",
            "failure_level_db": -5.0,
            "freq_mhz": 2412.5,
        },
        _judge_window(
            level_index=1,
            level_db=-5.0,
            tx_start_ts=300.5,
            tx_stop_ts=489.5,
            ts=490,
        ),
        _ladder_stop(495),
        _protocol_stop(496),
    ]
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    (run_dir / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,2412.5,-62.5,0.90\n1100,5760.0,-58.0,0.85\n",
        encoding="utf-8",
    )
    plots = run_dir / "plots"
    plots.mkdir()
    for name in PNG_NAMES:
        (plots / name).write_bytes(b"\x89PNG\r\n\x1a\n")
    return {
        "run_id": "RUN-SIM-ONLY",
        "backend": "sim",
        "clock_ref": "monotonic",
        "failure_levels": [
            {
                "step": 1,
                "ts_ms": 320,
                "style": "tone",
                "failure_level_db": -5.0,
                "freq_mhz": 2412.5,
            }
        ],
        "scenario_result": {
            "status": "failed",
            "result": {
                "stopped_early": False,
                "stopped_at": 1,
                "steps_executed": 2,
                "status": "failed",
                "plan": {"steps": [{"step": 0}, {"step": 1}]},
            },
        },
    }


# ---------------------------------------------------------------------------
# R175：末档统计在阶梯停止处截断
# ---------------------------------------------------------------------------


def test_r175_last_window_excludes_rows_after_ladder_stop(tmp_path):
    """末档后追加 3 行停机帧：末档样本数不含追加行（n=1、均值 0.5000）；同一份数据去掉
    ladder_stop 则 4 行全入（n=4、0.8375）——追加行确在数据里，是被上界截掉的。口径行写
    ladder_stop 上界。"""
    kpi_lines = _BASE_KPI + _STOPPED_FRAMES
    cut = _measured(
        tmp_path / "cut",
        kpi_lines=kpi_lines,
        events=_STEPS + [_ladder_stop(2555)],
    )
    uncut = _measured(tmp_path / "uncut", kpi_lines=kpi_lines, events=_STEPS)

    _, cut_rows = _table(cut)
    _, uncut_rows = _table(uncut)
    assert cut_rows[-1][:4] == ["-10.0 dBm", "0.5050", "0.5000", "1"]
    assert uncut_rows[-1][:4] == ["-10.0 dBm", "0.5050", "0.8375", "4"]
    assert _caliber_line(cut).endswith(_LADDER_STOP_NOTE)
    assert "window_end" not in cut


def test_r175_row_at_stop_ts_is_excluded_half_open_window(tmp_path):
    """末档窗是半开区间 [ts_i, stop)：ts 恰等于 ladder_stop ts 的行不进末档。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=_BASE_KPI + ["2555,nrf24,nrf24,0.70,0.70,,4,"],
        events=_STEPS + [_ladder_stop(2555)],
    )
    _, rows = _table(section)
    assert rows[-1][:4] == ["-10.0 dBm", "0.5050", "0.5000", "1"]


def test_r175_no_stop_event_keeps_file_end_and_marks_it(tmp_path):
    """两者皆无（异常中断形态）：末档沿文件末不截断，口径行带 window_end=file_end 字面、
    不提上界。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=_BASE_KPI + _STOPPED_FRAMES,
        events=_STEPS,
    )
    caliber = _caliber_line(section)
    assert caliber.endswith(_FILE_END_NOTE)
    assert "末档窗上界" not in caliber
    _, rows = _table(section)
    assert rows[-1][:4] == ["-10.0 dBm", "0.5050", "0.8375", "4"]


def test_r175_protocol_stop_fallback_and_ladder_stop_precedence(tmp_path):
    """只有 protocol_stop → 来源写 protocol_stop、同样截断；两者都在 → 取 ladder_stop 的
    ts（哪怕 protocol_stop 更早、事件序里排在前）；ladder_stop 取第一条 ts 可解析的那条。"""
    kpi_lines = _BASE_KPI + _STOPPED_FRAMES
    proto_only = _measured(
        tmp_path / "proto",
        kpi_lines=kpi_lines,
        events=[_protocol_stop(2555)] + _STEPS,
    )
    caliber = _caliber_line(proto_only)
    assert caliber.endswith(_PROTOCOL_STOP_NOTE)
    assert "ladder_stop" not in caliber
    _, rows = _table(proto_only)
    assert rows[-1][:4] == ["-10.0 dBm", "0.5050", "0.5000", "1"]

    # 行 2590 夹在 protocol_stop(2555) 与 ladder_stop(2600) 之间：按 ladder_stop 它进末档。
    both = _measured(
        tmp_path / "both",
        kpi_lines=_BASE_KPI + ["2590,nrf24,nrf24,0.80,0.80,,4,"],
        events=[_protocol_stop(2555), _ladder_stop(2600)] + _STEPS,
    )
    assert _caliber_line(both).endswith(_LADDER_STOP_NOTE)
    _, rows = _table(both)
    assert rows[-1][:4] == ["-10.0 dBm", "0.5050", "0.6500", "2"]

    # 前三条 ladder_stop 的 ts 不可解析（非数字／缺键／非有限）——取第一条可解析的。
    first_parseable = _measured(
        tmp_path / "parseable",
        kpi_lines=kpi_lines,
        events=[
            _ladder_stop("not-a-number"),
            {"type": "ladder_stop", "reason": "failure"},
            _ladder_stop("inf"),
            _ladder_stop(2555),
        ]
        + _STEPS,
    )
    assert _caliber_line(first_parseable).endswith(_LADDER_STOP_NOTE)
    _, rows = _table(first_parseable)
    assert rows[-1][:4] == ["-10.0 dBm", "0.5050", "0.5000", "1"]

    # 全部不可解析 → 按没有 stop 事件处理（沿文件末＋标注）。
    none_parseable = _measured(
        tmp_path / "unparseable",
        kpi_lines=kpi_lines,
        events=[_ladder_stop("not-a-number"), {"type": "ladder_stop"}] + _STEPS,
    )
    assert _caliber_line(none_parseable).endswith(_FILE_END_NOTE)


def test_r175_rows_after_stop_never_enter_baseline_window(tmp_path):
    """畸形形态：ladder_stop(600) 早于末档 ts(1000)——夹在停机与首档之间的行（700）不进
    首档前基线窗（基线只含停机前的 500）；末档是空窗（「无样本」／0），不抛。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=[
            "500,nrf24,nrf24,0.00,0.00,,2,",
            "700,nrf24,nrf24,0.40,0.40,,3,",
            "1100,nrf24,nrf24,0.10,0.10,,2,",
        ],
        events=[
            {"type": "power_step", "ts": 1000, "step": 1, "target_db": -15.0},
            _ladder_stop(600),
        ],
    )
    _, rows = _table(section)
    assert len(rows) == 2
    assert rows[0][:4] == ["基线（首档前）", "—", "0.0000", "1"]
    assert rows[1][:4] == ["-15.0 dBm", "0.0851", "无样本", "0"]
    assert _caliber_line(section).endswith(_LADDER_STOP_NOTE)


def test_r175_stop_equal_to_last_step_ts_leaves_empty_window(tmp_path):
    """stop 恰等于末档 ts：末档空窗（半开区间上界闭合）；非末档行与基线行照常。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=_BASE_KPI,
        events=_STEPS + [_ladder_stop(2000)],
    )
    _, rows = _table(section)
    assert [row[:4] for row in rows] == [
        ["基线（首档前）", "—", "0.0000", "1"],
        ["-15.0 dBm", "0.0851", "0.2000", "2"],
        ["-10.0 dBm", "0.5050", "无样本", "0"],
    ]


def test_r175_non_last_rows_unchanged_by_truncation(tmp_path):
    """有无 ladder_stop 只改末档行与口径行：三档阶梯的基线行与非末档两行逐字相同。"""
    steps = _STEPS + [_THIRD_STEP]
    kpi_lines = _BASE_KPI + [
        "3500,nrf24,nrf24,0.60,0.60,,5,",
        "3600,nrf24,nrf24,0.70,0.70,,5,",
        "4100,nrf24,nrf24,0.90,0.90,,5,",
        "4200,nrf24,nrf24,1.00,1.00,,5,",
    ]
    with_stop = _measured(
        tmp_path / "with", kpi_lines=kpi_lines, events=steps + [_ladder_stop(4000)]
    )
    without_stop = _measured(
        tmp_path / "without", kpi_lines=kpi_lines, events=steps
    )
    header, with_rows = _table(with_stop)
    _, without_rows = _table(without_stop)
    assert header == _OLD_HEADER_CELLS + _NEW_HEADER_CELLS
    assert len(with_rows) == len(without_rows) == 4
    assert with_rows[:3] == without_rows[:3]  # 基线行＋非末档两行逐字不变
    assert with_rows[0] == ["基线（首档前）", "—", "0.0000", "1"] + _DASHES
    assert with_rows[1][:4] == ["-15.0 dBm", "0.0851", "0.2000", "2"]
    assert with_rows[2][:4] == ["-10.0 dBm", "0.5050", "0.5000", "1"]
    # 末档 [3000, 4000) 取前两帧；无 stop 则四帧全入。
    assert with_rows[3][0] == without_rows[3][0] == "-5.0 dBm"
    assert with_rows[3][1] == without_rows[3][1]
    assert with_rows[3][2:4] == ["0.6500", "2"]
    assert without_rows[3][2:4] == ["0.8000", "4"]

    def _strip(section: str) -> list[str]:
        """节内去掉口径行与末档行后的全部行。"""
        return [
            line
            for line in section.split("\n")
            if not line.startswith("口径：") and not line.startswith("| -5.0 dBm |")
        ]

    assert _strip(with_stop) == _strip(without_stop)


def test_r175_no_power_step_keeps_legacy_rows_untruncated(tmp_path):
    """没有 power_step 事件：沿既有——基线行与单条「无 power_step 档位事件」行都不截断
    （含 ladder_stop 之后的行）、口径行不追加上界说明，新增六格「—」。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=[
            "900,nrf24,nrf24,0.00,0.00,,2,",
            "1100,nrf24,nrf24,0.10,0.10,,2,",
            "1600,nrf24,nrf24,0.90,0.90,,4,",
            "1700,nrf24,nrf24,1.00,1.00,,4,",
        ],
        events=[_ladder_stop(1500), _protocol_stop(1501), _judge_window()],
    )
    _, rows = _table(section)
    legacy_cells = ["—", "0.5000", "4"]
    assert rows == [
        ["基线（首档前）"] + legacy_cells + _DASHES,
        ["—（无 power_step 档位事件）"] + legacy_cells + _DASHES,
    ]
    caliber = _caliber_line(section)
    assert "window_end" not in caliber and "末档窗上界" not in caliber


# ---------------------------------------------------------------------------
# R177：逐格新增六列
# ---------------------------------------------------------------------------

#: 三档 judge_window 格的读数（下标＝档序号-1）。第三格没有包级计数（区间走帧级口径）。
_CELL_OVERRIDES = [
    dict(
        level_index=1,
        level_db=-15.0,
        n_frames=10,
        n_judged=10,
        n_sent=40,
        n_lost=2,
        per_mean=0.2,
        wilson95=list(_CI_2_OF_40),
        ci_basis="packets",
    ),
    dict(
        level_index=2,
        level_db=-10.0,
        n_frames=10,
        n_judged=9,
        n_sent=36,
        n_lost=12,
        per_mean=0.30000000000000004,
        wilson95=list(_CI_12_OF_36),
        ci_basis="packets",
    ),
    dict(
        level_index=3,
        level_db=-5.0,
        n_frames=4,
        n_judged=4,
        n_sent=None,
        n_lost=None,
        per_mean=0.1111111111111111,
        wilson95=list(_CI_FRAME_EQ_OF_4),
        ci_basis="frames",
    ),
]


def test_r177_new_run_columns_copy_judge_window_cells(tmp_path):
    """带 judge_window 的 run：新增六格逐格等于事件值（计数原样、PER 与区间端点按事件
    原值格式化到四位小数）；基线窗事件（level_index 为 None）不进格；新 run 的区间格只在
    事件的 ci_basis 为 frames 时带「（帧级）」后缀（与卡片侧同一判据——批间门处置更正：
    此前钉的是“ci_basis 是 frames 的格也不带”，与 Ruling 和卡片侧相反）。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=_BASE_KPI + ["3500,nrf24,nrf24,0.60,0.60,,5,"],
        events=[_judge_window(level_index=None, level_db=None, n_frames=7)]
        + _STEPS
        + [_THIRD_STEP]
        + [_judge_window(**overrides) for overrides in _CELL_OVERRIDES],
    )
    header, rows = _table(section)
    assert header == _OLD_HEADER_CELLS + _NEW_HEADER_CELLS
    assert [row[4:] for row in rows[1:]] == [
        ["10/10", "40", "2", "0.2000", _ci_text(_CI_2_OF_40), "可比"],
        ["9/10", "36", "12", "0.3000", _ci_text(_CI_12_OF_36), "可比"],
        ["4/4", "—", "—", "0.1111", _ci_text(_CI_FRAME_EQ_OF_4) + "（帧级）", "可比"],
    ]
    assert rows[0] == ["基线（首档前）", "—", "0.0000", "1"] + _DASHES
    # 既有四列仍是 kpi 行口径（与事件口径的帧数不同源）。
    assert rows[1][:4] == ["-15.0 dBm", "0.0851", "0.2000", "2"]
    assert rows[2][:4] == ["-10.0 dBm", "0.5050", "0.5000", "1"]
    assert rows[3][0] == "-5.0 dBm" and rows[3][2:4] == ["0.6000", "1"]


def test_r177_cell_interval_is_copied_not_recomputed(tmp_path):
    """照抄不重算：事件里的区间与 per_mean 跟 kpi 行、跟事件自身计数都不自洽——报告照抄
    事件值。（夹具自检：事件区间与按 n_lost／n_sent 重算的值可区分。）"""
    bogus = [0.123456789012345, 0.234567890123456]
    assert _ci_text(bogus) != _ci_text(wilson_interval(2, 40))
    section = _measured(
        tmp_path / "run",
        kpi_lines=_BASE_KPI,
        events=_STEPS + [_judge_window(per_mean=0.777, wilson95=bogus)],
    )
    _, rows = _table(section)
    assert rows[1][:4] == ["-15.0 dBm", "0.0851", "0.2000", "2"]
    assert rows[1][4:] == ["10/10", "40", "2", "0.7770", "0.1235–0.2346", "可比"]


def test_r177_cell_stands_when_kpi_window_truncated_empty(tmp_path):
    """末档窗被 ladder_stop 截空（kpi 行无样本）而判据窗格在位：既有四列如实「无样本」，
    新增六格照抄格。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=_BASE_KPI,
        events=_STEPS + [_ladder_stop(2100), _judge_window(level_index=2)],
    )
    _, rows = _table(section)
    assert rows[-1][:4] == ["-10.0 dBm", "0.5050", "无样本", "0"]
    assert rows[-1][4:] == [
        "10/10",
        "40",
        "2",
        "0.2000",
        _ci_text(_CI_2_OF_40),
        "可比",
    ]


def test_r177_incomparable_cell_prints_words_not_numbers(tmp_path):
    """不可比档：新增各格一律「不可比」不出数字（事件里 n_sent／n_lost 等读数在位也
    不出）；是否可比格写「不可比（原因码）」，原因码缺只写「不可比」。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=_BASE_KPI + ["3500,nrf24,nrf24,0.60,0.60,,5,"],
        events=_STEPS
        + [_THIRD_STEP]
        + [
            _judge_window(level_index=1),
            _judge_window(
                level_index=2,
                n_judged=6,
                comparable=False,
                incomparable_reason="insufficient_judged_frames",
            ),
            _judge_window(level_index=3, comparable=False, incomparable_reason=None),
        ],
    )
    _, rows = _table(section)
    assert rows[1][4:] == ["10/10", "40", "2", "0.2000", _ci_text(_CI_2_OF_40), "可比"]
    assert rows[2][4:] == ["不可比"] * 5 + ["不可比（insufficient_judged_frames）"]
    assert rows[3][4:] == ["不可比"] * 5 + ["不可比"]
    # 新增各格里一个数字字符都没有；既有四列照常出数字（kpi 行口径）。
    assert not any(cell.isdigit() for row in rows[2:] for cell in row[4:8])
    assert rows[2][:4] == ["-10.0 dBm", "0.5050", "0.5000", "1"]
    assert rows[3][2:4] == ["0.6000", "1"]


def test_r177_incomparable_reason_is_sanitized(tmp_path):
    """原因码是事件里的动态文本：竖线转义、换行折叠——不破表格、不添伪行（同 B18 中#8/#9）。"""
    section = _measured(
        tmp_path / "run",
        kpi_lines=_BASE_KPI,
        events=_STEPS
        + [
            _judge_window(
                comparable=False, incomparable_reason="a|b\nc"
            )
        ],
    )
    assert "| 不可比（a\\|b / c） |" in section
    # 表头 1＋分隔 1＋数据行 3（基线行与两档）：原因码里的换行没有多出一行。
    assert sum(1 for line in section.split("\n") if line.startswith("|")) == 5


def test_r177_legacy_run_prints_dashes_and_frame_level_interval(tmp_path):
    """存量 run（无 judge_window）：新增格「—」（可判帧数/帧数因帧数无出处整格「—」）、
    判据窗 PER＝实测 PER 均值、区间＝wilson_interval(均值×n, n) 并后缀「（帧级）」。"""
    section = _measured(
        tmp_path / "run", kpi_lines=_BASE_KPI, events=_STEPS
    )
    header, rows = _table(section)
    assert header == _OLD_HEADER_CELLS + _NEW_HEADER_CELLS
    assert rows[0] == ["基线（首档前）", "—", "0.0000", "1"] + _DASHES
    assert rows[1] == [
        "-15.0 dBm",
        "0.0851",
        "0.2000",
        "2",
        "—",
        "—",
        "—",
        "0.2000",
        _legacy_ci(0.2, 2),
        "—",
    ]
    assert rows[2][4:] == ["—", "—", "—", "0.5000", _legacy_ci(0.5, 1), "—"]
    # en dash（U+2013），不是连字符/减号。
    assert _EN_DASH in rows[1][8] and "-" not in rows[1][8]


def test_r177_legacy_interval_endpoints_and_empty_window(tmp_path):
    """存量口径的帧级等效命中数：全 1 的窗上限恰 1.0000（等效命中数＝n）、全 0 的窗下限恰
    0.0000；空窗（n=0）区间留空、保留「（帧级）」后缀。"""
    all_ones_and_zero = _measured(
        tmp_path / "pinned",
        kpi_lines=[
            "1100,nrf24,nrf24,1.00,1.00,,2,",
            "1200,nrf24,nrf24,1.00,1.00,,2,",
            "2500,nrf24,nrf24,0.00,0.00,,4,",
        ],
        events=_STEPS,
    )
    _, rows = _table(all_ones_and_zero)
    assert [row[:4] for row in rows] == [
        ["-15.0 dBm", "0.0851", "1.0000", "2"],
        ["-10.0 dBm", "0.5050", "0.0000", "1"],
    ]  # 没有首档前的行 → 无基线行
    assert rows[0][8] == _legacy_ci(1.0, 2) and rows[0][8].endswith("–1.0000（帧级）")
    assert rows[1][8] == _legacy_ci(0.0, 1) and rows[1][8].startswith("0.0000–")

    empty_window = _measured(
        tmp_path / "empty",
        kpi_lines=_BASE_KPI,
        events=_STEPS + [_ladder_stop(2100)],
    )
    _, rows = _table(empty_window)
    assert rows[-1][:4] == ["-10.0 dBm", "0.5050", "无样本", "0"]
    assert rows[-1][4:] == ["—", "—", "—", "—", "—（帧级）", "—"]


def test_r177_step_label_must_match_exactly_one_cell(tmp_path):
    """档↔格按档序号：step 标签撞值（两个 power_step 都是 step=1）→ 两档都不对应格（不
    猜）走存量口径；power_step 无 int 标签同理；格的 level_index 没有同号档同理。"""
    legacy_first = ["—", "—", "—", "0.2000", _legacy_ci(0.2, 2), "—"]
    legacy_second = ["—", "—", "—", "0.5000", _legacy_ci(0.5, 1), "—"]
    cell_first = _judge_window(level_index=1)
    cell_second = _judge_window(level_index=2)

    # 标签撞值：level_index=1 的格在位，两个 step=1 的档都不取它。
    dup_steps = [
        {"type": "power_step", "ts": 1000, "step": 1, "target_db": -15.0},
        {"type": "power_step", "ts": 2000, "step": 1, "target_db": -10.0},
    ]
    _, rows = _table(
        _measured(
            tmp_path / "dup", kpi_lines=_BASE_KPI, events=dup_steps + [cell_first]
        )
    )
    assert [row[4:] for row in rows[1:]] == [legacy_first, legacy_second]

    # 无标签：power_step 缺 step／step 是非 int（"2"）→ 存量口径，哪怕同号格在位。
    unlabelled = [
        {"type": "power_step", "ts": 1000, "target_db": -15.0},
        {"type": "power_step", "ts": 2000, "step": "2", "target_db": -10.0},
    ]
    _, rows = _table(
        _measured(
            tmp_path / "unlabelled",
            kpi_lines=_BASE_KPI,
            events=unlabelled + [cell_first, cell_second],
        )
    )
    assert [row[4:] for row in rows[1:]] == [legacy_first, legacy_second]

    # 格的 level_index 没有同号档（7、8）：两档都走存量口径。
    _, rows = _table(
        _measured(
            tmp_path / "nomatch",
            kpi_lines=_BASE_KPI,
            events=_STEPS
            + [_judge_window(level_index=7), _judge_window(level_index=8)],
        )
    )
    assert [row[4:] for row in rows[1:]] == [legacy_first, legacy_second]

    # 逐档对应：只有档 1 有同号格——档 1 取格、档 2 走存量口径。
    _, rows = _table(
        _measured(
            tmp_path / "partial", kpi_lines=_BASE_KPI, events=_STEPS + [cell_first]
        )
    )
    assert rows[1][4:] == ["10/10", "40", "2", "0.2000", _ci_text(_CI_2_OF_40), "可比"]
    assert rows[2][4:] == legacy_second


# ---------------------------------------------------------------------------
# R177：sim-only 报告与改前逐字相同
# ---------------------------------------------------------------------------

#: 改前模块（提交 18c75f8 的 build_report.py）在 _write_sim_only_run 夹具上的 report.md 全文，
#: run 目录路径归一为 <RUN_DIR>。
_SIM_ONLY_GOLDEN = """# Run Report（RUN-SIM-ONLY）

## 运行概要

| 项 | 值 |
| --- | --- |
| 运行目录 | <RUN_DIR> |
| 运行标识 | RUN-SIM-ONLY |
| 后端 | sim |
| 时钟基准 | monotonic |
| kpi.csv | 存在，3 行 |
| events.jsonl | 存在，7 条 |
| monitor.csv | 存在，2 行 |

## 三元曲线

![图A：误包率–干扰电平](plots/curve_a_per_vs_level.png)
![图B：相对吞吐–误包率](plots/curve_b_throughput_vs_per.png)
![图C：事件时间线](plots/curve_c_event_timeline.png)
绘制口径：复用 plots/ 下已有三张 PNG（本次未重绘）

## 失效电平对比

> 结论：单样式数据——无跨样式对比；样式 tone 失效电平中位数 -5.0 dB（有效 1 条（按条目计））。

## 样式识别

未识别（无模型）——不阻塞主流程

## 频点图谱位

实有频点（monitor.csv 读回，2 个）：2412.5 MHz、5760.0 MHz
频点口径：一期频点按 2.4G/5.8G 实有频点如实标注（未提供 freq_plots 登记，按 monitor.csv 实测频点如实计位）
图谱位：实有 0/需 5
缺 5 个频点图（实有 0/需 5；登记 2 键中 2 键无图——缺失频点：2412.5、5760.0）

## 缺项汇总（result 与文件双源核对）

- models/style_classifier.json（样式识别模型不存在——识别段未识别）
- 频点图谱位（缺 5 个频点图（实有 0/需 5；登记 2 键中 2 键无图——缺失频点：2412.5、5760.0））

## 口径声明（脚注）

> 报告全局口径：测量环境为屏蔽盒环境，全部结论仅在该环境内成立。
> 受试对象仅限自建链路（自研发射/接收/馈线组合），不外推至其他受试设备。
> 定位为 GB 42590 方法学预研：全文结论为方法学预研性质，非标准符合性测试。
> 非 CISPR 意义上的测量：数据不可用于认证或符合性声明。
> 数字纪律：报告关键数字均可回溯至原始数据文件，不做无出处修饰。
> 报告中模拟部分均已标注

> 报告上下文：后端 = sim
> 报告上下文：时钟基准 = monotonic
> 报告上下文：运行标识 = RUN-SIM-ONLY
> 口径：误码指标以 PER（分组差错率）呈现，由 BER 换算得到，非直接测得的 BER。
"""


@pytest.mark.parametrize(
    "protocol",
    ["as-is", "legacy-early", "malformed", "not-a-dict", "absent"],
)
def test_r177_sim_only_report_is_byte_identical_to_pre_change(
    tmp_path, monkeypatch, protocol
):
    """sim-only 满 run（判据窗格、停止事件、协议结果都在位，只差真串口 kpi 行）：报告与改前
    逐字相同（金文本）；协议结果取任何形态都不改一字。_measured_link_md 返回 None，
    报告全文不含实测节与阶梯口径行。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run-sim"
    result = _write_sim_only_run(run_dir)
    if protocol == "legacy-early":
        result["scenario_result"] = {
            "status": "failed",
            "result": {"stopped_at": 4, "plan": {"steps": [{"step": 0}]}},
        }
    elif protocol == "malformed":
        result["scenario_result"]["result"]["stopped_early"] = "false"
    elif protocol == "not-a-dict":
        result["scenario_result"] = "failed"
    elif protocol == "absent":
        del result["scenario_result"]

    kpi_rows = _read_kpi_rows(str(run_dir / "kpi.csv"))
    events = _read_events(str(run_dir / "events.jsonl"))
    assert len(kpi_rows) == 3 and len(events) == 7  # 夹具自检：数据都在
    assert _measured_link_md(kpi_rows, events, str(run_dir), stopped_early=False) is None

    report_path = build_report(str(run_dir), result)
    report = Path(report_path).read_text(encoding="utf-8")
    assert report.replace(str(run_dir), "<RUN_DIR>") == _SIM_ONLY_GOLDEN
    assert _MEASURED_TITLE not in report
    assert _LADDER_LINE_PREFIX not in report


def test_r177_header_has_no_percent_and_traceability_stays_green(tmp_path, monkeypatch):
    """新增列表头写「置信区间」——报告全文没有带百分号的置信水平写法；带 judge_window
    （含不可比档）与 ladder_stop 的新 run 报告过 verify_report_traceability 全绿。

    B103 起实测对照节整节重生成比对：校验器的协议结果取自 run 目录的 result.json
    （主流程里它与传给 build_report 的是同一个对象），夹具因此把同一份
    scenario_result 也落盘——两边同源。"""
    from src.verify_report_traceability.verify_report_traceability import (
        verify_report_traceability,
    )

    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run-new"
    _write_run(
        run_dir,
        kpi_lines=_BASE_KPI + _STOPPED_FRAMES,
        events=_STEPS
        + [_ladder_stop(2555)]
        + [
            _judge_window(level_index=1),
            _judge_window(
                level_index=2,
                n_judged=6,
                comparable=False,
                incomparable_reason="insufficient_judged_frames",
            ),
        ],
    )
    scenario_result = {"status": "failed", "result": {"stopped_early": False}}
    (run_dir / "result.json").write_text(
        json.dumps({"scenario_result": scenario_result}, ensure_ascii=False),
        encoding="utf-8",
    )
    report_path = build_report(
        str(run_dir),
        {
            "run_id": "RUN-NEW",
            "backend": "sim",
            "failure_levels": [],
            "scenario_result": scenario_result,
        },
    )
    report = Path(report_path).read_text(encoding="utf-8")
    assert "%" not in report
    header, rows = _table(report[report.index(_MEASURED_TITLE) :])
    assert header == _OLD_HEADER_CELLS + _NEW_HEADER_CELLS
    assert [row[0] for row in rows] == ["基线（首档前）", "-15.0 dBm", "-10.0 dBm"]

    verdict = verify_report_traceability(report_path, str(run_dir))
    assert verdict["status"] == "ok", verdict["mismatches"]
    assert verdict["passed"] is True
    assert verdict["mismatches"] == []


# ---------------------------------------------------------------------------
# R200 移交项：阶梯口径行（stopped_early 的来路）
# ---------------------------------------------------------------------------

#: 真串口 run 的 result（协议结果按用例覆写）。
_REAL_RUN_RESULT = {"run_id": "RUN-NRF24", "backend": "sim", "failure_levels": []}

#: 「result 里不带 scenario_result 键」的哨兵。
_OMIT = object()

#: 协议结果信封的两种形态（result.json 的 scenario_result）。
_NOT_EARLY_RESULT = {
    "status": "failed",
    "result": {"stopped_early": False, "stopped_at": 1, "steps_executed": 2},
}
_LEGACY_EARLY_RESULT = {
    "status": "failed",
    "result": {  # R200 之前的存量 run：无 stopped_early 键，stopped_at 推定早停
        "stopped_at": 4,
        "steps_executed": 5,
        "plan": {"steps": [{"step": index} for index in range(6)]},
    },
}


def _report_with_protocol(
    tmp_path, monkeypatch, scenario_result: object, events: "list[dict] | None" = None
) -> str:
    """真串口存量形态 run（无 judge_window）出报告；scenario_result 取给定值
    （_OMIT＝不带该键）；events 缺省只有 power_step（无 stop），可显式给 ladder_stop。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    _write_run(run_dir, kpi_lines=_BASE_KPI, events=_STEPS if events is None else events)
    result = dict(_REAL_RUN_RESULT)
    if scenario_result is not _OMIT:
        result["scenario_result"] = scenario_result
    return Path(build_report(str(run_dir), result)).read_text(encoding="utf-8")


def test_r200_new_run_says_scan_continues_to_last_level(tmp_path, monkeypatch):
    """新 run（stopped_early=False、阶梯走完计划——带 ladder_stop 事件）：阶梯口径行写
    「判据触发后继续扫描到末档（未早停）」，紧随口径行；实测节在失效对比节之后、样式
    识别节之前。"""
    report = _report_with_protocol(
        tmp_path, monkeypatch, _NOT_EARLY_RESULT, events=_STEPS + [_LADDER_STOP_DONE]
    )
    lines = report.split("\n")
    assert _NOT_EARLY_LINE in lines and _EARLY_LINE not in report
    caliber_index = next(
        idx for idx, line in enumerate(lines) if line.startswith("口径：实测层=")
    )
    assert lines[caliber_index + 1] == _NOT_EARLY_LINE
    assert report.index("## 失效电平对比") < report.index(_MEASURED_TITLE) < report.index(
        "## 样式识别"
    )


@pytest.mark.parametrize(
    "stop_events",
    [[], [_LADDER_STOP_DONE], [{"type": "ladder_stop", "ts": 4000, "reason": "max_steps"}]],
    ids=["no-ladder-stop", "reason-truncated", "reason-max-steps"],
)
def test_r200_aborted_run_says_aborted_not_completed(tmp_path, stop_events):
    """阶梯中途中止的 run（新 run 的 stopped_early 恒 false，但阶梯段抛错中止、没有
    ladder_stop 事件）：阶梯口径行写“中途中止”，不写“继续扫描到末档”（B102 批间门
    处置：对抗审查 A10）；对照——带 ladder_stop 事件（走完计划，reason 是
    truncated／max_steps 等）的 run 仍写“继续扫描到末档”。"""
    run_dir = tmp_path / "run"
    _write_run(run_dir, kpi_lines=_BASE_KPI, events=_STEPS + stop_events)
    kpi_rows = _read_kpi_rows(str(run_dir / "kpi.csv"))
    events = _read_events(str(run_dir / "events.jsonl"))

    lines = _measured_link_md(kpi_rows, events, str(run_dir), stopped_early=False).split("\n")

    aborted = "阶梯口径：阶梯中途中止（已执行 2 档，未走完计划；未早停）"
    ladder_lines = [line for line in lines if line.startswith(_LADDER_LINE_PREFIX)]
    expected = [_NOT_EARLY_LINE] if stop_events else [aborted]
    assert ladder_lines == expected
    assert (aborted in lines) is (not stop_events)


def test_r200_legacy_early_stop_run_says_stopped_early(tmp_path, monkeypatch):
    """存量早停 run（无 stopped_early 键，stopped_at=4、计划 6 档——read_stopped_early 推定
    True）：阶梯口径行写「判据触发即停（存量早停 run）」。"""
    report = _report_with_protocol(tmp_path, monkeypatch, _LEGACY_EARLY_RESULT)
    assert _EARLY_LINE in report.split("\n") and _NOT_EARLY_LINE not in report


@pytest.mark.parametrize(
    "scenario_result",
    [
        _OMIT,  # result 不带 scenario_result 键
        None,
        "failed",
        [],  # scenario_result 非 dict
        {},  # 缺 result
        {"result": None},
        {"result": "failed"},
        {"result": [1, 2]},  # result 非 dict
    ],
    ids=[
        "absent",
        "none",
        "str",
        "list",
        "no-result",
        "result-none",
        "result-str",
        "result-list",
    ],
)
def test_r200_without_protocol_result_prints_no_ladder_line(
    tmp_path, monkeypatch, scenario_result
):
    """没有协议结果（缺键／非 dict／result 缺失或非 dict）：不出阶梯口径行，实测节照常。"""
    report = _report_with_protocol(tmp_path, monkeypatch, scenario_result)
    assert _MEASURED_TITLE in report
    assert _LADDER_LINE_PREFIX not in report


@pytest.mark.parametrize("bad_value", [1, 0, "false", "true", None], ids=repr)
def test_r200_malformed_stopped_early_does_not_raise(tmp_path, monkeypatch, bad_value):
    """畸形协议结果（stopped_early 键在位但不是 bool——read_stopped_early 抛 ValueError）：
    不抛、当没有协议结果处理（不出阶梯口径行），报告其余照常落盘。"""
    report = _report_with_protocol(
        tmp_path, monkeypatch, {"result": {"stopped_early": bad_value, "stopped_at": 1}}
    )
    assert _MEASURED_TITLE in report
    assert _LADDER_LINE_PREFIX not in report
    assert "| -15.0 dBm | 0.0851 | 0.2000 | 2 |" in report


def test_r200_measured_link_md_stopped_early_three_states(tmp_path):
    """直调 _measured_link_md：不传与显式 None 相同——不出阶梯口径行；False／True 各出
    对应的一行，位置相同（口径行的下一行）；去掉这一行后三份逐字相同。"""
    run_dir = tmp_path / "run"
    # 阶梯走完计划的 run（带 ladder_stop 事件）——False 那一支据此写“继续扫描到末档”。
    _write_run(run_dir, kpi_lines=_BASE_KPI, events=_STEPS + [_LADDER_STOP_DONE])
    kpi_rows = _read_kpi_rows(str(run_dir / "kpi.csv"))
    events = _read_events(str(run_dir / "events.jsonl"))

    def _lines(stopped_early: bool | None) -> list[str]:
        return _measured_link_md(
            kpi_rows, events, str(run_dir), stopped_early=stopped_early
        ).split("\n")

    def _ladder_lines(lines: list[str]) -> list[str]:
        return [line for line in lines if line.startswith(_LADDER_LINE_PREFIX)]

    def _without_ladder_line(lines: list[str]) -> list[str]:
        return [line for line in lines if not line.startswith(_LADDER_LINE_PREFIX)]

    omitted = _measured_link_md(kpi_rows, events, str(run_dir)).split("\n")
    assert _ladder_lines(omitted) == []
    assert _lines(None) == omitted
    not_early = _lines(False)
    early = _lines(True)
    assert _ladder_lines(not_early) == [_NOT_EARLY_LINE]
    assert _ladder_lines(early) == [_EARLY_LINE]
    assert _without_ladder_line(not_early) == _without_ladder_line(early) == omitted
    caliber_index = next(
        idx for idx, line in enumerate(not_early) if line.startswith("口径：")
    )
    assert not_early[caliber_index + 1] == _NOT_EARLY_LINE
    assert early[caliber_index + 1] == _EARLY_LINE
