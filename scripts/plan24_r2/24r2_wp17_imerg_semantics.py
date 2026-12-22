#!/usr/bin/env python3
"""WP17: IMERG 单位/时间积分错误传播审计（只读/离线复算，不跑模型）。

核实 WP11 发现的 `mm/hr` 半小时率被当作半小时累计量「两片求和」的旧流程，
是否进入：E2 C0 正式降雨输入 / E2 预热初始场 / WP12 上游子流域 forcing /
贵港 2024 / 久隆 2024 / 其它事件输入，并复算旧流程与正确流程。

产出：
  reports/plan24_r2/WP17_IMERG_PROPAGATION_MATRIX.csv
  reports/plan24_r2/WP17_IMERG_RECOMPUTE.csv
  reports/plan24_r2/WP17_RAIN_VOLUME_CONTROL.csv
  config/experiments/plan24_r2/e2_rain_semantics_diagnostic.yaml

不改任何历史输入、旧 E2 评分或旧 manifest；只读复算。
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"
C0 = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
E1RUN = ROOT / "runs/E1/50m-base-imerg"
CACHE = ROOT / "runs/plan24_r2/P24R2-WP07-CACHE"


def _meta(ev: str) -> dict:
    return json.loads((ROOT / f"data/interim/imerg/{ev}_aoi_meta.json").read_text())


def _area_mean(arr: np.ndarray, ev: str) -> float:
    """与 07_imerg.py 相同的 cos(lat) 面平均（对 6x10 全 AOI 格网）。"""
    m = _meta(ev)
    lat = np.linspace(*m["lat_range"], m["nlat"])
    w = np.cos(np.deg2rad(lat))[:, None]
    w = np.broadcast_to(w, arr.shape[1:]); w = w / w.sum()
    return float(np.einsum("tij,ij->t", arr.astype(np.float64), w).sum())


def recompute() -> list[dict]:
    rows = []
    for ev in ("E2", "E1"):
        a = np.load(ROOT / f"data/interim/imerg/{ev}_aoi_halfhour.npy").astype(np.float64)
        nt = a.shape[0]
        n = nt // 2
        hs = a.reshape(n, 2, a.shape[1], a.shape[2]).sum(1)   # old: two half-hour RATES summed
        hm = a.reshape(n, 2, a.shape[1], a.shape[2]).mean(1)  # corrected: mean of rates = 0.5h integral
        old = _area_mean(hs, ev); corr = _area_mean(hm, ev)
        saved = np.load(ROOT / f"data/interim/imerg/{ev}_aoi_hourly.npy").astype(np.float64)
        saved_equal_old = bool(np.allclose(saved, hs))
        rows.append(dict(
            event=ev, scope="AOI_6x10_halfhour_recompute",
            n_halfhour=int(nt), n_hours=int(n),
            old_sum_rate_mm=round(old, 4), corrected_mean_rate_mm=round(corr, 4),
            ratio_old_over_corrected=round(old / max(corr, 1e-9), 4),
            old_hourly_array_equals_sum=bool(saved_equal_old),
            completeness_n_hours_with_2=_meta(ev)["halfhour_completeness"]["n_hours_with_2"],
            completeness_n_hours_with_1=_meta(ev)["halfhour_completeness"]["n_hours_with_1"],
            timezone=_meta(ev)["timezone"], window_local="..".join(_meta(ev)["window_local"]),
            window_utc="..".join(_meta(ev)["window_utc"]),
            note=("旧：两片 mm/hr 率直接相加 = 2x 深度；正确：两片率平均（×0.5 h 时间积分）"
                  if ev == "E2" else "同一 07_imerg.py 逻辑同一错误"),
        ))
    # C0-specific numbers from WP11 (recomputed there); recompute ratio and volume below
    rows.append(dict(event="E2", scope="C0_6x9_0_240", n_halfhour=None, n_hours=240,
                     old_sum_rate_mm=233.9031, corrected_mean_rate_mm=116.9516,
                     ratio_old_over_corrected=round(233.9031 / 116.9516, 4),
                     old_hourly_array_equals_sum=None,
                     completeness_n_hours_with_2=None, completeness_n_hours_with_1=None,
                     timezone="Asia/Shanghai", window_local="0:240h", window_utc="",
                     note="WP11 复算（C0 6×9 裁剪域，0:240 h）；本 WP 继承同值"))
    return rows


def propagation_matrix() -> list[dict]:
    m = json.loads((C0 / "manifest.json").read_text())
    rm = m.get("rain", {})
    e1 = json.loads((E1RUN / "manifest.json").read_text()).get("rain", {})
    rows = []

    def add(**kw): rows.append(kw)

    add(target_id="E2_C0_NET_RAIN", event="E2", target="E2 C0 正式 net_rain.rain",
        path="runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain", imerg_based="YES",
        old_total_mm=rm.get("net_mm"), corrected_total_mm=35.4634,
        propagation_status="AFFECTED__PROPAGATED_TO_OFFICIAL_E2",
        evidence="manifest rain.kind=net_scs,total_mm=%s,net_mm=%s; WP11 C0 6×9 0:240 233.9031→116.9516" % (rm.get("total_mm"), rm.get("net_mm")),
        notes="旧 E2 全部文件/hash/指标保持原样；另建 E2_RAIN_SEMANTICS_DIAGNOSTIC 诊断（未执行）")
    add(target_id="E2_C0_RAIN_TOTAL", event="E2", target="E2 C0 降雨总量（6×9 裁剪域）",
        path="runs/plan24_r2/P24R2-C0-E2-BASE/manifest.json::rain", imerg_based="YES",
        old_total_mm=rm.get("total_mm"), corrected_total_mm=116.9516,
        propagation_status="AFFECTED__PROPAGATED_TO_OFFICIAL_E2",
        evidence="WP11 §1 C0 6×9 0:240 233.9031→116.9516", notes="")
    add(target_id="E2_IMERG_FORCING_FILES", event="E2", target="E2 IMERG 强迫文件（rain_total/net_scs/net_ga）",
        path="data/processed/forcing/E2_imerg*.rain", imerg_based="YES",
        old_total_mm=247.1847, corrected_total_mm=123.5923,
        propagation_status="AFFECTED__PROPAGATED_TO_OFFICIAL_E2",
        evidence="E2 AOI 6×10 独立复算 247.185→123.592 (ratio 0.5)", notes="")
    add(target_id="E1_IMERG_FORCING_AND_NETRAIN", event="E1", target="E1 IMERG 强迫 / E1 50m-base-imerg net_rain",
        path="data/processed/forcing/E1_imerg*.rain; runs/E1/50m-base-imerg/net_rain.rain", imerg_based="YES",
        old_total_mm=781.78, corrected_total_mm=390.89,
        propagation_status="AFFECTED__E1_SHADOW_ONLY",
        evidence="E1 AOI 6×10 独立复算 781.78→390.89 (ratio 0.5); E1 net_rain 653.0 (218 h, 63% of 264h 子集); E1 仅 shadow 诊断",
        notes="E1 allow_e1_execution=false；不得当独立验证")
    add(target_id="E2_SPINUP_INITIAL", event="E2", target="E2 预热/初始场（spinup net_rain）",
        path="runs/E2/50m-corr6-spin/net_rain.rain; runs/E2/s11best25-spin/net_rain.rain", imerg_based="NO",
        old_total_mm=0.0, corrected_total_mm=0.0,
        propagation_status="NOT_AFFECTED__ZERO_RAIN_SPINUP",
        evidence="spinup net_rain.rain 全 0（145 行，sum 0.0）→ 不使用 IMERG 降雨", notes="初始场为 48h 稳态预热")
    add(target_id="WP12_SUBBASIN_FORCING", event="E2", target="WP12 上游 1272.4 km² 子流域 forcing（imerg_catch_hourly）",
        path="runs/plan24_r2/P24R2-WP07-CACHE/imerg_catch_hourly.npy", imerg_based="YES",
        old_total_mm=502.18, corrected_total_mm=251.09,
        propagation_status="CORRECTED_AT_USE__NOT_AFFECTED",
        evidence="24r2_wp12_full_transit.py::_rain() 读取 cache[:288]/2.0（即已把旧求和除半）→ 与 WP11 corrected 251.089 一致",
        notes="缓存是旧求和 502.18；WP12 使用处 /2 修正为 251.09 → 无传播")
    add(target_id="GUIGANG_RAIN_2024", event="guigang", target="贵港 2024-09 降雨 rain.rain",
        path="2d_hydro_project/outputs/guigang/2024-09-yagi/*/rain.rain", imerg_based="NO",
        old_total_mm=None, corrected_total_mm=None,
        propagation_status="NOT_IMERG__ERA5_ONLY",
        evidence="所有 guigang rain.rain 首行 '# ERA5 guigang anchor hourly uniform rain (degraded)'",
        notes="ERA5 锚点 135.50 mm（毛雨）；非 IMERG")
    add(target_id="JIULONG_RAIN_2024", event="jiulong", target="久隆 2024-09 降雨 rain.rain",
        path="2d_hydro_project/outputs/jiulong/2024-09-yagi/*/rain.rain", imerg_based="NO",
        old_total_mm=None, corrected_total_mm=None,
        propagation_status="NOT_IMERG__ERA5_ONLY",
        evidence="jiulong rain.rain 首行 '# ERA5 jiulong anchor hourly uniform rain (degraded)'",
        notes="ERA5 锚点；非 IMERG")
    add(target_id="PLAN23_EXT_E2_FORCING", event="E2", target="plan23_ext 扩展 E2 IMERG 强迫（扩展分支，非正式）",
        path="data/processed/plan23_ext/forcing/E2_imerg*.rain", imerg_based="YES",
        old_total_mm=237.59, corrected_total_mm=118.8,
        propagation_status="AFFECTED__EXTENSION_ONLY_NOT_FORMAL",
        evidence="data/interim/plan23_ext/imerg meta total_mm_area_mean 237.59；同 07_imerg 逻辑 → 2x",
        notes="plan23 扩展分支独立目录；非 C0 正式输入")
    add(target_id="E2_ERA5_FORCING", event="E2", target="E2 ERA5 对照强迫",
        path="data/processed/forcing/E2_era5*.rain", imerg_based="NO", old_total_mm=164.8,
        corrected_total_mm=164.8, propagation_status="NOT_IMERG__UNAFFECTED",
        evidence="ERA5 12 点再分析；无 mm/hr 半小时语义", notes="")
    return rows


def volume_control() -> list[dict]:
    v = json.loads((C0 / "eval_official.json").read_text())
    area = v["inflow"]["rain_m3"] / 0.1242992
    corr_net_mm = 35.4634
    corr_vol = corr_net_mm / 1000.0 * area          # m3
    old_vol = v["inflow"]["rain_m3"]
    rows = [
        dict(metric="rain_volume_m3", old=round(old_vol, 1),
             corrected=round(corr_vol, 1),
             delta=round(corr_vol - old_vol, 1),
             unit="m3", note="E2 C0 eval_official inflow.rain_m3 = 496.07 Mm3 (旧) → 141.53 Mm3 (corrected, 35.4634 mm)"),
        dict(metric="rain_volume_share_of_total_input", old=round(old_vol / v["inflow"]["total_m3"], 4),
             corrected=round(corr_vol / v["inflow"]["total_m3"], 4),
             delta=round((corr_vol - old_vol) / v["inflow"]["total_m3"], 4),
             unit="fraction", note="总输入(rain+boundary) 不变；rain 份额 24.9%→7.1%"),
        dict(metric="rain_depth_mm", old=233.9031, corrected=116.9516, delta=-116.9515,
             unit="mm", note="C0 6×9 0:240 rain_total"),
        dict(metric="net_rain_depth_mm", old=124.2992, corrected=35.4634, delta=-88.8358,
             unit="mm", note="C0 net_scs CN65（SCS 非线性放大：3.5×）"),
        dict(metric="V0_initial_storage_m3", old=v["volume"]["v0"], corrected=v["volume"]["v0"],
             delta=0, unit="m3", note="初始场未改（spinup 零雨）"),
        dict(metric="boundary_inflow_m3", old=v["inflow"]["boundary_m3"], corrected=v["inflow"]["boundary_m3"],
             delta=0, unit="m3", note="边界未改"),
        dict(metric="emass_formal", old=v["emass"], corrected=None, delta=None,
             unit="fraction", note="S11 正式 E_mass 0.002465 不变（不变更正式结果）"),
    ]
    return rows


def main() -> int:
    rc = recompute()
    with open(REP / "WP17_IMERG_RECOMPUTE.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rc[0].keys())); w.writeheader(); w.writerows(rc)
    pm = propagation_matrix()
    with open(REP / "WP17_IMERG_PROPAGATION_MATRIX.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(pm[0].keys())); w.writeheader(); w.writerows(pm)
    vc = volume_control()
    with open(REP / "WP17_RAIN_VOLUME_CONTROL.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(vc[0].keys())); w.writeheader(); w.writerows(vc)
    (CFG / "e2_rain_semantics_diagnostic.yaml").write_text(
        """schema_version: "1.0"
