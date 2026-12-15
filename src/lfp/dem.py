"""DEM 裁切、GLO-30 补齐与地形预处理。"""
from __future__ import annotations

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window
from scipy.ndimage import median_filter, minimum_filter

MAIN_DEM = "/data/xiongjiabing/Datasets/0101 五省区DEM/广西/广西.tif"
GLO30_DIR = "/data/xiongjiabing/Datasets/0101 五省区DEM/广西/glo30"


def aoi_utm_bbox(aoi: dict, crs: str) -> tuple[float, float, float, float]:
    t = Transformer.from_crs(4326, crs, always_xy=True)
    xs, ys = [], []
    for lon in (aoi["lon_min"], aoi["lon_max"]):
        for lat in (aoi["lat_min"], aoi["lat_max"]):
            x, y = t.transform(lon, lat)
            xs.append(x)
            ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def aligned_bounds(aoi: dict, crs: str, res: float):
    with rasterio.open(MAIN_DEM) as ds:
        t = ds.transform
        xmin, ymin, xmax, ymax = aoi_utm_bbox(aoi, crs)
        left = t.c + np.floor((xmin - t.c) / res) * res
        top = t.f + np.ceil((ymax - t.f) / res) * res
        right = left + np.ceil((xmax - left) / res) * res
        bottom = top - np.ceil((top - ymin) / res) * res
    return float(left), float(bottom), float(right), float(top)


def clip_main_dem(aoi: dict, crs: str, res: float, max_cells: int = 80_000_000):
    """裁切主 DEM，窗口与原生网格对齐。返回 (array, transform, nodata)。"""
    left, bottom, right, top = aligned_bounds(aoi, crs, res)
    with rasterio.open(MAIN_DEM) as ds:
        if ds.crs.to_string() != crs:
            raise ValueError(f"主 DEM CRS {ds.crs} != {crs}")
        if abs(ds.res[0] - res) > 1e-6:
            raise ValueError(f"主 DEM 分辨率 {ds.res} != {res}")
        t = ds.transform
        win = Window.from_slices(
            (int(round((t.f - top) / res)), int(round((t.f - bottom) / res))),
            (int(round((left - t.c) / res)), int(round((right - t.c) / res))),
        )
        if win.height * win.width > max_cells:
            raise ValueError(f"AOI 栅格过大：{win.height}x{win.width}")
        arr = ds.read(1, window=win)
        nodata = ds.nodata
        transform = rasterio.windows.transform(win, t)
    return arr, transform, nodata


def read_glo30(aoi: dict, crs: str, shape, transform, tiles: list[str]) -> np.ndarray:
    """把 GLO-30 拼到目标网格（仅用于交叉核对与垂向诊断）。"""
    dst = np.full(shape, np.nan, dtype=np.float32)
    for tile in tiles:
        with rasterio.open(tile) as ds:
            tmp = np.full(shape, np.nan, dtype=np.float32)
            reproject(
                source=rasterio.band(ds, 1), destination=tmp,
                src_transform=ds.transform, src_crs=ds.crs,
                dst_transform=transform, dst_crs=crs,
                resampling=Resampling.bilinear, dst_nodata=np.nan,
            )
            take = ~np.isnan(tmp)
            dst[take] = tmp[take]
    return dst


def smooth_terrain(dem: np.ndarray, channel_mask: np.ndarray, slope_thresh: float,
                   kernel: int = 3) -> np.ndarray:
    """保护河槽的平坦区 3×3 中值平滑（只对坡度小且远离河槽的像元）。"""
    gy, gx = np.gradient(dem.astype(np.float64))
    slope = np.hypot(gx, gy)
    med = median_filter(dem.astype(np.float64), size=kernel, mode="nearest")
    protect = channel_mask | (slope >= slope_thresh)
    out = np.where(protect, dem, med)
    return out.astype(dem.dtype)


def detect_false_pits(dem: np.ndarray, flow_dir: np.ndarray | None = None) -> np.ndarray:
    """识别伪洼地：像元不高于其 8 邻域且非有效汇点（D8=0 为真实汇点）。"""
    mn = minimum_filter(dem, size=3, mode="nearest")
    pits = dem <= mn
    if flow_dir is not None:
        pits &= (flow_dir != 0) & (flow_dir < 128)
    return pits
