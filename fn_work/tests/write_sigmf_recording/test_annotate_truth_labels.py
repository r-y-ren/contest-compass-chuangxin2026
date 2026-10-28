"""annotate_truth_labels 对抗测试：完整事实→SigMF v1.2 结构（global 六键/单捕获段/
annotations 数=档数）；两档各自 sample_start/count；window 缺→全 0 起+0 计数；
params 含 set/numpy 标量→str 化+jam:params_note；缺各必填键参数化拒附清单；
facts 非 dict 拒；ts→样本换算（1e6 采样率、1000ms 差→1e6 样本）；jam: 命名空间键
正确；json.dumps(default=str) 可序列化往返；run_id 透传；入参不被原地改动。"""
from __future__ import annotations

import copy
import json

import numpy as np
import pytest

from src.write_sigmf_recording.annotate_truth_labels import (
    _backfill_annotation_spans,
    annotate_truth_labels,
)

#: 完整合法事实样本：窗口 [500, 4500] ms（4000ms→4e6 样本 @1e6），两档 ts 差
#: 500ms/2500ms→起点 5e5/2.5e6。
_FULL_FACTS = {
    "style": "pulsed",
    "params": {"duty": 0.3, "hop_hz": 1200},
    "power_steps": [
        {"step": 1, "target_db": -10.0, "ts": 1_000},
        {"step": 2, "target_db": -4.0, "ts": 3_000},
    ],
    "backend": "sim",
    "clock_ref": "internal",
    "freq_hz": 2_400_000_000.0,
    "sample_rate": 1_000_000.0,
    "run_id": "run-20261011-0001",
    "window": {"start_ts": 500, "end_ts": 4_500},
}

_ANNOTATION_KEYS = {
    "core:sample_start",
    "core:sample_count",
    "jam:style",
    "jam:power_db",
    "jam:params",
}


def test_full_facts_produces_canonical_sigmf_structure():
    """① 完整 facts→顶层三段；global 恰六键且逐键等值（三 core 标准+jam 三自定义）；
    captures 单段（0 起+中心频点+窗口起始 ts）；annotations 数=档数；干净 params 的
    标注恰五键（无 params_note）。"""
    meta = annotate_truth_labels(copy.deepcopy(_FULL_FACTS))
    assert set(meta) == {"global", "captures", "annotations"}
    assert meta["global"] == {
        "core:datatype": "cf32_le",
        "core:sample_rate": 1_000_000.0,
        "core:version": "1.2.0",
        "jam:backend": "sim",
        "jam:clock_ref": "internal",
        "jam:run_id": "run-20261011-0001",
    }
    assert len(meta["global"]) == 6
    assert meta["captures"] == [
        {
            "core:sample_start": 0,
            "core:frequency": 2_400_000_000.0,
            "jam:window_start_ts": 500,
        }
    ]
    assert len(meta["annotations"]) == len(_FULL_FACTS["power_steps"]) == 2
    for annotation in meta["annotations"]:
        assert set(annotation) == _ANNOTATION_KEYS
        assert annotation["jam:style"] == "pulsed"
        assert annotation["jam:params"] == {"duty": 0.3, "hop_hz": 1200}


def test_two_steps_each_annotation_own_bounds():
    """② 两档→两条标注按 power_steps 顺序，各自携带 sample_start/count：
    ts=1000→(1000-500)ms@1e6→5e5，ts=3000→2.5e6；计数同为窗 4000ms→4e6；
    jam:power_db 对应各档 target_db；起/计数均为 int。"""
    meta = annotate_truth_labels(copy.deepcopy(_FULL_FACTS))
    first, second = meta["annotations"]
    assert [a["core:sample_start"] for a in (first, second)] == [500_000, 2_500_000]
    assert first["core:sample_count"] == second["core:sample_count"] == 4_000_000
    assert [a["jam:power_db"] for a in (first, second)] == [-10.0, -4.0]
    assert isinstance(first["core:sample_start"], int)
    assert isinstance(first["core:sample_count"], int)


