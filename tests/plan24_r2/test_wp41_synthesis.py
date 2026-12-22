"""WP41 tests (read-only): cross-region/event evidence synthesis."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_manifest_and_zero_independent():
    m = json.loads((MAN / "wp41_manifest.json").read_text())
    assert m["status"] == "PASS_READONLY_SYNTHESIS"
    b = m["branch_status"]
    assert b["independent_validation_records"] == 0
    assert b["e3"] == "NOT_OPEN"
    assert b["guigang_q"].startswith("BOUNDARY_CONSTRAINT")
    assert b["guigang_z"] == "CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC"
    assert b["b2"] == "BLOCKED_INSUFFICIENT_Q_PROVENANCE"
    assert b["regional_beta"] == "NOT_IDENTIFIED"
    assert "FAIL" in b["e2_mass_balance"]


def test_dependency_graph_and_zero_independent_edges():
    g = json.loads((REP / "WP41_OBSERVATION_DEPENDENCY_GRAPH.json").read_text())
    assert g["independent_validation_count"] == 0
    assert len(g["nodes"]) >= 30
    assert any(e["relation"] == "CONSTRAINS_BOUNDARY" for e in g["edges"])
    assert not any(e["relation"] == "INDEPENDENT_VALIDATION" for e in g["edges"])
    # same-station Q-Z dependency explicitly recorded
    rules = " ".join(g["rules"])
    assert "同站 Q 与 Z" in rules and "E3_BLIND" in rules


def test_identifiability_gaps_cover_regions():
    d = pd.read_csv(REP / "WP41_PARAMETER_IDENTIFIABILITY_GAPS.csv", encoding="utf-8-sig")
    assert set(d.region) >= {"ningming_E2", "guigang_2024-09", "jiulong_2024-09", "global"}
    assert (d.status != "").all()
    assert (d.required_evidence != "").all()
    # key hard blockers present
    txt = " ".join(d.parameter_or_submodel.astype(str)) + " " + " ".join(d.reason.astype(str))
    assert "soil" in txt and "drainage" in txt and "tidal" in txt
    assert "single scalar anchor" in txt


def test_event_matrix_and_final_adjudication():
    e = pd.read_csv(REP / "WP41_EVENT_ROLE_SUMMARY.csv", encoding="utf-8-sig")
    assert len(e) == 5
    assert set(e.event) == {"E2_2026-07", "E1_2026-08", "GUIGANG_2024-09", "JIULONG_2024-09", "E3_BLIND"}
    assert e[e.event == "E3_BLIND"].iloc[0]["role"] == "independent_validation"
    adj = (REP / "WP41_FINAL_ADJUDICATION.md").read_text(encoding="utf-8")
    for s in ("PARTIAL_PROGRESS_WITH_BLOCKERS", "0 独立验证", "BLOCKED_INSUFFICIENT_Q_PROVENANCE",
              "B1", "B11", "不得声称"):
        assert s in adj
    mat = (REP / "WP41_MULTI_REGION_EVENT_EVIDENCE_MATRIX.md").read_text(encoding="utf-8")
    assert "independent_validation=true` = 0" in mat
    assert "B2" in mat and "E3" in mat
