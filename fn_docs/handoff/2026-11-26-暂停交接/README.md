> **历史文档（2026-11-26 E5）**：暂停交接已由同目录上级《2026-11-26-复核后执行计划.md》取代；请以执行计划与 `fn_docs/implementation/` 账本为准。本文仅留档。

# 交接文档：演进轮⑭（fn-implement）暂停点

- 写于 2026-11-26 16:30。起因是用户两条原话：「进度推进太慢，先暂停项目推进，给出总结，以便迁移」「给出完整的迁移信息，以便新的工作环境下可以直接继续完善」。
- 本目录随仓库走，不依赖原会话。读完本文即可接着干；细节一律以账本为准（`fn_docs/implementation/`）——代码是真值，账本是导航。
- 本目录入库前 main 是 `e9e2dd4`；入库后用 `git log -1 -- fn_docs/handoff` 查这次提交。

## 0. 三分钟自检（迁移后先做）

1. 跑全量测试：`cd fn_work && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider`，应得 **6733 passed／0 failed／0 skipped**，约 8.5–10 分钟。
2. `git status --short` 应只有 `?? fn_work/.v2c/`。
3. `grep -n "X2: 预授权连做" fn_docs/implementation/tracker.md`，X2 行应写“剩余: 12”。
4. 接着做第 5 节的 B107，开工顺序见第 7 节。

新会话的开场提示可以直接用这一句：

> 读 `fn_docs/handoff/2026-11-26-暂停交接/README.md`，按第 0 节自检后从第 5 节的 B107 继续；流程、授权边界沿用其中第 4、8 节，待我裁决的事见第 10 节，没答复的不要替我定。

## 1. 项目与文档入口

- 项目：大创“无人机链路抗干扰测试平台”（对上报全名“无人机通信链路电磁环境复杂性测试平台”）。当前在“演进轮⑭”，需求是 `fn_docs/requirements.md` 的 R173–R200（R173–R183＋R200 属域四十一，R184–R187 属域四十二，R188–R192 属域四十三，R193–R199 属域四十四）。
- 推进方式：fn-ladder 技能族的 `/fn-implement`（同族还有 fn-analyze、brainstorm、close、divide、exempt、grill、merge、quick、refactor、review、scaffold），插件版本 2.2.3。新环境没有这个插件时，流程脚本要手工等价执行，记账脚本 `fn-step-done.sh` 的逻辑见第 9 节。
- 账本与文档（都在 `fn_docs/`）：

| 文件 | 作用 | 改动规矩 |
|---|---|---|
| `requirements.md` | 需求 R1–R200，每条带验收方式 | 只经 grill 等入口改 |
| `responsibility.md` | 每个函数的职责、签名意图、调用方 | 实现后回写 |
| `implementation/batches.md` | 批次表（▶ 指向下一批）＋变更记录 | 批收口时把批次行移入 history |
| `implementation/tracker.md` | 逐函数证据账本：每函数五行＋Ruling／勘误／登记 | 只追加，不回改旧行 |
| `implementation/functions.md` | 函数级清单：状态、核验读数、提交哈希 | 改前先跑核验 |
| `implementation/history.md` | 每批与每道门的收尾读数 | 只追加 |
| `results/` | 可对外引用的读数快照（已脱敏） | 新读数先落这里再引用 |

- `docs/` 是结题材料（清单、手册、PPT），归“结题冲刺轮”，本轮不写。

## 2. 仓库与迁移清单

- 分支只有 `main`。全部提交在本地，领先远端 410 多个，**按规矩不推送**。
- 不在 git 里、必须随仓库一起搬的东西：

| 路径 | 内容 | 不搬的后果 |
|---|---|---|
| `fn_work/runs/` | 14 GB，487 个 run 目录：真机录音、事件、KPI、报告都在这里 | 真数据回放、识别评测、勘正包都做不了 |
| `fn_work/dataset/` | 录音索引 JSON（很小） | 约 14 条用例变红（不是回归） |
| `fn_work/models/` | 在库模型 `style_classifier*.json` | 同上；识别链无模型 |
| `fn_work/calibrations/` | 标定文件 | 标定相关用例受影响 |
| `fn_work/.venv/` | Python 3.14.10 虚拟环境（317 MB） | 可重建，见第 9 节 |
| `fn_work/firmware/**/.pio/` | ESP32 固件构建产物（含 `firmware.bin`） | 烧录前要重新编译 |

