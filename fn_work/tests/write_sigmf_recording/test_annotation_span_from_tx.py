"""annotation_span_from_tx 单测（R188，演进轮⑭ B109）：发射区间→样本跨度的基本换算／能量占比
门槛与边界／发射起点早于录制起点的截断／零跨度一律 low／非整数样本四舍五入／占比按 4 位
小数写入／非法入参与换算溢出拒收／返回恰四键且确定。

纯函数直测，数值全部合成：时间戳为主机单调毫秒、采样率为每秒样本数。期望值是手算的
「毫秒差 × 每毫秒样本数」抄进来的，本文件不另写一份换算公式自证；不碰硬件、不落盘。
"""
from __future__ import annotations

import re

import numpy as np
import pytest

from src.write_sigmf_recording.annotation_span_from_tx import annotation_span_from_tx

#: 基准入参：录制起点 1000.0 ms、该档发射 [1200.0, 1700.0] ms、fs=1e6（每毫秒 1000 样本）、
#: 能量占比 0.9 → 起点 200000、计数 500000、good。
_REC_START = 1000.0
_TX_START = 1200.0
_TX_STOP = 1700.0
_FS = 1e6
_RATIO = 0.9

#: 消息须含的拒收理由：非有限数／非数值一律「有限实数」，采样率 ≤ 0 是「正数」，能量占比
#: 越界是「[0, 1]」。钉住理由才分得清是按哪一条拒的——如 tx_stop_ts=−inf 撞上「终点不得
#: 小于起点」同样抛带参数名的 ValueError。
_FINITE = "有限实数"

#: 非法入参清单：(出错参数, 拒收理由, 坏值)。基准入参合法，只把点名的参数换成坏值；10**400
#: 是超出 float 范围的超大 int（转 float 溢出，同样按非有限拒收）。
_BAD_VALUES = [
    # 三个时间戳：NaN／±inf、bool、非数值（str、None、list）、超大 int。
    (
        "tx_start_ts",
        _FINITE,
        (float("nan"), float("inf"), float("-inf"), True, "1200.0", None, [1200.0], 10**400),
    ),
    (
        "tx_stop_ts",
        _FINITE,
        (float("nan"), float("inf"), float("-inf"), False, "1700.0", None),
    ),
    (
        "recording_start_ts",
        _FINITE,
        (float("nan"), float("inf"), float("-inf"), True, "1000.0", None),
    ),
    # sample_rate：NaN／±inf／bool／非数值，以及 ≤ 0（负采样率、0）。
    (
        "sample_rate",
        _FINITE,
        (float("nan"), float("inf"), float("-inf"), True, "1e6", None),
    ),
    ("sample_rate", "正数", (-1e6, 0, 0.0)),
    # energy_ratio：NaN／±inf／bool／非数值，以及越界（−0.1、1.1）。
    (
        "energy_ratio",
        _FINITE,
        (float("nan"), float("inf"), float("-inf"), True, "0.9", None),
    ),
    ("energy_ratio", "[0, 1]", (-0.1, 1.1)),
]


def _tag(value: object) -> str:
    """坏值压成用例 id 里的短标记（repr 去符号，负号记作 neg；超长截断）。"""
    raw = repr(value)
    head = "neg-" if raw.startswith("-") else ""
    text = re.sub(r"[^A-Za-z0-9]+", "-", raw).strip("-")[:16]
    return head + (text or "empty")


def _bad_params() -> list:
    """把 _BAD_VALUES 展开成参数行：每行一个坏值。"""
    rows = []
    for name, phrase, values in _BAD_VALUES:
        for value in values:
            rows.append(
                pytest.param(name, phrase, value, id=f"{len(rows):02d}-{name}-{_tag(value)}")
            )
    return rows


def _span(tx_start=_TX_START, tx_stop=_TX_STOP, rec_start=_REC_START, fs=_FS, ratio=_RATIO):
    """按签名同序的位置入参直呼（缺省即基准），用例只写关心的那几个。"""
    return annotation_span_from_tx(tx_start, tx_stop, rec_start, fs, ratio)


def _result(start: int, count: int, quality: str, ratio: float) -> dict:
    """完整返回值的字面量（四键恰等比对；键即 SigMF 标注键）。"""
    return {
        "core:sample_start": start,
        "core:sample_count": count,
        "jam:annotation_quality": quality,
        "jam:energy_ratio": ratio,
    }


