# 责任文档：无人机链路抗干扰测试平台（重做版）

> 由 fn-divide 产出与独占更新；fn-implement 只读。进度与状态见 implementation.md。
> 职责字段是**重写规约**：凭职责详述 + 签名意图（输入/输出），必须能完美复现该函数功能。
> **实现期发现结构性变化（函数增/删/拆/并/职责或调用关系变化）必须回到 fn-divide 改本文档**（快速确认通道），不得只在代码里改。
> 需求依据：`fn_docs/requirements.md`（55 条 R，2026-10-11 细化版）；全部函数 `[新增]`（旧实现已删，无存量改造）。
> **演进轮（2026-10-13）**：域二十 R56–R75 新增块见文末（P1 块随 R 号标注）；旧块不动。涉及旧函数的接线改造以各块引言内「改造点·快速通道」变更说明登记（R56/R58/R59/R64/R68/R75 共 6 处），均在用户裁决"管线允许顺手改但逐条登记"授权内。
> **设备真值轮（2026-10-15）**：R94 设备接口真值同步（编号让号——并行演进轮④先占 R91–R93）——文档交付物+DEMO_CHECKLIST 常量行修订（改造点·快速通道登记于 R76 块）；旧块其余不动。
> **修订轮（2026-10-15）**：R90 手册结构 v2（单一真机方案+章级三件套；编号让号——并行缺陷修复会话先占 R88/R89）——文档交付物+两处既有函数改造点（check_demo_manual 契约 v2、prepare_demo_assets DEMO_CHECKLIST 单列化），改造点以各既有块引言内「改造点·快速通道（R90）」登记；旧块其余不动。
> **演进轮②（2026-10-14）**：域二十一 R76–R87 新增块见文末（R82 演示批、R87 延后为 P1）；旧块不动、无旧函数改造。**承载方式例外**：R77–R83 为手册章节文档交付物、R87 为真机复查过程交付物——矩阵注明"无代码单元"（规格=需求条目，结构自检经 check_demo_manual 承载、命令走查按批执行）；代码单元=prepare_demo_assets / check_demo_manual / 固件两工程（esp32_wifi_firmware、nrf24_link_firmware）及 Python 帧参考实现两叶。
> **审查收口轮（2026-11-01）**：域二十八 R131–R132——纯文档/台账交付物（无代码单元、无新函数、旧块零改动）：R131 手册与外围文档口径收口（九处锚点更正/丰富，手册面经 check_demo_manual 既有结构自检承载+grep 锚点验收，prepare_demo_assets 仅注释勘正、职责不变）；R132 台账两族格式对账（batches.md 删 B68–B71 四行+tracker.md 双段行改证据首段，验收=fn-doc-lint 错误数 675→618〔勘正：批前基线实测 678→批末 621，Ruling 在 tracker B72 节〕+grep 归零）。承载方式同 R124/R112 先例（矩阵括注交付物），不新开功能块。
> **台账加固轮（2026-11-01）**：域二十九 R133–R134（B72 对抗 F5+F6 裁决"立即立项"兑现）——R133 新功能块 replay_ledger_evidence（台账证据重放工具，一顶一叶）见文末；R134 历史证据行全量回改为数据交付物（矩阵括注+文末交付物节条目，同 R126 先例；验收经 R133 工具承载，环境依赖行豁免标注）。
> **演进轮⑪（2026-11-08）**：域三十五 R151–R155（sim 域识别域分离部署）——识别链功能块+交付物节见文末；新 shared resolve_domain_model（域解析单一真值，七处消费）；旧块不动（predict_style/train_classifier 既有块的改造以域三十五新块承载——演进模式只增不改）。
> **演进轮⑫（2026-11-15）**：域三十六至三十九 R156–R169（协议级评估链+识别语料深化+监测深化+数据清理）——功能块与交付物节见文末；新 shared start_serial_line_reader（串口行流读取基建，两 drive 共用）+新顶层 build_link_quality_area/calibrate_confidence/run_relative_gain_calibration；旧块不动（drive_*/run_baseline_check/guard_compliance/validate_scenario_schema/build_report/execute_gb42590_protocol/predict_style/open_b210_backend/capture_monitor_spectrum/view_calibration_status 的改造以⑫新块承载）。
> **演进轮⑭（2026-11-24）**：域四十一至四十四 R173–R200（阶梯测法修正、识别发射段口径与离线评测、配对数据资产与联合采集、社区发布与短文）——功能块、共享函数与交付物批见文末；新顶层 tx_watchdog／wait_for_link_ready／esp32_leg_direct／cv_realdevice／verify_capture_round／freeze_artifacts／export_release／build_dataset_release／validate_dataset_release／verify_note_numbers；新 shared start_repeating_tx（含叶 repeating_tx_blocks）／record_emission_span／frame_exposed／wilson_interval／judge_cells_from_events；旧块不动——run_power_ladder、execute_gb42590_protocol、run_baseline_check、validate_scenario_schema、esp32_wifi_firmware、normalize_kpi、drive_nrf24_link、drive_esp32_link、record_run_streams、execute_scenario、build_report、build_link_quality_area、verify_report_traceability、predict_style、train_classifier、write_sigmf_recording、run_demo、load_scenario 的改造，以及 shared failure_section_body（模块 render_failure_section）／build_joint_feature／build_recording_facts 的改造，均以演进轮⑭新块承载（演进模式只增不改）。九个既有子函数此前未入树，随本轮改造登记：_drain_queue、_aggregate_window、_open_dut_source、_check_envelope_keys、_advance、_measured_link_md、_failure_md、_read_power_steps、_aggregate_by_step。承载方式例外：R187 由 cv_realdevice 的子函数 logreg_arm 承载；R182、R191、R192、R195、R198 为无代码单元交付物。**勘正**：需求 R175"内容"所引 recompute_failure_aggregates 已于 B54 删除——逐档窗边界实际在 build_report._measured_link_md 与 build_link_quality_area._read_power_steps／_aggregate_by_step，本文件按实际函数划分。
> **演进轮⑭进入门口快速通道（2026-11-24，fn-implement 批表门口用户批准"批准，子代理逐函数"）**：①补列 shared 读取口 current_emission_span（record_emission_span 之叶——原划分只写了"读取入口"未立函数；normalize_kpi 判 exposed 必需）；②脚本型新顶层的入口路径按仓内先例定为 `src/<名>/`＋`__main__.py`（`python -m src.<名>`；先例＝run_leakage_calibration／run_relative_gain_calibration／calibrate_confidence／replay_ledger_evidence），文末八个"脚本入口：scripts/…"括注就地勘正；③attach_kpi_to_annotations 的返回形状勘正为 (标注列表, 写入条数)。三处均不改职责与调用关系，属勘正而非结构重划；台账见 implementation/tracker.md 进入五步（演进轮⑭）节 Ruling 行。

## 结构概览（纯结构，不带职责）

- load_scenario ← R1
  - validate_scenario_schema
  - normalize_scenario
- manage_run ← R2
  - create_run_workspace
  - append_run_log
  - finalize_run
- manage_backend_registry ← R3
  - register_backend
  - lookup_backend
- open_b210_backend ← R4
  - configure_b210_channels
  - write_b210_tx_stream
  - read_b210_rx_stream
  - get_tx_gain
- open_sim_backend ← R5
  - loopback_sim_stream
- open_replay_backend ← R6
  - read_sigmf_timeline
- autodetect_backend ← R7
  - probe_uhd_devices
- create_visa_driver ← R8
  - exchange_scpi
- synthesize_style ← R9
  - check_style_params
  - gen_tone
  - gen_sweep
  - gen_chirp
  - gen_bandlimited_noise
  - gen_partial_band
  - gen_pulse
  - compose_jamming
- switch_style ← R10
  - lookup_style_recipe
- run_power_ladder ← R11
  - plan_ladder_steps
- set_channel_attenuation ← R12
  - plan_attenuator_combo
  - _dispatch_backend
- map_distance_to_loss ← R13
  - compute_pathloss
- lookup_jsr ← R14
- resolve_clock_reference ← R15
  - probe_gpsdo_status
- capture_monitor_spectrum ← R16
  - enforce_bandwidth_limit
- compute_spectrum_stats ← R17
  - estimate_snr
  - check_flatness
- drive_esp32_link ← R18
  - parse_esp32_frame
- drive_nrf24_link ← R19
  - parse_nrf24_frame
- simulate_link_degradation ← R20
  - apply_cliff_model
- normalize_kpi ← R21
  - compute_per
- record_run_streams ← R22
  - compute_alignment_error
- execute_gb42590_protocol ← R23
  - check_failure
  - record_failure_level
- run_baseline_check ← R24
- plot_triple_curves ← R25
  - build_curve_frames
- compare_failure_boundaries ← R26
- write_sigmf_recording ← R27
  - annotate_truth_labels
- index_dataset ← R28
  - query_dataset
- make_spectrogram ← R29
- train_classifier ← R30
  - dispatch_remote_training
- grouped_cv_evaluate ← R31
  - make_group_splits
- predict_style ← R32
- run_emc_conduction_sim ← R33
- run_emc_radiation_sim ← R34
- run_emc_sweep ← R35
  - plan_frequency_sweep
- build_gain_calibration ← R36
  - check_monotonicity
- calibrate_leakage ← R37
- compensate_link_power ← R38
- open_sim_siggen ← R39
- open_sim_analyzer ← R40
- open_sim_mixer ← R41
  - upconvert_with_image_rejection
- open_sim_emi_receiver ← R42
- open_sim_attenuator ← R43
- run_demo ← R44
  - execute_scenario
- build_report ← R45
  - render_disclaimer_sections
  - assemble_frequency_plots
- verify_report_traceability ← R46
  - extract_report_numbers
- serve_console ← R47
  - create_console_app
- render_console_pages ← R48
  - build_scenario_cards
- push_realtime_kpi ← R49
  - measure_refresh_latency
  - trigger_emergency_stop
- update_ledger ← R50
  - locate_ledger_row
- audit_ledger ← R51
  - count_comment_ratio
- guard_compliance ← R52
  - check_power_cap
  - check_band_whitelist
  - check_env_declarations
- bridge_to_sitl ← R53
  - map_per_to_injection
- run_rl_policy ← R54
  - fallback_fixed_strategy
- run_rff_pipeline ← R55
- localize_console_assets ← R56
  - render_console_navigation
  - mount_console_extensions
- edit_scenario_ui ← R57
- stream_realtime_console ← R58
  - render_triple_stream_charts
- harden_emergency_stop ← R59
- serve_run_artifacts ← R60
  - render_report_html
- list_run_summaries ← R61
- view_failure_comparison ← R62
- browse_dataset_library ← R63
- launch_replay_run ← R64
  - build_replay_scenario
- launch_classifier_training ← R65
- view_cv_evaluation ← R66
- infer_style_entry ← R67
- demo_emc_flows ← R68 [P1]
- demo_instrument_panels ← R69 [P1]
- view_calibration_status ← R70 [P1]
- view_ledger_audit ← R71 [P1]
- demo_sitl_bridge ← R72 [P1]
- demo_rl_policy ← R73 [P1]
- demo_rff_pipeline ← R74 [P1]
- audit_responsibility_alignment ← R75
- prepare_demo_assets ← R76
  - seed_preset_scenarios
  - prewarm_demo_runs
- check_demo_manual ← R84（承载 R76–R84 各批手册结构自检）
- esp32_wifi_firmware ← R85
  - encode_esp32_frame
  - udp_stream_task
  - kpi_report_task
  - compose_esp32_frame
- nrf24_link_firmware ← R86
  - encode_nrf24_frame
  - esb_traffic_task
  - counter_report_task
  - compose_nrf24_frame
- tap_tx_window_blocks ← R88
  - _make_tick_dwell_cb
    - _pull_tick
- render_emc_flow_section ← R89
  - _emc_conduction_md
  - _emc_radiation_md
  - _emc_sweep_md
- 设备接口真值同步（文档交付物） ← R94
  （改造点·快速通道：prepare_demo_assets DEMO_CHECKLIST 第 9 行细分——见 R76 块追加注记）
- 手册结构修订 v2（文档交付物） ← R90
  （改造点·快速通道：check_demo_manual 契约 v2 ／ prepare_demo_assets DEMO_CHECKLIST 单列化——见各自块引言）
（域二十一另含无代码单元的交付物：手册各批章节文档 ← R76–R84、真机复查记录 ← R87——承载方式见矩阵；
  R90 修订交付物=总章 v2+26 章三件套化+附录同步——承载方式见矩阵）
（域二十二=R88/R89 登记缺陷闭合：涉及既有 wired 函数的改造点（run_power_ladder/execute_gb42590_protocol/run_demo._execute_stage/record_run_streams/run_demo._report_payload/build_report）均走快速通道，变更说明见各功能块引言；shared 新上提 normalize_monitor_block 见共享函数节）
（域二十三=R91/R92/R93 识别准确率协同改造：改造集中在既有顶层 predict_style（R91 规则路门控感知+R92 模板路分流——新叶 _signal_features/_extract_gate_segments/_rule_decision/_template_classify）与 grouped_cv_evaluate（R93 对齐回调 make_predict_style_callbacks+口径标注）、view_cv_evaluation（R93 默认注入）；改造点均走快速通道，变更说明见各既有块引言+域二十三功能块；shared 新上提 spectral_template_match 见共享函数节）
（域二十四=R95/R96/R97 真机发射功率→增益映射修复：open_b210_backend 增叶 get_tx_gain（R96 地基）；set_channel_attenuation 下发路径改造承载（R95 正增益映射+R97 记账如实化——详见文末域二十四功能块）；快速通道改造点 validate_scenario_schema（顶层键 tx_gain_db）/run_demo._backend_params（白名单+B210 基准注入）/build_report（未标定换算脚注）；shared 新增 resolve_base_tx_gain 见共享函数节）
（〔2026-11-24 勘正·同日复审账本漂移对账，原文不回改〕域二十五 R98–R115 在上文概览树遗漏 6 个新增顶层函数（正文对应功能块均在册、functions.md 已 wired）：`run_leakage_calibration ← R100`（子函数 `_capture_leakage_phase` / `_compute_coupling_db` / `_write_leakage_table`）、`read_scenario ← R103`、`guard_scenario_update ← R103`、`build_overview_area ← R104`（子函数 `_render_backend_block` / `_render_clock_block` / `_render_ledger_block` / `_render_recent_runs_block`）、`get_status_backend ← R104`、`get_status_clock ← R104`；另 `R172` 无代码单元交付物见正文 L3210。）

- create_console_app ← R116, R120（改进轮改造：openapi 500 修复/场景文件口径统一）
- build_dataset_area ← R117（改造：错误原因上屏）
- build_rff_pipeline_area + build_emc_area ← R118（改造：表单错误原因上屏）
- serve_console ← R119（改造：端口探测三态）
- run_power_ladder ← R121（测试面承载：attenuation 16 键钉住）
- serve_run_artifacts ← R125（改造：重校验按钮 + 叶 _reverify_report）
- execute_scenario + record_run_streams ← R127（改造：distance 录音交窗；叶 _run_distance/_recording_ctx）
- probe_serial_ports ← R128
  - _classify_link_lines
- replay_ledger_evidence ← R133
  - _extract_evidence_command
- attach_tx_stats ← R135（域三十：TX 发送统计落盘；收尾补写 _attach_* 同款）
- write_b210_tx_stream（改造承载） ← R135, R136（域三十：异常统计挂载+逐块发送记录）
  - B210Backend.start_tx（改造：异常兜底+log 回调透传）
- write_b210_tx_stream（改造承载·docstring 收口） ← R170（域四十：numpy 硬依赖宣称如实化——行为与签名零变）
- probe_b54_corpus ← R171（域四十：树外既有脚本首次入树——批量复算逐行进度输出）
- execute_scenario / execute_gb42590_protocol（改造：start_tx 调用点传 ctx["log"]） ← R136
- run_power_ladder（改造承载） ← R137（域三十一：rung_tx_cb 每档发射钩子）
- execute_gb42590_protocol + execute_scenario（改造承载） ← R137, R138（每档重发接线+时长旋钮接线）
  - _build_style_params（改造：注入解析后 n_samples）
    - resolve_tx_n_samples（新增：时长优先级三档+2²⁶ 护栏）
  - _assemble_distance_tx_window（改造：装配期单发移除，iq 供档循环）
  - _run_distance（改造：每可达档先增益后发射）
- gen_sweep（改造：n_samples 统一） ← R138
- capture_monitor_spectrum（改造承载） ← R139（域三十二：轴绑定真实采样率——窄带如实）
  - enforce_bandwidth_limit（改造：带宽不足收窄单窗+center 入参）
  - record_run_streams（改造：注入真实 fs/LO 采集参数）
- predict_style（改造承载：全块取数+无信号拒识） ← R140, R141（域三十三：blk0→全块+拒识契约）
  - _from_sigmf（改造：首块 → 全块依块序拼接）
  - _emission_absent（新增：发射段存在性判据纯函数）
- train_classifier + predict_style（改造承载：谱+轨迹联合特征三处同源） ← R142（域三十三：时均谱同构破解）
  - _scoped_profile（改造：谱向量 → 联合特征向量）
  - _predict_one（改造：拒识分支插入+模板路联合向量）
  - _signal_features（改造：轨迹段计算上提 shared）
- create_console_app + render_console_pages + report_view_area + dataset_area + comparison_area（改造承载：列表分页与搜索） ← R146, R147, R148, R149, R150（域三十四：/api/runs 服务端分页+四页区消费）
- predict_style + train_classifier（改造承载：域感知分派与域隔离训练） ← R151, R152, R153（域三十五：sim 域识别域分离——识别链按 backend 选域模型+训练域隔离+规则路 bln 护栏）〔概览勘正 2026-11-08：上三条目子行原错挂本位置之下的域三十四条目，已归位 R142 条目下〕
- drive_nrf24_link + drive_esp32_link（改造承载：帧流读线程接入）← R156（域三十六：协议级评估——串口行流读线程不阻塞编排）
  - start_serial_line_reader（新增 shared：非侵入开串口+读线程+行队列）
- run_baseline_check（改造承载：判据窗帧数口径）← R157（真串口链 min_frames 分档）
- guard_compliance + validate_scenario_schema（改造承载：dut 频率键与频差守卫）← R158（dut_freq_hz+同/邻信道注记+2476 族）
- build_link_quality_area（新增）+ build_report（改造承载：档位-PER 关联呈现）← R159（仪表卡片+报告实测曲线）
- execute_gb42590_protocol（改造承载：pb 部分带合法）← R162（_check_bandwidth 判据改写+补采）
- calibrate_confidence（新增）+ predict_style（改造承载：置信度校准）← R164（temperature scaling+cal_conf）
- open_b210_backend + capture_monitor_spectrum（改造承载：子扫段间真调谐）← R165（set_rx_freq+段轮转+轴标注）
- run_relative_gain_calibration（新增）+ view_calibration_status（改造承载：相对增益标定）← R166
- 交付物批：R160（真机验证轮）/R161·R163·R169（语料三合一）/R167·R168（清理二合一）——无代码单元
  - resolve_domain_model（新增 shared：backend→domain+域模型路径+跨域校验）
  - _from_sigmf（改造：补读 SigMF global jam:backend 透出）
  - _from_dataset_query（改造：entry backend 直取透出）
  - _predict_one（改造：domain 透传进结果行）
  - _rule_decision（改造：pulse 首判据谱平坦护栏——R153）
  - launch_classifier_training / infer_style_entry / view_cv_evaluation / build_report / serve_console（改造：模型路径五消费点经 resolve_domain_model 按域解析——R152）
- run_power_ladder（改造承载：失效不中断，走完全部档位）← R200（域四十一）
  - read_stopped_early（新增：协议结果 stopped_early 的读回口径——存量早停 run 回读为 true）
- execute_gb42590_protocol（改造承载：判据窗与发射窗对齐+判据数据入账+可判帧门槛+链路连通等待+失效仅首次记录）← R173, R174, R176, R181, R200
  - _make_failure_cb（改造：window 模式不排空/窗内 tick/finally 停发射/judge_window 事件/失效仅首次记录）
    - start_level_emission（新增：按 emission_span 启动本档发射）
      - start_repeating_tx（新增 shared：循环发射线程——与自漏标定 _start_tx_thread 同构，标定模块的私有实现不动）
        - repeating_tx_blocks（新增 shared：同一 IQ 块循环产出的迭代器）
      - record_emission_span（新增 shared：登记当前发射区间起止——stop_level_emission 亦调用）
        - current_emission_span（新增 shared：读取当前发射区间或 None——normalize_kpi 直接读取；_make_failure_cb 读取后传给 summarize_judge_window）
    - stop_level_emission（新增：停本档循环发射并取发射终点）
    - summarize_judge_window（新增：判据窗汇总——judge_window 事件体）
      - frame_exposed（新增 shared：帧是否暴露——normalize_kpi 亦调用）
      - wilson_interval（新增 shared：Wilson 95% 区间——collect_link_quality 的存量口径亦调用；judge_cells_from_events 只照抄事件里的区间、不调它〔2026-11-26 B102 批间门更正〕）
    - _drain_queue（改造：window 模式不排空——既有子函数首次入树）
    - _aggregate_window（改造：计可判帧数与发包/丢包增量——既有子函数首次入树）
    - check_failure（改造：可判帧不足→不可比，不判失效）
  - _open_dut_source（改造：dut.link_ready_timeout_s 读取与校验——既有子函数首次入树）
- run_baseline_check（改造承载：可判帧门槛+insufficient_baseline_judged）← R174
- tx_watchdog（新增：单档 20 秒/单轮累计 240 秒发射看门狗）← R178
  - arm_level_watchdog（新增：单档计时器——到期置停旗并回调记事件）
  - check_run_emission_budget（新增：单轮累计发射时长判定）
  - validate_watchdog_setup（新增：发射前校验看门狗参数——批间门补列）
- wait_for_link_ready（新增：基线前等链路连通，超时 link_not_ready 且零发射）← R181
- validate_scenario_schema（改造承载：emission_span/sigmf_path/speed 信封键与 dwell_s 窗长校验）← R173, R180, R193
  - _check_envelope_keys（改造：新键形状校验——既有子函数首次入树）
- esp32_wifi_firmware（改造承载：发包节拍 500→100 ms）← R179
  - udp_stream_task（改造：kTxIntervalMs 常量）
- normalize_kpi（改造承载：kpi 行追加 sent_delta/lost_delta/err_delta/exposed）← R176
- drive_nrf24_link + drive_esp32_link（改造承载：样本 dict 携带原始增量与帧到达时刻）← R176
- record_run_streams（改造承载：KPI_HEADER 与行写入含新四列；录制起点经 facts.window 透出）← R176, R188
  - _advance（改造：表头与行序列化——既有子函数首次入树）
  - append_kpi_rows（改造：重追加行含新四列）
- execute_scenario（改造承载：距离档 kpi 行写入含新四列）← R176
  - append_distance_kpi_rows（改造）
- build_report（改造承载：逐档窗上界取 ladder_stop 或 protocol_stop+失效节与实测对照节逐格增列）← R175, R177
  - _measured_link_md（改造：窗上界截断+逐格增列——既有子函数首次入树）
  - _failure_md（改造：失效节格数据经 shared 同源——既有子函数首次入树）
    - judge_cells_from_events（新增 shared：events→逐格单元——verify_report_traceability、collect_link_quality、attach_kpi_to_annotations 亦调用）
    - failure_section_body（改造 shared：模块 render_failure_section——失效节逐格增列，节体仍单一来源）
- build_link_quality_area（改造承载：窗上界截断+逐格区间）← R175, R177
  - _read_power_steps（改造：窗上界——既有子函数首次入树）
  - _aggregate_by_step（改造：逐格增计数与区间——既有子函数首次入树）
  - collect_link_quality（改造：新 run 取 judge_window 事件、存量回退帧级区间）
- verify_report_traceability（改造承载：失效节重生成同步新列）← R177
  - _failure_entries_from_events（改造：经 judge_cells_from_events 取格）
- predict_style（改造承载：块功率加滞回门控+按特征版本取特征）← R184, R185
  - _signal_features（改造：门控改块掩码并透出门控状态）
    - _block_power_gate（新增：块对数功率+分位底噪+滞回开合掩码）
  - _extract_gate_segments（改造：三态 gated/contiguous/fallback_full）
  - _predict_one（改造：结果行 gate/gate_duty；按 feature_version 取特征）
  - _load_model（改造：透出 feature_version）
- train_classifier（改造承载：门控同源消费+特征版本登记+两类新特征）← R184, R185
  - _scoped_profile（改造：train_meta.feature_version）
  - build_joint_feature（改造 shared：追加占用带宽与帧间谱相关）
    - occupied_bandwidth_feature（新增 shared 叶：−10 dB 占用带宽与占比）
    - frame_spectral_correlation（新增 shared 叶：相邻帧功率谱相关中位数）
- write_sigmf_recording（改造承载：标注跨度按实际发射起止+逐档 KPI 写入标注）← R188, R189
  - annotation_span_from_tx（新增：发射区间→样本跨度+质量标注）
  - _backfill_annotation_spans（改造：有发射区间则优先，无则沿旧法）
  - attach_kpi_to_annotations（新增：逐档 KPI 并入标注）
  - build_recording_facts（改造 shared：window 落实+携带发射区间与逐档 KPI）
- run_demo（改造承载：replay 后端延迟注册）← R193
  - _execute_pipeline（改造：backend=replay 时显式导入注册）
- load_scenario（改造承载：_ENVELOPE_KEYS 增 sigmf_path/speed）← R193
- esp32_leg_direct（新增：ESP32 直测兜底脚本，条件触发）← R183 [P1]
  - stream_level_emission（新增：持续辐射——复用 shared start_repeating_tx）
  - collect_level_kpi（新增：读窗内 KPI 帧并汇总——复用 summarize_judge_window）
  - write_probe_run_dir（新增：产出与正式 run 同构目录）
- cv_realdevice（新增：真机域离线交叉验证脚本）← R186, R187
  - leave_one_out_evaluate（新增：录音级/配置级留一）
  - bootstrap_interval（新增：录音级自助区间）
  - gate_fallback_counts（新增：六类 fallback_full 计数与 in-sample 命中）
  - logreg_arm（新增：numpy 逻辑回归对照臂）← R187
    - fit_logreg（新增）
    - predict_logreg（新增）
- verify_capture_round（新增：联合采集轮机读对账）← R190
  - paired_runs_by_link（新增）
  - exposure_check（新增）
  - config_signature_count（新增）
  - verify_annotation_kpi（新增：标注 KPI 对 judge_window 事件逐条对账——R189 验收命令的载体）
- freeze_artifacts（新增：模型与标定表受跟踪副本+SHA256SUMS）← R194 [P1]
  - write_sha_manifest（新增）
- export_release（新增：精简发布仓导出与自检）← R196 [P1]
  - collect_whitelist_files（新增）
  - scan_release_for_secrets（新增：设备序列号字面量与本机绝对路径机扫——R195 验收的载体）
  - write_release_manifest（新增）
- build_dataset_release（新增：数据集精简子集+索引）← R197 [P1]
  - trim_to_annotations（新增）
  - write_dataset_index（新增）
- validate_dataset_release（新增：数据集本地校验）← R197 [P1]
  - check_pairs_and_hashes（新增）
  - check_index_fields（新增）
  - check_paired_kpi（新增）
- verify_note_numbers（新增：短文数字→快照复算对照）← R199 [P1]
- 交付物批：R180（ESP32 场景族两件）/R182（ESP32 基线根因排查与修复）/R190（联合采集轮）/R191（在册口径勘正包）/R192（旧 run 口径标签）/R195（清洗·双许可·英文 README）/R197（datasheet 与 Zenodo 发布）/R198（jam: 扩展 issue）/R199（短文）——无代码单元（规格=需求条目；R182 的修复落点待根因明确后经快速通道回本阶段登记）

## 需求覆盖矩阵（P1 在 R 号后标注；非功能约束不进矩阵，fn-close 终检对照 requirements 非功能节）

| 需求 | 顶层函数 |
|---|---|
| R1 | load_scenario |
| R2 | manage_run |
| R3 | manage_backend_registry |
| R4 | open_b210_backend |
| R5 | open_sim_backend |
| R6 | open_replay_backend |
| R7 | autodetect_backend |
| R8 [P1] | create_visa_driver |
| R9 | synthesize_style |
| R10 | switch_style |
| R11 | run_power_ladder |
| R12 | set_channel_attenuation |
| R13 | map_distance_to_loss |
| R14 | lookup_jsr |
| R15 [P1] | resolve_clock_reference |
| R16 | capture_monitor_spectrum |
| R17 | compute_spectrum_stats |
| R18 | drive_esp32_link |
| R19 | drive_nrf24_link |
| R20 | simulate_link_degradation |
| R21 | normalize_kpi |
| R22 | record_run_streams |
| R23 | execute_gb42590_protocol |
| R24 | run_baseline_check |
| R25 | plot_triple_curves |
| R26 | compare_failure_boundaries |
| R27 | write_sigmf_recording |
| R28 | index_dataset |
| R29 | make_spectrogram |
| R30 | train_classifier |
| R31 | grouped_cv_evaluate |
| R32 | predict_style |
| R33 [P1] | run_emc_conduction_sim |
| R34 [P1] | run_emc_radiation_sim |
| R35 [P1] | run_emc_sweep |
| R36 | build_gain_calibration |
| R37 | calibrate_leakage |
| R38 | compensate_link_power |
| R39 [P1] | open_sim_siggen |
| R40 [P1] | open_sim_analyzer |
| R41 [P1] | open_sim_mixer |
| R42 [P1] | open_sim_emi_receiver |
| R43 [P1] | open_sim_attenuator |
| R44 | run_demo |
| R45 | build_report |
| R46 | verify_report_traceability |
| R47 | serve_console |
| R48 | render_console_pages |
| R49 | push_realtime_kpi |
| R50 | update_ledger |
| R51 | audit_ledger |
| R52 | guard_compliance |
| R53 [P1] | bridge_to_sitl |
| R54 [P1] | run_rl_policy |
| R55 [P1] | run_rff_pipeline |
| R56 | localize_console_assets |
| R57 | edit_scenario_ui |
| R58 | stream_realtime_console |
| R59 | harden_emergency_stop |
| R60 | serve_run_artifacts |
| R61 | list_run_summaries |
| R62 | view_failure_comparison |
| R63 | browse_dataset_library |
| R64 | launch_replay_run |
| R65 | launch_classifier_training |
| R66 | view_cv_evaluation |
| R67 | infer_style_entry |
| R68 [P1] | demo_emc_flows |
| R69 [P1] | demo_instrument_panels |
| R70 [P1] | view_calibration_status |
| R71 [P1] | view_ledger_audit |
| R72 [P1] | demo_sitl_bridge |
| R73 [P1] | demo_rl_policy |
| R74 [P1] | demo_rff_pipeline |
| R75 | audit_responsibility_alignment |
| R76 | prepare_demo_assets（手册总章文档交付物另见需求条目） |
| R77 | （文档交付物：测评核心五章；无代码单元——结构自检 check_demo_manual、命令走查按批） |
| R78 | （文档交付物：记录与报告四章；无代码单元——同上） |
| R79 | （文档交付物：AI 识别章；无代码单元——同上） |
| R80 | （文档交付物：模拟与扩展三章；无代码单元——同上） |
| R81 | （文档交付物：安全与台账二章；无代码单元——同上） |
| R82 [P1] | （文档交付物：二期进阶三章；无代码单元——同上） |
| R83 | （文档交付物：操控台七页章；无代码单元——同上） |
| R84 | check_demo_manual（附录与总装文档交付物另见需求条目） |
| R85 | esp32_wifi_firmware（+Python 叶 compose_esp32_frame） |
| R86 | nrf24_link_firmware（+Python 叶 compose_nrf24_frame） |
| R87 [P1·延后] | （过程交付物：真机复查记录——设备在位后按用户命令触发；无代码单元） |
| R90 | 手册结构修订 v2（文档交付物：总章/26 章/附录重写，无新代码单元）+ 改造点：check_demo_manual、prepare_demo_assets |
| R94 | 设备接口真值同步（文档交付物：手册 0.1/0.2/0.3/边界表/残留清扫）+ 改造点：prepare_demo_assets（DEMO_CHECKLIST 行细分） |
| R88 | tap_tx_window_blocks（+四处快速通道改造点：run_power_ladder 增 dwell_cb 缝、execute_gb42590_protocol 装配接线、run_demo._execute_stage 停检凭据贯通、record_run_streams 监测源前置消费——详见功能块引言） |
| R89 | render_emc_flow_section（+两处快速通道改造点：run_demo._report_payload 三形状映射、build_report EMC 段入口切换——详见功能块引言） |
| R91 | predict_style（改造承载：_classify_dummy 门控感知两级分类——新增叶 _signal_features/_extract_gate_segments/_rule_decision；详见域二十三功能块） |
| R92 | predict_style（改造承载：_predict_one 模板路分流+新增叶 _template_classify；shared 新上提 spectral_template_match——详见域二十三功能块） |
| R93 | grouped_cv_evaluate（改造承载：新增叶 make_predict_style_callbacks 对齐回调+口径标注；view_cv_evaluation 默认注入——详见域二十三功能块） |
| R96 | open_b210_backend（改造承载：新增叶 get_tx_gain+_METHOD_NAMES 注册——详见文末域二十四功能块；SimBackend 有意不补） |
| R95 | set_channel_attenuation（改造承载：_dispatch_backend 正增益映射+事件双列；shared 新增 resolve_base_tx_gain；快速通道改造点：validate_scenario_schema 顶层键 tx_gain_db、run_demo._backend_params 白名单+基准注入——详见文末域二十四功能块） |
| R97 | set_channel_attenuation（改造承载：记账如实化——粗档 gain_budget 标注/地板正值适配/sim 有意保留注记；快速通道改造点：build_report 未标定换算脚注——详见文末域二十四功能块） |
| R98 | tap_tx_window_blocks（改造承载：B210 采集线程+交窗时间戳；shared normalize_monitor_block 改造——详见域二十六） |
| R99 | run_power_ladder（测试面：power_step 键集按后端形态逐键钉住；无代码改动） |
| R100 | run_leakage_calibration（新增顶层；叶 _capture_leakage_phase/_compute_coupling_db/_write_leakage_table） |
| R101 | view_calibration_status（改造承载：空表/路径边界如实化+文档口径） |
| R102 | train_classifier（测试面：零匹配原文+缺省路径语义）+ index_dataset（DEFAULT_* 用例）——测试双函数承载 |
| R103 | edit_scenario_ui（改造）+ read_scenario（新增 GET 端点）+ guard_scenario_update（新增 PUT 守卫） |
| R104 | build_overview_area（新增 UI 区块）+ get_status_backend/get_status_clock（新增状态端点） |
| R105 | render_failure_section（新增 shared：失效节单一渲染）+ build_report（改造：消费共享渲染，不再写清单）+ verify_report_traceability（改造：整节重生成逐字比对）+ run_demo（改造：校验后置 result.json 落盘后） |
| R106 | record_run_streams（改造承载：facts 真值）+ write_sigmf_recording（改造：标注回填）；shared build_recording_facts |
| R107 | resolve_models_dir（新增 shared；改造点 launch_classifier_training/list_model_files/infer_style_entry/view_cv_evaluation/build_report） |
| R108 | execute_scenario（改造承载：距离档供给）+ simulate_link_degradation（改造：距离-JSR 耦合） |
| R109 | run_demo（改造承载：固定衰减基线）+ set_channel_attenuation（改造：基线叠加）+ validate_scenario_schema（快速通道：atten_db 白名单） |
| R110 | render_console_pages（改造承载：场景卡事件刷新）+ edit_scenario_ui（事件派发） |
| R111 | browse_dataset_library（改造承载：可回放过滤+旧录音标注） |
| R112 | check_demo_manual（改造承载：文档契约同步；文档交付） |
| R113 | predict_style（改造承载：裸模型回退 note） |
| R114 | serve_console（改造承载：端口重启提示） |
| R115 | demo_rff_pipeline（改造承载：拒跑文案分支） |
| R116 | create_console_app |
| R117 | build_dataset_area |
| R118 | build_rff_pipeline_area, build_emc_area |
| R119 | serve_console（叶 _port_in_use） |
| R120 | create_console_app |
| R121 | run_power_ladder |
| R122 | （本期跳过——用户裁决 2026-10-21：落点在插件缓存，非本仓范围） |
| R123 | （本期跳过——用户裁决 2026-10-21：同 R122） |
| R124 | （文档交付物：台账维护——无代码单元，同 R77 先例） |
| R125 | serve_run_artifacts（叶 _reverify_report） |
| R126 | （数据交付物：真模型训练动作——无代码单元；训练/识别经既有 launch_classifier_training/predict_style 测试面验收） |
| R127 | execute_scenario, record_run_streams（叶 _run_distance, _recording_ctx） |
| R128 | probe_serial_ports（复用既有叶 parse_esp32_frame/parse_nrf24_frame） |
| R129 | （过程交付物：pio 构建+烧录动作——无代码单元，同 R87 先例） |
| R130 | （数据/过程交付物：真机闭环——无代码单元，同 R126 先例；经 execute_scenario/record_run_streams/index_dataset/train_classifier/infer_style_entry 既有面承载） |
| R131 | （文档交付物：手册四处更正/丰富+外围五处勘正——无代码单元，同 R112 先例；手册面经 check_demo_manual 既有结构自检承载+逐处 grep 锚点验收；prepare_demo_assets 仅注释勘正、职责不变） |
| R132 | （文档交付物：台账两族格式对账——无代码单元，同 R124 先例；验收=fn-doc-lint 错误数 675→618〔勘正：678→621，Ruling 在 tracker B72 节〕+batches 行与双段行 grep 归零） |
| R133 | replay_ledger_evidence（叶 _extract_evidence_command） |
| R134 | （数据交付物：tracker 历史证据行全量回改单引号整串——无代码单元，同 R126 先例；验收经 R133 replay_ledger_evidence 既有面承载，环境依赖行豁免标注） |
| R135 | attach_tx_stats（改造承载链：write_b210_tx_stream 异常统计挂载+B210Backend.start_tx 异常兜底；user-guide 判读两句=文档面随验收） |
| R136 | write_b210_tx_stream（改造承载：逐块发送记录+汇总；B210Backend.start_tx log 透传+编排调用点 execute_scenario/execute_gb42590_protocol 传 ctx["log"]） |
| R137 | run_power_ladder（改造承载：rung_tx_cb 每档发射钩子）+ execute_gb42590_protocol / _assemble_distance_tx_window / _run_distance / execute_scenario（改造接线：先增益后发射+装配期单发移除）；含 sim_delivery ⑤b/N3 判据族口径改写（测试面随批如实改写非放松） |
| R138 | _build_style_params（改造承载：注入解析后 n_samples，叶 resolve_tx_n_samples=显式 n_samples>duration_s×fs>dwell_s×fs 三档+2²⁶ 上限护栏）+ gen_sweep（改造：n_samples 统一，duration_s 兼容保留）；含 11 内置场景 duration_s 行清理（B76 勘正：立项估 14 系误计）+手册两句（数据/文档面随验收） |
| R139 | capture_monitor_spectrum（改造承载：轴频点=LO+fftshift(fftfreq(nfft,1/真实 fs))+收窄声明透传）+ enforce_bandwidth_limit（改造：带宽不足收窄单窗——结构性 center 入参经本块申报）+ record_run_streams（改造：monitor_params 注入 backend 真实 fs/LO）；含手册两句+限制 17 收口（文档面随批）+capture/enforce 两测试文件轴断言族随新语义改写（测试面） |
| R140 | predict_style（改造承载：_from_sigmf 首块→全块依块序拼接+摘要口径如实——_from_dataset_query 经其复用自然继承；sim 单块=首块行为零变化） |
| R141 | predict_style（改造承载：_predict_one 前置拒识分支——④谱图后⑤分流前，新叶 _emission_absent=发射段存在性判据纯函数；no_signal 状态沿 _fail 族形状 recognized=False，AI 页/infer_style_entry 透传链零改；规则路/模板路统一生效） |
| R142 | train_classifier（改造承载：_scoped_profile 谱向量→联合向量）+ predict_style（改造承载：_predict_one 模板路 profile→联合向量、_signal_features 轨迹段上提消重复）+ shared 新增 build_track_scalars/build_joint_feature（"训练=评测=部署"联合口径承载，先例 spectral_template_match 同型；评测侧 grouped_cv_evaluate/view_cv_evaluation 经 make_predict_style_callbacks 部署同源回调自动继承零改；spectral_template_match 纯欧氏零改——向量变长自动兼容，旧模型纯谱维度不匹配经既有 ValueError 回退规则路链如实 note） |
| R143 | （数据交付物：坏样本删除+对账——无代码单元，同 R126 先例；**前置顺序约束=R140/R141 a 级复核完成后执行**；经 index_dataset 既有面承载） |
| R144 | （数据/过程交付物：TX 修复后采集 30 条+held-out 清单登记——无代码单元，同 R130 先例；数据面补 3 类 record 场景 yaml+经 execute_scenario/record_run_streams/index_dataset 既有面承载） |
| R145 | （数据/过程交付物：重训+三级终验证据落档——无代码单元，同 R126/R130 先例；经 train_classifier/predict_style/grouped_cv_evaluate 既有面承载） |
| R146 | create_console_app（改造承载：/api/runs list_runs 分页 limit/offset/q+响应五键——count 语义变更注记在块） |
| R147 | render_console_pages（改造承载：运行页列表分页渲染+翻页控件+防抖搜索框+总数行） |
| R148 | run_list_area（改造承载·快速通道勘正 2026-11-07：报告中心运行列表表格前端分页+本地搜索——原申报 report_view_area 系误认，#run-list 挂载点本体=list_run_summaries 表格（R61），view 区旧链接列表分支为被覆盖的重复写者随批移除） |
| R149 | dataset_area（改造承载：卡片区前端分页+本地搜索；browse API 与 footer 语义零变） |
| R150 | run_list_area（改造承载·快速通道勘正 2026-11-07：对比区无独立选卡列表——选卡=R61 表格 run-select 勾选同页协作，实际工作=勾选**跨页保留**（分页重渲染丢 checked 的修复：持久集+恢复+已勾数披露）；comparison_area 消费面零改） |
| R151 | predict_style（改造承载：识别链域感知——_from_sigmf 补读 jam:backend/_from_dataset_query entry 直取→domain 映射；model=None 缺省路径经 shared resolve_domain_model 按域选模型文件；结果行增 domain 键；显式 model 参数不分派零扰动） |
| R152 | train_classifier（改造承载：域隔离训练主承载——query backend 推域+缺省 out_path 域文件+train_meta domain 键+跨域覆写拒绝）+ 五消费点改造（launch_classifier_training/infer_style_entry/view_cv_evaluation/build_report/serve_console 硬编码文件名改经 resolve_domain_model；真机域文件名与 B82 回归锁路径零动） |
| R153 | predict_style（改造承载·私有叶 _rule_decision：pulse 首判据加谱平坦护栏——门控占空+周期命中且 ripple20 表明谱平坦时不判 pulse 落 bln 判据；其余四类判定序零动；双守断言=bln 翻正+真 pulse 不误伤）——无独立顶层（判定逻辑内嵌识别链，先例同 R141 挂 predict_style 块） |
| R154 | （数据/过程交付物：sim 域模板训练落库 style_classifier_sim.json——无代码单元，同 R126/R145 先例；经 train_classifier 既有面（R152 改造后）承载；确定性抽签 held-out 每类≥1+零交集断言） |
| R155 | （数据/过程交付物：四级终验证据落档——无代码单元，同 R145 先例；a 存量翻正/b held-out 六类各≥1/c CV 对照 0.9740807715491259/d 真机 9/10 锁+全量绿，经 predict_style/view_cv_evaluation/test_b82_heldout_regression/fn-check 既有面承载） |
| R156 | drive_nrf24_link+drive_esp32_link（改造承载：serial 源改经 shared start_serial_line_reader 读线程行队列——非侵入开串口/无帧不阻塞/急停 join 次序/语义零变） |
| R157 | run_baseline_check（改造承载：真串口链帧数口径 min_frames=10 分档+insufficient_baseline_frames——sim/replay 逐位零变） |
| R158 | guard_compliance（改造承载：频差守卫第四条款——同/邻信道注记不拒）+validate_scenario_schema（dut_freq_hz 键带内域校验，缺省零变）+2476 场景族三件随块 |
| R159 | build_link_quality_area（新增：仪表页链路质量卡片——R70 先例三件套）+build_report（改造承载：失效对比节实测 vs sim 模型对照曲线，无数据缺省不画） |
| R160 | （数据/过程交付物：双链真机验证轮——无代码单元，同 R129 先例；同信道+邻信道实测 PER 曲线落档，发射逐次授权） |
| R161 | （数据/过程交付物：sim ladder 语料——无代码单元；采集/重训/锁同步经既有面，B88 playbook） |
| R162 | execute_gb42590_protocol（改造承载：_check_bandwidth 部分带合法——fraction<1 不拒+partial_band_occupied 事件键+口径脚注；补采交付物随块待授权轮） |
| R163 | （数据/过程交付物：组合变体观察考卷——无代码单元披露层，不设门槛不动锁） |
| R164 | calibrate_confidence（新增：temperature scaling 校准入口——独立校准集/NLL 求T/写模型 calibration 节）+predict_style（改造承载：cal_conf 键读 T 应用，T=1 退化锚） |
| R165 | open_b210_backend（改造承载：新增 set_rx_freq 换频方法+注册表；SimBackend 有意不补——鸭子判据沿 R96）+capture_monitor_spectrum（改造承载：subscan 段轮转编排+段标注+轴绑定；sim 轴标注轮转语义如实） |
| R166 | run_relative_gain_calibration（新增：相对增益标定入口——run_leakage_calibration 三同构）+view_calibration_status（改造承载：relative_gain 表状态呈现） |
| R167 | （数据/过程交付物：demo 场景族轴口径重采——无代码单元，新增非改旧；清单=手册演示章引用集） |
| R168 | （数据/过程交付物：111 条无录音空壳清理——无代码单元，B80 四断言同构） |
| R169 | （数据/过程交付物：语料库组合变体扩充 22→约 50——无代码单元，与 R163 同批） |
| R170 | write_b210_tx_stream（改造承载·docstring 收口：numpy 硬依赖宣称如实化——模块头事实句+`_numpy_complexfloating` docstring 勘正+B22⑥ 测试宣称改写+顶部 import 源码契约锁用例；行为与签名零变） |
| R171 [P1] | probe_b54_corpus（改造承载：批量复算逐行进度输出——树外既有脚本首次入树；汇总行/单份失败语义零变） |
| R172 | （数据/过程交付物：复现轮读数 JSON 机读载体——无代码单元，同 R167 先例；R166 面自 11-18 run 一次性机提命令/ESP 面 txt 转录限界标注+txt 回指） |
| R173 | execute_gb42590_protocol（改造承载：emission_span=window——start_level_emission/stop_level_emission 接入每档发射与判据回调；_drain_queue 窗内不排空）+validate_scenario_schema（改造：emission_span 信封键与 dwell_s 窗长校验） |
| R174 | run_baseline_check（改造承载：可判帧门槛与 insufficient_baseline_judged）+check_failure（改造承载：可判帧不足→comparable=false，不判失效——execute_gb42590_protocol 子函数） |
| R200 | run_power_ladder（改造承载：失效不中断，走完全部档位，返回 levels_scanned/stopped_early）+execute_gb42590_protocol（改造承载：failure_level 仅首次触发记录、result 增三键、状态词汇沿既有） |
| R175 | build_report（改造承载：_measured_link_md 逐档窗上界取 ladder_stop 或 protocol_stop）+build_link_quality_area（改造承载：_read_power_steps 窗上界截断）。〔勘正：需求"内容"所引 recompute_failure_aggregates 已于 B54 删除，窗边界实际在上述两处〕 |
| R176 | normalize_kpi（改造承载：kpi 行追加四列）+drive_nrf24_link、drive_esp32_link（改造承载：样本 dict 携带原始增量与帧到达时刻）+record_run_streams（改造承载：KPI_HEADER 与 _advance/append_kpi_rows 行写入）+execute_scenario（改造：append_distance_kpi_rows 列序同步）+execute_gb42590_protocol（改造承载：summarize_judge_window 每档与基线发 judge_window 事件）+current_emission_span（新增 shared：读取当前发射区间——2026-11-24 门口快速通道补列）+start_serial_line_reader（改造：入队行带到达时刻 StampedLine——2026-11-25 B98 结构性快速通道） |
| R177 | build_report（改造承载：失效节与实测对照节逐格增列）+build_link_quality_area（改造承载：卡片与逐格区间）+failure_section_body（改造承载 shared：模块 render_failure_section——节体增列，单一来源）+verify_report_traceability（改造承载：_failure_entries_from_events 经 judge_cells_from_events 同源） |
| R178 | tx_watchdog（新增：单档 20 秒/单轮累计 240 秒发射看门狗——一顶两叶） |
| R179 | esp32_wifi_firmware（改造承载：udp_stream_task 的 kTxIntervalMs 500→100） |
| R180 | validate_scenario_schema（改造承载：dut.link_ready_timeout_s 形状校验；emission_span 键随 R173）+场景族两件（交付物：esp32_2412_bln_500k.yaml、esp32_2412_bln_20m.yaml） |
| R181 | wait_for_link_ready（新增：基线前等链路连通——叶子顶层）+execute_gb42590_protocol（改造：_open_dut_source 读取 dut.link_ready_timeout_s；基线前调用并记 link_ready 事件） |
| R182 | （排查与修复交付物：ESP32 编排面基线拒收根因——修复落点待根因明确后经快速通道回本阶段登记；验收=ESP32 经正式编排过基线并扫完阶梯） |
| R183 [P1] | esp32_leg_direct（新增：按在册配方重建的直测兜底脚本——一顶三叶；条件触发=R182 时间盒到期） |
| R184 | predict_style（改造承载：_signal_features 门控改块功率加滞回、_extract_gate_segments 三态、_predict_one 结果行 gate/gate_duty）+train_classifier（改造承载：训练取数经同一门控函数，同源） |
| R185 | train_classifier（改造承载：build_joint_feature 追加两类特征、_scoped_profile 登记 feature_version）+predict_style（改造承载：_load_model/_predict_one 按 feature_version 取特征） |
| R186 | cv_realdevice（新增：真机域离线交叉验证脚本——一顶三叶） |
| R187 | cv_realdevice（**承载方式例外**：子函数 logreg_arm——同一脚本内的对照臂，不另立顶层；验收=R187 的"两臂同口径表+识别链零 diff"） |
| R188 | write_sigmf_recording（改造承载：annotation_span_from_tx、_backfill_annotation_spans 优先用发射区间、window_start_ts 落盘）+record_run_streams（改造承载：录制起点经 facts.window 透出）+build_recording_facts（改造承载 shared：window 落实、携带发射区间） |
| R189 | write_sigmf_recording（改造承载：attach_kpi_to_annotations——逐档 KPI 写入标注；验收命令的载体=verify_capture_round.verify_annotation_kpi） |
| R190 | verify_capture_round（新增：联合采集轮机读对账——一顶四叶）+联合采集轮（交付物：无代码单元，判据预先钉死） |
| R191 | （在册口径勘正包——文档交付物，无代码单元；验收=逐项 grep 勘正标记） |
| R192 | （旧 run 口径标签——交付物，无代码单元：19 个 run 目录各加 LEGACY_NOTE.md，由一条 shell 命令批量写入；验收=机读对账命令） |
| R193 [P1] | run_demo（改造承载：_execute_pipeline 在 backend=replay 时显式导入注册）+validate_scenario_schema、load_scenario（改造承载：sigmf_path/speed 信封键） |
| R194 [P1] | freeze_artifacts（新增：模型与标定表受跟踪副本+SHA256SUMS——一顶一叶） |
| R195 [P1] | （清洗·双许可·英文 README——交付物，无代码单元；导出集扫描经 export_release.scan_release_for_secrets 承载） |
| R196 [P1] | export_release（新增：精简发布仓导出与自检——一顶三叶） |
| R197 [P1] | build_dataset_release（新增：精简子集+索引——一顶两叶）+validate_dataset_release（新增：本地校验——一顶三叶）+datasheet 与 Zenodo 发布（交付物） |
| R198 [P1] | （jam: 扩展提案 issue——对外提交交付物，无代码单元；验收=字段表与写入器键集机读对照） |
| R199 [P1] | verify_note_numbers（新增：短文数字→快照复算对照——叶子顶层）+短文（交付物：arXiv 预印与 DySPAN poster/demo 投稿） |

## 共享函数（shared/：多顶层共用；矩阵挂全部受益需求）

- **stop_transmit_safely**（调用方：manage_run, run_power_ladder, drive_esp32_link, record_run_streams, execute_gb42590_protocol, trigger_emergency_stop）
  - 职责：安全停发射的唯一出口——幂等地令当前发射通道进入静默（后端 stop+增益归零+事件记录），供所有异常/急停/正常收尾路径复用；保证"先停发射再退出"铁律单点实现。
  - 签名意图：输入: 后端实例（可空）/ 输出: 停发射结果（已停/原本未发射/失败原因）/ 错误: 后端已失联→尽力而为并返回失败原因，不抛出（安全路径不允许被异常打断）。
  - tested 策略：上游覆盖: manage_run（R2 三路径用例）+ push_realtime_kpi（R49 急停用例）
  - 核验命令：上游覆盖: manage_run
- **append_event**（调用方：run_power_ladder, set_channel_attenuation, execute_gb42590_protocol, run_demo）
  - 职责：向当前运行 events.jsonl 追加一条带主机单调钟时间戳的注入事件（类型/档位/电平/附加字段），行级 JSON 落盘保证崩溃后已写事件不丢。
  - 签名意图：输入: 运行目录+事件字典 / 输出: 已写入的事件行 / 错误: 目录不存在或磁盘写失败→抛出（由调用方走停发射路径）。
  - tested 策略：上游覆盖: run_power_ladder（事件时间线断言）
  - 核验命令：上游覆盖: run_power_ladder
- **load_calibration_table**（调用方：lookup_jsr, compensate_link_power, set_channel_attenuation）
  - 职责：按名称加载标定表文件（增益标定/链路损耗/天线系数），校验结构（频点/档位覆盖、无 NaN）后返回只读表；表缺失或损坏按调用方语义抛出或返回带【待实测】标注的占位表。
  - 签名意图：输入: 表名+运行配置 / 输出: 标定表对象（含来源与占位标记）/ 错误: 文件损坏→抛出；缺失→按参数决定占位或抛出。
  - tested 策略：上游覆盖: lookup_jsr（缺表拒绝用例）+ compensate_link_power（无表标注用例）
  - 核验命令：上游覆盖: lookup_jsr
- **make_disclaimer_block**（调用方：run_emc_conduction_sim, run_emc_radiation_sim, run_emc_sweep, build_report）
  - 职责：生成统一的口径声明块（模拟后端/非 CISPR 16-1-1 接收机/屏蔽盒环境/仅自建链路/GB 42590 方法学预研定位，按场景类型取舍），供 EMC 段与报告脚注复用，保证四处声明文字一致。
  - 签名意图：输入: 声明场景枚举（emc/报告全局/急停页）/ 输出: 声明文本块 / 错误: 未知枚举→抛出。
  - tested 策略：上游覆盖: build_report（口径声明字段断言）
  - 核验命令：上游覆盖: build_report
- **normalize_monitor_block**（调用方：record_run_streams, tap_tx_window_blocks）〔新上提·快速通道 2026-10-15：自 record_run_streams._as_monitor_block 上提为共享实现（原私有函数改薄壳调用）——R88 发射窗内拉取与采集期拉取两处同源归一+盖戳，防两套口径漂移〕
  - 职责：后端块形状归一+主机单调钟毫秒盖戳：dict 直通；(samples, meta) 二元组（sim 契约）转块 dict（ts=time.monotonic()*1000.0 盖戳时刻、meta['rx_ts'] 块号降级 'block_index' 附注、overflow 透传）；其余形状原样透传（由 capture 的块形状校验拒）。盖戳语义=调用时刻——发射窗内拉取即窗内时间戳（R88 交窗判据的时间基础）。〔改造·R98〕B210 dict 块（含 `device_ts` 键）门控盖主机单调毫秒戳：`ts`=拉取时刻、原块序号降级 `block_index`、`device_ts` 原样保留、置 `_host_ts_normalized=True` 只盖一次（已盖块再次归一原样返回——采集泵前置消费不重盖）；sim 元组与 replay dict（无 `device_ts`）逐字节不变。
  - 签名意图：输入: 后端原始块（dict/二元组/其他）/ 输出: 归一块 dict（或原样透传形状）/ 错误: 不抛（形状拒归 capture 侧）。
  - tested 策略：上游覆盖: record_run_streams + tap_tx_window_blocks（sim_delivery 族）
  - 核验命令：上游覆盖: record_run_streams
- **spectral_template_match**（调用方：predict_style._template_classify, grouped_cv_evaluate.make_predict_style_callbacks——R92 推理模板路与 R93 评测对齐 predict_fn 的**同一实现**，"评测的=部署的"由此函数承载）〔新上提·演进轮④ 2026-10-15：R92/R93 两受益方同源归一〕
  - 职责：谱模板匹配分类纯函数：待测特征向量（时间平均谱，dB 或线性口径由调用方归一后传入）vs 各类模板向量（class_mean_spectra 同构）→逐类距离→**softmax over negative distances** 出 (label, confidence)——最近质心分类器业内标准置信度口径；距离度量确定性（平手取排序最小类，先例沿 R31 _dummy_predict）。confidence 附语义=未校准分数（校准标注由调用方组装）。
  - 签名意图：输入: features 数值向量 + class_mean_spectra（label→模板向量 dict）+ labels 序列 / 输出: (label: str, confidence: 0–1 float) / 错误: 模板空/维度不一致→ValueError（形状先拒，不静默兜底）。
  - tested 策略：自有单测（距离序+softmax 值域+平手确定性+维度拒）
  - 核验命令：测试: predict_style or grouped_cv（两上游验收面继承：R92 端到端全链+R93 对齐用例）

- **resolve_base_tx_gain**（调用方：run_demo, set_channel_attenuation）〔新增·演进轮⑤ 2026-10-17；受益需求 R95〕
  - 职责：解析 B210 正增益映射的"零衰减"基准增益（dB）——缺省保守常量 60dB（三相对照 C 相位实测锚：60dB≈-20dBm@TRX1、串 30dB 衰减器后天线口≈-50dBm）；标定钩子：标定三件实测后经钩子替换（在册 'gain' 表方向=档位→power_dbm、lookup_jsr 消费——功率→增益须反向查表或另立子表，钩子形状实现期前维持常量）；80dB 硬上限：解析结果>80dB、≤0 或非有限实数→ValueError 拒绝（越界即拒——纵深防御点：按 C 相位单点线性外推 TRX1≈0dBm，30dB 衰减器意外不在链也不破 0dBm 口径；非合规证明——合规保证=固定串接 30dB 无源衰减器+屏蔽实验室环境+R52 豁免审计）。
  - 签名意图：输入: 无（常量+钩子占位；标定后可扩表参数）/ 输出: float（基准增益 dB，∈(0, 80]）/ 错误: 钩子/配置越界→ValueError。
  - tested 策略：自有单测（常量锚 60+80 上限拒绝+sim/replay 不消费不受扰）
  - 核验命令：测试: pytest -k "b210_gain_mapping"（R95 验收继承）


- **render_failure_section**（调用方：build_report, verify_report_traceability）〔新增·R87 修复轮 R105〕
  - 职责：失效电平对比节**单一渲染实现**——failure_level 条目 → 表头/分隔/数据行/空行/结论行；空条目 → 固定「无失效数据」注。build_report 生成报告节与验证器从 events 重生成期望节共用同一函数，消除两侧句式/列序漂移。
  - 签名意图：输入: entries list[dict] / 输出: list[str] / 错误: 非 list 或元素非 dict→ValueError（compare_failure_boundaries 形状先拒）。
  - tested 策略：上游覆盖: build_report + verify_report_traceability（两侧逐字一致/三降级）
  - 核验命令：测试: pytest -k "report_traceability or build_report"（R105 验收继承）
- **build_recording_facts**（调用方：run_demo, record_run_streams）〔新增·R87 修复轮 R106〕
  - 职责：按录制场景组装 SigMF 真值 facts：style/backend（实际选择）/freq_hz/sample_rate（取 fs，缺失回退 sample_rate*）/run_id/clock_ref/power_steps（GB power_step 或 distance distance_step 映射）/window（起止毫秒）；缺可选项时给出明确 status 而不是伪造。
  - 签名意图：输入: scenario dict+backend selection+clock_ref+事件序列+录制起止 / 输出: facts dict / 错误: 必填缺失→ValueError；可选缺失→status 标注。
  - tested 策略：自有单测（GB/distance 两形+缺省降级）
  - 核验命令：测试: pytest -k "record_run_streams or sigmf"（R106 验收继承）
- **resolve_models_dir**（调用方：launch_classifier_training, list_model_files, infer_style_entry, view_cv_evaluation, build_report, train_classifier 调用方）〔新增·R107〕
  - 职责：解析全局模型目录 `fn_work/models`——以仓库根（`Path(__file__)` 上溯）锚定，cwd 无关；可被显式配置覆盖但默认唯一。
  - 签名意图：输入: 无（或 repo_root 覆盖）/ 输出: 绝对路径 Path / 错误: 目录不可创建→OSError 透传。
  - tested 策略：自有单测（仓库根与 fn_work 两 cwd 解析同值）
  - 核验命令：测试: pytest -k "model_dir or models_dir"（R107 验收继承）
- **build_track_scalars**（调用方：predict_style._signal_features, shared build_joint_feature）〔新增·演进轮⑨ 2026-11-06；受益需求 R142〕
  - 职责：谱图时频轨迹统计纯计算——自 predict_style._signal_features 现体内逐帧峰轨迹段（peak_bins 逐帧 argmax 峰 bin 序列→sweep_range 扫频范围/reversals 折返计数）上提 shared：规则路特征与联合特征向量同源消费一份轨迹口径（防两套计算漂移）。纯函数：谱矩阵进、标量 dict 出，不改输入；亚 bin 抖动滤除（|diffs|>0.5）与 lag 口径逐行沿现实现原文。
  - 签名意图：输入: spec（二维 dB 谱矩阵，行=频率 bin、列=帧）/ 输出: dict 含 sweep_range/reversals（键名与现 _signal_features 产物键一致）/ 错误: 非二维/空→ValueError（沿 _signal_features 既有域）。〔签名微调·B79 2026-11-06（批间门 F5 勘正）：axis 不作入参——内部派生 max(freq_bins−1,1)（scaffold 时已精化，Ruling 补记）；原文'帧×bin'方位颠倒以实现为准（行=bin）〕
  - tested 策略：自有单测（构造单向扫谱→sweep_range 大 reversals 少；折返扫谱→reversals 多——R142 构造对判别用例的同源地基）+上游覆盖: _signal_features 既有特征测试族零回归
  - 核验命令：测试: pytest tests/shared（自有单测）+上游覆盖: predict_style
- **build_joint_feature**（调用方：train_classifier._scoped_profile, predict_style._predict_one）〔新增·演进轮⑨ 2026-11-06；受益需求 R142——"训练=评测=部署"联合特征口径由此承载（先例 spectral_template_match 同型上提）〕
  - 职责：联合特征向量构造纯函数（单一真值：拼接次序+归一化域）：dB 时间平均谱向量（scope 口径由调用方算好传入）+轨迹标量（内部调 build_track_scalars(spec)）→按固定次序拼接为单一向量——谱段原值 dB、轨迹段标量归一化无量纲（归一化常量为本函数单一真值）；模板与待测同构拼接，下游欧氏距离自动兼顾两域（谱形+轨迹）。向量长度=谱长+轨迹键数（联合模板维度由此定）。〔快速通道·B82 2026-11-07：谱段"dB 原值"语义升级为 **z-score 单位化**（(prof−mean)/std，std=0 保零向量）——dB 欧氏对电平敏感（b 级 1/10 诊断：sim 模板 -150dB 深谷 vs 真机链路 14dB 动态，距离被电平差主导）；单位化=电平/动态双不变量、纯形状距离（动态不变量断言已入测试封 min-max 变异）；×2 中间态已回退终态 ×10；Ruling 在 batches 11-07 两行〕
  - 签名意图：输入: profile（一维 dB 时均谱向量，B79 批间门 F6 后强校验：ndim=1+与 spec 行数一致）+spec（scope 谱矩阵）/ 输出: 一维有限 float 向量（长度谱长+2）/ 错误: 非一维/空/NaN/inf/谱段与 spec bins 不一致/谱形状非法→ValueError。〔axis 精化同上 Ruling〕
  - tested 策略：自有单测（拼接次序确定+归一化域+NaN/inf 拒收）+上游覆盖: train_classifier/predict_style（模板维度与部署特征维度同构断言）
  - 核验命令：测试: pytest tests/shared（自有单测）+上游覆盖: train_classifier
- **start_serial_line_reader**（调用方：drive_nrf24_link, drive_esp32_link）〔新增·演进轮⑫ 2026-11-15；受益需求 R156〕
  - 职责：串口行流读取基建——probe 非侵入配方开串口（timeout 构造+rts/dtr=False 后 open）+后台读线程分块读（timeout 逐块+手工切行）+线程安全行队列（界内丢旧+drop 计数）+停止句柄（stop 事件→join→close，关失败吞错）。详见域三十六功能块。
  - 签名意图：输入: serial_config+max_queue / 输出: 句柄（queue/stop_event/dropped/join/port+**error/alive 两键**——B89 Ruling：drive 双语义零变的异常/存活读数通道；模块另导出 `serial_queue_lines(handle, timeout_s=0.5)` tick 排空迭代器类） / 错误: LinkError（缺库/缺 port 不停发射）/serial_config 形状错 ValueError（M-3 括注）/打开失败原异常。〔演进轮⑭ 补注（到达时刻打戳 StampedLine.arrival_ts）见文末功能块 drive_nrf24_link + drive_esp32_link 下的 start_serial_line_reader 条目——B98 批间门评审补交叉引用〕
  - tested 策略：自有单测（合成行源三断言：不阻塞/join 次序/drop 计数）
  - 核验命令：测试: pytest tests/shared（继承 R156 验收①）
- **resolve_domain_model**（调用方：predict_style, train_classifier, launch_classifier_training, infer_style_entry, view_cv_evaluation, build_report；serve_console 经 B84 实施勘正**无运行期消费**——:607 系装配注释非硬编码，三端点路径物理承载于 launch/infer/view 三语义函数）〔新增·演进轮⑪ 2026-11-08；受益需求 R151, R152〕
  - 职责：域解析单一真值纯函数（backend→域+域模型文件路径+跨域校验）：输入 backend 字符串（索引条目类名形 SimBackend/B210Backend 或 SigMF global jam:backend 小写形 sim/b210；None/未知值→undetermined），映射 domain（sim/b210/undetermined）与该域模型文件名（sim→fn_work/models/style_classifier_sim.json、b210→fn_work/models/style_classifier.json——路径经 shared resolve_models_dir 锚定仓库根，cwd 无关，R107 口径沿用；undetermined→缺省真机域文件+note 语义由调用方承载）；域文件名为本函数单一真值（改造前五处硬编码收编于此）；跨域校验形态（**窄口径**——B84 实施定桩，护存量 tmp 训练用例）：仅当 target_path 解析后恰为**另一域正典模型文件**（按传入 models_dir 或缺省锚比对目录+文件名）→ValueError 指名（防跨域覆写，train_classifier 消费；其余调用方只读不校验）；无关路径（tmp 测试产物/合法相对路径）一律放行。
  - 签名意图：输入: backend（str|None）+models_dir 可选注入（测试隔离用，缺省 resolve_models_dir）+target_path 可选（仅跨域校验时传）/ 输出: (domain: str, model_path: Path)——domain∈{'sim','b210','undetermined'}，undetermined 时 model_path=真机域缺省 / 错误: target_path 与 domain 推出的域不一致→ValueError（消息含两域名与路径）；backend 未知不抛（undetermined 如实）。
  - tested 策略：自有单测（两形 backend 映射/None 与未知→undetermined/路径锚定 cwd 无关/跨域校验正负）
  - 核验命令：测试: pytest tests/shared（继承 R151 验收①域映射族+R152 验收跨域覆写拒绝）
- **start_repeating_tx**（调用方：execute_gb42590_protocol.start_level_emission, esp32_leg_direct.stream_level_emission）〔新增·演进轮⑭ 2026-11-24；受益需求 R173, R183——与 run_leakage_calibration 的 _start_tx_thread 同构；标定模块的私有实现不动，是否收编另议〕
  - 职责：起循环发射线程：把"同一 IQ 块循环产出、直到 stop_event 置位"的块迭代器交给后端的 start_tx，在后台线程执行（B210 的 start_tx 同步发送整段，须后台跑）；等待线程启动，超时即置停旗并 join 后抛错，不让 worker 继续消费；worker 内异常存入句柄，供停发射时上抛。返回句柄 {thread, state, stop_event}。本函数不停发射——停由调用方置 stop_event 并 join。
  - 签名意图：输入: 后端（具备 start_tx(iterable) 的鸭子后端）、一维复 IQ 块、stop_event、启动等待超时秒 / 输出: 句柄 {thread, state, stop_event} / 错误: 启动超时→BackendError（reason=tx_thread_start_failed，已置停旗并 join）。〔2026-11-25 B97 波 A/B 补注（主会话裁定）：①前置域校验——start_timeout_s 非正有限数（含 bool）→ValueError，先于起线程；②签名微调——增可选参数 max_blocks: int | None = None（None=不设上限；正 int=块迭代器最多产出该块数后自然结束，供 sim 的“发射样本数=窗时长×fs”用；非法值→ValueError）〕
  - tested 策略：自有单测（假流句柄）
  - 核验命令：测试: start_repeating_tx（继承 R173 验收①"假流句柄下 window 场景每档 send 覆盖整个判据窗；发射中断路径先停发射后抛"）
  - **repeating_tx_blocks**（调用方：start_repeating_tx）〔新增·演进轮⑭ 2026-11-24；受益需求 R173〕
    - 职责：块迭代器：stop_event 未置位期间循环产出同一 IQ 块（每块可 len、可切片，满足写流契约）；置位即停止产出。
    - 签名意图：输入: IQ 块、stop_event / 输出: 块迭代器 / 错误: 无。
    - tested 策略：上游覆盖: start_repeating_tx
    - 核验命令：上游覆盖: start_repeating_tx
- **record_emission_span**（调用方：execute_gb42590_protocol.start_level_emission、stop_level_emission；读取方 normalize_kpi、summarize_judge_window）〔新增·演进轮⑭ 2026-11-24；受益需求 R173, R176〕
  - 职责：登记当前发射区间（线程安全的进程内单一状态）：记起点（tx_start_ts，终点暂空表示发射中）或记终点（tx_stop_ts）；只存"当前这一档"的区间，下一档的起点覆盖上一档。读取入口＝current_emission_span（下一条；2026-11-24 门口补列），返回当前区间或 None，供 frame_exposed 判定帧是否落在发射区间内。
  - 签名意图：输入: 边缘（start 或 stop）与主机单调毫秒 / 输出: 无（更新状态）；读取委托 current_emission_span / 错误: 无。〔2026-11-25 B97 回写：前置域校验——edge 非 start/stop、ts 非有限实数（bool 拒）→ValueError，状态不变〕
  - tested 策略：上游覆盖: execute_gb42590_protocol
  - 核验命令：上游覆盖: execute_gb42590_protocol（继承 R173 验收①）
- **current_emission_span**（调用方：normalize_kpi——直接读取；execute_gb42590_protocol._make_failure_cb——读取后传给 summarize_judge_window）〔新增·演进轮⑭ 2026-11-24；2026-11-24 fn-implement 门口快速通道补列（原划分只写"读取入口"未立函数，属漏列勘正）；受益需求 R173, R176〕
  - 职责：读取当前发射区间（与 record_emission_span 同一把锁、同一份状态的只读入口）：返回 {tx_start_ts, tx_stop_ts} 的副本——tx_stop_ts 为 None 表示发射中；本进程尚无登记→None。只读不改。
  - 签名意图：输入: 无 / 输出: dict 副本或 None / 错误: 无。
  - tested 策略：自有单测（读写往返：未登记→None；登记起点→终点为 None；登记终点→闭合区间；返回值为副本——改动它不影响状态）
  - 核验命令：测试: current_emission_span（继承 R176 ①"exposed=该帧时间区间与实际发射区间有重叠"）
- **frame_exposed**（调用方：normalize_kpi, summarize_judge_window）〔新增·演进轮⑭ 2026-11-24；受益需求 R176〕
  - 职责：帧是否暴露（纯函数）：帧的时间区间（上一帧到达时刻到本帧到达时刻，缺上一帧则按标称帧周期 500 ms 回推）与发射区间 [tx_start_ts, tx_stop_ts 或此刻] 有重叠→True；无发射区间→False；样本无帧到达时刻（sim）→window 模式视为 True、burst 模式视为 False。
  - 签名意图：输入: 帧到达时刻、上一帧到达时刻（可空）、发射区间（可空）、模式 / 输出: bool / 错误: 无。〔2026-11-25 B98+ 回写：前置域校验——模式不在 burst／window 内、frame_ts／prev_frame_ts／发射区间起止非有限实数（bool 拒）、prev_frame_ts 大于 frame_ts、发射区间非 dict 或缺 tx_start_ts → ValueError；frame_ts 为 None 时按模式直接返回（window→True、burst→False），不再校验其余入参；回推长度取 _KPI_FRAME_PERIOD_S×1000 毫秒（与装载校验同源常量，不另写数）；发射区间 tx_stop_ts 为 None 时终点取“此刻”（主机单调毫秒）〕
  - tested 策略：自有单测（纯函数）
  - 核验命令：测试: frame_exposed（继承 R173 验收②③"exposed_frames == n_frames"与 R176 键集钉住）
- **_finite_real**〔frame_exposed 的模块内叶；2026-11-25 B98+ 批间门补列〕
  - 职责：域校验（纯函数）：int／float 且非 bool 且 math.isfinite——合格则归一成 float 返回，不合格抛 ValueError（消息含参数名）；超大 int 在 isfinite／float() 处抛 OverflowError（不拦，同 record_emission_span 的既有口径）。
  - 签名意图：输入: 待判值与参数名 / 输出: float / 错误: 非有限实数→ValueError（消息含参数名）；超出 float 范围的 int→OverflowError。
  - 调用方：frame_exposed
  - tested 策略：上游覆盖: frame_exposed
  - 核验命令：上游覆盖: frame_exposed
- **wilson_interval**（调用方：summarize_judge_window, judge_cells_from_events, collect_link_quality）〔新增·演进轮⑭ 2026-11-24；受益需求 R176, R177〕
  - 职责：Wilson 95% 得分区间（纯函数）：给定命中数 k 与样本数 n，返回 [下限, 上限]；n=0→[None, None]。
  - 签名意图：输入: k、n、置信水平（缺省 0.95） / 输出: [lo, hi] / 错误: k>n 或 n<0→ValueError。
  - tested 策略：自有单测（纯函数，含已知值对照）
  - 核验命令：测试: wilson_interval（继承 R177"逐格等于事件值"）
- **judge_cells_from_events**（调用方：build_report._failure_md, verify_report_traceability._failure_entries_from_events, build_link_quality_area.collect_link_quality（经 _aggregate_by_step）, build_report._measured_link_md〔2026-11-26 B102 批间门回写：原漏列〕, write_sigmf_recording.attach_kpi_to_annotations）〔新增·演进轮⑭ 2026-11-24；受益需求 R177, R189——四个消费点同源，失效节"整节重生成逐字比对"的格数据单一出处〕
  - 职责：由 events.jsonl 的事件列表生成逐档格单元（纯函数）：按档序号取 judge_window 事件，输出每档 {level_index, level_db, per_mean, n_frames, n_judged, n_sent, n_lost, wilson95, ci_basis, comparable, incomparable_reason}；没有 judge_window 事件的档（存量 run）不出数字并标注 cells_absent，不回算。
  - 签名意图：输入: 事件列表 / 输出: 逐档格单元列表（按档序号升序）与 skipped 计数 / 错误: 事件缺档序号→跳过该事件并计入 skipped（不抛）。
    〔2026-11-25 B102 先行叶开工回写：返回形状定为 {"cells": […], "skipped": int, "cells_absent": bool, "levels_expected": int | None}——cells 每条是带档序号的 judge_window 事件的 11 键照抄（含 level_index；2026-11-26 批间门更正：原写 10 键），按 level_index 升序；levels_expected 取 ladder_stop 的 steps_executed（没有则 protocol_stop 的）；缺的档不补不回算；详见 tracker B102 节 Ruling〕
  - tested 策略：自有单测（纯函数）
  - 核验命令：测试: judge_cells_from_events（继承 R177"篡改任一区间数字→fail 并点名行号"与 R189 对账命令）

## 功能块 load_scenario ← R1

（R1：场景 YAML 加载与校验——字段完整性、取值域、频段白名单（经 guard_compliance）、功率上限；非法即退出码 2 并指错。）

> 演进补注（2026-10-14，R75）：validate_scenario_schema 场景白名单键域实测 **63 键**（_KNOWN_KEYS——演进期净增 41 键入册放行不校验取值的口径：执行信封键与可选字段在册即放行，取值红线仍归 guard_compliance/下游）；键数以代码 _KNOWN_KEYS len 为动态锚（serve_console._MERGEABLE_KEYS 同源消费，audit_responsibility_alignment 对账校验——键数漂移即漏登）。〔快速通道·R95 2026-10-17：_KNOWN_KEYS 增顶层键 tx_gain_db（双白名单改造点①，域二十四）→ **64 键**；本行静态数随代码同步，对账针以 len(_KNOWN_KEYS)==64 为准〕〔快速通道·R109 2026-10-20：_KNOWN_KEYS 增顶层键 atten_db（固定衰减基线 0–50 dB，域在本层校验）→ **65 键**；对账针以 len(_KNOWN_KEYS)==65 为准〕〔快速通道·R130 方案① B71 2026-10-29：_KNOWN_KEYS 增顶层键 record_max_blocks（采集护栏——录音长度真控制量=采集泵块上限，b210 缺省 1000 块×65536 样本恒超训练帧上限；正 int、run_demo 发射前二道防线）→ **66 键**；对账针以 len(_KNOWN_KEYS)==66 为准〕〔快速通道·R158 2026-11-15：_KNOWN_KEYS 增顶层键 dut_freq_hz（DUT 工作频率 Hz，正有限数且白名单带内域在本层校验，guard_compliance 频差守卫第四条款消费；缺省无键零行为变）→ **67 键**；对账针以 len(_KNOWN_KEYS)==67 为准〕〔快速通道·B91 2026-11-16（补审勘正 2026-11-17：本段原被 B91 就地改写挂 R158 名下——张冠李戴，rx_channel 零登记；今回改 R158 段为 67 并独立成段）：_KNOWN_KEYS 增顶层键 rx_channel（监测信道号 0/1——0=丝印 RX1 缺省、1=丝印 RX2 高增益天线；int 域在本层校验，open_b210_backend 构造链消费+run_demo._backend_params 通用面注入）→ **68 键**；对账针以 len(_KNOWN_KEYS)==68 为准〕〔演进轮⑭·R173 2026-11-24（B96）：_ENVELOPE_KEYS 增执行信封键 emission_span（每档发射跨度 burst｜window，缺省 burst——window 下 dwell_s 须不小于 judge_min_samples×0.5 秒，否则报 dwell_shorter_than_window；形状检查见文末 _check_envelope_keys 演进轮⑭块）→ **69 键**；对账针以 len(_KNOWN_KEYS)==69 为准〕〔演进轮⑭·R193 2026-11-26（B112）：_ENVELOPE_KEYS 增执行信封键 sigmf_path 与 speed（命令行回放用；形状检查见文末 _check_envelope_keys 演进轮⑭块）→ **71 键**；对账针以 len(_KNOWN_KEYS)==71 为准〕〔快速通道·D2／R52 2026-11-26：_KNOWN_KEYS 增顶层键 power_waiver（审计豁免 {id,reason,approved_by}；load_scenario／run_demo 透传 guard_compliance；超 0dBm 须有效豁免）→ **72 键**；对账针以 len(_KNOWN_KEYS)==72 为准〕

- **load_scenario** [L0|新增]
  - 职责：读取场景 YAML 文件并产出规范化场景对象：依次完成文件读取（YAML 解析失败→指错行）、validate_scenario_schema 字段校验、guard_compliance 红线校验（拒则退出码 2 语义异常）、normalize_scenario 规范化（默认值填充、单位统一）；是场景进入系统的唯一入口。
  - 签名意图：输入: 场景文件路径 / 输出: 规范化场景对象（样式/频段/梯度/判据/后端）/ 错误: ScenarioError（含字段名与原因，供退出码 2）。
  - 调用方：run_demo；serve_console（场景 API）
  - tested 策略：自有单测
  - 核验命令：测试: scenario_validate
  - **validate_scenario_schema** [L1|新增]
    - 职责：校验场景字段完整性与取值域（样式名在册、频段/带宽/采样率数值域、梯度参数非负、判据阈值域）；只判"形状与数值"，不判红线（红线归 guard_compliance）。
    - 签名意图：输入: 原始解析后的 dict / 输出: 通过（None）或逐字段错误列表 / 错误: 不抛出，返回错误列表由上层汇总。
    - 调用方：load_scenario
    - tested 策略：上游覆盖: load_scenario
    - 核验命令：上游覆盖: load_scenario
  - **normalize_scenario** [L1|新增]
    - 职责：把通过校验的场景填充默认值并规范化（频率单位统一 Hz、时间统一 ms、后端缺省 auto、判据缺省 PER>10%），产出下游唯一依赖的场景对象形状。
    - 签名意图：输入: 校验通过 dict / 输出: 规范化场景对象 / 错误: 默认值与显式值类型冲突→ScenarioError。
    - 调用方：load_scenario
    - tested 策略：上游覆盖: load_scenario
    - 核验命令：上游覆盖: load_scenario

## 功能块 manage_run ← R2

（R2：运行目录与生命周期——八件套、状态机 starting→armed→running→stopping→done/failed、任何退出路径先停发射（经 stop_transmit_safely）、日志落盘、结果 JSON。）

- **manage_run** [L0|新增]
  - 职责：一次运行的全生命周期管理：创建工作区（create_run_workspace 八件套骨架）、驱动状态机（starting/armed/running/stopping/done/failed，非法迁移拒绝）、收尾时保证 stop_transmit_safely 已执行、写出结果 JSON（退出码/耗时/后端/时钟口径/对齐误差）；所有顶层执行路径（run_demo、console 启动）都必须在本管理器内运行。
  - 签名意图：输入: 规范化场景对象+执行回调 / 输出: 运行目录路径+结果 JSON / 错误: 执行回调异常→转 failed 状态再抛出（先停发射）；目录创建失败→RunDirError（退出码 1）。
  - 调用方：run_demo；serve_console
  - tested 策略：自有单测
  - 核验命令：测试: run_lifecycle
  - **create_run_workspace** [L1|新增]
    - 职责：创建 runs/<YYYYMMDD-HHMMSS>/ 目录与八件套占位（场景副本、kpi.csv 表头、events.jsonl、monitor.csv 表头、SigMF 目录、report.md 占位、图目录、run.log），冲突时后缀去重。
    - 签名意图：输入: 基础 runs 目录+场景 / 输出: 运行目录 / 错误: 磁盘不可写/空间预检不足→RunDirError。
    - 调用方：manage_run
    - tested 策略：上游覆盖: manage_run
    - 核验命令：上游覆盖: manage_run
  - **append_run_log** [L1|新增]
    - 职责：向 run.log 追加结构化日志行（时间戳+级别+模块+消息+上下文字段），运行结束后只读封存；所有模块经它落日志（无 print 直写）。
    - 签名意图：输入: 运行目录+级别+消息+上下文 dict / 输出: 无（副作用写文件）/ 错误: 写失败→静默降级内存缓冲并在结果 JSON 标注日志不完整。
    - 调用方：manage_run 及各模块（经运行上下文）
    - tested 策略：上游覆盖: manage_run
    - 核验命令：上游覆盖: manage_run
  - **finalize_run** [L1|新增]
    - 职责：收尾：确认停发射结果、封存三路数据文件（flush+fsync）、写结果 JSON（退出码语义/耗时/后端/时钟/对齐误差/缺项清单）、状态机迁移至 done/failed。
    - 签名意图：输入: 运行上下文+退出语义 / 输出: 结果 JSON 路径 / 错误: 收尾自身失败→结果 JSON 记"收尾异常"并保留已写数据。
    - 调用方：manage_run
    - tested 策略：上游覆盖: manage_run
    - 核验命令：上游覆盖: manage_run

## 功能块 manage_backend_registry ← R3

（R3：仪表插槽接口与注册机制——统一接口（IQ 收发/参数/能力声明）、注册表、三类插槽对称、新增=文件+注册。）

- **manage_backend_registry** [L0|新增]
  - 职责：仪表后端注册与获取的总入口：定义后端统一接口契约（能力声明+参数下发+IQ 收发+启停），维护全局注册表；获取时按名解析，未注册名明确报错；保证"新后端=新文件+register_backend 调用"即可接入。
  - 签名意图：输入: 后端名（或注册请求：名+工厂）/ 输出: 后端实例或注册确认 / 错误: 未注册名→BackendError（列出可用名）；重复注册→拒绝（除非显式覆盖参数）。
  - 调用方：autodetect_backend；run_demo；各 sim 远期后端
  - tested 策略：自有单测
  - 核验命令：测试: slot_registry
  - **register_backend** [L1|新增]
    - 职责：把后端工厂函数按名登记入注册表（含能力元数据：频段/带宽/增益域/是否模拟），登记时做接口契约形式检查（必需方法齐全）。
    - 签名意图：输入: 名+工厂+能力元数据 / 输出: 登记确认 / 错误: 契约缺失方法或重名→BackendError。
    - 调用方：manage_backend_registry；各后端模块（import 时自注册）
    - tested 策略：上游覆盖: manage_backend_registry
    - 核验命令：上游覆盖: manage_backend_registry
  - **lookup_backend** [L1|新增]
    - 职责：按名（含别名解析：b210/sim/replay/auto）返回后端工厂与能力元数据，供 autodetect_backend 与场景后端选择使用。
    - 签名意图：输入: 后端名 / 输出: 工厂+能力元数据 / 错误: 未知名→BackendError（附可用名列表）。
    - 调用方：manage_backend_registry；autodetect_backend
    - tested 策略：上游覆盖: manage_backend_registry
    - 核验命令：上游覆盖: manage_backend_registry

## 功能块 open_b210_backend ← R4

（R4：B210 真硬件后端——UHD 双通道 CH1 注入/CH2 监测、参数下发回读、70MHz–6GHz；初始化失败上抛由 R7 决定降级。）

- **open_b210_backend** [L0|新增]
  - 职责：创建并初始化 B210 硬件后端：UHD 设备打开、双子通道（CH1 TX/CH2 RX）分配、configure_b210_channels 参数下发、提供 IQ 读写流句柄与硬件状态（时钟源/GPS 锁定）；注册名 b210。
  - 签名意图：输入: 后端参数（频率/增益/采样率/天线）/ 输出: 后端实例（实现统一接口）/ 错误: 设备打不开/参数下发失败→BackendError（含 UHD 错误原文）。
  - 调用方：manage_backend_registry（工厂）；autodetect_backend
  - tested 策略：自有单测（在位实测；不在位 skip 并标注）
  - 核验命令：测试: backend_b210
  - **configure_b210_channels** [L1|新增]
    - 职责：向 UHD 下发双通道参数（中心频率/增益/采样率/带宽/天线选择）并回读校验（回读偏差超容差报错），含 GPSDO/PPS 时钟源配置。
    - 签名意图：输入: 设备句柄+参数集 / 输出: 回读确认的参数集 / 错误: 参数越域→ValueError（域校验先行零副作用）；下发异常或回读不符→BackendError（含 UHD 原文）。
    - 调用方：open_b210_backend
    - tested 策略：上游覆盖: open_b210_backend
    - 核验命令：上游覆盖: open_b210_backend
  - **write_b210_tx_stream** [L1|新增]
    - 职责：把基带 IQ 流送入 CH1 发射（分块下发、欠载检测、发送字节计数），支持运行中增益/频率参数热更新。
    - 签名意图：输入: 后端实例+IQ 块迭代器 / 输出: 发送统计 / 错误: 欠载超阈/设备失联→BackendError（上层走停发射）。
    - 调用方：open_b210_backend（流接口）
    - tested 策略：上游覆盖: open_b210_backend
    - 核验命令：上游覆盖: open_b210_backend
  - **read_b210_rx_stream** [L1|新增]
    - 职责：从 CH2 连续读取监测 IQ 流（溢出检测、时间戳标记），供 capture_monitor_spectrum 消费。
    - 签名意图：输入: 后端实例+读取参数 / 输出: IQ 块迭代器（含时间戳与溢出标志）/ 错误: 溢出超阈→告警事件，失联→BackendError。
    - 调用方：open_b210_backend（流接口）；capture_monitor_spectrum
    - tested 策略：上游覆盖: open_b210_backend
    - 核验命令：上游覆盖: open_b210_backend

## 功能块 open_sim_backend ← R5

（R5：sim 模拟后端——全参数软件仿真、注入 IQ 环回、无硬件全流程。）

- **open_sim_backend** [L0|新增]
  - 职责：创建纯软件仿真仪表后端（注册名 sim）：参数域与 B210 同构（可配置扩展频段/带宽/增益）、注入 IQ 经 loopback_sim_stream 环回给监测与链路退化模型消费、可控注入仿真噪声与信道效应；无任何硬件依赖。
  - 签名意图：输入: 后端参数（同 b210 形状，域可放宽）/ 输出: 后端实例 / 错误: 参数域校验同形拒绝。
  - 调用方：manage_backend_registry（工厂）；autodetect_backend（降级目标）
  - tested 策略：自有单测
  - 核验命令：测试: backend_sim
  - **loopback_sim_stream** [L1|新增]
    - 职责：sim 内部环回通道：把 TX IQ 按配置的延迟/衰减/加噪变换后作为 RX 流返回（供监测与退化模型得到与注入一致的信号），保持时间戳因果。
    - 签名意图：输入: TX IQ 块+信道效应参数 / 输出: 变换后 RX IQ 块 / 错误: 参数越仿真域→夹紧并标注。
    - 调用方：open_sim_backend
    - tested 策略：上游覆盖: open_sim_backend
    - 核验命令：上游覆盖: open_sim_backend

## 功能块 open_replay_backend ← R6

（R6：replay 回放后端——SigMF 真值对按时间轴回放，复现与测试。）

- **open_replay_backend** [L0|新增]
  - 职责：创建回放后端（注册名 replay）：打开 SigMF 录制对，read_sigmf_timeline 按录制时间轴（可倍速）产出 RX 流；无 TX 能力（发发射请求即明确报错），用于复现既有数据流。
  - 签名意图：输入: SigMF 路径+倍速 / 输出: 后端实例 / 错误: 文件损坏/时间轴断裂→BackendError。
  - 调用方：manage_backend_registry（工厂）
  - tested 策略：自有单测
  - 核验命令：测试: backend_replay
  - **read_sigmf_timeline** [L1|新增]
    - 职责：解析 SigMF 元数据与数据文件，按样本时间戳切块产出（保序），暴露标注（样式/功率档）供回放场景对齐。
    - 签名意图：输入: SigMF 对路径 / 输出: 时间戳 IQ 块迭代器+标注 / 错误: 元数据缺字段/数据截断→BackendError。
    - 调用方：open_replay_backend
    - tested 策略：上游覆盖: open_replay_backend
    - 核验命令：上游覆盖: open_replay_backend

## 功能块 autodetect_backend ← R7

（R7：后端自动探测与降级——uhd_find_devices 探测、在位 b210/不在位 sim、标识贯通日志与 UI、初始化失败显式报错不静默。）

- **autodetect_backend** [L0|新增]
  - 职责：启动时决定当前后端：probe_uhd_devices 探测→在位尝试 open_b210_backend→成功用 b210；不在位降级 sim；在位但初始化失败→显式报错并提示"显式指定 --backend sim 可降级"，**绝不静默 sim**；把最终后端名+探测依据写入运行上下文（日志/UI/报告贯通）。
  - 签名意图：输入: 显式后端名（可空=auto）/ 输出: 后端实例+选择记录（探测输出/决策原因）/ 错误: 显式名失败→BackendError；auto 且初始化失败→BackendError（附降级建议）。
  - 调用方：run_demo；serve_console
  - tested 策略：自有单测（三态注入测试）
  - 核验命令：测试: backend_autodetect
  - **probe_uhd_devices** [L1|新增]
    - 职责：调用 uhd_find_devices（或 UHD API）枚举在位 USRP，返回设备清单与原始输出；工具缺失/执行失败返回空清单+原因（按无设备处理，不抛出）。
    - 签名意图：输入: 无 / 输出: 设备列表+探测原始输出+失败原因 / 错误: 不抛出（失败信息进返回值）。
    - 调用方：autodetect_backend
    - tested 策略：上游覆盖: autodetect_backend
    - 核验命令：上游覆盖: autodetect_backend

## 功能块 create_visa_driver ← R8 [P1]

（R8：PyVISA SCPI 仪表槽位——远期真仪表接入层，与插槽同构；sim 仪表可注入同槽演示。）

- **create_visa_driver** [L0|新增]
  - 职责：创建 PyVISA(+PyVISA-Py) 驱动槽位：按仪表型号加载 SCPI 命令映射（1433D/EMI 接收机等），exchange_scpi 完成查询/设置；实现统一仪表接口（能力声明=型号规格），远期真仪表与 sim 仪表同槽可换。
  - 签名意图：输入: VISA 地址（或资源名）+型号 / 输出: 驱动实例（统一接口）/ 错误: 资源打不开/应答超时→DriverError（含仪器原文）。
  - 调用方：manage_backend_registry（注册为 visa 槽）；open_sim_siggen 等远期后端复用其命令映射
  - tested 策略：自有单测（模拟仪器应答往返）
  - 核验命令：测试: visa_slot
  - **exchange_scpi** [L1|新增]
    - 职责：单次 SCPI 交互：发送命令、可选读回应答、超时与重试策略、原始应答解析为类型化值。
    - 签名意图：输入: 驱动实例+命令+期望应答类型 / 输出: 类型化应答 / 错误: 超时/语法错→DriverError。
    - 调用方：create_visa_driver
    - tested 策略：上游覆盖: create_visa_driver
    - 核验命令：上游覆盖: create_visa_driver

## 功能块 synthesize_style ← R9

（R9：六类样式合成引擎——J(t) 分量程序化（A_k/Δf_k/θ_k）、参数校验内建（频率/带宽≤56MHz/功率域）、越界即拒。）

- **synthesize_style** [L0|新增]
  - 职责：样式合成总入口：check_style_params 参数校验后按样式名分派到六个生成器（gen_tone/gen_sweep/gen_chirp/gen_bandlimited_noise/gen_partial_band/gen_pulse）产出基带 IQ；多样式叠加经 compose_jamming 完成（J(t) 多源合成）；输出可直接进后端 TX 流。
  - 签名意图：输入: 样式名+参数（频率/带宽/功率/时域形状）+样本预算 / 输出: 复数 IQ 数组（含元数据：实际带宽/功率归一）/ 错误: 参数越界（频率/带宽/功率域）→StyleError（指明参数名与界限）。
  - 调用方：switch_style；run_power_ladder（各档重合成）；execute_gb42590_protocol
  - tested 策略：自有单测
  - 核验命令：测试: styles_synth
  - **check_style_params** [L1|新增]
    - 职责：样式参数取值域校验：频率∈后端能力域、带宽≤56MHz（带限类）、功率∈[下限,0dBm 红线内]、时域参数非负；只判域不合成。
    - 签名意图：输入: 样式参数 dict / 输出: 通过/逐参数错误列表 / 错误: 不抛出，返回列表由上层转 StyleError。
    - 调用方：synthesize_style
    - tested 策略：上游覆盖: synthesize_style
    - 核验命令：上游覆盖: synthesize_style
  - **gen_tone** [L1|新增]
    - 职责：生成单音（CW）复指数 IQ：给定频偏与长度，恒包络。
    - 签名意图：输入: 频偏+样本数 / 输出: IQ 数组 / 错误: 域已由上游保证，不另抛。
    - 调用方：synthesize_style
    - tested 策略：上游覆盖: synthesize_style
    - 核验命令：上游覆盖: synthesize_style
  - **gen_sweep** [L1|新增]
    - 职责：生成线性扫频 IQ（起止频率/时长/重复），相位连续累积。
    - 签名意图：输入: f0/f1/时长/重复次数 / 输出: IQ 数组 / 错误: 同上不另抛。
    - 调用方：synthesize_style
    - tested 策略：上游覆盖: synthesize_style
    - 核验命令：上游覆盖: synthesize_style
  - **gen_chirp** [L1|新增]
    - 职责：生成 chirp（线性调频，锯齿/三角）IQ，换频周期参数化。
    - 签名意图：输入: 带宽/周期/形状 / 输出: IQ 数组 / 错误: 同上。
    - 调用方：synthesize_style
    - tested 策略：上游覆盖: synthesize_style
    - 核验命令：上游覆盖: synthesize_style
  - **gen_bandlimited_noise** [L1|新增]
    - 职责：生成带限高斯噪声 IQ（滤波成型，99% 功率带宽参数化、平坦度≤4dB 设计目标）。
    - 签名意图：输入: 带宽+样本数+随机种子 / 输出: IQ 数组（实测带宽/平坦度入元数据）/ 错误: 带宽>56MHz→StyleError。
    - 调用方：synthesize_style
    - tested 策略：上游覆盖: synthesize_style
    - 核验命令：上游覆盖: synthesize_style
  - **gen_partial_band** [L1|新增]
    - 职责：生成部分频带干扰 IQ（占被测带宽的比例参数化，中心可偏置）。
    - 签名意图：输入: 占比+中心偏置+样本数 / 输出: IQ 数组 / 错误: 同上。
    - 调用方：synthesize_style
    - tested 策略：上游覆盖: synthesize_style
    - 核验命令：上游覆盖: synthesize_style
  - **gen_pulse** [L1|新增]
    - 职责：生成脉冲干扰 IQ（占空比/脉宽/重复频率参数化，载波可选）。
    - 签名意图：输入: 占空比+脉宽+重复频率 / 输出: IQ 数组 / 错误: 同上。
    - 调用方：synthesize_style
    - tested 策略：上游覆盖: synthesize_style
    - 核验命令：上游覆盖: synthesize_style
  - **compose_jamming** [L1|新增]
    - 职责：J(t) 多源合成：把 K 个分量 IQ 按各自 A_k 包络、Δf_k 频偏、θ_k 相位叠加为单一干扰波形（公式(1) 程序化），输出总功率归一信息。
    - 签名意图：输入: 分量列表（IQ+包络+频偏+相位）/ 输出: 合成 IQ+各分量功率占比 / 错误: 分量长度不一致→StyleError。
    - 调用方：synthesize_style
    - tested 策略：上游覆盖: synthesize_style
    - 核验命令：上游覆盖: synthesize_style

## 功能块 switch_style ← R10

（R10：样式注册表与快速切换——新增样式=注册不动核心、切换 <2s 软件操作。）

- **switch_style** [L0|新增]
  - 职责：运行前/间隙切换当前样式：lookup_style_recipe 取配方→预合成就绪实例→原子替换当前样式句柄；切换耗时测量入结果（<2s 判据）；切换期间不发发射（安全闸）。
  - 签名意图：输入: 当前运行上下文+新样式名+参数 / 输出: 就绪样式实例+切换耗时 / 错误: 未注册样式→StyleError；合成失败→保持旧样式并报错。
  - 调用方：run_demo；serve_console（场景卡切换）
  - tested 策略：自有单测
  - 核验命令：测试: styles_switch
  - **lookup_style_recipe** [L1|新增]
    - 职责：样式配方注册表查询（样式名→生成器绑定+默认参数+能力元数据），新样式注册=登记配方。
    - 签名意图：输入: 样式名 / 输出: 配方 / 错误: 未注册→StyleError（附在册列表）。
    - 调用方：switch_style；synthesize_style（分派）
    - tested 策略：上游覆盖: switch_style
    - 核验命令：上游覆盖: switch_style

## 功能块 run_power_ladder ← R11

（R11：功率步进执行器——GB 口径 −5dB 起 5dB 档递增、失效即停、事件流 events.jsonl。）〔2026-11-24 勘正（R200/B101 移交，原文不回改）：原文“失效即停”已于演进轮⑭ R200（2026-11-24 裁决，B101 落地）舍弃——判据触发后不再中断阶梯，继续扫描至计划末档再统一停发射并记 `ladder_stop`（`stopped_early=false`），改造后规约见正文 L3216 `run_power_ladder` 域四十一新块。〕

- **run_power_ladder** [L0|新增]
  - 职责：执行功率阶梯：plan_ladder_steps 生成档位计划→逐档下发（后端增益+衰减组合）→每档经 append_event 记录（时间戳/档号/电平/JSR 估计）→监听失效判据回调，触发即 stop_transmit_safely 并终止；档位不可达先停发射再报错。
  - 签名意图：输入: 运行上下文+梯度参数+失效判据回调 / 输出: 档位执行记录列表 / 错误: 后端增益不可达→LadderError（已停发射）；判据回调异常→同停发射语义。
  - 调用方：execute_gb42590_protocol；run_demo（非国标自定义梯度）
  - tested 策略：自有单测
  - 核验命令：测试: power_ladder
  - **plan_ladder_steps** [L1|新增]
    - 职责：把梯度参数展开为有序档位计划（起始=链路发射功率−5dB、步长 5dB、上限参数化；支持自定义起止/步长场景），每档标注预期电平与档号。
    - 签名意图：输入: 链路参考功率+梯度参数 / 输出: 档位计划（电平/档号/说明）/ 错误: 起点高于红线→PlanError。
    - 调用方：run_power_ladder
    - tested 策略：上游覆盖: run_power_ladder
    - 核验命令：上游覆盖: run_power_ladder

## 功能块 set_channel_attenuation ← R12

（R12：粗细档信道拼接——30dB 衰减器两态+软件增益细档、请求→组合映射、越界给出可达域。）

- **set_channel_attenuation** [L0|新增]
  - 职责：把目标衰减量翻译为档位组合：plan_attenuator_combo 计算（30dB 粗档接入/旁路 × 软件增益细档，档位标定表由调用方直传或 ctx['attenuator_cal']（文件标定表无档位语义，不走 load_calibration_table））→下发后端→append_event 记录；请求超出可达范围时拒绝并返回可达域。
  - 签名意图：输入: 目标衰减 dB+运行上下文 / 输出: 实达衰减+档位组合 / 错误: 超可达域→AttenuationError（附可达范围）。
  - 调用方：run_power_ladder；map_distance_to_loss（间接经计划）
  - tested 策略：自有单测
  - 核验命令：测试: channel_ladder
  - **plan_attenuator_combo** [L1|新增]
    - 职责：纯计算：目标衰减→（粗档二态，软件增益档）组合与残差，输出组合序列；不含副作用。
    - 签名意图：输入: 目标 dB+档位域+标定表 / 输出: 组合+实达值+残差 / 错误: 不抛出（不可达返回 None 由上层转 AttenuationError）。
    - 调用方：set_channel_attenuation
    - tested 策略：上游覆盖: set_channel_attenuation
    - 核验命令：上游覆盖: set_channel_attenuation

## 功能块 map_distance_to_loss ← R13

（R13：距离-损耗映射——L(d) 公式(3) 功率台阶等效、n/X_σ 参数化、远场→近场演变序列。）

- **map_distance_to_loss** [L0|新增]
  - 职责：把距离序列映射为损耗计划：compute_pathloss 逐点算 L(d)（含 X_σ 阴影抽样，随机种子可控复现）→损耗值序列交给 set_channel_attenuation 语义生成档位计划；超可模拟距离域时给出可达距离范围。
  - 签名意图：输入: 距离序列/参考距离 d₀/n/X_σ 参数 / 输出: 距离-损耗-档位计划 / 错误: 距离超可达衰减域→DistanceError（附可达范围）。
  - 调用方：run_demo（距离演变场景）；run_power_ladder（演变模式）
  - tested 策略：自有单测
  - 核验命令：测试: pathloss_map
  - **compute_pathloss** [L1|新增]
    - 职责：公式(3) 单点计算：L(d)=L(d₀)+10n·log₁₀(d/d₀)+X_σ（X_σ=零均值高斯 σ 抽样，种子可控）；纯函数。
    - 签名意图：输入: d/d₀/L(d₀)/n/X_σ 参数+种子 / 输出: 损耗 dB / 错误: d≤0 或 d<d₀→ValueError。
    - 调用方：map_distance_to_loss
    - tested 策略：上游覆盖: map_distance_to_loss
    - 核验命令：上游覆盖: map_distance_to_loss

## 功能块 lookup_jsr ← R14

（R14：JSR 标定与换算——增益→注入功率标定表查询、JSR 换算、缺表拒绝。）

- **lookup_jsr** [L0|新增]
  - 职责：由当前增益档/频率查标定表得估计注入功率（load_calibration_table，含【待实测】占位语义），结合链路信号功率换算 JSR；标定表缺失时拒绝 JSR 场景并提示先标定。
  - 签名意图：输入: 增益档+频率+链路信号功率 / 输出: 估计注入功率+JSR dB / 错误: 表缺失→CalibrationError（提示 build_gain_calibration）；插值域外→返回值带外推标注。
  - 调用方：run_power_ladder（事件附 JSR）；compute_spectrum_stats（反演交叉校验）
  - tested 策略：自有单测
  - 核验命令：测试: jsr_calibration

## 功能块 resolve_clock_reference ← R15 [P1]

（R15：时钟参考探测——GPS/10MHz/PPS 可用性、驯服启用或主机钟降级、口径贯通日志与报告脚注。）

- **resolve_clock_reference** [L0|新增]
  - 职责：初始化时决定时基：probe_gpsdo_status 探测（GPS 锁定/外接 10MHz/PPS）→可用则配置后端时钟驯服、不可用降级主机单调钟；输出时钟口径（枚举+依据）写入运行上下文（报告脚注消费）；探测失败不阻塞。
  - 签名意图：输入: 后端实例（可空）/ 输出: ClockReference（枚举/依据/驯服状态）/ 错误: 不抛出（任何失败→软件钟+标注）。
  - 调用方：run_demo（初始化阶段）；manage_run（结果 JSON 记录）
  - tested 策略：自有单测
  - 核验命令：测试: clocking
  - **probe_gpsdo_status** [L1|新增]
    - 职责：读取后端/GPSDO 状态（锁定卫星数/参考源/PPS 可用），返回原始状态与可用性判定；无硬件返回不可用+原因。
    - 签名意图：输入: 后端实例 / 输出: 状态 dict+可用布尔 / 错误: 不抛出。
    - 调用方：resolve_clock_reference
    - tested 策略：上游覆盖: resolve_clock_reference
    - 核验命令：上游覆盖: resolve_clock_reference

## 功能块 capture_monitor_spectrum ← R16

（R16：监测谱采集——CH2 流→monitor.csv、56MHz 边界内建（限带/分段）、超带宽自动限带记录口径。）

- **capture_monitor_spectrum** [L0|新增]
  - 职责：消费监测 IQ 流产出 monitor.csv：按窗口做功率谱统计（频率 bin+功率+时间戳）逐行落盘；enforce_bandwidth_limit 在采集参数处实施 56MHz 边界（2.4G 整段自动限带或分段计划、5.8G 单信道段）；带宽口径写入运行上下文。
  - 签名意图：输入: 监测流+采集参数 / 输出: monitor.csv 行流+分段口径 / 错误: 流中断→MonitorError（走停发射路径）。
  - 调用方：record_run_streams（三路之一）
  - tested 策略：自有单测
  - 核验命令：测试: monitor_capture
  - **enforce_bandwidth_limit** [L1|新增]
    - 职责：给定目标观测频段与设备 56MHz 实时带宽，产出合法采集计划（单段限带或多段拼接），并生成口径说明（哪些频段受限）。
    - 签名意图：输入: 目标频段+设备带宽 / 输出: 采集段计划+受限说明 / 错误: 目标频段全超设备域→MonitorError。
    - 调用方：capture_monitor_spectrum
    - tested 策略：上游覆盖: capture_monitor_spectrum
    - 核验命令：上游覆盖: capture_monitor_spectrum

## 功能块 compute_spectrum_stats ← R17

（R17：频谱统计与核验——SNR 公式(4)、JSR 反演、平坦度≤4dB、杂散可观测口径。）

- **compute_spectrum_stats** [L0|新增]
  - 职责：对 monitor 数据窗口出统计行：estimate_snr（公式(4)，参考信号参数在位时）、JSR 反演（与 lookup_jsr 交叉）、check_flatness（带限噪声段）、监测底噪口径（无参考时只出功率统计并标注）；统计行供报告与判据使用。
  - 签名意图：输入: monitor 窗口+参考参数（可空）/ 输出: 统计行（SNR/JSR/平坦度/底噪，含可用性标记）/ 错误: 窗口数据不足→跳窗计数，不抛出。
  - 调用方：record_run_streams（随采随算）；build_report（图谱数据）
  - tested 策略：自有单测
  - 核验命令：测试: spectrum_stats
  - **estimate_snr** [L1|新增]
    - 职责：公式(4) 单窗口计算：SNR=P_signal/(P_noise+P_interference)，信号/噪声/干扰功率划分策略参数化（bin 归属法）。
    - 签名意图：输入: 功率谱 bin+划分参数 / 输出: SNR dB+各功率分量 / 错误: 划分空带→返回不可用标记。
    - 调用方：compute_spectrum_stats
    - tested 策略：上游覆盖: compute_spectrum_stats
    - 核验命令：上游覆盖: compute_spectrum_stats
  - **check_flatness** [L1|新增]
    - 职责：对指定频带计算平坦度（最大/最小功率差）并与 ≤4dB 判据比对，越限报警事件。
    - 签名意图：输入: 功率谱 bin+目标频带 / 输出: 平坦度 dB+越限布尔 / 错误: 带内 bin 不足→不可用标记。
    - 调用方：compute_spectrum_stats
    - tested 策略：上游覆盖: compute_spectrum_stats
    - 核验命令：上游覆盖: compute_spectrum_stats

## 功能块 drive_esp32_link ← R18

（R18：ESP32 WiFi 链路驱动——UDP 定长流+RSSI 上报固件、串口解析、PER/重传/RSSI、断开先停发射。）

- **drive_esp32_link** [L0|新增]
  - 职责：ESP32 被测链路驱动：维护串口连接、parse_esp32_frame 持续解析 KPI 帧（PER/重传/RSSI）打时间戳产出样本流；串口断开/帧损坏率超阈→stop_transmit_safely 后抛 LinkError；固件（PlatformIO 工程）随库交付。
  - 签名意图：输入: 串口配置 / 输出: KPI 样本流（时间戳+指标）/ 错误: 断开/损坏超阈→LinkError（已停发射）。
  - 调用方：record_run_streams（三路之一）
  - tested 策略：自有单测（样本帧解析+断开处置）
  - 核验命令：测试: dut_esp32
  - **parse_esp32_frame** [L1|新增]
    - 职责：单帧解析：串口行/帧→（seq/期望包/错包/重传/RSSI）类型化样本，校验和与乱序检测。
    - 签名意图：输入: 原始帧字节 / 输出: KPI 样本 / 错误: 坏帧→FrameError（计入损坏率）。
    - 调用方：drive_esp32_link
    - tested 策略：上游覆盖: drive_esp32_link
    - 核验命令：上游覆盖: drive_esp32_link

## 功能块 drive_nrf24_link ← R19

（R19：NRF24 链路驱动——RPD+ARC_CNT/PLOS_CNT 计数上报、无 RSSI 口径、断开处置同 R18。）

- **drive_nrf24_link** [L0|新增]
  - 职责：NRF24 被测链路驱动：串口解析计数帧（丢包/重传 RPD 1bit 门限），样本口径固定"丢包/重传"（不产 RSSI 字段）；断开处置同 drive_esp32_link（先停发射）；固件随库交付。
  - 签名意图：输入: 串口配置 / 输出: KPI 样本流 / 错误: 断开→LinkError（已停发射）。
  - 调用方：record_run_streams（三路之一）
  - tested 策略：自有单测
  - 核验命令：测试: dut_nrf24
  - **parse_nrf24_frame** [L1|新增]
    - 职责：单帧解析：计数寄存器读数→（发送/丢包/重传/RPD）类型化样本。
    - 签名意图：输入: 原始帧 / 输出: KPI 样本 / 错误: 坏帧→FrameError。
    - 调用方：drive_nrf24_link
    - tested 策略：上游覆盖: drive_nrf24_link
    - 核验命令：上游覆盖: drive_nrf24_link

## 功能块 simulate_link_degradation ← R20

（R20：sim 链路退化模型——注入参数驱动的 PER 退化（含悬崖）、模型参数【待实测】校准位、域外夹紧标注。）

- **simulate_link_degradation** [L0|新增]
  - 职责：无硬件 KPI 发生器：订阅注入事件流（样式/功率/频偏），按退化模型（S 形悬崖：低电平近基线 PER、临界档位陡升、参数【待实测】占位可校准）产出与真链路同构的 KPI 样本流；模型域外输入夹紧并标注。
  - 签名意图：输入: 注入事件流+模型参数 / 输出: KPI 样本流（同 normalize_kpi 形状）/ 错误: 不抛出（域外夹紧+标注）。
  - 调用方：record_run_streams（sim 模式 DUT 路）
  - tested 策略：自有单测（单调性+悬崖档位）
  - 核验命令：测试: dut_sim
  - **apply_cliff_model** [L1|新增]
    - 职责：单点退化计算：给定（样式,JSR/电平,频偏）→PER（sigmoid 悬崖），纯函数、参数可注入。
    - 签名意图：输入: 注入状态+模型参数 / 输出: PER / 错误: 域外输入→夹紧值+标记。
    - 调用方：simulate_link_degradation
    - tested 策略：上游覆盖: simulate_link_degradation
    - 核验命令：上游覆盖: simulate_link_degradation

## 功能块 normalize_kpi ← R21

（R21：KPI 数据模型与 PER 口径——两链路+sim 统一模型、PER≤10% 判据、BER→PER 口径声明、异源冲突拒。）

- **normalize_kpi** [L0|新增]
  - 职责：统一 KPI 模型出口：把 ESP32/NRF24/sim 三源样本归一为统一行（时间戳/链路名/PER/重传/RSSI?/来源标记），compute_per 统一计算口径（EN 300 328 判据字段），附口径元数据（BER→PER 声明、F13 数字空缺标注）；异源字段冲突拒绝并指源。
  - 签名意图：输入: 任一源原始样本 / 输出: 统一 KPI 行+口径元数据 / 错误: 字段冲突/类型不符→KpiError（指明源与字段）。
  - 调用方：record_run_streams（DUT 路出口）；execute_gb42590_protocol（判据输入）
  - tested 策略：自有单测
  - 核验命令：测试: kpi_model
  - **compute_per** [L1|新增]
    - 职责：PER 计算纯函数：错误包/总包（窗口参数化），附样本量与置信区间口径；样本量不足返回不可用标记。
    - 签名意图：输入: 错包数/总包数+窗口 / 输出: PER+样本量标记 / 错误: 总包为 0→不可用标记（不抛出）。
    - 调用方：normalize_kpi；check_failure
    - tested 策略：上游覆盖: normalize_kpi
    - 核验命令：上游覆盖: normalize_kpi

## 功能块 record_run_streams ← R22

（R22：三路对齐采集——DUT-KPI∥监测谱∥注入事件统一单调钟、对齐误差统计、单路超时策略。）

- **record_run_streams** [L0|新增]
  - 职责：三路采集编排：并行驱动 DUT 路（真链路或 simulate_link_degradation）、监测路（capture_monitor_spectrum+compute_spectrum_stats）、事件路（append_event 汇聚），统一主机单调钟盖戳；compute_alignment_error 统计对齐误差入结果 JSON；单路超时按策略（记录继续/停止，发射安全优先）处置。
  - 签名意图：输入: 运行上下文+三路源配置 / 输出: kpi.csv+monitor.csv+events.jsonl+对齐统计 / 错误: 关键路（事件/DUT）丢失→停发射+StreamError；监测路丢失→记录降级继续。
  - 调用方：execute_gb42590_protocol；run_demo（采集阶段）
  - tested 策略：自有单测
  - 核验命令：测试: align_streams
  - **compute_alignment_error** [L1|新增]
    - 职责：对齐误差统计：对三路事件按时间邻近配对（如档位变化↔KPI 跳变↔谱变化），产出配对时延分布（P50/P95）。
    - 签名意图：输入: 三路时间序列 / 输出: 对齐误差统计 / 错误: 可配对事件不足→返回样本不足标记。
    - 调用方：record_run_streams
    - tested 策略：上游覆盖: record_run_streams
    - 核验命令：上游覆盖: record_run_streams

## 功能块 execute_gb42590_protocol ← R23

（R23：GB 42590 §5.11 步进协议执行器——噪声/单音/多音、带宽≥链路带宽、−5dB 起 5dB 递增、失效即停记 P_crit、达上限标"未失效"。）〔2026-11-24 勘正（R200/B101 移交，原文不回改）：原文“失效即停”已于演进轮⑭ R200（2026-11-24 裁决，B101 落地）舍弃——首次超阈照常记录 `failure_level` 记 P_crit 并置 `protocol_status='failed'`，但不再中断阶梯，而是继续扫描至末档，改造后规约见正文 L3234 `execute_gb42590_protocol` 域四十一新块。〕

- **execute_gb42590_protocol** [L0|新增]
  - 职责：国标测法编排：按样式（噪声/单音/多音）合成干扰（带宽≥链路带宽校验）→run_baseline_check 放行→run_power_ladder 执行步进（判据=check_failure）→失效时 record_failure_level 记 P_crit→汇总失效电平表；判据永不触发时达上限即停并标注"未失效"。
  - 签名意图：输入: 规范化场景+链路参考功率 / 输出: 协议化结果（失效电平表+各档 KPI 摘要+未失效标注）/ 错误: 步进/采集异常→沿停发射语义上抛 ProtocolError。
  - 调用方：run_demo；serve_console（国标场景卡）
  - tested 策略：自有单测
  - 核验命令：测试: gb42590_executor
  - **check_failure** [L1|新增]
    - 职责：失效判据评估：给定窗口 KPI（compute_per 口径）与阈值（默认 PER>10%），返回失效/未失效+依据；纯函数。
    - 签名意图：输入: PER+样本量+阈值 / 输出: 判定（bool+依据）/ 错误: 样本不足→未失效+样本量标记。
    - 调用方：execute_gb42590_protocol；run_power_ladder（判据回调）
    - tested 策略：上游覆盖: execute_gb42590_protocol
    - 核验命令：上游覆盖: execute_gb42590_protocol
  - **record_failure_level** [L1|新增]
    - 职责：失效电平登记：捕获失效瞬间的档位/电平/JSR/KPI 快照/时间戳，写入运行结果与失效电平表条目（多样式可累积）。
    - 签名意图：输入: 失效上下文 / 输出: 失效电平表条目 / 错误: 上下文字段缺失→补"未知"并标注。
    - 调用方：execute_gb42590_protocol
    - tested 策略：上游覆盖: execute_gb42590_protocol
    - 核验命令：上游覆盖: execute_gb42590_protocol

## 功能块 run_baseline_check ← R24

（R24：无干扰对照段——每轮先跑无干扰基线，异常即中止防误报。）

- **run_baseline_check** [L0|新增]
  - 职责：正式注入前的对照段：不发射干扰采集基线 KPI 窗口，基线 PER 超阈（链路自身故障/环境噪声）→中止运行（独立退出码语义）并给出排查提示；健康则输出基线统计供报告对照。
  - 签名意图：输入: 运行上下文+基线阈值 / 输出: 基线报告（放行/中止+统计）/ 错误: 采集异常→沿停发射语义上抛。
  - 调用方：execute_gb42590_protocol（前置）；run_demo
  - tested 策略：自有单测
  - 核验命令：测试: baseline_guard

## 功能块 plot_triple_curves ← R25

（R25：三元曲线——PER–电平/吞吐–误码/事件时间线三图+中文字体无缺字、数据不足出部分图。）

- **plot_triple_curves** [L0|新增]
  - 职责：由对齐三路数据组装并绘制三张 PNG：build_curve_frames 出数据帧→matplotlib 绘制（内置中文字体注册，全中文标签零缺字）；数据不足时输出已得部分并在结果标注缺项。
  - 签名意图：输入: 运行目录三路数据 / 输出: 三张 PNG+图数据表 / 错误: 全部数据缺失→CurveError；部分缺失→降级出图。
  - 调用方：build_report（图谱来源）
  - tested 策略：自有单测
  - 核验命令：测试: triple_curves
  - **build_curve_frames** [L1|新增]
    - 职责：把三路原始数据规整为三张图的数据帧（x/y 序列+标注点：失效档、档位变化线），纯计算。
    - 签名意图：输入: kpi/events/monitor 数据 / 输出: 三个数据帧 / 错误: 数据空→空帧标记。
    - 调用方：plot_triple_curves
    - tested 策略：上游覆盖: plot_triple_curves
    - 核验命令：上游覆盖: plot_triple_curves

## 功能块 compare_failure_boundaries ← R26

（R26：边界对比与薄弱定位——多样式失效电平对比表+薄弱样式/频点结论。）

- **compare_failure_boundaries** [L0|新增]
  - 职责：跨轮聚合失效电平：多样式/多频点对比表（失效电平升序），定位最薄弱样式/频点（失效电平最低者）并生成结论段（供跳频/纠错改进引用）；样本不足降级单样式报告。
  - 签名意图：输入: 多轮失效电平条目 / 输出: 对比表+定位结论 / 错误: 仅一轮可用→降级标注输出。
  - 调用方：build_report（结论段）；run_demo（多场景汇总）
  - tested 策略：自有单测
  - 核验命令：测试: boundary_compare

## 功能块 write_sigmf_recording ← R27

（R27：SigMF 录制与自动标注——IQ 归档+样式/功率档/时间窗/后端标注、磁盘预检、写失败停发射。）

- **write_sigmf_recording** [L0|新增]
  - 职责：把监测/发射 IQ 按 SigMF v1.2 归档：磁盘空间预检（不足→停发射路径）→数据分块写+元数据（annotate_truth_labels 自动标注）落盘→完成后校验对完整性。
  - 签名意图：输入: IQ 流+运行上下文 / 输出: SigMF 对路径 / 错误: 写失败/磁盘不足→StorageError（已停发射）。
  - 调用方：record_run_streams（录制路）
  - tested 策略：自有单测
  - 核验命令：测试: sigmf_record
  - **annotate_truth_labels** [L1|新增]
    - 职责：把运行事实（样式/参数/功率档序列/时间窗/后端/时钟口径）写入 SigMF 全局与捕获元数据标注段（标准字段+自定义命名空间）。
    - 签名意图：输入: 运行事实 / 输出: SigMF 元数据标注 dict / 错误: 事实字段缺失→该字段标"未知"。
    - 调用方：write_sigmf_recording
    - tested 策略：上游覆盖: write_sigmf_recording
    - 核验命令：上游覆盖: write_sigmf_recording

## 功能块 index_dataset ← R28

（R28：数据集索引与检索——按样式/频段/日期/后端检索、索引损坏重建。）

- **index_dataset** [L0|新增]
  - 职责：跨运行数据集索引：登记每次 SigMF 对与关键标注（样式/频段/日期/后端/失效电平）到索引文件，query_dataset 检索；索引损坏时从 runs 目录重建并告警。
  - 签名意图：输入: 运行记录（登记）或查询条件 / 输出: 索引条目/查询结果 / 错误: 索引损坏→IndexWarn+自动重建。
  - 调用方：train_classifier（取数）；build_report（数据引用）
  - tested 策略：自有单测
  - 核验命令：测试: dataset_index
  - **query_dataset** [L1|新增]
    - 职责：条件检索（样式/频段/日期区间/后端/标签组合），返回 SigMF 路径+标注分组（供训练按批次分组）。
    - 签名意图：输入: 查询条件 / 输出: 条目列表（含批次分组键）/ 错误: 条件字段未知→QueryError。
    - 调用方：index_dataset；train_classifier；grouped_cv_evaluate
    - tested 策略：上游覆盖: index_dataset
    - 核验命令：上游覆盖: index_dataset

## 功能块 make_spectrogram ← R29

（R29：谱图生成——IQ→谱图变换参数化、训练推理共用、短段跳过计数。）

- **make_spectrogram** [L0|新增]
  - 职责：IQ 段→谱图数组（STFT，窗长/重叠/频率轴参数化），训练与推理共用同一实现保证分布一致；段长不足跳过并计数；可输出 PNG 预览。
  - 签名意图：输入: IQ 数组+参数 / 输出: 谱图数组（dB）+跳段计数 / 错误: 参数域错（nfft/hop）→ValueError；IQ 含非有限值→ValueError（含位置计数）；输入空→空谱(0,0)+skipped=1（不抛）。
  - 调用方：train_classifier；grouped_cv_evaluate；predict_style
  - tested 策略：自有单测
  - 核验命令：测试: spectrogram

## 功能块 train_classifier ← R30

（R30：七分类训练——谱图 CNN、remote-compute 派发/本地降级、样本不足拒训、Dry-run。）

- **train_classifier** [L0|新增]
  - 职责：训练入口：index_dataset('query') 取数→make_spectrogram 出特征→样本量检查（不足拒训）→dispatch_remote_training 派发远程 GPU（显式参数才本地 CPU 降级）→回收模型文件+训练日志（指标入 metrics 记录，禁止预写）。
  - 签名意图：输入: 数据查询条件+训练超参+执行地（remote/local）/ 输出: 模型文件+训练报告 / 错误: 样本不足→TrainError；远程不可达且未显式降级→TrainError。
  - 调用方：run_demo（训练场景）；CLI 入口
  - tested 策略：自有单测（小样本 sanity+拒训）；远程 Dry-run
  - 核验命令：测试: train_classifier
  - **dispatch_remote_training** [L1|新增]
    - 职责：把训练任务打包派发到 remote-compute 远程算力（同步数据/拉起任务/回收产物/记录算力选项），失败返回原因供上层决定降级。
    - 签名意图：输入: 训练包（代码路径+数据+超参）/ 输出: 远程产物（模型+日志）/ 错误: 派发/回收失败→RemoteError（含原因）。
    - 调用方：train_classifier
    - tested 策略：上游覆盖: train_classifier
    - 核验命令：上游覆盖: train_classifier

## 功能块 grouped_cv_evaluate ← R31

（R31：分组 CV 评测——按录制批次分组防泄漏、混淆矩阵+Macro-F1、目标 0.85 如实记录。）
〔改造点·快速通道（R93·演进轮④ 2026-10-15）：报告增评测口径标注字段（缺省 intrinsic_dummy/对齐 aligned_template）+官方对齐回调 make_predict_style_callbacks（新叶）——内置 dummy 保留缺省、既有自定义回调参数面与样本契约不变；详见域二十三功能块〕

- **grouped_cv_evaluate** [L0|新增]
  - 职责：评测协议：make_group_splits 按录制批次（run id）划分 K 折（同批次不跨组）→逐折训练/推理（小模型或已训模型微调口径）→汇总混淆矩阵+Macro-F1+分组泄漏自检（构造段级划分对比实验证明无泄漏高估）；内部目标 0.85 不达标如实记录。
  - 签名意图：输入: 数据集索引+模型工厂+K / 输出: 评测报告（矩阵/F1/泄漏自检）/ 错误: 批次信息缺失→EvaluateError（拒绝评测）。
  - 调用方：train_classifier（训练后评测）；build_report（识别段）
  - tested 策略：自有单测
  - 核验命令：测试: grouped_cv
  - **make_group_splits** [L1|新增]
    - 职责：分组划分纯函数：按批次键把样本分组后划 K 折（组粒度，防段级泄漏），返回折索引；组数<K→降级折数并标注。
    - 签名意图：输入: 样本批次键列表+K / 输出: 折划分 / 错误: 组数不足→降级标注（不抛出）。
    - 调用方：grouped_cv_evaluate；run_rff_pipeline
    - tested 策略：上游覆盖: grouped_cv_evaluate
    - 核验命令：上游覆盖: grouped_cv_evaluate

## 功能块 predict_style ← R32

（R32：识别推理服务——单 run/单段 IQ 出样式+置信度入报告、模型缺失标注不阻塞。）
〔改造点·快速通道（R91/R92·演进轮④ 2026-10-15）：决策序门控感知化（_classify_dummy 改造+三新叶 _signal_features/_extract_gate_segments/_rule_decision——两叶自现体内提出）+模板路分流（_predict_one 改造+新叶 _template_classify+shared spectral_template_match）——改造后目标态详见域二十三功能块；顶层签名与批量行为不变〕

- **predict_style** [L0|新增]
  - 职责：推理入口：加载模型（缺失→返回"未识别"标注不阻塞主流程）→make_spectrogram→七分类前向→输出（标签+置信度+模型版本）供报告识别段；支持批量段聚合投票。
  - 签名意图：输入: IQ/SigMF 路径+模型（可空）/ 输出: 识别结果行 / 错误: 模型缺失→带标注的未识别结果（不抛出）。
  - 调用方：build_report；serve_console（在线识别）
  - tested 策略：自有单测
  - 核验命令：测试: infer_service

## 功能块 run_emc_conduction_sim ← R33 [P1]

（R33：EMC 传导摸底模拟——模拟 LISN+供电线传导电平流程、图谱段+模拟口径声明。）

- **run_emc_conduction_sim** [L0|新增]
  - 职责：传导摸底模拟流程：以模拟 LISN（sim 仪表）读取供电线传导发射电平（仿真读数模型），按限值线比较出余量图谱段；输出附 make_disclaimer_block 模拟口径声明；真仪表要求经 visa 槽时读数来源标注切换。
  - 签名意图：输入: EMC 场景（频段/限值线）/ 输出: 传导摸底图谱段+声明 / 错误: 场景频段超模拟域→裁剪+标注。
  - 调用方：build_report（EMC 段）；run_demo（EMC 场景）
  - tested 策略：自有单测
  - 核验命令：测试: emc_conduction

## 功能块 run_emc_radiation_sim ← R34 [P1]

（R34：EMC 辐射摸底模拟——屏蔽环境+标准增益补偿模型、辐射图谱+洁净度结论、模拟声明。）

- **run_emc_radiation_sim** [L0|新增]
  - 职责：辐射摸底模拟流程：模拟屏蔽环境天线测量（增益补偿模型经 compensate_link_power 口径），产出辐射发射图谱+频谱洁净度核验结论段；附模拟口径声明。
  - 签名意图：输入: EMC 场景 / 输出: 辐射图谱段+洁净度结论 / 错误: 同 R33 语义。
  - 调用方：build_report；run_demo
  - tested 策略：自有单测
  - 核验命令：测试: emc_radiation

## 功能块 run_emc_sweep ← R35 [P1]

（R35：EMC 步进扫频与杂散/敏感度流程——扫描编排、1kHz–3GHz 模拟口径、越界裁剪。）

- **run_emc_sweep** [L0|新增]
  - 职责：EMC 扫描编排：plan_frequency_sweep 生成步进扫描计划（模拟 EMI 接收机执行，1kHz–3GHz 口径）→逐点采集（杂散发射搜索/敏感度监测流程）→汇总扫描图谱与结论段；频率域越界裁剪并标注。
  - 签名意图：输入: 扫描场景（起止/步进/检波方式）/ 输出: 扫描图谱+结论段 / 错误: 计划空（起止颠倒）→SweepError。
  - 调用方：build_report；run_demo
  - tested 策略：自有单测
  - 核验命令：测试: emc_sweep
  - **plan_frequency_sweep** [L1|新增]
    - 职责：扫描计划纯函数：起止/步进/驻留→有序扫描点表（含检波方式与带宽标注），支持对数/线性两种刻度。
    - 签名意图：输入: 起止频率+步进+刻度 / 输出: 扫描点表 / 错误: 起止非法→SweepError。
    - 调用方：run_emc_sweep
    - tested 策略：上游覆盖: run_emc_sweep
    - 核验命令：上游覆盖: run_emc_sweep

## 功能块 build_gain_calibration ← R36

（R36：发射端增益标定表——标定流程+存储、单调性检查、非单调拒用、【待实测】占位。）

- **build_gain_calibration** [L0|新增]
  - 职责：标定流程编排：逐增益档注入已知信号→读实际功率（仪表/监测通道）→check_monotonicity 校验→存储标定表文件（频率点×增益档→功率）；实测数据缺失时生成【待实测】占位表（禁止预写数字）。
  - 签名意图：输入: 标定测量序列（或占位请求）/ 输出: 标定表文件 / 错误: 样本不足/非单调→CalibrationError（拒用）。
  - 调用方：lookup_jsr（表来源）；set_channel_attenuation（表来源）；CLI 标定入口
  - tested 策略：自有单测
  - 核验命令：测试: gain_calibration
  - **check_monotonicity** [L1|新增]
    - 职责：单调性纯函数：增益档→功率序列非降校验（容差参数化），返回逐点违例列表。
    - 签名意图：输入: (档,功率) 序列+容差 / 输出: 违例列表 / 错误: 不抛出（结果由上层转拒用）。
    - 调用方：build_gain_calibration
    - tested 策略：上游覆盖: build_gain_calibration
    - 核验命令：上游覆盖: build_gain_calibration

## 功能块 calibrate_leakage ← R37

（R37：监测通道回校与自漏扣除——固定几何一次标定、扣除后监测统计、未扣除标注。）

- **calibrate_leakage** [L0|新增]
  - 职责：自漏标定与扣除：固定几何下测 CH1→CH2 耦合系数（频点→耦合 dB 表）存档；监测统计应用扣除（无标定表时标注"未扣除"继续）；回校监测通道增益漂移。
  - 签名意图：输入: 标定会话数据（或扣除请求+监测值）/ 输出: 耦合表/扣除后统计 / 错误: 标定数据不足→CalibrationWarn+未扣除标注。
  - 调用方：compute_spectrum_stats（扣除出口）；capture_monitor_spectrum
  - tested 策略：自有单测
  - 核验命令：测试: leak_calibration

## 功能块 compensate_link_power ← R38

（R38：全链路补偿计算器——公式(6) P_actual=P_measured+L_link+C_ant、无表频点标注。）

- **compensate_link_power** [L0|新增]
  - 职责：公式(6) 补偿：对频点 f 取测量功率+load_calibration_table（L_link 线损表+C_ant 天线系数表）代数和得真实功率；频点无表→结果标"不可信（无补偿表）"；一期覆盖 2.4G/5.8G，全频段表随远期标定扩展。
  - 签名意图：输入: (f, P_measured) 序列+补偿表 / 输出: P_actual 序列+可信度标记 / 错误: 不抛出——表损坏/缺失/占位统一该表贡献 None 且 confidence='no_table'（未知项不计入 p_actual）。
  - 调用方：run_emc_radiation_sim；compute_spectrum_stats；build_report（功率口径）
  - tested 策略：自有单测
  - 核验命令：测试: link_compensation

## 功能块 open_sim_siggen ← R39 [P1]

（R39：1433D 信号源模拟后端——1MHz–20GHz、0.5dB 分辨率/1ppm 仿真口径、插槽接入。）

- **open_sim_siggen** [L0|新增]
  - 职责：1433D 仿真后端（注册名 sim_siggen_1433d）：SCPI 等价参数面（频率 1MHz–20GHz/功率/调制样式），仿真读数口径（0.5dB 分辨率/1ppm/相噪指标仿真相位噪声模型）；超仿真模型域返回标注。
  - 签名意图：输入: SCPI 等价参数 / 输出: 仿真波形/读数 / 错误: 超域→ValueError（消息附模型有效域）。
  - 调用方：manage_backend_registry（注册）；create_visa_driver（命令映射共用）
  - tested 策略：自有单测
  - 核验命令：测试: sim_1433d

## 功能块 open_sim_analyzer ← R40 [P1]

（R40：RSA513A 频谱仪模拟后端——DPX 级监测、≥13.6GHz、±1.5dB 仿真口径、对标表1 规格。）

- **open_sim_analyzer** [L0|新增]
  - 职责：RSA513A 仿真后端（注册名 sim_rsa513a）：观测参数面（频率上限 13.6GHz/RBW/VBW/DPX 帧），仿真谱读数（幅度不确定度 ±1.5dB 仿真模型），规格对标表1 声明；与真实监测流接口兼容。
  - 签名意图：输入: 观测参数 / 输出: 仿真谱数据 / 错误: 超域→ValueError（消息附域）。
  - 调用方：manage_backend_registry（注册）；run_emc_sweep（可配执行仪表）
  - tested 策略：自有单测
  - 核验命令：测试: sim_rsa513a

## 功能块 open_sim_mixer ← R41 [P1]

（R41：13GHz 混频扩展模拟——f_RF=f_LO+f_IF 变换+镜像抑制+本振稳定度→相噪口径。）

- **open_sim_mixer** [L0|新增]
  - 职责：13GHz 混频扩展仿真后端：upconvert_with_image_rejection 执行上变频（f_RF=f_LO+f_IF）与镜像抑制（腔体滤波等效模型），本振稳定度参数→输出相噪口径；串接 sim 信号源/分析仪演示 13GHz 全链。
  - 签名意图：输入: IF/LO 参数 / 输出: RF 仿真流+相噪口径 / 错误: 镜像抑制超域→ValueError（消息附非负域，标注）。
  - 调用方：manage_backend_registry（注册）；open_sim_siggen/open_sim_analyzer（串接）
  - tested 策略：自有单测
  - 核验命令：测试: sim_mixer13g
  - **upconvert_with_image_rejection** [L1|新增]
    - 职责：单次上变频纯函数：IF+LO→RF（含镜像分量幅度按抑制比残留），输出频谱标注。
    - 签名意图：输入: IF 频率/功率+LO+抑制比 / 输出: RF 频率/功率+镜像残留 / 错误: 参数非正→ValueError。
    - 调用方：open_sim_mixer
    - tested 策略：上游覆盖: open_sim_mixer
    - 核验命令：上游覆盖: open_sim_mixer

## 功能块 open_sim_emi_receiver ← R42 [P1]

（R42：EMI 接收机模拟后端——1kHz–3GHz、CISPR 口径读数、-150dBm/Hz 底噪仿真。）

- **open_sim_emi_receiver** [L0|新增]
  - 职责：EMI 接收机仿真后端（注册名 sim_emi_receiver）：CISPR 式读数（峰值/准峰值/平均值检波），频段 1kHz–3GHz、底噪 -150dBm/Hz 仿真口径；供 R33–R35 与独立 EMC 支路演示；所有读数带"模拟"标记。
  - 签名意图：输入: 测量参数（频率/检波/带宽）/ 输出: CISPR 式读数 / 错误: 超域→ValueError（消息附频段域）。
  - 调用方：manage_backend_registry（注册）；run_emc_conduction_sim/run_emc_sweep
  - tested 策略：自有单测
  - 核验命令：测试: sim_emi_receiver

## 功能块 open_sim_attenuator ← R43 [P1]

（R43：程控衰减器模拟后端——≥60dB 量程/纳秒级档仿真、与 R12 同接口可替换。）

- **open_sim_attenuator** [L0|新增]
  - 职责：程控衰减器仿真后端：≥60dB 量程、档位粒度与切换时延仿真（纳秒级口径），实现与 set_channel_attenuation 相同的接口（粗档插件可替换），支撑 0–10km 全量程距离模拟演示。
  - 签名意图：输入: 衰减请求（dB/档位）/ 输出: 实达衰减+切换时延 / 错误: 超量程→ValueError（消息附量程域）。
    （B15 Ruling：五仿真后端统一 ValueError 器件域口径——attenuator 不复用
    set_channel_attenuation 的 AttenuationError，该异常保留给编排层的档位可达域判断，
    器件域校验与编排可达域异常分层。）
  - 调用方：set_channel_attenuation（可替换粗档）；manage_backend_registry
  - tested 策略：自有单测
  - 核验命令：测试: sim_attenuator

## 功能块 run_demo ← R44

（R44：一键命令编排器——单命令串联主链、参数化后端/场景、分阶段退出码、异常先停发射。）

> 演进补注（2026-10-14，R75）：本块新增公共入口 **run_scenario**（`__all__` 导出；无头单场景运行——网页操控台/程序化复用通道，不打印不退出、一切入返回值 dict；与 CLI run_demo 同构编排链，共享 _execute_pipeline/_execute_stage；scenario 完整 dict 直装载为第二通道——网页侧薄载荷的名解析与文件合并在 serve_console 缺省 runner 完成；可选 stop 急停协作容器（B24 C1：{'flag'} 编排旗+'backend' 后端句柄写回通道）；返回 status/exit_code/failure_levels 同 CLI 三态口径，stopped=1 未完成口径）。

- **run_demo** [L0|新增]
  - 职责：CLI 总入口（`demo` 命令）：load_scenario→guard_compliance→autodetect_backend→resolve_clock_reference→manage_run 内 execute_scenario（基线→步进→采集→失效→出结果）→build_report；manage_run 收尾（result.json 落盘）+scenario_result 附注后→verify_report_traceability（R105 假红修复：不得在 execute 回调内先于 finalize 运行）→update_ledger（可选）；退出码 0/1/2 语义贯通；任何异常经 stop_transmit_safely 收尾。
  - 签名意图：输入: CLI 参数（场景路径/后端/选项）/ 输出: 运行目录+摘要行+退出码 / 错误: 校验失败=2；运行失败=1（均已停发射）。
  - 调用方：CLI 入口；CI（sim 全流程验收）
  - tested 策略：自有单测
  - 核验命令：测试: demo_pipeline
  - **execute_scenario** [L1|新增]
    - 职责：单场景执行阶段函数：在 manage_run 上下文内按场景类型分派（gb42590/自定义梯度/距离演变/EMC）编排各功能块，产出统一运行结果对象供报告与台账消费。
    - 签名意图：输入: 运行上下文+场景 / 输出: 运行结果对象 / 错误: 各阶段异常透传（上下文保证停发射）。
    - 调用方：run_demo；serve_console（启动运行）
    - tested 策略：上游覆盖: run_demo
    - 核验命令：上游覆盖: run_demo
  - **_verify_traceability** [L1|新增·R105]
    - 职责：manage_run 收尾 + scenario_result 附注后调用 verify_report_traceability；异常归一为六键 + error（passed=False/status=unverifiable），附 state 并 best-effort 直写 run.log 一行（不走 finalize 后降级缓冲）。
    - 签名意图：输入: run_record+state（report_path/run_dir）/ 输出: 无（写 state['traceability']）/ 错误: 不抛（异常转 unverifiable）。
    - 调用方：_execute_pipeline
    - tested 策略：上游覆盖: run_demo（时序行为级断言：调用时 result.json 已含 scenario_result）
    - 核验命令：测试: pytest -k "demo_pipeline"（R105 验收继承）

## 功能块 build_report ← R45

（R45：报告生成器——三元曲线/失效电平表/监测谱/识别/EMC 段+口径脚注+≥5 频点图谱位、缺项标"缺"。）

- **build_report** [L0|新增]
  - 职责：报告总装：由运行目录组装 report.md+网页视图——plot_triple_curves 图谱、失效电平表、compare_failure_boundaries 结论、监测谱图、predict_style 识别段、EMC 段（如启用）、render_disclaimer_sections 口径脚注、assemble_frequency_plots 频点图谱位（≥5 位，一期按实有频点如实标注）；数字全部来自本 run 数据（R46 校验对象）。
  - 签名意图：输入: 运行目录+结果对象 / 输出: report.md+图集+网页段 / 错误: 产物缺失→该段标"缺项"不虚构。
  - 调用方：run_demo；serve_console（报告中心）
  - tested 策略：自有单测
  - 核验命令：测试: report_builder
  - **render_disclaimer_sections** [L1|新增]
    - 职责：脚注组装：调用 make_disclaimer_block 按报告上下文（后端/时钟/口径选择）拼装完整声明区（PER 口径/非 CISPR/屏蔽盒/仅自建链路/GB 42590 预研定位/数字纪律说明）。
    - 签名意图：输入: 报告上下文 / 输出: 声明区 markdown / 错误: 上下文字段缺失→补"未记录"。
    - 调用方：build_report
    - tested 策略：上游覆盖: build_report
    - 核验命令：上游覆盖: build_report
  - **assemble_frequency_plots** [L1|新增]
    - 职责：频点图谱位组装：收集多频点（2.4G 各信道/5.8G 监测段）图谱，保证报告含 ≥5 个图谱位（不足如实标注缺哪些频点）。
    - 签名意图：输入: 多频点图谱数据 / 输出: 图谱区段+计数 / 错误: 无任何频点→空段标注。
    - 调用方：build_report
    - tested 策略：上游覆盖: build_report
    - 核验命令：上游覆盖: build_report

## 功能块 verify_report_traceability ← R46

（R46：报告数字溯源校验——每个关键数字回溯数据文件行级引用、不一致即失败。）

- **verify_report_traceability** [L0|新增]
  - 职责：溯源校验：extract_report_numbers 抽取报告关键数字→逐个回查 runs 数据文件（kpi/events/monitor）同值存在→不一致列差异并失败；通过则报告页盖"数字可溯源"标记。
  - 签名意图：输入: report.md+运行目录 / 输出: 校验报告（通过/差异清单）/ 错误: 数字无出处→TraceError（列出数字与位置）。
  - 调用方：run_demo（报告后置步骤）
  - tested 策略：自有单测
  - 核验命令：测试: report_traceability
  - **extract_report_numbers** [L1|新增]
    - 职责：从 markdown 报告抽取带上下文的关键数字（电平/PER/JSR/F1 等）与所在行号，供回查。
    - 签名意图：输入: report.md 文本 / 输出: 数字条目列表（值/类型/行号）/ 错误: 不抛出。
    - 调用方：verify_report_traceability
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability

## 功能块 serve_console ← R47

（R47：Web 服务与 API——FastAPI+WS、场景 CRUD/启动急停/状态流/报告列表、非法请求 400 指错。）

> 演进补注（2026-10-14，R75）：场景启动 **双载荷合并契约**——POST /api/run body {'scenario': dict}：全载荷（含 'style'）直行；薄载荷（缺 'style'）须携 'name'，经 scenario_dir/<name>.yaml 全口径装载后在册键覆盖合并（可合并键域 _MERGEABLE_KEYS = 场景在册键 ∪ 执行信封键）。**_KNOWN_KEYS 跨模块耦合**：_MERGEABLE_KEYS 直接取自 src.load_scenario.validate_scenario_schema._KNOWN_KEYS（场景白名单键数单一事实源——键域变动两处同振，audit_responsibility_alignment 以代码实测键数为动态锚校验本契约登记在册）。

- **serve_console** [L0|新增]
  - 职责：Web 服务入口：create_console_app 构建 FastAPI 应用（场景 CRUD、run 启动/急停、状态与实时流端点、报告列表、清单完成度代理端点）+静态页面托管+WS 连接管理；uvicorn 拉起；非法请求 400 带字段级指错。
  - 签名意图：输入: 服务配置（端口/运行根目录）/ 输出: 运行中的服务 / 错误: 端口占用→ServiceError。
  - 调用方：CLI 入口（start 脚本）
  - tested 策略：自有单测（API 合约+急停端点）
  - 核验命令：测试: console_api
  - **create_console_app** [L1|新增]
    - 职责：纯工厂：组装路由/WS hub/静态资源/异常处理为 ASGI 应用（可测试性：不绑端口）。
    - 签名意图：输入: 依赖注入（运行器/实时流源）/ 输出: FastAPI 实例 / 错误: 依赖缺失→AppError。
    - 调用方：serve_console
    - tested 策略：上游覆盖: serve_console
    - 核验命令：上游覆盖: serve_console

## 功能块 render_console_pages ← R48

（R48：操控台前端——Vue3 CDN+Canvas 页面、场景卡/状态/报告中心/清单入口、断线提示重连。）

> 演进补注（2026-10-14，R75）：页面元素枚举更新（演进期实测全集）——急停按钮（#emergency-stop，四分支文案按 /api/stop 响应真值优先：stop_failed 异常/stopped 已停/no_backend 旗置/兜底）；运行结果轮询回显（202→GET /api/runs/{id} 至终态，120s 超时提示转报告中心）；清单完成度内联（/api/ledger 直读 done/total）；场景编辑器区块（#scenario-editor，R57 表单/YAML 双模式）；三路图区（Canvas 实时 KPI/监测/控制帧渲染，R58，急停红标含 emergency_stopped 帧）等；页面骨架经 localize_console_assets 七页化（R56，Vue3 vendor 本地化）。

- **render_console_pages** [L0|新增]
  - 职责：前端页面产出：单文件 HTML+Vue3(CDN)+Canvas 页面（无 Node 构建）——场景卡片、滑杆调参、后端/链路/时钟状态区、报告中心列表、清单完成度入口；build_scenario_cards 由场景目录渲染卡片数据；WS 断线横幅+自动重连。
  - 签名意图：输入: 场景目录+配置 / 输出: 静态页面资产 / 错误: 场景目录空→空态页面（不报错）。
  - 调用方：serve_console（静态托管）
  - tested 策略：自有单测（关键元素 smoke）
  - 核验命令：测试: console_ui
  - **build_scenario_cards** [L1|新增]
    - 职责：把场景文件目录转为卡片数据（名称/描述/样式标签/风险级/推荐后端），供前端渲染。
    - 签名意图：输入: 场景文件列表 / 输出: 卡片数据列表 / 错误: 单个场景损坏→跳过并在卡片列表标注。
    - 调用方：render_console_pages
    - tested 策略：上游覆盖: render_console_pages
    - 核验命令：上游覆盖: render_console_pages

## 功能块 push_realtime_kpi ← R49

（R49：实时 KPI 曲线与急停——WS 推送端到端 <500ms 目标、急停本地直达先停发射、积压降频。）

- **push_realtime_kpi** [L0|新增]
  - 职责：实时流枢纽：订阅三路数据→WS 广播 KPI/监测曲线帧；measure_refresh_latency 测端到端延迟（事件→页面可达戳）入结果 JSON（<500ms 判据）；推送积压自动降频+标注。
  - 签名意图：输入: 实时流源+WS hub / 输出: 广播统计+延迟统计 / 错误: 无订阅者→丢弃帧计数（不报错）。
  - 调用方：serve_console；execute_scenario（运行时挂载）
  - tested 策略：自有单测
  - 核验命令：测试: realtime_console
  - **measure_refresh_latency** [L1|新增]
    - 职责：延迟测量：给事件帧盖发送戳，收到页面回执（或模拟订阅者回执）算端到端延迟分布。
    - 签名意图：输入: 帧戳流 / 输出: 延迟统计（P50/P95/超阈率）/ 错误: 无回执→样本不足标记。
    - 调用方：push_realtime_kpi
    - tested 策略：上游覆盖: push_realtime_kpi
    - 核验命令：上游覆盖: push_realtime_kpi
  - **trigger_emergency_stop** [L1|新增]
    - 职责：急停路径：先 stop_transmit_safely（不经任何队列直调）→再停场景执行→UI 广播急停事件→记录急停事件（操作来源/时刻）。
    - 签名意图：输入: 运行上下文+来源标识 / 输出: 急停结果 / 错误: 停发射本身失败→结果标注（不再抛出，安全路径）。
    - 调用方：serve_console（急停端点）；push_realtime_kpi
    - tested 策略：上游覆盖: push_realtime_kpi（急停断言）+ serve_console
    - 核验命令：上游覆盖: push_realtime_kpi

## 功能块 update_ledger ← R50

（R50：清单台账更新器——✅+日期+锚点写入技术支持版清单、统计节滚动、条目不存在拒、覆盖需显式。）

- **update_ledger** [L0|新增]
  - 职责：台账更新：定位清单条目（locate_ledger_row）→追加/更新「✅ 日期+实现锚点（函数/文件）」状态标注→滚动统计节计数；读测试结果自动或手动指定锚点均可；条目号不存在拒绝、已 ✅ 覆盖需显式参数。
  - 签名意图：输入: 清单条目号+锚点（+覆盖标志）/ 输出: 更新后清单 diff 摘要 / 错误: 条目不存在→LedgerError；冲突覆盖未授权→LedgerError。
  - 调用方：run_demo（验收后可选）；开发流程（每功能完成时）；CI（测试绿自动）
  - tested 策略：自有单测
  - 核验命令：测试: ledger_update
  - **locate_ledger_row** [L1|新增]
    - 职责：在《docs/全功能实现清单-技术支持版.md》中按编号精确定位条目行与状态列位置（结构感知：表格行匹配），返回行号与现状标注。
    - 签名意图：输入: 条目编号+清单路径 / 输出: 行定位+现状 / 错误: 找不到→LedgerError（附相近条目提示）。
    - 调用方：update_ledger；audit_ledger
    - tested 策略：上游覆盖: update_ledger
    - 核验命令：上游覆盖: update_ledger

## 功能块 audit_ledger ← R51

（R51：台账自检与注释率统计——✅ 锚点存在性核对、未完成无 ✅、注释率 ≥20% 结题轮口径。）

- **audit_ledger** [L0|新增]
  - 职责：自检：扫描清单全部条目——✅ 条目的锚点代码/测试在库中真实存在、未完成条目无 ✅、统计节与实际一致；输出差异清单；退出码语义（干净=0）。
  - 签名意图：输入: 清单路径+代码树根 / 输出: 自检报告 / 错误: 锚点失效→列差异（退出码 1）。
  - 调用方：CI；结题轮
  - tested 策略：自有单测
  - 核验命令：测试: ledger_audit
  - **count_comment_ratio** [L1|新增]
    - 职责：代码注释率统计：扫源码树（排除生成物/第三方）计注释行占比，输出分模块明细与总率（≥20% 目标口径）。
    - 签名意图：输入: 代码树根 / 输出: 注释率报告 / 错误: 无可统计文件→空报告标注。
    - 调用方：audit_ledger；结题轮
    - tested 策略：上游覆盖: audit_ledger
    - 核验命令：上游覆盖: audit_ledger

## 功能块 guard_compliance ← R52

（R52：合规红线校验器——功率上限 ≤0dBm 量级+可审计豁免、频段白名单、屏蔽盒提示、仅自建链路声明、不可跳过。）

- **guard_compliance** [L0|新增]
  - 职责：红线总闸：对任意场景/配置依次 check_power_cap（功率上限+豁免审计记录）、check_band_whitelist（2.4G/5.8G 法定频段）、环境与对象声明检查（屏蔽盒提示标志、仅自建链路声明）；任何一关失败即拒（无跳过路径）；load_scenario 前置调用，console 场景保存亦调用。
  - 签名意图：输入: 场景/配置对象 / 输出: 通过（含声明清单）/ 错误: 不抛出——超限→status='rejected' 携带条款清单（功率/频段/声明，不可跳过）。
  - 调用方：load_scenario；serve_console；run_demo
  - tested 策略：自有单测
  - 核验命令：测试: compliance_guard
  - **check_power_cap** [L1|新增]
    - 职责：功率上限纯校验：配置功率 ≤0dBm 量级上限（默认值+显式豁免记录审计条目），返回违例或豁免审计号。
    - 签名意图：输入: 功率配置+豁免凭证（可空）/ 输出: 通过/违例/豁免审计 / 错误: 不抛出（结果由总闸转拒）。
    - 调用方：guard_compliance
    - tested 策略：上游覆盖: guard_compliance
    - 核验命令：上游覆盖: guard_compliance
  - **check_band_whitelist** [L1|新增]
    - 职责：频段白名单纯校验：目标频段 ⊆ 2.4G/5.8G 无人机法定频段（2400–2483.5/5725–5829MHz），返回违例频段。
    - 签名意图：输入: 频段配置 / 输出: 通过/违例清单 / 错误: 不抛出。
    - 调用方：guard_compliance；load_scenario（经总闸）
    - tested 策略：上游覆盖: guard_compliance
    - 核验命令：上游覆盖: guard_compliance

  - **check_env_declarations** [L1|新增]
    - 职责：环境与对象声明纯校验：场景必须含屏蔽盒环境确认标志与仅自建链路声明两个必填字段，缺失即违例清单。
    - 签名意图：输入: 场景声明字段 / 输出: 通过/违例清单 / 错误: 不抛出（结果由总闸转拒）。
    - 调用方：guard_compliance
    - tested 策略：上游覆盖: guard_compliance
    - 核验命令：上游覆盖: guard_compliance

## 功能块 bridge_to_sitl ← R53 [P1]

（R53：SITL 链路退化注入桥——PER 台阶→ArduPilot SITL 丢包/时延注入、无 SITL 跳过不阻塞。）

- **bridge_to_sitl** [L0|新增]
  - 职责：把实测结果桥接 SITL：读运行结果 PER–电平台阶→map_per_to_injection 生成注入计划→经 pymavlink/SITL 参数通道实施链路丢包/时延注入；SITL 不在位/失联→跳过+标注（安全断开），不阻塞主流程。
  - 签名意图：输入: 运行结果+SITL 连接配置 / 输出: 注入会话报告 / 错误: SITL 失联→SitlWarn+安全断开（不抛出）。
  - 调用方：run_demo（可选拓展步）；CLI 独立入口
  - tested 策略：自有单测
  - 核验命令：测试: sitl_bridge
  - **map_per_to_injection** [L1|新增]
    - 职责：映射纯函数：PER–电平台阶→SITL 链路丢包率/时延参数表（分段线性+饱和）。
    - 签名意图：输入: 台阶数据+映射参数 / 输出: 注入参数表 / 错误: 台阶空→空表标注。
    - 调用方：bridge_to_sitl
    - tested 策略：上游覆盖: bridge_to_sitl
    - 核验命令：上游覆盖: bridge_to_sitl

## 功能块 run_rl_policy ← R54 [P1]

（R54：RL 干扰策略器——D3QN 反向用作调度策略、sim 在环小闭环、不收敛回退固定策略。）

- **run_rl_policy** [L0|新增]
  - 职责：RL 策略闭环：在 sim 环境（open_sim_backend+simulate_link_degradation）内以 D3QN 学习样式/功率调度（状态=链路 KPI+监测谱摘要，动作=样式/档位），训练与执行分离；不收敛→fallback_fixed_strategy 回退（如实记录训练曲线）；仅 sim 在环，不做开放辐射。
  - 签名意图：输入: 训练配置+环境工厂 / 输出: 策略模型+训练曲线+回退标记 / 错误: 环境异常→PolicyError（终止训练）。
  - 调用方：CLI 入口；run_demo（策略场景，可选）
  - tested 策略：自有单测（一轮冒烟+回退路径）
  - 核验命令：测试: rl_policy
  - **fallback_fixed_strategy** [L1|新增]
    - 职责：固定策略回退：按场景给定的样式/梯度序列执行（不学习），保证策略场景永有可执行路径。
    - 签名意图：输入: 场景 / 输出: 动作序列 / 错误: 场景非法→ValueError（B20+ Ruling 回写：实测落地为 ValueError——场景形状错口径；PolicyError 属 run_rl_policy 环境异常族，叶子不越权使用）。
    - 调用方：run_rl_policy
    - tested 策略：上游覆盖: run_rl_policy
    - 核验命令：上游覆盖: run_rl_policy

## 功能块 run_rff_pipeline ← R55 [P1]

（R55：RFF 指纹识别管道——自采+公开集子集、轻量模型训练、部署模拟、分组 CV 同口径。）

- **run_rff_pipeline** [L0|新增]
  - 职责：RFF 全管道：数据准备（自采 SigMF+公开集子集适配）→特征/轻量模型训练（蒸馏口径：参数量入报告；时延按元数据口径申报——endpoint 附 latency_note='simulated'，时延缺位申报非实测，B20+ Ruling 回写）→grouped_cv_evaluate 同口径评测→部署模拟（本地推理端点）；数据不足拒训。
  - 签名意图：输入: 数据集配置+训练超参 / 输出: 模型+评测报告+实测数字 / 错误: 数据不足→TrainError。
  - 调用方：CLI 入口；二期交付演示
  - tested 策略：自有单测（管道 smoke+无泄漏断言）
  - 核验命令：测试: rff_pipeline

<!-- ══ 域二十：展示层全能力演进（2026-10-13 fn-divide 演进轮追加；旧块不动） ══ -->

> 资产件清单注（2026-10-14，R75）：report_view_area/run_list_area/comparison_area/dataset_area/train_area/eval_area/infer_area/emc_area/panels_area/calibration_area/audit_area/sitl_area/rl_area/rff_area+build_realtime_charts=装配资产件（页区/图表 HTML 产出函数，调用方=serve_console 缺省装配与 mount_console_extensions 注册），B24–B30 各批申报在案（B25 资产件补注先例：细节件不单列功能块，归各 R 块实现）。

## 功能块 localize_console_assets ← R56

（R56：操控台依赖本地化与多页骨架——Vue3 生产版 vendor 入仓零 CDN、断网全可用；七区导航页骨架。改造点·快速通道：①`render_console_pages` [改造] index 运行页并入导航体系（加导航条+页标识，页面区块职责不变）；②`create_console_app` [改造] 增加一处 `mount_console_extensions` 接线（其余演进端点全部经该挂载点注册，旧函数不再逐个改）。）

- **localize_console_assets** [L0|新增]
  - 职责：操控台资产本地化与骨架产出：把 Vue3 生产版单文件落盘为仓内 vendor 资产并经 mount_console_extensions 注册的 /assets/vendor 路由托管；产出七区页面骨架（总览/运行/报告/数据/AI/仪表/台账），每页零外链（断言无 http(s) 外部资源引用，断网全可用）。
  - 签名意图：输入: 资产目标目录+页面配置 / 输出: vendor 文件+七页骨架资产字典 / 错误: vendor 源缺失→ConsoleAssetError（禁止静默回退 CDN）。
  - 调用方：serve_console（装配时产出）
  - tested 策略：自有单测（vendor 在位+零外链断言）
  - 核验命令：测试: console_offline
  - **render_console_navigation** [L1|新增]
    - 职责：七页骨架与导航条 HTML 生成：统一顶部导航（当前页高亮）+各页容器与区块挂载点（运行页复用既有 index 页区块），不含各功能区块内容（内容归 R57–R74 各自块）。
    - 签名意图：输入: 页名+区块挂载点清单 / 输出: 页面骨架 HTML / 错误: 未知页名→抛出。
    - 调用方：localize_console_assets
    - tested 策略：上游覆盖: localize_console_assets
    - 核验命令：上游覆盖: localize_console_assets
  - **mount_console_extensions** [L1|新增]
    - 职责：演进端点集中挂载点：把 R57–R74 各功能块的服务端点按序注册到 ASGI 应用（单点接线，旧函数 create_console_app 仅调用本函数一次）。
    - 签名意图：输入: FastAPI 应用+依赖注入 / 输出: 已注册扩展的应用 / 错误: 依赖缺失→AppError。
    - 调用方：create_console_app（R56 快速通道接线）
    - tested 策略：上游覆盖: localize_console_assets
    - 核验命令：上游覆盖: localize_console_assets

## 功能块 edit_scenario_ui ← R57

（R57：场景编辑器 UI——页面新建/编辑/删除场景，表单与 YAML 双模式，提交走既有场景 CRUD API，校验错误逐条回显。无旧函数改造：API 端点复用 POST/PUT/DELETE /api/scenarios。）

- **edit_scenario_ui** [L0|新增]
  - 职责：场景编辑器页面区块：表单模式（字段级控件+安全声明必选项）与 YAML 文本模式双切换；新建/编辑/删除三种操作分别接线既有场景 CRUD 端点；服务端校验失败（400 错误清单）逐条上屏指明条目，成功后刷新场景卡片。
  - 签名意图：输入: 场景目录现状（卡片数据）/ 输出: 编辑器区块资产（HTML/JS）/ 错误: 提交失败→错误清单回显（不吞错）。
  - 调用方：serve_console（运行页区块挂载）
  - tested 策略：自有单测（playwright：非法提交见逐条错误、合法提交卡片出现）
  - 核验命令：测试: scenario_editor_e2e

## 功能块 stream_realtime_console ← R58

（R58：实时三路曲线接通——push_realtime_kpi 三路推流接进操控台 /ws hub，Canvas 三图同屏，延迟统计入结果 JSON。改造点·快速通道：`serve_console` 缺省 runner [改造] 运行构造时把 hub 注入执行管线（挂实时流，runner 装载/合并语义不变）。）

- **stream_realtime_console** [L0|新增]
  - 职责：实时流接通：运行执行期间把 KPI/监测谱/注入事件三路帧经 push_realtime_kpi 推入操控台 /ws hub（替代现状空壳回声）；端到端延迟统计（measure_refresh_latency 口径）写入运行结果 JSON；推送积压降频并标注（沿用 R49 口径）。
  - 签名意图：输入: 运行上下文+WS hub / 输出: 广播帧流+延迟统计 / 错误: 无订阅者→丢帧计数不报错；hub 失联→降级离线落盘不中断运行。
  - 调用方：serve_console（runner 挂载，R58 快速通道）
  - tested 策略：自有单测（帧到达+延迟统计）
  - 核验命令：测试: realtime_streams_e2e
  - **render_triple_stream_charts** [L1|新增]
    - 职责：三路 Canvas 图区：KPI 曲线、频谱瀑布、事件时间线三图布局与 WS 帧消费渲染（断线横幅期间缓存重连后续画）。
    - 签名意图：输入: WS 帧流（三路类型标记）/ 输出: 图区渲染资产+消费统计 / 错误: 帧类型未知→跳过计数。
    - 调用方：stream_realtime_console
    - tested 策略：上游覆盖: stream_realtime_console
    - 核验命令：上游覆盖: stream_realtime_console

## 功能块 harden_emergency_stop ← R59

（R59：急停硬接线——/api/stop 从仅置 stop_flag 升级为先 trigger_emergency_stop（先停发射）再置标志。改造点·快速通道：`create_console_app` 停止路由 [改造] 委托本函数（路由形状不变）。）

- **harden_emergency_stop** [L0|新增]
  - 职责：急停硬化序列：收到急停请求→先调 trigger_emergency_stop（内部先 stop_transmit_safely 停发射并记录急停事件）→再置 stop_flag 终止编排→返回已执行反馈（页面按钮状态与广播帧）；停发射本身失败时仍保证标志置位并在结果中报错（安全顺序不可倒置）。
  - 签名意图：输入: 急停请求（来源标识）+运行上下文 / 输出: 急停结果（停发射状态/标志状态/事件引用）/ 错误: 停发射失败→结果标注失败原因，标志仍置位。
  - 调用方：create_console_app 停止路由（R59 快速通道）
  - tested 策略：自有单测（先停发射断言+失败仍置位）
  - 核验命令：测试: emergency_stop

## 功能块 serve_run_artifacts ← R60

（R60：报告站内可读——report.md 服务端渲染为 HTML、plots PNG、原始数据文件下载三端点+溯源结论回显。无旧函数改造：端点经 mount_console_extensions 注册。）

- **serve_run_artifacts** [L0|新增]
  - 职责：运行产物服务端点：GET /api/runs/{id}/report（report.md 经 render_report_html 渲染）、/api/runs/{id}/plots/{name}（PNG 曲线图）、/api/runs/{id}/files/{name}（kpi.csv/events.jsonl 等下载）；报告页回显 verify_report_traceability 的溯源校验结论。
  - 签名意图：输入: 运行 id+文件名 / 输出: HTML/PNG/文件流响应 / 错误: 运行或文件不存在→404；路径穿越（.. 等）→400 拒绝。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（三端点合约+渲染断言+穿越拒绝）
  - 核验命令：测试: report_view
  - **render_report_html** [L1|新增]
    - 职责：report.md→HTML 服务端渲染（markdown 库），产物零外链资源、图片引用改指本服务 plots 端点。
    - 签名意图：输入: report.md 路径+运行 id / 输出: 渲染 HTML / 错误: 文件损坏→渲染错误上抛由端点转 500 带指错。
    - 调用方：serve_run_artifacts
    - tested 策略：上游覆盖: serve_run_artifacts
    - 核验命令：上游覆盖: serve_run_artifacts

## 功能块 list_run_summaries ← R61

（R61：报告中心升级——运行列表从裸目录名升级为元数据行（读各 run 的 result.json），行可钻取进 R60 报告页。无旧函数改造。）

- **list_run_summaries** [L0|新增]
  - 职责：报告中心元数据行：扫描 report_root 下各运行目录，读取 result.json/场景副本提取元数据（时间/场景名/样式/后端/状态/失效电平/报告相对路径），输出列表页数据（新建在前）；result.json 缺失或损坏的行标注"无结果"不虚构、不剔除。
  - 签名意图：输入: report_root / 输出: 运行摘要行列表 / 错误: 单行提取失败→该行降级标注，列表不失败。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（正常行/缺 result 行/排序）
  - 核验命令：测试: report_center_e2e

## 功能块 view_failure_comparison ← R62

（R62：跨轮失效对比视图——compare_failure_boundaries 上页：选运行集→对比表+薄弱环节结论。无旧函数改造：编排函数复用。）

- **view_failure_comparison** [L0|新增]
  - 职责：跨轮对比页：接收运行 id 集→读取各轮失效电平数据→调 compare_failure_boundaries 出对比表与薄弱环节定位结论→表格化上屏；样本不足降级单样式并标注（沿用 R26 口径）。
  - 签名意图：输入: 运行 id 列表 / 输出: 对比表+结论段（页面资产/JSON）/ 错误: 运行无失效数据→标注"未失效"行；全缺→提示选其他运行。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（多轮→对比表断言）
  - 核验命令：测试: boundary_view

## 功能块 browse_dataset_library ← R63

（R63：录音库与数据集浏览——index_dataset list/query 上页：SigMF 真值对卡片+过滤+索引重建入口。无旧函数改造：索引函数复用。）

- **browse_dataset_library** [L0|新增]
  - 职责：录音库页：经 index_dataset 的 list/query 出 SigMF 真值对卡片（样式/功率/时长/批次/运行来源），按样式/日期过滤；索引未建时提示并提供 rebuild 触发（调 index_dataset 重建口径）。
  - 签名意图：输入: 过滤条件（样式/日期区间）/ 输出: 条目页数据+索引状态 / 错误: 索引缺失→状态提示+重建入口（不报错拦页）。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（建库→过滤→重建）
  - 核验命令：测试: dataset_view_e2e

## 功能块 launch_replay_run ← R64

（R64：replay 一键回放——从录音库选条目组装 replay 场景经操控台 runner 发起。改造点·快速通道：`run_demo._backend_params` [改造] 透传 sigmf_path/倍速等 replay 参数（当前仅透传 freq_hz，replay 后端实际不可用——通路补齐，登记项）。）

- **launch_replay_run** [L0|新增]
  - 职责：一键回放编排：从录音库选定条目→build_replay_scenario 组装场景→经操控台 /api/run 发起（复用缺省 runner 与运行态展示）；回放过程在实时曲线与报告中心可见。
  - 签名意图：输入: 录音条目标识（SigMF 路径/来源运行）/ 输出: 回放运行（run_id）/ 错误: 录音损坏或时间轴断裂→装载期报错上屏（退出码语义沿用 R44）。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（sim 侧端到端：录制→入库→回放 exit 0）
  - 核验命令：测试: replay_run
  - **build_replay_scenario** [L1|新增]
    - 职责：录音条目→replay 场景对象：backend='replay'+sigmf_path+倍速+沿用来源场景的频段/安全声明（声明缺失则拒——红线不因回放松动）。
    - 签名意图：输入: SigMF 条目元数据 / 输出: 规范化 replay 场景 / 错误: 声明缺失或文件不可读→ScenarioError 指明。
    - 调用方：launch_replay_run
    - tested 策略：上游覆盖: launch_replay_run
    - 核验命令：上游覆盖: launch_replay_run

## 功能块 launch_classifier_training ← R65

（R65：AI 训练任务页——train_classifier 网页触发（remote/local/dry_run）、后台任务+状态轮询、模型列表。无旧函数改造。）

- **launch_classifier_training** [L0|新增]
  - 职责：训练任务端点与页区：接收训练参数（where=remote/local、dry_run、数据筛选）→后台线程调 train_classifier→任务状态轮询（复用运行表模式）；列出 run_dir/models/ 下已有模型条目；样本不足拒训信息原样上屏。
  - 签名意图：输入: 训练参数 / 输出: 任务句柄+状态流+模型列表 / 错误: 拒训（TrainError）→状态置 failed 带原因；远程不可达→明确报错不静默本地降级（沿用 R30）。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（dry_run 端到端+拒训分支）
  - 核验命令：测试: ai_train_view

## 功能块 view_cv_evaluation ← R66

（R66：AI 评测可视化——grouped_cv_evaluate 网页触发+混淆矩阵/Macro-F1/泄漏警告结果页。无旧函数改造。）
〔改造点·快速通道（R93·演进轮④ 2026-10-15）：评测默认注入 make_predict_style_callbacks 对齐回调（模板路同源口径）+eval_protocol 口径标注上屏，可显式选内置 dummy 对照；既有取数/渲染契约不变——详见域二十三功能块〕

- **view_cv_evaluation** [L0|新增]
  - 职责：评测端点与结果页：接收数据筛选+模型→调 grouped_cv_evaluate→混淆矩阵表格化+Macro-F1+分组泄漏检测警告如实回显；分组信息缺失拒绝信息上屏（沿用 R31）。
  - 签名意图：输入: 数据集筛选+模型标识 / 输出: 评测结果页数据（矩阵/指标/警告）/ 错误: 分组缺失→EvalError 上屏。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（合成数据→矩阵字段断言）
  - 核验命令：测试: ai_eval_view

## 功能块 infer_style_entry ← R67

（R67：AI 主动推理入口——选历史运行/录音→predict_style→样式+置信度+真值对照。无旧函数改造。）

- **infer_style_entry** [L0|新增]
  - 职责：主动推理端点与页区：选定历史运行或录音条目→调 predict_style→样式标签+置信度上屏，并对照该样本的"标准答案"（SigMF 标注/场景副本）显示是否命中；模型缺失提示先训练，不阻塞。
  - 签名意图：输入: IQ 源选择（运行 id/录音条目）/ 输出: 识别结果行（标签/置信度/对照）/ 错误: 模型缺失→提示态（非报错）；样本过短→跳段计数沿用 R32。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（已知样式样本→正确标签）
  - 核验命令：测试: ai_infer_view

## 功能块 demo_emc_flows ← R68 [P1]

（R68：EMC 三流程演示页——传导/辐射/扫频网页可达+图谱+强制模拟口径声明。改造点·快速通道：`execute_scenario` [改造] emc 类型增加子类型分派（conduction/radiation/sweep，缺省 sweep 保持现状行为）。）

- **demo_emc_flows** [L0|新增]
  - 职责：EMC 演示端点与页区：三流程（传导/辐射/扫频）各自参数表单→经 execute_scenario 发起→图谱段与 make_disclaimer_block 口径声明上屏；频率域越界裁剪并标注（沿用 R33–R35）。
  - 签名意图：输入: EMC 流程类型+参数 / 输出: 演示运行+图谱+声明 / 错误: 参数越域→裁剪标注不拒；场景非法→校验错误上屏。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（三流程可达+声明字段）
  - 核验命令：测试: emc_view

## 功能块 demo_instrument_panels ← R69 [P1]

（R69：仪表模拟演示面板——五台远期仪表 sim 面板+VISA 槽位状态。无旧函数改造：open_sim_* 与 create_visa_driver 直接复用。）

- **demo_instrument_panels** [L0|新增]
  - 职责：仪表面板端点与页区：五台模拟仪表（1433D/RSA513A/混频 13GHz/EMI 接收机/程控衰减器）各自面板状态机（打开/读数演示/关闭，经 open_sim_* 工厂）+VISA 槽位注册状态显示；读数超模型域如实标注（沿用 R39–R43 口径）。
  - 签名意图：输入: 面板操作（仪表名+动作+参数）/ 输出: 仿真读数/状态 / 错误: 未打开先读→IllegalStateError；超域→读数带标注不拒。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（五仪表开关+读数合约）
  - 核验命令：测试: instruments_view

## 功能块 view_calibration_status ← R70 [P1]

（R70：标定演示与看板——增益标定/自漏标定/全链路补偿的只读状态+合成数据演示流程。无旧函数改造。）

- **view_calibration_status** [L0|新增]
  - 职责：标定看板端点与页区：三类标定表当前状态（经 load_calibration_table：在位/缺失/【待实测】占位如实显示）+合成数据演示流程一键走（build_gain_calibration 建表→非单调拒用等分支结果上屏）；纯演示与只读，不改真实标定表。
  - 签名意图：输入: 看板查询/演示触发 / 输出: 状态页数据+演示分支结果 / 错误: 演示失败→结果如实上屏。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（看板字段+合成演示分支）
  - 核验命令：测试: calibration_view

## 功能块 view_ledger_audit ← R71 [P1]

（R71：台账审计页——audit_ledger 上页：明细+锚点失效清单+注释率；只读，网页运行仍 ledger=False。无旧函数改造。）

- **view_ledger_audit** [L0|新增]
  - 职责：台账审计端点与页区：调 audit_ledger 出 done/total 明细、锚点失效清单、注释率→表格化上屏；只读——不提供任何写清单入口（网页运行 ledger=False 现状不变，演示现场防误写）。
  - 签名意图：输入: 审计触发（可选清单路径，缺省仓库根锚定）/ 输出: 审计结果页数据 / 错误: 清单路径不存在→AuditError 上屏。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（审计结果字段断言）
  - 核验命令：测试: ledger_audit_view

## 功能块 demo_sitl_bridge ← R72 [P1]

（R72：SITL 桥演示入口——bridge_to_sitl dry_run 演示模式上页（映射预览）；SITL 不在位跳过标注。无旧函数改造。B30 对抗①转 B31 随批（2026-10-14）：run_id 加 report_root realpath 围栏——解析后须落 realpath(report_root) 内（绝对/穿越→ValueError，端点转 400 field='run_id'，对齐 R60/R71 口径）。）

- **demo_sitl_bridge** [L0|新增]
  - 职责：SITL 演示端点与页区：选历史运行→提取 PER-功率台阶→bridge_to_sitl(dry_run=True) 出注入映射预览（台阶→丢包/时延表）上屏；SITL 不在位显示跳过标注不报错（沿用 R53）。
  - 签名意图：输入: 运行 id / 输出: 映射预览+桥接状态 / 错误: 运行无 KPI 数据→提示选其他运行。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（dry_run 映射断言+缺席分支）
  - 核验命令：测试: sitl_view

## 功能块 demo_rl_policy ← R73 [P1]

（R73：RL 策略演示入口——run_rl_policy sim 冒烟演示上页；不收敛回退如实显示。无旧函数改造。）

- **demo_rl_policy** [L0|新增]
  - 职责：RL 演示端点与页区：触发 run_rl_policy sim 小闭环一轮冒烟（短轮次参数固定）→策略动作序列与回报上屏；训练不收敛自动回退固定策略时如实标注回退原因（沿用 R54）。
  - 签名意图：输入: 演示触发（无自由参数或仅轮次）/ 输出: 演示结果（动作序列/回报/是否回退）/ 错误: 演示异常→失败原因上屏（不静默）。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（冒烟一轮+回退分支）
  - 核验命令：测试: rl_view

## 功能块 demo_rff_pipeline ← R74 [P1]

（R74：RFF 管道演示入口——run_rff_pipeline smoke 演示上页：阶段进度+产物。无旧函数改造。）

- **demo_rff_pipeline** [L0|新增]
  - 职责：RFF 演示端点与页区：触发 run_rff_pipeline smoke（小样本固定参数）→取数/谱特征/分组 CV/部署模拟各阶段进度与产物列表上屏；数据不足拒跑提示（沿用 R55）。
  - 签名意图：输入: 演示触发 / 输出: 阶段进度+产物清单 / 错误: 数据不足→拒跑提示上屏。
  - 调用方：mount_console_extensions
  - tested 策略：自有单测（阶段字段+拒跑分支）
  - 核验命令：测试: rff_view

## 功能块 audit_responsibility_alignment ← R75

（R75：责任文档对账与手动改动纳入——responsibility.md 回登记演进期契约变更、fn-review 2026-10-13 四条 Important 闭环、6a417de 后 5 个手动提交裁决=纳入。改造点·快速通道：旧块回登记（run_scenario 公共入口与 dict 第二通道入 R44 块、serve_console 双载荷契约与 _KNOWN_KEYS 耦合入 R47 块、白名单 63 键域入 R1 块、页面元素枚举更新 R48 块）由本技能在实现期执行并留变更说明；本函数承载对账结果的防回归校验。）

- **audit_responsibility_alignment** [L0|新增]
  - 职责：责任文档对账校验：断言 responsibility.md 已含演进期契约登记（run_scenario 入口/双载荷合并契约/场景白名单 63 键域描述/R48 页面元素枚举/域二十新块与 6 处快速通道变更说明），与代码现状锚点交叉（如 _KNOWN_KEYS 键数、__all__ 导出）；漏登即列清单——防"改了代码不回文档"的再次漂移。
  - 签名意图：输入: 责任文档路径+代码根 / 输出: 对账报告（已登记项/漏登清单）/ 错误: 文档或锚点文件缺失→对账失败上抛。
  - 调用方：维护与验收命令（pytest）
  - tested 策略：自有单测（构造漏登→检出；全登→通过）
  - 核验命令：测试: responsibility_alignment

## 功能块 prepare_demo_assets ← R76

（R76：手册总章——两档设备清单与连接（便携/全量各自全量清单，补充小件直接并入不单列）
（**改造点·快速通道（R90，门口确认项）**：DEMO_CHECKLIST 由两档 dict（"便携档"/"全量档"两键）**单列化**为单一清单列表（现有可用全集序）——演示输出与手册 v2 单一方案口径一致（两档词不再出现在一键物料报告）；测试形状断言同步。备选=不动代码、手册措辞解耦并注明报告键为平台内部数据——默认取单列化，门口可否决。）
（**改造点·快速通道（R94）**：DEMO_CHECKLIST 第 9 行"MMCX 转 SMA 转接线×2"按设备清单真值细分为两行——"MMCX公转SMA公×1（PPS/10M 外接备用）"+"MMCX公转SMA母×1（GPS 天线接 GPS 口用）"；18 项变 19 项，与手册 0.1 表同步；测试形状断言同步。）+ASCII 连接图与接线表+主机环境启动+演示前准备。**文档交付物**：docs/功能演示手册.md 总章由实现批撰写（规格=需求 R76）；本函数承载总章中**可执行**的演示前准备物料——预置场景、预跑历史（操控台报告中心/录音库/AI 页有数据可翻）、出发检查单。批序首位：R76 → R85/R86 → R77…R84。）

- **prepare_demo_assets** [L0|新增]
  - 职责：演示物料准备编排：seed_preset_scenarios 把内置演示场景模板集写入 scenarios/（清单与手册总章一一对应：冒烟零失效/失效演示/距离演变/带录音攒数据/EMC/编辑器练手等）→ prewarm_demo_runs 预跑若干轮 sim 运行落 runs/（走 run_demo 既有入口；含 record:true 轮次以产出带标注 SigMF 录音供 AI 页与录音库演示）→ 汇总物料报告与出发前检查单数据（两档设备勾选表+环境自检命令结果）。幂等：目标已存在不覆盖，显式 overwrite 才覆盖。
  - 签名意图：输入: scenario_dir / runs_root / 预跑轮次配置（overwrite=False）/ 输出: 物料报告（写入场景清单+预跑运行目录列表+检查单数据）/ 错误: 目录冲突未授权覆盖→拒绝并列冲突项。
  - 调用方：演示者命令（手册总章；entry 类）
  - tested 策略：自有单测（临时目录：预置齐+预跑退出码语义正确+幂等拒覆盖）
  - 核验命令：测试: demo_assets
  - **seed_preset_scenarios** [L1|新增]
    - 职责：把内置演示场景模板集（与手册总章清单一致）写为 scenarios/ 下 YAML 文件；文件已存在即计为冲突项不覆盖（内容异同不区分——保守侧）。〔措辞对齐·快速通道 2026-10-14：原文「已存在且内容不同」与实现（已存在即冲突）分歧，B32 对抗 M1；行为取更保守侧，实现为真值〕
    - 签名意图：输入: 目标目录（+overwrite）/ 输出: 写入文件清单+冲突清单 / 错误: 目录不可写→上抛。
    - 调用方：prepare_demo_assets
    - tested 策略：上游覆盖: prepare_demo_assets
    - 核验命令：上游覆盖: prepare_demo_assets
  - **prewarm_demo_runs** [L1|新增]
    - 职责：按配置预跑若干轮 sim 运行（场景取预置集，逐轮走 run_demo 既有入口）落 runs/；校验各轮退出码语义（--demo 口径 exit 1=测到失效属预期产出，如实登记不算失败）；单轮意外失败即中止并列已跑清单（不吞错）。
    - 签名意图：输入: 场景清单+runs_root+轮次配置 / 输出: 运行目录列表+各轮退出码 / 错误: 意外退出码→中止并报告。
    - 调用方：prepare_demo_assets
    - tested 策略：上游覆盖: prepare_demo_assets
    - 核验命令：上游覆盖: prepare_demo_assets

## 功能块 check_demo_manual ← R84（承载 R76–R84 结构自检）

（R84：手册附录+总装——现场应急速查表（症状→处置，覆盖 README FAQ 全部条目）+总目录+出发前检查单；**全手册结构自检**是本块可执行核心，R77–R83 各批验收命令即本函数按批登记的期望章节集执行（期望集随批增长）。）
（**改造点·快速通道（R90）**：断言族契约 v2——②四件套断言改**三件套**（功能说明/操作步骤/预期现象，"所需设备与连线"不再为章级必备小节）；③两档标注断言**删除**，新增**防回潮断言**（章内出现"便携档/全量档"字样即报）与**总章设备清单完整性断言**（总章含单一清单必需设备项与"大型仪器替代说明"节锚）；期望集契约不变（26 条全等/括注）。测试用例随契约同步（既有两档/四件套 fixture 改造+新断言族用例）。）

- **check_demo_manual** [L0|新增]
  - 职责：手册结构体检：解析 docs/功能演示手册.md——①断言期望功能条目集齐（期望集按已交付批登记，缺条目点名）；②每条目四件套小节齐（功能说明/两档所需设备及连线/操作步骤/预期现象）且两档（便携/全量）标注齐；③全文无"待定/TODO/占位"残留标记；④附录应急速查表覆盖 fn_docs/README.md「常见问题」全部条目（标题关键词映射，未覆盖点名）。汇总输出体检报告。
  - 签名意图：输入: 手册路径+README 路径+期望条目清单 / 输出: 体检报告（ok 布尔+缺失条目/缺件/占位/FAQ 未覆盖四清单+通过项计数）/ 错误: 手册或 README 文件缺失→上抛。
  - 调用方：验收命令（pytest；test+entry 类）
  - tested 策略：自有单测（构造缺件/占位/FAQ 缺覆盖手册→检出；完备手册→通过）
  - 核验命令：测试: demo_manual_check

## 功能块 esp32_wifi_firmware ← R85

（R85：ESP32 WiFi 链路固件工程——PlatformIO 工程 fn_work/firmware/esp32_wifi/（platformio 装进 .venv，不动全局）。**拓扑定桩=成对节点**：发送节点按固定节拍向接收节点发定长 UDP 载荷（payload 含递增 seq）；接收节点按 seq 缺口统计丢包 err、以重复 seq 计应用层重发 retries、累计期望包数 sent、周期读自身 WiFi RSSI，经 USB 串口吐 KPI 帧。**帧协议与 parse_esp32_frame 契约逐字对齐**：`ESP,<seq>,<sent>,<err>,<retries>,<rssi>[*<hex>]`，校验和=帧体 sum&0xFF 十六进制；计数口径在工程 README 声明，实测数字禁止预写。本期**编译级验证**（pio run+Python 帧参考实现往返）；烧录与射频联调随 R87。）

- **esp32_wifi_firmware** [L0|新增]（PlatformIO 工程交付物——C++；编排单元）
  - 职责：固件工程主体：节点角色配置（发送/接收二选一，构建参数区分）、WiFi 与串口初始化、主循环编排（发送角色→udp_stream_task；接收角色→kpi_report_task）；platformio.ini 与构建说明（两角色构建/烧录命令、波特率）随工程交付。
  - 签名意图：输入: 构建角色参数（NODE_ROLE=tx/rx）/ 输出: 可烧录固件映像（pio run 产物）/ 错误: 编译失败→构建非零退出。
  - 调用方：演示者烧录命令（手册链路健康测量条目；entry 类）
  - tested 策略：编译级（pio run）+上游覆盖: compose_esp32_frame 往返
  - 核验命令：测试: firmware_esp32
  - **encode_esp32_frame** [L1|新增]（C++）
    - 职责：KPI 帧编码：五指标→`ESP,<seq>,<sent>,<err>,<retries>,<rssi>` 文本行+可选校验和后缀（帧体 sum&0xFF 十六进制）+\n——与 parse_esp32_frame 严格口径互逆（整数字段非负十进制、rssi 浮点或 NA；rssi 语义域 [-1000,1000] dBm，域外/非有限→钳 NA 不吐数值帧——Python 参考实现同域拒绝 ValueError，两侧"域外不吐数值帧"契约一致）。〔措辞对齐·快速通道 2026-10-14：原文「值域非法→钳制并计数」之"计数"半未落地（计数参数类型层非负、数据路径不可达）且 B33 对抗 F1 实证大有限值截断破等价——改为语义域钳制口径，行为以实现为真值〕
    - 签名意图：输入: 五指标值（+校验和开关）/ 输出: 帧文本行 / 错误: 值域非法→固件侧钳制并计数（不吐非法帧）。
    - 调用方：kpi_report_task
    - tested 策略：上游覆盖: compose_esp32_frame（Python 同规格往返）
    - 核验命令：上游覆盖: firmware_esp32
  - **udp_stream_task** [L1|新增]（C++）
    - 职责：发送节点业务流：定长 UDP 载荷（含递增 seq）按固定节拍发往接收节点地址；发送失败与 WiFi 掉线计数并重连。
    - 签名意图：输入: 目标地址/节拍/载荷长 / 输出: 无线业务流 / 错误: WiFi 掉线→重连+计数（不中断主循环）。
    - 调用方：esp32_wifi_firmware（发送角色主循环）
    - tested 策略：编译级；真机联调随 R87
    - 核验命令：上游覆盖: firmware_esp32
  - **kpi_report_task** [L1|新增]（C++）
    - 职责：接收节点统计与上报：按 seq 缺口算 err、重复 seq 计 retries、累计 sent、周期读 RSSI（NA 化处理不可得值）；encode_esp32_frame 编码后吐串口。
    - 签名意图：输入: 收包回调流 / 输出: 串口 KPI 帧流 / 错误: 计数回绕→置标记位并继续（不断流）。
    - 调用方：esp32_wifi_firmware（接收角色主循环）
    - tested 策略：编译级；真机联调随 R87
    - 核验命令：上游覆盖: firmware_esp32
  - **compose_esp32_frame** [L1|新增]（Python——帧协议参考实现，落 drive_esp32_link 包）
    - 职责：Python 侧帧生成（与固件 encode_esp32_frame 同规格）：五指标→合法帧文本（含校验和后缀可选路径），供固件往返用例与解析器测试复用——固件与解析器协议漂移的单点防线。
    - 签名意图：输入: 五指标值（+checksum 开关）/ 输出: 帧文本 / 错误: 非法值域→ValueError。
    - 调用方：pytest 往返用例（test+entry 类）
    - tested 策略：自有单测（compose→parse 往返全字段一致；非法值拒）
    - 核验命令：测试: dut_esp32（往返用例族）

## 功能块 nrf24_link_firmware ← R86

（R86：NRF24 链路固件工程——PlatformIO 工程 fn_work/firmware/nrf24_link/。**拓扑定桩=一对 ESP32+RF24 节点**：ESB（自动应答）模式对发定长包；**发送节点为报告节点**——sent=已发累计、lost=PLOS_CNT、retries=ARC_CNT、seq 递增，rpd=报告节点发包间隙短暂进监听窗读 RPD 锁存位（0/1）。**帧协议与 parse_nrf24_frame 契约逐字对齐**：`NRF,<seq>,<sent>,<lost>,<retries>,<rpd>`（六字段严格非负整数）。编译级验证同 R85；烧录联调随 R87。）

- **nrf24_link_firmware** [L0|新增]（PlatformIO 工程交付物——C++；编排单元）
  - 职责：固件工程主体：SPI/RF24 初始化、ESB 通道参数（与手册演示频段一致）、主循环编排 esb_traffic_task+counter_report_task；platformio.ini 与构建说明随工程交付。
  - 签名意图：输入: 构建角色（发送报告节点/对端）/ 输出: 可烧录固件映像 / 错误: 编译失败→构建非零退出。
  - 调用方：演示者烧录命令（entry 类）
  - tested 策略：编译级（pio run）+上游覆盖: compose_nrf24_frame 往返
  - 核验命令：测试: firmware_nrf24
  - **encode_nrf24_frame** [L1|新增]（C++）
    - 职责：KPI 帧编码：五计数值→`NRF,<seq>,<sent>,<lost>,<retries>,<rpd>` 文本行+\n——与 parse_nrf24_frame 严格口径互逆（字段非负十进制整数、rpd∈{0,1}）。
    - 签名意图：输入: 五计数值 / 输出: 帧文本行 / 错误: rpd 域外值归一 {0,1}（整数域无其他非法路径；无独立事件计数器）。〔措辞对齐·快速通道 2026-10-15：原文「钳制并计数」之"计数"半未落地（B34 对抗 I3），行为以实现为真值〕
    - 调用方：counter_report_task
    - tested 策略：上游覆盖: compose_nrf24_frame（Python 同规格往返）
    - 核验命令：上游覆盖: firmware_nrf24
  - **esb_traffic_task** [L1|新增]（C++）
    - 职责：ESB 业务流：定长载荷（含递增 seq）按固定节拍经 RF24 自动应答模式发送；发送失败计数（ESB 无链路状态概念、无"掉线"态——发送失败即链路异常的可观测代理）。〔措辞对齐·快速通道 2026-10-15：原文「掉线计数」在无连接协议上不可实现（B34 对抗 M1），行为以实现为真值〕
    - 签名意图：输入: 通道参数/节拍/载荷长 / 输出: 无线业务流 / 错误: 发送失败→计数并继续。
    - 调用方：nrf24_link_firmware（发送角色主循环）
    - tested 策略：编译级；真机联调随 R87
    - 核验命令：上游覆盖: firmware_nrf24
  - **counter_report_task** [L1|新增]（C++）
    - 职责：计数与上报：周期读 NRF24 状态寄存器（PLOS_CNT/ARC_CNT）累计 lost/retries、维护 sent/seq、发包间隙短监听窗读 RPD；encode_nrf24_frame 编码后吐串口。
    - 签名意图：输入: 寄存器读数流 / 输出: 串口 KPI 帧流 / 错误: 计数饱和/回绕→按 README 口径声明续跑（PLOS 饱和于 15+每周期清零钳窗；tx_seq 静默回绕真机演示时长不可达——置标记位未实现，B34 对抗 I3 措辞对齐）。
    - 调用方：nrf24_link_firmware（发送角色主循环）
    - tested 策略：编译级；真机联调随 R87
    - 核验命令：上游覆盖: firmware_nrf24
  - **compose_nrf24_frame** [L1|新增]（Python——帧协议参考实现，落 drive_nrf24_link 包）
    - 职责：Python 侧帧生成（与固件 encode_nrf24_frame 同规格）：五计数值→合法帧文本，供固件往返用例与解析器测试复用——协议漂移单点防线。
    - 签名意图：输入: 五计数值（+checksum 开关可选路径同 R85 口径）/ 输出: 帧文本 / 错误: 非法值域（含 rpd∉{0,1}）→ValueError。
    - 调用方：pytest 往返用例（test+entry 类）
    - tested 策略：自有单测（compose→parse 往返全字段一致；非法值拒）
    - 核验命令：测试: dut_nrf24（往返用例族）

## 功能块 tap_tx_window_blocks ← R88

（R88：sim 录音窗覆盖发射窗——样式承载闭合。**发射窗唯一存在于 gb 协议路径**：`start_tx([iq])` 起发射→run_power_ladder 逐档（下发→power_step 事件→dwell→判据）→收尾停发射；distance/custom/emc 类型无 start_tx、无发射窗，监测后置语义不变。**交错缝=阶梯档间停留 dwell**：以可注入的 dwell_cb 取代 time.sleep，切片睡眠间逐 tick 有界拉 backend.read_samples，块经 shared/normalize_monitor_block 归一（sim 元组块=拉取时刻主机单调毫秒盖戳、B210 dict 块=保留后端 ts 单调序号域——交窗时间基础 sim 侧成立，真机口径决策随 R87〔措辞对齐·快速通道 2026-10-15：对抗 I-1，行为以实现为真值〕）入 ctx['tx_window_blocks'] 缓冲；采集阶段 record_run_streams 监测源**前置消费**该缓冲（预归一块 ts 不重盖，record=True 同步入录制 tee——SigMF 录音含发射窗 IQ），后随残余/底噪照旧（sim 停发射后残余环回块仍先于底噪产出，溯源不混）。sim 下发射窗内块=环回块（含样式调制、meta 无 synthetic 标注）——「录音含 ≥1 环回块+发射窗时间戳内 monitor.csv 有行」交窗硬判据由此落地。启用白名单=backend capabilities kind ∈ {sim, b210}（统一编排用户裁决：真机侧=采集窗提前打开，行为不劣化，实证随 R87）；replay 回放时间线自洽不启用（后置采集即其语义）。急停/异常：dwell_cb 分片停检置位→EmergencyStopRequested（run_demo 定义，延迟导入防环导），沿 ladder「先停发射再透传」既有路径——铁律不放松反收紧（dwell 内不可中断窗消除）。**改造点·快速通道（结构性变更留痕）**：①`run_power_ladder` [改造] 新增可选参 `dwell_cb: Callable[[float], None] | None = None`（缺省 None→time.sleep(dwell) 原语义不变；dwell_cb 异常沿既有先停发射再透传）；②`execute_gb42590_protocol` [改造] ③阶梯段 start_tx 成功后调 tap 装配并向 ladder 传 dwell_cb（②基线窗在装配前不受影响）；③`run_demo._execute_stage` [改造] execute 前写 ctx['stop']=stop（tap 分片停检凭据贯通；既有三阶段边界检查与 gb 基线窗 baseline_ctx['stop']=None 防线均不变）；④`record_run_streams` [改造] _tee_backend_stream 前置消费 ctx['tx_window_blocks']（块经 _process_monitor_block 同管道：monitor.csv/统计行/录制 tee 同源；前置块计数计入 max_monitor_blocks 总预算——防失控上限不放大）。）

- **tap_tx_window_blocks** [L0|新增]
  - 职责：发射窗监测采集装配器：能力探测（backend 在位+capabilities()['kind'] ∈ {sim, b210}+read_samples 可调用）→创建块缓冲列表挂 ctx['tx_window_blocks']，返回 {'dwell_cb': _make_tick_dwell_cb 产出, 'blocks': 缓冲引用}；不满足白名单（replay/无 backend/无 read_samples）→返回 None 且不写 ctx 键（调用方不接线，后置采集语义保持）。只装配不拉取（发射窗内拉取全部经 dwell_cb 承载）。
  - 签名意图：输入: 运行上下文 ctx（backend/stop 凭据可选；stop 取 ctx.get('stop')）/ 输出: 装配配件 dict {'dwell_cb','blocks'} 或 None / 错误: 装配期不捕获（能力探测只读不试拉）。
  - 调用方：execute_gb42590_protocol（③阶梯段，start_tx 成功后）
  - tested 策略：上游覆盖: run_demo（sim_delivery 族——R88 验收指定扩展点 tests/run_demo/test_sim_delivery_record_true.py：交窗判据/样式可分/急停停发射先行；单元粒度用例同文件追加）
  - 核验命令：上游覆盖: run_demo（-k sim_delivery）
  - **_make_tick_dwell_cb** [L1|新增]
    - 职责：dwell 分片停留回调工厂：闭包持有 backend/缓冲/停检凭据/切片参数；每次调用(dwell_s) 执行「dwell 切片（片长 ≤ min(dwell, 切片上限)，缺省数十毫秒量级定桩时定）逐片：停检→tick→sleep」；dwell_s=0 保底一次 tick（发射窗极短也须采到窗内容——交窗硬判据兜底）；停旗置位→抛 EmergencyStopRequested；read_samples 异常原样上抛（由 ladder 停发射后透传）。纯编排（睡眠/停检/拉取三步均已下探或定桩，无内联不相干转变）。
    - 签名意图：输入: dwell_s 秒（非负，域校验归 run_power_ladder 发射前拒绝）/ 输出: None / 错误: 停旗置位→EmergencyStopRequested；后端读异常原样上抛。
    - 调用方：tap_tx_window_blocks（产出）；run_power_ladder（dwell_cb 参数消费）
    - tested 策略：上游覆盖: run_demo（sim_delivery 族急停先行断言+dwell=0 保底 tick 断言）
    - 核验命令：上游覆盖: run_demo（-k sim_delivery）
    - **_pull_tick** [L2|新增]
      - 职责：单次有界拉取：backend.read_samples(每 tick 块数上限) 返回块列表逐块经 shared/normalize_monitor_block 归一（ts=拉取时刻——块时间戳落发射窗内的关键）append 入缓冲；空读静默返回（发射尚未泵出/源耗尽皆非错误）。
      - 签名意图：输入: backend+缓冲列表+每 tick 块数上限（正整数定桩时定）/ 输出: None（副作用=缓冲追加）/ 错误: read_samples 异常原样上抛。
      - 调用方：_make_tick_dwell_cb
      - tested 策略：上游覆盖: run_demo（sim_delivery 族交窗判据——SigMF 录音含无 synthetic 标注的环回块）
      - 核验命令：上游覆盖: run_demo（-k sim_delivery）

## 功能块 render_emc_flow_section ← R89

（R89：EMC 三流程报告节——传导/辐射映射与分节渲染。现状缺口：run_demo._report_payload 只映射 scenario_type=='emc' 且 inner 含 points 的扫频形状，传导（readings 列表+margin_db/passed+口径注记）与辐射（spectrum+cleanliness+补偿注记）无映射分支——数字只落 result.json；build_report._emc_md 单形状渲染且标题写死「EMC 传导摸底」（扫频数据也误挂传导标题）。闭合：**映射层**按结果形状三分支+段内 'flow' 标签（形状回推口径与 execute_scenario._streams_note 一致：readings 列表→conduction、spectrum dict→radiation、其余含 points→sweep）；**渲染层**按 flow 分节——传导=读数/裕量表+检波器+passed+口径注记、辐射=谱图表（有界行渲染，全谱溯源归 result.json）+洁净度+补偿注记、扫频=频点/读数(+spurious) 点表；标题随流程（EMC 传导摸底/EMC 辐射摸底/EMC 步进扫频）。**改造点·快速通道（结构性变更留痕）**：①`run_demo._report_payload` [改造] emc 段三形状映射分支+段内 'flow' 标签（readings←inner 原生、spectrum/cleanliness 直传、points→readings 适配口径保留在扫频分支内）；②`build_report` [改造] EMC 段入口由 _emc_md 切换至 render_emc_flow_section（分发职责并入，传导表体演化自原 _emc_md 正文；emc_is_simulated 判定口径与 B18 低#15 缺项段语义不变；_sanitize_cell/_quoted_text_lines 等私有文本助手同模块就近复用不跨模块上提）。）

- **render_emc_flow_section** [L0|新增]
  - 职责：EMC 报告节分发渲染：result 无 'emc' 键→None（不嵌段）；'emc' 非 dict→缺项段（B18 低#15 口径延续；标题「EMC 摸底（模拟）」不含具体流程——形状不可知，文案变化随 R89 措辞对齐·快速通道 2026-10-15 登记）；dict→按 'flow' 标签分派（缺省形状回推：readings 列表→conduction / spectrum dict→radiation / 其余→sweep）三子渲染器之一。纯分发（形状判定+委派，无内联渲染）。
  - 签名意图：输入: 报告结果对象 result+缺失清单 missing / 输出: EMC 段 markdown 文本或 None / 错误: 不抛（形状异常落缺项段如实标注）。
  - 调用方：build_report
  - tested 策略：上游覆盖: build_report（report_builder 三形状分支断言——R89 验收指定口径）
  - 核验命令：上游覆盖: build_report（-k report_builder）
  - **_emc_conduction_md** [L1|新增]
    - 职责：传导摸底段渲染：标题「EMC 传导摸底（模拟）」+模拟读数口径引言行；读数/裕量表（频点 Hz/读数 dBm/换算 dBµV/裕量 dB——margin None→「未判定（未提供限值线）」）；检波器行；passed 判定行（None→未判定；True→合规（演示口径，非认证）/False→不合规（演示口径，非认证））；compliance_note/limit_note/reading_note/conversion_note 注记行；warnings 逐条；disclaimer 声明；simulated=True 行。动态文本单元格消毒（换行折叠 ' / '、'|' 转义——B18 中#8/#9 口径沿用）。〔表体演化自原 _emc_md 正文——传导形状即其原生形状，行为等价迁移〕
    - 签名意图：输入: emc 段 dict（readings/detector/passed/notes/warnings/disclaimer）/ 输出: 段 markdown / 错误: 不抛（readings 空→缺项行「无读数——不虚构」）。
    - 调用方：render_emc_flow_section
    - tested 策略：上游覆盖: build_report（report_builder 传导形状断言：表行/裕量未判定分支/标题）
    - 核验命令：上游覆盖: build_report（-k report_builder）
  - **_emc_radiation_md** [L1|新增]
    - 职责：辐射摸底段渲染：标题「EMC 辐射摸底（模拟）」+模拟读数口径引言行；谱图表（频点 Hz/功率 dB——全谱 bin 有界渲染：行数上限+超限注明「全谱见 result.json」，不静默截断）；洁净度结论区（in_band_peaks/out_of_band_ratio_db/peak_threshold_db+criterion 判据文字）；补偿区（compensated 布尔+compensation_note+uncertainty_db+compensation_confidence 汇总（如有））；warnings 逐条；disclaimer 声明；simulated=True 行。消毒同传导。
    - 签名意图：输入: emc 段 dict（spectrum/cleanliness/compensated/补偿注记/warnings/disclaimer）/ 输出: 段 markdown / 错误: 不抛（spectrum 空/缺键→缺项行如实标注）。
    - 调用方：render_emc_flow_section
    - tested 策略：上游覆盖: build_report（report_builder 辐射形状断言：谱表行/洁净度结论/补偿注记行）
    - 核验命令：上游覆盖: build_report（-k report_builder）
  - **_emc_sweep_md** [L1|新增]
    - 职责：步进扫频段渲染：标题「EMC 步进扫频（模拟）」+模拟读数口径引言行；扫频点表（频点 Hz/读数 dBm+spurious 标记（如有））——points 形状（freq_hz/power_dbm/spurious?）原生渲染，不再借用传导的 dBµV/裕量列（修正既有「扫频误挂传导标题+空裕量列」瑕疵）；n_points 总数行；warnings 逐条；disclaimer 声明；simulated=True 行。消毒同传导。
    - 签名意图：输入: emc 段 dict（points/n_points/warnings/disclaimer）/ 输出: 段 markdown / 错误: 不抛（points 空→缺项行如实标注）。
    - 调用方：render_emc_flow_section
    - tested 策略：上游覆盖: build_report（report_builder 扫频形状断言：点表/标题/spurious 分支）
    - 核验命令：上游覆盖: build_report（-k report_builder）

## 功能块 手册结构修订 v2 ← R90（文档交付物）

（R88：docs/功能演示手册.md 结构性修订——**总章 v2**：①单一设备清单（现有可用设备全集一表：B210 套件/四类天线/衰减器/负载/线材/ESP32×2/NRF24×2/屏蔽盒/示波器/万用表/LattePanda/PIC18F4520/备件，补充小件直接并入；机器人套件其余件不入册）；②**大型仪器替代说明前置节**（导语后：清单即全集/B210+软件顶替大仪器对照表[信号源↔B210 CH1、频谱仪↔B210 CH2、EMI 接收机/13GHz 混频/程控衰减器↔模拟后端+插槽即插即换]/远期口径）；③**唯一连接方案**（一张总连接图+一张接线总表：B210 CH1→30dB 衰减→发射天线/负载、CH2 监测、GPS 可选、被测链路区标"WiFi/NRF24 二选一（换固件切换，同一时刻一种，不增设备）"、USB 口分配）；④环境启动与物料准备保留（0.5 检查单单列化、两档词清除、索引重建步骤保留）。**26 章**：删除各章"所需设备与连线"小节→三件套（功能说明/操作步骤/预期现象）；sim 表述按 R88④ 重述（第 13 章平台能力口径、其余章真机默认）。**附录**：应急表保留 sim 降级兜底行、方案 A 引用清除；总目录/检查单同步。**README（fn_docs）入口段已随 grill 同步**。无新代码单元；两处既有函数改造点见各自块。）

- **手册结构修订 v2** [L0|文档交付物]
  - 职责：按上述规格重写手册总章/26 章/附录为 v2 结构；配合 check_demo_manual 契约 v2 与 DEMO_CHECKLIST 单列化落地；全集复验（三件套 passed=26+零占位+FAQ 零遗漏+防回潮零命中）。
  - 签名意图：输入: 现行手册+R88 规格 / 输出: 手册 v2 全文 / 错误: N/A（文档）。
  - 调用方：文档批（B43 总章+契约 / B44 刷章）。
  - tested 策略：check_demo_manual 契约 v2 断言（smoke 全集）
  - 核验命令：测试: demo_manual_check（R88 验收继承）

<!-- ══ 域二十三：识别准确率协同改造（2026-10-15 fn-divide 演进轮④追加；旧块不动） ══ -->

## 功能块 predict_style（改造承载） ← R91+R92

（R91+R92：识别器门控感知两级分类+推理消费训练产出。**现状断点**：`_classify_dummy` 决策序规则一（门控脉冲：duty∈[0.05,0.5]+周期峰）被平台录音的阶梯驻留通断包络劫持——占空 0.225–0.415 入窗+驻留周期峰 → 恒 pulse@0.76，样式信息在 on 段谱形可辨但不被看（R88 后录音含真实通断结构所致）；且 `loaded['weights']` 全程不参与分类（仅进 model_version 哈希）——train_classifier local 产的 class_mean_spectra 模板无消费者。**改造后目标态**：①规则路（无 weights）门控感知两级分类——包络存在显著通断结构（连续性判据，实现定标）→提取 on 段连通集；段累计样本足够谱分析（≥K×nfft，K 实现定标）→段内谱（make_spectrogram 复用，frames=0 即不可谱分析）+段内特征+段内决策出样式标签；段过短→规则一 pulse 口径维持；两层门控（阶梯×注入 pulse）由「最长单段不足 3×nfft→全段规则一」兜底承载（拼接谱无脉间结构，段内再判在拼接口径下数学不可达——实现真值 2026-10-15 措辞对齐·快速通道）；连续录音→现行为不变。②模板路（weights 含 class_mean_spectra）——同一门控感知骨架上段内时间平均谱→spectral_template_match（shared，softmax over negative distances 业内口径）出标签+置信度。③features 披露扩门控键：有通断结构时追加 gated/on_ratio/on_segments（centroid_hz/bandwidth_3db 保留；tests/predict_style 键集合断言同步更新——管线顺手改登记）；模板路置信度附未校准标注（features/note 口径实现定标）。④防退化边界：合成短脉冲串仍 pulse、合成连续样式仍原类、模型缺 class_mean_spectra 键→回退规则路+note 标注。零能量退化/short_iq/status 行等既有口径全部不变。**改造点·快速通道（结构性变更留痕）**：`predict_style` [改造] docstring 输出口径同步（签名/批量行为不变）；`_predict_one` [改造] ⑤⑥ 分流编排（模板/规则随 weights）；`_classify_dummy` [改造] 门控感知编排（现内联特征计算段提出为 _signal_features、决策 if-elif 链提出为 _rule_decision——两处提出为纯函数供全段/段内复用）；新增叶 _extract_gate_segments/_template_classify；shared 新上提 spectral_template_match 见共享函数节。）

- **predict_style** [L0|改造]
  - 职责：识别推理入口（模型装载/批量分流）——签名与批量行为不变；docstring 输出口径同步改造后真值：features 含门控分析键（有通断结构时）、模板路（含 class_mean_spectra 模型）置信度未校准标注、规则路防退化口径。
  - 签名意图：输入: iq_source（单源三形态/批量）+model+nfft / 输出: 单源 dict/批量 list[dict]（label/confidence/model_version/features[扩键]/iq_source）/ 错误: 不抛口径不变（nfft 非法 ValueError 透传除外）。
  - 调用方：build_report；infer_style_entry；serve_console（在线识别）
  - tested 策略：自有单测（predict_style/infer_style 族——R91/R92 验收继承）
  - 核验命令：测试: predict_style or infer_style（R91 验收②；R92 全链由 tests/predict_style 真链用例 test_r92_real_chain_train_classifier_to_predict_style 承载——真 index_dataset rebuild→真 train_classifier(local)→模型文件→识别 6/6）
  - **_predict_one** [L1|改造]
    - 职责：单源推理编排：模型①②→IQ 取数③→谱图④→分类⑤⑥。⑤⑥ 改为分流：loaded 含 weights['class_mean_spectra'] → 模板路——门控感知（复用段提取）后段内时间平均谱向量 → _template_classify；weights 无该键（含裸 labels 模型）→ _classify_dummy 规则路；weights 有键但形状非法（非 label→向量 dict/维度不一致）→ 回退规则路+note 标注（不新增错误类型）。model_version 语义不变（kind-sha256(weights)）。
    - 签名意图：输入: 单源+loaded 模型 dict+nfft / 输出: 结果行 dict / 错误: 沿既有 status 行（no_model/unsupported_model/no_iq/bad_iq/short_iq）；边界：weights 为 dict 且顶层另有 class_mean_spectra 时显式 weights 优先（顶层模板不并入——_load_model 规整语义，双审 M-5 在册 2026-10-15）。
    - 调用方：predict_style
    - tested 策略：上游覆盖: predict_style
    - 核验命令：上游覆盖: predict_style
    - **_template_classify** [L2|新增]
      - 职责：模板路分类组装：待测谱向量（归一口径由本函数统一定义——全段或 on 段时间平均谱，与 class_mean_spectra 训练口径一致）→ 调 shared/spectral_template_match 出 (label, confidence)；未校准标注与模板路特征键组装（口径实现定标，R92 内容约束）。
      - 签名意图：输入: 谱向量 + weights['class_mean_spectra'] + labels / 输出: (label, confidence, features 追加项) / 错误: 形状非法→交由 _predict_one 回退（不在本层拒）。
      - 调用方：_predict_one
      - tested 策略：上游覆盖: predict_style（R92 端到端全链用例：攒数→local 训练→识别六样式全对）
      - 核验命令：上游覆盖: predict_style
    - **_classify_dummy** [L2|改造]
      - 职责：规则路分类编排（门控感知两级）：全段特征（_signal_features）→通断结构分流判据（显著 duty_off，实现定标）→①连续：全段决策（_rule_decision）；②门控：on 段提取（_extract_gate_segments）→段累计样本≥K×nfft→段内谱（make_spectrogram(iq_on)）+段内特征+段内决策（两层门控情形由最长单段不足→全段规则一兜底承载）→段过短→(pulse, 规则一置信度公式)；features 组装：centroid_hz/bandwidth_3db 恒有，有通断结构追加 gated/on_ratio/on_segments；零能量退化钳置信口径不变。
      - 签名意图：输入: iq + spec_res（全段谱结果）/ 输出: (label, confidence, features) / 错误: 不抛（退化口径沿 B14 低#4）。
      - 调用方：_predict_one
      - tested 策略：上游覆盖: predict_style（R91 sim_delivery 六样式识别器级用例+防退化用例）
      - 核验命令：上游覆盖: predict_style
      - **_signal_features** [L3|新增（自现体内提出·快速通道）]
        - 职责：特征计算纯函数（现 _classify_dummy 前半计算段提出）：IQ+谱→特征 dict——centroid/bw3db/occ20/ripple20/env_cv/duty_on/duty_gated/gate_periodic（含 _gate_autocorr_peak 调用）/peak_bins 轨迹 sweep_range/reversals。全段/段内两处同源复用（调用方含 _predict_one 模板路门控感知骨架——双审 M-4 补列 2026-10-15）。
        - 签名意图：输入: iq 数组 + spec 谱矩阵 / 输出: 特征 dict / 错误: 不抛（空/退化由数值口径自兜）。
        - 调用方：_classify_dummy
        - tested 策略：上游覆盖: predict_style
        - 核验命令：上游覆盖: predict_style
      - **_extract_gate_segments** [L3|新增]
        - 职责：二值门控序列→连通 on 段表 [(start, end_exclusive), ...]（纯转变；空输入→空表；段序确定）。
        - 签名意图：输入: gate bool 数组 / 输出: 段表 list[tuple[int, int]] / 错误: 不抛。
        - 调用方：_classify_dummy；_predict_one（模板路门控感知复用）
        - tested 策略：上游覆盖: predict_style
        - 核验命令：上游覆盖: predict_style
      - **_rule_decision** [L3|新增（自现体内提出·快速通道）]
        - 职责：六规则决策序纯函数（现 _classify_dummy 后半 if-elif 链提出，判据与置信度公式原样）：门控脉冲→扫频轨迹（chirp/sweep）→tone→partial_band→bandlimited_noise→composite 兜底。特征 dict 输入（全段或段内同构）——段内特征命中门控脉冲即两层门控判 pulse。
        - 签名意图：输入: 特征 dict / 输出: (label, confidence) / 错误: 不抛（兜底 composite）。
        - 调用方：_classify_dummy
        - tested 策略：上游覆盖: predict_style
        - 核验命令：上游覆盖: predict_style

## 功能块 grouped_cv_evaluate（改造承载） ← R93

（R93：评测口径对齐推理口径。**现状断点**：grouped_cv_evaluate 缺省内置 dummy（类均值最近邻/欧氏）与 predict_style 部署口径不同源——评测分不背书部署行为。**对齐口径的形状边界（划分期交叉验证如实声明）**：CV samples 契约={'label','features'=数值向量}（view_cv 以 make_spectrogram 时间平均谱向量喂入），规则路与门控感知需原始 IQ——**特征向量形状下不可 CV 复现**；故对齐=**模板路同源**：train_fn/predict_fn 与部署模板路共用同一实现（shared/spectral_template_match——"评测的=部署的"由函数级同源承载）；含门控感知的完整识别行为准确度由 R91/R92 的 sim 识别器级验收承载（pytest 六样式）。**目标态**：官方对齐回调工厂注入既有自定义回调参数面（成对 train_fn/predict_fn，无新参数缝）；评测报告增口径标注字段（缺省 intrinsic_dummy / 对齐 aligned_template——分组 CV/泄漏自检/0.85 如实记录全部不变）；view_cv_evaluation 默认注入对齐回调（可显式选内置 dummy 对照）、口径标注上屏。**改造点·快速通道**：`grouped_cv_evaluate` [改造] 口径标注字段；`view_cv_evaluation` [改造] 默认注入（见其块引言）；新增叶 make_predict_style_callbacks。）

- **grouped_cv_evaluate** [L0|改造]
  - 职责：评测协议（分组 CV+泄漏自检+Macro-F1/0.85 如实记录）不变；增评测口径标注：报告附 'eval_protocol' 字段——内置 dummy（缺省）→'intrinsic_dummy'，注入 make_predict_style_callbacks 对齐回调→'aligned_template'（标注与回调来源一致性由调用方保证，本函数不嗅探回调身份）。
  - 签名意图：输入: samples+k+train_fn/predict_fn（既有契约不变）/ 输出: 评测报告 dict（增 'eval_protocol' 键）/ 错误: 沿既有 ValueError 族不变。
  - 调用方：view_cv_evaluation（默认注入对齐回调）；run_rff_pipeline（既有内置 dummy 口径，本批不动）——〔B48 门处置修正 2026-10-16：原句沿 R31 旧块失准（train_classifier 只产模型不调评测、build_report 无引用），真实调用面以本行为真值〕
  - tested 策略：自有单测（grouped_cv 族——R93 验收继承：对齐口径用例矩阵字段+口径标注断言）
  - 核验命令：测试: grouped_cv（R93 验收）
  - **make_predict_style_callbacks** [L1|新增]
    - 职责：对齐回调工厂（纯适配，无状态）：返回成对 (train_fn, predict_fn)——train_fn：逐折训练集 samples→类均值模板（label→均值谱向量，与 train_classifier local 的 class_mean_spectra 同构口径）；predict_fn：样本 features→调 shared/spectral_template_match（与部署模板路同一实现）出 label。成对返回满足 grouped_cv_evaluate 既有自定义回调契约。
    - 签名意图：输入: 无（或模型 labels 序列作模板键域锚）/ 输出: (train_fn, predict_fn) 成对回调 / 错误: 不抛（形状错由 grouped_cv_evaluate 既有校验拒）。
    - 调用方：view_cv_evaluation（默认注入）；测试显式注入
    - tested 策略：上游覆盖: grouped_cv_evaluate（对齐口径用例）
    - 核验命令：上游覆盖: grouped_cv_evaluate

## 功能块 设备接口真值同步 ← R94（文档交付物）

（R94：据 docs/USRP_B210说明.pdf+设备清单.txt 更新——①**0.2 连接方式重写**：注入发=TRX1 口（SMA 直连 30dB 衰减器→双频天线A 或 SMA 负载闭合，无 MMCX 转接）；监测收=RX2 口（SMA 直连双频天线B）；MMCX 两线归位（公转母=GPS 天线接 GPS 口【MMCX】；公转公=PPS/10M 外接备用）；总图+接线表全用真实端口名（TRX1/RX1/RX2/TRX2 四 SMA+GPS/PPS/10M 三 MMCX）。②**0.3 加 FPGA 校验步**：新主机首次需替换 usrp_b210_fpga.bin 为 K7 优化版镜像（本演示机已替换——真机跑通在案）；GPSDO 插槽已移除不可接；板载 GPS 锁定时外接 PPS 不可用。③**0.1 清单行更新**：MMCX 两行细分+B210 行注接口布局；DEMO_CHECKLIST 同步（改造点）。④**残留清扫**：全文"CH1（MMCX）/CH2（MMCX）/MMCX 转 SMA→射频"旧接法零残留（含设备边界对照表、26 章、README 已同步句复核）。代码零改动——端口映射与 configure_b210_channels 白名单一致（tx=TX/RX 口、rx 缺省 RX2）。（勘误 2026-10-17：'RX2' 为 UHD 按信道相对天线名——监测链实际绑信道 0（StreamArgs/set_rx_* 未传信道号），其 'RX2'=丝印 RX1 口；监测天线改接 RX1（用户裁决，代码零改动），手册/user-guide/README 同步；真机监测实证随 R87。））

- **设备接口真值同步** [L0|文档交付物]
  - 职责：按上述规格修订手册四处+DEMO_CHECKLIST 行；验收=旧接法 grep -qE 零命中+契约 v2 八键绿+分高双审门。
  - 签名意图：输入: PDF+清单真值+R94 规格 / 输出: 手册/常量修订 / 错误: N/A（文档+常量）。
  - 调用方：文档批（单批轻量）。
  - tested 策略：check_demo_manual 契约 v2+prepare 形状断言
  - 核验命令：测试: demo_manual_check（R94 验收继承）

## 功能块 open_b210_backend（改造承载：get_tx_gain 地基） ← R96

（R96=演进轮⑤ 落序第一（地基）。旧块 open_b210_backend ← R4 不动，本块登记改造目标态：B210Backend 新增 get_tx_gain 方法+_METHOD_NAMES 注册表同步（open_b210_backend.py:641）。取舍定死：SimBackend 同款四方法**有意不补**——get_tx_gain 兼作"正增益映射能力"鸭子特征（getattr 探测），把 R95 新映射只开给 B210 形态、sim 旧路径逐字节不变（演进轮⑤范围外②的机制保障）；sim 功率本为名义模型（sim_events 绝对电平承载判据、物理增益不参与 KPI），未来统一另立 R。补齐后 set_channel_attenuation._dispatch 的 unknown_gain 分支对 B210 形态消失，applied/partial/gain_floor 语义激活。B210Backend 构造即持有已开设备、无"未开"态——不设未开态异常，读回失败照 _dispatch 契约原样透传。）

- **get_tx_gain** [L1|新增]（B210Backend 方法，经 _METHOD_NAMES 注册进后端注册表）
  - 职责：纯读回——返回 B210Backend 当前生效的 TX 增益（dB）；不修改状态、不下发指令。供 _dispatch_backend 地板判定与操控/诊断读数消费。
  - 签名意图：输入: 无 / 输出: float（当前生效 TX 增益 dB）/ 错误: 电台读回异常→原样透传（先读后发契约：读失败时未下发、无半截状态）。
  - 调用方：set_channel_attenuation
  - tested 策略：自有单测（mock UHD：set_tx_gain(60) 后 get_tx_gain()==60.0）
  - 核验命令：测试: pytest tests/open_b210_backend/ -k get_tx_gain（R96 验收继承）+注册表反射用例（方法名在 _METHOD_NAMES 在册）

## 功能块 set_channel_attenuation（改造承载：正增益映射+记账如实化） ← R95+R97

（R95=落序第二（映射）、R97=落序第三（语义）——两者共同改造本块下发路径与事件口径，旧块 set_channel_attenuation ← R12 不动、目标态在此登记。关联快速通道改造点三处：①validate_scenario_schema._KNOWN_KEYS 增**顶层键** tx_gain_db（B21 未知键全拒纪律——只改后端层则场景键到不了后端；验收=R95 验收③ schema 用例：顶层键通过、未知键仍拒 exit 2）；②run_demo._backend_params 白名单+tx_gain_db 透传与 B210 缺省基准注入（场景无该键且后端=B210 → 注入 resolve_base_tx_gain()，电台打开即带基准增益、不再 0dB 耳语——非阶梯发射路径（谱形/录音章）同此修复；场景显式键=专家直通覆盖，域校验归后端工厂 0–89.75 已有；sim/replay 不消费该键不受扰）；③build_report 阶梯节"未标定换算"脚注（R97 名义/物理双列的报告侧——沿用 make_disclaimer_block 统一口径块或内联脚注实现期定桩）。真机最小实证（R95 验收⑤）=A/B/C 三相位复测口径：顶档峰高出底噪 ≥15dB、档间递差可辨（首档差 10dB、其余 5dB）、事件 applied 无 unknown_gain、TX1 灯核对 0.2 桥接注现句、overflow 计数记录在案。）

- **_dispatch_backend** [L1|改造]（set_channel_attenuation 私有下发叶子——R12 旧职责"下发：鸭子两方法"段的目标态）
  - 职责：档位组合→后端下发的鸭子分发，四形态互斥择一（单一转变=下发）：①有 set_attenuation（程控衰减器后端）→set_attenuation(achieved_db) 全量实达值，applied=True、applied_via='set_attenuation'（语义不变，仪器/sim 仪表插槽不受扰）；②有 set_tx_gain+get_tx_gain（B210 形态，R96 后成立）→**正增益映射**：target=resolve_base_tx_gain()−achieved_db（基准−粗档预算−细档）；target<0 → 增益地板：下发 0、applied='partial'、applied_detail='gain_floor'、实达组合如实改写（实际衰减=基准、residual_db=target_db−基准）；target≥0 → 下发 target、applied=True、applied_via='tx_gain'——事件与返回增 **tx_gain_db**（实际下发增益=物理换算值，与名义档位 dBm 双列）与 **coarse_semantics='gain_budget'** 标注（粗档=增益预算记账分量而非执行器动作——外置 30dB 无源衰减器恒串=固定安全余量不进档位语义）；③仅有 set_tx_gain 无 get_tx_gain（SimBackend）→**旧路径逐字节保留**：set_tx_gain(−fine_step_db)、applied='unknown_gain'（有意保留=名义模型口径非缺陷，演进轮⑤登记防误判）；④backend 缺或两方法皆缺→applied=False、reason='no_backend'。后端方法异常不捕获原样透传（异常路径先停发射由调用方承载）。6 档口径：demo/真机轮档位 −25…0dBm→衰减请求 25…0→实达 30/20/15/10/5/0（step0 粗档 30 超射 residual=−5）→增益 30/40/45/50/55/60（首档差 10dB、其余 5dB 递差，顶档=C 相位实测锚）。
  - 签名意图：输入: backend 实例+档位组合 dict（coarse/coarse_db/fine_step_db/fine_actual_db/achieved_db/residual_db）+target_db / 输出: (实达组合, applied, applied_via, applied_detail, reason)——B210 形态实达组合增 tx_gain_db+coarse_semantics / 错误: 后端方法异常透传；resolve_base_tx_gain 越界 ValueError 透传。
  - 调用方：set_channel_attenuation
  - tested 策略：自有单测（b210_gain_mapping+attenuation_truthful 两族；sim 旧路径逐字节反向断言）
  - 核验命令：测试: pytest -k "b210_gain_mapping or attenuation_truthful"（R95/R97 验收继承）

## 功能块 tap_tx_window_blocks（改造承载：B210 并发采集+交窗时间戳） ← R98

（R98：真机监测并发采集。目标态：装配期对 `capabilities().kind=='b210'` 启动采集线程，循环 `read_samples(1)`→`shared/normalize_monitor_block` 归一→追加缓冲；dwell_cb 不再拉数据，只做切片睡眠+停检（阶梯驻留恢复标称节奏）；装配返回增 `close`：ladder 结束/异常/急停路径在**先停发射之后**置停止旗并 join（≤1s，超时如实注记）；线程内异常暂存、close 时主线程重抛；缓冲到 `max_monitor_blocks` 即停拉并注记 `capture_capped`。sim 保持同步路径零改动。时间戳由 shared 改造承载（B210 dict 门控盖主机毫秒戳）。）

- **tap_tx_window_blocks** [L0|改造]
  - 职责：发射窗监测采集装配器：B210 形态启动并持有采集线程，dwell_cb 仅承载切片睡眠/停检；返回 `{dwell_cb, blocks, close}`；sim 形态沿用同步拉取装配。
  - 签名意图：输入: ctx（backend/stop）/ 输出: dict|None（含 dwell_cb/blocks/close）/ 错误: 装配期不捕获；线程错误经 close 重抛。
  - 调用方：execute_gb42590_protocol
  - tested 策略：上游覆盖: tap_tx_window_blocks（R98 验收①）
  - 核验命令：测试: pytest -k "tap_tx_window or record_run_streams"（R98 验收继承）
  - **_start_b210_capture_thread** [L1|新增]
    - 职责：采集线程主体：循环 `backend.read_samples(1)`→归一→append；停旗/到顶退出；异常暂存；到顶写 `capture_capped` 注记。
    - 签名意图：输入: backend+缓冲+stop+上限 / 输出: 线程句柄/错误槽 / 错误: 读异常存入错误槽由 close 重抛。
    - 调用方：tap_tx_window_blocks
    - tested 策略：上游覆盖: tap_tx_window_blocks
    - 核验命令：上游覆盖: tap_tx_window_blocks
  - **_stop_capture_thread** [L1|新增]
    - 职责：置停止旗→join（≤1s）→超时注记→若错误槽非空则重抛；幂等。
    - 签名意图：输入: 线程句柄/错误槽 / 输出: 无 / 错误: 线程异常重抛；join 超时不抛只注记。
    - 调用方：tap_tx_window_blocks.close（execute_gb42590_protocol 在停发射后调用）
    - tested 策略：上游覆盖: tap_tx_window_blocks
    - 核验命令：上游覆盖: tap_tx_window_blocks
  - **_make_tick_dwell_cb** [L1|改造]
    - 职责：B210 形态不再在 dwell 内拉数据（`pull_blocks=False`），只切片睡眠+停检；sim 形态保持原有逐 tick 拉取行为逐字节不变。
    - 签名意图：输入: backend/blocks/stop/slice/max_blocks/pull_blocks / 输出: dwell_cb / 错误: 参数域 ValueError；停旗 EmergencyStopRequested。
    - 调用方：tap_tx_window_blocks
    - tested 策略：上游覆盖: tap_tx_window_blocks
    - 核验命令：上游覆盖: tap_tx_window_blocks

实施注记（2026-10-20，B61）：①close 接线=`execute_gb42590_protocol` 的 `run_power_ladder` try/finally——ladder 正常返回/异常透传/急停均在其内部 `stop_transmit_safely` 之后进入 finally 调 `tap_kit['close']()`；join 后主线程才继续（record_run_streams 采集泵）——RX 流句柄交接顺序成立；join 超时 fail-closed 抛错中止（禁止双读者），tap 装配返回到 ladder try 间的异常同样先停发射+close（门禁 I2）。②`_start_b210_capture_thread` 返回 handle dict（thread/stop_event/stop/error/error_traceback/capped/notes/closed/join_ms/join_timeout/log）；线程 name=`b210-tx-window-capture`、daemon；外部停旗（stop['flag']）与 close 的 stop_event 均退出循环；非 list 返回按空读静默。③`_stop_capture_thread` 置 closed 后置 stop_event→join(timeout_s=1.0)→记录 join_ms；超时注记 `join_timeout`（handle.notes + ctx['log']）后 **raise RuntimeError fail-closed**（不静默放行双读者）；错误槽非空原对象重抛；重复 close 直接返回（幂等）。④注记经 `ctx['log']` 落 run.log（join_ms/join_started_monotonic_ms/monotonic_ms/capped），无 log 回调回退模块 logging。⑤真机实测（2026-10-20，serial 31B92DD）：两轮 demo_smoke（第 1 章命令②）窗内各 46 块/47,104 bin 行、档间隔 505–507ms（dwell 500ms，最大 1.014×）；close join 41.4/40.6ms；急停轮 join 0.012ms、join 起点晚于 protocol_stop 事件戳 0.384ms（11.8ms 为未落盘临时实验读数，不作产物证据；≤1s）。全量 4155 passed/1 skipped（基线 4149/1）。

## 功能块 run_power_ladder（测试面：power_step 键集钉住） ← R99

（R99：无代码行为改动；在既有测试中按后端形态钉住 power_step 键集：B210 正常 17/地板 18/cal_unused 18、attenuator 15、sim 15、无 backend 15；并补 sim 侧反断言。核验继承 R99 验收。）

- **run_power_ladder** [L0|改造]
  - 职责：保持既有逐档下发/事件/判据编排不变；本需求只新增测试面键集断言，不改事件字段。
  - 签名意图：输入: 既有阶梯参数 / 输出: 既有 executed 结构 / 错误: 沿既有。
  - 调用方：execute_gb42590_protocol
  - tested 策略：自有单测（键集相等+变异自证）
  - 核验命令：测试: pytest -k "power_step or attenuation_truthful"（R99 验收继承）

## 功能块 run_leakage_calibration ← R100

（R100：自漏标定入口（函数+一条 CLI）：B210 目标频段发射连续音，采 TX 关/开两相位 RX 谱，逐频点算 ΔdB 为 coupling_db，经 calibrate_leakage session 口径写 `fn_work/calibrations/leakage.json`；不足 3 点沿 insufficient 语义；入口不自动运行、不写其它表。）

- **run_leakage_calibration** [L0|新增]
  - 职责：自漏标定编排：打开后端→两相位采集→逐频点耦合→调用 calibrate_leakage 写表；返回表路径/点数/status。
  - 签名意图：输入: target_band/out_path/后端参数 / 输出: {table_path, points, status} / 错误: 后端不可用→BackendError；点数不足→insufficient 标注不伪造。
  - 调用方：CLI 入口（用户现场触发）
  - tested 策略：上游覆盖: calibrate_leakage + 本函数集成用例
  - 核验命令：测试: pytest -k "calibrate_leakage or leakage_calibration"（R100 验收继承）
  - **_capture_leakage_phase** [L1|新增]
    - 职责：单相位采集：TX 关/开下读取 RX 谱块并求逐频点功率；纯采集+统计，不下发标定逻辑。
    - 签名意图：输入: backend+相位+dwell / 输出: [{freq_mhz, power_db}] / 错误: 读异常透传。
    - 调用方：run_leakage_calibration
    - tested 策略：上游覆盖: run_leakage_calibration
    - 核验命令：上游覆盖: run_leakage_calibration
  - **_compute_coupling_db** [L1|新增]
    - 职责：两相位逐频点差 ΔdB→coupling_db；频点对齐/缺失处理明确。
    - 签名意图：输入: 两相位谱 / 输出: [{freq_mhz,coupling_db}] 升序 / 错误: 频点不齐→ValueError。
    - 调用方：run_leakage_calibration
    - tested 策略：自有单测（差分/排序/频点不齐拒）
    - 核验命令：测试: pytest -k "leakage_calibration"（R100 验收继承）
  - **_write_leakage_table** [L1|新增]
    - 职责：按 calibrate_leakage session 格式落盘 leakage.json（kind/status/points/freq_unit/coupling_unit/table）。
    - 签名意图：输入: coupling 列表+out_path / 输出: 表路径 / 错误: IO 失败透传。
    - 调用方：run_leakage_calibration
    - tested 策略：上游覆盖: run_leakage_calibration
    - 核验命令：上游覆盖: run_leakage_calibration

## 功能块 view_calibration_status（改造承载） ← R101

（R101：标定口径如实化——①手册第 26 章"三件演示"改为仅 gain 三分支；②user-guide"自动转实值"改为"手工建表后读取"；③空 `{}` gain 文件显示 ok（placeholder=False）与 builder/loader 路径错位的边界如实登记并补测试。行为不改，只补状态语义与文档。）

- **view_calibration_status** [L0|改造]
  - 职责：读取四表状态并返回如实描述；对空表/缺目录/路径错位给出与 loader 一致的 status 与 note；演示仍只覆盖 gain 三分支并在返回中标注覆盖范围。
  - 签名意图：输入: section/demo 参数 / 输出: 状态 dict（含 present/entry_count/note/coverage）/ 错误: demo 失败如实上屏。
  - 调用方：/api/calibration（mount_console_extensions）
  - tested 策略：自有单测（空表/缺目录/路径错位/demo 覆盖标注）
  - 核验命令：测试: pytest -k "view_calibration_status"（R101 验收继承）
  - **_describe_empty_gain_status** [L1|新增]
    - 职责：区分"文件不存在（待实测）"与"文件存在但 entries 为空（ok/0 条）"，返回与 loader 同口径的 note。
    - 签名意图：输入: 表读取结果 / 输出: {status,note,entry_count} / 错误: 不抛。
    - 调用方：view_calibration_status
    - tested 策略：上游覆盖: view_calibration_status
    - 核验命令：上游覆盖: view_calibration_status

## 功能块 train_classifier + index_dataset（测试面） ← R102

（R102：无代码行为改动。①零匹配断言钉住报错原文"样本不足拒训：查询匹配 0 条"；②DEFAULT_INDEX_PATH/DEFAULT_RUNS_ROOT 从仓库根与 fn_work 两 cwd 的解析语义用例；③responsibility 取数措辞对齐。核验继承 R102 验收。）

- **train_classifier** [L0|改造]
  - 职责：保持既有训练入口行为不变；本需求只补测试断言（报错原文/缺省路径语义）。
  - 签名意图：输入: 既有 query/hyperparams/where / 输出: 既有结果 dict / 错误: 沿既有 TrainError。
  - 调用方：run_demo / AI 端点
  - tested 策略：自有单测（零匹配原文+缺省路径双 cwd）
  - 核验命令：测试: pytest tests/train_classifier tests/index_dataset（R102 验收继承）
- **index_dataset** [L1|测试面]
  - 职责：保持既有索引读写行为不变；新增缺省路径语义用例（仓库根/ fn_work 两 cwd 的解析结果）。
  - 签名意图：输入: 既有 action/query/路径 / 输出: 既有结果 / 错误: 沿既有。
  - 调用方：train_classifier / RFF / 数据页
  - tested 策略：自有单测（DEFAULT_* 语义）
  - 核验命令：测试: pytest tests/index_dataset（R102 验收继承）

## 功能块 read_scenario + guard_scenario_update + edit_scenario_ui（改造承载） ← R103

（R103：场景编辑器读取原场景+双防线。①`GET /api/scenarios/{name}` 返回原始 YAML；②选中目标即载入原文并切 YAML；表单模式仅新建，未载入原文时表单保存拒绝；③`PUT` 守卫比较 `bands` 数量与键集，丢失频段/表单不表达键→400 并列出，`allow_drop=true` 才放行；④未知字段原样保留。C1 的两条路径：前端禁写 + 服务端兜底。）

- **read_scenario** [L0|新增]
  - 职责：读取单个场景原始 YAML 文本并返回（`.yaml`/`.yml` 与列表口径一致）；不存在/损坏如实报错。
  - 签名意图：输入: 场景名 / 输出: {name, content} / 错误: 不存在→404；读取失败→500 含原因。
  - 调用方：/api/scenarios/{name} 路由
  - tested 策略：自有单测（TestClient 原文/404/双后缀）
  - 核验命令：测试: pytest -k "scenario_editor or scenario_api"（R103 验收继承）
- **guard_scenario_update** [L0|新增]
  - 职责：保存前比较新旧场景：`bands` 数量减少或表单不表达键丢失→400 列出丢失键；`allow_drop=true` 放行；新旧解析失败如实报错。
  - 签名意图：输入: 旧文本+新文本+allow_drop / 输出: 通过或错误详情 / 错误: 解析失败/丢键→ValueError 携带键清单。
  - 调用方：PUT /api/scenarios/{name}
  - tested 策略：自有单测（丢带/丢键/allow_drop/未知字段保留）
  - 核验命令：测试: pytest -k "scenario_editor or scenario_api"（R103 验收继承）
- **edit_scenario_ui** [L0|改造]
  - 职责：编辑器前端：目标选中触发原文加载并切 YAML；表单仅新建；保存错误逐条上屏；不静默覆盖。
  - 签名意图：输入: 卡片/场景目录 / 输出: 编辑器 HTML+JS / 错误: N/A（前端行为）。
  - 调用方：serve_console（index 页注入）
  - tested 策略：Playwright（多频段目标表单保存被阻；单频段编辑保留字段）
  - 核验命令：测试: pytest -k "scenario_editor_e2e"（R103 验收继承）
  - **_load_scenario_into_editor** [L1|新增]
    - 职责：按选中名 fetch 原文→填 textarea→切 YAML 模式→清空错误；失败上屏。
    - 签名意图：输入: 场景名 / 输出: 更新 DOM / 错误: 网络/404 上屏。
    - 调用方：edit_scenario_ui（target change）
    - tested 策略：上游覆盖: edit_scenario_ui
    - 核验命令：上游覆盖: edit_scenario_ui

实施注记（2026-10-20，B58）：
- GET `/api/scenarios/{name}` 选型 JSON `{'name','content'}`（与既有 CRUD/前端
  errorLinesFromBody 同口径，前端最简消费）；content 按 UTF-8 + newline='' 读取，
  原文逐字（CRLF/注释不翻译不重排）。`.yaml` 优先、`.yml` 次之（双后缀并存时
  列表侧会各出一卡——存量歧义，读取侧取 .yaml 确定性消解）；缺失→404、非
  UTF-8/不可读→500 含原因、name 非法→400。
- PUT 从磁盘读旧文后调 guard_scenario_update：丢带/丢键→400 field='content'，
  error 含「丢失频段 N 个: [...]」「丢失顶层键 N 个: [...]」；`allow_drop` 只认
  显式真值（query `true/1/yes/on` 或 body 布尔 true，任一路显式 true 即放行；
  false/缺省/非法字面量不放行，body 非布尔 400 field='allow_drop'）。
- 守卫输出 `{'ok','dropped_bands','dropped_keys'}`：频段按结构等价多重集比较
  （int/float 同带、重排不误报；同数量换带也算丢带）；`bands` 键不重复计入
  dropped_keys（丢失全部频段由 dropped_bands 报告）；旧文缺 bands→按零带处理
  （保留坏场景修复路径）；旧文解析失败/顶层非映射/bands 形状错→ValueError 点名
  侧别，路由转 400（不静默放行）。
- 语义变更（R103 边界）：PUT 旧文缺失→404，不再 upsert（新建仍走 POST）；
  `.yml` 场景 PUT 原文件覆写（不回写成第二份 .yaml）；DELETE 同步解析双后缀
  （小随修，避免 .yml 可读可改却不可删）。
- 并发写边界：_write_scenario 仍为普通 open('w') 直写、无锁——守卫读旧文与写盘
  之间存在 TOCTOU 窗，并发 PUT 为「最后完成写入者生效」（顺序两次 PUT 用例钉住
  last-wins）；本批不加锁（不扩批），如实登记。
- 前端：目标 change→_load_scenario_into_editor 拉原文填 textarea+切 YAML+
  记 loadedTarget；载入失败/加载中清 loadedTarget，表单保存以「已选目标且
  loadedTarget 不符」阻止并上屏；无目标（新建）表单路径不变；表单不认识的
  字段经原文载入+YAML 保存保留，绕回表单覆盖则由服务端 400 列键兜底。

## 功能块 build_overview_area + get_status_backend + get_status_clock ← R104

（R104：总览页四块真实数据。新增两个状态端点与 overview 区块注入；时钟标明"最近运行/实时"口径；探测不打开/占用设备。）

- **build_overview_area** [L0|新增]
  - 职责：生成总览页四块（后端/时钟/清单完成度/近期运行）的原生 fetch 区块 HTML+JS；空态与 unavailable 如实。
  - 签名意图：输入: 无 / 输出: HTML 片段 / 错误: 不抛（数据缺失由前端如实显示）。
  - 调用方：serve_console（overview 注入）
  - tested 策略：Playwright（四块非空/数字一致/无设备 unavailable）
  - 核验命令：测试: pytest -k "console_pages_e2e or overview"（R104 验收继承）
  - **_render_backend_block / _render_clock_block / _render_ledger_block / _render_recent_runs_block** [L1|新增]
    - 职责：各自渲染一块并拉对应端点；单块失败只在本块显示错误，不影响其余块。
    - 签名意图：输入: 无 / 输出: 区块 HTML+JS / 错误: 不抛。
    - 调用方：build_overview_area
    - tested 策略：上游覆盖: build_overview_area
    - 核验命令：上游覆盖: build_overview_area
- **get_status_backend** [L0|新增]
  - 职责：只读探测后端在位状态（复用 autodetect_backend），不打开/占用设备；返回 kind/available/note。
  - 签名意图：输入: 无 / 输出: {available, kind, note} / 错误: 探测失败→available=false 含原因。
  - 调用方：/api/status/backend
  - tested 策略：自有单测（在位/不在位/探测异常）
  - 核验命令：测试: pytest -k "status_backend"（R104 验收继承）
- **get_status_clock** [L0|新增]
  - 职责：返回时钟参考状态（resolve_clock_reference 结果）；无设备/未记录→unavailable；标明来源（最近运行/实时）。
  - 签名意图：输入: 无 / 输出: {clock_ref, source, available, note} / 错误: 解析失败→unavailable 含原因。
  - 调用方：/api/status/clock
  - tested 策略：自有单测（有值/无值/异常）
  - 核验命令：测试: pytest -k "status_clock"（R104 验收继承）

## 功能块 render_failure_section（失效节单一渲染） ← R105

（R105-B″：build_report 生成失效节与 verify 从 events 重生成期望节共用同一渲染实现；只做渲染，不做校验、不读文件。B′ 的清单/结构解析/聚合重算三件套已删除。）

- **failure_section_body** [L0|新增]
  - 职责：failure_level 条目 → 失效节正文行（表头/分隔/数据行/空行/结论行）；空条目→固定「无失效数据」注。
  - 签名意图：输入: entries list[dict] / 输出: list[str] / 错误: 非 list 或元素非 dict→ValueError（形状先拒）。
  - 调用方：build_report, verify_report_traceability
  - tested 策略：上游覆盖: build_report + verify_report_traceability（多/单/全 unknown/空；两侧逐字一致）
  - 核验命令：测试: pytest -k "report_traceability or build_report"（R105 验收继承）
  - **sanitize_cell / FAILURE_SECTION_TITLE / NO_FAILURE_NOTE** [L1|新增]
    - 职责：单元格消毒（换行折叠 ' / '、竖线转义）与节标题/无失效固定注常量（报告与验证器共用锚）。
    - 签名意图：输入: 文本 / 输出: 消毒文本或常量 / 错误: 不抛。
    - 调用方：build_report, verify_report_traceability
    - tested 策略：上游覆盖: build_report / verify_report_traceability
    - 核验命令：上游覆盖: build_report

## 功能块 verify_report_traceability（改造承载：整节重生成比对） ← R105

（R105-B″：从 events.jsonl 的 failure_level 事件重建条目（去 type 键），用 shared render_failure_section 生成期望节正文，与报告 `## 失效电平对比` 节逐行逐字比对（仅容忍行尾空白）——不解析报告数值、不依赖清单。节锚只认顶层唯一定义形标题（忽略 fenced/缩进代码块、HTML 注释、script/style/pre/textarea/template/details/div 等 HTML 容器——持续到闭合标签或 EOF、空行不结束；fence 闭合须同字符且长度≥开启、闭合行只空白；标题先 HTML 实体+去标签+去 Markdown 记号+NFKC+去 Cf/Mn/Me），失效节外的失效表表头（含 plain 表/拆行 2–3 行标记/简繁日同形）/结论行同样判红；行边界只按 `\n` 切。不一致/缺节/重复节/伪装标题→mismatches 点名；events 文件缺失/不可读（含有表/无失效注）→unverifiable；电平/频点 NaN/±inf、median 溢出、非有限读数文本、条目形状不可渲染→unverifiable；占位报告→unverifiable。EMC 段不再整段豁免（按数据文件回查）。普通回查按可见文本归一（HTML 实体/标签、Markdown 记号、列表符号、NFKC/去 Cf/Mn/Me/不可见填充、多组千分位、减号同形），以数值严格相等+原文等值串双通道比较（无舍入）；数据侧同源归一但不去千分位（CSV 逗号不合成 token）；result.json 的 traceability 递归剔除（防失败值自证）；普通数字不绑定字段归属/单位（已知限界）。校验由 run_demo 在 result.json 落盘后调用。）

- **verify_report_traceability** [L0|改造]
  - 职责：失效节整节重生成逐字比对（含结构防伪）+ 失效节外普通数字回查；输出六键+status。
  - 签名意图：输入: report_path+run_dir / 输出: {n_numbers,n_traced,n_contextual,mismatches,passed,status} / 错误: 报告/目录缺失→ValueError；events 缺失/非有限值/形状不可渲染→unverifiable。
  - 调用方：run_demo（manage_run 收尾 + scenario_result 附注后）
  - tested 策略：自有单测（合法三降级/七类值篡改/行交换/删节/重复节/零宽伪装/代码块/行分隔符/伪造表/双向不一致/EMC/普通回查/占位/非有限）
  - 核验命令：测试: pytest -k "report_traceability"（R105 验收继承）
  - **_failure_entries_from_events** [L1|新增]
    - 职责：events→failure_level 条目（去 type 键，其余原样）——与 build_report 消费的 result['failure_levels'] 同形。
    - 签名意图：输入: events list[dict] / 输出: list[dict] / 错误: 不抛（非 failure_level 事件忽略）。
    - 调用方：verify_report_traceability
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability
  - **_ignored_line_flags / _failure_heading_lines / _failure_structure_anomalies** [L1|新增]
    - 职责：Markdown 可见结构判定——代码块/HTML 注释/4 空格缩进行不计标题；NFKC+去 Cf 后区分唯一定义形标题与伪装/重复标题；失效节外的失效表表头/结论行列为结构异常。
    - 签名意图：输入: 报告行列表 / 输出: 忽略标记 / (定义形行号, 伪装行号) / 异常行号 / 错误: 不抛。
    - 调用方：verify_report_traceability
    - tested 策略：上游覆盖: verify_report_traceability（零宽/代码块/变体标题/伪造表）
    - 核验命令：上游覆盖: verify_report_traceability
  - **_failure_section_bounds / _section_items** [L1|新增]
    - 职责：唯一定义形顶层标题定位 + 正文切片；去标题后空行/尾部空行、逐行 rstrip（唯一容忍的行尾空白）。
    - 签名意图：输入: 报告行列表+忽略标记 / 输出: 边界三元组或 [(行号, 文本)] / 错误: 不抛。
    - 调用方：verify_report_traceability
    - tested 策略：上游覆盖: verify_report_traceability（空正文行号回落标题行）
    - 核验命令：上游覆盖: verify_report_traceability
  - **_result_json_blob / _read_text_or_none** [L1|新增]
    - 职责：result.json 回查文本剔除顶层 traceability（失败值不得自证）；文本读取区分「不可读」（None）与空文件。
    - 签名意图：输入: 路径 / 输出: str（剔除后 JSON）/ str|None / 错误: 不抛（坏 JSON 原样返回）。
    - 调用方：verify_report_traceability
    - tested 策略：上游覆盖: verify_report_traceability（SELF-1/N-07）
    - 核验命令：上游覆盖: verify_report_traceability
  - **_compare_section** [L1|新增]
    - 职责：期望节 vs 报告节逐行逐字比对；差异行点名（有数字记数字，纯文字/结构差异记 value=None）；正文为空时行号回落节标题；返回逐字一致行号供 n_traced 计数。
    - 签名意图：输入: items+expected+entries_by_line+fallback_line_no / 输出: (mismatches, traced_lines) / 错误: 不抛。
    - 调用方：verify_report_traceability
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability

## 功能块 record_run_streams + write_sigmf_recording（改造承载） ← R106

（R106：SigMF 真值。facts 取 fs/实际 backend/clock_ref；从事件生成功率档；录制结束后按实际样本回填 annotation 起止并夹取；无档位事件时空标注+状态。shared build_recording_facts 承载组装。）

〔实施注记 2026-10-20，走查环 2 N3：标注样本轴改以**块到达序**为真值（R88 布局「发射窗前置块在文件头+窗后噪声块在尾」下旧「窗口首末 ts 线性映射」把标注推到窗后噪声区——fresh sim 实证标注窗中位 -141.7dB=噪声、真信号 [0,4096) 无覆盖）。落点：record_run_streams 增 `_tx_window_ts`（ctx['tx_window_blocks'] 前缀连续有限 ts 提取）→ `_recording_ctx` 增键 'tx_window_ts' → write_sigmf_recording 写入循环对前 K 块记 (ts, 实写样本数) 对 → `_backfill_annotation_spans(tx_blocks=…)` 按块定位（档 ts→首个拉取 ts≥它的窗块，起点=块前累计样本数，末端=下一档定位点/末档至窗区 W，窗后噪声块不参与；早于首块贴 0、晚于末块 no_overlap；W>num_samples 仍夹取+clamped）。tx_blocks 缺省/空=线性口径逐字不变（直接 API 调用方零扰动）。E2E 实证：首档标注 [0,5120) 中位 0.0dB vs 窗尾噪声 -141.6dB。〕

- **record_run_streams** [L0|改造]
  - 职责：录制阶段用 shared build_recording_facts 组 facts（不再只认 sample_rate）；把 facts 传给 write_sigmf_recording；保持采集泵行为不变。
  - 签名意图：输入: 既有 ctx（新增可选 facts）/ 输出: 既有状态 dict / 错误: 沿既有。
  - 调用方：run_demo
  - tested 策略：上游覆盖: record_run_streams（GB+distance 端到端）
  - 核验命令：测试: pytest -k "record_run_streams or sigmf"（R106 验收继承）
  - **_recording_ctx** [L1|改造]
    - 职责：优先用显式 facts；缺省时按 fs/selection/clock_ref/事件降级构建，不再落 1.0。
    - 签名意图：输入: ctx+run_dir+backend / 输出: {facts} / 错误: 必填缺失→ValueError。
    - 调用方：record_run_streams
    - tested 策略：上游覆盖: record_run_streams
    - 核验命令：上游覆盖: record_run_streams
- **write_sigmf_recording** [L0|改造]
  - 职责：录制结束后按实际 num_samples 与档位 ts 回填 annotation 起止（夹取+jam:annotation_clamped）；无档位事件时 annotations=[] 且带状态。
  - 签名意图：输入: 既有流+facts / 输出: 数据+meta 文件 / 错误: 写失败透传。
  - 调用方：record_run_streams
  - tested 策略：自有单测（回填/夹取/空标注）
  - 核验命令：测试: pytest -k "sigmf or annotate_truth"（R106 验收继承）
  - **_backfill_annotation_spans** [L1|新增]
    - 职责：按实际总样本数与各档 ts 计算/夹取 sample_start/sample_count；纯计算。
    - 签名意图：输入: power_steps+num_samples+window / 输出: annotations / 错误: 非有限/负值→ValueError。
    - 调用方：write_sigmf_recording
    - tested 策略：自有单测（顺序/夹取/同毫秒/空）
    - 核验命令：测试: pytest -k "annotate_truth"（R106 验收继承）

## 功能块 execute_scenario（改造承载：距离档供给）+ simulate_link_degradation ← R108

（R108：①距离每档按需供给样本（sim 容量按可达档数×judge_min_samples，或每档重开）；②样本不足落 distance_step_insufficient（区分源耗尽/衰减不可达）；③sim JSR 按该档 loss/achieved 计算，使 PER 随距离变化；④真链路不强行重开，耗尽即显式事件。）

〔实施注记 2026-10-20，B57：①实现取**每档重开**（docstring 登记）；③JSR 推导落 simulate_link_degradation._derive_jsr 第四级电平档 'loss_db'（JSR=loss_db−l0_db，事件由 _run_distance 每档合成，注记 link_budget_from_loss——onset 假设标定【待实测】范围外）；②下发级衰减不可达事件由 distance_step_skipped 改判 distance_step_insufficient(reason='attenuation_unreachable')，计划级不可达仍 skipped（100 米锚不变），distance 结果增 insufficient_count；run_demo 对 distance+sim 无显式 sim_events 不灌缺省事件池（采集阶段空流兜底）。〕

- **execute_scenario** [L0|改造]
  - 职责：距离编排改为每档按需供给；不足显式事件；保持其它类型（gb/custom/emc）路径不变。
  - 签名意图：输入: 既有 ctx+scenario / 输出: 既有结果+新增 insufficient 事件 / 错误: 沿既有。
  - 调用方：run_demo
  - tested 策略：上游覆盖: execute_scenario（距离三档样例数/事件）
  - 核验命令：测试: pytest -k "distance"（R108 验收继承）
  - **_run_distance** [L1|改造]
    - 职责：逐档取样本：每档按需供给或重开源；StopIteration→insufficient 事件（reason 区分）；不再静默 break。
    - 签名意图：输入: ctx+距离计划 / 输出: 每档 kpi_rows / 错误: 沿既有。
    - 调用方：execute_scenario
    - tested 策略：上游覆盖: execute_scenario
    - 核验命令：上游覆盖: execute_scenario
- **simulate_link_degradation** [L0|改造]
  - 职责：JSR 输入支持按档 loss/achieved 计算（链路预算口径），使 PER 随距离变化；无距离信息时保持原缺省。
  - 签名意图：输入: 事件+可选 loss_db / 输出: 退化样本 / 错误: 沿既有。
  - 调用方：execute_scenario（sim DUT）
  - tested 策略：自有单测（不同 loss→PER 单调）
  - 核验命令：测试: pytest -k "simulate_link"（R108 验收继承）

## 功能块 run_demo（改造承载：固定衰减基线）+ set_channel_attenuation + validate_scenario_schema ← R109

（R109：`atten_db` 顶层键 0–50；run_demo 在业务编排前下发整轮固定衰减，作为基线叠加到阶梯/距离请求；事件增列 fixed_atten_db/baseline；运行页滑杆上限 50、功率仅触碰后提交、应用参数按钮删除。）

〔实施注记 2026-10-20，B57：基线通道=ctx['fixed_atten_db']（"可选 baseline"经既有 ctx 请求携带——run_demo._apply_fixed_attenuation_baseline 编排前写入、缺省 0 也写，直调/测试不植键零扰动）：set_channel_attenuation 读键后请求值=档位值+基线再择档/下发/记账，fixed_atten_db 列随组合摊进事件与返回（键在场才有，B52 键集反断言不破）；程控衰减器形态编排前物理下发一次（>0 落 attenuation_baseline 事件），B210/sim 形态 reason='overlay_only' 记账叠加；schema _KNOWN_KEYS 64→65 键（R1 块对账针同步）。〕

- **run_demo** [L0|改造]
  - 职责：解析 atten_db→编排前下发固定衰减→把基线传给阶梯/距离请求；未提供时行为不变。
  - 签名意图：输入: 既有 CLI/scenario（新增顶层 atten_db）/ 输出: 既有结果+事件列 / 错误: 越界→exit 2。
  - 调用方：程序入口
  - tested 策略：上游覆盖: run_demo（atten_db 越界/叠加/未触碰功率）
  - 核验命令：测试: pytest -k "atten_db or fixed_atten"（R109 验收继承）
  - **_apply_fixed_attenuation_baseline** [L1|新增]
    - 职责：把固定衰减作为基线写入运行上下文/传给下发层；不做档位规划。
    - 签名意图：输入: backend+atten_db / 输出: 基线记录 / 错误: 越界 ValueError。
    - 调用方：run_demo
    - tested 策略：上游覆盖: run_demo
    - 核验命令：上游覆盖: run_demo
- **set_channel_attenuation** [L0|改造]
  - 职责：在既有档位组合上叠加固定衰减基线；事件增列 fixed_atten_db/baseline；其余语义不变。
  - 签名意图：输入: 既有请求+可选 baseline / 输出: 既有组合+基线列 / 错误: 沿既有。
  - 调用方：run_power_ladder, execute_scenario
  - tested 策略：上游覆盖: attenuation_truthful（基线叠加/事件列）
  - 核验命令：测试: pytest -k "attenuation_truthful"（R109 验收继承）
  - **_dispatch_backend** [L1|改造]
    - 职责：把基线并入下发请求；B210/sim/attenuator/无后端四形态语义保持。
    - 签名意图：输入: 既有组合+baseline / 输出: 既有下发结果 / 错误: 沿既有。
    - 调用方：set_channel_attenuation
    - tested 策略：上游覆盖: attenuation_truthful
    - 核验命令：上游覆盖: attenuation_truthful
- **validate_scenario_schema** [L0|改造]
  - 职责：`_KNOWN_KEYS` 增顶层 `atten_db` 并校验 0–50；未知键仍全拒。
  - 签名意图：输入: 场景 dict / 输出: 通过/错误清单 / 错误: 越界/未知键→校验错误（exit 2）。
  - 调用方：load_scenario
  - tested 策略：自有单测（0/50/50.01/未知键）
  - 核验命令：测试: pytest -k "load_scenario"（R109 验收继承）

## 功能块 render_console_pages（改造承载：场景卡刷新）+ edit_scenario_ui ← R110

（R110：编辑器保存/删除成功后派发 `scenarios-updated`；运行页监听并 fetch `/api/scenarios` 重设 cards；处理空态；保留 WS/曲线状态。改造点：`edit_scenario_ui` 事件派发（目标态见 R103 块同名函数，避免重复声明）。）

- **render_console_pages** [L0|改造]
  - 职责：运行页监听场景更新事件→重拉 /api/scenarios→重设 cards 与空态；不整页 reload。
  - 签名意图：输入: 既有卡片/参数 / 输出: 运行页 HTML+JS / 错误: N/A。
  - 调用方：serve_console
  - tested 策略：Playwright（新建后出现/删除后消失/空态两向）
  - 核验命令：测试: pytest -k "console_pages_e2e or scenario_editor_e2e"（R110 验收继承）
  - **_refresh_scenario_cards** [L1|新增]
    - 职责：fetch 场景列表→更新 this.cards→切换空态；请求失败上屏。
    - 签名意图：输入: 无 / 输出: 更新 DOM 状态 / 错误: 网络失败上屏不抛。
    - 调用方：render_console_pages（事件监听/mounted）
    - tested 策略：上游覆盖: render_console_pages
    - 核验命令：上游覆盖: render_console_pages
## 功能块 browse_dataset_library（改造承载：录音过滤+旧录音标注） ← R111

（R111：数据页只列可回放录音（SigMF 成对且非空）；页脚显示"另有 N 条无录音记录未列出"；R88 前 noise-only 录音标"旧口径（无发射段）"。）

- **browse_dataset_library** [L0|改造]
  - 职责：构建录音卡片时过滤不可回放条目并计数；对旧口径录音加标注；回放入口只对可回放卡启用。
  - 签名意图：输入: 索引条目 / 输出: {cards, hidden_count, footer, ...}（卡片 note 承载旧口径提示）/ 错误: 索引缺失如实空态。
  - 调用方：/api/dataset + 数据页
  - tested 策略：自有单测（178/120 过滤+计数+旧录音标注）
  - 核验命令：测试: pytest -k "browse_dataset"（R111 验收继承）
  - **_filter_replayable_cards** [L1|新增]
    - 职责：判定 SigMF 对存在且 data 非空；返回可回放/隐藏两列。
    - 签名意图：输入: 条目列表 / 输出: (replayable, hidden_count) / 错误: 文件系统读失败按不可回放。
    - 调用方：browse_dataset_library
    - tested 策略：上游覆盖: browse_dataset_library
    - 核验命令：上游覆盖: browse_dataset_library
  - **_mark_legacy_recording** [L1|新增]
    - 职责：按严格时间界（2026-10-15 15:53 前）+ meta 声明 + cf32_le 全文件能量判定 R88 前 noise-only 并返回标注文本（非 cf32/超大/非有限/同日无时刻→None 不误标）。
    - 签名意图：输入: 条目 / 输出: note|None / 错误: 不抛。
    - 调用方：browse_dataset_library
    - tested 策略：上游覆盖: browse_dataset_library
    - 核验命令：上游覆盖: browse_dataset_library

## 功能块 check_demo_manual（文档交付+契约同步） ← R112

（R112：文档口径全修——第 8 章命令改 mtime/过滤、第 2 章 B210 耗时与谱限界、第 5 章 auto/sim 区分、500 帧→1000、README 计数、首轮报告 partial、+67dB 实验内、NRF 清缓冲、rounds=2、register 动态值、auto 决策行。手册直接改并逐处登记；check_demo_manual 断言同步。）

- **check_demo_manual** [L0|改造]
  - 职责：手册契约自检继续覆盖三件套；同步更新对修复句/命令形态的断言；文档改动逐处留痕。
  - 签名意图：输入: 手册路径 / 输出: 契约检查结果 / 错误: 不匹配→失败清单。
  - 调用方：测试/交付检查
  - tested 策略：自有单测（契约 v2+新增断言）
  - 核验命令：测试: pytest -k "demo_manual_check"（R112 验收继承）

## 功能块 predict_style（改造承载：裸模型 note） ← R113

（R113：无 weights/无 class_mean_spectra 的裸模型走规则路时补 note；带模板模型无该 note。）

- **predict_style** [L0|改造]
  - 职责：保持识别分流不变；裸模型规则路附"无模板数据，回退规则路"note。
  - 签名意图：输入: 既有 IQ/模型 / 输出: 既有结果+note / 错误: 沿既有。
  - 调用方：报告/AI 页
  - tested 策略：自有单测（裸模型 note/有模板无 note）
  - 核验命令：测试: pytest -k "predict_style"（R113 验收继承）

## 功能块 serve_console（改造承载：端口重启提示） ← R114

（R114：端口探测区分 TIME_WAIT 与真实占用，给准确提示；真实占用仍拒绝。）

- **serve_console** [L0|改造]
  - 职责：启动前端口探测；TIME_WAIT 给"刚释放，等待数秒或换端口"提示；真实占用拒绝。
  - 签名意图：输入: 既有 config / 输出: 服务启动 / 错误: 占用→ConsoleError 含原因。
  - 调用方：程序入口
  - tested 策略：自有单测（占用/刚释放/正常）
  - 核验命令：测试: pytest -k "serve_console"（R114 验收继承）
  - **_port_in_use** [L1|改造]
    - 职责：探测端口；区分可复用（TIME_WAIT）与真实占用。
    - 签名意图：输入: host/port / 输出: bool+状态 / 错误: 不抛。
    - 调用方：serve_console
    - tested 策略：上游覆盖: serve_console
    - 核验命令：上游覆盖: serve_console

## 功能块 demo_rff_pipeline（改造承载：拒跑文案分支） ← R115

（R115：空索引/零匹配与 min_samples 不足两种文案区分；手册同步。）

- **demo_rff_pipeline** [L0|改造]
  - 职责：按失败来源返回不同拒跑文案；不改变 RFF 流程与阈值。
  - 签名意图：输入: 既有 index/参数 / 输出: 既有阶段结果/拒跑信息 / 错误: 零匹配→明确文案；样本不足→min_samples 文案。
  - 调用方：CLI/AI 页
  - tested 策略：自有单测（两分支）
  - 核验命令：测试: pytest -k "rff"（R115 验收继承）

## 功能块 create_console_app（改进轮改造承载） ← R116, R120

（域二十六：①R116 修复 /api/openapi.json 500——FastAPI `_JSONResponse`/响应模型 ForwardRef 序列化炸，改路由注解/响应模型形态使 schema 端点可解析输出；②R120 场景文件列表与读取口径统一——列表过滤非法名（点号 stem）不出卡，`.yaml`/`.yml` 双后缀并存读/写/删一致。两改造点共用本函数承载，互不影响既有 CRUD 行为。）

- **create_console_app** [L0|改造]
  - 职责：装配 console ASGI app（既有七页/路由/异常处理器装配全保留）；新增：/openapi.json 返回 200 可解析 schema（修 ForwardRef 序列化）；场景列表扫描过滤非法名文件、场景读写删按统一名称口径处理（点号文件不出卡不被读写删、双后缀确定性一致）。
  - 签名意图：输入: 既有 config deps / 输出: FastAPI app（路由形状不减） / 错误: schema 不可生成时如实 5xx 不反杀其他端点；非法名场景不进列表。
  - 调用方：serve_console
  - tested 策略：自有单测（openapi 200+可解析；点号文件不出卡；双后缀 GET/PUT/DELETE 一致）+ 既有 CRUD e2e 不回归
  - 核验命令：测试: pytest tests/serve_console（继承 R116/R120 验收：curl/TestClient openapi→200；a.b.yaml 不出卡）

## 功能块 build_dataset_area（改进轮改造） ← R117

（域二十六：数据页日期过滤的服务端 400 已带字段级 detail.error，但前端只显示通用提示。本改造在页面 JS 透出 detail.error 原文。）

- **build_dataset_area** [L0|改造]
  - 职责：数据页区块资产（既有重建索引/过滤/卡片/回放行为全保留）；新增：日期过滤请求失败时把服务端 `detail.error` 原文显示到页面错误行（无 detail 时保留通用文案）。
  - 签名意图：输入: 既有查询条件 / 输出: 区块 HTML+JS / 错误: 过滤错误=字段级原文上屏，页面不挂。
  - 调用方：mount_console_extensions（数据页资产）
  - tested 策略：Playwright（输 2026-10-19 → 显示"必须为 8 位数字日期"；合法值过滤正确）+ 既有数据页 e2e 不回归
  - 核验命令：测试: pytest -k "browse_dataset or dataset"（继承 R117 验收）

## 功能块 build_rff_pipeline_area + build_emc_area（改进轮改造） ← R118

（域二十六：两表单提交失败时 run 状态停在 validation_failed、服务端原因不上屏。改造各自区块 JS 透出 detail.error 原文。）

- **build_rff_pipeline_area** [L0|改造]
  - 职责：RFF 演示区块资产（既有提交/进度/结果展示保留）；新增：提交失败时显示服务端 detail.error 原文。
  - 签名意图：输入: 既有表单 / 输出: 区块 HTML+JS / 错误: 原文上屏。
  - 调用方：mount_console_extensions（仪表页资产）
  - tested 策略：Playwright 非法字段→原文上屏；合法路径不回归
  - 核验命令：测试: pytest -k "demo_rff or rff"（继承 R118 验收）
- **build_emc_area** [L0|改造]
  - 职责：EMC 表单区块资产（既有三流程提交保留）；新增：提交失败时显示服务端 detail.error 原文。
  - 签名意图：输入: 既有表单 / 输出: 区块 HTML+JS / 错误: 原文上屏。
  - 调用方：mount_console_extensions（仪表页资产）
  - tested 策略：Playwright 非法字段→原文上屏；合法路径不回归
  - 核验命令：测试: pytest -k "demo_emc or emc_area"（继承 R118 验收）

## 功能块 serve_console（改进轮改造承载） ← R119

（域二十六：端口探测对"bind 未 listen+SO_REUSEADDR"误归 TIME_WAIT 并提示无效等待。改造 _port_in_use 三态语义。）

- **serve_console** [L0|改造]
  - 职责：操控台装配/启动（既有行为保留）；新增：端口探测三态提示各自可执行——free 放行、TIME_WAIT 提示等待/换端口、occupied（含半开带复用）提示被占用换端口。
  - 签名意图：输入: 既有 config / 输出: 服务句柄或 ConsoleError / 错误: 三态各自可读提示。
  - 调用方：serve_console CLI 入口
  - tested 策略：真实 socket 三态用例 + 既有端口用例不回归
  - 核验命令：测试: pytest tests/serve_console（继承 R119 验收）
  - **_port_in_use** [L1|改造]
    - 职责：探测端口占用三态（free/time_wait/occupied）；半开带 SO_REUSEADDR 归 occupied（不再误报 time_wait）。
    - 签名意图：输入: host, port / 输出: (bool, 'free'|'time_wait'|'occupied') / 错误: 探测异常按占用处理（保守）。
    - 调用方：serve_console
    - tested 策略：上游覆盖: serve_console（真实 socket 三态）
    - 核验命令：上游覆盖: serve_console

## 功能块 run_power_ladder（改进轮测试面承载） ← R121

（域二十六：ladder 下发的 attenuation 事件生产形态 16 键（B57 后含 fixed_atten_db）无精确断言——补六形态键集测试，**零代码改动**（同 R99 先例）。）

- **run_power_ladder** [L0|改造·零代码]
  - 职责：阶梯编排语义不变；测试面新增：六形态 attenuation 事件精确键集 set 断言+变异自证（删任一键/加杂键必红）+sim 形态反断言。
  - 签名意图：输入: 不变 / 输出: 不变 / 错误: 不变。
  - 调用方：不变。
  - tested 策略：自有单测扩充（tests/run_power_ladder）
  - 核验命令：测试: pytest -k "attenuation or power_step"（继承 R121 验收）

## 功能块 fn-doc-lint / fn-check 收敛（本期跳过） ← R122, R123

（域二十六：R122 要求 linter 假阳 538 收敛、R123 要求镜像 WARN 364 归零。**探查事实（fn-divide 2026-10-21）**：fn-doc-lint.py 与 fn-check.sh 位于插件缓存（~/.zcode/.../fn-ladder/2.2.3/scripts/），**仓库内无副本**——修改插件本体=仓库外改动、不留本仓 git 痕、影响其他项目。三选项待用户门口裁决：A=改插件缓存本体（需用户授权+建议上游化）；B=仓库侧规避（台账改格式适配 linter——本末倒置不推荐）；C=范围改写为仓库侧"假阳分诊固化"（scripts/probes/probe_lint_triage.py 逐族证伪+终检引用，不动插件本体——推荐）。镜像 WARN 的产生条件为 tests/ 下无同名 stem 文件（fn-check.sh:43 find 逻辑）；仓库侧可选收敛=为源文件补同名标注文件或接受 WARN 并在 fn-check 输出注明。用户 2026-10-21 门口裁决：**本期跳过**（编号保留不复用）；两 R 不进实现批。）

## 功能块 serve_run_artifacts（改进轮改造承载） ← R125

（域二十六：报告页徽标"重新校验"——F6 挂账兑现。按钮复调 verify_report_traceability，徽标可刷新。）

- **serve_run_artifacts** [L0|改造]
  - 职责：报告服务（既有 report/plots/files 端点与徽标注入保留）；新增：报告页"重新校验"按钮 + 重校验端点（只读复算，不写产物），徽标与 mismatches 列表按复算结果刷新。
  - 签名意图：输入: run 路径 / 输出: HTML+徽标 payload / 错误: 复算异常如实上屏（生成时快照保留为默认展示）。
  - 调用方：serve_run_artifacts 端点
  - tested 策略：Playwright（手改报告→点按钮→徽标翻红点名行；未改→仍绿）
  - 核验命令：测试: pytest tests/serve_run_artifacts（继承 R125 验收）
  - **_reverify_report** [L1|新增]
    - 职责：端点处理——读 run 目录调 verify_report_traceability，返回 {passed,n_traced,mismatches,status}（六键原样），只读。
    - 签名意图：输入: run_dir / 输出: 溯源六键 dict / 错误: 目录缺失→404；校验异常→error 键如实。
    - 调用方：serve_run_artifacts（重校验端点）
    - tested 策略：上游覆盖: serve_run_artifacts
    - 核验命令：上游覆盖: serve_run_artifacts

## 功能块 execute_scenario + record_run_streams（改进轮改造承载） ← R127

（域二十六：distance 场景 record:true 的后置录制窗不覆盖发射窗（B55 留档）。改造=distance 分派同样装配发射窗 tap 前置消费（同 gb 路径），采集阶段前置消费不分场景类型。）

- **execute_scenario** [L0|改造]
  - 职责：四类型分派（既有语义保留）；新增：distance 分派路径装配 tap_tx_window_blocks（与 gb 路径同口径——发射窗块挂 ctx['tx_window_blocks']），使录制可前置消费发射窗内容。
  - 签名意图：输入: ctx+scenario / 输出: 统一结果对象（不减键） / 错误: 各阶段异常透传。
  - 调用方：run_demo._execute_stage
  - tested 策略：自有单测扩充（distance+record 交窗内容级判据）
  - 核验命令：测试: pytest -k "sim_delivery or distance"（继承 R127 验收：录音窗覆盖发射窗，同 N3 E2E 形态）
  - **_run_distance** [L1|改造]
    - 职责：距离档编排（既有供给/insufficient 语义保留）；改造点：发射窗采集块与档事件经 ctx 贯通（B57 每档重开路径下 tap 装配不变式）。
    - 签名意图：输入: ctx+scenario / 输出: 距离结果对象 / 错误: 不变。
    - 调用方：execute_scenario
    - tested 策略：上游覆盖: execute_scenario
    - 核验命令：上游覆盖: execute_scenario
- **record_run_streams** [L0|改造]
  - 职责：三路采集（既有语义保留）；改造点：前置消费 ctx['tx_window_blocks'] 对 distance 场景同样生效（不再仅 gb），录制窗覆盖发射窗。
  - 签名意图：输入: ctx / 输出: 采集结果对象 / 错误: 不变。
  - 调用方：run_demo._execute_stage
  - tested 策略：上游覆盖: execute_scenario（distance+record E2E）
  - 核验命令：上游覆盖: execute_scenario
  - **_recording_ctx** [L1|改造]
    - 职责：录制 facts 组装（既有语义保留）；改造点：distance 交窗路径下发射窗块 ts/标注口径随 N3 块到达序同源。
    - 签名意图：输入: ctx+run_dir / 输出: facts / 错误: 必填缺失→ValueError。
    - 调用方：record_run_streams
    - tested 策略：上游覆盖: execute_scenario（distance E2E）
    - 核验命令：上游覆盖: execute_scenario

## 功能块 probe_serial_ports ← R128

（块引言：R128 双链路串口归属核对——两块被测链路板经同款 CP210x 接入 /dev/ttyUSB0|ttyUSB1，USB 枚举信息同 VID:PID 不可区分；两固件均以 115200 波特持续吐自定义文本帧（`ESP,<seq>,<sent>,<err>,<retries>,<rssi>` / `NRF,<seq>,<sent>,<lost>,<retries>,<rpd>`，\r\n 结尾——esp32_wifi/tasks.cpp:185、nrf24_link/tasks.cpp:196 实证），故归属判定=被动听窗内何者解析器接受，无需向板卡发命令。固件状态行（如 `[tx] ...`、`[reporter] ...`）两解析器皆拒→不参与判属、仅入 evidence 原样留档。本功能口产出=串口归属表（写 docs/设备清单.txt 台账小节）；归属串口随后供 drive_esp32_link/drive_nrf24_link（source='serial'）跑通信自检——自检是既有函数的实跑动作，无新代码。）

- **probe_serial_ports** [L0|新增]
  - 职责：串口归属探测编排——候选口枚举（ports=None 时 glob /dev/ttyUSB* 升序；显式传入则用传入表）→ 逐口探测（source='serial'：115200/8N1 打开→听窗收行——read_timeout_s 秒内最多 max_lines 行；单口串口打不开（open_error）或听窗读期异常如设备中途拔出（read_error，已收行留档）→该口 'unknown'+原因，不中断其余口〔B68 修订轮 2026-10-29：读期隔离经对抗 D3 扩展〕）→ 逐口经 _classify_link_lines 判属 → 汇总归属表（探测端口序）。测试口径与 drive_*_link 同款双源：source='lines' 直供各口行序列（不依赖硬件与串口打开，lines 源时 ports 即键集；各口值须可独立遍历——共享生成器时第二口因迭代器耗尽被标 no_frames，属用法契约〔B68 修订轮 F7〕）。
  - 签名意图：输入: ports: list[str] | None, source: 'serial' | 'lines', lines: dict[port, Iterable[str]]（lines 源）, read_timeout_s: float, max_lines: int / 输出: list[dict]——每口 {port, link: 'esp32' | 'nrf24' | 'unknown', reason, evidence: [原始行 str]} / 错误: 全局参数非法（source 非法、read_timeout_s/max_lines 非正、lines 源缺 lines 或键不覆盖 ports）→ ValueError 调用时即抛；单口打开失败→该口结果项 unknown+原因（不杀全局）。
  - 调用方：B1 现场探测动作（助手直跑）+ 自有单测
  - tested 策略：自有单测
  - 核验命令：测试: tests/probe_serial_ports（继承 R128 验收②——判属与驱动规约帧形态一致：ESP 帧/状态行混排→esp32、NRF 帧→nrf24、噪声或空→unknown+原因；双源口径同 drive_*_link）
  - **_classify_link_lines** [L1|新增]
    - 职责：纯分类叶——输入行序列逐行先试 parse_esp32_frame、FrameError 再试 parse_nrf24_frame（两前缀互斥天然无歧义），任一成功即定归属返回 (link, 定属行原文)；全失败→('unknown', None)。无 I/O、不开串口、不抛解析异常（FrameError 被吞为"该行不定属"；非 str 项跳过——签名口径 Iterable[str]、bytes 由调用方归一，防病态 __str__ 逃逸〔B68 修订轮〕）。
    - 签名意图：输入: lines: Iterable[str] / 输出: tuple[str, str | None]——('esp32'|'nrf24', 定属行) 或 ('unknown', None) / 错误: 不抛（解析失败即不定属）。
    - 调用方：probe_serial_ports
    - tested 策略：自有单测
    - 核验命令：测试: tests/probe_serial_ports

## 文档/数据交付物（无代码单元） ← R124, R126

- **R124**：tracker 历史冗余门行补归档注记——台账维护动作，验收=tracker 未勾行 0 或全部带 superseded 注记（grep 读回），无代码函数（同 R77 先例）。
- **R126**：真模型训练动作——用在库 64 对录音经既有 launch_classifier_training 训练替换 fn_work/models/demo.json（models 目录不入 git，产物落盘即用）；验收=模型 n_samples>0+AI 页真实标签+既有识别/服务测试不破，无新代码函数。

## 文档/数据/过程交付物（无代码单元） ← R129, R130（B 组，2026-10-29 fn-divide）

- **R129**：pio 构建+烧录动作——platformio 对 fn_work/firmware/esp32_wifi 与 fn_work/firmware/nrf24_link 各执行构建+烧录（upload 串口取 R128 归属结果）；烧录窗口若板卡无自动复位，由用户按住 BOOT（物理动作归用户、到节点停等）。验收=构建+烧录日志原文留档+烧录后 R128 探测/驱动自检复跑通过+docs/设备清单.txt 台账三行回写（NRF24L01×2、便携屏蔽盒、备件包）。无代码单元（同 R87 过程交付物先例；platformio 已在 fn_work/.venv）。
- **R130**：真机录音→训练→识别闭环动作——方案①采集侧切短：场景参数层控制单轮录音预算（fs=1 MHz 下单段 ≤33.5M 样本≈≤33.5s，留余量按 ≤30s 预算——既有两段 65.4M 样本@≈65.4s 超限被拒即反例实证），不改训练管线；链路=execute_scenario/record_run_streams 真机录音（既有面）→ index_dataset 入索引（既有面）→ train_classifier 入训（既有面，train_meta 真机 n_samples>0 可数）→ infer_style_entry 识别（既有面）→ 对照表落档；顺带 R127 真机实证=distance 真机轮 monitor 窗覆盖发射窗判据读出。发射类逐次用户明示授权+守急停。验收=产物证据（train_meta+识别对照表+monitor 判据），无代码单元（同 R126 数据交付物先例）。

## 功能块 replay_ledger_evidence ← R133（台账证据重放工具；域二十九，2026-11-01）

（R133：B72 对抗 F5+F6 兑底——台账证据命令"裸串"照抄必败、/tmp 弱校验重启即失。本块给"可照抄"以操作化定义：重放成功即可照抄。CLI 入口 `-m src.replay_ledger_evidence <tracker路径> <行号|步骤标识> [--dry-run]` 归顶层函数承载（run_leakage_calibration cli.py 先例形态）；dry_run 只解析剥壳不执行。）

- **replay_ledger_evidence** [L0|新增]
  - 职责：定位 tracker 步骤行（行号或步骤标识二选一，标识须唯一命中）→提取「证据: 」列文本→交 _extract_evidence_command 剥壳得命令串→在**仓库根**以 subprocess 执行（捕获 exit 码与末行输出）→组装报告：ident/命令串/exit/输出末行/与行内「→ 宣称输出」片段的包含比对布尔；dry_run=True 时到命令串为止不执行、报告含 parsed_only 标记。只读台账、不修改任何文件（重放命令自身的写副作用随命令语义，报告不改仓库）。
  - 签名意图：输入: tracker 路径+行号或步骤标识（二选一）+dry_run=False / 输出: 报告 dict（ident/command/exit/output_tail/matches_claimed/parsed_only） / 错误: 行定位失败（0 命中或标识多命中）→ValueError 带定位信息；壳识别失败由叶上抛。
  - 调用方：程序入口
  - tested 策略：自有单测
  - 核验命令：测试: tests/replay_ledger_evidence（继承 R133 验收：B72 九行重放+三形态/坏命令/无证据列行单测）
  - **_extract_evidence_command** [L1|新增]
    - 职责：证据列文本→可执行命令串。三形态识别：①裸串（`bash -c ` 后无引号包裹——现行历史形态，取 bash -c 后全段）②单引号整串（`bash -c '...'`——R134 回改目标形态，`'\''` 还原为单引号=原命令单层可执行）③双引号（`bash -c "..."`，首个未转义闭引号截尾、引号内 `\"` 归约——B73 对抗 I4/I9 修订）。统一剥 `bash -c ` 前缀输出纯命令串；非 bash -c 开头的证据文本（如 `bash /tmp/x.sh` 或纯 pytest 命令）原样返回。形态不可判定（引号不闭合等）→ValueError。
    - 签名意图：输入: 证据列文本（str） / 输出: 纯命令串（str） / 错误: 引号不闭合→ValueError
    - 调用方：replay_ledger_evidence
    - tested 策略：自有单测
    - 核验命令：测试: tests/replay_ledger_evidence（三形态+`'\''` 转义+不闭合+无 bash -c 四族用例）

## 文档/数据/过程交付物（无代码单元）·台账加固轮 ← R134（2026-11-01 fn-divide）

- **R134**：tracker 历史证据行全量回改——全部已勾步骤行证据命令改写为单引号整串形态（`bash -c '...'`，命令内单引号 `'\''` 转义），逐行机械改写零语义变化（仅引号包裹）；改写后 R133 工具全量重放：可重放集 100% exit 0、环境依赖集（真机/现场/时间戳/hardware 引用）逐行 environmental_skip+原因分类；回改前后可重放集通过数不减（零语义变化证明）。范围=tracker.md 已勾行全量（数量实施时统计入库）；B72 勘正注行复核不改写内容。验收经 R133 replay_ledger_evidence 既有面承载，无代码单元（同 R126 数据交付物先例）。

## 功能块 attach_tx_stats + write_b210_tx_stream（改造承载）← R135, R136（域三十，2026-11-02 fn-divide）

（域三十：真机发射"账上发了、空中没有"第二轮复核后缺口收窄——`start_tx([iq])` 单块一次性流写（demo_smoke 实际 4096 样本≈4.1ms——tone 配方 n_samples 缺省固定、duration_s 不映射；立项时按 duration_s×fs 估 5000/5ms 有误，B75 对抗 m1 勘正）vs 六档阶梯≈3.7s，期间 DAC 无流；sim 环回登记回放语义掩盖=sim 谱形正常真机静默；`last_tx_stats` 现状生产代码零读取、三处编排调用点全部丢弃 start_tx 返回值。R135=TX 发送统计持久化进 result.json（先手棋定分叉：sent=0/短供块→编排供块问题 vs sent>0 仍收不到→频率/幅度/耦合）；R136=流写逐块发送记录进 run.log（WARN 级、最多 25 行/轮）。观察面零行为扰动约束（requirements 非功能节）：TX 执行路径逻辑零改、sim/replay 行为不变、result.json 新增键不破坏校验器/溯源验证器/重放工具。user-guide 判读两句=文档面随 R135 验收（无代码单元，同 R112 先例）；真机轮降级判据（发射逐次授权+用户在场）见 requirements 两条目验收节——实锤汇报后是否进修复轮由用户裁决。）

> 〔**B75 对抗修复注（2026-11-02，批间门）**：①execute_scenario/execute_gb42590_protocol 透传按鸭子判据收窄（仅 hasattr(backend, "last_tx_stats")=b210 传 log、log 为 None 不传关键字——SimBackend.start_tx 无该参数；Ruling 在 tracker B75 节）②attach_tx_stats 落盘判据=「恰好四键」（多键/缺键→null 如实，不把半截数据当好数据）③attach_tx_stats 增异常轮兜底调用点（run_demo._execute_pipeline except 分支经 state["run_dir"]——对抗 C1：manage_run 对 execute 异常重抛致收尾段不可达，失败轮恰是最需诊断的轮）④R136 汇总行仅正常收尾轮（异常轮=逐块行+partial 落盘承载）〕

- **attach_tx_stats** [L0|新增]
  - 职责：run_demo 收尾把发射统计落进 result.json：读回 run_dir/result.json（payload 非 dict→放弃）；取 backend 的 `last_tx_stats`——dict 且四键齐（samples_sent/blocks/underruns/invalid_zeroed）→原样写顶层 `tx_stats` 键；None/缺属性/非 dict（sim、未发射、replay）→写 null（**键恒在**，replay/测试可统一断言）；重 dump 排版对齐 finalize（indent=2、ensure_ascii=False，_attach_traceability 同手法）。读回或补写任一失败→run.log 留一条 WARN（append_run_log 合法字面量）后放弃、**绝不抛**（观察面不得反杀已完成的运行；失败留痕使"键缺失≠sim-null"可区分）。
  - 签名意图：输入: run_record（run_dir/result.json 路径来源）+backend 实例（或经 state 携带——真值在代码，意图=拿得到 last_tx_stats 与 result 路径）/ 输出: result.json 顶层 `tx_stats`（b210=dict 四字段原样；sim/未发射=null）/ 错误: 不抛——IO/解析失败→WARN+放弃。
  - 调用方：run_demo（收尾段，与 _attach_traceability/_attach_scenario_result 同段）
  - tested 策略：自有单测
  - 核验命令：测试: tests/run_demo tx_stats 族（继承 R135 验收：sim 轮 null/假后端 dict 四字段逐项/坏 result.json 容错不抛）
- **write_b210_tx_stream** [L0|改造]
  - 职责（改造后目标态）：既有流写语义全部不变（for block 按 chunk 切片 send、sent<len 计欠载、累计超限抛 BackendError、返回四字段 stats）。三面新增：①**逐块记录**（R136）——可选 log 回调在场时每 send 后记一条（块序/请求样本数/sent 数；sent<请求标 underrun）+收尾汇总一条（四字段），level 恒 "WARN"（append_run_log 合法字面量，写 "WARNING" 会被归一+level_rejected 不重蹈）；log 缺省 None=零记录零扰动（既有调用方行为不变）；log 回调自身异常吞掉不扰主流程（记录失败=丢一条日志，不得影响发射）。②**异常统计挂载**（R135）——流写中抛出（欠载超限 BackendError 等）前把已累计 {samples_sent, blocks, underruns, invalid_zeroed} 挂异常对象（partial_tx_stats 属性或等价通道），供上层留痕。③逐块记录与返回 stats 同源一份计数（观察与返回不两算）。④**numpy 快速路径**（授权轮② 2026-11-18 补记·fn-review 审计处置）：句柄能力位 accepts_numpy=True 且块为 numpy 复数 dtype 数组（dtype.kind=='c'）时整块切片直送 send（跳过逐样本规整——56MHz fc32 宽带喂速使能件：逐样本 ~3M 样本/s 持续欠载断流）；非 numpy/非复数 dtype 走既有逐样本路径语义逐字不变（invalid_zeroed 如实计；快速路径输入已是复数数组，规整零命中恒 0）。numpy 为库级声明依赖（fn_work/requirements.txt）——模块顶部 import 属既定事实，源 docstring"纯 Python 环境降级"宣称的勘正随 R170 代码面承载。
  - 签名意图：输入: stream+iq_blocks（既有）+可选 log 回调（None）+stream_handle 能力位 accepts_numpy 可选（缺省 False=逐样本路径）/ 输出: stats dict（既有四字段）/ 错误: 欠载超限→BackendError 携 partial_tx_stats；log 回调异常不外溢。
  - 调用方：B210Backend.start_tx
  - tested 策略：自有单测
  - 核验命令：测试: tests/open_b210_backend write_b210_tx_stream 族（继承 R136 验收：假流逐块三元组+汇总+sent<请求 WARN 必现+log 缺省行为不变；继承 R135 异常挂载用例）
- **B210Backend.start_tx** [L0|改造]
  - 职责（改造后目标态）：既有语义不变（调 write_b210_tx_stream→self.last_tx_stats=stats→返回 stats；effects 忽略 WARN 沿旧）。两新增：①**log 透传**（R136）——签名加可选 log 回调（缺省 None），原样传流写层；②**异常兜底**（R135）——流写抛错时若异常携带 partial_tx_stats→self.last_tx_stats=partial 后**原样重抛**（异常路径也留已发部分统计——现状恰在最需诊断的场景丢数据）；异常不带属性则 last_tx_stats 保持 None 如实。
  - 签名意图：输入: iq_blocks（既有）+可选 log 回调（None）/ 输出: stats dict（既有）/ 错误: 流写异常原样重抛（last_tx_stats 已尽力留痕）。
  - 调用方：execute_scenario, execute_gb42590_protocol, run_leakage_calibration（后者不传 log=行为不变，演进轮⑥范围外入口）
  - tested 策略：自有单测
  - 核验命令：测试: tests/open_b210_backend start_tx 族（继承 R135 验收：假流中途抛→断言 last_tx_stats=partial 且异常类型不变）
- **execute_scenario** [L0|改造]
  - 职责：distance 路径 start_tx 调用点把 ctx["log"]（缺省 None，兼容直调/测试无 ctx）传给 start_tx——一行透传，其余编排零改动。
  - 签名意图：沿既有 / 错误: 沿既有
  - 调用方：run_demo
  - tested 策略：上游覆盖: run_demo
  - 核验命令：上游覆盖: run_demo（继承 R135 验收：e2e sim 轮 result.json tx_stats=null 断言+全量回归绿）
- **execute_gb42590_protocol** [L0|改造]
  - 职责：gb 路径 start_tx 调用点同款传 ctx["log"]（缺省 None）；其余零改动。
  - 签名意图：沿既有 / 错误: 沿既有
  - 调用方：execute_scenario（缺省分派）
  - tested 策略：上游覆盖: run_demo
  - 核验命令：上游覆盖: run_demo


## 功能块 run_power_ladder（改造承载：每档发射钩子）+ execute_gb42590_protocol + execute_scenario（改造承载：每档重发与时长接线）← R137, R138（域三十一，2026-11-02 fn-divide）

（域三十一：真机实锤（实施-B75真机实锤-20261102.txt）——tx_stats={4096,1,0,0} 零欠载，发送链完好、缺口=编排层整轮仅一段 4ms 波形、六档阶梯 3.7s DAC 无流；duration_s 旋钮断线（仅 sweep 消费、五类静默丢弃）。用户裁决方案 A=每档重发：gb 与 distance 两路径档循环内每可达档**先增益后发射**（与现有次序同构零新并发；B210 流重复突发=start→send→end 设计内已测语义）；每档波形经 R138 接线覆盖驻留时长；SimBackend 零代码改动（重复 start_tx 隐式重开在案）——环回块布局随新语义（每档一块），sim_delivery ⑤b（首块 vs 其余 +20dB）/N3 两条断言随新语义如实改写（强度不降前提更新：形态=各档环回块 vs 窗内底噪）。非功能：每档 power_step 间隔仍 ≤1.2×dwell_s（R98 沿用）；每档主线程 start_tx 与 b210 采集线程并发=TX/RX 独立流、join/急停次序不变。R135/R136 观察面（tx_stats/逐块/汇总/异常兜底）全部沿用零改——blocks=档数即新判读。数据/文档面随验收：11 内置场景（B76 勘正：立项估 14 系误计） duration_s 行清理（历史误用，缺省=dwell_s 满档接管）+手册 duration_s 语义两句（首次承诺）。真机轮降级判据五件见 requirements R137 验收节。）

- **run_power_ladder** [L0|改造]
  - 职责（改造后目标态）：既有阶梯语义全部不变（逐档 set_channel_attenuation→power_step 事件→dwell_cb/dwell→failure_cb 早停）。唯一新增：可选 `rung_tx_cb` 回调（缺省 None=既有调用方行为零变），每档在 set_channel_attenuation 之后、power_step 事件之前调用一次（发射=档内动作先于事件盖戳，事件时序即"该档发射中"）；回调异常原样透传（停发射兜底归编排层既有 finally/stop_transmit_safely 链）。
  - 签名意图：输入: 既有参数+可选 rung_tx_cb（Callable[[], dict]|None） / 输出: 既有阶梯结果（事件/返回结构不变） / 错误: 沿既有；rung_tx_cb 异常透传。
  - 调用方：execute_gb42590_protocol（distance 不走 ladder，由 _run_distance 同构实现）
  - tested 策略：自有单测
  - 核验命令：测试: tests/run_power_ladder（继承 R137 验收：rung_tx_cb 每档调用且次序=set 后事件前/缺省 None 既有 77 用例零回归/节奏 ≤1.2×dwell）
- **execute_gb42590_protocol** [L0|改造]
  - 职责（改造后目标态）：**移除开场单次 start_tx**（现 :726-730 段）——iq 仍合成一次（波形与档无关，功率由每档增益承担）；构造 `rung_tx_cb = lambda: start_tx([iq], **tx_kwargs)`（鸭子判据透传 ctx["log"] 沿用域三十口径）传入 run_power_ladder；tap 装配保持（首档发射发生在装配后=窗覆盖每档）；tap_kit close/停发射收尾次序（R98）不变。
  - 签名意图：沿既有 / 错误: 沿既有（每档发射异常经 rung_tx_cb 透传→编排层停发射链）。
  - 调用方：execute_scenario（缺省分派）
  - tested 策略：上游覆盖: run_demo（sim 轮每档环回块新判据族）
  - 核验命令：上游覆盖: run_demo（继承 R137 验收①：每档环回块在窗+改写后 ⑤b/N3 绿+全量回归）
- **_assemble_distance_tx_window** [L1|改造]
  - 职责（改造后目标态）：**移除装配期 start_tx（现 :297）**——iq 合成后经返回值供档循环（返回值由 (tap_kit, backend) 扩为三元组含 iq/发射 kwargs——结构性签名变化经本块申报）；tap 装配与装配期保底 tick（I-1）保留；白名单/replay 拒语义不变（白名单外仍不合成不发射，返回 iq=None 供调用方跳过）。
  - 签名意图：输入: ctx+scenario / 输出: (tap_kit, backend, tx_payload|None)——tx_payload 含 iq 与鸭子判据发射 kwargs / 错误: 合成域错误沿既有（ProtocolError/StyleError 发射前透传）。
  - 调用方：execute_scenario
  - tested 策略：上游覆盖: execute_scenario（distance E2E 改写承载）
  - 核验命令：上游覆盖: run_demo（继承 R137：distance 轮每档发射+既有 distance 判据族）
- **_run_distance** [L1|改造]
  - 职责（改造后目标态）：每可达档在 set_channel_attenuation 之后、dwell_cb tick 之前插 `start_tx([iq], **tx_kwargs)`（tx_payload 来自装配返回值；无 payload=白名单外零发射沿旧）；档循环 try/finally 停发射/close 次序（R98）不变。
  - 签名意图：沿既有（内部插发射） / 错误: 每档发射异常→既有透传链（先停发射再透传）。
  - 调用方：execute_scenario
  - tested 策略：上游覆盖: execute_scenario
  - 核验命令：上游覆盖: run_demo（继承 R137：distance 每档发射判据）
- **execute_scenario** [L0|改造]
  - 职责（改造后目标态）：distance 分派接线装配三元组（tx_payload 传入 _run_distance）；gb 分派零改（改造在 execute_gb42590_protocol 内）；其余类型分派零改。
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：run_demo
  - tested 策略：上游覆盖: run_demo
  - 核验命令：上游覆盖: run_demo
- **_build_style_params** [L1|改造]
  - 职责（改造后目标态）：既有构参不变（别名归一/白名单直传/GB 三口径/params 嵌套合并）；新增：合成参数未显式携带 n_samples 时调 resolve_tx_n_samples 解析（显式 n_samples>显式 duration_s×fs>dwell_s×fs）并把结果注入 params["n_samples"]（覆盖配方缺省——synthesize_style 合并机制 {**defaults, **params} 显式优先）；显式 duration_s 场景同步换算注入（n_samples=round(duration_s×fs)）。
  - 签名意图：输入: scenario / 输出: (canonical, params 含解析后 n_samples) / 错误: 解析越上限 ValueError（发射前，经 ProtocolError 域或直抛按实现就近）。
  - 调用方：execute_gb42590_protocol, execute_scenario（distance 装配经 import 共用）
  - tested 策略：自有单测
  - 核验命令：测试: tests/execute_gb42590_protocol（继承 R138 验收：优先级三档+六类定长+上限拒绝）
- **resolve_tx_n_samples** [L2|新增]
  - 职责：发射时长旋钮解析（单一转变）：输入场景时长三源（n_samples/duration_s/dwell_s）+fs，按优先级**显式 n_samples > round(显式 duration_s×fs) > round(dwell_s×fs)**输出样本数；输出 >2²⁶ → ValueError（防病态时长内存炸，与 make_spectrogram 帧上限同量级）；三源全无 → None（调用方回落配方缺省）。
  - 签名意图：输入: n_samples|None, duration_s|None, dwell_s|None, fs>0 / 输出: int|None / 错误: fs 非正/解析结果>2²⁶ → ValueError。
  - 调用方: _build_style_params
  - tested 策略：自有单测
  - 核验命令：测试: tests/execute_gb42590_protocol（三档逐档+全无回落+上限拒）
- **gen_sweep** [L0|改造]
  - 职责（改造后目标态）：新增 n_samples 形参（显式样本数直接定长——六类生成器统一口径）；duration_s 形参兼容保留（仅当 n_samples 未给时 n_per=round(duration_s×fs)，既有调用方零断）；两者都给 n_samples 优先。
  - 签名意图：输入: 既有+可选 n_samples / 输出: 既有 (samples, meta) / 错误: 沿既有域校验。
  - 调用方：synthesize_style（配方分派）
  - tested 策略：自有单测
  - 核验命令：测试: tests/synthesize_style 或 tests/switch_style（继承 R138：n_samples 定长/duration_s 兼容/双给优先级）


## 功能块 capture_monitor_spectrum（改造承载：轴绑定真实采样率）← R139（域三十二，2026-11-05 fn-divide）

（域三十二：监测 RX 恒 LO=场景频率/fs 落后端缺省 1MHz，仅真实覆盖中心 ±0.5MHz；监测谱轴却按 56MHz 两段计划标注且换段只轮转标签不调谐——sim 与全部 48 真机轮同款错标（2450.1 音调被标到 2433.58/2472.49 双影）。用户裁决方案 B 窄带如实：轴绑定后端真实采样率、带宽不足收窄为实际窗并声明；旧多段轮转标签分支**删除**（其错标根源；未来真宽带分段（方案 C）需配套段间真调谐另立轮，范围外在册）；历史错误轴数据不重标不迁移（可重采）。影响面在案：sim_delivery 交窗族/R58/R105/lookup_jsr/curves 零耦合；适配面=capture/enforce 测试族+report 频点墙（随数据自动变）+手册两句+限制 17 收口；replay 轴沿现状（backend 无 sample_rate 属性时如实不推断）。真机降级判据=音调标签落 2450.1±1 bin、双影消失（直调 +62.1dB 互证在案）。）

- **capture_monitor_spectrum** [L0|改造]
  - 职责（改造后目标态）：块级 FFT 谱产出行语义不变（bins [{'freq_mhz','power_db'}] 升频序+功率口径），**轴生成改造**：bin 频点=LO+fftshift(fftfreq(nfft, 1/真实 fs))（device_bw 参数语义变为"真实采集带宽"——由调用方注入 backend 真值，缺省不再落 56 假值：无注入时缺省行为=沿单段+按注入带宽，宁可显式也不谎标）；收窄段（span<fs 时）等比缩放沿既有收窄末段手法；plan/首块 meta 附 bandwidth_narrowed limited 声明（含实际窗 [lo',hi'] 与 target_band 原值）。
  - 签名意图：输入: 既有 chunk 流+monitor 参数（device_bw_mhz 语义=真实 fs/1e6；新增 center 来源沿 band 计划） / 输出: bins 行（freq_mhz 全部落于真实窗内）+plan meta 含收窄声明 / 错误: 沿既有参数校验。
  - 调用方：record_run_streams
  - tested 策略：自有单测
  - 核验命令：测试: tests/capture_monitor_spectrum（继承 R139 验收：单窗轴值域=中心±fs/2 步长 fs/nfft/收窄声明/fs≥带宽单段零回归/两文件轴断言族随新语义改写）
- **enforce_bandwidth_limit** [L1|改造]
  - 职责（改造后目标态）：计划器语义扩展——**新增 center_mhz 入参（结构性签名变化经本块申报）**；带宽足够（band 宽≤device_bw）→单段计划沿既有；**带宽不足（band 宽>device_bw）→旧多段轮转分支删除，改为收窄单窗** [max(lo, center−bw/2), min(hi, center+bw/2)]+limited=True+note=bandwidth_narrowed（附 target 原带/实际窗/中心）；参数校验沿既有（center 缺省=band 中心，兼容既有单段调用）。
  - 签名意图：输入: band+device_bw_mhz+freq_range（既有）+center_mhz|None / 输出: 计划（单段或收窄单段；不再产出多段） / 错误: 沿既有。
  - 调用方：capture_monitor_spectrum
  - tested 策略：自有单测
  - 核验命令：测试: tests/capture_monitor_spectrum（test_enforce_bandwidth_limit 轴断言族随新语义改写：83.5@fs1MHz→收窄 [2449.5,2450.5]、fs≥带宽→单段零回归）
- **record_run_streams** [L1|改造]
  - 职责（改造后目标态）：既有录制/采集语义零变；monitor_params 组装处（:663-665 调 capture 前）注入 backend 真实采集参数：device_bw_mhz=backend.sample_rate/1e6、center_mhz=backend.freq_hz/1e6（backend 无该属性（replay/鸭子缺）→不注入，capture 沿缺省单段=现状如实〔B77 批间勘正（M-2）：缺省轴形态实为'整带单段'（device_bw 未注入按 target_band 宽），与旧 56 两段不同——'沿现状'措辞以'不注入不推断'语义为准，形态变化如实（user-guide 限制 17 已载新缺省）〕）；注入值经 monitor_params 显式键优先级**低于**场景显式 monitor.device_bw_mhz（用户显式覆盖胜——但显式值>真实 fs 时按 capture 语义如实标注该窗并在 plan 声明，不谎标）。
  - 签名意图：输入: 既有+state 携 backend / 输出: monitor_params 含真实采集参数（可被场景显式键覆盖） / 错误: 沿既有。
  - 调用方：run_demo（经 ctx 监测参数流）
  - tested 策略：上游覆盖: run_demo（sim 轮 e2e monitor.csv 轴实测承载）
  - 核验命令：上游覆盖: run_demo（继承 R139 验收①：sim 轮轴=场景中心±fs/2 单段 1024 点步长 fs/1024）

## 功能块 predict_style + train_classifier（改造承载：识别链三修复）← R140, R141, R142（域三十三，2026-11-06 fn-divide）

（域三十三：立项根因=真机识别 1/3 实为 0/3 假命中三层机制全实证（部署 _from_sigmf 只吃 blk0 底噪/时均谱 sweep↔chirp 同构/存量真机 30 条 label 与内容脱节）——详见 requirements 域三十三题源注。改造三件全部集中在既有识别链顶层：**R140 取数断层修复**（_from_sigmf 单点——blk0→全块依块序拼接；_from_dataset_query 经其复用自然继承；sim 单块录音全块=首块行为零变化；训练侧 _read_cf32 本就整文件直读，改造后部署与训练取数口径对齐）；**R141 拒识契约**（_predict_one 在④谱图后⑤分类分流前插前置分支——无发射段录音如实拒识，不冒充七类；no_signal 状态沿 _fail 族形状（与 bad_iq/no_iq/short_iq 同列），recognized=False 既有语义——AI 页/infer_style_entry 透传链零改；规则路/模板路统一生效；判据下探新叶 _emission_absent 纯函数）；**R142 联合特征**（谱+轨迹拼接向量破解时均谱同构——改动面=训练 _scoped_profile+部署 _predict_one 两处代码，评测侧经 make_predict_style_callbacks 回调继承模板匹配、**特征抽取经 view_cv_evaluation 与训练侧同源**〔B79 批间门 C1/F1 勘正 2026-11-06：原文'自动继承零改'不成立——make_predict_style_callbacks 只承载模板匹配从不承载特征抽取，view_cv 本地 _scoped_profile 副本曾致联合特征未进 CV 路径（'逐位相同'系旁路产物）；修复=本地副本上提消除、import train_classifier._scoped_profile 一处实现三处消费（训练/评测/部署），修复后 CV 全程联合特征 57 次调用、macro_f1 真基线 0.9740807715491259（联合口径下实测）〕；spectral_template_match 纯欧氏零改（向量变长自动兼容）；旧模型纯谱模板 vs 新特征维度不匹配 → 既有 ValueError 回退规则路链如实 note 承载（重训后即匹配），不新增错误类型。实现辅助在册：复用 _signal_features/_extract_gate_segments/_fail/_scoped_profile 既有机制+前沿技术 §4.1 文献先例（AMTIDIN 检测+分类一体=R141、JSR-GFNet 双流融合=R142 轻量同构）。交付物 R143/R144/R145 见下节。）

- **_from_sigmf** [L1|改造]
  - 职责（改造后目标态）：SigMF meta 路径 → 全块 IQ：read_sigmf_timeline 解析校验全套沿用（datatype/num_samples/captures 时间轴），**全部块的 samples 依块序拼接**（空 samples 块跳过不计序）为单一 complex128 一维数组；摘要后缀从 `#blk0[n]` 改为如实反映多块口径（含块数与总样本数）；读错误→bad_iq、空录制→no_iq 既有语义不变（不抛）。sim 单块录音：全块=首块，行为与摘要实质零变化。
  - 签名意图：输入: meta_path / 输出: (全块拼接 IQ complex128 一维, 摘要含块数, None|失败结果) / 错误: 沿既有（bad_iq/no_iq 状态不抛）。
  - 调用方：_acquire_iq（_from_dataset_query 经其复用自然继承）
  - tested 策略：上游覆盖: predict_style（多块 SigMF 构造用例：发射段在非首块——识别吃全块）
  - 核验命令：上游覆盖: predict_style（继承 R140 验收①构造用例+②a 级复核 tone 转对/chirp 机制变对）
- **_emission_absent** [L1|新增]
  - 职责：发射段存在性判据纯函数（单一转变）：消费 _signal_features 产物 feats（门控/能量/结构键），判定录音**不存在可识别发射段**——判据构成=门控维度（无有效 on 段：duty_on≈0 或门控全关）或能量维度（pwr_sum/spec_span 落底噪级——阈值常量沿 _DEGENERATE_* 同族量级实现定标；验收锚=a 级复核 B71 sweep 条 0/350 块拒识承载）；True=应拒识（no_signal）。〔快速通道·Ruling·二次改写 2026-11-07（B81 批间门对抗 C-1）：判据终态=**块级能量动态双闸**（65536 样本/块 max−median<5dB AND 平均功率<1e-6→拒）——首版 env_cv 双闸对 B81 真实链路数据不可分实证（30/30 误拒：env_cv 主驱动=幅度比非占比，纯底噪 0.601 vs 新数据最低 0.625）；标定表与 B81 形态回归锁见 _emission_absent.py docstring+测试；首版 Ruling 存档：判据构成改写为"包络平稳 env_cv<1.0 **AND** 全段平均功率<1e-6"——原文两维度被 B71 三条实测推翻（真机环境谱时均起伏 13.79dB 与 chirp 时均平台 13.24dB 同值；门控 duty_on 被环境尖峰劫持 0.001–0.015 三条不可分）；env_cv=物理指纹（纯底噪 0.601≈Rayleigh 0.523 vs 最低占比发射 1.473）；标定表与已知限界（连续平稳弱信号拒识如实）见 _emission_absent.py docstring；Ruling 行=batches 变更记录+tracker〕
  - 签名意图：输入: iq（全段 complex 一维——块级动态数据源）+feats dict（13 键契约，消费 pwr_sum） / 输出: bool / 错误: 缺键 KeyError 自然抛；iq 空 ValueError。〔签名两轮微调·Ruling 在案：首版 feats+nfft→B78 feats+n_samples（长度归一）→B81 C-1 终态 iq+feats（块级维度数据源）〕
  - 调用方：_predict_one
  - tested 策略：自有单测（全底噪合成 feats→True；含发射段 feats→False 负向断言）
  - 核验命令：测试: tests/predict_style（继承 R141 验收①拒识正负用例）
- **_predict_one** [L1|改造]
  - 职责（改造后目标态）：既有①②③④分流链与产物行结构不变；**新增前置拒识**（R141）：④谱图成功后、⑤分类分流前调 _signal_features(iq, spec) 全段特征（该次调用产物供⑤模板路门控判据与非 gated scope 复用〔B78 对抗 F1 勘正 2026-11-06：非 gated 时 feats_scope=feats 真复用；gated 时 scope=on 段拼接系不同输入按路重算；规则路 _classify_dummy 内部计算为 B47 既有结构〕），_emission_absent(feats) 为 True → 返回 `_fail("no_signal", "不可识别（无信号）：录音中未检出可识别发射段", summary)`（沿 _fail 族；recognized=False 既有透传）；**模板路特征构造改造**（R142）：scope 谱 dB 时间平均谱向量（L415 现口径）→ 经 shared build_joint_feature 出联合向量传入 _template_classify（维度与重训后模板同构；旧模型纯谱模板维度不匹配 → 既有 ValueError 回退规则路+note 链承载）；其余分流（规则路 _classify_dummy/回退分支/裸模型 note/gated 三键/零能量退化钳）全部零变。
  - 签名意图：沿既有（单源推理编排）/ 错误: 沿既有（一切失败转 status 不抛）。
  - 调用方：predict_style
  - tested 策略：上游覆盖: predict_style
  - 核验命令：上游覆盖: predict_style（继承 R141 验收①+②sweep 条拒识/R142 验收①构造对判别+旧模型回退 note）
- **_scoped_profile** [L1|改造]
  - 职责（改造后目标态）：门控感知 scope 骨架完全不变（duty_on 判据/_extract_gate_segments 取段/最长单段判据/全段兜底——与部署 _predict_one 同型防错位）；**返回值口径改造**（R142）：scope 谱的 dB 时间平均谱向量 → 经 shared build_joint_feature 输出**联合特征向量**（谱+轨迹拼接）；产物模板维度=谱长+轨迹键数（train_classifier local 类均值模板随新口径同步，nfft//2+1+轨迹键数）。
  - 签名意图：输入: iq, spec, nfft（沿既有）/ 输出: 联合特征向量（一维 float）/ 错误: 沿既有。
  - 调用方：train_classifier
  - tested 策略：上游覆盖: train_classifier（训练产物模板维度断言随新口径改写）
  - 核验命令：上游覆盖: train_classifier（继承 R142 验收①构造对判别+③sim CV 不倒退）
- **_signal_features** [L2|改造]
  - 职责（改造后目标态）：13 键特征产物与键集**完全不变**（既有特征测试族零回归）；内部轨迹计算段（peak_bins/sweep_range/reversals 三行）改调 shared build_track_scalars（消重复——规则路特征与联合特征同源一份轨迹口径）；其余键（centroid/bandwidth_3db/ripple20/env_cv/duty/gate 族）计算不动。
  - 签名意图：沿既有（产物 13 键零变）/ 错误: 沿既有。
  - 调用方：_classify_dummy, _predict_one, train_classifier._scoped_profile（import 复用既有）
  - tested 策略：上游覆盖: predict_style（既有特征测试族零回归承载）
  - 核验命令：上游覆盖: predict_style

## 文档/数据/过程交付物（无代码单元）·真机识别修复轮 ← R143, R144, R145（域三十三，2026-11-06 fn-divide）

- **R143**：坏样本删除（复核后清场）——**前置顺序约束：R140/R141 a 级复核（B71 三条存量实测：tone 转对/chirp 机制变对/sweep 拒识）完成落档后方可执行**；动作=index.json 移除 31 条 B210Backend 条目（30 条 TX 修复前+B71 sweep runs/20261029-182148；B71 tone/chirp 两条复核后随删——用户口径"坏样本直接删"）+对应 runs 录音目录清理，经 index_dataset 既有面承载；验收=前后对账（B210Backend 条目 33→0、索引总数 201→168 逐条清单落档实施注记）+删除后训练 query 零坏样本断言。同 R126 数据交付物先例。
- **R144**：TX 修复后真机采集 30 条——数据面补 3 个 record 场景 yaml（bandlimited_noise/partial_band/pulse，参数口径抄 b71_rec_* 族：fs 1MHz/freq 2450MHz/record_max_blocks 350）；现场采集 sweep/tone/chirp 各 6+其余三类各 4（经 execute_scenario/record_run_streams/index_dataset 既有面；发射逐次授权+用户在场守急停+BOOT 物理配合归用户——B 组纪律沿用）；held-out 10 条（每类 2〔B81 实施取整勘正：实配 sweep 3/tone 2/chirp 2/其余各 1——Ruling 在 batches〕）显式清单登记+与训练 query 零交集断言；验收=采集清单对账（各类 6/6/6/4/4/4）+每条发射可见性抽验（分块能量高于中位+6dB 块数>0——grill 轮实测口径）。同 R130 先例。
- **R145**：重训+三级终验证据落档——训练集=新采 20 真机+sim 57（既有条族）经 train_classifier 既有面重训（local 模板路，特征随 R142 联合口径）；三级判据：a 级=B71 三条复核（先于 R143 删除执行，证据=R140/R141 验收注记）、b 级=held-out 10 条命中率表（predict_style 批量逐条对照 truth——≥7/10 且 sweep/tone/chirp 各≥1 中，数字只引实测）、c 级=grouped_cv_evaluate sim CV Macro-F1 不低于改前基线+全量回归绿；证据落档 fn_docs/实施-*识别修复*.txt。同 R126/R130 先例。

### 域三十四：操控台列表分页与搜索（2026-11-07 fn-divide·演进轮⑩；R146–R150 五条 P0）

（域三十四：用户痛点"UI 数据过多占空间"+代码盘点（281 run 目录全量返回/87 卡全渲染/报告页下拉 281 项）。**落点决策（divide 定桩）**：R146 走**服务端分页**（/api/runs 全量 281 目录名是唯一服务端痛点——端点改造一处四处受益）；R149/R150 走**前端分页**（数据页/对比区的可回放集 87 条已全量在客户端、browse API 响应形状零变——服务端分页对已到达数据零收益，翻页零延迟）；R147/R148 消费 R146 端点（fetch 改分页参数）；搜索框统一防抖 300ms+子串匹配（运行页/报告页走服务端 q=；数据页/对比区本地过滤——数据在客户端）。翻页控件各页区内嵌实现（先例：dataset_area/emc_area 内嵌 JS 同款；若实现期复制面过大上提 shared 回本阶段快速通道）。既有 e2e 用例随新行为如实改写（非放松）；fn-review I-1/I-2（_emission_absent 规格链滞后/收口账本漂移）随首个批间门轻量对账处置（Ruling 在 batches 立项行在案）。）

## 功能块 create_console_app + 四页区（改造承载：列表分页与搜索）← R146, R147, R148, R149, R150（域三十四，2026-11-07 fn-divide；R148/R150 承载经两次快速通道勘正——矩阵行为准，详情块已随注）

- **create_console_app** [L0|改造]
  - 职责（改造后目标态）：既有全部端点与装配零变；**/api/runs list_runs 扩展**——新增可选查询参数 limit（缺省 20，域 [1,200]，越界/非整数 400 AppError field=limit）、offset（缺省 0，负数 400 field=offset）、q（可选，run_id 子串匹配·目录名原样大小写敏感）；响应五键 {"runs": 本页, "count": 本页条数, "total": 过滤后总数, "offset": 回显}——**count 语义变更注记**（旧=全量总数→新=本页条数，total 承载全量；旧全量行为废除，仓内消费方三处全随 R147/R148 改造+R146 用例锚定，limit=200 为显式大批量逃生口）；排序保持目录名倒序。
  - 签名意图：输入: 既有+limit/offset/q 查询参数 / 输出: 分页响应五键 / 错误: 参数越界 400 AppError field 指名；report_root 不存在/不可读沿既有。
  - 调用方：render_console_pages（运行页）/report_view_area（报告页）/e2e
  - tested 策略：自有单测（tests/serve_console 既有文件扩展——缺省分页/翻页一致性拼接/q 过滤/越界 400 三族/count-total 语义）
  - 核验命令：测试: tests/serve_console（继承 R146 验收①参数族）
- **render_console_pages** [L0|改造]
  - 职责（改造后目标态）：运行页 runs 列表消费改分页——加载"最近一页"（fetch /api/runs 缺省即 20）；列表底部上一页/下一页控件（offset±limit，首页/末页禁用态）+总数行"第 x–y 条 / 共 N 条"；列表上方搜索框（输入 300ms 防抖 fetch q=+offset 归零；清空恢复全量第一页）；轮询/WS 刷新重取当前页（offset 保持）；其余页区与既有逻辑零变。
  - 签名意图：沿既有（纯前端 JS 改造）/ 错误: fetch 失败沿既有 disconnected 口径。
  - 调用方：serve_console 页面装配
  - tested 策略：上游覆盖: e2e（卡行数≤20+翻页+搜索收窄+清空恢复）
  - 核验命令：上游覆盖: e2e（继承 R147 验收）
- **report_view_area** [L0|改造]
  - 职责（改造后目标态）：〔快速通道·B83 勘正：原"select 收窄"系误认（报告页无 select——清单本体=run_list_area 表格区）；本函数实际改动=**无 ?run= 重复写 #run-list 的链接列表分支移除**（被表格覆盖的历史重复写者），?run= 钻取主路径零变。〕
  - 签名意图：沿既有 / 错误: fetch 失败沿既有。
  - 调用方：serve_run_artifacts（报告页装配）
  - tested 策略：上游覆盖: e2e（选项数≤20+搜索命中+选中加载零回归）
  - 核验命令：上游覆盖: e2e（继承 R148 验收）
- **dataset_area** [L0|改造]
  - 职责（改造后目标态）：数据页卡片区**前端分页**——可回放集（browse API 响应零变）在客户端切片每页 20 卡+上一页/下一页+总数行；搜索框（样式名/run_id 子串**本地过滤**命中集内翻页）；既有"另有 N 条无录音"footer 语义与文案零变（hidden_count=服务端无录音过滤，分页=可回放集内翻页，两行分开）；既有筛选（R111 可回放过滤/R117 错误上屏）零变。
  - 签名意图：沿既有（browse_dataset_library API 零改）/ 错误: 沿既有。
  - 调用方：browse_dataset_library（页面装配）
  - tested 策略：上游覆盖: e2e（≤20 卡+翻页+搜索+footer 并存）
  - 核验命令：上游覆盖: e2e（继承 R149 验收）
- **comparison_area** [L0|改造]
  - 职责（改造后目标态）：〔快速通道·B83 勘正：原"选卡同款分页"系误认（对比区无独立选卡列表——选卡=R61 表格勾选同页协作）；本函数实际改动=**运行集来源改吃持久集 window.__RUN_LIST_CHECKED__**（B83 批间门 F1：跨页勾选全量消费；表格未加载时回落 DOM 勾选 R61 原口径），对比请求/渲染流程零变。〕
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：view_failure_comparison（装配）
  - tested 策略：上游覆盖: e2e（≤20 卡+翻页+搜索+选卡对比零回归）
  - 核验命令：上游覆盖: e2e（继承 R150 验收）

### 域三十五：sim 域识别域分离部署（2026-11-08 fn-divide·演进轮⑪；R151–R155 五条 P0）

（域三十五：题源=user-guide 已知限制 18（B82 域分离训练后 sim 判别退化+规则路 bln 误判 pulse）——详见 requirements 域三十五题源注。**落点决策（divide 定桩）**：①域解析单一真值上提 shared **resolve_domain_model**（五处硬编码模型文件名收编+predict_style/train_classifier 共用——先例 spectral_template_match/build_joint_feature 同型上提）；②R151 域分派**只开 model=None 缺省路径**（显式 model 参数不分派零扰动——R96 SimBackend 鸭子判据同款纪律），backend 缺失/未知→undetermined 不加载任何域模型+note 域未定（真机缺省路径披露不消费；B84 build_report 保守口径同款——B85 实施定桩：加载真机缺省会覆 infer_style_entry 侧 sim 语境 setdefault）〔快速通道·B85 2026-11-09〕（不抛不拒）；③R152 域隔离主承载=train_classifier（query backend 推域→缺省 out_path 域文件+train_meta domain 键+跨域覆写拒绝），五消费点=一行级接线改造（硬编码文件名→resolve_domain_model），真机域文件名与 test_b82_heldout_regression 钉死路径零动；④R153 护栏形态=pulse 首判据内加**带宽甄别**（占空+周期命中且 bandwidth_3db>0.25→不判 pulse、落后续 bln 判据）〔快速通道·B85 2026-11-09：定桩"ripple20≤6.0 谱平坦甄别"被改前基线实证不可分——真 sim pulse 3 条 ripple20=1.048 与 bln 3 条 3.286–3.479 同落 ≤6 区（时均谱把梳状谱抹平=sweep↔chirp 同构同族）；门控段内谱/占空/包络维度逐一重叠不可分；现有 13 键中唯一可分判据=bandwidth_3db（bln 0.5039 vs 真脉冲族 0.023–0.163，阈 0.25 裕度 1.5×/2×，定标数据在常量注释）——块引言④预授权调整程序兑现〕；⑤AI 页 domain 标注经 serve_console/infer_style_entry 结果行透传（前端展示文案随 serve_console 行）。交付物 R154/R155 见下节。）

## 功能块 predict_style + train_classifier（改造承载：域感知分派与域隔离训练）← R151, R152, R153（域三十五，2026-11-08 fn-divide）

- **predict_style** [L0|改造]
  - 职责（改造后目标态）：既有逐源推理编排与产物行结构零变；**新增域感知分派**（R151）：model 参数为 None 时，取当前源的 backend（_from_sigmf/_from_dataset_query 透出，undetermined 同样透出）→ shared resolve_domain_model 得 (domain, model_path) → 按域模型文件加载（文件缺失→沿既有 no_model 口径+note，不阻塞）；结果行增 domain 键（sim/b210 落键；undetermined 不落键由上游语境保留——B85 实现定桩，①d 断言在案）；**显式 model 参数（dict/str）传入时不分派**（批量+None 的裸 IQ 元素沿 R32 短 note 路——B85 批间门 F1 修复+⑤c 回归锁）——加载与推理路径与改前逐位同（零扰动断言承载）。
  - 签名意图：输入: 沿既有（iq_source, model=None, nfft…）/ 输出: 产物行增 domain / 错误: 沿既有（一切失败转 status 不抛）。
  - 调用方：run_demo 识别链/infer_style_entry/AI 页
  - tested 策略：自有单测扩展（tests/predict_style：域分派族——sim 源→sim 域模型/B210 源→真机模型/显式 model 零扰动/backend 缺失 undetermined+note）
  - 核验命令：测试: pytest tests/predict_style（继承 R151 验收①②）
  - 限界登记（B85 批间门 F3）：query dict 直调在真实盘布局下不可达——R140 既有双锚矛盾（缺省索引锚相对仓库根 vs 条目 path 相对 fn_work）两 cwd 各错一头；生产主链经 infer_style_entry 注入绝对锚+str 直给路承载（对抗 F14 AI 页全链实证）；锚语义统一属 R140 面另立轮
- **_from_sigmf** [L1|改造]
  - 职责（改造后目标态）：R140 全块拼接口径与错误语义零变；**补读 SigMF global jam:backend**（read_sigmf_timeline 不透出该键——meta 文件重读一次 global 直取，小写形 sim/b210）随返回值透出（无该键→None）。
  - 签名意图：输入: meta_path / 输出: (IQ, 摘要, backend|None, None|失败) / 错误: 沿既有（bad_iq/no_iq 不抛）。
  - 调用方：_acquire_iq
  - tested 策略：上游覆盖: predict_style（含/不含 jam:backend 两形用例）
  - 核验命令：上游覆盖: predict_style（继承 R151 验收①）
- **_from_dataset_query** [L1|改造]
  - 职责（改造后目标态）：既有 query 遍历与逐源产出零变；每条 entry 的 backend 字段直取随返回值透出（缺字段→None）。
  - 签名意图：输入: 沿既有 / 输出: 每源附 backend / 错误: 沿既有。
  - 调用方：_acquire_iq
  - tested 策略：上游覆盖: predict_style
  - 核验命令：上游覆盖: predict_style（继承 R151 验收①）
- **_predict_one** [L1|改造]
  - 职责（改造后目标态）：R140/R141/R142 全部既有分流（前置拒识/模板路联合向量/规则路回退/gated 三键）零变；**domain 透传**：入参增可选 domain（predict_style 主函数从 resolve_domain_model 得来传入），产物行原样带出；不透传时行为与改前逐位同（缺省 None→undetermined 带出）。
  - 签名意图：输入: 沿既有+domain 可选 / 输出: 产物行增 domain / 错误: 沿既有。
  - 调用方：predict_style
  - tested 策略：上游覆盖: predict_style
  - 核验命令：上游覆盖: predict_style（继承 R151 验收①②）
- **_rule_decision** [L2|改造]（R153 承载）
  - 职责（改造后目标态）：决策序与其余四类判据（chirp/sweep/tone/pb/bln/composite 兜底）零变；**pulse 首判据加谱平坦护栏**：门控占空+周期性命中 pulse 判据时，加查 ripple20（现有 13 键特征）——ripple20≤6.0（谱平坦，bln 现阈值沿用）则不判 pulse、沿决策序落后续判据（bln 的 ripple20 判据自然承接）；真 pulse 梳状谱 ripple20 大不受护栏影响（双守负例承载；若 sim bln/pulse 语料 ripple20 分布重叠→判据形态调整回快速通道，见块引言④）。
  - 签名意图：输入: feats（13 键契约，消费既有 ripple20）/ 输出: 判定 / 错误: 沿既有。
  - 调用方：_classify_dummy
  - tested 策略：上游覆盖: predict_style（正：sim bln 3 条规则路翻正；负：sim pulse 3 条仍判 pulse；零回归：57 sim 族规则路全量对照基线仅 bln 类变化）
  - 核验命令：上游覆盖: predict_style（继承 R153 验收①②③）
- **train_classifier** [L0|改造]（R152 主承载）
  - 职责（改造后目标态）：既有 query 透传/特征（_scoped_profile 联合口径）/local 类均值模板产物结构零变；**域隔离三件**：①缺省 out_path 推导改经 resolve_domain_model——query 含 backend=SimBackend → sim 域文件、B210Backend → 真机域文件（显式 out_path 优先不变；既缺省 fn_work/models/style_classifier.json 的 cwd 相对口径随收编改仓库根锚定，R107 口径）；②产物 train_meta 增 domain 键（按 query backend 推出，无 backend 键→'b210' 缺省注记）；③跨域覆写拒绝：显式 out_path 的域与 query backend 推出的域不一致→ValueError 指名（消息含两域名与路径，不写文件）。
  - 签名意图：输入: 沿既有（query/out_path…）/ 输出: 产物增 train_meta.domain / 错误: 跨域覆写 ValueError（新增）；其余沿既有。
  - 调用方：launch_classifier_training/AI 页训练/CLI
  - tested 策略：自有单测扩展（tests/train_classifier：域推导/跨域拒绝正负/train_meta.domain 断言+真机模型文件前后哈希零变）
  - 核验命令：测试: pytest tests/train_classifier（继承 R152 验收①）
- **launch_classifier_training** [L1|改造]（R152 接线面）
  - 职责（改造后目标态）：既有训练编排零变；缺省 out_path 注入改经 resolve_domain_model 按 query backend 域推导（sim 训练写 sim 文件）；AI 页覆写警示文案按域（"将覆写 sim 域模型"）。
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：create_console_app 训练端点
  - tested 策略：上游覆盖: serve_console e2e（AI 页 sim 训练后真机模型哈希零变）
  - 核验命令：上游覆盖: e2e（继承 R152 验收②）
- **infer_style_entry** [L1|改造]（R152 接线面）
  - 职责（改造后目标态）：既有识别入口编排零变；缺省模型路径解析改经 resolve_domain_model（按入口 query/录音 backend 域解析；实现期若入口无 backend 语境则沿真机域缺省+domain 标注 undetermined——以实际调用面为准，快速通道留注）。
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：run_demo 识别链/AI 页
  - tested 策略：上游覆盖: predict_style 域分派族
  - 核验命令：上游覆盖: predict_style（继承 R151/R152 验收）
- **view_cv_evaluation** [L1|改造]（R152 接线面）
  - 职责（改造后目标态）：既有分组 CV 编排与 _scoped_profile 同源消费零变；缺省模型路径回显改经 resolve_domain_model 按评测 query backend 域解析（sim 评测回显 sim 域文件）；CV 本身逐折自训自评与模型文件解耦的既有语义不变。
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：AI 页评测
  - tested 策略：上游覆盖: view_cv_evaluation 既有用例+域回显断言
  - 核验命令：上游覆盖: pytest tests/view_cv_evaluation（继承 R155 c 级口径）
- **build_report** [L1|改造]（R152 接线面）
  - 职责（改造后目标态）：报告生成零变；识别相关节的模型版本回显经 resolve_domain_model 域解析后的文件（真机域报告零变化承载）。
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：finalize_run 报告链
  - tested 策略：上游覆盖: 既有报告用例零回归
  - 核验命令：上游覆盖: pytest tests/build_report
- **serve_console** [L1|改造]（R152 接线面+domain 标注）
  - 职责（改造后目标态）：既有服务装配零变；AI 页模型路径（识别/训练/评测三端点缺省）改经 resolve_domain_model；识别结果行透传 domain 至前端展示（"域：sim/真机/未定"文案——用户可见域标注）；模型列表展示双域文件（若既有列表经 models 目录枚举则自然继承，实现期核对）。
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：uvicorn 服务入口
  - tested 策略：上游覆盖: serve_console e2e（AI 页识别结果含域标注）
  - 核验命令：上游覆盖: e2e（继承 R151 验收②集成）

## 文档/数据/过程交付物（无代码单元）·sim 域识别域分离轮 ← R154, R155（域三十五，2026-11-08 fn-divide）

- **R154**：sim 域模板训练交付物——确定性抽签 held-out：57 条活 sim 语料（dataset/index.json 口径：sweep 40/tone 4/chirp 4/pulse 3/pb 3/bln 3）按固定种子每类抽 1 共 6 条留出（held-out 清单 JSON 落档 fn_docs/实施-*sim-heldout*，B82 清单先例形态）；训练 51 条经 train_classifier 既有面（R152 改造后：query {'backend':'SimBackend'}+排除 held-out run_id——排除机制沿 B82 index_b82_train.json 构造先例或 query 过滤，实施期按既有面取）；产物落库 fn_work/models/style_classifier_sim.json（labels 六类/n_samples=51/train_meta.domain='sim'）；验收=训练命令实跑+模型文件在位断言+held-out 与训练集零交集断言（B82 test_b82_leak_guard 纪律同构）。同 R126/R145 数据交付物先例。
- **R155**：四级终验证据落档——a 级=sim 存量抽测复核（含 c16 走查 sim sweep→chirp 误判样本翻正——predict_style 逐条对照）；b 级=held-out 6 条逐条识别对照（六类各≥1 命中）；c 级=view_cv_evaluation backend=SimBackend 口径复跑 Macro-F1 不低于 0.9740807715491259；d 级=test_b82_heldout_regression 9/10 回归锁绿+fn-check 全量绿（真机域零回归）。证据落档 fn_docs/实施-*sim域分离*.txt（命令+读数原文，禁转述）；任级不过如实登记不硬凑（域三十三纪律沿用）。同 R145 先例。

### 域三十六：协议级评估链（2026-11-15 fn-divide·演进轮⑫；R156–R160 五条 P0）

（域三十六：落点决策——①读线程基建上提 shared `start_serial_line_reader`（开串口非侵入配方+后台分块读+行队列+停止句柄，两 drive 共用——probe 配方合并；B210 监测线程先例）；②drive 两函数改"生成器消费行队列"（即刻校验/错误先停发射/finally join+close 语义零变——自然耗尽不停发射是刻意口径不得顺手补停）；③R157 分档只开真串口链（sim/replay 口径逐位零变）；④pb 判据面与仪表卡片面各自收敛单函数；⑤R160 真机轮=交付物批。）

## 功能块 drive_nrf24_link + drive_esp32_link（改造承载：帧流读线程接入）+ shared start_serial_line_reader ← R156

- **start_serial_line_reader** [shared|新增]（调用方：drive_nrf24_link, drive_esp32_link）
  - 演进轮⑭ 补注（2026-11-25 B98·结构性快速通道；受益需求 R176）：入队行由 str 改为 str 子类 StampedLine——多一个属性 arrival_ts（该行被读线程读完入队时的主机单调毫秒，即帧到达时刻）；serial_queue_lines 原样透出（仍是 str，相等比较与解析零变），两个链路驱动经 getattr(line, "arrival_ts", None) 取作样本 frame_ts；读线程其余语义零变。〔原因：帧到达时刻只有在读线程入队时才取得到——驱动在取到帧时才构造样本，burst 模式下帧在发射结束后成批取走，以取走时刻充当到达时刻会让 exposed 把所有帧判成未暴露〕限界（B98 批间门处置，对抗审查实测）：到达时刻是上界——戳取在读线程醒来入队之时，常态偏差在数毫秒内；读线程被长持 GIL 的线程压制时偏晚量可达压制时长、相邻两行可能同戳。StampedLine 自 B98 门处置起可 copy／pickle 往返（__getnewargs__）。
  - 职责：串口行流读取基建纯函数（单一真值）：按 probe 非侵入配方开串口（先构造 serial.Serial(baudrate=115200,8N1,timeout=…) 不连口→rts=False/dtr=False→open——防板卡自动复位清计数）→起后台读线程分块读（timeout 逐块+手工切行——readline 无换行挂死防线沿 probe）→行入线程安全队列（界内丢弃策略：队列满丢最旧行+计 drop 计数如实）；返回读取句柄（queue/stop 事件/drop 计数/join）。停止语义=置 stop 事件→线程收尾→join→关串口（关失败吞错不掩盖主错）。sim/合成源（source='lines'）不经过本函数零变。
  - 签名意图：输入: serial_config（port/baud 缺省 115200/read_timeout_s 可选）+max_queue 缺省 / 输出: 句柄 dict（queue, stop_event, dropped, join, port） / 错误: pyserial 缺失/缺 port→LinkError（不停发射沿既有口径）；打开失败原异常上抛。
  - tested 策略：自有单测（合成行源注入线程——帧间隔>消费 tick 不阻塞断言+stop/join 次序+drop 计数；无真串口环境 mock serial 设备层）
  - 核验命令：测试: pytest tests/shared（继承 R156 验收①读线程族）
- **drive_nrf24_link** [L0|改造]
  - 职责（改造后目标态）：serial 源改经 start_serial_line_reader——生成器从行队列消费（queue.get(timeout=tick 级) 无帧不阻塞），帧解析/增量三分类/样本键集（timestamp_ms/link/per_raw/retries/rpd 恰 5 键）/坏帧限停发射/自然耗尽不停发射/finally（join 读线程+关串口）全部语义零变；lines 源路径逐位不变。
  - 签名意图：沿既有（serial_config, ctx）→Iterator[样本 dict] / 错误: 沿既有 LinkError 链。
  - 调用方：run_demo DUT 源两级回落（既有）
  - tested 策略：自有单测扩展（合成串口流：慢帧不阻塞+坏帧停发射+join 次序）
  - 核验命令：测试: pytest tests/drive_nrf24_link（继承 R156 验收①+②sim 零回归）
- **drive_esp32_link** [L0|改造]
  - 职责（改造后目标态）：同款改经 start_serial_line_reader——_sample_from_frame 双口径样本构造/rssi NA 透传/counter_reset_err 词表/finally join+close 语义零变；lines 源逐位不变。
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：run_demo DUT 源回落（既有）
  - tested 策略：自有单测扩展（同款三断言）
  - 核验命令：测试: pytest tests/drive_esp32_link（继承 R156 验收）

## 功能块 run_baseline_check（改造承载：判据窗帧数口径）← R157

- **run_baseline_check** [L0|改造]
  - 职责（改造后目标态）：基线/判据窗按 dut.source 分档——真串口链（nrf24/esp24 语境=nrf24/esp32）帧数口径 min_frames=10（窗内聚合既有增量 PER 样本；帧数不足→insufficient_baseline_frames 新 note，与既有样本不足并列不拒发射沿语义层次——按现状：样本不足即 baseline_rejected，帧数不足同态）；sim/replay 沿样本数口径（min_samples 缺省 10）逐位零变；口径分档注记入事件。
  - 签名意图：沿既有 / 输出: 判定+窗口径注记（source 分档键） / 错误: 沿既有。
  - 调用方：run_demo 编排（既有）
  - tested 策略：自有单测扩展（真串口链 10 帧过/帧数不足拒/sim 源 10 样本零回归三族）
  - 核验命令：测试: pytest tests/run_baseline_check（继承 R157 验收①）

## 功能块 guard_compliance + validate_scenario_schema（改造承载：dut 频率键与频差守卫）+ 2476 场景族 ← R158

- **validate_scenario_schema** [L1|改造]
  - 职责（改造后目标态）：_KNOWN_KEYS 增顶层可选键 dut_freq_hz（float Hz 域校验=白名单带内——bands 交集非空；出带 errors 拒 exit 2 沿既有）；缺省无键零行为变（对账针 len 同步+1 注记沿 R109 先例）。
  - 签名意图：沿既有 / 错误: dut_freq_hz 出带/非正→errors 沿既有。
  - 调用方：load_scenario（既有）
  - tested 策略：上游覆盖+域校验单测（缺省零变/出带拒/带内过三族）
  - 核验命令：测试: pytest tests/load_scenario（继承 R158 验收①）
- **guard_compliance** [L0|改造]
  - 职责（改造后目标态）：增频差守卫第四条款——场景含 dut_freq_hz 时：|freq_hz−dut_freq_hz|>1e6 →事件/守卫输出注明"邻信道干扰（频差 N MHz）"；≤1e6 注"同信道"；无键零行为变（既有三条款前缀逐位不变）。
  - 签名意图：沿既有（合规事件流）/ 输出: 守卫结果+信道口径注记 / 错误: 沿既有（频差不拒只标注）。
  - 调用方：load_scenario/编排守卫链（既有）
  - tested 策略：自有单测扩展（同信道/邻信道/无键零变三族）
  - 核验命令：测试: pytest tests/guard_compliance（继承 R158 验收①）
- **2476 场景族**〔交付物随块〕：demo 级 yaml 三件（tone/sweep/bandlimited_noise@2476MHz，dut_freq_hz=2476000000，band 白名单内）入 scenarios/——R158 验收② load 实跑承载。
  - 〔快速通道·B89 门 2026-11-15（用户批准"按推荐进行"）：A1 静默口阻塞修复——`_serial_queue_lines` 本地 while-True 生成器改 shared `serial_queue_lines` **自定义迭代器类**（每 `__next__` 单次 get(timeout)，Empty→StopIteration=本 tick 无帧；`per_tick_idle=True` 类属性区分"tick 空"与"真耗尽"；手动 next 跨 tick 可复活——生成器不可）；**树外改动一处经批准**：record_run_streams `_advance` StopIteration 分支按 `per_tick_idle` 分流（serial tick 空则续 tick 不置 dut_done；生成器源耗尽终态零变）。配套：双 drive 增 read_timeout_s 形状预校验（A8，打开串口前 LinkError 不停发射）；B89 门 A6 提前修=execute_gb42590_protocol._baseline_rows 透传 source 列（GB 路帧数分档生效段）。限界登记：GB 判据路 _make_failure_cb 的 per_tick_idle 续轮并入 B92（新行为严格优于旧无限挂死）〕

## 功能块 build_link_quality_area + build_report（改造承载：档位-PER 关联呈现）← R159

- **build_link_quality_area** [L0|新增]
  - 职责：仪表页"链路质量"卡片静态区块（R70 calibration_area 先例三件套）：模板含实测 PER 时间线+按 power_step 档位分段曲线（fetch /api/link_quality?run_id=…——数据=该 run kpi.csv 真串口源样本+events power_step 对齐聚合）；无实测数据如实空态文案（不冒充）；装配=serve_console instruments.html 追加 replace 挂载+mount_console_extensions 端点注册（请求期延迟 import 先例沿）。
  - 签名意图：输入: 无（静态区块）/ 输出: str（HTML 区块） / 错误: 无（纯模板；数据面错误归端点如实 JSON）。
  - 调用方：serve_console 仪表页装配
  - tested 策略：自有单测（模板锚点+空态）+端点单测（合成 run 数据聚合/空态两族）
  - 核验命令：测试: pytest tests/build_link_quality_area〔勘正 2026-11-16：原文 view_link_quality 系笔误〕（继承 R159 验收①）
- **build_report** [L1|改造]
  - 职责（改造后目标态）：失效对比节增实测曲线层——run 含真串口 KPI 样本时画"实测 PER vs sim 模型 PER"对照线（分层图例标注 source，不混同）；无实测数据缺省不画（既有节零变）。
  - 签名意图：沿既有 / 错误: 沿既有。
  - 调用方：finalize_run 报告链（既有）
  - tested 策略：上游覆盖（含/不含实测数据两 run 形态断言）
  - 核验命令：上游覆盖: pytest tests/build_report（继承 R159 验收①）

## 功能块 R160 真机验证轮（交付物）← R160

- **R160**〔无代码单元交付物〕：NRF24 双轮（同信道 2476 族+邻信道对照）+ESP32 一轮——发射逐次授权+在场守急停；kpi.csv 帧样本行+档位-PER 曲线读数原文落实施 txt；验收=可观察判据（requirements R160 原文）。同 R129/R160 先例。

### 域三十七：识别与语料深化（2026-11-15 fn-divide·演进轮⑫；R161–R164 四条 P0）

（域三十七：落点决策——R161/R163 交付物批（采集/重训/锁同步经 train_classifier+predict_style 既有面，B88 playbook 复制）；R162 判据改造收敛 execute_gb42590_protocol._check_bandwidth 单点（:348 jam_bw<victim 拒→fraction<1 部分带合法：改判为如实标注口径——protocol_start 事件增 partial_band_occupied 百分比注记+协议口径脚注，不再拒；schema/gen 层 (0,1] 域沿——事实查证：唯一卡点即协议比较）；R164 校准入口新顶层+predict_style 消费面改造（calibration.T 存模型文件，predict 读 T 应用 cal_conf，T 缺省 1 退化）。）

## 功能块 execute_gb42590_protocol（改造承载：pb 部分带合法）+补采交付物 ← R162

- **execute_gb42590_protocol** [L0|改造]
  - 职责（改造后目标态）：_check_bandwidth 判据改写——partial_band 且 fraction<1 时**不再拒**（jam_bw<victim 如实放行），protocol_start 事件增 partial_band_occupied 键（占带/链路带宽百分比+原两值）+报告协议口径脚注"部分带占用 N%"；fraction=1.0 整带与既有等号路径零变；其余样式判据零变；victim_bw_hz 缺失跳过口径零变。
  - 签名意图：沿既有 / 输出: protocol_start 事件增键 / 错误: 沿既有（部分带不再入错误路径）。
  - 调用方：run_demo gb 编排（既有）
  - tested 策略：自有单测扩展（fraction 0.5 过+事件键/fraction 1.0 等号零变/其他样式零回归三族）
  - 核验命令：测试: pytest tests/execute_gb42590_protocol（继承 R162 验收①）
- **补采交付物**〔随块〕：真机授权轮部分带样本（每 fraction 档 2–3 条）+真机域重训+held-out 重判——发射逐次授权节点停等。

## 功能块 calibrate_confidence + predict_style（改造承载：置信度校准）← R164

- **calibrate_confidence** [L0|新增]
  - 职责：置信度校准入口——从 sim/真机域 novel 语料拆独立校准集（与训练/考卷三方 run_id+sha 双层零交，抽签纪律沿 B86）；校准集逐条 predict 取各类距离 logits→最小化 NLL 求温度 T（标量凸优化，numpy 实现）；T+校准元数据（校准集清单/前后 ECE 简表）写模型文件 calibration 节（不入 weights 哈希——train_meta 旁路先例沿）；读数原文落 txt。输入=模型路径+语料索引+domain；输出=模型文件 calibration 节+读数；错误=校准集不足→TrainError 如实拒。
  - 签名意图：输入: request（model_path/index_path/domain/cal_size 缺省） / 输出: {'T': float, 'ece_before': …, 'ece_after': …, 'cal_ids': …} / 错误: 校准集不足/模型缺→TrainError。
  - 调用方：CLI（python -m src.calibrate_confidence）/AI 页后续候选（本期 CLI 先）
  - tested 策略：自有单测（T=1 退化锚/合成 logits NLL 最优解/校准集零交断言）
  - 核验命令：测试: pytest tests/calibrate_confidence（继承 R164 验收①）
- **predict_style** [L0|改造]
  - 职责（改造后目标态）：模板路结果行增 cal_conf 键——读模型 calibration 节的 T（缺省 1）应用于 softmax(logits/T)（T=1 时 cal_conf==conf 逐位）；无 calibration 节不落键（存量模型零变）；user-guide 限界②收口随批。
  - 签名意图：沿既有 / 输出: 结果行可选增 cal_conf / 错误: 沿既有。
  - 调用方：识别链既有
  - tested 策略：自有单测扩展（有/无 calibration 节两态+T=1 退化断言）
  - 核验命令：测试: pytest tests/predict_style（继承 R164 验收①）

## 功能块 R161/R163/R169 语料三合一（交付物）← R161, R163, R169

- **R161**〔无代码单元交付物〕：ladder 型 sim 变体采集（每类 2–3 条六档阶梯节奏，dwell/duration 变体）+训练索引扩充+考卷增 ladder 条目（每类≥1）+重训+ladder 误判翻正读数——泄漏锁/考卷锁口径随批同步（测试改造随交付物批）。B88 playbook。
- **R163**〔无代码单元交付物〕：跨旋钮组合变体（每类 2 条）观察考卷读数披露（逐条 truth→pred+conf 落 txt+user-guide 限界①口径更新）——不设门槛不动锁。
- **R169**〔无代码单元交付物〕：与 R163 同批组合变体每类 4–6 条（2 入观察考卷，余入训练）——训练库 22→约 50+重训+锁同步+类分布注记。

### 域三十八：监测能力深化（2026-11-15 fn-divide·演进轮⑫；R165–R166 两条 P0）

（域三十八：落点决策——R165 换频基建=B210Backend 新增 set_rx_freq（复用 configure_b210_channels 回读校验+注册表同步；事实：现无运行期换频 API）；sim 侧 set_rx_freq=capabilities 元数据更新 no-op（环回谱基带直通——sim 子扫语义=轴标注按段轮转+段声明如实，谱不变；真机侧=物理换频。两域语义差异写入职责防误读）；子扫编排收敛 capture_monitor_spectrum 段轮转（与 record_run_streams 注入面配合）；R166 新标定入口 run_leakage_calibration 先例三同构。）

## 功能块 open_b210_backend + capture_monitor_spectrum（改造承载：子扫段间真调谐）← R165

- **open_b210_backend** [L0|改造]
  - 职责（改造后目标态）：B210Backend 新增 set_rx_freq(hz)——经 configure_b210_channels(device,{'ch2_rx':{'freq_hz':…}}) 下发+get_rx_freq 回读校验（1Hz 容差沿）+BackendError 契约透传；_METHOD_NAMES 注册表同步（契约词汇表）；SimBackend **不补**（鸭子判据=set_rx_freq 保障 sim 逐字节不变——R96 纪律沿；sim 子扫经编排层轴标注轮转承载）。
  - 签名意图：输入: hz(float) / 输出: 实达频率回读 / 错误: 换频失败/回读超差→BackendError。
  - 调用方：capture_monitor_spectrum 段轮转
  - tested 策略：自有单测（mock device 下发+回读校验+超差拒；注册表一致）
  - 核验命令：测试: pytest tests/open_b210_backend（继承 R165 验收①的基建面）
- **capture_monitor_spectrum** [L0|改造]
  - 职责（改造后目标态）：子扫段轮转编排——场景键 subscan_span_mhz（缺省 0=现状单窗零变）：目标带按段宽（缺省段宽=fs）切 N 段（如 ±2MHz=4 段），每段块预算分配（沿 1000 块护栏均分）+段内采集；有 set_rx_freq 鸭子的后端（B210）段间物理换频，无鸭子（sim）轴标注按段中心轮转（谱不变如实——段声明 subscan 附段号+段中心键）；monitor.csv 每行带段标注（段号键）；plan 首块声明 subscan 形态；段数×块预算超护栏→收窄段数如实声明（不静默截断）。sim/replay 单窗路径逐位零变。
  - 签名意图：沿既有（增 subscan 键消费）/ 输出: 多段监测流（段标注） / 错误: 预算超→收窄声明沿 R139 语义。
  - 调用方：record_run_streams（既有）
  - tested 策略：自有单测扩展（sim 子扫：每段轴窗内/段标注/subscan 声明/单窗零回归四族）
  - 核验命令：测试: pytest tests/capture_monitor_spectrum（继承 R165 验收①）

## 功能块 run_relative_gain_calibration + view_calibration_status（改造承载：相对增益标定）← R166

- **run_relative_gain_calibration** [L0|新增]
  - 职责：相对增益标定入口（run_leakage_calibration 三同构：入口/表格式/看板）——B210 自自发收逐档（六档阶梯）各采接收功率，档间差值落 calibrations/relative_gain.json（kind='relative_gain'，meta 如实标"非绝对 dBm——档间差值口径"+档位数/序列/时间戳）；CLI 入口（发射逐次授权——缺省 b210 真发射，--backend sim 演练形态沿 R100 安全提示口径）。
  - 签名意图：输入: request（dwell/档位序列沿阶梯缺省）/ 输出: 相对表文件+汇总 / 错误: 标定轮异常→如实拒（finally 停发射沿 R100 兜底）。
  - 调用方：CLI（python -m src.run_relative_gain_calibration）
  - tested 策略：自有单测（合成 IQ 六档序列→差值表/表格式/异常拒）
  - 核验命令：测试: pytest tests/run_relative_gain_calibration（继承 R166 验收①）
- **view_calibration_status** [L1|改造]
  - 职责（改造后目标态）：看板标定段增 relative_gain 表状态（present/entry_count=档间差值数/placeholder 口径——文件不存在【待实测】/在位显示+口径注记"相对口径"）；既有三表呈现零变。
  - 签名意图：沿既有 / 输出: coverage 增 relative_gain 键 / 错误: 沿既有。
  - 调用方：仪表页标定看板（既有）
  - tested 策略：自有单测扩展（无表/空表/在位三分支）
  - 核验命令：测试: pytest tests/view_calibration_status（继承 R166 验收①）

### 域三十九：数据资产清理（2026-11-15 fn-divide·演进轮⑫；R167–R169 三条 P0；R169 并入域三十七语料三合一）

## 功能块 R167/R168 清理二合一（交付物）← R167, R168

- **R167**〔无代码单元交付物〕：demo 演示场景族重采（清单=手册演示章引用集，divide 定桩：demo_smoke/demo_failure/demo_record+手册 26 章引用的演示场景——实施时按手册索引清点落清单）每场景 1 轮，新轮轴断言+手册引用核对。
- **R168**〔无代码单元交付物〕：主索引 111 条无录音空壳清理——B80 四断言同构（前后条数对账/零活录音删除/B210 条目不动核验/删后训练 query 零空壳）；runs 录音目录核（result/events 证据保留）。

### 域四十：审计收口（2026-11-18 fn-divide·演进轮⑬；R170–R172；R172 数据交付物并入本域功能块承载）

## 功能块 write_b210_tx_stream（改造承载·docstring 收口）← R170

（R170 缘起：fn-review 审计发现授权轮②快速路径引入的模块顶部 `import numpy as _np` 与 docstring"本模块不得在 import 期硬依赖 numpy"宣称矛盾——纯 Python 环境降级宣称不可达而 B22⑥ 测试仍绿；numpy 为 requirements.txt 声明依赖+同库 27 处模块级 import numpy 同型先例（对抗 M-1 勘正 2026-11-20：原"8 处"口径失真），库级硬依赖为既定事实。收口方向=承认硬依赖、宣称如实化，行为与签名零变。）

- **write_b210_tx_stream** [L0|改造]
  - 职责（改造后目标态）：流写行为零变（分块下发/欠载熔断/四字段 stats/R135 partial_tx_stats 挂载/R136 逐块记录与汇总/授权轮② numpy 快速路径④全沿既有——规约块④已补记 2026-11-18）。本改造单一转变=numpy 依赖宣称与事实对齐（纯文档与测试宣称面）：①模块头 docstring 补"numpy 为库级声明依赖（fn_work/requirements.txt），模块顶部 import"事实句；②`_numpy_complexfloating` docstring 勘正——惰性解析服务面如实化为"sys.modules 被篡改/病态属性场景防架+逐元素重复 import 查询缓存"，撤除"未装 numpy 的环境纯 Python complex/二元组载荷照常工作"不可达宣称；③测试面（tests/open_b210_backend/test_write_b210_tx_stream.py）：B22⑥"numpy 缺席防御"用例改名+注释如实化（其断言的 `_numpy_complexfloating` monkeypatch 单元行为真实保留），新增源码契约用例锁"模块顶部存在 import numpy"（防后续改回惰性 import 时快速路径 `_np is not None` 判定死化而无人察觉）。
  - 签名意图：沿既有（零签名变更）。
  - 调用方：B210Backend.start_tx（既有）
  - tested 策略：自有单测（B22⑥ 改写+新增顶部 import 源码契约用例）
  - 核验命令：测试: pytest tests/open_b210_backend（继承 R170 验收①全绿）+grep 断言（继承验收②：源文件无"不得在 import 期硬依赖"句）

## 功能块 probe_b54_corpus ← R171

（R171 缘起：acceptance 走查环残留 Minor 在册"体验项，后续"——427 轮量级批量复算全程静默易被误判挂死。树外既有脚本首次入树（probe_serial_ports←R128 先例），改造按现状描述。）

- **probe_b54_corpus** [L0|改造]（树外既有脚本首次入树）
  - 职责（改造后目标态）：既有语义零变——遍历 runs 根下全部 `*/report.md`，逐份调 verify_report_traceability 数字回查，按 (status, passed) 计数+未通过清单+结尾汇总（R105 可重复证据载体）。本改造单一转变=新增逐行进度输出：每份复算完成后向 **stderr** 输出一行进度（序号/总数+run 名+该份结论形态——汇总 JSON 保持 stdout 纯净可 pipe，对抗 I-1 勘正 2026-11-20：原写 stdout），长跑不静默；进度行不吞不改单份复算的失败语义（异常仍按既有路径如实计，汇总行同构保留）。
  - 签名意图：输入: 可选 runs_root 位置参数（缺省 fn_work/runs，既有）/ 输出: 逐行进度+既有汇总行+退出码（沿既有）/ 错误: 沿既有（进度显示零新增错误路径）。
  - 调用方：用户手动 CLI（user-guide 复算指引既有）
  - tested 策略：可观察判据承载（脚本无既有测试面；小样本子集实跑逐行进度可见+汇总行与改前同构）
  - 核验命令：可观察判据（继承 R171 验收①）+全量 pytest 零回归（继承验收②——verify_report_traceability 既有面承载）

## 功能块 R172（交付物）← R172

- **R172**〔无代码单元交付物〕：复现轮读数机读载体 fn_docs/实施-复现轮读数-20261118.json——R166 面六档差值自 11-18 run（20261118-185716/190344）一次性机提命令提取（档位/复现轮差值/在库轮差值/run_id 溯源字段），ESP 面（74 横幅/180.5s/1.97fps）标注"转录自 txt（串口监听无 run 载体）"限界；机提与 txt 勘正后口径不一致→如实报不硬凑；txt 勘正行回填 JSON 文件名回指。〔2026-11-24 勘正（同日复审账本漂移对账，原文不回改）：据 B95 批间门 Ruling（`tracker.md` L3334、`requirements.md` L1206 实施注记），`run_relative_gain_calibration` 独立 CLI 不产 run 目录，11-18 盘上两 run（`20261118-185716`/`190344`）系 `SimBackend` tone 干扰源非标定读数；`fn_docs/实施-复现轮读数-20261118.json` 实际口径为 `r166_relative_gain_deltas.repro_round` 转录自 `实施-授权轮真机验证-20261117.txt`（`source=transcribed_from_txt`）、`library_round` 机读自 `fn_work/calibrations/relative_gain.json`、`run_id` 溯源判据撤销。〕

### 域四十一：阶梯测法修正（2026-11-24 fn-divide·演进轮⑭；R173–R183、R200——旧块不动，既有函数的改造以本域新块承载；九个既有子函数此前未入树，随本轮改造登记并标"首次入树"）

## 功能块 run_power_ladder（改造承载·失效不中断）← R200

（R200：任何后端下功率阶梯都走完全部档位。存量：判据回调返回 failed 后在第 201 行 break，再走第 237 行统一收尾。本条只去掉"中断"，收尾路径（先停发射、再记 ladder_stop）原样保留。R11 与 R23 原文的"失效即停"自本条起失效，勘正注随 R191 落。）

- **run_power_ladder** [L0|改造]
  - 职责（改造后目标态）：执行功率阶梯：plan_ladder_steps 生成档位计划→逐档下发（后端增益与衰减组合）→每档经 append_event 记录→征询判据回调——每档都征询，回调返回 failed 不再中断阶梯，继续下一档→走完计划全部档位后统一收尾（先停发射，再记 ladder_stop）。档位执行记录每档保留 failed 标记，另附汇总 {levels_scanned（实际下发并征询过的档数）, stopped_early（恒 False——供上层落 result.json，并供存量早停 run 回读区分）}。零变部分：档位不可达先停发射再报错；判据回调异常先停发射再上抛；收尾路径唯一。失效电平何时记录由协议侧（execute_gb42590_protocol）决定，不在本函数。
  - 签名意图：输入: 运行上下文+梯度参数+失效判据回调（沿既有）/ 输出: 档位执行记录列表（每档含 failed 标记）+汇总 {levels_scanned, stopped_early} / 错误: 后端增益不可达→LadderError（已停发射）；判据回调异常→同停发射语义。
  - 调用方：execute_gb42590_protocol；run_demo（非国标自定义梯度）——两处同步变为全程扫描
  - tested 策略：自有单测（既有 power_ladder 族改写：失效后继续）
  - 核验命令：测试: power_ladder（继承 R200 验收：第 3 档超阈→ladder_stop 在第 6 档之后、levels_scanned=6、stopped_early=false；从未超阈→走完全程；全量回归绿）
  〔2026-11-25 B101 开工回写：终止原因 reason 的词汇不动——判据触发过仍是 "failure"（含义＝判据触发过并已走完全程，不再表示早停，早停由 stopped_early 表达；两处调用方按 reason=="failure" 定状态，零树外改动）；stopped_at＝首个超阈档序号；ladder_stop 的 failure_detail 取首个超阈档的；每档执行记录保留各自的 failed 与 failure_detail。另新增公开函数 read_stopped_early（见下，快速通道补列）〕
  〔2026-11-27 质量审查收尾同步（`3e8ac2e`）：R52 `power_waiver` 抬顶后正向档 `target_db > 0`（如 `+5/+10 dBm`）不再对 `target_db` 取 `abs()` 误发成反向衰减，改为调用模块内助手 `_apply_positive_target_rung(ctx, target_power_db)`——按 `resolve_base_tx_gain() - request_db` 抬升 TX 增益（上限 `_MAX_BASE_TX_GAIN_DB = 80.0 dB`），`<= 0` 档仍走 `set_channel_attenuation`〕
  - **read_stopped_early** [L0|新增]（run_power_ladder 模块的公开函数——2026-11-25 B101 开工快速通道补列）
    - 职责：协议结果的 stopped_early 读回口径：新 run（R200 起带该键）读 stopped_early；存量 run（无该键）以 stopped_at 非 None 推定早停。〔2026-11-26 B101 门处置：存量 run 的边界——首个超阈档（stopped_at）恰为计划末档（plan.steps 末项的 step）时回读 False（走完了计划，不是早停）；取不到计划（plan 缺失或 steps 不可用）仍按 stopped_at 非 None 推定〕
    - 签名意图：输入: 协议结果字典（result.json 的 scenario_result.result，或 execute_gb42590_protocol 的返回值）/ 输出: bool / 错误: 入参非 dict→TypeError；stopped_early 在位但非 bool→ValueError。
    - 调用方：B102 的报告代码（首个调用方，随批接线）
    - tested 策略：自有单测
    - 核验命令：测试: run_power_ladder（存量 run 20261117-180842 回读 True；门处置补三条：末档边界回读 False／取不到计划仍推定／新 run 键优先于推定）

## 功能块 execute_gb42590_protocol（改造承载·判据窗与发射窗对齐+判据数据入账）← R173, R174, R176, R181, R200

（五条需求落在这一个功能块上，按每档的时间顺序串起来就是改造后的流程：协议起点→[真串口链] wait_for_link_ready（R181）→基线窗→基线 judge_window 事件（R176）→逐档：设衰减→start_level_emission（R173，window 模式起循环发射）→power_step 事件→判据窗（_make_failure_cb：拉帧、finally 停发射、summarize_judge_window 发 judge_window 事件、check_failure 判定、失效仅首次记录）→下一档→末档后收尾（R200，不再中断）。存量事实：帧从 state["dut_iter"] 取（_open_dut_source），拉窗前排空只留最近 5 帧；发射由每档发射钩子同步 start_tx([iq]) 一次性送完；power_step 记在突发之后。）

- **execute_gb42590_protocol** [L0|改造]
  - 职责（改造后目标态）：国标测法编排，在既有流程上增五处、其余零变：①读 `emission_span`（缺省 burst）——window 模式下每档发射改走 start_level_emission（循环发射），判据回调结束后 stop_level_emission，传给阶梯的停留回调改为"窗内 tick"（不再单独停留一个 dwell_s）；②协议起点之后、基线窗之前，真串口链调用 wait_for_link_ready；③基线窗后与每档窗后各发一条 `judge_window` 事件（summarize_judge_window 生成事件体、append_event 落盘）；④可判帧门槛（check_failure 改造）——不可比档不判失效；⑤失效判据首次触发即记 `failure_level`（仅一次），阶梯继续到末档。result 协议字典新增 `levels_scanned`、`stopped_early`、`comparable_levels`；状态词汇沿既有（触发过即 failed，含义是链路在某一档失效）。sim 与 replay 路径：不带新键时事件序列与读数逐位不变，唯一有意变更是④⑤带来的全程扫描。〔2026-11-25 B97 批间门回写：第①处另含——发射前窗长复核（window 下有效 dwell_s 小于 judge_min_samples×0.5 秒→ValueError，消息含 dwell_shorter_than_window，走阶梯段异常口径补 protocol_stop aborted）；协议侧 sim 块数上限 max_blocks=ceil(窗时长×fs/单块样本数)，经计数薄代理与判据回调泵出；阶梯收尾的 finally 防御性 stop_level_emission；判据状态增 emission_mode、level_handle、tap_tick、emit_budget_blocks、emitted_blocks 五键；burst 的 start_tx([iq], **tx_kwargs) 经薄代理逐字保持〕
  - 签名意图：输入: 运行上下文（场景可含 emission_span、dut.link_ready_timeout_s 等新键，均可缺省）/ 输出: 协议结果字典（既有键加 levels_scanned、stopped_early、comparable_levels）与事件流 / 错误: 链路未通→baseline_rejected（stop_reason=link_not_ready，全程零发射）；发射线程启动失败或窗内中断→BackendError（reason=tx_thread_start_failed 或 tx_aborted_in_window），先停发射；其余沿既有。
  - 调用方：execute_scenario._run_gb42590（沿既有）
  - tested 策略：自有单测（合成串口流与 sim 双口径）
  - 核验命令：测试: execute_gb42590_protocol 族（继承 R173 验收①②、R174 合成串口流三项、R176 键集钉住、R181 两项、R200 第 3 档超阈用例）+sim 实跑带 emission_span: window 的场景 exit 0 且每档 exposed_frames == n_frames（继承 R173 验收②）〔2026-11-25 B99 实现回写：基线行只读一次（run_baseline_check 与基线 judge_window 事件同一份回读行）；基线 judge_window 事件紧随 baseline 事件、在不放行的提前返回之前；真串口链判定取 ctx[dut][source]∈{esp32,nrf24}；各档门槛＝ceil(0.8×judge_min_samples) 经 state[min_judged] 交判据回调；结果字典增 comparable_levels（baseline_rejected 时为 0），整体嵌在 result.json 的 scenario_result.result 下；sim 运行的事件序列有意变更＝新增 judge_window 事件（基线一条、每档一条），其余事件与读数逐位不变〕〔2026-11-25 B99 批间门处置：基线事件的可比性——基线因帧数／样本／可判帧不足被拒时为 false（原因码按窗口径映射 insufficient_judged_frames／insufficient_samples）；基线门槛配置的解析与校验前移到任何事件落盘之前（真串口链下 baseline.min_frames 须为非负 int，畸形配置早拒、不留半截事件）；发射线程启动失败（reason=tx_thread_start_failed）的那一档也落一条 judge_window 事件（原因码 tx_start_failed，档信息取阶梯计划同序号的档）〕〔2026-11-25 B100 开工回写：window 模式每档上弦——一轮一个 run_budget={"emitted_s": 0.0}；limits 缺省 {level_s: 20, run_s: 240}（协议模块常量），ctx["tx_watchdog_limits"] 可覆盖（须齐备且合法）；on_trip＝append_event {type: tx_watchdog, scope, elapsed_s}（run_dir 为 None 时空操作）；看门狗跳闸即中止整轮（经判据回调的异常路径，protocol_stop aborted）；burst 不设看门狗〕〔2026-11-25 B100 实现回写：window 模式的上限覆盖校验在任何事件落盘之前（非 dict 的覆盖也报 ValueError 并点名 limits）；累计账与触发回调在每档发射钩子之前定义（闭包按调用时解析）；tx_watchdog 事件（定时器线程写）与随后的 judge_window（主线程写）之间没有同步原语——先后靠调度（到点回调先落事件、发射线程至少再送一块才结束），负载极端时理论上可能翻转，事件自带时间戳、以时间戳为序；sim 实跑三种场景读数与改前一致、无 tx_watchdog 事件〕
  〔2026-11-25 B101 开工回写：R181——协议起点之后、基线窗之前，真串口链先经 _open_dut_source 取判据源再调 wait_for_link_ready，落 link_ready{ready, waited_s}；未连通→baseline{passed False, per_mean None, n_judged 0, stop_reason link_not_ready}＋protocol_stop(baseline_rejected)，结果 baseline 为 None、comparable_levels 0、levels_scanned 0、stopped_early False，全程零发射、不落基线 judge_window；dut.link_ready_timeout_s 经模块内叶 _link_ready_timeout_s 读取与校验（快速通道补列），在 protocol_start 事件之前取值；自定义梯度路径（execute_scenario）不加连通等待。R200——结果增 levels_scanned、stopped_early（基线拒收路径同增 0／False）；failure_level 的发出条件不动；判据回调只在首次触发时登记 failure〕
  〔2026-11-26 B101 实现回写：①R181 接线条件＝真串口链（source 为 esp32／nrf24）且 serial_config.source 不是 "lines"（静态注入源是回放性质，不等待、流程逐字不变；serial_config 缺省／None／非 dict 按 "serial"）；②流的归属——协议新增模块级小类 _BorrowedDutStream（取帧透传、per_tick_idle 现读、close 空操作），只把视图交给基线采集的那份 ctx 拷贝：record_run_streams 的收尾会 close 它拿到的流，按原口径会把共享流关掉、阶梯各档 0 帧却以 completed 收尾（第二波子代理抓到的实现缺陷）；真流归协议这一轮所有；③未连通路径落 baseline{passed False, per_mean None, n_judged 0, stop_reason link_not_ready} 与 protocol_stop(baseline_rejected)，结果 baseline 为 None；④R200 结果增 levels_scanned／stopped_early，基线拒收两条路径同增 0／False（_RESULT_KEYS 十键）〕
  〔2026-11-26 B101 批间门处置：协议新增模块级助手 _close_dut_stream(ctx) [L2|新增·快速通道补列]——职责：关闭 ctx 缓存的真串口流（ctx[dut_serial_stream] 二元组的首项）并把缓存置 None；close 抛错吞掉（收尾动作不得掩盖协议结果），缓存缺失或流不带 close 时空操作；调用方：execute_gb42590_protocol 两处——未连通与基线不放行两条拒收路径在 return 之前；正常收尾不调用（原登记口径：真流的最终关闭留真机轮评估）；tested：自有单测四条（两条拒收路径关流并清缓存／正常收尾不关／lines 静态源不被协议关）；核验命令：测试: execute_gb42590_protocol 族〕
  - **_make_failure_cb** [L1|改造]
    - 职责（改造后目标态）：构造每档判据回调。window 模式：不排空队列（_drain_queue 改造），从 dut 迭代器拉帧至 min_samples，拉帧循环每帧之间调用 tap tick 让监测与录制照常推进；窗凑齐后先 stop_level_emission（放在 finally，拉帧异常同样先停发射），再交 _aggregate_window 汇总、check_failure 判定；〔2026-11-25 B97 波 C 纠正：window 模式先经 _drain_queue(keep=0) 排空到当下（仅 state["drain_backlog"] 为真的真串口源），再拉帧至 min_samples——原“不排空队列”划分失误，见 _drain_queue 块勘正注〕随后经 summarize_judge_window 生成事件体并 append_event；判定失败且尚未记录过时调用 record_failure_level 记 `failure_level`（仅首次）。burst 模式：流程沿既有（排空、拉帧、聚合、判定），只增"发 judge_window 事件"与"失效仅首次记录"两点。〔2026-11-25 B97 批间门回写：另含 sim 预算泵出——state 带 emit_budget_blocks（本档块数上限）与 emitted_blocks（计数代理的已产出块数），拉帧循环之后、try/finally 之内循环 tap_tick 直到预算拉完（循环上限 budget×4+64），B210 等不设上限的后端不走；window 模式等帧上限随帧数伸缩（帧数×_WINDOW_FILL_WAIT_S_PER_FRAME=0.6 秒，不设 burst 分支的 8 秒硬顶——链路断流时的发射兜底归 R178 看门狗）〕〔2026-11-25 B99 开工回写：窗内发射中断（BackendError reason=tx_aborted_in_window）时先落一条 comparable=false、incomparable_reason=tx_aborted 的 judge_window 事件再上抛；回调返回增 comparable／incomparable_reason 两键（run_power_ladder 只读 failed／detail）；可比档计数，供协议结果字典的 comparable_levels〕
    - 签名意图：输入: 运行状态（含 dut_iter、模式、当前档发射句柄、tap tick、是否已记失效）/ 输出: 回调函数 (step_record) → {failed, detail, comparable, incomparable_reason} / 错误: 拉帧或聚合异常先停本档发射再上抛。
    - 调用方：execute_gb42590_protocol（构造）→run_power_ladder（每档调用）
    - tested 策略：自有单测
    - 核验命令：测试: execute_gb42590_protocol 族（继承 R173 验收①、R174 合成串口流三项、R176 键集钉住、R200 第 3 档超阈用例）
      〔2026-11-25 B99 实现回写：两种模式汇合后无条件把已拉到的样本归一成行（此前只在 kpi_rows 在位时归一）；每档落一条 judge_window 事件（落盘在判定之后、回调返回之前）；回调返回四键；窗内发射中断（finally 里 stop_level_emission 抛的 BackendError）在外层另包 try/except 捕获——先落 tx_aborted 事件再上抛，落事件出错不掩盖原异常〕〔2026-11-25 B99 批间门处置：纯比值路窗的判据 per 改取 _exact_ratio_per 的精确均值（per_result 另记 judge_basis）；回调返回与事件的 per_mean 同取该值〕〔2026-11-25 B100 开工回写：window 分支拉帧循环每轮查看看门狗是否已触发、触发即不再等帧；停发射后据 stop 结果的 watchdog.fired 落一条 judge_window（comparable=False、incomparable_reason=tx_watchdog、per_mean=None）并上抛 BackendError(reason=tx_watchdog)；joined=False 且无 worker 异常→上抛 BackendError(reason=tx_stop_unconfirmed)〕〔2026-11-25 B100 实现回写：两道检查按序——先 joined=False（发射可能仍在途，更重；看门狗已触发时在异常消息里注明）、后看门狗已触发；三条落事件路径（tx_aborted／tx_stop_unconfirmed／tx_watchdog）共用回调内的 _record_incomparable（run_dir 为 None 不落、落事件出错不掩盖将上抛的异常）；预算泵出循环同样每轮开头查看水位；句柄带 trip_error 时写进异常消息〕
      〔2026-11-25 B101 开工回写：失效仅首次触发登记 state["failure"]（R200——阶梯不再早停后，每档覆写会丢掉首个超阈档；返回值仍逐档如实报 failed）〕
      〔改造点·快速通道（D1① 2026-11-26 用户批准）：真串口链满窗且 n_judged==0（整档零接收）时，在 check_failure 报 insufficient_judged_frames 之后覆写为 failed=True／basis=link_blocked／per=None（PER 不适用）／comparable=False／incomparable_reason=link_blocked；judge_window 事件 per_mean=None；judged 契约仍仅 {n_judged,min_judged}——不改 check_failure；首个阻断档经既有 failure 仅首次登记。可判帧部分缺失仍走不足口径〕
      〔2026-11-27 质量审查收尾同步（`3e8ac2e`）：在 `insufficient_judged_frames` 且 `len(rows) >= min_samples` 分支下新增重度半阻断收敛——当 `0 < n_judged < min_judged`、`meta.per_note == 'no_delta'` 帧数 `>= min_judged`、实测 `per >= threshold` 且基于 `wilson_interval` 的 95% 下界严格 `> threshold` 时，覆写为 `failed=True`／`basis='partial_link_blocked'`／`comparable=False`／`incomparable_reason='partial_link_blocked'` 并保留实测 `per`〕
    - **_judge_window_event** [L2|新增]（模块内叶——2026-11-25 B99 快速通道补列：判据回调两处共用）
      - 职责：把一个判据窗的归一行汇总成 judge_window 事件体（summarize_judge_window 的 14 键加 type="judge_window"）：档信息取档记录的 step／target_db，发射区间取 current_emission_span()，门槛与模式取 state；不落盘。
      - 签名意图：输入: state、档记录、归一行列表、per_mean、incomparable_reason / 输出: 事件 dict / 错误: 同 summarize_judge_window（入参非法→ValueError）。
      - 调用方：_make_failure_cb（正常判据窗、窗内发射中断、看门狗跳闸与置旗后未确认停止三条落事件路径——共用 _record_incomparable）〔2026-11-25 B100 批间门补注：af78825 对本叶是树外改动、只改 docstring——原因码清单列全（insufficient_judged_frames／insufficient_samples／tx_aborted／tx_start_failed／tx_watchdog／tx_stop_unconfirmed），行为零改动；调用方一行随之更正（原写“两处”）〕
      - tested 策略：上游覆盖: execute_gb42590_protocol
      - 核验命令：上游覆盖: execute_gb42590_protocol
    - **start_level_emission** [L2|新增]
      - 职责：按模式启动本档发射。burst：沿既有一次性 start_tx([iq])（行为零变），把该次突发的起止登记到 record_emission_span。window：经 start_repeating_tx 起循环发射（持续到判据窗凑齐），登记发射起点，并为看门狗上弦（tx_watchdog）。返回发射句柄（burst 为 None）。
      - 签名意图：输入: 模式、后端、本档 IQ 块、stop_event、看门狗参数 / 输出: (句柄或 None, tx_start_ts) / 错误: 启动失败→BackendError（reason=tx_thread_start_failed）。〔2026-11-25 B97 回写：签名微调——增可选参数 max_blocks: int | None = None（透传 start_repeating_tx；None＝不设上限）；启动失败另含起发射后 50 毫秒的起步即失败宽限检查；start_repeating_tx 抛的 ValueError 原样上抛、其他非 BackendError 异常包成 tx_thread_start_failed〕〔2026-11-25 B100 开工回写：watchdog_limits 由“只接收不消费”改为上弦（window 模式），另增两个仅关键字入参 watchdog_on_trip 与 watchdog_run_budget——三者给其一须齐备且合法、发射前校验（ValueError）；上弦成功后句柄增 "watchdog" 键；上弦在登记发射起点之后〕〔2026-11-25 B100 实现回写：上弦在 50 毫秒启动宽限检查之后——单档计时起点比发射起点晚约 50 毫秒、单轮累计账每档少计约 50 毫秒加 join 耗时（相对 20 秒／240 秒的上限可忽略，登记为限界）；上弦自身抛错（校验已过，理论不会）→先置停旗、join 发射线程（上限 5 秒）、线程确已结束才登记终点，再原样上抛〕〔2026-11-25 B100 批间门回写：取得发射起点即上弦（先于启动即失败宽限检查）——“计时起点晚约 50 毫秒”一条限界消除；余量在起发射前已用尽→先置停旗再起线程（零块发射）；启动即失败且已上弦→先撤弦再置停旗；上弦失败路径先登记发射起点再 join（上限改 30 秒）；限界：停发射的粒度是一整块 IQ（登记，见 tx_watchdog 块）〕
      - 调用方：每档发射钩子（execute_gb42590_protocol 内，经 run_power_ladder 逐档调用）
      - tested 策略：上游覆盖: execute_gb42590_protocol
      - 核验命令：上游覆盖: execute_gb42590_protocol（继承 R173 验收①③）
    - **stop_level_emission** [L2|新增]
      - 职责：停本档发射并取发射终点。句柄为 None（burst 模式）→空操作；否则置 stop_event、join 发射线程（超时也返回但如实标 joined=False），worker 内异常上抛，最后把发射终点登记到 record_emission_span、撤看门狗。幂等：重复调用无副作用。
      - 签名意图：输入: 发射句柄或 None / 输出: {tx_stop_ts, joined}／上过弦时另含 "watchdog": {fired, scope, elapsed_s} / 错误: worker 异常→BackendError（reason=tx_aborted_in_window）。〔2026-11-25 B100 开工回写：先撤弦（cancel 看门狗并把本档实际发射时长计入累计账——未触发时）再置旗 join；joined=False 的上报归判据回调（reason=tx_stop_unconfirmed）〕〔2026-11-25 B100 实现回写：撤弦经句柄的 cancel()——未触发时把本档实际发射时长累加进累计账（只加一次）；幂等缓存连嵌套的 watchdog 字典另存副本〕〔2026-11-25 B100 批间门回写：join 上限 _JOIN_TIMEOUT_S 由 5 秒改 30 秒（须大于单块时长——停发射粒度是一整块 IQ，缺省 5 秒）；看门狗信息在 join 之后读（trip_error 为终值）；线程确已停下且未触发→settle(收尾秒数) 把“置旗后发完在途一块”补进累计账（此前每档少计至多一块）；返回的 watchdog.elapsed_s 是撤弦那一刻自上弦起的秒数，不含收尾段〕
      - 调用方：_make_failure_cb（窗凑齐后，及异常 finally）；execute_gb42590_protocol（协议异常收尾）
      - tested 策略：上游覆盖: execute_gb42590_protocol
      - 核验命令：上游覆盖: execute_gb42590_protocol（继承 R173 验收①"发射中断路径先停发射后抛"）
    - **summarize_judge_window** [L2|新增]
      - 职责：把一个判据窗（基线窗或某档窗）的样本列表汇总为 `judge_window` 事件体（纯函数，不落盘）：n_frames（帧数）、n_judged（可判帧，per_note 为空或 blocked）、n_sent 与 n_lost（发包与丢包增量的和，无原始增量时为 None）、per_mean（可判帧比值的精确均值，由调用方给〔2026-11-25 B99 批间门更正：原写“口径沿既有”——既有判据是四舍五入计数比，已改为精确均值〕）、exposed_frames（经 frame_exposed；无帧到达时刻的行按模式兜底，只在窗内有发射时生效——基线窗恒 0〔B99 批间门处置〕）、wilson95（经 wilson_interval——有包级计数用包级并标 ci_basis=packets，否则帧级 ci_basis=frames）、comparable 与 incomparable_reason（可判帧不足→insufficient_judged_frames；发射中断→tx_aborted；看门狗触发→tx_watchdog）、tx_start_ts 与 tx_stop_ts。
      - 签名意图：输入: 窗内样本列表+档位信息（level_index、level_db、窗类别 baseline 或 level）+发射区间+门槛 min_judged / 输出: 事件体 dict / 错误: 入参不合格→ValueError（合法入参下不抛：空窗也返回 n_frames=0、comparable=false）〔2026-11-25 B99 批间门就地更正：原写“错误: 无”〕。〔2026-11-25 B99 开工回写：samples＝归一后的 KPI 行（本函数不再归一）；增两个仅关键字可选入参——per_mean（既有判据口径的均值，由调用方给：档窗取 compute_per 的 per、基线窗取 run_baseline_check 的 per_mean）与 incomparable_reason（强制不可比原因：tx_aborted／insufficient_samples，B100 增 tx_watchdog）；min_judged 只对真串口链行（帧数口径）生效；事件键集 14 键＝R176 ② 的 13 键＋exposed_frames；包级求和与区间中心口径见 tracker B99 节 Ruling〕
      - 调用方：execute_gb42590_protocol（基线窗后）；_make_failure_cb（每档窗后）；esp32_leg_direct.collect_level_kpi
      - tested 策略：自有单测（纯函数）
      - 核验命令：测试: summarize_judge_window（继承 R176 键集钉住：judge_window 键集精确 set）
      〔2026-11-25 B99 实现回写：帧数口径的可比判定为“可判帧数 ≥ max(门槛, 1)”——可判帧为 0 的窗即使门槛为 0 也不可比；强制不可比原因须为非空 str（纯空白拒）；事件键集 14 键（R176 ② 的 13 键＋exposed_frames）；包级求和只对无窗注记且两格增量为合格整数的行；模块内叶 _is_finite_real（有限实数判定，与 frame_exposed 的同名叶同口径、各自模块私有）〕
    - **_drain_queue** [L2|改造]（既有子函数首次入树）
      - 职责（现状→目标态）：现状：拉判据窗前排空 dut 队列、只留最近 5 帧（_DRAIN_KEEP_FRAMES）。改造：window 模式不排空（发射贯穿窗，排空会丢暴露帧）；burst 模式沿现状。〔2026-11-25 B97 波 C 纠正（主会话 Ruling，tracker B97 节）：原“window 模式不排空”系划分失误——真串口帧队列在基线段积压旧帧（B92 在册），不排空则判据窗取到发射起点之前入队的未暴露帧（30 帧积压实跑坐实）；目标态改为 window 模式排空到当下、一帧不留（keep=0 口径：消费至 StopIteration，另设安全上限），burst 模式沿现状只留最近 keep 帧；sim/lines 静态注入流不排空；〔2026-11-25 再勘正（实现口径）：真实串口流 __next__ 在队列空时阻塞等帧至多 0.5 秒，不能以 StopIteration 为“排空至当下”的界——改为按等待时长判新旧：即刻可取的旧帧丢弃，首个须等待才返回的帧视为新鲜帧保留并入判据窗（保守口径，最坏多丢一帧新鲜帧）；B98/B99 落帧到达时刻后可改为按到达时刻精确判旧〕〕
      - 签名意图：输入: dut 迭代器与队列、模式 / 输出: 无（消费队列）/ 错误: 沿既有。〔2026-11-25 B97 回写：keep=0 时返回列表——排空中等来的那一帧新鲜帧（至多一帧），交还判据窗；keep 为负数、bool 或非 int→ValueError（流未被消费）〕
      - 调用方：_make_failure_cb
      - tested 策略：上游覆盖: execute_gb42590_protocol
      - 核验命令：上游覆盖: execute_gb42590_protocol（继承 R173 验收①）
    - **_aggregate_window** [L2|既有]（首次入树登记；B99 核实零改动〔2026-11-25 B99 批间门更正：原标“改造”〕）
      - 职责（现状→目标态）：现状：窗内样本聚合——样本带 sent 与 err 计数走计数路，否则走比值路；串口样本从不带计数，恒走比值路。改造：串口样本新增的 sent_delta、lost_delta、err_delta 用新键名承载（不占用 sample["sent"] 与 sample["err"]，既有分流零变），本函数在比值均值之外另计 n_judged、n_sent、n_lost，供 summarize_judge_window 与判定使用；per_mean 口径不变。〔2026-11-25 B99 开工回写：零改动——既有返回是 (n_error, n_total) 二元组、加不了键；窗计数由 summarize_judge_window 对归一后的行一遍完成，见 tracker B99 节 Ruling〕
      - 签名意图：输入: 窗内样本列表 / 输出: (n_error, n_total) 二元组——计数路为整数计数、比值路为“比值和四舍五入”的近似（零改动；判据回调对纯比值路窗改用 _exact_ratio_per 的精确均值，见该条）/ 错误: 沿既有（KpiError 上抛）〔2026-11-25 B99 批间门更正：原写“聚合结果（既有键加 n_judged、n_sent、n_lost）”〕。
      - 调用方：_make_failure_cb
      - tested 策略：上游覆盖: execute_gb42590_protocol
      - 核验命令：上游覆盖: execute_gb42590_protocol（继承 R174、R176）
    - **check_failure** [L1|改造]
      - 职责（改造后目标态）：失效判据。真串口链帧数口径：窗可判帧 n_judged ≥ min_judged（=ceil(0.8×min_frames)）且 per_mean ≥ threshold（缺省 0.10）→failed；可判帧不足→不判失效，返回 comparable=false、incomparable_reason=insufficient_judged_frames；可判帧够而未超阈→comparable=true、failed=false。sim 样本数口径沿既有判定。
      - 签名意图：输入: per_result（聚合结果，含 n_judged 或样本数）、threshold / 输出: {failed, comparable, incomparable_reason} / 错误: 无（不抛）。〔2026-11-25 B99 开工回写：可判帧数经仅关键字可选入参 judged=None（{"n_judged", "min_judged"}）传入——per_result 是 compute_per 的产出、被失效登记与溯源消费，形状不改；judged 缺省时行为与输出逐位不变，给定时输出增 comparable／incomparable_reason 两键、basis 增 insufficient_judged_frames；入参非法（形状错）→ValueError〕
      - 调用方：_make_failure_cb（两处：样本数口径不传 judged、帧数口径传 judged）、execute_gb42590_protocol 与 execute_scenario 的阈值预检〔2026-11-25 B99 批间门更正：原只写 _make_failure_cb〕
      - tested 策略：自有单测
      - 核验命令：测试: check_failure（继承 R174：某档仅 6 帧可判→comparable=false、阶梯继续、后续可比档仍可判失效；sim 读数逐位相同）
      〔2026-11-25 B99 实现回写：judged 给定时先于既有样本不足判定；judged 的两个值须为内置 int（bool 拒、numpy 整数亦拒）；键集报错消息带收到的键集〕
  - **_open_dut_source** [L1|改造]（既有子函数首次入树）
    - 职责（现状→目标态）：现状：按 dut.source 选驱动并建 dut 迭代器。改造：读取并校验 `dut.link_ready_timeout_s`（正有限数秒，缺省 20；非法→ProtocolError），随数据源信息透出，供 execute_gb42590_protocol 调 wait_for_link_ready 使用。
    - 签名意图：输入: 运行上下文（场景 dut 节）/ 输出: dut 迭代器与源信息（含 link_ready_timeout_s）/ 错误: 配置非法→ProtocolError（沿既有）。
    - tested 策略：上游覆盖: execute_gb42590_protocol
    - 核验命令：上游覆盖: execute_gb42590_protocol（继承 R181）
      〔2026-11-25 B101 开工回写：返回保持二元组（迭代器, source）不变——调用方四处：协议两处（R181 等连通前取源＋阶段③）与 execute_scenario 两处自定义梯度路径〔2026-11-26 门处置勘正：原写三处——R181 接线后协议内多一处，“调用方”行已同步〕；校验经模块内叶 _link_ready_timeout_s，职责里“随数据源信息透出”改为协议经该叶取值〕
    - 调用方：execute_gb42590_protocol（两处：R181 等连通前取源＋阶段③）；execute_scenario（run_demo 的自定义梯度／距离等路径，两处）
    - **_link_ready_timeout_s** [L2|新增]（模块内叶——2026-11-25 B101 开工快速通道补列）
      - 职责：读取并校验 dut.link_ready_timeout_s：缺省 20 秒；须为正有限数（bool 拒、超大 int 拒；数字串按场景校验口径宽容）。
      - 签名意图：输入: 运行上下文 / 输出: float 秒 / 错误: 非法→ProtocolError（消息点名键、带收到的值）。
      - 调用方：_open_dut_source（入口校验）；execute_gb42590_protocol（取值）
      - tested 策略：自有单测
      - 核验命令：测试: execute_gb42590_protocol 族
      〔2026-11-25 B101 实现回写：数字类型按内置 int/float 严格判定（bool 拒；不复用接受任意 Real 的 _finite_number——与 B99／B100 的校验口径一致）；键在位但值为 None 按非法（不当作缺省）；十进制位数超 sys.get_int_max_str_digits 的天文 int，repr 自身会抛——错误消息兜底为“<int 位长 bit>”，保证只抛 ProtocolError〕
  - **_baseline_rows** [L1|改造]（既有子函数——2026-11-25 B99 开工快速通道补列：原划分未列；基线 judge_window 事件的包级区间需要它透出增量）
    - 职责（改造后目标态）：基线窗口 KPI 行读回：kpi.csv → 基线判据输入行。既有投影 judge_per／rssi_dbm／source 逐字不变；R176 ②：另透出 sent_delta／lost_delta／err_delta（取不到或非整数写 None），供基线 judge_window 事件计包级计数。run_baseline_check 只读既有三键，判定与输出不变。
    - 签名意图：输入: run 目录 / 输出: 行列表（既有三键加三格增量）/ 错误: 无（文件缺失→空列表）。
    〔2026-11-25 B99 实现回写：增量解析器为模块内叶 _opt_int（空、纯空格或非整数写法→None，允许负号；带首尾空格的整数文本可解析）；基线门槛不另注入 threshold_cfg——run_baseline_check 的缺省即 ceil(0.8×min_frames)，协议侧算出的有效门槛只用于基线 judge_window 事件的可比性（原注入行与缺省恒同值，变异检查抓不到、已删）〕
    - 调用方：execute_gb42590_protocol（基线窗后）
    - tested 策略：上游覆盖: execute_gb42590_protocol
    - 核验命令：上游覆盖: execute_gb42590_protocol（继承 R176 ②“每档（含基线）新增一条 judge_window 事件”）
  - **_opt_int** [L2|新增]（模块内叶——B99 随 _baseline_rows 改造新增；2026-11-25 B99 批间门快速通道补列）
    - 职责：kpi.csv 整数单元格→int 或 None：只认可带首尾 ASCII 空白与正负号的 ASCII 数字串（看不懂的写法当缺失；int() 的宽松口径不采用）。
    - 签名意图：输入: 单元格文本 / 输出: int 或 None / 错误: 无。
    - 调用方：_baseline_rows
    - tested 策略：上游覆盖: execute_gb42590_protocol
    - 核验命令：上游覆盖: execute_gb42590_protocol
  - **_opt_exposed** [L2|新增]（模块内叶——2026-11-25 B99 批间门补列：基线回读行带上逐帧暴露判定）
    - 职责：kpi.csv 第 12 列 exposed 的单元格→bool 或 None（"1"→True、"0"→False，其余 None）。
    - 签名意图：输入: 单元格文本 / 输出: bool 或 None / 错误: 无。
    - 调用方：_baseline_rows
    - tested 策略：上游覆盖: execute_gb42590_protocol
    - 核验命令：上游覆盖: execute_gb42590_protocol
  - **_sample_has_counts** [L2|新增]（模块内叶——2026-11-25 B99 批间门补列）
    - 职责：样本是否带 sent／err 整数计数（与 _aggregate_window 计数路的判定同式）。
    - 签名意图：输入: 样本 dict / 输出: bool / 错误: 无。
    - 调用方：_exact_ratio_per
    - tested 策略：上游覆盖: execute_gb42590_protocol
    - 核验命令：上游覆盖: execute_gb42590_protocol
  - **_exact_ratio_per** [L2|新增]（模块内叶——2026-11-25 B99 批间门处置·对抗 I-2）
    - 职责：比值路窗（窗内没有任何样本带整数计数）的精确均值 PER——可判帧 judge_per 的 math.fsum 均值；非比值路或无可判帧→None。判据回调用它覆写 per_result 的 per（并记 judge_basis=mean_of_frame_ratios、n_error=None、n_total=可判帧数）：真串口链判据阈值 10% 自此按字面生效（_aggregate_window 的“比值和四舍五入”近似等效阈值约 5–6%）；sim 计数路与混合窗不动。
    - 签名意图：输入: 窗内样本列表、归一后行列表 / 输出: float 或 None / 错误: 无。
    - 调用方：_make_failure_cb
    - tested 策略：上游覆盖: execute_gb42590_protocol
    - 核验命令：上游覆盖: execute_gb42590_protocol（继承 R174“可比档 per_mean ≥ 10%”判据的字面口径）

## 功能块 run_baseline_check（改造承载·可判帧门槛）← R174

（R174：真串口链帧数口径下，基线放行须可判帧达到门槛。存量：基线放行 15 次里 12 次凭单帧（2026-11-24 快照）。既有原因码 insufficient_baseline_frames 与 insufficient_baseline_samples 语义不变。）

- **run_baseline_check** [L0|改造]
  - 职责（改造后目标态）：基线健康判定。真串口链帧数口径：帧数不足→insufficient_baseline_frames（沿既有）；帧数够而可判帧 n_judged < min_judged（=ceil(0.8×min_frames)）→passed=false、stop_reason=insufficient_baseline_judged（新原因码）；可判帧够且 per_mean < 基线阈值（0.05）→放行，否则 baseline_per_exceeded（沿既有）。返回形状不增键（n_judged 既有、帧数即 n_samples）〔2026-11-25 B99 批间门更正：原写“返回值增 n_judged 与 n_frames”〕。sim 样本数口径逐位不变。
  - 签名意图：输入: 基线窗行或样本、min_frames、min_judged、基线阈值 / 输出: 既有报告 dict（passed／per_mean／n_samples／n_judged／violations／stop_reason／advice，带 source 的行另附 dut_source／window_basis）〔2026-11-25 B99 批间门更正：原写“{passed, per_mean, n_judged, n_frames, stop_reason}”〕 / 错误: 无（结论以返回值表达）。〔2026-11-25 B99 开工回写：min_judged 经 threshold 可选键传入（缺省 ceil(0.8×min_frames)）；返回形状不增键——n_judged 既有、帧数即 n_samples；帧数口径下 n_judged=0 仍为 insufficient_baseline_samples，1≤n_judged<min_judged 才是 insufficient_baseline_judged；threshold 形状错仍 ValueError〕
  - 调用方：execute_gb42590_protocol（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: baseline_check（继承 R174：10 帧仅 7 帧可判→拒收 reason=insufficient_baseline_judged；8 帧可判且 PER<5%→放行；sim 逐位相同）

## 功能块 tx_watchdog（新增）← R178

（R178：window 模式下发射由线程循环产出、收到停止信号才停；若异常路径没把停止信号发出去，干扰机会一直开着。本块是防故障安全网，不是授权预算。上限参数可注入，测试用短超时。）

- **tx_watchdog** [L0|新增]
  - 职责：发射看门狗编排：每档发射开始时为本档上弦（单档上限 20 秒），把本档已发射时长累计到单轮账上并对照单轮上限（240 秒）；任一超限即置 stop_event 停发射，并经回调记 `tx_watchdog{scope, elapsed_s}` 事件；本档正常结束则撤弦并把实际发射时长计入累计。跨档的单轮累计账由调用方持有并传入。
  - 签名意图：输入: stop_event、上限 {level_s: 20, run_s: 240}、触发回调、单轮累计账 / 输出: 看门狗句柄 {cancel(), elapsed_s}〔2026-11-25 B100 实现回写：句柄另含 fired() 与 scope()（可调用）；仅当 on_trip 抛过异常时另含 "trip_error"（repr 字符串）〕〔2026-11-25 B100 批间门回写：句柄另含 settle(tail_s)——把“撤弦之后才停下的那段发射”补进累计账，只在撤过弦且未触发时有效、只补一次；cancel() 记的是撤弦那一刻的时长〕 / 错误: 入参不合格→ValueError（validate_watchdog_setup，先于任何停旗与定时器）〔B100 实现回写：原写“无”〕；触发路径本身不抛（回调异常留档句柄）。
  - 调用方：start_level_emission（window 档上弦——由 execute_gb42590_protocol 的每档发射钩子逐档触发）；撤弦经句柄由 stop_level_emission 调 cancel()〔2026-11-25 B100 实现回写：原写“execute_gb42590_protocol（start_level_emission 上弦、stop_level_emission 撤弦）”〕
  - tested 策略：自有单测
  - 核验命令：测试: tx_watchdog（继承 R178：窗凑不齐时用注入短超时验证 stop_event 被置、线程退出、事件在盘；累计超时同理；正常六档不触发）
  〔2026-11-25 B100 开工回写：limits 须齐备 level_s 与 run_s（正有限数）；run_budget 为调用方持有的 {"emitted_s"}；有效计时＝min(level_s, run_s − emitted_s)，余量已 ≤0 则立即触发；到点 scope 由 check_run_emission_budget 判定（单轮账先到顶→run，否则 level）；句柄另含 elapsed_s() 与 fired()；cancel() 未触发时把实际发射时长累加进累计账、已触发不累加；另设公开的 validate_watchdog_setup 供 start_level_emission 发射前校验〕
  〔2026-11-25 B100 实现回写：到点 scope 的定法——有效计时被单轮余量截短（effective < level_s）即 run，不做“已发射＋本次计时 ≥ 上限”的浮点求和比较（半 ulp 平局会把 run 误判成 level）；arm_level_watchdog 与 check_run_emission_budget 另有直接单测（tests/tx_watchdog/），下方两叶的“上游覆盖”据此更正为自有单测〕
  〔2026-11-25 B100 批间门回写：上弦时以 check_run_emission_budget(emitted, 0, run_s) 的 exceeded 判“单轮账是否到顶”（到顶即立即触发）；到点 scope 仍取“有效计时是否被余量截短”，不取 exceeded；余量恰等单档上限的精确平局报 level。对抗审查实测的未登记限界——**停发射的粒度是一整块 IQ**（置停旗后要把在途的一块发完才退出，块长＝dwell_s 秒、缺省 5 秒；单档上限 20 秒实际最长约 25 秒），见 tracker B100 节登记〕
  - **arm_level_watchdog** [L1|新增]
    - 职责：单档计时器：起一个到时置 stop_event 并调用触发回调（scope=level、elapsed_s）的定时器；到时前取消则无事。已触发后的 cancel() 等到点回调收尾（至多 2 秒）再返回——回调出错时 trip_error 是事后补键，这样调用方读得到〔2026-11-25 B100 批间门回写〕。
    - 签名意图：输入: stop_event、单档上限秒、触发回调 / 输出: 可取消句柄 {cancel, elapsed_s, fired, scope}——cancel() 幂等、返回自上弦起秒数、真正撤掉定时器线程（daemon 的 threading.Timer）〔2026-11-25 B100 实现回写〕 / 错误: 入参不合格→ValueError（先于起定时器）〔B100 实现回写：原写“无”〕。
    - 调用方：tx_watchdog
    - tested 策略：自有单测（tests/tx_watchdog/test_arm_level_watchdog.py）〔B100 实现回写：原写“上游覆盖: tx_watchdog”〕
    - 核验命令：测试: tests/tx_watchdog/test_arm_level_watchdog.py → 26 passed（另经上游 tx_watchdog 覆盖）〔2026-11-25 B100 批间门更正：原写“上游覆盖: tx_watchdog”〕
  - **check_run_emission_budget** [L1|新增]
    - 职责：单轮累计判定（纯函数）：已累计发射时长加本档已过时长达到单轮上限→exceeded 为真（恰等算超限）。〔2026-11-25 B100 批间门更正：原写“→应触发（scope=run）”——到点的 scope 不取本函数的 exceeded（浮点求和在半 ulp 平局处会把 run 误判成 level）；生产路径两处取用：tx_watchdog 上弦时以 exceeded 判“账是否到顶”，到点上报的 elapsed_s 取 total_s〕
    - 签名意图：输入: 已累计秒、本档已过秒、单轮上限秒 / 输出: {"exceeded": 是否超限（总时长 ≥ 上限）, "total_s": 总时长} / 错误: 负数、非有限、bool 或上限非正→ValueError 点名参数。
    - 调用方：tx_watchdog（上弦时取 exceeded 判“账是否到顶”、到点取 total_s 作累计时长）；start_level_emission（起发射线程之前以同一判定决定是否先置停旗）〔2026-11-25 B100 批间门回写：原写“tx_watchdog（到点取累计时长）”〕
    - tested 策略：自有单测（tests/tx_watchdog/test_check_run_emission_budget.py）〔2026-11-25 B100 实现回写：原写“上游覆盖: tx_watchdog”〕
    - 核验命令：测试: tests/tx_watchdog/test_check_run_emission_budget.py → 37 passed（另经上游 tx_watchdog 与 start_level_emission 覆盖）〔2026-11-25 B100 批间门更正：原写“上游覆盖: tx_watchdog”〕
  - **validate_watchdog_setup** [L1|新增]（模块内公开函数——2026-11-25 B100 批间门补列：公开且跨三个模块调用，批内未单列）
    - 职责：发射前校验看门狗参数——stop_event 具可调用的 set()；limits 为 dict 且齐备 level_s 与 run_s（均为正有限数，bool 拒、超大 int 拒）；on_trip 可调用；run_budget 为含 emitted_s（非负有限数）的 dict。只校验、不起定时器、不置停旗。
    - 签名意图：输入: stop_event、limits、on_trip、run_budget / 输出: None / 错误: 任一项不合格→ValueError（消息点名参数、带收到的值）。
    - 调用方：start_level_emission（起发射线程之前）；tx_watchdog（开头）
    - tested 策略：自有单测（tests/tx_watchdog/test_tx_watchdog.py 的校验用例）
    - 核验命令：测试: tests/tx_watchdog/test_tx_watchdog.py

## 功能块 wait_for_link_ready（新增）← R181

（R181：正式编排从启动到查基线只隔 0.75 或 5.7 秒，没有"等链路连通"这一步；直测要先同步冷启动、等约 10 秒关联。本函数只消费帧、不发射、不落盘；事件由调用方记。）

- **wait_for_link_ready** [L0|新增]（叶子）
  - 职责：真串口链"等链路连通"：从 dut 迭代器逐帧取 KPI 帧，遇到流首帧之后首个 sent_delta>0 且 per_note 非 counter_reset、非 counter_reset_err 的帧即判连通〔2026-11-26 B105·R182 修复 F2 回写（9dd976a）：**流首帧不作连通帧**——串口驱动给流首帧带的是绝对计数，只用来定计数基线，无论它带绝对计数、增量 0 还是 counter_reset 一律跳过；原句“遇到首帧…即判连通”据此读。原因：开串口瞬间常先到一段陈旧突发（同一条 KPI 行重复几百遍），旧判据把突发里的流首帧当成连通，基线窗随即被增量 0 的不可判帧填满而拒收（零发射真串口预演实测）；代价＝连通时刻晚一个帧周期〕，返回 {ready: True, waited_s}；取到超时仍无、或流首帧之后帧流即终结→{ready: False, waited_s: 实际经过的秒数}。被消费的帧不再交回基线窗。
  - 签名意图：输入: dut 迭代器、超时秒（缺省 20）/ 输出: {ready, waited_s} / 错误: 读线程异常原样上抛（此时尚未发射）。
  - 调用方：execute_gb42590_protocol（协议起点之后、基线窗之前）
  - tested 策略：自有单测（合成串口流）
  - 核验命令：测试: wait_for_link_ready（继承 R181：3 秒后出帧→waited_s≈3 且基线照常〔脚本流要多给一帧：流首帧只定基线〕；恒 sent_delta=0→超时且发射调用次数为 0；sim 路径事件序列逐位相同；陈旧突发之后连通、流首帧之后流终结即未连通——B105 修复 F2 的用例）
  〔2026-11-25 B101 开工回写：取帧抛 StopIteration 时按串口流既有约定分两种：`getattr(dut_iter, "per_tick_idle", False)` 为真＝活跃流本拍无帧→视为尚未连通、等到截止，不提前判未连通；为假＝流已终结（耗尽／读线程错误终态／已 close，或缺该属性的生成器流）→立即返回未连通〔开工后更正：原写“一律等到截止”〕；waited_s 自调用起算（单次取帧至多阻塞约 0.5 秒，故可略超超时值）；入参 timeout_s 须为正有限数（否则 ValueError）、dut_iter 须可迭代（否则 TypeError）；判连通的两条件读原始 KPI 帧的 sent_delta 与 per_note（缺键按不满足计）〕

## 功能块 validate_scenario_schema（改造承载）← R173, R180, R193

（三条需求都在信封键集合上加键：R173 的 emission_span 与 window 模式的 dwell_s 窗长校验、R180 的 dut.link_ready_timeout_s、R193 的 sigmf_path 与 speed。load_scenario 另有一套同名 _ENVELOPE_KEYS（只摘出五个键），sigmf_path 与 speed 须两处同步，见功能块 load_scenario。）

- **validate_scenario_schema** [L0|改造]
  - 职责（改造后目标态）：场景校验。新增三项：①信封键 `emission_span`（枚举 burst 或 window，缺省 burst；非法值→校验错误）；window 模式下校验 `dwell_s ≥ judge_min_samples × 0.5 秒`，否则报 `dwell_shorter_than_window`；②信封键 `sigmf_path`（非空字符串）与 `speed`（正有限数），命令行回放用；③`dut.link_ready_timeout_s`（正有限数，缺省 20）。其余校验零变；不带新键的旧场景校验结果逐位不变。
  - 签名意图：输入: 场景 dict / 输出: 校验结果（既有）加新增三项的错误项 / 错误: 沿既有（错误列表，不抛）。
  - 调用方：load_scenario（沿既有）〔2026-11-25 B96 批间门勘正：外部调用点两处——load_scenario.py:210 与 run_demo.py:940（_normalize_scenario_object，dict 入口 run_scenario 与操控台走此），另有 components 递归自调用一处；原句只列一处系划分时漏报〕
  - tested 策略：自有单测
  - 核验命令：测试: scenario_schema（继承 R173 验收①"dwell_s 小于窗时长的 window 场景被拒"、R180 验收①"两场景通过校验，emission_span 非法枚举值被拒"、R193 pytest）
  - **_check_envelope_keys** [L1|改造]（既有子函数首次入树）
    - 职责（现状→目标态）：现状：信封键形状检查。改造：增 emission_span、sigmf_path、speed 三键的形状与枚举检查，增 dut.link_ready_timeout_s 的数值检查，增 window 模式的 dwell_s 窗长检查。
    - 签名意图：输入: 场景 dict、错误列表 / 输出: 无（就地追加错误项）/ 错误: 无。〔2026-11-25 B96 批间门勘正：“错误: 无”对既有路径不成立——distances 元素为超出 float 范围的 int 时 _envelope_number 抛 OverflowError（既有潜伏问题，已登记待裁决）；B96 新增的 emission_span 与 dut.link_ready_timeout_s 两处检查不因超大 int 抛出〕
  - 公开名（2026-11-25 B96 批间门补登）：EMISSION_SPAN_WHITELIST——emission_span 取值白名单 {burst, window}，入模块 __all__；execute_gb42590_protocol 随 B97 import 做同源枚举，协议侧不另抄。
    - 调用方：validate_scenario_schema
    - tested 策略：上游覆盖: validate_scenario_schema
    - 核验命令：上游覆盖: validate_scenario_schema

## 功能块 esp32_wifi_firmware（改造承载·发包节拍）← R179

（R179：KPI 帧上报周期 500 ms 不变，只改发送节点的发包节拍。改完须重编译并烧录两块 ESP32；任一项验证不过则回退 500，并把 ESP 场景判据窗改为 24 帧。NRF24 固件不动。）

- **esp32_wifi_firmware** [L0|改造]
  - 职责（改造后目标态）：固件工程主体不变（节点角色配置、WiFi 与串口初始化、主循环编排）；发送节点的发包节拍常量 `kTxIntervalMs` 由 500 改为 100（每秒 10 包）；构建与烧录说明同步两角色重烧。
  - 签名意图：沿既有。
  - 调用方：演示者烧录命令（沿既有）
  - tested 策略：编译级（pio run）
  - 核验命令：测试: firmware_esp32（继承 R179 验收①"platformio 构建通过"）
  - **udp_stream_task** [L1|改造]（C++）
    - 职责（改造后目标态）：发送节点业务流：定长 UDP 载荷（含递增 seq）按节拍常量 100 ms 发往接收节点地址；发送失败与 WiFi 掉线计数并重连，沿既有。
    - 签名意图：沿既有。
    - 调用方：esp32_wifi_firmware（发送角色主循环）
    - tested 策略：编译级；真机听窗随 R179 验收②
    - 核验命令：上游覆盖: firmware_esp32＋真机听窗 60 秒读数（继承 R179 验收②：帧间隔 500±50 ms、每帧 sent_delta≈5、无复位横幅、无 counter_reset、基线 PER<5%）

## 功能块 normalize_kpi（改造承载·kpi 行增列）← R176

（R176：kpi.csv 末尾追加 sent_delta、lost_delta、err_delta、exposed 四列；前 8 列名与顺序逐字不变，旧文件缺列按空值读。）

- **normalize_kpi** [L0|改造]
  - 职责（改造后目标态）：KPI 行组装。在既有十键之后追加四键〔2026-11-25 B98+ 批间门勘正：原写“八键”——归一行 dict 既有十个键，csv 只取其中七键与 meta.per_note 凑成 8 列〕：sent_delta、lost_delta、err_delta（取样本同名键，缺则空）与 exposed（样本带帧到达时刻时经 frame_exposed 判定，否则空）。既有键名、顺序、取值逐字不变。〔2026-11-25 B98+ 回写：归一行 dict 既有十键（csv 只取其中七键与 meta.per_note 凑成 8 列——rpd、jsr_db、meta 不入 kpi.csv），四键追加在 dict 尾部；“缺则空”指 None，空串由写行处转；exposed 取当前登记区间 current_emission_span()、上一帧到达时刻传 None（按标称帧周期回推帧起点）〕
  - 签名意图：输入: 样本 dict（沿既有，可带 sent_delta、lost_delta、err_delta、frame_ts）/ 输出: kpi 行 dict（既有十键加新四键）/ 错误: 沿既有〔2026-11-25 B98+ 回写：样本 frame_ts 在位但非有限实数→KpiError（frame_exposed 的域校验包入本函数错误族；KpiError 是 ValueError 子类，既有捕获方零变）〕。
  - 调用方：record_run_streams、execute_scenario、execute_gb42590_protocol（均沿既有——3 个文件 4 处；2026-11-25 B98+ 回写）
  - tested 策略：自有单测
  - 核验命令：测试: normalize_kpi（继承 R176：kpi 表头前 8 列逐字不变；sim 运行的 kpi 前 8 列与改前逐字相同）

## 功能块 drive_nrf24_link + drive_esp32_link（改造承载·样本携带原始增量）← R176

（R176 的上游：两个驱动都已算出发包与丢包增量，但组装样本时即弃（drive_nrf24_link.py 第 269–271 行算、第 305–311 行不带；drive_esp32_link.py 第 131–132 行算、第 133–142 行不带）。新键用 delta 后缀，不占用 sample["sent"] 与 sample["err"]，_aggregate_window 的既有分流零变。）

- **drive_nrf24_link** [L0|改造]
  - 职责（改造后目标态）：NRF24 帧流消费：既有三分类（counter_reset、blocked、no_delta）与比值计算零变〔2026-11-25 B98 批间门勘正：实为四类——另含 delta_overflow（lost 增量>sent 增量）〕；样本 dict 增带 `sent_delta`、`lost_delta`（算出后不再即弃）与 `frame_ts`（本帧到达的主机单调毫秒）。〔2026-11-25 B98 勘正：frame_ts＝读线程入队时打的到达时刻（StampedLine.arrival_ts，见 start_serial_line_reader 演进轮⑭ 补注）；lines 源无该属性→样本不带 frame_ts 键〕
  - 签名意图：沿既有（样本 dict 增三键）。
  - 调用方：execute_gb42590_protocol._open_dut_source（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: drive_nrf24_link（继承 R176 键集钉住）
- **drive_esp32_link** [L0|改造]
  - 职责（改造后目标态）：ESP32 帧流消费：既有分类（delta_overflow、counter_reset_err、blocked、no_delta）与比值计算零变〔2026-11-25 B98 批间门勘正：另含 counter_reset（sent 计数回退）——共五类〕；样本 dict 增带 `sent_delta`、`err_delta` 与 `frame_ts`。〔2026-11-25 B98 勘正：frame_ts＝读线程入队时打的到达时刻（StampedLine.arrival_ts）；lines 源无该属性→样本不带 frame_ts 键〕
  - 签名意图：沿既有（样本 dict 增三键）。
  - 调用方：execute_gb42590_protocol._open_dut_source（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: drive_esp32_link（继承 R176 键集钉住）

## 功能块 record_run_streams（改造承载）← R176, R188

（两处改动：①kpi.csv 的表头与行写入跟上新四列（KPI_HEADER、_advance 建表、append_kpi_rows 重追加）；②录制起点——现生产调用 build_recording_facts 时不传 window，jam:window_start_ts 因此恒为空；改为录制开始时取主机单调毫秒，经 facts.window 透出。采集泵、监测块处理、对齐、停写簿记零变。）
  〔2026-11-26 B109 批间门回写（接线波 Ruling 曾声明“responsibility record_run_streams 条回写”、此前未落）：录制窗口由 record_run_streams **直接写进 facts**——进入录制分支前写 facts["window"]={start_ts: 录制分支入口新取的一次主机单调毫秒, end_ts: 同值}（不经 build_recording_facts._valid_window；仅 backend 为 b210 且调用方没自带 facts 时写，sim／replay 的 facts.window 保持 None），采集收束处（_recording_stream 因 done 收束时）把 end_ts 更新为采集终点；原因＝write_sigmf_recording 是流式 tee、在采集循环之前就建 meta，captures 的 jam:window_start_ts 取自那一刻的 facts.window。另：facts["kpi_source"] 为 None 时由本函数用已校验的被测源名回填（_fill_kpi_source——场景没声明 dut、被测源经 ctx 直给时；sim 路径也回填成 "sim"，按 R189 写入层给 sim 档写 jam:kpi_source=sim；场景已声明的不覆盖）。上文“经 facts.window 传给 build_recording_facts”据此读作“写进传给 write_sigmf_recording 的 facts”〕

- **record_run_streams** [L0|改造]
  - 职责（改造后目标态）：运行流录制（监测、KPI、录音），在既有职责上增两处：表头与行写入含新四列；录制开始时取主机单调毫秒作为录制窗口起点，经 facts.window 传给 build_recording_facts 与 write_sigmf_recording。其余零变。
  - 签名意图：沿既有（facts 增 window 与 judge_window 事件透出）。
  - 调用方：run_demo（采集阶段两处）、execute_gb42590_protocol（基线窗）（均沿既有；2026-11-25 B98+ 批间门勘正：原写 execute_scenario——它不调用本函数）
  - tested 策略：自有单测
  - 核验命令：测试: record_run_streams 族（继承 R176"kpi 回读形态逐位零变、sim 前 8 列逐字相同"与 R188"window_start_ts 非 None"）
  - **_advance** [L1|改造]（既有子函数首次入树）
    - 职责（现状→目标态）：现状：kpi.csv 建表与逐行写入。改造：表头用追加四列后的 KPI_HEADER，行按同序序列化，缺键写空。〔2026-11-25 B98+ 回写：exposed 单元格经 _exposed_cell——None→空、True→"1"、False→"0"，与 append_kpi_rows 共用；三格增量缺键写空、负数如实；record_run_streams 函数体零 hunk（改造落在模块常量 KPI_HEADER 与两个子函数）〕
    - 签名意图：沿既有。
    - 调用方：record_run_streams（录制路经 _recording_stream 逐 tick 调用；非录制路在本函数内调用）〔2026-11-25 B98+ 批间门勘正：原漏 _recording_stream〕
    - tested 策略：上游覆盖: record_run_streams
    - 核验命令：上游覆盖: record_run_streams
  - **_exposed_cell** [L2|新增]（模块内叶——2026-11-25 B98+ 批间门补列：B98+ 随 _advance／append_kpi_rows 改造新增，当时未单列）
    - 职责：exposed 单元格映射（纯函数）：None→空串（样本无帧到达时刻，无从判重叠，不得落 "0" 冒充未暴露）、True→"1"、False→"0"；_advance 与 append_kpi_rows 两处写行共用。
    - 签名意图：输入: 归一行的 exposed 取值（bool 或 None）/ 输出: 单元格字符串 / 错误: 无。
    - 调用方：_advance、append_kpi_rows
    - tested 策略：上游覆盖: record_run_streams
    - 核验命令：上游覆盖: record_run_streams
  - **append_kpi_rows** [L1|改造]
    - 职责（改造后目标态）：kpi.csv 重追加行：行序列化含新四列（缺键写空）；既有调用点语义零变。
    - 签名意图：沿既有。
    - 调用方：run_demo（沿既有）
    - tested 策略：上游覆盖: record_run_streams
    - 核验命令：上游覆盖: record_run_streams

## 功能块 execute_scenario（改造承载·距离档 kpi 行写入）← R176

- **execute_scenario** [L0|改造]
  - 职责（改造后目标态）：仅一点改动：距离档的 kpi 行写入（append_distance_kpi_rows）按新表头序列化，新四列写空；其余零变。
  - 签名意图：沿既有。
  - 调用方：run_demo（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: execute_scenario 族（继承 R176"kpi 回读形态逐位零变"）
  - **append_distance_kpi_rows** [L1|改造]
    - 职责（改造后目标态）：距离档 kpi 行追加：列序与新表头一致，新四列为空。〔2026-11-25 B98+ 回写：单元格由模块内叶 _distance_kpi_cells 装配——改动实际落在该叶（尾部追加四个空串），append_distance_kpi_rows 函数体零 hunk；调用点 run_demo 与 _run_distance 两处（沿既有）〕
    - 签名意图：沿既有。
    - 调用方：execute_scenario._run_distance、run_demo（采集后重追加距离档行）（2026-11-25 B98+ 批间门勘正：原只写前者）
    - tested 策略：上游覆盖: execute_scenario
    - 核验命令：上游覆盖: execute_scenario
  - **_distance_kpi_cells** [L2|改造]（模块内叶——2026-11-25 B98+ 快速通道补列：原划分把改动点写在 append_distance_kpi_rows 名下，单元格装配实际在此）
    - 职责：distance 档 KPI 行 → KPI_HEADER 列序单元格（None→空串）。R176（改造后）：尾部四格恒空串（距离档行是逐档汇总，没有逐帧增量与帧级暴露）；既有 8 格逐字不变。
    - 签名意图：输入: kpi 行 dict 与源名 / 输出: 12 个单元格的 list / 错误: 无。
    - 调用方：append_distance_kpi_rows
    - tested 策略：上游覆盖: execute_scenario
    - 核验命令：上游覆盖: execute_scenario

## 功能块 build_report（改造承载）← R175, R177

（存量事实：逐档窗只以 power_step 的时间戳为界，末档 window_end 为空，因此延伸到文件末（build_report.py 第 420–421 行）；全仓没有代码拿 ladder_stop 或 protocol_stop 作窗上界。需求 R175"内容"所引 recompute_failure_aggregates 已于 B54 删除。失效电平对比节的节体由 shared render_failure_section 单一生成，报告与溯源校验同源，新列也走这条线。）

- **build_report** [L0|改造]
  - 职责（改造后目标态）：报告生成，增三处：①逐档统计窗（实测链路质量对照节）的窗上界取事件 `ladder_stop` 的时间戳，无则 `protocol_stop`，两者皆无则沿文件末并标注 `window_end=file_end`，停机后的 kpi 行不计入；②失效电平对比节每格增列（可判帧数与帧数、发包数、丢包数、PER、置信区间、是否可比），格数据经 shared judge_cells_from_events 取自 `judge_window` 事件，节体交 shared render_failure_section 渲染；不可比档写"不可比"不出数字，没有 judge_window 事件的存量档新列写"—"不回算。sim-only 运行的报告逐字不变。〔B102 批间门处置回写：③实测对照节在口径行之后出“阶梯口径：…”行——按 read_stopped_early 的结果：新 run 写“判据触发后继续扫描到末档（未早停）”、存量早停 run 写“判据触发即停（存量早停 run）”、没有协议结果不出；协议结果取 result[scenario_result][result]。生产路径尚不出该行——run_demo._report_payload 的 payload 不带 scenario_result，输入补线随 B103（门口代批）〕〔2026-11-26 B103 实现回写：②的格只在 run 的 kpi.csv 有真串口行时才取（_has_real_serial_rows，与实测对照节同一判别），否则 cells=None、渲染器输出与改前逐字相同；生产 run 的失效节几乎都是单样式结论行、没有跨样式对比表——逐格数字在“失效档判据窗表”上出（每个失效条目一行，主会话批内补的口径）；实测对照节的输入经 _measured_section 收口（新增私有助手），build_report 与验证器同调；调用方 run_demo._report_payload 自本批起把协议结果放进报告 payload（此前不带——③的阶梯口径行在生产路径因此不生效）〕
  - 签名意图：沿既有。
  - 调用方：run_demo._execute_stage（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: build_report 族（继承 R175 pytest 与存量复算、R177"带 judge_window 的 run 报告含上述列且逐格等于事件值；sim 报告逐字相同"）
  〔2026-11-26 B102 开工回写：①逐档窗上界＝ladder_stop 的 ts，无则 protocol_stop 的，皆无则沿文件末并标注 window_end=file_end；停机后的 kpi 行不进任何窗。②实测对照节表格既有四列不动、右起增六列（可判帧数/帧数｜发包数｜丢包数｜判据窗 PER｜置信区间｜是否可比），数字经 shared judge_cells_from_events 取自 judge_window 事件并按档序号对应；没有对应格的档走存量口径（区间为帧级、后标“（帧级）”，发包数／丢包数写“—”）；不可比档新增各列写“不可比”不出数字；sim-only 运行（无真串口行）实测节不出、报告逐字不变。③签名微调：_measured_link_md(kpi_rows, events, run_dir, *, stopped_early=None)。④build_report 从 result[scenario_result][result] 取协议结果、经 read_stopped_early 得 stopped_early（R200 移交项）：新 run 写“阶梯口径：判据触发后继续扫描到末档（未早停）”、存量早停 run 写“阶梯口径：判据触发即停（存量早停 run）”、没有协议结果不出这一行。⑤失效电平对比节的增列属 B103，本批不动。口径详 tracker B102 节开工 Ruling〕〔批间门处置：本注原挂在块首（条目之前），现移入 build_report 条目〕
  - **_measured_link_md** [L1|改造]（既有子函数首次入树）
    - 职责（现状→目标态）：现状：实测链路质量对照节的 Markdown 生成，末档窗延伸到文件末。改造：窗上界按 ladder_stop 或 protocol_stop 截断；每格经 judge_cells_from_events 增列。
    - 签名意图：签名微调 _measured_link_md(kpi_rows, events, run_dir, *, stopped_early=None)（其余沿既有）〔2026-11-26 B102 批间门处置回写〕
    - 调用方：build_report
    - tested 策略：上游覆盖: build_report
    - 核验命令：上游覆盖: build_report（继承 R175 pytest"末档后追加 N 行停机帧，重算末档 n 不含追加行；无 stop 事件形态带 window_end=file_end"）
  〔2026-11-26 B103 合入与门处置回写：阶梯口径行四种——存量早停 run／走完计划（有 ladder_stop 事件；reason 取 failure／truncated／complete／max_steps 都是走完）／中途中止（未早停而无 ladder_stop 事件）／无协议结果不出；新增六格文本调 shared judge_columns／judge_cell_columns（与失效节同一份实现）〕
  - **_has_real_serial_rows** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
    - 职责：run 是否真串口形态（kpi 行里有一条 _is_real_serial_row）——失效节取不取格、实测对照节出不出、验证器的取格判别与实测节比对都以它为准。
    - 签名意图：_has_real_serial_rows(kpi_rows) → bool
    - 调用方：build_report；verify_report_traceability（跨模块导入私有名——两侧同一判别、不各写一份）；_measured_link_md 经同一判别函数 _is_real_serial_row
    - tested 策略：上游覆盖: build_report
    - 核验命令：上游覆盖: build_report
  - **_measured_section** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
    - 职责：「实测链路质量对照」节的输入收口——协议结果取 result['scenario_result']['result']（dict 才经 read_stopped_early 读 stopped_early，读不了按 None）再调 _measured_link_md；build_report 与验证器同调（同一份代码出同一节）。
    - 签名意图：_measured_section(run_dir, kpi_rows, events, result) → str | None
    - 调用方：build_report；verify_report_traceability（跨模块导入私有名）
    - tested 策略：上游覆盖: build_report
    - 核验命令：上游覆盖: build_report
  - **_failure_md** [L1|改造]（既有子函数首次入树）
    - 职责（现状→目标态）：现状：失效电平对比节的 Markdown 生成。改造：格数据由入参 cells 传入（build_report 取——run 的 kpi.csv 有真串口行才取 shared judge_cells_from_events 的格，否则 None），节体交 shared render_failure_section 渲染，与 verify_report_traceability 的重生成同一出处。〔2026-11-26 B103 门处置勘正：原写“格数据…自 events 取得”〕
    - 签名意图：签名微调 _failure_md(failure_levels, missing, cells=None)——cells＝judge_cells_from_events 的格列表，缺省 None（不增列）〔2026-11-26 B103 实现回写〕
    - 调用方：build_report
    - tested 策略：上游覆盖: build_report
    - 核验命令：上游覆盖: build_report（继承 R177）
  - **failure_section_body** [L1|改造]（shared；模块 render_failure_section——旧 shared 条目以模块名登记，沿册不改）
    - 职责（改造后目标态）：失效电平对比节节体渲染（单一来源，build_report 与 verify_report_traceability 共用）：对比表每行增列可判帧数/帧数、发包数、丢包数、判据窗 PER、置信区间、是否可比（该样式条目恰一条且其档序号有同号格时按格填，否则“—”）；另有失效档判据窗表——每个失效条目一行（B103 批内补，主会话口径：生产 run 的失效节几乎都是单样式结论行、没有对比表）；cells 非空且没有一格可比时节体末尾追加“无可比档”注（R174 移交项）；不可比档与无事件档的呈现按 build_report 所述；条目↔格只认档序号（_judge_cell_for_step 是唯一一份对应逻辑）。
    - 签名意图：签名微调 failure_section_body(entries, cells=None)——cells＝judge_cells_from_events 的格列表（可为空列表），缺省 None 时输出与改前逐字相同 / 输出: 节体行列表（Markdown） / 错误: entries 非 list 或元素非 dict→ValueError（沿既有）；格的畸形值不猜不抛、如实写“—”〔2026-11-26 B103 实现回写〕
    - 调用方：build_report._failure_md；verify_report_traceability（failure_section_body）；build_report._measured_link_md（judge_cell_columns——实测对照节的新增六格，门处置起）
    - tested 策略：自有单测〔2026-11-26 B103 门处置勘正：原写“上游覆盖: build_report”——本条目自有单测 tests/shared/test_render_failure_section.py〕
    - 核验命令：测试: render_failure_section（tests/shared/test_render_failure_section.py，继承 R177）
  〔2026-11-26 B103 门处置回写：六格文本收成 shared judge_columns／judge_cell_columns 一份实现（实测对照节同调，不再自持副本）；计数格只认非 bool 的非负 int（超出 float 范围的整数同样不合格）、其余写“—”，可判帧数/帧数任一侧不合格整格“—”；区间留空时帧级口径写“—（帧级）”；失效档判据窗表的档序号格不合格写“—”，电平格有限实数带 dB、'unknown' 照写、其余写“—”；条目为空时不出失效档判据窗表；“不四舍五入”更正为“PER 与区间端点按四位小数呈现”〕
    - **judge_columns** [L1|新增]（shared 公开函数——2026-11-26 B103 门处置快速通道补列）
      - 职责：一档（一行）新增六格文本的唯一一份实现——失效电平对比表、失效档判据窗表、实测链路质量对照节三处都调它；不可比档前五格“不可比”；计数格只认非 bool 的非负 int、其余“—”；PER 与区间端点四位小数呈现；帧级口径区间格后缀“（帧级）”，区间留空时后缀照加；计数之间的一致性不在这里判。
      - 签名意图：judge_columns(n_judged, n_frames, n_sent, n_lost, per, wilson95, comparable, reason, frame_level) → list[str]（六格：可判帧数/帧数｜发包数｜丢包数｜判据窗 PER｜置信区间｜是否可比）
      - 调用方：render_failure_section.judge_cell_columns；build_report._measured_link_md（存量口径行）
      - tested 策略：自有单测
      - 核验命令：测试: render_failure_section
    - **judge_cell_columns** [L1|新增]（shared 公开函数——2026-11-26 B103 门处置快速通道补列）
      - 职责：一格（judge_cells_from_events 的格）的新增六格文本＝judge_columns 逐键取格，缺键按 None；后缀看格的 ci_basis。
      - 签名意图：judge_cell_columns(cell) → list[str]
      - 调用方：failure_section_body（对比表行、失效档判据窗表行）；build_report._measured_link_md
      - tested 策略：上游覆盖: failure_section_body
      - 核验命令：上游覆盖: failure_section_body
    - **_judge_cell_for_step** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
      - 职责：条目↔格按档序号对应的唯一一份逻辑——档序号合格（非负 int，bool 拒）且 cells 里恰有一格同 level_index→该格；否则 None（一对多不猜）。
      - 签名意图：_judge_cell_for_step(step, cells) → dict | None
      - 调用方：failure_section_body（对比表行、失效档判据窗表行）
      - tested 策略：上游覆盖: failure_section_body
      - 核验命令：上游覆盖: failure_section_body
    - **_failure_cell_table** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
      - 职责：失效档判据窗表的行——标题行、表头、分隔行、_failure_cell_rows 的数据行（每个失效条目一行：样式、档序号 _fmt_step、电平 _fmt_level、六格）、空行；只在条目非空时调用。
      - 签名意图：_failure_cell_table(entries, cells) → list[str]
      - 调用方：failure_section_body
      - tested 策略：上游覆盖: failure_section_body
      - 核验命令：上游覆盖: failure_section_body

## 功能块 build_link_quality_area（改造承载）← R175, R177

（存量事实：窗上界在 _read_power_steps，末档取无穷大（build_link_quality_area.py 第 163–170 行）。）

- **build_link_quality_area** [L0|改造]
  - 职责（改造后目标态）：仪表页"链路质量"卡片：逐档窗上界按 ladder_stop 或 protocol_stop 截断；每格增可判帧数、发包数、丢包数、置信区间、是否可比。新 run（有 judge_window 事件）直接取事件值；存量 run（无事件）沿既有聚合并给帧级区间（ci_basis=frames）。无数据空态不冒充，沿既有。
  - 签名意图：沿既有。
  - 调用方：create_console_app（仪表页）等沿既有
  - tested 策略：自有单测
  - 核验命令：测试: link_quality（继承 R175、R177）
  〔2026-11-26 B102 开工回写：①窗上界口径同 build_report 块（ladder_stop→protocol_stop→沿文件末并标注 window_end=file_end；停机后的 kpi 行不进任何窗）。②签名微调：_aggregate_by_step(samples, steps, *, cells=None)——cells 取 judge_cells_from_events 的输出；聚合结果每项在既有四键之外增 n_frames、n_judged、n_sent、n_lost、per、wilson95、ci_basis、comparable、incomparable_reason、source（judge_window 或 kpi_aggregate）；窗与格按档序号对应，一对多时不对应；没有格的窗走存量口径（帧级区间经 wilson_interval、ci_basis=frames）。③collect_link_quality 增一键 window_end={ts, source}，档位字典增 window_end，note 末尾追加上界说明；空态逐字不变。④卡片表格右起增六列（可判帧数/帧数｜发包数｜丢包数｜判据窗 PER｜置信区间｜是否可比），写法与报告表格同一套；不可比档写“不可比”不出数字；JSON 数据层保留原值。口径详 tracker B102 节开工 Ruling〕〔批间门处置：本注原挂在块首（条目之前），现移入 build_link_quality_area 条目；“（帧级）”后缀的判据＝ci_basis 是否为 frames（卡片与报告同）——报告侧代码随门处置改过来〕
  - **_read_power_steps** [L1|改造]（既有子函数首次入树）
    - 职责（现状→目标态）：现状：读 power_step 事件并定逐档窗。改造：窗上界取 ladder_stop 或 protocol_stop（现状末档取无穷大）。
    - 签名意图：沿既有。
    - 调用方：collect_link_quality
    - tested 策略：上游覆盖: build_link_quality_area
    - 核验命令：上游覆盖: build_link_quality_area
  - **_aggregate_by_step** [L1|改造]（既有子函数首次入树）
    - 职责（现状→目标态）：现状：按档聚合 kpi 行出均值。改造：均值口径不变，增可判帧数、发包数、丢包数与区间（有 judge_window 事件取事件值，否则经 wilson_interval 给帧级区间）。
    - 签名意图：签名微调 _aggregate_by_step(samples, steps, *, cells=None)——聚合结果每项在既有四键（step／target_db／per_mean／n）外增十键：n_frames、n_judged、n_sent、n_lost、per、wilson95、ci_basis、comparable、incomparable_reason、source（judge_window 或 kpi_aggregate）；cells=None 时结果与改前一致〔2026-11-26 B102 批间门处置回写：原写“增四键”〕
    - 调用方：collect_link_quality
    - tested 策略：上游覆盖: build_link_quality_area
    - 核验命令：上游覆盖: build_link_quality_area
  - **collect_link_quality** [L1|改造]
    - 职责（改造后目标态）：汇总逐档格数据供卡片使用（报告侧自持实现、不调本函数）：新 run 经 judge_cells_from_events 取 judge_window 事件值，存量 run 回退到 _aggregate_by_step 并标 ci_basis=frames；一次运行只读两遍 events.jsonl（档位经 _read_power_steps，stop 与格的事件列表另读）；新增私有助手 _read_events／_window_end_from_events／_steps_from_events／_window_bound／_is_int／_cells_by_level〔2026-11-26 B102 批间门处置回写：原写“供卡片与报告使用”〕
    - 签名意图：沿既有（输出逐格增十键——计数、区间、ci_basis 等；顶层增 window_end={ts, source}，档位字典增 window_end；空态与改前逐字相同）〔2026-11-26 B102 批间门处置回写〕
    - 调用方：build_link_quality_area（/api/link_quality 端点经它）〔2026-11-26 B102 开工回写：原列“build_report 的实测对照节”更正——报告侧自持实现不变、不调本函数（档位电平取法不同：本函数只读 target_db，报告侧有 achieved_db 回退），两处按同一口径各自实现〕
    - tested 策略：上游覆盖: build_link_quality_area
    - 核验命令：上游覆盖: build_link_quality_area

## 功能块 verify_report_traceability（改造承载）← R177

- **verify_report_traceability** [L0|改造]
  - 职责（改造后目标态）：报告数字回查：失效电平对比节仍"整节重生成逐字比对"，重生成的格数据经 shared judge_cells_from_events 取自 events（与 build_report 同源），新增列因此同受逐字比对保护；其余回查零变。〔2026-11-26 B103 实现回写：实测对照节也纳入整节重生成比对（B102 移交项①）——协议结果取 run 目录 result.json 的 scenario_result（dict 才用），经报告侧同一助手 _measured_section 重生成；该节数字不再回流普通回查；run 有真串口行而报告里没有实测节→fail；取格判别导入报告侧的 _read_kpi_rows 与 _has_real_serial_rows（同源）。行为变化如实：kpi.csv 不是合法 UTF-8 时验证器现在会抛 UnicodeDecodeError（改前吞掉），run_demo 与 reverify 端点的既有兜底接得住（结果为 unverifiable）；存量四列版实测节的旧报告重验会 fail、需重生成报告〕
  - 签名意图：沿既有。
  - 调用方：run_demo._verify_traceability；probe_b54_corpus（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: verify_report_traceability（继承 R177"对新报告 passed=True，篡改任一区间数字→fail 并点名行号"）
  〔2026-11-26 B103 门处置回写：结构防伪的表头判据扩为“失效电平标签＋（有效条目数标签｜档序号标签）”——失效节之外出现失效档判据窗表的表头（引用块里的表、plain 表、拆到相邻两行）即结构 mismatch、点名表头行，只认表头不认数据行（与跨样式对比表的既有判据同口径）；kpi.csv 非 UTF-8 时抛 UnicodeDecodeError——三处调用方各有用例（验证器抛出、reverify 端点 unverifiable 六键、run_demo 不反杀运行）〕
  - **_failure_entries_from_events** [L1|改造→核查零变更]
    - 职责（改造后目标态）：由 events 生成失效节条目：failure_level 事件去掉 type 键、其余原样，与 build_report 消费的 result['failure_levels'] 同形；条目↔格不在这里对应（只在共享渲染器 _judge_cell_for_step 一处）。〔2026-11-26 B103 门处置勘正：原写“经 judge_cells_from_events 增 judge_window 各字段”不实〕
    - 签名意图：沿既有 _failure_entries_from_events(events)。〔2026-11-26 B103 门处置回写：实现回写时写的签名微调 (events, *, cells=None) 与“每条目附 judge_cell”已撤——该键没有读取方，门处置删除；本函数本批净变更为零〕
    - 调用方：verify_report_traceability
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability
  - **_has_failure_table_header** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
    - 职责：文本像不像失效表的表头——失效电平标签＋（有效条目数标签｜档序号标签）同现；覆盖跨样式对比表与失效档判据窗表两种表头。
    - 签名意图：_has_failure_table_header(text) → bool
    - 调用方：_failure_structure_anomalies（单行判定与拆行窗口判定）
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability
  - **_read_result_json** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
    - 职责：run 目录 result.json 读回为 dict（协议结果的唯一落盘来源）；不存在／不可读／非法 UTF-8／不可解析／非 dict→{}（按“没有协议结果”重生成，不抛）。
    - 签名意图：_read_result_json(path) → dict
    - 调用方：verify_report_traceability（实测对照节重生成之前）
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability
  - **_named_section_bounds** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
    - 职责：以给定标题为唯一定义形标题的节的全部出现——[(标题行号, 正文结束行号)]；代码块／注释／缩进内的行不算标题。
    - 签名意图：_named_section_bounds(lines, ignored, title) → list[tuple[int, int]]
    - 调用方：_verify_measured_section
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability
  - **_measured_disguised_headings** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
    - 职责：可见标题行里像实测对照节标题但非唯一定义形的行号（### 层级／后缀修订／零宽字符／引用块里的标题）——与失效节同款的结构防伪。
    - 签名意图：_measured_disguised_headings(lines, ignored) → list[int]
    - 调用方：_verify_measured_section
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability
  - **_compare_measured_section** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
    - 职责：实测对照节正文逐字比对（口径同 _compare_section）——返回（差异记录, 逐字一致行号）；差异行有点名数字的逐数字记 mismatch，纯文字／结构差异记一条 value=None。
    - 签名意图：_compare_measured_section(items, expected, entries_by_line, fallback_line_no) → (list[dict], list[int])
    - 调用方：_verify_measured_section
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability
  - **_verify_measured_section** [L1|新增]（模块内私有助手——2026-11-26 B103 门处置补列）
    - 职责：实测链路质量对照节的整节重生成比对的入口——节缺失／重复／标题伪装／正文差异各记 mismatch，该节数字不回流普通回查。
    - 签名意图：_verify_measured_section(lines, ignored, entries_by_line, expected_md) → (mismatches, section_line_nos, disguised_line_nos, unverifiable)
    - 调用方：verify_report_traceability
    - tested 策略：上游覆盖: verify_report_traceability
    - 核验命令：上游覆盖: verify_report_traceability

### 域四十二：识别发射段口径与离线评测（2026-11-24 fn-divide·演进轮⑭；R184–R187——旧块不动，predict_style 与 train_classifier 的改造以本域新块承载）

## 功能块 predict_style（改造承载·块功率加滞回门控+按特征版本取特征）← R184, R185

（存量事实：门控在 _signal_features 内生成，判据是逐点包络低于全段峰值 −20 dB；duty_on ≥ 0.9 或最长段不足 3×nfft 即回退整段谱，结果不标注。噪声样式的包络起伏会被切碎，于是回退——2026-11-24 快照：bln 4/4、pulse 4/4、partial_band 8/14 回退。训练取数（train_classifier._scoped_profile）复用这两个函数，所以门控改造对训练自动同源生效。）

- **predict_style** [L0|改造]
  - 职责（改造后目标态）：识别推理入口：取数→发射段存在性（_emission_absent 沿既有）→特征（_signal_features：门控改块功率加滞回；按模型的 feature_version 取 131 维或扩展维）→模板路或规则路（沿既有）。结果行新增 `gate`（gated、contiguous、fallback_full 之一）与 `gate_duty`。确定性沿既有（同 IQ 加同模型得同结果）。〔2026-11-26 B107 落地回写：门控改造已落地；R185 特征版本留 B108〕
  - 签名意图：沿既有（结果行增两键）。
  - 调用方：infer_style_entry、grouped_cv_evaluate 等沿既有
  - tested 策略：自有单测
  - 核验命令：测试: predict_style 族（继承 R184 验收①②、R185"旧模型文件仍可被识别"）
  - **_signal_features** [L1|改造]
    - 职责（改造后目标态）：信号特征计算：门控生成改用 _block_power_gate 的块掩码并经 _extract_gate_segments 得三态段表与占比，透出 `gate_state`／`gate_duty`／`gate_segments` 给 _predict_one 与 _classify_dummy 写结果行与切换 scope；规则路脉冲判据四键（duty_on／duty_off／duty_gated／gate_periodic）与样本级 `gate` 掩码保留逐点包络峰值 −20 dB 算法（B14 中#3 修订：保住短周期脉冲识别）；谱与轨迹特征计算沿既有。〔2026-11-26 B107 落地回写〕
    - 签名意图：沿既有（返回值增门控三键 gate_state／gate_duty／gate_segments）。
    - 调用方：_predict_one；train_classifier._scoped_profile（复用，同源）
    - tested 策略：自有单测
    - 核验命令：测试: signal_features（继承 R184 验收①"训练与识别调用同一门控函数"）
    - **_block_power_gate** [L2|新增]
      - 职责：块功率门（纯函数）：IQ 按 256 样本分块求平均功率与对数功率；零功率块按有限最小块功率 − 30 dB 计入分位且掩码恒关；底噪取块对数功率的 10 分位；开=底噪+4 dB、关=底噪+2 dB，滞回扫描得通断掩码；同时透出块功率动态范围（经 41 条真机回放全局校准 RANGE_HIGH_QUANTILE 由 0.90→0.99，避开 7–11% 低占空阶梯录音的 90 分位噪声平台，其余常量保持初值）。门限常量集中在本函数。〔2026-11-26 B107 落地与校准回写〕
      - 签名意图：输入: (iq, block_size=256, open_db=4.0, close_db=2.0, floor_quantile=0.10) / 输出: {mask, floor_db, open_db, close_db, dynamic_range_db} / 错误: 空 IQ/非一维/NaN·inf→ValueError，非数组或非数值 dtype→TypeError。
      - 调用方：_signal_features
      - tested 策略：自有单测
      - 核验命令：测试: block_power_gate（继承 R184 验收①"恒包络与起伏包络均 gated 且段边界误差 ≤2 块；连续发射合成 IQ→contiguous"）
  - **_extract_gate_segments** [L1|改造]
    - 职责（改造后目标态）：由块掩码出发射段：块功率无显著通断双峰（掩码近乎全开 ≥0.9，或动态范围不足 6 dB）→contiguous，整段即发射段；最长通段不足 3×nfft→fallback_full；否则合并短间隙后出段表→gated。回退不再静默。
    - 签名意图：签名微调 _extract_gate_segments(mask, dynamic_range_db, nfft=256, block_size=256, n_samples=None) → {state, segments, duty, reason}（不保留旧一元列表返回形态）〔2026-11-26 B107 落地回写〕 / 错误: 空掩码或非法参数→ValueError。
    - 调用方：_signal_features
    - tested 策略：自有单测
    - 核验命令：测试: gate_segments（继承 R184 验收②"真机域 41 条逐条取特征，fallback_full 计数=0"）
  - **_predict_one** [L1|改造]
    - 职责（改造后目标态）：单源识别：结果行增 gate 与 gate_duty；按 _load_model 透出的 feature_version 选特征维度（缺省视为 131 维旧版）。
    - 签名意图：沿既有（结果行增两键）。
    - 调用方：predict_style
    - tested 策略：自有单测
    - 核验命令：测试: predict_one（继承 R184、R185）
  - **_load_model** [L1|改造]
    - 职责（改造后目标态）：模型加载：透出 train_meta.feature_version（缺省视为旧版 131 维）。
    - 签名意图：沿既有（返回值增 feature_version）。
    - 调用方：_predict_one
    - tested 策略：上游覆盖: predict_style
    - 核验命令：上游覆盖: predict_style（继承 R185"旧模型文件仍可被识别"）

## 功能块 train_classifier（改造承载·特征版本与两类新特征）← R184, R185

- **train_classifier** [L0|改造]
  - 职责（改造后目标态）：训练入口：取数与特征经 predict_style 的 _signal_features 与 _extract_gate_segments（同源——门控改造自动生效，训练侧不另写门控）；联合特征经 build_joint_feature 追加两类新特征；train_meta 记 `feature_version`。域隔离、防泄漏等沿既有。
  - 签名意图：沿既有（模型文件 train_meta 增 feature_version）。
  - 调用方：launch_classifier_training、cv_realdevice 等沿既有
  - tested 策略：自有单测
  - 核验命令：测试: train_classifier 族（继承 R185"维度=131+新增维度且 train_meta.feature_version 更新"；读数经 R186 脚本）
  - **_scoped_profile** [L1|改造]
    - 职责（改造后目标态）：单条录音的联合特征剖面：特征向量维度随 feature_version；训练时把 feature_version 写入 train_meta；兼容 v1/v2 与采样率 fs_hz。
    - 签名意图：_scoped_profile(iq, spec, nfft, *, fs_hz=1_000_000.0, analysis_bw_hz=None, feature_version='v2') → 联合特征向量。
    - 调用方：train_classifier、calibrate_confidence、view_cv_evaluation、cv_realdevice.gate_fallback_counts
    - tested 策略：上游覆盖: train_classifier
    - 核验命令：上游覆盖: train_classifier
    - **build_joint_feature** [L2|改造]（shared）
      - 职责（改造后目标态）：谱向量与轨迹标量拼接为联合特征向量：在既有 131 维之后追加占用带宽与帧间谱相关两类特征（v2 共 134 维）；按 feature_version 选择维度，None/'v1' 仍出 131 维。
      - 签名意图：build_joint_feature(profile, spec, *, iq=None, fs_hz=1_000_000.0, analysis_bw_hz=None, feature_version=None) → 一维 float 向量；v2 缺 iq 或未知版本 → ValueError。
      - 调用方：_scoped_profile；predict_style._predict_one
      - tested 策略：自有单测
      - 核验命令：测试: joint_feature（继承 R185"新增特征不得使五类退步"，读数经 R186 脚本）
      - **occupied_bandwidth_feature** [L3|新增]（shared 叶）
        - 职责：占用带宽（纯函数）：在发射段的平均功率谱上取 −10 dB 占用带宽（kHz）与相对分析带宽占比；刻度块长不超过 64 样本。
        - 签名意图：输入: 发射段功率谱、分析带宽、fs / 输出: {occupied_khz, occupied_ratio} / 错误: 谱为空→ValueError。
        - 调用方：build_joint_feature
        - tested 策略：上游覆盖: build_joint_feature
        - 核验命令：上游覆盖: build_joint_feature
      - **frame_spectral_correlation** [L3|新增]（shared 叶）
        - 职责：帧间谱相关（纯函数）：相邻 STFT 帧功率谱皮尔逊相关的中位数，恒定包络样接近 1，噪声样接近 0。
        - 签名意图：输入: 发射段 IQ、STFT 帧长与跳长 / 输出: 相关系数中位数 / 错误: 帧数不足 2→ValueError。
        - 调用方：build_joint_feature
        - tested 策略：上游覆盖: build_joint_feature
        - 核验命令：上游覆盖: build_joint_feature

## 功能块 cv_realdevice（新增）← R186, R187

（R186：把 2026-11-24 的 /tmp 探针固化为仓内脚本，探针目录易失。只读复用平台的取数、特征与训练函数（import，不复制实现）；产物只写调用方指定的路径，缺省 /tmp，绝不写 fn_work/models。R187 在同一脚本里加一条对照臂，不另立顶层。）

- **cv_realdevice** [L0|新增]（脚本入口：src/cv_realdevice/＋__main__.py，`python -m src.cv_realdevice`〔2026-11-24 门口勘正：原括注 scripts/probes/cv_realdevice.py〕）
  - 职责：真机域离线交叉验证脚本编排：读录音池索引与真值清单→逐条取特征（复用平台函数）→按录音级与配置级两套分组做留一交叉验证→对模板法与逻辑回归对照臂汇总成同口径表（准确率、宏 F1、各类召回、混淆对、自助 95% 区间、六类 fallback_full 计数、in-sample 命中数）→写 JSON 快照到调用方指定路径。配置取 scenario 的波形旋钮签名（pulse 取 pulse_width_s 与 repeat_hz）。
  - 签名意图：输入: 索引路径、真值清单路径、输出路径（缺省 /tmp）、重采样次数（缺省 2000）/ 输出: JSON 快照文件与终端摘要 / 错误: 索引或清单不可读→非零退出；在库模型目录被写→视为缺陷（用例断言 sha256 不变）。
    〔2026-11-26 B106 开工回写：签名微调——cv_realdevice(index_path, truth_path=None, out_path="/tmp/cv_realdevice.json", resamples=2000)：truth_path 由必填改为可选（R186 验收命令不带真值清单，索引条目自带 style；给了就读 JSON {run_id: style} 覆盖）；只统计真机域条目；配置级分组键＝scenario 波形旋钮签名（pulse 只保留 pulse_width_s 与 repeat_hz）；条目级失败跳过并进 skipped、不抛〕
    〔2026-11-26 B106 批间门处置回写：resamples 须 ≥ _MIN_RESAMPLES＝2000（R186“重采样 ≥2000 次”），不足 ValueError（CLI 缺省取自该常量）；meta 在 model_sha256 之后增 model_sha256_after 与 model_unchanged（收尾再算一次在库模型 sha256 自证；收尾读不到模型记 None 加 False、不抛）；模型目录缺位→FileNotFoundError 且不建目录（路径只算不建，_models_dir_path 从 gate_fallback_counts 导入）；in-sample 命中判定有保护用例〕
  - 调用方：用户命令行
  - tested 策略：自有单测（小合成池）+对现存量的一次实跑读数
  - 核验命令：测试: cv_realdevice（继承 R186：命令 exit 0；运行前后在库模型 sha256 不变；in-sample 21/26、留出 9/10、全池 25/40 入快照）+R187"输出含 template 与 logreg 两臂的同口径表并落 fn_docs/results/"
  - **leave_one_out_evaluate** [L1|新增]
    - 职责：留一交叉验证：按给定分组键（录音或配置）逐折留出，逐折训练并预测，汇总成混淆矩阵与各类召回；模板法与对照臂共用同一折划分。
    - 签名意图：输入: 特征矩阵、真值、分组键、模型臂列表 / 输出: 各臂的混淆矩阵、准确率、宏 F1、各类召回（某臂一个样本都没被评估时，准确率与宏 F1 同记 None）〔2026-11-26 批间门处置回写〕/ 错误: 留出折的类别在训练折中不存在→该折计数并跳过（如实报，不抛）。
    - 调用方：cv_realdevice
    - tested 策略：自有单测
    - 核验命令：测试: leave_one_out_evaluate（继承 R186）
  - **bootstrap_interval** [L1|新增]
    - 职责：录音级自助区间：对逐条对错序列重采样 B 次，得准确率与宏 F1 的 95% 区间（固定种子，确定性）。
    - 签名意图：输入: 逐条对错与真值、B、种子 / 输出: {accuracy_ci95, macro_f1_ci95} / 错误: 序列为空→ValueError。
      〔2026-11-25 B106 开工回写：签名微调——(truth, predicted, resamples=2000, seed=0, *, groups=None)：原桩只有逐条对错与真值、算不出宏 F1；groups 给了就按组（配置级）整组重采样，不给按录音级；区间取 2.5／97.5 百分位、保留 4 位小数、固定种子确定性；宏 F1 只读复用 grouped_cv_evaluate 模块的 _confusion_matrix／_macro_f1〕
    - 调用方：cv_realdevice
    - tested 策略：自有单测
    - 核验命令：测试: bootstrap_interval（继承 R186）
  - **gate_fallback_counts** [L1|新增]
    - 职责：门控回退统计：逐条取特征时收集结果行的 gate 状态，按六类计 fallback_full 条数；并统计在库模型对训练集的 in-sample 命中数。
    - 签名意图：输入: 录音池索引路径与在库模型路径（模型路径缺省解析同平台）/ 输出: {fallback_full_by_class, in_sample_hits, n_recordings, n_skipped, skipped}〔2026-11-26 B106 批间门回写：波 B 起返回五键——n_recordings＝真机域条目数（含被跳过的），n_skipped 与 skipped（{path, reason} 列表）＝条目级失败的跳过与原因；此前责任文档未回写〕/ 错误: 索引缺失或非法 JSON、模型缺模板→上抛；条目级失败（录音不可读、缺 style、帧规模超限等）→跳过并进 skipped，不抛。缺省模型路径只算不建目录（目录不在位→FileNotFoundError，任何情况下不创建 fn_work/models）〔2026-11-26 批间门处置回写〕。
    - 调用方：独立入口（测试直接调用；cv_realdevice 不调本函数——两者共用模块内的逐条取特征助手 _collect_entry_features、各自汇总，用例对账两者逐值相同）〔2026-11-26 批间门回写：原文“调用方：cv_realdevice”与实现不符〕
    - tested 策略：自有单测（tests/cv_realdevice/test_gate_fallback_counts.py 11 条；既有 10 条里两条的隔离点随实现改名）
    - 核验命令：上游覆盖: cv_realdevice（继承 R184 验收②"fallback_full 计数=0"）
  - **logreg_arm** [L1|新增] ← R187
    - 职责：逻辑回归对照臂：特征标准化加 L2 的多类逻辑回归，用 numpy 与 scipy.optimize 求解；在 leave_one_out_evaluate 的同一折划分上训练与预测，与模板法并列输出。只出数字，不接平台识别链。
    - 签名意图：输入: 训练特征与真值、留出特征 / 输出: 留出预测标签 / 错误: 类别数不足 2→ValueError。
    - 调用方：leave_one_out_evaluate（按名字 “logreg” 作为模型臂之一）；cv_realdevice 的同折重放 _replay_predictions〔2026-11-26 批间门回写：直接调用点两处〕
    - tested 策略：自有单测
    - 核验命令：测试: logreg_arm（继承 R187"两臂同口径表"）
    - **fit_logreg** [L2|新增]
      - 职责：拟合：特征标准化与 L2 正则的多类逻辑回归参数（确定性求解，固定初值）。
      - 签名意图：输入: 特征矩阵、真值、L2 系数 / 输出: {W, b, mean, std, classes, converged}（classes＝类序，predict_logreg 靠它把行号映回标签；converged＝scipy 结果的 success）〔2026-11-26 批间门回写；门处置回写加 converged〕/ 错误: 特征维度与样本数不匹配→ValueError；求解后参数含非有限数→ValueError；未收敛不抛（由 converged 标出）〔2026-11-26 批间门处置回写〕。
      - 调用方：logreg_arm
      - tested 策略：自有单测〔2026-11-26 批间门回写：原文“上游覆盖”〕
      - 核验命令：自有单测
    - **predict_logreg** [L2|新增]
      - 职责：预测：用拟合参数对留出特征出标签（取最大得分，平手取类序最小者，确定性）。
      - 签名意图：输入: 拟合参数、特征矩阵 / 输出: 标签数组 / 错误: 维度不匹配→ValueError；模型里的 W／b／mean／std 任一含非有限数→ValueError（点名键）〔2026-11-26 批间门处置回写〕。
      - 调用方：logreg_arm
      - tested 策略：自有单测〔2026-11-26 批间门回写：原文“上游覆盖”〕
      - 核验命令：自有单测

### 域四十三：配对数据资产与联合采集（2026-11-24 fn-divide·演进轮⑭；R188–R192——旧块不动，write_sigmf_recording 与 record_run_streams 的改造以本域新块承载；record_run_streams 的块见域四十一）

## 功能块 write_sigmf_recording（改造承载）← R188, R189

（存量事实：标注跨度由 power_step 时间戳外推（_backfill_annotation_spans），而 power_step 记在突发之后；生产调用不传 window，jam:window_start_ts 恒为空（2026-11-24 核对 198/198）。逐档 KPI 目前完全不进标注，"既有真机录音又有真实丢包记录"的 run 为 0。）

- **write_sigmf_recording** [L0|改造]
  - 职责（改造后目标态）：录音落盘，增两处：①真机录音的 annotations 跨度优先取自 facts 携带的各档发射区间（annotation_span_from_tx）；facts 无发射区间（sim 路径）则沿旧法；captures 写入 `jam:window_start_ts`（来自 facts.window）；②annotations 逐条并入逐档 KPI（attach_kpi_to_annotations）——有真串口 KPI 的档写数值，sim 档只写 kpi_source=sim。落盘、夹取、磁盘护栏零变。〔2026-11-26 批间门处置回写：回填处与 KPI 并入处都在清理保护之内——落盘后抛错（ValueError／TypeError）→清理半截录制对→原样上抛；回填处的保护同样覆盖旧法路径（旧法在改前抛错时不清理）；调用处对 emission_spans 的门按“不是 None”放行〕
  - 签名意图：沿既有（facts 增 window、发射区间、逐档 KPI 事件）。
  - 调用方：record_run_streams（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: write_sigmf_recording 族（继承 R188 pytest、R189 机读对账命令，由 verify_capture_round.verify_annotation_kpi 承载）
  - **annotation_span_from_tx** [L1|新增]
    - 职责：发射区间→样本跨度（纯函数）：由该档的 [tx_start_ts, tx_stop_ts]（主机单调毫秒）与录制窗口起点、采样率换算为 sample_start 与 sample_count；窗内能量占比低于 80% 时标 annotation_quality=low。
    - 签名意图：输入: 发射区间 [tx_start_ts, tx_stop_ts]（主机单调毫秒）、录制窗口起点、采样率、该窗能量占比 / 输出: 恰四个 SigMF 键 {core:sample_start, core:sample_count, jam:annotation_quality, jam:energy_ratio}〔2026-11-26 B109 批间门回写（先行叶 Ruling e032f52 曾声明回写、此前未落）：jam:energy_ratio 保留 4 位小数，供 R188 真机验收“标注窗内信号占比 ≥80%”对账；调用方直接并入标注条目；质量标记按写入的 4 位小数值判（占比不足 0.8→low）；零跨度（sample_count 为 0）一律 low、不看占比；起点早于录制起点则贴 0 并扣减计数（不为负）；取整用内建 round（恰半取偶）〕/ 错误: 入参不合格或换算溢出→ValueError（除 ValueError 外不抛）。“发射区间落在录制窗口之外→零跨度并标 low”由上一层 _backfill_annotation_spans 判（叶函数看不到窗口终点），不是本函数的错误分支〔同一回写更正：原句写在叶函数头上〕。
    - 调用方：_backfill_annotation_spans
    - tested 策略：自有单测（纯函数）
    - 核验命令：测试: annotation_span_from_tx（继承 R188"标注 sample 跨度=发射区间×fs，误差 ≤1 块"）
  - **_backfill_annotation_spans** [L1|改造]
    - 职责（改造后目标态）：标注跨度回填：facts 带发射区间则逐档用 annotation_span_from_tx；不带则沿旧法（power_step 时间戳外推）。
    - 签名意图：签名微调 (power_steps, num_samples, window=None, tx_blocks=None, *, emission_spans=None, sample_rate=None, energy_ratio_fn=None)〔2026-11-26 B109 批间门回写：三个仅关键字入参——不给 emission_spans 时旧法结果逐字不变；给了就按档序号覆盖（下标即档序号），每档先以 energy_ratio=1.0 调 annotation_span_from_tx 得跨度、再量占比、再定最终结果；发射区间形状坏→ValueError；发射起点已到窗口终点→零跨度＋no_overlap；tx_stop_ts 为 None→终点取窗口终点、质量强制 low、标 tx_stop_unconfirmed；量不到占比（函数返回 None／抛错／没给函数）→jam:energy_ratio 为 null、质量 low；emission_spans 为 None 或空 dict 走旧法，其余非 dict（含假值）一律 ValueError——write_sigmf_recording 调用处的门按“不是 None”放行、不留静默分支（2026-11-26 批间门处置）〕。
    - 调用方：write_sigmf_recording
    - tested 策略：自有单测
    - 核验命令：测试: backfill_annotation_spans（继承 R188"sim 录音 meta 与改前逐字相同"）
  - **annotation_energy_ratio** [L1|新增]（shared 纯函数——2026-11-25 B109 开工快速通道补列：R188“标注窗内能量占比”仓内原无算法）
    - 职责：标注跨度的信号占比——把跨度切成 1 毫秒块，块平均功率高于“全录音块功率 10 分位＋6 dB”的块所占比例；生产路径与能量门复核脚本共用这一个定义。
    - 签名意图：输入: 录音 IQ（复数一维）、样本起点、样本数、采样率 / 输出: float（0–1；跨度为空或全在录音之外→0.0）/ 错误: 入参形状或类型不合格→ValueError。
    - 调用方：write_sigmf_recording（经 _backfill_annotation_spans 把占比交给 annotation_span_from_tx）；B111 的能量门复核脚本
    - tested 策略：自有单测
    - 核验命令：测试: annotation_energy_ratio
  - **attach_kpi_to_annotations** [L1|新增]
    - 职责：逐档 KPI 并入标注（纯函数）：按档序号把 judge_window 事件（经 judge_cells_from_events）挂到第 k 条标注，写 jam:kpi_source、jam:per、jam:n_judged、jam:n_frames、jam:n_sent、jam:n_lost、jam:comparable；sim 档只写 jam:kpi_source=sim。
    - 签名意图：输入: annotations 列表、事件列表 / 输出: (并入 KPI 的 annotations 列表, 写入条数)〔2026-11-24 门口勘正：脚手架签名已定为 tuple[list[dict], int]，原句漏写计数〕 / 错误: 事件数与标注数不等→只接同号格，其余标注原样返回、不计数（不抛）〔2026-11-26 批间门处置更正：原写“按序号对到较短者…并计数”〕。
      〔2026-11-25 B109 开工回写：签名微调——(annotations, events, *, kpi_source=None)：事件流里没有被测源信息（protocol_start／baseline／judge_window 都不带），kpi_source 由 write_sigmf_recording 从 facts.kpi_source（build_recording_facts 取自场景 dut.source）传入；nrf24／esp32 写数值与来源，sim 只写 jam:kpi_source=sim 不写数值，None 或不认识的取值不写任何键〔开工后更正：原写“不是 nrf24／esp32 就写 sim”，会把来源不明的录音错标成 sim〕；格数据取 judge_cells_from_events(events)["cells"]，第 k 条标注只接 level_index==k 的格〔2026-11-26 B109 批间门处置更正：原写“第 k 条标注对 cells[k]”——cells 是压实列表（只收有 judge_window 事件的档），按位置配对在中间档缺事件时会把后面各档的 KPI 逐条前移、静默挂到上一档的标注上；现在没有同号格的标注不写 KPI 键，档序号超出标注条数的格不接，返回条数仍＝写入了 kpi_source 的标注条数〕〕
    - 调用方：write_sigmf_recording
    - tested 策略：自有单测（纯函数）
    - 核验命令：测试: attach_kpi_to_annotations（继承 R189 对账命令）
  - **build_recording_facts** [L1|改造]（shared）
    - 职责（改造后目标态）：录制真值 facts 组装：window（录制起止单调毫秒）落实；从 events 取各档 judge_window 的发射区间与逐档 KPI 随 facts 透出；既有字段零变。
    - 签名意图：沿既有（window 入参与输出沿既有；输出 facts 增 emission_spans、judge_windows、kpi_source）〔2026-11-26 批间门回写〕
      〔2026-11-25 B109 开工回写：输出 facts 增三键〔2026-11-26 批间门回写：开工时写“增四键”并把 window 说成“record_run_streams 传入”——更正：window 入参与输出沿既有（经 _valid_window 校验，生产调用不传、恒 None）；b210 的录制窗口由 record_run_streams 直接写进 facts、不经本函数（见其块回写）〕——emission_spans（{档序号: {tx_start_ts, tx_stop_ts}}，取自带档序号的 judge_window 事件，同档保留先出现的）、judge_windows（带档序号的 judge_window 事件按档序号升序的拷贝、不去重）、kpi_source（场景 dut.source：nrf24／esp32／sim，取不到 None）；既有字段零变〕
    - 调用方：record_run_streams；run_demo（沿既有）
    - tested 策略：自有单测
    - 核验命令：测试: build_recording_facts（继承 R188"window_start_ts 非 None"）

## 功能块 verify_capture_round（新增）← R190

（R190 的验收是机读对账：脚本输出并落 fn_docs/results/。只读 run 目录、录音标注、索引与采集日志，不写 run。）

- **verify_capture_round** [L0|新增]（脚本入口：src/verify_capture_round/＋__main__.py，`python -m src.verify_capture_round`〔2026-11-24 门口勘正：原括注 scripts/probes/verify_capture_round.py〕）
  - 职责：联合采集轮机读对账编排：按链路数配对 run、查逐档暴露、数每类波形配置、对标注 KPI 逐条对账、核对采集日志轮数与盘上 run 数，五项结果连同读数汇总写成 JSON。
  - 签名意图：输入: runs 根、采集日志路径、输出路径 / 输出: JSON 对账结果（五项各含通过与否与明细）/ 错误: 输入不可读→非零退出；任一项不过→退出码非零。
  - 调用方：用户命令行
  - tested 策略：自有单测（合成 run 目录）
  - 核验命令：测试: verify_capture_round（继承 R190：①每链路配对 run ≥3；②逐档 exposed_frames == n_frames；③每类波形配置 ≥3；④每条标注 jam:kpi_source 属于 nrf24 或 esp32 且过 R189 对账；⑤采集日志轮数=盘上 run 数）
  - **paired_runs_by_link** [L1|新增]
    - 职责：按链路数配对 run：一个 run 同时有真串口 kpi 行与带标注录音才算配对。
    - 签名意图：输入: runs 根 / 输出: {链路: [run_id…]} / 错误: 无。
    - 调用方：verify_capture_round
    - tested 策略：上游覆盖: verify_capture_round
    - 核验命令：上游覆盖: verify_capture_round
  - **exposure_check** [L1|新增]
    - 职责：逐档暴露检查：读每个配对 run 的 judge_window 事件，断言 exposed_frames == n_frames。
    - 签名意图：输入: run 目录 / 输出: {run_id: [{level_index, exposed_frames, n_frames, ok}]} / 错误: 事件缺失→记 missing（不抛）。
    - 调用方：verify_capture_round
    - tested 策略：上游覆盖: verify_capture_round
    - 核验命令：上游覆盖: verify_capture_round
  - **config_signature_count** [L1|新增]
    - 职责：每类波形配置计数：按样式归并各录音的场景旋钮签名，数互异配置数。
    - 签名意图：输入: 录音索引 / 输出: {样式: {配置签名: 条数}} / 错误: 无。〔改造点·快速通道（计划 C3，2026-11-26）：同模块增 `config_signature_count_from_runs(runs_root, run_ids)`——无 index.json 时从各 run 的 `scenario.yaml` 派生旋钮签名；`verify_capture_round` 优先走采集日志 run_id 列表调用此路径，并按日志范围核对盘上 run 数（不再把全库 runs 数与日志轮数硬比）。〕
    - 调用方：verify_capture_round
    - tested 策略：上游覆盖: verify_capture_round；自有单测含 from_runs 路径
    - 核验命令：上游覆盖: verify_capture_round
  - **verify_annotation_kpi** [L1|新增]
    - 职责：标注 KPI 对账：对每个新 run 逐条断言标注的 jam:per 等于同序号 judge_window 的 per_mean（4 位小数），且 n_sent、n_lost、n_judged 等于事件值；sim-only run 的标注不得带 KPI 数值。
    - 签名意图：输入: run 目录 / 输出: {run_id: {checked, mismatches[]}} / 错误: 无（不一致进 mismatches）。
    - 调用方：verify_capture_round
    - tested 策略：自有单测
    - 核验命令：测试: verify_annotation_kpi（继承 R189 机读对账命令）

### 域四十四：社区发布与短文（2026-11-24 fn-divide·演进轮⑭；R193–R199，全部 P1——旧块不动，run_demo 与 load_scenario 的改造以本域新块承载）

## 功能块 run_demo（改造承载·replay 后端延迟注册）← R193

（存量事实：replay 后端在 open_replay_backend 被 import 时自注册；run_demo 链路不 import 它，唯一的触发点是 launch_replay_run。）

- **run_demo** [L0|改造]
  - 职责（改造后目标态）：命令行入口：`--backend replay` 可用——后端决策处显式导入 open_replay_backend 完成注册；操控台回放路径零变。〔2026-11-27 质量审查收尾同步（`3e8ac2e`）：新增 `src/run_demo/__main__.py` 以支持 `python -m src.run_demo` 直接模块执行〕
  - 签名意图：沿既有。
  - 调用方：命令行；launch_replay_run（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: run_demo replay（继承 R193"带 sigmf_path 与 speed 的场景经 run_scenario(backend='replay') exit 0 并产出 run 目录；操控台回放 e2e 用例零变"）
  - **_execute_pipeline** [L1|改造]
    - 职责（改造后目标态）：后端决策：backend=replay 时先导入 open_replay_backend（其 import 时自注册）再取后端；其余后端沿既有。
    - 签名意图：沿既有。
    - 调用方：run_demo
    - tested 策略：上游覆盖: run_demo
    - 核验命令：上游覆盖: run_demo

## 功能块 load_scenario（改造承载·回放键入信封）← R193

（存量事实：load_scenario 的 _ENVELOPE_KEYS 与 validate_scenario_schema 的同名集合是两套不同的键；sigmf_path 与 speed 须两处同步，否则场景文件带这两个键即被拒。）

- **load_scenario** [L0|改造]
  - 职责（改造后目标态）：场景装载：`_ENVELOPE_KEYS` 增 sigmf_path 与 speed（随信封摘出并透传给运行入口）；其余零变。
  - 签名意图：沿既有（摘出的信封键增两个）。
  - 调用方：run_demo、操控台（沿既有）
  - tested 策略：自有单测
  - 核验命令：测试: load_scenario（继承 R193 pytest）

## 功能块 esp32_leg_direct（新增）← R183

（条件触发：R182 的时间盒到期、ESP32 经正式编排仍过不了基线时才做。原直测脚本已不在盘上，本条是按在册配方重建：窄带为 500 kHz bln@2412、流式 1 秒一块、每档持续辐射 12 秒；宽带为发射 56 Msps、20 MHz、块长 65536，须 USB3。）

- **esp32_leg_direct** [L0|新增]（脚本入口：src/esp32_leg_direct/＋__main__.py，`python -m src.esp32_leg_direct`〔2026-11-24 门口勘正：原括注 scripts/probes/esp32_leg_direct.py；2026-11-27 审查同步：B117 条件批未触发关闭，源码保持 NotImplementedError 占位，未生成 `__main__.py`〕）
  - 职责：ESP32 直测兜底脚本编排：零发射基线自证→逐档持续辐射并读窗内 KPI→按与正式 run 同构的目录落盘，事件带 origin=direct_probe。
  - 签名意图：输入: 带宽与档位参数、串口配置、输出目录 / 输出: run 同构目录 / 错误: 链路未通或发射失败→先停发射再非零退出。
  - 调用方：用户命令行（条件触发）
  - tested 策略：可观察判据承载（真机实跑读数）
  - 核验命令：真机跑通窄带六档（继承 R183：零发射基线 per=0 自证、每档 n_sent≥24、run 目录字段齐全可被 index_dataset 收录；origin=direct_probe 在事件与报告可见）
  - **stream_level_emission** [L1|新增]
    - 职责：单档持续辐射：按块长切分预生成 IQ，经 shared start_repeating_tx 持续发射到本档时长结束。
    - 签名意图：输入: 后端、IQ、时长秒 / 输出: {tx_start_ts, tx_stop_ts} / 错误: 发射失败→BackendError（已停发射）。
    - 调用方：esp32_leg_direct
    - tested 策略：上游覆盖: esp32_leg_direct
    - 核验命令：上游覆盖: esp32_leg_direct
  - **collect_level_kpi** [L1|新增]
    - 职责：读本档窗内 KPI 帧并经 summarize_judge_window 汇总。
    - 签名意图：输入: dut 迭代器、窗长、发射区间 / 输出: 事件体 / 错误: 读线程异常原样上抛（调用方先停发射）。
    - 调用方：esp32_leg_direct
    - tested 策略：上游覆盖: esp32_leg_direct
    - 核验命令：上游覆盖: esp32_leg_direct
  - **write_probe_run_dir** [L1|新增]
    - 职责：落盘 run 同构目录：kpi.csv、events.jsonl（含 origin=direct_probe）、result.json、scenario.yaml、recordings/，字段与正式 run 一致，可被 index_dataset 收录。
    - 签名意图：输入: 输出目录、各档事件体、kpi 行、场景副本 / 输出: run 目录 / 错误: 磁盘写入失败→OSError 原样上抛。
    - 调用方：esp32_leg_direct
    - tested 策略：上游覆盖: esp32_leg_direct
    - 核验命令：上游覆盖: esp32_leg_direct

## 功能块 freeze_artifacts（新增）← R194

- **freeze_artifacts** [L0|新增]（脚本入口：src/freeze_artifacts/＋__main__.py，`python -m src.freeze_artifacts`〔2026-11-24 门口勘正：原括注 scripts/freeze_artifacts.py〕）
  - 职责：把当前工作模型（fn_work/models/ 下 3 个）与标定表（fn_work/calibrations/ 下 2 个）复制为受跟踪副本到 fn_work/artifacts/ 的 models 与 calibrations 子目录，并重算 SHA256SUMS。工作目录本身仍不入库。
  - 签名意图：输入: 无（路径以仓库根锚定）/ 输出: 受跟踪副本与 SHA256SUMS / 错误: 源文件缺失→非零退出（不写半截副本）。
  - 调用方：用户命令行
  - tested 策略：自有单测（临时目录）
  - 核验命令：测试: freeze_artifacts（继承 R194："git ls-files fn_work/artifacts 至少 6 个；sha256sum -c 通过；在库 sha 637c611e 与 e676da00 在清单内"）
  - **write_sha_manifest** [L1|新增]
    - 职责：对给定目录下全部文件按路径排序算 sha256，写 SHA256SUMS（与 sha256sum -c 兼容的格式）。
    - 签名意图：输入: 目录 / 输出: 清单文件 / 错误: 目录不可读→OSError。
    - 调用方：freeze_artifacts
    - tested 策略：上游覆盖: freeze_artifacts
    - 核验命令：上游覆盖: freeze_artifacts

## 功能块 export_release（新增）← R196

- **export_release** [L0|新增]（脚本入口：src/export_release/＋__main__.py，`python -m src.export_release`〔2026-11-24 门口勘正：原括注 scripts/export_release.py〕）
  - 职责：精简发布仓导出编排：按白名单收集文件→敏感信息机扫→写 dist/release/ 与 MANIFEST.txt（文件清单、白名单外文件数、敏感命中数）。白名单：fn_work/src、firmware、scenarios、tests、requirements.txt、pytest.ini、artifacts、README.en.md、两份许可、样例数据；不含 fn_docs、runs、.venv、.v2c。
  - 签名意图：输入: 输出目录（缺省 dist/release）/ 输出: 发布目录与 MANIFEST / 错误: 白名单外文件非零或敏感命中非零→非零退出（仍写 MANIFEST 供排查）；输出目录与白名单源路径重叠、或已存在非空且非上一份发布（缺 MANIFEST.txt）→ValueError（拒绝清空，X3 终审对抗 Critical 收口）。
  - 调用方：用户命令行
  - tested 策略：自有单测（临时仓）
  - 核验命令：测试: export_release（继承 R196"导出、复制到 /tmp 全新目录、建 venv、按 README.en.md 三步回放 exit 0"）
  - **collect_whitelist_files** [L1|新增]
    - 职责：按白名单收集文件清单（相对路径与字节数），排除清单内的目录与模式。
    - 签名意图：输入: 仓库根、白名单 / 输出: 文件清单 / 错误: 白名单条目不存在→FileNotFoundError。
    - 调用方：export_release
    - tested 策略：上游覆盖: export_release
    - 核验命令：上游覆盖: export_release
  - **scan_release_for_secrets** [L1|新增]
    - 职责：敏感信息机扫：对导出目录的全部文本文件扫设备序列号字面量与 /home、/mnt 绝对路径，报命中数与文件名（不抄值）。
    - 签名意图：输入: 目录 / 输出: {hits, files} / 错误: 无。
    - 调用方：export_release
    - tested 策略：自有单测
    - 核验命令：测试: scan_release_for_secrets（继承 R195"设备序列号字面量与 /home、/mnt 路径 0 命中"）
  - **write_release_manifest** [L1|新增]
    - 职责：写 MANIFEST.txt：文件清单、白名单外文件数、敏感命中数、导出时间与导出时的提交号。
    - 签名意图：输入: 输出目录、清单、自检结果 / 输出: MANIFEST.txt / 错误: 写入失败→OSError。
    - 调用方：export_release
    - tested 策略：上游覆盖: export_release
    - 核验命令：上游覆盖: export_release

## 功能块 build_dataset_release（新增）← R197

- **build_dataset_release** [L0|新增]（脚本入口：src/build_dataset_release/＋__main__.py，`python -m src.build_dataset_release`〔2026-11-24 门口勘正：原括注 scripts/build_dataset_release.py〕）
  - 职责：数据集第一版构建编排：paired、corpus、legacy 三个子集的录音逐条裁到标注窗→生成索引 index.json（run_id、子集、样式、配置签名、kpi_source、sha256）→写数据集根目录。sim 域不收。
  - 签名意图：输入: 子集来源清单、输出目录 / 输出: 数据集目录（SigMF 对、index.json、SHA256SUMS）/ 错误: 来源录音缺 meta 或 data→非零退出并列出缺失。
  - 调用方：用户命令行
  - tested 策略：自有单测（小合成集）
  - 核验命令：测试: build_dataset_release（继承 R197"本地校验脚本通过"，由 validate_dataset_release 承载）
  - **trim_to_annotations** [L1|新增]
    - 职责：把一条录音裁成只含标注窗的 SigMF 对（每条标注前后各留 0.1 秒余量），保留原标注与 global 字段，样本序号相应平移。
    - 签名意图：输入: 源 SigMF 对 / 输出: 裁后 SigMF 对 / 错误: 标注越界→夹取并计数（不抛）；dst 与 src 同路径→ValueError（拒绝就地截断，X3 终审对抗 Critical 收口）。
    - 调用方：build_dataset_release
    - tested 策略：自有单测
    - 核验命令：测试: trim_to_annotations
  - **write_dataset_index** [L1|新增]
    - 职责：生成数据集索引 index.json：逐条记录 run_id、子集、样式、配置签名、kpi_source 与文件 sha256。
    - 签名意图：输入: 数据集目录、各条元信息 / 输出: index.json / 错误: 写入失败→OSError。
    - 调用方：build_dataset_release
    - tested 策略：上游覆盖: build_dataset_release
    - 核验命令：上游覆盖: build_dataset_release

## 功能块 validate_dataset_release（新增）← R197

- **validate_dataset_release** [L0|新增]（脚本入口：src/validate_dataset_release/＋__main__.py，`python -m src.validate_dataset_release`〔2026-11-24 门口勘正：原括注 scripts/validate_dataset_release.py〕）
  - 职责：数据集本地校验编排：成对与哈希、索引字段、paired 子集的逐档 KPI 三项检查，输出报告并以退出码表达结论。
  - 签名意图：输入: 数据集目录 / 输出: 校验报告 JSON / 错误: 任一项不过→非零退出。
  - 调用方：用户命令行
  - tested 策略：自有单测（含反例）
  - 核验命令：测试: validate_dataset_release（继承 R197"每条 meta 与 data 成对、sha256 与清单一致、索引字段齐全、paired 子集每条标注含 KPI 数值"）
  - **check_pairs_and_hashes** [L1|新增]
    - 职责：逐条核对 meta 与 data 成对、文件 sha256 与 SHA256SUMS 一致。
    - 签名意图：输入: 数据集目录 / 输出: {missing[], hash_mismatch[]} / 错误: 无。
    - 调用方：validate_dataset_release
    - tested 策略：上游覆盖: validate_dataset_release
    - 核验命令：上游覆盖: validate_dataset_release
  - **check_index_fields** [L1|新增]
    - 职责：核对索引每条的必备字段齐全且取值合法（子集三选一；kpi_source 属于 nrf24、esp32 或 sim）。
    - 签名意图：输入: index.json / 输出: {bad_entries[]} / 错误: 索引不可解析→非零退出。
    - 调用方：validate_dataset_release
    - tested 策略：上游覆盖: validate_dataset_release
    - 核验命令：上游覆盖: validate_dataset_release
  - **check_paired_kpi** [L1|新增]
    - 职责：核对 paired 子集每条录音的标注都带 KPI 数值（jam:per 等七键）；legacy 与 corpus 子集不作此要求。
    - 签名意图：输入: 数据集目录 / 输出: {entries_without_kpi[]} / 错误: 无。
    - 调用方：validate_dataset_release
    - tested 策略：上游覆盖: validate_dataset_release
    - 核验命令：上游覆盖: validate_dataset_release
    - 〔改造点·快速通道（D1① 2026-11-26）：`jam:comparable=False` 且 `jam:n_judged==0`（link_blocked／满窗零接收）时，允许 `jam:per`／`jam:n_sent`／`jam:n_lost` 为 `None`（PER 不适用）；仍要求有限 `jam:n_judged`／`jam:n_frames` 与合法 `jam:kpi_source`〕

## 功能块 verify_note_numbers（新增）← R199

- **verify_note_numbers** [L0|新增]（叶子；脚本入口：src/verify_note_numbers/＋__main__.py，`python -m src.verify_note_numbers`〔2026-11-24 门口勘正：原括注 scripts/verify_note_numbers.py〕）
  - 职责：短文数字复算：读"数字→命令"对照表（短文里的每个数字对应一条机读命令），逐行执行并把命令输出与对照表登记的期望值比对，输出逐行通过表；任一行不过则非零退出。
  - 签名意图：输入: 对照表路径（TSV：标签、命令、期望值）/ 输出: 逐行结果表 / 错误: 命令非零退出或期望值不符→该行记不过（不中断其余行），最终退出码非零。
  - 调用方：用户命令行
  - tested 策略：自有单测（小对照表）
  - 核验命令：测试: verify_note_numbers（继承 R199 验收①"对照表内每个数字可由一条机读命令从快照复算得到，逐行 exit 0"）

## 交付物批（演进轮⑭）——无代码单元

- **R180 场景族两件**：esp32_2412_bln_500k.yaml 与 esp32_2412_bln_20m.yaml——规格取需求 R180"内容"（键值见条目）；schema 侧经 validate_scenario_schema 承载；验收取 R180 ①②③。
- **R182 ESP32 编排面基线根因排查与修复**：规格取需求 R182"内容"（四个排查面、2 天时间盒）；**修复落点待根因明确后经快速通道回本阶段登记**（可能落在 drive_esp32_link、_open_dut_source 或固件）；验收取 R182。
- **R190 联合采集轮**：规格取需求 R190"内容"（矩阵、识别语料、采集日志、判据预先钉死、授权日志按 run.log 实测值）；机读对账经 verify_capture_round 承载；验收取 R190 ①至⑤。
- **R191 在册口径勘正包**：规格取需求 R191"内容"的位置清单；验收取逐项 grep 勘正标记加 fn-score 打分闭环。
- **R192 旧 run 口径标签**：19 个 run 目录各加 LEGACY_NOTE.md（一条 shell 命令批量写入）加 fn_docs/results/ 汇总清单；验收取机读对账命令（19/19、清单行数=19）。
- **R195 清洗·双许可·英文 README**：清除 tests 中 11 处设备序列号字面量、LICENSE 与 LICENSE-DATA、README.en.md；导出集扫描经 export_release.scan_release_for_secrets 承载；验收取 R195。
- **R197 datasheet 与 Zenodo 发布**：规格取需求 R197"内容"（八项 datasheet、CC-BY-4.0、上传须用户显式批准）；本地校验经 validate_dataset_release 承载。
- **R198 jam: 扩展提案 issue**：字段表与最小示例 meta；对外提交须用户显式批准；验收取字段表与写入器键集的机读对照。
- **R199 短文**：规格取需求 R199"内容"；数字复算经 verify_note_numbers 承载；arXiv 上传与投稿须用户显式批准。
