"""dut.link_ready_timeout_s 读取与校验的用例（演进轮⑭ B101，R181；2026-11-25）。

前半直调模块内叶 _link_ready_timeout_s：缺省 20.0（ctx 无 dut／dut 非 dict／dut 无键）、
正有限数与数字串放行（返回 float）、非正／NaN／inf／bool／非数字／其他类型／天文 int
一律 ProtocolError（消息点名 dut.link_ready_timeout_s、带收到的值）、只读无副作用、
除 ProtocolError 外不抛。
后半直调 _open_dut_source：选源之前先校验——非法值下 sim 生成器与两个串口驱动都不被
触碰、ctx 不写 dut_serial_stream；合法值下三种源的既有行为不变（sim 返回真生成器、
esp32／nrf24 经驱动假件返回流并写回共享实例、ctx 已有共享实例原样复用）；dut 非 dict
的既有文案不变；返回恒为二元组。

无硬件：协议模块名字空间里的 simulate_link_degradation／drive_esp32_link／
drive_nrf24_link 由 autouse 禁手令换成「一调即败」的哨兵——需要假件的用例再显式换成
带调用记录的假件（或真 sim 生成器）；任何路径都不得走到真串口驱动（本机串口设备在线，
开串口会让板子复位）。不跑协议主流程（另批承载）。
"""
from __future__ import annotations

import copy
import inspect
from itertools import islice

import pytest

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    ProtocolError,
    _link_ready_timeout_s,
    _open_dut_source,
)
from src.simulate_link_degradation.simulate_link_degradation import (
    simulate_link_degradation,
)

#: 场景里不可能存在的串口名：驱动名已被假件顶替，这里只是兜底——即便禁手令被破坏，
#: 真驱动也开不了任何在线设备（节点不存在即报错，不会让板子复位）。
_NEVER_PORT = "/dev/null-b101-never-opened"
_KEY = "link_ready_timeout_s"
_NAME = "dut.link_ready_timeout_s"

#: 非法值全集（任务点名的 13 个在前，其余为口径里写到、点名清单未列的同类）。
_BAD_VALUES = [
    pytest.param("0", id="str0"),
    pytest.param("-1", id="str-neg"),
    pytest.param("abc", id="str-abc"),
    pytest.param("nan", id="str-nan"),
    pytest.param("inf", id="str-inf"),
    pytest.param(True, id="True"),
    pytest.param(None, id="None"),
    pytest.param([], id="list"),
    pytest.param({}, id="dict"),
    pytest.param(0, id="int0"),
    pytest.param(-1, id="int-neg"),
    pytest.param(float("nan"), id="float-nan"),
    pytest.param(10**400, id="huge-int"),
    pytest.param(False, id="False"),
    pytest.param(0.0, id="float0"),
    pytest.param(-0.0, id="float-neg0"),
    pytest.param(float("inf"), id="float-inf"),
    pytest.param(-float("inf"), id="float-neg-inf"),
    pytest.param("0.0", id="str-float0"),
    pytest.param("-1.5", id="str-float-neg"),
    pytest.param(" nan ", id="str-nan-spaced"),
    pytest.param(" inf ", id="str-inf-spaced"),
    pytest.param("1e400", id="str-overflow-to-inf"),
    pytest.param("", id="str-empty"),
    pytest.param("  ", id="str-blank"),
    pytest.param([20], id="list20"),
    pytest.param({"s": 20}, id="dict20"),
    pytest.param((20,), id="tuple20"),
    pytest.param(20 + 0j, id="complex"),
]

#: 合法值全集：数值与数字串（strip 后按 float() 解析）。
_OK_VALUES = [
    pytest.param(20, 20.0, id="int20"),
    pytest.param(20.0, 20.0, id="float20"),
    pytest.param(0.5, 0.5, id="half"),
    pytest.param(120, 120.0, id="int120"),
    pytest.param(1e-3, 1e-3, id="milli"),
    pytest.param(1e300, 1e300, id="huge-but-finite"),
    pytest.param("20", 20.0, id="str20"),
    pytest.param(" 20 ", 20.0, id="str-spaced"),
    pytest.param("2e1", 20.0, id="str-exp"),
    pytest.param("0.5", 0.5, id="str-half"),
    pytest.param("\t30\n", 30.0, id="str-tab-newline"),
]


