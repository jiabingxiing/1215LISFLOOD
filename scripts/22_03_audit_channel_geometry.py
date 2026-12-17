#!/usr/bin/env python3
"""PLAN22 P22-02：河网、走廊与河床剖面静态审计（E02）。

只读读取几何、采样断面、计算统计；不修改生产河槽、不运行 GPU 模型。

产物:
  reports/plan22/P22_02_channel_centerline_offset.csv
  reports/plan22/P22_02_channel_long_profile.csv
  reports/plan22/P22_02_cross_sections.gpkg
  reports/plan22/P22_02_geometry_anomalies.gpkg
  reports/plan22/P22_02_geometry_audit.md
  reports/plan22/figures/P22_02_long_profile.png
  reports/plan22/figures/P22_02_cross_sections.png
  reports/plan22/figures/P22_02_burn_mask_overlay.png
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import yaml
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.channel import load_grwl_points, read_grwl_mask_on_grid  # noqa: E402
from lfp.geometry_audit import (centerline_offsets, connectivity,  # noqa: E402
                                cross_section, load_d8, sample_profile,
                                trace_main_chainage)

MERIT_DIR = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"
RES = 12.5


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/plan22")
    args = ap.parse_args()
    out = ROOT / args.out
    figdir = out / "figures"
    figdir.mkdir(parents=True, exist_ok=True)

    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        dem = ds.read(1).astype(np.float64)
        tr = ds.transform
        crs = ds.crs
    with rasterio.open(ROOT / "data/processed/channel/dem_channel_12.5.tif") as ds:
        bed = ds.read(1).astype(np.float64)
    with rasterio.open(ROOT / "data/processed/channel/centerline_12.5.tif") as ds:
        cl = ds.read(1).astype(bool)
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        cor = ds.read(1).astype(bool)
    with rasterio.open(ROOT / "data/processed/channel/channel_mask_12.5.tif") as ds:
        chm = ds.read(1).astype(bool)
    with rasterio.open(ROOT / "data/processed/channel/width_12.5.tif") as ds:
        width = ds.read(1)
    with rasterio.open(ROOT / "data/processed/channel/depth_12.5.tif") as ds:
        depth = ds.read(1)
    with rasterio.open(ROOT / "data/processed/channel/upa_12.5.tif") as ds:
        upa = ds.read(1)
    shape = dem.shape
    grwl = read_grwl_mask_on_grid(shape, tr) == 255
    stats = json.loads((ROOT / "data/processed/channel/channel_stats_12.5.json").read_text())
    sites = yaml.safe_load(open(ROOT / "config/sites.yaml", encoding="utf-8"))["stations"]

    # ---------- A. 中心线/掩膜关系 ----------
    offs = centerline_offsets(cl, cor, tr, grwl)
    conn_cor = connectivity(cor)
    conn_chm = connectivity(chm)
    conn_grwl = connectivity(grwl)
    cor_only = cor & ~chm
    burn = np.where(cor, dem - bed, 0.0)
    rows_off = []
    for name, val in offs.items():
        if isinstance(val, dict):
            for k, v in val.items():
                rows_off.append(dict(metric=f"{name}.{k}", value=v))
        else:
            rows_off.append(dict(metric=name, value=val))
    rows_off += [
        dict(metric="corridor.n_components", value=conn_cor["n_components"]),
        dict(metric="corridor.largest_component_cells", value=conn_cor["largest"]),
        dict(metric="corridor.n_le_10_cells_components", value=conn_cor["n_le_10"]),
        dict(metric="channel_mask.n_components", value=conn_chm["n_components"]),
        dict(metric="channel_mask.largest_component_cells", value=conn_chm["largest"]),
        dict(metric="grwl_river.n_components", value=conn_grwl["n_components"]),
        dict(metric="grwl_river.cells", value=int(grwl.sum())),
        dict(metric="corridor_and_grwl_cells", value=int((cor & grwl).sum())),
        dict(metric="corridor_not_grwl_cells", value=int((cor & ~grwl).sum())),
        dict(metric="corridor_only_not_grwl_cells", value=int((cor_only & ~grwl).sum())),
        dict(metric="corridor_only_cells", value=int(cor_only.sum())),
        dict(metric="corridor_only_burn_Mm3",
             value=round(float(np.where(cor_only, burn, 0).sum() * RES * RES / 1e6), 2)),
        dict(metric="corridor_only_not_grwl_burn_Mm3",
             value=round(float(np.where(cor_only & ~grwl, burn, 0).sum() * RES * RES / 1e6), 2)),
        dict(metric="total_burn_Mm3",
             value=round(float(np.where(cor, burn, 0).sum() * RES * RES / 1e6), 2)),
    ]
    pd.DataFrame(rows_off).to_csv(out / "P22_02_channel_centerline_offset.csv", index=False)

    # ---------- B. 纵剖面 ----------
    dirn, ntr = load_d8(MERIT_DIR)
    chain = trace_main_chainage(stats["station"]["80703400"]["native_start"],
                                dirn, ntr, tr, shape)
    prof = sample_profile(chain, {}, step_m=250.0)
    p_rows = []
    for i, (km, r, c) in enumerate(zip(prof["chainage_km"], prof["trace_row"],
                                       prof["trace_col"])):
        p_rows.append(dict(
            chainage_km=round(float(km), 3), row=int(r), col=int(c),
            x=round(float(prof["x"][i]), 1), y=round(float(prof["y"][i]), 1),
            dem_m=round(float(dem[r, c]), 2), bed_m=round(float(bed[r, c]), 2),
            burn_m=round(float(dem[r, c] - bed[r, c]), 2),
            D_m=round(float(depth[r, c]), 2), W_m=round(float(width[r, c]), 1),
            upa_km2=round(float(upa[r, c]), 1),
            corridor=bool(cor[r, c]), grwl_river=bool(grwl[r, c]),
            channel_mask=bool(chm[r, c])))
    prof_df = pd.DataFrame(p_rows)
    prof_df["slope_bed"] = np.gradient(prof_df["bed_m"], prof_df["chainage_km"] * 1000.0)
    prof_df["slope_dem"] = np.gradient(prof_df["dem_m"], prof_df["chainage_km"] * 1000.0)
    prof_df.to_csv(out / "P22_02_channel_long_profile.csv", index=False)

    # 异常：反坡（1 km 滑动块中位上升 > 0.5 m）、台阶（相邻采样跳变 > 2 m）、异常深槽
    km = prof_df["chainage_km"].to_numpy()
    z = prof_df["bed_m"].to_numpy()
    dz = np.diff(z)
    slope_sign = np.sign(np.diff(z))
    anomalies = []
    for i in np.where(dz > 0.5)[0]:
        anomalies.append(dict(type="bed_rise", chainage_km=round(float(km[i]), 2),
                              value_m=round(float(dz[i]), 2), row=int(prof_df["row"].iloc[i]),
                              col=int(prof_df["col"].iloc[i]),
                              note="相邻 250 m 采样床面上升 >0.5 m"))
    for i in np.where(np.abs(dz) > 2.0)[0]:
        anomalies.append(dict(type="bed_step", chainage_km=round(float(km[i]), 2),
                              value_m=round(float(dz[i]), 2), row=int(prof_df["row"].iloc[i]),
                              col=int(prof_df["col"].iloc[i]),
                              note="相邻 250 m 采样床面跳变 >2 m"))
    deep = np.where(prof_df["burn_m"].to_numpy() > 10.0)[0]
    for i in deep:
        anomalies.append(dict(type="deep_burn", chainage_km=round(float(km[i]), 2),
                              value_m=round(float(prof_df["burn_m"].iloc[i]), 2),
                              row=int(prof_df["row"].iloc[i]),
                              col=int(prof_df["col"].iloc[i]),
                              note="烧槽下切 >10 m（接近上限）"))

    # ---------- C. 横断面 ----------
    stations_cs = {"80703500": (3249, 5821), "80704000": (2984, 2514),
                   "80704100": (2830, 1457), "80703400": (3142, 6473)}
    cs_rows = []
    import geopandas as gpd
    from shapely.geometry import LineString, Point
    geoms = []
    for sid, (r, c) in stations_cs.items():
        cs = cross_section(chain, r, c, tr,
                           dict(dem=dem, bed=bed, corridor=cor.astype(float),
                                grwl=grwl.astype(float), width=width, depth=depth),
                           half_width_m=400.0)
        if cs is None:
            continue
        for i in range(len(cs["offset_m"])):
            cs_rows.append(dict(station_id=sid, name=sites[sid]["name"],
                                offset_m=round(float(cs["offset_m"][i]), 1),
                                x=round(float(cs["x"][i]), 1), y=round(float(cs["y"][i]), 1),
                                dem_m=round(float(cs["dem"][i]), 2),
                                bed_m=round(float(cs["bed"][i]), 2),
                                corridor=bool(cs["corridor"][i] > 0.5),
                                grwl=bool(cs["grwl"][i] > 0.5),
                                width_m=round(float(cs["width"][i]), 1),
                                D_m=round(float(cs["depth"][i]), 2)))
        geoms.append(dict(station_id=sid, name=sites[sid]["name"],
                          geometry=LineString(np.c_[cs["x"], cs["y"]])))
    pd.DataFrame(cs_rows).to_csv(out / "P22_02_cross_sections.csv", index=False)
    gpd.GeoDataFrame(geoms, crs="EPSG:32648").to_file(
        out / "P22_02_cross_sections.gpkg", driver="GPKG")

    # 异常点 GeoPackage
    ag = []
    for a in anomalies:
        x = tr.c + (a["col"] + 0.5) * RES
        y = tr.f - (a["row"] + 0.5) * RES
        ag.append(dict(**a, geometry=Point(x, y)))
    # 走廊独有连通块（>100 像元）
    lab_cor = conn_cor["labels"]
    sizes = np.bincount(lab_cor.ravel())
    for k in range(1, lab_cor.max() + 1):
        if sizes[k] < 100:
            continue
        rr, cc = np.where(lab_cor == k)
        if (cor_only[rr, cc].sum() / sizes[k]) > 0.5:
            ag.append(dict(type="corridor_only_component", chainage_km=np.nan,
                           value_m=int(sizes[k]), row=int(rr[0]), col=int(cc[0]),
                           note=f"走廊独有（非 channel_mask）连通块 {sizes[k]} 格",
                           geometry=Point(tr.c + (cc[0] + 0.5) * RES,
                                          tr.f - (rr[0] + 0.5) * RES)))
    gpd.GeoDataFrame(ag, crs="EPSG:32648").to_file(
        out / "P22_02_geometry_anomalies.gpkg", driver="GPKG")

    # ---------- D. 基准与地表类型 ----------
    with rasterio.open(ROOT / "data/processed/terrain/diff_main_minus_glo30.tif") as ds:
        diff = ds.read(1).astype(np.float64)
        dnod = ds.nodata
    with rasterio.open(ROOT / "data/processed/terrain/worldcover_12.5.tif") as ds:
        wc = ds.read(1)
    valid = (diff != dnod) & (dem != -9999)
    strata = []
    for code in sorted(set(np.unique(wc[valid]).tolist())):
        m = valid & (wc == code)
        if m.sum() == 0:
            continue
        d = diff[m]
        strata.append(dict(worldcover=code, cells=int(m.sum()),
                           mean=round(float(np.mean(d)), 2),
                           median=round(float(np.median(d)), 2),
                           std=round(float(np.std(d)), 2),
                           p05=round(float(np.percentile(d, 5)), 2),
                           p95=round(float(np.percentile(d, 95)), 2)))
    pd.DataFrame(strata).to_csv(out / "P22_02_dem_strata.csv", index=False)

    # ---------- 图 ----------
    fig, ax = plt.subplots(figsize=(14, 5))
    ax.plot(prof_df["chainage_km"], prof_df["dem_m"], label="DEM (smoothed)", lw=1)
    ax.plot(prof_df["chainage_km"], prof_df["bed_m"], label="burned bed", lw=1)
    ax.plot(prof_df["chainage_km"], prof_df["bed_m"] - prof_df["D_m"],
            label="bed - D", lw=0.8, alpha=0.7)
    for sid, st in stats["station"].items():
        km_st = float(np.min(np.abs(chain["chainage_km"] - 0)))
    ax.set_xlabel("chainage km (from 在妙)")
    ax.set_ylabel("elevation m")
    ax.legend(); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(figdir / "P22_02_long_profile.png", dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(2, 2, figsize=(13, 8))
    for ax, (sid, _) in zip(axes.ravel(), stations_cs.items()):
        g = pd.DataFrame(cs_rows)
        g = g[g.station_id == sid]
        ax.plot(g["offset_m"], g["dem_m"], "k-", label="DEM")
        ax.plot(g["offset_m"], g["bed_m"], "b-", label="bed")
        ax.fill_between(g["offset_m"], g["bed_m"], g["dem_m"],
                        where=g["corridor"], alpha=0.2, color="orange", label="corridor")
        ax.set_title(f"{sites[sid]['name']} ({sid})")
        ax.set_xlabel("offset m (normal to flow)")
        ax.set_ylabel("m"); ax.legend(fontsize=8); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(figdir / "P22_02_cross_sections.png", dpi=130)
    plt.close(fig)

    # overlay（大范围缩略）
    step = 8
    fig, ax = plt.subplots(figsize=(10, 8))
    ax.imshow(np.where(cor[::step, ::step], 1, np.where(grwl[::step, ::step], 0.5, 0)),
              cmap="viridis", origin="upper")
    ax.set_title("corridor (1) / GRWL river (0.5) / none (0), 100 m preview")
    fig.tight_layout(); fig.savefig(figdir / "P22_02_burn_mask_overlay.png", dpi=110)
    plt.close(fig)

    # ---------- 报告 ----------
    metric_map = {r["metric"]: r["value"] for r in rows_off}
    n_bed_rise = sum(1 for a in anomalies if a["type"] == "bed_rise")
    n_step = sum(1 for a in anomalies if a["type"] == "bed_step")
    n_deep = sum(1 for a in anomalies if a["type"] == "deep_burn")
    md = f"""# P22-02 河槽静态几何审计

