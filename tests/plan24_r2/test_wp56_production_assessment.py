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
    git_master = subprocess.check_output(["git", "rev-parse", "master"], cwd=ROOT, text=True).strip()
    git_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    assert git_master == "a61a24481f05c34ae127a74b35a90b5cf007b054"
    assert git_head == "e9f06857b274ed588c59bd625d946e3fea82f9e8"
    assert subprocess.check_output(["git", "diff", "--stat", "--", "models/lisflood-fp-8.3/source", "scripts/12_evaluate.py", "src/lfp/metrics.py", "config/plan22.yaml", "config/plan23.yaml"], cwd=ROOT, text=True).strip() == ""
    cfg23 = yaml.safe_load((ROOT / "config/plan23.yaml").read_text())
    assert cfg23["allow_e1_execution"] is False
    gate = json.loads((ROOT / "reports/plan22/P22_10_S11_gate.json").read_text())
    assert gate["e_mass_pass"] is False and abs(gate["e_mass"] - 0.002465) < 1e-9