def test_window_missing_annotations_start_zero_count_zero():
    """③ window 缺（键不存在/显式 None/字段不全）→各标注全 0 起+0 计数，
    captures 的 jam:window_start_ts 落 None，global 六键不受影响。"""
    for dropped in ({"window": None}, {}):
        facts = copy.deepcopy(_FULL_FACTS)
        facts.pop("window")
        facts.update(dropped)
        meta = annotate_truth_labels(facts)
        assert len(meta["annotations"]) == 2
        for annotation in meta["annotations"]:
            assert annotation["core:sample_start"] == 0
            assert annotation["core:sample_count"] == 0
        assert meta["captures"][0]["jam:window_start_ts"] is None
        assert len(meta["global"]) == 6
    partial = copy.deepcopy(_FULL_FACTS)
    partial["window"] = {"start_ts": 500}  # 缺 end_ts：字段不全视同无窗
    meta = annotate_truth_labels(partial)
    assert meta["annotations"][0]["core:sample_count"] == 0


def test_unserializable_params_stringified_with_note():
    """④ params 含 set 与 numpy 标量→对应值 str() 化，其余原生保留，标注补
    'jam:params_note': 'stringified'；jam:params 与全局可再被 json.dumps 化。"""
    peak = np.float32(1.5)
    facts = copy.deepcopy(_FULL_FACTS)
    facts["params"] = {"tags": {"a", "b"}, "peak": peak, "plain": 7, "nest": [{"z": {1, 2}}]}
    meta = annotate_truth_labels(facts)
    annotation = meta["annotations"][0]
    assert annotation["jam:params_note"] == "stringified"
    params = annotation["jam:params"]
    assert isinstance(params["tags"], str) and "a" in params["tags"] and "b" in params["tags"]
    assert params["peak"] == str(peak)  # numpy 标量→str 化（不逃 TypeError）
    assert params["plain"] == 7  # 原生可序列化值不动
    assert isinstance(params["nest"][0]["z"], str)  # 嵌套层同口径
    assert "jam:params_note" not in annotate_truth_labels(copy.deepcopy(_FULL_FACTS))["annotations"][0]


@pytest.mark.parametrize(
    "missing_key", ["style", "backend", "freq_hz", "sample_rate", "run_id"]
)
def test_missing_each_required_key_raises_with_key_list(missing_key):
    """⑤ 缺各必填键（参数化）→ValueError 且消息附该键名；键在而值为 None 同判缺失。"""
    facts = copy.deepcopy(_FULL_FACTS)
    del facts[missing_key]
    with pytest.raises(ValueError) as ei:
        annotate_truth_labels(facts)
    assert missing_key in str(ei.value)
    facts[missing_key] = None  # 值 None 与缺键同口径
    with pytest.raises(ValueError) as ei_none:
        annotate_truth_labels(facts)
    assert missing_key in str(ei_none.value)


def test_multiple_missing_keys_all_listed():
    """⑥ 多键同缺→一张清单全列（backend/freq_hz/sample_rate 三名俱现）。"""
    facts = copy.deepcopy(_FULL_FACTS)
    for key in ("backend", "freq_hz", "sample_rate"):
        del facts[key]
    with pytest.raises(ValueError) as ei:
        annotate_truth_labels(facts)
    message = str(ei.value)
    assert all(key in message for key in ("backend", "freq_hz", "sample_rate"))


@pytest.mark.parametrize("bad_facts", [[("style", "x")], "facts", 42, None])
def test_non_dict_facts_rejected(bad_facts):
    """⑦ facts 非 dict（list/str/int/None）→ValueError，不逃 TypeError。"""
    with pytest.raises(ValueError):
        annotate_truth_labels(bad_facts)


def test_ts_to_sample_conversion_exact():
    """⑧ 换算正确性：sample_rate 1e6、ts 差 1000ms→sample_start 恰 1e6；半程
    500ms→5e5；窗 1000ms→count 1e6；ts 早于窗起点→截 0（SigMF 非负不变式）。"""
    facts = copy.deepcopy(_FULL_FACTS)
    facts["window"] = {"start_ts": 0, "end_ts": 1_000}
    facts["power_steps"] = [
        {"step": 1, "target_db": 0.0, "ts": 1_000},
        {"step": 2, "target_db": 3.0, "ts": 500},
    ]
    meta = annotate_truth_labels(facts)
    assert meta["annotations"][0]["core:sample_start"] == 1_000_000
    assert meta["annotations"][1]["core:sample_start"] == 500_000
    assert meta["annotations"][0]["core:sample_count"] == 1_000_000
    early = copy.deepcopy(facts)
    early["window"] = {"start_ts": 500, "end_ts": 1_000}  # ts 早于窗起点
    early["power_steps"] = [{"step": 1, "target_db": 0.0, "ts": 100}]
    assert annotate_truth_labels(early)["annotations"][0]["core:sample_start"] == 0


