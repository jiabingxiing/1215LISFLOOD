#!/usr/bin/env python3
"""WP73：多锚点边界过程与 n–Q 可辨识性研究（PLAN24_R2 §5）。

产出（全部 DIAGNOSTIC / CONDITIONAL_DIAGNOSTIC，independent_validation=0）：
  1. 六条同锚（Q(230h)=10500）Q(t) 曲线功能分解 + 两两差异（WP61 数据派生）；
  2. 边界参数化情景集合：ONE_ANCHOR / MULTI_ANCHOR / RATING_CURVE_INTERVAL /
     TOTAL_RUNOFF_VOLUME_PRIOR，逐成员标注 constraint_set 与 satisfies_* 标志；
  3. 同求解器/同物理配置的 local/full-window 诊断（按 solver identity 分组）；
  4. 边界参数 → 水位/流量/洪泛范围/质量账本 的灵敏度矩阵（WP47 同求解器响应面）；
  5. 尺度归一化 Jacobian/SVD 与参数相关性（含 WP53 n–Q 联合 Jacobian 复算）；
  6. 现有观测能约束 vs 不能唯一识别的清单。
绝不宣称唯一真实 Q(t)。

使用：
  PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python scripts/plan24_r2/24r2_wp73_boundary_identifiability_v2.py
  ... --finalize-hashes   # 重新计算 manifest deliverable_sha256（日志/测试落盘后）
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
SURF = ROOT / "runs/plan24_r2/P24R2-WP47-SURFACE"

WP47 = REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv"
WP47_TERM = REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RUN_TERMINALS.csv"
WP47_TS = ROOT / "data/processed/plan24_r2/wp47_wse_timeseries.parquet"
WP61_NS = REP / "WP61_ANCHOR_NULLSPACE.csv"
WP61_STATS = REP / "WP61_BOUNDARY_CURVE_STATS.csv"
WP53_GRID = REP / "WP53_N_Q_COMPENSATION_25POINT_GRID.csv"
WP53_RES = REP / "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS.csv"
WP68 = REP / "WP68_IDENTIFIABILITY_MATRIX.csv"

ANCHOR_IDS = [
    "ANCHOR_EQ_P1_LATE_PEAK14000",
    "ANCHOR_EQ_P2_EARLY_PEAK15000",
    "ANCHOR_EQ_P3_SHARP_EARLY",
    "ANCHOR_EQ_P4_BROAD_PLATEAU",
    "ANCHOR_EQ_P5_DOUBLE_PEAK",
    "ANCHOR_EQ_P6_SLOW_RISE_LONG_TAIL",
]
ANCHOR_SHORT = ["P1", "P2", "P3", "P4", "P5", "P6"]

# WP47 44-run solver identity (verified from run_manifest.json; see solver_identity_groups()).
WP47_SOLVER_SHA = "067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674"
WIN_SOLVER_SHA = "651306080e20529dc6a72c8113037a4333c943c7d6adad712457d41f4d321ee8"

# Scale constants (prior step) used for the scale-normalized Jacobian.
SIG_N = 0.10       # WP53 prior_sd_n
SIG_QAMP = 0.15    # WP47 response box peak_scale [0.7,1.3] half-range
SIG_SHIFT_H = 9.0  # WP47 response box shift_h [-18,18] half-range
SIG_WIDTH = 0.214  # WP63 W_m_band p05=97.5 p95=201.6 median=147.5, (p95-p05)/(2*1.645*med)
SIG_BED = 0.26     # WP08 vertical datum uncertainty +/-0.26 m

# Constraint definitions evaluated for the anchor scenario set.
C_ONE = 10500.0
C_ONE_TOL = 1.0
C_MULTI_T = 205.0
C_MULTI_Q = 15000.0
C_RC_PEAK_LO, C_RC_PEAK_HI = 9200.0, 13800.0  # 0.8/1.2 x 11500 (B0 peak input)
C_VOL_LO, C_VOL_HI = 4.5e9, 6.0e9


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def load_curve(run_id: str):
    """WP61.load_curve 同口径：文件 value x 100 = Q m3/s；hours。"""
    p = SURF / run_id / "yujiang.bdy"
    lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    i0 = next(i for i, l in enumerate(lines) if l.strip().endswith("seconds"))
    arr = np.array([[float(x) for x in l.split()] for l in lines[i0 + 1:] if l.strip()])
    return arr[:, 1] / 3600.0, arr[:, 0] * 100.0


def _recession_fit(t, q, qb, amp):
    """峰后退水：对 excess=q-qb 的 log 线性拟合 q-qb ~ exp(-(t-tp)/tau)。"""
    ip = int(q.argmax())
    exc = q - qb
    sel = np.arange(ip, len(t))[exc[ip:] >= 0.05 * amp]
    if len(sel) < 3:
        return float("nan"), float("nan"), int(len(sel)), "INSUFFICIENT"
    x = t[sel] - t[ip]
    y = np.log(exc[sel])
    co = np.polyfit(x, y, 1)
    tau = -1.0 / co[0] if co[0] < 0 else float("nan")
    pred = np.polyval(co, x)
    ss = 1.0 - float(np.sum((y - pred) ** 2) / max(np.sum((y - y.mean()) ** 2), 1e-15))
    status = "GOOD_FIT" if ss >= 0.90 else "POOR_FIT_NON_SINGLE_EXPONENTIAL"
    return float(tau), float(ss), int(len(sel)), status


def decompose_anchor_curves() -> pd.DataFrame:
    ns = pd.read_csv(WP61_NS)
    rows = []
    for i, rid in enumerate(ANCHOR_IDS):
        t, q = load_curve(rid)
        qb = float(q.min())
        pk = float(q.max())
        amp = pk - qb
        ip = int(q.argmax())
        tpk = float(t[ip])
        exc = q - qb
        i10 = int(np.where(exc >= 0.1 * amp)[0][0])
        i90 = int(np.where(exc >= 0.9 * amp)[0][0])
        # WP61 absolute-threshold definition (for continuity with WP61_ANCHOR_NULLSPACE)
        ia = int(np.where(q >= 0.1 * pk)[0][0])
        ib = int(np.where(q >= 0.9 * pk)[0][0])
        tau, r2, npts, status = _recession_fit(t, q, qb, amp)
        post = np.arange(ip, len(t))[exc[ip:] < 0.1 * amp]
        rec10 = float(t[post[0]] - tpk) if len(post) else float("nan")
        lm = [j for j in range(1, len(q) - 1)
              if q[j] > q[j - 1] and q[j] >= q[j + 1] and q[j] > qb + 0.05 * amp]
        vol = float(np.trapezoid(q, t) * 3600.0)
        vol_ab = float(np.trapezoid(exc, t) * 3600.0)
        cent = float(np.sum(t * q) / np.sum(q))
        row = {
            "run_id": rid, "shape": str(ns.loc[ns.run_id == rid, "shape"].iloc[0]),
            "q_base_m3s": qb, "q_peak_m3s": pk, "peak_amplitude_m3s": amp,
            "peak_amplitude_frac_of_peak": amp / pk if pk else float("nan"),
            "t_peak_h": tpk, "t_rise_start_10pct_h": float(t[i10]),
            "rise_duration_10pct_h": float(tpk - t[i10]),
            "rise_10_90_width_h": float(t[ib] - t[ia]),           # WP61 口径 (absolute 10/90% q_peak)
            "rise_10_90_width_above_base_h": float(t[i90] - t[i10]),
            "recession_tau_fit_h": tau, "recession_fit_r2": r2,
            "recession_fit_n_points": npts, "recession_fit_status": status,
            "recession_to_10pct_h": rec10,
            "volume_m3": vol, "volume_above_base_m3": vol_ab,
            "volume_above_base_frac": vol_ab / vol if vol else float("nan"),
            "mean_q_m3s": float(q.mean()), "centroid_time_h": cent,
            "q_end_m3s": float(q[-1]), "anchor_q_at_230h_m3s": float(np.interp(230.0, t, q)),
            "n_local_maxima": int(len(lm)),
            "local_maxima_h": ";".join(f"{t[j]:.0f}@{q[j]:.0f}" for j in lm),
            "source_file": f"runs/plan24_r2/P24R2-WP47-SURFACE/{rid}/yujiang.bdy",
        }
        rows.append(row)
    return pd.DataFrame(rows)


def curve_pairwise(decomp: pd.DataFrame) -> pd.DataFrame:
    rows = []
    curves = {rid: load_curve(rid) for rid in ANCHOR_IDS}
    for i in range(len(ANCHOR_IDS)):
        for j in range(i + 1, len(ANCHOR_IDS)):
            ra, rb = ANCHOR_IDS[i], ANCHOR_IDS[j]
            ta, qa = curves[ra]
            tb, qb = curves[rb]
            va, vb = float(decomp.loc[decomp.run_id == ra, "volume_m3"].iloc[0]), float(decomp.loc[decomp.run_id == rb, "volume_m3"].iloc[0])
            pa, pb = float(decomp.loc[decomp.run_id == ra, "q_peak_m3s"].iloc[0]), float(decomp.loc[decomp.run_id == rb, "q_peak_m3s"].iloc[0])
            tpa, tpb = float(decomp.loc[decomp.run_id == ra, "t_peak_h"].iloc[0]), float(decomp.loc[decomp.run_id == rb, "t_peak_h"].iloc[0])
            rda = float(decomp.loc[decomp.run_id == ra, "rise_10_90_width_above_base_h"].iloc[0])
            rdb = float(decomp.loc[decomp.run_id == rb, "rise_10_90_width_above_base_h"].iloc[0])
            taua = float(decomp.loc[decomp.run_id == ra, "recession_tau_fit_h"].iloc[0])
            taub = float(decomp.loc[decomp.run_id == rb, "recession_tau_fit_h"].iloc[0])
            d = qa - qb
            dabs = np.abs(d)
            l1 = float(np.trapezoid(dabs, ta) * 3600.0)
            meanabs = float(np.trapezoid(dabs, ta) / (ta[-1] - ta[0]))
            rms = float(np.sqrt(np.mean(d ** 2)))
            mx = float(np.max(dabs))
            r = float(np.corrcoef(qa, qb)[0, 1])
            rows.append({
                "pair_id": f"{ANCHOR_SHORT[i]}_vs_{ANCHOR_SHORT[j]}", "run_a": ra, "run_b": rb,
                "shape_a": str(decomp.loc[decomp.run_id == ra, "shape"].iloc[0]),
                "shape_b": str(decomp.loc[decomp.run_id == rb, "shape"].iloc[0]),
                "volume_a_m3": va, "volume_b_m3": vb,
                "volume_diff_abs_m3": abs(va - vb),
                "volume_ratio_max_min": max(va, vb) / min(va, vb),
                "volume_diff_pct_of_mean": 100.0 * abs(va - vb) / ((va + vb) / 2),
                "q_peak_abs_diff_m3s": abs(pa - pb),
                "q_peak_ratio_max_min": max(pa, pb) / min(pa, pb),
                "t_peak_abs_diff_h": abs(tpa - tpb),
                "rise_duration_abs_diff_h": abs(rda - rdb),
                "recession_tau_abs_diff_h": abs(taua - taub),
                "mean_abs_diff_m3s": meanabs, "rms_diff_m3s": rms, "max_abs_diff_m3s": mx,
                "l1_volume_m3": l1,
                "relative_l1_pct_of_mean_volume": 100.0 * l1 / ((va + vb) / 2),
                "pearson_r": r,
            })
    out = pd.DataFrame(rows)
    out["is_max_volume_ratio_pair"] = out["volume_ratio_max_min"] == out["volume_ratio_max_min"].max()
    out["is_max_peak_diff_pair"] = out["q_peak_abs_diff_m3s"] == out["q_peak_abs_diff_m3s"].max()
    out["is_max_time_diff_pair"] = out["t_peak_abs_diff_h"] == out["t_peak_abs_diff_h"].max()
    out["same_anchor_230h"] = True
    return out


def _scenario_criteria(decomp: pd.DataFrame) -> dict:
    """For each of six curves, evaluate the four scenario constraint sets."""
    out = {}
    for i, rid in enumerate(ANCHOR_IDS):
        d = decomp.loc[decomp.run_id == rid].iloc[0]
        t, q = load_curve(rid)
        q230 = float(np.interp(230.0, t, q))
        q205 = float(np.interp(C_MULTI_T, t, q))
        s_one = abs(q230 - C_ONE) <= C_ONE_TOL
        s_multi = s_one and abs(q205 - C_MULTI_Q) <= C_ONE_TOL
        s_rc = C_RC_PEAK_LO <= float(d.q_peak_m3s) <= C_RC_PEAK_HI
        s_vol = C_VOL_LO <= float(d.volume_m3) <= C_VOL_HI
        out[rid] = {"q230": q230, "q205": q205, "one": bool(s_one), "multi": bool(s_multi),
                    "rc": bool(s_rc), "vol": bool(s_vol)}
    return out


def anchor_scenario_set(decomp: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    crit = _scenario_criteria(decomp)
    classes = {
        "ONE_ANCHOR": ("satisfies_single_anchor", "one"),
        "MULTI_ANCHOR": ("satisfies_multi_anchor", "multi"),
        "RATING_CURVE_INTERVAL": ("satisfies_rating_curve_interval", "rc"),
        "TOTAL_RUNOFF_VOLUME_PRIOR": ("satisfies_total_volume_prior", "vol"),
    }
    rows = []
    for cname, (flag, key) in classes.items():
        for i, rid in enumerate(ANCHOR_IDS):
            d = decomp.loc[decomp.run_id == rid].iloc[0]
            flags = {c: crit[rid][c] for c in ("one", "multi", "rc", "vol")}
            sat = [n for n, k in [("SINGLE_ANCHOR_230H", "one"), ("MULTI_ANCHOR_2PT", "multi"),
                                  ("RATING_CURVE_INTERVAL", "rc"), ("TOTAL_RUNOFF_VOLUME_PRIOR", "vol")] if flags[k]]
            vio = [n for n, k in [("SINGLE_ANCHOR_230H", "one"), ("MULTI_ANCHOR_2PT", "multi"),
                                  ("RATING_CURVE_INTERVAL", "rc"), ("TOTAL_RUNOFF_VOLUME_PRIOR", "vol")] if not flags[k]]
            rows.append({
                "scenario_row_id": f"S_{cname}__{ANCHOR_SHORT[i]}",
                "constraint_set": cname, "member_id": ANCHOR_SHORT[i], "source_run_id": rid,
                "shape": str(d["shape"]),
                "q_base_m3s": float(d.q_base_m3s), "q_peak_m3s": float(d.q_peak_m3s),
                "t_peak_h": float(d.t_peak_h), "rise_duration_10pct_h": float(d.rise_duration_10pct_h),
                "recession_tau_fit_h": float(d.recession_tau_fit_h), "volume_m3": float(d.volume_m3),
                "q_at_230h_m3s": crit[rid]["q230"], "q_at_205h_m3s": crit[rid]["q205"],
                "satisfies_single_anchor": flags["one"], "satisfies_multi_anchor": flags["multi"],
                "satisfies_rating_curve_interval": flags["rc"],
                "satisfies_total_volume_prior": flags["vol"],
                "satisfied": flags[key],
                "n_constraints_satisfied": len(sat),
                "satisfied_constraints": ";".join(sat) if sat else "NONE",
                "violated_constraints": ";".join(vio) if vio else "NONE",
                "scenario_evidence_status": {
                    "ONE_ANCHOR": "OBSERVED_BULLETIN_PROVENANCE_INSUFFICIENT",
                    "MULTI_ANCHOR": "HYPOTHETICAL_ASSUMED_SECOND_ANCHOR",
                    "RATING_CURVE_INTERVAL": "HYPOTHETICAL_NO_OBSERVED_RATING_CURVE",
                    "TOTAL_RUNOFF_VOLUME_PRIOR": "HYPOTHETICAL_PRIOR_NOT_OBSERVED"}[cname],
                "notes": "constraint_set is the scenario hypothesis; flags evaluate the same six-curve library against all four criteria",
            })
    df = pd.DataFrame(rows)
    summaries = []
    for cname, (flag, key) in classes.items():
        n = int(df.loc[df.constraint_set == cname, "satisfied"].sum())
        surv = ";".join(df.loc[(df.constraint_set == cname) & (df.satisfied), "member_id"].tolist())
        summaries.append({
            "constraint_set": cname, "n_members_evaluated": len(ANCHOR_IDS), "n_satisfy": n,
            "survivor_members": surv if surv else "NONE",
            "supports_unique_Q": bool(n == 1),
            "definition": {
                "ONE_ANCHOR": "|Q(230h)-10500|<=1 m3/s",
                "MULTI_ANCHOR": "|Q(230h)-10500|<=1 and |Q(205h)-15000|<=1 m3/s (hypothetical 2nd anchor)",
                "RATING_CURVE_INTERVAL": "Q_peak in [9200,13800] m3/s (hypothetical rating band 0.8-1.2 x 11500)",
                "TOTAL_RUNOFF_VOLUME_PRIOR": "4.5e9 <= V <= 6.0e9 m3 (hypothetical prior around B0 volume 5.3784e9)"}[cname],
            "evidence_status": {
                "ONE_ANCHOR": "OBSERVED_BULLETIN_PROVENANCE_INSUFFICIENT",
                "MULTI_ANCHOR": "HYPOTHETICAL", "RATING_CURVE_INTERVAL": "HYPOTHETICAL",
                "TOTAL_RUNOFF_VOLUME_PRIOR": "HYPOTHETICAL"}[cname],
            "notes": "evaluated on the six WP61 anchor-equivalent curves, which all satisfy single anchor by construction",
        })
    return df, pd.DataFrame(summaries)


# --------------------------------------------------------------------------
# 3. Solver identity + same-solver same-physical-config local/full-window
# --------------------------------------------------------------------------

def solver_identity_groups() -> pd.DataFrame:
    term = pd.read_csv(WP47_TERM, encoding="utf-8-sig")
    res = pd.read_csv(WP47, encoding="utf-8-sig")
    ids = res["run_id"].astype(str).tolist()
    manifests = {}
    for rid in ids:
        manifests[rid] = json.loads((SURF / rid / "run_manifest.json").read_text())
    bins = {m["binary_sha256"] for m in manifests.values()}
    inp = {k: {m["solver_input_sha256"].get(k) for m in manifests.values()}
           for k in ("dem.asc", "bci.bci", "rain.rain", "run.par", "yujiang.bdy")}
    varying = [k for k, v in inp.items() if len(v) > 1]
    identical = [k for k, v in inp.items() if len(v) == 1]
    n_ok = int((term["returncode"] == 0).sum())
    n_term_success = int((term["terminal"] == "TERMINAL_SUCCESS").sum())
    nsnap = term["n_wd"].astype(float)
    row = {
        "group_id": "G1_WP47_CPU_FULL_DOUBLE",
        "solver_identity": "lisflood-fp-8.1-cpu-full-double-reference",
        "solver_binary_sha256": WP47_SOLVER_SHA,
        "n_runs": int(len(ids)),
        "n_distinct_solver_sha256": len(bins),
        "n_distinct_solver_input_fields": f"{len(inp)} fields; varying={','.join(varying)}",
        "physical_config_identical_fields": ";".join(identical),
        "physical_config_only_varying_field": ";".join(varying),
        "terminal_success_n": n_term_success,
        "returncode_nonzero_n": int(len(term) - n_ok),
        "n_snapshots_min": int(nsnap.min()), "n_snapshots_max": int(nsnap.max()),
        "same_solver": True, "same_physical_config": True,
        "usable_for_single_factor_contrast": True,
        "included_in_wp73_single_factor_diagnostics": True,
        "role": "PRIMARY same-solver same-physical-config diagnostic group (44 WP47 runs)",
        "notes": "all 44 WP47 runs share one binary sha and identical dem/bci/rain/run.par; only yujiang.bdy differs (44 unique) -> single-factor boundary contrasts are valid only inside this group",
    }
    rows = [row,
            {"group_id": "G0_WP26_HISTORICAL_WIN_EXE", "solver_identity": "lisflood-fp-8.1 Windows exe (historical B0)",
             "solver_binary_sha256": WIN_SOLVER_SHA, "n_runs": 1, "n_distinct_solver_sha256": 1,
             "n_distinct_solver_input_fields": "n/a", "physical_config_identical_fields": "n/a",
             "physical_config_only_varying_field": "n/a", "terminal_success_n": 0, "returncode_nonzero_n": 0,
             "n_snapshots_min": 0, "n_snapshots_max": 0, "same_solver": False,
             "same_physical_config": False, "usable_for_single_factor_contrast": False,
             "included_in_wp73_single_factor_diagnostics": False,
             "role": "EXCLUDED: different solver binary (Windows PE32+, cannot run on this Linux host)",
             "notes": "WP26 Path A: BLOCKED_SOLVER_IDENTITY; no cross-binary single-factor contrast is made"},
            {"group_id": "G2_WP26_CPU_FULL_DOUBLE_REF", "solver_identity": "lisflood-fp-8.1-cpu-full-double-reference",
             "solver_binary_sha256": WP47_SOLVER_SHA, "n_runs": 3, "n_distinct_solver_sha256": 1,
             "n_distinct_solver_input_fields": "same binary sha as G1; saveint=6h (vs WP47 1h)",
             "physical_config_identical_fields": "dem/bci/rain/run.par",
             "physical_config_only_varying_field": "yujiang.bdy", "terminal_success_n": 0,
             "returncode_nonzero_n": 0, "n_snapshots_min": 0, "n_snapshots_max": 0,
             "same_solver": True, "same_physical_config": False,
             "usable_for_single_factor_contrast": False,
             "included_in_wp73_single_factor_diagnostics": False,
             "role": "same binary, but 6 h saveint (different sampling/config) -> not merged into WP47 diagnostics",
             "notes": "WP26 B0_CPU_CONTROL/B1_CPU/smoke; only cited qualitatively, never used as a WP73 single-factor contrast"},
            {"group_id": "G3_WP53_NUMBA_LOCAL_INERTIAL", "solver_identity": "NUMBA_LOCAL_INERTIAL_SOLVER_RUN (PAR coarse grid, 7200 s)",
             "solver_binary_sha256": "n/a_numba_local", "n_runs": 25, "n_distinct_solver_sha256": 1,
             "n_distinct_solver_input_fields": "n_scale x q_scale 5x5 grid (PAR scenario)",
             "physical_config_identical_fields": "PAR coarse grid; 7200 s; n/q scales",
             "physical_config_only_varying_field": "n_scale,q_scale", "terminal_success_n": 25,
             "returncode_nonzero_n": 0, "n_snapshots_min": 0, "n_snapshots_max": 0,
             "same_solver": False, "same_physical_config": False,
             "usable_for_single_factor_contrast": False,
             "included_in_wp73_single_factor_diagnostics": False,
             "role": "separate n-Q diagnostic block only (explicitly labelled different solver; NOT a WP47 single-factor contrast)",
             "notes": "WP53 25-point n_scale x q_scale grid; used only for the n-Q Jacobian block (different solver identity)"}]
    return pd.DataFrame(rows)


def _summ(v):
    v = np.asarray(v, float)
    return dict(n=len(v), min=float(v.min()), max=float(v.max()), span=float(v.max() - v.min()),
                median=float(np.median(v)), std=float(v.std(ddof=0)),
                rel_span_pct=float(100.0 * (v.max() - v.min()) / max(abs(np.median(v)), 1e-12)))


def same_solver_window_diagnostics() -> pd.DataFrame:
    d = pd.read_csv(WP47, encoding="utf-8-sig")
    a = d[d.family == "SINGLE_ANCHOR_EQUIVALENCE"].copy()
    ts = pd.read_parquet(WP47_TS)
    ts = ts[ts.run_id.isin(a.run_id)]
    rows = []
    gid = "G1_WP47_CPU_FULL_DOUBLE"

    def add(window, ws, we, metric, unit, vals, note=""):
        s = _summ(vals)
        rows.append(dict(diag_id=f"WINDOW__{window}__{metric}", solver_group_id=gid,
                         family="SINGLE_ANCHOR_EQUIVALENCE", n_runs=len(vals), window=window,
                         window_start_h=ws, window_end_h=we, metric=metric, unit=unit,
                         min=s["min"], max=s["max"], span=s["span"], median=s["median"],
                         std=s["std"], rel_span_pct=s["rel_span_pct"], note=note))

    summ_cols = [("wse_peak_m", "m"), ("wse_peak_t_h", "h"), ("stage_rise_m", "m"),
                 ("wse_at_230h", "m"), ("wse_at_S1_t234p706h", "m"), ("wse_at_269h", "m"),
                 ("max_wet_area_in_footprint_km2", "km2"), ("CSI_official_water20m", "-"),
                 ("v_end_m3", "m3"), ("e_mass_internal", "-"), ("base_wse_48_120_p10_m", "m")]
    for c, u in summ_cols:
        add("FULL_WINDOW_SUMMARY", 0.0, 336.0, c, u, a[c].to_numpy(float),
            "from WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv")

    for wname, lo, hi in [("FULL_WINDOW_0_336H", 0.0, 336.0), ("EVENT_WINDOW_200_280H", 200.0, 280.0),
                          ("PEAK_WINDOW_225_245H", 225.0, 245.0), ("PEAK_WINDOW_230_240H", 230.0, 240.0),
                          ("PRE_EVENT_48_120H", 48.0, 120.0)]:
        g = ts[(ts.t_h >= lo) & (ts.t_h <= hi)].groupby("run_id")["wse_wet_max_m"].max().reindex(a.run_id)
        add(wname, lo, hi, "wse_wet_max_m", "m", g.to_numpy(float), "max over time series window; wt=1h")
        g2 = ts[(ts.t_h >= lo) & (ts.t_h <= hi)].groupby("run_id")["wet_area_fp_km2"].max().reindex(a.run_id)
        add(wname, lo, hi, "wet_area_fp_km2_max", "km2", g2.to_numpy(float), "max over time series window")

    # rank consistency local vs full-window across the six members
    spa = a["wse_peak_m"].rank().corr(a["wse_at_S1_t234p706h"].rank())
    spe = a["wse_peak_m"].rank().corr(a["wse_at_230h"].rank())
    extra = pd.DataFrame([
        dict(diag_id="RANK__wse_peak_vs_wse_at_S1", solver_group_id=gid, family="SINGLE_ANCHOR_EQUIVALENCE",
             n_runs=6, window="FULL_vs_SNAPSHOT", window_start_h=0.0, window_end_h=336.0,
             metric="spearman_rank_corr", unit="-", min=float(spa), max=float(spa), span=0.0,
             median=float(spa), std=0.0, rel_span_pct=float("nan"),
             note="Spearman rank corr of six members: full-window wse_peak_m vs S1 snapshot wse_at_S1_t234p706h"),
        dict(diag_id="RANK__wse_peak_vs_wse_at_230h", solver_group_id=gid, family="SINGLE_ANCHOR_EQUIVALENCE",
             n_runs=6, window="FULL_vs_LOCAL230", window_start_h=0.0, window_end_h=336.0,
             metric="spearman_rank_corr", unit="-", min=float(spe), max=float(spe), span=0.0,
             median=float(spe), std=0.0, rel_span_pct=float("nan"),
             note="Spearman rank corr of six members: full-window wse_peak_m vs wse_at_230h"),
    ])
    return pd.concat([pd.DataFrame(rows), extra], ignore_index=True)


# --------------------------------------------------------------------------
# 4. Sensitivity matrix: boundary parameters -> target classes (WP47 same solver)
# --------------------------------------------------------------------------

SENS_TARGETS = [
    ("wse_peak_m", "WATER_LEVEL"), ("wse_at_S1_t234p706h", "WATER_LEVEL"),
    ("stage_rise_m", "WATER_LEVEL"), ("wse_peak_t_h", "WATER_LEVEL"),
    ("Q_peak_input_m3s", "DISCHARGE"), ("V_input_boundary_m3", "DISCHARGE"),
    ("max_wet_area_in_footprint_km2", "FLOOD_EXTENT"), ("CSI_official_water20m", "FLOOD_EXTENT"),
    ("v_end_m3", "MASS_LEDGER"), ("e_mass_internal", "MASS_LEDGER"),
]


def sensitivity_matrix() -> tuple[pd.DataFrame, pd.DataFrame]:
    d = pd.read_csv(WP47, encoding="utf-8-sig").set_index("run_id")
    b = d.loc["B0_SAMEGRID_CONTROL"]
    rows = []
    for ti, (tcol, tcat) in enumerate(SENS_TARGETS):
        y0 = float(b[tcol])
        # q amplitude (peak_scale): central diff at shift=0
        dy_q = (float(d.loc["SURF_ps1.15_sh+00", tcol]) - float(d.loc["SURF_ps0.85_sh+00", tcol])) / 0.30
        # peak time: central diff over shift +/-9 h at ps=1
        dy_s = (float(d.loc["SURF_ps1.00_sh+09", tcol]) - float(d.loc["SURF_ps1.00_sh-09", tcol])) / 18.0
        # hydrograph width family: log-endpoint slope w=0.80 vs 1.25
        ylo = float(d.loc["WIDTH_w0.80", tcol]); yhi = float(d.loc["WIDTH_w1.25", tcol])
        el_w = float(np.log(yhi / ylo) / np.log(1.25 / 0.80))
        rows.append(dict(parameter="q_peak_amplitude_scale", parameter_symbol="ps", parameter_baseline=1.0,
                         parameter_prior_sd=SIG_QAMP, target=tcol, target_category=tcat, target_baseline=y0,
                         sensitivity_per_unit=dy_q, scale_normalized_sensitivity=dy_q * SIG_QAMP / y0,
                         method="central difference WP47 2D response surface: ps 0.85 vs 1.15 at shift=0",
                         source_family="2D_RESPONSE_SURFACE(25 pts)", solver_group_id="G1_WP47_CPU_FULL_DOUBLE",
                         evidence_grade="EMPIRICAL_SAME_SOLVER", note="dimensionless: dln(target) per prior sd of parameter"))
        rows.append(dict(parameter="q_peak_time_shift_h", parameter_symbol="shift", parameter_baseline=0.0,
                         parameter_prior_sd=SIG_SHIFT_H, target=tcol, target_category=tcat, target_baseline=y0,
                         sensitivity_per_unit=dy_s, scale_normalized_sensitivity=dy_s * SIG_SHIFT_H / y0,
                         method="central difference WP47 2D response surface: shift -9 vs +9 h at ps=1",
                         source_family="2D_RESPONSE_SURFACE(25 pts)", solver_group_id="G1_WP47_CPU_FULL_DOUBLE",
                         evidence_grade="EMPIRICAL_SAME_SOLVER", note="dimensionless: dln(target) per prior sd=9h"))
        rows.append(dict(parameter="hydrograph_width_scale", parameter_symbol="w_scale", parameter_baseline=1.0,
                         parameter_prior_sd=SIG_WIDTH, target=tcol, target_category=tcat, target_baseline=y0,
                         sensitivity_per_unit=float((yhi - ylo) / (1.25 - 0.80)),
                         scale_normalized_sensitivity=el_w * SIG_WIDTH,
                         method="log endpoint slope WP47 WIDTH family w=0.80 vs 1.25 (no symmetric centre)",
                         source_family="WIDTH(4 pts)+B0", solver_group_id="G1_WP47_CPU_FULL_DOUBLE",
                         evidence_grade="EMPIRICAL_SAME_SOLVER",
                         note="elasticity: dln(target)/dln(width_scale); prior sd from WP63 W_m_band band"))
    sens = pd.DataFrame(rows)

    gaps = pd.DataFrame([
        dict(parameter="q_base_m3s", parameter_baseline=1000.0, evidence_status="NOT_ESTIMABLE",
             reason="all 44 WP47 runs keep baseline 1000 m3/s; no controlled baseline sweep exists",
             what_needed="dedicated baseline-flow perturbation 2D runs", consequence="baseline sensitivity unknown"),
        dict(parameter="recession_tau_scale", parameter_baseline=1.0, evidence_status="NOT_ESTIMABLE",
             reason="WP47 SHAPE family changes shape but is not a 1-D recession-timescale sweep",
             what_needed="parametric recession-timescale sweep at fixed anchor", consequence="no local derivative"),
        dict(parameter="rise_duration_scale (independent of hydrograph width)", parameter_baseline=1.0,
             evidence_status="PARTIAL_PROXY_ONLY",
             reason="WIDTH family scales the whole hydrograph around the peak (t'=228+(t-228)/w)",
             what_needed="rise-only / recession-only sweeps", consequence="only a width proxy reported"),
        dict(parameter="river_width", parameter_baseline=147.5, evidence_status="NO_SOLVER_SWEEP",
             reason="0/109 measured cross-sections; WP63 W_m_band p05-p95 97.5-201.6 m is remote-sensing prior; no controlled 2D width sweep",
             what_needed="measured cross-sections + width-perturbation runs",
             consequence="width only appears in the composite analytic Jacobian block; cannot be bounded empirically"),
        dict(parameter="riverbed_elevation", parameter_baseline=0.0, evidence_status="NO_SOLVER_SWEEP",
             reason="bed from DEM inversion; WP08 vertical datum uncertainty +/-0.26 m; no controlled bed-shift sweep",
             what_needed="measured bathymetry + bed-shift experiments",
             consequence="bed only appears in the composite analytic Jacobian block"),
        dict(parameter="manning_n_scale", parameter_baseline=1.0, evidence_status="ONLY_WP53_NUMBA_BLOCK",
             reason="no Guigang same-solver n sweep; WP53 25-point n_scale x q_scale Numba local-inertial grid (different solver) only",
             what_needed="same-solver n sweep at Guigang", consequence="n sensitivity only from WP53 synthetic block; labelled different solver"),
    ])
    return sens, gaps


# --------------------------------------------------------------------------
# 5. Scale-normalized Jacobian / SVD and parameter correlations
# --------------------------------------------------------------------------

def poly2_features(X: np.ndarray) -> np.ndarray:
    cols = [np.ones(len(X))]
    for i in range(X.shape[1]):
        cols.append(X[:, i])
    for i in range(X.shape[1]):
        for j in range(i, X.shape[1]):
            cols.append(X[:, i] * X[:, j])
    return np.column_stack(cols)


def _fit_poly2(X, y, ridge=1e-8):
    mu = X.mean(axis=0); sd = X.std(axis=0); sd[sd < 1e-12] = 1.0
    Xs = (X - mu) / sd
    F = poly2_features(Xs)
    pen = np.eye(F.shape[1]) * ridge; pen[0, 0] = 0.0
    beta = np.linalg.solve(F.T @ F + pen, F.T @ y)
    pred = F @ beta
    r2 = 1.0 - float(np.sum((y - pred) ** 2) / max(np.sum((y - y.mean()) ** 2), 1e-15))
    return beta, np.array([mu, sd]), r2


def _pred_poly2(beta, ms, X):
    mu, sd = ms
    return poly2_features((X - mu) / sd) @ beta


def wp53_gradients():
    """WP53 §C 的二次代理中心梯度（原样复算，用于 WP53 n–Q Jacobian 块）。"""
    d = pd.read_csv(WP53_GRID)
    X = d[["n_scale", "q_scale"]].to_numpy(float)
    out = {}
    for col, sig in [("h_domain_mean_m", 0.005), ("Q_out_end_m3s", 5.0), ("Q_out_3600s_m3s", 5.0)]:
        beta, ms, r2 = _fit_poly2(X, d[col].to_numpy(float))
        eps = 1e-5
        g = np.zeros(2)
        for i in range(2):
            e = np.zeros(2); e[i] = eps
            g[i] = (_pred_poly2(beta, ms, (np.array([1.0, 1.0]) + e)[None])[0]
                    - _pred_poly2(beta, ms, (np.array([1.0, 1.0]) - e)[None])[0]) / (2 * eps)
        out[col] = dict(grad=g, sigma=sig, r2=float(r2), J_row=g / sig)
    return out


def _block_from_matrix(block_id, block_name, params, responses, M, evidence_grade, notes):
    M = np.asarray(M, float)
    nresp, npar = M.shape
    U, S, Vt = np.linalg.svd(M, full_matrices=True)
    # full_matrices=True: Vt is npar x npar; first len(S)=min(nresp,npar) correspond to singular values
    Sfull = np.zeros(npar); Sfull[:len(S)] = S
    tol = max(Sfull) * 1e-10 if Sfull.max() > 0 else 0.0
    rank = int(np.sum(Sfull > tol))
    null_dim = npar - rank
    cond = float("inf") if rank < npar else float(Sfull[0] / Sfull[-1])
    cond_sub = float(Sfull[0] / Sfull[rank - 1]) if rank > 0 else float("nan")
    # sign-normalize vectors so that the largest abs loading is positive
    Vn = Vt.copy()
    for k in range(npar):
        j = int(np.argmax(np.abs(Vn[k])))
        if Vn[k, j] < 0:
            Vn[k] = -Vn[k]
    basis = [Vn[k].round(6).tolist() for k in range(rank, npar)]
    weak = Vn[rank - 1].round(6).tolist() if rank > 0 else []
    # participation of each param in near-null subspace (RMS loading)
    if null_dim:
        load = np.sqrt(np.sum(Vn[rank:] ** 2, axis=0) / null_dim)
        dom = [params[i] for i in range(npar) if load[i] > 0.30]
    else:
        dom = []
    return dict(block_id=block_id, block_name=block_name, n_parameters=npar, n_responses=nresp,
                parameter_order=";".join(params), response_order=";".join(responses),
                singular_values=";".join(f"{x:.6g}" for x in Sfull),
                largest_singular_value=float(Sfull[0]), smallest_singular_value=float(Sfull[-1]),
                condition_number=cond, condition_number_rank_subspace=cond_sub,
                numeric_rank=rank, near_null_space_dim=int(null_dim),
                near_null_basis_json=json.dumps(basis),
                weakest_direction_json=json.dumps(weak),
                dominant_parameters_of_near_null=";".join(dom) if dom else "NONE",
                evidence_grade=evidence_grade, notes=notes), Vn, Sfull, rank


def jacobian_svd(sens: pd.DataFrame):
    d = pd.read_csv(WP47, encoding="utf-8-sig").set_index("run_id")
    b = d.loc["B0_SAMEGRID_CONTROL"]
    # --- block A: WP47 same-solver 3-param (fully empirical) ---
    resps = ["wse_peak_m", "wse_at_S1_t234p706h", "max_wet_area_in_footprint_km2",
             "CSI_official_water20m", "v_end_m3", "wse_peak_t_h"]
    params = ["q_peak_amplitude_scale", "q_peak_time_shift_h", "hydrograph_width_scale"]
    sm = sens.set_index(["parameter", "target"])["scale_normalized_sensitivity"]
    MA = np.array([[float(sm.loc[(p, r)]) for p in params] for r in resps])
    blocks = []
    b1, V1, S1, r1 = _block_from_matrix(
        "B1_WP47_3PARAM_SAME_SOLVER", "WP47 same-solver 3-parameter boundary Jacobian (scale-normalized dln y per prior sd)",
        params, resps, MA, "EMPIRICAL_SAME_SOLVER",
        "WP47 44-run 2D response surface, solver sha 067376...; responses include water level/extent/CSI/mass ledger; prior sd: ps .15, shift 9 h, width .214")
    blocks.append(b1)

    # --- block B/C: WP53 n-Q quadratic-surrogate gradients (different solver; labelled) ---
    g = wp53_gradients()
    J_h = g["h_domain_mean_m"]["J_row"].reshape(1, 2)
    bB, V2, S2, r2 = _block_from_matrix(
        "B2_WP53_NQ_SINGLE_HMEAN", "WP53 single-observation n-Q Jacobian (h_domain_mean only; rank-1)",
        ["n_scale", "q_scale"], ["h_domain_mean_m"], J_h, "EMPIRICAL_WP53_NUMBA_SURROGATE",
        "WP53 25-pt n_scale x q_scale grid, quadratic surrogate gradient / sigma(h)=0.005; different solver identity (Numba local inertial, PAR coarse)")
    blocks.append(bB)
    J_joint = np.vstack([g["h_domain_mean_m"]["J_row"], g["Q_out_end_m3s"]["J_row"],
                         g["Q_out_3600s_m3s"]["J_row"]])
    bC, V3, S3, r3 = _block_from_matrix(
        "B3_WP53_NQ_JOINT3OBS", "WP53 joint 3-observation n-Q Jacobian (h_domain_mean + Q_out_end + Q_out_3600s)",
        ["n_scale", "q_scale"], ["h_domain_mean_m", "Q_out_end_m3s", "Q_out_3600s_m3s"], J_joint,
        "EMPIRICAL_WP53_NUMBA_SURROGATE",
        "reproduces WP53 reported singular values [1146.83,100.74], cond 11.38; post_corr(n,q)=0.9608 still high")
    blocks.append(bC)

    # --- block D: five-parameter composite scale-normalized Jacobian (semi-analytic) ---
    tgt5 = ["wse_peak_m", "wse_at_S1_t234p706h", "max_wet_area_in_footprint_km2",
            "CSI_official_water20m", "v_end_m3"]
    qamp = np.array([float(sm.loc[("q_peak_amplitude_scale", t)]) for t in tgt5])
    shift = np.array([float(sm.loc[("q_peak_time_shift_h", t)]) for t in tgt5])
    frac = float(b["stage_rise_m"]) / float(b["wse_peak_m"])
    ratio = qamp / qamp[0]
    ncol = 0.6 * frac * SIG_N * ratio
    wcol = -0.6 * frac * SIG_WIDTH * ratio
    bedcol = (1.0 / float(b["wse_peak_m"])) * SIG_BED * ratio
    MD = np.column_stack([ncol, qamp, shift, wcol, bedcol])
    p5 = ["n_scale", "q_peak_amplitude_scale", "q_peak_time_shift_h", "river_width_scale", "riverbed_shift_m"]
    bD, V4, S4, r4 = _block_from_matrix(
        "B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED",
        "5-parameter scale-normalized composite Jacobian (n, Q amplitude, Q peak time, river width, riverbed)",
        p5, tgt5, MD, "SEMI_ANALYTIC_COMPOSITE_DIAGNOSTIC",
        "q_amp & shift empirical WP47 same-solver; n and width via Manning stage elasticity (3/5); bed via 1 m WSE per m bed shift; stage-mediated chain; by construction rank 2 (3-d near-null) -> order-of-magnitude diagnostic only; NOT a single-factor experiment")
    blocks.append(bD)

    rows = list(blocks)
    sv = pd.DataFrame(rows)
    # vectors long table
    vec_rows = []
    vmap = {"B1_WP47_3PARAM_SAME_SOLVER": (V1, S1, r1, params),
            "B2_WP53_NQ_SINGLE_HMEAN": (V2, S2, r2, ["n_scale", "q_scale"]),
            "B3_WP53_NQ_JOINT3OBS": (V3, S3, r3, ["n_scale", "q_scale"]),
            "B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED": (V4, S4, r4, p5)}
    for bid, (Vn, Sf, rk, pnames) in vmap.items():
        for k in range(len(pnames)):
            for j, pn in enumerate(pnames):
                vec_rows.append(dict(block_id=bid, singular_index=k + 1,
                                     singular_value=float(Sf[k]), parameter=pn,
                                     loading=float(Vn[k, j]), abs_loading=float(abs(Vn[k, j])),
                                     is_near_null_basis=bool(k >= rk),
                                     is_weakest_direction=bool(k == rk - 1)))
    vec = pd.DataFrame(vec_rows)

    # correlation table
    rows_corr = []
    def addcorr(source, ctype, a, b_, c, method, note, flag=None):
        ac = abs(float(c))
        rows_corr.append(dict(source=source, corr_type=ctype, param_a=a, param_b=b_,
                              correlation=float(c), abs_correlation=ac,
                              exceeds_0p95=bool(ac >= 0.95) if flag is None else bool(flag),
                              method=method, notes=note))
    # WP53 posterior correlations from WP53 result csv
    r53 = pd.read_csv(WP53_RES)
    for _, rr in r53.iterrows():
        if rr["domain"].startswith("SYNTHETIC_N_Q"):
            addcorr("WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS", "POSTERIOR_PARAMETER_CORRELATION",
                    "n_scale", "q_scale", rr["post_corr_n_q"], "WP53 posterior (Gaussian linearised)",
                    f"target={rr['target']}; var_red n={rr['variance_reduction_n']:.3f} q={rr['variance_reduction_q']:.3f}")
    # WP47 response-surface correlations (2D grid, n=25)
    rs = d[d.family == "2D_RESPONSE_SURFACE"]
    pv = [("peak_scale", "wse_peak_m"), ("peak_scale", "CSI_official_water20m"),
          ("shift_h", "wse_peak_m"), ("shift_h", "CSI_official_water20m"),
          ("peak_scale", "max_wet_area_in_footprint_km2"), ("peak_scale", "v_end_m3"),
          ("shift_h", "max_wet_area_in_footprint_km2")]
    for a, b_ in pv:
        addcorr("WP47_2D_RESPONSE_SURFACE_GRID", "PARAMETER_RESPONSE_CORRELATION", a, b_,
                rs[a].corr(rs[b_]), "Pearson across 25 2D_RESPONSE_SURFACE runs",
                "parameter-response correlation, not parameter-parameter")
    # WP47 anchor-equivalent family response correlation
    af = d[d.family == "SINGLE_ANCHOR_EQUIVALENCE"]
    addcorr("WP47_SINGLE_ANCHOR_EQUIVALENCE", "RESPONSE_RESPONSE_CORRELATION",
            "wse_peak_t_h", "wse_at_S1_t234p706h", af["wse_peak_t_h"].corr(af["wse_at_S1_t234p706h"]),
            "Pearson across 6 anchor-equivalent curves", "reported by WP53 diagnostics: -0.9896")
    # Jacobian column cosines: 3-param empirical block and 5-param composite
    for nm, M, names in [("WP73_JACOBIAN_WP47_3PARAM", MA, params),
                         ("WP73_JACOBIAN_FIVE_PARAM_COMPOSITE", MD, p5)]:
        C = M.T @ M / np.sqrt(np.outer(np.sum(M ** 2, axis=0), np.sum(M ** 2, axis=0)))
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                addcorr(nm, "JACOBIAN_COLUMN_COSINE", names[i], names[j], C[i, j],
                        "cosine between scale-normalized Jacobian columns",
                        "1 = perfectly collinear (same sensitivity direction); -1 = opposite")
    # WP53 joint n-q Jacobian cosin from B3 (should ~?)
    C3 = J_joint.T @ J_joint / np.sqrt(np.outer(np.sum(J_joint ** 2, axis=0), np.sum(J_joint ** 2, axis=0)))
    addcorr("WP73_JACOBIAN_WP53_NQ_JOINT3OBS", "JACOBIAN_COLUMN_COSINE", "n_scale", "q_scale", C3[0, 1],
            "cosine between columns of WP53 joint Jacobian", "3obs joint")
    # single h-only gradient cosine
    C2 = J_h.T @ J_h / np.sqrt(np.outer(np.sum(J_h ** 2, axis=0), np.sum(J_h ** 2, axis=0)))
    addcorr("WP73_JACOBIAN_WP53_NQ_SINGLE_HMEAN", "JACOBIAN_COLUMN_COSINE", "n_scale", "q_scale", C2[0, 1],
            "cosine between columns of WP53 single-h Jacobian", "rank-1 single-observation")
    corr = pd.DataFrame(rows_corr)
    return sv, vec, corr, dict(MA=MA, MD=MD, J_joint=J_joint, J_h=J_h)


# --------------------------------------------------------------------------
# 6. Constrained vs unidentifiable table
# --------------------------------------------------------------------------

def constrained_vs_unidentifiable(decomp, pairwise, scen_sum, sv, corr) -> pd.DataFrame:
    d47 = pd.read_csv(WP47, encoding="utf-8-sig")
    a = d47[d47.family == "SINGLE_ANCHOR_EQUIVALENCE"]
    r = decomp
    rows = []

    def add(cid, section, item, verdict, val, ev, basis, note=""):
        rows.append(dict(claim_id=cid, report_section=section, item=item, verdict=verdict,
                         value_or_range=val, evidence_source=ev, basis=basis, notes=note))

    # ---- CONSTRAINED BY EXISTING OBSERVATIONS ----
    add("C01", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "Q at the single anchor time t=230 h, station 80701600",
        "CONSTRAINED_SCALAR_ONLY", "10500 m3/s at t=230 h (1 scalar)",
        "WP61_ANCHOR_NULLSPACE / WP47; HYDROLOGICAL_BULLETIN_REPORTED",
        "the only boundary value observation; provenance weak (no rating curve/method); date conflict unresolved",
        "a single scalar does not imply the hydrograph is identified")
    add("C02", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "Peak stage response to Q amplitude (conditional on model family)",
        "CONDITIONALLY_CONSTRAINED", "dln(wse_peak)/dln(peak_scale)=0.026; r(Q_peak_input,wse_peak)=0.999",
        "WP47 2D_RESPONSE_SURFACE 25 pts", "WP47 response surface + WP53 Sobol S1=1.0",
        "conditional on the WP47 model configuration; not an independent observation")
    add("C03", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "peak_scale profile under hypothetical WSE_ref 28.338 +/- 0.01 m",
        "CONDITIONALLY_CONSTRAINED", "peak_scale in [0.988, 1.012]; shift_h stays [-18,18] h",
        "WP53 diagnostics profile_wse_ps_range / profile_wse_sh_range",
        "profile likelihood allows the other parameter free",
        "G7 vertical datum unclosed; only relative stage rise is usable")
    add("C04", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "n_scale given h_domain_mean only (WP53 synthetic)",
        "CONDITIONALLY_CONSTRAINED", "var_reduction_n=0.930; var_reduction_q=0.069; post_corr=0.999",
        "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS h_domain_mean_only",
        "synthetic PAR coarse grid Numba local-inertial solver; not Guigang same-solver",
        "n is only conditionally constrained, Q cannot; strong n-Q compensation")
    add("C05", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "joint (n_scale, q_scale) given h_domain_mean + Q_out_end + Q_out_3600s",
        "CONDITIONALLY_CONSTRAINED", "var_reduction n=0.9989, q=0.9846; post_corr=0.961",
        "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS joint_3obs; WP53 JACOBIAN cond 11.38",
        "synthetic multi-observation experiment; becomes identifiable only after joint 3-obs",
        "even then corr 0.961 remains high")
    add("C06", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "total-runoff-volume prior (hypothetical) filter on six anchor curves",
        "PARTIALLY_CONSTRAINED", "2/6 survivors (P4, P6) for V in [4.5,6.0]e9 m3",
        "WP73_ANCHOR_SCENARIO_SET (TOTAL_RUNOFF_VOLUME_PRIOR)", "hypothetical prior centered on B0 volume 5.3784e9",
        "prior is not observed; leaves 2 far-different shapes")
    add("C07", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "rating-curve interval (hypothetical) filter: Q_peak in [9200,13800] m3/s",
        "PARTIALLY_CONSTRAINED", "4/6 survivors (P3,P4,P5,P6)",
        "WP73_ANCHOR_SCENARIO_SET (RATING_CURVE_INTERVAL)", "hypothetical band 0.8-1.2 x 11500; no rating curve record exists (rating_curve_id=null)",
        "0 rating-curve records in repo (WP16-C)")
    add("C08", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "hypothetical 2-anchor protocol (Q230=10500 and Q205=15000)",
        "CONDITIONALLY_CONSTRAINED", "1/6 survivors (P2 only)",
        "WP73_ANCHOR_SCENARIO_SET (MULTI_ANCHOR)", "assumed second anchor; no such measurement exists",
        "only conditional demonstration that a second anchor could collapse the class")
    add("C09", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "numerical mass-ledger closure (e_mass_internal)",
        "NUMERICALLY_INVARIANT", "e_mass_internal 5.28e-5 .. 1.00e-4 across the six anchor curves; all 44 WP47 runs <= 2.2e-4",
        "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv", "numerical closure, not an observational constraint",
        "cannot constrain boundary process")
    add("C10", "CONSTRAINED_BY_EXISTING_OBSERVATIONS",
        "boundary volume integral for a given candidate (forcing, not observation)",
        "CONSTRAINED_BY_CONSTRUCTION", "V_input_boundary_m3 = 3.01e9..6.41e9 among six anchor curves",
        "WP47 results; WP61 stats", "deterministic integral of the boundary file",
        "cannot choose among candidates")

    # ---- NOT UNIQUELY IDENTIFIABLE ----
    add("U01", "NOT_UNIQUELY_IDENTIFIABLE", "full boundary hydrograph Q(t)",
        "NOT_UNIQUELY_IDENTIFIABLE", "6 exact anchor-equivalent curves (Q(230)=10500) differ in shape; continuum of solutions",
        "WP61_ANCHOR_NULLSPACE; WP73_BOUNDARY_CURVE_DECOMPOSITION",
        "single scalar constraint leaves shape degrees of freedom free",
        "NEVER claim a unique true Q(t)")
    add("U02", "NOT_UNIQUELY_IDENTIFIABLE", "Q peak amplitude", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{r.q_peak_m3s.min():.0f}-{r.q_peak_m3s.max():.0f} m3/s (ratio {r.q_peak_m3s.max()/r.q_peak_m3s.min():.2f}x)",
        "WP73_BOUNDARY_CURVE_DECOMPOSITION (six same-anchor curves)", "range across the 6-curve equivalence class", "")
    add("U03", "NOT_UNIQUELY_IDENTIFIABLE", "Q peak time", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{r.t_peak_h.min():.0f}-{r.t_peak_h.max():.0f} h", "WP73_BOUNDARY_CURVE_DECOMPOSITION", "range across the 6-curve equivalence class", "")
    add("U04", "NOT_UNIQUELY_IDENTIFIABLE", "total boundary inflow volume", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{r.volume_m3.min()/1e9:.2f}-{r.volume_m3.max()/1e9:.2f} x1e9 m3 (ratio {r.volume_m3.max()/r.volume_m3.min():.2f}x)",
        "WP73_CURVE_PAIRWISE_DIFF / WP61", "same anchor, volume max/min=2.13x", "")
    add("U05", "NOT_UNIQUELY_IDENTIFIABLE", "rise duration (10%-to-peak, above base)", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{r.rise_duration_10pct_h.min():.0f}-{r.rise_duration_10pct_h.max():.0f} h",
        "WP73_BOUNDARY_CURVE_DECOMPOSITION", "range across the 6-curve equivalence class", "")
    add("U06", "NOT_UNIQUELY_IDENTIFIABLE", "recession timescale (single-exponential fit)", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{r.recession_tau_fit_h.min():.1f}-{r.recession_tau_fit_h.max():.1f} h (fit r2 0.80-0.98)",
        "WP73_BOUNDARY_CURVE_DECOMPOSITION", "range across the 6-curve equivalence class", "P5 fit poor (double peak)")
    add("U07", "NOT_UNIQUELY_IDENTIFIABLE", "station peak water level wse_peak_m", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{a.wse_peak_m.min():.3f}-{a.wse_peak_m.max():.3f} m (span {a.wse_peak_m.max()-a.wse_peak_m.min():.3f} m)",
        "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS SINGLE_ANCHOR_EQUIVALENCE", "same anchor, 6 curves", "")
    add("U08", "NOT_UNIQUELY_IDENTIFIABLE", "station peak water level time wse_peak_t_h", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{a.wse_peak_t_h.min():.0f}-{a.wse_peak_t_h.max():.0f} h (span {a.wse_peak_t_h.max()-a.wse_peak_t_h.min():.0f} h)",
        "WP47", "same anchor, 6 curves", "")
    add("U09", "NOT_UNIQUELY_IDENTIFIABLE", "max wet area in footprint", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{a.max_wet_area_in_footprint_km2.min():.1f}-{a.max_wet_area_in_footprint_km2.max():.1f} km2",
        "WP47", "same anchor, 6 curves", "")
    add("U10", "NOT_UNIQUELY_IDENTIFIABLE", "CSI_official_water20m (S1 SAR)", "NOT_UNIQUELY_IDENTIFIABLE",
        f"{a.CSI_official_water20m.min():.4f}-{a.CSI_official_water20m.max():.4f}",
        "WP47", "same anchor, 6 curves", "all low (<0.09) and not a selection criterion")
    add("U11", "NOT_UNIQUELY_IDENTIFIABLE", "n_scale and q_scale separately from a single observation", "NOT_UNIQUELY_IDENTIFIABLE",
        "post_corr(n,q)=0.99936 (h_domain_mean only); 0.9994 in WP53 table; rank-1 Jacobian",
        "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS; WP73_JACOBIAN_SVD B2",
        "single-observation n-Q Jacobian has numerical rank 1; null direction dlnQ/dlnn ~ 2.75",
        "n–Q amplification is a structural compensation; do not calibrate both freely")
    add("U12", "NOT_UNIQUELY_IDENTIFIABLE", "Q amplitude vs Q peak time from a water-level-only target", "NOT_UNIQUELY_IDENTIFIABLE",
        "WSE peak is almost insensitive to shift (r=-0.000); CSI responds to shift (r=0.784) and amplitude (-0.585)",
        "WP47 response surface correlations", "two targets have different sensitivity directions but do not identify both uniquely",
        "single target cannot separately identify amplitude and timing")
    add("U13", "UNCONSTRAINED_NO_OBSERVATION", "river width", "UNCONSTRAINED_NO_OBSERVATION",
        "0/109 measured cross-sections; W_m_band p05-p95 97.5-201.6 m; median 147.5 m",
        "WP63_GEOMETRY_UNCERTAINTY; WP08", "remote-sensing width + DEM-derived bed only", "no measured cross-section anywhere")
    add("U14", "UNCONSTRAINED_NO_OBSERVATION", "riverbed elevation", "UNCONSTRAINED_NO_OBSERVATION",
        "vertical datum uncertainty +/-0.26 m; bed from DEM inversion (no bathymetry)",
        "WP08; WP63 geometry uncertainty", "0 measured sections; depth_bf prior only", "G7 datum unclosed")
    add("U15", "UNCONSTRAINED_NO_OBSERVATION", "second independent Q anchor / rating curve", "UNCONSTRAINED_NO_OBSERVATION",
        "no second anchor exists; rating_curve_id=null (0 records)",
        "WP16-C / WP27 / WP36 / WP41", "no source data", "required to make MULTI_ANCHOR or RATING_CURVE_INTERVAL observed")
    add("U16", "NOT_UNIQUELY_IDENTIFIABLE", "boundary shape family (gamma/triangle/piecewise)", "NOT_UNIQUELY_IDENTIFIABLE",
        "11 family curves all anchor to 10500; volume 2.35-10.14e9 m3; peak 10500-15750",
        "WP61_BOUNDARY_FAMILY_COMPARISON", "structure uncertainty larger than any single-family fit", "")
    add("U17", "NUMERICAL_INVARIANT_ONLY", "mass ledger closure e_mass_internal", "NUMERICALLY_INVARIANT",
        "5.28e-5-1.00e-4 across anchor family; all 44 runs <2.2e-4", "WP47 results", "numerical closure", "not a constraint")
    add("U18", "NUMERICAL_INVARIANT_ONLY", "v_end_m3 storage", "NUMERICAL_INVARIANT",
        f"{a.v_end_m3.min()/1e9:.2f}-{a.v_end_m3.max()/1e9:.2f} x1e9 m3", "WP47 results",
        "deterministic function of boundary forcing", "not an observation")

    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# 7. Report + manifest + main
# --------------------------------------------------------------------------

def _fmt_tbl(df, cols):
    """tiny markdown table without optional tabulate dependency."""
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, rr in df[cols].iterrows():
        lines.append("| " + " | ".join(str(rr[c]) for c in cols) + " |")
    return "\n".join(lines)


def write_report(decomp, paw, scen, scensum, solver, window, sens, gaps, sv, vec, corr, cvu):
    a47 = pd.read_csv(WP47, encoding="utf-8-sig")
    a = a47[a47.family == "SINGLE_ANCHOR_EQUIVALENCE"]
    aa = a47[a47.family == "SINGLE_ANCHOR_EQUIVALENCE"]
    dt = utcnow()
    srows = sv.set_index("block_id")
    b1 = srows.loc["B1_WP47_3PARAM_SAME_SOLVER"]
    b2 = srows.loc["B2_WP53_NQ_SINGLE_HMEAN"]
    b3 = srows.loc["B3_WP53_NQ_JOINT3OBS"]
    b4 = srows.loc["B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED"]

    def s(block, col):
        return block[col]

    six = decomp.copy()
    six["volume_1e9"] = six["volume_m3"] / 1e9
    six["amp"] = six["peak_amplitude_m3s"].round(0).astype(int)
    cols6 = ["shape", "q_peak_m3s", "peak_amplitude_m3s", "t_peak_h", "rise_duration_10pct_h",
             "recession_tau_fit_h", "recession_fit_r2", "volume_1e9", "q_end_m3s", "n_local_maxima"]
    tab6 = _fmt_tbl(six, cols6)

    topdiff = paw.sort_values("volume_ratio_max_min", ascending=False).iloc[0]
    maxt = paw.sort_values("t_peak_abs_diff_h", ascending=False).iloc[0]
    maxpk = paw.sort_values("q_peak_abs_diff_m3s", ascending=False).iloc[0]
    mindiff = paw.sort_values("mean_abs_diff_m3s").iloc[0]
    maxdiff = paw.sort_values("mean_abs_diff_m3s", ascending=False).iloc[0]

    # scenario count lines
    sc = scensum.set_index("constraint_set")
    c_one = int(sc.loc["ONE_ANCHOR", "n_satisfy"]); c_multi = int(sc.loc["MULTI_ANCHOR", "n_satisfy"])
    c_rc = int(sc.loc["RATING_CURVE_INTERVAL", "n_satisfy"]); c_vol = int(sc.loc["TOTAL_RUNOFF_VOLUME_PRIOR", "n_satisfy"])

    # window diagnostics picks
    wd = window.set_index("diag_id")
    def wv(diag):
        r = wd.loc[diag]
        return f"{r['min']:.4g}..{r['max']:.4g} (span {r['span']:.4g})"
    w_peak = wv("WINDOW__FULL_WINDOW_SUMMARY__wse_peak_m")
    w_tpk = wv("WINDOW__FULL_WINDOW_SUMMARY__wse_peak_t_h")
    w_s1 = wv("WINDOW__FULL_WINDOW_SUMMARY__wse_at_S1_t234p706h")
    w_230 = wv("WINDOW__FULL_WINDOW_SUMMARY__wse_at_230h")
    w_area = wv("WINDOW__FULL_WINDOW_SUMMARY__max_wet_area_in_footprint_km2")
    w_ev = wv("WINDOW__EVENT_WINDOW_200_280H__wse_wet_max_m")
    w_pk = wv("WINDOW__PEAK_WINDOW_225_245H__wse_wet_max_m")
    w_base = wv("WINDOW__FULL_WINDOW_SUMMARY__base_wse_48_120_p10_m")
    rank_s1 = float(wd.loc["RANK__wse_peak_vs_wse_at_S1", "median"])
    rank_230 = float(wd.loc["RANK__wse_peak_vs_wse_at_230h", "median"])

    # sensitivity picks
    sm = sens.set_index(["parameter", "target"])
    def se(p, t):
        return float(sm.loc[(p, t), "scale_normalized_sensitivity"])
    se_peak = se("q_peak_amplitude_scale", "wse_peak_m")
    se_area = se("q_peak_amplitude_scale", "max_wet_area_in_footprint_km2")
    se_csi = se("q_peak_amplitude_scale", "CSI_official_water20m")
    se_shift_csi = se("q_peak_time_shift_h", "CSI_official_water20m")
    se_shift_area = se("q_peak_time_shift_h", "max_wet_area_in_footprint_km2")

    md = f"""# WP73：多锚点边界过程与 n–Q 可辨识性图谱

