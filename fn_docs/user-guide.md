# 使用手册：无人机链路抗干扰测试平台·全能力网页操控台（演进周期版）
> fn-close 独占产出。示例命令经"用户走查环"逐条实跑；测后清理临时物。
> 本手册聚焦演进周期交付的**七页全能力操控台**与**演进轮⑭（R173–R200，c21 收口）**测法修正、真机闭环、离线评测及数据集/发布校验入口；命令行用法与场景文件写法详见同目录 README.md（fn-grill 维护的用户手册）与英文发布说明 README.en.md。
> 缺陷闭合轮③（R88/R89）与测法修正轮⑭（R173–R200）增量已并入正文：录音/监测窗与发射窗对齐、EMC 三流程结果自动进报告节、window 贯穿发射、可判帧下限 `n_judged ≥ 8`、判据触发后继续扫描、block-power `v2` 识别与本地配对数据集工具链均已就位。

## 环境配置

虚拟环境已随仓库带好（`fn_work/.venv`，不入 git）。换机器或删掉后按此复建（依赖清单 `fn_work/requirements.txt` 已入库）：

```bash
cd fn_work
python3 -m venv --system-site-packages .venv    # 必须带此参：继承系统 UHD/GNU Radio 绑定
.venv/bin/pip install -r requirements.txt       # 16 条依赖（其中 5 条 numpy/scipy/matplotlib/markdown/pytest 由系统/用户 site 提供，装时多为 already satisfied）
.venv/bin/playwright install chromium           # 仅浏览器自动化测试用（Chromium 1.63.0，下载约 114MB，解压后约 660MB 含 headless_shell，装进 ~/.cache；本机已预装）
```

验证与测试口径：
- 依赖检查：`.venv/bin/python -c "import markdown, playwright, fastapi"` 应无输出（即成功）；固件构建另需 `.venv/bin/pio`（PlatformIO，已装）；短文排版需系统 `pdflatex`。
- 自动化测试：`.venv/bin/pytest -m "not slow and not e2e" -q`（快速离线回归，`7005` 项）；`.venv/bin/pytest -q` 跑全量回归（共 `7058` 项：`7005` 离线 + `51` 条带 `e2e` marker 用例［其中 15 文件 / `40` 条驱动 Chromium 无头浏览器、3 文件 / `11` 条为纯 Python 端到端链路］+ `2` 条 `slow` 回归锁；2026-11-27 修复 `test_power_step_rhythm_fidelity_within_1p2x_dwell` 短 dwell 脆测后实测全绿）。

工程工具口径：fn-ladder 检查脚本（`fn-doc-lint.py`/`fn-check.sh`）**必须在仓库根目录执行**——在 `fn_work/` 等子目录跑 `fn-doc-lint.py` 会得到错误口径（`5` 错——脚本按相对路径找 `fn_docs/` 落空）；根目录执行时脚本会遍历 `fn_work/runs/`（约 `16 GB`）与 `fn_work/dataset/`（约 `3.5 GB`），耗时通常 5 分钟以上且因历史解析口径差异返回 `exit 1`（`877 错误, 194 警告`，详述见已知限制 21）；lint 汇总行的错误数是钉死判据、警告数与 git 环境耦合（干净导出目录约 40 警告 vs 仓内 `194` 警告），断言只看逐项归因而非警告数。

## 快速开始

一条命令起操控台，浏览器打开就是七页全能力界面（断网也可用——全部页面资源已本地化）；也可直接用 `python -m src.run_demo` 从命令行执行测评或离线回放：

```bash
cd fn_work
# ① 网页操控台（Ctrl+C 关服务；dry_run: True 可仅验装配不监听）
.venv/bin/python -c "from src.serve_console.serve_console import serve_console; serve_console({'scenario_dir': 'scenarios', 'report_root': 'runs', 'port': 8000, 'dry_run': False})"
# ② CLI 一键演示（sim 中段触发失效 → exit 1 属预期）
.venv/bin/python -m src.run_demo --demo --no-ledger
# ③ 离线 SigMF 样本回放（不依赖 SDR 硬件，exit 0）
.venv/bin/python -m src.run_demo tests/fixtures/sample_replay/sample_replay.yaml --backend replay --no-ledger
```

浏览器访问 `http://localhost:8000/pages/index`（Ctrl+C 关服务）。Ctrl+C 后立即同端口重启若提示 `TIME_WAIT`（进程刚退出、端口尚未完全释放——R119 细分后仅**真 TIME_WAIT 残留**归此类，绑而未听的半开 socket 一律按"已被占用"提示换 `port` 不劝等），等待释放或换 `port` 即可（本机实测残留最长约 1 分钟释放）；活动监听仍报"端口已被占用"（R114/R119）。顶部导航七页：**总览 / 运行 / 报告 / 数据 / AI / 仪表 / 台账**。往 `scenarios/` 手工放场景文件（写法见 README.md）后需**重启服务**（或进入运行页通过场景编辑器执行任意一次保存/删除触发 `/api/scenarios` 重拉），运行页卡片才会出现（单靠刷新浏览器页面不会重新扫描磁盘；页内场景编辑器保存/删除的场景通过 `scenarios-updated` 事件即时可见）。

## 使用方法

### 运行页——发起测试与实时曲线
1. 场景卡片区点「启动运行」：真实执行一次测评（结果落 `runs/`、报告自动生成），页面每秒轮询、跑完状态区显示结果与报告路径。
2. **场景编辑器**：页面上直接新建/编辑/删除场景——**表单模式仅用于新建**；从「目标场景」下拉选中即自动载入原文并切到 YAML 模式（编辑既有场景一律走 YAML 保存；目标未载入原文时表单保存被前端阻止，服务端另有丢频段/丢键 400 明细兜底，确需丢键须显式 `allow_drop=true`）。写错（缺安全声明/超功率等）校验错误逐条上屏。**保存/删除成功后运行页卡片自动刷新**（去抖 150ms 重拉、无需重启服务，WS 连接与实时曲线不受影响）——仅向 `scenarios/` 目录手工放文件才需重启服务（或在页内做任意一次编辑器保存/删除——也会顺带重拉实时列表把它带出来）。
3. **实时三路曲线**：运行期间 KPI 折线、频谱瀑布、事件时间线三图同屏滚动（发射窗内采到注入信号本体——模拟模式录音含样式调制内容；发射窗外回放低功率底噪块——两类来源以功率量级内容级可辨：信号区环回块中位约 0dB（样本域）vs 窗尾噪声约 -140dB（样本域；与 dBm 口径的换算取决于采集增益标定，两域分隔约 140dB 即"内容级可辨"的实测依据））。
4. **急停按钮**：第一动作先停发射再终止编排，页面反馈如实显示（发射已停/无后端在途/失败原因）。

### 报告页——站内读报告与跨轮对比
1. 运行列表（时间/场景/样式/后端/状态/失效电平）→ 点行钻取整份报告：正文渲染、三张曲线图、原始数据下载、**溯源校验徽标**（**生成期校验快照**——徽标为该轮报告生成时的结论，打开页面不重算）。校验发生在报告生成后：**失效电平对比节整节从 events 重新生成逐字比对**（改中位数/最小值/最大值/条数/最薄弱结论、换行、删节、复制节都会被点名到行）；其余数字（含 EMC 读数）回查数据文件原文。**手改已有报告后想复算**：徽标旁点「**重新校验**」按钮即时复算上屏（R125——只读不写，刷新页面回到生成期快照）；或批量脚本 `cd fn_work && .venv/bin/python scripts/probes/probe_b54_corpus.py`（逐份复算存量报告并给 passed/mismatches；R171 起每算完一份即时打印进度行 `[n/总数] run → status/passed`——进度行走 stderr 终端直接可见，结尾的汇总 JSON 仍走 stdout、可安全接管道）。已知限界见已知限制 16。EMC 场景的报告自动含对应摸底节——传导（读数/裕量表+合规判定）、辐射（谱表+洁净度+补偿注记）、扫频（点表），标题随流程对号（R89）。
2. 勾选多轮运行「对比」：多样式失效电平对比表+最薄弱样式/频点结论；样本不足自动降级单样式并标注。

