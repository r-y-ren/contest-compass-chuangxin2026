# functions.md —— 函数级实现清单（唯一状态真值）
> fn-implement 独占更新。**代码是真值，本表只是导航。**
> **改任何状态前必须先跑核验命令、在对话中贴出输出，绿了才许改。**
> **改后读回贴出改后行（读回断言）：脚本/命令打印成功不算写入证据，落盘的字节才算。**

| 函数 | 批次 | 状态(日期) | 核验命令+摘要 | commit |
|---|---|---|---|---|
| check_power_cap | B1 | wired 10-11 | pytest tests/guard_compliance/test_check_power_cap.py → 17 passed；调用点 guard_compliance.py:52 | 88caee7 |
| attach_tx_stats | B75 | wired 11-02 | pytest tests/attach_tx_stats → 5 passed（三族：null 键恒中/dict 逐项+既有键不动/非四键 null/缺失文件 WARN 留痕/顶层非 dict 不破坏原文件）+e2e tests/run_demo/test_sim_delivery_record_true.py::…tx_stats… sim 轮断言（13 passed 含新用例）；调用点 run_demo._execute_pipeline 收尾段（_attach_traceability 后） | 685b7b2 |
| resolve_tx_n_samples | B76 | wired 11-02 | pytest tests/execute_gb42590_protocol/test_resolve_tx_n_samples.py → 36 passed（五族+域拒+溢出+round<1 护栏）；调用点 _build_style_params（执行条） | 508043f |
| enforce_bandwidth_limit | B77 | wired 11-05 | pytest tests/capture_monitor_spectrum/test_enforce_bandwidth_limit.py → 42 passed（收窄断言族含窗⊆带+窗⊆center±bw/2 不谎标+center 位型 5 态/单段零回归/恰界容差/交集空拒）；调用点 capture_monitor_spectrum | 6b88469 |
| capture_monitor_spectrum | B77 | wired 11-05 | pytest tests/capture_monitor_spectrum/ → 66 passed〔B77 批间勘正：原记单文件 66 失真——单文件 24+enforce 42=目录 66〕（真实 fs 口径轴族+验收①口径用例（fs 1MHz/nfft 1024→2450±0.5/步长 1/1024）+缺省不落 56+收窄声明+交集空拒；泄漏表/跳块/meta 键集零回归）；调用点 record_run_streams | eb53e38 |
| record_run_streams | B77 | wired 11-05 | pytest tests/run_demo/test_r139_monitor_axis_truthful_e2e.py+tests/record_run_streams/ → 全绿（**sim 轮 e2e 轴实测：freq 全落 [2449.5,2450.5]/1024 唯一频点/步长 0.9765625kHz=fs/nfft 分毫不差**+setdefault/显式键/鸭子三单元）；调用点 run_demo 既有 | 7ff075a |
| gen_sweep | B76 | wired 11-02 | pytest tests/synthesize_style/test_gen_sweep.py → 40 passed（31 既有零回归〔B76 评审 M-2 勘正：原记 29〕+定长/×repeats/仅 duration 旧口径/双给优先/等价性/np.int64/域拒 9 新）；调用点 lookup_style_recipe.py:38 配方分派既有 | f8b7229 |
| _build_style_params | B76 | wired 11-02 | pytest tests/execute_gb42590_protocol/ → 29 passed（19 既有+⑱族 10 新：只 duration/只 dwell/显式不被覆盖/双给胜/嵌套同显式/全无不注入/ctx 级 dwell 非源/巨值拒/dwell 0 拒/字符串拒）+定向三目录 642 passed；调用点 execute_gb42590_protocol:198+execute_scenario.py:290（import 共用） | 459a43a |
| run_power_ladder | B76 | wired 11-02 | pytest tests/run_power_ladder/ → 85 passed（81 既有零回归+钩子 4 新〔B76 对抗 F5 勘正：82/77 失真，0306259 树上实跑 85=49+36 两文件〕：每档恰一次且 set 后事件前 journal 铁证/缺省零变/异常停发射透传/非 callable 拒）；调用点 execute_gb42590_protocol（rung_tx_cb 闭包） | 0306259 |
| execute_gb42590_protocol | B76 | wired 11-02 | pytest tests/run_demo/test_sim_delivery_record_true.py → 14 passed（判据族升强改写全绿）+tests/execute_gb42590_protocol 29 passed（4 例旧前提随语义等强/升强改写：step2==2 档/异常次序反转如实化/⑭升强全块逐档/tap 装配先于发射）；调用点 execute_scenario 分派既有 | 2227cfd |
| _assemble_distance_tx_window | B76 | wired 11-02 | pytest tests/run_demo/test_distance_record_window_e2e.py → 4 passed（升强改写：单块→逐档块断言+总量守恒+块长校验）；调用点 execute_scenario（distance 特设分派） | 305a435 |
| _run_distance | B76 | wired 11-02 | 上游覆盖: execute_scenario（tests/run_demo/test_execute_scenario.py → 33 passed：31 既有+R136 透传用例新语义适配（三元组解包+发射点源契约）+R135 管线用例断言零改实测不变（第一档即熔断 partial 逐键一致））；E2E 逐档块断言承载 | 305a435 |
| execute_scenario | B76 | wired 11-02 | pytest tests/run_demo/ → 141 passed（E2E 逐档块+透传适配+R135 管线断言零改）+批尾全量 4441 passed/0 failed（基线 4380+61 新用例）；调用点 run_demo._execute_stage 既有 | 305a435 |
| execute_scenario | B75 | wired 11-02 | pytest tests/run_demo/test_execute_scenario.py → 32 passed（31 既有零回归+R136 透传双形态：b210 kwargs={log:rec} 原样到达/sim kwargs={} 零关键字——log=None 关键字也 TypeError 的首版实错当步修复并 Ruling 如实）；上游 e2e=sim_delivery 13 passed（gb/sim 轮不崩）；调用点 run_demo._execute_stage 既有 fcb75aa |
| execute_gb42590_protocol | B75 | wired 11-02 | pytest tests/execute_gb42590_protocol/ → 48 passed 零回归；透传守护=源契约用例（test_execute_scenario.py::test_r136_gb_call_site_log_passthrough_source_contract，变异删除透传可杀——B75 对抗 I1）+distance 同构行为级用例+sim 轮 e2e（不崩/不传不对称保护）；gb 全链行为级直调用例不在既有测试面（如实登记限界）；调用点 execute_scenario 分派既有 | 9c2ea92 |
| check_band_whitelist | B1 | wired 10-11 | pytest → 9 passed；调用点 guard_compliance.py | 7fa737c |
| check_env_declarations | B1 | wired 10-11 | pytest → 7 passed；调用点 guard_compliance.py | cee4b01 |
| guard_compliance | B1 | wired 10-11 | pytest -k compliance_guard → 7 passed；目录 40 passed；实跑三条款拒 | 15e55eb |
| load_calibration_table | B2 | wired 10-11 | 16 passed；调用点 lookup_jsr.py:83 + compensate_link_power.py:78 | 74fc657 |
| lookup_jsr | B2 | wired 10-11 | 11 passed；顶层实跑状态机四态 | 8d36398 |
| check_monotonicity | B2 | wired 10-11 | 34 passed；调用点 build_gain_calibration.py | 3ddcd27 |
| build_gain_calibration | B2 | wired 10-11 | 16 新用例（目录 50）；建表→loader 读回集成 | 88ebaaa |
| calibrate_leakage | B2 | wired 10-11 | 10 passed；顶层实跑 subtract 未扣除路径 | 3fc2907 |
| compensate_link_power | B2 | wired 10-11 | 11 passed；公式(6) 实跑 -35.4dB 断言 | 1adffb9 |
| stop_transmit_safely | B3 | wired 10-11 | 18 passed；调用点 manage_run.py | 64db422 |
| create_run_workspace | B3 | wired 10-11 | 10 passed；八件套骨架 | 21438d9 |
| append_run_log | B3 | wired 10-11 | 11 passed；行级落盘+环形缓冲降级 | 1180b83 |
| finalize_run | B3 | wired 10-11 | 18 passed；result.json+missing 清单 | b77903d |
| manage_run | B3 | wired 10-11 | 12 passed；实跑 done+停发射+八件套 | 6156e9b |
| register_backend | B4 | wired 10-11 | 15 passed；调用点 manage_backend_registry.py | abd0680 |
| lookup_backend | B4 | wired 10-11 | 28 passed；别名+相近名提示 | 70fa979 |
| manage_backend_registry | B4 | wired 10-11 | 11 passed；实跑注册表链 | 2298078 |
| loopback_sim_stream | B4 | wired 10-11 | 22 passed；四效应+夹紧+种子复现 | 50e877e |
| open_sim_backend | B4 | wired 10-11 | 16 passed；REGISTRY 自注册+鸭子接口 | 16ce2cd |
| read_sigmf_timeline | B4 | wired 10-11 | 16 passed；三 datatype 手写解析 | 88c288b |
| open_replay_backend | B4 | wired 10-11 | 13 passed；急切校验+no_tx 语义 | e2853ca |
| configure_b210_channels | B5 | wired 10-11 | 23 passed；域校验+回读容差+NaN 拒 | c782435 |
| write_b210_tx_stream | B5 | wired 10-11 | 11 passed；欠载熔断+元素规整 | f36dddc |
| write_b210_tx_stream | B75 | wired 11-02 | pytest tests/open_b210_backend/test_write_b210_tx_stream.py → 26 passed（21 既有零回归+R135 挂载三族：欠载超限/send 失败带 cause/start 失败全 0；R136 记录两族：逐块三元组+汇总==返回值同源+回调异常吞掉）；调用点 B210Backend.start_tx 既有不变 | 1f5fcdd |
| B210Backend.start_tx | B75 | wired 11-02 | pytest tests/open_b210_backend/ → 126 passed（既有零回归+R135 兜底：恒欠载 4 块熔断→last_tx_stats=partial{0,4,4,0} 且 BackendError 原样；R136 透传：log 到达流写层逐块+汇总 WARN 级、汇总==返回值）；调用点 execute_scenario/_assemble_distance_tx_window+execute_gb42590_protocol+run_leakage_calibration（不传 log 行为不变） | b7b5ce4 |
| read_b210_rx_stream | B5 | wired 10-11 | 12 passed；溢出熔断+惰性 | 5ec4459 |
| open_b210_backend | B5 | wired 10-11 | 26 passed 含真机 open/close；注入传输适配 | 14aef7a |
| exchange_scpi | B5 | wired 10-11 | 20 passed；四类解析+Timeout 重试 | 14ceea2 |
| create_visa_driver | B5 | wired 10-11 | 19 passed；三型号映射+注入会话 | cb4c63a |
| probe_uhd_devices | B6 | wired 10-11 | 9 passed 含真机；永不抛出 | 3e0d515 |
| autodetect_backend | B6 | wired 10-11 | 18 passed 含真机 auto 实开；三态决策 | 6c12605 |
| probe_gpsdo_status | B6 | wired 10-11 | 20 passed；传感器序列探测 | d4cbdf9 |
| resolve_clock_reference | B6 | wired 10-11 | 13 passed；三时基+驯服降级 | 64e4283 |
| make_spectrogram | B6 | wired 10-11 | 12 passed；纯 numpy STFT | 5a2f4d9 |
| query_dataset | B6 | wired 10-11 | 15 passed；AND 过滤+批次分组 | 627ca94 |
| index_dataset | B6 | wired 10-11 | 14 passed；四动作+自愈 rebuild | 1b1bbbf |
| check_style_params | B7 | wired 10-11 | 65 passed；六样式域+红线 | 0d84adc |
| gen_tone | B7 | wired 10-11 | 36 passed；FFT 峰 bin±1 | 13d9392 |
| gen_sweep | B7 | wired 10-11 | 29 passed；相位连续+瞬时频率 | 0030ad2 |
| gen_chirp | B7 | wired 10-11 | 33 passed；跨周期相位连续 | ae433a0 |
| gen_bandlimited_noise | B7 | wired 10-11 | 58 passed；平坦度≤4dB 实测 | 15bc852 |
| gen_partial_band | B7 | wired 10-11 | 66 passed；占比+带容约束 | 6d8a229 |
| gen_pulse | B7 | wired 10-11 | 64 passed；门控+跨脉冲相位连续+fmod 加固 | 8b1a58c |
| compose_jamming | B7 | wired 10-11 | 34 passed；公式(1) 程序化 | 259b8e7 |
| append_event | B8 | wired 10-11 | 21 passed；单调钟 ts+NaN 占位+显式抛 | b9f1e48 |
| synthesize_style | B8 | wired 10-11 | 23 passed；六样式+composite 签名单参（Ruling⑫） | 88ca590 |
| lookup_style_recipe | B8 | wired 10-11 | 14 passed；六配方+扩展点 | 9d67678 |
| switch_style | B8 | wired 10-11 | 15 passed；六样式切换<2s 实测毫秒级 | dca9f74 |
| plan_attenuator_combo | B8 | wired 10-11 | 39 passed；残差最优先（Ruling⑫） | 7af2220 |
| set_channel_attenuation | B8 | wired 10-11 | 15 passed；鸭子下发+事件真值+可达域 | 1e58df2 |
| plan_ladder_steps | B9 | wired 10-12 | 36 passed；GB 口径+红线截断 | 2139a4f |
| run_power_ladder | B62 | wired 10-20 | pytest tests/run_power_ladder → 77 passed（R99 六形态 set(event)==17/18/18/15/15/15、条件键锚定、sim 反断言、变异自证；既有行为用例全绿）；调用点 execute_gb42590_protocol.py:804（另 execute_scenario.py:468） | 9c1c55a |
| compute_pathloss | B9 | wired 10-12 | 60 passed；公式(3)+per-call 抽样 | deeadd0 |
| map_distance_to_loss | B9 | wired 10-12 | 40 passed；不可达点如实标注 | 6c20b6f |
| enforce_bandwidth_limit | B10 | wired 10-12 | 34 passed；分段无缝+能力域拒 | 8fb1eb4 |
| capture_monitor_spectrum | B10 | wired 10-12 | 16 passed；块级谱+分段+自漏扣除 | 14d3296 |
| estimate_snr | B10 | wired 10-12 | 31 passed；公式(4)+guard 防泄漏 | 4c105d7 |
| check_flatness | B10 | wired 10-12 | 26 passed；≤4dB 判据（EN 300 328） | 5484d1a |
| compute_spectrum_stats | B10 | wired 10-12 | 16 新用例（目录 73）；full/power_only/JSR 双口径 | c08f46d |
| parse_esp32_frame | B11 | wired 10-12 | 34 passed；校验和+域校验 | 88023ce |
| drive_esp32_link | B11 | wired 10-12 | 17 passed；坏帧超阈先停发射 | 41aa996 |
| parse_nrf24_frame | B11 | wired 10-12 | 13 passed；无 rssi 口径 | 47482fc |
| drive_nrf24_link | B11 | wired 10-12 | 15 passed；口径分歧 Ruling⑰ | 4430fa5 |
| apply_cliff_model | B11 | wired 10-12 | 23 passed；sigmoid 悬崖+夹紧 | 2325a9c |
| simulate_link_degradation | B11 | wired 10-12 | 13 passed；JSR 三级推导 | a83b562 |
| compute_per | B11 | wired 10-12 | 17 passed；样本量警告口径 | 88d76f6 |
| normalize_kpi | B11 | wired 10-12 | 20 passed；异源冲突拒+BER 口径声明 | 7198a3e |
| compute_alignment_error | B12 | wired 10-12 | 28 passed；配对时延 p50/p95 | 48417e1 |
| record_run_streams | B12/B55/B67 | wired 10-19 | tests/record_run_streams → 53 passed（+2：㉑ 块到达序接线 meta 标注 [0,8)/[8,16) 不落尾块区、_recording_ctx tx_window_ts 提取/截断/缺省）；E2E demo_record meta sample_rate=1e6/backend=sim/clock=software/run_id 正常/6 标注 | af9c6c5；B67 零改动实证 66a0274 |
| run_baseline_check | B12 | wired 10-12 | 16 passed；保守拒+advice | 204e78c |
| annotate_truth_labels | B12 | wired 10-12 | 21 passed；SigMF v1.2+jam 命名空间 | 39faa47 |
| write_sigmf_recording | B12/B55 | wired 10-19 | tests/write_sigmf_recording → 111 passed（10-29 F1 +2 随 _backfill_annotation_spans 首档回贴）；E2E meta 6 标注且 start+count≤num_samples；夹取档带 jam:annotation_clamped | f570853 |
| check_failure | B13 | wired 10-12 | 18 passed；≥口径+样本不足保守 | 045c456 |
| record_failure_level | B13 | wired 10-12 | 11 passed；电平回退+missing 如实 | 8802c25 |
| execute_gb42590_protocol | B13 | wired 10-12 | 13 passed；五阶段编排+带宽校验+判据接线 | 1c77700 |
| compare_failure_boundaries | B13 | wired 10-12 | 12 passed；中位数聚合+平手规则 | c2b6a96 |
| build_curve_frames | B13 | wired 10-12 | 24 passed；三帧纯计算+开窗 | 5044bd0 |
| plot_triple_curves | B13 | wired 10-12 | 12 passed；三 PNG+curves_data.json+字体回退 | 49e4665 |
| dispatch_remote_training | B14 | wired 10-12 | 19 passed；探活+dry_run+形状稳定 | 5a65d34 |
| train_classifier | B14 | wired 10-12 | 15 新用例；取数→谱→样本量→remote/local | b2fca5e |
| make_group_splits | B14 | wired 10-12 | 20 passed；组粒度贪心均衡 | ba54c94 |
| grouped_cv_evaluate | B14 | wired 10-12 | 20 新用例；混淆+F1+泄漏自检 | f08eb2a |
| predict_style | B14 | wired 10-12 | 17 passed；cnn_dummy+全状态机不抛 | 61716a4 |
| open_sim_siggen | B15 | wired 10-12 | 15 passed；0.5dB 量化+1ppm+SCPI 复用 | da76f24 |
| open_sim_analyzer | B15 | wired 10-12 | 13 passed；DPX+±1.5dB 确定性偏差 | e40bed3 |
| upconvert_with_image_rejection | B15 | wired 10-12 | 59 passed；公式(2)+镜像+杂散 | 2069ccf |
| open_sim_mixer | B15 | wired 10-12 | 14 passed；13G 链+beyond_model+IQ 搬移 | 44b6d49 |
| open_sim_emi_receiver | B15 | wired 10-12 | 13 passed；三检波+CISPR 声明 | f7a5302 |
| open_sim_attenuator | B15 | wired 10-12 | 20 passed；0.25 网格+真衰减数学 | 0579c65 |
| make_disclaimer_block | B16 | wired 10-12 | 12 passed；三场景统一声明源 | ca121ba |
| run_emc_conduction_sim | B16 | wired 10-12 | 10 passed；LISN 模拟+dbuv+margin | eba4e8b |
| run_emc_radiation_sim | B16 | wired 10-12 | 8 passed；谱+补偿+洁净度 | f969249 |
| plan_frequency_sweep | B16 | wired 10-12 | 27 passed；双刻度+CISPR 频段 | 897ec62 |
| run_emc_sweep | B16 | wired 10-12 | 9 passed；点表编排+spurious 标记 | 002e308 |
| locate_ledger_row | B17 | wired 10-12 | 19 passed；边界正则+状态列解析 | 5963f4e |
| update_ledger | B17 | wired 10-12 | 17 passed；原子写+覆盖守卫 | da40f7d |
| count_comment_ratio | B17 | wired 10-12 | 14 passed；tokenize 注释+docstring | 629df88 |
| audit_ledger | B17 | wired 10-12 | 12 passed；死锚核验+注释率 | 1841af8 |
| validate_scenario_schema | B17 | wired 10-12 | 21 passed；七类白名单+域 | 957d0f2 |
| normalize_scenario | B17 | wired 10-12 | 9 passed；默认填充+归一+深拷贝 | 227b1a6 |
| load_scenario | B17 | wired 10-12 | 16 passed；校验→红线→规范化 | 3775208 |
| render_disclaimer_sections | B18 | wired 10-12 | 33 passed；基座+上下文+模拟段 | f4ac207 |
| assemble_frequency_plots | B18 | wired 10-12 | 15 passed；≥5 位+缺额如实 | d92fac9 |
| build_report | B18 | wired 10-12 | 17 passed；总装+缺项+PNG 复用 | e8b6f31 |
| extract_report_numbers | B18/B54 | wired 10-20 | tests/verify_report_traceability/test_extract_report_numbers.py → 39 passed；单位家族+科学计数+NFKC/去 Cf/减号同形/千分位 | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| verify_report_traceability | B18/B54 | wired 10-20 | tests/verify_report_traceability 178+build_report 68=246 passed；值篡改/行交换/删节/重复节/零宽伪装/代码块/HTML 块/行分隔符/伪造表/零宽数字/符号变体均 fail；存量 204 份：198 完整报告 pass+6 占位 unverifiable | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| create_console_app | B19/B64 | wired 10-21 | pytest tests/serve_console/test_create_console_app.py → 66 passed（新增 5：`/api/openapi.json`+`/openapi.json` 200 可解析+路径参数类型钉、schema 故障注入 5xx 隔离其他端点仍 200、AST 路由注解不变式、点号 stem 不出卡+GET/PUT/DELETE 全 400 零命中、双后缀 GET/PUT/DELETE 一致）；`pytest -k openapi` → 3 passed；变异自证 A（`-> "_JSONResponse"`）/B（`name: "int"`）均红；tests/serve_console → 111 passed | 62dd743；修订轮 a7a1a33 |
| serve_console | B19 | wired 10-12 | 25 passed；dry_run+延迟 uvicorn | 24c66e8 |
| build_scenario_cards | B19/B64 | wired 10-21 | pytest tests/render_console_pages/test_build_scenario_cards.py → 15 passed（+1：点号 a.b/首尾空白/..yaml 过滤不出卡、非 str 路径仍出 error 卡）；变异 D（过滤放宽）3 用例即红 | 62dd743；修订轮 a7a1a33 |
| render_console_pages | B60 | wired 10-20 | pytest tests/render_console_pages → 44 passed（含新增静态接线+2 向空态）；-k "console_pages_e2e or scenario_editor_e2e" → 16 passed（新增空态→建卡启动→删除→再建全链路）；调用点 serve_console.py:365 | 85818a5 |
| measure_refresh_latency | B19 | wired 10-12 | 8 passed；配对分位+pending | d6d4c07 |
| trigger_emergency_stop | B19 | wired 10-12 | 7 passed；先停发射+永不抛 | 315fd8f |
| push_realtime_kpi | B19 | wired 10-12 | 14 passed；广播+环形+降频 | 1344453 |
| map_per_to_injection | B20 | wired 10-12 | 16 组；饱和+分段线性 | ff9881c |
| bridge_to_sitl | B20 | wired 10-12 | 16 组；dry_run+缺库不抛 | 970c125 |
| fallback_fixed_strategy | B20 | wired 10-12 | 13 组；GB 计划联动 | 27ee377 |
| run_rl_policy | B20 | wired 10-12 | 13 组；Q-learning+回退 | 91bba33 |
| run_rff_pipeline | B20 | wired 10-12 | 7 组；端到端 F1 1.0 | 2b3917e |
| execute_scenario | B21 | wired 10-12 | 18 passed；四类型分派 | 471e6bb |
| run_demo | B21 | wired 10-12 | 23 passed；CLI 总装（--demo 口径后经 1478365 改为中段失效触发 exit 1=核心产出演示，终检道②-B 实测锚定） | 857f436 |