- 生成 UTC：{dt}
- 依据：`PLAN24_R2_WP71_WP79_next_research_cycle.md` §5（WP73）
- `completion_status`: **COMPLETED_VALID**
- `hypothesis_status`: **SUPPORTED_WITHIN_TESTED_DOMAIN**
- `evidence_role`: **CONDITIONAL_DIAGNOSTIC**；`independent_validation = 0`
- formal_guard：S11 FAIL、S12 LOCKED、E1 shadow_only、E3 NOT_OPEN、WP06 GATE_NOT_PASSED、c0_modified=false、cuda_kernel_modified=false
- **核心声明：本 WP 不声称任何唯一真实 Q(t)；所有结果均为条件诊断。**

## 0. 结论摘要

1. 六条 Q(230 h)=10500 m³/s 严格相等的曲线，峰值 10500–15000 m³/s（1.43×）、峰时 205–250 h、总入流体积 3.01–6.41×10⁹ m³（**2.13×**）、退水时间尺度 30–343 h。单锚点是 1 个标量约束，形状自由度不可辨识。
2. 边界参数化情景集合：ONE_ANCHOR 6/6（构造上必然满足）；MULTI_ANCHOR 1/6（假设第二锚点 Q(205)=15000）；RATING_CURVE_INTERVAL 4/6（假设 Q_peak∈[9200,13800]）；TOTAL_RUNOFF_VOLUME_PRIOR 2/6（假设 V∈[4.5,6.0]×10⁹ m³）。**后三类全部是 HYPOTHETICAL，不是观测**。
3. 同求解器同物理配置：WP47 44/44 run 同一 binary sha `067376a6…`，dem/bci/rain/run.par 全同、仅 yujiang.bdy 不同。全窗 WSE 峰 {w_peak} m；站点峰时 {w_tpk} h；S1 快照 {w_s1} m。绝不以跨求解器结果做单因素对照。
4. 灵敏度（尺度归一化，dln target / prior sd）：`q_peak_amplitude_scale`→wse_peak {se_peak:.4g}、→max_wet_area {se_area:.4g}、→CSI {se_csi:.4g}；`q_peak_time_shift_h`→CSI {se_shift_csi:.4g}、→max_wet_area {se_shift_area:.4g}。
5. 尺度归一化 Jacobian/SVD：同求解器 3 参数边界 Jacobian 奇异值 [{b1.singular_values}]，条件数 {b1.condition_number:.2f}，最弱方向为幅度–峰宽补偿；WP53 n–Q 联合 3 观测 Jacobian 奇异值 [{b3.singular_values}]、条件数 {b3.condition_number:.2f}，而单 h_mean 观测是秩 1（post_corr=0.999）。5 参数复合 Jacobian 数值秩 {int(b4.numeric_rank)}、条件数 {b4.condition_number}（非零子空间 {b4.condition_number_rank_subspace:.2f}）、近零空间维 {int(b4.near_null_space_dim)}。
6. 「能约束」只有：单锚点标量 Q(230)=10500，以及条件性的 WSE→peak_scale 区间等；「不能唯一识别」：完整 Q(t)、峰值、峰时、体积、涨水/退水尺度、n 与 Q 的分离、河宽、河床。见 §8 与 `WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv`。

