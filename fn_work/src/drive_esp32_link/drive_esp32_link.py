"""ESP32 链路驱动：串口连接+KPI 帧流（断开先停发射）——重写规约与签名意图详见 fn_docs/responsibility.md。

A1/R158：serial 源行队列消费改 per-tick 迭代器（serial_queue_lines）——单次
next() 至多等一个 queue.get tick 即归还（本 tick 无帧 StopIteration+
per_tick_idle=True，静默口不卡死编排；帧到达跨 tick 复活续流，消费形态锁定
手动 next）；lines 源沿旧生成器语义逐位保留。A8：read_timeout_s 形状错在
_validate_config 调用时即 LinkError（打开串口前，链路未建立不停发射）。

演进轮⑭ B98/R176：样本增带 sent_delta/err_delta（窗增量原值如实带出，负数也
带）与 frame_ts（该行到达时刻——读线程入队时打的 StampedLine.arrival_ts，主机
单调毫秒；lines 源普通字符串行无该属性，不带 frame_ts 键）。既有分类与比值
计算零变。
"""
from __future__ import annotations

import math
import time
from typing import Iterator
from uuid import uuid4

from src.shared.start_serial_line_reader import LinkError as _ReaderLinkError
from src.shared.start_serial_line_reader import serial_queue_lines
from src.shared.start_serial_line_reader import start_serial_line_reader
from src.shared.stop_transmit_safely import stop_transmit_safely

from .parse_esp32_frame import FrameError, parse_esp32_frame

# serial_config 默认值与合法域
_DEFAULT_BAUD = 115200
_DEFAULT_BAD_FRAME_LIMIT = 5
_VALID_SOURCES = ("serial", "lines")
# serial 源行队列消费节拍（秒）：单次 next() 至多等一个 queue.get tick 即归还
# （A1/R158：本 tick 无帧 StopIteration 透传，静默口不卡死编排；R156 同值）
_QUEUE_GET_TIMEOUT_S = 0.5

#: boot 豁免窗（秒）：开串口复位横幅期坏帧不计熔断（同 drive_nrf24_link）。
_BOOT_GRACE_S = 3.0

#: 自生成 run_token 前缀（同 drive_nrf24_link/run_power_ladder）：ctx 未提供 token
#: 时自生成并写回 ctx——同 backend 跨调用各配独立 token，停发射按 (backend, token)
#: 运行级幂等，每次错误路径均实停（缺省 None 退化为进程级幂等会漏停）；ctx 跨调用
#: 复用时 '_auto:' 前缀旧 token 一律换新防误继承，外部 token（无前缀）不覆盖。
_AUTO_TOKEN_PREFIX = "_auto:"


class LinkError(RuntimeError):
    """ESP32 链路级错误：pyserial 缺失/port 缺失/串口打开或读取失败/连续坏帧超阈。

    除前两种（链路从未建立）外，抛出前发射均已通过 stop_transmit_safely 先行停止。
    """


