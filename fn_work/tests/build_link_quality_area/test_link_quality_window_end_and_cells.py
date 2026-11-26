"""build_link_quality_area 对抗测试（R175＋R177·演进轮⑭ B102 卡片路）：末档窗在
阶梯停止处截断（ladder_stop／protocol_stop／file_end 三种来源、停机后 kpi 行不进任何
窗、畸形形态）＋逐档格十键（新 run 逐键照抄 judge_window 事件、存量口径帧级区间、
窗↔格按档序号对应且重复不猜）＋卡片模板增列与末档窗上界说明行。

合成 judge_window 事件照 summarize_judge_window 的落盘形状造（type＋14 键体＋ts）。
用例名统一 test_link_quality_ 前缀。
"""
from __future__ import annotations

import json
import re

import pytest

from src.build_link_quality_area.build_link_quality_area import (
    EMPTY_NOTE,
    _aggregate_by_step,
    _read_power_steps,
    build_link_quality_area,
    collect_link_quality,
)
from src.execute_gb42590_protocol.summarize_judge_window import (
    summarize_judge_window,
)
from src.shared.wilson_interval import wilson_interval

_KPI_HEADER = "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note\n"

#: note 末尾追加的末档窗上界说明（R175；卡片档位表下方同一句上屏）。
_STOP_NOTE = "；末档窗上界＝{source}（停机后的 kpi 行不计入）"
_FILE_END_NOTE = "；window_end=file_end（无 ladder_stop／protocol_stop 事件，末档沿文件末）"

#: by_step 每行的键（既有四键＋R177 新增十键），顺序钉死。
_ROW_KEYS = [
    "step", "target_db", "per_mean", "n",
    "n_frames", "n_judged", "n_sent", "n_lost", "per",
    "wilson95", "ci_basis", "comparable", "incomparable_reason", "source",
]


def _write_run(tmp_path, name: str, kpi_rows, events) -> str:
    """合成 run 目录：kpi.csv 行列表＋events 事件字典列表（落成 events.jsonl）。"""
    run_dir = tmp_path / "runs" / name
    run_dir.mkdir(parents=True)
    (run_dir / "kpi.csv").write_text(
        _KPI_HEADER + "".join(row + "\n" for row in kpi_rows), encoding="utf-8"
    )
    (run_dir / "events.jsonl").write_text(
        "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
        encoding="utf-8",
    )
    return str(run_dir)


def _kpi(ts: float, per, link: str = "nrf24") -> str:
    return f"{ts},{link},{link},{per},,,0,"


def _step(step: int, ts: float, target_db: float = -10.0) -> dict:
    return {"type": "power_step", "step": step, "target_db": target_db, "ts": ts}


def _stop(kind: str, ts, **extra) -> dict:
    return {"type": kind, "ts": ts, **extra}


def _judge_window(level_index, level_db, **body) -> dict:
    """合成 judge_window 事件（14 键体照 summarize_judge_window 的返回，另带 ts）。"""
    event = {
        "type": "judge_window",
        "level_index": level_index,
        "level_db": level_db,
        "n_frames": body.get("n_frames", 10),
        "n_judged": body.get("n_judged", 10),
        "n_sent": body.get("n_sent"),
        "n_lost": body.get("n_lost"),
        "per_mean": body.get("per_mean", 0.0),
        "wilson95": body.get("wilson95", [None, None]),
        "ci_basis": body.get("ci_basis"),
        "comparable": body.get("comparable", True),
        "incomparable_reason": body.get("incomparable_reason"),
        "tx_start_ts": body.get("tx_start_ts"),
        "tx_stop_ts": body.get("tx_stop_ts"),
        "exposed_frames": body.get("exposed_frames", 0),
        "ts": body.get("ts"),
    }
    assert len(event) == 16  # type＋14 键体＋ts
    return event


def _legacy_row(step, target_db, per_mean: float, n: int) -> dict:
    """存量口径（窗没有对应的格）的整行预期：帧级区间按口径显式重算。"""
    return {
        "step": step, "target_db": target_db, "per_mean": per_mean, "n": n,
        "n_frames": None, "n_judged": n, "n_sent": None, "n_lost": None,
        "per": per_mean, "wilson95": wilson_interval(per_mean * n, n),
        "ci_basis": "frames",
        "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
    }


# 两档 power_step（ts=1000／2000）；末档后追加两行停机帧（2600／2800）。
_TWO_STEP_KPI = [
    _kpi(1100, 0.1), _kpi(1300, 0.3),  # 档 1 窗 [1000,2000) → per_mean 0.2, n=2
    _kpi(2100, 0.5), _kpi(2400, 0.7),  # 档 2 窗 [2000,2500) → per_mean 0.6, n=2
    _kpi(2600, 0.9), _kpi(2800, 0.9),  # 停机后追加（ts ≥ 2500）——不进任何窗
]
_TWO_STEPS = [_step(1, 1000, -10.0), _step(2, 2000, -5.0)]


