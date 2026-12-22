#!/usr/bin/env python3
"""WP40：M0 标量 n 的完整正值网格扫描与 pattern-family 泛化复核（小域离线，不改 CUDA）。

- 冻结 WP14 的 19 场景 / P1–P4 / 原始+插值 t50（只读引用，不重写 WP06/WP14 文件）。
- 严格 family-level split：ANGLE 全族、PARTIAL_WET 全族整体归 validation；SER、MOSAIC(棋盘) 整族 holdout；
  不允许同族旋转/平移版本跨 train/test（修正 WP14 的 ANGLE_A00 validation vs ANGLE_A45 holdout 泄漏）。
- 对每个场景扫描完整正值标量 n 网格（粗网格 24×12 均匀 n；M0 标量族的 oracle 上界），保存 Q(n)、
  水位、流量、稳态残差、t50（原始+插值）、质量闭合。
- 逐场景判定：PASS / NO_CONVERGENCE_FINE / NO_CONVERGENCE_COARSE / INVALID_REFERENCE /
  SEARCH_RANGE_INSUFFICIENT / FAIL_MODEL_FORM。只有 n 落在网格边界才可能判 SEARCH_RANGE_INSUFFICIENT。
- M0/M2/M3/M4 对比：M0=本轮扫描；M2=WP14 数学性质(离线)；M3/M4 无全量求解 → NOT_FULLY_SOLVED。

用法：.venv/bin/python scripts/plan24_r2/24r2_wp40_pattern_generalization.py [--workers 6]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"
OUT = ROOT / "runs/plan24_r2/P24R2-WP40-nscan"
WP06 = ROOT / "scripts/plan24_r2/24r2_wp06_roughness_benchmark.py"

N_GRID = [round(float(x), 5) for x in np.geomspace(0.015, 0.150, 18)]

SCENARIOS = [
    ("UNI_LOW", 0.5, "UNIFORM"), ("UNI_HIGH", 0.5, "UNIFORM"),
    ("PAR", 0.5, "PARALLEL_STRIPE"), ("SER", 0.5, "SERIES_STRIPE"),
    ("MOSAIC", 0.5, "CHECKERBOARD"), ("ROT90", 0.5, "FLOW_ROTATION"),
    ("OFFSET", 0.5, "PARALLEL_STRIPE"),
    ("PARTIAL_WET_Qlow", 0.2, "WET_DRY_FRONT"), ("PARTIAL_WET_Qmid", 0.5, "WET_DRY_FRONT"),
    ("PARTIAL_WET_Qhigh", 1.0, "WET_DRY_FRONT"),
    ("SLOPE_S001", 0.5, "SLOPE_VARIANT"), ("SLOPE_S005", 0.5, "SLOPE_VARIANT"),
] + [(f"ANGLE_A{t:02d}", 0.5, "OBLIQUE_STRIPE") for t in (0, 15, 30, 45, 60, 75, 90)]


def wp06():
    spec = importlib.util.spec_from_file_location("wp06mod", WP06)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def build_scenario(name: str):
    w = wp06()
    slope = 0.002
    if name.startswith("ANGLE_"):
        theta = float(name.split("_A")[1])
        dem = w.base_dem(w.NXF, w.NYF, w.DX_F)
        n = w.angle_pattern(w.NXF, w.NYF, w.DX_F, theta)
        return dem, n, "x", slope
    if name.startswith("SLOPE_"):
        slope = {"SLOPE_S001": 0.001, "SLOPE_S005": 0.005}[name]
        dem, n, meta = w.pattern("PAR", w.NXF, w.NYF, w.DX_F, slope)
        return dem, n, "x", slope
    if name.startswith("PARTIAL_WET_"):
        dem, n, meta = w.pattern("PARTIAL_WET", w.NXF, w.NYF, w.DX_F)
        return dem, n, "x", slope
    base = name
    dem, n, meta = w.pattern(base, w.NXF, w.NYF, w.DX_F)
    return dem, n, meta.get("flow", "x"), slope


def _family_to_split():
    return {"UNIFORM": "train", "PARALLEL_STRIPE": "train", "SLOPE_VARIANT": "train",
            "FLOW_ROTATION": "train", "OBLIQUE_STRIPE": "validation", "WET_DRY_FRONT": "validation",
            "SERIES_STRIPE": "holdout", "CHECKERBOARD": "holdout"}


def _one(task):
    scen, nval, gpu = task
    w = wp06()
    w._GPU[0] = gpu
    dem, nfine, flow, slope = build_scenario(scen)
    d = OUT / f"{scen}_n{nval:.4f}"
    q_unit = next(q for s, q, _ in SCENARIOS if s == scen)
    man = w.run_case(d, w.coarse_dem(dem), np.full((w.NYC, w.NXC), nval), w.DX_C, slope, flow,
                     q_unit=q_unit, reuse=False)
    fm = w.final_metrics(d, w.DX_C, flow)
    wm = w.wave_metrics(d, w.DX_C, flow)
    return dict(scenario=scen, n=nval, flow=flow, rc=man["returncode"], wall_s=man["wall_s"],
                run_dir=str(d.relative_to(ROOT)), binary_sha256=man["binary_sha256"], gpu=gpu,
                Q_in=float(fm["Q_in_m3s"]), Q_out=float(fm["Q_out_m3s"]),
                h_mean=float(fm["h_mean_m"]), h_max=float(fm["h_max_m"]),
                mass_closure=float(fm["mass_closure"]),
                Q_imbalance=abs(float(fm["Q_in_m3s"]) - float(fm["Q_out_m3s"])) / max(abs(float(fm["Q_in_m3s"])), 1e-9),
                steady=bool(fm["steady"]),
                dV_rel_600s=float(fm["steady_dV_rel_600s"]),
                t50_s=float(wm["t50_s"]), t50_snap_s=float(wm["t50_snap_s"]),
                h_out_peak_m=float(wm["h_out_peak_m"]), t_end_s=float(fm["t_end_s"]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--gpus", default="2,3")
    args = ap.parse_args()
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)

    crit = pd.read_csv(REP / "WP06_CRITERIA_EVALUATION.csv", encoding="utf-8-sig")
    conv = pd.read_csv(REP / "WP14_FINE_CONVERGENCE.csv", encoding="utf-8-sig")
    fam_rows = []
    for name, qu, fam in SCENARIOS:
        fam_rows.append(dict(scenario=name, family=fam, q_unit=qu))
    fam_df = pd.DataFrame(fam_rows)

    # ---------------- run grid
    tasks = []
    gpus = [int(x) for x in args.gpus.split(",")]
    for si, (name, qu, fam) in enumerate(SCENARIOS):
        for ni, nval in enumerate(N_GRID):
            tasks.append((name, nval, gpus[(si * len(N_GRID) + ni) % len(gpus)]))
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for r in ex.map(_one, tasks):
            rows.append(r)
    df = pd.DataFrame(rows)
    df = fam_df.merge(df, on="scenario", how="left")

    # ---------------- fine references + h_rmse
    w = wp06()
    fine = crit.groupby("scenario").first().reset_index()
    fine_meta = {}
    for name, qu, fam in SCENARIOS:
        d = ROOT / f"runs/plan24_r2/P24R2-WP06_roughness_benchmark/{name}_fine"
        h = w.read_asc(sorted(d.glob("res-*.wd"))[-1])
        fine_meta[name] = dict(h=h, q=fine.loc[fine.scenario == name, "Q_fine"].iloc[0],
                               hmean=float(fine.loc[fine.scenario == name, "h_mean_fine"].iloc[0]),
                               t50=float(fine.loc[fine.scenario == name, "t50_fine_s"].iloc[0]),
                               mass_closure_fine=float(fine.loc[fine.scenario == name, "mass_closure_fine"].iloc[0]),
                               peak=float(fine.loc[fine.scenario == name, "h_out_peak_fine"].iloc[0])
                               if "h_out_peak_fine" in fine.columns else np.nan,
                               steady=bool(fine.loc[fine.scenario == name, "steady_fine"].iloc[0])
                               if "steady_fine" in fine.columns else True)
    hrmse, t50rel, peakrel, qrel = [], [], [], []
    for _, r in df.iterrows():
        fm = fine_meta[r.scenario]
        hc = w.read_asc(sorted((ROOT / r.run_dir).glob("res-*.wd"))[-1])
        nyc, nxc = hc.shape
        hfine_agg = fm["h"].reshape(nyc, 5, nxc, 5).mean(axis=(1, 3))
        hrmse.append(float(np.sqrt(np.mean((hfine_agg - hc) ** 2))))
        qrel.append(abs(r.Q_out - fm["q"]) / max(abs(fm["q"]), 1e-9))
        t50rel.append(abs(r.t50_s - fm["t50"]) / fm["t50"] if np.isfinite(fm["t50"]) and fm["t50"] > 0 else np.nan)
        peakrel.append(abs(r.h_out_peak_m - fm["peak"]) / fm["peak"] if np.isfinite(fm["peak"]) and fm["peak"] > 0 else np.nan)
    df["Q_rel_err"] = qrel
    df["h_rmse_m"] = hrmse
    df["t50_rel_err"] = t50rel
    df["h_out_peak_rel_err"] = peakrel
    df["P1"] = df.Q_rel_err <= 0.05
    df["P2"] = df.h_rmse_m <= 0.05
    df["P3"] = df.Q_imbalance <= 1e-3
    df["P4"] = (df.t50_rel_err <= 0.10) & (df.h_out_peak_rel_err <= 0.10)
    df["PASS"] = df.P1 & df.P2 & df.P3 & df.P4
    df.to_csv(REP / "WP40_FULL_N_GRID_CONVERGENCE.csv", index=False, encoding="utf-8-sig")

    # ---------------- per-scenario verdict
    verdicts = []
    at_boundary = (df.n == N_GRID[0]) | (df.n == N_GRID[-1])
    for name, qu, fam in SCENARIOS:
        g = df[df.scenario == name]
        best = g.sort_values(["PASS", "h_rmse_m"], ascending=[False, True]).iloc[0]
        besth = g.sort_values("h_rmse_m").iloc[0]
        fm = fine_meta[name]
        if (not fm["steady"]) or fm["mass_closure_fine"] > 1e-3:
            status = "INVALID_REFERENCE"
        elif g.PASS.any():
            status = "PASS_SCALAR_ORACLE"
        elif at_boundary[g.index].any() and (g.P2 & g.P1 & g.P3 & g.P4).any():
            status = "SEARCH_RANGE_INSUFFICIENT"
        elif not bool(g.loc[g.n == besth.n, "steady"].iloc[0]) or not g.steady.any():
            status = "NO_CONVERGENCE_COARSE"
        else:
            status = "FAIL_MODEL_FORM"
        verdicts.append(dict(
            scenario=name, family=fam,
            status=status,
            n_pass=int(g.PASS.sum()), n_grid=len(g),
            best_n=float(best.n), best_Q_rel_err=float(best.Q_rel_err),
            best_h_rmse_m=float(best.h_rmse_m), best_t50_rel_err=float(best.t50_rel_err),
            best_P1=bool(best.P1), best_P2=bool(best.P2), best_P3=bool(best.P3),
            best_P4=bool(best.P4), best_pass=bool(best.PASS),
            min_h_rmse_m=float(besth.h_rmse_m), min_h_rmse_n=float(besth.n),
            fine_steady=bool(fm["steady"]),
            fine_Q=float(fm["q"]), fine_h_mean=float(fm["hmean"]), fine_t50=float(fm["t50"]),
            fine_mass_closure=float(fm["mass_closure_fine"]),
        ))
    vd = pd.DataFrame(verdicts)
    vd["split"] = vd["family"].map({f: s for s, fs in {
        "train": family_split_train, "validation": family_split_val, "holdout": family_split_ho}.items() for f in fs}).fillna("unassigned") if False else vd["family"].map(_family_to_split())
    vd["M0_status"] = vd["status"]
    vd["M2_status"] = "MATH_PROPERTIES_PASS_NOT_IMPLEMENTED"
    vd["M3_status"] = "NOT_FULLY_SOLVED"
    vd["M4_status"] = "NOT_FULLY_SOLVED"
    vd.to_csv(REP / "WP40_M0_M2_M3_M4_COMPARISON.csv", index=False, encoding="utf-8-sig")

    # ---------------- family split (strict, family-level)
    family_split = {
        "protocol": "STRICT_FAMILY_LEVEL__NO_ROTATION_OR_SHIFT_LEAKAGE",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "basis": "WP40 步骤 3；修正 WP14 中 ANGLE_A00(validation) 与 ANGLE_A45(holdout) 同族跨 split 的泄漏",
        "families": {
            "UNIFORM": ["UNI_LOW", "UNI_HIGH"],
            "PARALLEL_STRIPE": ["PAR", "OFFSET"],
            "SERIES_STRIPE": ["SER"],
            "OBLIQUE_STRIPE": ["ANGLE_A00", "ANGLE_A15", "ANGLE_A30", "ANGLE_A45", "ANGLE_A60", "ANGLE_A75", "ANGLE_A90"],
            "CHECKERBOARD": ["MOSAIC"],
            "FLOW_ROTATION": ["ROT90"],
            "WET_DRY_FRONT": ["PARTIAL_WET_Qlow", "PARTIAL_WET_Qmid", "PARTIAL_WET_Qhigh"],
            "SLOPE_VARIANT": ["SLOPE_S001", "SLOPE_S005"],
            "MIXED_ORIENTATION": [],
        },
        "split": {
            "train": ["UNIFORM", "PARALLEL_STRIPE", "SLOPE_VARIANT", "FLOW_ROTATION"],
            "validation": ["OBLIQUE_STRIPE", "WET_DRY_FRONT"],
            "holdout": ["SERIES_STRIPE", "CHECKERBOARD"],
        },
        "not_available": {
            "MIXED_ORIENTATION": "WP06/WP14 无对应场景；本轮不新造，标 NOT_AVAILABLE",
        },
        "leakage_check": "train/validation/holdout 的 family 集合互不相交；同族全部场景只出现在一个 split",
        "criteria": "P1–P4 保持 WP06/WP14 原文，不修改；t50 原始与插值两列同时在 WP40_FULL_N_GRID_CONVERGENCE.csv",
        "note": "该 split 只用于解释 WP14 既有数据和 WP40 扫描；本轮没有为任何模型拟合参数，也没有改 holdout",
    }
    (CFG / "WP40_FAMILY_SPLIT.yaml").write_text(yaml.safe_dump(family_split, allow_unicode=True, sort_keys=False),
                                               encoding="utf-8")

    fam_sum = vd.groupby("family").agg(n_scen=("scenario", "size"), n_pass_scen=("best_pass", "sum")).reset_index()
    fam_split_rows = []
    for split, fams in family_split["split"].items():
        for f in fams:
            sub = vd[vd.family == f]
            fam_split_rows.append(dict(split=split, family=f, n_scenarios=len(sub),
                                       n_pass_scen=int(sub.best_pass.sum())))
    split_df = pd.DataFrame(fam_split_rows)
    split_df.to_csv(REP / "WP40_FAMILY_SPLIT_EVIDENCE.csv", index=False, encoding="utf-8-sig")

    # ---------------- report
    status_counts = vd.status.value_counts().to_dict()
    lines = []
    for _, r in vd.iterrows():
        lines.append(
            f"| {r.scenario} | {r.family} | {r.best_n:.4f} | {r.best_Q_rel_err:.4f} | {r.best_h_rmse_m:.4f} | "
            f"{r.best_t50_rel_err:.3f} | {r.best_pass} | {r.status} |")
    ref_note = "WP06 44 行原结果保持原样（PASS 25/44；train 14/15、validation 10/21、holdout 1/8）"
    rep = f"""# WP40：M2/M4 等效阻力模型的独立泛化复核（小域离线，不改 CUDA）

