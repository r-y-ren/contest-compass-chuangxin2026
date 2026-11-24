"""串口行流读取基建——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节+域三十六功能块。

〔新增·演进轮⑫ 2026-11-15（R156）：DUT 帧流读线程接入的共用底座——
probe 非侵入配方开串口（timeout 构造+rts/dtr=False 后 open，防板卡自动
复位清计数=B69 实证）+后台读线程分块读（timeout 逐块+手工切行，防
readline 无换行挂死=probe 先例）+线程安全行队列（界内丢旧+drop 计数）
+停止句柄（stop 事件→join→close，关失败吞错不掩盖主错）。〕

〔A1·演进轮⑫ 2026-11-15（R158）：serial_queue_lines 按 tick 行迭代器——
旧消费侧（双 drive 本地 while-True 生成器）在 queue.Empty 后内部续轮 get，
读线程存活期内单次 next() 永不归还（静默但开着的口=消费方停检/其余路全
卡死）；本类为自定义迭代器（非生成器，StopIteration 后可复活），消费形态
锁定手动 next。〕

〔演进轮⑭ B98 2026-11-25（R176）：入队行带到达时刻——读线程入队的每一行由
str 改为 str 子类 StampedLine（只多一个属性 arrival_ts＝该行被读线程完整读完、
即将入队那一刻的主机单调毫秒，即帧到达时刻）；相等比较与解析零变，丢最旧/
计 drop 等语义零变。帧到达时刻只有在读线程入队时才取得到：驱动在取到帧时才
构造样本，burst 模式下帧在发射结束后才成批取走，拿取走时刻充当到达时刻是
错的。〕
"""
from __future__ import annotations

import math
import queue
import threading
import time

__all__ = ["LinkError", "serial_queue_lines", "start_serial_line_reader"]

#: 缺省波特率（与两固件 Serial.begin(115200) 一致，probe 同款）。
_DEFAULT_BAUD = 115200

#: 逐块读超时缺省（秒）——deadline 由逐块 read 承载（readline 挂死防线），
#: 该值同时决定 stop_event 置位后读线程收尾的最大迟延。
_DEFAULT_READ_TIMEOUT_S = 0.1

# pyserial 缺失时随 LinkError 给出的安装提示（沿两 drive 既有口径）。
_INSTALL_HINT = "pip install pyserial"

#: 真串口链（帧数口径分档消费方参考）：probe 同款 8N1 固定。
_BYTESIZE = 8
_PARITY = "N"
_STOPBITS = 1


class LinkError(RuntimeError):
    """串口行流读取基建错误（pyserial 缺失/缺 port）——链路从未建立，
    调用方不得因此触发停发射（沿 drive 既有口径）。"""


class StampedLine(str):
    """带到达时刻的行字符串（演进轮⑭ B98·R176）：str 子类，只多一个属性
    arrival_ts（float——该行被读线程完整读完、即将入队那一刻的主机单调毫秒
    time.monotonic()*1000.0，与发射区间登记 record_emission_span 同一个钟，
    即帧到达时刻；stop_transmit_safely 结果里的 ts 是 UTC ISO 串、不是这个钟）。
    作为 str：相等比较、len、解析、拼接零变；属性经行队列与 serial_queue_lines
    原样透出。不在 __all__ 内（消费方按需显式 import）。可 copy／pickle 往返
    （__getnewargs__——B98 批间门处置）。
    到达时刻是上界（B98 批间门处置，对抗审查实测）：戳取在读线程醒来入队之时，
    常态偏差在数毫秒内；读线程被长持 GIL 的线程压制时会偏晚——偏晚量可达压制
    时长，相邻两行可能同戳。
    """

    __slots__ = ("arrival_ts",)

    def __new__(cls, line: str, arrival_ts: float) -> "StampedLine":
        obj = super().__new__(cls, line)
        obj.arrival_ts = arrival_ts
        return obj

    def __getnewargs__(self) -> tuple[str, float]:
        """copy／pickle 的重建实参（str 内容与到达时刻原样）。"""
        return (str(self), self.arrival_ts)


