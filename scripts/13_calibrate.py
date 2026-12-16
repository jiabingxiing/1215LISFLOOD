#!/usr/bin/env python3
"""S11 参数率定：PLAN §15 参数网格扫描（快速版，只留 res.stage/res.mass）。

设计：
  * 用 `--saveint 1e9` 关闭 .wd 快照（率定只需站水位 res.stage 与质量 res.mass），
    每个算例从 14 GB 降到 < 0.5 GB，2–3 min 跑完 240 h。
  * 初始场统一用 `runs/E2/50m-corr6-spin/start_steady.wd`（PLAN §12.4 稳态预热末态，
    n_c=0.035/k_f=1.0/D=1.0 下漂移 0.0042 m/日）；事件算例自带 48 h 预热，会自行
    适应参数变化。最终选中的参数组合会**重新跑**对应参数的稳态预热再出正式算例。
  * 因子（PLAN §15）：
      n_c ∈ {0.030, 0.035, 0.040, 0.050}
      k_f ∈ {0.8, 1.0, 1.2}
      D scale ∈ {0.75, 1.0, 1.25}
      loss ∈ {rain_total(无损失), net_scs(中等), net_ga(高)}
    垂向偏移 Δ 不进入动力计算：它是逐站基准差，对 `NSE_rise`/`RMSE_rise`
    这类「相对涨水」指标精确抵消（base 与序列同时平移），故只作诊断，
    不作为率定因子（详见 reports/datum.md）。
  * 目标：宁明县城 + 宁明的 NSE_rise / RMSE_rise / 峰现时差（PLAN §15.3）。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.metrics import read_stage, window_wet_max, evaluate_rise, gate_check  # noqa: E402

TZ = "Asia/Shanghai"
SPIN_WD = ROOT / "runs/E2/50m-corr6-spin/start_steady.wd"
SOLVER = ROOT / "models/lisflood-fp-8.3/build/lisflood"
OUT = ROOT / "runs/E2/calib"


def sim0():
    return pd.Timestamp("2026-07-03 00:00", tz=TZ) - pd.Timedelta(hours=48)


def load_obs():
    obs = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv",
                      dtype={"station_id": str}, parse_dates=["time"])
    s0 = sim0()
    out = {}
    for sid in ("80704100", "80704000"):
        g = obs[obs.station_id == sid].sort_values("time")
        t = ((g["time"] - s0).dt.total_seconds() / 3600.0).to_numpy()
        out[sid] = (t, g["Z"].to_numpy(float), g["name"].iloc[0])
    return out


def evaluate_stage(run: Path, obs: dict) -> dict:
    arr, _ = read_stage(run / "res.stage")
    t_h = arr[:, 0] / 3600.0
    pr = json.loads((run / "stage_probes.json").read_text())
    res = {}
    for st in pr["stations"]:
        sid = st["station"]
        if sid not in obs:
            continue
        h = window_wet_max(arr, st["window_probe_indices"])
        t_o, z_o, name = obs[sid]
        m = evaluate_rise(t_h, h, t_o, z_o, base_time_h=48.0)
        m["gate"] = gate_check(m)
        m["name"] = name
        res[sid] = m
    return res


def run_one(tag: str, nc: float, kf: float, dscale: float, rain: str,
            saveint: float = 1e9, gpu: int = 2) -> dict:
    d = ROOT / f"runs/E2/50m-{tag}-imerg"
    if (d / "res.stage").exists() and (d / "res.mass").exists():
        return dict(tag=tag, skipped=True)
    if d.exists():
        import shutil
        shutil.rmtree(d)
    cmd = [str(ROOT / ".venv/bin/python"), str(ROOT / "scripts/09_case.py"),
           "--event", "E2", "--res", "50", "--tag", tag, "--source", "imerg",
           "--rain", rain, "--nc", f"{nc:g}", "--kf", f"{kf:g}",
           "--dscale", f"{dscale:g}", "--saveint", f"{saveint:g}",
           "--elevoff", "--start-wd", str(SPIN_WD)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return dict(tag=tag, error=r.stderr[-800:])
    t0 = time.time()
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu))
    with open(d / "run.log", "w") as fh:
        p = subprocess.run([str(SOLVER), "-v", "run.par"], cwd=d, env=env,
                           stdout=fh, stderr=subprocess.STDOUT)
    wall = time.time() - t0
    if p.returncode != 0:
        return dict(tag=tag, error=f"solver rc={p.returncode}", wall_s=wall)
    obs = load_obs()
    ev = evaluate_stage(d, obs)
    out = dict(tag=tag, n_c=nc, k_f=kf, dscale=dscale, rain=rain, wall_s=round(wall, 1))
    for sid, m in ev.items():
        out[sid] = dict(nse=m["nse_rise"], rmse=m["rmse_rise_m"],
                        peak=m["peak_timing_h"], sim_peak_t=m["sim_peak_t_h"],
                        obs_peak_t=m["obs_peak_t_h"],
                        sim_rise=m["sim_rise_m"], obs_rise=m["obs_rise_m"],
                        sim_base=m["sim_base_m"], pass_all=all(m["gate"].values()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="screen",
                    choices=["screen", "grid", "single", "focus", "loss"])
    ap.add_argument("--tag", default=None)
    ap.add_argument("--nc", type=float, default=0.035)
    ap.add_argument("--kf", type=float, default=1.0)
    ap.add_argument("--dscale", type=float, default=1.0)
    ap.add_argument("--rain", default="net_scs")
    ap.add_argument("--gpu", type=int, default=2)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    if args.mode == "single":
        tag = args.tag or f"nc{args.nc:g}_kf{args.kf:g}_d{args.dscale:g}_{args.rain}"
        r = run_one(tag, args.nc, args.kf, args.dscale, args.rain, gpu=args.gpu)
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0

    combos = []
    if args.mode == "screen":
        base = dict(nc=0.035, kf=1.0, dscale=1.0, rain="net_scs")
        combos.append(("calib_base", base))
        for nc in (0.030, 0.040, 0.050):
            combos.append((f"calib_nc{nc:g}", dict(base, nc=nc)))
        for kf in (0.8, 1.2):
            combos.append((f"calib_kf{kf:g}", dict(base, kf=kf)))
        for ds in (0.75, 1.25):
            combos.append((f"calib_d{ds:g}", dict(base, dscale=ds)))
        combos.append(("calib_rain_total", dict(base, rain="rain_total")))
        combos.append(("calib_net_ga", dict(base, rain="net_ga")))
    elif args.mode == "loss":
        # 第三轮：在最优 (n_c=0.030, D=0.75, k_f=0.8) 邻域内组合三种净雨口径，
        # 检验「县城涨水高估」是否由净雨体积驱动（PLAN §15 初损/下渗轴）。
        for rain in ("net_scs", "net_ga", "rain_total"):
            combos.append((f"calib_l_nc0.03_kf0.8_d0.75_{rain}",
                           dict(nc=0.030, kf=0.8, dscale=0.75, rain=rain)))
        for rain in ("net_ga", "rain_total"):
            combos.append((f"calib_l_nc0.03_kf1_d1_{rain}",
                           dict(nc=0.030, kf=1.0, dscale=1.0, rain=rain)))
    elif args.mode == "focus":
        # PLAN §15.2「逐步收缩」：screen 已锁定 n_c=0.030 最优（县城 NSE 0.538→0.752）。
        # 在此邻域内组合 k_f 与 D 缩放，检查是否有组合能同时过三门限。
        for kf in (0.8, 1.0):
            for ds in (0.75, 1.0, 1.25):
                combos.append((f"calib_f_nc0.03_kf{kf:g}_d{ds:g}",
                               dict(nc=0.030, kf=kf, dscale=ds, rain="net_scs")))
    else:  # full grid
        for nc in (0.030, 0.035, 0.040, 0.050):
            for kf in (0.8, 1.0, 1.2):
                for ds in (0.75, 1.0, 1.25):
                    combos.append((f"calib_g_nc{nc:g}_kf{kf:g}_d{ds:g}",
                                   dict(nc=nc, kf=kf, dscale=ds, rain="net_scs")))

    results = []
    for tag, c in combos:
        t0 = time.time()
        r = run_one(tag, c["nc"], c["kf"], c["dscale"], c["rain"], gpu=args.gpu)
        results.append(r)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        (OUT / "calib_results.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