# ---------------------------------------------------------------------------
# 夹具与假件
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def no_real_sources(monkeypatch):
    """禁手令：协议模块名字空间里的 sim 生成器与两个串口驱动名换成「一调即败」的
    哨兵——需要假件的用例再经 _stub_sim／_stub_driver 显式换成带调用记录的假件
    （任何路径都不得走到真驱动；本机串口设备在线，开串口会让板子复位）。"""

    def _forbidden(*args, **kwargs):
        raise AssertionError("测试不得触碰真源：真 sim 生成器或真串口驱动被调用")

    monkeypatch.setattr(protocol_module, "simulate_link_degradation", _forbidden)
    monkeypatch.setattr(protocol_module, "drive_esp32_link", _forbidden)
    monkeypatch.setattr(protocol_module, "drive_nrf24_link", _forbidden)


def _stub_sim(monkeypatch) -> list[dict]:
    """sim 生成器换成带调用记录的假件：返回脚本化样本迭代器，调用逐次入账。"""
    calls: list[dict] = []

    def _fake(events, **kwargs):
        calls.append({"events": events, "kwargs": kwargs})
        return iter([{"link": "sim", "seq": 0, "sent": 10, "err": 0}])

    monkeypatch.setattr(protocol_module, "simulate_link_degradation", _fake)
    return calls


def _stub_driver(monkeypatch, name: str) -> list[dict]:
    """一个串口驱动名换成带调用记录的假件：返回脚本化帧流，调用逐次入账
    （入参形状同真驱动：(serial_config, ctx)）。"""
    calls: list[dict] = []
    label = "esp32" if name == "drive_esp32_link" else "nrf24"

    def _fake(serial_config, ctx=None):
        calls.append({"serial_config": serial_config, "ctx": ctx})
        return iter([{"link": label, "seq": 1, "sent": 40, "err": 0}])

    monkeypatch.setattr(protocol_module, name, _fake)
    return calls


def _stub_both_drivers(monkeypatch) -> dict[str, list[dict]]:
    """两个串口驱动名都换成带调用记录的假件（断言「谁都没被调」时要两份账）。"""
    return {
        "esp32": _stub_driver(monkeypatch, "drive_esp32_link"),
        "nrf24": _stub_driver(monkeypatch, "drive_nrf24_link"),
    }


def _sim_ctx() -> dict:
    """sim 源上下文：事件源回落 dut['events']（jsr_db 直给，每事件一样本）。"""
    return {
        "dut": {
            "source": "sim",
            "events": [
                {"type": "power_step", "jsr_db": -100.0, "ts": float(index)}
                for index in range(6)
            ],
            "samples_per_event": 1,
        },
        "run_dir": "/tmp/unused-b101",
    }


def _link_ctx(source: str) -> dict:
    """真串口链形态的上下文（serial_config 在位；驱动名一律是假件，不开串口）。"""
    return {
        "dut": {
            "source": source,
            "serial_config": {"source": "serial", "port": _NEVER_PORT},
        },
        "run_dir": "/tmp/unused-b101",
    }


def _with_timeout(ctx: dict, value: object) -> dict:
    """就地给 ctx['dut'] 放上 link_ready_timeout_s（键在位）。"""
    ctx["dut"][_KEY] = value
    return ctx


def _assert_rejected(call, value: object) -> str:
    """断言 call 抛 ProtocolError，消息点名 dut.link_ready_timeout_s、带收到的值
    repr；返回消息原文。"""
    with pytest.raises(ProtocolError) as excinfo:
        call()
    message = str(excinfo.value)
    assert _NAME in message
    assert repr(value) in message
    return message


