"""仪表在位后的完整工序演练。

页面四段（联机标定、抗扰度阶梯、EMC 摸底、报告口径）共用这一份预览。
运行标定把增益、自泄漏、链路损耗、天线补偿、相对增益五份模拟表写入演练沙盒，并调用 ``lookup_jsr``。
传导读数与扫频杂散在预览里现算，不写入 ``fn_work/calibrations/``。
"""

from __future__ import annotations

import json
from pathlib import Path

from src.build_gain_calibration.build_gain_calibration import (
    CalibrationError,
    build_gain_calibration,
)
from src.compensate_link_power.compensate_link_power import compensate_link_power
from src.lookup_jsr.lookup_jsr import lookup_jsr
from src.run_emc_conduction_sim.run_emc_conduction_sim import run_emc_conduction_sim
from src.run_emc_sweep.run_emc_sweep import run_emc_sweep

__all__ = [
    "WALKTHROUGH_ACTIONS",
    "clear_calibration_sandbox",
    "preview_calibration_walkthrough",
    "run_calibration_walkthrough",
    "sandbox_calibration_status",
]

#: 演练沙盒。``.tmp/`` 已在仓库忽略规则里，标定看板只扫描 ``fn_work/calibrations/``。
_SANDBOX_DIR = Path(__file__).resolve().parents[2] / ".tmp" / "calibration_walkthrough"
_GAIN_NAME = "gain.json"
_REJECT_NAME = "reject-not-written.json"

#: 页面上展示的相对路径（与沙盒实际位置一致，不随进程 cwd 改变）。
_SANDBOX_DISPLAY_DIR = "fn_work/.tmp/calibration_walkthrough/"
SANDBOX_DISPLAY = _SANDBOX_DISPLAY_DIR + "gain.json"
_STATUS_TABLES = (
    ("gain", "增益", "发射端增益档位对应的输出功率（dBm）。", "gain.json"),
    ("leakage", "自泄漏", "本机发射耦合至接收通道的泄漏量，按频率记录。", "leakage.json"),
    ("link_loss", "链路损耗", "线缆与通路损耗（dB）。", "link_loss.json"),
    ("antenna", "天线补偿", "天线因子补偿量（dB）。", "antenna.json"),
    ("relative_gain", "相对增益", "相邻增益档之间的相对差值（dB），非绝对功率。", "relative_gain.json"),
)
REAL_CALIBRATIONS_DISPLAY = "fn_work/calibrations/"

#: 固定垫量与功率计相对源设定的模拟偏差（dB）。表项 = 功率计读数 + 垫量。
PAD_DB = 30.0
FREQ_HZ = 2_450_000_000.0
SIGNAL_POWER_DBM = -20.0
LOOKUP_STEP = 30
ATTEN_STEPS_DB = (30.0, 30.25, 30.5, 30.75)
MIXER_IF_HZ = 150e6
MIXER_LO_HZ = 12.85e9
MIXER_RF_HZ = 13e9

#: 通路损耗 / 天线补偿（频点 MHz → dB）。运行标定写入沙盒，也在内存里交给补偿函数。
_LINK_LOSS = {"2400": 2.0, "2450": 2.4, "2500": 2.8}
_ANTENNA = {"2400": 1.0, "2450": 1.2, "2500": 1.5}
#: 自泄漏与相对增益同样只写演练沙盒。相对增益由本步增益表相邻档差值得到。
_LEAKAGE = {
    "kind": "leakage_coupling_table",
    "status": "ok",
    "simulated": True,
    "freq_unit": "MHz",
    "coupling_unit": "dB",
    "table": [
        {"freq_mhz": 2400.0, "coupling_db": -42.0},
        {"freq_mhz": 2450.0, "coupling_db": -40.5},
        {"freq_mhz": 2500.0, "coupling_db": -41.2},
    ],
}
_RELATIVE_GAIN = {
    "kind": "relative_gain",
    "status": "ok",
    "simulated": True,
    "meta": {"note": "演练沙盒。由本步增益表相邻档差值得到，非实测。"},
    "deltas_db": [
        {"from_gain": 0, "to_gain": 10, "delta_db": 5.6},
        {"from_gain": 10, "to_gain": 20, "delta_db": 6.3},
        {"from_gain": 20, "to_gain": 30, "delta_db": 5.5},
    ],
}
_RADIATION_BINS = ((2400.0, -32.0), (2450.0, -30.0), (2500.0, -33.5))

