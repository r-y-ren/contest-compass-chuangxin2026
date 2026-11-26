"""写 MANIFEST.txt：文件清单、白名单外文件数、敏感命中数、导出时间与提交号，返回清单路径（R196）——重写规约与签名意图详见 fn_docs/responsibility.md。"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

__all__ = ["MANIFEST_FILENAME", "write_release_manifest"]

MANIFEST_FILENAME = "MANIFEST.txt"


def write_release_manifest(out_dir: str, files: list[dict], checks: dict) -> str:
    """写 MANIFEST.txt：文件清单、白名单外文件数、敏感命中数、导出时间与提交号，返回清单路径（R196）。"""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    out_of_whitelist_count = int(checks.get("out_of_whitelist_count", 0))
    secret_hits = int(checks.get("secret_hits", 0))
    secret_files = sorted(str(item) for item in checks.get("secret_files", []))
    out_of_whitelist_files = sorted(
        str(item) for item in checks.get("out_of_whitelist_files", [])
    )
    timestamp = str(
        checks.get("timestamp")
        or datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    commit = str(checks.get("commit") or "unknown")
    status = "PASS" if (out_of_whitelist_count == 0 and secret_hits == 0) else "FAIL"

    lines = [
        f"status: {status}",
        f"timestamp: {timestamp}",
        f"commit: {commit}",
        f"file_count: {len(files)}",
        f"out_of_whitelist_count: {out_of_whitelist_count}",
        f"secret_hits: {secret_hits}",
        f"secret_files: {', '.join(secret_files) if secret_files else 'none'}",
    ]
    if out_of_whitelist_files:
        lines.append(
            f"out_of_whitelist_files: {', '.join(out_of_whitelist_files)}"
        )
    lines.append("")
    lines.append("[FILES]")
    for item in sorted(files, key=lambda entry: str(entry["path"])):
        lines.append(f"{int(item['size'])}\t{item['path']}")

    manifest_path = target_dir / MANIFEST_FILENAME
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return str(manifest_path)