def _resolve_params(serial_config: dict, max_queue: int) -> tuple[object, int, float]:
    """形状校验（不触达串口）：坏形状抛 ValueError；port 缺失不强判（交主流程
    统一 LinkError 口径，与 probe 单口探测「构造前不判定」同层）。"""
    if not isinstance(serial_config, dict):
        raise ValueError(
            f"serial_config 必须为 dict（port/baud/read_timeout_s），"
            f"实际类型: {type(serial_config).__name__}"
        )
    baud = serial_config.get("baud", _DEFAULT_BAUD)
    if isinstance(baud, bool) or not isinstance(baud, int) or baud <= 0:
        raise ValueError(f"serial_config['baud'] 必须为正整数，收到 {baud!r}")
    read_timeout_s = serial_config.get("read_timeout_s")
    if read_timeout_s is None:
        read_timeout_s = _DEFAULT_READ_TIMEOUT_S
    if (
        isinstance(read_timeout_s, bool)
        or not isinstance(read_timeout_s, (int, float))
        or not math.isfinite(read_timeout_s)
        or read_timeout_s <= 0
    ):
        raise ValueError(
            f"serial_config['read_timeout_s'] 须为正有限数，收到 {read_timeout_s!r}"
        )
    if isinstance(max_queue, bool) or not isinstance(max_queue, int) or max_queue < 1:
        raise ValueError(f"max_queue 必须为 >=1 的整数，收到 {max_queue!r}")
    return serial_config.get("port"), baud, float(read_timeout_s)


def start_serial_line_reader(serial_config: dict, max_queue: int = 1000) -> dict:
    """串口行流读取句柄（后台线程→行队列）。

    输入: serial_config（port 必填 str/baud 缺省 115200/read_timeout_s 可选
        （逐块读超时秒，缺省 0.1——deadline 由逐块 read 承载，禁 readline：
        无换行洪泛下 readline 永不超时挂死=B69/probe 实证））+max_queue
        （行队列上界，缺省 1000——界内丢最旧行并计 drop）
    输出: 句柄 dict:
        'queue'（queue.Queue[str]，行含换行符，utf-8/replace 解码；演进轮⑭ B98
        （R176）起行为 StampedLine——str 子类，多 arrival_ts（帧到达时刻，主机
        单调毫秒），不取该属性的消费方零变）；
        'stop_event'（threading.Event——调用方置位请求收尾）；
        'dropped'（callable→int，线程安全 drop 计数读数）；
        'error'（callable→Exception|None，读线程捕获的首个读期异常——
        捕获后线程即收尾，消费方据此走「源异常」处置）；
        'alive'（callable→bool，读线程存活读数——False 且队列排空即流终）；
        'join'（callable(timeout=None)——置 stop（幂等防御，正常由调用方先
        置）→join 读线程→关串口（关失败吞错不掩盖主错；可重复调用））；
        'port'（str 串口名）。
        停止语义=调用方置 stop_event→线程自然收尾→join()→关串口；收尾时
        窗尾残行（无换行尾块）弃置不补帧（消费方已在关闭路径，补帧无人消费）。
    错误: pyserial 缺失/缺 port→LinkError（不停发射沿 drive 既有口径）；
        打开失败原异常上抛；serial_config/max_queue 形状错→ValueError。
    """
    port, baud, read_timeout_s = _resolve_params(serial_config, max_queue)

    try:
        import serial  # 延迟导入：无 pyserial 的环境走到这里才报 LinkError
    except ImportError as exc:
        raise LinkError(
            f"pyserial 未安装或不可用（{exc}）：串口行流读取需先安装（{_INSTALL_HINT}）"
        ) from exc
    if not port or not isinstance(port, str):
        raise LinkError(
            f"serial 源缺少可用 port（serial_config['port']={port!r}）："
            "请提供如 '/dev/ttyUSB0' 的串口名"
        )

    # probe 非侵入配方（B69 现场修复，probe_serial_ports:78-85 同款）：先构造
    # 不连口→rts/dtr 置 False（防经复位电路把板卡复位清计数）→再 open()。
    ser = serial.Serial(
        baudrate=baud, bytesize=_BYTESIZE, parity=_PARITY, stopbits=_STOPBITS,
        timeout=read_timeout_s,
    )
    ser.port = port
    ser.rts = False
    ser.dtr = False
    ser.open()  # 打开失败：原异常上抛（由调用方统一处置）

    line_queue: queue.Queue = queue.Queue(maxsize=max_queue)
    stop_event = threading.Event()
    state = {"dropped": 0, "error": None}
    state_lock = threading.Lock()

    def _enqueue(line: str) -> None:
        """界内丢弃策略：队列满→丢最旧行+计 drop（如实计数），新行必入。

        演进轮⑭ B98（R176）：入队行带到达时刻 StampedLine(line, 主机单调毫秒)
        ——戳取在该行被读线程完整读完、即将入队的那一刻（即帧到达时刻；先于
        丢最旧处置打戳，界内丢弃耗时不推后到达时刻）。
        """
        stamped = StampedLine(line, time.monotonic() * 1000.0)
        while True:
            try:
                line_queue.put_nowait(stamped)
                return
            except queue.Full:
                try:
                    line_queue.get_nowait()  # 丢最旧
                except queue.Empty:  # 并发消费方抢先取走：不算 drop，重试入队
                    continue
                with state_lock:
                    state["dropped"] += 1

    def _reader_loop() -> None:
        """后台读线程：分块读+手工切行（禁 readline——无换行洪泛挂死防线）。"""
        buf = bytearray()
        while not stop_event.is_set():
            try:
                chunk = ser.read(ser.in_waiting or 1)
            except Exception as exc:  # noqa: BLE001 - 读期异常（设备拔出等）留档供消费方处置
                with state_lock:
                    if state["error"] is None:
                        state["error"] = exc
                return
            if not chunk:  # 本块超时无数据：回到 stop 检查（不阻塞收尾）
                continue
            buf.extend(chunk)
            while b"\n" in buf:
                line, _, rest = bytes(buf).partition(b"\n")
                buf = bytearray(rest)
                _enqueue((line + b"\n").decode("utf-8", "replace"))
            # 窗尾残行留在 buf 缓冲到下块（probe 同款）；stop 收尾时弃置。

    thread = threading.Thread(
        target=_reader_loop, name=f"serial-line-reader:{port}", daemon=True
    )
    thread.start()

    def _dropped() -> int:
        with state_lock:
            return state["dropped"]

    def _error():
        with state_lock:
            return state["error"]

    def _join(timeout: float | None = None) -> None:
        stop_event.set()  # 幂等防御：正常协议由调用方先置（置位即收尾请求）
        thread.join(timeout)
        try:
            ser.close()
        except Exception:  # noqa: BLE001 - 关闭失败不得掩盖主结果/主错误
            pass

    return {
        "queue": line_queue,
        "stop_event": stop_event,
        "dropped": _dropped,
        "error": _error,
        "alive": lambda: thread.is_alive(),
        "join": _join,
        "port": port,
    }


