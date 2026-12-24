"""WP77：n–Q–几何 参数可辨识性与多目标诊断测试。"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_parameter_grouping():
    d = pd.read_csv(REP / "WP77_PARAMETER_GROUPING.csv")
    assert len(d) == 21
    assert d["physical_group"].nunique() == 6
    assert set(d["physical_group"]) == {
        "BOUNDARY_Q_INPUT", "GEOMETRY_WIDTH_BED", "ROUGHNESS_MAIN_CHANNEL",
        "ROUGHNESS_FLOODPLAIN", "RUNOFF_PARAMETERS", "STRUCTURE_PARAMETERS"}
    assert (d["external_measurement_available"] == "NO").any()
    assert (~d["independent_prior_fix_possible"].astype(str).str.upper().eq("TRUE")).all()


def test_observation_parameter_sensitivity_rows():
    d = pd.read_csv(REP / "WP77_OBSERVATION_PARAMETER_SENSITIVITY.csv")
    assert len(d) == 10
    assert "variance_reduction_n" in d.columns and "post_corr_n_q" in d.columns
    h = d[d["target"].astype(str).str.contains("h_domain_mean_only")]
    assert len(h) == 1
    assert float(h["post_corr_n_q"].iloc[0]) > 0.99
    j = d[d["target"].astype(str).str.contains("joint_3obs")]
    assert float(j["variance_reduction_n"].iloc[0]) > 0.99


def test_local_svd_blocks():
    s = pd.read_csv(REP / "WP77_LOCAL_SENSITIVITY_SVD.csv")
    h = s[s.block_id == "WP77_RECOMPUTE_H_ONLY"].iloc[0]
    assert int(h["numeric_rank"]) == 1 and str(h["condition_number"]).lower() == "inf"
    j = s[s.block_id == "WP77_RECOMPUTE_JOINT3OBS"].iloc[0]
    assert int(j["numeric_rank"]) == 2
    assert 10 < float(j["condition_number"]) < 50
    b3 = s[s.block_id == "WP73_REF__B3_WP53_NQ_JOINT3OBS"].iloc[0]
    assert abs(float(b3["condition_number"]) - 11.3845) < 1e-2
    # rank-1 null direction must be non-trivial (both loadings large)
    import json as _j
    w = _j.loads(h["weakest_direction_loadings"])
    assert min(abs(x) for x in w) > 0.2


def test_ensemble_posterior_and_profile():
    p = pd.read_csv(REP / "WP77_ENSEMBLE_POSTERIOR.csv")
    assert len(p) >= 4
    j = p[p["observation_scenario"].astype(str).str.contains("joint")]
    assert len(j) == 1 and float(j["variance_reduction_n"].iloc[0]) > 0.99
    r = pd.read_csv(REP / "WP77_ENSEMBLE_POSTERIOR_RECOMPUTE.csv")
    assert len(r) == 4
    pr = pd.read_csv(REP / "WP77_PROFILE_LIKELIHOOD.csv")
    assert (pr["verdict"] == "CONSTRAINED").any()
    assert (pr["verdict"] == "NOT_CONSTRAINED").any()


def test_pareto_frontiers():
    e = pd.read_csv(REP / "WP77_PARETO_FRONTIER_E2.csv")
    assert len(e) == 51
    assert e["on_joint_pareto_front_recomputed"].sum() == 18
    assert e["on_extended_9obj_frontier"].sum() >= 18
    g = pd.read_csv(REP / "WP77_PARETO_FRONTIER_GUIGANG.csv")
    assert len(g) == 44
    assert g["on_5obj_frontier"].sum() >= 1
    sm = pd.read_csv(REP / "WP77_PARETO_SUMMARY.csv")
    assert len(sm) == 2
    assert float(sm.loc[0, "reproduction_agreement"]) == 1.0


def test_two_station_response():
    s = pd.read_csv(REP / "WP77_TWO_STATION_RESPONSE.csv")
    assert s["n_inverse"].sum() == 38
    assert abs(s["inverse_share"].max() - 1.0) < 1e-9


def test_prior_fix_regimes_and_cross_wp_inputs():
    p = pd.read_csv(REP / "WP77_PRIOR_FIX_REGIMES.csv")
    assert len(p) >= 5
    assert p["status"].str.contains("NONIDENTIFIABLE").any()
    c = pd.read_csv(REP / "WP77_CROSS_WP_INPUTS.csv")
    assert {"WP73", "WP74", "WP75", "WP76"} <= set(c["source_wp"])
    assert (REP / "WP77_IDENTIFIABILITY_AND_MULTIOBJECTIVE.md").exists()
    assert (REP / "WP77_SUMMARY.json").exists()


def test_manifest_valid_and_sha():
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    import hashlib
    m = json.loads((MAN / "wp77_manifest.json").read_text(encoding="utf-8"))
    assert validate_manifest_fields(m) == []
    assert m["completion_status"] == "COMPLETED_VALID"
    assert m["independent_validation"] == 0
    assert m["production_status"] == "NOT_CANDIDATE"
    for f, h in m["deliverable_sha256"].items():
        assert hashlib.sha256((ROOT / f).read_bytes()).hexdigest() == h
        assert (ROOT / f).exists()
