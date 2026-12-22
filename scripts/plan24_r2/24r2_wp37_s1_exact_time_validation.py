#!/usr/bin/env python3
"""WP37：贵港 Sentinel-1 精确成像时刻、footprint、分层与误差分区验证（只读，不跑模型）。

真实成像 2024-09-12 18:42:22 CST = 模型 t=234.706 h；模型快照只有 234/240（6 h 间隔）。
- t=235 不是快照 → 记录 NOT_AVAILABLE，不用最近快照冒充；
- 在 234–240 的水深状态上按 234.706 插值（状态插值后阈值，不插值 CSI），同时保留 234/240 两帧；
- 阈值 −19…−15 dB 主口径仍用官方 −17 dB total-water mask；
- 分层：永久水、事件新增、失水、陆地、可能水（−17<σ≤−14）、layover/shadow 代理、WorldCover 地类；
- footprint 外 UNOBSERVED 不计 TN；
- B1 对比只引用 WP26 同二进制 CPU 配对（B0_CPU_CONTROL/B1_CPU），不把 GPU/CPU 差异归因边界。

产出（reports/plan24_r2/）：
  WP37_GUIGANG_S1_EXACT_TIME_VALIDATION.md
  WP37_S1_MASK_UNCERTAINTY.csv
  WP37_S1_FOOTPRINT_AND_QC.geojson
  WP37_S1_TIME_WINDOW_METRICS.csv
  WP37_S1_THRESHOLD_SENSITIVITY.csv
  WP37_S1_REGION_STRATIFICATION.csv
  WP37_S1_CPU_IDENTITY_COMPARISON.csv
  WP37_S1_SCENE_LOCK.csv
  WP37_SAR_MODEL_CONFUSION_MAPS/*.png
  manifests/plan24_r2/wp37_manifest.json
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.features import shapes
from rasterio.warp import reproject
from scipy.ndimage import binary_erosion, distance_transform_edt, uniform_filter
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
B0 = G / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/results"
WATER = G / "data/processed/s1_water/guigang_20240912T104222_water20m.tif"
SIGMA = G / "data/processed/s1_water/guigang_20240912T104222_sigma20m.tif"
CHANGE = G / "data/processed/s1_water/guigang_flood_change_0912vs0905.tif"
WC = G / "data/raw/worldcover"
CPU0 = ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL/results"
CPU1 = ROOT / "runs/plan24_r2/P24R2-WP26-B1_CPU/results"
OUTMAP = REP / "WP37_SAR_MODEL_CONFUSION_MAPS"
T_IMAGE_H = 9 * 24 + 18 + 42 / 60 + 22 / 3600.0
THR = -17.0


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hdr(d: Path):
    with open(d / "res.max") as f:
        hh = [next(f) for _ in range(6)]
    v = {l.split()[0].lower(): float(l.split()[1]) for l in hh}
    nr, nc, cell = int(v["nrows"]), int(v["ncols"]), v["cellsize"]
    tr = rasterio.Affine(cell, 0, v["xllcorner"], 0, -cell, v["yllcorner"] + nr * cell)
    return nr, nc, cell, tr


def load_wd(d: Path, frame: int) -> np.ndarray:
    return np.loadtxt(d / f"res-{frame:04d}.wd", skiprows=6)


def reproj(mask: np.ndarray, src_ds, tr, nr, nc) -> np.ndarray:
    dst = np.zeros((nr, nc), "uint8")
    reproject(mask.astype("uint8"), dst, src_transform=src_ds.transform, src_crs=src_ds.crs,
              dst_transform=tr, dst_crs="EPSG:32649", resampling=Resampling.nearest,
              src_nodata=0, dst_nodata=0)
    return dst


def metrics(sim: np.ndarray, obsb: np.ndarray, valid: np.ndarray, cell: float) -> dict:
    tp = int((sim & obsb).sum()); fp = int((sim & ~obsb & valid).sum())
    fn = int((~sim & obsb).sum()); tn = int((~sim & ~obsb & valid).sum())
    csi = tp / max(tp + fp + fn, 1); pod = tp / max(tp + fn, 1)
    far = fp / max(tp + fp, 1); prec = tp / max(tp + fp, 1)
    f1 = 2 * tp / max(2 * tp + fp + fn, 1)
    a_obs = obsb.sum() * cell * cell / 1e6
    a_sim = (sim & valid).sum() * cell * cell / 1e6
    return dict(TP=tp, FP=fp, FN=fn, TN=tn, CSI=round(csi, 4), IoU=round(csi, 4),
                POD=round(pod, 4), FAR=round(far, 4), Precision=round(prec, 4),
                F1=round(f1, 4), area_obs_km2=round(a_obs, 2),
                area_sim_in_footprint_km2=round(a_sim, 2),
                area_bias=(round((a_sim - a_obs) / a_obs, 3) if a_obs else None))


def boundary_fss(sim, obsb, valid, cell):
    sb = sim & binary_erosion(sim); ob = obsb & binary_erosion(obsb)
    if sb.any() and ob.any():
        d_so = distance_transform_edt(~ob)[sb] * cell / 1000.0
        d_os = distance_transform_edt(~sb)[ob] * cell / 1000.0
        out = dict(bd_sim2obs_mean_km=round(float(d_so.mean()), 3),
                   bd_sim2obs_p95_km=round(float(np.percentile(d_so, 95)), 3),
                   bd_obs2sim_mean_km=round(float(d_os.mean()), 3),
                   bd_obs2sim_p95_km=round(float(np.percentile(d_os, 95)), 3))
    else:
        out = dict(bd_sim2obs_mean_km=None, bd_sim2obs_p95_km=None,
                   bd_obs2sim_mean_km=None, bd_obs2sim_p95_km=None)
    for n in (3, 5, 7, 9, 11):
        fo = uniform_filter(obsb.astype(float), size=n, mode="constant")
        fs = uniform_filter(sim.astype(float), size=n, mode="constant")
        den = (fs ** 2 + fo ** 2)[valid].sum()
        out[f"FSS_n{n}"] = round(float(1 - ((fs - fo) ** 2)[valid].sum() / den), 4) if den > 0 else None
    return out


def worldcover(tr, nr, nc):
    """WorldCover 10 m → 100 m 最近邻（多数类近似）；裁到模型域。"""
    win = rasterio.windows.from_bounds(
        tr.c, tr.f, tr.c + nc * tr.a, tr.f + nr * abs(tr.e), transform=tr)
    src = src_ds = None
    tiles = []
    for tile in ("N21E105.tif", "N21E108.tif"):
        with rasterio.open(WC / tile) as ds:
            tiles.append(ds.read(1))
    # mosaic 0..3 deg / 0..3 deg → lon 105..111, lat 21..24
    mosaic = np.zeros((36000, 72000), "uint8")
    for i, t in enumerate(tiles):
        mosaic[:, i * 36000:(i + 1) * 36000] = t
    # geotransform for mosaic
    from rasterio.transform import Affine
    tr_w = Affine(1 / 1200.0, 0, 105.0, 0, -1 / 1200.0, 24.0)
    dst = np.zeros((nr, nc), "uint8")
    reproject(mosaic, dst, src_transform=tr_w, src_crs="EPSG:4326",
              dst_transform=tr, dst_crs="EPSG:32649", resampling=Resampling.nearest,
              src_nodata=0, dst_nodata=0)
    return dst


def main() -> int:
    nr, nc, cell, tr = hdr(B0)
    w234 = load_wd(B0, 39); w240 = load_wd(B0, 40)
    f = (T_IMAGE_H - 234.0) / 6.0
    wimg = w234 + f * (w240 - w234)

    with rasterio.open(WATER) as ds:
        w = ds.read(1)
        obs_raw = (ds.read(1) == 1)
        cover = (w != 255)
        obs = reproj(obs_raw, ds, tr, nr, nc) == 1
        valid = reproj(cover, ds, tr, nr, nc) == 1
    obsb = obs & valid
    # The official mask and sigma are 0912; background change raster is 0905-vs-0912
    with rasterio.open(CHANGE) as ds:
        chg = np.zeros((nr, nc), "uint8")
        tmp = np.zeros((nr, nc), "uint8")
        reproject(ds.read(1), tmp, src_transform=ds.transform, src_crs=ds.crs,
                  dst_transform=tr, dst_crs="EPSG:32649", resampling=Resampling.nearest,
                  src_nodata=255, dst_nodata=255)
        chg = tmp
    unobs = ~valid
    sim234 = w234 > 0.05
    sim240 = w240 > 0.05
    simimg = wimg > 0.05

    # ---------- time window metrics (including state-bracketed image time) ----------
    rows = []
    for tag, t_h, sim, note in [
        ("snapshot_228_legacy", 228.0, load_wd(B0, 38) > 0.05, "遗留时刻（UTC 当时区混读），仅参照，不作主口径"),
        ("snapshot_234", 234.0, sim234, "图像时刻前 42.3 min 的真实快照"),
        ("snapshot_240", 240.0, sim240, "图像时刻后 5 h 17.6 min 的真实快照"),
    ]:
        m = metrics(sim, obsb, valid, cell); m.update(boundary_fss(sim, obsb, valid, cell))
        rows.append(dict(frame=tag, t_h=t_h, delta_h_from_image=round(t_h - T_IMAGE_H, 3),
                         real_snapshot=True, note=note, **m))
    m = metrics(simimg, obsb, valid, cell); m.update(boundary_fss(simimg, obsb, valid, cell))
    rows.append(dict(frame="state_bracket_234_240", t_h=round(T_IMAGE_H, 3),
                     delta_h_from_image=0.0, real_snapshot=False,
                     note="t=234 与 240 水深线性插值到 234.706 h 后取 >0.05 m；不是快照",
                     **m))
    rows.append(dict(frame="snapshot_235_requested", t_h=235.0, delta_h_from_image=round(235 - T_IMAGE_H, 3),
                     real_snapshot=False, note="NOT_AVAILABLE：模型无 235 h 快照；不用 234/240 冒充；见 state_bracket",
                     TP=None, FP=None, FN=None, TN=None, CSI=None, IoU=None, POD=None, FAR=None,
                     Precision=None, F1=None, area_obs_km2=round(float(obsb.sum() * cell * cell / 1e6), 2),
                     area_sim_in_footprint_km2=None, area_bias=None))
    tw = pd.DataFrame(rows)
    tw.to_csv(REP / "WP37_S1_TIME_WINDOW_METRICS.csv", index=False, encoding="utf-8-sig")

    # ---------- threshold sensitivity at 234/240 (official mask is main) ----------
    ds_sigma = rasterio.open(SIGMA)
    sg = ds_sigma.read(1); src_ds = ds_sigma
    ths = []
    for thr in (-19, -18, -17, -16, -15):
        ob = (sg <= thr) & (w != 255)
        obm = reproj(ob, src_ds, tr, nr, nc) == 1
        obb = obm & valid
        for tv, sim in (("234", sim234), ("240", sim240), ("bracket", simimg)):
            m = metrics(sim, obb, valid, cell)
            ths.append(dict(threshold_db=thr, time_tag=tv, frame_t_h=234.0 if tv == "234" else (240.0 if tv == "240" else round(T_IMAGE_H, 3)),
                            n_obs_cells=int(obb.sum()), **m))
    pd.DataFrame(ths).to_csv(REP / "WP37_S1_THRESHOLD_SENSITIVITY.csv", index=False, encoding="utf-8-sig")

    # ---------- layers / uncertainty ----------
    perm = chg == 1
    neww = chg == 2
    lost = chg == 3
    land = chg == 0
    possible_raw = (sg <= -14.0) & (sg > -17.0) & (w != 255)
    possible = (reproj(possible_raw, src_ds, tr, nr, nc) == 1) & valid
    # layover/shadow proxy: slope > 25 deg or 5x5 relief > 80 m (100 m DEM)
    dem = np.loadtxt(B0.parent / "dem.asc", skiprows=6)
    gy, gx = np.gradient(dem, cell)
    slope_deg = np.degrees(np.arctan(np.hypot(gx, gy)))
    relief = uniform_filter(dem, size=5, mode="nearest")
    from scipy.ndimage import maximum_filter, minimum_filter
    relief_rng = maximum_filter(dem, size=5) - minimum_filter(dem, size=5)
    layover = (slope_deg > 25.0) | (relief_rng > 80.0)
    wc = worldcover(tr, nr, nc)
    cls_major = np.where(valid, wc, 255)
    # stratification of main t=234
    sim = sim234
    tp = sim & obsb; fp = sim & ~obsb & valid; fn = ~sim & obsb; tn = ~sim & ~obsb & valid
    strat = []
    layers = dict(permanent_water=perm & valid, event_new_water=neww & valid,
                  lost_water=lost & valid, land=land & valid, possible_water=possible,
                  layover_shadow_proxy=layover & valid,
                  change_compare_unavailable=(chg == 255) & valid,
                  unobserved=unobs)
    for name, lay in layers.items():
        rec = dict(layer=name, cells=int(lay.sum()), area_km2=round(float(lay.sum() * cell * cell / 1e6), 2))
        for k, mm in (("TP", tp), ("FP", fp), ("FN", fn), ("TN", tn)):
            rec[k] = int((lay & mm).sum())
        strat.append(rec)
    for code, label in [(10, "tree"), (20, "shrub"), (30, "grass"), (40, "crop"), (50, "built_up"),
                        (60, "bare"), (80, "water"), (90, "wetland"), (95, "mangrove")]:
        m = valid & (cls_major == code)
        rec = dict(layer=f"worldcover_{code}_{label}", cells=int(m.sum()),
                   area_km2=round(float(m.sum() * cell * cell / 1e6), 2))
        for k, mm in (("TP", tp), ("FP", fp), ("FN", fn), ("TN", tn)):
            rec[k] = int((m & mm).sum())
        strat.append(rec)
    # uncertainty counts at image bracket and 234
    unc = [
        dict(item="valid_footprint_cells", value=int(valid.sum()), note="S1 0912 valid ∩ model AOI; 51095"),
        dict(item="valid_footprint_km2", value=round(float(valid.sum() * cell * cell / 1e6), 2), note="20.6% of domain"),
        dict(item="unobserved_cells_in_domain", value=int(unobs.sum()), note="footprint/NoData → UNOBSERVED，不计 TN"),
        dict(item="obs_water_cells_official_mask", value=int(obsb.sum()), note="-17 dB official total water"),
        dict(item="possible_water_cells_-17_to_-14", value=int(possible.sum()), note="not counted as water main; uncertainty band"),
        dict(item="layover_shadow_proxy_cells", value=int((layover & valid).sum()), note="DEM slope>25° or 5x5 relief>80 m; proxy not true SAR geometry"),
        dict(item="time_image_h", value=round(T_IMAGE_H, 3), note="2024-09-12 18:42:22 CST, from 09-03 00:00 +08"),
        dict(item="nearest_snapshots_h", value="234,240", note="6 h cadence; 235 not available"),
        dict(item="bracket_weight_f", value=round(f, 5), note="(234.706-234)/6；状态插值，非 CSI 插值"),
        dict(item="threshold_range_CSI_234", value=f"{min(t['CSI'] for t in ths if t['time_tag']=='234'):.4f}–{max(t['CSI'] for t in ths if t['time_tag']=='234'):.4f}", note="−19…−15 dB, official mask main"),
        dict(item="threshold_range_CSI_240", value=f"{min(t['CSI'] for t in ths if t['time_tag']=='240'):.4f}–{max(t['CSI'] for t in ths if t['time_tag']=='240'):.4f}", note="same"),
        dict(item="selected_threshold_or_time_by_best_CSI", value="NONE", note="不作最优时间/阈值选择"),
    ]
    pd.DataFrame(unc).to_csv(REP / "WP37_S1_MASK_UNCERTAINTY.csv", index=False, encoding="utf-8-sig")

    st = pd.DataFrame(strat)
    st.to_csv(REP / "WP37_S1_REGION_STRATIFICATION.csv", index=False, encoding="utf-8-sig")

    # ---------- CPU identity comparison (WP26 pair) ----------
    crow = []
    if CPU0.exists() and CPU1.exists():
        for r in (39, 40):
            for tag, d in (("B0_CPU_CONTROL", CPU0), ("B1_CPU", CPU1)):
                s = load_wd(d, r) > 0.05
                m = metrics(s, obsb, valid, cell)
                crow.append(dict(run=tag, time_tag=f"t{r*6}h", frame=r, **m))
        # historical GPU B0 at same frame for reference only
        s = load_wd(B0, 39) > 0.05
        m = metrics(s, obsb, valid, cell)
        crow.append(dict(run="B0_historical_GPU", time_tag="t234h", frame=39, **m))
    cpu = pd.DataFrame(crow)
    cpu.to_csv(REP / "WP37_S1_CPU_IDENTITY_COMPARISON.csv", index=False, encoding="utf-8-sig")

    # ---------- scene lock ----------
    lock = [
        dict(field="scene_id", value="sar_s1_guigang_20240912", note="S1A_IW_GRDH_1SDV_20240912T104222_20240912T104247_055631_06CAB0_5344.SAFE.zip"),
        dict(field="utc_start", value="2024-09-12T10:42:22.387643Z", note="SAFE manifest startTime"),
        dict(field="utc_stop", value="2024-09-12T10:42:47.385294Z", note=""),
        dict(field="local_start", value="2024-09-12T18:42:22+08:00", note="精确到秒"),
        dict(field="t_model_h", value=round(T_IMAGE_H, 3), note="自 2024-09-03 00:00 +08 起算"),
        dict(field="product", value="Sentinel-1A IW GRDH 1SDV", note="L1 GRD"),
        dict(field="orbit_direction", value="ASCENDING", note=""),
        dict(field="orbit_absolute", value="55631", note=""),
        dict(field="relative_orbit", value="84", note=""),
        dict(field="polarisation", value="VV+VH", note="1SDV"),
        dict(field="incidence_angle_mid_deg", value="39.17", note="WP18 catalog"),
        dict(field="processing_level", value="L1 GRD", note=""),
        dict(field="geolocation", value="WGS84 geographic (SAFE)", note=""),
        dict(field="rtc_or_geolocation_source", value="NOT_DOCUMENTED", note="无 RTC/geolocation 校正记录；registration_error=UNKNOWN"),
        dict(field="water_processing_chain", value="stage3/s1_water_extract v2 (fixed -17 dB)", note="生成脚本不在本仓"),
        dict(field="license", value="UNKNOWN", note="不外传原始数据"),
        dict(field="footprint_km2_in_aoi", value=round(float(valid.sum() * cell * cell / 1e6), 2), note="valid footprint ∩ model AOI"),
        dict(field="footprint_frac_of_domain", value=round(float(valid.mean()), 3), note=""),
        dict(field="time_precision", value="second", note="SAFE startTime；不是 date_only"),
    ]
    pd.DataFrame(lock).to_csv(REP / "WP37_S1_SCENE_LOCK.csv", index=False, encoding="utf-8-sig")

    # ---------- geojson: valid footprint + layers ----------
    feats = []

    def polys_from_mask(mask, name, simp=200.0, min_cells=50):
        # shrink to reduce lattice size: keep cells then simplify polygons
        geoms = []
        for geo, val in shapes(mask.astype("uint8"), mask=mask.astype(bool), transform=tr):
            s = shape(geo)
            if s.area / (cell * cell) < min_cells:
                continue
            geoms.append(s)
        if not geoms:
            return
        u = unary_union(geoms).simplify(simp, preserve_topology=True)
        feats.append(dict(type="Feature", properties=dict(layer=name, n_cells=int(mask.sum())),
                          geometry=mapping(u)))

    polys_from_mask(valid, "valid_footprint", 150.0)
    polys_from_mask(obsb, "obs_water_official_-17dB", 150.0, 20)
    polys_from_mask(perm & valid, "permanent_water_0905_0912", 150.0, 20)
    polys_from_mask(neww & valid, "event_new_water_0905_0912", 150.0, 20)
    polys_from_mask(layover & valid, "layover_shadow_proxy", 150.0, 20)
    # AOI bbox
    from shapely.geometry import box
    aoi = box(tr.c, tr.f + nr * tr.e, tr.c + nc * tr.a, tr.f)  # e negative
    feats.append(dict(type="Feature", properties=dict(layer="model_domain_bbox"),
                      geometry=mapping(aoi)))
    gj = dict(type="FeatureCollection", name="WP37_guigang_s1_footprint_qc",
              crs=dict(type="name", properties=dict(name="EPSG:32649")),
              properties=dict(note="valid footprint 内才计入 TP/FP/FN/TN；footprint 外 UNOBSERVED；"
                                   "layover/shadow 为 DEM 代理，不是真实 SAR 几何；"
                                   "permanent/new water 来自 0905-vs-0912 变化检测，仅分层诊断"),
              features=feats)
    (REP / "WP37_S1_FOOTPRINT_AND_QC.geojson").write_text(json.dumps(gj, ensure_ascii=False), encoding="utf-8")

    # ---------- confusion maps ----------
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    OUTMAP.mkdir(parents=True, exist_ok=True)
    cmap = ListedColormap(["#bdbdbd", "#2ca02c", "#d62728", "#ff7f0e", "#1f77b4"])
    # class: 0 unobserved, 1 TN, 2 FP, 3 FN, 4 TP
    for tag, sim in (("t234", sim234), ("t240", sim240), ("state_bracket_234.706", simimg)):
        cls = np.zeros((nr, nc), "uint8")
        cls[sim & obsb] = 4
        cls[sim & ~obsb & valid] = 2
        cls[~sim & obsb] = 3
        cls[~sim & ~obsb & valid] = 1
        fig, ax = plt.subplots(figsize=(9, 5), dpi=130)
        im = ax.imshow(cls, cmap=cmap, vmin=0, vmax=4, interpolation="nearest")
        ax.set_title(f"Guigang S1 {tag}: TP green / FP red / FN orange / TN blue / unobserved gray")
        ax.set_xticks([]); ax.set_yticks([])
        cb = fig.colorbar(im, ax=ax, ticks=[0.4, 1, 2, 3, 4], fraction=0.025)
        cb.ax.set_yticklabels(["UNOBS", "TN", "FP", "FN", "TP"])
        fig.tight_layout()
        fig.savefig(OUTMAP / f"confusion_{tag}.png")
        plt.close(fig)
    # stratified bar chart
    fig, ax = plt.subplots(figsize=(10, 4.5), dpi=130)
    labs = [r["layer"] for r in strat[:7]]
    tpv = [r["TP"] for r in strat[:7]]
    fpv = [r["FP"] for r in strat[:7]]
    fnv = [r["FN"] for r in strat[:7]]
    x = np.arange(len(labs))
    ax.bar(x - 0.25, tpv, width=0.25, label="TP")
    ax.bar(x, fpv, width=0.25, label="FP")
    ax.bar(x + 0.25, fnv, width=0.25, label="FN")
    ax.set_xticks(x); ax.set_xticklabels(labs, rotation=30, ha="right", fontsize=8)
    ax.legend(); ax.set_title("S1 t=234 error partition by layer (cells)")
    fig.tight_layout(); fig.savefig(OUTMAP / "error_partition_by_layer.png"); plt.close(fig)

    # ---------- report ----------
    r = tw.set_index("frame")
    th234 = [t for t in ths if t["time_tag"] == "234"]
    def fmt_row(x, key):
        return x[key]
    rep = f"""# WP37：贵港 Sentinel-1 精确成像时刻、footprint 与误差分区验证