# ---------------------------------------------------------------------------
# R175：末档窗在阶梯停止处截断
# ---------------------------------------------------------------------------


def test_link_quality_r175_last_window_truncated_at_ladder_stop(tmp_path):
    """末档后追加 N 行停机帧 → 末档 n 不含追加行、per_mean 随之变化（不截断则
    n=4、per_mean=0.75）；非末档窗逐字不变（与无 stop 的同数据 run 逐键相等）；
    steps 每档 window_end、顶层 window_end、note 追加句。"""
    with_stop = collect_link_quality(
        _write_run(
            tmp_path, "run-stop", _TWO_STEP_KPI,
            _TWO_STEPS + [_stop("ladder_stop", 2500, reason="failure")],
        )
    )
    no_stop = collect_link_quality(
        _write_run(tmp_path, "run-nostop", _TWO_STEP_KPI, _TWO_STEPS)
    )
    assert [row["step"] for row in with_stop["by_step"]] == [1, 2]
    last = with_stop["by_step"][1]
    assert (last["n"], last["per_mean"]) == (2, 0.6)
    assert (no_stop["by_step"][1]["n"], no_stop["by_step"][1]["per_mean"]) == (4, 0.75)
    assert with_stop["by_step"][0] == no_stop["by_step"][0]  # 非末档窗逐字不变
    assert with_stop["by_step"][0] == _legacy_row(1, -10.0, 0.2, 2)
    assert sum(row["n"] for row in with_stop["by_step"]) == 4  # 停机后两行不进任何窗
    assert [s["window_end"] for s in with_stop["steps"]] == [2000.0, 2500.0]
    assert with_stop["window_end"] == {"ts": 2500.0, "source": "ladder_stop"}
    assert with_stop["note"].endswith(_STOP_NOTE.format(source="ladder_stop"))
    assert "window_end=file_end" not in with_stop["note"]


def test_link_quality_r175_file_end_when_no_stop_event(tmp_path):
    """无 stop 事件 → 末档沿文件末不截断、末档 window_end=None；标注
    window_end=file_end（note 字面＋window_end.source）。"""
    result = collect_link_quality(
        _write_run(tmp_path, "run-fileend", _TWO_STEP_KPI, _TWO_STEPS)
    )
    assert [s["window_end"] for s in result["steps"]] == [2000.0, None]
    assert result["window_end"] == {"ts": None, "source": "file_end"}
    last = result["by_step"][1]
    assert (last["n"], last["per_mean"]) == (4, 0.75)
    assert result["note"].endswith(_FILE_END_NOTE)
    assert "末档窗上界" not in result["note"]


def test_link_quality_r175_protocol_stop_source_when_no_ladder_stop(tmp_path):
    """只有 protocol_stop → 来源是 protocol_stop（同样截断、note 照换）。"""
    result = collect_link_quality(
        _write_run(
            tmp_path, "run-pstop", _TWO_STEP_KPI,
            _TWO_STEPS + [_stop("protocol_stop", 2500, status="completed")],
        )
    )
    assert result["window_end"] == {"ts": 2500.0, "source": "protocol_stop"}
    assert [s["window_end"] for s in result["steps"]] == [2000.0, 2500.0]
    assert result["by_step"][1]["n"] == 2
    assert result["note"].endswith(_STOP_NOTE.format(source="protocol_stop"))
    assert "ladder_stop（" not in result["note"]


def test_link_quality_r175_ladder_stop_preferred_and_first_parseable_wins(tmp_path):
    """两者都有 → 取 ladder_stop（不取 protocol_stop）；ladder_stop 的 ts 不可
    解析／非有限 → 取下一条 ts 可解析为有限数的 ladder_stop；全不可解析才退到
    protocol_stop。"""
    both = collect_link_quality(
        _write_run(
            tmp_path, "run-both", _TWO_STEP_KPI,
            _TWO_STEPS + [_stop("protocol_stop", 2600), _stop("ladder_stop", 2500)],
        )
    )
    assert both["window_end"] == {"ts": 2500.0, "source": "ladder_stop"}

    skip_bad = collect_link_quality(
        _write_run(
            tmp_path, "run-badts", _TWO_STEP_KPI,
            _TWO_STEPS
            + [
                _stop("ladder_stop", "bad"),
                _stop("ladder_stop", "inf"),
                _stop("ladder_stop", 2400),
                _stop("protocol_stop", 2600),
            ],
        )
    )
    assert skip_bad["window_end"] == {"ts": 2400.0, "source": "ladder_stop"}
    assert skip_bad["by_step"][1]["n"] == 1  # 2400 这一行 ts=2400 ≥ 上界 → 不进窗

    all_bad = collect_link_quality(
        _write_run(
            tmp_path, "run-allbad", _TWO_STEP_KPI,
            _TWO_STEPS + [_stop("ladder_stop", "bad"), _stop("protocol_stop", 2500)],
        )
    )
    assert all_bad["window_end"] == {"ts": 2500.0, "source": "protocol_stop"}


