"""R153·域三十五规则路 bandlimited_noise 误判 pulse 修复验收（B85）：

- 双守正例：sim 语料 bln 存量 3 条规则路（裸模型——model=None 在 sim 源会走
  R151 分派 no_model，规则路承载=显式裸 cnn_dummy dict）翻正判 bandlimited_noise
  （改前基线全 pulse——2026-11-09 实跑留值）。
- 双守负例：sim 语料真 pulse 3 条仍判 pulse（护栏带宽甄别不误伤——bw3db
  0.1163 ≤0.25；合成 pulse 族由既有 B14/R91/R92 族用例承载：bw3db 0.023–0.163）。
- 零回归：57 sim 族规则路全量对照改前基线——仅 bln 3 条变化，其余 54 条
  （sweep 39/tone 4/chirp 4/pb 3/pulse 3/no_signal 1）逐条同。
- 直构边界：护栏阈 _PULSE_GUARD_BW3DB_MAX=0.25（含）——恰在阈上判 pulse、
  阈上+宽带让位后续判据（bln 的 ripple20≤6 自然承接）。

真实语料只读（dataset/index.json + runs/ 录音，零写入）；判定基线=改前
/tmp/b85_baseline/sim57_baseline.json（B85 动手前实跑留值）。
"""
from __future__ import annotations

import json
import os

import pytest

from src.predict_style.predict_style import (
    _PULSE_GUARD_BW3DB_MAX,
    _rule_decision,
    predict_style,
)

_LABELS = [
    "tone",
    "sweep",
    "chirp",
    "bandlimited_noise",
    "partial_band",
    "pulse",
    "composite",
]

#: 规则路承载模型（裸 cnn_dummy——无模板数据回退规则路+note，R113 口径）。
_BARE = {"kind": "cnn_dummy", "labels": list(_LABELS)}

#: fn_work 根锚（语料相对路径 runs/... 的解析基——测试进程 cwd 无关）。
_FN_WORK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

#: sim bln 存量 3 条（dataset/index.json：backend=SimBackend+style=bandlimited_noise
#: 且 recordings 在位——改前规则路全判 pulse 的误判存量）。
_BLN_RUN_IDS = ("20261016-173006", "20261016-173013", "20261016-173020")

#: sim 真 pulse 3 条（改前/改后均应判 pulse——双守负例）。
_PULSE_RUN_IDS = ("20261016-172916", "20261016-172923", "20261016-172931")

