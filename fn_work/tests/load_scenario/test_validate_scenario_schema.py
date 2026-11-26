"""validate_scenario_schema 对抗测试：只判形状与数值（不判红线），错误清单空=通过，永不抛出。"""
from __future__ import annotations

import pytest

from src.load_scenario.validate_scenario_schema import validate_scenario_schema

FS = 4e6


def _legal_scenario(style: str) -> dict:
    """七类样式各自的合法满参数样例（错误清单必须为空）。"""
    raw = {
        "style": style,
        "fs": FS,
        "freq_hz": 100e3,
        "power_dbm": -10.0,
        "duration_s": 0.01,
    }
    if style in ("bandlimited_noise", "partial_band"):
        raw["bandwidth_hz"] = 1e6
    if style == "pulse":
        raw["duty_cycle"] = 0.5
        raw["repeats"] = 3
    if style == "composite":
        raw["components"] = [
            {"style": "tone", "fs": 1e6},
            {"style": "partial_band", "fs": 2e6, "bandwidth_hz": 500e3},
        ]
    return raw


# ---- 七类样式（六类在册 + composite）合法样例：错误清单全空 ----


@pytest.mark.parametrize(
    "style",
    [
        "tone",
        "sweep",
        "chirp",
        "bandlimited_noise",
        "partial_band",
        "pulse",
        "composite",
    ],
)
def test_seven_styles_legal_samples_pass(style):
    assert validate_scenario_schema(_legal_scenario(style)) == []


def test_style_case_insensitive_passes():
    raw = _legal_scenario("tone")
    raw["style"] = "TONE"
    assert validate_scenario_schema(raw) == []


# ---- 必填键缺失 → 错误清单非空且指名 ----


def test_missing_style_reports_error():
    errors = validate_scenario_schema({"fs": FS, "freq_hz": 100e3})
    assert errors
    assert any("style" in err for err in errors)


def test_missing_fs_reports_error():
    errors = validate_scenario_schema({"style": "tone", "freq_hz": 100e3})
    assert errors
    assert any("fs" in err for err in errors)


# ---- 数字 str 宽容（B17 中#4）：可 float 且有限的 str 数值通过 ----


def test_numeric_str_fields_accepted():
    # PyYAML 1.1 口径下 '1e6'（无点科学计数）解析为 str——宽容通过待 normalize 数值化。
    raw = {
        "style": "tone",
        "fs": "1e6",
        "freq_hz": " 2450e6 ",
        "power_dbm": "-10",
        "duration_s": "2.5",
        "duty_cycle": "0.5",
        "judge_per_threshold": "0.1",
    }
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize("bad", ["abc", "", "  ", "nan", "inf", "-inf", "+Infinity"])
def test_non_numeric_or_non_finite_str_rejected(bad):
    errors = validate_scenario_schema({"style": "tone", "fs": bad})
    assert errors and any("fs" in e for e in errors)


def test_numeric_str_rejection_message_notes_normalization():
    msg = " ".join(validate_scenario_schema({"style": "tone", "fs": "abc"}))
    assert "数字 str" in msg and "规范化" in msg


def test_repeats_integer_str_tolerated_but_fractional_str_rejected():
    assert validate_scenario_schema({"style": "tone", "fs": FS, "repeats": "3"}) == []
    assert validate_scenario_schema({"style": "tone", "fs": FS, "repeats": "3.0"}) == []
    assert validate_scenario_schema({"style": "tone", "fs": FS, "repeats": "abc"}) != []
    errs = validate_scenario_schema({"style": "tone", "fs": FS, "repeats": "2.5"})
    assert any("repeats" in e for e in errs)


# ---- 带限类 bandwidth_hz 必填 ----


@pytest.mark.parametrize("style", ["bandlimited_noise", "partial_band"])
def test_bandlimited_styles_missing_bandwidth_report_error(style):
    raw = _legal_scenario(style)
    del raw["bandwidth_hz"]
    errors = validate_scenario_schema(raw)
    assert errors
    assert any("bandwidth_hz" in err for err in errors)


# ---- 带宽取值域：56 MHz 上限（等号恰过，越限即拒） ----


def test_bandwidth_above_56mhz_rejected():
    raw = _legal_scenario("bandlimited_noise")
    raw["bandwidth_hz"] = 56.1e6
    errors = validate_scenario_schema(raw)
    assert errors
    assert any("bandwidth_hz" in err for err in errors)


def test_bandwidth_exactly_56mhz_passes():
    raw = _legal_scenario("partial_band")
    raw["bandwidth_hz"] = 56e6
    assert validate_scenario_schema(raw) == []


# ---- duty_cycle 严格开区间 (0,1)：边界 0/1 均拒 ----


def test_duty_cycle_zero_rejected():
    raw = _legal_scenario("pulse")
    raw["duty_cycle"] = 0
    errors = validate_scenario_schema(raw)
    assert errors
    assert any("duty_cycle" in err for err in errors)


def test_duty_cycle_one_rejected():
    raw = _legal_scenario("pulse")
    raw["duty_cycle"] = 1
    errors = validate_scenario_schema(raw)
    assert errors
    assert any("duty_cycle" in err for err in errors)


# ---- composite 缺 components → 错误 ----


def test_composite_missing_components_reports_error():
    errors = validate_scenario_schema({"style": "composite", "fs": FS})
    assert errors
    assert any("components" in err for err in errors)


# ---- 未知键：错误清单附「未知键: k」 ----


def test_unknown_key_reports_error():
    raw = _legal_scenario("tone")
    raw["foo"] = 1
    errors = validate_scenario_schema(raw)
    assert errors
    assert any("未知键: foo" in err for err in errors)


# ---- 顶层 tx_gain_db（R95 快速通道改造点①）：在册数值键，域宽归后端工厂 ----


