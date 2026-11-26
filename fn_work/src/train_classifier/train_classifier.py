"""七分类训练入口（远程派发/显式本地降级/不足拒训）——重写规约与签名意图详见 fn_docs/responsibility.md（B14 顶层/R30；调用方 run_demo/CLI）。

落地口径：

- 取数：query dict 原样透传 index_dataset('query')；空 matched → TrainError
  「样本不足」附 matched 数；query 未知字段引发的 QueryError 包装为 TrainError
  （含原文），query 本身非 dict → ValueError（形状错先拒）；
- 谱特征：逐条目解析 SigMF cf32 数据（path 为目录→最早 .sigmf-meta 配对
  data；*.sigmf-meta→同名 data；其余按数据文件直读）→ make_spectrogram，
  nfft 透传 hyperparams['nfft']（缺省 256，域错上抛 ValueError）；**门控感知
  scope（C1 修复）**：条目 IQ 显著通断（duty_on<0.9）且段长 ≥nfft 的 on 段中
  最长单段 ≥3×nfft → 长段拼接 IQ 重算 make_spectrogram 的时间平均谱为该条目
  特征（与部署 predict_style 模板路 scope 判定逐条同型——训练/评测/部署特征
  口径统一，阶梯驻留录音不再训练=全段谱、部署=on 段谱错位）；连续/不达判据
  → 全段谱（现状不变）。跳段归因分列两类（走查 I4 修复）：「style 缺失」
  （条目无有效样式标签——标签不可考，与数据面无关）与「IQ 段长不足窗长或
  数据不可读」（含脏 IQ）；全跳与有效数不足同走 TrainError，消息如实分列计数，
  不把 style 缺失误报成段长/数据问题；
- 校验：有效谱样本 < min_samples（缺省 20）→ TrainError 附数与阈值；
  唯一标签 < 2 类 → TrainError（七分类至少要两类可分）；
- remote：组装 task_package（code_root 缺省本包目录、entrypoint 缺省
  'seven_cls.train'、data_paths 为有效样本数据文件）派发
  dispatch_remote_training（dry_run 透传，dispatched 透传返回）；
  RemoteError → TrainError 包装含原文与「可显式 where='local' 降级」提示；
- local：dummy 训练器（kind='cnn_dummy'）——每类聚合时间平均谱的均值谱，
  产 {'kind','labels','class_mean_spectra','train_meta'}，供 predict_style
  规则判据后续消费（本批只产模型文件）；
- 落盘：hyperparams['out_path'] 显式给出则尊重（目录自动建）；缺省按 query
  backend 键推域经 shared resolve_domain_model 取域模型文件（sim→
  style_classifier_sim.json、b210/无 backend 键/未知→style_classifier.json；
  resolve_models_dir 仓库根锚 cwd 无关——B84·域三十五 R152 替换旧 cwd 相对
  缺省），写失败 → TrainError（IO）；显式 out_path 恰为另一域正典模型文件 →
  ValueError 跨域覆写拒绝（不写文件，窄校验——无关路径放行）。
"""
from __future__ import annotations

import json
import math
import os
from numbers import Real

import numpy as np

from .dispatch_remote_training import RemoteError, dispatch_remote_training
from src.index_dataset.index_dataset import QueryError, index_dataset
from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.shared.build_joint_feature import (
    CURRENT_FEATURE_VERSION,
    build_joint_feature,
)
from src.shared.resolve_domain_model import resolve_domain_model
# C1 修复：库内跨模块引用 predict_style 私有叶（_signal_features）与段内判据
# 常量——门控感知 scope 与部署模板路（_predict_one 模板路 scope 判定）同型骨架，
# 特征与判据同源不复制魔数。〔R184·域四十二：取段改读 _signal_features 透出的
# 三态段表 gate_segments，不再直调 _extract_gate_segments。〕
from src.predict_style.predict_style import (
    _ON_SEGMENT_KFFT,
    _signal_features,
)

__all__ = ["TrainError", "train_classifier"]

