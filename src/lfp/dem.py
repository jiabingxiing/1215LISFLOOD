"""DEM 裁切、GLO-30 交叉核对与地形预处理。"""
from __future__ import annotations

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window
from scipy.ndimage import binary_dilation, distance_transform_edt, median_filter, minimum_filter

MAIN_DEM = "/data/xiongjiabing/Datasets/0101 五省区DEM/广西/广西.tif"
MERIT_DIR = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"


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


def trim_to_valid_block(dem: np.ndarray, nodata: float, multiple: int = 4):
    """从北端开始，保留连续无 nodata 的最大区块，并向下取整到 multiple。"""
    bad_rows = np.where((dem == nodata).any(axis=1))[0]
    n = dem.shape[0] if len(bad_rows) == 0 else int(bad_rows[0])
    n = n // multiple * multiple
    return dem[:n], n


def read_glo30(shape, transform, tiles: list[str], bounds: tuple[float, float, float, float]):
    """把 GLO-30 拼到目标网格（仅用于交叉核对与垂向诊断）。只读目标域范围内数据。"""
    from rasterio.windows import Window, from_bounds
    dst = np.full(shape, np.nan, dtype=np.float32)
    xmin, ymin, xmax, ymax = bounds
    for tile in tiles:
        with rasterio.open(tile) as ds:
            # bounds 是目标网格 CRS（UTM）下的；窗口必须在瓦片 CRS（经纬度）下算，
            # 否则 from_bounds 得到空窗口（历史 bug：GLO 差分恒为空）。
            from rasterio.warp import transform_bounds
            xmin_t, ymin_t, xmax_t, ymax_t = transform_bounds(
                "EPSG:32648", ds.crs, xmin, ymin, xmax, ymax, densify_pts=21)
            tb = ds.bounds
            if tb.right <= xmin_t or tb.left >= xmax_t or tb.top <= ymin_t or tb.bottom >= ymax_t:
                continue
            win = from_bounds(xmin_t, ymin_t, xmax_t, ymax_t, ds.transform)
            win = win.intersection(Window(0, 0, ds.width, ds.height))
            win = win.round_offsets().round_lengths()
            if win.width < 1 or win.height < 1:
                continue
            arr = ds.read(1, window=win)
            tmp = np.full(shape, np.nan, dtype=np.float32)
            reproject(
                source=arr, destination=tmp,
                src_transform=rasterio.windows.transform(win, ds.transform),
                src_crs=ds.crs, dst_transform=transform, dst_crs="EPSG:32648",
                resampling=Resampling.bilinear, dst_nodata=np.nan,
            )
            take = ~np.isnan(tmp)
            dst[take] = tmp[take]
    return dst


def merit_channel_at(shape, transform, res, upa_threshold: float, cache=None,
                     use_native: bool = True):
    """目标网格上的 MERIT 汇水面积与河道掩膜（upa ≥ 阈值）。

    汇水面积在 MERIT 原生 90 m 网格上累计（D8 拓扑只在原生网格有意义），
    再重采样到目标网格；这是对 PLAN §7.1「最近邻重采样保持 D8 拓扑」的修正：
    方向场重采样不能保持拓扑，必须在原生网格累计。
    """
    import rasterio
    from .river import upa_native, resample_upa
    if cache is None:
        cache = "/data/xiongjiabing/Projects/1215LISFLOOD/data/interim/merit_upa_native.npy"
    upa_src = upa_native(cache, MERIT_DIR)
    with rasterio.open(MERIT_DIR) as ds:
        src_tr = ds.transform
    upa = resample_upa(upa_src, src_tr, shape, transform, "bilinear" if not use_native else "nearest")
    return upa, upa >= upa_threshold


def smooth_terrain(dem: np.ndarray, channel_mask: np.ndarray, slope_thresh: float,
                   kernel: int = 3, protect_px: int = 8) -> np.ndarray:
    """保护河槽的平坦区 3×3 中值平滑（只对坡度小且距河槽 > protect_px 的像元）。"""
    gy, gx = np.gradient(dem.astype(np.float32))
    slope = np.hypot(gx, gy)
    med = median_filter(dem.astype(np.float32), size=kernel, mode="nearest")
    protect = binary_dilation(channel_mask, iterations=protect_px)
    protect |= slope >= slope_thresh
    out = np.where(protect, dem, med)
    return out.astype(dem.dtype)


