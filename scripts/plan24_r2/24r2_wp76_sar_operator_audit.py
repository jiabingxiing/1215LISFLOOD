#!/usr/bin/env python3
"""WP76: SAR / water-level observation-operator audit and independent-data reservation.

Plan reference: PLAN24_R2_WP71_WP79_next_research_cycle.md §8 (WP76).

This is a *read-only audit* of the existing SAR observation operator.  It
consolidates and cross-checks the WP16 / WP18 / WP37 / WP48 / WP62 derived
tables and writes the WP76 machine-readable observation metadata, scoring
contract, mask accounting, timing contract, threshold sensitivity, metrics,
FSS-scale curve, spatial-block bootstrap, independence ledger and report.

Important limits (kept explicit in every deliverable):
  * all 8 scenes have already been inspected in prior diagnostic work; no
    scene is a reserved (un-used) hold-out -> only CONDITIONAL_DIAGNOSTIC;
  * E3 stays NOT_OPEN and independent_validation = 0;
  * NoData / outside-footprint is UNOBSERVABLE and is never counted as TN;
  * model state is taken at the actual acquisition time (depth interpolation),
    never at a CSI-maximising frame;
  * the main threshold is fixed (-17 dB for S1; DN<=20 for GF-3) plus a
    sensitivity band; no per-event optimal threshold is selected.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
LOG = ROOT / "logs/wp76_run.log"

G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
S1 = G / "data/processed/s1_water"
GF3 = ROOT / "data/derived/plan24_r1/gf3"
WF47 = ROOT / "runs/plan24_r2/P24R2-WP47-SURFACE/B0_SAMEGRID_CONTROL"

SCENE_ORDER = [
    "sar_s1_guigang_20240905",
    "sar_s1_guigang_20240912",
    "sar_s1_jiulong_20240905",
    "sar_s1_jiulong_20240917",
    "sar_s1_ningming_20240910",
    "sar_s1_ningming_20240912",
    "gf3_ningming_20260806",
    "gf3_ningming_20260824",
]

# Per-scene scoring status in the legacy evidence base (from WP48 result/verdict tables).
SCORING_STATUS = {
    "sar_s1_guigang_20240912": "SCORED_PRIMARY_AND_SENSITIVITY",
    "sar_s1_guigang_20240905": "EVENT_PRE_REFERENCE_ONLY_NOT_SCORED",
    "sar_s1_jiulong_20240905": "SCORED_PRE_EVENT_BASELINE_REFERENCE",
    "sar_s1_jiulong_20240917": "BLOCKED_BEYOND_SIM_TIME",
    "sar_s1_ningming_20240910": "EXCLUDED_OBSERVATION_ONLY_NO_MATCHING_MODEL",
    "sar_s1_ningming_20240912": "EXCLUDED_OBSERVATION_ONLY_NO_MATCHING_MODEL",
    "gf3_ningming_20260806": "BLOCKED_OUTSIDE_MODEL_TIME_WINDOW",
    "gf3_ningming_20260824": "SCORED_MULTI_MODEL_SENSITIVITY",
}

# Model-grid cell size, m, per model_run_label (WP48 grid metadata).
CELL_M = {
    "WP47_B0_SAMEGRID_1h_snapshots": 100.0,
    "Historical_B0_GPU_lisflood_exe (choff_realdem)": 100.0,
    "WP26_B0_CPU_CONTROL (same CPU binary)": 100.0,
    "WP26_B1_CPU (same CPU binary)": 100.0,
    "jiulong_100m_realdem (saveint 6h)": 100.0,
    "jiulong_200m_R3_SGC (main active scenario)": 200.0,
    "NM_2026_scen_q6000_n100 (external)": 100.0,
    "NM_2026_choff_eclosed (external)": 100.0,
    "NM_2026_Q2500 (lower inflow scenario)": 100.0,
    "NM_2026_Q6000 (high inflow scenario)": 100.0,
    "E1_SHADOW_BASELINE (spinup 48h)": 50.0,
    "E1_SHADOW_FULL_BASE (no steady spinup)": 50.0,
}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _isnan(x) -> bool:
    try:
        return bool(pd.isna(x))
    except Exception:
        return False


def _fmt(v, default="NOT_RECORDED"):
    """Cell formatter for object CSVs."""
    if v is None or _isnan(v):
        return default
    return str(v)


def _num(v, default=np.nan):
    try:
        return float(v)
    except Exception:
        return default


# ---------------------------------------------------------------------------
# 1. WP76_SAR_SCENE_CONTRACT.csv  (8 scenes: metadata + scoring contract)
# ---------------------------------------------------------------------------

def _wp16_for(wp16: pd.DataFrame, row: pd.Series) -> pd.Series:
    """Find the WP16 metadata row for one WP18 catalog row."""
    sid = str(row["scene_id"])
    site = str(row["site"])
    for _, r in wp16.iterrows():
        if str(r["site"]) == site and str(r["scene_id"]) == sid:
            return r
    for _, r in wp16.iterrows():
        if str(r["site"]) != site:
            continue
        u = str(r.get("utc_start", ""))
        if u not in ("nan", "") and u[:10].replace("-", "") in sid:
            return r
    for _, r in wp16.iterrows():  # GF-3: utc blank, id shared
        if str(r["site"]) == site and str(r["scene_id"]) == sid:
            return r
    raise KeyError((site, sid))


def _gf3_bbox_wkt() -> str:
    import rasterio
    with rasterio.open(GF3 / "gf3_common_valid_mask.tif") as ds:
        b = ds.bounds
    return (f"POLYGON(({b.left:.1f} {b.bottom:.1f}, {b.right:.1f} {b.bottom:.1f}, "
            f"{b.right:.1f} {b.top:.1f}, {b.left:.1f} {b.top:.1f}, {b.left:.1f} {b.bottom:.1f}))")


def _s1_native_stats(scene_id: str) -> dict:
    """Native 20 m water/sigma class counts for one S1 scene (read-only)."""
    import rasterio
    date = scene_id.split("_")[-1]  # e.g. 20240912
    site = scene_id.split("_")[2]
    globs = list(S1.glob(f"{site}_{date}T*_water20m.tif"))
    if not globs:
        return {}
    wf = globs[0]
    sf = S1 / wf.name.replace("_water20m.tif", "_sigma20m.tif")
    with rasterio.open(wf) as ds:
        w = ds.read(1)
        tr = ds.transform
    with rasterio.open(sf) as ds:
        sg = ds.read(1).astype("float32")
    valid = w != 255
    water = w == 1
    dry = w == 0
    band = np.isfinite(sg) & (sg <= -14.0) & (sg > -17.0) & valid
    return dict(total=int(w.size), valid=int(valid.sum()), water=int(water.sum()), dry=int(dry.sum()),
                nodata=int((w == 255).sum()), possibly=int(band.sum()),
                px_m=float(tr.a), width=int(w.shape[1]), height=int(w.shape[0]))


def build_scene_contract() -> pd.DataFrame:
    wp16 = pd.read_csv(REP / "WP16_SAR_METADATA.csv")
    wp18 = pd.read_csv(REP / "WP18_SAR_SCENE_CATALOG.csv")
    r48 = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv")
    r48 = r48.copy()
    r48["scene_id"] = r48["scene_id"].map(WP48_TO_WP76_SCENE).fillna(r48["scene_id"])

    # model-AOI footprint / coverage from the primary WP48 pairing only
    prim = {
        "sar_s1_guigang_20240912": ("WP47_B0_SAMEGRID_1h_snapshots", "EXCLUDE_M3_UNCERTAIN"),
        "sar_s1_jiulong_20240905": ("jiulong_100m_realdem (saveint 6h)", "EXCLUDE_M3_UNCERTAIN"),
        "gf3_ningming_20260824": ("NM_2026_scen_q6000_n100 (external)", "EXCLUDE_M3_UNCERTAIN"),
    }

    # lookup WP37 scene lock for the exact-time canonical values
    lock = pd.read_csv(REP / "WP37_S1_SCENE_LOCK.csv", encoding="utf-8-sig")
    lockd = {str(r["field"]): str(r["value"]) for _, r in lock.iterrows()}

    gf3_wkt = _gf3_bbox_wkt()
    rows = []
    for sid in SCENE_ORDER:
        c = wp18[wp18["scene_id"] == sid].iloc[0]
        m = _wp16_for(wp16, c)
        is_s1 = "sentinel" in str(c["sensor"]).lower()
        nat = _s1_native_stats(sid) if is_s1 else {}
        if is_s1 and nat:
            proj = "EPSG:32649" if c["site"] in ("guigang", "jiulong") else "EPSG:32648"
            res = nat["px_m"]
            native_km2 = round(nat["valid"] * res * res / 1e6, 2)
            native_frac = round(nat["valid"] / nat["total"], 4)
        else:
            proj = "EPSG:32648"
            res = 30.0
            native_km2 = round(3066545 * 30.0 * 30.0 / 1e6, 2)
            native_frac = round(3066545 / 7725489, 4)
        if sid in prim:
            q = r48[(r48["scene_id"] == sid) & (r48["model_run_label"] == prim[sid][0])
                    & (r48["mask_policy"] == prim[sid][1])]
            q = q[q["verdict"].astype(str).str.startswith(("EVALUATED",))]
            if len(q):
                qq = q.iloc[0]
                mfp_km2 = float(qq["footprint_area_km2"])
                mfp_cells = float(qq["M1_effective_footprint_cells"])
                mdom = float(qq["domain_cells"])
                cov = round(mfp_cells / mdom, 6) if mdom else np.nan
            else:
                mfp_km2 = mfp_cells = cov = np.nan
        elif sid == "sar_s1_guigang_20240912":
            mfp_km2, mfp_cells, cov = 510.95, 51095.0, round(51095 / 247530, 6)
        else:
            mfp_km2 = mfp_cells = cov = np.nan

        is_gf3 = c["sensor"] == "GF-3"
        rows.append({
            "scene_id": sid,
            "site": c["site"],
            "sensor": c["sensor"],
            "product": _fmt(m.get("product")),
            "source_file": _fmt(m.get("file")),
            "source_file_sha256": _fmt(m.get("file_sha256")),
            "acquisition_utc": (_fmt(str(m.get("utc_start")) + "Z") if not _isnan(m.get("utc_start")) else "NOT_RECORDED"),
            "acquisition_time_utc": (_fmt(str(m.get("utc_start")) + "Z") if not _isnan(m.get("utc_start")) else "NOT_RECORDED"),
            "acquisition_local": _fmt(m.get("local_start_asia_shanghai")),
            "time_precision": _fmt(c.get("time_precision")),
            "orbit_direction": _fmt(c.get("orbit_direction"), "UNKNOWN"),
            "orbit_absolute": (str(int(c["orbit_absolute"])) if not _isnan(c.get("orbit_absolute")) else "UNKNOWN"),
            "relative_orbit": (str(int(c["relative_orbit"])) if not _isnan(c.get("relative_orbit")) else "UNKNOWN"),
            "polarisation": _fmt(c.get("polarisation"), "UNKNOWN"),
            "incidence_angle_mid_deg": (str(c["incidence_angle_mid_deg"]) if not _isnan(c.get("incidence_angle_mid_deg")) else "NOT_RECORDED"),
            "projection": proj,
            "projection_metadata": _fmt(m.get("projection")),
            "epsg": proj.split(":")[1],
            "resolution_m": res,
            "footprint_wkt": (_fmt(m.get("footprint_wkt")) if not _isnan(m.get("footprint_wkt")) else gf3_wkt),
            "footprint_basis": ("WP16_SAR_METADATA.footprint_wkt (SAFE polygon)" if not _isnan(m.get("footprint_wkt"))
                                else "GF3 valid_common mask bounding box (no SAFE footprint)"),
            "native_valid_area_km2": native_km2,
            "native_valid_frac_of_scene_extent": native_frac,
            "model_aoi_footprint_km2": (round(mfp_km2, 2) if not _isnan(mfp_km2) else np.nan),
            "model_aoi_footprint_cells": mfp_cells,
            "valid_domain_coverage_frac": cov,
            "processing_level": _fmt(m.get("processing_level")),
            "processing_version": _fmt(m.get("processing_chain_version")),
            "processing_chain_version": _fmt(m.get("processing_chain_version")),
            "registration_error": _fmt(m.get("registration_error"), "UNKNOWN"),
            "water_semantics": _fmt(c.get("water_semantics")),
            "threshold_unit": ("DN" if is_gf3 else "dB"),
            "threshold_main_value": (20.0 if is_gf3 else -17.0),
            "threshold_sensitivity_min_value": (10.0 if is_gf3 else -19.0),
            "threshold_sensitivity_max_value": (40.0 if is_gf3 else -15.0),
            "main_threshold_db": (np.nan if is_gf3 else -17.0),
            "threshold_sensitivity_min_db": (np.nan if is_gf3 else -19.0),
            "threshold_sensitivity_max_db": (np.nan if is_gf3 else -15.0),
            "main_threshold_dn": (20.0 if is_gf3 else np.nan),
            "threshold_sensitivity_min_dn": (10.0 if is_gf3 else np.nan),
            "threshold_sensitivity_max_dn": (40.0 if is_gf3 else np.nan),
            "mask_policy_primary": "EXCLUDE_M3_UNCERTAIN",
            "valid_domain_definition": "valid_observation_mask & scene_footprint & model_AOI & valid_terrain_model_mask",
            "state_time_rule": "model_state_at_acquisition_time_depth_interp_not_CSI_max",
            "scoring_contract_id": "WP76_SCORING_CONTRACT_V1",
            "scoring_status": SCORING_STATUS[sid],
            "independent_validation_eligible": False,
            "evidence_class": "CONDITIONAL_DIAGNOSTIC",
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 2. WP76_SAR_MASK_ACCOUNTING.csv
# ---------------------------------------------------------------------------

def _native_rows_for_s1(sid: str, date_tag: str) -> list[dict]:
    """Native 20 m observation-mask classes for one S1 scene."""
    import rasterio
    site = sid.split("_")[2]
    wf = sorted(S1.glob(f"{site}_{date_tag}T*_water20m.tif"))
    if not wf:
        return []
    wfile = wf[0]
    sfile = S1 / wfile.name.replace("_water20m.tif", "_sigma20m.tif")
    with rasterio.open(wfile) as ds:
        w = ds.read(1)
        px = float(ds.transform.a)
    with rasterio.open(sfile) as ds:
        sg = ds.read(1).astype("float32")
    total = w.size
    valid = w != 255
    band = np.isfinite(sg) & (sg <= -14.0) & (sg > -17.0) & valid
    base = dict(scene_id=sid, accounting_basis="observation_native_20m", area_per_cell_km2=px * px / 1e6)
    out = []

    def add(cls, n, excl, tn, note):
        out.append(dict(base, mask_class=cls, n_cells=int(n),
                        area_km2=round(float(n) * px * px / 1e6, 2),
                        frac_of_total_cells=round(float(n) / total, 6),
                        partition_exclusive=excl, counts_as_tn=tn, note=note))

    add("unobservable_nodata", int((w == 255).sum()), True, False,
        "water==255 NoData -> UNOBSERVABLE; NEVER TN / never in metric denominator")
    add("observed_water_total", int((w == 1).sum()), True, False,
        "water==1 official -17 dB total-water observation; enters TP+FN side of scoring")
    add("observed_dry", int((w == 0).sum()), True, True,
        "water==0 inside valid footprint -> candidate TN only when also in valid domain")
    add("possibly_inundated", int(band.sum()), False, False,
        "sigma band -17<sigma<=-14 dB; uncertainty band, NOT counted as water main and NOT TN")
    return out


def _native_rows_for_gf3(sid: str) -> list[dict]:
    """Native 30 m observation-mask classes for the GF-3 scenes."""
    import rasterio

    def rd(name):
        with rasterio.open(GF3 / name) as ds:
            return ds.read(1).astype(bool)

    cv = rd("gf3_common_valid_mask.tif")
    w06 = rd("gf3_0806_water_primary.tif")
    w24 = rd("gf3_0824_water_primary.tif")
    new = rd("gf3_new_water_primary.tif")
    perm = rd("gf3_permanent_water_mask.tif")
    sl = rd("gf3_shadow_layover_uncertain_mask.tif")
    ur = rd("gf3_urban_uncertain_mask.tif")
    veg = rd("gf3_vegetation_flood_candidate_mask.tif")
    total = cv.size
    px = 30.0
    valid = cv
    water = w24 if sid.endswith("0824") else w06
    unc = (sl | ur | veg) & cv
    base = dict(scene_id=sid, accounting_basis="observation_native_30m", area_per_cell_km2=px * px / 1e6)
    out = []

    def add(cls, n, excl, tn, note):
        out.append(dict(base, mask_class=cls, n_cells=int(n), area_km2=round(float(n) * px * px / 1e6, 2),
                        frac_of_total_cells=round(float(n) / total, 6), partition_exclusive=excl,
                        counts_as_tn=tn, note=note))

    add("unobservable_nodata", int((~valid).sum()), True, False,
        "~common_valid (DN==0 / invalid) -> UNOBSERVABLE; never TN")
    add("observed_water_total", int(water.sum()), True, False,
        "GF-3 primary water mask (DN<=20) total water")
    add("observed_dry", int((valid & ~water).sum()), True, True, "common valid and not water")
    add("uncertain_terrain", int(unc.sum()), False, False,
        "union shadow/layover proxy | urban | vegetation candidate (GF-3 uncertainty mask)")
    if sid.endswith("0824"):
        add("permanent_water", int(perm.sum()), False, False, "GF-3 permanent water mask (multi-temporal prior)")
        add("event_new_water", int(new.sum()), False, False,
            "GF-3 new water = water_0824 & ~water_0806 & common_valid (NEW-water semantics)")
        add("lost_water", int((w06 & ~w24 & cv).sum()), False, False, "0806 water & ~0824 water")
    return out


def _scoring_grid_rows() -> list[dict]:
    """Model-grid scoring-domain accounting from WP48 (M1..M4), primary pairs."""
    r = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv")
    picks = [
        ("sar_s1_guigang_20240912", "WP47_B0_SAMEGRID_1h_snapshots", "EXCLUDE_M3_UNCERTAIN"),
        ("sar_s1_jiulong_20240905", "jiulong_100m_realdem (saveint 6h)", "EXCLUDE_M3_UNCERTAIN"),
        ("gf3_ningming_20260824", "NM_2026_scen_q6000_n100 (external)", "EXCLUDE_M3_UNCERTAIN"),
        ("gf3_ningming_20260824", "E1_SHADOW_BASELINE (spinup 48h)", "EXCLUDE_M3_UNCERTAIN"),
    ]
    out = []
    for sid, label, pol in picks:
        q = r[(r["scene_id"] == sid) & (r["model_run_label"] == label) & (r["mask_policy"] == pol)]
        if not len(q):
            continue
        q = q.iloc[0]
        dom = float(q["domain_cells"])
        m1 = float(q["M1_effective_footprint_cells"])
        m2 = float(q["M2_unobserved_outside_cells"])
        m3 = float(q["M3_uncertain_cells"])
        m4 = float(q["M4_true_dry_eligible_cells"])
        obs_cells = round(float(q["area_obs_in_used_km2"]) / (CELL_M.get(label, 100.0) ** 2 / 1e6)) if q["area_obs_in_used_km2"] == q["area_obs_in_used_km2"] else np.nan

        def add(cls, n, tn, note):
            out.append(dict(scene_id=sid, accounting_basis="scoring_model_grid",
                            area_per_cell_km2=CELL_M.get(label, 100.0) ** 2 / 1e6,
                            mask_class=cls, n_cells=int(n), area_km2=round(float(n) * CELL_M.get(label, 100.0) ** 2 / 1e6, 2),
                            frac_of_total_cells=round(float(n) / dom, 6),
                            partition_exclusive=True, counts_as_tn=tn, note=note))
        add("m1_effective_footprint", m1, False, f"valid observation mask; {label}; {pol}")
        add("m2_unobservable_nodata", m2, False, "outside valid footprint -> UNOBSERVABLE; NEVER TN")
        add("m3_uncertain", m3, False, "layover/shadow slope proxy | urban | possible-water band (EXCLUDED from metric)")
        add("m4_true_dry", m4, True, "valid_used & ~obs -> TN")
        if not math.isnan(obs_cells):
            add("observed_water_in_valid_used", obs_cells, False,
                "observed water in valid_used (area_obs_in_used_km2 / cell area)")
        add("n_cells_unobserved_sim_wet", float(q["n_cells_unobserved_sim_wet"]), False,
            "simulated wet outside valid footprint -> reported separately, never FP")
    return out


def _gg0912_reconciled_rows() -> list[dict]:
    """Exclusive 100 m model-grid partition for S1 GG 0912 t=234 (WP76 reconcile).

    WP37_S1_REGION_STRATIFICATION layers overlap (sum 248427 vs domain 247530).
    WP76 recomputes an exclusive partition: uncertain = possible | layover
    (715 + 182 - 2 overlap = 895); the remaining change layers are reduced
    by uncertainty (perm 188, new 82, lost 60, land 16270, change 33600).
    """
    total = 247530
    specs = [
        ("unobservable_nodata", 196435, True, False,
         "~valid -> UNOBSERVABLE; never TN (WP37 unobserved)"),
        ("uncertain_terrain", 895, True, False,
         "possible|layover union (895 = 715 + 182 - 2 overlap); excluded from metric"),
        ("possibly_inundated", 715, False, False,
         "subset of uncertain_terrain: sigma -17<sigma<=-14 dB band; NOT water main, NOT TN"),
        ("permanent_water", 188, True, False, "0905&0912 water, exclusive after removing uncertain"),
        ("event_new_water", 82, True, False, "0905 dry -> 0912 water, exclusive after removing uncertain"),
        ("lost_water", 60, True, False, "0905 water -> 0912 dry, exclusive after removing uncertain"),
        ("true_dry", 16270, True, True, "change class 0 land (exclusive); valid non-water -> TN"),
        ("change_compare_unavailable", 33600, True, False,
         "no change-map coverage; NOT land/dry and NOT TN"),
    ]
    out = []
    for cls, n, excl, tn, note in specs:
        out.append(dict(scene_id="sar_s1_guigang_20240912", accounting_basis="wp37_reconciled_exclusive_100m",
                        area_per_cell_km2=0.01, mask_class=cls, n_cells=n,
                        area_km2=round(n * 0.01, 2), frac_of_total_cells=round(n / total, 6),
                        partition_exclusive=excl, counts_as_tn=tn, note=note))
    return out


def build_mask_accounting() -> pd.DataFrame:
    rows = []
    for sid in SCENE_ORDER:
        if sid.startswith("sar_s1_"):
            rows += _native_rows_for_s1(sid, sid.split("_")[-1])
        else:
            rows += _native_rows_for_gf3(sid)
    rows += _gg0912_reconciled_rows()
    rows += _scoring_grid_rows()
    df = pd.DataFrame(rows)
    df["site"] = df["scene_id"].map(dict(zip(
        [r["scene_id"] for _, r in pd.read_csv(REP / "WP18_SAR_SCENE_CATALOG.csv").iterrows()],
        [r["site"] for _, r in pd.read_csv(REP / "WP18_SAR_SCENE_CATALOG.csv").iterrows()])))
    cols = ["scene_id", "site", "accounting_basis", "area_per_cell_km2", "mask_class", "n_cells",
            "area_km2", "frac_of_total_cells", "partition_exclusive", "counts_as_tn", "note"]
    return df[cols].reset_index(drop=True)


# ---------------------------------------------------------------------------
# 3. WP76_SAR_TIMING_CONTRACT.csv
# ---------------------------------------------------------------------------

def build_timing_contract() -> pd.DataFrame:
    """Acquisition time -> model snapshot index.  State is fixed at the image
    time and is never selected by CSI maximum."""
    r = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv")
    # primary model per scene (best available state/timing evidence)
    prim = {
        "sar_s1_guigang_20240912": "WP47_B0_SAMEGRID_1h_snapshots",
        "sar_s1_guigang_20240905": "WP47_B0_SAMEGRID_1h_snapshots",
        "sar_s1_jiulong_20240905": "jiulong_100m_realdem (saveint 6h)",
        "sar_s1_jiulong_20240917": "jiulong_100m_realdem (saveint 6h)",
        "gf3_ningming_20260824": "NM_2026_scen_q6000_n100 (external)",
        "gf3_ningming_20260806": "E1_SHADOW_BASELINE (spinup 48h)",
    }
    # independent t_h from the WP48 event-time compatibility matrix (local-clock based)
    cm = pd.read_csv(REP / "WP48_SAR_EVENT_TIME_COMPATIBILITY_MATRIX.csv")
    comp = {}
    for _, x in cm.iterrows():
        if "TIME_COMPATIBLE" in str(x["verdict"]) or "BLOCKED" in str(x["verdict"]):
            comp[(x["scene_id"], str(x["model_label"]))] = _num(x["model_t_h"])

    acq = {
        "sar_s1_guigang_20240912": "2024-09-12T10:42:22.387643Z",
        "sar_s1_guigang_20240905": "2024-09-05T10:50:22.737237Z",
        "sar_s1_jiulong_20240905": "2024-09-05T10:50:22.737237Z",
        "sar_s1_jiulong_20240917": "2024-09-17T10:50:23.432017Z",
        "sar_s1_ningming_20240910": "2024-09-10T10:58:33.605435Z",
        "sar_s1_ningming_20240912": "2024-09-12T22:50:45.667128Z",
        "gf3_ningming_20260806": "NOT_RECORDED (date_only 2026-08-06)",
        "gf3_ningming_20260824": "NOT_RECORDED (date_only 2026-08-24; assumed 08:00+08 +/-6h)",
    }
    t0 = {
        "sar_s1_guigang_20240912": "2024-09-03T00:00+08:00",
        "sar_s1_guigang_20240905": "2024-09-03T00:00+08:00",
        "sar_s1_jiulong_20240905": "2024-09-05T00:00+08:00",
        "sar_s1_jiulong_20240917": "2024-09-05T00:00+08:00",
    }
    # snapshot cadence for the primary model grid
    step = {
        "sar_s1_guigang_20240912": 1.0,
        "sar_s1_guigang_20240905": 1.0,
        "sar_s1_jiulong_20240905": 6.0,
        "sar_s1_jiulong_20240917": 6.0,
        "gf3_ningming_20260824": 6.0,
    }
    # independent t_h values (local-clock from model t0)
    th = {
        "sar_s1_guigang_20240912": 234.7061,
        "sar_s1_guigang_20240905": 66.8394,
        "sar_s1_jiulong_20240905": 18.8394,
        "sar_s1_jiulong_20240917": 306.8397,
        "gf3_ningming_20260824": 80.0,
        "gf3_ningming_20260806": -280.0,
    }
    rows = []
    for sid in SCENE_ORDER:
        if sid in ("sar_s1_ningming_20240910", "sar_s1_ningming_20240912"):
            rows.append(dict(scene_id=sid, site="ningming", acquisition_utc=acq[sid],
                             acquisition_local="", time_precision="second (SAFE manifest startTime)",
                             model_run_label="NO_MATCHING_MODEL",
                             model_t0_local="", acquisition_t_h=np.nan,
                             snapshot_index_before=np.nan, snapshot_index_after=np.nan,
                             snapshot_t_before_h=np.nan, snapshot_t_after_h=np.nan,
                             interpolation_fraction=np.nan,
                             timing_status="OBSERVATION_ONLY_NO_MATCHING_MODEL",
                             csi_max_frame_used=False,
                             selection_basis="ACQUISITION_TIME_FIXED_PRE_SCORING_NOT_CSI_MAX",
                             note="2024-09 S1 scene; no 2024 model for this site -> no scoring pair, no timing index"))
            continue
        label = prim[sid]
        t_h = th[sid]
        st = step.get(sid, np.nan)
        if sid == "gf3_ningming_20260806":
            rows.append(dict(scene_id=sid, site="ningming", acquisition_utc=acq[sid], acquisition_local="",
                             time_precision="date_only (no acquisition time)", model_run_label=label,
                             model_t0_local="2026-08-18T00:00+08:00", acquisition_t_h=t_h,
                             snapshot_index_before=np.nan, snapshot_index_after=np.nan,
                             snapshot_t_before_h=np.nan, snapshot_t_after_h=np.nan,
                             interpolation_fraction=np.nan,
                             timing_status="BLOCKED_OUTSIDE_MODEL_TIME_WINDOW",
                             csi_max_frame_used=False,
                             selection_basis="ACQUISITION_TIME_FIXED_PRE_SCORING_NOT_CSI_MAX",
                             note="GF3 0806 pre-event; t=-280 h vs E1 model start -> not usable; blocked"))
            continue
        if sid == "sar_s1_jiulong_20240917":
            rows.append(dict(scene_id=sid, site="jiulong", acquisition_utc=acq[sid],
                             acquisition_local="2024-09-17 18:50:23 +08:00",
                             time_precision="second (SAFE manifest startTime)", model_run_label=label,
                             model_t0_local=t0[sid], acquisition_t_h=t_h,
                             snapshot_index_before=np.nan, snapshot_index_after=np.nan,
                             snapshot_t_before_h=np.nan, snapshot_t_after_h=np.nan,
                             interpolation_fraction=np.nan,
                             timing_status="BLOCKED_BEYOND_SIM_TIME",
                             csi_max_frame_used=False,
                             selection_basis="ACQUISITION_TIME_FIXED_PRE_SCORING_NOT_CSI_MAX",
                             note="model sim_time=120 h, acquisition maps to t=306.84 h > sim window (would be snapshot 51/52 of 21) -> no snapshot index, no score"))
            continue
        if sid == "gf3_ningming_20260824":
            # date_only assumed 08:00 local; primary external model t0 2026-08-21
            t0s = "2026-08-21T00:00+08:00"
            before, after = 78.0, 84.0
            idxb, idxa = int(before / st), int(after / st)
            rows.append(dict(scene_id=sid, site="ningming", acquisition_utc=acq[sid],
                             acquisition_local="ASSUMED 2026-08-24 08:00+08 (date_only, +/-6 h)",
                             time_precision="date_only (+/-6 h stated assumption, NOT measurement)",
                             model_run_label=label, model_t0_local=t0s, acquisition_t_h=t_h,
                             snapshot_index_before=idxb, snapshot_index_after=idxa,
                             snapshot_t_before_h=before, snapshot_t_after_h=after,
                             interpolation_fraction=round((t_h - before) / (after - before), 4),
                             timing_status="DATE_ONLY_ASSUMED_WINDOW_EVALUATED",
                             csi_max_frame_used=False,
                             selection_basis="ACQUISITION_TIME_FIXED_PRE_SCORING_NOT_CSI_MAX",
                             note="date_only; 08:00+/-6h assumed window; time uncertainty reported (t=74..86 h)"))
            continue
        # S1 exact-time cases
        be = math.floor(t_h / st) * st
        af = be + st
        idxb = int(round(be / st)); idxa = int(round(af / st))
        frac = round((t_h - be) / st, 4)
        rec = dict(scene_id=sid, site=sid.split("_")[2], acquisition_utc=acq[sid],
                   acquisition_local=("2024-09-12 18:42:22 +08:00" if sid.endswith("20240912")
                                      else "2024-09-05 18:50:22 +08:00"),
                   time_precision="second (SAFE manifest startTime)",
                   model_run_label=label, model_t0_local=t0[sid], acquisition_t_h=t_h,
                   snapshot_index_before=idxb, snapshot_index_after=idxa,
                   snapshot_t_before_h=be, snapshot_t_after_h=af,
                   interpolation_fraction=frac,
                   timing_status="EVALUATED_AT_ACQUISITION_TIME",
                   csi_max_frame_used=False,
                   selection_basis="ACQUISITION_TIME_FIXED_PRE_SCORING_NOT_CSI_MAX",
                   note="")
        if sid == "sar_s1_guigang_20240912":
            rec["note"] = ("WP47 1h snapshot index 234/235 computed from run.par saveint=3600 & 337 res-*.wd files; "
                           "WP48 recorded time_interp_method 'interp_172.00_173.00_h' is inconsistent -> do not use")
        if sid == "sar_s1_jiulong_20240905":
            rec["note"] = ("t_h corrected to 18.8394 h from local clock (compat matrix); WP48 result row says "
                           "model_t_h=10.84 (UTC-clock error) -> flagged; use 18.8394")
        rows.append(rec)
    df = pd.DataFrame(rows)
    df["not_csi_max"] = True
    df["is_csi_max_frame_selected"] = False
    return df


# ---------------------------------------------------------------------------
# 4. WP76_SAR_THRESHOLD_SENSITIVITY.csv
# ---------------------------------------------------------------------------

def build_threshold_sensitivity() -> pd.DataFrame:
    rows = []
    # (A) WP37 official-mask re-threshold at 234/240/234.706 (S1 GG 0912)
    t37 = pd.read_csv(REP / "WP37_S1_THRESHOLD_SENSITIVITY.csv")
    for _, r in t37.iterrows():
        rows.append(dict(
            threshold_family="WP37_S1_OFFICIAL_MASK_RETHRESHOLD",
            scene_id="sar_s1_guigang_20240912",
            model_run_label="WP37_historical_B0_GPU_state_234_240_bracket",
            time_tag=str(r["time_tag"]), frame_t_h=_num(r["frame_t_h"]),
            threshold_value=_num(r["threshold_db"]), threshold_unit="dB",
            is_main_threshold=(float(r["threshold_db"]) == -17.0),
            in_sensitivity_band=True, n_obs_cells=_num(r["n_obs_cells"]),
            TP=_num(r["TP"]), FP=_num(r["FP"]), FN=_num(r["FN"]), TN=_num(r["TN"]),
            CSI=_num(r["CSI"]), IoU=_num(r["IoU"]), POD=_num(r["POD"]), FAR=_num(r["FAR"]),
            Precision=_num(r["Precision"]), F1=_num(r["F1"]),
            area_obs_km2=_num(r["area_obs_km2"]), area_sim_km2=_num(r["area_sim_in_footprint_km2"]),
            area_bias=_num(r["area_bias"]), n_runs=np.nan, CSI_min=np.nan, CSI_median=np.nan,
            CSI_max=np.nan, per_event_optimal_selected=False,
            note="WP37 official-mask sigma re-threshold; fixed main -17 dB; not a per-event optimum"))
    # (B) WP48 sigma-grid threshold family for the 4 guigang models
    d = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_DIAGNOSTICS.csv")
    s = d[d["obs_semantic"].str.startswith("sigma_threshold_")].copy()
    for _, r in s.iterrows():
        thr = float(str(r["obs_semantic"]).split("_")[2].replace("dB", ""))
        tp = _num(r["TP_km2"]); fp = _num(r["FP_km2"]); fn = _num(r["FN_km2"])
        prec = tp / (tp + fp) if (tp + fp) > 0 else np.nan
        rows.append(dict(
            threshold_family="WP48_SIGMA_GRID_THRESHOLD",
            scene_id="sar_s1_guigang_20240912", model_run_label=str(r["model_run_label"]),
            time_tag="bracket", frame_t_h=_num(r["model_t_h"]),
            threshold_value=thr, threshold_unit="dB",
            is_main_threshold=(thr == -17.0), in_sensitivity_band=True,
            n_obs_cells=np.nan,
            TP=tp, FP=fp, FN=fn, TN=_num(r["TN_km2"]),
            CSI=_num(r["CSI"]), IoU=_num(r["CSI"]), POD=_num(r["POD"]), FAR=_num(r["FAR"]),
            Precision=(round(float(prec), 5) if not math.isnan(prec) else np.nan), F1=_num(r["F1"]),
            area_obs_km2=_num(r["area_obs_in_used_km2"]), area_sim_km2=_num(r["area_sim_in_used_km2"]),
            area_bias=(round((_num(r["area_sim_in_used_km2"]) - _num(r["area_obs_in_used_km2"])) / _num(r["area_obs_in_used_km2"]), 3)
                       if _num(r["area_obs_in_used_km2"]) > 0 else np.nan),
            n_runs=np.nan, CSI_min=np.nan, CSI_median=np.nan, CSI_max=np.nan,
            per_event_optimal_selected=False,
            note="sigma grid bilinear on model grid; main threshold -17 dB is included in band"))
    # (C) WP62 threshold family summary over 44 WP47 surface runs (threshold_db level)
    t62 = pd.read_csv(REP / "WP62_SAR_THRESHOLD_FAMILY.csv")
    for _, r in t62.iterrows():
        rows.append(dict(
            threshold_family="WP62_WP47_SURFACE_44RUN_THRESHOLD_FAMILY",
            scene_id="sar_s1_guigang_20240912", model_run_label="WP47_B0_SAMEGRID_1h_snapshots (44-run family)",
            time_tag="surface_family", frame_t_h=234.7061,
            threshold_value=_num(r["threshold_db"]), threshold_unit="dB",
            is_main_threshold=(float(r["threshold_db"]) == -17.0), in_sensitivity_band=True,
            n_obs_cells=np.nan, TP=np.nan, FP=np.nan, FN=np.nan, TN=np.nan,
            CSI=np.nan, IoU=np.nan, POD=np.nan, FAR=np.nan, Precision=np.nan, F1=np.nan,
            area_obs_km2=np.nan, area_sim_km2=np.nan, area_bias=np.nan,
            n_runs=int(r["n"]), CSI_min=_num(r["CSI_min"]), CSI_median=_num(r["CSI_median"]),
            CSI_max=_num(r["CSI_max"]), per_event_optimal_selected=False,
            note="44 WP47 surface runs CSI spread over threshold (no per-event optimum)"))
    # (D) GF-3 DN threshold candidates (values exist; metric rows in WP48 diagnostics are NaN)
    for thr in (10, 20, 40):
        rows.append(dict(
            threshold_family="GF3_DN_THRESHOLD_CANDIDATE",
            scene_id="gf3_ningming_20260824", model_run_label="NM_2026_scen_q6000_n100 (external)",
            time_tag="t80", frame_t_h=80.0, threshold_value=float(thr), threshold_unit="DN",
            is_main_threshold=(thr == 20), in_sensitivity_band=True, n_obs_cells=np.nan,
            TP=np.nan, FP=np.nan, FN=np.nan, TN=np.nan, CSI=np.nan, IoU=np.nan, POD=np.nan,
            FAR=np.nan, Precision=np.nan, F1=np.nan, area_obs_km2=np.nan, area_sim_km2=np.nan,
            area_bias=np.nan, n_runs=np.nan, CSI_min=np.nan, CSI_median=np.nan, CSI_max=np.nan,
            per_event_optimal_selected=False,
            note="primary GF-3 DN<=20; DN 10/40 candidate. WP48 diagnostic rows have NaN metrics -> gap"))
    df = pd.DataFrame(rows)
    return df


# ---------------------------------------------------------------------------
# 5. WP76_SAR_METRICS.csv / FSS curve / bootstrap
# ---------------------------------------------------------------------------

WP48_TO_WP76_SCENE = {
    "S1_GG_20240912": "sar_s1_guigang_20240912",
    "S1_GG_20240905": "sar_s1_guigang_20240905",
    "S1_JL_20240917": "sar_s1_jiulong_20240917",
    "S1_JL_20240905_PREEVENT": "sar_s1_jiulong_20240905",
    "GF3_NM_20260824": "gf3_ningming_20260824",
    "GF3_NM_20260806_PREEVENT": "gf3_ningming_20260806",
}


def _add_derived_metrics(r: pd.DataFrame) -> pd.DataFrame:
    out = r.copy()
    out.insert(0, "record_id", [f"WP48R{i:03d}" for i in range(len(out))])
    out["wp48_scene_id"] = out["scene_id"]
    out["scene_id"] = out["scene_id"].map(WP48_TO_WP76_SCENE).fillna(out["scene_id"])
    out["IoU"] = out["CSI"]
    tp, fp, fn = out["TP_km2"].astype(float), out["FP_km2"].astype(float), out["FN_km2"].astype(float)
    out["Precision"] = (tp / (tp + fp)).where(tp + fp > 0)
    out["area_obs_km2"] = out["area_obs_in_used_km2"]
    out["area_sim_km2"] = out["area_sim_in_used_km2"]
    out["area_bias"] = ((out["area_sim_in_used_km2"] - out["area_obs_in_used_km2"])
                        / out["area_obs_in_used_km2"]).where(out["area_obs_in_used_km2"] > 0)
    out["boundary_distance_mean_km"] = out["bd_sim_to_obs_mean_km"]
    out["boundary_distance_p95_km"] = out["bd_sim_to_obs_p95_km"]
    out["bootstrap_1km_ci_low"] = out["CSI_boot1km_ci_low"]
    out["bootstrap_1km_ci_high"] = out["CSI_boot1km_ci_high"]
    out["bootstrap_1km_sd"] = out["CSI_boot1km_sd"]
    out["bootstrap_2km_ci_low"] = out["CSI_boot2km_ci_low"]
    out["bootstrap_2km_ci_high"] = out["CSI_boot2km_ci_high"]
    out["bootstrap_2km_sd"] = out["CSI_boot2km_sd"]
    out["classification"] = "CONDITIONAL_DIAGNOSTIC"
    out["independent_validation"] = False
    return out


def build_metrics() -> pd.DataFrame:
    r = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv")
    out = _add_derived_metrics(r)
    keep = ["record_id", "scene_id", "wp48_scene_id", "site", "event_year_tag", "model_run_label", "obs_semantic",
            "sim_model_mode", "mask_policy", "is_validation_eligible", "model_t_h",
            "time_interp_method", "verdict", "CSI", "IoU", "POD", "FAR", "Precision", "F1",
            "TP_km2", "FP_km2", "FN_km2", "TN_km2", "area_obs_km2", "area_sim_km2", "area_bias",
            "bd_sim_to_obs_mean_km", "bd_sim_to_obs_p95_km", "bd_obs_to_sim_mean_km",
            "bd_obs_to_sim_p95_km", "boundary_distance_mean_km", "boundary_distance_p95_km",
            "hausdorff_km", "FSS_n3", "FSS_n5", "FSS_n7", "FSS_n11", "FSS_n17",
            "bootstrap_1km_ci_low", "bootstrap_1km_ci_high", "bootstrap_1km_sd",
            "bootstrap_2km_ci_low", "bootstrap_2km_ci_high", "bootstrap_2km_sd",
            "centroid_dx_km", "centroid_dy_km", "centroid_dist_km", "n_objects_sim", "n_objects_obs",
            "classification", "independent_validation"]
    return out[keep].reset_index(drop=True)


def build_fss_curve(metrics: pd.DataFrame) -> pd.DataFrame:
    scales = [3, 5, 7, 11, 17]
    cols = ["FSS_n3", "FSS_n5", "FSS_n7", "FSS_n11", "FSS_n17"]
    m = metrics[metrics["verdict"] == "EVALUATED"][["record_id", "scene_id", "model_run_label", "obs_semantic",
                                                    "mask_policy", "verdict", "model_t_h"] + cols].copy()
    out = m.melt(id_vars=["record_id", "scene_id", "model_run_label", "obs_semantic", "mask_policy",
                          "verdict", "model_t_h"],
                 value_vars=[f"FSS_n{s}" for s in scales], var_name="scale_col", value_name="FSS")
    out["scale_n"] = out["scale_col"].str.extract(r"(\d+)$").astype(int)
    out["cell_m"] = out["model_run_label"].map(CELL_M).fillna(100.0)
    out["scale_km"] = (out["scale_n"] * out["cell_m"] / 1000.0).round(3)
    out["scale_definition"] = "uniform_filter window n x n grid cells (n = scale_n)"
    out = out.drop(columns=["scale_col"])
    out = out[out["FSS"].notna()].reset_index(drop=True)
    return out


def build_bootstrap(metrics: pd.DataFrame) -> pd.DataFrame:
    r = metrics[(metrics["verdict"] == "EVALUATED") & metrics["CSI"].notna()].copy()
    out = []
    for _, x in r.iterrows():
        for km, low, high, sd, seed in [
            (1.0, x["bootstrap_1km_ci_low"], x["bootstrap_1km_ci_high"], x["bootstrap_1km_sd"], 48),
            (2.0, x["bootstrap_2km_ci_low"], x["bootstrap_2km_ci_high"], x["bootstrap_2km_sd"], 49),
        ]:
            out.append(dict(record_id=x["record_id"], scene_id=x["scene_id"],
                            model_run_label=x["model_run_label"], obs_semantic=x["obs_semantic"],
                            mask_policy=x["mask_policy"], block_km=km, ci_level=0.95,
                            n_boot=200, seed=seed, ci_low=low, ci_high=high, sd=sd,
                            csi_point=x["CSI"],
                            method="SPATIAL_BLOCK_BOOTSTRAP_PERCENTILE (block-aggregated TP/FP/FN)",
                            note="blocks are spatial; pixels are never treated as independent samples"))
    return pd.DataFrame(out)


# ---------------------------------------------------------------------------
# 6. WP76_INDEPENDENCE_LEDGER.csv
# ---------------------------------------------------------------------------

def build_independence_ledger() -> pd.DataFrame:
    """One row per scene: used-for-selection vs reserved; classification and E3."""
    rows = []
    # Prior use evidence (WP16 ledger roles; WP37/48/62 diagnostics).
    use = {
        "sar_s1_guigang_20240912": ("WP16;WP18;WP37;WP48;WP62",
                                    "threshold_sensitivity_look;mask_policy_comparison;time_window_convention;model_comparison;phase_diagnostic"),
        "sar_s1_guigang_20240905": ("WP16;WP18;WP37;WP48;WP62", "change_baseline;threshold_sensitivity_look;mask_policy_m3"),
        "sar_s1_jiulong_20240905": ("WP16;WP18;WP48;WP62", "pre_event_baseline_reference;model_comparison"),
        "sar_s1_jiulong_20240917": ("WP16;WP18;WP48;WP62", "time_compatibility_audit_blocked;model_comparison_attempt"),
        "sar_s1_ningming_20240910": ("WP16;WP18;WP48", "event_year_compatibility_audit_excluded"),
        "sar_s1_ningming_20240912": ("WP16;WP18;WP48", "event_year_compatibility_audit_excluded"),
        "gf3_ningming_20260806": ("WP16;WP18;WP48;WP62", "new_water_reference;t0_audit_blocked"),
        "gf3_ningming_20260824": ("WP16;WP18;WP48;WP62", "threshold_semantics_look;semantic_A_B_comparison;t0_sensitivity;model_comparison"),
    }
    for sid in SCENE_ORDER:
        wps, uses = use[sid]
        # every scene has been inspected in prior diagnostics -> no reserved holdout left
        rows.append({
            "scene_id": sid,
            "site": sid.split("_")[2],
            "used_in_wps": wps,
            "used_for_selection": True,
            "used_for_parameter_selection": False,
            "used_for_threshold_selection": True,
            "used_for_model_comparison": True,
            "used_for_final_scoring_only": False,
            "reserved_for_independent_validation": False,
            "independent_validation_eligible": False,
            "independent_validation": 0,
            "classification": "CONDITIONAL_DIAGNOSTIC",
            "evidence_role": "CONDITIONAL_DIAGNOSTIC",
            "e3_status": "NOT_OPEN",
            "e3_open": False,
            "selection_uses": uses,
            "reason": ("scene has already participated in prior diagnostic/model/threshold work; "
                       "no unused held-out scene exists -> CONDITIONAL_DIAGNOSTIC only, E3 NOT_OPEN"),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 7. WP76_SAR_REGION_COVERAGE.csv (per-region valid-domain coverage / uncertainty)
# ---------------------------------------------------------------------------

def build_region_coverage() -> pd.DataFrame:
    r = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv")
    r = r.copy()
    r["scene_id"] = r["scene_id"].map(WP48_TO_WP76_SCENE).fillna(r["scene_id"])
    diag = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_DIAGNOSTICS.csv")

    def base(sid, label, pol, note):
        q = r[(r["scene_id"] == sid) & (r["model_run_label"] == label) & (r["mask_policy"] == pol) &
              (r["verdict"].str.startswith("EVALUATED"))]
        if not len(q):
            return None
        x = q.iloc[0]
        dom = float(x["domain_cells"]); m1 = float(x["M1_effective_footprint_cells"])
        m3 = float(x["M3_uncertain_cells"]); m4 = float(x["M4_true_dry_eligible_cells"])
        return dict(scene_id=sid, model_run_label=label, domain_cells=int(dom),
                    valid_footprint_cells=int(m1),
                    valid_domain_coverage_frac=round(m1 / dom, 5),
                    unobservable_cells=int(float(x["M2_unobserved_outside_cells"])),
                    unobservable_frac_of_domain=round(float(x["M2_unobserved_outside_cells"]) / dom, 5),
                    uncertain_m3_cells=int(m3), uncertain_frac_of_valid=round(m3 / max(m1, 1), 5),
                    valid_used_cells=int(m1 - m3), observed_water_km2=float(x["area_obs_in_used_km2"]),
                    csi=float(x["CSI"]), note=note)

    rows = []
    q = base("sar_s1_guigang_20240912", "WP47_B0_SAMEGRID_1h_snapshots", "EXCLUDE_M3_UNCERTAIN",
             "guigang main; threshold -19..-15 dB CSI 0.0493-0.0914 (WP37 t=234); time window 234/240/bracket; WP37 nearest footprint 51095 vs WP48 area 51082")
    if q:
        q.update(region="guigang"); q["threshold_csi_range"] = "0.0493-0.0914"
        q["time_uncertainty_csi_range"] = "0.0735-0.0746"; q["bootstrap_1km_ci"] = "0.0-0.4667"
        rows.append(q)
    q = base("sar_s1_jiulong_20240905", "jiulong_100m_realdem (saveint 6h)", "EXCLUDE_M3_UNCERTAIN",
             "jiulong only evaluable scene (pre-event baseline); 0917 blocked beyond 120 h sim -> no coverage; no threshold family")
    if q:
        q.update(region="jiulong"); q["threshold_csi_range"] = "NOT_COMPUTED"
        q["time_uncertainty_csi_range"] = "NOT_COMPUTED"; q["bootstrap_1km_ci"] = "0.0-0.0"
        rows.append(q)
    q = base("gf3_ningming_20260824", "NM_2026_scen_q6000_n100 (external)", "EXCLUDE_M3_UNCERTAIN",
             "ningming GF3 on external 100 m grid; GF3 date_only +/-6 h; primary DN<=20 (DN 10/40 candidate; WP48 metric rows NaN)")
    if q:
        q.update(region="ningming"); q["threshold_csi_range"] = "NOT_COMPUTED (GF3 DN 10/20/40)"
        q["time_uncertainty_csi_range"] = "NOT_QUANTIFIED (T0 sensitivity rows NaN)"
        q["bootstrap_1km_ci"] = "0.0-0.9459"
        rows.append(q)
    q = base("gf3_ningming_20260824", "E1_SHADOW_BASELINE (spinup 48h)", "EXCLUDE_M3_UNCERTAIN",
             "ningming GF3 on E1 shadow 50 m grid (shadow_only); time window t=146/152/158 (08:00+/-6h) CSI 0.3375-0.3398")
    if q:
        q.update(region="ningming_E1"); q["threshold_csi_range"] = "NOT_COMPUTED"
        q["time_uncertainty_csi_range"] = "0.3375-0.3398"; q["bootstrap_1km_ci"] = "0.0-0.830"
        rows.append(q)
    df = pd.DataFrame(rows)
    cols = ["region", "scene_id", "model_run_label", "domain_cells", "valid_footprint_cells",
            "valid_domain_coverage_frac", "unobservable_cells", "unobservable_frac_of_domain",
            "uncertain_m3_cells", "uncertain_frac_of_valid", "valid_used_cells",
            "observed_water_km2", "csi", "threshold_csi_range", "time_uncertainty_csi_range",
            "bootstrap_1km_ci", "note"]
    return df.reindex(columns=cols)


# ---------------------------------------------------------------------------
# 8. WP76_SAR_AUDIT_FINDINGS.csv
# ---------------------------------------------------------------------------

def build_audit_findings() -> pd.DataFrame:
    rows = [
        dict(finding_id="WP76-F01", severity="HIGH", category="timing_contract",
             finding="WP48 WP47_B0 1h snapshot time_interp_method is interp_172.00_173.00_h; actual 1h run has 337 res-*.wd files and run.par saveint=3600 -> t array 0..336 h -> acquisition 234.706 h lies between index 234 and 235.",
             evidence="WP48_SAR_SPATIOTEMPORAL_RESULTS.time_interp_method; runs/plan24_r2/P24R2-WP47-SURFACE/B0_SAMEGRID_CONTROL/run.par; fresh recompute via WP48 interp_wd -> interp_234.00_235.00_h",
             impact="WP76 timing contract uses 234/235 recomputed; recorded label not quoted; bracket metrics unaffected in magnitude but index must be fixed.", status="FLAGGED_USED_RECOMPUTED"),
        dict(finding_id="WP76-F02", severity="HIGH", category="timing_contract",
             finding="WP48_SAR_SPATIOTEMPORAL_RESULTS gives S1_JL_20240905_PREEVENT model_t_h=10.84 (UTC-clock typo; time_note says 09-05 10:50 UTC), while WP48_SAR_EVENT_TIME_COMPATIBILITY_MATRIX gives 18.8394 (local clock, 09-05 00:00+08 t0). Correct t_h=18.8394.",
             evidence="WP48 results model_t_h=10.84 vs compatibility matrix 18.8394; local clock 18:50:22+08 - 09-05 00:00+08 = 18.84 h",
             impact="WP76 timing contract uses 18.8394; the WP48 JL 0905 baseline row (CSI=0) is reference only and not used as evidence.", status="FLAGGED_USED_CORRECTED"),
        dict(finding_id="WP76-F03", severity="MEDIUM", category="mask_accounting",
             finding="WP37_S1_REGION_STRATIFICATION layers are overlapping (not a partition): sum 248427 > domain 247530 (+897). Recomputed exclusive partition for GG 0912 t=234: unobservable 196435, uncertain 895 (possibly_inundated 715 incl. 2 overlap, layover-only 180), permanent water 188, event new water 82, lost water 60, true dry/other 16270, change-compare-unavailable 33600.",
             evidence="WP37_S1_REGION_STRATIFICATION.csv; WP76 recompute with priority uncertain=possible|layover",
             impact="WP76 mask accounting uses exclusive recompute; original layer values retained separately with partition_exclusive=False.", status="RECONCILED"),
        dict(finding_id="WP76-F04", severity="MEDIUM", category="coverage_gap",
             finding="WP48_SAR_LANDCOVER_ERROR_STRATIFICATION.csv exists but is empty (4-byte BOM only); the land-cover error stratification promised in WP48 report is not available in the derived table.",
             evidence="file size 4 bytes; no data rows", impact="Not used; recorded as gap (no fabrication).", status="GAP_RECORDED"),
        dict(finding_id="WP76-F05", severity="MEDIUM", category="coverage_gap",
             finding="WP48 diagnostics rows GF3_NM_20260824_DN_THR (3 rows) and GF3_NM_20260824_T0_SENSITIVITY (4 rows) carry verdict labels but all metric columns are NaN -> GF3 DN-threshold / T0 sensitivity not numerically populated.",
             evidence="WP48_SAR_SPATIOTEMPORAL_DIAGNOSTICS.csv rows 20-22,55-58: CSI/POD/FAR/F1 all NaN",
             impact="Threshold sensitivity for GF3 recorded as NOT_COMPUTED; no numbers invented.", status="GAP_RECORDED"),
        dict(finding_id="WP76-F06", severity="MEDIUM", category="metadata_gap",
             finding="WP16_SAR_METADATA has file_sha256 empty (0/8), incidence_angle_mid_deg empty (0/8; WP18 has 39.17 only for GG 0912), footprint_wkt 6/8 (GF3 missing), registration_error UNKNOWN 8/8, projection only generic WGS84 (SAFE); no resolution field. Resolution/EPSG derived from the actual rasters (S1 20 m EPSG:32649/32648; GF3 30 m EPSG:32648).",
             evidence="WP16_SAR_METADATA.csv null counts; WP18_SAR_SCENE_CATALOG incidence ones", impact="Fields recorded as NOT_RECORDED or derived with basis; no fabrication.", status="GAP_RECORDED"),
        dict(finding_id="WP76-F07", severity="LOW", category="convention_difference",
             finding="Two resampling conventions differ: WP37 nearest valid footprint 51095 cells / 510.95 km2 vs WP48 area-fraction>=0.5 M1 51082 / 510.82 km2 (13 cells). WP37 area_obs 11.29 km2 vs WP48 area_obs_in_used 7.8 km2 (EXCLUDE M3) -> not interchangeable.",
             evidence="WP37_S1_MASK_UNCERTAINTY.csv vs WP48 results row S1_GG_20240912 EXCLUDE_M3", impact="WP76 keeps both conventions labelled, never averages; main scoring metric uses WP48 primary convention.", status="DOCUMENTED"),
        dict(finding_id="WP76-F08", severity="MEDIUM", category="coverage_gap",
             finding="Only 3 of 8 scenes have any numeric metric record (S1_GG_20240912 8 rows; GF3_NM_20260824 24 rows; S1_JL_20240905_PREEVENT 2 rows; 32 EVALUATED + 2 pre-event baseline). S1_GG_20240905 has no WP48 result row; S1_JL_20240917 BLOCKED_BEYOND_SIM_TIME (4 rows); S1_NM_20240910/12 OBSERVATION_ONLY; GF3_0806 BLOCKED_OUTSIDE_MODEL_TIME_WINDOW.",
             evidence="WP48_SAR_SPATIOTEMPORAL_RESULTS verdict counts: EVALUATED 32, EVALUATED_PRE_EVENT_BASELINE_REFERENCE 2, BLOCKED_BEYOND_SIM_TIME 4",
             impact="The 8-scene contract is complete but only 3 scenes carry scores; no claim is made for the rest.", status="DOCUMENTED"),
        dict(finding_id="WP76-F09", severity="LOW", category="evidence_semantics",
             finding="WP48 is_validation_eligible=True for 36/38 rows incl. E1 shadow rows; but evidence_role_e1_shadow True 8 rows and is_independent_validation False for all 38 -> is_validation_eligible is not independent validation.",
             evidence="WP48 results columns evidence_role_e1_shadow/is_independent_validation", impact="Never call any row independent validation; independent_validation=0.", status="DOCUMENTED"),
        dict(finding_id="WP76-F10", severity="MEDIUM", category="mask_accounting",
             finding="WP48 M4_true_dry_eligible_cells uses valid_used & ~obs after EXCLUDE_M3 (e.g. GG 0912 M4 49466 vs KEEP policy 50110), so TN differs by mask policy; use same mask policy for numerator and denominator.",
             evidence="WP48 results rows for S1_GG_20240912 mask_policy KEEP vs EXCLUDE", impact="WP76 reports both mask policies as paired sensitivity; main policy = EXCLUDE_M3_UNCERTAIN.", status="DOCUMENTED"),
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Report + manifest
# ---------------------------------------------------------------------------

def _fmt_table(df: pd.DataFrame, cols: list[str], max_rows: int = 12) -> str:
    x = df[cols].head(max_rows).copy()
    for c in x.columns:
        x[c] = x[c].map(lambda v: ("" if (isinstance(v, float) and math.isnan(v)) else str(v)))
    return "| " + " | ".join(cols) + " |\n|" + "|".join(["---"] * len(cols)) + "|\n" + \
           "\n".join("| " + " | ".join(str(v).replace("|", "/") for v in row) + " |" for row in x.values.tolist())


def write_report(scene: pd.DataFrame, mask: pd.DataFrame, timing: pd.DataFrame,
                 thr: pd.DataFrame, met: pd.DataFrame, fss: pd.DataFrame,
                 boot: pd.DataFrame, ind: pd.DataFrame, cov: pd.DataFrame,
                 find: pd.DataFrame) -> str:
    # key numbers for the headline examples
    gg = met[(met["scene_id"] == "sar_s1_guigang_20240912") & (met["model_run_label"] == "WP47_B0_SAMEGRID_1h_snapshots")
             & (met["mask_policy"] == "EXCLUDE_M3_UNCERTAIN") & (met["obs_semantic"] == "total_water_0912 (-17dB)")].iloc[0]
    g4 = met[(met["scene_id"] == "gf3_ningming_20260824") & (met["model_run_label"] == "NM_2026_scen_q6000_n100 (external)")
             & (met["mask_policy"] == "EXCLUDE_M3_UNCERTAIN") & (met["obs_semantic"] == "GF3_0824_total_water_primary")].iloc[0]
    t = thr[thr["threshold_family"] == "WP37_S1_OFFICIAL_MASK_RETHRESHOLD"]
    tb = t[t["time_tag"] == "bracket"]
    tmin, tmax = float(t["CSI"].min()), float(t["CSI"].max())
    text = f"""# WP76：SAR / 水位观测算子的审计与独立数据保留

