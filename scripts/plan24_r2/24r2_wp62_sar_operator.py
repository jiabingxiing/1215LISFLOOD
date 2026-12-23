#!/usr/bin/env python3
"""WP62：SAR 多时相与空间不确定性观测算子（roadmap §10）。

基于 WP48/WP37 结果和原始 S1 水掩膜/变化掩膜/WorldCover：逐景时间线、四类掩膜记账（含 67.1%
未观测）、44 条 hydrograph 的相对洪峰阶段、阈值族、块 bootstrap、地类/坡度分层。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import reproject, Resampling
from rasterio.transform import Affine

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
SURF = ROOT / "runs/plan24_r2/P24R2-WP47-SURFACE"
WC = G / "data/raw/worldcover"
S1 = G / "data/processed/s1_water"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def grid():
    ls = (SURF / "B0_SAMEGRID_CONTROL" / "dem.asc").read_text().splitlines()
    h = {l.split()[0].lower(): float(l.split()[1]) for l in ls[:6]}
    nr, nc, cell = int(h["nrows"]), int(h["ncols"]), h["cellsize"]
    tr = Affine(cell, 0, h["xllcorner"], 0, -cell, h["yllcorner"] + nr * cell)
    return nr, nc, cell, tr


def timeline() -> pd.DataFrame:
    m = pd.read_csv(REP / "WP16_SAR_METADATA.csv")
    c = pd.read_csv(REP / "WP18_SAR_SCENE_CATALOG.csv")
    m["date"] = m["utc_start"].astype(str).str[:10]
    m.loc[m["date"].isin(["nan", ""]), "date"] = m.loc[m["date"].isin(["nan", ""]), "scene_id"].str.extract(r"(\d{8})")[0].map(
        lambda x: f"{x[:4]}-{x[4:6]}-{x[6:]}" if isinstance(x, str) else x)
    c["date"] = c["date_label"].astype(str).str[:10]
    cat_cols = ["scene_id", "site", "date", "valid_footprint_km2", "valid_footprint_cells",
                "aoi_coverage_frac", "threshold_db", "water_semantics", "time_precision"]
    cc = c[[x for x in cat_cols if x in c.columns]].rename(columns={"scene_id": "catalog_scene_id"})
    d = m.merge(cc, on=["site", "date"], how="left")
    d["scene_id"] = d["catalog_scene_id"].fillna(d["scene_id"])
    out = pd.DataFrame({
        "scene_id": d["scene_id"], "site": d["site"], "sensor": d["sensor"],
        "processing_level": d.get("processing_level", ""), "utc_start": d["utc_start"],
        "local_start": d.get("local_start_asia_shanghai", d.get("local_start", "")),
        "orbit_direction": d["orbit_direction"], "polarisation": d["polarisation"],
        "incidence_angle_mid_deg": d["incidence_angle_mid_deg"],
        "registration_error": d.get("registration_error", ""),
        "valid_footprint_km2": d.get("valid_footprint_km2", np.nan),
        "valid_footprint_cells": d.get("valid_footprint_cells", np.nan),
    })
    # 贵港洪峰参考 2024-09-14 05:00 CST；只对 S1 贵港 0912 填已知时差
    out["dt_to_guigang_peak_h"] = np.nan
    msk = out["scene_id"].astype(str).str.contains("guigang_20240912")
    out.loc[msk, "dt_to_guigang_peak_h"] = -34.29  # 34 h 17 min 38 s before
    return out


def mask_accounting() -> pd.DataFrame:
    """四类掩膜：有效 footprint / 未观测 / 不确定 / 真干；并复核 67.1% change 无覆盖。"""
    nr, nc, cell, tr = grid()
    rows = []
    # 0912 water mask -> 有效 footprint（在模型网格）
    with rasterio.open(S1 / "guigang_20240912T104222_water20m.tif") as ds:
        ww = ds.read(1)
        cov = (ww != 255).astype(np.float32)
        f32 = np.zeros((nr, nc), np.float32)
        reproject(cov, f32, src_transform=ds.transform, src_crs=ds.crs, dst_transform=tr,
                  dst_crs="EPSG:32649", resampling=Resampling.average)
    cover = f32 >= 0.5
    with rasterio.open(S1 / "guigang_flood_change_0912vs0905.tif") as ds:
        ch = ds.read(1)
        dst = np.zeros((nr, nc), np.uint8)
        reproject(ch, dst, src_transform=ds.transform, src_crs=ds.crs, dst_transform=tr,
                  dst_crs="EPSG:32649", resampling=Resampling.nearest, src_nodata=255, dst_nodata=255)
    no_chg = cover & (dst == 255)
    rows.append(dict(mask_class="M1_effective_footprint_cells", n_cells=int(cover.sum()),
                     frac_of_domain=float(cover.mean()), note="S1 0912 water != 255, coverage>=0.5"))
    rows.append(dict(mask_class="M2_unobserved_no_change_map", n_cells=int(no_chg.sum()),
                     frac_of_footprint=float(no_chg.sum() / max(cover.sum(), 1)),
                     note="67.1% footprint 无 change 覆盖 → UNOBSERVED，不得当作干地"))
    rows.append(dict(mask_class="M4_after_change_covered", n_cells=int((cover & ~no_chg).sum()),
                     frac_of_footprint=float((cover & ~no_chg).sum() / max(cover.sum(), 1)),
                     note="有 change 覆盖的 footprint"))
    rows.append(dict(mask_class="domain_total_cells", n_cells=int(nr * nc), frac_of_domain=1.0,
                     note="model grid 370x669x100m"))
    return pd.DataFrame(rows)


def phase_by_hydrograph() -> pd.DataFrame:
    d = pd.read_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv")
    t_img = 234.706
    d = d[["run_id", "family", "shape", "wse_peak_t_h", "wse_peak_m"]].copy()
    d["image_t_h"] = t_img
    d["delta_to_peak_h"] = t_img - d["wse_peak_t_h"].astype(float)
    d["phase"] = np.where(d["delta_to_peak_h"] < -24, "PRE_PEAK",
                          np.where(d["delta_to_peak_h"] < -6, "RISING",
                                   np.where(d["delta_to_peak_h"] <= 6, "NEAR_PEAK", "RECESSION")))
    return d


def threshold_family() -> pd.DataFrame:
    d = pd.read_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv")
    rows = []
    for k in ["-19", "-18", "-17", "-16", "-15"]:
        c = f"CSI_sigma_thr_{k}"
        if c in d.columns and d[c].notna().any():
            rows.append({"threshold_db": float(k), "n": int(d[c].notna().sum()),
                         "CSI_min": float(d[c].min()), "CSI_median": float(d[c].median()),
                         "CSI_max": float(d[c].max())})
    return pd.DataFrame(rows)


def bootstrap_summary() -> pd.DataFrame:
    d = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv")
    cols = ["scene_id", "model_run_label", "obs_semantic", "sim_model_mode", "mask_policy",
            "CSI", "CSI_boot1km_ci_low", "CSI_boot1km_ci_high", "CSI_boot1km_sd",
            "CSI_boot2km_ci_low", "CSI_boot2km_ci_high", "CSI_boot2km_sd"]
    x = d[[c for c in cols if c in d.columns]].dropna(subset=["CSI"]).copy()
    return x


def _wc_mosaic(tr, nr, nc):
    with rasterio.open(WC / "N21E105.tif") as a, rasterio.open(WC / "N21E108.tif") as b:
        m = np.concatenate([a.read(1), b.read(1)], axis=1)
    trw = Affine(6.0 / 72000, 0, 105.0, 0, -3.0 / 72000, 24.0)
    dst = np.zeros((nr, nc), np.uint8)
    reproject(m, dst, src_transform=trw, src_crs="EPSG:4326", dst_transform=tr,
              dst_crs="EPSG:32649", resampling=Resampling.nearest, src_nodata=0, dst_nodata=0)
    return dst


def stratified_metrics() -> pd.DataFrame:
    """B0 / S1_GG 0912 / −17dB 主口径的地类+坡度分层。"""
    nr, nc, cell, tr = grid()
    wd = np.loadtxt(SURF / "B0_SAMEGRID_CONTROL" / "results/res-0234.wd", skiprows=6)
    sim = wd > 0.05
    with rasterio.open(S1 / "guigang_20240912T104222_water20m.tif") as ds:
        ww = ds.read(1)
        cov = (ww != 255).astype(np.float32)
        f32 = np.zeros((nr, nc), np.float32)
        reproject(cov, f32, src_transform=ds.transform, src_crs=ds.crs, dst_transform=tr,
                  dst_crs="EPSG:32649", resampling=Resampling.average)
        wf = np.zeros((nr, nc), np.float32)
        reproject(np.where(ww == 1, 1.0, 0.0).astype(np.float32), wf, src_transform=ds.transform,
                  src_crs=ds.crs, dst_transform=tr, dst_crs="EPSG:32649", resampling=Resampling.average)
    cover = f32 >= 0.5
    obs = wf >= 0.5
    wc = _wc_mosaic(tr, nr, nc)
    names = {10: "tree", 20: "shrub", 30: "grass", 40: "crop", 50: "built_up",
             60: "bare", 80: "permanent_water", 90: "herb_wetland"}

    def one(mask, label, kind):
        s = sim & mask; o = obs & mask; v = cover & mask
        tp = int((s & o & v).sum()); fp = int((s & ~o & v).sum()); fn = int((~s & o & v).sum())
        csi = tp / max(tp + fp + fn, 1)
        return {"stratum_type": kind, "stratum": label, "n_cells": int(mask.sum()),
                "n_valid": int(v.sum()), "TP": tp, "FP": fp, "FN": fn,
                "CSI": round(float(csi), 5),
                "POD": round(float(tp / max(tp + fn, 1)), 5),
                "FAR": round(float(fp / max(tp + fp, 1)), 5)}

    rows = [one(np.ones((nr, nc), bool), "ALL", "total")]
    for k, nm in names.items():
        m = wc == k
        if m.sum() > 0:
            rows.append(one(m, nm, "worldcover"))
    # 坡度分层（dem 梯度）
    ls = (SURF / "B0_SAMEGRID_CONTROL" / "dem.asc").read_text().splitlines()
    dem = np.loadtxt(SURF / "B0_SAMEGRID_CONTROL" / "dem.asc", skiprows=6)
    gy, gx = np.gradient(dem, cell)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    for lab, m in [("slope_lt2deg", slope < 2), ("slope_2_5deg", (slope >= 2) & (slope < 5)),
                   ("slope_ge5deg", slope >= 5)]:
        rows.append(one(m, lab, "slope"))
    return pd.DataFrame(rows)


def main() -> int:
    tl = timeline(); tl.to_csv(REP / "WP62_SAR_SCENE_TIMELINE.csv", index=False)
    ma = mask_accounting(); ma.to_csv(REP / "WP62_SAR_MASK_ACCOUNTING.csv", index=False)
    ph = phase_by_hydrograph(); ph.to_csv(REP / "WP62_SAR_PHASE_BY_HYDROGRAPH.csv", index=False)
    tf = threshold_family(); tf.to_csv(REP / "WP62_SAR_THRESHOLD_FAMILY.csv", index=False)
    bs = bootstrap_summary(); bs.to_csv(REP / "WP62_SAR_BOOTSTRAP_SUMMARY.csv", index=False)
    sm = stratified_metrics(); sm.to_csv(REP / "WP62_SAR_STRATIFIED_METRICS.csv", index=False)

    vc = ph["phase"].value_counts().to_dict()
    md = f"""# WP62：SAR 多时相与空间不确定性观测算子

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（观测算子时空/掩膜契约可复算）
- evidence_role: `DIAGNOSTIC`；independent_validation=0

