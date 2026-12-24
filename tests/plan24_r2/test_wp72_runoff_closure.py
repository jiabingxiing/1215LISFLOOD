"""WP72 runoff physical-closure matrix and model-comparison tests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"

MODEL_ORDER = ["CN_EVENT", "SMA_CN", "MCN_TVR", "GREEN_AMPT", "XAJ_BUCKET", "KARST_DUAL_PATH"]
REQUIRED_CLASSES = {
    "constant_intensity", "pulse_rain", "double_peak", "intermittent",
    "antecedent_wet", "antecedent_dry", "multiple_durations", "multiple_intensities",
    "different_soil_textures", "different_time_steps",
}


def _m():
    return json.loads((MAN / "wp72_manifest.json").read_text(encoding="utf-8"))


def test_wp72_manifest_valid_and_hashes():
    from lfp.plan24_r2.completion import validate_manifest_fields

    m = _m()
    assert validate_manifest_fields(m) == []
    assert m["wp"] == "WP72"
    assert m["completion_status"] == "COMPLETED_VALID"
    assert m["hypothesis_status"] == "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN"
    assert m["evidence_role"] == "SYNTHETIC_REFERENCE"
    assert m["independent_validation"] == 0
    assert m["performance_gate_is_stop_condition"] is False
    assert m["production_candidate_auto_generated"] is False
    assert m["blocked_reason"] is None
    assert isinstance(m["validity_flags"], list) and len(m["validity_flags"]) > 0
    assert isinstance(m["alternative_paths"], list) and isinstance(m["next_independent_tasks"], list)
    fg = m["formal_guard"]
    assert fg == {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                  "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}
    # the seven section-13 status fields
    assert m["execution_status"] == "EXECUTED"
    assert m["reference_validity"] == "SYNTHETIC_ANALYTIC_VALID"
    assert m["hypothesis_status"] == "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN"
    assert m["generalization_status"] == "NOT_TESTED"
    assert m["external_evidence_status"] == "BLOCKED"
    assert m["independent_validation_status"] == "NONE"
    assert m["production_status"] == "NOT_CANDIDATE"
    # deliverables exist and sha256 match (written after all deliverables exist)
    assert set(m["deliverables"]) == set(m["deliverable_sha256"].keys())
    for p, h in m["deliverable_sha256"].items():
        assert (ROOT / p).exists(), p
        assert hashlib.sha256((ROOT / p).read_bytes()).hexdigest() == h, p
    for p in ("scripts/plan24_r2/24r2_wp72_runoff_closure.py",
              "tests/plan24_r2/test_wp72_runoff_closure.py",
              "reports/plan24_r2/WP72_RUNOFF_CLOSURE_COMPARISON.md",
              "reports/plan24_r2/WP72_RUNOFF_CLOSURE_MATRIX.csv"):
        assert p in m["deliverables"]


def test_wp72_matrix_columns_and_closure_arithmetic():
    m = _m()
    df = pd.read_csv(REP / "WP72_RUNOFF_CLOSURE_MATRIX.csv")
    assert len(df) == m["n_matrix_rows"] == 185
    need = {"scenario", "scenario_class", "model", "branch", "setting_id", "settings",
            "dt_h", "n_steps", "p_total_mm", "f_total_mm", "f_ledger_total_mm",
            "r_e_total_mm", "v_runoff_mm", "q_peak_mm_h", "q_peak_time_h",
            "peak_value_mm_h", "peak_time_h", "mass_closure_residual_mm",
            "mass_closure_residual_frac", "routing_closure_residual_mm",
            "closure_status", "routing_closure_status", "runoff_coefficient",
            "net_rain_coefficient", "routing_storage_end_mm"}
    assert need <= set(df.columns)
    assert set(df["model"]) == set(MODEL_ORDER)
    assert df["branch"].nunique() == 6
    # closure arithmetic: residual = P - f_ledger - R_e
    lhs = df["mass_closure_residual_mm"].to_numpy(float)
    rhs = (df["p_total_mm"] - df["f_ledger_total_mm"] - df["r_e_total_mm"]).to_numpy(float)
    assert np.allclose(lhs, rhs, atol=1e-9)
    # f_total = P - R_e
    assert np.allclose(df["f_total_mm"], df["p_total_mm"] - df["r_e_total_mm"], atol=1e-9)
    # pass rows are exactly zero; fail rows are flagged and nonzero
    p = df[df["closure_status"] == "PASS"]
    f = df[df["closure_status"] == "FAIL"]
    assert len(p) > 0 and len(f) > 0
    assert (p["mass_closure_residual_mm"].abs() <= 1e-6).all()
    assert (f["mass_closure_residual_mm"].abs() > 1e-6).all()
    # mass closure fails for SMA_CN and MCN_TVR only
    assert set(f["model"]) == {"SMA_CN", "MCN_TVR"}
    # routing closure exact everywhere; runoff cannot exceed rainfall
    assert df["routing_closure_residual_mm"].abs().max() < 1e-6
    assert (df["v_runoff_mm"] <= df["p_total_mm"] + 1e-9).all()
    # routing separation: R_e = Q + storage for routed branches
    rt = df[df["routing_applied"]]
    assert set(rt["model"]) == {"XAJ_BUCKET", "KARST_DUAL_PATH"}
    assert np.allclose(rt["r_e_total_mm"], rt["v_runoff_mm"] + rt["routing_storage_end_mm"], atol=1e-6)
    non = df[~df["routing_applied"]]
    assert np.allclose(non["v_runoff_mm"], non["r_e_total_mm"], atol=1e-9)


def test_wp72_time_series_required_columns_and_integral_consistency():
    m = _m()
    ts = pd.read_csv(REP / "WP72_TIME_SERIES.csv")
    df = pd.read_csv(REP / "WP72_RUNOFF_CLOSURE_MATRIX.csv")
    assert len(ts) == m["n_time_series_rows"]
    need = {"scenario", "model", "t_h", "P_mm_h", "F_mm_h", "R_e_mm_h", "Q_runoff_mm_h"}
    assert need <= set(ts.columns)
    assert set(ts["model"]) == set(MODEL_ORDER)
    assert ts["t_h"].min() == 0.0
    # integrate every (scenario, model) group and compare to the matrix
    key = ["scenario", "model"]
    g = ts.groupby(key).agg(p=("P_mm_h", "sum"), f=("F_mm_h", "sum"),
                            re=("R_e_mm_h", "sum"), q=("Q_runoff_mm_h", "sum"),
                            dt=("dt_h", "first"), n=("t_h", "size")).reset_index()
    j = df.merge(g, on=key, how="inner")
    assert len(j) == len(df)
    assert np.allclose(j["p_total_mm"], j["p"] * j["dt"], atol=1e-6)
    assert np.allclose(j["r_e_total_mm"], j["re"] * j["dt"], atol=1e-6)
    assert np.allclose(j["v_runoff_mm"], j["q"] * j["dt"], atol=1e-6)
    assert (j["n"] == j["n_steps"]).all()
    # mass closure in time series: P = F + R_e per step
    assert np.allclose(ts["P_mm_h"], ts["F_mm_h"] + ts["R_e_mm_h"], atol=1e-9)


def test_wp72_experiment_design_covers_required_classes():
    design = pd.read_csv(REP / "WP72_EXPERIMENT_DESIGN.csv")
    df = pd.read_csv(REP / "WP72_RUNOFF_CLOSURE_MATRIX.csv")
    assert REQUIRED_CLASSES <= set(design["scenario_class"])
    assert set(design["scenario_class"]) == set(df["scenario_class"])
    assert (design["pre_registered"] == True).all()  # noqa: E712
    assert design["n_matrix_rows"].sum() == len(df)
    assert (design["n_scenarios"] > 0).all() and (design["n_matrix_rows"] > 0).all()
    assert design["falsification_criterion"].notna().all()


def test_wp72_audit_checklist_exactly_eight():
    aud = pd.read_csv(REP / "WP72_AUDIT_CHECKLIST.csv")
    assert len(aud) == 8
    assert aud["audit_code"].tolist() == [f"A{i}" for i in range(1, 9)]
    assert aud["short_name"].notna().all() and aud["status"].notna().all()
    assert aud["evidence"].str.len().gt(20).all()
    assert aud["failure_limitation"].str.len().gt(20).all()
    txt = " ".join(aud["short_name"].str.lower() + " " + aud["evidence"].str.lower())
    for kw in ["gross", "antecedent", "initial", "discret", "inter", "conservation",
               "routing", "control"]:
        assert kw in txt
    assert (aud["status"] != "").all()


def test_wp72_official_vs_physical_integration_numbers():
    o = pd.read_csv(REP / "WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv")
    h = o[o["case_id"] == "HIST_WP44_F5_HALF_PIECEWISE_CN80"].iloc[0]
    assert abs(float(h["emass_official_v0"]) - 0.307597) < 1e-5
    assert abs(float(h["emass_rate_integral_v1"]) - 0.0018473) < 1e-5
    assert float(h["emass_ratio_v0_over_v1"]) > 100
    assert float(h["inflation_factor"]) > 3.5
    assert float(h["emass_official_v0"]) > 100 * float(h["emass_rate_integral_v1"])
    # small synthetic examples show inflation >1; the 1h control is exact (1x)
    syn = o[o["case_type"] == "synthetic_small_example"]
    assert len(syn) >= 2 and (syn["inflation_factor"] > 1.0).all()
    ctrl = o[o["case_type"] == "synthetic_control_ok"].iloc[0]
    assert abs(float(ctrl["inflation_factor"]) - 1.0) < 1e-12
    # official evaluator was not modified: sha recorded equals current file
    cur = hashlib.sha256((ROOT / "scripts/12_evaluate.py").read_bytes()).hexdigest()
    assert (o["official_evaluator_sha256"] == cur).all()


def test_wp72_uncertainty_soil_and_timestep():
    u = pd.read_csv(REP / "WP72_UNCERTAINTY.csv")
    assert {"soil_texture", "time_step"} <= set(u["source"])
    assert set(u[u["source"] == "time_step"]["model"]) == set(MODEL_ORDER)
    assert (u["range_value"] >= 0).all()
    assert u["uncertainty_id"].is_unique
    # soil texture is Green-Ampt only
    assert set(u[u["source"] == "soil_texture"]["model"]) == {"GREEN_AMPT"}
    assert (u[u["source"] == "soil_texture"]["spread_ratio"].dropna() > 1.0).any()


def test_wp72_failure_attribution_no_universal_model():
    fa = pd.read_csv(REP / "WP72_FAILURE_ATTRIBUTION.csv")
    assert set(MODEL_ORDER) <= set(fa["model"])
    assert "ALL" in set(fa["model"])
    txt = " ".join(fa["failure_mode"].astype(str).str.lower() +
                   " " + fa["consequence_limitation"].astype(str).str.lower())
    assert "no single universal model may be selected by one nse" in txt
    assert (fa["applicability_status"].str.len() > 0).all()
    assert fa["evidence"].notna().all()


def test_wp72_analytic_reference_and_log():
    ar = pd.read_csv(REP / "WP72_ANALYTIC_REFERENCE.csv")
    assert ar["pass_"].all()
    assert ar.loc[ar["check_id"] == "AR01", "abs_error"].iloc[0] < 1e-8
    log = (ROOT / "logs/wp72_run.log").read_text(encoding="utf-8")
    assert "DONE WP72" in log and "matrix_rows=185" in log


def test_wp72_report_key_claims():
    txt = (REP / "WP72_RUNOFF_CLOSURE_COMPARISON.md").read_text(encoding="utf-8")
    assert "CONDITIONAL_DIAGNOSTIC" in txt
    assert "no single universal model may be selected by one NSE" in txt
    assert "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN" in txt
    for code in ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8"):
        assert code in txt
