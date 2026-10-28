# 验收报告：无人机链路抗干扰测试平台（改进轮 R116–R127 · c10）
> fn-close 独占产出。核验输出原样粘贴，禁止转述、禁止"概括为通过"。
> 本报告不宣布"验收通过"——终审归用户。
> 周期范围：改进轮（R116–R127 共 12 条，批 B64–B67 四批，批间门双审+批内修订+收敛复审逐批过）+ fn-close 走查环（1 轮发现 F1 Important→修复→scoped 复走查 PASS 清零）。R1–R115 终检结论见归档 acceptance-c1…c9.md（本周期全量复跑覆盖其测试面）。R122/R123 用户裁决本期跳过（落点在插件缓存、非本仓范围，编号保留不复用）。

## 终检一览
| 终检 | 命令 | 结果 | 证据 |
|---|---|---|---|
| ① 桩+全量测试+镜像 | scripts/fn-check.sh | 三项全过（EXIT=0） | §1/§2 |
| ② 接线与实跑 | run_scenario/TestClient 直打 | 过（R116/R125/R127+F1 四项实跑兑现） | §3 |
| ③ 矩阵双向 | scripts/fn-doc-lint.py + 独立核对 | 604 错=在册假阳族基线（c1–c9 同源）+独立核对 10 条需求全链/0 漏 | §4 |
| ④ 非功能对照 | — | 逐条过 | §5 |
| ⑤ 报告完整性 | — | 无自封结论、末行固定句在 | — |
| ⑥ 目录清点 | — | 无 .scratch 无主件/vendor 户口在/产物 gitignore | §6 |

## 1 桩检查（全量输出原文）
```
== ① 残留桩 ==
PASS 残留桩 0 处
```

## 2 全量测试（全量输出原文）
```
================= 4285 passed, 2 warnings in 180.50s (0:03:00) =================
PASS 全量测试
```
（fn-check.sh §②内嵌全量；B210 在位时 5 条设备门用例转真跑全过。改进轮起点基线 4228，+57=改进轮新增用例与走查修复用例。）

## 3 接线与实跑（顶层入口 + 本周期新面）
```
run_demo CLI（scenarios/demo_smoke.yaml）:
run_demo: run_dir=.../runs/20261028-230641 status=completed failure_levels=0 report=.../report.md traceability=passed ledger=skipped(no_entry)
rc = 0

R116 openapi 双端点（TestClient 实打）:
R116 实跑: /api/openapi.json = 200 | 默认端点 = 200 | openapi 键 = True | components.schemas = True

R127+F1 distance record:true（run_scenario 无头入口）:
R127+F1 实跑: status = completed | distance_step = 2 | 首档标注 start/count = 0 5120

R125 重新校验（真跑→手改→复核）:
R125 实跑: 手改后 passed = False | mismatches 点名 = 1 | reverify 只读(md5 前后不变) = True

R126 真实训练模型（落盘产物只读核验）:
train_meta n_samples=57（sweep 40/tone 4/chirp 4/pulse 3/partial_band 3/bandlimited_noise 3）；AI 页六样式走模板路（features.template_path=true）非 demo 玩具路径
```

## 4 需求→函数对照表（改进轮域二十六）
| 需求 | 函数 | 核验命令 | 结果行 |
|---|---|---|---|
| R116 openapi 双端点 | create_console_app/_openapi_schema | pytest tests/serve_console -k openapi | 3 passed；实跑 §3 双 200 |
| R117 日期过滤错误上屏 | build_dataset_area（dataset_area.py detailText） | pytest tests/browse_dataset_library | 32 passed（含 Playwright e2e） |
| R118 RFF/EMC 错误上屏 | build_rff_pipeline_area/build_emc_area/demo_emc_flows | pytest tests/demo_rff_pipeline tests/demo_emc_flows | 32 passed（含 2 e2e） |
| R119 端口四态细分 | serve_console/_port_in_use/_time_wait_residual/_port_time_wait_verdict | pytest tests/serve_console -k "port or half_open or mixed or sock_diag" | 16 passed |
| R120 场景名单点过滤 | build_scenario_cards/_cardable_name | pytest tests/serve_console -k "consistent_across_three or hash_and_question" | 26 passed |
| R121 attenuation 16 键钉住 | run_power_ladder（测试面） | pytest tests/run_power_ladder -k r121 | 4 passed（删键/加杂键变异红） |
| R124 tracker 归档 | （杂务） | grep 历史未勾非预告 | 0 |
| R125 重新校验按钮 | serve_run_artifacts/_reverify_report | pytest tests/serve_run_artifacts -k reverify | 9 passed；实跑 §3 只读翻红 |
| R126 真实训练模型 | train_classifier（数据动作） | pytest tests/predict_style tests/serve_console | 217 passed；产物核验 §3 |
| R127 distance 交窗 | execute_scenario/_run_distance/_assemble_distance_tx_window | pytest tests/run_demo/test_distance_record_window_e2e.py | 4 passed（含走查 F1 修复断言③） |
| R122/R123 | （本期跳过——落点在插件缓存，用户裁决 2026-10-21） | — | 编号保留不复用 |
| 走查 F1 distance 标注窗 | _backfill_annotation_spans（首档回贴窗首） | pytest tests/write_sigmf_recording | 111 passed（+2 F1 单测）；gb 路径零回归 |

fn-doc-lint 604 错分诊（与 c9 基线 538 同源，本周期新增同族）：死代码 211（动态注册/HTML 路由——②道实跑独立证伪）/矩阵解析 126+47（解析器与演进格式脱节，独立核对替代：R116–R121/R124–R127 十条需求「在册+责任矩阵+实施注记」10/10 全链、新面函数 wired 行 15/16（_recording_ctx 为 record_run_streams 内部私有宿主行承载））/状态词 69/批次表与 Ruling 格式族/git 三方 WARN/私有助手漂移 5（DEMO_CHECKLIST 等 c4 时代在册族）。