#: STFT 窗长缺省（与 make_spectrogram 一致）；hyperparams['nfft'] 可覆盖。
_DEFAULT_NFFT = 256

#: 有效谱样本下限缺省；hyperparams['min_samples'] 可覆盖。
_DEFAULT_MIN_SAMPLES = 20

#: 远程训练包缺省入口（模块.函数形状；hyperparams['entrypoint'] 可覆盖）。
_DEFAULT_ENTRYPOINT = "seven_cls.train"

#: 合法执行地。
_WHERE = ("remote", "local")

#: nfft 域干跑预检用空段（长度 0 < 任何合法 nfft → 只走参数校验分支）。
_EMPTY_IQ = np.zeros(0, dtype=np.complex128)

#: cf32_le：float32 实部/虚部交错小端。
_CF32 = np.dtype("<c8")

#: 缺省采样率（Hz，SigMF 元数据缺省或非 SigMF 直读数据文件时兜底）。
_DEFAULT_FS_HZ = 1_000_000.0


def _read_sample_rate(entry_path: object, data_path: str | None = None) -> float:
    """从条目路径或 .sigmf-data 旁路 .sigmf-meta 提取采样率（Hz），缺失/非法回退 1 MHz。"""
    meta_path: str | None = None
    if isinstance(entry_path, str) and entry_path.endswith(".sigmf-meta") and os.path.isfile(entry_path):
        meta_path = entry_path
    elif isinstance(data_path, str) and data_path.endswith(".sigmf-data"):
        cand = data_path[: -len(".sigmf-data")] + ".sigmf-meta"
        if os.path.isfile(cand):
            meta_path = cand
    if meta_path is None:
        return _DEFAULT_FS_HZ
    try:
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, ValueError):
        return _DEFAULT_FS_HZ
    glob = meta.get("global") if isinstance(meta, dict) else None
    if not isinstance(glob, dict):
        return _DEFAULT_FS_HZ
    sr = glob.get("core:sample_rate") if "core:sample_rate" in glob else glob.get("sample_rate")
    if isinstance(sr, (bool, np.bool_)) or not isinstance(sr, Real):
        return _DEFAULT_FS_HZ
    fval = float(sr)
    return fval if math.isfinite(fval) and fval > 0.0 else _DEFAULT_FS_HZ


class TrainError(Exception):
    """训练入口失败：样本不足/类别单类/远程不可达/模型 IO（附原因与关键数）。

    ``reason`` 为机读分支（zero_matched/insufficient_samples/insufficient_classes/
    query_invalid/...）——消费方按 reason 分类，不按消息子串猜（R115 门禁 I-1）。
    """

    def __init__(self, message: str, reason: "str | None" = None):
        super().__init__(message)
        self.reason = reason


def _resolve_data_file(path: object) -> str | None:
    """条目 path → 单个 cf32 数据文件路径。

    口径与 predict_style 的数据集消费一致：目录 → 其中最早 .sigmf-meta 的同名
    .sigmf-data（无 meta 则最早 .sigmf-data）；*.sigmf-meta → 同名 data；
    其余按数据文件直读。path 非 str/解析不到现存文件 → None（调用方计跳段）。
    """
    if not isinstance(path, str) or not path:
        return None
    if os.path.isdir(path):
        names = sorted(os.listdir(path))
        for name in names:
            if name.endswith(".sigmf-meta"):
                data = os.path.join(path, name[: -len(".sigmf-meta")] + ".sigmf-data")
                if os.path.isfile(data):
                    return data
        for name in names:
            if name.endswith(".sigmf-data") and os.path.isfile(os.path.join(path, name)):
                return os.path.join(path, name)
        return None
    if path.endswith(".sigmf-meta"):
        data = path[: -len(".sigmf-meta")] + ".sigmf-data"
        return data if os.path.isfile(data) else None
    return path if os.path.isfile(path) else None


def _read_cf32(path: str) -> np.ndarray | None:
    """cf32 数据文件 → complex 一维数组；读失败/空文件 → None（计跳段不抛）。"""
    try:
        iq = np.fromfile(path, dtype=_CF32)
    except OSError:
        return None
    return iq if iq.size else None


