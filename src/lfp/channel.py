"""河网提取、GRWL 河宽与河槽几何（S3 定稿）。

几何来源与口径（见 config/channel.yaml、reports/terrain_and_channel.md）：

* 中心线：MERIT 原生 D8 网格上 upa≥阈值的单元中心，每条 D8 链接按
  ``link_step_m`` 加密成折线，再落到目标网格。**不使用** GRWL 掩膜脊线
  （脊线到 GRWL 点 p50 23.1 m，会系统性偏移）。
* 河宽：中心线格 500 m 球内 GRWL 点（upa 比 0.5–2、lakeFlag=0）中位宽；
  无点处用 W=a·upa^0.5（a 由 50≤upa≤2000 的 GRWL 点拟合），clip 30–400 m。
* 满槽深：站点 Z–Q 低水段反解梯形断面（底宽 0.3W、每侧边墙水平投影 0.35W）
  的水深 D；坡度用 DEM 0–20 km Theil–Sen。三站 D 按 upa 插值，两端 D∝upa^0.3。
* 烧槽：仅走廊（距中心线 ≤ W/2）内下切，槽底（≤0.15W）满深、两侧线性减到 0；
  只降低不抬高（``min(dem - D·taper, dem)``）。
"""
from __future__ import annotations

import numpy as np
import rasterio
import shapefile
from pyproj import Transformer
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree
from scipy.stats import theilslopes

GRWL_VECTOR = "/data/xiongjiabing/Datasets/洪涝相关数据/GRWL_vector_V01.01/NF48.shp"
GRWL_MASK = "/data/xiongjiabing/Datasets/洪涝相关数据/GRWL_mask_V01.01/NF48.tif"
MERIT_DIR = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"

# D8 编码 -> (drow, dcol)，行向南为正
D8_OFFSETS = {1: (0, 1), 2: (1, 1), 4: (1, 0), 8: (1, -1),
              16: (0, -1), 32: (-1, -1), 64: (-1, 0), 128: (-1, 1)}


# --------------------------------------------------------------------------
# 基础 I/O
# --------------------------------------------------------------------------
def load_grwl_points(aoi: dict | None = None) -> np.ndarray:
    """读取 GRWL 逐点记录（[lon, lat, width_m, lakeFlag]）；aoi 给定时先按 bbox 筛。"""
    r = shapefile.Reader(GRWL_VECTOR)
    fields = [f[0] for f in r.fields[1:]]
    i_lon, i_lat = fields.index("lon"), fields.index("lat")
    i_w, i_lake = fields.index("width_m"), fields.index("lakeFlag")
    recs = np.array(r.records(), dtype=float)
    cols = [i_lon, i_lat, i_w, i_lake]
    if aoi is not None:
        lon, lat = recs[:, i_lon], recs[:, i_lat]
        m = ((lon >= aoi["lon_min"]) & (lon <= aoi["lon_max"])
             & (lat >= aoi["lat_min"]) & (lat <= aoi["lat_max"]))
        recs = recs[m]
    return recs[:, cols]


def read_grwl_mask_on_grid(shape, transform, crs="EPSG:32648") -> np.ndarray:
    """把 GRWL 30 m 水体掩膜最近邻重采样到目标网格（返回原 DN 值）。"""
    from rasterio.warp import Resampling, reproject
    dst = np.zeros(shape, dtype=np.uint8)
    with rasterio.open(GRWL_MASK) as ds:
        reproject(source=rasterio.band(ds, 1), destination=dst,
                  src_transform=ds.transform, src_crs=ds.crs,
                  dst_transform=transform, dst_crs=crs,
                  resampling=Resampling.nearest, dst_nodata=0)
    return dst


def extract_channel(upa: np.ndarray, threshold: float) -> np.ndarray:
    return upa >= threshold


# --------------------------------------------------------------------------
# D8 中心线
# --------------------------------------------------------------------------
def _grid_lonlat_bounds(shape, transform):
    inv = Transformer.from_crs(transform_crs(transform), "EPSG:4326", always_xy=True)
    xmin = transform.c
    ymax = transform.f
    xmax = xmin + shape[1] * abs(transform.a)
    ymin = ymax - shape[0] * abs(transform.e)
    lons, lats = [], []
    for x, y in [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]:
        lo, la = inv.transform(x, y)
        lons.append(lo)
        lats.append(la)
    return min(lons), min(lats), max(lons), max(lats)


def transform_crs(transform) -> str:
    # 目标网格固定 EPSG:32648（config/grid.yaml），这里不依赖 rasterio dataset
    return "EPSG:32648"


