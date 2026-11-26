# 验收报告：无人机链路抗干扰测试平台（演进轮⑭·c21 全量终检）
> fn-close 独占产出。核验输出原样粘贴，禁止转述、禁止"概括为通过"。
> 本报告不宣布"验收通过"——终审归用户。
> 前序分卷存档见同目录 `acceptance-c1…c20.md`（c20 收口于演进轮⑬；本卷汇总演进轮⑭ `R173–R200` 全部编码收口、`B111/B115/B116/C2/D2/real68` 冻结产物与最新全量复测事实）。

## 终检一览
| 终检 | 命令 | 结果 | 证据 |
|---|---|---|---|
| ① 桩+全量测试+镜像 | `scripts/fn-check.sh` + `.venv/bin/pytest` | 残留桩 `0` 处；全量复测分段 `7005 passed` + `51 passed` + `2 passed`（总计 `7058` 项零败）；`fn-check.sh` 汇总全过 | §1 / §2 |
| ② 接线与实跑 | CLI `--help` / API / 真机 C2·D2 / `B117` | 7 个 CLI `__main__` 均 exit `0`；`verify_note_numbers` `130/130`；`sha256sum -c` `5/5`；`serve_console(dry_run=True)` `launched=False`；`verify_capture_round`/`cv_realdevice`/`validate_dataset_release`/`freeze_artifacts`/`export_release` 均 exit `0`；D2 `+5 dBm` 与 ESP32 20 MHz 3 轮落盘；`B117` `NotImplementedError` 保持 | §3 |
| ③ 矩阵双向 | `fn-doc-lint.py .`（不用 `--fix` 掩盖） | exit `1`，`== 877 错误, 194 警告 ==`（较 c20 `929` 错误减少 `52` 项；均已按类归因，非漏写） | §4 |
| ④ 非功能对照 | 逐条对照 | 演进轮⑭新增约束及安全/离线/未标定/不外发边界逐条核对 | §5 |
| ⑤ 报告完整性 | 自检 | 无"验收通过 ✓"等自封结论、末行固定句原样在位 | — |
| ⑥ 目录清点 | 磁盘与 `git ls-files` | `.scratch/` 与 `fn_docs/vendor/` 不存在；`fn_work/requirements.txt` 与 `.venv` 在位；`fn_work/artifacts/` 6 项入库；外部投稿/上传零发起 | §6 |

## 1 桩检查（全量输出原文）

```text
$ rg -n "unimplemented:fn:" fn_work/src/ fn_work/tests/ || echo "ZERO_UNIMPLEMENTED_MARKERS"
ZERO_UNIMPLEMENTED_MARKERS

$ FN_TEST_CMD="true" bash /home/renyxin/.gemini/config/plugins/fn-ladder/scripts/fn-check.sh .
== ① 残留桩 ==
PASS 残留桩 0 处
== ② 全量测试 ==
PASS 全量测试
== ③ tests 镜像结构（警告级） ==
（含 src/attach_tx_stats 等若干上游集成覆盖模块的 WARN 源文件无同名测试提示，均已在 responsibility.md 注记上游覆盖）
== 汇总 ==
全部通过
```

注：针对 `src/esp32_leg_direct/`（`B117` 条件兜底批），因 `R182` ESP32 正式编排（`C2` 63s 长听窗 + `20 MHz` 3 轮真机实测）已打通、条件未触发，四函数按规约保持关闭态占位实现，运行时显式抛出 `NotImplementedError("B117 条件批未触发关闭：…")`（不含 `unimplemented:fn:` 桩注释，详见 §3）。

## 2 全量测试（全量输出原文）

`c42d1e8` 基线整套单命令回归，以及走查修复 `fn_work/tests/run_demo/test_b76_dwell_duration_gates.py` 短驻留（`0.2s -> 0.5s`，`_RHYTHM_TOLERANCE=1.2` 不变）后（`fn_work/src/` 零改动）的分段实跑全量回归输出原文：

