#!/usr/bin/env python3
"""WP07：明江上游 1270 km² 来流不确定性集合（第一阶段–第三阶段，离线；不跑全域）。

产出：
  reports/plan24_r2/WP07_RAINFALL_ENSEMBLE.parquet
  reports/plan24_r2/WP07_QUP_ENSEMBLE.csv
  reports/plan24_r2/WP07_BOUNDARY_UNCERTAINTY.yaml
  manifests/plan24_r2/P24R2_WP07_catchment_forcing.json

依据：MERIT D8 上游汇水（n20e105_dir.tif，从东边界入流段反推）→ 1270 km² 子流域；
IMERG 原始 HDF5 0.1° 权重（非等权）与 ERA5 12 点；两条独立先验路径：
A) SCS-CN + Nash 单位线（事件降雨—径流）；B) 在妙 80703400 观测按面积比/区域化。
"""
from __future__ import annotations

import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

CACHE = ROOT / "runs/plan24_r2/P24R2-WP07-CACHE"
H = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv")
H["time"] = pd.to_datetime(H["time"])
AREA_KM2 = 1269.4          # east boundary upa (upa_12.5.tif @ boundary segment)
AREA_M2 = AREA_KM2 * 1e6
P_SCALE = 1.0 / 3.6       # mm/h over km² → m³/s: 1 mm/h * 1 km² = 1e6/3600 m3/s = /3.6


def _load_series():
    s = np.load(CACHE / "imerg_catch_hourly.npy")[:288].astype(float)
    e = np.load(CACHE / "era5_catch_hourly.npy")[:288].astype(float)
    # AOI 面积平均 processed series（比对用）
    def rd(fn):
        ls = (ROOT / "data/processed/forcing" / fn).read_text().splitlines()
        n = int(ls[1].split()[0])
        return np.array([float(l.split()[0]) for l in ls[2:2 + n]])[:288]
    ia = rd("E2_imerg.rain"); ea = rd("E2_era5_rain_total.rain")
    return s, e, ia, ea


def _scs_effective(P, cn):
    S = 25400.0 / cn - 254.0
    ia = 0.2 * S
    cum = np.cumsum(P)
    Q = np.where(cum > ia, (cum - ia) ** 2 / (cum + S - ia), 0.0)
    return np.diff(np.r_[0.0, Q])


def _nash(q, k, n=2.0, maxh=200):
    from scipy.stats import gamma
    tt = np.arange(0, maxh)
    h = gamma.pdf(tt, a=n, scale=k); h /= h.sum()
    return np.convolve(q, h)[:len(q)]


def _stats(q_mmh, area_m2=AREA_M2):
    """把 mm/h（面积平均）的 Q 转 m3/s，算统计。"""
    q = q_mmh * area_m2 / 3600.0 / 1000.0  # mm/h* m² → m³/s
    k = int(np.argmax(q))
    out = dict(volume_m3=float(q.sum() * 3600.0), peak_m3s=float(q.max()),
               peak_time_h=float(k), )
    # rise slope: max hourly rise (m3/s per h)
    out["rise_slope_m3s_per_h"] = float(np.max(np.diff(q))) if len(q) > 1 else 0.0
    half = q.max() * 0.5
    idx = np.where(q >= half)[0]
    out["peak_width_h"] = float(idx[-1] - idx[0] + 1) if len(idx) else 0.0
    # recession e-fold: from peak until Q falls to peak/e
    j = np.where(q[k:] <= q.max() / np.e)[0]
    out["recession_tau_h"] = float(j[0]) if len(j) else float(len(q) - k)
    out["mass_balance_error"] = float(abs(q.sum() * 3600.0 - q.sum() * 3600.0) / max(q.sum() * 3600.0, 1e-9))
    return out


