#!/usr/bin/env python3
"""PLAN23 P23-03：M01–M06 最小合成质量算例。

全部为 diagnostic_only：只读/写 runs/diagnostics/PLAN23/M*/，不触碰基线。
CUDA ACC 使用 P23-02 audit 构建（PLAN23_AUDIT_DIR 开启逐内部步账本）。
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import write_asc, write_json  # noqa: E402

AUDIT_BIN = ROOT / "models/build-plan23-cuda-acc-audit/lisflood"
CPU_BIN = ROOT / "models/lisflood-fp-8.3/build-cpu/lisflood"
OUT = ROOT / "runs/diagnostics/PLAN23"
NODATA = -9999.0


def base_par(demfile="dem.dem", sim=3600, saveint=3600, massint=60, extra=None):
    p = [
        ("DEMfile", demfile), ("resroot", "res"), ("dirroot", "."),
        ("initial_tstep", "5"), ("cfl", "0.7"), ("massint", str(massint)),
        ("nodata_elevation", str(NODATA)), ("drain_nodata", None),
        ("acceleration", None), ("cuda", None), ("ascii_out", None),
        ("output_precision", "5"),
        ("sim_time", str(sim)), ("saveint", str(saveint)), ("maxint", str(sim)),
    ]
    if extra:
        p += extra
    return p


def write_par(d: Path, items):
    text = "# PLAN23 synthetic case\n"
    for k, v in items:
        text += f"{k}\t{v}\n" if v is not None else f"{k}\n"
    (d / "run.par").write_text(text)


def run_case(d: Path, binary: Path, gpu: int = 2, audit: bool = True, timeout=600):
    env = dict(os.environ)
    # CPU binary: remove cuda keyword from run.par in this solver subdir
    par = d / "run.par"
    if "build-cpu" in str(binary):
        lines = [l for l in par.read_text().splitlines() if l.strip() != "cuda"]
        par.write_text("\n".join(lines) + "\n")
    env.pop("CUDA_VISIBLE_DEVICES", None)
    if gpu is not None and "build-plan23-cpu" not in str(binary):
        env["CUDA_VISIBLE_DEVICES"] = str(gpu)
    if audit:
        env["PLAN23_AUDIT_DIR"] = "."
    t0 = time.time()
    p = subprocess.run([str(binary), "run.par"], cwd=d, env=env,
                       capture_output=True, text=True, timeout=timeout)
    wall = time.time() - t0
    (d / "stdout.log").write_text(p.stdout)
    (d / "stderr.log").write_text(p.stderr)
    return dict(rc=p.returncode, wall_s=round(wall, 2))


def read_wd(d: Path, name="res-0000.wd"):
    lines = (d / name).read_text().splitlines()
    return np.loadtxt(lines[6:])


def case_static(d: Path, vacuous: bool = True):
    """M01-A：封闭静水平衡（WSE 常数，h = WSE - DEM）。"""
    ny = nx = 32
    dem = 10.0 + 0.0 * np.ones((ny, nx))
    dem[10:20, 10:20] = 9.0  # 微地形洼地
    wse = 11.0
    h0 = np.maximum(wse - dem, 0.0)
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=5)
    write_par(d, base_par(extra=[("startfile", "start.wd")]))


def case_m01(d: Path, hole: bool, drain: bool):
    ny = nx = 32
    dem = np.full((ny, nx), 10.0)
    dem[10:20, 10:20] = 9.0
    h0 = np.full((ny, nx), 1.0)
    if hole:
        dem[14:18, 14:18] = NODATA
        h0[14:18, 14:18] = 0.0
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=5)
    items = base_par(extra=[("startfile", "start.wd")])
    if not drain:
        items = [x for x in items if x[0] != "drain_nodata"]
    write_par(d, items)


def case_m02(d: Path, variant: str):
    ny = nx = 32
    dem = np.full((ny, nx), 10.0)
    h0 = np.full((ny, nx), 0.5) if variant in ("A", "C") else np.zeros((ny, nx))
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=5)
    rain = "rain.rain"
    if variant == "A":
        vals = [(3.6, 0), (3.6, 2)]
    elif variant in ("B", "C"):
        vals = [(0.0, 0), (3.6, 1), (0.0, 2)]
    else:
        vals = [(3.6, 0), (3.6, 2)]
    with open(d / rain, "w") as f:
        f.write("# mm/h\n")
        f.write("2 hours\n")
        for v, t in vals:
            f.write(f"{v}\t{t}\n")
    extra = [("startfile", "start.wd"), ("rainfall", rain)]
    if variant == "C":
        items = base_par(extra=extra)
        items = [(k, ("1" if v == "5" else v)) if k == "initial_tstep" else (k, v) for k, v in items]
        items = [(k, v) for k, v in items if k != "cfl"] + [("cfl", "0.2")]
        write_par(d, items)
        return
    write_par(d, base_par(extra=extra))


def case_m03(d: Path, variant: str):
    ny, nx = 20, 60
    dem = np.full((ny, nx), 10.0)
    dem[8:12, :] = 9.0  # 直槽
    h0 = np.zeros((ny, nx))
    h0[8:12, 0:10] = 0.5
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=5)
    # QVAR at west boundary (xll + 25) along rows 8..11
    # all variants: straight channel rows 9..10 (y centers 475..525); west boundary
    # QVAR row range y in [500, 600) -> rows 9..10 (drain cells at y=525? no, west QVAR
    # range uses start/finish y corners of west side). Use W 400 600 -> rows 8..11.
    if variant in ("A", "C", "D"):
        with open(d / "model.bci", "w") as f:
            f.write("W 400.00 600.00 QVAR inflow\n")
        qv = 10.0 if variant != "D" else -10.0
        vals = [("inflow", qv, 0.0), ("inflow", qv, 3600.0)]
    else:
        with open(d / "model.bci", "w") as f:
            f.write("P 525.00 1050.00 QVAR inflow\n")
        vals = [("inflow", 10.0, 0.0), ("inflow", 10.0, 3600.0)]
    if variant == "C":
        with open(d / "model.bci", "a") as f:
            f.write("E 400.00 600.00 FREE -1\n")
    if variant == "B":
        # point source QVAR at a cell
        with open(d / "model.bdy", "w") as f:
            f.write("# point source\n")
            f.write("inflow\n")
            f.write("2 seconds\n")
            for _, v, t in vals:
                f.write(f"{v / 50.0:.4f}\t{t:.1f}\n")  # value = Q/dx
        # bci point source format: P x y QVAR name
        with open(d / "model.bci", "w") as f:
            f.write("P 525.00 525.00 QVAR inflow\n")
    else:
        with open(d / "model.bdy", "w") as f:
            f.write("# boundary\n")
            f.write("inflow\n")
            f.write("2 seconds\n")
            for _, q, t in vals:
                # side QVAR is m2/s = Q/dx? solver uses *qptr = -sign*h0*dx
                f.write(f"{q / 50.0:.4f}\t{t:.1f}\n")
    extra = [("startfile", "start.wd"), ("bcifile", "model.bci"),
             ("bdyfile", "model.bdy")]
    write_par(d, base_par(extra=extra))


def case_m04(d: Path, variant: str):
    # 浅水薄膜沿陡坡向干区推进：初始 h=2 mm、坡降 3 m/格、dt=20 s，
    # 使单步出流体积超过局部储量，从而触发 dry-check / negative clip。
    # 变体 D 不改变数值参数：它与 M04-B 使用完全相同的输入，用于对照
    # “原始输出 Q（.Qx/.Qy 快照）”与“dry-check 后实际采用的 Q（audit 事件
    # 记录 qx*_raw 与 qx*_eff）”，由 23_03_report_benchmarks.py 生成对照表。
    ny, nx = 30, 60
    col = np.arange(nx)[None, :]
    dem = 10.0 - 3.0 * col * np.ones((ny, 1))  # 向东每格降 3 m（坡降 0.06）
    h0 = np.zeros((ny, nx))
    h0[:, 0:6] = 0.002  # 西端 2 mm 薄膜
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=5)
    items = base_par(extra=[("startfile", "start.wd")])
    items = [(k, ("20" if v == "5" else v)) if k == "initial_tstep" else (k, v)
             for k, v in items]
    items = [x for x in items if x[0] != "depththresh"] + [("depththresh", "1e-3")]
    if variant == "A":
        items = [x for x in items if x[0] != "drycheckoff"] + [("drycheckoff", None)]
    elif variant == "C":
        items = [x for x in items if x[0] != "depththresh"] + [("depththresh", "1e-5")]
    # M04-B 与 M04-D 输入完全相同；D 用于 raw-Q vs effective-Q 对照。
    write_par(d, items)


def case_m05(d: Path, drain: bool):
    ny, nx = 20, 60
    dem = np.full((ny, nx), 9.0)
    dem[:, 30:40] = NODATA
    h0 = np.zeros((ny, nx))
    h0[:, 0:20] = 1.0
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=5)
    with open(d / "model.bci", "w") as f:
        f.write("P 525.00 525.00 QVAR inflow\n")
    with open(d / "model.bdy", "w") as f:
        f.write("# source\ninflow\n2 seconds\n0.2000\t0.0\n0.2000\t3600.0\n")
    items = base_par(extra=[("startfile", "start.wd"), ("bcifile", "model.bci"),
                            ("bdyfile", "model.bdy")])
    if not drain:
        items = [x for x in items if x[0] != "drain_nodata"]
    write_par(d, items)


def case_m07_stress(d: Path):
    """§7.1 较大规模压力测试：240×240 网格（57.6 km²）、浅水+降雨+QVAR 1 h。

    目的：验证逐内部步账本在大网格/多内部步下仍完整（无缺行、时间单调、
    恒等式闭合），并量化 audit 开销（与无 audit 运行同一构建对比）。
    """
    ny, nx = 240, 240
    rng = np.random.default_rng(7)
    dem = 10.0 + 0.05 * rng.standard_normal((ny, nx))  # 微地形
    dem[100:140, :] -= 0.5
    h0 = np.where(dem < 10.2, 0.4, 0.0)
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=6)
    with open(d / "rain.rain", "w") as f:
        f.write("# mm/h\n2 hours\n3.6\t0\n3.6\t2\n")
    with open(d / "model.bci", "w") as f:
        f.write("W 1000.00 1400.00 QVAR inflow\n")
    with open(d / "model.bdy", "w") as f:
        f.write("# boundary\ninflow\n2 seconds\n0.2000\t0.0\n0.2000\t3600.0\n")
    extra = [("startfile", "start.wd"), ("rainfall", "rain.rain"),
             ("bcifile", "model.bci"), ("bdyfile", "model.bdy")]
    write_par(d, base_par(extra=extra))


def case_m08_stress(d: Path):
    """§7.1 较大规模压力测试（E2 量级 1/7）：480×480 = 230,400 单元，2 h。

    降雨 + QVAR + 微地形，验证逐内部步账本在大网格/长步数下完整，并与
    无 audit 运行比较墙钟时间（audit 开销）。
    """
    ny, nx = 480, 480
    rng = np.random.default_rng(11)
    dem = 10.0 + 0.05 * rng.standard_normal((ny, nx))
    dem[200:280, :] -= 0.5
    h0 = np.where(dem < 10.2, 0.4, 0.0)
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=6)
    with open(d / "rain.rain", "w") as f:
        f.write("# mm/h\n3 hours\n3.6\t0\n3.6\t1\n3.6\t3\n")
    with open(d / "model.bci", "w") as f:
        f.write("W 2000.00 2800.00 QVAR inflow\n")
    with open(d / "model.bdy", "w") as f:
        f.write("# boundary\ninflow\n2 seconds\n0.2000\t0.0\n0.2000\t3600.0\n")
    extra = [("startfile", "start.wd"), ("rainfall", "rain.rain"),
             ("bcifile", "model.bci"), ("bdyfile", "model.bdy")]
    write_par(d, base_par(sim=7200, saveint=7200, extra=extra))


def case_m06(d: Path):
    """M06：E2 未使用 NetCDF dynamic rain，标记 not_applicable_to_E2（不运行）。"""
    d.mkdir(parents=True, exist_ok=True)
    write_json(d / "status.json", dict(case="M06", status="not_applicable_to_E2",
                                       reason="E2 run.par 无 dynamicrainfile；"
                                              "ACC 主循环仅 rainfall_uniform 路径"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", type=int, default=2)
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    specs = [
        ("M01-A", lambda d: case_m01(d, hole=False, drain=True)),
        ("M01-B", lambda d: case_m01(d, hole=True, drain=False)),
        ("M01-C", lambda d: case_m01(d, hole=True, drain=True)),
        ("M02-A", lambda d: case_m02(d, "A")),
        ("M02-B", lambda d: case_m02(d, "B")),
        ("M02-C", lambda d: case_m02(d, "C")),
        ("M03-A", lambda d: case_m03(d, "A")),
        ("M03-B", lambda d: case_m03(d, "B")),
        ("M03-C", lambda d: case_m03(d, "C")),
        ("M03-D", lambda d: case_m03(d, "D")),
        ("M04-A", lambda d: case_m04(d, "A")),
        ("M04-B", lambda d: case_m04(d, "B")),
        ("M04-C", lambda d: case_m04(d, "C")),
        ("M04-D", lambda d: case_m04(d, "D")),
        ("M05-A", lambda d: case_m05(d, drain=False)),
        ("M05-B", lambda d: case_m05(d, drain=True)),
        ("M07-stress", lambda d: case_m07_stress(d)),
        ("M08-stress", lambda d: case_m08_stress(d)),
    ]
    results = []
    for name, builder in specs:
        if args.only and args.only != name:
            continue
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        builder(d)
        for solver, binary, audit in [("cuda_acc_audit", AUDIT_BIN, True),
                                      ("cpu_acc", CPU_BIN, False)]:
            rd = d / ("input_" + solver)
            rd.mkdir(parents=True, exist_ok=True)
            # copy inputs from case template
            for f in d.iterdir():
                if f.is_file() and f.name not in ("stdout.log", "stderr.log"):
                    (rd / f.name).write_bytes(f.read_bytes())
            # clear old solver outputs inside solver subdir only
            for f in list(rd.glob("res-*")) + list(rd.glob("plan23_*")):
                f.unlink()
            r = run_case(rd, binary, gpu=args.gpu, audit=audit)
            out = dict(case=name, solver=solver, **r)
            if (rd / "plan23_mass_steps.csv").exists():
                out["audit_csv"] = str((rd / "plan23_mass_steps.csv").relative_to(ROOT))
            results.append(out)
            print(name, solver, r, flush=True)
    prev = {}
    if (OUT / "P23_03_synthetic_results.json").exists():
        try:
            prev = json.loads((OUT / "P23_03_synthetic_results.json").read_text())
        except Exception:
            prev = {}
    allr = [r for r in prev.get("results", [])
            if not any(x["case"] == r["case"] and x["solver"] == r["solver"] for x in results)]
    allr += results
    write_json(OUT / "P23_03_synthetic_results.json", dict(results=allr))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
