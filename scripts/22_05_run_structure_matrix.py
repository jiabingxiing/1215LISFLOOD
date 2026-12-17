#!/usr/bin/env python3
"""PLAN22 E04/E05/E07：结构矩阵运行器。

职责：
1. 生成 E04 走廊几何变体（A/B/C）到 `data/interim/plan22/E04/`；
2. 调用 `scripts/09_case.py` 构建算例（支持 corridor/bed 覆盖、bed_agg、D 分段控制点）；
3. 检查空闲 GPU 后运行 LISFLOOD-FP，写 run 目录的 manifest/command/stdout/stderr/status；
4. 评估站点指标（NSE_rise/RMSE_rise/峰现时差）与（若有 qoutput）E_mass，写 eval_plan22.json。

所有结构试验在 P22-03 质量门未通过时标记 `diagnostic_only=true`，不得进入正式候选。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import yaml
from scipy.ndimage import binary_closing, binary_dilation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.channel import read_grwl_mask_on_grid  # noqa: E402
from lfp.geometry_audit import connectivity  # noqa: E402
from lfp.io import sha256, write_geotiff, write_json  # noqa: E402
from lfp.mass_balance import (boundary_flux_timeseries_fast,  # noqa: E402
                              mass_balance_summary)
from lfp.metrics import (evaluate_rise, gate_check, read_asc_plain,  # noqa: E402
                         read_stage, window_wet_max)

RES = 12.5
SOLVER = ROOT / "models/lisflood-fp-8.3/build/lisflood"
TZ = "Asia/Shanghai"
SPIN_H = 48.0


# --------------------------------------------------------------------------
# 1. E04 几何准备
# --------------------------------------------------------------------------
def prepare_e04(out_rel: str = "data/interim/plan22/E04") -> dict:
    out = ROOT / out_rel
    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        dem = ds.read(1).astype(np.float32)
        tr, crs = ds.transform, ds.crs
    with rasterio.open(ROOT / "data/processed/channel/dem_channel_12.5.tif") as ds:
        bed = ds.read(1).astype(np.float32)
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        cor = ds.read(1).astype(bool)
    with rasterio.open(ROOT / "data/processed/channel/centerline_12.5.tif") as ds:
        cl = ds.read(1).astype(bool)
    shape = dem.shape
    grwl = read_grwl_mask_on_grid(shape, tr) == 255

    # E04-A：基线复现
    a = out / "A"; a.mkdir(parents=True, exist_ok=True)
    write_geotiff(a / "corridor_12.5.tif", cor.astype(np.uint8), tr, crs, nodata=0, dtype="uint8")
    write_geotiff(a / "dem_channel_12.5.tif", bed, tr, crs, nodata=-9999, dtype="float32")
    write_json(a / "geometry.json", dict(
        variant="E04-A", unique_change="none（基线复现）",
        corridor_cells=int(cor.sum()),
        corridor_km2=round(float(cor.sum() * RES * RES / 1e6), 2),
        burn_Mm3=round(float(np.where(cor, dem - bed, 0).sum() * RES * RES / 1e6), 2),
        connectivity=dict(n_components=connectivity(cor)["n_components"],
                          largest=connectivity(cor)["largest"])))

    # E04-B：GRWL ∪ 中心线膨胀支撑 + 闭运算桥接；移除格恢复 DEM
    support = grwl | binary_dilation(cl, iterations=1)
    b_cor = binary_closing(cor & support, structure=np.ones((3, 3), dtype=bool),
                           iterations=1) & cor
    b_bed = np.where(b_cor, bed, dem).astype(np.float32)
    b = out / "B"; b.mkdir(parents=True, exist_ok=True)
    write_geotiff(b / "corridor_12.5.tif", b_cor.astype(np.uint8), tr, crs, nodata=0, dtype="uint8")
    write_geotiff(b / "dem_channel_12.5.tif", b_bed, tr, crs, nodata=-9999, dtype="float32")
    conn_b = connectivity(b_cor)
    write_json(b / "geometry.json", dict(
        variant="E04-B",
        unique_change="GRWL∪中心线膨胀1格支撑走廊 + 1 次闭运算桥接；移除格恢复 DEM",
        corridor_cells=int(b_cor.sum()),
        corridor_km2=round(float(b_cor.sum() * RES * RES / 1e6), 2),
        removed_vs_baseline_cells=int((cor & ~b_cor).sum()),
        burn_Mm3=round(float(np.where(b_cor, dem - b_bed, 0).sum() * RES * RES / 1e6), 2),
        connectivity=dict(n_components=conn_b["n_components"], largest=conn_b["largest"]),
        grwl_support_cells=int(grwl.sum()), centerline_dilation=1))

    # E04-C：12.5 m 掩膜/床面不变；50 m 聚合由 --bed-agg corridor_mean 控制
    c = out / "C"; c.mkdir(parents=True, exist_ok=True)
    write_geotiff(c / "corridor_12.5.tif", cor.astype(np.uint8), tr, crs, nodata=0, dtype="uint8")
    write_geotiff(c / "dem_channel_12.5.tif", bed, tr, crs, nodata=-9999, dtype="float32")
    write_json(c / "geometry.json", dict(
        variant="E04-C",
        unique_change="50 m 河槽格判定 corfrac>=0.25；河槽床面取走廊内 12.5 m 子格均值",
        corridor_cells=int(cor.sum()), bed_agg="corridor_mean", threshold=0.25))
    return dict(A=int(cor.sum()), B=int(b_cor.sum()),
                B_removed=int((cor & ~b_cor).sum()),
                B_components=conn_b["n_components"])


# --------------------------------------------------------------------------
# 1b. E05 分段河床准备（R2 宁明—县城段 D 缩放，端点平滑过渡）
# --------------------------------------------------------------------------
def _chainage_field(shape, tr):
    """沿 MERIT D8 主河（在妙起点）建立里程场（仅主河链附近有效）。"""
    from lfp.channel import D8_OFFSETS
    from lfp.geometry_audit import trace_main_chainage
    from scipy.ndimage import distance_transform_edt
    stats = json.loads((ROOT / "data/processed/channel/channel_stats_12.5.json").read_text())
    with rasterio.open("/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif") as ds:
        dirn, ntr = ds.read(1), ds.transform
    chain = trace_main_chainage(stats["station"]["80703400"]["native_start"],
                                dirn, ntr, tr, shape, max_km=280.0)
    ch_field = np.full(shape, np.nan, dtype=np.float32)
    # 每个主河链格赋里程；其余格取最近链格里程（仅用于近河段）
    for r, c, km in zip(chain["rows"], chain["cols"], chain["chainage_km"]):
        if np.isnan(ch_field[r, c]):
            ch_field[r, c] = km
    valid = np.isfinite(ch_field)
    _, ind = distance_transform_edt(~valid, return_indices=True)
    near = ch_field[ind[0], ind[1]]
    dist = distance_transform_edt(~valid) * RES
    near = np.where(dist <= 500.0, near, np.nan)
    return near, chain


def prepare_e05(out_rel: str = "data/interim/plan22/E05") -> dict:
    """生成 R2 段 D 缩放的 12.5 m 床面（R2=宁明—县城，95.7–123.0 km）。"""
    out = ROOT / out_rel
    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        dem = ds.read(1).astype(np.float32)
        tr, crs = ds.transform, ds.crs
    with rasterio.open(ROOT / "data/processed/channel/dem_channel_12.5.tif") as ds:
        bed0 = ds.read(1).astype(np.float32)
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        cor = ds.read(1).astype(bool)
    burn = np.where(cor, dem - bed0, 0.0).astype(np.float32)
    ch, chain = _chainage_field(dem.shape, tr)
    r0, r1 = 95.67, 123.01
    taper_km = 5.0
    # 端点平滑：R2 内为 1，R2 外 0，端点 5 km 余弦过渡
    def w_of_km(x):
        w = np.zeros_like(x, dtype=np.float32)
        inside = (x >= r0) & (x <= r1)
        w[inside] = 1.0
        left = (x >= r0 - taper_km) & (x < r0)
        w[left] = 0.5 * (1 - np.cos(np.pi * (x[left] - (r0 - taper_km)) / taper_km))
        right = (x > r1) & (x <= r1 + taper_km)
        w[right] = 0.5 * (1 + np.cos(np.pi * (x[right] - r1) / taper_km))
        return w
    w = np.where(np.isfinite(ch), w_of_km(np.nan_to_num(ch)), 0.0).astype(np.float32)
    out_dirs = {}
    # 基线烧槽量 = 全局 dscale 0.75 × 先验 burn（S11 s11best 的 D 缩放）。
    # E05-C 以“满先验 D”为 1.0：R2 目标缩放 levels=0.75/1.0/1.25，
    # 即相对基线在 R2 内乘 ratio = level/0.75；R1/R3 保持 0.75 不变。
    baseline_burn = 0.75 * burn
    for name, level in [("R2_low", 0.75), ("R2_mid", 1.0), ("R2_high", 1.25)]:
        ratio = level / 0.75
        burn_new = baseline_burn * (1.0 + w * (ratio - 1.0))
        bed_new = np.where(cor, dem - burn_new, dem).astype(np.float32)
        d = out / name; d.mkdir(parents=True, exist_ok=True)
        write_geotiff(d / "dem_channel_12.5.tif", bed_new, tr, crs,
                      nodata=-9999, dtype="float32")
        write_geotiff(d / "corridor_12.5.tif", cor.astype(np.uint8), tr, crs,
                      nodata=0, dtype="uint8")
        write_json(d / "geometry.json", dict(
            variant=f"E05-{name}", reach="R2 宁明—县城 95.67–123.01 km",
            D_level_vs_prior=level, ratio_vs_baseline_R2=ratio, taper_km=taper_km,
            burn_Mm3=round(float(np.where(cor, dem - bed_new, 0).sum() * RES * RES / 1e6), 2),
            note="R1/R3 保持基线 dscale 0.75；仅 R2 段 D 取满先验的 level 倍，端点 5 km 余弦过渡"))
        out_dirs[name] = str((d / "dem_channel_12.5.tif").relative_to(ROOT))
    # E05-B：分段连续床面，各段初值由同一 S3 先验推导（全局满先验 D，无 0.75 缩放）
    bed_full = np.where(cor, dem - burn, dem).astype(np.float32)
    d = out / "segmented"; d.mkdir(parents=True, exist_ok=True)
    write_geotiff(d / "dem_channel_12.5.tif", bed_full, tr, crs,
                  nodata=-9999, dtype="float32")
    write_geotiff(d / "corridor_12.5.tif", cor.astype(np.uint8), tr, crs,
                  nodata=0, dtype="uint8")
    write_json(d / "geometry.json", dict(
        variant="E05-B", reach="全河段",
        D_level_vs_prior=1.0, taper_km=0.0,
        burn_Mm3=round(float(np.where(cor, dem - bed_full, 0).sum() * RES * RES / 1e6), 2),
        note="分段连续床面：全段使用同一 S3 先验 D（连续 upa 插值），不施加基线 0.75 全局缩放"))
    out_dirs["segmented"] = str((d / "dem_channel_12.5.tif").relative_to(ROOT))
    return out_dirs


# --------------------------------------------------------------------------
# 2. GPU 选择
# --------------------------------------------------------------------------
def pick_free_gpu(max_used_mib: int = 2000) -> int:
    """返回所有空闲 GPU 列表中的第一个可用者（若 CUDA 初始化失败会自动尝试下一个）。"""
    return pick_free_gpus(max_used_mib)[0]


def pick_free_gpus(max_used_mib: int = 2000) -> list[int]:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,memory.used,utilization.gpu",
             "--format=csv,noheader,nounits"], text=True)
    except Exception as e:
        raise RuntimeError(f"nvidia-smi 失败: {e}")
    cands = []
    for line in out.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 3:
            continue
        idx, used, util = parts
        if int(float(used)) <= max_used_mib and float(util) < 5:
            cands.append(int(idx))
    if not cands:
        raise RuntimeError("没有空闲 GPU（memory_used<=2000MiB 且 util<5%）")
    return cands


# --------------------------------------------------------------------------
# 3. 构建 + 运行 + 评估
# --------------------------------------------------------------------------
def build_case(spec: dict, run_dir: Path) -> None:
    """调用 09_case.py 构建算例到 run_dir/input（失败抛出）。"""
    inp = run_dir / "input"
    inp.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(ROOT / "scripts/09_case.py"),
           "--event", "E2", "--res", str(spec.get("res", 50)),
           "--tag", spec["variant_id"], "--source", spec.get("source", "imerg"),
           "--rain", spec.get("rain", "net_scs"),
           "--nc", f"{spec.get('nc', 0.030):g}",
           "--kf", f"{spec.get('kf', 0.8):g}",
           "--dscale", f"{spec.get('dscale', 0.75):g}",
           "--saveint", f"{spec.get('saveint', 1800):g}",
           "--elevoff",
           "--start-wd", spec["start_wd"],
           "--out-dir", str(inp)]
    if spec.get("qoutput"):
        cmd.append("--qoutput")
    if spec.get("corridor_tif"):
        cmd += ["--corridor-tif", spec["corridor_tif"]]
    if spec.get("bed_tif"):
        cmd += ["--bed-tif", spec["bed_tif"]]
    if spec.get("bed_agg"):
        cmd += ["--bed-agg", spec["bed_agg"]]
    if spec.get("corfrac_threshold") is not None:
        cmd += ["--corfrac-threshold", str(spec["corfrac_threshold"])]
    if spec.get("plan22_exp"):
        cmd += ["--plan22-exp", spec["plan22_exp"]]
    if spec.get("plan22_variant"):
        cmd += ["--plan22-variant", spec["plan22_variant"]]
    if spec.get("diagnostic_only"):
        cmd.append("--diagnostic-only")
    if spec.get("unique_change"):
        cmd += ["--unique-change", spec["unique_change"]]
    r = subprocess.run(cmd, capture_output=True, text=True)
    (run_dir / "build_stdout.log").write_text(r.stdout)
    (run_dir / "build_stderr.log").write_text(r.stderr)
    if r.returncode != 0:
        raise RuntimeError(f"09_case 构建失败 rc={r.returncode}: {r.stderr[-800:]}")


def run_solver(run_dir: Path, gpu: int | None = None) -> int:
    inp = run_dir / "input"
    if (inp / "res.mass").exists():
        raise FileExistsError(f"已有 res.mass，拒绝覆盖: {inp}")
    if gpu is not None:
        gpus = [gpu]
    else:
        gpus = pick_free_gpus()
    cmd = [str(SOLVER), "-v", "run.par"]
    last_rc = 1
    for g in gpus:
        # 清理任何部分输出（仅本 run 目录，且此前已确认无 res.mass）
        for pat in ("res-*.wd", "res-*.Qx", "res-*.Qy", "res.mass", "res.stage"):
            for f in inp.glob(pat):
                f.unlink()
        (run_dir / "command.txt").write_text(
            f"CUDA_VISIBLE_DEVICES={g} {' '.join(cmd)}  (cwd={inp})\n")
        env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(g))
        t0 = time.time()
        with open(run_dir / "stdout.log", "w") as fo, open(run_dir / "stderr.log", "w") as fe:
            p = subprocess.run(cmd, cwd=inp, env=env, stdout=fo, stderr=fe)
        wall = time.time() - t0
        last_rc = p.returncode
        err = (run_dir / "stderr.log").read_text(errors="ignore")
        failed_init = (p.returncode != 0 and "cudaGetDevice" in err
                       and not (inp / "res.mass").exists())
        if not failed_init:
            write_json(run_dir / "status.json", dict(
                gpu=g, wall_s=wall, returncode=p.returncode,
                started=time.strftime("%Y-%m-%dT%H:%M:%S"),
                finished=time.strftime("%Y-%m-%dT%H:%M:%S")))
            return p.returncode
        print(f"  GPU {g} 初始化失败（{err.splitlines()[0] if err else ''}），尝试下一个", flush=True)
    raise RuntimeError(f"所有候选 GPU 均初始化失败: {gpus}")


def evaluate(run_dir: Path, event: str = "E2") -> dict:
    inp = run_dir / "input"
    man = json.loads((inp / "manifest.json").read_text())
    res = float(man["resolution_m"])
    probes = json.loads((inp / "stage_probes.json").read_text())
    arr, _ = read_stage(inp / "res.stage")
    t_sim_h = arr[:, 0] / 3600.0
    obs = pd.read_csv(ROOT / f"data/processed/hydro/{event}_hydro_long.csv",
                      dtype={"station_id": str}, parse_dates=["time"])
    sim0 = pd.Timestamp("2026-07-03 00:00", tz=TZ) - pd.Timedelta(hours=SPIN_H)
    out = dict(
        run=str(run_dir.relative_to(ROOT)),
        experiment_id=(man.get("plan22") or {}).get("experiment_id"),
        variant_id=(man.get("plan22") or {}).get("variant_id"),
        diagnostic_only=bool((man.get("plan22") or {}).get("diagnostic_only")),
        unique_change=(man.get("plan22") or {}).get("unique_change"),
        grid=man.get("grid"), resolution_m=res,
        params=man.get("params"), stations={},
        emass=None, emass_note="no qoutput in this run (diagnostic_only)")
    for st in probes["stations"]:
        sid = st["station"]
        h = window_wet_max(arr, st["window_probe_indices"])
        g = obs[obs.station_id == sid].sort_values("time")
        if g.empty:
            out["stations"][sid] = dict(status="no_obs")
            continue
        t_o = ((g["time"] - sim0).dt.total_seconds() / 3600.0).to_numpy()
        z = g["Z"].to_numpy(float)
        m = evaluate_rise(t_sim_h, h, t_o, z, base_time_h=SPIN_H)
        m["gate"] = gate_check(m)
        m["name"] = st["name"]
        out["stations"][sid] = m
    # E_mass（仅当有 qoutput）
    qx_files = sorted(inp.glob("res-*.Qx"))
    if qx_files:
        ts = np.asarray([float(m.group(1)) for line in (inp / "run.log").read_text(errors="ignore").splitlines()
                         if (m := re.search(r"Writing snapshot at t=([0-9.]+)", line))])
        if len(ts) == len(qx_files):
            dem, hdr = read_asc_plain(inp / "dem.asc")
            area = float(dem.size * res * res)
            mass = np.loadtxt(inp / "res.mass", skiprows=1)
            v_mass = np.interp(ts, mass[:, 0], mass[:, 5])
            flux = boundary_flux_timeseries_fast(inp, ts, res)
            mb = mass_balance_summary(inp, ts, res, area, float(v_mass[0]), v_mass, flux=flux)
            out["emass"] = mb["e_mass"]
            out["emass_note"] = "self-computed from .Qx/.Qy + .bdy + .rain (res.mass V)"
            out["mass_inputs_m3"] = mb["inputs"]["total"]
            out["mass_outputs_m3"] = mb["outputs"]["total"]
            out["mass_dv_m3"] = mb["dv"]
    return out


def run_variant(spec: dict, base_dir: Path, gpu: int | None = None) -> dict:
    run_dir = base_dir / spec["variant_id"]
    if (run_dir / "eval_plan22.json").exists():
        return json.loads((run_dir / "eval_plan22.json").read_text())
    if run_dir.exists() and (run_dir / "input" / "res.mass").exists():
        raise FileExistsError(f"已有结果，拒绝覆盖: {run_dir}")
    run_dir.mkdir(parents=True, exist_ok=True)
    build_case(spec, run_dir)
    rc = run_solver(run_dir, gpu)
    ev = evaluate(run_dir)
    ev["solver_returncode"] = rc
    write_json(run_dir / "eval_plan22.json", ev)
    return ev


def default_specs(exp: str) -> list[dict]:
    base = dict(
        res=50, source="imerg", rain="net_scs", nc=0.030, kf=0.8, dscale=0.75,
        saveint=1800, start_wd="runs/E2/s11best-spin-spin/start_steady.wd",
        diagnostic_only=True, plan22_exp=exp)
    if exp == "E04":
        return [
            dict(base, variant_id="P22_E04_A_baseline_repro",
                 plan22_variant="E04-A", unique_change="none（基线复现）",
                 corridor_tif="data/interim/plan22/E04/A/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E04/A/dem_channel_12.5.tif",
                 bed_agg="baseline"),
            dict(base, variant_id="P22_E04_B_corridor_grwl_support",
                 plan22_variant="E04-B",
                 unique_change="走廊=GRWL∪中心线膨胀支撑+闭运算桥接；移除格恢复DEM",
                 corridor_tif="data/interim/plan22/E04/B/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E04/B/dem_channel_12.5.tif",
                 bed_agg="baseline"),
            dict(base, variant_id="P22_E04_C_bed_corridor_mean",
                 plan22_variant="E04-C",
                 unique_change="50 m 河槽格 corfrac>=0.25；床面取走廊内12.5 m子格均值",
                 corridor_tif="data/interim/plan22/E04/A/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E04/A/dem_channel_12.5.tif",
                 bed_agg="corridor_mean", corfrac_threshold=0.25),
        ]
    if exp == "E05":
        return [
            dict(base, variant_id="P22_E05_A_baseline",
                 plan22_variant="E05-A", unique_change="none（E04-A 参照）",
                 corridor_tif="data/interim/plan22/E04/A/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E04/A/dem_channel_12.5.tif",
                 bed_agg="baseline"),
            dict(base, variant_id="P22_E05_B_segmented_bed",
                 plan22_variant="E05-B", dscale=1.0,
                 unique_change="分段连续床面：全段使用同一 S3 先验 D（连续 upa 插值），不施加基线 0.75 全局缩放",
                 corridor_tif="data/interim/plan22/E04/A/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E05/segmented/dem_channel_12.5.tif",
                 bed_agg="baseline"),
            dict(base, variant_id="P22_E05_C_R2_Dlow",
                 plan22_variant="E05-C", dscale=1.0,
                 unique_change="仅 R2 宁明—县城段 D 取满先验的 0.75 倍（R1/R3 保持基线 0.75）",
                 corridor_tif="data/interim/plan22/E04/A/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E05/R2_low/dem_channel_12.5.tif",
                 bed_agg="baseline"),
            dict(base, variant_id="P22_E05_C_R2_Dmid",
                 plan22_variant="E05-C", dscale=1.0,
                 unique_change="仅 R2 宁明—县城段 D 取满先验的 1.0 倍（R1/R3 保持基线 0.75）",
                 corridor_tif="data/interim/plan22/E04/A/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E05/R2_mid/dem_channel_12.5.tif",
                 bed_agg="baseline"),
            dict(base, variant_id="P22_E05_C_R2_Dhigh",
                 plan22_variant="E05-C", dscale=1.0,
                 unique_change="仅 R2 宁明—县城段 D 取满先验的 1.25 倍（R1/R3 保持基线 0.75）",
                 corridor_tif="data/interim/plan22/E04/A/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E05/R2_high/dem_channel_12.5.tif",
                 bed_agg="baseline"),
        ]
    if exp == "E07":
        return [
            dict(base, variant_id="P22_E07_A_current_domain",
                 plan22_variant="E07-A", unique_change="none（当前域/当前出口参照）",
                 corridor_tif="data/interim/plan22/E04/A/corridor_12.5.tif",
                 bed_tif="data/interim/plan22/E04/A/dem_channel_12.5.tif",
                 bed_agg="baseline"),
        ]
    raise ValueError(exp)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", choices=["E04", "E05", "E07", "prepare"], required=True)
    ap.add_argument("--gpu", type=int, default=None)
    ap.add_argument("--base", default="runs/E2/PLAN22")
    ap.add_argument("--only", default=None, help="只运行指定 variant_id")
    args = ap.parse_args()
    if args.experiment == "prepare":
        print(json.dumps(prepare_e04(), ensure_ascii=False))
        return 0
    prepare_e04()
    if args.experiment == "E05":
        prepare_e05()
    base = ROOT / args.base
    specs = default_specs(args.experiment)
    results = []
    for spec in specs:
        if args.only and spec["variant_id"] != args.only:
            continue
        print(f"=== {spec['variant_id']} ===", flush=True)
        ev = run_variant(spec, base, args.gpu)
        results.append(ev)
        for sid, m in ev["stations"].items():
            if m.get("status") == "evaluated":
                print(f"  {sid}: NSE {m['nse_rise']} RMSE {m['rmse_rise_m']} "
                      f"lag {m['peak_timing_h']} emass {ev['emass']}", flush=True)
    print(json.dumps([dict(variant=r["variant_id"], emass=r["emass"],
                           stations={k: dict(nse=v.get("nse_rise"),
                                             rmse=v.get("rmse_rise_m"),
                                             lag=v.get("peak_timing_h"))
                                     for k, v in r["stations"].items()})
                      for r in results], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
