"""P24R1-01/A：水文观测算子（HOO, Hydrological Observation Operator）。

核心口径（PLAN24-R1 §3）：

* 站点坐标、站房位置、测验断面、代表河段是不同实体，分开存储；
* 观测算子不是"官方坐标下一个栅格"，而是明确空间对象（窗口/断面/断面中心）；
* 垂向基准未闭合 → 只比较相对水位异常 ΔZ(t)=Z(t)−Z(t0)；
* 候选集合（HOO-A/B/C/D）全部输出，禁止按 RMSE 选候选。

本模块不读文件、不写文件，只做纯数值计算，便于单元测试。
"""
from __future__ import annotations

from typing import Iterable, Sequence

import numpy as np

WET_THRESHOLD_M = 0.05          # 与 PLAN §16.3、E2 探针口径一致
WINDOW_SIZE = 5                 # 原 5×5 窗口
BASE_TIME_H = 48.0              # E2 事件起点 t=48 h（预热 48 h）
MAX_MATCH_GAP_H = 6.0           # 与 metrics.evaluate_rise 一致
PLATEAU_TOL_M = 0.05            # 峰顶平台容差（与湿阈值同量级，固定不调）
RISE_START_M = 0.05              # 涨水起点阈值

MISSING = -9999.0


# --------------------------------------------------------------------------
# 1. 窗口 / 断面采样
# --------------------------------------------------------------------------
def window_cells(row: int, col: int, k: int = WINDOW_SIZE) -> list[tuple[int, int]]:
    """以 (row, col) 为中心的 k×k 窗口，行优先；越界由调用方用 shape 检查。"""
    half = k // 2
    return [(int(row) + dr, int(col) + dc)
            for dr in range(-half, half + 1)
            for dc in range(-half, half + 1)]


def _valid(h) -> float:
    v = float(h)
    return np.isfinite(v) and abs(v - MISSING) > 1e-6


def window_stats(h: np.ndarray, dem: np.ndarray | None, row: int, col: int,
                 k: int = WINDOW_SIZE, wet_threshold: float = WET_THRESHOLD_M) -> dict:
    """HOO-A 原 5×5 窗口统计：湿格最大水深（正式旧口径）+ WSE/中位等诊断。

    返回 value_h（湿格最大 h，旧口径）、value_wse（对应湿格最大 WSE）、
    中位数、均值、n_wet/n_valid/n_window、是否含 NoData。
    """
    h = np.asarray(h, float)
    cells = window_cells(row, col, k)
    hs, ws, valid, nodata = [], [], 0, 0
    for r, c in cells:
        if not (0 <= r < h.shape[0] and 0 <= c < h.shape[1]):
            nodata += 1
            continue
        v = float(h[r, c])
        if not _valid(v):
            nodata += 1
            continue
        valid += 1
        if v > wet_threshold:
            hs.append(v)
            if dem is not None and np.isfinite(dem[r, c]):
                ws.append(float(dem[r, c]) + v)
    hs = np.asarray(hs, float)
    return dict(
        value_h=float(hs.max()) if hs.size else np.nan,          # 旧 5×5 正式口径
        value_wse=float(np.max(ws)) if ws else np.nan,
        h_median=float(np.median(hs)) if hs.size else np.nan,
        h_mean=float(hs.mean()) if hs.size else np.nan,
        n_wet=int(hs.size), n_valid=int(valid), n_window=int(k * k),
        n_nodata=int(nodata),
        frac_wet=float(hs.size / k * k) if k else np.nan,
        center_h=float(h[row, col]) if (0 <= row < h.shape[0] and 0 <= col < h.shape[1]
                                       and _valid(h[row, col])) else np.nan,
        status="wet" if hs.size else "dry_or_nodata",
    )