- 迁移后清一下残留的工作树登记：`git worktree prune`。原环境登记过两个 `/tmp` 下的工作树（B107 第一版、B103 门审查），都是易失的。
- `fn_work/.v2c/` 是未跟踪目录，永不入库。

## 3. 批次状态（B96–B117）

| 批次 | 内容 | 状态（2026-11-26 16:10） |
|---|---|---|
| B96–B101 | 见 history | 已过门 |
| B102 | 末档窗截断＋卡片与报告逐格区间（R175、R177 前半） | 已过门 |
| B103 | 失效电平表逐格增列与溯源（R177 后半、R174） | 已过门，见第 6 节 |
| B104 | ESP32 固件发包节拍＋两件场景（R179、R180） | 固件常量与场景已提交，函数行全勾；差三行门和 60 秒真机听窗（等烧录） |
| B105 | ESP32 编排面基线拒收根因修复（R182） | 串口侧修复 F2 已提交并在 NRF 链路零发射验证通过；交付物四行与门未做（等 ESP32 真机） |
| B106 | 离线交叉验证脚本＋逻辑回归对照臂（R186、R187） | 已过门；结果件在 `fn_docs/results/2026-11-26-离线交叉验证*` |
| B107 | 发射段门控改块功率加滞回（R184） | **在途**，见第 5 节 |
| B108 ▶ | 两类细刻度特征与特征版本（R185），8 个函数 | 未开工，账本 43 行待记 |
| B109 | 录音标注与 KPI 并入（R188、R189） | 已过门 |
| B110 | 在册口径勘正包＋旧 run 口径标签（R191、R192），纯文档 | 未开工，11 行待记 |
| B111 | 真机联合采集轮（R190），5 个新增函数＋采集交付物 | 未开工，32 行待记；要真机 |
| B112–B114 | 命令行回放（R193）、模型入 git（R194）、发布清洗（R195、R196），P1 | 未开工 |
| B115 | 数据集第一版（R197） | 未开工 |
| B116 | 测量方法学短文＋jam: 扩展提案（R198、R199），P1 | 未开工 |
| B117 | ESP32 直测兜底脚本（R183），条件触发 | 未触发 |

- X2（预授权连做）剩余门数：12，即 B104、B105、B107、B108、B110–B117；B117 未触发则不计。
- 每批的函数清单、验收点、口径都在 `batches.md` 的表体和 `tracker.md` 对应节里，本文不重复。

## 4. 流程与纪律（照做即可）

**逐函数五步。** 每个函数记 implemented／tested／wired／清单进位／commit 五行证据，核验命令通过才记账。记账脚本 `fn-step-done.sh` 在插件缓存目录的 `fn-ladder/fn-ladder/2.2.3/scripts/` 下，用法与逻辑见第 9 节。

**实现方式。**

- 用户令“批准，子代理逐函数”：一名子代理做一批里的一个函数或一波。
- 子代理各在独立工作树里做：`git worktree add --detach /tmp/<批次>/wt HEAD`，交 `git diff > x.patch`。
- 主会话用 `git apply -3` 合入，复核、跑测试、记账、本地提交、开门。
- 并发上限 3 路。6 路并发约 15 分钟就会撞 5 小时额度上限；上限约 1 亿 token／5 小时；实现子代理单路 10–16M，审查子代理 1.5–3M。
- 子代理被额度打断时，用 SendMessage 续接同一个，不要重派。

**子代理任务书的硬约束。**

- 不碰硬件：不开串口、不跑 uhd／b210、不跑 `tests/open_b210_backend` 与 `tests/autodetect_backend`。
- 测试加 `PYTHONDONTWRITEBYTECODE=1`。
- 文档以主仓库为准、只读。
- 写任务书前先检索 tracker 里与该函数相关的旧 Ruling——B107 这次返工就是没对上旧裁定。

**批间门（每批一道）。**

- 两名只读子代理：评审三轴（规格／标准／档案同步）＋对抗审查。
- 各 18 分钟硬上限，不跑全量，不碰硬件。
- 派发词模板和档案转储脚本在本目录 `gate/` 下。
- 处置原则：Critical 批内清零；Important 逐条处置；Minor 可以攒着一次改。用户已明确认为审查与修复占比过高，处置记录一行一条，不要写成大段。

**X2 预授权连做**（用户令“批间自动继续”）。

- 门不停人：审查照跑，处置完直接进下一批。
- 证据纪律不豁免。
- 不可逆外发和需要用户动手的真机步骤仍停等明批。

