"""build_report 失效电平对比节逐格增列测试（R177 后半＋R174 无可比档＋实测对照节输入收口；演进轮⑭ B103）。

全部无硬件：合成 run 目录（kpi.csv／events.jsonl／scenario.yaml／monitor.csv），judge_window 事件照
summarize_judge_window 的形状手工合成，经 build_report 出报告后解析失效表。覆盖：
- 报告侧取格判别：run 的 kpi.csv 有真串口行（_has_real_serial_rows——与实测对照节同一个判别）才取
  judge_cells_from_events 的格；sim-only run 即使 events 里有 judge_window 事件也不取、表头仍五列；
- 带 judge_window 的真串口 run：失效表六格逐格等于事件值（不可比档写「不可比」不出数字）；
- sim-only 失效场景（跨样式对比表在位）报告与改前逐字相同（金文本＝改前代码树上的原文）；
- 无可比档：cells 非空且没有一格可比 → 失效节末尾多一行无可比档注；
- 实测对照节的输入经 _measured_section 收口（B102 移交项①）：build_report 写进报告的实测节与
  直调 _measured_section 逐字相同，三种协议结果形态各如其分，sim-only 返回 None。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import src.build_report.build_report as build_report_module
from src.build_report.build_report import (
    _has_real_serial_rows,
    _measured_link_md,
    _measured_section,
    _read_events,
    _read_kpi_rows,
    build_report,
)
from src.shared.judge_cells_from_events import judge_cells_from_events
from src.shared.render_failure_section import (
    FAILURE_SECTION_TITLE,
    NO_COMPARABLE_NOTE,
    failure_section_body,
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

_OLD_HEADER_CELLS = ["样式", "失效电平中位数 (dB)", "有效条目数（按条目计）", "最小 (dB)", "最大 (dB)"]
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

#: 三档功率阶梯的 power_step 事件（append_event 口径 ts 键）。
_STEPS = [
    {"type": "power_step", "ts": 1000, "step": 1, "target_db": -15.0},
    {"type": "power_step", "ts": 2000, "step": 2, "target_db": -10.0},
    {"type": "power_step", "ts": 3000, "step": 3, "target_db": -5.0},
]

#: 真串口 kpi 行：首档窗 2 帧、末两档窗各 1 帧。
_REAL_KPI = [
    "900,nrf24,nrf24,0.00,0.00,,2,",
    "1100,nrf24,nrf24,0.10,0.10,,2,",
    "1200,nrf24,nrf24,0.30,0.30,,3,",
    "2500,nrf24,nrf24,0.50,0.50,,4,",
    "3500,nrf24,nrf24,0.60,0.60,,5,",
]

#: sim-only kpi 行（含旧形状行 link=非 sim 名而 source=sim）。
_SIM_KPI = [
    "150,sim,sim,0.08,0.10,-62.5,0,",
    "350,sim,sim,0.29,0.30,-63.0,1,",
    "500,downlink,sim,0.40,0.41,-63.5,2,",
]

#: 三样式的失效条目（档 1／2／3 各一条）——result['failure_levels'] 与 events 同一批。
_FAILURES = [
    {"step": 1, "ts": 1500, "style": "tone", "failure_level_db": -15.0, "freq_mhz": 2412.5},
    {"step": 2, "ts": 2500, "style": "pulse", "failure_level_db": -10.0, "freq_mhz": 5760.0},
    {"step": 3, "ts": 3500, "style": "bln", "failure_level_db": -5.0, "freq_mhz": 2437.0},
]

_CI_2_OF_40 = wilson_interval(2, 40)


def _ci_text(bounds: list) -> str:
    """区间格的期望文本：下限四位小数＋en dash＋上限四位小数。"""
    return f"{bounds[0]:.4f}{_EN_DASH}{bounds[1]:.4f}"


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
    with_pngs: bool = True,
) -> None:
    """合成 run：kpi.csv／events.jsonl／scenario.yaml／monitor.csv，三 PNG 齐备（曲线段走固定文本）。"""
    run_dir.mkdir(parents=True)
    (run_dir / "kpi.csv").write_text(
        KPI_HEADER + "\n" + "\n".join(kpi_lines) + "\n", encoding="utf-8"
    )
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    (run_dir / "scenario.yaml").write_text(SCENARIO_YAML, encoding="utf-8")
    (run_dir / "monitor.csv").write_text(
        MONITOR_HEADER + "\n1000,2412.5,-62.5,0.90\n1100,5760.0,-58.0,0.85\n",
        encoding="utf-8",
    )
    if with_pngs:
        plots = run_dir / "plots"
        plots.mkdir()
        for name in PNG_NAMES:
            (plots / name).write_bytes(b"\x89PNG\r\n\x1a\n")


def _result(failure_levels=None, **extra) -> dict:
    return {
        "run_id": "RUN-B103",
        "backend": "sim",
        "clock_ref": "monotonic",
        "failure_levels": [dict(entry) for entry in _FAILURES] if failure_levels is None else failure_levels,
        **extra,
    }


def _failure_body(text: str) -> list[str]:
    """报告失效节正文（标题后到下一 ``## ``；去首尾空行）。"""
    lines = text.split("\n")
    start = lines.index(FAILURE_SECTION_TITLE)
    end = next(
        (idx for idx in range(start + 1, len(lines)) if lines[idx].startswith("## ")),
        len(lines),
    )
    body = lines[start + 1 : end]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    return body


