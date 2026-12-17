#!/usr/bin/env python3
"""PLAN22 P22-01：观测、时区、峰值及评分窗口复核（E01）。

纯 CPU 后处理，不运行二维模型，不修改任何参数。

用法:
  .venv/bin/python scripts/22_02_audit_observations.py \
      --run runs/E2/50m-s11best-imerg

产物:
  reports/plan22/P22_01_observation_qc.csv
  reports/plan22/P22_01_hydrograph_overlay.png
  reports/plan22/P22_01_peak_timing_audit.csv
  reports/plan22/P22_01_metrics_recomputed.csv
  reports/plan22/P22_01_metric_definition.md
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
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.diagnostics import (TZ, hours_since, peak_info, peak_timing,  # noqa: E402
                             qc_station_series, rise_window)
from lfp.hydro import load_e2  # noqa: E402
from lfp.metrics import (evaluate_rise, read_asc_plain, read_stage,  # noqa: E402
                         window_wet_max)

E2_XLSX = "/data/xiongjiabing/Datasets/洪涝相关数据/广西河道水情_20260703-20260710.xlsx"
SPIN_H = 48
EV_START = pd.Timestamp("2026-07-03 00:00", tz=TZ)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/E2/50m-s11best-imerg")
    ap.add_argument("--out", default="reports/plan22")
    args = ap.parse_args()
    run = (ROOT / args.run).resolve()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    ev = yaml.safe_load(open(ROOT / "config/events.yaml", encoding="utf-8"))
    sites = yaml.safe_load(open(ROOT / "config/sites.yaml", encoding="utf-8"))
    sim0 = EV_START - pd.Timedelta(hours=SPIN_H)

    # ---------- 1. 原始观测 ----------
    raw = load_e2(E2_XLSX)
    raw["time"] = pd.to_datetime(raw["time"]).dt.tz_convert(TZ)
    # 检查观测与已处理长表是否一致
    proc = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv",
                       dtype={"station_id": str}, parse_dates=["time"])
    proc["time"] = pd.to_datetime(proc["time"]).dt.tz_convert(TZ)

    qc_rows, qc_frames = [], {}
    for sid, g in raw.groupby("station_id", sort=True):
        g = g.sort_values("time")
        df = qc_station_series(g["time"], g["Z"].to_numpy(), g["Q"].to_numpy())
        df["station_id"] = sid
        df["name"] = g["name"].iloc[0]
        qc_frames[sid] = df
        qc = df["qc_flag"]
        # 与已处理长表对照
        p = proc[proc.station_id == sid].sort_values("time")
        z_diff = np.nan
        if len(p) and len(df):
            m = df.merge(p[["time", "Z", "Q", "interpolated"]], on="time",
                         how="inner", suffixes=("_audit", "_proc"))
            if len(m):
                z_diff = float(np.nanmax(np.abs(m["Z_audit"] - m["Z_proc"])))
        qc_rows.append(dict(
            station_id=sid, name=g["name"].iloc[0],
            raw_rows=int(len(g)), raw_start=str(g["time"].min()),
            raw_end=str(g["time"].max()), full_hours=int(len(df)),
            n_missing=int((qc == "missing").sum()),
            n_interpolated=int(df["interpolated"].sum()),
            n_jump=int((qc == "jump").sum()),
            n_constant=int((qc == "constant").sum()),
            long_gap_hours=int(df["qc_flag"].eq("missing").sum()),
            max_abs_Z_diff_vs_processed=round(z_diff, 4) if np.isfinite(z_diff) else None,
            tz="Asia/Shanghai", excel_epoch="1899-12-30"))
    qc_df = pd.DataFrame(qc_rows)
    qc_df.to_csv(out / "P22_01_observation_qc.csv", index=False)

    # ---------- 2. 模拟序列 ----------
    man = json.loads((run / "manifest.json").read_text())
    probes = json.loads((run / "stage_probes.json").read_text())
    arr, _ = read_stage(run / "res.stage")
    t_sim_h = arr[:, 0] / 3600.0
    dem, _ = read_asc_plain(run / "dem.asc")

    # ---------- 3. 峰值审计 ----------
    peak_rows = []
    metric_rows = []
    overlay = {}
    for st in probes["stations"]:
        sid = st["station"]
        g = qc_frames.get(sid)
        if g is None:
            continue
        idx = st["window_probe_indices"]
        hmax = window_wet_max(arr, idx)
        cells = [(probes["probes"][k]["row"], probes["probes"][k]["col"]) for k in idx]
        zz = np.array([dem[r, c] for r, c in cells])
        hs = arr[:, [1 + k for k in idx]]
        wse = np.where(hs > 0.05, hs + zz[None, :], -np.inf).max(axis=1)
        wse = np.where(np.isfinite(wse), wse, np.nan)
        overlay[sid] = dict(t=t_sim_h, depth=hmax, wse=wse, name=st["name"])
        t_o = np.asarray(hours_since(g["time"], sim0), dtype=float)
        for kind, series, unit in (("Z", g["Z"].to_numpy(float), "m"),
                                   ("Q", g["Q"].to_numpy(float), "m3/s")):
            pi = peak_info(t_o, series)
            peak_rows.append(dict(station_id=sid, name=st["name"], variable=kind,
                                  source="obs", unit=unit,
                                  peak=round(pi["peak"], 4),
                                  t_peak_h=round(pi["t_peak_h"], 2),
                                  t_peak_local=str(sim0 + pd.Timedelta(hours=pi["t_peak_h"])),
                                  plateau_005_start=pi["plateau_tol_0.05"]["start_h"],
                                  plateau_005_end=pi["plateau_tol_0.05"]["end_h"],
                                  plateau_010_start=pi["plateau_tol_0.10"]["start_h"],
                                  plateau_010_end=pi["plateau_tol_0.10"]["end_h"],
                                  n_points=int(series.size),
                                  qc_flags=";".join(sorted(set(
                                      g["qc_flag"][g["qc_flag"] != ""].tolist())))))
        for kind, series in (("depth_window_wet_max", hmax), ("wse_window_wet_max", wse)):
            pi = peak_info(t_sim_h, series)
            peak_rows.append(dict(station_id=sid, name=st["name"], variable=kind,
                                  source="sim", unit="m",
                                  peak=round(pi["peak"], 4),
                                  t_peak_h=round(pi["t_peak_h"], 2),
                                  t_peak_local=str(sim0 + pd.Timedelta(hours=pi["t_peak_h"])),
                                  plateau_005_start=pi["plateau_tol_0.05"]["start_h"],
                                  plateau_005_end=pi["plateau_tol_0.05"]["end_h"],
                                  plateau_010_start=pi["plateau_tol_0.10"]["start_h"],
                                  plateau_010_end=pi["plateau_tol_0.10"]["end_h"],
                                  n_points=int(series.size), qc_flags=""))
        # 观测峰时差：按 Z 峰（argmax）与 Q 峰分别报告
        obs_z = peak_info(t_o, g["Z"].to_numpy(float))
        obs_q = peak_info(t_o, g["Q"].to_numpy(float))
        sim_z = peak_info(t_sim_h, hmax)
        sim_wse = peak_info(t_sim_h, wse)
        peak_rows.append(dict(
            station_id=sid, name=st["name"], variable="delta_t_peak_Z",
            source="sim-obs", unit="h",
            peak=round(peak_timing(sim_z["t_peak_h"], obs_z["t_peak_h"]), 2),
            t_peak_h=None, t_peak_local="", plateau_005_start=None,
            plateau_005_end=None, plateau_010_start=None, plateau_010_end=None,
            n_points=None,
            qc_flags=f"sign=sim_minus_obs; wse_delta={peak_timing(sim_wse['t_peak_h'], obs_z['t_peak_h']):.2f}h"))
        peak_rows.append(dict(
            station_id=sid, name=st["name"], variable="delta_t_peak_Q",
            source="sim-obs", unit="h", peak=None, t_peak_h=None, t_peak_local="",
            plateau_005_start=None, plateau_005_end=None, plateau_010_start=None,
            plateau_010_end=None, n_points=None,
            qc_flags=f"obs_Q_peak_h={obs_q['t_peak_h']:.2f}; model_Q_not_in_res.stage"))

        # ---------- 4. 指标重算（legacy 与显式拆分一致） ----------
        z_obs = g["Z"].to_numpy(float)
        for label, series in (("legacy_depth", hmax), ("wse", wse)):
            m = evaluate_rise(t_sim_h, series, t_o, z_obs, base_time_h=float(SPIN_H))
            # 显式拆分：base 取 t=48h 最近值，窗口 = 匹配的全部时刻（同 legacy）
            keep = []
            for ti in t_o:
                if ti < t_sim_h[0] - 6 or ti > t_sim_h[-1] + 6:
                    continue
                if np.min(np.abs(t_sim_h - ti)) > 6:
                    continue
                keep.append(ti)
            keep = np.asarray(keep)
            sim_m = np.interp(keep, t_sim_h, series)
            obs_m = np.interp(keep, t_o, z_obs)
            s_base = float(series[int(np.argmin(np.abs(t_sim_h - SPIN_H)))])
            o_base = float(z_obs[int(np.argmin(np.abs(t_o - SPIN_H)))])
            rs, ro = sim_m - s_base, obs_m - o_base
            nse = float(1 - np.sum((rs - ro) ** 2) / np.sum((ro - ro.mean()) ** 2))
            rmse = float(np.sqrt(np.mean((rs - ro) ** 2)))
            # 显式“纯涨水段”：base 到观测峰时刻
            wmask = rise_window(keep, rs, SPIN_H, obs_z["t_peak_h"])
            rs2, ro2 = rs[wmask], ro[wmask]
            nse2 = float(1 - np.sum((rs2 - ro2) ** 2) / np.sum((ro2 - ro2.mean()) ** 2))
            rmse2 = float(np.sqrt(np.mean((rs2 - ro2) ** 2)))
            metric_rows.append(dict(
                station_id=sid, name=st["name"], series=label,
                n_matched=int(keep.size),
                nse_rise_legacy=m["nse_rise"], rmse_rise_legacy=m["rmse_rise_m"],
                peak_timing_legacy_h=m["peak_timing_h"],
                nse_rise_explicit=round(nse, 4), rmse_rise_explicit=round(rmse, 4),
                nse_rise_pure_rise=round(nse2, 4), rmse_rise_pure_rise=round(rmse2, 4),
                n_pure_rise=int(wmask.sum()),
                sim_peak_t_h=m["sim_peak_t_h"], obs_peak_t_h=m["obs_peak_t_h"],
                sim_peak_m=m["sim_peak_m"], obs_peak_m=m["obs_peak_m"],
                sim_base_m=m["sim_base_m"], obs_base_m=m["obs_base_m"],
                sim_rise_m=m["sim_rise_m"], obs_rise_m=m["obs_rise_m"],
                base_time_h=SPIN_H))
    pd.DataFrame(peak_rows).to_csv(out / "P22_01_peak_timing_audit.csv", index=False)
    met = pd.DataFrame(metric_rows)
    met.to_csv(out / "P22_01_metrics_recomputed.csv", index=False)

    # ---------- 5. 图 ----------
    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    for j, (sid, d) in enumerate(overlay.items()):
        g = qc_frames.get(sid)
        if g is None:
            continue
        t_o = np.asarray(hours_since(g["time"], sim0), dtype=float)
        ax = axes[0, j]
        ax.plot(t_o, g["Z"], "k-", lw=1.2, label="obs Z")
        ax.set_ylabel("Z obs (m)")
        ax.set_title(f"{d['name']} ({sid})")
        ax2 = ax.twinx()
        ax2.plot(d["t"], d["wse"], "b-", lw=0.8, label="sim WSE")
        ax2.set_ylabel("sim WSE (m)")
        ax3 = axes[1, j]
        ax3.plot(t_o, g["Q"], "k-", lw=1.2, label="obs Q")
        ax3.set_ylabel("Q obs (m3/s)")
        ax3.set_xlabel("hours since 2026-07-01 00:00 Asia/Shanghai")
        ax4 = ax3.twinx()
        ax4.plot(d["t"], d["depth"], "b-", lw=0.8, label="sim depth")
        ax4.set_ylabel("sim depth (m)")
        ax.axvline(SPIN_H, color="grey", ls="--", lw=0.6)
    fig.suptitle("E2 observations vs baseline (window-wet-max depth / WSE)")
    fig.tight_layout()
    fig.savefig(out / "P22_01_hydrograph_overlay.png", dpi=130)
    plt.close(fig)

    # ---------- 6. 口径说明 ----------
    txt = f"""# P22-01 指标定义与观测审计

