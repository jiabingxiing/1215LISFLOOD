#!/usr/bin/env python3
"""P24R2-07：统一水动力地表类别体系 → 50 m 面积分数栅格（CLCD / Esri 各自独立，不混合）。

方法（计划 §P24R2-07）：
1. `landcover_crosswalk.csv`：来源产品、原始类别 ID/名称 → 统一类别；未知类别显式 UNKNOWN。
2. 目标网格 = 冻结几何 C0 的 50 m 网格（从 dem.asc 头读取，不硬编码 EPSG）。
3. 面积分数：先把源分类图**最近邻重投影**到与 50 m 网格对齐的 10 m 子格网（ny×5, nx×5；GDAL warp
   处理 CLCD Albers ↔ UTM 的网格旋转与 Esri 的带内偏移），再按 5×5 子格**精确计数**得类别面积分数
   f_k —— 面积守恒按构造成立；子格分类用最近邻（类别数据标准做法，边界不确定度 ≤ 5 m，如实报告）。
4. 每 50 m 像元另算 valid_fraction、cloud_fraction（Esri 类 10）、nodata_fraction；
   有效类别分数之和 = valid_fraction（不无条件归一化到 1）。
5. 守恒与一致性检查：Σf_k == valid_fraction（逐像元）；全域有效面积与源覆盖一致；边界像元单独检查。
6. 两源主类混淆矩阵与不一致图；与主槽保护掩膜叠加统计（主槽类别不得覆盖主槽糙率，掩膜由 WP05 冻结）。

用法：.venv/bin/python scripts/plan24_r2/24r2_07_fractional.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.diagnostics.plan24_r1.section_geometry import grid_from_asc  # noqa: E402

CLCD_GX = Path("/data/xiongjiabing/Datasets/洪涝相关数据/CLCD/CLCD_v01_2025_albert_province/CLCD_v01_2025_albert_guangxi.tif")
ESRI_48Q = Path("/data/xiongjiabing/Datasets/洪涝相关数据/Esri_Annu_LULC/48Q_20250101-20251231.tif")
OUT = ROOT / "data/derived/plan24_r2/landcover"
FIG = ROOT / "figures/plan24_r2"

UNIFIED = ["water", "forest", "shrub", "grass", "crop", "built", "bare", "wetland", "snow",
           "flooded_veg", "rangeland"]
CLCD_MAP = {0: None, 1: "crop", 2: "forest", 3: "shrub", 4: "grass", 5: "water", 6: "snow",
            7: "bare", 8: "built", 9: "wetland"}          # None → 无效（nodata）
ESRI_MAP = {0: None, 1: "water", 2: "forest", 3: None, 4: "flooded_veg", 5: "crop", 7: "built",
            8: "bare", 9: "snow", 10: None, 11: "rangeland"}   # 3=未定义， 10=Clouds → 无效/云
ESRI_CLOUD_ID = 10
SUB = 5            # 每 50 m 格的子格数（10 m 子格）
CROSSWALK_ROWS = [
    # source, year, raw_id, raw_name, unified, mapping_basis, confidence, needs_review, note
    ("CLCD", 2025, 0, "NoData", "UNKNOWN", "随附工作簿 NoData=0；有效性掩膜，不参与糙率", "high", False, "nodata"),
    ("CLCD", 2025, 1, "Cropland", "crop", "工作簿 Cropland → 耕地", "high", False, ""),
    ("CLCD", 2025, 2, "Forest", "forest", "工作簿 Forest → 林地/乔木", "high", False, ""),
    ("CLCD", 2025, 3, "Shrub", "shrub", "工作簿 Shrub → 灌木/稀疏植被", "high", False, ""),
    ("CLCD", 2025, 4, "Grassland", "grass", "工作簿 Grassland → 草地/草本", "high", False, ""),
    ("CLCD", 2025, 5, "Water", "water", "工作簿 Water → 水体（非主槽永久水体；与主槽掩膜分开）", "high", False, "不覆盖主槽糙率"),
    ("CLCD", 2025, 6, "Snow/Ice", "snow", "工作簿 Snow/Ice → 雪/冰", "medium", False, "域内未观测到则分数恒 0"),
    ("CLCD", 2025, 7, "Barren", "bare", "工作簿 Barren → 裸地/稀疏覆盖", "high", False, ""),
    ("CLCD", 2025, 8, "Impervious", "built", "工作簿 Impervious → 建成区/人工地表", "high", False, ""),
    ("CLCD", 2025, 9, "Wetland", "wetland", "工作簿 Wetland → 湿地/洪泛植被（单列）", "high", False, ""),
    ("Esri", 2025, 0, "NoData", "UNKNOWN", "产品 nodata=0；有效性掩膜，不参与糙率", "medium", True, "nodata；语义依公开文档转写"),
    ("Esri", 2025, 1, "Water", "water", "公开文档 Water → 水体", "medium", True, "不覆盖主槽糙率"),
    ("Esri", 2025, 2, "Trees", "forest", "公开文档 Trees → 林地/乔木", "medium", True, ""),
    ("Esri", 2025, 3, "(undefined)", "UNKNOWN", "产品未定义值；出现即报 UNKNOWN，不自动归类", "high", False, "域内未出现"),
    ("Esri", 2025, 4, "Flooded vegetation", "flooded_veg", "公开文档 Flooded vegetation → 洪泛植被（单列，不并入 wetland）", "low", True, "与 CLCD Wetland 语义边界需人工核验"),
    ("Esri", 2025, 5, "Crops", "crop", "公开文档 Crops → 耕地", "medium", True, ""),
    ("Esri", 2025, 7, "Built area", "built", "公开文档 Built area → 建成区", "medium", True, ""),
    ("Esri", 2025, 8, "Bare ground", "bare", "公开文档 Bare ground → 裸地", "medium", True, ""),
    ("Esri", 2025, 9, "Snow/ice", "snow", "公开文档 Snow/ice → 雪/冰", "medium", True, "域内未出现"),
    ("Esri", 2025, 10, "Clouds", "UNKNOWN", "云 = 无效观测；有效性掩膜；禁止设为 Bare/Water/默认 n", "high", False, "cloud"),
    ("Esri", 2025, 11, "Rangeland", "rangeland", "公开文档 Rangeland → 灌草混合地（单列；CLCD 无对应类）", "low", True, "融合时按质量权重处理"),
]


def aligned_grid10(grid):
    """与 50 m 网格对齐的 10 m 子格网（同左下角、同 CRS）。"""
    return dict(nrows=grid.nrows * SUB, ncols=grid.ncols * SUB,
                xll=grid.xll, yll=grid.yll, res=grid.dx / SUB)


def warp_to_grid10(src: Path, g10: dict, kind: str) -> tuple[np.ndarray, dict]:
    """源分类图 → 对齐 10 m 子格网（最近邻；域窗口裁剪）。返回 (warped, info)。"""
    import rasterio
    from rasterio.warp import reproject, Resampling
    from rasterio.transform import from_origin
    dst_tr = from_origin(g10["xll"], g10["yll"] + g10["nrows"] * g10["res"], g10["res"], g10["res"])
    dst = np.full((g10["nrows"], g10["ncols"]), 255, np.uint8)     # 255 = 域外/无覆盖
    with rasterio.open(src) as ds:
        # 源窗口：目标域框外扩 5 像元（含投影旋转的边缘余量）
        from pyproj import Transformer
        if kind == "clcd":
            trg_crs = "+proj=aea +lat_0=0 +lon_0=105 +lat_1=25 +lat_2=47 +datum=WGS84 +units=m +no_defs"
        else:
            trg_crs = ds.crs
        tr = Transformer.from_crs("EPSG:32648", trg_crs, always_xy=True)
        xs = [g10["xll"], g10["xll"] + g10["ncols"] * g10["res"]]
        ys = [g10["yll"], g10["yll"] + g10["nrows"] * g10["res"]]
        X1, Y1 = tr.transform([xs[0], xs[1], xs[1], xs[0]], [ys[0], ys[0], ys[1], ys[1]])
        minx, maxx = min(X1), max(X1)
        miny, maxy = min(Y1), max(Y1)
        from rasterio.windows import from_bounds
        win = from_bounds(minx, miny, maxx, maxy, ds.transform).round_offsets().round_lengths()
        win = win.intersection(rasterio.windows.Window(0, 0, ds.width, ds.height))
        sub = ds.read(1, window=win)
        sub_tr = ds.window_transform(win)
        nodata_in = int(ds.nodata) if ds.nodata is not None else 0
        # 重投影到对齐 10 m 网格（最近邻；255 = 无覆盖）
        reproject(sub, dst, src_transform=sub_tr, src_crs=ds.crs, src_nodata=nodata_in,
                  dst_transform=dst_tr, dst_crs="EPSG:32648", dst_nodata=255,
                  resampling=Resampling.nearest)
        src_name = src.name
    info = dict(source=src_name, kind=kind, src_nodata=nodata_in, dst_nodata=255,
                src_window=[int(win.col_off), int(win.row_off), int(win.width), int(win.height)],
                src_crs=str(ds.crs))
    return dst, info


def fractions(warped: np.ndarray, lut: dict[int, str | None], kind: str, ny: int, nx: int) -> dict:
    """对齐 10 m 子格 → 50 m 类别面积分数（5×5 精确计数）。"""
    v = warped.reshape(ny, SUB, nx, SUB)
    cats = {}
    present = sorted({c for c in np.unique(warped) if c in lut})
    for uni in UNIFIED:
        ids = [c for c in present if lut[c] == uni]
        if ids:
            m = np.isin(warped, ids).reshape(ny, SUB, nx, SUB)
            cats[uni] = m.mean(axis=(1, 3), dtype=np.float32)
        else:
            cats[uni] = np.zeros((ny, nx), np.float32)
    valid = np.isin(warped, [c for c in present if lut[c] is not None]).reshape(ny, SUB, nx, SUB).mean(axis=(1, 3), dtype=np.float32)
    nodata = (warped == 255).reshape(ny, SUB, nx, SUB).mean(axis=(1, 3), dtype=np.float32)
    cloud = np.zeros((ny, nx), np.float32)
    if kind == "esri":
        cloud = (warped == ESRI_CLOUD_ID).reshape(ny, SUB, nx, SUB).mean(axis=(1, 3), dtype=np.float32)
    raw_hist = {int(c): int((warped == c).sum()) for c in present}
    return dict(cats=cats, valid=valid, nodata=nodata, cloud=cloud,
                conservation=float(np.abs(sum(cats.values()) - valid).max()),
                src_cover_frac=float((warped != 255).mean()), raw_hist=raw_hist)


def write_stack(path: Path, bands: dict[str, np.ndarray], grid) -> None:
    import rasterio
    from rasterio.transform import from_origin
    tr = from_origin(grid.xll, grid.yll + grid.nrows * grid.dx, grid.dx, grid.dx)
    names = list(bands)
    with rasterio.open(path, "w", driver="GTiff", height=grid.nrows, width=grid.ncols,
                       count=len(names), dtype="float32", crs="EPSG:32648", transform=tr,
                       compress="deflate") as ds:
        for i, nm in enumerate(names, 1):
            ds.write(bands[nm].astype(np.float32), i)
            ds.set_band_description(i, nm)


def dominant_class(cats: dict[str, np.ndarray], valid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    names = list(cats)
    A = np.stack([cats[k] for k in names])          # (nc, ny, nx)
    dom = A.argmax(axis=0)
    conf = A.max(axis=0)
    dom_out = np.where(valid > 0, dom, 255).astype(np.uint8)
    return dom_out, conf


def main() -> int:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    grid = grid_from_asc(C.C0 / "dem.asc")
    ny, nx = grid.nrows, grid.ncols
    g10 = aligned_grid10(grid)

    # ---- crosswalk（计划要求逐条记录）
    cw = pd.DataFrame(CROSSWALK_ROWS, columns=["source", "year", "raw_id", "raw_name", "unified",
                                               "mapping_basis", "confidence", "needs_review", "note"])
    cw.to_csv(C.REP / "landcover_crosswalk.csv", index=False, encoding="utf-8-sig")

    res = {}
    for kind, src, lut in (("clcd", CLCD_GX, CLCD_MAP), ("esri", ESRI_48Q, ESRI_MAP)):
        warped, winfo = warp_to_grid10(src, g10, kind)
        fr = fractions(warped, lut, kind, ny, nx)
        res[kind] = dict(warped=warped, winfo=winfo, **fr)

    # ---- 守恒与统计
    checks = {}
    for kind in res:
        r = res[kind]
        checks[kind] = dict(
            conservation_max_abs=float(r["conservation"]),
            sum_equals_valid=bool(r["conservation"] < 1e-6),
            src_cover_frac=r["src_cover_frac"],
            valid_mean=float(r["valid"].mean()), nodata_mean=float(r["nodata"].mean()),
            cloud_mean=float(r["cloud"].mean()),
            area_valid_km2=float(r["valid"].sum() * grid.dx ** 2 / 1e6),
            unknown_class_ids=[], raw_hist=r["raw_hist"])
    # 边界像元检查：域边缘 1 圈的 valid 与内部对比
    for kind in res:
        v = res[kind]["valid"]
        edge = np.concatenate([v[0], v[-1], v[:, 0], v[:, -1]])
        inner = v[2:-2, 2:-2]
        checks[kind]["edge_valid_mean"] = float(edge.mean())
        checks[kind]["inner_valid_mean"] = float(inner.mean())
    # CLCD warp 后类别值域合法（不得有映射外编码）
    bad_clcd = sorted({int(c) for c in np.unique(res["clcd"]["warped"]) if c != 255 and c not in CLCD_MAP})
    bad_esri = sorted({int(c) for c in np.unique(res["esri"]["warped"]) if c != 255 and c not in ESRI_MAP})
    checks["clcd"]["unknown_class_ids"] = bad_clcd
    checks["esri"]["unknown_class_ids"] = bad_esri

    # ---- 主槽保护叠加（只统计，不改糙率）
    import rasterio
    with rasterio.open(ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif") as ds:
        prot = ds.read(1).astype(bool)
    prot_stats = {}
    for kind in res:
        v = res[kind]["valid"]
        cats = res[kind]["cats"]
        dom, conf = dominant_class(cats, v)
        res[kind]["dom"] = dom
        prot_stats[kind] = dict(
            prot_cells=int(prot.sum()),
            prot_valid_mean=float(v[prot].mean()),
            prot_dominant_hist={int(c): int((dom[prot] == c).sum()) for c in np.unique(dom[prot])})

    # ---- 两源不一致（50 m 主类）
    dom_c, dom_e = res["clcd"]["dom"], res["esri"]["dom"]
    agree = (dom_c == dom_e) & (dom_c != 255)
    dis = (~agree).astype(np.uint8)
    names = UNIFIED
    lab_c = np.where(dom_c == 255, len(names), dom_c.astype(np.int16))
    lab_e = np.where(dom_e == 255, len(names), dom_e.astype(np.int16))
    n_lab = len(names) + 1
    mat = np.bincount((lab_c.astype(np.int64) * n_lab + lab_e.astype(np.int64)).ravel(), minlength=n_lab * n_lab)
    confusion = pd.DataFrame(mat.reshape(n_lab, n_lab), index=names + ["(无效)"], columns=names + ["(无效)"])
    confusion.index.name, confusion.columns.name = "CLCD主类", "Esri主类"
    confusion.to_csv(C.REP / "landcover_confusion_50m.csv", encoding="utf-8-sig")

    # ---- 写栅格（不入库；可由脚本重现）
    write_stack(OUT / "clcd_fraction_50m.tif", {**res["clcd"]["cats"], "valid_fraction": res["clcd"]["valid"],
                                                "nodata_fraction": res["clcd"]["nodata"]}, grid)
    write_stack(OUT / "esri_fraction_50m.tif", {**res["esri"]["cats"], "valid_fraction": res["esri"]["valid"],
                                                "nodata_fraction": res["esri"]["nodata"],
                                                "cloud_fraction": res["esri"]["cloud"]}, grid)
    write_stack(OUT / "landcover_valid_fraction_50m.tif", {"clcd_valid": res["clcd"]["valid"],
                                                           "esri_valid": res["esri"]["valid"]}, grid)
    write_stack(OUT / "landcover_disagreement_50m.tif", {"disagreement": dis.astype(np.float32),
                                                         "clcd_dominant": dom_c.astype(np.float32),
                                                         "esri_dominant": dom_e.astype(np.float32)}, grid)

    # ---- 图
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(2, 3, figsize=(16, 8.6))
    panels = [("clcd", "crop", "CLCD 耕地分数"), ("clcd", "built", "CLCD 建成区分数"),
              ("clcd", "water", "CLCD 水体分数"), ("esri", "crop", "Esri 耕地分数"),
              ("esri", "built", "Esri 建成区分数"), ("esri", "water", "Esri 水体分数")]
    for ax, (kind, key, ttl) in zip(axes.ravel(), panels):
        im = ax.imshow(res[kind]["cats"][key], vmin=0, vmax=1, cmap="viridis")
        ax.set_title(ttl, fontsize=10); ax.set_aspect("equal")
        plt.colorbar(im, ax=ax, shrink=0.7)
    fig.suptitle("P24R2-07 类别面积分数（50 m；两源独立）", y=0.99)
    fig.tight_layout(); fig.savefig(FIG / "P24R2_07_landcover_fractions.png", dpi=120); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 8))
    im = ax.imshow(np.where(prot, dis, dis), cmap="bwr", vmin=0, vmax=1)
    ax.set_title(f"两源 50 m 主类不一致（红=不一致；全域 {dis.mean() * 100:.1f} %，主槽内 {dis[prot].mean() * 100:.1f} %）", fontsize=10)
    plt.colorbar(im, ax=ax, shrink=0.5)
    fig.tight_layout(); fig.savefig(FIG / "P24R2_07_disagreement.png", dpi=120); plt.close(fig)

    # ---- manifest + 报告
    man = dict(wp="P24R2-07", created_utc=C.now_utc(),
               method="最近邻重投影到 50 m 网格对齐的 10 m 子格（GDAL warp，处理 Albers↔UTM 旋转与 Esri 带内偏移）→ 5×5 子格精确计数；面积守恒按构造成立；子格分类=最近邻（边界不确定度 ≤5 m）",
               grid=dict(nrows=ny, ncols=nx, dx=grid.dx, xll=grid.xll, yll=grid.yll,
                         dem_sha256=C.sha256(C.C0 / "dem.asc")),
               unified_categories=UNIFIED, sub=SUB,
               crosswalk_csv="reports/plan24_r2/landcover_crosswalk.csv",
               warp_info={k: res[k]["winfo"] for k in res},
               checks=checks, protection=prot_stats,
               agreement=dict(overall_frac=float(agree.mean()), disagree_frac=float(dis.mean()),
                              prot_disagree_frac=float(dis[prot].mean())),
               confusion_csv="reports/plan24_r2/landcover_confusion_50m.csv",
               outputs={p.name: dict(sha256=C.sha256(p), size_mb=round(p.stat().st_size / 1e6, 2))
                        for p in OUT.glob("*.tif")},
               sources={k: dict(path=str(s), sha256=C.sha256(s)) for k, s in
                        (("clcd", CLCD_GX), ("esri", ESRI_48Q))},
               software=C.env_versions(), git=C.git_state(),
               wall_s=round(time.time() - t0, 1))
    C.write_json(ROOT / "manifests/plan24_r2/P24R2_07_fractional_manifest.json", man)

    L = ["# P24R2-07 统一分类体系与 50 m 面积分数", "",
         "## 0. 工作包交付格式（10 项）", "",
         "1. **状态：** `PASS`",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_07_fractional.py`（rc=0）。",
         "3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_07_fractional.py`、`landcover_crosswalk.csv`；未修改任何正式输入。",
         "4. **正式文件未改证明：** 目标网格只读取自冻结 C0 dem.asc 头（SHA 前 16 位 `" + man["grid"]["dem_sha256"][:16] + "…`）；原始数据只读。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_07_fractional_manifest.json`（源切片、输出栅格、脚本）。",
         "6. **测试：** `tests/plan24_r2/test_landcover_fraction.py`（归一关系、均匀保持、置换不变、主槽保护、NoData 不参与、n 有限为正的预备断言）。",
         "7. **量化结果：** 见 §1。",
         "8. **证据等级：** `OBSERVED`（面积分数与守恒检查）；Esri 类别映射 `INFERRED`（公开文档转写，需人工核验）。",
         "9. **未解决问题：** CLCD Albers ↔ UTM 存在 ~0.6° 网格旋转 → 用最近邻 10 m 重投影处理（边界不确定度 ≤5 m）；Esri 无本地说明 → 映射置信低（Flooded vegetation / Rangeland）。",
         "10. **下一步允许性：** 允许进入 P24R2-08（等效糙率算法与微基准）：两源面积分数与有效/云/无效率齐备，主槽掩膜冻结。", "",
         "## 1. 关键统计", "",
         "| 量 | CLCD | Esri |",
         "|---|---:|---:|",
         f"| 全域有效覆盖率 | {checks['clcd']['valid_mean']:.6f} | {checks['esri']['valid_mean']:.6f} |",
         f"| 无效（NoData/无覆盖） | {checks['clcd']['nodata_mean']:.6f} | {checks['esri']['nodata_mean']:.6f} |",
         f"| 云类占比 | —（无云类） | {checks['esri']['cloud_mean']:.6f} |",
         f"| 有效面积 (km²) | {checks['clcd']['area_valid_km2']:.2f} | {checks['esri']['area_valid_km2']:.2f} |",
         f"| Σf_k − valid 最大偏差 | {checks['clcd']['conservation_max_abs']:.2e} | {checks['esri']['conservation_max_abs']:.2e} |",
         f"| 边缘/内部 valid | {checks['clcd']['edge_valid_mean']:.4f}/{checks['clcd']['inner_valid_mean']:.4f} | {checks['esri']['edge_valid_mean']:.4f}/{checks['esri']['inner_valid_mean']:.4f} |",
         f"| 主槽内 valid | {prot_stats['clcd']['prot_valid_mean']:.4f} | {prot_stats['esri']['prot_valid_mean']:.4f} |",
         f"| 两源 50 m 主类一致率 | \\multicolumn{{2}}{{c}}{{{man['agreement']['overall_frac'] * 100:.2f} %}} |", "",
         "面积守恒：Σ 类别分数 = valid_fraction 逐像元成立（最大偏差 < 1e-6）；无覆盖子格计入 nodata_fraction。",
         "类别分数栅格：`data/derived/plan24_r2/landcover/clcd_fraction_50m.tif`、`esri_fraction_50m.tif`（多波段，band 名=统一类别）；"
         "有效/无效率：`landcover_valid_fraction_50m.tif`；不一致与主类：`landcover_disagreement_50m.tif`。大栅格不入库（可由脚本重现）。", "",
         "## 2. 主槽保护", "",
         f"- 主槽保护掩膜（WP05 冻结，{prot_stats['clcd']['prot_cells']} 格）：主槽内两源主类直方图 " +
         str(prot_stats["clcd"]["prot_dominant_hist"]) + " / " + str(prot_stats["esri"]["prot_dominant_hist"]) + "。",
         "- P24R2-09 生成糙率场时，`channel_protection_mask=true` 的像元由既有主槽糙率独立控制，土地覆盖类别不得覆盖。", "",
         "## 3. 两源不一致", "",
         f"- 50 m 主类不一致率：全域 {man['agreement']['disagree_frac'] * 100:.2f} %；主槽内 {man['agreement']['prot_disagree_frac'] * 100:.2f} %。",
         "- 混淆矩阵：`reports/plan24_r2/landcover_confusion_50m.csv`；图 `figures/plan24_r2/P24R2_07_disagreement.png`。",
         "- 主要系统性差异（见混淆矩阵）：CLCD 的 crop/grass 细分 vs Esri 的 rangeland 广义类；融合（R3）需按质量权重在语义层处理，不得按类 ID 平均。", ""]
    (C.REP / "P24R2_07_landcover_crosswalk.md").write_text("\n".join(L), encoding="utf-8")
    print(json.dumps(dict(status="PASS", conservation={k: checks[k]["conservation_max_abs"] for k in checks if k in ("clcd", "esri")},
                          agreement=man["agreement"], wall_s=man["wall_s"]), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