def test_tx_gain_db_legal_values_pass():
    """顶层 tx_gain_db 合法数值过（int/float/数字 str 宽容，B17 中#4 同口径）；
    越界值 95 亦过——域宽 0–89.75 归后端工厂（open_b210_backend），本层不拦。"""
    for ok in (60, 60.0, 0.0, 89.75, 95, "60"):
        raw = _legal_scenario("tone")
        raw["tx_gain_db"] = ok
        assert validate_scenario_schema(raw) == [], ok


@pytest.mark.parametrize(
    "bad", ["abc", float("nan"), float("inf"), float("-inf"), True, False, None, [60.0], {"db": 60}]
)
def test_tx_gain_db_bad_shapes_rejected(bad):
    """非法形状拒（不可解析 str/NaN/±inf/bool/None/list/dict）——power_dbm 同款
    _number_field 口径（bool 是 int 子类但语义是开关，显式排除）。"""
    raw = _legal_scenario("tone")
    raw["tx_gain_db"] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any("tx_gain_db" in e for e in errors)


def test_tx_gain_db_in_known_keys_while_unknown_keys_still_rejected():
    """在册后不再报「未知键: tx_gain_db」；其余未知键（含近形键）仍拒——
    B21 未知键全拒纪律不因白名单扩键而放松。"""
    raw = _legal_scenario("tone")
    raw["tx_gain_db"] = 60.0
    assert validate_scenario_schema(raw) == []
    raw["tx_gains_db"] = 60.0  # 近形未知键仍拒
    errors = validate_scenario_schema(raw)
    assert any("未知键: tx_gains_db" in e for e in errors)


# ---- 执行信封键（B21 高#1）：在册即过形状检查，坏形状逐键指名 ----


def test_envelope_keys_full_legal_set_passes():
    """执行信封键全量合法样例：错误清单为空（场景文件路线不再整条死路）。"""
    raw = _legal_scenario("tone")
    raw.update(
        {
            "scenario_type": "gb42590",
            "judge_min_samples": 2,
            "dwell_s": 0.0,
            "baseline_samples": 10,
            "ledger_entry": "B1",
            "distances": [1.0, 10.0],
            "model_params": {"d0_m": 1.0, "l0_db": 20.0, "n": 2.0},
            "ladder": {"start_db": -6.0, "step_db": 3.0},
            "ladder_params": {"stop_db": 0.0},
            "record": False,
            "sim_events": [{"type": "power_step", "jsr_db": -20.0, "ts": 0.0}],
        }
    )
    assert validate_scenario_schema(raw) == []


def test_envelope_scenario_type_case_insensitive_four_values():
    for ok in ("gb42590", "GB42590", " Distance ", "Custom", "EMC"):
        raw = _legal_scenario("tone")
        raw["scenario_type"] = ok
        assert validate_scenario_schema(raw) == [], ok


@pytest.mark.parametrize(
    "bad",
    ["quantum", "", "gb42590/", 42, None, ["gb42590"]],
)
def test_envelope_scenario_type_bad_values_rejected(bad):
    raw = _legal_scenario("tone")
    raw["scenario_type"] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any("scenario_type" in e for e in errors)


@pytest.mark.parametrize("key", ["judge_min_samples", "baseline_samples"])
@pytest.mark.parametrize("bad", [0, -3, 2.5, True, "abc", None])
def test_envelope_positive_int_keys_reject_bad(key, bad):
    raw = _legal_scenario("tone")
    raw[key] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any(key in e for e in errors)


def test_envelope_positive_int_keys_integer_str_tolerated():
    raw = _legal_scenario("tone")
    raw["judge_min_samples"] = "3"
    raw["baseline_samples"] = "10"
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize("bad", [-0.5, "nan", "inf", True, "abc"])
def test_envelope_dwell_s_negative_or_nonfinite_rejected(bad):
    raw = _legal_scenario("tone")
    raw["dwell_s"] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any("dwell_s" in e for e in errors)


def test_envelope_dwell_s_zero_and_positive_pass():
    raw = _legal_scenario("tone")
    raw["dwell_s"] = 0.0
    assert validate_scenario_schema(raw) == []
    raw["dwell_s"] = 1.5
    assert validate_scenario_schema(raw) == []
    raw["dwell_s"] = "0"  # 数字 str 宽容（B17 中#4 同口径）
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize("ok", ["B1", "L99", "A0", "  K12  "])
def test_envelope_ledger_entry_shape_passes(ok):
    raw = _legal_scenario("tone")
    raw["ledger_entry"] = ok
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize("bad", ["M1", "B123", "b1", "B", 21, None, "B-7"])
def test_envelope_ledger_entry_bad_shape_rejected(bad):
    raw = _legal_scenario("tone")
    raw["ledger_entry"] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any("ledger_entry" in e for e in errors)


@pytest.mark.parametrize(
    "bad",
    [
        "1.0",  # 非 list
        [1.0, "abc"],
        [1.0, 0.0],  # 零距离
        [1.0, -2.0],
        [1.0, True],
        [1.0, "nan"],
    ],
)
def test_envelope_distances_bad_elements_rejected(bad):
    raw = _legal_scenario("tone")
    raw["distances"] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any("distances" in e for e in errors)


def test_envelope_distances_numeric_str_and_empty_list_loose():
    # 数字 str 元素宽容（PyYAML '1e3' 口径）；空 list 不在本层拦（map 归下游）。
    raw = _legal_scenario("tone")
    raw["distances"] = ["1e1", 20]
    assert validate_scenario_schema(raw) == []
    raw["distances"] = []
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize("key", ["model_params", "ladder", "ladder_params"])
@pytest.mark.parametrize("bad", ["x", [1], 3, None])
def test_envelope_dict_keys_reject_non_dict(key, bad):
    raw = _legal_scenario("tone")
    raw[key] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any(key in e for e in errors)