@pytest.mark.parametrize("shift", [0.0, 1e9], ids=["small_clock", "uptime_clock"])
def test_span_basic_conversion(shift):
    """基本换算：录制起点 1000.0 ms、发射 [1200.0, 1700.0] ms、fs=1e6 → 起点
    (1200−1000)×1000=200000、计数 (1700−1200)×1000=500000。三个时间戳同加一个偏移
    （单调钟读数是开机以来的大数）结果不变——跨度只由时间差定。"""
    result = _span(_TX_START + shift, _TX_STOP + shift, _REC_START + shift, ratio=0.9)

    assert result == _result(200000, 500000, "good", 0.9)


@pytest.mark.parametrize(
    "ratio, expected, written",
    [
        (0.9, "good", 0.9),
        (0.79, "low", 0.79),
        (0.8, "good", 0.8),  # 边界：恰 0.8 → good（「不足 80%」才标 low）
        (0.8000000001, "good", 0.8),
        (0.7999999999, "good", 0.8),  # 写入值 0.8 → good：标记与写盘值同一个数
        (0.79999, "good", 0.8),  # 第 5 位起进位到 0.8 → good
        (0.79994, "low", 0.7999),  # 舍到 0.7999 → low
        (0.7999, "low", 0.7999),
        (0.0, "low", 0.0),
        (1.0, "good", 1.0),
    ],
    ids=[
        "0.9_good",
        "0.79_low",
        "0.8_boundary_good",
        "just_above_0.8_good",
        "rounds_to_0.8_good",
        "rounds_up_to_0.8_good",
        "rounds_down_to_0.7999_low",
        "0.7999_low",
        "zero_low",
        "one_good",
    ],
)
def test_quality_follows_energy_ratio_threshold(ratio, expected, written):
    """非零跨度下 jam:annotation_quality 由 energy_ratio 定：不足 0.8 → low，否则 good（边界
    0.8 → good）；jam:energy_ratio 按 4 位小数写入，质量按写入值判——0.8000000001 与
    0.7999999999 都写成 0.8、都判 good（标记与写盘值永远是同一个数）；跨度不随占比变。"""
    result = _span(ratio=ratio)

    assert result == _result(200000, 500000, expected, written)
    assert type(result["jam:energy_ratio"]) is float


@pytest.mark.parametrize(
    "tx_start, tx_stop, expected_count, expected",
    [
        (900.0, 1200.0, 200000, "good"),  # 录制前 100 ms 被截：300 ms 发射只剩 200 ms
        (800.0, 1700.0, 700000, "good"),  # 录制前 200 ms 被截：900 ms 发射只剩 700 ms
        (900.0, 1000.0, 0, "low"),  # 发射恰在录制起点结束：整段被截 → 零跨度
        (1000.0, 1200.0, 200000, "good"),  # 发射起点恰为录制起点：不算截断，计数不扣
    ],
    ids=[
        "cut_100ms",
        "cut_200ms",
        "ends_at_recording_start",
        "starts_at_recording_start",
    ],
)
def test_tx_start_before_recording_start_is_cut(tx_start, tx_stop, expected_count, expected):
    """发射起点早于录制起点（换算起点为负）→ 起点取 0，计数扣掉被截的那一段（不为负）；
    发射起点恰为录制起点不算截断。扣成 0 的那一档按零跨度标 low。"""
    assert _span(tx_start, tx_stop) == _result(0, expected_count, expected, 0.9)


@pytest.mark.parametrize(
    "ratio", [(0.0), (0.9)], ids=["no_energy", "full_energy"]
)
def test_tx_entirely_before_recording_start_is_zero_span(ratio):
    """发射 [900, 950] 整段在录制起点 1000 之前 → 起点 0、计数 0（扣减不为负），并按零跨度
    标 low——不看 energy_ratio：占比 0.9 也判 low。"""
    assert _span(900.0, 950.0, ratio=ratio) == _result(0, 0, "low", ratio)


@pytest.mark.parametrize(
    "tx_start, tx_stop, expected_start, expected_count, expected",
    [
        # 零跨度、占比 0.9 → low：发射整段在录制起点 1000 之前，算出的计数为 0
        (900.0, 950.0, 0, 0, "low"),
        # 非零跨度、占比 0.9 → good：同样的占比，计数非零就按占比判
        (1200.0, 1700.0, 200000, 500000, "good"),
    ],
    ids=["zero_span_full_energy_low", "nonzero_span_full_energy_good"],
)
def test_zero_span_is_low_regardless_of_energy_ratio(
    tx_start, tx_stop, expected_start, expected_count, expected
):
    """零跨度一律 low（responsibility：发射区间在录制窗口之外→零跨度并标 low）：算出的
    core:sample_count 为 0 时 jam:annotation_quality 一律 low；非零跨度才按占比判。"""
    assert _span(tx_start, tx_stop, ratio=0.9) == _result(
        expected_start, expected_count, expected, 0.9
    )