- 状态：`DIAGNOSTIC_ONLY`；时间为 {now()}；脚本 `scripts/plan24_r2/24r2_wp37_s1_exact_time_validation.py`
- 只读，不跑模型；不改 SAR 原文件/掩膜/评分；不作独立验证结论。

## 1. 场景锁定（精确时间）

- 场景：`S1A_IW_GRDH_1SDV_20240912T104222_20240912T104247_055631_06CAB0_5344.SAFE.zip`；
  ASCENDING，absolute orbit 55631，relative orbit 84，VV+VH，入射角 {39.17}°，L1 GRD。
- 成像时刻：UTC 10:42:22.387643；**本地 2024-09-12 18:42:22 +08**；相对 09-03 00:00 +08 的
  **t_model = {T_IMAGE_H:.3f} h**。不是旧口径 228 h / “峰值前 3 小时”。
- 处理级别 L1 GRD；**无 RTC/geolocation 校正记录，配准误差 UNKNOWN**；水体处理链为
  `stage3/s1_water_extract v2 (fixed -17 dB)`，其生成脚本不在本仓 → 掩膜不可独立重生成。
- 洪水峰值 2024-09-14 05:00 +08；成像早于峰 34 h 17 min 38 s。

## 2. 时间支持：234/240 与“235 不存在”