### 数据页——录音库与一键回放
1. 点「重建索引」扫描 `runs/` 下的带标注录音（SigMF 真值对），**只列出可回放录音**（`.sigmf-meta`+`.sigmf-data` 成对且数据非空、文件真实可读），卡片显示样式/功率/时长/来源运行，可按样式/日期过滤；页脚如实给「另有 N 条无录音记录未列出」；R88 之前无发射段的旧录音卡片带「旧口径（无发射段）」标注（仍可回放）。
2. 卡片点「回放此条」：用当时的真实录音重跑一遍（backend=replay），全程走真实管线、红线声明不全的录音会被拒绝。模拟模式新录音（R88 起）含发射窗内的注入信号本体——不同样式的录音谱形可辨，攒样训练/识别演示的数据面与真机口径一致。

### AI 页——训练/评测/识别
1. 训练：选远程显卡机或本机、可勾 dry_run 试跑；进度轮询、模型列表在页；样本不足会如实报「拒训」（报错原文如"样本不足拒训：查询匹配 0 条"）。**训练产物统一落仓库根锚定的 `fn_work/models/`（cwd 无关）**——列表/评测/识别/报告五处同源读取该目录；run 自带 `run_dir/models` 的旧模型仍被识别与报告优先使用（全局目录兜底）。
2. 评测：分组交叉验证（防泄漏口径），混淆矩阵与 Macro-F1 表格化呈现，数据划分有夸大嫌疑时如实警告。**评测口径默认"对齐模板路"**（分类判据与当场识别部署**同一实现**（spectral_template_match）且特征提取同切发射段谱——结果页标注"评测口径：aligned_template（评测的=部署的）"）；此操作经 API 检索条件 `"protocol": "intrinsic_dummy"` 可切内置对照口径（网页表单暂无该下拉）。注：内置对照（欧氏最近类均值）与模板路在纯特征向量上数学同构——两口径数字可能逐位相同，切换的价值在口径标注与后续判据演进，不在数值差异。
3. 识别：选任一历史运行或录音，当场判它是哪种干扰并给置信度，与录制时的"标准答案"对照显示命中与否（**新采集的运行须先点数据页「重建索引」**——页面索引不随采集自动更新）（无模型时提示先训练，不阻塞）。识别器按模型状态分流：训练出过模型（本机轻量训练产物）→"对照模板"认（频谱形状与各类标准模板比距离——训练与识别在通断录音上同切发射段谱、口径一致）；**没有模型时识别返回"未识别（无模型）"提示先训练**（不冒充识别）；模型存在但缺模板数据时走内置规则判据兜底（note 如实标注）。置信度为未校准分数（近距样本不再饱和、真悬殊样本仍可达 1.0——欧氏距离按维度归一）。平台自跑测试攒的录音同样识得准——按国标流程一档一档间歇发射的通断节奏不再被误认成脉冲干扰（识别器先分清发射段、只在发射段里认样式；真脉冲干扰仍照常认出）——**该保证以真机域为实证口径**（sim 域模板语料为短录音变体，ladder 长录音已在 B94 并入 `style_classifier_sim.json`）。〔**2026-11-27 演进轮⑭收口现态（R184–R187）**〕：① 发射段检测已由“−20 dB 峰值包络”替换为块功率加滞回显式门控 `_block_power_gate`（256 样本块、底噪 10 分位、`+4/+2 dB` 滞回、`RANGE_HIGH_QUANTILE=0.99` 全局校准），显式输出 `gated`/`contiguous`/`fallback_full`；② `build_joint_feature`（`v2`，134 维）在原 131 维之后追加 `-10 dB` 占用带宽与帧间谱相关，并与 `v1`（131 维，含在库保留 R164 冻结校准节 `T=0.038446` 的 `style_classifier_sim.json`——注意 R184 后若以现行代码重跑 sim 校准，专池为 `0.0863`、整池为 `0.2924`）同库兼容共存；③ 在 `real41` 可用池（`n=40`）上，`template` 录音级留一由 `0.6250 (25/40)` 升至 `0.8250`（宏 F1 `0.8363`，`fallback_full=0/40`）；在 `B111` 新采六类 3 配置 42 条 `corpus` 上，配置级留一达 **`0.9524 [0.8333, 1.0000]`**（宏 F1 `0.9538`，`fallback_full=0/42`）；④ 当前冻结在库真机模型 `fn_work/models/style_classifier.json`（同步冻结至 `artifacts/models/style_classifier.json`）已于纯真机 `real68` 池（`index_b82_train` 26 + `B111 corpus` 42，与 `B82 held-out 10` 零交集）重训，`train_meta.feature_version="v2"`、`held-out 7/10`、`corpus42 in-sample 34/42`。〔**历史演化快照存档**〕2026-11-17 R162 旧模型曾记 26 条训练 / held-out 9/10；2026-11-24 复核揭示该模型实测 in-sample `21/26`、全真机池 `25/40`（`partial_band` 0/14、`fallback_full` 16/40）且 `held-out 9/10` 为同配置重复稳定性（见 `fn_docs/results/2026-11-26-离线交叉验证快照.json` 与 `2026-11-24-466546.md`）；上述问题已由 R184–R187 与多配置补采翻正。**sim 域（c18 起双域可用）**：识别链按录音来源自动选域模型（sim 录音→`style_classifier_sim.json`，B94 54 条训练，纯 novel 10/12、ladder 6/6；真机录音→`style_classifier.json`）；`sigmf_path` CLI 直给路无索引语境时 `domain=undetermined`。

### 仪表页——五台模拟仪表+EMC+标定+二期演示
1. 五台远期仪表（信号源/频谱仪/混频/EMI 接收机/程控衰减器）面板：打开→读数演示→关闭，超量程如实标注；VISA 槽位状态总览。
2. EMC 三流程（传导/辐射/扫频）：表单发起→图谱+强制模拟口径声明，结果自动进该轮报告的对应摸底节（缺限值线等情形如实标"未判定"）。
3. 标定看板：三类标定表当前状态（未实测的如实显示【待实测】），可一键用合成数据演示**增益表**的建表/非单调拒用/样本不足拒用三条分支（不写真实表）；leakage/compensation 两件仅状态读取，无演示分支。**自漏表已现场实测（2026-10-20）**：看板 leakage 段显示在位 513 测点、status=ok（2400–2420MHz 扫频两相位差分，表在 `fn_work/calibrations/leakage.json`，该目录不入 git）。
4. 二期演示：SITL 映射预览（dry_run）/ RL 策略冒烟（不收敛自动回退如实标注）/ RFF 管道四阶段进度。

### 台账页——完成度与审计
清单 done/total 明细、锚点审计（打了 ✅ 的条目代码是否真实在）、代码注释率——只读展示，网页发起的运行不会写清单。

### 命令行等价入口（无浏览器场景）
一键演示与场景文件跑法见 README.md「快速开始」三式；所有命令以 `.venv/bin/python` 开头、在 `fn_work` 目录执行。

### 真机发射与功率阶梯（演进轮⑤：功率→增益映射修复）
此前真机"干扰发射"以缺省 0dB 增益耳语发射（物理不可见）；现已修复：**B210 打开即带 60dB 基准增益**（场景可写顶层键 `tx_gain_db`（域 0–89.75 由电台工厂校验拒，专家直通——仅对非阶梯发射生效，阶梯档位由映射接管）），功率阶梯每档真实下发增益 30/40/45/50/55/60（首档差 10dB、其余 5dB）——**基准增益与阶梯映射路径**另设 80dB 硬拒上限（纵深防御），专家直通键不在此层、走工厂域。事件流如实双列：`tx_gain_db`（物理下发增益）与名义档位 dBm 并存、`coarse_semantics='gain_budget'`（粗档=增益预算分量）、`applied_via='tx_gain'`——**真机（B210）事件流已无 unknown_gain**（sim/replay 名义模型口径有意保留 unknown_gain，非缺陷）；报告对增益换算自动加"未标定换算"脚注。sim/模拟口径不受该键影响（有意保留名义模型）。真机物理实证（**实验内读数，跨实验不可通约**）：顶档信号峰高出底噪 +67dB（六档扫 g60=67.0；A/B/C 四相位顶档 66.5——fn_docs/实施-B53真机实证-20261019.json）；另次复测峰均比为 57.6dB（≥15dB 判据仍成立，R112/M7 登记在案——不同实验的幅度/占空/天线摆放不同，不可直接比较）。

