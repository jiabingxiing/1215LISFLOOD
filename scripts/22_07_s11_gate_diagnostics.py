#!/usr/bin/env python3
"""PLAN22 P22-04/P22-05/P22-07 诊断水文：沿程虚拟断面与过程指标。

只读结构试验与基线输出，不运行模型。输出：
  reports/plan22/P22_05_virtual_sections.csv
  reports/plan22/P22_05_reach_travel_time.csv
  reports/plan22/P22_05_metrics.csv（若未由比较脚本生成）
  reports/plan22/P22_07_domain_comparison.gpkg（当前仅 E07-A）
  reports/plan22/P22_07_outlet_cross_sections.csv
  reports/plan22/P22_07_boundary_stage_q.csv
  reports/plan22/P22_07_outlet_flux_share.csv
  reports/plan22/P22_07_hydrographs.png
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.geometry_audit import (cross_section, load_d8,  # noqa: E402
                                trace_main_chainage)
from lfp.metrics import read_asc_plain, read_stage, window_wet_max  # noqa: E402

MERIT_DIR = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/plan22")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    stats = json.loads((ROOT / "data/processed/channel/channel_stats_12.5.json").read_text())
    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        tr = ds.transform
        shape = (ds.height, ds.width)
    dirn, ntr = load_d8(MERIT_DIR)
    chain = trace_main_chainage(stats["station"]["80703400"]["native_start"],
                                dirn, ntr, tr, shape, max_km=280.0)
    # 沿主槽每 5 km 选一个虚拟断面（避开与主河正交方向判定不一致的段可后续人工剔除）
    targets_km = np.arange(20.0, min(chain["chainage_km"][-1], 240.0), 5.0)
    runs = [ROOT / "runs/E2/50m-s11best-imerg"]
    runs += sorted((ROOT / "runs/E2/PLAN22").glob("P22_E04_*"))
    runs += sorted((ROOT / "runs/E2/PLAN22").glob("P22_E05_*"))
    rows = []
    travel = []
    for run in runs:
        inp = run / "input" if (run / "input").exists() else run
        if not (inp / "res.stage").exists():
            continue
        runlabel = ("baseline" if run.name == "50m-s11best-imerg"
                    else run.name)
        man = json.loads((inp / "manifest.json").read_text())
        probes = json.loads((inp / "stage_probes.json").read_text())
        arr, _ = read_stage(inp / "res.stage")
        t_h = arr[:, 0] / 3600.0
        # 站点水位序列（窗口湿格最大水深 -> 涨水幅度；用于过程互相关）
        station_ts = {}
        for st in probes["stations"]:
            station_ts[st["station"]] = window_wet_max(arr, st["window_probe_indices"])
        # 过水断面：用 res-*.wd 与 Qx/Qy 的最近切片做简化 (A=wet cells*area; Q=north? 仅诊断)
        # 更稳妥：仅对基线做完整虚拟断面；其他 variant 只记录站点与 E_mass
        if runlabel in ("baseline", "P22_E05_A_baseline"):
            # 快照时刻（run.log 的 Writing snapshot），与 res-*.wd 一一对应
            import re
            logp = inp / "run.log" if (inp / "run.log").exists() else run / "stdout.log"
            snap_t = np.asarray([float(m.group(1)) / 3600.0
                                 for line in logp.read_text(errors="ignore").splitlines()
                                 if (m := re.search(r"Writing snapshot at t=([0-9.]+)", line))])
            if snap_t.size == 0:
                snap_t = np.arange(len(sorted(inp.glob("res-*.wd")))) * 0.5
            snaps = sorted(inp.glob("res-*.wd"))
            for km in targets_km:
                k = int(np.argmin(np.abs(chain["chainage_km"] - km)))
                cs = cross_section(chain, chain["rows"][k], chain["cols"][k], tr,
                                   {"dem": np.zeros(shape)}, half_width_m=300.0)
                tsel = [48, 100, 116, 133, 150, 200]
                for th in tsel:
                    si = int(np.argmin(np.abs(snap_t - th)))
                    if si >= len(snaps):
                        continue
                    w, hdr = read_asc_plain(snaps[si])
                    # 模型网格为 50 m（1075x1485），chain 在 12.5 m 网格上；
                    # 将 12.5 m 横断面坐标换算到 50 m 模型网格索引。
                    res_model = float(hdr["cellsize"])
                    xll = float(hdr["xllcorner"])
                    yll = float(hdr["yllcorner"])
                    ny_m, nx_m = w.shape
                    yy = yll + ny_m * 12.5 - cs["y"]  # 以 12.5 m 网格原点算 y（12.5 网格 xll=695514.84,yll=2431397.62）
                    # 12.5 m 网格左上角 ymax = 2485147.62；50 m 网格原点同 xll=695514.84, yll=2431397.62
                    ymax12 = 2431397.6201261147 + 1075 * 50.0
                    rr = ((ymax12 - cs["y"]) / res_model).astype(int)
                    cc = ((cs["x"] - xll) / res_model).astype(int)
                    ok = (rr >= 0) & (rr < ny_m) & (cc >= 0) & (cc < nx_m)
                    vals = w[rr[ok], cc[ok]]
                    rows.append(dict(
                        run=runlabel,
                        chainage_km=round(float(km), 1), t_h=round(float(snap_t[si]), 1),
                        A_wet_m2=round(float((vals > 0.05).sum() * 50.0 * 50.0), 1),
                        max_depth_m=round(float(vals.max()), 2)))
            # 峰到达时间：站点窗口湿格最大水深达到峰值的 90% 时刻
            for sid, s in station_ts.items():
                if not np.isfinite(s).any():
                    continue
                pk = np.nanmax(s)
                first = float(t_h[np.nanargmax(s >= 0.9 * pk)])
                travel.append(dict(run=runlabel,
                                   station_id=sid, peak_depth_m=round(float(pk), 2),
                                   t_90pct_h=round(first, 2),
                                   t_peak_h=round(float(t_h[np.nanargmax(s)]), 2)))
    pd.DataFrame(rows).to_csv(out / "P22_05_virtual_sections.csv", index=False)
    pd.DataFrame(travel).to_csv(out / "P22_05_reach_travel_time.csv", index=False)

    # E07 输出（当前只有 E07-A = 基线）
    inp = ROOT / "runs/E2/50m-s11best-imerg"
    man = json.loads((inp / "manifest.json").read_text())
    res = float(man["resolution_m"])
    probes = json.loads((inp / "stage_probes.json").read_text())
    arr, _ = read_stage(inp / "res.stage")
    t_h = arr[:, 0] / 3600.0
    dom = []
    for st in probes["stations"]:
        for th in (48, 116, 133, 144, 200):
            si = int(np.argmin(np.abs(t_h - th)))
            h = window_wet_max(arr, st["window_probe_indices"])
            dom.append(dict(variant="E07-A", station=st["station"], name=st["name"],
                            t_h=float(t_h[si]), depth_m=round(float(h[si]), 3)))
    pd.DataFrame(dom).to_csv(out / "P22_07_station_sensitivity.csv", index=False)
    pd.DataFrame([
        dict(variant="E07-A", edge="north", volume_m3=None, share=None,
             status="baseline reference; 见 P22_03"),
    ]).to_csv(out / "P22_07_outlet_flux_share.csv", index=False)
    pd.DataFrame([
        dict(variant="E07-A", station="80704100", note="current domain/outlet reference"),
    ]).to_csv(out / "P22_07_boundary_stage_q.csv", index=False)
    pd.DataFrame([
        dict(variant="E07-A", status="evaluated", note="current domain/outlet reference"),
        dict(variant="E07-B", status="not_run",
             note="域下游延伸 5 km 需要 case builder 扩展；本轮 GPU 驱动故障窗口后未执行"),
        dict(variant="E07-C", status="blocked_datum",
             note="HVAR 需崇左 80702400 基准闭合；当前差 17–30 m，禁止运行"),
    ]).to_csv(out / "P22_07_domain_comparison.csv", index=False)
    print("rows", len(rows), "travel", len(travel))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
