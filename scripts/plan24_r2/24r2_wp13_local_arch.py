#!/usr/bin/env python3
"""WP13.4/13.5：channel representation 局部原型架构对照（A/B/C/D）。

CPU-only（models/lisflood-fp-8.3/build-cpu/lisflood, OMP_NUM_THREADS=1）。
5 个原型河段 × 4 个架构 × 4 个场景（inbank/floodwave/overbank/backwater）
+ P5 confluence × 4 架构 = 84 个 50 m 合成局部算例（1200 格，3 km × 1 km）。

* 所有 run 都是 `DIAGNOSTIC_ONLY`；不是 E2 的全流域实现，不能拿来声称“SGC 改进了 E2”。
* `subgrid_channel` = 源码 SGC* 子网格河道；`supergrid_channel_1d` = riverfile 1D 河道。
* 断面全部是 remote_sensing_width__dem_derived_bed（不是实测断面）。

用法: .venv/bin/python scripts/plan24_r2/24r2_wp13_local_arch.py [build|run|post|all]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

RANGES = ROOT / "data_catalog/plan24_r2/channel_section_parameter_ranges.csv"
RUNDIR = C.RUNS / "P24R2-WP13-local"
OUT_CSV = C.REP / "WP13_LOCAL_ARCH_RESULTS.csv"
OUT_STATIC = C.REP / "WP13_STATIC_SECTION_METRICS.csv"
OUT_JSON = C.MAN / "P24R2_WP13_local_arch.json"
SOLVER = C.SOLVER_CPU

DX = 50.0
NX = 60
NY = 20
L = NX * DX
B = NY * DX
YC = 525.0
N_CH = 0.03
N_FP = 0.0659

PROTOS = ["P1_narrow_1cell", "P2_2cell", "P3_wide_5cell", "P4_bend_R292m", "P5_confluence"]
ARCHS = ["A", "B", "C", "D"]
SCENS = ["inbank", "floodwave", "overbank", "backwater"]

# S0_design = C0 快照 0288 的 WSE 沿链程斜率（±8 断面），预先算得（见矩阵 yaml）
S0_DESIGN = {"P1_narrow_1cell": 0.0003557, "P2_2cell": 0.00020704,
             "P3_wide_5cell": 0.00019918, "P4_bend_R292m": 0.00028451,
             "P5_confluence": 0.00013295}


# ------------------------------------------------------------------ io helpers
def write_asc(path: Path, arr: np.ndarray, dx: float = DX, prec: int = 4) -> None:
    hdr = (f"ncols\t{arr.shape[1]}\nnrows\t{arr.shape[0]}\nxllcorner\t0\nyllcorner\t0\n"
           f"cellsize\t{dx:g}\nNODATA_value\t-9999\n")
    np.savetxt(path, arr[::-1], fmt=f"%.{prec}f", header=hdr, comments="")


def read_asc(path: Path) -> np.ndarray:
    return C.read_asc_fast(path)[0]


def chan_mask(W: float) -> np.ndarray:
    """our convention: row 0 = south (y in [0,50))."""
    yc = (np.arange(NY) + 0.5) * DX
    band = np.abs(yc - YC) <= W / 2.0
    return np.repeat(band[:, None], NX, axis=1)


def zbank_arr(S0: float) -> np.ndarray:
    xc = (np.arange(NX) + 0.5) * DX
    return 100.0 + S0 * (L - xc)[None, :] + 0.0 * (np.arange(NY)[:, None])


def norm_depth(W: float, S0: float, Q: float, n: float = N_CH) -> float:
    lo, hi = 1e-5, 100.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        A = W * mid
        P = W + 2 * mid
        q = (1.0 / n) * A * (A / P) ** (2.0 / 3.0) * np.sqrt(S0)
        if q < Q:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def qbf(W: float, d: float, S0: float, n: float = N_CH) -> float:
    A = W * d
    P = W + 2 * d
    return (1.0 / n) * A * (A / P) ** (2.0 / 3.0) * np.sqrt(S0)


def w_boundary_cells(start: float, finish: float) -> int:
    """复刻 input.cpp W 侧 BCi1/BCi2 的整数截断公式，返回该 W 边界覆盖的格数。"""
    b1 = int(2 * NX + 2 * NY - (B - start) / DX)
    b2 = int(2 * NX + 2 * NY - (B - finish) / DX)
    if b1 > b2:
        b1, b2 = b2, b1
    b2 -= 1
    return b2 - b1 + 1


# ------------------------------------------------------------------ design
def proto_table() -> pd.DataFrame:
    df = pd.read_csv(RANGES).set_index("k")
    out = []
    for i, p in enumerate(PROTOS):
        row = df[df.prototype_id == p].iloc[0]
        out.append(dict(prototype=p, k=int(row.name), W=float(row.W_m_band),
                        d=float(row.depth_bf_C0_m), S0=S0_DESIGN[p],
                        n_cells=int(row.n_cells_50m),
                        angle=float(row.angle_section_to_channel_deg)))
    return pd.DataFrame(out)


def qbf_of(prow) -> float:
    return float(qbf(prow.W, prow.d, prow.S0))


# ------------------------------------------------------------------ build inputs
def bdy_text(name: str, tv: list[tuple[float, float]]) -> str:
    lines = ["# wp13 local architecture matrix (diagnostic only)", name, f"{len(tv)} seconds"]
    for t, v in tv:
        lines.append(f"{v:.6g}\t{t:.1f}")
    return "\n".join(lines) + "\n"


def forcing(scen: str, Q: float):
    """返回 {name: [(t,val),...]} (val = boundary 值；调用者再按 arch 归一化)"""
    if scen == "floodwave":
        h = 3600.0
        tv = [(0, .2), (2 * h, .2), (12 * h, 1.5), (14 * h, 1.5), (20 * h, .2), (25 * h, .2)]
        return [{"inflow": [(t, v * Q) for t, v in tv]}]
    if scen == "backwater":
        return [{"inflow": [(0, .5 * Q), (16000, .5 * Q)]}]
    if scen == "overbank":
        return [{"inflow": [(0, 2.0 * Q), (16000, 2.0 * Q)]}]
    if scen == "confluence":
        return [{"inflow": [(0, .25 * Q), (16000, .25 * Q)],
                 "trib": [(0, .75 * Q), (16000, .75 * Q)]}]
    # inbank
    return [{"inflow": [(0, .5 * Q), (16000, .5 * Q)]}]


SIM = {"inbank": 14400, "floodwave": 86400, "overbank": 14400,
       "backwater": 14400, "confluence": 14400}
SAVE = {"inbank": 600, "floodwave": 1800, "overbank": 600,
        "backwater": 600, "confluence": 600}

TASKS = [(p, a, s) for p in PROTOS for a in ARCHS for s in SCENS]
TASKS += [(p, a, "confluence") for p in ["P5_confluence"] for a in ARCHS]


def run_name(p, a, s):
    return f"{p}__{a}__{s}"


def make_inputs(prow, arch: str, scen: str) -> Path:
    d = RUNDIR / run_name(prow.prototype, arch, scen)
    d.mkdir(parents=True, exist_ok=True)
    W, dp, S0 = float(prow.W), float(prow.d), float(prow.S0)
    zb = zbank_arr(S0)
    chm = chan_mask(W)
    h0 = norm_depth(W, S0, 0.5 * qbf_of(prow))
    Q = qbf_of(prow)

    if arch == "A":
        write_asc(d / "dem.asc", zb - dp * chm)
        write_asc(d / "manning.asc", np.where(chm, N_CH, N_FP), prec=4)
        start = np.zeros_like(zb); start[chm] = h0
    elif arch == "D":
        # 2D 栅格 + WP08 断面带几何的 V 形等效断面（bankfull 面积 = area_bf_C0_m2）
        area = float(RANGES_AREA[prow.prototype])
        yc = (np.arange(NY) + 0.5) * DX
        prof = np.clip(1.0 - np.abs(yc - YC) / (W / 2.0), 0.0, None)
        tot = prof.sum() * DX
        hmax = area / tot if tot > 0 else dp
        dep = hmax * prof                       # (NY,)
        demd = zb - dep[:, None] * np.ones((1, NX))
        write_asc(d / "dem.asc", demd)
        write_asc(d / "manning.asc", np.where(demd < zb, N_CH, N_FP), prec=4)
        start = np.zeros_like(zb)
        start[demd < zb] = np.minimum(h0, dep[:, None] * np.ones((1, NX)))[demd < zb]
    elif arch == "B":
        write_asc(d / "dem.asc", zb)
        write_asc(d / "manning.asc", np.full((NY, NX), N_FP))
        # SGC 单格宽度须 < 0.5*(dx+dy)=50（否则走 is_large 分支）；
        # 把总宽 W 均摊到 ceil(W/45) 行：每行宽 <=45。
        nrow = max(1, int(np.ceil(W / 45.0)))
        rows = list(range(10 - nrow // 2, 10 - nrow // 2 + nrow))
        wrow = W / nrow
        w = np.zeros((NY, NX)); bk = zb.copy(); bd = zb.copy()
        for r in rows:
            w[r, :] = wrow
            bd[r, :] = zb[r, :] - dp
        write_asc(d / "sgcwidth.asc", w)
        write_asc(d / "sgcbank.asc", bk)
        write_asc(d / "sgcbed.asc", bd)
        start = np.zeros_like(zb)
        for r in rows:
            start[r, :] = h0
    elif arch == "C":
        write_asc(d / "dem.asc", zb)
        write_asc(d / "manning.asc", np.full((NY, NX), N_FP))
        lines = ["Tribs", "1", str(NX)]
        for i in range(NX):
            xi = (i + 0.5) * DX
            zi = 100.0 + S0 * (L - xi) - dp
            extra = " QVAR inflow" if i == 0 else (" FREE -1" if i == NX - 1 else "")
            lines.append(f"{xi:.2f} {YC:.2f} {W:.2f} {N_CH:.2f} {zi:.3f}{extra}")
        (d / "channel.river").write_text("\n".join(lines) + "\n")
        start = np.zeros_like(zb); start[10, :] = h0
    else:
        raise ValueError(arch)

    write_asc(d / "start.wd", start, prec=6)

    # ---------------- boundary files
    bci = []
    if arch == "A":
        bci.append("P 25.0 525.0 QVAR inflow")
    elif arch in ("B", "D"):
        bci.append(f"W {YC - W / 2:.2f} {YC + W / 2:.2f} QVAR inflow")
    # C: inflow via riverfile first node -> no W boundary
    if scen == "confluence":
        bci.append("P 1525.0 525.0 QVAR trib")
    if scen == "backwater":
        stage = 100.0 + S0 * 25.0 + 1.2 * dp
        bci.append(f"E 0.00 {B:.2f} HFIX {stage:.4f}")
    else:
        bci.append(f"E 0.00 {B:.2f} FREE -1")
    (d / "model.bci").write_text("\n".join(bci) + "\n")

    fs = forcing(scen, Q)[0]
    wbc = w_boundary_cells(YC - W / 2.0, YC + W / 2.0) if arch in ("B", "D") else 0
    out = []
    for nm, tv in fs.items():
        if nm == "trib":
            # 汇口点源：所有架构同一 P 点源，bdy 值 = Q/dx（与上游 A 的点源口径一致）
            val = [(t, v / DX) for t, v in tv]
        elif arch == "A":
            val = [(t, v / DX) for t, v in tv]       # point source: Q/dx
        elif arch in ("B", "D"):
            val = [(t, v / (wbc * DX)) for t, v in tv]  # W boundary: Q / (covered cells*dx)
        else:  # C: bdy value = m3/s directly (riverfile QVAR node)
            val = tv
        out.append(bdy_text(nm, val))
    (d / "model.bdy").write_text("".join(out))

    # ---------------- run.par
    par = ["DEMFile\tdem.asc", "ManningFile\tmanning.asc", "StartFile\tstart.wd",
           "BCIFile\tmodel.bci", "bdyfile\tmodel.bdy", "ResRoot\tres", "DirRoot\t.",
           "initial_tstep\t0.166667", "cfl\t0.7", "massint\t60", f"saveint\t{SAVE[scen]}",
           "nodata_elevation\t-9999", "drain_nodata", "ascii_out", "output_precision\t4",
           "qoutput", f"sim_time\t{SIM[scen]}", f"maxint\t{SIM[scen]}", "depththresh\t1e-3"]
    if arch in ("A", "D"):
        par.append("acceleration")
    if arch == "B":
        par += ["SGCwidth\tsgcwidth.asc", "SGCbed\tsgcbed.asc", "SGCn\t0.03",
                "SGCbank\tsgcbank.asc", "SGCchan\t1"]
    if arch == "C":
        par += ["riverfile\tchannel.river", "profiles"]
    (d / "run.par").write_text("\n".join(par) + "\n")
    return d


# area_bf from the section ranges (WP03)
def _area_map() -> dict:
    df = pd.read_csv(RANGES).set_index("k")
    return {r.prototype_id: float(r.area_bf_C0_m2) for _, r in df.iterrows()
            if isinstance(r.prototype_id, str) and r.prototype_id}


RANGES_AREA = _area_map()


def _one_run(task):
    p, a, s = task
    d = RUNDIR / run_name(p, a, s)
    if (d / "res.mass").exists():
        return dict(task=f"{p}__{a}__{s}", skipped=True)
    env = dict(os.environ)
    env["OMP_NUM_THREADS"] = "1"
    env["CUDA_VISIBLE_DEVICES"] = ""
    t0 = time.time()
    try:
        with open(d / "run.log", "w") as fh:
            pr = subprocess.run(["/usr/bin/time", "-f", "%M", str(SOLVER), "-v", "run.par"],
                                cwd=d, env=env, stdout=fh, stderr=subprocess.PIPE,
                                timeout=3600)
        rc = pr.returncode
        try:
            rss_kb = int(pr.stderr.decode(errors="ignore").strip().splitlines()[-1])
        except Exception:
            rss_kb = -1
    except Exception as ex:  # noqa
        rc = -999
        rss_kb = -1
    wall = round(time.time() - t0, 2)
    man = dict(task=f"{p}__{a}__{s}", rc=rc, wall_s=wall, rss_mb=round(rss_kb / 1024.0, 1),
               solver=str(SOLVER.relative_to(ROOT)), solver_sha256=C.sha256(SOLVER),
               inputs={f: C.sha256(d / f) for f in
                       sorted(x.name for x in d.iterdir() if x.suffix in (".asc", ".bci", ".bdy", ".par", ".river"))})
    (d / "run_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    return man


# ------------------------------------------------------------------ post metrics
def _profiles(d: Path):
    fs = sorted(d.glob("res-river0-*.profile"))
    out = []
    for f in fs:
        lines = f.read_text(errors="ignore").splitlines()
        hdr = lines[1].split()
        rows = [l.split() for l in lines[2:] if l.strip()]
        arr = np.array([[float(x) for x in r] for r in rows])
        out.append(arr)
    return out


def _series(d: Path, arch: str, scen: str):
    """快照级序列: (t, q_up, q_down, h_mid, h_fp, ch_store, fp_store, conn_faces)"""
    wds = sorted(d.glob("res-*.wd"))
    n = len(wds)
    # 快照时间：res-0000 = 第 1 步初值(t≈0)，之后每 saveint 一张（CPU 日志无 snapshot 行，
    # 用 res.mass 的 Vol 对齐核实过：index1 == saveint）。
    t = np.arange(n, dtype=float) * SAVE[scen]

    if arch in ("A", "D"):
        chm = _chan_mask_for_d(d)
        q_up, q_dn, hm, hf, chs, fps, conn = [], [], [], [], [], [], []
        for i, f in enumerate(wds):
            wd = read_asc(f)
            qx = read_asc(f.with_suffix(".Qx"))
            qy = read_asc(f.with_suffix(".Qy"))
            # CPU acceleration 的 Qx 输出口径为每格 m3/s（与 res.mass Qout 对齐：sum==Qout）
            q_up.append(float(qx[:, 10].sum()))
            q_dn.append(float(qx[:, 50].sum()))
            hm.append(float(wd[9, 30]))   # 中段河道中心（our conv j=10 -> loaded 9）
            hf.append(float(wd[4, 30]))   # 滩地
            chs.append(float((wd * chm).sum() * DX * DX))
            fps.append(float((wd * (1 - chm)).sum() * DX * DX))
            conn.append(_conn_faces(wd, chm, qx, qy))
        return dict(t=t, q_up=np.array(q_up), q_down=np.array(q_dn), h_mid=np.array(hm),
                    h_fp=np.array(hf), ch_store=np.array(chs), fp_store=np.array(fps),
                    conn=np.array(conn))
    if arch == "B":
        q_up, q_dn, hm, hf, chs, fps = [], [], [], [], [], []
        for i, f in enumerate(wds):
            wd = read_asc(f); wdfp = read_asc(f.with_suffix(".wdfp"))
            qcx = read_asc(f.with_suffix(".Qcx")); qx = read_asc(f.with_suffix(".Qx"))
            q_up.append(float(qcx[:, 10].sum() + qx[:, 10].sum() * DX))
            q_dn.append(float(qcx[:, 50].sum() + qx[:, 50].sum() * DX))
            hm.append(float(wd[9, 30])); hf.append(float(wdfp[4, 30]))
            fps.append(float(wdfp.sum() * DX * DX))
            chs.append(np.nan)  # filled from mass below
        return dict(t=t, q_up=np.array(q_up), q_down=np.array(q_dn), h_mid=np.array(hm),
                    h_fp=np.array(hf), ch_store=np.array(chs), fp_store=np.array(fps),
                    conn=np.full(n, np.nan))
    # C — 1D profile
    prof = _profiles(d)
    q_up, q_dn, hm = [], [], []
    for a in prof:
        ch = a[:, 2]            # Chainage
        fl = a[:, 10]           # Flow
        wd = a[:, 9]            # WaterDepth
        q_up.append(float(fl[np.argmin(np.abs(ch - 500.0))]))
        q_dn.append(float(fl[np.argmin(np.abs(ch - 2500.0))]))
        hm.append(float(wd[np.argmin(np.abs(ch - 1500.0))]))
    q_up = np.array(q_up); q_dn = np.array(q_dn); hm = np.array(hm)
    # 2D 滩地（wd），snapshot wds —— 用河道掩膜拆开（1D 模式 wd 在河道格=河道水深）
    chm = _chan_mask_for_d(d)
    hf, fps = [], []
    for f in wds:
        wd = read_asc(f)
        hf.append(float(wd[4, 30]))
        fps.append(float((wd * (1 - chm)).sum() * DX * DX))
    # 用 profile 的 WaterDepth×Width×50 作为河槽蓄水
    chs = []
    for a in prof:
        chs.append(float((a[:, 9] * a[:, 3] * 50.0).sum()))
    return dict(t=t, q_up=q_up, q_down=q_dn, h_mid=hm, h_fp=np.array(hf),
                ch_store=np.array(chs), fp_store=np.array(fps), conn=np.full(n, np.nan))


def _chan_mask_for_d(d: Path) -> np.ndarray:
    """把 dem 与 start 对比（或者用 A 的 dem）——直接由 run 名判断。"""
    name = d.name
    p = name.split("__")[0]
    W = float(PROTO_W[p])
    # 返回 loaded（top-first）方向的掩膜（与 read_asc 同样行序）
    return chan_mask(W)[::-1]


def _conn_faces(wd, chm, qx, qy):
    """河道-滩地界面上 |q| 的相邻面数（wet & interface）。"""
    wet = wd > 1e-3
    # faces between chm and ~chm, either direction
    ifx = (chm[:, :-1] != chm[:, 1:]) & wet[:, :-1] & wet[:, 1:]
    ify = (chm[:-1, :] != chm[1:, :]) & wet[:-1, :] & wet[1:, :]
    f = 0
    if ifx.any():
        f += int((np.abs(qx[:, 1:-1][ifx]) > 1e-6).sum())
    if ify.any():
        f += int((np.abs(qy[1:-1, :][ify]) > 1e-6).sum())
    return f


def post_one(task):
    p, a, s = task
    d = RUNDIR / run_name(p, a, s)
    if not (d / "res.mass").exists():
        return None
    man = json.loads((d / "run_manifest.json").read_text()) if (d / "run_manifest.json").exists() else {}
    m = np.loadtxt(d / "res.mass", skiprows=1)
    vol = m[:, 5]; qin = m[:, 6]; qout = m[:, 8]; verr = m[:, 10]
    ser = _series(d, a, s)
    t = ser["t"]
    qd = ser["q_down"]
    qpk = float(np.nanmax(qd)) if len(qd) else np.nan
    ipk = int(np.nanargmax(qd)) if len(qd) else 0
    t_pk = float(t[ipk]) if len(t) else np.nan
    # t50 rising limb
    def t50(q):
        if not np.isfinite(qpk) or qpk <= 0:
            return np.nan
        half = 0.5 * qpk
        idx = np.where(q >= half)[0]
        if not len(idx):
            return np.nan
        i = int(idx[0])
        if i == 0:
            return float(t[0])
        return float(t[i - 1] + (half - q[i - 1]) / (q[i] - q[i - 1]) * (t[i] - t[i - 1]))
    hmid_max = float(np.nanmax(ser["h_mid"])) if len(ser["h_mid"]) else np.nan
    fp_max = float(np.nanmax(ser["fp_store"])) if len(ser["fp_store"]) else np.nan
    ch_max = float(np.nanmax(ser["ch_store"])) if len(ser["ch_store"]) else np.nan
    if a == "B":
        # SGC channel storage = Vol(total) - fp_store（fp 由 wdfp 得）；vol 与快照对齐插值
        vol_t = np.interp(t, m[:, 0], vol)
        ch_max = float(np.nanmax(vol_t - ser["fp_store"]))
    conn = ser["conn"]
    conn_max = float(np.nanmax(conn)) if len(conn) and np.isfinite(conn).any() else np.nan
    return dict(prototype=p, arch=a, scenario=s,
                sim_s=float(SIM[s]), n_snap=int(len(t)),
                qin_end=float(qin[-1]), qout_end=float(qout[-1]),
                verr_rel=float(abs(verr[-1]) / max(abs(vol[-1]), 1e-9)),
                q_peak_out=qpk, t_peak_out_s=t_pk,
                t50_up_s=t50(ser["q_up"]), t50_down_s=t50(qd),
                h_mid_max_m=hmid_max, h_fp_max_m=float(np.nanmax(ser["h_fp"])),
                fp_store_max_m3=fp_max, ch_store_max_m3=ch_max,
                conn_faces_peak=conn_max,
                wall_s=man.get("wall_s", np.nan), rss_mb=man.get("rss_mb", np.nan),
                rc=man.get("rc", np.nan))


PROTO_W = {}


def main():
    t0 = time.time()
    pt = proto_table()
    for _, r in pt.iterrows():
        PROTO_W[r.prototype] = float(r.W)

    if len(sys.argv) < 2 or sys.argv[1] == "all":
        stages = ["build", "run", "post"]
    else:
        stages = [sys.argv[1]]

    if "build" in stages:
        for p_, a_, s_ in TASKS:
            row = pt[pt.prototype == p_].iloc[0]
            make_inputs(row, a_, s_)
        print("built", len(TASKS))

    if "run" in stages:
        with ProcessPoolExecutor(max_workers=16) as ex:
            res = list(ex.map(_one_run, TASKS, chunksize=1))
        print("ran", len(res), "fail:",
              [r for r in res if r.get("rc", 0) not in (0,)])

    if "post" in stages:
        with ProcessPoolExecutor(max_workers=16) as ex:
            rows = list(ex.map(post_one, TASKS, chunksize=1))
        rows = [r for r in rows if r]
        df = pd.DataFrame(rows)
        df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
        print("post rows", len(df))

        # static section metrics
        stat = []
        for p_ in PROTOS:
            row = pt[pt.prototype == p_].iloc[0]
            W, dp, S0 = float(row.W), float(row.d), float(row.S0)
            for a_ in ARCHS:
                if a_ in ("A", "D"):
                    z = read_asc(RUNDIR / run_name(p_, a_, "inbank") / "dem.asc")[:, 30]
                    zmin, zb = float(z.min()), float(z.max())
                    for frac in (0.25, 0.5, 1.0, 1.25):
                        hlev = zmin + frac * (zb - zmin)
                        dpt = np.maximum(0.0, hlev - z)
                        A = float(dpt.sum() * DX)
                        P = float((dpt > 0.01).sum() * DX + 2 * dpt.max())
                        R = A / P if P > 0 else np.nan
                        stat.append(dict(prototype=p_, arch=a_, h_frac=frac, h_m=frac * (zb - zmin),
                                         A_m2=A, P_m=P, R_m=R, K_m3s=A * (R ** (2 / 3)) / N_CH))
                else:
                    for frac in (0.25, 0.5, 1.0, 1.25):
                        h = frac * dp
                        A = W * h
                        P = W + 2 * h
                        R = A / P if P > 0 else np.nan
                        stat.append(dict(prototype=p_, arch=a_, h_frac=frac, h_m=h,
                                         A_m2=A, P_m=P, R_m=R, K_m3s=A * (R ** (2 / 3)) / N_CH))
        sd = pd.DataFrame(stat)
        sd.to_csv(OUT_STATIC, index=False, encoding="utf-8-sig")
        print("static rows", len(sd))

        summary = dict(wp="WP13", created_utc=C.now_utc(), n_runs=int(len(df)),
                       n_ok=int((df.rc == 0).sum()) if "rc" in df else None,
                       wall_total_s=round(time.time() - t0, 1),
                       scenarios=SCENS + ["confluence"], protos=PROTOS, archs=ARCHS)
        C.write_json(OUT_JSON, summary)

    print("done", round(time.time() - t0, 1), "s")


if __name__ == "__main__":
    main()
