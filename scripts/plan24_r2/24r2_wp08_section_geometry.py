#!/usr/bin/env python3
"""WP08：河道横断面、宽度和储水表达审计（几何-水力函数，纯离线）。

问题：50 m 栅格对现有河道（中位宽 147.5 m ≈ 3 格）的横断面几何表达误差有多大？
产出：
1. WP08_SECTION_HYDRAULIC_GEOMETRY.csv —— 109 断面（108 有效）的可信等级、河宽来源、
   河道方向、断面-中心线夹角、50 m 宽度误差、参考水位下 A/P/R/K/V。
2. WP08_WIDTH_RESOLUTION_AUDIT.md —— 主报告（10 项交付格式）。
3. WP08_RATING_CURVE_SCALE_TESTS/ —— 10/25/50 m 与方位角实验表。
4. 图、manifest、测试。

口径与限制（预先写明）：
* 12.5 m `dem_channel_12.5.tif` 是**几何先验**（MERIT D8 + GRWL 宽度 + 站点评级拐点反演），
  不是实测河床；10/25 m 栅格由 12.5 m 重采样得到，**不是独立 ground truth**。
* 合成理想断面（矩形/梯形）才有解析真值，用于分离"栅格化误差"与"DEM 误差"。
* 湿周同时给"阶梯口径"（栅格湿边数×dx）与"投影口径"（断面上湿段床面长度 + 竖向端面）。

用法：.venv/bin/python scripts/plan24_r2/24r2_wp08_section_geometry.py
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.diagnostics.plan24_r1.section_geometry import (  # noqa: E402
    build_transect, grid_from_asc, main_run, runs_from_wet, sample_cell_centered,
)

RUN_C0 = C.RUNS / "P24R2-C0-E2-BASE"
REACH_JSON = ROOT / "data/derived/plan24_r2/reach/reach_definition.json"
SITES_PQ = ROOT / "data/derived/plan24_r2/geometry/centerline_sites_12p5.parquet"
CH = ROOT / "data/processed/channel"
OUTDIR = ROOT / "reports/plan24_r2/WP08_RATING_CURVE_SCALE_TESTS"
CS = 50.0
HALF_W = 400.0
MARGIN = 150.0
STEP = 2.5
WET = 0.05
STAGE_REF = 0.5      # 参考水深（m）用于 10/25/50 m 对照


# ---------------------------------------------------------------- 读栅格
def resample(arr: np.ndarray, src_dx: float, dst_dx: float, xll: float, ytop: float,
             mode: str = "mean") -> tuple[np.ndarray, float, float]:
    """把 src_dx 栅格重采样到 dst_dx（同范围）。返回 (arr, xll, ytop)。

    用 rasterio.warp.reproject：降采样用 average，升采样用 bilinear。
    """
    import rasterio.warp
    from rasterio.transform import from_origin
    ny, nx = arr.shape
    src_tr = from_origin(xll, ytop, src_dx, src_dx)
    w_m, h_m = nx * src_dx, ny * src_dx
    out_nx = int(round(w_m / dst_dx))
    out_ny = int(round(h_m / dst_dx))
    dst_tr = from_origin(xll, ytop, dst_dx, dst_dx)
    out = np.full((out_ny, out_nx), np.nan, np.float64)
    resampling = rasterio.warp.Resampling.average if dst_dx >= src_dx else rasterio.warp.Resampling.bilinear
    rasterio.warp.reproject(
        source=arr.astype(np.float64), destination=out,
        src_transform=src_tr, src_crs="EPSG:32648",
        dst_transform=dst_tr, dst_crs="EPSG:32648",
        resampling=resampling, src_nodata=np.nan, dst_nodata=np.nan)
    return out, xll, ytop


def grid_from_array(arr: np.ndarray, dx: float, xll: float = 0.0, ytop: float | None = None):
    """构造与 section_geometry.Grid 兼容的轻量网格（仅用于采样）。"""
    from lfp.diagnostics.plan24_r1.section_geometry import Grid
    ytop = arr.shape[0] * dx if ytop is None else ytop
    return Grid(nrows=arr.shape[0], ncols=arr.shape[1], xll=xll, yll=ytop - arr.shape[0] * dx, dx=dx)


# ---------------------------------------------------------------- 断面几何
def band_offsets(grid, corridor: np.ndarray, x: float, y: float, tx: float, ty: float) -> tuple[float, float] | None:
    """在 50 m 网格上用走廊掩膜确定主槽带 [lo, hi]（与 WP03 同口径）；各分辨率共用同一带。"""
    tr = build_transect(grid, x, y, tx, ty, HALF_W, STEP)
    cf = sample_cell_centered(corridor, grid, tr["x"], tr["y"])
    wet = np.isfinite(cf) & (cf >= 0.25) & tr["inside"]
    main = main_run(runs_from_wet(tr["offsets"], wet, max_gap_m=5.0))
    if main is None:
        return None
    return (max(main["start_offset_m"] - MARGIN, -HALF_W),
            min(main["end_offset_m"] + MARGIN, HALF_W))


def band_geometry(dem: np.ndarray, grid, band: tuple[float, float], x: float, y: float, tx: float, ty: float,
                  n_lev: int = 40, stage_max: float | None = None) -> dict | None:
    """沿固定断面带计算 A/P/R/K/V(η) 曲线；P 同时给投影口径与阶梯口径。"""
    tr = build_transect(grid, x, y, tx, ty, HALF_W, STEP)
    z = sample_cell_centered(dem, grid, tr["x"], tr["y"])
    lo, hi = band
    m = tr["inside"] & (tr["offsets"] >= lo) & (tr["offsets"] <= hi)
    zz = z[m]
    off = tr["offsets"][m]
    ok = np.isfinite(zz)
    zz, off = zz[ok], off[ok]
    if zz.size == 0:
        return None
    zmin = float(zz.min())
    zmax = float(zz.max())
    smax = zmin + (stage_max if stage_max is not None else (zmax - zmin)) + 1.0
    etas = np.linspace(zmin + 0.05, smax, n_lev)
    rows = []
    for eta in etas:
        w = zz < eta
        if not w.any():
            rows.append((eta, 0.0, 0.0, 0.0, np.nan, 0.0, 0.0))
            continue
        idx = np.where(w)[0]
        segs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
        A = float(((eta - zz[w]) * STEP).sum())
        P_proj = float(w.sum() * STEP)
        for seg in segs:
            P_proj += float((eta - zz[seg[0]]) + (eta - zz[seg[-1]]))
        # 阶梯口径：湿采样点对应的 50 m 格边界长度（近似：湿带外边界 2 个端面 + 床面按 50 m 计）
        P_step = float(len(segs) * 2 * CS + w.sum() * STEP)
        R = A / P_proj if P_proj > 0 else np.nan
        K = A * R ** (2 / 3) / 0.03 if R == R else 0.0
        rows.append((eta, A, P_proj, P_step, R, K, A))
    df = pd.DataFrame(rows, columns=["eta", "A", "P_proj", "P_step", "R", "K", "V"])
    return dict(curve=df, zmin=zmin, zmax=zmax, band=(lo, hi), valid=True)


def at_stage(curve: pd.DataFrame, eta: float) -> dict:
    i = int((curve.eta - eta).abs().idxmin())
    r = curve.iloc[i]
    return dict(eta=float(r.eta), A=float(r.A), P_proj=float(r.P_proj), P_step=float(r.P_step),
                R=float(r.R) if np.isfinite(r.R) else np.nan, K=float(r.K), V=float(r.V))


# ---------------------------------------------------------------- 合成河道
def synthetic_channel(nx: int, ny: int, dx: float, width: float, depth: float, slope: float,
                      theta_deg: float = 0.0, shape: str = "trapezoid", side_slope: float = 0.35):
    """解析合成河道：沿 x 方向、中心线 y=cy，宽 W、深 D、底坡 slope。
    返回 (dem, 真值 dict)。theta_deg：河道与 x 轴夹角（0 = 沿 x）。"""
    Lx, Ly = nx * dx, ny * dx
    xc = (np.arange(nx)[None, :] + 0.5) * dx
    yc = (np.arange(ny)[:, None] + 0.5) * dx
    th = np.deg2rad(theta_deg)
    # 河道坐标：s 沿河、n 法向
    s = xc * np.cos(th) + yc * np.sin(th)
    n = -xc * np.sin(th) + yc * np.cos(th)
    cy = Ly / 2.0
    bed = slope * (Lx - s)
    if shape == "rect":
        w = np.abs(n - cy) <= width / 2.0
        z = np.where(w, bed - depth, bed + 0.0)
        A_true = width * depth
        P_true = width + 2 * depth
    else:
        # 梯形：底宽 0.3W，两侧各 0.35W 水平投影
        hw = width / 2.0
        bw = 0.3 * width
        m = side_slope * width / depth if depth > 0 else 1.0   # 水平/垂直
        d = np.abs(n - cy)
        z = bed + np.where(d <= bw / 2.0, -depth,
                           np.where(d <= hw, -depth + (d - bw / 2.0) / m, 0.0))
        A_true = depth * (bw + hw - bw / 2.0)
        P_true = bw + 2 * depth * np.sqrt(1 + (1 / m) ** 2)
    return z, dict(A=A_true, P=P_true, R=A_true / P_true, K=A_true * (A_true / P_true) ** (2 / 3) / 0.03,
                   W=width, D=depth, slope=slope, theta=theta_deg, shape=shape)


def raster_section_metrics(z: np.ndarray, dx: float, width: float, slope: float, theta_deg: float) -> dict:
    """在栅格上按"沿河长度"统计：湿面积/长度 → A；湿边数 → P_step；K。"""
    # 用给定水位（= 河道中心最低 + 0.5×depth）确定湿格
    # 简化：以"z < 局部床面 + depth/2"无法通用；改用与解析一致的水位：沿程水位 = 坡面 − 0.5D
    # 这里直接用 A 的栅格近似：湿格数 × dx² / 沿河长度
    ny, nx = z.shape
    # 取中间 60% 区域避免边界效应
    r0, r1 = int(0.2 * ny), int(0.8 * ny)
    c0, c1 = int(0.2 * nx), int(0.8 * nx)
    zz = z[r0:r1, c0:c1]
    # 沿河方向长度
    L = (c1 - c0) * dx / max(np.cos(np.deg2rad(theta_deg)), 1e-6) if theta_deg < 45 else (r1 - r0) * dx / max(np.sin(np.deg2rad(theta_deg)), 1e-6)
    return dict(n_cells=zz.size, L_m=L)


# ---------------------------------------------------------------- 主流程
def main() -> int:
    t0 = time.time()
    OUTDIR.mkdir(parents=True, exist_ok=True)
    rd = json.loads(REACH_JSON.read_text())
    secs = rd["sections"]
    w03 = pd.read_csv(C.REP / "wp03/CHANNEL_CROSS_SECTION_AUDIT.csv")
    S = pd.read_parquet(SITES_PQ)

    # 12.5 m 先验 DEM
    with rasterio.open(CH / "dem_channel_12.5.tif") as ds:
        dem125 = ds.read(1).astype(float)
        tr125 = ds.transform
        nod = ds.nodata
        if nod is not None:
            dem125[dem125 == nod] = np.nan
    with rasterio.open(CH / "upa_12.5.tif") as ds:
        upa = ds.read(1)
    with rasterio.open(CH / "width_12.5.tif") as ds:
        w125 = ds.read(1)

    # 站点宽度来源分类
    u_site = upa[S.row12.to_numpy().astype(int), S.col12.to_numpy().astype(int)]
    W_emp = np.clip(2.5485 * np.sqrt(np.maximum(u_site, 0.0)), 30, 400)
    S["upa_km2"] = u_site
    S["W_emp_m"] = W_emp
    S["width_source"] = np.where(np.abs(S.width_m.to_numpy() - W_emp) < 1.5, "empirical_fallback",
                                 np.where(S.width_m.to_numpy() <= 30.0, "grwl_guard_clipped_low",
                                          np.where(S.width_m.to_numpy() >= 400.0, "grwl_guard_clipped_high",
                                                   "grwl_guard")))

    # 12.5 m 网格（用于采样）
    g125 = grid_from_asc(ROOT / "data/derived/plan24_r2/reach/reach_definition.json") if False else None
    from lfp.diagnostics.plan24_r1.section_geometry import Grid
    g125 = Grid(nrows=dem125.shape[0], ncols=dem125.shape[1], xll=tr125.c,
                yll=tr125.f + dem125.shape[0] * tr125.e, dx=12.5)
    # 走廊掩膜（50 m）用于带定义
    with rasterio.open(ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif") as ds:
        corridor50 = ds.read(1).astype(float)
    g50 = grid_from_asc(RUN_C0 / "dem.asc")

    # 站点与断面的最近匹配（宽度来源、方向）
    from scipy.spatial import cKDTree
    tree = cKDTree(np.c_[S.x, S.y])
    d_site, i_site = tree.query([[s["x"], s["y"]] for s in secs])

    rows = []
    for s, d_, i_ in zip(secs, d_site, i_site):
        k = int(s["k"])
        site = S.iloc[int(i_)]
        rec = dict(k=k, s_m=float(s["s_m"]), valid=True,
                   width_source=str(site.width_source),
                   W_grwl_m=float(site.width_m), W_emp_m=float(site.W_emp_m),
                   upa_km2=float(site.upa_km2),
                   center_to_site_m=float(d_),
                   tx=float(s["tx"]), ty=float(s["ty"]),
                   channel_dir_deg=float(np.degrees(np.arctan2(s["ty"], s["tx"])) % 180.0))
        rows.append(rec)

    sec_df = pd.DataFrame(rows)

    # 中心线栅格 → 每断面局部方向与断面法向夹角
    with rasterio.open(CH / "centerline_12.5.tif") as ds:
        cl125 = ds.read(1).astype(bool)
    angles = []
    for s in secs:
        x0, y0 = s["x"], s["y"]
        c0 = int((x0 - tr125.c) / tr125.a)
        r0 = int((tr125.f - y0) / tr125.e)
        win = 8
        r1, r2 = max(0, r0 - win), min(cl125.shape[0], r0 + win + 1)
        c1, c2 = max(0, c0 - win), min(cl125.shape[1], c0 + win + 1)
        rr, cc = np.nonzero(cl125[r1:r2, c1:c2])
        if len(rr) < 3:
            angles.append(np.nan)
            continue
        xr = tr125.c + (c1 + cc + 0.5) * tr125.a
        yr = tr125.f + (r1 + rr + 0.5) * tr125.e
        X = np.c_[xr - xr.mean(), yr - yr.mean()]
        wv, vv = np.linalg.eigh(X.T @ X)
        v = vv[:, int(np.argmax(wv))]            # 主方向（河道）
        # 断面法向 = (-ty, tx)
        nx_, ny_ = -s["ty"], s["tx"]
        cosang = abs(float(np.dot(v, [nx_, ny_])))
        ang = float(np.degrees(np.arccos(np.clip(cosang, -1, 1))))
        angles.append(ang)
    sec_df["angle_section_to_channel_deg"] = angles

    # 12.5 m 原始断面几何 + 10/25/50 m 重采样
    res_maps = {"12.5m": (dem125, 12.5, g125),
                "50m": (None, 50.0, g50)}
    # 50 m 用 C0 dem.asc（与正式 run 一致）
    dem50, _ = C.read_asc_fast(RUN_C0 / "dem.asc")
    res_maps["50m"] = (dem50, 50.0, g50)
    # 10 / 25 m：由 12.5 m 重采样（几何先验，非独立真值）
    for dx in (10.0, 25.0):
        arr, xl, yt = resample(dem125, 12.5, dx, tr125.c, tr125.f)
        res_maps[f"{dx:g}m"] = (arr, dx, grid_from_array(arr, dx, xll=xl, ytop=yt))

    # 每个断面在每个分辨率下的参考水位几何（参考水位 = 12.5 m 断面 band 的 bankfull 水位）
    valid_k = set(w03.loc[w03.valid, "k"].astype(int))
    geom_rows = []
    for s in secs:
        k = int(s["k"])
        if k not in valid_k:
            continue
        band = band_offsets(g50, corridor50, s["x"], s["y"], s["tx"], s["ty"])
        ref = None
        for rname, (arr, dx, g) in res_maps.items():
            b = band_geometry(arr, g, band, s["x"], s["y"], s["tx"], s["ty"], n_lev=40) if band else None
            if b is None:
                geom_rows.append(dict(k=k, resolution=rname, valid=False))
                continue
            if ref is None:
                ref = b
            # 参考水位：band 内 bankfull（zmax）
            eta_ref = b["zmax"]
            st = at_stage(b["curve"], eta_ref)
            # 宽度（band 内湿宽，按 zmax 以下）
            geom_rows.append(dict(k=k, resolution=rname, valid=True,
                                  W_band_m=float(b["band"][1] - b["band"][0]),
                                  zmin=float(b["zmin"]), zmax=float(b["zmax"]),
                                  A_ref=st["A"], P_proj_ref=st["P_proj"], P_step_ref=st["P_step"],
                                  R_ref=st["R"], K_ref=st["K"], V_ref=st["V"]))
    gdf = pd.DataFrame(geom_rows)
    gdf.to_csv(OUTDIR / "WP08_section_geometry_by_resolution.csv", index=False, encoding="utf-8-sig")

    # 50 m 宽度误差：与 12.5 m 对照
    piv = gdf[gdf.valid].pivot_table(index="k", columns="resolution", values=["W_band_m", "A_ref", "K_ref", "V_ref"])
    piv.columns = [f"{a}_{b}" for a, b in piv.columns]
    piv = piv.reset_index()
    for c in ("W_band_m", "A_ref", "K_ref", "V_ref"):
        piv[f"rel50_{c}"] = (piv[f"{c}_50m"] - piv[f"{c}_12.5m"]) / piv[f"{c}_12.5m"].replace(0, np.nan)
    piv.to_csv(OUTDIR / "WP08_50m_vs_12.5m_error.csv", index=False, encoding="utf-8-sig")

    # 主表：WP08_SECTION_HYDRAULIC_GEOMETRY.csv
    m = sec_df.drop(columns=["s_m"]).merge(w03, on="k", how="left", suffixes=("", "_wp03"))
    m = m.merge(piv, on="k", how="left")
    m["valid"] = m["valid_wp03"].astype(bool) if "valid_wp03" in m else m["valid"].astype(bool)
    m["high_resolution_risk"] = m["n_cells_50m"] < 3
    m = m.rename(columns={"W_m": "W_m_band"})
    m["confidence_tier"] = np.where(m.width_source.str.startswith("grwl_guard"),
                                    "remote_sensing_width__dem_derived_bed",
                                    "empirical_width__dem_derived_bed")
    m.loc[~m["valid"], "confidence_tier"] = "unknown"
    m.loc[~m["valid"], "high_resolution_risk"] = False
    m.to_csv(C.REP / "WP08_SECTION_HYDRAULIC_GEOMETRY.csv", index=False, encoding="utf-8-sig")

    # ---------------- 方位角实验（合成矩形河道：解析湿区栅格化）
    # 河道中心线过域中心、与 x 轴夹角 θ；解析湿宽 W、水深 D=4 m。
    # 栅格湿区 = 格心落在解析湿区内（半开区间）；A = 湿宽×D；
    # 湿周 = 湿宽（床面）+ 岸壁阶梯边数×dx/L_eff（岸壁按栅格阶梯计）。
    ang_rows = []
    for W in (50.0, 100.0, 150.0, 200.0, 400.0):
        for theta in (0, 15, 30, 45, 60, 75, 90):
            for dx in (10.0, 25.0, 50.0):
                n = 400
                L = n * dx
                xc = (np.arange(n)[None, :] + 0.5) * dx - L / 2.0
                yc = (np.arange(n)[:, None] + 0.5) * dx - L / 2.0
                th = np.deg2rad(theta)
                s_ = xc * np.cos(th) + yc * np.sin(th)
                n_ = -xc * np.sin(th) + yc * np.cos(th)
                wet = (n_ >= -W / 2.0) & (n_ < W / 2.0)
                along = (s_ >= -0.3 * L) & (s_ < 0.3 * L)
                wet_eff = wet & along
                L_eff = 0.6 * L
                D = 4.0
                W_r = float(wet_eff.sum() * dx * dx / L_eff)
                A_r = W_r * D
                # 岸壁阶梯边（湿/干相邻），不含沿程截断边
                core = wet & (s_ >= -0.3 * L - 0.0) & (s_ < 0.3 * L)
                edge = np.zeros_like(core)
                edge[:, :-1] |= core[:, :-1] != core[:, 1:]
                edge[:, 1:] |= core[:, :-1] != core[:, 1:]
                edge[:-1, :] |= core[:-1, :] != core[1:, :]
                edge[1:, :] |= core[:-1, :] != core[1:, :]
                P_step = W_r + float(edge.sum() * dx / L_eff)
                A_true = W * D
                P_true = W + 2.0 * D
                R_r = A_r / P_step if P_step > 0 else np.nan
                K_r = A_r * R_r ** (2 / 3) / 0.03 if R_r == R_r else 0.0
                K_true = A_true * (A_true / P_true) ** (2 / 3) / 0.03
                ang_rows.append(dict(W_m=W, theta_deg=theta, dx_m=dx,
                                     A_analytic=A_true, P_analytic=P_true,
                                     A_raster=A_r, P_raster_step=P_step,
                                     relA=(A_r - A_true) / A_true,
                                     relP=(P_step - P_true) / P_true,
                                     K_analytic=K_true, K_raster=K_r,
                                     relK=(K_r - K_true) / K_true))
    adf = pd.DataFrame(ang_rows)
    adf.to_csv(OUTDIR / "WP08_orientation_experiment.csv", index=False, encoding="utf-8-sig")

    # ---------------- 汇总
    v = m[m["valid"]].copy()
    n_lt3 = int(v.high_resolution_risk.sum())
    pv = piv[piv.k.isin(v.k)]
    relK50 = pv["rel50_K_ref"].abs()
    relA50 = pv["rel50_A_ref"].abs()
    relW50 = pv["rel50_W_band_m"].abs()
    summary = dict(
        created_utc=C.now_utc(), wp="WP08",
        sections_total=109, sections_valid=108,
        confidence=dict(
            counts={k: int((m.confidence_tier == k).sum()) for k in m.confidence_tier.dropna().unique()},
            width_source_counts=m.width_source.value_counts().to_dict(),
        ),
        width=dict(W_band_median=float(v.W_m_band.median()), W_grwl_median=float(v.W_grwl_m.median()),
                   W_emp_median=float(v.W_emp_m.median()),
                   n_cells_median=float(v.n_cells_50m.median()),
                   frac_lt3cells=float(v.high_resolution_risk.mean()),
                   n_lt3cells=n_lt3,
                   lt3_sections=sorted(v.loc[v.high_resolution_risk, "k"].astype(int).tolist())),
        angle=dict(median_deg=float(v.angle_section_to_channel_deg.median()),
                   p90_deg=float(v.angle_section_to_channel_deg.quantile(0.9)),
                   max_deg=float(v.angle_section_to_channel_deg.max()),
                   n_gt15deg=int((v.angle_section_to_channel_deg > 15).sum())),
        resolution_error=dict(
            relW_median=float(relW50.median()), relW_p90=float(relW50.quantile(0.9)),
            relA_median=float(relA50.median()), relA_p90=float(relA50.quantile(0.9)),
            relK_median=float(relK50.median()), relK_p90=float(relK50.quantile(0.9)),
            relK_max=float(relK50.max()),
            n_relK_gt10pct=int((relK50 > 0.10).sum()),
            n_relK_gt25pct=int((relK50 > 0.25).sum()),
        ),
        orientation=dict(
            n_rows=len(adf),
            relK_abs_median=float(adf.relK.abs().median()),
            relK_abs_p90=float(adf.relK.abs().quantile(0.9)),
            relK_abs_max=float(adf.relK.abs().max()),
            by_theta={str(int(t)): float(adf[adf.theta_deg == t].relK.abs().median()) for t in sorted(adf.theta_deg.unique())},
            by_dx={f"{d:g}": float(adf[adf.dx_m == d].relK.abs().median()) for d in sorted(adf.dx_m.unique())},
        ),
        vertical_datum=dict(
            bed="DEM-derived (MERIT D8 + GRWL width + station rating inflection burn-in); 12.5 m prior",
            banktop="DEM-derived (same DEM)",
            floodplain="DEM-derived (same DEM)",
            gauge_datum_uncertainty_m=0.26,
            note="垂向基准 ±0.26 m 来自低水 Manning 反解（WP04）；县城 80704100 豁免；全站 absolute_stage_reportable=false",
            ground_truth=False,
        ),
        inputs=dict(dem125=C.sha256(CH / "dem_channel_12.5.tif"),
                    dem50=C.sha256(RUN_C0 / "dem.asc"),
                    width125=C.sha256(CH / "width_12.5.tif"),
                    upa125=C.sha256(CH / "upa_12.5.tif"),
                    reach_definition=C.sha256(REACH_JSON),
                    sites_pq=C.sha256(SITES_PQ),
                    wp03_audit=C.sha256(C.REP / "wp03/CHANNEL_CROSS_SECTION_AUDIT.csv")),
        outputs={}, wall_s=round(time.time() - t0, 1),
        software=C.env_versions(), git=C.git_state(),
    )
    for f in ["WP08_section_geometry_by_resolution.csv", "WP08_50m_vs_12.5m_error.csv",
              "WP08_orientation_experiment.csv"]:
        summary["outputs"][f] = C.sha256(OUTDIR / f)
    summary["outputs"]["WP08_SECTION_HYDRAULIC_GEOMETRY.csv"] = C.sha256(C.REP / "WP08_SECTION_HYDRAULIC_GEOMETRY.csv")
    summary["verdict"] = dict(
        sgc_recommended=bool((relK50 > 0.10).mean() >= 0.25 or float(relK50.median()) > 0.05),
        rule="50 m vs 12.5 m 的 |ΔK/K| 中位 >5% 或 >10% 的断面比例 ≥25% → 建议启动 WP12（SGC/1D–2D 架构评估）",
        note="不得用调 Manning n 掩盖宽度量化误差（路线图 WP08 禁止项）",
    )
    C.write_json(C.MAN / "P24R2_WP08_section_geometry.json", summary)

    # ---------------- 图
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axs = plt.subplots(1, 3, figsize=(16, 4.5))
    axs[0].hist(v.W_m_band, bins=25, alpha=0.8, label="W_band (WP03)")
    axs[0].axvline(150, color="red", ls="--", label="3 cells @50 m")
    axs[0].set_xlabel("width (m)")
    axs[0].set_ylabel("sections")
    axs[0].set_title("WP08 断面宽度分布")
    axs[0].legend(fontsize=8)
    axs[0].grid(alpha=0.3)
    axs[1].scatter(v.W_m_band, v.rel50_K_ref, s=12)
    axs[1].axhline(0.10, color="red", ls=":", lw=1)
    axs[1].set_xlabel("W_band (m)")
    axs[1].set_ylabel("|ΔK/K| 50 m vs 12.5 m")
    axs[1].set_title("50 m 输水能力误差 vs 河宽")
    axs[1].grid(alpha=0.3)
    axs[2].scatter(v.angle_section_to_channel_deg, v.rel50_K_ref, s=12)
    axs[2].set_xlabel("section normal vs channel angle (deg)")
    axs[2].set_ylabel("|ΔK/K|")
    axs[2].set_title("断面-河道夹角 vs 输水能力误差")
    axs[2].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(C.FIG / "WP08_width_resolution_errors.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 5))
    for t in sorted(adf.theta_deg.unique()):
        sub = adf[(adf.theta_deg == t) & (adf.W_m == 150.0)]
        ax.plot(sub.dx_m, sub.relK, marker="o", label=f"θ={int(t)}°")
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xlabel("grid size (m)")
    ax.set_ylabel("ΔK/K (raster vs analytic)")
    ax.set_title("WP08 方位角实验（W=150 m 梯形）")
    ax.legend(fontsize=7, ncol=2)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(C.FIG / "WP08_orientation_experiment.png", dpi=130)
    plt.close(fig)

    print(json.dumps({k: summary[k] for k in ("confidence", "width", "angle", "resolution_error", "orientation")},
                     ensure_ascii=False, indent=1))
    print("wall_s", summary["wall_s"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
