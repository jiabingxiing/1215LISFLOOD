"""WP74 1D 河道—2D 洪泛区局部原型物理验证：交付物与数值不变量测试。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
sys.path.insert(0, str(ROOT / "src"))


def _load_wp74():
    spec = importlib.util.spec_from_file_location(
        "wp74", ROOT / "scripts/plan24_r2/24r2_wp74_1d2d_prototype_validation.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


W74 = _load_wp74()


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def test_wp74_deliverables_exist():
    need = [
        "WP74_SECTION_GEOMETRY.csv", "WP74_ANALYTIC_TESTS.csv", "WP74_PROTOTYPE_MATRIX.csv",
        "WP74_CONTROL_VOLUME_LEDGER.csv", "WP74_INTERFACE_EXCHANGE_LEDGER.csv",
        "WP74_CONVERGENCE.csv", "WP74_FAILURE_MODES.csv", "WP74_COMPUTE_COST.csv",
        "WP74_1D2D_PROTOTYPE_PHYSICAL_VALIDATION.md", "WP74_SECTION_PARAMETER_INTERVALS.csv",
        "WP74_REFERENCE_COMPARISON.csv",
    ]
    for f in need:
        p = REP / f
        assert p.exists() and p.stat().st_size > 0, f
    assert (ROOT / "scripts/plan24_r2/24r2_wp74_1d2d_prototype_validation.py").exists()
    assert (ROOT / "logs/wp74_run.log").exists() and (ROOT / "logs/wp74_run.log").stat().st_size > 0
    assert (MAN / "wp74_manifest.json").exists()


def test_wp74_section_geometry_continuous_and_derivative():
    df = pd.read_csv(REP / "WP74_SECTION_GEOMETRY.csv")
    assert len(df) >= 300
    for c in ["section", "eta_m", "area_m2", "perimeter_m", "hydraulic_radius_m",
              "conveyance_m3s", "volume_reach_m3", "top_width_m", "dA_deta_numeric"]:
        assert c in df.columns
    assert df["dA_equals_topwidth_ok"].astype(bool).all()
    assert df["monotonic_ok"].astype(bool).all()
    assert df["continuous_ok"].astype(bool).all()
    assert df["bankfull_continuity_ok"].astype(bool).all()
    for _, g in df.groupby("section"):
        assert np.all(np.diff(g["area_m2"].to_numpy()) > 0)
        assert (g["area_m2"] >= 0).all() and (g["conveyance_m3s"] >= 0).all()
    assert float(df.loc[df["h_m"] > 0, "dA_deta_rel_err"].max()) < 1e-3


def test_wp74_analytic_tests_all_pass():
    df = pd.read_csv(REP / "WP74_ANALYTIC_TESTS.csv")
    assert len(df) >= 30
    assert df["test_id"].is_unique
    assert df["passed"].astype(bool).all()
    assert (df["abs_error"].to_numpy() <= df["tolerance"].to_numpy() + 1e-15).all()
    cats = set(df["category"])
    for c in ["SECTION_GEOMETRY", "BANKFULL", "RATING_CURVE", "EXCHANGE_LAW", "DRY_WET", "REFERENCE_COMPARISON"]:
        assert c in cats
    # exact closed-form spot checks
    r = df.set_index("test_id")
    assert abs(float(r.loc["GEOM_RECT_AREA", "numeric"]) - 120.0) < 1e-9
    assert abs(float(r.loc["GEOM_TRAP_AREA", "numeric"]) - 104.0) < 1e-9


def test_wp74_prototype_matrix_full_factorial():
    df = pd.read_csv(REP / "WP74_PROTOTYPE_MATRIX.csv")
    assert len(df) == 18 >= 12
    assert set(df["prototype_type"]) == {"SUBGRID", "TRANSITIONAL", "SUPERGRID"}
    for sc in ["STRAIGHT", "BEND", "TRIBUTARY_CONFLUENCE", "OVERBANK_EXCHANGE"]:
        assert (df["scenario"] == sc).sum() == 3
    assert (df.groupby("prototype_type").size() == 6).all()
    assert df["status"].eq("PASS_CONSERVATIVE").all()
    assert df["max_interface_mismatch_m3"].max() < 1e-8
    assert df["max_closure_rel"].max() < 1e-8
    assert df["n_negative_depth_steps"].sum() == 0
    assert (df["n_active_exchange_steps"] > 0).all()
    assert set(np.round(df["width_to_dx"].astype(float), 2)) == {0.5, 2.0, 6.0}
    assert (df["max_wd2_m"] > 0).all()


def test_wp74_control_volume_ledger_no_double_count():
    df = pd.read_csv(REP / "WP74_CONTROL_VOLUME_LEDGER.csv")
    led = df[df["ledger"].isin(["CHANNEL", "FLOODPLAIN", "TOTAL"])].copy()
    assert len(led) == 54
    assert set(led["ledger"]) == {"CHANNEL", "FLOODPLAIN", "TOTAL"}
    assert led["closure_ok"].astype(bool).all()
    assert led["closure_residual_m3"].abs().max() < 1e-4
    assert led["closure_rel"].max() < 1e-8
    assert (led["channel_cells_in_2d_storage"] == 0).all()
    assert (led["overlap_volume_m3"] == 0).all()
    assert led["no_double_count_ok"].astype(bool).all()
    # total == channel + floodplain end volumes per scenario
    for sid, g in led.groupby("scenario_id"):
        e = g.set_index("ledger")["volume_end_m3"]
        assert abs(float(e["TOTAL"]) - float(e["CHANNEL"]) - float(e["FLOODPLAIN"])) < 1e-6
    aud = df[df["ledger"] == "C0_MASK_AUDIT"]
    assert len(aud) == 1 and float(aud["double_count_ratio_if_naive"].iloc[0]) > 0


def test_wp74_interface_exchange_ledger_per_link_per_step():
    df = pd.read_csv(REP / "WP74_INTERFACE_EXCHANGE_LEDGER.csv")
    assert len(df) >= 1000
    assert df["interface_id"].nunique() == 16
    assert df["step"].nunique() == 2160
    assert (df["q_computed_once"] == 1).all()
    assert df["mismatch_m3"].abs().max() == 0.0
    assert df["step_interface_mismatch_m3"].max() < 1e-8
    assert (df["direction"] == "1D->2D").any() and (df["direction"] == "2D->1D").any()
    # same q with opposite signs applied to the two control volumes
    assert np.allclose(df["dV_1d_m3"].to_numpy(), -df["q_exchange_m3s"].to_numpy() * 5.0, atol=1e-12)
    assert np.allclose(df["dV_2d_m3"].to_numpy(), df["q_exchange_m3s"].to_numpy() * 5.0, atol=1e-12)
    assert df["cum_exchange_m3"].notna().all()


def test_wp74_convergence_orders():
    df = pd.read_csv(REP / "WP74_CONVERGENCE.csv")
    for ax in ["time_step", "grid_dx"]:
        sub = df[(df["axis"] == ax) & (df["in_fit"].astype(bool))]
        assert len(sub) >= 2
        assert sub["order_fit"].notna().all()
        assert float(sub["order_fit"].iloc[0]) > 0.5
        assert float(sub["order_fit"].iloc[0]) < 4.0
        s = sub.sort_values("param_value", ascending=False)
        assert s["abs_error"].iloc[-1] < s["abs_error"].iloc[0]
    assert (df["abs_error"] >= 0).all()
    assert df["order_fit"].dropna().gt(0).all()


def test_wp74_failure_modes_and_cost():
    fm = pd.read_csv(REP / "WP74_FAILURE_MODES.csv")
    assert len(fm) >= 10
    assert fm["failure_mode_id"].is_unique
    assert fm["severity"].notna().all() and fm["status"].notna().all()
    assert fm["mitigation_or_guard"].notna().all()
    cc = pd.read_csv(REP / "WP74_COMPUTE_COST.csv")
    assert len(cc) >= 8
    assert cc["gpu_status"].eq("NOT_AVAILABLE_IN_REPO").all()
    assert (cc["item"] == "GPU_IMPLEMENTATION").any()
    assert cc.loc[cc["item"] == "GPU_IMPLEMENTATION", "gpu_wall_s"].isna().all()
    assert (cc.loc[cc["wall_s"].notna(), "wall_s"] >= 0).all()
    assert float(cc.loc[cc["cost_id"] == "COST09", "wall_s"].iloc[0]) > 0


def test_wp74_section_parameter_intervals_not_measured():
    df = pd.read_csv(REP / "WP74_SECTION_PARAMETER_INTERVALS.csv")
    assert len(df) >= 4
    assert df["measured"].astype(bool).eq(False).all()
    assert (df["n_measured_sections"] == 0).all()
    assert df["provenance"].str.contains("REMOTE_SENSING").any()
    assert df["interval_role"].str.contains("NOT_MEASURED").all()


def test_wp74_manifest_fields_and_hashes():
    from lfp.plan24_r2.completion import validate_manifest_fields
    m = json.loads((MAN / "wp74_manifest.json").read_text(encoding="utf-8"))
    assert validate_manifest_fields(m) == []
    assert m["wp"] == "WP74"
    assert m["completion_status"].startswith("COMPLETED_")
    assert m["evidence_role"] == "SYNTHETIC_REFERENCE"
    assert m["independent_validation"] == 0
    assert m["blocked_reason"] is None and m["alternative_paths"] == []
    assert m["performance_gate_is_stop_condition"] is False
    assert m["production_candidate_auto_generated"] is False
    for k in ["execution_status", "reference_validity", "hypothesis_status",
              "generalization_status", "external_evidence_status",
              "independent_validation_status", "production_status"]:
        assert k in m and m[k] not in (None, "")
    fg = m["formal_guard"]
    assert fg == {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                  "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}
    for d in m["deliverables"]:
        p = ROOT / d
        assert p.exists(), d
        assert m["deliverable_sha256"][d] == _sha(p), d
    assert m["n_matrix_cells"] == 18
    assert m["n_measured_sections"] == 0
    assert m["gpu_status"] == "NOT_AVAILABLE_IN_REPO"


def test_wp74_local_prototype_small_conservative():
    r = W74.run_local_prototype("TRANSITIONAL", "OVERBANK_EXCHANGE",
                                n_reach=4, n_fp_rows=1, sim_s=300.0, dt_s=5.0)
    assert r["max_interface_mismatch_m3"] < 1e-8
    assert r["max_closure_rel"] < 1e-8
    assert r["n_negative_depth_steps"] == 0
    assert r["max_wd2_m"] > 0.0
    # analytic helper
    assert abs(float(W74.section_area(93.0, 90.0, 40.0, 4.0)) - 120.0) < 1e-12