#: 改前基线（2026-11-09 实跑留值：57 活 sim 条目规则路 {run_id: [status, label]}，
#: 采集口径 /tmp/b85_baseline/capture_baseline.py——B85 动手前 predict_style 原文）。
_SIM57_BASELINE = {
    "20261015-094250": ["no_signal", None],
    "20261016-172357": ["ok", "sweep"],
    "20261016-172659": ["ok", "tone"],
    "20261016-172706": ["ok", "chirp"],
    "20261016-172713": ["ok", "sweep"],
    "20261016-172753": ["ok", "tone"],
    "20261016-172800": ["ok", "tone"],
    "20261016-172807": ["ok", "tone"],
    "20261016-172815": ["ok", "sweep"],
    "20261016-172822": ["ok", "sweep"],
    "20261016-172829": ["ok", "sweep"],
    "20261016-172840": ["ok", "chirp"],
    "20261016-172847": ["ok", "chirp"],
    "20261016-172855": ["ok", "chirp"],
    "20261016-172916": ["ok", "pulse"],
    "20261016-172923": ["ok", "pulse"],
    "20261016-172931": ["ok", "pulse"],
    "20261016-172944": ["ok", "partial_band"],
    "20261016-172951": ["ok", "partial_band"],
    "20261016-172958": ["ok", "partial_band"],
    "20261016-173006": ["ok", "pulse"],
    "20261016-173013": ["ok", "pulse"],
    "20261016-173020": ["ok", "pulse"],
    "20261016-173044": ["ok", "sweep"],
    "20261016-173052": ["ok", "sweep"],
    "20261016-173059": ["ok", "sweep"],
    "20261016-173106": ["ok", "sweep"],
    "20261016-173113": ["ok", "sweep"],
    "20261016-173120": ["ok", "sweep"],
    "20261016-173127": ["ok", "sweep"],
    "20261016-173134": ["ok", "sweep"],
    "20261016-173142": ["ok", "sweep"],
    "20261016-173149": ["ok", "sweep"],
    "20261016-173156": ["ok", "sweep"],
    "20261016-173203": ["ok", "sweep"],
    "20261016-173210": ["ok", "sweep"],
    "20261016-173217": ["ok", "sweep"],
    "20261016-173225": ["ok", "sweep"],
    "20261016-180819": ["ok", "sweep"],
    "20261016-180824": ["ok", "sweep"],
    "20261016-180829": ["ok", "sweep"],
    "20261016-180946": ["ok", "sweep"],
    "20261016-182121": ["ok", "sweep"],
    "20261016-182126": ["ok", "sweep"],
    "20261016-182132": ["ok", "sweep"],
    "20261016-183126": ["ok", "sweep"],
    "20261016-183133": ["ok", "sweep"],
    "20261017-113927": ["ok", "sweep"],
    "20261017-113932": ["ok", "sweep"],
    "20261017-113937": ["ok", "sweep"],
    "20261019-180841": ["ok", "sweep"],
    "20261019-180846": ["ok", "sweep"],
    "20261019-180851": ["ok", "sweep"],
    "20261019-195406": ["ok", "sweep"],
    "20261019-195411": ["ok", "sweep"],
    "20261019-195416": ["ok", "sweep"],
    "20261019-200420": ["ok", "sweep"],
}


def _live_sim_runs():
    """dataset/index.json 57 活 sim 条目 → [(run_id, style, meta 绝对路径)]（只读）。"""
    with open(os.path.join(_FN_WORK, "dataset", "index.json"), encoding="utf-8") as fh:
        entries = json.load(fh)
    entries = entries["entries"] if isinstance(entries, dict) else entries
    live = []
    for entry in entries:
        if entry.get("backend") != "SimBackend":
            continue
        if entry.get("batch_key") == "b88_novel":
            # B88 novel cohort（24 条）不在本对照域——改前基线只覆盖原 57 族，
            # 且 novel 变体（慢扫频/窄带等）规则路行为本就无基线可比（B88 收尾
            # 勘正 2026-11-15：主索引 sim 活条目 57→81 触发计数漂移断言）。
            continue
        rec = os.path.join(_FN_WORK, entry["path"])
        if not os.path.isdir(rec):
            continue
        metas = sorted(f for f in os.listdir(rec) if f.endswith(".sigmf-meta"))
        if metas:
            live.append((entry["run_id"], entry.get("style"), os.path.join(rec, metas[0])))
    return live


def test_r153_sim_bln_three_flip_to_bandlimited_noise():
    """① 双守正例：sim bln 存量 3 条规则路翻正——改前全 pulse（基线在册），改后
    判 bandlimited_noise（门控占空 0.333+周期峰命中被带宽甄别拦下——bw3db=0.5039
    >0.25，让位后续判据、ripple20 3.29–3.48≤6 平坦判据自然承接）。"""
    runs = {run_id: meta for run_id, _style, meta in _live_sim_runs()}
    for run_id in _BLN_RUN_IDS:
        row = predict_style(runs[run_id], model=dict(_BARE))
        assert row["status"] == "ok", (run_id, row)
        assert row["label"] == "bandlimited_noise", (run_id, row["label"])