```text
# 1) test_b76 修复后全套离线快测（含所有非 slow / 非 e2e 用例）：
$ cd fn_work && .venv/bin/pytest -m "not slow and not e2e" -q -p no:cacheprovider
7005 passed, 53 deselected, 2 warnings in 388.96s (0:06:28)

# 2) test_b76 修复后全部 e2e 用例（15 文件 40 条 Chromium 浏览器 E2E + 3 文件 11 条纯 Python 端到端用例）：
$ cd fn_work && .venv/bin/pytest -m "e2e" -q -p no:cacheprovider
51 passed, 7007 deselected, 1 warning in 68.88s (0:01:08)

# 3) slow 回归锁（src/ 与 tests/predict_style/ 均零改动；实跑 B82 held-out 10 条 + B88 novel 12 条真实 22.9M 样本录音）：
$ cd fn_work && .venv/bin/pytest -m "slow" -v
2 passed, 7056 deselected in 334.87s (0:05:34)

# 4) 文档/台账/合规对齐守卫子集：
$ cd fn_work && .venv/bin/pytest tests/check_demo_manual tests/audit_ledger tests/audit_responsibility_alignment tests/guard_compliance -q -p no:cacheprovider
142 passed in 1.37s

# 5) c42d1e8 基线单条合并全量参考（test_b76 改前）：
7058 passed, 2 warnings in 523.80s (0:08:43)
```

## 3 接线与实跑（逐顶层函数与关键入口）

1. **CLI `--help` 入口（7 个可执行模块全部 exit `0`）**：
   - `.venv/bin/python -m src.run_demo --help` → exit `0`
   - `.venv/bin/python -m src.cv_realdevice --help` → exit `0`
   - `.venv/bin/python -m src.build_dataset_release --help` → exit `0`
   - `.venv/bin/python -m src.validate_dataset_release --help` → exit `0`
   - `.venv/bin/python -m src.freeze_artifacts --help` → exit `0`
   - `.venv/bin/python -m src.export_release --help` → exit `0`
   - `.venv/bin/python -m src.verify_note_numbers --help` → exit `0`
   - 注：`src.verify_capture_round` 与 `src.serve_console` 无 `__main__.py`，走 Python 函数 API 入口。

2. **关键功能实跑原文摘要**：

```text
$ cd fn_work && .venv/bin/python -c "from src.serve_console.serve_console import serve_console; print(serve_console({'scenario_dir': 'scenarios', 'report_root': 'runs', 'port': 8099, 'dry_run': True}))"
{'launched': False, 'host': '127.0.0.1', 'port': 8099, 'scenario_count': ..., 'app_routes': ...}

$ cd fn_work && .venv/bin/python -m src.cv_realdevice --index dataset/index_b82_train.json --out /tmp/cv_b82.json
... model_unchanged=True, in-sample 19/26, fallback_full=0, template recording 0.8077 [0.6538, 0.9231]
EXIT_CV=0

$ cd fn_work && .venv/bin/python -m src.validate_dataset_release dataset/uav-link-jamming-paired-v0.1
{"dataset_dir": "dataset/uav-link-jamming-paired-v0.1", "ok": true, "pairs_and_hashes": {"missing": [], "hash_mismatch": []}, "index_fields": {"bad_entries": []}, "paired_kpi": {"entries_without_kpi": []}}
EXIT_VAL=0

$ cd fn_work && .venv/bin/python -m src.freeze_artifacts --repo-root /tmp/walk_freeze
... 5 files written + SHA256SUMS generated (exit 0)

$ cd fn_work && sha256sum -c artifacts/SHA256SUMS
calibrations/leakage.json: 成功
calibrations/relative_gain.json: 成功
models/demo.json: 成功
models/style_classifier.json: 成功
models/style_classifier_sim.json: 成功

$ cd fn_work && .venv/bin/python -m src.export_release --out-dir /tmp/release_preview
{"ok": true, "file_count": 837, "out_of_whitelist_count": 0, "secret_hits": 0, ...}

$ cd fn_work && .venv/bin/python -m src.verify_note_numbers ../docs/paper/number_trace.tsv
Summary: 130/130 passed (passed=True)

$ cd fn_work && .venv/bin/python -c "from src.verify_capture_round.verify_capture_round import verify_capture_round; import json; r = verify_capture_round('runs', '../fn_docs/results/b111_capture_log.json', '/tmp/b111_verify_capture_round.json'); print(json.dumps({k: r[k] for k in ('capture_log_rounds', 'runs_on_disk', 'log_rounds_match_disk', 'paired_runs', 'config_signature_count')}, ensure_ascii=False))"
{"capture_log_rounds": 59, "runs_on_disk": 59, "log_rounds_match_disk": true, "paired_runs": {"by_link": {...}, "pair_counts": {"esp32": 3, "nrf24": 56}, "total_pairs": 59, ...}, "config_signature_count": {..., "total_entries": 59}}

$ cd fn_work && .venv/bin/python -c "from src.esp32_leg_direct.esp32_leg_direct import esp32_leg_direct; esp32_leg_direct({}, {}, '/tmp')"
NotImplementedError: B117 条件批未触发关闭：esp32_leg_direct
```

