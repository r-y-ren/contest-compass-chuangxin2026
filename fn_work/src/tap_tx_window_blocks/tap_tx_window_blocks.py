"""发射窗监测采集装配（录音窗覆盖发射窗，R88；B210 并发采集+交窗时间戳，R98）——重写规约与签名意图详见 fn_docs/responsibility.md R88/R98 功能块。

交错缝=阶梯档间停留 dwell：sim 由 dwell_cb 取代 time.sleep，切片睡眠间逐 tick 有界拉
backend.read_samples，块经 shared/normalize_monitor_block 归一（sim 元组块=拉取时刻盖戳）入 ctx['tx_window_blocks'] 缓冲；B210（R98）改由装配期采集线程循环
read_samples(1)→归一（dict 门控盖主机单调毫秒戳、原块序号降级 block_index）→追加
缓冲，dwell_cb 只做切片停检（阶梯驻留恢复标称节奏）。采集阶段 record_run_streams
监测源前置消费该缓冲（预归一块 ts 不重盖）——SigMF 录音与 monitor.csv 因此含发射窗
内容（sim 下为环回块：含样式调制、meta 无 synthetic 标注），交窗硬判据落地。

启用白名单=backend capabilities kind ∈ {sim, b210}（统一编排用户裁决）；replay 回放
时间线自洽不启用（后置采集即其语义）。急停：dwell 分片停检置位→EmergencyStopRequested
（run_demo 定义，延迟导入防环导），沿 ladder「先停发射再透传」既有路径；装配返回的
close 在 ladder 停发射之后 join 采集线程（≤1s，线程异常主线程重抛）。
"""

import logging
import math
import threading
import time
import traceback
from numbers import Real

from src.shared.normalize_monitor_block import normalize_monitor_block

# ---- 装配定桩常量（模块级单一事实源，可调）----
_DEFAULT_SLICE_S = 0.05  # dwell 切片时长上限（秒）：数十毫秒量级——够细不漏窗内块、够粗不空转。
_DEFAULT_BLOCKS_PER_TICK = 4  # 每 tick 拉取块数上限：有界防失控（发射窗内逐片拉取的预算）。
_ENABLED_KINDS = frozenset({"sim", "b210"})  # 启用白名单（统一编排用户裁决；replay 后置采集即其语义）。
#: 发射窗采集缓冲上限（R98③，与 record_run_streams.max_monitor_blocks 缺省同值）：
#: B210 采集线程到顶即停拉并注记 capture_capped——已采块保留、只少采不丢采；
#: 采集泵前置消费仍计入 record_run_streams 的同一总预算，不放大。
_DEFAULT_MAX_MONITOR_BLOCKS = 1000
#: close 的 join 上限（秒）：急停延迟上界=切片 50ms+join 1s（R98 边界口径）。
_DEFAULT_JOIN_TIMEOUT_S = 1.0
_CAPTURE_THREAD_NAME = "b210-tx-window-capture"

_LOGGER = logging.getLogger(__name__)


