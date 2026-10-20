"""自漏标定入口（R100）——重写规约与签名意图详见 fn_docs/responsibility.md 域二十六。

两相位法：TX 关（基线）采一遍 RX 谱 → TX 开（连续扫频激励覆盖目标频段）采一遍
RX 谱 → 逐频点 ΔdB = P_on − P_off 即 `coupling_db` → 按 calibrate_leakage 会话格式
写 leakage.json（kind/status/points/freq_unit/coupling_unit/table + meta 实测条件）。

口径（如实登记）：
- **激励**：目标频段内连续扫频 chirp（`gen_chirp` 锯齿、恒包络、周期=块长），
  逐块重复直到停旗——单音只能给出一个可测频点，无法满足"逐频点 + ≥3 点"，
  故以覆盖目标频段的连续扫频音作为激励（实现偏差见 requirements R100 实施注记）。
- **dwell_s**：每相位**累计采样时长**（按后端 `sample_rate` 折算样本数，不墙钟
  睡眠）；真机 read_samples 按硬件节奏阻塞，实际墙钟≈dwell_s。
- **频轴**：FFT 频点 = 后端 `freq_hz` + fftshift(fftfreq(nfft, 1/sample_rate))；
  只保留目标频段 [lo, hi] MHz 内的频点（含端点）。
- **增益/发射红线**：本入口不改变既有发射链路——CLI 缺省 tx_gain_db=
  `resolve_base_tx_gain()`（60dB≈−20dBm@TRX1，串 30dB 衰减器后≈−50dBm@天线，
  既有口径）；外置 30dB 衰减器须保持串接。
- **不自动运行、不写其它表**：只有显式调用本函数/CLI 才发生；只写 out_path。
- 后端不可用（无 start_tx/stop_tx/read_samples、频段超采样窗/发射带宽）→
  BackendError；参数形状/域错 → ValueError；点数不足 3 点 → 表照写并标注
  insufficient（不伪造、不抛）。
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from datetime import datetime, timezone
from numbers import Real

import numpy as np

from src.calibrate_leakage.calibrate_leakage import (
    _MIN_POINTS,
    _TABLE_KIND,
    _validate_points,
)
from src.manage_backend_registry.register_backend import BackendError
from src.shared.normalize_monitor_block import normalize_monitor_block
from src.synthesize_style.gen_chirp import gen_chirp

__all__ = ["run_leakage_calibration"]

#: FFT 点数（频点分辨率 = sample_rate / nfft）。
_NFFT = 1024
#: 后端缺省采样率（backend=None 自动打开 B210 时的下限）。
_DEFAULT_SAMPLE_RATE_HZ = 1e6
#: B210 瞬时带宽上限（MHz 域换算用）。
_MAX_INSTANT_BW_HZ = 56e6
#: 每相位采集的相位名。
_PHASES = ("off", "on")
#: TX 起振后的稳定等待（秒）——让发射滤波器/流先进入稳态再采 on 相位。
_TX_SETTLE_S = 0.2
#: TX 线程 join 上限（秒）；超时 fail-closed 抛错。
_TX_JOIN_TIMEOUT_S = 5.0
#: 连续扫频激励的单块样本数（chirp 周期=块长，逐块重复）。
_TX_BLOCK_SAMPLES = 16384
#: 激励幅度（恒包络，−14dBFS 左右；功率仍由既有 TX 增益链决定）。
_TX_AMPLITUDE = 0.2
#: 全零/无效功率压到 float 最小正数，保证 dB 有限（同 capture_monitor_spectrum）。
_POWER_FLOOR = float(np.finfo(np.float64).tiny)


def _finite_number(value: object, label: str) -> float:
    """有限实数校验（拒 bool/非数值/NaN/±inf），返回 float。"""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{label} 必须为有限实数（拒 bool/非数值），收到 {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} 必须为有限实数（拒 NaN/±inf），收到 {value!r}")
    return number


def _finite_or_none(value: object) -> float | None:
    """meta 记账用：有限数值转 float，其余（Mock/None/NaN）回落 None（JSON 可序列化）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _validate_target_band(target_band: object) -> tuple[float, float]:
    """目标频段 (lo, hi) MHz：有限正数、lo ≤ hi、宽度 ≤ 56MHz（B210 瞬时带宽）。"""
    if not isinstance(target_band, (tuple, list)) or len(target_band) != 2:
        raise ValueError(
            f"target_band 必须为 (lo, hi) MHz 二元组，收到 {target_band!r}"
        )
    lo = _finite_number(target_band[0], "target_band[0]")
    hi = _finite_number(target_band[1], "target_band[1]")
    if lo <= 0.0 or hi <= 0.0:
        raise ValueError(f"target_band 频点必须为正（MHz），收到 ({lo}, {hi})")
    if hi <= lo:
        raise ValueError(f"target_band 须满足 lo < hi（非零宽频段），收到 ({lo}, {hi})")
    width_hz = (hi - lo) * 1e6
    if width_hz > _MAX_INSTANT_BW_HZ:
        raise ValueError(
            f"target_band 宽度 {hi - lo:g} MHz 超 B210 瞬时带宽 "
            f"{_MAX_INSTANT_BW_HZ / 1e6:g} MHz——请分段标定（每次 ≤56MHz）"
        )
    return lo, hi


