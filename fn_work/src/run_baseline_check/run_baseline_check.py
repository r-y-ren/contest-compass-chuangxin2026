"""无干扰对照段：基线异常即中止防误报——B12 顶层，R24；重写规约与签名意图详见 fn_docs/responsibility.md。

正式注入干扰前的对照段判据（R24：每轮先跑无干扰基线，异常即中止防误报）：

- 输入为**收归一行流**的 ``samples``：normalize_kpi（B11）已归一的统一 KPI 行
  ——判据口径 ``judge_per``、``rssi_dbm`` 等字段沿用归一产出，本函数不收原始
  样本、不做二次归一；
- 窗口径按 dut source 分档（R157/B71 拒收先例：真串口 500ms/帧攒不满判据样本窗）：
  - 真串口链（行 ``source`` 恒为 ``'esp32'``/``'nrf24'``）→ **帧数口径**
    ``min_frames``（默认 10）：帧数=消费行总数（逐行=逐帧），窗内聚合既有
    增量 PER 样本（均值仍按 ``judge_per`` 非 None 判据样本）；帧数不足 →
    ``insufficient_baseline_frames``（与样本不足拒收形态同态）；帧数足而判据
    全缺（全窗不可比）仍按 ``insufficient_baseline_samples`` 保守拒绝；帧数足
    而可判帧不足门槛 ``min_judged``（默认 ceil(0.8 × ``min_frames``)，
    ``min_frames``=10 → 8；演进轮⑭ B99/R174）→ ``insufficient_baseline_judged``
    保守拒绝——放行须 ``n_judged`` ≥ ``min_judged`` 且 PER 均值 < 阈值；
  - sim/replay（及不带 ``source`` 键的行——CSV 回读形态）→ 沿**样本数口径**
    ``min_samples``（默认 10，按判据样本计）逐位零变（``min_judged`` 不参与
    判定）；
- 聚合窗口健康判据：
  - PER 均值 < ``baseline_per_threshold``（默认 0.05——基线比 EN 300 328 判据
    0.10 更严：无干扰段对环境噪声敏感）→ 基线健康放行；健康要求**严格低于**
    阈值，均值恰等于阈值按超阈处理；
  - 判据样本不足（判据样本数 < ``min_samples``，含 ``judge_per`` 全 None 的
    不可比窗）→ **保守拒绝**——无法判健康即不放行；
  - RSSI 稳定性（有 ``rssi_dbm`` 样本时极差 < ``rssi_range_db``，默认 20dB）：
    超限仅记 ``warning:`` 前缀违例条目，不中止、不影响放行；
- 聚合为顺序无关统计（均值/极差/计数），时间戳乱序容忍；
- PER 均值以 ``math.fsum``（精确舍入求和）聚合——朴素 ``+=`` 累加的浮点误差
  会让恰等阈边界翻转（十行恰 0.05 的朴素均值 0.049999999999999996 < 0.05
  被误放行；fsum 恰得 0.05，按"均值≥阈即超阈"口径正确拒绝）。

调用方：execute_gb42590_protocol（前置）；run_demo。
"""
from __future__ import annotations

import math
from collections.abc import Iterable

#: 基线 PER 放行阈（比判据 0.10 更严：基线段对环境噪声敏感）。
DEFAULT_BASELINE_PER_THRESHOLD = 0.05

#: 判基线健康所需最小判据样本数（``judge_per`` 非 None 的样本数下限）。
DEFAULT_MIN_SAMPLES = 10

#: 真串口链（esp32/nrf24）帧数口径窗下限（帧=消费行，B71 拒收先例分档键）。
DEFAULT_MIN_FRAMES = 10

#: 帧数口径可判帧门槛缺省比例：min_judged = ceil(0.8 × min_frames)（演进轮⑭
#: B99/R174——帧数足而可判帧不足，少数可判帧的均值不足以代表整窗）。
_JUDGED_FRAME_RATIO = 0.8

#: 真串口链源（帧数口径分档键）；行 source 不属此集即沿样本数口径。
_SERIAL_LINK_SOURCES = frozenset({"esp32", "nrf24"})

#: RSSI 稳定性极差阈（dB）。
DEFAULT_RSSI_RANGE_DB = 20.0

_ADVICE_PASS = "基线健康，放行正式干扰注入"
_ADVICE_PASS_RSSI_UNSTABLE = "基线健康，放行正式干扰注入；RSSI 波动大，建议关注环境稳定性"
_ADVICE_PER_EXCEEDED = "排查环境噪声或链路自身故障后再测"
_ADVICE_INSUFFICIENT = "延长基线采集窗口"


