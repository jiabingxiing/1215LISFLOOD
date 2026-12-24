"""WP76 SAR/water-level observation-operator audit tests (plan §8)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
MANIFEST = MAN / "wp76_manifest.json"

REQUIRED_CSV = [
    "WP76_SAR_SCENE_CONTRACT.csv",
    "WP76_SAR_MASK_ACCOUNTING.csv",
    "WP76_SAR_TIMING_CONTRACT.csv",
    "WP76_SAR_THRESHOLD_SENSITIVITY.csv",
    "WP76_SAR_METRICS.csv",
    "WP76_SAR_FSS_SCALE_CURVE.csv",
    "WP76_SAR_BOOTSTRAP.csv",
    "WP76_INDEPENDENCE_LEDGER.csv",
]


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(REP / name)


def test_wp76_all_deliverables_exist():
    for n in REQUIRED_CSV:
        assert (REP / n).exists() and (REP / n).stat().st_size > 0, n
    assert (REP / "WP76_SAR_OBSERVATION_OPERATOR_AUDIT.md").exists()
    assert (ROOT / "scripts/plan24_r2/24r2_wp76_sar_operator_audit.py").exists()
    assert (ROOT / "tests/plan24_r2/test_wp76_sar_operator_audit.py").exists()
    assert (ROOT / "logs/wp76_run.log").exists()
    assert MANIFEST.exists()


def test_wp76_scene_contract_8_scenes_and_metadata():
    df = _read("WP76_SAR_SCENE_CONTRACT.csv")
    assert len(df) == 8
    assert df["scene_id"].nunique() == 8
    assert set(df["site"]) == {"guigang", "jiulong", "ningming"}
    for col in ["acquisition_utc", "orbit_direction", "footprint_wkt", "projection",
                "resolution_m", "processing_version", "processing_level", "water_semantics",
                "scoring_contract_id", "valid_domain_definition", "state_time_rule",
                "main_threshold_db", "threshold_sensitivity_min_db", "threshold_sensitivity_max_db",
                "scoring_status", "evidence_class"]:
        assert col in df.columns, col
    assert df["acquisition_utc"].notna().all()
    assert df["projection"].notna().all()
    assert df["resolution_m"].notna().all()
    assert df["scoring_contract_id"].nunique() == 1
    assert (df["evidence_class"] == "CONDITIONAL_DIAGNOSTIC").all()
    assert (~df["independent_validation_eligible"].astype(bool)).all()
    # 8 scenes: six S1 20 m water products and two GF-3 30 m water masks
    assert (df["sensor"].str.contains("Sentinel").sum() == 6)
    assert (df["sensor"] == "GF-3").sum() == 2
    assert df.loc[df["sensor"].str.contains("Sentinel"), "resolution_m"].eq(20.0).all()
    assert df.loc[df["sensor"] == "GF-3", "resolution_m"].eq(30.0).all()


def test_wp76_scene_contract_threshold_and_independence_fields():
    df = _read("WP76_SAR_SCENE_CONTRACT.csv")
    s1 = df[df["sensor"].str.contains("Sentinel")]
    assert (s1["main_threshold_db"] == -17.0).all()
    assert (s1["threshold_sensitivity_min_db"] == -19.0).all()
    assert (s1["threshold_sensitivity_max_db"] == -15.0).all()
    assert df["scoring_status"].notna().all()
    # hard guard: never claim independent validation
    assert (df["independent_validation_eligible"] == False).all()  # noqa: E712


def test_wp76_mask_accounting_has_4_classes_and_nodata_never_tn():
    df = _read("WP76_SAR_MASK_ACCOUNTING.csv")
    classes = set(df["mask_class"].str.lower())
    assert len(classes) >= 4
    for c in ["unobservable_nodata", "permanent_water", "event_new_water", "possibly_inundated"]:
        assert c in classes, c
    un = df[df["mask_class"].str.lower().str.contains("unobservable|nodata")]
    assert len(un) > 0
    assert (~un["counts_as_tn"].astype(bool)).all()
    # only true-dry / m4 classes may count as TN
    tn = df[df["counts_as_tn"].astype(bool)]
    assert set(tn["mask_class"].str.lower().unique()) <= {"observed_dry", "m4_true_dry", "true_dry"}
    # every scene represented
    assert df["scene_id"].nunique() == 8
    # counts must be non-negative; areas non-negative
    assert (df["n_cells"] >= 0).all()
    assert (df["area_km2"] >= 0).all()


def test_wp76_mask_accounting_gg0912_exclusive_partition_sums_to_domain():
    df = _read("WP76_SAR_MASK_ACCOUNTING.csv")
    q = df[(df["scene_id"] == "sar_s1_guigang_20240912") &
           (df["accounting_basis"] == "wp37_reconciled_exclusive_100m") &
           (df["partition_exclusive"].astype(bool))]
    assert q["n_cells"].sum() == 247530
    m = q.set_index("mask_class")["n_cells"].to_dict()
    assert m["unobservable_nodata"] == 196435
    assert m["permanent_water"] == 188
    assert m["event_new_water"] == 82
    assert m["uncertain_terrain"] == 895
    full = df[(df["scene_id"] == "sar_s1_guigang_20240912") &
              (df["accounting_basis"] == "wp37_reconciled_exclusive_100m")]
    assert int(full.loc[full["mask_class"] == "possibly_inundated", "n_cells"].iloc[0]) == 715
    assert m["uncertain_terrain"] < m["unobservable_nodata"]


def test_wp76_timing_contract_not_csi_max():
    df = _read("WP76_SAR_TIMING_CONTRACT.csv")
    assert len(df) == 8
    assert df["scene_id"].nunique() == 8
    assert "csi_max_frame_used" in df.columns
    assert (~df["csi_max_frame_used"].astype(bool)).all()
    assert df["selection_basis"].str.contains("NOT_CSI_MAX", case=False).all()
    gg = df[df["scene_id"] == "sar_s1_guigang_20240912"].iloc[0]
    assert abs(float(gg["acquisition_t_h"]) - 234.7061) < 0.01
    assert int(gg["snapshot_index_before"]) == 234
    assert int(gg["snapshot_index_after"]) == 235
    assert 0.7 < float(gg["interpolation_fraction"]) < 0.72
    # blocked scenes do not fabricate a snapshot index
    blocked = df[df["timing_status"] == "BLOCKED_BEYOND_SIM_TIME"]
    assert len(blocked) == 1
    assert bool(pd.isna(blocked.iloc[0]["snapshot_index_before"]))


def test_wp76_threshold_sensitivity_fixed_main_and_band():
    df = _read("WP76_SAR_THRESHOLD_SENSITIVITY.csv")
    assert "threshold_value" in df.columns and "threshold_unit" in df.columns
    dB = df[df["threshold_unit"] == "dB"]
    assert dB["threshold_value"].min() <= -19.0
    assert dB["threshold_value"].max() >= -15.0
    main = dB[dB["is_main_threshold"].astype(bool)]["threshold_value"].unique()
    assert list(main) == [-17.0]
    assert (~df["per_event_optimal_selected"].astype(bool)).all()
    assert "threshold_family" in df.columns and df["threshold_family"].nunique() >= 3
    # threshold range on the main WP37 bracket row: CSI span must be positive (sensitivity interval)
    q = df[(df["threshold_family"] == "WP37_S1_OFFICIAL_MASK_RETHRESHOLD") & (df["time_tag"] == "bracket")]
    assert q["CSI"].max() > q["CSI"].min()


def test_wp76_metrics_full_columns():
    df = _read("WP76_SAR_METRICS.csv")
    assert len(df) == 38
    for c in ["CSI", "IoU", "POD", "FAR", "Precision", "F1", "area_bias",
              "bd_sim_to_obs_mean_km", "bd_sim_to_obs_p95_km", "bd_obs_to_sim_mean_km",
              "bd_obs_to_sim_p95_km", "FSS_n3", "FSS_n5", "FSS_n7", "FSS_n11", "FSS_n17",
              "bootstrap_1km_ci_low", "bootstrap_1km_ci_high", "bootstrap_2km_ci_low",
              "bootstrap_2km_ci_high", "boundary_distance_mean_km", "boundary_distance_p95_km"]:
        assert c in df.columns, c
    ev = df[df["verdict"] == "EVALUATED"]
    assert len(ev) == 32
    assert ev["CSI"].notna().all() and ev["IoU"].notna().all()
    # binary water: IoU == CSI
    assert (ev["IoU"].round(5) == ev["CSI"].round(5)).all()
    assert ev["Precision"].between(0, 1).all()
    assert (df["classification"] == "CONDITIONAL_DIAGNOSTIC").all()
    assert (~df["independent_validation"].astype(bool)).all()
    gg = ev[(ev["scene_id"] == "sar_s1_guigang_20240912") & (ev["model_run_label"] == "WP47_B0_SAMEGRID_1h_snapshots")
            & (ev["mask_policy"] == "EXCLUDE_M3_UNCERTAIN")].iloc[0]
    assert abs(float(gg["CSI"]) - 0.04751) < 1e-6
    assert abs(float(gg["POD"]) - 0.7859) < 1e-4


def test_wp76_fss_curve_and_bootstrap():
    f = _read("WP76_SAR_FSS_SCALE_CURVE.csv")
    assert set(f["scale_n"].astype(int).unique()) == {3, 5, 7, 11, 17}
    assert f["FSS"].notna().all()
    assert (f["FSS"] >= -1).all() and (f["FSS"] <= 1).all()
    assert f["record_id"].nunique() == 32
    b = _read("WP76_SAR_BOOTSTRAP.csv")
    assert set(b["block_km"].astype(float).unique()) == {1.0, 2.0}
    assert (b["ci_low"] <= b["csi_point"] + 1e-9).all()
    assert (b["csi_point"] <= b["ci_high"] + 1e-9).all()
    assert (b["n_boot"] == 200).all()
    assert len(b) == 64


def test_wp76_independence_ledger_conditional_and_e3_not_open():
    df = _read("WP76_INDEPENDENCE_LEDGER.csv")
    assert len(df) == 8 and df["scene_id"].nunique() == 8
    assert (df["classification"] == "CONDITIONAL_DIAGNOSTIC").all()
    assert (df["e3_status"] == "NOT_OPEN").all()
    assert (~df["e3_open"].astype(bool)).all()
    assert (~df["reserved_for_independent_validation"].astype(bool)).all()
    assert (df["used_for_selection"].astype(bool)).all()
    assert (df["independent_validation"] == 0).all()
    assert (df["independent_validation_eligible"] == False).all()  # noqa: E712


def test_wp76_region_coverage():
    df = _read("WP76_SAR_REGION_COVERAGE.csv")
    assert len(df) >= 3
    assert {"guigang", "jiulong", "ningming"} <= set(df["region"])
    assert df["valid_domain_coverage_frac"].between(0, 1).all()
    assert (df["valid_domain_coverage_frac"].notna()).all()


def test_wp76_manifest_schema_and_guard():
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    assert validate_manifest_fields(m) == []
    assert m["wp"] == "WP76"
    assert m["completion_status"].startswith("COMPLETED_")
    assert m["evidence_role"] == "CONDITIONAL_DIAGNOSTIC"
    assert m["independent_validation"] == 0
    assert m["blocked_reason"] is None
    assert m["performance_gate_is_stop_condition"] is False
    assert m["production_candidate_auto_generated"] is False
    fg = m["formal_guard"]
    assert fg["S11"] == "FAIL" and fg["S12"] == "LOCKED" and fg["E1"] == "shadow_only"
    assert fg["E3"] == "NOT_OPEN" and fg["WP06"] == "GATE_NOT_PASSED"
    assert fg["c0_modified"] is False and fg["cuda_kernel_modified"] is False
    for k in ["execution_status", "reference_validity", "hypothesis_status", "generalization_status",
              "external_evidence_status", "independent_validation_status", "production_status"]:
        assert k in m and m[k] is not None, k
    assert m["independent_validation_status"] in ("NONE", "CONDITIONAL")
    assert m["production_status"] == "NOT_CANDIDATE"
    assert m["independent_validation_status"] == "CONDITIONAL"


def test_wp76_manifest_sha256_matches_deliverables():
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    import hashlib
    for d, h in m["deliverable_sha256"].items():
        p = ROOT / d
        assert p.exists(), d
        assert hashlib.sha256(p.read_bytes()).hexdigest() == h, d
    assert len(m["deliverable_sha256"]) == len(m["deliverables"]) >= 14


def test_wp76_report_has_no_independent_validation_claim():
    t = (REP / "WP76_SAR_OBSERVATION_OPERATOR_AUDIT.md").read_text(encoding="utf-8")
    assert "CONDITIONAL_DIAGNOSTIC" in t
    assert "E3" in t and "NOT_OPEN" in t
    assert "independent_validation = **0**" in t or "independent_validation=0" in t
    assert "NoData" in t and "TN" in t
    assert "csi_max_frame_used" in t