@pytest.mark.parametrize("bad", ["true", 1, 0, [True], None])
def test_envelope_record_must_be_bool(bad):
    raw = _legal_scenario("tone")
    raw["record"] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any("record" in e for e in errors)


@pytest.mark.parametrize("bad", ["x", {"type": "power_step"}, 3, None])
def test_envelope_sim_events_must_be_list(bad):
    raw = _legal_scenario("tone")
    raw["sim_events"] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any("sim_events" in e for e in errors)


def test_envelope_keys_survive_normalize_passthrough(tmp_path):
    """normalize 透传（同功能块口径）：执行信封键原样落规范化输出顶层。"""
    from src.load_scenario.normalize_scenario import normalize_scenario

    raw = _legal_scenario("tone")
    raw.update(
        {
            "scenario_type": "distance",
            "judge_min_samples": 2,
            "dwell_s": 0.5,
            "baseline_samples": 10,
            "ledger_entry": "B21",
            "distances": [1.0, 10.0],
            "model_params": {"d0_m": 1.0, "l0_db": 20.0, "n": 2.0},
            "record": True,
            "sim_events": [{"jsr_db": -20.0}],
        }
    )
    out = normalize_scenario(raw)
    assert out["scenario_type"] == "distance"  # 原样透传（归一归消费方）
    assert out["judge_min_samples"] == 2
    assert out["dwell_s"] == 0.5
    assert out["baseline_samples"] == 10
    assert out["ledger_entry"] == "B21"
    assert out["distances"] == [1.0, 10.0]
    assert out["model_params"] == {"d0_m": 1.0, "l0_db": 20.0, "n": 2.0}
    assert out["record"] is True
    assert out["sim_events"] == [{"jsr_db": -20.0}]
    assert out["style"] == "tone" and out["fs"] == 4e6  # 规范字段照常


# ---- raw 非 dict → 单条错误，不抛 ----


@pytest.mark.parametrize("bad_raw", ["not-a-dict", [1, 2], 42])
def test_non_dict_input_returns_single_error(bad_raw):
    errors = validate_scenario_schema(bad_raw)
    assert isinstance(errors, list)
    assert len(errors) == 1


# ---- R109：顶层键 atten_db（固定衰减基线 0–50）——入库/域/数字 str 宽容 ----


@pytest.mark.parametrize("value", [0.0, 50.0, 12.5, 30])
def test_r109_atten_db_legal_values_pass(value):
    """R109：合法 atten_db（0/50 等号通过/小数/int）通过校验（错误清单空）。"""
    raw = _legal_scenario("tone")
    raw["atten_db"] = value
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize("value", [50.01, -1.0, 51, -0.5])
def test_r109_atten_db_out_of_range_rejected(value):
    """R109：越界（>50/<0）→ 一条含键名与值的 error（exit 2 路径的 schema 落点）。"""
    raw = _legal_scenario("tone")
    raw["atten_db"] = value
    errors = validate_scenario_schema(raw)
    assert len(errors) == 1
    assert "atten_db" in errors[0] and "0–50" in errors[0]


@pytest.mark.parametrize("bad", [True, "abc", None, float("nan"), float("inf")])
def test_r109_atten_db_bad_shape_rejected(bad):
    """R109：非数值形状（bool/非数字 str/NaN/inf）→ 数值形状 error（域检查跳过）。"""
    raw = _legal_scenario("tone")
    raw["atten_db"] = bad
    errors = validate_scenario_schema(raw)
    assert any("atten_db" in e for e in errors)


def test_r109_atten_db_numeric_str_passes_and_normalizes():
    """R109：数字 str（'30'，B17 中#4 PyYAML 口径）schema 宽容通过 + normalize
    数值化 30.0（str 裂缝收敛，I4 同款先例）——场景文件路线贯通。"""
    from src.load_scenario.normalize_scenario import normalize_scenario

    raw = _legal_scenario("tone")
    raw["atten_db"] = "30"
    assert validate_scenario_schema(raw) == []
    out = normalize_scenario(raw)
    assert out["atten_db"] == 30.0 and isinstance(out["atten_db"], float)


# ---- R130 方案①采集护栏（B71，2026-10-29）：record_max_blocks 键面 ----


def test_record_max_blocks_legal_positive_int_passes():
    raw = _legal_scenario("tone")
    raw["record_max_blocks"] = 350
    assert validate_scenario_schema(raw) == []


def test_record_max_blocks_rejects_non_positive_bool_float():
    for bad in (0, -1, True, 2.5):
        raw = _legal_scenario("tone")
        raw["record_max_blocks"] = bad
        errs = validate_scenario_schema(raw)
        assert errs and any("record_max_blocks" in e for e in errs), bad


# ---- R158（2026-11-15）：dut_freq_hz 键面——缺省零变/出带拒/带内过三族 ----


def test_r158_dut_freq_hz_absent_zero_behavior_change():
    """缺省零变：无 dut_freq_hz 键 → 错误清单与既有完全一致（空），键集
    len(_KNOWN_KEYS)==67（66→67 对账针，R109 先例注记）。
    （2026-11-24 R173：emission_span 执行信封键入册——_ENVELOPE_KEYS 增键随
    并集进 _KNOWN_KEYS，对账针 68→69；2026-11-26 R193 B112：sigmf_path/speed
    入册 _ENVELOPE_KEYS，对账针 69→71。）"""
    from src.load_scenario.validate_scenario_schema import _KNOWN_KEYS

    raw = _legal_scenario("tone")
    assert validate_scenario_schema(raw) == []
    assert len(_KNOWN_KEYS) == 71
    assert "dut_freq_hz" in _KNOWN_KEYS