@pytest.mark.parametrize(
    "tx_start, tx_stop, expected_start, expected_count",
    [
        (1001.0, 1002.0, 44, 44),  # 1.0 ms → 44.1 样本 → 44
        (1001.0, 1002.2, 44, 53),  # 1.2 ms → 52.92 → 53（过半进位：int 截断会得 52）
        (1001.0, 1002.4, 44, 62),  # 1.4 ms → 61.74 → 62
        # 起点偏 0.4 ms → 17.64 → 18；时长 1.6 ms → 70.56 → 71
        (1000.4, 1002.0, 18, 71),
        # 起点偏 0.6 ms → 26.46 → 26；时长 1.4 ms → 61.74 → 62
        (1000.6, 1002.0, 26, 62),
    ],
    ids=["1.0ms", "1.2ms_rounds_up", "1.4ms_rounds_up", "start_0.4ms", "start_0.6ms"],
)
def test_fractional_samples_round_to_nearest(tx_start, tx_stop, expected_start, expected_count):
    """fs=44100 → 每毫秒 44.1 样本：起点与计数各自四舍五入到最近的整数样本——不足半样本
    舍去、过半进位（用 round 而非 int 截断）。"""
    assert _span(tx_start, tx_stop, fs=44100.0) == _result(
        expected_start, expected_count, "good", 0.9
    )


@pytest.mark.parametrize(
    "tx_start, tx_stop, expected_start, expected_count",
    [
        # 起点偏 2.5 ms → 2.5 样本 → 2；时长 7.5 ms → 7.5 样本 → 8
        (1002.5, 1010.0, 2, 8),
        # 起点偏 3.5 ms → 3.5 样本 → 4；时长 6.5 ms → 6.5 样本 → 6
        (1003.5, 1010.0, 4, 6),
        (1000.0, 1002.5, 0, 2),  # 时长 2.5 ms → 2.5 样本 → 2
        (1000.0, 1003.5, 0, 4),  # 时长 3.5 ms → 3.5 样本 → 4
    ],
    ids=[
        "start_2.5_down",
        "start_3.5_up",
        "count_2.5_down",
        "count_3.5_up",
    ],
)
def test_half_sample_ties_round_to_even(tx_start, tx_stop, expected_start, expected_count):
    """恰半样本取偶（Python 内建 round 口径，与同包 _ms_to_samples 的「四舍五入」同源）：
    fs=1000 → 每毫秒 1 样本，x.5 ms 换算恰为 x.5 样本。"""
    assert _span(tx_start, tx_stop, fs=1000.0) == _result(
        expected_start, expected_count, "good", 0.9
    )


def test_result_has_exactly_four_builtin_typed_keys():
    """返回恰四键，键名即 SigMF 标注键（core:sample_start／core:sample_count／
    jam:annotation_quality／jam:energy_ratio），调用方可直接并入标注条目；值恒为内建类型——
    起点与计数是 int（非 bool）、占比是 float（int 入参 1 归一成 1.0）：meta 落盘
    json.dumps 可直接序列化。"""
    result = _span(ratio=1)

    assert set(result) == {
        "core:sample_start",
        "core:sample_count",
        "jam:annotation_quality",
        "jam:energy_ratio",
    }
    assert len(result) == 4
    assert type(result["core:sample_start"]) is int
    assert type(result["core:sample_count"]) is int
    assert result["jam:annotation_quality"] == "good"
    assert type(result["jam:energy_ratio"]) is float
    assert result["jam:energy_ratio"] == 1.0


@pytest.mark.parametrize(
    "ratio, written, expected",
    [
        (0.123456, 0.1235, "low"),  # 0.1235 写入值仍低于 0.8
        (0.9137425, 0.9137, "good"),
        (0.99999, 1.0, "good"),
        (1, 1.0, "good"),
    ],
    ids=["six_decimals", "seven_decimals", "rounds_to_one", "int_one"],
)
def test_energy_ratio_written_with_four_decimals(ratio, written, expected):
    """jam:energy_ratio 保留 4 位小数（R188 真机验收的能量门对账读这个键）：第 5 位起舍去，
    进位到 1.0 也照写；int 入参 1 归一成 float 1.0。质量按写入值判。"""
    result = _span(ratio=ratio)

    assert result["jam:energy_ratio"] == written
    assert type(result["jam:energy_ratio"]) is float
    assert result["jam:annotation_quality"] == expected