### 协议级评估链（演进轮⑫+授权轮真机验证后口径）
1. **真串口被测链（dut）**：场景顶层 `dut:` 键接真实链路板——`{source: nrf24|esp32, serial_config: {port, baud}}`；运行全程从串口读 KPI 帧（NRF: `NRF,seq,sent,lost,retries,rpd`；ESP: `ESP,max_seq,max_seq,gap,dup`——注意 ESP 帧 seq/sent 两列同源），kpi.csv 按 `link+source` 双列判源。**帧流判读口径**：`blocked`=完全阻断（sent 冻结 lost/err 持续走，per_raw=1.0）；`counter_reset`=计数器回退（设备复位/回绕，该窗不可比不硬算）；`delta_overflow`=lost>sent 重传爆炸（物理不可能比值，库内拒算——直测脚本若硬算会出现 PER>1，属同型形态）。真机实证（授权轮）：NRF24 同信道 bln 55dB 触发 blocked+失效即停；邻信道（26MHz 频差）60dB 全零——同/邻信道差异可辨。〔2026-11-24 勘正（含 R200/B101 移交，原文不回改，见 `fn_docs/results/2026-11-24-有效性强度读数.json` 与 `fn_docs/analyses/2026-11-24-466546.md`）：①原“55 dB 完全阻断／邻信道 60 dB 全零／PER 1.41%”结论撤回——NRF24 同信道 `bln@2476` 同设置 2 轮中，仅 `20261117-180842` 55 dB 档出现 1 帧 `blocked`（每档突发发射约 0.45 s 后才拉 10 帧≈5 s 判据，仅首帧暴露于突发、其余 9 帧发射已停，窗均值 `1/10 = 0.1000` 恰触阈值；30–50 dB 四窗均未覆盖突发），另一同设置轮 `20261117-180012` 在 55/60 dB 均 0.0；②仓内无“邻信道（26 MHz）+ `bln`”正式独立对照的 55 dB 覆盖观测（`181017` `channel_guard` 误标“同信道”且 55 dB 窗未覆盖突发，`194909` 为 10 ms 突发 `tone`），全部零格（n=10）Wilson 95% 上界 27.8%，排除不了 PER ≥ 10%；③原“PER 1.41%”系 1 条 `blocked` 帧 ÷ 71 行（含停机后 61 行采集段），窗内实为 `1/10 = 10.0%`；④**“失效即停”旧口径已于 R200（2026-11-24 裁决，B101 落地）舍弃**：任何后端下功率阶梯均在**判据触发后继续扫描**至末档（照常记首个超阈档，`stopped_early=false`；存量早停 run 回读 `stopped_early=true`）。〕
2. **DUT 频差守卫（R158）**：场景顶层可选键 `dut_freq_hz`——与 `freq_hz` 频差 >1MHz 报告事件注"邻信道干扰（频差 N MHz）"、≤1MHz 注"同信道"（只标注不拒绝）；无键零行为变。2476MHz 场景族三件在 `scenarios/`。
3. **监测接收口=丝印 RX2（rx_channel: 1）**：TRX1 与丝印 RX1 物理相邻不能同时接天线（RX1 口空置）——场景顶层键 `rx_channel: 1` 选信道 B（缺省 0=信道 A 向后兼容，现行不再使用）。编排在 `backend: auto` 下自动透传（探测命中 B210 即生效）。
4. **监测子扫（R165）**：场景 `monitor: {target_band: [lo,hi], subscan_span_mhz: 4.0}`——目标窗按段宽=fs 均切 N 段逐段轮转采集，段间真机物理换频（B210 `set_rx_freq`）；monitor.csv 尾部两列 `subscan_segment`/`subscan_center_mhz` 逐段标注；缺省 0=单窗逐位零变。真机实证：四段中心精确铺满 [2448,2452]、每段 25.6 万 bin 行。
5. **链路质量卡片与实测对照节（R159）**：仪表页「链路质量」卡片（实测 PER 时间线+档位-PER 分段曲线，无数据空态不冒充）；报告「实测链路质量对照」节紧随失效对比节（实测列=真串口样本、sim 列=名义悬崖模型推算，分层标注不混同）。
6. **帧数口径分档（R157）**：真串口链判据窗按帧数（min_frames=10）；sim/replay 沿样本数口径逐位零变。

### 置信度校准（R164/B94）与相对增益标定（R166）
1. **cal_conf**：识别结果行并列 `confidence`（原始 softmax）与 `cal_conf`（温度缩放后）——在库冻结模型 `style_classifier_sim.json` 保留 R164 原始校准节（`T=0.038446`，`ECE 0.6681→0.1013`，独立校准集 12 条三方双零交）；T=1 退化时逐位相等。注：T 锐化形态下 MISS 样本 cal_conf 仍可能偏高，小样本（12 条）方差大——引用读数宜注明样本量；因 R184 将 `_signal_features` 门控统一升级为 `_block_power_gate` 且 `_scoped_profile` 对 `v1` 同样调用新门控，**若在现行代码下重跑 `calibrate_confidence`**，读数会由静态历史快照（`0.0384` / 整池 `0.2859`）变为 `0.0863`（专池）与 `0.2924`（整池）。
2. **校准 CLI**：`cd fn_work && .venv/bin/python -m src.calibrate_confidence --model <模型.json> --index <语料索引.json> --domain sim [--train-index …] [--exam-manifest …] [--obs-manifest …]`——缺省排除锚三层（训练索引/考卷/观察考卷，缺失即 fail-closed 拒）；读数 JSON 打印（T/ECE 前后/cal_ids）。**注意（走查 F1 补 2026-11-20）：该命令会把校准结果写回 `--model` 指定文件**（模型 JSON 根级 calibration 节读改写——指向在库模型即覆写其校准节，试验请先拷贝到 `/tmp`）；`--index dataset/index_b94_cal.json` 为 B94 专池 12 条校准集（R184 后现行重跑实测 `T=0.0863`, `ECE 0.6004→0.1782`；缺省 `dataset/index.json` 整池重跑实测 `T=0.2924`, `ECE 0.1887→0.1803`；在库 `style_classifier_sim.json` 仍维持 R164 冻结校准节 `T=0.038446`，论文追踪快照 `2026-11-26-sim校准双索引读数.json` 则记录 R184 前 `201` 条整池对照 `T=0.2859`）。
3. **相对增益标定 CLI**：`cd fn_work && .venv/bin/python -m src.run_relative_gain_calibration --backend b210 --rx-channel 1 --tx-gains 30 40 45 50 55 60 --out calibrations/relative_gain.json`——TRX1 发→RX2 收自发自收逐档差值表（**非绝对 dBm——档间差值口径**，看板标定段同步呈现；注意 `--out` 在 `fn_work` 目录下应写 `calibrations/relative_gain.json`，不要多套一层 `fn_work/`）；`--backend sim` 为无硬件演练（环回线性档差恰=设定步进）。**在册限界**：TRX1/RX2 邻近耦合下读数呈 AGC 压缩形态（+10dB 增益步进只见 +2.4dB）——改布线后复标定才可用；`--rx-channel` 缺省 0 向后兼容。

### 宽带发射约束（授权轮②实证）
B210 发射采样率 fs≥40MHz（如 20MHz 满带宽干扰）**必须接 USB3 总线**（56MHz fc32 流=448Mbps > USB2 有效带宽——欠载断流、发射灯微弱）；发射块建议≥65536 样本（写流层已含 numpy 快速路径）。