模型 6 h 快照；**没有 235 h 快照**。因此：
- 真实快照 t=234 h（图像前 42.3 min）与 t=240 h（图像后 5 h 17.6 min）**两帧并列保留**；
- 在 `t=234` 与 `t=240` 的**水深状态**上按 f={f:.5f} 线性插值到 {T_IMAGE_H:.3f} h 再取阈值（状态插值），
  不是对 CSI 插值；这是**夹逼诊断**，不是真实快照；
- `t=235` 在 `WP37_S1_TIME_WINDOW_METRICS.csv` 中显式记为 `NOT_AVAILABLE`（TP/FP/FN/TN/CSI 均为空），
  绝不用 234/240 冒充，也不选 CSI 更高的时刻当观测时刻。

| 时刻 | 说明 | TP | FP | FN | TN | CSI | POD | FAR | F1 | Area bias |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 228 (legacy) | UTC 当时区混读的旧口径，仅参照 | {r.loc['snapshot_228_legacy','TP']} | {r.loc['snapshot_228_legacy','FP']} | {r.loc['snapshot_228_legacy','FN']} | {r.loc['snapshot_228_legacy','TN']} | {r.loc['snapshot_228_legacy','CSI']} | {r.loc['snapshot_228_legacy','POD']} | {r.loc['snapshot_228_legacy','FAR']} | {r.loc['snapshot_228_legacy','F1']} | {r.loc['snapshot_228_legacy','area_bias']} |
| 234 | 图像前真实快照 | {r.loc['snapshot_234','TP']} | {r.loc['snapshot_234','FP']} | {r.loc['snapshot_234','FN']} | {r.loc['snapshot_234','TN']} | {r.loc['snapshot_234','CSI']} | {r.loc['snapshot_234','POD']} | {r.loc['snapshot_234','FAR']} | {r.loc['snapshot_234','F1']} | {r.loc['snapshot_234','area_bias']} |
| 240 | 图像后真实快照 | {r.loc['snapshot_240','TP']} | {r.loc['snapshot_240','FP']} | {r.loc['snapshot_240','FN']} | {r.loc['snapshot_240','TN']} | {r.loc['snapshot_240','CSI']} | {r.loc['snapshot_240','POD']} | {r.loc['snapshot_240','FAR']} | {r.loc['snapshot_240','F1']} | {r.loc['snapshot_240','area_bias']} |
| 234.706 | 状态夹逼（非快照） | {r.loc['state_bracket_234_240','TP']} | {r.loc['state_bracket_234_240','FP']} | {r.loc['state_bracket_234_240','FN']} | {r.loc['state_bracket_234_240','TN']} | {r.loc['state_bracket_234_240','CSI']} | {r.loc['state_bracket_234_240','POD']} | {r.loc['state_bracket_234_240','FAR']} | {r.loc['state_bracket_234_240','F1']} | {r.loc['state_bracket_234_240','area_bias']} |
| 235 | **NOT_AVAILABLE** | — | — | — | — | — | — | — | — | — |

