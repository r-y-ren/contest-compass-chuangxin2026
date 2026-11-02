# 验收报告：无人机链路抗干扰测试平台（TX 发射诊断观察 R135–R136 · c13）

> fn-close 独占产出。核验输出原样粘贴，禁止转述、禁止"概括为通过"。本报告不宣布"验收通过"——终审归用户。
> 周期背景：c12 归档（acceptance-c12.md）后经 grill/divide/scaffold（域三十立项：诊断 §7+fn-grill 代码事实收窄）→ B75 单批 5 函数（五 commit+批间修复 a048e43）→ 批间门双审（评审 0C/2I/6M+对抗 1C/2I/6m 全修+scoped 复审过）。用户裁决"收口进 fn-close"（2026-11-02）。

## 终检一览
| 终检 | 命令 | 结果 | 证据 |
|---|---|---|---|
| ① 桩+全量测试+镜像 | scripts/fn-check.sh | 残留桩 0 / 4380 passed / 镜像警告级 | §1/§2 |
| ② 接线与实跑 | — | 过（本批 5 函数调用点 grep+管线级实跑；存量 119 顶层函数由全量+functions.md 各 wired 行承载，c1–c12 历轮同口径） | §3 |
| ③ 矩阵双向 | scripts/fn-doc-lint.py | 631 错=在册假阳族基线 625（c12 双点实测复现）+B75 净增 6 条同族（逐条归因解析器局限，独立复算无真漂移） | §4 |
| ④ 非功能对照 | — | 逐条过 | §5 |
| ⑤ 报告完整性 | — | 无自封结论、末行固定句在 | — |
| ⑥ 目录清点 | — | scratch 无/vendor 无/数据源登记齐/环境可复建 | §6 |

## 1 桩检查（输出原文）
```
== ① 残留桩 ==
PASS 残留桩 0 处
```

## 2 全量测试（输出原文）
```
== ② 全量测试 ==
============================= test session starts ==============================
platform linux -- Python 3.14.9, pytest-9.1.1, pluggy-1.6.0
================= 4380 passed, 2 warnings in 185.07s (0:03:05) =================
== ③ tests 镜像结构（警告级） ==
（源文件无同名测试 WARN 族——c1 起在册形态，非本周期引入；attach_tx_stats 有镜像同名测试目录，WARN 为脚本同名启发式口径错位族）
== 汇总 ==
PASS（①②过、③警告级）
```
（基线对账：c12=4364 passed+1 skipped（占位）→ c13=4380 passed/0 skipped：+15 新用例（5 流写族+2 start_tx 族+5 attach_tx_stats 族+1 sim e2e+1 distance 透传）+批间修复 +2（C1 管线级+I1 源契约）−占位转正，分毫不差。）

## 3 接线与实跑
- 新面顶层 `attach_tx_stats`：静态调用点 2 处（run_demo.py 收尾段 `_attach_traceability` 后+`_execute_pipeline` except 分支异常轮兜底——B75 对抗 C1 修复）；**管线级实跑**：test_r135_failed_run_tx_stats_persisted_on_stream_failure（真 run_scenario 无头入口+真 B210Backend+假流恒欠载 4 块熔断→result.json tx_stats={0,4,4,0} 落盘、status=failed）+sim 轮 e2e（tx_stats=null 键恒在）；自有单测 5 用例三族。
- 改造 `write_b210_tx_stream`（异常挂载+逐块 WARN+同源计数）：调用点 B210Backend.start_tx 1 处；26 passed（21 既有零回归+5 新）。
- 改造 `B210Backend.start_tx`（log 透传+异常兜底）：三编排调用点（leakage 不传 log 行为不变）；126 passed（含恒欠载熔断→last_tx_stats=partial+BackendError 原样）。
- 改造 `execute_scenario`/`execute_gb42590_protocol`（鸭子判据透传，Ruling 在 tracker B75 节）：调用点 grep 各 2 处（log_cb/tx_kwargs）；32/48 passed 零回归+distance 双形态行为级用例+gb 源契约守护用例（变异删除透传可杀——scoped 复审实证既有 219 用例对该变异零红的盲区，守护用例转红）。
- R135/R136 无代码单元的文档面（user-guide 判读节/responsibility 对抗修复注/requirements 勘正）随 a048e43 落档。

