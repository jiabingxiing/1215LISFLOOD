"""PLAN22 诊断公用函数：时区、观测 QC、峰值识别、涨水段窗口、指标重算。

本模块只做后处理，不修改地形/参数。所有函数显式接受时区与窗口参数，
避免脚本里再散落魔数。legacy 指标仍由 `lfp.metrics.evaluate_rise` 保留，
这里提供显式拆分的函数并与其逐项对照。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TZ = "Asia/Shanghai"


# --------------------------------------------------------------------------
# 1. 时间
# --------------------------------------------------------------------------
def to_local_time(series: pd.Series) -> pd.Series:
    """任意时间列 -> Asia/Shanghai 带时区时间。

    - datetime64 无时区：按 Asia/Shanghai 本地时间解释；
    - Excel 序列值（1899-12-30 起算天数）：转 Asia/Shanghai；
    - 带时区：转换到 Asia/Shanghai。
    """
    s = pd.Series(series)
    if pd.api.types.is_datetime64_any_dtype(s.dtype):
        ts = pd.to_datetime(s)
    elif np.issubdtype(s.dtype, np.number):
        ts = pd.Timestamp("1899-12-30") + pd.to_timedelta(s.astype(float), unit="D")
    else:
        ts = pd.to_datetime(s, errors="coerce")
    if ts.dt.tz is None:
        return ts.dt.tz_localize(TZ)
    return ts.dt.tz_convert(TZ)


def hours_since(t: pd.Series, t0: pd.Timestamp) -> np.ndarray:
    """带时区时间 -> 相对 t0（Asia/Shanghai）的小时数。"""
    return ((pd.to_datetime(t) - t0).dt.total_seconds() / 3600.0).to_numpy()


# --------------------------------------------------------------------------
# 2. 观测 QC
# --------------------------------------------------------------------------
def qc_flags(z: np.ndarray, q: np.ndarray | None = None,
             jump_m_per_h: float = 3.0, const_min_hours: int = 6,
             max_gap_h: int = 2) -> dict:
    """对一条等间隔逐时序列返回 QC 统计与标志。

    - missing：Z/Q 均为 NaN；
    - interpolated：缺口 ≤ max_gap_h 的小缺口（由调用方实际插值后标记）；
    - jump：|ΔZ| > jump_m_per_h；
    - constant：连续 const_min_hours 以上 Z 不变（与 lfp.hydro 口径一致）；
    - long_gap：缺口 > max_gap_h（不得线性补齐）。
    """
    z = np.asarray(z, dtype=float)
    n = z.size
    missing = ~np.isfinite(z) if q is None else (~np.isfinite(z) & ~np.isfinite(q))
    dz = np.diff(z, prepend=np.nan)
    jump = np.abs(dz) > jump_m_per_h
    const = np.zeros(n, dtype=bool)
    run = 0
    for i in range(n):
        if i > 0 and np.isfinite(z[i]) and np.isfinite(z[i - 1]) and abs(z[i] - z[i - 1]) < 1e-6:
            run += 1
        else:
            run = 1
        if run >= const_min_hours:
            const[max(0, i - const_min_hours + 1):i + 1] = True
    # 缺口长度
    gaps = []
    i = 0
    while i < n:
        if missing[i]:
            j = i
            while j < n and missing[j]:
                j += 1
            gaps.append((i, j - i))
            i = j
        else:
            i += 1
    long_gap = np.zeros(n, dtype=bool)
    for start, length in gaps:
        if length > max_gap_h:
            long_gap[start:start + length] = True
    return dict(n=int(n), n_missing=int(missing.sum()),
                n_long_gap=int(long_gap.sum()),
                gaps=[dict(start_idx=int(a), length_h=int(b)) for a, b in gaps],
                n_jump=int(jump.sum()), n_constant=int(const.sum()),
                missing=missing, jump=jump, constant=const, long_gap=long_gap)


def qc_station_series(times: pd.Series, z: np.ndarray, q: np.ndarray,
                      jump_m_per_h: float = 3.0,
                      const_min_hours: int = 6) -> pd.DataFrame:
    """逐时完整重采样 + QC（不插补长缺口；≤2 h 小缺口线性插补并标记）。"""
    t = to_local_time(times)
    df = pd.DataFrame({"time": t.to_numpy(), "Z": np.asarray(z, float),
                       "Q": np.asarray(q, float)}).sort_values("time")
    full = pd.date_range(df["time"].min(), df["time"].max(), freq="h", tz=TZ)
    df = df.set_index("time").reindex(full).rename_axis("time").reset_index()
    qc = qc_flags(df["Z"].to_numpy(), df["Q"].to_numpy(), jump_m_per_h,
                  const_min_hours, max_gap_h=2)
    interp = np.zeros(len(df), dtype=bool)
    for col in ("Z", "Q"):
        s = df[col].copy()
        s_i = s.interpolate(limit=2, limit_area="inside")
        interp |= (s.isna() & s_i.notna()).to_numpy()
        df[col] = s_i
    df["qc_flag"] = ""
    df.loc[qc["missing"], "qc_flag"] = "missing"
    df.loc[qc["jump"], "qc_flag"] = "jump"
    df.loc[qc["constant"], "qc_flag"] = "constant"
    df.loc[qc["long_gap"], "qc_flag"] = "missing"
    df.loc[interp, "qc_flag"] = np.where(df.loc[interp, "qc_flag"] == "",
                                         "interpolated", df.loc[interp, "qc_flag"])
    df["interpolated"] = interp
    return df


# --------------------------------------------------------------------------
# 3. 峰值与涨水段
# --------------------------------------------------------------------------
def peak_info(t_h: np.ndarray, v: np.ndarray) -> dict:
    """argmax 峰值定义：返回峰值、时刻与平台宽度（±0.05 m / ±0.10 m）。"""
    t_h = np.asarray(t_h, float)
    v = np.asarray(v, float)
    ok = np.isfinite(t_h) & np.isfinite(v)
    t_h, v = t_h[ok], v[ok]
    if v.size == 0:
        return dict(status="empty")
    i = int(np.argmax(v))
    out = dict(peak=float(v[i]), t_peak_h=float(t_h[i]),
               method="argmax（时间序列最大值，首个最大值）")
    for tol in (0.05, 0.10):
        near = t_h[v >= v[i] - tol]
        out[f"plateau_tol_{tol:.2f}"] = dict(
            start_h=float(near.min()) if near.size else None,
            end_h=float(near.max()) if near.size else None,
            width_h=float(near.max() - near.min()) if near.size else None)
    return out


def rise_window(t_h: np.ndarray, v: np.ndarray, t_base: float,
                t_end: float | None = None) -> np.ndarray:
    """涨水段窗口：从基准时刻 t_base 到 t_end（缺省到序列末端）。

    注意：旧项目 `evaluate_station_fit` 的“相对涨水”指标实际使用
    **全部匹配时刻**（base 之后整段，含退水段），并非只取上升段。
    本函数显式给出窗口，供审计脚本同时输出两种口径。
    """
    t_h = np.asarray(t_h, float)
    m = np.isfinite(t_h) & (t_h >= t_base - 1e-9)
    if t_end is not None:
        m &= t_h <= t_end + 1e-9
    return m


def peak_timing(t_sim_peak: float, t_obs_peak: float) -> float:
    """Δt_peak = t_peak_sim − t_peak_obs；正值 = 模拟峰偏晚。"""
    return float(t_sim_peak) - float(t_obs_peak)
