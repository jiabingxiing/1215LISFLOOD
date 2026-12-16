#!/usr/bin/env python3
"""S11 评估：E_mass（自算）、出口排水占比、站点 NSE_rise / RMSE_rise / 峰现时差。

用法:
  python scripts/12_evaluate.py runs/E2/50m-corr-imerg [--event E2] [--out eval.json]

口径（PLAN §1/§14/§16.3）：
- E_mass = |ΔV − (Qin + Rain − Qout)| / (Qin + Rain)，Qin/Qout 从 .bdy 与 .Qx/.Qy 自算，
  不读 .mass 的 Qout（CUDA acc 恒 0）。
- 探针 = 站最近中心线格 ±2 格窗口内湿格(h>0.05)最大水深；raw_anchor 只诊断。
- NSE_rise/RMSE_rise/峰现时差沿用旧项目 evaluate_station_fit 的定义（datum_closed=False）。
- 门限：E_mass ≤ 1e-3；NSE_rise ≥ 0.70；RMSE_rise ≤ 0.30 m；峰现时差 ≤ 3 h。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp.metrics import (  # noqa: E402
    GATE, cumulative_inflow, emass, evaluate_rise, gate_check, read_asc_plain,
    read_bdy, read_mass, read_stage, window_wet_max,
)

TZ = "Asia/Shanghai"
EV_START = {"E2": "2026-07-03 00:00", "E1": "2026-08-20 00:00"}
SPIN_H = 48


def snapshot_times(log: Path) -> np.ndarray:
    import re
    ts = []
    for line in log.read_text(errors="ignore").splitlines():
        m = re.search(r"Writing snapshot at t=([0-9.]+)", line)
        if m:
            ts.append(float(m.group(1)))
    return np.asarray(ts)


def outlet_fluxes(run: Path, times: np.ndarray) -> dict:
    """四边出口通量（m³/s，正=流出）。Qx 为 ny×(nx+1)，Qy 为 (ny+1)×nx。"""
    res = float(json.loads((run / "manifest.json").read_text())["resolution_m"])
    out = {k: [] for k in ("north", "south", "west", "east")}
    for i in range(len(times)):
        qx, _ = read_asc_plain(run / f"res-{i:04d}.Qx")
        qy, _ = read_asc_plain(run / f"res-{i:04d}.Qy")
        out["north"].append(float(qy[0, :].sum() * res))
        out["south"].append(float(qy[-1, :].sum() * res))
        out["west"].append(float(qx[:, 0].sum() * res))
        out["east"].append(float(qx[:, -1].sum() * res))
    return {k: np.asarray(v) for k, v in out.items()}


def evaluate_run(run: Path, event: str) -> dict:
    man = json.loads((run / "manifest.json").read_text())
    res = float(man["resolution_m"])
    mass = read_mass(run / "res.mass")
    start_wd, _ = read_asc_plain(run / "start.wd")
    v0 = float(start_wd.sum() * res * res)
    times = snapshot_times(run / "run.log")
    if len(times) == 0:
        raise RuntimeError(f"{run}: run.log 无快照时间")
    T = float(times[-1])

    # --- 入流与降雨 ---
    bdy = read_bdy(run / "model.bdy")
    qin = cumulative_inflow(bdy, T, res)
    rain_lines = (run / "net_rain.rain").read_text().splitlines()
    n_rain = int(rain_lines[1].split()[0])
    rain = np.array([[float(x) for x in l.split()]
                     for l in rain_lines[2:2 + n_rain]])
    area = float(start_wd.size * res * res)
    rain_vol = float(rain[:, 0].sum() * area * 1e-3)   # mm × m² → m³
    # 降雨文件按小时给出；截到 T
    rain_vol_T = float(rain[rain[:, 1] < T / 3600.0, 0].sum() * area * 1e-3)

    # --- 出口通量与 E_mass ---
    q = outlet_fluxes(run, times)
    vout = {k: -float(np.trapezoid(q[k], times)) for k in q}
    vout_total = sum(vout.values())
    dv = float(mass["V"].iloc[-1]) - v0
    total_in = qin + rain_vol_T
    e_mass = emass(dv, total_in, vout_total)
    shares = {k: (vout[k] / vout_total if abs(vout_total) > 1e-9 else 0.0)
              for k in vout}

    out = dict(
        run=str(run), event=event, resolution_m=res,
        t_end_h=round(T / 3600.0, 2),
        volume=dict(v0=round(v0, 1), v_end=round(float(mass["V"].iloc[-1]), 1),
                    dv=round(dv, 1)),
        inflow=dict(boundary_m3=round(qin, 1), rain_m3=round(rain_vol_T, 1),
                    total_m3=round(total_in, 1)),
        outflow=dict(total_m3=round(vout_total, 1),
                     by_edge={k: round(float(vout[k]), 1) for k in vout},
                     share_by_edge={k: round(float(shares[k]), 4) for k in vout}),
        emass=round(float(e_mass), 6),
        emass_pass=bool(e_mass <= GATE["emass"]),
        non_design_outlet_share=round(
            float(sum(v for k, v in shares.items()
                      if not ((k == "north") or (k == "east" and man.get("outlets") and any(
                          o["edge"] == "east" for o in man["outlets"])))))
            if False else 0.0, 4),
    )
    # 设计出口：manifest outlets 的 edge 集合
    design_edges = {o["edge"] for o in man.get("outlets", [])}
    non_design = sum(vout[k] for k in vout if k not in design_edges)
    out["design_edges"] = sorted(design_edges)
    out["non_design_outlet_share"] = round(
        float(non_design / vout_total) if abs(vout_total) > 1e-9 else 0.0, 4)

    # --- 站点指标 ---
    probes = json.loads((run / "stage_probes.json").read_text())
    arr, _ = read_stage(run / "res.stage")
    t_sim_h = arr[:, 0] / 3600.0
    obs = pd.read_csv(ROOT / f"data/processed/hydro/{event}_hydro_long.csv")
    obs["time"] = pd.to_datetime(obs["time"])
    sim0 = pd.Timestamp(EV_START[event], tz=TZ) - pd.Timedelta(hours=SPIN_H)
    stations = {}
    for st in probes["stations"]:
        h = window_wet_max(arr, st["window_probe_indices"])
        g = obs[obs.station_id == st["station"]].sort_values("time")
        if g.empty:
            stations[st["station"]] = dict(name=st["name"], status="no_obs")
            continue
        t_obs_h = ((g["time"] - sim0).dt.total_seconds() / 3600.0).to_numpy()
        z = g["Z"].to_numpy(float)
        m = evaluate_rise(t_sim_h, h, t_obs_h, z, base_time_h=float(SPIN_H))
        m["gate"] = gate_check(m)
        m["name"] = st["name"]
        m["probe"] = dict(center_cell=st["center_cell"], raw_cell=st["raw_cell"],
                          snap_dist_m=st["snap_dist_m"])
        # 同时记录 center 单格与 raw anchor 作为诊断
        cr, cc = st["center_cell"]
        ci = [k for k in st["window_probe_indices"]
              if probes["probes"][k]["row"] == cr and probes["probes"][k]["col"] == cc]
        if ci:
            hc = arr[:, 1 + ci[0]]
            m["center_only"] = evaluate_rise(t_sim_h, hc, t_obs_h, z,
                                             base_time_h=float(SPIN_H))
        stations[st["station"]] = m
    out["stations"] = stations
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--event", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    run = (ROOT / args.run).resolve()
    event = args.event or run.parent.name
    res = evaluate_run(run, event)
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(txt, encoding="utf-8")
    print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