@pytest.mark.parametrize(
    "bad",
    [
        900e6,  # ISM 915 出带
        2400e6 - 1.0,  # 2.4G 下界外 1 Hz
        2483.5e6 + 1.0,  # 2.4G 上界外 1 Hz
        5830e6,  # 5.8G 上界（5829）外 1 MHz
        -2476000000.0,  # 非正（负值必然出带）
        0.0,
    ],
)
def test_r158_dut_freq_hz_out_of_band_rejected(bad):
    """出带/非正 → errors 拒（exit 2 沿既有），消息点名键与白名单口径。"""
    raw = _legal_scenario("tone")
    raw["dut_freq_hz"] = bad
    errors = validate_scenario_schema(raw)
    assert errors and any("dut_freq_hz" in e for e in errors), bad
    assert any("白名单" in e for e in errors)


@pytest.mark.parametrize(
    "ok",
    [
        2476000000.0,  # NRF24 信道 76（R158 场景族锚值）
        2400e6,  # 2.4G 下界（闭区间边界合法）
        2483.5e6,  # 2.4G 上界
        5725e6,  # 5.8G 下界
        5829e6,  # 5.8G 上界
        "2450000000",  # 数字 str 宽容（B17 中#4 PyYAML 口径同款）
    ],
)
def test_r158_dut_freq_hz_in_band_passes(ok):
    """带内（含闭区间边界、数字 str 宽容）→ 错误清单为空。"""
    raw = _legal_scenario("tone")
    raw["dut_freq_hz"] = ok
    assert validate_scenario_schema(raw) == []


def test_r158_dut_freq_hz_band_whitelist_same_source_as_guard():
    """同源口径断言：本层带内判定的白名单与 guard_compliance/
    check_band_whitelist.BAND_WHITELIST 单一真值（非第二套频段表）。"""
    from src.guard_compliance.check_band_whitelist import BAND_WHITELIST
    from src.load_scenario.validate_scenario_schema import BAND_WHITELIST as LOCAL

    assert LOCAL is BAND_WHITELIST


# ---- R173（演进轮⑭ 2026-11-24）：emission_span 枚举与 window 模式判据窗长 ----
# 本段用例是对信封形状子函数 _check_envelope_keys 的函数级单元锁（直接调私有函数，
# import 私有名先例见上文 _KNOWN_KEYS/BAND_WHITELIST 两处）：锁错误条数、字面
# 标记（如 dwell_shorter_than_window）等细粒度事实。emission_span 已入册
# （_ENVELOPE_KEYS/_KNOWN_KEYS，键数 68→69——validate_scenario_schema 函数步骤）；
# 经公开入口的验收用例见文末 r173/r180 段。


def _envelope_errors(envelope: dict) -> list:
    """只跑信封形状子函数，返回其就地追加的错误清单（不带 style/fs 等场景字段）。"""
    from src.load_scenario.validate_scenario_schema import _check_envelope_keys

    errors: list = []
    _check_envelope_keys(dict(envelope), errors)
    return errors


def test_r173_window_constants_match_protocol_module_defaults():
    """R173：校验层不得 import 协议模块（分层：B97 协议模块反向 import 本层枚举
    EMISSION_SPAN_WHITELIST，正向 import 即成环，且会把 60+ 模块拖进场景校验），
    故窗长口径本地落常量——与 execute_gb42590_protocol 缺省同值对拍锁（协议
    缺省一改本用例即红）；帧周期 0.5 秒与需求 R173 原文口径一致。"""
    from src.execute_gb42590_protocol.execute_gb42590_protocol import (
        _DEFAULT_DWELL_S,
        _DEFAULT_JUDGE_MIN_SAMPLES,
    )
    from src.load_scenario.validate_scenario_schema import (
        _KPI_FRAME_PERIOD_S,
        _WINDOW_DWELL_S_DEFAULT,
        _WINDOW_JUDGE_MIN_SAMPLES_DEFAULT,
    )

    assert _WINDOW_JUDGE_MIN_SAMPLES_DEFAULT == _DEFAULT_JUDGE_MIN_SAMPLES == 10
    assert _WINDOW_DWELL_S_DEFAULT == _DEFAULT_DWELL_S == 1.0
    # 需求 R173 原文：judge_min_samples × 0.5 s（串口链 KPI 帧 2 帧/秒）
    assert _KPI_FRAME_PERIOD_S == 0.5


def _import_targets(source: str) -> list:
    """ast 扫描源码文本的 import 语句，收集全部导入目标：Import 的模块名、
    ImportFrom 的模块名与各别名——协议模块名可能只出现在别名位（如
    `from src import execute_gb42590_protocol`），故别名位也须入列。"""
    import ast

    targets: list = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            targets.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                targets.append(node.module)
            targets.extend(alias.name for alias in node.names)
    return targets


def test_r173_validator_does_not_import_protocol_module():
    """R173 分层锁：validate_scenario_schema 源码零 import execute_gb42590_protocol
    （ast 扫描 import 语句）——窗长口径只经上条对拍锁与协议缺省同步。Import 与
    ImportFrom 两种语句都查，模块名或别名命中协议模块名即红（`import src.x.y`、
    `from src.x.y import …`、`from src import execute_gb42590_protocol` 三种形态）；
    检查逻辑抽在 _import_targets，不空转由下条自证用例保证。"""
    from pathlib import Path

    import src.load_scenario.validate_scenario_schema as mod

    targets = _import_targets(Path(mod.__file__).read_text(encoding="utf-8"))
    assert targets, "ast 扫描应有 import 语句（扫不到则本锁失效）"
    assert not [t for t in targets if "execute_gb42590_protocol" in t], targets