def test_jam_namespace_and_core_key_partition():
    """⑨ 命名空间键正确：global 恰三 core:+三 jam:；captures/annotations 自定义键
    全在 jam: 下，core 键全以 core: 起；params_note 也走 jam 命名空间。"""
    facts = copy.deepcopy(_FULL_FACTS)
    facts["params"] = {"tags": {"a"}}  # 触发 params_note
    meta = annotate_truth_labels(facts)
    global_keys = set(meta["global"])
    assert {k for k in global_keys if k.startswith("core:")} == {
        "core:datatype", "core:sample_rate", "core:version"
    }
    assert {k for k in global_keys if k.startswith("jam:")} == {
        "jam:backend", "jam:clock_ref", "jam:run_id"
    }
    custom_keys = set()
    core_keys = set()
    for section in (meta["captures"], meta["annotations"]):
        for record in section:
            for key in record:
                (custom_keys if key.startswith("jam:") else core_keys).add(key)
    assert core_keys <= {"core:sample_start", "core:sample_count", "core:frequency"}
    assert custom_keys == {
        "jam:window_start_ts", "jam:style", "jam:power_db", "jam:params", "jam:params_note"
    }
    assert not any(":" in k and not k.startswith(("core:", "jam:")) for k in global_keys)


def test_output_json_serializable_with_default_str():
    """⑩ 产物 json.dumps(default=str) 成功且 loads 往返保真（含 set/numpy 标量
    params 的降级形态与 None 时钟口径）。"""
    facts = copy.deepcopy(_FULL_FACTS)
    facts["params"] = {"tags": {"x"}, "peak": np.float32(2.5)}
    meta = annotate_truth_labels(facts)
    dumped = json.dumps(meta, default=str)  # 不抛即过
    assert json.loads(dumped)["global"]["jam:run_id"] == facts["run_id"]
    assert json.loads(dumped)["annotations"][0]["jam:params_note"] == "stringified"
    no_clock = copy.deepcopy(_FULL_FACTS)
    no_clock.pop("clock_ref")  # 可选缺省→None（null）仍可序列化
    json.dumps(annotate_truth_labels(no_clock), default=str)


def test_run_id_passthrough_verbatim():
    """⑪ run_id 原样透传到 global['jam:run_id']（含分隔符/Unicode/长串不改写）。"""
    weird = "run:2026-10-11T00:00:00Z/ uuid-ƒäke-0123456789abcdef"
    facts = copy.deepcopy(_FULL_FACTS)
    facts["run_id"] = weird
    assert annotate_truth_labels(facts)["global"]["jam:run_id"] == weird


def test_input_facts_not_mutated():
    """⑫ 入参 facts（含 params 中的 set/numpy 标量）不被原地 str 化或盖写。"""
    facts = copy.deepcopy(_FULL_FACTS)
    facts["params"] = {"tags": {"a", "b"}, "peak": np.float32(1.5), "deep": [{"z": 1}]}
    snapshot = copy.deepcopy(facts)
    annotate_truth_labels(facts)
    assert facts == snapshot
    assert isinstance(facts["params"]["tags"], set)
    assert facts["params"]["peak"] is snapshot["params"]["peak"]


def test_optional_defaults_keep_global_six_keys():
    """⑬ clock_ref/params/power_steps 全缺→global 仍六键（clock_ref=None），
    annotations=[]，captures 结构完整——可选事实缺省不抛错。"""
    facts = copy.deepcopy(_FULL_FACTS)
    for key in ("clock_ref", "params", "power_steps"):
        facts.pop(key)
    meta = annotate_truth_labels(facts)
    assert len(meta["global"]) == 6
    assert meta["global"]["jam:clock_ref"] is None
    assert meta["annotations"] == []
    assert meta["captures"][0]["core:frequency"] == facts["freq_hz"]


