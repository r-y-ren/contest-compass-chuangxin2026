"""run_demo R64/R193 回放通路测试：_backend_params 按 effective backend 透传
replay 参数 + _normalize_scenario_object 信封键落位与形状校验 + R193 命令行
`--backend replay` / `run_scenario(..., backend='replay')` 延迟注册与端到端。
"""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

import src.run_demo.run_demo as rd
from src.run_demo.run_demo import (
    LoadScenarioError,
    _backend_params,
    _normalize_scenario_object,
    run_demo,
    run_scenario,
)


def _replay_scenario(**overrides):
    """合法 replay 场景（sigmf_path/speed 信封键+声明齐全）。"""
    base = {
        "style": "tone",
        "fs": 1.0e6,
        "freq_hz": 2.4e9,
        "power_dbm": -10.0,
        "duration_s": 0.005,
        "backend": "replay",
        "sigmf_path": "/data/rec/20260101.sigmf-meta",
        "speed": 2.0,
        "bands": [[2400.0, 2483.5]],
        "shielded_box": True,
        "dut_scope": "self_built",
    }
    base.update(overrides)
    return base


# ---- _backend_params：按 backend 类型透传 ----


def test_backend_params_sim_keeps_freq_only():
    """sim 口径不变：仅 freq_hz 透传（正有限实数）。

    b210 不再同锁（2026-10-17，R95 改造点②有意变更）：场景无 tx_gain_db 时
    _backend_params 注入缺省基准 resolve_base_tx_gain()=60.0——修复 B210 打开
    缺省 0dB 耳语；原 `== {}` 断言与注入口径互斥，随双白名单扩键更新。
    """
    assert _backend_params({"backend": "sim", "freq_hz": 2.4e9}) == {
        "freq_hz": 2.4e9
    }
    assert _backend_params({"backend": "sim", "freq_hz": -1.0}) == {}
    # R95（2026-10-17）：b210 无键 → 注入基准增益 60dB（显式键=专家直通覆盖）。
    assert _backend_params({"backend": "b210"}) == {"tx_gain_db": 60.0}


def test_backend_params_replay_passes_sigmf_path_and_speed():
    """replay→sigmf_path+speed 透传（freq_hz 同前）——R64 通路补齐。"""
    params = _backend_params(_replay_scenario())
    assert params == {
        "freq_hz": 2.4e9,
        "sigmf_path": "/data/rec/20260101.sigmf-meta",
        "speed": 2.0,
    }


def test_backend_params_replay_speed_optional_defaults_absent():
    """speed 缺省不在参数 dict（open_replay_backend 缺省 1.0）。"""
    params = _backend_params(_replay_scenario(speed=None))
    assert params == {
        "freq_hz": 2.4e9,
        "sigmf_path": "/data/rec/20260101.sigmf-meta",
    }


def test_backend_params_replay_missing_sigmf_path_rejected():
    """replay 缺 sigmf_path→ValueError 早拒（消息指明必填）。"""
    with pytest.raises(ValueError, match="sigmf_path"):
        _backend_params({"backend": "replay", "freq_hz": 2.4e9})


def test_backend_params_non_replay_ignores_replay_keys():
    """非 replay 后端不透传 replay 键（sigmf_path 在场亦忽略——向后兼容）。"""
    params = _backend_params(
        {"backend": "sim", "freq_hz": 2.4e9, "sigmf_path": "/x.sigmf-meta"}
    )
    assert params == {"freq_hz": 2.4e9}


# ---- _normalize_scenario_object：replay 信封键落位 ----


def test_normalize_replay_scenario_keeps_envelope_keys():
    """replay 场景的 sigmf_path/speed 过三件套后原样落位顶层（schema 不在册但
    按 R64 信封键口径透传——_backend_params 的消费前提）。"""
    prepared = _normalize_scenario_object(_replay_scenario())
    assert prepared["sigmf_path"] == "/data/rec/20260101.sigmf-meta"
    assert prepared["speed"] == 2.0
    assert prepared["backend"] == "replay"
    assert prepared["shielded_box"] is True and prepared["dut_scope"] == "self_built"


