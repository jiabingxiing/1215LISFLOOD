#!/usr/bin/env python3
"""S3 附加核查：坡度窗口 × 断面几何 × 拟合/核算坡降 的全变体矩阵、不动点、
留一交叉、n 敏感性。独立于 03_channel.py 的主口径，用于报告并列与复核。

输出 data/processed/channel/channel_matrix.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import yaml
from scipy.ndimage import distance_transform_edt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.channel import (binned_zq, build_bed, d8_centerline, depth_field,
                         fit_bankfull_depth, grwl_guard_width, load_grwl_points,
                         nearest_centerline_cell, q_trapezoid, station_native_start,
                         theil_sen_slope, trace_d8)
from lfp.io import write_json

ROOT = Path(__file__).resolve().parents[1]
N = 0.035
GATE = ["80703400", "80703500", "80704000"]
NAMES = {"80703400": "在妙", "80703500": "那堪", "80704000": "宁明", "80704100": "县城"}
QOBS = {"80703400": 813, "80703500": 2079, "80704000": 531, "80704100": 944}
ZBF = {"80703400": 131.478, "80703500": 132.269, "80704000": 113.514, "80704100": 111.075}
WINDOWS = [5, 10, 20, 30, 40]


def qc_geom(W, D, S, h, b_ratio=0.3, wall_ratio=0.35, geom="C", Dm=None):
    if geom == "C":
        b = b_ratio * W
        m = wall_ratio * W / D
    else:  # PLAN 字面: 边坡 2H:1V、底宽 W-4D、下限 0.3W
        b = max(W - 4 * Dm, 0.3 * W)
        m = 2.0
    A = b * h + m * h * h
    P = b + 2 * h * np.sqrt(1 + m * m)
    return (1 / N) * A * (A / P) ** (2 / 3) * np.sqrt(max(S, 1e-12))


def fit_d(sid, S, W, df, geom="C"):
    s = df[df.station_id.astype(str) == sid].dropna(subset=["Z", "Q"])
    zc, qc = binned_zq(s.Z.to_numpy(), s.Q.to_numpy())
    low = zc <= ZBF[sid]
    from scipy.optimize import least_squares

    def f(p):
        Dv = float(np.clip(p[0], 0.5, 12))
        q = qc_geom(W, Dv, S, np.maximum(zc[low] - (ZBF[sid] - Dv), 1e-4), geom=geom, Dm=Dv)
        return np.log(np.maximum(q, 1.0)) - np.log(qc[low])

    return float(least_squares(f, [6.0], bounds=([0.5], [12]), loss="soft_l1",
                               f_scale=0.15).x[0])


def main() -> int:
    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        dem = ds.read(1); tr = ds.transform
    with rasterio.open(ROOT / "data/processed/channel/upa_12.5.tif") as ds:
        ua = ds.read(1)
    with rasterio.open("/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif") as ds:
        dirn = ds.read(1); ntr = ds.transform
    upnat = np.load(ROOT / "data/interim/merit_upa_native.npy")
    sites = yaml.safe_load(open(ROOT / "config/sites.yaml", encoding="utf-8"))
    df = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv")

    cl, dx, dy = d8_centerline(dem.shape, tr, dirn, upnat, ntr, 50.0, 20.0)
    pts = load_grwl_points()
    Wg, nf, fb = grwl_guard_width(cl, ua, tr, pts, 500.0, (0.5, 2.0))
    Wcl = np.clip(np.where(fb, np.clip(2.5485 * np.sqrt(np.maximum(ua, 1)), 30, 400), Wg), 30, 400)
    st = {}
    for sid in NAMES:
        v = sites["stations"][sid]
        dcl, r, c, x, y = nearest_centerline_cell(cl, tr, v["lon"], v["lat"])
        nr, nc = station_native_start(r, c, ntr, tr)
        a, dist = trace_d8(nr, nc, dirn, ntr, dem, tr, 45.0)
        st[sid] = {"W": float(Wcl[r, c]), "upa": float(ua[r, c]), "start": (nr, nc),
                   "cell": (r, c),
                   "Sdem": {w: theil_sen_slope(a, dist, w) for w in WINDOWS}}

    def build(Danch, geom="C"):
        Dmap = depth_field(ua, {k: (st[k]["upa"], Danch[k]) for k in Danch}, 0.3, 1, 12)
        Dcl = np.zeros(dem.shape, np.float32)
        ys, xs = np.where(cl)
        Dcl[ys, xs] = Dmap[ys, xs]
        if geom == "C":
            bed, corr, dep, _, _, _ = build_bed(dem, cl, Wcl, Dcl, tr, 0.15, 12.0)
            return bed, Dmap
        _, ind = distance_transform_edt(~cl, return_indices=True)
        Wn = Wcl[ind[0], ind[1]]; Dn = Dcl[ind[0], ind[1]]
        dist = distance_transform_edt(~cl) * 12.5
        half = 0.5 * Wn
        b = np.maximum(Wn - 4 * Dn, 0.3 * Wn)
        taper = np.clip((half - dist) / np.maximum(half - 0.5 * b, 1e-6), 0, 1)
        corr = (Wn > 0) & (dist <= half)
        bed = np.where(corr, np.minimum(dem - Dn * taper, dem), dem).astype(np.float32)
        return bed, Dmap

    def slope_at(bed, sid, w):
        a, dist = trace_d8(st[sid]["start"][0], st[sid]["start"][1], dirn, ntr, bed, tr, 45.0)
        return theil_sen_slope(a, dist, w)

    out = {}
    D20 = {sid: fit_d(sid, st[sid]["Sdem"][20], st[sid]["W"], df) for sid in GATE}
    bed_main, _ = build(D20)
    for w in WINDOWS:
        rows = {}
        for sid in GATE:
            D = fit_d(sid, st[sid]["Sdem"][w], st[sid]["W"], df)
            qp = qc_geom(st[sid]["W"], D, slope_at(bed_main, sid, w), D)
            rows[sid] = {"D": round(D, 2), "bias": round((qp / QOBS[sid] - 1) * 100, 1)}
        out[f"C_DEM{w}"] = rows
    for w in WINDOWS:
        rows = {}
        for sid in GATE:
            D = fit_d(sid, st[sid]["Sdem"][w], st[sid]["W"], df)
            qp = qc_geom(st[sid]["W"], D, st[sid]["Sdem"][w], D)
            rows[sid] = {"D": round(D, 2), "bias": round((qp / QOBS[sid] - 1) * 100, 1)}
        out[f"C_SDEM{w}"] = rows
    for w in WINDOWS:
        rows = {}
        for sid in GATE:
            D = fit_d(sid, slope_at(bed_main, sid, w), st[sid]["W"], df)
            qp = qc_geom(st[sid]["W"], D, slope_at(bed_main, sid, w), D)
            rows[sid] = {"D": round(D, 2), "bias": round((qp / QOBS[sid] - 1) * 100, 1)}
        out[f"C_SBED{w}"] = rows
    # joint fit D,S
    rows = {}
    from scipy.optimize import least_squares
    for sid in GATE:
        s = df[df.station_id.astype(str) == sid].dropna(subset=["Z", "Q"])
        zc, qc = binned_zq(s.Z.to_numpy(), s.Q.to_numpy())
        low = zc <= ZBF[sid]

        def f2(p):
            Dv = float(np.clip(p[0], 0.5, 12)); Sv = 10 ** p[1]
            q = qc_geom(st[sid]["W"], Dv, Sv, np.maximum(zc[low] - (ZBF[sid] - Dv), 1e-4))
            return np.log(np.maximum(q, 1.0)) - np.log(qc[low])

        o = least_squares(f2, [6.0, -3.6], bounds=([0.5, np.log10(3e-5)], [12, np.log10(3e-3)]),
                          loss="soft_l1", f_scale=0.15, x_scale=[1, 0.6])
        Dv = float(o.x[0]); Sv = float(10 ** o.x[1])
        qp = qc_geom(st[sid]["W"], Dv, Sv, Dv)
        rows[sid] = {"D": round(Dv, 2), "S": Sv, "bias": round((qp / QOBS[sid] - 1) * 100, 1)}
    out["C_jointfitS"] = rows
    # geometry A
    for w in WINDOWS:
        DA = {sid: fit_d(sid, st[sid]["Sdem"][w], st[sid]["W"], df, geom="A") for sid in GATE}
        bedA, _ = build(DA, "A")
        rows = {}
        for sid in GATE:
            qp = qc_geom(st[sid]["W"], DA[sid], slope_at(bedA, sid, w), DA[sid], geom="A", Dm=DA[sid])
            rows[sid] = {"D": round(DA[sid], 2), "bias": round((qp / QOBS[sid] - 1) * 100, 1)}
        out[f"A_DEM{w}_built"] = rows
    # A joint
    rows = {}
    for sid in GATE:
        s = df[df.station_id.astype(str) == sid].dropna(subset=["Z", "Q"])
        zc, qc = binned_zq(s.Z.to_numpy(), s.Q.to_numpy())
        low = zc <= ZBF[sid]

        def f3(p):
            Dv = float(np.clip(p[0], 0.5, 12)); Sv = 10 ** p[1]
            q = qc_geom(st[sid]["W"], Dv, Sv, np.maximum(zc[low] - (ZBF[sid] - Dv), 1e-4),
                        geom="A", Dm=Dv)
            return np.log(np.maximum(q, 1.0)) - np.log(qc[low])

        o = least_squares(f3, [6.0, -3.6], bounds=([0.5, np.log10(3e-5)], [12, np.log10(3e-3)]),
                          loss="soft_l1", f_scale=0.15, x_scale=[1, 0.6])
        Dv = float(o.x[0]); Sv = float(10 ** o.x[1])
        qp = qc_geom(st[sid]["W"], Dv, Sv, Dv, geom="A", Dm=Dv)
        rows[sid] = {"D": round(Dv, 2), "S": Sv, "bias": round((qp / QOBS[sid] - 1) * 100, 1)}
    out["A_jointfitS"] = rows
    # fixpoint
    Dfix = dict(D20); hist = []
    for it in range(8):
        bs, _ = build(Dfix)
        S = {sid: slope_at(bs, sid, 20) for sid in Dfix}
        Dn = {sid: fit_d(sid, S[sid], st[sid]["W"], df) for sid in Dfix}
        bias = {sid: round((qc_geom(st[sid]["W"], Dn[sid], S[sid], Dn[sid]) / QOBS[sid] - 1) * 100, 1)
                for sid in Dfix}
        hist.append({"it": it, "D": {k: round(v, 3) for k, v in Dn.items()}, "bias": bias})
        if max(abs(Dn[k] - Dfix[k]) for k in Dfix) < 0.005:
            Dfix = Dn; break
        Dfix = Dn
    out["fixpoint"] = hist
    # LOO
    loo = {}
    for hold in GATE:
        others = [k for k in D20 if k != hold]
        Dmap = depth_field(ua, {k: (st[k]["upa"], D20[k]) for k in others}, 0.3, 1, 12)
        Dh = float(Dmap[st[hold]["cell"][0], st[hold]["cell"][1]])
        Dcl = np.zeros(dem.shape, np.float32)
        ys, xs = np.where(cl)
        Dcl[ys, xs] = Dmap[ys, xs]
        bed, _, _, _, _, _ = build_bed(dem, cl, Wcl, Dcl, tr, 0.15, 12.0)
        qp = qc_geom(st[hold]["W"], Dh, slope_at(bed, hold, 20), Dh)
        loo[hold] = {"D_interp": round(Dh, 2), "bias": round((qp / QOBS[hold] - 1) * 100, 1)}
    out["LOO"] = loo
    # n sensitivity on primary
    ns = {}
    for nn in (0.030, 0.035, 0.040, 0.045):
        rows = {}
        for sid in GATE:
            b = 0.3 * st[sid]["W"]; m = 0.35 * st[sid]["W"] / D20[sid]
            A = b * D20[sid] + m * D20[sid] ** 2
            P = b + 2 * D20[sid] * np.sqrt(1 + m * m)
            qp = (1 / nn) * A * (A / P) ** (2 / 3) * np.sqrt(slope_at(bed_main, sid, 20))
            rows[sid] = round((qp / QOBS[sid] - 1) * 100, 1)
        ns[f"{nn:.3f}"] = rows
    out["n_sensitivity"] = ns
    out["primary"] = {"D": {k: round(v, 3) for k, v in D20.items()},
                      "W": {k: st[k]["W"] for k in GATE}}
    write_json(ROOT / "data/processed/channel/channel_matrix.json", out)
    for k, v in out.items():
        if k in ("fixpoint", "n_sensitivity", "primary"):
            continue
        vals = [x["bias"] for x in v.values()]
        print(f"{k:16s} max {max(abs(x) for x in vals):5.1f} " +
              " ".join(f"{NAMES[s]}{v[s]['bias']:+5.1f}" for s in v))
    print("fixpoint:", [(h["it"], h["bias"]) for h in hist])
    print("n_sensitivity:", ns)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