def tap_tx_window_blocks(ctx: dict) -> "dict | None":
    """发射窗监测采集装配器（sim 只装配不拉取；B210 装配期启动并发采集线程）。

    :param ctx: 运行上下文——backend（能力探测对象）、停检凭据取 ctx.get('stop')
        （None=不停检口径）、可选 ctx.get('log')（manage_run 的 run.log 回调，
        采集线程到顶/join 超时注记走此回调，缺省回退模块 logging）。
    :return: 启用（backend 在位+capabilities()['kind'] ∈ {sim, b210}+read_samples
        可调用）→ {'dwell_cb': 分片停留回调, 'blocks': 块缓冲引用,
        'close': 收尾回调}，且块缓冲挂 ctx['tx_window_blocks']；不满足白名单
        （replay/无 backend/无 read_samples）→ None 且不写 ctx 键（调用方不接线，
        后置采集语义保持）。

        - sim：dwell_cb 逐片同步拉取（既有路径零改动），close 为空操作（幂等）。
        - b210（R98②）：装配期启动采集线程——循环 ``read_samples(1)``→
          shared/normalize_monitor_block 归一（B210 dict 门控盖主机单调毫秒戳）→
          追加缓冲；dwell_cb 不再拉数据，只做切片睡眠+停检（阶梯驻留恢复标称
          节奏）。close 必须在**先停发射之后**调用：置停止旗→join（≤1s，超时
          如实注记不抛）→线程内暂存异常在主线程重抛；close 幂等。
    :raises: 装配期不捕获（能力探测只读不试拉）；采集线程异常在 close 时重抛。
    """
    if not isinstance(ctx, dict):
        # 宽松不抛：ctx 形状校验归 gb 协议调用方（execute_gb42590_protocol 已校验）。
        return None
    backend = ctx.get("backend")
    capabilities_getter = getattr(backend, "capabilities", None)
    if not callable(capabilities_getter):
        # 无 capabilities 方法（含 backend 缺失/None）→ 视为不启用（防御不抛）。
        return None
    caps = capabilities_getter()
    if not isinstance(caps, dict):
        # 能力元数据非 dict → 视为不启用（防御不抛——装配期只读探测）。
        return None
    kind = caps.get("kind")
    if kind not in _ENABLED_KINDS:
        # replay/未知 kind：后置采集语义保持——不写 ctx 键，调用方不接线。
        return None
    if not callable(getattr(backend, "read_samples", None)):
        # 白名单 kind 但缺拉取契约 → 不接线（探测只读，不试拉验证）。
        return None
    blocks: list = []
    ctx["tx_window_blocks"] = blocks
    log = ctx.get("log")
    log = log if callable(log) else None
    if kind == "b210":
        # R98②：并发采集线程（仅 B210）；dwell_cb 退化为纯停留（切片+停检）。
        cap_raw = ctx.get("max_tx_window_blocks")
        cap = (
            int(cap_raw)
            if isinstance(cap_raw, int) and not isinstance(cap_raw, bool) and cap_raw > 0
            else _DEFAULT_MAX_MONITOR_BLOCKS
        )
        handle = _start_b210_capture_thread(
            backend, blocks, ctx.get("stop"), cap, log
        )
        try:
            dwell_cb = _make_tick_dwell_cb(
                backend,
                blocks,
                ctx.get("stop"),
                _DEFAULT_SLICE_S,
                _DEFAULT_BLOCKS_PER_TICK,
                pull_blocks=False,
            )
        except BaseException:
            # 线程已启动后装配期异常：先停采集线程再透传（不漏 reader）。
            try:
                _stop_capture_thread(handle, _DEFAULT_JOIN_TIMEOUT_S)
            except BaseException:  # noqa: BLE001 - 不掩盖原始装配异常
                pass
            raise

        def close() -> None:
            _stop_capture_thread(handle, _DEFAULT_JOIN_TIMEOUT_S)

        return {"dwell_cb": dwell_cb, "blocks": blocks, "close": close}

    # sim：既有同步拉取路径零改动；close 空操作（统一装配形状，幂等）。
    dwell_cb = _make_tick_dwell_cb(
        backend, blocks, ctx.get("stop"), _DEFAULT_SLICE_S, _DEFAULT_BLOCKS_PER_TICK
    )

    def close() -> None:
        return None

    return {"dwell_cb": dwell_cb, "blocks": blocks, "close": close}


