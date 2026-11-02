"""R127 distance 交窗 E2E（B67，2026-10-28）：distance+record:true sim 轮真跑
（run_scenario 无头入口——与操控台缺省 runner 同一执行管线），验收两条硬判据：

① 监测窗覆盖发射窗——monitor.csv 存在承载**发射环回内容**的行（power_db
  非 synthetic:noise_floor 量级，>-80dB 口径同 R88 ⑤b）：distance 此前从不
  start_tx（B55 留档「后置录制全零」根因），R127 起 _run_distance 经
  _assemble_distance_tx_window 装配 tap（R88 同款），每可达档 dwell_cb(0)
  tick 拉块入 ctx['tx_window_blocks']，record_run_streams 前置消费写入
  monitor.csv/录音文件头；
② 录音窗覆盖发射窗（内容级；域三十一 R137 新语义改写：每可达档一段信号块
  ——两可达档=录音内两段环回块，块长=n_samples）——功率分割定位信号区后
  **逐档切片断言**（每档块均功率 > -80 且比窗内底噪集高 ≥20dB，参照
  sim_delivery ⑤b 改写手法）：旧前提（装配期单块 4096、首块 vs 其后全部
  样本）随 R137 每档重发作废——其后各档同为信号块，"其余"不再纯底噪；
③（F1 走查环 3 修复，2026-10-29）标注窗覆盖信号区——.sigmf-data 中 RMS
  高于底噪的样本区间被某档正计数标注覆盖 >90%、零计数标注落信号区必带
  no_overlap（防「首档定位推到窗区末端、信号区零覆盖」回归）。

另断 distance_step 事件在位（R108 档事件语义不破）与录音非空（AI 数据面）。
既有 R88 判据用例（tests/run_demo/test_sim_delivery_record_true.py）与
`pytest -k "sim_delivery or distance"` 全绿由全量回归承载。
"""
import json
import math
import os

import numpy as np
import pytest

from src.run_demo.run_demo import run_scenario

#: distance 交窗场景（record:true + sim + tone——distances 两点均在可达域
#: l0_db=30：1m→30dB、3m→39.5dB，衰减器粗 30+细 20=50dB 顶）。
_DISTANCE_SCENARIO = {
    "style": "tone",
    "fs": 1.0e6,
    "freq_hz": 2.4e9,
    "power_dbm": -10.0,
    "duration_s": 0.005,
    "backend": "sim",
    "scenario_type": "distance",
    "distances": [1.0, 3.0],
    "model_params": {"d0_m": 1.0, "l0_db": 30.0, "n": 2.0, "x_sigma": 0.0},
    "judge_min_samples": 2,
    "record": True,
    "bands": [[2400.0, 2483.5]],
    "shielded_box": True,
    "dut_scope": "self_built",
}

#: 场景可达档数（distances 两点均可达——每档恰一段环回块，域三十一 R137）。
_DISTANCE_RUNGS = 2

#: tone 每档发射块样本数（域三十一：R138 接线注入 round(duration_s=0.005×
#: fs=1e6)=5000，覆盖配方缺省 4096；R137 每档重发——该块每可达档经档循环
#: start_tx 重发一次，录音内每档一段环回块）。
_TONE_N_SAMPLES = 5000

#: 底噪判据阈（dB，R88 ⑤b 同款）：sim 静默态底噪 -110dBm 级（样本域 ≈ -140dB），
#: 块均功率 > -80 即非纯底噪。
_NOT_NOISE_FLOOR_DB = -80.0

#: 窗内外功率分离阈（dB）：发射环回内容对底噪的最低可辨间隔。
_WINDOW_POWER_GAP_DB = 20.0


@pytest.fixture(scope="module")
def distance_delivered_run(tmp_path_factory):
    """真跑一次 distance+record:true sim 场景（模块级复用），返回 (root, run_dir)。"""
    root = tmp_path_factory.mktemp("distance_delivery")
    result = run_scenario(dict(_DISTANCE_SCENARIO), out_root=str(root))
    assert result["status"] == "completed" and result["exit_code"] == 0
    return str(root), result["run_dir"]


