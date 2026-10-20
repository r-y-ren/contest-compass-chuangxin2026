"""监测块归一+主机单调钟盖戳（共享）——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

〔新上提·快速通道 2026-10-15（R88）：自 record_run_streams._as_monitor_block 上提为共享
实现（原私有函数改薄壳调用）——发射窗内拉取（tap_tx_window_blocks）与采集期拉取
（record_run_streams）两处同源归一+盖戳，防两套口径漂移。〕

盖戳语义=调用时刻：发射窗内拉取即窗内时间戳（R88 交窗判据的时间基础——块时间戳
必须落在 power_step 事件窗内，三元开窗/对齐才相交）。
"""
import time


#: 已盖主机单调毫秒戳的块标记（R98 只盖一次）：B210 dict 块归一后置位，
#: 再次经本函数时原样返回——既防 tap 前置块/采集泵二次消费重盖戳，
#: 也防调用方重复归一改变 ts 语义。
HOST_TS_NORMALIZED_KEY = "_host_ts_normalized"


def normalize_monitor_block(block: object) -> object:
    """后端块形状归一：dict 直通（B210 门控盖戳）；(samples, meta) 元组（sim 契约）转块 dict。

    SimBackend.read_samples 的元素是 (rx_block, meta) 二元组（meta 含 'rx_ts'
    单调**块号**，非毫秒域），而 capture_monitor_spectrum / write_sigmf_recording
    只认块 dict（samples/ts/overflow）——在此归一。归一时 ts 以**主机单调钟
    盖戳**（time.monotonic()*1000，与 kpi 样本（drive_*）及 append_event 事件
    同一毫秒域：rx_ts 块号直接当 ts 用会让 monitor.csv/统计行/对齐配对错单位，
    块号降级为 'block_index' 附注保留溯源）；其余形状原样透传（由 capture 的
    块形状校验拒，走停发射路径）。

    〔R98 时间戳归一〕dict 分支 B210 门控：块含 ``device_ts`` 键（B210Backend
    形状——read_b210_rx_stream 产出，原 ``ts`` 是后端**块序号**而非毫秒域）时，
    以拉取时刻 ``time.monotonic()*1000.0`` 覆盖 ``ts``，原块序号降级
    ``block_index`` 保留溯源，``device_ts`` 原样保留；同时置
    ``_host_ts_normalized=True`` **只盖一次**——已盖过的块再次调用原样返回
    （tap 发射窗前置缓冲与采集泵前置消费按块原值直用，不重盖）。无
    ``device_ts`` 的 replay/其他 dict 块逐字节原样返回（键集/值/对象引用均不变），
    sim 元组块归一行为亦与改造前一致（R98 验收：sim/replay 零回归）。

    :param block: 后端原始块——dict / (samples, meta) 二元组 / 其余形状。
    :return: 归一块 dict（B210 门控为同一 dict 就地盖戳；其余原样透传形状）。
    :raises: 不抛（形状拒归 capture 侧）。
    """
    if isinstance(block, dict):
        if "device_ts" in block and not block.get(HOST_TS_NORMALIZED_KEY):
            # 拉取时刻主机单调毫秒（与 kpi/events 同域）；原 ts 为 B210 产出块
            # 序号，降级 block_index 保留溯源（语义同 sim 二元组的 meta['rx_ts']）。
            original_ts = block.get("ts")
            block["block_index"] = original_ts
            block["ts"] = time.monotonic() * 1000.0
            block[HOST_TS_NORMALIZED_KEY] = True
        return block
    if isinstance(block, tuple) and len(block) == 2 and isinstance(block[1], dict):
        samples, meta = block
        return {
            "samples": samples,
            # 主机单调钟毫秒盖戳（B12 中#1）：块号非毫秒域，不得充当 ts；
            # 浮点毫秒保逐块严格递增（同毫秒内两块 int 会并列）。
            "ts": time.monotonic() * 1000.0,
            "block_index": meta.get("rx_ts"),  # sim 块号附注（溯源用，非时间戳）
            "overflow": bool(meta.get("overflow", False)),
        }
    return block
