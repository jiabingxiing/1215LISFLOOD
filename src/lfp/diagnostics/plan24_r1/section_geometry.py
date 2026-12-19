"""P24R1-01/B：HOO 断面几何（局部切线、法线、采样格、河槽带裁剪）。

约定
----
* 局部切线 ``t=(tx,ty)`` = 河道向下游单位向量（来自 MERIT D8 方向场，UTM 已投影）。
  断面线方向 ``s=(-ty,tx)``（垂直于流向）。
* 断面法向（通量方向）就是 ``t``：``Q_n = ∫ q·n dl = Σ(qx·tx + qy_north·ty)·Δl``。
  注意：``Qx/Qy`` 是 staggered 面上的单宽流量（m²/s），``qy`` 数组向北为负，
  因此 ``qy_north = -qy``。
* 干格/NoData 不参与 WSE 稳健统计；主槽由 12.5 m 走廊（corridor）判定。
* 所有计算在本地投影 EPSG:32648（米）下进行；不对经纬度直接用米制距离。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from scipy.spatial import cKDTree

from ...channel import MERIT_DIR, d8_centerline
from ...metrics import read_asc_plain

ASC_HEADER_KEYS = ("ncols", "nrows", "xllcorner", "yllcorner", "cellsize", "nodata_value")
WET_THRESHOLD_M = 0.05


# --------------------------------------------------------------------------
# Grid / header
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Grid:
    nrows: int
    ncols: int
    xll: float
    yll: float
    dx: float
    nodata: float = -9999.0

    @property
    def ytop(self) -> float:
        return self.yll + self.nrows * self.dx

    def row_center_y(self, i):
        return self.ytop - (np.asarray(i) + 0.5) * self.dx

    def col_center_x(self, j):
        return self.xll + (np.asarray(j) + 0.5) * self.dx

    def cell_of(self, x, y):
        """(x, y) → 像元 (row, col)（向下取整；行向南为正）。"""
        return ((self.ytop - np.asarray(y)) / self.dx).astype(int), \
               ((np.asarray(x) - self.xll) / self.dx).astype(int)


def grid_from_asc(path: Path | str) -> Grid:
    hdr: dict[str, float] = {}
    with open(path, encoding="ascii") as f:
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
    return Grid(int(hdr["nrows"]), int(hdr["ncols"]), hdr["xllcorner"],
                hdr["yllcorner"], hdr["cellsize"], float(hdr.get("nodata_value", -9999.0)))


def grid_from_raster(path: Path | str) -> Grid:
    with rasterio.open(path) as ds:
        return Grid(ds.height, ds.width, ds.transform.c, ds.transform.f - ds.height * ds.transform.a,
                    ds.transform.a, -9999.0)


# --------------------------------------------------------------------------
# 采样
# --------------------------------------------------------------------------
def sample_cell_centered(arr: np.ndarray, grid: Grid, x, y) -> np.ndarray:
    """像元中心场（H/DEM）在任意 (x,y) 的双线性采样（外插处返回 NaN 由调用方处理）。"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    c = (x - grid.xll) / grid.dx - 0.5
    r = (grid.ytop - y) / grid.dx - 0.5
    j0 = np.floor(c).astype(int)
    i0 = np.floor(r).astype(int)
    wc = c - j0
    wr = r - i0
    out = np.full(x.shape, np.nan)
    ok = (j0 >= 0) & (j0 + 1 < grid.ncols) & (i0 >= 0) & (i0 + 1 < grid.nrows)
    out[ok] = ((1 - wc[ok]) * (1 - wr[ok]) * arr[i0[ok], j0[ok]]
               + wc[ok] * (1 - wr[ok]) * arr[i0[ok], j0[ok] + 1]
               + (1 - wc[ok]) * wr[ok] * arr[i0[ok] + 1, j0[ok]]
               + wc[ok] * wr[ok] * arr[i0[ok] + 1, j0[ok] + 1])
    return out


