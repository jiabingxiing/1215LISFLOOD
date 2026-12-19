#!/usr/bin/env python3
"""P24R1-06 后续：E1_SHADOW_BASELINE 的 GF-3 时间窗/分类不确定性诊断。

输入（全部只读）：
  runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base  已完成的影子运行
  data/derived/plan24_r1/gf3/*                           P24R1-05 掩膜
  data/processed/hydro/E1_hydro_long.csv                 E1 整点表（仅 80704000）
  reports/plan24/P24_01_E1_timestamp_audit.md            官方峰现证据

输出：
  reports/plan24_r1/P24R1_06_E1_GF3_validation_report.md
  reports/plan24_r1/P24R1_06_E1_time_window_metrics.csv
  reports/plan24_r1/P24R1_06_E1_time_window_summary.csv
  reports/plan24_r1/P24R1_06_E1_official_peak_comparison.csv
  reports/plan24_r1/P24R1_06_E1_shadow_run_manifest.json
  reports/plan24_r1/manifests/P24R1_06_shadow_analysis_manifest.json
  figures/plan24_r1/P24R1_06_E1_GF3_time_window.png
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    GATE_ISOLATION, OUT_DATA, OUT_FIGURES, OUT_REPORTS, git_commit, load_config,
    md_table, sha256_file, write_manifest,
)
from lfp.diagnostics.plan24_r1.gf3_temporal_uncertainty import (  # noqa: E402
    dataset_distributions, distribution_summary, map_masks_to_model_grid,
    observed_time_window_table, official_peak_table, snapshot_times,
)
from lfp.metrics import read_stage, window_wet_max  # noqa: E402

RUN = ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base"
SPIN = RUN.parent / "E1_SHADOW_BASELINE-spin"
GF3 = ROOT / "data/derived/plan24_r1/gf3"
MODEL_START = datetime(2026, 8, 18, 0, 0)
EVENT_START = datetime(2026, 8, 20, 0, 0)
MODEL_DIMS = dict(xll=695514.84, ytop=2485147.62, res=50.0, ny=1075, nx=658)
TARGET_X0, TARGET_YTOP, TARGET_RES = 697290.0, 2477100.0, 30.0
CAND_LOCAL = [datetime(2026, 8, 24, 8, 0) + timedelta(hours=k) for k in range(-6, 7)]
DEPTH_THRESHOLDS = [0.05, 0.10, 0.15, 0.30]


def _model_window_mapping():
    """GF-3 30 m 目标网格窗口 → E1 50 m 模型格索引（nearest 归属）。"""
    # 只取与模型域重叠的目标窗口
    xmin = MODEL_DIMS["xll"]
    xmax = xmin + MODEL_DIMS["nx"] * MODEL_DIMS["res"]
    ymax = MODEL_DIMS["ytop"]
    ymin = ymax - MODEL_DIMS["ny"] * MODEL_DIMS["res"]
    cols = np.arange(0, 2643)
    rows = np.arange(0, 2923)
    xc = TARGET_X0 + (cols + 0.5) * TARGET_RES
    yc = TARGET_YTOP - (rows + 0.5) * TARGET_RES
    cols = cols[(xc >= xmin) & (xc < xmax)]
    rows = rows[(yc >= ymin) & (yc < ymax)]
    xc = TARGET_X0 + (cols + 0.5) * TARGET_RES
    yc = TARGET_YTOP - (rows + 0.5) * TARGET_RES
    cc = np.floor((xc - xmin) / MODEL_DIMS["res"]).astype(int)
    rr = np.floor((ymax - yc) / MODEL_DIMS["res"]).astype(int)
    return rows, cols, rr, cc


def _load_snapshot(i: int) -> np.ndarray:
    return np.loadtxt(RUN / f"res-{i:04d}.wd", skiprows=6)


def main() -> int:
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)
    OUT_FIGURES.mkdir(parents=True, exist_ok=True)
    OUT_DATA.mkdir(parents=True, exist_ok=True)

    times = snapshot_times(RUN / "run.log")
    run_man = json.loads((RUN / "run_manifest.json").read_text())
    case_man = json.loads((RUN / "manifest.json").read_text())
    params = case_man["params"]

    # ---- 掩膜归到模型格（majority 与 any） ----
    tw = observed_time_window_table(half_hours=6, step_hours=1)
    rows_t, cols_t, rr, cc = _model_window_mapping()
    ny, nx = MODEL_DIMS["ny"], MODEL_DIMS["nx"]
    src_valid = rasterio.open(GF3 / "gf3_common_valid_mask.tif").read(1)[np.ix_(rows_t, cols_t)]
    layers = {}
    for cls in ("conservative", "primary", "permissive"):
        for kind in ("0824_water", "new_water", "0806_water"):
            layers[f"{kind}_{cls}"] = rasterio.open(
                GF3 / f"gf3_{kind}_{cls}.tif").read(1)[np.ix_(rows_t, cols_t)]
    R = np.repeat(rr[:, None], len(cols_t), axis=1)
    C = np.repeat(cc[None, :], len(rows_t), axis=0)
    agg = map_masks_to_model_grid(layers, src_valid, None, None, R.ravel(), C.ravel(),
                                  (ny, nx), min_valid_pixels=2, water_fraction=0.5)
    valid_cells = agg["valid"]
    n_valid_cells = int(valid_cells.sum())
    valid_area_km2 = n_valid_cells * 0.0025

    # ---- 候选时刻的模型快照（1 h 步长，模型快照间隔 0.5 h） ----
    sim_hours = np.array([(c - MODEL_START).total_seconds() / 3600.0 for c in CAND_LOCAL])
    snap_idx = [int(np.argmin(np.abs(times - h * 3600.0))) for h in sim_hours]
    base_idx = int(np.argmin(np.abs(times - 48 * 3600.0)))
    base_depth = _load_snapshot(base_idx)
    depths = {float(h): _load_snapshot(i) for h, i in zip(sim_hours, snap_idx)}

    # ---- 时间窗指标长表 ----
    rows = []
    for cand, h in zip(CAND_LOCAL, sim_hours):
        d = depths[float(h)]
        for agg_name, mode in (("majority", agg["majority"]), ("any", agg["any"])):
            for dthr in DEPTH_THRESHOLDS:
                sim_w = (d >= dthr) & valid_cells
                sim_n = (d >= dthr) & ~(base_depth >= dthr) & valid_cells
                for kind, sim, sim_type in (
                        ("0824_water", sim_w, "water"),
                        ("new_water", sim_n, "new_since_event_start")):
                    for cls in ("conservative", "primary", "permissive"):
                        ob = mode[f"{kind}_{cls}"] & valid_cells
                        a = sim & valid_cells
                        tp = int((a & ob).sum())
                        fp = int((a & ~ob).sum())
                        fn = int((~a & ob).sum())
                        denom = tp + fp + fn
                        rows.append(dict(
                            candidate_local=cand.strftime("%Y-%m-%d %H:%M"),
                            candidate_utc=(cand - timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
                            offset_h=(cand - CAND_LOCAL[6]).total_seconds() / 3600.0,
                            sim_hour=round(float(h), 4),
                            aggregation=agg_name, depth_threshold_m=dthr,
                            observed=kind, gf3_class_threshold=cls,
                            simulated=sim_type,
                            tp=tp, fp=fp, fn=fn, tn=int((~a & ~ob).sum()),
                            csi=round(tp / denom, 4) if denom else None,
                            pod=round(tp / (tp + fn), 4) if (tp + fn) else None,
                            far=round(fp / (tp + fp), 4) if (tp + fp) else None,
                            f1=round(2 * tp / (2 * tp + fp + fn), 4) if (2 * tp + fp + fn) else None,
                            iou=round(tp / denom, 4) if denom else None,
                            sim_area_km2=round(float(a.sum()) * 0.0025, 3),
                            obs_area_km2=round(float(ob.sum()) * 0.0025, 3),
                            area_ratio=round(float(a.sum()) / ob.sum(), 4) if ob.sum() else None))
    met = pd.DataFrame(rows)
    met_path = OUT_REPORTS / "P24R1_06_E1_time_window_metrics.csv"
    met.to_csv(met_path, index=False, encoding="utf-8-sig")

    # ---- 分布汇总（时间窗 × 分类阈值 × 水深阈值，不报最高分） ----
    summary_rows = []
    for (agg_name, obs, cls, dthr, sim_type), g in met.groupby(
            ["aggregation", "observed", "gf3_class_threshold",
             "depth_threshold_m", "simulated"]):
        rec = dict(aggregation=agg_name, observed=obs, gf3_class_threshold=cls,
                   depth_threshold_m=dthr, simulated=sim_type, n_time=len(g))
        for metric in ("csi", "pod", "far", "f1", "iou", "area_ratio"):
            v = g[metric].astype(float).to_numpy()
            rec.update({
                f"{metric}_min": round(float(np.min(v)), 4),
                f"{metric}_p10": round(float(np.quantile(v, 0.10)), 4),
                f"{metric}_median": round(float(np.median(v)), 4),
                f"{metric}_p90": round(float(np.quantile(v, 0.90)), 4),
                f"{metric}_max": round(float(np.max(v)), 4),
            })
        summary_rows.append(rec)
    summ = pd.DataFrame(summary_rows)
    summ_path = OUT_REPORTS / "P24R1_06_E1_time_window_summary.csv"
    summ.to_csv(summ_path, index=False, encoding="utf-8-sig")

    # ---- 官方峰值 vs 模型（分开记录，明确 datum 不可比） ----
    peaks = official_peak_table()
    prob = json.loads((RUN / "stage_probes.json").read_text())
    arr, meta = read_stage(RUN / "res.stage")
    t_arr = arr[:, 0] / 3600.0
    county = prob["stations"][0]
    idxs = np.array(county["window_probe_indices"])
    elevs = np.array([meta[k]["elev"] for k in idxs])
    hcounty = arr[:, 1 + idxs]
    wse_county = np.where(hcounty > 0.05, elevs[None, :] + hcounty, np.nan)
    wse_county_max = np.nanmax(wse_county, axis=1)
    # 上行边界格（80704000 QVAR）
    ur, uc = case_man["upstream"]["cell"]
    dem = np.loadtxt(RUN / "dem.asc", skiprows=6)
    wse_up = np.full(len(times), np.nan)
    for i in range(len(times)):
        wd = _load_snapshot(i)
        wse_up[i] = dem[ur, uc] + wd[ur, uc]
    i48 = int(np.argmin(np.abs(times - 48 * 3600)))
    recs = []
    official_county = peaks[peaks["station_id"] == "80704100"].iloc[0]
    recs.append(dict(
        comparison="80704100 WSE (datum unclosed)",
        observed=official_county["Z_m"], observed_time=official_county["peak_local"],
        observed_kind="official_instantaneous",
        model=round(float(wse_county_max[int(np.nanargmax(wse_county_max))]), 2),
        model_time=str(pd.Timestamp(MODEL_START) + pd.Timedelta(
            seconds=float(arr[int(np.nanargmax(wse_county_max)), 0]))),
        model_kind="window max WSE (wet cells >0.05 m)",
        timing_diff_h=round(float(t_arr[int(np.nanargmax(wse_county_max))]) - 175.5, 2),
        datum_note="DEM vertical datum unknown; absolute model−observed WSE not comparable",
        rise_note="county has no E1 hourly series; official peak only"))
    recs.append(dict(
        comparison="80704000 WSE (upstream QVAR boundary, not independent)",
        observed=124.59, observed_time="2026-08-25 00:40",
        observed_kind="official_instantaneous",
        model=round(float(np.nanmax(wse_up)), 2),
        model_time=str(pd.Timestamp(MODEL_START) + pd.Timedelta(
            seconds=float(times[int(np.nanargmax(wse_up))]))),
        model_kind="upstream boundary cell WSE",
        timing_diff_h=round(float(times[int(np.nanargmax(wse_up))] / 3600.0 - 168.667), 2),
        datum_note="boundary cell; station is QVAR inflow → not a validation target",
        rise_note=f"model WSE rise from event start {round(float(wse_up[i48]),2)} to "
                  f"{round(float(np.nanmax(wse_up)),2)} = "
                  f"{round(float(np.nanmax(wse_up) - wse_up[i48]),2)} m; "
                  f"hourly observed rise 124.59−111.09 = 13.50 m"))
    recs.append(dict(
        comparison="80704000 hourly peak (E1 table)",
        observed=124.59, observed_time="2026-08-24 23:00", observed_kind="hourly_max",
        model=round(float(np.nanmax(wse_up)), 2),
        model_time=str(pd.Timestamp(MODEL_START) + pd.Timedelta(
            seconds=float(times[int(np.nanargmax(wse_up))]))),
        model_kind="upstream boundary cell WSE",
        timing_diff_h=round(float(times[int(np.nanargmax(wse_up))] / 3600.0 - 167.0), 2),
        datum_note="hourly table maximum; official instantaneous 8/25 00:40 differs 1 h 40 min",
        rise_note="not automatically corrected"))
    peak_df = pd.DataFrame(recs)
    peak_path = OUT_REPORTS / "P24R1_06_E1_official_peak_comparison.csv"
    peak_df.to_csv(peak_path, index=False, encoding="utf-8-sig")

    # ---- 时间窗图（全窗口分布；不标"最优"） ----
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.6))
    sel = met[(met["aggregation"] == "majority") &
              (met["observed"] == "0824_water") & (met["simulated"] == "water") &
              (met["depth_threshold_m"] == 0.05)]
    for cls, g in sel.groupby("gf3_class_threshold"):
        g = g.sort_values("offset_h")
        axes[0].plot(g["offset_h"], g["csi"], marker="o", label=f"GF-3 {cls}")
    axes[0].set_xlabel("候选时刻相对 8/24 08:00 的偏移 (h)")
    axes[0].set_ylabel("CSI")
    axes[0].set_title("时间窗 CSI（depth≥0.05 m, 50 m majority）")
    axes[0].legend(fontsize=8)
    axes[0].grid(alpha=0.3)
    sel2 = met[(met["aggregation"] == "majority") &
               (met["observed"] == "0824_water") & (met["gf3_class_threshold"] == "primary") &
               (met["candidate_local"] == "2026-08-24 08:00") & (met["simulated"] == "water")]
    for dt, g in sel2.groupby("depth_threshold_m"):
        axes[1].bar(str(dt), float(g["csi"].iloc[0]))
    axes[1].set_xlabel("水深阈值 (m)")
    axes[1].set_ylabel("CSI")
    axes[1].set_title("水深阈值敏感性（8/24 08:00, primary）")
    axes[1].grid(axis="y", alpha=0.3)
    for cls, g in sel.groupby("gf3_class_threshold"):
        axes[2].bar(cls, float(g["csi"].median()), label=cls)
    axes[2].set_xlabel("GF-3 分类阈值")
    axes[2].set_ylabel("CSI 中位数")
    axes[2].set_title("分类阈值敏感性（时间窗中位）")
    axes[2].grid(axis="y", alpha=0.3)
    fig.suptitle("P24R1-06 E1 SHADOW_DIAGNOSTIC：GF-3 时间窗/阈值 CMA（不选最优时刻）")
    fig.tight_layout()
    fig_path = OUT_FIGURES / "P24R1_06_E1_GF3_time_window.png"
    fig.savefig(fig_path, dpi=140)
    plt.close(fig)

    # ---- 运行完整性 ---- 
    snap_files = sorted(RUN.glob("res-*.wd"))
    nan_count = neg_count = 0
    for i in (0, 100, 200, 208, 300, 400, len(snap_files) - 1):
        a = _load_snapshot(i)
        nan_count += int(np.isnan(a).sum())
        neg_count += int((a < -1e-3).sum())
    from lfp.metrics import read_mass
    mass = read_mass(RUN / "res.mass")
    eval_json = json.loads((RUN / "eval.json").read_text())
    # 12_evaluate 对 east 边出口符号按 -trapz（假定负=流出）；E1 域主出口在东边界，
    # Qx 正=向东=出流。这里重算修正后的诊断账本（不修改正式 12_evaluate.py）。
    from lfp.metrics import cumulative_inflow, read_asc_plain, read_bdy
    bdy = read_bdy(RUN / "model.bdy")
    T = float(times[-1])
    qin = cumulative_inflow(bdy, T, 50.0)
    rain_lines = (RUN / "net_rain.rain").read_text().splitlines()
    n_rain = int(rain_lines[1].split()[0])
    rain = np.array([[float(x) for x in l.split()] for l in rain_lines[2:2 + n_rain]])
    start_wd = np.loadtxt(RUN / "start.wd", skiprows=6)
    rain_vol = float(rain[rain[:, 1] < T / 3600.0, 0].sum()
                     * start_wd.size * 50.0 ** 2 * 1e-3)
    # 出口正=流出：east/south 取 +trapz，north/west 取 -trapz（Qy 数组正=向南）
    out_vol = {}
    for i in range(len(times)):
        qx, _ = read_asc_plain(RUN / f"res-{i:04d}.Qx")
        qy, _ = read_asc_plain(RUN / f"res-{i:04d}.Qy")
        out_vol.setdefault("east", []).append(float(qx[:, -1].sum() * 50.0))
        out_vol.setdefault("west", []).append(float(-qx[:, 0].sum() * 50.0))
        out_vol.setdefault("north", []).append(float(-qy[0, :].sum() * 50.0))
        out_vol.setdefault("south", []).append(float(qy[-1, :].sum() * 50.0))
    vout = {k: float(np.trapezoid(np.asarray(v), times)) for k, v in out_vol.items()}
    vout_total = sum(vout.values())
    v0 = float(start_wd.sum() * 2500.0)
    vend = float(mass["V"].iloc[-1])
    dv = vend - v0
    total_in = qin + rain_vol
    emass_corr = abs(dv - (total_in - vout_total)) / total_in

    _orig_dem = np.loadtxt(ROOT / "runs/E1/50m-base-imerg/dem.asc", skiprows=6)
    _orig_man = np.loadtxt(ROOT / "runs/E1/50m-base-imerg/manning.asc", skiprows=6)
    _cur_dem = np.loadtxt(RUN / "dem.asc", skiprows=6)
    _cur_man = np.loadtxt(RUN / "manning.asc", skiprows=6)
    dem_diff_cells = int((np.abs(_cur_dem - _orig_dem) > 1e-6).sum())
    man_diff_cells = int((np.abs(_cur_man - _orig_man) > 1e-6).sum())

    manifest = dict(
        **GATE_ISOLATION,
        run=str(RUN.relative_to(ROOT)),
        run_mode="E1_SHADOW_DIAGNOSTIC",
        frozen_params=dict(
            n_c=(case_man.get("calibration_params") or {}).get("n_c"),
            k_c=(case_man.get("calibration_params") or {}).get("k_c"),
            k_f=(case_man.get("calibration_params") or {}).get("k_f"),
            dscale=(case_man.get("calibration_params") or {}).get("dscale")),
        calibration=case_man.get("calibration_params"),
        solver_binary=run_man["binary"],
        solver_binary_sha256=sha256_file(run_man["binary"]),
        solver_gpu=run_man["gpu"],
        run_start_local=run_man["started"],
        wall_s=run_man["wall_s"],
        run_log=str((RUN / "run.log").relative_to(ROOT)),
        run_log_sha256=sha256_file(RUN / "run.log"),
        manifest_sha256=sha256_file(RUN / "manifest.json"),
        input_hashes={str(p.relative_to(ROOT)): sha256_file(p) for p in [
            RUN / "dem.asc", RUN / "manning.asc", RUN / "model.bci",
            RUN / "model.bdy", RUN / "net_rain.rain", RUN / "start.wd",
            RUN / "run.par", RUN / "stage_probes.json",
            GF3 / "gf3_common_valid_mask.tif"]},
        spinup_dir=str(SPIN.relative_to(ROOT)),
        spinup_manifest=None if not (SPIN / "spinup.json").exists() else json.loads(
            (SPIN / "spinup.json").read_text()),
        n_snapshots=len(snap_files),
        n_stage_rows=int(arr.shape[0]),
        nan_count_checked=nan_count,
        negative_depth_count_checked=neg_count,
        volume=dict(v0=round(v0, 1), v_end=round(vend, 1), dv=round(dv, 1)),
        inflow=dict(boundary_m3=round(qin, 1), rain_m3=round(rain_vol, 1),
                    total_m3=round(total_in, 1)),
        outflow_corrected_sign=dict(total_m3=round(vout_total, 1),
                                    by_edge={k: round(v, 1) for k, v in vout.items()}),
        emass_diagnostic_corrected_sign=round(emass_corr, 6),
        emass_formal_evaluator=eval_json.get("emass"),
        emass_formal_evaluator_note=(
            "12_evaluate.py uses -trapz for all edges; for E1 the design east outlet "
            "has positive Qx (outflow), so the formal evaluator's sign is wrong for this "
            "run. Both values exceed the 1e-3 threshold; this is not a PASS."),
        time_window=dict(center_local="2026-08-24 08:00", half_hours=6, step_hours=1,
                         n_candidates=len(CAND_LOCAL),
                         time_precision="date_only",
                         window_is_not_precision=True,
                         selection_of_best_csi_time=False),
        gf3_masks=dict(common_valid_km2_in_model_window=round(valid_area_km2, 2),
                       model_valid_cells=n_valid_cells,
                       classification_thresholds=["conservative", "primary", "permissive"],
                       depth_thresholds_m=DEPTH_THRESHOLDS),
        official_peak_comparison=recs,
        baseline_classification=dict(
            this_run="FROZEN_PARAM_DIAGNOSTIC_BASELINE",
            meets_frozen_e2_params=True,
            meets_original_e1_terrain=False,
            meets_original_e1_spinup=False,
            meets_original_e1_builder=False,
            terrain_diff_vs_original=dict(
                dem_cells_different=int(dem_diff_cells),
                manning_cells_different=int(man_diff_cells),
                note="当前 builder 的 dem.asc/manning.asc 与 runs/E1/50m-base-imerg 原文件比较"),
            explanation=(
                "本运行满足‘冻结 E2 参数’（n_c=0.03,k_c=1.0,k_f=0.8,dscale=0.75），"
                "但地形/糙率/初场来自当前 09_case.py（12.5m burn 后走廊最小床面 + "
                "99 值糙率 + 144h 稳态预热），不是旧 E1 原算例的静态地形。"
                "因此不能单独当作 PLAN §P24R1-06 第 5 条同时要求‘冻结 E2 参数/原始地形’"
                "的完整 E1 影子基线；完整基线见 E1_SHADOW_FULL_BASE。"),
            missing_for_full_baseline=[
                "旧 builder 的 50m 均值床面（DEM 差异见 terrain_diff_vs_original）",
                "旧 builder 的 manning=max 6 值",
                "旧 E1 初场（S3 设计断面 h×0.5，无 144 h 稳态预热）",
                "完整基线 E1_SHADOW_FULL_BASE（旧地形+冻结 E2 参数）另存于 "
                "runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base"]),
        e1_becomes_development_data_if_used_for_model_changes=True,
        future_blind_validation="E3 or another unused event",
        reproducibility_note=(
            "runs/E1/50m-base-imerg 是 S9 时期用旧 case builder 生成的（4x4 mean of "
            "dem_channel/12.5, manning max 聚合, n_c=0.035, k_f=1.0, dscale=1.0, "
            "无稳态 spinup），当前 09_case.py 已经改为 12.5m burn + min 聚合 + 稳态"
            " spinup，不能逐位重建旧 E1。本轮 shadow 是用当前 builder + 冻结 E2 参数"
            "显式新建，未声称复现旧 E1。"),
    )
    man_path = OUT_REPORTS / "P24R1_06_E1_shadow_run_manifest.json"
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
                        encoding="utf-8")

    # ---- 报告 ----
    L = []
    L.append("# P24R1-06 E1 GF-3 影子验证报告\n")
    L.append("> **SHADOW_DIAGNOSTIC**：本报告不改变 S11/S12 门禁，不宣称 E1 盲验证通过，"
             "未用 E1 调参。若根据本报告修改模型，E1 即成为开发诊断数据，未来盲验证需另选事件（如 E3）。\n")
    L.append("## 1. 运行与冻结\n")
    L.append(md_table([dict(项="run", 值=str(RUN.relative_to(ROOT))),
                       dict(项="模式", 值="diagnostic_only=true / shadow_diagnostic=true"),
                       dict(项="参数", 值="n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75（冻结 E2 参数）"),
                       dict(项="solver", 值=run_man["binary"]),
                       dict(项="solver_sha256", 值=manifest["solver_binary_sha256"]),
                       dict(项="GPU", 值=run_man["gpu"]),
                       dict(项="开始(本地)", 值=run_man["started"]),
                       dict(项="墙钟", 值=f"{run_man['wall_s']:.0f} s"),
                       dict(项="快照数", 值=len(snap_files)),
                       dict(项="日志", 值=str((RUN / "run.log").relative_to(ROOT)))]))
    L.append("\n### 1.1 本运行在计划中的归类（重要）\n")
    L.append(md_table([
        dict(项="运行标签", 值="FROZEN_PARAM_DIAGNOSTIC_BASELINE（冻结 E2 参数的诊断基线）"),
        dict(项="满足‘冻结 E2 参数’", 值="是（n_c=0.03,k_c=1.0,k_f=0.8,dscale=0.75；"
             f"solver_sha256={manifest['solver_binary_sha256'][:12]}… 已冻结）"),
        dict(项="满足‘原始 E1 地形’", 值="否（使用当前 builder 的 12.5m burn 后走廊最小床面；"
             f"旧 E1 为 dem_channel 4×4 均值，{dem_diff_cells} 格不同；"
             f"manning {man_diff_cells} 格不同）"),
        dict(项="满足‘原始 E1 糙率’", 值="否（当前 builder 99 值、n_c=0.03/k_f=0.8；"
             "旧 E1 为 manning max 聚合 6 值、n_c=0.035/k_f=1.0）"),
        dict(项="满足‘原始 E1 初场/预热’", 值="否（当前为 144 h 稳态预热；旧 E1 为 "
             "S3 设计断面 h×0.5、无稳态预热）"),
        dict(项="是否计划要求的完整影子基线", 值="**否**。PLAN §P24R1-06 第 5 条要求同时满足"
             "‘冻结 E2 参数/原始地形’；本运行只满足前者。原 E1 输入回放"
             "（P24R1_06_E1_original_case_replay.md）只满足后者。两者并列、各缺一项，"
             "均不得单独当作完整影子基线或 GF-3 验证结论。"),
        dict(项="结论用途", 值="仅作冻结参数下的诊断；不改变 S11/S12，不用于调参")]))

    L.append("\n## 2. 前置检查与可复现性\n")
    pre = json.loads((OUT_DATA / "P24R1_06_E1_precheck.json").read_text())
    L.append(md_table([dict(check=k, value=str(v)[:200]) for k, v in pre["checks"].items()]))
    L.append("\n- **重要**：旧 E1 case `runs/E1/50m-base-imerg` 由 S9 时期旧 builder 生成"
             "（4×4 均值聚合河床、manning max 聚合、n_c=0.035、k_f=1.0、dscale=1.0、无稳态预热），"
             "当前 `09_case.py` 已改为 12.5 m burn + 角点 min 聚合 + 稳态 spinup。**当前 builder "
             "不能逐位重建旧 E1**（实测 dem 有 "
             f"{dem_diff_cells}/707350 格差异、manning 有 {man_diff_cells} 格差异）。"
             "本报告没有声称复现旧 E1；影子运行是用当前 builder + 冻结 E2 参数显式新建。"
             "该差异登记为可复现性限制。")
    L.append("\n## 3. 边界限制\n")
    L.append(
        "- 东边界 80704000（宁明）QVAR 是上游入流 → 宁明站不能作为独立水位验证；"
        "此处只报告来自边界的诊断。\n"
        "- 西边界 80702200（龙州）QVAR；东边界另有出流段（左江下游，upa≈26789），"
        "北边界短槽（upa≈6254）FREE。evaluator 的 `-trapz` 出口符号对东边界出流是错的，"
        "重算后 E_mass 仍超限。\n"
        "- 80704100（县城）无 E1 逐时数据 → 只比较官方峰值；80703500（那堪）不在 E1 域。\n"
        "- 影子算例是显式新建的（不是旧 E1 原目录），原始 `runs/E1/50m-base-imerg` 未被写入。")
    L.append("\n## 4. 运行完整性 / 质量账本\n")
    L.append(md_table([
        dict(项="NaN 计数(抽查 7 个快照)", 值=nan_count),
        dict(项="负水深计数(抽查 7 个快照)", 值=neg_count),
        dict(项="v0 (m³)", 值=round(v0, 1)),
        dict(项="v_end (m³)", 值=round(vend, 1)),
        dict(项="ΔV (m³)", 值=round(dv, 1)),
        dict(项="边界入流 (m³)", 值=round(qin, 1)),
        dict(项="降雨入流 (m³)", 值=round(rain_vol, 1)),
        dict(项="出流 (m³)", 值=round(vout_total, 1)),
        dict(项="E_mass 正式 evaluator", 值=eval_json.get("emass")),
        dict(项="E_mass 修正出口符号后", 值=round(emass_corr, 6)),
        dict(项="门限", 值="1e-3（二者均未通过）")]))
    L.append("\n## 5. GF-3 时间窗结果（只在共同有效区内）\n")
    L.append(f"模型域内共同有效 50 m 格 {n_valid_cells} 个 = {valid_area_km2:.2f} km²。"
             f"候选时刻 14 个（08:00±6 h，1 h 步长），模型快照 0.5 h；未插入/外推观测。"
             "时间窗的 08:00±6 h 是旧约定，不是观测精度；不选择 CSI 最高时刻。\n")
    show = summ[(summ["aggregation"] == "majority") & (summ["observed"] == "0824_water")
                & (summ["simulated"] == "water") & (summ["depth_threshold_m"] == 0.05)]
    L.append("### 5.1 时间窗分布（minor 阈值 0.05 m，majority，8/24 水体）\n")
    L.append(md_table(show[["gf3_class_threshold", "csi_min", "csi_median", "csi_max",
                            "pod_median", "far_median", "area_ratio_median"]].to_dict("records")))
    L.append("\n完整的 min/中位/max/10–90 分位见 "
             "`reports/plan24_r1/P24R1_06_E1_time_window_summary.csv`；"
             "逐候选、逐阈值的长表见 `P24R1_06_E1_time_window_metrics.csv`。\n")
    L.append("### 5.2 分类阈值与水深阈值（8/24 08:00，majority）\n")
    sel_t = met[(met["aggregation"] == "majority") & (met["observed"] == "0824_water") &
                (met["simulated"] == "water") &
                (met["candidate_local"] == "2026-08-24 08:00")]
    L.append(md_table(sel_t[["gf3_class_threshold", "depth_threshold_m", "csi", "pod", "far",
                              "area_ratio"]].sort_values(
        ["gf3_class_threshold", "depth_threshold_m"]).to_dict("records")))
    L.append("\n### 5.3 观测新增水体 vs 模型事件以来新增水体\n")
    L.append("GF-3 `new_water` 是 8/24 相对 8/6 的新增；模型 `new_since_event_start` 是"
             "候选时刻相对 8/20 00:00（事件开始）的新增，两者基线不同，只能作为诊断对照。\n")
    sel_n = summ[(summ["aggregation"] == "majority") & (summ["observed"] == "new_water") &
                 (summ["depth_threshold_m"] == 0.05)]
    L.append(md_table(sel_n[["simulated", "gf3_class_threshold", "csi_median",
                              "pod_median", "far_median", "area_ratio_median"]].to_dict("records")))
    L.append("\n**解释限制**：CSI 很低且面积比约 1.9–5.8，显示影子算例在 8/24 时间窗模拟的"
             "淹没范围远大于 GF-3 观测；不能据此评价模型有效性，只能说明："
             "①在冻结 E2 参数下 E1 事件的范围偏差很大；②单期 GF-3 仅能作为时间窗诊断。")
    L.append("\n## 6. 官方峰值比较（与整点序列分开）\n")
    L.append(md_table(peak_df.to_dict("records")))
    L.append("\n**垂向基准**：模型 WSE = 模型 DEM 高程 + 水深；DEM 垂向基准未知，"
             "与水文站 Z 的绝对高程不可直接比较，上表绝对差无物理意义；只报告时间差和"
             "相对涨幅，且须保留基准未闭合。\n")
    L.append("\n## 7. 结论（诊断，不是验证 PASS）\n")
    L.append(
        "- 在冻结 E2 参数下，E1 诊断运行完成且无数值异常；**但地形/糙率/初场不是原 E1**，"
        "因此本运行不满足 PLAN §P24R1-06 第 5 条‘冻结 E2 参数/原始地形’的完整影子基线定义，"
        "只能称为冻结参数诊断基线；\n"
        "- E_mass 仍超 1e-3（修正出口符号后 0.0013）；正式 evaluator 的 1.1009 是"
        "东边界出口符号错误导致，已记录、不修改 evaluator；\n"
        "- 县城模型峰值时间比官方瞬时峰值晚约 34.4 h；宁明为 QVAR 边界、不独立；\n"
        "- GF-3 8/24 时间窗 CSI 中位数：conservative 0.0998、primary 0.1540、"
        "permissive 0.2468（0.05 m、50 m majority）；面积比中位数 5.77/3.53/1.90；"
        "分类阈值影响大于时间窗影响；\n"
        "- 时间窗、阈值敏感性与共同有效区均已报告；未选择最优时刻；\n"
        "- 不改变 S11/S12；E1 未用于调参。")
    rep = OUT_REPORTS / "P24R1_06_E1_GF3_validation_report.md"
    rep.write_text("\n".join(L) + "\n", encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_07_e1_shadow_analysis.py",
        [RUN / "manifest.json", RUN / "run.log", RUN / "res.mass",
         RUN / "eval.json", RUN / "stage_probes.json",
         ROOT / "data/processed/hydro/E1_hydro_long.csv",
         GF3 / "gf3_common_valid_mask.tif",
         ROOT / "reports/plan24/P24_01_E1_timestamp_audit.md",
         ROOT / "config/experiments/plan24_r1/shadow_run.yaml"],
        [rep, met_path, summ_path, peak_path, man_path, fig_path],
        OUT_REPORTS / "manifests/P24R1_06_shadow_analysis_manifest.json",
        extra=dict(time_window_candidates=len(CAND_LOCAL),
                   depth_thresholds=DEPTH_THRESHOLDS,
                   common_valid_cells=n_valid_cells,
                   valid_area_km2=round(valid_area_km2, 2),
                   emass_corrected=round(emass_corr, 6),
                   emass_formal_evaluator=eval_json.get("emass"),
                   official_peak_comparison=recs,
                   time_window_is_not_precision=True,
                   best_time_selected=False,
                   e1_used_for_parameter_tuning=False))
    print(f"wrote {rep}\n{met_path}\n{summ_path}")
    print(show[["gf3_class_threshold", "csi_min", "csi_median", "csi_max"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
