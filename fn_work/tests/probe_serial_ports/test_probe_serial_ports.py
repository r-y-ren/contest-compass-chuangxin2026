"""probe_serial_ports 单测（R128 顶层：lines 双源判属/参数校验/单口容错——serial 源以打不开的口实证容错路径）。"""
import pytest

from src.probe_serial_ports.probe_serial_ports import probe_serial_ports, resolve_dut_serial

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


# ---- B68 修订轮（对抗 6 Minor 修复面）----


def test_read_phase_exception_isolated_with_partial_evidence(monkeypatch):
    """D3：听窗读期异常（如设备中途拔出）→该口 read_error+已收行留档，其余口照常。"""
    import serial as pyserial

    class FakeSerial:
        def __init__(self, port=None, **kw):
            self.port = port
            self.timeout = kw.get("timeout")
            self.n = 0
        def open(self):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        @property
        def in_waiting(self):
            return 1
        def read(self, n=1):
            if self.port == "/dev/flaky":
                if self.n < 2:
                    self.n += 1
                    return b"ESP,1,100,5,2,-52.5\r\n"
                raise pyserial.SerialException("device disconnected mid-window")
            if self.n == 0:
                self.n += 1
                return b"NRF,2,160,40,3,0\r\n"
            return b""  # 听窗耗尽

    monkeypatch.setattr(pyserial, "Serial", FakeSerial)
    out = probe_serial_ports(ports=["/dev/flaky", "/dev/steady"], source="serial",
                             read_timeout_s=0.5, max_lines=5)
    assert out[0]["link"] == "unknown"
    assert out[0]["reason"].startswith("read_error: SerialException")
    assert out[0]["evidence"] == ["ESP,1,100,5,2,-52.5\r\n", "ESP,1,100,5,2,-52.5\r\n"]  # 已收行留档
    assert out[1]["link"] == "nrf24"  # 其余口不受读期异常影响
    assert out[1]["reason"] == "frame_match"


def test_open_error_branch_distinguishes_missing_pyserial(monkeypatch):
    """B2：pyserial 未安装分支与真打不开分支可区分。"""
    import sys
    monkeypatch.setitem(sys.modules, "serial", None)
    out = probe_serial_ports(ports=["/dev/whatever"], source="serial", read_timeout_s=0.2)
    assert out[0]["reason"] == "open_error: pyserial 未安装（pip install pyserial）"


def test_open_error_branch_real_serial_exception_names_type():
    """B2 补：真实 pyserial 路径的 open_error 带异常类型名（非安装提示分支）。"""
    out = probe_serial_ports(ports=["/dev/nonexistent-real-branch"], source="serial", read_timeout_s=0.2)
    assert out[0]["reason"].startswith("open_error: SerialException")


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), 0, "3"])
def test_read_timeout_non_finite_or_non_numeric_rejected(bad):
    """A4：NaN/inf/非数值拒收（全库非有限拒口径对齐）。"""
    with pytest.raises(ValueError):
        probe_serial_ports(source="lines", lines={}, read_timeout_s=bad)


def test_max_lines_bool_rejected():
    """A4：bool 是 int 子类但不算正整数。"""
    with pytest.raises(ValueError):
        probe_serial_ports(source="lines", lines={}, max_lines=True)


def test_no_newline_flood_bounded_by_deadline(monkeypatch):
    """B69 现场修复回归：连续无换行字节洪泛（open 复位 bootloader 乱码形态）
    不得绕过听窗 deadline——readline 语义下会永久阻塞，修复后按窗截断。"""
    import time as _time
    import serial as pyserial

    class FloodSerial:
        def __init__(self, **kw):
            self.timeout = kw.get("timeout")
            self.port = None
            self.rts = None
            self.dtr = None
        def open(self):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        @property
        def in_waiting(self):
            return 64
        def read(self, n=1):
            return b"\xf0pp\x8c\xf0\x80\x0c\x0c\x8c|" * 4  # 永远有数据、永无换行

    monkeypatch.setattr(pyserial, "Serial", FloodSerial)
    t0 = _time.monotonic()
    out = probe_serial_ports(ports=["/dev/flood"], source="serial", read_timeout_s=0.3, max_lines=20)
    elapsed = _time.monotonic() - t0
    assert elapsed < 2.0, f"deadline 被绕过: {elapsed:.2f}s"
    assert out[0]["link"] == "unknown"
    assert out[0]["reason"] == "no_match"
    assert len(out[0]["evidence"]) == 1  # 窗尾残行原样留档


def test_open_is_nonintrusive_no_dtr_rts(monkeypatch):
    """B69 现场修复：打开不断言 DTR/RTS——防 ESP32 自动复位电路被触发。"""
    import serial as pyserial
    seen = {}

    class RecordingSerial:
        def __init__(self, **kw):
            seen.update(kw)
            self.port = None
            self.rts = True
            self.dtr = True
        def open(self):
            seen["open_rts"] = self.rts
            seen["open_dtr"] = self.dtr
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        @property
        def in_waiting(self):
            return 0
        def read(self, n=1):
            return b""

    monkeypatch.setattr(pyserial, "Serial", RecordingSerial)
    probe_serial_ports(ports=["/dev/rec"], source="serial", read_timeout_s=0.1)
    assert seen.get("open_rts") is False and seen.get("open_dtr") is False


def test_resolve_dut_serial_replaces_stale_port():
    """听窗认出的口与场景来源一致时，改用该口，不再守着写死的 ttyUSB1。"""
    dut = {
        "source": "nrf24",
        "serial_config": {"port": "/dev/ttyUSB1", "baud": 115200},
    }
    rows = [
        {"port": "/dev/ttyUSB0", "link": "nrf24", "reason": "frame_match"},
        {"port": "/dev/ttyUSB1", "link": "unknown", "reason": "no_frames"},
    ]
    resolved = resolve_dut_serial(dut, probe_rows=rows)
    assert resolved["serial_config"]["port"] == "/dev/ttyUSB0"
    assert resolved["serial_config"]["baud"] == 115200
    assert resolved["serial_resolution"]["resolution"] == "detected"
    assert dut["serial_config"]["port"] == "/dev/ttyUSB1"


def test_resolve_dut_serial_keeps_configured_port_when_it_still_matches():
    dut = {"source": "esp32", "serial_config": {"port": "/dev/ttyUSB1"}}
    rows = [
        {"port": "/dev/ttyUSB0", "link": "esp32"},
        {"port": "/dev/ttyUSB1", "link": "esp32"},
    ]
    resolved = resolve_dut_serial(dut, probe_rows=rows)
    assert resolved["serial_config"]["port"] == "/dev/ttyUSB1"
    assert resolved["serial_resolution"]["resolution"] == "kept"


def test_resolve_dut_serial_skips_lines_and_sim():
    lines = {"source": "nrf24", "serial_config": {"source": "lines", "port": "/dev/ttyUSB1"}}
    assert resolve_dut_serial(lines, probe_rows=[]) is lines
    sim = {"source": "sim"}
    assert resolve_dut_serial(sim, probe_rows=[]) is sim


def test_resolve_dut_serial_rejects_when_nothing_matches_and_port_is_gone():
    dut = {"source": "nrf24", "serial_config": {"port": "/dev/ttyUSB1-not-real"}}
    with pytest.raises(ValueError, match="未找到 nrf24"):
        resolve_dut_serial(
            dut,
            probe_rows=[{"port": "/dev/ttyUSB0", "link": "unknown", "reason": "no_frames"}],
        )
