"""attach_kpi_to_annotations 单测（R189，演进轮⑭ B109）：nrf24／esp32 逐条新写七个键且取值逐键等于事件／sim 只写
jam:kpi_source／None 与不认识的取值不写键、计数 0／标注多于格、格多于标注只对到较短者／按档序号对齐
（事件乱序、标注条目非 dict 时下标照占位）／入参不被改动／既有 KPI 键被覆盖／无 judge_window 事件不写／
入参非 list 拒收。

纯函数直测，事件全部合成（judge_window 事件体的形状同 summarize_judge_window 的 14 键，另带 type 与
盖戳键）；per_mean 取双精度全长有效数字的值——四舍五入到任何有限位都会变，用来钉"照抄不四舍五入"。
不碰硬件、不落盘。
"""
from __future__ import annotations

import copy
import json

import pytest

from src.write_sigmf_recording.attach_kpi_to_annotations import attach_kpi_to_annotations

#: 七个 KPI 键与写入顺序。
_KPI_KEYS = [
    "jam:kpi_source",
    "jam:per",
    "jam:n_judged",
    "jam:n_frames",
    "jam:n_sent",
    "jam:n_lost",
    "jam:comparable",
]

#: 三档各自的读数（下标＝档序号）：(level_db, n_frames, n_judged, n_sent, n_lost, per_mean, comparable)。
#: 第 2 档没有包级计数（n_sent／n_lost 为 None）；per_mean 与 0.1＋0.2 一类取值保留全长有效数字。
_READINGS = [
    (-20.0, 12, 12, 50, 0, 0.0, True),
    (-10.0, 10, 10, 30, 2, 0.06666666666666667, True),
    (-5.0, 8, 3, None, None, 0.30000000000000004, False),
]


def _judge_window(index: int, **overrides) -> dict:
    """合成一条带档序号的 judge_window 事件：形状同 summarize_judge_window 的 14 键，另带盖戳键；
    读数取 _READINGS[index]，overrides 覆盖任意键。"""
    level_db, n_frames, n_judged, n_sent, n_lost, per_mean, comparable = _READINGS[index]
    tx_start = 1000.5 * (index + 1)
    event = {
        "type": "judge_window",
        "level_index": index,
        "level_db": level_db,
        "n_frames": n_frames,
        "n_judged": n_judged,
        "n_sent": n_sent,
        "n_lost": n_lost,
        "per_mean": per_mean,
        "wilson95": [0.0, 0.1],
        "ci_basis": "packets",
        "comparable": comparable,
        "incomparable_reason": None if comparable else "insufficient_judged_frames",
        "tx_start_ts": tx_start,
        "tx_stop_ts": tx_start + 3664.5,
        "exposed_frames": n_frames,
        "ts": int(tx_start) + 3665,
        "wallclock": "2026-11-26T09:00:00.000",
    }
    event.update(overrides)
    return event


def _events() -> list[dict]:
    """三条 judge_window 事件乱序给（档 2、档 0、档 1），夹一条 power_step 与一条基线窗事件。"""
    return [
        _judge_window(2),
        {"type": "power_step", "level_index": 0, "level_db": -20.0, "ts": 900},
        _judge_window(0),
        _judge_window(1),
        _judge_window(0, level_index=None, level_db=None),  # 基线窗：没有档序号，不进格
    ]


def _annotations(count: int = 3) -> list[dict]:
    """count 条标注（录音标注的形状，各条读数随下标不同）；下标即档序号。"""
    return [
        {
            "core:sample_start": index * 1000,
            "core:sample_count": 800,
            "jam:style": "bln",
            "jam:power_db": -20.0 + 5.0 * index,
            "jam:params": {"bw_mhz": 2.0},
        }
        for index in range(count)
    ]


def _expected_kpi(index: int, kpi_source: str) -> dict:
    """第 index 档应有的 KPI 键值（按 _READINGS 手写映射，不借被测函数的内部表）。"""
    _, n_frames, n_judged, n_sent, n_lost, per_mean, comparable = _READINGS[index]
    return {
        "jam:kpi_source": kpi_source,
        "jam:per": per_mean,
        "jam:n_judged": n_judged,
        "jam:n_frames": n_frames,
        "jam:n_sent": n_sent,
        "jam:n_lost": n_lost,
        "jam:comparable": comparable,
    }


@pytest.mark.parametrize("kpi_source", ["nrf24", "esp32"])
def test_hardware_source_writes_seven_keys_copied_from_events(kpi_source):
    """三档 cells＋三条标注，nrf24／esp32：每条新写七个键（顺序钉住），取值逐键等于事件
    （per 照抄不四舍五入、None 也照写），其余键不动；计数 3；结果可 JSON 序列化。"""
    annotations = _annotations()

    merged, written = attach_kpi_to_annotations(annotations, _events(), kpi_source=kpi_source)

    assert written == 3
    assert len(merged) == 3
    for index in range(3):
        expected = _expected_kpi(index, kpi_source)
        assert {key: merged[index][key] for key in _KPI_KEYS} == expected
        assert list(merged[index]) == list(annotations[index]) + _KPI_KEYS
        assert {k: v for k, v in merged[index].items() if k not in _KPI_KEYS} == annotations[index]
    assert json.loads(json.dumps(merged)) == merged


def test_hardware_source_aligns_by_level_index_not_event_order():
    """按档序号对齐：事件乱序给，第 k 条标注对的仍是档序号 k 的格（per 逐档不同，错位即红）。"""
    merged, _ = attach_kpi_to_annotations(_annotations(), _events(), kpi_source="nrf24")

    assert [annotation["jam:per"] for annotation in merged] == [reading[5] for reading in _READINGS]
    assert merged[0]["jam:n_sent"] == 50 and merged[2]["jam:n_sent"] is None
    assert merged[1]["jam:n_lost"] == 2