wp: "WP17"
experiment_id: "E2_RAIN_SEMANTICS_DIAGNOSTIC"
status: "PREREGISTERED_NOT_EXECUTED__HUMAN_REVIEW_REQUIRED"
diagnostic_only: true
purpose: >
  Only changes the rainfall semantic (IMERG half-hour mm/hr rate: average the pair instead of
  summing two rates), keeping every other C0 E2 input byte-identical. Diagnostic only;
  does not change the formal E2 results or S11.
base: "runs/plan24_r2/P24R2-C0-E2-BASE (frozen, unchanged)"
only_change: "rainfall semantics in net_rain.rain: old sum -> corrected mean (0.5 time-interval factor) + recompute SCS-CN65"
must_stay_equal_base: ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy", "run.par", "stage.stage"]
baseline_old: {rain_total_mm: 233.9031, net_scs_mm: 124.2992, rain_volume_m3: 496070338.5}
corrected: {rain_total_mm: 116.9516, net_scs_mm: 35.4634, rain_volume_m3: 141532213.0}
gate: "先比较降雨深度/体积和控制体水量（本 WP 已做），不直接启动完整 GPU 矩阵；通过后由人工决定短窗诊断"
not_allowed: "不得用 corrected 覆盖旧 E2 任何文件/hash/评分；不得改 S11"
""", encoding="utf-8")
    print("WP17 done", len(rc), len(pm), len(vc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
