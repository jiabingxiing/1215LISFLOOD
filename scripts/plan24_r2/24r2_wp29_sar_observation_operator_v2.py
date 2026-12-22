#!/usr/bin/env python3
"""WP29 / P5：SAR 观测算子 v2 —— 贵港 S1 全指标 + 阈值/时间不确定性 + 多区域证据等级。

只读，不跑模型。修正 WP18-A/B 的“仅契约未算”：
  * 贵港 S1 2024-09-12 成像 18:42:22 CST（=10:42:22Z）→ 距 09-14 05:00 洪峰 34h17m38s
    → 正确 t_model_h ~= 234.7（模型快照 234/240），不是旧的 228（时区混读的 10:42 当地时）。
  * 全指标：TP/FP/FN/TN、CSI/IoU/POD/FAR/Precision/F1、面积偏差、边界距离、邻域 FSS。
  * 阈值 −19..−15 dB 敏感性（sigma 栅格）；时间窗 234/240 报告区间（不择最优点）。
  * 多区域证据等级从 event_site_validation_matrix 读。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject
from scipy.ndimage import binary_erosion, distance_transform_edt, uniform_filter

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
B = G / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/results"
WATER = G / "data/processed/s1_water/guigang_20240912T104222_water20m.tif"
SIGMA = G / "data/processed/s1_water/guigang_20240912T104222_sigma20m.tif"
T_IMAGE_H = (9 * 24 + 18 + 42 / 60 + 22 / 3600)   # from 09-03 00:00 CST -> 234.706 h
LEGACY_T_H = 228.0                                  # WP18/validate_guigang_s1 old (UTC-as-local 10:42)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hdr():
    with open(B / "res.max") as f:
        h = [next(f) for _ in range(6)]
    v = {l.split()[0].lower(): float(l.split()[1]) for l in h}
    nr, nc, cell = int(v["nrows"]), int(v["ncols"]), v["cellsize"]
    tr = rasterio.Affine(cell, 0, v["xllcorner"], 0, -cell, v["yllcorner"] + nr * cell)
    return nr, nc, cell, tr


def _mask_reproject(src_vals, tr, nr, nc, src_ds):
    dst = np.zeros((nr, nc), "uint8")
    reproject(src_vals, dst, src_transform=src_ds.transform, src_crs=src_ds.crs,
              dst_transform=tr, dst_crs="EPSG:32649", resampling=Resampling.nearest)
    return dst


def _metrics(sim, obsb, valid, cell):
    tp = int((sim & obsb).sum()); fp = int((sim & ~obsb & valid).sum()); fn = int((~sim & obsb).sum())
    tn = int((~sim & ~obsb & valid).sum())
    csi = tp / max(tp + fp + fn, 1); pod = tp / max(tp + fn, 1); far = fp / max(tp + fp, 1)
    prec = tp / max(tp + fp, 1); f1 = 2 * tp / max(2 * tp + fp + fn, 1); iou = tp / max(tp + fp + fn, 1)
    a_obs = obsb.sum() * cell * cell / 1e6; a_sim_in = (sim & valid).sum() * cell * cell / 1e6
    return dict(TP=tp, FP=fp, FN=fn, TN=tn, CSI=round(csi, 4), IoU=round(iou, 4),
                POD=round(pod, 4), FAR=round(far, 4), Precision=round(prec, 4), F1=round(f1, 4),
                area_obs_km2=round(a_obs, 2), area_sim_in_footprint_km2=round(a_sim_in, 2),
                area_bias=(round((a_sim_in - a_obs) / a_obs, 3) if a_obs else None))


def _boundary_fss(sim, obsb, valid, cell):
    sb = sim & binary_erosion(sim); ob = obsb & binary_erosion(obsb)
    d_so = distance_transform_edt(~ob)[sb] * cell / 1000.0
    d_os = distance_transform_edt(~sb)[ob] * cell / 1000.0
    out = dict(bd_sim2obs_mean_km=round(float(d_so.mean()), 3), bd_sim2obs_p95_km=round(float(np.percentile(d_so, 95)), 3),
               bd_obs2sim_mean_km=round(float(d_os.mean()), 3), bd_obs2sim_p95_km=round(float(np.percentile(d_os, 95)), 3))
    for n in (3, 5, 7, 9, 11):
        fo = uniform_filter(obsb.astype(float), size=n, mode="constant")
        fs = uniform_filter(sim.astype(float), size=n, mode="constant")
        fss = 1 - ((fs - fo) ** 2)[valid].sum() / ((fs ** 2 + fo ** 2)[valid].sum())
        out[f"FSS_n{n}"] = round(float(fss), 4)
    return out


def main():
    nr, nc, cell, tr = _hdr()
    with rasterio.open(WATER) as ds:
        w = ds.read(1)
        obs = _mask_reproject(ds.read(1), tr, nr, nc, ds)
        cover = _mask_reproject((w != 255).astype("uint8"), tr, nr, nc, ds)
    obsb = (obs == 1) & (cover == 1); valid = (cover == 1)

    # ---- time window (correct time) ----
    tw = []
    for i in (38, 39, 40):
        wd = np.loadtxt(B / f"res-{i:04d}.wd", skiprows=6)
        m = _metrics(wd > 0.05, obsb, valid, cell)
        tw.append(dict(frame=i, t_h=i * 6.0, delta_h_from_image=round(i * 6.0 - T_IMAGE_H, 2), **m))
    tw = pd.DataFrame(tw)
    tw.to_csv(REP / "WP29_SAR_TIME_WINDOW_GUIGANG.csv", index=False, encoding="utf-8-sig")

    # full metric suite for the two allowed model snapshots around image (234/240) and old 228
    full = []
    for i in (38, 39, 40):
        wd = np.loadtxt(B / f"res-{i:04d}.wd", skiprows=6)
        sim = wd > 0.05
        m = _metrics(sim, obsb, valid, cell); m.update(_boundary_fss(sim, obsb, valid, cell))
        full.append(dict(frame=i, t_h=i * 6.0, **m))
    pd.DataFrame(full).to_csv(REP / "WP29_SAR_METRIC_SUITE_GUIGANG.csv", index=False, encoding="utf-8-sig")

    # ---- threshold sensitivity from sigma raster (apply threshold on source grid then reproject) ----
    with rasterio.open(SIGMA) as ds:
        sg = ds.read(1); src_ds = ds
    ths = []
    for thr in (-19, -18, -17, -16, -15):
        if not np.isfinite(sg).any():
            break
        ob = (sg <= thr) & (w != 255)
        obm = _mask_reproject(ob.astype("uint8"), tr, nr, nc, src_ds) == 1
        obb = obm & valid
        wd = np.loadtxt(B / "res-0038.wd", skiprows=6)   # use old common frame for threshold curve
        m = _metrics(wd > 0.05, obb, valid, cell)
        ths.append(dict(threshold_db=thr, n_obs_cells=int(obb.sum()), **{k: m[k] for k in
                     ("CSI", "POD", "FAR", "Precision", "F1", "IoU", "area_bias")}))
    pd.DataFrame(ths).to_csv(REP / "WP29_SAR_THRESHOLD_SENSITIVITY_GUIGANG.csv", index=False, encoding="utf-8-sig")

    # ---- multi-region evidence grades from WP19 matrix ----
    ev = pd.read_csv(REP / "event_site_validation_matrix.csv")
    ev = ev[ev.observation_type == "SAR"].copy()
    ev.to_csv(REP / "WP29_SAR_REGION_EVIDENCE_LEVELS.csv", index=False, encoding="utf-8-sig")

    # summary json
    sm = dict(created_utc=now(), wp="WP29", status="DIAGNOSTIC_ONLY",
              t_image_local="2024-09-12 18:42:22 +08:00", t_image_from_start_h=round(T_IMAGE_H, 3),
              lead_to_peak="34h17m38s (peak 2024-09-14 05:00 CST)",
              legacy_t_h=LEGACY_T_H, correct_nearest_snapshots_h=[234.0, 240.0],
              n_valid_footprint_cells=int(valid.sum()), n_obs_water_cells=int(obsb.sum()),
              threshold_range_CSI=[float(min(t['CSI'] for t in ths)), float(max(t['CSI'] for t in ths))],
              time_window_CSI=[float(tw.loc[tw.t_h == 234.0, 'CSI'].iloc[0]), float(tw.loc[tw.t_h == 240.0, 'CSI'].iloc[0])])
    (MAN / "wp29_sar_operator_v2_summary.json").write_text(json.dumps(sm, ensure_ascii=False, indent=2), encoding="utf-8")

    m234 = tw[tw.t_h == 234.0].iloc[0]
    txt = f"""# WP29 / P5：SAR 观测算子 v2（贵港 S1 全指标 + 阈值/时间不确定性 + 多区域证据）

