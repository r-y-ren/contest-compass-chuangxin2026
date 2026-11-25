"""发射区间→样本跨度：由发射起止与录制窗口起点换算 sample_start 与 sample_count，并标标注质量（纯函数，R188）——重写规约与签名意图详见 fn_docs/responsibility.md。

R188（演进轮⑭ 2026-11-25，B109）：真机录音标注跨度的换算主体。旧法由 power_step 时间戳
外推（_backfill_annotation_spans），而 power_step 记在突发之后，标注窗对不上实际发射；
新法由该档实际发射区间 [tx_start_ts, tx_stop_ts]（record_emission_span 的登记口径）直接
换算。三个时间戳同属一把主机单调钟的毫秒：起点＝「发射起点 − 录制起点」× 采样率，计数
＝「发射时长」× 采样率，均四舍五入到整数样本。发射起点早于录制起点时起点贴 0、计数扣掉
被截的那一段（不为负）。质量标记：算出的计数为 0（发射与录音无重叠，或零时长）一律标
low；非零跨度才看 energy_ratio（标注窗内信号能量占比，由调用方算好传入），不足 80% 标
low，不静默。返回的键即 SigMF 标注键，调用方可直接并入标注条目。本函数不夹取到录音
长度——越出实录样本域仍归 write_sigmf_recording 的既有夹取逻辑。
"""
from __future__ import annotations

import math
from numbers import Real

#: 能量占比下限：非零跨度下，标注窗内信号能量占比低于它 → annotation_quality="low"（R188：不足 80%）。
_ENERGY_RATIO_FLOOR = 0.8

#: energy_ratio 写入 jam:energy_ratio 时保留的小数位（R188 真机验收的能量门对账口径）。
_ENERGY_RATIO_DECIMALS = 4


def _finite_real(value: object, name: str, expect: str) -> float:
    """域校验：有限实数（bool 拒、须 int/float 等实数且有限），合格则归一成 float。"""
    ok = not isinstance(value, bool) and isinstance(value, Real)
    if ok:
        try:
            ok = math.isfinite(float(value))
        except OverflowError:
            # 超出 float 范围的超大 int 转 float 溢出：视作非有限，按参数名拒收（不裸抛 OverflowError）。
            ok = False
    if not ok:
        raise ValueError(f"{name} 须为有限实数（{expect}），收到 {value!r}")
    return float(value)


def annotation_span_from_tx(tx_start_ts: float, tx_stop_ts: float, recording_start_ts: float, sample_rate: float, energy_ratio: float) -> dict:
    """发射区间→样本跨度：由发射起止与录制窗口起点换算 sample_start 与 sample_count，并标标注质量（纯函数，R188）（详见 fn_docs/responsibility.md）。

    输入: tx_start_ts／tx_stop_ts（该档发射起止，主机单调毫秒——record_emission_span 的
        登记口径）、recording_start_ts（录制起点，同一把钟上的毫秒）、sample_rate（采样率，
        每秒样本数）、energy_ratio（标注窗内信号能量占比，0–1，调用方算好传入） /
    输出: 恰四键 dict，键即 SigMF 标注键（可直接并入标注条目）——core:sample_start＝
        round((tx_start_ts − recording_start_ts) × sample_rate / 1000)、
        core:sample_count＝round((tx_stop_ts − tx_start_ts) × sample_rate / 1000)（均为
        非负 int；Python round 口径，恰半样本取偶）；发射起点早于录制起点 →
        core:sample_start=0、core:sample_count 扣掉录制起点之前被截的那一段（不为负，
        发射全在录制起点之前即 0）；jam:annotation_quality＝core:sample_count 为 0 时
        一律 "low"，否则 energy_ratio 不足 0.8 为 "low"、其余为 "good"（恰 0.8 为 good；
        按写入的 4 位小数值判——标记与写盘值同一个数）；jam:energy_ratio＝energy_ratio
        保留 4 位小数 /
    错误: 任一入参非有限实数（bool、NaN、±inf、str、None 等）、tx_stop_ts 小于
        tx_start_ts、sample_rate ≤ 0、energy_ratio 不在 [0, 1] 内 → ValueError，消息点名
        出错的参数与收到的值；入参有限但换算溢出（毫秒差 × 采样率超出 float 可表示范围）
        同样 ValueError——除 ValueError 外不抛。不夹取到录音长度（归 write_sigmf_recording
        既有逻辑）。
    """
    # 域校验先于换算（口径同 record_emission_span 的 ts：bool 拒、须实数且有限），入参
    # 归一成 float——下面的换算与 round 全程走 Python float，结果恒为内建 int／float。
    tx_start = _finite_real(tx_start_ts, "tx_start_ts", "主机单调毫秒")
    tx_stop = _finite_real(tx_stop_ts, "tx_stop_ts", "主机单调毫秒")
    recording_start = _finite_real(recording_start_ts, "recording_start_ts", "主机单调毫秒")
    rate = _finite_real(sample_rate, "sample_rate", "采样率")
    ratio = _finite_real(energy_ratio, "energy_ratio", "窗内信号能量占比")
    if tx_stop < tx_start:
        raise ValueError(
            f"tx_stop_ts 不得小于 tx_start_ts，收到 {tx_stop_ts!r} < {tx_start_ts!r}"
        )
    if rate <= 0:
        raise ValueError(f"sample_rate 须为正数（每秒样本数），收到 {sample_rate!r}")
    if not 0 <= ratio <= 1:
        raise ValueError(
            f"energy_ratio 须在 [0, 1] 内（窗内信号能量占比），收到 {energy_ratio!r}"
        )

    # 毫秒 → 样本：四舍五入到整数样本（Python round 口径，恰半取偶——与同包
    # _ms_to_samples 的「四舍五入」同源）。入参有限也可能在换算中溢出：毫秒差 × 采样率
    # 超出 float 可表示范围得 ±inf，round 取整抛 OverflowError——转成 ValueError。
    try:
        raw_start = round((tx_start - recording_start) * rate / 1000)
        sample_count = round((tx_stop - tx_start) * rate / 1000)
    except OverflowError:
        raise ValueError(
            "发射区间→样本跨度换算溢出（毫秒差 × 采样率超出 float 可表示范围），收到 "
            f"tx_start_ts={tx_start_ts!r}, tx_stop_ts={tx_stop_ts!r}, "
            f"recording_start_ts={recording_start_ts!r}, sample_rate={sample_rate!r}"
        ) from None
    if raw_start < 0:
        # 发射起点早于录制起点：起点贴 0，计数扣掉录制起点之前被截的那一段（|raw_start|
        # 个样本）——发射全在录制起点之前时扣成 0，不为负。
        sample_count = max(0, sample_count + raw_start)
        raw_start = 0

    # 质量标记：算出的计数为 0（发射与录音无重叠，或零时长）一律 low；非零跨度才看能量
    # 占比——按写入的 4 位小数值判（与 jam:energy_ratio 是同一个数）：标记与写盘值永远
    # 一致，对账脚本拿写盘值反推不会在 0.8 下方出现“写成 0.8 却标 low”的窄带（主会话
    # B109 开工处置）。
    energy_ratio = float(round(ratio, _ENERGY_RATIO_DECIMALS))
    is_low = sample_count == 0 or energy_ratio < _ENERGY_RATIO_FLOOR

    return {
        "core:sample_start": raw_start,
        "core:sample_count": sample_count,
        "jam:annotation_quality": "low" if is_low else "good",
        "jam:energy_ratio": energy_ratio,
    }