def _positive_dwell(dwell_s: object) -> float:
    """dwell_s 域校验：有限实数且 > 0（0 无样本可采；负/NaN/±inf/bool 拒）。"""
    dwell = _finite_number(dwell_s, "dwell_s")
    if dwell <= 0.0:
        raise ValueError(f"dwell_s 必须为正数（每相位累计采样时长），收到 {dwell_s!r}")
    return dwell


def _validate_out_path(out_path: object) -> str:
    """输出路径：非空 str/PathLike。"""
    if not isinstance(out_path, (str, os.PathLike)) or not str(out_path).strip():
        raise ValueError(f"out_path 必须为非空路径，收到 {out_path!r}")
    return str(out_path)


def _band_center_hz(band: tuple[float, float]) -> float:
    return (band[0] + band[1]) / 2.0 * 1e6


def _band_width_hz(band: tuple[float, float]) -> float:
    return (band[1] - band[0]) * 1e6


def _backend_sample_rate(backend: object) -> float:
    """后端采样率（Hz）：缺失/非有限/≤0 → BackendError（自漏表频轴无依据）。"""
    value = getattr(backend, "sample_rate", None)
    try:
        rate = _finite_number(value, "后端 sample_rate")
    except ValueError as exc:
        raise BackendError(f"后端不可用于自漏标定：{exc}") from exc
    if rate <= 0.0:
        raise BackendError(f"后端 sample_rate 必须为正，收到 {rate!r}")
    return rate


def _backend_freq_hz(backend: object) -> float:
    """后端中心频率（Hz）：缺失/非有限/≤0 → BackendError。"""
    value = getattr(backend, "freq_hz", None)
    try:
        freq = _finite_number(value, "后端 freq_hz")
    except ValueError as exc:
        raise BackendError(f"后端不可用于自漏标定：{exc}") from exc
    if freq <= 0.0:
        raise BackendError(f"后端 freq_hz 必须为正，收到 {freq!r}")
    return freq


def _validate_backend_for_band(backend: object, band: tuple[float, float]) -> float:
    """后端能力/采样窗与目标频段一致性校验；返回采样率。

    目标频段必须完整落在 [freq_hz − fs/2, freq_hz + fs/2] 内，且宽度不超过
    后端发射带宽与采样率（否则表只能覆盖部分目标频段——不静默截断）。
    """
    for method in ("start_tx", "stop_tx", "read_samples"):
        if not callable(getattr(backend, method, None)):
            raise BackendError(
                f"后端缺可调用 {method}（自漏标定须可发射/采集/停发射），收到 {backend!r}"
            )
    sample_rate = _backend_sample_rate(backend)
    freq_hz = _backend_freq_hz(backend)
    lo_hz, hi_hz = band[0] * 1e6, band[1] * 1e6
    width_hz = hi_hz - lo_hz
    # 采样窗覆盖（浮点边界给相对容差——CLI 以 band 中心作 LO 时端点恰在 ±fs/2）
    tol = max(1.0, sample_rate) * 1e-9
    if lo_hz < freq_hz - sample_rate / 2.0 - tol or hi_hz > freq_hz + sample_rate / 2.0 + tol:
        raise BackendError(
            f"目标频段 [{band[0]:g}, {band[1]:g}] MHz 不在后端采样窗内"
            f"（freq_hz={freq_hz / 1e6:g} MHz, sample_rate={sample_rate / 1e6:g} MHz）"
        )
    if width_hz > sample_rate + tol:
        raise BackendError(
            f"目标频段宽度 {width_hz / 1e6:g} MHz 超后端采样率 "
            f"{sample_rate / 1e6:g} MHz（无法逐频点覆盖）"
        )
    tx_bw_raw = getattr(backend, "tx_bandwidth_hz", None)
    if tx_bw_raw is not None:
        try:
            tx_bw = _finite_number(tx_bw_raw, "后端 tx_bandwidth_hz")
        except ValueError as exc:
            raise BackendError(f"后端 tx_bandwidth_hz 非法：{exc}") from exc
        if tx_bw <= 0.0:
            raise BackendError(f"后端 tx_bandwidth_hz 必须为正，收到 {tx_bw!r}")
        if tx_bw + tol < width_hz:
            raise BackendError(
                f"目标频段宽度 {width_hz / 1e6:g} MHz 超后端发射带宽 "
                f"{tx_bw / 1e6:g} MHz（激励无法覆盖全带）"
            )
    return sample_rate


