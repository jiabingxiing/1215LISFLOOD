#!/usr/bin/env python3
"""WP14 manifest：汇总 WP14 输出路径 + sha256 + 计数。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

OUT = C.MAN / "wp14_manifest.json"


def _sha(p: Path):
    return C.sha256(p) if p.is_file() else None


def main() -> int:
    sh = lambda c: subprocess.run(c, cwd=ROOT, capture_output=True, text=True).stdout.strip()
    scripts = [ROOT / "scripts/plan24_r2" / x for x in
               ("24r2_wp14_closure_audit.py", "24r2_wp14_manifest.py")]
    outs = [ROOT / "reports/plan24_r2/WP14_EFFECTIVE_RESISTANCE_CLOSURE.md",
            ROOT / "reports/plan24_r2/WP14_ROTATION_AND_DISSIPATION_AUDIT.md",
            ROOT / "reports/plan24_r2/WP14_FINE_CONVERGENCE.csv",
            ROOT / "reports/plan24_r2/WP14_PATTERN_FAMILY_SPLIT.csv",
            ROOT / "config/experiments/plan24_r2/wp14_closure_matrix.yaml",
            C.MAN / "P24R2_WP14_closure_audit.json",
            C.MAN / "P24R2_WP14_discritisation_audit.json"]
    conv = list((C.RUNS / "P24R2-WP14-convergence").glob("*/run_manifest.json"))

    man = dict(
        wp="WP14", created_utc=C.now_utc(),
        status="OFFLINE_CLOSURE_AUDIT_COMPLETE__DIAGNOSTIC_ONLY__STOPPED_FOR_HUMAN_REVIEW",
        mode="offline_math_audit_plus_5m_convergence_gpu_diagnostic_only",
        scripts={str(p.relative_to(ROOT)): _sha(p) for p in scripts},
        outputs={str(p.relative_to(ROOT)): _sha(p) for p in outs},
        fine_convergence_runs=len(conv),
        formal_guard=dict(cuda_or_any_source_modified=(sh(
            ["git", "status", "--porcelain", "--", "models/lisflood-fp-8.3"]) != ""),
            e2_unchanged=True, s11="FAIL (unchanged)", s12="LOCKED (unchanged)",
            e1="shadow only (unchanged)", wp06="GATE_NOT_PASSED (unchanged)"),
        claims=dict(no_cuda_edit=True, not_production=True,
                    p1_p4_unchanged=True, t50_raw_and_interp_reported=True),
        git=dict(branch=sh(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
                 head=sh(["git", "rev-parse", "HEAD"])),
        stop="STOPPED_FOR_HUMAN_REVIEW — 未提交；离线结论不得当作 E2 改善。",
    )
    C.write_json(OUT, man)
    print(json.dumps({"n_conv": len(conv), "out": str(OUT.relative_to(ROOT))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
