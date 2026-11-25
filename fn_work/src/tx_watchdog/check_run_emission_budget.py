"""单轮累计判定：已累计发射时长加本档已过时长是否达到单轮上限（纯函数，R178）——重写规约与签名意图详见 fn_docs/responsibility.md。

R178（演进轮⑭ 2026-11-25 B100）：发射看门狗的单轮账口径。window 模式下干扰发射由
线程循环产出、收到停止信号才停——单轮累计发射达到上限即须置停旗。本函数只做算术与
判定、不起线程、不碰停旗。

生产路径取用两处（批间门处置 2026-11-25 改如实）：①上弦时 tx_watchdog 以
check_run_emission_budget(emitted, 0, run_s) 的 exceeded 判“单轮账是否已到顶”（到顶
即不起定时器、立即触发），start_level_emission 起发射线程之前以同一判定决定是否先置
停旗；②到点上报的 elapsed_s 取 total_s。到点的 scope 不取本函数的 exceeded——“已发射
＋本次计时 ≥ 上限”的浮点求和在半 ulp 平局处会比上限小，会把 run 误判成 level；scope 取
“有效计时是否被单轮余量截短”（定法见 tx_watchdog._decide）。
"""
from __future__ import annotations

import math


def _is_finite_number(value: object) -> bool:
    """value 是否为可按 float 表示的有限数：int 或 float（bool 拒），NaN／±inf 拒。

    超出 float 可表示范围的 int（如 10**400）同样拒——它当不了秒数用（先例：
    start_repeating_tx 对 start_timeout_s 的先验口径）。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # int 大到转不成 float
        return False


def check_run_emission_budget(emitted_s: float, level_elapsed_s: float, run_limit_s: float) -> dict:
    """单轮累计判定：已累计发射时长加本档已过时长是否达到单轮上限（纯函数，R178）（详见 fn_docs/responsibility.md）。

    输入: emitted_s（单轮已累计发射时长，秒）、level_elapsed_s（本档已过时长，秒）、
        run_limit_s（单轮累计发射上限，秒） /
    输出: {'exceeded': 是否超限, 'total_s': 累计总时长 emitted_s+level_elapsed_s
        （float）}——total_s 恰等于 run_limit_s 算超限 /
    错误: emitted_s、level_elapsed_s 非 int/float（bool 拒）、非有限（NaN／±inf）或
        为负；run_limit_s 非 int/float（bool 拒）、非有限或非正 →ValueError（消息
        点名参数、带收到的值）。
    """
    # 入参先验（主会话记账，演进轮⑭ B100）：本函数是上弦与到点两处的算术依据，账面读数
    # 一旦是 NaN，比较会静默给出"未超限"（NaN 参与的比较恒为 False）——看门狗就此
    # 失效；负数读数则会把账"越算越少"。不合格的读数一律拒收，不往下算。
    for name, value in (("emitted_s", emitted_s), ("level_elapsed_s", level_elapsed_s)):
        if not _is_finite_number(value) or value < 0:
            raise ValueError(f"{name} 须为非负有限数（秒），收到 {value!r}")
    if not _is_finite_number(run_limit_s) or run_limit_s <= 0:
        raise ValueError(f"run_limit_s 须为正有限数（秒），收到 {run_limit_s!r}")

    total_s = float(emitted_s) + float(level_elapsed_s)
    return {"exceeded": total_s >= run_limit_s, "total_s": total_s}
