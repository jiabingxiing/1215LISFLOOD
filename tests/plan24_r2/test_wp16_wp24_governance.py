"""WP16–WP24 governance tests — 对应 PLAN24_R2_INTEGRATED_WP16_WP24 §12 的 14 条要求。

只读：不跑模型、不调 GPU。
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"


def _need(p: Path):
    if not p.exists():
        pytest.skip(f"missing {p}")


def _ledger():
    _need(CFG / "observation_role_ledger.yaml")
    return yaml.safe_load((CFG / "observation_role_ledger.yaml").read_text())["observations"]


def test_01_q_z_separate_records_dual_role_not_independent():
    recs = _ledger()
    byid = {r["observation_id"]: r for r in recs}
    q = byid["guigang_80701600_q_20240912_1400"]
    z = byid["guigang_80701600_z_20240912_1400"]
    assert q is not z
    assert "BOUNDARY_CONSTRAINT" in q["roles"]
    assert "CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC" in z["roles"]
    assert q["independent_validation"] is False and z["independent_validation"] is False
    assert sum(1 for r in recs if r["independent_validation"]) == 0


def test_02_rating_curve_missing_blocks_independent_q():
    recs = _ledger()
    q = next(r for r in recs if r["observation_id"] == "guigang_80701600_q_20240912_1400")
    assert q["rating_curve_id"] is None and q["rating_curve_version"] is None
    assert q["independent_validation"] is False
    # rating-curve path is flagged unestablished and never independent
    dep = pd.read_csv(REP / "WP16_QZ_DEPENDENCY.csv")
    assert dep.astype(str).apply(lambda c: c.str.contains("HYPOTHESIS_NOT_ESTABLISHED")).any().any()
    for r in recs:
        if r.get("rating_curve_id") is None and r.get("independent_validation"):
            raise AssertionError("missing rating curve cannot claim independent validation")


def test_03_direct_water_level_boundary_not_independent():
    d = pd.read_csv(REP / "WP16_SITE_BOUNDARY_RELATION.csv")
    row = d[d.station_id.astype(str) == "80701600"].iloc[0]
    assert str(row.is_direct_water_level_boundary).lower() == "false"
    assert str(row.boundary_supplied_variable) == "discharge"
    assert float(row.boundary_distance_m) > 1000
    # never calls the same-section simulated water level independent
    recs = _ledger()
    for r in recs:
        if r.get("observation_id") == "guigang_80701600_z_20240912_1400":
            assert r["roles"] == ["CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC"]
            assert r["independent_validation"] is False


def test_04_selection_flags_rule():
    recs = _ledger()
    for r in recs:
        if r.get("used_to_select_parameters") or r.get("used_to_select_scenario"):
            assert r["independent_validation"] is False
    assert all(not r["independent_validation"] for r in recs)


def test_05_sar_mask_intersection_never_tn():
    cat = pd.read_csv(REP / "WP18_SAR_SCENE_CATALOG.csv")
    row = cat[cat.scene_id == "sar_s1_guigang_20240912"].iloc[0]
    assert int(row.valid_footprint_cells) == 51095
    assert float(row.valid_footprint_km2) == 510.95
    assert int(row.obs_water_cells) <= int(row.valid_footprint_cells) if "obs_water_cells" in cat.columns else True
    mc = pd.read_csv(REP / "WP18_SAR_METRIC_CONTRACT.csv").set_index("metric_id")
    tn = str(mc.loc["TN"].to_dict())
    assert "valid" in tn.lower()
    assert "not" in tn.lower() and "tn" in tn.lower()


def test_06_sar_utc_local_and_peak_delta_reproducible():
    ev = pd.read_csv(REP / "WP16_SAR_TIME_EVIDENCE.csv").set_index("evidence_id")["value"].to_dict()
    assert str(ev["scene_local"]).startswith("2024-09-12T18:42:22")
    assert int(ev["delta_peak_minus_scene_s"]) == 123458          # 34 h 17 min 38 s
    assert int(ev["naive_mixed_clock_delta_s"]) == 11858          # 3 h 17 min 38 s
    from datetime import datetime, timedelta
    a = datetime(2024, 9, 12, 10, 42, 22); b = datetime(2024, 9, 14, 5, 0, 0) - timedelta(hours=8)
    assert int((b - a).total_seconds()) == int(ev["delta_peak_minus_scene_s"])


def test_07_vertical_datum_unclosed_absolute_wse_null():
    g = json.loads((REP / "WP16_METRIC_SAFETY_GUARD.json").read_text())
    assert g["vertical_datum"]["datum_status"] == "g7_unclosed"
    assert g["vertical_datum"]["absolute_wse_rmse_mae"] is None
    assert g["vertical_datum"]["absolute_wse_reportable"] is False


def test_08_sparse_two_point_no_auto_nse_kge_peak():
    g = json.loads((REP / "WP16_METRIC_SAFETY_GUARD.json").read_text())["sparse_two_point"]
    assert g["n_points"] == 2
    assert g["nse"] is None and g["kge"] is None and g["peak_timing_error"] is None


def test_09_b0b1b2_boundary_whitelist_only():
    c = yaml.safe_load((CFG / "wp16_guigang_boundary_experiment_contract.yaml").read_text())
    wl = c["boundary_parameter_whitelist"]
    assert wl["allowed_diff_files"] == ["yujiang.bdy"]
    assert "dem.asc" in wl["all_other_inputs_must_equal_b0"]
    assert "bci.bci" in wl["all_other_inputs_must_equal_b0"]
    assert wl["solver_binary"]["required_same_as_b0"] is True
    assert wl["solver_binary"]["b0_sha256"] == "651306080e20529dc6a72c8113037a4333c943c7d6adad712457d41f4d321ee8"
    assert "sha-256" in wl["hash_check"].lower() or "hash" in wl["hash_check"].lower()
    assert c["b2"]["executed"] is False
    assert c["authorization"]["b2_executed"] is False and c["authorization"]["b1_executed"] is False


def test_10_wp17_old_new_reproducible_no_overwrite():
    rc = pd.read_csv(REP / "WP17_IMERG_RECOMPUTE.csv")
    assert rc.loc[0, "old_hourly_array_equals_sum"] == True  # noqa: E712
    # old c0 net_rain sha is the value recorded before this round and unchanged now
    inv = pd.read_csv(REP / "WP16_ASSET_INVENTORY.csv").set_index("asset_id")
    import hashlib
    h = hashlib.sha256((ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain").read_bytes()).hexdigest()
    assert h == inv.loc["c0_net_rain", "sha256"]
    # no old manifest was edited: no tracked file modified
    st = subprocess.run("git status --porcelain", cwd=ROOT, shell=True, stdout=subprocess.PIPE).stdout.decode()
    allowed = {"reports/plan24_r2/STATUS.md", "reports/plan24_r2/P24R2_DECISION_LOG.md",
               # WP71 test-governance repair: the stale HEAD-equality test was edited
               # (tests/plan24_r2/test_wp56_production_assessment.py) and this check
               # was updated to admit that one intentional, reviewed edit.
               "tests/plan24_r2/test_wp56_production_assessment.py",
               "tests/plan24_r2/test_wp16_wp24_governance.py"}
    bad = [x for x in st.splitlines() if x.strip() and not x.startswith("??")
           and x[3:].strip() not in allowed]
    assert not bad


def test_11_imerg_halfhour_time_interval_factor_and_completeness():
    rc = pd.read_csv(REP / "WP17_IMERG_RECOMPUTE.csv")
    e2 = rc.iloc[0]
    assert round(float(e2.old_sum_rate_mm) / float(e2.corrected_mean_rate_mm), 1) == 2.0
    assert int(e2.completeness_n_hours_with_2) == 288 and int(e2.completeness_n_hours_with_1) == 0
    e1 = rc.iloc[1]
    assert int(e1.completeness_n_hours_with_2) == 264 and int(e1.completeness_n_hours_with_1) == 0


def test_12_all_wp_outputs_manifest_input_hash_diagnostic_only():
    for f in ["wp16_manifest.json", "wp17_manifest.json", "wp18_wp19_manifest.json",
              "wp20_wp21_manifest.json", "wp22_wp23_wp24_manifest.json"]:
        _need(MAN / f)
        m = json.loads((MAN / f).read_text())
        assert m.get("outputs") and m.get("inputs")
        assert m["formal_guard"]["diagnostic_only"] is True
        for k, v in list(m["outputs"].items())[:2]:
            assert (ROOT / k).exists()


def test_13_wp06_history_dual_track_not_overwritten():
    p = REP / "WP06_CRITERIA_EVALUATION.csv"
    _need(p)
    d = pd.read_csv(p)
    for col in ["P1_Q_rel_err_le5pct", "P2_h_rmse_le0p05m", "P3_mass_imbalance_le1e3",
                "P4_t50_le10pct_and_peak_le10pct"]:
        assert col in d.columns
    assert "t50_fine_s" in d.columns and "t50_fine_snap_s" in d.columns
    assert "t50_coarse_s" in d.columns and "t50_coarse_snap_s" in d.columns


def test_14_gates_and_c0_formal_hashes_unchanged():
    g = json.loads((REP / "WP16_WP24_GATE_INVARIANT.json").read_text())
    assert g["gates"]["S11"] == "FAIL" and g["gates"]["S12"] == "LOCKED"
    assert g["gates"]["allow_e1_execution"] is False and g["gates"]["WP06"] == "GATE_NOT_PASSED"
    assert g["c0_equal_runs_E2_50m_s11best_imerg"] is True
    assert g["c0_equal_P24R2_BASELINE_LOCK"] is True
    assert g["unchanged_during_this_round"] is True
    assert g["n_tracked_modified"] == 0