def d8_centerline(shape, transform, dirn: np.ndarray, upa_native: np.ndarray,
                  native_transform, min_upa_km2: float = 50.0,
                  link_step_m: float = 20.0):
    """把 MERIT 原生 D8 河网落到目标网格，返回 (ridge 掩膜, 东向, 北向单位向量)。

    方向向量在每个落到网格的中心线格上由该原生格的 D8 下游方向给出，供横向
    宽度/横断面统计使用；未落到的中心线格用最近原生中心线格的方向填充。
    """
    ny, nx = shape
    lon0, lat0, lon1, lat1 = _grid_lonlat_bounds(shape, transform)
    src_x0, src_y0 = native_transform.c, native_transform.f
    sx, sy = abs(native_transform.a), abs(native_transform.e)
    nc0 = int((lon0 - src_x0) / sx) - 2
    nc1 = int((lon1 - src_x0) / sx) + 3
    nr0 = int((src_y0 - lat1) / sy) - 2
    nr1 = int((src_y0 - lat0) / sy) + 3
    nc0, nr0 = max(nc0, 0), max(nr0, 0)
    nc1, nr1 = min(nc1, dirn.shape[1]), min(nr1, dirn.shape[0])
    sub = upa_native[nr0:nr1, nc0:nc1]
    rr, cc = np.where(sub >= min_upa_km2)
    if len(rr) == 0:
        raise ValueError("D8 中心线为空：检查 upa 阈值与窗口")
    rrc, ccc = rr + nr0, cc + nc0

    towgs = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)

    def native_to_utm(rows, cols):
        lon = src_x0 + (cols + 0.5) * native_transform.a
        lat = src_y0 + (rows + 0.5) * native_transform.e
        return towgs.transform(lon, lat)

    X, Y = native_to_utm(rrc, ccc)
    gc = np.floor((X - transform.c) / abs(transform.a)).astype(int)
    gr = np.floor((transform.f - Y) / abs(transform.e)).astype(int)
    ok = (gc >= 0) & (gc < nx) & (gr >= 0) & (gr < ny)
    cl = np.zeros(shape, dtype=bool)
    # 只收域内格；方向场的“锚点”也只用这些格
    cl[gr[ok], gc[ok]] = True
    dir_x = np.zeros(shape, dtype=np.float32)
    dir_y = np.zeros(shape, dtype=np.float32)

    # 每条链接向下游走 link_step_m 的加密线（按目标网格落格）
    dcode = dirn[rrc, ccc]
    dr = np.zeros(len(rrc), dtype=float)
    dc = np.zeros(len(rrc), dtype=float)
    for code, (a, b) in D8_OFFSETS.items():
        mm = dcode == code
        dr[mm] = a
        dc[mm] = b
    X2, Y2 = native_to_utm(rrc + dr, ccc + dc)
    ve, vn = X2 - X, Y2 - Y
    length = np.hypot(ve, vn)
    for k in np.where(ok)[0]:
        if length[k] > 0:
            dir_x[gr[k], gc[k]] = ve[k] / length[k]
            dir_y[gr[k], gc[k]] = vn[k] / length[k]
    nstep = np.clip(np.ceil(length / link_step_m), 1, 30).astype(int)
    for s in range(1, 31):
        sel = nstep >= s
        if not sel.any():
            continue
        t = s / nstep[sel]
        Xs = X[sel] + ve[sel] * t
        Ys = Y[sel] + vn[sel] * t
        cccx = np.floor((Xs - transform.c) / abs(transform.a)).astype(int)
        rrry = np.floor((transform.f - Ys) / abs(transform.e)).astype(int)
        o = (cccx >= 0) & (cccx < nx) & (rrry >= 0) & (rrry < ny)
        cl[rrry[o], cccx[o]] = True

    # 方向场：中心线上未直接落到的格用最近原生中心线格方向
    anchor = np.zeros(shape, dtype=bool)
    anchor[gr[ok], gc[ok]] = True
    _, ind = distance_transform_edt(~anchor, return_indices=True)
    dir_x = dir_x[ind[0], ind[1]]
    dir_y = dir_y[ind[0], ind[1]]
    return cl, dir_x, dir_y


def nearest_centerline_cell(cl_mask: np.ndarray, transform, lon: float, lat: float):
    """站址到最近中心线格：返回 (距离 m, 行, 列, 该格 x, y)。"""
    towgs = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    x, y = towgs.transform(lon, lat)
    ys, xs = np.where(cl_mask)
    cx = transform.c + (xs + 0.5) * abs(transform.a)
    cy = transform.f - (ys + 0.5) * abs(transform.e)
    tree = cKDTree(np.c_[cx, cy])
    d, k = tree.query([x, y])
    k = int(k)
    return float(d), int(ys[k]), int(xs[k]), float(cx[k]), float(cy[k])


