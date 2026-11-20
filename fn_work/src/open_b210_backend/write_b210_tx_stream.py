"""CH1 发射 IQ 流（分块/欠载检测/热更新）——重写规约与签名意图详见 fn_docs/responsibility.md。

numpy 为库级声明依赖（fn_work/requirements.txt），模块顶部 import（授权轮②快速路径
使然——同库 27 处模块级 import numpy 同型先例，2026-11-20 对抗 M-1 勘正：原"8 处"
口径失真）。"未装 numpy 的纯 Python 环境"不是本模块的支撑面（R170 宣称收口
2026-11-20：原 docstring 的"numpy 缺席环境可跑"宣称与顶部 import 矛盾——numpy 为
声明依赖的既定事实下该环境不可达，宣称勘正为如实）。
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence

import numpy as _np  # 快速路径批量化（授权轮 2026-11-17）——库内既有依赖
from typing import Any, Callable

# BackendError 单一事实源在注册表包（与 open_replay_backend / read_sigmf_timeline 同源同类）。
from src.manage_backend_registry.register_backend import BackendError

_LOGGER = logging.getLogger(__name__)

# np.complexfloating 类型缓存（至多一项，含 None——numpy 在但属性异常、或 sys.modules
# 被置假模块的病态结果）。sys.modules["numpy"]=None 产生的 ImportError 不缓存：进程内
# numpy 恢复后仍能生效（两机制缓存语义差异见函数 docstring——R170 对抗 I-3 勘正）。
_NPY_COMPLEXFLOATING_CACHE: list[type | None] = []


def _numpy_complexfloating() -> type | None:
    """解析 np.complexfloating 类型（缓存一次），两类病态场景降级 None 走纯 Python 判定。

    场景拆分（R170 对抗 I-3 勘正 2026-11-20——两机制与缓存语义不同）：
    ① sys.modules["numpy"]=None（测试置空）→ import 期 ImportError → None，**不缓存**
      （进程内 numpy 恢复后下次调用重新解析生效）；
    ② 置假模块（ModuleType 替身）→ import 正常返回假模块、getattr complexfloating
      缺失 → None，**入缓存**（与"numpy 在但属性异常"同径——病态结果驻留本进程合理）。
    延迟解析+缓存的真实收益=避免逐元素重复走 import 机制查询（发射流可达百万样本级）
    ——非"numpy 缺席环境可跑"（模块顶部 import numpy，见模块头 docstring，不可达）。
    """
    if _NPY_COMPLEXFLOATING_CACHE:
        return _NPY_COMPLEXFLOATING_CACHE[0]
    try:
        import numpy
    except ImportError:
        return None
    complexfloating = getattr(numpy, "complexfloating", None)
    resolved = complexfloating if isinstance(complexfloating, type) else None
    _NPY_COMPLEXFLOATING_CACHE.append(resolved)
    return resolved


def _is_real_number(value: object) -> bool:
    """int/float 判定（bool 显式拒收——True/False 出现在 IQ 分量位几乎必为错位）。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _normalize_iq(element: object) -> tuple[complex, bool]:
    """单元素 IQ 规整：complex（含 numpy 复数标量）转 Python complex 透传；
    (int/float, int/float) 二元组转 complex(I,Q)。

    B22 修复：numpy 2.x 起 np.complex64 标量不再是 Python complex 子类
    （complex128 仍是）——仅靠 isinstance(element, complex) 会把 complex64 载荷
    全量当垃圾置 0j。故显式接受 np.complexfloating（complex64/complex128 一并
    覆盖，统一转 Python complex：cf32 发射本就是 32 位，精度无损口径）。bool
    不受影响——np.bool_ 不是 complexfloating，照旧走垃圾路径拒收。

    其余非复数元素（裸实数/字符串/None/非二元组/含 bool 或非数分量的元组）→ 0j，
    并返回 invalid=True 供调用方累计 invalid_zeroed。
    """
    if isinstance(element, complex):
        return complex(element), False  # complex128（complex 子类）统一物化为纯 Python complex
    complexfloating = _numpy_complexfloating()
    if complexfloating is not None and isinstance(element, complexfloating):
        # np.complex64 等：非 complex 子类的 numpy 复数标量（numpy 2.x 关键缺口）。
        return complex(element), False
    if isinstance(element, (tuple, list)) and len(element) == 2:
        i, q = element
        if _is_real_number(i) and _is_real_number(q):
            return complex(i, q), False
    return 0j, True