def test_malformed_power_steps_shape_rejected_as_valueerror():
    """⑭ power_steps 非 list/条目非 dict→ValueError（形状错误仍走 ValueError 家族，
    不逃 TypeError）。"""
    facts = copy.deepcopy(_FULL_FACTS)
    facts["power_steps"] = "not-a-list"
    with pytest.raises(ValueError):
        annotate_truth_labels(facts)
    facts["power_steps"] = [{"step": 1, "target_db": 0.0, "ts": 1_000}, "bogus"]
    with pytest.raises(ValueError):
        annotate_truth_labels(facts)


@pytest.mark.parametrize(
    "bad_rate",
    [0.0, -1_000_000.0, float("nan"), float("inf"), float("-inf"), "1e6", True],
)
def test_sample_rate_domain_rejected_with_value(bad_rate):
    """⑮ B12 中#3：sample_rate ≤0/NaN/±Inf/非数值（bool 不算）→ValueError 附值。"""
    facts = copy.deepcopy(_FULL_FACTS)
    facts["sample_rate"] = bad_rate
    with pytest.raises(ValueError) as ei:
        annotate_truth_labels(facts)
    assert "sample_rate" in str(ei.value)
    assert repr(bad_rate) in str(ei.value) or str(bad_rate) in str(ei.value)


@pytest.mark.parametrize("bad_freq", [-2_400_000_000.0, -0.1, float("nan"), "2.4e9"])
def test_negative_freq_hz_rejected_with_value(bad_freq):
    """⑯ B12 中#3：freq_hz 负值→ValueError 附值（载波非负——负频偏是频谱域
    参数不是载波）；NaN/非数值同拒。"""
    facts = copy.deepcopy(_FULL_FACTS)
    facts["freq_hz"] = bad_freq
    with pytest.raises(ValueError) as ei:
        annotate_truth_labels(facts)
    assert "freq_hz" in str(ei.value)


def test_zero_freq_hz_and_positive_sample_rate_legal():
    """⑰ 域下界合法：freq_hz=0（DC，非负即收）与正常正采样率→正常标注不抛。"""
    facts = copy.deepcopy(_FULL_FACTS)
    facts["freq_hz"] = 0.0
    meta = annotate_truth_labels(facts)
    assert meta["captures"][0]["core:frequency"] == 0.0


# ---------------------------------------------------------------------------
# _backfill_annotation_spans（R106）：录制后按实际样本数回填档位起止
# ---------------------------------------------------------------------------
_BACKFILL_STEPS = [
    {"step": 1, "target_db": -10.0, "ts": 0.0},
    {"step": 2, "target_db": -4.0, "ts": 500.0},
]


def test_backfill_two_steps_evenly_split_window():
    """两档均分：窗口 0..1000ms→1000 样本，档 ts=0/500 → 0..500 / 500..1000，
    末档以窗口 end 为末端；每档携带 style/power/params 且无 no_overlap 标记。"""
    annotations = _backfill_annotation_spans(
        _BACKFILL_STEPS, 1000, {"start_ts": 0.0, "end_ts": 1000.0}
    )
    assert [a["core:sample_start"] for a in annotations] == [0, 500]
    assert [a["core:sample_count"] for a in annotations] == [500, 500]
    assert [a["jam:power_db"] for a in annotations] == [-10.0, -4.0]
    assert all("jam:annotation_status" not in a for a in annotations)


def test_backfill_unsorted_steps_sorted_by_ts_and_carries_metadata():
    """乱序档按 ts 升序重排；style/jam:params 从档条目透传（默认 params={}）。"""
    steps = [
        {"step": 2, "target_db": 3.0, "ts": 800.0, "style": "tone"},
        {"step": 1, "target_db": -1.0, "ts": 200.0, "style": "tone", "params": {"a": 1}},
    ]
    annotations = _backfill_annotation_spans(
        steps, 1000, {"start_ts": 0.0, "end_ts": 1000.0}
    )
    assert [a["core:sample_start"] for a in annotations] == [200, 800]
    assert [a["core:sample_count"] for a in annotations] == [600, 200]
    assert annotations[0]["jam:style"] == "tone"
    assert annotations[0]["jam:params"] == {"a": 1}
    assert annotations[1]["jam:params"] == {}