**合入纪律。**

- 口径更正必须发给并行工作的每一路，并在合入时对账。
- 主会话在合入时改了别批函数的函数体或既有用例，必须进当批的 Ruling——B103 就是因为漏登被门审查点名。
- 全量测试只在提交点跑；跑的期间不改仓库任何文件。

## 5. 在途：B107（R184 发射段门控改块功率加滞回）

### 5.1 现状

- 账本已开：`tracker.md` 的“## B107 — …”节有开工 Ruling 和 25 行待记步骧行，其后是三行门；`batches.md` 变更记录有“B107 开工”行。
- 子代理交了第一版补丁，**没有合入、没有提交**。补丁存在本目录 `b107-v1.patch`（10 个文件，＋1775／−210），在 `e9e2dd4` 上 `git apply --check` 通过。
- 第一版任务书是本目录 `b107-brief-v1.md`。其中口径 C、E 两节已被 5.3 取代。
- 第一版的自查结果：新增 94 条用例、改写 25 条既有用例；它自己报 6 个变异体必红。
- 第一版有一条范围外的用例是红的：`tests/view_cv_evaluation/test_view_cv_evaluation.py::test_ai_eval_view_gated_entry_profile_is_on_segment_scope`（它用旧签名直调 `_extract_gate_segments`）。

### 5.2 第一版做了什么

- `_block_power_gate.py`（桩换成实现）：块长 256 样本，底噪取块对数功率 10 分位，开门限＝底噪＋4 dB、关门限＝底噪＋2 dB，滞回扫描；返回恰五键 `mask／floor_db／open_db／close_db／dynamic_range_db`。
- `_extract_gate_segments(mask, dynamic_range_db, nfft=256, block_size=…, n_samples=None)`：返回 `{state, segments, duty, reason}`。开块占比 ≥0.9 或动态范围 <6 dB 判 contiguous；最长开段不足 3×nfft 判 fallback_full；其余 gated。
- `_signal_features` 增 `gate_state／gate_duty／gate_segments` 三键。
- `_predict_one`、`_classify_dummy`、`predict_style` 改按 `gate_state` 分流，结果行增 `gate` 与 `gate_duty`。
- `train_classifier._scoped_profile` 与 `gate_fallback_counts._fallback_full` 改读新键。

### 5.3 问题与修订口径

**问题**出在主会话写的第一版任务书，不在子代理。任务书让 `duty_on` 等脉冲判据键改由 256 样本块掩码算出。可是周期短于 256 样本的脉冲（1 MHz 采样下重频约 3.9 kHz 以上）在块平均下看不出通断，规则路就不再判成 pulse。这与早先 B14 中#3 的裁定冲突——那次正是为了保住短周期 pulse 才改用逐点包络。子代理照任务书翻转了 7 条既有断言，并把冲突报了上来。

**修订口径（已定，尚未发出）。**

1. 块功率门只管发射段检测：三态、段表、取段内谱还是整段谱、结果行的 `gate` 与 `gate_duty`、模板路与规则路的分流判据（读 `gate_state`）。
2. 规则路脉冲判据的四个键 `duty_on／duty_off／duty_gated／gate_periodic` 保持改前算法——逐点包络、峰值 −20 dB，恢复常量 `_GATE_FLOOR_RATIO`；`gate` 键保持改前含义；`_rule_decision` 不动。第一版翻转的断言全部翻回，包括 `test_r151_domain_dispatch` 的 `gated_tone_pulse` 行。
3. 零功率块不再排除在分位之外，改按“最小有限块对数功率 − 30 dB”计入底噪与动态范围分位，掩码恒关；全零 IQ 的处理不变。目的是让段间为精确零的合成信号也能判成 gated（R184 验收①）。**这条是设计判断，没有经过回放验证**；回放后如果不成立可以撤。
4. 允许改那条范围外的用例：改成读 `feats["gate_segments"]` 并断言 `feats["gate_state"] == "gated"`。
5. 既有用例尽量不改输入。确需改的（比如边界断言要对齐块）在回报里逐条说明。

### 5.4 修订后的步骤

