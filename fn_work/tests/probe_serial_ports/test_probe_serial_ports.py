"""probe_serial_ports 单测（R128 顶层：lines 双源判属/参数校验/单口容错——serial 源以打不开的口实证容错路径）。"""
import pytest

from src.probe_serial_ports.probe_serial_ports import probe_serial_ports

ESP_OK = "ESP,1,100,5,2,-52.5"
NRF_OK = "NRF,2,160,40,3,0"
STATUS = "[tx] seq=1 fail=0 reconnects=0 rssi=-40"


def test_lines_source_two_ports_attributed_with_evidence():
    out = probe_serial_ports(
        ports=["/dev/ttyUSB0", "/dev/ttyUSB1"],
        source="lines",
        lines={"/dev/ttyUSB0": [STATUS, ESP_OK], "/dev/ttyUSB1": [NRF_OK]},
    )
    assert [r["port"] for r in out] == ["/dev/ttyUSB0", "/dev/ttyUSB1"]
    assert out[0]["link"] == "esp32" and out[0]["reason"] == "frame_match"
    assert out[0]["evidence"] == [STATUS, ESP_OK]  # 原始行原样留档（含状态行）
    assert out[1]["link"] == "nrf24" and out[1]["evidence"] == [NRF_OK]


def test_lines_source_ports_default_sorted_keys():
    out = probe_serial_ports(
        source="lines",
        lines={"/dev/ttyUSB1": [NRF_OK], "/dev/ttyUSB0": [ESP_OK]},
    )
    assert [r["port"] for r in out] == ["/dev/ttyUSB0", "/dev/ttyUSB1"]
    assert out[0]["link"] == "esp32" and out[1]["link"] == "nrf24"


def test_unknown_reasons_no_frames_and_no_match():
    out = probe_serial_ports(
        source="lines",
        lines={"/dev/ttyA": [], "/dev/ttyB": ["noise line", STATUS]},
    )
    assert out[0] == {"port": "/dev/ttyA", "link": "unknown", "reason": "no_frames", "evidence": []}
    assert out[1]["link"] == "unknown" and out[1]["reason"] == "no_match"
    assert out[1]["evidence"] == ["noise line", STATUS]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"source": "tcp", "lines": {}},
        {"source": "lines", "lines": {}, "read_timeout_s": 0},
        {"source": "lines", "lines": {}, "max_lines": 0},
        {"source": "lines", "lines": {}, "max_lines": 2.5},
        {"source": "lines"},  # lines 缺失
        {"source": "lines", "lines": {}, "ports": ["/dev/x"]},  # 键不覆盖
    ],
)
def test_global_param_violations_raise_valueerror(kwargs):
    with pytest.raises(ValueError):
        probe_serial_ports(**kwargs)


def test_serial_source_open_failure_isolated_per_port():
    # 真实 pyserial 路径：不存在的口逐口 open 失败→unknown+open_error，不中断其余口
    out = probe_serial_ports(
        ports=["/dev/nonexistent-probe-a", "/dev/nonexistent-probe-b"],
        source="serial",
        read_timeout_s=0.2,
        max_lines=2,
    )
    assert len(out) == 2
    for r in out:
        assert r["link"] == "unknown"
        assert r["reason"].startswith("open_error: ")
        assert r["evidence"] == []
