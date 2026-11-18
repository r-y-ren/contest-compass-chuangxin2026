# functions.md —— 函数级实现清单（唯一状态真值）
> fn-implement 独占更新。**代码是真值，本表只是导航。**
> **改任何状态前必须先跑核验命令、在对话中贴出输出，绿了才许改。**
> **改后读回贴出改后行（读回断言）：脚本/命令打印成功不算写入证据，落盘的字节才算。**

| 函数 | 批次 | 状态(日期) | 核验命令+摘要 | commit |
|---|---|---|---|---|
| check_power_cap | B1 | wired 10-11 | pytest tests/guard_compliance/test_check_power_cap.py → 17 passed；调用点 guard_compliance.py:52 | 88caee7 |
| attach_tx_stats | B75 | wired 11-02（R135：result.json 顶层 tx_stats——四键 dict 原样/sim·未发射·非四键→null 键恒在；失败 run.log WARN 留痕后放弃不抛；排版对齐 finalize） | pytest tests/attach_tx_stats → 5 passed（三族：null 键恒中/dict 逐项+既有键不动/非四键 null/缺失文件 WARN 留痕/顶层非 dict 不破坏原文件）+e2e tests/run_demo/test_sim_delivery_record_true.py::…tx_stats… sim 轮断言（13 passed 含新用例）；调用点 run_demo._execute_pipeline 收尾段（_attach_traceability 后） | 685b7b2 |
| resolve_tx_n_samples | B76 | wired 11-02（R138：时长三档解析——显式 n_samples>round(duration_s×fs)>round(dwell_s×fs)；>2²⁶/非正/非数值/溢出/round<1 拒；全无→None） | pytest tests/execute_gb42590_protocol/test_resolve_tx_n_samples.py → 36 passed（五族+域拒+溢出+round<1 护栏）；调用点 _build_style_params（执行条） | 508043f |
| enforce_bandwidth_limit | B77 | wired 11-05（改造承载 R139：center_mhz 入参（结构性·divide 申报）+带宽不足**收窄单窗**替代旧多段轮转（_split_into_segments 删除）+bandwidth_narrowed 声明附原带/实际窗/center；交集空 ValueError 拒收） | pytest tests/capture_monitor_spectrum/test_enforce_bandwidth_limit.py → 42 passed（收窄断言族含窗⊆带+窗⊆center±bw/2 不谎标+center 位型 5 态/单段零回归/恰界容差/交集空拒）；调用点 capture_monitor_spectrum | 6b88469 |
| capture_monitor_spectrum | B77 | wired 11-05（改造承载 R139：轴=中心+fftshift(fftfreq(nfft,1/真实带宽))+收窄段等比缩放沿既有+收窄声明随 plan 透传首块 meta；**缺省不落 56 假值**——device_bw 未注入按 target_band 宽单段轴） | pytest tests/capture_monitor_spectrum/ → 66 passed〔B77 批间勘正：原记单文件 66 失真——单文件 24+enforce 42=目录 66〕（真实 fs 口径轴族+验收①口径用例（fs 1MHz/nfft 1024→2450±0.5/步长 1/1024）+缺省不落 56+收窄声明+交集空拒；泄漏表/跳块/meta 键集零回归）；调用点 record_run_streams | eb53e38 |
| record_run_streams | B77 | wired 11-05（改造承载 R139：_inject_backend_monitor_truth 以 setdefault 语义注入 backend 真值 device_bw_mhz=sample_rate/1e6、center_mhz=freq_hz/1e6——场景显式键优先、浅拷贝不写回、replay/鸭子缺属性不注入沿缺省） | pytest tests/run_demo/test_r139_monitor_axis_truthful_e2e.py+tests/record_run_streams/ → 全绿（**sim 轮 e2e 轴实测：freq 全落 [2449.5,2450.5]/1024 唯一频点/步长 0.9765625kHz=fs/nfft 分毫不差**+setdefault/显式键/鸭子三单元）；调用点 run_demo 既有 | 7ff075a |
| gen_sweep | B76 | wired 11-02（改造承载 R138：n_samples 形参统一六类口径——显式定长优先、duration_s 兼容保留（仅 n_samples 未给时 n_per=round(duration_s×fs)）、双给 n_samples 胜；扫频斜率仍由 duration_s 定义不豁免域校验） | pytest tests/synthesize_style/test_gen_sweep.py → 40 passed（31 既有零回归〔B76 评审 M-2 勘正：原记 29〕+定长/×repeats/仅 duration 旧口径/双给优先/等价性/np.int64/域拒 9 新）；调用点 lookup_style_recipe.py:38 配方分派既有 | f8b7229 |
| _build_style_params | B76 | wired 11-02（改造承载 R138：合成参数无显式 n_samples 时调 resolve_tx_n_samples（duration_s 显式值/场景顶层 dwell_s/已解析 fs）注入 params——覆盖配方缺省；三源全无不注入回落；解析 ValueError 包装 ProtocolError 发射前拒。dwell_s 双角色注记：阶梯节奏+波形时长满档缺省源（非正拒）——15 例 dwell_s:0.0 夹具数据面修正 0.0→0.002（断言零改，demo_failure 先例）） | pytest tests/execute_gb42590_protocol/ → 29 passed（19 既有+⑱族 10 新：只 duration/只 dwell/显式不被覆盖/双给胜/嵌套同显式/全无不注入/ctx 级 dwell 非源/巨值拒/dwell 0 拒/字符串拒）+定向三目录 642 passed；调用点 execute_gb42590_protocol:198+execute_scenario.py:290（import 共用） | 459a43a |
| run_power_ladder | B76 | wired 11-02（改造承载 R137：rung_tx_cb 每档发射钩子——set_channel_attenuation 后 power_step 事件前每档一调；缺省 None 零扰动；非 callable 预检 TypeError；异常沿既有停发射链透传） | pytest tests/run_power_ladder/ → 85 passed（81 既有零回归+钩子 4 新〔B76 对抗 F5 勘正：82/77 失真，0306259 树上实跑 85=49+36 两文件〕：每档恰一次且 set 后事件前 journal 铁证/缺省零变/异常停发射透传/非 callable 拒）；调用点 execute_gb42590_protocol（rung_tx_cb 闭包） | 0306259 |
| execute_gb42590_protocol | B76 | wired 11-02（改造承载 R137：开场单发移除→iq 合成一次+_per_rung_start_tx 闭包传 ladder（鸭子判据 tx_kwargs 沿用）；tap 装配先于首档发射=窗覆盖每档；B44 装配缝保护/R98 收尾次序零改；sim 判据族 ⑤b/N3 随新语义升强改写——逐档断言（6 档信号块×块长 5000+逐档 vs 底噪 +20dB/六标注窗逐一覆盖>90%），_TONE_N_SAMPLES 4096→5000（R138 注入口径）实测 44080 样本=6 段） | pytest tests/run_demo/test_sim_delivery_record_true.py → 14 passed（判据族升强改写全绿）+tests/execute_gb42590_protocol 29 passed（4 例旧前提随语义等强/升强改写：step2==2 档/异常次序反转如实化/⑭升强全块逐档/tap 装配先于发射）；调用点 execute_scenario 分派既有 | 2227cfd |
| _assemble_distance_tx_window | B76 | wired 11-02（改造承载 R137：装配期 start_tx 移除——iq 合成不发射、返回值扩三元组 (tap_kit, backend, tx_payload={iq,tx_kwargs})；白名单外/无 backend/无能力三条早退 (None, backend, None) 零成本；tap 装配+I-1 保底 tick+R98 次序保留——结构签名变化经 divide 申报） | pytest tests/run_demo/test_distance_record_window_e2e.py → 4 passed（升强改写：单块→逐档块断言+总量守恒+块长校验）；调用点 execute_scenario（distance 特设分派） | 305a435 |
| _run_distance | B76 | wired 11-02（改造承载 R137：每可达档 set_channel_attenuation 后 tick 前插 start_tx（payload=None 零发射沿旧/跳档不下发不发射）；R98 先停发射后 close 次序不变+try 覆盖扩全程加固） | 上游覆盖: execute_scenario（tests/run_demo/test_execute_scenario.py → 33 passed：31 既有+R136 透传用例新语义适配（三元组解包+发射点源契约）+R135 管线用例断言零改实测不变（第一档即熔断 partial 逐键一致））；E2E 逐档块断言承载 | 305a435 |
| execute_scenario | B76 | wired 11-02（改造承载 R137：distance 特设分派接收三元组（tap_kit/tx_backend/tx_payload 传 _run_distance，_DISPATCHERS distance 键移出表、_SCENARIO_TYPES 等价集合在册性不变）；其余类型分派零改） | pytest tests/run_demo/ → 141 passed（E2E 逐档块+透传适配+R135 管线断言零改）+批尾全量 4441 passed/0 failed（基线 4380+61 新用例）；调用点 run_demo._execute_stage 既有 | 305a435 |
| execute_scenario | B75 | wired 11-02（改造承载 R136：distance 路径 start_tx 调用点（_assemble_distance_tx_window 内）ctx["log"] 透传——鸭子判据 hasattr(last_tx_stats)=b210 才传、None 不传关键字（Ruling 在 tracker B75；sim/replay 零扰动） | pytest tests/run_demo/test_execute_scenario.py → 32 passed（31 既有零回归+R136 透传双形态：b210 kwargs={log:rec} 原样到达/sim kwargs={} 零关键字——log=None 关键字也 TypeError 的首版实错当步修复并 Ruling 如实）；上游 e2e=sim_delivery 13 passed（gb/sim 轮不崩）；调用点 run_demo._execute_stage 既有 fcb75aa |
| execute_gb42590_protocol | B75 | wired 11-02（改造承载 R136：gb 路径 start_tx 调用点 ctx["log"] 鸭子判据透传——与 distance 同构（Ruling 在 tracker B75）；sim/replay 零扰动） | pytest tests/execute_gb42590_protocol/ → 48 passed 零回归；透传守护=源契约用例（test_execute_scenario.py::test_r136_gb_call_site_log_passthrough_source_contract，变异删除透传可杀——B75 对抗 I1）+distance 同构行为级用例+sim 轮 e2e（不崩/不传不对称保护）；gb 全链行为级直调用例不在既有测试面（如实登记限界）；调用点 execute_scenario 分派既有 | 9c2ea92 |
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
| write_b210_tx_stream | B75 | wired 11-02（改造承载 R135/R136：异常统计挂载 partial_tx_stats+逐块 WARN 记录+收尾汇总+四用同源计数；log 缺省 None 零扰动） | pytest tests/open_b210_backend/test_write_b210_tx_stream.py → 26 passed（21 既有零回归+R135 挂载三族：欠载超限/send 失败带 cause/start 失败全 0；R136 记录两族：逐块三元组+汇总==返回值同源+回调异常吞掉）；调用点 B210Backend.start_tx 既有不变 | 1f5fcdd |
| B210Backend.start_tx | B75 | wired 11-02（改造承载 R135/R136：log 回调透传流写层（缺省 None 行为不变）+异常兜底——流写抛错携 partial_tx_stats 时先落 last_tx_stats 再原样重抛，不带属性保持 None 如实） | pytest tests/open_b210_backend/ → 126 passed（既有零回归+R135 兜底：恒欠载 4 块熔断→last_tx_stats=partial{0,4,4,0} 且 BackendError 原样；R136 透传：log 到达流写层逐块+汇总 WARN 级、汇总==返回值）；调用点 execute_scenario/_assemble_distance_tx_window+execute_gb42590_protocol+run_leakage_calibration（不传 log 行为不变） | b7b5ce4 |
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
| run_power_ladder | B62 | wired 10-20（R99 测试面：power_step 键集钉住；零代码改动） | pytest tests/run_power_ladder → 77 passed（R99 六形态 set(event)==17/18/18/15/15/15、条件键锚定、sim 反断言、变异自证；既有行为用例全绿）；调用点 execute_gb42590_protocol.py:804（另 execute_scenario.py:468） | 9c1c55a |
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
| record_run_streams | B12/B55/B67 | wired 10-19（R106 改造：facts 走 build_recording_facts）；10-20 N3：_recording_ctx 增 'tx_window_ts'（_tx_window_ts 前缀连续有限 ts 提取）；10-28 B67：前置消费机制对 distance 自动生效（ctx['tx_window_blocks'] 通用消费——本函数零改动，R127 E2E 实证） | tests/record_run_streams → 53 passed（+2：㉑ 块到达序接线 meta 标注 [0,8)/[8,16) 不落尾块区、_recording_ctx tx_window_ts 提取/截断/缺省）；E2E demo_record meta sample_rate=1e6/backend=sim/clock=software/run_id 正常/6 标注 | af9c6c5；B67 零改动实证 66a0274 |
| run_baseline_check | B12 | wired 10-12 | 16 passed；保守拒+advice | 204e78c |
| annotate_truth_labels | B12 | wired 10-12 | 21 passed；SigMF v1.2+jam 命名空间 | 39faa47 |
| write_sigmf_recording | B12/B55 | wired 10-19（R106：首末块窗口+标注回填）；10-20 N3：消费 ctx['tx_window_ts']，前 K 块记 (ts,样本数) 对交 _backfill_annotation_spans 块到达序回填（缺省/空=线性回退，直接 API 行为不变；非 list/非有限 ts→ValueError） | tests/write_sigmf_recording → 111 passed（10-29 F1 +2 随 _backfill_annotation_spans 首档回贴）；E2E meta 6 标注且 start+count≤num_samples；夹取档带 jam:annotation_clamped | f570853 |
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
| extract_report_numbers | B18/B54 | wired 10-20（R105：可见形态归一） | tests/verify_report_traceability/test_extract_report_numbers.py → 39 passed；单位家族+科学计数+NFKC/去 Cf/减号同形/千分位 | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| verify_report_traceability | B18/B54 | wired 10-20（R105-B″：失效节整节重生成逐字比对） | tests/verify_report_traceability 178+build_report 68=246 passed；值篡改/行交换/删节/重复节/零宽伪装/代码块/HTML 块/行分隔符/伪造表/零宽数字/符号变体均 fail；存量 204 份：198 完整报告 pass+6 占位 unverifiable | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| create_console_app | B19/B64 | wired 10-21（R116 OpenAPI schema 双端点 200+R120 场景名口径承载；B64 修订轮：禁用集加 #?+一致性矩阵用例） | pytest tests/serve_console/test_create_console_app.py → 66 passed（新增 5：`/api/openapi.json`+`/openapi.json` 200 可解析+路径参数类型钉、schema 故障注入 5xx 隔离其他端点仍 200、AST 路由注解不变式、点号 stem 不出卡+GET/PUT/DELETE 全 400 零命中、双后缀 GET/PUT/DELETE 一致）；`pytest -k openapi` → 3 passed；变异自证 A（`-> "_JSONResponse"`）/B（`name: "int"`）均红；tests/serve_console → 111 passed | 62dd743；修订轮 a7a1a33 |
| serve_console | B19 | wired 10-12 | 25 passed；dry_run+延迟 uvicorn | 24c66e8 |
| build_scenario_cards | B19/B64 | wired 10-21（R120 非法名整文件不出卡——`_cardable_name` 单点过滤，供 GET /api/scenarios、render_console_pages 装配内嵌、`_index_cards` 编辑器区三处列表同口径；B64 修订轮：禁用集加 #?（URL 片段/查询分界符）+跨模块一致性用例钉住三份字符集） | pytest tests/render_console_pages/test_build_scenario_cards.py → 15 passed（+1：点号 a.b/首尾空白/..yaml 过滤不出卡、非 str 路径仍出 error 卡）；变异 D（过滤放宽）3 用例即红 | 62dd743；修订轮 a7a1a33 |
| render_console_pages | B60 | wired 10-20（R110 改造：mounted 挂 scenarios-updated 一次→去抖 150ms→fetch /api/scenarios 重设 cards；空态 v-if 两向；WS/曲线不重建/不 reload） | pytest tests/render_console_pages → 44 passed（含新增静态接线+2 向空态）；-k "console_pages_e2e or scenario_editor_e2e" → 16 passed（新增空态→建卡启动→删除→再建全链路）；调用点 serve_console.py:365 | 85818a5 |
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
| edit_scenario_ui | B58 | wired 10-20（R103 改造：目标选中载原文+切 YAML；表单仅新建/未载原文阻止；服务端 400 明细上屏） | pytest tests/edit_scenario_ui → 17 passed（11 单测+4 e2e：原文载入逐字/多频段表单保存被阻/单频段编辑保留 power_dbm·fs·bands·record/载入失败阻止表单保存/新建路径仍可用）；注入 serve_console.py:370 | 8c6a4c8 |
| render_report_html | B25 | wired 10-14 | pytest tests/serve_run_artifacts/test_render_report_html.py → 52 passed（含 XSS 消毒 20 形态+全链回归，C-1 修复后）；调用点 serve_run_artifacts.py:191；plots 引用改端点+零外链三路断言 | 95cfe63 |
| serve_run_artifacts | B66 | wired 10-28（R125：_reverify_report 桩转正只读复算） | pytest tests/serve_run_artifacts → 102 passed（含 test_reverify_report 8：未改动 passed/手改点名/404 标记/unverifiable 六键/只读 mtime 字节零变化+wired 映射；-k report_view → 2 passed 含 reverify 按钮 e2e 真跑翻红点名）；注册 mount_console_extensions R125 块 POST /api/runs/{run_id}/reverify | f7dcd91 |
| _reverify_report | B66 | wired 10-28（R125 转正：复调 verify_report_traceability 只读不写） | pytest tests/serve_run_artifacts/test_reverify_report.py → 8 passed（ValueError 族→unverifiable 六键不 500；NotFound 标记 404）；调用点 mount_console_extensions reverify 路由（请求期延迟 import）；报告页按钮消费 report_view_area | f7dcd91 |
| list_run_summaries | B25 | wired 10-14 | pytest tests/list_run_summaries/ → 13 passed（+e2e 3）；-k report_center_e2e → 3 passed（真跑两轮列表+钻取）；端点 mount_console_extensions R61 块+run-list 页区 | ad9eb38 |
| view_failure_comparison | B25 | wired 10-14 | pytest -k boundary_view → 8 passed（通道修复后；含对比表/降级/结论）；端点 mount_console_extensions R62 块+comparison 页区 | 8148d85 |
| browse_dataset_library | B60 | wired 10-20（R111 改造：cards 只从可回放条目生成；hidden_count+footer 页脚；卡片 note 旧口径标注；端点/页区透传） | pytest tests/browse_dataset_library → 29 passed（-k browse_dataset 同 24；含 178/120/58 规模夹具、四态过滤、旧口径矩阵、e2e 页脚/提示）；调用点 mount_console_extensions.py:382；页区注入 serve_console.py:410 | 85818a5 |
| build_replay_scenario | B26 | wired 10-14 | pytest → 12 passed（组装契约/声明红线全查/损坏拒）；调用点 launch_replay_run | d755baa |
| launch_replay_run | B26 | wired 10-14 | pytest tests/launch_replay_run/ → 21 passed；-k replay_run → 21 passed（录制→回放 exit 0 端到端含浏览器链）；挂载 mount_console_extensions.py:428；全套件 3296 | 9dc39e3 |
| launch_classifier_training | B27/B56 | wired 10-20（B56 改造承载 R107 全局模型目录） | pytest tests/launch_classifier_training → 14 passed（+2：⑥b 不传 out_path 产物落全局 fn_work/models（隔离锚 tmp，两 cwd 无关）+list 缺省同目录可见/⑥c 显式 out_path 不覆写；端点 ⑦⑨ 改全局锚闭环——models_dir 指隔离全局目录）；out_path 缺省注入 resolve_models_dir | 086e6ab |
| view_cv_evaluation | B27 | wired 10-14 | -k ai_eval_view → 10 passed（矩阵/Macro-F1/三旗标/警告回显/EvalError 400）；端点 mount R66 块+eval 页区 | 6097ba7 |
| infer_style_entry | B27/B56 | wired 10-20（B56 改造承载 R107 缺省模型回落） | pytest tests/infer_style_entry → 15 passed（+2：②b 全局 fn_work/models 回落在位即用+②c run 自带 models/ 仍优先——predict_style model 参数捕获判据；②⑪ 改隔离锚确定性）；_default_model_fallback 回落序 run→全局，端点注入块移除归函数本体 | 086e6ab |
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
| normalize_monitor_block | B61 | wired 10-20（R98 B210 门控盖戳+只盖一次） | pytest tests/shared/test_normalize_monitor_block.py → 9 passed（B210 device_ts 门控/只盖一次/block_index/device_ts 保留/replay 逐字节不变）；调用点 record_run_streams._as_monitor_block + tap _pull_tick/采集线程 | 555e4ff |
| _pull_tick | B44 | wired 10-15 | pytest tests/tap_tx_window_blocks → 20 passed（归一盖戳/空读/异常透传/max_blocks 透传/非list容错 5 例）；调用点 _make_tick_dwell_cb 闭包内 | 25e3388 收编 |
| check_demo_manual | B43 | wired 10-15（改造点 R90 契约 v2） | 契约 v2 24 用例（三件套/防回潮/总章完整性/围栏注释防误报迁移）；真实手册八键全绿 | d7b8d6f |
| prepare_demo_assets | B43 | wired 10-15（改造点 R90 单列化） | 19 passed；报告 checklist=18 项单列（序同手册 0.1）；全套件 3591 零失败时点实证 | d7b8d6f |
| _make_tick_dwell_cb | B61 | wired 10-20（R98 B210 只切片停检 pull_blocks=False） | pytest tests/tap_tx_window_blocks → 30 passed（分片/停检/保底/域拒绝 + B210 dwell 零拉取/b210 装配 close 等）；产出=tap 装配、消费=run_power_ladder dwell_cb | 555e4ff |
| tap_tx_window_blocks | B61 | wired 10-20（R98 B210 并发采集线程+close） | pytest tests/tap_tx_window_blocks → 30 passed（白名单/装配/线程异常重抛/到顶注记/join 超时/close 幂等）；sim_delivery 10 passed 零回归；调用点 execute_gb42590_protocol.py:745 装配、:818 close | 555e4ff |
| _emc_conduction_md | B45 | wired 10-15 | pytest tests/render_emc_flow_section → 11 passed（全要素/缺项/三态/消毒 4 例）；分派=render_emc_flow_section | bafa338 收编 |
| _emc_radiation_md | B45 | wired 10-15 | 同上（谱表有界/洁净度/补偿 4 例） | bafa338 收编 |
| _emc_sweep_md | B45 | wired 10-15 | 同上（点表/spurious/超限 3 例） | bafa338 收编 |
| render_emc_flow_section | B45 | wired 10-15 | pytest tests/render_emc_flow_section → 11 passed+tests/build_report → 60 passed（四形状分支含缺项回归）；调用点 build_report.py:461 | bafa338 |
| spectral_template_match | B47 | wired 10-15 | pytest tests/shared/test_spectral_template_match.py → 8 passed；调用点 predict_style.py:577（_template_classify）+make_predict_style_callbacks.py:28（B48 桩 docstring 引用，实现在 B48） | 0d0cdfe+回补 |
| _signal_features | B47 | wired 10-15 | pytest tests/predict_style → 61 passed（13 键契约/特征值/gate 自洽/等价锚）；调用点=_classify_dummy 改造体全段+段内两处 | 77afff5+回补 |
| _extract_gate_segments | B47 | wired 10-15 | pytest tests/predict_style → 61 passed（连通段 9 例）；调用点=_classify_dummy 改造体 | 447ed3a+回补 |
| _rule_decision | B47 | wired 10-15 | pytest tests/predict_style → 61 passed（六规则+等价锚）；调用点=_classify_dummy 改造体全段+段内两处 | b048e56+回补 |
| _template_classify | B47 | wired 10-15 | pytest tests/predict_style → 67 passed（模板命中/未校准标注/透传/值等价锚 5 例）；调用点 _predict_one 模板路分流 | 1bb61cd+回补 |
| _classify_dummy | B47 | wired 10-15（改造承载 R91） | pytest tests/predict_style → 61 passed（阶梯 tone→tone@0.943 旧实现 pulse@0.79 R91 核心断言/段内噪声/两层门控兜底/连续零扩键/短脉冲维持/判别负例锚⑦ 两档几何）+sim_delivery 8+infer_style 13；调用点 _predict_one 存量 | 8013afd |
| _predict_one | B47 | wired 10-15（改造承载 R92；含 _load_model 顶层模板规整快速通道） | pytest tests/predict_style → 67 passed（模板/规则分流/形状回退+note/门控录音 gated 三键/train_classifier 产物形态模板路+指纹/train_meta 不入哈希 6 例）+train_classifier+infer_style_entry+sim_delivery 四族 64 绿；调用点 predict_style 两处（单源+批量） | f2b6913 |
| predict_style | B47 | wired 10-15（改造承载 R91/R92 顶层） | R91 sim_delivery 识别器级族：六样式硬判全对（tone 0.943/sweep 0.700/chirp 0.750/bandlimited_noise 0.837/partial_band 0.550/pulse 0.901 兜底）+composite 弱判；R92 全链六类全对（合成 18 段→类均值模板→新种子测试段模板路 conf 1.000）；顶层实跑阶梯 tone→tone+gated 键；调用面 build_report/infer_style_entry；全套件 3684 绿 | 263c506 |
| make_predict_style_callbacks | B48 | wired 10-16 | pytest tests/grouped_cv_evaluate → 53 passed（同源锚/窄化/集成锚等 6 例）；调用点 view_cv_evaluation 默认注入+tests 显式注入 | 3964f65+回补 |
| grouped_cv_evaluate | B48 | wired 10-16（改造承载 R93 口径标注） | pytest tests/grouped_cv_evaluate → 53 passed（缺省 intrinsic_dummy 锚/aligned_template+对齐回调 macro_f1==1.0 矩阵全对角/类型先拒 3 例；既有键集合契约测试按 B14 先例同步第 9 键）+view_cv/train_classifier 族 106 绿；调用面=view_cv_evaluation.py:24+run_rff_pipeline.py:37（responsibility 旧块「train_classifier 训练后评测」为 c1 期失准——train_classifier 只产模型，勘误注记） | 5b88d6b |
| view_cv_evaluation | B27/B48/B56 | wired 10-20（B56 改造承载 R107 评测默认模型路径） | pytest tests/view_cv_evaluation → 17 passed（+1：②b model_path 缺省 None→全局 fn_work/models/style_classifier.json（隔离锚 tmp）model_exists=True+显式传参口径不变）；端点 /api/ai/evaluate model_path 可省（缺省全局） | 086e6ab |
| prepare_demo_assets | B46 | wired 10-15（改造点 R94 行细分） | 19 passed；报告 checklist=19 项（9a/9b 转接线细分）；下标锚位移同步 | c7e4369 |
| prepare_demo_assets | B49 | wired 10-16（fn-close 走查环 F1 解耦改造） | 21 passed（交付形态新用例 conflicts=7+prewarm 非空+七场景字节不变 / ② ②b 按新契约改写：冲突照列且预跑照常 / 七键契约无 refused_conflicts）；顶层实跑双口径：仓内形态 conflicts=7+prewarm 9 轮+场景字节不变、空临时目录 written=7+prewarm 9 轮照旧 | 0e77e83 |
| get_tx_gain | B50 | wired 10-17 | pytest tests/open_b210_backend/ -k get_tx_gain → 8 passed（mock UHD set(60)→回读 60.0/跟踪回退/异常透传非包装/bool 非数值拒/注册表反射链：_METHOD_NAMES 五名+_OPTIONAL_METHOD_NAMES 词汇表+契约直核+四名子集+lookup 取回）；调用点=set_channel_attenuation._dispatch_backend 的 getattr 鸭子探测（B51 消费）；register_backend 词汇表扩名=Ruling B50① | 22982f2 |
| resolve_base_tx_gain | B51 | wired 10-17 | pytest tests/shared/test_resolve_base_tx_gain.py → 10 passed（缺省锚 60.0/钩子 70→70/80.5·0·-1·NaN·inf 全拒/边界 80 合法/sim·replay 零引用纯扫描/纯函数两次同值）；调用点=set_channel_attenuation.py+run_demo.py 双消费（B51 落） | be727a0 | 
| _dispatch_backend | B51 | wired 10-17（改造承载 R95 映射——R97 记账语义 B52 承载） | pytest -k b210_gain_mapping → 10 passed（六档增益 30/40/45/50/55/60 逐档对拍+step0 粗档超射 achieved=30/residual=−5/事件一致 via=tx_gain/地板 70→下发 0·partial·achieved=60/sim 形态逐字节保留·unknown_gain 保留〔三证：B51 范围 open_sim_backend 零 diff+tests/open_sim_backend 42 绿+sim 实跑事件 unknown_gain 在位——原 md5 引用不可复现已撤回，批表勘误〕/M3 集成两路/基准 monkeypatch 55→下发 20+ValueError 透传）+attenuation 70+ladder 73 绿；M1/M2 收敛落 set_tx_gain·get_tx_gain（回读形状/有限性 6 新例）；语义替换致 4 旧用例随口径改写（批表申报行） | 22b84f2 |
| validate_scenario_schema | B51 | wired 10-17（改造点 R95 顶层键 tx_gain_db） | tests/load_scenario → 135 passed（3 新：合法过含越界 95 与数字 str 宽容/非法形状 9 例拒/未知键+近形键仍拒）；_KNOWN_KEYS 63→64 键，audit 对账针同步（responsibility R1 块快速通道注记+audit 期望 64） | 338a10a |
| run_demo | B51/B54 | wired 10-20（R105：溯源后置 result.json 落盘后+六键异常契约） | test_tx_gain_passthrough → 12 passed；tests/run_demo → 109 passed（新增时序行为级：verify 调用时 result.json 已含 scenario_result；异常路径六键）；sim 工厂消费 tx_gain_db 零扰动口径不变 | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| _verify_traceability | B54 | wired 10-20 | tests/run_demo → 109 passed（后置时序回调断言/异常六键/绝不反杀）；调用点 _execute_pipeline | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| _dispatch_backend | B52 | wired 10-17（改造承载 R97 记账如实化） | pytest -k attenuation_truthful → 4 passed（六档事件双列 tx_gain_db=60−achieved 逐档+coarse_semantics=gain_budget+applied_via='tx_gain' 入事件体（I1 承接）/地板 70→tx_gain_db=0·partial/sim 形态事件键集硬编码零变化反断言/形态① applied_via 对称入体）+attenuation 74 绿（4 处旧键集断言随 R97 语义改写——第六文件主会话追认，见批表申报） | 9321127 |
| build_report | B52/B54/B56 | wired 10-20（B56 改造承载 R107 全局模型回退） | pytest tests/build_report → 69 passed（+1：⑤b 无 run_dir/models 但全局 fn_work/models 在位（隔离锚 tmp）→识别段真识别不标「无模型」缺项；⑤⑬ 改隔离锚确定性）；_style_md 候选序 run_dir/models→resolve_models_dir 全局，失效节渲染（B54）零改动 | 086e6ab |
| render_failure_section | B54 | wired 10-20 | tests/verify_report_traceability + tests/build_report → 246 passed（多/单/全 unknown/空四形）；build_report 与 verifier 两侧逐字一致；调用点 build_report._failure_md / verifier 重生成 | （B54 收口 4 轮实现链：29c1790→4e9e08f→5bafc64→8573910→9b11385→收口提交） |
| build_recording_facts | B55 | wired 10-19 | tests/shared/test_build_recording_facts.py → 36 passed；调用点 record_run_streams._recording_ctx | a21eab9 |
| resolve_models_dir | B56 | wired 10-20 | pytest tests/shared/test_resolve_models_dir.py → 5 passed（缺省锚=仓库根/fn_work/models 绝对 Path/仓库根与 fn_work 两 cwd 同值/repo_root 覆盖 str·Path 同值/多层目录自动建幂等/根被文件占→NotADirectoryError 透传）；调用点 launch_classifier_training+list_model_files+infer_style_entry+view_cv_evaluation+build_report 五消费（mount 端点经 launch 模块命名空间同缝） | 086e6ab |
| list_model_files | B56 | wired 10-20 | pytest tests/launch_classifier_training -k "model_listing or out_path" → 3 passed（⑥ 显式目录+损坏 labels=None/⑥b 缺省 None=全局目录可见/⑥c 显式 out_path 不覆写）；models_root 缺省 None→resolve_models_dir 全局 fn_work/models；调用点 mount /api/ai/models | 086e6ab |
| _apply_fixed_attenuation_baseline | B57 | wired 10-20（R109 桩转真值：整轮固定衰减基线一次下发） | tests/run_demo/test_fixed_attenuation_baseline.py → 16 passed（分形态：程控衰减器 set_attenuation(值) 一次+applied_via / B210·sim·无后端 overlay_only 记账叠加 / 零基线 zero_baseline 不触硬件 / 值域 0–50 等号通过·bool·str·NaN 拒 7 例 / run_scenario 接线：atten_db=10 阶梯首档请求 35+事件列 fixed_atten_db=10·attenuation_baseline 事件在册 / 缺省 0 不扰（请求 25 不变·列带 0）/ 越界 exit 2 两例）；调用点 run_demo._execute_stage 编排前 | 4bc19ff |
| execute_scenario | B57/B67 | wired 10-20（改造承载 R108 距离档供给）；10-28 B67：新增 _assemble_distance_tx_window 叶（R127 发射窗装配）+档循环包 try/finally（每可达档 dwell_cb(0) tick、先停发射后 close） | tests/run_demo/test_execute_scenario.py → 31 passed（+4 R108：sim 每档重开三档 n=4 恒供+judge_per_mean 0.0/0.4/1.0 随 loss 单调不再全 0+jsr=loss−l0 注记 link_budget_from_loss / 100m 计划级 skip 不变 / 显式 sim_events 共享单开耗尽如实 3/0 / R109 基线 15 叠加后 55dB 档 insufficient(attenuation_unreachable)+可达档事件带基线列；2 处旧断言随 R108 语义改写：DISTANCE_RESULT_KEYS 增 insufficient_count、低#3 缩域事件 skipped→insufficient）；调用点 run_demo._execute_stage | 4bc19ff；B67 66a0274 |
| _run_distance | B57/B67 | wired 10-20（R108①②③ 每档重开+insufficient+距离-JSR）；10-28 B67：R127 交窗（起发射+tap 装配+每档 tick+finally 收尾）——录音窗覆盖发射窗 | 上游覆盖: execute_scenario（tests/run_demo/test_execute_scenario.py → 31 passed）；实现选择=每档重开（docstring 登记：容量 ceil(min_samples/spe) 恰供、跳档不漂移、仿真钟每档归零）；dispatch 级 AttenuationError→insufficient(attenuation_unreachable)、源耗尽→insufficient(source_exhausted)、计划级仍 skipped；分派点 execute_scenario._DISPATCHERS["distance"] | 4bc19ff；B67 66a0274 |
| _assemble_distance_tx_window | B67 | wired 10-28（R127 新叶：sim/b210 白名单起发射+tap 装配——replay/白名单外不接线；start_tx/tap 抛均先停发射再透传） | 上游覆盖: _run_distance（tests/run_demo/test_distance_record_window_e2e.py → 4 passed 内容级 E2E+F1 标注窗断言③ 信号区覆盖>90%；变异撤销装配 2 红、撤销 F1 回贴断言③ 红）；调用点 execute_scenario._run_distance | 66a0274 |
| simulate_link_degradation | B57 | wired 10-20（改造承载 R108③ 距离-JSR 耦合） | tests/simulate_link_degradation → 39 passed（+3：loss_db 第四级电平档 JSR=loss−l0（缺省 0）+注记 link_budget_from_loss+PER 随 loss 单调 / 自相对口径不消费 signal_power_db·优先级居末三档让位 / l0·loss 非有限数值拒）；调用点 execute_scenario._distance_sim_step_events 每档重开+gb/_open_dut_source 共享路 | 4bc19ff |
| run_demo | B57 | wired 10-20（改造承载 R109 编排前基线+R108① distance 事件池分型） | tests/run_demo → 129 passed（+16 fixed_atten 族；b21_mid2 距离真跑随 R108 改读每档重开供给仍三处留痕绿）；_execute_stage：编排前 _apply_fixed_attenuation_baseline→ctx["fixed_atten_db"]（0 也写）+>0 落 attenuation_baseline 事件；distance+sim 无显式 sim_events 不灌缺省池（采集阶段空流兜底） | 4bc19ff |
| set_channel_attenuation | B57 | wired 10-20（改造承载 R109 基线叠加） | pytest -k "fixed_atten or attenuation_truthful" → 21 passed（16+5）（tests/set_channel_attenuation 75 全绿=B52 键集反断言零扰动前提；叠加：请求=档位+基线后择档/achieved/residual/tx_gain 如实·事件与返回增 fixed_atten_db（键在场才有，0 也带）·target 形状域先于叠加显式拒防洗白·超域消息注明含基线）；调用点 run_power_ladder/execute_scenario（经 ctx 键通道） | 4bc19ff |
| _dispatch_backend | B57 | wired 10-20（R109 口径：基线并入口径登记+记账列透传） | pytest -k attenuation_truthful → 5 passed（R97 六档/地板/键集钉住/sim 零变化/仪器 applied_via 全绿——基线在上游并入请求后四形态语义保持：tx_gain=基准−实达(含基线) 为正确语义；combo 的 fixed_atten_db 记账列经 dict(combo) 拷贝路径四形态透传进事件与返回）；调用点 set_channel_attenuation 步② | 4bc19ff |
| validate_scenario_schema | B57 | wired 10-20（R109 快速通道：atten_db 顶层键） | tests/load_scenario → 152 passed（+14：合法 0/50/12.5/int 过 / 越界 50.01·−1·51·−0.5 拒（exit 2 落点）/ bool·str·NaN·inf 形状拒 5 例 / 数字 str 宽容+normalize 数值化）；_KNOWN_KEYS 64→65 键，audit 对账针同步（responsibility R1 块快速通道注记+audit 期望 65） | 4bc19ff |
| read_scenario | B58/B64 | wired 10-20（R103 新增：GET /api/scenarios/{name} 原文读取；B64 修订轮：场景名禁用集加 #?） | pytest tests/read_scenario → 19 passed（原文逐字/CRLF 不译/.yaml 优先+双后缀/空文件合法/缺失 FileNotFoundError/非法名 11 例/非 UTF-8 如实/PathLike）；调用点 create_console_app.py:444（GET 路由 439，404/500/400 映射）；tests/serve_console 95 passed（GET 原文+双后缀+损坏 500） | 8c6a4c8；修订轮 a7a1a33 |
| guard_scenario_update | B58 | wired 10-20（R103 新增：PUT 丢频段/丢键守卫） | pytest tests/guard_scenario_update → 24 passed（保留全字段过/新增键过/丢带与同数量换带拒/结构等价不误报/丢 components·tx_gain_db·judge_per_threshold·record·declarations 列键/allow_drop 显式放行且仍报丢失/解析或形状错点名侧别 7 例/非 str 3 例/非 bool 4 例）；调用点 create_console_app.py:509（PUT 路由 480，400 明细+allow_drop query/body）；tests/serve_console 95 passed（丢带列频段/丢键列键/allow_drop 放行/正常编辑保字段/缺失 404/损坏 400） | 8c6a4c8 |
| build_overview_area | B59 | wired 10-20（R104 新增：overview 四块真实数据区块） | pytest tests/build_overview_area → 10 passed（7 静态/装配：section run-overview+四块容器+四端点+零外链+无 innerHTML+overview 页注入/显式直通不注入+路由注册；3 e2e：四块非空且数字与 /api/ledger、/api/runs/summaries、/api/status/clock 一致+无记录 unavailable+单块 500 隔离）；注入 serve_console.py:500（overview 页） | 3dc410d |
| _render_backend_block | B59 | wired 10-20（R104 L1：后端链路块） | 上游覆盖: build_overview_area（tests/build_overview_area → 10 passed；端点 /api/status/backend 接线+unavailable 明示+单块 catch 自足）；调用点 build_overview_area | 3dc410d |
| _render_clock_block | B59 | wired 10-20（R104 L1：时钟块，最近运行/实时口径） | 上游覆盖: build_overview_area（tests/build_overview_area → 10 passed；/api/status/clock 接线+来源口径「最近运行/实时」+不冒充实时）；调用点 build_overview_area | 3dc410d |
| _render_ledger_block | B59 | wired 10-20（R104 L1：清单完成度块） | 上游覆盖: build_overview_area（tests/build_overview_area → 10 passed；/api/ledger done/total 原样透显不另算+available=false 如实）；调用点 build_overview_area | 3dc410d |
| _render_recent_runs_block | B59 | wired 10-20（R104 L1：近期运行块，多 run 取最近） | 上游覆盖: build_overview_area（tests/build_overview_area → 10 passed；/api/runs/summaries 首行=最近一轮+总轮数注明+状态/失效字段同源）；调用点 build_overview_area | 3dc410d |
| get_status_backend | B59 | wired 10-20（R104 新增：GET /api/status/backend 只读探测） | pytest tests/get_status_backend → 8 passed（命中/无设备 unavailable/CLI 错误/矛盾态/探测异常/非 dict/端点形状两例；只读实证：探测命中时 open_b210_backend/open_sim_backend 零调用；复用 autodetect 的 probe_uhd_devices 读层）；调用点 mount_console_extensions.py:1159（R104 块） | 3dc410d |
| get_status_clock | B59 | wired 10-20（R104 新增：GET /api/status/clock 最近运行/实时口径） | pytest tests/get_status_clock → 12 passed（多 run 取最近/software=degraded/无记录/最新缺 clock_ref 不回溯/无 result/读失败/形状/实时解析/异常/端点三例）；调用点 mount_console_extensions.py:1195（R104 块） | 3dc410d |
| _filter_replayable_cards | B60 | wired 10-20 | pytest tests/browse_dataset_library → 29 passed（四态：成对非空/缺 data/空 data/缺 meta）；调用点 browse_dataset_library.py:529（候选条目→可回放+隐藏计数） | 85818a5 |
| _mark_legacy_recording | B60 | wired 10-20 | pytest tests/browse_dataset_library → 29 passed（旧口径矩阵：日期上界/显式元数据/能量阈值/未知不标）；调用点 browse_dataset_library.py:451（_card note） | 85818a5 |
| _start_b210_capture_thread | B61 | wired 10-20（R98 新增：采集线程主体） | pytest tests/tap_tx_window_blocks → 30 passed（装配启动/read_samples(1)/归一/到顶 capture_capped/线程异常暂存）；调用点 tap_tx_window_blocks.py:85 | 555e4ff |
| _stop_capture_thread | B61 | wired 10-20（R98 新增：close 停旗+join+重抛） | pytest tests/tap_tx_window_blocks → 30 passed（close join/幂等/join 超时注记/错误槽重抛）；调用点 tap_tx_window_blocks.py:99（execute_gb42590_protocol.py:818 经 close） | 555e4ff |
| run_leakage_calibration | B62 | wired 10-20（R100 新增：入口+CLI） | pytest tests/run_leakage_calibration → 11 passed（合成 IQ 两相位→表内容/点数/升序/不足+写表格式+频段超窗+sim 全链路）；CLI `python -m src.run_leakage_calibration`（b210/sim，缺省仓库锚定 leakage.json，不自动运行）；调用点 cli.py:main（tests/run_leakage_calibration 全链） | 9c1c55a |
| _capture_leakage_phase | B62 | wired 10-20（R100 新增：单相位谱采集） | 上游覆盖: run_leakage_calibration（tests/run_leakage_calibration → 11 passed；nfft 频轴/升序/tonal bin 功率可复算/phase+dwell 域拒）；调用点 run_leakage_calibration.py:457（off）/474（on） | 9c1c55a |
| _compute_coupling_db | B62 | wired 10-20（R100 新增：逐频点 ΔdB） | pytest tests/run_leakage_calibration → 11 passed（差分/升序/频点不齐·重复·非有限拒）；调用点 run_leakage_calibration.py:499 | 9c1c55a |
| _write_leakage_table | B62 | wired 10-20（R100 新增：会话格式落盘） | 上游覆盖: run_leakage_calibration（tests/run_leakage_calibration → 11 passed；kind/status/points/units/table+meta/0 点 insufficient/目录报错/calibrate_leakage 回读）；调用点 run_leakage_calibration.py:531 | 9c1c55a |
| view_calibration_status | B62 | wired 10-20（R101 改造承载：空表/覆盖范围/口径如实） | pytest tests/view_calibration_status → 10 passed（空 `{}` gain→ok/0 非待实测、_describe 边界、演示仅 gain 三分支+coverage、真实表零写、端点）；调用点 mount_console_extensions.py:934 | 9c1c55a |
| _describe_empty_gain_status | B62 | wired 10-20（R101 新增：缺失/空 entries 区分） | 上游覆盖: view_calibration_status（tests/view_calibration_status → 10 passed；placeholder/0 vs ok/0 vs ok/N vs error 不抛）；调用点 view_calibration_status.py:109/119 | 9c1c55a |
| _backfill_annotation_spans | B55 | wired 10-19；10-20 N3 改造：增可选 tx_blocks（发射窗块 (ts,样本数) 到达序清单）——在场时档 ts 定位到首个拉取 ts≥档 ts 的窗块、起点=块前累计样本数、末端取下一档定位点（末档至窗区 W）、窗后噪声块不参与（旧「窗口首末 ts 线性映射」在 R88 布局下把标注推到窗后噪声区=走查实证缺陷）；缺省/空=线性口径逐字不变（B55 63 用例语义零改动）；夹取/no_overlap/空档拒错语义两口径共用；10-29 F1 走查修复：块口径增**首档回贴窗首**——首档（最早档）未越窗时定位起点强制回贴 0（首个档事件前拉取的窗首前置块归属首档；distance R127 装配期 tick 信号块此前定位不到任何档、窗首信号区零覆盖=走查实证缺陷），首档越窗 no_overlap 不回贴 | tests/write_sigmf_recording/test_annotate_truth_labels.py → 83 passed（+2 F1：首档回贴覆盖前置块/首档越窗不回贴；块间 ts 与同 ts 两用例语义随 F1 进位）；distance E2E 断言 ③ 信号区覆盖>90%；调用点 write_sigmf_recording | f570853 |
| train_classifier | B63 | wired 10-20（R102 测试补强：零匹配完整原文+缺省路径语义无行为改动） | pytest tests/train_classifier → 44 passed（零匹配断"样本不足拒训：查询匹配 0 条"；全部既有训练/拒训/远程路径绿）；调用点 launch_classifier_training.py:207 | c61a4d0 |
| index_dataset | B63 | wired 10-20（R102：DEFAULT_* 双 cwd 语义钉住） | pytest tests/index_dataset → 37 passed（+1 `test_default_paths_are_cwd_relative_two_cwds`：仓库根→fn_work/dataset、fn_work 内→fn_work/fn_work/dataset；`_load_entries` 实参零 I/O）；调用点 train_classifier + browse_dataset_library.py:549 | c61a4d0 |
| check_demo_manual | B63 | wired 10-20（R112 文档口径锚同步） | pytest tests/check_demo_manual → 25 passed（+1 `test_demo_manual_r112_r115_anchors_present`：第 8 章命令/双后端耗时/第 5 章 sim/第 13 章决策行/第 17 章 rounds=2/第 9 章动态 register/裸模型 note/RFF 两文案/第 26 章口径）；调用点 tests 真实手册冒烟 | c61a4d0 |
| predict_style | B63 | wired 10-20（R113 裸模型 note） | pytest tests/predict_style → 75 passed（裸模型/空 weights 带"无模板数据…回退规则路"note；带模板无 note；既有模板/规则路全绿）；调用点 infer_style_entry.py:241 + build_report.py:336 | c61a4d0 |
| serve_console | B63/B64 | wired 10-21（R119 半开带复用归 occupied 提示换端口；R120 装配期 index 页两处卡片同口径；B64 修订轮：混态 TW+半开并存经两层复探归 occupied 不给无效等待） | pytest tests/serve_console → 111 passed（+9：四态真实 socket 直测、半开走 serve_console 真实起服路径给"已被占用"不给"等待数秒"、/proc 不可读保守按占用、index 页两处装配内嵌不出卡、AST 路由注解不变式等）；基线 102 passed；B64 修订轮：混态+sock_diag 三用例（tests/serve_console → 142 passed） | 62dd743；修订轮 a7a1a33 |
| _port_in_use | B63/B64 | wired 10-21（R119 两探+内核残留细分：仅端口**纯** TIME_WAIT(06) 归 time_wait；B64 修订轮：混态（TW 残留+半开并存）经 `_port_time_wait_verdict` 两层复探（bind TOCTOU+sock_diag 全量枚举）细分归 occupied——半开以 TCP_CLOSE(7) 态现身，netlink 不可用保守 occupied；表不可读一律 occupied） | 上游覆盖: serve_console（tests/serve_console 111 passed；`-k "port or half_open"` → 15 passed：free/真 TIME_WAIT/半开带复用/活动监听四态真实 socket 逐一构造；变异 C 改回旧口径即红）；调用点 serve_console.py:616 | 62dd743；修订轮 a7a1a33 |
| demo_rff_pipeline | B63 | wired 10-20（R115 两拒跑文案） | pytest tests/demo_rff_pipeline → 8 passed（零匹配→"查询零匹配拒跑"+原文；样本不足→"有效样本不足拒跑（min_samples 门槛）"+阈值；两文案互斥）；调用点 mount_console_extensions.py:1135 | c61a4d0 |
| set_channel_attenuation | B63 | wired 10-20（B57/F1 遗留：返回组合补 target_db） | pytest tests/set_channel_attenuation → 75 passed（返回含 target_db=请求值；事件键集不变）+ tests/run_demo/test_execute_scenario.py → 31 passed（distance KPI/事件 target_db=20/40、R109 叠加=35）；调用点 run_power_ladder.py:161 + execute_scenario.py:332 | c61a4d0 |
| run_power_ladder | B63 | wired 10-20（B57/F1 配套：名义档位不被 combo 覆盖） | pytest tests/run_power_ladder → 77 passed（power_step target_db 仍为负值名义档位；executed/事件逐档绿）；调用点 execute_gb42590_protocol.py:804 | c61a4d0 |
| run_power_ladder | B66 | wired 10-28（R121 测试面：生产 attenuation 事件六形态键集钉住；零代码改动） | pytest tests/run_power_ladder → 81 passed（+4：六形态精确 set==16/17/17/14/13/14 含 fixed_atten_db、条件键锚定、sim 反断言（无 applied_via/tx_gain_db 等六缺席键）、变异自证删键/加杂键必红；源级变异 fixed_atten_db 摘除→4 红）；调用点 execute_gb42590_protocol.py:804（另 execute_scenario.py:468） | f7dcd91 |
| build_dataset_area | B65 | wired 10-28（R117 改造：数据页日期过滤字段级错误上屏——load() 非 ok 读响应体解析 detail（str/{field,error} 两形态）服务端原文上错误行，解析失败兜底 HTTP 状态；合法 YYYYMMDD 过滤不变） | pytest tests/browse_dataset_library → 32 passed（+2：Playwright e2e 非法 2026-10-19→「必须为 8 位数字日期」原文上屏+合法 20261016→过滤正常；页区资产 detailText/detail.error/err.detailShown 断言）；变异撤解析→e2e 红；注入 serve_console.py data 页 | d0e8277 |
| build_rff_pipeline_area | B65 | wired 10-28（R118 改造：RFF 表单 400 detail.error 原文上屏——除 JSON.stringify 整串包裹噪声（无字段前缀），detail 解析同 R117） | pytest tests/demo_rff_pipeline → 9 passed（+1：页区资产 detail 解析断言）+ Playwright e2e（tests/demo_emc_flows/test_forms_error_e2e.py：空数据集 400 拒跑→「[params] 数据不足拒训…」原文上屏）；变异撤解析→e2e 红 | d0e8277 |
| build_emc_area | B65 | wired 10-28（R118 改造：EMC 表单错误原因上屏——提交 400 detail 解析同 R117；终态 run.status 非 completed/done→「EMC 演示未完成」+view.run.error 原文上错误行，配合 demo_emc_flows run 摘要新增 error 键上行） | pytest tests/demo_emc_flows → 23 passed（+3：run.error 仅失败态携带/页区资产断言/真装配未知键→validation_failed 原文上行）+ Playwright e2e（注入未知键→「未知键 bogus_key_r118」原文上屏）；变异撤三文件→e2e+单测 5 用例红 | d0e8277 |
| validate_scenario_schema | R130 快速通道/B71 | wired 10-29（record_max_blocks 顶层键入册：正 int bool/float 拒；_KNOWN_KEYS 65→66 键、audit 对账针同步——沿 R95/R109 先例） | pytest tests/load_scenario → 154 passed（+2 record_max_blocks 合法/拒收；此前档 152 计数随 B71 回填勘正） | 455aa7f |
| run_demo | R130 快速通道/B71 | wired 10-29（record_max_blocks 透传 record_run_streams max_monitor_blocks——录音长度真控制量=采集泵块上限：b210 缺省 1000 块×65536=65.5M 恒超训练帧上限 33.5M，在库两段 65,473,895 实证；场景键缺省不变、发射前二道防线 ValueError〔深层 _positive_int 同口径兜底——防线归属不可独立测试，登记 M-1〕） | pytest tests/run_demo → 137 passed（+2 record_max_blocks 钳位 e2e+拒收；含 B67 期累积回填勘正；变异撤透传→钳位红、撤 schema 拒收→拒收红）；guard 提交 455aa7f | 455aa7f |
| _classify_link_lines | B68 | wired 10-29（R128 叶：ESP/NRF 帧前缀互斥判属——逐行先试 parse_esp32_frame、FrameError 再试 parse_nrf24_frame，任一成功定属并原样返回定属行；坏帧/非法类型 FrameError 吞为不定属不向上抛；全失败 (unknown, None)） | 自有单测 pytest tests/probe_serial_ports/test__classify_link_lines.py → 11 passed（esp/nrf 判属、状态行混排跳过、坏校验和不硬判、空输入、行尾容忍原样、非文本吞；修订轮 +2：bytes 帧跳过不判属、Evil __str__ 不逃逸——非 str 卫〔对抗 F2/F3〕）；上游调用点 probe_serial_ports.py（逐口判属） | 50d69b9+修订 |
| probe_serial_ports | B68 | wired 10-29（R128 顶层：串口归属探测编排——ports 缺省 glob ttyUSB* 升序/lines 源缺省 lines 键集；serial 源逐口 115200/8N1 打开+deadline 听窗收行（read_timeout_s 内最多 max_lines 行，超时/无行即止），pyserial 缺失或单口打不开→该口 unknown+open_error 不中断其余口；逐口经 _classify_link_lines 判属，reason=frame_match/no_frames/no_match/open_error；evidence 原始行原样留档） | 自有单测 pytest tests/probe_serial_ports → 30 passed（含叶 11：两口判属+证据原样/键序缺省/no_frames vs no_match/参数违例/serial 源 open_error 隔离；修订轮 +9：读期异常隔离 read_error+已收行留档〔D3〕、open_error 两分支断言区分〔B2〕、read_timeout_s 非有限/非数值+max_lines bool 拒收〔A4〕）；顶层实跑 lines 源演示判属；**B69 真机实跑**：USB0→nrf24/frame_match（NRF 帧流）+USB1 接收板状态行定性；B69 现场附带修复×2（a538e0e 听窗 deadline 分块承载防无换行洪泛、678e84f 非侵入打开 rts/dtr=False 防自动复位电路）→模块 32 passed、全量 4317 passed/0 failed；调用方=B1 现场探测动作（已实跑）+自有单测 | 79f7c0b+修订+a538e0e+678e84f |
| _extract_evidence_command | B73 | wired 11-01 | 13 passed（裸串/单引号/双引号三形态+单引号转义还原+不闭合双族+非 bash -c 原样四族用例）；顶层 replay_ledger_evidence 调用（R133 叶） | 4485c12 |
| replay_ledger_evidence | B73 | wired 11-01 | 35 passed（定位/分离宣称/重放/bashism 执行/dry_run/CLI 八族）；B72 节 13 行首战重放分类=6 绿+7 时点红（明细落档 实施-B73重放首战-20261101.txt）；叶 _extract_evidence_command | b91273c |
| _emission_absent | B78/B81 | wired 11-07（R141 判据二次改写终态=块级能量动态双闸：65536 样本/块 max−median<5dB AND pwr<1e-6——首版 env_cv 双闸对 B81 真实链路 30/30 误拒实证推翻，C-1 在案；标定：底噪 3.0dB vs 新数据 6.96–14.6dB） | pytest tests/predict_style/test__emission_absent.py → 6 passed（正负五面+契约：纯底噪 True/B81 形态+8dB/5% 回归锁 False/强平稳 False/弱平稳 True/缺键/空 iq） | 5db1b54+567da69 |
| build_track_scalars | B79 | wired 11-06（R142：_signal_features 逐帧峰轨迹段上提 shared——sweep_range/reversals 同源一份口径供规则路与联合特征双消费；口径逐行原文上提零改写） | pytest tests/shared/test_build_track_scalars.py → 4 passed（单向扫/折返扫构造对+与 _signal_features 值等价锚+形状拒） | 本批 commit |
| build_joint_feature | B79/B82 | wired 11-07（R142+B82 z-score 第三轮：谱段单位化 (prof−mean)/std 电平/动态双不变量——dB 欧氏电平敏感修复；×2 中间态回退终态 ×10；快速通道注记在 responsibility） | pytest tests/shared/test_build_joint_feature.py → 6 passed（含平移+动态双不变量断言封 min-max 变异）（拼接次序+尺度+NaN/inf 拒+长度+形状透传） | 本批 commit |
| _signal_features | B79 | wired 11-06（改造承载 R142：轨迹四行改调 shared build_track_scalars，13 键产物零变——值等价锚锁定） | pytest tests/predict_style → 既有特征测试族零回归（等价锚 tests/shared 4 passed） | 本批 commit |
| _scoped_profile | B79 | wired 11-06（改造承载 R142：四处返回谱向量→联合向量〔批间门 F7 勘正：原文计数误〕，模板维度 nfft//2+1+2；门控骨架零变） | pytest tests/train_classifier → 维度断言随新口径（35）+gated/连续模板 cos 同源锚 | 本批 commit |
| _predict_one | B79 | wired 11-06（改造承载 R142：模板路 profile→build_joint_feature 联合向量；旧模型纯谱模板维度不匹配经既有 ValueError 回退链如实 note） | R142 判别对 3 passed（联合判对各对+尾键承载真信息锚〔F2 硬化〕+不劣化锚；前提修正 Ruling：真同构构造对合成域不可达——三次构造谱 RMS 差 5.8–34.3dB 实测，"相近"分量由 b 级真机承载）+六模块 377 passed | 本批 commit |
| _from_sigmf | B78 | wired 11-06（改造承载 R140：blk0→全块依块序拼接+摘要 #blocks[k/n]——B71 三条 blk0 全底噪假命中断层消除；sim 单块=首块实质零变化；_from_dataset_query 经其复用自然继承） | pytest tests/predict_style/ → 76 passed 1 skipped（+1 R140 多块用例两面断言：发射段在块 1→tone+摘要 #blocks[2/、纯底噪单块对照→非 tone） | 本批 commit |
| _predict_one | B78 | wired 11-06（改造承载 R141：④谱图后⑤分流前前置拒识 no_signal（_fail 族 recognized=False 透传链零改）+全段特征单次计算复用（模板路零重复算）；随批 R140 全块取数行为=门控切发射段） | a 级复核 B71 三条实跑：sweep→no_signal✔/chirp→chirp(0.601)✔ 机制真变对（gated=True/130 段发射样本谱）/tone→chirp 存量限界如实归因（Ruling 改判移交 b 级）；tests/predict_style 83 passed（3 例旧断言随拒识语义如实改写+对抗 F1 修复锁非 gated 单次计算断言+F8 三位置不变性用例；摘要 #blocks[块数/总样本数] 语义注） | 本批 commit |
| create_console_app | B83 | wired 11-07（改造承载 R146：/api/runs list_runs 分页 limit/offset/q+响应五键——count 语义变更注记在 docstring；str 自转统一 400 非 422） | pytest tests/serve_console → 145 passed（+3 R146 参数族+1 offset 越尾〔B83 门 F5 勘正：原记 144 系 off-by-one〕：缺省/翻页拼接/q 过滤+三族 400 field）+旧断言随五键如实改写；TestClient 实跑 limit=5 五键在位 | 本批 commit |
| render_console_pages | B83 | wired 11-07（改造承载 R147：运行页分页渲染+上一页/下一页禁用态+范围文案 computed+防抖 300ms 搜索框 offset 归零） | e2e tests/render_console_pages/test_r147_runs_pagination_e2e.py → 1 passed（默认 20/翻页 21–25/搜索共1条/清空恢复共25）+模块 46 passed〔F5 勘正〕 | 本批 commit |
| run_list_area | B83 | wired 11-07（改造承载 R148·快速通道勘正：报告中心表格前端分页每页 20+翻页控件+范围文案+防抖 300ms 本地搜索（run_id/场景/样式）——原申报 report_view_area 系误认，#run-list 本体=R61 表格区） | e2e test_r148_runlist_narrow_e2e → 1 passed（默认 20/翻页 5 行/搜索 1 行/查看报告零回归）+report_view_e2e 2 passed（主路径+reverify）+list_run_summaries 模块绿 | 本批 commit |
| report_view_area | B83 | wired 11-07（随批：无 ?run= 重复写 run-list 的链接列表分支移除——被表格覆盖的历史重复写者（docstring 自认两写者），清单职能归表格；报告主路径 ?run= 钻取零变） | tests/serve_run_artifacts → 103 passed（含 view e2e 双例零回归）〔F5 勘正〕 | 本批 commit |
| dataset_area | B83 | wired 11-07（改造承载 R149：卡片前端分页每页 20+翻页控件+范围文案+防抖本地搜索（run_id/样式）——browse API 与 hidden footer 语义零变） | e2e test_r149_card_pagination_e2e → 1 passed（20 张/翻页 5 张/搜索 1 张/footer"另有 3 条"并存）+模块 33 passed（旧"共 1 /"断言随分页文案如实改写）〔F5 勘正〕 | 本批 commit |
| comparison_area | B83 | wired 11-07（改造承载 R150·快速通道勘正：对比区无独立选卡——选卡=R61 表格勾选同页协作；实际工作=run_list_area 勾选跨页保留（持久集+恢复+即时披露），对比消费面零改） | e2e test_r150_crosspage_check_e2e → 1 passed（勾选翻页往返仍在+已勾选披露+对比按钮消费） | 本批 commit |
| train_classifier | B84 | wired 11-09（改造承载 R152：域隔离三件——①缺省 out_path 按 query backend 推域经 resolve_domain_model（SimBackend→sim 文件、B210Backend/无键→真机文件，旧 cwd 相对 _DEFAULT_OUT_PATH 删除；显式 out_path 优先不变；hyperparams 新增 models_dir 注入键与 index_path/runs_root 同口径）②train_meta 增 domain 键③显式 out_path 跨域窄校验=另一域正典文件 ValueError 不写文件） | pytest tests/train_classifier → 53 passed（6 新：缺省推导 sim/b210/无键三向 tmp 注入+meta.domain 返回与产物双断言+跨域正负+真机哈希前后零变）；wired 实跑 sim query→缺省落 style_classifier_sim.json/domain=sim/57 条/真机域零写 | 本批 commit |
| launch_classifier_training | B84 | wired 11-09（改造承载 R152 接线面：缺省 out_path 注入按 query backend 推域经 resolve_domain_model :198——sim 请求→style_classifier_sim.json、无键→真机域（R107 口径沿承）；显式 out_path 尊重；train_area 覆写警示按域两形态+完成行附域；调用面事实=AI 页表单无 backend 控件→UI 恒真机域形态，sim 域经 API 直达⑥d 实证） | pytest tests/launch_classifier_training → 15 passed（⑥d 服务级 sim query 产物落 sim 域文件+⑥b/⑥c 存量零改写）；调用点 create_console_app 训练端点 | 本批 commit |
| infer_style_entry | B84 | wired 11-09（改造承载 R152 接线面：缺省模型路径 :274 经 resolve_domain_model 按定位条目 backend 直取推域——run_id/query 两路 sim 条目回落 sim 域文件+结果行 domain='sim' setdefault 透传；sigmf_path 直给路无索引语境→undetermined+真机域缺省（快速通道留注 :267-273，jam:backend 语境归 B85）；显式 model 路不推域不附 domain） | pytest tests/infer_style_entry → 17 passed（②b/②c/⑩ 如实改写至新口径+①显式路无 domain 断言）；调用点 serve_console AI 页识别端点 | 本批 commit |
| view_cv_evaluation | B84 | wired 11-09（改造承载 R152 接线面：model_path 缺省 :197 经 resolve_domain_model 按评测 query backend 域解析回显——sim 评测回显 sim 域文件；backend 仍为检索条件键非传输键；CV 逐折自训自评语义零变（model_exists 仅在位标注）） | pytest tests/view_cv_evaluation → 18 passed（②c 域回显+②b 存量零改写）；调用点 serve_console AI 页评测端点 | 本批 commit |
| build_report | B84 | wired 11-09（改造承载 R152 接线面：_style_md 全局回退文件名 :326 经 resolve_domain_model——**传 None 保守口径**（undetermined→真机域）：result 虽携 backend 键但按其推域会使 sim run 报告在 R154 sim 模型落库前翻"无模型"（run_demo 216 用例实证风险面），域分派启用随 B85 裁决——代码内留注 :322-325） | pytest tests/build_report → 69 passed（存量零改写零回归）；调用点 finalize_run/报告链既有 | 本批 commit |
| serve_console | B84 | wired 11-09（改造承载 R152 接线面+域标注：调用面勘正=:607 系装配注释非运行期硬编码——三端点缺省路径物理承载于 launch:198/view:197/infer:274（本批已改）；本面改动=装配注释+infer_area.js 结果行 domain 带则显示（"域：sim/真机/未定"判空守卫——predict 全链出 domain 归 B85 届时自动激活）+models 目录双域枚举核对（零新功能）） | pytest tests/serve_console → 149 passed（3 新：页接线/POST /api/ai/infer 载荷 domain='sim'/GET /api/ai/models 双域枚举）；调用点 uvicorn 服务入口 | 本批 commit |
| predict_style | B85 | wired 11-09（改造承载 R151：model=None 域分派——源 backend（两取数路透出）→resolve_domain_model:482→域模型加载；结果行 domain 落键（sim/b210，undetermined 不落键由上游语境保留）；显式 model 参数零分派零扰动（10 形态逐位基线断言）；sim 域文件缺失→no_model+note 如实） | pytest tests/predict_style → 106 passed（18 新：域分派族 14+零扰动逐位）；wired 实跑 sim→no_model+domain='sim'/B210→ok sweep+domain='b210'（真机模型只读） | 本批 commit |
| _from_sigmf | B85 | wired 11-09（改造承载 R151：返回值透出 backend——新内部 _sigmf_jam_backend 重读 meta global 直取 jam:backend 小写形，缺/非 str/空串→None；R140 全块拼接与错误语义零变） | 上游覆盖: tests/predict_style/test_r151_domain_dispatch.py 14 passed（含/不含 jam:backend 两形） | 本批 commit |
| _from_dataset_query | B85 | wired 11-09（改造承载 R151：首条可用条目 entry['backend'] 直取透出（缺→None）；不重读 SigMF jam:backend——两源各透各的） | 上游覆盖: 同上 14 passed（②c 条目形锁定） | 本批 commit |
| _predict_one | B85 | wired 11-09（改造承载 R151：入参增可选 domain=None+行级 _with_domain 带出（sim/b210 落键 setdefault、undetermined 不落键）；R140/R141/R142 分流零变） | 上游覆盖: tests/predict_style 106 passed（既有分流零回归承载） | 本批 commit |
| _rule_decision | B85 | wired 11-09（改造承载 R153·判据形态快速通道 Ruling：pulse 首判据加带宽甄别——占空+周期命中且 bandwidth_3db>0.25→不判 pulse 落后续判据；定桩 ripple20 谱平坦被基线实证不可分（真 pulse 1.048 比 bln 3.29–3.48 更平坦——时均谱抹平梳状），bandwidth_3db 为 13 键唯一可分判据（bln 0.5039 vs 脉冲族 0.023–0.163）；其余四类判定序零动；2 既有直构用例 legitimate 适配补 bw3db=0.02） | pytest tests/predict_style/test_r153_pulse_guard.py → 4 passed（双守：bln 3 条翻正+pulse 3 条不误伤+57 族对照 54 同/3 变全 bln） | 本批 commit |
| resolve_domain_model | B84 | wired 11-09 | pytest tests/shared/test_resolve_domain_model.py → 10 passed（两形映射各向/None+未知→undetermined+真机缺省路径/models_dir 注入与缺省锚两形态 chdir 无关/跨域正例 3 向 ValueError/负例无关路径+同域放行）；调用点 train_classifier.py:261（缺省 out_path 域推导）+:266（显式 out_path 跨域窄校验——仅另一域正典文件拒，tmp/相对路径放行） | 本批 commit |
| drive_nrf24_link | B89 | wired 11-15（改造承载 R156：serial 源改经 start_serial_line_reader 行队列——:226 消费/:134 queue.get(0.5s) 不阻塞/:229 _serial_queue_lines；帧解析/增量三分类/5 键样本/坏帧限停发射/自然耗尽不停发射/finally stop→join 全部语义零变；lines 源逐位不变） | pytest tests/drive_nrf24_link → 69 passed（66 旧全绿+3 新：慢帧不阻塞+耗尽不停+join 恰一次/坏帧先停再抛/线程留档异常链）；调用点 run_demo DUT 回落 | 本批 commit |
| drive_esp32_link | B89 | wired 11-15（改造承载 R156：同款接入——:167 消费/:98 queue.get/:170 _serial_queue_lines；_sample_from_frame 双口径零动；lines 源逐位不变；serial open 失败用例随 probe 配方形态如实改写（断言逐位保持）） | pytest tests/drive_esp32_link → 116 passed（113 旧+3 新同款断言）；调用点 DUT 编排链 | 本批 commit |
| run_baseline_check | B89 | wired 11-15（改造承载 R157：source 分档——真串口链 {esp32,nrf24} 帧数口径 min_frames=10+insufficient_baseline_frames 新 note；sim/replay 沿 min_samples 逐位零变；输出增 dut_source/window_basis 注记键（行带 source 才现）；限界=GB 协议 CSV 回读路径丢 source 列→该路分档不生效，透传一行并入 B92（tracker 新增改动登记）） | pytest tests/run_baseline_check → 20 passed（17 旧+分档三族：真串口 10 帧过/帧数不足拒/sim 零回归）；调用方编排既有 | 本批 commit |
| guard_compliance | B90 | wired 11-15（改造承载 R158：频差守卫第四条款——config 含 dut_freq_hz 时 |freq_hz−dut_freq_hz|>1e6 注邻信道干扰（频差 N MHz）/≤1e6 注同信道，只标注不拒；无键零变；三条款前缀逐位不变；限界=load_scenario/run_demo guard_config 透传两键未接线（超出批面，新增改动登记批间门批）） | pytest tests/guard_compliance → 81 passed（同/恰边界/邻 26MHz/小数/无键零变/形状防御 6 新） | 本批 commit |
| validate_scenario_schema | B90 | wired 11-15（改造承载 R158：_KNOWN_KEYS 66→67 增顶层可选键 dut_freq_hz——正有限数+白名单带内（BAND_WHITELIST 同源 import）交集非空域校验，出带拒 exit 2；缺省零变；对账针 67 同步+R1 块追记） | pytest tests/load_scenario → 161 passed（缺省零变/出带拒/带内过 14 新）；2476 族三件 load 实跑过 | 本批 commit |
| execute_gb42590_protocol | B92 | wired 11-16（改造承载 R162+B91 遗留：pb fraction<1 放行+partial_band_occupied 事件键；_drain_queue 每档拉帧前排空基线积压旧帧（合成验证：排空后第 2 档判据窗全为新帧）+idle 感知重试（B89 登记→B92 兑现）；限界=首 1-2 档判据窗仍含积压尾段（保守侧）） | pytest tests/execute_gb42590_protocol → 115 passed（12 新：drain 正反事实锁+pb 三族+idle 重试） | 本批 commit |
| calibrate_confidence | B92 | wired 11-16（R164：temperature scaling——独立校准集（训练/考卷零交+固定种子抽签）→部署同源 logits→NLL 凸优化求 T（scipy minimize_scalar+平坦守卫）→T+ECE+元数据写模型 calibration 节；<6 条 TrainError） | pytest tests/calibrate_confidence → 12 passed（解析锚 T=1/T*=2 精确+e2e 零交+写回+不足拒）；桩转正（skip→12 passed） | 本批 commit |
| predict_style | B92 | wired 11-16（改造承载 R164：cal_conf 键——读模型 calibration.T（缺省 1.0/非法守卫）→softmax(logits/T) 附加模板路结果行；无节不落键（存量模型零变）；规则路/回退路不落键；model_version 不含校准指纹） | pytest tests/predict_style → 115 passed（7 新 R164：T=1 退化逐位/T=2/3 换算/无节零键/带节 note） | 本批 commit |
| open_b210_backend | B93 | wired 11-16（改造承载 R165：set_rx_freq(hz) 方法——经 configure_b210_channels(ch2_rx freq) 下发+回读校验 1Hz 容差+返回实达 float+freq_hz 同步；_METHOD_NAMES 注册表+register_backend 词汇表连带（Ruling）；__init__ 增可选参 rx_channel=0（Ruling）；SimBackend 不补（R96 沿）） | pytest tests/open_b210_backend → 含 5 新（mock 下发回读/超差拒/域错/缺 setter/注册表一致+sim 无鸭子） | 本批 commit |
| capture_monitor_spectrum | B93 | wired 11-16（改造承载 R165：subscan_span_mhz 段轮转——span>0 时目标带切 N 段，每段独立调谐（B210 set_rx_freq 鸭子→物理换频；sim 轴标注轮转谱不变）；段标注 subscan_segment/subscan_center_mhz；plan 首块 subscan 声明；预算均分+超护栏收窄如实；缺省 0/None 单窗逐位零变（R139 族 73 用例承载）） | pytest tests/capture_monitor_spectrum → 79 passed（6 新+73 零回归） | 本批 commit |
| run_relative_gain_calibration | B93 | wired 11-16（R166：R100 三同构——每档独立 TX 会话（set_tx_gain→TX 线程→settle→采集均值 dB→finally stop_transmit_safely 每档 run_token）→邻档差值表 kind='relative_gain'/meta.note='非绝对 dBm——档间差值口径'→临时+os.replace 原子写；CLI --backend sim 演练（sim 环回线性→档差恰=+10dB）） | pytest tests/run_relative_gain_calibration → 12 passed（合成六档/表格式/异常拒/原子写/sim 全链 CLI smoke exit 0） | 本批 commit |
| view_calibration_status | B93 | wired 11-16（改造承载 R166：relative_gain 三分支——无表 placeholder/空表 ok-0+note/在位 ok-N+'相对口径'注记；JSON/HTML 自动上卡（通用遍历零专属标记）；既有三段字段级零变） | pytest tests/view_calibration_status → 含 3 新分支用例+section 过滤扩 | 本批 commit |
| run_demo | B91 | wired 11-16（改造承载 R160 现场轮：boot 豁免窗/双开单例/墙钟护栏/sink 缺省/idle 重试/record 绕行等 9 项修复+rx_channel 快通道；**补审 C2 修复 2026-11-17：rx_channel 透传上提 _backend_params 通用面**——修前只进字面 b210 分支，auto 探测命中场景键被静默丢弃（B51-C1 同型断链）；sim/replay 工厂零消费零扰动） | pytest tests/run_demo/test_r91b_rx_channel_wiring.py → 5 passed（auto 携带/字面等价/缺省零增键/sim 零扰动/probe 命中工厂消费）+tx_gain_passthrough 20 passed | 补审修复 commit |
| drive_nrf24_link | B91 | wired 11-16（R160 修复承载：boot 豁免窗+blocked 判定+idle 重试；**补审补测 2026-11-17：sent 冻结+lost 增长→blocked 用例**——修前 nrf 侧 blocked 零覆盖） | pytest tests/drive_nrf24_link → 71 passed（+1 blocked 正向） | 补审修复 commit |
| drive_esp32_link | B91 | wired 11-16（R160 修复承载：同款接入；**补审 I2 修复 2026-11-17：sent 回退优先归 counter_reset**——修前落入 blocked 分支把计数器异常误判 100% 阻断，与 nrf 同型异常两链读数分歧） | pytest tests/drive_esp32_link → 120 passed（+1 sent 回退+err 增长用例；seq_rollback 用例随语义改写 no_delta→counter_reset） | 补审修复 commit |
| record_run_streams | B91+B93 | wired 11-16（B91 修复承载：30s 墙钟护栏+record 绕行；**B93 补审 F1/F2 修复 2026-11-17**：_inject_backend_monitor_truth 恒注 backend 句柄（capture 子扫 set_rx_freq 鸭子探测生产可达——修前 ctx=None 断链）+MONITOR_HEADER 增 subscan_segment/subscan_center_mhz 两列（非子扫轮空串，前四列逐字兼容）） | pytest tests/record_run_streams+tests/run_demo/test_r93b_subscan_wiring_e2e.py → 155 passed（e2e 子扫两列落盘+label_rotation 声明+句柄注入单元） | 补审修复 commit |
| start_serial_line_reader | B89 | wired 11-15 | pytest tests/shared/test_start_serial_line_reader.py → 10 passed（慢生产者不阻塞/stop-join 退出/队列满丢旧+dropped+残行跨块/读异常留档/错误族）；句柄增 error/alive 键（Ruling 在 tracker）；调用点 drive_nrf24_link.py:226+drive_esp32_link.py:167 | 本批 commit |
| build_report | B90 | wired 11-15（改造承载 R159：实测链路质量对照节——独立 ## 节紧随失效对比节（R105-B" 整节重生成逐字比对锁死=不能内嵌，结构性取舍 Ruling）；真串口源双列判源；无实测缺省不画零变；溯源 passed=True 锁定） | pytest tests/build_report → 73 passed（含实测三档/口径注记/仅 sim 不画/溯源锁 4 新） | 本批 commit |
| normalize_scenario | B90 补审 | wired 11-17（补审 I2 修复：dut_freq_hz 数值化——R158 float Hz 装载输出类型归一（'2476e6' str 形随消——B90 登记限界消解）） | pytest tests/load_scenario → 174 passed（+1 dut_freq_hz str 数值化） | 补审修复 commit |
| guard_compliance | B90 补审 | wired 11-17（补审限界消解：_channel_note 对可解析数字 str 同宽容——'2476e6' 形修前保守漏注；不可解析 str 仍 None 不误注；R158"事件/报告注明"报告面缩窄为事件面+R159 实测节口径（Ruling 登记，报告整节重生成锁不并入）） | pytest tests/guard_compliance → 82 passed（+1 str 形注记；malformed 族改写） | 补审修复 commit |
| build_link_quality_area | B90 补审 | wired 11-17（补审 I3 修复：_aggregate_by_step 聚合按窗身份（bounds 索引）而非 step 标签——标签撞值（step 重复事件）时各窗如实分列，修前跨窗混合+幻影重复行；I4：SVG 接线断言加固（注释形态必红）） | pytest tests/build_link_quality_area → 15 passed（+1 dup-step 分列） | 补审修复 commit |
| build_report | B90 补审 | wired 11-17（补审 I3 修复：_measured_link_md 聚合按窗身份（事件索引）——同上口径，报告侧自持实现同修） | pytest tests/build_report → 74 passed（+1 dup-step 分列） | 补审修复 commit |
| calibrate_confidence | B92 补审 | wired 11-17（补审 C1/I2 修复：排除集 run_id+sha256 双层零交（sha 层堵同字节异 run_id——真实池 11/12 字节级训练泄漏实证）+排除锚缺失 fail-closed（exclusion_anchor_missing，空排除集须显式空清单）+CLI 入口补齐（python -m src.calibrate_confidence——修前 cannot be directly executed）） | pytest tests/calibrate_confidence → 15 passed（+3 sha 层/fail-closed/CLI） | 补审修复 commit |
| capture_monitor_spectrum | B93 补审 | wired 11-17（补审 F3 修复：子扫窗与 target_band 零交集→ValueError（单窗 enforce 同型拒收——修前静默产出窗外轴）；F7：看板"三件"文案勘正四件） | pytest tests/capture_monitor_spectrum+tests/view_calibration_status → 92 passed | 补审修复 commit |
 wired 11-15（R159：仪表页链路质量卡片 R70 三件套——模板 section#link-quality-area+原生 fetch+空态如实；端点 /api/link_quality 聚合 {samples/steps/by_step}（真串口源双列判别 link/source 非 sim——防旧夹具形状冒充）；挂载 instruments.html 追加 replace；SVG innerHTML 零外链口径注记） | pytest tests/build_link_quality_area+tests/serve_console → 161 passed（模板/聚合/空态 200/400 三族/挂载 12 新） | 本批 commit |
| record_run_streams | 授权轮 | wired 11-17（监测 center 注入正源：scenario_freq_hz 优先——GB 段子扫换频改写 backend.freq_hz 后采集段注入旧口径读到被改写 LO（R165 真机实证子扫窗平移 -1.5MHz）；场景键>R139 属性口径；+回归锁） | pytest tests/record_run_streams → 60 passed（+1 center 正源三形态） | 授权轮 commit |
| run_relative_gain_calibration | 授权轮 | wired 11-17（CLI --rx-channel 0/1 透传——接收口=丝印 RX2 定案配套；真机轮六档表落盘+压缩形态限界在案） | pytest tests/run_relative_gain_calibration → 12 passed | 授权轮 commit |
| write_b210_tx_stream | 授权轮② | wired 11-18（numpy 快速路径批量化：句柄能力位 accepts_numpy 分派——56MHz 宽带喂速使能件（修前逐样本规整 ~3M 样本/s 持续欠载）；B22 物化契约面（未声明句柄）逐字不变+守护用例；宽带轮 20MHz 五档 U≤1/档实证） | pytest tests/open_b210_backend → 132 passed（+1 快速路径/契约两径分派） | 授权轮② commit |
