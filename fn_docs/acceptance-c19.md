# 验收报告：无人机链路抗干扰测试平台（演进轮⑫+补审+授权轮·c19 全量终检）
> fn-close 独占产出。核验输出原样粘贴，禁止转述、禁止"概括为通过"。
> 本报告不宣布"验收通过"——终审归用户。
> **2026-11-24 勘正横幅（原文不回改）**：2026-11-24 原始数据复核已修正部分在册有效性口径，详见分析报告 [2026-11-24-466546.md](analyses/2026-11-24-466546.md)、[2026-11-22-d3e943.md](analyses/2026-11-22-d3e943.md) 及 `fn_docs/results/` 快照（`2026-11-24-有效性强度读数.json`、`2026-11-24-识别增强可行性探针.json`、`2026-11-26-离线交叉验证快照.json`）。核心修正：①协议级“55 dB 完全阻断／邻信道 60 dB 全零／PER 1.41%”已撤回（实为 2 轮中 1 轮的单帧 `blocked` 事件，1.41%＝1÷71 含停机后 61 行，且“失效即停”已于 R200/B101 舍弃，改为判据触发后继续扫描）；②真机域“留出 9/10”仅反映同配置重复稳定性，全真机池 40 条留一交叉验证 25/40=62.5%（`partial_band` 0/14）；③数据集主索引于 11-21 后为 201 条。引用有效性与分级结论以勘正后口径为准。

## 终检一览
| 终检 | 命令 | 结果 | 证据 |
|---|---|---|---|
| ① 桩+全量测试+镜像 | scripts/fn-check.sh | 三项全过（桩 0/4717 passed/镜像 WARN 级在册族） | §1/§2 |
| ② 接线与实跑 | — | 过（本周期增量面实跑 5 项+真机五面在档） | §3 |
| ③ 矩阵双向 | scripts/fn-doc-lint.py | 916 错=在册基线 852（c18 归因）+本周期净增 64 条同族（解析器局限归因，无真漂移） | §4 |
| ④ 非功能对照 | — | 逐条过（本周期新增 4 条+重点既有抽验） | §5 |
| ⑤ 报告完整性 | — | 无自封结论、末行固定句在 | — |
| ⑥ 目录清点 | — | scratch 无/vendor 无件/参考资料与外部依赖登记齐/环境可复建 | §6 |

## 1 桩检查（全量输出原文）
```
== ① 残留桩 ==
PASS 残留桩 0 处
```

## 2 全量测试（全量输出原文·首尾）
```
== ② 全量测试 ==
================= 4717 passed, 4 warnings in 336.00s =================
PASS 全量测试
== ③ tests 镜像结构（警告级） ==
…（WARN 全部为在册上游覆盖族：资产件/私有件/__pycache__，c18 同册）
== 汇总 ==
全部通过
```

## 3 接线与实跑（本周期增量面；存量由全量+functions.md 承载；真机五面见 §5 授权轮行）
- **start_serial_line_reader/双 drive/run_baseline_check**（B89）：读线程 per_tick_idle 语义+帧数分档；wired 真机=B91 真机轮（NRF KPI 帧流 121 行×10 轮）+授权轮双腿。
- **validate_scenario_schema/guard_compliance/2476 族**（B90）：67→68 键（rx_channel B91 续）；wired 实跑=R165 子扫 run（monitor plan 声明）+授权轮 demo auto 6 轮（guard 注记在 events）。
- **build_link_quality_area/build_report 实测对照**（B90/补审 I3）：wired 实跑=授权轮同信道 run 180842（失效判定+blocked 帧入档；报告实测节 source 分层）。
- **calibrate_confidence CLI**（B92+B94+fn-close 补 --obs-manifest）：实跑 `python -m src.calibrate_confidence --model … --index dataset/index_b94_cal.json --domain sim` → T=0.038446486911211615/ECE 0.6680874080563791→0.10129099082398556/n_cal=12（走查环复算确定性复现）；主索引整池+全缺省锚 → T=0.21875496768814198（F3 三层排除实证）。
- **run_relative_gain_calibration CLI**（B93+授权轮 --rx-channel）：`--backend sim` 实跑 steps=4 deltas=3 档差恰=步进；真机六档表落 calibrations/relative_gain.json（压缩形态限界在册）。
- **R165 子扫真机**（182602）：retune=set_rx_freq+四段中心 2448.5-2451.5 精确+每段 256000 bin 行；**center 注入正源修复**（授权轮发现 GB 段换频交互缺陷）随批。
- **write_b210_tx_stream 快速路径**（授权轮②）：chunk 65536 实证 U≤1/档（56MHz USB3）；tests 132 passed。
- run_scenario sim 实跑（fn-close 取证）：completed/exit 0/runs/20261118-185716。

