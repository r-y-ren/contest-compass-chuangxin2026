"""门控回退统计：六类 fallback_full 条数与在库模型对训练集的 in-sample 命中数（R186）——重写规约与签名意图详见 fn_docs/responsibility.md。

兼作 R184 验收②（存量回放 fallback_full 计数）的读数来源。口径：
- 索引：录音池索引 JSON（{'version': 1, 'entries': [条目, …]}，格式同 dataset/
  index_b82_train.json）只读直读。不走 index_dataset('list')——那条路文件缺失
  静默返回空表、索引损坏会自愈重建并落盘，与"只读、无副作用"相悖。
- 域：只统计真机域条目——条目 backend 经 shared resolve_domain_model 推域（两形
  归一：B210Backend／b210），sim 域条目剔除：在库真机模型是域模型（R151/R152
  域分离），sim 录音不拿它评、不读其数据。条目 path 按平台口径原样解析（相对
  路径相对 cwd）。
- 逐条：取数与特征只读复用平台训练侧函数——与在库模型的训练同一条链
  （train_classifier）：_resolve_data_file → _read_cf32 → make_spectrogram →
  _scoped_profile（联合特征）；门控诊断量另取 predict_style._signal_features。
  nfft 取训练缺省值。逐条取特征的循环抽在 _collect_entry_features——cv_realdevice
  共用（一次运行里每条录音只取一次特征）。
- in-sample：特征经 shared spectral_template_match（部署模板路同一实现）比对在库
  模型的 class_mean_spectra，预测标签与条目 style 相同计 1 命中（不含
  predict_style 的 no_signal 拒识分支——与 2026-11-24 探针同口径）。
- fallback_full 的取法见 _fallback_full。

只读：不写任何文件（不落盘；缺省模型路径按 resolve_models_dir 的同一锚定规则算出、
但不建目录——目录不在位即 FileNotFoundError）。索引不可读／损坏、模型不可读是调用级错误 → 原样上抛；条目级失败
（录音不可解析／不可读、缺 style、段长不足窗长、帧规模超限、脏 IQ 等）跳过该条
不短路，如实记进返回值的 skipped（n_skipped 计数）——不静默少计。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from src.make_spectrogram.make_spectrogram import make_spectrogram
from src.predict_style.predict_style import (
    _GATED_CONTINUOUS_MIN,
    _ON_SEGMENT_KFFT,
    _extract_gate_segments,
    _signal_features,
)
from src.shared.resolve_domain_model import resolve_domain_model
import src.shared.resolve_models_dir as _shared_models_dir
from src.shared.spectral_template_match import spectral_template_match
from src.train_classifier.train_classifier import (
    _DEFAULT_NFFT,
    _read_cf32,
    _resolve_data_file,
    _scoped_profile,
)

__all__ = ["gate_fallback_counts"]

#: 六类 fallback_full 计数键（R186"六类"；池里没有的类记 0）。
_SIX_CLASSES = ("sweep", "tone", "chirp", "bandlimited_noise", "partial_band", "pulse")


def _is_real_device(entry: dict) -> bool:
    """条目是否真机域：backend 经 shared resolve_domain_model 推域，非 sim 即算
    （undetermined 的生效缺省域是真机——与 train_classifier 训练侧同口径）。
    models_dir 注入空串：注入目录不建不写，本函数只取域名不取路径。"""
    domain, _model_path = resolve_domain_model(entry.get("backend"), models_dir="")
    return domain != "sim"


def _load_entries(index_path: str) -> list[dict]:
    """索引 JSON 只读直读 → 条目列表（缺失 → FileNotFoundError；非法 JSON 原样
    上抛；结构非 {'entries': [dict, …]} → ValueError）。"""
    with open(index_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list) or any(
        not isinstance(entry, dict) for entry in entries
    ):
        raise ValueError(
            f"索引结构错（须为 {{'version': 1, 'entries': [dict, …]}}）: {index_path}"
        )
    return entries


def _load_templates(model_path: str) -> tuple[dict, list | None]:
    """在库模型 JSON 只读直读 → (class_mean_spectra, labels 锚)；缺失 →
    FileNotFoundError，非法 JSON 原样上抛；缺合规模板／labels → ValueError。"""
    with open(model_path, "r", encoding="utf-8") as fh:
        model = json.load(fh)
    if not isinstance(model, dict):
        raise ValueError(f"在库模型根须为 JSON 对象: {model_path}")
    templates = model.get("class_mean_spectra")
    if not isinstance(templates, dict) or not templates:
        raise ValueError(f"在库模型缺合规 class_mean_spectra 模板: {model_path}")
    labels = model.get("labels")
    if labels is not None and (
        not isinstance(labels, (list, tuple))
        or not all(isinstance(label, str) and label for label in labels)
    ):
        raise ValueError(f"在库模型 labels 须为非空 str 序列: {model_path}")
    return templates, list(labels) if labels is not None else None


def _fallback_full(feats: dict, nfft: int) -> bool:
    """单条录音的门控是否"回退到全段"（fallback_full）。

    平台尚未透出三态状态名（R184 的 gated／contiguous／fallback_full 落 B107）——
    按 2026-11-24 探针的判法取：读 predict_style._signal_features 返回的 ``duty_on``
    与 ``gate``（样本级门控掩码）两键——duty_on ≥ _GATED_CONTINUOUS_MIN（无显著
    通断，全段即发射段）不算回退；否则经 _extract_gate_segments(feats["gate"]) 取
    段长 ≥nfft 的 on 段，最长单段 < _ON_SEGMENT_KFFT×nfft（段不可谱分析、特征退回
    全段时均谱——train_classifier._scoped_profile 与部署模板路的同一判据）即回退。
    探针记作 on_scope_switched 的反（限门控内）：改前真机域 bln 4/4、pulse 4/4、
    partial_band 8/14 即此口径。
    """
    if feats["duty_on"] >= _GATED_CONTINUOUS_MIN:
        return False
    segments = [
        (start, end)
        for start, end in _extract_gate_segments(feats["gate"])
        if end - start >= nfft
    ]
    longest = max((end - start for start, end in segments), default=0)
    return longest < _ON_SEGMENT_KFFT * nfft


def _entry_style(entry: dict) -> str:
    """条目真值类别：索引条目的 style（缺 → ValueError，消息即跳过原因）。"""
    style = entry.get("style")
    if not isinstance(style, str) or not style:
        raise ValueError("缺 style（真值类别不可考）")
    return style


def _entry_feature(entry: dict, style_of=_entry_style) -> tuple[str, np.ndarray, bool]:
    """单条录音 → (真值类别, 联合特征, 是否 fallback_full)；取数与特征全走平台
    训练侧函数。真值类别经 style_of(entry) 取（缺省＝条目的 style；调用方可换
    真值来源）。条目级失败以 ValueError／FileNotFoundError 抛出，消息即简短原因
    （本函数自拟；平台函数的 ValueError——脏 IQ／帧规模超限——消息原样透出），
    由调用方计跳段。"""
    style = style_of(entry)
    data = _resolve_data_file(entry.get("path"))
    if data is None:
        raise FileNotFoundError("数据文件不可解析（path 非法／不存在）")
    iq = _read_cf32(data)
    if iq is None:
        raise FileNotFoundError("数据文件不可读或为空")
    spec_res = make_spectrogram(iq, nfft=_DEFAULT_NFFT)
    if int(spec_res["skipped"]) or int(spec_res["frames"]) == 0:
        raise ValueError(
            f"段长不足一个窗长（samples={int(iq.size)} < nfft={_DEFAULT_NFFT}）"
        )
    spec = np.asarray(spec_res["spec"], dtype=np.float64)
    feature = _scoped_profile(iq, spec, _DEFAULT_NFFT)
    return style, feature, _fallback_full(_signal_features(iq, spec), _DEFAULT_NFFT)


def _collect_entry_features(entries: list[dict], style_of=_entry_style) -> dict:
    """逐条取特征的循环（gate_fallback_counts 与 cv_realdevice 共用）→ 特征池。

    只走真机域条目，按索引序每条只取一次特征（真机录音一条约十秒——一次运行里
    复用同一批特征，不为另一份读数再取一遍）。条目级失败（style_of 抛的 ValueError
    ／FileNotFoundError，或取数与特征途中的 OSError／ValueError）跳过该条不短路，
    如实记进 skipped。条目先交调用方校验（entries 已由调用方读过索引），调用方
    可先把索引／模型这类调用级错误挡在取特征之前。

    输出:
        {'n_recordings': 真机域条目数（含被跳过的）,
         'rows': [{'entry': 条目, 'style': 真值类别, 'feature': 联合特征
                   (np.ndarray), 'fallback_full': bool}, …]（索引序，只含取到的）,
         'skipped': [{'path': 条目 path, 'reason': 简短原因}, …]（索引序）}
    """
    rows: list[dict] = []
    skipped: list[dict] = []
    n_recordings = 0
    for entry in entries:
        if not _is_real_device(entry):
            continue
        n_recordings += 1
        try:
            style, feature, fallback = _entry_feature(entry, style_of)
        except (OSError, ValueError) as exc:  # 条目级失败：跳段不短路，原因如实入清单
            skipped.append({"path": entry.get("path"), "reason": str(exc)})
            continue
        rows.append(
            {"entry": entry, "style": style, "feature": feature, "fallback_full": fallback}
        )
    return {"n_recordings": n_recordings, "rows": rows, "skipped": skipped}


def _models_dir_path(repo_root=None) -> Path:
    """模型目录路径——照 shared resolve_models_dir 的同一锚定规则算出，但不建目录。

    与它逐行同源（读它的 _DEFAULT_REPO_ROOT 与 _MODELS_RELPATH：缺省锚＝该文件位置
    上溯到仓库根，cwd 无关；显式给 repo_root 则以其为锚），只少"目录不存在就建"
    那一步——解析路径不该有副作用，缺位由调用方（_default_model_path）如实报错。
    cv_realdevice 从这里导入同一个函数（两处缺省模型路径同一算法）。
    """
    root = (
        Path(repo_root)
        if repo_root is not None
        else _shared_models_dir._DEFAULT_REPO_ROOT
    )
    return Path(root, *_shared_models_dir._MODELS_RELPATH)


def _default_model_path() -> str:
    """平台缺省真机域模型文件（shared resolve_domain_model("b210")，仓库根锚的
    fn_work/models）。

    模型目录须已在位：路径只算不建（_models_dir_path），缺位 → FileNotFoundError
    （消息点名路径）——不建 fn_work/models（与 cv_realdevice 同口径）。"""
    models_dir = _models_dir_path()
    if not models_dir.is_dir():
        raise FileNotFoundError(f"模型目录不在位：{models_dir}（本函数只读，不创建目录）")
    return str(resolve_domain_model("b210", models_dir=str(models_dir))[1])


def gate_fallback_counts(index_path: str, model_path: str | None = None) -> dict:
    """门控回退统计：六类 fallback_full 条数＋在库模型对训练集的 in-sample 命中数。

    输入:
        index_path: 录音池索引 JSON 路径（只统计其中的真机域条目）；
        model_path: 在库模型 JSON 路径；缺省＝平台缺省真机域模型文件
            （shared resolve_domain_model("b210")——路径按 resolve_models_dir 的同一锚定
            规则算、不建目录；目录不在位 → FileNotFoundError）。
    输出:
        {'fallback_full_by_class': {六类: int}（键恒齐、没有的类记 0）,
         'in_sample_hits': int（预测标签与真值相同的条数）,
         'n_recordings': int（索引里的真机域条目数，含被跳过的）,
         'n_skipped': int（条目级失败被跳过的条数）,
         'skipped': [{'path': 条目 path, 'reason': 简短原因}, …]（按索引序）}
        ——条目级失败（录音不可解析／不可读、缺 style、段长不足窗长、帧规模
        超限、脏 IQ 等）跳过该条不短路；全部条目都被跳过时不抛（各计数为 0 或
        空清单），由调用方决定怎么报。
    错误:
        FileNotFoundError —— 索引／模型文件缺失；ValueError —— 索引结构错或非法
            JSON、模型缺合规模板（调用级错误，原样上抛）。
    """
    entries = _load_entries(index_path)
    if model_path is None:
        # 平台缺省真机域模型文件：路径只算不建（与 cv_realdevice 同一函数、同一口径）
        model_path = _default_model_path()
    templates, labels = _load_templates(model_path)
    pool = _collect_entry_features(entries)

    fallback_by_class = {label: 0 for label in _SIX_CLASSES}
    in_sample_hits = 0
    for row in pool["rows"]:
        if row["fallback_full"] and row["style"] in fallback_by_class:
            fallback_by_class[row["style"]] += 1
        label, _confidence = spectral_template_match(row["feature"], templates, labels)
        in_sample_hits += int(label == row["style"])
    return {
        "fallback_full_by_class": fallback_by_class,
        "in_sample_hits": in_sample_hits,
        "n_recordings": pool["n_recordings"],
        "n_skipped": len(pool["skipped"]),
        "skipped": pool["skipped"],
    }
