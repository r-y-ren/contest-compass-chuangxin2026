"""识别置信度校准入口（temperature scaling）——重写规约详见 fn_docs/responsibility.md 域三十七功能块。

〔新增·演进轮⑫ 2026-11-15（R164）：独立校准集（与训练/考卷 run_id+sha
双层零交，B86 抽签纪律沿）上最小化 NLL 求温度 T；T+校准元数据写模型文件
calibration 节（不入 weights 哈希——train_meta 旁路先例沿）；读数原文
落档。演进轮④"校准留远期"在册行的兑现。〕

B92 实施口径（2026-11-16）：

- 校准集抽签：给定索引按域过滤（backend→domain 经 shared resolve_domain_model
  同一真值）后**确定性洗牌**（固定种子——抽签纪律沿 B86：可复现、无环境
  偶然性），依序取用至 cal_size 条可用（数据文件可解析+谱特征可算+真标签
  在模板候选域）；与训练索引/考卷清单 **run_id+sha256 双层零交**（B92 补审
  C1 修复：sha 层堵"同字节异 run_id"入校准集——B87 对抗实证历史语料 47 组
  字节重复、真实池实抽 11/12 与训练字节级相同的泄漏形态；排除锚缺失
  fail-closed 拒——空排除集须显式写空清单，不静默放行）。
- logits 口径：逐条与部署模板路（spectral_template_match）同构——特征=
  训练/评测/部署三处同源的门控感知联合向量（train_classifier._scoped_profile
  复用），logits=−欧氏距离/√维度（RMS 归一，与部署 softmax 输入逐位同）。
- NLL 求温度：T>0 上最小化 −(1/N)Σlog softmax(logits/T)[true]（对 1/T 凸
  ——log-sum-exp 仿射组合；scipy minimize_scalar 有界搜索）；平坦 NLL
  （合成均匀 logits 等退化形态，任意 T 同优）如实返回 T=1 退化锚。
- ECE 简表：top-1 置信度 10 等分桶 Σ|桶内准确率−桶内平均置信度|×桶占比，
  校准前（T=1）/后（T=T*）两读数。
- 模型写回：模型 JSON 根级增/更新 calibration 节（与 weights/train_meta 平级
  ——predict_style._load_model 既有口径兼容丢弃未知顶层键，不破坏加载；
  _model_version 哈希只取 weights——calibration 不入指纹，train_meta 旁路
  先例沿）；原子性不承诺（读改写单步落盘，写失败 TrainError 如实拒）。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import time

import numpy as np
from scipy.optimize import minimize_scalar

from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.predict_style.predict_style import _normalize_labels
from src.shared.build_joint_feature import (
    CURRENT_FEATURE_VERSION,
    LEGACY_FEATURE_VERSION,
)
from src.shared.resolve_domain_model import resolve_domain_model
from src.train_classifier.train_classifier import (
    TrainError,
    _read_cf32,
    _read_sample_rate,
    _resolve_data_file,
    _scoped_profile,
)

__all__ = ["calibrate_confidence"]

#: 缺省校准集规模（R164：12 条）。
_DEFAULT_CAL_SIZE = 12

#: 校准集可用样本下限（不足即 TrainError 如实拒——门槛沿 min_samples 先例）。
_MIN_CAL_SAMPLES = 6

#: 抽签种子（B86 抽签纪律沿：确定性洗牌，跨运行可复现）。
_DRAW_SEED = 20261116

#: T 搜索边界（有界 minimize_scalar；logits 按 √维度 RMS 归一后量级 O(1)，
#: 两侧各三个量级余量）。
_T_MIN, _T_MAX = 1e-3, 1e3

#: NLL 平坦判定阈（改进量低于此值视为退化——返回 T=1 锚）。
_FLAT_NLL_EPS = 1e-12

#: ECE 等分桶数（可靠性简表标准 10 桶）。
_ECE_BINS = 10

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
_FN_WORK_ROOT = os.path.abspath(os.path.join(_MODULE_DIR, "..", ".."))
_REPO_ROOT = os.path.abspath(os.path.join(_FN_WORK_ROOT, ".."))

#: 域→训练索引/考卷清单缺省锚（run_id 零交排除集——sim 域训练索引=B88 终态
#: 22 条清单、考卷=实施-B88 novel 12 条；b210 域训练索引=B82 77 条、考卷=
#: 实施-B81 held-out 清单。request 显式 train_index_path/exam_manifest_path
#: 键可覆盖（测试隔离用），缺省沿仓库正典锚点）。
_DOMAIN_EXCLUSIONS = {
    "sim": {
        "train_index_path": os.path.join(
            _FN_WORK_ROOT, "dataset", "index_sim_train.json"
        ),
        "exam_manifest_path": os.path.join(
            _REPO_ROOT, "fn_docs", "实施-B88-novel-heldout清单-20261111.json"
        ),
        # B94 门处置③（对抗 F3）：观察考卷清单=第三排除锚——修前缺省重跑校准
        # 会把观察考卷条目抽入校准集（对抗实证：T 漂移 0.038→0.236 且 cal∩obs
        # 非空）；三方零交不再依赖调用方 curated index 的自觉。
        "obs_manifest_path": os.path.join(
            _REPO_ROOT, "fn_docs", "实施-B94-观察考卷清单-20261117.json"
        ),
    },
    "b210": {
        "train_index_path": os.path.join(
            _FN_WORK_ROOT, "dataset", "index_b82_train.json"
        ),
        "exam_manifest_path": os.path.join(
            _REPO_ROOT, "fn_docs", "实施-B81-heldout清单-20261106.json"
        ),
        "obs_manifest_path": None,
    },
}


def _load_model_json(model_path: str) -> dict:
    """模型 JSON 读回：缺/不可读/根非对象→TrainError（模型缺族如实拒）。"""
    try:
        with open(model_path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError) as exc:
        raise TrainError(
            f"模型文件不可读: {model_path}: {type(exc).__name__}: {exc}",
            reason="model_unreadable",
        ) from exc
    if not isinstance(raw, dict):
        raise TrainError(
            f"模型文件根须为 JSON 对象: {model_path}", reason="model_unreadable"
        )
    return raw


def _model_templates(raw: dict) -> "tuple[dict, list[str], int] | None":
    """模型模板解析：{label: 向量} dict（顶层 class_mean_spectra 或 weights 内
    ——train_classifier local 产物两形态）+ labels 域 + nfft（train_meta.nfft
    缺省 256，与训练缺省一致）。无合规模板→None（调用方 TrainError）。"""
    templates = raw.get("class_mean_spectra")
    if not isinstance(templates, dict) or not templates:
        weights = raw.get("weights")
        if isinstance(weights, dict):
            templates = weights.get("class_mean_spectra")
    if not isinstance(templates, dict) or not templates:
        return None
    labels = _normalize_labels(raw.get("labels"))
    nfft = raw.get("train_meta", {}).get("nfft") if isinstance(
        raw.get("train_meta"), dict
    ) else None
    if isinstance(nfft, bool) or not isinstance(nfft, int) or nfft <= 0:
        nfft = 256
    return templates, labels, nfft


def _load_index_entries(index_path: str) -> list:
    """语料索引读回：缺/不可读/根非对象/缺 entries→TrainError（如实拒）。"""
    try:
        with open(index_path, "r", encoding="utf-8") as fh:
            index = json.load(fh)
    except (OSError, ValueError) as exc:
        raise TrainError(
            f"语料索引不可读: {index_path}: {type(exc).__name__}: {exc}",
            reason="index_unreadable",
        ) from exc
    if not isinstance(index, dict) or not isinstance(index.get("entries"), list):
        raise TrainError(
            f"语料索引根须为含 'entries' 列表的 JSON 对象: {index_path}",
            reason="index_unreadable",
        )
    return index["entries"]


def _read_json_or_none(path: str, reason: str) -> "dict | None":
    """排除集文件读回：缺位/不可读/根非对象→TrainError（B92 补审 C1 半项：
    缺锚 fail-closed——修前缺位静默返回 None 使排除集为空，零交防线恰好
    在锚点缺失的部署上失效；需要空排除集的隔离场景显式写空清单
    {"entries": []} / {"held_out": [], "train": []}）。"""
    if not os.path.isfile(path):
        raise TrainError(
            f"{reason}排除集锚点缺失（无法保证校准集零交，fail-closed 如实拒）: "
            f"{path}",
            reason="exclusion_anchor_missing",
        )
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise TrainError(
            f"{reason}排除集清单不可读（无法保证校准集零交，如实拒）: "
            f"{path}: {type(exc).__name__}: {exc}",
            reason="exclusion_unreadable",
        ) from exc
    if not isinstance(data, dict):
        raise TrainError(
            f"{reason}排除集清单根须为 JSON 对象: {path}",
            reason="exclusion_unreadable",
        )
    return data


def _file_sha256(data_file: str) -> str:
    """数据文件内容指纹（sha256 十六进制——B86/B88 泄漏锁同口径）。"""
    digest = hashlib.sha256()
    with open(data_file, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _excluded_fingerprints(
    domain: str, request: dict, entries: list
) -> "tuple[set, set]":
    """训练索引+考卷清单的**双层**排除指纹（B92 补审 C1：run_id+sha）。

    - run_id 层：训练索引 entries 与考卷清单 held_out/train 对的 run_id（原口径）；
    - sha 层（新增）：训练索引条目经 path 解析数据文件 sha256；考卷 run_id 经
      校准索引 entries 的 run_id→path 映射解析（不在索引内的考卷条目无路径可
      解，run_id 层仍排除——如实降级不虚报）。sha 层堵住"同字节异 run_id"
      入校准集（B87 对抗实证历史语料 47 组字节重复——真实池 11/12 字节级
      与训练同的泄漏即此形态）。
    """
    defaults = _DOMAIN_EXCLUSIONS[domain]
    train_path = request.get("train_index_path") or defaults["train_index_path"]
    exam_path = request.get("exam_manifest_path") or defaults["exam_manifest_path"]
    obs_path = request.get("obs_manifest_path") or defaults.get("obs_manifest_path")
    excluded_ids: set = set()
    excluded_shas: set = set()
    train_index = _read_json_or_none(train_path, "训练索引")
    for entry in train_index.get("entries", []) or []:
        if not (isinstance(entry, dict) and isinstance(entry.get("run_id"), str)):
            continue
        excluded_ids.add(entry["run_id"])
        data = _resolve_data_file(entry.get("path"))
        if data is not None:
            excluded_shas.add(_file_sha256(data))
    manifest_run_ids: list[str] = []
    for manifest_path, reason in ((exam_path, "考卷清单"), (obs_path, "观察考卷清单")):
        if manifest_path is None:
            continue
        manifest = _read_json_or_none(manifest_path, reason)
        for key in ("held_out", "train"):
            pairs = manifest.get(key)
            if isinstance(pairs, list):
                for pair in pairs:
                    if (
                        isinstance(pair, (list, tuple))
                        and len(pair) == 2
                        and isinstance(pair[1], str)
                    ):
                        manifest_run_ids.append(pair[1])
    excluded_ids.update(manifest_run_ids)
    # 考卷 run_id → 校准索引内查路径（不在索引内=无路径可解，run_id 层已排除）
    by_run_id = {
        entry.get("run_id"): entry
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("run_id"), str)
    }
    for run_id in manifest_run_ids:
        entry = by_run_id.get(run_id)
        if entry is None:
            continue
        data = _resolve_data_file(entry.get("path"))
        if data is not None:
            excluded_shas.add(_file_sha256(data))
    return excluded_ids, excluded_shas


def _entry_matches_domain(entry: object, domain: str) -> bool:
    """索引条目域匹配：backend→domain 经 shared resolve_domain_model 单一真值
    （SimBackend/sim→sim、B210Backend/b210→b210、缺/未知→undetermined 不匹配）。"""
    if not isinstance(entry, dict):
        return False
    resolved, _model_path = resolve_domain_model(entry.get("backend"))
    return resolved == domain


def _template_candidates(templates: dict, labels: list[str]) -> "list[str] | None":
    """候选类域（与部署 spectral_template_match 同序）：sorted(set(labels))∩
    模板键；空交集→None（模板域与 labels 锚无交——不可校准）。"""
    candidates = [lab for lab in sorted(set(labels)) if lab in templates]
    return candidates or None


def _entry_logits(
    entry: dict,
    templates: dict,
    candidates: list[str],
    nfft: int,
    *,
    feature_version: str = LEGACY_FEATURE_VERSION,
) -> "tuple[np.ndarray, int] | None":
    """单条目→(logits 向量, 真类索引)；数据/谱/标签不可用→None（计跳不短路）。

    logits 口径与部署模板路逐位同构：距离=欧氏、logits=−distance/√维度
    （RMS 归一——spectral_template_match 同式）；特征=门控感知联合向量
    （train_classifier._scoped_profile——训练/评测/部署三处同源，按模型
    feature_version 选 131/134 维）。
    """
    style = entry.get("style")
    if not isinstance(style, str) or style not in candidates:
        return None
    data = _resolve_data_file(entry.get("path"))
    if data is None:
        return None
    iq = _read_cf32(data)
    if iq is None:
        return None
    try:
        spec_res = make_spectrogram(iq, nfft=nfft)
    except ValueError:
        return None
    if spec_res["skipped"] or int(spec_res["frames"]) <= 0:
        return None
    fs_hz = _read_sample_rate(entry.get("path"), data)
    profile = np.asarray(
        _scoped_profile(
            iq,
            np.asarray(spec_res["spec"], dtype=np.float64),
            nfft,
            fs_hz=fs_hz,
            feature_version=feature_version,
        ),
        dtype=np.float64,
    )
    means = []
    for lab in candidates:
        template = np.asarray(templates[lab], dtype=np.float64)
        if template.size != profile.size:
            return None  # 模板维度与特征不一致（旧模型纯谱模板等）——不可校准
        means.append(template)
    distances = np.linalg.norm(np.stack(means) - profile, axis=1)
    logits = -distances / math.sqrt(float(profile.size))
    return logits, candidates.index(style)


def _nll(z: np.ndarray, y: np.ndarray, temperature: float) -> float:
    """温度 T 下的平均 NLL：−mean log softmax(z/T)[true]（数值稳定 logsumexp）。"""
    scaled = z / temperature
    peak = scaled.max(axis=1)
    log_sum = peak + np.log(np.exp(scaled - peak[:, None]).sum(axis=1))
    true_log = scaled[np.arange(scaled.shape[0]), y]
    return float(np.mean(log_sum - true_log))


def _softmax_best(z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """逐行 softmax 的 top-1 (置信度, 类索引)（与部署同式的稳定展开）。"""
    peak = z.max(axis=1)
    exp = np.exp(z - peak[:, None])
    probs = exp / exp.sum(axis=1)[:, None]
    best = probs.max(axis=1)
    return best, probs.argmax(axis=1)


def _ece(confidences: np.ndarray, correct: np.ndarray, n_bins: int = _ECE_BINS) -> float:
    """期望校准误差：置信度等分桶 Σ|桶准确率−桶平均置信度|×桶占比（空桶跳过）。"""
    total = int(confidences.size)
    if total == 0:
        return 0.0
    edges = np.minimum((confidences * n_bins).astype(int), n_bins - 1)
    error = 0.0
    for bin_index in range(n_bins):
        mask = edges == bin_index
        count = int(mask.sum())
        if count == 0:
            continue
        accuracy = float(correct[mask].mean())
        avg_conf = float(confidences[mask].mean())
        error += abs(accuracy - avg_conf) * count / total
    return error


def _fit_temperature(z: np.ndarray, y: np.ndarray) -> float:
    """NLL 最优温度（凸优化——对 1/T 凸；有界 minimize_scalar）。

    平坦退化（合成均匀 logits 等——任意 T 同优）：如实返回 T=1 退化锚
    （改进量 < _FLAT_NLL_EPS 时锚定，不虚报搜索器随机停靠点）。
    """
    nll_at_one = _nll(z, y, 1.0)

    def objective(temperature: float) -> float:
        return _nll(z, y, float(temperature))

    result = minimize_scalar(
        objective, bounds=(_T_MIN, _T_MAX), method="bounded",
        options={"xatol": 1e-8},
    )
    best_t = float(result.x)
    if nll_at_one - float(result.fun) < _FLAT_NLL_EPS:
        return 1.0  # 平坦 NLL：T=1 退化锚（任意 T 同优——不虚报）
    if not (math.isfinite(best_t) and _T_MIN <= best_t <= _T_MAX):
        return 1.0  # 搜索失败防御：退化锚如实
    return best_t


def calibrate_confidence(request: dict) -> dict:
    """置信度校准（NLL 最优温度 T）。

    输入: request（model_path/index_path/domain/cal_size 缺省等）
        - model_path: 模型 JSON 文件路径（须含合规 class_mean_spectra 模板，
          顶层或 weights 内两形态；校准节写回该文件）；
        - index_path: 语料索引 JSON 路径（entries 列表——校准集抽签池）；
        - domain: 'sim' | 'b210'（索引条目按 backend→domain 过滤+排除集锚点）；
        - cal_size: 校准集目标规模（缺省 12；可用不足时以实际可用数继续，
          <6 条 TrainError 拒）；
        - train_index_path/exam_manifest_path: 可选排除集覆盖（缺省域正典锚，
          测试隔离用）。
    输出: {'T': float, 'ece_before': float, 'ece_after': float,
        'cal_ids': list, 'model_path': str}（T 与元数据已写模型 calibration 节）
    错误: 校准集不足/模型缺/索引缺/排除集不可读→TrainError 如实拒；
        request 形状错→ValueError（发射前形状错先拒先例沿）。
    """
    if not isinstance(request, dict):
        raise ValueError(
            f"request 必须为 dict（model_path/index_path/domain/cal_size），"
            f"得到 {type(request).__name__}"
        )
    model_path = request.get("model_path")
    index_path = request.get("index_path")
    domain = request.get("domain")
    cal_size = request.get("cal_size", _DEFAULT_CAL_SIZE)
    if not isinstance(model_path, str) or not model_path:
        raise ValueError(f"request['model_path'] 必须为非空 str，得到 {model_path!r}")
    if not isinstance(index_path, str) or not index_path:
        raise ValueError(f"request['index_path'] 必须为非空 str，得到 {index_path!r}")
    if domain not in ("sim", "b210"):
        raise ValueError(
            f"request['domain'] 须为 'sim' | 'b210'，得到 {domain!r}"
        )
    if isinstance(cal_size, bool) or not isinstance(cal_size, int) or cal_size <= 0:
        raise ValueError(
            f"request['cal_size'] 须为正 int，得到 {cal_size!r}"
        )

    # ① 模型与索引加载（缺→TrainError 如实拒）。
    raw_model = _load_model_json(model_path)
    parsed = _model_templates(raw_model)
    if parsed is None:
        raise TrainError(
            f"模型无合规 class_mean_spectra 模板（校准需模板路 logits）: {model_path}",
            reason="model_form",
        )
    templates, labels, nfft = parsed
    train_meta = raw_model.get("train_meta")
    raw_fv = train_meta.get("feature_version") if isinstance(train_meta, dict) else None
    if raw_fv is None:
        feature_version = LEGACY_FEATURE_VERSION
    elif raw_fv in (LEGACY_FEATURE_VERSION, CURRENT_FEATURE_VERSION):
        feature_version = raw_fv
    else:
        raise TrainError(
            f"模型特征版本不受支持（feature_version={raw_fv!r}）: {model_path}",
            reason="model_form",
        )
    candidates = _template_candidates(templates, labels)
    if candidates is None:
        raise TrainError(
            f"模型 labels 锚域与模板键无交集，无可校准类: {model_path}",
            reason="model_form",
        )
    entries = _load_index_entries(index_path)

    # ② 独立校准集抽签：域过滤+训练/考卷**双层零交**过滤（run_id+sha——B92
    # 补审 C1：sha 层堵同字节异 run_id）→确定性洗牌→依序取用至 cal_size 条
    # 可用（数据/谱/标签不可用计跳不短路）。
    excluded_ids, excluded_shas = _excluded_fingerprints(domain, request, entries)
    pool: "list[tuple[dict, str | None]]" = []
    for entry in entries:
        if not (
            _entry_matches_domain(entry, domain)
            and isinstance(entry.get("run_id"), str)
            and entry["run_id"] not in excluded_ids
        ):
            continue
        data = _resolve_data_file(entry.get("path"))
        sha = _file_sha256(data) if data is not None else None
        if sha is not None and sha in excluded_shas:
            continue  # 内容层泄漏：同字节异 run_id（B87 实证 47 组重复形态）
        pool.append((entry, sha))
    random.Random(_DRAW_SEED).shuffle(pool)
    logits_rows: list[np.ndarray] = []
    true_indices: list[int] = []
    cal_ids: list[str] = []
    cal_shas: list[str] = []
    for entry, sha in pool:
        if len(cal_ids) >= cal_size:
            break
        outcome = _entry_logits(
            entry, templates, candidates, nfft, feature_version=feature_version
        )
        if outcome is None:
            continue
        logits, true_index = outcome
        logits_rows.append(logits)
        true_indices.append(true_index)
        cal_ids.append(entry["run_id"])
        if sha is not None:
            cal_shas.append(sha)
    if len(cal_ids) < _MIN_CAL_SAMPLES:
        raise TrainError(
            f"校准集不足拒：可用校准样本 {len(cal_ids)} < {_MIN_CAL_SAMPLES}"
            f"（域 {domain} 池 {len(pool)} 条已双层零交过滤，目标 cal_size={cal_size}）"
            f"（matched {len(entries)} 条索引）",
            reason="insufficient_cal_samples",
        )
    overlap = set(cal_ids) & excluded_ids
    if overlap:  # 构造上不可达（过滤即排除）——防御断言防泄漏
        raise TrainError(
            f"校准集与训练/考卷 run_id 交集非空（零交断言失败）: {sorted(overlap)}",
            reason="cal_leak",
        )
    sha_overlap = set(cal_shas) & excluded_shas
    if sha_overlap:  # 构造上不可达（sha 层过滤即排除）——双层防御断言
        raise TrainError(
            f"校准集与训练/考卷数据文件 sha256 交集非空（内容层零交断言失败）: "
            f"{sorted(sha_overlap)}",
            reason="cal_leak",
        )

    # ③ NLL 最优温度 + 前后 ECE 简表。
    z = np.stack(logits_rows)
    y = np.asarray(true_indices, dtype=int)
    temperature = _fit_temperature(z, y)
    conf_before, pred_before = _softmax_best(z)
    conf_after, _pred_after = _softmax_best(z / temperature)
    correct = pred_before == y
    ece_before = _ece(conf_before, correct)
    ece_after = _ece(conf_after, correct)

    # ④ 校准节写回模型文件（与 weights/train_meta 平级；_load_model 兼容
    # 丢弃未知顶层键——不破坏既有加载；写失败 TrainError）。
    calibration = {
        "T": float(temperature),
        "domain": domain,
        "cal_ids": list(cal_ids),
        "cal_size_requested": cal_size,
        "n_cal": len(cal_ids),
        "ece_before": float(ece_before),
        "ece_after": float(ece_after),
        "method": "temperature_scaling_nll",
        "nfft": nfft,
        "draw_seed": _DRAW_SEED,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    raw_model["calibration"] = calibration
    try:
        with open(model_path, "w", encoding="utf-8") as fh:
            json.dump(raw_model, fh, ensure_ascii=False, indent=2, allow_nan=False)
    except (OSError, ValueError, TypeError) as exc:
        raise TrainError(
            f"模型校准节写回失败: {model_path}: {type(exc).__name__}: {exc}",
            reason="model_write_failed",
        ) from exc

    return {
        "T": float(temperature),
        "ece_before": float(ece_before),
        "ece_after": float(ece_after),
        "cal_ids": list(cal_ids),
        "model_path": model_path,
    }
