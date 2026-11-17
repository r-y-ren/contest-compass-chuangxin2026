"""监测谱采集→monitor.csv 行流（频率 bin+功率+时间戳）——重写规约与签名意图详见 fn_docs/responsibility.md。

消费监测 IQ 块流（read_b210_rx_stream 产出协议：samples/ts/overflow），逐块做
numpy FFT 功率谱（dB），以块级 dict 流式产出 bin 行列表；enforce_bandwidth_limit
在采集参数处实施带宽边界（域三十二 R139：device_bw 语义=真实采集带宽，带宽
不足收窄单窗+声明附首块 meta）；ctx/params 提供泄漏标定表时按频点扣除自漏
（calibrate_leakage 的读表/插值语义，生成器生命周期内表只读一次；表缺/无效/
空表不扣并标注 False，空表另附 leak_note）。

〔域三十二 R139 监测谱轴如实（2026-11-05）：device_bw 语义=真实采集带宽
（backend fs，由调用方注入真值——record_run_streams 注入 sample_rate/1e6、
center_mhz=freq_hz/1e6）；bin 频点=中心+fftshift(fftfreq(nfft, 1/真实带宽))。
缺省不再落 56 假值：device_bw 未注入时按 target_band 宽作单段轴（轴宽=带宽=
全覆盖标签，至少不谎标窗外）。〕

〔域三十八 R165 目标带子扫（2026-11-15）：场景键 subscan_span_mhz（缺省
0/None=现状单窗逐位零变）>0 时目标窗=[center±span/2] 按段宽=fs 均切 N 段
（N=ceil(span/fs)），每段块预算沿 1000 块护栏均分、段间独立调谐——backend
有 set_rx_freq 鸭子（B210）段间物理换频，无鸭子（sim）轴标注按段中心轮转
（谱不变如实）；每产出块附 subscan_segment/subscan_center_mhz 段标注，plan
首块附 'subscan' 形态声明；N 超护栏收窄段数如实声明（不静默截断）。〕
"""
from __future__ import annotations

import math
import os
from typing import Any, Iterator

import numpy as np

from .enforce_bandwidth_limit import (
    _as_finite_pair,
    DEFAULT_FREQ_RANGE_MHZ,
    MonitorError,
    enforce_bandwidth_limit,
)
import src.calibrate_leakage.calibrate_leakage as _leakage_impl

__all__ = ["MonitorError", "capture_monitor_spectrum"]

_DEFAULT_NFFT = 1024
_UNSET = object()
# 全零样本块 |FFT|^2=0 → 10*log10(0)=-inf：压到 float 最小正数，保每 bin dB 恒有限。
_POWER_FLOOR = float(np.finfo(np.float64).tiny)
# R165 子扫总块预算护栏：段数×每段块预算不越此值（沿 record_run_streams
# max_monitor_blocks=1000 缺省口径）；段数超护栏→收窄段数如实声明。
_SUBSCAN_TOTAL_BLOCK_BUDGET = 1000


def _as_positive_int(value: object, name: str) -> int:
    """正整数校验（bool 是 int 子类，一并排除），非法抛 ValueError。"""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} 必须为正整数，收到: {value!r}")
    return int(value)


def _resolve_subscan_span(raw: object) -> float | None:
    """subscan_span_mhz 归一（R165）：None/0=单窗现状（逐位零变）；正有限数=
    子扫总跨 MHz；负/非有限/bool/非数值 → ValueError（调用时即拒）。"""
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(
            f"subscan_span_mhz 必须为正数（MHz）或 0/None（单窗现状），收到: {raw!r}"
        )
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError(
            f"subscan_span_mhz 必须为有限数（MHz），收到: {raw!r}"
        )
    if value == 0.0:
        return None
    if value < 0.0:
        raise ValueError(
            f"subscan_span_mhz 必须为正数（MHz）或 0/None（单窗现状），收到: {raw!r}"
        )
    return value


def _resolve_retune(backend: object) -> Any:
    """backend 句柄的 set_rx_freq 鸭子探测（R165）：可调则回换频句柄，无（sim/
    未注入）回 None（轴标注轮转语义——谱不变如实）。"""
    if backend is None:
        return None
    retune = getattr(backend, "set_rx_freq", None)
    return retune if callable(retune) else None