def robust_wet_stats(h: np.ndarray, dem: np.ndarray | None,
                     cells: Sequence[tuple[int, int]],
                     weights: Sequence[float] | None = None,
                     wet_threshold: float = WET_THRESHOLD_M) -> dict:
    """HOO-C/D：断面内有效主槽湿格的水深/WSE 稳健统计。

    * 只用 h > wet_threshold 的有效湿格；干格/NoData 不参与；
    * 中位数 = HOO-C，权重均值（权重=断面有效长度）= HOO-D；
    * 若 dem 给定，同时输出 WSE=dem+h 的统计；否则 WSE 为 NaN；
    * 只给相对水位异常使用；不用于绝对水位误差。
    """
    h = np.asarray(h, float)
    dem = None if dem is None else np.asarray(dem, float)
    cells = [(int(r), int(c)) for r, c in cells]
    w = np.ones(len(cells)) if weights is None else np.asarray(weights, float)
    if len(w) != len(cells):
        raise ValueError("weights 与 cells 长度不一致")
    hv, wv, wt, invalid, dry = [], [], [], 0, 0
    for (r, c), wi in zip(cells, w):
        if not (0 <= r < h.shape[0] and 0 <= c < h.shape[1]):
            invalid += 1
            continue
        v = float(h[r, c])
        if not _valid(v):
            invalid += 1
            continue
        if v <= wet_threshold:
            dry += 1
            continue
        hv.append(v)
        wt.append(float(wi))
        wv.append(float(dem[r, c]) + v if dem is not None and np.isfinite(dem[r, c]) else np.nan)
    hv = np.asarray(hv, float)
    wv = np.asarray(wv, float)
    wt = np.asarray(wt, float)

    def _stat(a, fn, default=np.nan):
        if a.size == 0:
            return default
        m = np.isfinite(a)
        return float(fn(a[m])) if m.any() else default

    def _wmean(a):
        if a.size == 0:
            return np.nan
        m = np.isfinite(a) & np.isfinite(wt) & (wt > 0)
        if not m.any():
            return np.nan
        return float(np.sum(a[m] * wt[m]) / np.sum(wt[m]))

    out = dict(
        n_cells=int(len(cells)), n_valid=int(len(cells) - invalid),
        n_dry=int(dry), n_wet=int(hv.size), n_nodata=int(invalid),
        frac_wet=float(hv.size / max(len(cells) - invalid, 1)),
        h_median=_stat(hv, np.median), h_mean=_stat(hv, np.mean),
        h_wmean=_wmean(hv), h_min=_stat(hv, np.min), h_max=_stat(hv, np.max),
        h_q25=_stat(hv, lambda a: np.percentile(a, 25)),
        h_q75=_stat(hv, lambda a: np.percentile(a, 75)),
        wse_median=_stat(wv, np.median), wse_mean=_stat(wv, np.mean),
        wse_wmean=_wmean(wv), wse_min=_stat(wv, np.min), wse_max=_stat(wv, np.max),
        wse_q25=_stat(wv, lambda a: np.percentile(a, 25)),
        wse_q75=_stat(wv, lambda a: np.percentile(a, 75)),
        status="wet" if hv.size else ("dry" if dry and not invalid else "no_valid"),
    )
    return out


def lateral_gradient(wse: np.ndarray, offsets: np.ndarray, wet: np.ndarray) -> float:
    """断面横向水面梯度（m/m）：湿格 WSE 对断面偏移的 OLS 斜率，样本<3 返回 NaN。"""
    wse = np.asarray(wse, float)
    off = np.asarray(offsets, float)
    ok = np.asarray(wet, bool) & np.isfinite(wse) & np.isfinite(off)
    if ok.sum() < 3:
        return float("nan")
    x = off[ok] - off[ok].mean()
    y = wse[ok] - wse[ok].mean()
    den = float(np.sum(x * x))
    return float(np.sum(x * y) / den) if den > 0 else float("nan")


# --------------------------------------------------------------------------
# 2. 相对水位异常与时间指标
# --------------------------------------------------------------------------
def anomaly(series, base_value: float) -> np.ndarray:
    """ΔZ(t)=Z(t)−Z(t0)（基准相同即可；加常数偏移后不变）。"""
    a = np.asarray(series, float)
    return a - float(base_value)


def clean_timeseries(t, y) -> tuple[np.ndarray, np.ndarray]:
    """排序、去非有限值、重复时间取均值（重复/缺测/非均匀间隔的处理入口）。"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    ok = np.isfinite(t) & np.isfinite(y)
    t, y = t[ok], y[ok]
    if t.size == 0:
        return t, y
    order = np.argsort(t, kind="stable")
    t, y = t[order], y[order]
    ut, inv = np.unique(t, return_inverse=True)
    if ut.size != t.size:
        s = np.zeros(ut.size, float)
        n = np.zeros(ut.size, float)
        np.add.at(s, inv, y)
        np.add.at(n, inv, 1)
        y = s / n
        t = ut
    return t, y


def _first_crossing(t: np.ndarray, y: np.ndarray, level: float,
                    start_index: int = 0) -> float:
    """从 start_index 起第一次 y≥level 的线性插值时间；未达到返回 NaN。"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    if y.size == 0:
        return float("nan")
    if y[start_index] >= level:
        return float(t[start_index])
    for i in range(start_index + 1, y.size):
        if y[i] >= level:
            y0, y1 = y[i - 1], y[i]
            if y1 == y0:
                return float(t[i])
            frac = (level - y0) / (y1 - y0)
            return float(t[i - 1] + frac * (t[i] - t[i - 1]))
    return float("nan")


