"""指标：E_mass、出口通量、探针水位、NSE_rise / RMSE_rise / 峰现时差。

口径来源：
- PLAN §1（门限：E_mass ≤ 1e-3；NSE_rise ≥ 0.70；RMSE_rise ≤ 0.30 m；峰现时差 ≤ 3 h）
- PLAN §16.3（探针：站址 ±2 格窗口内湿格最大值，禁止取干格或远邻域最大）
- PLAN §14（E_mass 用自算账目，不读 .mass 的 Qout；出口通量从 .Qx/.Qy 自算）
- 旧项目 `hydro_evaluator.evaluate_station_fit` 的 NSE_rise/RMSE_rise/峰现时差定义
  （只借用定义，不复用其结果）
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

TZ = "Asia/Shanghai"
WET_THRESHOLD_M = 0.05          # PLAN §16.3：窗口内湿格判据
GATE = dict(emass=1e-3, nse_rise=0.70, rmse_rise_m=0.30, peak_timing_h=3.0)


# --------------------------------------------------------------------------
# 1. 求解器输出读取
# --------------------------------------------------------------------------
def read_asc_plain(path: Path | str) -> tuple[np.ndarray, dict]:
    """读 ESRI ASCII（row 0 为北端）。返回 (数组, 头字典)。"""
    hdr: dict[str, float] = {}
    with open(path, encoding="ascii") as f:
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
        arr = np.loadtxt(f)
    return arr.reshape(int(hdr["nrows"]), int(hdr["ncols"])), hdr


def read_mass(path: Path | str) -> pd.DataFrame:
    """读 res.mass。列：t, dt, it, min_dt, area, V, Qin, ..., Qout, ..., Verror。

    注意 CUDA acc 的 Qout 不含侧边界通量（恒 0），Qin 只含点源；不得据此判 E_mass。
    """
    a = np.loadtxt(path, skiprows=1)
    # 实测表头（2026-12-16，E2 240 h）：
    # Time Tstep MinTstep NumTsteps Area Vol Qin Hds Qout Qerror Verror Rain-(Inf+Evap)
    cols = ["t", "dt", "min_dt", "it", "area", "V", "Qin", "Hds", "Qout",
            "Qerror", "Verror", "Rain_minus_loss"]
    n = a.shape[1]
    return pd.DataFrame(a, columns=cols[:n])


def read_stage(path: Path | str) -> tuple[np.ndarray, list[dict]]:
    """读 res.stage。返回 (数组 [nt, 1+nprobe]（第 0 列是时间 s）, 探针元数据列表)。"""
    lines = Path(path).read_text().splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith("Output, depths"))
    hdr = lines[i + 1] if i + 1 < len(lines) else ""
    # 探针元数据在文件头（"Stage information (stage,x,y,elev):" 之后）
    meta: list[dict] = []
    try:
        j = next(k for k, l in enumerate(lines) if l.startswith("Stage information"))
        for l in lines[j + 1:]:
            if not l.strip() or l.startswith("Output"):
                break
            p = l.split()
            if len(p) >= 4:
                meta.append(dict(stage=int(p[0]), x=float(p[1]), y=float(p[2]),
                                 elev=float(p[3])))
    except StopIteration:
        pass
    rows = [[float(x) for x in l.split()] for l in lines[i + 2:] if l.strip()]
    arr = np.asarray(rows, dtype=np.float64)
    return arr, meta


# --------------------------------------------------------------------------
# 2. 探针取值：窗口内湿格最大水深（PLAN §16.3）
# --------------------------------------------------------------------------
def window_wet_max(stage: np.ndarray, probe_indices: list[int],
                   wet_threshold: float = WET_THRESHOLD_M) -> np.ndarray:
    """对每一行，取窗口探针中湿格（h > threshold）的最大水深；全干则为 NaN。"""
    sub = stage[:, [1 + k for k in probe_indices]]
    wet = sub > wet_threshold
    hmax = np.where(wet, sub, -np.inf).max(axis=1)
    hmax = np.where(np.isfinite(hmax), hmax, np.nan)
    return hmax


# --------------------------------------------------------------------------
# 3. 边界通量与质量账目（不读 .mass 的 Qout）
# --------------------------------------------------------------------------
def read_bdy(path: Path | str) -> dict[str, np.ndarray]:
    """读 LISFLOOD .bdy（每段：名称 / 'N seconds' / N 行 'value time'）。"""
    lines = Path(path).read_text().splitlines()
    out: dict[str, np.ndarray] = {}
    i = 1
    while i < len(lines):
        name = lines[i].strip()
        if not name:
            i += 1
            continue
        n = int(lines[i + 1].split()[0])
        i += 2
        out[name] = np.array([[float(x) for x in lines[i + j].split()]
                              for j in range(n)])
        i += n
    return out


def cumulative_inflow(bdy: dict[str, np.ndarray], t: float, width_m: float) -> float:
    """累计入流体积（m³）到时刻 t。侧边界 QVAR 值 = 单宽流量 m²/s，乘 dx。

    PLAN §14：.bdy 线性插值且 t≥t_last 钳制末值。
    """
    tot = 0.0
    for a in bdy.values():
        v, ts = a[:, 0], a[:, 1]
        if t <= 0:
            continue
        m = ts < t
        tt = np.concatenate([[0.0], ts[m], [t]])
        vv = np.concatenate([[v[0]], v[m], [v[m][-1]]])
        tot += float(np.trapezoid(vv, tt)) * width_m
    return tot


def outflow_volume(flux_series: np.ndarray, times: np.ndarray) -> float:
    """出口体积（m³）：flux_series 已是 m³/s（正=出流）。梯形积分。"""
    return float(np.trapezoid(flux_series, times))


def emass(dv: float, qin: float, qout: float) -> float:
    """E_mass = |ΔV − (Qin − Qout)| / Qin（PLAN §14 自算账目）。"""
    denom = abs(qin)
    if denom < 1e-9:
        return float("nan")
    return abs(dv - (qin - qout)) / denom


# --------------------------------------------------------------------------
# 4. 站点评分：NSE_rise / RMSE_rise / 峰现时差
# --------------------------------------------------------------------------
def _nse(sim: np.ndarray, obs: np.ndarray) -> float | None:
    den = float(np.sum((obs - obs.mean()) ** 2))
    if den <= 0:
        return None
    return float(1.0 - np.sum((sim - obs) ** 2) / den)


def _rmse(sim: np.ndarray, obs: np.ndarray) -> float:
    return float(np.sqrt(np.mean((sim - obs) ** 2)))


def evaluate_rise(t_sim_h: np.ndarray, h_sim: np.ndarray,
                  t_obs_h: np.ndarray, h_obs: np.ndarray,
                  base_time_h: float | None = None,
                  max_match_gap_h: float = 6.0) -> dict:
    """相对涨水评估（口径同旧项目 evaluate_station_fit，datum_closed=False）。

    - 模拟序列在观测时刻线性插值；观测时刻距最近有效模拟帧 > max_match_gap_h 则丢弃
    - base：base_time_h 给定则取最近值（±3 h 内），否则取首个匹配值
    - NSE_rise = nse(sim−base_sim, obs−base_obs)
    - 峰现时差 = argmax(sim) − argmax(obs)
    """
    ts = np.asarray(t_sim_h, float)
    hs = np.asarray(h_sim, float)
    ok = np.isfinite(ts) & np.isfinite(hs)
    ts, hs = ts[ok], hs[ok]
    o = np.argsort(ts)
    ts, hs = ts[o], hs[o]
    ts, ui = np.unique(ts, return_index=True)
    hs = hs[ui]

    to = np.asarray(t_obs_h, float)
    ho = np.asarray(h_obs, float)
    ok = np.isfinite(to) & np.isfinite(ho)
    to, ho = to[ok], ho[ok]
    o = np.argsort(to)
    to, ho = to[o], ho[o]

    if ts.size < 2 or to.size < 2:
        return dict(status="insufficient_data", n_matched=0,
                    nse_rise=None, rmse_rise_m=None, peak_timing_h=None)

    keep = []
    for ti in to:
        if ti < ts[0] - max_match_gap_h or ti > ts[-1] + max_match_gap_h:
            continue
        if float(np.min(np.abs(ts - ti))) > max_match_gap_h:
            continue
        keep.append(ti)
    keep = np.asarray(keep, float)
    if keep.size < 2:
        return dict(status="no_overlap_within_gap", n_matched=int(keep.size),
                    nse_rise=None, rmse_rise_m=None, peak_timing_h=None)
    sim_m = np.interp(keep, ts, hs)
    obs_m = np.interp(keep, to, ho)

    if base_time_h is None:
        s_base, o_base = float(hs[0]), float(ho[0])
        base_used = "first_matched"
    else:
        si = int(np.argmin(np.abs(ts - base_time_h)))
        oi = int(np.argmin(np.abs(to - base_time_h)))
        s_base, o_base = float(hs[si]), float(ho[oi])
        base_used = f"t={base_time_h:.1f}h"

    rise_sim = sim_m - s_base
    rise_obs = obs_m - o_base
    nse = _nse(rise_sim, rise_obs)
    rmse = _rmse(rise_sim, rise_obs)
    sim_peak_t = float(ts[int(np.argmax(hs))])
    obs_peak_t = float(to[int(np.argmax(ho))])
    return dict(
        status="evaluated", n_matched=int(keep.size), base=base_used,
        sim_base_m=round(s_base, 3), obs_base_m=round(o_base, 3),
        nse_rise=None if nse is None else round(nse, 4),
        rmse_rise_m=round(rmse, 4),
        peak_timing_h=round(sim_peak_t - obs_peak_t, 2),
        sim_peak_m=round(float(hs[int(np.argmax(hs))]), 3),
        obs_peak_m=round(float(ho[int(np.argmax(ho))]), 3),
        sim_peak_t_h=round(sim_peak_t, 2), obs_peak_t_h=round(obs_peak_t, 2),
        # 口径同旧项目 hydro_evaluator.py：rise = 峰值 − 基准（不是 max−min）
        sim_rise_m=round(float(rise_sim.max()), 3),
        obs_rise_m=round(float(rise_obs.max()), 3),
    )


def gate_check(metrics: dict) -> dict:
    """对单站指标套用 PLAN §1 门限（None 视为不通过）。"""
    def ok(v, lim, le=True):
        if v is None:
            return False
        return bool(v <= lim) if le else bool(v >= lim)
    return dict(
        nse_rise=ok(metrics.get("nse_rise"), GATE["nse_rise"], le=False),
        rmse_rise_m=ok(metrics.get("rmse_rise_m"), GATE["rmse_rise_m"]),
        peak_timing_h=ok(metrics.get("peak_timing_h"), GATE["peak_timing_h"],
                         le=True) if metrics.get("peak_timing_h") is not None else False,
    )