# ---------------------------------------------------------------------------
# ① 叶 _link_ready_timeout_s：缺省
# ---------------------------------------------------------------------------
def test_leaf_default_when_ctx_has_no_dut():
    """缺 dut（ctx 无 'dut' 键）→ 缺省 20.0，且与模块常量同值。"""
    assert _link_ready_timeout_s({}) == 20.0
    assert _link_ready_timeout_s({}) == protocol_module._DEFAULT_LINK_READY_TIMEOUT_S


@pytest.mark.parametrize("dut", [None, "esp32", ["esp32"], 3], ids=repr)
def test_leaf_default_when_dut_not_dict(dut):
    """dut 非 dict → 缺省 20.0（容器形状错归 _open_dut_source 报，本叶不抛）。"""
    assert _link_ready_timeout_s({"dut": dut}) == 20.0


@pytest.mark.parametrize(
    "dut",
    [
        pytest.param({}, id="empty"),
        pytest.param({"source": "nrf24", "port": _NEVER_PORT}, id="nrf24"),
        pytest.param({"source": "esp32", "serial_config": {"port": _NEVER_PORT}}, id="esp32"),
        pytest.param({"source": "sim", "events": []}, id="sim"),
        pytest.param({"link_ready_timeout_s_extra": 5}, id="lookalike-key"),
    ],
)
def test_leaf_default_when_key_absent(dut):
    """dut 为 dict 但不含该键（既有场景形态）→ 缺省 20.0；形近键不算在位。"""
    assert _link_ready_timeout_s({"dut": dut}) == 20.0


def test_leaf_default_constant_is_twenty_seconds():
    """缺省常量名与取值锁定（协议主流程经同一常量取缺省，另一批消费）。"""
    assert protocol_module._DEFAULT_LINK_READY_TIMEOUT_S == 20.0


# ---------------------------------------------------------------------------
# ② 叶：合法值放行
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("value, expected", _OK_VALUES)
def test_leaf_accepts_positive_finite_value(value, expected):
    """正有限数（int/float）或数字 str（strip 后 float()）→ float 秒；int 也归一为
    float（20→20.0，不是 int）。"""
    result = _link_ready_timeout_s(_with_timeout(_sim_ctx(), value))
    assert result == expected
    assert type(result) is float


def test_leaf_key_beats_default_when_present():
    """键在位即取值，不被缺省 20.0 顶替（0.5→0.5；120→120.0）。"""
    assert _link_ready_timeout_s(_with_timeout(_sim_ctx(), 0.5)) == 0.5
    assert _link_ready_timeout_s(_with_timeout(_sim_ctx(), 120)) == 120.0


# ---------------------------------------------------------------------------
# ③ 叶：非法值拒绝
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("value", _BAD_VALUES)
def test_leaf_rejects_illegal_value(value):
    """非正／非有限／bool／非数字／其他类型／天文 int → ProtocolError，消息点名
    dut.link_ready_timeout_s、带收到的值 repr（与场景校验同式的断言）。"""
    _assert_rejected(
        lambda: _link_ready_timeout_s(_with_timeout(_sim_ctx(), value)), value
    )


def test_leaf_huge_int_beyond_str_limit_still_protocol_error():
    """天文 int 且十进制位数超 sys.get_int_max_str_digits 上限：repr 自身会抛
    ValueError，本叶仍只抛 ProtocolError（「不抛 ProtocolError 以外的异常」）。"""
    value = 10**5000
    with pytest.raises(ProtocolError) as excinfo:
        _link_ready_timeout_s(_with_timeout(_sim_ctx(), value))
    assert _NAME in str(excinfo.value)


def test_leaf_huge_int_message_carries_received_value():
    """天文 int（10**400，float() 抛 OverflowError）→ ProtocolError，消息带值原文。"""
    value = 10**400
    message = _assert_rejected(
        lambda: _link_ready_timeout_s(_with_timeout(_sim_ctx(), value)), value
    )
    assert str(value) in message