def _capture_leakage_phase(backend, phase, dwell_s):
    """单相位 RX 谱采集：累计 dwell_s 时长样本，逐块按 nfft 分段 FFT 功率平均。

    输入: backend（须有 read_samples/sample_rate/freq_hz）/ phase ∈ {'off','on'} /
          dwell_s=累计采样时长（秒，>0）。
    输出: [{'freq_mhz': float, 'power_db': float}] 按频点升序（nfft 个 bin 全量，
          目标频段过滤归 run_leakage_calibration）。
    错误: phase/dwell_s 域错 → ValueError；后端读异常/块形状异常 →
          BackendError（读异常原样并入 __cause__）。

    覆盖口径：每块按 nfft 切分为不重叠段逐段 FFT（末段补零）——B210 块
    65536 样本、chirp 周期 16384，若只取首段会反复采到扫频的同一小段（频带
    覆盖率不足）；分段平均覆盖整块全部扫频相位，逐频点耦合才可测。
    """
    if phase not in _PHASES:
        raise ValueError(f"phase 必须为 {'/'.join(_PHASES)} 之一，收到 {phase!r}")
    dwell = _positive_dwell(dwell_s)
    read_samples = getattr(backend, "read_samples", None)
    if not callable(read_samples):
        raise BackendError(
            f"后端缺可调用 read_samples（{phase} 相位采集），收到 {backend!r}"
        )
    sample_rate = _backend_sample_rate(backend)
    freq_hz = _backend_freq_hz(backend)
    target_samples = max(1, int(math.ceil(sample_rate * dwell)))

    power_sum = np.zeros(_NFFT, dtype=np.float64)
    spectra = 0
    samples_seen = 0
    while samples_seen < target_samples:
        try:
            chunk = read_samples(1)
        except BackendError:
            raise
        except Exception as exc:  # 底层读失败统一转域错误，原因链保留
            raise BackendError(
                f"自漏标定 {phase} 相位读取失败: {type(exc).__name__}: {exc}"
            ) from exc
        if chunk is None:
            break
        if isinstance(chunk, dict):
            chunk = [chunk]
        if not isinstance(chunk, (list, tuple)):
            raise BackendError(
                f"read_samples 须返回块列表（或块 dict），收到 {type(chunk).__name__}: {chunk!r}"
            )
        if not chunk:
            break
        for raw_block in chunk:
            block = normalize_monitor_block(raw_block)
            if not isinstance(block, dict):
                raise BackendError(
                    f"监测块须为 dict 或 (samples, meta) 二元组，收到 {type(block).__name__}"
                )
            raw_samples = block.get("samples")
            if raw_samples is None:
                continue
            try:
                samples = np.asarray(raw_samples, dtype=np.complex128)
            except (TypeError, ValueError) as exc:
                raise BackendError(
                    f"自漏标定 {phase} 相位 IQ 不可解析为复数: {exc}"
                ) from exc
            if samples.size == 0:
                continue
            if samples.ndim != 1 or not bool(np.all(np.isfinite(samples))):
                raise BackendError(
                    f"自漏标定 {phase} 相位 IQ 形状/数值非法"
                    f"（须一维有限复数），收到 ndim={samples.ndim}"
                )
            # 按 nfft 分段覆盖整块（末段补零）：B210 块 65536/chirp 周期 16384
            # 若只取首段会固定采到扫频同一小段——分段平均保证全带激励覆盖率。
            for start in range(0, samples.size, _NFFT):
                segment = samples[start : start + _NFFT]
                if segment.size < _NFFT:
                    window = np.zeros(_NFFT, dtype=np.complex128)
                    window[: segment.size] = segment
                else:
                    window = segment
                spectrum = np.fft.fftshift(np.fft.fft(window))
                power_sum += np.abs(spectrum) ** 2 / float(_NFFT)
                spectra += 1
            samples_seen += int(samples.size)
            if samples_seen >= target_samples:
                break

    if spectra == 0:
        return []
    power_db = 10.0 * np.log10(np.maximum(power_sum / float(spectra), _POWER_FLOOR))
    offsets_mhz = np.fft.fftshift(np.fft.fftfreq(_NFFT, d=1.0 / sample_rate)) / 1e6
    points = [
        {"freq_mhz": float(freq_hz / 1e6 + offset), "power_db": float(db)}
        for offset, db in zip(offsets_mhz, power_db)
    ]
    points.sort(key=lambda point: point["freq_mhz"])
    return points