### TX 发射观察（R135–R138；2026-11-05 修复验证后口径）

真机轮跑完看两处判读：

1. result.json 顶层 `tx_stats`：**键在、值为 null**=sim/replay 轮或未发射的正常形态，不是发送中断；真机轮=**最后一档**的统计（每档发射一次、统计逐档覆盖）——`samples_sent≈每档波形样本数`（缺省=驻留时长×采样率，如 dwell 0.5s×1MHz=500,000/档、约 123 块）；要全程对账看 run.log 的 `TX send 汇总` 行（**每档一条**，六档合计=全程样本数）。`samples_sent=0`（失败轮值为已发部分统计）=发送环节中断。**R135 接线（2026-11-02）之前的历史轮没有这个键，属正常历史形态**。
2. **发射时长（`duration_s`）**：每档发射的波形时长——不写就默认发满整个驻留期（`dwell_s`）；写 `n_samples`（样本数）则它优先；时长×采样率超 2²⁶（=67,108,864）样本会被直接拒绝。
3. **已知结论（2026-11-05 真机验证）**：修复已达成——六档每档满档发射、板上发射灯每档亮一次、监测数据中可见随功率档逐档走强的本方信号。历史缺陷（修复前整轮只发约 4 毫秒）的实锤与修复过程见 fn_docs/实施-B75真机实锤-20261102.txt 与 实施-B76真机验证-20261105.txt。
4. run.log 的 `TX send 块 N: 请求 X / sent Y`（WARN 级逐块行）：哪一块开始 sent<请求一目了然；**汇总行仅正常收尾轮出现**（异常轮以逐块行+result.json 部分统计承载，属设计口径非缺陷）。

### B 组现场三件：串口核对 / 固件烧录 / 真机录音闭环（R128–R130，2026-10-29）
> 命令均已真机实跑验证（fn_docs/实施-B69现场自检-20261029.txt、实施-B70固件烧录-20261029.txt、实施-B71真机闭环-20261029.txt 三份原文在案）；**真机发射（B210）每轮需现场明示授权并有人守急停**——急停第一动作=先停发射再终止编排，SIGTERM/SIGKILL 不会执行停发射兜底。

1. **串口归属探测**（两块链路板经 CP210x 接入后，判谁是谁）：
   `cd fn_work && .venv/bin/python -c "from src.probe_serial_ports.probe_serial_ports import probe_serial_ports; [print(r['port'], r['link'], r['reason']) for r in probe_serial_ports(source='serial', read_timeout_s=4.0)]"`
   输出每口判属（esp32/nrf24/unknown+原因）。注意：打开串口会使板卡复位一次（内核串口驱动层行为、软件不可免），复位后偶见短暂重启环暂态——需要观察板卡稳态时用"单开长听窗"（≥45 秒不关重开）；归属结论与依据见 docs/设备清单.txt 串口归属表。 若后续自检/听窗**选错串口会静默无输出直到超时**（不报错）——先按上面 probe 认口、再在归属口上跑（本机 USB 归属曾随插拔变化）。（B69 现场对启动横幅较长的板卡用过 `read_timeout_s=12, max_lines=60`——上面命令里的 4 秒是演示取值，代码缺省 3.0 秒，按板况可加大。）
2. **链路自检**（归属口上跑驱动收 KPI 帧）：
   `cd fn_work && .venv/bin/python -c "import itertools; from src.drive_nrf24_link.drive_nrf24_link import drive_nrf24_link; g=drive_nrf24_link({'source':'serial','port':'/dev/ttyUSB0','baud':115200,'bad_frame_limit':60}); print(list(itertools.islice(g,6)))"`
   `bad_frame_limit=60` 用来跨过开串口复位后的启动横幅（横幅十余行、缺省阈 5 会误判流损坏）。ESP32 链路同款换 drive_esp32_link。
3. **固件构建烧录**（PlatformIO，四环境：nrf24_link 的 reporter/peer、esp32_wifi 的 tx/rx）：
   `cd fn_work/firmware/nrf24_link && ../../.venv/bin/pio run -e reporter -t upload --upload-port /dev/ttyUSB0`（peer→USB1、tx/rx 同理换工程与口）
   板卡自动复位电路生效，无需按 BOOT。烧录后自检复跑见上条；**两块板=同一对硬件**，烧哪对固件板子就是哪条链路形态（NRF 对 / WiFi 对二选一）。
4. **真机录音（AI 训练数据攒样）**：场景写 `record: true` + `record_max_blocks: 350`（采集护栏——录音长度的真控制量是采集泵块上限，B210 缺省 1000 块×65536 样本=65.5M 会超训练帧上限 33.5M；350 块≈23M 样本安全入训）。运行：`cd fn_work && .venv/bin/python -c "import sys; from src.run_demo.run_demo import run_demo; sys.exit(run_demo(['scenarios/b71_rec_sweep.yaml', '--backend', 'auto']))"`（b71_rec_tone/chirp 同款；跑完核 recordings/ 的 sigmf-data 字节数÷8 ≤ 3350 万）。
5. **入索→训练→识别闭环**：
   入索 `index_dataset('register', record={'run_id':…, 'path': 'runs/<id>/recordings', 'style':…, 'freq_mhz':2450.0, 'date':…, 'backend':'B210Backend'}, index_path='dataset/index.json')`（**path 必须带 /recordings 层**；在 fn_work 目录下运行防相对路径误写）；
   训练 `train_classifier({}, where='local', hyperparams={'out_path':'models/demo.json','index_path':'dataset/index.json','runs_root':'runs'})`（真机样本计入 n_samples）；
   识别 `infer_style_entry({'sigmf_path':'runs/<id>/recordings/<id>.sigmf-meta'})`（返回 label/confidence/truth/hit）。**注意（走查 F3 补 2026-11-20）**：sigmf_path 直给形态走真机域缺省模型（无域分派、无 cal_conf——sim 语料可能 MISS，例外口径详见 AI 页节"域分派路径例外如实"句）；sim 语料要获得域分派+cal_conf 请走网页识别页，或 run_id/query 形态（缺省索引按仓库根锚定——CLI 下须 cwd=仓库根或显式 index_path）。
   **索引口径注记**：本节 CLI 用 `dataset/index.json`（**c19 实查口径（2026-11-18）：183 条=B210 36（含授权轮 R162 补采 6）+sim 147（B94 语料三合一后全活，111 空壳已按 R168 清零）**；条数以 `len(json.load(open("dataset/index.json"))["entries"])` 实查为准——空壳已清，历史 111 空壳条目（c18 前口径）不复存在）；AI 页训练按钮缺省用页面侧索引（重建后为 runs 扫描全量，条目更多）——两处口径不同，页面上重新训练得到的 n_samples 可能大于 CLI 口径（如 68 vs 60），以显式 index_path 参数为准。**⚠ 覆写警示（c16 走查 F4 · 演进轮⑭同步）**：AI 页训练**缺省会覆写全局模型 `fn_work/models/style_classifier.json`**——**当前在库最新冻结真机模型**（2026-11-27 c21）已升级为纯真机 `real68` 池（`index_b82_train` 26 + `B111 corpus` 42）重训的 **`v2` 模型（`n_samples=68`，`held-out 7/10`、`corpus42 in-sample 34/42`；多配置配置级 CV 达 `0.9524`）**，并同步冻结至 `artifacts/models/style_classifier.json`（SHA256 在案）。页面侧索引为 `runs` 扫描全量混合域（2026-11-18 曾实查 418 条、现随实测递增），在页面上直接点击重训会把 `real68` 冻结模型覆写为混合域模型（B82 曾裁决混合模板 b 级 `5/10`）——如需保留当前冻结模型请先备份该文件，或训练时显式指定 `out_path`。〔历史演化备案（2026-11-17→11-24）：B82/R162 时期旧款 `26` 条 `v1` 模型曾记 `held-out 9/10`，2026-11-24 复核实测全池仅 `25/40`（`pb 0/14`），B71 时点 `3 条 1/3` 录音亦已删除，均已由 `B107/B108 + B111 + real68` 取代；`fn_work/dataset/index.json` 现行机读条数为 **201 条**（`SimBackend` 157 + `B210Backend` 44，status `done` 198 / `failed` 3），`index_b82_train.json` 83 条含 57 条 sim 旧录音与 26 条 B210 真机录音，详见 AI 页节注与 `fn_docs/results/2026-11-22-有效性证据盘点.json`。〕