def sample_qx(arr: np.ndarray, grid: Grid, x, y) -> np.ndarray:
    """Qx: (ny, nx+1)，面 x=xll+j·dx，行同 DEM 行中心。"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    jf = (x - grid.xll) / grid.dx
    rf = (grid.ytop - y) / grid.dx - 0.5
    j0 = np.floor(jf).astype(int)
    i0 = np.floor(rf).astype(int)
    wj = jf - j0
    wi = rf - i0
    out = np.full(x.shape, np.nan)
    ok = (j0 >= 0) & (j0 + 1 < grid.ncols + 1) & (i0 >= 0) & (i0 + 1 < grid.nrows)
    out[ok] = ((1 - wj[ok]) * (1 - wi[ok]) * arr[i0[ok], j0[ok]]
               + wj[ok] * (1 - wi[ok]) * arr[i0[ok], j0[ok] + 1]
               + (1 - wj[ok]) * wi[ok] * arr[i0[ok] + 1, j0[ok]]
               + wj[ok] * wi[ok] * arr[i0[ok] + 1, j0[ok] + 1])
    return out


def sample_qy(arr: np.ndarray, grid: Grid, x, y) -> np.ndarray:
    """Qy: (ny+1, nx)，面 y=ytop−i·dx，列同 DEM 列中心。"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    cf = (x - grid.xll) / grid.dx - 0.5
    rf = (grid.ytop - y) / grid.dx
    j0 = np.floor(cf).astype(int)
    i0 = np.floor(rf).astype(int)
    wj = cf - j0
    wi = rf - i0
    out = np.full(x.shape, np.nan)
    ok = (j0 >= 0) & (j0 + 1 < grid.ncols) & (i0 >= 0) & (i0 + 1 < grid.nrows + 1)
    out[ok] = ((1 - wj[ok]) * (1 - wi[ok]) * arr[i0[ok], j0[ok]]
               + wj[ok] * (1 - wi[ok]) * arr[i0[ok], j0[ok] + 1]
               + (1 - wj[ok]) * wi[ok] * arr[i0[ok] + 1, j0[ok]]
               + wj[ok] * wi[ok] * arr[i0[ok] + 1, j0[ok] + 1])
    return out


def build_transect(grid: Grid, cx: float, cy: float, tx: float, ty: float,
                   half_width: float, step: float = 2.5) -> dict:
    """生成断面采样点：中心 (cx,cy)、流向切线 (tx,ty)、半宽 half_width。"""
    n = np.hypot(tx, ty)
    if n == 0:
        raise ValueError("切线为零向量")
    tx, ty = tx / n, ty / n
    s = np.arange(-half_width, half_width + step * 0.5, step)
    nx, ny = -ty, tx
    px, py = cx + nx * s, cy + ny * s
    inside = ((px >= grid.xll) & (px <= grid.xll + grid.ncols * grid.dx)
              & (py <= grid.ytop) & (py >= grid.yll))
    rows, cols = grid.cell_of(px, py)
    inside &= (rows >= 0) & (rows < grid.nrows) & (cols >= 0) & (cols < grid.ncols)
    return dict(center_x=float(cx), center_y=float(cy), tangent_x=float(tx),
                tangent_y=float(ty), section_dir_x=float(nx), section_dir_y=float(ny),
                half_width=float(half_width), step=float(step),
                offsets=s, x=px, y=py, rows=rows, cols=cols, inside=inside,
                length_m=float(half_width) * 2.0)


def transect_cells(transect: dict) -> list[dict]:
    """把断面采样点落到唯一 50m 格：权重=断面在该格内的采样长度。"""
    s = transect["offsets"]
    step = transect["step"]
    key = {}
    order = []
    for x, y, r, c, ok, off in zip(transect["x"], transect["y"], transect["rows"],
                                   transect["cols"], transect["inside"], s):
        if not ok:
            continue
        k = (int(r), int(c))
        if k not in key:
            key[k] = dict(row=int(r), col=int(c), weight=0.0,
                          offsets=[], x=float(x), y=float(y))
            order.append(k)
        key[k]["weight"] += step
        key[k]["offsets"].append(float(off))
    out = []
    for k in order:
        d = key[k]
        d["offset_center"] = float(np.mean(d["offsets"])) if d["offsets"] else np.nan
        out.append(d)
    return out


