"""export_release、collect_whitelist_files、scan_release_for_secrets、write_release_manifest 单测（R195、R196）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.export_release.__main__ import main as export_main
from src.export_release.collect_whitelist_files import collect_whitelist_files
from src.export_release.export_release import DEFAULT_WHITELIST, export_release
from src.export_release.scan_release_for_secrets import scan_release_for_secrets
from src.export_release.write_release_manifest import (
    MANIFEST_FILENAME,
    write_release_manifest,
)

# 动态拼装测试夹具中使用的敏感字面量，防止测试文件自身包含真实/敏感字符串。
_SYNTH_SERIAL = "31B" + "92DD"
_SYNTH_HOME = "/" + "home" + "/alice/work"
_SYNTH_MNT = "/" + "mnt" + "/disk/data"


def _seed_minimal_repo(root: Path, *, with_artifacts: bool = True) -> None:
    """构建可导出测试的最小仓库目录结构。"""
    (root / "fn_work" / "src" / "pkg").mkdir(parents=True)
    (root / "fn_work" / "src" / "pkg" / "mod.py").write_text(
        "def ok():\n    return 1\n", encoding="utf-8"
    )
    (root / "fn_work" / "src" / "pkg" / "__pycache__").mkdir()
    (root / "fn_work" / "src" / "pkg" / "__pycache__" / "mod.cpython-314.pyc").write_bytes(
        b"\x00\x01"
    )
    (root / "fn_work" / "firmware" / "nrf24_link").mkdir(parents=True)
    (root / "fn_work" / "firmware" / "nrf24_link" / "main.cpp").write_text(
        "// firmware\n", encoding="utf-8"
    )
    (root / "fn_work" / "firmware" / "nrf24_link" / ".pio").mkdir()
    (root / "fn_work" / "firmware" / "nrf24_link" / ".pio" / "build.tmp").write_text(
        "ignored\n", encoding="utf-8"
    )
    (root / "fn_work" / "scenarios").mkdir(parents=True)
    (root / "fn_work" / "scenarios" / "demo_smoke.yaml").write_text(
        "style: tone\n", encoding="utf-8"
    )
    (root / "fn_work" / "tests" / "fixtures" / "runs").mkdir(parents=True)
    (root / "fn_work" / "tests" / "fixtures" / "runs" / "sample.json").write_text(
        "{}\n", encoding="utf-8"
    )
    (root / "fn_work" / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8"
    )
    (root / "fn_work" / "requirements.txt").write_text("numpy\n", encoding="utf-8")
    (root / "fn_work" / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (root / "README.en.md").write_text("# Testbed\n", encoding="utf-8")
    (root / "LICENSE").write_text("Apache-2.0\n", encoding="utf-8")
    (root / "LICENSE-DATA").write_text("CC-BY-4.0\n", encoding="utf-8")

    # 非白名单目录/环境噪声（必须被排除）
    (root / "fn_docs").mkdir()
    (root / "fn_docs" / "secret_notes.md").write_text(_SYNTH_MNT, encoding="utf-8")
    (root / "fn_work" / "runs" / "20260101").mkdir(parents=True)
    (root / "fn_work" / "runs" / "20260101" / "run.log").write_text("log\n", encoding="utf-8")
    (root / "fn_work" / ".venv" / "bin").mkdir(parents=True)
    (root / "fn_work" / ".venv" / "bin" / "python").write_text("py\n", encoding="utf-8")
    (root / ".v2c").mkdir()
    (root / ".v2c" / "state.json").write_text("{}\n", encoding="utf-8")

    if with_artifacts:
        (root / "fn_work" / "artifacts" / "models").mkdir(parents=True)
        (root / "fn_work" / "artifacts" / "models" / "demo.json").write_text(
            "{}\n", encoding="utf-8"
        )
        (root / "fn_work" / "artifacts" / "SHA256SUMS").write_text(
            "abc  models/demo.json\n", encoding="utf-8"
        )


def test_collect_whitelist_files_filters_noise_and_keeps_test_fixtures(tmp_path: Path):
    """白名单收集排除 .venv/.pio/__pycache__，保留 tests/fixtures/runs，缺项抛错。"""
    _seed_minimal_repo(tmp_path, with_artifacts=True)
    items = collect_whitelist_files(str(tmp_path), list(DEFAULT_WHITELIST) + ["fn_work/artifacts"])
    paths = [item["path"] for item in items]

    assert "fn_work/src/pkg/mod.py" in paths
    assert "fn_work/tests/fixtures/runs/sample.json" in paths
    assert "fn_work/artifacts/SHA256SUMS" in paths
    assert "README.en.md" in paths
    assert "LICENSE" in paths
    assert "LICENSE-DATA" in paths

    assert not any("__pycache__" in p or p.endswith(".pyc") for p in paths)
    assert not any(".pio" in p for p in paths)
    assert not any(p.startswith("fn_docs") for p in paths)
    assert not any(p.startswith("fn_work/runs") for p in paths)

    with pytest.raises(FileNotFoundError):
        collect_whitelist_files(str(tmp_path), ["missing_entry.txt"])

    with pytest.raises(ValueError):
        collect_whitelist_files(str(tmp_path), ["../escape"])


def test_scan_release_for_secrets_detects_all_three_patterns_without_leaking_values(tmp_path: Path):
    """机扫识别序列号与本机绝对路径，返回命中数与文件名且不抄值，跳过二进制文件。"""
    (tmp_path / "clean.py").write_text("serial = 'MOCKB210'\n", encoding="utf-8")
    (tmp_path / "a.txt").write_text(f"dev={_SYNTH_SERIAL}\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (root_b := tmp_path / "sub" / "b.py").write_text(
        f"p1='{_SYNTH_HOME}'\np2='{_SYNTH_MNT}'\n", encoding="utf-8"
    )
    assert root_b.is_file()
    # 二进制后缀与含 NUL 字节文件不误报
    (tmp_path / "iq.sigmf-data").write_bytes(_SYNTH_MNT.encode("utf-8"))
    (tmp_path / "bin.dat").write_bytes(b"\x00" + _SYNTH_HOME.encode("utf-8"))

    res = scan_release_for_secrets(str(tmp_path))
    assert set(res) == {"hits", "files"}
    assert res["hits"] == 3
    assert res["files"] == ["a.txt", "sub/b.py"]
    serialized = json.dumps(res)
    assert _SYNTH_SERIAL not in serialized
    assert _SYNTH_HOME not in serialized
    assert _SYNTH_MNT not in serialized


def test_write_release_manifest_writes_expected_fields(tmp_path: Path):
    """MANIFEST.txt 写入文件清单、白名单外数、敏感命中数、导出时间与提交号。"""
    manifest = Path(
        write_release_manifest(
            str(tmp_path),
            [{"path": "README.en.md", "size": 12}],
            {
                "out_of_whitelist_count": 0,
                "secret_hits": 0,
                "secret_files": [],
                "timestamp": "2026-11-26T09:00:00+00:00",
                "commit": "deadbeef",
            },
        )
    )
    assert manifest == tmp_path / MANIFEST_FILENAME
    text = manifest.read_text(encoding="utf-8")
    assert "status: PASS" in text
    assert "timestamp: 2026-11-26T09:00:00+00:00" in text
    assert "commit: deadbeef" in text
    assert "out_of_whitelist_count: 0" in text
    assert "secret_hits: 0" in text
    assert "12\tREADME.en.md" in text


def test_export_release_clean_repo_and_secret_failure_cli(tmp_path: Path):
    """完整导出编排：干净仓 PASS（含无 artifacts 场景），含敏感字面量时写 MANIFEST 并以非零退出。"""
    repo = tmp_path / "repo"
    out_dir = tmp_path / "out_clean"
    _seed_minimal_repo(repo, with_artifacts=False)

    res = export_release(repo_root=str(repo), out_dir=str(out_dir))
    assert res["ok"] is True
    assert res["out_of_whitelist_count"] == 0
    assert res["secret_hits"] == 0
    assert (out_dir / MANIFEST_FILENAME).is_file()
    assert (out_dir / "README.en.md").is_file()
    assert not (out_dir / "fn_docs").exists()
    assert not (out_dir / "fn_work" / "runs").exists()
    assert not (out_dir / "fn_work" / ".venv").exists()
    assert not (out_dir / ".v2c").exists()

    # 同一发布目录可再次覆盖（含 MANIFEST.txt 的上一份发布）
    res_again = export_release(repo_root=str(repo), out_dir=str(out_dir))
    assert res_again["ok"] is True

    # 注入敏感命中 → 仍写 MANIFEST.txt（status: FAIL），CLI 返回非零
    (repo / "fn_work" / "src" / "pkg" / "leaked.py").write_text(
        f"path = '{_SYNTH_HOME}'\n", encoding="utf-8"
    )
    bad_out = tmp_path / "out_bad"
    code = export_main(["--repo-root", str(repo), "--out-dir", str(bad_out)])
    assert code == 1
    manifest_text = (bad_out / MANIFEST_FILENAME).read_text(encoding="utf-8")
    assert "status: FAIL" in manifest_text
    assert "secret_hits: 1" in manifest_text
    assert "fn_work/src/pkg/leaked.py" in manifest_text


def test_export_release_refuses_overlapping_or_unrelated_nonempty_outdir(tmp_path: Path):
    """输出目录与白名单源重叠、或非空无关目录（无 MANIFEST）时拒绝清空。"""
    repo = tmp_path / "repo"
    _seed_minimal_repo(repo, with_artifacts=False)

    with pytest.raises(ValueError, match="白名单源路径重叠"):
        export_release(repo_root=str(repo), out_dir=str(repo / "fn_work"))

    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "keep.txt").write_text("KEEP\n", encoding="utf-8")
    with pytest.raises(ValueError, match="非空"):
        export_release(repo_root=str(repo), out_dir=str(precious))
    assert (precious / "keep.txt").read_text(encoding="utf-8") == "KEEP\n"
    assert (repo / "fn_work" / "src" / "pkg" / "mod.py").is_file()


def test_export_release_real_repo_passes_and_includes_sample_replay(tmp_path: Path):
    """对当前真仓库导出到 tmp_path：0 敏感命中、0 白名单外、含英文 README/双许可/回放样例。"""
    repo_root = Path(__file__).resolve().parents[3]
    out_dir = tmp_path / "release"

    fn_work_dir = repo_root / "fn_work"
    proc = subprocess.run(
        [sys.executable, "-m", "src.export_release", "--out-dir", str(out_dir)],
        cwd=str(fn_work_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["ok"] is True
    assert summary["secret_hits"] == 0
    assert summary["out_of_whitelist_count"] == 0

    for rel in (
        "README.en.md",
        "LICENSE",
        "LICENSE-DATA",
        "fn_work/requirements.txt",
        "fn_work/pytest.ini",
        "fn_work/tests/fixtures/sample_replay/sample_tone.sigmf-meta",
        "fn_work/tests/fixtures/sample_replay/sample_tone.sigmf-data",
        "fn_work/tests/fixtures/sample_replay/sample_replay.yaml",
    ):
        assert (out_dir / rel).is_file(), f"缺少导出文件: {rel}"

    assert not (out_dir / "fn_docs").exists()
    assert not (out_dir / "fn_work" / "runs").exists()

    readme_text = (out_dir / "README.en.md").read_text(encoding="utf-8")
    assert "sample_replay.yaml" in readme_text
    assert "Apache" in readme_text
    assert "CC-BY-4.0" in readme_text
    assert "Chinese" in readme_text
