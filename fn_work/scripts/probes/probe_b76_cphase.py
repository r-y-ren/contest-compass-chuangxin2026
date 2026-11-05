"""B53 C 相位直调复测（B76 真机验证后续——分辨管线监测时序 vs 物理链路变化）。

同款口径（fn_docs/实施-B53真机实证-20261019.json）：freq 2.45e9 / fs 1e6 /
rx_gain 30 / gen_tone(freq_offset_hz=1e5) 平台路径缺省幅度 / 连续流后台线程循环
start_tx（每轮 4×4096 样本）/ 每 4096 点 FFT→dB→fftshift / 期望 bin≈2450.1MHz。
两相位：A（tx_gain=0 不发射…实际 B53 A=增益 0 发射=底噪基线；C=gain 60）各读
~0.3s，打印期望 bin 块均 dB vs 全谱中位差——差 ≥15dB 判出峰（B53 实测 +37.3dB）。

用法（fn_work 下）：.venv/bin/python scripts/probes/probe_b76_cphase.py
发射授权口径：本脚本 C 相位含连续流发射约 1.5 秒（一次授权内完成，finally 必停）。
"""
from __future__ import annotations

import sys

sys.path.insert(0, "/mnt/data/Code/autoC/workspace/chuangxin2026/fn_work")

import threading
import time

import numpy as np

from src.open_b210_backend.open_b210_backend import open_b210_backend
from src.synthesize_style.gen_tone import gen_tone

CENTER_HZ = 2.45e9
FS = 1e6
EXPECT_MHZ = 2450.1
FFT_N = 4096
READ_BLOCKS = 12  # 每相位 12 次 read_samples，块大小由 RX 流决定，累计 ~0.3s 量级


def _spectrum_db(window: list[complex]) -> np.ndarray:
    arr = np.asarray(window, dtype=np.complex128)
    spec = np.abs(np.fft.fftshift(np.fft.fft(arr))) ** 2
    return 10 * np.log10(spec + 1e-30)


def _read_and_profile(backend, buffer: list[complex]) -> tuple[float, float, int, int]:
    """流式拼接：RX 块任意长短（recv 不足量常态）——入 buffer，攒满 FFT_N 切窗累计。"""
    acc = None
    n_win = 0
    bin_idx = None
    for _ in range(READ_BLOCKS):
        for chunk in backend.read_samples(4):
            buffer.extend(chunk["samples"])
        while len(buffer) >= FFT_N:
            window, buffer[:FFT_N] = buffer[:FFT_N], []
            db = _spectrum_db(window)
            if bin_idx is None:
                freqs = np.fft.fftshift(np.fft.fftfreq(FFT_N, 1 / FS)) + CENTER_HZ
                bin_idx = int(np.argmin(np.abs(freqs - EXPECT_MHZ * 1e6)))
            acc = db if acc is None else acc + db
            n_win += 1
    if acc is None or n_win == 0:
        raise SystemExit(f"采集 {READ_BLOCKS} 轮后仍无完整 {FFT_N} 样本窗（buffer={len(buffer)}）")
    bins = acc / n_win
    median = float(np.median(bins))
    return float(bins[bin_idx]), median, bin_idx, n_win


def main() -> None:
    iq = [complex(s) for s in gen_tone(freq_offset_hz=1e5, n_samples=4 * FFT_N, fs=FS)]
    stop = threading.Event()
    backend = open_b210_backend({"freq_hz": CENTER_HZ, "sample_rate": FS, "tx_gain_db": 0.0, "rx_gain_db": 30.0})
    try:
        print(f"== A 相位（tx_gain=0 连续流，底噪/泄漏基线）==")
        backend.set_tx_gain(0.0)

        def rung_loop():
            while not stop.is_set():
                backend.start_tx([iq])

        tx = threading.Thread(target=rung_loop, daemon=True)
        tx.start()
        time.sleep(0.2)
        buf: list[complex] = []
        a_bin, a_med, _, a_wins = _read_and_profile(backend, buf)
        buf = buf[-FFT_N:]  # 跨相位残窗弃用，重攒
        stop.set(); tx.join(timeout=2.0); backend.stop_tx()
        print(f"A: 期望 bin {a_bin:.1f} dB | 全谱中位 {a_med:.1f} dB | 差 {a_bin - a_med:+.1f} dB（{a_wins} 窗）")

        print("== C 相位（tx_gain=60 连续流，B53 同款）==")
        stop.clear()
        backend.set_tx_gain(60.0)
        tx = threading.Thread(target=rung_loop, daemon=True)
        tx.start()
        time.sleep(0.2)
        c_bin, c_med, idx, c_wins = _read_and_profile(backend, [])
        stop.set(); tx.join(timeout=2.0); backend.stop_tx()
        print(f"C: 期望 bin {c_bin:.1f} dB | 全谱中位 {c_med:.1f} dB | 差 {c_bin - c_med:+.1f} dB（bin idx={idx}, {c_wins} 窗）")
        lift = c_bin - a_bin
        print(f"\n判读：C−A 期望 bin 抬升 {lift:+.1f} dB | C 相位对中位差 {c_bin - c_med:+.1f} dB")
        verdict = "出峰（≥15dB）——链路通，缺口在管线监测时序" if (c_bin - c_med) >= 15 else "无峰（<15dB）——物理链路变化（天线/摆放/衰减器），下一步换回原天线复测"
        print(f"结论：{verdict}")
    finally:
        stop.set()
        try:
            backend.set_tx_gain(0.0)
            backend.stop_tx()
            backend.close()
        except Exception as exc:  # noqa: BLE001 - 收尾尽力
            print(f"收尾异常（已尽力停发射）: {exc}")


if __name__ == "__main__":
    main()