#: (增益档, 1433D 设定 dBm, 功率计读数 dBm, 回推后写入表的 dBm)
_ROWS = (
    (0, -28.0, -58.3, -28.3),
    (10, -22.4, -52.7, -22.7),
    (20, -16.1, -46.4, -16.4),
    (30, -10.6, -40.9, -10.9),
)

WALKTHROUGH_ACTIONS = ("commit", "reject")


def _round1(value: float) -> float:
    return round(float(value), 1)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _record_count(payload: object) -> int:
    """标定条目数。嵌套表计测量行，平坦表计顶层键。"""
    if not isinstance(payload, dict):
        return 0
    table = payload.get("table")
    if isinstance(table, list):
        return len(table)
    deltas = payload.get("deltas_db")
    if isinstance(deltas, list):
        return len(deltas)
    return len(payload)


def clear_calibration_sandbox() -> list[str]:
    """删除演练沙盒里上次运行留下的文件。不触碰 ``fn_work/calibrations/``。"""
    removed: list[str] = []
    if not _SANDBOX_DIR.is_dir():
        return removed
    for path in _SANDBOX_DIR.iterdir():
        if path.is_file():
            path.unlink()
            removed.append(path.name)
    return removed


def sandbox_calibration_status() -> dict:
    """只读演练沙盒里的标定文件。不读取 fn_work/calibrations/。"""
    tables = []
    for key, title, what, filename in _STATUS_TABLES:
        path = _SANDBOX_DIR / filename
        row = {
            "key": key,
            "title": title,
            "what": what,
            "file": filename,
            "status": "missing",
            "count": 0,
            "fact": f"演练沙盒中未找到 {filename}。",
        }
        if path.is_file():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                row["status"] = "error"
                row["fact"] = "文件无法解析。"
            else:
                count = _record_count(payload)
                row["status"] = "ok" if count else "empty"
                row["count"] = count
                row["fact"] = f"{count} 条记录。" if count else "记录数为 0。"
        tables.append(row)
    return {
        "sandbox": True,
        "dir": _SANDBOX_DISPLAY_DIR,
        "tables": tables,
    }


def preview_calibration_walkthrough() -> dict:
    """四段工序的预览数字。不写任何标定文件。

    传导、扫频走现有模拟编排；辐射补偿走 ``compensate_link_power``，
    表在内存里传入，不读也不写 ``fn_work/calibrations/``。
    """
    injected = _ROWS[-1][3]
    conduction = run_emc_conduction_sim(
        {},
        {"freq_hz": [150e3, 50e6], "limit_line_dbmv": 60.0, "detector": "quasi_peak"},
    )
    sweep = run_emc_sweep(
        {},
        {
            "start_hz": 30e6,
            "stop_hz": 33e6,
            "step_hz": 1e6,
            "spurious_threshold_dbm": -100.0,
        },
    )
    compensated = compensate_link_power(
        list(_RADIATION_BINS),
        {},
        {"link_loss": _LINK_LOSS, "antenna": _ANTENNA},
    )
    return {
        "freq_hz": FREQ_HZ,
        "pad_db": PAD_DB,
        "signal_power_dbm": SIGNAL_POWER_DBM,
        "lookup_step": LOOKUP_STEP,
        "injected_power_dbm": injected,
        "jsr_db": _round1(injected - SIGNAL_POWER_DBM),
        "sandbox_path": SANDBOX_DISPLAY,
        "real_dir": REAL_CALIBRATIONS_DISPLAY,
        "atten_steps_db": list(ATTEN_STEPS_DB),
        "mixer": {
            "if_mhz": MIXER_IF_HZ / 1e6,
            "lo_ghz": MIXER_LO_HZ / 1e9,
            "rf_ghz": MIXER_RF_HZ / 1e9,
        },
        "points": [
            {
                "gain_step": step,
                "source_dbm": source,
                "meter_dbm": meter,
                "table_dbm": table,
            }
            for step, source, meter, table in _ROWS
        ],
        "conduction": {
            "detector": conduction.get("detector"),
            "simulated": True,
            "readings": [
                {
                    "freq_label": (
                        f"{row['freq_hz'] / 1e3:.0f} kHz"
                        if row["freq_hz"] < 1e6
                        else f"{row['freq_hz'] / 1e6:.0f} MHz"
                    ),
                    "rbw_khz": _round1(row["rbw_hz"] / 1e3),
                    "power_dbuv": _round1(row["power_dbuv"]),
                    "margin_db": _round1(row["margin_db"]),
                }
                for row in conduction["readings"]
            ],
        },
        "sweep": {
            "detector": sweep.get("detector"),
            "rbw_khz": _round1(float(sweep["rbw_hz"]) / 1e3),
            "n_points": sweep["n_points"],
            "n_spurious": sweep["n_spurious"],
            "simulated": True,
        },
        "radiation": [
            {
                "freq_mhz": row["freq_mhz"],
                "p_measured": row["p_measured"],
                "l_link": row["l_link"],
                "c_ant": row["c_ant"],
                "p_actual": _round1(row["p_actual"]),
                "confidence": row["confidence"],
            }
            for row in compensated
        ],
    }


