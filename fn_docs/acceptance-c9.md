# 验收报告：无人机链路抗干扰测试平台（R87 真机走查缺陷修复轮 R98–R115 · c9）
> fn-close 独占产出。核验输出原样粘贴，禁止转述、禁止"概括为通过"。
> 本报告不宣布"验收通过"——终审归用户。
> 周期范围：R87 修复轮（R98–R115 共 18 条，批 B54–B63 十批）+ fn-close 走查环（3 轮）。R1–R97 终检结论见归档 acceptance-c1…c8.md（本周期全量复跑覆盖其测试面）。

## 终检一览
| 终检 | 命令 | 结果 | 证据 |
|---|---|---|---|
| ① 桩+全量测试+镜像 | scripts/fn-check.sh | 三项全过（4218 passed） | §1/§2 |
| ② 接线与实跑 | 静态调用点扫描 + 三入口真跑 | 204 函数 0 无调用点；三入口实跑有输出 | §3 |
| ③ 矩阵双向 | scripts/fn-doc-lint.py + 独立核对 | 538 错=在册假阳族基线（c1–c8 同源）+8 错全落族；独立核对 93 行/0 漏 | §4 |
| ④ 非功能对照 | — | 16 族全绿；存量 212 报告 0 误报 | §5 |
| ⑤ 报告完整性 | — | 无自封结论、末行固定句在 | — |
| ⑥ 目录清点 | — | 无 .scratch／vendor 资产入库可溯／数据源登记齐／依赖清单入库 | §6 |
| 走查环 | 用户走查子代理 ×3 轮 | 13+6+5 发现→全部处置（手册 13 处直改+代码 3 件修复）→复走查成立 | §7 |

## 1 桩检查（fn-check ① 原文）
```
== ① 残留桩 ==
PASS 残留桩 0 处
```
（源码 `grep -rn "unimplemented:fn:" fn_work/src --include=*.py` → 0 处；functions.md `| stub` 行 → 0；独立复核与脚本一致。）

## 2 全量测试（fn-check ② 原文）
```
================= 4218 passed, 2 warnings in 176.47s (0:02:56) =================
PASS 全量测试
```
（基线演进：B57 收口 4032 → B63 4184 → 走查修复 M4/N3 +2/… → 本终检 4218，逐批净增均有提交注记；0 skipped 无 skip 掩盖。）

## 3 接线与实跑（逐顶层函数：调用点检查 + 实跑输出原文）
```
== ②a 函数 204；无调用点 0 []；非def跳过 10 ['counter_report_task', 'encode_esp32_frame', 'encode_nrf24_frame', 'esb_traffic_task', 'esp32_wifi_firmware', 'get_tx_gain', 'kpi_report_task', 'nrf24_link_firmware', 'render_failure_section', 'udp_stream_task']
```
（10 个非 def 项均属册内既登：4 个 ESP32/NRF 固件 C++ 任务（main.cpp 角色调用+宿主等价测试）、2 个固件帧编解码（tasks.cpp 调用）、get_tx_gain=后端鸭子方法（getattr 消费）、render_failure_section=共享模块（failure_section_body 内部函数被 build_report/verifier 双调用）。）

三顶层入口真跑（本轮终检实跑输出原文）：
```
run_scenario: {'status': 'completed', 'exit_code': 0, 'run_dir': '/mnt/data/Code/autoC/workspace/chuangxin2026/fn_work/runs/20261021-072452'}
traceability: True ok | report: True
run_demo: run_dir=/tmp/fnclose_e2e2/runs/20261021-072453 status=failed failure_levels=1 report=/tmp/fnclose_e2e2/runs/20261021-072453/report.md traceability=passed ledger=skipped(--no-ledger)
serve_console dry_run: {'launched': False, 'port': 18998, 'host': '127.0.0.1'} | api routes: 30
```
（真机实跑入口记录在册：B61 两轮+急停 runs/20261020-195116/195238/195409、B62 自漏标定用户现场 513 测点。）

## 4 需求→函数对照表（R → 函数 → 核验命令 → 结果行）
独立矩阵复核输出原文：
```
矩阵行 93；需求头缺失 0；函数→wired 85；非wired 8: ['R77→', 'R78→', 'R79→', 'R80→', 'R81→', 'R83→', 'R90→手册结构修订', 'R94→设备接口真值同步']
```
（8 个非 wired 全为文档交付物行——验收载体 check_demo_manual/prepare_demo_assets 已 wired，无代码单元属册内口径。R1–R97 对照见 c1–c8 归档；本周期 18 条如下。）