def _index_spectrum(points: object, label: str) -> dict[float, float]:
    """相位谱转 {freq_mhz: power_db}：形状/数值/重复频点校验。"""
    if not isinstance(points, (list, tuple)):
        raise ValueError(f"{label} 必须为 [{{'freq_mhz','power_db'}}] 列表")
    indexed: dict[float, float] = {}
    for index, item in enumerate(points):
        if not isinstance(item, dict):
            raise ValueError(f"{label}[{index}] 必须为 dict，收到 {type(item).__name__}")
        freq = _finite_number(item.get("freq_mhz"), f"{label}[{index}].freq_mhz")
        power = _finite_number(item.get("power_db"), f"{label}[{index}].power_db")
        if freq <= 0.0:
            raise ValueError(f"{label}[{index}].freq_mhz 必须为正，收到 {freq}")
        if freq in indexed:
            raise ValueError(f"{label} 频点重复：{freq} MHz")
        indexed[freq] = power
    return indexed


def _compute_coupling_db(off_points, on_points):
    """TX 关/开两相位逐频点差 ΔdB→coupling_db（按频点升序）。

    输入: 两相位谱 [{'freq_mhz','power_db'}]（频点集合须完全一致）。
    输出: [{'freq_mhz': float, 'coupling_db': float}] 升序（coupling=off−on：
    既有 calibrate_leakage 口径 measured+coupling 回到无自漏基线，自漏为正增益时
    耦合为负 dB）。
    错误: 形状/数值非法、频点重复、两相位频点不齐、差值非有限 → ValueError。
    """
    off = _index_spectrum(off_points, "off_points")
    on = _index_spectrum(on_points, "on_points")
    if set(off) != set(on):
        missing_on = sorted(set(off) - set(on))
        missing_off = sorted(set(on) - set(off))
        raise ValueError(
            "两相位频点不一致（off/on 须逐点对齐）："
            f"on 缺 {len(missing_on)} 点 {missing_on[:3]}，"
            f"off 缺 {len(missing_off)} 点 {missing_off[:3]}"
        )
    rows = []
    for freq in sorted(off):
        coupling = off[freq] - on[freq]
        if not math.isfinite(coupling):
            raise ValueError(f"频点 {freq} MHz 的 coupling_db 非有限: {coupling}")
        rows.append({"freq_mhz": float(freq), "coupling_db": float(coupling)})
    return rows


def _write_leakage_table(points, out_path, meta=None):
    """按 calibrate_leakage 会话格式落盘 leakage.json（含 meta 实测条件）。

    输入: coupling 列表 / out_path / meta（可选 dict——目标频段、dwell、采样率、
          中心频率、增益、激励口径、操作者 setup_note 等实测条件）。
    输出: 表路径 str。
    错误: points 形状/数值非法 → ValueError；out_path 为目录/IO 失败 → ValueError/
          OSError（含路径）。
    """
    path = _validate_out_path(out_path)
    table = _validate_points(points)
    if meta is not None and not isinstance(meta, dict):
        raise ValueError(f"meta 必须为 dict 或 None，收到 {type(meta).__name__}")
    payload = {
        "kind": _TABLE_KIND,
        "status": "ok" if len(table) >= _MIN_POINTS else "insufficient",
        "points": len(table),
        "freq_unit": "MHz",
        "coupling_unit": "dB",
        "table": table,
    }
    if meta is not None:
        payload["meta"] = meta
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except IsADirectoryError as exc:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise ValueError(f"out_path 指向已存在目录，无法写出标定表: {path}") from exc
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return path