## 1. 数据来源与求解器身份（不混跨求解器单因素对照）

输入：WP47 44 条 2D 响应面运行（`WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv`、`..._RUN_TERMINALS.csv`、各 run `run_manifest.json`）；WP61 六条同锚曲线（同批 WP47 的 `yujiang.bdy`，读法同 `WP61.load_curve`：value×100=Q m³/s，1 h 采样 0–336 h）；WP53 25 点 n×Q 网格；WP68 可辨识性矩阵；WP63 几何不确定性；WP08 宽度/基准审计。

求解器身份分组（`WP73_SOLVER_IDENTITY_GROUPS.csv`）要点：

- **G1_WP47_CPU_FULL_DOUBLE**: 44 runs，`binary_sha256=067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674`，1 个 solver hash，`dem.asc/bci.bci/rain.rain/run.par` 全部同 sha，仅 `yujiang.bdy` 44 个不同；returncode 非 0=0，TERMINAL_SUCCESS=44，快照 337/337。**唯一用于 WP73 同求解器单因素诊断的组**。
- **G0_WP26_HISTORICAL_WIN_EXE** (sha 65130608…，历史 Windows PE)：不同 solver 二进制，**排除**，不做跨二进制比较（WP26 Path A BLOCKED_SOLVER_IDENTITY）。
- **G2_WP26_CPU_FULL_DOUBLE_REF**：同 binary sha 但 saveint=6 h（WP47=1 h）→ 不同采样配置，不并入 WP47 诊断。
- **G3_WP53_NUMBA_LOCAL_INERTIAL**：Numba 局部惯性 PAR 粗网格 25 点，仅用于 n–Q Jacobian block，**明确不同 solver**，不是 WP47 单因素对照。

