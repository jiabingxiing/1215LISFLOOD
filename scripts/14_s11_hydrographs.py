#!/usr/bin/env python3
"""S11 站点水位过程线图：观测 vs s11best(IMERG) vs s11best(ERA5)，基准对齐。

只读 `res.stage` 与 `stage_probes.json`；`corr7` 的求解器输出已删除，
故本图不再画 corr7（其评分在 `reports/s11_calibration_grid.csv`）。

用法: python scripts/14_s11_hydrographs.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.metrics import read_stage, window_wet_max  # noqa: E402

plt.rcParams["font.family"] = ["Noto Serif CJK JP", "Noto Serif CJK SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

RUNS = {
    "s11best (IMERG, n0.030/kf0.8/D0.75)": "runs/E2/50m-s11best-imerg",
    "s11best (ERA5, n0.030/kf0.8/D0.75)": "runs/E2/50m-s11best-era5",
}
STATIONS = ["80704100", "80704000"]
SPIN_H = 48.0
BASE_H = 48.0


def sim_series(run: Path) -> dict:
    arr, _ = read_stage(run / "res.stage")
    pr = json.loads((run / "stage_probes.json").read_text())
    t = arr[:, 0] / 3600.0
    out = {}
    for st in pr["stations"]:
        h = window_wet_max(arr, st["window_probe_indices"])
        out[st["station"]] = (t, h)
    return out


def main() -> int:
    obs = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv", dtype={"station_id": str})
    obs["time"] = pd.to_datetime(obs["time"])
    sim0 = pd.Timestamp("2026-07-03 00:00", tz="Asia/Shanghai") - pd.Timedelta(hours=SPIN_H)

    sims = {k: sim_series(ROOT / v) for k, v in RUNS.items()}
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.4))
    for ax, sid in zip(axes, STATIONS):
        g = obs[obs.station_id == sid].sort_values("time")
        t_obs = ((g["time"] - sim0).dt.total_seconds() / 3600.0).to_numpy()
        z = g["Z"].to_numpy(float)
        name = g["name"].iloc[0]
        zb = float(np.interp(BASE_H, t_obs, z))
        ax.plot(t_obs, z, "k-", lw=1.6, label="观测 Z")
        for label, d in sims.items():
            t, h = d[sid]
            hb = float(np.interp(BASE_H, t, h))
            ax.plot(t, h - hb + zb, lw=1.4, label=f"{label}（基准对齐）")
        ax.set_title(f"{name} ({sid})")
        ax.set_xlabel("模型时间 (h, 7/1 00:00 起)")
        ax.set_ylabel("水位 Z (m)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.tight_layout()
    out = ROOT / "reports/figures/s11_hydrographs_imerg_era5.png"
    fig.savefig(out, dpi=150)
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
