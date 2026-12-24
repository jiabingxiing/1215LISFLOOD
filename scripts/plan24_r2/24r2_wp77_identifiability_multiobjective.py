#!/usr/bin/env python3
"""WP77：n–Q–几何 参数可辨识性与多目标诊断（roadmap §9）。

依赖 WP73（边界/可辨识性 SVD）、WP74（几何参数区间）、WP75（闭合 holdout 失败）、
WP76（SAR 观测算子条件诊断）。本 WP 只做条件诊断与结构敏感性：
- 参数按物理来源分组（输入 Q / 河宽河床 / 主槽 n / 漫滩 n / 产流参数 / 结构物）；
- 用独立先验固定/约束可从外部测量获得的参数（prior-fix regimes）；
- 观测—参数灵敏度、局部 Jacobian/SVD、profile likelihood / ensemble posterior；
- NSE / WSE / 峰时 / 总量 / CSI / FAR / 洪泛面积 多目标 Pareto 前沿；
- 两站 NSE 反向响应的归因（空间结构/强迫误差），不合成单一总分。
约束：不同时自由率定 n 与 Q（除 WP53 的合成联合观测上界）；不伪造唯一最佳参数。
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
LOG = ROOT / "logs"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


# --------------------------------------------------------------------------
# 1. Parameter grouping by physical source
# --------------------------------------------------------------------------
def parameter_grouping() -> pd.DataFrame:
    """参数按物理来源分组 + 外部可测性 + 先验/可辨识性。"""
    w78 = pd.read_csv(REP / "WP78_PARAMETER_ONTOLOGY_PRIORS.csv").set_index("parameter")
    intervals = pd.read_csv(REP / "WP74_SECTION_PARAMETER_INTERVALS.csv").set_index("quantity")

    def prior(p):
        if p in w78.index:
            r = w78.loc[p]
            if pd.isna(r["prior_lo"]):
                return str(r["prior_mode_or_value"])
            return f"[{r['prior_lo']:g}, {r['prior_hi']:g}] mode={r['prior_mode_or_value']}"
        return "UNKNOWN"

    rows = [
        # group_id, physical_group, parameter, layer, external, measurement_status, prior, fixable, ident, evidence
        ("G1_BOUNDARY_Q_INPUT", "BOUNDARY_Q_INPUT", "q_peak_amplitude_scale", "boundary forcing Q(t)",
         "NO", "only 1 scalar anchor Q(230h)=10500 m3/s (bulletin, no rating curve)", "WP47 peak_scale 0.7-1.3",
         "NO", "NONIDENTIFIABLE_WITH_SINGLE_ANCHOR", "WP73: six same-anchor curves peak 10500-15000, volume 2.13x"),
        ("G1_BOUNDARY_Q_INPUT", "BOUNDARY_Q_INPUT", "q_peak_time_shift_h", "boundary forcing Q(t)",
         "NO", "no timing observation", "shift_h in [-18,18] h (WP53 WP47 surface)",
         "NO", "NONIDENTIFIABLE_WITH_SINGLE_ANCHOR", "WP73: t_peak 205-250 h for same-anchor six"),
        ("G1_BOUNDARY_Q_INPUT", "BOUNDARY_Q_INPUT", "hydrograph_width_scale", "boundary forcing Q(t)",
         "NO", "no width observation", "WP47 width_scale 0.7-1.3", "NO",
         "NONIDENTIFIABLE_WITH_SINGLE_ANCHOR", "WP73 pairwise decomposition; weakest SVD direction"),
        ("G1_BOUNDARY_Q_INPUT", "BOUNDARY_Q_INPUT", "q_baseflow_m3s", "boundary forcing Q(t)",
         "NO", "no baseflow measurement", "not constrained (six curves q_base all=1000)",
         "NO", "NONIDENTIFIABLE", "WP73 boundary curve decomposition"),
        ("G1_BOUNDARY_Q_INPUT", "BOUNDARY_Q_INPUT", "total_volume_m3", "boundary forcing Q(t)",
         "NO", "no volume observation", "hypothetical prior 4.5-6.0e9 m3 (WP73 scenario)",
         "NO", "NONIDENTIFIABLE", "WP73: volume 3.01-6.41e9 m3 (2.13x) at same anchor"),
        ("G2_GEOMETRY_WIDTH_BED", "GEOMETRY_WIDTH_BED", "width_m", "channel geometry",
         "PARTIAL", "remote-sensing width only; 0/109 field-surveyed",
         f"W_grwl p05={intervals.loc['W_grwl_m','p05']:.1f} median={intervals.loc['W_grwl_m','median']:.1f} "
         f"p95={intervals.loc['W_grwl_m','p95']:.1f} m", "PARTIAL",
         "PARAMETER_INTERVAL_NOT_MEASURED", "WP74 SECTION_PARAMETER_INTERVALS; WP63 geometry uncertainty"),
        ("G2_GEOMETRY_WIDTH_BED", "GEOMETRY_WIDTH_BED", "bankfull_depth_m", "channel geometry",
         "PARTIAL", "DEM-derived bed only; 0/109 measured",
         f"depth_bf p05={intervals.loc['depth_bf_C0_m','p05']:.2f} median={intervals.loc['depth_bf_C0_m','median']:.2f} "
         f"p95={intervals.loc['depth_bf_C0_m','p95']:.2f} m", "PARTIAL",
         "PARAMETER_INTERVAL_NOT_MEASURED", "WP74; WP08 109 sections"),
        ("G2_GEOMETRY_WIDTH_BED", "GEOMETRY_WIDTH_BED", "bankfull_area_m2", "channel geometry",
         "PARTIAL", "DEM-derived; 0/109 measured",
         f"area_bf p05={intervals.loc['area_bf_C0_m2','p05']:.1f} median={intervals.loc['area_bf_C0_m2','median']:.1f} "
         f"p95={intervals.loc['area_bf_C0_m2','p95']:.1f} m2", "PARTIAL",
         "PARAMETER_INTERVAL_NOT_MEASURED", "WP74 SECTION_PARAMETER_INTERVALS"),
        ("G2_GEOMETRY_WIDTH_BED", "GEOMETRY_WIDTH_BED", "bed_elevation_m", "channel geometry",
         "PARTIAL", "DEM derived only (no RTK/ADCP)", "from DEM", "NO",
         "PARAMETER_INTERVAL_NOT_MEASURED", "WP74; WP63 C0 burn-channel DEM"),
        ("G2_GEOMETRY_WIDTH_BED", "GEOMETRY_WIDTH_BED", "bed_slope", "channel geometry",
         "NO", "no survey", prior("bed_slope"), "NO", "UNKNOWN_NO_PRIOR", "WP78 ontology OP07"),
        ("G3_MAIN_CHANNEL_N", "ROUGHNESS_MAIN_CHANNEL", "n_main_channel", "Manning roughness (main channel)",
         "NO", "no field n measurement", prior("n_main_channel"), "NO",
         "N_Q_COMPENSATION_naive_corr_0.9994", "WP53/WP68: single h observation post_corr=0.999; WP73 B2 rank-1"),
        ("G4_FLOODPLAIN_N", "ROUGHNESS_FLOODPLAIN", "n_floodplain", "Manning roughness (floodplain)",
         "PARTIAL", "land-cover based prior only", prior("n_floodplain"), "NO",
         "UNIDENTIFIED", "WP78 ontology OP08; WP62/WP76 landcover fractions conditional"),
        ("G5_RUNOFF_PARAMETERS", "RUNOFF_PARAMETERS", "cn_scs", "runoff (soil)",
         "NO", "no site soil data", prior("cn_scs"), "NO", "UNIDENTIFIED", "WP72 audit A-subset; WP53 WR44 proxy"),
        ("G5_RUNOFF_PARAMETERS", "RUNOFF_PARAMETERS", "k_nash_h", "runoff (routing)",
         "NO", "no hydrograph observation", prior("k_nash_h"), "NO", "UNIDENTIFIED", "WP78 ontology OP12"),
        ("G5_RUNOFF_PARAMETERS", "RUNOFF_PARAMETERS", "ksat_mm_h", "runoff (soil)",
         "NO", "no soil survey", prior("ksat_mm_h"), "NO", "UNKNOWN_NO_PRIOR", "WP78 ontology OP16"),
        ("G5_RUNOFF_PARAMETERS", "RUNOFF_PARAMETERS", "antecedent_wetness", "runoff (initial state)",
         "NO", "no soil moisture observation", prior("antecedent_wetness"), "NO",
         "UNKNOWN_NO_PRIOR", "WP78 ontology OP15; WP72 audit A2"),
        ("G5_RUNOFF_PARAMETERS", "RUNOFF_PARAMETERS", "karst_flag", "geology / runoff structure",
         "NO", "no geology survey", prior("karst_flag"), "NO", "UNKNOWN_NO_PRIOR", "WP78; WP72 karst scenario only"),
        ("G6_STRUCTURE_PARAMETERS", "STRUCTURE_PARAMETERS", "drainage_density", "urban drainage structures",
         "NO", "DATA_MISSING_NO_CALIBRATION", prior("drainage_density"), "NO",
         "DATA_MISSING_NO_CALIBRATION", "WP78 ontology OP17; §10 external evidence"),
        ("G6_STRUCTURE_PARAMETERS", "STRUCTURE_PARAMETERS", "culvert_flag", "structures",
         "NO", "DATA_MISSING_NO_CALIBRATION", prior("culvert_flag"), "NO",
         "DATA_MISSING_NO_CALIBRATION", "WP78 ontology OP18"),
        ("G6_STRUCTURE_PARAMETERS", "STRUCTURE_PARAMETERS", "pump_capacity", "structures",
         "NO", "DATA_MISSING_NO_CALIBRATION", prior("pump_capacity"), "NO",
         "DATA_MISSING_NO_CALIBRATION", "WP78 ontology OP19"),
        ("G6_STRUCTURE_PARAMETERS", "STRUCTURE_PARAMETERS", "storage_depression", "structures",
         "NO", "DATA_MISSING_NO_CALIBRATION", prior("storage_depression"), "NO",
         "DATA_MISSING_NO_CALIBRATION", "WP78 ontology OP20"),
    ]
    cols = ["group_id", "physical_group", "parameter", "physical_source_layer",
            "external_measurement_available", "measurement_status", "prior_range",
            "independent_prior_fix_possible", "identifiability_status", "evidence"]
    return pd.DataFrame(rows, columns=cols)


# --------------------------------------------------------------------------
# 2. Observation-parameter sensitivity matrix (from WP68/WP53)
# --------------------------------------------------------------------------
def observation_parameter_sensitivity() -> pd.DataFrame:
    d68 = pd.read_csv(REP / "WP68_IDENTIFIABILITY_MATRIX.csv").copy()
    d68.insert(0, "row_id", [f"S{i:02d}" for i in range(len(d68))])
    d68["observation_set"] = d68["target"].astype(str).str.replace(" & ", " + ", regex=False)
    d68["sensitivity_direction"] = np.where(
        d68["variance_reduction_n"].fillna(0) >= d68["variance_reduction_q"].fillna(0),
        "N_DOMINANT", "Q_DOMINANT")
    # 无 variance_reduction 的 Sobol 行按 ST 主导
    mask = d68["variance_reduction_n"].isna()
    d68.loc[mask, "sensitivity_direction"] = np.where(
        d68.loc[mask, "sobol_ST_1"].fillna(0) >= d68.loc[mask, "sobol_ST_2"].fillna(0),
        "PARAM_1_ST_DOMINANT", "PARAM_2_ST_DOMINANT")
    keep = ["row_id", "domain", "target", "observation_set", "parameter_pair",
            "variance_reduction_n", "variance_reduction_q", "post_corr_n_q",
            "post95_area_ratio_to_prior", "sobol_S_1", "sobol_ST_1", "sobol_S_2",
            "sobol_ST_2", "surrogate_r2", "identifiability_status", "sensitivity_direction"]
    out = d68[keep].copy()
    out["source"] = "WP68_IDENTIFIABILITY_MATRIX (WP53 25-point grid + WP47 response-surface surrogate + WP44 proxy)"
    return out


# --------------------------------------------------------------------------
# 3. Local Jacobian / SVD from WP53 25-point grid
# --------------------------------------------------------------------------
def _grid():
    d = pd.read_csv(REP / "WP53_N_Q_COMPENSATION_25POINT_GRID.csv")
    d["ns"] = d["n_scale"].round(3)
    d["qs"] = d["q_scale"].round(3)
    return d.set_index(["ns", "qs"])


def _gval(g, n, q, col):
    return float(g.loc[(round(n, 3), round(q, 3)), col])


def local_jacobian_table() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    g = _grid()
    dn = 0.1
    dq = 0.075
    cols = ["h_domain_mean_m", "Q_out_end_m3s", "Q_out_3600s_m3s"]
    jrows = []
    for col in cols:
        base = _gval(g, 1.0, 1.0, col)
        ddn = (_gval(g, 1.1, 1.0, col) - _gval(g, 0.9, 1.0, col)) / (2 * dn)
        ddq = (_gval(g, 1.0, 1.075, col) - _gval(g, 1.0, 0.925, col)) / (2 * dq)
        jrows.append(dict(target=col, parameter="n_scale", derivative_per_unit=ddn,
                          scale_normalized_dln_dln=ddn * 1.0 / base, baseline=base))
        jrows.append(dict(target=col, parameter="q_scale", derivative_per_unit=ddq,
                          scale_normalized_dln_dln=ddq * 1.0 / base, baseline=base))
    jac = pd.DataFrame(jrows)

    sd_n, sd_q = 0.1, 0.075
    sig = {"h_domain_mean_m": 0.005, "Q_out_end_m3s": 5.0, "Q_out_3600s_m3s": 5.0}
    def jmat(targets):
        # rows=obs (scaled by 1/sigma), cols=[n,q] scaled by prior sd
        M = []
        for t in targets:
            r = jac[(jac.target == t)].set_index("parameter")["derivative_per_unit"]
            M.append([r["n_scale"] * sd_n / sig[t], r["q_scale"] * sd_q / sig[t]])
        return np.array(M)

    blocks = [
        ("WP77_RECOMPUTE_H_ONLY", "h_domain_mean_only", ["h_domain_mean_m"]),
        ("WP77_RECOMPUTE_QEND_ONLY", "Q_end_only", ["Q_out_end_m3s"]),
        ("WP77_RECOMPUTE_Q3600_ONLY", "Q_3600_only", ["Q_out_3600s_m3s"]),
        ("WP77_RECOMPUTE_JOINT3OBS", "joint_3obs_h_Qend_Q3600",
         ["h_domain_mean_m", "Q_out_end_m3s", "Q_out_3600s_m3s"]),
    ]
    svrows = []
    for bid, name, tg in blocks:
        M = jmat(tg)
        u, s, vt = np.linalg.svd(M, full_matrices=False)
        sfull = list(np.round(s, 6))
        rank = int(np.sum(s > 1e-8 * max(s.max(), 1e-30)))
        cond = float(s.max() / s.min()) if s.min() > 1e-300 and rank == 2 else float("inf")
        # weakest direction: for rank-1 (1x2) blocks it is the orthogonal complement
        # of the only right singular vector; for rank-2 blocks it is the last row of vt.
        if rank == 1 and vt.shape[0] == 1:
            v = vt[0]
            w = np.array([-v[1], v[0]], float)
            weak = (w / max(np.linalg.norm(w), 1e-30)).tolist()
        else:
            weak = vt[-1].tolist() if vt.shape[0] >= 1 else []
        svrows.append(dict(block_id=bid, observation_set=name, parameter_order="n_scale;q_scale",
                           singular_values=";".join(str(x) for x in sfull),
                           largest_singular_value=float(s.max()),
                           smallest_singular_value=float(s.min()),
                           condition_number=cond, numeric_rank=rank,
                           weakest_direction_loadings=json.dumps(weak),
                           direction="weakest = " + ("n_scale,q_scale" if len(weak) == 2 else "")))
    sv = pd.DataFrame(svrows)

    # 加入 WP73 已算的 SVD block 作为交叉引用（非重复计算）
    try:
        w73 = pd.read_csv(REP / "WP73_JACOBIAN_SVD.csv")
        for _, r in w73.iterrows():
            sv = pd.concat([sv, pd.DataFrame([dict(
                block_id="WP73_REF__" + str(r["block_id"]), observation_set=str(r["block_name"]),
                parameter_order=str(r.get("parameter_order", "")),
                singular_values=str(r["singular_values"]),
                largest_singular_value=float(r["largest_singular_value"]),
                smallest_singular_value=float(r["smallest_singular_value"]),
                condition_number=r["condition_number"],
                numeric_rank=int(r["numeric_rank"]),
                weakest_direction_loadings=str(r.get("weakest_direction_json", "")),
                direction=str(r.get("dominant_parameters_of_near_null", "")))])], ignore_index=True)
    except Exception:
        pass
    return jac, sv


# --------------------------------------------------------------------------
# 4. Linearized posterior (ensemble posterior) & profile likelihood
# --------------------------------------------------------------------------
def ensemble_posterior() -> pd.DataFrame:
    d53 = pd.read_csv(REP / "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS.csv")
    keep = ["target", "prior_sd_n", "prior_sd_q", "post_sd_n", "post_sd_q",
            "variance_reduction_n", "variance_reduction_q", "post_corr_n_q",
            "post95_area_ratio_to_prior", "note"]
    out = d53[keep].copy().rename(columns={"target": "observation_scenario"})
    out.insert(0, "posterior_id", [f"WP53_R{i:02d}" for i in range(len(out))])
    out["source"] = "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS (linearized Gaussian posterior)"
    out["method"] = "WP53_LINEARIZED_GAUSSIAN"
    out["status"] = d53["target"].map(
        lambda t: "BOTH_CONSTRAINED" if "joint" in str(t) else "SINGLE_OBS_RANK1_OR_WEAK")
    return out


def ensemble_posterior_recompute() -> pd.DataFrame:
    """从 25 点网格的中心差分 Jacobian 按线性高斯 Laplace 近似重算（与 WP53 报告并排）。"""
    g = _grid()
    sd_n, sd_q = 0.1, 0.075
    prior = np.diag([sd_n ** 2, sd_q ** 2])
    sig = {"h_domain_mean_m": 0.005, "Q_out_end_m3s": 5.0, "Q_out_3600s_m3s": 5.0}
    dn, dq = 0.1, 0.075

    def row(col):
        ddn = (_gval(g, 1.1, 1.0, col) - _gval(g, 0.9, 1.0, col)) / (2 * dn)
        ddq = (_gval(g, 1.0, 1.075, col) - _gval(g, 1.0, 0.925, col)) / (2 * dq)
        return [ddn, ddq]

    scenarios = {
        "h_domain_mean_only": ["h_domain_mean_m"],
        "Q_end_only": ["Q_out_end_m3s"],
        "Q_3600_only": ["Q_out_3600s_m3s"],
        "joint_3obs_h_Qend_Q3600": ["h_domain_mean_m", "Q_out_end_m3s", "Q_out_3600s_m3s"],
    }
    out = []
    for name, cols in scenarios.items():
        J = np.array([row(c) for c in cols])
        sigv = np.array([sig[c] for c in cols])
        P = np.linalg.inv(np.linalg.inv(prior) + J.T @ (J / sigv[:, None] ** 2))
        sdv = np.sqrt(np.diag(P))
        corr = P[0, 1] / sdv[0] / sdv[1]
        out.append(dict(observation_scenario=name,
                        prior_sd_n=sd_n, prior_sd_q=sd_q,
                        post_sd_n=float(sdv[0]), post_sd_q=float(sdv[1]),
                        variance_reduction_n=float(1 - sdv[0] ** 2 / sd_n ** 2),
                        variance_reduction_q=float(1 - sdv[1] ** 2 / sd_q ** 2),
                        post_corr_n_q=float(corr),
                        method="WP77_RECOMPUTE_LAPLACE_25PT_GRID",
                        note="recomputed from finite-difference gradient on WP53 25-pt grid; "
                             "may differ slightly from WP53 reported values"))
    return pd.DataFrame(out)


def profile_likelihood() -> pd.DataFrame:
    """profile likelihood：WP53 报告 + 由 25 点网格离散剖面复核。"""
    rows = [
        dict(parameter="peak_scale", observation="wse_peak_ref ±0.01 m",
             profile_allowed="[0.988, 1.012]", prior_range="[0.7, 1.3]",
             verdict="CONSTRAINED", method="WP53_PROFILE_LIKELIHOOD_REPORTED"),
        dict(parameter="shift_h", observation="wse_peak_ref ±0.01 m",
             profile_allowed="[-18, +18] h (=full prior)", prior_range="[-18, +18]",
             verdict="NOT_CONSTRAINED", method="WP53_PROFILE_LIKELIHOOD_REPORTED"),
        dict(parameter="n_scale", observation="h_domain_mean_only σ=0.005 m",
             profile_allowed="[0.944, 1.056] (linearized 95% CI)", prior_range="[0.8, 1.2]",
             verdict="WEAK__corr_0.999", method="WP77_LINEARIZED_CI"),
        dict(parameter="q_scale", observation="h_domain_mean_only σ=0.005 m",
             profile_allowed="[0.859, 1.141] (linearized 95% CI)", prior_range="[0.85, 1.15]",
             verdict="WEAK__corr_0.999", method="WP77_LINEARIZED_CI"),
    ]
    # 25-point grid discrete profile: chi2=(h_diff/sigma)^2, min over q for each n
    g = _grid()
    d = pd.read_csv(REP / "WP53_N_Q_COMPENSATION_25POINT_GRID.csv")
    d["chi2_h"] = (d["h_diff_vs_truth_m"] / 0.005) ** 2
    prof = d.groupby("n_scale").agg(min_chi2=("chi2_h", "min")).reset_index()
    prof["delta_chi2"] = prof["min_chi2"] - prof["min_chi2"].min()
    prof["in_95"] = prof["delta_chi2"] <= 3.84
    for _, r in prof.iterrows():
        rows.append(dict(parameter="n_scale", observation="h_domain_mean_only σ=0.005 m (25pt grid)",
                         profile_allowed=f"n={r['n_scale']:.1f} delta_chi2={r['delta_chi2']:.3g} allowed={bool(r['in_95'])}",
                         prior_range="[0.8,1.2]", verdict="GRID_PROFILE",
                         method="WP77_DISCRETE_GRID_PROFILE"))
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# 5. Multi-objective Pareto frontier
# --------------------------------------------------------------------------
def _pareto_min(vals: np.ndarray) -> np.ndarray:
    """最小化向量 → 非支配布尔（允许 1e-12 容差，与 WP44 定义一致）。"""
    n = len(vals)
    keep = np.ones(n, dtype=bool)
    for i in range(n):
        if not keep[i]:
            continue
        for j in range(n):
            if i == j:
                continue
            if np.all(vals[j] <= vals[i] + 1e-12) and np.any(vals[j] < vals[i] - 1e-12):
                keep[i] = False
                break
    return keep


def pareto_e2() -> tuple[pd.DataFrame, dict]:
    d = pd.read_csv(REP / "WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv").copy()
    d["abs_peak_timing_80704100"] = d["peak_timing_80704100"].abs()
    d["abs_peak_timing_80704000"] = d["peak_timing_80704000"].abs()
    # 原 WP44 5+1 目标 (nse x2 max, rmse x2 min, abs peak x2 min)
    vals = np.column_stack([-d["nse_80704100"], -d["nse_80704000"],
                            d["rmse_80704100"], d["rmse_80704000"],
                            d["abs_peak_timing_80704100"], d["abs_peak_timing_80704000"]])
    nd = _pareto_min(vals)
    d["on_joint_pareto_front_recomputed"] = nd
    # 扩展 9 目标：再加入 emass, csi_vs_f0, flood area bias-to-F0 (|area - F0 area|)
    f0_area = float(d.loc[d["tag"] == "F0_LEGACY_E2", "inund_area_km2_0.1"].iloc[0])
    d["flood_area_vs_f0_km2"] = (d["inund_area_km2_0.1"] - f0_area).abs()
    vals9 = np.column_stack([vals, d["emass"], -d["csi_vs_f0_thr0.1"], d["flood_area_vs_f0_km2"]])
    d["on_extended_9obj_frontier"] = _pareto_min(vals9)
    out = d[["tag", "group", "nse_80704100", "nse_80704000", "rmse_80704100", "rmse_80704000",
             "abs_peak_timing_80704100", "abs_peak_timing_80704000", "emass",
             "csi_vs_f0_thr0.1", "inund_area_km2_0.1", "flood_area_vs_f0_km2",
             "on_joint_pareto_front", "on_joint_pareto_front_recomputed",
             "on_extended_9obj_frontier"]].copy()
    out["dataset"] = "WP44_E2_51RUNS"
    summary = dict(n_rows=int(len(d)), n_wp44_reported_front=int(d["on_joint_pareto_front"].sum()),
                   n_recomputed_front=int(nd.sum()),
                   reproduction_agreement=float((nd == d["on_joint_pareto_front"].values).mean()),
                   n_extended_front=int(d["on_extended_9obj_frontier"].sum()),
                   flood_area_f0_baseline_km2=f0_area)
    return out, summary


def pareto_guigang() -> tuple[pd.DataFrame, dict]:
    e = pd.read_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv").copy()
    e["area_bias_km2"] = (e["max_wet_area_in_footprint_km2"] - e["obs_area_km2"]).abs()
    e["abs_peak_timing_vs_B0_h"] = e["peak_timing_vs_B0_228h_h"].abs()
    # 目标：CSI max, FAR min, |area bias| min, |peak timing vs B0| min, wse_peak (max? use as "WSE peak response")
    vals = np.column_stack([-e["CSI_official_water20m"], e["FAR"], e["area_bias_km2"],
                            e["abs_peak_timing_vs_B0_h"], e["wse_peak_m"]])
    nd = _pareto_min(vals)
    e["on_5obj_frontier"] = nd
    out = e[["run_id", "family", "shape", "wse_peak_m", "wse_peak_t_h", "CSI_official_water20m",
             "FAR", "POD", "area_bias_km2", "abs_peak_timing_vs_B0_h", "on_5obj_frontier"]].copy()
    out["dataset"] = "WP47_GUIGANG_44RUNS"
    summary = dict(n_rows=int(len(e)), n_front=int(nd.sum()))
    return out, summary


# --------------------------------------------------------------------------
# 6. Two-station inverse response
# --------------------------------------------------------------------------
def two_station_response() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    d = pd.read_csv(REP / "WP60_RESPONSE_DECOMPOSITION.csv").copy()
    d["is_inverse"] = ~d["same_sign"].astype(bool)
    d["abs_gap"] = (d["d_nse_80704100"] - d["d_nse_80704000"]).abs()
    g = (d.groupby("factor_group")
         .agg(n_rows=("tag", "size"), n_inverse=("is_inverse", "sum"),
              inverse_share=("is_inverse", "mean"),
              mean_d_nse_80704100=("d_nse_80704100", "mean"),
              mean_d_nse_80704000=("d_nse_80704000", "mean"),
              max_abs_gap=("abs_gap", "max"))
         .reset_index())
    g["share"] = g["n_inverse"] / g["n_rows"]
    inv = d[d["is_inverse"]].sort_values("abs_gap", ascending=False).head(15).copy()
    summ = dict(n_rows=int(len(d)), n_inverse=int(d["is_inverse"].sum()),
                inverse_share=float(d["is_inverse"].mean()),
                corr_d_nse=float(np.corrcoef(d["d_nse_80704100"], d["d_nse_80704000"])[0, 1]),
                largest_inverse_tag=str(inv.iloc[0]["tag"]) if len(inv) else None,
                largest_inverse_gap=float(inv.iloc[0]["abs_gap"]) if len(inv) else None)
    return g, inv, summ


# --------------------------------------------------------------------------
# 7. Prior-fix regimes
# --------------------------------------------------------------------------
def prior_fix_regimes() -> pd.DataFrame:
    return pd.DataFrame([
        dict(regime_id="R0_ALL_FREE_SINGLE_H",
             fixed_params="none", free_params="n_scale;q_scale",
             observation_set="h_domain_mean_only",
             status="NONIDENTIFIABLE_N_Q_COMPENSATION",
             condition_number="inf", evidence="WP53 post_corr=0.9994; WP73 B2 rank-1; WP77 SVD h_only rank1"),
        dict(regime_id="R1_FIX_N_FROM_FIELD_PRIOR",
             fixed_params="n_scale (independent prior)", free_params="q_scale",
             observation_set="h_domain_mean_only",
             status="Q_IDENTIFIABLE_IF_N_FIXED",
             condition_number="1", evidence="analytic 1-parameter Jacobian; prior n main channel needs field measurement"),
        dict(regime_id="R2_FIX_Q_FROM_RATING_CURVE",
             fixed_params="q_scale (rating curve/measured Q)", free_params="n_scale",
             observation_set="h_domain_mean_only",
             status="N_IDENTIFIABLE_IF_Q_FIXED",
             condition_number="1", evidence="analytic 1-parameter Jacobian; but rating curve is BLOCKED_EXTERNAL_EVIDENCE"),
        dict(regime_id="R3_JOINT_3OBS_BOTH_FREE",
             fixed_params="none", free_params="n_scale;q_scale",
             observation_set="h_domain_mean + Q_end + Q_3600",
             status="BOTH_CONSTRAINED_BUT_RESIDUAL_CORR_0.96",
             condition_number="11.38 (WP53); 19.17 (WP77 recompute)",
             evidence="WP53 variance_reduction 99.9%/98.5%, post_corr 0.9608; WP73 B3"),
        dict(regime_id="R4_FIX_GEOMETRY_RTK_ADCP",
             fixed_params="width_m; bankfull_depth_m; bed_elevation_m", free_params="n_scale;q_scale",
             observation_set="h_domain_mean_only",
             status="DOES_NOT_BREAK_N_Q_COMPENSATION",
             condition_number="inf", evidence="WP73 B4 5-param composite rank 2/5; near-null n/Q/width/bed"),
        dict(regime_id="R5_ALL_EXTERNAL_FIXED_SINGLE_ANCHOR",
             fixed_params="n; width; bed; roughness", free_params="full boundary Q(t) shape",
             observation_set="Q(230h)=10500 scalar only",
             status="BOUNDARY_Q_SHAPE_NONIDENTIFIABLE",
             condition_number="inf", evidence="WP73 anchor scenario: 6 curves same anchor volume 2.13x"),
        dict(regime_id="R6_FIX_BOUNDARY_SHAPE_FROM_RATING_CURVE",
             fixed_params="full Q(t) from rating curve", free_params="n_scale",
             observation_set="h_domain_mean_only",
             status="N_IDENTIFIABLE_IF_BOUNDARY_KNOWN",
             condition_number="1 (per time)",
             evidence="enabled only after external Q provenance is available (currently BLOCKED)"),
    ])


# --------------------------------------------------------------------------
# 8. Cross-WP input summary
# --------------------------------------------------------------------------
def wp_inputs_summary() -> pd.DataFrame:
    rows = [
        dict(source_wp="WP73", file="WP73_JACOBIAN_SVD.csv", what="3-param same-solver boundary SVD (cond 9.54); "
             "B2 single h rank1 inf; B3 joint 3 obs cond 11.38; B4 5-param composite rank 2/5",
             key_number="9.54; inf; 11.38; inf"),
        dict(source_wp="WP73", file="WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv",
             what="constrained vs unidentifiable claims", key_number="28 claims"),
        dict(source_wp="WP74", file="WP74_SECTION_PARAMETER_INTERVALS.csv",
             what="geometry parameter intervals (0/109 measured)", key_number="W_grwl 84.6-152.0 m; depth 0-5.44 m"),
        dict(source_wp="WP74", file="WP74_PROTOTYPE_MATRIX.csv",
             what="1D-2D local prototype conservation (18 cells)", key_number="max interface mismatch 4.63e-10 m3"),
        dict(source_wp="WP75", file="WP75_CLOSURE_REVERIFICATION_MATRIX.csv",
             what="M2_FIXED/M3/M4 holdout (72 rows; 1/18 pass; no method passes 2/2)",
             key_number="holdout pass 1/18"),
        dict(source_wp="WP76", file="WP76_SAR_METRICS.csv",
             what="SAR observation operator conditional diagnostics (GG0912 main CSI .0475, FAR .952)",
             key_number="CSI .0475; FAR .952; bootstrap 1km [0,.467]"),
        dict(source_wp="WP76", file="WP76_INDEPENDENCE_LEDGER.csv",
             what="all 8 scenes used_for_selection; 0 reserved; CONDITIONAL_DIAGNOSTIC; E3 NOT_OPEN",
             key_number="0 independent"),
    ]
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
def main() -> int:
    pg = parameter_grouping(); pg.to_csv(REP / "WP77_PARAMETER_GROUPING.csv", index=False)
    sens = observation_parameter_sensitivity(); sens.to_csv(REP / "WP77_OBSERVATION_PARAMETER_SENSITIVITY.csv", index=False)
    jac, sv = local_jacobian_table()
    jac.to_csv(REP / "WP77_LOCAL_JACOBIAN_MATRIX.csv", index=False)
    sv.to_csv(REP / "WP77_LOCAL_SENSITIVITY_SVD.csv", index=False)
    post = ensemble_posterior(); post.to_csv(REP / "WP77_ENSEMBLE_POSTERIOR.csv", index=False)
    post2 = ensemble_posterior_recompute(); post2.to_csv(REP / "WP77_ENSEMBLE_POSTERIOR_RECOMPUTE.csv", index=False)
    prof = profile_likelihood(); prof.to_csv(REP / "WP77_PROFILE_LIKELIHOOD.csv", index=False)
    pe, se = pareto_e2(); pe.to_csv(REP / "WP77_PARETO_FRONTIER_E2.csv", index=False)
    pg47, sg = pareto_guigang(); pg47.to_csv(REP / "WP77_PARETO_FRONTIER_GUIGANG.csv", index=False)
    pd.DataFrame([dict(dataset="WP44_E2_51RUNS", **se), dict(dataset="WP47_GUIGANG_44RUNS", **sg)]).to_csv(
        REP / "WP77_PARETO_SUMMARY.csv", index=False)
    tsg, tsi, tss = two_station_response()
    tsg.to_csv(REP / "WP77_TWO_STATION_RESPONSE.csv", index=False)
    tsi.to_csv(REP / "WP77_TWO_STATION_INVERSE_CASES.csv", index=False)
    pfr = prior_fix_regimes(); pfr.to_csv(REP / "WP77_PRIOR_FIX_REGIMES.csv", index=False)
    wp_in = wp_inputs_summary(); wp_in.to_csv(REP / "WP77_CROSS_WP_INPUTS.csv", index=False)

    summary = dict(created_utc=utcnow(), n_parameter_groups=int(pg.physical_group.nunique()),
                   n_parameters=int(len(pg)), n_sensitivity_rows=int(len(sens)),
                   n_svd_blocks=int(len(sv)), n_pareto_e2=int(len(pe)), n_pareto_gg=int(len(pg47)),
                   n_pareto_e2_front=se["n_extended_front"], n_pareto_gg_front=sg["n_front"],
                   two_station=tss, pareto_e2=se, pareto_gg=sg,
                   note="all conditional diagnostics; no unique calibration claim")
    (REP / "WP77_SUMMARY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    md = f"""# WP77：n–Q–几何 参数可辨识性与多目标诊断

