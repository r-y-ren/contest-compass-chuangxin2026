"""三源 KPI 归一为统一行+口径元数据（异源冲突拒）——B11 顶层，R21。

把 ESP32/NRF24/sim 三源原始样本归一为统一 KPI 行，供 record_run_streams（DUT 路
出口）与 execute_gb42590_protocol（判据输入）消费：

- ``per`` 恒为样本 ``per_raw`` 透传；``judge_per`` 为判据用 PER（EN 300 328
  判据 PER≤10% 口径）：样本含 ``n_error``/``n_total`` 时经 compute_per 重算并附
  样本量警告（``meta['judge_note']``），半指定计数（只给其一半）忽略计数落回
  ``per_raw`` 口径并标 ``'partial_counts_ignored'``；``per_raw`` 数值在位而无计数
  时直用并标 ``'per_raw_only'``；``per_raw`` 为 None（no_delta/counter_reset/
  delta_overflow 等不可比窗）时 ``judge_per=None`` 并标 ``'per_unavailable'``
  （不可比窗不得成为判据证据——'per_raw_only' 仅用于 per_raw 数值在位场景）；
- 样本窗注记 ``per_note`` 透传入 ``meta['per_note']``（样本未携带时不设键）；
- ``rssi_dbm``：esp32/sim 透传（缺则 None）；nrf24 无 RSSI 口径，恒 None；
- ``rpd``：nrf24 透传否则 None；``jsr_db``：sim 透传否则 None；
- ``sent_delta``/``lost_delta``/``err_delta``：取样本同名键原值，缺则 None
  （R176，演进轮⑭ 2026-11-25——该帧窗增量原值，负数如实带出）；``exposed``：
  样本带帧到达时刻 ``frame_ts``（真串口源）时经 frame_exposed 判定该帧时间区间
  与当前登记的发射区间有无重叠，否则 None（sim／lines 源样本无从判重叠——
  新列空值）；四键在既有键之后追加，既有键名、顺序、取值逐字不变；
- ``meta`` 附口径声明（BER→PER 以口径声明实现、F13 分辨率数字【待实测】）与
  原样本键集 ``source_fields``。

异源字段冲突（如 nrf24 样本带 ``rssi_dbm`` 键）抛 :class:`KpiError`，消息指明
源与字段；未知 source、sample 非 dict、缺 ``per_raw`` 同样抛 KpiError。
"""
from __future__ import annotations

from src.shared.current_emission_span import current_emission_span
from src.shared.frame_exposed import frame_exposed

from .compute_per import compute_per

#: 合法源清单（未知 source 的 KpiError 消息附此清单）。
VALID_SOURCES = ("esp32", "nrf24", "sim")

#: 样本缺 ``link`` 时按源映射的默认链路名。
_LINK_BY_SOURCE = {
    "esp32": "dut_esp32",
    "nrf24": "dut_nrf24",
    "sim": "dut_sim",
}

#: 各口径字段的合法携带源：字段 → 允许出现的源集合。
#: 出现在其余源的样本里即为异源字段冲突（如 nrf24 带 rssi_dbm——nrf24 无 RSSI 口径）。
_SOURCE_OF_FIELD = {
    "rssi_dbm": frozenset({"esp32", "sim"}),
    "rpd": frozenset({"nrf24"}),
    "jsr_db": frozenset({"sim"}),
    "per_model": frozenset({"sim"}),
}

#: 口径声明（R21/F13）：BER 比特级以口径声明实现，分辨率数字【待实测】后定。
_STYLE_STATEMENT = (
    "PER 包级（EN 300 328 判据 PER≤10%）——BER 比特级以口径声明实现，"
    "分辨率数字实测后定（requirements R21/F13）"
)


class KpiError(ValueError):
    """normalize_kpi 拒收样本；消息指明源与字段（或原因）。"""


def _check_conflicts(sample: dict, source: str) -> None:
    """异源口径字段冲突检测：消息指明源与字段。"""
    for field, allowed in _SOURCE_OF_FIELD.items():
        if field in sample and source not in allowed:
            raise KpiError(
                f"cross-source field conflict: source {source!r} sample carries "
                f"field {field!r} (allowed only for sources {sorted(allowed)})"
            )


def _judge_from_counts(sample: dict, source: str) -> tuple[float | None, str, str]:
    """由 n_error/n_total 经 compute_per 重算判据 PER，返回 (judge_per, note, basis)。"""
    try:
        result = compute_per(sample["n_error"], sample["n_total"])
    except ValueError as exc:
        raise KpiError(
            f"sample from source {source!r} invalid n_error/n_total: {exc}"
        ) from None
    return result["per"], result["samples_note"], "compute_per(n_error,n_total)"


