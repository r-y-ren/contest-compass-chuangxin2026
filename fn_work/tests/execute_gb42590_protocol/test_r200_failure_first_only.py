"""失效仅首次触发登记的用例（演进轮⑭ B101，R200；2026-11-25）。

R200：功率阶梯不再失效即停——判据触发后继续扫描到计划末档。判据回调（_make_failure_cb）
此后每档都会被征询，state['failure'] 只在首次触发时登记（此前每档覆写——早停之下恰等于
首次，全程扫描后会把首个超阈档换成最后一个触发档）；回调返回值仍逐档如实报 failed。

全部直调判据回调（burst 模式），不经协议与阶梯；帧流是脚本化对象。数法：档序号自 0 起
——“第 3 档”＝档序号 2。无硬件：两个串口驱动与 sim 驱动名打成「一调即败」的哨兵（本机
串口设备在线，任何路径都不得走到真驱动）；发射区间状态是模块级单一状态，用例之间经
autouse fixture 在锁内置回 None。
"""
from __future__ import annotations

import math

import pytest

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import _make_failure_cb
from src.shared import record_emission_span as span_module

#: 阶梯档数（档序号 0–4：第 1–5 档）。
_LEVELS = 5
#: 每档判据窗帧数（帧数口径门槛 ceil(0.8 × 3)＝3：三帧全可判才可比）。
_MIN_SAMPLES = 3
#: 各档的帧读数（per_raw）：第 3 档（档序号 2）与第 4 档（档序号 3）超阈且读数不同——
#: 0.5 与 0.9 用来区分「首个触发档」与「最后一个触发档」；其余档不超阈。
_LEVEL_PER = (0.0, 0.0, 0.5, 0.9, 0.0)
#: 失效判据阈值。
_THRESHOLD = 0.10
#: 判据回调的返回键集（B99 起四键）。
_CB_KEYS = {"failed", "detail", "comparable", "incomparable_reason"}


