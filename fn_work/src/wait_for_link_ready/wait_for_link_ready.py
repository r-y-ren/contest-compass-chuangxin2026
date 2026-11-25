"""真串口链等链路连通：逐帧取 KPI 帧到首帧有新发包为止，超时返回未连通；只消费帧、不发射、不落盘（R181）——重写规约与签名意图详见 fn_docs/responsibility.md。

R181（演进轮⑭ 2026-11-25 B101）：正式编排从启动到查基线只隔 0.75 或 5.7 秒，没有“等
链路连通”这一步；直测要先同步冷启动、等约 10 秒关联。本函数在基线窗之前补上这一步：
从 dut 迭代器逐帧取原始 KPI 帧，见到首帧 sent_delta>0 且 per_note 非 counter_reset、非
counter_reset_err 即判连通；到截止仍无→未连通（事件由调用方记、基线由调用方拒收，
全程零发射）。

取帧抛 StopIteration 分两种（沿串口流的既有约定，见 drive_nrf24_link 的
_LinkSampleStream）：流的 per_tick_idle 为真＝本拍没帧、流还活着，之后还会续流——
按尚未连通继续等到截止；为假（含没有该属性的生成器流）＝流已终结，不会再有帧——
立即判未连通，不白等到截止。
"""
from __future__ import annotations

import math
import time
from typing import Iterator

#: per_note 里表示“计数器回退（设备复位／回绕）”的两类注记——这类窗的计数器在回退，
#: 驱动重定基线、该窗不可比，sent_delta>0 也不算连通。
_COUNTER_RESET_NOTES = ("counter_reset", "counter_reset_err")
#: 活跃流空等一拍之后的小睡上限（秒）——串口流单次取帧自身会阻塞约 0.5 秒，这里只
#: 防空转紧催；小睡不越过截止时刻。
_IDLE_SLEEP_S = 0.05


def _is_finite_number(value: object) -> bool:
    """value 是否为可按 float 表示的有限数：int 或 float（bool 拒），NaN／±inf 拒。

    超出 float 可表示范围的 int（如 10**400）同样拒——不拒的话 math.isfinite 抛的是
    OverflowError，会从入参校验漏出非 ValueError（口径同 tx_watchdog）。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # int 大到转不成 float
        return False


def _is_connected_frame(frame: dict) -> bool:
    """KPI 帧是否为连通帧：sent_delta 为正有限数（bool 拒；缺键按不满足计），且
    per_note 不是计数回退注记（缺键按空串对待）。"""
    sent_delta = frame.get("sent_delta")
    if not _is_finite_number(sent_delta) or sent_delta <= 0:
        return False
    return frame.get("per_note", "") not in _COUNTER_RESET_NOTES


def wait_for_link_ready(dut_iter: Iterator[dict], timeout_s: float = 20.0) -> dict:
    """真串口链等链路连通：逐帧取 KPI 帧到首帧有新发包为止，超时返回未连通；只消费帧、不发射、不落盘（R181）（详见 fn_docs/responsibility.md）。

    输入: dut_iter（dut 帧迭代器——原始 KPI 样本 dict 的流，须具备可调用的
        __next__()；被消费的帧直接丢弃、不回传）、timeout_s（等待上限，秒：正有限
        数，bool 拒；缺省 20） /
    输出: 恰两个键 {'ready', 'waited_s'}。ready=True：取到首个连通帧——sent_delta
        为正有限数（bool 拒；缺键按不满足计）且 per_note 不是 counter_reset／
        counter_reset_err（缺键按空串对待）。ready=False：帧流已终结，或到截止仍无
        连通帧。waited_s：自调用起实际经过的秒数（float） /
    错误: timeout_s 不合格→ValueError；dut_iter 不具备可调用的 __next__()、或取到
        的帧不是 dict→TypeError——均先于取帧。取帧抛 StopIteration 分两种：
        getattr(dut_iter, "per_tick_idle", False) 为真＝串口流本拍无帧、流还活着，
        按尚未连通继续等到截止（不提前判未连通；单次取帧自身可能阻塞约 0.5 秒，
        waited_s 可略超超时值）；为假（含没有该属性的生成器流）＝流已终结、不会再
        有帧，立即返回 ready=False。取帧抛的其他异常（读线程异常、链路错误等）原样
        上抛，不重试、不吞。
    """
    if not _is_finite_number(timeout_s) or timeout_s <= 0:
        raise ValueError(f"timeout_s 须为正有限数（秒），收到 {timeout_s!r}")
    # 取帧走校验过的这个 __next__（校验与取帧同一入口）：next() 只认类型上的槽，
    # 实例属性上的 __next__ 会绕过校验、另抛一条不点名 dut_iter 的 TypeError。
    pull = getattr(dut_iter, "__next__", None)
    if not callable(pull):
        raise TypeError(
            f"dut_iter 须具备可调用的 __next__()，收到 {type(dut_iter).__name__}"
        )

    started = time.monotonic()
    deadline = started + timeout_s
    while True:
        try:
            frame = pull()
        except StopIteration:
            if not getattr(dut_iter, "per_tick_idle", False):
                # 流已终结（行流耗尽／读线程收尾／已 close；没有该属性的生成器流同按
                # 终态）：不会再有帧——立即判未连通，不白等到截止。属性每拍现读：驱动
                # 是在终态收尾时才把它翻 False。
                return {"ready": False, "waited_s": time.monotonic() - started}
            # 活跃流本拍无帧：只是尚未连通——到截止才判未连通，否则小睡后再取。
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {"ready": False, "waited_s": time.monotonic() - started}
            time.sleep(min(_IDLE_SLEEP_S, remaining))
            continue
        if not isinstance(frame, dict):
            raise TypeError(
                f"dut_iter 产出的帧须为 KPI 帧 dict，收到 {type(frame).__name__}"
            )
        if _is_connected_frame(frame):
            return {"ready": True, "waited_s": time.monotonic() - started}
        # 非连通帧：帧在来而链路未通，同样只等到截止（流不终结时靠这一处到点收尾）。
        # 这里不另睡：出帧的流自带节奏（取一帧至多阻塞约 0.5 秒），空转只在空等那一支。
        if time.monotonic() >= deadline:
            return {"ready": False, "waited_s": time.monotonic() - started}
