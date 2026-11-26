"""verify_note_numbers 与 R198/R199 交付物测试。

覆盖：
1. verify_note_numbers 核心契约：正常通过、空行/# 注释/可选表头跳过、单行失败或
   非零退出不中断其余行、期望值不匹配判失败、空对照表（0 行）判失败、畸形行抛
   ValueError、文件缺失抛 FileNotFoundError。
2. CLI 入口 `python -m src.verify_note_numbers`：全部通过退出码 0；失败/空表/缺文件
   退出码非 0。
3. R199 端到端实跑：对仓内 `docs/paper/number_trace.tsv` 实跑 `verify_note_numbers`
   全量通过，且每个预期数值在 `docs/paper/methodology_note.tex` 中出现。
4. R198 机读对照：`docs/sigmf_jam_example.sigmf-meta` 的 `jam:` 键集（分 section 与
   全量）⊆ 仓内写入器（write_sigmf_recording / annotate_truth_labels /
   attach_kpi_to_annotations / annotation_span_from_tx）实际写入的 `jam:` 键集，
   且 `docs/sigmf_jam_extension_issue.md` 字段表完整覆盖全部写入器 `jam:` 键。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from src.verify_note_numbers.verify_note_numbers import verify_note_numbers
from src.write_sigmf_recording.annotate_truth_labels import annotate_truth_labels
from src.write_sigmf_recording.annotation_span_from_tx import annotation_span_from_tx
from src.write_sigmf_recording.attach_kpi_to_annotations import (
    attach_kpi_to_annotations,
)
from src.write_sigmf_recording.write_sigmf_recording import write_sigmf_recording

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FN_WORK_DIR = _REPO_ROOT / "fn_work"
_PAPER_TEX = _REPO_ROOT / "docs" / "paper" / "methodology_note.tex"
_TRACE_TSV = _REPO_ROOT / "docs" / "paper" / "number_trace.tsv"
_JAM_ISSUE_MD = _REPO_ROOT / "docs" / "sigmf_jam_extension_issue.md"
_JAM_EXAMPLE_META = _REPO_ROOT / "docs" / "sigmf_jam_example.sigmf-meta"


# ---------------------------------------------------------------------------
# verify_note_numbers 单元测试
# ---------------------------------------------------------------------------


def test_verify_note_numbers_passes_with_comments_blank_and_header(tmp_path):
    """合法 TSV（含表头、空行、# 注释）全部复算命中 → passed=True。"""
    tsv = tmp_path / "ok.tsv"
    tsv.write_text(
        "\n"
        "# comment line\n"
        "label\tcommand\texpected\n"
        f"two_plus_two\t{sys.executable} -c \"print(2+2)\"\t4\n"
        "   # indented comment\n"
        f"read_repo_file\t{sys.executable} -c \"import json; print(json.load(open('fn_docs/results/2026-11-26-sim校准双索引读数.json'))['dataset_index_count']['entries'])\"\t201\n",
        encoding="utf-8",
    )
    result = verify_note_numbers(str(tsv))
    assert result["passed"] is True
    assert result["total"] == 2
    assert result["n_passed"] == 2
    assert result["n_failed"] == 0
    assert [row["label"] for row in result["rows"]] == [
        "two_plus_two",
        "read_repo_file",
    ]
    assert all(row["passed"] and row["returncode"] == 0 for row in result["rows"])


def test_verify_note_numbers_continues_after_failure_and_mismatch(tmp_path):
    """单行命令非零退出或输出不符不中断其余行；最终 passed=False。"""
    tsv = tmp_path / "mixed.tsv"
    tsv.write_text(
        f"fail_nonzero\t{sys.executable} -c \"import sys; sys.exit(3)\"\t0\n"
        f"mismatch_val\t{sys.executable} -c \"print(99)\"\t100\n"
        f"later_pass\t{sys.executable} -c \"print('ok')\"\tok\n",
        encoding="utf-8",
    )
    result = verify_note_numbers(str(tsv))
    assert result["passed"] is False
    assert result["total"] == 3
    assert result["n_passed"] == 1
    assert result["n_failed"] == 2

    rows = {r["label"]: r for r in result["rows"]}
    assert rows["fail_nonzero"]["passed"] is False
    assert rows["fail_nonzero"]["returncode"] == 3
    assert rows["mismatch_val"]["passed"] is False
    assert rows["mismatch_val"]["actual"] == "99"
    assert rows["mismatch_val"]["expected"] == "100"
    assert rows["later_pass"]["passed"] is True
    assert rows["later_pass"]["actual"] == "ok"


