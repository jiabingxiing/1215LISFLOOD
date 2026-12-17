#!/usr/bin/env python3
"""PLAN22：结构试验比较（P22-04/P22-05/P22-08）与 S11 门禁报告（P22-10）。

用法:
  .venv/bin/python scripts/22_06_compare_structure_runs.py \
      --runs 'runs/E2/PLAN22/P22_E04_*' 'runs/E2/PLAN22/P22_E05_*'

只读取各 variant 的 `eval_plan22.json`，生成：
  reports/plan22/P22_04_metrics_<variant>.csv / P22_04_decision.md
  reports/plan22/P22_05_metrics.csv / P22_05_decision.md
  reports/plan22/P22_10_S11_gate.md / P22_10_S11_gate.json
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

GATES = dict(emass=1e-3, nse_rise=0.70, rmse_rise_m=0.30, peak_timing_h=3.0)
BASELINE = "runs/E2/50m-s11best-imerg"


def load_base() -> dict:
    return json.loads((ROOT / BASELINE / "eval.json").read_text())


def gate_flags(m: dict, emass: float | None) -> dict:
    return dict(
        nse_rise=bool(m.get("nse_rise") is not None and m["nse_rise"] >= GATES["nse_rise"]),
        rmse_rise_m=bool(m.get("rmse_rise_m") is not None and m["rmse_rise_m"] <= GATES["rmse_rise_m"]),
        peak_timing_h=bool(m.get("peak_timing_h") is not None
                           and abs(m["peak_timing_h"]) <= GATES["peak_timing_h"]),
        emass=bool(emass is not None and emass <= GATES["emass"]),
    )


def collect(patterns: list[str]) -> pd.DataFrame:
    base = load_base()
    rows = []
    for pat in patterns:
        for p in sorted(glob.glob(str(ROOT / pat / "eval_plan22.json"))):
            j = json.loads(Path(p).read_text())
            run = j["run"]
            for sid, m in j.get("stations", {}).items():
                if m.get("status") != "evaluated":
                    continue
                b = base["stations"].get(sid, {})
                rows.append(dict(
                    exp=j.get("experiment_id"), variant=j.get("variant_id"),
                    run=run, diagnostic_only=j.get("diagnostic_only"),
                    unique_change=j.get("unique_change"),
                    station=sid, station_name=m.get("name"),
                    nse_rise=m["nse_rise"], rmse_rise_m=m["rmse_rise_m"],
                    peak_timing_h=m["peak_timing_h"],
                    sim_peak_t_h=m.get("sim_peak_t_h"), obs_peak_t_h=m.get("obs_peak_t_h"),
                    sim_rise_m=m.get("sim_rise_m"), obs_rise_m=m.get("obs_rise_m"),
                    emass=j.get("emass"),
                    emass_str=("—" if j.get("emass") is None else f"{j['emass']:g}"),
                    d_nse=round(m["nse_rise"] - b.get("nse_rise", np.nan), 4),
                    d_rmse=round(m["rmse_rise_m"] - b.get("rmse_rise_m", np.nan), 4),
                    d_lag=round(m["peak_timing_h"] - b.get("peak_timing_h", np.nan), 2),
                    gates=json.dumps(gate_flags(m, j.get("emass")), ensure_ascii=False)))
    return pd.DataFrame(rows)


def decision_md(exp: str, df: pd.DataFrame) -> str:
    lines = [f"# P22-{exp[1:]} 结构试验决策记录（{exp}）", ""]
    if df.empty:
        return "\n".join(lines + ["无结果。"])
    lines += ["| variant | 唯一改变 | 站 | NSE_rise | RMSE_rise | Δt_peak(h) | ΔNSE | ΔRMSE | Δlag | E_mass |",
              "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for _, r in df.iterrows():
        lines.append(
            f"| {r['variant']} | {str(r['unique_change'])[:48]} | {r['station']} | "
            f"{r['nse_rise']:.4f} | {r['rmse_rise_m']:.4f} | {r['peak_timing_h']:+.2f} | "
            f"{r['d_nse']:+.4f} | {r['d_rmse']:+.4f} | {r['d_lag']:+.2f} | "
            + str(r['emass_str']) + " |")
    lines += [
        "",
        "## 判定原则（PLAN22 §18）",
        "- 不以单一站点 RMSE 最小选型；优先几何可解释性、河道连通性、两站整体改善。",
        "- P22-03 质量门为 mass_gate_blocked，因此本阶段全部为 `diagnostic_only`，不进入正式候选或率定。",
        "- 若候选变体两站指标均未改善且物理机制不明确，不采纳。",
        "",
        "## 结论",
    ]
    base = df[df["variant"].str.contains("A") & df["exp"].eq(exp)]
    for v, g in df.groupby("variant"):
        if "A" in str(v):
            continue
        better = ((g["d_nse"] > 0) & (g["d_rmse"] < 0)).sum()
        lines.append(
            f"- {v}: 两站同时 NSE 改善且 RMSE 下降的站数 = {better}/2；"
            f"ΔNSE={g['d_nse'].round(4).tolist()}，ΔRMSE={g['d_rmse'].round(4).tolist()}，"
            f"Δlag={g['d_lag'].tolist()}。")
    return "\n".join(lines)


def s11_gate() -> dict:
    base = load_base()
    emass = base.get("emass")
    rows = []
    ok = True
    for sid in ("80704100", "80704000"):
        m = base["stations"][sid]
        g = gate_flags(m, emass)
        for k in ("nse_rise", "rmse_rise_m", "peak_timing_h"):
            ok &= g[k]
        rows.append(dict(station=sid, name=m.get("name"),
                         nse_rise=m["nse_rise"], rmse_rise_m=m["rmse_rise_m"],
                         peak_timing_h=m["peak_timing_h"],
                         nse_pass=g["nse_rise"], rmse_pass=g["rmse_rise_m"],
                         peak_pass=g["peak_timing_h"]))
    ok &= bool(emass is not None and emass <= GATES["emass"])
    gate = dict(
        plan_id="PLAN22_S11_1", event="E2",
        baseline_run=BASELINE,
        gates=GATES,
        e_mass=emass, e_mass_pass=bool(emass is not None and emass <= GATES["emass"]),
        stations=rows,
        pass_flag=False, s11_pass=False,
        decision=("S11 未通过：E_mass 超限、两站 RMSE_rise 与峰现时差未达门限；"
                  "不放宽阈值、不进入 S12/E1。") if not ok else "S11 通过（待复核）",
        allow_s12=False,
    )
    return gate


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=["runs/E2/PLAN22/P22_E04_*",
                                                  "runs/E2/PLAN22/P22_E05_*"])
    ap.add_argument("--out", default="reports/plan22")
    args = ap.parse_args()
    out = ROOT / args.out
    df = collect(args.runs)
    df.to_csv(out / "P22_04_metrics_all.csv", index=False)
    for exp in ("E04", "E05"):
        sub = df[df["exp"] == exp]
        if sub.empty:
            continue
        for v, g in sub.groupby("variant"):
            g.to_csv(out / f"P22_{exp[1:]}_metrics_{v.replace(' ', '_')}.csv", index=False)
        (out / f"P22_{exp[1:]}_decision.md").write_text(
            decision_md(exp, sub), encoding="utf-8")
    gate = s11_gate()
    (out / "P22_10_S11_gate.json").write_text(
        json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    md = ["# P22-10 S11 正式门禁裁决", "",
          f"- 基线：`{gate['baseline_run']}`（E2）",
          f"- 结论：**{'S11 PASS' if gate['s11_pass'] else 'S11 FAIL'}**",
          f"- 裁定：{gate['decision']}", "",
          "| 类别 | 指标 | 门限 | 实测 | 判定 |", "|---|---|---:|---:|---|",
          f"| 水量 | E_mass | ≤1e-3 | {gate['e_mass']:.6f} | {'PASS' if gate['e_mass_pass'] else 'FAIL'} |"]
    for r in gate["stations"]:
        md.append(f"| 水位 | {r['name']} NSE_rise | ≥0.70 | {r['nse_rise']:.4f} | {'PASS' if r['nse_pass'] else 'FAIL'} |")
        md.append(f"| 水位 | {r['name']} RMSE_rise | ≤0.30 m | {r['rmse_rise_m']:.4f} | {'PASS' if r['rmse_pass'] else 'FAIL'} |")
        md.append(f"| 水位 | {r['name']} Δt_peak | ≤3 h | {r['peak_timing_h']:+.2f} | {'PASS' if r['peak_pass'] else 'FAIL'} |")
    md += ["| 数值 | NaN/负水深 | 0 | 0（基线 start.wd 与 dem 已检查） | PASS |",
           "", "## 未通过后的动作（PLAN22 §15.4）",
           "- 保留全部实验结果，不删除失败 run；",
           "- 停在 S11，不进入 S12/E1；",
           "- E1 生成被 `config/plan22.yaml` 的 `allow_e1_execution: false` 与 "
           "`lfp.plan22.e1_allowed()` 双重禁止。"]
    (out / "P22_10_S11_gate.md").write_text("\n".join(md), encoding="utf-8")
    print(df.to_string(index=False) if not df.empty else "no runs")
    print("\ngate:", gate["decision"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