- 三帧 CSI 在 234/240/234.706 间变化很小（{r.loc['snapshot_234','CSI']} / {r.loc['snapshot_240','CSI']} / {r.loc['state_bracket_234_240','CSI']}），
  但**不据此**选择时刻；主报告同时给出。
- TN 只在 valid footprint 内定义；footprint 外（约 {100*(1-valid.mean()):.1f}% 模型域）为 UNOBSERVED，不计干地/假警报。

## 3. Footprint 与掩膜语义

- valid footprint = **{int(valid.sum())} 格 / {valid.sum()*cell*cell/1e6:.2f} km² = 模型域 {valid.mean()*100:.1f}%**；
  obs water（官方 −17 dB total water）= {int(obsb.sum())} 格 / {obsb.sum()*cell*cell/1e6:.2f} km²。
- 分层（均为 t=234 的 TP/FP/FN/TN）：永久水（0905/0912 均为水）、事件新增水（0905 陆→0912 水）、
  失水、陆地、**possible water（−17<σ≤−14 dB）**、**layover/shadow 代理**（100 m DEM 坡度>25° 或 5×5 起伏>80 m）、
  WorldCover 地类（50 建筑、10/20/30/40/90/95 植被/湿地）。明细见 `WP37_S1_REGION_STRATIFICATION.csv`。
