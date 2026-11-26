# 验收报告：无人机链路抗干扰测试平台（演进轮⑬·审计收口·c20 全量终检）
> fn-close 独占产出。核验输出原样粘贴，禁止转述、禁止"概括为通过"。
> 本报告不宣布"验收通过"——终审归用户。
> **2026-11-24 勘正横幅（原文不回改）**：2026-11-24 原始数据复核已修正部分在册有效性口径，详见分析报告 [2026-11-24-466546.md](analyses/2026-11-24-466546.md)、[2026-11-22-d3e943.md](analyses/2026-11-22-d3e943.md) 及 `fn_docs/results/` 快照（`2026-11-24-有效性强度读数.json`、`2026-11-24-识别增强可行性探针.json`、`2026-11-26-离线交叉验证快照.json`）。核心修正：①协议级“55 dB 完全阻断／邻信道 60 dB 全零／PER 1.41%”已撤回（实为 2 轮中 1 轮的单帧 `blocked` 事件，1.41%＝1÷71 含停机后 61 行，且“失效即停”已于 R200/B101 舍弃，改为判据触发后继续扫描）；②真机域“留出 9/10”仅反映同配置重复稳定性，全真机池 40 条留一交叉验证 25/40=62.5%（`partial_band` 0/14）；③溯源校验 89/89 吻合保证“报告与事件一致”，不保证测法有效。引用有效性与分级结论以勘正后口径为准。

## 终检一览
| 终检 | 命令 | 结果 | 证据 |
|---|---|---|---|
| ① 桩+全量测试+镜像 | scripts/fn-check.sh | 三项全过（桩 0/4718 passed/镜像 WARN 级在册族） | §1/§2 |
| ② 接线与实跑 | — | 过（本周期增量面 3 件实跑在档） | §3 |
| ③ 矩阵双向 | scripts/fn-doc-lint.py | 929 错=在册基线 916（c19 归因）+本周期净增 13 条同族（立项 10+实施 3——解析器局限归因，无真漂移） | §4 |
| ④ 非功能对照 | — | 逐条过（本周期零新增非功能——全量族由 4718 绿承载+重点既有抽验） | §5 |
| ⑤ 报告完整性 | — | 无自封结论、末行固定句在 | — |
| ⑥ 目录清点 | — | scratch 无/vendor 无件/参考资料与外部依赖登记齐/环境可复建 | §6 |

## 1 桩检查（全量输出原文）
```
$ bash .../fn-ladder/2.2.3/scripts/fn-check.sh（镜像 WARN 族滤除——__pycache__ 噪声 200 条+同名启发式 201 条，c19 在册口径）
== ① 残留桩 ==
PASS 残留桩 0 处
== ② 全量测试 ==
（全量输出首尾见 §2）
PASS 全量测试
== ③ tests 镜像结构（警告级） ==
== 汇总 ==
全部通过
```

## 2 全量测试（全量输出原文·首尾）
```
platform linux -- Python 3.14.10, pytest-9.1.1, pluggy-1.6.0
rootdir: /mnt/data/Code/autoC/workspace/chuangxin2026/fn_work
configfile: pytest.ini
collected 4718 items
（中间省略——4718 项逐项结果由 pytest 输出承载）
================= 4718 passed, 4 warnings in 356.61s (0:05:56) =================
PASS 全量测试
```
4 warnings 均生态告警沿册（StarletteDeprecationWarning×httpx/PytestUnknownMarkWarning×slow 标记，c19 同款）。基线对账：c19=4717 → c20=**4718（+1=R170 顶部 import 源码契约锁用例）**，零红。

## 3 接线与实跑（本周期增量面；存量由全量+functions.md 承载）
```
$ grep -n write_b210_tx_stream fn_work/src/open_b210_backend/open_b210_backend.py
14:from .write_b210_tx_stream import write_b210_tx_stream
168:    # 规整循环；56MHz 宽带喂速的使能件，详见 write_b210_tx_stream 快速路径注）。
171:    """UHD 发射流适配器：write_b210_tx_stream 的鸭子句柄。
$ cd fn_work && .venv/bin/python scripts/probes/probe_b54_corpus.py /tmp/probe_subset（3 份 symlink 子集）
[1/3] 20261118-185716 → ok/True
[2/3] 20261118-190344 → ok/True
[3/3] 20261118-194909 → ok/True
{
  "reports": 3,
  "counts": {
    "ok/True": 3
  },
  "complete_report_failures": []
}
exit=0
$ python3 -c "...R172 对账断言..."
R172_ALL_MATCH（library_round 逐位==calibrations/relative_gain.json 五差值；repro_round==[0.01,-0.03,0.44,4.73,2.04]；esp 74/180.5/1.97）
```
probe 全量实跑（对抗审查独立复跑在档）：428 份、405 ok/True+23 unverifiable/False、exit 0 零 failure、428 行进度。真机面沿 c19 授权轮五面在档（本周期零真机轮）。

## 4 需求→函数对照表与 lint 分诊
本周期需求域四十 R170–R172（P0 2+P1 1；总台账 169→**172 条**，对账行补记②在册）：