def test_span_is_deterministic():
    """确定性：同一组入参重复调用结果逐位相同；时间戳与采样率写成 int 或 float 不影响结果
    （入参先归一成 float 再换算）。"""
    first = _span(1200, 1700, 1000, 1000000, 0.9)

    assert first == _result(200000, 500000, "good", 0.9)
    assert _span() == first
    assert _span(1200, 1700, 1000, 1000000, 0.9) == first


def test_real_scalar_inputs_give_builtin_results():
    """实数标量入参（numpy int64 时间戳、float32 采样率与占比——facts／占比由 numpy 算出时
    的形态）同样受理：结果与内建 int／float 入参逐位相同，且仍是内建类型。"""
    result = _span(
        np.int64(1200), np.int64(1700), np.int64(1000), np.float32(1e6), np.float32(0.5)
    )

    assert result == _result(200000, 500000, "low", 0.5)
    assert type(result["core:sample_start"]) is int
    assert type(result["jam:energy_ratio"]) is float


@pytest.mark.parametrize("name, phrase, bad", _bad_params())
def test_span_rejects_bad_inputs(name, phrase, bad):
    """非法入参→ValueError，消息点名出错参数、带收到的值、并说明是哪一条不合规：五个入参
    各自的 NaN／±inf／bool／非数值（str、None、list；时间戳另有超大 int——不裸抛
    OverflowError）按非有限实数拒，负采样率与 0 按非正数拒，越界的能量占比按值域拒。
    基准入参合法，只换点名参数。"""
    assert _span() == _result(200000, 500000, "good", 0.9)

    args = {
        "tx_start_ts": _TX_START,
        "tx_stop_ts": _TX_STOP,
        "recording_start_ts": _REC_START,
        "sample_rate": _FS,
        "energy_ratio": _RATIO,
    }
    args[name] = bad

    with pytest.raises(ValueError) as excinfo:
        annotation_span_from_tx(**args)

    message = str(excinfo.value)
    assert name in message
    assert str(bad) in message
    assert phrase in message


def test_span_rejects_tx_stop_before_tx_start():
    """发射终点早于起点 → ValueError（消息点名 tx_stop_ts 并带两值）；终点恰等于起点（零时长
    发射）合法 → 计数 0，按零跨度标 low。"""
    with pytest.raises(ValueError) as excinfo:
        _span(tx_start=1700.0, tx_stop=1200.0)

    message = str(excinfo.value)
    assert "tx_stop_ts" in message
    assert "1700.0" in message and "1200.0" in message

    assert _span(tx_start=1200.0, tx_stop=1200.0) == _result(200000, 0, "low", 0.9)


@pytest.mark.parametrize(
    "tx_start, tx_stop, rec_start",
    [
        # 发射起点 − 录制起点 = 2e308（超出 float 上限约 1.8e308）→ 起点换算溢出
        (1e308, 1e308, -1e308),
        # 反方向：差为 −inf
        (-1e308, -1e308, 1e308),
        # 起点换算无碍（差为 0），发射时长 × 采样率溢出 → 计数换算溢出
        (0.0, 1e308, 0.0),
    ],
    ids=["start_overflow", "start_overflow_negative", "count_overflow"],
)
def test_span_conversion_overflow_is_value_error(tx_start, tx_stop, rec_start):
    """入参有限但换算溢出（毫秒差 × 采样率超出 float 可表示范围，round(±inf) 本会抛
    OverflowError）→ ValueError：消息点名换算溢出，并带 tx_start_ts／recording_start_ts／
    sample_rate 的值（另带 tx_stop_ts）——除 ValueError 外不抛。"""
    with pytest.raises(ValueError) as excinfo:
        _span(tx_start, tx_stop, rec_start)

    message = str(excinfo.value)
    assert "溢出" in message
    for name in ("tx_start_ts", "tx_stop_ts", "recording_start_ts", "sample_rate"):
        assert name in message
    for value in (tx_start, tx_stop, rec_start, 1e6):
        assert str(value) in message


def test_span_huge_but_representable_conversion_is_not_overflow():
    """护栏只拦真溢出：毫秒差大到 1e300 但乘出来仍在 float 范围内（约 1e303），照常换算成
    巨大的整数样本，不误报。"""
    result = _span(1e300, 2e300, 0.0)

    assert result["core:sample_start"] > 10**302
    assert result["core:sample_count"] > 10**302
    assert result["jam:annotation_quality"] == "good"