# --------------------------------------------------------------------------
# 宽度
# --------------------------------------------------------------------------
def grwl_guard_width(cl_mask, upa, transform, points, radius_m=500.0,
                     upa_ratio=(0.5, 2.0), min_points=2, min_w=30.0, max_w=400.0):
    """中心线格上的 GRWL 宽度（球内同量级 upa、非湖点中位），无点处为 NaN。

    返回 (width_at_cl 同 shape, n_points 同 shape, fallback_mask)。
    宽度只在中心线格上有值；其余格由 build_bed 用最近中心线格传播。
    """
    towgs = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    gx, gy = towgs.transform(points[:, 0], points[:, 1])
    gw, gk = points[:, 2], points[:, 3]
    shape = upa.shape
    ys, xs = np.where(cl_mask)
    cx = transform.c + (xs + 0.5) * abs(transform.a)
    cy = transform.f - (ys + 0.5) * abs(transform.e)
    # GRWL 点先投到网格上取 upa（只取域内点做 guard）
    gc = np.floor((gx - transform.c) / abs(transform.a)).astype(int)
    gr = np.floor((transform.f - gy) / abs(transform.e)).astype(int)
    inside = (gc >= 0) & (gc < shape[1]) & (gr >= 0) & (gr < shape[0])
    gupa = np.zeros(len(gx), dtype=float)
    gupa[inside] = upa[gr[inside], gc[inside]]
    tree = cKDTree(np.c_[gx, gy])
    idx = tree.query_ball_point(np.c_[cx, cy], r=radius_m, workers=-1)
    w = np.full(len(ys), np.nan)
    npts = np.zeros(len(ys), dtype=int)
    lo, hi = upa_ratio
    for k, ii in enumerate(idx):
        if len(ii) == 0:
            continue
        ii = np.asarray(ii)
        u0 = max(float(upa[ys[k], xs[k]]), 1e-9)
        ratio = gupa[ii] / u0
        keep = (ratio >= lo) & (ratio <= hi) & (gk[ii] == 0)
        npts[k] = int(keep.sum())
        if npts[k] >= min_points:
            w[k] = float(np.median(gw[ii][keep]))
    W = np.zeros(shape, dtype=np.float32)
    N = np.zeros(shape, dtype=np.int32)
    W[ys, xs] = np.where(np.isfinite(w), np.clip(w, min_w, max_w), np.nan)
    N[ys, xs] = npts
    fallback = np.zeros(shape, dtype=bool)
    fallback[ys, xs] = ~np.isfinite(w)
    return W, N, fallback


def grwl_mask_perpendicular_width(cl_mask, dir_x, dir_y, transform, river_mask,
                                  max_half_cells: int = 32):
    """中心线格沿法向探测 GRWL 常水带宽度（仅用于宽度审核，不用于烧槽）。"""
    ys, xs = np.where(cl_mask)
    res = abs(transform.a)
    n_e = -dir_y[ys, xs]
    n_n = dir_x[ys, xs]
    xc = transform.c + (xs + 0.5) * res
    yc = transform.f - (ys + 0.5) * res
    last_l = np.zeros(len(ys), dtype=int)
    last_r = np.zeros(len(ys), dtype=int)
    for k in range(1, max_half_cells + 1):
        for sgn, arr in ((1, last_l), (-1, last_r)):
            Xs = xc + sgn * k * res * n_e
            Ys = yc + sgn * k * res * n_n
            cc = np.floor((Xs - transform.c) / res).astype(int)
            rr = np.floor((transform.f - Ys) / res).astype(int)
            o = (cc >= 0) & (cc < river_mask.shape[1]) & (rr >= 0) & (rr < river_mask.shape[0])
            hit = np.zeros(len(ys), dtype=bool)
            hit[o] = river_mask[rr[o], cc[o]]
            arr[hit] = k
    W = np.zeros(cl_mask.shape, dtype=np.float32)
    W[ys, xs] = 2 * np.maximum(last_l, last_r) * res + res
    return W


# --------------------------------------------------------------------------
# 满槽深与坡度
# --------------------------------------------------------------------------
def q_trapezoid(W, D, slope, n, depth, bottom_ratio=0.3, wall_ratio=0.35):
    """梯形断面 Manning 流量（Q 为给定水深 depth 时的值）。"""
    b = bottom_ratio * W
    m = wall_ratio * W / D          # 每侧边墙水平投影 / 水深
    A = b * depth + m * depth ** 2
    P = b + 2 * depth * np.sqrt(1 + m ** 2)
    return (1.0 / n) * A * (A / P) ** (2.0 / 3.0) * np.sqrt(max(slope, 1e-12))


