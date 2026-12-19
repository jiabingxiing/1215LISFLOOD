"""P24R1-03：HOO 候选并列评价（不按指标选候选）。

* 所有候选（HOO-A/B/C/D × 断面 × station）都计算、都输出；
* 指标以相对水位异常 ΔZ 为基础：NSE/RMSE/Bias/KGE、涨水幅度、25/50/75% 上涨时间、
  argmax 峰时差、平台/退水指标（由 observation_operator.rising_metrics 给出）；
* 流量峰时差仅作诊断，标注 Q 来源（无评级曲线表，Q 与 Z 不独立）；
* HOO-A 必须能复现 E2 基线 eval.json 的站指标（回归检查）。
"""
from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd

from .observation_operator import compare_series, rising_metrics, timing_quantile_widths


def _round_dict(d: dict, keys: Iterable[str], nd: int = 3) -> dict:
    out = {}
    for k in keys:
        v = d.get(k)
        out[k] = (round(v, nd) if isinstance(v, (int, float, np.floating))
                  and np.isfinite(v) else (None if v is None or
                                           (isinstance(v, float) and not np.isfinite(v))
                                           else v))
    return out


def candidate_metrics(stage_df: pd.DataFrame, obs: dict, base_time_h: float = 48.0,
                      station_id: str | None = None) -> pd.DataFrame:
    """逐候选指标表。obs: station_id → {t_h, Z, Q}。"""
    rows = []
    sub = stage_df if station_id is None else stage_df[stage_df.station_id == station_id]
    for cid, g in sub.groupby("candidate_id", sort=False):
        g = g.sort_values("t_h")
        y = g["stage_value"].to_numpy(float)
        t = g["t_h"].to_numpy(float)
        ok = np.isfinite(y)
        if ok.sum() < 2:
            rows.append(dict(candidate_id=cid, geometry_id=g.geometry_id.iloc[0],
                             station_id=g.station_id.iloc[0],
                             hoo_class=g.hoo_class.iloc[0],
                             statistic=g.stage_statistic.iloc[0],
                             status="no_valid_stage"))
            continue
        o = obs.get(str(g.station_id.iloc[0]))
        if not o:
            rows.append(dict(candidate_id=cid, geometry_id=g.geometry_id.iloc[0],
                             station_id=g.station_id.iloc[0],
                             hoo_class=g.hoo_class.iloc[0], status="no_obs"))
            continue
        r = compare_series(t[ok], y[ok], o["t_h"], o["Z"], base_time_h=base_time_h)
        row = dict(
            candidate_id=cid, geometry_id=g.geometry_id.iloc[0],
            station_id=str(g.station_id.iloc[0]), hoo_class=g.hoo_class.iloc[0],
            statistic=g.stage_statistic.iloc[0],
            status=r.get("status"), n_matched=r.get("n"),
            base=r.get("base"), sim_base_m=r.get("sim_base"),
            obs_base_m=r.get("obs_base"),
            bias_m=r.get("bias_m"), rmse_m=r.get("rmse_m"), nse_rise=r.get("nse_rise"),
            kge=r.get("kge"), kge_r=r.get("kge_r"), kge_alpha=r.get("kge_alpha"),
            kge_beta=r.get("kge_beta"),
            sim_rise_m=r.get("sim_rise_m"), obs_rise_m=r.get("obs_rise_m"),
            peak_timing_h=r.get("peak_timing_h"), argmax_diff_h=r.get("argmax_diff_h"),
        )
        for key in ("sim_timing", "obs_timing"):
            tt = r.get(key, {}) or {}
            for k in ("t25_h", "t50_h", "t75_h", "t_rise_start_h",
                      "plateau_start_h", "plateau_end_h", "plateau_center_h",
                      "plateau_duration_h", "recession_half_duration_h",
                      "recession_90pct_duration_h", "peak_t_h", "rise_amplitude_m"):
                row[f"{key.split('_')[0]}_{k}"] = tt.get(k)
        # 横向离散（同一断面所有湿格）：全时段中位 IQR
        row["n_wet_min"] = int(g["n_wet"].min()) if "n_wet" in g else None
        row["n_wet_max"] = int(g["n_wet"].max()) if "n_wet" in g else None
        row["n_valid_median"] = (float(g["n_valid"].median())
                                 if "n_valid" in g else None)
        row["n_nodata_max"] = int(g["n_nodata"].max()) if "n_nodata" in g else None
        if "frac_wet" in g:
            row["frac_wet_median"] = float(np.nanmedian(g["frac_wet"].to_numpy(float)))
        rows.append(row)
    return pd.DataFrame(rows)