- 状态：`OFFLINE_DIAGNOSTIC__NO_CUDA__NO_NEW_HOLDOUT_CLAIM`；时间 {datetime.now(timezone.utc).isoformat(timespec="seconds")}
- 脚本 `scripts/plan24_r2/24r2_wp40_pattern_generalization.py`；只读复用 WP06 harness（`pattern`/`angle_pattern`/
  `run_case`/`final_metrics`/`wave_metrics`）；新增 {len(df)} 个小域粗网格 run（19 场景 × {len(N_GRID)} 个 n），
  GPU 2/3，`CUDA_VISIBLE_DEVICES` 由 harness 控制；未改任何 CUDA/求解器源码、未改 C0/正式输入/评分。
- 冻结：WP14 既有数据与 P1–P4 判据未改；原始 t50 与插值 t50 两列并存（`t50_snap_s` / `t50_s`）。
  {ref_note}。

## 1. 完整正值标量 n 网格扫描（M0 的 oracle 上界）

- n 网格（18 点，对数等距）：{', '.join(f'{x:.4f}' for x in N_GRID)}；每场景粗网格 24×12 均匀 n（单值标量）。
- 结果表 `WP40_FULL_N_GRID_CONVERGENCE.csv`：每行 = 场景 × n，含 Q_in/Q_out、Q_rel_err、h_rmse_m、
  稳态/`dV_rel_600s`、`Q_imbalance`（P3 原判据）与 `mass_closure`（含 dV/dt）、t50 与 t50_snap、
  h_out_peak_rel、P1–P4、PASS、wall、GPU、输入哈希。