def binned_zq(z, q, dz=0.25, min_points=2):
    """按水位 0.25 m 分箱取中位 Q（binned rating curve）。"""
    edges = np.arange(np.floor(z.min() / dz) * dz,
                      np.ceil(z.max() / dz) * dz + dz, dz)
    idx = np.digitize(z, edges)
    zc, qc = [], []
    for k in range(1, len(edges)):
        m = idx == k
        if m.sum() >= min_points:
            zc.append(np.median(z[m]))
            qc.append(np.median(q[m]))
    return np.asarray(zc), np.asarray(qc)


def hinge_kink(zc, qc, min_side=4):
    """binned Z–Q 上连续折线（左线性 + 右折线）最小残差拐点。

    返回 (z_break, q_break)。要求拐点后斜率更陡（漫滩/出槽），否则返回 None。
    """
    best = None
    for k in range(min_side, len(zc) - min_side):
        zb = zc[k]
        X = np.c_[np.ones_like(zc), zc, np.maximum(zc - zb, 0.0)]
        beta, *_ = np.linalg.lstsq(X, qc, rcond=None)
        if beta[2] <= 0:
            continue
        r = qc - X @ beta
        rss = float(r @ r)
        if best is None or rss < best[0]:
            best = (rss, zb, float(beta[0] + beta[1] * zb))
    if best is None:
        return None
    return float(best[1]), best[2]


def trace_d8(native_row, native_col, dirn, native_transform, raster, transform, max_km=50.0):
    """沿 D8 从原生格起点向下游追踪，返回 [(x, y, z)], 累计距离 km。"""
    towgs = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    nr, nc = int(native_row), int(native_col)
    xs, ys, zs = [], [], []
    along = 0.0
    prev = None
    for _ in range(200000):
        if not (0 <= nr < dirn.shape[0] and 0 <= nc < dirn.shape[1]):
            break
        lon = native_transform.c + (nc + 0.5) * native_transform.a
        lat = native_transform.f + (nr + 0.5) * native_transform.e
        x, y = towgs.transform(lon, lat)
        r = int((transform.f - y) / abs(transform.e))
        c = int((x - transform.c) / abs(transform.a))
        xs.append(x)
        ys.append(y)
        zs.append(float(raster[r, c]) if 0 <= r < raster.shape[0] and 0 <= c < raster.shape[1] else np.nan)
        if prev is not None:
            along += float(np.hypot(x - prev[0], y - prev[1])) / 1000.0
        prev = (x, y)
        if along > max_km * 1.25:
            break
        d = int(dirn[nr, nc])
        if d not in D8_OFFSETS:
            break
        dr, dc = D8_OFFSETS[d]
        nr += dr
        nc += dc
    xs, ys, zs = np.asarray(xs), np.asarray(ys), np.asarray(zs)
    dist = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(xs), np.diff(ys)))]) / 1000.0
    return np.c_[xs, ys, zs], dist


def theil_sen_slope(profile, dist_km, max_km):
    """Theil–Sen 河段坡降（m/m），只用 0–max_km 段。"""
    m = dist_km <= max_km
    if m.sum() < 3:
        return 0.0
    return float(-theilslopes(profile[m, 2], dist_km[m]).slope / 1000.0)


def station_native_start(row, col, native_transform, transform):
    """目标网格中心线格 -> 最近的原生 D8 起点格。"""
    inv = Transformer.from_crs("EPSG:32648", "EPSG:4326", always_xy=True)
    lon, lat = inv.transform(transform.c + (col + 0.5) * abs(transform.a),
                             transform.f - (row + 0.5) * abs(transform.e))
    nr = int((lat - native_transform.f) / native_transform.e)
    nc = int((lon - native_transform.c) / native_transform.a)
    return nr, nc


