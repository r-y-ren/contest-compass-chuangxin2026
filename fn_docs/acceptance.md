# 验收报告：真机识别修复（域三十三 R140–R145，演进轮⑨周期 c16）
> fn-close 独占产出。核验输出原样粘贴，禁止转述、禁止"概括为通过"。
> 本报告不宣布"验收通过"——终审归用户。

## 终检一览
| 终检 | 命令 | 结果 | 证据 |
|---|---|---|---|
| ① 桩+全量测试+镜像 | scripts/fn-check.sh | 三项全过（exit 0） | §1/§2 |
| ② 接线与实跑 | — | 过 | §3 |
| ③ 矩阵双向 | scripts/fn-doc-lint.py | 758 错误=存量 652 假阳族+域三十三 106 增量归因+人工双向复核过 | §4 |
| ④ 非功能对照 | — | 逐条过 | §5 |
| ⑤ 报告完整性 | — | 无自封结论、末行固定句在 | — |
| ⑥ 目录清点 | — | scratch 无残留/vendor 无件/数据源与参考登记齐/环境可复建 | §6 |

## 1 桩检查（fn-check ①段原文）
```
== ① 残留桩 ==
PASS 残留桩 0 处
```

## 2 全量测试（fn-check ②段原文）
```
================= 4502 passed, 3 warnings in 308.94s (0:05:08) =================
== ③ tests 镜像结构（警告级） ==
== 汇总 ==
全部通过
FN_CHECK_EXIT=0
```
（3 warnings=第三方 fastapi/testclient 与 Starlette 弃用告警×2（依赖族既有）+PytestUnknownMarkWarning×1（held-out 回归锁 slow 标记未注册——文件内注记可接受，不引入共享配置改动）；308s 含 held-out 回归锁实跑 102s（真机 10 条端到端）。）

## 3 接线与实跑（域三十三增量：R140–R145）
- **_from_sigmf** [改造]：全块依块序拼接+摘要 `#blocks[块数/总样本数]`——a 级复核实跑 `#blocks[350/22875991]`（实施-B81 采集日志在案）；`_from_dataset_query` 经其复用继承。
- **_emission_absent** [新增]：块级能量动态双闸（65536 样本/块 max−median<5dB AND 平均功率<1e-6）——B81 批间门 C-1 改写后部署链 30/30 出类、拒识 0（实施-B81 采集日志处置补录段）；自有单测 6 例。
- **build_track_scalars / build_joint_feature** [新增 shared]：z-score 谱段+轨迹×10 联合向量（B82 第三轮）——训练/评测/部署三处同源（view_cv import train 侧 _scoped_profile）；单测 4+6 例（含平移+动态双不变量断言）。
- **_signal_features** [改造]：轨迹段上提，13 键零变（30 输入逐位等价锚，对抗否证在案）。
- **_scoped_profile** [改造]：联合返回（模板维度 nfft//2+3）；门控骨架零变。
- **_predict_one** [改造]：前置拒识+模板路联合向量；非 gated 真复用（调用计数断言锁）。
- **交付物**：R143 删除 33 条（对账四断言）/R144 采集 30 条（可见性 100%、held-out 10）/R145 重训终验（b 级 9/10、c 级 CV 逐位同基线 0.9740807715491259）——三份实施 txt 逐条在档。
- 顶层实跑：B82 b 级 held-out 10 条 predict_style 逐条对照（两审独立复跑逐位同，conf 0.2278–0.4343）。
- **held-out 回归锁**（走查环 F4）：tests/predict_style/test_b82_heldout_regression.py（slow 标记、两层 skip 守卫、三层断言+清单漂移守卫）——全量内实跑 PASSED（皇冠数字 9/10 仓内防线）。

## 4 需求→函数对照表 + lint 归因
| R | 承载 | 核验 | 结果 |
|---|---|---|---|
| R140 | predict_style（_from_sigmf 全块） | 多块用例+a 级复核 | wired 11-06 |
| R141 | predict_style（_emission_absent+拒识） | 单测 6+集成正负用例 | wired 11-06/11-07（判据二次改写 C-1） |
| R142 | train_classifier+predict_style+2 shared | 判别对 3 用例+CV 真基线 | wired 11-06/11-07（z-score 第三轮） |
| R143 | 数据交付物（33 条删除） | 对账四断言+test_b82_leak_guard | 完成 11-06 |
| R144 | 数据/过程交付物（30 条采集） | 可见性 100%+held-out 清单 | 完成 11-06 |
| R145 | 数据/过程交付物（重训终验） | b 级 9/10+c 级双绿 | 完成 11-07 |