def test_r153_sim_pulse_three_still_pulse():
    """② 双守负例：sim 真 pulse 3 条仍判 pulse（护栏不误伤——真脉冲门控段谱=
    基带脉冲窄谱 bw3db=0.1163 ≤0.25；合成 pulse 族 B14/R91/R92 既有用例另承载）。"""
    runs = {run_id: meta for run_id, _style, meta in _live_sim_runs()}
    for run_id in _PULSE_RUN_IDS:
        row = predict_style(runs[run_id], model=dict(_BARE))
        assert row["status"] == "ok", (run_id, row)
        assert row["label"] == "pulse", (run_id, row["label"])


def test_r153_sim57_family_only_bln_changed_against_baseline():
    """③ 零回归：57 活 sim 条规则路全量对照改前基线——**仅 bln 3 条变化**
    （pulse→bandlimited_noise），其余 54 条（含真 pulse 3 条与 no_signal 1 条）
    status/label 逐条同（护栏只改 pulse 首判据，规则一首序命中面=基线 pulse 6 条，
    结构上不可能扰动其余 51 条）。"""
    live = _live_sim_runs()
    # B94 口径同步（B88 先例同款）：对照域收窄为基线 57 族——b88/b94 cohort
    # 无改前基线不在对照范围（活条目随语料扩充增长≠规则路漂移）；基线族内
    # 逐条对照语义不变。
    live = [row for row in live if row[0] in _SIM57_BASELINE]
    assert len(live) == 57, f"活 sim 条目数漂移: {len(live)}（基线口径 57）"
    post = {}
    for run_id, _style, meta in live:
        row = predict_style(meta, model=dict(_BARE))
        post[run_id] = [row.get("status"), row.get("label")]
    diffs = {
        run_id: (tuple(_SIM57_BASELINE[run_id]), tuple(post[run_id]))
        for run_id in post
        if post[run_id] != _SIM57_BASELINE[run_id]
    }
    assert diffs == {
        run_id: (("ok", "pulse"), ("ok", "bandlimited_noise"))
        for run_id in _BLN_RUN_IDS
    }, diffs


def _rule_feats(**overrides):
    """13 键特征 dict 直构（test_predict_style._rule_feats 同款底态=composite）。"""
    import numpy as np

    feats = {
        "centroid": 0.5,
        "bandwidth_3db": 0.5,
        "ripple20": 8.0,
        "env_cv": 0.6,
        "duty_on": 1.0,
        "duty_off": 0.0,
        "duty_gated": False,
        "gate_periodic": False,
        "gate": np.ones(16, dtype=bool),
        "sweep_range": 0.0,
        "reversals": 0,
        "spec_span": 40.0,
        "pwr_sum": 100.0,
    }
    feats.update(overrides)
    return feats


def test_r153_guard_boundary_and_fallthrough():
    """④ 直构边界+让位承接：门控占空+周期命中且 bw3db 恰在阈上（=0.25 含）→
    pulse；阈上宽带（0.26）→ 不判 pulse 落后续判据——ripple20 3.0≤6 承接判
    bandlimited_noise（翻正路直构）、ripple20 8.0>6 落 composite 兜底（其余
    判定序零动的可观测锚）。"""
    assert _PULSE_GUARD_BW3DB_MAX == 0.25
    gate_hit = dict(duty_on=0.25, duty_off=0.75, duty_gated=True, gate_periodic=True)
    label, confidence = _rule_decision(_rule_feats(bandwidth_3db=0.25, **gate_hit))
    assert label == "pulse"
    assert confidence == pytest.approx(0.5 + 0.45 * 0.75, abs=1e-12)

    label_bln, conf_bln = _rule_decision(
        _rule_feats(bandwidth_3db=0.26, ripple20=3.0, **gate_hit)
    )
    assert label_bln == "bandlimited_noise"  # 让位→bln 平坦判据自然承接
    assert conf_bln == pytest.approx(0.55 + 0.06 * (6.0 - 3.0), abs=1e-9)

    label_comp, conf_comp = _rule_decision(
        _rule_feats(bandwidth_3db=0.26, ripple20=8.0, **gate_hit)
    )
    assert label_comp == "composite" and conf_comp == 0.40  # 兜底序零动
