"""WorldCover 2021 分类读取（S2 异常登记用与 S6 糙率用共用）。"""
from __future__ import annotations

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject

WC_TILES = [
    "/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/"
    "data/raw/worldcover/N21E105.tif",
    "/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/"
    "data/raw/worldcover/N21E108.tif",
]

# 注意：Manning n 映射的唯一来源是 `config/roughness.yaml`（S6 已修正林地 0.100 等）。
# 本模块只负责读取类别（`read_worldcover`），不再持有 n 映射副本——旧副本曾把
# 林地写成 0.035（PLAN §10.1 要求 0.080–0.120），是已修缺陷，不得再引入第二份。


def read_worldcover(shape, transform, crs, tiles: list[str] | None = None) -> np.ndarray:
    """把 WorldCover 瓦片重采样到目标网格（最近邻），返回类别数组（0=无数据）。"""
    cls = np.zeros(shape, dtype=np.uint8)
    for p in (tiles or WC_TILES):
        with rasterio.open(p) as ds:
            tmp = np.zeros(shape, dtype=np.uint8)
            reproject(source=rasterio.band(ds, 1), destination=tmp,
                      src_transform=ds.transform, src_crs=ds.crs,
                      dst_transform=transform, dst_crs=crs,
                      resampling=Resampling.nearest, dst_nodata=0)
            take = tmp > 0
            cls[take] = tmp[take]
    return cls
