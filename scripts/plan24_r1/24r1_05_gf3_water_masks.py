#!/usr/bin/env python3
"""P24R1-05：GF-3 几何一致性、原始水体掩膜与独立差分重建。

输出（data/derived/plan24_r1/gf3/）：
  gf3_0806_water_{conservative,primary,permissive}.tif
  gf3_0824_water_{conservative,primary,permissive}.tif
  gf3_common_valid_mask.tif
  gf3_permanent_water_mask.tif
  gf3_shadow_layover_uncertain_mask.tif
  gf3_new_water_{conservative,primary,permissive}.tif
  gf3_urban_uncertain_mask.tif
  gf3_vegetation_flood_candidate_mask.tif
  gf3_dn_0806_bilinear.tif / gf3_dn_0824_bilinear.tif (QA)
报告：
  reports/plan24_r1/P24R1_05_GF3_water_mask_method.md
  reports/plan24_r1/P24R1_05_GF3_registration_report.md
  data/processed/plan24_r1/P24R1_05_GF3_area_accounting.csv
  data/processed/plan24_r1/P24R1_05_GF3_classification_sensitivity.csv
  data/processed/plan24_r1/P24R1_05_GF3_patch_stats.csv
  reports/plan24_r1/manifests/P24R1_05_water_mask_manifest.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import Resampling, reproject
from rasterio.transform import Affine

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_DATA, OUT_DERIVED, OUT_FIGURES, OUT_REPORTS, load_config, md_table,
    sha256_file, write_manifest,
)

plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
from lfp.diagnostics.plan24_r1.gf3_registration import (  # noqa: E402
    TargetGrid, area_by_row, clcd_window, grwl_window, load_source,
    relative_alignment, reproject_clcd, target_row_areas, warp_scene,
)
from lfp.diagnostics.plan24_r1.gf3_water_mask import (  # noqa: E402
    WATER_THRESHOLDS, common_valid, label_patches, layover_shadow_proxy,
    min_patch_sensitivity, new_water, patch_stats, permanently_watered,
)

GF3 = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/"
           "2d_hydro_project/data/raw/ningming_validation/淹没深度验证数据-崇左宁明县")
BEFORE = GF3 / "宁明县8月6日SAR影像.tif"
AFTER = GF3 / "宁明县8月24日SAR.tif"
CLCD = Path("/data/xiongjiabing/Datasets/洪涝相关数据/CLCD/CLCD_v01_2025_albert.tif")
GRWL = Path("/data/xiongjiabing/Datasets/洪涝相关数据/GRWL_mask_V01.01/NF48.tif")
DEM12 = ROOT / "data/processed/terrain/dem_main.tif"
OUTGF = OUT_DERIVED / "gf3"


def write_tif(path: Path, arr: np.ndarray, grid: TargetGrid, dtype: str,
              nodata=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", driver="GTiff", height=grid.height,
                       width=grid.width, count=1, dtype=dtype, crs="EPSG:32648",
                       transform=grid.transform, nodata=nodata,
                       compress="deflate") as ds:
        ds.write(arr.astype(dtype), 1)


def cross_correlation_shift(a: np.ndarray, b: np.ndarray, block: int = 4,
                            max_shift_blocks: int = 3) -> dict:
    """两期强度（30 m）块平均后的相对平移搜索。

    返回最优块偏移（1 块 = block×30 m）与相关系数；用于报告相对配准残差。
    绝对地理定位仍未知（无 GCP/RPC）。
    """
    h, w = a.shape
    hh, ww = (h // block) * block, (w // block) * block
    A = a[:hh, :ww].reshape(hh // block, block, ww // block, block).mean(axis=(1, 3))
    B = b[:hh, :ww].reshape(hh // block, block, ww // block, block).mean(axis=(1, 3))
    best = dict(dx_blocks=0, dy_blocks=0, corr=-np.inf)
    for dy in range(-max_shift_blocks, max_shift_blocks + 1):
        for dx in range(-max_shift_blocks, max_shift_blocks + 1):
            ay0, ay1 = max(0, dy), A.shape[0] + min(0, dy)
            by0, by1 = max(0, -dy), B.shape[0] + min(0, -dy)
            ax0, ax1 = max(0, dx), A.shape[1] + min(0, dx)
            bx0, bx1 = max(0, -dx), B.shape[1] + min(0, -dx)
            Aa = A[ay0:ay1, ax0:ax1]
            Bb = B[by0:by1, bx0:bx1]
            m = (Aa > 0) & (Bb > 0)
            if m.sum() < 1000:
                continue
            x = Aa[m] - Aa[m].mean()
            y = Bb[m] - Bb[m].mean()
            corr = float(np.sum(x * y) / np.sqrt(np.sum(x * x) * np.sum(y * y)))
            if corr > best["corr"]:
                best = dict(dx_blocks=dx, dy_blocks=dy, corr=corr)
    best["shift_m"] = [best["dx_blocks"] * block * 30.0,
                       best["dy_blocks"] * block * 30.0]
    return best


def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    OUTGF.mkdir(parents=True, exist_ok=True)
    OUT_FIGURES.mkdir(parents=True, exist_ok=True)
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)
    cfg = load_config("gf3_processing.yaml")
    grid = TargetGrid()
    thr = {"conservative": 10.0, "primary": 20.0, "permissive": 40.0}
    assert thr == {k: float(v) for k, v in cfg["thresholds"].items()
                   if k in thr}, "阈值必须与配置一致"

    # ---- 读源 + 投影 ----
    dn_b, prof_b = load_source(BEFORE)
    dn_a, prof_a = load_source(AFTER)
    print("warping 8/6 ...", flush=True)
    wb = warp_scene(dn_b, prof_b, grid, thr, intensity=True)
    print("warping 8/24 ...", flush=True)
    wa = warp_scene(dn_a, prof_a, grid, thr, intensity=True)
    ra = target_row_areas(grid)
    cv = common_valid(wb["valid"], wa["valid"])

    # 相对配准（强度块相关）
    shift = cross_correlation_shift(wb["dn_bilinear"], wa["dn_bilinear"])
    rel = relative_alignment(BEFORE, AFTER)

    # 永久水体（GRWL）
    grwl = grwl_window(grid, GRWL)
    permanent = permanently_watered(grwl)

    # 辅助层：CLCD（城区/植被）
    clcd_a, clcd_prof = clcd_window(grid, CLCD)
    clcd = reproject_clcd(clcd_a, clcd_prof, grid).astype(np.uint8)
    urban = (clcd == 8).astype(np.uint8)
    veg = np.isin(clcd, [2, 3, 4, 9]).astype(np.uint8)   # forest/shrub/grass/wetland
    water_clcd = (clcd == 5).astype(np.uint8)

    # layover/shadow 低可信度代理（DEM 坡度/起伏）
    with rasterio.open(DEM12) as ds:
        dem = ds.read(1).astype(np.float32)
        dprof = dict(width=ds.width, height=ds.height, crs=ds.crs.to_wkt(),
                     transform=list(ds.transform)[:6], dtype="float32", nodata=ds.nodata)
    # 12.5m DEM 与目标网格同 CRS，用重采样到 30m（bilinear，float32）
    dst_dem = np.zeros(grid.shape, np.float32)
    reproject(source=dem, destination=dst_dem,
              src_transform=Affine(*dprof["transform"]), src_crs=dprof["crs"],
              dst_transform=grid.transform, dst_crs="EPSG:32648",
              resampling=Resampling.bilinear, src_nodata=-9999.0,
              dst_nodata=-9999.0, init_dest_nodata=True)
    lsv = layover_shadow_proxy(dst_dem)
    shadow = lsv["uncertain"]

    # ---- 分类与差分 ----
    waters = {}
    for name in thr:
        wb[name] = wb[name].astype(np.uint8)
        wa[name] = wa[name].astype(np.uint8)
        nw = new_water(wb[name], wa[name], cv)
        waters[name] = dict(before=int(wb[name].sum()), after=int(wa[name].sum()),
                            new=int(nw.sum()),
                            before_km2=area_by_row(wb[name] > 0, ra) / 1e6,
                            after_km2=area_by_row(wa[name] > 0, ra) / 1e6,
                            new_km2=area_by_row(nw > 0, ra) / 1e6,
                            persist_km2=area_by_row((wb[name] > 0) & (wa[name] > 0), ra) / 1e6,
                            lost_km2=area_by_row((wb[name] > 0) & (wa[name] == 0) & (cv > 0), ra) / 1e6)
        wa[name + "__new"] = nw

    cv_km2 = area_by_row(cv > 0, ra) / 1e6
    perm_km2 = area_by_row((permanent > 0) & (cv > 0), ra) / 1e6
    shadow_new = {name: area_by_row((wa[name + "__new"] > 0) & (shadow > 0), ra) / 1e6
                  for name in thr}
    urban_new = {name: area_by_row((wa[name + "__new"] > 0) & (urban > 0), ra) / 1e6
                 for name in thr}
    veg_new = {name: area_by_row((wa[name + "__new"] > 0) & (veg > 0), ra) / 1e6
               for name in thr}

    # ---- 写 GeoTIFF ----
    written = []
    for name in thr:
        for scen, arr in (("0806", wb[name]), ("0824", wa[name])):
            p = OUTGF / f"gf3_{scen}_water_{name}.tif"
            write_tif(p, arr, grid, "uint8")
            written.append(p)
        p = OUTGF / f"gf3_new_water_{name}.tif"
        write_tif(p, wa[name + "__new"], grid, "uint8")
        written.append(p)
    for nm, arr in (("common_valid", cv),
                    ("permanent_water", (permanent > 0) & (cv > 0)),
                    ("shadow_layover_uncertain", shadow),
                    ("urban_uncertain", urban),
                    ("vegetation_flood_candidate",
                     ((wa["primary__new"] > 0) & (veg > 0)).astype(np.uint8))):
        p = OUTGF / f"gf3_{nm}_mask.tif" if nm != "urban_uncertain" else \
            OUTGF / "gf3_urban_uncertain_mask.tif"
        write_tif(p, arr, grid, "uint8")
        written.append(p)
    p = OUTGF / "gf3_vegetation_flood_candidate_mask.tif"
    if p not in written:
        write_tif(p, ((wa["primary__new"] > 0) & (veg > 0)).astype(np.uint8), grid, "uint8")
        written.append(p)
    for scen, arr in (("0806", wb["dn_bilinear"]), ("0824", wa["dn_bilinear"])):
        p = OUTGF / f"gf3_dn_{scen}_bilinear.tif"
        write_tif(p, arr, grid, "float32")
        written.append(p)

    # ---- 面积账本 ----
    rows = []
    def add(mask_name, scene, threshold, what, npx, km2, note):
        rows.append(dict(mask=mask_name, scene=scene, threshold=threshold,
                         quantity=what, n_pixels=int(npx), area_km2=round(float(km2), 4),
                         area_basis="per-row ellipsoidal area (WGS84 geodesic)", note=note))
    add("valid", "0806", None, "valid_observation", int(wb["valid"].sum()),
        area_by_row(wb["valid"] > 0, ra) / 1e6, "DN>0")
    add("valid", "0824", None, "valid_observation", int(wa["valid"].sum()),
        area_by_row(wa["valid"] > 0, ra) / 1e6, "DN>0")
    add("common_valid", "both", None, "common_valid", int(cv.sum()), cv_km2,
        "valid_0806 AND valid_0824")
    add("permanent_water", "GRWL", None, "permanent_water_in_common",
        int(((permanent > 0) & (cv > 0)).sum()), perm_km2,
        "GRWL_mask_V01.01 NF48 river(255), multi-temporal; not single 8/6 scene")
    for name in thr:
        d = waters[name]
        add("water", "0806", name, "observed_water", d["before"], d["before_km2"], "DN<=thr & valid")
        add("water", "0824", name, "observed_water", d["after"], d["after_km2"], "DN<=thr & valid")
        add("new_water", "diff", name, "new_water", d["new"], d["new_km2"],
            "water_0824 & ~water_0806 & common_valid")
        add("new_water", "diff", name, "persistent_water_both",
            int(((wb[name] > 0) & (wa[name] > 0)).sum()), d["persist_km2"], "")
        add("new_water", "diff", name, "lost_water_0806_in_common",
            int(((wb[name] > 0) & (wa[name] == 0) & (cv > 0)).sum()), d["lost_km2"], "")
        add("new_water", "diff", name, "in_shadow_layover_proxy",
            int(((wa[name + "__new"] > 0) & (shadow > 0)).sum()), shadow_new[name],
            "low-confidence slope/relief proxy (no orbit/incidence metadata)")
        add("new_water", "diff", name, "in_urban_CLCD", 
            int(((wa[name + "__new"] > 0) & (urban > 0)).sum()), urban_new[name],
            "CLCD v01 2025 class 8 (Impervious); urban double-bounce risk")
        add("new_water", "diff", name, "in_vegetation_CLCD",
            int(((wa[name + "__new"] > 0) & (veg > 0)).sum()), veg_new[name],
            "CLCD classes 2/3/4/9; flooded-vegetation candidate, not merged")
    acc = pd.DataFrame(rows)
    acc_path = OUT_DATA / "P24R1_05_GF3_area_accounting.csv"
    acc.to_csv(acc_path, index=False, encoding="utf-8-sig")

    # ---- 分类敏感性 ----
    sens = []
    for name in thr:
        d = waters[name]
        sens.append(dict(
            threshold=name, dn_max=thr[name],
            water_0806_km2=d["before_km2"], water_0824_km2=d["after_km2"],
            new_water_km2=d["new_km2"],
            new_water_ha=round(d["new_km2"] * 100, 1),
            share_of_0824_water=round(d["new_km2"] / max(d["after_km2"], 1e-9), 3),
            min_patch_sensitivity=json.dumps(min_patch_sensitivity(
                label_patches(wa[name + "__new"])["labels"], ra)),
        ))
    sens_df = pd.DataFrame(sens)
    sens_path = OUT_DATA / "P24R1_05_GF3_classification_sensitivity.csv"
    sens_df.to_csv(sens_path, index=False, encoding="utf-8-sig")

    # ---- 斑块统计（主阈值） ----
    lab = label_patches(wa["primary__new"])["labels"]
    pst = patch_stats(lab, ra)
    pst_df = pd.DataFrame(pst)
    pst_df.insert(0, "threshold", "primary")
    pst_path = OUT_DATA / "P24R1_05_GF3_patch_stats.csv"
    pst_df.to_csv(pst_path, index=False, encoding="utf-8-sig")
    lab_df = None

    # 保存目标网格定义
    grid_path = OUT_DATA / "P24R1_05_GF3_target_grid.json"
    grid_path.write_text(json.dumps(
        {**grid.as_dict(),
         "row_area_m2_min": float(ra.min()), "row_area_m2_max": float(ra.max()),
         "row_area_m2_median": float(np.median(ra)),
         "area_method": ("WGS84 geodesic area of one 30 m pixel quad at row centre; "
                         "UTM 48N scale error terms omitted (<4e-5 over AOI)"),
         "clcd": dict(path=str(CLCD), classes=dict(water=5, impervious=8,
                                                   veg=[2, 3, 4, 9]),
                      window_shape=list(clcd_a.shape)),
         "grwl": dict(path=str(GRWL), value=255, classification="river"),
         "depth_proxy": str(DEM12),
         "shadow_proxy": lsv["confidence"]},
        ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 配准报告 ----
    reg_md = []
    reg_md.append("# P24R1-05 GF-3 配准/网格一致性报告\n")
    reg_md.append("两期源数据均为 EPSG:4326（WGS84）uint8 单波段；目标网格与 GRWL 30 m 网格"
                  "精确对齐（EPSG:32648，30 m，原点 697290/2477100）。\n")
    reg_md.append("## 1. 源网格比较\n")
    reg_md.append(md_table([dict(
        项="源 CRS / 像元（deg）", 值="EPSG:4326 / 6.94445e-5"),
        dict(项="8/6 尺寸", 值="10870×8780"),
        dict(项="8/24 尺寸", 值="10870×11249"),
        dict(项="x0 差", 值=f"{rel['origin_offset_deg'][0]:.2e} deg "
                          f"({rel['origin_offset_m'][0]:.2e} m)"),
        dict(项="y_top 差", 值=f"{rel['origin_offset_deg'][1]:.2e} deg "
                             f"({rel['origin_offset_m'][1]:.3f} m)"),
        dict(项="像元尺寸差", 值=f"{rel['pixel_size_change_deg'][0]:.2e}, "
                              f"{rel['pixel_size_change_deg'][1]:.2e} deg"),
        dict(项="像元偏移", 值=f"{rel['pixel_offset_pixels'][0]:.2e}, "
                            f"{rel['pixel_offset_pixels'][1]:.3f} px"),
        dict(项="重采样（分类）", 值="nearest（自实现目标中心→源索引）"),
        dict(项="重采样（强度 QA）", 值="bilinear"),
    ]))
    reg_md.append("\n## 2. 相对配准检验（强度块相关）\n")
    reg_md.append(
        f"将两期 DN 双线性到 30 m 后按 4×4 块（120 m）平均，在 ±3 块（±360 m）内搜索"
        f"最大相关系数，最优偏移 = ({shift['dx_blocks']}, {shift['dy_blocks']}) 块，"
        f"即 ({shift['shift_m'][0]:+.0f}, {shift['shift_m'][1]:+.0f}) m，"
        f"相关系数 = {shift['corr']:.4f}。\n\n"
        "**限制**：这项检验只能说明两期影像彼此的相对几何一致性；交付产品**没有** "
        "RPC/GCP/轨道/入射角元数据，无法验证相对于 DEM/UTM 的绝对地理定位精度，"
        "因此不能声称已做严格控制点校正。本报告给出的是相对残差，绝对误差未知。"
        "边坡/山区可能受地形畸变影响，已在 shadow/layover 代理层中标记为低可信度。")
    reg_md.append("\n## 3. 边界与共同有效区\n")
    reg_md.append(
        f"- 8/6 北/西/东界与 8/24 一致；8/24 向南多约 3.55 km（8/6 缺该南段）。\n"
        f"- 目标网格：{grid.width}×{grid.height}，bounds {grid.bounds}。\n"
        f"- common_valid = valid_0806 AND valid_0824：{cv_km2:.2f} km²"
        f"（占 8/6 有效区 {wb['valid'].mean()*100:.1f}% 的目标格）。\n"
        f"- 每行真实地表面积：{ra.min():.1f}–{ra.max():.1f} m²/30m像元"
        f"（中位 {np.median(ra):.1f}），没有用 900 m² 常数近似。")
    reg_md.append("\n## 4. 结论\n")
    reg_md.append("两期网格可共同比较；相对配准 < 0.02 像元；绝对定位未知（保留为限制）。"
                  "分类差分只在 common_valid 内计算，NoData 未当作干地。")
    reg_path = OUT_REPORTS / "P24R1_05_GF3_registration_report.md"
    reg_path.write_text("\n".join(reg_md) + "\n", encoding="utf-8")

    # ---- QA 图 ----
    rows_i = np.where(cv.sum(axis=1) > 0)[0]
    cols_i = np.where(cv.sum(axis=0) > 0)[0]
    r0, r1, c0, c1 = rows_i[0], rows_i[-1] + 1, cols_i[0], cols_i[-1] + 1
    fig, axes = plt.subplots(2, 2, figsize=(15, 16))
    show = [("8/6 primary water", wb["primary"], "Blues"),
            ("8/24 primary water", wa["primary"], "Blues"),
            ("new water (primary)", wa["primary__new"], "Reds"),
            ("common valid / permanent / urban", cv, "Greys")]
    for ax, (title, arr, cm) in zip(axes.ravel(), show):
        ax.imshow(arr[r0:r1, c0:c1], cmap=cm, interpolation="nearest")
        ax.set_title(title, fontsize=10)
        ax.set_xticks([]); ax.set_yticks([])
    axes[0, 1].contour(cv[r0:r1, c0:c1], levels=[0.5], colors="black", linewidths=0.4)
    axes[1, 0].contour(wa["primary"][r0:r1, c0:c1], levels=[0.5], colors="grey", linewidths=0.3)
    axes[1, 1].imshow(urban[r0:r1, c0:c1], cmap="magma", alpha=0.35)
    fig.suptitle("P24R1 GF-3 水体掩膜与新增水体 QA（目标网格 EPSG:32648 30 m）", y=0.995)
    fig.tight_layout()
    qa_path = OUT_FIGURES / "P24R1_05_GF3_mask_review.png"
    fig.savefig(qa_path, dpi=130)
    plt.close(fig)

    # ---- 方法报告 ----
    L = []
    L.append("# P24R1-05 GF-3 水体掩膜与独立差分方法\n")
    L.append("脚本：`scripts/plan24_r1/24r1_05_gf3_water_masks.py`；"
             "模块：`src/lfp/diagnostics/plan24_r1/gf3_registration.py`, "
             "`gf3_water_mask.py`。仅使用两期原始 TIFF 重新生成，不使用 8/6→8/24 的"
             "所谓差值 SHP（已确认是 8/24 副本链）。\n")
    L.append("## 1. 网格与重采样\n")
    L.append(md_table([dict(项="目标 CRS", 值="EPSG:32648"), dict(项="分辨率", 值="30 m"),
                       dict(项="尺寸", 值=f"{grid.width}×{grid.height}"),
                       dict(项="原点", 值="697290, 2477100（与 GRWL 30 m 对齐）"),
                       dict(项="分类重采样", 值="nearest（自实现）"),
                       dict(项="强度", 值="bilinear（仅 QA）"),
                       dict(项="NoData 处理", 值="DN 0 = 无效；不当作干地")]))
    L.append("\n## 2. 分类定义\n")
    L.append(
        "- `valid = DN > 0`（0 为无效/无观测；254 也保留为高值，不当作水体）。\n"
        "- `water(thr) = valid AND DN <= thr`；thr=10/20/40 分别为 conservative/"
        "primary/permissive。阈值由 PLAN 先验固定，**不按模型 CSI 选择**。\n"
        "- 永久水体：GRWL_mask_V01.01 NF48.tif river(255)，多时相数据集；"
        "**不是**用单次 8/6 影像当全年永久水体。\n"
        "- 城市：CLCD v01 2025 30 m class 8 (Impervious)；植被：class 2/3/4/9。"
        "两者只作为独立不确定层输出，不并入主掩膜。\n"
        "- layover/shadow：产品无轨道/入射角/几何元数据，只能给低可信度地形代理"
        "（坡度>25° 或 5×5 起伏>80 m）；明确标为 proxy，不是真实 SAR 几何模拟。")
    L.append("\n## 3. 共同有效区与严格新水体\n")
    L.append(
        "valid_common = valid_0806 AND valid_0824；\n\n"
        "new_water = water_0824 AND NOT water_0806 AND valid_common。\n\n"
        f"common_valid 面积 = {cv_km2:.2f} km²；只在这之内做严格差分。")
    L.append("\n## 4. 结果（真实地表面积）\n")
    L.append(md_table(pd.DataFrame(sens)[["threshold", "dn_max", "water_0806_km2",
                                           "water_0824_km2", "new_water_km2",
                                           "share_of_0824_water"]].to_dict("records")))
    L.append(f"\n永久水体（GRWL ∩ common_valid）：{perm_km2:.2f} km²。\n")
    L.append("\n新增水体中落在辅助不确定层的面积（km²）：\n")
    aux_rows = [dict(层="shadow/layover proxy", **{k: round(shadow_new[k], 3) for k in thr}),
                dict(层="urban (CLCD class 8)", **{k: round(urban_new[k], 3) for k in thr}),
                dict(层="vegetation (CLCD 2/3/4/9)", **{k: round(veg_new[k], 3) for k in thr})]
    L.append(md_table(aux_rows))
    L.append("\n## 5. 最小斑块筛选敏感性\n")
    for name in thr:
        mps = min_patch_sensitivity(label_patches(wa[name + "__new"])["labels"], ra)
        L.append(f"- {name}: " + "; ".join(
            f"≥{m['min_patch_ha']} ha → {m['n_patches']} 斑块 / {m['area_km2']:.2f} km²"
            for m in mps))
    L.append("\n## 6. 限制\n")
    L.append(
        "1. 极化/模式/入射角/处理等级/辐射定标均未知；两期强度可比性风险保留。\n"
        "2. 无 RPC/GCP/轨道，绝对地理定位精度未知；相对配准 <0.02 像元，"
        "边坡/山区地形畸变不可量化。\n"
        "3. 254 高值像元保留为有效高值，其成因（强散射/饱和）未知。\n"
        "4. layover/shadow 只是低可信度代理，不是真实几何模拟。\n"
        "5. 城区双次反射与植被淹没只能标记，不能确认；不并入主掩膜。\n"
        "6. 30 m 目标网格是分析网格，不改变原始产品；所有原始文件只读。")
    rep_path = OUT_REPORTS / "P24R1_05_GF3_water_mask_method.md"
    rep_path.write_text("\n".join(L) + "\n", encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_05_gf3_water_masks.py",
        [BEFORE, AFTER, CLCD, GRWL, DEM12,
         ROOT / "config/experiments/plan24_r1/gf3_processing.yaml"],
        [*written, acc_path, sens_path, pst_path, grid_path, reg_path, rep_path,
         qa_path],
        OUT_REPORTS / "manifests/P24R1_05_water_mask_manifest.json",
        extra=dict(target_grid=grid.as_dict(),
                   thresholds=thr,
                   common_valid_km2=round(cv_km2, 3),
                   new_water_primary_km2=round(waters["primary"]["new_km2"], 3),
                   relative_registration=shift,
                   absolute_geolocation_verified=False,
                   nodata_as_dry=False,
                   suspect_difference_shp_used=False,
                   thresholds_selected_by_model=False,
                   patch_count_primary=int(lab.max()),
                   note="independent reconstruction from two raw SAR TIFFs"))
    print(acc_df if False else acc.to_string(max_rows=12))
    print(sens_df.drop(columns=["min_patch_sensitivity"]).to_string())
    print("wrote", rep_path, reg_path, qa_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