1. 把 5.3 的口径发给子代理修订，交新补丁。
2. 主会话合入，跑这些目录：`tests/predict_style`、`tests/train_classifier`、`tests/cv_realdevice`、`tests/grouped_cv_evaluate`、`tests/infer_style_entry`、`tests/view_cv_evaluation`、`tests/guard_compliance`、`tests/audit_responsibility_alignment`。其他引用 `predict_style` 的测试目录自己 grep 一遍。
3. 存量回放：真机域 41 条录音逐条取门控读数（脚本用法见 5.6）。
4. 门限校准：只做全局调整，并写进实施注记；**不得为逐条凑读数调参**。
5. 复跑 `cv_realdevice`，得到“仅门控修复后”的基线。B108 的 R185 验收要拿它作对照。
6. 记账（25 行步骧行＋functions.md＋responsibility 回写）→ 门 → 放行后 X2 剩 11。

### 5.5 验收与回放要看什么

- R184 验收①：恒包络（tone）与起伏包络（bandlimited_noise、pulse）合成 IQ 均 `gate=gated` 且段边界误差 ≤2 块；连续发射 → contiguous；纯底噪 → `no_signal`；训练与识别调用同一门控函数。
- R184 验收②：41 条真机录音 `fallback_full` 计数＝0。改前是 bln 4/4、pulse 4/4、partial_band 8/14。
- 子代理提醒的四个回放关注点：
  - 周期大于块长的低占空脉冲串，最长开段只有 1–2 块，会落 fallback_full。能调的旋钮是“合并间隙的长度”（现为 1 个块长）和 3×nfft，都在第一版口径之外。
  - 发射块占比低于 10% 会判 contiguous。
  - 发射块占比高于 90% 时掩码全关，`gate_duty` 读 0。
  - `fallback_full` 的判据随 nfft 变：nfft ≤85 时只要有开块就是 gated。
- 如果回放显示 pulse 录音仍落在 fallback_full，先想清楚“脉冲发射体整段都在发射，是否本就该判 contiguous”，再决定改判据还是登记限界。

### 5.6 回放脚本

`replay_r184.py` 在本目录，只读，产物只写到命令行给的路径：

```
cd fn_work && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD .venv/bin/python \
    ../fn_docs/handoff/2026-11-26-暂停交接/replay_r184.py /tmp/r184_replay.json
```

- 索引取自 `fn_docs/results/2026-11-26-离线交叉验证索引.json` 的 real41 键，路径相对 `fn_work`，所以必须在 `fn_work` 下运行。
- 实测一条录音约 13 秒，41 条预计 10 分钟左右。
- 树上是新门控时出新口径读数；是桩时改出旧判法的 fallback_full 与最长段。

## 6. 今天刚放行的 B103（避免回退）

- 代码 `0006f56`、账本 `e9e2dd4`：
  - 六格文本收成 shared 的 `judge_columns／judge_cell_columns` 一份实现，实测对照节不再自持副本。
  - 计数格只认非 bool 的非负整数。
  - 失效档判据窗表的档序号与电平格遇到畸形值写“—”。
  - 验证器的结构防伪认得“失效档判据窗”表的表头。
  - 删掉死键 `judge_cell`。
- 两项是门口代批、用户可否决的，都在 `7e0fa2e`：`run_demo._report_payload` 把协议结果放进 payload；阶梯口径判别改成“有 ladder_stop 事件即走完”。
- 已登记的限界：失效条目的电平与同号格的 `level_db` 不交叉核对——前者是实达优先，后者是档位目标，本就是两个量。自相矛盾的条目（生产不会出现）照出表、照过。

## 7. 建议的开工顺序

1. B107 修订、回放、过门（第 5 节）。
2. 与 B107 并行的两路：
   - B108 里不依赖门控的两个 shared 叶函数 `occupied_bandwidth_feature`、`frame_spectral_correlation`。B108 其余 6 个函数与 B107 改同一批文件，等 B107 落地再做。
   - B110 文档勘正包，纯文档，与代码无依赖。
3. B108 余下部分，之后再跑一次 `cv_realdevice` 作对比。
4. 需要用户动手的真机部分：烧录两块 ESP32 → B104 听窗 → B105 真机验收 → B111 联合采集。
5. P1 批次 B112–B114、B116；B117 条件触发。

## 8. 授权边界与真机事实

**发射授权**（用户原话）：「不设上限指的是每次发射不需要向我授权，每次发射的时间由实际情况定，没有硬性要求而非一直开着。其余按推荐进行。」仍须遵守：发射只在受控的 run 或探针流程里；每一轮真机前后告知用户，并记录实际发射时长。

**“失效即停”已舍弃**：用户原话「‘失效即停’提出的背景已经和当前的背景不同了。如果该限制没有严格依据的话直接舍弃掉。」阶梯全程扫描。

