#!/usr/bin/env python3
"""Build WP10/WP11/WP15 read-only audit manifests (hashes only; no solver)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

RUN = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
AUD = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3"
REP = C.REP
SCRIPT = ROOT / "scripts/plan24_r2/24r2_wp10_wp11_wp15_readonly_audit.py"


def files(paths) -> dict[str, str]:
    return {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p): C.sha256(p)
            for p in paths if p.exists()}


def common_fields(wp: str, inputs: dict, outputs: dict, extra: dict) -> dict:
    m = dict(
        wp=wp, created_utc=C.now_utc(), status="READONLY_AUDIT_COMPLETE__STOPPED_FOR_HUMAN_REVIEW",
        mode="read_only_no_solver_no_gpu_no_cuda_edits",
        script=str(SCRIPT.relative_to(ROOT)),
        script_sha256=C.sha256(SCRIPT),
        inputs=inputs, outputs=outputs,
        tools=C.env_versions(),
        git=dict(branch=C.sh("git rev-parse --abbrev-ref HEAD")[1],
                 head=C.sh("git rev-parse HEAD")[1],
                 origin_plan24_r2=C.sh("git ls-remote origin plan24-r2")[1]),
        formal_guard=dict(c0_unchanged=True, formal_input_hashes_unchanged=True,
                          s11="FAIL (E_mass=0.002465 > 1e-3)", s12="LOCKED", e1="LOCKED",
                          no_wp06_promotion=True),
    )
    m.update(extra)
    return m


def main() -> int:
    # ------------- WP10
    wp10_out = [REP / "WP10_WP06_FAILURE_ATTRIBUTION.md",
                REP / "WP10_SCENARIO_STATUS.csv", REP / "WP10_T50_RAW_INTERP_AUDIT.csv",
                REP / "WP10_RUN_EVIDENCE.csv",
                ROOT / "config/experiments/plan24_r2/wp10_closure_study.yaml"]
    wp10_in = [REP / "WP06_CRITERIA_EVALUATION.csv", REP / "WP06_ROUGHNESS_BENCHMARK_RESULTS.csv",
               REP / "WP06_ROUGHNESS_EQUIVALENCE_REPORT.md",
               REP / "WP06_ANGLE_DIRECTIONAL_MODEL.csv",
               REP / "WP06_FINE_COARSE_REFERENCE/WP06_case_registry.csv",
               REP / "WP06_FINE_COARSE_REFERENCE/WP06_fine_coarse_summary.csv",
               C.MAN / "P24R2_WP06_roughness_benchmark.json"]
    m10 = common_fields("WP10", files(wp10_in), files(wp10_out), dict(
        verdict=dict(wp06_status_preserved="GATE_NOT_PASSED", n_runs=63, n_rows=44, n_scenarios=19,
                     n_pass_P1_P4=25, n_pass_rows_raw_t50=21,
                     scenarios_any_pass=13, scenarios_no_pass=6,
                     no_pass=["SER", "ANGLE_A00", "ANGLE_A15", "ANGLE_A30", "ANGLE_A45", "PARTIAL_WET_Qlow"]),
        t50=dict(raw_fail_rows=12, interp_fail_rows=5, raw_fail_interp_pass_flips=7,
                 interp_PASS_gain_rows=4),
        scenario_status="see WP10_SCENARIO_STATUS.csv",
        claims_corrected=["SER/A00 long-run non-steady evidence is convergence diagnostic only; not proof of model-form inadequacy or no scalar n",
                          "WP06 P5/baseline improvement audit gap recorded without changing historical PASS",
                          "do not use NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE"],
        stop="no WP12/13/14/R1/R2; await human review",
    ))
    C.write_json(C.MAN / "wp10_manifest.json", m10)

    # ------------- WP11
    wp11_out = [REP / "WP11_SUBBASIN_CONTROL_VOLUME.md",
                REP / "WP11_PRECIPITATION_PRODUCT_AUDIT.md",
                REP / "WP11_RAINFALL_VOLUME_BALANCE.csv",
                REP / "WP11_CONTROL_VOLUME_GEOMETRY.json",
                REP / "WP11_BOUNDARY_CONTROL_VOLUME.csv",
                ROOT / "data_catalog/plan24_r2/precipitation_product_catalog.yaml"]
    raw_im = sorted((ROOT / "data/raw/imerg/E2").glob("*.HDF5"))
    wp11_in = [ROOT / "data/processed/terrain/dem_smooth.tif",
               ROOT / "data/processed/channel/upa_12.5.tif",
               ROOT / "data/processed/terrain/dem.asc",
               Path("/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"),
               RUN / "dem.asc", RUN / "model.bci", RUN / "model.bdy", RUN / "net_rain.rain",
               RUN / "run.par", RUN / "manifest.json",
               ROOT / "config/boundary.yaml",
               ROOT / "data/interim/imerg/E2_aoi_hourly.npy",
               ROOT / "data/interim/imerg/E2_aoi_meta.json",
               ROOT / "data/raw/imerg/E2/manifest.json", ROOT / "data/raw/imerg/E2/verify.json",
               ROOT / "data/raw/era5/E2/E2_hourly.npz", ROOT / "data/raw/era5/E2/meta.json",
               ROOT / "data/processed/hydro/E2_hydro_long.csv",
               REP / "WP07_QUP_ENSEMBLE.csv", REP / "WP07_RAINFALL_ENSEMBLE.parquet"]
    if raw_im:
        wp11_in += [raw_im[0], raw_im[-1]]
    wp11_in += sorted((ROOT / "runs/plan24_r2/P24R2-WP07-CACHE").glob("*.npy"))
    m11 = common_fields("WP11", files(wp11_in), files(wp11_out), dict(
        conclusions=dict(
            east_p_boundary="DO_NOT_ADD",
            control_volume="KEEP_C0_BOUNDARY__NO_EAST_P__NO_DOUBLE_COUNT",
            source_basin_cells=159550, source_basin_inside_c0_cells=0,
            source_basin_inside_native_dem_cells=268, source_basin_inside_aoi_cells=804,
            through_station="80703500 那堪 (already C0 upstream QVAR)",
            imerg_unit="mm/hr", imerg_double_count="confirmed",
            imerg_catchment_288h_legacy_mm=502.178138,
            imerg_catchment_288h_corrected_mm=251.089068,
            c0_formal_inputs_modified="no",
            no_product_averaging=True, fy4a="unavailable", rain_gauges="unavailable"),
        raw_inputs=dict(imerg_glob="data/raw/imerg/E2/*.HDF5", n_files=len(raw_im),
                        full_manifest_sha256=C.sha256(ROOT / "data/raw/imerg/E2/manifest.json"),
                        note="first/last HDF5 hashed; full 593-file manifest is itself hashed; 576 were used"),
        stop="no east P; no rainfall re-injection; no C0/forcing edits; await human review",
    ))
    C.write_json(C.MAN / "wp11_manifest.json", m11)

    # ------------- WP15
    wp15_out = [REP / "WP15_MASS_LEDGER_AND_METRIC_CONTRACT.md",
                REP / "WP15_INTERVAL_CONTRIBUTIONS.csv",
                REP / "WP15_BOUNDARY_INTEGRATION.csv",
                REP / "WP15_LEDGER_SUMMARY.json",
                ROOT / "config/experiments/plan24_r2/future_event_metric_contract.yaml"]
    wp15_in = [RUN / "eval_official.json", RUN / "res.mass", RUN / "start.wd",
               RUN / "net_rain.rain", RUN / "model.bdy", RUN / "run.log",
               RUN / "manifest.json", RUN / "res-0480.wd",
               AUD / "plan23_mass_summary.json", AUD / "plan23_mass_summary_cpp.json",
               AUD / "plan23_mass_terms.csv", AUD / "plan23_mass_steps.csv",
               AUD / "plan23_final_H.f32",
               REP / "P24R2_02_boundary_ledger_prod.csv",
               REP / "WP09_MASS_BALANCE_RECONCILIATION.md", REP / "WP09_TIME_AXIS_CONTRACT.json",
               REP / "WP09_INTERNAL_LEDGER.csv", REP / "WP09_EXTERNAL_LEDGER.csv",
               REP / "WP09_BOUNDARY_LEDGER.csv", REP / "WP09_GAP_DECOMPOSITION.csv"]
    wp15_in += sorted(RUN.glob("res-*.Qy"))[:1] + sorted(RUN.glob("res-*.Qy"))[-1:]
    m15 = common_fields("WP15", files(wp15_in), files(wp15_out), dict(
        formal=dict(emass=0.002465, residual_m3=-4915552.8, s11_pass=False,
                    threshold=0.001, v0=212525017.5, v_end=695570000.0,
                    qin=1498090651.1, rain=496070338.5, qout=1506200454.3),
        internal=dict(R_step_sum=3842.4631415804392, drycheck=289026.434, clip=0.0332,
                      face_mismatch_reference=249705.069),
        decomposition=dict(clock=-2162421.8737234157, sampling=-3049406.8449364584,
                           dv_rounding=3406.952685419512, drycheck_plus_clip=289026.4672291789,
                           R_step=3842.4631415804392,
                           reconstruction_error=-2.4847963686625008e-9,
                           intervals=481),
        production_ledger_distinction=dict(file="P24R2_02_boundary_ledger_prod.csv",
                                           v0_used=212530000.0, official_v0=212525017.5,
                                           residual=-4920535.3356, emass=0.002467471),
        future_contract="config/experiments/plan24_r2/future_event_metric_contract.yaml (DRAFT, E3 only)",
        stop="E2 result unchanged; no gate change; await human review",
    ))
    C.write_json(C.MAN / "wp15_manifest.json", m15)
    print("wrote manifests", [(p.name, C.sha256(p)) for p in
                              [C.MAN / "wp10_manifest.json", C.MAN / "wp11_manifest.json", C.MAN / "wp15_manifest.json"]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
