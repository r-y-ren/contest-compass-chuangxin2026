"""报告数字溯源校验（R105-B″：失效节整节重生成逐字比对 + 普通回查）。

校验链：

1. **失效电平对比节（整节重生成比对）**：从 ``events.jsonl`` 取
   ``type=failure_level`` 事件重建条目（去掉 ``type`` 键），用与 build_report
   完全相同的共享渲染器 :func:`failure_section_body` 生成**期望节正文**；再取
   报告中 ``## 失效电平对比`` 标题到下一 ``## `` 之前的正文，逐行逐字比对
   （仅容忍行尾空白）。一致 → 节内数字计 traced；不一致 → 对差异行点名
   （行号+该行数字），``passed=False``——不解析报告数值、不依赖任何清单，
   报告与 events 任何一侧被改都会在逐字比对中暴露。整节被删/标题被改 →
   缺失节，``passed=False``（events 文件本身缺失时无法重算 → ``unverifiable``）。

   **结构防伪**（R105 复审 C-1~C-4）：节锚只认**顶层真实标题**——忽略
   fenced/缩进代码块与 HTML 注释内的行（防止把真节藏进代码块、可见处放伪造
   表）；标题前先做 NFKC + 去除 Unicode Cf（零宽/双向控制）再判定，任何
   「看起来像失效节标题但非唯一定义形」的行（``###``/后缀修订/零宽字符/
   blockquote 标题）→ 结构性 mismatch；失效节外出现失效表表头或
   ``> 结论：…失效电平中位数…`` → 同样 mismatch。行边界只按 ``\n`` 切
   （U+2028/U+2029/NEL 等不得充当校验行界——与 Markdown 渲染口径不一致）。
   新增六列（R177 后半，B103）：run 是真串口形态（kpi.csv 有真串口行——与
   build_report 同一个判别）时，重生成期望节带上 judge_cells_from_events 的格
   （可判帧数/帧数、发包数、丢包数、判据窗 PER、置信区间、是否可比；没有可比的
   判据窗时节末多一行无可比档注），表头与每格同受逐字比对保护。

1b. **实测链路质量对照节（整节重生成比对，R177 后半——B102 移交项①）**：run 的
   kpi.csv 有真串口行时，用报告侧同一助手 build_report._measured_section 由 run
   数据（kpi.csv／events.jsonl／scenario.yaml／result.json 的协议结果）重生成期望
   节，与报告中 ``## 实测链路质量对照（…）`` 标题到下一 ``## `` 之前的正文逐行
   逐字比对；不一致/缺节/重复节/标题伪装 → 差异记录并点名行号，``passed=False``；
   该节的数字不回流普通回查。sim-only 报告（无真串口行）没有这一节、不做这项
   比对。

2. **普通回查（含 EMC 段）**：失效节外、非精确静态整句的所有数字，一律在
   数据文件原文（kpi.csv/events.jsonl/monitor.csv/result.json，存在才读）中按
   数字词界找同值字符串——候选串集为等值形态 ``{str(v), 整数形态, 科学计数
   双形}``（不含舍入形态）→命中计 traced，未命中写 mismatch；非有限数值显式
   转 mismatch，不崩溃。EMC 模拟读数**不再整段豁免**：溯源已后置到
   result.json 落盘之后，读数按其数据文件照常回查——消除「把任意节改名为
   ``## EMC …`` 即可跳过校验」的标题绕过（复审 C-01）。

固定整句口径声明走 :data:`_STATIC_FOOTNOTE_LINES` **逐字相等**白名单，
数字计 contextual；无通配/前缀/动态上下文/任意后缀。校验须在 result.json
落盘之后运行（run_demo 在 manage_run 收尾后调用）——修复「校验先于
result.json 落盘」的假红根源。

报告文件/运行目录不存在 → ValueError。输出六键不变：n_numbers/n_traced/
n_contextual/mismatches/passed/status。
"""
from __future__ import annotations

import json
import math
import os
import re

from src.build_report.build_report import (
    _MEASURED_SECTION_TITLE,
    _has_real_serial_rows,
    _measured_section,
    _read_events,
    _read_kpi_rows,
)
from src.shared.judge_cells_from_events import judge_cells_from_events
from src.shared.render_failure_section import (
    FAILURE_SECTION_TITLE,
    _judge_cell_for_step,
    failure_section_body,
)
from src.verify_report_traceability.extract_report_numbers import (
    CONTEXT_MAX_CHARS,
    contains_thousands_number,
    extract_report_numbers,
    normalize_number_text,
    normalize_visible_text,
)

__all__ = ["verify_report_traceability"]

#: 回查数据文件（存在才读；缺失文件不阻断——可回查面如实缩小）。
_DATA_FILES = ("kpi.csv", "events.jsonl", "monitor.csv", "result.json")

#: 静态脚注/口径声明**固定整句精确白名单**：逐句登记
#: :func:`make_disclaimer_block` 的固定声明（`"report"`/`"emc"` 两场景）。
#: 判定只接受 ``line.strip() == 固定整句``——无通配、无动态上下文、无任意后缀。
_STATIC_FOOTNOTE_LINES: tuple[str, ...] = (
    "> 报告全局口径：测量环境为屏蔽盒环境，全部结论仅在该环境内成立。",
    "> 受试对象仅限自建链路（自研发射/接收/馈线组合），不外推至其他受试设备。",
    "> 定位为 GB 42590 方法学预研：全文结论为方法学预研性质，非标准符合性测试。",
    "> 非 CISPR 意义上的测量：数据不可用于认证或符合性声明。",
    "> 数字纪律：报告关键数字均可回溯至原始数据文件，不做无出处修饰。",
    "> 报告中模拟部分均已标注",
    "> EMC 摸底段口径：全部读数由模拟后端产生（simulated 读数），非 CISPR 16-1-1 测量接收机实测值。",
    "> 限值线比对结论仅用于演示余量计算方法，不构成符合性判定。",
    "> 本测试为模拟演示，全部读数带 simulated 标记",
)

#: 数据原文数字 token 扫描（普通回查的词界口径与 :func:`_token_in_blob` 对齐）。
_BLOB_NUMBER_RE = re.compile(r"[-−+]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")

#: create_run_workspace 预置的占位报告行：报告未生成（运行在收尾前失败）——
#: 不是可校验的报告，判 unverifiable（不诬告为篡改）。
_PLACEHOLDER_REPORT_LINE = "> 占位：正文由 build_report 在收尾阶段生成。"