生成 UTC：{utcnow()}；plan24-r2；HEAD 8ad5a66；全部数值来自本节所列既有派生表（只读），未改任何原始 SAR/评分/正式输入。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: **SUPPORTED_WITHIN_TESTED_DOMAIN**（“现有 8 景 SAR 已全部进入过诊断/选型，只能作为 CONDITIONAL_DIAGNOSTIC，不能宣称独立验证”成立）
- evidence_role: **CONDITIONAL_DIAGNOSTIC**；independent_validation = **0**
- **classification: CONDITIONAL_DIAGNOSTIC**；**E3: NOT_OPEN**（WP57 E3 承诺哈希校验仍 SEAL_VALID__E3_NOT_OPEN）

## 0. 一页结论

1. **8/8 景**都有机器可读的观测元数据 + 评分合同（`WP76_SAR_SCENE_CONTRACT.csv`），逐景固定 acquisition time / orbit / footprint / projection / resolution / processing version 与评分规则。
2. **掩膜记账**：`WP76_SAR_MASK_ACCOUNTING.csv` 把 永久水体 / 事件新增水 / 可能淹没 / 不可观测（NoData）分开；**NoData=unobservable，`counts_as_tn` 恒为 False，不计 TN**。主景（GG 0912）互斥分区：unobservable 196435、permanent_water 188、event_new_water 82、lost_water 60、true_dry 16270、change_compare_unavailable 33600、uncertain 895（其中 possibly_inundated 715）。
3. **定时刻取状态**：`WP76_SAR_TIMING_CONTRACT.csv` 用成像时刻→模型快照 index（如 GG 0912: t=234.7061 h → 1 h 快照 index 234 / 235，f=0.7061 水深线性插值），**`csi_max_frame_used` 全 False**，绝不按 CSI 最大时刻选帧。
4. **固定主阈值 + 敏感性区间**：S1 主阈值固定 **−17 dB**（敏感性 −19…−15 dB，全区间 CSI {tmin:.4f}–{tmax:.4f}）；GF-3 主阈值 DN≤20（候选 10/20/40）。**不按事件选择最优阈值**（`per_event_optimal_selected` 全 False）。
5. **全指标**：`WP76_SAR_METRICS.csv` 输出 CSI、IoU、POD、FAR、Precision、F1、area_bias、边界距离、FSS 5 档与 1/2 km 空间块 bootstrap 区间（另见 `WP76_SAR_FSS_SCALE_CURVE.csv`、`WP76_SAR_BOOTSTRAP.csv`）。
6. **独立性**：8 景都已参加过前期的诊断/选型（WP16/18/37/48/62）→ `WP76_INDEPENDENCE_LEDGER.csv` 全标 **CONDITIONAL_DIAGNOSTIC**，reserved_for_independent_validation 全 False，**E3 NOT_OPEN**，不宣称 independent validation。