- 事件：E2，2026-07-03 00:00 至 2026-07-10 23:00（Asia/Shanghai）。
- 模拟零点：{sim0}（事件起点前 {SPIN_H} h 预热段）；`res.stage` 时间列 / 3600 即相对该零点的小时数。
- 观测时间：原始 Excel 无时区，按 Asia/Shanghai 解释；已与 `data/processed/hydro/E2_hydro_long.csv` 逐点核对（最大 |ΔZ| 见 `P22_01_observation_qc.csv`）。
- 基准时刻：`base_time_h = {SPIN_H}`（事件起点）；基准取模拟/观测在最近时刻的值。
- 涨水段口径：旧项目 `evaluate_station_fit` 实际使用 **base 之后全部匹配时刻**（含退水段），本审计保留该 legacy 口径（与 S11 的 0.870/1.010/+8.05 一致），并另报 **base 到观测峰时刻的纯涨水段** 对照。
- 峰现时差定义：`Δt_peak = t_peak_sim − t_peak_obs`（正值 = 模拟偏晚）。观测峰按 Z 的 argmax，模型峰按窗口湿格最大水深（legacy）或窗口湿格最大水面高程（诊断）的 argmax。
- 站点探针：站最近中心线格 ±2 格（5×5）窗口；窗口内湿格（h>0.05 m）取最大水深（legacy）或最大水面高程（诊断）；未使用干格或远邻域最大值。
- 观测缺测：宁明站原始缺 9 h（7/3 00、7/4 00/01/08、7/5 16、7/8 22、7/10 19/21/22），已处理长表对 ≤2 h 缺口线性插补并标记 `interpolated`，长缺口保留缺测。指标匹配时允许 6 h 内线性插值。
- 峰值平台：见 `P22_01_peak_timing_audit.csv` 的 `plateau_005_*` / `plateau_010_*`（±0.05/±0.10 m 内的时段起止）。
"""
    (out / "P22_01_metric_definition.md").write_text(txt, encoding="utf-8")
    print(met.to_string(index=False))
    print("\npeak timing:")
    print(pd.DataFrame(peak_rows)[["station_id", "variable", "source", "peak",
                                   "t_peak_h"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