def test_link_quality_r175_stop_before_last_step_ts_empty_last_window(tmp_path):
    """畸形形态：stop 早于末档 ts → 末档是空窗（照常不出行，不特判不抛）；停机后
    的行（ts ≥ 上界）不进任何窗——含仍跨在 stop 两侧的非末档窗。"""
    result = collect_link_quality(
        _write_run(
            tmp_path, "run-early", [_kpi(1100, 0.1), _kpi(2100, 0.4), _kpi(2600, 0.8), _kpi(3100, 0.9)],
            [
                _step(1, 1000), _step(2, 2000), _step(3, 3000),
                _stop("ladder_stop", 2500),
            ],
        )
    )
    assert [row["step"] for row in result["by_step"]] == [1, 2]
    assert [(row["n"], row["per_mean"]) for row in result["by_step"]] == [(1, 0.1), (1, 0.4)]
    assert [s["window_end"] for s in result["steps"]] == [2000.0, 3000.0, 2500.0]
    assert result["window_end"] == {"ts": 2500.0, "source": "ladder_stop"}


def test_link_quality_r175_stop_equal_to_last_step_ts_empty_last_window(tmp_path):
    """畸形形态：stop 恰等于末档 ts → 末档窗 [ts, ts) 为空，照常处理不抛。"""
    result = collect_link_quality(
        _write_run(
            tmp_path, "run-eq", [_kpi(1100, 0.1), _kpi(2100, 0.8)],
            [_step(1, 1000), _step(2, 2000), _stop("ladder_stop", 2000)],
        )
    )
    assert [(row["step"], row["n"]) for row in result["by_step"]] == [(1, 1)]
    assert [s["window_end"] for s in result["steps"]] == [2000.0, 2000.0]


def test_link_quality_r175_stop_before_first_step_truncates_baseline_window(tmp_path):
    """畸形形态：stop 早于首档 ts → 首档前基线窗同样在 stop 处截断（停机后的行
    不进任何窗，含基线窗）；末档窗空。"""
    result = collect_link_quality(
        _write_run(
            tmp_path, "run-base", [_kpi(400, 0.0), _kpi(600, 0.9)],
            [_stop("ladder_stop", 500), _step(0, 1000)],
        )
    )
    assert [(row["step"], row["n"], row["per_mean"]) for row in result["by_step"]] == [
        (None, 1, 0.0)
    ]
    assert [s["window_end"] for s in result["steps"]] == [500.0]
    assert result["window_end"] == {"ts": 500.0, "source": "ladder_stop"}


def test_link_quality_r175_no_power_step_events_no_truncation_no_note(tmp_path):
    """无 power_step 事件 → 沿既有：聚合为单条 step=None 窗、不截断（跨 stop 的行
    照收）、note 不追加；window_end 键仍如实反映事件面。"""
    result = collect_link_quality(
        _write_run(
            tmp_path, "run-nostep", [_kpi(1000, 0.1), _kpi(2000, 0.9)],
            [_stop("ladder_stop", 1500)],
        )
    )
    assert result["steps"] == []
    assert result["by_step"] == [_legacy_row(None, None, 0.5, 2)]
    # 主会话裁决：没有档位就没有末档窗——window_end 固定 file_end，不看有没有 stop 事件
    assert result["window_end"] == {"ts": None, "source": "file_end"}
    assert result["note"] == "实测样本 2 条（link=nrf24）；无 power_step 档位事件（未做档位对齐）"
    assert "window_end" not in result["note"] and "末档窗上界" not in result["note"]
    protocol_only = collect_link_quality(
        _write_run(
            tmp_path, "run-nostep2", [_kpi(1000, 0.1), _kpi(2000, 0.9)],
            [_stop("protocol_stop", 1500)],
        )
    )
    assert protocol_only["window_end"] == {"ts": None, "source": "file_end"}
    assert protocol_only["by_step"] == [_legacy_row(None, None, 0.5, 2)]


def test_link_quality_r175_read_power_steps_and_legacy_callers(tmp_path):
    """_read_power_steps 签名与返回类型不变、每档增 window_end（经文件读回）；
    _aggregate_by_step 收到不带 window_end 键的档位字典时按旧口径（末档 +inf，
    停机后的行照收）——既有调用方零影响。"""
    run_dir = _write_run(
        tmp_path, "run-read", _TWO_STEP_KPI,
        _TWO_STEPS + [_stop("ladder_stop", 2500)],
    )
    steps = _read_power_steps(run_dir + "/events.jsonl")
    assert steps == [
        {"ts": 1000.0, "target_db": -10.0, "step": 1, "window_end": 2000.0},
        {"ts": 2000.0, "target_db": -5.0, "step": 2, "window_end": 2500.0},
    ]
    assert _read_power_steps(run_dir + "/no-such.jsonl") == []
    samples = collect_link_quality(run_dir)["samples"]
    bare = [{k: v for k, v in step.items() if k != "window_end"} for step in steps]
    assert _aggregate_by_step(samples, bare)[1]["n"] == 4  # 旧口径：末档延伸到文件末
    assert _aggregate_by_step(samples, steps)[1]["n"] == 2
    # 末档 window_end=None ＝沿文件末；非末档窗上界恒为下一档 ts（不读其 window_end）
    assert _aggregate_by_step(samples, steps[:-1] + [{**steps[-1], "window_end": None}])[1]["n"] == 4
    tampered = [{**steps[0], "window_end": 1500.0}, steps[1]]
    assert _aggregate_by_step(samples, tampered)[0]["n"] == 2