def q_peak_table(flux_df: pd.DataFrame, obs: dict, base_time_h: float = 48.0) -> pd.DataFrame:
    """模型断面通量峰时 vs 观测 Q 峰时（诊断；Q 来源未核实，不独立于 Z）。"""
    rows = []
    for gid, g in flux_df.groupby("geometry_id", sort=False):
        g = g.sort_values("t_h")
        y = g["Q_n_m3s"].to_numpy(float)
        t = g["t_h"].to_numpy(float)
        ok = np.isfinite(y)
        if ok.sum() < 2:
            continue
        i = int(np.argmax(y))
        t_peak = float(t[i])
        base_i = int(np.argmin(np.abs(t - base_time_h)))
        sid = str(g.station_id.iloc[0])
        o = obs.get(sid)
        obs_peak_t = obs_peak_q = None
        if o is not None:
            q = np.asarray(o["Q"], float)
            to = np.asarray(o["t_h"], float)
            j = int(np.nanargmax(q)) if np.isfinite(q).any() else -1
            if j >= 0:
                obs_peak_t = float(to[j])
                obs_peak_q = float(q[j])
        rows.append(dict(
            geometry_id=gid, station_id=sid, t_h=t_peak,
            Q_peak_m3s=float(y[i]), Q_base_m3s=float(y[base_i]),
            Q_rise_m3s=float(y[i] - y[base_i]),
            obs_Q_peak_m3s=obs_peak_q, obs_Q_peak_t_h=obs_peak_t,
            q_peak_timing_h=(None if obs_peak_t is None else round(t_peak - obs_peak_t, 3)),
            q_provenance=("UNCONFIRMED: 工作簿无评级曲线/测流方法换算，Q 与 Z 不独立；"
                          "仅诊断，不重复加权"),
        ))
    return pd.DataFrame(rows)


def baseline_reproduction(metrics: pd.DataFrame, eval_json: dict,
                         station_ids=("80704100", "80704000")) -> pd.DataFrame:
    """HOO-A 与 E2 eval.json 的 NSE/RMSE/峰时对比（应逐位一致或仅舍入差）。"""
    rows = []
    for sid in station_ids:
        ev = eval_json["stations"].get(sid, {})
        m = metrics[(metrics.station_id == sid)
                    & (metrics.candidate_id.str.endswith("__HOO-A"))
                    & (metrics.geometry_id.str.contains("HOO_A_OFFICIAL_WINDOW"))]
        if m.empty:
            rows.append(dict(station_id=sid, status="missing_HOO_A"))
            continue
        m = m.iloc[0]
        rows.append(dict(
            station_id=sid, status="compared",
            baseline_nse=ev.get("nse_rise"), hooA_nse=m.get("nse_rise"),
            d_nse=None if ev.get("nse_rise") is None else round(m.get("nse_rise") - ev["nse_rise"], 4),
            baseline_rmse=ev.get("rmse_rise_m"), hooA_rmse=m.get("rmse_m"),
            d_rmse=None if ev.get("rmse_rise_m") is None else round(m.get("rmse_m") - ev["rmse_rise_m"], 4),
            baseline_peak_h=ev.get("peak_timing_h"), hooA_peak_h=m.get("peak_timing_h"),
            baseline_n=ev.get("n_matched"), hooA_n=m.get("n_matched"),
            reproduction_ok=bool(
                abs((m.get("nse_rise") or 0) - (ev.get("nse_rise") or 0)) <= 5e-3
                and abs((m.get("rmse_m") or 0) - (ev.get("rmse_rise_m") or 0)) <= 5e-3
                and int(m.get("n_matched")) == int(ev.get("n_matched"))),
        ))
    return pd.DataFrame(rows)


def spread_across_sections(metrics: pd.DataFrame, station_id: str,
                           hoo_class: str = "HOO-C") -> dict:
    """同一站多个候选断面的指标散布（不选优，用于报告不确定性）。"""
    m = metrics[(metrics.station_id == station_id) & (metrics.hoo_class == hoo_class)]
    if m.empty:
        return dict(status="no_candidates")
    return dict(
        status="ok", n_candidates=int(len(m)),
        nse_min=float(m["nse_rise"].min()), nse_max=float(m["nse_rise"].max()),
        rmse_min=float(m["rmse_m"].min()), rmse_max=float(m["rmse_m"].max()),
        peak_min=float(m["peak_timing_h"].min()),
        peak_max=float(m["peak_timing_h"].max()),
        sim_rise_min=float(m["sim_rise_m"].min()),
        sim_rise_max=float(m["sim_rise_m"].max()),
    )


def hoo_a_vs_bcd(metrics: pd.DataFrame) -> pd.DataFrame:
    """同站 HOO-A 与 HOO-B/C/D 的差值（只描述，不用于选候选）。"""
    rows = []
    for sid, g in metrics.groupby("station_id"):
        a = g[g.hoo_class == "HOO-A"]
        if a.empty:
            continue
        a = a.iloc[0]
        for cid, r in g[g.hoo_class != "HOO-A"].iterrows():
            rows.append(dict(
                station_id=sid, candidate_id=r["candidate_id"],
                hoo_class=r["hoo_class"], delta_nse=r["nse_rise"] - a["nse_rise"],
                delta_rmse=r["rmse_m"] - a["rmse_m"],
                delta_peak_h=r["peak_timing_h"] - a["peak_timing_h"],
                delta_sim_rise=r["sim_rise_m"] - a["sim_rise_m"],
            ))
    return pd.DataFrame(rows)