def _resolve_threshold(threshold: dict | None) -> tuple[float, int, float, int, int]:
    """解析阈值覆盖，返回 (baseline_per_threshold, min_samples, rssi_range_db, min_frames, min_judged)。

    min_judged（帧数口径可判帧门槛，演进轮⑭ B99/R174）缺省 =
    ceil(0.8 × min_frames)；显式给出须为非负 int（bool 拒）——形状校验与
    窗口径无关（样本数口径下 min_judged 不参与判定，但给了就得合法）。
    """
    if threshold is None:
        return (
            DEFAULT_BASELINE_PER_THRESHOLD,
            DEFAULT_MIN_SAMPLES,
            DEFAULT_RSSI_RANGE_DB,
            DEFAULT_MIN_FRAMES,
            math.ceil(_JUDGED_FRAME_RATIO * DEFAULT_MIN_FRAMES),
        )
    if not isinstance(threshold, dict):
        raise ValueError(
            f"threshold must be dict or None, got {type(threshold).__name__}: {threshold!r}"
        )
    min_frames = threshold.get("min_frames", DEFAULT_MIN_FRAMES)
    if "min_judged" in threshold:
        min_judged = threshold["min_judged"]
        # bool 是 int 子类：isinstance 单判会放过 True/False，须先拒 bool。
        if (
            isinstance(min_judged, bool)
            or not isinstance(min_judged, int)
            or min_judged < 0
        ):
            raise ValueError(
                f"threshold['min_judged'] must be a non-negative int, "
                f"got {type(min_judged).__name__}: {min_judged!r}"
            )
    else:
        min_judged = math.ceil(_JUDGED_FRAME_RATIO * min_frames)
    return (
        threshold.get("baseline_per_threshold", DEFAULT_BASELINE_PER_THRESHOLD),
        threshold.get("min_samples", DEFAULT_MIN_SAMPLES),
        threshold.get("rssi_range_db", DEFAULT_RSSI_RANGE_DB),
        min_frames,
        min_judged,
    )