def _table(body: list[str]) -> tuple[list[str], list[list[str]]]:
    """失效节正文里的对比表 → (表头格, 数据行格；不含 '> ' 与分隔行)。只取第一张表
    （其后还有失效档判据窗表，到第一条非表格行为止）。"""
    table_lines = [line[2:] if line.startswith("> ") else line for line in body]
    start = next(idx for idx, line in enumerate(table_lines) if line.startswith("| 样式 |"))
    assert set(table_lines[start + 1]) <= set("-| ")  # 紧随其后的分隔行
    rows = []
    for line in table_lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append(line)

    def _cells(line: str) -> list[str]:
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    return _cells(table_lines[start]), [_cells(line) for line in rows]


# ---------------------------------------------------------------------------
# 报告侧取格判别（与实测对照节同一个判别）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rows, expected",
    [
        (None, False),
        ([], False),
        ([{"link": "sim", "source": "sim"}], False),
        ([{"link": "downlink", "source": "sim"}], False),  # 旧形状行按 source 列归 sim
        ([{"link": "", "source": ""}], False),  # 没有 link/source 列的更老 kpi
        ([{"link": "nrf24", "source": "nrf24"}], True),
        ([{"link": "esp32", "source": "esp32"}], True),
        ([{"link": "NRF24", "source": "NRF24"}], True),
        ([{"link": "", "source": "nrf24"}], False),  # link 空不算真串口
        ([{"link": "sim", "source": "sim"}, {"link": "nrf24", "source": "nrf24"}], True),
    ],
    ids=repr,
)
def test_has_real_serial_rows(rows, expected):
    """_has_real_serial_rows：kpi 行里有一条是真串口源样本即为真；与 _measured_link_md 判
    「出不出实测对照节」同口径（同一批行上两者结论一致）。"""
    assert _has_real_serial_rows(rows) is expected
    # 同口径对拍：_read_kpi_rows 的行形状（恒带 timestamp_ms/per 键）上，实测对照节出不出与它一致。
    shaped = [dict(row, timestamp_ms=1.0, per=0.1) for row in (rows or [])]
    assert (_measured_link_md(shaped, [], "/nonexistent") is not None) is expected


# ---------------------------------------------------------------------------
# 带 judge_window 的真串口 run：失效表六格逐格等于事件值
# ---------------------------------------------------------------------------