def _tx_blocks(backend, band: tuple[float, float], stop_event: threading.Event):
    """连续扫频激励块迭代器：同一 chirp 块重复产出直到 stop_event 置位。

    chirp 覆盖 [lo, hi] MHz（带宽=目标频段宽），中心偏移=频段中心−后端 LO；
    锯齿周期=块长，块边界相位连续。恒包络（幅度 _TX_AMPLITUDE）。
    """
    sample_rate = _backend_sample_rate(backend)
    freq_hz = _backend_freq_hz(backend)
    width_hz = _band_width_hz(band)
    center_offset_hz = _band_center_hz(band) - freq_hz
    iq = gen_chirp(
        center_hz=center_offset_hz,
        bandwidth_hz=width_hz,
        period_s=_TX_BLOCK_SAMPLES / sample_rate,
        n_samples=_TX_BLOCK_SAMPLES,
        fs=sample_rate,
        shape="sawtooth",
        amplitude=_TX_AMPLITUDE,
    )
    while not stop_event.is_set():
        yield iq


def _open_b210_backend_for_band(band: tuple[float, float]):
    """backend=None 时按目标频段自动打开 B210（中心=频段中心，采样率≥带宽）。"""
    width_hz = _band_width_hz(band)
    if width_hz > _MAX_INSTANT_BW_HZ:
        raise BackendError(
            f"目标频段宽度 {width_hz / 1e6:g} MHz 超 B210 瞬时带宽 "
            f"{_MAX_INSTANT_BW_HZ / 1e6:g} MHz"
        )
    sample_rate = min(_MAX_INSTANT_BW_HZ, max(_DEFAULT_SAMPLE_RATE_HZ, width_hz * 1.2))
    from src.open_b210_backend.open_b210_backend import open_b210_backend
    from src.shared.resolve_base_tx_gain import resolve_base_tx_gain

    return open_b210_backend(
        {
            "freq_hz": _band_center_hz(band),
            "sample_rate": sample_rate,
            "tx_bandwidth_hz": width_hz,
            "tx_gain_db": resolve_base_tx_gain(),
        }
    )


def _start_tx_thread(backend, iq_blocks, stop_event=None):
    """起发射线程（B210 start_tx 同步发送整段，须后台跑）；返回 (thread, state)。"""
    state: dict = {"error": None, "started": threading.Event()}

    def _worker() -> None:
        state["started"].set()
        try:
            backend.start_tx(iq_blocks)
        except BaseException as exc:  # noqa: BLE001 - 主线程捕获后原样重抛
            state["error"] = exc

    thread = threading.Thread(
        target=_worker, name="leakage-calibration-tx", daemon=True
    )
    thread.start()
    if not state["started"].wait(timeout=_TX_JOIN_TIMEOUT_S):
        # 门禁 C2：启动等待失败/中断路径必须置停旗并 join，不能让 worker
        # 继续消费无限 chirp（B210 stop_tx 不可依赖）。
        if stop_event is not None:
            stop_event.set()
        thread.join(timeout=_TX_JOIN_TIMEOUT_S)
        raise BackendError("自漏标定发射线程未在 5s 内启动（已置停旗并 join）")
    return thread, state


def _rx_gain_db(backend):
    """RX 增益实测条件：后端属性 → configure_report.applied.ch2_rx.gain_db → None。"""
    value = _finite_or_none(getattr(backend, "rx_gain_db", None))
    if value is not None:
        return value
    report = getattr(backend, "configure_report", None)
    if isinstance(report, dict):
        applied = report.get("applied")
        if isinstance(applied, dict):
            ch2 = applied.get("ch2_rx")
            if isinstance(ch2, dict):
                gain = _finite_or_none(ch2.get("gain_db"))
                if gain is not None:
                    return gain
    return _finite_or_none(getattr(backend, "_leakage_rx_gain_db", None))


