"""P24R1-05：GF-3 水体掩膜、共同有效区、永久水体与不确定性辅助层。

口径：
* DN 0 = 无效（NoData 不当作干地）；有效=DN>0；
* water(thr) = valid & DN<=thr，thr ∈ {10,20,40}（conservative/primary/permissive）；
* common_valid = valid_0806 AND valid_0824；
* new_water = water_0824 AND NOT water_0806 AND common_valid；
* 永久水体用 GRWL mask（多时相，V01.01，30 m，UTM48N），不用单次 8/6 掩膜；
* 城市/植被区来自 CLCD v01 2025 30 m（Albers），单独输出，不并入主掩膜；
* layover/shadow 无轨道/入射角元数据，只能给 low-confidence 的地形代理层（坡度）。
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

WATER_THRESHOLDS = {"conservative": 10.0, "primary": 20.0, "permissive": 40.0}


def valid_from_dn(dn: np.ndarray) -> np.ndarray:
    return np.asarray(dn) > 0


def water_from_dn(dn: np.ndarray, threshold: float, valid: np.ndarray | None = None) -> np.ndarray:
    v = valid if valid is not None else valid_from_dn(dn)
    return (v & (np.asarray(dn) <= threshold)).astype(np.uint8)


def new_water(water_before: np.ndarray, water_after: np.ndarray,
              common_valid: np.ndarray) -> np.ndarray:
    """new_water = water_0824 AND NOT water_0806 AND valid_common。"""
    return (water_after.astype(bool) & ~water_before.astype(bool)
            & common_valid.astype(bool)).astype(np.uint8)


def common_valid(valid_before: np.ndarray, valid_after: np.ndarray) -> np.ndarray:
    return (valid_before.astype(bool) & valid_after.astype(bool)).astype(np.uint8)


def label_patches(mask: np.ndarray, connectivity: int = 8) -> dict:
    """连通斑块标记与统计（不滤波；保留原始未滤波掩膜）。"""
    structure = (np.ones((3, 3), int) if connectivity == 8
                 else np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], int))
    lab, n = ndimage.label(mask.astype(bool), structure=structure)
    return dict(labels=lab.astype(np.int32), n_patches=int(n), structure=structure)


def patch_stats(labels: np.ndarray, row_area: np.ndarray, res: float = 30.0) -> list[dict]:
    """逐斑块：像元数、真实地表面积(按行)、近似周长、bbox、质心。"""
    n = int(labels.max())
    out = []
    if n == 0:
        return out
    objs = ndimage.find_objects(labels)
    for idx, sl in enumerate(objs, start=1):
        if sl is None:
            continue
        sub = labels[sl] == idx
        npx = int(sub.sum())
        area = float(np.sum(row_area[sl[0]][:, None] * sub))
        # 周长：与上下左右邻居不同的边界边数 × 30 m
        pad = np.pad(sub, 1, constant_values=False)
        edges = int((pad[1:, :] != pad[:-1, :]).sum() + (pad[:, 1:] != pad[:, :-1]).sum())
        perim = float(edges * res)
        rows, cols = np.nonzero(sub)
        out.append(dict(patch_id=idx, n_pixels=npx, area_m2=area,
                        area_km2=area / 1e6, perimeter_m=perim,
                        row_min=int(sl[0].start), row_max=int(sl[0].stop),
                        col_min=int(sl[1].start), col_max=int(sl[1].stop),
                        centroid_row=float(rows.mean() + sl[0].start),
                        centroid_col=float(cols.mean() + sl[1].start)))
    out.sort(key=lambda d: d["area_m2"], reverse=True)
    return out


def min_patch_sensitivity(labels: np.ndarray, row_area: np.ndarray,
                          thresholds=(0.0, 0.1, 0.5, 1.0, 5.0)) -> list[dict]:
    """最小斑块筛选敏感性（ha 阈值）；原始未滤波掩膜保留。"""
    n = int(labels.max())
    if n == 0:
        return [dict(min_patch_ha=t, n_patches=0, area_km2=0.0) for t in thresholds]
    flat = labels.ravel()
    rows = np.repeat(row_area, labels.shape[1])
    area = np.bincount(flat, weights=rows * (flat > 0), minlength=n + 1)
    out = []
    for t in thresholds:
        keep = area >= t * 1e4
        keep[0] = False
        out.append(dict(min_patch_ha=float(t),
                        n_patches=int(keep.sum()),
                        area_km2=float(np.sum(area[keep]) / 1e6)))
    return out


def slope_deg(dem: np.ndarray, res_m: float = 30.0) -> np.ndarray:
    """坡度（度），中心差分；边界用边缘值。"""
    z = np.asarray(dem, float)
    gy, gx = np.gradient(z, res_m, res_m)
    s = np.degrees(np.arctan(np.hypot(gx, gy)))
    return s


def layover_shadow_proxy(dem: np.ndarray, res_m: float = 30.0,
                         slope_threshold_deg: float = 25.0,
                         relief_threshold_m: float = 80.0) -> dict:
    """无轨道/入射角元数据时的低可信度地形代理。

    * 陡坡(>25°) 或 局部起伏(>80 m) 的像元标为 uncertain（可能是叠掩/阴影/几何畸变）；
    * 真实 layover/shadow 依赖视线方向，本层只是代理，标 low_confidence；
    * 同时给出“无元数据”的标记字段。
    """
    s = slope_deg(dem, res_m)
    relief = ndimage.maximum_filter(dem, size=5) - ndimage.minimum_filter(dem, size=5)
    unc = (s > slope_threshold_deg) | (relief > relief_threshold_m)
    return dict(uncertain=unc.astype(np.uint8), slope_deg=s.astype(np.float32),
                relief_m=relief.astype(np.float32),
                confidence="low (no orbit/incidence metadata; slope/relief proxy only)",
                slope_threshold_deg=float(slope_threshold_deg),
                relief_threshold_m=float(relief_threshold_m))


def permanently_watered(grwl: np.ndarray) -> np.ndarray:
    """GRWL river mask (255) → 永久水体代理（多时相，非单次掩膜）。"""
    return (np.asarray(grwl) > 0).astype(np.uint8)