def test_real_serial_failure_table_cells_equal_events(tmp_path, monkeypatch):
    """真串口＋三样式失效条目＋judge_window 格（档 1、2 同号格；档 3 不可比格）：失效表右起
    增六列，每行六格逐格等于事件值——计数原样、PER 与区间端点按事件原值格式化到四位小数；
    不可比档前五格写「不可比」不出数字、是否可比格带原因码；既有五列逐格不变。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    _write_run(
        run_dir,
        kpi_lines=_REAL_KPI,
        events=_STEPS
        + [{"type": "failure_level", **entry} for entry in _FAILURES]
        + [
            _judge_window(level_index=1),
            _judge_window(
                level_index=2,
                level_db=-10.0,
                n_frames=10,
                n_judged=6,
                n_sent=36,
                n_lost=12,
                per_mean=0.30000000000000004,
                wilson95=list(wilson_interval(12, 36)),
                comparable=False,
                incomparable_reason="insufficient_judged_frames",
            ),
            _judge_window(
                level_index=3,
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
        + [_ladder_stop(4000)],
    )

    text = Path(build_report(str(run_dir), _result())).read_text(encoding="utf-8")

    header, rows = _table(_failure_body(text))
    assert header == _OLD_HEADER_CELLS + _NEW_HEADER_CELLS
    assert [row[:5] for row in rows] == [
        ["tone", "-15.0 dB", "1", "-15.0 dB", "-15.0 dB"],
        ["pulse", "-10.0 dB", "1", "-10.0 dB", "-10.0 dB"],
        ["bln", "-5.0 dB", "1", "-5.0 dB", "-5.0 dB"],
    ]
    assert [row[5:] for row in rows] == [
        ["10/10", "40", "2", "0.2000", _ci_text(_CI_2_OF_40), "可比"],
        ["不可比"] * 5 + ["不可比（insufficient_judged_frames）"],
        # 第三档的格 ci_basis=frames：区间格带「（帧级）」后缀（与实测对照节同一判据）。
        [
            "4/4", "—", "—", "0.1111",
            _ci_text(wilson_interval(0.1111111111111111 * 4, 4)) + "（帧级）", "可比",
        ],
    ]
    # 失效档判据窗表（单样式 run 也出；这里三样式各一条目）：正文＝共享渲染器对同一批
    # 条目与格的输出，逐行相同。
    cells = judge_cells_from_events(
        _STEPS + [{"type": "failure_level", **entry} for entry in _FAILURES]
        + [
            _judge_window(level_index=1),
            _judge_window(
                level_index=2, level_db=-10.0, n_frames=10, n_judged=6, n_sent=36, n_lost=12,
                per_mean=0.30000000000000004, wilson95=list(wilson_interval(12, 36)),
                comparable=False, incomparable_reason="insufficient_judged_frames",
            ),
            _judge_window(
                level_index=3, level_db=-5.0, n_frames=4, n_judged=4, n_sent=None, n_lost=None,
                per_mean=0.1111111111111111,
                wilson95=list(wilson_interval(0.1111111111111111 * 4, 4)), ci_basis="frames",
            ),
        ]
        + [_ladder_stop(4000)]
    )["cells"]
    assert _failure_body(text) == failure_section_body(_FAILURES, cells)
    cell_table_at = _failure_body(text).index("> 失效档判据窗（逐格取自 judge_window 事件；没有该档事件的写“—”，不回算）：")
    assert _failure_body(text)[cell_table_at + 1 : cell_table_at + 7] == [
        ">",
        "> | 样式 | 档序号 | 失效电平 (dB) | 可判帧数/帧数 | 发包数 | 丢包数 | 判据窗 PER | 置信区间 | 是否可比 |",
        "> | " + " | ".join(["---"] * 9) + " |",
        "> | tone | 1 | -15.0 dB | 10/10 | 40 | 2 | 0.2000 | " + _ci_text(_CI_2_OF_40) + " | 可比 |",
        "> | pulse | 2 | -10.0 dB | 不可比 | 不可比 | 不可比 | 不可比 | 不可比 | 不可比（insufficient_judged_frames） |",
        "> | bln | 3 | -5.0 dB | 4/4 | — | — | 0.1111 | "
        + _ci_text(wilson_interval(0.1111111111111111 * 4, 4)) + "（帧级） | 可比 |",
    ]
    # 报告全文不带百分号的置信水平写法（「数值＋%」会被溯源校验器抽成读数）。
    assert "%" not in text
    assert NO_COMPARABLE_NOTE not in text


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().lstrip("> ").strip().strip("|").split("|")]


def test_failure_cell_table_and_measured_section_share_six_column_format(tmp_path, monkeypatch):
    """B103 批间门·三轴 M7：同一个 judge_window 格在失效档判据窗表与实测对照节上的六格逐字相同
    （可比档、不可比档、帧级口径档各一）——两处调的是 shared judge_columns 同一份实现；格里的畸形
    计数（字符串／bool）两处都写「—」，不把 Python 字面量写进报告（对抗 F-03）。"""
    _no_global_model(monkeypatch, tmp_path)
    judge_events = [
        _judge_window(level_index=1),
        _judge_window(
            level_index=2,
            level_db=-10.0,
            n_judged=6,
            comparable=False,
            incomparable_reason="insufficient_judged_frames",
        ),
        _judge_window(
            level_index=3,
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

    def _six_columns(run_dir: Path) -> tuple[list[list[str]], list[list[str]]]:
        _write_run(
            run_dir,
            kpi_lines=_REAL_KPI,
            events=_STEPS
            + [{"type": "failure_level", **entry} for entry in _FAILURES]
            + judge_events
            + [_ladder_stop(4000)],
        )
        text = Path(build_report(str(run_dir), _result())).read_text(encoding="utf-8")
        lines = text.split("\n")
        body = _failure_body(text)
        header_at = body.index(
            "> | 样式 | 档序号 | 失效电平 (dB) | 可判帧数/帧数 | 发包数 | 丢包数 | 判据窗 PER | 置信区间 | 是否可比 |"
        )
        failure_rows = [_cells(line) for line in body[header_at + 2 : header_at + 5]]
        measured_at = lines.index(_MEASURED_TITLE)
        measured_rows = [
            _cells(line)
            for line in lines[measured_at:]
            if line.startswith("| ") and line.split("|")[1].strip().endswith("dBm")
        ]
        return [row[3:] for row in failure_rows], [row[4:] for row in measured_rows]

    failure_six, measured_six = _six_columns(tmp_path / "run")

    assert failure_six == measured_six == [
        ["10/10", "40", "2", "0.2000", _ci_text(_CI_2_OF_40), "可比"],
        ["不可比"] * 5 + ["不可比（insufficient_judged_frames）"],
        [
            "4/4", "—", "—", "0.1111",
            _ci_text(wilson_interval(0.1111111111111111 * 4, 4)) + "（帧级）", "可比",
        ],
    ]

    # 畸形计数：格的 n_sent 是字符串、n_lost 是 bool——两处都写「—」。
    judge_events[0] = _judge_window(level_index=1, n_sent="abc", n_lost=True)
    failure_six, measured_six = _six_columns(tmp_path / "malformed")

    assert failure_six == measured_six
    assert failure_six[0] == ["10/10", "—", "—", "0.2000", _ci_text(_CI_2_OF_40), "可比"]


def test_real_serial_run_without_cells_prints_dashes(tmp_path, monkeypatch):
    """真串口形态但条目对应不到格（档序号没有同号格、格只有别的档）：表头仍增六列、六格全「—」；
    只有一行真串口 kpi 也算真串口形态。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    _write_run(
        run_dir,
        kpi_lines=_SIM_KPI + _REAL_KPI[:1],
        events=_STEPS
        + [{"type": "failure_level", **entry} for entry in _FAILURES]
        + [_judge_window(level_index=7), _judge_window(level_index=8)],
    )

    text = Path(build_report(str(run_dir), _result())).read_text(encoding="utf-8")

    header, rows = _table(_failure_body(text))
    assert header == _OLD_HEADER_CELLS + _NEW_HEADER_CELLS
    assert [row[5:] for row in rows] == [_DASHES] * 3
    assert NO_COMPARABLE_NOTE not in text