@pytest.mark.parametrize(
    "source",
    [
        "from src import execute_gb42590_protocol\n",  # 协议模块名只在别名位
        "from src.execute_gb42590_protocol import _DEFAULT_DWELL_S\n",  # 在模块名位
    ],
)
def test_r173_protocol_import_lock_detector_self_proof(source):
    """R173 分层锁自证：检测逻辑对含协议模块 import 的临时源码文本必须报命中
    （含只在别名位出现的 `from src import execute_gb42590_protocol`）——保证
    上条锁不是空转。"""
    assert any("execute_gb42590_protocol" in t for t in _import_targets(source))


def test_r173_emission_span_whitelist_exported_two_values():
    """R173：发射区间枚举单一真值 EMISSION_SPAN_WHITELIST = {'burst','window'}
    （frozenset，入 __all__——B97 协议模块 import 本名做同源枚举）。"""
    import src.load_scenario.validate_scenario_schema as mod

    assert isinstance(mod.EMISSION_SPAN_WHITELIST, frozenset)
    assert mod.EMISSION_SPAN_WHITELIST == frozenset({"burst", "window"})
    assert "EMISSION_SPAN_WHITELIST" in mod.__all__


@pytest.mark.parametrize("ok", ["burst", "window", " Window ", "BURST"])
def test_r173_emission_span_legal_values_pass(ok):
    """R173：枚举二值大小写不敏感（strip().lower() 归一）——不报枚举错（window
    另给足 dwell，使窗长检查也过——单独锁枚举形状）。"""
    assert _envelope_errors({"emission_span": ok, "dwell_s": 5.0}) == []


@pytest.mark.parametrize(
    "bad",
    ["quantum", "", "windows", 42, True, None, ["window"], {"span": "window"}],
)
def test_r173_emission_span_bad_values_rejected(bad):
    """R173：白名单外/非 str → 恰一条错误，点名键、写明允许值与实际值（scenario_type
    同款写法）；枚举已错则不叠报窗长（归一失败不进 window 分支）。"""
    errors = _envelope_errors({"emission_span": bad, "judge_min_samples": 10, "dwell_s": 0.0})
    assert len(errors) == 1, errors
    assert "emission_span" in errors[0]
    assert "'burst'" in errors[0] and "'window'" in errors[0]
    assert repr(bad) in errors[0]


def test_r173_emission_span_absent_zero_behavior_change():
    """R173 缺省 burst=现行为逐位不变：无 emission_span 键时不进窗长检查
    （dwell 0.0 配大 judge_min_samples 这类旧场景合法组合照旧零错）。"""
    assert _envelope_errors({}) == []
    assert _envelope_errors({"judge_min_samples": 100, "dwell_s": 0.0}) == []


@pytest.mark.parametrize(
    "judge,dwell",
    [
        (10, 5.0),  # 缺省帧数 × 0.5 秒 = 5.0 秒，dwell 等于窗时长（R180 场景族取值）
        (10, 5.5),  # 大于窗时长
        (4, 2.0),  # 等号通过
        (1, 0.5),  # 最小窗
        (4, "2.0"),  # 数字 str 宽容（B17 中#4 同口径）
        ("4", 2),
        ("10", "5.0"),
    ],
)
def test_r173_window_dwell_not_shorter_passes(judge, dwell):
    """R173：window 下 dwell_s ≥ judge_min_samples × 0.5 秒（含等号）→ 零错。"""
    raw = {"emission_span": "window", "judge_min_samples": judge, "dwell_s": dwell}
    assert _envelope_errors(raw) == []


@pytest.mark.parametrize(
    "judge,dwell,window_s",
    [
        (10, 4.9, "5.0"),  # 窗时长之下
        (10, 0.0, "5.0"),
        (4, 1.9, "2.0"),
        (11, 5.0, "5.5"),
    ],
)
def test_r173_window_dwell_shorter_rejected_reports_marker(judge, dwell, window_s):
    """R173：window 下 dwell_s < judge_min_samples × 0.5 秒 → 恰一条错误，含字面
    标记 dwell_shorter_than_window，并写明窗时长、帧数与实际 dwell。"""
    raw = {"emission_span": "window", "judge_min_samples": judge, "dwell_s": dwell}
    errors = _envelope_errors(raw)
    assert len(errors) == 1, errors
    assert "dwell_shorter_than_window" in errors[0]
    assert f"{window_s} 秒" in errors[0]
    assert f"{judge} 帧" in errors[0]
    assert f"{float(dwell)!r} 秒" in errors[0]


def test_r173_window_dwell_absent_uses_protocol_default():
    """R173：dwell_s 键缺失取协议缺省 1.0 秒——缺省帧数 10 → 窗 5.0 秒 > 1.0 秒
    → 拒（消息写明缺省 dwell 1.0）；显式给足 dwell 即过。"""
    errors = _envelope_errors({"emission_span": "window"})
    assert len(errors) == 1, errors
    assert "dwell_shorter_than_window" in errors[0]
    assert "5.0 秒" in errors[0] and "10 帧" in errors[0] and "1.0 秒" in errors[0]
    assert _envelope_errors({"emission_span": "window", "dwell_s": 5.0}) == []


def test_r173_window_judge_min_samples_absent_uses_default():
    """R173：judge_min_samples 键缺失取缺省 10 帧（窗 5.0 秒）——dwell 4.9 拒。"""
    errors = _envelope_errors({"emission_span": "window", "dwell_s": 4.9})
    assert len(errors) == 1, errors
    assert "dwell_shorter_than_window" in errors[0] and "10 帧" in errors[0]


@pytest.mark.parametrize("bad", [0, -3, 2.5, True, "abc", "2.5", None])
def test_r173_window_invalid_judge_uses_default_without_duplicate_error(bad):
    """R173：judge_min_samples 本身不合法——形状错由 _int_field 报恰一条（不重复），
    窗长按缺省 10 帧（5.0 秒）续判：dwell 5.0 等号过；dwell 4.0 另出窗长一条。"""
    raw = {"emission_span": "window", "judge_min_samples": bad, "dwell_s": 5.0}
    errors = _envelope_errors(raw)
    assert len(errors) == 1, errors
    assert errors[0].startswith("judge_min_samples")
    raw["dwell_s"] = 4.0
    errors = _envelope_errors(raw)
    assert len(errors) == 2, errors
    assert sum(e.startswith("judge_min_samples") for e in errors) == 1
    assert any("dwell_shorter_than_window" in e and "10 帧" in e for e in errors)


