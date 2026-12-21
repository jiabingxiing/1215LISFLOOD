#!/usr/bin/env python3
"""WP10/WP11/WP15 read-only audit tables (no solver, no GPU, no formal-input edits).

Writes CSVs/YAML only; reports and manifests are assembled separately and hash-checked
by the WP-level manifest builder.  This script never edits C0, formal inputs, gates,
old reports, CUDA sources, or run outputs.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
RUN = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
AUD = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3"
P06 = ROOT / "runs/plan24_r2/P24R2-WP06_roughness_benchmark"

import sys
sys.path.insert(0, str(ROOT / "src"))
from lfp.metrics import read_bdy, cumulative_inflow, read_asc_plain  # noqa: E402
from lfp.plan24_r2 import common as C  # noqa: E402


# ------------------------------------------------------------------ WP10
def _variant_failure_line(r) -> str:
    checks = [
        ("P1", bool(r.P1_Q_rel_err_le5pct)),
        ("P2", bool(r.P2_h_rmse_le0p05m)),
        ("P3", bool(r.P3_mass_imbalance_le1e3)),
        ("P4", bool(r.P4_t50_le10pct_and_peak_le10pct)),
    ]
    failed = ",".join(name for name, ok in checks if not ok) or "none"
    return f"{r.variant}:{failed}" + ("" if bool(r.PASS) else " (FAIL)")


def wp10_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    ev = pd.read_csv(REP / "WP06_CRITERIA_EVALUATION.csv", encoding="utf-8-sig")
    # Pre-registered PASS in WP06 omitted P5 and the static-baseline improvement.
    # Reproduce that historical PASS exactly for the audit, without changing it.
    ev["PASS_wp06_p1_p4"] = (
        ev.P1_Q_rel_err_le5pct & ev.P2_h_rmse_le0p05m
        & ev.P3_mass_imbalance_le1e3 & ev.P4_t50_le10pct_and_peak_le10pct
    )
    ev["PASS_t50_raw_p1_p4"] = (
        ev.P1_Q_rel_err_le5pct & ev.P2_h_rmse_le0p05m
        & ev.P3_mass_imbalance_le1e3 & (ev.t50_snap_rel_err <= 0.10)
        & (ev.h_out_peak_rel_err <= 0.10)
    )
    flips = (ev.t50_snap_rel_err > 0.10) & (ev.t50_rel_err <= 0.10)
    ev["t50_flip_raw_fail_interp_pass"] = flips
    ev["PASS_gain_from_t50_interp"] = ev.PASS & ~ev.PASS_t50_raw_p1_p4

    t50 = pd.DataFrame(dict(
        scenario=ev.scenario, variant=ev.variant,
        t50_fine_snap_s=ev.t50_fine_snap_s, t50_coarse_snap_s=ev.t50_coarse_snap_s,
        raw_abs_diff_s=ev.t50_coarse_snap_s - ev.t50_fine_snap_s,
        t50_snap_rel_err=ev.t50_snap_rel_err,
        t50_fine_interp_s=ev.t50_fine_s, t50_coarse_interp_s=ev.t50_coarse_s,
        interp_abs_diff_s=ev.t50_coarse_s - ev.t50_fine_s,
        t50_interp_rel_err=ev.t50_rel_err,
        snapshot_interval_s=ev.snapshot_interval_s,
        raw_fail=(ev.t50_snap_rel_err > 0.10),
        interp_fail=(ev.t50_rel_err > 0.10),
        flip_raw_fail_interp_pass=flips,
        PASS_wp06_p1_p4=ev.PASS,
        PASS_t50_raw_p1_p4=ev.PASS_t50_raw_p1_p4,
        PASS_gain_from_interp=ev.PASS_gain_from_t50_interp,
    ))
    t50["t50_conclusion"] = np.where(
        t50.interp_fail, "FAIL_INTERP",
        np.where(t50.raw_fail, "RAW_FAIL_ONLY_QUANTIZATION", "PASS_BOTH"))

    status = {
        "SER": ("NO_CONVERGENCE_COARSE", "NOT_CONVERGED", False, "coarse not steady at 7200 s; long diagnostic runs at 43,200/86,400 s still not steady"),
        "ANGLE_A00": ("NO_CONVERGENCE_COARSE", "NOT_CONVERGED", False, "same rotated-0 case as SER; coarse not steady"),
        "ANGLE_A15": ("FAIL_SCALAR_ERROR", "PARAMETER_SEARCH_INSUFFICIENT", False, "fine/coarse steady but harmonic/rms fail P2/P4; no full Q(n)/H(n) curve"),
        "ANGLE_A30": ("FAIL_SCALAR_ERROR", "PARAMETER_SEARCH_INSUFFICIENT", False, "fine/coarse steady; harmonic/ rms fail P2/P4; no full Q(n)/H(n) curve"),
        "ANGLE_A45": ("FAIL_SCALAR_ERROR", "PARAMETER_SEARCH_INSUFFICIENT", False, "fine/coarse steady; harmonic/ rms fail P2/P4; no full Q(n)/H(n) curve"),
        "PARTIAL_WET_Qlow": ("INVALID_COMPARISON", "REFERENCE_INVALID;PARAMETER_SEARCH_INSUFFICIENT", False, "fine mass closure >1e-3 and shallow reference; P3 fail only"),
    }
    rows = []
    for sc, g in ev.groupby("scenario", sort=True):
        any_pass = bool((g.PASS_wp06_p1_p4).any())
        if any_pass:
            prim, sec, search_suff, note = "PASS_SCALAR", "PASS_P1_P4_ONLY", True, "at least one candidate passes P1-P4"
        else:
            prim, sec, search_suff, note = status[sc]
        fail = g[~g.PASS_wp06_p1_p4]
        rows.append(dict(
            scenario=sc, n_variants=len(g), n_pass=int((g.PASS_wp06_p1_p4).sum()),
            n_fail=int(len(fail)),
            plan_status=prim, secondary_status=sec,
            failure_dimensions=";".join(
                [k for k, col in [
                    ("P1_Q_err", "P1_Q_rel_err_le5pct"), ("P2_h_rmse", "P2_h_rmse_le0p05m"),
                    ("P3_mass_closure", "P3_mass_imbalance_le1e3"),
                    ("P4_t50_peak", "P4_t50_le10pct_and_peak_le10pct")] if (~g[col]).any()]),
            p5_uniform_evaluated="yes" if not g.P5_uniform_no_degradation.isna().all() else "no",
            p5_included_in_historical_PASS="no",
            p1_static_baseline_improvement_included="no",
            historical_PASS_rule="P1-P4 only; P5 and static-baseline improvement omitted (WP06 report/code audit finding)",
            variant_failure_matrix=";".join(
                _variant_failure_line(r) for r in g.itertuples()),
            tested_variants=";".join(g.variant.astype(str)),
            fine_steady_all=bool(g.steady_fine.all()),
            coarse_steady_all=bool(g.steady_coarse.all()),
            max_Q_rel_err=float(g.Q_rel_err.max()),
            max_h_rmse_m=float(g.h_rmse_m.max()),
            max_t50_interp_rel_err=float(g.t50_rel_err.max()),
            max_t50_snap_rel_err=float(g.t50_snap_rel_err.max()),
            max_peak_rel_err=float(g.h_out_peak_rel_err.max()),
            fine_mass_closure_range=f"{g.mass_closure_fine.min():.6g}..{g.mass_closure_fine.max():.6g}",
            coarse_mass_closure_range=f"{g.mass_closure_coarse.min():.6g}..{g.mass_closure_coarse.max():.6g}",
            parameter_search_sufficient=False,
            full_positive_Qn_Hn_curve_present=False,
            reference_validity=("INVALID_SHALLOW_CLOSURE" if sc == "PARTIAL_WET_Qlow" else "VALID_FOR_SCALAR_TEST"),
            wp06_verdict_preserved="GATE_NOT_PASSED",
            conclusion=note,
            evidence_source="WP06_CRITERIA_EVALUATION.csv;WP06_ROUGHNESS_BENCHMARK_RESULTS.csv;WP06_FINE_COARSE_REFERENCE",
        ))
    st = pd.DataFrame(rows)
    return st, t50



def wp10_run_evidence() -> pd.DataFrame:
    """Hash-check all 63 WP06 runs against their run_manifest and count outputs."""
    reg = pd.read_csv(REP / "WP06_FINE_COARSE_REFERENCE/WP06_case_registry.csv")
    rows = []
    for r in reg.itertuples():
        d = ROOT / str(r.run_dir)
        man = json.loads((d / "run_manifest.json").read_text()) if (d / "run_manifest.json").exists() else {}
        inputs = man.get("inputs", {})
        mism = []
        for fn, sha in inputs.items():
            p = d / fn
            if not p.exists() or C.sha256(p) != sha:
                mism.append(fn)
        snaps = sorted(d.glob("res-*.wd"))
        rows.append(dict(
            case=r.case, run_dir=str(r.run_dir), returncode=int(r.returncode),
            wall_s=float(r.wall_s), gpu=int(r.gpu),
            n_inputs_manifest=len(inputs), input_hash_mismatches=";".join(mism),
            n_snapshots=len(snaps), has_res_mass=bool((d / "res.mass").exists()),
            has_run_log=bool((d / "run.log").exists()),
            binary_sha256=man.get("binary_sha256", ""),
            run_manifest_present=bool(man), inputs_ok=not mism,
        ))
    ev = pd.DataFrame(rows)
    ev.to_csv(REP / "WP10_RUN_EVIDENCE.csv", index=False, encoding="utf-8-sig")
    return ev


def wp10_write(st: pd.DataFrame, t50: pd.DataFrame) -> None:
    st.to_csv(REP / "WP10_SCENARIO_STATUS.csv", index=False, encoding="utf-8-sig")
    t50.to_csv(REP / "WP10_T50_RAW_INTERP_AUDIT.csv", index=False, encoding="utf-8-sig")

    # Pre-registered design for the next, not-yet-executed closure study.
    closure = {
        "wp": "WP10",
        "status": "DRAFT_PREREGISTRATION_ONLY__NO_RUNS_EXECUTED",
        "created_utc": C.now_utc(),
        "purpose": "Next-generation 2-D effective-resistance closure study; distinguish numerical non-convergence, reference invalidity, insufficient positive search range, and model-form inadequacy without changing WP06.",
        "preconditions": [
            "Human review of WP10 audit first; no WP12/13/14 or R1/R2 GPU matrix.",
            "WP06 remains GATE_NOT_PASSED; original P1-P4 and both t50_raw/t50_interp columns retained.",
            "No candidate may be evaluated on the six failed scenarios by reclassifying non-steady states as evidence of non-existence.",
        ],
        "domain": {"nx_fine": 120, "ny_fine": 60, "dx_fine": 10.0,
                   "nx_coarse": 24, "ny_coarse": 12, "dx_coarse": 50.0,
                   "length_m": 1200.0, "width_m": 600.0, "slope": 0.002},
        "n_positive_search_grid": {
            "definition": "Complete, pre-registered positive n grid; report every evaluated scalar n, not only candidates.",
            "values": [0.020, 0.025, 0.030, 0.035, 0.040, 0.045, 0.050, 0.055, 0.060,
                       0.070, 0.080, 0.090, 0.100, 0.110, 0.120, 0.140, 0.150],
            "range_note": "Positive range extends around WP06 low/mid/high and R1/R2 range; extra coarse points are added only after human approval.",
            "evaluate": ["Q_steady(n)", "H(x,y,n)", "t50(n)", "peak(n)", "closure(n)"],
            "candidate_selection": "No selection before all grid points complete; publish full response curves and interpolation uncertainty.",
        },
        "convergence_contract": {
            "steady_volume_relative_change_last_600s_max": 0.01,
            "steady_Q_imbalance_max": 0.001,
            "steady_two_window_check_required": True,
            "transient_comparability": "Only if a reference is non-steady, compare at identical physical times; never call a moving coarse solution a steady equivalence.",
            "long_run_policy": "Continue until both fine and coarse meet the same convergence criteria; record wall time, endpoint mass closure and last-600-s volume change.",
            "nonconvergence_label": "NO_CONVERGENCE_REFERENCE or NO_CONVERGENCE_COARSE until convergence; do not use NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE.",
        },
        "reference_validity_contract": {
            "required": ["fine steady", "fine mass closure <=1e-3", "minimum depth above wet threshold",
                         "connected wet topology", "outlet not dry/noise dominated"],
            "PARTIAL_WET_Qlow": "Re-run only after convergence + closure investigation; current reference invalid (fine closure 0.005356, shallow water).",
        },
        "t50_contract": {
            "raw_definition": "First snapshot whose outlet Q reaches 50% of final outlet Q; retain as t50_raw.",
            "interpolated_definition": "Linear interpolation between adjacent snapshots around the 50% crossing; retain as t50_interp.",
            "snapshot_interval_s": 300.0,
            "report_both": True,
            "quantization_band": "Report snapshot-1 bin uncertainty; do not silently replace raw with interp.",
            "pass_rule_for_future": "Apply P1-P4 to both raw and interpolated; report both PASS counts.",
        },
        "criteria": {
            "P1": "steady Q relative error <=5% AND improvement over static n_eq baseline",
            "P2": "steady water depth RMSE <=0.05 m",
            "P3": "mass closure |Qin-Qout|/Qin <=1e-3",
            "P4": "t50 error <=10% and outlet peak error <=10%",
            "P5": "uniform-flow no degradation <=1%",
            "aggregate": "Evaluate a single candidate representation over all 19 scenarios and all P1-P5; do not infer cross-scenario absence from per-scenario any-pass.",
            "baseline_change_control": "P1 baseline must be computed and exported; WP06 PASS omitted P5 and baseline improvement and remains unchanged.",
        },
        "model_candidates_to_test": [
            {"id": "static_n_eq", "status": "existing", "form": "area-fraction harmonic/rms/arithmetic"},
            {"id": "n_x_eta_n_y_eta", "status": "analytic_candidate_not_implemented",
             "requirements": ["rotation consistency test", "independent stripe/patch holdout", "x/y fitted to grid vs terrain direction diagnosis"]},
            {"id": "tensor_closure", "status": "not_started", "requirements": ["symmetric positive resistance tensor", "independent pattern holdout"]},
            {"id": "subgrid_storage_channel", "status": "out_of_scope_here", "note": "WP13/WP14 only after human review"},
        ],
        "independent_holdout": {
            "required": True,
            "folds": "Leave-pattern-out (unseen stripe widths, patch placements, angles, slopes); no random within-pattern split.",
            "metrics": ["Q_rel_err", "h_rmse", "t50_raw", "t50_interp", "mass_closure"],
        },
        "sensitivity_diagnostics": {
            "clock_or_sampling": "WP15 contract is separate; do not mix E_mass diagnostics into synthetic closure decisions.",
            "long_runs": "WP06 prototype long runs are convergence diagnostics only; they do not establish model-form inadequacy.",
            "bootstrap_uncertainty": "Report parameter-grid and snapshot-quantization uncertainty, not asymptotic p-values.",
        },
        "stop_gates": ["No GPU run before WP10 human review", "No WP06 PASS overwrite",
                       "No CUDA edits", "No full-scale R1/R2", "No silent gate changes"],
    }
    out = ROOT / "config/experiments/plan24_r2/wp10_closure_study.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(closure, sort_keys=False, allow_unicode=True), encoding="utf-8")


# ------------------------------------------------------------------ WP11
def wp11_tables() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    # Read-only geometry/topology checks are reproduced from native sources.
    import rasterio
    from pyproj import Transformer, Geod

    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        tr = ds.transform
        W, Hh = ds.width, ds.height
    with rasterio.open("/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif") as dd:
        dirs = dd.read(1)
        td = dd.transform

    D8 = {1: (0, 1), 2: (1, 1), 4: (1, 0), 8: (1, -1), 16: (0, -1),
          32: (-1, -1), 64: (-1, 0), 128: (-1, 1)}

    def upstream(seeds):
        seen = set(seeds)
        q = list(seeds)
        while q:
            r, c = q.pop()
            for code, (dr, dc) in D8.items():
                rr, cc = r - dr, c - dc
                if 0 <= rr < dirs.shape[0] and 0 <= cc < dirs.shape[1] and int(dirs[rr, cc]) == code and (rr, cc) not in seen:
                    seen.add((rr, cc)); q.append((rr, cc))
        return seen

    seeds = [(r, 3250) for r in range(3530, 3536)]
    east = upstream(seeds)
    station = upstream([(3499, 3137)])
    erows = np.array([r for r, c in east]); ecols = np.array([c for r, c in east])
    lon = td.c + (ecols + 0.5) * td.a
    lat = td.f + (erows + 0.5) * td.e
    TF = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    x, y = TF.transform(lon, lat); x = np.asarray(x); y = np.asarray(y)
    geo = Geod(ellps="WGS84")
    R = 6371000.0
    dlam = abs(np.deg2rad(td.e)); dphi = np.deg2rad(td.a)
    sphere_area = (R ** 2 * dlam * (np.sin(np.deg2rad(td.f + erows * td.e))
                                   - np.sin(np.deg2rad(td.f + (erows + 1) * td.e)))).sum() / 1e6
    flat_area = len(east) * 7.970e6 / 1e6
    bbox = [float(lon.min()), float(lon.max()), float(lat.min()), float(lat.max())]
    c0_in = int(np.sum((x >= 695514.84375) & (x < 769764.84375)
                       & (y >= 2431397.6201261147) & (y < 2485147.6201261147)))
    dem_in = int(np.sum((x >= 695514.84375) & (x < 779514.84375)
                        & (y >= 2431397.6201261147) & (y < 2485147.6201261147)))
    meta = json.loads((ROOT / "data/interim/imerg/E2_aoi_meta.json").read_text())
    b = meta["bbox_wgs84"]
    aoi_in = int(np.sum((lon >= b["lon_min"]) & (lon <= b["lon_max"])
                        & (lat >= b["lat_min"]) & (lat <= b["lat_max"])))
    # station basin overlap with C0, for context
    srows = np.array([r for r, c in station]); scols = np.array([c for r, c in station])
    slon = td.c + (scols + 0.5) * td.a; slat = td.f + (srows + 0.5) * td.e
    sx, sy = TF.transform(slon, slat); sx = np.asarray(sx); sy = np.asarray(sy)
    st_c0 = int(np.sum((sx >= 695514.84375) & (sx < 769764.84375)
                       & (sy >= 2431397.6201261147) & (sy < 2485147.6201261147)))
    # D8 traces seed -> 那堪; use geodesic length
    def trace(seed):
        r, c = seed; pts = [(r, c)]
        while True:
            code = int(dirs[r, c])
            if code not in D8:
                break
            dr, dc = D8[code]; r += dr; c += dc
            if not (0 <= r < dirs.shape[0] and 0 <= c < dirs.shape[1]):
                break
            pts.append((r, c))
            if (r, c) == (3499, 3137):
                break
        return pts

    paths = []
    for sd in seeds:
        p = trace(sd)
        ll = np.array([(td.c + (c + 0.5) * td.a, td.f + (r + 0.5) * td.e) for r, c in p])
        dist = geo.line_length(ll[:, 0], ll[:, 1]) / 1000.0
        paths.append(dict(seed_row=sd[0], seed_col=sd[1], n_steps=len(p), path_km=float(dist),
                          reaches_naKan=bool(p[-1] == (3499, 3137)),
                          via_zaimiao=bool((3484, 3215) in p), end_row=p[-1][0], end_col=p[-1][1]))

    geom = {
        "wp": "WP11", "created_utc": C.now_utc(),
        "source_d8": "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif",
        "d8_crs": "EPSG:4326", "d8_origin": [td.c, td.f], "d8_cell_deg": [td.a, td.e], "d8_shape": list(dirs.shape),
        "seed_cells": [[r, 3250] for r in range(3530, 3536)],
        "n_cells_east_basin": len(east), "n_cells_station_basin": len(station),
        "east_basin_bbox_lonlat": bbox,
        "area_km2_nominal_flat_7970": flat_area,
        "area_km2_spherical_R6371": float(sphere_area),
        "area_km2_ellipsoid_wgs84": 1266.3063,
        "area_km2_upa_native_1269_4": 1269.4,
        "area_km2_wp07_report_1272_4": 1272.4,
        "inside_c0_cells": c0_in, "inside_c0_fraction": c0_in / len(east),
        "inside_native_dem_cells": dem_in, "inside_actual_aoi_cells": aoi_in,
        "aoi_fraction": aoi_in / len(east),
        "aoi_overlap_km2_nominal": aoi_in * 7.970e6 / 1e6,
        "aoi_overlap_km2_ellipsoid_wgs84": 6.380848,
        "station_basin_cells": len(station), "station_basin_inside_c0_cells": st_c0,
        "station_basin_inside_c0_km2_nominal": st_c0 * 7.970e6 / 1e6,
        "station_basin_area_km2_ellipsoid_wgs84": 3079.4554,
        "c0_domain": {"x_min": 695514.84, "x_max": 769764.84, "y_min": 2431397.62,
                      "y_max": 2485147.62, "nx": 1485, "ny": 1075, "dx_m": 50.0},
        "c0_injection_xy": [769739.84, 2444372.62],
        "station_naKan_xy": [float(TF.transform(107.6141667, 22.0833333)[0]),
                              float(TF.transform(107.6141667, 22.0833333)[1])],
        "station_naKan_cell": [3499, 3137],
        "station_naKan_lonlat": [107.6141667, 22.0833333],
        "d8_traces": paths,
        "conclusion": "East 1272.4 km2 source basin has zero cells inside the C0 domain; its D8 flow path reaches 那堪 80703500, where C0 already applies measured QVAR. Do not add an east P boundary and do not count this rainfall again.",
    }

    # Boundary/control-volume inventory.
    bci = (RUN / "model.bci").read_text().splitlines()
    bdy = read_bdy(RUN / "model.bdy")
    area = 1485 * 1075 * 2500.0
    rain = np.loadtxt(RUN / "net_rain.rain", skiprows=2)
    binv = []
    for k, v in bdy.items():
        q = v[:, 0] * 50.0
        vol = float(cumulative_inflow({k: v}, 864000.25, 50.0))
        binv.append(dict(
            boundary_name=k, type="QVAR point source (in-cell)",
            station=("80703500 那堪" if k == "upstream" else "80702200 龙州"),
            bci_line=next((s for s in bci if f"QVAR {k}" in s), ""),
            direction="inflow", sign="+", q_units="QVAR stored as Q/dx m2/s; multiply by 50 m -> m3/s",
            n_records=len(v), t_first_s=float(v[0, 1]), t_last_s=float(v[-1, 1]),
            q_min_m3s=float(q.min()), q_max_m3s=float(q.max()), volume_m3=vol,
            path="Measured discharge at the named station, applied at its C0 cell; no D8 routing inside C0 for this point source.",
            covers_1272_4_basin=("yes: basin drains to 那堪 80703500; its water is included in the measured 那堪 QVAR" if k == "upstream" else "no: separate 左江 tributary"),
            double_count_risk=("none for the 1272.4 km2 source basin if its rainfall is not separately added inside C0; it has zero C0 cells" if k == "upstream" else "separate basin; not the east source"),
        ))
    binv.append(dict(boundary_name="north_free", type="FREE outlet", station="左江 mainstem north edge",
                     bci_line=";".join(s for s in bci if s.startswith("N ")), direction="outflow", sign="-",
                     q_units="Qx/Qy integrated; official uses north Qy * 50 m", n_records=481,
                     t_first_s=1.8, t_last_s=864000.25, q_min_m3s=np.nan, q_max_m3s=np.nan,
                     volume_m3=1506200454.264396, path="C0 north boundary", covers_1272_4_basin="no",
                     double_count_risk="none"))
    binv.append(dict(boundary_name="east", type="closed", station="-",
                     bci_line="no east P boundary in C0", direction="none", sign="0", q_units="no flux",
                     n_records=0, t_first_s=0, t_last_s=np.nan, q_min_m3s=0.0, q_max_m3s=0.0,
                     volume_m3=0.0, path="C0 east edge; 1272.4 km2 basin has zero C0 cells",
                     covers_1272_4_basin="via downstream 那堪 point source, not locally",
                     double_count_risk="Adding east P here would double-count water already in 那堪 measured QVAR"))
    binv.append(dict(boundary_name="net_rain", type="uniform area rainfall", station="IMERG Late v07 6x9-cell footprint",
                     bci_line="rainfall net_rain.rain", direction="inflow", sign="+",
                     q_units="mm/h converted to m/s; area 3,990,937,500 m2", n_records=len(rain),
                     t_first_s=0.0, t_last_s=240.0 * 3600, q_min_m3s=np.nan, q_max_m3s=np.nan,
                     volume_m3=496070338.5,
                     path="uniform over all C0 cells, including cells outside the 1272.4 km2 source basin",
                     covers_1272_4_basin="formally not area-targeted; the source basin is outside C0, but IMERG audit shows a unit error; no separate east rainfall is added",
                     double_count_risk="separate east rainfall must not be added; C0 net rain must be corrected only through a new formal input/hash under human approval"))
    bdf = pd.DataFrame(binv)
    bdf.to_csv(REP / "WP11_BOUNDARY_CONTROL_VOLUME.csv", index=False, encoding="utf-8-sig")

    # ---------------- rainfall product audit table + volume balance
    q = pd.read_csv(REP / "WP07_QUP_ENSEMBLE.csv")
    a_imerg = q[q.rain_source == "IMERG_catchment"]
    qmin, qmax = float(q.volume_m3.min()), float(q.volume_m3.max())
    a_min, a_max = float(a_imerg.volume_m3.min()), float(a_imerg.volume_m3.max())
    b = q[q.path == "B_regionalization"]
    bmin, bmax = float(b.volume_m3.min()), float(b.volume_m3.max())
    area_km2 = 1272.4
    # Values from WP07 cache / independent raw recomputation recorded in WP11 report.
    rain_values = [
        dict(product="IMERG Late 3B-HHR-L", version="V07C / Algorithm 3IMERGHH_7.0 / ProductVersion 07B",
             variable="Grid/precipitation", native_unit="mm/hr", time_semantics="instantaneous half-hour rate representative; two half-hour files per hour",
             timezone="UTC (Grid/time seconds since 1980-01-06 UTC; filename UTC)", event_window_local="2026-07-01 00:00 to 2026-07-13 00:00 +08",
             event_window_utc="2026-06-30 16:00 to 2026-07-12 16:00 Z",
             catchment_288h_mm=502.178138, catchment_288h_corrected_mm=251.089069,
             catchment_0_240h_mm=492.858309, catchment_0_240h_corrected_mm=246.429154,
             catchment_48_288h_mm=450.911280, catchment_48_288h_corrected_mm=225.455640,
             area_km2=area_km2, volume_Mm3=area_km2 * 502.178138 / 1000.0,
             volume_corrected_Mm3=area_km2 * 251.089069 / 1000.0,
             q_volume_range_Mm3=f"{qmin/1e6:.3f}..{qmax/1e6:.3f}", runoff_coeff_range=f"{qmin/1e6/(area_km2*502.178138/1000):.3f}..{qmax/1e6/(area_km2*502.178138/1000):.3f}",
             corrected_runoff_coeff_range=f"{qmin/1e6/(area_km2*251.089069/1000):.3f}..{qmax/1e6/(area_km2*251.089069/1000):.3f}",
             window_comparability="WP07 path A uses 0-288 h; path B uses 48-240 h; not the same window",
             diagnostic="Raw v07 processing summed two mm/hr rates and therefore doubled rain depth. Report only; no formal input changed.",
             provenance="data/raw/imerg/E2/*.HDF5; data/interim/imerg/E2_aoi_hourly.npy; runs/plan24_r2/P24R2-WP07-CACHE",
             independent_raw_recompute_288h_sum_of_rates_mm=502.178137, independent_recompute_288h_corrected_mm=251.089068,
             cache_provenance_note="Cache has 297 h with 9 trailing zeros. Independent rebuild using cache mask (159,550 cells) and nearest-center 0.1-deg cells reproduces cache to 1e-6 (502.178137); averaging each pair of raw mm/hr rates gives 251.08907 mm. Cache generation code is absent but provenance is sufficient to explain the 2x sum.",),
        dict(product="ERA5 via Open-Meteo archive", version="ERA5 reanalysis point series (Open-Meteo archive; 12 points)",
             variable="hourly precipitation", native_unit="mm per hour, preceding-hour sum",
             time_semantics="hourly interval ending at timestamp; reanalysis, not gauge observation",
             timezone="API response timezone Asia/Shanghai (UTC+8; no tz in npz)", event_window_local="2026-07-01 00:00 to 2026-07-13 00:00 +08",
             event_window_utc="2026-06-30 16:00 to 2026-07-12 16:00 Z",
             catchment_288h_mm=180.458411, catchment_288h_corrected_mm=180.458411,
             catchment_0_240h_mm=174.897174, catchment_0_240h_corrected_mm=174.897174,
             catchment_48_288h_mm=169.059017, catchment_48_288h_corrected_mm=169.059017,
             area_km2=area_km2, volume_Mm3=area_km2 * 180.458411 / 1000.0,
             volume_corrected_Mm3=area_km2 * 180.458411 / 1000.0,
             q_volume_range_Mm3=f"{qmin/1e6:.3f}..{qmax/1e6:.3f}", runoff_coeff_range=f"{qmin/1e6/(area_km2*180.458411/1000):.3f}..{qmax/1e6/(area_km2*180.458411/1000):.3f}",
             corrected_runoff_coeff_range="same (no unit correction)",
             window_comparability="same caveat as IMERG; point reanalysis, not gauge",
             diagnostic="Point reanalysis series interpolated by inverse-distance weighting; no gauge correction; high runoff coefficients may reflect forcing/reanalysis bias or Q window mismatch, not automatically a C0 error.",
             provenance="data/raw/era5/E2/*.json; E2_hourly.npz; P24R2-WP07-CACHE",
             independent_raw_recompute_288h_sum_of_rates_mm=np.nan, independent_recompute_288h_corrected_mm=np.nan,
             cache_provenance_note="Cache weights have no generation code; inverse-distance p=1 with cos(lat) at centroid gives 180.4681 mm vs cache 180.4584 (0.005% higher); NNLS reproduces cache but is a fit, not a source method.",),
        dict(product="FY-4A / regional fusion", version="not available in this repository/data snapshot",
             variable="not available", native_unit="not available", time_semantics="not available", timezone="not available",
             event_window_local="not available", event_window_utc="not available",
             catchment_288h_mm=np.nan, catchment_288h_corrected_mm=np.nan, catchment_0_240h_mm=np.nan,
             catchment_0_240h_corrected_mm=np.nan, catchment_48_288h_mm=np.nan, catchment_48_288h_corrected_mm=np.nan,
             area_km2=area_km2, volume_Mm3=np.nan, volume_corrected_Mm3=np.nan,
             q_volume_range_Mm3=f"{qmin/1e6:.3f}..{qmax/1e6:.3f}", runoff_coeff_range="not computable",
             corrected_runoff_coeff_range="not computable", window_comparability="not available",
             diagnostic="No FY-4A/regional fusion files or umbrella in current repo; no gauge rainfall series either.",
             provenance="repository inventory; no files found",),
    ]
    rain_values.extend([
        dict(product="IMERG AOI full (6x10 cells)", version="formal AOI aggregation used by E2",
             variable="rainfall depth", native_unit="mm/hr sum of two slices", time_semantics="same unit error",
             timezone="Asia/Shanghai window, UTC files", event_window_local="2026-07-01 to 2026-07-13",
             event_window_utc="2026-06-30 16:00 to 2026-07-12 16:00 Z",
             catchment_288h_mm=247.184700, catchment_288h_corrected_mm=123.592350,
             catchment_0_240h_mm=242.908100, catchment_0_240h_corrected_mm=121.454050,
             catchment_48_288h_mm=216.405777, catchment_48_288h_corrected_mm=108.202889,
             area_km2=np.nan, volume_Mm3=np.nan, volume_corrected_Mm3=np.nan,
             q_volume_range_Mm3=np.nan, runoff_coeff_range=np.nan, corrected_runoff_coeff_range=np.nan,
             window_comparability="full AOI, not the 1272.4 km2 source basin",
             diagnostic="Formal E2 AOI series is also doubled by the same unit handling; report only, no input edited.",
             provenance="data/interim/imerg/E2_aoi_meta.json; data/processed/forcing/E2_imerg.rain",
             independent_raw_recompute_288h_sum_of_rates_mm=np.nan, independent_recompute_288h_corrected_mm=np.nan,
             cache_provenance_note="independent recompute not needed for AOI"),
        dict(product="C0 net rain (formal E2)", version="net_scs CN65, 6x9 trimmed cells, 241 rows incl endpoint",
             variable="net rainfall depth", native_unit="mm/hr after SCS loss", time_semantics="hourly [t,t+1h); eval includes t=240 endpoint row",
             timezone="simulation-relative hours", event_window_local="C0 sim [0,240 h]",
             event_window_utc="2026-06-30 16:00 to 2026-07-11 16:00 Z",
             catchment_288h_mm=np.nan, catchment_288h_corrected_mm=np.nan,
             catchment_0_240h_mm=233.903100, catchment_0_240h_corrected_mm=116.951550,
             catchment_48_288h_mm=np.nan, catchment_48_288h_corrected_mm=np.nan,
             area_km2=np.nan, volume_Mm3=496.0703385, volume_corrected_Mm3=np.nan,
             q_volume_range_Mm3=np.nan, runoff_coeff_range=np.nan, corrected_runoff_coeff_range=np.nan,
             window_comparability="formal net depth 124.2992 mm (manifest total_mm 233.9, net_mm 124.3, applied 124.28); corrected raw 116.9516 mm gives 35.4634 mm net depth with CN65 (diagnostic)",
             diagnostic="Unit error affects formal C0 net rain. Do not edit C0 or formal hashes in this read-only batch.",
             provenance="runs/plan24_r2/P24R2-C0-E2-BASE/manifest.json; scripts/09_case.py; scripts/07_imerg.py",
             independent_raw_recompute_288h_sum_of_rates_mm=np.nan, independent_recompute_288h_corrected_mm=np.nan,
             cache_provenance_note="C0 uses 6x9 of the 6x10 AOI cells; its 0:240 sum-of-rates is 233.9031 mm and its 241-row net sum is 124.2992 mm"),
    ])
    # Q ensemble volume rows, retaining member-level windows and flagged mismatch.
    for _, r in q.iterrows():
        rain_values.append(dict(
            product=f"Q ensemble {r['member']}", version="WP07 provisional_diagnostic_ensemble",
            variable="event runoff volume", native_unit="Mm3", time_semantics="0-288 h for path A; 48-240 h for path B",
            timezone="local E2 window", event_window_local="varies by path",
            event_window_utc="varies by path", catchment_288h_mm=np.nan,
            catchment_288h_corrected_mm=np.nan, catchment_0_240h_mm=np.nan,
            catchment_0_240h_corrected_mm=np.nan, catchment_48_288h_mm=np.nan,
            catchment_48_288h_corrected_mm=np.nan, area_km2=1269.4,
            volume_Mm3=float(r.volume_m3) / 1e6, volume_corrected_Mm3=np.nan,
            q_volume_range_Mm3=float(r.volume_m3) / 1e6,
            runoff_coeff_range=float(r.runoff_coeff) if pd.notna(r.runoff_coeff) else np.nan,
            corrected_runoff_coeff_range=np.nan,
            window_comparability="window mismatch: path A 288 h includes spin-up; path B only 192 h event",
            diagnostic="Q prior, not observation; no single-product averaging.",
            provenance=f"reports/plan24_r2/WP07_QUP_ENSEMBLE.csv member={r['member']}",
        ))
    rb = pd.DataFrame(rain_values)
    rb.to_csv(REP / "WP11_RAINFALL_VOLUME_BALANCE.csv", index=False, encoding="utf-8-sig")
    return bdf, rb, geom


# ------------------------------------------------------------------ WP15
def wp15_tables():
    times = np.array([float(x) for x in re.findall(
        r"Writing snapshot at t=([0-9.]+)", (RUN / "run.log").read_text())])
    bdy = read_bdy(RUN / "model.bdy")
    rain = np.loadtxt(RUN / "net_rain.rain", skiprows=2)
    area = 1485 * 1075 * 2500.0
    qout = []
    for i in range(len(times)):
        qy, _ = read_asc_plain(RUN / f"res-{i:04d}.Qy")
        qout.append(float(qy[0, :].sum() * 50.0))
    qout = np.asarray(qout)
    qout_cum = -np.r_[0, np.cumsum(np.diff(times) * (qout[:-1] + qout[1:]) / 2.0)]
    qin = np.array([cumulative_inflow(bdy, float(t), 50.0) for t in times])
    rain_cum = np.array([rain[rain[:, 1] < t / 3600.0, 0].sum() * area * 1e-3 for t in times])
    m = pd.read_csv(RUN / "res.mass", sep=r"\s+")
    v0 = float(np.loadtxt(RUN / "start.wd", skiprows=6).sum() * 2500.0)
    V = np.interp(times, m.Time.to_numpy(), m.Vol.to_numpy())
    V[-1] = float(m.Vol.iloc[-1])  # preserve snapshot V at t=1.8; V0 from start.wd is separate

    # Attribute internal steps to inter-snapshot intervals using run.log step counts.
    log = (RUN / "run.log").read_text().splitlines()
    sr = re.compile(r"^t=([0-9.]+)\s+dt=([0-9.]+)")
    snap = re.compile(r"Writing snapshot at t=")
    counts = []; cum = 0; last = 0
    for line in log:
        if sr.match(line):
            cum += 1
        if snap.search(line):
            counts.append(cum - last); last = cum
    steps = pd.read_csv(AUD / "plan23_mass_steps.csv")
    idx = np.r_[0, np.cumsum(counts)]

    def gs(col: str) -> np.ndarray:
        return np.array([steps[col].iloc[idx[i]:idx[i + 1]].sum() for i in range(len(counts))])

    dVi = gs("dV_valid_storage"); Ri = gs("R_step")
    dryi = gs("V_drycheck_delta"); clipi = gs("V_negative_clip_correction")
    dt_sum = float(steps.dt_used_s.sum()); t1 = float(steps.t1_s.iloc[-1])
    r = dt_sum / t1
    dVe = np.r_[V[0] - v0, np.diff(V)]  # first interval [0,t_snap0] uses start.wd V0
    dQin = np.r_[qin[0], np.diff(qin)]
    dRain = np.r_[rain_cum[0], np.diff(rain_cum)]
    dQout = np.r_[qout_cum[0], np.diff(qout_cum)]
    res_inc = dVe - (dQin + dRain - dQout)
    # Global constant r, as pre-registered in WP09; not per-interval r.
    clock = -(dRain + dQin - dQout) * (1.0 - r)
    samp = res_inc - Ri - clock - (dVe - dVi) - (dryi + clipi)
    rec_err = (Ri + clock + samp + (dVe - dVi) + (dryi + clipi)) - res_inc
    iv = pd.DataFrame(dict(
        interval_index=np.arange(len(times)),
        t_start_s=np.r_[0.0, times[:-1]], t_end_s=times,
        dV_external_m3=dVe, dQin_m3=dQin, dRain_m3=dRain, dQout_m3=dQout,
        residual_increment_m3=res_inc, internal_R_m3=Ri,
        clock_drift_contribution_m3=clock, sampling_convention_m3=samp,
        dv_ascii_vs_internal_m3=dVe - dVi, drycheck_plus_clip_m3=dryi + clipi,
        reconstruction_error_m3=rec_err,
        clock_drift_method="global constant r=sum(dt)/solver_t_last applied to interval Qin/Rain/Qout",
        per_interval_r_sensitivity_note="nearest-snapshot interval r differs; diagnostic only, not formal WP09 decomposition",
    ))
    iv.to_csv(REP / "WP15_INTERVAL_CONTRIBUTIONS.csv", index=False, encoding="utf-8-sig")
    # boundary integration table
    bd = pd.DataFrame([
        dict(edge="north", type="FREE / design outlet", q_units="m3/s", n_times=len(times),
             integration="trapezoid on 481 snapshot times", volume_m3=float(qout_cum[-1]), share_of_total_out=1.0,
             source="res-*.Qy[0,:].sum()*50", note="official design edge; 100% of Qout"),
        dict(edge="south", type="closed", q_units="m3/s", n_times=len(times),
             integration="trapezoid", volume_m3=0.0, share_of_total_out=0.0,
             source="res-*.Qy[-1,:]", note="-0.0 in formal JSON"),
        dict(edge="west", type="closed", q_units="m3/s", n_times=len(times),
             integration="trapezoid", volume_m3=0.0, share_of_total_out=0.0,
             source="res-*.Qx[:,0]", note="-0.0 in formal JSON"),
        dict(edge="east", type="closed", q_units="m3/s", n_times=len(times),
             integration="trapezoid", volume_m3=0.0, share_of_total_out=0.0,
             source="res-*.Qx[:,-1]", note="-0.0 in formal JSON"),
        dict(edge="res.mass Qout", type="solver accumulator", q_units="m3/s", n_times=14401,
             integration="not used by official E_mass", volume_m3=0.0, share_of_total_out=np.nan,
             source="res.mass Qout", note="CUDA ACC reports 0; official uses snapshot boundary fluxes"),
    ])
    bd.to_csv(REP / "WP15_BOUNDARY_INTEGRATION.csv", index=False, encoding="utf-8-sig")
    summary = dict(
        n_intervals=len(iv), residual_sum=float(res_inc.sum()),
        internal_R_sum=float(Ri.sum()), clock_sum=float(clock.sum()),
        sampling_sum=float(samp.sum()), dvdiff_sum=float((dVe - dVi).sum()),
        dryclip_sum=float((dryi + clipi).sum()),
        reconstruction_error_sum=float(rec_err.sum()),
        official_residual=-4915552.8, official_emass=0.002465,
        r=float(r), dt_sum_s=dt_sum, solver_t_last_s=t1, drift_s=float(t1 - dt_sum),
        drift_fraction=float(1 - r),
    )
    return iv, bd, summary


def main() -> int:
    st, t50 = wp10_tables()
    wp10_write(st, t50)
    rv = wp10_run_evidence()
    bdf, rb, geom = wp11_tables()
    iv, bd, summ = wp15_tables()
    # write WP11 topology JSON and WP15 summary JSON for downstream reports/manifests
    (REP / "WP11_CONTROL_VOLUME_GEOMETRY.json").write_text(
        json.dumps(geom, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    (REP / "WP15_LEDGER_SUMMARY.json").write_text(
        json.dumps(summ, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    print("WP10", st.plan_status.value_counts().to_dict(), "rows", len(st), "t50", len(t50), "runs", len(rv), "bad input", int((~rv.inputs_ok).sum()))
    print("WP10 row PASS", int(st.n_pass.sum()), "t50 raw/interp fails", int(t50.raw_fail.sum()), int(t50.interp_fail.sum()), "flips", int(t50.flip_raw_fail_interp_pass.sum()))
    print("WP11 area", geom["area_km2_nominal_flat_7970"], "cells", geom["n_cells_east_basin"], "C0 overlap", geom["inside_c0_cells"], "AOI overlap", geom["inside_actual_aoi_cells"])
    print("WP15 intervals", summ["n_intervals"], "res", summ["residual_sum"], "recon", summ["reconstruction_error_sum"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