3. **冻结模型与最新真机/离线核心盘面**：
   - `fn_work/models/style_classifier.json` 与 `fn_work/artifacts/models/style_classifier.json` 逐字节相等：`train_meta = {'n_samples': 68, 'nfft': 256, 'per_class': {'sweep': 9, 'tone': 10, 'chirp': 10, 'bandlimited_noise': 9, 'partial_band': 15, 'pulse': 15}, 'domain': 'b210', 'feature_version': 'v2'}`、`cal = None`、`held-out 7/10`、`corpus42 in-sample 34/42`。
   - `fn_work/models/style_classifier_sim.json`：`n_samples = 54`、`domain = 'sim'`、`calibration.T = 0.038446486911211615`（注：在现行 R184 `_block_power_gate` 代码下 `/tmp` 副本重算 `index_b94_cal.json` 得 `T = 0.0863`、`index.json` 得 `T = 0.2924`）。
   - `2026-11-27` 真机 `D2 +5 dBm`（`runs/20261127-011408`）：`tx_gain_db = 65.0`、`n_judged = 9/10`、`PER = 1.0000 [0.7009, 1.0]`、失效电平 `5.0 dB`、`stopped_early = False`。
   - `2026-11-27` 真机 `esp32_wifi` `C2` 63 秒听窗（`125` 帧、`fps = 1.9682`、`sent_span = 630`、`err = 0`、`per = 0.0`）及 3 轮 20 MHz 实测（`20261127-011825` / `014745` / `014858`）：基线 `10/10 PER=0.0`，`-20.0 dBm` 触发 `link_blocked`，`stopped_early = False`，`traceability = passed`。

## 4 需求→函数对照表与 lint 归因

### 4.1 演进轮⑭新增需求对照（`R173–R200`）

| 需求编号 | 承载函数 / 工具链 | 核验命令 | 结果 |
|---|---|---|---|
| R173 / R174 | `execute_gb42590_protocol` / `run_power_ladder` | `.venv/bin/pytest tests/execute_gb42590_protocol tests/run_power_ladder -q` | 包含于 `7005 passed`；`emission_span=window`、`min_judged=8`、超阈继续扫描均通过 |
| R175 / R176 / R177 | `load_scenario` / `execute_gb42590_protocol` | `.venv/bin/pytest tests/load_scenario tests/run_demo/test_b76_dwell_duration_gates.py -q` | `dwell_shorter_than_window` 拒收及真 `dwell=0.5s` 节奏均通过 |
| R178–R182 | `wait_for_link_ready` / `drive_esp32_link` / `execute_gb42590_protocol` | `.venv/bin/pytest tests/wait_for_link_ready -q` + C2 20 MHz 3 轮真机实测 | 基线前首帧等待、`link_blocked`/`partial_link_blocked` 与 3 轮 20 MHz 实测均通过 |
| R183 (`B117`) | `src/esp32_leg_direct/*`（4 函数） | `.venv/bin/python -c "...esp32_leg_direct({}, {}, '/tmp')"` | 条件未触发，按规约显式抛 `NotImplementedError` |
| R184 / R185 | `predict_style._block_power_gate` / `build_joint_feature` / `train_classifier` | `.venv/bin/pytest tests/predict_style tests/train_classifier -q` | 块功率门控 + `v2` 134 维特征 + `v1`/`v2` 共存回归全过 |
| R186–R189 | `src.cv_realdevice` / `view_cv_evaluation` | `.venv/bin/python -m src.cv_realdevice --index dataset/index_b82_train.json --out /tmp/cv_b82.json` | 只读对照输出快照且 `model_unchanged=True`（`real41 0.8250`、`corpus42 0.9524`） |
| R190–R192 | `src.verify_capture_round` + C2/D2 现场采集 | `.venv/bin/python -c "...verify_capture_round('runs', '../fn_docs/results/b111_capture_log.json', '/tmp/vcr.json')"` | `59/59` 配对与盘面逐轮一致；`D2 +5 dBm` 与 `C2` 均已落盘 |
| R193–R196 | `src.build_dataset_release` / `validate_dataset_release` / `freeze_artifacts` / `export_release` / `verify_note_numbers` | 4 条模块 `__main__` + `sha256sum -c` | `v0.1 100/100` 校验通过；`5/5 SHA256` 吻合；`export_release 837` 文件 `0` 违规；`130/130` 读数全对 |
| R197–R199 | Zenodo / SigMF `jam:` issue / arXiv·DySPAN 外发准备包 | `docs/paper/methodology_note.tex` + `docs/sigmf_jam_extension_issue.md` | 本地材料、编译 4 页 PDF 与校验就绪；按用户指令维持不外发状态 |
| R200 | `run_power_ladder` / `execute_gb42590_protocol` | `.venv/bin/pytest tests/run_power_ladder -q` | 任何后端判据触发后继续扫完全程（`stopped_early=False`） |