| R | 函数 | 核验命令 | 结果行 |
|---|---|---|---|
| R98 真机并发交窗 | tap_tx_window_blocks, _start_b210_capture_thread, _stop_capture_thread, _make_tick_dwell_cb, normalize_monitor_block | `pytest -k "normalize_monitor or tap_tx_window"` + 真机两轮+急停 | 39 passed；窗内 46 块/47,104 行、档间隔 505–507ms（1.014×dwell）、join 0.012–41.4ms |
| R99 键集钉住 | run_power_ladder（测试面） | `pytest -k "power_step or attenuation_truthful"` | 14 passed；六形态 18/19/19/16/16/16 精确 set+变异自证 |
| R100 自漏标定 | run_leakage_calibration, _capture_leakage_phase, _compute_coupling_db, _write_leakage_table | `pytest -k "calibrate_leakage or leakage_calibration"` + 用户现场实测 | 24 passed；status=ok/points=513/看板 present=true |
| R101 标定口径如实 | view_calibration_status, _describe_empty_gain_status | `pytest -k "view_calibration_status or build_gain_calibration or load_calibration_table"` | 91 passed；空 `{}` gain→ok/0 非待实测 |
| R102 训练取数补强 | train_classifier, index_dataset | `pytest tests/train_classifier tests/index_dataset` | 81 passed；零匹配原文钉住+双 cwd DEFAULT_* 语义 |
| R103 编辑器双防线 | read_scenario, guard_scenario_update, edit_scenario_ui | `pytest tests/read_scenario tests/guard_scenario_update tests/edit_scenario_ui` | 18+24+17 passed；表单仅新建/载入代次/POST 同名 409 |
| R104 总览四块 | build_overview_area+4 块渲染, get_status_backend, get_status_clock | `pytest tests/build_overview_area tests/get_status_backend tests/get_status_clock` | 30 passed；真机探测零 open 设备 |
| R105 溯源 B″ | render_failure_section, build_report, verify_report_traceability, run_demo/_verify_traceability | `pytest tests/verify_report_traceability` + 存量普查 | 178 passed；四轮对抗全收敛；212 份存量 204 pass+8 unverifiable（0 误报，§5） |
| R106 SigMF 真值 | record_run_streams, write_sigmf_recording, build_recording_facts, _backfill_annotation_spans（含走查 N3 块到达序修复） | `pytest tests/write_sigmf_recording tests/record_run_streams` | 109+53 passed；标注窗中位 0dB vs 窗尾 -141.6dB |
| R107 模型目录 | resolve_models_dir+五消费点 | `pytest -k "model_dir or models_dir"` | 5 passed；两 cwd 同值 |
| R108 距离供给 | execute_scenario, _run_distance, simulate_link_degradation | `pytest -k "simulate_link\|distance"` | 三档 0.0/0.4/1.0 单调、insufficient 双因 |
| R109 固定衰减 | run_demo, _apply_fixed_attenuation_baseline, set_channel_attenuation, _dispatch_backend, validate_scenario_schema | `pytest -k "atten_db or fixed_atten"` | 31 passed；0–50 域/叠加记账/未触碰不覆盖 |
| R110 场景卡刷新 | render_console_pages（_refresh_scenario_cards）, edit_scenario_ui 事件派发 | `pytest -k "console_pages_e2e or scenario_editor_e2e"` | e2e 新建/删除/空态两向 |
| R111 数据页过滤 | browse_dataset_library, _filter_replayable_cards, _mark_legacy_recording | `pytest tests/browse_dataset_library` | 31 passed；可回放过滤/页脚/旧口径标注 |
| R112 手册全修 | check_demo_manual（锚测试承载） | `pytest tests/check_demo_manual` + 第 8 章命令实跑 | 26 passed；`passed=True`（2048/2048） |
| R113 裸模型 note | predict_style | `pytest tests/predict_style` | 75 passed（含于识别族 133） |
| R114 端口提示 | serve_console（_port_in_use） | `pytest tests/serve_console` | 102 passed；TIME_WAIT 三态真实 socket |
| R115 RFF 两文案 | demo_rff_pipeline（结构化 reason） | `pytest tests/demo_rff_pipeline` | 8 passed；两分支互斥+伪造字段名反例 |

## 5 非功能约束逐条（约束 → 判据 → 验证输出）
```
### 合规红线
75 passed, 4143 deselected, 1 warning in 1.89s
### 实时性
8 passed, 4210 deselected, 1 warning in 1.81s
### 样式切换
41 passed in 0.12s
### 可扩展性注册表
59 passed, 4159 deselected, 1 warning in 1.83s
### 安全先停发射
49 passed, 4169 deselected, 1 warning in 3.45s
### 可溯源R105
178 passed in 0.37s
### 离线可用
66 passed, 4152 deselected, 1 warning in 3.74s
### 演示零出错/手册契约
46 passed, 4172 deselected, 1 warning in 75.23s (0:01:15)
### R88采集不扰/可复现/上限
14 passed, 4204 deselected, 1 warning in 17.69s
### R91-93识别确定性/置信度
133 passed in 0.24s
### R98并发/节奏/交窗
39 passed, 4179 deselected, 1 warning in 1.98s
### R109固定衰减域+负例
31 passed, 4187 deselected, 1 warning in 4.27s
### R107模型目录锚定
5 passed, 4213 deselected, 1 warning in 1.83s
### R111行为级
31 passed, 1 warning in 1.17s
### Playwright行为级三族
62 passed in 8.76s
### 走查修复 M3/M4/N3
222 passed in 16.04s
```
存量报告普查（probe_b54_corpus.py 原文）：
```
reports 212 counts {'ok/True': 204, 'unverifiable/False': 8} failures 0
```
（8 份 unverifiable 均为急停/中断留下的占位报告，如实不判 pass；204 份完整报告零误报。）

