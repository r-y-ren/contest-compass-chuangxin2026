"""B88 novel 考卷读数锁（门 C-1 堵口——读数不再依赖 txt 转录）：
12 条纯 novel 考卷（实施-B88 清单）经 model=None 域分派逐条识别——
断言六类各≥1 命中+总数 ≥8（22 条去噪模板终态实测 9/12：sweep1/chirp1/pulse2/
bln1/pb2/tone2，3 MISS 全→pulse——docstring 记实测基线，判据钉下限）。
标记 slow（12 条 sim 录音端到端约 2 分钟）；数据/模型缺位环境自动 skip。"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from src.predict_style.predict_style import predict_style

_REPO_ROOT = Path(__file__).resolve().parents[3]
_MANIFEST = _REPO_ROOT / "fn_docs" / "实施-B88-novel-heldout清单-20261111.json"
_MODEL = _REPO_ROOT / "fn_work" / "models" / "style_classifier_sim.json"
_RUNS = _REPO_ROOT / "fn_work" / "runs"

pytestmark = [pytest.mark.slow]


def test_b88_novel_exam_six_styles_each_hit():
    if not (_MANIFEST.is_file() and _MODEL.is_file() and _RUNS.is_dir()):
        pytest.skip("novel 考卷数据/模型不在库（gitignore 运行时域）")
    held = json.loads(_MANIFEST.read_text(encoding="utf-8"))["held_out"]
    assert len(held) == 12
    hits: list[str] = []
    for truth, run_id in held:
        recs = _RUNS / run_id / "recordings"
        meta = sorted(recs.glob("*.sigmf-meta"))
        if not meta:
            pytest.skip(f"考卷数据不在库：{run_id} 无录音")
        r = predict_style(str(meta[0]), model=None)
        if r.get("status") == "ok" and r.get("label") == truth and r.get("domain") == "sim":
            hits.append(truth)
    # ① 六类各 ≥1（B88 判据核心）
    for style in ("sweep", "tone", "chirp", "pulse", "partial_band", "bandlimited_noise"):
        assert style in hits, f"{style} 类零命中（B88 b 级判据失守）"
    # ② 总数下限（终态实测 9/12；钉 ≥8 留语料微调余量）
    assert len(hits) >= 8, f"总命中 {len(hits)}/12 < 8"
