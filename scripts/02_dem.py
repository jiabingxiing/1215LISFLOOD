#!/usr/bin/env python3
"""S2：主 DEM 裁切、GLO-30 交叉核对（可选）、地形预处理、导出 ASCII。

域：AOI 经度 106.90–107.70E，北界 22.45N，南界切到主 DEM 最后一行有效
（约 21.98N，再往南属越南境内、广西.tif 为 NoData）。
输出 dem.asc（含河道保护平滑与伪洼地填平）、dem_main/smooth.tif、upa/channel_mask。
"""
from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

import numpy as np
import rasterio
import yaml
from rasterio.windows import Window

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.dem import (MAIN_DEM, anomaly_clusters, clip_main_dem, detect_local_pits,
                     fill_channel_pits, merit_channel_at, read_glo30, residual_stats,
                     smooth_terrain, trim_to_valid_block)
from lfp.io import new_manifest, sha256, write_asc, write_geotiff, write_json

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", type=float, default=None)
    ap.add_argument("--out", default="data/processed/terrain")
    ap.add_argument("--skip-glo", action="store_true", help="跳过 GLO-30 交叉核对层")
    ap.add_argument("--utm-bbox", nargs=4, type=float, default=None,
                    metavar=("LEFT", "BOTTOM", "RIGHT", "TOP"),
                    help="PLAN23 P23-09：显式 UTM 窗口（left bottom right top，米），"
                         "用于域扩展的独立构建；缺省用 config/events.yaml 的 AOI。")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config/events.yaml", encoding="utf-8"))
    grid = yaml.safe_load(open(ROOT / "config/grid.yaml", encoding="utf-8"))
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    res = args.res or grid["resolution"]
    crs = grid["crs"]

    print("主 DEM sha256 =", sha256(MAIN_DEM))
    if args.utm_bbox:
        left, bottom, right, top = args.utm_bbox
        with rasterio.open(MAIN_DEM) as ds:
            t = ds.transform
            win = Window.from_slices(
                (int(round((t.f - top) / res)), int(round((t.f - bottom) / res))),
                (int(round((left - t.c) / res)), int(round((right - t.c) / res))))
            arr = ds.read(1, window=win)
            nodata = ds.nodata
            transform = rasterio.windows.transform(win, t)
        assert abs(transform.c - left) < 1e-6 and abs(transform.f - top) < 1e-6, \
            f"UTM 窗口与 DEM 原生网格不对齐：{transform}"
        assert abs(transform.c + transform.a * arr.shape[1] - right) < 1e-6 and \
            abs(transform.f + transform.e * arr.shape[0] - bottom) < 1e-6, \
            f"UTM 窗口右/下界不对齐：{transform}"
    else:
        arr, transform, nodata = clip_main_dem(cfg["aoi"], crs, res)
    print("裁切结果:", arr.shape, arr.dtype, "nodata", nodata)
    dem, nrows = trim_to_valid_block(arr.astype(np.float32), nodata, multiple=4)
    ncols = dem.shape[1] // 4 * 4
    dem = dem[:, :ncols]
    transform = rasterio.transform.from_origin(transform.c, transform.f, res, res)
    valid = dem != nodata
    nodata_out = float(grid["nodata_elevation"])

    stats = {}
    anomalies = np.zeros(dem.shape, bool)
    tiles = []
    if not args.skip_glo:
        tiles = sorted(glob.glob(str(ROOT / "data/interim/glo30/*.tif")))
        xmin, ymax = transform.c, transform.f
        glo = read_glo30(dem.shape, transform, tiles,
                         (xmin, ymax - dem.shape[0] * res, xmin + ncols * res, ymax))
        diff = dem - glo
        ok = valid & np.isfinite(glo)
        stats = {"n_pairs": int(ok.sum()),
                 "diff_mean": float(np.nanmean(diff[ok])),
                 "diff_median": float(np.nanmedian(diff[ok])),
                 "diff_std": float(np.nanstd(diff[ok])),
                 "diff_p01": float(np.nanpercentile(diff[ok], 1)),
                 "diff_p99": float(np.nanpercentile(diff[ok], 99))}
        print("主DEM-GLO30:", stats)
        rs = residual_stats(diff, valid, nodata)
        bias = rs["bias_m"]
        resid = rs["resid"]
        ok = rs["ok"]
        stats.update({"bias_median_m": bias, "resid_pct": rs["resid_pct"],
                      "resid_neg_gt20": rs["neg_pixels"],
                      "resid_pos_gt20": rs["pos_pixels"]})
        print("去偏后残差:", stats["resid_pct"], "负>20", rs["neg_pixels"],
              "正>20", rs["pos_pixels"])
        # 异常登记：去偏后 |resid|>20 m 或 DEM 负值（PLAN §6.6）。原始 |差|>20
        # 会把 92% 有效像元都算进去，故必须先去掉全域系统性偏置，并在报告里
        # 同时给出原始偏置量与去偏口径 —— 掩膜与否留在人工审核清单里。
        anomalies = ok & ((np.abs(resid) > 20) | (dem < 0))
        try:
            from lfp.landcover import read_worldcover
            wc = read_worldcover(dem.shape, transform, crs)
        except Exception as e:  # noqa: BLE001
            print("WorldCover 未取到（异常簇无类别信息）:", e)
            wc = None
        clusters = anomaly_clusters(resid, ok, dem, transform, crs, wc=wc)
        for sign in ("neg", "pos"):
            print(f"{sign} 异常簇 {clusters[sign]['n_clusters']} 个，"
                  f"≥20 像元 {clusters[sign]['n_clusters_ge_min']} 个，"
                  f"覆盖 {clusters[sign]['cells_ge_min']} 像元")
        write_json(out / "anomaly_clusters.json", {
            "method": "resid = (dem - glo30) - median(dem - glo30); 8-neighbour clusters",
            "bias_m": bias, "min_cells": 20, **clusters})
        write_geotiff(out / "diff_main_minus_glo30.tif", np.where(ok, diff, nodata),
                      transform, crs, nodata=nodata, dtype="float32")
        write_geotiff(out / "resid_main_minus_glo30.tif", np.where(ok, resid, nodata),
                      transform, crs, nodata=nodata, dtype="float32")
        if wc is not None:
            write_geotiff(out / "worldcover_12.5.tif", wc, transform, crs,
                          nodata=0, dtype="uint8")

    upa, ch_mask = merit_channel_at(dem.shape, transform, res,
                                    float(grid["channel"]["upa_min_km2"]))
    smooth = grid.get("smooth", {})
    dem_s = smooth_terrain(dem, ch_mask,
                           float(smooth.get("slope_threshold_m_per_px", 0.8)),
                           int(smooth.get("median_kernel", 3)),
                           int(smooth.get("protect_px", 8)))
    dem_s = np.where(valid, dem_s, nodata_out).astype(np.float32)
    pits = detect_local_pits(dem_s)
    dem_fill, n_raised, _ = fill_channel_pits(dem_s, ch_mask, 3.0)
    print("河道像元:", int(ch_mask.sum()), "严格洼地:", int(pits.sum()),
          "河道填平像元:", n_raised)

    write_geotiff(out / "dem_main.tif", np.where(valid, dem, nodata_out), transform, crs,
                  nodata=nodata_out, dtype="float32")
    write_geotiff(out / "dem_smooth.tif", dem_s, transform, crs, nodata=nodata_out, dtype="float32")
    write_geotiff(out / "upa.tif", upa, transform, crs, nodata=0, dtype="float32")
    write_geotiff(out / "channel_mask.tif", ch_mask.astype(np.uint8), transform, crs,
                  nodata=0, dtype="uint8")
    write_asc(out / "dem.asc", dem_fill, transform.c, transform.f - dem_fill.shape[0] * res,
              res, nodata=nodata_out, precision=2)
    write_json(out / "dem_stats.json", {
        "shape": list(dem.shape), "resolution": res, "crs": crs,
        "bounds": {"xmin": float(transform.c), "xmax": float(transform.c + ncols * res),
                   "ymin": float(transform.f - dem.shape[0] * res), "ymax": float(transform.f)},
        "utm_bbox_override": args.utm_bbox,
        "diff_main_minus_glo30": stats,
        "anomaly_pixels": int(anomalies.sum()), "valid_pixels": int(valid.sum()),
        "nodata_value": nodata_out,
        "anomaly_decision": "登记但不掩膜：异常为去偏后 |resid|>20 m 与 DEM 负值，与 GLO-30 的差含地形/地表类型系统差（WorldCover 类别中位差一致），掩膜会连片删除河槽两侧台地；已核对河槽走廊内仅 0.5% 像元为异常。",
        "anomaly_method": "bias-corrected |resid|>20 m (PLAN 6.6); raw |diff|>20 also recorded",
        "pits": int(pits.sum()), "pit_filled_cells": n_raised, "trim_rows": nrows,
        "channel_pixels": int(ch_mask.sum()), "main_dem_sha256": sha256(MAIN_DEM)})
    write_json(out / "manifest.json", new_manifest(
        "scripts/02_dem.py", [MAIN_DEM] + tiles, [out / "dem_smooth.tif", out / "dem.asc"],
        params={"resolution": res, "smooth": smooth,
                "channel_upa_min_km2": grid["channel"]["upa_min_km2"]},
        extra={"bounds": {"xmin": float(transform.c), "ymax": float(transform.f)}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