**lint 归因（fn-doc-lint 758 ERR）**：c15 在册基线 652（假阳族：概览树/矩阵解析对改造承载与文档交付物行的已知形态+B54 删除函数残留行——c15 报告归因沿用）；本周期增量 106：①68 条=lint 需求解析不识别域三十三 R140–R145 条目+概览树对"（改造承载…）"行名的既有误切（同族先例 B77）；②38 条=B78–B82 各批 fn-step-done 勾行保留"预告:"前缀形态（与既有勾行同款）。人工双向复核：6 R 全有承载（上表）、域三十三 7 函数调用链闭合到 predict_style/train_classifier/view_cv_evaluation 三顶层（§3）、functions.md 三新函数行与代码桩状态一致（道①桩 0+全量绿互证）。lint 工具本体在插件缓存非仓库（R122/R123 在册），不改本体。

## 5 非功能约束逐条（域三十三 3 新行+关联既有）
- **拒识诚实性**：无发射段→no_signal 不冒充——`test_pure_noise_floor_returns_true`/`test_weak_flat_signal_returns_true`（正）+`test_emission_present_b81_realistic_margin_returns_false`（负，B81 形态回归锁）绿。
- **识别验收防泄漏**：`tests/train_classifier/test_b82_leak_guard.py` 三用例（索引 B210=held-out train 20/held∩索引=∅/version 键在）绿。
- **sim 识别零回归**：CV 0.9740807715491259 逐位同 B79 真基线（两审独立复算）；全量 4501 绿；sim 域部署退化限界在 user-guide 18 如实披露。
- 既有族（发射纪律/数字纪律/识别确定性等）：B78–B82 各批批间门已逐批对照（评审三轴规格轴），此处不重复。

## 6 目录清点
- `.scratch/`：不存在（无残留）。
- `fn_docs/vendor/`：不存在（本周期无 vendor 件）。
- 数据源登记：requirements 外部依赖节+参考资料节（域三十三 +2 行：前沿技术 §4.1、实施 txt 族——批间门核对在案）；`fn_work/dataset/`、`fn_work/models/`、`fn_work/runs/` 为 gitignore 运行时域（R126 先例），对账以盘上+实施 txt 承载。
- 环境可复建：`fn_work/.venv` 在位；`fn_work/requirements.txt` 入库。

## 未完成项
无（R140–R145 全部 wired/完成；遗留登记项：sim 域分离部署候选、pb fraction 1.0 承压观察——均为 user-guide 18 在册限界非未完成）。

## 走查环记录（c16）
- 第一轮（对抗走查子代理）：4 严重/4 次要——索引口径 168→198 实为 198、B组5 旧"1/3"宣称矛盾、"sim 域以规则路为准"宣示无承载且规则路 bln 误判 pulse、皇冠数字无仓内防线+AI 页训练覆写无警示、重建索引前置句缺、验收指针陈旧、111 空壳未披露、6.96dB 精度——**held-out 9/10 经走查独立复算逐位同（否证虚报）**。
- 修复环：手册 7 处+覆写警示+held-out 回归锁（fn-implement 子代理落仓实跑 102s PASSED）。
- 复走查（scoped）：8/8 修复面成立（含 2 项独立数字复算逐位吻合）+2 项一行级残留（功能演示手册 372 行旧宣称无标注、user-guide item 18 同文件矛盾）——当场勘正清零。
- 清零出门：因修复动过代码/手册→六道全部重跑（fn-check 4502 全绿）+本报告重写（旧版作废 git 留痕）。

## 周期批注
B78–B82 五批全批间门双审清零；批间门累计处置：评审 1C+8I+11M、对抗 1C+13I+18M 全修复/登记（各批 Ruling/勘误行在 batches+tracker 在案）。检测结论"真机干扰识别准确率偏低（3 中 1）"经三层机制实证（1/3 实为 0/3 假命中）→ 五批修复 → held-out 9/10 真识别闭环。

以上为终检事实，验收与否由用户判定。
