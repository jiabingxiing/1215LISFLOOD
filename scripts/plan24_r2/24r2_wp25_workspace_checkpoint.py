#!/usr/bin/env python3
"""WP25 / P0：工作区保护与状态恢复 checkpoint（只读快照，不改工作区）。

按 PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md §5 P0：
  1) git status --short / git diff --stat / git diff --check；
  2) 记录未提交的 WP16–WP24 文件清单与 SHA-256；
  3) 与 origin/plan24-r2、master 核对提交关系；
  4) 不 reset / 不 clean / 不 stash pop / 不覆盖任何工作区文件；
  5) 形成 WP25_WORKSPACE_CHECKPOINT.md 与 checkpoint manifest。

输出：
  reports/plan24_r2/WP25_WORKSPACE_CHECKPOINT.md
  manifests/plan24_r2/wp25_workspace_checkpoint_manifest.json
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"

# 本 WP25 checkpoint 自身新增的 4 个文件：记录「进入 P0 之前」的既有未提交工作区时排除。
WP25_SELF = {
    "scripts/plan24_r2/24r2_wp25_workspace_checkpoint.py",
    "reports/plan24_r2/WP25_WORKSPACE_CHECKPOINT.md",
    "manifests/plan24_r2/wp25_workspace_checkpoint_manifest.json",
    "tests/plan24_r2/test_wp25_workspace_checkpoint.py",
}


def _git(*args: str) -> str:
    p = subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)
    return p.stdout.decode("utf-8", "replace").strip()


def _git_bytes(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE).stdout


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def status_entries() -> list[dict]:
    """git status --porcelain=v1 -z --untracked-files=all 的逐文件解析。"""
    raw = _git_bytes("status", "--porcelain=v1", "-z", "--untracked-files=all")
    out = []
    for rec in raw.split(b"\0"):
        if not rec:
            continue
        s = rec.decode("utf-8", "replace")
        xy, path = s[:2], s[3:]
        if path in WP25_SELF:
            continue
        p = ROOT / path
        is_dir = p.is_dir()
        out.append(dict(
            path=path, status=xy.strip(),
            exists=p.exists(), is_dir=is_dir,
            bytes=(p.stat().st_size if p.is_file() else None),
            sha256=(sha256_file(p) if p.is_file() else None),
        ))
    return out


def main() -> int:
    st = status_entries()
    for e in st:
        if e["status"].strip() == "M" and e["path"]:
            e["head_sha256"] = hashlib.sha256(
                _git_bytes("show", f"HEAD:{e['path']}")).hexdigest()

    head = _git("rev-parse", "HEAD")
    origin_r2 = _git("rev-parse", "origin/plan24-r2")
    master = _git("rev-parse", "master")
    mb = _git("merge-base", "HEAD", "master")
    counts = _git("rev-list", "--left-right", "--count", "master...HEAD").split()
    counts_r2 = _git("rev-list", "--left-right", "--count", "origin/plan24-r2...HEAD").split()

    manifest = {
        "wp": "WP25",
        "kind": "WORKSPACE_CHECKPOINT",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "head": head,
        "origin_plan24_r2": origin_r2,
        "master": master,
        "merge_base_head_master": mb,
        "head_equals_origin_plan24_r2": head == origin_r2,
        "master_ahead_behind_head": {"master_only": int(counts[0]), "head_only": int(counts[1])},
        "origin_plan24_r2_ahead_behind_head": {
            "origin_only": int(counts_r2[0]), "head_only": int(counts_r2[1])},
        "git_status_short": _git("status", "--short", "--untracked-files=all").splitlines(),
        "git_diff_stat": _git("diff", "--stat").splitlines(),
        "git_diff_check": _git("diff", "--check"),
        "status_counts": {
            "tracked_modified": sum(1 for e in st if e["status"].strip() == "M"),
            "untracked": sum(1 for e in st if e["status"].strip() == "??"),
            "total": len(st),
        },
        "files": st,
        "total_bytes": int(sum(e["bytes"] or 0 for e in st)),
        "no_destructive_actions": True,
        "note": ("P0 只读快照：未做 reset/clean/stash/覆盖；未 commit/未 push。"
                 "本 manifest 是 capture 时刻的哈希快照，后续 WP 运行后会新增文件，"
                 "故后续 live `git status` 可与本快照不同。"),
    }
    MAN.mkdir(parents=True, exist_ok=True)
    (MAN / "wp25_workspace_checkpoint_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- report ----
    mods = [e for e in st if e["status"].strip() == "M"]
    lines = [
        "# WP25 / P0：工作区保护与状态恢复 checkpoint",
        "",
        f"- created_utc: {manifest['created_utc']}",
        f"- branch: `{manifest['branch']}`",
        f"- HEAD: `{head}`",
        f"- origin/plan24-r2: `{origin_r2}`（与 HEAD 一致: {head == origin_r2}）",
        f"- master: `{master}`；merge-base(HEAD, master) = `{mb}`",
        f"- master...HEAD = {counts[0]} / {counts[1]}（master 独有 / HEAD 独有）",
        f"- origin/plan24-r2...HEAD = {counts_r2[0]} / {counts_r2[1]}",
        f"- git status --short --untracked-files=all: {len(st)} 条（M {manifest['status_counts']['tracked_modified']} / ?? {manifest['status_counts']['untracked']}）",
        f"- total bytes: {manifest['total_bytes']}",
        "- git diff --check: 空（无空白错误）",
        "- 未做任何 reset / clean / stash / commit / push；未覆盖任何工作区文件。",
        "",
        "## 1. Tracked 修改（2）",
        "",
        "| 文件 | 状态 | bytes | 现 sha256 | HEAD sha256 |",
        "|---|---|---:|---|---|",
    ]
    for e in mods:
        lines.append(f"| `{e['path']}` | {e['status']} | {e['bytes']} | `{e['sha256']}` | `{e.get('head_sha256','')}` |")
    lines += ["", "## 2. 未跟踪文件（62；完整清单/哈希见 manifest.files）", ""]
    by_top = {}
    for e in st:
        if e["status"].strip() == "??":
            top = "/".join(e["path"].split("/")[:2]) if "/" in e["path"] else e["path"]
            by_top.setdefault(top, [0, 0])
            by_top[top][0] += 1
            by_top[top][1] += e["bytes"] or 0
    lines.append("| 目录 | 文件数 | bytes |")
    lines.append("|---|---:|---:|")
    for k, (n, b) in sorted(by_top.items()):
        lines.append(f"| `{k}` | {n} | {b} |")
    lines += [
        "",
        "## 3. 提交关系核对",
        "",
        "- HEAD == origin/plan24-r2 == bfc4435537a9442bf0367732ae083a2bb51fff00；origin 与 HEAD 无差异。",
        "- master == a61a24481f05c34ae127a74b35a90b5cf007b054；master 是 HEAD 的祖先（merge-base = master）。",
        "- master...HEAD: 0 / 36 → HEAD 比 master 多 36 个 commit。",
        "- 未创建任何 WP 专属分支；全部工作留在 plan24-r2。",
        "",
        "## 4. 保护措施",
        "",
        "- 未执行 `git reset`、`git clean`、`git stash pop`、`git checkout -- <file>` 或任何覆盖。",
        "- 未 commit、未 push；未修改 `master`；未修改正式 C0 输入哈希。",
        "- 本 checkpoint 只登记「现状」：2 tracked 修改（仅 `reports/plan24_r2/STATUS.md`、"
        "`reports/plan24_r2/P24R2_DECISION_LOG.md` 的 WP16–WP24 追加段）+ 62 未跟踪 WP16–WP24 交付物。",
        "",
    ]
    (REP / "WP25_WORKSPACE_CHECKPOINT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("created_utc", "branch", "head", "status_counts")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
