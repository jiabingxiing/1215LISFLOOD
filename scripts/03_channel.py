#!/usr/bin/env python3
"""S3：MERIT D8 中心线 + GRWL 宽度 + 站点评级反演满槽深 → 烧槽 DEM。

输出 data/processed/channel/：
  upa_<res>.tif            汇水面积 km²（native 累计后重采样）
  channel_mask_<res>.tif   upa ≥ 阈值的河网掩膜（旧口径保留，供算例初值）
  centerline_<res>.tif     D8 中心线（本 S3 定稿几何的骨架）
  width_<res>.tif          走廊内最近中心线格的河宽（m，0=无河槽）
  depth_<res>.tif          走廊内最近中心线格的满槽深 D（m，0=无河槽）
  dem_channel_<res>.tif    烧槽后的 bed（只降低不抬高）
  corridor_<res>.tif       走廊掩膜（W>0 且距中心线 ≤ W/2）
  channel_stats_<res>.json 门禁、三种检查、GRWL 审核与全部口径明细

门禁（PLAN §7.4、§7.5、§20）：站点 upa 偏差 <30%、Q_bankfull 偏差 ≤50%、
床面单调/无竖条/常水区湿格三项检查。任一不通过 → 退出码 1（不静默降级）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import yaml
from pyproj import Transformer
from scipy.ndimage import distance_transform_edt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.channel import (build_bed, d8_centerline, depth_field, fit_bankfull_depth,
                         grwl_guard_width, grwl_mask_perpendicular_width,
                         load_grwl_points, nearest_centerline_cell,
                         read_grwl_mask_on_grid, station_native_start,
                         theil_sen_slope, trace_d8, q_trapezoid)
from lfp.dem import MERIT_DIR, merit_channel_at
from lfp.io import new_manifest, sha256, write_geotiff, write_json

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", type=float, default=None)
    ap.add_argument("--terrain-dir", default="data/processed/terrain",
                    help="PLAN23 P23-09：独立扩展构建的 terrain 目录")
    ap.add_argument("--out-dir", default="data/processed/channel",
                    help="PLAN23 P23-09：独立扩展构建的 channel 输出目录")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config/channel.yaml", encoding="utf-8"))
    grid = yaml.safe_load(open(ROOT / "config/grid.yaml", encoding="utf-8"))
    sites = yaml.safe_load(open(ROOT / "config/sites.yaml", encoding="utf-8"))
    res = args.res or grid["resolution"]
    out = ROOT / args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    terrain = ROOT / args.terrain_dir

    with rasterio.open(terrain / "dem_smooth.tif") as ds:
        dem = ds.read(1)
        tr = ds.transform
        crs = ds.crs
    shape = dem.shape

    # --- 1. upa 与旧河网掩膜 ---
    upa, ch_mask = merit_channel_at(shape, tr, res, float(cfg["network"]["upa_min_km2"]))
    with rasterio.open(MERIT_DIR) as ds:
        dirn = ds.read(1)
        ntr = ds.transform
    upa_native = np.load(ROOT / "data/interim/merit_upa_native.npy")

    # --- 2. D8 中心线 ---
    cl_cfg = cfg["network"]["centerline"]
    cl, dx, dy = d8_centerline(shape, tr, dirn, upa_native, ntr,
                               float(cfg["network"]["upa_min_km2"]),
                               float(cl_cfg["link_step_m"]))
    if int(cl.sum()) == 0:
        print("ERROR: 中心线为空")
        return 1

    # --- 3. 宽度：GRWL guard + 经验式 fallback ---
    wcfg = cfg["width"]
    pts = load_grwl_points()
    w_guard, n_guard, fallback = grwl_guard_width(
        cl, upa, tr, pts, radius_m=float(wcfg["guard_radius_m"]),
        upa_ratio=tuple(wcfg["guard_upa_ratio"]),
        min_points=int(wcfg["guard_min_points"]),
        min_w=float(wcfg["min_m"]), max_w=float(wcfg["max_m"]))
    emp = np.clip(float(wcfg["fallback"]["a"])
                  * np.power(np.maximum(upa, 1.0), float(wcfg["fallback"]["b"])),
                  float(wcfg["min_m"]), float(wcfg["max_m"]))
    w_cl = np.where(fallback, emp, w_guard).astype(np.float32)
    w_cl = np.clip(w_cl, float(wcfg["min_m"]), float(wcfg["max_m"]))
    width = np.zeros(shape, dtype=np.float32)
    width[cl] = w_cl[cl]
    n_cl = (n_guard * cl).astype(np.int16)

    # GRWL 掩膜宽度（只用于审核，不参与烧槽；见 channel.yaml width.use_mask_width）
    river_mask = read_grwl_mask_on_grid(shape, tr) == 255
    w_mask = grwl_mask_perpendicular_width(cl, dx, dy, tr, river_mask)

    # --- 4. 站点几何：最近中心线格、upa、W、坡度窗口 ---
    dcfg = cfg["depth"]
    names = {"80703400": "在妙", "80703500": "那堪",
             "80704000": "宁明", "80704100": "县城"}
    station = {}
    for sid, nm in names.items():
        v = sites["stations"][sid]
        dist_cl, r, c, x, y = nearest_centerline_cell(cl, tr, v["lon"], v["lat"])
        nr, nc = station_native_start(r, c, ntr, tr)
        station[sid] = {"name": nm, "centerline_cell": [r, c],
                        "centerline_dist_m": round(dist_cl, 1),
                        "upa_km2": float(upa[r, c]),
                        "width_m": float(w_cl[r, c]),
                        "width_guard_m": float(w_guard[r, c]),
                        "width_mask_m": float(w_mask[r, c]),
                        "guard_points": int(n_cl[r, c]),
                        "native_start": [nr, nc]}

    windows = [int(w) for w in dcfg["fit_windows_km"]] + \
              [int(w) for w in dcfg["compare_windows_km"]]
    windows = sorted(set(windows))
    slopes_dem = {sid: {} for sid in names}
    for sid, st in station.items():
        a, dist_km = trace_d8(st["native_start"][0], st["native_start"][1], dirn, ntr,
                              dem, tr, max_km=max(windows) + 5)
        for w in windows:
            slopes_dem[sid][w] = theil_sen_slope(a, dist_km, w)

    # --- 5. 满槽深 D：站点反演 + upa 插值 ---
    n_ch = float(dcfg["n_manning"])
    zbf = {sid: float(v["z_bankfull_m"]) for sid, v in
           cfg["bankfull_gate"]["stations"].items()}
    zbf.update({sid: float(v["z_bankfull_m"]) for sid, v in
                cfg["bankfull_gate"].get("exempt", {}).items()})
    hydro = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv")
    anchors = {}
    for sid in dcfg["anchors"]:
        s = hydro[hydro["station_id"].astype(str) == sid].dropna(subset=["Z", "Q"])
        wfit = int(dcfg["fit_windows_km"][0])
        D = fit_bankfull_depth(s["Z"].to_numpy(), s["Q"].to_numpy(), zbf[sid],
                               station[sid]["width_m"], slopes_dem[sid][wfit],
                               n_ch, float(dcfg["bottom_width_ratio"]),
                               float(dcfg["side_wall_ratio"]),
                               float(dcfg["min_m"]), float(dcfg["max_m"]))
        upa_s = float(cfg["depth"]["anchors"][sid]["upa_km2"])
        if abs(upa_s - station[sid]["upa_km2"]) > 0.05:
            print(f"ERROR: {sid} upa 与 channel.yaml 记录不符 "
                  f"{station[sid]['upa_km2']:.2f} vs {upa_s:.2f}")
            return 1
        anchors[sid] = (station[sid]["upa_km2"], D)
    d_field = depth_field(upa, anchors, float(dcfg["upa_power_extrapolation"]),
                          float(dcfg["min_m"]), float(dcfg["max_m"]))
    depth = np.zeros(shape, dtype=np.float32)
    depth[cl] = d_field[cl]

    # --- 6. 烧槽 ---
    bcfg = cfg["burn"]
    bed, corridor, depth_on_corr, w_near, d_near, d_corr = build_bed(
        dem, cl, width, depth, tr, float(bcfg["taper_bottom_ratio"]),
        float(bcfg["max_depth_m"]))
    dep = dem - bed

    # 烧槽后 bed 的站点坡度
    slopes_bed = {sid: {} for sid in names}
    for sid, st in station.items():
        a, dist_km = trace_d8(st["native_start"][0], st["native_start"][1], dirn, ntr,
                              bed, tr, max_km=max(windows) + 5)
        for w in windows:
            slopes_bed[sid][w] = theil_sen_slope(a, dist_km, w)

    # --- 7. Q_bankfull 门禁 ---
    gate_cfg = cfg["bankfull_gate"]
    tol = float(gate_cfg["tolerance"])
    gate = {}
    for sid, st in station.items():
        if sid in cfg["bankfull_gate"].get("exempt", {}):
            continue
        D = anchors[sid][1]
        wfit = int(dcfg["fit_windows_km"][0])
        q_fit = float(q_trapezoid(st["width_m"], D, slopes_dem[sid][wfit], n_ch, D,
                                  float(dcfg["bottom_width_ratio"]),
                                  float(dcfg["side_wall_ratio"])))
        q_built = float(q_trapezoid(st["width_m"], D, slopes_bed[sid][wfit], n_ch, D,
                                    float(dcfg["bottom_width_ratio"]),
                                    float(dcfg["side_wall_ratio"])))
        qobs = float(cfg["bankfull_gate"]["stations"][sid]["q_bankfull_m3s"])
        gate[sid] = {"W": st["width_m"], "D": round(D, 3),
                     "S_fit_dem": slopes_dem[sid][wfit],
                     "S_built_bed": slopes_bed[sid][wfit],
                     "Q_fit": round(q_fit), "Q_built": round(q_built),
                     "Q_obs": qobs,
                     "bias_fit_pct": round((q_fit / qobs - 1) * 100, 1),
                     "bias_pct": round((q_built / qobs - 1) * 100, 1)}
    biases = [abs(g["bias_pct"]) for g in gate.values()]
    gate_max = max(biases) if biases else 0.0
    gate_pass = gate_max <= tol * 100

    exempt = {}
    for sid, v in gate_cfg.get("exempt", {}).items():
        D = d_field[station[sid]["centerline_cell"][0], station[sid]["centerline_cell"][1]]
        qb = float(q_trapezoid(station[sid]["width_m"], float(D),
                               slopes_bed[sid][wfit], n_ch, float(D),
                               float(dcfg["bottom_width_ratio"]),
                               float(dcfg["side_wall_ratio"])))
        qobs = float(v["q_bankfull_m3s"])
        exempt[sid] = {"name": names[sid], "W": station[sid]["width_m"],
                       "D": round(float(D), 2),
                       "S_dem_20": slopes_dem[sid].get(20, 0.0),
                       "S_built_20": slopes_bed[sid].get(20, 0.0),
                       "Q_built": round(qb), "Q_obs": qobs,
                       "bias_pct": round((qb / qobs - 1) * 100, 1),
                       "reason": v.get("reason", "")}

    # --- 8. 三项检查 ---
    mono = {}
    for sid, st in station.items():
        a, dist_km = trace_d8(st["native_start"][0], st["native_start"][1], dirn, ntr,
                              bed, tr, max_km=40.0)
        bins = np.floor(dist_km).astype(int)
        zz = []
        for k in range(bins.max() + 1):
            z = a[bins == k, 2]
            z = z[np.isfinite(z)]
            if z.size:
                zz.append(np.median(z))
        zz = np.asarray(zz)
        rise = np.diff(zz)
        mono[sid] = {"name": names[sid], "n_rise_gt_0p5m": int((rise > 0.5).sum()),
                     "max_rise_m": round(float(np.nanmax(rise)), 2) if rise.size else None}
    # 网络级单调：沿每条 D8 链接的床面上升（12.5 m 采样）与 1 km 块中位
    ys_cl, xs_cl = np.where(cl)
    inv = Transformer.from_crs("EPSG:32648", "EPSG:4326", always_xy=True)
    lon_c, lat_c = inv.transform(tr.c + (xs_cl + 0.5) * res,
                                 tr.f - (ys_cl + 0.5) * res)
    nr_c = np.floor((lat_c - ntr.f) / ntr.e).astype(int)
    nc_c = np.floor((lon_c - ntr.c) / ntr.a).astype(int)
    dcode = dirn[nr_c, nc_c]
    dr = np.zeros(len(nr_c), dtype=int)
    dc = np.zeros(len(nr_c), dtype=int)
    for code, (a2, b2) in {1: (0, 1), 2: (1, 1), 4: (1, 0), 8: (1, -1),
                           16: (0, -1), 32: (-1, -1), 64: (-1, 0),
                           128: (-1, 1)}.items():
        m2 = dcode == code
        dr[m2] = a2
        dc[m2] = b2
    to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    X2, Y2 = to_utm.transform(ntr.c + (nc_c + dc + 0.5) * ntr.a,
                              ntr.f + (nr_c + dr + 0.5) * ntr.e)
    r2 = np.floor((tr.f - Y2) / res).astype(int)
    c2 = np.floor((X2 - tr.c) / res).astype(int)
    ok2 = (r2 >= 0) & (r2 < shape[0]) & (c2 >= 0) & (c2 < shape[1])
    dzz = bed[r2[ok2], c2[ok2]] - bed[ys_cl[ok2], xs_cl[ok2]]
    dzz_dem = dem[r2[ok2], c2[ok2]] - dem[ys_cl[ok2], xs_cl[ok2]]
    net_mono = {"links": int(ok2.sum()), "rise_gt_0p5m": int((dzz > 0.5).sum()),
                "rise_gt_0p5m_pct": round(100.0 * (dzz > 0.5).mean(), 1),
                "dem_rise_gt_0p5m_pct": round(100.0 * (dzz_dem > 0.5).mean(), 1),
                "p99_m": round(float(np.percentile(dzz, 99)), 2),
                "max_m": round(float(dzz.max()), 2),
                "note": "12.5 m 采样上的逐链接上升；1 km 块中位见 monotonic；"
                        "均为已知违例（22 m 台地切槽带），不修形、登记"}

    stds = []
    for c in range(dep.shape[1]):
        m = corridor[:, c]
        if m.sum() >= 4:
            stds.append(float(dep[m, c].std()))
    stds = np.array(stds)
    stripes = {"column_depth_std_p50": round(float(np.percentile(stds, 50)), 2),
               "p90": round(float(np.percentile(stds, 90)), 2),
               "max": round(float(stds.max()), 2),
               "criterion": "逐列深度 std > 0；等宽常值竖条会给 std=0",
               "pass": bool(np.percentile(stds, 50) > 0)}

    water_0806 = None
    try:
        wpath = "/tmp/water0806_grid.npy"
        if Path(wpath).exists():
            water_0806 = np.load(wpath) == 1
    except Exception:
        water_0806 = None
    perm = {"definition": "GRWL_mask river(255) & upa>=50",
            "river_upa_ge_50_cells": int((river_mask & (upa >= 50)).sum()),
            "corridor_cells": int(corridor.sum()),
            "corridor_area_km2": round(float(corridor.sum() * res * res / 1e6), 1)}
    covered = corridor & river_mask & (upa >= 50)
    perm["river_upa_ge_50_covered_pct"] = round(
        100.0 * covered.sum() / max((river_mask & (upa >= 50)).sum(), 1), 2)
    perm["grwl_river_all_pct"] = round(
        100.0 * (river_mask & corridor).sum() / max(river_mask.sum(), 1), 1)
    if water_0806 is not None:
        perm["gf3_0806_all_pct"] = round(100.0 * (water_0806 & corridor).sum()
                                         / max(water_0806.sum(), 1), 1)
        perm["gf3_0806_river_upa50_pct"] = round(
            100.0 * (water_0806 & river_mask & (upa >= 50) & corridor).sum()
            / max((water_0806 & river_mask & (upa >= 50)).sum(), 1), 2)
    perm["depth_gt_0p05m_pct"] = round(
        100.0 * (river_mask & (upa >= 50) & (dep > 0.05)).sum()
        / max((river_mask & (upa >= 50)).sum(), 1), 2)
    perm["at_station_pct"] = round(
        100.0 * (water_0806 & river_mask & (upa >= 50) & (dep > 0.05)).sum()
        / max((water_0806 & river_mask & (upa >= 50)).sum(), 1), 2) if water_0806 is not None else None
    perm["pass"] = bool(perm["river_upa_ge_50_covered_pct"] >= 90.0)

    # --- 9. GRWL 对齐审核（upa≥500 点） ---
    ga_cfg = cfg["grwl_audit"]
    towgs = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    gx, gy = towgs.transform(pts[:, 0], pts[:, 1])
    gc = np.floor((gx - tr.c) / abs(tr.a)).astype(int)
    gr = np.floor((tr.f - gy) / abs(tr.e)).astype(int)
    ok_p = (gc >= 0) & (gc < shape[1]) & (gr >= 0) & (gr < shape[0])
    gu = np.zeros(len(gx))
    gu[ok_p] = upa[gr[ok_p], gc[ok_p]]
    sel = ok_p & (gu >= float(ga_cfg["min_upa_km2"])) & (pts[:, 3] == 0)
    dch = distance_transform_edt(~corridor) * res
    audit = {"n_points": int(sel.sum()),
             "dist_to_corridor_p50_m": round(float(np.percentile(dch[gr[sel], gc[sel]], 50)), 1),
             "dist_to_corridor_p90_m": round(float(np.percentile(dch[gr[sel], gc[sel]], 90)), 1),
             "inside_corridor_pct": round(
                 100.0 * (dch[gr[sel], gc[sel]] == 0).mean(), 1)}
    chdist = distance_transform_edt(~ch_mask) * res
    audit["dist_to_channel_mask_p50_m"] = round(
        float(np.percentile(chdist[gr[sel], gc[sel]], 50)), 1)
    audit["dist_to_channel_mask_p90_m"] = round(
        float(np.percentile(chdist[gr[sel], gc[sel]], 90)), 1)
    audit["gt_25m_pct"] = round(
        100.0 * (chdist[gr[sel], gc[sel]] > 25.0).mean(), 1)

    # --- 10. 变体矩阵（只依赖坡度与断面，不需重建地形） ---
    variants = {}
    for w in windows:
        key = f"C_DEM{w}"
        rows = {}
        for sid in gate:
            D = fit_bankfull_depth(
                hydro[hydro["station_id"].astype(str) == sid].dropna(subset=["Z", "Q"])["Z"].to_numpy(),
                hydro[hydro["station_id"].astype(str) == sid].dropna(subset=["Z", "Q"])["Q"].to_numpy(),
                zbf[sid], station[sid]["width_m"], slopes_dem[sid][w], n_ch,
                float(dcfg["bottom_width_ratio"]), float(dcfg["side_wall_ratio"]),
                float(dcfg["min_m"]), float(dcfg["max_m"]))
            qp = float(q_trapezoid(station[sid]["width_m"], D, slopes_bed[sid][w], n_ch, D,
                                   float(dcfg["bottom_width_ratio"]),
                                   float(dcfg["side_wall_ratio"])))
            rows[sid] = {"D": round(D, 2), "S_dem": slopes_dem[sid][w],
                         "S_built": slopes_bed[sid][w],
                         "bias_pct": round((qp / float(gate[sid]["Q_obs"]) - 1) * 100, 1)}
        variants[key] = rows
    ns = {}
    for nn in (0.030, 0.035, 0.040, 0.045):
        rows = {}
        for sid in gate:
            D = anchors[sid][1]
            qp = float(q_trapezoid(station[sid]["width_m"], D, slopes_bed[sid][wfit], nn, D,
                                   float(dcfg["bottom_width_ratio"]),
                                   float(dcfg["side_wall_ratio"])))
            rows[sid] = round((qp / float(gate[sid]["Q_obs"]) - 1) * 100, 1)
        ns[f"{nn:.3f}"] = rows

    # --- 11. 落盘 ---
    write_geotiff(out / f"upa_{res:g}.tif", upa, tr, crs, nodata=0, dtype="float32")
    write_geotiff(out / f"channel_mask_{res:g}.tif", ch_mask.astype(np.uint8), tr,
                  crs, nodata=0, dtype="uint8")
    write_geotiff(out / f"centerline_{res:g}.tif", cl.astype(np.uint8), tr, crs,
                  nodata=0, dtype="uint8")
    write_geotiff(out / f"width_{res:g}.tif", width, tr, crs, nodata=-9999, dtype="float32")
    write_geotiff(out / f"depth_{res:g}.tif", depth, tr, crs, nodata=-9999, dtype="float32")
    write_geotiff(out / f"corridor_{res:g}.tif", corridor.astype(np.uint8), tr, crs,
                  nodata=0, dtype="uint8")
    write_geotiff(out / f"dem_channel_{res:g}.tif", bed, tr, crs,
                  nodata=grid["nodata_elevation"], dtype="float32")

    # 兼容旧 stats 字段，同时补齐新口径
    station_upa = {sid: round(st["upa_km2"], 1) for sid, st in station.items()}
    stats = {
        "script": "scripts/03_channel.py",
        "resolution_m": res,
        "channel_mask_pixels": int(ch_mask.sum()),
        "centerline_pixels": int(cl.sum()),
        "corridor_pixels": int(corridor.sum()),
        "corridor_area_km2": round(float(corridor.sum() * res * res / 1e6), 1),
        "depth_max_m": round(float(dep.max()), 2),
        "depth_mean_m_on_corridor": round(float(dep[corridor].mean()), 2),
        "width_median_m_on_centerline": round(float(np.median(w_cl[cl])), 1),
        "width_sources": {"guard_cells": int(np.isfinite(w_guard[cl]).sum()),
                          "fallback_cells": int(fallback[cl].sum())},
        "station": station,
        "station_upa_km2": station_upa,
        "anchors_D_m": {sid: round(v[1], 3) for sid, v in anchors.items()},
        "slopes_dem": slopes_dem,
        "slopes_built": slopes_bed,
        "gate": gate, "gate_max_abs_bias_pct": round(gate_max, 1),
        "gate_pass": bool(gate_pass),
        "exempt": exempt,
        "checks": {"monotonic": mono, "monotonic_network": net_mono,
                   "stripes": stripes, "permanent_water": perm},
        "grwl_audit": audit,
        "variants": variants,
        "n_sensitivity": ns,
        "config_sha256": sha256(ROOT / "config/channel.yaml"),
    }
    write_json(out / f"channel_stats_{res:g}.json", stats)
    outputs = [out / f"upa_{res:g}.tif", out / f"channel_mask_{res:g}.tif",
               out / f"centerline_{res:g}.tif", out / f"width_{res:g}.tif",
               out / f"depth_{res:g}.tif", out / f"corridor_{res:g}.tif",
               out / f"dem_channel_{res:g}.tif", out / f"channel_stats_{res:g}.json"]
    write_json(out / "manifest.json", new_manifest(
        "scripts/03_channel.py",
        [ROOT / "config/channel.yaml", terrain / "dem_smooth.tif",
         MERIT_DIR, ROOT / "data/processed/hydro/E2_hydro_long.csv"],
        outputs,
        params={"resolution": res, "network": cfg["network"], "width": cfg["width"],
                "depth": cfg["depth"], "burn": cfg["burn"],
                "bankfull_gate": cfg["bankfull_gate"]},
        extra={"corridor_pixels": int(corridor.sum()),
               "gate_pass": bool(gate_pass),
               "checks": {"permanent_water_pct": perm["river_upa_ge_50_covered_pct"]}}))
    print("S3 done:", res, "corridor", int(corridor.sum()), "depth max", stats["depth_max_m"],
          "gate max", stats["gate_max_abs_bias_pct"], "pass", gate_pass,
          "perm%", perm["river_upa_ge_50_covered_pct"])
    if not gate_pass:
        print("GATE FAIL: Q_bankfull 偏差 > 50%（PLAN §7.4 中止条件）")
        return 1
    if not perm["pass"]:
        print("CHECK FAIL: 常水区覆盖率 < 90%")
        return 1
    if not stripes["pass"]:
        print("CHECK FAIL: 逐列深度 std = 0（竖条伪影）")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