def _make_tick_dwell_cb(
    backend: object,
    blocks: list,
    stop: object,
    slice_s: float,
    max_blocks_per_tick: int,
    pull_blocks: bool = True,
):
    """dwell 分片停留回调工厂（纯编排：切片睡眠/停检/tick 三步均已定桩或下探）。

    工厂期即参数域校验（发射前拒绝口径，与 run_power_ladder._dwell_seconds 风格
    一致）：slice_s 须正有限实数（拒 bool/非实数/NaN/±inf/非正）、max_blocks_per_tick
    须正整数（拒 bool/非整数/非正）——非法 ValueError。产出的 dwell_cb 闭包持有
    backend/blocks/stop/slice_s/max_blocks_per_tick。

    :param backend: 具备 read_samples 的监测后端。
    :param blocks: 块缓冲列表（_pull_tick 的追加目标）。
    :param stop: 停检凭据容器（形如 {'flag': bool}；None=不停检）。
    :param slice_s: 切片时长上限（秒，正数；dwell 实际切片 ≤ min(dwell, slice_s)）。
    :param max_blocks_per_tick: 每 tick 拉取块数上限（正整数）。
    :param pull_blocks: True（sim 缺省）=逐片同步拉取；False（B210，R98②）=不拉
        数据，只做切片睡眠+停检（数据由装配期采集线程承载，dwell 恢复标称节奏）。
    :return: dwell_cb(dwell_s) 回调——每次调用执行「dwell 切片逐片：停检→(tick)→
        sleep」；dwell_s=0（或宽松归一后为 0）保底一次「停检→(tick)」（发射窗极短
        也须采到窗内容——交窗硬判据兜底），返回 None。dwell_s 域校验归
        run_power_ladder 发射前拒绝，此处宽松：不可转/非有限/负数一律按 0 处理
        （保底一 tick），不引入新异常类型。
    :raises ValueError: 工厂期参数域拒绝（slice_s/max_blocks_per_tick 非法）。
    :raises EmergencyStopRequested: 经产出回调：停旗置位（函数体内延迟导入
        src.run_demo.run_demo——tap 模块不得顶层 import run_demo，防环导）。
    :raises Exception: 经产出回调：read_samples 异常原样上抛（由 ladder 停发射后透传；
        pull_blocks=False 时不拉取，无此路径）。
    """
    if isinstance(slice_s, bool) or not isinstance(slice_s, Real):
        raise ValueError(f"slice_s 必须为实数（bool/非数值一律拒绝）：{slice_s!r}")
    slice_seconds = float(slice_s)
    if not math.isfinite(slice_seconds):
        raise ValueError(f"slice_s 必须为有限数（拒 NaN/±inf）：{slice_s!r}")
    if slice_seconds <= 0.0:
        raise ValueError(f"slice_s 必须为正数（切片时长上限），实际: {slice_seconds}")
    if isinstance(max_blocks_per_tick, bool) or not isinstance(max_blocks_per_tick, int):
        raise ValueError(
            f"max_blocks_per_tick 必须为整数（bool 一律拒绝）：{max_blocks_per_tick!r}"
        )
    if max_blocks_per_tick <= 0:
        raise ValueError(f"max_blocks_per_tick 必须为正整数，实际: {max_blocks_per_tick}")

    def _raise_if_stopped_at_slice() -> None:
        # 停检口径同 run_demo._stop_requested：仅 dict 形状认停旗（None/非 dict 忽略）。
        if _stop_flag_set(stop):
            # 延迟导入防环导：run_demo 装配链（后续批次）将引用本模块，本模块
            # 顶层 import run_demo 会成环——仅停旗命中才付这笔导入成本。
            from src.run_demo.run_demo import EmergencyStopRequested

            raise EmergencyStopRequested(
                "急停旗已置位（stop['flag']=True，dwell 分片停检——协作中止）"
            )

    def dwell_cb(dwell_s: float) -> None:
        # 宽松归一（域校验归 run_power_ladder 发射前拒绝）：不可转 float/非有限/
        # 负数一律按 0 处理——保底一 tick，不抛新类型。
        try:
            total = float(dwell_s)
        except (TypeError, ValueError):
            total = 0.0
        if not math.isfinite(total) or total < 0.0:
            total = 0.0
        remaining = total
        while True:
            _raise_if_stopped_at_slice()
            if pull_blocks:
                _pull_tick(backend, blocks, max_blocks_per_tick)
            if remaining <= 0.0:
                break  # dwell=0 场景：进入循环首片即保底（停检→tick 已执行）
            nap = min(remaining, slice_seconds)
            time.sleep(nap)
            remaining -= nap

    return dwell_cb


