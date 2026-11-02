"""resolve_tx_n_samples 对抗用例：R138 发射时长旋钮三档优先级解析（域三十一）。

五族（继承 R138 验收）：①显式 n_samples 优先（覆盖 duration_s/dwell_s）；
②显式 duration_s×fs 换算（Python round 语义）；③双无→dwell_s×fs 满档缺省；
④三源全无→None（回落配方缺省）；⑤护栏族——>2^26 拒 / fs 非正/非数值拒 /
源非正·非数值拒 / 0 样本解析拒。
"""
from __future__ import annotations

import pytest

from src.execute_gb42590_protocol.resolve_tx_n_samples import resolve_tx_n_samples


# ---------------------------------------------------------------------------
# ① 显式 n_samples 优先（覆盖 duration_s / dwell_s 两源）
# ---------------------------------------------------------------------------
def test_explicit_n_samples_takes_priority_over_duration_and_dwell():
    assert resolve_tx_n_samples(4096, 0.5, 0.25, 1e6) == 4096


def test_explicit_n_samples_integral_types_accepted():
    """正整数值即可（Integral 族——np.int64 同域）；结果恒 Python int。"""
    resolved = resolve_tx_n_samples(4096, None, None, 1e6)
    assert resolved == 4096
    assert isinstance(resolved, int) and not isinstance(resolved, bool)


def test_explicit_n_samples_at_cap_boundary_passes():
    """上限边界：恰 2^26 通过（> 才拒）。"""
    assert resolve_tx_n_samples(2**26, None, None, 1e6) == 2**26


# ---------------------------------------------------------------------------
# ② 显式 duration_s×fs 换算
# ---------------------------------------------------------------------------
def test_duration_s_converted_via_round():
    assert resolve_tx_n_samples(None, 0.0005, 1.0, 1e6) == 500


def test_duration_s_uses_python_round_semantics():
    """Python round 银行家舍入：2.5→2（非 3）。"""
    assert resolve_tx_n_samples(None, 2.5e-6, None, 1e6) == 2


def test_duration_s_wins_over_dwell_s():
    assert resolve_tx_n_samples(None, 0.0005, 100.0, 1e6) == 500


# ---------------------------------------------------------------------------
# ③ 双无 → dwell_s×fs 满档缺省（每档波形覆盖驻留期）
# ---------------------------------------------------------------------------
def test_dwell_s_full_window_when_duration_absent():
    assert resolve_tx_n_samples(None, None, 0.25, 1e6) == 250000


def test_dwell_s_fractional_rounding():
    assert resolve_tx_n_samples(None, None, 0.00025, 4e3) == 1  # round(1.0)


# ---------------------------------------------------------------------------
# ④ 三源全无 → None（调用方回落配方缺省）
# ---------------------------------------------------------------------------
def test_all_sources_absent_returns_none():
    assert resolve_tx_n_samples(None, None, None, 1e6) is None


# ---------------------------------------------------------------------------
# ⑤ 护栏族：上限 / fs 域 / 源域 / 0 样本
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("n_samples", [2**26 + 1, 10**9])
def test_explicit_n_samples_over_cap_rejected(n_samples):
    with pytest.raises(ValueError, match="超上限"):
        resolve_tx_n_samples(n_samples, None, None, 1e6)


@pytest.mark.parametrize("seconds", [67.2, 1e9])
def test_duration_and_dwell_product_over_cap_rejected(seconds):
    """时长×fs 超 2^26 拒（fs=1e6 时 67.2s→67.2e6>2^26；dwell 路同护栏）。"""
    with pytest.raises(ValueError, match="超上限"):
        resolve_tx_n_samples(None, seconds, None, 1e6)
    with pytest.raises(ValueError, match="超上限"):
        resolve_tx_n_samples(None, None, seconds, 1e6)


@pytest.mark.parametrize("fs", [0.0, -1000.0, None, "1e6", float("nan")])
def test_nonpositive_or_nonnumeric_fs_rejected(fs):
    with pytest.raises(ValueError, match="fs"):
        resolve_tx_n_samples(None, None, None, fs)


@pytest.mark.parametrize(
    ("kwargs", "name"),
    [
        ({"n_samples": 0}, "n_samples"),
        ({"n_samples": -5}, "n_samples"),
        ({"n_samples": True}, "n_samples"),
        ({"n_samples": 4096.5}, "n_samples"),
        ({"n_samples": "4096"}, "n_samples"),
        ({"duration_s": 0.0}, "duration_s"),
        ({"duration_s": -1.0}, "duration_s"),
        ({"duration_s": float("nan")}, "duration_s"),
        ({"duration_s": float("inf")}, "duration_s"),
        ({"duration_s": "0.5"}, "duration_s"),
        ({"duration_s": True}, "duration_s"),
        ({"dwell_s": 0.0}, "dwell_s"),
        ({"dwell_s": -0.25}, "dwell_s"),
        ({"dwell_s": float("nan")}, "dwell_s"),
        ({"dwell_s": "1.0"}, "dwell_s"),
    ],
)
def test_nonpositive_or_nonnumeric_source_rejected(kwargs, name):
    """选定源非正/非数值（bool/NaN/±inf/字符串）拒，报错含源名。"""
    base = {"n_samples": None, "duration_s": None, "dwell_s": None, "fs": 1e6}
    base.update(kwargs)
    with pytest.raises(ValueError, match=name):
        resolve_tx_n_samples(**base)


@pytest.mark.parametrize(
    ("duration_s", "fs"),
    [(5e-7, 1e6), (1e-9, 1e6)],  # round(0.5)=0 / round(0.001)=0——0 样本病态拒
)
def test_duration_rounding_to_zero_rejected(duration_s, fs):
    with pytest.raises(ValueError, match="非正"):
        resolve_tx_n_samples(None, duration_s, None, fs)


def test_huge_but_finite_inputs_product_overflow_rejected():
    """时长×fs 乘积溢出 float（inf）→ 病态拒（防 round(inf) 崩溃）。"""
    with pytest.raises(ValueError, match="非有限"):
        resolve_tx_n_samples(None, 1e300, None, 1e300)


# ---------------------------------------------------------------------------
# ⑥ B76（F2）常量导出与显式档判定复用：MAX_TX_SAMPLES 公开（显式档护栏
#     同源引用，勿复制魔数）；check_explicit_n_samples 与 resolve 显式档同判
# ---------------------------------------------------------------------------
def test_max_tx_samples_exported_constant():
    """MAX_TX_SAMPLES 公开导出=2^26（与模块内私有名同源同值）。"""
    import src.execute_gb42590_protocol.resolve_tx_n_samples as mod

    assert mod.MAX_TX_SAMPLES == 2**26 == mod._MAX_TX_SAMPLES


def test_check_explicit_n_samples_same_verdict_as_resolve_branch():
    """check_explicit_n_samples 与 resolve 显式档逐值同判（通过值原样返回
    int；越限/非整型/bool/非正同文案拒）——B76 显式档护栏就近复用的契约。"""
    from src.execute_gb42590_protocol.resolve_tx_n_samples import (
        check_explicit_n_samples,
    )

    assert check_explicit_n_samples(4096) == 4096
    assert check_explicit_n_samples(2**26) == 2**26  # 边界内过
    for bad in (2**26 + 1, 4096.5, True, 0, -5, "4096"):
        with pytest.raises(ValueError, match="n_samples"):
            check_explicit_n_samples(bad)
        with pytest.raises(ValueError, match="n_samples"):
            resolve_tx_n_samples(bad, None, None, 1e6)  # 两路口径一致