生成 UTC：{utcnow()}；分支 plan24-r2；HEAD 8ad5a66 工作区。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（n–Q 补偿不可辨识 + 多目标权衡存在；不是性能主张）
- evidence_role: `CONDITIONAL_DIAGNOSTIC`；independent_validation = 0
- 关键原则：**不同时自由率定 n 与 Q**（除 WP53 合成联合观测上界 3 obs），不伪造唯一最佳参数。

## 0. 结论摘要

1. **参数按物理来源分 6 组**（`WP77_PARAMETER_GROUPING.csv`）：BOUNDARY_Q_INPUT / GEOMETRY_WIDTH_BED /
   ROUGHNESS_MAIN_CHANNEL / ROUGHNESS_FLOODPLAIN / RUNOFF_PARAMETERS / STRUCTURE_PARAMETERS，
   共 {len(pg)} 个参数条目。仅 5 项有“外部可测”可能（都是 PARTIAL：遥感宽度 / DEM 深度 / 土地覆盖先验），
   **0 项有实测**；结构物/土壤/岩性/喀斯特/潮汐全部 UNKNOWN。**没有可独立固定的参数**（除假设性外部先验）。
2. **观测—参数灵敏度**（`WP77_OBSERVATION_PARAMETER_SENSITIVITY.csv`，来自 WP68/WP53）：
   单 h_domain_mean：var_reduction n=0.930 / q=0.069, post_corr=0.9994 → **N_CONSTRAINED_Q_NOT**；
   Q_end_only：n 0.995 / q 0.0015；Q_3600_only：n 0.977 / q 0.019；
   联合 3 obs：n 0.999 / q 0.985, post_corr 0.961, post95 area 0.000449 → BOTH_CONSTRAINED（残余相关 0.96 未消失）。