@pytest.mark.parametrize("bad", ["abc", "", "nan", "inf", True, None, [1.0], -1.0])
def test_r173_window_invalid_dwell_skips_window_check(bad):
    """R173：dwell_s 本身不合法（非数值/NaN/inf/bool/负值）——只报既有那一条
    dwell_s 错误，不叠报窗长（同一字段不双重报错）。"""
    errors = _envelope_errors({"emission_span": "window", "dwell_s": bad})
    assert len(errors) == 1, errors
    assert errors[0].startswith("dwell_s")


def test_r173_burst_mode_never_checks_window():
    """R173：burst（缺省=现行为）不做窗长检查——旧场景 dwell 0.0 照旧合法。"""
    raw = {"emission_span": "burst", "judge_min_samples": 100, "dwell_s": 0.0}
    assert _envelope_errors(raw) == []
    assert _envelope_errors({"emission_span": " Burst ", "dwell_s": 0.0}) == []


def test_r173_window_huge_judge_min_samples_reports_instead_of_raising():
    """R173：天文 int（超出 float 范围）帧数——_int_field 视其为合法正 int，窗时长
    必大于任何有限 dwell；校验「永不抛出」契约下报窗长错误而不抛 OverflowError。"""
    raw = {"emission_span": "window", "judge_min_samples": 10**400, "dwell_s": 5.0}
    errors = _envelope_errors(raw)
    assert len(errors) == 1, errors
    assert "dwell_shorter_than_window" in errors[0]


def test_r173_legacy_envelope_errors_unchanged_without_new_keys():
    """R173 非功能（sim 零回归）：不带 emission_span/dut.link_ready_timeout_s 的
    旧信封——坏形状错误逐条不变：条数、先后次序与整条消息文本逐位等于改造前
    金标，不夹带窗长错误。

    金标出处：改造前基线 `git show c921e5e:fn_work/src/load_scenario/
    validate_scenario_schema.py`，在 /tmp 下另起模块名装载后，对下方同一输入跑
    _check_envelope_keys 得到的 9 条完整消息（2026-11-25 B96 批间门处置：原用例
    只比每条首词，改为整条文本比对）。"""
    raw = {
        "scenario_type": "quantum",
        "judge_min_samples": 0,
        "baseline_samples": 2.5,
        "dwell_s": -1.0,
        "ledger_entry": "M1",
        "distances": [1.0, 0.0],
        "model_params": "x",
        "record": 1,
        "sim_events": "x",
    }
    assert _envelope_errors(raw) == [
        "scenario_type 应为 str 四值 ['custom', 'distance', 'emc', 'gb42590'] 之一"
        "（大小写不敏感），实际值 'quantum'",
        "judge_min_samples 须为正 int（拒 bool/float；整数 str 如 '3' 可宽容），实际值 0",
        "baseline_samples 须为正 int（拒 bool/float；整数 str 如 '3' 可宽容），实际值 2.5",
        "dwell_s 须为非负（正秒数或 0），实际值 -1.0",
        "ledger_entry 应为 str 且匹配 ^[A-L]\\d{1,2}$（如 'B1'），实际值 'M1'",
        "distances[1] 须为正数值（米，bool/NaN/inf/非数字拒），实际值 0.0",
        "model_params 应为 dict，实际为 str: 'x'",
        "record 应为 bool（录制开关），实际为 int: 1",
        "sim_events 应为 list（sim 注入事件序列），实际为 str: 'x'",
    ]


# ---- R180（演进轮⑭ 2026-11-24）：dut.link_ready_timeout_s 数值形状 ----


@pytest.mark.parametrize("ok", [20, 20.0, 0.5, 120, "20", " 30 ", "2e1"])
def test_r180_dut_link_ready_timeout_s_positive_finite_passes(ok):
    """R180：正有限数通过（缺省 20 归协议侧，本层不落缺省）；数字 str 宽容沿
    _envelope_number 既有语义（B17 中#4 PyYAML 口径）。"""
    raw = {"dut": {"source": "esp32", "link_ready_timeout_s": ok}}
    assert _envelope_errors(raw) == []


@pytest.mark.parametrize(
    "bad",
    [
        0,
        0.0,
        -1,
        True,
        False,
        None,
        "abc",
        "",
        "nan",
        "inf",
        "-inf",
        float("nan"),
        float("inf"),
        [20],
        {"s": 20},
    ],
)
def test_r180_dut_link_ready_timeout_s_non_positive_or_non_finite_rejected(bad):
    """R180：非正/bool/NaN/inf/非数字 → 恰一条错误，点名 dut.link_ready_timeout_s
    与实际值。"""
    errors = _envelope_errors({"dut": {"link_ready_timeout_s": bad}})
    assert len(errors) == 1, errors
    assert "dut.link_ready_timeout_s" in errors[0]
    assert repr(bad) in errors[0]


@pytest.mark.parametrize("dut", ["esp32", None, ["esp32"], 3])
def test_r180_dut_non_dict_skips_link_ready_timeout_s_check(dut):
    """R180：dut 非 dict 不在本函数查（dut 容器形状归消费方）——不报本键错误。"""
    assert not any("link_ready_timeout_s" in e for e in _envelope_errors({"dut": dut}))