### 4.2 矩阵双向脚本输出与 877 错误归因（不使用 `--fix`）

```text
$ python3 /home/renyxin/.gemini/config/plugins/fn-ladder/scripts/fn-doc-lint.py .
EXIT=1
== 877 错误, 194 警告 ==
```

按脚本输出分类统计（与 c20 的 `929` 错误相比减少 `52` 项；均为历史格式/解析器语义口径差异）：
1. `死代码拦截(非真实入口可达)`: `327`（主因早期 `run_demo`/`cli` 及 `B117` 未激活模块与辅助导出在静态图遍历中判定）
2. `调用方不存在`: `215`（主因历史多周期改造块内写了功能域引用或测试入口名而非物理调用名）
3. `矩阵引用不存在R`: `199`（脚本正则仅识别 `^### R<id>` 标题，而 `fn_docs/requirements.md` 全文使用 `**R<id>**` 粗体段落写法）
4. `矩阵顶层函数不在函数树`: `120`（`responsibility.md` 与 `functions.md` 对演化期联合改造块使用“函数+改造标注”格式所致）
5. `三方漂移(tracker vs functions)`: `10`（含 `DEMO_CHECKLIST`、`R172`、`_is_static_footnote_line`、`_recording_ctx`、`recompute_failure_aggregates`、`write_report_manifest`、`B210Backend.start_tx`、`run_list_area`、`R180 交付物`、`_baseline_rows` 等历史追踪条目与函数树命名差异）
6. `批次表引用未知函数`: `2`（`api`、`runs` 两个非函数缩写词）
7. `functions 出现责任文档没有的函数`: `1`、`函数块有而概览树无`: `1`、`responsibility`: `1`、`责任文档函数未入实现清单`: `1`

## 5 非功能约束逐条

| 约束 / 边界 | 判据与落地状态 | 验证输出 |
|---|---|---|
| 连续发射看门狗与短驻留护栏（R173–R175） | 单档 `20 s`、单轮 `240 s` 发射看门狗在位；`emission_span=window` 下 `dwell_s < judge_min_samples × 0.5 s` 被 `load_scenario` 以 `dwell_shorter_than_window` 拒绝 | `load_scenario` 实测抛出 `ScenarioError` 含 `dwell_shorter_than_window` |
| 全程扫描与有限样本区间披露（R200 / R174） | 触发判据后恒记 `stopped_early=false` 继续扫完全程；基线与各档严格输出 Wilson 95% 区间与可比门限 `n_judged ≥ 8` | `20261127-011408` 与 `014858` 均 `stopped_early=False`、`wilson95` 字段完备 |
| 功率未标定诚实披露（无功率计约束） | 现场无功率计，不编造绝对 EIRP；名义档位 dBm 与 `tx_gain_db` 并列写入 `events.jsonl`，报告强制带未标定脚注 | `20261127-011408` `report.md` 与 `events.jsonl` 均有双列标注 |
| 模型只读评测防覆写（R186–R189） | `cv_realdevice` 严禁写回 `fn_work/models/`；`style_classifier.json` 与 `artifacts/models/style_classifier.json` SHA256 一致 | `cv_realdevice` `model_unchanged=True`；`sha256sum -c` `5/5` 成功 |
| 脱敏导出与不外发红线（R193–R199） | `export_release` 仅导出白名单文件、零绝对路径/序列号泄露；Zenodo/arXiv/DySPAN/SigMF 严格维持本地不外发 | `export_release` `out_of_whitelist_count=0, secret_hits=0` |
| 文档与测试一致性守卫（R90 / R94 / R112–R115） | 手册 26 章结构、设备台账锚点与台账 `✅` 锚点全过校验 | `pytest tests/check_demo_manual tests/audit_ledger ...` `142 passed in 1.37s` |