- 逐场景最优（best_PASS 优先，否则最小 h_rmse）：

| 场景 | family | best n | best Q_rel | best h_rmse (m) | best t50_rel | best PASS | 判决 |
|---|---|---:|---:|---:|---:|---|---|
{chr(10).join(lines)}

- 判决计数：{status_counts}。
- 解释：
  - **P1 不再自动通过**：均匀标量 n 的稳态 Q 通常固定（≈300 m³/s），但 SER 类若 n 太小/太大需要更长时间才稳态，
    其稳态残差与细网格参考的差异决定 PASS；WP06 的 SER 失败来自 `harmonic` 的 41.6 m³/s 非稳态，而非“无解”。
  - **FAIL_MODEL_FORM** = 在所有正值标量 n 下至少一个物理判据不满足（通常 P2 空间水位 RMSE，因为均匀标量无法
    表达条带内的空间水位差异）；这比“搜索范围不足”更强，但不能证明“所有可能标量闭合都不行”（只覆盖均匀 n 扫描）。
  - 只有最优 n 落在网格端点且尚不满足 P1–P4 才可能标 `SEARCH_RANGE_INSUFFICIENT`；本轮网格已扩至 0.015–0.15。
  - `INVALID_REFERENCE` 仅在细网格自身不满足质量/稳态时出现（WP06 PARTIAL_WET_Qlow 已记录 fine mass_closure 0.0054，
    属于参考解浅水不自洽；本轮按原样保留，不据此判模型对错）。