## 4 需求→函数对照表与 lint 分诊
```
== 916 错误, 134 警告 ==
```
双点对账：c18=852（在册基线，c17 归因解析器局限族）→c19=916，净增 64 条归因——域三十六~三十九矩阵新行（R160-R169 需求 ID/中文括注复合单元格/快速通道件概览树缺——lint 解析器对新域段与复合条目的既有误切形态，同族先例 c16/c18 §4）。人工双向复核（R156→start_serial_line_reader+drive×2+run_baseline_check wired（B89）/R157→run_baseline_check 分档 wired/R158→validate_scenario_schema+guard_compliance wired+2476 族三件在库/R159→build_link_quality_area+build_report wired/R160→B91 交付物（真机轮+授权轮两腿+ESP32 腿终版）/R161+R163+R169→B94 语料三合一（ladder 考卷 6/6+观察 18+训练库 54）/R162→execute_gb42590_protocol 放宽 wired+授权轮补采 6 条重训 26（held-out 9/10 维持）/R164→calibrate_confidence+predict_style cal_conf wired（专池 T=0.0384 在库）/R165→open_b210_backend set_rx_freq+capture_monitor_spectrum subscan wired（授权轮验收②）/R166→run_relative_gain_calibration+view_calibration_status wired（真机表在盘）/R167+R168→B94 交付物（demo 重采 12 轮+空壳 222→111 清零）——functions.md 各行+tracker 各批行（含 B90-B93 补审重勾行）+git log 对应三方一致（各批批间门评审轴+补审八报告在案）。

## 5 非功能约束逐条（本周期新增+重点既有；全量族由 4717 绿承载）
| 约束 | 判据 | 验证输出 |
|---|---|---|
| 编排不阻塞（演进轮⑫） | DUT 读线程不阻塞采集 tick | tests/drive_*（B89 per_tick_idle 族+per_tick_idle 续轮 B92）全量内绿；真机=授权轮 121 帧×10 轮+blocked 帧实时入 kpi |
| 板卡计数不被扰动（演进轮⑫） | rts/dtr=False 非侵入 | B69 实证锚+tests；授权轮串口探测/听窗全程该配方（NRF seq 连续无清零——180842 前后听窗实证） |
| sim 口径零回归（演进轮⑫沿） | dut=sim 逐位不变 | R96 红线沿——全量 4717 内 sim 族零变（B94 r139 e2e/缺省单窗三形态零变在案） |
| 实测数据如实分层（演进轮⑫） | 实测/sim 分层标注 | R159 用例+授权轮报告实测节（source 列/空态不冒充）；b88 考卷 10/12 与观察 8/12 如实披露（不粉饰） |
| 域模型防覆写（⑪沿） | 任一域训练不写另一域 | B94 sim 重训（22→54）前后真机域 92800e0a 逐位同；授权轮 R162 重训真机域（20→26）前后 sim 域零写 |
| 真机域识别零回归（⑪沿） | 9/10 回归锁 | test_b82_heldout_regression 4 passed（R162 重训后 9/10 维持——pb 未翻正如实登记） |
| sim 识别零回归（⑨沿） | CV 不倒退 | frozen 0.9740807715491259 逐位同（B94 模型更替后复验）；ladder 6/6 翻正 |
| 识别验收防泄漏（⑨沿+R164） | held-out 永不入训+校准集三方零交 | 泄漏锁 8 用例（54/观察 18/校准 12 三方双零交）绿 |
| 拒识诚实性（⑨沿） | 无信号不冒充 | no_signal 契约测试绿（授权轮 R162 语料 no-signal 段不入训——B88 判据沿） |
| 数字纪律（沿） | 只引实测 | 走查环抓获 3I（校准数字/邻信道键误/索引口径）全部勘正+复走查过——本周期数字纪律由走查环闭环背书 |
| 观察面零行为扰动（⑥沿） | 观察键不破坏既有校验器 | B94 授权轮 monitor.csv 六列（尾两列）——DictReader 消费面兼容实证+溯源器绿 |
| 合规红线（沿） | 超功率/越带拒 | 全量内 guard 族绿；授权轮发射全程 ≤60dB+屏蔽环境（用户在场监督） |