# ---------------------------------------------------------------------------
# R177：逐档格十键（新 run 照抄 judge_window 事件／存量口径帧级区间）
# ---------------------------------------------------------------------------

#: 档 1 事件：可比、包级区间（不整的数——照抄不四舍五入）。
_CELL_1 = dict(
    n_frames=10, n_judged=10, n_sent=1000, n_lost=37, per_mean=0.037,
    wilson95=[0.02687654321, 0.05071234567], ci_basis="packets", comparable=True,
    incomparable_reason=None, tx_start_ts=1000.5, tx_stop_ts=1999.5,
    exposed_frames=10, ts=1999.9,
)
#: 档 2 事件：不可比档（comparable=False、原因码在位、区间两端为空）。
_CELL_2 = dict(
    n_frames=10, n_judged=6, n_sent=None, n_lost=None, per_mean=0.2,
    wilson95=[None, None], ci_basis=None, comparable=False,
    incomparable_reason="insufficient_judged_frames",
    tx_start_ts=2000.5, tx_stop_ts=2499.5, exposed_frames=9, ts=2499.9,
)
_NEW_RUN_EVENTS = [
    _judge_window(None, None, n_frames=5, n_judged=5, per_mean=0.0, ts=999.9),  # 基线窗事件不进格
    _step(1, 1000, -10.0),
    _judge_window(1, -10.0, **_CELL_1),
    _step(2, 2000, -5.0),
    _judge_window(2, -5.0, **_CELL_2),
    _stop("ladder_stop", 2500),
]


def test_link_quality_r177_new_run_by_step_copies_judge_window_event_values(tmp_path):
    """新 run：对应到格的窗新增十键逐键等于 judge_window 事件值（wilson95 是列表、
    照抄不四舍五入；不可比档的数据层原值照旧带）；per 取事件的 per_mean（与 kpi
    行口径的 per_mean 是两个数）；既有四键仍是 kpi 行口径。"""
    result = collect_link_quality(
        _write_run(
            tmp_path, "run-new", [_kpi(900, 0.0)] + _TWO_STEP_KPI, _NEW_RUN_EVENTS
        )
    )
    assert [list(row) for row in result["by_step"]] == [_ROW_KEYS] * 3
    baseline, row1, row2 = result["by_step"]
    assert baseline["step"] is None and baseline["source"] == "kpi_aggregate"  # 基线窗不对应格
    assert baseline == _legacy_row(None, None, 0.0, 1)

    assert (row1["step"], row1["target_db"], row1["per_mean"], row1["n"]) == (1, -10.0, 0.2, 2)
    assert {
        k: row1[k]
        for k in ("n_frames", "n_judged", "n_sent", "n_lost", "wilson95", "ci_basis",
                  "comparable", "incomparable_reason")
    } == {
        "n_frames": 10, "n_judged": 10, "n_sent": 1000, "n_lost": 37,
        "wilson95": [0.02687654321, 0.05071234567], "ci_basis": "packets",
        "comparable": True, "incomparable_reason": None,
    }
    assert row1["per"] == 0.037 and row1["per"] != row1["per_mean"]
    assert row1["source"] == "judge_window"
    assert isinstance(row1["wilson95"], list)

    assert (row2["step"], row2["per_mean"], row2["n"]) == (2, 0.6, 2)
    assert {
        "n_frames": 10, "n_judged": 6, "n_sent": None, "n_lost": None, "per": 0.2,
        "wilson95": [None, None], "ci_basis": None, "comparable": False,
        "incomparable_reason": "insufficient_judged_frames", "source": "judge_window",
    } == {
        k: row2[k]
        for k in ("n_frames", "n_judged", "n_sent", "n_lost", "per", "wilson95",
                  "ci_basis", "comparable", "incomparable_reason", "source")
    }