## 5 非功能约束逐条（本周期新增/复验）
| 约束 | 判据 | 验证输出 |
|---|---|---|
| 行为级正负用例（改进轮） | R116–R127 每条带正向+负向断言 | 全量 4285 passed；各批变异自证全红（B64 四组/B65 撤解析/B66 删键撤端点/B67 撤装配/F1 撤回贴） |
| 零新增依赖（改进轮） | 不引入新包 | git log 本周期 fn_work/requirements.txt 0 提交；pip list 176 行与周期前同源 |
| 安全（任何异常先停发射） | R127 装配/档循环异常路径 | 对抗 P1–P4 探针：start_tx 抛/tap 抛/急停旗/read 异常四路径 calls 尾部均 stop_tx+set_tx_gain(0) |
| 并发安全（R98） | distance finally 先停发射后 close | 对抗实证 seq=[stop(tap_capture_close), tap_close]；R98 既有用例不破 |
| 交窗真机实证（R98） | sim 侧全绿；真机面 | distance E2E 4 passed（sim）；b210 distance 交窗留待现场（文档已披露） |
| 数字纪律 | R126 训练数字只引实测 | 走查独立复算 57 样本/56-59 自对照/65.4M 真机拒收逐个吻合 |

## 6 目录清点
- `.scratch/`：不存在（无无主暂存）。
- `fn_docs/vendor/`：无独立 vendor 目录；前端框架 vue.global.prod.js 在仓（fn_work/src/localize_console_assets/vendor/，requirements.md 外部依赖节 896 行登记：来源/用途/托管路由在册）。
- 产物 gitignore：`fn_work/models/demo.json`、`fn_work/calibrations/leakage.json`、`fn_work/dataset/index.json` 均 git check-ignore 命中（R126 模型产物落盘即用不入库，与 .gitignore:25 一致）。
- 环境可复建：fn_work/requirements.txt 16 行在库；fn_work/.venv 在位（Python 3.14.8）；走查实证 fresh venv 复建+首跑全链路 completed。
- 参考资料登记：requirements.md 参考资料节（78 行起）在册；外部依赖节逐条在册。

## 走查环记录（fn-close 独占纪律：走查/修复/复走查三动作独立派发留证）
- **第 1 轮走查**（子代理 agent_745f76be，对抗发现表 17 假设）：17 项中 16 项主张独立复算成立；**1 Important（F1）**——distance 录音标注窗落底噪区（信号区 samples [0,4096) 无标注覆盖，首档 count=0 无 no_overlap 标记；根因=装配期 tick 信号块 ts 早于全部档事件 ts，块到达序映射把三档推到窗区末端）；2 Minor（playwright BEWARE 告警未登记、标注窗限定句建议）。
- **修复**（子代理 agent_2940c12e，fn-implement 口径）：F1 修法 A=首档未越窗回贴窗首（`_backfill_annotation_spans` raw_starts[0]=0 规则），越窗不回贴保持 no_overlap 如实；补 distance 标注窗 E2E 断言（信号区覆盖率 ≥90%）；关键披露=原缺陷为时序依赖（int(ms) 截断侥幸，变异十轮 6 红 4 绿），修复使覆盖从概率性变确定性。提交 f570853+7640bd6；全量 4285 passed/0 failed。Minor-3（BEWARE 句）本阶段直改 c5dc76e。
- **第 2 轮 scoped 复走查**（子代理 agent_0e4ab2f4，仅核修复面）：PASS——distance 五轮首档恒 start=0 覆盖信号区 100%、gb 路径零回归（两轮 coverage=100%）、变异撤销回贴→3 单测红+E2E 9 红 1 绿；档案一致性全对；Minor-3 句属实。**Critical/Important 清零，Minor 2 条留档**（①首/次档精确边界与时序实例值、②tracker 变异自证证据文件为 /tmp 临时物——实质已另行证真）。

## 未完成项
无（改进轮 R116–R127 全部关批；R122/R123 为用户裁决跳过非未完成；b210 distance 交窗真机实证与 R126 真机泛化按文档披露留待现场/后续改进项，均已在 user-guide 限界登记）。

## 本周期门态账（批间门全记录在案）
| 批 | 实施 | 双审 | 批内修订 | 收敛复审 | 关批 |
|---|---|---|---|---|---|
| B64（R116/R119/R120+附带） | 62dd743+dc5f189 | 三轴 PASS 0C / 对抗 0C 4I | F-1~F-4（a7a1a33+0c879f7） | PASS 0/0/0 | 8f152e7 |
| B65（R117/R118） | d0e8277+b4ab885 | 三轴 PASS 0C / 对抗 0C 2I | F-1 e2e 加固+F-2 勘误（e6ab24e+1c0daaa） | PASS（1M 清尾） | 8e7de64 |
| B66（R121/R125/R126） | f7dcd91+f3c95b0 | 三轴 PASS 0C / 对抗 0C 2I 3M | I-1 验收命令勘正+I-2 归因+sim 披露（f6d89f2） | （纯注记勘正，双审实证代码 0C） | 46c560f |
| B67（R127） | 66a0274+docs | 三轴 PASS 0C / 对抗 0C 3I 3M | I-1 装配即 tick+I-2 token 换新+I-3 登记+B6 单源（ad690a3） | PASS 12/12 探针 | e6d5d58 |

以上为终检事实，验收与否由用户判定。