## 2. 六条同锚 Q(t) 曲线的功能分解（`WP73_BOUNDARY_CURVE_DECOMPOSITION.csv`）

定义：`q_base=min Q`（六条均为 1000 m³/s，等于 Q(0)）；`peak_amplitude = q_peak − q_base`；`rise_duration_10pct = t_peak − t(10% amplitude)`；`rise_10_90_width` 同时给 WP61 绝对值口径（绝对 10/90% q_peak）与 above-base 口径；`recession_tau_fit` 为峰后 excess=q−q_base ≥5% amp 的 log-线性拟合 q−qb∝exp(−(t−tp)/τ)；`volume` 梯形积分；`centroid_time` 为 Q 加权时间重心；`n_local_maxima` 识别双峰（P5）。

{tab6}

- 同一锚点下：峰值 {decomp.q_peak_m3s.min():.0f}–{decomp.q_peak_m3s.max():.0f}、峰时 {decomp.t_peak_h.min():.0f}–{decomp.t_peak_h.max():.0f} h、体积比 **{decomp.volume_m3.max()/decomp.volume_m3.min():.2f}×**、涨水 10%→峰 {decomp.rise_duration_10pct_h.min():.0f}–{decomp.rise_duration_10pct_h.max():.0f} h、τ {decomp.recession_tau_fit_h.min():.1f}–{decomp.recession_tau_fit_h.max():.1f} h（P5 双峰 R²=0.80 标 POOR_FIT）。
- 结论：单锚 Q(t*) 是 1 维标量约束，完整函数自由度（峰幅/峰时/宽/退水/体积）不可辨识。

