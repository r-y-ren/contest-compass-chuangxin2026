"""R180 ESP32 场景族两件（演进轮⑭ B104，2026-11-25）：esp32_2412_bln_500k.yaml 与
esp32_2412_bln_20m.yaml 的交付物用例——两场景装载成功且 schema 零错（R180 验收①）、
关键字段逐项落位、相对模板只改声明的几处、20m 相对 500k 只差发射 fs 与带宽、非法枚举
emission_span 被拒并点名该键。只读场景文件：dut 节在这里只是 dict，本文件不把它交给
任何串口驱动（sim 预演见 tests/run_demo/test_r180_esp32_sim_rehearsal.py）。
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from src.load_scenario.load_scenario import _ENVELOPE_KEYS, load_scenario
from src.load_scenario.validate_scenario_schema import (
    ScenarioError,
    validate_scenario_schema,
)

#: 仓库内场景目录（锚定本测试文件，不依赖 pytest 的工作目录）。
_SCENARIOS_DIR = Path(__file__).resolve().parents[2] / "scenarios"
#: 模板（R190 NRF24 同信道带限噪声 window 场景）与两场景的文件名。
_TEMPLATE = "r190_nrf_cochannel_bln_window.yaml"
_NARROW = "esp32_2412_bln_500k.yaml"
_WIDE = "esp32_2412_bln_20m.yaml"
#: 两场景各自的发射采样率与带宽（Hz）——R180 原文：500 kHz bln（fs 1 MHz）与
#: 20 MHz bln（发射 fs 56 MHz）。
_CASES = {_NARROW: (1_000_000.0, 500_000.0), _WIDE: (56_000_000.0, 20_000_000.0)}
#: ESP32 WiFi 信道 1 的射频频率（Hz）——发射与被测同频即同信道。
_ESP32_CH1_HZ = 2.412e9


def _raw(name: str) -> dict:
    return yaml.safe_load((_SCENARIOS_DIR / name).read_text(encoding="utf-8"))


def _schema_errors(raw: dict) -> list:
    """validate_scenario_schema 的错误清单（信封键按装载同口径摘出）。"""
    return validate_scenario_schema(
        {key: value for key, value in raw.items() if key not in _ENVELOPE_KEYS}
    )


@pytest.mark.parametrize("name", list(_CASES))
def test_esp32_scenario_loads(name):
    path = _SCENARIOS_DIR / name
    fs_hz, bandwidth_hz = _CASES[name]

    scenario = load_scenario(str(path))

    assert _schema_errors(_raw(name)) == []
    # R180 关键字段：样式与发射参数、同信道两频、window 三键、dut 节。
    assert scenario["style"] == "bandlimited_noise"
    assert scenario["fs"] == fs_hz
    assert scenario["bandwidth_hz"] == bandwidth_hz
    assert scenario["dut_freq_hz"] == scenario["freq_hz"] == _ESP32_CH1_HZ
    # 守卫第四条款：频差 0 → 同信道注记（R180 验收③真机读数的场景侧前提）。
    assert scenario["channel_note"] == "同信道"
    assert scenario["emission_span"] == "window"
    assert scenario["dwell_s"] == 5.0
    assert scenario["record"] is True
    dut = scenario["dut"]
    assert dut["source"] == "esp32"
    assert dut["link_ready_timeout_s"] == 20
    serial = dut["serial_config"]
    assert serial["baud"] == 115200
    assert isinstance(serial["port"], str) and serial["port"].startswith("/dev/")


@pytest.mark.parametrize(
    "name, changed",
    [
        (_NARROW, {"freq_hz", "dut_freq_hz", "bandwidth_hz", "dut"}),
        (_WIDE, {"fs", "freq_hz", "dut_freq_hz", "bandwidth_hz", "dut"}),
    ],
)
def test_scenarios_stay_with_template_except_declared_keys(name, changed):
    """相对模板只改声明的几处（500k：频率两键、带宽、dut 节；20m 另加发射 fs），
    其余键（power_dbm／duration_s／judge_per_threshold／baseline_samples／rx_channel 等）
    逐字沿模板。"""
    raw, template = _raw(name), _raw(_TEMPLATE)

    differing = {key for key in set(raw) | set(template) if raw.get(key) != template.get(key)}

    assert differing == changed


def test_20m_differs_from_500k_only_in_fs_and_bandwidth():
    narrow, wide = _raw(_NARROW), _raw(_WIDE)

    differing = {key for key in set(narrow) | set(wide) if narrow.get(key) != wide.get(key)}

    assert differing == {"fs", "bandwidth_hz"}
    assert wide["dut"] == narrow["dut"]  # dut 节逐字相同（同一条链路）


@pytest.mark.parametrize("name", list(_CASES))
def test_invalid_emission_span_rejected(tmp_path, name):
    text = (_SCENARIOS_DIR / name).read_text(encoding="utf-8")
    assert text.count("emission_span: window\n") == 1  # 下面的替换确实落在该键上
    bad = tmp_path / name
    bad.write_text(
        text.replace("emission_span: window", "emission_span: foo"), encoding="utf-8"
    )

    errors = _schema_errors(yaml.safe_load(bad.read_text(encoding="utf-8")))

    # 只报枚举错一条、点名该键并带实际值（白名单外不叠报窗长检查）。
    assert len(errors) == 1
    assert "emission_span" in errors[0] and "'foo'" in errors[0]
    with pytest.raises(ScenarioError) as excinfo:
        load_scenario(str(bad))
    assert "emission_span" in str(excinfo.value)