## 6 目录清点（scratch 逐目录去向 | vendor 逐件六字段+SHA | 数据源登记核对）
```
== .scratch ==
无 .scratch
== vendor ==
无 fn_docs/vendor
== vendor 资产入库 ==
fn_work/src/localize_console_assets/vendor/vue.global.prod.js
== 数据源/实证档案 ==
fn_docs/实施-B53真机实证-20261019.json
== 依赖清单 ==
fn_work/requirements.txt
fn_work/requirements.txt
== venv ==
Python 3.14.8
.venv ignored
== 运行时产物忽略 ==
.gitignore:27:fn_work/calibrations/	fn_work/calibrations/leakage.json
== 参考资料核对 ==
存在 docs/设备清单.txt
存在 docs/全功能实现清单-技术支持版.md
存在 fn_docs/README.md
存在 docs/无人机通信链路电磁干扰测试平台.md
存在 docs/USRP_B210说明.pdf
== acceptance 归档 ==
fn_docs/acceptance-c1.md … fn_docs/acceptance-c8.md
```
（外部依赖登记=requirements 外部依赖节 9 行全在册；参考资料登记=requirements 参考资料节 6 行（诊断报告行已标"历史参考·已删除"）；环境可复建=requirements.txt 入库+.venv 在位。vendor 目录不存在，唯一 vendor 资产（vue.global.prod.js）随 src 入库、provenance 见 requirements 外部依赖行。）

## 7 走查环（3 轮，全部处置入库）
- **第 1 轮**（user-guide 全文逐条实跑，4 方向 24 段+24 假设）：0 Critical / 6 Important / 7 Minor。处置：手册 10 处直改（报告页生成期快照口径/键集观察/composite 限定/安全提示/环回真值/依赖条数/TIME_WAIT 前提/重启措辞/尾指针）；代码 2 件经 fn-implement 子代理修复入库（M3=locate_ledger_row.py:47 SyntaxWarning→7ef5cf9；M4=数据页日期过滤 YYYYMMDD 校验→400 指错字段→7ef5cf9）。
- **第 2 轮**（scoped 复核 13 处置+新假设）：N1–N4 新发现。处置：N1（SIGTERM 不执行 finally 的安全句勘正）、N2（环回数字两处统一为实测 0dB/-140dB）、N4（composite 限定）手册直改；N3（SigMF 标注窗线性映射与 R88 前置布局错位——窗内标注落噪声区）经 fn-implement 子代理按块到达序修复（af9c6c5+81a5d2c；实测首档标注窗中位 0dB、信号区覆盖率 100%、B55 63 断言逐字未改）。
- **第 3 轮**（scoped 复核 4 处置）：全部成立（SIGTERM/SIGINT/SIGKILL 三分支探针实测、环回数字 fresh 可复现、N3 五项核真、composite 三分支 API 实测）；新增 F1（处置句未入库→1b6ae7b 提交关闭）、F2（存量录音标注窗不回溯→已知限制补注关闭）。
- 走查环清零（Critical/Important 全部处置入库），因修复动过代码，六道按规程全部重跑——即本报告 §1–§6。

## 未完成项（如实列出）
| 项 | 状态 | 原因/去向 |
|---|---|---|
| tracker 5 条未勾批间门行（B54 轮1×2、B56 重复段×3） | 历史段冗余行 | B54 轮1 门 blocked 结果已由 Ruling 注记、权威门行在 B54-B″ 段；B56 权威门行在文件尾段。不影响函数台账（函数五步行 0 未勾）；如需清理走后续台账修正小项 |
| fn-doc-lint 538 错 | 在册假阳族 | 死代码 187（动态注册/HTML 路由——②道 204/0 调用点独立证伪）/矩阵解析 114+39（R1–R95 全挂=解析器演进格式脱节，93 行独立核对替代）/状态词 60/批次表与 Ruling 格式族/git 三方 WARN；与 c1–c8 归档同源分诊 |
| 长尾已知限界（册内登记） | 登记不修 | R105 长尾异形篡改（user-guide 限界 16）；AT-2a out_path、双后缀/点号 stem、嵌套子键、半开端口（限界 15）；ladder attenuation 16 键观察；N3 存量录音标注窗（限界 1 补注）；标定三件中 gain/link_loss/antenna 待实测 |

以上为终检事实，验收与否由用户判定。
