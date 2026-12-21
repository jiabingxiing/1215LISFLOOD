"""WP10/WP11/WP15 read-only audit regression tests.

These tests assert the batch's evidence, preservation of formal E2/S11 and WP06
verdicts, the east-basin/no-east-P conclusion, the IMERG unit audit, and the
separation of the future E3 contract from E2.  They never run a solver or GPU.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.metrics import read_bdy  # noqa: E402

REP = C.REP
MAN = C.MAN
RUN = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"


def _need(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


# ------------------------------------------------------------------ WP10
def test_wp10_deliverables_exist():
    _need(REP / "WP10_WP06_FAILURE_ATTRIBUTION.md", REP / "WP10_SCENARIO_STATUS.csv",
          REP / "WP10_T50_RAW_INTERP_AUDIT.csv", REP / "WP10_RUN_EVIDENCE.csv",
          MAN / "wp10_manifest.json",
          ROOT / "config/experiments/plan24_r2/wp10_closure_study.yaml")


def test_wp10_preserves_wp06_verdict_and_p1_p4():
    st = pd.read_csv(REP / "WP10_SCENARIO_STATUS.csv", encoding="utf-8-sig")
    assert len(st) == 19
    assert int(st.n_pass.sum()) == 25
    assert set(st[st.n_pass > 0].scenario) == {
        "ANGLE_A60", "ANGLE_A75", "ANGLE_A90", "MOSAIC", "OFFSET", "PAR",
        "PARTIAL_WET_Qhigh", "PARTIAL_WET_Qmid", "ROT90", "SLOPE_S001",
        "SLOPE_S005", "UNI_HIGH", "UNI_LOW"}
    assert set(st[st.n_pass == 0].scenario) == {
        "SER", "ANGLE_A00", "ANGLE_A15", "ANGLE_A30", "ANGLE_A45", "PARTIAL_WET_Qlow"}
    assert (st.wp06_verdict_preserved == "GATE_NOT_PASSED").all()
    # The WP06 manifest itself must still say GATE_NOT_PASSED.
    wm = json.loads((MAN / "P24R2_WP06_roughness_benchmark.json").read_text())
    assert wm["verdict"]["status"] == "GATE_NOT_PASSED"
    report = (REP / "WP10_WP06_FAILURE_ATTRIBUTION.md").read_text()
    assert "GATE_NOT_PASSED" in report


def test_wp10_status_classification_and_no_overclaim():
    st = pd.read_csv(REP / "WP10_SCENARIO_STATUS.csv", encoding="utf-8-sig").set_index("scenario")
    for sc in ("SER", "ANGLE_A00"):
        assert st.loc[sc, "plan_status"] == "NO_CONVERGENCE_COARSE"
        assert st.loc[sc, "coarse_steady_all"] == False  # noqa: E712
    for sc in ("ANGLE_A15", "ANGLE_A30", "ANGLE_A45"):
        assert st.loc[sc, "plan_status"] == "FAIL_SCALAR_ERROR"
        assert st.loc[sc, "parameter_search_sufficient"] == False  # noqa: E712
    assert st.loc["PARTIAL_WET_Qlow", "plan_status"] == "INVALID_COMPARISON"
    assert st.loc["PARTIAL_WET_Qlow", "reference_validity"] == "INVALID_SHALLOW_CLOSURE"
    assert not (st.plan_status == "NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE").any()
    # Audit gaps in the historical PASS rule are recorded, not silently fixed.
    assert (st.p5_included_in_historical_PASS == "no").all()
    assert (st.p1_static_baseline_improvement_included == "no").all()
    assert (st.full_positive_Qn_Hn_curve_present == False).all()  # noqa: E712
    # Per-variant matrix records real criterion failures.
    assert "harmonic:P2,P4 (FAIL);rms:P4 (FAIL)" == st.loc["ANGLE_A15", "variant_failure_matrix"]
    assert "harmonic:P2 (FAIL);rms:P2,P4 (FAIL)" == st.loc["ANGLE_A30", "variant_failure_matrix"]
    assert "harmonic:P3 (FAIL);rms:P3 (FAIL);n_stage:P3 (FAIL)" == st.loc["PARTIAL_WET_Qlow", "variant_failure_matrix"]


def test_wp10_t50_raw_interp_kept_both():
    t = pd.read_csv(REP / "WP10_T50_RAW_INTERP_AUDIT.csv", encoding="utf-8-sig")
    assert len(t) == 44
    assert int(t.raw_fail.sum()) == 12
    assert int(t.interp_fail.sum()) == 5
    assert int(t.flip_raw_fail_interp_pass.sum()) == 7
    assert int(t.PASS_gain_from_interp.sum()) == 4
    assert int(t.PASS_t50_raw_p1_p4.sum()) == 21
    assert int(t.PASS_wp06_p1_p4.sum()) == 25
    flip = t[t.flip_raw_fail_interp_pass]
    assert set(flip.variant) <= {"harmonic", "rms", "arithmetic"}
    # Snapshot differences are multiples of ~300 s (0 or ~300.1-300.13 s), not exactly 300.
    nz = t.raw_abs_diff_s.abs()[t.raw_abs_diff_s.abs() > 0]
    assert nz.min() >= 300.0 and nz.max() > 300.1
    assert t.raw_abs_diff_s.abs().nunique() > 1
    # Both raw and interpolated values must remain populated for every row.
    assert t.t50_fine_snap_s.notna().all() and t.t50_fine_interp_s.notna().all()


def test_wp10_close_study_is_preregistration_only():
    y = yaml.safe_load((ROOT / "config/experiments/plan24_r2/wp10_closure_study.yaml").read_text())
    assert y["status"] == "DRAFT_PREREGISTRATION_ONLY__NO_RUNS_EXECUTED"
    assert len(y["n_positive_search_grid"]["values"]) >= 10
    assert "NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE" in y["convergence_contract"]["nonconvergence_label"]
    assert "P5" in y["criteria"] and "baseline" in y["criteria"]["P1"]


# ------------------------------------------------------------------ WP11
def test_wp11_geometry_traces_and_no_east_boundary():
    _need(REP / "WP11_CONTROL_VOLUME_GEOMETRY.json", REP / "WP11_BOUNDARY_CONTROL_VOLUME.csv")
    g = json.loads((REP / "WP11_CONTROL_VOLUME_GEOMETRY.json").read_text())
    assert g["n_cells_east_basin"] == 159550
    assert g["inside_c0_cells"] == 0
    assert g["inside_native_dem_cells"] == 268
    assert g["inside_actual_aoi_cells"] == 804
    assert g["station_basin_inside_c0_cells"] == 11744
    assert all(t["reaches_naKan"] and t["via_zaimiao"] for t in g["d8_traces"])
    assert 1_266 < g["area_km2_ellipsoid_wgs84"] < 1_267
    assert 1_269 < g["area_km2_spherical_R6371"] < 1_270
    b = pd.read_csv(REP / "WP11_BOUNDARY_CONTROL_VOLUME.csv", encoding="utf-8-sig").set_index("boundary_name")
    assert b.loc["east", "volume_m3"] == 0
    assert "no east P" in b.loc["east", "bci_line"]
    assert "80703500" in b.loc["upstream", "station"]
    assert "already included" in b.loc["upstream", "covers_1272_4_basin"] or "included" in b.loc["upstream", "covers_1272_4_basin"]
    # formal C0 bci remains unchanged: no east P, upstream and zuojiang present.
    bci = (RUN / "model.bci").read_text()
    assert "QVAR upstream" in bci and "QVAR zuojiang" in bci
    assert not any(ln.startswith("E ") for ln in bci.splitlines())


def test_wp11_imerg_units_and_double_count_are_audited():
    import glob
    import h5py
    files = sorted(glob.glob(str(ROOT / "data/raw/imerg/E2/*.HDF5")))
    assert files, "IMERG raw files absent"
    with h5py.File(files[0], "r") as h:
        units = h["Grid/precipitation"].attrs["units"]
        if isinstance(units, bytes):
            units = units.decode()
        assert units == "mm/hr"
        hdr = h.attrs["FileHeader"]
        if isinstance(hdr, bytes):
            hdr = hdr.decode()
        assert "AlgorithmVersion=3IMERGH_7.0" in hdr and "ProductVersion=07B" in hdr
    r = pd.read_csv(REP / "WP11_RAINFALL_VOLUME_BALANCE.csv", encoding="utf-8-sig")
    im = r[r["product"].str.startswith("IMERG Late")].iloc[0]
    assert abs(float(im["catchment_288h_mm"]) - 502.178138) < 1e-6
    assert abs(float(im["catchment_288h_corrected_mm"]) - 251.089068) < 1e-5
    assert "mm/hr" in str(im["native_unit"])
    assert "doubled" in str(im["diagnostic"]).lower() or "double" in str(im["diagnostic"]).lower()
    # Cache still reproduces the legacy sum-of-rates series.
    cache = np.load(ROOT / "runs/plan24_r2/P24R2-WP07-CACHE/imerg_catch_hourly.npy")
    assert abs(float(cache[:288].sum()) - 502.17813759) < 1e-5
    # No FY-4A, no gauges; don't average products.
    assert r[r["product"].str.startswith("FY-4A")].iloc[0]["version"] == "not available in this repository/data snapshot"
    cat = yaml.safe_load((ROOT / "data_catalog/plan24_r2/precipitation_product_catalog.yaml").read_text())
    ids = [p["id"] for p in cat["products"]]
    assert "imerg_late_v07c" in ids and "era5_openmeteo" in ids and "fy4a_regional_fusion" in ids
    assert "rain_gauge_hourly" in ids
    rules = str(cat["usage_rules"])
    assert "Do not add an east P boundary" in rules
    assert "Do not average" in rules


def test_wp11_windows_and_area_conventions():
    r = pd.read_csv(REP / "WP11_RAINFALL_VOLUME_BALANCE.csv", encoding="utf-8-sig")
    im = r[r["product"].str.startswith("IMERG Late")].iloc[0]
    assert abs(float(im["catchment_0_240h_mm"]) - 492.858309) < 1e-5
    assert abs(float(im["catchment_48_288h_mm"]) - 450.911280) < 1e-5
    assert abs(float(im["catchment_48_288h_corrected_mm"]) - 225.455640) < 1e-5
    # Corrected IMERG runoff coefficient range exceeds 1 -> flagged for investigation, not silently accepted.
    assert "1." in str(im["corrected_runoff_coeff_range"])
    report = (REP / "WP11_SUBBASIN_CONTROL_VOLUME.md").read_text()
    assert "0 格" in report and "KEEP_C0_BOUNDARY" in report
    assert "mm/hr" in report
    audit = (REP / "WP11_PRECIPITATION_PRODUCT_AUDIT.md").read_text()
    assert "251.089" in audit and "FY-4A" in audit


# ------------------------------------------------------------------ WP15
def test_wp15_formal_gate_and_external_numbers_unchanged():
    _need(RUN / "eval_official.json", REP / "WP15_LEDGER_SUMMARY.json")
    e = json.loads((RUN / "eval_official.json").read_text())
    assert e["emass"] == 0.002465
    assert e["emass_pass"] is False
    assert abs(e["inflow"]["boundary_m3"] - 1498090651.1) < 0.1
    assert abs(e["inflow"]["rain_m3"] - 496070338.5) < 0.1
    assert abs(e["outflow"]["total_m3"] - 1506200454.3) < 0.1
    assert abs(e["volume"]["v0"] - 212525017.5) < 0.1
    assert e["outflow"]["share_by_edge"]["north"] == 1.0
    # formal input hashes locked (the C0 files in the frozen run).
    assert C.sha256(RUN / "net_rain.rain") == "6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341"
    assert C.sha256(RUN / "model.bdy") == "a7eaa657f7e4a444f9a29a357a999cb49f87655b348f02cbd612308db00c85c0"
    assert C.sha256(RUN / "model.bci") == "d19c8f37254e2f334e6e940cc196d7af66e38499fe7a2d29812747ca44bd10c4"
    assert C.sha256(RUN / "start.wd") == "74543e4d8ab38344ee30c5bf679a59ea978739096f8f67ac94775042c2cf618a"


def test_wp15_interval_decomposition_closes_and_keeps_signs():
    iv = pd.read_csv(REP / "WP15_INTERVAL_CONTRIBUTIONS.csv", encoding="utf-8-sig")
    assert len(iv) == 481
    assert abs(iv.residual_increment_m3.sum() + 4915552.8) < 1.0
    assert abs(iv.internal_R_m3.sum() - 3842.46314158) < 1e-5
    components = (iv.internal_R_m3 + iv.clock_drift_contribution_m3 + iv.sampling_convention_m3
                  + iv.dv_ascii_vs_internal_m3 + iv.drycheck_plus_clip_m3)
    assert (components - iv.residual_increment_m3).abs().max() < 1e-5
    assert abs(components.sum() - iv.residual_increment_m3.sum()) < 1e-5
    assert abs(iv.clock_drift_contribution_m3.sum() - (-2162421.8737)) < 1.0
    assert abs(iv.sampling_convention_m3.sum() - (-3049406.8449)) < 1.0
    assert abs(iv.drycheck_plus_clip_m3.sum() - 289026.4672) < 0.1
    # absolute contributions can exceed 100% of E_mass due to cancellation
    total = 1994160989.6
    assert (iv.clock_drift_contribution_m3.abs().sum() + iv.sampling_convention_m3.abs().sum()) / total / 0.002465 > 0.9
    assert "global constant r" in str(iv.clock_drift_method.iloc[0])
    assert "per_interval_r_sensitivity_note" in iv.columns


def test_wp15_boundary_integration_and_production_ledger_diff():
    b = pd.read_csv(REP / "WP15_BOUNDARY_INTEGRATION.csv", encoding="utf-8-sig").set_index("edge")
    assert abs(b.loc["north", "volume_m3"] - 1506200454.3) < 0.1
    assert b.loc["north", "share_of_total_out"] == 1.0
    for edge in ("south", "west", "east"):
        assert b.loc[edge, "volume_m3"] == 0
    assert b.loc["res.mass Qout", "volume_m3"] == 0
    # Production ledger used res.mass first row V0, not official start.wd V0.
    p = pd.read_csv(REP / "P24R2_02_boundary_ledger_prod.csv")
    assert abs(float(p.iloc[-1]["V_mass_m3"]) - 695570000.0) < 1.0
    assert abs(float(p.iloc[-1]["dV_m3"]) - 483040000.0) < 1.0
    assert abs(float(p.iloc[-1]["residual_m3"]) + 4920535.3356) < 1.0
    report = (REP / "WP15_MASS_LEDGER_AND_METRIC_CONTRACT.md").read_text()
    assert "212,530,000" in report and "212,525,017.5" in report
    assert "S11 FAIL" in report


def test_wp15_drycheck_classification_and_portable_contract():
    y = yaml.safe_load((ROOT / "config/experiments/plan24_r2/future_event_metric_contract.yaml").read_text())
    assert y["status"].startswith("DRAFT_PREREGISTRATION_ONLY")
    assert not y["stopping"]["no_execution_authorized_by_this_file"] is False
    assert y["mass_formula"]["formal"]["e2_emass"] == 0.002465
    assert "S11 FAIL" in y["mass_formula"]["formal"]["status"]
    assert y["drycheck_clip"]["drycheck"]["classification"].startswith("solver numerical update")
    assert y["drycheck_clip"]["negative_clip"]["classification"].startswith("solver numerical update")
    assert y["drycheck_clip"]["face_mismatch"]["enters_identity"] is False
    assert "not E2" in str(y["applies_to"]).lower() or "E3" in str(y["applies_to"])
    assert "mm/hr" in str(y["rainfall"]["unit_contract"]).replace("mm / hr", "mm/hr")


def test_wp15_manifest_and_wp10_wp11_manifests():
    for wp in ("wp10", "wp11", "wp15"):
        m = json.loads((MAN / f"{wp}_manifest.json").read_text())
        assert m["wp"] == wp.upper()
        assert m["status"].startswith("READONLY_AUDIT_COMPLETE")
        assert m["formal_guard"]["s11"].startswith("FAIL")
        assert m["formal_guard"]["no_wp06_promotion"] is True
        for p, sha in m["outputs"].items():
            assert C.sha256(ROOT / p) == sha
        for p, sha in m["inputs"].items():
            if (ROOT / p).exists():
                assert C.sha256(ROOT / p) == sha
    m15 = json.loads((MAN / "wp15_manifest.json").read_text())
    assert abs(m15["decomposition"]["reconstruction_error"]) < 1e-6
    assert m15["production_ledger_distinction"]["v0_used"] == 212530000.0
