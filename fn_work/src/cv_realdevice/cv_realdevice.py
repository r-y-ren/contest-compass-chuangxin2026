"""真机域离线交叉验证脚本编排：取特征、录音级与配置级留一、模板法与逻辑回归对照臂同口径汇总，写 JSON 快照（R186、R187）——重写规约与签名意图详见 fn_docs/responsibility.md。

R186、R187（演进轮⑭ 2026-11-25，B106 波 B）：把 2026-11-24 的 /tmp 探针（易失）固化
为仓内脚本。平台函数一律只读复用（import，不复制实现）；R187 的逻辑回归臂只出数字、
不接平台识别链（平台侧识别链代码零 diff、不新增依赖）。

口径：
- 索引：录音池索引 JSON 只读直读；只统计真机域条目（域过滤、条目 path 解析同
  gate_fallback_counts）。真值：缺省取条目 style；给了真值清单（{run_id: style}）
  就覆盖同名条目，清单里查不到的条目跳过（不猜）。
- 取特征：走 gate_fallback_counts 抽出的共用循环 _collect_entry_features——与在库
  模型的训练同一条链，一次运行里每条录音只取一次；in-sample 命中与六类
  fallback_full 计数在同一批特征上汇总（口径同 gate_fallback_counts）。
- 分组键：录音级＝条目 run_id（缺则用 path）；配置级＝scenario 波形旋钮签名
  （_config_key：pulse 只看 pulse_width_s 与 repeat_hz）。
- 留一：leave_one_out_evaluate 按两套分组键各调一次（两臂共用同一折划分）；区间调
  bootstrap_interval（录音级逐条重采样、配置级按配置整组重采样）。
- 逐条预测：leave_one_out_evaluate 只出汇总读数，而自助区间要逐条 (真值, 预测)——
  按它的同一口径把保留折重放一遍取逐条预测（_replay_predictions；与探针 run_cv 的
  "逐样本重放"同法），重放的混淆矩阵须与它的读数逐元素一致（_check_replay 把关，
  对不上即上抛——不出两套对不上的数）。
- 快照：数值保留 4 位小数（混淆矩阵计数为 int）；除 meta.generated_at 外同输入两次
  运行逐字节相同；产物只写 out_path（父目录不存在就建），不写、也不建
  fn_work/models——模型目录只按 resolve_models_dir 的同一锚定规则算路径，缺位即
  FileNotFoundError（不建出目录再报错）。
- 重采样：resamples ≥ _MIN_RESAMPLES（2000——R186"重采样 ≥2000 次"），不足即
  ValueError（调用级错误，挡在取特征之前）；bootstrap_interval 自身只要求正 int。
- 只读：在库模型文件运行前的 sha256 记入快照 meta（model_sha256），收尾再算一次
  （model_sha256_after）；两者相同记 model_unchanged=True，不同不抛、如实记 False；
  全程不写任何模型文件。

错误：索引／真值清单／模型不可读或结构错、模型目录缺位、resamples 不足下限 →
上抛（调用级错误）；条目级失败（缺真值、录音不可读、帧规模超限等）→ 跳过并进
meta.skipped，不抛。留一不可行（取到的真值类别或分组数不足 2）不抛：该套两臂读数
是各指标为 None、带 error 键说明原因的字典（accuracy、macro_f1 与两个区间皆 None，
recall_by_class 与混淆矩阵为空，folds 记组数、skipped_folds 记 None）。可行但全部折
被跳过（零评估样本）同样不抛：读数无 error 键，accuracy、macro_f1 与两个区间为
None，folds 与 skipped_folds 都记组数。
"""
from __future__ import annotations

import hashlib
import json
import os
import unicodedata
from datetime import datetime

import numpy as np

