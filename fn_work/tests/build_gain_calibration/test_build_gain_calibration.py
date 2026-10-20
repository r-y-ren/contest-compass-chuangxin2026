"""build_gain_calibration 对抗测试：单调建表/幂等重建、非单调与非法值拒用、【待实测】占位、loader 集成往返。"""
from __future__ import annotations

import json
import os

import pytest

from src.build_gain_calibration.build_gain_calibration import (
    CalibrationError,
    build_gain_calibration,
)
from src.shared.load_calibration_table import load_calibration_table

_MONOTONE_FIVE = [
    {"gain_step": 0, "power_dbm": -20.0},
    {"gain_step": 1, "power_dbm": -12.5},
    {"gain_step": 2, "power_dbm": -6.0},
    {"gain_step": 3, "power_dbm": 0.5},
    {"gain_step": 4, "power_dbm": 3.0},
]
_MONOTONE_FIVE_ENTRIES = {
    "0": {"power_dbm": -20.0},
    "1": {"power_dbm": -12.5},
    "2": {"power_dbm": -6.0},
    "3": {"power_dbm": 0.5},
    "4": {"power_dbm": 3.0},
}


def _with_out_path(measurements: list, out_path) -> list:
    """返回首测点携带 out_path 的测量副本（非 dict 元素原样透传）。"""
    copied = [dict(point) if isinstance(point, dict) else point for point in measurements]
    copied[0]["out_path"] = str(out_path)
    return copied


def test_gain_calibration_monotone_five_points_builds_table_with_expected_content(tmp_path):
    """① 5 点单调→建表：返回字段齐全、文件内容恰为档位→power_dbm 映射。"""
    out = tmp_path / "gain.json"
    result = build_gain_calibration(_with_out_path(_MONOTONE_FIVE, out))
    assert result == {
        "table_path": str(out),
        "points": 5,
        "placeholder": False,
        "monotonic": True,
    }
    assert json.loads(out.read_text(encoding="utf-8")) == _MONOTONE_FIVE_ENTRIES


def test_gain_calibration_rebuild_is_byte_identical(tmp_path):
    """①b 幂等重建：同输入两次调用，表文件字节一致、返回一致。"""
    out = tmp_path / "gain.json"
    measurements = _with_out_path(_MONOTONE_FIVE, out)
    first = build_gain_calibration(measurements)
    first_text = out.read_text(encoding="utf-8")
    second = build_gain_calibration(measurements)
    assert second == first
    assert out.read_text(encoding="utf-8") == first_text


def test_gain_calibration_midpoint_drop_rejected_with_summary(tmp_path):
    """② 中点下降→CalibrationError 拒用，文案含违例摘要（档位/降幅），且不落表。"""
    out = tmp_path / "gain.json"
    dropping = [
        {"gain_step": "L1", "power_dbm": 0.0},
        {"gain_step": "L2", "power_dbm": 10.0},
        {"gain_step": "L3", "power_dbm": 7.0},
        {"gain_step": "L4", "power_dbm": 12.0},
    ]
    with pytest.raises(CalibrationError, match="非单调") as excinfo:
        build_gain_calibration(_with_out_path(dropping, out))
    message = str(excinfo.value)
    assert "L3" in message and "7" in message and "10" in message
    assert not out.exists()


def test_gain_calibration_nan_power_rejected(tmp_path):
    """③ NaN 功率→CalibrationError（形状错单独文案），不落表。"""
    out = tmp_path / "gain.json"
    poisoned = [
        {"gain_step": "L1", "power_dbm": 0.0},
        {"gain_step": "L2", "power_dbm": float("nan")},
    ]
    with pytest.raises(CalibrationError, match="形状非法"):
        build_gain_calibration(_with_out_path(poisoned, out))
    assert not out.exists()


def test_gain_calibration_inf_power_rejected(tmp_path):
    """③b inf 功率→CalibrationError（非有限实数按形状错拒用）。"""
    out = tmp_path / "gain.json"
    poisoned = [
        {"gain_step": "L1", "power_dbm": float("-inf")},
        {"gain_step": "L2", "power_dbm": 1.0},
    ]
    with pytest.raises(CalibrationError, match="形状非法"):
        build_gain_calibration(_with_out_path(poisoned, out))


def test_gain_calibration_bool_power_rejected(tmp_path):
    """③c True 功率（bool 不作量值）→CalibrationError。"""
    out = tmp_path / "gain.json"
    poisoned = [
        {"gain_step": "L1", "power_dbm": True},
        {"gain_step": "L2", "power_dbm": 2.0},
    ]
    with pytest.raises(CalibrationError, match="形状非法"):
        build_gain_calibration(_with_out_path(poisoned, out))


def test_gain_calibration_empty_sequence_rejected(tmp_path):
    """④ 空序列→CalibrationError（样本不足）。"""
    with pytest.raises(CalibrationError, match="样本不足"):
        build_gain_calibration([])


