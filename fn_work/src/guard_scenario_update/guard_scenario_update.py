"""场景保存服务端守卫（R103）——重写规约与签名意图详见 fn_docs/responsibility.md 域二十六。

防线口径（PUT /api/scenarios/{name} 的第二道防线，前端禁写之外的服务端兜底）：
- 两侧文本均以 yaml.safe_load 解析；任一解析失败/顶层非映射 → ValueError 如实
  点名（旧文件损坏绝不当成「无丢失」静默放行）。
- `bands` 按多重集比较（元素身份用规范化后的结构等价：int 2400 与 float
  2400.0 同带；[a, b] 与 (a, b) 同带）——旧有新无即计入 dropped_bands；
  仅数量比较不够（同数量换带同样丢带）。`bands` 键本身从 dropped_keys 中
  剔除，丢失全部频段统一由 dropped_bands 报告（避免同一事实双列）。
- 顶层键集：旧有新无的一切键（components/tx_gain_db/judge_per_threshold/
  record/shielded_box/dut_scope/declarations 等表单不表达的键）→ dropped_keys
  （排序稳定）；新内容多出的键合法。
- allow_drop=True 仅由调用方显式传入（路由层只认显式 query/body 真值），此时
  ok=True 放行，但 dropped_* 仍如实报告实际丢失项供审计。
- 输出 {'ok', 'dropped_bands', 'dropped_keys'}：ok=False 即应拒绝写盘；
  丢失频段条目为旧文本中的原值（JSON 友好：tuple 已由 safe_load 展开为 list）。
"""
from __future__ import annotations

from collections import Counter

__all__ = ["guard_scenario_update"]

try:
    import yaml as _yaml
except ImportError:  # pragma: no cover - 运行环境依赖缺省在位（requirements.txt）
    _yaml = None


def _parse(text: object, label: str) -> object:
    """解析一侧场景文本；非 str/解析失败/多文档→ValueError 点名侧别与原因。"""
    if not isinstance(text, str):
        raise ValueError(f"{label}必须为 str（YAML 文本），实际: {type(text).__name__}")
    if _yaml is None:  # pragma: no cover - 仅在缺 PyYAML 的环境触发
        raise ValueError(f"{label}解析不可用：缺少 PyYAML（pip install pyyaml）")
    try:
        return _yaml.safe_load(text)
    except _yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        line = getattr(mark, "line", None)
        loc = f"（第 {line + 1} 行起）" if line is not None else ""
        raise ValueError(f"{label} YAML 解析失败{loc}: {exc}") from exc


def _canonical(value: object) -> object:
    """结构等价规范化：dict/list 递归；标量保留原值（int/float 等值、True==1 无碍）。"""
    if isinstance(value, dict):
        return ("dict", tuple(sorted((str(k), _canonical(v)) for k, v in value.items())))
    if isinstance(value, (list, tuple)):
        return ("list", tuple(_canonical(item) for item in value))
    if isinstance(value, (str, int, float, bool)) or value is None:
        return ("scalar", value)
    return ("repr", repr(value))


def _bands_of(mapping: dict, label: str) -> list:
    """取一侧 bands：缺键→[]（缺频段由 dropped_bands 报告）；键在但非 list→ValueError。"""
    if "bands" not in mapping:
        return []
    bands = mapping["bands"]
    if not isinstance(bands, list):
        raise ValueError(
            f"{label} bands 形状错误：须为频段二元组列表，实际为 "
            f"{type(bands).__name__}: {bands!r}"
        )
    return bands


def _dropped_bands(old_bands: list, new_bands: list) -> list:
    """多重集差：按旧序输出新内容中不再按数量在场的频段原值。"""
    remaining = Counter(_canonical(band) for band in new_bands)
    dropped: list = []
    for band in old_bands:
        key = _canonical(band)
        if remaining.get(key, 0) > 0:
            remaining[key] -= 1
        else:
            dropped.append(band)
    return dropped


def guard_scenario_update(old_text, new_text, allow_drop=False):
    """比较新旧场景：丢频段/丢表单不表达键→拒绝；allow_drop=True 放行。

    Args:
        old_text: 原场景 YAML 全文（PUT 前从磁盘读回的旧文）。
        new_text: 待写入的新场景 YAML 全文。
        allow_drop: 仅显式 True 才放行丢带/丢键（默认 False；非 bool→ValueError）。

    Returns:
        {'ok': bool, 'dropped_bands': list, 'dropped_keys': list}——
        ok=False 表示应拒绝写盘；allow_drop=True 且有丢失时 ok=True 但
        dropped_* 仍列实际丢失项。

    Raises:
        ValueError: 两侧文本非 str；PyYAML 解析失败/多文档；顶层非映射；
            bands 键存在但非 list；allow_drop 非 bool。
    """
    if not isinstance(allow_drop, bool):
        raise ValueError(
            f"allow_drop 必须为 bool（仅显式 true 放行），实际: "
            f"{type(allow_drop).__name__}: {allow_drop!r}"
        )
    old = _parse(old_text, "旧场景")
    new = _parse(new_text, "新场景")
    for label, mapping in (("旧场景", old), ("新场景", new)):
        if not isinstance(mapping, dict):
            raise ValueError(
                f"{label}顶层须为 YAML 映射（key: value），实际为 "
                f"{type(mapping).__name__}: {mapping!r}"
            )

    dropped_bands = _dropped_bands(
        _bands_of(old, "旧场景"), _bands_of(new, "新场景")
    )
    # bands 独立成项（丢失全部频段由 dropped_bands 报告），其余顶层键全量对账——
    # 表单不认识的任何键（components/record/声明块等）都不允许被表单保存静默抹掉。
    dropped_keys = sorted(
        (key for key in old if key != "bands" and key not in new), key=str
    )

    return {
        "ok": bool(allow_drop) or not (dropped_bands or dropped_keys),
        "dropped_bands": dropped_bands,
        "dropped_keys": dropped_keys,
    }