### 台账证据重放工具（R133，2026-11-01 交付）

核对实施台账（tracker.md）里任何一条已勾步骤行的证据命令——整段复制可重跑：

```bash
cd fn_work
# 按步骤标识（须唯一命中）重放一行：输出 JSON（ident/command/claimed/exit/output_tail/matches_claimed）
.venv/bin/python -m src.replay_ledger_evidence ../fn_docs/implementation/tracker.md --ident 'B72 · 用户裁决'
# 按行号重放（历史中同名步骤多行时用行号）：--line <N>
# 只解析剥壳不执行：--dry-run
```

口径与限界（如实）：命令在**仓库根**以 /bin/bash 执行（支持 `<()` 等 bashism）；宣称比对为
**子串包含**（claimed 字段可对账）；`matches_claimed` 对带〔勘正注〕尾注的行自动剥注后比对。
工具**不检测核验链语义坏死**（断链/管道吞码形态重放仍绿——以 exit 码与 claimed 比对为准）。
**用户须知两条**：①重放存量行遇红，先对照实施-B74 的七类环境依赖清单（commit 时点/tmp 依赖/lint 计数/硬件/计数断言/git 时点/隐含环境前提）再怀疑证据本身——"已勾≠今日重放绿"；②B74 相关数字以 fn_docs/实施-B74 全量回改 txt 勘正版为准（部分 commit message 为改写前旧数）。
全量重放分类口径与七类环境依赖行（commit 时点/tmp 依赖/lint 计数/硬件/计数断言/git 时点/
隐含环境前提）见 fn_docs/实施-B74全量回改-20261101.txt；全量生成器
`fn_work/scripts/replay_ledger_all.py`（输出 JSONL，多命中行自动按行号）。

### 演进轮⑭测法修正与真机新能力（R173–R182 / R200）

1. **连续贯穿判据窗（`emission_span: window`）**：每档循环发射持续至该档 `judge_min_samples`（真串口链 `min_frames=10`）凑齐，`judge_window` 事件完整记录 `exposed_frames`、`n_judged`、`n_sent`、`n_lost`、`per_mean`、`wilson95` 与 `tx_start_ts/tx_stop_ts`。`dwell_s` 须不小于 `judge_min_samples × 0.5 s`（不足会被场景校验以 `dwell_shorter_than_window` 拒收）。
2. **基线/档位门槛与全程扫描（R174 / R200）**：真串口链可判帧下限 `min_judged = ceil(0.8 × min_frames) = 8`；基线要求 `n_judged ≥ 8` 且 `per_mean < 0.05`，单档不足 8 帧标为 `comparable=false`；满窗且 `n_judged==0` 标为 `link_blocked`（严重阻断），重度断联按 `partial_link_blocked` 处理。任何后端下阶梯判据触发后均继续扫完全程（新 run 恒记 `stopped_early=false`），报告照常记首个超阈档；单档 20 s / 单轮 240 s 发射看门狗 `tx_watchdog` 始终在位。
3. **ESP32 连通等待与最新双链真机现态（R179–R182 / C2·D2）**：真串口链在基线前自动等首帧新发包确认（`dut.link_ready_timeout_s` 缺省 20 s），超时则 `link_not_ready` 且零发射中止。2026-11-27 最新真机验证：① `nrf24_link` 下 `r190_nrf_cochannel_bln_waiver5_window.yaml`（`20261127-011408`）已打通 `+5 dBm` 豁免正靶位增益映射（`tx_gain_db=65.0`、`9/10` 可比、`PER=1.0 [0.7009, 1.0]`，打出失效电平 `5.0 dB`）；② 板卡重烧为 `esp32_wifi`（现行停留态：**`/dev/ttyUSB1 = rx`、`/dev/ttyUSB0 = tx`**，`rssi=-21 dBm`），63 秒稳态听窗 PASS（`125` 帧、`fps=1.9682`、`sent_span=630`、`err=0`、`PER=0.0`），并完成 `esp32_2412_bln_20m.yaml` 3 轮连续真机实测（`20261127-011825`、`014745`、`014858` 均在基线 `10/10` 后于 `-20.0 dBm` 触发 `link_blocked`，`traceability=passed`）。

### 离线评测、数据集与发布校验工具（R186–R199）

```bash
cd fn_work
# ① 只读双臂离线交叉验证（template vs logreg，绝不修改 fn_work/models/）
.venv/bin/python -m src.cv_realdevice --index dataset/index_b82_train.json --out /tmp/cv_b82.json
# ② 本地构建/校验数据集发行包 uav-link-jamming-paired v0.1（当前 100 条：paired 17 / corpus 42 / legacy 41）
.venv/bin/python -m src.validate_dataset_release dataset/uav-link-jamming-paired-v0.1
# ③ 冻结模型与标定表到 fn_work/artifacts/ 并校验 SHA256
.venv/bin/python -m src.freeze_artifacts
sha256sum -c artifacts/SHA256SUMS
# ④ 导出精简开源发布仓到 /tmp/release_preview（脱敏自检，不含 fn_docs/ 与 runs/）
.venv/bin/python -m src.export_release --out-dir /tmp/release_preview
# ⑤ 复算短文 130 项数字与快照的一致性
.venv/bin/python -m src.verify_note_numbers ../docs/paper/number_trace.tsv
# ⑥ 联合采集轮日志与盘上产物机读核对（Python API，该包无 __main__.py；须传第 3 参 out_path）
.venv/bin/python -c "from src.verify_capture_round.verify_capture_round import verify_capture_round; import json; r = verify_capture_round('runs', '../fn_docs/results/b111_capture_log.json', '/tmp/b111_verify_capture_round.json'); print(json.dumps({k: r[k] for k in ('capture_log_rounds', 'runs_on_disk', 'log_rounds_match_disk', 'paired_runs', 'config_signature_count')}, ensure_ascii=False))"
```

> 说明：R197 Zenodo 上传、R198 SigMF `jam:` issue 提交、R199 arXiv/DySPAN 投稿属不可逆外发动作，按当前指令均维持本地就绪态、暂不对外发布。

## 已知限制

