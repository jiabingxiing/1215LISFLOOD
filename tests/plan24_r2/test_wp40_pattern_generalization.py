"""WP40 tests (read-only): full positive n grid & strict family split."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"


def test_manifest_and_cuda_untouched():
    m = json.loads((MAN / "wp40_manifest.json").read_text())
    assert m["status"] == "PASS_OFFLINE_DIAGNOSTIC"
    b = m["branch_status"]
    assert b["m2_hydrodynamic_holdout"] == "NOT_PASSED_MATH_ONLY"
    assert b["m3"] == "NOT_FULLY_SOLVED" and b["m4"] == "NOT_FULLY_SOLVED"
    assert b["cuda"] == "NOT_MODIFIED"
    assert b["new_holdout_claim"] is False
    assert m["n_runs"] == len(m["n_grid"]) * m["scenarios"]
    for p in m["deliverables"]:
        assert (ROOT / p).exists(), p


def test_full_grid_csv_and_t50_columns():
    m = json.loads((MAN / "wp40_manifest.json").read_text())
    d = pd.read_csv(REP / "WP40_FULL_N_GRID_CONVERGENCE.csv", encoding="utf-8-sig")
    assert len(d) == m["n_runs"]
    assert d.scenario.nunique() == m["scenarios"]
    assert sorted(d.n.unique()) == sorted(m["n_grid"])
    assert (d.n > 0).all()
    for col in ("Q_out", "Q_rel_err", "h_rmse_m", "Q_imbalance", "steady",
                "t50_s", "t50_snap_s", "P1", "P2", "P3", "P4", "PASS", "wall_s", "rc"):
        assert col in d.columns, col
    assert d["t50_s"].notna().any() and d["t50_snap_s"].notna().any()
    # PASS equals conjunction of P1-P4
    assert (d.PASS == (d.P1 & d.P2 & d.P3 & d.P4)).all()


def test_family_split_strict_no_leakage():
    y = yaml.safe_load((CFG / "WP40_FAMILY_SPLIT.yaml").read_text(encoding="utf-8"))
    tr, va, ho = y["split"]["train"], y["split"]["validation"], y["split"]["holdout"]
    assert not (set(tr) & set(va)) and not (set(tr) & set(ho)) and not (set(va) & set(ho))
    # all angles in one split (validation); SER in holdout
    assert "OBLIQUE_STRIPE" in va and "SERIES_STRIPE" in ho
    fam = y["families"]
    assert len(fam["OBLIQUE_STRIPE"]) == 7
    assert "NOT_AVAILABLE" in str(y["not_available"]["MIXED_ORIENTATION"])
    # P1-P4 unchanged and t50 both columns noted
    assert "P1" in str(y["criteria"]) and "t50" in str(y["criteria"])


def test_comparison_and_report_verdict():
    v = pd.read_csv(REP / "WP40_M0_M2_M3_M4_COMPARISON.csv", encoding="utf-8-sig")
    assert len(v) == 19
    assert v.scenario.nunique() == 19
    allowed = {"PASS_SCALAR_ORACLE", "FAIL_MODEL_FORM", "SEARCH_RANGE_INSUFFICIENT",
               "NO_CONVERGENCE_COARSE", "NO_CONVERGENCE_FINE", "INVALID_REFERENCE"}
    assert set(v.status) <= allowed
    txt = (REP / "WP40_PATTERN_FAMILY_GENERALIZATION.md").read_text(encoding="utf-8")
    assert "未改 CUDA" in txt or "不改 CUDA" in txt
    assert "NOT_AVAILABLE" in txt and "MIXED_ORIENTATION" in txt
    assert "M3" in txt and "NOT_FULLY_SOLVED" in txt