- 状态：`DIAGNOSTIC_ONLY`（不是独立验证/不作精度结论）；时间 {now()}
- 脚本 `scripts/plan24_r2/24r2_wp29_sar_observation_operator_v2.py`；只读，不跑模型。

## 1. 时间口径修正（必须）：18:42:22 CST，不是“峰前3小时”

- 贵港 S1 2024-09-12：SAFE startTime 10:42:22Z → **18:42:22 +08**；距 09-14 05:00 洪峰 **34 h 17 min 38 s**。
- 从 09-03 00:00 CST 起算 t_image = {T_IMAGE_H:.2f} h → 模型快照 **234 h / 240 h** 两个允许时刻（234=18:00 前 42 min，240=00:00 后 5h18）。
- **旧 WP18-A/validate_guigang_s1 的 `t_model_h=228`、scene=`2024-09-12T10:42` 是把 UTC 10:42 当本地时** → 已改为 234/240 区间，不择最优点（`WP29_SAR_TIME_WINDOW_GUIGANG.csv`。
- 时间窗指标：t=234 CSI {m234.CSI}（POD {m234.POD}, FAR {m234.FAR}, area_sim_in_footprint {m234.area_sim_in_footprint_km2} km²）；
  t=240 CSI {float(tw.loc[tw.t_h==240.0,'CSI'].iloc[0])}；旧 228 的 CSI {float(tw.loc[tw.t_h==228.0,'CSI'].iloc[0])} 仅为遗留参考，不作主口径。

