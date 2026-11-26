"""_block_power_gate 单测（R184·域四十二；B107）：合成 IQ 直测块功率门——恒包络与起伏
包络的开段边界、滞回保持、尾巴并入最后一块、零功率块、入参校验、确定性、门限注入、
向量化滞回与朴素逐块循环的等价。无硬件；门限一律取 R184 初值（不为合成输入调参）。
被测实现口径见 src/predict_style/_block_power_gate.py 模块 docstring。
"""
from __future__ import annotations

import numpy as np
import pytest

import src.predict_style._block_power_gate as bpg
from src.predict_style._block_power_gate import _block_power_gate
from src.synthesize_style.gen_pulse import gen_pulse

#: 输出恰五键（R184 口径的键序）。
_KEYS = ["mask", "floor_db", "open_db", "close_db", "dynamic_range_db"]
#: 合成底噪幅度（复高斯每实部方差 1e-6 → 平均功率 2e-6 ≈ -57 dB）；信号平均功率 1（0 dB）。
_NOISE_AMP = 1e-3
_FLOOR_DB = 10.0 * np.log10(2e-6)


def _noise(n, seed):
    rng = np.random.default_rng(seed)
    return _NOISE_AMP * (rng.standard_normal(n) + 1j * rng.standard_normal(n))


def _framed(emission, lead=1024, trail=1024, seed=11):
    """发射段前后各垫 lead/trail 样本底噪 → (IQ, 发射段真值区间 [lead, lead+len))。"""
    emission = np.asarray(emission, dtype=np.complex128)
    iq = np.concatenate(
        [_noise(lead, seed), emission + _noise(emission.size, seed + 1), _noise(trail, seed + 2)]
    )
    return iq, (lead, lead + emission.size)


def _tone(n, freq=0.1):
    return np.exp(1j * 2.0 * np.pi * freq * np.arange(n))


def _bandlimited_noise(n, band=0.2, seed=7):
    """带限复高斯噪声（|f|<band，幅度归一到平均功率 1——Rayleigh 起伏包络）。"""
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n) + 1j * rng.standard_normal(n)
    noise = np.fft.ifft(np.fft.fft(white) * (np.abs(np.fft.fftfreq(n)) < band))
    return noise / np.sqrt(float((np.abs(noise) ** 2).mean()))


def _blocks_db(db, samples_per_block=4):
    """按给定的块对数功率序列合成 IQ：每块 samples_per_block 个同幅样本（sqrt 功率）。"""
    amp = np.sqrt(10.0 ** (np.asarray(db, dtype=np.float64) / 10.0))
    return np.repeat(amp, samples_per_block).astype(np.complex128)