from src.cv_realdevice.bootstrap_interval import bootstrap_interval
from src.cv_realdevice.gate_fallback_counts import (
    _SIX_CLASSES,
    _collect_entry_features,
    _entry_style,
    _load_entries,
    _load_templates,
    _models_dir_path,
)
from src.cv_realdevice.leave_one_out_evaluate import (
    _ARMS,
    _TEMPLATE,
    leave_one_out_evaluate,
)
from src.cv_realdevice.logreg_arm import logreg_arm
from src.grouped_cv_evaluate.grouped_cv_evaluate import _confusion_matrix
from src.grouped_cv_evaluate.make_group_splits import make_group_splits
from src.grouped_cv_evaluate.make_predict_style_callbacks import (
    make_predict_style_callbacks,
)
import src.shared.resolve_models_dir as _shared_models_dir
from src.shared.resolve_domain_model import resolve_domain_model
from src.shared.spectral_template_match import spectral_template_match

__all__ = ["cv_realdevice", "format_table"]

#: 重采样次数下限（R186"重采样 ≥2000 次"）：cv_realdevice 的函数与 CLI 一律要求
#: resamples ≥ 这个数（不足 → ValueError）；bootstrap_interval 是通用函数，仍只要求
#: 正 int。模块级常量——合成测试为求快可 monkeypatch 它。
_MIN_RESAMPLES = 2000

#: 两套留一（快照 cv 下的两个键）：recording＝录音级（逐条录音留一）、config＝
#: 配置级（逐配置留一）。
_RECORDING = "recording"
_CONFIG = "config"
_SCHEMES = (_RECORDING, _CONFIG)

#: scenario 里与波形无关的键——配置级分组键去掉它们。以 2026-11-24 探针 wave_key 的
#: NON_WAVE 集合起底，按仓内场景副本（runs/*/scenario.yaml）的实际键补全：采样与发射
#: 电平（fs、power_dbm）、后端（backend）、判窗与采集（judge_per_threshold、record、
#: record_max_blocks、baseline_samples、ladder_params）、安全声明与测量条件（bands、
#: shielded_box、dut_scope、rx_channel）、被测件侧（dut、dut_freq_hz、channel_note）。
#: 留在签名里的是波形旋钮：style、freq_hz、bandwidth_hz、duty_cycle、repeats、dwell_s、
#: fraction、victim_bw_hz、duration_s 及日后新增的键（未知键默认算波形键）。
_NON_WAVE_KEYS = frozenset(
    {
        "fs",
        "power_dbm",
        "backend",
        "judge_per_threshold",
        "record",
        "record_max_blocks",
        "baseline_samples",
        "ladder_params",
        "shielded_box",
        "dut_scope",
        "rx_channel",
        "bands",
        "dut",
        "dut_freq_hz",
        "channel_note",
    }
)
#: pulse 样式只看的两个旋钮（duty_cycle／period_s 对 pulse 不生效——R186）。
_PULSE_KEYS = ("pulse_width_s", "repeat_hz")

#: 读不到 scenario.yaml 的条目的配置键前缀（后接录音键——自成一组，不与他人合并）。
_UNKNOWN_CONFIG = "unknown"


def _default_model_path() -> str:
    """平台缺省真机域模型文件（与 gate_fallback_counts 的缺省同一路径：
    resolve_domain_model("b210")，仓库根锚的 fn_work/models）。

    模型目录须已在位：路径只算不建（_models_dir_path），缺位 → FileNotFoundError
    （消息点名路径）——不建 fn_work/models；与 gate_fallback_counts 的缺省模型
    路径同一函数、同一算法（从它导入）。"""
    models_dir = _models_dir_path()
    if not models_dir.is_dir():
        raise FileNotFoundError(f"模型目录不在位：{models_dir}（本脚本只读，不创建目录）")
    return str(resolve_domain_model("b210", models_dir=str(models_dir))[1])


def _sha256_file(path: str) -> str:
    """文件内容的 sha256（只读；缺失／不可读 → OSError 原样上抛）。"""
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _sha256_after(model_path: str, model_sha256: str) -> tuple[str | None, bool]:
    """收尾自证 → (model_sha256_after, model_unchanged)。

    运行期间在库模型文件保持原样 → 两者相同、model_unchanged=True；内容变了 →
    after 记新值、model_unchanged=False（不抛——如实记）。收尾时文件读不到（运行
    期间被删／不可读）同样是"没保持不变"：after 记 None（不虚构摘要）、
    model_unchanged=False，也不抛——已经算完的读数不因此丢弃。"""
    try:
        after = _sha256_file(model_path)
    except OSError:
        return None, False
    return after, after == model_sha256