## 1. 逐景观测元数据与评分合同（WP76_SAR_SCENE_CONTRACT.csv）

8 景（6 景 S1 + 2 景 GF-3）：`sar_s1_guigang_20240905`, `sar_s1_guigang_20240912`, `sar_s1_jiulong_20240905`, `sar_s1_jiulong_20240917`, `sar_s1_ningming_20240910`, `sar_s1_ningming_20240912`, `gf3_ningming_20260806`, `gf3_ningming_20260824`。

- 每景固定：`acquisition_utc` / `acquisition_local` / `time_precision`、`orbit_direction` / `orbit_absolute` / `relative_orbit` / `polarisation` / `incidence_angle_mid_deg`、`projection` / `epsg` / `resolution_m`、`footprint_wkt` / `native_valid_area_km2`、`processing_level` / `processing_version` / `registration_error`、`water_semantics`。
- 每景评分合同字段：`main_threshold_*`, `threshold_sensitivity_*`, `mask_policy_primary` = EXCLUDE_M3_UNCERTAIN, `valid_domain_definition` = valid_observation_mask ∩ scene_footprint ∩ model_AOI ∩ valid_terrain_model_mask, `state_time_rule`, `scoring_contract_id`=WP76_SCORING_CONTRACT_V1, `scoring_status`, `independent_validation_eligible`=False, `evidence_class`=CONDITIONAL_DIAGNOSTIC。
- 数据缺口如实记录：`file_sha256` 全空（NOT_RECORDED）；`incidence_angle_mid_deg` 仅 GG 0912 有 39.17（其余 NOT_RECORDED）；GF-3 无 footprint_wkt（用 valid_common bbox 代替并标 basis）、无 acquisition time（date_only ±6h 假设）；`registration_error` 全 UNKNOWN；resolution/EPSG 从实际栅格读出（S1 20 m，GF-3 30 m）。
- **scoring_status 分布**：SCORED_* 3 景（GG 0912、GF3 0824、JL 0905基期参考）；其余 5 景：GG 0905 仅事件前参照、JL 0917 BLOCKED_BEYOND_SIM_TIME（4 行）、NM 0910/0912 EXCLUDED_OBSERVATION_ONLY、GF3 0806 BLOCKED_OUTSIDE_MODEL_TIME_WINDOW。