#: 数字 token 前缀禁用字符（数字/点/正负号）。
_PRECEDING_BLOCK = frozenset("0123456789.-−+")

#: 数字 token 后缀禁用字符（数字/点/指数标记）。
_FOLLOWING_BLOCK = frozenset("0123456789.eE")


def _as_path_str(value: object, name: str) -> str:
    """路径规整：os.PathLike → str；非 str/PathLike → ValueError（消息附类型）。"""
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str):
        raise ValueError(
            f"{name} 必须为 str/os.PathLike 路径，实际 {type(value).__name__}: {value!r}"
        )
    return value


def _sci_forms(value: float) -> list[str]:
    """科学计数等值双形：mantissa 剥尾零 + 指数剥 '+' 与前导零（e/E × 紧凑/带号）。

    由 ``f"{value:e}"``（如 ``2.400000e+09``）生成 ``'2.4e9'/'2.4E9'/'2.4e+09'/
    '2.4E+09'``——数据文件写紧凑形（2.4e9）或 repr 形（2.4E+09）均按等值命中。

    Raises:
        ValueError: 非有限值（inf/-inf/nan）无科学计数等值形态——显式拒绝，
            不落入 ``split('e')`` 解包崩溃；调用方转 mismatch。
    """
    if not math.isfinite(value):
        raise ValueError(f"非有限数值无科学计数等值形态: {value!r}")
    # 17 位有效数字（float 精确往返）——默认 `.6e` 会把 2400000001 舍入成
    # 2.4e9，导致不等值假绿（S-02）。
    mantissa, raw_exp = f"{value:.17e}".split("e")
    mantissa = mantissa.rstrip("0").rstrip(".") or "0"
    exp_int = str(int(raw_exp))  # '+09'/'-05' → '9'/'-5'（剥 + 与前导零）
    forms = [
        f"{mantissa}e{exp_int}",
        f"{mantissa}E{exp_int}",
        f"{mantissa}e{raw_exp}",
        f"{mantissa}E{raw_exp}",
    ]
    return forms


def _candidate_strings(value: float) -> list[str]:
    """同值候选串集（等值形态，非舍入形态）：str(v)、整数形态、科学计数双形。

    去重保序。**不含 .1f/.2f/.3f 舍入变体**——舍入候选会把报告 0.2 误认成数据
    0.25；整数形态覆盖 5.0 ↔ 5；科学计数双形覆盖 2.4e9 ↔ 2.4E+09。
    非有限值经 :func:`_sci_forms` 显式 ValueError（调用方转 mismatch，不崩溃）。
    """
    candidates = [str(value)]
    if value.is_integer():
        candidates.append(str(int(value)))
    if value > 0:
        # 数据原文可能带显式正号（"+7.0"）而报告按无符号写（"7.0"）——等值。
        candidates.append(f"+{value}")
        if value.is_integer():
            candidates.append(f"+{int(value)}")
    candidates.extend(_sci_forms(value))
    seen: set[str] = set()
    ordered: list[str] = []
    for token in candidates:
        if token and token not in seen:
            seen.add(token)
            ordered.append(token)
    return ordered


def _tokens_in_text(text: str) -> "tuple[frozenset[str], frozenset[float]]":
    """单段文本 → (数字 token 串集合, 有限数值集合)。

    数值集合用于等值比较（`7.00` ↔ `7.0`、`2.4e9` ↔ `2400000000`），字符串
    集合用于原文同值形态；两者都按词界口径过滤。
    """
    tokens: set[str] = set()
    values: set[float] = set()
    length = len(text)
    for match in _BLOB_NUMBER_RE.finditer(text):
        start, end = match.span()
        if start > 0 and text[start - 1] in _PRECEDING_BLOCK:
            continue
        if end < length and text[end] in _FOLLOWING_BLOCK:
            continue
        token = match.group()
        tokens.add(token)
        try:
            number = float(token)
        except ValueError:
            continue
        if math.isfinite(number):
            values.add(number)
    return frozenset(tokens), frozenset(values)


def _numeric_form_normalize(text: str) -> str:
    """纯数字形态归一（数据侧与报告侧对称的最小集）：减号同形 + 符号空格合并。

    不剥 HTML/Markdown 记号、不去千分位（T-03）；仅对 `− 6.0`/`－6.0` 等
    写法与报告侧抽取保持同一 token 形态（四轮收口普查发现的唯一假红：
    数据写 `max - 6.0`、报告渲染 `max − 6.0 dB`）。
    """
    from src.verify_report_traceability.extract_report_numbers import (
        _MINUS_TRANSLATION,
        _SIGN_SPACE_RE,
    )

    return _SIGN_SPACE_RE.sub("-", text.translate(_MINUS_TRANSLATION))


def _number_tokens(
    blob: str,
) -> "tuple[frozenset[str], frozenset[float]]":
    """数据原文 → (数字 token 串, 有限数值) 集合（最小数字形态归一）。

    数据文件由流水线以规范 repr 写出；扫描前仅做减号同形/符号空格合并
    （与报告侧抽取对称），不剥 HTML/Markdown 记号、不去千分位（T-03）。
    普通回查仍按数字词界：``[-−+]?数字[.数字][eE指数]``，前缀为数字/点/
    正负号或后缀为数字/点/指数标记的命中丢弃。
    """
    return _tokens_in_text(_numeric_form_normalize(blob))


def _report_has_raw_html(lines: list[str]) -> bool:
    """报告正文是否含原始 HTML 标记（代码围栏外）。

    渲染语义跨查看器不一致（隐藏/折叠/原始文本），生成器 build_report 也从不
    产出原始 HTML——一旦出现即判 unverifiable（不猜测可见性；终局 C4-4/T-01）。
    """
    fence = None
    for raw in lines:
        stripped = raw.strip()
        if fence is not None:
            marker = _fence_marker(raw)
            if marker is not None and not marker[1].strip():
                fence = None
            continue
        marker = _fence_marker(raw)
        if marker is not None:
            fence = marker[0][0]
            continue
        if re.search(r"<[A-Za-z/!]", raw):
            return True
    return False


def _is_static_footnote_line(line: str) -> bool:
    """静态脚注/口径声明行判定：**固定整句精确相等**（无通配/前缀/后缀）。"""
    return line.strip() in _STATIC_FOOTNOTE_LINES