def test_normalize_non_replay_scenario_accepts_replay_envelope_keys():
    """R193（2026-11-26，B112）：sigmf_path/speed 入册信封键集合（原 R64 拒收断言随
    R193 放行需求更新）——非 replay 场景（如 CLI `--backend replay` 搭配缺省/sim
    场景）可通过规范化并保留键值；_backend_params 对非 replay 仍忽略；近形未知键
    sigmf_paths 仍按未知键拒。"""
    prepared = _normalize_scenario_object(_replay_scenario(backend="sim"))
    assert prepared["backend"] == "sim"
    assert prepared["sigmf_path"] == "/data/rec/20260101.sigmf-meta"
    assert prepared["speed"] == 2.0
    assert _backend_params(prepared) == {"freq_hz": 2.4e9}
    with pytest.raises(LoadScenarioError, match="未知键: sigmf_paths"):
        _normalize_scenario_object(_replay_scenario(backend="sim", sigmf_paths="x"))


def test_normalize_replay_bad_envelope_value_survives_to_backend_factory():
    """speed=0.01（正有限数但 <0.1）不在规范化层拦截（域校验归 open_replay_backend
    ≥0.1 口径）——信封键只查正有限数形状并透传。"""
    prepared = _normalize_scenario_object(_replay_scenario(speed=0.01))
    assert prepared["speed"] == 0.01


def test_backend_params_cli_replay_override_on_sim_or_auto_scenario():
    """R193：场景键为 'sim'/'auto' 且传入 backend='replay'（CLI `--backend replay`
    或 `run_scenario(..., backend='replay')`）→ 透传 sigmf_path 与 speed。"""
    for declared in ("sim", "auto"):
        params = _backend_params(
            _replay_scenario(backend=declared), backend="replay"
        )
        assert params == {
            "freq_hz": 2.4e9,
            "sigmf_path": "/data/rec/20260101.sigmf-meta",
            "speed": 2.0,
        }


@pytest.mark.parametrize(
    "bad_patch,needle",
    [
        ({"sigmf_path": ""}, "sigmf_path"),
        ({"sigmf_path": 123}, "sigmf_path"),
        ({"speed": 0}, "speed"),
        ({"speed": -1.0}, "speed"),
        ({"speed": True}, "speed"),
        ({"speed": "abc"}, "speed"),
    ],
)
def test_normalize_replay_rejects_invalid_sigmf_path_or_speed(bad_patch, needle):
    """R193：_normalize_scenario_object 对非法 sigmf_path/speed 形状报 LoadScenarioError。"""
    with pytest.raises(LoadScenarioError) as ei:
        _normalize_scenario_object(_replay_scenario(**bad_patch))
    assert needle in str(ei.value)


# ---- R193 端到端：命令行/无头入口 `--backend replay` 延迟注册与产出 run 目录 ----


def _write_cf32_pair(directory: Path, name: str = "rec", n_samples: int = 128) -> str:
    """生成最小合法 SigMF 真值对（cf32_le），返回 .sigmf-meta 路径。"""
    directory.mkdir(parents=True, exist_ok=True)
    meta = {
        "global": {
            "core:datatype": "cf32_le",
            "core:sample_rate": 1_000_000,
            "core:version": "1.2.0",
            "core:num_samples": n_samples,
        },
        "captures": [{"core:sample_start": 0}],
        "annotations": [],
    }
    meta_path = directory / f"{name}.sigmf-meta"
    data_path = directory / f"{name}.sigmf-data"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    data_path.write_bytes(
        struct.pack("<" + "2f" * n_samples, *([0.1, -0.1] * n_samples))
    )
    return str(meta_path)