def run_baseline_check(samples: Iterable[dict], threshold: dict | None = None) -> dict:
    """无干扰对照段：基线 KPI 聚合判健康，异常即中止防误报。

    Args:
        samples: normalize_kpi 已归一的基线 KPI 行流（单遍消费，迭代器亦可）；
            逐行读取 ``judge_per``（判据 PER，None=不可比窗不计入判据）与
            ``rssi_dbm``（None=该样本无 RSSI，跳过稳定性统计）。行携带的
            ``source`` 键（归一产出恒有）即窗口径分档键：全流恒为真串口链
            （esp32/nrf24）→帧数口径；sim/replay/不带 source（CSV 回读形态）
            →样本数口径。
        threshold: 阈值覆盖 dict，可选项 ``baseline_per_threshold``（默认 0.05）、
            ``min_samples``（默认 10，样本数口径）、``rssi_range_db``（默认 20.0）、
            ``min_frames``（默认 10，真串口链帧数口径）、``min_judged``（帧数口径
            可判帧门槛，默认 ceil(0.8 × min_frames)——min_frames=10 → 8；非负
            int，bool 拒，显式给出即校验，两种窗口径通用）；None 用全默认。

    Returns:
        基线报告 dict::

            {'passed': bool,                # 放行与否（RSSI 警告不影响）
             'per_mean': float | None,      # 判据样本 PER 均值（无可判样本时 None）
             'n_samples': int,              # 消费行总数（含不可判行；帧数口径下即帧数）
             'n_judged': int,               # judge_per 非 None 的判据样本数
             'violations': [str],           # 拒绝原因 + 'warning:rssi_unstable' 等警告条目
             'stop_reason': str | None,     # 'baseline_per_exceeded' |
                                           # 'insufficient_baseline_samples' |
                                           # 'insufficient_baseline_frames' |
                                           # 'insufficient_baseline_judged' | None
             'advice': str,                 # 排查提示（超阈→查环境噪声/链路；
                                           # 样本/帧数/可判帧不足→延长采集窗口；
                                           # 健康→放行）
             'dut_source': str,             # 〔条件键〕观察到的行 source（无 source 行不附）
             'window_basis': str}           # 〔条件键〕窗口径注记 'frames'|'samples'
                                           # （与 dut_source 同现同缺；无 source 行沿
                                           # 既有输出形状零变——CSV 回读路径兼容）

    Raises:
        ValueError: samples 非可迭代对象；或流中行非 dict（指明行号与类型，消费
            即中止）；或 threshold 非 dict 且非 None；或 threshold['min_judged']
            显式给出但非非负 int（bool 拒；与窗口径无关）。
    """
    per_threshold, min_samples, rssi_range_db, min_frames, min_judged = (
        _resolve_threshold(threshold)
    )

    try:
        rows = iter(samples)
    except TypeError:
        raise ValueError(
            f"samples must be an iterable of normalize_kpi rows, "
            f"got {type(samples).__name__}: {samples!r}"
        ) from None

    n_samples = 0
    n_judged = 0
    judged_per_values: list[float] = []  # 判据样本收集后 math.fsum（恰等阈不漂移）
    rssi_values: list[float] = []
    sources_seen: list[str] = []  # 分档键观察（首见序去重；None=行不带 source）

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(
                f"samples[{index}] must be a dict (normalize_kpi row), "
                f"got {type(row).__name__}: {row!r}"
            )
        n_samples += 1
        source = row.get("source")
        if source is not None and source not in sources_seen:
            sources_seen.append(source)
        judge_per = row.get("judge_per")
        if judge_per is not None:
            n_judged += 1
            judged_per_values.append(judge_per)
        rssi = row.get("rssi_dbm")
        if rssi is not None:
            rssi_values.append(rssi)

    # math.fsum：精确舍入求和——恰等阈口径（均值 ≥ 阈即超阈）不被朴素累加的
    # 浮点误差翻转（十行恰 0.05：朴素均值 0.0499…96 误放行，fsum 恰 0.05 拒）。
    per_mean = (
        math.fsum(judged_per_values) / n_judged if n_judged else None
    )

    # 窗口径分档（R157）：全流恒真串口链（esp32/nrf24，B71 500ms/帧语境）→
    # 帧数口径 min_frames（帧=消费行，窗内聚合既有增量 PER 样本）；sim/replay/
    # 不带 source 的行（CSV 回读形态）→样本数口径逐位零变。
    use_frames = bool(sources_seen) and set(sources_seen) <= _SERIAL_LINK_SOURCES

    violations: list[str] = []
    if use_frames:
        # 帧数口径：帧数不足拒收（与样本不足拒收形态同态）；帧数足后先过可判帧
        # 门槛（R174：n_judged < min_judged 保守拒绝——少数可判帧的均值不足以
        # 代表整窗），再沿用均值判据（不可比窗不计判据但计帧）。
        if n_samples < min_frames:
            passed = False
            stop_reason = "insufficient_baseline_frames"
            advice = _ADVICE_INSUFFICIENT
            violations.append(stop_reason)
        elif per_mean is None:
            # 帧数足而判据全缺（全窗不可比）：无法判健康即不放行（保守口径沿）
            passed = False
            stop_reason = "insufficient_baseline_samples"
            advice = _ADVICE_INSUFFICIENT
            violations.append(stop_reason)
        elif n_judged < min_judged:
            # 帧数足而可判帧不足门槛（0 < n_judged < min_judged）：保守不放行，
            # 已可判的少数帧均值仍随报告透出供对照。
            passed = False
            stop_reason = "insufficient_baseline_judged"
            advice = _ADVICE_INSUFFICIENT
            violations.append(stop_reason)
        elif per_mean >= per_threshold:
            passed = False
            stop_reason = "baseline_per_exceeded"
            advice = _ADVICE_PER_EXCEEDED
            violations.append(stop_reason)
        else:
            passed = True
            stop_reason = None
            advice = _ADVICE_PASS
    elif per_mean is None or n_judged < min_samples:
        # 保守拒绝：判据样本不足（含 judge_per 全 None 的不可比窗）——无法判健康
        # 即不放行；已可判的少数样本均值仍随报告透出供对照。
        passed = False
        stop_reason = "insufficient_baseline_samples"
        advice = _ADVICE_INSUFFICIENT
        violations.append(stop_reason)
    elif per_mean >= per_threshold:
        passed = False
        stop_reason = "baseline_per_exceeded"
        advice = _ADVICE_PER_EXCEEDED
        violations.append(stop_reason)
    else:
        passed = True
        stop_reason = None
        advice = _ADVICE_PASS

    rssi_unstable = bool(rssi_values) and (
        max(rssi_values) - min(rssi_values)
    ) >= rssi_range_db
    if rssi_unstable:
        # RSSI 不稳仅警告：violations 记 warning 前缀条目，不中止、不影响放行。
        violations.append("warning:rssi_unstable")
        if passed:
            advice = _ADVICE_PASS_RSSI_UNSTABLE

    report = {
        "passed": passed,
        "per_mean": per_mean,
        "n_samples": n_samples,
        "n_judged": n_judged,
        "violations": violations,
        "stop_reason": stop_reason,
        "advice": advice,
    }
    if sources_seen:
        # 口径分档注记（source 分档键+窗口径）：行不带 source（CSV 回读形态）
        # 不附——既有输出形状与消费方逐位零变。
        report["dut_source"] = sources_seen[0]
        report["window_basis"] = "frames" if use_frames else "samples"
    return report