def _read_data_text(path: str) -> str:
    """数据文件读回（utf-8 原文——数字纪律：回查按文件原文同值字符串）。"""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return ""


def _read_text_or_none(path: str) -> "str | None":
    """读文本；不存在/不可读/非法 UTF-8 → None（与「空文件」区分——N-07）。"""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return None


def _strip_traceability(value):
    """递归剔除任意层级名为 ``traceability`` 的键（SELF-1 / I3-04）。"""
    if isinstance(value, dict):
        return {
            key: _strip_traceability(item)
            for key, item in value.items()
            if key != "traceability"
        }
    if isinstance(value, list):
        return [_strip_traceability(item) for item in value]
    return value


def _result_json_blob(path: str) -> str:
    """result.json 回查文本：递归剔除 traceability（防失败结论自证——SELF-1）。

    校验失败时 run_demo 会把 mismatches 值写回 result.json；若不剔除，下一次
    重验会把失败值当成数据 token，失败→通过（非幂等）。非 dict/嵌套结构同样
    递归剔除；其余键原样保留。
    """
    text = _read_data_text(path)
    try:
        payload = json.loads(text)
    except ValueError:
        return text
    return json.dumps(_strip_traceability(payload), ensure_ascii=False)


def _parse_jsonl_events(text: str) -> "tuple[list[dict], bool]":
    """JSONL 事件原文 → ``(list[dict], had_bad_line)``。

    只按 ``\\n`` 切行——JSON 字符串里的 U+2028/U+2029/NEL 不是行界，用
    ``str.splitlines()`` 会把一条事件劈成两半（R105 复审 F07）。非空行无法
    解析/非 dict → ``had_bad_line=True``（调用方 fail-closed，见 S-03/I3-02）。
    """
    events: list[dict] = []
    had_bad_line = False
    for raw in text.split("\n"):
        raw = raw.strip().lstrip("\ufeff")
        if not raw:
            continue
        try:
            item = json.loads(raw)
        except ValueError:
            had_bad_line = True
            continue
        if isinstance(item, dict):
            events.append(item)
        else:
            had_bad_line = True
    return events, had_bad_line


def _failure_entries_from_events(
    events: list[dict], *, cells: "list | None" = None
) -> list[dict]:
    """events → 失效对比条目（``type=failure_level`` 去掉 type 键，其余原样）。

    与 build_report 消费的 ``result['failure_levels']`` 同形（同一批
    record_failure_level 条目由协议同时写入两处）——期望节因此可与报告节逐字
    比对，而非只比数字。

    cells（judge_cells_from_events 的 ``["cells"]``，R177 后半——B103）给了时给
    每条目附一键 ``judge_cell``＝该条目档序号的同号格（经 shared
    render_failure_section._judge_cell_for_step——与渲染器同一份对应逻辑；
    没有则 None）。缺省 None 不附键，条目形状与此前相同。
    """
    entries = [
        {key: value for key, value in item.items() if key != "type"}
        for item in events
        if item.get("type") == "failure_level"
    ]
    if cells is not None:
        for entry in entries:
            entry["judge_cell"] = _judge_cell_for_step(entry.get("step"), cells)
    return entries


def _has_non_finite_failure_level(entries: list[dict]) -> bool:
    """失效电平/频点含 NaN/±inf → 无法验证数值真值（fail-closed）。"""
    for entry in entries:
        for key in ("failure_level_db", "freq_mhz"):
            value = entry.get(key)
            if isinstance(value, float) and not math.isfinite(value):
                return True
    return False


#: 期望节渲染文本中的非有限值 token——必须紧跟单位（防 style 名恰为 inf/nan
#: 造成假红；R105 复审 N-10）。
_NON_FINITE_TOKEN_RE = re.compile(
    r"(?<![\w.-])(?:nan|inf|-inf|infinity)\s*(?:dBm|dBµV|dBuV|dB|MHz|GHz|Hz)",
    re.IGNORECASE,
)

#: 失效节伪装标题/节外表结构的识别锚（R105 复审 C-1~C-3 / N-03 / S-01）。
_FAILURE_PHRASE = "失效电平对比"
_FAILURE_LEVEL_MARKERS = (
    "失效电平",
    "失效電平",
    "失効电平",
    "失効電平",
    "失効",
)
_FAILURE_COUNT_MARKERS = (
    "有效条目",
    "有效條目",
    "有効条目",
    "有効條目",
    "有効件数",
    "有效件数",
    "有效条数",
    "有効条数",
    "有效條數",
    "有効條數",
    "有效数",
    "有效數",
    "条目数",
    "條目數",
    "件数",
    "件數",
)
_CONCLUSION_MARKERS = (
    "失效电平",
    "失效電平",
    "最薄弱样式",
    "最薄弱樣式",
    "最薄弱频点",
    "最薄弱頻點",
)

#: HTML 块起始标签（CommonMark 块级 HTML：内容不是 Markdown 标题）。
_HTML_BLOCK_TAGS = (
    "address|article|aside|audio|base|basefont|blockquote|body|canvas|caption|"
    "center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|"
    "figure|footer|form|frame|frameset|h1|h2|h3|h4|h5|h6|head|header|hr|html|"
    "iframe|legend|li|link|main|map|marquee|math|menu|menuitem|nav|noframes|"
    "noscript|object|ol|optgroup|option|p|param|picture|pre|script|section|"
    "slot|source|span|style|summary|svg|table|tbody|td|template|textarea|tfoot|"
    "th|thead|title|tr|track|ul|video"
)
_HTML_BLOCK_RE = re.compile(
    rf"^<(?P<tag>{_HTML_BLOCK_TAGS})\b", re.IGNORECASE
)
_RAW_HTML_RE = re.compile(r"^<(script|pre|style|textarea)\b", re.IGNORECASE)
_INLINE_RAW_HTML_RE = re.compile(
    r"<(script|pre|style|textarea)\b", re.IGNORECASE
)
#: 行内出现的任意 HTML 容器标签（`前置文本 <template>` 等）——同样隐藏后续内容。
_INLINE_CONTAINER_RE = re.compile(
    rf"<(?P<tag>{_HTML_BLOCK_TAGS})\b", re.IGNORECASE
)
#: 按出现顺序匹配开/闭容器标签（属性值内的 '>' 由引号分支吃掉）。
_TAG_TOKEN_RE = re.compile(
    rf"<(?P<close>/)?(?P<tag>{_HTML_BLOCK_TAGS})\b"
    rf"(?:[^>\"']|\"[^\"]*\"|'[^']*')*>",
    re.IGNORECASE,
)
#: 任意独占一行的完整开放标签（CommonMark HTML block type 7：`<span hidden>` 等）——
#: 其内容不是 Markdown 标题。
_ANY_HTML_TAG_RE = re.compile(
    r"^<(?P<tag>[A-Za-z][A-Za-z0-9-]*)[^>]*>\s*$"
)
#: 空元素（无闭合标签）——不按容器处理。
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