## 4 需求→函数对照与 lint 分诊
```
== 631 错误, 105 警告 ==
```
双点实测对账（B72 勘正先例）：c12 时点文档恢复复跑=**625 错**（与 c12 报告分毫不差）；c13=631，净增 6 条整行集合 diff 逐条归因——**全部为 lint 解析器局限对演进格式的假阳，无真漂移**：①点号函数名（`B210Backend.start_tx`：lint 函数名正则 `[A-Za-z_]\w*` 不含点→状态词非法/三方漂移/概览树成员/调用方拆行 4-5 条——tracker 完成行实在（`- [x] B210Backend.start_tx · wired` 勾+证据，独立复算 count=1）；②括注调用方文本（attach_tx_stats"run_demo（收尾段，与 _attach_* 同段）"被逗号切分→"调用方不存在"×2+死代码×1——调用点 grep=2 处实证）；③矩阵行 R135/R136/两行括注（域二十七/二十八/二十九同族在册：解析器不认矩阵行新 R 号与括注文本）；④"批次表引用未知函数: sim"=batches Ruling 变更记录行"sim/replay 恒不传"文本误判。消失 13 条=同族旧文本被 B75 行替换的解析抖动。
- 矩阵人工双向复核：R135→attach_tx_stats（+write_b210_tx_stream 挂载/start_tx 兜底链）wired ✓、R136→write_b210_tx_stream（+start_tx 透传+两编排调用点）wired ✓；全函数调用链闭合到入口（attach_tx_stats←run_demo 两调用点；流写层←start_tx←三编排）；tracker B75 节 33 行全勾（进入五步 5+5 函数×5+批间门 3）、五 commit 哈希与 git log 逐行复算一致（批间曾发生一次 sed 预写错哈希 3cd7315——当步勘正 ec4fc72，全文零残留）；batches 批表清空、B75 移入 history.md。
- R135→pytest tests/attach_tx_stats 5 passed+e2e+管线级失败轮用例；R136→tests/open_b210_backend 26+126 passed+distance 双形态+gb 源契约；全量 4380 承载。

## 5 非功能约束逐条（本周期重点；存量族由全量+变异承载）
| 约束 | 判据 | 验证输出 |
|---|---|---|
| 观察面零行为扰动（演进轮⑥新增） | TX 执行路径逻辑零改、sim/replay 行为不变（R96 红线沿用）、result.json 新增键不破坏校验器/溯源验证器/重放工具 | sim 轮 e2e run.log 零 TX 行（对抗 exp B 实证）+透传鸭子判据双形态用例（sim kwargs={} 零关键字——log=None 关键字也 TypeError 的首版实错当步修复并 Ruling）+全量 4380 绿（R105 溯源 221 用例/重放工具 43 用例在内零回归） |
| 零新增依赖（演进轮⑥） | 不引入新包 | 本周期代码仅标准库（json/os/inspect）；requirements.txt 零提交 |
| 行为级正负用例（沿用） | 新面带正负断言 | C1 管线用例变异删兜底→KeyError 'tx_stats' 转红（scoped 复审实证）；gb 源契约删透传两行→转红而既有 219 用例零红（盲区实证）；流写层六变异（删记录/删挂载/dict 写 null/删兜底/删透传/删 null 键）全被杀（对抗 b 方向） |
| 台账可照抄（沿用） | 证据命令整段复制可重跑 | functions.md B75 五行核验命令逐条复现（评审轴复跑 131=5+126 分项和）；Ruling 双登记（tracker+batches） |
| 数字纪律（沿用） | 平台指标只引实测禁止预写 | 批间一次 sed 预写错哈希当步勘正入档（ec4fc72）；m1 立项数字 5000/2 经对抗实测勘正 4096/1（tone 配方 n_samples 固定、duration_s 不映射——四处文档同步）；lint 基线 625 双点复现实测 |
| 手册零出错（演进轮②沿用） | 手册/user-guide 命令可照抄 | user-guide 新增判读节命令经 C1 管线用例同路径实跑承载；README 诊断观察段数字已随 m1 勘正 |
|（存量 21 条：合规红线/实时性/插槽/安全/溯源/离线/录音确定性/并发安全/阶梯保真/交窗实证/固定衰减域/模型锚定/溯源可证伪等） | 各自用例 | 全量 4380 passed 承载（c1–c12 历轮逐条在案，本周期未触及其行为面） |