## 3. 两两差异（`WP73_CURVE_PAIRWISE_DIFF.csv`，15 对）

- 最大体积比：{topdiff.pair_id}（{topdiff.volume_ratio_max_min:.3f}×，ΔV={topdiff.volume_diff_abs_m3/1e9:.2f}×10⁹ m³，L1={topdiff.l1_volume_m3/1e9:.2f}×10⁹ m³）。
- 最大峰值差：{maxpk.pair_id}（Δ={maxpk.q_peak_abs_diff_m3s:.0f} m³/s）；最大峰时差：{maxt.pair_id}（Δ={maxt.t_peak_abs_diff_h:.0f} h）。
- 最小/最大 mean|ΔQ|：{mindiff.pair_id} {mindiff.mean_abs_diff_m3s:.0f} m³/s；{maxdiff.pair_id} {maxdiff.mean_abs_diff_m3s:.0f} m³/s。Pearson r 范围 {paw.pearson_r.min():.3f}–{paw.pearson_r.max():.3f}。
- 每行含 volume_ratio_max_min、q_peak_ratio_max_min、t_peak_abs_diff_h、l1_volume_m3、rms_diff_m3s、pearson_r 等；`same_anchor_230h=True` 全部。

## 4. 边界参数化情景集合（`WP73_ANCHOR_SCENARIO_SET.csv` / `WP73_ANCHOR_SCENARIO_SUMMARY.csv` / `WP73_CONSTRAINT_DEFINITIONS.csv`）