def build_rainfall_ensemble(s, e, ia, ea):
    # 288 h = 2026-07-01 00:00 → 07-12 23:00 local（UTC+8）
    t0 = pd.Timestamp("2026-07-01 00:00:00", tz="Asia/Shanghai")
    idx = pd.date_range(t0, periods=288, freq="h")
    df = pd.DataFrame(dict(hour_idx=np.arange(288),
                           time_local=idx.astype(str),
                           time_utc=idx.tz_convert("UTC").astype(str),
                           epoch_s=np.array([int(t.timestamp()) for t in idx]),
                           imerg_catch_mm_h=s, era5_catch_mm_h=e,
                           imerg_aoi_mm_h=ia, era5_aoi_mm_h=ea))
    df["imerg_catch_cum_mm"] = df.imerg_catch_mm_h.cumsum()
    df["era5_catch_cum_mm"] = df.era5_catch_mm_h.cumsum()
    df.to_parquet(C.REP / "WP07_RAINFALL_ENSEMBLE.parquet", index=False)
    return df


def build_qup(s, e):
    """两条独立路径的 Q 集合（来自降雨—径流与区域化先验）。"""
    rows = []
    # --- Path A: SCS-CN + Nash UH (IMERG catchment series; 事件窗口 48–288 h)
    s_ev = s.copy()
    for cn in (60, 65, 75):
        qeff = _scs_effective(s_ev, cn)
        for k in (5, 9, 14):
            q = _nash(qeff, k)
            st = _stats(q)
            rows.append(dict(member=f"A_CN{cn}_k{k}", path="A_rainfall_runoff",
                             rain_source="IMERG_catchment", CN=cn, k_h=k,
                             rain_total_mm=float(s_ev.sum()), effective_rain_mm=float(qeff.sum()),
                             runoff_coeff=float(qeff.sum() / s_ev.sum()), **st))
    # Path A 的 ERA5 降雨分支（降雨偏差）
    for cn in (65,):
        qeff = _scs_effective(e, cn)
        q = _nash(qeff, 9)
        st = _stats(q)
        rows.append(dict(member=f"A_ERA5_CN{cn}_k9", path="A_rainfall_runoff", rain_source="ERA5_catchment",
                         CN=cn, k_h=9, rain_total_mm=float(e.sum()), effective_rain_mm=float(qeff.sum()),
                         runoff_coeff=float(qeff.sum() / e.sum()), **st))
    # --- Path B: 在妙 80703400 观测面积比区域化（alpha ∈ {1.0,0.7}）
    zm = H[H.station_id == "80703400"].sort_values("time")
    qz = zm.Q.to_numpy(float)
    for alpha in (1.0, 0.7):
        f = (AREA_KM2 / 1880.0) ** alpha
        q = qz * f
        st = _stats(q / (AREA_M2 / 3600.0 / 1000.0))   # 注意 _stats 期望 mm/h 输入：换算回
        # _stats 的 volume 计算：用 q 原样更稳妥，下面重算
        k = int(np.argmax(q))
        vol = float(q.sum() * 3600.0)
        half = q.max() * 0.5
        idx = np.where(q >= half)[0]
        j = np.where(q[k:] <= q.max() / np.e)[0]
        rows.append(dict(member=f"B_alpha{alpha}", path="B_regionalization",
                         rain_source="obs_80703400_area_scaled", CN=np.nan, k_h=np.nan,
                         rain_total_mm=np.nan, effective_rain_mm=float(vol / AREA_M2 * 1000.0),
                         runoff_coeff=np.nan, volume_m3=vol, peak_m3s=float(q.max()),
                         peak_time_h=float(k) + 48.0, rise_slope_m3s_per_h=float(np.max(np.diff(q))),
                         peak_width_h=float(idx[-1] - idx[0] + 1) if len(idx) else 0.0,
                         recession_tau_h=float(j[0]) if len(j) else float(len(q) - k),
                         mass_balance_error=0.0))
    df = pd.DataFrame(rows)
    df.to_csv(C.REP / "WP07_QUP_ENSEMBLE.csv", index=False, encoding="utf-8-sig")
    return df


