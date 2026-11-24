"""NRF24 链路驱动：计数帧流（丢包/重传，无 RSSI 口径）——重写规约与签名意图详见 fn_docs/responsibility.md。

编排口径（单帧解析归 parse_nrf24_frame、安全停发射归 stop_transmit_safely，本函数
只做流驱动）：串口行流 → 逐帧解析 → 增量 KPI 样本迭代器。serial 源经 shared
start_serial_line_reader（R156 读线程接入：probe 非侵入配方开串口+后台分块读+行
队列）+ serial_queue_lines 按 tick 行迭代（A1/R158：单次 next() 至多等一个
queue.get tick 即归还——本 tick 无帧以 StopIteration+per_tick_idle=True 透传，
静默口不卡死编排停检/其余路；帧到达跨 tick 复活续流）。与
drive_esp32_link 同构（serial_config 同形：source='serial'|'lines'/port/baud/
lines/bad_frame_limit/read_timeout_s——Ruling⑰①③ config 统一，旧「source 直收
迭代器」形态不再兼容），差异仅在样本口径——link='nrf24'、无 rssi 字段（NRF24
无 RSSI 读数，指标口径固定丢包/重传）、多 rpd 1bit 门限位：
- 增量口径：帧内 sent/lost/retries 为固件累计计数寄存器读数（PLOS_CNT/ARC_CNT），
  驱动逐帧求窗增量——per_raw = lost 增量 / sent 增量、retries 为窗重传增量、
  rpd 为当帧门限位（bool 透传）；流首基线取 0（首帧增量即其绝对读数）。
- 不可比窗 per_raw=None 并附 'per_note'：'no_delta'（sent 增量为 0——0/0 不可比）、
  'counter_reset'（计数回退——设备复位/寄存器回绕，重定基线不硬算负增量，该窗
  重传按 0 计）、'delta_overflow'（lost 增量>sent 增量——物理不可能，不杀流、
  如实标注，重传增量照实透出）。
- 原始计数入账（演进轮⑭ B98·R176）：样本增带 'sent_delta'/'lost_delta'（窗
  增量原值如实带出，负数也带：counter_reset 窗的负增量正是要入账的事实）与
  'frame_ts'（该行到达时刻——读线程入队时打的 StampedLine.arrival_ts，主机单调
  毫秒；lines 源普通字符串行无该属性，不带 frame_ts 键）。四分类与比值计算零变。
- 损坏处置：坏帧（FrameError，含空行/前缀错/字段错/非文本行）只跳过不产出；
  **连续**坏帧计数达 bad_frame_limit（缺省 5，与 drive_esp32_link 同键名同缺省）
  视为损坏超阈——先 stop_transmit_safely 再抛 LinkError；好帧将连续计数清零，
  零星坏帧永不触发。
- 断开处置：行流迭代自身抛异常（串口断开等 Exception 族）——先停发射再抛
  LinkError（链上原始异常）；行流真耗尽（lines 行尽/serial 读线程无错收尾）与
  消费方提前弃流（close() 收尾）均自然结束：不产错、不停发射（收尾停发射归
  编排方 record_run_streams）。
- 校验时点：serial_config/ctx 全部校验在调用时即刻抛、不消费行流（同
  capture_monitor_spectrum 口径，错误不推迟到首 next）；serial 源
  read_timeout_s 形状错此刻 LinkError（A8：链路未建立不停发射，打开串口前拒）。
"""
from __future__ import annotations

import math
import time
from typing import Iterator
from uuid import uuid4

from .parse_nrf24_frame import FrameError, parse_nrf24_frame
from src.shared.start_serial_line_reader import LinkError as _ReaderLinkError
from src.shared.start_serial_line_reader import serial_queue_lines
from src.shared.start_serial_line_reader import start_serial_line_reader
from src.shared.stop_transmit_safely import stop_transmit_safely