def _recording_samples(run_dir):
    """SigMF data → complex64 全量样本（cf32_le 小端直读，与 meta datatype 同口径）。"""
    rec_dir = os.path.join(run_dir, "recordings")
    metas = sorted(n for n in os.listdir(rec_dir) if n.endswith(".sigmf-meta"))
    assert metas, "recordings/ 无 .sigmf-meta（录制未落盘）"
    data_path = os.path.join(rec_dir, metas[0][: -len(".sigmf-meta")] + ".sigmf-data")
    samples = np.fromfile(data_path, dtype=np.complex64)
    assert samples.size > 0
    return samples


def test_distance_delivery_monitor_rows_carry_tx_loopback(distance_delivered_run):
    """① 监测窗覆盖发射窗：monitor.csv 存在 power_db > -80 的行（发射环回内容
    在窗——旧口径 distance 全程静默、监测行只有底噪量级，作废）。"""
    _, run_dir = distance_delivered_run
    with open(os.path.join(run_dir, "monitor.csv"), newline="", encoding="utf-8") as fh:
        header = fh.readline()
        assert header.startswith("timestamp_ms")
        rows = [line for line in fh if line.strip()]
    assert rows, "monitor.csv 无数据行（采集路未兑现）"
    max_power = max(float(line.split(",")[2]) for line in rows)
    assert max_power > _NOT_NOISE_FLOOR_DB, (
        f"monitor.csv 最大功率 {max_power:.1f}dB ≤ {_NOT_NOISE_FLOOR_DB}——"
        "全部底噪量级（tap 未装配/未起发射/前置消费未生效）"
    )


def _signal_block_segments(samples, grid: int = 256):
    """按功率分割定位信号区（域三十一 R137 新语义：每可达档一段环回块）。

    底噪块 -110dBm（样本均功率 ≈ -140dB）与发射环回块（0dB 量级）相差百
    dB——按 256 样本格点均值取阈 _NOT_NOISE_FLOOR_DB（-80dB）划界稳健（边界
    格点混入 ≥2 个信号样本即过阈，分割边界容差 ±2 格）。返回 [(start, end),
    ...]（样本域左闭右开，升序；sim_delivery ⑤b 同款手法）。
    """
    n_cells = samples.size // grid
    profile = (
        (np.abs(samples[: n_cells * grid]) ** 2)
        .reshape(n_cells, grid)
        .mean(axis=1)
    )
    high = profile > 10.0 ** (_NOT_NOISE_FLOOR_DB / 10.0)
    segments: list = []
    start = None
    for index, is_high in enumerate(high):
        if is_high and start is None:
            start = index
        elif not is_high and start is not None:
            segments.append((start * grid, index * grid))
            start = None
    if start is not None:
        segments.append((start * grid, n_cells * grid))
    return segments


