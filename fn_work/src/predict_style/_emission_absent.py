"""发射段存在性判据纯函数——重写规约与签名意图详见 fn_docs/responsibility.md 域三十三功能块。

〔新增·演进轮⑨ 2026-11-06（R141）：无发射段录音如实拒识，不冒充七类。〕

判据实测标定（B71 三条 22.9M 样本全段特征，2026-11-06 在案）：

| 条目 | env_cv | 全段平均功率 | 块级能量动态* |
|---|---|---|---|
| sweep runs/20261029-182148（0/350 块发射=纯底噪） | **0.601** | 4.32e-08 | 3.0dB |
| tone runs/20261029-182305（4/350 块） | 1.473 | 1.08e-07 | 23.5dB |
| chirp runs/20261029-182408（164/350 块） | 6.887 | 4.66e-05 | 40.5dB |

\* 第三列口径=65536 样本/块、块均值功率 dB 的 max−中位（grill 轮分块能量实测，
高于中位+6dB 判据同源数）——与对抗复算的 350 块含尾块口径（3.4/24.1/41.6）
差在块划分与尾块，两口径各自成立；主判据两列（env_cv/平均功率）经对抗
np.fromfile 直读独立复算分毫不差（B78 对抗审查 claim⑤/2026-11-06 在案）。

纯底噪 env_cv≈0.6（复高斯包络 Rayleigh 理论 cv≈0.523 的物理指纹）；最低占比
发射（1.1%）也把 env_cv 抬到 1.47。**主闸 env_cv**（包络平稳度）+**副闸平均
功率**（防强带限噪声误拒——连续强噪声包络同为 Rayleigh（cv≈0.52）但能量
信号级，副闸放行不拒）。

Ruling（判据构成偏离责任块原文"门控维度或能量维度"，2026-11-06）：原文两维
度被标定双双推翻——真机环境谱（含 WiFi 突发）时均谱起伏 13.8dB 与 chirp
时均平台 13.2dB 同值不可分（spec_span 无判别力）；门控 duty_on 被环境尖峰
劫持（三条全 ≤0.015、门控判据以自身峰为参照恒被尖峰抬高阈值）——门控维度
在真机环境谱上不可用。env_cv+平均功率为实测物理指纹。代价=无（判据更物理、
阈值分界宽：0.60 vs 1.47 之间取 1.0）；落点=batches 变更记录+tracker Ruling
行+本 docstring。
"""
from __future__ import annotations

#: 主闸：包络变异系数上限——低于此值视为"无通断/混合结构的平稳包络"
#: （纯底噪实测 0.601、最低占比发射 1.473，取 1.0 分界，两侧 ≥40% 余量）。
_NO_SIGNAL_ENV_CV_MAX = 1.0

#: 副闸：全段平均功率上限（|iq|² 均值）——平稳包络且能量低于此=底噪级
#: （真机底噪实测 4.32e-08、sim 底噪 ~2e-08，取 1e-6 留 20 倍+余量；
#: 强连续带限噪声信号级 ≫1e-6 不误拒）。
_NO_SIGNAL_MEAN_PWR_MAX = 1e-6


def _emission_absent(feats: dict, n_samples: int) -> bool:
    """_signal_features 产物 + 样本数 → 录音是否不存在可识别发射段（True=拒识）。

    - feats：13 键特征 dict（_signal_features 契约——缺键 KeyError 自然抛，
      层内契约输入防御不承诺，先例沿 _rule_decision）；
    - n_samples：全段样本数（pwr_sum 长度归一——pwr_sum 是包络平方**和**，
      随样本数增长，跨录音长度可比须均值；n_samples<=0 → ValueError）；
    - 判据：包络平稳（env_cv < 1.0）**且**平均功率底噪级（< 1e-6）→ True
      （既无通断混合结构、又无信号能量=纯环境底噪——B71 sweep 条 0/350 块
      实测锚）；发射段存在（无论占比多低，env_cv 先抬离平稳区）或强平稳
      信号（bandlimited_noise）→ False 不拒。
    """
    if n_samples <= 0:
        raise ValueError(f"n_samples 须为正，收到: {n_samples!r}")
    mean_pwr = float(feats["pwr_sum"]) / n_samples
    return bool(
        float(feats["env_cv"]) < _NO_SIGNAL_ENV_CV_MAX
        and mean_pwr < _NO_SIGNAL_MEAN_PWR_MAX
    )
