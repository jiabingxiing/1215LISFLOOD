"""WP75 closure re-verification tests (read-only over WP75 deliverables)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
LOG = ROOT / "logs"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def test_wp75_reference_freeze():
    f = json.loads((REP / "WP75_REFERENCE_FREEZE.json").read_text())
    assert f["wp"] == "WP75" and f["freeze_id"] == "WP75-REFERENCE-FREEZE-v1"
    assert f["fine_reference_model"]["dx_m"] == 5.0
    assert f["fine_reference_model"]["scenarios"] == ["ANGLE_A45", "PAR", "SER", "UNI_LOW"]
    assert f["timestep"]["initial_tstep_s"] == 0.166667
    assert f["timestep"]["cfl"] == 0.7
    assert f["timestep"]["sim_time_s"] == 7200.0 and f["timestep"]["saveint_s"] == 300.0
    assert abs(f["convergence_criterion"]["Q_rel_diff_max"] - 0.01) < 1e-12
    assert f["evaluation_script_version"]["version"].startswith("WP50-evaluator-v1")
    assert "file_sha256" in f["evaluation_script_version"] and f["evaluation_script_version"]["file_sha256"]
    cv = {r["scenario"]: r for r in f["convergence_results"]}
    assert cv["UNI_LOW"]["converged_t50"] is False and cv["UNI_LOW"]["converged_Q"] is True
    assert cv["PAR"]["converged_all"] and cv["SER"]["converged_all"] and cv["ANGLE_A45"]["converged_all"]
    # the freeze sha is the sha of the evaluator script it names
    assert f["evaluation_script_version"]["file_sha256"]["scripts/plan24_r2/24r2_wp50_m0_m4_matrix.py"] == \
        _sha(ROOT / "scripts/plan24_r2/24r2_wp50_m0_m4_matrix.py")


def test_wp75_manifest_valid():
    from lfp.plan24_r2.completion import validate_manifest_fields
    m = json.loads((MAN / "wp75_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["wp"] == "WP75"
    assert m["completion_status"].startswith("COMPLETED_")
    assert m["evidence_role"] == "SYNTHETIC_REFERENCE"
    assert m["independent_validation"] == 0
    assert m["blocked_reason"] is None and m["alternative_paths"] == []
    assert m["performance_gate_is_stop_condition"] is False
    assert m["production_candidate_auto_generated"] is False
    assert m["formal_guard"] == {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                                 "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}
    for k in ("execution_status", "reference_validity", "hypothesis_status", "generalization_status",
              "external_evidence_status", "independent_validation_status", "production_status"):
        assert k in m and m[k]
    assert m["generalization_status"] == "FAIL" and m["independent_validation_status"] == "NONE"
    # all declared deliverables exist; sha matches where recorded
    for d in m["deliverables"]:
        assert (ROOT / d).exists(), d
    for d, s in m["deliverable_sha256"].items():
        assert _sha(ROOT / d) == s, d
    assert m["leakage_check_pass"] is True and m["n_matrix_rows"] == 72


def test_wp75_m2_fixed_unit_tests_enter_flux():
    df = pd.read_csv(REP / "WP75_M2_FIXED_UNIT_TESTS.csv")
    assert len(df) >= 15
    assert set(df["category"]) >= {"scale", "offdiag", "rotation"}
    assert df["pass"].astype(str).str.lower().eq("true").all()
    t = df.set_index("test_name")
    assert abs(float(t.loc["uniform_isotropic_n_eff_equals_n", "observed"]) - 0.05) < 1e-12
    assert abs(float(t.loc["n_scale_linearity_x2", "observed"]) - 2.0) < 1e-12
    assert abs(float(t.loc["cross_flux_qy_from_gx", "observed"]) - 1.0) < 1e-12
    assert abs(float(t.loc["rotation_covariance_residual_max", "observed"])) < 1e-12
    assert float(t.loc["Txy_nonzero_at_45deg", "observed"]) > 0.5
    assert abs(float(t.loc["legacy_sqrt_scaling_defect_detected", "observed"]) - 4.4721) < 1e-3


def test_wp75_m3_face_conductance_matrix():
    df = pd.read_csv(REP / "WP75_M3_FACE_CONDUCTANCE_MATRIX.csv")
    assert set(df["dimension"]) == {"series_parallel", "direction", "wet_dry", "depth_dependence"}
    for c in ("direction_deg", "wet_fraction", "depth_m", "exact_K", "est_K", "rel_err", "estimator"):
        assert c in df.columns
    assert df.groupby("dimension").size().to_dict()["direction"] >= 30
    d = df[df.dimension == "direction"].groupby("direction_deg")["exact_K"].first()
    assert d.loc[0.0] < d.loc[90.0]  # direction dependence (series -> parallel)
    wd = df[df.dimension == "wet_dry"].groupby("case_id")["exact_K"].first()
    assert wd["WET_FRAC_025"] < 1.0 and wd["WET_FRAC_050"] < 1.0 and wd["WET_FRAC_100"] > 40.0
    assert set(df["estimator"]) == {"ARITH_K", "HARMONIC_K", "GEOM_K", "RMS_K", "M3_FACE"}
    # no single estimator passes across the topology set
    topo = df[df.dimension == "series_parallel"]
    assert not topo.groupby("estimator")["pass_le_5pct"].all().any()


def test_wp75_m4_graph_connectivity_matrix():
    df = pd.read_csv(REP / "WP75_M4_GRAPH_CONNECTIVITY_MATRIX.csv")
    assert len(df) == 14
    for c in ("n_nodes", "n_edges", "flow_direction", "percolates", "n_components",
              "blocking_rule", "disconnect_rule", "edge_rule", "direction_rule", "node_rule"):
        assert c in df.columns
    assert (df["n_nodes"] == 576).all()
    assert set(df["flow_direction"]) == {"x", "y"}
    cb = df[(df.pattern == "CHANNEL_BREAK") & (df.flow_direction == "x")].iloc[0]
    assert bool(cb["percolates"]) is False and float(cb["graph_eff_K_if_perc"]) == 0.0
    assert df["wp66_percolates_x_match"].dropna().astype(bool).all()
    assert df["wp66_n_components_match"].astype(bool).all()


def test_wp75_pattern_family_split_no_leakage():
    df = pd.read_csv(REP / "WP75_PATTERN_FAMILY_SPLIT.csv")
    fam = df[df.record_type == "FAMILY_SPLIT"]
    w = fam[fam.protocol == "WP40_FAMILY_LEVEL"]
    assert w["family"].nunique() == 8 and w["n_scenarios"].sum() == 19
    # each family appears in exactly one split -> whole family cannot leak
    assert (w.groupby("family")["split"].nunique() == 1).all()
    assert (w.groupby("split")["family"].apply(lambda s: len(set(s)) == len(list(s)))).all()
    checks = df[df.record_type == "LEAKAGE_CHECK"]
    assert len(checks) >= 8 and checks["check_pass"].astype(bool).all()
    c = checks.set_index("check_id")
    assert int(float(c.loc["LC-01", "check_value"])) == 0  # families spanning multiple splits
    assert int(float(c.loc["LC-05", "check_value"])) == 0
    # the legacy WP14 leak existed (1 family) and is fixed in WP40
    assert int(float(c.loc["LC-07", "check_value"])) == 1


def test_wp75_main_matrix_complete_and_consistent():
    m = pd.read_csv(REP / "WP75_CLOSURE_REVERIFICATION_MATRIX.csv")
    assert m.shape[0] == 72
    assert m["method"].nunique() == 9 and m["family"].nunique() == 8
    assert m.groupby("family")["split"].nunique().max() == 1
    for c in ("Q_rel_err_median", "WSE_rmse_m_median", "velocity_rmse_ms_median", "t50_rel_err_median",
              "mass_closure_median", "dissipation_rel_err_median", "wetdry_wet_fraction_rmse_median",
              "rotation_covariance_residual"):
        assert c in m.columns
    hold = m[m.split == "holdout"]
    hp = hold.groupby("method")["n_pass"].sum().astype(int).to_dict()
    assert hp.get("M4_MULTICHANNEL") == 1
    assert sum(hp.values()) == 1
    assert all(v == 0 for k, v in hp.items() if k != "M4_MULTICHANNEL")
    assert int(m["n_valid_ref"].sum()) == 162 and int(m["n_pass"].sum()) == 18
    assert m["rotation_covariance_status"].ne("").all()

    r = pd.read_csv(REP / "WP75_RERUN_DIAGNOSTICS.csv")
    assert len(r) == 171
    w50 = pd.read_csv(REP / "WP50_M0_M4_CLOSURES_RESULTS.csv")
    x = r[r.method != "M2_FIXED"].sort_values(["method", "scenario"]).reset_index(drop=True)
    y = w50.sort_values(["method", "scenario"]).reset_index(drop=True)
    assert np.allclose(x["Q_rel_err"].values, y["Q_rel_err"].values, atol=1e-12, rtol=0)
    assert np.allclose(x["h_rmse_m"].values, y["h_rmse_m"].values, atol=1e-12, rtol=0)
    assert (x["PASS"].values == y["PASS"].values).all()


def test_wp75_invalid_references_and_attribution():
    inv = pd.read_csv(REP / "WP75_INVALID_REFERENCES.csv")
    s = inv.set_index("scenario")
    q = inv[inv.scenario == "PARTIAL_WET_Qlow"].iloc[0]
    assert q["status"] == "INVALID_REFERENCE"
    assert bool(q["counts_as_model_success_or_failure"]) is False
    un = inv[inv.scenario == "UNI_LOW"].iloc[0]
    assert un["status"] == "T50_REFERENCE_NOT_CONVERGED"
    assert bool(un["counts_as_model_success_or_failure"]) is False
    assert int(q["n_rows_affected"]) == 9
    assert (inv["counts_as_model_success_or_failure"].astype(str).str.lower() == "false").all()

    fa = pd.read_csv(REP / "WP75_FAILURE_ATTRIBUTION.csv")
    assert len(fa) > 20 and {"record_type", "method", "dominant_failure_mode", "attribution_text"} <= set(fa.columns)
    assert set(fa["record_type"]) >= {"METHOD_TOTAL", "METHOD_FAMILY"}


def test_wp75_next_hypothesis_and_report():
    h = (REP / "WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md").read_text()
    assert "H-WP75-1" in h and ("falsifi" in h.lower() or "可证伪" in h)
    assert "min-cut" in h.lower() or "mincut" in h.lower()
    r = (REP / "WP75_CLOSURE_REVERIFICATION.md").read_text()
    assert "当前局部闭合均不足" in r and "WP75_CLOSURE_REVERIFICATION_MATRIX.csv" in r
    assert (LOG / "wp75_run.log").exists() and (LOG / "wp75_run.log").stat().st_size > 0
