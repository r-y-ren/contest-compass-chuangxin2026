"""R135：TX 发送统计落盘 result.json（域三十 instrumentation 先手棋）。

职责规约见 fn_docs/responsibility.md 功能块 attach_tx_stats：读回
run_record 指向的 result.json（result.result_path 优先、
run_dir/result.json 回落——_attach_traceability 同口径），把
backend.last_tx_stats（{samples_sent, blocks, underruns, invalid_zeroed}
四键 dict）原样写顶层 'tx_stats' 键；None/缺属性/非 dict（sim、未发射、
replay）→写 null（键恒在）；读回或补写任一失败→run.log 留一条 WARN
（append_run_log 合法字面量）后放弃、绝不抛（观察面不反杀已完成的运行）。
排版对齐 finalize：indent=2、ensure_ascii=False。
"""


def attach_tx_stats(run_record: dict, backend: object) -> None:
    """result.json 就近补写顶层 tx_stats（尽力而为不抛）。"""
    raise NotImplementedError("unimplemented:fn:attach_tx_stats")