def test_sim_source_writes_only_kpi_source():
    """sim：每条只多一个 jam:kpi_source="sim"，不写任何数值；计数 3。"""
    annotations = _annotations()

    merged, written = attach_kpi_to_annotations(annotations, _events(), kpi_source="sim")

    assert written == 3
    assert merged == [{**annotation, "jam:kpi_source": "sim"} for annotation in annotations]


@pytest.mark.parametrize(
    "kpi_source",
    [None, "", "unknown", "NRF24", "nr f24", 0, True, ["sim"]],
    ids=["None", "empty", "unknown", "upper", "typo", "zero", "bool", "list"],
)
def test_missing_or_unknown_source_writes_nothing(kpi_source):
    """kpi_source 为 None 或不认识的取值：标注不变（逐键相等）、不写任何键、计数 0。"""
    merged, written = attach_kpi_to_annotations(_annotations(), _events(), kpi_source=kpi_source)

    assert written == 0
    assert merged == _annotations()
    assert all("jam:kpi_source" not in annotation for annotation in merged)


def test_more_annotations_than_cells_keeps_extra_annotations_verbatim():
    """标注多于格：只对到较短的格数（2），多出的标注原样保留、不计数。"""
    annotations = _annotations(4)
    events = [_judge_window(0), _judge_window(1)]

    merged, written = attach_kpi_to_annotations(annotations, events, kpi_source="nrf24")

    assert written == 2
    paired = [
        {**annotation, **_expected_kpi(index, "nrf24")}
        for index, annotation in enumerate(annotations[:2])
    ]
    assert merged[:2] == paired
    assert merged[2:] == annotations[2:]


def test_more_cells_than_annotations_pairs_to_shorter():
    """格多于标注：只对到较短的标注数（2），第 3 格没有标注可挂；计数 2。"""
    annotations = _annotations(2)

    merged, written = attach_kpi_to_annotations(annotations, _events(), kpi_source="esp32")

    assert written == 2
    assert merged == [
        {**annotation, **_expected_kpi(index, "esp32")}
        for index, annotation in enumerate(annotations)
    ]


def test_inputs_not_modified():
    """入参不被改动：标注列表与事件列表调用后与调用前的深拷贝逐层相等，返回的 dict 是新的。"""
    annotations = _annotations()
    events = _events()
    annotations_before = copy.deepcopy(annotations)
    events_before = copy.deepcopy(events)

    merged, _ = attach_kpi_to_annotations(annotations, events, kpi_source="nrf24")

    assert annotations == annotations_before
    assert events == events_before
    assert merged is not annotations
    assert all(new is not old for new, old in zip(merged, annotations))


def test_existing_kpi_keys_are_overwritten():
    """新写口径：标注上已有的同名键（含过期的 jam:kpi_source）被本次的值覆盖，不相干的键不动。"""
    annotations = _annotations()
    annotations[0].update(
        {"jam:kpi_source": "sim", "jam:per": 0.5, "jam:n_sent": 999, "jam:keep_me": 1}
    )

    merged, written = attach_kpi_to_annotations(annotations, _events(), kpi_source="nrf24")

    assert written == 3
    assert {key: merged[0][key] for key in _KPI_KEYS} == _expected_kpi(0, "nrf24")
    assert merged[0]["jam:keep_me"] == 1


def test_non_dict_annotation_kept_verbatim_and_still_occupies_its_index():
    """条目不是 dict 的标注原样保留（同一个对象）、不计数；它的下标照占位——之后的标注
    仍对自己的下标对格（第 2 条对档序号 2）。"""
    stray = "not-a-dict"
    annotations = [_annotations()[0], stray, _annotations()[2]]

    merged, written = attach_kpi_to_annotations(annotations, _events(), kpi_source="nrf24")

    assert written == 2
    assert merged[1] is stray
    assert merged[0] == {**annotations[0], **_expected_kpi(0, "nrf24")}
    assert merged[2] == {**annotations[2], **_expected_kpi(2, "nrf24")}


def test_no_judge_window_events_writes_nothing():
    """事件里没有带档序号的 judge_window（只有 power_step 与基线窗）→ 无格可对：不写键、计数 0。"""
    events = [
        {"type": "power_step", "level_index": 0, "level_db": -20.0, "ts": 900},
        _judge_window(0, level_index=None, level_db=None),
    ]

    for kpi_source in ("nrf24", "esp32", "sim"):
        merged, written = attach_kpi_to_annotations(_annotations(), events, kpi_source=kpi_source)
        assert written == 0
        assert merged == _annotations()


def test_empty_annotations():
    """没有标注 → ([], 0)，不抛。"""
    assert attach_kpi_to_annotations([], _events(), kpi_source="nrf24") == ([], 0)
    assert attach_kpi_to_annotations([], [], kpi_source="sim") == ([], 0)


@pytest.mark.parametrize(
    "annotations, events, named",
    [("x", [], "annotations"), ([], "x", "events")],
    ids=["annotations_not_list", "events_not_list"],
)
def test_non_list_arguments_rejected(annotations, events, named):
    """annotations／events 非 list → TypeError，消息点名参数（kpi_source 为 None 时同样拒）。"""
    with pytest.raises(TypeError, match=named):
        attach_kpi_to_annotations(annotations, events, kpi_source="nrf24")
    with pytest.raises(TypeError, match=named):
        attach_kpi_to_annotations(annotations, events)
