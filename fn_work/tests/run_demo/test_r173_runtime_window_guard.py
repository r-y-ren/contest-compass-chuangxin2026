"""R173 发射前窗长复核的命令行路径用例（B96 批间门移交项；演进轮⑭ B97 波 C2，2026-11-25）。

打的缝：run_demo 命令行入口先 load_scenario（装载期 validate_scenario_schema 已查
「emission_span=window 须 dwell_s ≥ judge_min_samples × 0.5 秒」），**之后**才把
--dwell 写进 scenario['dwell_s']（两级回落的最高层）——命令行覆盖因此绕过装载期
窗长检查，短 dwell 一路走到协议编排。execute_gb42590_protocol 进阶梯前的窗长复核
在此把关：抛 ValueError（消息含 dwell_shorter_than_window），全程零发射、退出码 1。

用例内自带「缝的对照」：同一场景把短 dwell 直接写进文件 → 装载期即拒（exit 2、
摘要行「场景装载失败」）；只有「--dwell 覆盖」这一路是 exit 1——证明本用例打的就是
校验后覆盖那条缝。同一命令去掉 --dwell、或给够（5.0）→ 正常完成（exit 0）。

无硬件：--backend sim（真 SimBackend，纯软件环回）；SimBackend.start_tx 打探针计
发射次数。runs/ 经 monkeypatch.chdir 落 tmp，不污染仓库；--no-ledger 不动台账。
场景取 test_b76_dwell_duration_gates 的节奏保真场景同形（tone／fs 1e5——小 fs 须
显式给小频偏，且 window 档 sim 环回逐样本开销与 fs 成正比）。
"""
from __future__ import annotations

import importlib
import json
import os
import re

from src.load_scenario.load_scenario import load_scenario
from src.run_demo.run_demo import run_demo

#: window 场景模板：judge_min_samples=2 → 窗时长 1.0 秒；dwell_s 注入参数化值。
_WINDOW_YAML_TEMPLATE = """\
style: tone
fs: 100000
freq_hz: 2400000000
freq_offset_hz: 10000
power_dbm: -10
backend: sim
judge_per_threshold: 0.10
scenario_type: gb42590
judge_min_samples: 2
dwell_s: {dwell_s}
emission_span: window
baseline_samples: 10
bands:
  - [2400, 2483.5]
shielded_box: true
dut_scope: self_built
"""

#: 文件里的 dwell_s（秒）：恰等于窗时长 2 帧 × 0.5 秒——装载期等号通过。
_FILE_DWELL_S = 1.0
#: 命令行覆盖的短 dwell（秒）：短于窗时长，装载期查不到。
_SHORT_DWELL_S = 0.1
#: GB 缺省阶梯档数（link−5 起、5dB 步、0dBm 红线内：−25…0 共 6 档）。
_EXPECTED_RUNGS = 6
#: run_demo 失败摘要行里的 run_dir。
_RUN_DIR_RE = re.compile(r"run_dir=(\S+)")


def _write_yaml(path, dwell_s: float) -> str:
    path.write_text(_WINDOW_YAML_TEMPLATE.format(dwell_s=dwell_s), encoding="utf-8")
    return str(path)


def _events(run_dir: str) -> list[dict]:
    with open(os.path.join(run_dir, "events.jsonl"), encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _power_steps(run_dir: str) -> list[dict]:
    return [event for event in _events(run_dir) if event.get("type") == "power_step"]


def test_cli_dwell_override_cannot_bypass_window_guard(tmp_path, monkeypatch, capsys):
    # 探针打在**运行期**取到的类对象上（B97 全量首跑的测试隔离修复，2026-11-25）：同一
    # 套件里 tests/open_sim_backend 有一条既有用例会 importlib.reload 本模块——类对象随之
    # 重建；收集期导入的旧类引用上打的探针照不到新类的实例，于是本文件单跑全绿、全量跑
    # 时第③步"每档恰一次发射"假红（探针计数恒 0）。第③步的 6 次断言同时保证前两步的
    # "零发射"不是探针失效下的空过。
    sim_cls = importlib.import_module("src.open_sim_backend.open_sim_backend").SimBackend
    tx_calls: list[int] = []  # SimBackend.start_tx 被调次数的流水（每次一行）
    real_start_tx = sim_cls.start_tx

    def _probe(self, iq_blocks, effects=None, **kwargs):
        tx_calls.append(1)
        return real_start_tx(self, iq_blocks, effects, **kwargs)

    monkeypatch.setattr(sim_cls, "start_tx", _probe)

    scenario_path = _write_yaml(tmp_path / "window.yaml", _FILE_DWELL_S)
    # 前提：场景文件本身合法——装载期窗长检查等号通过（校验确实放行了它）。
    loaded = load_scenario(scenario_path)
    assert loaded["emission_span"] == "window" and loaded["dwell_s"] == _FILE_DWELL_S

    def _run(cwd_name: str, argv: list[str]) -> tuple[int, str, str]:
        """在 tmp 下的独立工作目录里跑一次命令行（runs/ 落 tmp），返回
        (退出码, stderr＋stdout 全文, 摘要行／失败行里的 run_dir)。"""
        cwd = tmp_path / cwd_name
        cwd.mkdir()
        monkeypatch.chdir(cwd)
        capsys.readouterr()
        tx_calls.clear()
        code = run_demo(argv)
        captured = capsys.readouterr()
        text = captured.err + captured.out
        match = _RUN_DIR_RE.search(text)
        return code, text, (match.group(1) if match else "")

    base = [scenario_path, "--backend", "sim"]

    # ① --dwell 0.1：装载期查不到（文件里是 1.0），进协议后发射前复核拒——退出码非 0
    #    （1＝运行失败，不是 2＝校验失败：装载期已放行）、消息含 dwell_shorter_than_window、
    #    全程零发射、事件里没有 power_step。
    code, text, run_dir = _run("guard", [*base, "--dwell", str(_SHORT_DWELL_S), "--no-ledger"])
    assert code == 1
    assert "dwell_shorter_than_window" in text
    assert tx_calls == []  # 全程零发射
    assert run_dir, text
    types = [event["type"] for event in _events(run_dir)]
    assert types[:2] == ["protocol_start", "baseline"]  # 走到了协议编排、基线已过
    assert "power_step" not in types  # 复核在进阶梯之前

    # ② 缝的对照：短 dwell 直接写进文件 → 装载期即拒（exit 2「场景装载失败」），
    #    同样零发射。两相对照：只有「--dwell 覆盖」这一路能越过装载校验。
    short_path = _write_yaml(tmp_path / "window_short.yaml", _SHORT_DWELL_S)
    code, text, _ = _run("load_reject", [short_path, "--backend", "sim", "--no-ledger"])
    assert code == 2
    assert "场景装载失败" in text and "dwell_shorter_than_window" in text
    assert tx_calls == []

    # ③ 同一条命令去掉 --dwell → 正常完成。
    code, text, run_dir = _run("ok_default", [*base, "--no-ledger"])
    assert code == 0, text
    assert len(_power_steps(run_dir)) == _EXPECTED_RUNGS
    assert len(tx_calls) == _EXPECTED_RUNGS  # 每档恰一次发射

    # ④ 同一条命令把 --dwell 给够（5.0）→ 正常完成。
    code, text, run_dir = _run("ok_dwell5", [*base, "--dwell", "5.0", "--no-ledger"])
    assert code == 0, text
    assert len(_power_steps(run_dir)) == _EXPECTED_RUNGS
    assert len(tx_calls) == _EXPECTED_RUNGS