## 2. 掩膜记账与有效域覆盖（WP76_SAR_MASK_ACCOUNTING.csv / WP76_SAR_REGION_COVERAGE.csv）

- **NoData=UNOBSERVABLE，绝不是 TN**：`counts_as_tn=False`，也不进入 TP/FP/FN 的分母；`m4_true_dry` 才是 TN（仅 valid_used 内）。
- 观测原生（20 m / 30 m）类：`unobservable_nodata`、`observed_water_total`、`observed_dry`、`possibly_inundated`（−17<σ≤−14 不确定性带，不入主分母）、GF-3 的 `permanent_water` / `event_new_water` / `uncertain_terrain` 等。原生类表中`possibly_inundated` 等非互斥类带 `partition_exclusive=False`；只有 `partition_exclusive=True` 的行才可相加（GG 0912 互斥重算之和 = 247530 域）。
- 计分网格（100 m/50 m，来自 WP48 M1–M4）：`m1_effective_footprint`、`m2_unobservable_nodata`、`m3_uncertain`、`m4_true_dry`、`observed_water_in_valid_used`、`n_cells_unobserved_sim_wet`。
- **主景 GG 0912 互斥分区（重算）**：unobservable 196435 (79.36% 域) / permanent_water 188 / event_new_water 82 / lost_water 60 / true_dry 16270 / change_compare_unavailable 33600 / uncertain 895（possibly_inundated 715、layover-only 180）。注意原 WP37 分层有重叠（和 248427≠247530，+897），WP76 另给互斥重算并保留原层 `partition_exclusive=False`。
- **每区域 valid-domain coverage（`WP76_SAR_REGION_COVERAGE.csv`）**：
  - guigang: S1_GG_0912，domain 247530，valid 51082，**coverage 0.20637**，unobs 196448 (0.7936)，M3 836 (1.64% valid)，valid_used 50246，obs 7.8 km²；阈值敏感性 CSI 0.0493–0.0914；时间窗 0.0735–0.0746；bootstrap 1 km 0.0–0.4667。
  - jiulong: S1_JL_0905 (pre-event baseline only)，domain 110960，valid 110960，coverage 1.0，M3 1182，valid_used 109778，obs 2.62 km²；0917 超 120 h 模拟窗 → 无覆盖、无分数。
  - ningming: GF-3 0824 外部 100 m grid，domain 54656，valid 51746，**coverage 0.94676**，M3 16433 (31.76% valid)，obs 87.72 km²（E1 shadow 50 m grid: 707350→393852, 0.55680）；GF3 date_only ±6h，E1 shadow 时间窗 CSI 0.3375–0.3398。
  - **观测不确定性**：阈值带、time bracket（234/240: 0.0735–0.0746）、GF3 ±6h、空间块 bootstrap（CI 宽 [0,0.47] 等）与 M3 不确定占比逐区域列出。