def test_gain_calibration_none_writes_placeholder_table(tmp_path, monkeypatch):
    """⑤ None→【待实测】占位表：entries 空且 placeholder=True，无任何预写数字。"""
    monkeypatch.chdir(tmp_path)
    result = build_gain_calibration(None)
    assert result["placeholder"] is True
    assert result["points"] == 0
    assert result["table_path"] == os.path.join("fn_work", "calibrations", "gain.json")
    placeholder_file = tmp_path / "fn_work" / "calibrations" / "gain.json"
    text = placeholder_file.read_text(encoding="utf-8")
    assert json.loads(text) == {}
    assert not any(ch.isdigit() for ch in text), "占位表禁止预写任何数字"


def test_gain_calibration_single_point_rejected(tmp_path):
    """⑥ 单点→CalibrationError（样本不足，<2 点）。"""
    out = tmp_path / "gain.json"
    with pytest.raises(CalibrationError, match="样本不足"):
        build_gain_calibration(_with_out_path([{"gain_step": "L1", "power_dbm": 1.0}], out))
    assert not out.exists()


def test_gain_calibration_custom_out_path_with_directory_autocreate(tmp_path):
    """⑦ measurements 携带 out_path 自定义到 tmp_path 深层不存在的目录→自动建目录落表。"""
    out = tmp_path / "nested" / "deep" / "gain.json"
    result = build_gain_calibration(_with_out_path(_MONOTONE_FIVE, out))
    assert result["table_path"] == str(out)
    assert out.is_file()
    assert json.loads(out.read_text(encoding="utf-8")) == _MONOTONE_FIVE_ENTRIES


def test_gain_calibration_placeholder_flag_matches_file_content(tmp_path, monkeypatch):
    """⑧ 占位标志与文件内容一致：placeholder=False 文件恰含实测条目；True 文件为空表。"""
    measured_out = tmp_path / "measured" / "gain.json"
    measured = build_gain_calibration(_with_out_path(_MONOTONE_FIVE, measured_out))
    assert measured["placeholder"] is False
    assert json.loads(measured_out.read_text(encoding="utf-8")) == _MONOTONE_FIVE_ENTRIES

    placeholder_cwd = tmp_path / "placeholder_cwd"
    placeholder_cwd.mkdir()
    monkeypatch.chdir(placeholder_cwd)
    placeholder = build_gain_calibration(None)
    assert placeholder["placeholder"] is True
    placeholder_file = tmp_path / "placeholder_cwd" / "fn_work" / "calibrations" / "gain.json"
    assert json.loads(placeholder_file.read_text(encoding="utf-8")) == {}


def test_gain_calibration_load_calibration_table_round_trip(tmp_path):
    """⑨ 集成：建表后 load_calibration_table 能读回且 entries 相等。"""
    cal_dir = tmp_path / "calibrations"
    build_gain_calibration(_with_out_path(_MONOTONE_FIVE, cal_dir / "gain.json"))
    view = load_calibration_table("gain", {"calibration_dir": str(cal_dir)})
    assert view["placeholder"] is False
    assert view["name"] == "gain"
    assert view["source"] == str(cal_dir / "gain.json")
    assert dict(view["entries"]) == _MONOTONE_FIVE_ENTRIES


def test_gain_calibration_duplicate_step_labels_rejected(tmp_path):
    """⑩ str(gain_step) 序列化后档位重复（'1' 与 1）→CalibrationError，防 JSON 键静默塌缩。"""
    out = tmp_path / "gain.json"
    duplicated = [
        {"gain_step": "1", "power_dbm": 0.0},
        {"gain_step": 1, "power_dbm": 5.0},
    ]
    with pytest.raises(CalibrationError, match="重复"):
        build_gain_calibration(_with_out_path(duplicated, out))
    assert not out.exists()


def test_gain_calibration_malformed_point_shape_rejected(tmp_path):
    """⑪ 测点结构非法（缺字段/非 dict）→CalibrationError 形状文案。"""
    out = tmp_path / "gain.json"
    missing_key = [
        {"gain_step": "L1", "power_dbm": 0.0},
        {"power_dbm": 5.0},
    ]
    with pytest.raises(CalibrationError, match="形状非法"):
        build_gain_calibration(_with_out_path(missing_key, out))
    non_dict = [
        {"gain_step": "L1", "power_dbm": 0.0},
        "L2",
    ]
    with pytest.raises(CalibrationError, match="形状非法"):
        build_gain_calibration(_with_out_path(non_dict, out))
    assert not out.exists()


def test_gain_calibration_non_list_measurements_rejected(tmp_path):
    """⑫ measurements 非 list/None（str/dict/int）→CalibrationError。"""
    for bad in ("L1", {"gain_step": "L1", "power_dbm": 1.0}, 42):
        with pytest.raises(CalibrationError, match="形状非法"):
            build_gain_calibration(bad)