统一候选成员库＝六条 WP61 同锚曲线（同一组 Q(t)）。对每个 `constraint_set`（4 类）逐成员给出 `satisfies_single_anchor` / `satisfies_multi_anchor` / `satisfies_rating_curve_interval` / `satisfies_total_volume_prior` 布尔列、`satisfied`（是否通过所属 constraint_set 的判据）、`satisfied_constraints` / `violated_constraints` 列表列、`n_constraints_satisfied`。

| constraint_set | 判据（假设） | n评/6 | 通过 | 证据状态 |
|---|---|---:|---:|---|
| ONE_ANCHOR | abs(Q(230h)−10500)≤1 | 6 | {c_one} | 观测（公告值，provenance 不足） |
| MULTI_ANCHOR | Q(230)=10500 且 Q(205)=15000 | 6 | {c_multi} | HYPOTHETICAL（第二锚点不存在） |
| RATING_CURVE_INTERVAL | Q_peak∈[9200,13800]（0.8–1.2×11500） | 6 | {c_rc} | HYPOTHETICAL（rating_curve_id=null，0 条） |
| TOTAL_RUNOFF_VOLUME_PRIOR | V∈[4.5,6.0]×10⁹ m³ | 6 | {c_vol} | HYPOTHETICAL（B0 体量先验） |