def test_backfill_clamps_start_and_count_into_sample_domain():
    """夹取：起点为负截 0、起点超域截 num、末端超域截 num；count=末端-起点。"""
    steps = [
        {"step": 0, "target_db": 0.0, "ts": 50.0},
        {"step": 1, "target_db": 0.0, "ts": 150.0},
        {"step": 2, "target_db": 0.0, "ts": 250.0},
    ]
    annotations = _backfill_annotation_spans(
        steps, 100, {"start_ts": 100.0, "end_ts": 200.0}
    )
    starts = [a["core:sample_start"] for a in annotations]
    counts = [a["core:sample_count"] for a in annotations]
    assert starts == [0, 50, 100]
    assert counts == [0, 50, 0]
    # ts 早于窗口起点/晚于窗口终点→no_overlap；窗内档按下一档 ts 定末端
    assert annotations[0]["jam:annotation_status"] == "no_overlap"
    assert "jam:annotation_status" not in annotations[1]
    assert annotations[2]["jam:annotation_status"] == "no_overlap"
    assert all(0 <= a["core:sample_start"] <= 100 for a in annotations)
    assert all(0 <= a["core:sample_count"] <= 100 for a in annotations)


def test_backfill_ts_outside_window_kept_with_no_overlap():
    """ts 越窗（早于 start/晚于 end）→count=0 但保留条目并附 no_overlap；
    窗内档正常回填，不被越窗档污染。"""
    steps = [
        {"step": 0, "target_db": -3.0, "ts": 10.0},
        {"step": 1, "target_db": -6.0, "ts": 500.0},
        {"step": 2, "target_db": -9.0, "ts": 9999.0},
    ]
    annotations = _backfill_annotation_spans(
        steps, 1000, {"start_ts": 100.0, "end_ts": 900.0}
    )
    assert len(annotations) == 3
    assert annotations[0]["core:sample_start"] == 0
    assert annotations[0]["core:sample_count"] == 0
    assert annotations[0]["jam:annotation_status"] == "no_overlap"
    assert annotations[1]["core:sample_start"] == 500
    assert annotations[1]["core:sample_count"] == 500  # 500..900→末端 1000 夹取
    assert "jam:annotation_status" not in annotations[1]
    assert annotations[2]["core:sample_start"] == 1000
    assert annotations[2]["core:sample_count"] == 0
    assert annotations[2]["jam:annotation_status"] == "no_overlap"


@pytest.mark.parametrize(
    "window",
    [
        None,
        {},
        {"start_ts": 0.0},
        {"start_ts": "0", "end_ts": 100.0},
        {"start_ts": 100.0, "end_ts": 100.0},
        {"start_ts": 200.0, "end_ts": 100.0},
        {"start_ts": 0.0, "end_ts": float("nan")},
    ],
)
def test_backfill_no_or_invalid_window_returns_empty(window):
    """无窗口/窗口非法→不生成标注（[]），由写入层落 no_window 状态。"""
    assert _backfill_annotation_spans(_BACKFILL_STEPS, 1000, window) == []


@pytest.mark.parametrize("num_samples", [0, -1, 0.0, -0.5])
def test_backfill_nonpositive_num_samples_returns_empty(num_samples):
    """num_samples≤0（空录制）→[]（不造负/零域标注）。"""
    assert (
        _backfill_annotation_spans(
            _BACKFILL_STEPS, num_samples, {"start_ts": 0.0, "end_ts": 1000.0}
        )
        == []
    )


@pytest.mark.parametrize("steps", [None, [], ()])
def test_backfill_no_power_steps_returns_empty(steps):
    """无功率档（None/空序列）→[]。"""
    assert (
        _backfill_annotation_spans(
            steps, 1000, {"start_ts": 0.0, "end_ts": 1000.0}
        )
        == []
    )


@pytest.mark.parametrize(
    "steps",
    [
        "not-a-list",
        [{"step": 1, "target_db": 0.0, "ts": float("nan")}],
        [{"step": 1, "target_db": 0.0, "ts": float("inf")}],
        [{"step": 1, "target_db": 0.0, "ts": "500"}],
        [{"step": 1, "target_db": 0.0}],
        ["bogus"],
    ],
)
def test_backfill_malformed_steps_or_ts_rejected_valueerror(steps):
    """功率档形状坏/ts 非有限数值→ValueError（不静默造标注）。"""
    with pytest.raises(ValueError):
        _backfill_annotation_spans(
            steps, 1000, {"start_ts": 0.0, "end_ts": 1000.0}
        )