只读审计；未修改生产河槽几何。

## 1. 中心线/掩膜/GRWL
- 中心线格 {offs['n_centerline_cells']}；中心线在 GRWL 常水带内 {offs.get('cl_in_grwl_pct')}%。
- 走廊 {offs['corridor_cells']} 格；走廊在 GRWL 常水带内 {offs.get('corridor_in_grwl_pct')}%。
- 走廊独有（非 channel_mask）{int(cor_only.sum())} 格；其中不在 GRWL 常水带 {int((cor_only & ~grwl).sum())} 格。
- 走廊 8 邻域连通分量 {conn_cor['n_components']} 个（最大 {conn_cor['largest']} 格，≤10 格小分量 {conn_cor['n_le_10']} 个）；
  channel_mask 分量 {conn_chm['n_components']} 个；GRWL 常水带分量 {conn_grwl['n_components']} 个。
- 走廊独有烧槽体积 {metric_map['corridor_only_burn_Mm3']} Mm³；其中非 GRWL 部分 {metric_map['corridor_only_not_grwl_burn_Mm3']} Mm³；
  全走廊烧槽 {metric_map['total_burn_Mm3']} Mm³。

## 2. 纵剖面（在妙向下游 D8 主河，250 m 采样）
- 反坡/床面上升 >0.5 m 的采样段：{n_bed_rise} 处；床面跳变 >2 m：{n_step} 处；
  烧槽下切 >10 m：{n_deep} 处（清单见 `P22_02_geometry_anomalies.gpkg`）。
- 站点里程：在妙 0 km、那堪 17.5 km、宁明 95.7 km、县城 123.0 km。
  分段参考（与 PLAN22 §7/§10 一致）：R1 那堪—宁明（17.5–95.7 km）、
  R2 宁明—县城（95.7–123.0 km）、R3 县城—下游（>123 km）。
  注：分段边界以里程桩为准；在妙—那堪（0–17.5 km）仅作为上游背景段。

## 3. 横断面
- 已提取 4 站（在妙/那堪/宁明/县城）±400 m 法向横断面；见 `P22_02_cross_sections.gpkg` 与
  `P22_02_cross_sections.csv`。横断面方向由局部主流方向（±125 m 链段）的法向给出。

## 4. DEM 基准与地表类型
- 主 DEM − GLO-30 按 WorldCover 分层见 `P22_02_dem_strata.csv`；未生成任何沿河插值的 Δ(x)，
  未把差值面写入地形。

## 5. 结论与限制
- 走廊与 GRWL/channel_mask 的空间关系、连通性和异常清单见上；这些是几何事实，不自动构成
  修复方案。任何修复（E04/E05）必须单独审查，并保持断面/纵向目标可追溯。
"""
    (out / "P22_02_geometry_audit.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