def test_verify_note_numbers_empty_or_header_only_fails(tmp_path):
    """空文件或仅含注释/表头（total==0）必须判失败（passed=False）。"""
    tsv = tmp_path / "empty.tsv"
    tsv.write_text("# only comments\nlabel\tcommand\texpected\n\n", encoding="utf-8")
    result = verify_note_numbers(str(tsv))
    assert result["passed"] is False
    assert result["total"] == 0
    assert result["n_passed"] == 0
    assert result["n_failed"] == 0
    assert result["rows"] == []


def test_verify_note_numbers_rejects_missing_and_malformed(tmp_path):
    """缺文件抛 FileNotFoundError；空路径/非 3 列畸形行抛 ValueError。"""
    with pytest.raises(FileNotFoundError):
        verify_note_numbers(str(tmp_path / "missing.tsv"))
    with pytest.raises(ValueError):
        verify_note_numbers("")

    bad_tsv = tmp_path / "bad.tsv"
    bad_tsv.write_text("only_two\tcolumns\n", encoding="utf-8")
    with pytest.raises(ValueError, match="3 列"):
        verify_note_numbers(str(bad_tsv))


def test_verify_note_numbers_cli_exit_codes(tmp_path):
    """CLI 入口：全过退出 0，有失败或空表退出非 0，缺文件退出非 0。"""
    pass_tsv = tmp_path / "cli_pass.tsv"
    pass_tsv.write_text(
        f"one\t{sys.executable} -c \"print(42)\"\t42\n", encoding="utf-8"
    )
    proc_ok = subprocess.run(
        [sys.executable, "-m", "src.verify_note_numbers", str(pass_tsv)],
        cwd=str(_FN_WORK_DIR),
        capture_output=True,
        text=True,
    )
    assert proc_ok.returncode == 0
    assert "1/1 passed" in proc_ok.stdout

    fail_tsv = tmp_path / "cli_fail.tsv"
    fail_tsv.write_text(
        f"bad\t{sys.executable} -c \"print(41)\"\t42\n", encoding="utf-8"
    )
    proc_fail = subprocess.run(
        [sys.executable, "-m", "src.verify_note_numbers", str(fail_tsv)],
        cwd=str(_FN_WORK_DIR),
        capture_output=True,
        text=True,
    )
    assert proc_fail.returncode != 0
    assert "FAIL" in proc_fail.stdout

    empty_tsv = tmp_path / "cli_empty.tsv"
    empty_tsv.write_text("# empty\n", encoding="utf-8")
    proc_empty = subprocess.run(
        [sys.executable, "-m", "src.verify_note_numbers", str(empty_tsv)],
        cwd=str(_FN_WORK_DIR),
        capture_output=True,
        text=True,
    )
    assert proc_empty.returncode != 0

    proc_missing = subprocess.run(
        [sys.executable, "-m", "src.verify_note_numbers", str(tmp_path / "none.tsv")],
        cwd=str(_FN_WORK_DIR),
        capture_output=True,
        text=True,
    )
    assert proc_missing.returncode != 0


# ---------------------------------------------------------------------------
# R199 短文数字→快照实测核验
# ---------------------------------------------------------------------------