| 需求 | 函数/交付物 | 核验命令 | 结果 |
|---|---|---|---|
| R170 | write_b210_tx_stream（改造：宣称收口，行为签名零变） | pytest tests/open_b210_backend → 133 passed（132+1 锁用例）；grep 源文件无"不得在 import 期硬依赖"句 | 过（fb0284b） |
| R171 [P1] | probe_b54_corpus（改造：逐行进度，stderr 承载） | 3 份子集实跑三行进度+stdout JSON 同构+exit 0；全量 4718 零回归 | 过（bb85af9） |
| R172 | 交付物：实施-复现轮读数-20261118.json（无代码单元） | 机读对账 library 逐位==calibrations+repro 逐位==txt 勘正后口径；txt 勘正行回指 grep 命中 | 过（6f35efa，Ruling 口径在 tracker B95） |

**lint 双点对账**：c19=916（在册基线）→c20=**929，净增 13 条归因**——立项段 10 条（d9ed72b 已归因：矩阵引用不存在 R170–172 ×3=R 集合 `^### R` 解析形态与全库加粗行不匹配（全库 `### R` 标题=0，基线 168 条同因）；矩阵顶层/死代码 ×7=改造承载括注与树外入口既有误切形态）+实施段 3 条（functions 状态词 ×2=B95 两行同族误切；三方漂移 ×1=R172 交付物任务行无函数行形态（DEMO_CHECKLIST 同型先例））。人工双向复核：R170–R172 各有承载且 wired/落档（functions.md B95 两行+tracker B95 节 17 行全勾证据在+git fb0284b/bb85af9/6f35efa/ea6a8f5 四笔对应）——三方一致；每个函数调用链连到顶层（write_b210_tx_stream→B210Backend 既有；probe_b54_corpus 自成 CLI 入口）；functions.md 状态与代码一致（桩 0）；tracker 核对：B95 节五步行齐（R170/R171 各 5+R172 交付物 4）、无 blocked、豁免行唯一 X1 consumed 沿册无越权。

## 5 非功能约束逐条（本周期零新增——grill 变更记录在册"术语/非功能/外部依赖零新增"）
全量族（正负用例/回归锁/sim 零回归等 42 条既有约束）由 **4718 passed 零红**承载。重点抽验：
- 行为级正负用例（R103 族）：R170 B22⑥ 用例正负双形态（篡改降级 None 正路径+纯 Python 分支全覆盖）在 133 内绿；
- 全库零行为变更（R170 声明）：`git show fb0284b -- fn_work/src` diff 纯 docstring/注释行（对抗 AST 比对 True 在档）；R171 单份失败语义零变（对抗结构伪造 mismatch 实跑 MISMATCH_EXIT=1 如实计+新旧 stdout 逐字节 diff 相同）；
- 档案一致性（R133 族）：B95 批间门评审档案同步轴 PASS（四文档+读回证据）。

## 6 目录清点（scratch 逐目录去向 | vendor 逐件六字段+SHA | 数据源登记核对）
```
$ ls -d .scratch fn_work/.scratch fn_docs/vendor
ls: 无法访问 '.scratch': 没有那个文件或目录
ls: 无法访问 'fn_work/.scratch': 没有那个文件或目录
ls: 无法访问 'fn_docs/vendor': 没有那个文件或目录
$ ls fn_work/requirements.txt fn_work/.venv/bin/python
fn_work/requirements.txt
fn_work/.venv/bin/python
```
scratch 零目录（无主暂存零）；vendor 零件（无外部数据引入）；数据源登记=外部依赖节 7 行沿册（c19 核对口径）；参考资料节 10 项沿册（演进⑬ 无新增——grill 变更记录在案）；环境可复建（依赖清单入库+venv 在位）；本周期新增交付物 1 件入库（实施-复现轮读数-20261118.json，6f35efa）。

## 走查环记录（清零出门）
- 第 1 轮（走查子代理，30+ 条命令实跑/零写入/git 干净）：**0 Critical / 1 Important / 2 Minor**——I=F1 校准 CLI 手册未披露**写回 `--model` 指定文件**副作用+在库读数 T=0.0384 复现须专池索引 `dataset/index_b94_cal.json`（缺省整池 T≈0.219 同真实但非在册口径；/tmp 副本实测 md5 变更坐实写回）；M=F2 R166 口径句偏强（缺 50→55 档保留句）/F3 CLI sigmf_path 直给形态域分派例外未交叉引用（run_id 形态 cwd 锚仓库根）。重点三项（"当前 c20"↔acceptance 一致/probe 进度行逐字吻合/R172 JSON 三方一致）实证通过；否证 8 族（环境从零复建首跑 200/考卷锁真算非 skip/R170 锁变异可杀/数字 26-54-183-418-513 逐位对/真机串口帧流实跑等）。
- 修复（手册三处，fn-close 领地直接改+读回）：F1 补写回警示+专池口径；F3 补域分派例外交叉引用+cwd 锚点说明；F2 补 0.27dB 保留句——均带"走查 F* 补 2026-11-20"标记。
- 复走查（scoped 子代理，独立派发）：三修复面逐项实跑全过（F1 两索引读数 0.03845/0.21875 精确复现+在库模型 git 干净未动；F3 cwd 双态 domain=sim+cal_conf 0.9301/no_iq 如实；F2 与 JSON reading_basis 逐数一致）——**Critical/Important 清零**，Minor 2 已随批修复（无留档遗留）。
- 手册修复零代码变更——六道终检结论不受影响（§1-§6 沿上）；本记录随收口 commit 落库。

以上为终检事实，验收与否由用户判定。