#: 错误契约随本函数透传不捕获，FrameError 重导出供调用方就地导入。
__all__ = ["FrameError", "LinkError", "drive_nrf24_link"]

_LINK_NAME = "nrf24"
_DEFAULT_BAUD = 115200
_DEFAULT_BAD_FRAME_LIMIT = 5
_VALID_SOURCES = ("serial", "lines")
# serial 源行队列消费节拍（秒）：单次 next() 至多等一个 queue.get tick 即归还
# （A1/R158：本 tick 无帧 StopIteration 透传，静默口不卡死编排；R156 同值）
_QUEUE_GET_TIMEOUT_S = 0.5

#: boot 豁免窗（秒）：开串口复位横幅期坏帧不计熔断（B69 在册复位现象的配套防线）。
_BOOT_GRACE_S = 3.0

#: 自生成 run_token 前缀（同 run_power_ladder）：ctx 未提供 token 时自生成并写回
#: ctx——同 backend 跨调用各配独立 token，停发射按 (backend, token) 运行级幂等，
#: 每次错误路径均实停（缺省 None 退化为进程级幂等会漏停）；ctx 跨调用复用时
#: '_auto:' 前缀旧 token 一律换新防误继承，外部 token（无前缀）不覆盖。
_AUTO_TOKEN_PREFIX = "_auto:"