@pytest.fixture(autouse=True)
def _clean_span():
    """每例前后在锁内把发射区间状态置回 None（模块级单一状态，避免用例间串状态）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


@pytest.fixture(autouse=True)
def no_serial_driver(monkeypatch):
    """串口驱动禁手令：协议模块名字空间里的 drive_esp32_link / drive_nrf24_link /
    simulate_link_degradation 换成「一调即败」的哨兵——任何路径都不该走到真驱动。"""

    def _forbidden(*args, **kwargs):
        raise AssertionError("测试不得打开串口：真串口驱动被调用")

    monkeypatch.setattr(protocol_module, "drive_esp32_link", _forbidden)
    monkeypatch.setattr(protocol_module, "drive_nrf24_link", _forbidden)
    monkeypatch.setattr(
        protocol_module, "simulate_link_degradation", _forbidden
    )


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _frame(per_raw: float, seq: int) -> dict:
    """真串口链口径判据帧（per_raw 直给＋该帧增量原值）。"""
    return {
        "timestamp_ms": 1000.0 * seq,
        "seq": seq,
        "per_raw": per_raw,
        "sent_delta": 10,
        "lost_delta": int(round(10 * per_raw)),
    }


def _frames(level_per=_LEVEL_PER) -> list[dict]:
    """按档铺平的帧流：每档 _MIN_SAMPLES 帧、读数取该档的 per。"""
    seq = 0
    frames: list[dict] = []
    for per in level_per:
        for _ in range(_MIN_SAMPLES):
            frames.append(_frame(per, seq))
            seq += 1
    return frames


def _state(frames: list[dict], *, min_judged: int | None) -> dict:
    """直调判据回调的状态：burst 模式（缺 emission_mode 键）。min_judged 为 None＝sim
    样本数口径；给值＝真串口链帧数口径。"""
    return {
        "dut_iter": iter(frames),
        "source": "nrf24",
        "min_samples": _MIN_SAMPLES,
        "threshold": _THRESHOLD,
        "failure": None,
        "kpi_rows": [],
        "kpi_sink": None,
        "level_handle": None,
        "tap_tick": None,
        "run_dir": None,
        "min_judged": min_judged,
        "comparable_levels": 0,
    }


def _record(step: int) -> dict:
    return {"step": step, "target_db": -25.0 + 5.0 * step}


@pytest.mark.parametrize(
    "min_judged",
    [None, math.ceil(0.8 * _MIN_SAMPLES)],
    ids=["sample-basis", "frame-basis"],
)
def test_r200_cb_keeps_first_failure_when_later_levels_also_exceed(min_judged):
    """第 3 档（档序号 2）与第 4 档（档序号 3）都超阈、第 5 档（档序号 4）不超阈：第 4 档
    判定之后 state['failure'] 仍是第 3 档的（step==2、读数 0.5——不是第 4 档的 0.9）；两档
    回调返回值 failed 都是 True；第 5 档不超阈时 failure 不被清掉。"""
    state = _state(_frames(), min_judged=min_judged)
    cb = _make_failure_cb(state)

    assert cb(_record(0))["failed"] is False
    assert state["failure"] is None  # 第 1 档未超阈：不登记
    assert cb(_record(1))["failed"] is False
    assert state["failure"] is None

    third = cb(_record(2))
    assert third["failed"] is True
    assert state["failure"]["record"]["step"] == 2
    assert state["failure"]["per_result"]["per"] == pytest.approx(0.5)

    fourth = cb(_record(3))
    assert fourth["failed"] is True
    assert state["failure"]["record"]["step"] == 2  # 仍是第 3 档的序号
    assert state["failure"]["per_result"]["per"] == pytest.approx(0.5)  # 读数也是

    fifth = cb(_record(4))
    assert fifth["failed"] is False
    assert state["failure"] is not None  # 不超阈的档不清掉已登记的失效
    assert state["failure"]["record"]["step"] == 2


def test_r200_cb_return_shape_and_per_level_readings_are_truthful():
    """回调返回值逐档如实：键集四键；failed 与 comparable 逐档取该档判定的值（第 4 档
    报的是它自己的读数 0.9，不被已登记的首个触发档改写）；可比档计数照常累加；每档的
    归一行都落进 state['kpi_rows']。"""
    state = _state(_frames(), min_judged=None)
    cb = _make_failure_cb(state)

    verdicts = [cb(_record(step)) for step in range(_LEVELS)]

    assert [set(verdict) for verdict in verdicts] == [_CB_KEYS] * _LEVELS
    assert [verdict["failed"] for verdict in verdicts] == [
        False,
        False,
        True,
        True,
        False,
    ]
    assert all(verdict["comparable"] is True for verdict in verdicts)
    assert all(verdict["incomparable_reason"] is None for verdict in verdicts)
    # 可比档的读数不随回调暴露（四键里没有 per）——以落账行核对该档读数如实：
    # 第 4 档那三行 judge_per 都是 0.9。
    rows = state["kpi_rows"]
    assert len(rows) == _LEVELS * _MIN_SAMPLES
    fourth_rows = rows[3 * _MIN_SAMPLES : 4 * _MIN_SAMPLES]
    assert [row["judge_per"] for row in fourth_rows] == [pytest.approx(0.9)] * _MIN_SAMPLES
    assert state["comparable_levels"] == _LEVELS
    # 已登记的是第 3 档（首个触发档），不是第 4 档。
    assert state["failure"]["record"]["step"] == 2
    assert state["failure"]["per_result"]["per"] == pytest.approx(0.5)


@pytest.mark.parametrize(
    "first, last",
    [(0, 4), (1, 4), (2, 4), (3, 4), (4, 4), (2, 3)],
)
def test_r200_cb_first_triggering_level_is_kept_wherever_it_is(first, last):
    """首个触发档在任意位置（含档序号 0——判 None 不判真值）都不被后来触发档顶上：
    第 first 至第 last 档（含）超阈，读数逐档递增（0.2、0.4、0.6 …），登记的恒是第 first
    档的序号与读数；其后的档不超阈。"""
    level_per = [
        0.2 * (index - first + 1) if first <= index <= last else 0.0
        for index in range(_LEVELS)
    ]
    state = _state(_frames(level_per), min_judged=None)
    cb = _make_failure_cb(state)

    verdicts = [cb(_record(step)) for step in range(_LEVELS)]

    assert [verdict["failed"] for verdict in verdicts] == [
        first <= step <= last for step in range(_LEVELS)
    ]
    assert state["failure"]["record"]["step"] == first
    assert state["failure"]["per_result"]["per"] == pytest.approx(level_per[first])
    if last + 1 < _LEVELS:
        assert state["failure"]["record"]["step"] == first  # 末段不超阈的档不清掉


def test_r200_cb_incomparable_levels_never_register_or_clear_failure():
    """可判帧不足的档（帧数口径门槛未过）不参与失效判定：可判帧只有 1 帧且读数超阈的
    档 comparable=False、failed=False、不登记；它排在首个触发档之前与之后都不改变已登记
    的失效（不被登记、也不被清掉）。"""
    frames = []
    # 第 1 档：可判 1 帧（超阈读数）＋2 帧 counter_reset（不可判）——门槛未过。
    frames += [_frame(0.9, len(frames))]
    for _ in range(_MIN_SAMPLES - 1):
        reset = _frame(0.0, len(frames))
        reset["per_raw"] = None
        reset["per_note"] = "counter_reset"
        frames.append(reset)
    # 第 2 档：三帧超阈——首个触发档。
    frames += [_frame(0.5, len(frames)) for _ in range(_MIN_SAMPLES)]
    # 第 3 档：同第 1 档（可判 1 帧超阈读数）——门槛未过。
    frames += [_frame(0.9, len(frames))]
    for _ in range(_MIN_SAMPLES - 1):
        reset = _frame(0.0, len(frames))
        reset["per_raw"] = None
        reset["per_note"] = "counter_reset"
        frames.append(reset)
    state = _state(frames, min_judged=math.ceil(0.8 * _MIN_SAMPLES))
    cb = _make_failure_cb(state)

    first = cb(_record(0))
    assert first["failed"] is False and first["comparable"] is False
    assert first["incomparable_reason"] == "insufficient_judged_frames"
    assert state["failure"] is None

    second = cb(_record(1))
    assert second["failed"] is True and second["comparable"] is True
    assert state["failure"]["record"]["step"] == 1

    third = cb(_record(2))
    assert third["failed"] is False and third["comparable"] is False
    assert state["failure"]["record"]["step"] == 1  # 既不登记、也不清掉


def test_r200_cb_never_exceeding_leaves_failure_unset():
    """从未超阈：各档 failed=False，state['failure'] 自始至终是 None。"""
    state = _state(
        _frames([0.0] * _LEVELS), min_judged=math.ceil(0.8 * _MIN_SAMPLES)
    )
    cb = _make_failure_cb(state)

    for step in range(_LEVELS):
        assert cb(_record(step))["failed"] is False
        assert state["failure"] is None


def test_r200_cb_registered_record_is_a_copy_and_keeps_its_own_values():
    """登记的档记录是判据回调入参的副本（调用方之后改写档记录不影响已登记的失效）；
    之后各档再触发时不重建、不替换已登记的那个字典（对象同一）。"""
    state = _state(_frames(), min_judged=None)
    cb = _make_failure_cb(state)
    assert cb(_record(0))["failed"] is False
    assert cb(_record(1))["failed"] is False  # 按序走到首个触发档（帧流按档铺）

    third_record = _record(2)
    assert cb(third_record)["failed"] is True
    registered = state["failure"]
    third_record["step"] = 99  # 调用方改写档记录
    assert registered["record"]["step"] == 2
    assert registered["record"] is not third_record

    assert cb(_record(3))["failed"] is True
    assert state["failure"] is registered  # 未被替换


def test_r200_cb_exactly_at_threshold_counts_as_failure_for_first_only():
    """判据阈值按字面：可判帧读数均值恰等阈值（0.10）即触发；首个触发档的登记口径
    不因触发方式不同而变——恰等阈值的档在前、明显超阈的档在后，登记前者。"""
    frames = (
        [_frame(0.10, index) for index in range(_MIN_SAMPLES)]  # 第 1 档：恰等阈值
        + [_frame(0.10, _MIN_SAMPLES + index) for index in range(_MIN_SAMPLES)]
        + [_frame(0.70, 2 * _MIN_SAMPLES + index) for index in range(_MIN_SAMPLES)]
    )
    state = _state(frames, min_judged=math.ceil(0.8 * _MIN_SAMPLES))
    cb = _make_failure_cb(state)

    assert cb(_record(0))["failed"] is True
    assert state["failure"]["record"]["step"] == 0
    assert cb(_record(1))["failed"] is True
    assert state["failure"]["record"]["step"] == 0
    assert cb(_record(2))["failed"] is True
    assert state["failure"]["record"]["step"] == 0
    assert state["failure"]["per_result"]["per"] == pytest.approx(0.10)