def test_distance_delivery_recording_blocks_are_per_rung_tx_windows(
    distance_delivered_run,
):
    """② 录音窗覆盖发射窗（内容级；域三十一 R137 新语义改写：每可达档一段
    信号块，逐档切片断言——旧口径「首块 4096 vs 其后全部样本」随每档重发作废：
    其后各档同为信号块，"其余"不再纯底噪）：

    - 功率分割定位信号区：恰一段连续信号区（distance 档间 tick dwell=0 无
      档间底噪拉取——两档环回块相邻拼接，与 gb ⑤b 六块间底噪形态不同，如实
      断言相邻形态），总长=档数×n_samples（2×5000，格点容差 ±512）；
    - 逐档切片（信号区起点起每 n_samples 一块=该档 start_tx 环回块）：每档
      块均功率 > -80 且比窗内底噪集（装配期 I-1 tick 底噪头+窗尾底噪）高
      ≥20dB——若窗内全为底噪块则不可能拉开 20dB（归谬旁证沿承）；
    - 信号区起点 > 0：装配期保底 tick（I-1）在 R137 零发射装配下拉到的是
      静默态底噪块（头部底噪段=该 tick 内容——窗口内容非空不变式如实注记）。
    """
    _, run_dir = distance_delivered_run
    samples = _recording_samples(run_dir)
    segments = _signal_block_segments(samples)
    assert segments, "录音无信号区（发射环回未入带——前置消费失效）"
    assert len(segments) == 1, (
        f"信号区 {len(segments)} 段 ≠ 1（两档环回块应相邻拼接为一连续区——"
        "档间出现底噪段=档块缺失或错位）"
    )
    region_start, region_end = segments[0]
    assert region_start > 0, (
        "信号区起点为 0——装配期 I-1 tick 底噪头缺失（零发射装配下保底 tick "
        "应先拉到静默态底噪块）"
    )
    total_signal = region_end - region_start
    expected_total = _DISTANCE_RUNGS * _TONE_N_SAMPLES
    assert expected_total - 512 <= total_signal <= expected_total + 512, (
        f"信号区总长 {total_signal} ≠ 档数×块长 {expected_total}±512"
        "（每档恰一块 n_samples 失守）"
    )
    # 窗内底噪集=信号区外全体样本（I-1 tick 底噪头+窗尾底噪）
    mask = np.ones(samples.size, dtype=bool)
    mask[region_start:region_end] = False
    noise = samples[mask]
    assert noise.size > 0, "信号区外无底噪样本（窗内底噪对照段缺失）"
    noise_power_db = 10.0 * math.log10(float(np.mean(np.abs(noise) ** 2)))
    for index in range(_DISTANCE_RUNGS):
        block = samples[
            region_start + index * _TONE_N_SAMPLES : region_start + (index + 1) * _TONE_N_SAMPLES
        ]
        assert block.size == _TONE_N_SAMPLES, "信号区短于档数×块长（切片越界）"
        block_power_db = 10.0 * math.log10(float(np.mean(np.abs(block) ** 2)))
        assert block_power_db > _NOT_NOISE_FLOOR_DB, (
            f"第 {index} 档环回块功率 {block_power_db:.1f}dB ≤ "
            f"{_NOT_NOISE_FLOOR_DB}——非发射环回内容（该档未发射/tick 未拉到）"
        )
        assert block_power_db > noise_power_db + _WINDOW_POWER_GAP_DB, (
            f"第 {index} 档环回块 {block_power_db:.1f}dB 未高出窗内底噪 "
            f"{noise_power_db:.1f}dB 超过 {_WINDOW_POWER_GAP_DB}dB"
            "——录音窗未覆盖该档发射窗"
        )


def test_distance_delivery_distance_steps_and_recording_nonempty(distance_delivered_run):
    """配套：distance_step 事件在位（R108 档语义不破）+ 录音 data 非零字节。"""
    _, run_dir = distance_delivered_run
    with open(os.path.join(run_dir, "events.jsonl"), encoding="utf-8") as fh:
        events = [json.loads(line) for line in fh if line.strip()]
    steps = [e for e in events if e.get("type") == "distance_step"]
    assert len(steps) == 2, f"distance_step 事件 {len(steps)} 条（场景两点均可达，应 2）"
    rec_dir = os.path.join(run_dir, "recordings")
    data_files = [n for n in os.listdir(rec_dir) if n.endswith(".sigmf-data")]
    assert data_files and any(
        os.path.getsize(os.path.join(rec_dir, n)) > 0 for n in data_files
    ), "录音 data 文件缺失或全零字节"