1. **sim 发射窗外数据为合成底噪**（标注窗修复说明：SigMF 档位标注窗按块到达序对齐发射窗的口径自 af9c6c5/2026-10-21 起写入生效（当时实测限 gb/ladder 路径）——**此前落盘录音的标注窗仍为旧线性口径**，信号区可能无标注覆盖；`jam:style` 标签不受影响，训练/识别均不消费标注窗，故主链路不受染）：采集窗与发射窗对齐（R88 闭合；**distance 场景同款对齐，R127 已修 2026-10-28**——此前 distance 从不起发射、录音只有底噪，现编排起发射+装配即采+档循环内逐档补采，录音窗覆盖发射窗；sim 单块 TX 语义下首档窗承载发射内容、其后档窗为底噪——与 gb 路径同构；**distance 标注窗 F1 走查修复 2026-10-29**——B67 装配期 tick 的信号块在首个档事件前拉取，旧块映射把全部档标注推到窗区末端底噪区（信号区零覆盖），现首档未越窗时回贴窗首如实覆盖信号区，实测首档 [0,4096) 覆盖 0dB 信号、次档顺延，信号区覆盖率 100%——「gb/ladder 路径实测」限定自此解除，gb/distance 两路径标注窗均实测在信号区）——发射窗内录音/监测采到含样式调制的环回信号，窗外仍回低功率底噪块（与发射环回块以功率量级内容级可辨：实测录音块功率——信号区环回块中位约 0dB、窗尾噪声 min=-140.10dB（10·log10 均方，样本域），分隔约 140dB（R88 时代历史实测注——B80 清场后现行语料不复现该深谷，双功率级可辨口径不变）；synthetic 标注仅存在于后端内存块元数据，不落盘）；真机（B210）路径同一编排，实测随真机复查阶段。
2. **标定表实测状态**：**自漏表已现场实测（2026-10-20，513 测点，status=ok）**，看板 leakage 段显示在位；**增益表/link_loss/antenna 仍待实测**，保持【待实测】占位并如实显示。仓内无自动标定流程——增益表需**手工建表后读取实值**（如 `build_gain_calibration` 手工建表；空 `{}` 表如实显示在位 0 条目，非【待实测】）；自漏表可按手册第 26 章命令重新采集（完整形态：`cd fn_work && PYTHONPATH=. .venv/bin/python -m src.run_leakage_calibration --band LO HI --sample-rate ... --dwell ... --setup-note ...`）。**安全提示：该命令缺省 `--backend b210` 即真机发射（60dB 基准增益+外置 30dB 衰减器在链），无硬件演练请显式加 `--backend sim`；停发射只走 Ctrl+C（SIGINT，走 finally 兜底）或等命令自己正常退出——`kill -TERM`/`kill -9` 都不会执行停发射兜底**（Python 默认 SIGTERM 直接终止进程不展开栈），信号强杀前须先确认设备侧已停发射。
3. **对抗审查留档的低危项**：`/api/demo/sitl` 的 run_id 传 `.` 已被围栏拦截（400 运行无 KPI 数据——R72 围栏在位，原自曝项已失效）；责任文档对账函数可被同号伪块头欺骗（本地工具，非安全面）；RL 演示的"收敛"判据为半程均值比较（已如实标注非正式）。
4. **识别置信度未校准**：sim 录音识别恒判 pulse 的旧限界已修（演进轮④：门控感知两级分类；训练与识别的发射段谱口径统一后，整块阶梯录音模板路六样式 6/6 实证——见 acceptance c6 走查环）；现行为**置信度是未校准分数**（softmax 相对把握度，不保证等于真实答对概率——校准需独立校准集，留远期）；真机（B210）录音的同构识别实证**未包含在 R87 修复轮（B54–B63，2026-10-20 收口）**——该轮实证限于监测交窗（B61）与自漏标定（B62），录音+训练+识别的真机链路留后续带练；CV 评测的特征向量口径下规则路不可复现（完整识别行为准确度由识别器级用例承载，requirements R93 形状边界声明在册）。
5. **终端 TUI/CLI 展示**：不做（用户裁决沿用 web）；`run_demo` 是主 CLI 入口，自漏标定另有 `cd fn_work && PYTHONPATH=. .venv/bin/python -m src.run_leakage_calibration --band LO HI ...`（R100，仅现场实测用；缺省真机发射，见限制 2 安全提示）。
6. **固件烧录**（ESP32/NRF24 PlatformIO）——**已交付（2026-10-29 B70/R129）**：两工程四环境（nrf24_link reporter/peer、esp32_wifi tx/rx）构建+烧录成功、烧录后双链路自检通过（NRF 帧流+ESP 帧流），原文落档 fn_docs/实施-B70固件烧录-20261029.txt；板卡自动复位电路生效、无需按 BOOT。
7. **真机侧交窗实证（R98 已修，2026-10-20）**：B210 发射窗改为并发采集线程（dwell 仅切片停检），块 `ts` 由 shared 归一门控盖主机单调毫秒戳（原块序号降级 `block_index`）——真机两轮实测 monitor.csv 首列 1e7 毫秒域（47,257,352.32 / 47,339,164.25）、[首个 power_step, ladder_stop] 窗内各 46 块/47,104 bin 行、每档 power_step 间隔 505–507ms（dwell 500ms，最大 1.014×≤1.2×）；monitor_stats.jsonl 与 events ts 同域且严格递增。发射窗缓冲上界沿用 `max_monitor_blocks=1000`（到顶停拉注记 `capture_capped`，不丢已采）。急停 close 先停发射后 join（实测 0.012ms，≤1s 上界）。
8. **演示手册 v2（R90+R94 设备真值；端口映射 2026-10-17 勘误）**：docs/功能演示手册.md 为单一真机方案（**19 项**设备全集清单+大仪器替代边界节+唯一连接图，被测链路 WiFi/NRF24 换固件二选一）、26 章三件套（设备说明集中于总章）。B210 接法按说明 PDF 真值：**射频四口全 SMA（发=TRX1 直连衰减器、监测=RX1 直连天线，无 MMCX 转接）；MMCX 口仅 GPS/PPS/10M**（GPS 天线用公转母线）。勘误要点：UHD 天线名 `RX2` 是**按信道相对命名**（每信道各有 `TX/RX`/`RX2`）——平台监测链**现行绑信道 B=丝印 RX2 口**（2026-11-17 定案：丝印 RX1 口与 TRX1 相邻不能同时接天线→RX1 空置，场景顶层键 `rx_channel: 1` 选信道 B；0/缺省=信道 A 即丝印 RX1 口，现行不再使用）；发端口 `TX/RX` 即丝印 TRX1。场景 antenna 参数用逻辑名（白名单：发 {'TX/RX'}、收 {'TX/RX','RX2'}）；运行时面板 RX2 灯亮属预期（监测接收活动中）。〔历史口径（2026-10-17~2026-11-16）：监测曾用信道 A/丝印 RX1 口——已被 2026-11-17 定案取代〕新主机首次需替换 usrp_b210_fpga.bin（K7 版，本演示机已替换）、GPSDO 插槽已移除。
9. **急停后的报告为占位符**：急停/中止的运行其 report.md 停在占位文案（正文由收尾阶段生成是正常完成路径的行为）；急停轮的产出以 events.jsonl 与 result.json 为准（stopped 状态在列表中显示为 failed，未区分用户主动停）。