def test_r180_dut_without_link_ready_timeout_s_zero_behavior_change():
    """R180 缺省零变：dut dict 不含本键（既有 nrf24/esp32 场景形态）→ 零错；
    其余 dut 子键形状不归本函数。"""
    raw = {"dut": {"source": "nrf24", "port": "/dev/ttyUSB0", "foo": [1]}}
    assert _envelope_errors(raw) == []
    assert _envelope_errors({"dut": {}}) == []


def test_r180_dut_link_ready_timeout_s_huge_int_reports_instead_of_raising():
    """R180：天文 int（超出 float 范围）→ 报错不抛 OverflowError（「永不抛出」契约）。"""
    errors = _envelope_errors({"dut": {"link_ready_timeout_s": 10**400}})
    assert len(errors) == 1, errors
    assert "dut.link_ready_timeout_s" in errors[0]


# ---- R173/R180（演进轮⑭ 2026-11-24）：emission_span 入册——经公开入口 validate_scenario_schema ----
# 上两段直接调 _check_envelope_keys（入册前绕开「未知键: emission_span」）；本段锁入册
# 事实与两条验收①在公开入口的落点：键在册→不再出未知键，三条检查各恰一条错误。


def test_r173_emission_span_registered_no_unknown_key_error():
    """R173 入册：emission_span 进 _ENVELOPE_KEYS（随并集进 _KNOWN_KEYS，兼容别名
    ENVELOPE_KEY_WHITELIST 同源）——window 场景经公开入口错误清单为空（入册前多一条
    「未知键: emission_span」）；近形键 emission_spans 仍按未知键拒、恰一条（未知键
    全拒纪律不因扩键放松）。"""
    from src.load_scenario.validate_scenario_schema import (
        _ENVELOPE_KEYS,
        _KNOWN_KEYS,
        ENVELOPE_KEY_WHITELIST,
    )

    assert "emission_span" in _ENVELOPE_KEYS
    assert "emission_span" in ENVELOPE_KEY_WHITELIST
    assert "emission_span" in _KNOWN_KEYS

    raw = _legal_scenario("tone")
    raw.update({"emission_span": "window", "dwell_s": 5.0})
    assert validate_scenario_schema(raw) == []
    raw = _legal_scenario("tone")
    raw["emission_spans"] = "window"  # 近形键不在册
    assert validate_scenario_schema(raw) == ["未知键: emission_spans"]


def test_r173_window_dwell_shorter_than_window_rejected_via_public_entry():
    """R173 验收①（公开入口）：dwell_s 小于窗时长的 window 场景被拒——恰一条错误且
    含 dwell_shorter_than_window（入册前另叠一条未知键）；dwell_s 等于窗时长（缺省
    10 帧 × 0.5 秒 = 5.0 秒）→ 错误清单为空。"""
    raw = _legal_scenario("tone")
    raw.update({"emission_span": "window", "dwell_s": 4.9})
    errors = validate_scenario_schema(raw)
    assert len(errors) == 1, errors
    assert "dwell_shorter_than_window" in errors[0]
    raw["dwell_s"] = 5.0  # 等号通过（R180 场景族取值）
    assert validate_scenario_schema(raw) == []
    # 零回归：同一场景去掉 emission_span（缺省 burst=现行为）——旧场景短 dwell 照旧合法
    del raw["emission_span"]
    raw["dwell_s"] = 0.0
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize("span", ["WINDOW", " Window "])
def test_r173_window_trigger_normalizes_span_variant_rejected_via_public_entry(span):
    """R173 加固：窗长检查的触发用归一后的 emission_span（strip().lower()），不是
    拿原始值与 'window' 直接比对——大小写/空白变体配 dwell_s=0.0（短于缺省窗
    5.0 秒）→ 恰一条错误且含 dwell_shorter_than_window（既有拒收用例只用小写
    原样的 'window'，原值比对的变异体杀不掉）。"""
    raw = _legal_scenario("tone")
    raw.update({"emission_span": span, "dwell_s": 0.0})
    errors = validate_scenario_schema(raw)
    assert len(errors) == 1, errors
    assert "dwell_shorter_than_window" in errors[0]


@pytest.mark.parametrize("span", ["WINDOW", " Window "])
def test_r173_window_span_variant_with_full_dwell_passes_via_public_entry(span):
    """R173 加固对照：同一变体配 dwell_s=5.0（等于缺省窗时长）→ 错误清单为空
    ——上条的拒收确因窗长，而非枚举或别的检查。"""
    raw = _legal_scenario("tone")
    raw.update({"emission_span": span, "dwell_s": 5.0})
    assert validate_scenario_schema(raw) == [], span


def test_r180_illegal_emission_span_enum_rejected_via_public_entry():
    """R180 验收①（公开入口）：emission_span 非法枚举值被拒——恰一条错误且消息点名
    该键（入册前另叠一条未知键）；大小写不敏感——'WINDOW' 配足 dwell 零错。"""
    raw = _legal_scenario("bandlimited_noise")
    raw.update({"emission_span": "quantum", "dwell_s": 5.0})
    errors = validate_scenario_schema(raw)
    assert len(errors) == 1, errors
    assert "emission_span" in errors[0] and "quantum" in errors[0]
    raw["emission_span"] = "WINDOW"
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize(
    "fs,bandwidth_hz",
    [
        (1e6, 500e3),  # esp32_2412_bln_500k：fs 1 MHz、带宽 500 kHz
        (56e6, 20e6),  # esp32_2412_bln_20m：发射 fs 56 MHz、带宽 20 MHz
    ],
)
def test_r180_esp32_scenario_family_passes_validation(fs, bandwidth_hz):
    """R180 验收①（公开入口）：两场景通过校验——ESP32 场景族的字典形态零错
    （bandlimited_noise；dut.source=esp32、dut_freq_hz=freq_hz=2.412e9 信道 1、
    emission_span=window、dwell_s=5.0=缺省判据窗 10 帧 × 0.5 秒等号通过、record=true、
    dut.link_ready_timeout_s=20）。场景文件本体属后续批次交付物，此处用 dict。"""
    raw = {
        "style": "bandlimited_noise",
        "fs": fs,
        "bandwidth_hz": bandwidth_hz,
        "dut": {"source": "esp32", "link_ready_timeout_s": 20},
        "dut_freq_hz": 2.412e9,
        "freq_hz": 2.412e9,
        "emission_span": "window",
        "dwell_s": 5.0,
        "record": True,
    }
    assert validate_scenario_schema(raw) == []