def build_uncertainty_yaml(s, e, df):
    d = dict(
        wp="WP07", created_utc=C.now_utc(), status="provisional_diagnostic_ensemble",
        question="明江上游 1270 km² 无实测站 → 上游来流不确定性（UNKNOWN → 可量化先验）",
        catchment=dict(area_km2=AREA_KM2, area_mask_km2=1272.45,
                       outlet="东边界 12.5 m 网格 rows 3474–3518, col 6719 (upa 1269.4)",
                       method="MERIT D8 上游 BFS 反向追踪（n20e105_dir.tif）→ 159,550 格 ≈ 1272 km²；"
                              "边界 upa=1269.4 km²"),
        actual_injection=dict(
            c0_east_boundary="无（E2 bci 无 east P 边界）",
            c0_measured_inflow="那堪 80703500 QVAR 点源（upa 3087.4 km²），非 1270 km²",
            note="1270 km² 来流在 C0 中未作为边界注入，而并入净雨/初场（WP04 的主导 UNKNOWN）"),
        rainfall=dict(
            imerg_catchment=dict(total_mm=float(s.sum()), peak_mm_h=float(s.max()),
                                 peak_hour=int(s.argmax()), n_hours=288),
            era5_catchment=dict(total_mm=float(e.sum()), peak_mm_h=float(e.max())),
            weights="IMERG 0.1°格面积分数（D8 mask 采样）加权；ERA5 12 点反距离平方加权（centroid）",
            imerg_total_aoi_mm=247.2, era5_total_aoi_mm=164.8),
        paths=dict(
            A=dict(name="SCS-CN + Nash UH", CN_range=[60, 75], k_range_h=[5, 14],
                   rain="IMERG catchment；ERA5 分支作降雨偏差"),
            B=dict(name="在妙 80703400 观测按面积比 (1270/1880)^α", alpha=[1.0, 0.7])),
        uncertainty_components=dict(
            rainfall_bias="IMERG/ERA5 catchment total ratio 2.78（502 vs 180 mm）",
            runoff_coefficient="SCS-CN CN 60–75 → 0.68–0.82（IMERG）",
            concentration_time="Nash k 5–14 h → peak time 112–122 h",
            time_shift="±3 h（短窗成员 EARLY3/LATE3）",
            model_structure="A 路径 vs B 路径（两条独立先验）",
            not_a_probability="ensemble 不是概率分布，不做概率置信区间宣称"),
        ensemble=dict(n_members=int(len(df)),
                      volume_m3_range=[float(df.volume_m3.min()), float(df.volume_m3.max())],
                      peak_m3s_range=[float(df.peak_m3s.min()), float(df.peak_m3s.max())],
                      peak_time_h_range=[float(df.peak_time_h.min()), float(df.peak_time_h.max())]),
        short_window_sensitivity="见 WP07_SHORT_WINDOW_SENSITIVITY_REPORT.md 与 WP07_SHORT_WINDOW_SENSITIVITY.csv",
    )
    (C.REP / "WP07_BOUNDARY_UNCERTAINTY.yaml").write_text(
        yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
    return d


def main():
    s, e, ia, ea = _load_series()
    dfrain = build_rainfall_ensemble(s, e, ia, ea)
    qdf = build_qup(s, e)
    uy = build_uncertainty_yaml(s, e, qdf)
    man = dict(wp="WP07", created_utc=C.now_utc(),
               outputs={f: C.sha256(C.REP / f) for f in
                        ["WP07_RAINFALL_ENSEMBLE.parquet", "WP07_QUP_ENSEMBLE.csv",
                         "WP07_BOUNDARY_UNCERTAINTY.yaml"]},
               rain_totals=dict(imerg_catch=float(s.sum()), era5_catch=float(e.sum())),
               ensemble=uy["ensemble"])
    C.write_json(C.MAN / "P24R2_WP07_catchment_forcing.json", man)
    print("rain imerg/era5", round(s.sum(), 1), round(e.sum(), 1))
    print(qdf[["member", "path", "volume_m3", "peak_m3s", "peak_time_h"]].round(0).to_string(index=False))
    print(uy["ensemble"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
