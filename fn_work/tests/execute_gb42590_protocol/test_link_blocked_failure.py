"""D1① 阻断失效（link_blocked）单测——2026-11-26 用户批准。

真串口链帧数口径：判据窗已凑满（n_frames≥min_samples）且可判帧为零（整档零接收／
包增量全空）→ failed=True、basis=link_blocked、PER 不适用；可判帧够时仍走 PER 阈值。
直调 _make_failure_cb（burst），帧流脚本化——形态照 test_r200_failure_first_only。
"""
from __future__ import annotations

import math

import pytest

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import _make_failure_cb
from src.shared import record_emission_span as span_module

_MIN_SAMPLES = 10
_MIN_JUDGED = math.ceil(0.8 * _MIN_SAMPLES)  # 8
_THRESHOLD = 0.10
_CB_KEYS = {"failed", "detail", "comparable", "incomparable_reason"}


@pytest.fixture(autouse=True)
def _clean_span():
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


@pytest.fixture(autouse=True)
def no_serial_driver(monkeypatch):
    def _forbidden(*args, **kwargs):
        raise AssertionError("测试不得打开串口：真串口驱动被调用")

    monkeypatch.setattr(protocol_module, "drive_esp32_link", _forbidden)
    monkeypatch.setattr(protocol_module, "drive_nrf24_link", _forbidden)
    monkeypatch.setattr(protocol_module, "simulate_link_degradation", _forbidden)


def _no_delta_frame(seq: int) -> dict:
    """整档零接收帧：per_raw=None（no_delta）→ normalize 后 judge_per=None。"""
    return {
        "timestamp_ms": 1000.0 * seq,
        "seq": seq,
        "per_raw": None,
        "per_note": "no_delta",
        "sent_delta": 0,
        "lost_delta": 0,
    }


def _judged_frame(per_raw: float, seq: int) -> dict:
    """可判帧（带包增量）。"""
    return {
        "timestamp_ms": 1000.0 * seq,
        "seq": seq,
        "per_raw": per_raw,
        "sent_delta": 10,
        "lost_delta": int(round(10 * per_raw)),
    }


def _state(frames: list[dict]) -> dict:
    return {
        "dut_iter": iter(frames),
        "source": "esp32",
        "min_samples": _MIN_SAMPLES,
        "threshold": _THRESHOLD,
        "failure": None,
        "kpi_rows": [],
        "kpi_sink": None,
        "level_handle": None,
        "tap_tick": None,
        "run_dir": None,
        "min_judged": _MIN_JUDGED,
        "comparable_levels": 0,
    }


def _record(step: int = 0) -> dict:
    return {
        "step": step,
        "target_db": -25.0 + 5.0 * step,
        "achieved_db": 25.0 - 5.0 * step,
    }


def test_full_window_zero_judged_is_link_blocked_failure():
    """满窗（10 帧）且全部 no_delta（n_judged=0）→ 阻断失效。"""
    frames = [_no_delta_frame(i) for i in range(_MIN_SAMPLES)]
    state = _state(frames)
    cb = _make_failure_cb(state)

    verdict = cb(_record(2))

    assert set(verdict) == _CB_KEYS
    assert verdict["failed"] is True
    assert verdict["comparable"] is False
    assert verdict["incomparable_reason"] == "link_blocked"
    assert "link_blocked" in verdict["detail"]
    assert "阻断" in verdict["detail"] or "零接收" in verdict["detail"]
    assert state["failure"] is not None
    assert state["failure"]["record"]["step"] == 2
    assert state["failure"]["verdict"]["basis"] == "link_blocked"
    assert state["failure"]["verdict"]["per"] is None
    assert state["failure"]["verdict"]["failed"] is True
    assert state["failure"]["verdict"]["n_total"] == _MIN_SAMPLES
    assert state["comparable_levels"] == 0


def test_enough_judged_frames_still_uses_per_threshold():
    """可判帧够门槛：健康窗不失效；超阈窗按 PER 阈值失效（非 link_blocked）。"""
    healthy = [_judged_frame(0.0, i) for i in range(_MIN_SAMPLES)]
    degraded = [_judged_frame(0.5, _MIN_SAMPLES + i) for i in range(_MIN_SAMPLES)]
    state = _state(healthy + degraded)
    cb = _make_failure_cb(state)

    ok = cb(_record(0))
    assert ok["failed"] is False
    assert ok["comparable"] is True
    assert ok["incomparable_reason"] is None
    assert state["failure"] is None

    bad = cb(_record(1))
    assert bad["failed"] is True
    assert bad["comparable"] is True
    assert bad["incomparable_reason"] is None
    assert state["failure"]["verdict"]["basis"] == "per_threshold"
    assert state["failure"]["verdict"]["per"] == pytest.approx(0.5)
    assert state["failure"]["record"]["step"] == 1


def test_partial_judged_below_min_low_wilson_still_insufficient_not_blocked():
    """重度缺帧（1 < min_judged）但残留样本 PER 的 95% Wilson 下界未过阈 → 仍 insufficient。"""
    frames = [_judged_frame(0.2, 0)] + [
        _no_delta_frame(i) for i in range(1, _MIN_SAMPLES)
    ]
    state = _state(frames)
    cb = _make_failure_cb(state)

    verdict = cb(_record(0))

    assert verdict["failed"] is False
    assert verdict["comparable"] is False
    assert verdict["incomparable_reason"] == "insufficient_judged_frames"
    assert state["failure"] is None


def test_severe_no_delta_blackout_with_high_wilson_lo_is_partial_link_blocked():
    """重度 no_delta 黑障（no_delta≥min_judged）且残留可判帧 95% Wilson 下界 > 阈值 → partial_link_blocked。"""
    frames = [_judged_frame(0.8, 0), _judged_frame(0.8, 1)] + [
        _no_delta_frame(i) for i in range(2, _MIN_SAMPLES)
    ]
    state = _state(frames)
    cb = _make_failure_cb(state)

    verdict = cb(_record(2))

    assert set(verdict) == _CB_KEYS
    assert verdict["failed"] is True
    assert verdict["comparable"] is False
    assert verdict["incomparable_reason"] == "partial_link_blocked"
    assert "partial_link_blocked" in verdict["detail"]
    assert state["failure"] is not None
    assert state["failure"]["record"]["step"] == 2
    assert state["failure"]["verdict"]["basis"] == "partial_link_blocked"
    assert state["failure"]["verdict"]["per"] == pytest.approx(0.8)


def test_link_blocked_registers_only_first_blocked_level():
    """两档连续整档零接收：仅首档登记 failure（R200 首次口径）。"""
    frames = [_no_delta_frame(i) for i in range(2 * _MIN_SAMPLES)]
    state = _state(frames)
    cb = _make_failure_cb(state)

    first = cb(_record(1))
    second = cb(_record(3))

    assert first["failed"] is True and second["failed"] is True
    assert state["failure"]["record"]["step"] == 1
    assert state["failure"]["verdict"]["basis"] == "link_blocked"