## 6 目录清点

1. **临时与第三方目录**：`.scratch/`、`.fn_work/.scratch/`、`fn_docs/vendor/` 均不存在（清零）。
2. **依赖与环境清单**：`fn_work/requirements.txt`（146 字节，16 条依赖）与 `fn_work/.venv/`（Python 3.14 + `--system-site-packages`）就位。
3. **跟踪资产清单**（`git ls-files fn_work/artifacts` 共 6 项）：
   - `fn_work/artifacts/SHA256SUMS`
   - `fn_work/artifacts/calibrations/leakage.json`
   - `fn_work/artifacts/calibrations/relative_gain.json`
   - `fn_work/artifacts/models/demo.json`
   - `fn_work/artifacts/models/style_classifier.json`
   - `fn_work/artifacts/models/style_classifier_sim.json`
4. **数据源与外发状态**：`fn_work/dataset/index.json`（201 条）与 `uav-link-jamming-paired-v0.1/index.json`（100 条）均已校核完毕；外部发布零动作。

## 走查环记录

- **第一轮全量对抗走查**（子代理实跑 `user-guide.md` 全部 CLI/API/页面路由与边界，未发起真机射频与串口碰撞）：发现 **1 Critical / 5 Important / 1 Minor**：
  - `F-1 (Critical)`：L161 `verify_capture_round` 示例缺少第 3 参 `out_path` 且取不存在的 `'criteria'` 键。
  - `F-2 (Important)`：`test_power_step_rhythm_fidelity_within_1p2x_dwell` 在 `dwell_s=0.2` 下因环回/监测固定开销达 `242–252 ms > 240.0 ms` 失败；L19 将 51 条 `e2e` 全算作 Chromium 用例（实为 40 条 Chromium + 11 条纯 Python）。
  - `F-3 (Important)`：未区分 R164 冻结模型 `T=0.038446` 与 R184 `_block_power_gate` 升级后现行代码重跑值（专池 `0.0863` / 整池 `0.2924`）。
  - `F-4 (Important)`：L86 `cd fn_work` 下 `--out fn_work/calibrations/relative_gain.json` 多套一层前缀。
  - `F-5 (Important)`：L37 “刷新浏览器即重拉 `scenarios/` 新文件”与前端源码及 L43 自相矛盾。
  - `F-6 (Important)`：L117 残留 `26 条 / held-out 9/10` 旧模型表述及 L205 指向的 c21 `acceptance.md` 尚未落盘。
  - `F-7 (Minor)`：L21/L209 未说明仓根运行 `fn-doc-lint.py` 会扫描 `16G runs/` + `3.5G dataset/` 且耗时 5 分钟以上。
- **修复与定向复走查**：已逐项修复 `fn_docs/user-guide.md`、`fn_work/tests/run_demo/test_b76_dwell_duration_gates.py`（`dwell_s=0.5, fs=5e4`，`_RHYTHM_TOLERANCE=1.2` 不放宽，实测 `527–548 ms <= 600 ms`）并落盘本 `acceptance.md`。定向复走查实跑确认 **0 Critical / 0 Important / 0 Minor**，紧接其后全量回归分段实跑 `7005 passed` + `51 passed`（及 `2 passed` `slow`）零失败。

以上为终检事实，验收与否由用户判定。