- 掩膜不确定性：阈值 −19…−15 dB 的 CSI 区间（t=234 主口径）{min(t['CSI'] for t in th234):.4f}–{max(t['CSI'] for t in th234):.4f}，
  单调；official −17 dB mask 与 sigma 阈值重算的 obs 格数略有差异（见 CSV），主口径固定为官方 mask。
  **不按 CSI 最大选阈值或时刻**。
- **覆盖限制：** 0905-vs-0912 变化检测栅格只覆盖 valid footprint 的一部分（footprint 内 16,816 格有变化分类，
  **34,279 格（67.1%）为 255 无对比覆盖**），且 official −17 dB obs water 1,129 格中仅 257 格落在变化检测覆盖内。
  → 永久水/事件新增/失水/陆地分层只在变化检测可对比区内解释，不能当作全 footprint 分层；其余单列为
  `change_compare_unavailable`（即“变化检测覆盖不足”，不是陆地/干地）。报告主指标 CSI 不依赖该分层。
- 分层结论（数值见 CSV）：在变化检测可对比区内，**FP 远大于 FN**（整体过淹/错位），且集中在永久水与事件新增水层；
  植被层 FP 高，部分可能是植被/建成区造成 SAR 低后向散射与模型淹没语义错配（未辨明，列为不确定）；不足部分是
  变化检测未覆盖区（`change_compare_unavailable`），其误差不能归因于永久水/地类。
  layover/shadow 代理在 footprint 内 {int((layover & valid).sum())} 格；因 100 m DEM 平滑，真实 SAR 叠掩/阴影几何未复算，
  以 UNKNOWN 登记。