def test_link_quality_r177_legacy_run_uses_kpi_aggregate_frames_ci(tmp_path):
    """存量 run（无 judge_window 事件）→ 存量口径：帧级区间
    wilson_interval(per_mean×n, n)、ci_basis=frames、发包数丢包数为 None、
    source=kpi_aggregate。"""
    result = collect_link_quality(
        _write_run(tmp_path, "run-legacy", _TWO_STEP_KPI, _TWO_STEPS)
    )
    assert result["by_step"] == [_legacy_row(1, -10.0, 0.2, 2), _legacy_row(2, -5.0, 0.75, 4)]
    assert result["by_step"][0]["wilson95"] == wilson_interval(0.4, 2)
    assert result["by_step"][1]["wilson95"] == wilson_interval(3.0, 4)


def test_link_quality_r177_duplicate_labels_window_not_matched_to_cell(tmp_path):
    """窗标签重复（两个 power_step 都是 step=1）→ 一对多，两窗都不对应格（不猜），
    即便 events 里有 level_index=1 的 judge_window 事件；各走存量口径。"""
    run_dir = _write_run(
        tmp_path, "run-dup",
        [_kpi(1100, 0.1), _kpi(1200, 0.3), _kpi(2100, 0.5)],
        [_step(1, 1000, -10.0), _step(1, 2000, -5.0), _judge_window(1, -10.0, **_CELL_1)],
    )
    result = collect_link_quality(run_dir)
    assert result["by_step"] == [_legacy_row(1, -10.0, 0.2, 2), _legacy_row(1, -5.0, 0.5, 1)]
    assert all(row["source"] == "kpi_aggregate" for row in result["by_step"])


def test_link_quality_r177_duplicate_cell_levels_or_absent_cell_fall_back(tmp_path):
    """格的 level_index 之间有重复 → 不对应（不猜）；窗没有同档序号的格 → 存量口径。"""
    samples = [{"ts": 1100.0, "per": 0.1}, {"ts": 1300.0, "per": 0.3}]
    steps = [{"ts": 1000.0, "target_db": -10.0, "step": 1, "window_end": 2000.0}]
    cell = {"level_index": 1, "level_db": -10.0, "per_mean": 0.037, "n_frames": 10,
            "n_judged": 10, "n_sent": 1000, "n_lost": 37, "wilson95": [0.01, 0.05],
            "ci_basis": "packets", "comparable": True, "incomparable_reason": None}
    assert _aggregate_by_step(samples, steps, cells=[cell])[0]["per"] == 0.037
    assert _aggregate_by_step(samples, steps, cells=[cell, dict(cell)]) == [
        _legacy_row(1, -10.0, 0.2, 2)
    ]
    assert _aggregate_by_step(samples, steps, cells=[{**cell, "level_index": 2}]) == [
        _legacy_row(1, -10.0, 0.2, 2)
    ]
    # wilson95 另给一份：行的列表与调用方持有的格不共用可变对象（直接调用层面才可观察）
    row = _aggregate_by_step(samples, steps, cells=[cell])[0]
    assert row["wilson95"] is not cell["wilson95"] and row["wilson95"] == [0.01, 0.05]
    row["wilson95"].append(0.0)
    assert cell["wilson95"] == [0.01, 0.05]


def test_link_quality_r177_cells_none_matches_pre_change_result(tmp_path):
    """cells=None（或缺省）→ 既有四键与改前逐键相等；新增十键按存量口径。"""
    samples = [
        {"ts": 900.0, "per": 0.0, "link": "nrf24", "retries": 2},
        {"ts": 1100.0, "per": 0.1, "link": "nrf24", "retries": 3},
        {"ts": 1300.0, "per": None, "link": "nrf24", "retries": 4},  # per 缺失不计
    ]
    steps = [
        {"ts": 1000.0, "target_db": -10.0, "step": 1, "window_end": None},
        {"ts": 2000.0, "target_db": -5.0, "step": 2, "window_end": None},
    ]
    rows = _aggregate_by_step(samples, steps, cells=None)
    assert rows == _aggregate_by_step(samples, steps) == _aggregate_by_step(samples, steps, cells=[])
    assert [{k: row[k] for k in ("step", "target_db", "per_mean", "n")} for row in rows] == [
        {"step": None, "target_db": None, "per_mean": 0.0, "n": 1},
        {"step": 1, "target_db": -10.0, "per_mean": 0.1, "n": 1},
    ]
    assert rows == [_legacy_row(None, None, 0.0, 1), _legacy_row(1, -10.0, 0.1, 1)]


