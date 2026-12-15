#!/usr/bin/env python3
"""S2：主 DEM 裁切、GLO-30 补齐（诊断用）、地形预处理、导出 ASCII。"""
from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

import numpy as np
import rasterio
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.dem import (MAIN_DEM, aligned_bounds, clip_main_dem, read_glo30,
                     smooth_terrain)
from lfp.io import new_manifest, read_raster, sha256, write_asc, write_geotiff, write_json


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", type=float, default=None)
    ap.add_argument("--out", default="data/processed/terrain")
    ap.add_argument("--skip-glo", action="store_true", help="跳过 GLO-30 交叉核对层")
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    cfg = yaml.safe_load(open(root / "config/events.yaml", encoding="utf-8"))
    grid = yaml.safe_load(open(root / "config/grid.yaml", encoding="utf-8"))
    out = root / args.out
    out.mkdir(parents=True, exist_ok=True)
    res = args.res or grid["resolution"]
    crs = grid["crs"]
    aoi = cfg["aoi"]

    print("主 DEM sha256 =", sha256(MAIN_DEM))
    arr, transform, nodata = clip_main_dem(aoi, crs, res)
    print("裁切结果:", arr.shape, arr.dtype, transform, "nodata", nodata)
    dem = arr.astype(np.float32)
    # 裁剪到 4 的整数倍，保证 12.5→50 m 可无余数聚合（保留左上角）
    ny, nx = dem.shape
    ny4, nx4 = ny // 4 * 4, nx // 4 * 4
    dem = dem[:ny4, :nx4]
    valid = arr[:ny4, :nx4] != nodata
    nodata_mask = ~valid

    # GLO-30 覆盖（诊断用；下载未完成时跳过）
    tiles = []
    stats = {}
    anomalies = np.zeros(dem.shape, bool)
    if not args.skip_glo:
        tiles = sorted(glob.glob("/data/xiongjiabing/Datasets/0101 五省区DEM/广西/glo30/*.tif")
                       + glob.glob(str(root / "data/interim/glo30/*.tif")))
        glo = read_glo30(aoi, crs, dem.shape, transform, tiles)
        diff = dem - glo
        ok = valid & np.isfinite(glo)
        stats = {
            "n_pairs": int(ok.sum()),
            "diff_mean": float(np.nanmean(diff[ok])),
            "diff_median": float(np.nanmedian(diff[ok])),
            "diff_std": float(np.nanstd(diff[ok])),
            "diff_p01": float(np.nanpercentile(diff[ok], 1)),
            "diff_p99": float(np.nanpercentile(diff[ok], 99)),
        }
        print("主DEM-GLO30:", stats)
        anomalies = valid & ((np.abs(diff) > 20) | (dem < 0))
        print("异常像元:", int(anomalies.sum()), f"({100*anomalies.sum()/valid.sum():.2f}%)")
        write_geotiff(out / "glo30.tif", np.where(np.isfinite(glo), glo, nodata), transform, crs,
                      nodata=nodata, dtype="float32")
        write_geotiff(out / "diff_main_minus_glo30.tif",
                      np.where(ok, diff, nodata), transform, crs, nodata=nodata, dtype="float32")
        write_geotiff(out / "anomalies.tif", anomalies.astype(np.uint8), transform, crs,
                      nodata=0, dtype="uint8")

    smooth = grid.get("smooth", {})
    dem_s = smooth_terrain(dem, np.zeros(dem.shape, bool),
                           float(smooth.get("slope_threshold_m_per_px", 0.6)),
                           int(smooth.get("median_kernel", 3)))
    dem_s = np.where(valid, dem_s, nodata).astype(np.float32)

    # 输出
    write_geotiff(out / "dem_main.tif", np.where(valid, dem, nodata), transform, crs,
                  nodata=nodata, dtype="float32")
    write_geotiff(out / "dem_smooth.tif", dem_s, transform, crs, nodata=nodata, dtype="float32")
    write_asc(out / "dem.asc", dem_s, transform.c, transform.f - dem_s.shape[0] * res, res,
              nodata=nodata, precision=2)
    write_json(out / "dem_stats.json", {
        "shape": list(dem.shape), "resolution": res, "crs": crs,
        "bounds": {
            "xmin": float(transform.c),
            "xmax": float(transform.c + dem.shape[1] * res),
            "ymin": float(transform.f - dem.shape[0] * res),
            "ymax": float(transform.f),
        },
        "diff_main_minus_glo30": stats,
        "anomaly_pixels": int(anomalies.sum()), "valid_pixels": int(valid.sum()),
        "main_dem_sha256": sha256(MAIN_DEM),
    })
    inputs = [MAIN_DEM] + tiles
    outputs = [out / "dem_smooth.tif", out / "dem.asc"]
    write_json(out / "manifest.json", new_manifest(
        "scripts/02_dem.py", inputs, outputs,
        params={"resolution": res, "smooth": smooth},
        extra={"bounds": {"xmin": float(transform.c), "ymax": float(transform.f)},
               "glo30_stats": stats}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
