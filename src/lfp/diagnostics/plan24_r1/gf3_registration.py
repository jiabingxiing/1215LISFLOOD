"""P24R1-05：GF-3 配准/目标网格/共同有效观测区。

* 目标网格：EPSG:32648、30 m，原点 (697290, 2477100)，与 GRWL 30 m 网格对齐；
* 分类掩膜使用 nearest-neighbour 重采样（PLAN §4 P24R1-05 步骤 3）；
* DN 强度只用 bilinear 做 QA/敏感性显示，不参与分类；
* `valid = DN>0`；NoData 不当作 dry；
* 两期源网格（EPSG:4326）像素尺寸/原点差异 <0.1 m，但绝对地理定位无 RPC/GCP，
  误差未知。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from rasterio.windows import from_bounds
from pyproj import CRS, Transformer, Geod

TARGET_CRS = "EPSG:32648"
TARGET_RES = 30.0
TARGET_X0 = 697290.0
TARGET_YTOP = 2477100.0
TARGET_NX = 2643        # 79.29 km
TARGET_NY = 2923        # 87.69 km
TARGET_BOUNDS = (TARGET_X0, TARGET_YTOP - TARGET_NY * TARGET_RES,
                 TARGET_X0 + TARGET_NX * TARGET_RES, TARGET_YTOP)


@dataclass(frozen=True)
class TargetGrid:
    width: int = TARGET_NX
    height: int = TARGET_NY
    x0: float = TARGET_X0
    ytop: float = TARGET_YTOP
    res: float = TARGET_RES

    @property
    def transform(self):
        from rasterio.transform import from_origin
        return from_origin(self.x0, self.ytop, self.res, self.res)

    @property
    def shape(self):
        return (self.height, self.width)

    @property
    def bounds(self):
        return (self.x0, self.ytop - self.height * self.res,
                self.x0 + self.width * self.res, self.ytop)

    def as_dict(self) -> dict:
        t = self.transform
        return dict(crs=TARGET_CRS, res_m=self.res, width=self.width,
                    height=self.height, transform=list(t)[:6],
                    bounds=list(self.bounds),
                    alignment_note=("x0/ytop 均为 30 m 整数倍（697290/2477100），"
                                    "与 GRWL 30 m 网格精确对齐；GRWL 原点 "
                                    "(185970,2657580) 相差 (511320,180480) m = 整数 30 m"))


def source_grid_info(path: Path) -> dict:
    with rasterio.open(path) as ds:
        return dict(path=str(path), width=ds.width, height=ds.height,
                    crs=ds.crs.to_string() if ds.crs else None,
                    transform=list(ds.transform)[:6], bounds=list(ds.bounds),
                    dtype=list(ds.dtypes), nodata=ds.nodata)


def relative_alignment(before: Path, after: Path) -> dict:
    """比较两期源网格原点/像元尺寸；同时给出相对象元偏移（以 8/6 为参考）。"""
    b = source_grid_info(before)
    a = source_grid_info(after)
    def _f(t):
        x0 = t[2]; dx = t[0]; dy = t[4]; ytop = t[5]
        return x0, ytop, dx, dy
    bx, by, bdx, bdy = _f(b["transform"])
    ax, ay, adx, ady = _f(a["transform"])
    # 以 8/24 顶边相对 8/6 的偏移，换算成 8/6 像元
    dx_pix = (ax - bx) / bdx
    dy_pix = (ay - by) / -bdy
    return dict(
        before_origin_xy=[bx, by], after_origin_xy=[ax, ay],
        before_pixel=[bdx, bdy], after_pixel=[adx, ady],
        origin_offset_deg=[ax - bx, ay - by],
        origin_offset_m=[(ax - bx) * 111320.0 * np.cos(np.radians(by)),
                         (ay - by) * 110540.0],
        pixel_offset_pixels=[dx_pix, dy_pix],
        pixel_size_change_deg=[adx - bdx, ady - bdy],
        common_extent=dict(
            left=max(b["bounds"][0], a["bounds"][0]),
            bottom=max(b["bounds"][1], a["bounds"][1]),
            right=min(b["bounds"][2], a["bounds"][2]),
            top=min(b["bounds"][3], a["bounds"][3])),
        note=("两期源网格同为 EPSG:4326、同 x0、同像元尺寸(6.94445e-5 deg)；"
              "y top 差 <1e-6 deg (<0.1 m)，相对配准 <0.02 像元。无 RPC/GCP/orbit，"
              "绝对地理定位精度未知，不能当作已校正到 DEM。"),
    )


def warp_nearest(src: np.ndarray, src_profile: dict, grid: TargetGrid,
                 fill: float = 0.0):
    """目标像元中心 → 源像元索引，最近邻取值。

    自己实现（不用 GDAL reproject），原因：本机 rasterio/GDAL 对 uint8->float32
    的 nearest 重投影会把结果按位写入，产生 1e-45 等错误值（已复现）。此处
    精确按目标像元中心反算源索引，避免依赖该行为，并且分类掩膜严格 nearest。
    """
    tr = Transformer.from_crs(TARGET_CRS, src_profile["crs"], always_xy=True)
    t = src_profile["transform"]
    x0, dx, y0, dy = t[2], t[0], t[5], t[4]
    xs = grid.x0 + (np.arange(grid.width) + 0.5) * grid.res
    ys = grid.ytop - (np.arange(grid.height) + 0.5) * grid.res
    X, Y = np.meshgrid(xs, ys)
    lon, lat = tr.transform(X, Y)
    col = np.floor((lon - x0) / dx).astype(np.int64)
    row = np.floor((lat - y0) / dy).astype(np.int64)
    src = np.asarray(src)
    inside = ((row >= 0) & (row < src.shape[0]) & (col >= 0) & (col < src.shape[1]))
    out = np.full(grid.shape, fill, dtype=np.float32)
    # 源中的 NoData 值（若有）按 fill 处理
    nodata = src_profile.get("nodata")
    vals = src[np.clip(row, 0, src.shape[0] - 1),
               np.clip(col, 0, src.shape[1] - 1)].astype(np.float32)
    if nodata is not None:
        inside &= ~np.isclose(vals, float(nodata))
    out[inside] = vals[inside]
    return out, inside


def _reproject(src: np.ndarray, src_profile: dict, grid: TargetGrid,
               resampling: Resampling, src_nodata=None, dst_nodata=0,
               cast_float: bool = True):
    """重投影到目标网格。

    注意：rasterio/GDAL 在源为 uint8、src_nodata=None、dst_nodata=0 时会把
    nearest 结果填成整个覆盖区（实测 bug）。因此分类掩膜统一转 float32，再
    按 >0.5 二值化；强度用 float32。
    """
    if cast_float and np.issubdtype(np.asarray(src).dtype, np.integer):
        src = np.asarray(src, dtype=np.float32)
    dst = np.full(grid.shape, dst_nodata, dtype=np.float32)
    reproject(
        source=src, destination=dst,
        src_transform=rasterio.transform.Affine(*src_profile["transform"]),
        src_crs=src_profile["crs"],
        dst_transform=grid.transform, dst_crs=TARGET_CRS,
        resampling=resampling, src_nodata=src_nodata, dst_nodata=dst_nodata,
        init_dest_nodata=True,
    )
    return dst


def load_source(path: Path):
    """读取整幅源 DN 及 profile（uint8）。"""
    with rasterio.open(path) as ds:
        prof = dict(width=ds.width, height=ds.height,
                    crs=ds.crs.to_string(), transform=list(ds.transform)[:6],
                    dtype=ds.dtypes[0], nodata=ds.nodata)
        dn = ds.read(1)
    return dn, prof


def class_masks_source(dn: np.ndarray, thresholds: dict) -> dict:
    """在源网格上分类（DN>0 有效；water=valid & DN<=thr）。"""
    valid = dn > 0
    out = {"valid": valid.astype(np.uint8)}
    for name, thr in thresholds.items():
        out[name] = (valid & (dn <= thr)).astype(np.uint8)
    return out


def warp_scene(dn: np.ndarray, prof: dict, grid: TargetGrid,
               thresholds: dict, intensity: bool = True) -> dict:
    """源 DN → 目标网格；分类严格 nearest（自实现），强度用 bilinear。

    valid = DN>0 重采样为 True；NoData 不当作干地；water = valid & DN<=thr。
    """
    dn = np.asarray(dn)
    valid_src = (dn > 0).astype(np.float32)
    wvalid, _ = warp_nearest(valid_src, prof, grid, fill=0.0)
    valid = wvalid > 0.5
    out = {"valid": valid.astype(np.uint8)}
    for name, thr in thresholds.items():
        src = ((dn > 0) & (dn <= thr)).astype(np.float32)
        w, _ = warp_nearest(src, prof, grid, fill=0.0)
        out[name] = (w > 0.5) & valid
        out[name] = out[name].astype(np.uint8)
    if intensity:
        out["dn_bilinear"] = _reproject(
            dn.astype(np.float32), prof, grid, Resampling.bilinear,
            src_nodata=0, dst_nodata=0.0).astype(np.float32)
    return out


def common_valid(valid_a: np.ndarray, valid_b: np.ndarray) -> np.ndarray:
    return (valid_a.astype(bool) & valid_b.astype(bool)).astype(np.uint8)


def target_row_areas(grid: TargetGrid) -> np.ndarray:
    """每行 30m 像元的真实地表面积（m²）：按行中心纬度用 WGS84 椭球测地面积。

    30m UTM 像元在东西方向的尺度变化是二阶小量（±40 km 时 <4e-5），因此用每行
    中心处一个像元四边形的大地面积代表整行，误差远小于 UTM 标称面积误差。
    """
    geod = Geod(ellps="WGS84")
    tr = Transformer.from_crs(TARGET_CRS, "EPSG:4326", always_xy=True)
    areas = np.zeros(grid.height)
    xc = grid.x0 + grid.width * grid.res / 2
    for i in range(grid.height):
        y_top = grid.ytop - i * grid.res
        y_bot = y_top - grid.res
        lons, lats = tr.transform([xc - grid.res / 2, xc + grid.res / 2,
                                   xc + grid.res / 2, xc - grid.res / 2],
                                  [y_top, y_top, y_bot, y_bot])
        a, _ = geod.polygon_area_perimeter(lons, lats)
        areas[i] = abs(a)
    return areas


def area_by_row(mask: np.ndarray, row_area: np.ndarray) -> float:
    """m²；mask 为 bool。"""
    return float(np.sum(row_area[:, None] * (mask > 0)))


def clcd_window(grid: TargetGrid, clcd_path: Path):
    """取目标范围对应的 CLCD(Albers) 窗口；返回 array 与 profile。"""
    with rasterio.open(clcd_path) as ds:
        tr = Transformer.from_crs(TARGET_CRS, ds.crs, always_xy=True)
        xs, ys = [], []
        for x in (grid.bounds[0], grid.bounds[2]):
            for y in (grid.bounds[1], grid.bounds[3]):
                lx, ly = tr.transform(x, y)
                xs.append(lx); ys.append(ly)
        window = from_bounds(min(xs), min(ys), max(xs), max(ys), ds.transform)
        if window.width * window.height > 60_000_000:
            raise MemoryError(f"CLCD window too large: {window}")
        a = ds.read(1, window=window)
        prof = dict(width=int(window.width), height=int(window.height),
                    crs=ds.crs.to_wkt(),
                    transform=list(ds.window_transform(window))[:6],
                    dtype=ds.dtypes[0], nodata=ds.nodata)
    return a, prof


def reproject_clcd(a: np.ndarray, prof: dict, grid: TargetGrid) -> np.ndarray:
    return _reproject(a.astype(np.uint8), prof, grid, Resampling.nearest,
                      src_nodata=0, dst_nodata=0)


def grwl_window(grid: TargetGrid, grwl_path: Path) -> np.ndarray:
    """GRWL mask 与目标网格同为 30m UTM，按行列出窗口，直接读取（不重投影）。"""
    with rasterio.open(grwl_path) as ds:
        if abs(ds.transform.a - grid.res) > 1e-6:
            raise ValueError("GRWL 网格分辨率与目标不一致")
        col = int(round((grid.x0 - ds.transform.c) / grid.res))
        row = int(round((ds.transform.f - grid.ytop) / grid.res))
        a = ds.read(1, window=rasterio.windows.Window(col, row, grid.width, grid.height))
    return a