def _load_truth(truth_path: str | None) -> dict | None:
    """真值清单 JSON 只读直读 → {run_id: style}；truth_path 为 None → None（真值取
    索引条目的 style）。缺失 → FileNotFoundError；非法 JSON 原样上抛；结构不是
    {非空 str: 非空 str} → ValueError。"""
    if truth_path is None:
        return None
    with open(truth_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or any(
        not isinstance(key, str) or not key or not isinstance(style, str) or not style
        for key, style in data.items()
    ):
        raise ValueError(
            f"真值清单结构错（须为 {{'<run_id>': '<style>', …}}）: {truth_path}"
        )
    return data


def _truth_of_entry(truth_map: dict | None):
    """条目 → 真值类别 的取法（交给 _collect_entry_features 的 style_of）。清单给了 →
    按 run_id 查清单，查不到 → ValueError（消息即跳过原因——不拿条目 style 顶替）；
    没给 → 条目的 style。"""
    if truth_map is None:
        return _entry_style

    def style_of(entry: dict) -> str:
        run_id = entry.get("run_id")
        if not isinstance(run_id, str) or run_id not in truth_map:
            raise ValueError(f"真值清单里查不到该条目的真值（run_id={run_id!r}）")
        return truth_map[run_id]

    return style_of


def _recording_key(entry: dict) -> object:
    """录音级分组键：条目 run_id（缺则用 path）。"""
    run_id = entry.get("run_id")
    return run_id if isinstance(run_id, str) and run_id else entry.get("path")


def _run_dir_of(entry: dict) -> str | None:
    """条目 → run 目录：'run_dir' 显式键，否则 'path'（recordings 目录）的父目录；path
    直指文件（数据／meta）时再上一级。相对路径按平台口径相对 cwd（与
    launch_replay_run.build_replay_scenario._run_dir_of 同法）。"""
    explicit = entry.get("run_dir")
    if isinstance(explicit, str) and explicit.strip():
        return explicit
    path = entry.get("path")
    if not isinstance(path, str) or not path.strip():
        return None
    run_dir = os.path.dirname(path.rstrip(os.sep))
    if os.path.isfile(path):
        run_dir = os.path.dirname(run_dir)
    return run_dir


def _read_scenario(run_dir: str | None) -> dict | None:
    """run 目录下的 scenario.yaml → dict（只读）：目录未知、文件缺失、损坏、非映射、
    yaml 库不可用 → None。"""
    if not run_dir:
        return None
    path = os.path.join(run_dir, "scenario.yaml")
    if not os.path.isfile(path):
        return None
    try:
        import yaml  # 平台各处读场景副本同为函数内导入（库不可用视同读不到）

        with open(path, "r", encoding="utf-8") as fh:
            payload = yaml.safe_load(fh)
    except Exception:  # noqa: BLE001 - 副本读不到／损坏视同未知配置（不虚构、不反杀）
        return None
    return payload if isinstance(payload, dict) else None


def _config_key(entry: dict) -> str:
    """条目 → 配置级分组键（scenario 波形旋钮签名）。

    读条目 run 目录下的 scenario.yaml（_run_dir_of）。去掉与波形无关的键
    （_NON_WAVE_KEYS：fs、power_dbm、backend、judge_per_threshold、record、
    record_max_blocks、baseline_samples、ladder_params、shielded_box、dut_scope、
    rx_channel、bands、dut、dut_freq_hz、channel_note）；其余键按键名排序后 JSON 串作
    签名。pulse 样式只保留 pulse_width_s 与 repeat_hz——duty_cycle／period_s 对 pulse
    不生效（R186）。读不到 scenario.yaml → "unknown|<录音键>"：自成一组，不与他人合并。
    """
    scenario = _read_scenario(_run_dir_of(entry))
    if scenario is None:
        return f"{_UNKNOWN_CONFIG}|{_recording_key(entry)}"
    if scenario.get("style") == "pulse":
        keep = {key: scenario[key] for key in _PULSE_KEYS if key in scenario}
    else:
        keep = {key: value for key, value in scenario.items() if key not in _NON_WAVE_KEYS}
    return json.dumps(keep, sort_keys=True, ensure_ascii=False, default=str)


def _replay_predictions(
    features: np.ndarray, truth: list, keys: list, arm: str
) -> tuple[list, int]:
    """逐样本重放（同折、同回调）→ (逐条预测, 被跳过的折数)。

    预测与 features 的行一一对应；被跳过折上的样本为 None。口径同
    leave_one_out_evaluate：折划分＝平台 make_group_splits（同参：k 取样本数，每折恰
    留出一组）；留出折的类别在训练折里不存在 → 该折跳过；template 臂走平台
    make_predict_style_callbacks 那一对回调、logreg 臂走 logreg_arm——都不重取特征。
    """
    data = np.asarray(features, dtype=np.float64)
    samples = [
        {"label": truth[i], "features": data[i].tolist(), "batch_key": keys[i]}
        for i in range(data.shape[0])
    ]
    predicted: list = [None] * data.shape[0]
    skipped = 0
    for fold in make_group_splits(list(keys), k=data.shape[0])["folds"]:
        train_idx, test_idx = fold["train_idx"], fold["test_idx"]
        train_truth = {truth[i] for i in train_idx}
        if any(truth[i] not in train_truth for i in test_idx):
            skipped += 1  # 留出折的类别在训练折里不存在：与 leave_one_out_evaluate 同样跳过
            continue
        if arm == _TEMPLATE:
            train_fn, predict_fn = make_predict_style_callbacks()
            model = train_fn([samples[i] for i in train_idx])
            for i in test_idx:
                predicted[i] = predict_fn(model, samples[i])
        else:
            predicted_test = logreg_arm(
                data[train_idx], [truth[i] for i in train_idx], data[test_idx]
            )
            for i, label in zip(test_idx, predicted_test):
                predicted[i] = label
    return predicted, skipped


def _check_replay(report: dict, arm: str, truth: list, predicted: list, skipped: int) -> None:
    """重放的逐条预测须与 leave_one_out_evaluate 的读数对得上（跳过折数——在其返回值
    顶层——与该臂混淆矩阵的 labels 和元素逐一相同）；对不上即上抛——两处口径一旦漂移，
    不出两套对不上的数。"""
    pairs = [(t, p) for t, p in zip(truth, predicted) if p is not None]
    labels = sorted({t for t, _ in pairs} | {p for _, p in pairs})
    matrix = _confusion_matrix(pairs, labels)
    if (
        skipped != report["skipped_folds"]
        or labels != report[arm]["confusion"]["labels"]
        or matrix != report[arm]["confusion"]["matrix"]
    ):
        raise RuntimeError(
            f"{arm} 臂逐样本重放与 leave_one_out_evaluate 的读数不一致"
            f"（跳过折 {skipped} vs {report['skipped_folds']}；"
            f"labels {labels} vs {report[arm]['confusion']['labels']}；"
            f"matrix {matrix} vs {report[arm]['confusion']['matrix']}）"
        )


def _round4(value):
    """读数保留 4 位小数（None 原样）。"""
    return None if value is None else round(float(value), 4)


def _infeasible_reading(n_groups: int, reason: str) -> dict:
    """留一不可行（真值类别或分组数不足 2）时一臂的读数：读数全 None，error 说明原因。"""
    return {
        "accuracy": None,
        "macro_f1": None,
        "recall_by_class": {},
        "confusion": {"labels": [], "matrix": []},
        "accuracy_ci95": None,
        "macro_f1_ci95": None,
        "folds": n_groups,
        "skipped_folds": None,
        "error": reason,
    }


def _evaluate_scheme(
    features: np.ndarray, truth: list, keys: list, *, grouped: bool, resamples: int
) -> dict:
    """一套留一（一套分组键）下两臂的同口径读数。

    读数（accuracy、macro_f1、recall_by_class、confusion、folds、skipped_folds）取自
    leave_one_out_evaluate；accuracy_ci95 与 macro_f1_ci95 调 bootstrap_interval——
    grouped 为 True（配置级）时传 groups 按组整组重采样，否则逐条（录音级）。保留折
    一条留出样本都没有（折全被跳过）时区间为 None（空序列无可重采样），accuracy
    与 macro_f1 也是 None（leave_one_out_evaluate 同口径——零评估不出"测得的"数）。
    """
    n_classes, n_groups = len(set(truth)), len(set(keys))
    short = []
    if n_classes < 2:
        short.append(f"真值类别数 {n_classes} < 2")
    if n_groups < 2:
        short.append(f"不同的组数 {n_groups} < 2")
    if short:  # 留一不可行（留出后训练集为空）：如实报告，不抛
        reason = f"留一不可行：{'；'.join(short)}"
        return {arm: _infeasible_reading(n_groups, reason) for arm in _ARMS}
    report = leave_one_out_evaluate(features, truth, keys, arms=list(_ARMS))
    readings: dict = {}
    for arm in _ARMS:
        reading = report[arm]
        predicted, skipped = _replay_predictions(features, truth, keys, arm)
        _check_replay(report, arm, truth, predicted, skipped)
        kept = [i for i, label in enumerate(predicted) if label is not None]
        interval = {"accuracy_ci95": None, "macro_f1_ci95": None}
        if kept:
            interval = bootstrap_interval(
                [truth[i] for i in kept],
                [predicted[i] for i in kept],
                resamples,
                groups=[keys[i] for i in kept] if grouped else None,
            )
        readings[arm] = {
            "accuracy": _round4(reading["accuracy"]),
            "macro_f1": _round4(reading["macro_f1"]),
            "recall_by_class": {
                label: _round4(recall)
                for label, recall in reading["recall_by_class"].items()
            },
            "confusion": {
                "labels": list(reading["confusion"]["labels"]),
                "matrix": [[int(count) for count in row] for row in reading["confusion"]["matrix"]],
            },
            "accuracy_ci95": interval["accuracy_ci95"],
            "macro_f1_ci95": interval["macro_f1_ci95"],
            "folds": int(report["folds"]),
            "skipped_folds": int(report["skipped_folds"]),
        }
    return readings


def _check_out_path(out_path: str) -> None:
    """产物不落在模型目录里（在库模型目录被写即缺陷）：out_path 解析后位于模型目录
    之下 → ValueError（此时还没取特征、没写任何文件）。模型目录路径只算不建
    （_models_dir_path）——缺位时这道检查照做，不会把目录建出来。"""
    out = os.path.realpath(out_path)
    models_dir = os.path.realpath(str(_models_dir_path()))
    if os.path.commonpath([out, models_dir]) == models_dir:
        raise ValueError(f"out_path 不得落在模型目录下（{models_dir}）: {out_path}")


def _display_width(text: str) -> int:
    """终端显示宽度（东亚宽字符计 2 列）——表头与行标签对齐用。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text: str, width: int) -> str:
    """按显示宽度右补空格。"""
    return text + " " * max(0, width - _display_width(text))


def _cell(value, interval) -> str:
    """读数格："0.6923 [0.6923, 0.9615]"；读数缺（折全被跳过／留一不可行——accuracy
    与 macro_f1 同为 None）记"—"，不出"0.0000"这种像是测得的数。"""
    if value is None:
        return "—"
    if interval is None:
        return f"{value:.4f}"
    return f"{value:.4f} [{interval[0]:.4f}, {interval[1]:.4f}]"


def format_table(snapshot: dict) -> str:
    """快照 → 终端同口径表（多行文本，不含首尾换行）。

    行＝臂×留一套别；列＝准确率及其 95% 区间、宏 F1 及其 95% 区间、各类召回。类取
    表内各臂 recall_by_class 键的并集排序——两臂的 labels 可以不同，这里对齐行列，
    该臂没有的类记"—"。读数为 None 的格（含零评估样本时的宏 F1）一律记"—"。表后
    是 in-sample 与 fallback_full 合计、跳过条数一行；留一不可行的套别另起注记行
    说明原因。
    """
    classes = sorted(
        {
            label
            for readings in snapshot["cv"].values()
            for reading in readings.values()
            for label in reading["recall_by_class"]
        }
    )
    header = ("臂", "留一", "准确率 [95% 区间]", "宏 F1 [95% 区间]", *classes)
    body: list[tuple] = []
    notes: list[str] = []
    for arm in snapshot["arms"]:
        for scheme in _SCHEMES:
            reading = snapshot["cv"][scheme][arm]
            if "error" in reading:
                cells = ("—", "—")
                if arm == snapshot["arms"][0]:  # 该套两臂同一原因：注记只出一行
                    notes.append(f"注 {scheme}：{reading['error']}（该套留一未跑）")
            else:
                cells = (
                    _cell(reading["accuracy"], reading["accuracy_ci95"]),
                    _cell(reading["macro_f1"], reading["macro_f1_ci95"]),
                )
            recall = [
                "—"
                if reading["recall_by_class"].get(label) is None
                else f"{reading['recall_by_class'][label]:.4f}"
                for label in classes
            ]
            body.append((arm, scheme, *cells, *recall))
    rows = (header, *body)
    widths = [max(_display_width(row[i]) for row in rows) for i in range(len(header))]
    lines = [
        "  ".join(_pad(cell, width) for cell, width in zip(row, widths)).rstrip()
        for row in rows
    ]

    meta = snapshot["meta"]
    fallback = snapshot["fallback_full_by_class"]
    in_sample = snapshot["in_sample"]
    by_class = " / ".join(f"{label} {fallback[label]}" for label in _SIX_CLASSES)
    lines.append(
        f"in-sample {in_sample['hits']}/{in_sample['n']}；"
        f"fallback_full 合计 {sum(fallback.values())}（{by_class}）；"
        f"跳过 {meta['n_skipped']}/{meta['n_recordings']}"
    )
    lines.extend(notes)
    return "\n".join(lines)


def _write_snapshot(snapshot: dict, out_path: str) -> None:
    """快照落盘到 out_path（父目录不存在就建；键序即构造序，同输入逐字节相同）。"""
    parent = os.path.dirname(out_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(snapshot, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def cv_realdevice(index_path: str, truth_path: str | None = None, out_path: str = "/tmp/cv_realdevice.json", resamples: int = 2000) -> dict:
    """真机域离线交叉验证脚本编排：取特征、录音级与配置级留一、模板法与逻辑回归对照臂同口径汇总，写 JSON 快照（R186、R187）（详见 fn_docs/responsibility.md）。

    输入:
        index_path: 录音池索引 JSON 路径（只统计其中的真机域条目）；
        truth_path: 真值清单 JSON 路径（{run_id: style}），缺省 None＝真值取索引
            条目的 style；给了就覆盖同名条目的真值，清单里查不到的条目跳过；
        out_path: 快照输出路径（父目录不存在就建；不得落在模型目录下）；
        resamples: 自助区间重采样次数（int，≥ _MIN_RESAMPLES＝2000——R186"重采样
            ≥2000 次"；不足 → ValueError）。
    输出: dict——写出的快照原样（与 out_path 文件逐键相同）:
        {'meta': {index, truth, out, resamples, model_path, model_sha256（运行前的
            在库模型文件 sha256）, model_sha256_after（收尾再算的一次；收尾时文件
            读不到记 None）, model_unchanged（两次 sha256 是否相同——bool；不同不
            抛、如实记 False）, n_recordings（真机域条目数，含被跳过的）, n_used,
            n_skipped, skipped: [{'path', 'reason'}, …], generated_at},
         'in_sample': {'hits': 在库模型命中数, 'n': n_used},
         'fallback_full_by_class': {六类: int},
         'cv': {'recording': {臂名: 读数}, 'config': {臂名: 读数}}——读数：
            {accuracy, macro_f1, recall_by_class, confusion: {labels, matrix},
             accuracy_ci95, macro_f1_ci95, folds, skipped_folds}；留一不可行时读数是
            各指标为 None（recall_by_class 与混淆矩阵为空、folds 记组数、
            skipped_folds 记 None）并多一枚 error 键说明原因的字典；可行但全部折被
            跳过（零评估样本）时 accuracy、macro_f1 与两个区间为 None、无 error 键,
         'arms': ['template', 'logreg']}
    错误:
        FileNotFoundError／ValueError —— 索引、真值清单、在库模型不可读或结构错，
            模型目录缺位（FileNotFoundError，消息点名路径；不建目录），out_path
            落在模型目录下，resamples 非正 int 或不足下限 _MIN_RESAMPLES（调用级
            错误，原样上抛）；
        RuntimeError —— 逐样本重放与 leave_one_out_evaluate 的读数不一致（口径漂移）。
        条目级失败不抛：跳过并进 meta.skipped。
    """
    if isinstance(resamples, bool) or not isinstance(resamples, (int, np.integer)) or resamples <= 0:
        raise ValueError(f"resamples 须为正 int，得到 {resamples!r}")
    if resamples < _MIN_RESAMPLES:
        raise ValueError(
            f"resamples 须 ≥ {_MIN_RESAMPLES}（R186 重采样下限），收到 {resamples}"
        )
    # 调用级错误先挡在取特征之前（真机录音取特征以分钟计）
    entries = _load_entries(index_path)
    truth_map = _load_truth(truth_path)
    model_path = _default_model_path()  # 模型目录缺位在此报错：只算路径、不建目录
    model_sha256 = _sha256_file(model_path)
    templates, labels = _load_templates(model_path)
    _check_out_path(out_path)

    pool = _collect_entry_features(entries, _truth_of_entry(truth_map))
    rows = pool["rows"]

    # in-sample 命中与六类 fallback_full：口径同 gate_fallback_counts（同一批特征）
    fallback_by_class = {label: 0 for label in _SIX_CLASSES}
    in_sample_hits = 0
    for row in rows:
        if row["fallback_full"] and row["style"] in fallback_by_class:
            fallback_by_class[row["style"]] += 1
        label, _confidence = spectral_template_match(row["feature"], templates, labels)
        in_sample_hits += int(label == row["style"])

    features = np.vstack([row["feature"] for row in rows]) if rows else np.empty((0, 0))
    truth = [row["style"] for row in rows]
    recording_keys = [_recording_key(row["entry"]) for row in rows]
    config_keys = [_config_key(row["entry"]) for row in rows]
    cv = {
        _RECORDING: _evaluate_scheme(
            features, truth, recording_keys, grouped=False, resamples=resamples
        ),
        _CONFIG: _evaluate_scheme(
            features, truth, config_keys, grouped=True, resamples=resamples
        ),
    }
    # 收尾自证：两套留一都算完后再算一次在库模型文件的 sha256（运行期间它变没变）。
    model_sha256_after, model_unchanged = _sha256_after(model_path, model_sha256)
    snapshot = {
        "meta": {
            "index": index_path,
            "truth": truth_path,
            "out": out_path,
            "resamples": int(resamples),
            "model_path": model_path,
            "model_sha256": model_sha256,
            "model_sha256_after": model_sha256_after,
            "model_unchanged": model_unchanged,
            "n_recordings": pool["n_recordings"],
            "n_used": len(rows),
            "n_skipped": len(pool["skipped"]),
            "skipped": pool["skipped"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        },
        "in_sample": {"hits": in_sample_hits, "n": len(rows)},
        "fallback_full_by_class": fallback_by_class,
        "cv": cv,
        "arms": list(_ARMS),
    }
    _write_snapshot(snapshot, out_path)
    return snapshot