def _validate_config(serial_config: dict) -> dict:
    """校验并归一 serial_config；形状错抛 ValueError（调用即执行，不等首次迭代）。"""
    if not isinstance(serial_config, dict):
        raise ValueError(
            f"serial_config 必须为 dict，收到 {type(serial_config).__name__}"
        )
    source = serial_config.get("source", "serial")
    if source not in _VALID_SOURCES:
        raise ValueError(
            f"serial_config['source'] 必须为 {_VALID_SOURCES} 之一，收到 {source!r}"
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


def _sample_from_frame(frame: dict, prev: dict) -> dict:
    """已解析帧+上一好帧计数→KPI 样本（per 双口径：增量 per_raw + 累计 per_cum）。

    帧给的是累计 sent/err：增量口径用本帧−上帧（首帧以 0 为基线，天然等于帧内累计）。
    不可比窗 per_raw=None 并附注（不得以 0.0 成为零丢包判据证据）：
    sent 增量<0（计数器回退=设备复位/回绕）附 'per_note': 'counter_reset'（B91
    补审 I2 对齐 drive_nrf24_link 判序——回退窗不得落入 blocked 分支被误判 100%
    阻断）；sent 冻结（增量 0）而 err 增量>0 附 'per_note': 'blocked'（B91 真机
    实证完全阻断区——sent 冻结而 err 继续走）；sent 冻结且无 err 增长附
    'per_note': 'no_delta'；err 增量>sent 增量（物理不可能）附 'per_note':
    'delta_overflow'（不杀流、如实标注）；err 增量<0 且 sent 增量>0（err 计数
    回退=设备复位/回绕而 sent 仍在涨）附 'per_note': 'counter_reset_err'——与
    drive_nrf24_link 的 counter_reset 语义对齐：重定基线不计负增量，该窗不可比
    （retries 照常透出），后续窗按新基线正常。per_cum>1 同窗附 'cum_overflow':
    True（累计口径溢出标注，值照实透出）。

    演进轮⑭ B98/R176：样本另带 'sent_delta'/'err_delta'（两个窗增量局部变量
    原值，负数如实带出）；frame_ts 由调用方 __next__ 从行上取 arrival_ts 补入
    （本函数签名不变）。
    """
    sent_delta = frame["sent"] - prev["sent"]
    err_delta = frame["err"] - prev["err"]
    sample: dict = {
        "timestamp_ms": time.monotonic() * 1000,
        "link": "esp32",
        "seq": frame["seq"],
        "per_raw": None,
        "per_cum": (frame["err"] / frame["sent"]) if frame["sent"] > 0 else 0.0,
        "retries": frame["retries"],
        "rssi_dbm": frame["rssi_dbm"],
        "source": "esp32",
        # 演进轮⑭ B98（R176）：窗增量原值如实带出（负数也带——counter_reset /
        # counter_reset_err 窗的负增量正是要入账的事实）。
        "sent_delta": sent_delta,
        "err_delta": err_delta,
    }
    if sent_delta < 0:
        # B91 补审 I2：sent 计数回退（设备复位/回绕）优先归 counter_reset——修前
        # 落入下方 elif err_delta > 0 分支被误判 blocked（per_raw=1.0），与
        # drive_nrf24_link 同型异常两链读数分歧（nrf=counter_reset/None）。
        # 重定基线不硬算负增量，该窗不可比（retries 照常透出），后续窗按新基线正常。
        sample["per_note"] = "counter_reset"
    elif sent_delta > 0:
        if err_delta > sent_delta:
            # err 增量>sent 增量：物理不可能（丢包不可能多于发包），如实标注不硬算
            sample["per_note"] = "delta_overflow"
        elif err_delta < 0:
            # err 计数回退（设备复位/回绕）而 sent 仍在涨：与 nrf counter_reset 语义
            # 对齐——重定基线不计负增量，per_raw=None 不得以 0.0 冒充零丢包判据证据
            # （retries 照常透出，不杀流），后续窗以回退后的计数为新基线正常
            sample["per_note"] = "counter_reset_err"
        else:
            # 此分支 err_delta>=0（负增量已由上一分支拦截），正常增量口径
            sample["per_raw"] = err_delta / sent_delta
    elif err_delta > 0:
        # B91 真机实证（2026-11-16）：完全阻断区——sent 冻结而 err 继续走
        # → blocked（per_raw=1.0），不再归 no_delta 丢失读数。
        sample["per_raw"] = 1.0
        sample["per_note"] = "blocked"
    else:
        # 不可比窗（无新增发包；sent 回退已由上方 counter_reset 分支拦截）：
        # per_raw=None，不得记 0.0 冒充零丢包
        sample["per_note"] = "no_delta"
    if sample["per_cum"] > 1.0:
        sample["cum_overflow"] = True
    if prev["seq"] is not None and frame["seq"] < prev["seq"]:
        # 帧序回退：计数器重置场景，只标注不抛
        sample["seq_rollback"] = True
    return sample


class _LinkSampleStream:
    """ESP32 链路样本流（per-tick 迭代器，非生成器——A1/R158）。

    serial 源行队列消费从 while-True 阻塞生成器改 per-tick：单次 next() 至多等
    一个 queue.get tick（_QUEUE_GET_TIMEOUT_S）即归还——本 tick 无帧以
    StopIteration+per_tick_idle=True 透传（静默口不卡死编排停检/其余路；跨 tick
    复活续流，消费形态锁定手动 next）；行流真耗尽/错误终态时 per_tick_idle 翻
    False（消费方凭 getattr 走终态处置，sim/lines 生成器无该属性恒终态——口径
    兼容）。lines 源沿旧生成器语义逐位保留（耗尽即终态）。解析/坏帧处置/先停
    发射再抛/收尾次序（stop→join→close，关失败吞错归句柄 join）与旧生成器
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
        self._reader: dict | None = None
        self._line_stream = None
        self._finished = False
        # 上一好帧累计计数（首帧基线 seq 未知/sent=err=0）——与旧生成器体同源。
        self._prev: dict = {"seq": None, "sent": 0, "err": 0}
        self._consecutive_bad = 0
        self._boot_noise = 0
        self._serial_opened_at = None

    def __iter__(self) -> "_LinkSampleStream":
        return self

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
                        self._serial_opened_at = time.monotonic()
                    except _ReaderLinkError as exc:
                        raise LinkError(str(exc)) from exc
                    self._line_stream = serial_queue_lines(
                        self._reader, timeout_s=_QUEUE_GET_TIMEOUT_S
                    )
                else:
                    self._line_stream = iter(self._config["lines"])
            while True:
                try:
                    raw = next(self._line_stream)
                except StopIteration:
                    if getattr(self._line_stream, "per_tick_idle", False):
                        # serial 本 tick 无帧（A1）：透传 per-tick StopIteration，
                        # 不收尾不复位——跨 tick 复活续流（消费方手动 next）。
                        raise
                    # 行流真耗尽：自然结束（不算错误；收尾停发射归编排方）。
                    self._finish()
                    raise
                try:
                    frame = parse_esp32_frame(raw)
                except FrameError:
                    # boot 豁免窗（B91 真机首跑暴露·快速通道 2026-11-16）：同
                    # drive_nrf24_link——开串口复位横幅期坏帧只计 boot_noise。
                    if (self._reader is not None and self._serial_opened_at is not None
                            and time.monotonic() - self._serial_opened_at < _BOOT_GRACE_S):
                        self._boot_noise += 1
                        continue
                    self._consecutive_bad += 1
                    if self._consecutive_bad >= self._config["bad_frame_limit"]:
                        # 先停发射，再收尾，再抛链路错误
                        stop_transmit_safely(self._backend, run_token=self._run_token)
                        self._finish()
                        raise LinkError(
                            f"连续坏帧 {self._consecutive_bad} 达阈值 "
                            f"{self._config['bad_frame_limit']}：链路数据不可用"
                            f"（boot 豁免横幅 {self._boot_noise}）"
                        ) from None
                    continue
                self._consecutive_bad = 0  # 好帧清零：阈值只统计连续坏帧
                sample = _sample_from_frame(frame, self._prev)
                # 演进轮⑭ B98（R176）：frame_ts＝该行到达时刻（读线程入队时打的
                # StampedLine.arrival_ts）；lines 源普通字符串行无此属性→不带键。
                arrival = getattr(raw, "arrival_ts", None)
                if arrival is not None:
                    sample["frame_ts"] = arrival
                self._prev = {
                    "seq": frame["seq"],
                    "sent": frame["sent"],
                    "err": frame["err"],
                }
                return sample
        except LinkError:
            # 已按各自语义处理（含先停发射）；终态标记防续流。
            self._finish()
            raise
        except StopIteration:
            # 本 tick 空/真耗尽：不被下方源异常处置吞成停发射。
            raise
        except Exception as exc:
            # 串口打开/读取失败（SerialException 族等疑似断开）：先停发射再抛 LinkError
            stop_transmit_safely(self._backend, run_token=self._run_token)
            self._finish()
            raise LinkError(
                f"ESP32 串口打开或读取失败（疑似断开）：{type(exc).__name__}: {exc}"
            ) from exc


def drive_esp32_link(serial_config: dict, ctx: dict | None = None) -> Iterator[dict]:
    """ESP32 链路驱动：打开串口/注入行流，逐帧产出 KPI 样本（断开先停发射）。

    输入: serial_config——
          'source': 'serial'（默认，真实串口经 shared start_serial_line_reader
                    读线程行队列——probe 非侵入配方开串口+rts/dtr=False 防板卡
                    复位；A1/R158 起按 tick 消费：单次 next() 至多等一个
                    queue.get tick（0.5s）即归还，本 tick 无帧 raise
                    StopIteration 且流对象 per_tick_idle=True——静默口不卡死
                    编排，帧到达跨 tick 复活续流；消费形态锁定手动 next（for
                    循环会把本 tick 空当流终））| 'lines'（注入
                    Iterable[bytes|str] 帧行，测试/sim 数据用；耗尽=正常结束）；
          'port': str|None（serial 源用）；
          'baud': 正整数，默认 115200；
          'read_timeout_s': 逐块读超时秒（可选，透传读线程基建；serial 源形状
                    错——存在且非正有限数——调用时即 LinkError，A8：打开串口
                    前拒、链路未建立不停发射）；
          'lines': source='lines' 时必填；
          'bad_frame_limit': 连续坏帧阈值，默认 5（与 drive_nrf24_link 同键名同缺省）。
          ctx——可选 dict，可含 'backend'（鸭子类型发射后端；断开/坏帧超阈经
          stop_transmit_safely 先停发射再抛错）与 'run_token'（运行级幂等 token；
          未提供时自生成 '_auto:' 前缀写回 ctx，ctx 复用时旧 '_auto:' token 换新，
          外部 token 不覆盖——同 backend 两轮错误路径均实停）。
    输出: 样本流迭代器，逐帧产出样本
          {'timestamp_ms': time.monotonic()*1000, 'link': 'esp32', 'seq',
           'per_raw': 增量 PER（本帧 err−上帧 err / 本帧 sent−上帧 sent；首帧以 0 为
                      基线；不可比窗为 None 并附 'per_note'——共五类：sent 增量<0
                      （计数回退=设备复位/回绕）→'counter_reset'；sent 增量=0 时
                      err 增量>0→'blocked'（完全阻断，per_raw=1.0），否则→
                      'no_delta'；err 增量>sent 增量（物理不可能）→'delta_overflow'；
                      err 增量<0 而 sent 增量>0（err 计数回退=设备复位/回绕）→
                      'counter_reset_err'；后续窗按新基线正常），
           'per_cum': 累计 PER（本帧 err/sent；sent=0→0.0；>1 同窗附
                      'cum_overflow': True），
           'retries': int, 'rssi_dbm': float|None（'NA'→None 透传）, 'source': 'esp32'}；
           演进轮⑭ B98/R176：样本另带 'sent_delta': int（窗 sent 增量原值）、
           'err_delta': int（窗 err 增量原值）——负数如实（counter_reset /
           counter_reset_err 窗）；串口源另带 'frame_ts': float（该行到达时刻——
           读线程入队时打的 StampedLine.arrival_ts，主机单调毫秒；lines 源普通
           字符串行无此属性，不带该键）；
           帧序回退（seq<上帧，计数器重置场景）附 'seq_rollback': True（不抛）。
           行流真耗尽自然结束（serial 源读线程无错收尾；流对象具 close() 供
           协作停收尾——stop→join 次序）。
    错误: config 形状错（非 dict / source 非法 / baud 或 bad_frame_limit 非正整数 /
          lines 源缺 lines 等）→ValueError（调用即抛，流对象未建）；
          pyserial 未装 / port 缺失 / read_timeout_s 形状错（serial 源，A8）→
          LinkError（消息含安装/配置提示；链路从未建立不停发射）；
          串口打开或读取失败（SerialException 族）/ 连续坏帧达 bad_frame_limit→
          先 stop_transmit_safely(ctx['backend'], run_token=运行级 token) 再抛 LinkError；
          lines 源耗尽→流自然结束（StopIteration 语义，不算错误）。
    """
    config = _validate_config(serial_config)
    # 停发射凭据（仅错误路径使用）：backend/run_token 取自 ctx；未提供 token 时自生成
    # '_auto:' 前缀写回 ctx（口径见 _AUTO_TOKEN_PREFIX 注释；ctx 非 dict 时
    # 只生成不写回——此时 backend 亦为 None，token 不参与任何停发射）。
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