def _hyper_int(hp: dict, key: str, default: int) -> int:
    """hyperparams 整型超参提取：缺省用 default；不可转 int → ValueError（形状错）。"""
    raw = hp.get(key, default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"hyperparams[{key!r}] 必须为可转 int 的数值，得到 {raw!r}") from None


def _skip_reasons_note(skipped: int, skipped_no_style: int) -> str:
    """跳段归因分列注记（走查 I4 修复）：跳段 > 0 时返回「（跳段归因: …）」，
    style 缺失与段长/数据两类各附计数；无跳段返回空串。

    归因口径：条目无有效 style（含非 dict 条目——标签不可考）计 style 缺失；
    其余（数据文件不可解析/不可读/脏 IQ/段长不足窗长）计段长/数据侧。
    """
    if skipped <= 0:
        return ""
    parts: list[str] = []
    if skipped_no_style:
        parts.append(f"style 缺失 {skipped_no_style} 条")
    data_side = skipped - skipped_no_style
    if data_side:
        parts.append(f"IQ 段长不足窗长或数据不可读 {data_side} 条")
    return f"（跳段归因: {'；'.join(parts)}）"


def _scoped_profile(
    iq: np.ndarray,
    spec: np.ndarray,
    nfft: int,
    *,
    fs_hz: float = _DEFAULT_FS_HZ,
    analysis_bw_hz: float | None = None,
    feature_version: str = CURRENT_FEATURE_VERSION,
) -> np.ndarray:
    """门控感知 scope 的条目联合特征（R142·域三十三 + R185·域四十二：v2 为谱+轨迹+细刻度
    3 维，长度 nfft//2+1+5；v1 为 nfft//2+1+2）——训练/评测（view_cv 经 import 同源）/
    部署三处同构。

    与部署 predict_style 模板路（_predict_one 的 scope 判定）同型骨架——特征
    计算复用其私有叶 _signal_features，段内判据常量 _ON_SEGMENT_KFFT 同源
    import（不复制魔数）：

    - 全段 _signal_features → gate_state（R184 三态）非 "gated"（contiguous：
      块功率无显著通断双峰——连续录音/合成信号；fallback_full：最长开段不足
      3×nfft）→ 全段谱 spec.mean(axis=1) 与全段 iq；
    - gate_state == "gated" → 取 _signal_features 透出的 gate_segments 中段长
      ≥nfft 的 on 段（段间直连）；**最长单段** ≥ _ON_SEGMENT_KFFT×nfft
      才拼接长段重算 make_spectrogram 取时间平均谱与发射段 iq_on 进
      build_joint_feature；最长单段不足 → 全段谱与全段 iq 兜底（部署同）。
    """
    feats = _signal_features(iq, spec)
    if feats["gate_state"] != "gated":  # contiguous／fallback_full：整段即发射段
        return build_joint_feature(
            spec.mean(axis=1),
            spec,
            iq=iq,
            fs_hz=fs_hz,
            analysis_bw_hz=analysis_bw_hz,
            feature_version=feature_version,
        )
    segments = [
        (start, end)
        for start, end in feats["gate_segments"]  # R184：三态段表（改前现提样本级掩码）
        if end - start >= nfft
    ]
    longest = max((end - start for start, end in segments), default=0)
    if longest < _ON_SEGMENT_KFFT * nfft:
        return build_joint_feature(
            spec.mean(axis=1),
            spec,
            iq=iq,
            fs_hz=fs_hz,
            analysis_bw_hz=analysis_bw_hz,
            feature_version=feature_version,
        )
    iq_on = iq[np.r_[tuple(slice(start, end) for start, end in segments)]]
    spec_on = make_spectrogram(iq_on, nfft=nfft)
    if int(spec_on["frames"]) <= 0:  # 理论不达（≥3×nfft ⟹ ≥5 帧）兜底同部署
        return build_joint_feature(
            spec.mean(axis=1),
            spec,
            iq=iq,
            fs_hz=fs_hz,
            analysis_bw_hz=analysis_bw_hz,
            feature_version=feature_version,
        )
    spec_on_arr = np.asarray(spec_on["spec"], dtype=np.float64)
    return build_joint_feature(
        spec_on_arr.mean(axis=1),
        spec_on_arr,
        iq=iq_on,
        fs_hz=fs_hz,
        analysis_bw_hz=analysis_bw_hz,
        feature_version=feature_version,
    )