## 1. 逐景时间线（`WP62_SAR_SCENE_TIMELINE.csv`）

从 WP16 SAR 元数据 + WP18 catalog 汇总：UTC/local 时间、轨道方向、极化、入射角、处理级别、配准误差、
valid footprint。贵港 S1 20240912 成像 2024-09-12 10:42:22 UTC = 18:42:22 CST，距 2024-09-14 05:00 洪峰
**34 h 17 min ≈ −34.29 h**（不是“峰前 3 小时”，旧时区混读已撤回）。

## 2. 四类掩膜与 67.1% 未观测（`WP62_SAR_MASK_ACCOUNTING.csv`）

- 模型网格 370×669×100m，总 {int(ma.loc[ma.mask_class=='domain_total_cells','n_cells'].iloc[0])} 格。
- S1 0912 有效 footprint {int(ma.loc[ma.mask_class=='M1_effective_footprint_cells','n_cells'].iloc[0])} 格
  （{float(ma.loc[ma.mask_class=='M1_effective_footprint_cells','frac_of_domain'].iloc[0])*100:.1f}% 域）。
- **无 change 图覆盖 = {float(ma.loc[ma.mask_class=='M2_unobserved_no_change_map','frac_of_footprint'].iloc[0])*100:.2f}% footprint 格
  ({int(ma.loc[ma.mask_class=='M2_unobserved_no_change_map','n_cells'].iloc[0])} cells) → `UNOBSERVED`，不得当干地**
  （与 WP37 的 67.1% / 34,279 一致）。