def run_calibration_walkthrough(action: str) -> dict:
    """合成沙盒增益表，或用一组非单调样本演示拒绝。

    Args:
        action: ``commit`` 写入沙盒并换算干信比；``reject`` 期望被单调性规则拒绝，
            不落文件。

    Returns:
        ``commit`` 成功时含 ``jsr``（lookup_jsr 原文）与 ``sandbox: True``。
        ``reject`` 被拒绝时 ``ok`` 为 False、``rejected`` 为 True，``error`` 为规则原文。

    Raises:
        ValueError: action 不是 commit / reject。
    """
    if action not in WALKTHROUGH_ACTIONS:
        raise ValueError(
            f"action 必须为 {list(WALKTHROUGH_ACTIONS)} 之一，实际 {action!r}"
        )
    if action == "reject":
        return _reject_non_monotonic()
    return _commit_sandbox()


def _measurements(rows: tuple, out_path: Path) -> list:
    """测点字典。每个点都带显式 out_path，避免落到缺省的正式增益表。"""
    return [
        {"gain_step": step, "power_dbm": power, "out_path": str(out_path)}
        for step, power in rows
    ]


def _commit_sandbox() -> dict:
    out_path = _SANDBOX_DIR / _GAIN_NAME
    built = build_gain_calibration(
        _measurements(tuple((step, table) for step, _source, _meter, table in _ROWS), out_path)
    )
    _write_json(_SANDBOX_DIR / "link_loss.json", _LINK_LOSS)
    _write_json(_SANDBOX_DIR / "antenna.json", _ANTENNA)
    _write_json(_SANDBOX_DIR / "leakage.json", {**_LEAKAGE, "points": len(_LEAKAGE["table"])})
    _write_json(_SANDBOX_DIR / "relative_gain.json", _RELATIVE_GAIN)
    jsr = lookup_jsr(
        LOOKUP_STEP,
        FREQ_HZ,
        SIGNAL_POWER_DBM,
        {"calibration_dir": str(_SANDBOX_DIR)},
    )
    return {
        "ok": True,
        "sandbox": True,
        "wrote_real_calibrations": False,
        "table_path": SANDBOX_DISPLAY,
        "real_dir": REAL_CALIBRATIONS_DISPLAY,
        "points": built["points"],
        "monotonic": built["monotonic"],
        "placeholder": built["placeholder"],
        "signal_power_dbm": SIGNAL_POWER_DBM,
        "jsr": jsr,
        "tables": sandbox_calibration_status()["tables"],
        "sandbox_dir": _SANDBOX_DISPLAY_DIR,
        "note": "演练沙盒。读数是模拟值。未写入 fn_work/calibrations/。",
    }


def _reject_non_monotonic() -> dict:
    """功率随档位下降。build_gain_calibration 在写文件之前拒绝。"""
    out_path = _SANDBOX_DIR / _REJECT_NAME
    bad = _measurements(((0, -10.0), (10, -20.0)), out_path)
    try:
        build_gain_calibration(bad)
    except CalibrationError as exc:
        if out_path.is_file():
            out_path.unlink()
        return {
            "ok": False,
            "rejected": True,
            "sandbox": True,
            "table_path": SANDBOX_DISPLAY,
            "error": str(exc),
            "note": "非单调样本被拒绝，沙盒增益表保持原样。",
        }
    if out_path.is_file():
        out_path.unlink()
    return {
        "ok": False,
        "rejected": False,
        "error": "非单调样本没有被拒绝",
        "note": "演练未按预期停在校验上。",
    }
