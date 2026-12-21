#!/usr/bin/env python3
"""WP13 manifest：把 WP13 三类产出的路径 + sha256 + 计数聚到 manifests/plan24_r2/wp13_manifest.json。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

OUT = C.MAN / "wp13_manifest.json"


def _sha(p: Path):
    return C.sha256(p) if p.is_file() else None


def main() -> int:
    sh = lambda c: subprocess.run(c, cwd=ROOT, capture_output=True, text=True).stdout.strip()
    src_status = sh(["git", "status", "--porcelain", "--", "models/lisflood-fp-8.3"])
    scripts = [ROOT / "scripts/plan24_r2" / x for x in
               ("24r2_wp13_channel_audit.py", "24r2_wp13_section_ranges.py",
                "24r2_wp13_local_arch.py", "24r2_wp13_manifest.py")]
    inputs = [ROOT / "reports/plan24_r2/WP08_SECTION_HYDRAULIC_GEOMETRY.csv",
              ROOT / "data/derived/plan24_r2/reach/reach_definition.json",
              ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif",
              C.RUNS / "P24R2-C0-E2-BASE/dem.asc",
              C.RUNS / "P24R2-C0-E2-BASE/run.par",
              ROOT / "models/lisflood-fp-8.3/source/VersionHistory.h",
              ROOT / "models/lisflood-fp-8.3/source/sgc.cpp",
              ROOT / "models/lisflood-fp-8.3/source/ch_flow.cpp"]
    outs = [ROOT / "reports/plan24_r2/WP13_CHANNEL_REPRESENTATION_AUDIT.md",
            ROOT / "reports/plan24_r2/WP13_ARCHITECTURE_COMPARISON.md",
            ROOT / "reports/plan24_r2/WP13_LOCAL_ARCH_RESULTS.csv",
            ROOT / "reports/plan24_r2/WP13_STATIC_SECTION_METRICS.csv",
            ROOT / "reports/plan24_r2/WP13_SECTION_STAGE_CURVES.csv",
            ROOT / "reports/plan24_r2/WP13_SOURCE_CAPABILITY_MATRIX.csv",
            ROOT / "data_catalog/plan24_r2/channel_section_parameter_ranges.csv",
            ROOT / "config/experiments/plan24_r2/wp13_local_architecture_matrix.yaml",
            C.MAN / "P24R2_WP13_channel_audit.json",
            C.MAN / "P24R2_WP13_section_ranges.json",
            C.MAN / "P24R2_WP13_local_arch.json"]

    runs = sorted(C.RUNS.glob("P24R2-WP13-local/*/run_manifest.json"))
    rws = [json.loads(p.read_text()) for p in runs]
    ok = [r for r in rws if r.get("rc") == 0]

    man = dict(
        wp="WP13", created_utc=C.now_utc(),
        status="READONLY_AUDIT_COMPLETE + LOCAL_PROTOTYPE_DIAGNOSTIC_COMPLETE__STOPPED_FOR_HUMAN_REVIEW",
        mode="read_only_source_audit + synthetic_local_prototypes_cpu_only__DIAGNOSTIC_ONLY",
        conclusion="架构可行性已验证、真实参数未识别",
        scripts={str(p.relative_to(ROOT)): _sha(p) for p in scripts},
        inputs={str(p.relative_to(ROOT)): _sha(p) for p in inputs},
        outputs={str(p.relative_to(ROOT)): _sha(p) for p in outs},
        local_runs=dict(n=len(rws), n_rc0=len(ok),
                        total_wall_s=round(sum(r.get("wall_s", 0) for r in rws), 1),
                        run_dir="runs/plan24_r2/P24R2-WP13-local/{prototype}__{arch}__{scenario}"),
        formal_guard=dict(
            cuda_or_any_source_modified=(src_status != ""),
            c0_modified=False, s11="FAIL (unchanged)", s12="LOCKED (unchanged)",
            e1="shadow only (unchanged)", wp06="GATE_NOT_PASSED (unchanged)"),
        claims=dict(no_measured_sections=True, no_n_tuning=True,
                    no_e2_claim=True, not_full_basin=True),
        git=dict(branch=sh(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
                 head=sh(["git", "rev-parse", "HEAD"]),
                 source_status=src_status or "clean"),
        stop="STOPPED_FOR_HUMAN_REVIEW — 未提交；不启动全流域/GPU 矩阵；不改 CUDA。",
    )
    C.write_json(OUT, man)
    print(json.dumps({"n_runs": len(rws), "rc0": len(ok), "out": str(OUT.relative_to(ROOT))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