10. **手册"取最新运行"命令**：请照抄手册的目录过滤形态（`ls -dt runs/*/`、glob 尾斜杠）——操控台数据页"重建索引"会在 `runs/` 下生成 `dataset-index.json` 文件，不带目录过滤的选取命令会撞上它（R90 对抗 C1 已根治手册侧，此条防自写命令踩坑）。
11. **设备台账回写待办**——**已收口（2026-10-29 B70/R129）**：NRF24L01+ ×2、便携屏蔽盒、链路备件包三件已回写 docs/设备清单.txt（带〔2026-10-29 回写〕标注），"以台账为准"句恢复全量适用。
12. **真机 run-path 监测窗与阶梯发射窗（R98 已修，2026-10-20）**：原 B210 块缓冲倾泻（上限 1000 帧；块 `ts` 为每次调用重置的 0–3 块序号、无 RF 时间含义）与 ~19.5s 功率阶梯发射窗结构上不交；R98 起发射窗内并发采集（`read_samples(1)` 循环→主机毫秒盖戳→前置缓冲），两轮真机实测 [首个 power_step, ladder_stop] 窗内各 46 块/47,104 bin 行（>0）、档间隔 505–507ms——monitor.csv 在发射窗内行数>0（谱形/信号本体判据不在 R98 范围）。B53 的 A/B/C 历史实证保留（物理可见性直采：A +1.2dB=噪声、B 旧缺陷 +12.8dB、顶档 g60 +67.0dB；fn_docs/实施-B53真机实证-20261019.json）。发射窗后采集泵仍按既有 1000 块上限倾泻（约 62s，窗口结构非本批范围）。
13. **功率档位为名义值（未标定）**：阶梯档位 dBm=GB 42590 口径名义值；物理发射=基准−实达衰减的**换算值**（报告脚注自动标注"未标定换算"）——标定三件实测前绝对功率不可信，跨实验 dB 标度不通约（判据一律实验内自对照）；power_step 事件键集已按 B57 后生产形态钉住（18/19/19/16/16/16 六形态精确 set，R99/B62）；`set_channel_attenuation` 直连路径的 attenuation 事件为 15/12 键钉住（B51/B52 断言）；ladder 阶梯下发出的生产 attenuation 事件键集（**R121 已钉住，2026-10-28**：b210 正常 16/地板 17/cal_unused 17/attenuator 14/sim 13/无 backend 14 六形态精确 set，含 fixed_atten_db——原观察句"实测 16 键"即 b210 正常形态）。
14. **走查环登记项（c6，Minor 留档）**：①网页运行列表（/api/runs/summaries）会把 runs/models 目录当运行列出（同已知限制 10 的目录过滤问题——页内同样受染，后续 UI 过滤项）；②（**R116 已修，2026-10-21**）/openapi.json 与 /api/openapi.json 均 200 可解析——`_JSONResponse` 字符串返回注解改真类注解（ForwardRef 序列化炸除）；schema 生成不可用时该端点如实 5xx、不牵连其他端点；③（**R117/R118 已修，2026-10-28**）EMC 表单多传未知键时 run 停 validation_failed 且错误原因上屏（demo_emc_flows run 摘要携 error 原文+emc_area 错误行显示「未知键…」）；RFF/EMC 表单 400 与数据页日期过滤 400 的服务端 detail.error 原文均上屏错误行（不再只显示笼统状态/转义 JSON）；④评测表单暂无 protocol 下拉（切换口径走 API 检索条件，见 AI 页节注）。
15. **B54–B60 登记不修的边界（随批如实登记）**：显式 `out_path`/`hyperparams.out_path` 可写任意可写路径（CLI 或操控台 API 输入，服务默认绑 127.0.0.1 无认证——操作者/容器权限层边界，未加围栏）；场景文件名口径（**R120 已修，2026-10-21；B64 修订轮收紧 2026-10-21**：禁用字符集现为 `/` `\` `.` `#` `?` NUL——点号 stem（`a.b.yaml`）与含 `#`/`?` 的名字（URL 片段/查询分界符，落卡链接不可寻址）一律不过 name 消毒：API 400、列表不出卡，列表与页面装配同口径，GET/PUT/DELETE 本就 400 不可寻址——「看得见点不动」就该禁用集而言消除（禁用集外的名字（如内部空白/unicode）如可寻址则不在其列）；三处校验器（read_scenario/create_console_app/build_scenario_cards）由跨模块一致性用例钉住防漂移；`.yaml`/`.yml` 双后缀并存读恒取 `.yaml`、PUT 覆写确定在 `.yaml`、DELETE 两份一并删）；场景守卫只比顶层键集与频段多重集，**嵌套子键值的缩减不拦**（实测成立例：`model_params` 子键删除可 200 通过；而 **composite 样式**的 `components: []` 由样式 schema 层硬拦（schema 只对 composite 强制非空，其他样式放行空表）、`allow_drop` 不解锁——两层防线各管各的）。顶层键丢失须显式 `allow_drop=true` 放行；数据页隐藏计数为查询域口径（样式过滤后不二次收窄）；`runs/` 外软链录音可出卡但回放端 400（围栏在回放侧）；半开端口（**R119 已修，2026-10-21；B64 修订轮补混态 2026-10-21**：bind 未 listen+SO_REUSEADDR 不再误归 TIME_WAIT 提示无效等待——按占用提示换端口；**混态**（真 TIME_WAIT 残留与半开占用并存，表检同形命中）经 bind 复探+sock_diag 枚举细分同样归占用、不给无效等待；仅纯真 TIME_WAIT 残留提示等待释放/换端口、活动监听仍「已被占用」）。
16. **溯源校验（R105）已知限界**：手改报告的常见手法（改值/换行/删节/改名/零宽/HTML 藏匿/同形字符等）四轮对抗实测必拦（「必拦」指失效电平节重生成防线与对抗轮构造手法；普通数字改值存在与数据文件子串碰撞而放行的可能，见本条后文披露）；但**任意 Unicode/HTML/布局组合级的刻意构造不作密码学完整性承诺**（已裁决收敛，长尾登记不修）；普通数字回查只证**同值出现在任一数据文件**，不绑定字段与单位（如 `-7.0 dBm` 可命中数据中的 `-7.0 dB`）；失效电平对比节整节重生成不受此限；报告页徽标默认是生成时快照（打开页面不重算）——**R125（2026-10-28）起徽标旁有「重新校验」按钮**：点击才即时复算（POST /api/runs/{run_id}/reverify 只读复调，不写产物），手改报告后可点按钮看翻红与差异点名行，刷新页面又回到生成期快照。events.jsonl 被改不在能力内（数据文件即真值源）。**第三种形态披露（c18 走查 I-6）**：报告内**无单位数字**（如识别置信度 0.17）不在「数值+单位」抽取面内——普通改值不翻红（抽取正则只收带单位的量）。

---
17. **监测谱频率轴失配（既有缺陷，2026-11-05 定位；下述为历史背景描述）**：真机监测接收链实际以 1MHz 窄带（LO 锁场景频率、采样率落后端缺省 1MHz）看世界，监测数据的频率轴却按 56MHz 两段计划标注、且换段只换标签不调谐——真机上 83.5MHz 目标带只有中心 1MHz 被真实覆盖，其余频点是同一窄窗的错误标注（偏移量已验算闭环：2450.1 音调被标到 2433.58/2472.49 两处）。sim 轮不受影响（环回轴自洽）*（此句为定位时旧判，R139 复核：sim 轮换段同样只轮转标签、同属错标）*。修复候选=监测采样率/轴绑定+段间真调谐，或窄带口径如实标轴；在此之前**真机监测谱的绝对频率位置不可信**（差分功率随档变化仍可判读）。**2026-11-05 R139 修复（窄带如实方案 B）**：轴已绑定真实采样率——采集层注入后端真值（sample_rate→device_bw_mhz、freq_hz→center_mhz），带宽不足改收窄单窗（目标带与 [LO±fs/2] 交集）+plan 首块声明 `bandwidth_narrowed`+实际窗，缺省不再落 56 假值（未注入时按目标带宽单段全覆盖轴）；验收口径=sim 轮 monitor.csv 频点全落场景频率 ±fs/2 窗、唯一频点数=nfft、步长=fs/nfft（见 acceptance 验收）。历史错误轴数据不迁移，可重采。TX 发射本体（R135–R138）真机验证已达成——见「TX 发射观察」节。**真机侧轴判据亦已实证（2026-11-15，runs/20261115-173819）：频点全落 LO±fs/2 窗/1024 点/步长 fs/nfft/双影消失/时均谱峰标 2450.0+1 bin——本限制真机侧收口**（读数原文=fn_docs/实施-R139真机判据-20261115.txt）。

---
## 操控台清单的翻页与搜索（域三十三→三十四，2026-11-07 收口）