def runs_from_wet(offsets: np.ndarray, wet: np.ndarray,
                  max_gap_m: float = 100.0) -> list[dict]:
    """按 offset 切分湿格连续段；间隔 > max_gap_m 视为不同水体。"""
    off = np.asarray(offsets, float)
    w = np.asarray(wet, bool)
    idx = np.where(w)[0]
    if idx.size == 0:
        return []
    runs = []
    cur = [idx[0]]
    for i in idx[1:]:
        if off[i] - off[cur[-1]] > max_gap_m:
            runs.append(cur)
            cur = [i]
        else:
            cur.append(i)
    runs.append(cur)
    out = []
    for run in runs:
        out.append(dict(start_offset_m=float(off[run[0]]), end_offset_m=float(off[run[-1]]),
                        length_m=float(off[run[-1]] - off[run[0]]),
                        n_samples=int(len(run)), first_index=int(run[0]),
                        last_index=int(run[-1]),
                        contains_center=bool(off[run[0]] <= 0 <= off[run[-1]])))
    return out


def main_run(runs: list[dict]) -> dict | None:
    """主槽段：含 0 的段；若无则取最长段。"""
    if not runs:
        return None
    center = [r for r in runs if r["contains_center"]]
    if center:
        return max(center, key=lambda r: r["length_m"])
    return max(runs, key=lambda r: r["length_m"])


def corridor_run_bounds(grid: Grid, corridor: np.ndarray, cx: float, cy: float,
                        tx: float, ty: float, half_width: float,
                        step: float = 2.5, frac_threshold: float = 0.25,
                        margin_m: float = 200.0) -> dict:
    """沿断面找走廊连续段（主槽），返回包含中心的段范围 + 外扩 margin。"""
    tr = build_transect(grid, cx, cy, tx, ty, half_width, step)
    cf = sample_cell_centered(corridor, grid, tr["x"], tr["y"])
    wet = np.isfinite(cf) & (cf >= frac_threshold) & tr["inside"]
    runs = runs_from_wet(tr["offsets"], wet, max_gap_m=2 * step)
    if not runs:
        return dict(found=False, half_width=half_width, runs=runs)
    run = max([r for r in runs if r["contains_center"]] or runs, key=lambda r: r["length_m"])
    lo = run["start_offset_m"] - margin_m
    hi = run["end_offset_m"] + margin_m
    hw = min(max(abs(lo), abs(hi)), half_width)
    return dict(found=True, half_width=float(hw), run=run,
                clipped_start_m=float(max(lo, -half_width)),
                clipped_end_m=float(min(hi, half_width)),
                corridor_run_start_m=run["start_offset_m"],
                corridor_run_end_m=run["end_offset_m"], runs=runs)