## 3. 时间合同（WP76_SAR_TIMING_CONTRACT.csv）

- 主行（8 景，一景一行）给 `acquisition_t_h`、`snapshot_index_before/after`、`snapshot_t_before_h/after_h`、`interpolation_fraction`、`timing_status`、`csi_max_frame_used=False`、`selection_basis=ACQUISITION_TIME_FIXED_PRE_SCORING_NOT_CSI_MAX`。
- GG 0912 例：acquisition 2024-09-12T10:42:22.387643Z → t=234.7061 h → 1 h 快照 index 234→235，f=0.7061（**不是** CSI 最大帧；234/240/234.706 三帧 CSI 相近但按成像时刻固定）。
- **WP48 两个时间口径错误已审计并修正**（见 `WP76_SAR_AUDIT_FINDINGS.csv`）：(a) WP47_B0 1h 记录 time_interp_method=interp_172.00_173.00_h 与 337 个 1 h 快照矛盾，重算为 234/235；(b) S1_JL_0905 model_t_h=10.84 是 UTC 钟面混读，compat matrix/local 应为 18.8394。
- JL 0917：t=306.84 h 超出 120 h → BLOCKED_BEYOND_SIM_TIME；GF3 0806：−280 h → BLOCKED_OUTSIDE_MODEL_TIME_WINDOW；NM 0910/0912：无 2024 模型 → OBSERVATION_ONLY。

