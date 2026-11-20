"""write_b210_tx_stream 对抗测试：FakeStream 鸭子句柄覆盖送达/欠载/异常/规整/回调路径。"""
from __future__ import annotations

import sys

import numpy as np
import pytest

from src.manage_backend_registry.register_backend import BackendError
from src.open_b210_backend import write_b210_tx_stream as write_module
from src.open_b210_backend.write_b210_tx_stream import write_b210_tx_stream


class FakeStream:
    """鸭子发射流：事件序 + 分块记录；send 行为按 send_results 计划逐次驱动。

    send_results 每项：int → 本次返回 {'sent': int}；BaseException 实例 → send 抛出；
    计划耗尽 → 按足量 {'sent': len(chunk)} 返回。end_raises 非 None 时 end() 抛出。
    """

    def __init__(self, send_results=None, end_raises=None):
        self.events: list[str] = []
        self.chunks: list[list[complex]] = []
        self.send_results = list(send_results or [])
        self.end_raises = end_raises

    def start(self):
        self.events.append("start")

    def end(self):
        self.events.append("end")
        if self.end_raises is not None:
            raise self.end_raises

    def send(self, chunk):
        self.events.append("send")
        self.chunks.append(list(chunk))
        plan = (
            self.send_results[len(self.chunks) - 1]
            if len(self.chunks) <= len(self.send_results)
            else None
        )
        if plan is None:
            return {"sent": len(chunk)}
        if isinstance(plan, BaseException):
            raise plan
        return {"sent": plan}