def fit_bankfull_depth(z, q, z_bankfull, W, slope, n, bottom_ratio=0.3,
                       wall_ratio=0.35, dmin=0.5, dmax=12.0):
    """在低水段（Z ≤ z_bankfull）反解满槽深 D。

    模型：水深 h = Z − (z_bankfull − D)，断面底宽 0.3W、边坡 wall_ratio·W/D；
    对数残差 soft-L1。返回 D。
    """
    from scipy.optimize import least_squares
    zc, qc = binned_zq(np.asarray(z, float), np.asarray(q, float))
    low = zc <= z_bankfull
    if low.sum() < 4:
        raise ValueError("低水段分箱不足 4 个，无法反解 D")
    zc, qc = zc[low], qc[low]

    def resid(p):
        D = float(np.clip(p[0], dmin, dmax))
        h = np.maximum(zc - (z_bankfull - D), 1e-4)
        qm = q_trapezoid(W, D, slope, n, h, bottom_ratio, wall_ratio)
        return np.log(np.maximum(qm, 1.0)) - np.log(qc)

    out = least_squares(resid, [6.0], bounds=([dmin], [dmax]),
                        loss="soft_l1", f_scale=0.15)
    return float(out.x[0])


def depth_field(upa, anchors: dict, exponent: float = 0.3, dmin: float = 1.0,
                dmax: float = 12.0):
    """按 upa 在三站锚点间对数线性插值，两端 D∝upa^exponent 外推。"""
    keys = sorted(anchors, key=lambda k: anchors[k][0])
    u = [anchors[k][0] for k in keys]
    d = [anchors[k][1] for k in keys]
    out = np.zeros(upa.shape, dtype=np.float32)
    lo = upa <= u[0]
    out[lo] = d[0] * (np.maximum(upa[lo], 1.0) / u[0]) ** exponent
    hi = upa >= u[-1]
    out[hi] = d[-1] * (np.maximum(upa[hi], 1.0) / u[-1]) ** exponent
    for a, b in zip(keys[:-1], keys[1:]):
        m = (upa > anchors[a][0]) & (upa < anchors[b][0])
        t = ((np.log(upa[m]) - np.log(anchors[a][0]))
             / (np.log(anchors[b][0]) - np.log(anchors[a][0])))
        out[m] = np.exp(np.log(anchors[a][1]) + t * (np.log(anchors[b][1]) - np.log(anchors[a][1])))
    # 中间锚点的 upa 恰好等于站点值时，上面的开区间不含该值（2026-12-15 发现：
    # 那堪锚点格被赋 0 → clip 成 1.0 m）。锚点格必须直接赋反演值。
    for k in keys:
        out[upa == anchors[k][0]] = anchors[k][1]
    return np.clip(out, dmin, dmax)


# --------------------------------------------------------------------------
# 烧槽
# --------------------------------------------------------------------------
def build_bed(dem, cl_mask, width_at_cl, depth_at_cl, transform,
              taper_bottom_ratio=0.15, max_depth=12.0):
    """在走廊内烧梯形河槽：bed = min(dem − D·taper, dem)，只降低不抬高。

    返回 (bed, corridor, depth_on_corr, W_near, D_near)。
    """
    res = abs(transform.a)
    # 宽深从中心线格传播到最近格
    _, ind = distance_transform_edt(~cl_mask, return_indices=True)
    W = width_at_cl[ind[0], ind[1]].astype(np.float32)
    D = depth_at_cl[ind[0], ind[1]].astype(np.float32)
    dist = distance_transform_edt(~cl_mask) * res
    half = 0.5 * W
    taper = np.clip((half - dist) / np.maximum(half - taper_bottom_ratio * W, 1e-6), 0.0, 1.0)
    corridor = (W > 0) & (dist <= half)
    depth = np.clip(D, 0.0, max_depth) * taper
    bed = np.where(corridor, np.minimum(dem - depth, dem), dem).astype(np.float32)
    depth_on_corr = np.where(corridor, depth, 0.0).astype(np.float32)
    return bed, corridor, depth_on_corr, W, D, dist


# --------------------------------------------------------------------------
# 出口
# --------------------------------------------------------------------------
def find_outlet_segments(channel_mask: np.ndarray, upa: np.ndarray, res: float,
                         row: int, min_upa: float = 20000.0):
    """某一行上所有主河穿越段（掩膜且 upa≥阈值）的连续列区间列表。"""
    r = channel_mask[row] & (upa[row] >= min_upa)
    cols = np.where(r)[0]
    if len(cols) == 0:
        return []
    segs = []
    start = prev = cols[0]
    for c in cols[1:]:
        if c - prev > 2:
            segs.append((start, prev))
            start = c
        prev = c
    segs.append((start, prev))
    return [(int(a), int(b)) for a, b in segs]


def find_outlet_segment(channel_mask: np.ndarray, upa: np.ndarray, res: float,
                        row: int, min_upa: float = 20000.0):
    """兼容旧接口：返回最长的主河穿越段。"""
    segs = find_outlet_segments(channel_mask, upa, res, row, min_upa)
    if not segs:
        return None
    return max(segs, key=lambda t: t[1] - t[0])