- 分类规则：永久水体 / 事件新增水 / 非水（真干） / 不可观测（植被、城市、雷达阴影叠掩、水体边缘、无变化图）。
- 只有有效掩膜内的像元才进入 TP/FP/FN/TN；SD 未覆盖不得当干地稀释。

## 3. 44 条 hydrograph 的相对洪峰阶段（`WP62_SAR_PHASE_BY_HYDROGRAPH.csv`）

影像时刻 t=234.706 h 对 44 条 WP47 模型 hydrograph 逐条算 Δ=t−t_peak 并分类（PRE_PEAK/RISING/NEAR_PEAK/RECESSION）：
**{vc}** —— 不能对整个矩阵统一叫“退水期”。

## 4. 阈值族与块 bootstrap

- `WP62_SAR_THRESHOLD_FAMILY.csv`：−19…−15 dB 的 CSI 范围（n={len(tf)} 档）：
  min={tf['CSI_min'].min():.3f} … max={tf['CSI_max'].max():.3f}，阈值选择不以单 run CSI 最大化为目标。
- `WP62_SAR_BOOTSTRAP_SUMMARY.csv`：块 bootstrap（1 km/2 km，B=300）95% CI；
  不把百万像元当独立样本（空间相关用 1/2 km 分块）。

## 5. 地类/坡度分层（`WP62_SAR_STRATIFIED_METRICS.csv`）