def fill_channel_pits(dem: np.ndarray, channel_mask: np.ndarray, max_depth: float = 3.0):
    """沿 D8 河道路径填平局部低点（只处理河道像元上的单像元凹点，保留真实汇点）。"""
    from scipy.ndimage import minimum_filter
    mn = minimum_filter(dem, size=3, mode="nearest")
    pit = channel_mask & (dem <= mn)
    raised = 0
    out = dem.copy()
    depth = 0.0
    while pit.any() and depth < max_depth:
        depth += 1.0
        out = np.where(pit, out + 1.0, out)
        raised += int(pit.sum())
        mn = minimum_filter(out, size=3, mode="nearest")
        pit = channel_mask & (out <= mn)
    return out, raised, float(depth)


def residual_stats(diff: np.ndarray, valid: np.ndarray, nodata: float = -9999.0) -> dict:
    """主 DEM−GLO30 差值的系统性偏置与去偏残差分位。

    PLAN §6.6 要求登记 |差|>20 m 的像元；但 DEM 与 GLO-30 之间存在全域
    系统性偏置（本区 median ≈ −24.8 m，各 WorldCover 类别一致，5 km 分块
    中位数均在 −21~−28 m），直接用 |差|>20 会把 92% 的有效像元登记为异常。
    因此以中位数为基准去偏，再按 |残差|>20 m 登记并单独保留偏置量。
    """
    ok = valid & np.isfinite(diff) & (diff != nodata)
    bias = float(np.median(diff[ok]))
    resid = diff - bias
    q = np.nanpercentile(resid[ok], [0.1, 1, 5, 50, 95, 99, 99.9])
    return {
        "bias_m": bias, "resid_pct": {str(p): float(v) for p, v in
                                      zip([0.1, 1, 5, 50, 95, 99, 99.9], q)},
        "neg_pixels": int((ok & (resid < -20)).sum()),
        "pos_pixels": int((ok & (resid > 20)).sum()),
        "resid": resid, "ok": ok,
    }


def anomaly_clusters(resid: np.ndarray, ok: np.ndarray, dem: np.ndarray,
                     transform, crs: str, wc: np.ndarray | None = None,
                     min_cells: int = 20, top: int = 30) -> dict:
    """把去偏后 |残差|>20 m 的像元按 8 邻域聚类，返回负/正异常簇清单。

    每条记录含簇大小、bbox、经纬度质心、残差值域、DEM 值域、upa 最大值与
    WorldCover 类别构成，供人工审核是否掩膜（PLAN §6.6）。
    """
    from scipy import ndimage
    from pyproj import Transformer
    t = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    res = transform.a
    out = {}
    for sign, mask in (("neg", ok & (resid < -20)), ("pos", ok & (resid > 20))):
        lab, n = ndimage.label(mask, structure=np.ones((3, 3)))
        sizes = ndimage.sum(mask, lab, index=np.arange(1, n + 1)).astype(int)
        objs = ndimage.find_objects(lab)
        recs = []
        for k in np.argsort(sizes)[::-1]:
            if sizes[k] < min_cells:
                break
            sl = objs[k]
            rr, cc = np.where(lab[sl] == k + 1)
            r0, c0 = sl[0].start, sl[1].start
            rr = rr + r0; cc = cc + c0
            lon, lat = t.transform(transform.c + (cc + 0.5) * res,
                                   transform.f - (rr + 0.5) * res)
            vals = resid[rr, cc]
            rec = {"n_cells": int(sizes[k]),
                   "bbox_rc": [int(sl[0].start), int(sl[0].stop),
                               int(sl[1].start), int(sl[1].stop)],
                   "centroid_lonlat": [round(float(lon.mean()), 4),
                                       round(float(lat.mean()), 4)],
                   "resid_m": [round(float(vals.min()), 1),
                               round(float(vals.max()), 1)],
                   "dem_m": [float(dem[rr, cc].min()), float(dem[rr, cc].max())]}
            if wc is not None:
                cls, cts = np.unique(wc[rr, cc], return_counts=True)
                rec["wc_counts"] = {int(a): int(b) for a, b in zip(cls, cts)}
            recs.append(rec)
            if len(recs) >= top:
                break
        out[sign] = {"n_clusters": int(n), "n_clusters_ge_min": int((sizes >= min_cells).sum()),
                     "cells_ge_min": int(sizes[sizes >= min_cells].sum()),
                     "top": recs}
    return out


def detect_local_pits(dem: np.ndarray) -> np.ndarray:
    """严格单像元洼地：中心严格低于 8 邻域中的每一个（用最小/最大邻域判定）。

    实现：先取 3x3 邻域最小值（排除自身）——用 8 次平移取最小。
    """
    from scipy.ndimage import minimum_filter
    # 构造不含中心的 8 邻域最小值
    nb = None
    for oy, ox in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
        shifted = np.roll(np.roll(dem, oy, axis=0), ox, axis=1)
        nb = shifted if nb is None else np.minimum(nb, shifted)
    return dem < nb
