"""B82 held-out 回归锁（c16 走查 F4——皇冠数字仓内防线）：
逐条 predict_style 对照 truth，断言 ≥7/10 且 sweep/tone/chirp 各≥1 中。
标记 slow（每条真机录音 22.9M 样本端到端约 30s，10 条约 5 分钟）——
全量跑含本文件（-m 默认全选）；CI/快速迭代可 -m "not slow" 排除。
数据与清单均在库（runs/ gitignore 域+fn_docs JSON），缺数据环境自动 skip。

marker 注册注记：slow 未在 pytest.ini/conftest 注册（本防线不改动共享配置，
pytest.ini 仅 testpaths/python_files/pythonpath 三键，且仓内无 conftest.py）——
pytest 对未注册 marker 仅发 PytestUnknownMarkWarning 不失败，该 warning 可接受。
文件级 timeout 同理不引入：pytest-timeout 不在依赖内，为其加装属新依赖，
slow 标记本身即运行门控（-m "not slow" 排除）。

验收口径：fn_docs/实施-B82重训终验-20261107.txt b 级——判据 ≥7 且三类各≥1
（终态实测 9/10：sweep 3/3、tone 2/2、chirp 2/2、bandlimited_noise 1/1、
pulse 1/1，唯一混判 partial_band→pulse；pb 不在三类判据内）。防泄漏回归锁
（索引/held∩train/version 键）在 tests/train_classifier/test_b82_leak_guard.py，
本文件只锁识别命中面。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.predict_style.predict_style import predict_style

#: 仓库根（fn_work/tests/predict_style/ 上溯三级）；runs/模型/清单均从根解析绝对
#: 路径——model 参数相对 cwd 敏感，测试进程 cwd 为 fn_work，统一传绝对路径串。
_REPO_ROOT = Path(__file__).resolve().parents[3]
_MANIFEST = _REPO_ROOT / "fn_docs" / "实施-B81-heldout清单-20261106.json"
_MODEL = _REPO_ROOT / "fn_work" / "models" / "style_classifier.json"
_RUNS = _REPO_ROOT / "fn_work" / "runs"

#: B82 b 级判据常量：总命中下限 / 皇冠三类各自命中下限 / 清单条数基线
_MIN_TOTAL_HITS = 7
_CROWN_STYLES = ("sweep", "tone", "chirp")
_MANIFEST_SIZE = 10

pytestmark = [pytest.mark.slow]


def _held_out_cases() -> list[tuple[str, Path]]:
    """清单→[(truth, meta 绝对路径)]；清单/模型/runs/任一录音缺位 → 整文件 skip。

    runs/ 为 gitignore 运行时域、模型/清单在库——缺任一即本环境不具重放条件，
    skip 不硬红（与“可重放测试”的离库可用性约定一致）。
    """
    if not (_MANIFEST.is_file() and _MODEL.is_file() and _RUNS.is_dir()):
        pytest.skip("held-out 数据/模型不在库（gitignore 运行时域）")
    held_out = json.loads(_MANIFEST.read_text(encoding="utf-8"))["held_out"]
    cases: list[tuple[str, Path]] = []
    for truth, run_id in held_out:
        metas = sorted((_RUNS / run_id / "recordings").glob("*.sigmf-meta"))
        if not metas:
            pytest.skip(
                f"held-out 数据/模型不在库（gitignore 运行时域）：{run_id} 无录音"
            )
        cases.append((truth, metas[0]))
    return cases


def test_b82_heldout_regression_lock():
    """B82 b 级回归锁：10 条 held-out 真机录音逐条识别——无 no_signal、
    总命中 ≥7、sweep/tone/chirp 各≥1 中（判据见模块 docstring）。"""
    cases = _held_out_cases()
    assert len(cases) == _MANIFEST_SIZE, (
        f"held_out 清单条数 {len(cases)}≠{_MANIFEST_SIZE}——清单漂移，"
        "≥7/10 判据基线失效，须复核 fn_docs 清单与本锁"
    )

    rows: list[tuple[str, str, dict]] = []
    for truth, meta in cases:
        result = predict_style(str(meta), model=str(_MODEL))
        rows.append((truth, meta.parent.parent.name, result))

    # 逐行摘要（断言消息全量携带，失败即可读出混判面貌，无需重跑 5 分钟）
    lines = []
    for truth, run_id, r in rows:
        if r.get("status") == "ok":
            pred, conf = r.get("label"), r.get("confidence")
            conf_s = f"{conf:.4f}" if isinstance(conf, float) else "-"
            verdict = "HIT" if pred == truth else "MISS"
            lines.append(f"{run_id}: truth={truth} -> {pred} conf={conf_s} {verdict}")
        else:
            lines.append(f"{run_id}: truth={truth} -> [{r.get('status')}] MISS")
    summary = "\n".join(lines)

    # ① 无 no_signal（端到端取数+识别通路健康；其余非 ok status 以 MISS 计入命中面）
    assert all(r.get("status") != "no_signal" for _, _, r in rows), (
        f"出现 no_signal（录音能量/取数通路退化）:\n{summary}"
    )

    hits = [
        truth
        for truth, _, r in rows
        if r.get("status") == "ok" and r.get("label") == truth
    ]
    # ② 总命中 ≥7/10
    assert len(hits) >= _MIN_TOTAL_HITS, (
        f"held-out 总命中 {len(hits)}/{len(rows)} < {_MIN_TOTAL_HITS}"
        f"（B82 b 级判据失守）:\n{summary}"
    )
    # ③ 皇冠三类各≥1 中
    for style in _CROWN_STYLES:
        assert style in hits, (
            f"{style} 类零命中（B82 b 级三类各≥1 判据失守）:\n{summary}"
        )
