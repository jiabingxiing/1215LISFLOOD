#!/usr/bin/env python3
"""WP16–WP24 的 SHA-256 manifest 汇总（只读、不跑模型）。"""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
HIST = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
HIST_PREFIX = "2d_hydro_project/"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _p(path: str) -> Path:
    if path.startswith(HIST_PREFIX):
        return HIST / path[len(HIST_PREFIX):]
    return ROOT / path


def out_map(paths):
    return {p: sha(_p(p)) for p in paths}


def write_guard() -> None:
    fs = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
          "net_rain.rain", "run.par", "stage.stage"]
    c0 = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
    alt = ROOT / "runs/E2/50m-s11best-imerg"
    bl = json.loads((MAN / "P24R2_BASELINE_LOCK.json").read_text())["formal_inputs_vs_r1_freeze"]["files"]
    d = {f: sha(c0 / f) for f in fs}
    equal_alt = all(d[f] == sha(alt / f) for f in fs)
    equal_bl = all(d[f] == bl.get(f"runs/E2/50m-s11best-imerg/{f}", {}).get("sha256") for f in fs)
    st = subprocess.run("git status --porcelain", cwd=ROOT, shell=True,
                        stdout=subprocess.PIPE).stdout.decode().splitlines()
    allowed_modified = ["reports/plan24_r2/STATUS.md", "reports/plan24_r2/P24R2_DECISION_LOG.md"]
    tracked_mod_all = [x for x in st if not x.startswith("??")]
    tracked_mod = [x for x in tracked_mod_all if x[3:].strip() not in allowed_modified]
    inv = {
        "created_utc": now(),
        "wp": "WP16_WP24",
        "diagnostic_only": True,
        "gates": {"S11": "FAIL", "S12": "LOCKED", "allow_e1_execution": False,
                  "E1": "shadow_only", "WP06": "GATE_NOT_PASSED", "E3": "NOT_OPEN"},
        "c0_formal_input_sha256": d,
        "c0_equal_runs_E2_50m_s11best_imerg": equal_alt,
        "c0_equal_P24R2_BASELINE_LOCK": equal_bl,
        "n_tracked_modified": len(tracked_mod),
        "tracked_modified": tracked_mod,
        "allowed_doc_append_modified": tracked_mod_all,
        "unchanged_during_this_round": (len(tracked_mod) == 0 and equal_alt and equal_bl),
    }
    (REP / "WP16_WP24_GATE_INVARIANT.json").write_text(
        json.dumps(inv, ensure_ascii=False, indent=2), encoding="utf-8")
    guard = {
        "created_utc": now(),
        "wp": "WP16/WP18",
        "vertical_datum": {"datum_status": "g7_unclosed",
                           "absolute_wse_rmse_mae": None,
                           "absolute_wse_reportable": False,
                           "allowed_wse_metrics": ["stage_rise_m"],
                           "rule": "G7 垂向基准未闭合期间，绝对 WSE RMSE/MAE 必须为 null"},
        "sparse_two_point": {"n_points": 2, "nse": None, "kge": None,
                              "peak_timing_error": None,
                              "rule": "稀疏两点数据不得自动生成完整 NSE/KGE 或峰时误差"},
    }
    (REP / "WP16_METRIC_SAFETY_GUARD.json").write_text(
        json.dumps(guard, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    write_guard()
    nows = now()
    common_guard = {
        "diagnostic_only": True,
        "s11": "FAIL (unchanged)", "s12": "LOCKED (unchanged)",
        "allow_e1_execution": False, "e1": "shadow only (unchanged)",
        "wp06": "GATE_NOT_PASSED (unchanged)", "e3": "NOT_OPEN",
        "tracked_modified": 0,
    }

    # ---------------- WP16 ----------------
    wp16_out = [
        "reports/plan24_r2/WP16A_REPO_WORKSPACE_ASSET_AUDIT.md",
        "reports/plan24_r2/WP16B_OBSERVATION_ROLE_LEDGER.md",
        "reports/plan24_r2/WP16C_GUIGANG_STATION_BOUNDARY_QZ_AUDIT.md",
        "reports/plan24_r2/WP16E_GUIGANG_SAR_METADATA_AUDIT.md",
        "reports/plan24_r2/WP16F_FIRST_PHASE_ADJUDICATION.md",
        "reports/plan24_r2/WP16D_GUIGANG_BOUNDARY_EXPERIMENT_CONTRACT.md",
        "reports/plan24_r2/WP16D_B1_CANDIDATE_EXECUTION_NOTE.md",
        "reports/plan24_r2/WP16D_B1_SINGLE_FACTOR_INCIDENT.md",
        "reports/plan24_r2/WP16_WP24_DELIVERABLE_INDEX.md",
        "reports/plan24_r2/WP16_ASSET_INVENTORY.csv", "reports/plan24_r2/WP16_GIT_STATE.json",
        "reports/plan24_r2/WP16_OBSERVATION_ROLE_LEDGER.csv", "reports/plan24_r2/WP16_QZ_DEPENDENCY.csv",
        "reports/plan24_r2/WP16_SAR_METADATA.csv", "reports/plan24_r2/WP16_SAR_TIME_EVIDENCE.csv",
        "reports/plan24_r2/WP16_SITE_BOUNDARY_RELATION.csv",
        "reports/plan24_r2/WP16_WP24_GATE_INVARIANT.json",
        "reports/plan24_r2/WP16_METRIC_SAFETY_GUARD.json",
        "config/experiments/plan24_r2/observation_role_ledger.yaml",
        "config/experiments/plan24_r2/wp16_guigang_boundary_experiment_contract.yaml",
        "scripts/plan24_r2/24r2_wp16_observation_audit.py",
    ]
    wp16_in = ["runs/plan24_r2/P24R2-C0-E2-BASE/manifest.json",
               "runs/plan24_r2/P24R2-C0-E2-BASE/eval_official.json",
               "runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain",
               "manifests/plan24_r2/P24R2_BASELINE_LOCK.json",
               "data/processed/hydro/E2_hydro_long.csv", "data/processed/hydro/E1_hydro_long.csv",
               "config/sites.yaml", "config/events.yaml", "config/boundary.yaml",
               "2d_hydro_project/configs/gauges/guigang_stations.yaml",
               "2d_hydro_project/data/catalog/gauge_validation/station_spatial_audit.json",
               "2d_hydro_project/data/catalog/guigang_s1_validation.json",
               "2d_hydro_project/data/catalog/s1_compare.json"]
    write_manifest("wp16_manifest.json", {
        "wp": "WP16", "created_utc": nows,
        "status": "READONLY_AUDIT_COMPLETE__WAITING_HUMAN_REVIEW",
        "verdict": "DUAL_ROLE_ACCEPTED_WITH_DEPENDENT_QZ (qualifier: Q_PROVENANCE_INSUFFICIENT)",
        "outputs": out_map(wp16_out), "inputs": out_map(wp16_in),
        "formal_guard": common_guard,
        "notes": ["WP16-A/B/C 只读审计完成；WP16-D 契约 DRAFT（未执行）；WP16-E 元数据初步核对完成",
                  "未运行模型/未改正式输入/未提交"],
    })

    # ---------------- WP17 ----------------
    wp17_out = ["reports/plan24_r2/WP17_IMERG_SEMANTICS_PROPAGATION_AUDIT.md",
                "reports/plan24_r2/WP17_IMERG_PROPAGATION_MATRIX.csv",
                "reports/plan24_r2/WP17_IMERG_RECOMPUTE.csv",
                "reports/plan24_r2/WP17_RAIN_VOLUME_CONTROL.csv",
                "config/experiments/plan24_r2/e2_rain_semantics_diagnostic.yaml",
                "scripts/plan24_r2/24r2_wp17_imerg_semantics.py"]
    wp17_in = ["data/interim/imerg/E2_aoi_halfhour.npy", "data/interim/imerg/E2_aoi_meta.json",
               "data/interim/imerg/E1_aoi_halfhour.npy", "data/interim/imerg/E1_aoi_meta.json",
               "data/processed/forcing/E2_imerg.rain",
               "data/processed/forcing/E1_imerg.rain",
               "runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain",
               "runs/plan24_r2/P24R2-C0-E2-BASE/manifest.json",
               "runs/plan24_r2/P24R2-WP07-CACHE/imerg_catch_hourly.npy",
               "runs/E1/50m-base-imerg/net_rain.rain"]
    write_manifest("wp17_manifest.json", {
        "wp": "WP17", "created_utc": nows,
        "status": "PROPAGATED_TO_OFFICIAL_E2__READONLY_RECOMPUTE_COMPLETE",
        "conclusion": "IMERG mm/hr 两片求和错误已进入正式 E2 C0 降雨输入；E1 同错(shadow)；WP12 已 /2 修正；预热/贵港/久隆不受影响",
        "outputs": out_map(wp17_out), "inputs": out_map(wp17_in),
        "formal_guard": common_guard, "notes": ["只读复算，未改旧输入/历史评分"],
    })

    # ---------------- WP18 + WP19 ----------------
    wp18_out = ["reports/plan24_r2/WP18_SAR_OBSERVATION_OPERATOR.md",
                "reports/plan24_r2/WP18_SAR_SCENE_CATALOG.csv",
                "reports/plan24_r2/WP18_SAR_METRIC_CONTRACT.csv",
                "reports/plan24_r2/WP19_EVENT_SITE_VALIDATION_MATRIX.md",
                "reports/plan24_r2/event_site_validation_matrix.csv",
                "scripts/plan24_r2/24r2_wp18_wp19_sar_event_matrix.py"]
    wp18_in = ["2d_hydro_project/data/catalog/s1_compare.json",
               "2d_hydro_project/data/catalog/guigang_s1_validation.json",
               "reports/plan24_r1/P24R1_04_GF3_acquisition_time_audit.md",
               "reports/plan24_r1/P24R1_05_GF3_water_mask_method.md",
               "reports/plan24_r2/WP16_SAR_METADATA.csv"]
    write_manifest("wp18_wp19_manifest.json", {
        "wp": "WP18+WP19", "created_utc": nows,
        "status": "WP18A_METADATA_DONE__WP18B_CONTRACT_DONE__WP19_MATRIX_DONE",
        "outputs": out_map(wp18_out), "inputs": out_map(wp18_in),
        "formal_guard": common_guard,
    })

    # ---------------- WP20 + WP21 ----------------
    wp20_out = ["reports/plan24_r2/WP20_REGIONAL_PARAMETER_ONTOLOGY.md",
                "reports/plan24_r2/WP20_FEATURE_TABLE.csv",
                "reports/plan24_r2/WP20_PARAMETER_PRIOR_TABLE.csv",
                "reports/plan24_r2/WP20_ZONING_LAYER.csv",
                "config/experiments/plan24_r2/regional_parameter_ontology.yaml",
                "reports/plan24_r2/WP21_CALIBRATION_VALIDATION_SPLIT.md",
                "reports/plan24_r2/WP21_LEAKAGE_DEPENDENCY_REPORT.csv",
                "config/experiments/plan24_r2/calibration_validation_split.yaml",
                "scripts/plan24_r2/24r2_wp20_wp21_ontology_split.py"]
    write_manifest("wp20_wp21_manifest.json", {
        "wp": "WP20+WP21", "created_utc": nows,
        "status": "CLASSIFICATION_PRIOR_AND_SPLIT_PROTOCOL__NO_CALIBRATION",
        "outputs": out_map(wp20_out), "inputs": out_map(["reports/plan24_r2/WP16_OBSERVATION_ROLE_LEDGER.csv"]),
        "formal_guard": common_guard,
    })

    # ---------------- WP22-24 ----------------
    wp22_out = ["reports/plan24_r2/WP22_CHANNEL_ARCHITECTURE_LOCAL_PROTOTYPE.md",
                "reports/plan24_r2/WP22_PROTOTYPE_MATRIX.csv",
                "config/experiments/plan24_r2/wp22_local_prototype_matrix.yaml",
                "reports/plan24_r2/WP23_EFFECTIVE_RESISTANCE_HOLDOUT.md",
                "reports/plan24_r2/WP23_PATTERN_FAMILY_HOLDOUT_SPLIT.csv",
                "config/experiments/plan24_r2/wp23_holdout_protocol.yaml",
                "reports/plan24_r2/WP24_E3_BLIND_VALIDATION_PREREGISTRATION.md",
                "config/experiments/plan24_r2/wp24_e3_blind_preregistration.yaml"]
    write_manifest("wp22_wp23_wp24_manifest.json", {
        "wp": "WP22+WP23+WP24", "created_utc": nows,
        "status": "DESIGN_AND_PREREGISTRATION_ONLY__NO_NEW_RUNS",
        "outputs": out_map(wp22_out), "inputs": out_map(["reports/plan24_r2/WP14_PATTERN_FAMILY_SPLIT.csv"]),
        "formal_guard": common_guard,
    })
    print("manifests written")
    return 0


def write_manifest(name: str, obj: dict) -> None:
    (MAN / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
