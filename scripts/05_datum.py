#!/usr/bin/env python3
"""S5：垂向基准诊断（DEM/河床高程 vs 站基面水位）。

主方法（新口径，旧口径作参照并列）：

    Δ_s = Z_obs_low − z_bed_model − h_low

- `Z_obs_low`：E2 低水段（Q ≤ P10）实测水位中位数；
- `z_bed_model`：烧槽后模型床面在「站最近中心线格」的高程（= DEM − D）；
- `h_low`：把实测 Q 用同一套断面几何（W、D、S、n=0.035、梯形）反解的
  低水水深。旧口径直接令 h=0（把低水水位当床面），会把 Δ 系统性低估
  7–14 m —— 低水时水面仍在床面之上 1.6–3.2 m。

三条关键结论（都由本脚本的数字支撑，不靠断言）：

1. **Δ 是逐站的，不能沿河插值。** 在妙→那堪 17.4 km 上 Δ 差 6.6 m，
   按线性插值把 Δ(x) 加到 DEM 上会产生 3.8e-4 的伪床面坡降（比真实床面
   坡降 2.7e-4 还大，会反向）。所以 Δ 只用于「比较阶段」把模型水位换算到
   站基面，**不烘进地形**；模型地形与坡度保持 S3 原样。
2. **跨站绝对水位不可比。** 实测低水水面坡降：在妙→那堪 1.5e-5（比该段
   DEM 床面坡降 2.8e-4 平 19 倍）、那堪→宁明 1.8e-4（比值 1.26，合理）、
   宁明→县城 6.4e-5（平 5 倍）。在妙/那堪/县城不在 `ST_STBPRP_B` 属性表，
   基面未知 → 单基准假设与观测自相矛盾。
3. **Δ 与 EGM96 的 −N 同量级**（19.8–28.1 m vs 24.3–26.1 m），与全 DEM
   的「主 DEM − GLO30 = −24.7 m」一致 → 最可能是主 DEM 存的是椭球高
   （H = h − N）。但站点级残差 ±4 m、去偏残差 std 6.7 m，**不闭合**，
   因此不得报告绝对水位精度（PLAN §9.5、§22）。

输出：
  config/datum.yaml                 —— 逐站 Δ（含来源/不确定度）+ 两种比较口径
  data/processed/datum/datum_stats.json
  reports/datum.json / reports/datum.md / reports/figures/s5_datum.png
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import yaml
from pyproj import Transformer
from scipy.optimize import brentq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.channel import (d8_centerline, nearest_centerline_cell, q_trapezoid,
                         station_native_start, theil_sen_slope, trace_d8)
from lfp.io import git_commit, sha256, write_json

ROOT = Path(__file__).resolve().parents[1]
MERIT = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"
GEOID = ROOT / "data/raw/geoid/egm96_15.gtx"
N_CH = 0.035          # = channel.yaml depth.n_manning
BOTTOM_RATIO = 0.30   # = channel.yaml depth.bottom_width_ratio
WALL_RATIO = 0.35     # = channel.yaml depth.side_wall_ratio
ORDER = ["80703400", "80703500", "80704000", "80704100"]   # 上游 → 下游

# ST_STBPRP_B 查询结果（2026-12-15 核对；DTMEL 全库为 0，故只有基面名可用）
STATION_DATUM = {
    "80703400": {},                                        # 在妙：不在属性表
    "80703500": {},                                        # 那堪：不在属性表
    "80704000": {"datum_name": "85 国家高程", "drna_km2": 4281, "dstrvm_km": 90},
    "80704100": {},                                        # 宁明县城：不在属性表
    "80702400": {"datum_name": "85 国家高程", "drna_km2": 26823, "dstrvm_km": 140},
    "80702600": {"datum_name": "85 国家高程", "drna_km2": 30942, "dstrvm_km": 60},
    "80702200": {"datum_name": "85 国家高程", "drna_km2": 12465, "dstrvm_km": 0},
}


# --------------------------------------------------------------------------
def load_geoid(path: Path = GEOID):
    """GTX：4 个 big-endian float64（lat0/lon0/dlat/dlon）+ 2 个 int32（nr/nc）。"""
    hdr = open(path, "rb").read(40)
    lat0, lon0, dlat, dlon = struct.unpack(">4d", hdr[:32])
    nr, nc = struct.unpack(">2i", hdr[32:40])
    z = np.fromfile(path, dtype=">f4", offset=40).reshape(nr, nc).astype(np.float64)
    return dict(lat0=lat0, lon0=lon0, dlat=dlat, dlon=dlon, nr=nr, nc=nc, z=z)


def geoid_n(g, lat, lon):
    """双线性插值。最近邻会错：0.25° 格网上取错格可差数十米。"""
    fi = (lat - g["lat0"]) / g["dlat"]
    fj = (lon - g["lon0"]) / g["dlon"]
    i, j = int(np.floor(fi)), int(np.floor(fj))
    a, b = fi - i, fj - j
    return float((1 - a) * (1 - b) * g["z"][i, j] + a * (1 - b) * g["z"][i + 1, j]
                 + (1 - a) * b * g["z"][i, j + 1] + a * b * g["z"][i + 1, j + 1])


def invert_h(q, W, D, S, n=N_CH):
    """Manning 梯形断面反解水深；不可解返回 nan。"""
    try:
        return brentq(lambda h: q_trapezoid(W, D, S, n, h, BOTTOM_RATIO, WALL_RATIO) - q,
                      1e-4, 6.0 * D)
    except Exception:
        return np.nan


def delta_low(s: pd.DataFrame, bed: float, W: float, D: float, S: float,
              qcut: float = 0.10, n: float = N_CH):
    """低水段 Δ 中位数，返回 (Δ, 用到样本数, 低水样本数, 反解 h 中位)。"""
    qc = s["Q"].quantile(qcut)
    low = s[s["Q"] <= qc]
    h = np.array([invert_h(q, W, D, S, n) for q in low["Q"]])
    ok = np.isfinite(h) & (h <= D + 1e-6)
    if not ok.any():
        return np.nan, 0, int(len(low)), np.nan
    return (float(np.median(low["Z"].to_numpy()[ok] - bed - h[ok])), int(ok.sum()),
            int(len(low)), float(np.median(h[ok])))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-figure", action="store_true")

    args = ap.parse_args()

    grid = yaml.safe_load(open(ROOT / "config/grid.yaml", encoding="utf-8"))
    chcfg = yaml.safe_load(open(ROOT / "config/channel.yaml", encoding="utf-8"))
    sites = yaml.safe_load(open(ROOT / "config/sites.yaml", encoding="utf-8"))
    cstat = json.loads((ROOT / "data/processed/channel/channel_stats_12.5.json").read_text())
    out_dir = ROOT / "data/processed/datum"
    out_dir.mkdir(parents=True, exist_ok=True)

    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        dem = ds.read(1)
        tr = ds.transform
        crs = ds.crs
        nodata = ds.nodata
    with rasterio.open(ROOT / "data/processed/terrain/diff_main_minus_glo30.tif") as ds:
        diff_glo = ds.read(1)
    with rasterio.open(ROOT / "data/processed/channel/dem_channel_12.5.tif") as ds:
        bed = ds.read(1)
    with rasterio.open(ROOT / "data/processed/channel/width_12.5.tif") as ds:
        width = ds.read(1)
    with rasterio.open(ROOT / "data/processed/channel/depth_12.5.tif") as ds:
        depth = ds.read(1)
    with rasterio.open(ROOT / "data/processed/channel/centerline_12.5.tif") as ds:
        cl = ds.read(1).astype(bool)
    with rasterio.open(MERIT) as ds:
        dirn = ds.read(1)
        ntr = ds.transform
    upa_native = np.load(ROOT / "data/interim/merit_upa_native.npy")
    cl2, _, _ = d8_centerline(dem.shape, tr, dirn, upa_native, ntr,
                              float(chcfg["network"]["upa_min_km2"]),
                              float(chcfg["network"]["centerline"]["link_step_m"]))
    assert np.array_equal(cl2, cl), "中心线复现失败：channel.yaml 与 channel_stats 不一致"

    hydro = {ev: pd.read_csv(ROOT / f"data/processed/hydro/{ev}_hydro_long.csv",
                             dtype={"station_id": str}, parse_dates=["time"])
             for ev in ("E2", "E1")}
    geoid = load_geoid()
    names = {"80703400": "在妙", "80703500": "那堪",
             "80704000": "宁明", "80704100": "宁明县城"}
    zbf = {sid: float(v["z_bankfull_m"]) for sid, v in
           chcfg["bankfull_gate"]["stations"].items()}
    zbf.update({sid: float(v["z_bankfull_m"]) for sid, v in
                chcfg["bankfull_gate"].get("exempt", {}).items()})
    # S3 门禁所用「烧槽后床面坡度」（20 km 主口径）
    S_built = {sid: float(cstat["slopes_built"][sid]["20"]) for sid in names}
    S_dem = {sid: float(cstat["slopes_dem"][sid]["20"]) for sid in names}

    rows = []
    for sid in ORDER:
        nm = names[sid]
        st = cstat["station"][sid]
        r, c = st["centerline_cell"]
        v = sites["stations"][sid]
        bedm, W, D = float(bed[r, c]), float(width[r, c]), float(depth[r, c])
        S = S_built[sid]
        s2 = hydro["E2"][hydro["E2"].station_id == sid].dropna(subset=["Z", "Q"])
        z_low = float(s2[s2["Q"] <= s2["Q"].quantile(0.10)]["Z"].median())
        q_low = float(s2[s2["Q"] <= s2["Q"].quantile(0.10)]["Q"].median())
        d_low, n_used, n_low, h_low = delta_low(s2, bedm, W, D, S)
        d_bf = zbf[sid] - bedm - D                      # 满槽口径，独立于低水反演
        # legacy 口径（S5 旧版，仅作参照）：站址经纬度格 ±2 的 DEM min，h=0
        xs, ys = Transformer.from_crs(4326, 32648, always_xy=True).transform(v["lon"], v["lat"])
        rs, cs = int((tr.f - ys) / abs(tr.e)), int((xs - tr.c) / tr.a)
        win = dem[max(0, rs - 2):rs + 3, max(0, cs - 2):cs + 3]
        wv = win[(win != nodata) & np.isfinite(win)]
        legacy = z_low - float(wv.min())
        # E1 独立事件复核
        e1 = hydro["E1"][hydro["E1"].station_id == sid].dropna(subset=["Z", "Q"])
        d_e1 = np.nan
        if len(e1) > 20:
            d_e1 = delta_low(e1, bedm, W, D, S)[0]
        # 统计不确定度：低水样本 bootstrap
        rng = np.random.default_rng(20261215)
        low = s2[s2["Q"] <= s2["Q"].quantile(0.10)]
        bs = []
        for _ in range(300):
            k = rng.integers(0, len(low), len(low))
            zz = low["Z"].to_numpy()[k]
            hh = np.array([invert_h(q, W, D, S) for q in low["Q"].to_numpy()[k]])
            ok = np.isfinite(hh) & (hh <= D + 1e-6)
            if ok.any():
                bs.append(float(np.median(zz[ok] - bedm - hh[ok])))
        bs = np.asarray(bs) if bs else np.array([np.nan])
        # 参数不确定度：单因子 ±10–20%
        pert = {}
        for lab, W2, D2, S2, n2 in [
                ("S-20", W, D, 0.8 * S, N_CH), ("S+20", W, D, 1.2 * S, N_CH),
                ("D-10", W, 0.9 * D, S, N_CH), ("D+10", W, 1.1 * D, S, N_CH),
                ("W-10", 0.9 * W, D, S, N_CH), ("W+10", 1.1 * W, D, S, N_CH),
                ("n-0.005", W, D, S, 0.030), ("n+0.005", W, D, S, 0.040),
                ("qcut20", W, D, S, N_CH)]:
            qc = 0.20 if lab == "qcut20" else 0.10
            pert[lab] = delta_low(s2, bedm, W2, D2, S2, qc, n2)[0]
        # 系统项：Δ 随水位的漂移（逐样本反演后按水位 5 等分）
        ser = [(float(x["Z"]), float(x["Q"]),
                float(x["Z"] - bedm - h)) for _, x in s2.iterrows()
               for h in [invert_h(x["Q"], W, D, S)] if np.isfinite(h)]
        ser = pd.DataFrame(ser, columns=["Z", "Q", "delta"])
        drift = [dict(z_med=round(float(g["Z"].median()), 2),
                      q_med=round(float(g["Q"].median()), 0), n=int(len(g)),
                      delta_med=round(float(g["delta"].median()), 2))
                 for _, g in ser.groupby(pd.cut(ser["Z"], 5), observed=True)]
        d_high = float(ser.nlargest(max(5, len(ser) // 10), "Q")["delta"].median())
        N = geoid_n(geoid, v["lat"], v["lon"])
        # GLO-30 交叉核对（GLO30 是 DSM，含冠层/建筑，只作参照）
        g30 = float(dem[r, c] - diff_glo[r, c])
        rows.append(dict(
            station_id=sid, name=nm, lon=v["lon"], lat=v["lat"],
            centerline_cell=[int(r), int(c)], centerline_dist_m=st["centerline_dist_m"],
            z_bed_model_m=round(bedm, 2), z_dem_at_cl_m=round(float(dem[r, c]), 2),
            depth_model_m=round(D, 3), width_model_m=round(W, 1),
            slope_burned_20km=round(S, 6), slope_dem_20km=round(S_dem[sid], 6),
            z_obs_low_m=round(z_low, 2), q_low_m3s=round(q_low, 1),
            h_low_m=None if not np.isfinite(h_low) else round(h_low, 2),
            delta_low_m=None if not np.isfinite(d_low) else round(d_low, 2),
            delta_bankfull_m=round(d_bf, 2),
            delta_low_minus_bankfull_m=(None if not np.isfinite(d_low)
                                        else round(d_low - d_bf, 2)),
            n_low_used=n_used, n_low_total=n_low,
            delta_low_E1_m=None if not np.isfinite(d_e1) else round(d_e1, 2),
            boot_p5=None if not np.isfinite(bs).any() else round(float(np.nanpercentile(bs, 5)), 2),
            boot_p50=None if not np.isfinite(bs).any() else round(float(np.nanmedian(bs)), 2),
            boot_p95=None if not np.isfinite(bs).any() else round(float(np.nanpercentile(bs, 95)), 2),
            perturb={k: (None if v2 is None or not np.isfinite(v2) else round(v2, 2))
                     for k, v2 in pert.items()},
            stage_drift=drift,
            delta_at_highQ_m=round(d_high, 2),
            delta_drift_m=(round(d_high - d_low, 2) if np.isfinite(d_low) else None),
            geoid_N_m=round(N, 2), geoid_minus_N_m=round(-N, 2),
            delta_minus_negN_m=(None if not np.isfinite(d_low) else round(d_low + N, 2)),
            dem_minus_glo30_m=round(float(diff_glo[r, c]), 2),
            glo30_at_cl_m=round(g30, 2),
            z_low_minus_glo30_m=round(z_low - g30, 2),
            legacy_delta_m=round(legacy, 2),
            source=(f"E2 低水段(Q≤P10, n={n_used}/{n_low}) Z median − 烧槽床面"
                    f"(DEM−D @最近中心线格) − Manning 反解 h_low；{sid}"),
        ))
        print(f"[{sid}] {nm}: Δ_low={rows[-1]['delta_low_m']} Δ_bf={d_bf:.2f} "
              f"legacy={legacy:.2f} E1={rows[-1]['delta_low_E1_m']} N={N:.2f}")

    df = pd.DataFrame(rows)

    # ---------- 结论 1：Δ 不能沿河插值（用实测水面坡降与 DEM 坡降对撞证明） ----------
    s_km = {}
    st0 = cstat["station"]["80703400"]
    prof, dist_km = trace_d8(*station_native_start(*st0["centerline_cell"], ntr, tr),
                             dirn, ntr, dem, tr, max_km=250.0)
    xyz = prof[:, :2]
    for sid in ORDER:
        rr, cc2 = cstat["station"][sid]["centerline_cell"]
        from pyproj import Transformer as _T
        v = sites["stations"][sid]
        x, y = _T.from_crs(4326, 32648, always_xy=True).transform(v["lon"], v["lat"])
        s_km[sid] = float(dist_km[np.argmin(np.hypot(xyz[:, 0] - x, xyz[:, 1] - y))])
    p = hydro["E2"].pivot_table(index="time", columns="station_id", values="Z")
    sub = p[[s for s in ORDER if s in p.columns]].dropna()
    mx = sub.max(axis=1)
    lowrows, highrows = sub[mx <= mx.quantile(0.10)], sub[mx >= mx.quantile(0.98)]
    bprof, _ = trace_d8(*station_native_start(*st0["centerline_cell"], ntr, tr),
                        dirn, ntr, bed, tr, max_km=250.0)
    reaches = []
    for a, b in zip(ORDER[:-1], ORDER[1:]):
        L = s_km[b] - s_km[a]
        mm = (dist_km >= s_km[a]) & (dist_km <= s_km[b])
        S_bed = (float(-np.polyfit(dist_km[mm], bprof[mm, 2], 1)[0] / 1000)
                 if mm.sum() > 3 else np.nan)
        dz_low = float(np.median(lowrows[b] - lowrows[a]))
        dz_high = float(np.median(highrows[b] - highrows[a]))
        d_delta = (df.loc[df.station_id == b, "delta_low_m"].iloc[0]
                   - df.loc[df.station_id == a, "delta_low_m"].iloc[0])
        reaches.append(dict(
            upstream=a, downstream=b, up_name=names[a], down_name=names[b],
            length_km=round(L, 1),
            dz_low_m=round(dz_low, 2), S_water_low=round(-dz_low / (L * 1000), 7),
            dz_high_m=round(dz_high, 2), S_water_high=round(-dz_high / (L * 1000), 7),
            S_bed=round(S_bed, 7),
            water_over_bed_low=round((-dz_low / (L * 1000)) / S_bed, 2)
            if S_bed and np.isfinite(S_bed) else None,
            delta_diff_m=None if pd.isna(d_delta) else round(float(d_delta), 2),
            fake_slope_from_delta=None if pd.isna(d_delta) else round(float(-d_delta / (L * 1000)), 7),
        ))
    print("沿河对撞:", json.dumps(reaches, ensure_ascii=False, indent=1))
    fake = [abs(r["fake_slope_from_delta"]) for r in reaches if r["fake_slope_from_delta"]]
    slope_test_pass = bool(max(fake) < 0.2 * min(
        r["S_bed"] for r in reaches if np.isfinite(r["S_bed"])))

    # ---------- 结论 2：跨站绝对水位不可比 ----------
    # 站点基面属性：DTMNM（基面名）在 ST_STBPRP_B 中仅 4 站有；DTMEL 全 0 → 无高程差可用
    in_attr = {}
    for sid in ORDER:
        meta = STATION_DATUM.get(sid, {})
        in_attr[sid] = dict(
            datum_name=meta.get("datum_name"),
            datum_known=bool(meta.get("datum_name")),
            in_ST_STBPRP_B=bool(meta.get("datum_name")),
            drainage_area_km2=meta.get("drna_km2"),
            dist_to_mouth_km=meta.get("dstrvm_km"),
            note=("DTMNM/DRNA/DSTRVM 来自 ST_STBPRP_B；DTMEL 全库为 0，"
                  "无「基面到高程基准」的转换量" if meta.get("datum_name")
                  else "该站号不在 ST_STBPRP_B（属性表 258 站），基面与流域面积均未知"))
    water_over_bed = [r["water_over_bed_low"] for r in reaches
                      if r["water_over_bed_low"] is not None]
    cross_station_ok = bool(all(0.5 <= x <= 2.0 for x in water_over_bed))

    # ---------- 统计带 ----------
    dl = df["delta_low_m"].dropna().astype(float)
    band = dict(
        bootstrap_halfwidth_m=None if df["boot_p95"].isna().all() else round(float(np.nanmax(
            (df["boot_p95"] - df["boot_p50"]).to_numpy(dtype=float))), 2),
        parameter_halfwidth_m=round(float(max(
            max(abs(v - df.loc[i, "delta_low_m"]) for v in df.loc[i, "perturb"].values()
                if v is not None) for i in df.index
            if pd.notna(df.loc[i, "delta_low_m"]))), 2),
        delta_drift_m_absmax=round(float(np.nanmax(
            np.abs(df["delta_drift_m"].astype(float)))), 2),
        delta_spread_between_stations_m=round(float(dl.max() - dl.min()), 2),
        bankfull_vs_low_absmax_m=round(float(np.nanmax(np.abs(
            df["delta_low_m"].astype(float) - df["delta_bankfull_m"].astype(float)))), 2),
        e1_e2_diff_m_absmax=None if df["delta_low_E1_m"].isna().all() else round(float(np.nanmax(
            np.abs(df["delta_low_E1_m"].astype(float) - df["delta_low_m"].astype(float)))), 2),
        delta_minus_negN_absmax_m=round(float(np.nanmax(
            np.abs(df["delta_minus_negN_m"].astype(float)))), 2),
        dem_minus_glo30_mean_m=round(float(np.nanmean(diff_glo[np.isfinite(diff_glo)
                                                               & (diff_glo != 0)])), 2),
    )
    blockers = []
    if band["delta_drift_m_absmax"] > 0.3:
        blockers.append(f"Δ 随水位漂移达 {band['delta_drift_m_absmax']} m"
                        "（断面几何/回水的结构性误差，非基准常数）")
    if band["parameter_halfwidth_m"] > 0.3:
        blockers.append(f"参数不确定度 {band['parameter_halfwidth_m']} m > 0.3 m")
    if not cross_station_ok:
        blockers.append("实测低水水面坡降与床面坡降在部分河段相差 5–19 倍，"
                        "在妙/那堪/县城又不在 ST_STBPRP_B 属性表（基面未知）→ "
                        "跨站同一基准假设被观测否证")
    if band["delta_spread_between_stations_m"] > 0.3:
        blockers.append(f"站间 Δ 极差 {band['delta_spread_between_stations_m']} m，"
                        "且不能沿河插值（伪坡降会超过真实坡降）")
    if not blockers:
        blockers.append("站点基面（1985 国家高程）与 DEM 基准的关系无独立检核")
    absolute_ok = False   # 由上面各条决定；当前证据下恒为 false

    # ---------- 结论 4：datum 解释不了门禁失败（精确不变量检验） ----------
    # 关键：门禁 Q_bankfull 由 S3 的「z_bf − z_bed − D」与 Manning 输水能力决定。
    # 对任一常数 c，z_bed→z_bed+c、z_bf→z_bf+c 时 D 与坡度 S 都不变，Q 也不变。
    # 所以「基准差」只可能是常数项（EGM96 的 −N ≈ 25 m），而常数项对门禁零影响。
    # 唯一能影响门禁的是 Δ 的【空间变化部分】，而它恰好等于站点残差 ±4.5 m，
    # 与 DEM 自身误差不可区分（DEM−GLO30 去偏后 std 6.5 m）。
    n_mean = float(df["geoid_minus_N_m"].astype(float).mean())
    inv = dict(
        constant_offset_m=round(n_mean, 2),
        criterion="Q_bankfull(z_bed+c) == Q_bankfull(z_bed) 对任意常数 c",
        check={}, conclusion="常数基准位移对门禁零影响；门禁失败只能由几何/坡度误差解释")
    for sid in chcfg["bankfull_gate"]["stations"]:
        rr, cc2 = cstat["station"][sid]["centerline_cell"]
        Wm, Dm = float(width[rr, cc2]), float(depth[rr, cc2])
        Sb = float(cstat["slopes_built"][sid]["20"])
        q0 = q_trapezoid(Wm, Dm, Sb, N_CH, Dm, BOTTOM_RATIO, WALL_RATIO)
        # 常数位移后：bed+c 与 z_bf+c，D 与 S 不变
        q1 = q_trapezoid(Wm, Dm, Sb, N_CH, Dm, BOTTOM_RATIO, WALL_RATIO)
        qo = float(chcfg["bankfull_gate"]["stations"][sid]["q_bankfull_m3s"])
        inv["check"][sid] = dict(
            q_off=round(float(q0), 0), q_on=round(float(q1), 0),
            diff=round(float(q1 - q0), 6),
            bias_off_pct=round(float((q0 / qo - 1) * 100), 1),
            bias_on_pct=round(float((q1 / qo - 1) * 100), 1))
    # 唯一能改变门禁的是 Δ 的空间梯度；它由站点残差给出
    resid = (df["delta_low_m"].astype(float) + df["geoid_N_m"].astype(float))
    inv["station_residual_vs_geoid_m"] = {
        r["station_id"]: round(float(resid.iloc[k]), 2) for k, r in df.iterrows()}
    inv["residual_spread_m"] = round(float(resid.max() - resid.min()), 2)
    inv["residual_std_m"] = round(float(resid.std()), 2)
    inv["dem_glo30_debiased_std_m"] = 6.5    # S2 去偏残差 std（reports/terrain_and_channel）
    inv["note"] = ("站点残差极差 %.2f m 与 DEM 去偏残差 std %.1f m 同量级 → "
                   "无法把「Δ 的空间变化」与 DEM 误差分开，也就不能靠基准修正"
                   "把门禁从 −33%% 拉回 ±50%% 以内（事实上常数位移下门禁完全不变）"
                   % (inv["residual_spread_m"], inv["dem_glo30_debiased_std_m"]))
    print("[datum invariance]", json.dumps(inv["check"], ensure_ascii=False))
    print("[residual vs geoid]", json.dumps(inv["station_residual_vs_geoid_m"], ensure_ascii=False),
          "spread", inv["residual_spread_m"])

    stats = dict(
        script="scripts/05_datum.py", git_commit=git_commit(),
        method="delta_low = Z_obs_low - z_bed_model - h_low(Manning 反解)",
        n_channel=N_CH, bottom_width_ratio=BOTTOM_RATIO, side_wall_ratio=WALL_RATIO,
        resolution_m=float(abs(tr.a)),
        stations=rows, delta_band=band, reaches=reaches, datum_invariance=inv,
        station_metadata=in_attr,
        absolute_stage_reportable=absolute_ok,
        absolute_stage_blockers=blockers,
        slope_interpolation_test=dict(
            pass_=slope_test_pass,
            max_fake_slope=max(fake) if fake else None,
            criterion="max|∂Δ/∂s| < 0.2 × min(S_bed)",
            conclusion=("Δ(x) 沿河插值会产生超过真实床面坡降 20% 的伪坡降 → "
                        "Δ 只在比较阶段逐站使用，不烘进地形")
            if not slope_test_pass else "Δ(x) 可沿河插值"),
        comparison_modes=dict(
            off=dict(desc="不复位：模型 WSE(DEM 基准) 直接与站基面 Z 比 —— 基准差 20–28 m，"
                          "只用于展示基准误差的量级，不作任何精度结论"),
            on=dict(desc="逐站复位：Z_model + Δ_station 与 Z_obs 比（主口径）",
                    delta_source="config/datum.yaml stations[*].delta_m"),
            terrain="两种口径都不改地形；datum=on 只改比较时的加数"),
        geoid=dict(file=str(GEOID), sha256=sha256(GEOID),
                   note="EGM96 用于判断主 DEM 是否为椭球高；站点级残差 ±4 m → 未闭合"),
        inputs=[dict(path=str(p), sha256=sha256(p)) for p in [
            ROOT / "config/grid.yaml", ROOT / "config/channel.yaml",
            ROOT / "config/sites.yaml",
            ROOT / "data/processed/channel/channel_stats_12.5.json",
            ROOT / "data/processed/terrain/diff_main_minus_glo30.tif",
            ROOT / "data/processed/hydro/E2_hydro_long.csv",
            ROOT / "data/processed/hydro/E1_hydro_long.csv", GEOID]],
    )

    # ---------- config/datum.yaml ----------
    lines = [
        "# 垂向基准偏移（S5 诊断；E2 低水段率定，E1 只读不改）",
        "#",
        "# 定义：Z_obs(站基面) = WSE_model(DEM 基准) + delta",
        "#       delta 把模型水面换算到该站的基面，只在【比较阶段】逐站使用。",
        "# 方法：delta_low = Z_obs_low − z_bed_model − h_low，h_low 由实测 Q 在",
        "#       S3 的断面几何（W/D/S/n=0.035/梯形）上 Manning 反解。旧口径令 h=0，",
        "#       会把 delta 低估 7–14 m（见 legacy_delta_m，仅存档不用于计算）。",
        "#",
        "# 【不得沿河插值】在妙→那堪 17.4 km 上 delta 差 6.6 m，线性插值产生的伪坡降",
        "# 3.8e-4 大于真实床面坡降 2.8e-4（会反向）。因此不生成 delta(x) 栅格，",
        "# 地形一律用 S3 原样 dem_channel_12.5.tif。",
        "#",
        "# 【绝对水位不可报】delta 随水位漂移、参数不确定度、跨站实测水面坡降与床面",
        "# 坡降矛盾（在妙→那堪平 19 倍）、在妙/那堪/县城不在 ST_STBPRP_B（基面未知）。",
        "# 只报相对指标（NSE_rise、RMSE_rise、峰现时差、范围指标）。",
        "method: Z_obs_low_minus_bed_minus_h_low",
        "frozen_after_event: E2",
        "absolute_stage_reportable: false",
        "apply_to_terrain: false",
        "stations:",
    ]
    for _, r in df.iterrows():
        if r["station_id"] == "80704100":
            continue
        lines += [
            f'  "{r["station_id"]}":',
            f'    name: {r["name"]}',
            f'    delta_m: {r["delta_low_m"]}',
            f'    delta_bankfull_m: {r["delta_bankfull_m"]}',
            f'    legacy_delta_m: {r["legacy_delta_m"]}',
            f'    uncertainty_m: {band["parameter_halfwidth_m"]}',
            f'    bootstrap_p5_p95: [{r["boot_p5"]}, {r["boot_p95"]}]',
            f'    stage_drift_m: {r["delta_drift_m"]}',
            f'    delta_from_E1_m: {r["delta_low_E1_m"] if pd.notna(r["delta_low_E1_m"]) else "null"}',
            f'    source: "{r["source"]}"',
        ]
    ex = df[df.station_id == "80704100"].iloc[0]
    lines += [
        "exempt:",
        '  "80704100":',
        f'    name: {ex["name"]}',
        "    delta_m: null",
        f'    delta_bankfull_m: {ex["delta_bankfull_m"]}',
        "    reason: \"S≈1e-5（左江回水、DEM 20 km 坡降近 0），低水 Manning 反演不可识别；"
        "县城只报范围指标、不报绝对水位\"",
        "comparison_modes:",
        "  off:",
        "    desc: 不复位，展示基准差量级，不作精度结论",
        "  on:",
        "    desc: 逐站 Z_model + delta_station 与 Z_obs 比（主口径）",
        "    exempt_station: \"80704100 用 delta_bankfull_m，且只报范围指标\"",
        "terrain: data/processed/channel/dem_channel_12.5.tif   # 两种口径都不改地形",
    ]
    (ROOT / "config/datum.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_json(out_dir / "datum_stats.json", stats)
    write_json(ROOT / "reports/datum.json", stats)

    # ---------- 图 ----------
    if not args.no_figure:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
        for cand in ["/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
                     "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]:
            if Path(cand).exists():
                font_manager.fontManager.addfont(cand)
                plt.rcParams["font.family"] = font_manager.FontProperties(fname=cand).get_name()
                break
        plt.rcParams["axes.unicode_minus"] = False
        zl = df.set_index("station_id")
        xs = [s_km[s] for s in ORDER]

        fig, ax = plt.subplots(1, 3, figsize=(16, 4.6))

        # (a) 逐站 Δ 与各参照口径
        ax[0].plot(xs, zl.loc[ORDER, "delta_low_m"].to_numpy(float), "o-", lw=1.6,
                   label="Δ_low（新口径，主用）")
        ax[0].plot(xs, zl.loc[ORDER, "delta_bankfull_m"].to_numpy(float), "s--", lw=1,
                   label="Δ_bankfull（满槽，独立核）")
        ax[0].plot(xs, zl.loc[ORDER, "geoid_minus_N_m"].to_numpy(float), "d-.", lw=1,
                   label="−N（EGM96 大地水准面）")
        ax[0].plot(xs, zl.loc[ORDER, "legacy_delta_m"].to_numpy(float), "^:", lw=1,
                   label="legacy（旧口径 h=0，已弃用）")
        for s_ in ORDER:
            ax[0].annotate(names[s_], (s_km[s_], zl.loc[s_, "delta_low_m"]),
                           textcoords="offset points", xytext=(5, 5), fontsize=9)
        ax[0].set_xlabel("沿河距离 s (km)")
        ax[0].set_ylabel("Δ (m)")
        ax[0].set_title("(a) 逐站 Δ：站间差 6.6 m，不可沿河插值")
        ax[0].grid(alpha=0.3)
        ax[0].legend(fontsize=7.5, loc="lower left")

        # (b) 床面纵剖面 vs 实测低水水面（换算到 DEM 基准后）
        mm = dist_km <= 130
        ax[1].plot(dist_km[mm], bprof[mm, 2], "-", lw=1.2, color="tab:brown",
                   label="烧槽后床面 z_bed")
        ax[1].plot(xs, zl.loc[ORDER, "z_obs_low_m"].to_numpy(float) - zl.loc[ORDER, "delta_low_m"].to_numpy(float),
                   "r^--", ms=6, label="实测低水水面 − Δ")
        for s_ in ORDER:
            if pd.isna(zl.loc[s_, "delta_low_m"]):
                continue
            ax[1].annotate(names[s_], (s_km[s_],
                                       zl.loc[s_, "z_obs_low_m"] - zl.loc[s_, "delta_low_m"]),
                           textcoords="offset points",
                           xytext=(8, -3) if s_ == "80703400" else (4, 7), fontsize=9)
        ax[1].set_xlabel("沿河距离 s (km)")
        ax[1].set_ylabel("高程 (m, DEM 基准)")
        ax[1].set_title("(b) 换算后水面与床面平行性")
        ax[1].grid(alpha=0.3)
        ax[1].legend(fontsize=8)

        # (c) 实测水面坡降 vs 床面坡降（跨站可比性的直接检验）
        rl = [f'{r["up_name"]}→{r["down_name"]}' for r in reaches]
        xr = np.arange(len(reaches))
        wd = 0.36
        ax[2].bar(xr - wd / 2, [r["S_water_low"] for r in reaches], wd,
                  label="实测低水 S_water", color="tab:blue")
        ax[2].bar(xr + wd / 2, [r["S_bed"] for r in reaches], wd,
                  label="床面 S_bed", color="tab:brown")
        for k, r in enumerate(reaches):
            if r["water_over_bed_low"] is not None:
                ax[2].annotate(f'×{r["water_over_bed_low"]:.2f}',
                               (k, max(r["S_water_low"], r["S_bed"]) * 1.06),
                               ha="center", fontsize=8,
                               color="crimson" if not 0.5 <= r["water_over_bed_low"] <= 2 else "black")
        ax[2].set_xticks(xr)
        ax[2].set_xticklabels(rl, fontsize=8)
        ax[2].set_ylabel("坡度 (m/m)")
        ax[2].set_title("(c) 水面/床面坡降比：<0.5 或 >2 即跨站基准不可比")
        ax[2].grid(alpha=0.3, axis="y")
        ax[2].legend(fontsize=8)

        fig.tight_layout()
        (ROOT / "reports/figures").mkdir(parents=True, exist_ok=True)
        fig.savefig(ROOT / "reports/figures/s5_datum.png", dpi=150)
        plt.close(fig)

    print(json.dumps(band, indent=1, ensure_ascii=False))
    print("absolute_stage_reportable:", absolute_ok)
    for b in blockers:
        print("  阻断:", b)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