def _first_below(t: np.ndarray, y: np.ndarray, level: float,
                 start_index: int) -> float:
    """从 start_index 起首次 y≤level 的线性插值时间。"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    if start_index >= y.size:
        return float("nan")
    if y[start_index] <= level:
        return float(t[start_index])
    for i in range(start_index + 1, y.size):
        if y[i] <= level:
            y0, y1 = y[i - 1], y[i]
            if y1 == y0:
                return float(t[i])
            frac = (level - y0) / (y1 - y0)
            return float(t[i - 1] + frac * (t[i] - t[i - 1]))
    return float("nan")


def rising_metrics(t_h, y, base_time_h: float = BASE_TIME_H,
                   plateau_tol: float = PLATEAU_TOL_M,
                   rise_start_m: float = RISE_START_M) -> dict:
    """涨水过程指标（相对基准；不依赖绝对垂向基准）。

    输出：峰值、峰时、涨水幅度、涨水起点、25/50/75% 上涨时间、平台起止/中点/时长、
    峰后 50%/10% 退水时间。
    """
    t, y = clean_timeseries(t_h, y)
    if t.size < 2:
        return dict(status="insufficient")
    base_i = int(np.argmin(np.abs(t - base_time_h)))
    base = float(y[base_i])
    an = y - base
    sel = t >= t[base_i]
    if sel.sum() < 2:
        return dict(status="insufficient_after_base")
    ts, an_s, ys = t[sel], an[sel], y[sel]
    peak_i = int(np.argmax(ys))
    peak = float(ys[peak_i])
    peak_t = float(ts[peak_i])
    rise_amp = float(np.max(an_s))
    if not np.isfinite(rise_amp) or rise_amp <= 0:
        rise_amp = 0.0
    t_start = _first_crossing(ts, an_s, rise_start_m)
    fracs = {}
    for q in (0.25, 0.50, 0.75):
        fracs[f"t{q*100:.0f}_h"] = _first_crossing(ts, an_s, q * rise_amp)
    # 峰顶平台：包含 argmax 的、≥max−tol 的连续段
    ok_plat = an_s >= (rise_amp - plateau_tol)
    i0 = peak_i
    while i0 > 0 and ok_plat[i0 - 1]:
        i0 -= 1
    i1 = peak_i
    while i1 < len(ok_plat) - 1 and ok_plat[i1 + 1]:
        i1 += 1
    p_start, p_end = float(ts[i0]), float(ts[i1])
    p_dur = p_end - p_start
    weights = an_s[i0:i1 + 1] - (rise_amp - plateau_tol)
    weights = np.maximum(weights, 0)
    if weights.sum() > 0:
        p_center = float(np.sum(ts[i0:i1 + 1] * weights) / weights.sum())
    else:
        p_center = 0.5 * (p_start + p_end)
    rec50 = _first_below(ts, an_s, 0.5 * rise_amp, peak_i)
    rec10 = _first_below(ts, an_s, 0.10 * rise_amp, peak_i)
    return dict(
        status="ok", base_t_h=float(t[base_i]), base_value=base,
        peak_t_h=peak_t, peak_value=peak, rise_amplitude_m=rise_amp,
        t_rise_start_h=t_start, **fracs,
        plateau_start_h=p_start, plateau_end_h=p_end,
        plateau_center_h=p_center, plateau_duration_h=p_dur,
        recession_half_h=rec50, recession_90pct_h=rec10,
        recession_half_duration_h=(rec50 - peak_t) if np.isfinite(rec50) else float("nan"),
        recession_90pct_duration_h=(rec10 - peak_t) if np.isfinite(rec10) else float("nan"),
    )


def _nse(sim: np.ndarray, obs: np.ndarray) -> float:
    den = float(np.sum((obs - obs.mean()) ** 2))
    if den <= 1e-12:
        return float("nan")
    return float(1.0 - np.sum((sim - obs) ** 2) / den)


def kge_components(sim: np.ndarray, obs: np.ndarray) -> dict:
    """KGE 及分量（r, alpha=σ_sim/σ_obs, beta=μ_sim/μ_obs）。"""
    sim = np.asarray(sim, float)
    obs = np.asarray(obs, float)
    if sim.size < 3:
        return dict(kge=np.nan, kge_r=np.nan, kge_alpha=np.nan, kge_beta=np.nan)
    s_s, s_o = float(np.std(sim)), float(np.std(obs))
    if s_s <= 0 or s_o <= 0 or abs(float(np.mean(obs))) < 1e-12:
        return dict(kge=np.nan, kge_r=np.nan, kge_alpha=np.nan, kge_beta=np.nan)
    r = float(np.corrcoef(sim, obs)[0, 1])
    alpha = s_s / s_o
    beta = float(np.mean(sim) / np.mean(obs))
    kge = float(1.0 - np.sqrt((r - 1.0) ** 2 + (alpha - 1.0) ** 2 + (beta - 1.0) ** 2))
    return dict(kge=kge, kge_r=r, kge_alpha=alpha, kge_beta=beta)


def compare_series(t_sim_h, sim, t_obs_h, obs, base_time_h: float = BASE_TIME_H,
                   max_gap_h: float = MAX_MATCH_GAP_H) -> dict:
    """模拟 vs 观测的相对水位异常指标（同一基准时刻）。

    观测时刻与模拟帧匹配规则同 `metrics.evaluate_rise`（最近帧 > max_gap 丢弃）；
    NSE/RMSE/Bias/KGE 均基于 ΔZ；同时返回模拟/观测的涨水时间指标。
    """
    ts, ys = clean_timeseries(t_sim_h, sim)
    to, yo = clean_timeseries(t_obs_h, obs)
    if ts.size < 2 or to.size < 2:
        return dict(status="insufficient_data", n=0)
    keep = []
    for ti in to:
        if ti < ts[0] - max_gap_h or ti > ts[-1] + max_gap_h:
            continue
        if float(np.min(np.abs(ts - ti))) > max_gap_h:
            continue
        keep.append(ti)
    keep = np.asarray(keep, float)
    if keep.size < 3:
        return dict(status="no_overlap_within_gap", n=int(keep.size))
    sim_m = np.interp(keep, ts, ys)
    obs_m = np.interp(keep, to, yo)
    # 基准：给定时刻最近的有效值（±3 h），若不在范围内用第一个匹配点
    if base_time_h is not None:
        si = int(np.argmin(np.abs(ts - base_time_h)))
        oi = int(np.argmin(np.abs(to - base_time_h)))
        if abs(ts[si] - base_time_h) <= 3.0 and abs(to[oi] - base_time_h) <= 3.0:
            s_base, o_base = float(ys[si]), float(yo[oi])
            base_used = f"t={base_time_h:.1f}h"
        else:
            s_base, o_base = float(sim_m[0]), float(obs_m[0])
            base_used = "first_matched"
    else:
        s_base, o_base = float(sim_m[0]), float(obs_m[0])
        base_used = "first_matched"
    sa = sim_m - s_base
    oa = obs_m - o_base
    out = dict(
        status="evaluated", n=int(keep.size), base=base_used,
        sim_base=round(s_base, 4), obs_base=round(o_base, 4),
        bias_m=round(float(np.mean(sa - oa)), 4),
        rmse_m=round(float(np.sqrt(np.mean((sa - oa) ** 2))), 4),
        nse_rise=None if not np.isfinite(_nse(sa, oa)) else round(_nse(sa, oa), 4),
        obs_rise_m=round(float(oa.max()), 4),
        sim_rise_m=round(float(sa.max()), 4),
    )
    out.update({k: (None if not np.isfinite(v) else round(v, 4))
                for k, v in kge_components(sa, oa).items()})
    sim_t = rising_metrics(ts, ys, base_time_h=base_time_h)
    obs_t = rising_metrics(to, yo, base_time_h=base_time_h)
    out["sim_timing"] = {k: (round(v, 3) if isinstance(v, float) and np.isfinite(v) else v)
                         for k, v in sim_t.items() if k != "status"}
    out["obs_timing"] = {k: (round(v, 3) if isinstance(v, float) and np.isfinite(v) else v)
                         for k, v in obs_t.items() if k != "status"}
    if "peak_t_h" in sim_t and "peak_t_h" in obs_t:
        out["peak_timing_h"] = round(sim_t["peak_t_h"] - obs_t["peak_t_h"], 3)
        out["argmax_diff_h"] = out["peak_timing_h"]
    return out


def timing_quantile_widths(series_by_candidate: dict[str, np.ndarray]) -> dict:
    """候选间离散度：同一时刻 IQR/极差（用于 HOO-C/D 与 HOO-A 对比）。"""
    keys = list(series_by_candidate)
    if len(keys) < 2:
        return dict(n_candidates=len(keys))
    a = np.vstack([np.asarray(series_by_candidate[k], float) for k in keys])
    with np.errstate(invalid="ignore"):
        return dict(
            n_candidates=len(keys),
            median_spread_iqr_m=float(np.nanmedian(np.nanpercentile(a, 75, axis=0)
                                                  - np.nanpercentile(a, 25, axis=0))),
            median_spread_range_m=float(np.nanmedian(np.nanmax(a, axis=0) - np.nanmin(a, axis=0))),
            max_spread_range_m=float(np.nanmax(np.nanmax(a, axis=0) - np.nanmin(a, axis=0))),
        )


def add_constant_offset(series, offset: float):
    """测试用：整条 WSE 加常数偏移（垂向基准平移）。"""
    return np.asarray(series, float) + float(offset)