@pytest.mark.parametrize("num_samples", ["1000", float("nan"), float("inf"), True])
def test_backfill_non_numeric_num_samples_rejected_valueerror(num_samples):
    """num_samples 非数值/非有限/bool→ValueError（负值按空录制口径 [] 另测）。"""
    with pytest.raises(ValueError):
        _backfill_annotation_spans(
            _BACKFILL_STEPS, num_samples, {"start_ts": 0.0, "end_ts": 1000.0}
        )


def test_backfill_same_ts_first_span_zero_second_to_window_end():
    """同毫秒档：首档 count=0（下一档同起点），末档跨到窗口 end。"""
    steps = [
        {"step": 1, "target_db": 0.0, "ts": 500.0},
        {"step": 2, "target_db": 0.0, "ts": 500.0},
    ]
    annotations = _backfill_annotation_spans(
        steps, 1000, {"start_ts": 0.0, "end_ts": 1000.0}
    )
    assert [a["core:sample_start"] for a in annotations] == [500, 500]
    assert [a["core:sample_count"] for a in annotations] == [0, 500]


def test_backfill_clamped_span_marks_annotation_clamped():
    """R106：档位 ts 在窗内、但下一档 ts 越窗导致跨度被夹→附 jam:annotation_clamped。"""
    steps = [
        {"step": 1, "target_db": -10.0, "ts": 900.0},
        {"step": 2, "target_db": -20.0, "ts": 1500.0},
    ]
    annotations = _backfill_annotation_spans(
        steps, 1000, {"start_ts": 0.0, "end_ts": 1000.0}
    )
    assert annotations[0]["core:sample_start"] == 900
    assert annotations[0]["core:sample_count"] == 100
    assert annotations[0]["jam:annotation_clamped"] is True
    # 越窗档保持 no_overlap，不附 clamped。
    assert annotations[1]["jam:annotation_status"] == "no_overlap"
    assert "jam:annotation_clamped" not in annotations[1]


# ---------------------------------------------------------------------------
# N3（走查环 2）：块到达序映射——发射窗块在文件头，样本轴按块到达序定位
# （R88 布局「窗内块前置+窗后噪声块在尾」下旧线性口径把标注推到噪声区）
# ---------------------------------------------------------------------------
def _block_mode_annotations(steps, tx_blocks, num_samples):
    """块到达序回填便捷入口：窗口仅作有效性门（块口径不用其端点换算）。"""
    return _backfill_annotation_spans(
        steps, num_samples, {"start_ts": 0.0, "end_ts": 1e9}, tx_blocks=tx_blocks
    )


def test_backfill_tx_blocks_maps_step_into_containing_block_span():
    """验收①核心：档 ts 落在某窗内块的拉取时刻 → span 落在 [块序号×B, 下一块×B)。

    夹具：窗内 K=4 块×每块 B=100 样本 + 窗后 N=3 噪声块（num_samples=700）。
    三档 ts 恰为块 0/2/3 的拉取时刻 → 起点 0/200/300、末端取下一档定位起点
    （末档至窗区 W=400）——span 全在窗区 [0,400)，绝不被推到噪声区 [400,700)。
    """
    tx_blocks = [(100.0, 100), (200.0, 100), (300.0, 100), (400.0, 100)]
    steps = [
        {"step": 0, "target_db": -10.0, "ts": 100.0},  # 块0 拉取时刻
        {"step": 1, "target_db": -5.0, "ts": 300.0},  # 块2 拉取时刻
        {"step": 2, "target_db": 0.0, "ts": 400.0},  # 块3 拉取时刻
    ]
    annotations = _block_mode_annotations(steps, tx_blocks, num_samples=700)
    assert [a["core:sample_start"] for a in annotations] == [0, 200, 300]
    assert [a["core:sample_count"] for a in annotations] == [200, 100, 100]
    # 全部 span 终点 ≤ 窗区样本总数 W=400（窗后噪声块不参与）
    for annotation in annotations:
        end = annotation["core:sample_start"] + annotation["core:sample_count"]
        assert end <= 400 < 700
        assert "jam:annotation_status" not in annotation


