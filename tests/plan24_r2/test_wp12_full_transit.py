"""WP12 full-transit ensemble regression tests (read-only, no solver)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = C.REP
MAN = C.MAN


def _need(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"missing {p}")


def _metrics():
    return json.loads((REP / "WP12_MEMBER_METRICS.json").read_text())


def test_wp12_deliverables_exist():
    _need(REP / "WP12_UNGAUGED_INFLOW_ENSEMBLE.md", REP / "WP12_FULL_TRANSIT_SENSITIVITY.md",
          ROOT / "config/experiments/plan24_r2/wp12_inflow_matrix.yaml",
          MAN / "wp12_manifest.json",
          REP / "WP12_MEMBER_SUMMARY.csv", REP / "WP12_TRANSIT_SENSITIVITY.csv",
          REP / "WP12_SINGLE_FACTOR_COMPARISON.csv", REP / "WP12_BOUNDARY_LEDGER.csv",
          REP / "WP12_ENSEMBLE_SPREAD.csv")


def test_wp12_members_and_families():
    m = _metrics()
    assert len(m) == 20
    names = {x["member"] for x in m}
    assert {"A_CN60_k5", "A_CN65_k9", "A_CN75_k14", "A_ERA5_CN65_k9",
            "B_alpha0.7", "B_alpha1.0"} <= names
    assert sum(1 for x in m if x["member"].startswith("A_CN")) == 9
    assert sum(1 for x in m if x["member"].startswith("P_")) == 5
    assert sum(1 for x in m if x["member"].startswith("C")) == 3
    # structural 12 members anchored at 48h = 206 (perturbations are allowed to shift it slightly)
    struct = [x for x in m if x["member"].startswith(("A_", "B_"))]
    assert len(struct) == 12
    assert all(abs(x["boundary_ledger"]["upstream_at_48h_m3s"] - 206.0) < 1e-6 for x in struct)
    # no east P / no east rainfall added
    assert all(x["boundary_ledger"]["east_boundary_volume_m3"] == 0 for x in m)
    assert all(x["boundary_ledger"]["east_rainfall_added"] == 0 for x in m)


def test_wp12_b_alpha1_identity_and_boundary_ledger():
    m = {x["member"]: x for x in _metrics()}
    note = json.loads((C.RUNS / "P24R2-WP12-B_alpha1.0/identity_note.json").read_text())
    assert note["identical_to_C0_upstream"] is True
    # boundary ledger says no double counting and a bdy sha per member
    assert m["B_alpha1.0"]["boundary_ledger"]["bdy_upstream_block_sha256"] == \
        note["upstream_bdy_sha256"]
    # boundary volume accounting positive
    for k in ("upstream_volume_m3", "zuojiang_volume_m3", "rain_volume_m3"):
        assert all(x["boundary_ledger"][k] > 0 for x in m.values())


def test_wp12_emass_and_summary_fields():
    m = _metrics()
    em = [x["eval_emass"] for x in m]
    assert min(em) > 0.0024 and max(em) < 0.0027
    assert not any(x["eval_emass_pass"] for x in m)   # gate not claimed PASS
    s = pd.read_csv(REP / "WP12_MEMBER_SUMMARY.csv")
    assert len(s) == 20
    assert s.family.nunique() == 4
    assert (s.total_peak_m3s > 4000).all()


def test_wp12_transit_and_single_factor():
    t = pd.read_csv(REP / "WP12_TRANSIT_SENSITIVITY.csv")
    assert len(t) == 20
    assert (t.peak_lag_h > 0).all()
    sf = pd.read_csv(REP / "WP12_SINGLE_FACTOR_COMPARISON.csv")
    assert len(sf) == 8   # 5 single factor + 3 combos
    assert sf.d_peak_pct.abs().max() < 50
    # HOO candidates all retained (40) for all members
    m = _metrics()
    assert {x["n_hoo_candidates"] for x in m} == {40}