class LinkError(RuntimeError):
    """NRF24 链路错误（帧损坏超阈/串口源中断）——抛出前已先走 stop_transmit_safely。

    属性: reason=原因文案; stop_result=停发射结果 dict（status/steps/ts/context）；
    链路从未建立（pyserial 缺失/port 缺失）时 stop_result 为 None。
    """

    def __init__(self, reason: str, stop_result: dict | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.stop_result = stop_result


def _validate_config(serial_config: dict) -> dict:
    """校验并归一 serial_config（与 drive_esp32_link 同形）；形状错抛 ValueError。"""
    if not isinstance(serial_config, dict):
        raise ValueError(
            f"serial_config 必须为 dict，收到 {type(serial_config).__name__}"
        )
    source = serial_config.get("source", "serial")
    if source not in _VALID_SOURCES:
        raise ValueError(
            f"serial_config['source'] 必须为 {_VALID_SOURCES} 之一，收到 {source!r}"
            f"（旧「source 直收迭代器」形态不再兼容——请改用 source='lines' + "
            f"serial_config['lines']=行流迭代器）"
        )
    baud = serial_config.get("baud", _DEFAULT_BAUD)
    if isinstance(baud, bool) or not isinstance(baud, int) or baud <= 0:
        raise ValueError(f"serial_config['baud'] 必须为正整数，收到 {baud!r}")
    bad_frame_limit = serial_config.get("bad_frame_limit", _DEFAULT_BAD_FRAME_LIMIT)
    if (
        isinstance(bad_frame_limit, bool)
        or not isinstance(bad_frame_limit, int)
        or bad_frame_limit < 1
    ):
        raise ValueError(
            f"serial_config['bad_frame_limit'] 必须为 >=1 的整数，收到 {bad_frame_limit!r}"
        )
    port = serial_config.get("port")
    if port is not None and not isinstance(port, str):
        raise ValueError(
            f"serial_config['port'] 必须为 str 或 None，收到 {type(port).__name__}"
        )
    lines = serial_config.get("lines")
    if source == "lines":
        if lines is None:
            raise ValueError(
                "source='lines' 需同时提供 serial_config['lines']（Iterable[bytes|str] 帧行）"
            )
        try:
            iter(lines)
        except TypeError:
            raise ValueError(
                f"serial_config['lines'] 必须可迭代，收到 {type(lines).__name__}"
            ) from None
    # A8/R158：read_timeout_s 形状预校验（serial 源）——键存在且非正有限数即此刻
    # LinkError（打开串口前，链路未建立不停发射）。旧行为该错从读线程基建以
    # ValueError 冒出消费中段、被「先停发射再包 LinkError」吞成停发射（误停）。
    # lines 源不消费此键（沿既有口径不校验）。
    read_timeout_s = serial_config.get("read_timeout_s")
    if source == "serial" and read_timeout_s is not None and (
        isinstance(read_timeout_s, bool)
        or not isinstance(read_timeout_s, (int, float))
        or not math.isfinite(read_timeout_s)
        or read_timeout_s <= 0
    ):
        raise LinkError(
            f"serial_config['read_timeout_s'] 须为正有限数（serial 源逐块读超时秒），"
            f"收到 {read_timeout_s!r}——调用时即拒（链路未建立，未停发射）"
        )
    return {
        "source": source,
        "port": port,
        "baud": baud,
        "lines": lines,
        "bad_frame_limit": bad_frame_limit,
        # read_timeout_s 透传（serial 源逐块读超时，start_serial_line_reader 校验；
        # lines 源不消费此键）
        "read_timeout_s": serial_config.get("read_timeout_s"),
    }


class _LinkSampleStream:
    """NRF24 链路样本流（per-tick 迭代器，非生成器——A1/R158）。

    serial 源行队列消费从 while-True 阻塞生成器改 per-tick：单次 next() 至多等
    一个 queue.get tick（_QUEUE_GET_TIMEOUT_S）即归还——本 tick 无帧以
    StopIteration+per_tick_idle=True 透传（静默口不卡死编排停检/其余路；跨 tick
    复活续流，消费形态锁定手动 next）；行流真耗尽/错误终态时 per_tick_idle 翻
    False（消费方凭 getattr 走终态处置，sim/lines 生成器无该属性恒终态——口径
    兼容）。lines 源沿旧生成器语义逐位保留（耗尽即终态）。解析/增量/坏帧处置/
    先停发射再抛/收尾次序（stop→join→close，关失败吞错归句柄 join）与旧生成器
    逐位同源。
    """

    #: 分档键：True=活跃流（StopIteration 意为本 tick 无帧，serial 源可跨 tick
    #: 复活续流）；终态（耗尽/错误/close）翻 False。lines/sim 生成器流无本类
    #: 包装，消费方 getattr 缺省 False=终态语义（既有口径零变）。
    per_tick_idle = True

    def __init__(self, config: dict, backend: object, run_token: object) -> None:
        self._config = config
        self._backend = backend
        self._run_token = run_token
        self._port = config["port"]
        self._reader: dict | None = None
        self._line_stream = None
        self._finished = False
        # 与旧生成器体同源的驱动状态（流首基线取 0：首帧增量即绝对读数）。
        self._prev_sent = self._prev_lost = self._prev_retries = 0
        self._bad_streak = 0
        self._bad_total = 0
        self._good_total = 0
        self._boot_noise = 0
        self._serial_opened_at = None

    def __iter__(self) -> "_LinkSampleStream":
        return self

    def _stop(self, reason: str, error_text: str | None = None) -> dict:
        """错误路径停发射（安全路径不抛出，结果供 LinkError 附带）。"""
        context: dict = {
            "origin": "drive_nrf24_link",
            "reason": reason,
            "port": self._port,
        }
        if error_text is not None:
            context["error"] = error_text
        return stop_transmit_safely(self._backend, context=context, run_token=self._run_token)

    def _finish(self) -> None:
        """终态收尾（幂等）：per_tick_idle 翻 False；serial 源置 stop→join 读线程
        （关串口责任归句柄 join 流程，关失败吞错不掩盖主结果/主错误）。"""
        if self._finished:
            return
        self._finished = True
        self.per_tick_idle = False
        if self._reader is not None:
            self._reader["stop_event"].set()
            self._reader["join"]()

    def close(self) -> None:
        """协作停/弃流收尾——对齐旧生成器 close→GeneratorExit→finally 语义（幂等）。"""
        self._finish()

    def __next__(self) -> dict:
        if self._finished:
            raise StopIteration
        try:
            if self._line_stream is None:
                if self._config["source"] == "serial":
                    # 读线程接入（R156）：非侵入开串口+行队列；缺库/缺 port→基建
                    # LinkError（链路从未建立）重导为本模块 LinkError 口径——不停发射。
                    try:
                        self._reader = start_serial_line_reader(self._config)
                    except _ReaderLinkError as exc:
                        raise LinkError(str(exc)) from exc
                    self._serial_opened_at = time.monotonic()
                    self._line_stream = serial_queue_lines(
                        self._reader, timeout_s=_QUEUE_GET_TIMEOUT_S
                    )
                else:
                    self._line_stream = iter(self._config["lines"])
            while True:
                try:
                    line = next(self._line_stream)
                except StopIteration:
                    if getattr(self._line_stream, "per_tick_idle", False):
                        # serial 本 tick 无帧（A1）：透传 per-tick StopIteration，
                        # 不收尾不复位——跨 tick 复活续流（消费方手动 next）。
                        raise
                    # 行流真耗尽：自然结束（不产错、不停发射——收尾停发射归编排方）。
                    self._finish()
                    raise
                try:
                    frame = parse_nrf24_frame(line)
                except FrameError:
                    # boot 豁免窗（B91 真机首跑暴露·快速通道 2026-11-16）：开串口
                    # 触发板卡复位（B69 在册"内核 tty 层 open 仍复位"）→启动横幅
                    # 行非帧。打开后 _BOOT_GRACE_S 内的坏帧只计 boot_noise 不计连
                    # 续坏帧（洪泛/横幅期不熔断）；窗后正常熔断；好帧照常清 streak。
                    if (self._reader is not None and self._serial_opened_at is not None
                            and time.monotonic() - self._serial_opened_at < _BOOT_GRACE_S):
                        self._boot_noise += 1
                        continue
                    self._bad_streak += 1
                    self._bad_total += 1
                    if self._bad_streak >= self._config["bad_frame_limit"]:
                        # 损坏超阈：先停发射再收尾再抛（异常能传出即证明停发射已完成）。
                        stop_result = self._stop("bad_frame_streak")
                        self._finish()
                        raise LinkError(
                            f"NRF24 链路帧损坏超阈: 连续坏帧 {self._bad_streak} >= "
                            f"{self._config['bad_frame_limit']}（port={self._port}，"
                            f"好帧 {self._good_total}，累计坏帧 {self._bad_total}，"
                            f"boot 豁免横幅 {self._boot_noise}）"
                            "——已先停发射",
                            stop_result=stop_result,
                        )
                    continue  # 阈下坏帧：跳过不产出（好帧将连续计数清零）
                self._bad_streak = 0
                self._good_total += 1

                sent_d = frame["sent"] - self._prev_sent
                lost_d = frame["lost"] - self._prev_lost
                retries_d = frame["retries"] - self._prev_retries

                per_note: str | None = None
                if sent_d < 0 or lost_d < 0 or retries_d < 0:
                    # 计数回退（设备复位/寄存器回绕）：重定基线，本窗不硬算负增量。
                    per_note = "counter_reset"
                    per_raw = None
                    retries_out = 0
                elif sent_d == 0:
                    if lost_d > 0:
                        # B91 真机实证（2026-11-16）：完全阻断区——TX 干扰强到 ESB 零包
                        # 送达，sent 冻结而 lost 继续走——旧口径归 no_delta（不可比）丢失了
                        # 最有价值的读数。改判 blocked：per_raw=1.0（100% 丢包）+
                        # per_note=blocked 如实标注。
                        per_note = "blocked"
                        per_raw = 1.0
                    else:
                        # 真 0/0（无发包活动）：不可比，交下游按不可用样本处理。
                        per_note = "no_delta"
                        per_raw = None
                    retries_out = retries_d
                elif lost_d > sent_d:
                    # lost 增量>sent 增量：物理不可能（丢包不可能多于发包），不杀流、
                    # 如实标注（retries 增量照实透出）。
                    per_note = "delta_overflow"
                    per_raw = None
                    retries_out = retries_d
                else:
                    per_raw = lost_d / sent_d
                    retries_out = retries_d
                self._prev_sent, self._prev_lost, self._prev_retries = (
                    frame["sent"], frame["lost"], frame["retries"],
                )

                sample: dict = {
                    "timestamp_ms": time.monotonic_ns() / 1e6,
                    "link": _LINK_NAME,
                    "per_raw": per_raw,
                    "retries": retries_out,
                    "rpd": frame["rpd"],
                    # 演进轮⑭ B98（R176）：窗增量原值如实带出（负数也带——
                    # counter_reset 窗的负增量正是要入账的事实）。
                    "sent_delta": sent_d,
                    "lost_delta": lost_d,
                }
                if per_note is not None:
                    sample["per_note"] = per_note
                # 演进轮⑭ B98（R176）：frame_ts＝该行到达时刻（读线程入队时打的
                # StampedLine.arrival_ts）；lines 源普通字符串行无此属性→不带键。
                arrival = getattr(line, "arrival_ts", None)
                if arrival is not None:
                    sample["frame_ts"] = arrival
                return sample
        except LinkError:
            # 已按"先停发射再抛"语义处置过（或链路从未建立）；终态标记防续流。
            self._finish()
            raise
        except StopIteration:
            # 本 tick 空/真耗尽：不被下方源异常处置吞成停发射。
            raise
        except Exception as exc:  # noqa: BLE001 - 串口断开等源异常：先停发射再转 LinkError
            stop_result = self._stop("source_error", f"{type(exc).__name__}: {exc}")
            self._finish()
            raise LinkError(
                f"NRF24 串口打开或读取失败（疑似断开；port={self._port}，"
                f"好帧 {self._good_total}，累计坏帧 {self._bad_total}）: "
                f"{type(exc).__name__}: {exc}——已先停发射",
                stop_result=stop_result,
            ) from exc


def drive_nrf24_link(serial_config: dict, ctx: dict | None = None) -> Iterator[dict]:
    """NRF24 被测链路驱动：串口计数帧流 → 增量 KPI 样本迭代器（无 RSSI 口径）。

    输入: serial_config（与 drive_esp32_link 同形，Ruling⑰①③ 统一）:
          'source'='serial'（缺省，真实串口经 shared start_serial_line_reader
          读线程行队列——probe 非侵入配方开串口+rts/dtr=False 防板卡复位；
          A1/R158 起按 tick 消费：单次 next() 至多等一个 queue.get tick
          （0.5s）即归还，本 tick 无帧 raise StopIteration 且流对象
          per_tick_idle=True——静默口不卡死编排，帧到达跨 tick 复活续流；
          消费形态锁定手动 next（for 循环会把本 tick 空当流终））|
          'lines'（注入 Iterable[bytes|str] 帧行，测试经此注入行序列；耗尽=
          正常结束；lines 模式 port 可缺）、'port'=串口名（str|None，serial 源
          缺 port 在迭代时 LinkError）、'baud'=波特率（正 int，缺省 115200）、
          'read_timeout_s'=逐块读超时秒（可选，透传读线程基建；serial 源形状
          错——存在且非正有限数——调用时即 LinkError，A8：打开串口前拒、链路
          未建立不停发射）、'bad_frame_limit'=连续坏帧阈（正 int，缺省 5，与
          drive_esp32_link 同键名）；
          ctx=运行上下文 dict|None（'backend'=停发射后端、'run_token'=运行级幂等
          token，未提供时自生成 '_auto:' 前缀写回 ctx）。
    输出: 样本流迭代器逐好帧产出 KPI 样本（键集恰为 7 项，永不携带 rssi 字段；
          演进轮⑭ B98/R176 增 sent_delta/lost_delta 两键——原「恰 5 项」如实
          改写）:
          {'timestamp_ms': float（主机单调钟 ms，非降）、'link': 'nrf24'、
          'per_raw': float|None（=lost 增量/sent 增量；不可比窗为 None）、
          'retries': int（窗重传增量）、'rpd': bool（当帧 1bit 门限位透传）、
          'sent_delta': int（窗 sent 增量原值，负数如实带出）、
          'lost_delta': int（窗 lost 增量原值，负数如实带出）}；
          串口源另带 'frame_ts': float（该行到达时刻——读线程入队时打的
          StampedLine.arrival_ts，主机单调毫秒；lines 源普通字符串行无此属性，
          不带该键）；
          不可比窗另附 'per_note'——共四类：'no_delta'（sent 增量为 0 且 lost
          增量为 0——0/0 不可比，交下游按不可用样本处理）、'blocked'（sent 增量
          为 0 而 lost 增量>0——完全阻断，per_raw=1.0，B91 真机实证）、
          'counter_reset'（计数回退——设备复位/寄存器回绕，
          重定基线不硬算负增量，该窗重传按 0 计）、'delta_overflow'（lost 增量>
          sent 增量——物理不可能，不杀流、如实标注，重传增量照实透出）。流首基线
          取 0（首帧增量即其绝对读数）；行流真耗尽自然结束（serial 源读线程无错
          收尾；流对象具 close() 供协作停收尾——stop→join 次序）。
    错误: serial_config/ctx 非法（非 dict、source 非 'serial'/'lines'——含旧
          「source 直收迭代器」形态、baud/bad_frame_limit 非正 int（bool 拒）、
          port 非 str|None、lines 源缺 lines/不可迭代）→ ValueError，调用时即刻
          抛出（不推迟到首 next，不消费行流）；pyserial 未装 / port 缺失 / 
          read_timeout_s 形状错（serial 源，A8）→ LinkError（消息含安装/配置
          提示，不停发射——链路从未建立）；串口打开或读取失败 / 连续坏帧达
          bad_frame_limit 或行流迭代自身抛异常（串口断开）→ 先
          stop_transmit_safely（ctx['backend']+运行级 run_token）再抛 LinkError
          （附 .stop_result；源中断链上原始异常）。
    口径: NRF24 无 RSSI 读数——样本永不携带 rssi/rssi_dbm 键（指标口径固定
          丢包/重传+RPD 门限位，此为与 drive_esp32_link 样本的口径差异点）。
    """
    if not isinstance(serial_config, dict):
        raise ValueError(
            f"serial_config 必须为 dict（source/port/baud/lines/bad_frame_limit），"
            f"实际类型: {type(serial_config).__name__}"
        )
    if ctx is not None and not isinstance(ctx, dict):
        raise ValueError(f"ctx 必须为 dict 或 None，实际类型: {type(ctx).__name__}")

    config = _validate_config(serial_config)

    # 停发射凭据（仅错误路径使用）：backend/run_token 取自 ctx；未提供 token 时
    # 自生成 '_auto:' 前缀 token 写回 ctx（口径见 _AUTO_TOKEN_PREFIX 注释）。
    ctx_fields = ctx if isinstance(ctx, dict) else {}
    backend = ctx_fields.get("backend")
    run_token = ctx_fields.get("run_token")
    if run_token is None or (
        isinstance(run_token, str) and run_token.startswith(_AUTO_TOKEN_PREFIX)
    ):
        run_token = f"{_AUTO_TOKEN_PREFIX}{uuid4().hex}"
        ctx_fields["run_token"] = run_token

    # A1/R158：per-tick 样本流迭代器（serial 源静默口不阻塞；lines 源语义零变）。
    return _LinkSampleStream(config, backend, run_token)