def test_r180_dut_link_ready_timeout_s_zero_rejected_via_public_entry():
    """R180（公开入口）：dut.link_ready_timeout_s=0 → 恰一条错误，点名该键。"""
    raw = _legal_scenario("tone")
    raw["dut"] = {"source": "esp32", "link_ready_timeout_s": 0}
    errors = validate_scenario_schema(raw)
    assert len(errors) == 1, errors
    assert "dut.link_ready_timeout_s" in errors[0]


@pytest.mark.parametrize("ok", [20, "20"])
def test_r180_dut_link_ready_timeout_s_twenty_passes_via_public_entry(ok):
    """R180（公开入口）：dut.link_ready_timeout_s=20（数值/数字 str 宽容）→ 零错。"""
    raw = _legal_scenario("tone")
    raw["dut"] = {"source": "esp32", "link_ready_timeout_s": ok}
    assert validate_scenario_schema(raw) == [], ok


# ---- R193（演进轮⑭ 2026-11-26 B112）：sigmf_path / speed 命令行回放信封键 ----


def test_r193_replay_envelope_keys_registered_and_unknown_still_rejected():
    """R193 入册：sigmf_path 与 speed 进 _ENVELOPE_KEYS（随并集进 _KNOWN_KEYS 与
    ENVELOPE_KEY_WHITELIST）；近形未知键仍按未知键拒。"""
    from src.load_scenario.validate_scenario_schema import (
        _ENVELOPE_KEYS,
        _KNOWN_KEYS,
        ENVELOPE_KEY_WHITELIST,
    )

    for key in ("sigmf_path", "speed"):
        assert key in _ENVELOPE_KEYS
        assert key in ENVELOPE_KEY_WHITELIST
        assert key in _KNOWN_KEYS

    raw = _legal_scenario("tone")
    raw.update({"sigmf_path": "recordings/rec.sigmf-meta", "speed": 2.0})
    assert validate_scenario_schema(raw) == []
    raw_bad = _legal_scenario("tone")
    raw_bad["sigmf_paths"] = "recordings/rec.sigmf-meta"
    assert validate_scenario_schema(raw_bad) == ["未知键: sigmf_paths"]


@pytest.mark.parametrize("ok", ["rec.sigmf-meta", " recordings/a.sigmf-meta "])
def test_r193_sigmf_path_non_empty_str_passes(ok):
    """R193：sigmf_path 非空 str 通过校验（文件存在性归 open_replay_backend）。"""
    assert _envelope_errors({"sigmf_path": ok}) == []
    raw = _legal_scenario("tone")
    raw["sigmf_path"] = ok
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize("bad", ["", "   ", None, 123, True, ["a.sigmf-meta"], {}])
def test_r193_sigmf_path_invalid_rejected(bad):
    """R193：sigmf_path 空串/空白/非 str → 恰一条错误，点名 sigmf_path 与实际值。"""
    errors = _envelope_errors({"sigmf_path": bad})
    assert len(errors) == 1, errors
    assert "sigmf_path" in errors[0]
    assert repr(bad) in errors[0]

    raw = _legal_scenario("tone")
    raw["sigmf_path"] = bad
    pub_errors = validate_scenario_schema(raw)
    assert len(pub_errors) == 1, pub_errors
    assert "sigmf_path" in pub_errors[0]


@pytest.mark.parametrize("ok", [1, 1.0, 2.5, 0.1, 0.01, "2.0", " 1.5 ", "2e0"])
def test_r193_speed_positive_finite_passes(ok):
    """R193：speed 正有限数通过（含数字 str 宽容；≥0.1 域校验归 open_replay_backend）。"""
    assert _envelope_errors({"speed": ok}) == []
    raw = _legal_scenario("tone")
    raw["speed"] = ok
    assert validate_scenario_schema(raw) == []


@pytest.mark.parametrize(
    "bad",
    [
        0,
        0.0,
        -1,
        -0.5,
        True,
        False,
        None,
        "abc",
        "",
        "nan",
        "inf",
        "-inf",
        float("nan"),
        float("inf"),
        [2.0],
        {"v": 2.0},
        10**400,
    ],
)
def test_r193_speed_non_positive_or_non_finite_rejected(bad):
    """R193：speed 非正/bool/NaN/inf/非数字/超大 int → 恰一条错误且不抛 OverflowError。"""
    errors = _envelope_errors({"speed": bad})
    assert len(errors) == 1, errors
    assert "speed" in errors[0]

    raw = _legal_scenario("tone")
    raw["speed"] = bad
    pub_errors = validate_scenario_schema(raw)
    assert len(pub_errors) == 1, pub_errors
    assert "speed" in pub_errors[0]


@pytest.mark.parametrize("bad", ["١٢", "2١٢", "１", "2\u0661", "²"])
def test_r193_speed_rejects_non_ascii_digits(bad):
    """终审 I-4：speed 拒 Unicode 数字类别字符（float() 会静默接受阿拉伯数字）。"""
    errors = _envelope_errors({"speed": bad})
    assert len(errors) == 1, errors
    assert "speed" in errors[0]
    assert "ASCII" in errors[0]

    raw = _legal_scenario("tone")
    raw["speed"] = bad
    pub_errors = validate_scenario_schema(raw)
    assert len(pub_errors) == 1, pub_errors
    assert "speed" in pub_errors[0]
