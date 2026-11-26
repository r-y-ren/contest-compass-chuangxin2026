"""Wilson 得分区间：命中数 k 与样本数 n 的置信区间，n=0 得 [None, None]（纯函数，R176、R177）——重写规约与签名意图详见 fn_docs/responsibility.md。

R176、R177（演进轮⑭ 2026-11-25，B99）：judge_window 事件 wilson95 的计算主体（R177 的
报告逐格区间取自该事件），判据窗侧的调用方是 summarize_judge_window；collect_link_quality
的存量口径也调用（judge_cells_from_events 只照抄事件里的区间、不调它——B102 批间门更正
原句）。两个口径都落到本函数：包级口径
k＝Σ丢包、n＝Σ发包（合并比）；帧级口径 k＝per_mean×n_judged、n＝n_judged——后者是
「等效命中数」，可以是实数（如 0.4），故 k 放行 float。分位点 z 取标准库
statistics.NormalDist().inv_cdf，不自写近似、不依赖 scipy。k=0 时下限的代数值恰为 0、
k=n 时上限恰为 1，但公式两项在浮点下相消可能残出 ±1e-17 量级的毛刺——夹到 [0, 1]
之外，两端再按 k 钉死，调用方拿到的恒是恰等的 0.0／1.0。
"""
from __future__ import annotations

import math
import statistics


def _is_finite_real(value: object) -> bool:
    """有限实数：int 或 float（bool 拒）且有限；超出 float 范围的超大 int 同样不合格。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        # 超大 int 转 float 溢出：视作非有限，由调用方按参数名拒收（不裸抛 OverflowError）。
        return False


def wilson_interval(k: int | float, n: int, confidence: float = 0.95) -> list[float | None]:
    """Wilson 得分区间：命中数 k 与样本数 n 的置信区间，n=0 得 [None, None]（纯函数，R176、R177）（详见 fn_docs/responsibility.md）。

    输入: k（命中数：int 或 float——帧级口径的等效命中数是实数，如 0.4；bool 拒、须
        有限且 0 ≤ k ≤ n）、n（样本数：非负 int，bool 拒）、confidence（置信水平：int
        或 float，bool 拒、须有限且 0 < confidence < 1；缺省 0.95） /
    输出: [下限, 上限]——两个 float 的 list，夹到 [0, 1]；k=0 时下限恰为 0.0、k=n 时
        上限恰为 1.0；n=0 → [None, None] /
    错误: 任一入参不合格→ValueError，消息点名出错的参数与收到的值；校验全部先于
        n=0 的早返回（n=0 而 confidence 不合格照样拒）。
    """
    # 域校验全部先于 n=0 的早返回：n=0 时下面照样要拒坏 k（只能收 0）与坏 confidence。
    # 先查类型（消息带类型名）再查值域，写法同 check_failure。
    if isinstance(n, bool) or not isinstance(n, int):
        raise ValueError(f"n 须为非负 int，收到 {type(n).__name__}: {n!r}")
    if n < 0:
        raise ValueError(f"n 须为非负 int，收到 {n!r}")
    if isinstance(k, bool) or not isinstance(k, (int, float)):
        raise ValueError(f"k 须为 int 或 float，收到 {type(k).__name__}: {k!r}")
    if not _is_finite_real(k):
        raise ValueError(f"k 须为有限实数，收到 {k!r}")
    if not (0 <= k <= n):
        raise ValueError(f"k 须满足 0 ≤ k ≤ n（n={n}），收到 {k!r}")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        raise ValueError(
            f"confidence 须为 int 或 float，收到 {type(confidence).__name__}: {confidence!r}"
        )
    if not _is_finite_real(confidence):
        raise ValueError(f"confidence 须为有限实数，收到 {confidence!r}")
    if not (0 < confidence < 1):
        raise ValueError(f"confidence 须在 (0, 1) 内，收到 {confidence!r}")

    if n == 0:
        return [None, None]

    z = statistics.NormalDist().inv_cdf(1 - (1 - confidence) / 2)
    z2 = z * z
    p_hat = k / n
    denominator = 1 + z2 / n
    center = (p_hat + z2 / (2 * n)) / denominator
    half_width = (
        z * math.sqrt(p_hat * (1 - p_hat) / n + z2 / (4 * n * n)) / denominator
    )
    low = max(0.0, center - half_width)
    high = min(1.0, center + half_width)
    # 端点钉死：k=0 时中心与半宽在代数上相等（下限为 0）、k=n 时上限为 1，浮点下两项
    # 相减可能残出 ±1e-17——夹紧只挡得住越界的那一半，带上负号的 1e-17 须在这里归零。
    if k == 0:
        low = 0.0
    if k == n:
        high = 1.0
    return [low, high]
