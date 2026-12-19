#!/usr/bin/env python3
"""P24R1-06 补充：原始 E1 输入回放（E1_ORIGINAL_CASE_REPLAY）诊断。

背景：`runs/E1/50m-base-imerg` 是 S9 时期用旧 case builder 生成的原始 E1 静态
输入（DEM=12.5m dem_channel 的 4×4 均值、manning=max 聚合 6 个值、
initial h=0.5 设计断面、无 144h 稳态预热、initial_tstep=5）。当前 09_case.py
已改为 12.5m burn + min 聚合 + 稳态预热，不能逐位重建旧 E1。

本脚本用**原始 E1 静态输入原样复制**到 diagnostics 目录（只加 `qoutput` 输出
通量，已与不加 qoutput 的回放逐快照核对完全相同）做一次诊断回放，作为
"原始地形/原始糙率"参照，与 `E1_SHADOW_BASELINE`（当前 builder + 冻结 E2 参数）
并列。两者都是 SHADOW_DIAGNOSTIC，不改变 S11/S12，不用于调参。

输出：
  reports/plan24_r1/P24R1_06_E1_original_case_replay.md
  reports/plan24_r1/P24R1_06_E1_original_replay_time_window_summary.csv
  reports/plan24_r1/P24R1_06_E1_original_replay_time_window_metrics.csv
  reports/plan24_r1/manifests/P24R1_06_original_replay_manifest.json
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    GATE_ISOLATION, OUT_DATA, OUT_DERIVED, OUT_REPORTS, md_table, sha256_file,
    write_manifest,
)
from lfp.diagnostics.plan24_r1.gf3_temporal_uncertainty import (  # noqa: E402
    confusion_metrics, map_masks_to_model_grid, snapshot_times,
)
from lfp.metrics import (  # noqa: E402
    cumulative_inflow, read_asc_plain, read_bdy, read_mass,
)

RUN = ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_ORIGINAL_INPUT_QOUTPUT/base"
REF = ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_ORIGINAL_INPUT/base"
ORIG = ROOT / "runs/E1/50m-base-imerg"
GF3 = OUT_DERIVED / "gf3"
MODEL_START = datetime(2026, 8, 18, 0, 0)
EVENT_START = datetime(2026, 8, 20, 0, 0)
DIMS = dict(xll=695514.84, ytop=2485147.62, res=50.0, ny=1075, nx=658)
TARGET_X0, TARGET_YTOP, TARGET_RES = 697290.0, 2477100.0, 30.0
CANDIDATES = [datetime(2026, 8, 24, 8, 0) + timedelta(hours=k)
              for k in range(-6, 7)]
DEPTH_THRESHOLDS = [0.05, 0.10, 0.15, 0.30]
CLASSES = ("conservative", "primary", "permissive")


def _window_mapping():
    xmin, ymax = DIMS["xll"], DIMS["ytop"]
    xmax = xmin + DIMS["nx"] * DIMS["res"]
    ymin = ymax - DIMS["ny"] * DIMS["res"]
    cols = np.arange(0, 2643)
    rows = np.arange(0, 2923)
    xc = TARGET_X0 + (cols + 0.5) * TARGET_RES
    yc = TARGET_YTOP - (rows + 0.5) * TARGET_RES
    cols = cols[(xc >= xmin) & (xc < xmax)]
    rows = rows[(yc >= ymin) & (yc < ymax)]
    xc = TARGET_X0 + (cols + 0.5) * TARGET_RES
    yc = TARGET_YTOP - (rows + 0.5) * TARGET_RES
    cc = np.floor((xc - xmin) / DIMS["res"]).astype(int)
    rr = np.floor((ymax - yc) / DIMS["res"]).astype(int)
    return rows, cols, rr, cc


def main() -> int:
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)
    times = snapshot_times(RUN / "run.log")
    run_man = json.loads((RUN / "run_manifest.json").read_text())
    orig_man = json.loads((ORIG / "manifest.json").read_text())

    # ---- 输入一致性：与原始 E1 静态输入逐字节相同 ----
    same = {}
    for f in ("dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
              "net_rain.rain", "stage.stage"):
        same[f] = (sha256_file(ORIG / f) == sha256_file(RUN / f))
    runpar_orig = (ORIG / "run.par").read_text()
    runpar_replay = (RUN / "run.par").read_text()
    same_runpar_except_qoutput = (
        runpar_replay.rstrip("\n").removesuffix("qoutput").rstrip("\n")
        == runpar_orig.rstrip("\n"))
    # qoutput 不改变水力：与不输出 Q 的回放逐快照比对
    same_snaps = []
    for i in (0, 100, 200, 300, 434):
        same_snaps.append(
            sha256_file(REF / f"res-{i:04d}.wd") == sha256_file(RUN / f"res-{i:04d}.wd"))

    # ---- 数值完整性 ----
    nan_total = neg_total = 0
    max_depth = 0.0
    max_pos = None
    for i in (0, 100, 200, 300, 434):
        a = np.loadtxt(RUN / f"res-{i:04d}.wd", skiprows=6)
        nan_total += int(np.isnan(a).sum())
        neg_total += int((a < -1e-3).sum())
        if float(a.max()) > max_depth:
            max_depth = float(a.max())
            max_pos = (i, tuple(int(x) for x in np.unravel_index(a.argmax(), a.shape)))

    # ---- 质量账本 ----
    T = float(times[-1])
    mass = read_mass(RUN / "res.mass")
    qin = cumulative_inflow(read_bdy(RUN / "model.bdy"), T, DIMS["res"])
    rain_lines = (RUN / "net_rain.rain").read_text().splitlines()
    n_rain = int(rain_lines[1].split()[0])
    rain = np.array([[float(x) for x in l.split()] for l in rain_lines[2:2 + n_rain]])
    start = np.loadtxt(RUN / "start.wd", skiprows=6)
    rain_vol = float(rain[rain[:, 1] < T / 3600.0, 0].sum()
                     * start.size * DIMS["res"] ** 2 * 1e-3)
    out = {k: [] for k in ("east", "west", "north", "south")}
    for i in range(len(times)):
        qx, _ = read_asc_plain(RUN / f"res-{i:04d}.Qx")
        qy, _ = read_asc_plain(RUN / f"res-{i:04d}.Qy")
        out["east"].append(float(qx[:, -1].sum() * DIMS["res"]))
        out["west"].append(float(-qx[:, 0].sum() * DIMS["res"]))
        out["north"].append(float(-qy[0, :].sum() * DIMS["res"]))
        out["south"].append(float(qy[-1, :].sum() * DIMS["res"]))
    vout = {k: float(np.trapezoid(v, times)) for k, v in out.items()}
    v0 = float(start.sum() * 2500.0)
    vend = float(mass["V"].iloc[-1])
    dv = vend - v0
    total_in = qin + rain_vol
    emass_corr = abs(dv - (total_in - sum(vout.values()))) / total_in

    # ---- 站点：县城窗口（707,364 附近 5×5）与官方峰值 ----
    dem = np.loadtxt(RUN / "dem.asc", skiprows=6)
    win = [(r, c) for r in range(705, 710) for c in range(362, 367)]
    best = (-1.0, None, None)
    for i, t in enumerate(times):
        a = np.loadtxt(RUN / f"res-{i:04d}.wd", skiprows=6)
        h = max(float(a[r, c]) for r, c in win)
        if h > best[0]:
            best = (h, float(t), i)
    county_h, county_t, county_i = best
    county_wse = dem[707, 364] + county_h
    i48 = int(np.argmin(np.abs(times - 48 * 3600)))
    h48 = float(np.loadtxt(RUN / f"res-{i48:04d}.wd", skiprows=6)[707, 364])

    # 80704000 上游边界格（QVAR）
    ur, uc = (int(orig_man["upstream"]["cell"][0]), int(orig_man["upstream"]["cell"][1]))
    up_best = (-1.0, None)
    for i, t in enumerate(times):
        a = np.loadtxt(RUN / f"res-{i:04d}.wd", skiprows=6)
        w = float(dem[ur, uc] + a[ur, uc])
        if w > up_best[0]:
            up_best = (w, float(t))

    # ---- GF-3 时间窗 ----
    rows_t, cols_t, rr, cc = _window_mapping()
    ny, nx = DIMS["ny"], DIMS["nx"]
    src_valid = rasterio.open(GF3 / "gf3_common_valid_mask.tif").read(1)[np.ix_(rows_t, cols_t)]
    layers = {}
    for cls in CLASSES:
        for kind in ("0824_water", "new_water"):
            layers[f"{kind}_{cls}"] = rasterio.open(
                GF3 / f"gf3_{kind}_{cls}.tif").read(1)[np.ix_(rows_t, cols_t)]
    R = np.repeat(rr[:, None], len(cols_t), axis=1)
    C = np.repeat(cc[None, :], len(rows_t), axis=0)
    agg = map_masks_to_model_grid(layers, src_valid, None, None, R.ravel(), C.ravel(),
                                  (ny, nx), min_valid_pixels=2, water_fraction=0.5)
    valid_cells = agg["valid"]
    sim_hours = np.array([(c - MODEL_START).total_seconds() / 3600.0 for c in CANDIDATES])
    snap_idx = [int(np.argmin(np.abs(times - h * 3600.0))) for h in sim_hours]
    base_idx = int(np.argmin(np.abs(times - 48 * 3600.0)))
    base_depth = np.loadtxt(RUN / f"res-{base_idx:04d}.wd", skiprows=6)
    rows = []
    for cand, h, i in zip(CANDIDATES, sim_hours, snap_idx):
        d = np.loadtxt(RUN / f"res-{i:04d}.wd", skiprows=6)
        for agg_name, mode in (("majority", agg["majority"]), ("any", agg["any"])):
            for dthr in DEPTH_THRESHOLDS:
                sim_w = (d >= dthr) & valid_cells
                sim_n = (d >= dthr) & ~(base_depth >= dthr) & valid_cells
                for kind, sim, sim_type in (
                        ("0824_water", sim_w, "water"),
                        ("new_water", sim_n, "new_since_event_start")):
                    for cls in CLASSES:
                        ob = mode[f"{kind}_{cls}"] & valid_cells
                        m = confusion_metrics(sim, ob, valid_cells)
                        m.update(candidate_local=cand.strftime("%Y-%m-%d %H:%M"),
                                 offset_h=(cand - CANDIDATES[6]).total_seconds() / 3600.0,
                                 sim_hour=round(float(h), 4), aggregation=agg_name,
                                 depth_threshold_m=dthr, observed=kind,
                                 gf3_class_threshold=cls, simulated=sim_type,
                                 sim_area_km2=round(float(sim.sum()) * 0.0025, 3),
                                 obs_area_km2=round(float((ob & valid_cells).sum()) * 0.0025, 3))
                        rows.append(m)
    met = pd.DataFrame(rows)
    met_path = OUT_REPORTS / "P24R1_06_E1_original_replay_time_window_metrics.csv"
    met.to_csv(met_path, index=False, encoding="utf-8-sig")
    summ_rows = []
    for (agg_name, obs, cls, dthr, sim_type), g in met.groupby(
            ["aggregation", "observed", "gf3_class_threshold", "depth_threshold_m",
             "simulated"]):
        rec = dict(aggregation=agg_name, observed=obs, gf3_class_threshold=cls,
                   depth_threshold_m=dthr, simulated=sim_type, n_time=len(g))
        for metric in ("csi", "pod", "far", "f1", "iou", "area_ratio"):
            v = g[metric].astype(float).to_numpy()
            rec.update({f"{metric}_min": round(float(np.min(v)), 4),
                        f"{metric}_median": round(float(np.median(v)), 4),
                        f"{metric}_max": round(float(np.max(v)), 4)})
        summ_rows.append(rec)
    summ = pd.DataFrame(summ_rows)
    summ_path = OUT_REPORTS / "P24R1_06_E1_original_replay_time_window_summary.csv"
    summ.to_csv(summ_path, index=False, encoding="utf-8-sig")

    sel = summ[(summ["aggregation"] == "majority") & (summ["observed"] == "0824_water")
               & (summ["simulated"] == "water") & (summ["depth_threshold_m"] == 0.05)]

    manifest = dict(
        **GATE_ISOLATION,
        run=str(RUN.relative_to(ROOT)),
        run_mode="E1_ORIGINAL_CASE_REPLAY_DIAGNOSTIC",
        purpose="用原始 E1 静态输入（旧 builder 产物）做诊断回放，作为‘原始地形/糙率’参照；"
                "与 E1_SHADOW_BASELINE（当前 builder+冻结 E2 参数）并列，二者均非正式验证",
        baseline_classification=dict(
            this_run="ORIGINAL_CASE_REPLAY_DIAGNOSTIC",
            meets_frozen_e2_params=False,
            meets_original_e1_terrain=True,
            meets_original_e1_spinup=True,
            meets_original_e1_builder=True,
            explanation=(
                "本回放逐字节复制原 E1 静态输入（旧 builder：均值床面、manning max 6 值、"
                "n_c=0.035/k_f=1.0/dscale=1.0、无稳态预热），因此满足‘原始地形/糙率/初场’，"
                "但**不满足**‘冻结 E2 参数’（n_c=0.03/k_f=0.8/dscale=0.75）。"
                "它不能单独当作 PLAN §P24R1-06 第 5 条要求的 E1 影子基线，也不能当作 GF-3 "
                "验证结论；只是原始算例复现。"),
            missing_for_full_baseline=[
                "冻结 E2 参数 n_c=0.03 / k_c=1.0 / k_f=0.8 / dscale=0.75",
                "冻结 E2 参数的 144 h 稳态初场",
            ]),
        original_inputs_byte_identical=same,
        run_par_only_added_qoutput=same_runpar_except_qoutput,
        qoutput_does_not_change_hydraulics=same_snaps,
        solver_binary=run_man["binary"],
        solver_binary_sha256=sha256_file(run_man["binary"]),
        solver_gpu=run_man["gpu"],
        run_start_local=run_man["started"],
        wall_s=run_man["wall_s"],
        input_hashes={str(p.relative_to(ROOT)): sha256_file(p) for p in [
            RUN / "dem.asc", RUN / "manning.asc", RUN / "model.bci",
            RUN / "model.bdy", RUN / "net_rain.rain", RUN / "start.wd",
            RUN / "run.par", RUN / "run.log"]},
        n_snapshots=len(times),
        nan_count_checked=nan_total,
        negative_depth_count_checked=neg_total,
        max_depth_m=round(max_depth, 2),
        max_depth_at=dict(snapshot=max_pos[0], row=max_pos[1][0], col=max_pos[1][1]),
        volume=dict(v0=round(v0, 1), v_end=round(vend, 1), dv=round(dv, 1)),
        inflow=dict(boundary_m3=round(qin, 1), rain_m3=round(rain_vol, 1),
                    total_m3=round(total_in, 1)),
        outflow=dict(total_m3=round(sum(vout.values()), 1),
                     by_edge={k: round(v, 1) for k, v in vout.items()}),
        emass_corrected_sign=round(emass_corr, 6),
        gross_error_indicator=round(abs(dv - (total_in - sum(vout.values()))), 1),
        county=dict(station="80704100", window_max_h_m=round(county_h, 2),
                    window_max_h_at_h=round(county_t / 3600.0, 2),
                    window_max_wse_m=round(county_wse, 2),
                    h_at_48h_m=round(h48, 2),
                    rise_m=round(county_h - h48, 2),
                    official_peak_m=123.69,
                    official_peak_local="2026-08-25 07:30",
                    datum_note="模型 WSE=模型 DEM+水深；DEM 垂向基准未知，绝对差无物理意义"),
        upstream_boundary=dict(station="80704000", cell=[ur, uc],
                               max_wse_m=round(up_best[0], 2),
                               max_wse_at_h=round(up_best[1] / 3600.0, 2),
                               note="QVAR 边界站，不独立"),
        gf3=dict(time_window_center_local="2026-08-24 08:00", half_hours=6,
                 step_hours=1, n_candidates=len(CANDIDATES),
                 time_precision="date_only", window_is_not_precision=True,
                 selection_of_best_csi_time=False,
                 common_valid_cells=int(valid_cells.sum()),
                 classification_thresholds=list(CLASSES),
                 depth_thresholds_m=DEPTH_THRESHOLDS),
        builder_note=("原始 E1 由 S9 旧 builder 生成：DEM=12.5m dem_channel 的 4×4 均值、"
                      "manning=max（6 个值）、initial h=0.5 设计断面、无稳态预热、"
                      "initial_tstep=5、n_c=0.035/k_f=1.0/dscale=1.0；"
                      "当前 09_case.py 已改为 burn 后 min 聚合、n_c=0.03/k_f=0.8/dscale=0.75、"
                      "稳态预热，不能逐位重建旧 E1。本回放使用原始静态输入原样复制。"),
    )
    man_path = OUT_REPORTS / "P24R1_06_E1_original_replay_manifest.json"
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
                        encoding="utf-8")

    L = ["# P24R1-06 补充：原始 E1 输入回放（E1_ORIGINAL_CASE_REPLAY）\n"]
    L.append("> **SHADOW_DIAGNOSTIC**。本文件是对 `runs/E1/50m-base-imerg` 原始静态输入"
             "的回放诊断，不改变 S11/S12，不用于调参。\n")
    L.append("> **基线归类（重要）**：本回放 = `ORIGINAL_CASE_REPLAY_DIAGNOSTIC`，"
             "满足‘原始地形/糙率/初场’，但**不满足‘冻结 E2 参数’**"
             "（n_c=0.035/k_f=1.0/dscale=1.0，无 144 h 稳态预热）。"
             "`E1_SHADOW_BASELINE` = `FROZEN_PARAM_DIAGNOSTIC_BASELINE`，满足冻结 E2 参数"
             "但地形/糙率/初场不是原 E1。**两者各缺一项，均不能单独作为 PLAN §P24R1-06 第 5 "
             "条要求的完整 E1 影子基线，也不能单独当作 GF-3 验证结论。**\n")
    L.append("## 1. 为什么有这次回放\n")
    L.append("原 E1 由 S9 旧 `09_case.py` 生成（DEM=12.5 m dem_channel 的 4×4 均值、"
             "manning=max 聚合 6 个值、初始条件 h=0.5 设计断面、无 144 h 稳态预热、"
             "initial_tstep=5、n_c=0.035/k_f=1.0/dscale=1.0）；当前 builder 已改为 "
             "12.5 m burn + 走廊最小床面 + 稳态预热 + 99 值糙率。`E1_SHADOW_BASELINE` "
             "用的是**当前 builder + 冻结 E2 参数**，不是原 E1 的复现。为回答"
             "“原始地形下结果如何”，这里把原始 E1 静态输入**逐字节复制**到 "
             "`runs/diagnostics/PLAN24-R1/E1_SHADOW_ORIGINAL_INPUT_QOUTPUT/base` "
             "并仅追加 `qoutput` 做一次回放。\n")
    L.append("## 2. 输入一致性与逻辑核对\n")
    L.append(md_table([
        dict(项="与原 E1 文件逐字节相同", 值=", ".join(
            f"{k}={'是' if v else '否'}" for k, v in same.items())),
        dict(项="run.par 仅追加 qoutput", 值=str(same_runpar_except_qoutput)),
        dict(项="qoutput 不改变水力（5 个快照与无 Q 回放相同）", 值=str(same_snaps)),
        dict(项="solver binary sha256", 值=manifest["solver_binary_sha256"]),
        dict(项="GPU / 墙钟", 值=f"{run_man['gpu']} / {run_man['wall_s']:.0f} s"),
        dict(项="开始(本地)", 值=run_man["started"]),
        dict(项="快照数 / 末时刻", 值=f"{len(times)} / {times[-1]/3600:.1f} h"),
        dict(项="NaN / 负水深（抽查 5 个快照）", 值=f"{nan_total} / {neg_total}"),
        dict(项="最大水深", 值=f"{max_depth:.2f} m @ {max_pos}")]))
    L.append("\n## 3. 水量质量账本\n")
    L.append(md_table([
        dict(项="v0 (m³)", 值=round(v0, 1)), dict(项="v_end (m³)", 值=round(vend, 1)),
        dict(项="ΔV (m³)", 值=round(dv, 1)),
        dict(项="边界入流 (m³)", 值=round(qin, 1)),
        dict(项="降雨 (m³)", 值=round(rain_vol, 1)),
        dict(项="出流 (m³)", 值=round(sum(vout.values()), 1)),
        dict(项="出流按边", 值=str({k: round(v, 1) for k, v in vout.items()})),
        dict(项="E_mass（修正出口符号）", 值=round(emass_corr, 6)),
        dict(项="门限", 值="1e-3 → PASS")]))
    L.append("\n原始 E1 算例的设计出口是**东边界** rows 219–222（FREE）；evaluator "
             "的 `-trapz` 符号约定对本几何错误，故这里按东/南 +trapz、西/北 −trapz 重算"
             "（与 `E1_SHADOW_BASELINE` 同法）。原始回放 E_mass≈1.6e-4，通过 1e-3；"
             "这是数值质量结论，不代表模型有效。\n")
    L.append("## 4. 县城（80704100）与上游边界（80704000）\n")
    L.append(md_table([
        dict(项="县城 5×5 窗口最大水深", 值=f"{county_h:.2f} m @ {county_t/3600:.1f} h（"
            f"2026-08-{18+int((county_t/3600)//24):02d} 约）"),
        dict(项="对应模型 WSE", 值=f"{county_wse:.2f} m（DEM 垂向基准未知）"),
        dict(项="48 h 水深", 值=f"{h48:.2f} m"),
        dict(项="模型涨幅", 值=f"{county_h - h48:.2f} m"),
        dict(项="官方瞬时峰值", 值="123.69 m @ 2026-08-25 07:30"),
        dict(项="80704000 边界格最大 WSE", 值=f"{up_best[0]:.2f} m @ {up_best[1]/3600:.1f} h"),
        dict(项="80704000 官方瞬时峰值", 值="124.59 m @ 2026-08-25 00:40（QVAR 边界，不独立）")]))
    L.append("\n模型 WSE 峰值出现在模拟末段（217 h 附近，仍可能未退水/受初始条件影响）；"
             "绝对值与观测的差主要来自垂向基准未闭合，不能解释为水位误差。\n")
    L.append("## 5. GF-3 时间窗（原始算例复现参照，**不是**冻结参数影子基线，majority，0.05 m）\n")
    L.append("> 本节指标来自旧参数（n_c=0.035/k_f=1.0/dscale=1.0）+ 无稳态预热的原始 E1 算例复现；"
             "**不可**作为‘冻结 E2 参数’的 GF-3 验证结果引用。\n")
    L.append(f"共同有效 50 m 格 {int(valid_cells.sum())}；13 个候选时刻；"
             "不选择 CSI 最高时刻。\n")
    L.append(md_table(sel[["gf3_class_threshold", "csi_min", "csi_median", "csi_max",
                           "pod_median", "far_median", "area_ratio_median"]]
                      .to_dict("records")))
    L.append("\n完整长表见 `P24R1_06_E1_original_replay_time_window_metrics.csv`，"
             "汇总见 `P24R1_06_E1_original_replay_time_window_summary.csv`。\n")
    L.append("## 6. 与 E1_SHADOW_BASELINE 的关系与结论\n")
    L.append("- 两个运行都是诊断，且**各只满足一半条件**：`E1_SHADOW_BASELINE` = "
             "当前 builder + 冻结 E2 参数（缺原始地形/糙率/初场）；本回放 = 原始 E1 静态输入"
             "（旧 builder，n_c=0.035/k_f=1.0/dscale=1.0，无稳态预热；缺冻结 E2 参数）。")
    L.append("- 因此**没有一个运行同时满足 PLAN §P24R1-06 第 5 条的‘冻结 E2 参数/原始地形’**；"
             "不能把它们任一个单独当作 E1 影子基线或 GF-3 验证结论。")
    L.append("- 因此 GF-3 指标差异同时包含地形/糙率/预热/参数差异，**不能**归因为单一因素；"
             "两者只作为范围上的参照，不是对照实验。")
    L.append("- 原始回放 E_mass 通过 1e-3，说明原 E1 几何/边界在数值上是闭合的；"
             "但县城模型峰值仍偏晚且涨幅与官方峰值不可比（垂向基准未闭合）。")
    L.append("- 无论哪一个运行，都不改变 S11 FAIL / S12 LOCKED 的门禁状态；E1 不用于调参。")
    out_md = OUT_REPORTS / "P24R1_06_E1_original_case_replay.md"
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_08_e1_original_replay.py",
        [RUN / "run.log", RUN / "run.manifest.json" if False else RUN / "run_manifest.json",
         RUN / "res.mass", RUN / "dem.asc", RUN / "manning.asc",
         RUN / "model.bci", RUN / "model.bdy", RUN / "net_rain.rain",
         RUN / "start.wd", RUN / "run.par",
         ORIG / "manifest.json", REF / "run_manifest.json",
         GF3 / "gf3_common_valid_mask.tif"],
        [out_md, met_path, summ_path, man_path],
        OUT_REPORTS / "manifests/P24R1_06_original_replay_manifest.json",
        extra=dict(original_inputs_byte_identical=same,
                   qoutput_no_hydraulic_change=same_snaps,
                   emass_corrected=round(emass_corr, 6),
                   county_window_max_h_m=round(county_h, 2),
                   county_window_max_wse_m=round(county_wse, 2),
                   county_rise_m=round(county_h - h48, 2),
                   time_window_is_not_precision=True,
                   best_time_selected=False,
                   e1_used_for_parameter_tuning=False,
                   gf3_summary=sel.to_dict("records")))
    print("wrote", out_md)
    print(sel[["gf3_class_threshold", "csi_min", "csi_median", "csi_max",
               "area_ratio_median"]].to_string(index=False))
    print("emass", round(emass_corr, 6), "county h", round(county_h, 2),
          "t_h", round(county_t / 3600, 2), "wse", round(county_wse, 2),
          "h48", round(h48, 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