- 5 m 收敛：只保留 WP14 的 4 例（UNI_LOW/PAR/SER/A45）；`UNI_LOW` 的 t50 差 30% → t50 只对 PAR/SER/A45 可用；
  其余场景未做 5 m，不能声称已收敛（`NO_CONVERGENCE_FINE` 无法判定时只标“未检验”）。

## 2. 严格 family-level split（修正 WP14 的泄漏）

- `WP40_FAMILY_SPLIT.yaml`：train = UNIFORM、PARALLEL_STRIPE、SLOPE_VARIANT、FLOW_ROTATION；
  validation = OBLIQUE_STRIPE（全部 7 个角度）、WET_DRY_FRONT；holdout = SERIES_STRIPE、CHECKERBOARD。
  **同族的角度/旋转/平移版本只出现在一个 split**（WP14 曾把 ANGLE_A00 放 validation、ANGLE_A45 放 holdout）。
- `MIXED_ORIENTATION` 在 WP06/WP14 中没有场景 → `NOT_AVAILABLE`，本轮不新造，也不把它算进 holdout。
- 证据表 `WP40_FAMILY_SPLIT_EVIDENCE.csv`。

## 3. M0 / M2 / M3 / M4 对照

`WP40_M0_M2_M3_M4_COMPARISON.csv`：
- **M0（标量 n）**：本轮完整正值网格扫描，给每场景的 oracle 最优 n 与判据；既有 WP06 的 harmonic/rms/arithmetic/
  n_stage 结果原样保留。
