"""WP56 生产准入审查与不变量测试。"""
import json
import subprocess
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_wp56_production_not_approved_and_manifest_valid():
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import WP_DEPENDENCIES, TERMINAL_WP_STATUSES, validate_manifest_fields
    m = json.loads((ROOT / "manifests/plan24_r2/wp56_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["production_candidate"] is False and m["auto_promoted"] is False
    assert m["independent_validation"] == 0
    m55 = json.loads((ROOT / "manifests/plan24_r2/wp55_manifest.json").read_text())
    assert m55["completion_status"] in TERMINAL_WP_STATUSES
    assert WP_DEPENDENCIES["WP56"] == ["WP55"]


def test_eight_review_axes_all_not_approved():
    r = pd.read_csv(ROOT / "reports/plan24_r2/WP56_PRODUCTION_CANDIDATE_ASSESSMENT_RESULTS.csv")
    p = r[r.record_type == "PRODUCTION_REVIEW_ITEM"]
    assert len(p) == 8
    assert (~p.verdict.astype(str).str.startswith("APPROVED")).all()


def test_formal_git_cuda_c0_invariants_still_hold():
    """Stable protected invariants (WP71 repair).

    The old version pinned the then-current HEAD to a fixed historical sha (e9f0685).
    That HEAD-equality assertion expired after the next commits (cb27440, 8ad5a66).
    WP71 replaces it with cross-commit invariants: master baseline, required ancestry,
    C0 hashes, formal CUDA binary hash, official scorer hashes, gate state, protected
    diff. HEAD is intentionally not pinned.
    """
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.governance_invariants import check_current_repo
    res = check_current_repo()
    assert res["ok"], res["violations"]
