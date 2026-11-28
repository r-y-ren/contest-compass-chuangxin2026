"""record_max_blocks 采集护栏 e2e（R130 方案①，B71）：录音长度真控制量=采集泵
块上限（b210 缺省 1000 块×65536 样本=65.5M 恒超训练帧上限 33.5M——在库两段
65.4M 真机录音即此形态）；场景键透传 max_monitor_blocks，sim 真跑断言录音样本
数被钳在块预算内、非法值发射前 ValueError（run 层二道防线）。"""
import json
import os

from src.run_demo.run_demo import run_scenario

_BASE = {
    "style": "tone",
    "fs": 1.0e6,
    "freq_hz": 2.4e9,
    "power_dbm": -10.0,
    "duration_s": 0.005,
    "backend": "sim",
    "judge_per_threshold": 0.10,
    "scenario_type": "gb42590",
    "judge_min_samples": 2,
    "dwell_s": 0.1,
    "baseline_samples": 10,
    "record": True,
    "bands": [[2400.0, 2483.5]],
    "shielded_box": True,
    "dut_scope": "self_built",
}


def _num_samples(run_dir: str) -> int:
    rec = os.path.join(run_dir, "recordings")
    metas = sorted(n for n in os.listdir(rec) if n.endswith(".sigmf-meta"))
    assert metas, "recordings/ 无 .sigmf-meta"
    with open(os.path.join(rec, metas[0]), encoding="utf-8") as fh:
        return json.load(fh)["global"]["core:num_samples"]


def test_record_max_blocks_caps_recording(tmp_path):
    out = run_scenario(dict(_BASE, record_max_blocks=2), out_root=str(tmp_path))
    assert out["status"] == "completed" and out["exit_code"] == 0
    n = _num_samples(out["run_dir"])
    assert 0 < n <= 2 * 4096, n  # sim 块 4096 样本级：2 块预算钳住录音
    # 同时 monitor_stats.jsonl 不被录音 2 块上限强截，仍可保留全过程谱块
    stats_path = os.path.join(out["run_dir"], "monitor_stats.jsonl")
    assert os.path.isfile(stats_path)
    with open(stats_path, encoding="utf-8") as fh:
        assert sum(1 for line in fh if line.strip()) >= 2


def test_record_max_blocks_rejected_before_firing(tmp_path):
    """非法值 → validation_failed/exit_code 2（R109 atten_db 越界同款口径：
    装载/发射前防线把 ValueError 收进结果，不上抛）。"""
    for bad in (0, -1, True, 2.5):
        result = run_scenario(dict(_BASE, record_max_blocks=bad), out_root=str(tmp_path))
        assert result["exit_code"] == 2, (bad, result)