def test_gain_calibration_default_out_path_under_cwd(tmp_path, monkeypatch):
    """⑬ 缺省输出路径 'fn_work/calibrations/gain.json'（相对当前目录）且目录自动创建。"""
    monkeypatch.chdir(tmp_path)
    result = build_gain_calibration(_MONOTONE_FIVE)
    expected = tmp_path / "fn_work" / "calibrations" / "gain.json"
    assert result["table_path"] == os.path.join("fn_work", "calibrations", "gain.json")
    assert json.loads(expected.read_text(encoding="utf-8")) == _MONOTONE_FIVE_ENTRIES


def test_gain_calibration_default_path_cwd_relative_mismatch_with_dashboard_root(
    tmp_path, monkeypatch
):
    """⑭ R101 路径错位钉住（行为不改）：builder 缺省路径 cwd 相对——cwd=fn_work 时
    落 `fn_work/fn_work/calibrations/gain.json`（双层），而 loader/看板锚定仓库根
    `fn_work/calibrations`，两处互相读不到；cwd=仓库根时同一缺省路径才与看板同落点。"""
    repo = tmp_path / "repo"
    (repo / "fn_work" / "calibrations").mkdir(parents=True)
    dashboard_path = repo / "fn_work" / "calibrations" / "gain.json"
    doubled_path = repo / "fn_work" / "fn_work" / "calibrations" / "gain.json"

    # cwd=fn_work（常见运行目录）：builder 写双层，看板锚定处仍缺失
    monkeypatch.chdir(repo / "fn_work")
    result = build_gain_calibration(_MONOTONE_FIVE)
    assert result["table_path"] == os.path.join("fn_work", "calibrations", "gain.json")
    assert doubled_path.is_file()
    assert not dashboard_path.exists()
    view = load_calibration_table(
        "gain",
        {"calibration_dir": str(repo / "fn_work" / "calibrations")},
        placeholder=True,
    )
    assert view["placeholder"] is True

    # cwd=仓库根：同一缺省路径与看板锚定处重合（对照——错位只在非仓库根 cwd）
    monkeypatch.chdir(repo)
    build_gain_calibration(_MONOTONE_FIVE)
    assert dashboard_path.is_file()
    view = load_calibration_table(
        "gain",
        {"calibration_dir": str(repo / "fn_work" / "calibrations")},
        placeholder=False,
    )
    assert view["placeholder"] is False
    assert dict(view["entries"]) == _MONOTONE_FIVE_ENTRIES


# ---------------------------------------------------------------------------
# B2 对抗审查缺陷回归（高#1/#6/中#8）
# ---------------------------------------------------------------------------

def test_defect_b2_huge_int_power_rejected_via_calibration_error(tmp_path):
    """高#1 连带：10**400 功率经 check_monotonicity 形状违例进入 CalibrationError 通道（守卫恢复可达），不抛 OverflowError。"""
    out = tmp_path / "gain.json"
    poisoned = [
        {"gain_step": "L1", "power_dbm": 0.0},
        {"gain_step": "L2", "power_dbm": 10**400},
    ]
    with pytest.raises(CalibrationError, match="超大"):
        build_gain_calibration(_with_out_path(poisoned, out))
    assert not out.exists()


def test_defect_b2_out_path_existing_directory_rejected(tmp_path):
    """高#6：out_path 指向已存在目录 → CalibrationError（文案含路径），而非裸 IsADirectoryError。"""
    out_dir = tmp_path / "as_dir"
    out_dir.mkdir()
    with pytest.raises(CalibrationError) as excinfo:
        build_gain_calibration(_with_out_path(_MONOTONE_FIVE, out_dir))
    assert str(out_dir) in str(excinfo.value)


@pytest.mark.parametrize(
    "first_step, second_step, pattern",
    [
        ("20", "20.0", "数值等价"),
        (20, 20.0, "数值等价"),
        ("20", 20, "重复"),  # str(20)=="20"：精确字符串重复通道
    ],
)
def test_defect_b2_numeric_equivalent_step_labels_rejected(tmp_path, first_step, second_step, pattern):
    """中#8：'20'/'20.0'/20 数值等价同档 → CalibrationError，文案注明两档位表示，不落表。"""
    out = tmp_path / "gain.json"
    duplicated = [
        {"gain_step": first_step, "power_dbm": 0.0},
        {"gain_step": second_step, "power_dbm": 5.0},
    ]
    with pytest.raises(CalibrationError, match=pattern) as excinfo:
        build_gain_calibration(_with_out_path(duplicated, out))
    if pattern == "数值等价":
        message = str(excinfo.value)
        assert "'20'" in message and "'20.0'" in message  # 两种档位表示均注明
    assert not out.exists()