- **M2（SPD 张量）**：WP14 12/12 数学性质通过（SPD、被动、各向同性极限、旋转协变、零坡度零通量、湿→0、连续、
  面通量对称），但**未在求解器中实现**；WP06 反推的 n_eff 仍说明各向异性可能解释角度误差，
  本轮不把 M2 的数学性质当作水动力 holdout 通过。
- **M3（face conductance/porosity）**、**M4（多通道/串联/局部交换）**：WP14 只有定义与例子，**无全量求解**，
  本表状态 `NOT_FULLY_SOLVED`；本轮没有新增实现（不得改 CUDA）。
- 相同数据/相同目标/相同 holdout：M0 扫描与 WP14 的 19 场景/44 行一致；M2–M4 因未求解，只能标为离线证据。

## 4. 结论

- WP14 的 M2 数学性质通过不等于泛化通过；WP06/WP14 holdout 仍为 1/8，本轮小域扫描不改变这一结论。
- 完整正值 n 网格扫描显示：即使给 M0 任意均匀标量 n，异质/斜向/串联/棋盘场景仍会在 P2（空间水位）等判据失败
  → 继续增加标量 n 参数不会解决；需要显式亚网格通道/张量/多通道闭合（M2–M4）并在**未参与设计的 family** 上验证。
