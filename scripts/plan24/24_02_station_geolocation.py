#!/usr/bin/env python3
"""PLAN24 P24-01 Task B：宁明/宁明县城/那堪 站点空间位置核验（只读正式数据）。

输出（全部在 plan24 目录）：
  data/processed/plan24/station_channel_assignment.csv
  data/processed/plan24/station_cross_section_profiles.csv
  data/processed/plan24/station_cross_sections.gpkg
  data/processed/plan24/station_network.gpkg
  data/processed/plan24/P24_01_station_geolocation.json
  data/processed/plan24/P24_01_station_geolocation.manifest.json
  figures/plan24/station_geolocation_audit.png
  figures/plan24/station_cross_section_comparison.png

不修改 config、DEM、河槽、sites.yaml 或任何既有正式结果；不运行求解器。
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import yaml
from pyproj import Transformer, Geod
from rasterio.features import shapes
from scipy.ndimage import label
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, shape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p24_common import (OUT_DATA, OUT_FIGURES, OUT_REPORTS, ROOT, sha256_file,
                        write_manifest)

DEM = ROOT / "data/processed/terrain/dem_main.tif"
DEM_SMOOTH = ROOT / "data/processed/terrain/dem_smooth.tif"
CH_MASK = ROOT / "data/processed/channel/channel_mask_12.5.tif"
CENTER = ROOT / "data/processed/channel/centerline_12.5.tif"
UPA = ROOT / "data/processed/channel/upa_12.5.tif"
WIDTH = ROOT / "data/processed/channel/width_12.5.tif"
CORRIDOR = ROOT / "data/processed/channel/corridor_12.5.tif"
DEM_CHANNEL = ROOT / "data/processed/channel/dem_channel_12.5.tif"
MERIT_DIR = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"
MERIT_UPA = ROOT / "data/interim/merit_upa_native.tif"
CFG_SITES = ROOT / "config/sites.yaml"
SHAPEFILE_SITES = ("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/"
                   "data/raw/ningming_validation/淹没深度验证数据-崇左宁明县/宁明县水位站点信息.shp")
GRWL_VEC = "/data/xiongjiabing/Datasets/洪涝相关数据/GRWL_vector_V01.01/NF48.shp"
GRWL_MASK = "/data/xiongjiabing/Datasets/洪涝相关数据/GRWL_mask_V01.01/NF48.tif"
GF3_DIR = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/data/raw/"
               "ningming_validation/淹没深度验证数据-崇左宁明县")
ATTR_CSV = Path("/data/xiongjiabing/Datasets/洪涝相关数据/雨水情数据库表字段说明 数据样本20260417/测站基本属性表_ST_STBPRP_B_全部数据.csv")
E2_XLSX = "/data/xiongjiabing/Datasets/洪涝相关数据/广西河道水情_20260703-20260710.xlsx"
RUN50 = ROOT / "runs/E2/50m-s11best-imerg"
RUN25 = ROOT / "runs/E2/25m-s11best25-imerg"
STATIONS = ["80704000", "80704100", "80703500"]
STATION_NAMES = {"80704000": "宁明", "80704100": "宁明县城", "80703500": "那堪"}
BUFFERS = [500, 1000, 2000]
D8_DR = np.array([0, 1, 1, 1, 0, -1, -1, -1], dtype=np.int32)
D8_DC = np.array([1, 1, 0, -1, -1, -1, 0, 1], dtype=np.int32)


# --------------------------------------------------------------------------
# 基础读取
# --------------------------------------------------------------------------
def read_asc(path: Path) -> tuple[np.ndarray, dict]:
    hdr = {}
    with open(path, encoding="ascii") as f:
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
        arr = np.loadtxt(f)
    return arr.reshape(int(hdr["nrows"]), int(hdr["ncols"])), hdr


def asc_rows(path: Path, rows: list[int]) -> np.ndarray:
    """只读取 ASCII 栅格的指定行（0 基），避免整幅 1.6M 像元解析。"""
    with open(path, encoding="ascii") as f:
        hdr = {}
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
        want = sorted(set(rows))
        out = {}
        for i, line in enumerate(f):
            if i in want:
                out[i] = np.fromstring(line, sep=" ")
                if len(out) == len(want):
                    break
    return np.vstack([out[r] for r in sorted(want)])


def geo_km(lon1, lat1, lon2, lat2) -> float:
    g = Geod(ellps="WGS84")
    _, _, d = g.inv(lon1, lat1, lon2, lat2)
    return float(d) / 1000.0


def load_layers():
    L = {}
    for name, path in [("dem", DEM), ("dem_smooth", DEM_SMOOTH), ("mask", CH_MASK),
                       ("center", CENTER), ("upa", UPA), ("width", WIDTH),
                       ("corridor", CORRIDOR), ("dem_channel", DEM_CHANNEL)]:
        with rasterio.open(path) as ds:
            L[name] = ds.read(1)
            L[name + "_tr"] = ds.transform
            L[name + "_crs"] = ds.crs
    with rasterio.open(MERIT_DIR) as ds:
        L["dirn"] = ds.read(1)
        L["dirn_tr"] = ds.transform
    with rasterio.open(MERIT_UPA) as ds:
        L["upa_native"] = ds.read(1)
        L["upa_native_tr"] = ds.transform
    with rasterio.open(GRWL_MASK) as ds:
        L["grwl_mask"] = ds.read(1)
        L["grwl_tr"] = ds.transform
    return L


def station_sources(L) -> tuple[dict, pd.DataFrame]:
    sites = yaml.safe_load(CFG_SITES.read_text(encoding="utf-8"))
    rows = []
    # 1) 工程配置
    for sid in STATIONS:
        v = sites["stations"][sid]
        rows.append(dict(station_id=sid, name=v["name"], source="config/sites.yaml",
                         lon=float(v["lon"]), lat=float(v["lat"])))
    # 2) 官方水情表（E2 7 月，含经纬度）
    d = pd.read_excel(E2_XLSX, usecols=["站码", "站名", "河流名称", "经度", "纬度"])
    d = d.drop_duplicates(["站码"]).astype({"站码": str})
    for sid in STATIONS:
        g = d[d["站码"] == sid]
        if len(g):
            r = g.iloc[0]
            rows.append(dict(station_id=sid, name=str(r["站名"]), source="E2 xlsx 7月",
                             lon=float(r["经度"]), lat=float(r["纬度"])))
    # 3) 旧项目站点点位 shapefile
    if Path(SHAPEFILE_SITES).exists():
        g = gpd.read_file(SHAPEFILE_SITES).to_crs(4326)
        for sid, nm in [("80704000", "宁明"), ("80704100", "宁明县城"), ("80703500", "那堪")]:
            r = g[g["站名"] == nm]
            if len(r):
                rows.append(dict(station_id=sid, name=nm, source="宁明县水位站点信息.shp",
                                 lon=float(r.iloc[0]["站点经"]), lat=float(r.iloc[0]["站点纬"])))
    # 4) 官方测站属性表（仅 80704000 在样本中）
    if ATTR_CSV.exists():
        a = pd.read_csv(ATTR_CSV, encoding="gbk", dtype={"STCD": str})
        for sid in STATIONS:
            g = a[a["STCD"] == sid]
            if len(g):
                r = g.iloc[0]
                rows.append(dict(station_id=sid, name=str(r["STNM"]).strip(),
                                 source="ST_STBPRP_B 20260417 样本",
                                 lon=float(r["LGTD"]), lat=float(r["LTTD"])))
    src = pd.DataFrame(rows)
    # 汇总坐标一致性（km）
    cons = []
    for sid in STATIONS:
        g = src[src["station_id"] == sid]
        base = g[g["source"] == "config/sites.yaml"].iloc[0]
        for _, r in g.iterrows():
            cons.append(dict(station_id=sid, name=r["name"], source=r["source"],
                             lon=r["lon"], lat=r["lat"],
                             dist_from_config_m=round(geo_km(base["lon"], base["lat"],
                                                             r["lon"], r["lat"]) * 1000, 1)))
    return sites, pd.DataFrame(cons)


def nearest_centerline(L, lon, lat, tf):
    return nearest_cell_xy(L["center"], L["center_tr"], lon, lat, tf, value_mask=None)


def nearest_cell_xy(mask, tr, lon, lat, tf, value_mask=None):
    x, y = tf.transform(lon, lat)
    ys, xs = np.where(mask > 0)
    cx = tr.c + (xs + 0.5) * abs(tr.a)
    cy = tr.f - (ys + 0.5) * abs(tr.e)
    d, k = cKDTree(np.c_[cx, cy]).query([x, y])
    k = int(k)
    return dict(dist_m=float(d), row=int(ys[k]), col=int(xs[k]), x=float(cx[k]), y=float(cy[k]))


def d8_downstream(L, r, c, max_steps=20000):
    """从 native D8 格沿下游追踪，返回 [(row, col, upa_km2, cum_km)] 与终止原因。"""
    dirn, upa, tr = L["dirn"], L["upa_native"], L["dirn_tr"]
    g = Geod(ellps="WGS84")
    path, seen, cum, prev = [], set(), 0.0, None
    while len(path) < max_steps:
        if (r, c) in seen:
            return path, "loop"
        seen.add((r, c))
        d = int(dirn[r, c])
        if d not in (1, 2, 4, 8, 16, 32, 64, 128):
            return path, "no_flow"
        k = int(np.log2(d))
        nr, nc = r + int(D8_DR[k]), c + int(D8_DC[k])
        if not (0 <= nr < dirn.shape[0] and 0 <= nc < dirn.shape[1]):
            return path, "edge"
        lon, lat = tr.c + (nc + 0.5) * tr.a, tr.f - (nr + 0.5) * abs(tr.e)
        if prev is not None:
            _, _, dm = g.inv(prev[0], prev[1], lon, lat)
            cum += float(dm)
        path.append((int(nr), int(nc), float(upa[nr, nc]), cum / 1000.0))
        prev, r, c = (lon, lat), nr, nc
        if cum > 300000.0:
            return path, "max_dist"
    return path, "max_steps"


def d8_rc(tr, lon, lat):
    return int((tr.f - lat) / abs(tr.e)), int((lon - tr.c) / tr.a)


def d8_ll(tr, r, c):
    return tr.c + (c + 0.5) * tr.a, tr.f - (r + 0.5) * abs(tr.e)


def nearest_native_main(L, lon, lat, target_upa, tol=0.05, radius=400):
    tr, upa = L["dirn_tr"], L["upa_native"]
    r0, c0 = d8_rc(tr, lon, lat)
    win = slice(max(0, r0 - radius), r0 + radius + 1), slice(max(0, c0 - radius), c0 + radius + 1)
    sub = upa[win]
    ys, xs = np.where((sub >= target_upa * (1 - tol)) & (sub <= target_upa * (1 + tol)))
    if len(ys) == 0:
        return None
    Y, X = ys + max(0, r0 - radius), xs + max(0, c0 - radius)
    lonn = tr.c + (X + 0.5) * tr.a
    latt = tr.f - (Y + 0.5) * abs(tr.e)
    g = Geod(ellps="WGS84")
    _, _, d = g.inv(lonn, latt, np.full_like(lonn, lon), np.full_like(latt, lat))
    i = int(np.argmin(d))
    return int(Y[i]), int(X[i]), float(d[i]), float(upa[Y[i], X[i]])


def d8_confluences(L, lon, lat, radius_km=2.0, min_upa_km2=50.0, min_frac=0.05):
    """D8 汇流点：≥2 个上游支（upa≥50 km2）。

    kind:
      - major_junction: 汇入后 upa 相对最大上游支增加 >=30 km2 或 >=5%
        （支流或重汇；含宽河道/江心洲重汇）
      - minor_tributary_junction: 次支 upa >=5% 主支、但总增 < 30 km2
    """
    tr, upa, dirn = L["dirn_tr"], L["upa_native"], L["dirn"]
    r0, c0 = d8_rc(tr, lon, lat)
    rad = int(radius_km * 1000 / 92.6) + 3
    win = slice(max(0, r0 - rad), r0 + rad + 1), slice(max(0, c0 - rad), c0 + rad + 1)
    u, d8 = upa[win], dirn[win]
    ih, iw = u.shape
    out = []
    g = Geod(ellps="WGS84")
    for r in range(ih):
        for c in range(iw):
            if u[r, c] <= min_upa_km2:
                continue
            ups = []
            for k in range(8):
                rr, cc = r - int(D8_DR[k]), c - int(D8_DC[k])
                if 0 <= rr < ih and 0 <= cc < iw and int(d8[rr, cc]) == (1 << k) and u[rr, cc] >= min_upa_km2:
                    ups.append((rr, cc, float(u[rr, cc])))
            if len(ups) < 2:
                continue
            ups.sort(key=lambda x: -x[2])
            if ups[1][2] < min_frac * ups[0][2]:
                continue
            delta = float(u[r, c]) - float(ups[0][2])
            # 要求汇流后 upa 真正增加（否则只是同一河道的相邻上游格）
            if delta < 5.0 or delta < 0.005 * float(u[r, c]):
                continue
            # 若唯一 "第二支" 是紧邻主流格且 upa 几乎相同，属于宽河道相邻格，剔除
            if len(ups) == 2 and ups[1][2] > 0.97 * ups[0][2] and delta < 30:
                continue
            rr, cc = r + win[0].start, c + win[1].start
            lo, la = d8_ll(tr, rr, cc)
            _, _, dm = g.inv(lo, la, lon, lat)
            kind = ("major_junction" if (delta >= 30.0 or delta >= 0.05 * float(ups[0][2]))
                    else "minor_tributary_junction")
            out.append(dict(lon=lo, lat=la, upa_km2=float(u[r, c]),
                            upstream_upas_km2=[round(x[2], 1) for x in ups],
                            delta_upa_km2=round(delta, 1),
                            n_upstream=len(ups), dist_m=float(abs(dm)), kind=kind))
    out.sort(key=lambda x: x["dist_m"])
    return out


# --------------------------------------------------------------------------
# 缓冲区河网 / 连通分量
# --------------------------------------------------------------------------
def buffer_network(L, tf, sid, lon, lat, radius):
    tr = L["mask_tr"]
    x, y = tf.transform(lon, lat)
    c0 = int((x - tr.c) / 12.5)
    r0 = int((tr.f - y) / 12.5)
    w = int(math.ceil(radius / 12.5)) + 1
    r_lo, r_hi = max(0, r0 - w), min(L["mask"].shape[0], r0 + w + 1)
    c_lo, c_hi = max(0, c0 - w), min(L["mask"].shape[1], c0 + w + 1)
    sub = L["mask"][r_lo:r_hi, c_lo:c_hi].copy()
    yy, xx = np.mgrid[r_lo:r_hi, c_lo:c_hi]
    xxc = tr.c + (xx + 0.5) * 12.5
    yyc = tr.f - (yy + 0.5) * 12.5
    inb = np.hypot(xxc - x, yyc - y) <= radius
    sub[~inb] = 0
    lab, n = label(sub, structure=np.ones((3, 3), dtype=int))
    # 站址最近 channel_mask 格（12.5 m）及其所属连通分量
    nc = nearest_cell_xy(L["mask"], L["mask_tr"], lon, lat, tf)
    nr = int((tr.f - nc["y"]) / 12.5)
    ncc = int((nc["x"] - tr.c) / 12.5)
    main_label = int(lab[nr - r_lo, ncc - c_lo]) if (
        r_lo <= nr < r_hi and c_lo <= ncc < c_hi) else 0
    local_max = float(L["upa"][r_lo:r_hi, c_lo:c_hi][sub > 0].max()) if (sub > 0).any() else 0.0
    comps = []
    for k in range(1, n + 1):
        m = lab == k
        if m.sum() < 2:
            continue
        rr, cc = np.where(m)
        rr_g, cc_g = rr + r_lo, cc + c_lo
        d = np.hypot(tr.c + (cc_g + 0.5) * 12.5 - x, tr.f - (rr_g + 0.5) * 12.5 - y)
        u = L["upa"][rr_g, cc_g]
        ww = L["width"][rr_g, cc_g]
        is_main = (k == main_label)
        md = float(d.min())
        # 类别：主干连通分量 / 同河断开段（upa 接近局部最大）/ 支汊（upa 显著更小）
        if is_main:
            klass = "main_stem"
        elif md <= 0.5 * radius and float(u.max()) >= 0.9 * local_max:
            klass = "detached_main_stem_piece"
        elif float(u.max()) < 0.9 * local_max:
            klass = "tributary"
        else:
            klass = "detached_same_order"
        comps.append(dict(component=int(k), is_main_component=bool(is_main),
                          kind=klass, n_cells=int(m.sum()),
                          area_km2=round(float(m.sum() * 156.25 / 1e6), 4),
                          min_dist_m=round(md, 1),
                          upa_min=round(float(u.min()), 1), upa_max=round(float(u.max()), 1),
                          width_max_m=round(float(ww.max()), 1),
                          dem_min=round(float(L["dem"][rr_g, cc_g].min()), 1),
                          dem_max=round(float(L["dem"][rr_g, cc_g].max()), 1),
                          bbox_x=[round(float(tr.c + (cc_g.min() + 0.5) * 12.5), 1),
                                  round(float(tr.c + (cc_g.max() + 0.5) * 12.5), 1)],
                          bbox_y=[round(float(tr.f - (rr_g.max() + 0.5) * 12.5), 1),
                                  round(float(tr.f - (rr_g.min() + 0.5) * 12.5), 1)],
                          cell_rows=[int(rr_g.min()), int(rr_g.max())],
                          cell_cols=[int(cc_g.min()), int(cc_g.max())]))
    main_comps = [c for c in comps if c["is_main_component"]]
    trib = [c for c in comps if c["kind"] == "tributary"]
    other = [c for c in comps if c["kind"] not in ("main_stem", "tributary")]
    nl = nearest_cell_xy(L["center"], L["center_tr"], lon, lat, tf)
    out = dict(
        station_id=sid, radius_m=radius, x=float(x), y=float(y),
        n_channel_cells=int((sub > 0).sum()),
        channel_area_km2=round(float((sub > 0).sum() * 156.25 / 1e6), 4),
        n_components=int(len(comps)),
        nearest_channel_dist_m=round(nc["dist_m"], 1),
        nearest_channel_cell=[nc["row"], nc["col"]],
        nearest_centerline_dist_m=round(nl["dist_m"], 1),
        nearest_centerline_cell=[nl["row"], nl["col"]],
        nearest_centerline_upa=round(float(L["upa"][nl["row"], nl["col"]]), 1),
        nearest_centerline_width_m=round(float(L["width"][nl["row"], nl["col"]]), 1),
        local_max_upa_km2=round(local_max, 1),
        main_stem_dist_m=round(float(min(c["min_dist_m"] for c in main_comps)), 1) if main_comps else None,
        main_stem_area_km2=round(float(sum(c["area_km2"] for c in main_comps)), 4),
        tributary_dist_m=(round(float(min(c["min_dist_m"] for c in trib)), 1) if trib else None),
        tributary_area_km2=round(float(sum(c["area_km2"] for c in trib)), 4),
        tributary_upa_range=([round(min(c["upa_min"] for c in trib), 1),
                              round(max(c["upa_max"] for c in trib), 1)] if trib else None),
        detached_same_order_dist_m=(round(float(min(c["min_dist_m"] for c in other)), 1) if other else None),
        station_dem_m=round(float(L["dem"][r0, c0]), 2),
        station_burn_dem_m=round(float(L["dem_channel"][r0, c0]), 2),
        station_in_channel_mask=bool(L["mask"][r0, c0] > 0),
        station_in_corridor=bool(L["corridor"][r0, c0] > 0),
        station_upa_km2=round(float(L["upa"][r0, c0]), 4),
        components=comps,
    )
    return out


# --------------------------------------------------------------------------
# 横断面
# --------------------------------------------------------------------------
def station_cross_section(L, arm, station_ll, station_id, name, half_width=1000.0, step=12.5):
    """过站址、垂直于最近河槽局部走向的断面（偏移 0 在站址）。"""
    tr = L["center_tr"]
    x, y = Transformer.from_crs("EPSG:4326", "EPSG:32648",
                                always_xy=True).transform(*station_ll)
    # 最近中心线格 ± 20 格（约 250 m 弧长）估局部方向
    ys, xs = np.where(L["center"] > 0)
    cx = tr.c + (xs + 0.5) * abs(tr.a)
    cy = tr.f - (ys + 0.5) * abs(tr.e)
    tree = cKDTree(np.c_[cx, cy])
    d, k = tree.query([x, y])
    near = np.argsort(np.hypot(cx - cx[k], cy - cy[k]))[:41]
    dx = cx[near] - cx[near].mean()
    dy = cy[near] - cy[near].mean()
    # 用 PCA 主轴作为局部河向
    A = np.c_[dx, dy]
    w, v = np.linalg.eigh(A.T @ A)
    axis = v[:, -1]
    nx, ny = -axis[1], axis[0]
    offs = np.arange(-half_width, half_width + step / 2, step)
    px, py = x + nx * offs, y + ny * offs
    cols = np.floor((px - tr.c) / abs(tr.a)).astype(int)
    rows = np.floor((tr.f - py) / abs(tr.e)).astype(int)
    ok = (rows >= 0) & (rows < L["dem"].shape[0]) & (cols >= 0) & (cols < L["dem"].shape[1])
    prof = pd.DataFrame({
        "station_id": station_id, "station_name": name,
        "offset_m": offs[ok], "x": px[ok], "y": py[ok],
        "dem_m": L["dem"][rows[ok], cols[ok]].astype(float),
        "dem_smooth_m": L["dem_smooth"][rows[ok], cols[ok]].astype(float),
        "bed_m": L["dem_channel"][rows[ok], cols[ok]].astype(float),
        "channel_mask": L["mask"][rows[ok], cols[ok]].astype(int),
        "corridor": L["corridor"][rows[ok], cols[ok]].astype(int),
        "centerline": L["center"][rows[ok], cols[ok]].astype(int),
        "upa_km2": L["upa"][rows[ok], cols[ok]].astype(float),
        "width_m": L["width"][rows[ok], cols[ok]].astype(float),
    })
    # 最近中心线格（供解释）
    prof.attrs = dict(nearest_centerline_dist_m=float(d), nearest_centerline_cell=(int(ys[k]), int(xs[k])),
                      axis_deg=float(np.degrees(np.arctan2(axis[1], axis[0]))))
    line = LineString([(px[0], py[0]), (px[-1], py[-1])])
    return prof, line, axis


def cross_section_at_point(L, arm, x, y, half_width=800.0, step=12.5, axis=None):
    """给定点与方向（默认在最近中心线处取局部方向），返回 DEM/bed 剖面。"""
    tr = L["center_tr"]
    ys, xs = np.where(L["center"] > 0)
    cx, cy = tr.c + (xs + 0.5) * 12.5, tr.f - (ys + 0.5) * 12.5
    tree = cKDTree(np.c_[cx, cy])
    _, k = tree.query([x, y])
    if axis is None:
        near = np.argsort(np.hypot(cx - cx[k], cy - cy[k]))[:41]
        A = np.c_[cx[near] - cx[near].mean(), cy[near] - cy[near].mean()]
        w, v = np.linalg.eigh(A.T @ A)
        axis = v[:, -1]
    nx, ny = -axis[1], axis[0]
    offs = np.arange(-half_width, half_width + step / 2, step)
    px, py = x + nx * offs, y + ny * offs
    cols = np.floor((px - tr.c) / 12.5).astype(int)
    rows = np.floor((tr.f - py) / 12.5).astype(int)
    ok = (rows >= 0) & (rows < L["dem"].shape[0]) & (cols >= 0) & (cols < L["dem"].shape[1])
    df = pd.DataFrame({
        "offset_m": offs[ok], "x": px[ok], "y": py[ok],
        "dem_m": L["dem"][rows[ok], cols[ok]].astype(float),
        "dem_smooth_m": L["dem_smooth"][rows[ok], cols[ok]].astype(float),
        "bed_m": L["dem_channel"][rows[ok], cols[ok]].astype(float),
        "channel_mask": L["mask"][rows[ok], cols[ok]].astype(int),
        "corridor": L["corridor"][rows[ok], cols[ok]].astype(int),
        "centerline": L["center"][rows[ok], cols[ok]].astype(int),
        "upa_km2": L["upa"][rows[ok], cols[ok]].astype(float),
        "width_m": L["width"][rows[ok], cols[ok]].astype(float),
    })
    line = LineString([(px[0], py[0]), (px[-1], py[-1])])
    return df, line, axis


# --------------------------------------------------------------------------
# 模型探针 / 通量
# --------------------------------------------------------------------------
def model_probe_comparison(L, tf):
    """读取 50m 模型在 宁明 两处过水带（探针 5x5 与东侧主带 5x5）的 D E M/水位/通量。"""
    dem50, hdr = read_asc(RUN50 / "dem.asc")
    probes = json.loads((RUN50 / "stage_probes.json").read_text())
    st = {s["station"]: s for s in probes["stations"]}
    nm = st["80704000"]
    r_c, c_c = nm["center_cell"]
    r_raw, c_raw = nm["raw_cell"]
    # 东侧带：与行 746 上 660-699 的主过水带同中心（S11 BANDS: (746,660,701)）
    east_r, east_c = r_c, 680
    rows = sorted({r_c - 2, r_c - 1, r_c, r_c + 1, r_c + 2, east_r - 2, east_r - 1, east_r,
                   east_r + 1, east_r + 2, r_raw})
    wd_bands = {
        "probe_window": [(r_c + dr, c_c + dc) for dr in range(-2, 3) for dc in range(-2, 3)],
        "east_window": [(east_r + dr, east_c + dc) for dr in range(-2, 3) for dc in range(-2, 3)],
        "probe_center": [(r_c, c_c)], "raw_anchor": [(r_raw, c_raw)],
        "east_center": [(east_r, east_c)],
    }
    # 时间与快照：run.log 中 Writing snapshot at t=
    import re
    log = (RUN50 / "run.log").read_text(errors="ignore")
    ts = [float(m.group(1)) / 3600.0 for m in re.finditer(r"Writing snapshot at t=([0-9.]+)", log)]
    snaps = sorted(RUN50.glob("res-*.wd"))
    n = min(len(ts), len(snaps))
    ts = np.asarray(ts[:n])
    ts = ts if len(ts) == len(snaps) else np.arange(len(snaps)) * 0.5
    want_t = [100.0, 116.0, 135.0, 144.0, 152.0]
    sel = sorted({int(np.argmin(np.abs(ts - t))) for t in want_t})
    # 预读取需要的行（探针/东带窗口 + raw）
    all_rows = sorted({r for cells in wd_bands.values() for r, _ in cells})
    wd_rows = {}
    for i in sel:
        wd_rows[i] = asc_rows(snaps[i], all_rows)
    prow = {r: j for j, r in enumerate(all_rows)}
    # 并读取 Qx/Qy 的相关切片（用于通量）
    # 探针 5x5 WSE 时间序列（只读窗口行）
    wse_ts = {"probe": [], "east": []}
    for i in range(len(snaps)):
        w = asc_rows(snaps[i], all_rows)
        for key, cells in [("probe", [(r_c + dr, c_c + dc) for dr in range(-2, 3) for dc in range(-2, 3)]),
                           ("east", [(east_r + dr, east_c + dc) for dr in range(-2, 3) for dc in range(-2, 3)])]:
            zs = [dem50[r, c] + w[prow[r], c] for r, c in cells if w[prow[r], c] > 0.05]
            wse_ts[key].append(max(zs) if zs else np.nan)
    rows_out = []
    for t_sel, i in zip([ts[i] for i in sel], sel):
        w = wd_rows[i]
        for key, cells in wd_bands.items():
            zs = [(dem50[r, c] + w[prow[r], c]) for r, c in cells if w[prow[r], c] > 0.05]
            ds = [w[prow[r], c] for r, c in cells]
            rows_out.append({
                "station_id": "80704000", "station_name": "宁明", "source": "model_E2_50m",
                "snapshot_t_h": round(float(t_sel), 1), "feature": key,
                "n_cells": len(cells), "n_wet": int(len(zs)),
                "max_depth_m": round(float(np.max(ds)), 3),
                "max_wse_m": round(float(max(zs)), 3) if zs else np.nan,
                "center_depth_m": round(float(w[prow[cells[0][0]], cells[0][1]]), 3),
                "center_wse_m": round(float(dem50[cells[0][0], cells[0][1]] + w[prow[cells[0][0]], cells[0][1]]), 3),
                "cells": ";".join(f"{r},{c}" for r, c in cells),
            })
        # 通量：Qx 为东向为正，Qy 为北向为正（由北边界 Qy<0 流出证实）
        # west 带 (探针) 跨通道断面在 col c_c 上 rows r_c-11..r_c+14 求和（西向为负）
    # 为通量重新读取完整行范围（Qx：col 628 固定；Qy：row 746 固定）
    flux = []
    qx_band_rows = list(range(r_c - 11, r_c + 15))
    qx_band = asc_rows(snaps[sel[0]].with_suffix(".Qx"), qx_band_rows)
    for i, t_sel in zip(sel, [ts[i] for i in sel]):
        qxs = asc_rows(snaps[i].with_suffix(".Qx"), qx_band_rows)
        qys = asc_rows(snaps[i].with_suffix(".Qy"), [r_c])
        qy_row = qys[0]
        flux.append({
            "station_id": "80704000", "snapshot_t_h": round(float(t_sel), 1),
            "west_band_cross_section_Qx_m3s": round(float(-qxs[:, c_c].sum() * 50), 1),
            "east_band_cross_section_Qy_m3s": round(float(-qy_row[678:683].sum() * 50), 1),
            "probe_band_offaxis_Qy_m3s": round(float(-qy_row[624:633].sum() * 50), 1),
            "s11_main_band_Qy_660_699_m3s": round(float(-qy_row[660:700].sum() * 50), 1),
            "north_outflow_Qy_m3s": None,
        })
    # 北边界总出流
    for f in flux:
        i = sel[[round(float(ts[i]), 1) for i in sel].index(f["snapshot_t_h"])]
        qy0 = asc_rows(snaps[i].with_suffix(".Qy"), [0])[0]
        f["north_outflow_Qy_m3s"] = round(float(-qy0.sum() * 50), 1)
    # 时间序列汇总差值
    wse_ts["probe"] = np.array(wse_ts["probe"], dtype=float)
    wse_ts["east"] = np.array(wse_ts["east"], dtype=float)
    diff = wse_ts["east"] - wse_ts["probe"]
    diff_summary = {
        "n": int(len(ts)), "t_min": float(ts.min()), "t_max": float(ts.max()),
        "east_minus_probe_m": {"min": round(float(np.nanmin(diff)), 3),
                               "median": round(float(np.nanmedian(diff)), 3),
                               "max": round(float(np.nanmax(diff)), 3)},
        "n_east_lower_than_probe": int(np.nansum(diff < 0)),
    }
    # 非一致快照校验：ts 与文件数
    return dict(model_50m=dict(
        run=str(RUN50), grid_hdr=hdr, probe_meta=nm,
        east_band_center=[east_r, east_c],
        snapshots=len(snaps), snapshot_hours=[round(float(x), 1) for x in ts[:5]] + ["..."],
        rows=rows_out, flux=flux, wse_timeseries_diff=diff_summary,
        wse_ts_t=ts.tolist(), wse_ts_probe=wse_ts["probe"].tolist(),
        wse_ts_east=wse_ts["east"].tolist(),
        probe_note=("model probe center cell is nearest 12.5m centerline cell (r12,c12)//4; "
                    "east band is the S11 main band center (row 746, cols 660-699)"),
    ))


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    OUT_FIGURES.mkdir(parents=True, exist_ok=True)
    OUT_REPORTS.mkdir(parents=True, exist_ok=True)
    tf = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    arm = Transformer.from_crs(32648, 4326, always_xy=True)
    L = load_layers()
    sites, coord_sources = station_sources(L)

    # ---------- 1) 每站坐标、最近河槽、D8 上下游 ----------
    st_rows, buf_rows, comp_rows, cross_rows = [], [], [], []
    d8_traces = {}
    for sid in STATIONS:
        v = sites["stations"][sid]
        lon, lat = float(v["lon"]), float(v["lat"])
        x, y = tf.transform(lon, lat)
        nl = nearest_centerline(L, lon, lat, tf)
        nc = nearest_cell_xy(L["mask"], L["mask_tr"], lon, lat, tf)
        # 12.5m 站址格
        tr = L["dem_tr"]
        c0, r0 = int((x - tr.c) / 12.5), int((tr.f - y) / 12.5)
        # D8 最近主流格：目标 upa = 最近中心线格 upa
        main_upa = float(L["upa"][nl["row"], nl["col"]])
        nmain = nearest_native_main(L, lon, lat, main_upa)
        d8row = {}
        if nmain:
            rr, cc, dist_d8, upa_d8 = nmain
            d8row = dict(native_row=rr, native_col=cc, dist_m=round(dist_d8, 1),
                         upa_km2=round(upa_d8, 1),
                         lon=round(d8_ll(L["dirn_tr"], rr, cc)[0], 6),
                         lat=round(d8_ll(L["dirn_tr"], rr, cc)[1], 6))
        st_rows.append(dict(
            station_id=sid, name=v["name"], lon=lon, lat=lat, x_utm=round(x, 2), y_utm=round(y, 2),
            cfg_dem_m=round(float(L["dem"][r0, c0]), 2),
            cfg_bed_m=round(float(L["dem_channel"][r0, c0]), 2),
            cfg_channel_mask=int(L["mask"][r0, c0]),
            cfg_corridor=int(L["corridor"][r0, c0]),
            cfg_d8_upa_km2=round(float(L["upa_native"][
                int((L["dirn_tr"].f - lat) / abs(L["dirn_tr"].e)),
                int((lon - L["dirn_tr"].c) / abs(L["dirn_tr"].a))]), 4),
            nearest_channel_dist_m=round(nc["dist_m"], 1),
            nearest_channel_cell=[nc["row"], nc["col"]],
            nearest_centerline_dist_m=round(nl["dist_m"], 1),
            nearest_centerline_cell=[nl["row"], nl["col"]],
            nearest_centerline_upa_km2=round(main_upa, 1),
            nearest_centerline_width_m=round(float(L["width"][nl["row"], nl["col"]]), 1),
            nearest_centerline_dem_m=round(float(L["dem"][nl["row"], nl["col"]]), 2),
            nearest_centerline_bed_m=round(float(L["dem_channel"][nl["row"], nl["col"]]), 2),
            d8_main_native=d8row,
        ))
        for radius in BUFFERS:
            b = buffer_network(L, tf, sid, lon, lat, radius)
            buf_rows.append(b)
            for c in b["components"]:
                comp_rows.append(dict(station_id=sid, radius_m=radius, **c))
        # D8 上下游里程
        if nmain:
            rr, cc = nmain[0], nmain[1]
            path, stop = d8_downstream(L, rr, cc, 20000)
            d8_traces[sid] = dict(path=path, stop=stop, upa0=float(L["upa_native"][rr, cc]))
        # 汇流点（2 km 主检索，另记 5 km 内的次支汇流）
        conf2 = d8_confluences(L, lon, lat, radius_km=2.0)
        conf5 = d8_confluences(L, lon, lat, radius_km=5.0)
        d8row_conf = dict(confluences_2km=conf2, confluences_5km=conf5)
        st_rows[-1]["confluences_2km"] = conf2
        st_rows[-1]["confluences_5km"] = conf5
        # 站点横断面（12.5 m 网格，偏移 0 在站址）
        prof, line, axis = station_cross_section(L, arm, (lon, lat), sid, v["name"])
        cross_rows.append((sid, v["name"], prof, line, axis, "station_perpendicular"))
        # 额外断面：过最近中心线格（垂直局部河向）
        pr2, line2, axis2 = cross_section_at_point(L, arm, nl["x"], nl["y"], 800.0, 12.5, axis)
        cross_rows.append((sid, v["name"], pr2, line2, axis2, "nearest_centerline"))
    # 宁明局部环状河段：西带（探针所在中心线格）、东带（S11 主槽带中心）断面
    for label_, (lonx, latx), hw in [
        ("ningming_west_leg", (107.2000, 22.120833), 400.0),
        ("ningming_east_leg", (107.225244, 22.120304), 400.0),
    ]:
        pr3, line3, axis3 = cross_section_at_point(
            L, arm, *Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True).transform(lonx, latx),
            half_width=hw, step=12.5)
        cross_rows.append(("80704000", "宁明", pr3, line3, axis3, label_))

    assign = pd.DataFrame(st_rows)
    buf_df = pd.DataFrame([{k: v for k, v in b.items() if k != "components"} for b in buf_rows])
    comp_df = pd.DataFrame(comp_rows)

    # 探针比较（宁明）
    model = model_probe_comparison(L, tf)

    # ---------- 2) 模型 50m 探针 vs 主带 vs 站址 ----------
    # 站址在 50m 模型网格中的格
    dem50, hdr50 = read_asc(RUN50 / "dem.asc")
    prows50 = []
    for sid in STATIONS:
        v = sites["stations"][sid]
        x, y = tf.transform(float(v["lon"]), float(v["lat"]))
        c = int((x - hdr50["xllcorner"]) / 50.0)
        r = int(((hdr50["yllcorner"] + hdr50["nrows"] * 50.0) - y) / 50.0)
        prows50.append(dict(station_id=sid, name=v["name"], model50_cell=[r, c],
                            model50_dem_m=round(float(dem50[r, c]), 2),
                            model50_in_channel=bool(L["mask"][r * 4, c * 4] > 0)
                            if r * 4 < L["mask"].shape[0] and c * 4 < L["mask"].shape[1] else None))
    probe_meta = model["model_50m"]["probe_meta"]
    east_center = model["model_50m"]["east_band_center"]
    _nmv = sites["stations"]["80704000"]
    nm_x, nm_y = tf.transform(float(_nmv["lon"]), float(_nmv["lat"]))
    probe_cells = pd.DataFrame([
        dict(station_id="80704000", feature="raw_anchor", row=probe_meta["raw_cell"][0],
             col=probe_meta["raw_cell"][1],
             dem_m=round(float(dem50[probe_meta["raw_cell"][0], probe_meta["raw_cell"][1]]), 2),
             dist_to_station_m=probe_meta["snap_dist_m"], note="站址经纬度直接落格（模型诊断锚点）"),
        dict(station_id="80704000", feature="probe_center", row=probe_meta["center_cell"][0],
             col=probe_meta["center_cell"][1],
             dem_m=round(float(dem50[probe_meta["center_cell"][0], probe_meta["center_cell"][1]]), 2),
             dist_to_station_m=probe_meta["snap_dist_m"], note="最近 12.5m 中心线格 //4 的 50m 格；5x5 窗口中心"),
        dict(station_id="80704000", feature="east_main_band", row=east_center[0], col=east_center[1],
             dem_m=round(float(dem50[east_center[0], east_center[1]]), 2),
             dist_to_station_m=round(float(np.hypot(
                 (695514.84 + (east_center[1] + 0.5) * 50) - nm_x,
                 (2431397.62 + (1075 - east_center[0] - 0.5) * 50) - nm_y)), 1),
             note="S11 主槽带 660-699 的中心格（同一 50m 过水带）"),
    ])

    # 12.5m D8 证据：宁明以西/北的河段拓扑（最近中心线 → 那堪/县城 的 D8 里程）
    chainage = {}
    for sid in STATIONS:
        t = d8_traces.get(sid)
        if not t:
            continue
        path = t["path"]
        chainage[sid] = dict(stop=t["stop"], n_steps=len(path),
                             max_cum_km=round(float(path[-1][3]), 2) if path else None,
                             end_upa=round(float(path[-1][2]), 1) if path else None)
    # 那堪→宁明：从 那堪 主格沿下游找最接近宁明主格 (3454,2640) 的里程
    if "80703500" in d8_traces and "80704000" in d8_traces:
        target = st_rows[0]["d8_main_native"]
        path = d8_traces["80703500"]["path"]
        g = Geod(ellps="WGS84")
        best = None
        for rr, cc, u, cum in path:
            lo, la = d8_ll(L["dirn_tr"], rr, cc)
            _, _, dm = g.inv(lo, la, target["lon"], target["lat"])
            if dm < 1.0 and best is None:
                best = (rr, cc, float(cum), float(dm), u)
            if best is None or dm < best[3]:
                best = (rr, cc, float(cum), float(dm), u)
        reached = best is not None and best[3] < 1.0
        start = st_rows[STATIONS.index("80703500")]["d8_main_native"]
        _, _, sdm = g.inv(start["lon"], start["lat"], target["lon"], target["lat"])
        chainage["nakan_to_ningming"] = dict(
            station_chainage_km=round(best[2], 2) if best else None,
            straight_dist_km=round(float(sdm) / 1000, 3),
            reached_target_cell=bool(reached),
            upa_at_nearest=round(float(best[4]), 1) if best else None,
            target_station_upa_km2=round(float(target["upa_km2"]), 1))
    # 宁明→县城：从 宁明 主格沿下游找最接近县城主格
    if "80704000" in d8_traces:
        target = st_rows[1]["d8_main_native"]
        path = d8_traces["80704000"]["path"]
        g = Geod(ellps="WGS84")
        best = None
        for rr, cc, u, cum in path:
            lo, la = d8_ll(L["dirn_tr"], rr, cc)
            _, _, dm = g.inv(lo, la, target["lon"], target["lat"])
            if dm < 1.0 and best is None:
                best = (rr, cc, float(cum), float(dm), u)
            if best is None or dm < best[3]:
                best = (rr, cc, float(cum), float(dm), u)
        reached = best is not None and best[3] < 1.0
        start = st_rows[STATIONS.index("80704000")]["d8_main_native"]
        _, _, sdm = g.inv(start["lon"], start["lat"], target["lon"], target["lat"])
        chainage["ningming_to_xiancheng"] = dict(
            station_chainage_km=round(best[2], 2) if best else None,
            straight_dist_km=round(float(sdm) / 1000, 3),
            reached_target_cell=bool(reached),
            upa_at_nearest=round(float(best[4]), 1) if best else None,
            target_station_upa_km2=round(float(target["upa_km2"]), 1))
    # 县城→左江汇合（upa 跳变 >15000）
    if "80704100" in d8_traces:
        path = d8_traces["80704100"]["path"]
        hit = next((x for x in path if x[2] > 15000), None)
        chainage["xiancheng_to_zuojiang"] = (
            dict(station_chainage_km=round(hit[3], 2), upa_at_join=round(hit[2], 1),
                 lon=round(d8_ll(L["dirn_tr"], hit[0], hit[1])[0], 6),
                 lat=round(d8_ll(L["dirn_tr"], hit[0], hit[1])[1], 6)) if hit else None)

    # ---------- 3) 输出 CSV ----------
    # 统一字段：station_channel_assignment.csv 用长表（row_type + 关键指标）
    base_cols = ["station_id", "name", "source", "lon", "lat",
                 "radius_m", "row_type", "nearest_channel_dist_m", "nearest_centerline_dist_m",
                 "nearest_centerline_upa_km2", "n_components", "n_channel_cells",
                 "channel_area_km2", "feature", "feature_row", "feature_col", "feature_dem_m"]
    long_rows = []
    for _, r in assign.iterrows():
        long_rows.append(dict(station_id=r["station_id"], name=r["name"], source="config/sites.yaml",
                              lon=r["lon"], lat=r["lat"], radius_m=np.nan, row_type="station",
                              nearest_channel_dist_m=r["nearest_channel_dist_m"],
                              nearest_centerline_dist_m=r["nearest_centerline_dist_m"],
                              nearest_centerline_upa_km2=r["nearest_centerline_upa_km2"],
                              n_channel_cells=np.nan, n_components=np.nan,
                              channel_area_km2=np.nan, feature="nearest_centerline",
                              feature_row=r["nearest_centerline_cell"][0],
                              feature_col=r["nearest_centerline_cell"][1],
                              feature_dem_m=r["nearest_centerline_dem_m"],
                              main_stem_dist_m=np.nan, tributary_dist_m=np.nan,
                              detached_same_order_dist_m=np.nan))
    for _, r in buf_df.iterrows():
        long_rows.append(dict(station_id=r["station_id"], name=STATION_NAMES[r["station_id"]],
                              source="config/sites.yaml", lon=np.nan, lat=np.nan,
                              radius_m=r["radius_m"], row_type="buffer",
                              nearest_channel_dist_m=r["nearest_channel_dist_m"],
                              nearest_centerline_dist_m=r["nearest_centerline_dist_m"],
                              main_stem_dist_m=r["main_stem_dist_m"],
                              tributary_dist_m=r["tributary_dist_m"],
                              detached_same_order_dist_m=r["detached_same_order_dist_m"],
                              nearest_centerline_upa_km2=r["nearest_centerline_upa"],
                              n_components=r["n_components"], n_channel_cells=r["n_channel_cells"],
                              channel_area_km2=r["channel_area_km2"],
                              feature=np.nan, feature_row=np.nan, feature_col=np.nan,
                              feature_dem_m=np.nan))
    for _, r in probe_cells.iterrows():
        long_rows.append(dict(station_id=r["station_id"], name="宁明", source="model_E2_50m",
                              lon=np.nan, lat=np.nan, radius_m=np.nan, row_type="probe",
                              nearest_channel_dist_m=np.nan, nearest_centerline_dist_m=r["dist_to_station_m"],
                              nearest_centerline_upa_km2=np.nan, feature=r["feature"],
                              feature_row=int(r["row"]), feature_col=int(r["col"]),
                              feature_dem_m=r["dem_m"],
                              n_channel_cells=np.nan, n_components=np.nan, channel_area_km2=np.nan,
                              main_stem_dist_m=np.nan, tributary_dist_m=np.nan,
                              detached_same_order_dist_m=np.nan))
    # 汇流点（5 km 内）也进入统一长表：feature=confluence_<kind>，distance=distance_m
    for sr in st_rows:
        for cf in sr.get("confluences_5km", []):
            long_rows.append(dict(
                station_id=sr["station_id"], name=sr["name"], source="MERIT_D8",
                lon=np.nan, lat=np.nan, radius_m=np.nan, row_type="confluence",
                nearest_channel_dist_m=np.nan, nearest_centerline_dist_m=np.nan,
                nearest_centerline_upa_km2=cf["upa_km2"], n_channel_cells=np.nan,
                n_components=np.nan, channel_area_km2=np.nan,
                feature=cf["kind"], feature_row=np.nan, feature_col=np.nan,
                feature_dem_m=np.nan, main_stem_dist_m=np.nan, tributary_dist_m=np.nan,
                detached_same_order_dist_m=np.nan))
    # 在 station 行上补 confluence 距离（CSV 里 station 行的三距离列保持空，JSON 有全量）
    assign_long = pd.DataFrame(long_rows)[base_cols]
    assign_long.to_csv(OUT_DATA / "station_channel_assignment.csv", index=False, encoding="utf-8-sig")
    # 缓冲区分量单独表（多分量证据）
    comp_df.to_csv(OUT_DATA / "station_buffer_components.csv", index=False, encoding="utf-8-sig")
    # 坐标来源核对表
    coord_sources.to_csv(OUT_DATA / "station_coordinate_sources.csv", index=False,
                         encoding="utf-8-sig")

    # 横断面profile CSV
    prof_df = pd.concat([p.assign(station_id=sid, station_name=nm, section_type=t)
                         for (sid, nm, p, _, _, t) in cross_rows], ignore_index=True)
    prof_df.to_csv(OUT_DATA / "station_cross_section_profiles.csv", index=False, encoding="utf-8-sig")

    # ---------- 4) GPKG ----------
    # cross_sections.gpkg：站址点、断面线、模型探针点
    cs = []
    for sid in STATIONS:
        v = sites["stations"][sid]
        x, y = tf.transform(float(v["lon"]), float(v["lat"]))
        cs.append(dict(station_id=sid, name=v["name"], layer="station",
                       geometry=Point(x, y),
                       lon=v["lon"], lat=v["lat"]))
    cs_gdf = gpd.GeoDataFrame(cs, crs="EPSG:32648")
    sec_gdf = gpd.GeoDataFrame([
        dict(station_id=sid, station_name=nm, section_type=typ,
             half_width_m=round(float((prof.offset_m.max() - prof.offset_m.min()) / 2), 1),
             offset0_at_station=bool(typ == "station_perpendicular"),
             axis_deg=round(float(np.degrees(np.arctan2(axis[1], axis[0]))), 2),
             geometry=line)
        for sid, nm, prof, line, axis, typ in cross_rows if line is not None
    ], crs="EPSG:32648")
    probe_rows = []
    for _, r in probe_cells.iterrows():
        px = 695514.84 + (int(r["col"]) + 0.5) * 50.0
        py = 2431397.62 + (1075 - int(r["row"]) - 0.5) * 50.0
        probe_rows.append(dict(station_id=r["station_id"], feature=r["feature"],
                               row=int(r["row"]), col=int(r["col"]),
                               dem_m=r["dem_m"], dist_to_station_m=r["dist_to_station_m"],
                               geometry=Point(px, py)))
    probe_gdf = gpd.GeoDataFrame(probe_rows, crs="EPSG:32648")
    # 站址与最近河槽连线（距离证据）
    link_rows = []
    for _, r in assign.iterrows():
        vr = sites["stations"][r["station_id"]]
        x1, y1 = tf.transform(float(vr["lon"]), float(vr["lat"]))
        nl = nearest_cell_xy(L["center"], L["center_tr"], float(vr["lon"]), float(vr["lat"]), tf)
        link_rows.append(dict(station_id=r["station_id"], name=r["name"],
                              dist_m=r["nearest_centerline_dist_m"],
                              geometry=LineString([(x1, y1), (nl["x"], nl["y"])])))
    link_gdf = gpd.GeoDataFrame(link_rows, crs="EPSG:32648")
    (OUT_DATA / "station_cross_sections.gpkg").unlink(missing_ok=True)
    cs_gdf.to_file(OUT_DATA / "station_cross_sections.gpkg", layer="stations", driver="GPKG")
    sec_gdf.to_file(OUT_DATA / "station_cross_sections.gpkg", layer="cross_sections", driver="GPKG")
    probe_gdf.to_file(OUT_DATA / "station_cross_sections.gpkg", layer="model_probes", driver="GPKG")
    link_gdf.to_file(OUT_DATA / "station_cross_sections.gpkg", layer="station_to_centerline", driver="GPKG")

    # station_network.gpkg：缓冲区、中心线（2km 内，点）、分量、D8 轨迹、汇流点、GRWL
    tr12 = L["center_tr"]
    polys, pts = [], []
    for sid in STATIONS:
        v = sites["stations"][sid]
        x, y = tf.transform(float(v["lon"]), float(v["lat"]))
        for radius in BUFFERS:
            polys.append(dict(station_id=sid, name=v["name"], radius_m=radius,
                              geometry=Point(x, y).buffer(radius, resolution=64)))
        ys, xs = np.where(L["center"] > 0)
        cx = tr12.c + (xs + 0.5) * 12.5
        cy = tr12.f - (ys + 0.5) * 12.5
        d = np.hypot(cx - x, cy - y)
        m = d <= 2000
        for j in np.where(m)[0]:
            pts.append(dict(station_id=sid, radius_m=2000, row=int(ys[j]), col=int(xs[j]),
                            upa_km2=round(float(L["upa"][ys[j], xs[j]]), 1),
                            width_m=round(float(L["width"][ys[j], xs[j]]), 1),
                            dist_m=round(float(d[j]), 1),
                            geometry=Point(float(cx[j]), float(cy[j]))))
    buf_gdf = gpd.GeoDataFrame(polys, crs="EPSG:32648")
    cl_gdf = gpd.GeoDataFrame(pts, crs="EPSG:32648")
    # 分量多边形
    poly_rows = []
    for radius in BUFFERS:
        for _, b in buf_df[buf_df["radius_m"] == radius].iterrows():
            sid = b["station_id"]
            v = sites["stations"][sid]
            x, y = tf.transform(float(v["lon"]), float(v["lat"]))
            w = int(math.ceil(radius / 12.5)) + 1
            c0 = int((x - tr12.c) / 12.5)
            r0 = int((tr12.f - y) / 12.5)
            r_lo, r_hi = max(0, r0 - w), min(L["mask"].shape[0], r0 + w + 1)
            c_lo, c_hi = max(0, c0 - w), min(L["mask"].shape[1], c0 + w + 1)
            sub = L["mask"][r_lo:r_hi, c_lo:c_hi].copy()
            yy, xx = np.mgrid[r_lo:r_hi, c_lo:c_hi]
            xxc, yyc = tr12.c + (xx + 0.5) * 12.5, tr12.f - (yy + 0.5) * 12.5
            sub[np.hypot(xxc - x, yyc - y) > radius] = 0
            lab, n = label(sub, structure=np.ones((3, 3), dtype=int))
            for k in range(1, n + 1):
                m = lab == k
                if m.sum() < 2:
                    continue
                rr, cc = np.where(m)
                rr_g, cc_g = rr + r_lo, cc + c_lo
                u = L["upa"][rr_g, cc_g]
                poly_rows.append(dict(
                    station_id=sid, name=v["name"], radius_m=radius, component=k,
                    n_cells=int(m.sum()),
                    area_km2=round(float(m.sum() * 156.25 / 1e6), 4),
                    upa_min=round(float(u.min()), 1), upa_max=round(float(u.max()), 1),
                    min_dist_m=round(float(np.hypot(xxc[m] - x, yyc[m] - y).min()), 1),
                    geometry=shape({"type": "MultiPoint", "coordinates": [(float(a), float(b_))
                                                                           for a, b_ in zip(xxc[m], yyc[m])]})))
    comp_gdf = gpd.GeoDataFrame(poly_rows, crs="EPSG:32648")
    # D8 轨迹线（那堪→宁明→县城，以及县城→左江）
    trace_rows = []
    for sid in STATIONS:
        t = d8_traces.get(sid)
        if not t or not t["path"]:
            continue
        path = t["path"]
        coords = []
        rr0, cc0 = st_rows[STATIONS.index(sid)]["d8_main_native"]["native_row"], st_rows[STATIONS.index(sid)]["d8_main_native"]["native_col"]
        coords.append(tf.transform(*d8_ll(L["dirn_tr"], rr0, cc0)))
        for rr, cc, u, cum in path:
            coords.append(tf.transform(*d8_ll(L["dirn_tr"], rr, cc)))
        trace_rows.append(dict(station_id=sid, kind="d8_downstream_trace", n_steps=len(path),
                               max_chainage_km=round(float(path[-1][3]), 2),
                               stop_reason=t["stop"], geometry=LineString(coords)))
    # 汇流点
    conf_rows = []
    for r in st_rows:
        for c in r.get("confluences_5km", []):
            x, y = tf.transform(c["lon"], c["lat"])
            conf_rows.append(dict(station_id=r["station_id"], name=r["name"],
                                  kind=c["kind"], dist_m=round(c["dist_m"], 1),
                                  upa_km2=c["upa_km2"],
                                  upstream_upas=";".join(map(str, c["upstream_upas_km2"])),
                                  geometry=Point(x, y)))
    conf_gdf = gpd.GeoDataFrame(conf_rows, crs="EPSG:32648")
    # GRWL 点（3 站 2 km 内，取中心点）
    grwl = gpd.read_file(GRWL_VEC, bbox=(106.9, 22.0, 107.75, 22.3)).to_crs(32648) if Path(GRWL_VEC).exists() else None
    grwl_rows = []
    if grwl is not None and len(grwl):
        cent = grwl.geometry.centroid
        for sid in STATIONS:
            v = sites["stations"][sid]
            x, y = tf.transform(float(v["lon"]), float(v["lat"]))
            d = np.hypot(cent.x - x, cent.y - y)
            for j in np.where(d <= 2000)[0]:
                grwl_rows.append(dict(station_id=sid, name=v["name"],
                                      width_m=float(grwl.iloc[j]["width_m"]),
                                      dist_m=round(float(d[j]), 1),
                                      lakeFlag=float(grwl.iloc[j]["lakeFlag"]),
                                      geometry=Point(float(cent.iloc[j].x), float(cent.iloc[j].y))))
    grwl_gdf = gpd.GeoDataFrame(grwl_rows, crs="EPSG:32648") if grwl_rows else gpd.GeoDataFrame(
        [], crs="EPSG:32648", columns=["station_id", "name", "width_m", "dist_m", "lakeFlag", "geometry"])

    net_layers = dict(stations=cs_gdf[["station_id", "name", "geometry"]],
                      buffers=buf_gdf,
                      centerline_2km=cl_gdf,
                      channel_components=comp_gdf,
                      d8_trace=trace_gdf if (trace_gdf := gpd.GeoDataFrame(trace_rows, crs="EPSG:32648")) is not None else None,
                      d8_confluences=conf_gdf,
                      grwl_points_2km=grwl_gdf)
    (OUT_DATA / "station_network.gpkg").unlink(missing_ok=True)
    for lname, gdf in net_layers.items():
        if gdf is None or len(gdf) == 0:
            gdf = gpd.GeoDataFrame({"placeholder": []}, geometry=[], crs="EPSG:32648")
            gdf.to_file(OUT_DATA / "station_network.gpkg", layer=lname, driver="GPKG")
        else:
            gdf.to_file(OUT_DATA / "station_network.gpkg", layer=lname, driver="GPKG")

    # ---------- 5) 图 ----------
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    # 图1：三站 2 km 定位审计
    fig, axes = plt.subplots(1, 3, figsize=(18, 6.4))
    for ax, sid in zip(axes, STATIONS):
        v = sites["stations"][sid]
        x, y = tf.transform(float(v["lon"]), float(v["lat"]))
        tr = tr12
        c0, r0 = int((x - tr.c) / 12.5), int((tr.f - y) / 12.5)
        w = 200
        ext = [tr.c + (c0 - w) * 12.5, tr.c + (c0 + w) * 12.5,
               tr.f - (r0 + w) * 12.5, tr.f - (r0 - w) * 12.5]
        ax.imshow(L["dem"][r0 - w:r0 + w, c0 - w:c0 + w], extent=ext, cmap="terrain",
                  vmin=float(L["dem"][r0 - w:r0 + w, c0 - w:c0 + w].min()),
                  vmax=float(L["dem"][r0 - w:r0 + w, c0 - w:c0 + w].min()) + 40)
        ys, xs = np.where(L["center"][r0 - w:r0 + w, c0 - w:c0 + w] > 0)
        ax.scatter(tr.c + (xs + c0 - w + 0.5) * 12.5, tr.f - (ys + r0 - w + 0.5) * 12.5,
                   c=L["upa"][ys + r0 - w, xs + c0 - w], s=4, cmap="plasma", vmin=3000, vmax=6200)
        # channel mask 等值线
        ax.contour(L["mask"][r0 - w:r0 + w, c0 - w:c0 + w],
                   levels=[0.5], extent=[ext[0], ext[1], ext[2], ext[3]], colors="cyan", linewidths=0.4)
        for rad, col in zip(BUFFERS, ["yellow", "orange", "red"]):
            ax.add_patch(plt.Circle((x, y), rad, fill=False, color=col, lw=1.0, ls="--"))
        ax.plot(x, y, "r*", ms=18, mec="k")
        nl = nearest_cell_xy(L["center"], tr, float(v["lon"]), float(v["lat"]), tf)
        ax.plot([x, nl["x"]], [y, nl["y"]], "k-", lw=1.2)
        if sid == "80704000":
            for r_, c_, lab_ in [(755, 628, "model raw"), (746, 628, "probe 5×5"),
                                 (746, 680, "S11 east band")]:
                px, py = 695514.84 + (c_ + 0.5) * 50, 2431397.62 + (1075 - r_ - 0.5) * 50
                ax.plot(px, py, "o", mfc="none", mec="k", ms=11)
                ax.annotate(lab_, (px, py), xytext=(6, 6), textcoords="offset points", fontsize=8)
        ax.set_title(f"{v['name']} {sid}\n站址距最近中心线 {nl['dist_m']:.0f} m", fontsize=11)
        ax.set_xlabel("Easting (EPSG:32648, m)")
        ax.set_ylabel("Northing (m)")
        ax.ticklabel_format(style="plain", useOffset=False)
    fig.suptitle("宁明/县城/那堪 站点空间定位审计（DEM 地形 + D8 中心线按 upa 着色 + 0.5/1/2 km 缓冲）")
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "station_geolocation_audit.png", dpi=130)
    plt.close(fig)
    # 图2：横断面与探针/主带水位
    fig, axes = plt.subplots(2, 2, figsize=(15, 9.5))
    for ax, sid in zip(axes.flat[:3], STATIONS):
        sub = [t for t in cross_rows if t[0] == sid and t[5] == "station_perpendicular"][0][2]
        ax.plot(sub["offset_m"], sub["dem_m"], "k-", lw=1.2, label="DEM (12.5 m)")
        ax.plot(sub["offset_m"], sub["bed_m"], "b-", lw=1.0, label="DEM 烧槽床面")
        ax.plot(sub["offset_m"], sub["dem_smooth_m"], "--", color="gray", lw=0.8, label="smooth DEM")
        ch = sub["channel_mask"] > 0
        if ch.any():
            ax.scatter(sub.loc[ch, "offset_m"], sub.loc[ch, "dem_m"], s=5, color="red",
                       label="channel_mask", zorder=5)
        ax.axvline(0, color="g", ls=":", lw=1)
        ax.set_title(f"{STATION_NAMES[sid]} {sid} 过站址断面（垂直河向，偏移 0 = 站址）")
        ax.set_xlabel("距站址偏移 (m)（沿垂直河向）")
        ax.set_ylabel("高程 (m)")
        ax.legend(fontsize=7, loc="best")
        ax.grid(alpha=0.3)
    ax = axes.flat[3]
    m = model["model_50m"]
    t = np.array(m["wse_ts_t"])
    probe = np.array(m["wse_ts_probe"], dtype=float)
    east = np.array(m["wse_ts_east"], dtype=float)
    ax.plot(t, probe, lw=1.2, label="探针 5×5 窗口最大 WSE（西带）")
    ax.plot(t, east, lw=1.2, label="S11 东侧主带 5×5 窗口最大 WSE")
    ax.set_xlabel("模型时刻 t (h，E2 t=0 为 7/1 00:00)")
    ax.set_ylabel("模型 WSE (m，模型基准)")
    ax.set_title("宁明 50 m 模型：同一河道两处断面水位（非支汊对照）")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    diff = east - probe
    ax.text(0.02, 0.97,
            f"east − probe: 中位 {np.nanmedian(diff):.2f} m\n范围 {np.nanmin(diff):.2f} ~ {np.nanmax(diff):.2f} m",
            transform=ax.transAxes, va="top", fontsize=8,
            bbox=dict(boxstyle="round", fc="white", alpha=0.8))
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "station_cross_section_comparison.png", dpi=130)
    plt.close(fig)

    # ---------- 5b) S11 “探针在支汊、Q≈304” 复核 ----------
    # S11 report §4: 宁明探针格 "位于一条 upa 4280 的支汊（Q≈304 m³/s），
    # 同一行 660–699 的主流过流 ≈3069"。复核：Qy 是北向分量，west 带（探针）
    # 河道走向为东西向，沿河通量应取 Qx 跨断面；Qy 跨行 746 的 304 是横向
    # （北向）分量，不是沿河流量。东/西两带是同一 D8 河道的两腿，D8 里程 ~5 km。
    i135 = int(np.argmin(np.abs(np.array(model["model_50m"]["wse_ts_t"]) - 135.0)))
    wd135 = asc_rows(sorted(RUN50.glob("res-*.wd"))[i135], list(range(746 - 12, 746 + 26)))
    wd135_conn = asc_rows(sorted(RUN50.glob("res-*.wd"))[i135], list(range(690, 801)))
    qx135 = asc_rows(sorted(RUN50.glob("res-*.wd"))[i135].with_suffix(".Qx"),
                     list(range(746 - 12, 746 + 26)))
    qy135 = asc_rows(sorted(RUN50.glob("res-*.wd"))[i135].with_suffix(".Qy"), [746])[0]
    wd_row_idx = {r: j for j, r in enumerate(range(746 - 12, 746 + 26))}
    side = {
        "s11_claim": "宁明探针在 upa 4280 的支汊（Q≈304 m3/s），主槽在同行 660-699 约 3069 m3/s",
        "t_h": 135.0,
        "west_leg_qx_cross_section_m3s": round(float(-qx135[:, 628].sum() * 50), 1),
        "west_leg_qy_row746_m3s": round(float(-qy135[624:633].sum() * 50), 1),
        "east_leg_qy_row746_m3s": round(float(-qy135[678:683].sum() * 50), 1),
        "east_leg_qx_col680_m3s": round(float(-qx135[:, 680].sum() * 50), 1),
        "east_leg_wide_660_699_m3s": round(float(-qy135[660:700].sum() * 50), 1),
        "qy_is_northward_component": "Qy 为北向分量；西带河道走向为东西向（D8 路径东→北→西）",
        "west_east_leg_same_d8_chainage_km": None,
        "channel_mask_wet_connectivity_t135": None,
        "interpretation": ("西带沿河通量（Qx 跨断面）≈3.05e3 m3/s，与东带（Qy 跨断面）≈3.07e3 m3/s 相同量级；"
                           "304 m3/s 是 Qy 北向分量（横穿河道的横向分量），不是支汊流量。"
                           "西/东两带属于同一条 upa≈4280 的主河道（同一河曲的回环两腿），"
                           "两者之间 D8 里程约 5 km，水位差 0.49 m（中位）是沿程坡降/相位差，"
                           "不是支汊 vs 主槽差。S11 '探针在支汊' 的诊断需更正为"
                           "'探针位于主河道西腿、站址距主槽 441 m'。"),
    }
    # D8 西腿→东腿里程：从西腿格(3454,2640)沿下游追踪到东腿格(3455,2670)所在附近（反向汇合）
    if "80704000" in d8_traces:
        path = d8_traces["80704000"]["path"]
        # 从东腿主格 (3455,2670) 向下游追踪，找到经过 (3454,2640) 的里程
        e_main = nearest_native_main(L, 107.225244, 22.120304, 4280.5)
        if e_main:
            epath, _ = d8_downstream(L, e_main[0], e_main[1], 3000)
            hit = next((c for rr, cc, u, c in epath if (rr, cc) == (3454, 2640)), None)
            if hit is not None:
                side["west_east_leg_same_d8_chainage_km"] = round(float(hit), 2)
    # 同一 wet 连通分量（t=135 模型）
    from scipy.ndimage import label as _label
    wsub = wd135_conn > 0.05
    lab_w, n_w = _label(wsub, structure=np.ones((3, 3), dtype=int))
    row_off = 746 - 690
    side["channel_mask_wet_connectivity_t135"] = dict(
        region_rows=[690, 800], n_components_region=int(n_w),
        probe_in_component=int(lab_w[row_off, 628]),
        east_in_component=int(lab_w[row_off, 680]),
        same_component=bool(lab_w[row_off, 628] == lab_w[row_off, 680]),
        region_wet_cells=int(wsub.sum()))
    out = {
        "station_sources": coord_sources.to_dict("records"),
        "stations": st_rows,
        "buffers": [{k: v for k, v in b.items() if k != "components"} for b in buf_rows],
        "buffer_components": comp_rows,
        "chainage": chainage,
        "model_50m": model,
        "model_station_cells": prows50,
        "probe_cells": probe_cells.to_dict("records"),
        "gf3": {},
        "s11_side_channel_claim_audit": side,
    }
    # GF-3 交叉证据：各站 2 km 内水体面积（8/6 vs 8/24）
    for name, path in [("water_0806", "GF3_8月6日水体_宁明县.shp"),
                       ("water_0824", "GF3_8月24日水体_宁明县.shp")]:
        fp = GF3_DIR / path
        if not fp.exists():
            continue
        g = gpd.read_file(fp).to_crs(32648)
        vals = {}
        for sid in STATIONS:
            v = sites["stations"][sid]
            x, y = tf.transform(float(v["lon"]), float(v["lat"]))
            p = Point(x, y)
            vals[sid] = {f"{r}m_km2": round(float(g.intersection(p.buffer(r)).area.sum() / 1e6), 4)
                         for r in BUFFERS}
            vals[sid]["min_dist_m"] = round(float(g.distance(p).min()), 1)
            vals[sid]["station_inside_water"] = bool(g.contains(p).any())
        out["gf3"][name] = vals
    # GRWL 2 km 宽度
    out["grwl_ip"] = {}
    for sid in STATIONS:
        v = sites["stations"][sid]
        x, y = tf.transform(float(v["lon"]), float(v["lat"]))
        if grwl is not None and len(grwl):
            cent = grwl.geometry.centroid
            d = np.hypot(cent.x - x, cent.y - y)
            m = d <= 2000
            out["grwl_ip"][sid] = dict(n=int(m.sum()),
                                       width_min=float(grwl.loc[m, "width_m"].min()),
                                       width_median=float(grwl.loc[m, "width_m"].median()),
                                       width_max=float(grwl.loc[m, "width_m"].max()),
                                       min_dist_m=float(d[m].min())) if m.any() else None
    # ---------- 证据等级（任务 D） ----------
    grade_rows = [
        dict(station_id="80704000", name="宁明",
             code_name_evidence="A", coord_evidence="A",
             remote_sensing_evidence="B", channel_topology_evidence="B",
             overall_grade="A-",
             basis="官方 ST_STBPRP_B 同码 + 公开'东安乡'地址；四处坐标一致；GF-3/GRWL/D8 为主河旁证；距主槽 422–461 m 为岸上站房"),
        dict(station_id="80704100", name="宁明县城",
             code_name_evidence="A", coord_evidence="A",
             remote_sensing_evidence="B", channel_topology_evidence="B",
             overall_grade="A-",
             basis="E2 7 月逐时表与旧 shp 坐标一致、紧邻主槽 23 m；公开'县城站'存在；不在 E1 8 月表"),
        dict(station_id="80703500", name="那堪",
             code_name_evidence="B", coord_evidence="B",
             remote_sensing_evidence="B", channel_topology_evidence="B",
             overall_grade="B",
             basis="E2 7 月表站码存在；config/E2 22.08333 与旧 shp 22.10 相差 1.85 km；无公开坐标"),
    ]
    grade_df = pd.DataFrame(grade_rows)
    grade_df.to_csv(OUT_DATA / "station_evidence_grades.csv", index=False, encoding="utf-8-sig")
    out["evidence_grades"] = grade_rows
    (OUT_DATA / "P24_01_station_geolocation.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # ---------- 7) manifest ----------
    outputs = [OUT_DATA / n for n in [
        "station_channel_assignment.csv", "station_cross_section_profiles.csv",
        "station_buffer_components.csv", "station_coordinate_sources.csv",
        "station_evidence_grades.csv", "station_cross_sections.gpkg",
        "station_network.gpkg", "P24_01_station_geolocation.json"]]
    outputs += [OUT_FIGURES / "station_geolocation_audit.png",
                OUT_FIGURES / "station_cross_section_comparison.png"]
    inputs = [CFG_SITES, DEM, DEM_SMOOTH, CH_MASK, CENTER, UPA, WIDTH, CORRIDOR,
              DEM_CHANNEL, Path(MERIT_DIR), MERIT_UPA, Path(SHAPEFILE_SITES),
              Path(GRWL_VEC), Path(GRWL_MASK), Path(E2_XLSX), Path(ATTR_CSV),
              RUN50 / "dem.asc", RUN50 / "stage_probes.json", RUN50 / "run.log"]
    write_manifest("scripts/plan24/24_02_station_geolocation.py", inputs, outputs,
                   OUT_DATA / "P24_01_station_geolocation.manifest.json",
                   extra={"note": "只读正式 DEM/河槽/模型；不修改配置、不重跑模型"})

    print("stations:")
    print(assign[["station_id", "name", "cfg_dem_m", "nearest_channel_dist_m",
                  "nearest_centerline_dist_m", "nearest_centerline_upa_km2"]].to_string(index=False))
    print("buffers:")
    print(buf_df[["station_id", "radius_m", "n_channel_cells", "n_components",
                  "nearest_channel_dist_m", "main_stem_dist_m", "tributary_dist_m",
                  "detached_same_order_dist_m"]].to_string(index=False))
    print("chainage:", json.dumps(chainage, ensure_ascii=False, indent=1))
    print("flike flux:")
    print(pd.DataFrame(model["model_50m"]["flux"]).to_string(index=False))
    print("probe rows:")
    print(pd.DataFrame(model["model_50m"]["rows"]).query("feature in ['probe_center','probe_window','east_center','east_window','raw_anchor']")[
        ["snapshot_t_h", "feature", "n_wet", "max_depth_m", "max_wse_m", "center_wse_m"]].to_string(index=False))
    print("S11 side-channel audit:", json.dumps(side, ensure_ascii=False, indent=1)[:800])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
