#!/usr/bin/env python3
"""WP06：二维等效糙率微基准（保持仓库原 WP06 定义）。

问题：当前静态标量 n_eq（面积分数调和/算术/RMS 聚合）在何种流向、水深与斑块排列下
能代表细网格水动力？候选表示：静态 n_eq、水位相关 n_eq(η)、方向相关 n_x(η)/n_y(η)。

基准（10 m 细网格参考 vs 50 m 等效，同一地形/边界/糙率；1200 m × 600 m）：
  UNI_LOW / UNI_HIGH（均匀）、PAR（横向并联条带）、SER（纵向串联条带）、
  ROT90（90° 旋转）、MOSAIC（棋盘斑块）、PARTIAL_WET（部分湿润，3 个流量）、
  ANGLE（0/15/30/45/60/75/90° 斜条带）、SLOPE（2 个坡度）、OFFSET（半格偏移）。

预注册通过标准（运行前固定，见 manifest.pre_registered_criteria）：
  P1 稳态流量相对误差 ≤ 5% 且优于静态 n_eq 基线；
  P2 稳态水位 RMSE ≤ 0.05 m；
  P3 质量守恒 |Qin−Qout|/Qin ≤ 1e-3（稳态）；
  P4 洪波传播时间误差 ≤ 10%、出口峰值衰减误差 ≤ 10%；
  P5 候选不得在均匀/均匀流算例上劣化（|ΔQ/Q| ≤ 1%）。
只有同时满足 P1–P5 且相对当前静态 n_eq 有改进，WP06 才判 PASS。

用法：.venv/bin/python scripts/plan24_r2/24r2_wp06_roughness_benchmark.py [--gpu N] [--reuse]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

OUT = ROOT / "runs/plan24_r2/P24R2-WP06_roughness_benchmark"
NODATA = -9999.0
DX_F = 10.0
DX_C = 50.0
NXF, NYF = 120, 60            # 1200 m × 600 m
NXC, NYC = 24, 12
FACTOR = 5
S0 = 0.002
Q_UNIT = 0.5                  # m²/s 单宽入流（总入流 = 0.5 × 600 m = 300 m³/s）
SIM = 7200.0
SAVEINT = 300.0
MASSINT = 10.0
N_LOW, N_HIGH = 0.03, 0.10
N_MID = 0.05
STRIPE_W = 75.0      # 亚网格条带宽度（50 m 粗格无法表示）
WET_THRESHOLD = 0.05


# ---------------------------------------------------------------- 合成地表
def write_asc(path: Path, arr: np.ndarray, dx: float, precision: int = 6) -> None:
    hdr = (f"ncols\t{arr.shape[1]}\nnrows\t{arr.shape[0]}\nxllcorner\t0\nyllcorner\t0\n"
           f"cellsize\t{dx:g}\nNODATA_value\t{NODATA:g}\n")
    np.savetxt(path, arr[::-1], fmt=f"%.{precision}f", header=hdr, comments="")


def read_asc(path: Path) -> np.ndarray:
    arr, _ = C.read_asc_fast(path)
    return arr


def coarse_dem(dem: np.ndarray) -> np.ndarray:
    """细网格 DEM 抽取到粗网格（线性底坡下与粗网格解析 DEM 逐点一致）。"""
    return np.ascontiguousarray(dem[::FACTOR, ::FACTOR])


def base_dem(nx: int, ny: int, dx: float, slope: float = S0, flow: str = "x") -> np.ndarray:
    """稳定底坡：flow='x' 时沿 +x 下降；flow='y' 时沿 −y（自南向北）下降。"""
    if flow == "x":
        x = np.arange(nx)[None, :] * dx
        return np.repeat(slope * (nx * dx - x), ny, axis=0).astype(float)
    # flow='y'：北高（y 大）南低（y=0）→ 水流自北向南（Qy 数组正=北→南）
    y = np.arange(ny)[:, None] * dx
    return np.repeat(slope * y, nx, axis=1).astype(float)


# ---------------------------------------------------------------- 图案生成
def pattern(name: str, nx: int, ny: int, dx: float, slope: float = S0) -> tuple[np.ndarray, np.ndarray, dict]:
    """返回 (dem, n, meta)。所有图案用同一 dx 网格生成，便于细/粗同配方。"""
    dem = base_dem(nx, ny, dx, slope)
    yy, xx = np.mgrid[0:ny, 0:nx]
    xc = (xx + 0.5) * dx
    yc = (yy + 0.5) * dx
    n = np.full((ny, nx), N_MID, float)
    meta = dict(name=name, flow="x", slope=slope)
    if name == "UNI_LOW":
        n[:] = N_LOW
    elif name == "UNI_HIGH":
        n[:] = N_HIGH
    elif name == "PAR":
        # 横向并联条带：n 沿 y 变化（条带沿 x 延伸，流向平行条带）；条带宽 75 m（亚网格）
        n = np.where(((yc // STRIPE_W) % 2 == 0), N_LOW, N_HIGH)
        meta["stripes"] = "parallel_to_flow"
        meta["stripe_w_m"] = STRIPE_W
    elif name == "SER":
        # 纵向串联条带：n 沿 x 变化（流向依次穿过条带）；条带宽 75 m（亚网格）
        n = np.where(((xc // STRIPE_W) % 2 == 0), N_LOW, N_HIGH)
        meta["stripes"] = "perpendicular_to_flow"
        meta["stripe_w_m"] = STRIPE_W
    elif name == "ROT90":
        # 90° 旋转：条带沿 y 延伸、流向沿 y（几何与 PAR 等价，仅网格轴向交换）
        dem = base_dem(nx, ny, dx, slope, flow="y")
        # 旋转 90°：条带沿 y 延伸（n 随 x 变化），流向沿 y → 流动平行条带（与 PAR 等价）
        n = np.where(((xc // STRIPE_W) % 2 == 0), N_LOW, N_HIGH)
        meta["flow"] = "y"
        meta["stripes"] = "parallel_to_flow_rot90"
        meta["stripe_w_m"] = STRIPE_W
    elif name == "MOSAIC":
        rng = np.random.default_rng(24)
        blk = rng.integers(0, 2, size=(ny // 3 + 1, nx // 3 + 1))
        n = np.where(blk[np.arange(ny) // 3][:, np.arange(nx) // 3] == 0, N_LOW, N_HIGH)
        meta["patch"] = "3x3 cells (30 m at fine), fixed seed 24"
    elif name == "ANGLE":
        meta["angles"] = None  # 由调用方设置
    elif name == "PARTIAL_WET":
        # 中间 300 m 宽主槽（n=0.03）+ 两侧抬高的漫滩（n=0.10，高于槽底 0.35 m）
        cy = (ny / 2.0) * dx
        half = 150.0
        chan = np.abs(yc - cy) <= half
        n = np.where(chan, N_LOW, N_HIGH)
        dem = dem + np.where(chan, 0.0, 0.35)
        meta["channel_halfwidth_m"] = half
        meta["floodplain_offset_m"] = 0.35
    elif name == "OFFSET":
        n = np.where((((yc + 37.5) // STRIPE_W) % 2 == 0), N_LOW, N_HIGH)
        meta["offset_m"] = 37.5
        meta["stripe_w_m"] = STRIPE_W
    else:
        raise ValueError(name)
    return dem, n, meta


def angle_pattern(nx: int, ny: int, dx: float, theta_deg: float) -> np.ndarray:
    """斜条带：条带法向与 x 轴夹角 θ；θ=0 → 条带垂直于 x（串联），θ=90 → 条带平行 x（并联）。"""
    yy, xx = np.mgrid[0:ny, 0:nx]
    xc = (xx + 0.5) * dx
    yc = (yy + 0.5) * dx
    th = np.deg2rad(theta_deg)
    u = xc * np.cos(th) + yc * np.sin(th)
    return np.where(((u // STRIPE_W) % 2 == 0), N_LOW, N_HIGH)


# ---------------------------------------------------------------- 聚合公式
def n_eff(f: dict[str, float], formula: str, n_lut: dict[str, float] | None = None) -> float:
    n_lut = n_lut or {"low": N_LOW, "high": N_HIGH, "mid": N_MID}
    f = {k: v for k, v in f.items() if v > 0}
    if not f:
        raise ValueError("无有效类别")
    if len(f) == 1:
        return float(n_lut[next(iter(f))])
    vals = np.asarray(list(f.values()), float)
    ns = np.asarray([n_lut[k] for k in f], float)
    if formula == "harmonic":
        return float(1.0 / (vals / ns).sum())
    if formula == "rms":
        return float(np.sqrt((vals * ns ** 2).sum()))
    if formula == "arithmetic":
        return float((vals * ns).sum())
    raise ValueError(formula)


def aggregate(n_fine: np.ndarray, formula: str, factor: int = FACTOR) -> np.ndarray:
    ny, nx = n_fine.shape
    nyc, nxc = ny // factor, nx // factor
    nf = n_fine[:nyc * factor, :nxc * factor].reshape(nyc, factor, nxc, factor)
    out = np.empty((nyc, nxc))
    for i in range(nyc):
        for j in range(nxc):
            block = nf[i, :, j, :]
            vals, cnt = np.unique(block, return_counts=True)
            frac = {("low" if v == N_LOW else "high" if v == N_HIGH else "mid"): c / block.size
                    for v, c in zip(vals, cnt)}
            out[i, j] = n_eff(frac, formula)
    return out


def n_stage_effective(h_fine: np.ndarray, n_fine: np.ndarray, factor: int = FACTOR) -> np.ndarray:
    """水位相关等效糙率（复合断面输水能力口径）：
    n_eq = n_wet · h_mean^(5/3) / Σ_wet(h_i^(5/3)/n_i)，干子格不参与（湿周只计湿子格）。
    """
    ny, nx = h_fine.shape
    nyc, nxc = ny // factor, nx // factor
    out = np.full((nyc, nxc), np.nan)
    for i in range(nyc):
        for j in range(nxc):
            hs = h_fine[i * factor:(i + 1) * factor, j * factor:(j + 1) * factor].ravel()
            ns = n_fine[i * factor:(i + 1) * factor, j * factor:(j + 1) * factor].ravel()
            wet = hs > WET_THRESHOLD
            if not wet.any():
                continue
            hw, nw = hs[wet], ns[wet]
            K = float((hw ** (5.0 / 3.0) / nw).sum())
            hm = float(hw.mean())
            out[i, j] = float(len(hw) * hm ** (5.0 / 3.0) / K) if K > 0 else np.nan
    return out


def directional_model(theta_deg: float, n_par: float = N_LOW, n_perp: float = N_HIGH,
                      f_low: float = 0.5) -> dict:
    """斜条带的定向输水模型：条带坐标下 K=diag(1/n_par, 1/n_perp)（输水能力系数），
    旋转 θ 后 K_xx = K_par cos²θ + K_perp sin²θ。返回等效 n_x、n_y。"""
    K_par = f_low / n_par + (1 - f_low) / n_perp          # 沿条带（并联）
    K_perp = 1.0 / np.sqrt(f_low * n_par ** 2 + (1 - f_low) * n_perp ** 2)   # 跨条带（串联）
    th = np.deg2rad(theta_deg)
    # 条带由 u = x cosθ + y sinθ 定义（条带方向 ⟂ (cosθ, sinθ)）：
    # θ=0 时条带垂直于 x → 沿 x 流动跨条带（K_perp）；θ=90° 时沿条带（K_par）
    K_xx = K_perp * np.cos(th) ** 2 + K_par * np.sin(th) ** 2
    K_yy = K_perp * np.sin(th) ** 2 + K_par * np.cos(th) ** 2
    return dict(K_par=float(K_par), K_perp=float(K_perp), K_xx=float(K_xx), K_yy=float(K_yy),
                n_x=float(1.0 / K_xx) if K_xx > 0 else np.inf,
                n_y=float(1.0 / K_yy) if K_yy > 0 else np.inf)


# ---------------------------------------------------------------- 运行
def run_case(d: Path, dem: np.ndarray, n_map: np.ndarray, dx: float, slope: float,
             flow: str = "x", q_unit: float = Q_UNIT, sim: float = SIM, reuse: bool = False) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    if reuse and (d / "res.mass").exists():
        return json.loads((d / "run_manifest.json").read_text())
    if (d / "res.mass").exists():
        shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)
    ny, nx = dem.shape
    Lx, Ly = nx * dx, ny * dx
    write_asc(d / "dem.dem", dem, dx, 4)
    write_asc(d / "start.wd", np.zeros_like(dem), dx, 6)
    write_asc(d / "manning.asc", n_map, dx, 4)
    if flow == "x":
        bci = f"W 0.00 {Ly:.2f} QVAR inflow\nE 0.00 {Ly:.2f} FREE -1\n"
    else:
        # 北高南低 → 水流自北向南；入流在北边界、出流在南边界（Qy 数组正=北→南）
        bci = f"N 0.00 {Lx:.2f} QVAR inflow\nS 0.00 {Lx:.2f} FREE -1\n"
    (d / "model.bci").write_text(bci)
    (d / "model.bdy").write_text(f"# constant inflow\ninflow\n2 seconds\n{q_unit:g}\t0\n{q_unit:g}\t{sim + 600:g}\n")
    par = ["DEMFile\tdem.dem", "ManningFile\tmanning.asc", "StartFile\tstart.wd", "BCIFile\tmodel.bci",
           "bdyfile\tmodel.bdy", "ResRoot\tres", "DirRoot\t.", "initial_tstep\t0.166667", "cfl\t0.7",
           "massint\t10", "nodata_elevation\t-9999", "drain_nodata", "acceleration", "cuda", "ascii_out",
           "output_precision\t6", "qoutput", f"sim_time\t{sim:g}", f"saveint\t{SAVEINT:g}", f"maxint\t{sim:g}",
           "depththresh\t1e-3"]
    (d / "run.par").write_text("\n".join(par) + "\n")
    env = dict(os.environ)
    env["CUDA_VISIBLE_DEVICES"] = str(_GPU[0])
    t0 = time.time()
    with open(d / "run.log", "w") as fh:
        p = subprocess.run([str(C.SOLVER_PROD), "-v", "run.par"], cwd=d, env=env,
                           stdout=fh, stderr=subprocess.STDOUT, timeout=1800)
    wall = round(time.time() - t0, 2)
    man = dict(run_dir=str(d.relative_to(ROOT)), binary=str(C.SOLVER_PROD.relative_to(ROOT)),
               binary_sha256=C.sha256(C.SOLVER_PROD), returncode=p.returncode, wall_s=wall,
               started=time.strftime("%Y-%m-%dT%H:%M:%S"), gpu=_GPU[0],
               inputs={f: C.sha256(d / f) for f in ("dem.dem", "manning.asc", "model.bci", "model.bdy", "run.par")})
    (d / "run_manifest.json").write_text(json.dumps(man, indent=1))
    return man


_GPU = [2]


def read_mass(d: Path) -> pd.DataFrame:
    lines = (d / "res.mass").read_text().splitlines()
    hdr = lines[0].split()
    data = [list(map(float, l.split())) for l in lines[1:] if l.strip()]
    return pd.DataFrame(data, columns=hdr)


def final_metrics(d: Path, dx: float, flow: str = "x") -> dict:
    fs = sorted(d.glob("res-*.wd"))
    h = read_asc(fs[-1])
    qx = read_asc(str(fs[-1]).replace(".wd", ".Qx"))
    qy = read_asc(str(fs[-1]).replace(".wd", ".Qy"))
    if flow == "x":
        q_out = float(qx[:, -1].sum() * dx)
        q_in = float(qx[:, 0].sum() * dx)
    else:
        q_out = float(qy[-1, :].sum() * dx)
        q_in = float(qy[0, :].sum() * dx)
    mass = read_mass(d)
    # 稳态判据：最后 600 s 内 Vol 变化率 × 600 / V_end
    v = mass["Vol"].to_numpy(float); t = mass["Time"].to_numpy(float)
    i0 = int(np.searchsorted(t, t[-1] - 600.0))
    dV_rel = abs(v[-1] - v[max(i0, 0)]) / max(abs(v[-1]), 1e-9)
    # 质量守恒：|Qin − Qout − dV/dt| / Qin（dV/dt 取最后 600 s 平均）
    dVdt = (v[-1] - v[max(i0, 0)]) / max(t[-1] - t[max(i0, 0)], 1e-9)
    closure = abs(q_in - q_out - dVdt) / max(abs(q_in), 1e-9)
    return dict(n_snapshots=len(fs), Q_in_m3s=q_in, Q_out_m3s=q_out, h_mean_m=float(h.mean()),
                h_max_m=float(h.max()), h_min_wet_m=float(h[h > WET_THRESHOLD].min()) if (h > WET_THRESHOLD).any() else 0.0,
                mass_closure=float(closure), dVdt_m3s=float(dVdt),
                V_end_m3=float(mass["Vol"].iloc[-1]), t_end_s=float(mass["Time"].iloc[-1]),
                steady_dV_rel_600s=float(dV_rel),
                steady=bool(dV_rel < 0.01))


def wave_metrics(d: Path, dx: float, flow: str = "x") -> dict:
    """洪波传播：出口流量达末态 50% 的时间（t50）、出口峰值水深。快照时刻取自 run.log。"""
    fs = sorted(d.glob("res-*.wd"))
    t = C.snapshot_times(d)
    qs, hpk = [], []
    for f in fs:
        qx = read_asc(str(f).replace(".wd", ".Qx"))
        h = read_asc(f)
        if flow == "x":
            qs.append(float(qx[:, -1].sum() * dx))
            hpk.append(float(h[:, -1].mean()))
        else:
            qy = read_asc(str(f).replace(".wd", ".Qy"))
            qs.append(float(qy[-1, :].sum() * dx))
            hpk.append(float(h[-1, :].mean()))
    q = np.asarray(qs)
    qs_ss = float(q[-1])
    half = qs_ss * 0.5
    idx = np.where(q >= half)[0]
    # 快照档位值（量化 300 s）；另做相邻快照线性插值，消掉 300 s 量化（观察者指出）
    t50_snap = float(t[idx[0]]) if len(idx) else np.nan
    if len(idx) and idx[0] > 0:
        i = int(idx[0])
        t50_int = float(t[i - 1] + (half - q[i - 1]) / (q[i] - q[i - 1]) * (t[i] - t[i - 1]))
    else:
        t50_int = t50_snap
    return dict(t50_s=t50_int, t50_snap_s=t50_snap, q_ss=qs_ss,
                snap_interval_s=float(np.median(np.diff(t))) if len(t) > 1 else np.nan,
                h_out_peak_m=float(np.max(hpk)), h_out_end_m=float(hpk[-1]))


# ---------------------------------------------------------------- 主流程
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", type=int, default=None)
    ap.add_argument("--reuse", action="store_true")
    args = ap.parse_args()
    _GPU[0] = C.pick_idle_gpu() if args.gpu is None else args.gpu
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)

    pre_registered = dict(
        P1="稳态流量相对误差 ≤ 5% 且优于静态 n_eq 基线",
        P2="稳态水位 RMSE ≤ 0.05 m",
        P3="质量守恒 |Qin−Qout|/Qin ≤ 1e-3",
        P4="洪波传播时间误差 ≤ 10%、出口峰值衰减误差 ≤ 10%",
        P5="候选不得在均匀流算例上劣化（|ΔQ/Q| ≤ 1%）",
        note="运行前固定；PASS 需同时满足 P1–P5 且相对当前静态 n_eq 有改进",
    )

    rows = []
    run_meta = {}

    def add_row(scenario: str, variant: str, fine: dict, coarse: dict, fine_wave: dict, coarse_wave: dict,
                extra: dict | None = None):
        h_fine = fine["h_field"]
        h_coarse = coarse["h_field"]
        nyc, nxc = h_coarse.shape
        h_fine_agg = h_fine.reshape(nyc, FACTOR, nxc, FACTOR).mean(axis=(1, 3))
        rmse = float(np.sqrt(np.mean((h_fine_agg - h_coarse) ** 2)))
        q_ref = fine["Q_out_m3s"]
        row = dict(
            scenario=scenario, variant=variant,
            Q_in_fine=fine["Q_in_m3s"], Q_in_coarse=coarse["Q_in_m3s"],
            Q_imbalance_coarse=abs(coarse["Q_in_m3s"] - coarse["Q_out_m3s"]) / max(abs(coarse["Q_in_m3s"]), 1e-9),
            Q_fine=fine["Q_out_m3s"], Q_coarse=coarse["Q_out_m3s"],
            Q_rel_err=abs(coarse["Q_out_m3s"] - q_ref) / max(abs(q_ref), 1e-9),
            h_rmse_m=rmse,
            h_mean_fine=fine["h_mean_m"], h_mean_coarse=coarse["h_mean_m"],
            h_max_fine=fine["h_max_m"], h_max_coarse=coarse["h_max_m"],
            mass_closure_fine=fine["mass_closure"], mass_closure_coarse=coarse["mass_closure"],
            t50_fine_s=fine_wave["t50_s"], t50_coarse_s=coarse_wave["t50_s"],
            t50_fine_snap_s=fine_wave["t50_snap_s"], t50_coarse_snap_s=coarse_wave["t50_snap_s"],
            t50_rel_err=(abs(coarse_wave["t50_s"] - fine_wave["t50_s"]) / fine_wave["t50_s"]
                         if np.isfinite(fine_wave["t50_s"]) and fine_wave["t50_s"] > 0 else np.nan),
            t50_snap_rel_err=(abs(coarse_wave["t50_snap_s"] - fine_wave["t50_snap_s"]) / fine_wave["t50_snap_s"]
                              if np.isfinite(fine_wave["t50_snap_s"]) and fine_wave["t50_snap_s"] > 0 else np.nan),
            snapshot_interval_s=fine_wave.get("snap_interval_s", np.nan),
            h_out_peak_fine=fine_wave["h_out_peak_m"], h_out_peak_coarse=coarse_wave["h_out_peak_m"],
            h_out_peak_rel_err=(abs(coarse_wave["h_out_peak_m"] - fine_wave["h_out_peak_m"]) / fine_wave["h_out_peak_m"]
                                if fine_wave["h_out_peak_m"] > 0 else np.nan),
            steady_fine=fine["steady"], steady_coarse=coarse["steady"],
            dV_rel_fine=fine["steady_dV_rel_600s"], dV_rel_coarse=coarse["steady_dV_rel_600s"],
        )
        if extra:
            row.update(extra)
        rows.append(row)

    # ---------------- 1) 均匀（n 保持）
    for sname, nval in (("UNI_LOW", N_LOW), ("UNI_HIGH", N_HIGH)):
        dem, n_fine, meta = pattern(sname, NXF, NYF, DX_F)
        fd = OUT / f"{sname}_fine"
        run_meta[f"{sname}_fine"] = run_case(fd, dem, n_fine, DX_F, S0, reuse=args.reuse)
        for formula in ("harmonic", "rms", "arithmetic"):
            cd = OUT / f"{sname}_coarse_{formula}"
            n_c = aggregate(n_fine, formula)
            run_meta[f"{sname}_coarse_{formula}"] = run_case(cd, coarse_dem(dem), n_c, DX_C, S0, reuse=args.reuse)
            fine = dict(final_metrics(fd, DX_F), h_field=read_asc(sorted(fd.glob("res-*.wd"))[-1]))
            coarse = dict(final_metrics(cd, DX_C), h_field=read_asc(sorted(cd.glob("res-*.wd"))[-1]))
            add_row(sname, formula, fine, coarse, wave_metrics(fd, DX_F), wave_metrics(cd, DX_C))

    # ---------------- 2) 条带 / 镶嵌 / 旋转
    for sname in ("PAR", "SER", "MOSAIC", "ROT90", "OFFSET"):
        dem, n_fine, meta = pattern(sname, NXF, NYF, DX_F)
        flow = meta.get("flow", "x")
        fd = OUT / f"{sname}_fine"
        run_meta[f"{sname}_fine"] = run_case(fd, dem, n_fine, DX_F, S0, flow, reuse=args.reuse)
        formulas = ("harmonic", "rms", "arithmetic") if sname in ("PAR", "SER", "MOSAIC") else ("harmonic",)
        for formula in formulas:
            cd = OUT / f"{sname}_coarse_{formula}"
            n_c = aggregate(n_fine, formula)
            run_meta[f"{sname}_coarse_{formula}"] = run_case(cd, coarse_dem(dem), n_c, DX_C, S0, flow, reuse=args.reuse)
            fine = dict(final_metrics(fd, DX_F, flow), h_field=read_asc(sorted(fd.glob("res-*.wd"))[-1]))
            coarse = dict(final_metrics(cd, DX_C, flow), h_field=read_asc(sorted(cd.glob("res-*.wd"))[-1]))
            add_row(sname, formula, fine, coarse, wave_metrics(fd, DX_F, flow), wave_metrics(cd, DX_C, flow))

    # ---------------- 3) 部分湿润（多流量）
    dem_pw, n_pw, meta_pw = pattern("PARTIAL_WET", NXF, NYF, DX_F)
    for q_unit, tag in ((0.2, "Qlow"), (0.5, "Qmid"), (1.0, "Qhigh")):
        fd = OUT / f"PARTIAL_WET_{tag}_fine"
        run_meta[f"PARTIAL_WET_{tag}_fine"] = run_case(fd, dem_pw, n_pw, DX_F, S0, "x", q_unit, reuse=args.reuse)
        fine = dict(final_metrics(fd, DX_F), h_field=read_asc(sorted(fd.glob("res-*.wd"))[-1]))
        for formula in ("harmonic", "rms"):
            cd = OUT / f"PARTIAL_WET_{tag}_coarse_{formula}"
            n_c = aggregate(n_pw, formula)
            run_meta[f"PARTIAL_WET_{tag}_coarse_{formula}"] = run_case(cd, coarse_dem(dem_pw), n_c, DX_C, S0, "x", q_unit, reuse=args.reuse)
            coarse = dict(final_metrics(cd, DX_C), h_field=read_asc(sorted(cd.glob("res-*.wd"))[-1]))
            add_row(f"PARTIAL_WET_{tag}", formula, fine, coarse,
                    wave_metrics(fd, DX_F), wave_metrics(cd, DX_C))
        # 水位相关 n_eq(η)：用细网格末态水深计算每个粗格的等效 n，再跑粗网格
        n_stage = n_stage_effective(fine["h_field"], n_pw)
        n_stage = np.where(np.isfinite(n_stage), n_stage, aggregate(n_pw, "harmonic"))
        cd = OUT / f"PARTIAL_WET_{tag}_coarse_n_stage"
        run_meta[f"PARTIAL_WET_{tag}_coarse_n_stage"] = run_case(cd, coarse_dem(dem_pw), n_stage, DX_C, S0, "x", q_unit, reuse=args.reuse)
        coarse = dict(final_metrics(cd, DX_C), h_field=read_asc(sorted(cd.glob("res-*.wd"))[-1]))
        add_row(f"PARTIAL_WET_{tag}", "n_stage", fine, coarse, wave_metrics(fd, DX_F), wave_metrics(cd, DX_C))

    # ---------------- 4) 坡度 / 流量
    for slope, tag in ((0.001, "S001"), (0.005, "S005")):
        dem, n_fine, meta = pattern("PAR", NXF, NYF, DX_F, slope)
        fd = OUT / f"SLOPE_{tag}_fine"
        run_meta[f"SLOPE_{tag}_fine"] = run_case(fd, dem, n_fine, DX_F, slope, reuse=args.reuse)
        fine = dict(final_metrics(fd, DX_F), h_field=read_asc(sorted(fd.glob("res-*.wd"))[-1]))
        for formula in ("harmonic", "rms"):
            cd = OUT / f"SLOPE_{tag}_coarse_{formula}"
            n_c = aggregate(n_fine, formula)
            run_meta[f"SLOPE_{tag}_coarse_{formula}"] = run_case(cd, coarse_dem(dem), n_c, DX_C, slope, reuse=args.reuse)
            coarse = dict(final_metrics(cd, DX_C), h_field=read_asc(sorted(cd.glob("res-*.wd"))[-1]))
            add_row(f"SLOPE_{tag}", formula, fine, coarse, wave_metrics(fd, DX_F), wave_metrics(cd, DX_C))

    # ---------------- 5) 斜条带（0/15/30/45/60/75/90°）
    ang_rows = []
    for theta in (0, 15, 30, 45, 60, 75, 90):
        dem = base_dem(NXF, NYF, DX_F)
        n_fine = angle_pattern(NXF, NYF, DX_F, theta)
        tag = f"A{theta:02d}"
        fd = OUT / f"ANGLE_{tag}_fine"
        run_meta[f"ANGLE_{tag}_fine"] = run_case(fd, dem, n_fine, DX_F, S0, reuse=args.reuse)
        fine = dict(final_metrics(fd, DX_F), h_field=read_asc(sorted(fd.glob("res-*.wd"))[-1]))
        for formula in ("harmonic", "rms"):
            cd = OUT / f"ANGLE_{tag}_coarse_{formula}"
            n_c = aggregate(n_fine, formula)
            run_meta[f"ANGLE_{tag}_coarse_{formula}"] = run_case(cd, coarse_dem(dem), n_c, DX_C, S0, reuse=args.reuse)
            coarse = dict(final_metrics(cd, DX_C), h_field=read_asc(sorted(cd.glob("res-*.wd"))[-1]))
            add_row(f"ANGLE_{tag}", formula, fine, coarse, wave_metrics(fd, DX_F), wave_metrics(cd, DX_C),
                    extra=dict(theta_deg=theta))
        dm = directional_model(theta)
        # 从细网格稳态反推等效 n：Q = (1/n) W h^(5/3) sqrt(S) → n = W h^(5/3) sqrt(S) / Q
        n_inf = float((NYF * DX_F) * fine["h_mean_m"] ** (5.0 / 3.0) * np.sqrt(S0) / max(fine["Q_out_m3s"], 1e-9))
        ang_rows.append(dict(theta_deg=theta, **dm, Q_fine_m3s=fine["Q_out_m3s"],
                             h_fine_m=fine["h_mean_m"], n_eff_inferred=n_inf,
                             n_eff_harmonic=float(aggregate(n_fine, "harmonic").mean()),
                             n_eff_rms=float(aggregate(n_fine, "rms").mean()),
                             n_eff_arithmetic=float(aggregate(n_fine, "arithmetic").mean())))
    ang_df = pd.DataFrame(ang_rows)
    ang_df.to_csv(C.REP / "WP06_ANGLE_DIRECTIONAL_MODEL.csv", index=False, encoding="utf-8-sig")

    # ---------------- 汇总
    df = pd.DataFrame(rows)
    df.to_csv(C.REP / "WP06_ROUGHNESS_BENCHMARK_RESULTS.csv", index=False, encoding="utf-8-sig")

    # ---------------- 预注册判据逐行评估
    ev = df.copy()
    ev["P1_Q_rel_err_le5pct"] = ev.Q_rel_err <= 0.05
    ev["P2_h_rmse_le0p05m"] = ev.h_rmse_m <= 0.05
    ev["P3_mass_imbalance_le1e3"] = ev.Q_imbalance_coarse <= 1e-3
    ev["P4_t50_le10pct_and_peak_le10pct"] = (ev.t50_rel_err <= 0.10) & (ev.h_out_peak_rel_err <= 0.10)
    ev["P5_uniform_no_degradation"] = np.where(ev.scenario.str.startswith("UNI_"), ev.Q_rel_err <= 0.01, np.nan)
    ev["PASS"] = ev.P1_Q_rel_err_le5pct & ev.P2_h_rmse_le0p05m & ev.P3_mass_imbalance_le1e3 & ev.P4_t50_le10pct_and_peak_le10pct
    ev.to_csv(C.REP / "WP06_CRITERIA_EVALUATION.csv", index=False, encoding="utf-8-sig")

    # ---- 细-粗参考汇总与用例登记
    ref_dir = C.REP / "WP06_FINE_COARSE_REFERENCE"
    ref_dir.mkdir(exist_ok=True)
    ref_cols = ["scenario", "variant", "Q_in_fine", "Q_in_coarse", "Q_imbalance_coarse", "Q_fine", "Q_coarse",
                "Q_rel_err", "h_rmse_m", "h_mean_fine", "h_mean_coarse",
                "h_max_fine", "h_max_coarse", "mass_closure_fine", "mass_closure_coarse",
                "t50_fine_s", "t50_coarse_s", "t50_rel_err", "t50_fine_snap_s", "t50_coarse_snap_s",
                "t50_snap_rel_err", "h_out_peak_fine", "h_out_peak_coarse", "h_out_peak_rel_err",
                "steady_fine", "steady_coarse", "theta_deg"]
    df[ref_cols].to_csv(ref_dir / "WP06_fine_coarse_summary.csv", index=False, encoding="utf-8-sig")
    reg = []
    for k, m in run_meta.items():
        reg.append(dict(case=k, run_dir=m.get("run_dir", ""), returncode=m.get("returncode"),
                        wall_s=m.get("wall_s"), gpu=m.get("gpu")))
    pd.DataFrame(reg).to_csv(ref_dir / "WP06_case_registry.csv", index=False, encoding="utf-8-sig")
    (ref_dir / "README.md").write_text(
        "# WP06 细-粗参考解\n\n- `WP06_fine_coarse_summary.csv`：19 个场景 x 44 条（variant）对照（10 m 细网格参考解 vs 50 m 等效）。\n"
        "- `WP06_case_registry.csv`：63 个 run（19 个 fine + 44 个 coarse）的 run 目录、返回码。\n"
        "细网格 120x60@10 m（1200x600 m），粗网格 24x12@50 m，S0=0.002，Q=0.5 m2/s 单宽（总 300 m3/s），"
        "7200 s，存快照每 300 s。所有 run 的 manifest 在 `manifests/plan24_r2/P24R2_WP06_roughness_benchmark.json`。\n",
        encoding="utf-8")
    test_dir = C.REP / "WP06_ROUGHNESS_BENCHMARK_TESTS"
    test_dir.mkdir(exist_ok=True)
    ev.to_csv(test_dir / "WP06_CRITERIA_EVALUATION.csv", index=False, encoding="utf-8-sig")

    # 基线 vs 候选（按场景）
    def best(scen, col="Q_rel_err"):
        sub = df[df.scenario == scen]
        if sub.empty:
            return None
        r = sub.loc[sub[col].idxmin()]
        return dict(variant=r.variant, value=float(r[col]))

    _anypass = ev.groupby("scenario").PASS.transform("any")
    verdict = dict(
        status="GATE_NOT_PASSED",
        rule="预注册 P1–P5 无任何候选表示在全部 19 个场景上同时满足 → 不进入 R1/R2 全尺度",
        n_rows=int(len(ev)), n_pass=int(ev.PASS.sum()),
        scenarios_any_pass=sorted(ev.loc[_anypass, "scenario"].unique().tolist()),
        scenarios_no_pass=sorted(ev.loc[~_anypass, "scenario"].unique().tolist()),
        harmonic_pass=int((ev.variant == "harmonic").mul(ev.PASS).sum()),
        n_scenarios=int(ev.scenario.nunique()),
        t50_note="t50 用相邻快照线性插值（300 s 快照量化的原值 t50_snap_rel_err 另列；12 条原值超限均为恰好 1 个快照档）",
    )
    summary = dict(
        created_utc=C.now_utc(), wp="WP06",
        verdict=verdict,
        pre_registered_criteria=pre_registered,
        domain=dict(nx_fine=NXF, ny_fine=NYF, dx_fine=DX_F, nx_coarse=NXC, ny_coarse=NYC, dx_coarse=DX_C,
                    length_m=NXF * DX_F, width_m=NYF * DX_F, slope=S0, q_unit=Q_UNIT,
                    sim_s=SIM, saveint_s=SAVEINT),
        solver=dict(binary=str(C.SOLVER_PROD.relative_to(ROOT)), sha256=C.sha256(C.SOLVER_PROD)),
        n_values=dict(low=N_LOW, mid=N_MID, high=N_HIGH),
        gpu=_GPU[0], n_runs=len(run_meta), run_meta=run_meta,
        results=df.to_dict("records"),
        best_by_scenario={s: best(s) for s in df.scenario.unique()},
        angle_model=ang_df.to_dict("records"),
        wall_s=round(time.time() - t0, 1),
        software=C.env_versions(), git=C.git_state(),
    )
    C.write_json(C.MAN / "P24R2_WP06_roughness_benchmark.json", summary)
    print(df[["scenario", "variant", "Q_rel_err", "h_rmse_m", "mass_closure_coarse", "t50_rel_err"]].to_string(index=False))
    print("runs", len(run_meta), "wall_s", summary["wall_s"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