## 4. 阈值敏感性（WP76_SAR_THRESHOLD_SENSITIVITY.csv）

| 家族 | 说明 |
|---|---|
| WP37_S1_OFFICIAL_MASK_RETHRESHOLD | GG 0912，−19…−15 dB × 234/240/234.706；t=234 CSI 0.0493–0.0914 |
| WP48_SIGMA_GRID_THRESHOLD | GG 0912 四个模型 × 5 阈值（expanded sigma grid） |
| WP62_WP47_SURFACE_44RUN_THRESHOLD_FAMILY | 44 条 WP47 surface run 的 CSI min/median/max |
| GF3_DN_THRESHOLD_CANDIDATE | DN 10/20/40（主 20）；WP48 诊断行全 NaN → 标 GAP |

主阈值固定 −17 dB（S1，预注册/抽取链固定）；敏感性区间 −19…−15 dB。**没有对单事件挑选最优阈值**（`per_event_optimal_selected=False` 全表）。

## 5. 全指标（WP76_SAR_METRICS.csv / FSS / bootstrap）

主例（GG 0912，WP47_B0_SAMEGRID_1h_snapshots，EXCLUDE_M3_UNCERTAIN，−17 dB）：CSI {gg['CSI']}, IoU {gg['IoU']}, POD {gg['POD']}, FAR {gg['FAR']}, Precision {gg['Precision']:.5f}, F1 {gg['F1']}, area_bias {gg['area_bias']:.2f}, bd_sim→obs mean {gg['bd_sim_to_obs_mean_km']} km (p95 {gg['bd_sim_to_obs_p95_km']}), bd_obs→sim mean {gg['bd_obs_to_sim_mean_km']} km, FSS n3..n17 {gg['FSS_n3']}..{gg['FSS_n17']}, bootstrap 1km CI [{gg['bootstrap_1km_ci_low']},{gg['bootstrap_1km_ci_high']}], 2km [{gg['bootstrap_2km_ci_low']},{gg['bootstrap_2km_ci_high']}]。
主例（GF3 0824，NM_2026_scen_q6000_n100（external），EXCLUDE_M3_UNCERTAIN，total-water）：CSI {g4['CSI']}, POD {g4['POD']}, FAR {g4['FAR']}, area_bias {g4['area_bias']:.2f}, boost 1km CI [{g4['bootstrap_1km_ci_low']},{g4['bootstrap_1km_ci_high']}]。

