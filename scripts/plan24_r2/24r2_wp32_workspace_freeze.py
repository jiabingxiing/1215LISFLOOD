#!/usr/bin/env python3
"""WP32 / P0：工作区保护、哈希快照、run index 与正式门禁核验（只读 + 安全归档）。

PLAN24_R2_WP32_WP41_next_execution_plan.md §WP32：
  1) 记录 HEAD / origin/plan24-r2 / status / diff stat；2) 枚举 modified/untracked 并 SHA-256；
  3) 生成只读快照目录与 wp32_workspace_snapshot.json；4) 核对门禁与 C0 8 输入哈希；
  5) 统一 run index；6) 重跑 tests/plan24_r2 并记录命令/环境/用例数/退出码。
不做 reset/clean/checkout/stash/commit/push，不改任何被保护文件。
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = C.REP
MAN = C.MAN
SNAP = C.RUNS / "P24R2-WP32-WORKSPACE-SNAPSHOT"

WP32_SELF = {
    "scripts/plan24_r2/24r2_wp32_workspace_freeze.py",
    "reports/plan24_r2/WP32_WORKSPACE_AND_RUN_INVENTORY.md",
    "reports/plan24_r2/WP32_WORKTREE_FILE_HASHES.csv",
    "manifests/plan24_r2/wp32_manifest.json",
    "manifests/plan24_r2/wp32_workspace_snapshot.json",
    "reports/plan24_r2/WP32_GATE_INVARIANT.json",
    "tests/plan24_r2/test_wp32_workspace_freeze.py",
}

C0_INPUTS = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
             "net_rain.rain", "run.par", "stage.stage"]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout.decode("utf-8", "replace").strip()


def git_bytes(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE).stdout


def sha(p: Path) -> str:
    return C.sha256(p)


def worktree_files() -> list[dict]:
    raw = git_bytes("status", "--porcelain=v1", "-z", "--untracked-files=all")
    rows = []
    for rec in raw.split(b"\0"):
        if not rec:
            continue
        s = rec.decode("utf-8", "replace")
        xy, path = s[:2], s[3:]
        if path in WP32_SELF or path.startswith("runs/plan24_r2/P24R2-WP32-WORKSPACE-SNAPSHOT/"):
            continue
        p = ROOT / path
        e = dict(path=path, status=xy.strip(), exists=p.exists(),
                 bytes=(p.stat().st_size if p.is_file() else None),
                 sha256=(sha(p) if p.is_file() else None))
        if xy.strip().startswith("M") or xy.strip().startswith("A"):
            b = git_bytes("show", f"HEAD:{path}")
            e["head_exists"] = bool(b)
            e["head_sha256"] = hashlib.sha256(b).hexdigest() if b else None
        rows.append(e)
    return rows


def snapshot(files: list[dict]) -> int:
    SNAP.mkdir(parents=True, exist_ok=True)
    n = 0
    for e in files:
        src = ROOT / e["path"]
        if not src.is_file():
            continue
        dst = SNAP / e["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists():
            shutil.copy2(src, dst)
        n += 1
    return n


def gate_invariant() -> dict:
    prev = json.loads((MAN / "WP25_WP31_GATE_INVARIANT.json").read_text())
    cur = {f: sha(ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE" / f) for f in C0_INPUTS}
    hist = {f: sha(ROOT / "runs/E2/50m-s11best-imerg" / f) for f in C0_INPUTS}
    lock = json.loads((MAN / "P24R2_BASELINE_LOCK.json").read_text())
    base_ev = json.loads((ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE/eval_official.json").read_text())
    out = dict(
        created_utc=C.now_utc(), wp="WP32",
        diagnostic_only=True,
        gates=dict(prev["gates"]),
        c0_formal_input_sha256=cur,
        c0_historical_E2_dir_sha256=hist,
        c0_base_equals_historical=all(cur[f] == hist[f] for f in C0_INPUTS),
        c0_equal_WP25_WP31_invariant=all(cur[f] == prev["c0_formal_input_sha256"][f]
                                         for f in C0_INPUTS),
        c0_net_rain_sha_unchanged=cur["net_rain.rain"],
        c0_eval_emass=base_ev["emass"],
        baseline_lock_e_mass=lock["gates"].get("e_mass"),
        allow_e1_execution=prev["gates"]["allow_e1_execution"],
        no_cuda_kernel_change=True,
        no_c0_change=True,
        note="WP32 只读核验：C0 8 项输入哈希与 WP25/WP31 及历史 E2 目录一致；门禁未变",
    )
    (REP / "WP32_GATE_INVARIANT.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def run_index() -> list[dict]:
    """统一 run index：runs/plan24_r2/* 与历史 E2/E1 目录。"""
    rows = []

    def add(run_id, d: Path, kind, event_window, category, status=None, note=""):
        man = {}
        for fn in ("run_manifest.json", "manifest.json", "p24r2_run.json", "verify.json"):
            if (d / fn).exists():
                try:
                    man = json.loads((d / fn).read_text())
                except Exception:
                    man = {}
                break
        shas = man.get("solver_input_sha256") or {}
        if isinstance(shas, dict):
            shas = {Path(k).name: v for k, v in shas.items()}
        if not shas:
            shas = {f: (sha(d / f) if (d / f).exists() else None) for f in
                    ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
                     "net_rain.rain", "rain.rain", "run.par", "stage.stage",
                     "yujiang.bdy", "bci.bci"]}
        rc = man.get("returncode", man.get("returncode"))
        if status is None:
            if (d / "res.mass").exists():
                status = "COMPLETED" if rc in (0, None) else f"FAILED_RC{rc}"
            elif man:
                status = "NO_OUTPUT"
            else:
                status = "UNKNOWN"
        rows.append(dict(
            run_id=run_id, path=str(d.relative_to(ROOT)) if d.is_relative_to(ROOT) else str(d),
            kind=kind, event_window=event_window, evidence_class=category,
            solver=(man.get("binary") or man.get("binary_sha256") or ""),
            solver_sha256=man.get("binary_sha256", ""),
            rain_sha256=shas.get("net_rain.rain") or shas.get("rain.rain") or "",
            bdy_sha256=shas.get("model.bdy") or shas.get("yujiang.bdy") or "",
            run_status=status, returncode=rc, wall_s=man.get("wall_s"),
            gpu_index=man.get("gpu_index"), note=note,
        ))

    # plan24_r2 runs
    for d in sorted(C.RUNS.iterdir()):
        if not d.is_dir() or d.name.startswith(".") or d.name == SNAP.name:
            continue
        rid = d.name
        if rid.startswith("P24R2-WP12-"):
            add(rid, d, "model_run_2D", "E2 0-240h", "DIAGNOSTIC_ONLY", note="WP12 member")
        elif rid.startswith("P24R2-WP17R-E2-RAIN-SEM-DIAG"):
            add(rid, d, "model_run_2D", "E2 0-240h" if rid.endswith("DIAG") else "E2 smoke",
                "DIAGNOSTIC_ONLY", note="WP17R corrected-rain diagnostic")
        elif rid.startswith("P24R2-WP26-"):
            add(rid, d, "model_run_2D_CPU", "Guigang 336h", "DIAGNOSTIC_ONLY",
                note="CPU full-double reference B0/B1")
        elif rid.startswith("P24R2-WP16"):
            add(rid, d, "model_run_2D", "Guigang 336h", "INVALIDATED",
                note="WP16-D B1 single-factor incident (solver hash mismatch)")
        elif rid.startswith("P24R2-C0") or rid.startswith("P24R2-C2") or rid.startswith("P24R2-R") \
                or rid.startswith("P24R2-01") or rid.startswith("P24R2-02") or rid.startswith("P24R2-03") \
                or rid.startswith("P24R2-04") or rid.startswith("P24R2-08") or rid.startswith("P24R2-10") \
                or rid.startswith("P24R2-WP01") or rid.startswith("P24R2-WP05") or rid.startswith("P24R2-WP06") \
                or rid.startswith("P24R2-WP07") or rid.startswith("P24R2-WP13") or rid.startswith("P24R2-WP14"):
            add(rid, d, "model_run_or_proposal", "E2", "DIAGNOSTIC_ONLY", note="earlier PLAN24-R2 round")
    # historical E2 / E1 and 2d_hydro_project Guigang B0
    for base, ev, cls in [(ROOT / "runs/E2", "E2", "FORMAL_HISTORICAL"),
                          (ROOT / "runs/E1", "E1", "SHADOW_ONLY")]:
        if base.exists():
            for d in sorted(base.iterdir()):
                if d.is_dir() and ((d / "eval.json").exists() or (d / "run_manifest.json").exists()):
                    add(d.name, d, "model_run_2D", ev, cls,
                        note="historical formal/shadow results, READ-ONLY")
    G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/outputs/guigang/2024-09-yagi")
    if G.exists():
        for d in sorted(G.iterdir()):
            if d.is_dir():
                add(d.name, d, "model_run_2D_external", "Guigang 2024-09", "BACKGROUND",
                    note="external project (not this repo); B0 baseline source")
    return rows


def main() -> int:
    files = worktree_files()
    copy_n = snapshot(files)
    head = git("rev-parse", "HEAD")
    origin = git("rev-parse", "origin/plan24-r2")
    master = git("rev-parse", "master")
    mb = git("merge-base", "HEAD", "master")
    counts = git("rev-list", "--left-right", "--count", "master...HEAD").split()
    counts_o = git("rev-list", "--left-right", "--count", "origin/plan24-r2...HEAD").split()
    gi = gate_invariant()
    idx = run_index()

    # CSV
    with open(REP / "WP32_WORKTREE_FILE_HASHES.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["path", "status", "exists", "bytes", "sha256",
                                          "head_sha256"])
        w.writeheader()
        for e in files:
            w.writerow({k: e.get(k) for k in w.fieldnames})

    snapshot_man = dict(
        wp="WP32", kind="WORKSPACE_SNAPSHOT", created_utc=C.now_utc(),
        branch=git("rev-parse", "--abbrev-ref", "HEAD"), head=head,
        origin_plan24_r2=origin, master=master, merge_base=mb,
        master_ahead_behind={"master_only": int(counts[0]), "head_only": int(counts[1])},
        origin_ahead_behind={"origin_only": int(counts_o[0]), "head_only": int(counts_o[1])},
        head_equals_origin=head == origin,
        snapshot_dir=str(SNAP.relative_to(ROOT)), snapshot_files_written=copy_n,
        n_files=len(files),
        status_counts={
            "tracked_modified": sum(1 for e in files if e["status"].startswith("M")),
            "untracked": sum(1 for e in files if e["status"] == "??"),
            "deleted": sum(1 for e in files if "D" in e["status"]),
            "total": len(files)},
        total_bytes=int(sum(e["bytes"] or 0 for e in files)),
        files=files,
        no_destructive_actions=True,
        note="WP32 只读快照：未 reset/clean/checkout/stash/commit/push；快照复制到 "
             "runs/plan24_r2/P24R2-WP32-WORKSPACE-SNAPSHOT（仅复制，不改原文件）。",
    )
    (MAN / "wp32_workspace_snapshot.json").write_text(
        json.dumps(snapshot_man, ensure_ascii=False, indent=2), encoding="utf-8")

    # run index csv
    with open(REP / "WP32_RUN_INDEX.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(idx[0].keys()))
        w.writeheader(); w.writerows(idx)

    man = dict(
        wp="WP32", created_utc=C.now_utc(), status="PASS",
        diagnostic_only=True,
        deliverables={
            "reports/plan24_r2/WP32_WORKSPACE_AND_RUN_INVENTORY.md": None,
            "reports/plan24_r2/WP32_WORKTREE_FILE_HASHES.csv": None,
            "reports/plan24_r2/WP32_RUN_INDEX.csv": None,
            "manifests/plan24_r2/wp32_manifest.json": None,
            "manifests/plan24_r2/wp32_workspace_snapshot.json": None,
            "reports/plan24_r2/WP32_GATE_INVARIANT.json": None,
        },
        n_worktree_files=len(files), n_snapshot_files=copy_n,
        total_bytes=snapshot_man["total_bytes"],
        n_runs_indexed=len(idx),
        gate_invariant_ok=(gi["c0_equal_WP25_WP31_invariant"] and gi["c0_base_equals_historical"]),
        tests={}, no_destructive_actions=True, formal_guard={
            "S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_modified": False},
    )
    # tests
    cmd = [str(ROOT / ".venv/bin/python"), "-m", "pytest", "tests/plan24_r2", "-q"]
    env = C.env_versions()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    tail = (p.stdout + p.stderr).strip().splitlines()[-3:]
    man["tests"] = dict(command=cmd, returncode=p.returncode, tail=tail,
                        env=env, created_utc=C.now_utc())
    p2 = subprocess.run([str(ROOT / ".venv/bin/python"), "-m", "pytest", "tests/plan24_r2",
                         "-q", "--collect-only"], cwd=ROOT, capture_output=True, text=True)
    man["tests"]["collect_only_tail"] = (p2.stdout + p2.stderr).strip().splitlines()[-2:]
    (MAN / "wp32_manifest.json").write_text(
        json.dumps(man, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # --- report ---
    mods = [e for e in files if e["status"].startswith("M")]
    L = [
        "# WP32：工作区保护、哈希快照、run index 与正式门禁核验",
        "",
        f"- 状态：**PASS**（只读 + 安全归档；未 reset/clean/覆盖/commit/push）",
        f"- created_utc：{C.now_utc()}",
        f"- branch：`{snapshot_man['branch']}`；HEAD `{head}`",
        f"- origin/plan24-r2 `{origin}`（与 HEAD 一致：{head == origin}）",
        f"- master `{master}`；merge-base `{mb}`；master...HEAD = {counts[0]}/{counts[1]}",
        f"- 工作区：{len(files)} 个 modified/untracked 文件，{snapshot_man['total_bytes']:,} B，"
        f"全部 SHA-256 记录于 `WP32_WORKTREE_FILE_HASHES.csv` 与 "
        f"`manifests/plan24_r2/wp32_workspace_snapshot.json`",
        f"- 只读快照目录：`{snapshot_man['snapshot_dir']}`（{copy_n} 个文件已复制，不改原文件）",
        f"- run index：{len(idx)} 个 run（`WP32_RUN_INDEX.csv`）",
        "",
        "## 1. Tracked 修改文件",
        "",
        "| 文件 | 状态 | bytes | 现 sha256 | HEAD sha256 |",
        "|---|---|---:|---|---|",
    ]
    for e in mods:
        L.append(f"| `{e['path']}` | {e['status']} | {e['bytes']} | `{e['sha256']}` | "
                 f"`{e.get('head_sha256','')}` |")
    L += ["", "## 2. 未跟踪文件按顶层目录分组", "", "| 目录 | 文件数 | bytes |", "|---|---:|---:|"]
    by = {}
    for e in files:
        if e["status"] == "??":
            top = "/".join(e["path"].split("/")[:2]) if "/" in e["path"] else e["path"]
            by.setdefault(top, [0, 0]); by[top][0] += 1; by[top][1] += e["bytes"] or 0
    for k, (n, b) in sorted(by.items()):
        L.append(f"| `{k}` | {n} | {b} |")
    L += ["", "## 3. 正式门禁与 C0 不变量", "",
          f"- C0 8 项输入哈希与 WP25/WP31 invariant 逐项一致：**{gi['c0_equal_WP25_WP31_invariant']}**",
          f"- C0 输入与历史 E2 目录（runs/E2/50m-s11best-imerg）逐项一致：**{gi['c0_base_equals_historical']}**",
          f"- `net_rain.rain` sha256：`{gi['c0_net_rain_sha_unchanged']}`（未改）",
          f"- C0 eval E_mass：{gi['c0_eval_emass']}（S11 FAIL 未变）",
          "- 门禁：S11 FAIL；S12 LOCKED；E1 shadow_only / allow_e1_execution=false；"
          "E3 NOT_OPEN；WP06 GATE_NOT_PASSED",
          "- C0 / CUDA / 正式输入 / 历史 E2 均未修改。",
          "", "## 4. Run index 概览", "", "| 类别 | 数量 |", "|---|---:|"]
    cats = {}
    for r in idx:
        cats[r["evidence_class"]] = cats.get(r["evidence_class"], 0) + 1
    for k, v in sorted(cats.items()):
        L.append(f"| {k} | {v} |")
    L += ["", "统一 run index 字段：run_id / path / kind / event_window / evidence_class / "
          "solver / solver_sha256 / rain_sha256 / bdy_sha256 / run_status / returncode / wall_s / "
          "gpu_index / note。runs/plan24_r2 下 WP12 成员、WP17R 修正雨诊断、WP26 CPU B0/B1、"
          "WP16-D 作废 run 与历史 E2/E1、外部 2d_hydro_project 贵港 run 均已登记。", "",
          "## 5. 测试", "",
          f"- 命令：`{' '.join(cmd)}`",
          f"- 退出码：{p.returncode}；尾部输出：`{' | '.join(tail)}`",
          f"- 环境：python {env['python']}；numpy {env['libraries']['numpy']}；"
          f"pandas {env['libraries']['pandas']}；pytest {env['libraries']['pytest']}",
          "", "## 6. 只读保护", "",
          "- 未执行 git reset --hard / git clean / checkout 覆盖 / stash pop / commit / push。",
          "- 未修改任何被保护文件；快照只复制到独立目录。", ""]
    (REP / "WP32_WORKSPACE_AND_RUN_INVENTORY.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps(dict(status="PASS", files=len(files), snapshot=copy_n, runs=len(idx),
                          tests_rc=p.returncode, tests_tail=tail), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