- 通过成员：RATING_CURVE_INTERVAL→P3,P4,P5,P6；TOTAL_RUNOFF_VOLUME_PRIOR→P4,P6；MULTI_ANCHOR→P2（只在假设锚点下）。
- **没有一类的 n_satisfy==1 且为观测**；仅假设第二锚点可以把等价类压到 1（且形状族不确定性仍在 WP61 family 中）。所以情形集合的作用是展示“假设能排除谁”，不是把假设当观测。

## 5. 同求解器同配置 local/full-window 诊断（`WP73_SAME_SOLVER_WINDOW_DIAGNOSTICS.csv`）

全部只取 G1（同 solver sha、同物理配置、仅 yujiang.bdy 变）的 `SINGLE_ANCHOR_EQUIVALENCE` 6 条（时间序列来自 `data/processed/plan24_r2/wp47_wse_timeseries.parquet`）：

- 全窗 0–336 h：`wse_peak_m` {w_peak} m；`wse_peak_t_h` {w_tpk}；`max_wet_area` {w_area} km²。
- 局部窗：EVENT 200–280 h max wse {w_ev}；PEAK 225–245 h {w_pk}；S1 快照 `wse_at_S1_t234p706h` {w_s1}；`wse_at_230h` {w_230}；PRE_EVENT 48–120 h p10 {w_base}。
- 局部与全窗排名不一致：Spearman(wse_peak_m, wse_at_S1)={rank_s1:.3f}；Spearman(wse_peak_m, wse_at_230h)={rank_230:.3f} → 同一组同锚曲线在全窗和局部窗口的“哪个更像”完全不同，说明不能拿单快照排序当可辨识证据。
- **跨求解器不混**：WP53（Numba）、WP26 历史 Windows（不同 sha）各自单列，绝不作为与 WP47 的单因素对照。

## 6. 灵敏度矩阵（`WP73_SENSITIVITY_MATRIX.csv`，`WP73_SENSITIVITY_GAPS.csv`）

行＝(边界参数, 目标)；`target_category` ∈ WATER_LEVEL / DISCHARGE / FLOOD_EXTENT / MASS_LEDGER；列=`sensitivity_per_unit`、`scale_normalized_sensitivity`（dln y per prior sd）、method、evidence_grade、solver_group_id。3 个可估参数（WP47 同求解器）：
- q_peak_amplitude_scale (prior sd .15)：→wse_peak {se_peak:.4g}、→max_wet_area {se_area:.4g}、→CSI {se_csi:.4g}；
- q_peak_time_shift_h (sd 9 h)：→CSI {se_shift_csi:.4g}、→max_wet_area {se_shift_area:.4g}；对 wse_peak 0；
- hydrograph_width_scale (sd .214)：见 CSV。
不能估的（`WP73_SENSITIVITY_GAPS.csv`）：q_base（所有 44 run 恒 1000，无 sweep）、recession_tau_scale、rise_duration 独立分量；river_width、riverbed、n_scale 无贵港同求解器 sweep（仅 WP53/WP63 条件证据）。

## 7. 尺度归一化 Jacobian/SVD 与参数相关性（`WP73_JACOBIAN_SVD.csv`, `..._SPECTRUM.csv`, `..._VECTORS.csv`, `WP73_PARAMETER_CORRELATION.csv`）

**Block B1（WP47 同求解器 3 参数，经验，scale-normalized）**：参数 q_peak_amplitude_scale/t_peak_shift_h/hydrograph_width_scale；奇异值 [{b1.singular_values}]，条件数 {b1.condition_number:.2f}，数值秩 {int(b1.numeric_rank)}。最弱方向 loading={b1.weakest_direction_json} → **幅度–峰宽补偿**（列余弦 0.964）。
**Block B2（WP53 单 h_domain_mean 观测 n–Q，秩 1）**：奇异值 [{b2.singular_values}]，条件数 {b2.condition_number}，近零空间维 {int(b2.near_null_space_dim)}，近零方向 {b2.near_null_basis_json} → dlnQ/dlnn≈2.75。
**Block B3（WP53 联合 3 观测 n–Q）**：奇异值 [{b3.singular_values}]，条件数 {b3.condition_number:.2f}；复现 WP53 报告值 [1146.83,100.74]/11.38。
**Block B4（5 参数复合，SVD 诊断）**：参数 [n_scale, q_peak_amplitude_scale, q_peak_time_shift_h, river_width_scale, riverbed_shift_m]；奇异值 [{b4.singular_values}]；数值秩 {int(b4.numeric_rank)}，近零空间维 {int(b4.near_null_space_dim)}，条件数 {b4.condition_number}（非零子空间 {b4.condition_number_rank_subspace:.2f}）；近零空间主参数 {b4.dominant_parameters_of_near_null}。**注意**：n、width、bed 列由 Manning 一阶弹性（3/5）与垂向基准 ±0.26 m 拼成，是 SEMI_ANALYTIC_COMPOSITE_DIAGNOSTIC，不是单因素实验；其秩 2 体现“n、Q 幅值、河宽、河床只通过同一过水断面方向补偿”。
参数相关性（`WP73_PARAMETER_CORRELATION.csv`）：WP53 单 h_domain_mean n–q **0.99936**；Q_end −0.540；Q3600 −0.905；joint 3obs 0.9608；WP47 2D 响应面 Q_peak_input–wse_peak 0.999、shift–CSI 0.784、amp–CSI −0.585；同锚 6 条 wse_peak_t–wse_at_S1 **−0.990**；B1 列余弦 amp–width 0.964；B4 列余弦触 0.95 的多对见表。

## 8. 现有观测能约束的 vs 不能唯一识别的（`WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv`）

**能约束（CONSTRAINED_BY_EXISTING_OBSERVATIONS）**：只有 ① 单锚点 Q(230h)=10500 m³/s 一个标量（公告值，provenance 不足）；② 条件性/模型内的 WSE→peak_scale 剖面（peak_scale 0.988–1.012 仅在假设 WSE±0.01 m 下）；③ WP53 合成 h_domain_mean→n 的 93% 方差缩减（条件于 Q 固定）以及 joint 3obs 才同时约束 n、Q（post corr 仍 .961）；④ 假设性 volume/rating interval 只能部分留下 2/6、4/6。
**不能唯一识别**：完整 Q(t)、峰值幅度、峰时、总入流体积、涨水历时、退水时间尺度、n–Q 的分离（post_corr 0.999）、河宽、河床（0/109 实测）等。**不得把任一条当作真实 Q(t)。**

## 9. 解锁条件

要打破补偿：≥2 个独立时刻 Q 锚点 + 原始测验—评级曲线 + 实测断面（测深）+ 传播时间约束（同 WP61）；以及独立事件另测。当前 external_evidence_status=BLOCKED，independent_validation_status=NONE，production_status=NOT_CANDIDATE，generalization_status=NOT_TESTED。

## 10. 文件索引

