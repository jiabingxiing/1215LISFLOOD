#!/usr/bin/env python3
"""S7：净雨（SCS-CN 与 Green-Ampt 两种损失假设）→ LISFLOOD .rain 文件。

模型 rainfall 单位（S1 实测确认，见 reports/benchmarks.md）：rainfall 文件
给出 mm/h，ACC 求解器按 rain_rate*dt 加到水深（dt 秒），故内部等价于
m/s → 需要把 mm/h 除以 3.6e6。本脚本输出 mm/h，并由 case.py 写入 .par 时
保持原值；单位实测在 S10 闭域降雨基准中再核验。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import json

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.io import write_json
from lfp.losses import green_ampt, scs_net_rain

ROOT = Path(__file__).resolve().parents[1]
SPIN_DAYS = {"E2": 2, "E1": 2}   # 事件前 48 h 预热


def write_rain(path, series, header):
    """写 LISFLOOD .rain：注释行 + 点数/单位行 + `值<TAB>时间`。

    单位 mm/h（input.cpp:2157-2159 LoadRain 除以 1000*3600、CUDA acc
    Rainfall_uniform.h 同样 /3600000）。

    **末端约定（S10 实测，reports/solver_findings_s10.md）**：CUDA acc 只在
    `[t_first, t_last]` 施加降雨，`t_last` 之后为 0；单点文件 = 零降雨。
    故这里在 t = N 追加一个末端点（值=末时刻值），使 [0, N] 全时段有雨；
    否则最后一个小时会静默无雨。
    """
    with open(path, "w", encoding="ascii") as f:
        f.write(header + "\n")
        f.write(f"{len(series) + 1} hours\n")
        for h, v in enumerate(series):
            f.write(f"{float(v):.4f}\t{h}\n")
        f.write(f"{float(series[-1]):.4f}\t{len(series)}\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--forcing-dir", default="data/processed/forcing")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--event", default="both", choices=["E2", "E1", "both"],
                    help="PLAN23 P23-09：仅处理一个事件（扩展分支只需 E2）")
    args = ap.parse_args()
    out = ROOT / args.forcing_dir
    out2 = ROOT / args.out_dir if args.out_dir else out
    out.mkdir(parents=True, exist_ok=True)
    # 观测净径流深度（由 E2/E1 实测流量过程线积分得到，见 reports/rainfall.md）
    OBS_NET = {"E2": 136.5, "E1": 470.5}
    CN_BY_EVENT = {"E2": 65.0, "E1": 65.0}   # E2 标定；E1 冻结沿用
    summary = {}
    events = ["E2", "E1"] if args.event == "both" else [args.event]
    for ev in events:
        sources = {}
        # ---- 源 1：IMERG Late（基线）----
        fi = out / f"{ev}_imerg.rain"
        assert fi.exists(), f"缺少 {fi}，先运行 scripts/07_imerg.py"
        p_im = np.loadtxt(fi, skiprows=2)[:, 0]
        sources["imerg"] = p_im
        # ---- 源 2：ERA5（对照）----
        z = np.load(ROOT / f"data/raw/era5/{ev}/{ev}_hourly.npz")
        p_er = np.asarray(z["p_mean"], dtype=float)
        sources["era5"] = p_er
        assert len(p_im) == len(p_er), f"{ev} 两源长度不一致 {len(p_im)} vs {len(p_er)}"

        summary[ev] = {"obs_net_runoff_mm": OBS_NET[ev], "cn_scs": CN_BY_EVENT[ev],
                       "sources": {}}
        for src, p in sources.items():
            tot = float(p.sum())
            nets = {
                "rain_total": p,
                "net_scs": scs_net_rain(p, cn=CN_BY_EVENT[ev]),
                "net_ga": green_ampt(p),
            }
            for name, net in nets.items():
                fn = out2 / f"{ev}_{src}_{name}.rain"
                write_rain(fn, net,
                           f"# rainfall (mm/h) area-mean AOI, source={src.upper()}, "
                           f"loss={name}, {ev}")
                print(f"{ev} {src:5s} {name:11s} n {len(net)} total {net.sum():7.1f} mm")
            summary[ev]["sources"][src] = {
                "total_mm": round(tot, 1),
                "net_scs_mm": round(float(nets["net_scs"].sum()), 1),
                "net_ga_mm": round(float(nets["net_ga"].sum()), 1),
                "max_hourly_mm_h": round(float(p.max()), 2),
                "scs_vs_obs_ratio": round(float(nets["net_scs"].sum()) / OBS_NET[ev], 2),
            }
        # 兼容旧命名（评估脚本可能仍读 <EV>_rain_total.rain 等，用 IMERG 为准）
        for name in ("rain_total", "net_scs", "net_ga"):
            write_rain(out / f"{ev}_{name}.rain", nets[name],
                       f"# alias of {ev}_imerg_{name}.rain (IMERG baseline), {ev}")
        spin = SPIN_DAYS[ev] * 24
        (out / f"{ev}_window.json").write_text(
            f'{{"spinup_hours": {spin}, "event_start_index": {spin}, '
            f'"n_hours": {len(p_im)}}}\n', encoding="utf-8")
    write_json(out / "forcing_summary.json", summary)
    print("\n" + json.dumps(summary, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
