"""WP78 区域参数化与外部证据获取计划测试。"""
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

REP = ROOT / "reports" / "plan24_r2"
MAN = ROOT / "manifests" / "plan24_r2"
LOG = ROOT / "logs" / "wp78_run.log"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _manifest() -> dict:
    return json.loads((MAN / "wp78_manifest.json").read_text(encoding="utf-8"))


def test_wp78_manifest_valid_and_status_fields():
    from lfp.plan24_r2.completion import validate_manifest_fields

    m = _manifest()
    assert validate_manifest_fields(m) == []
    assert m["wp"] == "WP78"
    assert m["completion_status"] == "COMPLETED_VALID"
    assert m["hypothesis_status"] == "UNDERDETERMINED"
    assert m["evidence_role"] in {"DIAGNOSTIC", "SYNTHETIC_REFERENCE"}
    assert m["independent_validation"] == 0
    assert m["blocked_reason"] is None
    assert m["performance_gate_is_stop_condition"] is False
    assert m["production_candidate_auto_generated"] is False
    assert isinstance(m["validity_flags"], list) and m["validity_flags"]
    assert isinstance(m["alternative_paths"], list) and m["alternative_paths"]
    assert isinstance(m["next_independent_tasks"], list)
    # §13 separated fields
    assert m["execution_status"] == "EXECUTED_AS_PLANNED"
    assert m["reference_validity"] == "NOT_APPLICABLE_NO_REFERENCE_SOLUTION"
    assert m["hypothesis_status"] == "UNDERDETERMINED"
    assert m["generalization_status"] == "NOT_TESTED"
    assert m["external_evidence_status"] == "BLOCKED"
    assert m["independent_validation_status"] == "NONE"
    assert m["production_status"] == "NOT_CANDIDATE"
    assert m["formal_guard"] == {
        "S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
        "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False,
    }
    assert m["n_real_beta_fitted"] == 0


def test_wp78_deliverable_hashes_match():
    m = _manifest()
    assert m["deliverables"]
    assert m["deliverable_sha256"]
    for d in m["deliverables"]:
        assert (ROOT / d).is_file(), d
    for d, h in m["deliverable_sha256"].items():
        assert (ROOT / d).is_file(), d
        assert _sha(ROOT / d) == h, f"sha mismatch: {d}"
    assert "reports/plan24_r2/WP78_REGIONAL_TYPOLOGY.csv" in m["deliverables"]
    assert "reports/plan24_r2/WP78_EXTERNAL_EVIDENCE_PRIORITY.csv" in m["deliverables"]
    assert "reports/plan24_r2/WP78_REGIONAL_FEATURE_DATABASE.csv" in m["deliverables"]
    assert "reports/plan24_r2/WP78_PARAMETER_ONTOLOGY_PRIORS.csv" in m["deliverables"]
    assert "reports/plan24_r2/WP78_SYNTHETIC_TRANSFER_MATRIX.csv" in m["deliverables"]
    assert "reports/plan24_r2/WP78_REGIONAL_PARAMETERIZATION_PLAN.md" in m["deliverables"]


def test_wp78_typology_is_physical_attributes_not_administrative():
    df = pd.read_csv(REP / "WP78_REGIONAL_TYPOLOGY.csv")
    assert len(df) == 10
    assert set(df["row_type"]) == {"REGION_CANDIDATE", "GENERIC_CLASS"}
    for r in ["E2_ningming_2026", "GUIGANG_2024", "JIULONG_2024", "NINGMING_2024"]:
        assert (df["region_id"] == r).any()
    assert (df["administrative_boundary_used"] == 0).all()
    assert df["typology_class"].nunique() >= 8
    for c in ["width_to_grid_ratio_band", "relief_band_m", "slope_band_deg",
              "plain_fraction_band", "landcover_signature", "urbanization_band",
              "soil_geology_band", "tidal_band", "physical_rule"]:
        assert c in df.columns
        assert df[c].notna().all() and (df[c].astype(str).str.len() > 0).all()
    # generic classes exist (not just the 3 regions)
    assert (df["row_type"] == "GENERIC_CLASS").sum() >= 5
    assert "urban_drainage_plain" in set(df["typology_class"])
    assert "tidal_backwater_reach" in set(df["typology_class"])
    # no administrative unit words in the classification rule
    assert not df["physical_rule"].str.contains("行政区|行政边界|行政区划").any()