def normalize_kpi(sample: dict, source: str) -> dict:
    """三源 KPI 归一为统一行+口径元数据（异源冲突拒）。

    Args:
        sample: 任一源原始样本 dict——esp32（per_raw/retries/rssi_dbm/seq…）、
            nrf24（per_raw/retries/rpd…）、sim（per_raw/per_model/jsr_db…）；
            可选 ``timestamp_ms``/``link`` 透传，含 ``n_error``/``n_total`` 时
            判据 PER 经 compute_per 重算（半指定计数忽略并标
            'partial_counts_ignored'）；``per_raw`` 为 None 时判据 PER 不可用
            （'per_unavailable'）；样本 ``per_note``（窗注记）透传入 meta；
            可选 ``sent_delta``/``lost_delta``/``err_delta``（窗增量原值）、
            ``frame_ts``（帧到达时刻，主机单调毫秒——真串口源样本带）。
        source: 样本来源，'esp32' | 'nrf24' | 'sim'。

    Returns:
        统一 KPI 行 dict::

            {'timestamp_ms': 透传, 'link': 透传或按源映射, 'source',
             'per': 样本 per_raw, 'retries': 透传缺 0,
             'rssi_dbm': esp32/sim 透传（nrf24 恒 None）,
             'judge_per': 判据用 PER, 'rpd': nrf24 透传否则 None,
             'jsr_db': sim 透传否则 None,
             'meta': {'style': 口径声明, 'source_fields': 原样本键集,
                      'judge_note': 样本量警告|'per_raw_only'|'per_unavailable'|'partial_counts_ignored',
                      'judge_basis': 重算依据,
                      ['per_model': sim 模型 PER], ['per_note': 样本窗注记透传]},
             'sent_delta': 样本同名键原值缺 None, 'lost_delta': 同左,
             'err_delta': 同左,
             'exposed': 样本带 frame_ts 时为 bool（帧时间区间与当前登记的发射
                        区间有无重叠；无登记 False），否则 None}
            （后四键 R176 演进轮⑭ 2026-11-25 追加，恒在位——前十个键的名、序、
            取值与追加前逐字相同）

    Raises:
        KpiError: 未知 source（消息附三源清单）、sample 非 dict、缺 per_raw、
            异源口径字段冲突（指明源与字段）、n_error/n_total 非法；
            样本 ``frame_ts`` 在位但非有限实数（frame_exposed 的域校验包入本函数的
            KpiError 族——KpiError 本是 ValueError 子类，按 ValueError 捕获的
            既有调用方零变；B98+ 主会话处置）；限界：frame_ts 为超出 float 范围的
            超大 int 时抛 OverflowError（frame_exposed 的既有口径，不包入；到达时刻
            取自 time.monotonic()，实际样本触发不了）。
    """
    if source not in VALID_SOURCES:
        raise KpiError(
            f"unknown source {source!r}; expected one of {list(VALID_SOURCES)}"
        )
    if not isinstance(sample, dict):
        raise KpiError(
            f"sample must be dict, got {type(sample).__name__}: {sample!r}"
        )
    if "per_raw" not in sample:
        raise KpiError(
            f"sample from source {source!r} missing required field 'per_raw' "
            f"(fields: {sorted(sample)})"
        )
    _check_conflicts(sample, source)

    if "n_error" in sample and "n_total" in sample:
        judge_per, judge_note, judge_basis = _judge_from_counts(sample, source)
    elif "n_error" in sample or "n_total" in sample:
        # 半指定计数（只给 n_error/n_total 其一）：计数不完整无从重算——忽略计数，
        # 记 note 落回 per_raw 口径（judge_per 直用 per_raw）。
        judge_per = sample["per_raw"]
        judge_note = "partial_counts_ignored"
        judge_basis = "per_raw"
    elif sample["per_raw"] is None:
        # per_raw=None（no_delta/counter_reset/delta_overflow 等不可比窗）：判据 PER
        # 不可用——'per_raw_only' 仅用于 per_raw 数值在位场景，不得误导。
        judge_per = None
        judge_note = "per_unavailable"
        judge_basis = "per_raw"
    else:
        judge_per = sample["per_raw"]
        judge_note = "per_raw_only"
        judge_basis = "per_raw"

    meta: dict = {
        "style": _STYLE_STATEMENT,
        "source_fields": sorted(sample),
        "judge_note": judge_note,
        "judge_basis": judge_basis,
    }
    if "per_model" in sample:
        meta["per_model"] = sample["per_model"]
    if "per_note" in sample:
        # 样本窗注记（'no_delta'/'counter_reset'/'delta_overflow' 等）透传
        meta["per_note"] = sample["per_note"]

    # R176（演进轮⑭ 2026-11-25）：尾部四键在既有键之后追加（既有键名、顺序、
    # 取值逐字不变）。exposed 只在样本带帧到达时刻时判定：发射区间取当前登记
    # （current_emission_span——无登记即 None，frame_exposed 判 False）；归一函数
    # 拿不到上一帧到达时刻，传 None 按标称帧周期回推帧起点。样本不带帧到达
    # 时刻（sim／lines 源）→ None（空值，不以 False 冒充未暴露）。
    frame_ts = sample.get("frame_ts")
    if frame_ts is None:
        exposed = None
    else:
        try:
            exposed = frame_exposed(frame_ts, None, current_emission_span())
        except ValueError as exc:
            # 非法到达时刻属样本形状错——归入本函数的 KpiError 族，不裸抛 ValueError。
            raise KpiError(
                f"样本 frame_ts 非法（须为有限实数，主机单调毫秒）: {exc}"
            ) from exc

    return {
        "timestamp_ms": sample.get("timestamp_ms"),
        "link": sample["link"] if "link" in sample else _LINK_BY_SOURCE[source],
        "source": source,
        "per": sample["per_raw"],
        "retries": sample.get("retries", 0),
        "rssi_dbm": sample.get("rssi_dbm") if source in ("esp32", "sim") else None,
        "judge_per": judge_per,
        "rpd": sample.get("rpd") if source == "nrf24" else None,
        "jsr_db": sample.get("jsr_db") if source == "sim" else None,
        "meta": meta,
        "sent_delta": sample.get("sent_delta"),
        "lost_delta": sample.get("lost_delta"),
        "err_delta": sample.get("err_delta"),
        "exposed": exposed,
    }
