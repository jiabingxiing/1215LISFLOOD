"""WP73 多锚点边界过程与 n–Q 可辨识性测试（只读 WP73 产物）。"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"

REQUIRED = [
    "WP73_BOUNDARY_CURVE_DECOMPOSITION.csv",
    "WP73_CURVE_PAIRWISE_DIFF.csv",
    "WP73_ANCHOR_SCENARIO_SET.csv",
    "WP73_SENSITIVITY_MATRIX.csv",
    "WP73_JACOBIAN_SVD.csv",
    "WP73_PARAMETER_CORRELATION.csv",
    "WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv",
    "WP73_BOUNDARY_IDENTIFIABILITY_MAP.md",
]


def test_required_files_exist():
    for f in REQUIRED:
        p = REP / f
        assert p.exists() and p.stat().st_size > 100, f
    for p in ["scripts/plan24_r2/24r2_wp73_boundary_identifiability_v2.py",
              "tests/plan24_r2/test_wp73_identifiability.py",
              "manifests/plan24_r2/wp73_manifest.json", "logs/wp73_run.log"]:
        assert (ROOT / p).exists(), p


def test_decomposition_six_anchor_curves():
    d = pd.read_csv(REP / "WP73_BOUNDARY_CURVE_DECOMPOSITION.csv")
    assert len(d) == 6
    assert np.allclose(d["anchor_q_at_230h_m3s"], 10500.0, atol=1e-6)
    assert np.allclose(d["q_base_m3s"], 1000.0, atol=1e-6)
    assert np.allclose(d["peak_amplitude_m3s"], d["q_peak_m3s"] - d["q_base_m3s"])
    assert d["volume_m3"].gt(0).all() and d["recession_tau_fit_h"].gt(0).all()
    assert abs(d["volume_m3"].max() / d["volume_m3"].min() - 2.1313191743942568) < 1e-6
    assert d["q_peak_m3s"].min() == 10500.0 and d["q_peak_m3s"].max() == 15000.0
    assert d["t_peak_h"].min() == 205.0 and d["t_peak_h"].max() == 250.0
    assert (d["n_local_maxima"] == 2).sum() == 1  # DOUBLE
    assert d["rise_duration_10pct_h"].gt(0).all()
    assert d["recession_fit_r2"].between(0, 1).all()


def test_pairwise_diff_covers_all_pairs():
    p = pd.read_csv(REP / "WP73_CURVE_PAIRWISE_DIFF.csv")
    assert len(p) == 15
    assert p["pair_id"].nunique() == 15
    for c in ["volume_ratio_max_min", "q_peak_abs_diff_m3s", "t_peak_abs_diff_h",
              "l1_volume_m3", "rms_diff_m3s", "pearson_r"]:
        assert c in p.columns and p[c].notna().all()
    d = pd.read_csv(REP / "WP73_BOUNDARY_CURVE_DECOMPOSITION.csv")
    assert abs(p["volume_ratio_max_min"].max() - d["volume_m3"].max() / d["volume_m3"].min()) < 1e-6
    assert int(p["is_max_volume_ratio_pair"].sum()) == 1
    assert p["l1_volume_m3"].gt(0).all()
    assert p["same_anchor_230h"].all()


def test_anchor_scenario_set_has_four_constraint_classes_and_flags():
    s = pd.read_csv(REP / "WP73_ANCHOR_SCENARIO_SET.csv")
    assert set(s["constraint_set"]) == {"ONE_ANCHOR", "MULTI_ANCHOR",
                                          "RATING_CURVE_INTERVAL", "TOTAL_RUNOFF_VOLUME_PRIOR"}
    for c in ["satisfies_single_anchor", "satisfies_multi_anchor",
              "satisfies_rating_curve_interval", "satisfies_total_volume_prior",
              "satisfied", "satisfied_constraints", "violated_constraints"]:
        assert c in s.columns
        assert s[c].notna().all()
    assert int(s.loc[s.constraint_set == "ONE_ANCHOR", "satisfied"].sum()) == 6
    assert int(s.loc[s.constraint_set == "MULTI_ANCHOR", "satisfied"].sum()) == 1
    assert int(s.loc[s.constraint_set == "RATING_CURVE_INTERVAL", "satisfied"].sum()) == 4
    assert int(s.loc[s.constraint_set == "TOTAL_RUNOFF_VOLUME_PRIOR", "satisfied"].sum()) == 2
    assert (s["shape"].astype(str) != "(26,)").all()
    ss = pd.read_csv(REP / "WP73_ANCHOR_SCENARIO_SUMMARY.csv")
    assert len(ss) == 4 and ss["n_satisfy"].tolist() == [6, 1, 4, 2]


def test_solver_identity_groups_and_same_solver_config():
    g = pd.read_csv(REP / "WP73_SOLVER_IDENTITY_GROUPS.csv")
    row = g[g.group_id == "G1_WP47_CPU_FULL_DOUBLE"].iloc[0]
    assert int(row["n_runs"]) == 44
    assert row["n_distinct_solver_sha256"] == 1
    assert row["same_solver"] == True and row["same_physical_config"] == True
    assert "yujiang.bdy" in str(row["physical_config_only_varying_field"])
    assert g.loc[g.group_id == "G0_WP26_HISTORICAL_WIN_EXE", "usable_for_single_factor_contrast"].iloc[0] == False
    # 原始 run_manifest 交叉验证: 44 个 WP47 run 同一 solver sha
    import glob
    shas = {json.load(open(f))["binary_sha256"] for f in glob.glob(str(ROOT / "runs/plan24_r2/P24R2-WP47-SURFACE/*/run_manifest.json"))}
    assert len(shas) == 1 and "067376a68e5992ab" in list(shas)[0]


def test_same_solver_window_diagnostics():
    w = pd.read_csv(REP / "WP73_SAME_SOLVER_WINDOW_DIAGNOSTICS.csv")
    assert w["solver_group_id"].nunique() == 1 and w["solver_group_id"].iloc[0] == "G1_WP47_CPU_FULL_DOUBLE"
    f = w.set_index("diag_id")
    assert abs(f.loc["WINDOW__FULL_WINDOW_SUMMARY__wse_peak_m", "span"] - 0.274) < 1e-6
    assert abs(f.loc["WINDOW__FULL_WINDOW_SUMMARY__wse_at_S1_t234p706h", "span"] - 0.1545) < 1e-6
    assert f.loc["WINDOW__FULL_WINDOW_SUMMARY__wse_peak_t_h", "span"] == 69.0
    # both a full-window and a local-window row must exist
    assert any("FULL_WINDOW" in x for x in w["diag_id"])
    assert any("EVENT_WINDOW" in x for x in w["diag_id"])


def test_sensitivity_matrix_covers_categories():
    m = pd.read_csv(REP / "WP73_SENSITIVITY_MATRIX.csv")
    assert set(m["target_category"]) == {"WATER_LEVEL", "DISCHARGE", "FLOOD_EXTENT", "MASS_LEDGER"}
    assert set(m["parameter"]) >= {"q_peak_amplitude_scale", "q_peak_time_shift_h", "hydrograph_width_scale"}
    assert m["scale_normalized_sensitivity"].notna().all()
    q = m[(m.parameter == "q_peak_amplitude_scale") & (m.target == "wse_peak_m")].iloc[0]
    assert 0.003 < q["scale_normalized_sensitivity"] < 0.005
    c = m[(m.parameter == "q_peak_amplitude_scale") & (m.target == "CSI_official_water20m")].iloc[0]
    assert c["scale_normalized_sensitivity"] < 0
    assert m["solver_group_id"].eq("G1_WP47_CPU_FULL_DOUBLE").all()


def test_jacobian_svd_blocks():
    sv = pd.read_csv(REP / "WP73_JACOBIAN_SVD.csv").set_index("block_id")
    assert abs(sv.loc["B1_WP47_3PARAM_SAME_SOLVER", "condition_number"] - 9.540934) < 1e-4
    assert abs(sv.loc["B3_WP53_NQ_JOINT3OBS", "condition_number"] - 11.384551) < 1e-3
    assert int(sv.loc["B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED", "numeric_rank"]) == 2
    assert int(sv.loc["B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED", "near_null_space_dim"]) == 3
    assert int(sv.loc["B2_WP53_NQ_SINGLE_HMEAN", "near_null_space_dim"]) == 1
    svals = [float(x) for x in str(sv.loc["B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED", "singular_values"]).split(";")]
    assert svals == sorted(svals, reverse=True)
    assert "n_scale" in str(sv.loc["B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED", "dominant_parameters_of_near_null"])
    v = pd.read_csv(REP / "WP73_JACOBIAN_SVD_VECTORS.csv")
    assert (v["is_near_null_basis"] == True).any()
    # near-null basis only exists for rank-deficient blocks
    assert v.loc[v.block_id == "B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED", "is_near_null_basis"].sum() == 3 * 5


def test_parameter_correlation_contains_nq_compensation():
    c = pd.read_csv(REP / "WP73_PARAMETER_CORRELATION.csv")
    r = c[(c["source"] == "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS") &
          c["notes"].astype(str).str.contains("h_domain_mean_only")]
    assert len(r) == 1
    assert abs(float(r["correlation"].iloc[0]) - 0.9993605624596256) < 1e-6
    assert bool(r["exceeds_0p95"].iloc[0]) is True
    assert (c["abs_correlation"] >= 0.95).any()
    assert c["abs_correlation"].between(0, 1.000001).all()


def test_constrained_vs_unidentifiable_has_both_sections():
    c = pd.read_csv(REP / "WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv")
    assert "CONSTRAINED_BY_EXISTING_OBSERVATIONS" in set(c["report_section"])
    assert "NOT_UNIQUELY_IDENTIFIABLE" in set(c["report_section"])
    assert (c["verdict"] == "NOT_UNIQUELY_IDENTIFIABLE").sum() >= 5
    assert c["value_or_range"].notna().all()


def test_report_says_no_unique_true_q():
    t = (REP / "WP73_BOUNDARY_IDENTIFIABILITY_MAP.md").read_text(encoding="utf-8")
    assert "不声称任何唯一真实 Q(t)" in t
    assert "WP73_BOUNDARY_CURVE_DECOMPOSITION.csv" in t
    assert "condition_number" in t or "条件数" in t
    assert "2.13" in t


def test_manifest_fields_and_sha():
    m = json.loads((ROOT / "manifests/plan24_r2/wp73_manifest.json").read_text(encoding="utf-8"))
    assert m["wp"] == "WP73"
    assert m["completion_status"].startswith("COMPLETED_")
    assert m["hypothesis_status"] in {"SUPPORTED_WITHIN_TESTED_DOMAIN", "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
                                       "NO_IDENTIFIABLE_DIFFERENCE", "UNDERDETERMINED",
                                       "INVALID_REFERENCE", "NOT_TESTED"}
    assert m["evidence_role"] == "CONDITIONAL_DIAGNOSTIC"
    assert m["independent_validation"] == 0
    assert m["blocked_reason"] is None
    assert isinstance(m["validity_flags"], list) and m["validity_flags"]
    assert m["performance_gate_is_stop_condition"] is False
    assert m["production_candidate_auto_generated"] is False
    assert m["formal_guard"] == {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only",
                                  "E3": "NOT_OPEN", "WP06": "GATE_NOT_PASSED",
                                  "c0_modified": False, "cuda_kernel_modified": False}
    for k in ["execution_status", "reference_validity", "hypothesis_status", "generalization_status",
              "external_evidence_status", "independent_validation_status", "production_status"]:
        assert k in m and m[k]
    assert m["generalization_status"] in {"PASS", "FAIL", "NOT_TESTED"}
    assert m["external_evidence_status"] in {"AVAILABLE", "PARTIAL", "BLOCKED"}
    assert m["independent_validation_status"] in {"INDEPENDENT", "CONDITIONAL", "NONE"}
    assert m["production_status"] in {"NOT_CANDIDATE", "CANDIDATE_PENDING_REVIEW", "QUALIFIED"}
    import hashlib
    bad = []
    for rel, h in m["deliverable_sha256"].items():
        p = ROOT / rel
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != h:
            bad.append(rel)
    assert bad == [], bad
    assert set(m["deliverables"]) == set(m["deliverable_sha256"])
    # schema validator from lfp.plan24_r2.completion
    from lfp.plan24_r2.completion import validate_manifest_fields
    assert validate_manifest_fields(m) == []