def write_b210_tx_stream(
    stream_handle: Any,
    iq_blocks: Iterable[Sequence[Any]],
    chunk_size: int = 4096,
    *,
    underrun_limit: int = 3,
    on_progress: Callable[[int], Any] | None = None,
    log: Callable[[str, str, dict | None], Any] | None = None,
) -> dict:
    """CH1 发射 IQ 流：把基带 IQ 块迭代器分块送入鸭子发射流句柄。

    输入: stream_handle 鸭子流句柄——send(iq_chunk)→{'sent': n} 必备；start()/end()
          可选，缺方法跳过：start() 发送前调用，end() 结束后调用且异常吞掉记录
          （含欠载熔断/send 失败路径，finally 兜底）；iq_blocks IQ 块迭代器（每块
          为 Sequence，元素 complex / numpy 复数标量（np.complexfloating，含
          complex64/complex128，统一转 Python complex）/(I,Q) 二元组直接规整，
          裸实数与其他垃圾元素置 0j 并计数）；chunk_size 分块大小（默认 4096，须为正 int）；underrun_limit 欠载
          累计阈值（默认 3，某块 sent < len(chunk) 记一次欠载，累计超过阈值即
          BackendError）；on_progress 热更新回调，每块下发后以累计已发样本数调用
          （回调异常吞掉记录，不影响发送）；log 观察回调（R136，缺省 None=零记录
          零扰动——既有调用方行为不变），形态同 append_run_log 的
          (level, message, context)：每块下发后记一条（块序/请求样本数/sent 数，
          sent<请求在消息标 underrun）、正常收尾汇总一条（四字段），级别恒
          "WARN"（run.log 合法字面量，"WARNING" 会被归一并打 level_rejected）；
          回调异常吞掉记录（观察面不得反杀发送）。
    输出: {'samples_sent': 累计已发样本数, 'blocks': 已下发分块数（send 调用次数）,
          'underruns': 欠载次数, 'invalid_zeroed': 规整为 0j 的元素数}——逐块记录、
          收尾汇总与返回值同源一份计数，观察与返回不两算。
    错误: chunk_size 非正 int（bool/float/str 等拒收）→ValueError（先于 start()，
          不触碰句柄）；start()/send 抛异常→send 包装 BackendError 透传（原异常挂
          __cause__，start 原样上抛）；欠载累计超过 underrun_limit →BackendError。
          任何异常上抛前把已累计四字段统计挂异常对象 partial_tx_stats（R135 异常
          路径留痕——已挂不覆盖，调用方可据此落 last_tx_stats，统计不再只活在
          正常返回值里）。
          start() 抛异常时 finally 仍兜底尽力 end()（句柄无 end 记 skipped_end 日志）；
          返回/异常路径 end() 均尽力调用、异常吞掉记录。
    """
    # 正 int 才收：bool 是 int 子类（True==1 会被当合法块大小）、float 隐式截断掩盖笔误。
    if isinstance(chunk_size, bool) or not isinstance(chunk_size, int) or chunk_size <= 0:
        raise ValueError(f"chunk_size 必须为正整数（int，bool/float 拒收），收到: {chunk_size!r}")

    samples_sent = 0
    blocks = 0
    underruns = 0
    invalid_zeroed = 0

    def _stats_snapshot() -> dict:
        # R135/R136 同源计数：逐块记录、收尾汇总、返回值、异常挂载四用一份。
        return {
            "samples_sent": samples_sent,
            "blocks": blocks,
            "underruns": underruns,
            "invalid_zeroed": invalid_zeroed,
        }

    start = getattr(stream_handle, "start", None)
    end = getattr(stream_handle, "end", None)
    start_ok = False
    try:
        if callable(start):
            start()
            start_ok = True
        for block in iq_blocks:
            # 快速路径（授权轮 2026-11-17 批量化）：numpy 复数 dtype 数组直接
            # 切片 send——真句柄 send 本身 np.asarray(iq_chunk) 零拷贝兼容，
            # 而逐样本 _normalize_iq 规整循环 ~3M 样本/s，56MHz 宽带场景喂不上
            # 硬件消费（持续欠载→辐射断流，宽带轮读数不可信的根因）；切片为
            # memcpy 级。非 numpy/非复数 dtype（含 list/元组/垃圾元素序列）走
            # 既有逐样本路径——防御规整语义逐字不变，invalid_zeroed 如实计
            # （快速路径输入已是复数数组，规整零命中恒 0）。
            fast_block = (
                _np is not None
                and getattr(stream_handle, "accepts_numpy", False)
                and isinstance(block, _np.ndarray)
                and block.dtype.kind == "c"
            )
            for offset in range(0, len(block), chunk_size):
                if fast_block:
                    chunk = block[offset : offset + chunk_size]
                else:
                    chunk = []
                    for element in block[offset : offset + chunk_size]:
                        sample, invalid = _normalize_iq(element)
                        if invalid:
                            invalid_zeroed += 1
                        chunk.append(sample)
                try:
                    result = stream_handle.send(chunk)
                except Exception as exc:
                    raise BackendError(
                        f"B210 TX 流 send 失败（第 {blocks + 1} 块，"
                        f"已发 {samples_sent} 样本）: {exc}"
                    ) from exc
                # 契约为 {'sent': n}；非 dict 返回视为 0（走欠载口径暴露坏契约）。
                sent = result.get("sent", 0) if isinstance(result, dict) else 0
                samples_sent += sent
                blocks += 1
                if log is not None:
                    # R136 逐块记录（超限熔断 raise 前发出，最关键的块不缺席）；
                    # 回调异常吞掉——观察面不得反杀发送。
                    try:
                        log(
                            "WARN",
                            f"TX send 块 {blocks}: 请求 {len(chunk)} / sent {sent}"
                            + ("（underrun）" if sent < len(chunk) else ""),
                            {"block": blocks, "requested": len(chunk), "sent": sent},
                        )
                    except Exception as exc:  # noqa: BLE001 - 记录失败=丢一条日志
                        _LOGGER.warning(
                            "TX send 记录回调异常（吞掉，发送继续）: %s: %s",
                            type(exc).__name__,
                            exc,
                        )
                if sent < len(chunk):
                    underruns += 1
                    if underruns > underrun_limit:
                        raise BackendError(
                            f"B210 TX 流欠载超限: 累计 {underruns} 次超过 "
                            f"underrun_limit={underrun_limit}（已发 {samples_sent} 样本）"
                        )
                if on_progress is not None:
                    try:
                        on_progress(samples_sent)
                    except Exception as exc:
                        _LOGGER.warning(
                            "on_progress 回调异常（吞掉，发送继续）: %s: %s",
                            type(exc).__name__,
                            exc,
                        )
    except BaseException as exc:
        # R135 异常路径留痕：任何异常上抛前把已累计统计挂异常对象（已挂不覆盖）——
        # 欠载超限/send 失败/start 失败/迭代器异常一视同仁，最需诊断的场景不丢数。
        if not hasattr(exc, "partial_tx_stats"):
            exc.partial_tx_stats = _stats_snapshot()
        raise
    finally:
        # 返回/异常路径（含 start() 抛异常）end() 均尽力兜底；句柄无 end 可调且 start
        # 已失败时显式记 skipped_end——不静默丢掉突发终止。
        if callable(end):
            try:
                end()
            except Exception as exc:
                _LOGGER.warning(
                    "end() 异常（吞掉，不影响返回）: %s: %s", type(exc).__name__, exc
                )
        elif callable(start) and not start_ok:
            _LOGGER.warning(
                "skipped_end: start() 抛异常且流句柄无可调用的 end()，突发终止未发出"
            )

    if log is not None:
        # R136 收尾汇总（正常路径；异常路径经 partial_tx_stats 挂异常对象，不走此条）。
        try:
            log(
                "WARN",
                "TX send 汇总: "
                f"samples_sent={samples_sent} blocks={blocks} "
                f"underruns={underruns} invalid_zeroed={invalid_zeroed}",
                _stats_snapshot(),
            )
        except Exception as exc:  # noqa: BLE001 - 同逐块：观察面不反杀
            _LOGGER.warning(
                "TX send 汇总记录回调异常（吞掉）: %s: %s", type(exc).__name__, exc
            )
    return _stats_snapshot()