def _pull_tick(backend: object, blocks: list, max_blocks: int) -> None:
    """单次有界拉取：read_samples 返回块列表逐块归一盖戳入缓冲；空读静默返回。

    返回值非 list（含 None/单块）按空读静默——sim/B210 契约为 list，宽松容错与
    _tee_backend_stream 的空读口径一致（发射尚未泵出/源耗尽皆非错误）。

    :param backend: 具备 read_samples(max_blocks) 契约的监测后端。
    :param blocks: 块缓冲列表（副作用=追加归一块 dict；ts=拉取时刻盖戳——sim 元组块与 B210 dict 门控块同为主机单调毫秒域）。
    :param max_blocks: 本次拉取块数上限（正整数）。
    :raises: read_samples 异常原样上抛（停发射路径归调用链上层）。
    """
    result = backend.read_samples(max_blocks)
    if not isinstance(result, list):
        # 非 list（None/单块）按空读：不追加不抛（空读口径见 docstring）。
        return
    for raw in result:
        blocks.append(normalize_monitor_block(raw))


def _stop_flag_set(stop: object) -> bool:
    """停旗判定（与 run_demo._stop_requested 同口径）：仅 dict 形状认 'flag'。"""
    return isinstance(stop, dict) and bool(stop.get("flag"))


def _log_capture(handle: dict, level: str, message: str, context: dict | None = None) -> None:
    """采集线程/close 注记出口：优先 ctx['log']（run.log），缺省模块 logging；永不抛。"""
    payload = dict(context or {})
    logger = handle.get("log")
    if callable(logger):
        try:
            logger(level, message, payload)
            return
        except Exception:  # noqa: BLE001 - 日志绝不反杀采集/close 路径
            pass
    try:
        _LOGGER.log(
            {"ERROR": logging.ERROR, "WARN": logging.WARNING, "INFO": logging.INFO}.get(
                level, logging.INFO
            ),
            "%s: %s",
            message,
            payload,
        )
    except Exception:  # noqa: BLE001 - 日志绝不反杀采集/close 路径
        pass


def _note_capture_capped(handle: dict, max_blocks: int, blocks: list) -> None:
    """到顶注记（只记一次）：capture_capped——停止拉取、已采块保留（不丢采）。"""
    handle["capped"] = True
    message = (
        f"capture_capped: B210 发射窗采集缓冲达到上限 {max_blocks} 块，"
        f"停止拉取（已采 {len(blocks)} 块保留，只少采不丢采）"
    )
    handle["notes"].append(message)
    _log_capture(
        handle,
        "WARN",
        message,
        {"capped": True, "blocks": len(blocks), "max_blocks": max_blocks},
    )


def _start_b210_capture_thread(backend, blocks, stop, max_blocks, log=None):
    """B210 采集线程主体：循环 read_samples(1)→归一→append；停旗/到顶退出；异常暂存。

    输入: backend+缓冲+stop+上限 / 输出: 线程句柄 dict（thread/stop_event/error/
    notes/capped/closed 等）/ 错误: 读异常存入 error 槽由 close 重抛（线程自身不抛）。

    线程只做「拉→归一→追加」：共享 normalize_monitor_block 的 B210 dict 门控在
    拉取时刻盖主机单调毫秒戳（交窗时间基础），原块序号降级 block_index。外部
    停旗（stop['flag']）与 close 的 stop_event 均使循环退出；缓冲达到 max_blocks
    即停拉并注记 capture_capped（已采块保留）。
    """
    if isinstance(max_blocks, bool) or not isinstance(max_blocks, int) or max_blocks <= 0:
        raise ValueError(f"max_blocks 必须为正整数，实际: {max_blocks!r}")
    handle: dict = {
        "thread": None,
        "stop_event": threading.Event(),
        "stop": stop,
        "error": None,
        "error_traceback": None,
        "capped": False,
        "notes": [],
        "closed": False,
        "join_ms": None,
        "join_timeout": False,
        "max_blocks": max_blocks,
        "log": log,
    }

    def _capture_loop() -> None:
        while not handle["stop_event"].is_set():
            if _stop_flag_set(handle.get("stop")):
                return  # 急停停旗：采集侧先退，close 随 ladder 停发射后 join
            if len(blocks) >= max_blocks:
                _note_capture_capped(handle, max_blocks, blocks)
                return
            try:
                result = backend.read_samples(1)
            except BaseException as exc:  # noqa: BLE001 - 暂存待 close 主线程重抛
                handle["error"] = exc
                handle["error_traceback"] = traceback.format_exc()
                _log_capture(
                    handle,
                    "ERROR",
                    f"B210 采集线程读取异常（停拉，close 时主线程重抛）: "
                    f"{type(exc).__name__}: {exc}",
                    {"blocks": len(blocks)},
                )
                return
            if not isinstance(result, list):
                # 非 list 按空读静默（与 _pull_tick 同口径）；B210 契约恒 list。
                continue
            try:
                for raw in result:
                    if handle["stop_event"].is_set():
                        return
                    if len(blocks) >= max_blocks:
                        _note_capture_capped(handle, max_blocks, blocks)
                        return
                    blocks.append(normalize_monitor_block(raw))
            except BaseException as exc:  # noqa: BLE001 - 归一/追加异常同样暂存重抛
                handle["error"] = exc
                handle["error_traceback"] = traceback.format_exc()
                _log_capture(
                    handle,
                    "ERROR",
                    f"B210 采集线程归一/追加异常（停拉，close 时主线程重抛）: "
                    f"{type(exc).__name__}: {exc}",
                    {"blocks": len(blocks)},
                )
                return

    thread = threading.Thread(
        target=_capture_loop, name=_CAPTURE_THREAD_NAME, daemon=True
    )
    handle["thread"] = thread
    thread.start()
    return handle


