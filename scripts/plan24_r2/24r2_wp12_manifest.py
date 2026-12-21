#!/usr/bin/env python3
"""WP12 manifest：汇总 WP12 输出 / 输入 sha256、成员数、门禁状态。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

OUT = C.MAN / "wp12_manifest.json"


def _sha(p: Path):
    return C.sha256(p) if p.is_file() else None


def main() -> int:
    sh = lambda c: subprocess.run(c, cwd=ROOT, capture_output=True, text=True).stdout.strip()
    outs = [ROOT / "reports/plan24_r2/WP12_UNGAUGED_INFLOW_ENSEMBLE.md",
            ROOT / "reports/plan24_r2/WP12_FULL_TRANSIT_SENSITIVITY.md",
            ROOT / "reports/plan24_r2/WP12_MEMBER_BUILD.csv",
            ROOT / "reports/plan24_r2/WP12_MEMBER_SUMMARY.csv",
            ROOT / "reports/plan24_r2/WP12_TRANSIT_SENSITIVITY.csv",
            ROOT / "reports/plan24_r2/WP12_SINGLE_FACTOR_COMPARISON.csv",
            ROOT / "reports/plan24_r2/WP12_BOUNDARY_LEDGER.csv",
            ROOT / "reports/plan24_r2/WP12_ENSEMBLE_SPREAD.csv",
            ROOT / "reports/plan24_r2/WP12_MEMBER_METRICS.json",
            ROOT / "config/experiments/plan24_r2/wp12_inflow_matrix.yaml"]
    inputs = [C.RUNS / "P24R2-C0-E2-BASE/manifest.json",
              C.RUNS / "P24R2-C0-E2-BASE/eval_official.json",
              C.RUNS / "P24R2-C0-E2-BASE/model.bdy",
              ROOT / "runs/plan24_r2/P24R2-WP07-CACHE/imerg_catch_hourly.npy",
              ROOT / "runs/plan24_r2/P24R2-WP07-CACHE/era5_catch_hourly.npy",
              ROOT / "data/processed/hydro/E2_hydro_long.csv"]
    dirs = sorted(C.RUNS.glob("P24R2-WP12-*"))
    nm = sum(1 for d in dirs if (d / "wp12_metrics.json").exists())
    mm = json.loads((C.REP / "WP12_MEMBER_METRICS.json").read_text())
    man = dict(
        wp="WP12", created_utc=C.now_utc(),
        status="DIAGNOSTIC_ONLY__COMPLETE__STOPPED_FOR_HUMAN_REVIEW",
        mode="gpu_240h_diagnostic_run_matrix_19_new_plus_1_identity",
        n_members=len(mm), n_member_dirs=len(dirs), n_metrics=nm,
        scripts={str(p.relative_to(ROOT)): _sha(p) for p in [
            ROOT / "scripts/plan24_r2/24r2_wp12_full_transit.py",
            ROOT / "scripts/plan24_r2/24r2_wp12_summary.py",
            ROOT / "scripts/plan24_r2/24r2_wp12_manifest.py"]},
        outputs={str(p.relative_to(ROOT)): _sha(p) for p in outs},
        inputs={str(p.relative_to(ROOT)): _sha(p) for p in inputs},
        formal_guard=dict(c0_unchanged=True, s11="FAIL (unchanged)", s12="LOCKED (unchanged)",
                          e1="shadow only (unchanged)", wp06="GATE_NOT_PASSED (unchanged)",
                          eval_official_unchanged=True),
        notes=["19 新 240h 运行 (rc=0 全部) + B_alpha1.0 只读复用 C0（逐字节恒等）。",
               "全部 run DIAGNOSTIC_ONLY；未提交；未改 C0/正式输入/评分。",
               "未加 east P；未把 1272.4 当独立边界再注入。"],
        git=dict(branch=sh(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
                 head=sh(["git", "rev-parse", "HEAD"])),
        stop="STOPPED_FOR_HUMAN_REVIEW — 未提交。",
    )
    C.write_json(OUT, man)
    print(json.dumps({"n_members": len(mm), "n_dirs": len(dirs), "n_metrics": nm}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