**授权轮真机五面**（详细读数=fn_docs/实施-授权轮真机验证-20261117.txt+两个 ESP JSON+补记①-④）：B91 两腿（同信道 55dB blocked+失效即停/邻信道 60dB 全零）、R165 验收②（retune=set_rx_freq+段中心精确+center 正源修复）、R166 验收②（六档差值表+压缩形态限界）、R162（pb 补采 6+重训 26+9/10 维持）、R167 auto 档（6 轮轴断言+RX2 -1.8dB 真接收）；ESP32 腿终版（窄带 S 形两轮+宽带全零=部分带/全带效率差+三链路画像）；RX2 定案（15 场景+CLI+手册勘正）。〔2026-11-24 勘正（含 R200/B101 移交，原文不回改）：①B91 两腿“同信道 55dB blocked+失效即停／邻信道 60dB 全零”已撤回——实为 2 轮中 1 轮 `20261117-180842` 55 dB 档单帧 `blocked`（窗内 1/10=10.0%，1.41%=1÷71 含停机后 61 行），邻信道缺正式 `bln` 55 dB 覆盖观测；**“失效即停”已于 R200（2026-11-24 裁决，B101 落地）舍弃，现行口径为判据触发后继续扫描**；②ESP32 窄带两轮原始计数与直测脚本不在仓，全带全零为单轮小样本（0/28 Wilson 上界 12.1%）；③R162 留出 9/10 为同配置重复口径，全真机池 40 条留一 25/40、`partial_band` 0/14。〕

## 6 目录清点（scratch 逐目录去向 | vendor 逐件六字段+SHA | 数据源登记核对）
```
$ ls -d fn_work/.scratch → 不存在（无主暂存零）
$ ls fn_docs/vendor     → 不存在（vendor 无件——vue.global.prod.js 经 /assets/vendor 路由托管，
                           sha 在 requirements 外部依赖行在册；c18 同册口径）
$ ls fn_work/requirements.txt fn_work/.venv/bin/python → 两者在位（依赖清单入库+环境可复建）
$ runs/ 在位（gitignore 运行时域，盘上 427 轮+dataset/index.json 183 条全活）
```
参考资料节：10 项登记齐（含历史参考标注 2 项+重建正本注记 1 项）；外部依赖节 7 行齐（B210 USB3 约束已随授权轮② Ruling 入册）。B94 四清单 JSON+授权轮三 JSON+实施 txt×6 全部入库。

## 走查环记录（清零出门）
- 第 1 轮：3 Important（①校准数字与在库模型不符——F3 堵口验证误写整池 T，已专池重校写回 T=0.0384；②181017 邻信道腿 dut_freq_hz 键 sed 误伤——物理频差成立论证+档案勘正；③索引结构口径过期——183/B21036/sim147 回填）+3 Minor；修复后**全量 4717 重跑绿**；复走查 ①②③ 全过+新 2 Minor（手册残句）当场清零。
- 残留 Minor 留档：probe_b54_corpus.py 无进度输出（体验项，后续）；git 工作区领先（本报告随收口 commit 落库）。

以上为终检事实，验收与否由用户判定。