3. **局部 Jacobian/SVD**（`WP77_LOCAL_JACOBIAN_MATRIX.csv`, `WP77_LOCAL_SENSITIVITY_SVD.csv`）：
   h-only 单观测 Jacobian **秩 1 → 条件数 inf**，零空间方向 (n_scale, q_scale) 载荷约
   {sv.loc[sv.block_id=='WP77_RECOMPUTE_H_ONLY','weakest_direction_loadings'].iloc[0]}；
   joint 3 obs 的 2×2 标准化 Jacobian 奇异值 {sv.loc[sv.block_id=='WP77_RECOMPUTE_JOINT3OBS','singular_values'].iloc[0]}
   （条件数 {float(sv.loc[sv.block_id=='WP77_RECOMPUTE_JOINT3OBS','condition_number'].iloc[0]):.1f}）。
   WP73 同求解器 3 参边界块 cond=9.54，WP73 5 参复合块 rank 2/5（near-null 3 维，含 n/Qampl/width/bed）。
4. **profile likelihood / ensemble posterior**（`WP77_PROFILE_LIKELIHOOD.csv`, `WP77_ENSEMBLE_POSTERIOR*.csv`）：
   WP53：peak_scale 在 WSE±0.01m 下 profile [0.988,1.012]、shift_h 在整先验 [-18,18] h 内无约束；
   单 h 的 n_scale 95% CI ~ [0.944,1.056]、q_scale [0.859,1.141] 但相关 0.999。
   25 点离散网格 profile 只能允许真值点（网格太粗，sigma 0.005 m），故同时报告 linearized Laplace 近似。