def test_real_serial_run_without_events_file_prints_dashes(tmp_path, monkeypatch):
    """真串口形态而 events.jsonl 不存在：格为空列表——表头增六列、六格全「—」，不抛。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    _write_run(run_dir, kpi_lines=_REAL_KPI, events=[])
    (run_dir / "events.jsonl").unlink()

    text = Path(build_report(str(run_dir), _result())).read_text(encoding="utf-8")

    header, rows = _table(_failure_body(text))
    assert header == _OLD_HEADER_CELLS + _NEW_HEADER_CELLS
    assert [row[5:] for row in rows] == [_DASHES] * 3


# ---------------------------------------------------------------------------
# sim-only：报告逐字不变
# ---------------------------------------------------------------------------

#: 改前代码树（提交 9ecf57d 的 build_report.py 与 shared 渲染器）在「sim-only＋跨样式失效」夹具上的
#: report.md 全文（run 目录归一为 <RUN_DIR>）。夹具＝tests/build_report/test_build_report.py 的
#: _write_full_run（两窗 sim kpi、两档 power_step、两条失效条目）＋三 PNG 齐备。
_SIM_ONLY_TABLE_GOLDEN = """# Run Report（RUN-07）

## 运行概要

| 项 | 值 |
| --- | --- |
| 运行目录 | <RUN_DIR> |
| 运行标识 | RUN-07 |
| 后端 | sim |
| 时钟基准 | monotonic |
| kpi.csv | 存在，2 行 |
| events.jsonl | 存在，4 条 |
| monitor.csv | 存在，2 行 |

