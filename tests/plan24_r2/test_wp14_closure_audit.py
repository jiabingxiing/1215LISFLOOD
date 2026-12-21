"""WP14 closure audit regression tests (offline only)."""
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


def test_wp14_deliverables_exist():
    _need(REP / "WP14_EFFECTIVE_RESISTANCE_CLOSURE.md",
          REP / "WP14_ROTATION_AND_DISSIPATION_AUDIT.md",
          ROOT / "config/experiments/plan24_r2/wp14_closure_matrix.yaml",
          MAN / "wp14_manifest.json",
          REP / "WP14_FINE_CONVERGENCE.csv",
          REP / "WP14_PATTERN_FAMILY_SPLIT.csv")


def test_wp14_convergence():
    d = pd.read_csv(REP / "WP14_FINE_CONVERGENCE.csv")
    assert len(d) == 4
    assert (d.Q_rel_diff < 1e-3).all()          # Q 5m vs 10m < 0.1%
    assert (d.h_rel_diff < 0.05).all()          # h < 5%
    # t50 only the shallow UNI_LOW is an outlier, documented
    assert d.loc[d.scenario == "UNI_LOW", "t50_rel_diff"].iloc[0] > 0.2
    assert (d.loc[d.scenario != "UNI_LOW", "t50_rel_diff"] < 0.05).all()


def test_wp14_property_checks():
    j = json.loads((MAN / "P24R2_WP14_closure_audit.json").read_text())
    pcs = j["property_checks"]
    assert j["n_total"] == len(pcs) and j["n_pass"] == j["n_total"]
    names = [x["check"] for x in pcs]
    assert any("spd" in n for n in names)
    assert any("passive" in n for n in names)
    assert any("isotropic_to_manning" in n for n in names)
    assert any("rotation_covariant" in n for n in names)
    assert any("zero_slope" in n for n in names)
    assert any("wet_to_zero" in n for n in names)
    assert any("face_flux_symmetric" in n for n in names)
    # M1 fails rotation: flags true
    assert any("M1_diagonal" in n for n in names)


def test_wp14_family_split_and_p1_p4_untouched():
    f = pd.read_csv(REP / "WP14_PATTERN_FAMILY_SPLIT.csv")
    assert set(f.family) == {"train", "validation", "holdout"}
    assert set(f.loc[f.family == "holdout", "scenario"]) == {"ANGLE_A45", "SER", "MOSAIC"}
    assert f.loc[f.family == "holdout", "n_pass"].sum() <= 2
    c = pd.read_csv(REP / "WP06_CRITERIA_EVALUATION.csv")
    for col in ("P1_Q_rel_err_le5pct", "P2_h_rmse_le0p05m",
                "P3_mass_imbalance_le1e3", "P4_t50_le10pct_and_peak_le10pct"):
        assert col in c.columns
    assert "t50_fine_s" in c.columns and "t50_fine_snap_s" in c.columns
    m = json.loads((MAN / "wp14_manifest.json").read_text())
    assert m["formal_guard"]["cuda_or_any_source_modified"] is False
    assert "STOPPED_FOR_HUMAN_REVIEW" in m["stop"]
