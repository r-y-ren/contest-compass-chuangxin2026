"""发射段存在性判据纯函数——重写规约与签名意图详见 fn_docs/responsibility.md 域三十三功能块。

〔新增·演进轮⑨ 2026-11-06（R141）；**判据构成二次改写（B81 批间门对抗 C-1）**：
R144 新采 30 条真实链路数据实证 env_cv 维度不可分（30/30 条 env_cv 0.625–0.969
全落拒识区而发射段确凿存在；纯底噪 0.601 vs 新数据最低 0.625 仅差 0.024——
env_cv 主驱动=发射幅度比而非占比，B71 存量标定外推失效）。改用**块级能量动态**
（与 R144 采集质量门同源维度）：

| 数据域 | 块级动态（max−median，65536 样本/块） | 全段平均功率 |
|---|---|---|
| 纯底噪（B71 sweep 存量在案） | **3.0dB** | 4.3e-08 |
| B81 新采 30 条（六类全量实测） | **7.0–14.6dB** | 4.8e-08–2.2e-07 |
| B71 tone/chirp 存量（在案） | 23.5 / 40.5dB | — |

判据=块级动态 < _NO_SIGNAL_BLOCK_DYN_MAX（5dB）**AND** 平均功率 < 
_NO_SIGNAL_MEAN_PWR_MAX（1e-6）→ 拒识——底噪侧与最低新样本两侧各 ≥2dB 余量；
恒包络连续强信号（动态≈0 但能量信号级）不拒；连续平稳弱信号与底噪物理
不可分→如实拒识（限界沿 R141 原口径）。
〕
"""
from __future__ import annotations

import numpy as np

#: 块级能量动态上限（dB，65536 样本/块 max−median）：低于此=无发射窗结构
#: （纯底噪实测 3.0 vs B81 新采最低 7.0——取 5 分界，两侧 ≥2dB 余量；与 R144
#: 采集质量门 +6dB 判据同源维度但独立取值——识别门须低于采集门）。
_NO_SIGNAL_BLOCK_DYN_MAX = 5.0

#: 全段平均功率上限（|iq|² 均值）：平稳包络且能量低于此=底噪级（沿 R141
#: 首版能量闸——防恒包络连续强信号误拒）。
_NO_SIGNAL_MEAN_PWR_MAX = 1e-6

#: 块级能量切分粒度（样本数）——与采集链块边界同源（read_sigmf_timeline
#: 缺省 block_size=65536）。
_BLOCK = 65536


def _block_dyn_db(iq: np.ndarray) -> float:
    """块级能量动态（dB）：65536 样本/块的块均值功率 max−median。

    不足一块（短录音）→ 单块动态恒 0（判据退化为能量闸承载：短纯底噪拒/
    短信号按能量）；非有限块功率（NaN/inf 脏 IQ）上游 ④谱图已先拒，本层
    不重复防御。
    """
    n_blocks = int(iq.size) // _BLOCK
    if n_blocks < 1:
        return 0.0
    head = np.asarray(iq[: n_blocks * _BLOCK], dtype=np.complex128).reshape(
        n_blocks, _BLOCK
    )
    pows = 10.0 * np.log10(np.mean(np.abs(head) ** 2, axis=1) + 1e-30)
    return float(pows.max() - np.median(pows))


def _emission_absent(iq: np.ndarray, feats: dict) -> bool:
    """IQ 全段 + _signal_features 产物 → 录音是否不存在可识别发射段（True=拒识）。

    - iq：全段 complex 一维（块级动态数据源——feats 13 键无块级信息，判据
      需要块能量序列故签名收 iq）；
    - feats：13 键特征 dict（消费 pwr_sum——除以 iq.size 得平均功率；缺键
      KeyError 自然抛，层内契约防御不承诺，先例沿 _rule_decision）；
    - 判据（B81 批间门 C-1 改写）：块级动态 <5dB **AND** 平均功率 <1e-6 →
      True；B81 新采 30 条（动态 7.0–14.6dB）全部不拒、纯底噪（3.0dB+
      4.3e-08）拒——标定表见模块 docstring。
    """
    if int(iq.size) <= 0:
        raise ValueError(f"iq 须非空，收到 size={int(iq.size)}")
    mean_pwr = float(feats["pwr_sum"]) / int(iq.size)
    return bool(
        _block_dyn_db(iq) < _NO_SIGNAL_BLOCK_DYN_MAX
        and mean_pwr < _NO_SIGNAL_MEAN_PWR_MAX
    )
