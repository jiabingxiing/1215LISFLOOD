#!/usr/bin/env python3
"""P24R1-06 补充：同时满足“冻结 E2 参数 + 原始 E1 地形/糙率”的 E1 影子基线构建与诊断。

PLAN §P24R1-06 第 5 条要求“原始 E2 冻结参数/原始地形的 E1 shadow baseline”。
此前两次运行各缺一项：
  * E1_SHADOW_BASELINE：冻结 E2 参数 + 当前 builder 地形/糙率/144h 预热；
  * E1_SHADOW_ORIGINAL_INPUT_QOUTPUT：原始 E1 静态输入，但参数是旧参数（n_c=0.035、
    k_f=1.0、dscale=1.0），无稳态预热。

本脚本用**旧 builder 的聚合规则**（DEM=12.5m dem_channel 的 4×4 均值；manning=12.5m
manning 的 4×4 最大值）叠加**冻结 E2 参数**（n_c=0.03、k_c=1.0、k_f=0.8、
dscale=0.75），保持原始 E1 边界/降雨/初场与原始裁剪（658 列），构建
`runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base` 并运行。

注意：初始条件沿用原 E1 的 `start.wd`（S3 设计断面深度×0.5、无 144 h 稳态预热），
因为“原始地形”包含原始初场；144 h 稳态预热是当前 builder 的新增步骤，不是冻结 E2
率定参数。该选择写入 manifest，若需要“原始地形 + 冻结参数 + 稳态预热”，可另跑对照。

输出：
  runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base/（case + 运行输出）
  reports/plan24_r1/P24R1_06_E1_{tag}.md
  reports/plan24_r1/P24R1_06_E1_{tag}_time_window_metrics.csv
  reports/plan24_r1/P24R1_06_E1_{tag}_time_window_summary.csv
  reports/plan24_r1/P24R1_06_E1_{tag}_manifest.json
  reports/plan24_r1/manifests/P24R1_06_{tag}_manifest.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    GATE_ISOLATION, OUT_CONFIG, OUT_DATA, OUT_DERIVED, OUT_REPORTS, md_table,
    sha256_file, write_manifest,
)
from lfp.diagnostics.plan24_r1.gf3_temporal_uncertainty import (  # noqa: E402
    confusion_metrics, map_masks_to_model_grid, snapshot_times,
)
from lfp.metrics import (  # noqa: E402
    cumulative_inflow, read_asc_plain, read_bdy, read_mass,
)

ORIG = ROOT / "runs/E1/50m-base-imerg"
SHADOW = ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base"
RUN = ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base"
SPIN_SRC = ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/E1_SHADOW_BASELINE-spin"
CH = ROOT / "data/processed/channel"
TERR = ROOT / "data/processed/terrain"
ROUGH = ROOT / "data/processed/roughness"
GF3 = OUT_DERIVED / "gf3"
SOLVER = ROOT / "models/lisflood-fp-8.3/build/lisflood"
MODEL_START = datetime(2026, 8, 18, 0, 0)
EVENT_START = datetime(2026, 8, 20, 0, 0)
DIMS = dict(xll=695514.84, ytop=2485147.62, res=50.0, ny=1075, nx=658)
TARGET_X0, TARGET_YTOP, TARGET_RES = 697290.0, 2477100.0, 30.0
CANDIDATES = [datetime(2026, 8, 24, 8, 0) + timedelta(hours=k)
              for k in range(-6, 7)]
DEPTH_THRESHOLDS = [0.05, 0.10, 0.15, 0.30]
CLASSES = ("conservative", "primary", "permissive")
N_C, K_C, K_F, DSCALE = 0.03, 1.0, 0.8, 0.75


def write_asc(path: Path, arr: np.ndarray, ncols: int, nrows: int, nodata=-9999.0,
              precision: int = 3) -> None:
    """ESRI ASCII（与 lfp/io.write_asc 同口径：xllcorner/yllcorner/cellsize）。"""
    xll = DIMS["xll"]
    yll = DIMS["ytop"] - DIMS["ny"] * DIMS["res"]
    with open(path, "w", encoding="ascii") as fh:
        fh.write(f"ncols         {ncols}\n")
        fh.write(f"nrows         {nrows}\n")
        fh.write(f"xllcorner     {xll:.3f}\n")
        fh.write(f"yllcorner     {yll:.3f}\n")
        fh.write(f"cellsize      {DIMS['res']:.2f}\n")
        fh.write(f"NODATA_value  {nodata:.2f}\n")
        for row in arr:
            fh.write(" ".join(f"{v:.{precision}f}" for v in row) + "\n")


def build_case() -> dict:
    if (RUN / "res.mass").exists():
        print("已有 res.mass，拒绝覆盖:", RUN)
        return dict(built=False, reason="res.mass exists")
    if RUN.exists():
        shutil.rmtree(RUN)
    RUN.mkdir(parents=True, exist_ok=True)

    f = 4
    dem_s = rasterio.open(TERR / "dem_smooth.tif").read(1).astype(np.float32)
    bed = rasterio.open(CH / "dem_channel_12.5.tif").read(1).astype(np.float32)
    ch = rasterio.open(CH / "channel_mask_12.5.tif").read(1) > 0
    fp = rasterio.open(ROUGH / "manning_floodplain_12.5.tif").read(1).astype(np.float32)
    ny12, nx12 = dem_s.shape[0] // f, dem_s.shape[1] // f
    # 冻结 dscale 的 12.5 m 床面（旧 builder 的 DEM 聚合是 dem_channel 的均值；
    # 冻结 E2 参数下把 burn 缩放 0.75 后再聚合）
    burn12 = np.clip(dem_s - bed, 0.0, None) * DSCALE
    bed12 = dem_s - burn12
    dem50 = bed12[:ny12 * f, :nx12 * f].reshape(ny12, f, nx12, f).mean(axis=(1, 3))
    # 冻结 E2 参数在 12.5 m 施加，旧 builder 的 manning 聚合是 max
    man12 = np.where(ch, N_C * K_C, fp * K_F).astype(np.float32)
    man50 = man12[:ny12 * f, :nx12 * f].reshape(ny12, f, nx12, f).max(axis=(1, 3))
    nx = DIMS["nx"]
    dem50 = dem50[:, :nx].astype(np.float32)
    man50 = man50[:, :nx].astype(np.float32)

    write_asc(RUN / "dem.asc", dem50, nx, DIMS["ny"], precision=2)
    write_asc(RUN / "manning.asc", man50, nx, DIMS["ny"], precision=3)
    # 原始 E1 初场、边界、降雨原样复制（不改变边界/强迫）
    for fname in ("start.wd", "model.bci", "model.bdy", "net_rain.rain",
                  "stage.stage", "manifest.json"):
        src = ORIG / fname
        if src.exists():
            shutil.copy2(src, RUN / fname)
    # 评估探针：用 shadow baseline 的 5×5 县城窗口（只影响 stage 输出，不影响水力）
    if (SHADOW / "stage_probes.json").exists():
        shutil.copy2(SHADOW / "stage_probes.json", RUN / "stage_probes.json")
        if (SHADOW / "stage.stage").exists():
            shutil.copy2(SHADOW / "stage.stage", RUN / "stage.stage")
    # run.par：原 E1 参数 + qoutput
    rp = (ORIG / "run.par").read_text()
    if "qoutput" not in rp:
        rp = rp.rstrip("\n") + "\nqoutput\n"
    (RUN / "run.par").write_text(rp, encoding="ascii")
    meta = dict(
        event="E1", built_by="scripts/plan24_r1/24r1_08b_e1_full_baseline.py",
        terrain_aggregation="旧 builder：DEM=12.5m dem_channel 均值（dscale=0.75 施加后）",
        manning_aggregation="旧 builder：12.5m manning max（n_c=0.03,k_c=1.0,k_f=0.8）",
        dem_source="dem_smooth - 0.75*clip(dem_smooth-dem_channel,0,None)；4x4 均值",
        manning_source="where(channel_mask_12.5, 0.03, manning_floodplain*0.8)；4x4 max",
        params=dict(n_c=N_C, k_c=K_C, k_f=K_F, dscale=DSCALE),
        initial_condition="原始 E1 start.wd（S3 设计断面深度×0.5，无 144h 稳态预热）",
        boundary="原始 E1 model.bci/model.bdy（东边界设计出口）",
        rainfall="原始 E1 net_rain.rain",
        qoutput_added=True,
        stage_probes_from="E1_SHADOW_BASELINE/base/stage_probes.json（仅评估探针）",
        grid=dict(ny=DIMS["ny"], nx=nx),
    )
    (RUN / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    # 记录输入差异
    orig_dem = np.loadtxt(ORIG / "dem.asc", skiprows=6)
    orig_man = np.loadtxt(ORIG / "manning.asc", skiprows=6)
    meta["diff_vs_original"] = dict(
        dem_cells_different=int((np.abs(dem50 - orig_dem) > 1e-6).sum()),
        manning_cells_different=int((np.abs(man50 - orig_man) > 1e-6).sum()),
        dem_max_abs_diff=round(float(np.nanmax(np.abs(dem50 - orig_dem))), 4),
        manning_max_abs_diff=round(float(np.nanmax(np.abs(man50 - orig_man))), 4),
    )
    (RUN / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    return dict(built=True, meta=meta)


def run_case(gpu: int = 2) -> dict:
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu))
    log = RUN / "run.log"
    import time
    t0 = time.time()
    with open(log, "w") as fh:
        rc = subprocess.call([str(SOLVER), "-v", "run.par"], cwd=RUN, env=env,
                             stdout=fh, stderr=subprocess.STDOUT)
    wall = time.time() - t0
    man = dict(binary=str(SOLVER), gpu=gpu, wall_s=wall, returncode=rc,
               started=time.strftime("%Y-%m-%dT%H:%M:%S"),
               argv=[str(SOLVER), "-v", "run.par"])
    (RUN / "run_manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    print("run rc", rc, "wall", round(wall, 1))
    return man


def main() -> int:
    global RUN
    tag = "full_baseline"
    if "--tag" in sys.argv:
        tag = sys.argv[sys.argv.index("--tag") + 1]
    if "--run-dir" in sys.argv:
        RUN = Path(sys.argv[sys.argv.index("--run-dir") + 1]).resolve()
    if "--build-only" in sys.argv:
        print(build_case())
        return 0
    if "--analyze-only" not in sys.argv:
        b = build_case()
        if not b.get("built", False) and not (RUN / "res.mass").exists():
            print(b)
            return 2
        if b.get("built", False):
            run_case(gpu=2)
    if not (RUN / "res.mass").exists():
        print("缺 res.mass；先构建并运行")
        return 2

    times = snapshot_times(RUN / "run.log")
    run_man = json.loads((RUN / "run_manifest.json").read_text())
    case_man = json.loads((RUN / "manifest.json").read_text())
    dem = np.loadtxt(RUN / "dem.asc", skiprows=6)

    # 完整性
    nan_total = neg_total = 0
    max_depth = 0.0
    max_pos = None
    for i in (0, 100, 200, 300, len(times) - 1):
        a = np.loadtxt(RUN / f"res-{i:04d}.wd", skiprows=6)
        nan_total += int(np.isnan(a).sum())
        neg_total += int((a < -1e-3).sum())
        if float(a.max()) > max_depth:
            max_depth = float(a.max())
            max_pos = (i, tuple(int(x) for x in np.unravel_index(a.argmax(), a.shape)))

    # 质量账本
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

    # 县城探针（沿用 shadow 的窗口）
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

    # GF-3 时间窗
    xmin, ymax = DIMS["xll"], DIMS["ytop"]
    xmax = xmin + DIMS["nx"] * DIMS["res"]
    ymin = ymax - DIMS["ny"] * DIMS["res"]
    cols_t = np.arange(0, 2643)
    rows_t = np.arange(0, 2923)
    xc = TARGET_X0 + (cols_t + 0.5) * TARGET_RES
    yc = TARGET_YTOP - (rows_t + 0.5) * TARGET_RES
    cols_t = cols_t[(xc >= xmin) & (xc < xmax)]
    rows_t = rows_t[(yc >= ymin) & (yc < ymax)]
    xc = TARGET_X0 + (cols_t + 0.5) * TARGET_RES
    yc = TARGET_YTOP - (rows_t + 0.5) * TARGET_RES
    cc = np.floor((xc - xmin) / DIMS["res"]).astype(int)
    rr = np.floor((ymax - yc) / DIMS["res"]).astype(int)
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
    met_path = OUT_REPORTS / f"P24R1_06_E1_{tag}_time_window_metrics.csv"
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
    summ_path = OUT_REPORTS / f"P24R1_06_E1_{tag}_time_window_summary.csv"
    summ.to_csv(summ_path, index=False, encoding="utf-8-sig")
    sel = summ[(summ["aggregation"] == "majority") & (summ["observed"] == "0824_water")
               & (summ["simulated"] == "water") & (summ["depth_threshold_m"] == 0.05)]

    spinup_dir = None
    if case_man.get("spinup_dir"):
        spinup_dir = (ROOT / case_man["spinup_dir"]).resolve()
    spinup_used = spinup_dir is not None
    run_label = ("FROZEN_E2_PARAMS_PLUS_ORIGINAL_TERRAIN_SPINUP_BASELINE"
                 if spinup_used else
                 "FROZEN_E2_PARAMS_PLUS_ORIGINAL_TERRAIN_BASELINE")
    manifest = dict(
        **GATE_ISOLATION,
        run=str(RUN.relative_to(ROOT)),
        run_mode=f"E1_SHADOW_{tag.upper()}_DIAGNOSTIC",
        baseline_classification=dict(
            this_run=run_label,
            meets_frozen_e2_params=True,
            meets_original_e1_terrain=True,
            meets_original_e1_spinup=not spinup_used,
            meets_original_e1_builder_aggregation=True,
            spinup_used=bool(spinup_used),
            spinup_dir=(str(spinup_dir.relative_to(ROOT)) if spinup_used else None),
            explanation=(
                "本运行用旧 builder 的聚合规则（DEM=12.5m dem_channel 均值；manning=12.5m "
                "manning max）叠加冻结 E2 参数（n_c=0.03,k_c=1.0,k_f=0.8,dscale=0.75），"
                "并沿用原始 E1 边界/降雨"
                + ("；初场为 144 h 恒定低流量稳态预热末态（非原始 start.wd）。" if spinup_used
                   else "；初场为原始 start.wd（无 144 h 稳态预热）。")
                + "两者都满足 PLAN §P24R1-06 第 5 条‘原始 E2 冻结参数/原始地形’的几何与"
                "参数条件；差异仅在初场。仍为 SHADOW_DIAGNOSTIC，不改变 S11/S12，不用于调参。"),
            note=("与 E1_SHADOW_BASELINE 的差异 = 地形/糙率/初场的旧 builder 口径；"
                  "与 E1_SHADOW_ORIGINAL_INPUT_QOUTPUT 的差异 = 冻结 E2 参数 "
                  "n_c/k_f/dscale；参数/边界/降雨其余冻结。")),
        original_static_inputs=dict(
            dem_from="data/processed/terrain/dem_smooth.tif + dem_channel_12.5.tif "
                     "（旧 builder 4x4 均值，dscale=0.75）",
            manning_from="data/processed/roughness/manning_floodplain_12.5.tif + "
                         "channel_mask_12.5.tif（旧 builder 4x4 max，n_c=0.03,k_f=0.8）",
            boundary="runs/E1/50m-base-imerg/model.bci/model.bdy",
            rainfall="runs/E1/50m-base-imerg/net_rain.rain",
            initial_condition=("稳态预热末态（144h 恒定低流量）" if spinup_used
                               else "runs/E1/50m-base-imerg/start.wd"),
            start_is_original=not spinup_used,
            no_144h_spinup=not spinup_used,
            why_no_spinup=(
                "本运行按当前 builder 流程加了 144 h 稳态预热（与 E2 一致），因此初场不是"
                "原始 E1 的 start.wd；’原始地形‘仅指地形/糙率。" if spinup_used else
                "‘原始地形’含原始初场；144h 稳态预热是当前 builder 新增步骤，"
                "不是冻结 E2 率定参数。若需含预热的对照另跑。")),
        diff_vs_original_case=case_man.get("diff_vs_original"),
        solver_binary=run_man["binary"],
        solver_binary_sha256=sha256_file(SOLVER),
        solver_gpu=run_man["gpu"],
        run_start_local=run_man["started"],
        wall_s=run_man["wall_s"],
        returncode=run_man["returncode"],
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
        county=dict(station="80704100", window_max_h_m=round(county_h, 2),
                    window_max_h_at_h=round(county_t / 3600.0, 2),
                    window_max_wse_m=round(county_wse, 2),
                    h_at_48h_m=round(h48, 2), rise_m=round(county_h - h48, 2),
                    official_peak_m=123.69,
                    official_peak_local="2026-08-25 07:30",
                    datum_note="DEM 垂向基准未知，绝对差不具物理意义"),
        gf3=dict(time_window_center_local="2026-08-24 08:00", half_hours=6,
                 step_hours=1, n_candidates=len(CANDIDATES),
                 time_precision="date_only", window_is_not_precision=True,
                 selection_of_best_csi_time=False,
                 common_valid_cells=int(valid_cells.sum()),
                 classification_thresholds=list(CLASSES),
                 depth_thresholds_m=DEPTH_THRESHOLDS),
        future_blind_validation="E3 or another unused event",
    )
    man_path = OUT_REPORTS / f"P24R1_06_E1_{tag}_manifest.json"
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
                        encoding="utf-8")

    L = ["# P24R1-06 补充：同时满足‘冻结 E2 参数 + 原始 E1 地形’的影子基线\n"]
    L.append("> **SHADOW_DIAGNOSTIC**。本文件是 PLAN §P24R1-06 第 5 条要求的 E1 shadow "
             "baseline 的补做：旧 builder 聚合地形/糙率 + 冻结 E2 参数 + 原始 E1 边界/"
             "降雨/初场。不改变 S11/S12，不用于调参。\n")
    L.append("## 1. 归类与设计\n")
    L.append(md_table([
        dict(项="运行标签", 值="FROZEN_E2_PARAMS_PLUS_ORIGINAL_TERRAIN_BASELINE"),
        dict(项="冻结 E2 参数", 值="n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75"),
        dict(项="原始地形口径", 值="旧 builder：DEM=12.5m dem_channel 的 4×4 均值"
             "（冻结 dscale 后）；manning=12.5m manning 的 4×4 max（n_c/k_f 在 12.5m 施加）"),
        dict(项="初始条件", 值=("稳态预热末态（144h 恒定低流量）" if spinup_dir is not None
             else "原始 E1 start.wd（S3 设计断面深度×0.5，无 144h 稳态预热）")),
        dict(项="边界/降雨", 值="原始 E1 model.bci / model.bdy / net_rain.rain 原样"),
        dict(项="裁剪", 值="658 列（原始 E1 东边界设计出口）"),
        dict(项="与原始算例差异", 值=str(case_man.get("diff_vs_original"))),
        dict(项="与 E1_SHADOW_BASELINE 差异", 值="地形/糙率/初场（旧 builder）；其余相同"),
        dict(项="与 E1_ORIGINAL_CASE_REPLAY 差异", 值="参数 n_c/k_f/dscale 改为冻结 E2 值；"
             "其余（原始地形/初场/边界）相同")]))
    if spinup_dir is not None:
        L.append("\n**本运行含 144 h 稳态预热**（与 E2 流程一致）；‘原始地形’指旧 builder 的"
                 "地形/糙率聚合，不含原始 0.5 m 初场。与不含预热的 E1_SHADOW_FULL_BASE "
                 "并列，用于检查初场影响。\n")
    else:
        L.append("\n**为什么不做 144 h 稳态预热**：‘原始地形’包含原始 E1 的初场；144 h 稳态预热是"
                 "当前 builder 为 E2 新增的步骤，不是冻结 E2 率定参数。保留原始初场使本运行相对"
                 "原始算例只改变参数（n_c/k_f/dscale）；若需要“原始地形+冻结参数+预热”的对照，"
                 "可另跑，本报告未做。\n")
    L.append("\n## 2. 运行与完整性\n")
    L.append(md_table([
        dict(项="solver / sha256", 值=f"{run_man['binary']} / {manifest['solver_binary_sha256'][:16]}…"),
        dict(项="GPU / 墙钟", 值=f"{run_man['gpu']} / {run_man['wall_s']:.0f} s"),
        dict(项="开始(本地)", 值=run_man["started"]),
        dict(项="快照数 / 末时刻", 值=f"{len(times)} / {times[-1]/3600:.1f} h"),
        dict(项="NaN / 负水深（抽查 5 快照）", 值=f"{nan_total} / {neg_total}"),
        dict(项="最大水深", 值=f"{max_depth:.2f} m @ {max_pos}")]))
    L.append("\n## 3. 质量账本\n")
    L.append(md_table([
        dict(项="v0 / v_end / ΔV (m³)", 值=f"{v0:.1f} / {vend:.1f} / {dv:.1f}"),
        dict(项="边界入流 / 降雨 (m³)", 值=f"{qin:.1f} / {rain_vol:.1f}"),
        dict(项="出流按边 (m³)", 值=str({k: round(v, 1) for k, v in vout.items()})),
        dict(项="E_mass（修正出口符号）", 值=round(emass_corr, 6)),
        dict(项="门限", 值="1e-3 → " + ("PASS" if emass_corr <= 1e-3 else "未通过"))]))
    L.append("\n## 4. 县城与上游边界\n")
    L.append(md_table([
        dict(项="县城 5×5 最大水深 / 时刻", 值=f"{county_h:.2f} m @ {county_t/3600:.1f} h"),
        dict(项="对应模型 WSE", 值=f"{county_wse:.2f} m（DEM 垂向基准未知）"),
        dict(项="48 h 水深 / 模型涨幅", 值=f"{h48:.2f} m / {county_h-h48:.2f} m"),
        dict(项="官方瞬时峰值", 值="123.69 m @ 2026-08-25 07:30")]))
    L.append("\n## 5. GF-3 时间窗（majority，0.05 m）\n")
    L.append(f"共同有效 50 m 格 {int(valid_cells.sum())}；13 个候选时刻；不选择 CSI 最高时刻。\n")
    L.append(md_table(sel[["gf3_class_threshold", "csi_min", "csi_median", "csi_max",
                           "pod_median", "far_median", "area_ratio_median"]]
                      .to_dict("records")))
    L.append("\n完整长表/汇总见 `P24R1_06_E1_full_baseline_time_window_{metrics,summary}.csv`。\n")
    L.append("## 6. 结论\n")
    L.append("- 本运行同时满足‘冻结 E2 参数’与‘原始 E1 地形/糙率/初场（旧 builder 聚合）’，"
             "是 PLAN §P24R1-06 第 5 条定义的 E1 shadow baseline。")
    L.append("- 但它仍是 SHADOW_DIAGNOSTIC；E1 不能作为未来盲验证，不用于调参；"
             "若据此修改模型，E1 成为开发诊断数据，未来盲测需 E3 等未用事件。")
    L.append("- 与另两次运行的关系：`E1_SHADOW_BASELINE` 缺原始地形/糙率/初场；"
             "`E1_ORIGINAL_CASE_REPLAY` 缺冻结 E2 参数；本运行补齐参数与地形两项"
             + ("（并加了 144h 稳态预热，初场不是原始 start.wd）。" if spinup_used
                else "（保留原始初场，无 144h 稳态预热）。"))
    L.append("- 无论哪一个运行，都不改变 S11 FAIL / S12 LOCKED。")
    out_md = OUT_REPORTS / f"P24R1_06_E1_{tag}.md"
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_08b_e1_full_baseline.py",
        [ORIG / "dem.asc", ORIG / "manning.asc", ORIG / "start.wd",
         ORIG / "model.bci", ORIG / "model.bdy", ORIG / "net_rain.rain",
         ORIG / "run.par", TERR / "dem_smooth.tif", CH / "dem_channel_12.5.tif",
         CH / "channel_mask_12.5.tif", ROUGH / "manning_floodplain_12.5.tif",
         RUN / "dem.asc", RUN / "manning.asc", RUN / "run.log",
         RUN / "run_manifest.json", SHADOW / "stage_probes.json",
         GF3 / "gf3_common_valid_mask.tif"],
        [out_md, met_path, summ_path, man_path],
        OUT_REPORTS / f"manifests/P24R1_06_{tag}_manifest.json",
        extra=dict(
            run=str(RUN.relative_to(ROOT)),
            baseline_classification=manifest["baseline_classification"],
            diff_vs_original_case=case_man.get("diff_vs_original"),
            emass_corrected=round(emass_corr, 6),
            county_window_max_h_m=round(county_h, 2),
            county_window_max_wse_m=round(county_wse, 2),
            county_rise_m=round(county_h - h48, 2),
            gf3_summary=sel.to_dict("records"),
            time_window_is_not_precision=True,
            best_time_selected=False,
            e1_used_for_parameter_tuning=False,
            no_144h_spinup=(spinup_dir is None)))
    print("wrote", out_md)
    print(sel[["gf3_class_threshold", "csi_min", "csi_median", "csi_max",
               "area_ratio_median"]].to_string(index=False))
    print("emass", round(emass_corr, 6), "county h", round(county_h, 2),
          "t_h", round(county_t / 3600, 2), "wse", round(county_wse, 2),
          "h48", round(h48, 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