- `WP76_SAR_METRICS.csv`：WP48 结果全表 38 行（32 EVALUATED + 2 pre-event baseline + 4 blocked）+ 派生 IoU、Precision、area_bias、边界距离别名、bootstrap 别名；`classification=CONDITIONAL_DIAGNOSTIC`、`independent_validation=False`。
- `WP76_SAR_FSS_SCALE_CURVE.csv`：{len(fss)} 行（32 有分场景 × n3/5/7/11/17），含 scale_n、cell_m、scale_km。
- `WP76_SAR_BOOTSTRAP.csv`：{len(boot)} 行（32 × 1km/2km），block_km、ci_level=0.95、n_boot=200、seed、ci_low/high/sd；块级汇总 TP/FP/FN，不把像元当独立样本。
- 边界距离：bidirectional mean/p95 + hausdorff；FSS：n=3/5/7/11/17。
- 全表 38 行中 CSI 非空 34 行（32 EVALUATED + 2 pre-event baseline CSI=0）；blocked 4 行（JL 0917）为空，不删除。

## 6. 独立性 ledger（WP76_INDEPENDENCE_LEDGER.csv）

- 8 景 `used_for_selection=True`、`used_for_threshold_selection=True`、`used_for_model_comparison=True`、`used_for_final_scoring_only=False`、`reserved_for_independent_validation=False`、`independent_validation_eligible=False`。
- 全 8 景 `classification=CONDITIONAL_DIAGNOSTIC`、`e3_status=NOT_OPEN`、`e3_open=False`。
- 理由：所有 8 景均已在 WP16/18/37/48/62 中用于诊断、阈值/掩膜约定查看或模型比较；没有未使用的独立保留景。 → 只能 CONDITIONAL_DIAGNOSTIC，**E3 保持封存**，不得宣称 independent validation。

