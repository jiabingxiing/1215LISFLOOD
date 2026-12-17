"""PLAN22 河槽静态几何审计（只读；不修改生产几何）。

功能：
- 沿 MERIT D8 主河道（从在妙站 native start 向下游）建立里程桩（chainage）；
- 固定弧长采样原始 DEM、烧槽床面、D、W、纵坡；
- 中心线到烧槽走廊/GRWL 的偏距、走廊连通性、走廊独有区段（~channel_mask）；
- 站点横断面（与局部主流方向正交）提取原始/烧槽 DEM、槽底、岸顶；
- DEM 与 GLO-30 差值按 WorldCover 地表类型分层统计；
- 异常点（反坡、台阶、异常深槽、走廊独有、断裂/孤立斑块）输出。
"""
from __future__ import annotations

import numpy as np
import rasterio
from pyproj import Transformer
from scipy.ndimage import distance_transform_edt, label
from scipy.spatial import cKDTree

from .channel import D8_OFFSETS

RES = 12.5


def load_d8(path: str):
    with rasterio.open(path) as ds:
        return ds.read(1), ds.transform


def trace_main_chainage(native_start, dirn, native_transform, transform,
                        shape, max_km: float = 300.0):
    """从 native D8 起点向下游追踪，带循环/域边界保护。

    返回 dict: x, y, z_native_index (row,col), chainage_km, rows, cols (目标网格)。
    """
    ny, nx = shape
    nr, nc = int(native_start[0]), int(native_start[1])
    towgs = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    seen = set()
    xs, ys, ch = [], [], []
    along = 0.0
    prev = None
    for _ in range(100000):
        key = (nr, nc)
        if key in seen:
            break
        if not (0 <= nr < dirn.shape[0] and 0 <= nc < dirn.shape[1]):
            break
        seen.add(key)
        lon = native_transform.c + (nc + 0.5) * native_transform.a
        lat = native_transform.f + (nr + 0.5) * native_transform.e
        x, y = towgs.transform(lon, lat)
        r = int((transform.f - y) / abs(transform.e))
        c = int((x - transform.c) / abs(transform.a))
        if not (0 <= r < ny and 0 <= c < nx):
            break
        if prev is not None:
            along += float(np.hypot(x - prev[0], y - prev[1])) / 1000.0
        xs.append(x); ys.append(y); ch.append(along)
        prev = (x, y)
        if along > max_km:
            break
        d = int(dirn[nr, nc])
        if d not in D8_OFFSETS:
            break
        dr, dc = D8_OFFSETS[d]
        nr += dr; nc += dc
    xs = np.asarray(xs); ys = np.asarray(ys); ch = np.asarray(ch)
    rows = np.clip(np.floor((transform.f - ys) / abs(transform.e)).astype(int), 0, ny - 1)
    cols = np.clip(np.floor((xs - transform.c) / abs(transform.a)).astype(int), 0, nx - 1)
    return dict(x=xs, y=ys, chainage_km=ch, rows=rows, cols=cols)


def sample_profile(chain, arrays: dict, step_m: float = 250.0):
    """按固定弧长采样：chain 提供 x,y,chainage_km；arrays 为 {name: 2D 栅格}。"""
    if chain["x"].size == 0:
        return {}
    d = chain["chainage_km"]
    targets = np.arange(0.0, d[-1], step_m / 1000.0)
    xs = np.interp(targets, d, chain["x"])
    ys = np.interp(targets, d, chain["y"])
    out = {"chainage_km": targets, "x": xs, "y": ys}
    tree = cKDTree(np.c_[chain["x"], chain["y"]])
    _, k = tree.query(np.c_[xs, ys])
    out["trace_row"] = chain["rows"][k]
    out["trace_col"] = chain["cols"][k]
    return out


