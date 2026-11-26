"""B76 批间门生产路径 E2E 测试族（域三十一 R138 语义修复 + R137 非功能节奏保真）。

F1（R138 新语义，堵假绿结构的生产路径 E2E）：normalize_scenario 不再缺省注入
duration_s=1.0——无 duration_s 键的场景 yaml 经 load_scenario（validate→guard→
normalize）装载后键不在，发射时长回落**编排层 dwell_s 满档**（resolve_tx_n_samples
三档第三档）。修复前装载链恒显式 duration_s=1.0 顶住第二档，dwell 档生产路径
死码（内置场景每档波形恒 1e6 样本而非 round(dwell×fs)）。

锚=events.jsonl 的 protocol_start 事件 n_samples（组2 实测锚：合成 meta 实际
点数非配方缺省）——dwell_s=0.5/fs=1e6 断言 500000；dwell_s=2.0 同法断言
2000000（修复前 dwell>1.0 档覆盖缺口闭合证据）。

F3（域三十一 R137 非功能·阶梯节奏保真）：gb sim 轮真 dwell sleep 路径
（dwell_s=0.5、fs=5e4——与真实场景 500ms 驻留同构且每档样本 n=round(0.5×5e4)=2.5e4，
规避 0.2s 过短驻留下固定环回/监测切片 ~45ms 开销占满 1.2× 裕量的偶发超时），读
events.jsonl 的 power_step 事件 ts（append_event 主机单调毫秒权威盖戳），
断言相邻 power_step 间隔 max ≤1.2×dwell_s×1000 ms（即 ≤600ms）——run_power_ladder
每档「下发→重发→power_step 事件→dwell（tap 装配时 dwell_cb 切片睡眠合计≈dwell；
纯睡眠 time.sleep(dwell)）→判据」，实测间隔 527–548ms（≈1.096×dwell），1.2 倍
余量稳固（口径实测：dwell=0.05/fs=1e6 时环回泵变换随 dwell×fs 线性膨胀至
≈0.8×dwell、间隔达 1.8×dwell——波形变换 CPU 开销非节奏失真，故取小 fs+0.5s
实测驻留隔离测量节奏保真本体）。
"""
from __future__ import annotations

import json
import os

import pytest

from src.load_scenario.load_scenario import load_scenario
from src.run_demo.run_demo import run_scenario

#: 无 duration_s 键的基线场景模板（F1 主体：dwell_s=0.5 → n_samples=5e5；
#: 红线信封键齐备——bands/shielded_box/dut_scope；执行信封键走 schema 白名单）。
_BASE_YAML_TEMPLATE = """\
style: tone
fs: 1000000
freq_hz: 2440000000
power_dbm: -10
backend: sim
judge_per_threshold: 0.10
scenario_type: gb42590
judge_min_samples: 2
dwell_s: {dwell_s}
baseline_samples: 10
bands:
  - [2400, 2483.5]
shielded_box: true
dut_scope: self_built
"""


def _write_scenario_yaml(tmp_path, dwell_s: float) -> str:
    """按模板落 yaml（无 duration_s 键，dwell_s 注入参数化值）。"""
    path = tmp_path / f"scenario_dwell_{dwell_s}.yaml"
    path.write_text(
        _BASE_YAML_TEMPLATE.format(dwell_s=dwell_s), encoding="utf-8"
    )
    return str(path)