## 7. 审计发现与限制（WP76_SAR_AUDIT_FINDINGS.csv）

{_fmt_table(find[['finding_id', 'severity', 'category', 'finding']], ['finding_id', 'severity', 'category', 'finding'], max_rows=20)}

## 8. 文件清单

- reports/plan24_r2/WP76_SAR_SCENE_CONTRACT.csv
- reports/plan24_r2/WP76_SAR_MASK_ACCOUNTING.csv
- reports/plan24_r2/WP76_SAR_TIMING_CONTRACT.csv
- reports/plan24_r2/WP76_SAR_THRESHOLD_SENSITIVITY.csv
- reports/plan24_r2/WP76_SAR_METRICS.csv
- reports/plan24_r2/WP76_SAR_FSS_SCALE_CURVE.csv
- reports/plan24_r2/WP76_SAR_BOOTSTRAP.csv
- reports/plan24_r2/WP76_INDEPENDENCE_LEDGER.csv
- reports/plan24_r2/WP76_SAR_REGION_COVERAGE.csv
- reports/plan24_r2/WP76_SAR_AUDIT_FINDINGS.csv
- reports/plan24_r2/WP76_SAR_OBSERVATION_OPERATOR_AUDIT.md
- scripts/plan24_r2/24r2_wp76_sar_operator_audit.py
- tests/plan24_r2/test_wp76_sar_operator_audit.py
- manifests/plan24_r2/wp76_manifest.json
- logs/wp76_run.log
"""
    return text


def write_manifest(deliverables: list[str]) -> dict:
    man = {
        "wp": "WP76",
        "title": "WP76 SAR/water-level observation-operator audit and independent-data reservation",
        "completion_status": "COMPLETED_VALID",
        "hypothesis_status": "SUPPORTED_WITHIN_TESTED_DOMAIN",
        "evidence_role": "CONDITIONAL_DIAGNOSTIC",
        "validity_flags": [
            "CONDITIONAL_DIAGNOSTIC_ONLY",
            "NO_INDEPENDENT_VALIDATION",
            "ALL_SCENES_USED_FOR_SELECTION",
            "E3_NOT_OPEN",
            "NODATA_NOT_TN",
            "FIXED_THRESHOLD_NO_PER_EVENT_OPTIMUM",
            "ACQUISITION_TIME_STATE_NOT_CSIMAX",
            "NO_FORMAL_CHANGE",
        ],
        "blocked_reason": None,
        "alternative_paths": [
            "acquire a new same-date SAR scene never used for selection (WP78 external evidence priority 6)",
            "record/verify SAFE file sha256 + incidence angle + footprint for the 6 S1 scenes",
        ],
        "next_independent_tasks": [
            "WP77", "WP79",
            "WP78_EXTERNAL_DATA_ACQUISITION_TRACK",
        ],
        "performance_gate_is_stop_condition": False,
        "production_candidate_auto_generated": False,
        "independent_validation": 0,
        "deliverables": deliverables,
        "deliverable_sha256": {d: sha(ROOT / d) for d in deliverables if (ROOT / d).exists()},
        "created_utc": utcnow(),
        "formal_guard": {
            "S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False,
        },
        "execution_status": "EXECUTED_AS_PLANNED",
        "reference_validity": "NOT_APPLICABLE_NO_REFERENCE_SOLUTION",
        "hypothesis_status": "SUPPORTED_WITHIN_TESTED_DOMAIN",
        "generalization_status": "NOT_TESTED",
        "external_evidence_status": "PARTIAL",
        "independent_validation_status": "CONDITIONAL",
        "production_status": "NOT_CANDIDATE",
        "classification": "CONDITIONAL_DIAGNOSTIC",
        "n_scenes": 8,
        "n_mask_accounting_rows": 0,
        "n_metric_rows": 0,
        "n_fss_scale_rows": 0,
        "n_bootstrap_rows": 0,
    }
    return man


def main() -> int:
    lines: list[str] = []

    def log(s: str):
        lines.append(s)

    log(f"WP76 start {utcnow()} plan24-r2 HEAD 8ad5a66")
    scene = build_scene_contract()
    log(f"scene contract rows: {len(scene)} unique scenes: {scene.scene_id.nunique()}")
    mask = build_mask_accounting()
    log(f"mask accounting rows: {len(mask)} classes: {sorted(mask.mask_class.unique().tolist())}")
    timing = build_timing_contract()
    log(f"timing contract rows: {len(timing)}")
    thr = build_threshold_sensitivity()
    log(f"threshold sensitivity rows: {len(thr)}")
    met = build_metrics()
    log(f"metrics rows: {len(met)} (CSI non-null: {met.CSI.notna().sum()})")
    fss = build_fss_curve(met)
    log(f"fss scale rows: {len(fss)}")
    boot = build_bootstrap(met)
    log(f"bootstrap rows: {len(boot)}")
    ind = build_independence_ledger()
    log(f"independence ledger rows: {len(ind)} classifications: {ind.classification.unique().tolist()}")
    cov = build_region_coverage()
    log(f"region coverage rows: {len(cov)}")
    find = build_audit_findings()
    log(f"audit findings rows: {len(find)}")

    # write outputs
    scene.to_csv(REP / "WP76_SAR_SCENE_CONTRACT.csv", index=False, encoding="utf-8-sig")
    mask.to_csv(REP / "WP76_SAR_MASK_ACCOUNTING.csv", index=False, encoding="utf-8-sig")
    timing.to_csv(REP / "WP76_SAR_TIMING_CONTRACT.csv", index=False, encoding="utf-8-sig")
    thr.to_csv(REP / "WP76_SAR_THRESHOLD_SENSITIVITY.csv", index=False, encoding="utf-8-sig")
    met.to_csv(REP / "WP76_SAR_METRICS.csv", index=False, encoding="utf-8-sig")
    fss.to_csv(REP / "WP76_SAR_FSS_SCALE_CURVE.csv", index=False, encoding="utf-8-sig")
    boot.to_csv(REP / "WP76_SAR_BOOTSTRAP.csv", index=False, encoding="utf-8-sig")
    ind.to_csv(REP / "WP76_INDEPENDENCE_LEDGER.csv", index=False, encoding="utf-8-sig")
    cov.to_csv(REP / "WP76_SAR_REGION_COVERAGE.csv", index=False, encoding="utf-8-sig")
    find.to_csv(REP / "WP76_SAR_AUDIT_FINDINGS.csv", index=False, encoding="utf-8-sig")

    report = write_report(scene, mask, timing, thr, met, fss, boot, ind, cov, find)
    (REP / "WP76_SAR_OBSERVATION_OPERATOR_AUDIT.md").write_text(report, encoding="utf-8")

    # log
    log("wrote all WP76 CSVs and report")
    log("done")
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # manifest
    deliv = [
        "reports/plan24_r2/WP76_SAR_SCENE_CONTRACT.csv",
        "reports/plan24_r2/WP76_SAR_MASK_ACCOUNTING.csv",
        "reports/plan24_r2/WP76_SAR_TIMING_CONTRACT.csv",
        "reports/plan24_r2/WP76_SAR_THRESHOLD_SENSITIVITY.csv",
        "reports/plan24_r2/WP76_SAR_METRICS.csv",
        "reports/plan24_r2/WP76_SAR_FSS_SCALE_CURVE.csv",
        "reports/plan24_r2/WP76_SAR_BOOTSTRAP.csv",
        "reports/plan24_r2/WP76_INDEPENDENCE_LEDGER.csv",
        "reports/plan24_r2/WP76_SAR_REGION_COVERAGE.csv",
        "reports/plan24_r2/WP76_SAR_AUDIT_FINDINGS.csv",
        "reports/plan24_r2/WP76_SAR_OBSERVATION_OPERATOR_AUDIT.md",
        "scripts/plan24_r2/24r2_wp76_sar_operator_audit.py",
        "tests/plan24_r2/test_wp76_sar_operator_audit.py",
        "logs/wp76_run.log",
    ]
    man = write_manifest(deliv)
    man["n_mask_accounting_rows"] = int(len(mask))
    man["n_metric_rows"] = int(len(met))
    man["n_fss_scale_rows"] = int(len(fss))
    man["n_bootstrap_rows"] = int(len(boot))
    # validate with the canonical validator
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    err = validate_manifest_fields(man)
    man["validate_manifest_fields"] = err
    (MAN / "wp76_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    if err:
        print("VALIDATION ERRORS:", err)
        return 1
    print("WP76 done:", len(scene), "scenes,", len(mask), "mask rows,", len(met), "metrics rows")
    print("scene contract cols unfilled:", int(scene.isna().any().sum()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
