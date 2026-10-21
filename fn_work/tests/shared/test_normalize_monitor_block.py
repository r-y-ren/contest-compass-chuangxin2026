"""normalize_monitor_block 对抗测试（共享，R88 上提；R98 B210 门控）：dict 直通同对象
（replay 无 device_ts 逐字节不变）/B210 dict 盖主机毫秒戳+块序号降级+只盖一次/二元组
归一盖戳（ts 主机单调毫秒域、rx_ts→block_index 附注、overflow 透传、meta 缺键降级）/
未知形状原样透传同一对象。"""
from __future__ import annotations

import time

from src.shared.normalize_monitor_block import (
    HOST_TS_NORMALIZED_KEY,
    normalize_monitor_block,
)


def test_dict_block_passthrough_same_object():
    """① dict 块（replay 契约，无 device_ts）直通：返回同一对象引用，不复制
    不改键（R98：replay dict 逐字节不变）。"""
    block = {"samples": [1 + 2j, 3 + 4j], "ts": 1234.5, "overflow": False}
    result = normalize_monitor_block(block)
    assert result is block
    assert block == {"samples": [1 + 2j, 3 + 4j], "ts": 1234.5, "overflow": False}
    assert set(block) == {"samples", "ts", "overflow"}  # 无新增标记/降级键


def test_b210_dict_block_overrides_ts_and_keeps_block_index():
    """R98 门控：含 device_ts 的 B210 dict 块 → ts 盖拉取时刻主机单调毫秒
    （毫秒域，落在调用前后窗内——相对窗断言，不设绝对下限）、原块序号降级
    block_index、device_ts 原样保留、归一标记置位（同一对象就地改写）。"""
    block = {"samples": [1j], "ts": 3, "overflow": False, "device_ts": 1700000000.5}
    before = time.monotonic() * 1000.0
    result = normalize_monitor_block(block)
    after = time.monotonic() * 1000.0
    assert result is block  # 就地归一
    # B64 附带（R98 ts 收口）：盖戳语义只由 before/after 相对窗表达——原
    # `> 1e7` 绝对阈值把「机器开机时长」隐式当了下限（monotonic 自开机起算，
    # uptime<2.78h 即假红），与被测语义无关；毫秒域由窗值本身（monotonic*1000）
    # 钉住。块序号降级仍由下行 block_index 断言覆盖。
    assert before <= block["ts"] <= after  # 拉取时刻盖戳（毫秒域相对窗）
    assert block["block_index"] == 3  # 原 ts 降级保留
    assert block["device_ts"] == 1700000000.5  # 原样
    assert block[HOST_TS_NORMALIZED_KEY] is True


def test_b210_dict_block_stamped_only_once():
    """R98 只盖一次：已盖过标记的块再次归一 ts/block_index 均不变（采集泵前置
    消费/重复归一不重盖）；device_ts 仍在也不重盖。"""
    block = {"samples": [1j], "ts": 9, "overflow": False, "device_ts": 42}
    normalize_monitor_block(block)
    first_ts = block["ts"]
    first_index = block["block_index"]
    time.sleep(0.002)
    normalize_monitor_block(block)
    assert block["ts"] == first_ts
    assert block["block_index"] == first_index
    assert block["device_ts"] == 42
    assert block[HOST_TS_NORMALIZED_KEY] is True


def test_empty_dict_passthrough():
    """①b 空 dict 也是 dict 形状：同样直通（不做键级校验，拒形状归 capture 侧）。"""
    block: dict = {}
    assert normalize_monitor_block(block) is block


def test_sim_tuple_normalized_to_block_dict():
    """② sim 契约二元组归一：(samples, {'rx_ts': 7, 'overflow': True}) → 块 dict
    四键齐全：samples 同引用、ts 为主机单调毫秒（落在调用前后窗内）、
    block_index==7（rx_ts 块号降级附注）、overflow is True。"""
    samples = [0.5 + 0.5j, -1 + 0j]
    ts_before = time.monotonic() * 1000.0
    result = normalize_monitor_block((samples, {"rx_ts": 7, "overflow": True}))
    ts_after = time.monotonic() * 1000.0
    assert set(result.keys()) == {"samples", "ts", "block_index", "overflow"}
    assert result["samples"] is samples
    assert isinstance(result["ts"], float)
    assert ts_before <= result["ts"] <= ts_after  # 盖戳语义=调用时刻
    assert result["block_index"] == 7
    assert result["overflow"] is True


def test_sim_tuple_meta_missing_keys_defaults():
    """②b meta 无 rx_ts/overflow 键：block_index 降级 None、overflow 缺省 False。"""
    samples = [1 + 1j]
    result = normalize_monitor_block((samples, {}))
    assert result["samples"] is samples
    assert result["block_index"] is None
    assert result["overflow"] is False
    assert isinstance(result["ts"], float)


def test_tuple_consecutive_stamps_strictly_increasing():
    """②c 逐块连盖戳严格递增：浮点毫秒域同毫秒内两块不并列（B12 中#1 注记口径）。"""
    first = normalize_monitor_block(([1], {"rx_ts": 1}))
    second = normalize_monitor_block(([2], {"rx_ts": 2}))
    assert second["ts"] > first["ts"]
    assert second["block_index"] == 2


def test_unknown_shapes_passthrough_same_object():
    """③ 未知形状（字符串/单元素 tuple/三元组/第二元素非 dict 的二元组）原样透传
    同一对象——形状拒归 capture 块形状校验，此处不抛不裹。"""
    blob = "not-a-block"
    assert normalize_monitor_block(blob) is blob
    one = ([1],)
    assert normalize_monitor_block(one) is one
    three = ([1], {"rx_ts": 1}, "extra")
    assert normalize_monitor_block(three) is three
    pair_nondict = ([1], [1])
    assert normalize_monitor_block(pair_nondict) is pair_nondict


def test_list_shape_passthrough():
    """③b list 形状（非 tuple 分支）：原样透传同一对象，不做元素级归一。"""
    blob = [{"samples": [1], "ts": 9.0}]
    assert normalize_monitor_block(blob) is blob
