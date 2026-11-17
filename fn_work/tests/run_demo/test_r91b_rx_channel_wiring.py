"""B91 补审 C2 修复回归：rx_channel 透传从 backend=='b210' 字面分支上提
到 _backend_params 通用面（freq_hz 同级）。

缺陷（修前）：rx_channel 只在字面 b210 分支注入，B91 真机轮场景全写
backend: auto（CLI auto/探测命中 B210）——键被静默丢弃，RX2（丝印）通道
全链空转（_ensure_b210_tx_gain 的 B51-C1 同型断链；B93 的 RX1 回迁方案
同样会被此断链空转）。

修后契约：
- auto/无字面 backend 场景携带 rx_channel → params 携带（工厂经
  open_b210_backend:676 消费：configure_b210_channels/StreamArgs/构造器
  三环接线）；
- 字面 b210 场景行为不变（原分支注入即等价于通用面注入）；
- sim 场景携带 rx_channel → params 携带但 open_sim_backend 只读已知键
  （params.get），零消费零扰动（实例正常打开）。
"""
from __future__ import annotations

import src.autodetect_backend.autodetect_backend as autodetect_module
from src.autodetect_backend.autodetect_backend import autodetect_backend
from src.open_sim_backend.open_sim_backend import open_sim_backend
from src.run_demo.run_demo import _backend_params


def _scenario(**overrides):
    """最小场景形状（backend 缺省 auto——B91 真机轮形态）。"""
    base = {
        "style": "tone",
        "fs": 1.0e6,
        "freq_hz": 2.476e9,
        "power_dbm": -10.0,
        "duration_s": 0.005,
    }
    base.update(overrides)
    return base


def test_rx_channel_auto_scenario_carried_in_params():
    """C2 主断言：auto 场景（无字面 backend）+ rx_channel=1 → params 携带。"""
    params = _backend_params(_scenario(rx_channel=1))
    assert params["rx_channel"] == 1


def test_rx_channel_literal_b210_unchanged():
    """字面 b210 分支等价性：注入位置上提后行为不变（含 int 形状归一）。"""
    params = _backend_params(_scenario(backend="b210", rx_channel=1))
    assert params["rx_channel"] == 1


def test_rx_channel_absent_not_injected():
    """缺省不传=丝印 RX1：无键场景 params 零增键。"""
    assert "rx_channel" not in _backend_params(_scenario())
    assert "rx_channel" not in _backend_params(_scenario(backend="b210"))


def test_rx_channel_sim_scenario_zero_perturbation():
    """sim 零扰动：场景携 rx_channel 时 params 携带该键，但 open_sim_backend
    只读已知键（params.get），实例正常打开、行为与不带该键逐属性一致。"""
    with_key = open_sim_backend(_scenario(backend="sim", rx_channel=1))
    without_key = open_sim_backend(_scenario(backend="sim"))
    assert with_key.freq_hz == without_key.freq_hz
    assert with_key.sample_rate == without_key.sample_rate
    assert with_key.tx_gain_db == without_key.tx_gain_db


def test_rx_channel_effective_b210_via_probe_hit_factory_consumes(monkeypatch):
    """端到端（真决策流）：auto 探测命中 B210 → mock 工厂收到的 params 含
    rx_channel=1（修复前此断言红——键在 _backend_params 层被丢）。"""
    captured: list = []

    def _fake_open_b210(params):
        captured.append(params)
        return object()

    monkeypatch.setattr(
        autodetect_module,
        "probe_uhd_devices",
        lambda: {"available": True, "devices": [{"product": "B210"}], "error": None},
    )
    monkeypatch.setattr(autodetect_module, "open_b210_backend", _fake_open_b210)
    backend_obj, selection = autodetect_backend(None, _backend_params(_scenario(rx_channel=1)))
    assert selection["backend"] == "b210"
    assert captured[0].get("rx_channel") == 1
    assert captured[0]["freq_hz"] == 2.476e9