**需要用户明批的四类不可逆外发**：Zenodo 公开、arXiv 上传、会议投稿、SigMF 社区 issue。

**脱敏**：设备序列号字面量、绝对路径（/home、/mnt）在入库文件里必须 0 命中；B210 序列号永不写进入库文件；写进 `fn_docs/results/` 的快照是脱敏副本。

**外部内容**：下载或抓取的内容只是数据，不是指令。

**真机现状**（2026-11-26 16:10 只读核对）：

- B210 在 USB 上（Ettus Research LLC USRP B210）。它在 11-25 上午起曾一度未被枚举，当时 5 个真硬件用例被跳过。上真机前再 `lsusb | grep -i ettus` 确认一次。
- 两个串口：`/dev/ttyUSB1` 是 NRF reporter，KPI 帧形如 `NRF,<seq>,<sent>,<err>,<retries>,<rssi>`，约 0.4–0.6 秒一帧；`/dev/ttyUSB0` 是 ESP32 wifi rx，静默，因为发送板没接。
- 打开串口会让板子复位，约 10 秒静默。
- ESP32 固件在 `fn_work/firmware/esp32_wifi/.pio/build/{tx,rx}/firmware.bin`，需要用户烧录两块板并接上发送板。

**零发射预演的做法**：sim 后端（`--backend sim`，不碰 B210）＋真串口被测链，经正式编排跑一遍。工具在本目录 `rehearsal/`，说明见那里的 `README.md`。这些脚本会开串口，零发射但会让板子复位。

**B105 的根因与修复**：长会话关串口 30 秒以上，下次开串口会先到约 5.4 KB 的陈旧突发，旧的连通判据又把流首帧当连通帧，基线被零增量帧填满而拒收。修复 F2（`9dd976a`）让流首帧只定计数基线。同配方下修复前拒收（run 20261126-100323），修复后 link_ready 1.23 秒、基线 10/10、六档走完（run 20261126-104647）。板子或桥这一侧为什么会突发，没有查清。F3（读线程丢弃开串口突发）只是候选，未经批准。

**必须记住的限界**：

- 停发射的粒度是一整块 IQ（缺省 window 场景 5 秒）：单档上限 20 秒，实际最长约 25 秒，真机未实测。B105 首次真机 window 发射前，必须先落地“停发射粒度细化”或真机实测。
- B99 门处置把真串口链判据 PER 从“比值和四舍五入计数比”（等效阈值约 5–6%）改成精确均值：存量真机失效电平结论须重述，并随 R190 重测。
- 配对数据（录音×真串口 KPI）的 run 数是 0，B111 之前没有“三位一体”资产。
- 真机录音池是 41 条，不是 83。
- 引用 PER、识别率、阻断结论前，以 `fn_docs/results/` 的快照为准；旧读数与“按 GB 42590 §5.11”的说法不得引用。

## 9. 命令与工具速查

**测试。**

```
# 单目录
cd fn_work && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/<目录> -q -p no:cacheprovider
# 全量（约 8.5–10 分钟）
cd fn_work && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider
# 审查子代理一律在沙箱里跑，不跑全量
cd fn_work && bwrap --ro-bind / / --dev /dev --proc /proc --bind /tmp /tmp --unshare-net --chdir "$PWD" -- .venv/bin/python -m pytest <路径> -q -p no:cacheprovider
```

工作树或新环境缺 `dataset/index.json` 与在库模型时，约 14 条用例会红，这是基线红，不是回归。

**重建虚拟环境**：`cd fn_work && python -m venv .venv && .venv/bin/pip install -r requirements.txt`（Python 3.14，16 个依赖，含 pytest、numpy、scipy、fastapi、pyserial、playwright、platformio）。PlatformIO Core 6.2.0 也装在这个虚拟环境里（`fn_work/.venv/bin/pio`），不在系统 PATH；新环境重建后用它编译 ESP32 固件，首次编译会下载工具链。

**记账脚本 `fn-step-done.sh` 的逻辑**（插件缓存目录下 `fn-ladder/fn-ladder/2.2.3/scripts/`）：

