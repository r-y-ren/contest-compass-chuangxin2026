"""联合特征向量构造纯函数——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

〔新增·演进轮⑨ 2026-11-06（R142）："训练=评测=部署"联合特征口径由此承载
（先例 spectral_template_match 同型上提）——dB 时间平均谱向量+轨迹标量按
固定次序拼接为单一向量，模板与待测同构拼接，下游欧氏距离自动兼顾两域
（谱形+轨迹）。时均谱 sweep↔chirp 同构的破解落点；设计先例=JSR-GFNet
双流融合的轻量同构（docs/前沿技术与实现方案补充.md §4.1）。〕
"""
from __future__ import annotations

import math
from numbers import Real

import numpy as np

from src.shared.build_track_scalars import build_track_scalars
from src.shared.frame_spectral_correlation import (
    _coerce_iq,
    _hann,
    frame_spectral_correlation,
)
from src.shared.occupied_bandwidth_feature import occupied_bandwidth_feature

__all__ = [
    "CURRENT_FEATURE_VERSION",
    "LEGACY_FEATURE_VERSION",
    "build_joint_feature",
]

#: 轨迹段尺度因子（B82 调参史注）：×2 中间态已回退——混合模板下轨迹污染
#: （环境尖峰帧劫持帧峰/argmax 对梳状谱失效）曾为主导项，降尺度缓解；但
#: 根因=模板域混（sim 深谷形状拖偏），域分离模板（纯真机）后 ×10 保持
#: b 级 9/10 且 sim 门控 CV 判别不受损（×2 实测伤 sim 域 1.0→0.8）——终态
#: ×10。污染轨迹在同域模板（真机 train 同污染）下反向成为匹配特征。
_TRACK_SCALE = 10.0

#: R185 特征版本契约：v1 为既有 131 维（nfft=256），v2 追加 3 维细刻度时频结构特征（134 维）。
LEGACY_FEATURE_VERSION = "v1"
CURRENT_FEATURE_VERSION = "v2"
_SUPPORTED_FEATURE_VERSIONS = (LEGACY_FEATURE_VERSION, CURRENT_FEATURE_VERSION)

#: R185 细刻度 STFT 参数（块长 ≤64 样本@1 MHz，短于 pulse 周期）与缺省采样率。
_FINE_NFFT = 64
_FINE_HOP = 16
_DEFAULT_FS_HZ = 1_000_000.0


def _normalize_feature_version(feature_version: object) -> str:
    """规范化 feature_version：None / 'v1' → 'v1'，'v2' → 'v2'，其余合法性拒收 → ValueError。"""
    if feature_version is None:
        return LEGACY_FEATURE_VERSION
    if isinstance(feature_version, bool) or not isinstance(feature_version, str):
        raise ValueError(
            f"feature_version 须为 'v1' | 'v2' | None，收到 {feature_version!r}"
        )
    if feature_version not in _SUPPORTED_FEATURE_VERSIONS:
        raise ValueError(
            f"不支持的 feature_version={feature_version!r}"
            f"（仅支持 {' / '.join(_SUPPORTED_FEATURE_VERSIONS)}）"
        )
    return feature_version


def _positive_finite_real(value: object, name: str) -> float:
    """校验有限正实数（拒绝 bool/非实数/NaN/inf/≤0）。"""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise ValueError(f"{name} 须为有限正实数，收到 {value!r}")
    try:
        fval = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} 须为有限正实数，收到 {value!r}") from exc
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"{name} 须为有限正实数（> 0），收到 {value!r}")
    return fval


def _fine_avg_one_sided_psd(x: np.ndarray, nfft: int, hop: int) -> np.ndarray:
    """分块计算细刻度 Hann STFT 单边线性平均功率谱（块长 ≤64，O(1) 内存，不触帧规模上限）。"""
    n = int(x.size)
    n_frames = 1 + (n - nfft) // hop
    win = _hann(nfft)
    n_bins = nfft // 2 + 1
    acc = np.zeros(n_bins, dtype=np.float64)
    chunk = 16384
    for start_f in range(0, n_frames, chunk):
        end_f = min(start_f + chunk, n_frames)
        starts = np.arange(start_f, end_f, dtype=np.int64) * hop
        idx = starts[:, None] + np.arange(nfft, dtype=np.int64)[None, :]
        spec = np.fft.fft(x[idx] * win[None, :], n=nfft, axis=1)[:, :n_bins]
        acc += np.sum(spec.real ** 2 + spec.imag ** 2, axis=0)
    return acc / float(n_frames)


