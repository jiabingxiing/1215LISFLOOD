"""WP27 / P3 贵港 B1 观测约束复核测试（只读）。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_q_anchor_provenance_is_public_bulletin_not_measurement():
    p = pd.read_csv(REP / "WP27_Q_ANCHOR_PROVENANCE.csv").set_index("field")["value"].to_dict()
    assert p["source_type"] == "HYDROLOGICAL_BULLETIN_REPORTED"
    assert p["measurement_method"] == "UNKNOWN_PENDING_AUDIT"
    assert str(p["rating_curve_id"]) in ("None", "nan") and str(p["uncertainty"]) in ("None", "nan")
    assert p["independent_validation"] == "False"


def test_single_q_anchor_only():
    a = pd.read_csv(REP / "WP27_AVAILABLE_Q_ANCHORS.csv")
    usable = a[a.usable_as_boundary_anchor == True]  # noqa: E712
    assert len(usable) == 1 and usable.iloc[0]["value"] == 10500.0
    assert int(a.value.isna().sum()) == 0


def test_b0_triangle_prior_numbers():
    d = pd.read_csv(REP / "WP27_B0_TRIANGLE_PRIOR.csv").set_index("kind")
    b0 = d.loc["B0_baseline_triangle"]
    assert abs(b0.q_peak - 11500) < 1e-6 and abs(b0.peak_time_h - 228) < 1e-6
    assert abs(b0.volume_Mm3 - 5378.4) < 0.1
    assert abs(b0.anchor_q_at_230h - 11312.5) < 0.1
    h1 = d.loc["B1_H1_anchor_scale_triangle"]
    assert abs(h1.anchor_q_at_230h - 10500) < 1.0
    assert abs(h1.q_peak - 10674.03) < 0.1


def test_b2_gate_closed():
    g = pd.read_csv(REP / "WP27_B2_IDENTIFIABILITY_GATE.csv").set_index("gate")["value"].to_dict()
    assert str(g["b2_allowed_now"]) == "False"
    assert str(g["single_anchor_can_identify_full_Q_t"]) == "False"
    m = json.loads((MAN / "wp27_observation_constraint_review.json").read_text())
    assert m["b2_allowed"] is False and m["n_q_anchors_guigang"] == 1
    # H1 stays a single-anchor scale scenario only
    assert "SINGLE_ANCHOR" in m["decision"]