def _has_non_finite_expected(expected: list[str]) -> bool:
    """期望节文本含 nan/inf（含极端值 median 溢出）→ 不可验证。"""
    return any(_NON_FINITE_TOKEN_RE.search(line) for line in expected)


def _fence_marker(line: str):
    """fence 行 → ``(marker, rest)``：最多 3 前导空格 + 3+ 反引号/波浪线。

    反引号 fence 的 info string 不得含反引号（CommonMark）；否则不是 fence。
    """
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > 3:
        return None
    match = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
    if match is None:
        return None
    marker, rest = match.group(1), match.group(2)
    if marker[0] == "`" and "`" in rest:
        return None
    return marker, rest


def _process_html_tags(stack: list[str], line: str) -> list[str]:
    """按出现顺序处理一行内的开/闭容器标签（弹栈下限 0，闭合不抵消后置开标签）。

    浏览器语义：前导多余 `</div>` 被忽略，其后的 `<div hidden>` 仍会打开容器；
    净计数（opens-closes）会把两者抵消而误判可见（终局抽检 U1–U4）。
    """
    for match in _TAG_TOKEN_RE.finditer(line):
        tag = match.group("tag").lower()
        if tag in _VOID_TAGS:
            continue
        token = match.group(0)
        if match.group("close"):
            for pos in range(len(stack) - 1, -1, -1):
                if stack[pos] == tag:
                    del stack[pos]
                    break
        elif not token.rstrip().endswith("/>"):
            stack.append(tag)
    return stack


def _ignored_line_flags(lines: list[str]) -> list[bool]:
    """Markdown 代码/HTML 注释/HTML 块行标记（内容不是可见标题）。

    这些行里的 ``## 失效电平对比`` 不是可见标题（浏览器渲染为代码/注释/原始
    HTML 文本或隐藏元素）——不得充当节锚（R105 复审 C-2/N-02/N-08）：

    - fenced 代码块：开启=≤3 空格 + 3+ 同字符；闭合=同字符且长度 ≥ 开启、
      闭合行只允许空白（```not-a-close`` 不闭合）；
    - HTML 注释：``<!--`` 到 ``-->``（可跨行）；
    - HTML 容器：``<script>/<pre>/<style>/<textarea>`` 与块级/任意开放标签
      （含行内脚本标签）——**持续到对应闭合标签或 EOF**（空行不结束容器：
      未闭合的 `<div hidden>` 仍会隐藏后续内容，S-04/C3-02）；
    - 4 空格/制表缩进代码行。
    """
    flags = [False] * len(lines)
    fence: "tuple[str, int] | None" = None
    in_comment = False
    html_stack: "list[str] | None" = None
    for idx, raw in enumerate(lines):
        stripped = raw.strip()
        html_line = stripped.lstrip(">").strip()
        if in_comment:
            flags[idx] = True
            if "-->" in stripped:
                in_comment = False
            continue
        if fence is not None:
            flags[idx] = True
            marker = _fence_marker(raw)
            if marker is not None:
                token, rest = marker
                if (
                    token[0] == fence[0]
                    and len(token) >= fence[1]
                    and not rest.strip()
                ):
                    fence = None
            continue
        if html_stack is not None:
            flags[idx] = True
            html_stack = _process_html_tags(html_stack, stripped)
            if not html_stack:
                html_stack = None
            continue
        if stripped.startswith("<!--"):
            flags[idx] = True
            if "-->" not in stripped:
                in_comment = True
            continue
        marker = _fence_marker(raw)
        if marker is not None:
            flags[idx] = True
            token, _rest = marker
            fence = (token[0], len(token))
            continue
        raw_match = _RAW_HTML_RE.match(html_line)
        if raw_match is not None:
            stack = _process_html_tags([], stripped)
            if stack:
                flags[idx] = True
                html_stack = stack
            continue
        inline_raw = _INLINE_RAW_HTML_RE.search(html_line)
        if inline_raw is not None:
            stack = _process_html_tags([], stripped)
            if stack:
                flags[idx] = True
                html_stack = stack
            continue
        inline_container = _INLINE_CONTAINER_RE.search(html_line)
        if inline_container is not None:
            tag = inline_container.group("tag").lower()
            if tag in _VOID_TAGS or html_line.endswith("/>"):
                continue
            stack = _process_html_tags([], stripped)
            if stack:
                flags[idx] = True
                html_stack = stack
            continue
        block_match = _HTML_BLOCK_RE.match(html_line)
        any_match = _ANY_HTML_TAG_RE.match(html_line)
        if block_match is not None or any_match is not None:
            tag = (
                block_match.group("tag").lower()
                if block_match is not None
                else any_match.group("tag").lower()
            )
            if tag in _VOID_TAGS or html_line.endswith("/>"):
                continue
            stack = _process_html_tags([], stripped)
            if stack:
                flags[idx] = True
                html_stack = stack
            continue
        if raw.startswith("    ") or raw.startswith("\t"):
            flags[idx] = True
    return flags


def _visible_heading_text(line: str) -> str:
    """标题可见形态：实体解码+去标签+NFKC+去 Cf/Mn/Me/不可见符+去 blockquote。"""
    return normalize_visible_text(line).strip().lstrip(">").strip()