@pytest.mark.parametrize(
    "value",
    [20, " 30 ", 0, None, 10**400],
    ids=["int20", "str-spaced", "int0", "None", "huge-int"],
)
def test_leaf_is_read_only(value):
    """只读、无副作用：合法与非法两种结局下 ctx 逐键逐值不变、不增删键。"""
    ctx = {
        "dut": {"source": "esp32", _KEY: value},
        "run_dir": "/tmp/unused-b101",
    }
    keys_before = (list(ctx), list(ctx["dut"]))
    snapshot = copy.deepcopy(ctx)
    try:
        _link_ready_timeout_s(ctx)
    except ProtocolError:
        pass
    assert ctx == snapshot
    assert (list(ctx), list(ctx["dut"])) == keys_before


# ---------------------------------------------------------------------------
# ④ _open_dut_source：非法值在触碰任何源之前被拒
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("value", _BAD_VALUES)
def test_sim_source_illegal_value_rejected_before_touching_source(monkeypatch, value):
    """sim 源＋非法值 → ProtocolError；simulate_link_degradation 的假件零调用
    （不实例化 sim 生成器）。"""
    calls = _stub_sim(monkeypatch)
    ctx = _with_timeout(_sim_ctx(), value)
    _assert_rejected(lambda: _open_dut_source(ctx, {}), value)
    assert calls == []
    assert "dut_serial_stream" not in ctx


@pytest.mark.parametrize("source", ["esp32", "nrf24"])
@pytest.mark.parametrize("value", _BAD_VALUES)
def test_serial_source_illegal_value_rejected_before_touching_driver(
    monkeypatch, source, value
):
    """esp32／nrf24 源＋非法值 → ProtocolError；两个驱动假件都零调用、ctx 不写
    dut_serial_stream 键。"""
    calls = _stub_both_drivers(monkeypatch)
    ctx = _with_timeout(_link_ctx(source), value)
    _assert_rejected(lambda: _open_dut_source(ctx, {}), value)
    assert calls == {"esp32": [], "nrf24": []}
    assert "dut_serial_stream" not in ctx


def test_shared_instance_present_still_rejects_illegal_value(monkeypatch):
    """ctx 已有共享实例（单例缓存命中本可直接返回）＋非法值 → 仍 ProtocolError；
    驱动与 sim 假件零调用，缓存里的实例不被改写。"""
    sim_calls = _stub_sim(monkeypatch)
    driver_calls = _stub_both_drivers(monkeypatch)
    stream = iter([{"link": "esp32", "seq": 7}])
    ctx = _with_timeout(_link_ctx("esp32"), "abc")
    ctx["dut_serial_stream"] = (stream, "esp32")
    _assert_rejected(lambda: _open_dut_source(ctx, {}), "abc")
    assert sim_calls == []
    assert driver_calls == {"esp32": [], "nrf24": []}
    assert ctx["dut_serial_stream"] == (stream, "esp32")


@pytest.mark.parametrize("source", ["esp32", "nrf24"])
def test_shared_instance_present_still_rejects_for_both_sources(monkeypatch, source):
    """共享实例的 source 与 dut.source 一致（命中条件成立）时非法值照样被拒——
    三种 source 与两条取源路径（新开／复用）无一绕过校验。"""
    driver_calls = _stub_both_drivers(monkeypatch)
    stream = iter([{"link": source, "seq": 7}])
    ctx = _with_timeout(_link_ctx(source), 0)
    ctx["dut_serial_stream"] = (stream, source)
    _assert_rejected(lambda: _open_dut_source(ctx, {}), 0)
    assert driver_calls == {"esp32": [], "nrf24": []}
    assert ctx["dut_serial_stream"] == (stream, source)


def test_validation_precedes_source_dispatch_errors(monkeypatch):
    """校验在选源之前：source 非法、或 sim 源缺事件源，同时 timeout 非法——报的是
    dut.link_ready_timeout_s（既有的 source／事件源文案让位），且不触碰任何源。"""
    calls = _stub_both_drivers(monkeypatch)
    sim_calls = _stub_sim(monkeypatch)
    bogus = _with_timeout({"dut": {"source": "bogus"}}, "-1")
    _assert_rejected(lambda: _open_dut_source(bogus, {}), "-1")
    sim_no_events = _with_timeout({"dut": {"source": "sim"}}, 0)
    _assert_rejected(lambda: _open_dut_source(sim_no_events, {}), 0)
    assert calls == {"esp32": [], "nrf24": []}
    assert sim_calls == []