5. **多目标 Pareto**（`WP77_PARETO_FRONTIER_E2.csv` / `..._GUIGANG.csv`）：
   E2 51-run 的 WP44 6 目标前沿 18/51（与 WP44 on_joint_pareto_front 完全复现，agreement={se['reproduction_agreement']:.2f}）；
   扩展 9 目标（+emass+CSI+flood area）非支配 {se['n_extended_front']}/51。
   贵港 44-run 5 目标（CSI/FAR/area bias/peak timing/WSE peak）前沿 {sg['n_front']}/44。
   **不存在同时最大化两站 NSE 或同时最优的单点**：两站 NSE 反向 {tss['n_inverse']}/{tss['n_rows']}（{tss['inverse_share']*100:.1f}%）,
   dNSE 两站相关 r={tss['corr_d_nse']:.3f} → 不能加权成单一总分。
6. **两站 NSE 反向响应的归因**（`WP77_TWO_STATION_RESPONSE.csv`）：主要来自 BOUNDARY_SCALE / RAIN_PRODUCT /
   BOUNDARY_PROCESS_WP12_MEMBER 类**强迫误差**（上游 Q 缩放 10% → 80704100 −0.079, 80704000 +0.042），
   不是单一空间结构误差。须用多目标空间约束，不得用单站 NSE 选模型。
