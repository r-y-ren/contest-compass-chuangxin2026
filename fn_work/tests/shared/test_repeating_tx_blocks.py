"""repeating_tx_blocks 由 tests/shared/test_start_repeating_tx.py 经真实调用覆盖（R173）——本文件不设直接用例。

tested 策略＝上游覆盖: start_repeating_tx（fn_docs/responsibility.md）：叶子只有一个
调用方，其行为经 start_repeating_tx 的假流句柄用例锁住——见该文件
test_start_repeating_tx_yields_the_same_block_every_time（同一块反复产出：前 N 块与
传入 iq 逐元素相等）与 test_start_repeating_tx_with_stop_flag_already_set_produces_no_block
（停旗已置位：一块不产出）。
"""