def train_classifier(
    query: dict,
    hyperparams: dict | None = None,
    where: str = "remote",
    dry_run: bool = False,
) -> dict:
    """七分类训练入口（远程派发/显式本地降级/不足拒训）。

    Args:
        query: 数据集检索条件（原样透传 index_dataset('query')，支持
            style/freq_range/date_range/backend/failed/batch_key）。
        hyperparams: 训练超参与落点选项——nfft（缺省 256）、min_samples（缺省
            20）、out_path（缺省按 query backend 键推域：sim→全局 style_classifier_
            sim.json、b210/无 backend 键→全局 style_classifier.json——B84 R152
            域推导，resolve_models_dir 仓库根锚）、models_dir（可选模型目录锚
            str|os.PathLike——测试隔离用，缺省 None 走全局锚）、index_path/
            runs_root（索引落点，缺省用 index_dataset 缺省）、code_root/
            entrypoint（远程包）；其余键原样进远程包 hyperparams。
        where: 'remote'（默认，派发 remote-compute）| 'local'（显式本地降级）。
        dry_run: 透传 dispatch_remote_training——不真派发，返回 dispatched=False。

    Returns:
        {'model_path': str|None（remote 不落本地模型）、'labels': 出现过的类别
        列表、'n_samples': 有效谱样本数、'where': 'remote'|'local'、'train_meta':
        {'n_samples','nfft','per_class','domain'（B84 R152：query backend 推域
        'sim'|'b210'，undetermined 记生效缺省 'b210'；local 另附整体模型同款）,
        'feature_version'（R185：当前特征版本 'v2'）, 'dispatch'（remote）}、'skipped': 跳段数、'dispatched': bool（remote 派发
        结果透传；local 恒 False）}。

    Raises:
        ValueError: query/hyperparams 形状错（非 dict）、nfft/min_samples 不可转
            int、where 非法、显式 out_path 恰为另一域正典模型文件（跨域覆写
            拒绝——窄校验，无关路径放行）（nfft 域错由 make_spectrogram 上抛
            同语义）。
        TrainError: 查询零匹配/有效样本不足（附数与阈值）/类别单类/远程不可达
            （含 where='local' 降级提示）/模型落盘 IO 失败/query 条件非法
            （QueryError 包装，含原文）。
    """
    if not isinstance(query, dict):
        raise ValueError(f"query 必须为 dict（检索条件），得到 {type(query).__name__}")
    if hyperparams is None:
        hyperparams = {}
    if not isinstance(hyperparams, dict):
        raise ValueError(
            f"hyperparams 必须为 dict | None（训练超参），得到 {type(hyperparams).__name__}"
        )
    if not isinstance(where, str) or where not in _WHERE:
        raise ValueError(f"where 必须为 {' 或 '.join(_WHERE)}，得到 {where!r}")

    hp = dict(hyperparams)
    nfft = _hyper_int(hp, "nfft", _DEFAULT_NFFT)
    min_samples = _hyper_int(hp, "min_samples", _DEFAULT_MIN_SAMPLES)
    # nfft 域干跑预检（空段只走参数校验分支）：域错在取数前以 ValueError 拒。
    make_spectrogram(_EMPTY_IQ, nfft=nfft)

    # ⓪ 域隔离三件（B84·域三十五 R152）：query backend 键推域经 shared
    # resolve_domain_model 单一真值（SimBackend/sim→sim、B210Backend/b210→
    # b210、无 backend 键/未知→undetermined 生效缺省真机域 b210）——①缺省
    # out_path=域模型文件（resolve_models_dir 仓库根锚，替换旧 cwd 相对缺省）；
    # ③显式 out_path 窄校验：恰为另一域正典模型文件→ValueError（不写文件），
    # 无关路径放行；②train_meta.domain 由 effective_domain 进（见 ③/⑤）。
    models_dir = hp.get("models_dir")
    if models_dir is not None and not isinstance(models_dir, (str, os.PathLike)):
        raise ValueError(
            f"hyperparams['models_dir'] 必须为 str | os.PathLike | None"
            f"（模型目录锚——测试隔离用），得到 {models_dir!r}"
        )
    backend = query.get("backend")
    domain, domain_model_path = resolve_domain_model(backend, models_dir=models_dir)
    # undetermined 记生效缺省域 'b210'（与实际落点域一致，如实注记不虚标）。
    effective_domain = "b210" if domain == "undetermined" else domain
    explicit_out = hp.get("out_path")
    if isinstance(explicit_out, str) and explicit_out:
        resolve_domain_model(
            backend, models_dir=models_dir, target_path=explicit_out
        )

    # ① 取数：query 原样透传；QueryError（未知字段等）包装 TrainError 含原文。
    index_kwargs = {
        key: hp[key] for key in ("index_path", "runs_root") if key in hp
    }
    try:
        found = index_dataset("query", query=query, **index_kwargs)
    except QueryError as exc:
        raise TrainError(f"数据集检索失败（query 条件非法）: {exc}", reason="query_invalid") from exc
    entries = found.get("entries", [])
    matched = int(found.get("matched", len(entries)))
    if matched == 0:
        raise TrainError(f"样本不足拒训：查询匹配 0 条（query={query!r}）", reason="zero_matched")

    # ② 谱特征：逐条目 make_spectrogram；跳段计数分列归因（style 缺失 vs
    # 段长不足/数据不可读/脏 IQ——走查 I4：style 缺失不得误报为段长问题）。
    samples: list[tuple[str, np.ndarray]] = []  # (style, 时间平均谱向量)
    data_paths: list[str] = []
    skipped = 0
    skipped_no_style = 0
    for entry in entries:
        if not isinstance(entry, dict):
            skipped += 1  # 非 dict 条目连 style 都不可考 → 归 style 缺失
            skipped_no_style += 1
            continue
        style = entry.get("style")
        if not isinstance(style, str) or not style:
            skipped += 1
            skipped_no_style += 1
            continue
        data = _resolve_data_file(entry.get("path"))
        if data is None:
            skipped += 1
            continue
        iq = _read_cf32(data)
        if iq is None:
            skipped += 1
            continue
        try:
            spec_res = make_spectrogram(iq, nfft=nfft)
        except ValueError:  # 脏 IQ（NaN/inf）等条目级数据问题：计跳段不短路
            skipped += 1
            continue
        if spec_res["skipped"]:
            skipped += 1
            continue
        spec = np.asarray(spec_res["spec"], dtype=np.float64)
        fs_hz = _read_sample_rate(entry.get("path"), data)
        # C1 修复 + R185：门控感知 scope + 细刻度特征（CURRENT_FEATURE_VERSION='v2'）
        samples.append((style, _scoped_profile(iq, spec, nfft, fs_hz=fs_hz)))
        data_paths.append(data)

    # ③ 样本量与类别覆盖校验（不足拒训，附数与阈值；跳段归因分列计数）。
    if len(samples) < min_samples:
        raise TrainError(
            f"样本不足拒训：有效谱样本 {len(samples)} < min_samples={min_samples}"
            f"（matched {matched} 条，跳段 {skipped} 条）"
            f"{_skip_reasons_note(skipped, skipped_no_style)}",
            reason="insufficient_samples",
        )
    labels: list[str] = []
    for style, _prof in samples:
        if style not in labels:
            labels.append(style)
    if len(labels) < 2:
        raise TrainError(
            f"类别覆盖不足拒训：有效样本仅覆盖 {len(labels)} 类 {labels!r}"
            f"（七分类训练至少需 2 类可分；matched {matched} 条，跳段 {skipped} 条）"
            f"{_skip_reasons_note(skipped, skipped_no_style)}",
            reason="insufficient_classes",
        )
    per_class = {label: sum(1 for style, _ in samples if style == label) for label in labels}
    # ②train_meta 增 domain 键（R152：query backend 推域；undetermined 记生效
    # 缺省真机域 'b210'——与缺省落点同域）。
    train_meta = {
        "n_samples": len(samples),
        "nfft": nfft,
        "per_class": per_class,
        "domain": effective_domain,
        "feature_version": CURRENT_FEATURE_VERSION,
    }

    # ④ remote：组装 task_package 派发；RemoteError → TrainError（附降级提示）。
    if where == "remote":
        package_hp = dict(hp)
        package_hp["nfft"] = nfft
        package_hp["min_samples"] = min_samples
        task_package = {
            "code_root": hp.get("code_root", os.path.dirname(os.path.abspath(__file__))),
            "data_paths": list(data_paths),
            "hyperparams": package_hp,
            "entrypoint": hp.get("entrypoint", _DEFAULT_ENTRYPOINT),
        }
        if "runner" in hp:
            task_package["runner"] = hp["runner"]
        try:
            dispatch = dispatch_remote_training(task_package, dry_run=dry_run)
        except RemoteError as exc:
            raise TrainError(
                f"远程训练派发失败: {exc}——可显式 where='local' 降级本地训练"
            ) from exc
        return {
            "model_path": None,  # 模型产物在远端，本批不落本地模型文件
            "labels": labels,
            "n_samples": len(samples),
            "where": "remote",
            "train_meta": {**train_meta, "dispatch": dispatch},
            "skipped": skipped,
            "dispatched": bool(dispatch.get("dispatched", False)),
        }

    # ⑤ local：dummy 训练器——每类均值谱（时间平均谱再按类平均）。
    # B27 对抗中1 转 B28 随批整改②：local 分支消费 dry_run——演练口径不落
    # 模型文件（此前仅 remote 分支消费，网页 local+dry_run 复选框失联），返回
    # 标注 dry_run（model_path=None，演练不产模型）。
    if dry_run:
        return {
            "model_path": None,  # 演练口径：不落模型文件
            "labels": labels,
            "n_samples": len(samples),
            "where": "local",
            "dry_run": True,
            "train_meta": {
                **train_meta,
                "dry_run_note": (
                    "local+dry_run 演练：样本校验/谱特征全流程走通，"
                    "模型不落盘（dry_run 消费——B28 整改）"
                ),
            },
            "skipped": skipped,
            "dispatched": False,
        }
    buckets: dict[str, list[np.ndarray]] = {label: [] for label in labels}
    for style, prof in samples:
        buckets[style].append(prof)
    class_mean_spectra = {
        label: [float(v) for v in np.mean(np.stack(vecs), axis=0)]
        for label, vecs in buckets.items()
    }
    model = {
        "kind": "cnn_dummy",
        "labels": labels,
        "class_mean_spectra": class_mean_spectra,
        "train_meta": dict(train_meta),
    }

    # ⑥ 模型落盘（目录自动建；写失败 → TrainError IO）。缺省=域模型文件
    # （①：backend 推域经 resolve_domain_model——resolve_models_dir 锚定
    # cwd 无关；显式 out_path 已在 ⓪ 过跨域窄校验，优先不变）。
    if "out_path" in hp:
        out_path = hp["out_path"]
    else:
        out_path = str(domain_model_path)
    if not isinstance(out_path, str) or not out_path:
        raise ValueError(f"hyperparams['out_path'] 必须为非空 str，得到 {out_path!r}")
    try:
        parent = os.path.dirname(os.path.abspath(out_path))
        os.makedirs(parent, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(model, fh, ensure_ascii=False, indent=2, allow_nan=False)
    except (OSError, ValueError, TypeError) as exc:
        raise TrainError(
            f"模型落盘失败: {out_path}: {type(exc).__name__}: {exc}"
        ) from exc

    return {
        "model_path": out_path,
        "labels": labels,
        "n_samples": len(samples),
        "where": "local",
        "train_meta": dict(train_meta),
        "skipped": skipped,
        "dispatched": False,
    }