def test_backfill_tx_blocks_step_ts_between_blocks_lands_in_next_block():
    """档 ts 落在两块拉取时刻之间 → 定位到其后第一块（信号在该块内被捕获）；
    首档例外按 F1 回贴窗首（块0 在首档事件前拉取=窗首前置块，归属首档）。"""
    tx_blocks = [(100.0, 64), (200.0, 64), (300.0, 64)]
    steps = [
        {"step": 0, "target_db": -3.0, "ts": 150.0},  # 块0/1 之间——首档 F1 回贴 0
        {"step": 1, "target_db": 0.0, "ts": 250.0},  # 块1/2 之间 → 块2（非首档不变）
    ]
    annotations = _block_mode_annotations(steps, tx_blocks, num_samples=300)
    assert [a["core:sample_start"] for a in annotations] == [0, 128]
    assert [a["core:sample_count"] for a in annotations] == [128, 64]  # 末端至 W=192


def test_backfill_tx_blocks_first_step_repin_covers_pre_event_head_block():
    """F1（走查环 3）首档回贴窗首核心回归：窗首信号块在首个档事件前拉取
    （distance R127 装配期 tick 实证形态——唯一信号块 ts 早于全部档 ts）→
    首档起点回贴 0 如实覆盖信号区，次档顺延其真实定位点。"""
    tx_blocks = [(100.0, 4096), (200.0, 256), (210.0, 256)]
    steps = [
        {"step": 0, "target_db": 30.0, "ts": 200.0},  # 晚于信号块 ts=100
        {"step": 1, "target_db": 39.5, "ts": 210.0},
    ]
    annotations = _block_mode_annotations(steps, tx_blocks, num_samples=9000)
    assert [a["core:sample_start"] for a in annotations] == [0, 4352]
    assert [a["core:sample_count"] for a in annotations] == [4352, 256]  # 末端至 W=4608
    assert all("jam:annotation_status" not in a for a in annotations)


def test_backfill_tx_blocks_first_step_outside_window_no_repin():
    """F1 回贴边界：首档越窗（ts 晚于末窗块拉取时刻）不回贴——窗内容先于全部
    档事件、无可归属档，首档保持 W 起点+count=0+no_overlap 如实标注。"""
    tx_blocks = [(100.0, 100), (200.0, 100)]
    steps = [{"step": 0, "target_db": -10.0, "ts": 900.0}]  # 晚于末块 ts=200
    annotations = _block_mode_annotations(steps, tx_blocks, num_samples=800)
    assert annotations[0]["core:sample_start"] == 200  # W=200，未回贴 0
    assert annotations[0]["core:sample_count"] == 0
    assert annotations[0]["jam:annotation_status"] == "no_overlap"


def test_backfill_tx_blocks_step_before_first_block_clamps_to_head():
    """档 ts 早于首窗块拉取时刻（事件盖戳先于首块拉取，生产常态）→ 贴首块起点 0，
    不判 no_overlap（信号确在文件头）。"""
    tx_blocks = [(500.0, 100), (600.0, 100)]
    steps = [
        {"step": 0, "target_db": -10.0, "ts": 480.0},  # 早于首块 ts=500
        {"step": 1, "target_db": 0.0, "ts": 600.0},
    ]
    annotations = _block_mode_annotations(steps, tx_blocks, num_samples=500)
    assert [a["core:sample_start"] for a in annotations] == [0, 100]
    assert [a["core:sample_count"] for a in annotations] == [100, 100]
    assert all("jam:annotation_status" not in a for a in annotations)


def test_backfill_tx_blocks_step_after_last_block_no_overlap_zero_count():
    """档 ts 晚于末窗块拉取时刻（窗后噪声期事件）→ count=0 + no_overlap，
    起点夹到窗区末端 W（该档信号未入录音，如实标注）。"""
    tx_blocks = [(100.0, 100), (200.0, 100)]
    steps = [
        {"step": 0, "target_db": -10.0, "ts": 100.0},
        {"step": 1, "target_db": 0.0, "ts": 900.0},  # 晚于末块 ts=200
    ]
    annotations = _block_mode_annotations(steps, tx_blocks, num_samples=800)
    assert annotations[0]["core:sample_start"] == 0
    assert annotations[0]["core:sample_count"] == 200  # 末端被下一档定位点夹到 W=200
    assert annotations[1]["core:sample_start"] == 200
    assert annotations[1]["core:sample_count"] == 0
    assert annotations[1]["jam:annotation_status"] == "no_overlap"


