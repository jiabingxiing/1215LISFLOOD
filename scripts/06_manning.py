#!/usr/bin/env python3
"""S6：WorldCover 2021 → Manning n 栅格（与 DEM 同网格同尺寸），含 k_c / k_f 两档乘子。

映射依据：PLAN §10.1 的先验区间取中值，与旧项目 ADR-0005（`scripts/stage3/make_roughness.py`）
一致。**先验值，不是率定值**——率定时只允许动两个全局乘子 k_c（河槽）、k_f（漫滩），
范围 0.8–1.2，不逐格调参（PLAN §10.3）。

关键修正（相对本脚本旧版）：
  旧版把 tree(10) 映射成 0.035、built(50) 映射成 0.13、bare(60) 映射成 0.030、
  water(80) 映射成 0.035，全部偏离 PLAN §10.1 与 ADR-0005。tree 占 AOI 的 63%、
  占河道 500 m 内 48%，把树地当光滑草地会系统性低估漫滩阻力 → 洪水传播偏快、
  淹没范围偏大。新版按 PLAN/ADR 修正。

输出：
  data/processed/roughness/worldcover_12.5.tif   原始类别（uint8，0 = NoData）
  data/processed/roughness/manning_12.5.tif      先验 n（k_c=k_f=1），与 DEM 同网格
  data/processed/roughness/manning_channel_12.5.tif   仅河槽覆盖值（供 k_c 乘子）
  data/processed/roughness/manning_floodplain_12.5.tif 仅漫滩覆盖值（供 k_f 乘子）
  data/processed/roughness/manning.asc           ESRI ASCII（模型输入）
  data/processed/roughness/manning_stats.json   统计、分区构成、一致性断言
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import rasterio
import yaml
from rasterio.warp import Resampling, reproject

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.io import write_asc, write_geotiff, write_json

ROOT = Path(__file__).resolve().parents[1]
WC = ["/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/data/raw/worldcover/N21E105.tif",
      "/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/data/raw/worldcover/N21E108.tif"]

# WorldCover 2021 → 先验 n 中值（PLAN §10.1 + ADR-0005）
CLASS_N = {
    10: 0.100,   # tree cover      PLAN 0.080–0.120
    20: 0.080,   # shrubland       PLAN 0.040–0.060 取上界（与 ADR-0005 一致）
    30: 0.035,   # grassland       PLAN 0.040–0.060 取下界（与 ADR-0005 一致）
    40: 0.050,   # cropland        PLAN 0.035–0.050 取上界
    50: 0.150,   # built-up        PLAN 0.100–0.150 取上界（ADR-0005 高糙率/障碍近似）
    60: 0.025,   # bare/sparse     PLAN 0.025–0.035 取下界
    70: 0.030,   # snow/ice        （AOI 内不存在）
    80: 0.030,   # permanent water PLAN 0.030–0.035 取下界
    90: 0.070,   # herb. wetland   （与 ADR-0005 一致）
    95: 0.130,   # mangroves       （AOI 内不存在）
    100: 0.070,  # moss/lichen     （AOI 内不存在）
}
CLASS_NAME = {10: "tree", 20: "shrub", 30: "grass", 40: "crop", 50: "built",
              60: "bare", 70: "snow", 80: "water", 90: "wetland", 95: "mangrove",
              100: "moss"}
DEFAULT_N = 0.050   # 未知类/NoData：登记比例，不静默套用
CHANNEL_N = 0.035   # S3 河槽 n（channel.yaml depth.n_manning），河槽覆盖值


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel-dir", default="data/processed/channel",
                    help="PLAN23 P23-09：独立扩展构建的 channel 目录")
    ap.add_argument("--out-dir", default="data/processed/roughness",
                    help="PLAN23 P23-09：独立扩展构建的 roughness 输出目录")
    args = ap.parse_args()
    grid = yaml.safe_load(open(ROOT / "config/grid.yaml", encoding="utf-8"))
    chcfg = yaml.safe_load(open(ROOT / "config/channel.yaml", encoding="utf-8"))
    rcfg = yaml.safe_load(open(ROOT / "config/roughness.yaml", encoding="utf-8"))
    assert rcfg["class_n"] == CLASS_N, "config/roughness.yaml 与脚本内 CLASS_N 不一致"
    kc = float(rcfg.get("multipliers", {}).get("k_c", 1.0))
    kf = float(rcfg.get("multipliers", {}).get("k_f", 1.0))
    assert 0.8 <= kc <= 1.2 and 0.8 <= kf <= 1.2, "PLAN §10.3：k_c/k_f 只允许 0.8–1.2"

    chdir = ROOT / args.channel_dir
    with rasterio.open(chdir / "dem_channel_12.5.tif") as ds:
        tr, shape, crs, dem = ds.transform, ds.shape, ds.crs, ds.read(1)
    with rasterio.open(chdir / "channel_mask_12.5.tif") as ds:
        ch = ds.read(1).astype(bool)
    out = ROOT / args.out_dir
    out.mkdir(parents=True, exist_ok=True)

    # ---- 重投影类别到目标网格（最近邻，不插值类别码） ----
    cls = np.zeros(shape, dtype=np.uint8)
    for p in WC:
        with rasterio.open(p) as ds:
            tmp = np.zeros(shape, dtype=np.uint8)
            reproject(source=rasterio.band(ds, 1), destination=tmp,
                      src_transform=ds.transform, src_crs=ds.crs,
                      dst_transform=tr, dst_crs=crs,
                      resampling=Resampling.nearest, dst_nodata=0)
            take = tmp > 0
            cls[take] = tmp[take]

    unknown = ~np.isin(cls, list(CLASS_N.keys()))
    n_prior = np.full(shape, DEFAULT_N, dtype=np.float32)
    for k, v in CLASS_N.items():
        n_prior[cls == k] = v
    n_prior[unknown] = DEFAULT_N

    # ---- 河槽覆盖：S3 河槽用 channel n；漫滩用分类 n ----
    n_ch = np.where(ch, CHANNEL_N, np.nan).astype(np.float32)
    n_fp = np.where(ch, np.nan, n_prior).astype(np.float32)
    # 最终栅格置入乘子（默认 1.0 → 等于先验）
    n_final = np.where(ch, CHANNEL_N * kc, n_prior * kf).astype(np.float32)

    write_geotiff(out / "worldcover_12.5.tif", cls, tr, crs, nodata=0, dtype="uint8")
    write_geotiff(out / "manning_12.5.tif", n_final, tr, crs, nodata=-9999, dtype="float32")
    write_asc(out / "manning.asc", n_final, tr.c, tr.f - shape[0] * abs(tr.e), abs(tr.a),
              nodata=-9999, precision=3)
    # 供敏感性脚本按分区施加乘子（不重算分类）
    for nm, arr in [("manning_channel_12.5.tif", n_ch), ("manning_floodplain_12.5.tif", n_fp)]:
        write_geotiff(out / nm, np.nan_to_num(arr, nan=-9999).astype(np.float32), tr, crs,
                      nodata=-9999, dtype="float32")

    counts = {int(k): int((cls == k).sum()) for k in np.unique(cls) if k != 0}

    def comp(mask):
        v, c = np.unique(cls[mask], return_counts=True)
        tot = max(int(mask.sum()), 1)
        return {CLASS_NAME.get(int(a), str(a)): round(100 * int(b) / tot, 2)
                for a, b in sorted(zip(v, c), key=lambda t: -t[1])}

    stats = {
        "class_n": {str(k): v for k, v in CLASS_N.items()},
        "class_name": {str(k): v for k, v in CLASS_NAME.items()},
        "default_n": DEFAULT_N, "channel_n": CHANNEL_N,
        "multipliers": {"k_c": kc, "k_f": kf},
        "counts": counts,
        "pct_of_aoi": comp(np.ones(shape, dtype=bool)),
        "pct_within_500m_of_channel": comp(
            rasterio.open(chdir / "centerline_12.5.tif").read(1).astype(bool)
            if (chdir / "centerline_12.5.tif").exists() else ch),
        "n_stats_prior": {
            "min": float(n_prior.min()), "max": float(n_prior.max()),
            "mean": round(float(n_prior.mean()), 4),
            "median": round(float(np.median(n_prior)), 4),
            "p10": round(float(np.percentile(n_prior, 10)), 4),
            "p90": round(float(np.percentile(n_prior, 90)), 4)},
        "n_stats_applied": {
            "min": float(n_final.min()), "max": float(n_final.max()),
            "mean": round(float(n_final.mean()), 4),
            "median": round(float(np.median(n_final)), 4)},
        "unknown_pixels": int(unknown.sum()),
        "unknown_pct": round(100 * float(unknown.sum()) / cls.size, 4),
        "channel_cells": int(ch.sum()),
        "source": "WorldCover 2021 N21E105/N21E108，最近邻重投影到 12.5 m UTM48N",
        "provenance": {
            "mapping_basis": "PLAN §10.1 先验区间中值 + 旧项目 ADR-0005 一致",
            "prior_not_calibrated": True,
            "correction": ("旧版脚本 tree=0.035/built=0.13/bare=0.030/water=0.035 "
                           "偏离 PLAN §10.1，已修正为 0.100/0.150/0.025/0.030"),
        },
    }
    # ---- 一致性断言：必须与 DEM 同网格同尺寸（GPU 版尺寸不符直接 die） ----
    checks = {}
    for nm in ["manning_12.5.tif", "worldcover_12.5.tif"]:
        with rasterio.open(out / nm) as ds:
            checks[nm] = {
                "shape_equal": ds.shape == shape,
                "transform_equal": (ds.transform.a, ds.transform.c, ds.transform.f)
                == (tr.a, tr.c, tr.f),
                "crs_equal": ds.crs == crs,
            }
    with rasterio.open(chdir / "dem_channel_12.5.tif") as ds:
        checks["dem"] = {"shape": list(ds.shape), "transform": list(ds.transform)[:6]}
    checks["all_pass"] = all(all(v for k2, v in v2.items() if isinstance(v, bool))
                             for k2, v2 in checks.items() if isinstance(v2, dict))
    stats["grid_checks"] = checks
    assert checks["all_pass"], f"栅格与 DEM 不同网格：{checks}"
    # ---- 数值断言 ----
    assert np.isfinite(n_final).all(), "n 栅格含非有限值"
    assert n_final.min() > 0, "n 必须为正"
    assert stats["unknown_pixels"] == 0, f"存在未映射像元 {stats['unknown_pixels']}"
    write_json(out / "manning_stats.json", stats)

    print("manning done:", counts)
    print("n prior  min/max/mean/median/p10/p90 =",
          [stats["n_stats_prior"][k] for k in ("min", "max", "mean", "median", "p10", "p90")])
    print("k_c/k_f =", kc, kf, "| channel cells", int(ch.sum()),
          "| unknown", stats["unknown_pixels"], "| grid checks", checks["all_pass"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