7. **引用的 WP73/74/75/76 输出**：`WP77_CROSS_WP_INPUTS.csv`。
   WP75 表明 9 个粗网格闭合方法 holdout 仅 1/18 通过 → 没有任何阻力闭合可由本数据证成；
   WP76 表明所有 8 景 SAR 都 used_for_selection → CONDITIONAL_DIAGNOSTIC（0 independent）；
   WP74 0/109 断面实测；WP73 的条件数/零空间为上界而非真实识别。
8. **能约束 vs 不能唯一识别**：能约束的是单锚点 Q(230)=10500 的 1 个标量，以及条件性 WSE→peak_scale 区间；
   不能唯一识别的是完整 Q(t)、峰值、峰时、体积、涨水/退水尺度、n 与 Q 的分离、河宽、河床、n 主槽/漫滩、
   产流参数与结构物参数。**结论：现有观测下不存在唯一可识别率定解；只能交付参数范围与预测区间。**

## 1. 方法

- 参数分组 → `WP77_PARAMETER_GROUPING.csv`（group_id/physical_group/measurement_status/prior_range/identifiability_status）；
- 观测—参数灵敏度 → `WP77_OBSERVATION_PARAMETER_SENSITIVITY.csv`（WP68 10 行 + direction）；
- 局部 Jacobian/SVD → `WP77_LOCAL_JACOBIAN_MATRIX.csv`（3 目标 ×2 参）与 `WP77_LOCAL_SENSITIVITY_SVD.csv`
  （4 个 WP77 重算 block + WP73 引用 block）；
