"""相对增益标定入口（R166，run_leakage_calibration 三同构：入口/表格式/看板）。

自发自收逐档：每档（阶梯口径）设 TX gain → 发射恒包络参考信号 → 采集 dwell_s
接收功率（dB）→ 相邻档差值 delta_db=P(high)−P(low) 落 calibrations/
relative_gain.json（kind='relative_gain'，meta 如实标"非绝对 dBm——档间差值
口径"）。

口径（如实登记，R100 同款纪律）：
- **非绝对 dBm**：表只载档间差值——接收链绝对功率未经绝对功率计校准，禁止
  当 dBm 真值引用；meta.note 明示口径。
- **dwell_s**：每档**累计采样时长**（按后端 sample_rate 折算样本数，不墙钟
  睡眠）；每档独立 TX 会话（set_tx_gain→start_tx→采集→stop_transmit_safely
  收尾——发射逐次授权口径，档间不留发射态）。
- **参考信号**：恒包络单音块（幅度 _TX_AMPLITUDE）重复直到停旗——相对口径
  只关心总接收功率，无需逐频点覆盖（与 R100 chirp 激励的差异如实登记）。
- **TX 安全**：起线程到采集前全纳入 try/finally；收尾走 stop_transmit_safely
  唯一出口（每档独立 run_token——进程级幂等不吞档间停发射）；真机外置
  衰减器须保持串接。
- **不自动运行、不写其它表**：只有显式调用本函数/CLI 才发生；只写 out_path。
- 后端不可用（打不开/缺 start_tx/stop_tx/set_tx_gain/read_samples）→
  BackendError；参数形状/域错 → ValueError；TX 线程异常原样重抛。
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from datetime import datetime, timezone
from numbers import Real
from pathlib import Path

import numpy as np

from src.manage_backend_registry.register_backend import BackendError
from src.shared.normalize_monitor_block import normalize_monitor_block
from src.shared.stop_transmit_safely import stop_transmit_safely

__all__ = ["run_relative_gain_calibration"]

#: 表 kind（view_calibration_status 看板按此+relative_gain.json 探在位性）。
_TABLE_KIND = "relative_gain"
#: 档间差值口径注记（meta.note——非绝对 dBm 如实声明）。
_CALIBRATION_NOTE = "非绝对 dBm——档间差值口径"
#: 缺省档位序列（阶梯口径四档；六档阶梯场景可经 tx_gains 传入任意非空序列）。
_DEFAULT_TX_GAINS = (30.0, 40.0, 50.0, 60.0)
#: 缺省输出路径：仓库内 fn_work/calibrations/relative_gain.json（cwd 无关锚定，
#: 与 run_leakage_calibration CLI / view_calibration_status 看板同落点）。
_DEFAULT_OUT_PATH = str(
    Path(__file__).resolve().parents[2] / "calibrations" / "relative_gain.json"
)
#: B210 TX 增益域上界（发射红线：域外档位拒绝标定——0–89.75 与 configure 同口径）。
_TX_GAIN_MAX_DB = 89.75
#: 后端缺省参数（自发自收环回：2450MHz、fs=1MHz——域三十八监测带口径）。
_DEFAULT_FREQ_HZ = 2.45e9
_DEFAULT_SAMPLE_RATE_HZ = 1e6
#: 参考信号单块样本数与幅度（恒包络单音；功率由 TX 增益链决定）。
_TX_BLOCK_SAMPLES = 16384
_TX_AMPLITUDE = 0.2
#: TX 起振后的稳定等待（秒）；TX 线程 join 上限（秒）。
_TX_SETTLE_S = 0.2
_TX_JOIN_TIMEOUT_S = 5.0
#: 全零/无效功率压到 float 最小正数，保证 dB 有限（同 run_leakage_calibration）。
_POWER_FLOOR = float(np.finfo(np.float64).tiny)


def _finite_number(value: object, label: str) -> float:
    """有限实数校验（拒 bool/非数值/NaN/±inf），返回 float。"""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{label} 必须为有限实数（拒 bool/非数值），收到 {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} 必须为有限实数（拒 NaN/±inf），收到 {value!r}")
    return number


def _validate_dwell(dwell_s: object) -> float:
    """dwell_s 域校验：有限实数且 > 0（0 无样本可采；负/NaN/±inf/bool 拒）。"""
    dwell = _finite_number(dwell_s, "dwell_s")
    if dwell <= 0.0:
        raise ValueError(f"dwell_s 必须为正数（每档累计采样时长），收到 {dwell_s!r}")
    return dwell


def _validate_out_path(out_path: object) -> str:
    """输出路径：非空 str/PathLike。"""
    if not isinstance(out_path, (str, os.PathLike)) or not str(out_path).strip():
        raise ValueError(f"out_path 必须为非空路径，收到 {out_path!r}")
    return str(out_path)


def _validate_tx_gains(tx_gains: object) -> list[float]:
    """档位序列：非空 list/tuple of 有限实数，0–89.75 dB（发射红线域校验）。"""
    if not isinstance(tx_gains, (list, tuple)) or len(tx_gains) == 0:
        raise ValueError(
            f"tx_gains 必须为非空 list[float]（逐档阶梯），收到 {tx_gains!r}"
        )
    ladder: list[float] = []
    for index, gain in enumerate(tx_gains):
        value = _finite_number(gain, f"tx_gains[{index}]")
        if not 0.0 <= value <= _TX_GAIN_MAX_DB:
            raise ValueError(
                f"tx_gains[{index}] 超出发射增益域 [0, {_TX_GAIN_MAX_DB:g}] dB: {value!r}"
            )
        ladder.append(value)
    return ladder


def _backend_sample_rate(backend: object) -> float:
    """后端采样率（Hz）：缺失/非有限/≤0 → BackendError（档间功率无采样依据）。"""
    value = getattr(backend, "sample_rate", None)
    try:
        rate = _finite_number(value, "后端 sample_rate")
    except ValueError as exc:
        raise BackendError(f"后端不可用于相对增益标定：{exc}") from exc
    if rate <= 0.0:
        raise BackendError(f"后端 sample_rate 必须为正，收到 {rate!r}")
    return rate


def _resolve_backend(backend_raw: object, rx_channel: int = 0):
    """backend 解析：'b210'|'sim' 按缺省参数打开（返回 (实例, opened=True)）；
    注入对象直收（须具备 start_tx/stop_tx/set_tx_gain/read_samples 四鸭子，
    缺 → BackendError）；未知名/None → ValueError。"""
    if backend_raw is None:
        raise ValueError(
            "backend 必须为 'b210'|'sim' 或后端实例，收到 None（缺省请显式 'b210'）"
        )
    if isinstance(backend_raw, str):
        if backend_raw == "sim":
            from src.open_sim_backend.open_sim_backend import open_sim_backend

            backend = open_sim_backend(
                {
                    "freq_hz": _DEFAULT_FREQ_HZ,
                    "sample_rate": _DEFAULT_SAMPLE_RATE_HZ,
                    "tx_gain_db": 0.0,
                }
            )
            return backend, True
        if backend_raw == "b210":
            from src.open_b210_backend.open_b210_backend import open_b210_backend

            # rx_channel 透传（2026-11-17 定案配套：接收口=丝印 RX2=信道 B——
            # TRX1 与丝印 RX1 相邻不能同时接天线，RX1 口空置；缺省 0 向后兼容）
            backend = open_b210_backend(
                {
                    "freq_hz": _DEFAULT_FREQ_HZ,
                    "sample_rate": _DEFAULT_SAMPLE_RATE_HZ,
                    "tx_gain_db": 0.0,
                    "rx_channel": int(rx_channel),
                }
            )
            return backend, True
        raise ValueError(
            f"backend 必须为 'b210'|'sim' 或后端实例，收到 {backend_raw!r}"
        )
    for method in ("start_tx", "stop_tx", "set_tx_gain", "read_samples"):
        if not callable(getattr(backend_raw, method, None)):
            raise BackendError(
                f"后端缺可调用 {method}（相对增益标定须可发/停/设增益/采集），"
                f"收到 {backend_raw!r}"
            )
    return backend_raw, False


def _ref_blocks(stop_event: threading.Event):
    """恒包络单音参考块迭代器：同一块重复产出直到 stop_event 置位。

    相对口径只关心总接收功率（无需逐频点覆盖，与 R100 chirp 激励的差异如实
    登记）；功率仍由 TX 增益链决定。"""
    tone = np.full(_TX_BLOCK_SAMPLES, complex(_TX_AMPLITUDE, 0.0))
    while not stop_event.is_set():
        yield tone


def _start_tx_thread(backend, iq_blocks, stop_event=None):
    """起发射线程（R100 同款：B210 start_tx 同步发送整段须后台跑）；返回
    (thread, state)。启动等待失败/中断路径置停旗并 join（不留无限参考流）。"""
    state: dict = {"error": None, "started": threading.Event()}

    def _worker() -> None:
        state["started"].set()
        try:
            backend.start_tx(iq_blocks)
        except BaseException as exc:  # noqa: BLE001 - 主线程捕获后原样重抛
            state["error"] = exc

    thread = threading.Thread(
        target=_worker, name="relative-gain-calibration-tx", daemon=True
    )
    thread.start()
    if not state["started"].wait(timeout=_TX_JOIN_TIMEOUT_S):
        if stop_event is not None:
            stop_event.set()
        thread.join(timeout=_TX_JOIN_TIMEOUT_S)
        raise BackendError("相对增益标定发射线程未在 5s 内启动（已置停旗并 join）")
    return thread, state


def _capture_rx_power(backend, dwell_s: float) -> float:
    """单档接收功率采集：累计 dwell_s 时长样本，总均值功率→dB（10*log10）。

    输入: backend（须有 read_samples/sample_rate）/ dwell_s=累计采样时长（秒）。
    输出: float dB（均值 |IQ|² 的 dB 值——非绝对 dBm，口径见模块 docstring）。
    错误: 后端读异常 → BackendError（原文并入 __cause__）；dwell 期内零样本 →
          BackendError 如实拒（不伪造功率）。
    """
    read_samples = getattr(backend, "read_samples", None)
    if not callable(read_samples):
        raise BackendError(
            f"后端缺可调用 read_samples（相对增益标定采集），收到 {backend!r}"
        )
    sample_rate = _backend_sample_rate(backend)
    target_samples = max(1, int(math.ceil(sample_rate * dwell_s)))

    power_sum = 0.0
    samples_seen = 0
    while samples_seen < target_samples:
        try:
            chunk = read_samples(1)
        except BackendError:
            raise
        except Exception as exc:  # 底层读失败统一转域错误，原因链保留
            raise BackendError(
                f"相对增益标定读取失败: {type(exc).__name__}: {exc}"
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
                    f"相对增益标定 IQ 不可解析为复数: {exc}"
                ) from exc
            if samples.size == 0:
                continue
            if samples.ndim != 1 or not bool(np.all(np.isfinite(samples))):
                raise BackendError(
                    f"相对增益标定 IQ 形状/数值非法（须一维有限复数），"
                    f"收到 ndim={samples.ndim}"
                )
            power_sum += float(np.sum(np.abs(samples) ** 2))
            samples_seen += int(samples.size)
            if samples_seen >= target_samples:
                break

    if samples_seen == 0:
        raise BackendError(
            f"相对增益标定采集无样本（dwell_s={dwell_s!r} 期内零样本）——如实拒"
        )
    return 10.0 * math.log10(max(power_sum / float(samples_seen), _POWER_FLOOR))


def _write_relative_gain_table(deltas: list[dict], out_path: str, meta: dict) -> str:
    """按 R166 表格式原子落盘 relative_gain.json（临时文件+os.replace）。

    输入: deltas [{'from_gain','to_gain','delta_db'}] / out_path / meta（实测
          条件——note/backend/dwell_s/tx_gains/created_at）。
    输出: 表路径 str。
    错误: out_path 为目录/IO 失败 → ValueError/OSError（含路径；临时件清理）。
    """
    path = _validate_out_path(out_path)
    payload = {
        "kind": _TABLE_KIND,
        "status": "ok",
        "meta": meta,
        "deltas_db": deltas,
    }
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)  # fn_work/calibrations/ 目录确保在位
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


def run_relative_gain_calibration(request: dict) -> dict:
    """相对增益标定（自发自收逐档档间差值表，R166）。

    输入: request dict（键可缺省）——dwell_s: float 缺省 1.0（每档累计采样时长
          秒）；backend: 'b210'（缺省，真发射——发射逐次授权）| 'sim'（演练形态：
          TX/RX 环回）| 后端实例（测试/注入）；tx_gains: list[float] 缺省
          [30,40,50,60]（逐档阶梯，域 0–89.75）；rx_channel: int 缺省 0（2026-11-17
          定案配套：接收口=丝印 RX2=信道 B 用 1——TRX1 与丝印 RX1 相邻不能同时
          接天线；仅 b210 字符串后端路径消费）；out_path: str 缺省
          fn_work/calibrations/relative_gain.json（cwd 无关锚定）。
    输出: {'out_path': str, 'steps': int（档数）, 'deltas_db':
          [{'from_gain','to_gain','delta_db'}] 邻档差值列表}——表已原子落盘
          （kind='relative_gain'，meta 如实标非绝对口径）。
    错误: request 非 dict / dwell_s / tx_gains / out_path 域错 → ValueError；
          后端打不开/缺鸭子方法/采集零样本 → BackendError（透传或如实包装）；
          TX 线程异常原样重抛；**finally 兜底停发射**（每档独立 try/finally，
          收尾走 stop_transmit_safely 唯一出口——档间不留发射态）。
    """
    if not isinstance(request, dict):
        raise ValueError(
            f"request 必须为 dict（dwell_s/backend/tx_gains/out_path），"
            f"收到 {type(request).__name__}: {request!r}"
        )
    dwell = _validate_dwell(request.get("dwell_s", 1.0))
    ladder = _validate_tx_gains(request.get("tx_gains", list(_DEFAULT_TX_GAINS)))
    out_path = _validate_out_path(request.get("out_path", _DEFAULT_OUT_PATH))

    backend, opened = _resolve_backend(
        request.get("backend", "b210"), rx_channel=request.get("rx_channel", 0)
    )
    try:
        # 门禁（R100 M3 同款）：fs*dwell 须有限且可安全 ceil。
        sample_rate = _backend_sample_rate(backend)
        samples_span = float(sample_rate) * float(dwell)
        if not math.isfinite(samples_span) or samples_span > 2**53:
            raise ValueError(f"dwell_s 过大（fs*dwell={samples_span!r}）——无法安全采样")

        # 能力元数据（meta.backend 按实际后端如实记录）。
        capabilities = getattr(backend, "capabilities", None)
        backend_label = request.get("backend")
        if not isinstance(backend_label, str):
            backend_label = type(backend).__name__
        if callable(capabilities):
            try:
                caps = capabilities()
            except Exception:  # noqa: BLE001 - 能力查询失败不阻断标定
                caps = None
            if isinstance(caps, dict) and caps.get("kind"):
                backend_label = f"{backend_label}({caps['kind']})"

        powers_db: list[float] = []
        for index, gain in enumerate(ladder):
            # 每档独立 TX 会话：set_tx_gain → 起线程 → 采集 → finally 安全停发射。
            # 起线程到采集前全纳入 try/finally（R100 C1/C2 同款）。
            stop_event = threading.Event()
            thread = None
            tx_state: dict | None = None
            capture_error: BaseException | None = None
            stop_error: BaseException | None = None
            power_db: float | None = None
            try:
                try:
                    backend.set_tx_gain(gain)
                    thread, tx_state = _start_tx_thread(
                        backend, _ref_blocks(stop_event), stop_event
                    )
                except BaseException as exc:  # noqa: BLE001 - 起线程失败先停发射再透传
                    capture_error = exc
                if capture_error is None:
                    time.sleep(_TX_SETTLE_S)
                    try:
                        power_db = _capture_rx_power(backend, dwell)
                    except BaseException as exc:  # noqa: BLE001
                        capture_error = exc
            finally:
                stop_event.set()
                try:
                    # 收尾走安全停发射唯一出口（含增益归零；每档独立 run_token
                    # ——进程级幂等不吞档间停发射）。
                    stop_transmit_safely(
                        backend,
                        context={"origin": "run_relative_gain_calibration"},
                        run_token=("relative_gain_calibration", index),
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
                    f"相对增益标定发射线程 {_TX_JOIN_TIMEOUT_S:g}s 内未退出——"
                    "停止发射状态不确定，拒绝继续标定"
                )
            if capture_error is not None:
                raise capture_error
            if tx_state is not None and tx_state["error"] is not None:
                raise tx_state["error"]
            powers_db.append(float(power_db))

        deltas = [
            {
                "from_gain": ladder[index],
                "to_gain": ladder[index + 1],
                "delta_db": powers_db[index + 1] - powers_db[index],
            }
            for index in range(len(ladder) - 1)
        ]
        meta = {
            "note": _CALIBRATION_NOTE,
            "backend": backend_label,
            "dwell_s": dwell,
            "tx_gains": list(ladder),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        table_path = _write_relative_gain_table(deltas, out_path, meta)
        return {
            "out_path": table_path,
            "steps": len(ladder),
            "deltas_db": deltas,
        }
    finally:
        if opened:
            close = getattr(backend, "close", None)
            if callable(close):
                close()
