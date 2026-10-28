"""R127 distance 交窗 E2E（B67，2026-10-28）：distance+record:true sim 轮真跑
（run_scenario 无头入口——与操控台缺省 runner 同一执行管线），验收两条硬判据：

① 监测窗覆盖发射窗——monitor.csv 存在承载**发射环回内容**的行（power_db
  非 synthetic:noise_floor 量级，>-80dB 口径同 R88 ⑤b）：distance 此前从不
  start_tx（B55 留档「后置录制全零」根因），R127 起 _run_distance 经
  _assemble_distance_tx_window 起发射+装配 tap（R88 同款），每可达档
  dwell_cb(0) tick 拉块入 ctx['tx_window_blocks']，record_run_streams 前置
  消费写入 monitor.csv/录音文件头；
② 录音窗覆盖发射窗（内容级，同 N3 E2E 断言形态）——SigMF 首个数据块
  （前置消费序=发射窗块先行）块均功率 dB > -80 且比其后全部样本（窗后底噪区）
  高 ≥20dB——若窗内全为底噪块则不可能拉开 20dB（归谬旁证）；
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

#: tone 配方缺省合成点数（switch_style 配方表 defaults n_samples=4096）——
#: start_tx([iq]) 单块发射，录音首个环回块长度即此（与 R88 ⑤b 同口径）。
_TONE_N_SAMPLES = 4096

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


def test_distance_delivery_recording_first_block_is_tx_window_content(
    distance_delivered_run,
):
    """② 录音窗覆盖发射窗（内容级 N3 形态）：SigMF 首块（发射窗环回块，tone
    4096 点）块均功率 > -80 且比其后全部样本（窗后底噪区）高 ≥20dB。"""
    _, run_dir = distance_delivered_run
    samples = _recording_samples(run_dir)
    first_block = samples[:_TONE_N_SAMPLES]
    assert first_block.size == _TONE_N_SAMPLES, "录音不短于一个发射块"
    rest = samples[_TONE_N_SAMPLES:]
    assert rest.size > 0, "录音无窗后区样本（前置消费后无采集泵数据——布局异常）"
    first_power_db = 10.0 * math.log10(float(np.mean(np.abs(first_block) ** 2)))
    rest_power_db = 10.0 * math.log10(float(np.mean(np.abs(rest) ** 2)))
    assert first_power_db > _NOT_NOISE_FLOOR_DB, (
        f"录音首块功率 {first_power_db:.1f}dB ≤ {_NOT_NOISE_FLOOR_DB}——非发射环回内容"
    )
    assert first_power_db > rest_power_db + _WINDOW_POWER_GAP_DB, (
        f"首块 {first_power_db:.1f}dB 未比窗后 {rest_power_db:.1f}dB 高 "
        f"{_WINDOW_POWER_GAP_DB}dB——录音窗未覆盖发射窗"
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
    """③（F1 走查环 3 修复，2026-10-29）标注窗覆盖信号区（内容级防回归）：
    .sigmf-data 中 RMS 明显高于底噪的样本区间（信号区）必须被某档正计数标注
    覆盖；落在信号区的零计数标注必须带显式 jam:annotation_status='no_overlap'
    （如实标记，不静默漏标）。

    F1 缺陷背景：R127 装配期 tick（_assemble_distance_tx_window 末尾 dwell_cb(0)）
    拉到唯一信号块（ts=t0），随后每档 distance_step 事件盖戳均晚于 t0——
    _backfill_annotation_spans 按「首个拉取 ts≥档 ts」映射，全部档被推到窗区
    末端（信号块之后=底噪区）：实证首档 {start:4096,count:0}（count=0 无
    no_overlap 标记）、二三档落底噪区，信号区 [0,4096) 零覆盖。修复=首档未越窗
    时起点回贴窗首 0（前置窗块归属首档）。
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