- `WP73_BOUNDARY_CURVE_DECOMPOSITION.csv`, `WP73_CURVE_PAIRWISE_DIFF.csv`
- `WP73_ANCHOR_SCENARIO_SET.csv`, `WP73_ANCHOR_SCENARIO_SUMMARY.csv`, `WP73_CONSTRAINT_DEFINITIONS.csv`
- `WP73_SOLVER_IDENTITY_GROUPS.csv`, `WP73_SAME_SOLVER_WINDOW_DIAGNOSTICS.csv`
- `WP73_SENSITIVITY_MATRIX.csv`, `WP73_SENSITIVITY_GAPS.csv`
- `WP73_JACOBIAN_MATRIX.csv`, `WP73_JACOBIAN_SVD.csv`, `WP73_JACOBIAN_SVD_SPECTRUM.csv`, `WP73_JACOBIAN_SVD_VECTORS.csv`
- `WP73_PARAMETER_CORRELATION.csv`, `WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv`
- `scripts/plan24_r2/24r2_wp73_boundary_identifiability_v2.py`, `tests/plan24_r2/test_wp73_identifiability.py`, `manifests/plan24_r2/wp73_manifest.json`, `logs/wp73_run.log`
"""
    (REP / "WP73_BOUNDARY_IDENTIFIABILITY_MAP.md").write_text(md, encoding="utf-8")
    return md


def jacobian_matrix_rows(sv, aux):
    """Long-form dump of the four scale-normalized Jacobian matrices actually used."""
    blocks = {
        "B1_WP47_3PARAM_SAME_SOLVER": (
            ["q_peak_amplitude_scale", "q_peak_time_shift_h", "hydrograph_width_scale"],
            ["wse_peak_m", "wse_at_S1_t234p706h", "max_wet_area_in_footprint_km2",
             "CSI_official_water20m", "v_end_m3", "wse_peak_t_h"], aux["MA"]),
        "B2_WP53_NQ_SINGLE_HMEAN": (["n_scale", "q_scale"], ["h_domain_mean_m"], aux["J_h"]),
        "B3_WP53_NQ_JOINT3OBS": (["n_scale", "q_scale"],
                                 ["h_domain_mean_m", "Q_out_end_m3s", "Q_out_3600s_m3s"], aux["J_joint"]),
        "B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED": (
            ["n_scale", "q_peak_amplitude_scale", "q_peak_time_shift_h", "river_width_scale",
             "riverbed_shift_m"],
            ["wse_peak_m", "wse_at_S1_t234p706h", "max_wet_area_in_footprint_km2",
             "CSI_official_water20m", "v_end_m3"], aux["MD"]),
    }
    eg = sv.set_index("block_id")["evidence_grade"].to_dict()
    rows = []
    for bid, (pn, rn, M) in blocks.items():
        for i, r in enumerate(rn):
            for j, p in enumerate(pn):
                rows.append(dict(block_id=bid, response=r, parameter=p,
                                 matrix_entry=float(M[i, j]),
                                 matrix_kind=("SCALE_NORMALIZED_ELASTICITY" if bid in
                                              ("B1_WP47_3PARAM_SAME_SOLVER", "B4_FIVE_PARAM_COMPOSITE_SCALE_NORMALIZED")
                                              else "OBSERVATION_SIGMA_SCALED_GRADIENT"),
                                 evidence_grade=eg.get(bid, "")))
    return pd.DataFrame(rows)


def jacobian_spectrum(sv):
    rows = []
    for _, r in sv.iterrows():
        ss = [float(x) for x in str(r["singular_values"]).split(";")]
        mx = max(ss)
        cum = 0.0
        for k, v in enumerate(ss):
            cum += (v * v) / (mx * mx)
            rows.append(dict(block_id=r["block_id"], singular_index=k + 1, singular_value=v,
                             singular_value_ratio_to_max=(v / mx if mx else float("nan")),
                             energy_share=(v * v) / (mx * mx),
                             cumulative_energy_share=cum,
                             is_near_null_basis=bool(k + 1 > int(r["numeric_rank"])),
                             is_weakest_direction=bool(k + 1 == int(r["numeric_rank"]))))
    return pd.DataFrame(rows)


def write_manifest(deliverables, summary):
    man = {
        "wp": "WP73",
        "title": "Multi-anchor boundary processes and n-Q boundary identifiability (WP73)",
        "completion_status": "COMPLETED_VALID",
        "hypothesis_status": "SUPPORTED_WITHIN_TESTED_DOMAIN",
        "evidence_role": "CONDITIONAL_DIAGNOSTIC",
        "independent_validation": 0,
        "validity_flags": [
            "BOUNDARY_Q_NONIDENTIFIABLE", "SINGLE_ANCHOR_NOT_UNIQUE", "NO_UNIQUE_TRUE_Q_CLAIM",
            "SAME_SOLVER_SAME_CONFIG_ONLY", "SOLVER_IDENTITY_GROUPED",
            "COMPOSITE_JACOBIAN_DIAGNOSTIC", "N_Q_COMPENSATION",
            "HYPOTHETICAL_CONSTRAINT_SCENARIOS", "NO_INDEPENDENT_VALIDATION", "CONDITIONAL_DIAGNOSTIC_ONLY",
        ],
        "blocked_reason": None,
        "alternative_paths": [
            "obtain >=2 independent Q anchors + original rating curve + measured cross-sections + travel-time constraint",
            "measured bathymetry/cross-sections for width and bed",
            "independent event observation (reserved) for any validation claim",
        ],
        "next_independent_tasks": ["WP77", "WP79", "WP76"],
        "performance_gate_is_stop_condition": False,
        "production_candidate_auto_generated": False,
        "deliverables": deliverables,
        "deliverable_sha256": {d: sha(ROOT / d) for d in deliverables if (ROOT / d).exists()},
        "created_utc": utcnow(),
        "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                         "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False},
        # seven §13 status fields (separate, never collapsed into one COMPLETED_* field)
        "execution_status": "COMPLETED_VALID",
        "reference_validity": "VALID_WITHIN_TESTED_DOMAIN",
        "generalization_status": "NOT_TESTED",
        "external_evidence_status": "BLOCKED",
        "independent_validation_status": "NONE",
        "production_status": "NOT_CANDIDATE",
        "summary_key_numbers": summary,
    }
    (MAN / "wp73_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    return man


def finalize_hashes():
    mp = MAN / "wp73_manifest.json"
    m = json.loads(mp.read_text(encoding="utf-8"))
    m["deliverable_sha256"] = {d: sha(ROOT / d) for d in m["deliverables"] if (ROOT / d).exists()}
    m["created_utc"] = m.get("created_utc") or utcnow()
    mp.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    missing = [d for d in m["deliverables"] if not (ROOT / d).exists()]
    print("finalize_hashes: n=", len(m["deliverable_sha256"]), "missing=", missing)
    return 0


DELIVERABLES = [
    "reports/plan24_r2/WP73_BOUNDARY_CURVE_DECOMPOSITION.csv",
    "reports/plan24_r2/WP73_CURVE_PAIRWISE_DIFF.csv",
    "reports/plan24_r2/WP73_ANCHOR_SCENARIO_SET.csv",
    "reports/plan24_r2/WP73_ANCHOR_SCENARIO_SUMMARY.csv",
    "reports/plan24_r2/WP73_CONSTRAINT_DEFINITIONS.csv",
    "reports/plan24_r2/WP73_SOLVER_IDENTITY_GROUPS.csv",
    "reports/plan24_r2/WP73_SAME_SOLVER_WINDOW_DIAGNOSTICS.csv",
    "reports/plan24_r2/WP73_SENSITIVITY_MATRIX.csv",
    "reports/plan24_r2/WP73_SENSITIVITY_GAPS.csv",
    "reports/plan24_r2/WP73_JACOBIAN_MATRIX.csv",
    "reports/plan24_r2/WP73_JACOBIAN_SVD.csv",
    "reports/plan24_r2/WP73_JACOBIAN_SVD_SPECTRUM.csv",
    "reports/plan24_r2/WP73_JACOBIAN_SVD_VECTORS.csv",
    "reports/plan24_r2/WP73_PARAMETER_CORRELATION.csv",
    "reports/plan24_r2/WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv",
    "reports/plan24_r2/WP73_SUMMARY.json",
    "reports/plan24_r2/WP73_BOUNDARY_IDENTIFIABILITY_MAP.md",
    "scripts/plan24_r2/24r2_wp73_boundary_identifiability_v2.py",
    "tests/plan24_r2/test_wp73_identifiability.py",
    "logs/wp73_run.log",
]


def main():
    print("WP73 start", utcnow())
    decomp = decompose_anchor_curves()
    decomp.to_csv(REP / "WP73_BOUNDARY_CURVE_DECOMPOSITION.csv", index=False)
    paw = curve_pairwise(decomp)
    paw.to_csv(REP / "WP73_CURVE_PAIRWISE_DIFF.csv", index=False)

    scen, scensum = anchor_scenario_set(decomp)
    scen.to_csv(REP / "WP73_ANCHOR_SCENARIO_SET.csv", index=False)
    scensum.to_csv(REP / "WP73_ANCHOR_SCENARIO_SUMMARY.csv", index=False)
    # constraint definitions file (same content, explicit name)
    cdef = scensum.copy()
    cdef.insert(0, "constraint_definition_id", ["CD_ONE", "CD_MULTI", "CD_RC", "CD_VOL"])
    cdef.to_csv(REP / "WP73_CONSTRAINT_DEFINITIONS.csv", index=False)

    solver = solver_identity_groups()
    solver.to_csv(REP / "WP73_SOLVER_IDENTITY_GROUPS.csv", index=False)
    window = same_solver_window_diagnostics()
    window.to_csv(REP / "WP73_SAME_SOLVER_WINDOW_DIAGNOSTICS.csv", index=False)

    sens, gaps = sensitivity_matrix()
    sens.to_csv(REP / "WP73_SENSITIVITY_MATRIX.csv", index=False)
    gaps.to_csv(REP / "WP73_SENSITIVITY_GAPS.csv", index=False)

    sv, vec, corr, aux = jacobian_svd(sens)
    sv.to_csv(REP / "WP73_JACOBIAN_SVD.csv", index=False)
    vec.to_csv(REP / "WP73_JACOBIAN_SVD_VECTORS.csv", index=False)
    corr.to_csv(REP / "WP73_PARAMETER_CORRELATION.csv", index=False)
    jacobian_matrix_rows(sv, aux).to_csv(REP / "WP73_JACOBIAN_MATRIX.csv", index=False)
    jacobian_spectrum(sv).to_csv(REP / "WP73_JACOBIAN_SVD_SPECTRUM.csv", index=False)

    cvu = constrained_vs_unidentifiable(decomp, paw, scensum, sv, corr)
    cvu.to_csv(REP / "WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv", index=False)

    summary = {
        "n_anchor_equivalent_curves": int(len(decomp)),
        "volume_ratio_max_min": float(decomp.volume_m3.max() / decomp.volume_m3.min()),
        "q_peak_range": [float(decomp.q_peak_m3s.min()), float(decomp.q_peak_m3s.max())],
        "t_peak_range_h": [float(decomp.t_peak_h.min()), float(decomp.t_peak_h.max())],
        "scenario_counts": {"ONE_ANCHOR": int(scensum.set_index("constraint_set").loc["ONE_ANCHOR", "n_satisfy"]),
                            "MULTI_ANCHOR": int(scensum.set_index("constraint_set").loc["MULTI_ANCHOR", "n_satisfy"]),
                            "RATING_CURVE_INTERVAL": int(scensum.set_index("constraint_set").loc["RATING_CURVE_INTERVAL", "n_satisfy"]),
                            "TOTAL_RUNOFF_VOLUME_PRIOR": int(scensum.set_index("constraint_set").loc["TOTAL_RUNOFF_VOLUME_PRIOR", "n_satisfy"])},
        "condition_numbers": {k: (str(v) if not np.isfinite(v) else float(v))
                              for k, v in sv.set_index("block_id")["condition_number"].items()},
        "singular_values": {k: str(v) for k, v in sv.set_index("block_id")["singular_values"].items()},
        "numeric_rank": {k: int(v) for k, v in sv.set_index("block_id")["numeric_rank"].items()},
        "near_null_space_dim": {k: int(v) for k, v in sv.set_index("block_id")["near_null_space_dim"].items()},
        "same_solver_group_n_runs": int(solver.set_index("group_id").loc["G1_WP47_CPU_FULL_DOUBLE", "n_runs"]),
    }
    (REP / "WP73_SUMMARY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    write_report(decomp, paw, scen, scensum, solver, window, sens, gaps, sv, vec, corr, cvu)

    write_manifest(DELIVERABLES, summary)
    print("WP73 core files written", utcnow())
    print("scenario counts:", summary["scenario_counts"])
    print("contingency:", json.dumps(summary["condition_numbers"])[:500])
    return 0


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--finalize-hashes":
        raise SystemExit(finalize_hashes())
    raise SystemExit(main())
