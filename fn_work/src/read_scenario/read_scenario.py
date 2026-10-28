"""读取单个场景原文（R103）——重写规约与签名意图详见 fn_docs/responsibility.md 域二十六。

口径（与 GET /api/scenarios 的列表扫描同源）：
- 场景名按列表口径视为「文件名 stem」：<name>.yaml 优先、<name>.yml 次之；
  两者并存时取 .yaml（确定性口径，列表侧两者会各出一张同名卡——存量歧义
  由调用方按本函数口径消解）。
- 返回原文文本：不做 YAML 解析/重排，newline='' 保留 CRLF/LF 原样，空文件
  合法（content 为空串）。编码固定 UTF-8。
- 非法场景名（空/首尾空白/路径分隔/点号/#?/NUL）→ValueError；名字合法但两个
  后缀都不存在→FileNotFoundError（消息点名已查后缀）；读取/解码失败原样
  透传 OSError/UnicodeDecodeError（调用方按 500 如实上报）。
"""
from __future__ import annotations

import os

__all__ = ["read_scenario"]

#: 场景文件后缀，按优先级排列（与 serve_console 列表扫描的 *.yaml|*.yml 同口径）。
_SCENARIO_SUFFIXES = (".yaml", ".yml")

#: 场景名禁含字符（路径分隔/点号[穿越与双后缀]/#?[URL 片段与查询分界符——落卡
#: 链接与控制台路由按 URL 寻址，含这两字符「看得见点不动」，B64 修订轮收窄]/NUL）
#: ——与 POST/PUT 消毒同口径。
_FORBIDDEN_NAME_CHARS = ("/", "\\", ".", "#", "?", "\x00")


def _validate_name(name: object) -> str:
    """场景名消毒（纯 stem）：非法→ValueError 点名原因。"""
    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            f"场景名必须为非空 str（纯文件名 stem，读取 <name>.yaml|<name>.yml），"
            f"实际: {name!r}"
        )
    if name != name.strip():
        raise ValueError(f"场景名不得含首尾空白: {name!r}")
    if any(ch in name for ch in _FORBIDDEN_NAME_CHARS) or name in {".", ".."}:
        raise ValueError(
            f"非法场景名 {name!r}（仅允许不含 '/'、'\\\\'、'.'、'#'、'?'、NUL 的文件名 stem）"
        )
    return name


def read_scenario(scenario_dir, name):
    """读取场景原始 YAML 文本（.yaml/.yml 与列表口径一致）。

    Args:
        scenario_dir: 场景目录（str 或 os.PathLike）。
        name: 场景名（纯文件名 stem，不含扩展名）。

    Returns:
        {'name': 场景名, 'content': 原文文本}——content 与落盘字节逐字一致
        （UTF-8 解码、不翻译换行、不解析 YAML；空文件→''）。

    Raises:
        ValueError: scenario_dir 非法/场景名非法。
        FileNotFoundError: <name>.yaml 与 <name>.yml 均不存在（消息点名已查
            后缀，供路由翻 404）。
        OSError: 文件存在但不可读（权限/目录竞态等）原样透传。
        UnicodeDecodeError: 文件不是合法 UTF-8（损坏文件如实暴露，不静默替换）。
    """
    if not isinstance(scenario_dir, (str, os.PathLike)) or not str(scenario_dir):
        raise ValueError(
            f"scenario_dir 必须为非空 str|PathLike，实际: {scenario_dir!r}"
        )
    name = _validate_name(name)
    base_dir = os.fspath(scenario_dir)

    candidates = [os.path.join(base_dir, name + suffix) for suffix in _SCENARIO_SUFFIXES]
    path = next((p for p in candidates if os.path.isfile(p)), None)
    if path is None:
        raise FileNotFoundError(
            f"场景文件不存在: {name}（已查 {' / '.join(candidates)}）"
        )

    # newline='' 关闭通用换行翻译——返回的是文件原文而非规范换行文本。
    with open(path, "r", encoding="utf-8", newline="") as fh:
        content = fh.read()
    return {"name": name, "content": content}
