"""write_sigmf_recording 的 R188／R189 接线端到端单测（演进轮⑭ B109）：假块采集落盘——真机 facts（backend=b210，带
emission_spans／judge_windows／kpi_source／window）→ 标注跨度＝发射区间×fs（相对首块 ts）、带质量与占比（跨度内是
强信号→good 且占比 1.0；是噪声→low 且占比 0.0）、带七个 KPI 键、captures 的 window_start_ts 非 None；发射未确认
停止→low＋tx_stop_unconfirmed；量不到占比（数据文件映射失败、读数抛 OSError／ValueError）→ 占比 null、质量 low、
不加状态键；跨度越出实录仍由既有夹取处理；发射区间形状坏→ValueError 且不留孤儿；judge_windows 形状坏（非 list
的真值）→TypeError 原样上抛且不留孤儿（假值→没有格可并、照常落盘）；facts 不带新键或 backend 为 sim→ meta 与改前
逐字相同（同一夹具几种 facts 对比＋手抄字面量）；采样率接线——facts.sample_rate 原样交给能量占比函数（fs 取
不整除块长的 1_234_567，跨度内约 60% 的毫秒块有信号→占比落在与该采样率相符的区间、质量 low）。

录音是合成的假采集：100 块×10 ms、fs=1e6（1 毫秒＝能量占比的一个块），复高斯噪声取固定种子，发射区间对应的样本
写成强信号（幅度比噪声均方根高 40 dB）。期望值是手算的「毫秒差 × 每毫秒样本数」抄进来的。不碰硬件。
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import numpy as np
import pytest

import src.write_sigmf_recording.write_sigmf_recording as write_sigmf_recording_module
from src.shared.annotation_energy_ratio import annotation_energy_ratio
from src.write_sigmf_recording.write_sigmf_recording import write_sigmf_recording

#: 真机夹具：fs=1e6（每毫秒 1000 样本）；录音 100 块×10 ms＝1 s；首块到达时刻即换算原点。
#: facts.window 是计划窗（录制前写下、早于首块到达）：换算原点取首块到达时刻而不是它，
#: captures 的 jam:window_start_ts 写的却是它。
_FS = 1e6
_BLOCK_SAMPLES = 10_000
_BLOCK_MS = 10.0
_N_BLOCKS = 100
_T0 = 1000.0
_PLAN_START = 900.0
_PLAN_END = 2100.0

#: 两档各自的发射区间（主机单调毫秒）→ 样本跨度 (210000, 290000)／(600000, 300000)。
_EMISSION = {
    0: {"tx_start_ts": 1210.0, "tx_stop_ts": 1500.0},
    1: {"tx_start_ts": 1600.0, "tx_stop_ts": 1900.0},
}

#: 两档各自的逐格读数：(n_frames, n_judged, n_sent, n_lost, per_mean)。
_READINGS = [
    (12, 12, 50, 0, 0.0),
    (10, 10, 30, 2, 0.06666666666666667),
]

#: 强信号幅度：噪声每样本平均功率约 2，幅度取均方根 √2 的 100 倍即高出 40 dB。
_STRONG = 100.0 * 2 ** 0.5

#: meta 的 global 在有档位时应有的键（R188／R189 不加 global 键）。
_GLOBAL_KEYS = {
    "core:datatype",
    "core:sample_rate",
    "core:version",
    "jam:backend",
    "jam:clock_ref",
    "jam:run_id",
    "core:num_samples",
    "jam:invalid_samples",
}


def _ms_to_samples(delta_ms: float) -> int:
    """毫秒差 → 样本数（四舍五入）。"""
    return int(round(delta_ms * _FS / 1000))


def _iq(strong_ranges=()) -> np.ndarray:
    """合成录音：复高斯噪声；strong_ranges 里的每个 (起点 ms, 终点 ms)（相对首块到达时刻）
    写成强信号。"""
    rng = np.random.default_rng(2026)
    n = _N_BLOCKS * _BLOCK_SAMPLES
    iq = (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64)
    for start_ms, stop_ms in strong_ranges:
        iq[_ms_to_samples(start_ms):_ms_to_samples(stop_ms)] = _STRONG
    return iq


def _blocks(iq: np.ndarray) -> list[dict]:
    """把整段录音切成 100 个采集块，块 ts＝到达时刻（首块 1000.0 ms、末块 1990.0 ms）。"""
    return [
        {
            "samples": iq[index * _BLOCK_SAMPLES:(index + 1) * _BLOCK_SAMPLES],
            "ts": _T0 + _BLOCK_MS * index,
        }
        for index in range(_N_BLOCKS)
    ]


def _judge_window(index: int) -> dict:
    """合成一条带档序号的 judge_window 事件（形状同 summarize_judge_window 的 14 键，另带盖戳键）。"""
    n_frames, n_judged, n_sent, n_lost, per_mean = _READINGS[index]
    return {
        "type": "judge_window",
        "level_index": index,
        "level_db": -10.0 + 5.0 * index,
        "n_frames": n_frames,
        "n_judged": n_judged,
        "n_sent": n_sent,
        "n_lost": n_lost,
        "per_mean": per_mean,
        "wilson95": [0.0, 0.0713],
        "ci_basis": "packets",
        "comparable": True,
        "incomparable_reason": None,
        "tx_start_ts": _EMISSION[index]["tx_start_ts"],
        "tx_stop_ts": _EMISSION[index]["tx_stop_ts"],
        "exposed_frames": n_frames,
        "ts": int(_EMISSION[index]["tx_stop_ts"]) + 5,
        "wallclock": "2026-11-26T09:00:00.000",
    }


def _facts(**overrides) -> dict:
    """真机 facts：backend=b210，带窗口、发射区间、判据窗事件与被测源；overrides 覆盖任意键。"""
    facts = {
        "style": "bln",
        "params": {"bw_mhz": 2.0},
        # power_step 记在突发之后（存量事实）：旧法外推出的跨度对不上实际发射。
        "power_steps": [
            {"step": 0, "target_db": -10.0, "ts": 1510.0},
            {"step": 1, "target_db": -5.0, "ts": 1910.0},
        ],
        "backend": "b210",
        "clock_ref": "mono",
        "freq_hz": 2450e6,
        "sample_rate": _FS,
        "run_id": "run-b109",
        "window": {"start_ts": _PLAN_START, "end_ts": _PLAN_END},
        "emission_spans": copy.deepcopy(_EMISSION),
        "judge_windows": [_judge_window(1), _judge_window(0)],
        "kpi_source": "nrf24",
    }
    facts.update(overrides)
    return facts


def _write(tmp_path, facts: dict, iq: np.ndarray):
    """假块采集落盘 → (result, 解析后的 meta)。"""
    result = write_sigmf_recording(_blocks(iq), {"run_dir": str(tmp_path), "facts": facts})
    meta = json.loads(Path(result["meta_path"]).read_text(encoding="utf-8"))
    return result, meta


def _spans(meta: dict) -> list:
    """各档标注的 (core:sample_start, core:sample_count)。"""
    return [(a["core:sample_start"], a["core:sample_count"]) for a in meta["annotations"]]


def _kpi_keys() -> list:
    """七个 KPI 键。"""
    return [
        "jam:kpi_source",
        "jam:per",
        "jam:n_judged",
        "jam:n_frames",
        "jam:n_sent",
        "jam:n_lost",
        "jam:comparable",
    ]


def test_b210_facts_give_emission_spans_with_quality_and_kpi(tmp_path):
    """真机 facts＋跨度内是强信号：落盘标注恰为发射区间×fs——换算原点是首块到达时刻
    1000.0 ms（不是计划窗起点 900.0）：(210000, 290000)／(600000, 300000)，质量 good、
    占比 1.0，带七个 KPI 键（取值逐键等于事件）；captures 的 jam:window_start_ts 是计划
    窗起点 900.0（非 None）；global 不多键。"""
    result, meta = _write(tmp_path, _facts(), _iq([(210, 500), (600, 900)]))

    assert result["num_samples"] == 1_000_000
    assert meta["annotations"] == [
        {
            "core:sample_start": 210_000,
            "core:sample_count": 290_000,
            "jam:style": "bln",
            "jam:power_db": -10.0,
            "jam:params": {"bw_mhz": 2.0},
            "jam:annotation_quality": "good",
            "jam:energy_ratio": 1.0,
            "jam:kpi_source": "nrf24",
            "jam:per": 0.0,
            "jam:n_judged": 12,
            "jam:n_frames": 12,
            "jam:n_sent": 50,
            "jam:n_lost": 0,
            "jam:comparable": True,
        },
        {
            "core:sample_start": 600_000,
            "core:sample_count": 300_000,
            "jam:style": "bln",
            "jam:power_db": -5.0,
            "jam:params": {"bw_mhz": 2.0},
            "jam:annotation_quality": "good",
            "jam:energy_ratio": 1.0,
            "jam:kpi_source": "nrf24",
            "jam:per": 0.06666666666666667,
            "jam:n_judged": 10,
            "jam:n_frames": 10,
            "jam:n_sent": 30,
            "jam:n_lost": 2,
            "jam:comparable": True,
        },
    ]
    assert meta["captures"][0]["jam:window_start_ts"] == 900.0
    assert set(meta["global"]) == _GLOBAL_KEYS
    assert meta["global"]["jam:backend"] == "b210"


def test_without_block_ts_the_plan_window_is_the_origin(tmp_path):
    """块没有 ts（直接 API 调用）→ 有效录制窗口回退 facts.window：换算原点与发射未确认
    停止时的终点都取计划窗（起点 900.0、终点 2100.0）——第 0 档 (310000, 290000)；第 1 档
    终点 2100 伸出实录（录音 1 s）→ 既有夹取把计数夹到 300000 并附 jam:annotation_clamped。"""
    facts = _facts()
    facts["emission_spans"][1] = {"tx_start_ts": 1600.0, "tx_stop_ts": None}
    blocks = [{"samples": chunk} for chunk in np.array_split(_iq([(310, 600), (700, 1000)]), 10)]

    result = write_sigmf_recording(blocks, {"run_dir": str(tmp_path), "facts": facts})
    meta = json.loads(Path(result["meta_path"]).read_text(encoding="utf-8"))

    assert _spans(meta) == [(310_000, 290_000), (700_000, 300_000)]
    assert meta["annotations"][0]["jam:annotation_quality"] == "good"
    assert meta["annotations"][1]["jam:annotation_status"] == "tx_stop_unconfirmed"
    assert meta["annotations"][1]["jam:annotation_clamped"] is True
    assert meta["captures"][0]["jam:window_start_ts"] == 900.0


def test_noise_inside_emission_span_marks_quality_low(tmp_path):
    """跨度取自发射区间、但跨度内是噪声（如发射中断）：跨度与有信号时相同、占比 0.0、
    质量 low（不静默）；KPI 键照写。"""
    _, strong_meta = _write(tmp_path, _facts(), _iq([(210, 500), (600, 900)]))
    _, noisy_meta = _write(tmp_path, _facts(), _iq())

    assert _spans(noisy_meta) == _spans(strong_meta) == [(210_000, 290_000), (600_000, 300_000)]
    assert [a["jam:energy_ratio"] for a in noisy_meta["annotations"]] == [0.0, 0.0]
    assert [a["jam:annotation_quality"] for a in noisy_meta["annotations"]] == ["low", "low"]
    assert [a["jam:kpi_source"] for a in noisy_meta["annotations"]] == ["nrf24", "nrf24"]
    assert [a["jam:n_lost"] for a in noisy_meta["annotations"]] == [0, 2]


def test_unconfirmed_tx_stop_ends_at_window_and_marks_low(tmp_path):
    """第 1 档发射未确认停止（tx_stop_ts 为 None）：终点取有效录制窗口终点（末块 ts 1990）
    → (600000, 390000)；跨度内即便全是强信号（占比量出来是 1.0）质量仍强制 low，另标
    tx_stop_unconfirmed。第 0 档不受影响。"""
    facts = _facts()
    facts["emission_spans"][1] = {"tx_start_ts": 1600.0, "tx_stop_ts": None}

    _, meta = _write(tmp_path, facts, _iq([(210, 500), (600, 990)]))

    assert _spans(meta) == [(210_000, 290_000), (600_000, 390_000)]
    first, second = meta["annotations"]
    assert (first["jam:annotation_quality"], first["jam:energy_ratio"]) == ("good", 1.0)
    assert "jam:annotation_status" not in first
    assert (second["jam:annotation_quality"], second["jam:energy_ratio"]) == ("low", 1.0)
    assert second["jam:annotation_status"] == "tx_stop_unconfirmed"


def test_span_beyond_recording_is_clamped_by_existing_rule(tmp_path):
    """新法不夹取、夹取零变：发射区间伸出录音末尾（[1985, 2010] ms → 起点 985000、计数
    25000）仍由 _clamp_annotations 夹进实录样本域（计数 15000）并附 jam:annotation_clamped。"""
    facts = _facts()
    facts["emission_spans"][1] = {"tx_start_ts": 1985.0, "tx_stop_ts": 2010.0}

    _, meta = _write(tmp_path, facts, _iq([(210, 500), (985, 1000)]))

    assert _spans(meta) == [(210_000, 290_000), (985_000, 15_000)]
    assert "jam:annotation_clamped" not in meta["annotations"][0]
    assert meta["annotations"][1]["jam:annotation_clamped"] is True
    assert meta["annotations"][1]["jam:kpi_source"] == "nrf24"


def test_level_without_emission_span_keeps_old_span_and_gets_kpi(tmp_path):
    """只有第 0 档带发射区间：第 1 档沿旧法跨度、不写质量与占比键；两档都按档序号拿到各自的 KPI。"""
    facts = _facts()
    facts["emission_spans"] = {0: dict(_EMISSION[0])}

    _, old = _write(tmp_path, _facts(backend="sim"), _iq([(210, 500), (600, 900)]))
    _, meta = _write(tmp_path, facts, _iq([(210, 500), (600, 900)]))

    assert meta["annotations"][0]["core:sample_start"] == 210_000
    assert meta["annotations"][1]["core:sample_start"] == old["annotations"][1]["core:sample_start"]
    assert "jam:annotation_quality" not in meta["annotations"][1]
    assert "jam:energy_ratio" not in meta["annotations"][1]
    assert [a["jam:n_sent"] for a in meta["annotations"]] == [50, 30]


def test_sim_backend_ignores_emission_spans_and_only_marks_kpi_source(tmp_path):
    """同一夹具换成 backend=sim、kpi_source=sim：标注跨度仍是旧法（与不带新键的 sim 录音
    逐条相等，且不等于发射区间×fs），每条只多一个 jam:kpi_source=sim，不写数值。"""
    iq = _iq([(210, 500), (600, 900)])
    _, reference = _write(tmp_path, _facts(backend="sim", kpi_source=None), iq)
    _, meta = _write(tmp_path, _facts(backend="sim", kpi_source="sim"), iq)

    assert _spans(reference) != [(210_000, 290_000), (600_000, 300_000)]
    assert meta["annotations"] == [
        {**annotation, "jam:kpi_source": "sim"} for annotation in reference["annotations"]
    ]
    assert all(
        "jam:per" not in a and "jam:annotation_quality" not in a for a in meta["annotations"]
    )
    assert meta["global"] == reference["global"]


def test_facts_without_new_keys_leave_meta_verbatim_whatever_the_backend(tmp_path):
    """facts 不带新键（或发射区间为空）：sim 与 b210 的 meta 逐字相同，annotations 等于手抄的
    旧法字面量（块 ts 为窗口时 4 样本域内两档各占一半）。"""
    facts = {
        "style": "chirp",
        "params": {"bw_mhz": 2.0},
        "power_steps": [
            {"step": 0, "target_db": -10.0, "ts": 0.0},
            {"step": 1, "target_db": 0.0, "ts": 1.0},
        ],
        "backend": "sim",
        "clock_ref": "mono",
        "freq_hz": 2450e6,
        "sample_rate": 1000.0,
        "run_id": "run-042",
        "window": {"start_ts": 0.0, "end_ts": 1000.0},
    }
    blocks = [
        {"samples": [1j, 2j], "ts": 0.0},
        {"samples": [3j, 4j], "ts": 2.0},
    ]
    old_literal = [
        {
            "core:sample_start": 0,
            "core:sample_count": 2,
            "jam:style": "chirp",
            "jam:power_db": -10.0,
            "jam:params": {"bw_mhz": 2.0},
        },
        {
            "core:sample_start": 2,
            "core:sample_count": 2,
            "jam:style": "chirp",
            "jam:power_db": 0.0,
            "jam:params": {"bw_mhz": 2.0},
        },
    ]
    new_keys = {
        "emission_spans": {
            0: {"tx_start_ts": 100.0, "tx_stop_ts": 400.0},
            1: {"tx_start_ts": 500.0, "tx_stop_ts": 900.0},
        },
        "judge_windows": [_judge_window(1), _judge_window(0)],
    }

    def write(facts_variants):
        result = write_sigmf_recording(blocks, {"run_dir": str(tmp_path), "facts": facts_variants})
        return json.loads(Path(result["meta_path"]).read_text(encoding="utf-8"))

    sim_meta = write(dict(facts))
    b210_meta = write({**facts, "backend": "b210"})
    empty_spans_meta = write({**facts, "backend": "b210", **new_keys, "emission_spans": {}})
    no_source_meta = write({**facts, **new_keys})

    assert sim_meta["annotations"] == old_literal
    assert b210_meta["annotations"] == old_literal
    assert empty_spans_meta["annotations"] == old_literal
    assert no_source_meta["annotations"] == old_literal
    assert b210_meta == {
        **sim_meta,
        "global": {**sim_meta["global"], "jam:backend": "b210"},
    }
    assert sim_meta["captures"][0]["jam:window_start_ts"] == 0.0


def test_energy_ratio_fn_reads_back_the_written_data_file(tmp_path):
    """占比函数按写数据的同一口径（'<c8' 小端）读回数据文件：读数等于直接解码数据文件的
    annotation_energy_ratio；文件缺失、空文件 → None。"""
    result, _ = _write(tmp_path, _facts(), _iq([(210, 500), (600, 900)]))
    fn = write_sigmf_recording_module._energy_ratio_fn_from_file(result["data_path"], _FS)
    recorded = np.frombuffer(Path(result["data_path"]).read_bytes(), dtype="<c8")

    assert fn(210_000, 290_000) == 1.0
    assert fn(0, 100_000) == 0.0
    direct = annotation_energy_ratio(recorded, 190_000, 330_000, _FS)
    assert fn(190_000, 330_000) == direct == 290 / 330
    missing = write_sigmf_recording_module._energy_ratio_fn_from_file(
        str(tmp_path / "absent.sigmf-data"), _FS
    )
    assert missing is None
    (tmp_path / "empty.sigmf-data").write_bytes(b"")
    assert write_sigmf_recording_module._energy_ratio_fn_from_file(
        str(tmp_path / "empty.sigmf-data"), _FS
    ) is None


# ---------------------------------------------------------------------------
# 采样率接线：facts.sample_rate 必须原样交给能量占比函数（占比的 1 毫秒块长由它定）
# ---------------------------------------------------------------------------
#: 不整除块长的采样率：每毫秒 1234.567 样本——占比的块长 round(1234.567)＝1235、跨度的
#: 起点与长度都要取整，采样率一旦接错，块长跟着变。
_ODD_FS = 1_234_567
_ODD_MS_BLOCKS = 500  # 录音 500 个 1 毫秒块＝617500 样本，切成 10 个采集块（各 50 毫秒块）
_ODD_EMISSION = {
    0: {"tx_start_ts": 1200.0, "tx_stop_ts": 1300.0},  # 相对首块 200→300 ms
    1: {"tx_start_ts": 1350.0, "tx_stop_ts": 1450.0},  # 相对首块 350→450 ms
}


def _odd_facts() -> dict:
    """fs＝_ODD_FS 的真机 facts：两档，发射区间见 _ODD_EMISSION（judge_window 事件带同一份区间）。"""
    windows = [
        {
            **_judge_window(index),
            **_ODD_EMISSION[index],
            "ts": int(_ODD_EMISSION[index]["tx_stop_ts"]) + 5,
        }
        for index in (0, 1)
    ]
    return _facts(
        sample_rate=_ODD_FS,
        power_steps=[
            {"step": 0, "target_db": -10.0, "ts": 1310.0},
            {"step": 1, "target_db": -5.0, "ts": 1451.0},
        ],
        emission_spans=copy.deepcopy(_ODD_EMISSION),
        judge_windows=windows,
    )


def _odd_iq() -> np.ndarray:
    """500 毫秒合成录音（按 _ODD_FS 的 1 毫秒块切，块长 1235）：复高斯噪声；档 0 的跨度块里
    块序号 mod 5 ∈ {0,1,2} 的块（每 5 毫秒有 3 毫秒，约 60%）写成强信号、其余留噪声（干扰
    断续出现的样式）；档 1 的跨度块整块强信号（对照）。跨度之外纯噪声——噪声底取自它们。"""
    block_len = max(1, round(_ODD_FS * 0.001))
    rng = np.random.default_rng(2026)
    iq = (
        rng.standard_normal(_ODD_MS_BLOCKS * block_len)
        + 1j * rng.standard_normal(_ODD_MS_BLOCKS * block_len)
    ).astype(np.complex64)
    for index, (start_ms, stop_ms) in enumerate(((200, 300), (350, 450))):
        first = round(start_ms * _ODD_FS / 1000) // block_len
        last = (round(stop_ms * _ODD_FS / 1000) - 1) // block_len
        for block in range(first, last + 1):
            if index == 1 or block % 5 in (0, 1, 2):
                iq[block * block_len:(block + 1) * block_len] = _STRONG
    return iq


def _odd_blocks(iq: np.ndarray) -> list[dict]:
    """整段录音切成 10 个采集块（各 50 个毫秒块）；块 ts＝到达时刻（首块 1000.0 ms）。"""
    per_block = iq.size // 10
    return [
        {
            "samples": iq[index * per_block:(index + 1) * per_block],
            "ts": _T0 + index * per_block / _ODD_FS * 1000.0,
        }
        for index in range(10)
    ]


def test_energy_ratio_block_length_follows_the_facts_sample_rate(tmp_path):
    """采样率接线：facts.sample_rate＝1_234_567 原样交给能量占比函数。档 0 跨度内约 60% 的
    1 毫秒块有信号——写盘 jam:energy_ratio 落在与该采样率相符的区间、质量 low；档 1 跨度
    整块是信号——占比 1.0、good（同一采样率下两档不同，占比量的确实是落盘的数据）。

    手算（块长 round(1234.567)＝1235）：档 0 跨度 round(200×1234.567)＝246913 起、
    round(100×1234.567)＝123457 长，落在块 199..299 共 101 块；其中块序号 mod 5 ∈ {0,1,2}
    的有 60 块（199 mod 5＝4 无信号）→ 60/101＝0.5941。容差的依据：两端各有一个只与跨度
    部分相交的边界块，判有无信号至多再差 1 块 → [59, 61]/101。采样率接错块长就变——×4
    （块长 4938，4 毫秒一块）时每块都含信号毫秒，占比 0.96、质量 good；÷4 时 0.65；
    换成 1e6 时 0.74——都在区间外。"""
    result, meta = _write(tmp_path, _odd_facts(), _odd_iq())

    assert meta["global"]["core:sample_rate"] == _ODD_FS
    assert result["num_samples"] == 617_500
    # 跨度同样由这个采样率换算（发射区间 × fs／1000，四舍五入）。
    assert _spans(meta) == [(246_913, 123_457), (round(350 * _ODD_FS / 1000), 123_457)]
    ratio, quality = meta["annotations"][0]["jam:energy_ratio"], meta["annotations"][0]["jam:annotation_quality"]
    assert 59 / 101 - 1e-4 <= ratio <= 61 / 101 + 1e-4
    assert ratio == 0.5941  # 夹具确定：恰为手算的 60/101 保留 4 位小数
    assert quality == "low"
    assert (meta["annotations"][1]["jam:energy_ratio"], meta["annotations"][1]["jam:annotation_quality"]) == (1.0, "good")
    assert all("jam:annotation_status" not in a for a in meta["annotations"])


def _raising(exc: BaseException):
    """一调用就抛 exc 的占比函数（模拟映射建立后读页失败）。"""

    def fn(sample_start, sample_count):
        raise exc

    return fn


@pytest.mark.parametrize(
    "failure",
    ["memmap_fails", "returns_none", "raises_oserror", "raises_valueerror"],
)
def test_unmeasurable_energy_ratio_is_null_and_quality_low(tmp_path, monkeypatch, failure):
    """量不到占比：数据文件映射失败（真实的 _energy_ratio_fn_from_file 走到返回 None），
    或占比函数返回 None、读数时抛 OSError／ValueError → 落盘 jam:energy_ratio 为 null、
    质量 low、不加状态键——哪怕跨度内其实全是强信号也不声称窗内有信号；跨度与 KPI 键
    照写，录音照常落盘。"""
    if failure == "memmap_fails":

        def failing_memmap(*args, **kwargs):
            raise OSError("映射失败")

        monkeypatch.setattr(np, "memmap", failing_memmap)
    else:
        broken = {
            "returns_none": lambda start, count: None,
            "raises_oserror": _raising(OSError("页读失败")),
            "raises_valueerror": _raising(ValueError("空数据")),
        }[failure]
        monkeypatch.setattr(
            write_sigmf_recording_module,
            "_energy_ratio_fn_from_file",
            lambda path, rate: broken,
        )

    result, meta = _write(tmp_path, _facts(), _iq([(210, 500), (600, 900)]))

    assert Path(result["data_path"]).stat().st_size == 8_000_000  # 录音照常落盘
    assert _spans(meta) == [(210_000, 290_000), (600_000, 300_000)]
    assert [a["jam:energy_ratio"] for a in meta["annotations"]] == [None, None]
    assert [a["jam:annotation_quality"] for a in meta["annotations"]] == ["low", "low"]
    assert all("jam:annotation_status" not in a for a in meta["annotations"])
    assert [a["jam:kpi_source"] for a in meta["annotations"]] == ["nrf24", "nrf24"]
    # 落盘的 JSON 里就是 null（不是 1.0、不是字符串）。
    written = Path(result["meta_path"]).read_text(encoding="utf-8")
    assert written.count('"jam:energy_ratio": null') == 2


def test_malformed_emission_spans_raise_and_leave_no_orphan(tmp_path):
    """发射区间形状坏（终点早于起点）→ ValueError 点名出处；数据已落盘也清理，不留孤儿录制对。"""
    facts = _facts(emission_spans={0: {"tx_start_ts": 1600.0, "tx_stop_ts": 1500.0}})

    with pytest.raises(ValueError, match=r"emission_spans\[0\]"):
        write_sigmf_recording(_blocks(_iq()), {"run_dir": str(tmp_path), "facts": facts})

    assert not (tmp_path / "recordings").exists()
    assert list(tmp_path.iterdir()) == []


#: 形状坏的 judge_windows：非 list 的真值（调用方自带 facts 时才会出现）。
_BAD_JUDGE_WINDOWS = [
    {"level_index": 0, "per_mean": 0.5},
    "nrf24",
    42,
    ({"type": "judge_window", "level_index": 0},),
    {"0": {"tx_start_ts": 1.0, "tx_stop_ts": 2.0}},
]


@pytest.mark.parametrize("judge_windows", _BAD_JUDGE_WINDOWS, ids=["dict", "str", "int", "tuple", "level_map"])
def test_malformed_judge_windows_raise_and_leave_no_orphan(tmp_path, judge_windows):
    """KPI 并入抛错（调用方自带 facts、judge_windows 是非 list 的真值）→ TypeError 点名
    events、原样上抛（不包装成 StorageError）；数据此时已经落盘，并入处与回填处一样清理
    半截录制对——recordings/ 连同里面的 .sigmf-data 一并不留。"""
    facts = _facts(judge_windows=judge_windows)
    blocks = _blocks(_iq([(210, 500), (600, 900)]))
    n_samples = sum(block["samples"].size for block in blocks)

    with pytest.raises(TypeError, match="events"):
        write_sigmf_recording(blocks, {"run_dir": str(tmp_path), "facts": facts})

    assert n_samples == 1_000_000  # 数据确实写完了才走到并入
    assert not (tmp_path / "recordings").exists()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("judge_windows", [None, [], 0, "", {}, False], ids=["None", "empty", "zero", "str", "dict", "False"])
def test_falsy_judge_windows_write_no_kpi_and_keep_the_pair(tmp_path, judge_windows):
    """对照：judge_windows 为假值（含非 list 的假值）→ 没有格可并，不写 KPI 键；录音照常
    落盘，成对文件都在（并入处的清理保护只跟异常走，不动正常产物）。"""
    facts = _facts(judge_windows=judge_windows)

    result, meta = _write(tmp_path, facts, _iq([(210, 500), (600, 900)]))

    assert os.path.isfile(result["data_path"]) and os.path.isfile(result["meta_path"])
    assert _spans(meta) == [(210_000, 290_000), (600_000, 300_000)]
    assert [a["jam:annotation_quality"] for a in meta["annotations"]] == ["good", "good"]
    assert all(
        key not in annotation
        for annotation in meta["annotations"]
        for key in ("jam:kpi_source", "jam:per", "jam:n_sent")
    )


@pytest.mark.parametrize("emission_spans", [[], (), 0, "", False], ids=["list", "tuple", "zero", "str", "False"])
def test_falsy_non_dict_emission_spans_at_call_site_raise_and_leave_no_orphan(tmp_path, emission_spans):
    """调用处的门按“不是 None”放行（主会话复核时改：原写 if emission_spans，假值非 dict 在这里
    被静默当成“没有发射区间”走旧法）：假值非 dict 传进回填函数 → ValueError 点名参数、原样
    上抛；数据已落盘则清理半截录制对，不留孤儿。"""
    facts = _facts(emission_spans=emission_spans)

    with pytest.raises(ValueError, match="emission_spans"):
        write_sigmf_recording(_blocks(_iq([(210, 500), (600, 900)])), {"run_dir": str(tmp_path), "facts": facts})

    assert not (tmp_path / "recordings").exists()
    assert list(tmp_path.iterdir()) == []


def test_empty_dict_emission_spans_at_call_site_take_the_old_path(tmp_path):
    """emission_spans 是空 dict：门放行、回填函数按“不给”走旧法——标注整段与不给时逐字相同
    （两档都落了标注），且与新法（带发射区间）的标注不同。"""
    for name in ("none", "empty", "new"):
        (tmp_path / name).mkdir()
    iq = _iq([(210, 500), (600, 900)])

    _, meta_none = _write(tmp_path / "none", _facts(emission_spans=None), iq)
    _, meta_empty = _write(tmp_path / "empty", _facts(emission_spans={}), iq)
    _, meta_new = _write(tmp_path / "new", _facts(), iq)

    assert len(meta_empty["annotations"]) == 2
    assert meta_empty["annotations"] == meta_none["annotations"]
    assert _spans(meta_new) != _spans(meta_none)


def test_inputs_not_modified(tmp_path):
    """入参不被改动：facts 与采集块调用后与调用前的深拷贝逐层相等。"""
    facts = _facts()
    facts_before = copy.deepcopy(facts)
    blocks = _blocks(_iq([(210, 500), (600, 900)]))
    ts_before = [block["ts"] for block in blocks]
    samples_before = np.concatenate([block["samples"] for block in blocks])

    write_sigmf_recording(blocks, {"run_dir": str(tmp_path), "facts": facts})

    assert facts == facts_before
    assert [block["ts"] for block in blocks] == ts_before
    assert np.array_equal(np.concatenate([block["samples"] for block in blocks]), samples_before)