def _events_of(run_dir) -> list:
    """events.jsonl 逐行读回（append_event 严格 JSON，行可信）。"""
    with open(os.path.join(run_dir, "events.jsonl"), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _protocol_start_n_samples(run_dir) -> int:
    """发射时长锚：protocol_start 事件 n_samples（合成 meta 实际点数）。"""
    starts = [
        e for e in _events_of(run_dir) if e.get("type") == "protocol_start"
    ]
    assert starts, "protocol_start 事件缺失（场景执行异常）"
    n_samples = starts[0]["n_samples"]
    assert isinstance(n_samples, int), f"n_samples 非 int: {n_samples!r}"
    return n_samples


@pytest.mark.parametrize(
    ("dwell_s", "expected_n"),
    [(0.5, 500_000), (2.0, 2_000_000)],
)
def test_no_duration_yaml_dwell_full_window_e2e(tmp_path, dwell_s, expected_n):
    """F1 生产路径 E2E（域三十一 R138 新语义）：无 duration_s 键的 yaml 经
    load_scenario→run_scenario 真 sim 轮，protocol_start n_samples==round(dwell_s×fs)
    ——dwell 满档缺省在生产链可达（dwell=0.5→5e5；dwell=2.0→2e6 覆盖缺口闭合，
    修复前两档均恒 1.0×fs=1e6）。"""
    scenario = load_scenario(_write_scenario_yaml(tmp_path, dwell_s))
    # 装载链新语义：duration_s 键不在不写（缺省归编排层 dwell_s 满档）。
    assert "duration_s" not in scenario
    assert scenario["dwell_s"] == dwell_s

    out_root = tmp_path / f"run_dwell_{dwell_s}"
    out_root.mkdir()
    result = run_scenario(dict(scenario), out_root=str(out_root))
    assert result["status"] == "completed", (result["status"], result.get("summary"))
    assert result["exit_code"] == 0
    n_samples = _protocol_start_n_samples(result["run_dir"])
    assert n_samples == expected_n, (
        f"dwell_s={dwell_s} 满档波形 {n_samples} != round({dwell_s}×1e6)="
        f"{expected_n}（缺省未回落 dwell 档——R138 新语义未在生产链生效）"
    )


#: F3 节奏保真场景（dwell_s=0.5/fs=5e4——真实 500ms 驻留节奏且 n=2.5e4 可控；
#: 直接 dict 走 run_scenario 内置 validate→guard→normalize 同链，同样不携
#: duration_s/n_samples——发射长度同走 dwell 满档；freq_offset_hz=5e3 显式，
#: 小 fs 场景须显式给小频偏防撞 fs/2 域界）。
_RHYTHM_SCENARIO = {
    "style": "tone",
    "fs": 5.0e4,
    "freq_hz": 2.4e9,
    "freq_offset_hz": 5.0e3,
    "power_dbm": -10.0,
    "backend": "sim",
    "judge_per_threshold": 0.10,
    "scenario_type": "gb42590",
    "judge_min_samples": 2,
    "dwell_s": 0.5,
    "baseline_samples": 10,
    "bands": [[2400.0, 2483.5]],
    "shielded_box": True,
    "dut_scope": "self_built",
}

#: GB 缺省阶梯档数（link−5 起、5dB 步、0dBm 红线内：−25…0 共 6 档）。
_EXPECTED_RUNGS = 6

#: 节奏保真余量（域三十一 R137 非功能）：相邻 power_step 间隔上限=1.2×dwell。
_RHYTHM_TOLERANCE = 1.2


def test_power_step_rhythm_fidelity_within_1p2x_dwell(tmp_path):
    """F3 阶梯节奏保真（域三十一 R137 非功能）：真 dwell sleep 路径（sim 轮
    dwell_cb 切片睡眠合计≈dwell，每档重发 send 为 sim 环回登记瞬时）跑
    run_scenario，events.jsonl 相邻 power_step 事件 ts（主机单调毫秒）间隔
    max ≤1.2×dwell_s×1000 ms——阶梯驻留节奏按场景 dwell 保真（每档间隔≈
    dwell+ε；过冲即节奏失真，如整段 6 档被压缩成瞬时/被放大成倍）。

    实测口径：间隔 527–548ms（dwell=500ms+环回泵/判据≈27–48ms，1.096×dwell ≤ 1.2×dwell）；下界旁证 ≥0.5×dwell 防 dwell 睡眠被整体跳过。"""
    out_root = tmp_path / "rhythm_run"
    out_root.mkdir()
    result = run_scenario(dict(_RHYTHM_SCENARIO), out_root=str(out_root))
    assert result["status"] == "completed", (result["status"], result.get("summary"))

    steps = [
        e["ts"]
        for e in _events_of(result["run_dir"])
        if e.get("type") == "power_step"
    ]
    assert len(steps) == _EXPECTED_RUNGS, (
        f"power_step {len(steps)} 档 != {_EXPECTED_RUNGS}（GB 缺省阶梯未全执行，"
        f"节奏断言前提失守）"
    )
    gaps_ms = [b - a for a, b in zip(steps, steps[1:])]
    bound_ms = _RHYTHM_TOLERANCE * _RHYTHM_SCENARIO["dwell_s"] * 1000.0
    assert gaps_ms, "无相邻档间隔可断言"
    worst = max(gaps_ms)
    assert worst <= bound_ms, (
        f"相邻 power_step 最大间隔 {worst}ms 超 1.2×dwell={bound_ms}ms"
        f"（全部间隔 {gaps_ms}——阶梯驻留节奏失真，R137 非功能判据失守）"
    )
    # 下界旁证：间隔亦不显著小于 dwell（压缩成瞬时=没真睡）——0.5×dwell 软线。
    assert min(gaps_ms) >= 0.5 * _RHYTHM_SCENARIO["dwell_s"] * 1000.0, (
        f"相邻 power_step 最小间隔 {min(gaps_ms)}ms < 0.5×dwell——dwell 睡眠"
        f"被跳过（全部间隔 {gaps_ms}）"
    )