def test_r199_methodology_note_trace_passes_against_repo_snapshots():
    """R199 验收①：docs/paper/number_trace.tsv 逐行对真快照复算全部 exit 0 且与短文对齐。"""
    assert _TRACE_TSV.is_file(), f"缺少对照表: {_TRACE_TSV}"
    assert _PAPER_TEX.is_file(), f"缺少短文: {_PAPER_TEX}"

    result = verify_note_numbers(str(_TRACE_TSV))
    failed_rows = [r for r in result["rows"] if not r["passed"]]
    assert result["passed"] is True, f"存在失败行: {failed_rows}"
    assert result["total"] > 0
    assert all(r["returncode"] == 0 for r in result["rows"])

    tex_text = _PAPER_TEX.read_text(encoding="utf-8")
    missing_in_tex = [
        (r["label"], r["expected"])
        for r in result["rows"]
        if r["expected"] not in tex_text
    ]
    assert missing_in_tex == [], f"短文中未找到以下 traced 数值: {missing_in_tex}"

    # 作者/单位/邮箱仍须使用中性占位，不得预填或提交真实个人信息
    assert "[Author Name]" in tex_text
    assert "[Affiliation]" in tex_text
    assert "[author@example.com]" in tex_text


# ---------------------------------------------------------------------------
# R198 SigMF jam: 扩展提案与写入器键集机读对照
# ---------------------------------------------------------------------------


def _collect_writer_jam_keys(tmp_path: Path) -> dict[str, set[str]]:
    """实跑仓内四个 SigMF 写入器函数，收集实际写出的 jam: 键集合。"""
    jam_by_section: dict[str, set[str]] = {
        "global": set(),
        "captures": set(),
        "annotations": set(),
    }

    def _record_meta(meta: dict) -> None:
        for k in meta.get("global", {}):
            if k.startswith("jam:"):
                jam_by_section["global"].add(k)
        for cap in meta.get("captures", []):
            for k in cap:
                if k.startswith("jam:"):
                    jam_by_section["captures"].add(k)
        for ann in meta.get("annotations", []):
            for k in ann:
                if k.startswith("jam:"):
                    jam_by_section["annotations"].add(k)

    # 1) annotate_truth_labels（含 stringified params）
    meta_truth = annotate_truth_labels(
        {
            "style": "bandlimited_noise",
            "backend": "b210",
            "freq_hz": 2476e6,
            "sample_rate": 1e6,
            "run_id": "probe-truth",
            "clock_ref": "software",
            "params": {"raw_set": {1, 2}},
            "window": {"start_ts": 1000.0, "end_ts": 2000.0},
            "power_steps": [{"step": 0, "target_db": -10.0, "ts": 1100.0}],
        }
    )
    _record_meta(meta_truth)

    # 2) annotation_span_from_tx
    span_res = annotation_span_from_tx(1050.0, 1550.0, 1000.0, 1e6, 0.95)
    jam_by_section["annotations"].update(k for k in span_res if k.startswith("jam:"))

    # 3) attach_kpi_to_annotations
    kpi_anns, _ = attach_kpi_to_annotations(
        [{"core:sample_start": 0, "core:sample_count": 100}],
        [
            {
                "type": "judge_window",
                "level_index": 0,
                "per_mean": 0.1,
                "n_judged": 10,
                "n_frames": 10,
                "n_sent": 100,
                "n_lost": 10,
                "comparable": True,
            }
        ],
        kpi_source="nrf24",
    )
    for ann in kpi_anns:
        jam_by_section["annotations"].update(k for k in ann if k.startswith("jam:"))

    # 4) write_sigmf_recording：覆盖正常排放 + 夹取 + emission_spans + KPI + 降级状态
    iq_ok = [
        {"samples": np.ones(500, dtype=np.complex64), "ts": 1000.0},
        {"samples": np.ones(500, dtype=np.complex64), "ts": 2000.0},
    ]
    run1 = tmp_path / "run_ok"
    res1 = write_sigmf_recording(
        iq_ok,
        {
            "run_dir": str(run1),
            "facts": {
                "style": "bandlimited_noise",
                "backend": "b210",
                "freq_hz": 2476e6,
                "sample_rate": 1000.0,
                "run_id": "probe-ok",
                "clock_ref": "software",
                "params": {"bandwidth_hz": 500000.0},
                "window": {"start_ts": 1000.0, "end_ts": 2000.0},
                "power_steps": [
                    {"step": 0, "target_db": -10.0, "ts": 1050.0},
                    {"step": 1, "target_db": -5.0, "ts": 1550.0},
                ],
                "emission_spans": {
                    0: {"tx_start_ts": 1050.0, "tx_stop_ts": 1550.0},
                    1: {"tx_start_ts": 1550.0, "tx_stop_ts": 2200.0},  # 超长将被夹取
                },
                "judge_windows": [
                    {
                        "type": "judge_window",
                        "level_index": 0,
                        "per_mean": 0.0,
                        "n_judged": 10,
                        "n_frames": 10,
                        "n_sent": 200,
                        "n_lost": 0,
                        "comparable": True,
                    },
                    {
                        "type": "judge_window",
                        "level_index": 1,
                        "per_mean": 0.1,
                        "n_judged": 10,
                        "n_frames": 10,
                        "n_sent": 200,
                        "n_lost": 20,
                        "comparable": True,
                    },
                ],
                "kpi_source": "nrf24",
            },
        },
    )
    _record_meta(json.loads(Path(res1["meta_path"]).read_text(encoding="utf-8")))

    # 降级分支：no_steps（global jam:annotation_status）与 no_overlap（annotations jam:annotation_status）
    run2 = tmp_path / "run_nosteps"
    res2 = write_sigmf_recording(
        [{"samples": [1 + 0j, "bad"], "ts": 1000.0}],
        {
            "run_dir": str(run2),
            "facts": {
                "style": "tone",
                "backend": "sim",
                "freq_hz": 2450e6,
                "sample_rate": 1000.0,
                "run_id": "probe-nosteps",
                "power_steps": [],
            },
        },
    )
    _record_meta(json.loads(Path(res2["meta_path"]).read_text(encoding="utf-8")))

    run3 = tmp_path / "run_no_overlap"
    res3 = write_sigmf_recording(
        [
            {"samples": np.ones(100, dtype=np.complex64), "ts": 1000.0},
            {"samples": np.ones(100, dtype=np.complex64), "ts": 2000.0},
        ],
        {
            "run_dir": str(run3),
            "facts": {
                "style": "tone",
                "backend": "sim",
                "freq_hz": 2450e6,
                "sample_rate": 1000.0,
                "run_id": "probe-nooverlap",
                "power_steps": [{"step": 0, "target_db": -10.0, "ts": 3000.0}],
            },
        },
    )
    _record_meta(json.loads(Path(res3["meta_path"]).read_text(encoding="utf-8")))

    return jam_by_section


