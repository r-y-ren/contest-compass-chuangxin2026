"""R180 ESP32 场景族两件的 sim 预演（演进轮⑭ B104，2026-11-26；R180 验收②“sim 实跑两场景
exit 0 并产出 run 目录”）。

口径（B104 开工对账①）：两场景带真实串口配置，直接跑会去开串口（开串口会让板子复位）
——预演一律在内存里把场景的 dut 节换成 sim 源再跑，场景文件本体不改。入口取无头的
run_scenario（收已解析场景 dict；与 CLI run_demo 共享 _execute_pipeline／_execute_stage，
返回值的 exit_code 与 CLI 三态同口径）——CLI run_demo 只收文件路径、换不了 dut。

不碰硬件：两个串口驱动名在协议模块与采集模块名字空间里被打成「一调即败」的哨兵；后端
一律 SimBackend（纯软件），全程无 uhd、无串口。

两档预演的口径不同，如实分列：
- 500k（fs 1 MHz）：场景原样（dwell 5.0 秒、缺省 10 帧窗、六档全走）。sim 惰性后端的发射
  样本靠监测拉取才算产出，判据回调把每档预算（ceil(窗时长 × fs ÷ 块长) 块）拉完——实测
  约 40 秒、进程峰值约 2 GB，其中约 1.2 GB 是发射窗缓冲（六档全部已归一块驻留到采集段）。
- 20m（fs 56 MHz）：场景原样跑不动——每块 56 万样本在 sim 环回里约 0.4 秒，每档 500 块
  约 200 秒，远超 R178 发射看门狗的单档 20 秒上限（实测第 0 档 20.0 秒跳闸、run 以
  tx_watchdog 中止），六档缓冲约 67 GB。故本用例是缩小预演：内存里把 dwell 缩到 0.5 秒、
  判据窗取 1 帧、阶梯只走一档，并把看门狗缺省上限调大（仅本用例的 monkeypatch——sim 下
  没有真实发射；最小窗的泵出仍约 20 秒，缺省上限下必跳闸）。它证明的是 56 MHz 块的合成、
  循环发射、窗内停发射与录制/报告链路走得通；不证明 5 秒窗、六档累计与真机 USB3 带宽。

两个用例都重（数十秒、GB 级内存）：可用内存不足 4 GB 时跳过。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml

import src.execute_gb42590_protocol.execute_gb42590_protocol as protocol_module
import src.record_run_streams.record_run_streams as streams_module
from src.load_scenario.load_scenario import load_scenario
from src.run_demo.run_demo import run_scenario

#: 仓库内场景目录（锚定本测试文件，不依赖 pytest 的工作目录）。
_SCENARIOS_DIR = Path(__file__).resolve().parents[2] / "scenarios"
#: 预演所需的最低可用内存（GB）——两个用例的进程峰值约 2 GB，留一倍余量。
_MIN_MEM_AVAILABLE_GB = 4.0
#: sim 源：每事件 10 样本，恰供缺省 10 帧判据窗一个事件。
_SIM_DUT = {"source": "sim", "samples_per_event": 10}
#: 20m 缩小预演临时调大的看门狗上限（秒；仅本用例 monkeypatch，缺省 20／240 不动）。
_RELAXED_WATCHDOG = {"level_s": 90.0, "run_s": 360.0}


def _mem_available_gb() -> float:
    """/proc/meminfo 的 MemAvailable（GB）；读不到（非 Linux）按不设限。"""
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024.0 / 1024.0
    except OSError:
        pass
    return float("inf")


needs_memory = pytest.mark.skipif(
    _mem_available_gb() < _MIN_MEM_AVAILABLE_GB,
    reason=f"可用内存不足 {_MIN_MEM_AVAILABLE_GB:g} GB——sim 预演跳过",
)


@pytest.fixture(autouse=True)
def no_serial_driver(monkeypatch):
    """串口驱动禁手令：协议模块与采集模块名字空间里的 drive_esp32_link /
    drive_nrf24_link 换成「一调即败」的哨兵——预演的任何路径都不该走到真驱动。"""

    def _forbidden(*args, **kwargs):
        raise AssertionError("预演不得打开串口：真串口驱动被调用")

    for module in (protocol_module, streams_module):
        monkeypatch.setattr(module, "drive_esp32_link", _forbidden)
        monkeypatch.setattr(module, "drive_nrf24_link", _forbidden)


def _rehearse(name: str, tmp_path: Path, **overrides) -> tuple[dict, dict, list[dict]]:
    """装载场景→内存里换 dut（与给定覆盖）→run_scenario(backend='sim')→(返回值, 场景副本, 事件)。"""
    scenario = load_scenario(str(_SCENARIOS_DIR / name))
    scenario.update(overrides)
    scenario["dut"] = dict(_SIM_DUT)  # 场景文件本体不改：只动内存里的这份
    result = run_scenario(scenario, backend="sim", out_root=str(tmp_path / "runs"))
    assert result["run_dir"], result
    run_dir = Path(result["run_dir"])
    # run 目录里的场景副本同样不带真实串口配置（换 dut 确实发生在进入管线之前）。
    dumped = yaml.safe_load((run_dir / "scenario.yaml").read_text(encoding="utf-8"))
    assert dumped["dut"] == _SIM_DUT
    events = [
        json.loads(line)
        for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return result, dumped, events


def _assert_run_completed(result: dict, run_files: list[str]) -> None:
    assert result["exit_code"] == 0, result
    assert result["status"] == "completed", result
    run_dir = Path(result["run_dir"])
    for name in run_files:
        assert (run_dir / name).exists(), f"{name} 未生成: {run_dir}"
    assert json.loads((run_dir / "result.json").read_text(encoding="utf-8"))["status"] == "done"


def _of_type(events: list[dict], kind: str) -> list[dict]:
    return [event for event in events if event["type"] == kind]


@needs_memory
def test_500k_rehearsal_completes(tmp_path):
    """500k 场景原样（dwell 5.0 秒、10 帧窗、六档）：exit 0、run 目录在位、协议 completed。"""
    result, scenario, events = _rehearse("esp32_2412_bln_500k.yaml", tmp_path)

    _assert_run_completed(
        result,
        ["events.jsonl", "kpi.csv", "result.json", "monitor.csv", "recordings", "report.md"],
    )
    # 场景本体除 dut 外原样进入管线。
    assert (scenario["fs"], scenario["dwell_s"], scenario["emission_span"]) == (
        1_000_000.0,
        5.0,
        "window",
    )
    # 同信道开场事件与合成块长（0.01 秒 × 1 MHz）。
    (guard,) = _of_type(events, "channel_guard")
    assert guard["channel_note"] == "同信道"
    (start,) = _of_type(events, "protocol_start")
    assert start["n_samples"] == 10_000
    # 六档全走、判据未触发；每档 10 帧全可判、全暴露、可比。
    (stop,) = _of_type(events, "protocol_stop")
    assert (stop["status"], stop["steps_executed"]) == ("completed", 6)
    assert not _of_type(events, "tx_watchdog")
    levels = [
        event
        for event in _of_type(events, "judge_window")
        if event["level_index"] is not None
    ]
    assert [event["level_index"] for event in levels] == list(range(6))
    assert all(
        event["n_frames"] == event["n_judged"] == event["exposed_frames"] == 10
        and event["comparable"] is True
        for event in levels
    )


@needs_memory
def test_20m_rehearsal_reduced_window_completes(tmp_path, monkeypatch):
    """20m 场景的缩小预演（dwell 0.5 秒、1 帧窗、一档、看门狗上限临时调大）：口径与限界见模块头注。"""
    monkeypatch.setattr(protocol_module, "_WATCHDOG_LEVEL_S", _RELAXED_WATCHDOG["level_s"])
    monkeypatch.setattr(protocol_module, "_WATCHDOG_RUN_S", _RELAXED_WATCHDOG["run_s"])

    result, scenario, events = _rehearse(
        "esp32_2412_bln_20m.yaml",
        tmp_path,
        dwell_s=0.5,
        judge_min_samples=1,
        ladder={"max_steps": 1},
    )

    _assert_run_completed(
        result,
        ["events.jsonl", "kpi.csv", "result.json", "monitor.csv", "recordings", "report.md"],
    )
    # 发射侧参数原样：56 MHz、20 MHz；只有窗与档数被缩小。
    assert (scenario["fs"], scenario["bandwidth_hz"]) == (56_000_000.0, 20_000_000.0)
    assert scenario["dut_freq_hz"] == scenario["freq_hz"] == 2.412e9
    # 一块 IQ＝0.01 秒 × 56 MHz＝56 万样本（2^26 样本的发射护栏之内）。
    (start,) = _of_type(events, "protocol_start")
    assert start["n_samples"] == 560_000
    (stop,) = _of_type(events, "protocol_stop")
    assert (stop["status"], stop["steps_executed"]) == ("completed", 1)
    assert not _of_type(events, "tx_watchdog")
    (level,) = [
        event for event in _of_type(events, "judge_window") if event["level_index"] == 0
    ]
    assert level["n_frames"] == 1 and level["comparable"] is True
    assert os.path.isdir(Path(result["run_dir"]) / "recordings")