class serial_queue_lines:
    """读线程句柄行队列→按 tick 消费的行迭代器（A1/R158：静默口不卡死编排）。

    自定义迭代器类（非生成器）：__next__ 单次 queue.get(timeout_s)——行到达
    即返回；本 tick 无帧 raise StopIteration 且 per_tick_idle 在位（True），
    消费方手动 next 凭该属性区分「本 tick 空（跨 tick 复活续流）」与「真
    耗尽」。生成器 StopIteration 后不可复活、自定义类可以——消费形态锁定
    手动 next（for 循环会把本 tick 空当流终，不得使用）。

    读线程留档异常与退出语义沿旧消费侧生成器逐位不变：Empty 时读线程已收尾
    且队列排空→留档异常原样上抛（交上层「先停发射再包 LinkError」；此后恒
    StopIteration）；无错则真耗尽（per_tick_idle 翻 False，此后恒
    StopIteration）。stop_event 置位→读线程自然收尾→join 后即走真耗尽支。
    """

    #: 分档键：True=活跃流（StopIteration 意为本 tick 无帧，可复活续流）；
    #: 真耗尽/留档异常后实例翻 False（消费方据此走终态处置）。
    per_tick_idle = True

    def __init__(self, handle: dict, timeout_s: float = 0.5) -> None:
        self._handle = handle
        self._queue: queue.Queue = handle["queue"]
        self._timeout_s = timeout_s
        self._exhausted = False

    def __iter__(self) -> "serial_queue_lines":
        return self

    def __next__(self) -> object:
        if self._exhausted:
            raise StopIteration
        try:
            return self._queue.get(timeout=self._timeout_s)
        except queue.Empty:
            if not self._handle["alive"]() and self._queue.empty():
                self._exhausted = True
                self.per_tick_idle = False
                error = self._handle["error"]()
                if error is not None:
                    raise error
            raise StopIteration
