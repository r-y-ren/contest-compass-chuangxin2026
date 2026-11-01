"""证据列三形态剥壳叶（R133）。

裸串（bash -c 后无引号）/单引号整串（内部 '\\'' 还原）/双引号（原样传），
统一剥 `bash -c ` 前缀；非 bash -c 文本原样返回。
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
    if not src.startswith(_BASH_C_PREFIX):
        # 非 bash -c 证据（如 `bash /path/x.sh` 或纯 pytest 命令）：原样返回
        return src
    rest = src[len(_BASH_C_PREFIX):].lstrip(" \t")
    if not rest:
        raise ValueError("bash -c 后为空")
    if rest.startswith("'"):
        # 单引号整串：引号内为命令体，`'\''` 序列还原为单引号；
        # 遇真闭引号即止（闭引号后的尾随文本如「 → 宣称输出」不属于命令）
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
        # 双引号：引号内取原文，`\"` 归约为 `"`（粘贴运行的规范命令串语义）；
        # $ 展开不在本层处理（交执行层 shell）
        end = rest.rfind('"')
        if end <= 0:
            raise ValueError("双引号不闭合")
        return rest[1:end].replace('\\"', '"')
    # 裸串：bash -c 后全段即命令体（历史形态——fn-step-done $* 空格连接落盘）
    return rest