def test_r198_example_meta_jam_keys_subset_of_writers(tmp_path):
    """R198 验收：示例 meta 的 jam: 键集 ⊆ 写入器键集，且 issue 文档字段表涵盖全部 20 个写入键。"""
    assert _JAM_EXAMPLE_META.is_file(), f"缺少示例 meta: {_JAM_EXAMPLE_META}"
    assert _JAM_ISSUE_MD.is_file(), f"缺少 issue 文稿: {_JAM_ISSUE_MD}"

    example = json.loads(_JAM_EXAMPLE_META.read_text(encoding="utf-8"))
    writer_keys = _collect_writer_jam_keys(tmp_path)

    ex_global = {k for k in example["global"] if k.startswith("jam:")}
    ex_captures = {
        k for cap in example["captures"] for k in cap if k.startswith("jam:")
    }
    ex_annotations = {
        k for ann in example["annotations"] for k in ann if k.startswith("jam:")
    }

    assert ex_global and ex_global <= writer_keys["global"]
    assert ex_captures and ex_captures <= writer_keys["captures"]
    assert ex_annotations and ex_annotations <= writer_keys["annotations"]

    all_writer_keys = (
        writer_keys["global"] | writer_keys["captures"] | writer_keys["annotations"]
    )
    all_example_keys = ex_global | ex_captures | ex_annotations
    assert all_example_keys <= all_writer_keys

    issue_text = _JAM_ISSUE_MD.read_text(encoding="utf-8")
    missing_in_doc = sorted(k for k in all_writer_keys if f"`{k}`" not in issue_text)
    assert missing_in_doc == [], f"issue 字段表遗漏写入器键: {missing_in_doc}"
