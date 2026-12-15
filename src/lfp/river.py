"""MERIT D8 汇流累积、河网提取与 GRWL 宽度。"""
from __future__ import annotations

import numpy as np
from numba import njit

# 以下数组与 MERIT D8 编码 [1,2,4,8,16,32,64,128] 对应（行向南为正）
_DR = np.array([0, 1, 1, 1, 0, -1, -1, -1], dtype=np.int32)
_DC = np.array([1, 1, 0, -1, -1, -1, 0, 1], dtype=np.int32)


@njit(cache=True)
def _code_to_k(d: int) -> int:
    for k in range(8):
        if d == (1 << k):
            return k
    return -1


@njit(cache=True)
def _d8_accumulate(dirn: np.ndarray, area_km2: np.ndarray) -> np.ndarray:
    ny, nx = dirn.shape
    n = ny * nx
    dflat = dirn.reshape(n)
    upa = area_km2.reshape(n).astype(np.float64).copy()
    down = np.full(n, -1, dtype=np.int32)
    indeg = np.zeros(n, dtype=np.int32)
    for i in range(n):
        d = int(dflat[i])
        if d <= 0 or d >= 247:
            continue
        k = _code_to_k(d)
        if k < 0:
            continue
        r = i // nx + _DR[k]
        c = i % nx + _DC[k]
        if r < 0 or r >= ny or c < 0 or c >= nx:
            continue
        j = r * nx + c
        down[i] = j
        indeg[j] += 1
    queue = np.empty(n, dtype=np.int32)
    head = 0
    tail = 0
    for i in range(n):
        if indeg[i] == 0:
            queue[tail] = i
            tail += 1
    while head < tail:
        i = queue[head]
        head += 1
        j = down[i]
        if j >= 0:
            upa[j] += upa[i]
            indeg[j] -= 1
            if indeg[j] == 0:
                queue[tail] = j
                tail += 1
    return upa.reshape(ny, nx)


def d8_accumulate(dirn: np.ndarray, area_km2: np.ndarray) -> np.ndarray:
    """拓扑排序一次累计上游汇水面积（输入像元面积 km²）。"""
    return _d8_accumulate(dirn.astype(np.uint8), area_km2.astype(np.float32))


def cell_area_km2_deg(shape, transform) -> np.ndarray:
    R = 6371.0088
    lat = transform.f - (np.arange(shape[0]) + 0.5) * abs(transform.e)
    dlon = np.deg2rad(abs(transform.a))
    dlat = np.deg2rad(abs(transform.e))
    rows = (R * dlon * np.cos(np.deg2rad(lat)) * R * dlat).astype(np.float64)
    return np.repeat(rows[:, None], shape[1], axis=1)


def resample_nearest(arr: np.ndarray, transform, out_shape, out_transform) -> np.ndarray:
    """栅格最近邻重采样到目标网格（用坐标查询，避免引入 warp 依赖）。"""
    ny, nx = out_shape
    rows = np.arange(ny) + 0.5
    cols = np.arange(nx) + 0.5
    xs = out_transform.c + cols * out_transform.a
    ys = out_transform.f + rows * out_transform.e
    src_c = np.floor((xs - transform.c) / transform.a).astype(int)
    src_r = np.floor((ys - transform.f) / transform.e).astype(int)
    src_r = np.clip(src_r, 0, arr.shape[0] - 1)
    src_c = np.clip(src_c, 0, arr.shape[1] - 1)
    return arr[np.ix_(src_r, src_c)]


def upa_native(cache: str, dirn_path: str):
    """在 MERIT 原生 90 m 网格上累计汇水面积（结果缓存为 .npy）。

    说明：直接把 D8 方向最近邻重采样到 12.5 m 会破坏拓扑（实测最大 upa 仅
    86 km²，而原生网格 6xxx km²），因此先在原生网格累计，再把 upa 场重采样。
    """
    import os
    import rasterio
    if os.path.exists(cache):
        return np.load(cache)
    with rasterio.open(dirn_path) as ds:
        dirn = ds.read(1)
        tr = ds.transform
    area = cell_area_km2_deg(dirn.shape, tr)
    upa = d8_accumulate(dirn, area)
    np.save(cache, upa)
    return upa


def resample_upa(upa: np.ndarray, src_transform, shape, dst_transform,
                 resampling: str = "nearest") -> np.ndarray:
    """把原生 upa 场重采样到目标网格。"""
    from rasterio.warp import Resampling, reproject
    dst = np.full(shape, 0.0, dtype=np.float32)
    reproject(source=upa.astype(np.float32), destination=dst,
              src_transform=src_transform, src_crs="EPSG:4326",
              dst_transform=dst_transform, dst_crs="EPSG:32648",
              resampling=Resampling.bilinear if resampling == "bilinear" else Resampling.nearest,
              dst_nodata=0.0)
    return dst