## 三元曲线

![图A：误包率–干扰电平](plots/curve_a_per_vs_level.png)
![图B：相对吞吐–误包率](plots/curve_b_throughput_vs_per.png)
![图C：事件时间线](plots/curve_c_event_timeline.png)
绘制口径：复用 plots/ 下已有三张 PNG（本次未重绘）

## 失效电平对比

> | 样式 | 失效电平中位数 (dB) | 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |
> | --- | --- | --- | --- | --- |
> | tone | -5.0 dB | 1 | -5.0 dB | -5.0 dB |
> | pulse | -3.0 dB | 1 | -3.0 dB | -3.0 dB |

> 结论：跨样式对比（按失效电平中位数升序）：最薄弱样式为 tone（失效电平中位数 -5.0 dB）；最薄弱频点为 2412.5 MHz（失效电平中位数 -5.0 dB）。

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
> 报告上下文：运行标识 = RUN-07
> 口径：误码指标以 PER（分组差错率）呈现，由 BER 换算得到，非直接测得的 BER。
"""


def test_sim_only_failure_report_is_byte_identical_to_pre_change(tmp_path, monkeypatch):
    """sim-only 失效场景（跨样式对比表在位）：报告全文与改前逐字相同——对比表仍五列、没有
    无可比档行、没有实测对照节。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    _write_run(
        run_dir,
        kpi_lines=["150,downlink,sim,0.08,0.10,-62.5,0,", "350,downlink,sim,0.29,0.30,-63.0,1,"],
        events=[
            {"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0},
            {"type": "power_step", "ts_ms": 300, "step": 1, "target_db": -5.0},
            {
                "type": "failure_level", "ts_ms": 320, "step": 1, "style": "tone",
                "failure_level_db": -5.0, "freq_mhz": 2412.5,
            },
            {
                "type": "failure_level", "ts_ms": 340, "step": 0, "style": "pulse",
                "failure_level_db": -3.0, "freq_mhz": 5760.0,
            },
        ],
    )
    (run_dir / "scenario.yaml").unlink()
    result = {
        "run_id": "RUN-07",
        "backend": "sim",
        "clock_ref": "monotonic",
        "failure_levels": [
            {"step": 1, "ts_ms": 320, "style": "tone", "failure_level_db": -5.0, "freq_mhz": 2412.5},
            {"step": 0, "ts_ms": 340, "style": "pulse", "failure_level_db": -3.0, "freq_mhz": 5760.0},
        ],
    }

    report = Path(build_report(str(run_dir), result)).read_text(encoding="utf-8")

    assert report.replace(str(run_dir), "<RUN_DIR>") == _SIM_ONLY_TABLE_GOLDEN


def test_sim_only_run_with_judge_window_events_keeps_five_column_table(tmp_path, monkeypatch):
    """sim-only run 即使 events 里有 judge_window 格（含全不可比格）、kpi 没有真串口行：
    不取格——对比表仍五列、没有无可比档行（取格只认 kpi 行形态）。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    _write_run(
        run_dir,
        kpi_lines=_SIM_KPI,
        events=_STEPS
        + [{"type": "failure_level", **entry} for entry in _FAILURES]
        + [
            _judge_window(level_index=1, comparable=False, incomparable_reason="x"),
            _judge_window(level_index=2, comparable=False),
            _judge_window(level_index=3, comparable=False),
        ]
        + [_ladder_stop(4000)],
    )

    text = Path(build_report(str(run_dir), _result())).read_text(encoding="utf-8")

    header, rows = _table(_failure_body(text))
    assert header == _OLD_HEADER_CELLS
    assert all(len(row) == 5 for row in rows)
    assert NO_COMPARABLE_NOTE not in text
    assert _failure_body(text) == failure_section_body(_FAILURES)


# ---------------------------------------------------------------------------
# 无可比档（R174 移交项）：真串口形态才判
# ---------------------------------------------------------------------------


def test_no_comparable_levels_note_in_real_serial_report(tmp_path, monkeypatch):
    """真串口 run、各档都没有可比的判据窗：失效节末尾多一行无可比档注（有对比表与只有结论行
    两种形态都在节体末尾）。"""
    _no_global_model(monkeypatch, tmp_path)
    cells_events = [
        _judge_window(level_index=1, comparable=False, incomparable_reason="insufficient_judged_frames"),
        _judge_window(level_index=2, comparable=False),
        _judge_window(level_index=3, comparable=False),
        _judge_window(level_index=None, level_db=None, n_frames=7),  # 基线窗不进格
        _ladder_stop(4000),
    ]
    run_dir = tmp_path / "multi"
    _write_run(
        run_dir,
        kpi_lines=_REAL_KPI,
        events=_STEPS + [{"type": "failure_level", **entry} for entry in _FAILURES] + cells_events,
    )
    body = _failure_body(Path(build_report(str(run_dir), _result())).read_text(encoding="utf-8"))
    assert body[-1] == NO_COMPARABLE_NOTE
    assert body.count(NO_COMPARABLE_NOTE) == 1
    # 追加不动前面的行：无可比档注之前的部分＝同一批格经共享渲染器的输出。
    cells = judge_cells_from_events(_STEPS + [{"type": "failure_level", **e} for e in _FAILURES] + cells_events)["cells"]
    rendered = failure_section_body(_FAILURES, cells)
    assert body[:-1] == rendered[:-1] and rendered[-1] == NO_COMPARABLE_NOTE
    assert NO_COMPARABLE_NOTE not in failure_section_body(_FAILURES)  # 缺省（不取格）不写

    run_dir = tmp_path / "single"
    _write_run(
        run_dir,
        kpi_lines=_REAL_KPI,
        events=_STEPS + [{"type": "failure_level", **_FAILURES[0]}] + cells_events,
    )
    body = _failure_body(
        Path(build_report(str(run_dir), _result(failure_levels=[_FAILURES[0]]))).read_text(encoding="utf-8")
    )
    # 单样式：没有对比表，但出失效档判据窗表（一行）；其后是结论行与无可比档注。
    assert body[-1] == NO_COMPARABLE_NOTE
    assert body[-2].startswith("> 结论：单样式数据")
    assert body[0].startswith("> 失效档判据窗（")
    single_cells = judge_cells_from_events(
        _STEPS + [{"type": "failure_level", **_FAILURES[0]}] + cells_events
    )["cells"]
    assert body[:-1] == failure_section_body([_FAILURES[0]], single_cells)[:-1]


def test_comparable_cell_present_no_note(tmp_path, monkeypatch):
    """有一格可比就不写无可比档注（真串口形态、没有失效条目也不写）。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    _write_run(
        run_dir,
        kpi_lines=_REAL_KPI,
        events=_STEPS
        + [_judge_window(level_index=1, comparable=False), _judge_window(level_index=2)]
        + [_ladder_stop(4000)],
    )

    text = Path(build_report(str(run_dir), _result(failure_levels=[]))).read_text(encoding="utf-8")

    assert _failure_body(text) == ["无失效数据：result['failure_levels'] 为空——跳过失效电平对比段（不虚构对比表）"]
    assert NO_COMPARABLE_NOTE not in text


# ---------------------------------------------------------------------------
# 实测对照节的输入经 _measured_section 收口（B102 移交项①；验证器同一助手重生成）
# ---------------------------------------------------------------------------


def test_measured_section_matches_build_report_and_direct_call(tmp_path, monkeypatch):
    """build_report 写进报告的实测节＝直调 _measured_section（协议结果三种形态各如其分）＝
    直调 _measured_link_md（同一 stopped_early）。"""
    _no_global_model(monkeypatch, tmp_path)
    run_dir = tmp_path / "run"
    _write_run(run_dir, kpi_lines=_REAL_KPI, events=_STEPS + [_judge_window(), _ladder_stop(4000)])
    kpi_rows = _read_kpi_rows(str(run_dir / "kpi.csv"))
    events = _read_events(str(run_dir / "events.jsonl"))
    not_early = {"status": "failed", "result": {"stopped_early": False, "stopped_at": 1}}
    early = {"status": "failed", "result": {"stopped_at": 4, "plan": {"steps": [{"step": i} for i in range(6)]}}}

    def _reported(result: dict) -> str:
        report = Path(build_report(str(run_dir), result)).read_text(encoding="utf-8")
        lines = report.split("\n")
        start = lines.index(_MEASURED_TITLE)
        end = next(idx for idx in range(start + 1, len(lines)) if lines[idx].startswith("## "))
        body = lines[start:end]
        while body and not body[-1].strip():
            body.pop()
        return "\n".join(body)

    for result, stopped_early, ladder_line in (
        ({**_result(), "scenario_result": not_early}, False, "阶梯口径：判据触发后继续扫描到末档（未早停）"),
        ({**_result(), "scenario_result": early}, True, "阶梯口径：判据触发即停（存量早停 run）"),
        (_result(), None, None),
    ):
        section = _measured_section(str(run_dir), kpi_rows, events, result)
        assert section == _reported(result)
        assert section == _measured_link_md(kpi_rows, events, str(run_dir), stopped_early=stopped_early)
        assert (ladder_line in section.split("\n")) is (ladder_line is not None)
        assert section.split("\n")[0] == _MEASURED_TITLE


def test_measured_section_is_none_for_sim_only_run(tmp_path, monkeypatch):
    """sim-only run（没有真串口 kpi 行）与 kpi.csv 不存在：_measured_section 返回 None，不出实测节。"""
    run_dir = tmp_path / "run"
    _write_run(run_dir, kpi_lines=_SIM_KPI, events=_STEPS)
    kpi_rows = _read_kpi_rows(str(run_dir / "kpi.csv"))
    events = _read_events(str(run_dir / "events.jsonl"))

    assert _measured_section(str(run_dir), kpi_rows, events, _result()) is None
    assert _measured_section(str(run_dir), None, None, _result()) is None
