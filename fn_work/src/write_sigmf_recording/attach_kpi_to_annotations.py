"""逐档 KPI 并入标注：按档序号把 judge_window 事件的逐格数字挂到标注上，返回（标注列表, 写入 kpi_source 的条数）（纯函数，R189）——重写规约与签名意图详见 fn_docs/responsibility.md。

R189（演进轮⑭ 2026-11-25，B109）：run 同时有录音与链路 KPI 时，把逐档 KPI 写进该档的
录音标注——数据资产才配得上对（此前"既有真机录音又有真实丢包记录"的 run 为 0）。格数据
取 judge_cells_from_events（与失效电平表、链路质量卡片同源：四处逐格数字单一出处）。
对齐只认档序号：第 k 条标注只接 level_index == k 的格，不靠逐帧时间戳，也不按位置配对
——格是压实列表（只收有 judge_window 事件的档，按 level_index 升序），中间某档缺事件
时后面各格前移，按下标配对会让 KPI 错挂到上一档的标注上。没有同号格的标注不写任何
KPI 键，level_index 超出标注条数的格不接；各档都有格时结果与按位置配对相同。
kpi_source 由调用方从 facts 传入（事件流里没有被测源信息——protocol_start／baseline／
judge_window 都不带）：
- "nrf24"／"esp32"（真串口链路源）：写 jam:kpi_source 与六个数值键；
- "sim"：只写 jam:kpi_source="sim"，不写数值（实测与 sim 分层，不混同）；
- None 或不认识的取值：一个键都不写、计数 0——来源不明就不猜（猜成 sim 会把来源
  不明的录音错标）。
数值逐键照抄事件：不重算、不四舍五入、不改类型，None 也照写。入参不改动（先逐条浅
拷贝再往拷贝上加键）。不读时钟、不落盘。
"""
from __future__ import annotations

from src.shared.judge_cells_from_events import judge_cells_from_events

#: 写数值与来源的 kpi_source（真串口链路源，同 summarize_judge_window 的帧数口径来源）。
_HARDWARE_SOURCES = ("nrf24", "esp32")

#: 只写来源、不写数值的 kpi_source。
_SIM_SOURCE = "sim"

#: 逐格数字键 (标注键, 格数据键)——jam:per 取格的 per_mean，其余同名；顺序即写入顺序。
_CELL_KEYS = (
    ("jam:per", "per_mean"),
    ("jam:n_judged", "n_judged"),
    ("jam:n_frames", "n_frames"),
    ("jam:n_sent", "n_sent"),
    ("jam:n_lost", "n_lost"),
    ("jam:comparable", "comparable"),
)


def attach_kpi_to_annotations(
    annotations: list[dict], events: list[dict], *, kpi_source: str | None = None
) -> tuple[list[dict], int]:
    """逐档 KPI 并入标注：按档序号把 judge_window 事件的逐格数字挂到标注上，返回（标注列表, 写入 kpi_source 的条数）（纯函数，R189）（详见 fn_docs/responsibility.md）。

    输入: annotations（标注字典列表，第 k 条即档序号 k）、events（事件列表，形状同
        judge_cells_from_events 的入参——只有带档序号的 judge_window 事件进格）、kpi_source
        （仅关键字：被测源 "nrf24"／"esp32"／"sim"，缺省 None） /
    输出: (新的标注列表, 写入了 kpi_source 的条数)——kpi_source 为 "nrf24"／"esp32" 时第 k
        条标注只接 level_index == k 的格，接上的新写七个键 jam:kpi_source、jam:per（＝格的
        per_mean，照抄不四舍五入）、jam:n_judged、jam:n_frames、jam:n_sent、jam:n_lost、
        jam:comparable（后五个照抄格数据，None 也照写）；"sim" 时只写 jam:kpi_source="sim"；
        None 或不认识的取值不写任何键、计数 0。没有同号格的标注不写任何 KPI 键、原样
        保留、不计数；level_index 超出标注条数的格不接；条目不是 dict 的标注原样保留、不
        计数（下标照占位——它之后的标注仍按自己的下标对格）。入参不改动（返回的列表与
        dict 都是新的） /
    错误: annotations／events 非 list → TypeError（消息点名参数与收到的类型）；其余一律
        不抛。
    """
    if not isinstance(annotations, list):
        raise TypeError(
            f"annotations 须为 list（标注字典列表），收到 {type(annotations).__name__}"
        )
    if not isinstance(events, list):
        raise TypeError(f"events 须为 list（事件字典列表），收到 {type(events).__name__}")
    # 入参不改动：先逐条浅拷贝，再往拷贝上加键（非 dict 条目原样留着）。
    merged = [
        dict(annotation) if isinstance(annotation, dict) else annotation
        for annotation in annotations
    ]
    if kpi_source not in _HARDWARE_SOURCES + (_SIM_SOURCE,):
        return merged, 0

    cells = judge_cells_from_events(events)["cells"]
    writes_numbers = kpi_source in _HARDWARE_SOURCES
    written = 0
    # 只认档序号：格是压实列表（中间某档没有 judge_window 事件时后面各格前移），所以不按
    # 位置配对——第 k 条标注只接 level_index == k 的格；没有同号格的标注不动，档序号超出
    # 标注条数的格没有标注可接。
    for level_index, annotation in enumerate(merged):
        cell = next(
            (cell for cell in cells if cell["level_index"] == level_index), None
        )
        if cell is None or not isinstance(annotation, dict):
            continue
        annotation["jam:kpi_source"] = kpi_source
        if writes_numbers:
            for key, field in _CELL_KEYS:
                annotation[key] = cell[field]
        written += 1
    return merged, written