def _failure_heading_lines(
    lines: list[str], ignored: list[bool]
) -> "tuple[list[int], list[int]]":
    """返回（唯一定义形标题行号, 伪装标题行号）。

    定义形 = 行文 rstrip 后逐字等于 ``## 失效电平对比``（构建器唯一产出形；
    不允许前导缩进）；规范化后：
    - 以 ``#`` 开头的标题含「失效/电平/对比」（含繁体/全角/实体/零宽变体）但
      非定义形 → 伪装标题；
    - 非标题行（Setext 标题/裸文本）含完整短语或「失效…对比」→ 伪装标题
      （引用行 `> ` 与表格行排除——缺失注/结论正文不在此列）。
    """
    canonical: list[int] = []
    suspicious: list[int] = []
    for idx, line in enumerate(lines):
        if ignored[idx]:
            continue
        if line.rstrip(" \t") == FAILURE_SECTION_TITLE:
            canonical.append(idx)
            continue
        text = _visible_heading_text(line)
        if text.startswith("#"):
            if (
                "失效电平" in text
                or "失效電平" in text
                or "失効电平" in text
                or "失効電平" in text
                or "电平对比" in text
                or "電平對比" in text
                or "電平対比" in text
            ):
                suspicious.append(idx)
            continue
        if line[:1] in (">", "|", "-", "*", "#", " ", "\t"):
            continue
        # 非标题行只在「短行」时按 Setext/裸标题判定——长句（如固定缺失注
        # 「无失效数据：…跳过失效电平对比段…」）是正文，不判伪装。
        if len(text) <= 24 and (
            "失效电平" in text
            or "失效電平" in text
            or "失効电平" in text
            or "失効電平" in text
            or "电平对比" in text
            or "電平對比" in text
            or "電平対比" in text
        ):
            suspicious.append(idx)
    return canonical, suspicious


def _has_style_marker(text: str) -> bool:
    """文本含表头「样式」（简繁）。"""
    return "样式" in text or "樣式" in text


def _has_median_marker(text: str) -> bool:
    """文本含「中位数」（简繁）。"""
    return "中位数" in text or "中位數" in text


def _has_level_marker(text: str) -> bool:
    """文本含失效电平标签（简体/繁体/日文变体）。"""
    return any(marker in text for marker in _FAILURE_LEVEL_MARKERS)


def _has_count_marker(text: str) -> bool:
    """文本含有效条目计数标签（简体/繁体/日文变体）。"""
    return any(marker in text for marker in _FAILURE_COUNT_MARKERS)


def _failure_structure_anomalies(
    lines: list[str], ignored: list[bool], section: "tuple[int, int] | None"
) -> list[int]:
    """失效节外的失效表表头/结论行（伪造表或搬移节的结构性证据）。

    表头判定先做可见形态归一（NFKC/去 Cf/HTML 实体/去 ``>``、``|`` 前缀），
    因此 plain Markdown 表、``>|``、全角括号、拆行标记都能识别；结论行按
    ``结论`` + 失效聚合标签识别。
    """
    anomalies: list[int] = []
    outside: list[tuple[int, str]] = []
    for idx, line in enumerate(lines):
        if ignored[idx]:
            continue
        if section is not None and section[0] <= idx < section[1]:
            continue
        text = _visible_heading_text(line).lstrip(">").strip()
        compact = text.replace(" ", "")
        if compact.startswith("|"):
            compact = compact.lstrip("|")
        outside.append((idx, compact))
        if _has_level_marker(compact) and _has_count_marker(compact):
            anomalies.append(idx)
        elif text.startswith(("结论", "結論")) and any(
            marker in text for marker in _CONCLUSION_MARKERS
        ):
            anomalies.append(idx)

    # 全节外文本兜底：样式 + 中位数 + 条目数三家族同时出现（任意行距）——
    # 覆盖同义表头与超长拆行（C4-5/I4-2/T-04）。
    joined_all = "".join(text for _, text in outside)
    if _has_style_marker(joined_all) and _has_median_marker(joined_all):
        anchor = next(
            (
                idx
                for idx, text in outside
                if _has_style_marker(text)
                or _has_median_marker(text)
                or _has_count_marker(text)
            ),
            outside[0][0] if outside else 1,
        )
        anomalies.append(anchor)

    # 拆行表头：标记分处相邻 2–3 行（N-03c/S-01）——窗口拼接后同时命中
    # level/count 且至少一行带表格/引用前缀，即判结构异常。
    for width in (2, 3, 4):
        for pos in range(len(outside) - width + 1):
            window = outside[pos : pos + width]
            if window[-1][0] - window[0][0] > width + 1:
                continue
            joined = "".join(text for _, text in window)
            if not (_has_level_marker(joined) and _has_count_marker(joined)):
                continue
            if any(
                text.startswith(("|", ">", "样式", "樣式", "有效", "有効"))
                for _, text in window
            ):
                anomalies.append(window[-1][0])
    return sorted(set(anomalies))


def _is_top_section_heading(line: str) -> bool:
    """顶层 ``##`` 标题（允许 ≤3 前导空格；``###`` 不算——CommonMark 层级）。"""
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > 3:
        return False
    return stripped.startswith("##") and not stripped.startswith("###")


def _failure_section_bounds(
    lines: list[str], ignored: list[bool]
) -> "tuple[int, int, int] | None":
    """唯一定义形失效节：``(title_idx, body_start_idx, body_end_idx)``（半开）。

    标题必须唯一且是顶层真实标题（代码/注释/缩进内的不算）；正文止于下一条
    顶层 ``##`` 标题或文末。多标题/零标题的处置由调用方按结构异常报告。
    """
    canonical, _ = _failure_heading_lines(lines, ignored)
    if len(canonical) != 1:
        return None
    title_idx = canonical[0]
    body_end = len(lines)
    for idx in range(title_idx + 1, len(lines)):
        if ignored[idx]:
            continue
        if _is_top_section_heading(lines[idx]):
            body_end = idx
            break
    return title_idx, title_idx + 1, body_end


def _section_items(lines: list[str], bounds) -> list[tuple[int, str]]:
    """节正文 → ``[(1-based 行号, 行文 rstrip)]``：去标题后空行与尾部空行。"""
    _, body_start, body_end = bounds
    items = [
        (body_start + 1 + offset, line.rstrip())
        for offset, line in enumerate(lines[body_start:body_end])
    ]
    if items and not items[0][1].strip():
        items = items[1:]
    while items and not items[-1][1].strip():
        items.pop()
    return items


def _mismatch_record(value, unit: str, line_no: int, context: str) -> dict:
    """差异记录（六键输出中的 mismatches 元素同形）。"""
    return {
        "value": value,
        "unit": unit,
        "line_no": line_no,
        "context": context[:CONTEXT_MAX_CHARS],
    }


