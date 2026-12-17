#!/usr/bin/env python3
"""S11 结构误差诊断（可复现）：烧槽/最小池化核算、站点率定曲线、去基准同步差、那堪断面。

只读已有 50 m/25 m 算例与 S3 栅格，不重跑求解器。输出
`reports/s11_structural_diagnostics.json`；报告 `reports/s11_calibration.md`
§3.1/§3.2/§3.6 与本文件数值一一对应。

口径（与报告一致）：
- 烧槽真值：12.5 m 走廊格 `dscale 0.75 × (dem_smooth − dem_channel_12.5)`；
  50 m 实际施加 = `mean(16 子格 dem) − min_{走廊子格}(dem − 0.75·burn)`，
  仅对 `has_c`（任一子格在走廊内）格计数。
- min-pooling 额外蓄水 = 模型湿 `has_c` 格水深×cell − 真值（`has_c` 格 16 子格
  `max(wse50 − bed075, 0)` 之和）。
- 站点率定曲线：100–135 h 每小时；Q 取站点主槽带（见 BANDS），WSE 取
  `stage_probes.json` 窗口 5×5 湿格最大值；dZ/dQ 单位 m/1000 m³/s。
- 去基准同步差：D1 = raw + (县城 Δ_bankfull 28.08 − 宁明 Δ_low 21.73)；
  D4 = 再用宁明 `stage_drift` 校正水位（县城仍用 Δ_bankfull，县城 Δ 豁免不作漂移）。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.metrics import read_asc_plain, read_stage  # noqa: E402

H, W = 4300, 5940
TZ = "Asia/Shanghai"
RUN50 = ROOT / "runs/E2/50m-s11best-imerg"
RUN25 = ROOT / "runs/E2/25m-s11best25-imerg"
BANDS = {
    50: {"80704100": (707, 362, 367), "80704000": (746, 660, 701)},
    25: {"80704100": (1415, 700, 761), "80704000": (1492, 1340, 1381)},
}
T_SNAP = [48, 100, 116, 144, 152]
BANDS_ROW = [(0, 300), (300, 690), (690, 780), (780, 900), (900, 1075)]
BOXES = {"reach": (708, 746, 340, 681), "wide": (690, 781, 320, 721)}


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def snap_times(run: Path) -> np.ndarray:
    ts = []
    for line in (run / "run.log").read_text(errors="ignore").splitlines():
        m = re.search(r"Writing snapshot at t=([0-9.]+)", line)
        if m:
            ts.append(float(m.group(1)))
    return np.asarray(ts) / 3600.0


def fit(x, y) -> list:
    s = np.polyfit(x, y, 1)
    return [round(float(s[0] * 1000), 2), round(float(np.corrcoef(x, y)[0, 1] ** 2), 3)]


def obs_table() -> pd.DataFrame:
    obs = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv",
                      dtype={"station_id": str}, parse_dates=["time"])
    s0 = pd.Timestamp("2026-07-01 00:00", tz=TZ)
    obs["h"] = ((obs["time"] - s0).dt.total_seconds() / 3600).round()
    return obs


def station_obs(obs: pd.DataFrame, sid: str) -> pd.Series:
    return obs[obs.station_id == sid].set_index("h").sort_index()


def probe_wse(run: Path) -> tuple[np.ndarray, dict]:
    arr, _ = read_stage(run / "res.stage")
    pr = json.loads((run / "stage_probes.json").read_text())
    dem, _ = read_asc_plain(run / "dem.asc")
    out = {}
    for s in pr["stations"]:
        idx = s["window_probe_indices"]
        cells = [(pr["probes"][k]["row"], pr["probes"][k]["col"]) for k in idx]
        hs = arr[:, [1 + k for k in idx]]
        zz = np.array([dem[r, c] for r, c in cells])
        z = hs + zz[None, :]
        z = np.where(hs > 0.05, z, -np.inf).max(axis=1)
        out[s["station"]] = np.where(np.isfinite(z), z, np.nan)
    return arr[:, 0] / 3600.0, out


def burn_accounting(res: int) -> dict:
    f = int(res / 12.5)
    cell = res * res
    dem0 = rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif").read(1)[:H, :W].astype(np.float64)
    bed12 = rasterio.open(ROOT / "data/processed/channel/dem_channel_12.5.tif").read(1)[:H, :W].astype(np.float64)
    cor_full = rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif").read(1).astype(bool)
    chm_full = rasterio.open(ROOT / "data/processed/channel/channel_mask_12.5.tif").read(1).astype(bool)
    cor = cor_full[:H, :W]
    chm = chm_full[:H, :W]
    burn = np.where(cor, dem0 - bed12, 0.0)
    ds = 0.75
    ny, nx = 1075 * 4 // f, 1485 * 4 // f
    C = cor.reshape(ny, f, nx, f)
    has = C.any(axis=(1, 3))
    D = dem0.reshape(ny, f, nx, f)
    B = burn.reshape(ny, f, nx, f)
    mean_ = D.mean(axis=(1, 3))
    minb = np.where(C, D - ds * B, np.inf).min(axis=(1, 3))
    applied = np.where(has, mean_ - minb, 0.0) * cell / 1e6
    tc = np.where(cor, ds * burn, 0.0).reshape(ny, f, nx, f).sum(axis=(1, 3)) * 156.25 / 1e6
    out = {
        "resolution_m": res,
        "has_c": int(has.sum()),
        "has_c_km2": round(int(has.sum()) * cell / 1e6, 1),
        "applied_burn_Mm3": round(float(applied[has].sum()), 1),
        "true_burn_Mm3": round(float(tc.sum()), 1),
        "ratio": round(float(applied[has].sum() / tc.sum()), 2),
    }
    if res == 50:
        mean_dem = D.mean(axis=(1, 3))
        min_dem = np.where(C, D, np.inf).min(axis=(1, 3))
        C4 = C.transpose(0, 2, 1, 3).reshape(ny, nx, f * f)
        D4 = D.transpose(0, 2, 1, 3).reshape(ny, nx, f * f)
        B4 = B.transpose(0, 2, 1, 3).reshape(ny, nx, f * f)
        mburn = np.nanmean(np.where(C4, D4 - ds * B4, np.nan), axis=2)
        out.update({
            "corridor_cells_trim": int(cor.sum()),
            "corridor_km2_trim": round(int(cor.sum()) * 156.25 / 1e6, 1),
            "corridor_cells_full": int(cor_full.sum()),
            "corridor_km2_full": round(int(cor_full.sum()) * 156.25 / 1e6, 1),
            "channel_mask_cells_full": int(chm_full.sum()),
            "channel_mask_km2_full": round(int(chm_full.sum()) * 156.25 / 1e6, 1),
            "channel_mask_cells_trim": int(chm.sum()),
            "channel_mask_km2_trim": round(int(chm.sum()) * 156.25 / 1e6, 1),
            "corridor_only_cells": int((cor & ~chm).sum()),
            "corridor_only_km2": round(int((cor & ~chm).sum()) * 156.25 / 1e6, 1),
            "corridor_only_burn_Mm3": round(float(np.where(cor & ~chm, ds * burn, 0).sum() * 156.25 / 1e6), 1),
            "channel_mask_burn_Mm3": round(float(np.where(chm, ds * burn, 0).sum() * 156.25 / 1e6), 1),
            "true_burn_dscale100_Mm3": round(float(np.where(cor, burn, 0).sum() * 156.25 / 1e6), 1),
            "applied_burn_dscale100_Mm3": round(float(np.where(has, mean_dem - np.where(C, D - B, np.inf).min(axis=(1, 3)), 0.0)[has].sum() * 2500 / 1e6), 1),
            "dem_part_Mm3": round(float(np.nansum((mean_dem - min_dem)[has]) * 2500 / 1e6), 2),
            "burn_part_Mm3": round(float(np.nansum((min_dem - minb)[has]) * 2500 / 1e6), 2),
            "lowered_vs_mean_dem": int((np.nan_to_num(mean_dem - minb) > 0.01)[has].sum()),
            "lowered_vs_mean_burned_corridor": int((np.nan_to_num(mburn - minb) > 0.01)[has].sum()),
        })
        # 50 m manning n=0.030 masks
        man, _ = read_asc_plain(RUN50 / "manning.asc")
        n03 = np.abs(man - 0.03) < 1e-6
        cf = C.mean(axis=(1, 3))
        out["n030_cells"] = int(n03.sum())
        out["n030_km2"] = round(int(n03.sum()) * 2500 / 1e6, 1)
        out["n030_corridor_ge025_cells"] = int((n03 & (cf >= 0.25)).sum())
        out["n030_corridor_ge025_km2"] = round(int((n03 & (cf >= 0.25)).sum()) * 2500 / 1e6, 1)
        out["n030_floodplain_coincidence"] = int((n03 & (cf < 0.25)).sum())
        # categories
        M = chm.reshape(ny, f, nx, f).transpose(0, 2, 1, 3).reshape(ny, nx, f * f)
        C16 = C.transpose(0, 2, 1, 3).reshape(ny, nx, f * f)
        D16 = D.transpose(0, 2, 1, 3).reshape(ny, nx, f * f)
        B16 = B.transpose(0, 2, 1, 3).reshape(ny, nx, f * f)
        mf = M.mean(axis=2)
        has16 = C16.any(axis=2)
        p16 = np.where(cor, ds * burn, 0.0).reshape(ny, f, nx, f).transpose(0, 2, 1, 3).reshape(ny, nx, f * f)
        mean50 = D16.mean(axis=2)
        minb16 = np.where(C16, D16 - ds * B16, np.inf).min(axis=2)
        cats = {}
        masks = {
            "A": has16 & (cf >= 0.25) & (mf >= 0.5),
            "B": has16 & (cf >= 0.25) & (mf < 0.5),
            "C": has16 & (cf < 0.25),
        }
        for name, m in masks.items():
            ap = (mean50 - minb16)[m]
            dp = np.nan_to_num(mean50 - np.where(C16, D16, np.inf).min(axis=2))[m]
            bp = np.nan_to_num(np.where(C16, D16, np.inf).min(axis=2) - minb16)[m]
            tb = float(p16[m][C16[m]].sum() * 156.25 / 1e6)
            ca = float(C16[m].sum() * 156.25 / 1e6)
            cats[name] = {
                "cells": int(m.sum()), "area_km2": round(int(m.sum()) * 2500 / 1e6, 1),
                "corridor_sub_km2": round(ca, 1),
                "applied_Mm3": round(float(ap.sum() * 2500 / 1e6), 1),
                "true_burn_Mm3": round(tb, 1),
                "ratio": round(float(ap.sum() * 2500 / 1e6) / tb, 2),
                "applied_mean_m": round(float(ap.mean()), 2),
                "dem_part_m": round(float(dp.mean()), 2),
                "burn_part_m": round(float(bp.mean()), 2),
            }
        out["categories"] = cats
        cost = np.where(C16, D16 - ds * B16, np.inf)
        arg = cost.argmin(axis=2)
        rr, cc = np.meshgrid(np.arange(ny), np.arange(nx), indexing="ij")
        src_chm = M[rr, cc, arg] & has16
        out["min_from_channel_mask"] = {
            "cells": int(src_chm.sum()),
            "applied_Mm3": round(float((mean50 - minb16)[src_chm].sum() * 2500 / 1e6), 1),
            "true_burn_Mm3": round(float(p16[src_chm][C16[src_chm]].sum() * 156.25 / 1e6), 1),
        }
        out["min_from_corridor_only"] = {
            "cells": int((has16 & ~src_chm).sum()),
            "applied_Mm3": round(float((mean50 - minb16)[has16 & ~src_chm].sum() * 2500 / 1e6), 1),
            "true_burn_Mm3": round(float(p16[has16 & ~src_chm][C16[has16 & ~src_chm]].sum() * 156.25 / 1e6), 1),
        }
        ties = ((cost == cost.min(axis=2)[:, :, None]).sum(axis=2) > 1) & has16
        out["min_tie_cells"] = int(ties.sum())
        out["min_tie_cells_including_channel_mask"] = int((ties & src_chm).sum())
    return out


def storage_accounting(res: int) -> dict:
    f = int(res / 12.5)
    cell = res * res
    run = RUN50 if res == 50 else RUN25
    dem0 = rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif").read(1)[:H, :W].astype(np.float64)
    bed12 = rasterio.open(ROOT / "data/processed/channel/dem_channel_12.5.tif").read(1)[:H, :W].astype(np.float64)
    cor = rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif").read(1)[:H, :W].astype(bool)
    burn = np.where(cor, dem0 - bed12, 0.0)
    bed075 = np.where(cor, dem0 - 0.75 * burn, dem0)
    ny, nx = 4300 // f, 5940 // f
    C = cor.reshape(ny, f, nx, f)
    has = C.any(axis=(1, 3))
    has12 = np.repeat(np.repeat(has, f, 0), f, 1)
    dem, _ = read_asc_plain(run / "dem.asc")
    fs = sorted(run.glob("res-*.wd"))
    ts = snap_times(run)[:len(fs)]
    out = {"resolution_m": res}
    for t in T_SNAP:
        i = int(np.argmin(np.abs(ts - t)))
        w, _ = read_asc_plain(fs[i])
        wse = dem + w
        wse12 = np.repeat(np.repeat(wse, f, 0), f, 1)[:H, :W]
        dep12 = np.where(has12, np.maximum(wse12 - bed075, 0.0), 0.0)
        dep50 = np.where((w > 0.05) & has, w, 0.0)
        model = float(dep50.sum() * cell / 1e6)
        true = float(dep12.sum() * 156.25 / 1e6)
        row = {"model": round(model, 1), "true": round(true, 1), "extra": round(model - true, 1)}
        if res == 50:
            row["bands"] = {}
            for r0, r1 in BANDS_ROW:
                m = float(dep50[r0:r1].sum() * 2500 / 1e6)
                tr = float(dep12[r0 * f:r1 * f].sum() * 156.25 / 1e6)
                row["bands"][f"{r0}-{r1}"] = {"model": round(m, 1), "true": round(tr, 1), "extra": round(m - tr, 1)}
        row["boxes"] = {}
        sbox = 4 // f  # 50 m 模型格数 / 50 m 行带：50 m→1，25 m→2
        for name, (r0, r1, c0, c1) in BOXES.items():
            rr0, rr1, cc0, cc1 = r0 * sbox, r1 * sbox, c0 * sbox, c1 * sbox
            m = float(dep50[rr0:rr1, cc0:cc1].sum() * cell / 1e6)
            tr = float(dep12[r0 * 4:r1 * 4, c0 * 4:c1 * 4].sum() * 156.25 / 1e6)
            row["boxes"][name] = {"model": round(m, 2), "true": round(tr, 2), "extra": round(m - tr, 2)}
        out[str(t)] = row
    # loop row (t=144)
    i = int(np.argmin(np.abs(ts - 144)))
    w, _ = read_asc_plain(fs[i])
    if res == 50:
        r, c0, c1 = 728, 350, 421
    else:
        r, c0, c1 = 1456, 700, 841
    out["loop_row_144"] = round(float(np.where(w[r, c0:c1] > 0.05, w[r, c0:c1], 0).sum() * cell / 1e6), 2)
    return out


def ratings(res: int) -> dict:
    run = RUN50 if res == 50 else RUN25
    obs = obs_table()
    t, W = probe_wse(run)
    fq = sorted(run.glob("res-*.Qy"))
    ts = snap_times(run)[:len(fq)]
    T = np.arange(100, 135.01, 1.0)
    want = {}
    for tq in T:
        i = int(np.argmin(np.abs(ts - tq)))
        want[i] = tq
    qcache = {}
    for i in want:
        qcache[i] = read_asc_plain(fq[i])[0]
    out = {}
    for sid, name in [("80704100", "ct"), ("80704000", "nm")]:
        g = station_obs(obs, sid)
        oq = np.array([float(g.loc[x, "Q"]) for x in T])
        oz = np.array([float(g.loc[x, "Z"]) for x in T])
        r, c0, c1 = BANDS[res][sid]
        q = np.array([float(-qcache[int(np.argmin(np.abs(ts - tq)))][r, c0:c1].sum() * res) for tq in T])
        z = np.interp(T, t, W[sid])
        lo, hi = max(oq.min(), q.min()), min(oq.max(), q.max())
        R = {"obs": fit(oq, oz), "mod": fit(q, z), "mod_on_obsQ": fit(oq, z),
             "obsQ": [float(oq.min()), float(oq.max())], "modQ": [round(float(q.min()), 1), round(float(q.max()), 1)]}
        mo, mm = (oq >= lo) & (oq <= hi), (q >= lo) & (q <= hi)
        R["overlap"] = {"q": [round(lo, 1), round(hi, 1)], "obs": fit(oq[mo], oz[mo]), "n_obs": int(mo.sum()),
                        "mod": fit(q[mm], z[mm]), "n_mod": int(mm.sum())}
        out[name] = R
    return out


def drop_table() -> dict:
    obs = obs_table()
    t, W = probe_wse(RUN50)
    dem, _ = read_asc_plain(RUN50 / "dem.asc")
    fs = sorted(RUN50.glob("res-*.wd"))
    ts = snap_times(RUN50)[:len(fs)]
    datum = json.loads((ROOT / "reports/datum.json").read_text())
    S = {s["station_id"]: s for s in datum["stations"]}
    nm_bf = S["80704100"]["delta_bankfull_m"]
    nm_low = S["80704000"]["delta_low_m"]
    zb = np.array([b["z_med"] for b in S["80704000"]["stage_drift"]])
    de = np.array([b["delta_med"] for b in S["80704000"]["stage_drift"]])
    gct = station_obs(obs, "80704100")
    gnm = station_obs(obs, "80704000")
    rows = []
    for tq in [100, 110, 116, 120, 130, 135, 140, 144, 148, 152, 160]:
        oc, on = float(gct.loc[tq, "Z"]), float(gnm.loc[tq, "Z"])
        zc = float(np.interp(tq, t, W["80704100"]))
        zn = float(np.interp(tq, t, W["80704000"]))
        i = int(np.argmin(np.abs(ts - tq)))
        w, _ = read_asc_plain(fs[i])
        Z = dem + w
        sub = Z[746, 679:683]
        wet = w[746, 679:683] > 0.05
        main = float(sub[wet].max()) if wet.any() else np.nan
        rows.append({
            "t": tq, "raw": round(on - oc, 2),
            "D1": round(on - oc + nm_bf - nm_low, 2),
            "D4": round(on - float(np.interp(on, zb, de)) - oc + nm_bf, 2),
            "mod_probe": round(zn - zc, 2), "mod_main": round(main - zc, 2),
        })
    chg = {k: round(rows[7][k] - rows[0][k], 2) for k in ["raw", "D1", "D4", "mod_probe", "mod_main"]}
    return {"rows": rows, "change_100_to_144": chg}


def nake() -> dict:
    obs = obs_table()
    dem, _ = read_asc_plain(RUN50 / "dem.asc")
    man, _ = read_asc_plain(RUN50 / "manning.asc")
    ch = np.abs(man - 0.03) < 1e-6
    fs = sorted(RUN50.glob("res-*.wd"))
    ts = snap_times(RUN50)[:len(fs)]
    T = np.arange(48, 145, 1.0)
    W, Qsec, Qfull, Vstub, Vbox, wet = [], [], [], [], [], []
    for tq in T:
        i = int(np.argmin(np.abs(ts - tq)))
        w, _ = read_asc_plain(fs[i])
        Z = dem + w
        sub = Z[808:817, 1448:1467]
        m = (w[808:817, 1448:1467] > 0.05) & ch[808:817, 1448:1467]
        W.append(float(sub[m].max()) if m.any() else np.nan)
        qx, _ = read_asc_plain(fs[i].with_suffix(".Qx"))
        Qsec.append(float(-qx[806:819, 1460].sum() * 50))
        qy, _ = read_asc_plain(fs[i].with_suffix(".Qy"))
        Qfull.append(float(-qy[815].sum() * 50))
        Vstub.append(float(w[800:841, 1456:1485].sum() * 2500 / 1e6))
        Vbox.append(float(w[800:841, 1420:1485].sum() * 2500 / 1e6))
        wet.append(int((w[800:841, 1420:1485] > 0.05).sum()))
    W = np.array(W)
    Qsec = np.array(Qsec)
    Qfull = np.array(Qfull)
    g = station_obs(obs, "80703500")
    oz = np.array([float(g.loc[x, "Z"]) for x in T])
    oq = np.array([float(g.loc[x, "Q"]) for x in T])
    S = {s["station_id"]: s for s in json.loads((ROOT / "reports/datum.json").read_text())["stations"]}["80703500"]
    zb = np.array([b["z_med"] for b in S["stage_drift"]])
    de = np.array([b["delta_med"] for b in S["stage_drift"]])
    ozd = oz - (S["delta_low_m"] + (np.interp(oz, zb, de) - de[0]))

    def rr(q, lo, hi):
        m = (T >= lo) & (T <= hi)
        return {"obs": fit(oq[m], oz[m]), "obs_dedrift": fit(oq[m], ozd[m]), "mod": fit(q[m], W[m])}

    out = {
        "WSE": {"48": round(float(W[T == 48][0]), 2), "100": round(float(W[T == 100][0]), 2),
                "116": round(float(W[T == 116][0]), 2), "peak": round(float(np.nanmax(W)), 2),
                "peak_t": float(T[np.nanargmax(W)])},
        "Qpeak_sec": round(float(Qsec.max()), 0), "Qpeak_sec_t": float(T[np.argmax(Qsec)]),
        "Qpeak_full": round(float(Qfull.max()), 0), "Qpeak_full_t": float(T[np.argmax(Qfull)]),
        "rise": {"obs_48_116": round(float(oz[T == 116][0] - oz[T == 48][0]), 2),
                 "mod_48_116": round(float(W[T == 116][0] - W[T == 48][0]), 2),
                 "obs_48_peak": round(float(oz.max() - oz[T == 48][0]), 2),
                 "mod_48_peak": round(float(np.nanmax(W) - W[T == 48][0]), 2),
                 "obs_dedrift_48_peak": round(float(ozd.max() - ozd[T == 48][0]), 2)},
        "ratings_sec": {f"{lo}-{hi}": rr(Qsec, lo, hi) for lo, hi in [(48, 100), (100, 116), (102, 116), (100, 124)]},
        "ratings_full": {f"{lo}-{hi}": rr(Qfull, lo, hi) for lo, hi in [(48, 100), (100, 116)]},
        "budget": {str(int(T[i])): {"Qsec": round(float(Qsec[i]), 0), "Qfull": round(float(Qfull[i]), 0),
                                    "Vstub": round(float(Vstub[i]), 2), "Vbox": round(float(Vbox[i]), 2),
                                    "wet": int(wet[i])}
                   for i in [T.tolist().index(x) for x in [48, 100, 104, 108, 110, 112, 114, 115, 116, 117, 118, 120, 122, 124, 126, 128, 144]]},
    }
    return out


def main() -> None:
    out = {"burn": {"50m": burn_accounting(50), "25m": burn_accounting(25)},
           "storage": {"50m": storage_accounting(50), "25m": storage_accounting(25)},
           "ratings": {"50m": ratings(50), "25m": ratings(25)},
           "drop": drop_table(),
           "nake": nake()}
    p = ROOT / "reports/s11_structural_diagnostics.json"
    p.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", p)


if __name__ == "__main__":
    main()
