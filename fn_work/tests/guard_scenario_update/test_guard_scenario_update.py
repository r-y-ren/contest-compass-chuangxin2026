"""guard_scenario_update 行为测试（R103）：丢带/丢键拒绝、allow_drop 显式放行、
未知字段保留、解析失败如实报错。

用例名统一 test_guard_scenario_update_ 前缀。
"""
from __future__ import annotations

import pytest

from src.guard_scenario_update.guard_scenario_update import guard_scenario_update

#: 旧场景：双频段 + 表单不表达键（components/tx_gain_db/judge_per_threshold/
#: record/declarations）——覆盖执行信封与声明块。
_OLD = """\
# desc: 原场景
style: composite
fs: 1000000
power_dbm: -20
duration_s: 1
components:
  - {style: tone, fs: 1000000, power_dbm: -20}
tx_gain_db: 12.5
judge_per_threshold: 0.1
record: true
backend: sim
bands:
  - [2400.0, 2483.5]
  - [5725.0, 5829.0]
shielded_box: true
dut_scope: self_built
declarations:
  shielded_box: true
  dut_scope: self_built
"""

#: 正常编辑：保留全部旧字段，仅改 power——不得误报。
_NEW_KEEP_ALL = _OLD.replace("power_dbm: -20", "power_dbm: -21")


def test_guard_scenario_update_keeps_all_fields_passes():
    """① 保留全部频段与顶层键（只改值）→ok=True，零丢失。"""
    result = guard_scenario_update(_OLD, _NEW_KEEP_ALL)
    assert result == {"ok": True, "dropped_bands": [], "dropped_keys": []}


def test_guard_scenario_update_new_extra_keys_allowed():
    """② 新内容多出的键合法（只禁止旧有新无）。"""
    new = _NEW_KEEP_ALL + "extra_knob: 1\n"
    assert guard_scenario_update(_OLD, new)["ok"] is True


def test_guard_scenario_update_dropped_band_rejected():
    """③ 新内容丢一个频段→ok=False，dropped_bands 原值列出，其余键不误报。"""
    new = _NEW_KEEP_ALL.replace("  - [5725.0, 5829.0]\n", "")
    result = guard_scenario_update(_OLD, new)
    assert result["ok"] is False
    assert result["dropped_bands"] == [[5725.0, 5829.0]]
    assert result["dropped_keys"] == []


def test_guard_scenario_update_same_count_different_band_rejected():
    """④ 数量不变但换带（多重集差）同样算丢带——仅数量比较不够。"""
    old = "style: tone\nbands: [[2400.0, 2483.5], [5725.0, 5829.0]]\n"
    new = "style: tone\nbands: [[2400.0, 2483.5], [2400.0, 2483.5]]\n"
    result = guard_scenario_update(old, new)
    assert result["ok"] is False
    assert result["dropped_bands"] == [[5725.0, 5829.0]]


def test_guard_scenario_update_band_identity_structural():
    """⑤ 结构等价：int/float 同带、列表元组同带、频段重排不误报。"""
    old = "style: tone\nbands: [[2400, 2483.5], [5725.0, 5829]]\n"
    new = "style: tone\nbands:\n  - [5725, 5829.0]\n  - [2400.0, 2483.5]\n"
    assert guard_scenario_update(old, new)["ok"] is True


def test_guard_scenario_update_dropped_keys_listed_sorted():
    """⑥ 丢 components/tx_gain_db/judge_per_threshold/record/声明块→ok=False
    且 dropped_keys 逐个列出（排序稳定），bands 不重复计入键清单。"""
    new = """\
style: composite
fs: 1000000
power_dbm: -20
duration_s: 1
backend: sim
bands:
  - [2400.0, 2483.5]
  - [5725.0, 5829.0]
shielded_box: true
dut_scope: self_built
"""
    result = guard_scenario_update(_OLD, new)
    assert result["ok"] is False
    assert result["dropped_keys"] == [
        "components",
        "declarations",
        "judge_per_threshold",
        "record",
        "tx_gain_db",
    ]
    assert "bands" not in result["dropped_keys"]
    assert result["dropped_bands"] == []


def test_guard_scenario_update_allow_drop_explicit_true():
    """⑦ allow_drop=True 显式放行：ok=True，但 dropped_* 仍如实报告供审计。"""
    new = "style: tone\nfs: 1000000\nbands: [[2400.0, 2483.5]]\n"
    result = guard_scenario_update(_OLD, new, allow_drop=True)
    assert result["ok"] is True
    assert result["dropped_bands"] == [[5725.0, 5829.0]]
    assert set(result["dropped_keys"]) >= {
        "components",
        "declarations",
        "judge_per_threshold",
        "record",
        "tx_gain_db",
    }


def test_guard_scenario_update_allow_drop_false_by_default():
    """⑧ 缺省不在场即拒绝：allow_drop=False 与不传等价。"""
    new = "style: tone\nfs: 1000000\n"
    assert guard_scenario_update(_OLD, new)["ok"] is False
    assert guard_scenario_update(_OLD, new, allow_drop=False)["ok"] is False


def test_guard_scenario_update_missing_bands_in_new_drops_all():
    """⑨ 新内容整段缺 bands→旧频段全部计入 dropped_bands。"""
    old = "style: tone\nbands: [[2400.0, 2483.5]]\n"
    new = "style: tone\n"
    result = guard_scenario_update(old, new)
    assert result["ok"] is False
    assert result["dropped_bands"] == [[2400.0, 2483.5]]


def test_guard_scenario_update_old_missing_bands_repairable():
    """⑩ 旧文无 bands（坏场景修复路径）：不伪造丢带，可写入带频段的新内容。"""
    old = "style: tone\nfs: 1000000\n"
    new = "style: tone\nfs: 1000000\nbands: [[2400.0, 2483.5]]\n"
    assert guard_scenario_update(old, new) == {
        "ok": True,
        "dropped_bands": [],
        "dropped_keys": [],
    }


@pytest.mark.parametrize(
    "old,new,needle",
    [
        ("style: [unclosed\n", "style: tone\n", "旧场景"),
        ("style: tone\n", "style: [unclosed\n", "新场景"),
        ("", "style: tone\n", "旧场景"),
        ("- just\n- a list\n", "style: tone\n", "旧场景"),
        ("style: tone\n", "- 1\n- 2\n", "新场景"),
        ("style: tone\nbands: not-a-list\n", "style: tone\n", "旧场景"),
        ("style: tone\n", "style: tone\nbands: not-a-list\n", "新场景"),
    ],
)
def test_guard_scenario_update_parse_or_shape_error_named(old, new, needle):
    """⑪ 解析失败/顶层非映射/bands 形状错→ValueError，消息点名侧别（不静默放行）。"""
    with pytest.raises(ValueError) as ei:
        guard_scenario_update(old, new)
    assert needle in str(ei.value)


@pytest.mark.parametrize("bad_text", [None, 42, b"style: tone\n"])
def test_guard_scenario_update_non_str_text_rejected(bad_text):
    """⑫ 文本非 str→ValueError（旧侧先报）。"""
    with pytest.raises(ValueError):
        guard_scenario_update(bad_text, "style: tone\n")


@pytest.mark.parametrize("bad_allow", [1, "true", None, [True]])
def test_guard_scenario_update_allow_drop_must_be_bool(bad_allow):
    """⑬ allow_drop 非 bool→ValueError（拒绝 'true'/1 之类的宽松真值）。"""
    with pytest.raises(ValueError):
        guard_scenario_update(_OLD, _NEW_KEEP_ALL, allow_drop=bad_allow)