def test_distance_delivery_annotations_cover_signal_region(distance_delivered_run):
    """③（F1 走查环 3 修复，2026-10-29；域三十一 R137 新语义改写注记）标注窗
    覆盖信号区（内容级防回归）：.sigmf-data 中 RMS 明显高于底噪的样本区间
    （信号区）必须被某档正计数标注覆盖；落在信号区的零计数标注必须带显式
    jam:annotation_status='no_overlap'（如实标记，不静默漏标）——断言形态
    不变（R137 下信号区=两档相邻环回块拼接，同一覆盖判据逐段适用，强度不降）。

    F1 缺陷背景：R127 装配期 tick（_assemble_distance_tx_window 末尾
    dwell_cb(0)）拉到唯一信号块（ts=t0），随后每档 distance_step 事件盖戳均
    晚于 t0——_backfill_annotation_spans 按「首个拉取 ts≥档 ts」映射，全部档
    被推到窗区末端（信号块之后=底噪区）：实证首档 {start:4096,count:0}（count=0
    无 no_overlap 标记）、二三档落底噪区，信号区 [0,4096) 零覆盖。修复=首档
    未越窗时起点回贴窗首 0（前置窗块归属首档）。R137 每档重发后布局：装配期
    tick 拉到底噪头（1024 样本）、各档信号块由各档 tick（该档 start_tx 之后）
    拉取——首档回贴=标注覆盖「底噪头+首档块」（实测 start=0 count=6024）、
    次档标注恰为次档块（6024..11024），块与档对齐。
    """
    _, run_dir = distance_delivered_run
    samples = _recording_samples(run_dir)
    with open(
        os.path.join(
            run_dir,
            "recordings",
            sorted(n for n in os.listdir(os.path.join(run_dir, "recordings"))
                   if n.endswith(".sigmf-meta"))[0],
        ),
        encoding="utf-8",
    ) as fh:
        meta = json.load(fh)

    # 信号区判定（内容级，不硬编码块长）：逐 256 样本滑窗 RMS，> -80dB 即信号
    # （sim 环回 ~0dB vs 底噪 ~-140dB，量级分隔充分——_NOT_NOISE_FLOOR_DB 同阈）。
    win = 256
    n_wins = samples.size // win
    assert n_wins > 0, "录音不足一个判定窗"
    win_db = np.array(
        [
            10.0
            * math.log10(
                float(np.mean(np.abs(samples[i * win : (i + 1) * win]) ** 2)) + 1e-30
            )
            for i in range(n_wins)
        ]
    )
    signal_mask = win_db > _NOT_NOISE_FLOOR_DB
    assert signal_mask.any(), "录音无信号区样本（发射环回未入带——前置消费失效）"
    # 连续信号区（滑窗域）→ 样本区间清单 [lo, hi)。
    edges = np.where(np.diff(signal_mask.astype(np.int8)) != 0)[0] + 1
    starts_idx = np.concatenate(([0], edges))
    ends_idx = np.concatenate((edges, [n_wins]))
    signal_spans = [
        (int(s) * win, int(e) * win) for s, e in zip(starts_idx, ends_idx) if signal_mask[s]
    ]
    # 断言：每个信号区样本区间被某档正计数标注覆盖 >90%；零计数标注起点落信号区
    # 必须带显式 no_overlap（F1 静默漏标防回归）。
    covered = np.zeros(samples.size, dtype=bool)
    for ann in meta["annotations"]:
        start = ann["core:sample_start"]
        count = ann["core:sample_count"]
        if count <= 0:
            for lo, hi in signal_spans:
                assert not (lo <= start < hi) or ann.get("jam:annotation_status") == "no_overlap", (
                    f"零计数标注起点 {start} 落信号区 [{lo},{hi}) 但无 no_overlap 标记"
                    "（F1：静默漏标）"
                )
            continue
        covered[start : start + count] = True
    for lo, hi in signal_spans:
        coverage = float(np.count_nonzero(covered[lo:hi])) / (hi - lo)
        assert coverage > 0.9, (
            f"信号区 [{lo},{hi}) 标注覆盖率仅 {coverage:.0%}（>90% 达标线）"
            "——F1 首档回贴修复未生效（标注窗落底噪区）"
        )