def test_link_quality_r177_out_of_range_kpi_per_leaves_interval_empty_no_raise():
    """kpi 行的 per 越界（>1 或 <0）→ 帧级区间如实留空 [None, None]、不抛（per_mean 如实
    出列）——与报告侧同一判据（B102 批间门处置：此前夹到 [0, n]，两侧对同一档显示不同）。"""
    rows = _aggregate_by_step(
        [{"ts": 1100.0, "per": 1.5}], [{"ts": 1000.0, "target_db": None, "step": 0}]
    )
    assert rows == [
        {
            "step": 0, "target_db": None, "per_mean": 1.5, "n": 1,
            "n_frames": None, "n_judged": 1, "n_sent": None, "n_lost": None,
            "per": 1.5, "wilson95": [None, None], "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        }
    ]
    below = _aggregate_by_step(
        [{"ts": 1100.0, "per": -0.2}], [{"ts": 1000.0, "target_db": None, "step": 0}]
    )
    assert below[0]["wilson95"] == [None, None] and below[0]["per_mean"] == -0.2


def test_link_quality_r177_cell_without_kpi_rows_still_gets_a_row():
    """有格而没有 kpi 行的档照样出行（B102 批间门处置：R177“不可比档写不可比”在卡片上
    不落空）——kpi 行口径的均值与样本数如实写 None／0，新增十键逐键照抄格；既没有格也
    没有 kpi 行的档仍不出行（既有）。"""
    from src.shared.judge_cells_from_events import judge_cells_from_events

    steps = [_step(0, 1000.0, -10.0), _step(1, 2000.0, -5.0)]
    samples = [{"ts": 1100.0, "per": 0.0}]  # 只有档 0 有 kpi 行
    cell = judge_cells_from_events(
        [_judge_window(1, -5.0, n_frames=10, n_judged=6, per_mean=0.2, comparable=False,
                       incomparable_reason="insufficient_judged_frames")]
    )["cells"][0]
    rows = _aggregate_by_step(samples, steps, cells=[cell])
    assert [(row["step"], row["per_mean"], row["n"]) for row in rows] == [(0, 0.0, 1), (1, None, 0)]
    middle = rows[1]
    assert middle["target_db"] == -5.0 and middle["source"] == "judge_window"
    assert middle["comparable"] is False
    assert middle["incomparable_reason"] == "insufficient_judged_frames"
    assert middle["n_judged"] == 6 and middle["n_frames"] == 10
    assert middle["per"] == 0.2 and middle["wilson95"] == [None, None]
    # 没有格也没有 kpi 行的档：不出行（既有）。
    assert _aggregate_by_step(samples, steps, cells=[]) == [rows[0]]


def test_link_quality_r177_event_from_summarize_judge_window_roundtrip(tmp_path):
    """合成事件形状对账：用 summarize_judge_window 真算出的窗体落盘后，卡片行逐键
    等于它（判据窗事件的真实形状——卡片不重算）。"""
    body = summarize_judge_window(
        [
            {"judge_per": 0.0, "source": "nrf24", "sent_delta": 100, "lost_delta": 0,
             "err_delta": 0, "exposed": True, "meta": {"per_note": None}},
            {"judge_per": 0.1, "source": "nrf24", "sent_delta": 100, "lost_delta": 10,
             "err_delta": 10, "exposed": True, "meta": {"per_note": None}},
        ],
        {"level_index": 1, "level_db": -10.0},
        {"tx_start_ts": 1000.5, "tx_stop_ts": 1999.5},
        8,
        per_mean=0.05,
    )
    assert len(body) == 14
    result = collect_link_quality(
        _write_run(
            tmp_path, "run-real", [_kpi(1100, 0.0), _kpi(1300, 0.1)],
            [_step(1, 1000, -10.0), {"type": "judge_window", **body, "ts": 1999.9}],
        )
    )
    row = result["by_step"][0]
    copied = ("n_frames", "n_judged", "n_sent", "n_lost", "wilson95", "ci_basis",
              "comparable", "incomparable_reason")
    assert {k: row[k] for k in copied} == {k: body[k] for k in copied}
    assert row["per"] == body["per_mean"] and row["source"] == "judge_window"
    assert row["n_sent"] == 200 and row["n_lost"] == 10 and row["ci_basis"] == "packets"


# ---------------------------------------------------------------------------
# window_end 键与空态
# ---------------------------------------------------------------------------


def test_link_quality_collect_has_window_end_key(tmp_path):
    """collect_link_quality 增 window_end 键：{'ts': float|None, 'source': 三选一}；
    既有键 run_id／samples／steps／by_step／note 仍在。"""
    result = collect_link_quality(
        _write_run(tmp_path, "run-key", _TWO_STEP_KPI, _TWO_STEPS + [_stop("ladder_stop", 2500)])
    )
    assert list(result) == ["run_id", "samples", "steps", "by_step", "note", "window_end"]
    assert list(result["window_end"]) == ["ts", "source"]
    assert result["window_end"] == {"ts": 2500.0, "source": "ladder_stop"}
    assert all(list(s) == ["ts", "target_db", "step", "window_end"] for s in result["steps"])


@pytest.mark.parametrize(
    "kpi_rows,events",
    [
        (None, None),
        ([_kpi(1, 0.0, "sim")], None),
        ([], []),
        ([], [_stop("ladder_stop", 1500)]),  # kpi 无实测行而事件里有 stop——仍是空态
    ],
    ids=["no-files", "sim-only", "empty-files", "empty-kpi-with-stop"],
)
def test_link_quality_empty_state_unchanged_verbatim(tmp_path, kpi_rows, events):
    """空态逐字不变（主会话裁决）：返回字典与改前逐字相同——既有五键、一个键都
    不加（不带 window_end）、samples/by_step 空、note＝固定空态文案、不追加末档
    窗上界说明；不抛。"""
    run_dir = tmp_path / "runs" / "run-empty"
    run_dir.mkdir(parents=True)
    if kpi_rows is not None:
        (run_dir / "kpi.csv").write_text(
            _KPI_HEADER + "".join(row + "\n" for row in kpi_rows), encoding="utf-8"
        )
    if events is not None:
        (run_dir / "events.jsonl").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8",
        )
    result = collect_link_quality(str(run_dir))
    assert result == {
        "run_id": "run-empty",
        "samples": [],
        "steps": [],
        "by_step": [],
        "note": EMPTY_NOTE,
    }
    missing = collect_link_quality(str(tmp_path / "runs" / "no-such-run"))
    assert missing == {
        "run_id": "no-such-run", "samples": [], "steps": [], "by_step": [],
        "note": EMPTY_NOTE,
    }