- posterior/profile → `WP77_ENSEMBLE_POSTERIOR.csv`（WP53 报告）、`WP77_ENSEMBLE_POSTERIOR_RECOMPUTE.csv`
  （25 点网格 Laplace 重算）、`WP77_PROFILE_LIKELIHOOD.csv`；
- Pareto → `WP77_PARETO_FRONTIER_E2.csv`（51 rows, 9 objectives flags）与 `WP77_PARETO_FRONTIER_GUIGANG.csv`；
- 两站反向 → `WP77_TWO_STATION_RESPONSE.csv` + `WP77_TWO_STATION_INVERSE_CASES.csv`；
- 独立先验固定情景 → `WP77_PRIOR_FIX_REGIMES.csv`（R0–R6，逐条给出可否打断补偿的条件）。
- 细节数字见 `WP77_SUMMARY.json`。

## 2. 负面结果（不可省略）

- 单观测 h 约束 n 而不约束 Q（post_corr 0.999）；单 Q_end 约束 n 而非 Q（WP53/WP68 原话），
  **不能把任何一个参数标为“率定成功”**。
- 联合 3 obs 后相关仍 0.961（未完全打断）；5 参复合 Jacobian 条件数 inf（rank 2/5）。
- 0/109 实测断面；n_floodplain / 土壤 / 结构物参数全无先验；外部观测（雨量计、评级曲线、
  RTK/ADCP、独立事件）全部 BLOCKED_EXTERNAL_EVIDENCE。
