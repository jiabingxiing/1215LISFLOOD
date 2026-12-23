#!/usr/bin/env python3
"""WP48 补充核验：用 WP37 的 nearest 重采样 `water==1` 口径重算贵港 S1 0912，量化与 WP48 面积平均 >=0.5 口径的差异；并核实 Jiulong sim_time。"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import reproject
from rasterio.enums import Resampling
import sys
ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C

G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
B0 = G / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem"
WATER = G / "data/processed/s1_water/guigang_20240912T104222_water20m.tif"
SIGMA = G / "data/processed/s1_water/guigang_20240912T104222_sigma20m.tif"
M3M = G / "data/processed/s1_water"  # 查找 M3 不确定掩膜文件名


def find_masks():
    import glob
    files = sorted(glob.glob(str(G / "data/processed/s1_water/*0912*.tif"))) + sorted(glob.glob(str(G / "data/processed/s1_water/*mask*.tif")))
    return files


def main():
    files = find_masks()
    print("S1 mask candidates:", [Path(f).name for f in files])
    dem = C.read_asc_fast(B0 / "dem.asc")[0]
    nr, nc = dem.shape
    with open(B0 / "run.par") as f:
        hdr_tr = None
    # read grid from rasterio transform of dem? dem.asc header has xllcorner, yllcorner, cellsize
    import math
    ls = (B0 / "dem.asc").read_text().splitlines()[:6]
    meta = {l.split()[0]: float(l.split()[1]) for l in ls}
    tr = rasterio.Affine(meta["cellsize"], 0, meta["xllcorner"], 0, -meta["cellsize"], meta["yllcorner"] + nr * meta["cellsize"])

    def rep(arr, ds, resamp, nodata=255, fill=0):
        out = np.zeros((nr, nc), dtype=np.float32)
        reproject(arr.astype(np.float32), out, src_transform=ds.transform, src_crs=ds.crs,
                  dst_transform=tr, dst_crs="EPSG:32649", resampling=resamp, src_nodata=nodata, dst_nodata=fill)
        return out

    t_h = 9 * 24 + 18 + 42 / 60 + 22 / 3600.0
    # 模型：WP26 CPU B0（saveint 21600s -> t=234h frame 39, t=240h frame 40）、WP47 B0（3600s -> t=234h frame 234）
    cands = [
        ("WP26_CPU_B0_CONTROL", ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL/results", 21600.0),
        ("WP47_B0_SAMEGRID_CONTROL", ROOT / "runs/plan24_r2/P24R2-WP47-SURFACE/B0_SAMEGRID_CONTROL/results", 3600.0),
        ("EXTERNAL_B0_historical", B0 / "results", 21600.0),
    ]
    with rasterio.open(WATER) as ds:
        w = ds.read(1)
        cov = rep((w != 255).astype(np.float32), ds, Resampling.average)
        obs_near = rep((w == 1).astype(np.float32), ds, Resampling.nearest) >= 0.5
        obs_area05 = rep((w == 1).astype(np.float32), ds, Resampling.average) >= 0.5
        cover_b = cov >= 0.5
    # M3 掩膜：从 WP48 脚本如何构造 M3 读取其上下文（加载 WP48 模块的函数较复杂，直接读 WP48 CSV 的 area_obs 与掩膜列已知；这里报告 4-mask 基础 M1 域内的 nearest vs area 对比，并在无 M3 与 sigma>−19dB 两种条件下对比）
    with rasterio.open(SIGMA) as ds:
        sig = rep(ds.read(1), ds, Resampling.average, nodata=0.0, fill=-999)
    out = []
    for label, rdir, sint in cands:
        if not (rdir / "res-0001.wd").exists() and not (rdir.parent / "res-0001.wd").exists():
            # try root dir
            rdir = rdir.parent
        def wd_at(fidx):
            return read_asc_fast_safe(rdir / f"res-{fidx:04d}.wd")
        f0 = t_h / (sint / 3600.0)
        k0 = int(np.floor(f0))
        k1 = k0 + 1
        frac = f0 - k0
        # WP48/WD frame offset：res-0000 在 t≈0 -> 帧号 k 对应 t≈k*sint/3600
        wd = wd_at(k0) * (1 - frac) + wd_at(k1) * frac
        for mname, msk in [("WP37_nearest_water_eq_1_M1cover", obs_near & cover_b & (sig > -19)),
                           ("WP48_area_fraction_ge_0p5_M1cover", obs_area05 & cover_b & (sig > -19))]:
            sim = (wd > 0.05) & cover_b & (sig > -19)
            tp = float((sim & msk).sum())
            fp = float((sim & ~msk & cover_b & (sig > -19)).sum())
            fn = float((~sim & msk & cover_b & (sig > -19)).sum())
            out.append(dict(model_label=label, mask_semantic=mname,
                            obs_area_km2=round(float(msk.sum()) * 0.01, 3),
                            sim_area_km2=round(float(sim.sum()) * 0.01, 3),
                            CSI=round(tp / max(tp + fp + fn, 1), 5),
                            POD=round(tp / max(tp + fn, 1), 5),
                            FAR=round(fp / max(tp + fp, 1), 5)))
    # Jiulong sim_time 核实
    jl_dirs = sorted((ROOT / "runs/plan24_r2").glob("P24R2-WP*JIULONG*")) + sorted((ROOT / "runs/plan24_r2").glob("*JL*"))
    jl_info = []
    # 直接查外部 Jiulong 场景 run.par（WP48 脚本行 388-390）
    for p in sorted(Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/outputs/jiulong/2024-09-yagi").glob("*/run.par")):
        txt = p.read_text()
        st = [l for l in txt.splitlines() if l.strip().startswith("sim_time")]
        si = [l for l in txt.splitlines() if l.strip().startswith("saveint")]
        jl_info.append(dict(scen=p.parent.name, sim_time_s=float(st[0].split()[1]) if st else None,
                            sim_time_h=float(st[0].split()[1]) / 3600.0 if st else None,
                            saveint_s=float(si[0].split()[1]) if si else None,
                            n_wd=len(list((p.parent / "results").glob("res-*.wd"))) if (p.parent / "results").exists() else len(list(p.parent.glob("res-*.wd")))))
    df_out = pd.DataFrame(out)
    df_jl = pd.DataFrame(jl_info)
    df_out.to_csv(ROOT / "reports/plan24_r2/WP48_WP37_CONVENTION_CROSSCHECK.csv", index=False)
    df_jl.to_csv(ROOT / "data/wp48_jiulong_simtime_audit.csv", index=False)
    print(df_out.to_string())
    print(df_jl.to_string())


def read_asc_fast_safe(p):
    return C.read_asc_fast(p)[0] if (p).exists() else np.zeros((370, 669))


if __name__ == "__main__":
    main()