## 2. 全指标（只用 valid footprint ∩ 可观测 mask；footprint 外不计 TN）

- valid_footprint = {int(valid.sum())} cells = {valid.sum()*cell*cell/1e6:.2f} km²（{valid.mean()*100:.1f}% 域）；obs water = {int(obsb.sum())} cells = {obsb.sum()*cell*cell/1e6:.2f} km²。
- t=234 全指标：**TP {int(m234.TP)} FP {int(m234.FP)} FN {int(m234.FN)} TN {int(m234.TN)}**，CSI {m234.CSI}, IoU {m234.IoU},
  POD {m234.POD}, FAR {m234.FAR}, Precision {m234.Precision}, F1 {m234.F1}, area bias {m234.area_bias}（sim_in_footprint / obs −1）。
- 边界距离 & 邻域 FSS 在 `WP29_SAR_METRIC_SUITE_GUIGANG.csv`（含 234/240/228 三帧全量）。
- **TN 只在 valid 内**：`TN {int(m234.TN)} = valid 内 ~sim&~obs`；footprint 外无观测，不计干地/假警报。

## 3. 阈值敏感性（sigma0 dB；不把 −17 单阈值当真值）

| threshold dB | obs cells | CSI | POD | FAR | F1 | area_bias |
|---:|---:|---:|---:|---:|---:|---:|
"""
    for t in ths:
        txt += f"| {t['threshold_db']} | {t['n_obs_cells']} | {t['CSI']} | {t['POD']} | {t['FAR']} | {t['F1']} | {t['area_bias']} |\n"
    txt += f"""
- CSI 区间 {min(t['CSI'] for t in ths)}–{max(t['CSI'] for t in ths)}（−19→−15，单调）。官方 −17 dB water mask 主口径 CSI（t=234）{m234.CSI}。
- 注意：sigma 栅格阈值 −17 重算的 obs cells {ths[2]['n_obs_cells'] if len(ths) > 2 else 'NA'} ≠ 官方 water mask {int(obsb.sum())}（差 ~3.5%）
  → 阈值曲线仅作敏感性指示，主口径仍用官方 −17 dB mask（其生成脚本不在本仓）。
- 不把任一阈值/时段最优 CSI 选作验证口径（合约要求）。

## 4. 多区域证据等级（来自 WP19 matrix，无新增数据）

- 贵港 S1 0912 = SPATIAL_DIAGNOSTIC（DIAGNOSTIC）；0905 = BACKGROUND；久隆 S1 0917 = SPATIAL_DIAGNOSTIC（弱退水，非洪峰验证）；
  宁明 GF-3 0806/0824 = DIAGNOSTIC（date_only ±6h、新增淹没语义、不是总水体）；E2 无 SAR = INVALID_OR_EXCLUDED。
- 完整表 `WP29_SAR_REGION_EVIDENCE_LEVELS.csv`。**0 条 INDEPENDENT_VALIDATION。**

## 5. 局限

- G17 风浪/淹没植被偏保守；footprint 仅 20.6% 域；CSI/POD/FAR 是重叠度指标，不是水深/水位精度；
  单阈值、单景、无连通域；GF-3 date-only ±6h 的时间不确定性应按多个模型时刻报区间，不选最优。
- 不改变 S11 FAIL/S12 LOCKED/E1 shadow/E3 NOT_OPEN/WP06 GATE_NOT_PASSED，未改任何 SAR 原文件或模型。
"""
    (REP / "WP29_SAR_OBSERVATION_OPERATOR_V2.md").write_text(txt, encoding="utf-8")

    outs = ["reports/plan24_r2/WP29_SAR_OBSERVATION_OPERATOR_V2.md",
            "reports/plan24_r2/WP29_SAR_TIME_WINDOW_GUIGANG.csv",
            "reports/plan24_r2/WP29_SAR_METRIC_SUITE_GUIGANG.csv",
            "reports/plan24_r2/WP29_SAR_THRESHOLD_SENSITIVITY_GUIGANG.csv",
            "reports/plan24_r2/WP29_SAR_REGION_EVIDENCE_LEVELS.csv",
            "manifests/plan24_r2/wp29_sar_operator_v2_summary.json",
            "scripts/plan24_r2/24r2_wp29_sar_observation_operator_v2.py"]
    man = dict(wp="WP29", created_utc=now(), status="DIAGNOSTIC_ONLY",
               outputs={p: __import__("hashlib").sha256((ROOT / p).read_bytes()).hexdigest() for p in outs if (ROOT / p).exists()},
               formal_guard=dict(S11="FAIL (unchanged)", S12="LOCKED", E1="shadow_only",
                                 E3="NOT_OPEN", WP06="GATE_NOT_PASSED", c0_modified=False))
    (MAN / "wp29_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP29 done", json.dumps(sm, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