def test_non_dict_dut_message_unchanged():
    """dut 非 dict → 既有 ProtocolError 文案逐字不变（校验排在 dict 检查之后：
    容器形状错仍报容器，不报超时键）。"""
    dut = None
    with pytest.raises(ProtocolError) as excinfo:
        _open_dut_source({"dut": dut}, {})
    assert (
        str(excinfo.value)
        == "ctx['dut'] 必须为 dict（source/serial_config/events…），收到 NoneType"
    )


@pytest.mark.parametrize("dut", ["esp32", ["esp32"], 3], ids=repr)
def test_non_dict_dut_message_names_received_type(dut):
    """dut 为其他非 dict 类型 → 既有文案逐字不变（点名的类型名为收到的类型）。"""
    with pytest.raises(ProtocolError) as excinfo:
        _open_dut_source({"dut": dut}, {})
    assert str(excinfo.value) == (
        f"ctx['dut'] 必须为 dict（source/serial_config/events…），"
        f"收到 {type(dut).__name__}"
    )


# ---------------------------------------------------------------------------
# ⑤ _open_dut_source：合法值下既有行为不变
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("value", [20, " 30 ", 0.5], ids=["int20", "str-spaced", "half"])
def test_sim_source_valid_value_keeps_generator_behaviour(monkeypatch, value):
    """sim 源＋合法值 → (真生成器, "sim")：样本序列与不带该键时逐位相同（行为
    不变），事件源回落 dut['events']、信号电平取 scenario。"""
    monkeypatch.setattr(protocol_module, "simulate_link_degradation", simulate_link_degradation)
    scenario = {"signal_power_db": -20.0}
    with_key = _with_timeout(_sim_ctx(), value)
    result = _open_dut_source(with_key, scenario)
    assert isinstance(result, tuple) and len(result) == 2
    generator, source = result
    assert source == "sim"
    assert inspect.isgenerator(generator)
    plain_generator, plain_source = _open_dut_source(_sim_ctx(), scenario)
    assert plain_source == "sim"
    assert list(islice(generator, 4)) == list(islice(plain_generator, 4))
    assert "dut_serial_stream" not in with_key


@pytest.mark.parametrize("source", ["esp32", "nrf24"])
@pytest.mark.parametrize("value", [20, " 30 "], ids=["int20", "str-spaced"])
def test_serial_source_valid_value_returns_stream_and_writes_back(
    monkeypatch, source, value
):
    """esp32／nrf24 源＋合法值＋驱动假件 → (假流, source)，并写回
    ctx["dut_serial_stream"]（同一实例）——既有行为不变。"""
    calls = _stub_both_drivers(monkeypatch)
    ctx = _with_timeout(_link_ctx(source), value)
    result = _open_dut_source(ctx, {})
    assert isinstance(result, tuple) and len(result) == 2
    stream, returned_source = result
    assert returned_source == source
    assert ctx["dut_serial_stream"] == (stream, source)
    assert ctx["dut_serial_stream"][0] is stream
    # 只有本源的驱动被调了一次：入参为 dut 的 serial_config 与同一 ctx
    other = "nrf24" if source == "esp32" else "esp32"
    assert calls[other] == []
    assert len(calls[source]) == 1
    assert calls[source][0]["serial_config"] is ctx["dut"]["serial_config"]
    assert calls[source][0]["ctx"] is ctx


@pytest.mark.parametrize("source", ["esp32", "nrf24"])
def test_shared_instance_reused_unchanged_with_valid_value(source):
    """ctx 已有共享实例＋合法值 → 原样复用 (同一流, source)，驱动不被调用
    （禁手令在位：被调即 AssertionError）——既有行为不变。"""
    stream = iter([{"link": source, "seq": 7}])
    ctx = _with_timeout(_link_ctx(source), 20)
    ctx["dut_serial_stream"] = (stream, source)
    result = _open_dut_source(ctx, {})
    assert result == (stream, source)
    assert result[0] is stream
    assert ctx["dut_serial_stream"] == (stream, source)