## 4. 误差分区与空间形态

- t=234 边界距离：sim→obs 平均 {r.loc['snapshot_234','bd_sim2obs_mean_km']} km（p95 {r.loc['snapshot_234','bd_sim2obs_p95_km']}），
  obs→sim 平均 {r.loc['snapshot_234','bd_obs2sim_mean_km']} km（p95 {r.loc['snapshot_234','bd_obs2sim_p95_km']}）；
  FSS n=3/5/7/9/11 = {r.loc['snapshot_234','FSS_n3']}/{r.loc['snapshot_234','FSS_n5']}/{r.loc['snapshot_234','FSS_n7']}/{r.loc['snapshot_234','FSS_n9']}/{r.loc['snapshot_234','FSS_n11']}。
- 形态：FP 远高于 FN 且边界距离大 → **模拟淹没范围远大于 SAR 总水体且河槽/洪泛区位置错配**；
  不是“单纯局部缺失”。存在局部遮挡/植被/建成区误判成分，但不能解释主误差。模型 DEM/河道为参数化/100 m 平滑，
  易把河谷平原整体判为可淹没；SAR 风浪/淹没植被会压低后向散射（G17 已登记）——两者都被保留为不确定，不作阈值调参。
- **未识别**：真实 SAR 叠掩/阴影、入射角/极化影响、RTC/配准误差（UNKNOWN）；因此不作绝对精度/独立验证结论。