def test_link_quality_empty_state_steps_keep_pre_change_shape(tmp_path):
    """空态下若 events 里有 power_step：档位字典与改前同形——恰 ts／target_db／
    step 三键、不带 window_end（主会话复核时补：子代理一版在空态下仍带该键，
    “空态逐字不变”就不成立了）；顶层仍是不带 window_end 的五键。"""
    run_dir = _write_run(tmp_path, "empty-with-steps", [], [
        {"type": "power_step", "ts": 10.0, "target_db": -10.0, "step": 0},
        {"type": "ladder_stop", "ts": 20.0, "steps_executed": 1},
    ])
    result = collect_link_quality(run_dir)
    assert list(result) == ["run_id", "samples", "steps", "by_step", "note"]
    assert result["steps"] == [{"ts": 10.0, "target_db": -10.0, "step": 0}]
    assert result["samples"] == [] and result["by_step"] == []
    assert result["note"] == EMPTY_NOTE


def test_link_quality_collect_reads_steps_via_read_power_steps(tmp_path, monkeypatch):
    """调用关系保持责任文档所写：collect_link_quality 经 _read_power_steps 取档位
    （它不得成为无人调用的兼容入口）——包装真实函数计数，调用路径与档位产出
    都对得上。"""
    import src.build_link_quality_area.build_link_quality_area as module

    run_dir = _write_run(
        tmp_path, "run-call", _TWO_STEP_KPI, _TWO_STEPS + [_stop("ladder_stop", 2500)]
    )
    calls: "list[str]" = []
    real = module._read_power_steps

    def spy(path):
        calls.append(path)
        return real(path)

    monkeypatch.setattr(module, "_read_power_steps", spy)
    result = collect_link_quality(run_dir)
    assert calls == [run_dir + "/events.jsonl"]
    assert [s["window_end"] for s in result["steps"]] == [2000.0, 2500.0]
    assert result["window_end"] == {"ts": 2500.0, "source": "ladder_stop"}


# ---------------------------------------------------------------------------
# 卡片模板：档位表增六列（写法按 C）＋末档窗上界说明行
# ---------------------------------------------------------------------------

_NEW_HEADERS = ["可判帧数/帧数", "发包数", "丢包数", "判据窗 PER", "置信区间", "是否可比"]


def _active_lines(block: str, needle: str) -> "list[str]":
    """含 needle 的行里剔掉行注释形态（// 开头）后的活跃代码行。"""
    return [
        line for line in block.splitlines()
        if needle in line and not line.strip().startswith("//")
    ]


def _function_body(block: str, name: str) -> str:
    match = re.search(r"var " + name + r" = function \([a-z]*\) \{(.*?)\n  \};", block, re.S)
    assert match, f"{name} 函数体缺失"
    return match.group(1)


def test_link_quality_template_six_new_headers_and_file_end_literal():
    """模板含六列表头（右起追加；既有四列表头字面逐字不变）与 window_end=file_end
    字面；表下说明行挂点在表格之后；模板不写百分号置信水平。"""
    block = build_link_quality_area()
    head = re.search(r"(\['档位 step'.*?\])\.concat\(\[(.*?)\]\)\.forEach", block, re.S)
    assert head, "表头拼接缺失"
    assert head.group(1) == "['档位 step', 'target_db (dBm)', '实测 PER 均值', '样本量 n']"
    assert re.findall(r"'([^']+)'", head.group(2)) == _NEW_HEADERS
    assert 'id="lqa-window-end"' in block and "window_end=file_end" in block
    assert block.index('id="lqa-step-table"') < block.index('id="lqa-window-end"')
    assert _active_lines(block, "'window_end=file_end'")
    assert "95%" not in block and "95% 区间" not in block  # 置信水平不带百分号上屏
    assert "http://" not in block and "https://" not in block  # 零外链不动