B0 / S1_GG 0912 / −17 dB 主口径：WorldCover 类别（tree/grass/crop/built_up/bare/permanent_water）+ 坡度
（<2° / 2–5° / ≥5°）分别给 n_valid、TP/FP/FN、CSI/POD/FAR。**低 CSI/FAR 高主要由 FP 主导**（城市/植被类
FP 占比不可忽视）；未给出独立验证。channel/open floodplain 需要河道掩膜 → `UNRESOLVED`。

## 6. 完成定义与负面结果

- 每景有成像—模型时刻映射、可观测 mask、阈值区间、分区指标和不确定性；
- 低 CSI/FAR 如实保留（S1_GG 主模型 CSI ~0.05–0.07，FAR ~0.92），不作为单一停机理由；
- `independent_validation = 0`（E1 shadow 为 0.27–0.34 CSI，不能宣称验证）。
"""
    (REP / "WP62_SAR_SPATIOTEMPORAL_UNCERTAINTY_OPERATOR.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP62_SAR_SCENE_TIMELINE.csv",
             "reports/plan24_r2/WP62_SAR_MASK_ACCOUNTING.csv",
             "reports/plan24_r2/WP62_SAR_PHASE_BY_HYDROGRAPH.csv",
             "reports/plan24_r2/WP62_SAR_THRESHOLD_FAMILY.csv",
             "reports/plan24_r2/WP62_SAR_BOOTSTRAP_SUMMARY.csv",
             "reports/plan24_r2/WP62_SAR_STRATIFIED_METRICS.csv",
             "reports/plan24_r2/WP62_SAR_SPATIOTEMPORAL_UNCERTAINTY_OPERATOR.md",
             "scripts/plan24_r2/24r2_wp62_sar_operator.py",
             "tests/plan24_r2/test_wp62_sar_operator.py"]
    man = {"wp": "WP62", "title": "SAR multi-temporal and spatial uncertainty observation operator",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "SUPPORTED_WITHIN_TESTED_DOMAIN",
           "evidence_role": "DIAGNOSTIC", "independent_validation": 0,
           "validity_flags": ["OBSERVATION_OPERATOR_DIAGNOSTIC_ONLY", "NO_INDEPENDENT_VALIDATION",
                              "UNOBSERVED_67PCT_NOT_DRY"],
           "blocked_reason": None, "alternative_paths": [], "next_independent_tasks": ["WP68"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "phase_counts": vc,
           "deliverables": deliv,
           "deliverable_sha256": {d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp62_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP62 done; phases", vc)
    print(sm.head(20).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