# --------------------------------------------------------------------------
# 局部切线：MERIT D8 方向场（UTM）
# --------------------------------------------------------------------------
class TangentField:
    """D8 方向场 + 12.5m 中心线；按需加载，一次性构建 KDTree。"""

    def __init__(self, centerline_tif="data/processed/channel/centerline_12.5.tif",
                 dirn_tif: str = MERIT_DIR,
                 upa_npy: str = "data/interim/merit_upa_native.npy",
                 min_upa_km2: float = 50.0, link_step_m: float = 20.0):
        with rasterio.open(centerline_tif) as ds:
            self.cl = ds.read(1) > 0
            self.tr = ds.transform
        with rasterio.open(dirn_tif) as ds:
            dirn = ds.read(1)
            self.ntr = ds.transform
        upa = np.load(upa_npy)
        self.cl2, self.dx, self.dy = d8_centerline(
            self.cl.shape, self.tr, dirn, upa, self.ntr,
            min_upa_km2=min_upa_km2, link_step_m=link_step_m)
        ys, xs = np.where(self.cl2)
        self.rows, self.cols = ys, xs
        self.X = self.tr.c + (xs + 0.5) * abs(self.tr.a)
        self.Y = self.tr.f - (ys + 0.5) * abs(self.tr.e)
        self.tree = cKDTree(np.c_[self.X, self.Y])

    def nearest(self, x: float, y: float):
        d, k = self.tree.query([x, y])
        return dict(dist_m=float(d), cl_row=int(self.rows[k]), cl_col=int(self.cols[k]),
                    x=float(self.X[k]), y=float(self.Y[k]),
                    tangent_x=float(self.dx[self.rows[k], self.cols[k]]),
                    tangent_y=float(self.dy[self.rows[k], self.cols[k]]))

    def local_tangent(self, x: float, y: float, radius_m: float = 150.0) -> dict:
        """邻近半径内 D8 方向单位向量之和（加权等权），返回归一化切线。

        半径内样本不足时退回最近中心线格方向。
        """
        idx = np.asarray(self.tree.query_ball_point([x, y], radius_m), int)
        if idx.size == 0:
            near = self.nearest(x, y)
            return dict(tangent_x=near["tangent_x"], tangent_y=near["tangent_y"],
                        n_samples=0, method="nearest_centerline", nearest=near)
        vx = float(np.mean(self.dx[self.rows[idx], self.cols[idx]]))
        vy = float(np.mean(self.dy[self.rows[idx], self.cols[idx]]))
        n = np.hypot(vx, vy)
        if n < 1e-9:
            near = self.nearest(x, y)
            return dict(tangent_x=near["tangent_x"], tangent_y=near["tangent_y"],
                        n_samples=int(idx.size), method="nearest_centerline", nearest=near)
        return dict(tangent_x=vx / n, tangent_y=vy / n, n_samples=int(idx.size),
                    method=f"mean_{int(radius_m)}m", nearest=None)

    def chain(self, row12: int, col12: int, step_m: float = 50.0,
              max_len_m: float = 3000.0, downstream: bool = True) -> list[dict]:
        """沿中心线走（用局部 D8 方向平均推进）；返回 [(row12,col12,x,y,cum_m)]。"""
        cur = (int(row12), int(col12))
        # 起点坐标
        x0 = self.tr.c + (cur[1] + 0.5) * abs(self.tr.a)
        y0 = self.tr.f - (cur[0] + 0.5) * abs(self.tr.e)
        pts = [(cur[0], cur[1], float(x0), float(y0), 0.0)]
        cum = 0.0
        for _ in range(int(max_len_m / step_m) + 1):
            near = self.nearest(pts[-1][2], pts[-1][3])
            tx, ty = near["tangent_x"], near["tangent_y"]
            if not downstream:
                tx, ty = -tx, -ty
            # 用 ±60 m 内的平均方向向前推进，避免单格方向摆动
            lt = self.local_tangent(pts[-1][2], pts[-1][3], radius_m=100.0)
            tx, ty = lt["tangent_x"], lt["tangent_y"]
            if not downstream:
                tx, ty = -tx, -ty
            px = pts[-1][2] + tx * step_m
            py = pts[-1][3] + ty * step_m
            d, k = self.tree.query([px, py])
            if d > 75.0:
                break
            nr, nc = int(self.rows[k]), int(self.cols[k])
            x, y = float(self.X[k]), float(self.Y[k])
            cum += float(np.hypot(x - pts[-1][2], y - pts[-1][3]))
            if (nr, nc) == (pts[-1][0], pts[-1][1]):
                break
            pts.append((nr, nc, x, y, cum))
            if cum >= max_len_m:
                break
        return pts


# --------------------------------------------------------------------------
# 12.5m 走廊 → 50m 走廊占比
# --------------------------------------------------------------------------
def corridor_fraction_50m(corridor12: np.ndarray, shape50: tuple[int, int]) -> np.ndarray:
    """12.5m 布尔走廊 → 50m 格内占比（4×4 子格）。"""
    ny, nx = shape50
    co = np.asarray(corridor12, bool)[:ny * 4, :nx * 4]
    return co.reshape(ny, 4, nx, 4).mean(axis=(1, 3))


def centerline_50m(centerline12: np.ndarray, shape50: tuple[int, int]) -> np.ndarray:
    """12.5m 中心线 → 50m 格内是否有中心线（任一对齐子格）。"""
    ny, nx = shape50
    cl = np.asarray(centerline12, bool)[:ny * 4, :nx * 4]
    return cl.reshape(ny, 4, nx, 4).any(axis=(1, 3))