def _compare_section(
    items: list[tuple[int, str]],
    expected: list[str],
    entries_by_line: dict[int, list[dict]],
    fallback_line_no: int,
) -> "tuple[list[dict], list[int]]":
    """节正文逐字比对：返回 (差异记录, 逐字一致行号)。

    差异行有点名数字则逐数字记 mismatch；纯文字/结构差异（无数字）记一条
    value=None 记录——绝不静默。正文为空时定位行回落到节标题行（不是报告
    第一行，R105 复审 M-02）。
    """
    mismatches: list[dict] = []
    traced_lines: list[int] = []
    limit = max(len(items), len(expected))
    for index in range(limit):
        actual = items[index] if index < len(items) else None
        expected_text = expected[index] if index < len(expected) else None
        if actual is not None and expected_text is not None and actual[1] == expected_text:
            traced_lines.append(actual[0])
            continue
        line_no = (
            actual[0]
            if actual is not None
            else (items[-1][0] if items else fallback_line_no)
        )
        actual_text = actual[1] if actual is not None else ""
        line_entries = entries_by_line.get(line_no, ())
        if line_entries:
            for entry in line_entries:
                mismatches.append(
                    {
                        "value": entry["value"],
                        "unit": entry["unit"],
                        "line_no": line_no,
                        "context": entry["context"],
                    }
                )
        else:
            mismatches.append(
                _mismatch_record(
                    None,
                    "",
                    line_no,
                    f"失效节与 events 重生成不一致（期望 {expected_text!r}，实际 {actual_text!r}）",
                )
            )
    return mismatches, traced_lines


def _read_result_json(path: str) -> dict:
    """result.json 读回为 dict（协议结果的唯一落盘来源——报告侧写进报告的
    scenario_result 与它同源）。不存在／不可读／非法 UTF-8／不可解析／非 dict
    → ``{}``（按「没有协议结果」重生成，不抛）。"""
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _named_section_bounds(
    lines: list[str], ignored: list[bool], title: str
) -> "list[tuple[int, int]]":
    """以 ``title`` 为唯一定义形标题的节的全部出现：``[(标题行号, 正文结束行号)]``
    （半开；行号 0 起）。定义形＝行文 rstrip 后逐字等于标题（不允许前导缩进）；
    正文止于下一条顶层 ``##`` 标题或文末——代码/注释/缩进内的行不算标题。"""
    found: "list[tuple[int, int]]" = []
    for idx, line in enumerate(lines):
        if ignored[idx] or line.rstrip(" \t") != title:
            continue
        body_end = len(lines)
        for cursor in range(idx + 1, len(lines)):
            if ignored[cursor]:
                continue
            if _is_top_section_heading(lines[cursor]):
                body_end = cursor
                break
        found.append((idx, body_end))
    return found


def _measured_disguised_headings(
    lines: list[str], ignored: list[bool]
) -> list[int]:
    """可见标题行里像实测对照节标题但非唯一定义形的行号（``###`` 层级／后缀
    修订／零宽字符／引用块里的标题）——与失效节同款的结构防伪口径。"""
    suspicious: list[int] = []
    for idx, line in enumerate(lines):
        if ignored[idx] or line.rstrip(" \t") == _MEASURED_SECTION_TITLE:
            continue
        text = _visible_heading_text(line)
        if text.startswith("#") and "实测链路质量对照" in text:
            suspicious.append(idx)
    return suspicious


def _compare_measured_section(
    items: list[tuple[int, str]],
    expected: list[str],
    entries_by_line: dict[int, list[dict]],
    fallback_line_no: int,
) -> "tuple[list[dict], list[int]]":
    """实测对照节逐字比对（口径同 :func:`_compare_section`）：返回 (差异记录,
    逐字一致行号)。差异行有点名数字则逐数字记 mismatch；纯文字/结构差异（无
    数字）记一条 value=None 记录——绝不静默。"""
    mismatches: list[dict] = []
    traced_lines: list[int] = []
    limit = max(len(items), len(expected))
    for index in range(limit):
        actual = items[index] if index < len(items) else None
        expected_text = expected[index] if index < len(expected) else None
        if actual is not None and expected_text is not None and actual[1] == expected_text:
            traced_lines.append(actual[0])
            continue
        line_no = (
            actual[0]
            if actual is not None
            else (items[-1][0] if items else fallback_line_no)
        )
        actual_text = actual[1] if actual is not None else ""
        line_entries = entries_by_line.get(line_no, ())
        if line_entries:
            for entry in line_entries:
                mismatches.append(
                    {
                        "value": entry["value"],
                        "unit": entry["unit"],
                        "line_no": line_no,
                        "context": entry["context"],
                    }
                )
        else:
            mismatches.append(
                _mismatch_record(
                    None,
                    "",
                    line_no,
                    f"实测对照节与 run 数据重生成不一致（期望 {expected_text!r}，实际 {actual_text!r}）",
                )
            )
    return mismatches, traced_lines


def _verify_measured_section(
    lines: list[str],
    ignored: list[bool],
    entries_by_line: dict[int, list[dict]],
    expected_md: "str | None",
) -> "tuple[list[dict], set[int], list[int], bool]":
    """实测链路质量对照节的整节重生成比对（R177 后半——B102 移交项①）。

    ``expected_md`` 是报告侧同一助手（build_report._measured_section）由 run 数据
    重生成的节 Markdown（含标题行）；None＝重生成不了（判不可验证，不诬告）。
    报告里该节从标题行到下一条二级标题之前逐行逐字比对（仅容忍行尾空白）。
    返回 ``(差异记录, 该节行号集合——1 起、含标题与节内空行、其数字不回流普通
    回查, 逐字一致行号, 是否不可验证)``。标题伪装/变体、重复节、缺节、尾部
    空行数异常、任一行不一致 → 差异记录并点名行号。
    """
    mismatches: list[dict] = []
    for idx in _measured_disguised_headings(lines, ignored):
        mismatches.append(
            _mismatch_record(
                None,
                "",
                idx + 1,
                "实测对照节标题伪装/变体（规范化后像定义形但非唯一合法标题）",
            )
        )
    bounds = _named_section_bounds(lines, ignored, _MEASURED_SECTION_TITLE)
    if not bounds:
        mismatches.append(
            _mismatch_record(
                None,
                "",
                len(lines) or 1,
                "报告缺少实测链路质量对照节（run 有真串口 kpi 行，数据重生成期望该节）",
            )
        )
        return mismatches, set(), [], False
    for title_idx, _body_end in bounds[1:]:
        mismatches.append(
            _mismatch_record(
                None,
                "",
                title_idx + 1,
                "报告存在重复实测链路质量对照节（无法唯一判定哪一节为准）",
            )
        )
    title_idx, body_end = bounds[0]
    section_line_nos = set(range(title_idx + 1, body_end + 1))
    if expected_md is None:
        return mismatches, section_line_nos, [], True
    trailing_blanks = 0
    for raw_line in reversed(lines[title_idx + 1 : body_end]):
        if raw_line.strip():
            break
        trailing_blanks += 1
    if trailing_blanks > 1:
        mismatches.append(
            _mismatch_record(
                None,
                "",
                body_end,
                "实测对照节尾部空行数异常（构建器只留一个节间空行）",
            )
        )
    # 标题行＋正文（去标题后空行与尾部空行、逐行 rstrip）；期望节同口径归一。
    actual = [(title_idx + 1, lines[title_idx].rstrip())]
    actual.extend(_section_items(lines, (title_idx, title_idx + 1, body_end)))
    expected = expected_md.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    expected_body = expected[1:]
    if expected_body and not expected_body[0].strip():
        expected_body = expected_body[1:]
    while expected_body and not expected_body[-1].strip():
        expected_body.pop()
    expected = [expected[0].rstrip()] + [line.rstrip() for line in expected_body]
    section_mismatches, traced_lines = _compare_measured_section(
        actual, expected, entries_by_line, title_idx + 1
    )
    mismatches.extend(section_mismatches)
    return mismatches, section_line_nos, traced_lines, False