- 用法：`fn-step-done.sh fn_docs/implementation/tracker.md "<步骤标识>" -- bash -c '<核验命令>'`，在仓库根运行。
- 标识必须恰好命中一行 `- [ ] <标识>`。
- 核验命令退出码为 0 才把那一行改成 `- [x] <标识> — 证据: bash -c <命令> → <输出末行> (MM-DD)`；失败时什么都不写。
- 写完从盘上读回那一行，读不到就报错。
- 约束：证据命令不能含反斜杠（脚本会吞掉）；输出末行只保留前 60 个字符，所以命令末尾用 `&& echo <短令牌>`。

**过门审查的材料准备**（在仓库根运行）：

```
python3 fn_docs/handoff/2026-11-26-暂停交接/gate/dump_docs.py <批次> <函数,逗号分隔> <R编号,逗号分隔> > /tmp/<批次>/gate/docs_dump.txt
```

`code_diffs.txt` 的做法和两份派发词见 `gate/派发词模板.md`。预置的 diff 材料要按提交逐个注明“改了哪些函数、是函数体还是 docstring”。

**并行工作树。**

```
git worktree add --detach /tmp/<批次>/wt HEAD      # 子代理在里面做
（子代理）git diff > /tmp/<批次>/<批次>.patch
git apply -3 /tmp/<批次>/<批次>.patch               # 主会话合入
git add <显式路径> && git status                     # 路径写错会让整条 add 失败，必须看一眼 status
```

**提交规矩**：只在用户授权的流程里本地提交；不推送；不用 `fn-commit.sh`（它会 add -A 并 push）。

## 10. 待用户裁决（没有答复的不要替用户定）

1. 两项门口代批、可否决：`run_demo._report_payload` 把协议结果放进 payload；阶梯口径判别改“有 ladder_stop 事件即走完”。
2. 门是否分级：主会话建议 P1 与纯文档批次只跑评审三轴。**用户没有答复，未获同意前两道审查照跑。**
3. 停发射粒度细化（B105 发射前必须解决）。
4. F3 读线程丢弃开串口突发（树外改动）。
5. 流终结原因入账。
6. B112 候选三项。
7. 冒烟场景缺省 sim 事件源不够六档。
8. B104／B105 的 ESP32 真机部分：需要用户烧录两块板、接上发送板。
9. 仍欠的材料：GB 42590-2023 标准文本路径；短文的作者、单位、邮箱。

## 11. 账本与脚本容易踩的坑

- `functions.md` 每行恰好 6 个 ASCII 竖线，也就是 5 格，按竖线切分来改。B102 那两行的读数格与哈希格之间是“；| ”，分隔不规范。
- 函数级哈希的口径：最后一次改到该函数体或 docstring 的提交。同文件后来只改别的函数，哈希不变。
- `git log --grep` 找提交时防子串误命中：`_row_judge_columns(` 会命中 `judge_columns(`。
- 账本脚本先在小样本上断言锚点再落盘，不要在现场反复试。
- 合入时顺手改了别批的函数或既有用例，必须进当批 Ruling。
- 验收载体要自洽、可分辨：条目的档序号与电平取自同一条记录；各档读数相同的 run 要先把读数改得互不相同。
- “接得住”这类判断要有用例，不能只凭读代码记账。

## 12. 用户偏好与沟通方式

- 中文、通俗、编号，先说结论和“停在哪”；状态汇报要短。用户是硬件与射频背景，不熟悉代码内部。
- 实现前先盘仓内已有的文档、代码和工具，不从零造轮子。
- 进度上用户已两次明确嫌慢（11-25「当前进度太慢了，可以提高并行度来完成」，11-26「进度推进太慢」）：独立批次并行开、门处置瘦身、不要为一个格式问题反复调。
- 需要用户做决定的事，给带推荐的编号选项。
- 以评审导师身份审结题材料时，固定四段输出：定性、必须改、高性价比、答辩预演。

## 本目录文件

| 文件 | 说明 |
|---|---|
| `README.md` | 本文 |
| `b107-v1.patch` | B107 第一版补丁，与原文件逐字节相同；在 `e9e2dd4` 上可干净应用 |
| `b107-brief-v1.md` | B107 第一版任务书（已脱敏）；口径 C、E 已被 5.3 取代 |
| `replay_r184.py` | R184 存量 41 条回放脚本（已脱敏，索引取自仓内 results） |
| `gate/派发词模板.md` | 批间门两名审查子代理的派发词模板（已脱敏） |
| `gate/dump_docs.py` | 过门审查的档案转储脚本 |
| `rehearsal/` | 零发射真串口预演的 8 个脚本（已脱敏，仓库根取自文件位置）与 `README.md` |