def _stop_capture_thread(handle, timeout_s=1.0):
    """置停止旗→join（≤timeout）→超时注记→错误槽非空则重抛；幂等。

    输入: 线程句柄/错误槽 / 输出: 无（注记与 join_ms 写回 handle）/ 错误: 线程异常
    重抛（同对象，首次 close 抛出）；join 超时不抛只注记（如实留痕不吞）。
    close 幂等：closed 已置位再次调用直接返回（含首抛后再 close 不重复抛）。
    """
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, Real):
        raise ValueError(f"timeout_s 必须为实数（bool/非数值一律拒绝）：{timeout_s!r}")
    timeout_seconds = float(timeout_s)
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0.0:
        raise ValueError(f"timeout_s 必须为正有限数，实际: {timeout_seconds}")
    if not isinstance(handle, dict) or handle.get("closed"):
        # 非句柄/已 close：幂等返回（首抛后 closed 已置位，不重复抛）。
        return None
    handle["closed"] = True
    stop_event = handle.get("stop_event")
    if stop_event is not None:
        stop_event.set()
    thread = handle.get("thread")
    started = time.monotonic()
    started_ms = started * 1000.0
    if thread is not None:
        thread.join(timeout_seconds)
    elapsed_ms = (time.monotonic() - started) * 1000.0
    handle["join_ms"] = elapsed_ms
    alive = thread is not None and thread.is_alive()
    handle["join_timeout"] = alive
    if alive:
        message = (
            f"join_timeout: B210 采集线程 join 超时（>{timeout_seconds}s，"
            f"实测 {elapsed_ms:.1f}ms）——fail-closed：抛错中止本轮，"
            f"禁止主线程与存活采集线程同时读同一 RX 流"
        )
        handle["notes"].append(message)
        _log_capture(
            handle,
            "WARN",
            message,
            {
                "join_ms": round(elapsed_ms, 3),
                "join_timeout": True,
                "join_started_monotonic_ms": started_ms,
                "monotonic_ms": time.monotonic() * 1000.0,
            },
        )
        raise RuntimeError(message)
    else:
        _log_capture(
            handle,
            "INFO",
            "B210 发射窗采集线程已停止（先停发射后 join）",
            {
                "join_ms": round(elapsed_ms, 3),
                "join_timeout": False,
                "join_started_monotonic_ms": started_ms,
                "capped": bool(handle.get("capped")),
                "monotonic_ms": time.monotonic() * 1000.0,
            },
        )
    error = handle.get("error")
    if error is not None:
        # 先置 closed 再抛：重复 close 不重复抛（幂等）；异常不吞，主线程原对象重抛。
        handle["error_raised"] = True
        raise error
    return None