def _ordinary_hit(
    entry: dict, data_tokens: "tuple[frozenset[str], frozenset[float]]"
) -> bool:
    """普通回查：报告数字候选串命中数据 token，或数值严格相等（无舍入）。"""
    token_set, value_set = data_tokens
    if entry["value"] in value_set:
        return True
    try:
        candidates = _candidate_strings(entry["value"])
    except ValueError:
        return False
    return any(token in token_set for token in candidates)


def verify_report_traceability(report_path: str, run_dir: str) -> dict:
    """报告数字溯源校验（R105-B″）：失效节整节重生成逐字比对 + 普通回查。

    R177 后半（B103）：失效节重生成带 judge_window 格（真串口形态的 run）；实测
    链路质量对照节同样整节重生成逐字比对（同一助手、协议结果取 result.json）。

    Args:
        report_path: report.md 路径（不存在或不是普通文件 → ValueError）。
        run_dir: 运行目录（events.jsonl 是失效节重生成源；kpi.csv/events.jsonl/
            monitor.csv/result.json 为普通回查源；不存在或不是目录 →
            ValueError）。

    Returns:
        ``{'n_numbers': 抽取数字总数, 'n_traced': 失效节一致行/普通回查命中数,
        'n_contextual': 精确静态整句行上的数字数, 'mismatches':
        [{'value','unit','line_no','context'}, ...], 'passed': status='ok'
        且 mismatches 为空, 'status': 'ok'|'unverifiable'}``。

        失效节与 events 重生成不一致/缺失节/重复节/伪装标题/节外表结构 →
        mismatches 点名且 passed=False；events.jsonl 缺失（含报告写「无失效
        数据」的情形）或失效电平/频点含 NaN/±inf、median 溢出 →
        status='unverifiable'（无法重算/无法验值，不诬告也不放行）；占位报告
        （未生成正文）→ unverifiable。EMC 模拟读数不再整段豁免，按数据文件
        照常回查（消除标题改名绕过）。
    """
    report_path = _as_path_str(report_path, "report_path")
    run_dir = _as_path_str(run_dir, "run_dir")
    if not os.path.isfile(report_path):
        raise ValueError(f"报告文件不存在: {report_path!r}")
    if not os.path.isdir(run_dir):
        raise ValueError(f"运行目录不存在: {run_dir!r}")

    with open(report_path, encoding="utf-8") as handle:
        report_md = handle.read()
    # 只按 '\n' 切行：U+2028/U+2029/NEL 等不得充当校验行界（复审 C-4）。
    lines = report_md.split("\n")

    html_present = _report_has_raw_html(lines)
    entries = extract_report_numbers(report_md)
    entries_by_line: dict[int, list[dict]] = {}
    for entry in entries:
        entries_by_line.setdefault(entry["line_no"], []).append(entry)

    data_parts: list[str] = []
    for name in _DATA_FILES:
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        data_parts.append(
            _result_json_blob(path) if name == "result.json" else _read_data_text(path)
        )
    data_tokens = _number_tokens("\n".join(data_parts))

    events_path = os.path.join(run_dir, "events.jsonl")
    events_text = (
        _read_text_or_none(events_path) if os.path.isfile(events_path) else None
    )
    events_available = events_text is not None
    events: list[dict] = []
    events_corrupted = False
    if events_text is not None:
        events, events_corrupted = _parse_jsonl_events(events_text)

    # R177 后半（B103）：run 是真串口形态（kpi.csv 有真串口行——与报告侧
    # build_report 同一个判别、同一读回函数）才取 judge_cells_from_events 的格，
    # 失效节重生成期望节因此带不带新增六列与报告一致；sim-only 报告逐字不变。
    kpi_rows = _read_kpi_rows(os.path.join(run_dir, "kpi.csv"))
    real_serial = _has_real_serial_rows(kpi_rows)
    failure_cells = judge_cells_from_events(events)["cells"] if real_serial else None

    n_traced = 0
    n_contextual = 0
    mismatches: list[dict] = []
    unverifiable = events_corrupted or html_present

    ignored = _ignored_line_flags(lines)
    canonical, suspicious = _failure_heading_lines(lines, ignored)

    # 结构防伪：伪装/变体标题与重复定义形标题都不得静默（复审 C-1/C-1b）。
    for idx in suspicious:
        mismatches.append(
            _mismatch_record(
                None,
                "",
                idx + 1,
                "失效节标题伪装/变体（规范化后像定义形但非唯一合法标题）",
            )
        )
    for idx in canonical[1:]:
        mismatches.append(
            _mismatch_record(
                None,
                "",
                idx + 1,
                "报告存在重复失效电平对比节（无法唯一判定哪一节为准）",
            )
        )

    bounds = _failure_section_bounds(lines, ignored)
    skip_range: "tuple[int, int] | None" = None
    if bounds is not None:
        skip_range = (bounds[0], bounds[2])
    elif canonical:
        # 重复标题：仍按第一处划定跳过区（其数字不回流普通回查）。
        first_end = len(lines)
        for idx in range(canonical[0] + 1, len(lines)):
            if ignored[idx]:
                continue
            if _is_top_section_heading(lines[idx]):
                first_end = idx
                break
        skip_range = (canonical[0], first_end)

    for idx in _failure_structure_anomalies(lines, ignored, skip_range):
        mismatches.append(
            _mismatch_record(
                None,
                "",
                idx + 1,
                "失效节外出现失效表表头/结论行（结构可疑：伪造表或搬移节）",
            )
        )

    section_line_nos: set[int] = set()
    if bounds is not None:
        title_idx, _, body_end = bounds
        section_line_nos = set(range(title_idx + 1, body_end + 1))
        items = _section_items(lines, bounds)
        trailing_blanks = 0
        for raw_line in reversed(lines[title_idx + 1 : body_end]):
            if raw_line.strip():
                break
            trailing_blanks += 1
        if trailing_blanks > 1:
            mismatches.append(
                _mismatch_record(
                    None,
                    "",
                    body_end,
                    "失效节尾部空行数异常（构建器只留一个节间空行）",
                )
            )
        failure_entries = _failure_entries_from_events(events, cells=failure_cells)
        if not events_available:
            # 事件源缺失：无从重生成期望节——unverifiable（不把「无法验证」当通过）。
            unverifiable = True
        else:
            expected = None
            try:
                expected = [
                    line.rstrip()
                    for line in failure_section_body(failure_entries, failure_cells)
                ]
            except (ValueError, TypeError, OverflowError):
                # 条目形状不可渲染（如 style 为 dict）——不崩溃，判不可验证。
                unverifiable = True
            if expected is not None:
                if _has_non_finite_failure_level(
                    failure_entries
                ) or _has_non_finite_expected(expected):
                    # NaN/±inf/median 溢出不可验证（渲染成 nan/inf 也不算有出处）。
                    unverifiable = True
                else:
                    section_mismatches, traced_lines = _compare_section(
                        items, expected, entries_by_line, title_idx + 1
                    )
                    mismatches.extend(section_mismatches)
                    for line_no in traced_lines:
                        n_traced += len(entries_by_line.get(line_no, ()))
    else:
        if canonical and skip_range is not None:
            # 重复标题已记 mismatch；第一处正文不回流普通回查。
            section_line_nos = set(
                range(skip_range[0] + 1, skip_range[1] + 1)
            )
        elif any(
            line.strip() == _PLACEHOLDER_REPORT_LINE for line in lines
        ):
            # 报告未生成（create_run_workspace 占位）——无可校验正文。
            unverifiable = True
        elif events_available:
            mismatches.append(
                _mismatch_record(
                    None, "", len(lines) or 1, "报告缺少失效电平对比节（事件重生成期望该节）"
                )
            )
        else:
            unverifiable = True

    # 实测链路质量对照节（R177 后半——B102 移交项①）：run 是真串口形态才做——用
    # 报告侧同一助手（build_report._measured_section）由 run 数据重生成期望节（协议
    # 结果取 result.json 的 scenario_result，与报告侧写进报告的同源），整节逐字比对；
    # 该节的数字不回流普通回查。sim-only 报告没有这一节、不做这项比对（行为与
    # 此前相同）。
    measured_line_nos: set[int] = set()
    if real_serial:
        measured_expected: "str | None" = None
        try:
            measured_expected = _measured_section(
                run_dir,
                kpi_rows,
                _read_events(os.path.join(run_dir, "events.jsonl")),
                _read_result_json(os.path.join(run_dir, "result.json")),
            )
        except (ValueError, TypeError, OverflowError, OSError):
            unverifiable = True  # 重生成不了（数据文件读不了等）——不诬告也不放行
        (
            measured_mismatches,
            measured_line_nos,
            measured_traced,
            measured_unverifiable,
        ) = _verify_measured_section(
            lines, ignored, entries_by_line, measured_expected
        )
        mismatches.extend(measured_mismatches)
        unverifiable = unverifiable or measured_unverifiable
        for line_no in measured_traced:
            n_traced += len(entries_by_line.get(line_no, ()))

    for line_no, full_line in enumerate(lines, start=1):
        line_entries = entries_by_line.get(line_no, ())
        stripped_line = full_line.strip()

        # ① 失效节（含标题）整节由重生成比对处理，数字不回流普通回查。
        if line_no in section_line_nos:
            continue

        # ①b 实测对照节（含标题）同理——整节重生成比对负责，数字不回流普通回查。
        if line_no in measured_line_nos:
            continue

        # ② 固定整句精确相等 → 静态（固定句本身无数字；有数字变体不命中）。
        if _is_static_footnote_line(stripped_line):
            n_contextual += len(line_entries)
            continue

        # ②b 非有限读数文本（"nan dB"/"inf MHz"）无法验值——fail-closed。
        if _NON_FINITE_TOKEN_RE.search(stripped_line):
            unverifiable = True
            continue

        # ②c 数字乘式（3*4 dB）不是可回查读数——fail-closed（防 Markdown 记号
        # 被剥离后合并成不存在的数字，M7）。
        visible_ops = normalize_visible_text(stripped_line, strip_markup=False)
        if re.search(r"\d\s*(?:\\+[*×~]?|[*×~])\s*\d", visible_ops):
            unverifiable = True
            continue
        # 下划线分组只接受「3 位组」形态（2_400.0）；9_9_9_3 之类标量分隔不可信。
        if re.search(r"\d_\d", visible_ops) and not re.search(
            r"\d_\d{3}(?:\.\d+|\s*(?:dBm|dBµV|dBuV|dB|MHz|GHz|Hz)|$)",
            visible_ops,
        ):
            unverifiable = True
            continue

        # ③ 失效节外普通数字（含 EMC 段）：数据文件原文同值回查。
        for entry in line_entries:
            if not math.isfinite(entry["value"]):
                # 报告侧非有限数值（1e999 等）不可验值——unverifiable 而非 mismatch。
                unverifiable = True
                continue
            if _ordinary_hit(entry, data_tokens):
                n_traced += 1
            else:
                mismatches.append(
                    {
                        "value": entry["value"],
                        "unit": entry["unit"],
                        "line_no": line_no,
                        "context": entry["context"],
                    }
                )

    status = "unverifiable" if unverifiable else "ok"
    return {
        "n_numbers": len(entries),
        "n_traced": n_traced,
        "n_contextual": n_contextual,
        "mismatches": mismatches,
        "passed": status == "ok" and not mismatches,
        "status": status,
    }