## 6 目录清点
- `.scratch/`（仓库根/fn_docs/fn_work）：无此目录。
- `fn_docs/vendor/`：无此目录（无外发物）。
- 外部数据源登记：requirements 外部依赖节含"新增依赖（演进轮⑥）零新增"行；参考资料与实际文件对得上（docs/诊断-TX发射无效-20261017.md 重建在库+重建注记/设备清单/B210 说明 PDF 三份在位实测；历史参考 3 处标注在册）。
- 环境可复建：fn_work/requirements.txt 在库、.venv 在位（Python 3.14.9）。
- 本周期产物落档：域三十立项四文档增量（requirements/responsibility/README/user-guide）+implementation 四文档（functions 五行/batches 清空+Ruling 行/history B75 行/tracker 33 行+批间修复注）全部随七 commit 入库（1f5fcdd/b7b5ce4/685b7b2/fcb75aa/9c2ea92/a048e43/2e3992a+记账 ec4fc72/1f2e8b8）。

## 用户走查环（2026-11-02，2 轮+读回自查收尾）
第 1 轮（对抗走查子代理，user-guide 全文 21 条命令/功能段照抄实跑+10 项否证假设）：0 Critical / 2 Important / 4 Minor。F1（TX 判读表缺 null 第三形态——用户最先跑的 sim 轮落到未定义判读）与 F4（R135 接线前存量轮无键被误读为故障）已修（判读 1 补 null 正常形态+历史轮注）；F2（tracker B75 批间门三行证据命令裸串不可照抄——重放实测 exit 2）已修（三行改单引号整串形态，R133 工具重放三行 exit 0+matches_claimed true——B74 R134 口径）；F3（c12 归档 git 未跟踪=收口前过程态）随本收口提交闭环；F5（串口选错静默超时无提示）已修（B 组节补提示句）；F6（replay_ledger_all.py 无参防护）**留档不修**（未完成项节承载）。sim 侧重点口径双路（CLI+API）实跑坐实：tx_stats=null 键恒在、run.log 零 TX 行、汇总行仅正常收尾轮（代码 L202 return 路径坐实）。
第 2 轮（scoped 复走查子代理）：F1/F2/F4/F3 四项过+抓到 F5 修复失实（主会话锚错文件致条件分支静默跳过——声明已修实未落盘，按 Important 处置）与 F6 留档句未落两项一句话级缺口。补齐后第三轮为读回自查（纯文档两处 grep 各 1 命中在案）——清零出门。修复零越界（fn_work 代码零改动，git status 全程仅 fn_docs 文档）；lint 复跑 631 持平零漂移（F2 形态改写不产生新 lint 面）。

## 未完成项（降级判据延后，非假完成）
- R135/R136 **真机轮降级判据未跑**（发射逐次授权+用户在场守急停——B 组纪律沿用）：①手册第 1 章②原样真机轮跑一次，读 result.json tx_stats 与场景 n_samples 对照（demo_smoke 预期 4096/1，B75 勘正口径）；②run.log grep 逐块 TX send 记录（汇总行仅正常收尾轮——设计口径注在案）。读数即分叉证据（sent=0/短供块→编排供块问题；sent>0 仍收不到→频率/幅度/耦合）；**实锤汇报后是否进修复轮（阶梯持续供块）由用户裁决**（范围外在册）。命令级与 e2e 级验收已全绿，本项属设计内延后非缺口。

- 走查环 Minor 留档（c13 环 F5/F6 处置）：F5=串口选错静默超时提示已补 user-guide B 组节；F6=`scripts/replay_ledger_all.py` 无参数防护（argv[1] 直当输出路径、无参缺省 /tmp 并启动小时级全量重放）——**留档不修**（代码面，避免周期尾触发全量重跑；后续批顺手或独立小条目，B68/B69 附带修复先例）。

以上为终检事实，验收与否由用户判定。
