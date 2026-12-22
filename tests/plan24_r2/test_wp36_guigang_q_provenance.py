"""WP36 tests (read-only): Guigang Q provenance / geometry / B1 CPU pair."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_manifest_and_status():
    m = json.loads((MAN / "wp36_manifest.json").read_text())
    assert m["status"] == "PASS_READONLY_AUDIT"
    assert m["branch_status"]["b2"] == "BLOCKED_INSUFFICIENT_Q_PROVENANCE"
    assert m["branch_status"]["solver_identity_path_a"] == "BLOCKED_SOLVER_IDENTITY"
    assert m["branch_status"]["b1_cpu_pair"] == "EXECUTED_DIAGNOSTIC_ONLY"
    assert m["branch_status"]["q_provenance"] == "Q_PROVENANCE_INSUFFICIENT"
    for p in m["deliverables"]:
        assert (ROOT / p).exists(), p


def test_geometry_station_and_injection():
    g = pd.read_csv(REP / "WP36_STATION_BOUNDARY_GEOMETRY.csv", encoding="utf-8-sig")
    inj = g[g.feature == "B0_QVAR_injection"].iloc[0]
    st = g[g.feature.str.startswith("station_80701600")].iloc[0]
    assert int(inj["col"]) == 0 and bool(inj["in_model_domain"])
    assert abs(inj["dem_m"] - 70.0) < 1e-6
    assert abs(inj["distance_to_station_m"] - 33583.314) < 1.0
    assert bool(st["in_model_domain"])
    assert abs(st["distance_to_injection_m"] - 33583.314) < 1.0
    # injection is ~30 km from the OSM Yujiang centerline; synthetic channel start is that same cell
    assert inj["dist_to_osm_centerline_m"] > 29000
    assert abs(g[g.feature == "parameterized_channel_start"].iloc[0]["distance_to_injection_m"] - 18.5) < 30
    # real river enters from south, exits east; start is west boundary
    assert int(g[g.feature == "osm_centerline_entry_south_edge"].iloc[0]["row"]) >= 360
    assert int(g[g.feature == "osm_centerline_exit_east_edge"].iloc[0]["col"]) >= 660


def test_q_provenance_single_anchor_and_conflict():
    p = pd.read_csv(REP / "WP36_Q_PROVENANCE_FIELDS.csv", encoding="utf-8-sig",
                    keep_default_na=False).set_index("field")
    assert "10500" in p.loc["value", "value"]
    assert p.loc["additional_anchors", "value"] == "0" or "0" in str(p.loc["additional_anchors", "value"])
    assert "09-14" in str(p.loc["source_conflict", "value"])
    assert "09-12" in str(p.loc["source_conflict", "value"])
    # uncertainty must stay null, no fabrication
    assert p.loc["uncertainty", "value"] == "None"
    assert p.loc["rating_curve", "value"] == "None"


def test_b1_cpu_pair_single_factor():
    m = json.loads((MAN / "wp36_manifest.json").read_text())
    assert "WP26-B0_CPU_CONTROL" in json.dumps(m["inputs"])
    b = pd.read_csv(REP / "WP36_B1_CPU_PAIR_METRICS.csv", encoding="utf-8-sig").set_index("item")
    assert "yujiang.bdy" in str(b.loc["input_hash_equality", "b0_cpu"])
    assert abs(float(b.loc["wse_peak_m", "b0_cpu"]) - 28.336) < 1e-6
    assert abs(float(b.loc["wse_peak_m", "b1_cpu"]) - 28.278) < 1e-6
    assert float(b.loc["wse_peak_time_h", "b0_cpu"]) == float(b.loc["wse_peak_time_h", "b1_cpu"]) == 234.0