## 授权轮真机验证快照（2026-11-17/18，现场监督）
- **三链路三形态抗干扰画像**（读数全录 fn_docs/实施-授权轮真机验证-20261117.txt+两个 ESP JSON）：NRF24 ESB（1MHz 窄带）同信道 bln **55dB 完全阻断**（blocked+失效即停真机闭环；编排面 PER 1.41% 首现）/ 同链邻信道（26MHz）60dB 全零；ESP WiFi 窄带 500kHz **50dB 起丢失**（S 形，两轮峰值 18-56%）；ESP WiFi 全带 20MHz 60dB 零影响——**部分带干扰效率>全带同功率**（窄带集中 40× 密度打中心子载波 FEC 救不了 vs 全带摊薄被交织+前向纠错吸收）。〔2026-11-24 勘正（含 R200/B101 移交，原文不回改，见 `fn_docs/results/2026-11-24-有效性强度读数.json` 与 `fn_docs/analyses/2026-11-24-466546.md`）：①NRF24 腿“55 dB 完全阻断／邻信道 60 dB 全零／PER 1.41%”已撤回（实为同设置 2 轮中 1 轮 `20261117-180842` 55 dB 档单帧 `blocked`，窗内 `1/10 = 10.0%`；1.41%＝1÷71 含停机后 61 行；另一轮 `180012` 55/60 dB 全 0.0；邻信道缺正式 `bln` 55 dB 覆盖观测，全部零格 n=10 Wilson 上界 27.8%）；②**“失效即停”已于 R200（2026-11-24 裁决，B101 落地）舍弃，改为判据触发后继续扫描**；③ESP WiFi 窄带 500 kHz 两轮（50/55/60 dB：2.63/18.42/28.21% 与 21.62/56.41/42.11%）系库外直测（流式辐射 12 s/档，每档约 38 包由百分比反推），原始计数与直测脚本不在仓（仓内 2 个 ESP32 run `184605/185017` 均因 59/59 帧 `no_delta` 在基线被拒）；④ESP 全带 20 MHz 60 dB 零影响为单轮小样本（`sent_delta` 约 28–34/档，0/28 Wilson 95% 上界 12.1%）。〕
- **排障口径（现场在案）**：B210 发射灯不亮/微弱→先查合成样本量（配方 n_samples 缺省 4096≈4ms 辐射）与 USB 总线（宽带须 USB3）；ESP 对链路（esp32_wifi 固件）tx 冷启动约 10s 秒连、rx 复位后 tx 掉线重连会卡——**两板同步重启**（各开一次串口触发复位）可绕；rx 板约 20s 间歇复位（供电嫌疑在册）用重试式链路核跨过；串口角色随重插互换（以帧型辨认：NRF 帧流=reporter、boot 横幅=另一块）。
- **R165 子扫/R166 相对标定真机验收②完成**（段间物理换频+段中心精确；六档差值表落盘+压缩形态限界）；R162 真机 pb 补采 6 条+真机域重训 26 条（held-out 9/10 维持——pb→pulse 未翻正，根因=victim 带宽维度未变，登记后续）；demo 族 auto 档 6 轮轴断言全过。


随着实验轮次积累（约 280 轮运行），操控台里四处清单原来都是一次性全部铺开——运行页 280 项、报告中心表格 280 行、数据页录音卡 87 张（立项时点快照——总数随采集/删除动态变化），把页面主体占满。现在：

1. **运行页**：清单每页 20 条+底部"上一页/下一页"和"第 x–y 条 / 共 N 条"总数行；顶部搜索框输入运行编号片段即时收窄（约三分之一秒防抖）；
2. **报告中心**：元数据表格每页 20 行+翻页+搜索（按运行编号/场景名/样式名）——**勾选对比跨页保留**：翻页勾的运行不会丢（状态行实时显示"已勾选 N 条"），点"对比选中运行"时全部生效；
3. **数据页**：录音卡每页 20 张+翻页+本地搜索（按运行编号或样式名）——"另有 N 条无录音记录未列出"提示保持不变（那说的是被过滤的无录音条目，与翻页是两回事）；
4. 接口层：**运行清单接口 `/api/runs`** 支持 limit/offset/q 三参数（缺省每页 20、limit 上限 200、运行目录名倒序——注意非运行目录（如 models）可能排前，已知限制 14 在册）；报告中心/数据页的分页搜索是**页面内本地实现**（数据一次取全、前端切片过滤），这两个接口传分页参数会被忽略。

以上为使用说明；平台验收事实见同目录 acceptance.md（**当前 c21**；历史分卷 acceptance-c1…c20.md）。
18. **干扰识别的域限界（域三十五+B88 修复；演进轮⑭ R184–R187 已升级）**：双域模型按录音来源自动分派——真机域模板（2026-11-27 **c21 最新冻结**：基于纯真机 `real68` 池重训的 `style_classifier.json`，`feature_version="v2"` 134 维，`held-out 7/10`、`corpus42 34/42`；B107/B108 在 41 条真机池录音级留一达 `0.8250`、`corpus42` 六类 3 配置配置级留一达 `0.9524 [0.8333, 1.0000]`/`fallback_full=0/42`）与 sim 域模板（`style_classifier_sim.json`、`v1` 131 维，B94 54 条训练、纯 novel 考卷 `10/12`、`ladder 6/6`、带 R164 校准节 `T=0.038446`）。现存限界如实：① sim 域考卷按同轴/组合/ladder 分层；② 仅 sim 域模型启用温度缩放 `cal_conf`，真机域 `real68` 模型 `calibration=None`；③ CLI `sigmf_path` 直给形态 `domain=undetermined`；④ `partial_band` 少数样本与 `pulse` 仍有少量混淆（`corpus42` `pb` 召回 `0.6667`）；⑤ 连续平稳弱信号与底噪物理不可分，仍按 `no_signal` 拒识。〔2026-11-24 早期基线勘正仍归档备查：`train26` 旧版 `v1` 模型曾在 `real41` 上得 `25/40`（`pb` `0/14`），已被 `B107/B108 + B111 + real68` 取代。〕
19. **条件兜底模块与远期仪器边界**：`B117`（`src/esp32_leg_direct/` 四函数：`stream_level_emission`/`collect_level_kpi`/`write_probe_run_dir`/`esp32_leg_direct`）因 `R182` ESP32 正式编排在实机打通、触发条件未成立而未触发关闭，源码保持骨架并抛 `NotImplementedError("B117 条件批未触发关闭：…")`；远期①–⑤仪器（程控衰减器、1433D 信号源、RSA513A 频谱仪、EMI 接收机/LISN、13GHz 混频器）仍为 `sim` 插槽占位，未作真机实测。
20. **无功率计口径、宽带录音截断与外部发布态**：现场无射频功率计，`calibrations/gain`/`link_loss`/`antenna` 未实测，B210 阶梯档位与物理 TX 增益为未标定名义相对值，跨实验不可直接比较绝对 EIRP；20 MHz 宽带场景（`56 Msps`）录音受 `record_max_blocks` 防爆护栏截断至首段（实测 `3936143` 样本），不作为识别特征入池；按当前决策暂不执行 Zenodo/arXiv/DySPAN/SigMF 外发，相关导出/校验均在本地验证闭环。
21. **文档 lint 历史解析债务**：根目录运行 `python3 .../fn-doc-lint.py .` 会遍历 `fn_work/runs/`（约 `16 GB`）与 `fn_work/dataset/`（约 `3.5 GB`），耗时通常 5 分钟以上且因历史解析器局限返回 `exit 1`（主因脚本按 `^### R` 匹配、而台账使用 `**R<id>**` 格式，及长周期改造/矩阵条目切分局限），终检时按双点对账与逐项核验在 `acceptance.md` 中逐类归因说明，不使用 `--fix` 掩盖或删改历史正文。

## 复现轮与审计收口快照（2026-11-18/20，演进轮⑬）
- **复现轮读数机读载体**（R172）：`fn_docs/实施-复现轮读数-20261118.json`——复现轮（2026-11-18"问题再复现一遍以防巧合"）的 R166 六档差值（复现轮/在库轮两组，在库轮自 calibrations 机读嵌入）与 ESP 复位听窗读数；来源口径在 JSON `source` 字段如实标注（复现轮 CLI 读数未落盘=txt 转录；在库轮=calibrations 机读）。
- **R166 差值表使用口径**（复现轮双重佐证）：该布线下档间差值与增益步进无关（非线性；保留句走查 F2 补 2026-11-20——复现轮 50→55 档 +4.73dB 距 5dB 步进仅 0.27dB，轮间 ±2~4dB 漂移量级内不可区分）且轮间数值漂移大（近场耦合时变）——**差值表仅作压缩形态参考，不可当线性标定用**；需要可信标定时改布线（拉开收发距离/加衰减）后重跑 `run_relative_gain_calibration`。
- **ESP rx 板复位排障口径**（复现轮细化）：开串口瞬间电源扰动+WiFi 关联突发电流可致连环重启（brownout 特征——横幅全聚窗初、静置 3 分钟零新增）；处置=换线/换供电口/单独供电，复测判据=关联状态下 3 分钟听窗零横幅。
- **numpy 依赖口径**（R170）：平台代码库**要求 numpy**（fn_work/requirements.txt 声明依赖，安装命令见环境配置节）；发射模块顶部 import 属既定事实，源码契约有测试锁防回退。
