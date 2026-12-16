#!/usr/bin/env python3
"""S10：基准算例（未通过不得跑真实事件，PLAN §14/§20）。

本脚本替代旧的 `10_baseline.py`（旧的只跑 3 个算例且读错了输出文件名
`res.wd`，导致 `has_wd=false`、什么都没验证）。

六个算例 + 两项对照：

| 算例 | 判据 |
|---|---|
| `static_lake` | 闭合域初始 1 m：水深不变、E_mass≈0、无虚假流动 |
| `closed_rain` | 闭域 3.6 mm/h：体积增量 = 降雨×面积×时长（<0.1%），验证 .rain 单位 |
| `manning_channel` | 恒定流直槽：与 Manning 正常水深解析解比，误差 <2% |
| `ritter_dambreak` | 干床溃坝：与 Ritter 解析解比，L1 误差随网格收敛 |
| `qvar_units` | 单点 QVAR：闭域体积反推 QVAR 单位（value×dx = 总流量） |
| `dry_wet_front` | 干湿锋面：无负水深、无 NaN、湿格单调扩展 |
| `cpu_vs_gpu` | 同一算例 CPU 与 GPU 结果一致 |

**关于 `E_mass` 的重要发现**（S7 记录）：`res.mass` 的 `Verror` 列对降雨算例不可用——
`RainTotalLoss` 累加深度(m) 而 `vol2` 是体积(m3)，且降雨不进 `VolInMT`。
本脚本对每个算例自行核算体积收支（`mass_balance()`），同时保留原始列作对照。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.io import write_asc, write_json

ROOT = Path(__file__).resolve().parents[1]
BIN_GPU = ROOT / "models/lisflood-fp-8.3/build/lisflood"
BIN_CPU = ROOT / "models/lisflood-fp-8.3/build-cpu/lisflood"
BASE = ROOT / "runs/baseline"
NODATA = -9999.0
GPU = 2          # 本机 0/1 禁用，2/3 可用
G = 9.81


# --------------------------------------------------------------------------
# 运行与读输出
# --------------------------------------------------------------------------
def write_par(d: Path, items: list[tuple[str, str | None]]) -> None:
    text = "# S10 benchmark case\n"
    for k, v in items:
        text += f"{k}\t{v}\n" if v is not None else f"{k}\n"
    (d / "run.par").write_text(text)


def run(d: Path, binary: Path = BIN_GPU, gpu: int | None = GPU,
        timeout: int = 1800) -> dict:
    env = dict(os.environ)
    env.pop("CUDA_VISIBLE_DEVICES", None)
    if gpu is not None:
        env["CUDA_VISIBLE_DEVICES"] = str(gpu)
    t0 = time.time()
    try:
        p = subprocess.run([str(binary), "-v", "run.par"], cwd=d, env=env,
                           capture_output=True, text=True, timeout=timeout)
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:
        rc, out = -9, f"TIMEOUT {timeout}s\n" + (e.stdout or "")
    wall = time.time() - t0
    (d / "run.log").write_text(out)
    return {"rc": rc, "wall_s": round(wall, 1)}


def read_asc_plain(path: Path) -> np.ndarray:
    lines = path.read_text().splitlines()
    return np.loadtxt(lines[6:])


def snapshots(d: Path, ext: str = "wd") -> list[Path]:
    fs = sorted(d.glob(f"res-*.{ext}"))
    return fs


def last_snapshot(d: Path, ext: str = "wd") -> Path | None:
    fs = snapshots(d, ext)
    return fs[-1] if fs else None


def read_mass(d: Path) -> dict:
    """读 res.mass，返回各列的数组（同时给出列名）。"""
    lines = (d / "res.mass").read_text().strip().splitlines()
    head = lines[0].split()
    arr = np.array([[float(x) for x in l.split()] for l in lines[1:]])
    cols = ["t", "dt", "mint", "nt", "area", "vol", "qin", "hds", "qout",
            "qerror", "verror", "rain_loss"]
    return {c: arr[:, i] for i, c in enumerate(cols)}


def setup_flat(d: Path, ny: int, nx: int, dem_val: float = 10.0,
               h0: float = 1.0, res: float = 50.0, write_start: bool = True):
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("res*"):
        f.unlink()
    dem = np.full((ny, nx), dem_val)
    write_asc(d / "dem.dem", dem, 0, 0, res, nodata=NODATA, precision=3)
    if write_start:
        write_asc(d / "start.wd", np.full((ny, nx), h0), 0, 0, res,
                  nodata=NODATA, precision=4)
    return dem


def common_par(demfile: str = "dem.dem") -> list[tuple[str, str | None]]:
    return [("DEMfile", demfile), ("resroot", "res"), ("dirroot", "."),
            ("initial_tstep", "5"), ("cfl", "0.7"), ("massint", "60"),
            ("nodata_elevation", str(NODATA)), ("drain_nodata", None),
            ("acceleration", None), ("cuda", None), ("ascii_out", None),
            ("output_precision", "4")]


# --------------------------------------------------------------------------
# 1. 静水湖
# --------------------------------------------------------------------------
def bench_static_lake() -> dict:
    d = BASE / "static_lake"
    ny = nx = 40
    setup_flat(d, ny, nx, dem_val=10.0, h0=1.0)
    write_par(d, common_par() + [("startfile", "start.wd"),
                                 ("sim_time", "3600"), ("saveint", "3600"),
                                 ("maxint", "3600")])
    r = run(d)
    h0 = read_asc_plain(d / "start.wd")
    hs = snapshots(d, "wd")
    h1 = read_asc_plain(hs[-1]) if hs else None
    m = read_mass(d)
    out = {"rc": r["rc"], "wall_s": r["wall_s"],
           "n_snapshots": len(hs),
           "n_rows_mass": int(len(m["t"]))}
    if h1 is not None:
        out.update({
            "max_abs_drift_m": float(np.abs(h1 - h0).max()),
            "mean_drift_m": float((h1 - h0).mean()),
            "h_min": float(h1.min()), "h_max": float(h1.max()),
            "has_nan": bool(~np.isfinite(h1).all()),
        })
    # 质量守恒：闭域无进出 -> Verror 应约 0。
    # 注意：tgv_fast.cpp 的 vol1 在首次质量输出之后才被赋值为域体积，故【第一行】
    # 的 Verror 恒等于 -Vol（启动瞬态，非真实质量误差）。判据从第 2 行起算，
    # 并把第一行的值单独记下来作为说明。
    ver = m["verror"][1:] if len(m["verror"]) > 1 else m["verror"]
    out["verror_first_row"] = float(m["verror"][0])
    out["verror_first_row_note"] = ("vol1 未初始化导致的启动瞬态：Verror[0] = -Vol；"
                                    "第 2 行起为真实质量误差")
    out["verror_max_abs"] = float(np.abs(ver).max())
    out["verror_last"] = float(m["verror"][-1])
    out["vol_last"] = float(m["vol"][-1])
    out["qin_max"] = float(m["qin"].max())
    out["qout_max"] = float(m["qout"].max())
    # 判据
    out["pass"] = bool(out.get("max_abs_drift_m", 1) < 1e-6
                       and out.get("has_nan", True) is False
                       and out["verror_max_abs"] < 1e-6
                       and out["qout_max"] == 0.0)
    return out


# --------------------------------------------------------------------------
# 2. 闭域均匀降雨（单位验证）
# --------------------------------------------------------------------------
def bench_closed_rain(rain_mm_h: float = 3.6, hours: int = 1) -> dict:
    """闭域均匀降雨：验证 .rain 单位与施加量。

    实测约定（reports/solver_findings_s10.md）：雨率在时间点间线性插值，
    只在 [t_first, t_last] 施加；t_last 之后为 0。故文件必须覆盖到模拟末时刻，
    这里用 (0h, 1h) 两点 + 模拟 1 h，理论上正好 3.6 mm。
    """
    d = BASE / "closed_rain"
    ny = nx = 40
    res = 50.0
    setup_flat(d, ny, nx, dem_val=10.0, h0=0.0, res=res, write_start=False)
    (d / "rain.rain").write_text(
        "# rainfall mm/h\n"
        f"{hours + 1} hours\n"
        + "\n".join(f"{rain_mm_h}\t{h}" for h in range(hours + 1)) + "\n")
    write_par(d, common_par() + [("rainfall", "rain.rain"),
                                 ("sim_time", str(hours * 3600)),
                                 ("saveint", str(hours * 3600)),
                                 ("maxint", str(hours * 3600))])
    r = run(d)
    hs = snapshots(d, "wd")
    h1 = read_asc_plain(hs[-1]) if hs else None
    m = read_mass(d)
    area = ny * nx * res * res
    out = {"rc": r["rc"], "wall_s": r["wall_s"],
           "domain_area_m2": area,
           "rain_mm_h": rain_mm_h, "hours": hours,
           "rain_total_mm": rain_mm_h * hours}
    if h1 is not None:
        vol = float(h1.sum() * res * res)
        expected = rain_mm_h / 1000.0 * hours * area
        out.update({
            "h_mean_m": float(h1.mean()), "h_max": float(h1.max()),
            "vol_from_wd_m3": vol,
            "vol_expected_m3": expected,
            "vol_ratio": round(vol / expected, 6) if expected else None,
            "rel_err": round(abs(vol - expected) / expected, 8) if expected else None,
            "has_nan": bool(~np.isfinite(h1).all()),
        })
    # 自算质量守恒：Vol 应精确等于 rain_vol（Verror 列对降雨不可用，见 reports）
    rain_vol = rain_mm_h / 1000.0 * hours * area
    out["vol_mass_last"] = float(m["vol"][-1])
    out["self_emass"] = float(abs(m["vol"][-1] - rain_vol) / rain_vol)
    out["verror_last_raw"] = float(m["verror"][-1])
    out["raw_emass"] = float(abs(m["verror"][-1]) / max(m["vol"][-1], 1e-9))
    # 判据：体积误差 <0.1%（PLAN §14）；E_mass 用自算体积收支（VERROR 列对降雨不可用）
    out["pass"] = bool(out["rc"] == 0
                       and out.get("rel_err", 1) < 1e-3
                       and out["self_emass"] < 1e-3)
    return out


# --------------------------------------------------------------------------
# 3. Manning 正常水深（恒定流直槽）
# --------------------------------------------------------------------------
def bench_manning() -> dict:
    """恒定流直槽：上游侧边界 QVAR，下游 FREE -1，中段水深与 Manning 解析解比。

    实测（reports/solver_findings_s10.md §4）：侧边界 QVAR 的 value 是**单宽流量**
    q' (m2/s)——`qptr = -sign*BC_value*dx`，每个边格都注入 value*dx，
    总流量 = value*边界长度。故这里 value = q'，不用 Q_total/dx。
    解析解 h_n = (q'·n/√S)^(3/5)。
    """
    d = BASE / "manning_channel"
    ny, nx, res = 20, 120, 50.0
    S = 1e-3
    n = 0.05
    dem = np.full((ny, nx), 20.0)
    x = np.arange(nx) * res
    dem -= S * x[None, :]                    # 沿 x 下倾的平面
    W = ny * res                             # 槽宽 = 20*50 = 1000 m
    q_unit = 0.5                             # 单宽流量 m2/s
    Q_total = q_unit * W
    h_n = (q_unit * n / np.sqrt(S)) ** 0.6
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("res*"):
        f.unlink()
    write_asc(d / "dem.dem", dem, 0, 0, res, nodata=NODATA, precision=4)
    write_asc(d / "start.wd", np.full((ny, nx), h_n), 0, 0, res,
              nodata=NODATA, precision=4)
    (d / "model.bci").write_text(
        f"W 0.0 {ny*res:.2f} QVAR inflow\n"
        f"E 0.0 {ny*res:.2f} FREE -1\n", encoding="ascii")
    (d / "model.bdy").write_text(
        "# boundary\ninflow\n2 seconds\n"
        f"{q_unit:.4f}\t0.0\n{q_unit:.4f}\t360000.0\n", encoding="ascii")
    write_par(d, common_par() + [
        ("fpfric", str(n)), ("startfile", "start.wd"),
        ("bcifile", "model.bci"), ("bdyfile", "model.bdy"),
        ("sim_time", "360000"), ("saveint", "72000"), ("maxint", "360000"),
        ("output_precision", "5")])
    r = run(d)
    hs = snapshots(d, "wd")
    out = {"rc": r["rc"], "wall_s": r["wall_s"], "S": S, "n": n,
           "q_unit_m2_s": q_unit, "Q_total_m3_s": Q_total, "width_m": W,
           "h_normal_analytic_m": round(h_n, 4), "n_snapshots": len(hs)}
    if hs:
        h = read_asc_plain(hs[-1])
        mid = h[:, int(nx * 0.3):int(nx * 0.8)]     # 避开进出口
        hm = float(mid.mean())
        out.update({
            "h_measured_m": round(hm, 4),
            "rel_err": round(abs(hm - h_n) / h_n, 4),
            "h_std_mid": round(float(mid.std()), 5),
            "has_nan": bool(~np.isfinite(h).all()),
        })
    out["pass"] = bool(out["rc"] == 0 and out.get("rel_err", 1) < 0.02)
    return out


# --------------------------------------------------------------------------
# 4. Ritter 干床溃坝
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# 4. Ritter 干床溃坝
# --------------------------------------------------------------------------
def ritter_analytic(x, t, h0, g=G, dam_x=0.0):
    """Ritter 干床溃坝解析解：h(x,t) 与 u(x,t)。"""
    c0 = np.sqrt(g * h0)
    xi = (x - dam_x) / t
    h = np.where(xi <= -c0, h0,
                 np.where(xi >= 2 * c0, 0.0,
                          (1.0 / (9 * g)) * (2 * c0 - xi) ** 2))
    u = np.where((xi > -c0) & (xi < 2 * c0), (2 / 3) * (c0 + xi), 0.0)
    return h, u


def bench_ritter(res_list=(20.0, 10.0, 5.0)) -> dict:
    """干床溃坝：L1 误差随网格收敛（PLAN §14）。"""
    h0 = 1.0
    t_end = 20.0
    rows = []
    for res in res_list:
        L = 400.0
        nx = int(L / res)
        ny = 4
        d = BASE / f"ritter_{int(res)}m"
        d.mkdir(parents=True, exist_ok=True)
        for f in d.glob("res*"):
            f.unlink()
        x = (np.arange(nx) + 0.5) * res - L / 2      # 中心为坝
        dem = np.full((ny, nx), 10.0)
        write_asc(d / "dem.dem", dem, 0, 0, res, nodata=NODATA, precision=3)
        h = np.where(x < 0, h0, 0.0)
        write_asc(d / "start.wd", np.tile(h, (ny, 1)), 0, 0, res,
                  nodata=NODATA, precision=4)
        # 初始时间步必须满足 CFL：dt < cfl*dx/sqrt(g*h0)，否则首步即失稳
        dt0 = min(0.5, 0.5 * 0.7 * res / np.sqrt(G * h0))
        write_par(d, common_par() + [
            ("fpfric", "0"),            # Ritter 解析解无摩阻
            ("initial_tstep", f"{dt0:.4f}"),
            ("startfile", "start.wd"),
            ("sim_time", str(t_end)), ("saveint", str(t_end)),
            ("maxint", str(t_end)), ("output_precision", "5")])
        r = run(d)
        hs = snapshots(d, "wd")
        out = {"res_m": res, "nx": nx, "rc": r["rc"], "wall_s": r["wall_s"],
               "initial_dt_s": round(dt0, 3)}
        if hs:
            h_num = read_asc_plain(hs[-1])[ny // 2]
            # 快照时刻可能略早/略晚于 t_end：用实际时刻算解析解
            t_snap = t_end
            t_actual = _last_sim_time(d)
            if t_actual:
                t_snap = t_actual
            h_ana, _ = ritter_analytic(x, t_snap, h0)
            l1 = float(np.abs(h_num - h_ana).mean())
            tout = float(np.abs(h_ana).mean())
            out.update({"t_snap_s": round(t_snap, 3),
                        "l1_m": round(l1, 5),
                        "l1_norm": round(l1 / tout, 5) if tout else None,
                        "has_nan": bool(~np.isfinite(h_num).all()),
                        "wet_cells": int((h_num > 1e-3).sum()),
                        "ana_wet_cells": int((h_ana > 1e-3).sum()),
                        "h_max": round(float(h_num.max()), 4)})
        rows.append(out)
    # 收敛判据：从粗到细，L1 误差随网格加密单调【下降】
    errs = sorted([(r["res_m"], r["l1_m"]) for r in rows if "l1_m" in r],
                  reverse=True)   # 20, 10, 5
    monotone = all(errs[i][1] > errs[i + 1][1] for i in range(len(errs) - 1))
    out = {"cases": rows, "l1_by_res": errs,
           "monotone_convergence": bool(monotone),
           "pass": bool(monotone and all(r.get("rc") == 0 for r in rows)
                        and not any(r.get("has_nan", True) for r in rows))}
    return out


def _last_sim_time(d: Path) -> float | None:
    """从 run.log 取最后的模拟时刻 t=...（快照时刻与 t_end 可能不严格相等）。"""
    p = d / "run.log"
    if not p.exists():
        return None
    last = None
    for line in p.read_text().splitlines():
        if line.startswith("Writing snapshot at t="):
            try:
                last = float(line.split("t=")[1])
            except ValueError:
                pass
    return last


# --------------------------------------------------------------------------
# 5. 单点 QVAR 单位
# --------------------------------------------------------------------------
def bench_qvar_units() -> dict:
    """闭域单点 QVAR：体积增长反推 QVAR 单位。

    S1 记录：`PS_value = Q/dx`（注入通量 = value × dx）。本算例用闭域验证：
    注入 value = 10，dx = 50，则若 PS_value=Q/dx，总流量 Q = 500 m³/s，
    3600 s 后体积应 = 1.8e6 m³（而不是 value×3600 = 3.6e4）。
    """
    d = BASE / "qvar_units"
    ny = nx = 20
    res = 50.0
    setup_flat(d, ny, nx, dem_val=10.0, h0=0.5, res=res)
    value = 10.0
    cx, cy = (nx // 2 + 0.5) * res, (ny // 2 + 0.5) * res
    (d / "model.bci").write_text(f"P {cx:.2f} {cy:.2f} QVAR inflow\n", encoding="ascii")
    (d / "model.bdy").write_text(
        "# boundary\ninflow\n2 seconds\n"
        f"{value:.4f}\t0.0\n{value:.4f}\t3600.0\n", encoding="ascii")
    write_par(d, common_par() + [
        ("startfile", "start.wd"), ("bcifile", "model.bci"), ("bdyfile", "model.bdy"),
        ("sim_time", "3600"), ("saveint", "3600"), ("maxint", "3600")])
    r = run(d)
    m = read_mass(d)
    hs = snapshots(d, "wd")
    h1 = read_asc_plain(hs[-1]) if hs else None
    area = ny * nx * res * res
    out = {"rc": r["rc"], "wall_s": r["wall_s"], "qvar_value": value,
           "dx_m": res, "domain_area_m2": area}
    if h1 is not None:
        vol = float(h1.sum() * res * res)
        out["vol_from_wd_m3"] = vol
    out["vol_mass_last"] = float(m["vol"][-1])
    out["qin_last"] = float(m["qin"][-1])
    # 初场 h0=0.5 m 的体积必须扣掉，否则会把「初始水量」误算成注入量
    v0 = 0.5 * area
    v_inj = float(m["vol"][-1]) - v0
    out["initial_vol_m3"] = v0
    out["injected_vol_m3"] = v_inj
    # 两种假设下的体积
    vol_if_total = value * 3600.0                      # value 就是总 Q
    vol_if_unit = value * res * 3600.0                 # value = Q/dx
    out["vol_if_total_m3"] = vol_if_total
    out["vol_if_unit_m3"] = vol_if_unit
    out["ratio_to_total"] = round(v_inj / vol_if_total, 3)
    out["ratio_to_unit"] = round(v_inj / vol_if_unit, 3)
    out["conclusion"] = ("PS_value = Q/dx（value×dx = 总流量）；注入量 = value×dx×t"
                         if abs(v_inj / vol_if_unit - 1) < 0.02 and
                         abs(v_inj / vol_if_total - 1) > 0.1 else
                         "QVAR 单位与预期不符，需复核")
    out["pass"] = bool(out["rc"] == 0 and abs(v_inj / vol_if_unit - 1) < 0.02)
    return out


# --------------------------------------------------------------------------
# 6. 干湿锋面
# --------------------------------------------------------------------------
def bench_dry_wet() -> dict:
    """干湿锋面推进：无负水深、无 NaN、湿格单调扩展。"""
    d = BASE / "dry_wet_front"
    ny, nx, res = 20, 120, 50.0
    dem = np.full((ny, nx), 10.0) - 1e-3 * (np.arange(nx) * res)[None, :]
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("res*"):
        f.unlink()
    write_asc(d / "dem.dem", dem, 0, 0, res, nodata=NODATA, precision=4)
    h0 = np.zeros((ny, nx))
    h0[:, :10] = 2.0                          # 左端 10 列有水
    write_asc(d / "start.wd", h0, 0, 0, res, nodata=NODATA, precision=4)
    write_par(d, common_par() + [
        ("startfile", "start.wd"),
        ("sim_time", "600"), ("saveint", "120"), ("maxint", "600"),
        ("output_precision", "5")])
    r = run(d)
    hs = snapshots(d, "wd")
    codes = [int(c) for c in sorted({} or [])]
    wet = []
    ok_finite, ok_nonneg = True, True
    for f in hs:
        h = read_asc_plain(f)
        ok_finite &= bool(np.isfinite(h).all())
        ok_nonneg &= bool((h >= 0).all())
        wet.append(int((h > 1e-3).sum()))
    out = {"rc": r["rc"], "wall_s": r["wall_s"], "n_snapshots": len(hs),
           "wet_cells_by_snapshot": wet,
           "all_finite": ok_finite, "all_nonneg": ok_nonneg,
           "monotone_wet": bool(all(wet[i] <= wet[i + 1]
                                    for i in range(len(wet) - 1)))}
    out["pass"] = bool(out["rc"] == 0 and ok_finite and ok_nonneg
                       and out["monotone_wet"] and wet and wet[-1] > wet[0])
    return out


# --------------------------------------------------------------------------
# 7. CPU vs GPU
# --------------------------------------------------------------------------
def bench_cpu_gpu() -> dict:
    """同一算例分别用 CPU/GPU 二进制跑，比较末态水深。

    `cuda` 关键字会把运行切到 CUDA acc 求解器（GPU）；CPU 二进制（无 CUDA 支持）
    必须去掉该关键字，走 OpenMP/SGC 路径。因此这不是逐位对照，而是**两条实现
    在相同算例上的一致性检查**（允许格式/时间步差异，按 1e-2 m 判）。
    """
    d = BASE / "cpu_vs_gpu"
    ny, nx, res = 30, 60, 50.0
    dem = np.full((ny, nx), 10.0) - 1e-3 * (np.arange(nx) * res)[None, :]
    h0 = np.where(np.arange(nx) < 15, 2.0, 0.0)[None, :].repeat(ny, axis=0)
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("res*"):
        f.unlink()
    write_asc(d / "dem.dem", dem, 0, 0, res, nodata=NODATA, precision=4)
    write_asc(d / "start.wd", h0, 0, 0, res, nodata=NODATA, precision=4)
    base_par = [("fpfric", "0.05"), ("startfile", "start.wd"),
                ("sim_time", "1200"), ("saveint", "1200"),
                ("maxint", "1200"), ("output_precision", "5")]
    out = {}
    for tag, binp, gpu, with_cuda in [("gpu", BIN_GPU, GPU, True),
                                      ("cpu", BIN_CPU, None, False)]:
        par = common_par()
        if not with_cuda:
            par = [(k, v) for k, v in par if k != "cuda"]
        write_par(d, par + base_par)
        r = run(d, binary=binp, gpu=gpu)
        hs = snapshots(d, "wd")
        out[tag] = {"rc": r["rc"], "wall_s": r["wall_s"]}
        if hs:
            h = read_asc_plain(hs[-1])
            np.save(d / f"h_{tag}.npy", h)
            out[tag].update({"h_mean": float(h.mean()), "h_max": float(h.max())})
        for f in list(d.glob("res-*")) + list(d.glob("res.*")):
            f.unlink()
    if (d / "h_gpu.npy").exists() and (d / "h_cpu.npy").exists():
        a = np.load(d / "h_gpu.npy"); b = np.load(d / "h_cpu.npy")
        out["max_abs_diff_m"] = float(np.abs(a - b).max())
        out["mean_abs_diff_m"] = float(np.abs(a - b).mean())
        out["pass"] = bool(out["gpu"]["rc"] == 0 and out["cpu"]["rc"] == 0
                           and out["max_abs_diff_m"] < 1e-2)
    else:
        out["pass"] = False
    return out


# --------------------------------------------------------------------------
# 8. 出口通量核对（qoutput ⇒ 边界通量 vs 体积变化）
# --------------------------------------------------------------------------
def bench_outlet_flux() -> dict:
    """斜坡直槽 + 东边界 FREE -1：用 `qoutput` 的 .Qx 反算出口流量，与 dV/dt 对照。

    动机（reports/solver_findings_s10.md §5）：CUDA acc 的 res.mass 中 `Qout`
    不含侧边界通量（恒为 0），所以真实算例的边界通量核对必须从 `.Qx/.Qy`
    自行积分：`Q_out = Σ_rows Qx[row, east_face] × dx`。
    本算例验证该重建与体积变化率一致。
    """
    d = BASE / "outlet_flux"
    ny, nx, res = 20, 60, 50.0
    S = 3e-4
    x = np.arange(nx) * res
    dem = np.full((ny, nx), 20.0) - S * x[None, :]
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("res*"):
        f.unlink()
    write_asc(d / "dem.dem", dem, 0, 0, res, nodata=NODATA, precision=4)
    write_asc(d / "start.wd", np.full((ny, nx), 1.0), 0, 0, res,
              nodata=NODATA, precision=4)
    (d / "model.bci").write_text(f"E 0.0 {ny*res:.2f} FREE -1\n", encoding="ascii")
    write_par(d, common_par() + [
        ("fpfric", "0.05"), ("startfile", "start.wd"),
        ("bcifile", "model.bci"), ("sim_time", "600"), ("saveint", "300"),
        ("maxint", "600"), ("qoutput", None), ("output_precision", "5")])
    r = run(d)
    m = read_mass(d)
    out = {"rc": r["rc"], "wall_s": r["wall_s"], "S": S}
    qfiles = sorted(d.glob("res-*.Qx"))
    if qfiles:
        q = read_asc_plain(qfiles[-1])          # 行=单元行，列=面（含 ghost 列）
        q_out = float(q[:, -1].sum() * res)     # 东边界各面单宽流量 × dx
        t1, v1 = float(m["t"][-2]), float(m["vol"][-2])
        t2, v2 = float(m["t"][-1]), float(m["vol"][-1])
        dvdt = (v2 - v1) / (t2 - t1)
        out.update({
            "n_qx_cols": int(q.shape[1]),
            "q_out_from_qx_m3_s": round(q_out, 3),
            "dvdt_m3_s": round(dvdt, 3),
            "rel_err": round(abs(q_out + dvdt) / abs(dvdt), 4) if dvdt else None,
            "mass_qout_column": round(float(m["qout"][-1]), 3),
            "mass_qout_note": "CUDA acc 的 res.mass Qout 不含侧边界通量（实测恒 0）",
        })
        out["pass"] = bool(out["rc"] == 0 and out["rel_err"] is not None
                           and out["rel_err"] < 0.05 and q_out > 1.0)
    else:
        out["pass"] = False
    return out


# --------------------------------------------------------------------------
def main() -> int:
    BASE.mkdir(parents=True, exist_ok=True)
    results = {}
    order = [("static_lake", bench_static_lake),
             ("closed_rain", bench_closed_rain),
             ("manning_channel", bench_manning),
             ("qvar_units", bench_qvar_units),
             ("dry_wet_front", bench_dry_wet),
             ("cpu_vs_gpu", bench_cpu_gpu),
             ("outlet_flux", bench_outlet_flux),
             ("ritter_dambreak", bench_ritter)]
    for name, fn in order:
        t0 = time.time()
        try:
            res = fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            res = {"pass": False, "error": f"{type(e).__name__}: {e}",
                   "trace": traceback.format_exc()[-800:]}
        results[name] = res
        print(f"[{name}] pass={res.get('pass')} ({time.time()-t0:.0f}s)")
        write_json(BASE / "results.json", results)
    all_pass = all(r.get("pass") for r in results.values())
    write_json(BASE / "gate.json", {
        "all_pass": bool(all_pass),
        "cases": {k: bool(v.get("pass")) for k, v in results.items()},
        "note": "S10 门禁；未通过不得进入 S11 真实事件率定（PLAN §20）",
    })
    print("\n=== S10 GATE:", "PASS" if all_pass else "FAIL", "===")
    print(json.dumps({k: v.get("pass") for k, v in results.items()}, indent=1))
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
