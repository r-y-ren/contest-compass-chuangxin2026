# 零发射真串口预演脚本

从原环境的临时目录搬来（2026-11-26），仓库根改为取自文件位置，其余未改。它们的用途是在**不发射、不碰 B210** 的前提下查清串口侧的行为（B105 的根因就是靠它们查出来的）。

## 注意

- 全部零发射（sim 后端或只听），但会**打开真串口**——开串口会让板子复位，约 10 秒静默。
- 只在主会话的受控预演里用，不要写进子代理任务书。
- 串口归属：`/dev/ttyUSB1` 是 NRF reporter（KPI 帧），`/dev/ttyUSB0` 是 ESP32 wifi rx。
- 用 `fn_work/.venv/bin/python` 运行；需要平台代码的脚本会自己切到 `fn_work` 并把 `fn_work` 加进 `sys.path`。

## 脚本

| 脚本 | 做什么 | 用法 |
|---|---|---|
| `probe.py` | 第一步：串口听窗判属——哪块板报什么（只听不发、不开 B210） | `probe.py` |
| `listen.py` | 只听：按给定波特率开串口，记录每行相对到达时刻，看复位静默时长与帧节拍 | `listen.py <port> <baud> <seconds>` |
| `run_rehearsal.py` | 正式编排跑一遍：sim 后端＋NRF 真串口链，经 run_demo 出 run 目录；统计串口打开次数、link_ready／基线／逐档判据窗、kpi 行来源与溯源结果 | `run_rehearsal.py <场景路径> <out_dir>` |
| `who_opens.py` | 给每次开串口记调用栈（函数名:行号），并记 open 后前 2.5 秒的原始到达 | 见脚本头部 |
| `burst_exp.py` | 只听：开串口瞬间到达的字节，按“上一次怎么关、关了多久”分情形 | `burst_exp.py <port> <after_close_1s｜after_close_30s｜first>` |
| `cap.py` | `burst_exp.py` 的 first 情形：看重开后前 1.2 秒的字节 | `cap.py <port>` |
| `abrupt.py` | 只听：模拟进程带着打开的串口直接退出 | `abrupt.py <port> <read｜noread>` |
| `long_session.py` | 只听：平台同款读线程持续读 N 秒后干净关闭 | `long_session.py <port> <seconds>` |

复现 B105 根因的配方：平台同款长读 8 秒 → 关 35 秒 → 跑正式编排。修复前基线被拒收（run 20261126-100323），修复 F2 之后 link_ready 1.23 秒、基线 10/10（run 20261126-104647）。
