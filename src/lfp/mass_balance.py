"""PLAN22 水量守恒与边界通量独立审计（P22-03）。

两套账本：
- 源项账本：V(t) = V0 + Qin + Rain − Qout（Qin 来自 .bdy 点源时间序列，
  Rain 来自 .rain 文件，Qout 来自 .Qx/.Qy 全外边界通量）；
- 边界通量账本：按外法向对四周所有外边界面积分（正=流出），
  与源项账本交叉核对（禁止把 QVAR 流入重复计入边界通量账本）。

符号约定（LISFLOOD-FP 源码 boundary.cpp / cuda_solver.cu 实测）：
- Qy 正方向为北→南（row 增大）；北边界 Qy[0] 正 = 流入，负 = 流出；
- Qx 正方向为西→东（col 增大）；西边界 Qx[:,0] 正 = 流入，东边界 Qx[:,-1] 正 = 流出；
- 通量单位 m²/s（单宽），乘 dx 得到 m³/s；角点不重复计数（Qx 为 (ny, nx+1)，
  Qy 为 (ny+1, nx)，天然错开角点）。
"""
from __future__ import annotations

import numpy as np

from .metrics import read_bdy


def read_asc_header(path) -> dict:
    hdr = {}
    with open(path, encoding="ascii") as f:
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
    return hdr


def read_qx(path) -> np.ndarray:
    """读 Qx：ny × (nx+1)。只读数值，不 reshape 成 nrows（头是 ny 行）。"""
    hdr = read_asc_header(path)
    a = np.loadtxt(path, skiprows=6)
    return a.reshape(int(hdr["nrows"]), int(hdr["ncols"]))


def read_qy(path) -> np.ndarray:
    """读 Qy：(ny+1) × nx。"""
    hdr = read_asc_header(path)
    a = np.loadtxt(path, skiprows=6)
    return a.reshape(int(hdr["nrows"]), int(hdr["ncols"]))


def boundary_fluxes(qx: np.ndarray, qy: np.ndarray, res: float) -> dict:
    """四周外边界通量（m³/s，正 = 流出域）。

    qx: ny × (nx+1)，正 = 西→东；qy: (ny+1) × nx，正 = 北→南。
    """
    return dict(
        north=float(-qy[0, :].sum() * res),     # 北边界：向南流入为正 → 取负
        south=float(qy[-1, :].sum() * res),     # 南边界：向南流出为正
        west=float(-qx[:, 0].sum() * res),      # 西边界：向东流入为正 → 取负
        east=float(qx[:, -1].sum() * res),      # 东边界：向东流出为正
    )


def boundary_flux_timeseries(run, times: np.ndarray, res: float,
                             prefix: str = "res") -> dict[str, np.ndarray]:
    """对每个快照读 Qx/Qy 并返回四边通量时间序列（m³/s，正=流出）。"""
    out = {k: np.zeros(len(times)) for k in ("north", "south", "west", "east")}
    for i in range(len(times)):
        qx = read_qx(f"{run}/{prefix}-{i:04d}.Qx")
        qy = read_qy(f"{run}/{prefix}-{i:04d}.Qy")
        f = boundary_fluxes(qx, qy, res)
        for k in out:
            out[k][i] = f[k]
    return out


def cum_integral(times: np.ndarray, series: np.ndarray) -> np.ndarray:
    """梯形累计积分（t 可不等间隔）。"""
    return np.concatenate([[0.0], np.cumsum(0.5 * (series[1:] + series[:-1])
                                            * np.diff(times))])


def integrate_piecewise_linear(t: np.ndarray, v: np.ndarray,
                               query: np.ndarray) -> np.ndarray:
    """对 (t, v) 线性插值函数在 [0, query] 上精确积分。

    用于 .bdy 时间序列（线性插值、t≥t_last 钳制末值）与 .rain 时间序列。
    """
    t = np.asarray(t, float)
    v = np.asarray(v, float)
    query = np.asarray(query, float)
    cum = np.concatenate([[0.0], np.cumsum(0.5 * (v[1:] + v[:-1]) * np.diff(t))])
    idx = np.clip(np.searchsorted(t, query, side="right") - 1, 0, len(t) - 2)
    dt = np.diff(t)[idx]
    frac = (query - t[idx]) / dt
    val = cum[idx] + (v[idx] * frac + (v[idx + 1] - v[idx]) * frac ** 2 / 2.0) * dt
    val = np.where(query >= t[-1], cum[-1] + v[-1] * (query - t[-1]), val)
    val = np.where(query <= t[0], 0.0, val)
    return val


def qin_volume(bdy: dict[str, np.ndarray], times_s: np.ndarray, res: float,
               point_source: bool = True) -> np.ndarray:
    """QVAR 输入体积（m³）。点源 P：value=Q/dx，体积=value*dx 积分；
    侧边界 QVAR：value=单宽 m²/s，体积=value*边界长度积分（这里只用于点源）。"""
    total = np.zeros_like(np.asarray(times_s, float))
    for arr in bdy.values():
        v = arr[:, 0] * (res if point_source else 1.0)
        total += integrate_piecewise_linear(arr[:, 1], v, times_s)
    return total


