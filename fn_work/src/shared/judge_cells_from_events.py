"""由事件列表生成逐档格单元（judge_window 事件→格数据与 skipped 计数；纯函数，R177、R189）——重写规约与签名意图详见 fn_docs/responsibility.md。

R177、R189（演进轮⑭ 2026-11-25，B102 先行叶）：报告与标注逐格数字的单一出处。失效电平
对比节、"实测链路质量对照"节、链路质量卡片与录音标注四处的逐格数字（可判帧数与帧数、
发包数、丢包数、PER、95% 区间、是否可比）都经本函数取自 events.jsonl 的 judge_window
事件。判据窗的数字自 B99 起由 summarize_judge_window 算好落盘（14 键），本函数只取不算：
- 带档序号的 judge_window 事件每条出一格：恰 11 键、顺序钉死，取值逐键照抄事件（不
  重算、不四舍五入、不改类型；wilson95 原样是列表或 None，另给一份、不与事件共用），
  按 level_index 升序；
- 不进格的计入 skipped：基线窗事件（level_index 为 None）、缺档序号或档序号不合格
  （只认非负 int——同 summarize_judge_window 对 level_index 的口径，排序与消费方的按档
  对齐都依赖它）、同档序号重复的后来者（保留先出现的那条）、非 dict 的事件；其他
  类型的事件（power_step 等）不计；
- levels_expected＝阶梯实际执行的档数：取 ladder_stop 的 steps_executed，没有则取
  protocol_stop 的，两者都没有为 None（异常中止路径落的 protocol_stop 其 steps_executed
  即为 None）；cells_absent＝levels_expected 已知且格数少于它——存量 run 或 B99 之前的
  run 有档没有 judge_window 事件。缺的档不补、不回算，由消费方写"不可比／无数据"。
除"同档重复保留先出现的"按入参顺序外，事件顺序不作假设（乱序给结果相同）。
"""
from __future__ import annotations


def judge_cells_from_events(events: list[dict]) -> dict:
    """由事件列表生成逐档格单元（judge_window 事件→格数据与 skipped 计数；纯函数，R177、R189）（详见 fn_docs/responsibility.md）。

    输入: events（events.jsonl 解析后的事件字典列表，任意顺序；事件以 type 键分型，
        judge_window 事件体的形状见 summarize_judge_window） /
    输出: {"cells": [...], "skipped": int, "cells_absent": bool, "levels_expected": int | None}
        ——cells 每条恰 11 键、顺序为 level_index、level_db、per_mean、n_frames、n_judged、
        n_sent、n_lost、wilson95、ci_basis、comparable、incomparable_reason，取值逐键照抄
        judge_window 事件（事件缺某键时该格为 None），按 level_index 升序；skipped＝没进格
        的 judge_window 事件数（基线窗、缺档序号或档序号不合格、同档重复的后来者）加非
        dict 的事件数；levels_expected＝ladder_stop 的 steps_executed，没有则 protocol_stop
        的，两者都没有为 None；cells_absent＝levels_expected 已知且 len(cells) <
        levels_expected /
    错误: events 非 list→TypeError（消息点名参数与收到的类型）；其余一律不抛。
    """
    if not isinstance(events, list):
        raise TypeError(
            f"events 须为 list（事件字典列表），收到 {type(events).__name__}"
        )

    # 一次遍历同时收格与找档数：格按档序号登记（先出现的留位、后来者跳过），两种停止事件
    # 各记首个带可用 steps_executed 的读数——两者谁先谁后出现在列表里不影响取法。
    cells_by_level: dict[int, dict] = {}
    skipped = 0
    ladder_steps = None
    protocol_steps = None
    for event in events:
        if not isinstance(event, dict):
            skipped += 1
            continue
        kind = event.get("type")
        if kind == "judge_window":
            level_index = event.get("level_index")
            # 档序号只认非负 int（bool 是 int 的子类，一并拒）：基线窗的 None、缺键与不合格
            # 取值都按"缺档序号"跳过；同档重复保留先出现的那条。
            if (
                isinstance(level_index, bool)
                or not isinstance(level_index, int)
                or level_index < 0
                or level_index in cells_by_level
            ):
                skipped += 1
                continue
            wilson95 = event.get("wilson95")
            # 逐键照抄：不重算、不四舍五入、不改类型；缺键为 None（保持 11 键形状）。wilson95
            # 是列表，另给一份（元素是 float 或 None，浅拷贝足够）——格与事件不共用可变对象。
            cells_by_level[level_index] = {
                "level_index": level_index,
                "level_db": event.get("level_db"),
                "per_mean": event.get("per_mean"),
                "n_frames": event.get("n_frames"),
                "n_judged": event.get("n_judged"),
                "n_sent": event.get("n_sent"),
                "n_lost": event.get("n_lost"),
                "wilson95": list(wilson95) if isinstance(wilson95, list) else wilson95,
                "ci_basis": event.get("ci_basis"),
                "comparable": event.get("comparable"),
                "incomparable_reason": event.get("incomparable_reason"),
            }
        elif kind == "ladder_stop" or kind == "protocol_stop":
            steps = event.get("steps_executed")
            # 只认 int（bool 拒）：异常中止路径落的 protocol_stop 其 steps_executed 为 None，
            # 与缺键、异类取值同样按"没有"处理。
            if isinstance(steps, bool) or not isinstance(steps, int):
                continue
            if kind == "ladder_stop" and ladder_steps is None:
                ladder_steps = steps
            elif kind == "protocol_stop" and protocol_steps is None:
                protocol_steps = steps

    levels_expected = ladder_steps if ladder_steps is not None else protocol_steps
    return {
        "cells": [cells_by_level[level_index] for level_index in sorted(cells_by_level)],
        "skipped": skipped,
        # 存量 run 或 B99 之前的 run 有档没有 judge_window 事件：只标注，缺的档不补、不回算。
        "cells_absent": levels_expected is not None
        and len(cells_by_level) < levels_expected,
        "levels_expected": levels_expected,
    }
