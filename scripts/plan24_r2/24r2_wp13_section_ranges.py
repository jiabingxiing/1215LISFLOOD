#!/usr/bin/env python3
"""WP13.3：109 个断面的河段分级与参数范围表。

只读、纯离线。产出：
- data_catalog/plan24_r2/channel_section_parameter_ranges.csv —— 109 断面参数区间表（每行一个断面，
  列含 W/dx、断面-河道夹角、曲率/弯道半径、中心线偏移、A/P/R/K/V(η) 参考值、岸顶/河床不确定性、
  宽度/河床/n 的来源与置信范围、分类标签）。
- reports/plan24_r2/WP13_SECTION_STAGE_CURVES.csv —— 109 断面 × 水位相对台阶的 A/P/R/K/V 曲线。
- manifests/plan24_r2/P24R2_WP13_section_ranges.json

**不使用单一河宽阈值机械分类**：这里给的是多维标签（宽度格数分组、夹角、曲率、汇口、中心线偏移），
由 `WP13_LOCAL_ARCHITECTURE_MATRIX` 选择原型时联合使用；没有一个 `W < X ⇒ class` 的裁定。
**所有断面均为 `remote_sensing_width__dem_derived_bed`，不得称“实测断面”。**

用法: .venv/bin/python scripts/plan24_r2/24r2_wp13_section_ranges.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

WP08 = C.REP / "WP08_SECTION_HYDRAULIC_GEOMETRY.csv"
REACH = ROOT / "data/derived/plan24_r2/reach/reach_definition.json"
CORRIDOR = ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif"
DEM50 = C.RUNS / "P24R2-C0-E2-BASE/dem.asc"
OUT_CSV = ROOT / "data_catalog/plan24_r2/channel_section_parameter_ranges.csv"
OUT_CURVES = C.REP / "WP13_SECTION_STAGE_CURVES.csv"
OUT_JSON = C.MAN / "P24R2_WP13_section_ranges.json"


def _load_wp08():
    spec = importlib.util.spec_from_file_location(
        "wp08", ROOT / "scripts/plan24_r2/24r2_wp08_section_geometry.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def curvature(xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """沿链程的三点外接圆曲率 (deg/km) 与弯道半径 (m)。端点用相邻段方向。"""
    n = len(xy)

    def cr(a, b):
        return a[0] * b[1] - a[1] * b[0]

    kg = np.full(n, np.nan)
    rad = np.full(n, np.nan)
    for i in range(1, n - 1):
        a, b, c = xy[i - 1], xy[i], xy[i + 1]
        la, lb, lc = np.linalg.norm(b - a), np.linalg.norm(c - b), np.linalg.norm(c - a)
        area = 0.5 * abs(cr(b - a, c - a))
        if area > 1e-6:
            rad[i] = la * lb * lc / (4 * area)
        v1, v2 = b - a, c - b
        ang = np.degrees(np.arctan2(cr(v1, v2), np.dot(v1, v2)))
        kg[i] = abs(ang) / ((la + lb) / 2.0 / 1000.0)
    kg[0], kg[-1] = kg[1], kg[-2]
    rad[0], rad[-1] = rad[1], rad[-2]
    return kg, rad


def main() -> int:
    t0 = time.time()
    wp08 = _load_wp08()
    d = pd.read_csv(WP08)
    rd = json.loads(REACH.read_text())
    secs = rd["sections"]
    xy = np.array([[s["x"], s["y"]] for s in secs])
    kg, rad = curvature(xy)

    # 50 m DEM 与走廊 → band_geometry 曲线
    dem50, _ = C.read_asc_fast(DEM50)
    import rasterio
    with rasterio.open(CORRIDOR) as ds:
        corridor = ds.read(1).astype(float)
    g50 = wp08.grid_from_asc(DEM50)

    curve_rows = []
    bf = {}
    for s in secs:
        k = int(s["k"])
        band = wp08.band_offsets(g50, corridor, s["x"], s["y"], s["tx"], s["ty"])
        if band is None:
            bf[k] = None
            continue
        b = wp08.band_geometry(dem50, g50, band, s["x"], s["y"], s["tx"], s["ty"], n_lev=32)
        if b is None:
            bf[k] = None
            continue
        cur = b["curve"].copy()
        cur["k"] = k
        cur["stage_rel_m"] = cur["eta"] - b["zmin"]
        curve_rows.append(cur)
        st = wp08.at_stage(cur, b["zmax"])
        bf[k] = dict(P_bf_m=st["P_proj"], R_bf_m=st["R"], K_bf=st["K"])

    curves = pd.concat(curve_rows, ignore_index=True)[
        ["k", "stage_rel_m", "eta", "A", "P_proj", "P_step", "R", "K", "V"]]
    curves.to_csv(OUT_CURVES, index=False, encoding="utf-8-sig")

    out = d.copy()
    xyd = {int(s["k"]): (s["x"], s["y"]) for s in secs}
    out["x"] = [xyd[int(k)][0] for k in out["k"]]
    out["y"] = [xyd[int(k)][1] for k in out["k"]]
    out["W_over_dx"] = out["W_m_band"] / 50.0
    out["curv_deg_per_km"] = kg
    out["bend_radius_m"] = rad

    for a, b, col in [("W_m_band", "W_grwl_m", "W_band_grwl"), ("W_m_band", "W_emp_m", "W_band_emp")]:
        out[col] = np.abs(out[a] - out[b])
    arr = out[["W_m_band", "W_grwl_m", "W_emp_m"]].to_numpy(dtype=float)
    out["W_lo_m"] = np.nanmin(arr, axis=1)
    out["W_hi_m"] = np.nanmax(arr, axis=1)
    out["W_range_ratio"] = out["W_hi_m"] / out["W_lo_m"].replace(0, np.nan)

    out["depth_bf_lo_m"] = out[["depth_bf_C0_m", "depth_bf_C2a_m"]].min(axis=1)
    out["depth_bf_hi_m"] = out[["depth_bf_C0_m", "depth_bf_C2a_m"]].max(axis=1)
    out["bankfull_unc_m"] = (out["bankfull_C0_m"] - out["bankfull_C2a_m"]).abs()
    out["thalweg_unc_m"] = (out["thalweg_C0_m"] - out["thalweg_C2a_m"]).abs()
    out["area_bf_unc_pct"] = (
        (out["area_bf_C0_m2"] - out["area_bf_C2a_m2"]).abs()
        / out["area_bf_C0_m2"].replace(0, np.nan) * 100.0)

    out["P_bf_m"] = [bf.get(int(k), {}).get("P_bf_m", np.nan) if bf.get(int(k)) else np.nan
                     for k in out["k"]]
    out["R_bf_m"] = [bf.get(int(k), {}).get("R_bf_m", np.nan) if bf.get(int(k)) else np.nan
                     for k in out["k"]]
    out["K_bf_50m"] = [bf.get(int(k), {}).get("K_bf", np.nan) if bf.get(int(k)) else np.nan
                       for k in out["k"]]

    # 来源与置信范围（不造数）
    out["n_channel_c0"] = 0.03
    out["n_prior_lo"] = 0.03
    out["n_prior_hi"] = 0.10
    out["n_source"] = "C0 calibration param n_c=0.03 (fixed, not tuned)"
    out["n_confidence"] = "UNKNOWN (no measured channel n)"
    out["n_note"] = ("n_prior 0.03-0.10 = WP06 roughness band (floodplain/effective), "
                     "not a channel n measurement; n_prior.csv water row forbids main-channel use")

    # 多维标签：没有单一宽度阈值裁定
    def wclass(nc):
        if not np.isfinite(nc):
            return "invalid"
        return {1: "w1cell", 2: "w2cell", 3: "w3cell", 4: "w4cell"}.get(int(nc), "w5plus")

    out["width_class"] = [wclass(x) for x in out["n_cells_50m"]]
    out["tag_narrow_le2"] = out["n_cells_50m"] <= 2
    out["tag_wide_ge5"] = out["n_cells_50m"] >= 5
    out["tag_oblique_ge60"] = out["angle_section_to_channel_deg"] >= 60
    out["tag_bend_top10"] = out["curv_deg_per_km"] >= out["curv_deg_per_km"].quantile(0.90)
    out["tag_offset_ge30"] = out["center_offset_C0_m"].abs() >= 30

    # 汇口：upa 相对上一断面的跳变
    upa = out["upa_km2"].to_numpy(dtype=float)
    jump = np.zeros(len(out))
    jump[1:] = upa[1:] / np.maximum(upa[:-1], 1e-9) - 1.0
    prev = np.concatenate([[np.nan], upa[:-1]])
    out["upa_jump_frac"] = jump
    # 汇口：上一断面 upa 正常（>1000 km2，排除 WP08 已知的 upa 缺测小值 0.0159）且跳变 >20%
    out["tag_confluence"] = (jump > 0.20) & (prev > 1000.0)

    # 预注册的 5 个局部原型（见 wp13_local_architecture_matrix.yaml）
    proto = {33: "P1_narrow_1cell", 4: "P2_2cell", 9: "P3_wide_5cell",
             59: "P4_bend_R292m", 89: "P5_confluence"}
    out["prototype_id"] = out["k"].map(lambda x: proto.get(int(x), ""))
    out["confidence_tier"] = out["confidence_tier"].fillna("remote_sensing_width__dem_derived_bed")

    # 列序整理
    keep = ["k", "valid", "s_m", "x", "y", "upa_km2", "W_m_band", "W_grwl_m", "W_emp_m", "W_lo_m", "W_hi_m",
            "W_range_ratio", "W_over_dx", "n_cells_50m", "W_ratio_grid",
            "angle_section_to_channel_deg", "curv_deg_per_km", "bend_radius_m",
            "center_offset_C0_m", "center_offset_C2a_m",
            "depth_bf_C0_m", "depth_bf_C2a_m", "depth_bf_lo_m", "depth_bf_hi_m",
            "bankfull_C0_m", "bankfull_C2a_m", "bankfull_unc_m",
            "thalweg_C0_m", "thalweg_C2a_m", "thalweg_unc_m",
            "area_bf_C0_m2", "area_bf_C2a_m2", "area_bf_unc_pct",
            "P_bf_m", "R_bf_m", "K_bf_50m", "A_ref_50m", "K_ref_50m", "V_ref_50m",
            "rel50_A_ref", "rel50_K_ref", "rel50_V_ref",
            "n_channel_c0", "n_prior_lo", "n_prior_hi", "n_source", "n_confidence", "n_note",
            "high_resolution_risk", "confidence_tier",
            "width_class", "tag_narrow_le2", "tag_wide_ge5", "tag_oblique_ge60",
            "tag_bend_top10", "tag_offset_ge30", "tag_confluence", "upa_jump_frac",
            "prototype_id"]
    out = out[keep]
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    summary = {
        "wp": "WP13", "created_utc": C.now_utc(), "script": "24r2_wp13_section_ranges.py",
        "n_sections": int(len(out)), "n_valid": int(out["valid"].fillna(False).astype(bool).sum()),
        "width_class_counts": out["width_class"].value_counts(dropna=False).to_dict(),
        "n_tag_narrow_le2": int(out["tag_narrow_le2"].sum()),
        "n_tag_wide_ge5": int(out["tag_wide_ge5"].sum()),
        "n_tag_oblique_ge60": int(out["tag_oblique_ge60"].sum()),
        "n_tag_bend_top10": int(out["tag_bend_top10"].sum()),
        "n_tag_offset_ge30": int(out["tag_offset_ge30"].sum()),
        "n_tag_confluence": int(out["tag_confluence"].sum()),
        "confluence_k": out.loc[out["tag_confluence"], "k"].astype(int).tolist()[:30],
        "prototypes": {r["prototype_id"]: int(r["k"]) for r in out.to_dict("records") if r["prototype_id"]},
        "curvature": {"min_radius_m": float(out["bend_radius_m"].min()),
                      "median_radius_m": float(out["bend_radius_m"].median()),
                      "max_deg_per_km": float(out["curv_deg_per_km"].max())},
        "confidence_tier": out["confidence_tier"].value_counts().to_dict(),
        "outputs": {str(OUT_CSV.relative_to(ROOT)): C.sha256(OUT_CSV),
                    str(OUT_CURVES.relative_to(ROOT)): C.sha256(OUT_CURVES)},
        "inputs": {str(WP08.relative_to(ROOT)): C.sha256(WP08),
                   str(REACH.relative_to(ROOT)): C.sha256(REACH)},
        "wall_s": round(time.time() - t0, 1),
    }
    C.write_json(OUT_JSON, summary)
    print(json.dumps({k: summary[k] for k in ("n_sections", "n_valid", "width_class_counts",
                                              "n_tag_narrow_le2", "n_tag_oblique_ge60",
                                              "n_tag_bend_top10", "n_tag_confluence",
                                              "prototypes")}, ensure_ascii=False))
    print("wall_s", summary["wall_s"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