def test_full_delivery_stats_and_lifecycle_ordering():
    """全量送达：样本/分块统计正确，start 先于一切 send、end 最后。"""
    stream = FakeStream()
    result = write_b210_tx_stream(
        stream, [[1 + 2j, 3 + 4j, 5 + 6j, 7 + 8j], [9 + 10j, 11 + 12j]], chunk_size=3
    )
    assert result == {
        "samples_sent": 6,
        "blocks": 3,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    # 4 样本块按 3 切 → [3,1]，2 样本块 → [2]
    assert [len(c) for c in stream.chunks] == [3, 1, 2]
    assert stream.chunks[0] == [1 + 2j, 3 + 4j, 5 + 6j]
    assert stream.events[0] == "start"
    assert stream.events[-1] == "end"
    assert stream.events.count("send") == 3


def test_partial_send_counts_underrun_without_error():
    """sent 部分返回：记 1 次欠载、样本按实际 sent 累计，未超默认阈值 3 不熔断。"""
    stream = FakeStream(send_results=[3])
    result = write_b210_tx_stream(stream, [[0j] * 8], chunk_size=4)
    assert result == {
        "samples_sent": 7,  # 首块 sent=3 + 次块足量 4
        "blocks": 2,
        "underruns": 1,
        "invalid_zeroed": 0,
    }


def test_four_consecutive_underruns_raise_backend_error():
    """连续 4 次欠载 > 默认阈值 3 → BackendError，第 4 块即熔断且 end() 仍被调用。"""
    stream = FakeStream(send_results=[0, 0, 0, 0, 99])
    with pytest.raises(BackendError, match="欠载"):
        write_b210_tx_stream(stream, [[1j]] * 5, chunk_size=8)
    assert stream.events.count("send") == 4  # 第 5 块未下发
    assert stream.events[-1] == "end"  # 异常路径 finally 兜底 end()


def test_underruns_exactly_at_limit_completes():
    """恰好 3 次（= 默认阈值）不熔断：超阈语义是 > 而非 >=。"""
    stream = FakeStream(send_results=[0, 0, 0])
    result = write_b210_tx_stream(stream, [[0j] * 3], chunk_size=1)
    assert result == {
        "samples_sent": 0,
        "blocks": 3,
        "underruns": 3,
        "invalid_zeroed": 0,
    }


def test_send_runtime_error_wrapped_with_cause():
    """send 抛 RuntimeError → BackendError 包装透传，原异常挂在 __cause__。"""
    stream = FakeStream(send_results=[4, RuntimeError("boom")])
    with pytest.raises(BackendError) as excinfo:
        write_b210_tx_stream(stream, [[0j] * 8], chunk_size=4)
    assert isinstance(excinfo.value.__cause__, RuntimeError)
    assert "boom" in str(excinfo.value)


def test_on_progress_exception_swallowed(caplog):
    """on_progress 回调异常被吞掉并记录：发送不中断、后续块仍被调用且拿到累计值。"""
    calls = []

    def bad_progress(sent_total):
        calls.append(sent_total)
        raise ValueError("callback boom")

    stream = FakeStream()
    with caplog.at_level("WARNING"):
        result = write_b210_tx_stream(
            stream, [[0j] * 10], chunk_size=4, on_progress=bad_progress
        )
    assert calls == [4, 8, 10]  # 每块下发后调用，参数为累计已发样本数
    assert result == {
        "samples_sent": 10,
        "blocks": 3,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    assert any("on_progress" in r.getMessage() for r in caplog.records)


def test_iq_element_normalization_counts_invalid():
    """元素规整：complex 原样、二元组转 complex、裸实数/垃圾置 0j 并计数。"""
    block = [
        1 + 2j,        # complex 原样
        (1.0, -2.0),   # 二元组 → 1-2j
        [3, 4],        # 二元 list → 3+4j
        5.5,           # 裸实数 → 0j 计数
        7,             # 裸 int → 0j 计数
        "garbage",     # 垃圾 → 0j 计数
        None,          # 垃圾 → 0j 计数
        (1, 2, 3),     # 三元组 → 0j 计数
        (1, "x"),      # 分量非数 → 0j 计数
        (True, 0),     # bool 分量拒收 → 0j 计数
    ]
    stream = FakeStream()
    result = write_b210_tx_stream(stream, [block], chunk_size=64)
    assert result == {
        "samples_sent": 10,
        "blocks": 1,
        "underruns": 0,
        "invalid_zeroed": 7,
    }
    assert stream.chunks[0] == [
        1 + 2j, 1 - 2j, 3 + 4j, 0j, 0j, 0j, 0j, 0j, 0j, 0j,
    ]


def test_end_exception_swallowed_and_result_intact():
    """end() 异常被吞掉：不影响返回统计，end 事件仍入序。"""
    stream = FakeStream(end_raises=RuntimeError("end boom"))
    result = write_b210_tx_stream(stream, [[1j, 2j]], chunk_size=4)
    assert result == {
        "samples_sent": 2,
        "blocks": 1,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    assert stream.events[-1] == "end"


def test_empty_iterator_zero_stats():
    """空迭代器：零统计正常返回，仍走 start/end 生命周期，无任何 send。"""
    stream = FakeStream()
    result = write_b210_tx_stream(stream, [], chunk_size=4096)
    assert result == {
        "samples_sent": 0,
        "blocks": 0,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    assert stream.events == ["start", "end"]
    assert stream.chunks == []


def test_chunk_size_non_positive_raises_valueerror_before_start():
    """chunk_size<=0 → ValueError，且校验先于 start()，不触碰句柄。"""
    for bad in (0, -1):
        stream = FakeStream()
        with pytest.raises(ValueError, match="chunk_size"):
            write_b210_tx_stream(stream, [[1j]], chunk_size=bad)
        assert stream.events == []


def test_start_end_methods_optional():
    """鸭子句柄只有 send（缺 start/end 方法）→ 跳过生命周期调用，正常送达。"""

    class SendOnly:
        def __init__(self):
            self.chunks = []

        def send(self, chunk):
            self.chunks.append(list(chunk))
            return {"sent": len(chunk)}

    handle = SendOnly()
    result = write_b210_tx_stream(handle, [[1j, 2j, 3j]], chunk_size=2)
    assert result == {
        "samples_sent": 3,
        "blocks": 2,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    assert [len(c) for c in handle.chunks] == [2, 1]


# ---- B5 对抗审查缺陷回归（低#4 chunk_size 正 int / 低#5 start 异常 end 兜底）----


def test_defect_b5_4_chunk_size_rejects_bool_float_and_non_int():
    """低#4：chunk_size 须正 int——bool/float/str/None 一律 ValueError，且先于 start()。"""
    for bad in (True, 4.5, 4096.0, "4096", None, -3):
        stream = FakeStream()
        with pytest.raises(ValueError, match="chunk_size"):
            write_b210_tx_stream(stream, [[1j]], chunk_size=bad)
        assert stream.events == []  # 校验先于 start()，不触碰句柄
    # 正 int 照常（bool 之外的 int 子类语义不受影响）
    assert write_b210_tx_stream(FakeStream(), [[1j, 2j]], chunk_size=1)["blocks"] == 2


def test_defect_b5_5_start_exception_end_still_attempted():
    """低#5：start() 抛异常 → finally 仍兜底尽力 end()（突发终止不丢）。"""

    class StartBoomStream(FakeStream):
        def start(self):
            self.events.append("start")
            raise RuntimeError("start: stream not configured")

    stream = StartBoomStream()
    with pytest.raises(RuntimeError, match="stream not configured"):
        write_b210_tx_stream(stream, [[1j]])
    assert stream.events == ["start", "end"]  # end() 兜底已调
    assert stream.chunks == []  # start 失败后不进入发送


def test_defect_b5_5_start_exception_without_end_logs_skipped_end(caplog):
    """低#5：start() 抛异常且句柄无 end() → 记 skipped_end 日志（不静默丢突发终止）。"""

    class NoEndStream:
        def __init__(self):
            self.calls: list[str] = []

        def start(self):
            self.calls.append("start")
            raise RuntimeError("start boom")

        def send(self, chunk):  # pragma: no cover - start 失败不应触达 send
            raise AssertionError("send 不应被调用")

    handle = NoEndStream()
    with caplog.at_level("WARNING"):
        with pytest.raises(RuntimeError, match="start boom"):
            write_b210_tx_stream(handle, [[1j]])
    assert any("skipped_end" in r.getMessage() for r in caplog.records)


def test_defect_b5_5_end_attempted_on_send_failure_path():
    """低#5（返回/异常路径 end 尽力）：send 失败路径 end() 已有兜底——固化回归。"""
    stream = FakeStream(send_results=[RuntimeError("send boom")])
    with pytest.raises(BackendError, match="send boom"):
        write_b210_tx_stream(stream, [[1j]], chunk_size=4)
    assert stream.events == ["start", "send", "end"]


# ---- B22 终检修复回归（numpy 2.x 中 np.complex64 标量非 complex 子类，被误全量置 0j）----


def test_defect_b22_1_complex64_array_full_delivery_value_fidelity():
    """B22①：np.complex64 数组载荷→全量送达、invalid_zeroed=0、幅值/逐样本保真。

    修复前 np.complex64 标量过不了 isinstance(element, complex)（numpy 2.x 起非
    complex 子类），整块被当垃圾置 0j（真机实证 invalid_zeroed=1024）。
    """
    payload = (0.6 * np.exp(2j * np.pi * 0.1 * np.arange(8))).astype(np.complex64)
    assert payload.dtype == np.complex64
    stream = FakeStream()
    result = write_b210_tx_stream(stream, [payload], chunk_size=3)
    assert result == {
        "samples_sent": 8,  # 全量送达（8 样本按 3 切 → [3,3,2]）
        "blocks": 3,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    sent = [s for chunk in stream.chunks for s in chunk]
    # 逐样本精确保真：complex(np.complex64) 双侧同口径转换，float32 舍入值原样透传
    assert sent == [complex(v) for v in payload]
    for delivered in sent:
        assert abs(delivered) == pytest.approx(0.6, rel=1e-6)  # 幅值断言（cf32 精度）
        assert type(delivered) is complex  # 统一物化为纯 Python complex


def test_defect_b22_2_complex128_array_full_delivery_value_fidelity():
    """B22②：np.complex128 数组载荷同口径——全量送达、零置零、保真转纯 complex。"""
    payload = np.array([0.5 - 0.5j, -1.25 + 2.5j, 3.0 + 4.0j], dtype=np.complex128)
    assert payload.dtype == np.complex128
    stream = FakeStream()
    result = write_b210_tx_stream(stream, [payload], chunk_size=2)
    assert result == {
        "samples_sent": 3,
        "blocks": 2,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    sent = [s for chunk in stream.chunks for s in chunk]
    assert sent == [complex(v) for v in payload]
    assert all(type(s) is complex for s in sent)
    assert abs(sent[0]) == pytest.approx(np.sqrt(0.5))  # 幅值断言


def test_defect_b22_3_numpy_bool_array_still_zeroed_and_counted():
    """B22③：np.bool_ 数组仍拒——非 complexfloating，全量置 0j 并计入 invalid_zeroed。"""
    payload = np.array([True, False, True, False], dtype=np.bool_)
    assert payload.dtype == np.bool_
    stream = FakeStream()
    result = write_b210_tx_stream(stream, [payload], chunk_size=8)
    assert result == {
        "samples_sent": 4,
        "blocks": 1,
        "underruns": 0,
        "invalid_zeroed": 4,  # bool 口径不回归：np.bool_ 照旧垃圾路径
    }
    assert stream.chunks[0] == [0j, 0j, 0j, 0j]


def test_defect_b22_4_python_complex_list_no_regression():
    """B22④：Python complex 列表不回归——原样送达、零置零、分块统计不变。"""
    stream = FakeStream()
    result = write_b210_tx_stream(stream, [[1 + 2j, 3 - 4j, 0j]], chunk_size=2)
    assert result == {
        "samples_sent": 3,
        "blocks": 2,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    assert stream.chunks == [[1 + 2j, 3 - 4j], [0j]]


def test_defect_b22_5_float64_bare_reals_still_zeroed_tuple_components_accepted():
    """B22⑤：np.float64 现状固化——裸实数元素仍置 0j 计数；(I,Q) 分量照常转 complex。

    np.float64 是 float 子类：裸元素走"裸实数→0j"既有口径；作二元组分量经
    _is_real_number 正常规整——B22 修复只放宽复数标量，不动实数口径。
    """
    bare = np.array([1.5, -2.5, 3.0], dtype=np.float64)
    assert bare.dtype == np.float64
    stream = FakeStream()
    result = write_b210_tx_stream(stream, [bare], chunk_size=8)
    assert result == {
        "samples_sent": 3,
        "blocks": 1,
        "underruns": 0,
        "invalid_zeroed": 3,  # 裸实数置零口径保持
    }
    assert stream.chunks[0] == [0j, 0j, 0j]

    stream2 = FakeStream()
    result2 = write_b210_tx_stream(
        stream2, [[(np.float64(1), np.float64(-2))]], chunk_size=4
    )
    assert result2 == {
        "samples_sent": 1,
        "blocks": 1,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    assert stream2.chunks[0] == [1 - 2j]


def test_defect_b22_6_sys_modules_tampered_pure_python_path_unaffected(monkeypatch):
    """B22⑥（R170 勘正 2026-11-20）：sys.modules['numpy'] 被篡改（monkeypatch 置空）
    → 惰性解析 ImportError → None，规整层走纯 Python 路径不炸不受影响——用例承载
    的真实面=monkeypatch/病态 sys.modules 防架（非"numpy 缺席环境"：模块顶部
    import numpy，真实缺席在 import 期即炸、不可达，见被测模块头 docstring）。"""
    monkeypatch.setattr(write_module, "_NPY_COMPLEXFLOATING_CACHE", [])
    monkeypatch.setitem(sys.modules, "numpy", None)  # import numpy → ImportError
    assert write_module._numpy_complexfloating() is None
    # 单元素规整：complex 原样、垃圾照旧置 0j（纯 Python 分支全覆盖）
    assert write_module._normalize_iq(1 + 2j) == (1 + 2j, False)
    assert write_module._normalize_iq((1.0, -2.0)) == (1 - 2j, False)
    assert write_module._normalize_iq("x") == (0j, True)
    # 全链路：Python complex 载荷照常送达
    stream = FakeStream()
    result = write_b210_tx_stream(stream, [[1 + 2j, 3 + 4j, 5 + 6j]], chunk_size=2)
    assert result == {
        "samples_sent": 3,
        "blocks": 2,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    assert stream.chunks == [[1 + 2j, 3 + 4j], [5 + 6j]]


def test_r170_module_level_numpy_import_contract():
    """R170：模块顶部 `import numpy as _np` 源码契约锁——numpy 为库级声明依赖
    （fn_work/requirements.txt），numpy 快速路径依赖模块级 _np 恒绑定；若后续
    改回惰性 import（_np=None 判定复活），快速路径静默失效无人察觉——本用例红。
    锁粒度（对抗 M-3 勘正）：import 行须先于任何 def/class（"顶部"=import 区惯例
    语义，非仅"模块级存在"）。改动该前提须经 fn-divide 快速通道（域四十块）。"""
    with open(write_module.__file__, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    import_index = next(
        (i for i, line in enumerate(lines) if line.startswith("import numpy as _np")),
        -1,
    )
    first_def_index = next(
        (i for i, line in enumerate(lines) if line.startswith(("def ", "class "))), -1
    )
    assert import_index != -1 and (
        first_def_index == -1 or import_index < first_def_index
    ), "write_b210_tx_stream 模块顶部须 import numpy as _np（R170 宣称收口契约——import 先于任何 def/class）"
    assert write_module._np is not None  # 顶部 import 下恒成立（防别名绑定被删）


# —— 域三十 R135/R136（B75）：逐块发送记录+收尾汇总+异常统计挂载 ——


def test_r136_per_block_logging_and_summary_same_source():
    """R136：log 在场→逐块一条（块序/请求/sent，欠载块标 underrun）+收尾汇总一条；
    汇总 ctx 与返回值同源一份计数；level 恒 "WARN"（run.log 合法字面量）。"""
    records: list[tuple[str, str, dict | None]] = []

    def log(level, message, context=None):
        records.append((level, message, context))

    stream = FakeStream(send_results=[2])  # 第 1 块 sent=2 < 请求 3 → 欠载（未超限）
    result = write_b210_tx_stream(
        stream, [[1 + 2j, 3 + 4j, 5 + 6j], [7 + 8j]], chunk_size=3, log=log
    )
    assert len(records) == 3  # 逐块 2 条 + 汇总 1 条
    assert all(level == "WARN" for level, _msg, _ctx in records)
    first_level, first_msg, first_ctx = records[0]
    assert first_ctx == {"block": 1, "requested": 3, "sent": 2}
    assert "underrun" in first_msg
    _second_level, second_msg, second_ctx = records[1]
    assert second_ctx == {"block": 2, "requested": 1, "sent": 1}
    assert "underrun" not in second_msg
    _summary_level, summary_msg, summary_ctx = records[2]
    assert summary_ctx == result  # 同源：汇总 = 返回值
    assert "samples_sent=3" in summary_msg and "blocks=2" in summary_msg


def test_r136_log_callback_exception_swallowed():
    """R136：log 回调全程抛错→吞掉不扰发送，返回统计与生命周期完好（观察面不反杀）。"""

    def bad_log(level, message, context=None):
        raise RuntimeError("log sink down")

    stream = FakeStream()
    result = write_b210_tx_stream(stream, [[1 + 2j, 3 + 4j]], chunk_size=2, log=bad_log)
    assert result == {
        "samples_sent": 2,
        "blocks": 1,
        "underruns": 0,
        "invalid_zeroed": 0,
    }
    assert stream.events == ["start", "send", "end"]


def test_r135_partial_tx_stats_on_underrun_overrun():
    """R135：欠载超限熔断→BackendError 挂 partial_tx_stats=已累计四字段。"""
    stream = FakeStream(send_results=[0, 0, 0, 0])  # 4 块全欠载 → 第 4 块 4>3 熔断
    with pytest.raises(BackendError) as excinfo:
        write_b210_tx_stream(stream, [[0j] * 12], chunk_size=3, underrun_limit=3)
    assert excinfo.value.partial_tx_stats == {
        "samples_sent": 0,
        "blocks": 4,
        "underruns": 4,
        "invalid_zeroed": 0,
    }


def test_r135_partial_tx_stats_on_send_failure():
    """R135：send 中途失败→BackendError（原异常挂 __cause__）携带失败前累计。"""
    stream = FakeStream(send_results=[3, RuntimeError("boom")])
    with pytest.raises(BackendError) as excinfo:
        write_b210_tx_stream(stream, [[1 + 2j, 2 + 3j, 4 + 5j, 6 + 7j]], chunk_size=3)
    assert isinstance(excinfo.value.__cause__, RuntimeError)
    assert excinfo.value.partial_tx_stats == {
        "samples_sent": 3,
        "blocks": 1,
        "underruns": 0,
        "invalid_zeroed": 0,
    }


def test_r135_partial_tx_stats_on_start_failure_zero():
    """R135：start() 失败→异常原样上抛且挂全 0 partial（最需诊断的场景不丢数）。"""

    class StartBoomStream(FakeStream):
        def start(self):
            raise RuntimeError("start boom")

    with pytest.raises(RuntimeError) as excinfo:
        write_b210_tx_stream(StartBoomStream(), [[1 + 2j]])
    assert excinfo.value.partial_tx_stats == {
        "samples_sent": 0,
        "blocks": 0,
        "underruns": 0,
        "invalid_zeroed": 0,
    }


def test_fast_path_numpy_slices_passed_via_capability_flag():
    """授权轮批量化：句柄声明 accepts_numpy 时 numpy 复数数组走切片快速路径
    （逐块透传 ndarray 切片、免逐样本规整）；未声明句柄（B22 契约面）仍走
    物化纯 complex 的既有路径——两径分派由能力位承载。"""
    import numpy as np

    class _NumpyCapableStream(FakeStream):
        accepts_numpy = True

    payload = (0.6 * np.exp(2j * np.pi * 0.1 * np.arange(8))).astype(np.complex64)
    stream = _NumpyCapableStream()
    result = write_b210_tx_stream(stream, [payload], chunk_size=3)
    assert result == {"samples_sent": 8, "blocks": 3, "underruns": 0, "invalid_zeroed": 0}
    # 切片透传：FakeStream 记录时 list() 物化——以数值与元素类型（np.complex64
    # 标量原样，未过 Python complex 物化）证明走了快速路径
    assert len(stream.chunks) == 3
    for chunk, offset in zip(stream.chunks, (0, 3, 6)):
        seg = payload[offset : offset + 3]
        assert len(chunk) == len(seg)
        assert all(a == b for a, b in zip(chunk, seg))
    assert all(
        type(sample) is np.complex64
        for chunk in stream.chunks for sample in chunk
    )

    # 未声明能力的同款句柄：走既有物化路径（纯 complex）
    stream2 = FakeStream()
    write_b210_tx_stream(stream2, [payload], chunk_size=3)
    assert all(
        type(s) is complex for c in stream2.chunks for s in c
    )