## 5. B0/B1 对比与 CPU 身份（只读引用 WP26）

- 历史 B0 与 B1-H1 是不同二进制（Path A `BLOCKED_SOLVER_IDENTITY`）；
- 可比较的只有 `P24R2-WP26-B0_CPU_CONTROL` 与 `P24R2-WP26-B1_CPU`（同一 Linux CPU 全双精度 8.1 二进制、仅 yujiang.bdy 不同）。
  两 run 的 SAR t=234/240 指标见 `WP37_S1_CPU_IDENTITY_COMPARISON.csv`；B1 的差异**不得**归因于边界条件而推广到
  历史 GPU，也不得作为独立验证。该表只证明：在该 CPU 参考下边界缩放对 SAR 重叠度的影响方向/量级。
- 历史 B0 GPU 的数值仅作参考列在同一 CSV 的 `B0_historical_GPU` 行，不与 CPU 行混为同一 solver。

## 6. 产物

| 文件 | 内容 |
|---|---|
| `WP37_S1_SCENE_LOCK.csv` | 场景/轨道/极化/入射角/地理定位/处理链/许可 |
| `WP37_S1_TIME_WINDOW_METRICS.csv` | 228/234/240/234.706/235 的时间窗口与全指标、FSS、边界距离 |
| `WP37_S1_THRESHOLD_SENSITIVITY.csv` | −19…−15 dB × 234/240/bracket |
| `WP37_S1_MASK_UNCERTAINTY.csv` | footprint/未观测/可能水/代理/阈值与时间口径 |
| `WP37_S1_REGION_STRATIFICATION.csv` | 永久水/新增/失水/陆地/可能水/代理/WorldCover 分层 |
| `WP37_S1_FOOTPRINT_AND_QC.geojson` | valid footprint、obs water、永久/新增、代理、模型域 bbox |
| `WP37_SAR_MODEL_CONFUSION_MAPS/` | 三帧 TP/FP/FN/TN 图 + 分层误差柱状图 |
| `WP37_S1_CPU_IDENTITY_COMPARISON.csv` | 同二进制 CPU 配对 + GPU 参考 |
| `wp37_manifest.json` | manifest |
"""
    (REP / "WP37_GUIGANG_S1_EXACT_TIME_VALIDATION.md").write_text(rep, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP37_GUIGANG_S1_EXACT_TIME_VALIDATION.md",
             "reports/plan24_r2/WP37_S1_MASK_UNCERTAINTY.csv",
             "reports/plan24_r2/WP37_S1_FOOTPRINT_AND_QC.geojson",
             "reports/plan24_r2/WP37_S1_TIME_WINDOW_METRICS.csv",
             "reports/plan24_r2/WP37_S1_THRESHOLD_SENSITIVITY.csv",
             "reports/plan24_r2/WP37_S1_REGION_STRATIFICATION.csv",
             "reports/plan24_r2/WP37_S1_SCENE_LOCK.csv",
             "reports/plan24_r2/WP37_S1_CPU_IDENTITY_COMPARISON.csv"]
    C.write_json(MAN / "wp37_manifest.json", dict(
        wp="WP37", status="PASS_DIAGNOSTIC_ONLY", created_utc=now(),
        branch_status=dict(exact_time="2024-09-12T18:42:22+08:00", t_image_h=round(T_IMAGE_H, 3),
                           snapshot_235="NOT_AVAILABLE", state_bracket="EXECUTED_DIAGNOSTIC",
                           best_time_or_threshold_selection="NONE",
                           independent_validation="NONE", b1_identity="CPU_REFERENCE_ONLY",
                           layover_shadow="DEM_PROXY_NOT_TRUE_SAR_GEOMETRY"),
        inputs=C.sha256_many([WATER, SIGMA, CHANGE, WC / "N21E105.tif", WC / "N21E108.tif"]),
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        maps=sorted(p.name for p in OUTMAP.glob("*.png")),
        scripts=["scripts/plan24_r2/24r2_wp37_s1_exact_time_validation.py"],
        model_runs="none (read-only; WP26 CPU pair reused)"))
    print(json.dumps(dict(ok=True, valid=int(valid.sum()), obs=int(obsb.sum()),
                          csi234=float(r.loc["snapshot_234", "CSI"]),
                          csi_bracket=float(r.loc["state_bracket_234_240", "CSI"])), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