def _build_subscan_plan(
    band: object,
    span_mhz: float,
    device_bw_mhz: float,
    center_mhz: object,
    freq_range_mhz: object,
    retune_active: bool,
) -> dict:
    """子扫计划（R165）：目标窗 [center±span/2] 按段宽=fs 均切 N 段。

    - N=ceil(span/fs)（至少 1）；段宽=span/N（fs 整除 span 时恰=fs）；
      段中心在窗内均分（c_k=窗底+(k+0.5)·段宽），段 covers 精确铺满窗。
    - 段数超 _SUBSCAN_TOTAL_BLOCK_BUDGET → 收窄到护栏值并声明（不静默截断）；
      每段块预算=护栏均分（budget//N，至少 1）。
    - 目标窗越设备能力域（freq_range_mhz）→ MonitorError；band/center 形状非法
      → ValueError（调用时即拒，零流消费）。
    - plan 附 'subscan' 声明（subscan_span_mhz/segment_count/segment_bw_mhz/
      blocks_per_segment/retuned），note 全文声明形态（含收窄口径与段内 bin
      步长=段宽/nfft）。
    """
    band_lo, band_hi = _as_finite_pair(band, "target_band")
    range_lo, range_hi = _as_finite_pair(freq_range_mhz, "freq_range_mhz")
    fs = float(device_bw_mhz)
    if not math.isfinite(fs) or fs <= 0.0:
        raise ValueError(f"device_bw_mhz 必须为有限正数（子扫段宽依据），收到: {fs!r}")
    if center_mhz is None:
        center = (band_lo + band_hi) / 2.0
    else:
        if isinstance(center_mhz, bool) or not isinstance(center_mhz, (int, float)):
            raise ValueError(
                f"center_mhz 必须为有限数或 None，收到: {center_mhz!r}"
            )
        center = float(center_mhz)
        if not math.isfinite(center):
            raise ValueError(f"center_mhz 必须为有限数或 None，收到: {center_mhz!r}")
    win_lo, win_hi = center - span_mhz / 2.0, center + span_mhz / 2.0
    if win_lo < range_lo or win_hi > range_hi:
        raise MonitorError(
            f"subscan 窗 ({win_lo!r}, {win_hi!r}) MHz 超出设备能力域 "
            f"freq_range_mhz ({range_lo!r}, {range_hi!r})"
        )
    # B93 补审 F3：子扫窗与 target_band 零交集 → ValueError（单窗口径
    # enforce_bandwidth_limit 同型拒收先例——修前静默产出窗外轴：真机 LO 偏离
    # 场景带时叠加 record 路 center 注入，会扫错窗还如实标注）。
    if win_hi <= band_lo or win_lo >= band_hi:
        raise ValueError(
            f"subscan 窗 ({win_lo!r}, {win_hi!r}) MHz 与 target_band "
            f"({band_lo!r}, {band_hi!r}) 零交集——观测窗与目标频段不相交，"
            f"拒收（单窗口径同型：enforce_bandwidth_limit 空交集 ValueError）"
        )
    n_raw = max(1, int(math.ceil(span_mhz / fs)))
    narrowed = n_raw > _SUBSCAN_TOTAL_BLOCK_BUDGET
    n_segments = min(n_raw, _SUBSCAN_TOTAL_BLOCK_BUDGET)
    segment_bw = span_mhz / n_segments
    blocks_per_segment = max(1, _SUBSCAN_TOTAL_BLOCK_BUDGET // n_segments)
    segments = [
        {
            "center_mhz": win_lo + (index + 0.5) * segment_bw,
            "span_mhz": segment_bw,
            "covers": (
                win_lo + index * segment_bw,
                win_lo + (index + 1) * segment_bw,
            ),
        }
        for index in range(n_segments)
    ]
    note = (
        f"subscan: span={span_mhz!r} MHz over {n_segments} segments "
        f"(segment_bw={segment_bw!r} MHz, blocks_per_segment={blocks_per_segment}, "
        f"retune={'set_rx_freq' if retune_active else 'label_rotation'}, "
        f"axis_step_mhz=segment_bw/nfft)"
    )
    if narrowed:
        note += (
            f"; segment_count narrowed {n_raw}->{n_segments} "
            f"(block guardrail {_SUBSCAN_TOTAL_BLOCK_BUDGET})"
        )
    return {
        "segments": segments,
        "limited": narrowed,
        "note": note,
        "subscan": {
            "subscan_span_mhz": float(span_mhz),
            "segment_count": int(n_segments),
            "segment_bw_mhz": float(segment_bw),
            "blocks_per_segment": int(blocks_per_segment),
            "retuned": bool(retune_active),
            "segment_count_narrowed": bool(narrowed),
        },
    }


def _load_coupling_table(table_path: str | None):
    """按路径单次加载泄漏标定表（复用 calibrate_leakage 的读表/校验/插值件）。

    生成器生命周期内只读一次文件；表路径空/文件缺失/结构无效 → None（不扣除，
    不抛——与 calibrate_leakage 扣除请求的容错口径一致）。空表（合法 JSON、
    零测点，标定会话 points=[] 可真实产出）按原样返回空列表，由调用方按
    「无有效表」处理。
    """
    if not table_path or not os.path.isfile(table_path):
        return None
    try:
        return _leakage_impl._load_table(table_path)
    except (OSError, ValueError, TypeError, KeyError):
        return None


def capture_monitor_spectrum(
    ctx: dict | None,
    stream: Any,
    params: dict | None = None,
    *,
    target_band: Any = _UNSET,
    nfft: Any = _UNSET,
    device_bw_mhz: Any = _UNSET,
    center_mhz: Any = _UNSET,
    freq_range_mhz: Any = _UNSET,
    max_bins: Any = _UNSET,
    leakage_table_path: Any = _UNSET,
    subscan_span_mhz: Any = _UNSET,
    backend: Any = _UNSET,
) -> Iterator[dict]:
    """监测谱采集：消费监测 IQ 块流，逐块产出功率谱 bin 行（生成器）。

    输入: ctx=运行上下文 dict|None（可含 'leakage_table_path'、'backend'）；stream=
          监测 IQ 块迭代器（块 dict：'samples' 复数 IQ 序列、'ts' 块时间戳（缺则块
          序号兜底）、'overflow' 溢出标志（缺则 False））；params=采集参数 dict 或
          None，键：target_band=(lo, hi) MHz 必填、nfft=1024、device_bw_mhz=None
          （域三十二 R139：语义=真实采集带宽，由调用方注入 backend 真值——
          record_run_streams 注入 sample_rate/1e6；**缺省不再落 56 假值**：未注入时
          按 target_band 宽作单段轴，轴宽=带宽=全覆盖标签）、center_mhz=观测窗中心
          MHz（缺省 None=计划中心口径，带宽不足收窄时=enforce 的带中点缺省；注入
          backend freq_hz/1e6 即真机 LO 口径）、freq_range_mhz=(70, 6000)、max_bins=
          每块最多产出 bin 数（默认 nfft 全出，超出按 nfft 截断）、
          leakage_table_path=泄漏标定表路径（可选）、subscan_span_mhz=子扫总跨 MHz
          （域三十八 R165：缺省 0/None=现状单窗**逐位零变**；>0 时目标窗
          [center±span/2] 按段宽=fs 均切 N 段逐段轮转采集）、backend=后端句柄
          （R165：有 set_rx_freq 鸭子（B210）段间物理换频；无（sim）轴标注按段
          中心轮转、谱不变如实）——同名关键字参数 > params > ctx（仅
          leakage_table_path/backend）> 缺省。
    输出: 生成器逐块 dict（跳过块不产出）：{'timestamp_ms': 流块 ts 或产出块序号,
          'segment': 段索引（单窗=恒 0；子扫=按每段块预算顺序轮转）, 'center_mhz':
          段中心, 'bins': [{'freq_mhz': float, 'power_db': float}] 升频序列表（FFT
          bin 频点=段中心+fftshift(fftfreq(nfft, 1/真实采集带宽))（域三十二 R139
          轴如实），收窄段/子扫段 span<device_bw 时 offsets 等比缩放（沿既有收窄
          末段手法，频轴不越实际窗），功率=10*log10(|FFT|²/nfft)；max_bins 截断保
          低频端）, 'overflow': 流块溢出标志透传, 'leak_corrected':
          本块任一 bin 完成自漏扣除（表缺/无效/空表→False 不抛；空表另附
          'leak_note': 'empty_table'，对齐 calibrate_leakage 空表 corrected=None+
          note 语义）, 'invalid_blocks_so_far':
          迄今含 NaN/不可解析 IQ 而跳过的块计数}；子扫激活时每块另附
          'subscan_segment': int 段号 / 'subscan_center_mhz': float 段中心（monitor
          行级段标注，subscan 缺省时不出现）；首块另附 'plan'=采集计划（单窗=
          enforce_bandwidth_limit 全量计划（segments/limited/note——带宽收窄声明
          （bandwidth_narrowed+实际窗）随 plan 入首块 meta 透传）；子扫=多段计划
          另附 'subscan' 形态声明（subscan_span_mhz+段数+段宽+每段块预算+retuned
          换频形态，收窄段数如实入 note））。
    错误: 参数/计划错（target_band 缺失或形状非法、nfft/max_bins 非正整数、
          device_bw 非法、subscan_span_mhz 非法 → ValueError；目标频段/子扫窗超
          设备能力域 → MonitorError）在调用时即刻抛出（不推迟到首块 next）；流
          迭代抛出的异常（BackendError 族，含 set_rx_freq 换频失败）原样透传不
          包装；流块非 dict → MonitorError（流中断，走停发射路径）。
    口径: 域三十二：device_bw 语义=真实采集带宽（复基带满带宽采样 fs，调用方注入
          backend 真值）；bin 频点=段中心+fftshift(fftfreq(nfft, 1/真实带宽))；带宽
          不足时计划为收窄单窗（target_band 与 [center±bw/2] 交集，交集空
          ValueError），实际窗随 plan 透传首块 meta；收窄段 span<device_bw 时
          offsets 按段实际 span 等比缩放（段中心±span/2，不越实际窗）；缺省不落
          56 假值——device_bw 未注入时按 target_band 宽作单段轴（轴宽=带宽）。
          域三十八 R165：subscan_span_mhz>0 时段宽=span/N（fs 整除 span 时恰=fs，
          段中心窗内均分、covers 精确铺满窗）；每段块预算=1000 块护栏均分，段数
          超护栏收窄如实声明；总产出块数=段数×每段预算（预算尽或流尽即止）；换频
          时序=段首块拉流前先 set_rx_freq（段间物理换频），sim 无鸭子轴标注按段
          中心轮转（谱不变如实）。
    """
    if ctx is not None and not isinstance(ctx, dict):
        raise ValueError(f"ctx 必须为 dict 或 None，实际类型: {type(ctx).__name__}")
    if params is None:
        effective: dict = {}
    elif isinstance(params, dict):
        effective = params
    else:
        raise ValueError(f"params 必须为 dict 或 None，实际类型: {type(params).__name__}")

    def pick(name: str, kwarg: Any, default: Any = None) -> Any:
        """关键字参数 > params 键 > 缺省值 的三级取值。"""
        if kwarg is not _UNSET:
            return kwarg
        if name in effective:
            return effective[name]
        return default

    band = pick("target_band", target_band, _UNSET)
    if band is _UNSET:
        raise ValueError("缺少 target_band（目标观测频段 (lo, hi) MHz）：须经 params 或关键字参数提供")

    nfft_eff = _as_positive_int(pick("nfft", nfft, _DEFAULT_NFFT), "nfft")

    bins_cap_raw = pick("max_bins", max_bins, None)
    if bins_cap_raw is None:
        bins_cap = nfft_eff
    else:
        bins_cap = min(_as_positive_int(bins_cap_raw, "max_bins"), nfft_eff)

    device_bw_eff = pick("device_bw_mhz", device_bw_mhz, None)  # R139：缺省不落 56 假值
    center_eff = pick("center_mhz", center_mhz, None)
    freq_range_eff = pick("freq_range_mhz", freq_range_mhz, DEFAULT_FREQ_RANGE_MHZ)

    table_eff = pick("leakage_table_path", leakage_table_path, None)
    if table_eff is None and isinstance(ctx, dict):
        table_eff = ctx.get("leakage_table_path")
    if table_eff is None:
        table_path: str | None = None
    elif isinstance(table_eff, (str, os.PathLike)) and str(table_eff).strip():
        table_path = str(table_eff)
    else:
        raise ValueError(f"leakage_table_path 必须为非空路径，收到: {table_eff!r}")

    # R165 子扫键与换频句柄：subscan_span 缺省 None=单窗现状零变；backend 句柄
    # 经鸭子探测（有 set_rx_freq=物理换频，无=轴标注轮转）。
    subscan_span = _resolve_subscan_span(pick("subscan_span_mhz", subscan_span_mhz, None))
    backend_eff = pick("backend", backend, None)
    if backend_eff is None and isinstance(ctx, dict):
        backend_eff = ctx.get("backend")
    retune = _resolve_retune(backend_eff)

    if stream is None:
        raise ValueError("stream 不能为 None（监测 IQ 块迭代器）")
    try:
        chunk_iter = iter(stream)
    except TypeError as exc:
        raise ValueError(f"stream 须为可迭代的监测 IQ 块流: {stream!r}") from exc

    # 采集计划在调用时即刻生成（带宽收窄/子扫形态声明随首块入 meta）；计划错
    # 透传（MonitorError/ValueError）。
    # 域三十二 R139：device_bw 未注入（None）→ 缺省不落 56 假值——按 target_band
    # 宽作单段全覆盖计划（轴宽=带宽；band 形状先经 _as_finite_pair 校验，与
    # enforce 同源口径），频轴即绑带宽、至少不谎标窗外。
    if device_bw_eff is None:
        band_lo, band_hi = _as_finite_pair(band, "target_band")
        axis_bw = band_hi - band_lo
    else:
        axis_bw = float(device_bw_eff)
    if subscan_span is not None:
        # R165 子扫：目标窗 [center±span/2] 按段宽=fs 均切 N 段（band 形状/窗域
        # 在 _build_subscan_plan 内校验）。
        plan = _build_subscan_plan(
            band,
            subscan_span,
            axis_bw,
            center_eff,
            freq_range_eff,
            retune_active=retune is not None,
        )
        subscan_meta = dict(plan["subscan"])
        return _iter_monitor_blocks(
            chunk_iter,
            plan,
            nfft_eff,
            axis_bw,
            bins_cap,
            table_path,
            subscan=subscan_meta,
            retune=retune,
        )
    plan = enforce_bandwidth_limit(
        band,
        device_bw_mhz=axis_bw,
        freq_range_mhz=freq_range_eff,
        center_mhz=center_eff,
    )
    return _iter_monitor_blocks(chunk_iter, plan, nfft_eff, axis_bw, bins_cap, table_path)


def _iter_monitor_blocks(
    chunk_iter: Iterator[Any],
    plan: dict,
    nfft: int,
    sample_rate_mhz: float,
    bins_cap: int,
    table_path: str | None,
    subscan: dict | None = None,
    retune: Any = None,
) -> Iterator[dict]:
    """实际采集循环：入口校验与计划已就绪，此处纯流式产出逻辑。

    R165 子扫（subscan 非 None）：每段块预算顺序轮转——段首块拉流前先经
    retune（set_rx_freq 鸭子，B210 物理换频；None=sim 轴标注轮转）换到段
    中心；总产出块数=段数×每段预算（预算尽或流尽即止）；每产出块附
    subscan_segment/subscan_center_mhz 段标注。subscan None=单窗现状路径
    **逐位零变**（R139 全断言族承载）。
    """
    segments = plan["segments"]
    n_segments = len(segments)
    # bin 基准频轴只依赖 nfft 与真实采集带宽（域三十二 R139：sample_rate_mhz=
    # backend 真实 fs——device_bw 未注入时为 target_band 宽，轴宽=带宽），逐块
    # 复用；收窄计划的段 span<device_bw 时 offsets 按段实际 span 等比缩放
    # （沿既有收窄末段手法，频轴不越实际窗）——子扫段同理（段宽=span/N≤fs，
    # 频轴绑段实际窗）。
    bin_offsets = np.fft.fftshift(np.fft.fftfreq(nfft, d=1.0 / sample_rate_mhz))
    narrowed_plan = bool(plan.get("limited"))
    subscan_active = subscan is not None
    per_segment_blocks = (
        int(subscan["blocks_per_segment"]) if subscan_active else None
    )
    total_block_budget = (
        int(subscan["segment_count"]) * per_segment_blocks if subscan_active else None
    )
    scale_when_narrower = narrowed_plan or subscan_active
    current_segment = -1  # 子扫段游标（-1=未起段；首块触发段 0 调谐）
    axis_by_segment: dict[int, np.ndarray] = {}
    # 泄漏标定表单次读入（生成器生命周期内复用；缺/无效 → None 不扣除）。
    coupling_table = _load_coupling_table(table_path)
    leak_note: str | None = None
    if coupling_table is not None and not coupling_table:
        # 空标定表（合法 JSON、零测点，标定会话 points=[] 可真实产出）：按「无
        # 有效表」处理——不扣不抛（对齐 calibrate_leakage 空表 corrected=None+
        # note 语义），块级标注 empty_table。
        coupling_table = None
        leak_note = "empty_table"

    invalid_so_far = 0  # 含 NaN/不可解析 IQ 的跳过块累计（透传到后续产出块 meta）
    block_index = 0     # 产出块序号（跳过块不占号；驱动段轮转与 ts 兜底）

    while True:
        # R165 子扫：预算尽→收尾；段切换→先调谐再拉块（换频时序=段首块拉流前，
        # 采集样本与段声明同窗）。
        if subscan_active:
            if block_index >= total_block_budget:
                return
            desired_segment = min(
                block_index // per_segment_blocks, n_segments - 1
            )
            if desired_segment != current_segment:
                if retune is not None:
                    retune(float(segments[desired_segment]["center_mhz"]) * 1e6)
                current_segment = desired_segment
        try:
            chunk = next(chunk_iter)
        except StopIteration:
            return
        if not isinstance(chunk, dict):
            raise MonitorError(
                f"监测流块必须为 dict（samples/ts/overflow），收到: {type(chunk).__name__}: {chunk!r}"
            )
        raw = chunk.get("samples")
        if raw is None:
            continue  # 空块（无样本）：跳过不产出、不计无效
        try:
            samples = np.asarray(raw, dtype=np.complex128)
        except (TypeError, ValueError):
            invalid_so_far += 1  # IQ 不可解析为复数：按无效块跳过计数
            continue
        if samples.size == 0:
            continue  # 空块跳过（不占产出块号、不计无效）
        if samples.ndim != 1 or not bool(np.all(np.isfinite(samples))):
            invalid_so_far += 1  # 形状异常或含 NaN/Inf：跳过计数，下一产出块透出累计
            continue

        # 加窗前规整到 nfft：长块截首、短块补零（谱分辨率恒为 nfft 口径）。
        if samples.size >= nfft:
            window = samples[:nfft]
        else:
            window = np.zeros(nfft, dtype=np.complex128)
            window[: samples.size] = samples
        spectrum = np.fft.fftshift(np.fft.fft(window))
        power = np.abs(spectrum) ** 2 / float(nfft)
        power_db = 10.0 * np.log10(np.maximum(power, _POWER_FLOOR))

        if subscan_active:
            segment_index = min(block_index // per_segment_blocks, n_segments - 1)
        else:
            segment_index = block_index % n_segments
        center_mhz = float(segments[segment_index]["center_mhz"])
        offsets = axis_by_segment.get(segment_index)
        if offsets is None:
            span_mhz = float(segments[segment_index]["span_mhz"])
            offsets = (
                bin_offsets * (span_mhz / sample_rate_mhz)
                if scale_when_narrower and span_mhz < sample_rate_mhz
                else bin_offsets
            )
            axis_by_segment[segment_index] = offsets
        timestamp = chunk.get("ts")
        if timestamp is None:
            timestamp = block_index

        leak_corrected = False
        rows: list[dict] = []
        for offset, db_value in zip(offsets, power_db):
            freq_mhz = float(offset + center_mhz)
            power_value = float(db_value)
            # 自漏扣除：频点查表插值回加（corrected = measured + coupling，表已
            # 单次读入）；表缺/无效 → 不扣不抛，块级标注 False。
            if coupling_table is not None and freq_mhz > 0.0 and math.isfinite(power_value):
                coupling_db = _leakage_impl._lookup_coupling(coupling_table, freq_mhz)[0]
                power_value = float(power_value + coupling_db)
                leak_corrected = True
            rows.append({"freq_mhz": freq_mhz, "power_db": power_value})

        block_out: dict = {
            "timestamp_ms": timestamp,
            "segment": segment_index,
            "center_mhz": center_mhz,
            "bins": rows[:bins_cap],
            "overflow": bool(chunk.get("overflow", False)),
            "leak_corrected": leak_corrected,
            "invalid_blocks_so_far": invalid_so_far,
        }
        if subscan_active:
            block_out["subscan_segment"] = int(segment_index)
            block_out["subscan_center_mhz"] = float(center_mhz)
        if leak_note is not None:
            block_out["leak_note"] = leak_note  # 空表标注（有表可扣时不出现）
        if block_index == 0:
            block_out["plan"] = plan  # 分段计划+受限口径只附首块
        yield block_out
        block_index += 1