def test_link_quality_template_incomparable_cells_write_text_not_numbers():
    """不可比档：新增五列一律写“不可比”、不出数字——cellExtras 的判别行是活跃
    代码且先于任何数字格式化；是否可比列写“不可比（原因码）”，原因码缺时只写
    “不可比”。"""
    body = _function_body(build_link_quality_area(), "cellExtras")
    guard = [line.strip() for line in _active_lines(build_link_quality_area(), "row.comparable === false")]
    assert "if (row.comparable === false) {" in guard
    assert "return ['不可比', '不可比', '不可比', '不可比', '不可比'];" in body
    assert body.index("row.comparable === false") < body.index("isNum(row.n_judged)")
    comparable = _function_body(build_link_quality_area(), "comparableText")
    assert "if (row.comparable === true) { return '可比'; }" in comparable
    assert (
        "return row.incomparable_reason ? '不可比（' + row.incomparable_reason + '）' : '不可比';"
        in comparable
    )
    assert comparable.rstrip().endswith("return '—';")


def test_link_quality_template_cell_text_rule_fragments():
    """单元格写法片段：可判帧数/帧数用“/”连接、任一缺→占位符；PER 与区间四位
    小数；区间＝下限＋en dash（U+2013）＋上限，任一端缺→占位符；（帧级）后缀
    按 ci_basis 是否为 frames 判（主会话裁决——与报告侧同判据，不看 source）。"""
    block = build_link_quality_area()
    extras = _function_body(block, "cellExtras")
    ci = _function_body(block, "ciText")
    assert (
        "String(row.n_judged) + '/' + String(row.n_frames)" in extras
        and "isNum(row.n_judged) && isNum(row.n_frames)" in extras
    )
    assert "fmt(row.n_sent), fmt(row.n_lost), fmt4(row.per), ciText(row)" in extras
    assert "return isNum(value) ? value.toFixed(4) : '—';" in _function_body(block, "fmt4")
    assert "if (!ci || !isNum(ci[0]) || !isNum(ci[1])) { return '—'; }" in ci
    join = [
        line.strip()
        for line in _active_lines(block, "fmt4(ci[0]) +")
    ]
    assert join == [
        "return fmt4(ci[0]) + '\u2013' + fmt4(ci[1]) + (row.ci_basis === 'frames' ? '（帧级）' : '');"
    ]
    assert "kpi_aggregate" not in ci and "row.source" not in ci  # 不按 source 判


def test_link_quality_r177_new_run_frame_basis_cell_keeps_ci_basis(tmp_path):
    """新 run 的事件自身标 ci_basis=frames（窗内没有包级计数）→ 行照抄
    ci_basis=frames 而 source=judge_window：存量口径与新 run 在数据层可区分，
    卡片与报告按 ci_basis 同判——这种格同样写（帧级）。"""
    result = collect_link_quality(
        _write_run(
            tmp_path, "run-framebasis", [_kpi(1100, 0.0), _kpi(1300, 0.2)],
            [
                _step(1, 1000, -10.0),
                _judge_window(
                    1, -10.0, n_frames=10, n_judged=10, per_mean=0.1,
                    wilson95=[0.017876213095072896, 0.40415002679523837],
                    ci_basis="frames", comparable=True, ts=1999.9,
                ),
            ],
        )
    )
    row = result["by_step"][0]
    assert row["ci_basis"] == "frames" and row["source"] == "judge_window"
    assert row["wilson95"] == [0.017876213095072896, 0.40415002679523837]
    legacy = collect_link_quality(
        _write_run(tmp_path, "run-legacyframe", [_kpi(1100, 0.0), _kpi(1300, 0.2)],
                   [_step(1, 1000, -10.0)])
    )["by_step"][0]
    assert legacy["ci_basis"] == "frames" and legacy["source"] == "kpi_aggregate"


def test_link_quality_template_legacy_columns_and_curve_unchanged():
    """既有四列的单元格文本写法逐字不变（仍用 per_mean／n）；新增列接在其后；
    档位-PER 曲线仍消费 per_mean；说明行取 note 里那一句、同源 load 接线。"""
    block = build_link_quality_area()
    cells = [
        line.strip()
        for line in _active_lines(block, "[String(row.step), fmt(row.target_db), fmt(row.per_mean), String(row.n)]")
    ]
    assert cells == [
        "[String(row.step), fmt(row.target_db), fmt(row.per_mean), String(row.n)].concat(",
    ]
    assert "cellExtras(row), [comparableText(row)]" in block
    curve = re.search(r"var drawStepCurve = (.*?);\n  var renderStepTable", block, re.S)
    assert curve and "r.per_mean" in curve.group(1)
    assert "drawStepCurve(data.by_step || []);" in block  # 曲线仍用 by_step 的 per_mean
    wired = [line.strip() for line in _active_lines(block, "renderWindowEnd(samples.length ? data.note : '')")]
    assert len(wired) == 1 and wired[0].startswith("renderWindowEnd(")