def _fine_scale_tail(
    iq: np.ndarray,
    fs_hz: float,
    analysis_bw_hz: float | None,
) -> np.ndarray:
    """R185 细刻度（块长 ≤64 样本）两类特征：−10 dB 占用带宽（kHz 与占比）+ 帧间谱相关。

    输出三元 float64 向量：[log1p(occupied_khz), occupied_ratio * 10, spec_corr * 10]，
    尺度控制在 ~[-10, 10] 量级，避免在欧氏距离中压过 z-score 单位化后的谱段。
    短合成信号（<80 样本）自动向下适配 fine_nfft/fine_hop（极短 <9 样本退化单帧 0.0），
    保证不因帧数不足崩溃，且保持确定性与有限性。
    """
    fs = _positive_finite_real(fs_hz, "fs_hz")
    bw_hz = fs / 2.0 if analysis_bw_hz is None else _positive_finite_real(
        analysis_bw_hz, "analysis_bw_hz"
    )
    x = _coerce_iq(iq)
    n_samples = int(x.size)

    if n_samples >= _FINE_NFFT + _FINE_HOP:
        nfft_fine, hop_fine = _FINE_NFFT, _FINE_HOP
    elif n_samples >= 9:
        nfft_fine = min(_FINE_NFFT, max(8, n_samples // 2))
        hop_fine = min(max(1, nfft_fine // 4), n_samples - nfft_fine)
    else:
        nfft_fine = None
        hop_fine = 0

    if nfft_fine is not None:
        psd_fine = _fine_avg_one_sided_psd(x, nfft_fine, hop_fine)
        spec_corr = frame_spectral_correlation(x, nfft=nfft_fine, hop=hop_fine)
    else:
        psd_fine = np.abs(np.fft.fft(x, n=8)[:5]) ** 2.0
        spec_corr = 0.0

    bw_res = occupied_bandwidth_feature(
        psd_fine, bw_hz, fs, is_db=False, one_sided=True
    )
    return np.array(
        [
            math.log1p(float(bw_res["occupied_khz"])),
            float(bw_res["occupied_ratio"]) * _TRACK_SCALE,
            float(spec_corr) * _TRACK_SCALE,
        ],
        dtype=np.float64,
    )


def build_joint_feature(
    profile: np.ndarray,
    spec: np.ndarray,
    *,
    iq: np.ndarray | None = None,
    fs_hz: float = _DEFAULT_FS_HZ,
    analysis_bw_hz: float | None = None,
    feature_version: str | None = None,
) -> np.ndarray:
    """dB 时间平均谱向量 + scope 谱矩阵（+ v2 可选细刻度 IQ 特征）→ 联合特征向量（一维 float）。

    - profile：scope 口径 dB 时间平均谱一维向量（调用方算好——训练侧
      _scoped_profile/部署侧 _predict_one 既有门控骨架产物）；
    - spec：与 profile 同 scope 的 dB 谱矩阵（行=频率 bin、列=帧）——内部调
      shared build_track_scalars 出轨迹标量（不重复实现）；
    - feature_version：``None`` 或 ``'v1'`` 返回既有 ``nbins + 2`` 维（nfft=256 时
      131 维）；``'v2'`` 须提供 ``iq``，追加 3 维细刻度时频特征（nfft=256 时 134 维）；
      未知版本 → ValueError；
    - 拼接次序（单一真值）：
      · v1：[z-score 谱段 … | sweep_range×10 | reversals/max(frames−1,1)×10]（谱长+2）；
      · v2：v1 之后追加 [log1p(occupied_khz) | occupied_ratio×10 | spec_corr×10]（谱长+5）；
    - 错误：非数值/NaN/inf/一维谱向量空/谱矩阵形状非法/未知 feature_version/v2 缺 iq →
      ValueError。
    """
    version = _normalize_feature_version(feature_version)
    prof_arr = np.asarray(profile)
    if prof_arr.ndim != 1:  # B79 批间门 F6：二维 profile 静默摊平收紧为拒
        raise ValueError(
            f"profile 须为一维谱向量，实际 ndim={prof_arr.ndim}"
        )
    prof = prof_arr.astype(np.float64)
    if prof.size == 0:
        raise ValueError("profile 谱向量不能为空")
    if not bool(np.isfinite(prof).all()):
        raise ValueError("profile 含非有限值（NaN/inf 拒收）")
    # B82 批内（R142 特征第三轮·Ruling）：谱段 z-score 单位化——b 级 1/10 诊断
    # 实证 dB 欧氏对绝对电平敏感（sim 模板谱底噪 -150dB 深谷 vs 真机链路
    # -74dB/动态 14dB，谱段距离 328-825 被电平差主导而形状差被淹没）；单位化
    # 后欧氏=纯形状距离（电平/动态不变量），模板与待测同构变换。std=0（全平
    # 谱）保持零向量（形状无信息不虚构）。
    std = float(prof.std())
    prof = (prof - float(prof.mean())) / std if std > 0.0 else prof * 0.0
    track = build_track_scalars(spec)  # spec 形状校验（非二维/空拒）在此透传
    spec_arr = np.asarray(spec)
    if prof.size != spec_arr.shape[0]:  # B79 批间门 F6：谱段与 spec bins 一致性
        raise ValueError(
            f"profile 谱长 {prof.size} 与 spec 行数（频率 bin）{spec_arr.shape[0]} 不一致"
        )
    frames = max(int(spec_arr.shape[1]) - 1, 1)
    reversals_norm = float(track["reversals"]) / frames
    # 尾段由整数 argmax 索引差与 int 计数构成、构造上恒有限（B79 F6：原防御
    # 为不可达死码，撤除；有限性防线在 profile 段与 build_track_scalars 域）。
    tail = np.array(
        [float(track["sweep_range"]) * _TRACK_SCALE, reversals_norm * _TRACK_SCALE],
        dtype=np.float64,
    )
    if version == LEGACY_FEATURE_VERSION:
        return np.concatenate([prof, tail])
    if iq is None:
        raise ValueError("feature_version='v2' 须提供发射段 iq（不能为 None）")
    fine_tail = _fine_scale_tail(iq, fs_hz, analysis_bw_hz)
    return np.concatenate([prof, tail, fine_tail])
