"""证据列三形态剥壳叶（R133）。

裸串（bash -c 后无引号，取后全段）/单引号整串（剥外壳引号、`'\''` 还原
为单引号——还原形=原命令，单层 shell 可执行）/双引号（引号内原文、
`\"` 归约），统一剥 `bash -c` 前缀；非 bash -c 文本原样返回。
"""

__all__ = ["_extract_evidence_command"]

_BASH_C_PREFIX = "bash -c"


def _extract_evidence_command(text: str) -> str:
    """证据列文本→可执行命令串（三形态识别+转义还原）。

    输入: 证据列文本（str）
    输出: 纯命令串（str）——顶层以 subprocess shell 口径执行本返回值
    错误: 引号不闭合→ValueError
    """
    src = text.strip()
    # 词边界：`bash -c` 后须空白或行尾——`bash -command`/`bash -cXYZ`
    # 等非 -c 调用不剥（对抗 I3）
    after = src[len(_BASH_C_PREFIX) :]
    if not (
        src.startswith(_BASH_C_PREFIX)
        and (len(src) == len(_BASH_C_PREFIX) or after[:1] in (" ", "\t"))
    ):
        # 非 bash -c 证据（如 `bash /path/x.sh` 或纯 pytest 命令）：原样返回
        return src
    rest = after.lstrip(" \t")
    if not rest:
        raise ValueError("bash -c 后为空")
    if rest.startswith("'"):
        # 单引号整串：还原为原命令串（剥两端外壳引号、`'\''` 转义还原为
        # 单引号）——还原形即 fn-step-done 当时执行的原命令（单层 shell
        # 可执行）；闭引号后的尾随文本（如「→ 宣称输出」）不属于命令。
        # 注：`'\''` 是外层 shell 的引号转义，单层执行前必须还原。
        parts: list[str] = []
        buf: list[str] = []
        i = 1  # rest[0] 是开引号
        closed = False
        while i < len(rest):
            if rest[i] == "'":
                if rest[i : i + 4] == "'\\''":
                    buf.append("'")
                    i += 4
                    continue
                parts.append("".join(buf))
                closed = True
                break
            buf.append(rest[i])
            i += 1
        if not closed:
            raise ValueError("单引号不闭合")
        return "".join(parts)
    if rest.startswith('"'):
        # 双引号：首个未转义闭引号截尾（与单引号对称——对抗 I4：rfind 会把
        # 尾随文本并入命令体）；转义判定按**前导反斜杠奇偶**（scoped 复审：
        # `\\"` 偶数反斜杠=字面反斜杠+真闭引号，单看前一字符会误报不闭合）；
        # 引号内 `\"` 归约为 `"`、$ 展开交执行层 shell
        i = 1
        while i < len(rest):
            if rest[i] == '"':
                j = i
                while j > 0 and rest[j - 1] == "\\":
                    j -= 1
                if (i - j) % 2 == 0:  # 前导反斜杠偶数=非转义闭引号
                    body = rest[1:i]
                    # 双引号内 shell 转义全集归约：\\→\、\"→"（占位防二次替换）
                    return (
                        body.replace("\\\\", "\x00")
                        .replace('\\"', '"')
                        .replace("\x00", "\\")
                    )
            i += 1
        raise ValueError("双引号不闭合")
    # 裸串：bash -c 后全段即命令体（历史形态——fn-step-done $* 空格连接落盘）
    return rest