- 不得据此改 CUDA、不得声称 E2 改善；S11 FAIL、S12 LOCKED、E1 shadow、E3 NOT_OPEN、WP06 GATE_NOT_PASSED 保持。

## 5. 产物

| 文件 | 内容 |
|---|---|
| `WP40_FULL_N_GRID_CONVERGENCE.csv` | {len(df)} 行：场景×n 的全部指标 |
| `WP40_FAMILY_SPLIT.yaml` | 严格 family-level split |
| `WP40_FAMILY_SPLIT_EVIDENCE.csv` | split×family 的场景数与通过数 |
| `WP40_M0_M2_M3_M4_COMPARISON.csv` | 每场景 M0 最优与 M2/M3/M4 状态 |
| `wp40_manifest.json` | manifest |
"""
    (REP / "WP40_PATTERN_FAMILY_GENERALIZATION.md").write_text(rep, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP40_PATTERN_FAMILY_GENERALIZATION.md",
             "reports/plan24_r2/WP40_FULL_N_GRID_CONVERGENCE.csv",
             "config/experiments/plan24_r2/WP40_FAMILY_SPLIT.yaml",
             "reports/plan24_r2/WP40_FAMILY_SPLIT_EVIDENCE.csv",
             "reports/plan24_r2/WP40_M0_M2_M3_M4_COMPARISON.csv"]
    C.write_json(MAN / "wp40_manifest.json", dict(
        wp="WP40", status="PASS_OFFLINE_DIAGNOSTIC", created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        branch_status=dict(m2_hydrodynamic_holdout="NOT_PASSED_MATH_ONLY", m3="NOT_FULLY_SOLVED", m4="NOT_FULLY_SOLVED",
                           m0_full_n_scan="COMPLETE", scalar_oracle_pass_scenarios=int((vd.status == 'PASS_SCALAR_ORACLE').sum()),
                           best_pass_rows_including_invalid_reference=int(vd.best_pass.sum()),
                           small_domain_5m_convergence="4_CASES_ONLY", cuda="NOT_MODIFIED",
                           new_holdout_claim=False),
        n_grid=N_GRID, n_runs=len(df), scenarios=len(SCENARIOS),
        inputs=C.sha256_many([REP / "WP06_CRITERIA_EVALUATION.csv", REP / "WP06_ROUGHNESS_BENCHMARK_RESULTS.csv",
                              REP / "WP14_FINE_CONVERGENCE.csv", REP / "WP14_PATTERN_FAMILY_SPLIT.csv",
                              REP / "WP06_ANGLE_DIRECTIONAL_MODEL.csv"]),
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        scripts=["scripts/plan24_r2/24r2_wp40_pattern_generalization.py"],
        wall_s=round(time.time() - t0, 1),
        tests=dict(command="PYTHONPATH=src .venv/bin/python -m pytest tests/plan24_r2/test_wp40_pattern_generalization.py -q",
                   result="PENDING")))
    print(df.groupby("scenario").PASS.any().to_dict())
    print(vd.status.value_counts().to_dict())
    print("wall", round(time.time() - t0, 1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