def test_backfill_tx_blocks_same_ts_first_zero_second_to_window_end():
    """同毫秒档（块口径）：首档按 F1 回贴窗首覆盖前置块（原 count=0 口径随
    F1 进位——前置块归属首档），次档同定位起点、跨到窗区末端 W。"""
    tx_blocks = [(100.0, 80), (200.0, 80)]
    steps = [
        {"step": 1, "target_db": 0.0, "ts": 150.0},
        {"step": 2, "target_db": 3.0, "ts": 150.0},
    ]
    annotations = _block_mode_annotations(steps, tx_blocks, num_samples=600)
    assert [a["core:sample_start"] for a in annotations] == [0, 80]
    assert [a["core:sample_count"] for a in annotations] == [80, 80]  # 末端至 W=160


def test_backfill_tx_blocks_window_samples_exceed_num_samples_clamped():
    """夹取保留：窗块样本和 > num_samples（合成/截断入参）→ 起止夹进
    [0, num_samples] 且附 jam:annotation_clamped。"""
    tx_blocks = [(100.0, 60), (200.0, 60)]  # W=120 > num_samples=100
    steps = [
        {"step": 0, "target_db": -10.0, "ts": 100.0},
        {"step": 1, "target_db": 0.0, "ts": 200.0},
    ]
    annotations = _block_mode_annotations(steps, tx_blocks, num_samples=100)
    assert [a["core:sample_start"] for a in annotations] == [0, 60]
    assert [a["core:sample_count"] for a in annotations] == [60, 40]  # 末端 120→夹 100
    assert annotations[1]["jam:annotation_clamped"] is True


def test_backfill_tx_blocks_empty_falls_back_to_linear():
    """tx_blocks 缺省/空 → 线性口径不变（既有 R106 语义回归）。"""
    steps = [
        {"step": 1, "target_db": 0.0, "ts": 0.0},
        {"step": 2, "target_db": 0.0, "ts": 500.0},
    ]
    window = {"start_ts": 0.0, "end_ts": 1000.0}
    assert _backfill_annotation_spans(steps, 1000, window, tx_blocks=[]) == (
        _backfill_annotation_spans(steps, 1000, window)
    )


@pytest.mark.parametrize(
    "tx_blocks",
    [
        "not-a-list",
        [(100.0, 10), "bogus"],
        [(100.0,)],  # 非二元组
        [("x", 10)],  # ts 非数值
        [(float("nan"), 10)],  # ts 非有限
        [(100.0, -1)],  # 负样本数
        [(100.0, 10.5)],  # 非整数样本数
        [(100.0, True)],  # bool 拒
    ],
)
def test_backfill_malformed_tx_blocks_rejected_valueerror(tx_blocks):
    """tx_blocks 形状坏（非 list/条目非二元组/ts 非有限/样本数非法）→ ValueError。"""
    steps = [{"step": 0, "target_db": 0.0, "ts": 100.0}]
    with pytest.raises(ValueError):
        _backfill_annotation_spans(
            steps, 1000, {"start_ts": 0.0, "end_ts": 1000.0}, tx_blocks=tx_blocks
        )


@pytest.mark.parametrize("steps", [None, []])
def test_backfill_tx_blocks_no_steps_returns_empty(steps):
    """块口径同样：无功率档（None/空）→ []（先于 tx_blocks 校验短路）。"""
    assert _block_mode_annotations(steps, [(100.0, 10)], num_samples=100) == []


def test_backfill_tx_blocks_malformed_steps_still_rejected():
    """块口径不弱化既有拒错：坏条目/坏 ts 仍 ValueError。"""
    with pytest.raises(ValueError):
        _block_mode_annotations(["bogus"], [(100.0, 10)], num_samples=100)
    with pytest.raises(ValueError):
        _block_mode_annotations(
            [{"step": 0, "target_db": 0.0, "ts": "x"}], [(100.0, 10)], num_samples=100
        )