def centerline_offsets(cl_mask, corridor, transform, grwl_mask=None):
    """中心线到走廊/GRWL 的偏距统计。

    corridor 由中心线距离 ≤ W/2 生成，因此中心线到走廊的距离为 0；
    这里统计的是：中心线格是否落在 GRWL 常水带、走廊格是否落在 GRWL 常水带，
    以及走廊独有（走廊但不在 channel_mask）区的距离分布。
    """
    res = abs(transform.a)
    dist_cor = distance_transform_edt(~corridor) * res
    ys, xs = np.where(cl_mask)
    out = {"n_centerline_cells": int(ys.size)}
    out["cl_to_corridor_m"] = _pct(dist_cor[ys, xs]) if ys.size else None
    if grwl_mask is not None:
        out["cl_in_grwl_pct"] = round(100.0 * grwl_mask[ys, xs].mean(), 2) if ys.size else None
        out["corridor_in_grwl_pct"] = round(100.0 * grwl_mask[corridor].mean(), 2)
        out["corridor_not_grwl_cells"] = int((corridor & ~grwl_mask).sum())
    out["corridor_cells"] = int(corridor.sum())
    return out


def _pct(a, ps=(50, 90, 95, 100)):
    if a is None or len(a) == 0:
        return None
    return {f"p{p}": round(float(np.percentile(a, p)), 2) for p in ps}


def connectivity(mask, structure=None):
    """连通分量统计（默认 8 邻域）。"""
    if structure is None:
        structure = np.ones((3, 3), dtype=int)
    lab, n = label(mask, structure=structure)
    if n == 0:
        return dict(n_components=0, largest=0, sizes=[])
    sizes = np.bincount(lab.ravel())[1:]
    order = np.argsort(-sizes)
    return dict(n_components=int(n), largest=int(sizes.max()),
                n_ge_100=int((sizes >= 100).sum()),
                n_le_10=int((sizes <= 10).sum()),
                sizes=[int(s) for s in sizes[order][:20]],
                labels=lab)


def cross_section(chain, station_row, station_col, transform, arrays: dict,
                  half_width_m: float = 400.0, step_m: float = 12.5):
    """在站点最近中心线格处取与局部主流方向正交的横断面。

    局部主流方向由 chain 上最近点前后各 ~500 m 的连线给出。
    """
    x0 = transform.c + (station_col + 0.5) * abs(transform.a)
    y0 = transform.f - (station_row + 0.5) * abs(transform.e)
    tree = cKDTree(np.c_[chain["x"], chain["y"]])
    _, k = tree.query([x0, y0])
    k0, k1 = max(0, k - 10), min(len(chain["x"]) - 1, k + 10)
    dx = chain["x"][k1] - chain["x"][k0]
    dy = chain["y"][k1] - chain["y"][k0]
    norm = np.hypot(dx, dy)
    if norm < 1e-9:
        return None
    tx, ty = dx / norm, dy / norm
    # 法向（左岸为正）
    nx, ny = -ty, tx
    s = np.arange(-half_width_m, half_width_m + 1e-9, step_m)
    xs = x0 + nx * s
    ys = y0 + ny * s
    rows = np.floor((transform.f - ys) / abs(transform.e)).astype(int)
    cols = np.floor((xs - transform.c) / abs(transform.a)).astype(int)
    ok = (rows >= 0) & (rows < arrays[list(arrays)[0]].shape[0]) & \
         (cols >= 0) & (cols < arrays[list(arrays)[0]].shape[1])
    out = {"offset_m": s[ok], "x": xs[ok], "y": ys[ok],
           "row": rows[ok], "col": cols[ok]}
    for name, a in arrays.items():
        out[name] = a[rows[ok], cols[ok]]
    return out


def bed_profile_continuity(chainage_km, bed_m, jump_threshold_m: float = 2.0):
    """检查控制点连接处是否有非预期跳变/反坡。

    返回 dict: n_reverse（相邻上升 > 0.5 m）、n_jump（|Δ| > 阈值）、
    max_rise_m、max_drop_m。
    """
    import numpy as np
    km = np.asarray(chainage_km, float)
    z = np.asarray(bed_m, float)
    ok = np.isfinite(km) & np.isfinite(z)
    km, z = km[ok], z[ok]
    if z.size < 2:
        return dict(n_reverse=0, n_jump=0, max_rise_m=0.0, max_drop_m=0.0)
    dz = np.diff(z)
    return dict(n_reverse=int((dz > 0.5).sum()),
                n_jump=int((np.abs(dz) > jump_threshold_m).sum()),
                max_rise_m=float(dz.max()), max_drop_m=float(dz.min()))