def run_leakage_calibration(target_band, out_path, backend=None, dwell_s=1.0):
    """自漏标定编排：TX 关基线→TX 开自漏→逐频点耦合→写 leakage.json。

    输入: target_band=(lo, hi) MHz（≤56MHz）/ out_path 表路径 / backend 可选实例
          （None=按频段中心自动打开 B210）/ dwell_s 每相位累计采样时长（秒）。
    输出: {'table_path': str, 'points': int, 'status': 'ok'|'insufficient'}。
    错误: 参数形状/域错 → ValueError；后端不可用/频段超采样窗或发射带宽 →
          BackendError；TX 线程异常原样重抛；点数不足 3 点不抛（表照写并标注）。
    """
    band = _validate_target_band(target_band)
    dwell = _positive_dwell(dwell_s)
    path = _validate_out_path(out_path)

    opened = None
    if backend is None:
        opened = _open_b210_backend_for_band(band)
        backend = opened
    try:
        sample_rate = _validate_backend_for_band(backend, band)
        # 门禁 M3：fs*dwell 必须有限且在可表示范围（极端 dwell 不落到 ceil 溢出）。
        samples_span = float(sample_rate) * float(dwell)
        if not math.isfinite(samples_span) or samples_span > 2**53:
            raise ValueError(
                f"dwell_s 过大（fs*dwell={samples_span!r}）——无法安全采样"
            )
        stop_tx = getattr(backend, "stop_tx")
        # ① TX 关基线：先确保发射停，再采一段 RX 谱
        stop_tx()
        off_points = _capture_leakage_phase(backend, "off", dwell)

        # ② TX 开自漏：后台连续扫频，采 on 相位，随后先停发射再收线程。
        # 门禁 C1/C2：从起线程的第一行起就纳入 try/finally——start 后、
        # capture 前的 KeyboardInterrupt 也不得留下发射态。
        stop_event = threading.Event()
        thread = None
        tx_state = None
        capture_error = None
        stop_error = None
        on_points = []
        try:
            try:
                thread, tx_state = _start_tx_thread(
                    backend, _tx_blocks(backend, band, stop_event), stop_event
                )
            except BaseException as exc:  # noqa: BLE001 - 起线程失败先停发射再透传
                capture_error = exc
            if capture_error is None:
                time.sleep(_TX_SETTLE_S)
                on_points = _capture_leakage_phase(backend, "on", dwell)
        except BaseException as exc:  # noqa: BLE001 - 先停发射再原样重抛
            capture_error = exc
        finally:
            stop_event.set()
            try:
                # 最终收尾走安全停发射唯一出口（增益归零+事件；B210 stop_tx
                # 本体不可依赖——门禁 C0/I-safe）。
                from src.shared.stop_transmit_safely import stop_transmit_safely

                stop_transmit_safely(
                    backend,
                    context={"origin": "run_leakage_calibration"},
                )
            except BaseException as exc:  # noqa: BLE001 - 安全动作失败优先上报
                stop_error = exc
            if thread is not None:
                thread.join(timeout=_TX_JOIN_TIMEOUT_S)
                alive = thread.is_alive()
            else:
                alive = False
        if stop_error is not None:
            raise stop_error
        if alive:
            raise BackendError(
                f"自漏标定发射线程 {_TX_JOIN_TIMEOUT_S:g}s 内未退出——"
                "停止发射状态不确定，拒绝继续写表"
            )
        if capture_error is not None:
            raise capture_error
        if tx_state["error"] is not None:
            raise tx_state["error"]

        # ③ 逐频点耦合 + 目标频段过滤（不静默截断：频段由 _validate 保证完整覆盖）
        coupling = _compute_coupling_db(off_points, on_points)
        lo, hi = band
        in_band = [point for point in coupling if lo <= point["freq_mhz"] <= hi]

        # ④ 实测条件落 meta（屏蔽盒/天线位置由操作者经 CLI --setup-note 提供）
        capabilities = getattr(backend, "capabilities", None)
        kind = type(backend).__name__
        if callable(capabilities):
            try:
                caps = capabilities()
            except Exception:  # noqa: BLE001 - 能力查询失败不阻断标定（meta 降级为类名）
                caps = None
            if isinstance(caps, dict) and caps.get("kind"):
                kind = str(caps["kind"])
        meta = {
            "target_band_mhz": [lo, hi],
            "dwell_s": dwell,
            "sample_rate_hz": sample_rate,
            "freq_center_hz": _backend_freq_hz(backend),
            "nfft": _NFFT,
            "phases": list(_PHASES),
            "excitation": "continuous_chirp",
            "tx_amplitude": _TX_AMPLITUDE,
            "backend_kind": kind,
            "tx_gain_db": _finite_or_none(getattr(backend, "tx_gain_db", None)),
            "rx_gain_db": _rx_gain_db(backend),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        setup_note = getattr(backend, "_leakage_setup_note", None)
        if setup_note:
            meta["setup_note"] = str(setup_note)

        table_path = _write_leakage_table(in_band, path, meta=meta)
        status = "ok" if len(in_band) >= _MIN_POINTS else "insufficient"
        return {"table_path": table_path, "points": len(in_band), "status": status}
    finally:
        if opened is not None:
            close = getattr(opened, "close", None)
            if callable(close):
                close()