def _naive(iq, block_size, open_db, close_db, quantile):
    """朴素逐块扫描（参照实现：分块均值→对数→零功率块按 finite.min()−30 计入分位→顺序滞回）。"""
    x = np.asarray(iq, dtype=np.complex128)
    n_blocks = -(-x.size // block_size)
    power = np.array(
        [float((np.abs(x[i * block_size:(i + 1) * block_size]) ** 2).mean()) for i in range(n_blocks)]
    )
    with np.errstate(divide="ignore"):
        block_db = 10.0 * np.log10(power)
    finite_mask = np.isfinite(block_db)
    finite = block_db[finite_mask]
    if finite.size == 0:
        return np.zeros(n_blocks, dtype=bool)
    floor = float(np.quantile(np.where(finite_mask, block_db, float(finite.min()) - 30.0), quantile))
    mask = np.zeros(n_blocks, dtype=bool)
    state = False
    for i, value in enumerate(block_db):
        if not np.isfinite(value):
            state = False
        elif not state:
            state = value >= floor + open_db
        elif value < floor + close_db:
            state = False
        mask[i] = state
    return mask


def _edge_error_blocks(mask, truth):
    """(首个开块起点−真值起点, 末个开块终点−真值终点)，单位＝块。"""
    idx = np.flatnonzero(mask)
    assert idx.size > 0, "掩码全关——无开段可核边界"
    block = int(bpg.GATE_BLOCK_SIZE)
    return idx[0] * block - truth[0], (idx[-1] + 1) * block - truth[1]


def _dirty(value):
    iq = _tone(1024)
    iq[5] = value
    return iq


# --- 五键契约与底噪/门限读数 ---


def test_block_power_gate_returns_exactly_five_keys():
    """输出恰五键：mask 为一维 bool ndarray、其余四键为 float；open＝floor＋开增量、
    close＝floor＋关增量（R184 初值 +4／+2 dB）。"""
    out = _block_power_gate(_framed(_tone(4096))[0])
    assert list(out) == _KEYS
    assert isinstance(out["mask"], np.ndarray) and out["mask"].dtype == np.bool_
    assert out["mask"].ndim == 1
    for key in _KEYS[1:]:
        assert type(out[key]) is float, key
    assert (bpg.GATE_OPEN_DB, bpg.GATE_CLOSE_DB, bpg.GATE_BLOCK_SIZE) == (4.0, 2.0, 256)
    assert out["open_db"] == pytest.approx(out["floor_db"] + 4.0)
    assert out["close_db"] == pytest.approx(out["floor_db"] + 2.0)


def test_block_power_gate_floor_is_noise_quantile():
    """底噪＝块对数功率的 10 分位：底噪块占 33%（>10%）→ 分位落在底噪上，floor≈-57 dB
    （合成底噪平均功率 2e-6）；动态范围＝90 分位（发射 0 dB）−10 分位 ≈ 57 dB。"""
    out = _block_power_gate(_framed(_tone(4096))[0])
    assert out["floor_db"] == pytest.approx(_FLOOR_DB, abs=2.0)
    assert out["dynamic_range_db"] == pytest.approx(-_FLOOR_DB, abs=3.0)


def test_block_power_gate_mask_follows_emission_blocks():
    """开块＝发射段块（前后底噪块全关）：发射 4096 样本＝16 块、前后各 4 块底噪。"""
    out = _block_power_gate(_framed(_tone(4096))[0])
    assert out["mask"].size == 24
    assert out["mask"].tolist() == [False] * 4 + [True] * 16 + [False] * 4


# --- R184 验收①：恒包络与起伏包络的开段边界误差 ≤2 块 ---


def test_block_power_gate_constant_envelope_tone_edges_within_two_blocks():
    """恒包络（tone，前后带底噪）：开段边界误差 ≤2 块。"""
    iq, truth = _framed(_tone(8192))
    start_err, end_err = _edge_error_blocks(_block_power_gate(iq)["mask"], truth)
    assert abs(start_err) <= 2 and abs(end_err) <= 2


@pytest.mark.parametrize("seed", [7, 8, 9])
def test_block_power_gate_bandlimited_noise_edges_within_two_blocks(seed):
    """起伏包络（bandlimited_noise——Rayleigh 起伏；改前逐点包络门会被切碎）：开段边界
    误差 ≤2 块，且发射段内部（去掉两端各 1 个过渡块）无一块被判关。"""
    iq, truth = _framed(_bandlimited_noise(8192, seed=seed))
    mask = _block_power_gate(iq)["mask"]
    start_err, end_err = _edge_error_blocks(mask, truth)
    assert abs(start_err) <= 2 and abs(end_err) <= 2
    block = int(bpg.GATE_BLOCK_SIZE)
    assert mask[truth[0] // block + 1 : truth[1] // block - 1].all()


@pytest.mark.parametrize(
    "pulse_width_s, repeat_hz",
    [(20e-6, 5e3), (10e-6, 20e3), (40e-6, 5e3)],  # 周期 200／50／200 样本——均 ≤ 块长
)
def test_block_power_gate_pulse_train_edges_within_two_blocks(pulse_width_s, repeat_hz):
    """起伏包络（pulse 形态——周期 ≤ 块长的脉冲串带载波，块平均功率恒定；gen_pulse
    物理口径合成，fs=1e6）：开段边界误差 ≤2 块。周期 > 块长的低占空脉冲串其间隙整块
    为底噪、掩码斑驳——那是三态 fallback_full 的如实读数，见
    tests/predict_style/test_r184_block_power_gate.py。"""
    emission, _meta = gen_pulse(pulse_width_s, repeat_hz, 8192, carrier_hz=0.1e6, fs=1e6)
    iq, truth = _framed(emission)
    start_err, end_err = _edge_error_blocks(_block_power_gate(iq)["mask"], truth)
    assert abs(start_err) <= 2 and abs(end_err) <= 2


# --- 滞回 ---


def test_block_power_gate_hysteresis_holds_state_between_thresholds():
    """滞回：两门限之间（底噪+2～+4 dB）保持原状态——底噪 → [+3]（仍关）→ [+5]（开）
    → [+3]（保持开）→ [+1]（关）→ [+3]（保持关）。块长取 4、每块 4 个同幅样本。"""
    floor = -60.0
    seq = (
        [floor] * 3 + [floor + 3] * 2 + [floor + 5] * 2
        + [floor + 3] * 3 + [floor + 1] * 2 + [floor + 3] * 2
    )
    out = _block_power_gate(_blocks_db(seq), block_size=4)
    assert out["floor_db"] == pytest.approx(floor, abs=1e-9)
    assert out["mask"].tolist() == [False] * 5 + [True] * 5 + [False] * 4


def test_block_power_gate_between_thresholds_follows_prior_state():
    """同一电平（底噪+3 dB）因前态而异：前面是开段则保持开、前面是底噪则保持关。"""
    floor = -60.0
    after_on = _block_power_gate(_blocks_db([floor] * 4 + [floor + 6] * 2 + [floor + 3] * 4), block_size=4)
    after_off = _block_power_gate(_blocks_db([floor] * 4 + [floor + 3] * 4), block_size=4)
    assert after_on["mask"][6:].tolist() == [True] * 4
    assert after_off["mask"][4:].tolist() == [False] * 4


def test_block_power_gate_thresholds_are_inclusive():
    """已开时功率恰在关门限上（+2 dB）不算跌破、保持开；恰在开门限上（+4 dB）由关
    转开（口径：功率 ≥ 开门限→开；已开时功率 < 关门限→关）。"""
    floor = -60.0
    at_close = _block_power_gate(_blocks_db([floor] * 4 + [floor + 6] * 2 + [floor + 2] * 3), block_size=4)
    at_open = _block_power_gate(_blocks_db([floor] * 4 + [floor + 4] * 3), block_size=4)
    assert at_close["mask"].tolist() == [False] * 4 + [True] * 5
    assert at_open["mask"].tolist() == [False] * 4 + [True] * 3


def test_block_power_gate_vectorized_scan_matches_naive_loop():
    """向量化滞回与朴素逐块扫描逐位同构（随机块功率 200 组 × 4 组门限；电平栅格含
    恰落在门限上与两门限之间的值，以及零功率块 -inf）。"""
    rng = np.random.default_rng(0)
    grid = np.array([-np.inf, -60.0, -59.0, -58.0, -57.9, -57.0, -56.0, -55.9, -50.0, -30.0, 0.0])
    for trial in range(200):
        db = rng.choice(grid, size=int(rng.integers(1, 40)))
        if trial % 5 == 0:
            db[0] = -60.0  # 保证有有限底噪块
        iq = _blocks_db(db)
        for open_db, close_db in ((4.0, 2.0), (1.0, 0.5), (10.0, 9.0), (3.0, 0.01)):
            got = _block_power_gate(iq, block_size=4, open_db=open_db, close_db=close_db)
            assert got["mask"].tolist() == _naive(iq, 4, open_db, close_db, bpg.GATE_FLOOR_QUANTILE).tolist(), trial


# --- 尾巴并入最后一块 / 零功率块 ---


def test_block_power_gate_tail_merges_into_last_block():
    """不足一块的尾巴并入最后一块：1024+44 样本 → 5 块（末块只含 44 样本）；末块是
    发射则开、是底噪则关。"""
    block = int(bpg.GATE_BLOCK_SIZE)
    n = 4 * block + 44
    noise_only = _block_power_gate(_noise(n, 3))
    assert noise_only["mask"].size == 5 and not noise_only["mask"].any()
    tail_on = _block_power_gate(np.concatenate([_noise(4 * block, 3), _tone(44) + _noise(44, 4)]))
    assert tail_on["mask"].tolist() == [False, False, False, False, True]


def test_block_power_gate_block_count_is_ceiling():
    """块数＝ceil(n/块长)：256 → 1 块、257 → 2 块、不足一块（100）→ 1 块。"""
    assert _block_power_gate(_tone(100))["mask"].size == 1
    assert _block_power_gate(_tone(256))["mask"].size == 1
    assert _block_power_gate(_tone(257))["mask"].size == 2


def test_block_power_gate_zero_power_blocks_use_min_minus_30_db():
    """零功率块（power==0 / block_db==-inf）按「最小有限块对数功率 − 30 dB」计入
    底噪与动态范围分位，且零功率块掩码恒关（False）：发射段前后为严格零的合成录音
    （零块 8/24=33.3% > 10%），有限块均为 0 dB → floor=-30 dB、dynamic_range=30 dB、
    open=-26 dB、close=-28 dB → 中间 16 块发射段全开、前后零块恒关。"""
    block = int(bpg.GATE_BLOCK_SIZE)
    iq = np.concatenate([np.zeros(4 * block), _tone(16 * block), np.zeros(4 * block)])
    out = _block_power_gate(iq)
    assert out["floor_db"] == pytest.approx(-30.0, abs=1e-9)
    assert out["open_db"] == pytest.approx(-26.0, abs=1e-9)
    assert out["close_db"] == pytest.approx(-28.0, abs=1e-9)
    assert out["dynamic_range_db"] == pytest.approx(30.0, abs=1e-9)
    assert out["mask"].tolist() == [False] * 4 + [True] * 16 + [False] * 4


def test_block_power_gate_zero_power_block_is_off_and_resets_hysteresis():
    """零功率块掩码恒关，且遇到零功率块时滞回状态重置为关：前面已开（-50 dB），
    紧接单个零功率块（-inf）强制关断并重置滞回，后续处于两门限之间（-57 dB ∈
    [-58, -56)）的块保持关（不沿用零块之前的开状态）。"""
    # 20 块中仅 1 个零块（5% < 10% 分位），10 分位仍精确落在 -60 dB
    seq = [-60.0] * 10 + [-50.0] * 3 + [-np.inf] + [-57.0] * 2 + [-60.0] * 4
    out = _block_power_gate(_blocks_db(seq), block_size=4)
    assert out["floor_db"] == pytest.approx(-60.0, abs=1e-9)
    assert out["mask"].tolist() == [False] * 10 + [True] * 3 + [False] + [False] * 2 + [False] * 4


def test_block_power_gate_all_zero_iq_is_all_off():
    """全零 IQ（无有限功率块）：mask 全关、floor/open/close 均 −inf、动态范围记 0.0。"""
    out = _block_power_gate(np.zeros(1024))
    assert out["mask"].tolist() == [False] * 4
    assert out["floor_db"] == -np.inf and out["open_db"] == -np.inf
    assert out["close_db"] == -np.inf
    assert out["dynamic_range_db"] == 0.0


# --- 输入形态与确定性 ---


def test_block_power_gate_input_forms_agree():
    """complex128 ndarray／complex64 ndarray／Python 复数 list／实数数组均可收；前三种
    同一信号的掩码相同（内部规整为 complex128）。"""
    iq = _framed(_tone(4096))[0]
    ref = _block_power_gate(iq)
    assert _block_power_gate(iq.astype(np.complex64))["mask"].tolist() == ref["mask"].tolist()
    assert _block_power_gate(iq.tolist())["mask"].tolist() == ref["mask"].tolist()
    real = _block_power_gate(
        np.concatenate([_noise(1024, 3).real, (_tone(4096) + _noise(4096, 4)).real])
    )
    assert real["mask"].size == 20


def test_block_power_gate_deterministic():
    """确定性：同输入两次调用的五键返回值逐位相同（mask 逐字节、float 逐位）。"""
    iq = _framed(_bandlimited_noise(6144, seed=5))[0]
    first, second = _block_power_gate(iq), _block_power_gate(iq)
    assert first["mask"].tobytes() == second["mask"].tobytes()
    for key in _KEYS[1:]:
        assert first[key] == second[key], key


# --- 门限可注入 ---


def test_block_power_gate_thresholds_injectable():
    """门限可注入：底噪分位与开/关增量各自生效——floor＝对应分位、open＝floor＋开增量、
    close＝floor＋关增量（8 块：底噪×2、-40 dB×4、-20 dB×2）。"""
    seq = [-60.0] * 2 + [-40.0] * 4 + [-20.0] * 2
    median = _block_power_gate(_blocks_db(seq), block_size=4, floor_quantile=0.5)
    assert median["floor_db"] == pytest.approx(-40.0)
    assert median["open_db"] == pytest.approx(-36.0)
    assert median["close_db"] == pytest.approx(-38.0)
    tenth = _block_power_gate(_blocks_db(seq), block_size=4)
    assert tenth["floor_db"] == pytest.approx(-60.0)
    assert tenth["open_db"] == pytest.approx(-56.0) and tenth["close_db"] == pytest.approx(-58.0)
    custom = _block_power_gate(_blocks_db(seq), block_size=4, open_db=7.5, close_db=1.5)
    assert custom["open_db"] == pytest.approx(-52.5) and custom["close_db"] == pytest.approx(-58.5)


def test_block_power_gate_injected_thresholds_change_the_mask():
    """注入的门限实际改变掩码：底噪+2.95 dB 的块在缺省门限（开 +4）下保持关，在开 +2.9
    的门限下由关转开。"""
    floor = -60.0
    seq = [floor] * 4 + [floor + 2.95] * 4
    default = _block_power_gate(_blocks_db(seq), block_size=4)
    narrow = _block_power_gate(_blocks_db(seq), block_size=4, open_db=2.9, close_db=2.0)
    assert default["mask"].tolist() == [False] * 8
    assert narrow["open_db"] == pytest.approx(floor + 2.9)
    assert narrow["close_db"] == pytest.approx(floor + 2.0)
    assert narrow["mask"].tolist() == [False] * 4 + [True] * 4


def test_block_power_gate_block_size_injectable():
    """块长可注入：同一 IQ 按 256／64／512 分块的掩码长度分别为 ceil(n/块长)。"""
    iq = _framed(_tone(4096))[0]
    assert _block_power_gate(iq)["mask"].size == 24
    assert _block_power_gate(iq, block_size=64)["mask"].size == 96
    assert _block_power_gate(iq, block_size=np.int64(512))["mask"].size == 12


# --- 入参校验（消息点名参数） ---


@pytest.mark.parametrize(
    "kwargs, exc_type, needle",
    [
        (dict(iq=np.zeros(0, dtype=np.complex128)), ValueError, "iq 为空"),
        (dict(iq=np.zeros((512, 2))), ValueError, "一维"),
        (dict(iq=_dirty(np.nan)), ValueError, "非有限"),
        (dict(iq=_dirty(np.inf)), ValueError, "非有限"),
        (dict(iq="abc"), TypeError, "iq"),
        (dict(iq=None), TypeError, "iq"),
        (dict(iq={"a": 1}), TypeError, "iq"),
        (dict(iq=np.array([True, False] * 512)), TypeError, "dtype"),
        (dict(iq=np.array(["1", "2"])), TypeError, "dtype"),
        (dict(iq=_tone(1024), block_size=0), ValueError, "block_size"),
        (dict(iq=_tone(1024), block_size=-256), ValueError, "block_size"),
        (dict(iq=_tone(1024), block_size=256.0), ValueError, "block_size"),
        (dict(iq=_tone(1024), block_size=True), ValueError, "block_size"),
        (dict(iq=_tone(1024), open_db=float("nan")), ValueError, "open_db"),
        (dict(iq=_tone(1024), open_db=float("inf")), ValueError, "open_db"),
        (dict(iq=_tone(1024), open_db="4"), ValueError, "open_db"),
        (dict(iq=_tone(1024), open_db=True), ValueError, "open_db"),
        (dict(iq=_tone(1024), close_db=float("nan")), ValueError, "close_db"),
        (dict(iq=_tone(1024), open_db=2.0, close_db=2.0), ValueError, "open_db"),
        (dict(iq=_tone(1024), open_db=1.0, close_db=2.0), ValueError, "open_db"),
        (dict(iq=_tone(1024), floor_quantile=0.0), ValueError, "floor_quantile"),
        (dict(iq=_tone(1024), floor_quantile=1.0), ValueError, "floor_quantile"),
        (dict(iq=_tone(1024), floor_quantile=-0.1), ValueError, "floor_quantile"),
        (dict(iq=_tone(1024), floor_quantile=1.5), ValueError, "floor_quantile"),
        (dict(iq=_tone(1024), floor_quantile=float("nan")), ValueError, "floor_quantile"),
    ],
)
def test_block_power_gate_input_validation(kwargs, exc_type, needle):
    """入参校验：空 IQ／非一维／含 NaN·inf／非数组形态／非数值 dtype／block_size 非正
    整数／门限非有限数／open_db ≤ close_db／floor_quantile 越界——各抛 ValueError 或
    TypeError，消息点名出错的参数。"""
    with pytest.raises(exc_type) as excinfo:
        _block_power_gate(**kwargs)
    message = str(excinfo.value)
    assert needle in message, message


@pytest.mark.parametrize(
    "value, needle",
    [
        (dict(block_size=0), "0"),
        (dict(open_db=float("inf")), "inf"),
        (dict(floor_quantile=1.5), "1.5"),
    ],
)
def test_block_power_gate_validation_message_names_the_value(value, needle):
    """校验消息带上收到的值（非整数/非有限/越界三类各一）。"""
    with pytest.raises(ValueError) as excinfo:
        _block_power_gate(_tone(1024), **value)
    assert needle in str(excinfo.value)


def test_block_power_gate_low_duty_dynamic_range_exceeds_contiguous_threshold():
    """B107 41 条真机回放校准锁：活跃段仅占 ~8% 的低占空比发射，99 分位动态范围仍
    显著大于 6 dB（0.90 分位则会落回底噪使动态范围 <6 dB、误判 contiguous）。"""
    assert bpg.RANGE_HIGH_QUANTILE == 0.99
    rng = np.random.default_rng(107)
    # 100 块中 92 块底噪、8 块 +15 dB 突发（占空比 8%，低于 10%）
    n_blocks = 100
    block = int(bpg.GATE_BLOCK_SIZE)
    noise = (rng.normal(0.0, 1e-3, n_blocks * block) + 1j * rng.normal(0.0, 1e-3, n_blocks * block)) / np.sqrt(2.0)
    noise[: 8 * block] = 0.05 * np.exp(1j * np.linspace(0, 80, 8 * block))
    out = _block_power_gate(noise)
    assert out["dynamic_range_db"] >= 10.0
