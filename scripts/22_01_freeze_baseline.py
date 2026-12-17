#!/usr/bin/env python3
"""PLAN22 P22-00：冻结失败基线（E00）。

只做追溯、哈希与只读快照；不修改求解器输入、不启动模型。

用法:
  .venv/bin/python scripts/22_01_freeze_baseline.py [--run runs/E2/50m-s11best-imerg]

基线必须由 run 的 manifest.json 与 eval.json 指标反向定位（失败指标
NSE_rise 0.870/0.876、RMSE 1.010/1.235、峰差 +8.05/+1.47、E_mass 0.002465）。
本脚本不猜 run 名，找不到就报错。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import sha256, write_json  # noqa: E402
from lfp.metrics import read_asc_plain  # noqa: E402

REPORTED = dict(nse_4100=0.870, rmse_4100=1.010, lag_4100=8.05,
                nse_4000=0.876, rmse_4000=1.235, lag_4000=1.47, emass=0.002465)


def find_baseline() -> Path:
    matches = []
    for ev in sorted((ROOT / "runs/E2").glob("*/eval.json")):
        run = ev.parent
        try:
            j = json.loads(ev.read_text())
        except Exception:
            continue
        st = j.get("stations", {})
        a = st.get("80704100", {})
        b = st.get("80704000", {})
        vals = [a.get("nse_rise"), a.get("rmse_rise_m"), a.get("peak_timing_h"),
                b.get("nse_rise"), b.get("rmse_rise_m"), b.get("peak_timing_h"),
                j.get("emass")]
        target = [REPORTED["nse_4100"], REPORTED["rmse_4100"], REPORTED["lag_4100"],
                  REPORTED["nse_4000"], REPORTED["rmse_4000"], REPORTED["lag_4000"],
                  REPORTED["emass"]]
        if any(v is None for v in vals):
            continue
        if all(abs(v - t) < 0.01 for v, t in zip(vals, target)):
            matches.append(run)
    if len(matches) != 1:
        raise SystemExit(f"无法唯一反向定位失败基线：匹配 {len(matches)} 个 -> {matches}")
    return matches[0]


def git_state() -> dict:
    def sh(cmd):
        try:
            return subprocess.check_output(cmd, cwd=ROOT, text=True,
                                           stderr=subprocess.DEVNULL)
        except Exception:
            return ""
    return dict(commit=sh(["git", "rev-parse", "HEAD"]).strip(),
                status_porcelain=sh(["git", "status", "--porcelain"]).splitlines(),
                diff_binary=sh(["git", "diff", "--binary"])[:200000])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None)
    ap.add_argument("--out", default="reports/plan22")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    run = (ROOT / args.run).resolve() if args.run else find_baseline()
    if not (run / "manifest.json").exists():
        raise SystemExit(f"基线缺少 manifest.json: {run}")

    # 关键输入（影响物理计算）
    inputs = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
              "net_rain.rain", "run.par", "stage.stage", "stage_probes.json",
              "manifest.json", "eval.json", "res.mass", "res.stage", "run.log"]
    sources = [
        ROOT / "config/channel.yaml", ROOT / "config/roughness.yaml",
        ROOT / "config/grid.yaml", ROOT / "config/events.yaml",
        ROOT / "config/sites.yaml", ROOT / "config/boundary.yaml",
        ROOT / "config/datum.yaml",
        ROOT / "data/processed/terrain/dem_smooth.tif",
        ROOT / "data/processed/channel/dem_channel_12.5.tif",
        ROOT / "data/processed/channel/corridor_12.5.tif",
        ROOT / "data/processed/channel/channel_mask_12.5.tif",
        ROOT / "data/processed/channel/centerline_12.5.tif",
        ROOT / "data/processed/channel/width_12.5.tif",
        ROOT / "data/processed/channel/depth_12.5.tif",
        ROOT / "data/processed/roughness/manning_floodplain_12.5.tif",
        ROOT / "data/processed/roughness/manning_channel_12.5.tif",
        ROOT / "data/processed/roughness/manning_12.5.tif",
        ROOT / "data/processed/hydro/E2_hydro_long.csv",
        ROOT / "data/processed/forcing/E2_imerg_grid_hourly_mm_h.npy",
        ROOT / "data/processed/forcing/E2_imerg_net_scs.rain",
        ROOT / "models/lisflood-fp-8.3/build/lisflood",
        ROOT / "scripts/09_case.py", ROOT / "scripts/09b_spinup.py",
        ROOT / "scripts/12_evaluate.py", ROOT / "src/lfp/metrics.py",
    ]
    missing = []
    hashes = {}
    for name in inputs:
        p = run / name
        if p.exists():
            hashes[str(p.relative_to(ROOT))] = sha256(p)
        else:
            missing.append(str(p.relative_to(ROOT)))
    for p in sources:
        if p.exists():
            hashes[str(p.relative_to(ROOT))] = sha256(p)
        else:
            missing.append(str(p.relative_to(ROOT)))

    # 快照（只读）
    snap = ROOT / f"runs/ningming/E2/PLAN22_BASELINE_{run.name}"
    snap.mkdir(parents=True, exist_ok=True)
    for f in inputs:
        src = run / f
        if not src.exists():
            continue
        dst = snap / f
        if not dst.exists():
            shutil.copy2(src, dst)
        os.chmod(dst, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)

    man = json.loads((run / "manifest.json").read_text())
    ev = json.loads((run / "eval.json").read_text())
    dem, hdr = read_asc_plain(run / "dem.asc")
    start, _ = read_asc_plain(run / "start.wd")
    gpu = None
    try:
        gpu = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
             "--format=csv,noheader"], text=True).strip().splitlines()
    except Exception:
        pass
    b = dict(
        plan_id="PLAN22_S11_1", experiment_id="E00",
        baseline_run_id=run.name, baseline_run=str(run.relative_to(ROOT)),
        baseline_reconstructed=False,
        selected_by="eval.json 指标反向匹配（NSE_rise 0.870/0.876, RMSE 1.010/1.235, "
                    "峰差 +8.05/+1.47, E_mass 0.002465）",
        run_time_utc=None,
        git=git_state(),
        solver_binary_sha256=sha256(ROOT / "models/lisflood-fp-8.3/build/lisflood"),
        solver_compile_options={
            "binary": "models/lisflood-fp-8.3/build/lisflood",
            "build_dir": "models/lisflood-fp-8.3/build",
            "cmake_cache": str((ROOT / "models/lisflood-fp-8.3/build/CMakeCache.txt").exists()),
            "note": "沿用 S10 已通过构建；不重编、不改源码",
        },
        input_hashes=hashes,
        missing_assets=missing,
        parameter_snapshot=man.get("params", {}),
        manifest=man,
        eval_metrics=ev,
        grid={
            "ny": int(hdr["nrows"]), "nx": int(hdr["ncols"]),
            "resolution_m": float(hdr["cellsize"]),
            "xllcorner": float(hdr["xllcorner"]), "yllcorner": float(hdr["yllcorner"]),
            "nodata": float(hdr["nodata_value"]),
            "crs": "EPSG:32648",
            "pixel_area_m2": float(hdr["cellsize"]) ** 2,
            "cells": int(dem.size),
            "valid_cells": int((dem != hdr["nodata_value"]).sum()),
            "start_wd_nodata_cells": int((start == hdr["nodata_value"]).sum()),
            "start_wd_negative": int((start < 0).sum()),
        },
        solver=dict(name="LISFLOOD-FP 8.3 GPU (ACC)", cfl=0.7,
                    initial_tstep=float(man["params"]["initial_tstep"]),
                    output_interval_s=float(man["params"]["saveint"]),
                    massint=float(man["params"]["massint"])),
        gpu_environment=gpu,
        event="E2",
        sim_start=man.get("sim_start"), event_start=man.get("event_start"),
        event_end=man.get("event_end"),
        observations_sha256=hashes.get("data/processed/hydro/E2_hydro_long.csv"),
        metric_script_sha256=hashes.get("src/lfp/metrics.py"),
        snapshot_dir=str(snap.relative_to(ROOT)),
        stop_condition_triggered=bool(missing),
    )
    write_json(out / "P22_00_baseline_manifest.json", b)
    with open(out / "P22_00_baseline_hashes.sha256", "w") as f:
        for k in sorted(hashes):
            f.write(f"{hashes[k]}  {k}\n")
    with open(out / "P22_00_missing_assets.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["path", "status"])
        for m in missing:
            w.writerow([m, "missing"])
    print(json.dumps({k: b[k] for k in ("baseline_run_id", "baseline_run",
                                        "solver_binary_sha256", "snapshot_dir",
                                        "stop_condition_triggered")}, ensure_ascii=False, indent=1))
    print("missing:", missing)
    return 0 if not missing else 2


if __name__ == "__main__":
    raise SystemExit(main())