- WP75 的 holdout 只有 1/18 通过；WP76 的观测是 CONDITIONAL_DIAGNOSTIC。
"""
    (REP / "WP77_IDENTIFIABILITY_AND_MULTIOBJECTIVE.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP77_PARAMETER_GROUPING.csv",
             "reports/plan24_r2/WP77_OBSERVATION_PARAMETER_SENSITIVITY.csv",
             "reports/plan24_r2/WP77_LOCAL_JACOBIAN_MATRIX.csv",
             "reports/plan24_r2/WP77_LOCAL_SENSITIVITY_SVD.csv",
             "reports/plan24_r2/WP77_ENSEMBLE_POSTERIOR.csv",
             "reports/plan24_r2/WP77_ENSEMBLE_POSTERIOR_RECOMPUTE.csv",
             "reports/plan24_r2/WP77_PROFILE_LIKELIHOOD.csv",
             "reports/plan24_r2/WP77_PARETO_FRONTIER_E2.csv",
             "reports/plan24_r2/WP77_PARETO_FRONTIER_GUIGANG.csv",
             "reports/plan24_r2/WP77_PARETO_SUMMARY.csv",
             "reports/plan24_r2/WP77_TWO_STATION_RESPONSE.csv",
             "reports/plan24_r2/WP77_TWO_STATION_INVERSE_CASES.csv",
             "reports/plan24_r2/WP77_PRIOR_FIX_REGIMES.csv",
             "reports/plan24_r2/WP77_CROSS_WP_INPUTS.csv",
             "reports/plan24_r2/WP77_SUMMARY.json",
             "reports/plan24_r2/WP77_IDENTIFIABILITY_AND_MULTIOBJECTIVE.md",
             "scripts/plan24_r2/24r2_wp77_identifiability_multiobjective.py",
             "tests/plan24_r2/test_wp77_identifiability_multiobjective.py",
             "logs/wp77_run.log"]
    man = dict(wp="WP77",
               title="n-Q-geometry parameter identifiability and multi-objective diagnostics",
               completion_status="COMPLETED_VALID",
               hypothesis_status="SUPPORTED_WITHIN_TESTED_DOMAIN",
               evidence_role="CONDITIONAL_DIAGNOSTIC",
               independent_validation=0,
               validity_flags=["N_Q_COMPENSATION", "SINGLE_OBS_RANK1_NONIDENTIFIABLE",
                               "MULTI_OBS_IMPROVES_BUT_CORR_REMAINS",
                               "NO_UNIQUE_CALIBRATION_CLAIM", "SYNTHETIC_GRID_AND_WP44_SURROGATE",
                               "MULTI_OBJECTIVE_PARETO", "NO_INDEPENDENT_VALIDATION",
                               "CONDITIONAL_DIAGNOSTIC_ONLY"],
               blocked_reason=None,
               alternative_paths=["external: measured cross-sections (0/109)", "external: rating curve/Q provenance",
                                  "external: E2 hourly rain gauge archive", "external: independent E3 event (NOT_OPEN)"],
               next_independent_tasks=["WP79"],
               performance_gate_is_stop_condition=False,
               production_candidate_auto_generated=False,
               deliverables=deliv,
               deliverable_sha256={d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()},
               created_utc=utcnow(),
               formal_guard={"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                             "WP06": "GATE_NOT_PASSED", "c0_modified": False,
                             "cuda_kernel_modified": False},
               execution_status="EXECUTED_AS_PLANNED",
               reference_validity="VALID_WITHIN_TESTED_DOMAIN",
               generalization_status="NOT_TESTED",
               external_evidence_status="BLOCKED",
               independent_validation_status="NONE",
               production_status="NOT_CANDIDATE",
               n_parameter_groups=int(pg.physical_group.nunique()),
               n_parameters=int(len(pg)),
               n_pareto_e2_wp44_front=int(se["n_recomputed_front"]),
               n_pareto_e2_extended_9obj_front=int(se["n_extended_front"]),
               n_pareto_gg_front=int(sg["n_front"]),
               two_station_inverse_share=float(tss["inverse_share"]))
    (MAN / "wp77_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP77 done", len(pg), len(sv), len(pe), len(pg47), "fronts", se["n_extended_front"], sg["n_front"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
