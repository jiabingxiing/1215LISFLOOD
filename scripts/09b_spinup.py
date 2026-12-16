#!/usr/bin/env python3
"""S11 预检：按 PLAN §12.4 做「恒定低流量稳态预热」，产出 start_steady.wd。

PLAN §12.4 原文：
  「以事件起点前 48 h 的低流量做**稳态预热**（恒定 Q 跑 2–3 天至水位漂移
    < 0.01 m/日），把末态 `.wd` 作为 `startfile`」

旧实现把事件前 48 h 的**真实（被钳制的）低流量**直接接在事件上跑，没有做
恒定流量稳态预热。S11 实测（/tmp/spin_test，240 h 恒定 206+1140 m³/s）：
  县城 24 h 7.53 m → 48 h 7.53 m → 120 h 8.56 m → 240 h 8.56 m（48 h 时**未稳态**）
  宁明 48 h 6.36 m → 96 h 6.47 m → 240 h 6.47 m
48 h 时县城水位还差约 1 m，基准偏低 → 「涨水」被高估（11.7 m vs 观测 7.86 m）、
峰值时刻被推迟（+12 h）。所以必须先跑到稳态，再把末态作为事件算例的 startfile。

做法：
  1. 复制事件算例的 dem.asc / manning.asc / model.bci / start.wd（平水面初场）
     到 runs/<EV>/<res>m-<tag>-spin/；
  2. model.bdy 用**事件起始时刻（t=0）的入流值**写成常数序列；
  3. net_rain.rain 全 0（预热期不施加降雨；PLAN §12.4 只要求低流量水力平衡）；
  4. sim_time = spin_hours（默认 144 h），saveint=1800 便于诊断漂移；
  5. 运行求解器；用 res.stage 检查最后 24 h 的水位漂移是否 < 0.01 m/日
     （两个验证站：县城 80704100、宁明 80704000，窗口湿格最大水深）；
  6. 把末态 res-XXXX.wd 复制为 start_steady.wd（供 09_case.py --start-wd 使用）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.metrics import read_stage, window_wet_max  # noqa: E402

SOLVER = ROOT / "models/lisflood-fp-8.3/build/lisflood"


def parse_bdy_const(path: Path) -> dict[str, float]:
    """读事件算例的 model.bdy，返回每段 t=0 的值（QVAR 单宽 m²/s）。"""
    lines = path.read_text().splitlines()
    out = {}
    i = 1
    while i < len(lines):
        name = lines[i].strip()
        if not name:
            i += 1
            continue
        n = int(lines[i + 1].split()[0])
        v0 = float(lines[i + 2].split()[0])
        out[name] = v0
        i += 2 + n
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True,
                    help="事件算例目录（如 runs/E2/50m-corr6-imerg）")
    ap.add_argument("--tag", default=None, help="spin 目录 tag，缺省用算例 tag")
    ap.add_argument("--hours", type=float, default=144.0, help="预热时长 h")
    ap.add_argument("--drift-tol", type=float, default=0.01,
                    help="稳态判据：最后 24 h 水位漂移 m/日（PLAN §12.4）")
    ap.add_argument("--run", action="store_true", help="构建后直接运行")
    ap.add_argument("--gpu", default="2")
    args = ap.parse_args()

    case = (ROOT / args.case).resolve()
    man = json.loads((case / "manifest.json").read_text())
    ev = man["event"]
    res = float(man["resolution_m"])
    tag = args.tag or case.name
    spin = case.parent / f"{tag}-spin"
    spin.mkdir(parents=True, exist_ok=True)

    # 1) 复制静态输入
    for f in ("dem.asc", "manning.asc", "model.bci", "start.wd",
              "stage.stage", "stage_probes.json"):
        src = case / f
        if src.exists():
            shutil.copy2(src, spin / f)

    # 2) 常数低流量边界（事件 t=0 的入流值）
    b0 = parse_bdy_const(case / "model.bdy")
    nrows = int(round(args.hours)) + 1
    lines = ["# constant low-flow spinup boundary (PLAN 12.4)"]
    for name, v in b0.items():
        lines.append(name)
        lines.append(f"{nrows} seconds")
        for k in range(nrows):
            lines.append(f"{v:.6f}\t{k * 3600.0:.1f}")
    (spin / "model.bdy").write_text("\n".join(lines) + "\n", encoding="ascii")

    # 3) 零降雨
    nrain = nrows
    with open(spin / "net_rain.rain", "w", encoding="ascii") as fh:
        fh.write("# zero rainfall during spinup (PLAN 12.4 low-flow hydraulic balance)\n")
        fh.write(f"{nrain} hours\n")
        for k in range(nrain):
            fh.write(f"0.0000\t{k}\n")

    # 4) run.par
    pars = (case / "run.par").read_text().splitlines()
    keep = []
    for l in pars:
        k = l.split("\t")[0].strip()
        if k in ("sim_time", "saveint", "maxint", "initial_tstep", "massint",
                 "qoutput"):
            continue
        keep.append(l)
    keep.append(f"sim_time\t{int(args.hours * 3600)}")
    keep.append(f"maxint\t{int(args.hours * 3600)}")
    keep.append("saveint\t1800")
    keep.append("massint\t60")
    # initial_tstep 沿用事件算例（同一初场与网格）
    for l in pars:
        if l.startswith("initial_tstep"):
            keep.append(l)
            break
    (spin / "run.par").write_text("\n".join(keep) + "\n", encoding="ascii")
    print(f"[spin] {spin}  hours={args.hours}  bdy={b0}")

    if not args.run:
        return 0

    # 5) 运行
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(args.gpu))
    log = spin / "run.log"
    with open(log, "w") as fh:
        rc = subprocess.call([str(SOLVER), "-v", "run.par"], cwd=spin,
                             stdout=fh, stderr=subprocess.STDOUT, env=env)
    print(f"[spin] solver rc={rc}")
    if rc != 0:
        print((log).read_text()[-800:])
        return rc

    # 6) 稳态检查
    arr, meta = read_stage(spin / "res.stage")
    probes = json.loads((spin / "stage_probes.json").read_text())
    t_h = arr[:, 0] / 3600.0
    drift = {}
    for st in probes["stations"]:
        h = window_wet_max(arr, st["window_probe_indices"])
        sel = t_h >= args.hours - 24.0
        if sel.sum() < 2:
            continue
        tt = t_h[sel]
        hh = h[sel]
        ok = np.isfinite(hh)
        if ok.sum() < 2:
            continue
        slope = float(np.polyfit(tt[ok], hh[ok], 1)[0]) * 24.0
        drift[st["station"]] = dict(
            name=st["name"], h_start=round(float(hh[ok][0]), 3),
            h_end=round(float(hh[ok][-1]), 3), drift_m_per_day=round(slope, 4))
    steady = all(abs(v["drift_m_per_day"]) < args.drift_tol for v in drift.values())
    print("[spin] drift:", json.dumps(drift, ensure_ascii=False), "steady=", steady)

    # 7) 末态作为 start_steady.wd
    snaps = sorted(spin.glob("res-*.wd"))
    assert snaps, "spin 无快照输出"
    last = snaps[-1]
    shutil.copy2(last, spin / "start_steady.wd")
    (spin / "spinup.json").write_text(json.dumps(dict(
        hours=args.hours, bdy_const=b0, drift=drift, steady=steady,
        drift_tol_m_per_day=args.drift_tol, source_snapshot=last.name,
        note="PLAN §12.4 恒定低流量稳态预热；末态 res-*.wd 作为事件算例 startfile"),
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[spin] start_steady.wd <- {last.name}  steady={steady}")
    return 0 if steady else 3


if __name__ == "__main__":
    raise SystemExit(main())