def rain_volume(rain: np.ndarray, times_s: np.ndarray, area_m2: float) -> np.ndarray:
    """降雨输入体积（m³）：rain 为 (value_mm_per_h, t_hours)。"""
    rate = rain[:, 0] * area_m2 / 1000.0 / 3600.0   # m³/s
    return integrate_piecewise_linear(rain[:, 1] * 3600.0, rate, times_s)


def storage_volume(wd: np.ndarray, res: float, nodata: float | None = None) -> float:
    """全域储量（m³）：NoData 不参与。"""
    h = np.asarray(wd, float)
    if nodata is not None:
        h = np.where(h == nodata, np.nan, h)
    return float(np.nansum(h) * res * res)


def emass(dv: float, qin: float, qout: float, denom: float | None = None) -> float:
    """E_mass = |ΔV − (Qin − Qout)| / denom；缺省 denom=Qin（S10 口径）。"""
    d = abs(qin if denom is None else denom)
    if d < 1e-9:
        return float("nan")
    return abs(dv - (qin - qout)) / d


def mass_balance_summary(run, times_s: np.ndarray, res: float,
                         area_m2: float, v0: float,
                         v_storage: np.ndarray,
                         rain: np.ndarray | None = None,
                         bdy=None, flux: dict | None = None) -> dict:
    """汇总两套账本（给定快照时刻的储量、降雨、QVAR 与边界通量）。

    v_storage 为每个快照时刻的全域储量（m³，由 .wd 或 res.mass 的 V）。
    返回逐快照的累计量、残差与 E_mass。
    """
    from pathlib import Path
    run = Path(run)
    times_s = np.asarray(times_s, float)
    if bdy is None:
        bdy = read_bdy(run / "model.bdy")
    if rain is None:
        lines = (run / "net_rain.rain").read_text().splitlines()
        n = int(lines[1].split()[0])
        rain = np.array([[float(x) for x in l.split()] for l in lines[2:2 + n]])
    if flux is None:
        flux = boundary_flux_timeseries(run, times_s, res)
    qin = qin_volume(bdy, times_s, res)
    rain_v = rain_volume(rain, times_s, area_m2)
    qout_edges = {k: cum_integral(times_s, v) for k, v in flux.items()}
    qout = sum(qout_edges.values())
    v_storage = np.asarray(v_storage, float)
    dv = v_storage - v_storage[0]
    resid = dv - ((qin - qin[0]) + (rain_v - rain_v[0]) - qout)
    denom = (qin[-1] - qin[0]) + (rain_v[-1] - rain_v[0])
    e = float(abs(resid[-1]) / denom) if denom > 1e-9 else float("nan")
    return dict(times_s=times_s, storage=v_storage, qin=qin, rain=rain_v,
                qout=qout, qout_by_edge=qout_edges, residual=resid,
                e_mass=e, v0=float(v0),
                inputs=dict(qin=float(qin[-1] - qin[0]),
                            rain=float(rain_v[-1] - rain_v[0]),
                            total=float(denom)),
                outputs=dict(total=float(qout[-1]),
                             by_edge={k: float(v[-1]) for k, v in qout_edges.items()}),
                dv=float(dv[-1]))


def boundary_fluxes_fast(path_qx, path_qy, res: float) -> dict:
    """只读边界行/列，返回四边通量（m³/s，正=流出）。

    比整幅读入快 ~10 倍；Qx 为 ny×(nx+1)、Qy 为 (ny+1)×nx。
    """
    def read_hdr(f):
        hdr = {}
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
        return hdr

    fx = open(path_qx)
    hx = read_hdr(fx)
    ny_x, nx_x = int(hx["nrows"]), int(hx["ncols"])
    # 西边界 = 每行第一个数；东边界 = 每行最后一个数
    west = east = 0.0
    for i in range(ny_x):
        row = np.fromstring(fx.readline(), sep=" ")
        west += row[0]
        east += row[-1]
    fx.close()
    fy = open(path_qy)
    hy = read_hdr(fy)
    ny_y, nx_y = int(hy["nrows"]), int(hy["ncols"])
    north = np.fromstring(fy.readline(), sep=" ").sum()
    # 南边界 = 最后一行：跳到最后（文件顺序，逐行读）
    last = None
    for i in range(ny_y - 1):
        last = np.fromstring(fy.readline(), sep=" ")
    south = last.sum()
    fy.close()
    return dict(north=float(-north * res), south=float(south * res),
                west=float(-west * res), east=float(east * res))


def boundary_flux_timeseries_fast(run, times: np.ndarray, res: float,
                                  prefix: str = "res") -> dict[str, np.ndarray]:
    from pathlib import Path
    run = Path(run)
    out = {k: np.zeros(len(times)) for k in ("north", "south", "west", "east")}
    for i in range(len(times)):
        f = boundary_fluxes_fast(run / f"{prefix}-{i:04d}.Qx",
                                 run / f"{prefix}-{i:04d}.Qy", res)
        for k in out:
            out[k][i] = f[k]
    return out