<!-- 演进周期追加（2026-10-13，域二十 25 函数） -->
| render_console_navigation | B23 | wired 10-13 | pytest tests/localize_console_assets/test_render_console_navigation.py → 41 passed；调用点 render_console_pages.py:345；存量 108 passed 无回归 | b72b261 |
| mount_console_extensions | B23 | wired 10-13 | pytest tests/localize_console_assets/test_mount_console_extensions.py → 14 passed；接线 create_console_app.py:471；vendor 路由 200/157924B；全套件 2972 绿 | d7000fc |
| localize_console_assets | B23 | wired 10-13 | pytest -k console_offline → 57 passed（含三旁路+N1 四形态拒收）；-k console_pages_e2e → 8 passed（断网真装载 window.Vue）；装配 serve_console.py:209；全套件 3028 零回归 | 401ccd8 |
| render_triple_stream_charts | B24 | wired 10-13 | pytest tests/stream_realtime_console/test_render_triple_stream_charts.py → 27 passed；调用点 stream_realtime_console.py:40/521（装配助手经手）；帧协议四型+断线横幅+skip 计数+window 计数钩 | a794e50 |
| stream_realtime_console | B24 | wired 10-13 | pytest tests/stream_realtime_console/test_stream_realtime_console.py → 22 passed；-k realtime_streams_e2e → 2 passed（真 sim 运行帧到达浏览器）；挂载 serve_console.py:167；全套件 3093；C1 修复后 stop 容器贯通 run_scenario(stop=)（backend 写回+档间协作检查）；I3 延迟方向铆 n_clock_skew==0 | 962e9f8 |
| harden_emergency_stop | B24 | wired 10-13 | -k emergency_stop → 26 passed（含真运行急停 e2e：4.53s 提前终止/3 档/帧冻结）；委托 create_console_app.py:446；顺序断言停发射先于旗置位；C1 修复后生产接线真停 | 6c90e2b |
| edit_scenario_ui | B58 | wired 10-20 | pytest tests/edit_scenario_ui → 17 passed（11 单测+4 e2e：原文载入逐字/多频段表单保存被阻/单频段编辑保留 power_dbm·fs·bands·record/载入失败阻止表单保存/新建路径仍可用）；注入 serve_console.py:370 | 8c6a4c8 |
| render_report_html | B25 | wired 10-14 | pytest tests/serve_run_artifacts/test_render_report_html.py → 52 passed（含 XSS 消毒 20 形态+全链回归，C-1 修复后）；调用点 serve_run_artifacts.py:191；plots 引用改端点+零外链三路断言 | 95cfe63 |
| serve_run_artifacts | B66 | wired 10-28 | pytest tests/serve_run_artifacts → 102 passed（含 test_reverify_report 8：未改动 passed/手改点名/404 标记/unverifiable 六键/只读 mtime 字节零变化+wired 映射；-k report_view → 2 passed 含 reverify 按钮 e2e 真跑翻红点名）；注册 mount_console_extensions R125 块 POST /api/runs/{run_id}/reverify | f7dcd91 |
| _reverify_report | B66 | wired 10-28 | pytest tests/serve_run_artifacts/test_reverify_report.py → 8 passed（ValueError 族→unverifiable 六键不 500；NotFound 标记 404）；调用点 mount_console_extensions reverify 路由（请求期延迟 import）；报告页按钮消费 report_view_area | f7dcd91 |
| list_run_summaries | B25 | wired 10-14 | pytest tests/list_run_summaries/ → 13 passed（+e2e 3）；-k report_center_e2e → 3 passed（真跑两轮列表+钻取）；端点 mount_console_extensions R61 块+run-list 页区 | ad9eb38 |
| view_failure_comparison | B25 | wired 10-14 | pytest -k boundary_view → 8 passed（通道修复后；含对比表/降级/结论）；端点 mount_console_extensions R62 块+comparison 页区 | 8148d85 |
| browse_dataset_library | B60 | wired 10-20 | pytest tests/browse_dataset_library → 29 passed（-k browse_dataset 同 24；含 178/120/58 规模夹具、四态过滤、旧口径矩阵、e2e 页脚/提示）；调用点 mount_console_extensions.py:382；页区注入 serve_console.py:410 | 85818a5 |
| build_replay_scenario | B26 | wired 10-14 | pytest → 12 passed（组装契约/声明红线全查/损坏拒）；调用点 launch_replay_run | d755baa |
| launch_replay_run | B26 | wired 10-14 | pytest tests/launch_replay_run/ → 21 passed；-k replay_run → 21 passed（录制→回放 exit 0 端到端含浏览器链）；挂载 mount_console_extensions.py:428；全套件 3296 | 9dc39e3 |
| launch_classifier_training | B27/B56 | wired 10-20 | pytest tests/launch_classifier_training → 14 passed（+2：⑥b 不传 out_path 产物落全局 fn_work/models（隔离锚 tmp，两 cwd 无关）+list 缺省同目录可见/⑥c 显式 out_path 不覆写；端点 ⑦⑨ 改全局锚闭环——models_dir 指隔离全局目录）；out_path 缺省注入 resolve_models_dir | 086e6ab |
| view_cv_evaluation | B27 | wired 10-14 | -k ai_eval_view → 10 passed（矩阵/Macro-F1/三旗标/警告回显/EvalError 400）；端点 mount R66 块+eval 页区 | 6097ba7 |
| infer_style_entry | B27/B56 | wired 10-20 | pytest tests/infer_style_entry → 15 passed（+2：②b 全局 fn_work/models 回落在位即用+②c run 自带 models/ 仍优先——predict_style model 参数捕获判据；②⑪ 改隔离锚确定性）；_default_model_fallback 回落序 run→全局，端点注入块移除归函数本体 | 086e6ab |
| demo_emc_flows | B28 | wired 10-14 | -k emc_view → 10 passed（三流程真跑+声明+越域标注+端点）；改造点 execute_scenario emc_flow 分派+4 回归 | 7c6eb8d |
| demo_instrument_panels | B28 | wired 10-14 | -k instruments_view → 10 passed（五仪表周期+超域+VISA+端点）；端点 mount R69 块 | 7c6eb8d |
| view_calibration_status | B29 | wired 10-14 | -k calibration_view → 8 passed（三件状态/占位如实/演示三分支/真实表零写）；端点 mount R70 块+calibration 页区 | af44c40 |
| view_ledger_audit | B29 | wired 10-14 | -k ledger_audit_view → 7 passed（明细/锚点清单/注释率/仓库根锚定/只读）；端点 mount R71 块+audit 页区 | af44c40 |
| demo_sitl_bridge | B30 | wired 10-14 | -k sitl_view → 6 passed（dry_run 映射+缺席标注+无台阶拒）；端点 mount R72 块+sitl 页区 | 106a19a |
| demo_rl_policy | B30 | wired 10-14 | -k rl_view → 7 passed（冒烟一轮+回退分支+rounds 域拒）；端点 mount R73 块+rl 页区 | 106a19a |
| demo_rff_pipeline | B30 | wired 10-14 | -k rff_view → 7 passed（四阶段+产物+拒跑）；端点 mount R74 块+rff 页区 | 106a19a |
| audit_responsibility_alignment | B31 | wired 10-14 | -k responsibility_alignment → 6 passed（七对账项+锚点交叉+漏登检出）；责任文档回登记×4+资产件注随批落地 | 146d04d |
| check_demo_manual | B32 | wired 10-14 | pytest tests/check_demo_manual/ → 7 passed+1 skipped（四断言族全绿+真手册冒烟 skip 待手册成型）；-k demo_manual_check → smoke 用例消费面在位 | 87623e4 |
| seed_preset_scenarios | B32 | wired 10-14 | pytest tests/prepare_demo_assets/test_seed_preset_scenarios.py → 7 passed（7 模板全过 load_scenario+冲突/覆盖/不可写）；调用点 prepare_demo_assets.py:88 | 433e43e |
| prewarm_demo_runs | B32 | wired 10-14 | pytest tests/prepare_demo_assets/test_prewarm_demo_runs.py → 5 passed（exit0/1 登记+exit2 中止不吞错+计数）；调用点 prepare_demo_assets.py:105 | e986122 |
| prepare_demo_assets | B32 | wired 10-14 | pytest tests/prepare_demo_assets/ → 19 passed；顶层实跑临时目录 written=7+prewarm[0,0,1]+checklist12/16+env 四键；幂等 refused=7 | d7ffabc |
| compose_esp32_frame | B33 | wired 10-14 | pytest tests/drive_esp32_link/test_compose_esp32_frame.py → 37 passed（往返/NA/非法族/golden 锁格式）；host 等价消费面 | 9243754 |
| encode_esp32_frame | B33 | wired 10-14 | tests/firmware_esp32/test_host_equivalence.py → 2 passed（g++ harness 与 Python compose 逐字节一致+NA 钳制）；调用点 tasks.cpp:185 | 9243754 |
| udp_stream_task | B33 | wired 10-14 | pio run -e tx → SUCCESS（编译级，规约口径；真机联调随 R87）；main.cpp 角色调用 | 9243754 |
| kpi_report_task | B33 | wired 10-14 | pio run -e rx → SUCCESS；缺口/重复/回绕口径在 README 声明；main.cpp 角色调用 | 9243754 |
| esp32_wifi_firmware | B33 | wired 10-14 | pio run → tx/rx 2 succeeded；tests/firmware_esp32/test_firmware_layout.py → 2 passed；README 构建/烧录在册 | 9243754 |
| compose_nrf24_frame | B34 | wired 10-14 | pytest tests/drive_nrf24_link/test_compose_nrf24_frame.py → 31 passed（往返/rpd 两态/非法族/golden/全可解析）；host 等价消费 | ea14f48(实现随批)+d430d65(进位) |
| encode_nrf24_frame | B34 | wired 10-14 | tests/firmware_nrf24/test_nrf24_host_equivalence.py → 2 passed（g++ harness 逐字节一致）；调用点 tasks.cpp:194 | ea14f48(实现随批)+d430d65(进位) |
| esb_traffic_task | B34 | wired 10-14 | pio run -e reporter → SUCCESS（编译级；真机联调随 R87）；main.cpp 角色调用 | ea14f48(实现随批)+d430d65(进位) |
| counter_report_task | B34 | wired 10-14 | pio run -e reporter → SUCCESS；ARC 按包直读/PLOS 差分累计口径 README 声明 | ea14f48(实现随批)+d430d65(进位) |
| nrf24_link_firmware | B34 | wired 10-14 | pio run → reporter/peer 2 succeeded（RF24 1.6.2）；test_nrf24_firmware_layout → 3 passed；README 引脚表/构建烧录在册 | ea14f48(实现随批)+d430d65(进位) |
| normalize_monitor_block | B61 | wired 10-20 | pytest tests/shared/test_normalize_monitor_block.py → 9 passed（B210 device_ts 门控/只盖一次/block_index/device_ts 保留/replay 逐字节不变）；调用点 record_run_streams._as_monitor_block + tap _pull_tick/采集线程 | 555e4ff |
| _pull_tick | B44 | wired 10-15 | pytest tests/tap_tx_window_blocks → 20 passed（归一盖戳/空读/异常透传/max_blocks 透传/非list容错 5 例）；调用点 _make_tick_dwell_cb 闭包内 | 25e3388 收编 |
| check_demo_manual | B43 | wired 10-15 | 契约 v2 24 用例（三件套/防回潮/总章完整性/围栏注释防误报迁移）；真实手册八键全绿 | d7b8d6f |
| prepare_demo_assets | B43 | wired 10-15 | 19 passed；报告 checklist=18 项单列（序同手册 0.1）；全套件 3591 零失败时点实证 | d7b8d6f |
| _make_tick_dwell_cb | B61 | wired 10-20 | pytest tests/tap_tx_window_blocks → 30 passed（分片/停检/保底/域拒绝 + B210 dwell 零拉取/b210 装配 close 等）；产出=tap 装配、消费=run_power_ladder dwell_cb | 555e4ff |
| tap_tx_window_blocks | B61 | wired 10-20 | pytest tests/tap_tx_window_blocks → 30 passed（白名单/装配/线程异常重抛/到顶注记/join 超时/close 幂等）；sim_delivery 10 passed 零回归；调用点 execute_gb42590_protocol.py:745 装配、:818 close | 555e4ff |
| _emc_conduction_md | B45 | wired 10-15 | pytest tests/render_emc_flow_section → 11 passed（全要素/缺项/三态/消毒 4 例）；分派=render_emc_flow_section | bafa338 收编 |
| _emc_radiation_md | B45 | wired 10-15 | 同上（谱表有界/洁净度/补偿 4 例） | bafa338 收编 |
| _emc_sweep_md | B45 | wired 10-15 | 同上（点表/spurious/超限 3 例） | bafa338 收编 |
| render_emc_flow_section | B45 | wired 10-15 | pytest tests/render_emc_flow_section → 11 passed+tests/build_report → 60 passed（四形状分支含缺项回归）；调用点 build_report.py:461 | bafa338 |
| spectral_template_match | B47 | wired 10-15 | pytest tests/shared/test_spectral_template_match.py → 8 passed；调用点 predict_style.py:577（_template_classify）+make_predict_style_callbacks.py:28（B48 桩 docstring 引用，实现在 B48） | 0d0cdfe+回补 |
| _signal_features | B47 | wired 10-15 | pytest tests/predict_style → 61 passed（13 键契约/特征值/gate 自洽/等价锚）；调用点=_classify_dummy 改造体全段+段内两处 | 77afff5+回补 |
| _extract_gate_segments | B47 | wired 10-15 | pytest tests/predict_style → 61 passed（连通段 9 例）；调用点=_classify_dummy 改造体 | 447ed3a+回补 |
| _rule_decision | B47 | wired 10-15 | pytest tests/predict_style → 61 passed（六规则+等价锚）；调用点=_classify_dummy 改造体全段+段内两处 | b048e56+回补 |
| _template_classify | B47 | wired 10-15 | pytest tests/predict_style → 67 passed（模板命中/未校准标注/透传/值等价锚 5 例）；调用点 _predict_one 模板路分流 | 1bb61cd+回补 |
| _classify_dummy | B47 | wired 10-15 | pytest tests/predict_style → 61 passed（阶梯 tone→tone@0.943 旧实现 pulse@0.79 R91 核心断言/段内噪声/两层门控兜底/连续零扩键/短脉冲维持/判别负例锚⑦ 两档几何）+sim_delivery 8+infer_style 13；调用点 _predict_one 存量 | 8013afd |
| _predict_one | B47 | wired 10-15 | pytest tests/predict_style → 67 passed（模板/规则分流/形状回退+note/门控录音 gated 三键/train_classifier 产物形态模板路+指纹/train_meta 不入哈希 6 例）+train_classifier+infer_style_entry+sim_delivery 四族 64 绿；调用点 predict_style 两处（单源+批量） | f2b6913 |
| predict_style | B47 | wired 10-15 | R91 sim_delivery 识别器级族：六样式硬判全对（tone 0.943/sweep 0.700/chirp 0.750/bandlimited_noise 0.837/partial_band 0.550/pulse 0.901 兜底）+composite 弱判；R92 全链六类全对（合成 18 段→类均值模板→新种子测试段模板路 conf 1.000）；顶层实跑阶梯 tone→tone+gated 键；调用面 build_report/infer_style_entry；全套件 3684 绿 | 263c506 |
| make_predict_style_callbacks | B48 | wired 10-16 | pytest tests/grouped_cv_evaluate → 53 passed（同源锚/窄化/集成锚等 6 例）；调用点 view_cv_evaluation 默认注入+tests 显式注入 | 3964f65+回补 |
| grouped_cv_evaluate | B48 | wired 10-16 | pytest tests/grouped_cv_evaluate → 53 passed（缺省 intrinsic_dummy 锚/aligned_template+对齐回调 macro_f1==1.0 矩阵全对角/类型先拒 3 例；既有键集合契约测试按 B14 先例同步第 9 键）+view_cv/train_classifier 族 106 绿；调用面=view_cv_evaluation.py:24+run_rff_pipeline.py:37（responsibility 旧块「train_classifier 训练后评测」为 c1 期失准——train_classifier 只产模型，勘误注记） | 5b88d6b |
| view_cv_evaluation | B27/B48/B56 | wired 10-20 | pytest tests/view_cv_evaluation → 17 passed（+1：②b model_path 缺省 None→全局 fn_work/models/style_classifier.json（隔离锚 tmp）model_exists=True+显式传参口径不变）；端点 /api/ai/evaluate model_path 可省（缺省全局） | 086e6ab |
| prepare_demo_assets | B46 | wired 10-15 | 19 passed；报告 checklist=19 项（9a/9b 转接线细分）；下标锚位移同步 | c7e4369 |
| prepare_demo_assets | B49 | wired 10-16 | 21 passed（交付形态新用例 conflicts=7+prewarm 非空+七场景字节不变 / ② ②b 按新契约改写：冲突照列且预跑照常 / 七键契约无 refused_conflicts）；顶层实跑双口径：仓内形态 conflicts=7+prewarm 9 轮+场景字节不变、空临时目录 written=7+prewarm 9 轮照旧 | 0e77e83 |
| get_tx_gain | B50 | wired 10-17 | pytest tests/open_b210_backend/ -k get_tx_gain → 8 passed（mock UHD set(60)→回读 60.0/跟踪回退/异常透传非包装/bool 非数值拒/注册表反射链：_METHOD_NAMES 五名+_OPTIONAL_METHOD_NAMES 词汇表+契约直核+四名子集+lookup 取回）；调用点=set_channel_attenuation._dispatch_backend 的 getattr 鸭子探测（B51 消费）；register_backend 词汇表扩名=Ruling B50① | 22982f2 |
| resolve_base_tx_gain | B51 | wired 10-17 | pytest tests/shared/test_resolve_base_tx_gain.py → 10 passed（缺省锚 60.0/钩子 70→70/80.5·0·-1·NaN·inf 全拒/边界 80 合法/sim·replay 零引用纯扫描/纯函数两次同值）；调用点=set_channel_attenuation.py+run_demo.py 双消费（B51 落） | be727a0 | 
| _dispatch_backend | B51 | wired 10-17 | pytest -k b210_gain_mapping → 10 passed（六档增益 30/40/45/50/55/60 逐档对拍+step0 粗档超射 achieved=30/residual=−5/事件一致 via=tx_gain/地板 70→下发 0·partial·achieved=60/sim 形态逐字节保留·unknown_gain 保留〔三证：B51 范围 open_sim_backend 零 diff+tests/open_sim_backend 42 绿+sim 实跑事件 unknown_gain 在位——原 md5 引用不可复现已撤回，批表勘误〕/M3 集成两路/基准 monkeypatch 55→下发 20+ValueError 透传）+attenuation 70+ladder 73 绿；M1/M2 收敛落 set_tx_gain·get_tx_gain（回读形状/有限性 6 新例）；语义替换致 4 旧用例随口径改写（批表申报行） | 22b84f2 |
| validate_scenario_schema | B51 | wired 10-17 | tests/load_scenario → 135 passed（3 新：合法过含越界 95 与数字 str 宽容/非法形状 9 例拒/未知键+近形键仍拒）；_KNOWN_KEYS 63→64 键，audit 对账针同步（responsibility R1 块快速通道注记+audit 期望 64） | 338a10a |
| run_demo | B51/B54 | wired 10-20 | test_tx_gain_passthrough → 12 passed；tests/run_demo → 109 passed（新增时序行为级：verify 调用时 result.json 已含 scenario_result；异常路径六键）；sim 工厂消费 tx_gain_db 零扰动口径不变 | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| _verify_traceability | B54 | wired 10-20 | tests/run_demo → 109 passed（后置时序回调断言/异常六键/绝不反杀）；调用点 _execute_pipeline | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| _dispatch_backend | B52 | wired 10-17 | pytest -k attenuation_truthful → 4 passed（六档事件双列 tx_gain_db=60−achieved 逐档+coarse_semantics=gain_budget+applied_via='tx_gain' 入事件体（I1 承接）/地板 70→tx_gain_db=0·partial/sim 形态事件键集硬编码零变化反断言/形态① applied_via 对称入体）+attenuation 74 绿（4 处旧键集断言随 R97 语义改写——第六文件主会话追认，见批表申报） | 9321127 |
| build_report | B52/B54/B56 | wired 10-20 | pytest tests/build_report → 69 passed（+1：⑤b 无 run_dir/models 但全局 fn_work/models 在位（隔离锚 tmp）→识别段真识别不标「无模型」缺项；⑤⑬ 改隔离锚确定性）；_style_md 候选序 run_dir/models→resolve_models_dir 全局，失效节渲染（B54）零改动 | 086e6ab |
| render_failure_section | B54 | wired 10-20 | tests/verify_report_traceability + tests/build_report → 246 passed（多/单/全 unknown/空四形）；build_report 与 verifier 两侧逐字一致；调用点 build_report._failure_md / verifier 重生成 | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| build_recording_facts | B55 | wired 10-19 | tests/shared/test_build_recording_facts.py → 36 passed；调用点 record_run_streams._recording_ctx | a21eab9 |
| resolve_models_dir | B56 | wired 10-20 | pytest tests/shared/test_resolve_models_dir.py → 5 passed（缺省锚=仓库根/fn_work/models 绝对 Path/仓库根与 fn_work 两 cwd 同值/repo_root 覆盖 str·Path 同值/多层目录自动建幂等/根被文件占→NotADirectoryError 透传）；调用点 launch_classifier_training+list_model_files+infer_style_entry+view_cv_evaluation+build_report 五消费（mount 端点经 launch 模块命名空间同缝） | 086e6ab |
| list_model_files | B56 | wired 10-20 | pytest tests/launch_classifier_training -k "model_listing or out_path" → 3 passed（⑥ 显式目录+损坏 labels=None/⑥b 缺省 None=全局目录可见/⑥c 显式 out_path 不覆写）；models_root 缺省 None→resolve_models_dir 全局 fn_work/models；调用点 mount /api/ai/models | 086e6ab |
| _apply_fixed_attenuation_baseline | B57 | wired 10-20 | tests/run_demo/test_fixed_attenuation_baseline.py → 16 passed（分形态：程控衰减器 set_attenuation(值) 一次+applied_via / B210·sim·无后端 overlay_only 记账叠加 / 零基线 zero_baseline 不触硬件 / 值域 0–50 等号通过·bool·str·NaN 拒 7 例 / run_scenario 接线：atten_db=10 阶梯首档请求 35+事件列 fixed_atten_db=10·attenuation_baseline 事件在册 / 缺省 0 不扰（请求 25 不变·列带 0）/ 越界 exit 2 两例）；调用点 run_demo._execute_stage 编排前 | 4bc19ff |
| execute_scenario | B57/B67 | wired 10-20 | tests/run_demo/test_execute_scenario.py → 31 passed（+4 R108：sim 每档重开三档 n=4 恒供+judge_per_mean 0.0/0.4/1.0 随 loss 单调不再全 0+jsr=loss−l0 注记 link_budget_from_loss / 100m 计划级 skip 不变 / 显式 sim_events 共享单开耗尽如实 3/0 / R109 基线 15 叠加后 55dB 档 insufficient(attenuation_unreachable)+可达档事件带基线列；2 处旧断言随 R108 语义改写：DISTANCE_RESULT_KEYS 增 insufficient_count、低#3 缩域事件 skipped→insufficient）；调用点 run_demo._execute_stage | 4bc19ff；B67 66a0274 |
| _run_distance | B57/B67 | wired 10-20 | 上游覆盖: execute_scenario（tests/run_demo/test_execute_scenario.py → 31 passed）；实现选择=每档重开（docstring 登记：容量 ceil(min_samples/spe) 恰供、跳档不漂移、仿真钟每档归零）；dispatch 级 AttenuationError→insufficient(attenuation_unreachable)、源耗尽→insufficient(source_exhausted)、计划级仍 skipped；分派点 execute_scenario._DISPATCHERS["distance"] | 4bc19ff；B67 66a0274 |
| _assemble_distance_tx_window | B67 | wired 10-28 | 上游覆盖: _run_distance（tests/run_demo/test_distance_record_window_e2e.py → 4 passed 内容级 E2E+F1 标注窗断言③ 信号区覆盖>90%；变异撤销装配 2 红、撤销 F1 回贴断言③ 红）；调用点 execute_scenario._run_distance | 66a0274 |
| simulate_link_degradation | B57 | wired 10-20 | tests/simulate_link_degradation → 39 passed（+3：loss_db 第四级电平档 JSR=loss−l0（缺省 0）+注记 link_budget_from_loss+PER 随 loss 单调 / 自相对口径不消费 signal_power_db·优先级居末三档让位 / l0·loss 非有限数值拒）；调用点 execute_scenario._distance_sim_step_events 每档重开+gb/_open_dut_source 共享路 | 4bc19ff |
| run_demo | B57 | wired 10-20 | tests/run_demo → 129 passed（+16 fixed_atten 族；b21_mid2 距离真跑随 R108 改读每档重开供给仍三处留痕绿）；_execute_stage：编排前 _apply_fixed_attenuation_baseline→ctx["fixed_atten_db"]（0 也写）+>0 落 attenuation_baseline 事件；distance+sim 无显式 sim_events 不灌缺省池（采集阶段空流兜底） | 4bc19ff |
| set_channel_attenuation | B57 | wired 10-20 | pytest -k "fixed_atten or attenuation_truthful" → 21 passed（16+5）（tests/set_channel_attenuation 75 全绿=B52 键集反断言零扰动前提；叠加：请求=档位+基线后择档/achieved/residual/tx_gain 如实·事件与返回增 fixed_atten_db（键在场才有，0 也带）·target 形状域先于叠加显式拒防洗白·超域消息注明含基线）；调用点 run_power_ladder/execute_scenario（经 ctx 键通道） | 4bc19ff |
| _dispatch_backend | B57 | wired 10-20 | pytest -k attenuation_truthful → 5 passed（R97 六档/地板/键集钉住/sim 零变化/仪器 applied_via 全绿——基线在上游并入请求后四形态语义保持：tx_gain=基准−实达(含基线) 为正确语义；combo 的 fixed_atten_db 记账列经 dict(combo) 拷贝路径四形态透传进事件与返回）；调用点 set_channel_attenuation 步② | 4bc19ff |
| validate_scenario_schema | B57 | wired 10-20 | tests/load_scenario → 152 passed（+14：合法 0/50/12.5/int 过 / 越界 50.01·−1·51·−0.5 拒（exit 2 落点）/ bool·str·NaN·inf 形状拒 5 例 / 数字 str 宽容+normalize 数值化）；_KNOWN_KEYS 64→65 键，audit 对账针同步（responsibility R1 块快速通道注记+audit 期望 65） | 4bc19ff |
| read_scenario | B58/B64 | wired 10-20 | pytest tests/read_scenario → 19 passed（原文逐字/CRLF 不译/.yaml 优先+双后缀/空文件合法/缺失 FileNotFoundError/非法名 11 例/非 UTF-8 如实/PathLike）；调用点 create_console_app.py:444（GET 路由 439，404/500/400 映射）；tests/serve_console 95 passed（GET 原文+双后缀+损坏 500） | 8c6a4c8；修订轮 a7a1a33 |
| guard_scenario_update | B58 | wired 10-20 | pytest tests/guard_scenario_update → 24 passed（保留全字段过/新增键过/丢带与同数量换带拒/结构等价不误报/丢 components·tx_gain_db·judge_per_threshold·record·declarations 列键/allow_drop 显式放行且仍报丢失/解析或形状错点名侧别 7 例/非 str 3 例/非 bool 4 例）；调用点 create_console_app.py:509（PUT 路由 480，400 明细+allow_drop query/body）；tests/serve_console 95 passed（丢带列频段/丢键列键/allow_drop 放行/正常编辑保字段/缺失 404/损坏 400） | 8c6a4c8 |
| build_overview_area | B59 | wired 10-20 | pytest tests/build_overview_area → 10 passed（7 静态/装配：section run-overview+四块容器+四端点+零外链+无 innerHTML+overview 页注入/显式直通不注入+路由注册；3 e2e：四块非空且数字与 /api/ledger、/api/runs/summaries、/api/status/clock 一致+无记录 unavailable+单块 500 隔离）；注入 serve_console.py:500（overview 页） | 3dc410d |
| _render_backend_block | B59 | wired 10-20 | 上游覆盖: build_overview_area（tests/build_overview_area → 10 passed；端点 /api/status/backend 接线+unavailable 明示+单块 catch 自足）；调用点 build_overview_area | 3dc410d |
| _render_clock_block | B59 | wired 10-20 | 上游覆盖: build_overview_area（tests/build_overview_area → 10 passed；/api/status/clock 接线+来源口径「最近运行/实时」+不冒充实时）；调用点 build_overview_area | 3dc410d |
| _render_ledger_block | B59 | wired 10-20 | 上游覆盖: build_overview_area（tests/build_overview_area → 10 passed；/api/ledger done/total 原样透显不另算+available=false 如实）；调用点 build_overview_area | 3dc410d |
| _render_recent_runs_block | B59 | wired 10-20 | 上游覆盖: build_overview_area（tests/build_overview_area → 10 passed；/api/runs/summaries 首行=最近一轮+总轮数注明+状态/失效字段同源）；调用点 build_overview_area | 3dc410d |
| get_status_backend | B59 | wired 10-20 | pytest tests/get_status_backend → 8 passed（命中/无设备 unavailable/CLI 错误/矛盾态/探测异常/非 dict/端点形状两例；只读实证：探测命中时 open_b210_backend/open_sim_backend 零调用；复用 autodetect 的 probe_uhd_devices 读层）；调用点 mount_console_extensions.py:1159（R104 块） | 3dc410d |
| get_status_clock | B59 | wired 10-20 | pytest tests/get_status_clock → 12 passed（多 run 取最近/software=degraded/无记录/最新缺 clock_ref 不回溯/无 result/读失败/形状/实时解析/异常/端点三例）；调用点 mount_console_extensions.py:1195（R104 块） | 3dc410d |
| _filter_replayable_cards | B60 | wired 10-20 | pytest tests/browse_dataset_library → 29 passed（四态：成对非空/缺 data/空 data/缺 meta）；调用点 browse_dataset_library.py:529（候选条目→可回放+隐藏计数） | 85818a5 |
| _mark_legacy_recording | B60 | wired 10-20 | pytest tests/browse_dataset_library → 29 passed（旧口径矩阵：日期上界/显式元数据/能量阈值/未知不标）；调用点 browse_dataset_library.py:451（_card note） | 85818a5 |
| _start_b210_capture_thread | B61 | wired 10-20 | pytest tests/tap_tx_window_blocks → 30 passed（装配启动/read_samples(1)/归一/到顶 capture_capped/线程异常暂存）；调用点 tap_tx_window_blocks.py:85 | 555e4ff |
| _stop_capture_thread | B61 | wired 10-20 | pytest tests/tap_tx_window_blocks → 30 passed（close join/幂等/join 超时注记/错误槽重抛）；调用点 tap_tx_window_blocks.py:99（execute_gb42590_protocol.py:818 经 close） | 555e4ff |
| run_leakage_calibration | B62 | wired 10-20 | pytest tests/run_leakage_calibration → 11 passed（合成 IQ 两相位→表内容/点数/升序/不足+写表格式+频段超窗+sim 全链路）；CLI `python -m src.run_leakage_calibration`（b210/sim，缺省仓库锚定 leakage.json，不自动运行）；调用点 cli.py:main（tests/run_leakage_calibration 全链） | 9c1c55a |
| _capture_leakage_phase | B62 | wired 10-20 | 上游覆盖: run_leakage_calibration（tests/run_leakage_calibration → 11 passed；nfft 频轴/升序/tonal bin 功率可复算/phase+dwell 域拒）；调用点 run_leakage_calibration.py:457（off）/474（on） | 9c1c55a |
| _compute_coupling_db | B62 | wired 10-20 | pytest tests/run_leakage_calibration → 11 passed（差分/升序/频点不齐·重复·非有限拒）；调用点 run_leakage_calibration.py:499 | 9c1c55a |
| _write_leakage_table | B62 | wired 10-20 | 上游覆盖: run_leakage_calibration（tests/run_leakage_calibration → 11 passed；kind/status/points/units/table+meta/0 点 insufficient/目录报错/calibrate_leakage 回读）；调用点 run_leakage_calibration.py:531 | 9c1c55a |
| view_calibration_status | B62 | wired 10-20 | pytest tests/view_calibration_status → 10 passed（空 `{}` gain→ok/0 非待实测、_describe 边界、演示仅 gain 三分支+coverage、真实表零写、端点）；调用点 mount_console_extensions.py:934 | 9c1c55a |
| _describe_empty_gain_status | B62 | wired 10-20 | 上游覆盖: view_calibration_status（tests/view_calibration_status → 10 passed；placeholder/0 vs ok/0 vs ok/N vs error 不抛）；调用点 view_calibration_status.py:109/119 | 9c1c55a |
| _backfill_annotation_spans | B55 | wired 10-19 | tests/write_sigmf_recording/test_annotate_truth_labels.py → 83 passed（+2 F1：首档回贴覆盖前置块/首档越窗不回贴；块间 ts 与同 ts 两用例语义随 F1 进位）；distance E2E 断言 ③ 信号区覆盖>90%；调用点 write_sigmf_recording | f570853 |
| train_classifier | B63 | wired 10-20 | pytest tests/train_classifier → 44 passed（零匹配断"样本不足拒训：查询匹配 0 条"；全部既有训练/拒训/远程路径绿）；调用点 launch_classifier_training.py:207 | c61a4d0 |
| index_dataset | B63 | wired 10-20 | pytest tests/index_dataset → 37 passed（+1 `test_default_paths_are_cwd_relative_two_cwds`：仓库根→fn_work/dataset、fn_work 内→fn_work/fn_work/dataset；`_load_entries` 实参零 I/O）；调用点 train_classifier + browse_dataset_library.py:549 | c61a4d0 |
| check_demo_manual | B63 | wired 10-20 | pytest tests/check_demo_manual → 25 passed（+1 `test_demo_manual_r112_r115_anchors_present`：第 8 章命令/双后端耗时/第 5 章 sim/第 13 章决策行/第 17 章 rounds=2/第 9 章动态 register/裸模型 note/RFF 两文案/第 26 章口径）；调用点 tests 真实手册冒烟 | c61a4d0 |
| predict_style | B63 | wired 10-20 | pytest tests/predict_style → 75 passed（裸模型/空 weights 带"无模板数据…回退规则路"note；带模板无 note；既有模板/规则路全绿）；调用点 infer_style_entry.py:241 + build_report.py:336 | c61a4d0 |
| serve_console | B63/B64 | wired 10-21 | pytest tests/serve_console → 111 passed（+9：四态真实 socket 直测、半开走 serve_console 真实起服路径给"已被占用"不给"等待数秒"、/proc 不可读保守按占用、index 页两处装配内嵌不出卡、AST 路由注解不变式等）；基线 102 passed；B64 修订轮：混态+sock_diag 三用例（tests/serve_console → 142 passed） | 62dd743；修订轮 a7a1a33 |
| _port_in_use | B63/B64 | wired 10-21 | 上游覆盖: serve_console（tests/serve_console 111 passed；`-k "port or half_open"` → 15 passed：free/真 TIME_WAIT/半开带复用/活动监听四态真实 socket 逐一构造；变异 C 改回旧口径即红）；调用点 serve_console.py:616 | 62dd743；修订轮 a7a1a33 |
| demo_rff_pipeline | B63 | wired 10-20 | pytest tests/demo_rff_pipeline → 8 passed（零匹配→"查询零匹配拒跑"+原文；样本不足→"有效样本不足拒跑（min_samples 门槛）"+阈值；两文案互斥）；调用点 mount_console_extensions.py:1135 | c61a4d0 |
| set_channel_attenuation | B63 | wired 10-20 | pytest tests/set_channel_attenuation → 75 passed（返回含 target_db=请求值；事件键集不变）+ tests/run_demo/test_execute_scenario.py → 31 passed（distance KPI/事件 target_db=20/40、R109 叠加=35）；调用点 run_power_ladder.py:161 + execute_scenario.py:332 | c61a4d0 |
| run_power_ladder | B63 | wired 10-20 | pytest tests/run_power_ladder → 77 passed（power_step target_db 仍为负值名义档位；executed/事件逐档绿）；调用点 execute_gb42590_protocol.py:804 | c61a4d0 |
| run_power_ladder | B66 | wired 10-28 | pytest tests/run_power_ladder → 81 passed（+4：六形态精确 set==16/17/17/14/13/14 含 fixed_atten_db、条件键锚定、sim 反断言（无 applied_via/tx_gain_db 等六缺席键）、变异自证删键/加杂键必红；源级变异 fixed_atten_db 摘除→4 红）；调用点 execute_gb42590_protocol.py:804（另 execute_scenario.py:468） | f7dcd91 |
| build_dataset_area | B65 | wired 10-28 | pytest tests/browse_dataset_library → 32 passed（+2：Playwright e2e 非法 2026-10-19→「必须为 8 位数字日期」原文上屏+合法 20261016→过滤正常；页区资产 detailText/detail.error/err.detailShown 断言）；变异撤解析→e2e 红；注入 serve_console.py data 页 | d0e8277 |
| build_rff_pipeline_area | B65 | wired 10-28 | pytest tests/demo_rff_pipeline → 9 passed（+1：页区资产 detail 解析断言）+ Playwright e2e（tests/demo_emc_flows/test_forms_error_e2e.py：空数据集 400 拒跑→「[params] 数据不足拒训…」原文上屏）；变异撤解析→e2e 红 | d0e8277 |
| build_emc_area | B65 | wired 10-28 | pytest tests/demo_emc_flows → 23 passed（+3：run.error 仅失败态携带/页区资产断言/真装配未知键→validation_failed 原文上行）+ Playwright e2e（注入未知键→「未知键 bogus_key_r118」原文上屏）；变异撤三文件→e2e+单测 5 用例红 | d0e8277 |
| validate_scenario_schema | R130 快速通道/B71 | wired 10-29 | pytest tests/load_scenario → 154 passed（+2 record_max_blocks 合法/拒收；此前档 152 计数随 B71 回填勘正） | 455aa7f |
| run_demo | R130 快速通道/B71 | wired 10-29 | pytest tests/run_demo → 137 passed（+2 record_max_blocks 钳位 e2e+拒收；含 B67 期累积回填勘正；变异撤透传→钳位红、撤 schema 拒收→拒收红）；guard 提交 455aa7f | 455aa7f |
| _classify_link_lines | B68 | wired 10-29 | 自有单测 pytest tests/probe_serial_ports/test__classify_link_lines.py → 11 passed（esp/nrf 判属、状态行混排跳过、坏校验和不硬判、空输入、行尾容忍原样、非文本吞；修订轮 +2：bytes 帧跳过不判属、Evil __str__ 不逃逸——非 str 卫〔对抗 F2/F3〕）；上游调用点 probe_serial_ports.py（逐口判属） | 50d69b9+修订 |
| probe_serial_ports | B68 | wired 10-29 | 自有单测 pytest tests/probe_serial_ports → 30 passed（含叶 11：两口判属+证据原样/键序缺省/no_frames vs no_match/参数违例/serial 源 open_error 隔离；修订轮 +9：读期异常隔离 read_error+已收行留档〔D3〕、open_error 两分支断言区分〔B2〕、read_timeout_s 非有限/非数值+max_lines bool 拒收〔A4〕）；顶层实跑 lines 源演示判属；**B69 真机实跑**：USB0→nrf24/frame_match（NRF 帧流）+USB1 接收板状态行定性；B69 现场附带修复×2（a538e0e 听窗 deadline 分块承载防无换行洪泛、678e84f 非侵入打开 rts/dtr=False 防自动复位电路）→模块 32 passed、全量 4317 passed/0 failed；调用方=B1 现场探测动作（已实跑）+自有单测 | 79f7c0b+修订+a538e0e+678e84f |
| _extract_evidence_command | B73 | wired 11-01 | 13 passed（裸串/单引号/双引号三形态+单引号转义还原+不闭合双族+非 bash -c 原样四族用例）；顶层 replay_ledger_evidence 调用（R133 叶） | 4485c12 |
| replay_ledger_evidence | B73 | wired 11-01 | 35 passed（定位/分离宣称/重放/bashism 执行/dry_run/CLI 八族）；B72 节 13 行首战重放分类=6 绿+7 时点红（明细落档 实施-B73重放首战-20261101.txt）；叶 _extract_evidence_command | b91273c |
| _emission_absent | B78/B81 | wired 11-07 | pytest tests/predict_style/test__emission_absent.py → 6 passed（正负五面+契约：纯底噪 True/B81 形态+8dB/5% 回归锁 False/强平稳 False/弱平稳 True/缺键/空 iq） | 5db1b54+567da69 |
| build_track_scalars | B79 | wired 11-06 | pytest tests/shared/test_build_track_scalars.py → 4 passed（单向扫/折返扫构造对+与 _signal_features 值等价锚+形状拒） | 本批 commit |
| build_joint_feature | B79/B82 | wired 11-07 | pytest tests/shared/test_build_joint_feature.py → 6 passed（含平移+动态双不变量断言封 min-max 变异）（拼接次序+尺度+NaN/inf 拒+长度+形状透传） | 本批 commit |
| _signal_features | B79 | wired 11-06 | pytest tests/predict_style → 既有特征测试族零回归（等价锚 tests/shared 4 passed） | 本批 commit |
| _scoped_profile | B79 | wired 11-06 | pytest tests/train_classifier → 维度断言随新口径（35）+gated/连续模板 cos 同源锚 | 本批 commit |
| _predict_one | B79 | wired 11-06 | R142 判别对 3 passed（联合判对各对+尾键承载真信息锚〔F2 硬化〕+不劣化锚；前提修正 Ruling：真同构构造对合成域不可达——三次构造谱 RMS 差 5.8–34.3dB 实测，"相近"分量由 b 级真机承载）+六模块 377 passed | 本批 commit |
| _from_sigmf | B78 | wired 11-06 | pytest tests/predict_style/ → 76 passed 1 skipped（+1 R140 多块用例两面断言：发射段在块 1→tone+摘要 #blocks[2/、纯底噪单块对照→非 tone） | 本批 commit |
| _predict_one | B78 | wired 11-06 | a 级复核 B71 三条实跑：sweep→no_signal✔/chirp→chirp(0.601)✔ 机制真变对（gated=True/130 段发射样本谱）/tone→chirp 存量限界如实归因（Ruling 改判移交 b 级）；tests/predict_style 83 passed（3 例旧断言随拒识语义如实改写+对抗 F1 修复锁非 gated 单次计算断言+F8 三位置不变性用例；摘要 #blocks[块数/总样本数] 语义注） | 本批 commit |
| create_console_app | B83 | wired 11-07 | pytest tests/serve_console → 145 passed（+3 R146 参数族+1 offset 越尾〔B83 门 F5 勘正：原记 144 系 off-by-one〕：缺省/翻页拼接/q 过滤+三族 400 field）+旧断言随五键如实改写；TestClient 实跑 limit=5 五键在位 | 本批 commit |
| render_console_pages | B83 | wired 11-07 | e2e tests/render_console_pages/test_r147_runs_pagination_e2e.py → 1 passed（默认 20/翻页 21–25/搜索共1条/清空恢复共25）+模块 46 passed〔F5 勘正〕 | 本批 commit |
| run_list_area | B83 | wired 11-07 | e2e test_r148_runlist_narrow_e2e → 1 passed（默认 20/翻页 5 行/搜索 1 行/查看报告零回归）+report_view_e2e 2 passed（主路径+reverify）+list_run_summaries 模块绿 | 本批 commit |
| report_view_area | B83 | wired 11-07 | tests/serve_run_artifacts → 103 passed（含 view e2e 双例零回归）〔F5 勘正〕 | 本批 commit |
| dataset_area | B83 | wired 11-07 | e2e test_r149_card_pagination_e2e → 1 passed（20 张/翻页 5 张/搜索 1 张/footer"另有 3 条"并存）+模块 33 passed（旧"共 1 /"断言随分页文案如实改写）〔F5 勘正〕 | 本批 commit |
| comparison_area | B83 | wired 11-07 | e2e test_r150_crosspage_check_e2e → 1 passed（勾选翻页往返仍在+已勾选披露+对比按钮消费） | 本批 commit |
| train_classifier | B84 | wired 11-09 | pytest tests/train_classifier → 53 passed（6 新：缺省推导 sim/b210/无键三向 tmp 注入+meta.domain 返回与产物双断言+跨域正负+真机哈希前后零变）；wired 实跑 sim query→缺省落 style_classifier_sim.json/domain=sim/57 条/真机域零写 | 本批 commit |
| launch_classifier_training | B84 | wired 11-09 | pytest tests/launch_classifier_training → 15 passed（⑥d 服务级 sim query 产物落 sim 域文件+⑥b/⑥c 存量零改写）；调用点 create_console_app 训练端点 | 本批 commit |
| infer_style_entry | B84 | wired 11-09 | pytest tests/infer_style_entry → 17 passed（②b/②c/⑩ 如实改写至新口径+①显式路无 domain 断言）；调用点 serve_console AI 页识别端点 | 本批 commit |
| view_cv_evaluation | B84 | wired 11-09 | pytest tests/view_cv_evaluation → 18 passed（②c 域回显+②b 存量零改写）；调用点 serve_console AI 页评测端点 | 本批 commit |
| build_report | B84 | wired 11-09 | pytest tests/build_report → 69 passed（存量零改写零回归）；调用点 finalize_run/报告链既有 | 本批 commit |
| serve_console | B84 | wired 11-09 | pytest tests/serve_console → 149 passed（3 新：页接线/POST /api/ai/infer 载荷 domain='sim'/GET /api/ai/models 双域枚举）；调用点 uvicorn 服务入口 | 本批 commit |
| predict_style | B85 | wired 11-09 | pytest tests/predict_style → 106 passed（18 新：域分派族 14+零扰动逐位）；wired 实跑 sim→no_model+domain='sim'/B210→ok sweep+domain='b210'（真机模型只读） | 本批 commit |
| _from_sigmf | B85 | wired 11-09 | 上游覆盖: tests/predict_style/test_r151_domain_dispatch.py 14 passed（含/不含 jam:backend 两形） | 本批 commit |
| _from_dataset_query | B85 | wired 11-09 | 上游覆盖: 同上 14 passed（②c 条目形锁定） | 本批 commit |
| _predict_one | B85 | wired 11-09 | 上游覆盖: tests/predict_style 106 passed（既有分流零回归承载） | 本批 commit |
| _rule_decision | B85 | wired 11-09 | pytest tests/predict_style/test_r153_pulse_guard.py → 4 passed（双守：bln 3 条翻正+pulse 3 条不误伤+57 族对照 54 同/3 变全 bln） | 本批 commit |
| resolve_domain_model | B84 | wired 11-09 | pytest tests/shared/test_resolve_domain_model.py → 10 passed（两形映射各向/None+未知→undetermined+真机缺省路径/models_dir 注入与缺省锚两形态 chdir 无关/跨域正例 3 向 ValueError/负例无关路径+同域放行）；调用点 train_classifier.py:261（缺省 out_path 域推导）+:266（显式 out_path 跨域窄校验——仅另一域正典文件拒，tmp/相对路径放行） | 本批 commit |
| drive_nrf24_link | B89 | wired 11-15 | pytest tests/drive_nrf24_link → 69 passed（66 旧全绿+3 新：慢帧不阻塞+耗尽不停+join 恰一次/坏帧先停再抛/线程留档异常链）；调用点 run_demo DUT 回落 | 本批 commit |
| drive_esp32_link | B89 | wired 11-15 | pytest tests/drive_esp32_link → 116 passed（113 旧+3 新同款断言）；调用点 DUT 编排链 | 本批 commit |
| run_baseline_check | B89 | wired 11-15 | pytest tests/run_baseline_check → 20 passed（17 旧+分档三族：真串口 10 帧过/帧数不足拒/sim 零回归）；调用方编排既有 | 本批 commit |
| guard_compliance | B90 | wired 11-15 | freq_hz−dut_freq_hz | >1e6 注邻信道干扰（频差 N MHz）/≤1e6 注同信道，只标注不拒；无键零变；三条款前缀逐位不变；限界=load_scenario/run_demo guard_config 透传两键未接线（超出批面，新增改动登记批间门批）） | pytest tests/guard_compliance → 81 passed（同/恰边界/邻 26MHz/小数/无键零变/形状防御 6 新） | 本批 commit |
| validate_scenario_schema | B90 | wired 11-15 | pytest tests/load_scenario → 161 passed（缺省零变/出带拒/带内过 14 新）；2476 族三件 load 实跑过 | 本批 commit |
| execute_gb42590_protocol | B92 | wired 11-16 | pytest tests/execute_gb42590_protocol → 115 passed（12 新：drain 正反事实锁+pb 三族+idle 重试） | 本批 commit |
| calibrate_confidence | B92 | wired 11-16 | pytest tests/calibrate_confidence → 12 passed（解析锚 T=1/T*=2 精确+e2e 零交+写回+不足拒）；桩转正（skip→12 passed） | 本批 commit |
| predict_style | B92 | wired 11-16 | pytest tests/predict_style → 115 passed（7 新 R164：T=1 退化逐位/T=2/3 换算/无节零键/带节 note） | 本批 commit |
| open_b210_backend | B93 | wired 11-16 | pytest tests/open_b210_backend → 含 5 新（mock 下发回读/超差拒/域错/缺 setter/注册表一致+sim 无鸭子） | 本批 commit |
| capture_monitor_spectrum | B93 | wired 11-16 | pytest tests/capture_monitor_spectrum → 79 passed（6 新+73 零回归） | 本批 commit |
| run_relative_gain_calibration | B93 | wired 11-16 | pytest tests/run_relative_gain_calibration → 12 passed（合成六档/表格式/异常拒/原子写/sim 全链 CLI smoke exit 0） | 本批 commit |
| view_calibration_status | B93 | wired 11-16 | pytest tests/view_calibration_status → 含 3 新分支用例+section 过滤扩 | 本批 commit |
| run_demo | B91 | wired 11-16 | pytest tests/run_demo/test_r91b_rx_channel_wiring.py → 5 passed（auto 携带/字面等价/缺省零增键/sim 零扰动/probe 命中工厂消费）+tx_gain_passthrough 20 passed | 补审修复 commit |
| drive_nrf24_link | B91 | wired 11-16 | pytest tests/drive_nrf24_link → 71 passed（+1 blocked 正向） | 补审修复 commit |
| drive_esp32_link | B91 | wired 11-16 | pytest tests/drive_esp32_link → 120 passed（+1 sent 回退+err 增长用例；seq_rollback 用例随语义改写 no_delta→counter_reset） | 补审修复 commit |
| record_run_streams | B91+B93 | wired 11-16 | pytest tests/record_run_streams+tests/run_demo/test_r93b_subscan_wiring_e2e.py → 155 passed（e2e 子扫两列落盘+label_rotation 声明+句柄注入单元） | 补审修复 commit |
| start_serial_line_reader | B89 | wired 11-15 | pytest tests/shared/test_start_serial_line_reader.py → 10 passed（慢生产者不阻塞/stop-join 退出/队列满丢旧+dropped+残行跨块/读异常留档/错误族）；句柄增 error/alive 键（Ruling 在 tracker）；调用点 drive_nrf24_link.py:226+drive_esp32_link.py:167 | 本批 commit |
| build_report | B90 | wired 11-15 | pytest tests/build_report → 73 passed（含实测三档/口径注记/仅 sim 不画/溯源锁 4 新） | 本批 commit |
| normalize_scenario | B90 补审 | wired 11-17 | pytest tests/load_scenario → 174 passed（+1 dut_freq_hz str 数值化） | 补审修复 commit |
| guard_compliance | B90 补审 | wired 11-17 | pytest tests/guard_compliance → 82 passed（+1 str 形注记；malformed 族改写） | 补审修复 commit |
| build_link_quality_area | B90 补审 | wired 11-17 | pytest tests/build_link_quality_area → 15 passed（+1 dup-step 分列） | 补审修复 commit |
| build_report | B90 补审 | wired 11-17 | pytest tests/build_report → 74 passed（+1 dup-step 分列） | 补审修复 commit |
| calibrate_confidence | B92 补审 | wired 11-17 | pytest tests/calibrate_confidence → 15 passed（+3 sha 层/fail-closed/CLI） | 补审修复 commit |
| capture_monitor_spectrum | B93 补审 | wired 11-17 | pytest tests/capture_monitor_spectrum+tests/view_calibration_status → 92 passed | 补审修复 commit |
| build_link_quality_area | B90 | wired 11-15 | pytest tests/build_link_quality_area+tests/serve_console → 161 passed（模板/聚合/空态 200/400 三族/挂载 12 新） | 本批 commit |
| record_run_streams | 授权轮 | wired 11-17 | pytest tests/record_run_streams → 60 passed（+1 center 正源三形态） | 授权轮 commit |
| run_relative_gain_calibration | 授权轮 | wired 11-17 | pytest tests/run_relative_gain_calibration → 12 passed | 授权轮 commit |
| write_b210_tx_stream | 授权轮② | wired 11-18 | pytest tests/open_b210_backend → 132 passed（+1 快速路径/契约两径分派） | 授权轮② commit |
| write_b210_tx_stream | B95 | wired 11-20 | pytest tests/open_b210_backend → 133 passed（+1 R170 锁用例） | B95 commit |
| probe_b54_corpus | B95 | wired 11-20 | 子集实跑（3 份 symlink）：stderr [1/3]..[3/3] 三行+stdout JSON 三键同构+exit 0 | B95 commit |
| repeating_tx_blocks | B97 | wired 11-25 | 上游覆盖：pytest tests/shared/test_start_repeating_tx.py → 14 passed（1132f8f 时点；现 26——含同一块反复产出、停旗预置零产出两例经真实调用覆盖本函数）；调用点 start_repeating_tx.py 一处 | 1132f8f |
| start_repeating_tx | B97 | wired 11-25 | pytest tests/shared/test_start_repeating_tx.py → 26 passed（波 A 14＋max_blocks 12）；调用点 start_level_emission.py 一处 | fd65426 |
| record_emission_span | B97 | wired 11-25 | pytest tests/shared/test_record_emission_span.py → 35 passed（直接用例；责任块策略为上游覆盖，波 B 加直接用例锁边界）；调用点 start_level_emission.py（3 处）与 stop_level_emission.py（1 处） | c32170f |
| start_level_emission | B97 | wired 11-25 | pytest tests/execute_gb42590_protocol/test_start_level_emission.py → 25 passed；调用点 execute_gb42590_protocol 每档发射钩子一处（2026-11-25 协议接线后由 tested 进位 wired） | 39870b2 |
| stop_level_emission | B97 | wired 11-25 | pytest tests/execute_gb42590_protocol/test_stop_level_emission.py → 6 passed；调用点两处（既有）：_make_failure_cb（窗凑齐及拉帧异常的 finally）与 execute_gb42590_protocol（阶梯收尾的防御性停发射）——2026-11-25 B97 批间门勘正（原写一处；join 超时 joined=False 时不登记终点，同批门处置） | 2f460f5＋27e1c4e |
| frame_exposed | B98+ | wired 11-25 | pytest tests/shared/test_frame_exposed.py → 72 passed（无帧到达时刻按模式兜底 16／无区间恒 False 6／已闭合区间重叠边界 7（含回推长度 500 ms 两项）／发射中终点取此刻 5／上一帧优先 1／非法入参拒收 37）；调用点 normalize_kpi（尾部四键 exposed，1 处） | a362a2d |
| current_emission_span | B98+ | wired 11-25 | pytest tests/shared/test_current_emission_span.py → 3 passed（读写往返未登记 None／start 后终点 None／stop 后终点落位；返回副本——改动不回写状态；与写方并发不抛且每次读到完整区间；批间门处置后 4——补“写方持锁期间读取阻塞”一例，此前去锁变异体不被抓）；调用点 normalize_kpi（判 exposed 取当前区间，1 处） | ddcd1f5＋4772db9（门处置） |
| normalize_kpi | B98+ | wired 11-25 | pytest tests/normalize_kpi → 49 passed（test_normalize_kpi 28→32：既有键名与顺序逐字不变且四键在尾取值 None／三格增量透传与 exposed 随登记区间三态／不带 frame_ts 则 exposed 为 None／非法 frame_ts→KpiError 四形态；批间门处置后 50——补 frame_ts=0.0 是合法到达时刻一例）；限界：frame_ts 为超出 float 范围的超大 int 时抛 OverflowError（frame_exposed 既有口径，不包入）；调用点 record_run_streams._advance、execute_scenario、execute_gb42590_protocol 两处（均既有） | 60740d1＋4772db9（门处置） |
| _advance | B98+ | wired 11-25 | 上游覆盖：pytest tests/record_run_streams → 63 passed（含 R176 三例之二：表头 12 列且 sim 行末四格空／串口源形态行经真实 ESP32 驱动→normalize_kpi→本函数落盘，末四格为增量数字与 exposed 格；**批间门处置补一例 NRF 源同路径，钉 lost_delta 格**——此前唯一端到端用例走 ESP32 源、该格恒空，把 _advance 的 lost_delta 格改成恒空的变异体全绿；处置后 64 passed）；调用点 record_run_streams 模块内两处（_recording_stream 与 record_run_streams，既有） | db26cfc＋4772db9（门处置） |
| append_kpi_rows | B98+ | wired 11-25 | 上游覆盖：pytest tests/record_run_streams → 63 passed（含 R176 第三例：缺键行与带键行各形态；批间门处置后 64）；调用点 run_demo（judge_sink 重追加，1 处，既有） | db26cfc＋4772db9（门处置） |
| record_run_streams | B98+ | wired 11-25 | pytest tests/record_run_streams → 63 passed（原 60+3；批间门处置后 64）；sim 基线对拍 default 与 window 两变体：kpi 表头前 8 列逐字相同、第 2–8 列逐行逐字相同、行数 41=41、末四格全空；调用点 run_demo、execute_gb42590_protocol（基线窗）（均既有） | db26cfc＋4772db9（门处置） |
| append_distance_kpi_rows | B98+ | wired 11-25 | 上游覆盖：pytest tests/run_demo/test_execute_scenario.py → 34 passed（原 33+1：_distance_kpi_cells 返回 12 格末四格空、经本函数写出的行恰 12 格、前 8 格逐字不变）；调用点 run_demo 与 execute_scenario._run_distance（两处，既有） | 8e20576 |
| summarize_judge_window | B99 | wired 11-25 | pytest tests/execute_gb42590_protocol/test_summarize_judge_window.py → 150 passed（批间门处置后 157：兜底规则按有无发射分两族＋帧级区间 n 取可判帧数）（键集与键序／求和的两条规则各自钉住／包级与帧级区间／强制原因／空窗／基线窗与档窗／混合来源／校验；主会话补两例：门槛 0 时零可判帧仍不可比、纯空白原因拒收）；调用点 execute_gb42590_protocol 两处（判据回调经 _judge_window_event、基线事件） | cd86a89＋d4bbb16（门处置） |
| wilson_interval | B99 | wired 11-25 | pytest tests/shared/test_wilson_interval.py → 142 passed（scipy 独立算出的 13 组整数参考值＋二次方程求根算出的 4 组实数参考值，rel=1e-9；边界恰等／对称／单调／区间随 n 收窄／置信水平效应／校验）；调用点 summarize_judge_window（1 处） | 9be692d |
| arm_level_watchdog | B100 | wired 11-25 | pytest tests/tx_watchdog/test_arm_level_watchdog.py → 26 passed（到点／到点前撤弦／时长冻结／回调抛异常／校验不起线程／撤弦后定时器线程及时结束／已触发后撤弦等回调收尾——后两条主会话补）；调用点 tx_watchdog | 98c7db7 |
| check_run_emission_budget | B100 | wired 11-25 | pytest tests/tx_watchdog/test_check_run_emission_budget.py → 37 passed（三种判定／求和与类型／int 上限／三参数各自的非法取值）；调用点 tx_watchdog（上弦判到顶、到点取累计时长）与 start_level_emission（起发射前判到顶） | 98c7db7 |
| tx_watchdog | B100 | wired 11-25 | pytest tests/tx_watchdog/test_tx_watchdog.py → 58 passed（单档到点／单轮账先到顶／余量恰等单档上限／余量用尽立即触发／正常撤弦与累计不重复加／多档累计／回调抛异常／校验 40 例不起线程／浮点平局／settle 三例——主会话补）；调用点 start_level_emission（window 模式上弦，同批 0ff8397 落库） | 98c7db7 |
| wait_for_link_ready | B101 | wired 11-26 | pytest tests/wait_for_link_ready → 77 passed（25 个测试函数：首帧即连通／零增量前缀／计数回退注记跳过／恒零增量到超时／活跃流空等后连通与一直无帧／帧流终结立即未连通／坏 sent_delta／非 dict 帧／入参校验／取帧异常原样上抛／返回键集——小睡节拍另用假时钟确定性验证）；调用点 execute_gb42590_protocol 一处（协议起点之后、基线窗之前；lines 静态注入源不调用）；子代理实现（波 A 第一路，独立工作树），主会话合入后复核：变异体 5/5 必红 ；**B105 修复 F2（9dd976a，2026-11-26）**：流首帧不作连通帧（只定计数基线，从第二帧起判）——零发射真串口预演查出的根因（开串口瞬间的陈旧突发被旧判据当成连通）；tests/wait_for_link_ready 77→131、tests/execute_gb42590_protocol 666→670；修复后同一条制造突发的配方下 link_ready 1.23 秒、基线 10 帧可判 10、六档走完 | c9da7c1＋9dd976a（B105 修复 F2：流首帧不作连通帧） |
| judge_cells_from_events | B102 | wired 11-26 | pytest tests/shared/test_judge_cells_from_events.py → 52 passed（正常 run 乱序／不可比档照抄／存量 run／部分缺失／回退取法／重复档序号／非 dict 事件／只读性／16 个乱排种子）；四个消费点（R177、R189）＝失效电平对比节（build_report._failure_md 与 verify_report_traceability._failure_entries_from_events 共用渲染器）、链路质量卡片（collect_link_quality 经 _aggregate_by_step）、实测对照节（build_report._measured_link_md）、录音标注（attach_kpi_to_annotations）——四处均已接线（卡片与实测节 d0015ab／f88fa58、录音标注 05391ea、失效节随 B103 7e0fa2e）〔2026-11-26 批间门处置更正：原把四个消费点写成四个调用方函数、又另说“已接线三处”〕；子代理实现（独立工作树），主会话合入后复核：tests/shared 517 passed、变异体 5/5 必红、460 个本地 run 只读冒烟（13 个带判据窗事件的 run 逐键对账零不等）；直接调用点三处（attach_kpi_to_annotations.py、build_link_quality_area.py、build_report.py 的 _measured_link_md；失效节经共享渲染器间接消费） | 1ef93c5 |
| _read_power_steps | B102 | wired 11-26 | pytest tests/build_link_quality_area/test_link_quality_window_end_and_cells.py → 28 passed（25 个测试函数：末档截断／无 stop／protocol_stop 回退与优先级／空窗／调用关系钉住等）；tests/build_link_quality_area 全目录 44 passed（改前 16）；在库存量 run 20261117-180842 复算末档 n 71→10、per_mean 0.0141→0.1000（R175 验收②；拷贝上算、原目录不动）；调用点 collect_link_quality（既有） ；批间门处置（ee59296）：主会话补齐六个新增私有助手的名（_read_events／_window_end_from_events／_steps_from_events／_window_bound／_is_int／_cells_by_level，定义在 build_link_quality_area 模块内、由 collect_link_quality 与 _aggregate_by_step 使用）； | d0015ab＋ee59296（门处置） |
| _aggregate_by_step | B102 | wired 11-26 | 同上测试文件（新 run 逐键照抄／存量口径／标签重复不对应／ci_basis=frames 的新 run 格／cells=None 与改前一致）；主会话变异抽查（末档不截断／新 run 全走存量口径）必红；调用点 collect_link_quality（既有） ；批间门处置（ee59296）：主会话补齐六个新增私有助手的名（_read_events／_window_end_from_events／_steps_from_events／_window_bound／_is_int／_cells_by_level，定义在 build_link_quality_area 模块内、由 collect_link_quality 与 _aggregate_by_step 使用）；有格而没有 kpi 行的档也出行（均值 None、样本数 0、十键照抄格）；存量口径的区间只在均值是 [0, 1] 内有限数时才算、越界留空（与报告侧同一判据）； | d0015ab＋ee59296（门处置） |
| collect_link_quality | B102 | wired 11-26 | tests/build_link_quality_area 44 passed（空态整体五键相等、含 events 里有 power_step 的空态）；真数据：2026-11-26 零发射预演 run 20261126-091713（NRF 真串口链＋judge_window 事件）by_step 六档对事件逐键照抄、window_end＝ladder_stop；在库存量 run 末档 71→10、其余四档逐字不变、新增键为存量口径；调用点 /api/link_quality 端点（mount_console_extensions，既有未改） ；批间门处置（ee59296）：主会话补齐六个新增私有助手的名（_read_events／_window_end_from_events／_steps_from_events／_window_bound／_is_int／_cells_by_level，定义在 build_link_quality_area 模块内、由 collect_link_quality 与 _aggregate_by_step 使用）；有格而没有 kpi 行的档也出行（均值 None、样本数 0、十键照抄格）；存量口径的区间只在均值是 [0, 1] 内有限数时才算、越界留空（与报告侧同一判据）； | d0015ab＋ee59296（门处置） |
| build_link_quality_area | B102 | wired 11-26 | tests/build_link_quality_area 44 passed（模板表头与单元格规则片段／不可比档不出数字／说明行字面）；tests/localize_console_assets 121 passed（该目录零改动；端点既有两条用例在 tests/build_link_quality_area/test_build_link_quality_area.py 里因返回增键如实改写——批间门更正）；子代理 node 实渲染自查（未入套件）；主会话变异抽查（不可比档仍出数字）必红；调用点 create_console_app（仪表页，既有） ；批间门处置（ee59296）：有格而没有 kpi 行的档也出行、存量区间越界留空（判据落在 _aggregate_by_step） | d0015ab＋ee59296（门处置） |
| _measured_link_md | B102 | wired 11-26 | tests/build_report 112 passed（改前 74；新文件 test_r175_r177_measured_link.py 38 例：末档截断／半开边界／protocol_stop 回退／file_end／停机行不进基线窗／非末档逐字不变／逐格照抄（区间不自洽也不重算）／不可比不出数字／标签撞值不猜／sim-only 金文本／阶梯口径三态与畸形协议结果）；子代理 18 个变异体与主会话抽查三个全必红；存量 run 20261117-180842：实测节之外全文逐字相同，末档行 0.0141｜71 → 0.1000｜10；真串口新 run（091713）六档新增列逐格等于事件值；调用点 build_report（既有） ；批间门处置（ee59296）：区间格的“（帧级）”后缀改按格的 ci_basis（与卡片同一判据；此前恒不加——主会话给两路的口径只同步到了卡片路）；阶梯口径行区分“走完计划”与“中途中止”（run_power_ladder 只在走完计划全部档位后才落 ladder_stop 事件——没有该事件即中止，中止的 run 写“阶梯中途中止（已执行 k 档，未走完计划；未早停）”，不再写成“继续扫描到末档”）；B103 合入（7e0fa2e）：阶梯口径判别由“有 ladder_stop 事件且 reason 是 failure／truncated 才算走完”改为“有任一 ladder_stop 事件即走完”（上一条“中止的 run 写…”里的判别据此读；用例 test_r200_aborted_run_says_aborted_not_completed 补 reason-truncated／reason-max_steps 两个正向例）；B103 门处置（0006f56）：新增六格文本改调 shared judge_columns／judge_cell_columns（此前这里自持一份复制品，区间留空＋帧级口径时与失效节写法不同；本节原有写法“—（帧级）”不变，存量报告逐字节相同）； | f88fa58＋ee59296（门处置）＋7e0fa2e（B103 合入：函数体——阶梯口径判别）＋85e621b（B102 门处置落账：仅 docstring）＋0006f56（B103 门处置：六格文本改调 shared judge_columns、docstring） |
| build_report | B102 | wired 11-26 | tests/build_report 112、tests/verify_report_traceability 178（既有 test_report_builder_measured_layer_traceability_stays_green 绿——表头写“置信区间”后溯源校验不再误抽 95%）、tests/run_demo 164 passed；sim 冒烟两场景（smoke_default／smoke_window）报告 run_id 归一后逐字节相同（R177）；真串口新 run（091713）溯源 passed；调用点 run_demo._execute_stage（既有） 〔2026-11-26 批收口后更正：生产路径 run_demo._report_payload 的 payload 原不带 scenario_result，主流程报告里阶梯口径行尚不出；输入补线随 B103（门口代批）〕 ；批间门处置（ee59296）：区间格的“（帧级）”后缀改按格的 ci_basis（与卡片同一判据；此前恒不加——主会话给两路的口径只同步到了卡片路）；阶梯口径行区分“走完计划”与“中途中止”（run_power_ladder 只在走完计划全部档位后才落 ladder_stop 事件——没有该事件即中止，中止的 run 写“阶梯中途中止（已执行 k 档，未走完计划；未早停）”，不再写成“继续扫描到末档”）；R200 移交项的生产路径输入已由 B103 接上（run_demo._report_payload 把协议结果放进 payload，7e0fa2e）——主流程真串口 run 的报告现在出阶梯口径行；B103 合入（7e0fa2e）：函数体再动——失效节取格（_has_real_serial_rows）与实测节输入收口（_measured_section），详下一批次行；B103 门处置（0006f56）：仅 docstring； | f88fa58＋ee59296（门处置）＋7e0fa2e（B103 合入：函数体——失效节取格与 _measured_section 收口）＋0006f56（B103 门处置：仅 docstring） |
| failure_section_body | B103 | wired 11-26 | tests/shared/test_render_failure_section.py 34 passed（门处置后 tests/shared 全目录 668：新增计数格 13 例、区间留空后缀、不可比档与四位小数呈现、电平格 12 例、档序号格 7 例；同一格在失效档判据窗表与实测对照节六格逐字相同的用例在 tests/build_report；cells 缺省对改前模块金文本逐字相同 11 组；六列逐格等于格值；不可比档不出数字；无同号格写“—”；只认档序号不按位置；单样式出失效档判据窗表不出对比表；表的行序与对格；无可比档行当且仅当；没有条目仍单行）；子代理九个与主会话抽查三个变异体必红 | 7e0fa2e＋0006f56（B103 门处置） |
| _failure_md | B103 | wired 11-26 | tests/build_report/test_r177_failure_table_cells.py 19 passed（真串口 run 失效节正文＝共享渲染器对同一批条目与格的输出；没有同号格六格全“—”；events.jsonl 不缺不抛；无可比档注；sim-only 报告逐字不变） | 7e0fa2e |
| build_report | B103 | wired 11-26 | tests/build_report 134 passed；sim 冒烟两场景报告与合入前逐字节相同；存量 run 报告（目录路径归一后）逐字节相同；真串口零发射 run（20261126-104647）拷贝：原样重生成溯源 passed；加一条合成失效条目后失效档判据窗表逐格等于该档 judge_window 事件值、溯源 passed；门处置后 tests/build_report 135（新增同一格在失效档判据窗表与实测对照节六格逐字相同、畸形计数两处都写“—”）；存量 run 报告回归：30 个真串口 run＋32 个 sim run 用 HEAD（4a3a553）与门处置后代码各重生成一份，路径归一后逐字节相同、62 份溯源 passed | 7e0fa2e＋0006f56（B103 门处置：仅 docstring） |
| _failure_entries_from_events | B103 | wired 11-26 | tests/verify_report_traceability/test_r177_failure_cells_and_measured_section.py（条目只去 type 键、不附键——门处置补的用例；变异体“又给条目附键”必红）；tests/verify_report_traceability 216→222 passed | 7e0fa2e（合入时附键）＋0006f56（门处置删除——相对 c798902 净变更为零） |
| verify_report_traceability | B103 | wired 11-26 | tests/verify_report_traceability 216 passed（门处置后 222：节外伪造失效档判据窗表四种形态必红并点名表头行、节内真表照常 passed、kpi.csv 非 UTF-8 抛 UnicodeDecodeError；新报告 passed；篡改失效表六格与实测节任一格→fail 并点名行号；实测节缺失、伪装标题、重复→fail；sim-only 报告照常）；真串口 run 端到端：篡改失效档表发包数→fail 点名第 28 行、篡改实测节区间上限→fail 点名第 44 行；子代理 21 个变异体与主会话抽查四个必红 | 7e0fa2e＋0006f56（B103 门处置） |
| judge_columns | B103 | wired 11-26 | pytest tests/shared/test_render_failure_section.py（计数格 13 例、区间留空与后缀、不可比档与四位小数呈现）；tests/build_report/test_r177_failure_table_cells.py（同一格在失效档判据窗表与实测对照节上六格逐字相同、畸形计数两处都写“—”）；调用点 render_failure_section.judge_cell_columns、build_report._measured_link_md（存量口径行）；主会话实现（门处置），变异体两个必红（计数格接受 bool／区间留空不加后缀） | 0006f56 |
| judge_cell_columns | B103 | wired 11-26 | 同上（经 failure_section_body 与 build_report._measured_link_md 的调用覆盖——同一格三处六格逐字相同的用例）；调用点 failure_section_body（对比表行、失效档判据窗表行）、build_report._measured_link_md | 0006f56 |
| fit_logreg | B106 | wired 11-26 | pytest tests/cv_realdevice/test_fit_logreg.py → 20 passed（线性可分三类训练集全对／尺度悬殊两列仍可分／l2 越大权重范数越小／确定性逐位相同／常数列不崩／非法输入逐类）；调用点 logreg_arm 一处；子代理实现（波 A 第一路，独立工作树），主会话合入后复核 ；批间门处置（9ecf57d）：求解后查参数有限性（非有限→ValueError）、返回值增 converged（取 scipy 的 success，未收敛不抛）；补最优点校验用例（解析梯度无穷范数≤1e-3、与参照最优的损失差≤1e-8，三类可分与重叠两类×三档 l2 共 6 组；求解器只迭代一步必红）——tests/cv_realdevice/test_fit_logreg.py 20→30 passed | 6e569c3＋9ecf57d（门处置：求解后有限性检查、返回值增 converged） |
| predict_logreg | B106 | wired 11-26 | pytest tests/cv_realdevice/test_predict_logreg.py → 11 passed（平手取类序最小／维度不匹配拒／标签顺序与类序一致／确定性等）；调用点 logreg_arm 一处；子代理实现（波 A 第一路，独立工作树），主会话合入后复核 ；批间门处置（9ecf57d）：模型里的 W／b／mean／std 任一含非有限数→ValueError（点名键）——test_predict_logreg.py 11→25 passed | f1d66d5＋9ecf57d（门处置：模型有限性检查） |
| logreg_arm | B106 | wired 11-26 | pytest tests/cv_realdevice/test_logreg_arm.py → 3 passed（三类留出预测正确／单类训练集拒／非法透传）；调用点 leave_one_out_evaluate（作为模型臂之一）；子代理实现（波 A 第一路，独立工作树），主会话合入后复核 | da1996c |
| bootstrap_interval | B106 | wired 11-26 | pytest tests/cv_realdevice/test_bootstrap_interval.py → 19 passed（全对／全错锚点／同种子逐位相同／组级整组并入且与录音级不同／2.5 与 97.5 百分位／ndarray 标签／非法输入）；调用点 cv_realdevice（录音级与配置级各调一次）；子代理实现（波 A 第二路，独立工作树），主会话合入后复核：与按探针 boot() 逐行重写的独立对照在录音级与组级上逐值相同、变异体 3/3 必红 | 66c9bd8 |
| leave_one_out_evaluate | B106 | wired 11-26 | pytest tests/cv_realdevice/test_leave_one_out_evaluate.py → 16 passed（两臂折划分一致／template 臂读数与直接调平台逐值相同／留出类缺失计数且不抛／各类召回与混淆矩阵手算对照／非法输入）；调用点 cv_realdevice（录音级与配置级各调一次）；子代理实现（波 A 第一路，独立工作树），主会话合入后复核 ；批间门处置（9ecf57d）：某臂一个样本都没被评估（全部折跳过）时 macro_f1 记 None（与 accuracy 同口径，此前是 0.0）；docstring 断行修正——test_leave_one_out_evaluate.py 16→19 passed | 90561fe＋9ecf57d（门处置：零评估时宏 F1 记 None） |
| gate_fallback_counts | B106 | wired 11-26 | pytest tests/cv_realdevice/test_gate_fallback_counts.py → 10 passed（合成池六类键与计数／只统计真机域／缺省模型路径／索引缺失上抛／只读性／六类条目级失败各一条进 skipped／一条正常＋一条坏照常计入）；调用点 cv_realdevice（另：逐条取特征的循环抽成模块内内部函数 _collect_entry_features，供顶层共用——一次运行每条录音只取一次特征；gate_fallback_counts 的公开签名、返回五键与既有用例不变）；子代理实现（独立工作树，两轮），主会话合入后复核：tests/cv_realdevice 79 passed、变异体 3/3 必红；真数据只读冒烟 in-sample 21/26（＝R186 改前基线）、回退合计 9、n_skipped 0 ；批间门处置（9ecf57d）：缺省模型路径只算不建目录——_models_dir_path 与 _default_model_path 定义在本模块（照 shared resolve_models_dir 的锚定规则、不调会建目录的它），目录不在位→FileNotFoundError、任何情况下不创建 fn_work/models；cv_realdevice 从这里导入同一个函数——test_gate_fallback_counts.py 10→11 passed | 2c6c10e＋d5b476f（波 B 抽出共用的逐条取特征助手，函数体随之改动）＋9ecf57d（门处置：缺省模型路径只算不建目录） |
| cv_realdevice | B106 | wired 11-26 | pytest tests/cv_realdevice/test_cv_realdevice.py → 20 passed（合成池：快照形状／两臂两套与直调逐值相同／pulse 只看两个旋钮／真值覆盖与缺失跳过／条目级失败进 skipped／n_used＋n_skipped＝n_recordings／确定性／模型 sha256 与 models 目录清单不变／父目录自动创建／特征只取一次／入口参数与退出码）；tests/cv_realdevice 全目录 99 passed；平台识别链代码零 diff；真数据实跑（主会话，2026-11-26）三轮快照落 fn_docs/results/2026-11-26-离线交叉验证{快照,索引}.json、两臂表落 …两臂对照.md——改前基线逐项复现：训练池在库模型命中 21/26、留出 9/10、全真机池留一 25/40（partial_band 0/14），在库模型 sha256 前后相同；子代理实现（独立工作树），主会话合入后复核 ；批间门处置（9ecf57d）：resamples 下限 _MIN_RESAMPLES=2000（R186“重采样 ≥2000 次”，不足 ValueError，CLI 缺省取自常量）；收尾再算一次在库模型 sha256（meta 增 model_sha256_after、model_unchanged）；补 in-sample 命中判定的保护用例（必判错合成池，断言 hits 与六类回退计数）；模型目录缺位不建目录；docstring 改如实——test_cv_realdevice.py 20→30 passed；tests/cv_realdevice 全目录 99→137 passed | d5b476f＋9ecf57d（门处置：重采样下限、收尾 sha256 自证、保护用例） |
| _block_power_gate | B107 | wired 11-26 | pytest tests/predict_style/test__block_power_gate.py → 53 passed in 0.36s；调用点 _signal_features | cc809d0（主体）＋15977dc（q99 校准） |
| occupied_bandwidth_feature | B108 | wired 11-26 | pytest tests/shared/test_occupied_bandwidth_feature.py → 49 passed；调用点 build_joint_feature | ce690c2＋本批 commit |
| frame_spectral_correlation | B108 | wired 11-26 | pytest tests/shared/test_frame_spectral_correlation.py → 43 passed（分块前后等价 <1e-12）；调用点 build_joint_feature | ce690c2＋本批 commit |
| annotation_span_from_tx | B109 | wired 11-26 | pytest tests/write_sigmf_recording/test_annotation_span_from_tx.py → 78 passed（基本换算／录制起点之前截断／四舍五入与恰半取偶／质量阈值与零跨度／各参数非法取值逐行钉拒收理由／溢出护栏／只读性与确定性／numpy 标量入参）；调用点 _backfill_annotation_spans（annotate_truth_labels，模块级导入）；子代理实现（独立工作树，两轮），主会话合入后复核并处置一处（质量按写入值判）：tests/write_sigmf_recording 189 passed、变异体 7/7 必红 | 63507a5 |
| build_recording_facts | B109 | wired 11-26 | pytest tests/shared/test_build_recording_facts_r188.py → 36 passed（三键形状／乱序／同档重复留先出现／拷贝不共用／既有九键逐值相同／window 合法与非法形状）；调用方 record_run_streams（既有）；子代理实现（独立工作树，两轮），主会话合入后复核 | 48adf5e |
| record_run_streams | B109 | wired 11-26 | pytest tests/record_run_streams/test_r188_facts_window_and_spans.py → 9 passed（b210 窗口包住实际采集／同一段假块 b210 与 sim 的落盘标注逐字相同、只有 window_start_ts 不同／非 b210 保持 None／调用方自带 facts 不动／预写的 judge_window 进 facts／kpi_source 回填 sim 与 nrf24 两例／场景声明不被覆盖）；tests/record_run_streams 73 passed；调用方 execute_gb42590_protocol 基线窗与 run_demo（既有，未改）；子代理实现（独立工作树，两轮），主会话合入后复核：变异体 3/3 必红 | bfe0501 |
| attach_kpi_to_annotations | B109 | wired 11-26 | pytest tests/write_sigmf_recording/test_attach_kpi_to_annotations.py → 21 passed；调用点 write_sigmf_recording 一处（夹取之后、写 meta 之前）；子代理实现（独立工作树，两轮），主会话合入后复核（变异体：对 sim 也写数值→必红） ；批间门处置（8607f6d）：只认档序号——第 k 条标注只接 level_index==k 的格（此前按位置 zip，中间档缺 judge_window 事件时后面各档的 KPI 前移错挂）；补九条稀疏档用例；tests/write_sigmf_recording/test_attach_kpi_to_annotations.py 21→30 passed | 05391ea＋8607f6d（门处置：只认档序号） |
| annotation_energy_ratio | B109 | wired 11-26 | pytest tests/shared/test_annotation_energy_ratio.py → 47 passed；调用点 write_sigmf_recording（经 _energy_ratio_fn_from_file 对刚落盘的数据文件 np.memmap 读回跨度后调用；读不回来时写入层把 jam:energy_ratio 记 null、质量 low）；将来的能量门复核脚本（B111）共用同一函数；子代理实现，主会话合入后复核 | bbf675a |
| _backfill_annotation_spans | B109 | wired 11-26 | pytest tests/write_sigmf_recording/test_backfill_emission_spans.py → 34 passed；调用点 write_sigmf_recording 一处（仅 backend 为 b210 且 facts 带非空 emission_spans 时传三个新键）；子代理实现（独立工作树，两轮），主会话合入后复核（变异体：错位一档→必红） ；批间门处置（8607f6d）：emission_spans 为 None 或空 dict 走旧法，其余非 dict 不论真假一律 ValueError（docstring 原本就这么写、实现此前对假值静默）；补八条入参用例 | 57c4274＋8607f6d（门处置：非 dict 入参判定） |
| write_sigmf_recording | B109 | wired 11-26 | pytest tests/write_sigmf_recording/test_r188_r189_annotation_wiring.py → 15 passed（b210 带发射区间的端到端：标注跨度＝发射区间×fs 相对首块 ts、质量与占比来自落盘数据、七个 KPI 键、window_start_ts 非 None；facts 不带新键或 backend 为 sim 时 meta 与改前逐字相同；读不回数据文件→占比 null 加 low；发射在窗口之后→零跨度 no_overlap；读不回数据的回退）；tests/write_sigmf_recording 全目录 259 passed（既有两个真实测试文件零改动；另两个文件的基线是骨架占位、被填充为测试——三轴 M-5 更正：原写“既有三个测试文件零改动”）；调用方 record_run_streams（既有，未改）；子代理实现（独立工作树，两轮），主会话合入后复核（变异体：非 b210 也走新法→必红）；跨两路集成：合入两路后 tests/run_demo＋tests/execute_gb42590_protocol＋tests/record_run_streams 899 passed ；批间门处置（8607f6d）：KPI 并入纳入清理保护（并入抛 TypeError→清理半截录制对→原样上抛）；调用处对 emission_spans 的门由 if emission_spans 改为 is not None；补采样率接线用例（fs=1_234_567，占比恰 0.5941）与调用点两条用例；tests/write_sigmf_recording 259→294、tests/record_run_streams 73→75（另有跨两路贯通用例）；sim 录音 meta 对拍复跑 ALL_PASS | 66456e4＋8607f6d（门处置：并入纳入清理保护、调用处的门） |
| udp_stream_task | B104 | wired 11-26 | 主工作区 platformio run → tx／rx 2 succeeded（编译级证据；产物 .pio/build/{tx,rx}/firmware.bin 749040／752528 字节——二进制嵌编译时间，哈希每次不同）；真机 60 秒听窗（R179 验收②）待用户烧录后做；子代理实现（独立工作树），主会话合入后复编译 | 3687cf3 |
| esp32_wifi_firmware | B104 | wired 11-26 | 同上编译证据（主工作区 tx／rx 2 succeeded） | e6f0787 |
| R180 交付物 | B104 | wired 11-26 | pytest tests/load_scenario/test_r180_esp32_scenarios.py → 7 passed（装载与校验零错／关键字段与同信道注记／相对模板只改声明的键／20m 相对 500k 只差 fs 与 bandwidth_hz／非法枚举被拒）；sim 预演 tests/run_demo/test_r180_esp32_sim_rehearsal.py → 2 passed（500k 场景原样预演 completed；20m 场景缩小预演——全量预演不可行，见 tracker B104 节 Ruling）；子代理实现（独立工作树），主会话合入后复核 | 075fb86 |
| paired_runs_by_link | B111 | wired 11-26 | pytest tests/verify_capture_round → 11 passed；真机对账 `fn_docs/results/b111_verify_capture_round.json`（esp32 pairs=3／nrf24=47；criteria ①②④⑤ ok／③ pulse=1） | 1f76115 |
| exposure_check | B111 | wired 11-26 | pytest tests/verify_capture_round → 11 passed；真机对账 `fn_docs/results/b111_verify_capture_round.json`（exposure 50/50 ok） | 1f76115 |
| config_signature_count | B111 | wired 11-26 | pytest tests/verify_capture_round → 11 passed；C3 增 from_runs；真机对账 `fn_docs/results/b111_verify_capture_round.json`（config_source=capture_log_scenario_yaml；pulse 签名塌缩待重采） | 1f76115 |
| verify_annotation_kpi | B111 | wired 11-26 | pytest tests/verify_capture_round → 11 passed；真机对账 `fn_docs/results/b111_verify_capture_round.json`（kpi 50/50 ok） | 1f76115 |
| verify_capture_round | B111 | wired 11-26 | pytest tests/verify_capture_round → 11 passed；真机对账 `fn_docs/results/b111_verify_capture_round.json`（log 50＝disk 50；criteria.all_ok=false） | 1f76115 |
| write_sha_manifest | B113 | wired 11-26 | pytest tests/freeze_artifacts → 8 passed；调用点 freeze_artifacts | 88f3fda＋本批 commit |
| freeze_artifacts | B113 | wired 11-26 | pytest tests/freeze_artifacts → 8 passed；实跑 freeze_artifacts 后 git ls-files fn_work/artifacts \ | wc -l = 6 且 sha256sum -c 5/5 成功 | 88f3fda＋本批 commit |
| collect_whitelist_files | B114 | wired 11-26 | pytest tests/export_release → 5 passed；调用点 export_release | 3eb65b7＋本批 commit |
| scan_release_for_secrets | B114 | wired 11-26 | pytest tests/export_release → 含 scan 6 例；实跑 export_release secret_hits=0 | 3eb65b7＋7d2320d |
| write_release_manifest | B114 | wired 11-26 | pytest tests/export_release → 5 passed；实跑生成 MANIFEST.txt（804 文件，out_of_whitelist_count=0，secret_hits=0） | 3eb65b7＋本批 commit |
| export_release | B114 | wired 11-26 | pytest tests/export_release → 5 passed；独立环境 /tmp/r196_standalone_check 新建 .venv 装 requirements.txt 后按 README.en.md 三步回放 exit 0（status=completed, traceability=passed） | 3eb65b7＋本批 commit |
| trim_to_annotations | B115 | wired 11-26 | pytest tests/build_dataset_release/test_trim_to_annotations.py → 5 passed；调用点 build_dataset_release 一处 | 本批 commit |
| write_dataset_index | B115 | wired 11-26 | pytest tests/build_dataset_release/test_write_dataset_index.py → 2 passed；调用点 build_dataset_release 一处 | 本批 commit |
| build_dataset_release | B115 | wired 11-26 | pytest tests/build_dataset_release → 11 passed（含 sha256sum -c 实证）；入口测试 exit 0/2 | 本批 commit |
| check_pairs_and_hashes | B115 | wired 11-26 | pytest tests/validate_dataset_release/test_check_pairs_and_hashes.py → 3 passed；调用点 validate_dataset_release 一处 | 本批 commit |
| check_index_fields | B115 | wired 11-26 | pytest tests/validate_dataset_release/test_check_index_fields.py → 3 passed；调用点 validate_dataset_release 一处 | 本批 commit |
| check_paired_kpi | B115 | wired 11-26 | pytest tests/validate_dataset_release/test_check_paired_kpi.py → 2 passed；调用点 validate_dataset_release 一处 | 本批 commit |
| validate_dataset_release | B115 | wired 11-26 | pytest tests/build_dataset_release tests/validate_dataset_release tests/guard_compliance tests/audit_responsibility_alignment → 109 passed in 0.85s | 本批 commit |
| verify_note_numbers | B116 | wired 11-26 | pytest tests/verify_note_numbers tests/guard_compliance tests/audit_responsibility_alignment → 95 passed in 3.98s；实跑 verify_note_numbers ../docs/paper/number_trace.tsv → 117/117 passed（exit 0）；pdflatex 编译 methodology_note.pdf 4 页 0 错；R198 示例 meta jam: 键集⊆写入器键集且 issue 文档 20 键全覆盖 | 本批 commit |
| stream_level_emission | B117 | blocked:未触发关闭 | B117 条件批未触发关闭；源码 NotImplementedError 文案已去 unimplemented:fn 标记；占位测试仍在盘 | — |
| collect_level_kpi | B117 | blocked:未触发关闭 | B117 条件批未触发关闭；源码 NotImplementedError 文案已去 unimplemented:fn 标记；占位测试仍在盘 | — |
| write_probe_run_dir | B117 | blocked:未触发关闭 | B117 条件批未触发关闭；源码 NotImplementedError 文案已去 unimplemented:fn 标记；占位测试仍在盘 | — |
| esp32_leg_direct | B117 | blocked:未触发关闭 | B117 条件批未触发关闭；源码 NotImplementedError 文案已去 unimplemented:fn 标记；未生成 `__main__.py`；占位测试仍在盘 | — |
| _check_envelope_keys | B96 | wired 11-25 | pytest tests/load_scenario → 250 passed（bf1e81b 时点；175+75：锁 3＋行为与边界 72）；调用点 validate_scenario_schema.py 一处（既有） | bf1e81b |
| validate_scenario_schema | B96 | wired 11-25 | pytest tests/load_scenario tests/audit_responsibility_alignment tests/guard_compliance → 348 passed（978152d 时点；load_scenario 260=175+85）；调用点两处（既有）：load_scenario.py:210 与 run_demo.py:940（_normalize_scenario_object——dict 入口与操控台），另有 components 递归自调用一处——2026-11-25 B96 批间门勘正（原写“一处”漏报） | 978152d |
| _drain_queue | B97 | wired 11-25 | pytest tests/execute_gb42590_protocol/test_make_failure_cb_window.py（含真实 serial_queue_lines 积压用例）＋test_execute_gb42590_protocol.py → 70 passed；调用点 _make_failure_cb 两处（keep=0 窗前、keep 缺省 burst） | e20ce8b（与 _make_failure_cb 合并提交） |
| _make_failure_cb | B97 | wired 11-25 | pytest tests/execute_gb42590_protocol/test_make_failure_cb_window.py 22 条＋test_r173_window_emission.py 9 条（含 1 条两参数；批间门勘正，原写 10）；批间门处置后另加等帧上限伸缩用例（10／20 帧，受控时钟）；调用点 execute_gb42590_protocol 一处（既有） | e20ce8b＋42b1cf3＋27e1c4e（门处置：等帧上限去硬顶） |
| execute_gb42590_protocol | B97 | wired 11-25 | pytest tests/execute_gb42590_protocol＋tests/run_demo/test_r173_runtime_window_guard.py → 178 passed；sim 实跑 window 场景 exit 0（六档、事件齐全、traceability=passed）；交付物 scenarios/r190_nrf_cochannel_bln_window.yaml | 42b1cf3＋27e1c4e（门处置：仅注释） |
| start_serial_line_reader | B98 | wired 11-25 | pytest tests/shared/test_start_serial_line_reader.py → 15 passed（f806423 时点；B98 批间门处置后 17——另加 copy／pickle 往返、真读线程→驱动集成两例）；调用点两个链路驱动（既有） | f806423＋eb1c307（门处置：__getnewargs__ 与 docstring） |
| drive_nrf24_link | B98 | wired 11-25 | pytest tests/drive_nrf24_link → 75 passed（72+3：串口源带 frame_ts／lines 源不带／原值如实）；调用点 execute_gb42590_protocol._open_dut_source 等（既有） | 8f581ab＋eb1c307（门处置：docstring） |
| drive_esp32_link | B98 | wired 11-25 | pytest tests/drive_esp32_link → 122 passed（119+3）；调用点 execute_gb42590_protocol._open_dut_source 等（既有） | 8151966＋eb1c307（门处置：docstring） |
| check_failure | B99 | wired 11-25 | pytest tests/execute_gb42590_protocol/test_check_failure.py → 84 passed（既有 18 条一字未改＋66：缺省逐位相等／门槛不足不判失效／够门槛照常判／样本不足不可比／校验／仅关键字）；调用点四处（判据回调两处——样本数口径不传 judged、帧数口径传 judged；阈值预检两处；均既有） | 21dc1e6 |
| run_baseline_check | B99 | wired 11-25 | pytest tests/run_baseline_check → 113 passed（既有 20 条——其中 B71 先例用例“10 帧仅 3 可判放行”与 R174 矛盾、如实改写为拒收＋显式松绑放行；新增 93：R174 三项／语义不变边界／缺省门槛与覆盖／样本数口径逐位不变／报告形状／校验／缺省门槛与整数算式逐值对照 65 例）；调用点 execute_gb42590_protocol 基线窗一处（既有） | bbd8848 |
| _make_failure_cb | B99 | wired 11-25 | pytest tests/execute_gb42590_protocol/test_r174_judge_window.py（c1–c8）＋test_make_failure_cb_window.py → 40 passed（样本数口径事件／帧数口径可比与不可比窗／可比档照常判失效／样本不足／发射中断三形态／无 run_dir 不落事件／kpi_rows 落账零变；回调两键断言三处如实改写为四键）；调用点 execute_gb42590_protocol 装配阶梯判据回调一处（既有） | 19131fb＋d4bbb16（门处置） |
| execute_gb42590_protocol | B99 | wired 11-25 | pytest tests/execute_gb42590_protocol → 411 passed（批间门处置后 433：test_r174_judge_window.py 16→31——补判据精确均值七例、计数路不变、window 模式基线事件暴露帧数为 0、门槛接线值、非缺省 min_frames、启动失败留事件、基线帧数不足事件不可比、负 min_frames 早拒；既有钉结果键集与事件序列的 5 处断言如实改写）；sim 对拍 default／window 两变体：kpi 第 2–8 列逐行逐字相同、剔除 judge_window 后事件逐行相同（16=16，新增 7 条）、result 差异仅时间类键＋scenario_result.result.comparable_levels；window 场景每档 exposed_frames == n_frames（40 事件场景六档各 10/10）；调用点 run_demo 场景分派（既有） | 19131fb＋d4bbb16（门处置） |
| _baseline_rows | B99 | wired 11-25 | 上游覆盖：tests/execute_gb42590_protocol/test_r174_judge_window.py d5（12 列含负增量／带空格／非整数三种取值与 8 列旧文件）；调用点 execute_gb42590_protocol 基线窗一处 | 19131fb＋d4bbb16（门处置） |
| start_level_emission | B100 | wired 11-25 | tests/execute_gb42590_protocol/test_start_level_emission.py → 25 passed（既有一条未改）＋test_r178_tx_watchdog.py 的 b1／b2×5／b6／b7／b8／b9（句柄键集、三入参演练、上弦失败先停线程、先撤弦后置停旗、上弦不晚于发射起点、余量用尽零块——b6–b9 主会话补）；调用点 execute_gb42590_protocol 每档发射钩子（既有） | 98c7db7 |
| stop_level_emission | B100 | wired 11-25 | tests/execute_gb42590_protocol/test_stop_level_emission.py → 6 passed（既有一条未改）＋test_r178_tx_watchdog.py 的 b3／b4／b7／b10（到点撤弦不改账、正常撤弦累加一次且幂等、先撤弦后置停旗、补收尾段——b7、b10 主会话补）；调用点 _make_failure_cb 与 execute_gb42590_protocol 防御性收尾两处（既有） | 98c7db7 |
| _make_failure_cb | B100 | wired 11-25 | tests/execute_gb42590_protocol/test_make_failure_cb_window.py → 24 passed（既有一条未改）＋test_r178_tx_watchdog.py 的 c1／c2／c4／c8／c9（c8 预算泵出循环看水位；c9 看门狗已跳闸且停不下来→先报 tx_stop_unconfirmed，钉住两道检查的次序——两条主会话补）；调用点 execute_gb42590_protocol 装配阶梯判据回调一处（既有） | af78825（批间门处置只补用例，源文件未改） |
| execute_gb42590_protocol | B100 | wired 11-25 | tests/execute_gb42590_protocol → 456 passed（433→456：新增 test_r178_tx_watchdog.py 23——批间门处置补 b7–b10、c9 五条，R178 验收：假 KPI 源不出帧＋短超时→停旗、线程退出、tx_watchdog 事件在盘、aborted；累计超时 scope=run；正常场景不触发；停不下来上报 tx_stop_unconfirmed；非法覆盖早拒；burst 不看覆盖；既有 test_r173_window_emission 的探针与 watchdog_limits 断言如实改写）；调用点 run_demo 场景分派（既有） | af78825（批间门处置未改源文件） |
| _open_dut_source | B101 | wired 11-25 | tests/execute_gb42590_protocol/test_link_ready_timeout.py → 163 passed（叶：缺省／合法／非法全集／只读；入口：三源在位下非法值不触碰源、合法值行为不变、共享实例路径、dut 非 dict 文案不变）；调用方 execute_gb42590_protocol 与 execute_scenario 两处（既有，未改）；子代理实现（波 A 第三路，独立工作树），主会话合入后复核：协议目录 619 passed、变异体 3/3 必红 | 176d79a |
| run_power_ladder | B101 | wired 11-25 | tests/run_power_ladder → 123 passed（85→123：新增 test_r200_no_early_stop.py 38——第 3 档超阈走完六档、只末档超阈、第 4 档回调抛错先停发射再透传、首个触发档任意档位参数化、read_stopped_early 各分支与 __all__ 登记、存量 run 20261117-180842 回读 True（入库夹具＝该 run 协议结果字典的原样提取，带 sha256 守卫）；既有两条按 R200 如实改写：第二档触发后仍走完六档、返回键集七键）；调用点 execute_gb42590_protocol 与 execute_scenario（既有，未改——两处同步变为全程扫描）；子代理实现（波 A 第二路，独立工作树），主会话合入后复核：变异体 5/5 必红；既有五条用例因 R200 变红、随第二波如实改写；批间门处置（b805b18）：read_stopped_early 存量边界——首个超阈档恰为计划末档回读 False、取不到计划仍推定、新 run 键优先，补三个测试函数五例；〔2026-11-27 `3e8ac2e` 同步：新增 `_apply_positive_target_rung` 处理 `target_db > 0` 增益抬升，+3 单测〕 | 75f17a9＋b805b18＋3e8ac2e |
| _make_failure_cb | B101 | wired 11-26 | pytest tests/execute_gb42590_protocol/test_r200_failure_first_only.py → 13 passed（直调判据回调：第 3、4 档都超阈——第 4 档判定后 state['failure'] 仍是第 3 档的；两档返回 failed 都为 True；第 5 档不超阈时不清掉；状态缺 failure 键的旧式 state 也能用）；调用点 execute_gb42590_protocol 与 execute_scenario 两处（既有，未改）；子代理实现（独立工作树），主会话合入后复核：变异体（恢复每档覆写）→10 failed；〔2026-11-27 `3e8ac2e` 同步：新增 `partial_link_blocked` 重度断联分级判据，复用 `wilson_interval`〕 | f2da218＋3e8ac2e |
| execute_gb42590_protocol | B101 | wired 11-26 | tests/execute_gb42590_protocol → 662 passed（619→662：新增 test_r181_link_ready.py 23——首帧即连通且基线窗首样本不是流首样本／活跃流空等后连通／恒不连通零发射拒收／流终结立即未连通／超时取值与缺省／非法超时在任何事件之前被拒／sim 路径无 link_ready／共享实例／借用视图直测与守卫（基线收尾关流后阶梯仍取到帧）／lines 参数化 7 例；test_r200_protocol_no_early_stop.py 7——真串口链与 sim 两路第 3 档起超阈走满六档且 failure_level 只记首个触发档／从未超阈／基线拒收键集一致）；既有 10 条因接线变红的用例如实处置（两条 lines 注入源原样恢复、净 diff 为零；七条脚本化源声明 serial_config={source: lines}——r174 三条、r178 四条；r173 一条加一帧连通头帧）；调用点 run_demo 场景分派（既有）；子代理实现（独立工作树，两轮），主会话合入后复核：五个变异体全必红、sim 对拍五场景 PASS；批间门处置（b805b18）：未连通与基线不放行两条拒收路径返回前经模块级助手 _close_dut_stream 关真流并清缓存，补四个测试函数四例 | 199d702＋b805b18（门处置） |
| _check_envelope_keys | B112 | wired 11-26 | pytest tests/load_scenario tests/audit_responsibility_alignment → 含 R193 新增用例全绿；调用点 validate_scenario_schema 与 load_scenario | d44c4f7 |
| validate_scenario_schema | B112 | wired 11-26 | pytest tests/load_scenario tests/audit_responsibility_alignment → 含键数与白名单用例全绿 | d44c4f7 |
| load_scenario | B112 | wired 11-26 | pytest tests/load_scenario → 含 PyYAML 与手写回退两路径用例全绿 | d44c4f7 |
| _execute_pipeline | B112 | wired 11-26 | pytest tests/run_demo/test_replay_passthrough.py → 含全新子进程不导 launch_replay_run 回放绿；调用点 run_demo 与 run_scenario | d44c4f7 |
| run_demo | B112 | wired 11-26 | pytest tests/load_scenario tests/launch_replay_run tests/open_replay_backend tests/audit_responsibility_alignment tests/run_demo/test_replay_passthrough.py → 402 passed in 10.77s（工作树含全量 tests/run_demo 560 passed）；〔2026-11-27 `3e8ac2e` 同步：新增 `src/run_demo/__main__.py` 入口及 `test_run_demo_module_entry.py`〕 | d44c4f7＋3e8ac2e |
| _signal_features | B107 | wired 11-26 | pytest tests/predict_style tests/train_classifier tests/cv_realdevice → 全绿（含 607 passed 快测）；41 条真机回放 fallback_full=0 | 本批 commit |
| _extract_gate_segments | B107 | wired 11-26 | pytest tests/predict_style/test_r184_block_power_gate.py → 含 R184 验收①②全绿；调用点 _signal_features | 本批 commit |
| _predict_one | B107 | wired 11-26 | pytest tests/predict_style tests/view_cv_evaluation tests/infer_style_entry → 全绿 | 本批 commit |
| predict_style | B107 | wired 11-26 | pytest 607 passed（-m "not slow"）＋cv_realdevice real41 留一 0.8000（fallback_full=0/40）＋b88 novel 全过 | 本批 commit |
| gate_fallback_counts | B107 | wired 11-26 | pytest tests/cv_realdevice/test_gate_fallback_counts.py → 14 passed | cc809d0（与 B107 主体同提交；提交说明误写为 X3 豁免——见 tracker B107 勘误；15977dc 仅为 q99 校准） |
| build_joint_feature | B108 | wired 11-26 | pytest tests/shared → 762 passed；调用点 _scoped_profile、_predict_one | 本批 commit |
| _scoped_profile | B108 | wired 11-26 | pytest tests/train_classifier tests/calibrate_confidence tests/view_cv_evaluation tests/cv_realdevice → 全绿；调用点 train_classifier、calibrate_confidence、view_cv_evaluation、cv_realdevice.gate_fallback_counts | 本批 commit |
| _load_model | B108 | wired 11-26 | pytest tests/predict_style/test_predict_style.py → 全绿（1371 passed 含）；调用点 _predict_one | 本批 commit |
| _predict_one | B108 | wired 11-26 | pytest tests/predict_style（1371 passed 含）＋实测旧 v1 模型 /tmp/v1_b107_model.json 识别 sweep ok | 本批 commit |
| train_classifier | B108 | wired 11-26 | pytest 1371 passed＋index_b82_train 重训真机 v2 模型（skipped=0）；test_b82_heldout_regression.py＋test_b88_novel_exam_lock.py（sim v1+R164 T=0.038446）→ 2 passed in 103.84s | 本批 commit |
| predict_style | B108 | wired 11-26 | pytest 1371 passed（-m "not slow"）＋cv_realdevice real41 快照 2026-11-26-B108新特征交叉验证快照.json＋B82/B88 慢锁 2 passed | 本批 commit |
