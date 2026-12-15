#!/usr/bin/env python3
"""S3：MERIT D8 累积 → 河网 → GRWL 宽度 → 河槽几何（烧槽）。

输出（12.5 m 主网格对齐，同时给出 50 m 网格上的烧槽结果）：
 data/processed/channel/
   upa_<res>.tif, channel_mask_<res>.tif, width_<res>.tif, depth_<res>.tif,
   dem_channel_<res>.tif, channel_stats_<res>.json
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import rasterio
import yaml
from pyproj import Transformer
from rasterio.warp import Resampling, reproject
from scipy.ndimage import distance_transform_edt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.river import cell_area_km2_deg, d8_accumulate
from lfp.io import write_geotiff, write_json

ROOT = Path(__file__).resolve().parents[1]
MERIT = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"
GRWL = "/data/xiongjiabing/Datasets/洪涝相关数据/GRWL_vector_V01.01/NF48.shp"
GRWL_SUM = "/data/xiongjiabing/Datasets/洪涝相关数据/GRWL_summaryStats_V01.02/GRWL_summaryStats.shp"


def station_xy(cfg):
    t = Transformer.from_crs(4326, 32648, always_xy=True)
    return {sid: t.transform(v["lon"], v["lat"]) for sid, v in cfg["stations"].items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", type=float, default=50.0)
    args = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config/events.yaml", encoding="utf-8"))
    sites = yaml.safe_load(open(ROOT / "config/sites.yaml", encoding="utf-8"))
    out = ROOT / f"data/processed/channel"
    out.mkdir(parents=True, exist_ok=True)
    res = args.res
    # 目标网格：与 12.5 m 域对齐
    dem_stats = __import__("json").load(open(ROOT / "data/processed/terrain/dem_stats.json"))
    x0, ymax = dem_stats["bounds"]["xmin"], dem_stats["bounds"]["ymax"]
    ny12, nx12 = dem_stats["shape"]
    f = 12.5 / res
    shape = (int(ny12 * f), int(nx12 * f))
    tr = rasterio.transform.from_origin(x0, ymax, res, res)

    # 1) MERIT 最近邻重采样到目标网格
    with rasterio.open(MERIT) as ds:
        src = ds.read(1)
        src_tr = ds.transform
    dirn = np.zeros(shape, dtype=np.uint8)
    reproject(source=src, destination=dirn, src_transform=src_tr, src_crs="EPSG:4326",
              dst_transform=tr, dst_crs="EPSG:32648", resampling=Resampling.nearest,
              dst_nodata=255)
    # 2) 汇水面积（像元面积近似：res²）
    area = np.full(shape, res * res / 1e6, dtype=np.float64)
    upa = d8_accumulate(dirn, area)
    print("upa max km2:", upa.max(), "shape", shape)
    write_geotiff(out / f"upa_{res:g}.tif", upa, tr, "EPSG:32648", nodata=-9999, dtype="float32")
    write_geotiff(out / f"dir_{res:g}.tif", dirn, tr, "EPSG:32648", nodata=255, dtype="uint8")

    # 3) 站点 upa 核验（±10 像元窗口取河道像元最大）
    st_xy = station_xy(sites)
    upa_check = {}
    for sid, (x, y) in st_xy.items():
        c = int((x - tr.c) / res); r = int((tr.f - y) / res)
        if not (0 <= r < shape[0] and 0 <= c < shape[1]):
            upa_check[sid] = None
            continue
        w = upa[max(0, r - 10):r + 11, max(0, c - 10):c + 11]
        # 窗口内最大值（河道像元）
        upa_check[sid] = {"value_km2": float(w.max()), "cell": [r, c]}
    print("station upa:", {k: (v and round(v["value_km2"], 1)) for k, v in upa_check.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
