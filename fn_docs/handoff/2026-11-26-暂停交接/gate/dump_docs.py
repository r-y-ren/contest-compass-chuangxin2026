"""批间门审查的档案转储：python dump_docs.py <批次> <函数名,函数名,…> <R编号,R编号,…> > docs_dump.txt
只读主仓库 fn_docs/；每段带“文件:行号”前缀，审查方可按行号回查。"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]  # fn_docs/handoff/<交接目录>/gate/dump_docs.py → fn_docs
batch, funcs, reqs = sys.argv[1], [s for s in sys.argv[2].split(",") if s], [s for s in sys.argv[3].split(",") if s]


def lines(rel):
    return (ROOT / rel).read_text(encoding="utf-8").split("\n")


def emit(title, rows):
    print(f"\n##### {title}")
    for ln, text in rows:
        print(f"{ln}: {text}")


def section(ls, start_pat, stop_pat):
    out, on = [], False
    for i, l in enumerate(ls, 1):
        if not on and re.search(start_pat, l):
            on = True
            out.append((i, l))
            continue
        if on and re.search(stop_pat, l):
            break
        if on:
            out.append((i, l))
    return out


t = lines("implementation/tracker.md")
emit(f"tracker.md — {batch} 节（含批间门）", section(t, rf"^## {batch} — ", rf"^## (?!{batch} 批间门)"))
f = lines("implementation/functions.md")
emit(f"functions.md — 批次列为 {batch} 的行", [(i, l) for i, l in enumerate(f, 1) if re.search(rf"\| {batch} \|", l)])
b = lines("implementation/batches.md")
emit(f"batches.md — {batch} 行、▶ 行、变更记录里提到 {batch} 的行",
     [(i, l) for i, l in enumerate(b, 1) if re.search(rf"\| {batch} \||▶ {batch} \|", l) or (i > 150 and batch in l)])
h = lines("implementation/history.md")
emit(f"history.md — {batch} 行", [(i, l) for i, l in enumerate(h, 1) if re.search(rf"\| {batch}[^|]*\|", l)])
r = lines("responsibility.md")
for fn in funcs:
    hits = [i for i, l in enumerate(r) if f"**{fn}**" in l or re.search(rf"^- {re.escape(fn)}（", l)]
    rows = []
    for i in hits:
        base_indent = len(r[i]) - len(r[i].lstrip())
        rows.append((i + 1, r[i]))
        for j in range(i + 1, min(i + 40, len(r))):
            l = r[j]
            if not l.strip():
                continue
            ind = len(l) - len(l.lstrip())
            if ind <= base_indent and (l.lstrip().startswith("- **") or l.lstrip().startswith("## ")):
                break
            rows.append((j + 1, l))
    emit(f"responsibility.md — {fn} 条目", rows)
q = lines("requirements.md")
for rn in reqs:
    emit(f"requirements.md — {rn}", section(q, rf"^\*\*{rn} ", r"^\*\*R\d+ "))