def test_run_scenario_replay_registers_backend_and_exits_zero(tmp_path):
    """R193 验收（无头入口 + 全新进程无 launch_replay_run 副作用）：带
    sigmf_path/speed 且未声明 backend='replay' 的场景经
    run_scenario(scenario, backend='replay') exit_code=0 并产出含 report/result
    的 run 目录。"""
    meta_path = _write_cf32_pair(tmp_path / "sigmf")
    runs_root = tmp_path / "runs"
    scenario = {
        "style": "tone",
        "fs": 1.0e6,
        "freq_hz": 2.4e9,
        "power_dbm": -10.0,
        "duration_s": 0.005,
        "backend": "auto",  # 非 replay，靠 backend='replay' 覆盖
        "scenario_type": "custom",
        "judge_min_samples": 2,
        "dwell_s": 0.0,
        "record": False,
        "sigmf_path": meta_path,
        "speed": 2.0,
        "bands": [[2400.0, 2483.5]],
        "shielded_box": True,
        "dut_scope": "self_built",
    }
    out = run_scenario(scenario, backend="replay", out_root=str(runs_root))
    assert out["exit_code"] == 0
    assert out["status"] == "completed"
    assert out["backend"] == "ReplayBackend"
    run_dir = Path(out["run_dir"])
    assert run_dir.is_dir()
    assert (run_dir / "report.md").is_file()
    result_json = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    assert result_json["backend"] == "ReplayBackend"
    assert result_json["status"] == "done"

    # 独立全新进程：确认 run_scenario(backend='replay') 不依赖 launch_replay_run
    fn_work_root = Path(__file__).resolve().parents[2]
    sub_runs = tmp_path / "sub_headless_runs"
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; "
                "from src.run_demo.run_demo import run_scenario; "
                "assert 'src.launch_replay_run' not in sys.modules; "
                "assert 'src.open_replay_backend.open_replay_backend' not in sys.modules; "
                f"out = run_scenario({scenario!r}, backend='replay', out_root={str(sub_runs)!r}); "
                "assert out['exit_code'] == 0 and out['status'] == 'completed', out"
            ),
        ],
        cwd=str(fn_work_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert len([p for p in sub_runs.iterdir() if p.is_dir()]) == 1


def test_run_scenario_replay_speed_below_min_rejected_by_backend(tmp_path):
    """R193 域校验防线：speed=0.01 通过 schema，由 open_replay_backend 拒绝（exit 1）。"""
    meta_path = _write_cf32_pair(tmp_path / "sigmf")
    out = run_scenario(
        {
            "style": "tone",
            "fs": 1.0e6,
            "freq_hz": 2.4e9,
            "power_dbm": -10.0,
            "scenario_type": "custom",
            "judge_min_samples": 2,
            "dwell_s": 0.0,
            "record": False,
            "sigmf_path": meta_path,
            "speed": 0.01,
            "bands": [[2400.0, 2483.5]],
            "shielded_box": True,
            "dut_scope": "self_built",
        },
        backend="replay",
        out_root=str(tmp_path / "runs"),
    )
    assert out["exit_code"] == 1
    assert out["status"] == "failed"


def test_run_demo_cli_replay_in_fresh_process_exits_zero(tmp_path, monkeypatch, capsys):
    """R193 验收（CLI 入口 + 全新进程无 launch_replay_run import 副作用）：
    YAML 场景含 sigmf_path/speed，经 `run_demo([yaml, '--backend', 'replay',
    '--no-ledger'])`（进程内与独立子进程双验）exit 0 并产出 run 目录。"""
    meta_path = _write_cf32_pair(tmp_path / "sigmf")
    yaml_path = tmp_path / "replay_cli.yaml"
    yaml_path.write_text(
        f"""\
style: tone
fs: 1000000
freq_hz: 2400000000
power_dbm: -10
duration_s: 0.005
scenario_type: custom
judge_min_samples: 2
dwell_s: 0.0
record: false
sigmf_path: {json.dumps(meta_path)}
speed: 2.0
bands:
  - [2400, 2483.5]
shielded_box: true
dut_scope: self_built
""",
        encoding="utf-8",
    )
    runs_root = tmp_path / "cli_runs"
    monkeypatch.setattr(rd, "RUNS_ROOT", str(runs_root))
    rc = run_demo([str(yaml_path), "--backend", "replay", "--no-ledger"])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert "status=completed" in stdout
    created = [p for p in runs_root.iterdir() if p.is_dir()]
    assert len(created) == 1
    assert (created[0] / "result.json").is_file()

    # 独立全新进程：确认绝不依赖 launch_replay_run 的 import 副作用
    fn_work_root = Path(__file__).resolve().parents[2]
    sub_runs = tmp_path / "sub_runs"
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; "
                "import src.run_demo.run_demo as rd; "
                "assert 'src.launch_replay_run' not in sys.modules; "
                f"rd.RUNS_ROOT = {str(sub_runs)!r}; "
                f"sys.exit(rd.run_demo([{str(yaml_path)!r}, '--backend', 'replay', '--no-ledger']))"
            ),
        ],
        cwd=str(fn_work_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "status=completed" in proc.stdout
    sub_created = [p for p in sub_runs.iterdir() if p.is_dir()]
    assert len(sub_created) == 1


def test_run_demo_cli_invalid_replay_envelope_exits_two(tmp_path):
    """R193 负向（CLI）：场景 YAML 含非法 speed=-1 → 校验失败 exit 2。"""
    yaml_path = tmp_path / "bad_replay.yaml"
    yaml_path.write_text(
        """\
style: tone
fs: 1000000
freq_hz: 2400000000
sigmf_path: ""
speed: -1
bands:
  - [2400, 2483.5]
shielded_box: true
dut_scope: self_built
""",
        encoding="utf-8",
    )
    assert run_demo([str(yaml_path), "--backend", "replay", "--no-ledger"]) == 2
