"""SigMF 录制真值 facts 组装（R106）——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

把一次录制所需的真值事实收敛为一个 dict：样式/实际后端/载波频率/采样率/运行号/
时钟口径/功率档序列/录制窗口/样式参数。写路径（record_run_streams._recording_ctx）
在调用方未显式给 facts 时以本函数从 scenario + selection + events.jsonl 重建，
交给 write_sigmf_recording 的 annotate_truth_labels 产 SigMF 元数据。

- 采样率为必填真值：取 scenario['fs']，缺失回退 'sample_rate'/'sample_rate_hz'；
  仍缺失或非有限正数 → ValueError（绝不落 1.0 之类的编造值）；
- 功率档从事件流收敛：GB 的 type='power_step' 与 distance 的 type='distance_step'
  映射为 {'step','target_db','ts'}；只收 ts 为有限数值的条目并按 ts 升序
  （同一毫秒顺序保持事件出现序）；
- 可选事实（clock_ref/params/window/无功率档）缺省时不伪造：clock_ref 原样
  透传，params 缺省空 dict，window 缺/非法 → None，无功率档 → []。
"""
from __future__ import annotations

import math
from numbers import Real

__all__ = ["build_recording_facts"]

#: 缺省事实口径（可选事实缺失时不编造具体值，只给中性标记）。
_DEFAULT_STYLE = "unspecified"
_DEFAULT_BACKEND = "unknown"
_DEFAULT_RUN_ID = "run"

#: 采样率回退键序：fs 优先，缺失才回退 sample_rate/sample_rate_hz。
_SAMPLE_RATE_KEYS = ("fs", "sample_rate", "sample_rate_hz")


def _is_number(value) -> bool:
    """数值判定：int/float 等实数（bool 是 int 子类但语义非数值，拒）。"""
    return isinstance(value, Real) and not isinstance(value, bool)


def _finite_number(value) -> bool:
    """有限实数判定（ts/频率/采样率的可算性）。"""
    return _is_number(value) and math.isfinite(value)


def _non_empty_text(value) -> str | None:
    """非空 str 归一：空白串视同缺失（None）。"""
    if isinstance(value, str) and value.strip():
        return value
    return None


def _backend_name(selection) -> str | None:
    """实际选择键：selection 为 str 直用，dict 取 backend 再 name（空白视缺失）。"""
    if isinstance(selection, str):
        return _non_empty_text(selection)
    if isinstance(selection, dict):
        for key in ("backend", "name"):
            name = _non_empty_text(selection.get(key))
            if name is not None:
                return name
    return None


def _resolve_freq_hz(scenario: dict):
    """载波频率：freq_hz 优先，缺失回退 freq_mhz×1e6；两者皆缺/非法→ValueError。"""
    freq_hz = scenario.get("freq_hz")
    if freq_hz is not None:
        if not _finite_number(freq_hz) or freq_hz < 0:
            raise ValueError(
                f"scenario['freq_hz'] 非法（须为有限非负数值），实际为 {freq_hz!r}"
            )
        return freq_hz
    freq_mhz = scenario.get("freq_mhz")
    if freq_mhz is not None:
        if not _finite_number(freq_mhz) or freq_mhz < 0:
            raise ValueError(
                f"scenario['freq_mhz'] 非法（须为有限非负数值），实际为 {freq_mhz!r}"
            )
        return freq_mhz * 1e6
    raise ValueError(
        "scenario 缺载波频率：须含 'freq_hz'（Hz）或 'freq_mhz'（MHz）"
    )


def _resolve_sample_rate(scenario: dict):
    """采样率：fs 优先，缺失回退 sample_rate/sample_rate_hz；非有限正数→ValueError。"""
    for key in _SAMPLE_RATE_KEYS:
        value = scenario.get(key)
        if value is None:
            continue
        if not _finite_number(value) or value <= 0:
            raise ValueError(
                f"scenario[{key!r}] 非法（须为有限正数采样率），实际为 {value!r}"
            )
        return value
    raise ValueError(
        "scenario 缺采样率：须含 'fs'（缺失时回退 'sample_rate'/'sample_rate_hz'）"
    )


def _valid_window(window):
    """录制窗口校验：dict 且 start_ts/end_ts 均为有限数值且 end>start，否则 None。"""
    if not isinstance(window, dict):
        return None
    start_ts = window.get("start_ts")
    end_ts = window.get("end_ts")
    if not (_finite_number(start_ts) and _finite_number(end_ts)):
        return None
    if not end_ts > start_ts:
        return None
    return {"start_ts": start_ts, "end_ts": end_ts}


def _step_target_db(event: dict):
    """功率档电平：target_db 优先，缺失回退 achieved_db（distance 事件另含 attenuation 子结构）。"""
    target = event.get("target_db")
    if target is None:
        target = event.get("achieved_db")
    if target is None:
        attenuation = event.get("attenuation")
        if isinstance(attenuation, dict):
            target = attenuation.get("target_db")
            if target is None:
                target = attenuation.get("achieved_db")
    return target


def _power_steps(events) -> list:
    """事件流→功率档序列：GB power_step / distance distance_step，ts 有限才收、按 ts 升序。"""
    if events is None:
        return []
    try:
        iterator = iter(events)
    except TypeError:
        raise ValueError(
            f"events 必须为可迭代事件序列，实际为 {type(events).__name__}"
        ) from None
    steps = []
    for event in iterator:
        if not isinstance(event, dict):
            continue
        if event.get("type") not in ("power_step", "distance_step"):
            continue
        ts = event.get("ts")
        if not _finite_number(ts):
            continue
        steps.append(
            {
                "step": event.get("step"),
                "target_db": _step_target_db(event),
                "ts": ts,
            }
        )
    steps.sort(key=lambda step: step["ts"])
    return steps


def build_recording_facts(scenario, selection, clock_ref, events, window=None) -> dict:
    """组装录制 facts：fs/实际 backend/clock_ref/功率档/window；缺可选给 status。

    输入: 场景+选择结果+时钟+事件序列+录制窗口 / 输出: facts dict / 错误: 必填缺失→ValueError。
    """
    scenario = scenario if isinstance(scenario, dict) else {}

    style = (
        _non_empty_text(scenario.get("style"))
        or _non_empty_text(scenario.get("jamming_style"))
        or _DEFAULT_STYLE
    )
    backend = (
        _backend_name(selection)
        or _non_empty_text(scenario.get("backend"))
        or _DEFAULT_BACKEND
    )
    sample_rate = _resolve_sample_rate(scenario)
    freq_hz = _resolve_freq_hz(scenario)

    run_id = _non_empty_text(scenario.get("run_id"))
    if run_id is None and isinstance(selection, dict):
        run_id = _non_empty_text(selection.get("run_id"))
    if run_id is None:
        run_id = _DEFAULT_RUN_ID

    params = scenario.get("params") or {}

    return {
        "style": style,
        "backend": backend,
        "freq_hz": freq_hz,
        "sample_rate": sample_rate,
        "run_id": run_id,
        "clock_ref": clock_ref,
        "power_steps": _power_steps(events),
        "window": _valid_window(window),
        "params": params,
    }