def test_wp78_external_evidence_priority_list():
    df = pd.read_csv(REP / "WP78_EXTERNAL_EVIDENCE_PRIORITY.csv")
    assert len(df) >= 6
    assert df["priority_rank"].tolist() == list(range(1, len(df) + 1))
    assert (df["priority_tier"] == "P1_SECTION10_MAIN").sum() == 6
    for c in ["evidence_item", "constrains", "current_status", "blocking_condition", "required_for"]:
        assert c in df.columns
        assert df[c].notna().all() and (df[c].str.len() > 0).all()
    top = df.sort_values("priority_rank").head(6)
    for kw in ["雨量", "流量", "RTK", "贵港", "久隆", "独立事件"]:
        assert top["evidence_item"].str.contains(kw).any(), kw
    assert set(top["current_status"]).issubset(
        {"BLOCKED_EXTERNAL_EVIDENCE", "BLOCKED_DATA_PROVENANCE", "GOVERNANCE_NOT_OPEN"})
    # all items carry a blocking condition and a "what it constrains"
    assert (df["blocking_condition"].str.len() > 0).all()
    assert (df["does_not_constrain"].str.len() > 0).all()


def test_wp78_regional_feature_database_has_missing_flags():
    df = pd.read_csv(REP / "WP78_REGIONAL_FEATURE_DATABASE.csv")
    assert len(df) >= 50
    assert df["region_id"].nunique() == 4
    assert {"AVAILABLE", "MISSING"}.issubset(set(df["availability"]))
    for f in ["soil_lithology_karst", "drainage_structure_density", "tidal_backwater_flag"]:
        sub = df[df["feature"] == f]
        assert len(sub) == 4
        assert (sub["availability"] == "MISSING").all()
    w = df[df["feature"] == "width_to_grid_ratio_median"]
    assert len(w) >= 1 and w["value"].astype(str).str.contains("2.95").any()
    # all three regions present
    assert {"E2_ningming_2026", "GUIGANG_2024", "JIULONG_2024"}.issubset(set(df["region_id"]))


def test_wp78_parameter_ontology_priors():
    df = pd.read_csv(REP / "WP78_PARAMETER_ONTOLOGY_PRIORS.csv")
    assert df["layer_id"].nunique() == 7
    assert set(df["layer_id"]) == {
        "solver_global", "channel_class", "floodplain_landcover",
        "soil_geology_runoff", "urban_drainage", "event_forcing", "observation_operator"}
    n = df[df["parameter"] == "n_main_channel"].iloc[0]
    assert float(n["prior_lo"]) == 0.020 and float(n["prior_hi"]) == 0.050
    assert float(n["prior_mode_or_value"]) == 0.030
    assert (df["prior_status"] == "PRIOR_ONLY").sum() >= 8
    assert (df["parameter_role"] == "forcing_not_static_parameter").sum() == 4
    assert (df["prior_status"] == "FREEZE_REQUIRED").sum() == 4
    assert (df["prior_status"] == "DATA_MISSING_NO_CALIBRATION").sum() == 4
    assert (df["prior_status"] == "FROZEN_BY_SOLVER_DESIGN").sum() == 1


def test_wp78_synthetic_transfer_matrix_is_synthetic_only():
    df = pd.read_csv(REP / "WP78_SYNTHETIC_TRANSFER_MATRIX.csv")
    assert len(df) >= 8
    assert df["evidence_role"].eq("SYNTHETIC_REFERENCE").all()
    assert df["independent_validation"].eq(0).all()
    assert df["real_beta_fitted"].eq(False).all()
    assert df["generalization_claim_allowed"].eq("NO").all()
    # both positive and negative synthetic outcomes must exist (not only a success story)
    assert (df["transfer_gate"] == "PARTIAL_POOLING_GAIN").any()
    assert (df["transfer_gate"] == "NEGATIVE_TRANSFER").any()
    g = df[df["transfer_gate"] == "PARTIAL_POOLING_GAIN"]
    assert (g["rmse_partial_pooling_eb"] < g["rmse_local_free"]).all()
    n = df[df["transfer_gate"] == "NEGATIVE_TRANSFER"]
    assert (n["rmse_partial_pooling_eb"] > n["rmse_local_free"]).all()


def test_wp78_report_and_log_blocked_wording():
    text = (REP / "WP78_REGIONAL_PARAMETERIZATION_PLAN.md").read_text(encoding="utf-8")
    for token in ["BLOCKED_EXTERNAL_EVIDENCE", "NOT_EXECUTABLE", "UNDERDETERMINED",
                  "NOT_TESTED", "不拟合", "行政区划", "外部证据优先级"]:
        assert token in text, token
    assert LOG.is_file()
    assert "NO real regional beta fitted" in LOG.read_text(encoding="utf-8")
