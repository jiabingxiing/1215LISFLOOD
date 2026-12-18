"""P23-06：宁明测站与水文强迫数据独立质量审计（只读，diagnostic_only）。

本模块不修改任何原始输入、不重生成观测，只做：
1. 原始工作簿 → 处理长表的 lineage / 缺测 / 插补 / 时区；
2. 水位序列 QC（缺测、插补、峰现平台、峰顶完整性）；
3. 误差分解（legacy S11 指标之外新增 Bias / anomaly RMSE / 涨幅 / 峰值幅度 /
   峰现时差 / 涨水斜率与历时 / 退水斜率与历时 / KGE 三分量）；
4. QVAR 溯源：当前只有流量列，未找到评级曲线/测验记录 → 不得捏造不确定带。

口径与 P22-01 一致：`base_time_h=48`（事件起点），观测/模拟相对该时刻的
anomaly 才可比较；绝对水位差因垂向基准未闭合**不得**作为精度报告。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .diagnostics import hours_since, peak_info, rise_window

TZ = "Asia/Shanghai"
SPIN_H = 48.0
CORE_STATIONS = ("80704000", "80704100")   # 宁明 / 宁明县城
QVAR_STATIONS = ("80703500", "80702200")   # E2 上游（那堪）/ 左江（龙州）


def load_raw_e2(path, sheet: str = "逐时河道水情") -> pd.DataFrame:
    """读原始 E2 工作簿的指定 sheet，保留原始列名与质量备注列。"""
    return pd.read_excel(path, sheet_name=sheet)


def load_raw_e1(path, sheet: str = "河道水情") -> pd.DataFrame:
    return pd.read_excel(path, sheet_name=sheet)


def station_raw_rows(raw: pd.DataFrame, sid: str, id_col: str) -> pd.DataFrame:
    s = raw[raw[id_col].astype(str).str.strip() == str(sid)].copy()
    return s.sort_values("时间")


def gap_spans(times: pd.Series, full_hours: int, tz: str = TZ) -> list[dict]:
    """返回等间隔逐时序列的缺测区间（原始时间戳）。"""
    t = pd.to_datetime(times)
    if t.dt.tz is None:
        t = t.dt.tz_localize(tz)
    idx = pd.date_range(t.min(), t.max(), freq="h", tz=tz)
    have = set(t.dt.tz_convert(tz).dt.floor("h"))
    missing = [x for x in idx if x not in have]
    return [{"time": str(x)} for x in missing]


def observation_lineage(raw_e2: pd.DataFrame, raw_e1: pd.DataFrame,
                        proc: pd.DataFrame, sid: str) -> dict:
    """逐站 file lineage：原始行数/时间范围/处理长表缺失与插补。"""
    rec = dict(station_id=sid)
    for tag, raw, id_col in (("E2", raw_e2, "站码"), ("E1", raw_e1, "测站编码")):
        s = station_raw_rows(raw, sid, id_col)
        rec[tag] = dict(
            n_rows=int(len(s)),
            t_start=str(s["时间"].min()) if len(s) else None,
            t_end=str(s["时间"].max()) if len(s) else None,
            has_Z=bool(s["水位_m"].notna().any()) if tag == "E2" and len(s) else (
                bool(s["水位"].notna().any()) if len(s) else False),
        )
    p = proc[proc.station_id.astype(str) == str(sid)].sort_values("time")
    rec["processed"] = dict(
        n_rows=int(len(p)),
        t_start=str(p["time"].min()) if len(p) else None,
        t_end=str(p["time"].max()) if len(p) else None,
        n_interpolated=int(p["interpolated"].sum()) if len(p) else 0,
        n_qc_missing=int((p["qc_flag"].astype(str) == "missing").sum()) if len(p) else 0,
        n_qc_interpolated=int((p["qc_flag"].astype(str) == "interpolated").sum()) if len(p) else 0,
        n_qc_jump=int((p["qc_flag"].astype(str) == "jump").sum()) if len(p) else 0,
        n_qc_constant=int((p["qc_flag"].astype(str) == "constant").sum()) if len(p) else 0,
    )
    rec["processed"]["interpolated_times"] = (
        [str(x) for x in p.loc[p["interpolated"], "time"].tolist()] if len(p) else [])
    return rec


def station_metrics_decomposition(t_sim_h, h_sim, t_obs_h, z_obs,
                                  base_time_h: float = SPIN_H) -> dict:
    """P23-06 §10.5 诊断量分解（全部相对 base 的 anomaly）。"""
    ts = np.asarray(t_sim_h, float)
    hs = np.asarray(h_sim, float)
    to = np.asarray(t_obs_h, float)
    zo = np.asarray(z_obs, float)
    ok = np.isfinite(ts) & np.isfinite(hs)
    ts, hs = ts[ok], hs[ok]
    ok = np.isfinite(to) & np.isfinite(zo)
    to, zo = to[ok], zo[ok]
    # 匹配观测时刻（±6h 内插）
    keep = to[(to >= ts.min() - 6) & (to <= ts.max() + 6)]
    sim_m = np.interp(keep, ts, hs)
    obs_m = np.interp(keep, to, zo)
    s_base = float(np.interp(base_time_h, ts, hs))
    o_base = float(np.interp(base_time_h, to, zo))
    sa, oa = sim_m - s_base, obs_m - o_base
    out = dict(
        station_base_time_h=base_time_h,
        n_matched=int(keep.size),
        sim_base_m=s_base, obs_base_m=o_base,
        absolute_bias_m=float(np.mean(sim_m - obs_m)),
        absolute_bias_reportable=False,   # 垂向基准未闭合
        anomaly_bias_m=float(np.mean(sa - oa)),
        anomaly_rmse_m=float(np.sqrt(np.mean((sa - oa) ** 2))),
        anomaly_nse=float(1 - np.sum((sa - oa) ** 2) /
                          max(np.sum((oa - oa.mean()) ** 2), 1e-30)),
    )
    # 峰 (sim 相对 base + 观测绝对，但不作绝对比较)
    si = int(np.argmax(sa))
    oi = int(np.argmax(oa))
    out.update(
        sim_peak_anomaly_m=float(sa[si]), obs_peak_anomaly_m=float(oa[oi]),
        peak_timing_h=float(keep[si] - keep[oi]),
        peak_amplitude_error_m=float(sa[si] - oa[oi]),
        rise_error_m=float(sa[si] - oa[oi]),
        rise_slope_sim_m_per_h=float(sa[si] / max(keep[si] - base_time_h, 1e-9)),
        rise_duration_sim_h=float(keep[si] - base_time_h),
        rise_slope_obs_m_per_h=float(oa[oi] / max(keep[oi] - base_time_h, 1e-9)),
        rise_duration_obs_h=float(keep[oi] - base_time_h),
        fall_slope_sim_m_per_h=float((sa[-1] - sa[si]) /
                                     max(keep[-1] - keep[si], 1e-9)),
        fall_slope_obs_m_per_h=float((oa[-1] - oa[oi]) /
                                     max(keep[-1] - keep[oi], 1e-9)),
    )
    # KGE 三分量（仅诊断）
    r = float(np.corrcoef(sa, oa)[0, 1]) if sa.size > 1 else float("nan")
    alpha = float(sa.mean() / max(oa.mean(), 1e-30)) if oa.mean() != 0 else float("nan")
    beta = float(sa.std() / max(oa.std(), 1e-30))
    out.update(
        kge_r=r, kge_alpha=alpha, kge_beta=beta,
        kge=float(1 - np.sqrt((r - 1) ** 2 + (alpha - 1) ** 2 + (beta - 1) ** 2)),
        fall_duration_sim_h=float(keep[-1] - keep[si]),
        fall_duration_obs_h=float(keep[-1] - keep[oi]),
    )
    return out


def water_level_qc(raw: pd.DataFrame, proc: pd.DataFrame, sid: str,
                   id_col: str = "站码", z_col: str = "水位_m") -> dict:
    """水位序列 QC：缺测区间、峰顶完整性、原始 vs 处理一致性。"""
    s = station_raw_rows(raw, sid, id_col)
    p = proc[proc.station_id.astype(str) == str(sid)].sort_values("time")
    rec = dict(station_id=sid)
    if not len(s):
        return dict(station_id=sid, status="no_raw_rows")
    tz = pd.to_datetime(s["时间"])
    if tz.dt.tz is None:
        tz = tz.dt.tz_localize(TZ)
    tz = tz.dt.tz_convert(TZ)
    full = pd.date_range(tz.min().floor("h"), tz.max().floor("h"), freq="h", tz=TZ)
    have = set(tz.dt.floor("h"))
    gaps = [x for x in full if x not in have]
    # 相邻缺测合并为区间
    spans = []
    for x in gaps:
        if spans and (x - spans[-1]["end"]).total_seconds() <= 3600:
            spans[-1]["end"] = x
            spans[-1]["n_hours"] += 1
        else:
            spans.append(dict(start=x, end=x, n_hours=1))
    for sp in spans:
        sp["start"] = str(sp["start"]); sp["end"] = str(sp["end"])
    z = p["Z"].to_numpy(float)
    rec.update(
        raw_rows=int(len(s)),
        full_hours=int(len(full)),
        gap_spans=spans,
        gap_hours=int(sum(x["n_hours"] for x in spans)),
        peak_obs_m=float(np.nanmax(z)) if len(p) else None,
        peak_time=str(p.loc[p["Z"].idxmax(), "time"]) if len(p) else None,
    )
    # 缺测是否覆盖峰值 ±12h
    if len(p) and spans:
        tpk = pd.Timestamp(rec["peak_time"])
        rec["gap_within_12h_of_peak"] = any(
            abs((pd.Timestamp(sp["start"]) - tpk).total_seconds()) <= 12 * 3600 or
            (pd.Timestamp(sp["start"]) <= tpk <= pd.Timestamp(sp["end"]))
            for sp in spans)
    else:
        rec["gap_within_12h_of_peak"] = False
    pi = peak_info(np.arange(len(p), dtype=float), z)
    rec["peak_plateau_005"] = pi["plateau_tol_0.05"]
    rec["peak_plateau_005"]["peak"] = pi.get("peak")
    rec["peak_plateau_005"]["t_peak_idx"] = pi.get("t_peak_h")
    return rec


def rating_curve_status() -> dict:
    """评级曲线审计入口：仅登记可获得的证据，缺失即 blocked_data。"""
    return dict(
        status="blocked_data",
        qvar_type="unknown_not_rating_curve_confirmed",
        evidence=("原始工作簿仅含 时间/水位_m/流量_m3_s 等列；无评级曲线表、"
                  "无水位-流量测验点、无版本/适用区间记录；"
                  "测流方法列全为 '1'，未提供换算关系。"),
        available_columns_E2=["站码", "站名", "站型代码", "站型名称", "河流名称",
                              "时间", "水位_m", "流量_m3_s", "断面过水面积_m2",
                              "断面平均流速_m_s", "断面最大流速_m_s"],
        cannot_report=["rating curve version", "valid stage range",
                       "extrapolation at peak", "hysteresis branch",
                       "uncertainty band"],
        decision=("按 PLAN23 §10.3/§10.8：不编造评级曲线与误差范围；"
                  "QVAR 不确定性情景标记 blocked_data，不生成 ±10% 情景。"),
    )


def forcing_uncertainty_status() -> dict:
    return dict(
        status="blocked_data",
        qvar_uncertainty="blocked_no_rating_curve_or_measurement_error",
        rain_uncertainty=("仅有 IMERG V07C 单源完整序列；ERA5 为另一源但为不同"
                          "产品而非同一产品误差界；无独立雨量站资料对照。"),
        scenarios_generated=[],
        decision=("不得以 QVAR±10% 或雨量±x% 作为合理不确定带；仅登记来源与"
                  "缺口，等待主管部门资料。"),
    )
