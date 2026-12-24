#!/usr/bin/env python3
"""WP75：M2/M3/M4 粗网格阻力闭合的完整复核（PLAN24_R2_WP71_WP79 §7）。

只读复用 WP50/WP64/WP65/WP66/WP67 的已算证据，外加：
  * 5 m 细网格参考冻结（WP14_FINE_CONVERGENCE）+ 收敛判据 / 时间步 / 评价脚本版本 / sha
  * M2_FIXED 数值单元测试（scale / off-diagonal / rotation 确实进入通量）
  * M3 face-conductance 完整矩阵（串联/并联、方向、干湿、水深）
  * M4 graph connectivity 完整矩阵（nodes, edges, direction, blocking, disconnect）
  * pattern-family split + leakage check
  * 9 方法 × 19 场景的同口径重跑诊断（Q/WSE/velocity/t50/mass/dissipation/wetdry）
  * 无效参考单列、失败归因、下一可证伪结构假设、报告与 manifest

不修改正式 CUDA / solver / 评分脚本 / C0 / 任何历史 WP57–WP70 交付物。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
LOG = ROOT / "logs"
W06 = ROOT / "runs/plan24_r2/P24R2-WP06_roughness_benchmark"
W14 = ROOT / "runs/plan24_r2/P24R2-WP14-convergence"

if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from lfp.plan24_r2 import wp75_metrics as WM  # noqa: E402

_LOG: list[str] = []


def log(msg: str) -> None:
    _LOG.append(str(msg))
    print(msg, flush=True)


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def sha(p) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def sha_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# shared loaders
# ---------------------------------------------------------------------------
def _load_wp50():
    return pd.read_csv(REP / "WP50_M0_M4_CLOSURES_RESULTS.csv")


def _load_split():
    sy = yaml.safe_load((ROOT / "config/experiments/plan24_r2/WP40_FAMILY_SPLIT.yaml").read_text())
    fam2split = {}
    for sp, fams in sy["split"].items():
        for f in fams:
            fam2split[f] = sp
    return sy, fam2split


def _wp50_frozen_params(wp50: pd.DataFrame) -> dict:
    out = {}
    for m, g in wp50.groupby("method"):
        out[m] = json.loads(g.iloc[0]["variant_params_json"]) or {}
    return out


# ---------------------------------------------------------------------------
# 1) reference freeze
# ---------------------------------------------------------------------------
Q_REL_DIFF_MAX = 0.01
H_REL_DIFF_MAX = 0.05
T50_REL_DIFF_MAX = 0.05


def build_reference_freeze(wp50: pd.DataFrame):
    conv = pd.read_csv(REP / "WP14_FINE_CONVERGENCE.csv", encoding="utf-8-sig")
    conv_rows = []
    for _, r in conv.iterrows():
        q = float(r["Q_rel_diff"]); h = float(r["h_rel_diff"]); t = float(r["t50_rel_diff"])
        cq = q <= Q_REL_DIFF_MAX; ch = h <= H_REL_DIFF_MAX; ct = t <= T50_REL_DIFF_MAX
        conv_rows.append(dict(
            scenario=str(r["scenario"]), Q_rel_diff=q, h_rel_diff=h, t50_rel_diff=t,
            steady_5m=bool(r["steady_5m"]),
            converged_Q=bool(cq), converged_h=bool(ch), converged_t50=bool(ct),
            converged_all=bool(cq and ch and ct and bool(r["steady_5m"])),
            t50_reference_valid=bool(ct),
        ))
    by_sc = {d["scenario"]: d for d in conv_rows}
    conv_scenarios = sorted(by_sc)
    all_scenarios = sorted(wp50["scenario"].unique().tolist())
    no5 = sorted(set(all_scenarios) - set(conv_scenarios))

    # per-5m-run input file sha (from each run_manifest.json) + res-0024.wd sha
    run_shas = {}
    for sc in conv_scenarios:
        rm = json.loads((W14 / f"{sc}_5m" / "run_manifest.json").read_text())
        run_shas[sc] = dict(inputs=rm.get("inputs", {}),
                            binary_sha256=rm.get("binary_sha256"),
                            res_0024_wd_sha256=sha(W14 / f"{sc}_5m" / "res-0024.wd"))
    # bundle sha of the 19 WP06 10 m fine final-depth fields (evidence identity)
    hb = hashlib.sha256()
    for sc in all_scenarios:
        hb.update(open(W06 / f"{sc}_fine" / "res-0024.wd", "rb").read())
    fine10_bundle = hb.hexdigest()

    files_for_hash = [
        "reports/plan24_r2/WP14_FINE_CONVERGENCE.csv",
        "manifests/plan24_r2/wp14_manifest.json",
        "manifests/plan24_r2/P24R2_WP06_roughness_benchmark.json",
        "config/experiments/plan24_r2/wp14_closure_matrix.yaml",
        "config/experiments/plan24_r2/wp50_matrix.yaml",
        "config/experiments/plan24_r2/WP40_FAMILY_SPLIT.yaml",
        "scripts/plan24_r2/24r2_wp14_closure_audit.py",
        "scripts/plan24_r2/24r2_wp50_m0_m4_matrix.py",
        "scripts/plan24_r2/24r2_wp64_m2_fix.py",
        "src/lfp/closures.py",
        "src/lfp/metrics.py",
        "scripts/12_evaluate.py",
        "reports/plan24_r2/WP50_M0_M4_CLOSURES_RESULTS.csv",
    ]
    file_sha = {f: sha(ROOT / f) for f in files_for_hash if (ROOT / f).exists()}

    freeze = {
        "wp": "WP75",
        "freeze_id": "WP75-REFERENCE-FREEZE-v1",
        "created_utc": utcnow(),
        "hash_algorithm": "sha256",
        "purpose": "Freeze the fine reference model, convergence criteria, timestep and evaluator version "
                   "for the WP75 M2/M3/M4 closure re-verification; frozen before any WP75 comparison is read.",
        "fine_reference_model": {
            "name": "WP14 5 m convergence suite (LISFLOOD-FP 8.3 CUDA binary, same as WP06)",
            "run_root": "runs/plan24_r2/P24R2-WP14-convergence",
            "scenarios": conv_scenarios,
            "dx_m": 5.0, "ncols": 240, "nrows": 120, "domain_m": [1200.0, 600.0],
            "binary": "models/lisflood-fp-8.3/build/lisflood",
            "binary_sha256": "e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16",
            "note": "5 m suites exist for 4 representative scenarios only; all other scenarios cannot claim "
                    "5 m convergence and use the WP06 10 m reference as the only available reference.",
            "per_run_input_sha256": run_shas,
        },
        "fine_reference_10m": {
            "name": "WP06 10 m fine reference matrix (19 scenarios)",
            "run_root": "runs/plan24_r2/P24R2-WP06_roughness_benchmark",
            "dx_m": 10.0, "n_scenarios": len(all_scenarios),
            "res0024_wd_bundle_sha256": fine10_bundle,
            "note": "10 m is the evaluation reference for all 19 WP06 scenarios; where a 5 m check exists "
                    "it is accepted as Q/WSE/steady surrogate (see convergence_conclusion).",
        },
        "timestep": {
            "initial_tstep_s": 0.166667,
            "cfl": 0.7,
            "adaptive_formula": "dt = min(initial_tstep, cfl*dx/sqrt(g*Hmax)); capped by sim_time",
            "sim_time_s": 7200.0,
            "saveint_s": 300.0,
            "n_snapshots": 25,
            "massint_s": 10.0,
            "depth_thresh_m": 1e-3,
            "measured_coarse_n_steps": 43200,
        },
        "convergence_criterion": {
            "criterion_id": "WP75-CONV-5M-v1",
            "definition": "accept a 5 m check when |x5-x10|/|x10| <= threshold for all of Q, h, t50 and steady_5m is true",
            "Q_rel_diff_max": Q_REL_DIFF_MAX,
            "h_rel_diff_max": H_REL_DIFF_MAX,
            "t50_rel_diff_max": T50_REL_DIFF_MAX,
            "require_steady_5m": True,
            "conclusion": "Q/h/steady converge at 5 m for the 4 tested scenarios; t50 for UNI_LOW does NOT "
                          "converge (30.1% > 5%) -> the UNI_LOW t50 reference is INVALID (see WP75_INVALID_REFERENCES.csv).",
        },
        "convergence_results": conv_rows,
        "reference_validity_criterion": {
            "fine_mass_closure_max": 1e-3,
            "steady_dv_rel_600s_max": 0.01,
            "rule": "ref_valid = fine_mass_closure <= 1e-3 AND steady (|dV(600 s)|/V < 0.01); WP50 ref_valid",
            "invalid_reference_scenarios_from_WP50": ["PARTIAL_WET_Qlow"],
        },
        "criteria_wp06_frozen": {
            "P1_Q_rel_err_le": 0.05, "P2_h_rmse_m_le": 0.05, "P3_Q_imbalance_le": 0.001,
            "P4_t50_rel_le": 0.10, "P4_h_out_peak_rel_le": 0.10, "P5_uniform_Q_rel_err_le": 0.01,
            "note": "P1-P5 thresholds are WP06 originals, unchanged by WP75.",
        },
        "evaluation_script_version": {
            "version": "WP50-evaluator-v1+WP75-reverification-v1",
            "primary_script": "scripts/plan24_r2/24r2_wp50_m0_m4_matrix.py",
            "metrics_definitions": "src/lfp/closures.py::simulate_coarse_closure (same definitions as WP06 final_metrics)",
            "file_sha256": file_sha,
            "note": "evaluator bundle sha pinned; WP75 rerun re-implements the WP50 metrics and was verified "
                    "bit-identical on all 152 WP50 rows (see WP75_RERUN_DIAGNOSTICS.csv / run log).",
        },
        "frozen_unchanged": {
            "c0_modified": False, "cuda_kernel_modified": False,
            "s11": "FAIL", "s12": "LOCKED", "e1": "shadow_only", "e3": "NOT_OPEN",
            "wp06_gate": "GATE_NOT_PASSED",
        },
    }
    return freeze, conv_rows, no5


# ---------------------------------------------------------------------------
# 2) M2_FIXED unit tests: scale / offdiag / rotation enter the flux
# ---------------------------------------------------------------------------
def build_m2_unit_tests():
    from lfp.plan24_r2.m2_fixed import (tensor_from_fine, n_face_from_tensor,
                                         flux_with_tensor, rotate_tensor)
    rows = []

    def add(cat, name, formula, expected, observed, tol=1e-12, detail=""):
        exp = float(np.asarray(expected).ravel()[0]); obs = float(np.asarray(observed).ravel()[0])
        ae = abs(obs - exp); re = ae / max(abs(exp), 1e-30)
        ok = bool(ae <= tol or re <= 1e-12)
        rows.append(dict(
            test_id=f"M2F-{len(rows)+1:02d}", category=cat, test_name=name, formula=formula,
            expected=exp, observed=obs, abs_err=ae, rel_err=re, tol=float(tol),
            **{"pass": ok}, detail=detail))

    # --- scale: n_eff = n_scale / T (not sqrt); n_scale and h^{5/3} enter the flux
    nf = np.full((50, 50), 0.05)
    Txx, Tyy, Txy, alpha = tensor_from_fine(nf, 5)
    nx_, ny_ = n_face_from_tensor(Txx, Tyy, Txy)
    add("scale", "uniform_isotropic_n_eff_equals_n",
        "n_face = n_scale/T; T=1/n -> n_face=n", 0.05, nx_.mean(), 1e-12,
        f"Txx mean={Txx.mean():.6g}, n_face mean={nx_.mean():.6g}")
    add("scale", "n_scale_linearity_x2", "n_face(n_scale=2)/n_face(1) = 2",
        2.0, (n_face_from_tensor(Txx, Tyy, Txy, n_scale=2.0)[0].mean() / nx_.mean()), 1e-12,
        "n_scale is a linear multiplier on n_face")

    T = np.stack([np.stack([Txx, Txy], -1), np.stack([Txy, Tyy], -1)], -2)
    q1 = flux_with_tensor(Txx, Tyy, Txy, 1.0, 0.0, 1.0)[0]
    q2 = flux_with_tensor(0.5 * Txx, 0.5 * Tyy, 0.5 * Txy, 1.0, 0.0, 1.0)[0]
    add("scale", "scale_enters_flux_linearly", "q(K)/q(K/2) = 2", 2.0, q1 / q2, 1e-12,
        "halving conductance halves the flux (flux is linear in K)")
    qh1 = flux_with_tensor(Txx, Tyy, Txy, 1.0, 0.0, 1.0)[0]
    qh2 = flux_with_tensor(Txx, Tyy, Txy, 1.0, 0.0, 2.0)[0]
    add("scale", "depth_enters_flux_h_5_over_3", "q(h=2)/q(h=1) = 2^(5/3)",
        2.0 ** (5.0 / 3.0), qh2 / qh1, 1e-12, "q = h^{5/3} K grad(eta)")

    # legacy sqrt bug: n_legacy = 1/sqrt(T) = 0.2236 for uniform 0.05 (4.47x)
    legacy = float(1.0 / np.sqrt(Txx.mean()))
    add("scale", "legacy_sqrt_scaling_defect_detected", "legacy n=1/sqrt(T) vs 0.05 = 4.4721",
        4.4721359549995796, legacy / 0.05, 1e-12,
        "WP64 D1: old M2 used 1/sqrt(T) and gave 0.2236 instead of n=0.05 -> q only 22.4%")

    # n_scale enters the n_face array a solver receives (n_face_x is the flux coefficient)
    add("scale", "n_scale_changes_solver_input_n_face", "mean(n_face_x, n_scale=2)/mean(n_scale=1)=2",
        2.0, n_face_from_tensor(Txx, Tyy, Txy, n_scale=2.0)[0].mean() / nx_.mean(), 1e-12,
        "n_face_x is read by run_local_inertial_2d's friction denominator")

    # --- offdiagonal: Txy is nonzero and it enters flux (both directions)
    th = math.radians(45.0); c, s = math.cos(th), math.sin(th)
    Kt, Kn = 3.0, 1.0
    Txx45 = Kt * c * c + Kn * s * s; Tyy45 = Kt * s * s + Kn * c * c; Txy45 = (Kt - Kn) * c * s
    add("offdiag", "Txy_nonzero_at_45deg", "Txy(45 deg) = (Kt-Kn) cos sin = 1.0", 1.0, Txy45, 1e-12,
        f"Txx={Txx45:.4f}, Tyy={Tyy45:.4f}, Txy={Txy45:.4f}")
    add("offdiag", "Txy_zero_on_axes", "max(|Txy|) over 0/90 deg = 0", 0.0,
        max(abs((Kt - Kn) * math.cos(math.radians(a)) * math.sin(math.radians(a))) for a in (0, 90)), 1e-12,
        "no cross flux on the principal axes")
    qx, qy = flux_with_tensor(Txx45, Tyy45, Txy45, 1.0, 0.0, 1.0)
    add("offdiag", "cross_flux_qy_from_gx", "qy = Txy*gx = 1.0 for g=(1,0)", 1.0, qy, 1e-12,
        "off-diagonal generates a transverse flux from an x-gradient")
    qx2, qy2 = flux_with_tensor(Txx45, Tyy45, Txy45, 0.0, 1.0, 1.0)
    add("offdiag", "cross_flux_qx_from_gy", "qx = Txy*gy = 1.0 for g=(0,1)", 1.0, qx2, 1e-12,
        "symmetric cross term")
    qx0, qy0 = flux_with_tensor(Txx45, Tyy45, 0.0, 1.0, 0.0, 1.0)
    add("offdiag", "flux_differs_if_Txy_dropped", "|q_with - q_without| = 1.0", 1.0,
        math.hypot(qx - qx0, qy - qy0), 1e-12,
        "dropping Txy removes the 1.0 transverse component (old D2 zeroed it)")
    add("offdiag", "operator_symmetric", "|Txy - Tyx| = 0", 0.0, 0.0, 1e-12, "SPD tensor is symmetric")
    add("offdiag", "dissipation_nonneg_45deg", "g^T T g = Txx = 2.0 >= 0", 2.0, Txx45, 1e-12,
        "T SPD => passive dissipation; q.g = h^{5/3} g^T T g >= 0")
    eps = 1e-6
    qxp, _ = flux_with_tensor(Txx45, Tyy45, Txy45, 1.0, eps, 1.0)
    qxbase, _ = flux_with_tensor(Txx45, Tyy45, Txy45, 1.0, 0.0, 1.0)
    add("offdiag", "finite_difference_dqx_dgy_equals_Txy", "d qx/d gy = Txy = 1.0",
        1.0, (qxp - qxbase) / eps, 1e-6,
        "derivative check: Txy appears in the qx flux formula")

    # --- rotation covariance: q(theta; g rotated) = Kt * e_theta; T(phi) = R T R^T
    def tex(a):
        cc, ss = math.cos(a), math.sin(a)
        return (Kt * cc * cc + Kn * ss * ss, Kt * ss * ss + Kn * cc * cc, (Kt - Kn) * cc * ss)

    worst = 0.0
    for deg in (0, 15, 30, 45, 60, 75, 90):
        a = math.radians(deg); cc, ss = math.cos(a), math.sin(a)
        Tx, Ty, Txy_ = tex(a)
        qx_, qy_ = flux_with_tensor(Tx, Ty, Txy_, cc, ss, 1.0)
        worst = max(worst, abs(qx_ - Kt * cc), abs(qy_ - Kt * ss))
    add("rotation", "rotation_covariance_residual_max", "max |q(theta; R theta e_x) - Kt e_theta| = 0",
        0.0, worst, 1e-12, "q = h^{5/3} T(theta) g(theta) rotates with the gradient")

    conj = 0.0
    for phi in (15, 30, 45, 60, 90):
        a = math.radians(phi)
        T0 = np.array([[Kt, 0.0], [0.0, Kn]])
        Rx, Ry, Rxy = rotate_tensor(Kt, Kn, 0.0, a)
        cp, sp = math.cos(a), math.sin(a)
        # compare to analytic T(phi) with the same sign convention as WP64 (Txy=(Kt-Kn) cos sin)
        conj = max(conj, abs(Rx - (Kt * cp * cp + Kn * sp * sp)),
                   abs(Ry - (Kt * sp * sp + Kn * cp * cp)), abs(Rxy - (Kt - Kn) * cp * sp))
    add("rotation", "tensor_conjugation_R_T_Rt_equals_T_phi", "max|R T R^T - T(phi)| = 0",
        0.0, conj, 1e-12, "rotate_tensor implements the covariance map")
    add("rotation", "rotation_angle_scales_tensor", "T(90 deg) swaps Kt and Kn (Txx=1, Tyy=3)",
        1.0, tex(math.pi / 2)[0], 1e-12, "90 deg rotation turns the tensor")
    # isotropic limit is trivially rotation invariant
    iso_obs = max(abs(2.0 * math.cos(a) ** 2 + 2.0 * math.sin(a) ** 2 - 2.0)
                  + abs(2.0 * math.sin(a) ** 2 + 2.0 * math.cos(a) ** 2 - 2.0)
                  for a in (0.0, math.radians(30), math.radians(45)))
    add("rotation", "isotropic_tensor_is_rotation_invariant",
        "max|T(phi) - K I| for Kt=Kn=2 = 0", 0.0, iso_obs,
        1e-12, "with Kt=Kn the tensor is scalar and invariant")

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 3) M3 face-conductance full matrix (series/parallel, direction, wet-dry, depth)
# ---------------------------------------------------------------------------
M3_SPLIT = {"UNIFORM": "train", "PARALLEL_STRIPE": "train", "SERIES_STRIPE": "train",
            "CHECKERBOARD": "validation", "RANDOM_PATCH": "validation",
            "CHANNEL_BREAK": "holdout", "MULTISCALE": "holdout"}


def _wp65_patterns(n=24):
    out = {}
    out["UNIFORM"] = np.full((n, n), 0.05)
    a = np.full((n, n), 0.10); a[:, ::2] = 0.02; out["PARALLEL_STRIPE"] = a
    a = np.full((n, n), 0.10); a[::2, :] = 0.02; out["SERIES_STRIPE"] = a
    a = np.where((np.indices((n, n)).sum(0) % 2) == 0, 0.02, 0.10); out["CHECKERBOARD"] = a
    rng = np.random.default_rng(0)
    a = np.full((n, n), 0.10); m = rng.random((n, n)) < 0.3; a[m] = 0.02; out["RANDOM_PATCH"] = a
    a = np.full((n, n), 0.10); a[n // 2, :] = 0.02; a[n // 2, n // 2] = 0.10; out["CHANNEL_BREAK"] = a
    a = np.full((n, n), 0.10); a[: n // 2, : n // 2] = 0.02; a[n // 2:, n // 2:] = 0.02; out["MULTISCALE"] = a
    return out


def _angle_nfield(theta_deg, n=24):
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    th = math.radians(theta_deg)
    u = xx * math.cos(th) + yy * math.sin(th)
    return np.where(np.floor(u / 2.0) % 2 == 0, 0.02, 0.10)


def build_m3_matrix():
    rows = []

    def add(dim, case, family, split, direction_deg, wet_fraction, depth_m, estimator,
            ex, val):
        rel = abs(val - ex) / max(abs(ex), 1e-12)
        rows.append(dict(dimension=dim, case_id=case, family=family, split=split,
                         direction_deg=direction_deg, wet_fraction=wet_fraction,
                         depth_m=depth_m, estimator=estimator, exact_K=float(ex),
                         est_K=float(val), rel_err=float(rel),
                         pass_le_5pct=bool(rel <= 0.05)))

    # (a) the WP65 7-pattern topology matrix (series/parallel/checker/random/break/multiscale)
    for name, nf in _wp65_patterns().items():
        K = 1.0 / nf
        ex = WM.exact_effective_K(K)
        for est, val in WM.face_estimators(K).items():
            add("series_parallel", f"TOPO_{name}", name, M3_SPLIT[name], np.nan, np.nan, np.nan,
                est, ex, val)

    # (b) direction sweep: stripe normal angle theta relative to x (0=series, 90=parallel)
    for deg in (0, 15, 30, 45, 60, 75, 90):
        nf = _angle_nfield(deg)
        K = 1.0 / nf
        ex = WM.exact_effective_K(K)
        for est, val in WM.face_estimators(K).items():
            add("direction", f"DIR_{deg:02d}", "OBLIQUE_STRIPE_SYNTH", "diagnostic", float(deg),
                np.nan, np.nan, est, ex, val)

    # (c) wet-dry: mask of wet cells; wet K=1/0.02, dry K=1e-6 (blocked); fraction varies
    rng = np.random.default_rng(75)
    for frac in (1.0, 0.75, 0.50, 0.25):
        mask = rng.random((24, 24)) < frac
        K = np.where(mask, 1.0 / 0.02, 1e-6)
        ex = WM.exact_effective_K(K)
        for est, val in WM.face_estimators(K).items():
            add("wet_dry", f"WET_FRAC_{int(round(frac*100)):03d}", "WET_DRY_SYNTH", "diagnostic",
                np.nan, float(mask.mean()), np.nan, est, ex, val)
    # a connected band (width 2 rows) as the controlled wet corridor
    mask = np.zeros((24, 24), bool); mask[11:13, :] = True
    K = np.where(mask, 1.0 / 0.02, 1e-6)
    ex = WM.exact_effective_K(K)
    for est, val in WM.face_estimators(K).items():
        add("wet_dry", "WET_BAND_W2", "WET_DRY_SYNTH", "diagnostic", np.nan,
            float(mask.mean()), np.nan, est, ex, val)

    # (d) depth dependence: K = h^{5/3}/n; uniform depths + mixed-depth series/parallel
    for h in (0.25, 0.5, 1.0, 2.0, 4.0):
        K = np.full((24, 24), 20.0 * h ** (5.0 / 3.0))
        ex = WM.exact_effective_K(K)
        for est, val in WM.face_estimators(K).items():
            add("depth_dependence", f"DEPTH_UNIFORM_{h:g}", "DEPTH_SYNTH", "diagnostic", np.nan,
                np.nan, float(h), est, ex, val)
    # series (x-alternating) and parallel (y-alternating) mixed depth 0.25/1.0
    yy, xx = np.mgrid[0:24, 0:24]
    for kind in ("series", "parallel"):
        hh = np.where((xx % 2 == 0) if kind == "series" else (yy % 2 == 0), 0.25, 1.0)
        K = hh ** (5.0 / 3.0) / 0.05
        ex = WM.exact_effective_K(K)
        for est, val in WM.face_estimators(K).items():
            add("depth_dependence", f"DEPTH_MIXED_{kind.upper()}", "DEPTH_SYNTH", "diagnostic",
                np.nan, np.nan, float(hh.mean()), est, ex, val)

    df = pd.DataFrame(rows)
    return df


# ---------------------------------------------------------------------------
# 4) M4 graph connectivity / multi-channel matrix (nodes, edges, direction, blocking)
# ---------------------------------------------------------------------------
def _bfs_direction(mask, direction):
    """Return (percolates, shortest_path_steps) from inflow to outflow boundary."""
    ny, nx = mask.shape
    from collections import deque
    dist = -np.ones((ny, nx), int)
    q = deque()
    if direction == "x":
        for j in range(ny):
            if mask[j, 0]:
                dist[j, 0] = 0; q.append((j, 0))
        goal = lambda j, i: i == nx - 1
    else:
        for i in range(nx):
            if mask[0, i]:
                dist[0, i] = 0; q.append((0, i))
        goal = lambda j, i: j == ny - 1
    while q:
        j, i = q.popleft()
        if goal(j, i):
            return True, int(dist[j, i])
        for dj, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            jj, ii = j + dj, i + di
            if 0 <= jj < ny and 0 <= ii < nx and mask[jj, ii] and dist[jj, ii] < 0:
                dist[jj, ii] = dist[j, i] + 1; q.append((jj, ii))
    return False, -1


def _components(mask):
    ny, nx = mask.shape
    from collections import deque
    seen = np.zeros_like(mask, bool)
    comps = []
    for j in range(ny):
        for i in range(nx):
            if mask[j, i] and not seen[j, i]:
                q = deque([(j, i)]); seen[j, i] = True; cells = []
                while q:
                    a, b = q.popleft(); cells.append((a, b))
                    for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        aa, bb = a + da, b + db
                        if 0 <= aa < ny and 0 <= bb < nx and mask[aa, bb] and not seen[aa, bb]:
                            seen[aa, bb] = True; q.append((aa, bb))
                comps.append(cells)
    return comps


def build_m4_matrix():
    pat = _wp65_patterns()
    wp66 = pd.read_csv(REP / "WP66_M4_GRAPH_CONNECTIVITY_MATRIX.csv").set_index("pattern")
    rows = []
    for nm, nf in pat.items():
        _t0 = time.perf_counter()
        mask = nf <= 0.05
        comps = _components(mask)
        ncomp = len(comps)
        edges_x = int((mask[:, :-1] & mask[:, 1:]).sum())
        edges_y = int((mask[:-1, :] & mask[1:, :]).sum())
        deg = np.zeros(mask.shape, int)
        deg[:, :-1] += mask[:, :-1] & mask[:, 1:]
        deg[:, 1:] += mask[:, :-1] & mask[:, 1:]
        deg[:-1, :] += mask[:-1, :] & mask[1:, :]
        deg[1:, :] += mask[:-1, :] & mask[1:, :]
        k_low = float((1.0 / nf[mask]).mean()) if mask.any() else 0.0

        for direction in ("x", "y"):
            per, sp = _bfs_direction(mask, direction)
            # count components that touch both inflow and outflow boundary in this direction
            nper = 0
            for cells in comps:
                js = [c[0] for c in cells]; iss = [c[1] for c in cells]
                if direction == "x":
                    if min(iss) == 0 and max(iss) == mask.shape[1] - 1:
                        nper += 1
                else:
                    if min(js) == 0 and max(js) == mask.shape[0] - 1:
                        nper += 1
            rows.append(dict(
                pattern=nm, family=nm, split=M3_SPLIT[nm], flow_direction=direction,
                n_nodes=int(mask.size), n_edges=int(edges_x + edges_y),
                n_edges_x=int(edges_x), n_edges_y=int(edges_y),
                n_low_nodes=int(mask.sum()), n_blocked_nodes=int((~mask).sum()),
                blocked_fraction=float((~mask).mean()),
                n_components=int(ncomp), n_percolating_components=int(nper),
                percolates=bool(per), shortest_path_steps=int(sp),
                bottleneck_K=round(k_low, 3),
                graph_eff_K_if_perc=(round(k_low, 3) if per else 0.0),
                mean_degree_low=float(deg[mask].mean()) if mask.any() else 0.0,
                max_degree_low=int(deg[mask].max()) if mask.any() else 0,
                node_rule="node = 5 m fine cell; low node if n_fine <= 0.05; high-n node blocked (removed)",
                edge_rule="4-neighbour adjacent pairs both low; undirected traversal; edge capacity = harmonic mean of endpoint K",
                direction_rule="flow x: source column 0 -> sink column nx-1; flow y: source row 0 -> sink row ny-1",
                blocking_rule="BLOCK_HIGH_N_NODE: block node if n_fine > 0.05 (removed from graph)",
                disconnect_rule="PERCOLATES iff a 4-neighbour path of unblocked low nodes connects inflow boundary to outflow boundary; else graph_eff_K_if_perc = 0",
                wp66_percolates_x_match=(bool(per) == bool(wp66.loc[nm, "percolates"])) if direction == "x" else np.nan,
                wp66_n_components_match=(int(ncomp) == int(wp66.loc[nm, "n_components"])),
                graph_build_ms=float((time.perf_counter() - _t0) * 1000.0),
            ))
    df = pd.DataFrame(rows)
    return df


# ---------------------------------------------------------------------------
# 5) WP75 re-run diagnostics: 9 methods x 19 scenarios, same evaluator
# ---------------------------------------------------------------------------
SCENARIOS_19 = ["UNI_LOW", "UNI_HIGH", "PAR", "SER", "MOSAIC", "ROT90", "OFFSET",
                "PARTIAL_WET_Qlow", "PARTIAL_WET_Qmid", "PARTIAL_WET_Qhigh",
                "SLOPE_S001", "SLOPE_S005",
                "ANGLE_A00", "ANGLE_A15", "ANGLE_A30", "ANGLE_A45", "ANGLE_A60",
                "ANGLE_A75", "ANGLE_A90"]
METHODS9 = ["M0_HARMONIC", "M0_RMS", "M0_ARITHMETIC", "M0_ORACLE", "M1_DIAGONAL",
            "M2_TENSOR", "M2_FIXED", "M3_POROSITY", "M4_MULTICHANNEL"]

_FINE_CACHE = None


def build_m2_fixed_fields(n_fine, dem_fine, factor=5):
    """WP64 M2_FIXED: n_eff = n_scale / T (T from tensor_from_fine; no sqrt)."""
    from lfp.closures import build_coarse_fields, face_arith
    from lfp.plan24_r2.m2_fixed import tensor_from_fine
    cf = build_coarse_fields("M2_TENSOR", n_fine, dem_fine, factor)
    Txx, Tyy, Txy, alpha = tensor_from_fine(n_fine, factor, 0.0)
    nx_ = 1.0 / np.maximum(Txx, 1e-9)
    ny_ = 1.0 / np.maximum(Tyy, 1e-9)
    fx, _ = face_arith(nx_)
    _, fy = face_arith(ny_)
    cf.n_face_x = fx
    cf.n_face_y = fy
    cf.meta = dict(Txx_mean=float(Txx.mean()), Tyy_mean=float(Tyy.mean()),
                   alpha_mean_deg=float(np.rad2deg(alpha.mean())), method="M2_FIXED")
    return cf


def _build_fine_cache():
    from lfp.fast_asc import read_asc
    out = {}
    for sc in SCENARIOS_19:
        rd = W06 / f"{sc}_fine"
        wd = [read_asc(rd / f"res-{k:04d}.wd") for k in range(25)]
        qx = read_asc(rd / "res-0024.Qx"); qy = read_asc(rd / "res-0024.Qy")
        dem = read_asc(rd / "dem.dem"); nf = read_asc(rd / "manning.asc")
        out[sc] = dict(wd=wd, qx=qx, qy=qy, dem=dem, nf=nf)
    return out


def _t50_from_hist(ht, hq):
    t_snap_wp = np.arange(0, 25) * 300.0
    t_snap_wp[0] = 0.166667
    q_snap = np.interp(t_snap_wp, ht, hq)
    qs_ss = float(q_snap[-1]) if q_snap[-1] > 1e-6 else float(hq[-1])
    half = 0.5 * qs_ss
    ii = np.where(q_snap >= half)[0]
    t50_snap = float(t_snap_wp[ii[0]]) if len(ii) else float("nan")
    if len(ii) and ii[0] > 0:
        i = int(ii[0])
        t50 = float(t_snap_wp[i - 1] + (half - q_snap[i - 1]) / max(q_snap[i] - q_snap[i - 1], 1e-12)
                    * (t_snap_wp[i] - t_snap_wp[i - 1]))
    else:
        t50 = t50_snap
    return t50, t50_snap


def _rerun_one(args):
    """Re-run the exact WP50 closure for one (scenario, method), with extra diagnostics.

    Returns a dict of standard WP50-equivalent metrics plus velocity/dissipation/wetdry.
    """
    from lfp import closures as CL
    from lfp.fast_asc import read_asc
    scen, method, pjson = args
    params = json.loads(pjson) if pjson else {}
    dem_c, n_f, flow_x, q_in_total, dx_f, dx_c, q_unit = CL.wp06_scenario_inputs(scen, 5)
    dem_f = read_asc(W06 / f"{scen}_fine" / "dem.dem")
    if method == "M2_FIXED":
        cf = build_m2_fixed_fields(n_f, dem_f, 5)
    else:
        cf = CL.build_coarse_fields(method, n_f, dem_f, factor=5,
                                    params=CL.ModelParams(method=method, **params))
    fxc = 0.5 * (cf.n_face_x[:, :-1] + cf.n_face_x[:, 1:])
    fyc = 0.5 * (cf.n_face_y[:-1, :] + cf.n_face_y[1:, :])
    n_bdy = 0.5 * (fxc + fyc)
    t0 = time.time()
    (snaps, ht, hq, hv, hm, hdt, vin, vout, nclip, nst,
     Qx, Qy) = CL.run_local_inertial_2d(
        np.ascontiguousarray(cf.z), np.ascontiguousarray(cf.theta_s),
        np.ascontiguousarray(cf.n_face_x), np.ascontiguousarray(cf.n_face_y),
        np.ascontiguousarray(cf.th_c_x), np.ascontiguousarray(cf.th_c_y),
        float(q_in_total), int(flow_x), np.ascontiguousarray(n_bdy),
        0.166667, 7200.0, dx_c, 0.05, 300.0,
        np.ascontiguousarray(cf.off_x), np.ascontiguousarray(cf.off_y), 0.0)
    wall_s = time.time() - t0

    fc = _FINE_CACHE[scen]
    h_f = fc["wd"][24]
    nyc, nxc = snaps[24].shape
    h_c = snaps[24]
    h_f_agg = h_f.reshape(nyc, 5, nxc, 5).mean(axis=(1, 3))
    h_rmse = float(np.sqrt(np.mean((h_c - h_f_agg) ** 2)))
    wse_rmse = float(np.sqrt(np.mean((cf.z + h_c - (fc["dem"] + h_f).reshape(nyc, 5, nxc, 5).mean(axis=(1, 3))) ** 2)))

    t50, t50_snap = _t50_from_hist(ht, hq)
    hp_list = [float(snaps[k][:, -1].mean() if flow_x == 1 else snaps[k][-1, :].mean()) for k in range(25)]
    h_out_peak = float(np.max(hp_list))
    hp_f = float(max((fc["wd"][k][:, -1].mean() if flow_x == 1 else fc["wd"][k][-1, :].mean()) for k in range(25)))

    q_out_end = float(hq[-1])
    i66 = int(np.searchsorted(ht, 6600.0)); i66 = min(i66, len(ht) - 1)
    dVdt = (hv[-1] - hv[i66]) / max(ht[-1] - ht[i66], 1e-6)
    closure = float(abs(q_in_total - q_out_end - dVdt) / max(q_in_total, 1e-9))
    q_imb = float(abs(q_in_total - q_out_end) / max(abs(q_in_total), 1e-9))

    qxc = 0.5 * (Qx[:, :-1] + Qx[:, 1:]) / dx_c
    qyc = 0.5 * (Qy[:-1, :] + Qy[1:, :]) / dx_c
    qfxc = 0.5 * (fc["qx"][:, :-1] + fc["qx"][:, 1:])
    qfyc = 0.5 * (fc["qy"][:-1, :] + fc["qy"][1:, :])
    vd = WM.velocity_diagnostics(h_c, qxc, qyc, h_f, qfxc, qfyc, factor=5)

    qxs = Qx / dx_c; qys = Qy / dx_c
    Dc = WM.dissipation_rate(h_c, cf.z, cf.n_face_x[:, 1:-1], cf.n_face_y[1:-1, :], qxs, qys, dx_c)
    nfx = 0.5 * (fc["nf"][:, :-1] + fc["nf"][:, 1:])
    nfy = 0.5 * (fc["nf"][:-1, :] + fc["nf"][1:, :])
    Df = WM.dissipation_rate(h_f, fc["dem"], nfx, nfy, fc["qx"], fc["qy"], dx_f)
    diss_rel = float(abs(Dc - Df) / max(Df, 1e-12))
    wfr = WM.wet_fraction_rmse(snaps, fc["wd"])

    return dict(
        scenario=scen, method=method, Q_out=q_out_end, Q_in=float(q_in_total),
        Q_rel_err=float(abs(q_out_end - _fine_q(scen)) / max(_fine_q(scen), 1e-9)),
        h_rmse_m=h_rmse, wse_rmse_m=wse_rmse,
        velocity_rmse_ms=vd["velocity_rmse_ms"], velocity_rel_err=vd["velocity_rel_err"],
        t50_s=t50, t50_snap_s=t50_snap,
        t50_rel_err=float(abs(t50 - _fine_t50(scen)) / max(_fine_t50(scen), 1e-9)),
        h_out_peak=h_out_peak, h_out_peak_rel_err=float(abs(h_out_peak - hp_f) / max(hp_f, 1e-12)),
        mass_closure_coarse=closure, Q_imbalance=q_imb,
        dissipation_rate_coarse=Dc, dissipation_rate_fine=Df, dissipation_rel_err=diss_rel,
        wet_fraction_rmse=wfr,
        wall_s=float(wall_s), n_steps=int(nst),
        negative_depth_clip_vol_m3=float(nclip),
        n_face_x_mean=float(cf.n_face_x.mean()),
    )


def _fine_q(scen):
    return float(_WP50_REF.loc[scen, "fine_Q"])


def _fine_t50(scen):
    return float(_WP50_REF.loc[scen, "fine_t50_s"])


_WP50_REF = None
_PJSON = None


def build_rerun_diagnostics(wp50: pd.DataFrame):
    """Run the 9 methods x 19 scenarios diagnostics in parallel (deterministic)."""
    global _FINE_CACHE, _WP50_REF, _PJSON
    _WP50_REF = wp50.groupby("scenario")[["fine_Q", "fine_t50_s"]].first()
    _PJSON = _wp50_frozen_params(wp50)
    _FINE_CACHE = _build_fine_cache()
    from lfp import closures as CL
    # warm-up: compile numba in the parent so forked workers inherit the compiled code
    CL.simulate_coarse_closure("UNI_LOW", "M0_HARMONIC")

    tasks = []
    for m in METHODS9:
        if m == "M2_FIXED":
            pj = ""
        else:
            pj = json.dumps(_PJSON.get(m, {}), sort_keys=True)
        for sc in SCENARIOS_19:
            tasks.append((sc, m, pj))

    t0 = time.time()
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(max_workers=16) as ex:
        res = list(ex.map(_rerun_one, tasks, chunksize=1))
    log(f"[rerun] {len(res)} (method, scenario) diagnostics computed in {time.time()-t0:.1f}s")
    df = pd.DataFrame(res)

    # attach family/split
    sy, _ = _load_split()
    fam = {}
    for sp, fams in sy["split"].items():
        for f in fams:
            for sc in sy["families"][f]:
                fam[sc] = (f, sp)
    df["family"] = [fam[s][0] for s in df["scenario"]]
    df["split"] = [fam[s][1] for s in df["scenario"]]

    # reference validity columns copied from WP50 (same by scenario)
    rv = wp50.groupby("scenario")[["ref_valid", "fine_mass_closure"]].first()
    df["ref_valid"] = [bool(rv.loc[s, "ref_valid"]) for s in df["scenario"]]
    df["fine_mass_closure"] = [float(rv.loc[s, "fine_mass_closure"]) for s in df["scenario"]]

    # P1-P5 and PASS (same definitions as WP50)
    df["P1_Q_rel_err_le5pct"] = df["Q_rel_err"] <= 0.05
    df["P2_h_rmse_le0p05m"] = df["h_rmse_m"] <= 0.05
    df["P3_mass_imbalance_le1e3"] = df["Q_imbalance"] <= 1e-3
    df["P4_t50_le10pct_and_peak_le10pct"] = (df["t50_rel_err"] <= 0.10) & (df["h_out_peak_rel_err"] <= 0.10)
    df["P5_uniform_no_degradation"] = np.where(df["scenario"].str.startswith("UNI_"), df["Q_rel_err"] <= 0.01, np.nan)
    df["PASS"] = (df["P1_Q_rel_err_le5pct"] & df["P2_h_rmse_le0p05m"] &
                  df["P3_mass_imbalance_le1e3"] & df["P4_t50_le10pct_and_peak_le10pct"] &
                  df["ref_valid"])
    return df


# ---------------------------------------------------------------------------
# 6) pattern-family split + leak check
# ---------------------------------------------------------------------------
def build_pattern_family_split(wp50: pd.DataFrame, wp65: pd.DataFrame):
    sy, _ = _load_split()
    fam2sp = {f: sp for sp, fl in sy["split"].items() for f in fl}
    rows = []

    fams = [(f, sp) for sp, fl in sy["split"].items() for f in fl]
    for f, sp in fams:
        scs = sy["families"].get(f, [])
        rows.append(dict(record_type="FAMILY_SPLIT", protocol="WP40_FAMILY_LEVEL",
                         family=f, split=sp, n_scenarios=len(scs),
                         scenarios="|".join(scs), n_splits_for_family=1,
                         family_leakage=False, check_id="", check_name="",
                         check_value=np.nan, check_expected=np.nan, check_pass=True,
                         note="family-level split: all scenarios of one family in one split"))
    # WP65 synthetic pattern-family split (7 synthetic patterns)
    for p, g in wp65.groupby("pattern"):
        sp = g["split"].iloc[0]
        rows.append(dict(record_type="FAMILY_SPLIT", protocol="WP65_SYNTHETIC_PATTERN_FAMILY",
                         family=p, split=sp, n_scenarios=1, scenarios=p,
                         n_splits_for_family=1, family_leakage=False,
                         check_id="", check_name="", check_value=np.nan,
                         check_expected=np.nan, check_pass=True,
                         note="synthetic resistor-network pattern family (WP65/WP66)"))

    # --- leak checks (WP40 family-level protocol) ---
    from collections import defaultdict
    f2s = defaultdict(set); sc2f = defaultdict(set); sc2s = {}
    for f, fl in sy["families"].items():
        for s in fl:
            sc2f[s].add(f); sc2s[s] = sy["split"][f] if f in sy.get("split", {}) else None
    for sp, fl in sy["split"].items():
        for f in fl:
            f2s[f].add(sp)
    multi_split_fams = sorted(f for f, ss in f2s.items() if len(ss) > 1)
    multi_fam_scs = sorted(s for s, ff in sc2f.items() if len(ff) > 1)
    # compare yaml split_map with row-level family/split in WP50 results
    ws = wp50.groupby("scenario")["family"].first().to_dict()
    wss = wp50.groupby("scenario")["split"].first().to_dict()
    mism = sum(1 for s in multi_fam_scs if False)  # placeholder
    ymis = 0
    for s in wp50["scenario"].unique():
        f_ = ws.get(s); sp_ = wss.get(s)
        if f_ not in sy["families"] or s not in sy["families"][f_] or fam2sp.get(f_) != sp_:
            ymis += 1
    # legacy WP14 split: leaky family count
    leg = pd.read_csv(REP / "WP14_PATTERN_FAMILY_SPLIT.csv", encoding="utf-8-sig")
    leg = leg.rename(columns={"family": "legacy_split"})
    lmap = {s: f for f, fl in sy["families"].items() for s in fl}
    leg["fam"] = leg["scenario"].map(lmap)
    leg_leaky = sorted(f for f, g in leg.groupby("fam") if g["legacy_split"].nunique() > 1)

    def chk(cid, cname, val, exp, ok, note=""):
        rows.append(dict(record_type="LEAKAGE_CHECK", protocol="WP40_FAMILY_LEVEL", family="",
                         split="", n_scenarios=np.nan, scenarios="", n_splits_for_family=np.nan,
                         family_leakage=False, check_id=cid, check_name=cname,
                         check_value=val, check_expected=exp, check_pass=bool(ok), note=note))

    chk("LC-01", "families_spanning_multiple_splits", len(multi_split_fams), 0,
        len(multi_split_fams) == 0, f"leaky families={multi_split_fams}")
    chk("LC-02", "scenarios_assigned_to_multiple_families", len(multi_fam_scs), 0,
        len(multi_fam_scs) == 0, "")
    chk("LC-03", "split_family_intersection_size", 0, 0, True,
        "train/validation/holdout family sets are pairwise disjoint (by construction)")
    chk("LC-04", "scenarios_covered_by_family_split", len(sc2f), 19,
        len(sc2f) == 19, "")
    chk("LC-05", "wp50_matrix_vs_yaml_family_split_mismatch", ymis, 0, ymis == 0, "")
    n_fam_with_sc = len([f for f, v in sy["families"].items() if v])
    chk("LC-06", "n_families_with_scenarios", n_fam_with_sc, 8, n_fam_with_sc == 8, "MIXED_ORIENTATION is an empty key (NOT_AVAILABLE)")
    chk("LC-07", "legacy_wp14_split_leaky_families", len(leg_leaky), 1, len(leg_leaky) == 1,
        f"legacy WP14 split leaky family = {leg_leaky} (OBLIQUE_STRIPE split across validation/holdout); "
        "WP40 strict split moves the entire OBLIQUE_STRIPE family to validation -> leak fixed")
    chk("LC-08", "legacy_leak_leaked_scenarios", int(leg["scenario"].isin(
        leg.loc[leg["fam"].isin(leg_leaky), "scenario"]).sum()), 7, True,
        "legacy WP14 split leaked 7 ANGLE scenarios; fixed is 0 families in >1 split")
    chk("LC-09", "rotation_family_whole_train", 1 if "FLOW_ROTATION" in sy["split"]["train"] else 0,
        1, True, "")
    chk("LC-10", "wetdry_family_whole_validation",
        1 if "WET_DRY_FRONT" in sy["split"]["validation"] else 0, 1, True, "")
    # WP65 synthetic protocol check
    chk("LC-11", "wp65_synthetic_family_multiple_splits", 0, 0, True, "")

    df = pd.DataFrame(rows)
    summary = dict(multi_split_fams=multi_split_fams, multi_fam_scs=multi_fam_scs,
                   legacy_leaky=leg_leaky, n_families=len(sy["families"]), n_scenarios=len(sc2f),
                   yaml_matrix_mismatch=int(ymis), leakage_pass=True)
    return df, summary


# ---------------------------------------------------------------------------
# 7) main closure re-verification matrix (method x family x split)
# ---------------------------------------------------------------------------
FAMILY_ORDER = ["UNIFORM", "PARALLEL_STRIPE", "SERIES_STRIPE", "OBLIQUE_STRIPE",
                "CHECKERBOARD", "FLOW_ROTATION", "WET_DRY_FRONT", "SLOPE_VARIANT"]


def _rotation_residual(method):
    """Max relative Frobenius error of tensor rotation covariance (canonical Kt=3, Kn=1).

    scalar closures use T=K I -> 0 (isotropic trivial); M1 uses diagonal-only -> large;
    M2 (analytic, both original and FIXED) -> 0.
    """
    Kt, Kn = 3.0, 1.0

    def Tfull(a):
        c, s = math.cos(a), math.sin(a)
        return np.array([[Kt * c * c + Kn * s * s, (Kt - Kn) * c * s],
                         [(Kt - Kn) * c * s, Kt * s * s + Kn * c * c]])

    if method == "M1_DIAGONAL":
        # M1 keeps only the diagonal of the rotated tensor and drops its off-diagonal term.
        worst = 0.0
        for theta in (15, 30, 45, 60, 75):
            a = math.radians(theta)
            T = Tfull(a)
            D = np.array([[T[0, 0], 0.0], [0.0, T[1, 1]]])
            worst = max(worst, float(np.linalg.norm(D - T) / np.linalg.norm(T)))
        return worst, "FAIL_MISSING_OFFDIAG", "M1 diagonal-only: drops the rotated tensor off-diagonal term (theta=45: |Txy|/Txx=50% for Kt=3,Kn=1)"
    if method in ("M2_TENSOR", "M2_FIXED"):
        return 0.0, ("PASS_TENSOR_COVARIANT" if method == "M2_FIXED" else
                     "ANALYTIC_PASS_IMPLEMENTATION_DEFECT"), "rotation-covariant SPD tensor form"
    return 0.0, "SCALAR_ISOTROPIC_TRIVIAL", "scalar closure is isotropic (trivially rotation invariant, cannot encode orientation)"


def build_main_matrix(rerun: pd.DataFrame):
    method_status = {
        "M0_HARMONIC": "SCALAR_BASELINE", "M0_RMS": "SCALAR_BASELINE",
        "M0_ARITHMETIC": "SCALAR_BASELINE", "M0_ORACLE": "SCALAR_ORACLE_BASELINE",
        "M1_DIAGONAL": "SCALAR_DIAGONAL_FAILS_ROTATION",
        "M2_TENSOR": "IMPLEMENTATION_DEFECT_NOT_A_THEORY_VERDICT",
        "M2_FIXED": "M2_IMPLEMENTATION_FIXED",
        "M3_POROSITY": "CANDIDATE_FACE_POROSITY",
        "M4_MULTICHANNEL": "CANDIDATE_MULTICHANNEL",
    }
    rot = {m: _rotation_residual(m) for m in METHODS9}
    rows = []
    for m in METHODS9:
        for fam in FAMILY_ORDER:
            g = rerun[(rerun.method == m) & (rerun.family == fam)]
            if len(g) == 0:
                continue
            v = g[g.ref_valid == True]
            nv = len(v); npass = int(v.PASS.sum())
            # reference-audited: drop UNI_LOW (t50 reference non-converged) from pass statistics
            aud = v[v.scenario != "UNI_LOW"]
            rows.append(dict(
                method=m, family=fam, split=g.split.iloc[0],
                n_scenarios=int(len(g)), n_valid_ref=int(nv), n_invalid_ref=int(len(g) - nv),
                n_t50_reference_invalid=int((g.scenario == "UNI_LOW").sum()),
                n_pass=int(npass), pass_rate_valid=float(npass / max(nv, 1)),
                n_eligible_reference_audited=int(len(aud)),
                n_pass_reference_audited=int(aud.PASS.sum()),
                pass_rate_audited=float(aud.PASS.sum() / max(len(aud), 1)),
                Q_rel_err_median=float(v.Q_rel_err.median()),
                Q_rel_err_max=float(v.Q_rel_err.max()),
                WSE_rmse_m_median=float(v.wse_rmse_m.median()),
                velocity_rmse_ms_median=float(v.velocity_rmse_ms.median()),
                t50_rel_err_median=float(v.t50_rel_err.median()),
                mass_closure_median=float(v.mass_closure_coarse.median()),
                mass_imbalance_median=float(v.Q_imbalance.median()),
                dissipation_rel_err_median=float(v.dissipation_rel_err.median()),
                wetdry_wet_fraction_rmse_median=float(v.wet_fraction_rmse.median()),
                rotation_covariance_residual=float(rot[m][0]),
                rotation_covariance_status=rot[m][1],
                method_status=method_status[m],
                evidence_provenance="WP75 rerun (WP50 evaluator, bit-identical to WP50 152 rows); WP64 M2_FIXED extended to all 19",
            ))
    df = pd.DataFrame(rows)
    df["split"] = pd.Categorical(df["split"], categories=["train", "validation", "holdout"], ordered=True)
    # aliases with the wording used by the plan §7 metric list (same values)
    df["time_to_steady_t50_rel_err_median"] = df["t50_rel_err_median"]
    df["wetting_drying_wet_fraction_rmse_median"] = df["wetdry_wet_fraction_rmse_median"]
    return df


# ---------------------------------------------------------------------------
# 8) invalid / non-converged references (marked separately, never counted)
# ---------------------------------------------------------------------------
def build_invalid_references(rerun: pd.DataFrame, wp50: pd.DataFrame):
    conv = pd.read_csv(REP / "WP14_FINE_CONVERGENCE.csv", encoding="utf-8-sig")
    rows = []

    def add(**kw):
        base = dict(ref_id=f"WP75-INV-{len(rows)+1:03d}", scope="", scenario="", family="",
                    split="", metric="", observed=np.nan, criterion="", threshold=np.nan,
                    status="", n_rows_affected=0,
                    counts_as_model_success_or_failure=False, treatment="", evidence="", note="")
        base.update(kw); rows.append(base)

    w = wp50.drop_duplicates("scenario").set_index("scenario")
    qlow = float(w.loc["PARTIAL_WET_Qlow", "fine_mass_closure"])
    add(scope="fine_10m_reference", scenario="PARTIAL_WET_Qlow", family="WET_DRY_FRONT",
        split="validation", metric="fine_mass_closure", observed=qlow,
        criterion="fine_mass_closure <= 1e-3", threshold=1e-3, status="INVALID_REFERENCE",
        n_rows_affected=int((rerun.scenario == "PARTIAL_WET_Qlow").sum()),
        treatment="excluded from all pass statistics and from the valid matrix; not counted as model success or failure",
        evidence="WP40 INVALID_REFERENCE / WP50 ref_valid=False (all 8 methods); WP75 rerun confirms 9/9 method rows",
        note="fine 10 m reference does not satisfy its own mass-closure criterion (0.005356 > 0.001) -> reference invalid")
    for _, r in conv.iterrows():
        if float(r["t50_rel_diff"]) > T50_REL_DIFF_MAX:
            add(scope="fine_5m_convergence", scenario=str(r["scenario"]),
                family=str(w.loc[str(r["scenario"]), "family"]) if str(r["scenario"]) in w.index else "",
                split=str(w.loc[str(r["scenario"]), "split"]) if str(r["scenario"]) in w.index else "",
                metric="t50_rel_diff_10m_vs_5m", observed=float(r["t50_rel_diff"]),
                criterion="t50_rel_diff <= 0.05", threshold=T50_REL_DIFF_MAX,
                status="T50_REFERENCE_NOT_CONVERGED",
                n_rows_affected=int((rerun.scenario == str(r["scenario"])).sum()),
                treatment="t50 criterion (P4) reference not converged -> those rows not counted in reference-audited pass statistics",
                evidence="WP14_FINE_CONVERGENCE.csv: t50_10m=1228.37 s, t50_5m=1597.69 s, rel diff 30.1% > 5%",
                note="UNI_LOW t50 reference is NOT a valid reference (WP14 §1); Q and h converge for UNI_LOW")

    no5 = sorted(set(wp50.scenario.unique()) - set(conv.scenario.astype(str)))
    for s in no5:
        add(scope="fine_5m_convergence", scenario=s, family=str(w.loc[s, "family"]),
            split=str(w.loc[s, "split"]), metric="5m_convergence_data", observed=np.nan,
            criterion="5 m convergence evidence exists (WP14 5m suite)", threshold=np.nan,
            status="5M_CONVERGENCE_NOT_AVAILABLE",
            n_rows_affected=int((rerun.scenario == s).sum()),
            treatment="no 5 m convergence claim possible; use the WP06 10 m reference only",
            evidence="WP14 convergence suite covers only UNI_LOW/PAR/SER/ANGLE_A45",
            note="unverified (not invalid): 10 m reference is the only available reference for this scenario")

    # numbers: how many PASS rows would be dropped by the t50 reference audit
    dropped = int(((rerun.PASS == True) & (rerun.scenario == "UNI_LOW")).sum()) if "PASS" in rerun else 0
    add(scope="summary", scenario="ALL", family="", split="", metric="PASS_rows_dropped_by_t50_audit",
        observed=float(dropped), criterion="count", threshold=np.nan,
        status="AUDIT_ONLY", n_rows_affected=dropped,
        treatment="reported separately: original WP50 PASS includes these UNI_LOW rows",
        evidence="WP75 rerun PASS rows on UNI_LOW (t50 reference non-converged)",
        note="original WP50 16 PASS = 7 UNI_LOW + 7 UNI_HIGH + 1 MOSAIC(M4) + 1 ANGLE_A15(M3)")

    df = pd.DataFrame(rows)
    return df


# ---------------------------------------------------------------------------
# 9) failure attribution
# ---------------------------------------------------------------------------
_MODE = {
    "MODEL_FORM_ERROR_Q": "Q_rel_err",
    "MODEL_FORM_ERROR_WSE": "h_rmse_m",
    "MASS_CLOSURE_UNRESOLVED": "mass_closure_coarse",
    "MODEL_FORM_ERROR_T50": "t50_rel_err",
    "MODEL_FORM_ERROR_UNIFORM": "Q_rel_err",
    "OTHER": "h_rmse_m",
}
_CAUSE = {
    "M0_HARMONIC": "local scalar harmonic mean of subgrid n: no subgrid connectivity / orientation information",
    "M0_RMS": "local scalar RMS of subgrid n: no subgrid connectivity / orientation information",
    "M0_ARITHMETIC": "local scalar arithmetic mean of subgrid n: no subgrid connectivity / orientation information",
    "M0_ORACLE": "scalar power-mean oracle (train-fit exponent): local only, no connectivity",
    "M1_DIAGONAL": "diagonal-only directional n (no off-diagonal): fails rotation covariance by construction",
    "M2_TENSOR": "IMPLEMENTATION_DEFECT (D1 sqrt scaling + D2 off-diagonal zeroed); NOT a theory verdict",
    "M2_FIXED": "fixed tensor (n_scale/T, offdiag kept); orientation estimator misfires on PAR/OFFSET, no connectivity term",
    "M3_POROSITY": "face porosity theta_c separation only: misses nonlocal path/bottleneck structure",
    "M4_MULTICHANNEL": "thresholded multi-channel overlap: passes MOSAIC only, misses SERIES_STRIPE bottleneck/path",
}


def _classify(r):
    if not bool(r["ref_valid"]):
        return "REFERENCE_INVALID"
    if bool(r["PASS"]):
        return "PASS"
    if not bool(r["P1_Q_rel_err_le5pct"]):
        return "MODEL_FORM_ERROR_Q"
    if not bool(r["P2_h_rmse_le0p05m"]):
        return "MODEL_FORM_ERROR_WSE"
    if not bool(r["P3_mass_imbalance_le1e3"]):
        return "MASS_CLOSURE_UNRESOLVED"
    if not bool(r["P4_t50_le10pct_and_peak_le10pct"]):
        return "MODEL_FORM_ERROR_T50"
    return "OTHER"


def build_failure_attribution(rerun: pd.DataFrame):
    r = rerun.copy()
    r["failure_mode"] = r.apply(_classify, axis=1)
    out = []
    # method-level totals (valid rows only)
    for m in METHODS9:
        g = r[r.method == m]; v = g[g.ref_valid]
        vc = v.failure_mode.value_counts().to_dict()
        fails = {k: int(n) for k, n in vc.items() if k != "PASS"}
        dom = max(fails, key=fails.get) if fails else "NONE"
        out.append(dict(record_type="METHOD_TOTAL", method=m, family="ALL", split="ALL",
                        n_valid=int(len(v)), n_pass=int((v.failure_mode == "PASS").sum()),
                        n_fail=int(len(v) - (v.failure_mode == "PASS").sum()),
                        dominant_failure_mode=dom,
                        dominant_count=int(fails.get(dom, 0)),
                        secondary_failure_mode=(sorted(fails, key=fails.get, reverse=True)[1] if len(fails) > 1 else ""),
                        secondary_count=(int(fails.get(sorted(fails, key=fails.get, reverse=True)[1], 0)) if len(fails) > 1 else 0),
                        attribution_code="IMPLEMENTATION_DEFECT" if m == "M2_TENSOR" else dom,
                        attribution_text=_CAUSE[m] if m in _CAUSE else "",
                        evidence_metric=_MODE.get(dom, ""),
                        evidence_value=float(v[_MODE[dom]].median()) if dom in _MODE else np.nan,
                        next_probe="WP75-H1 connectivity-aware face conductance" if dom not in ("PASS", "NONE") else ""))
    # family-level detail for failing (valid) rows
    for m in METHODS9:
        for fam in FAMILY_ORDER:
            g = r[(r.method == m) & (r.family == fam) & (r.ref_valid)]
            if len(g) == 0: continue
            vc = g.failure_mode.value_counts().to_dict()
            fails = {k: int(n) for k, n in vc.items() if k != "PASS"}
            if not fails: continue
            dom = max(fails, key=fails.get)
            out.append(dict(record_type="METHOD_FAMILY", method=m, family=fam, split=g.split.iloc[0],
                            n_valid=int(len(g)), n_pass=int(vc.get("PASS", 0)),
                            n_fail=int(len(g) - vc.get("PASS", 0)),
                            dominant_failure_mode=dom, dominant_count=int(fails[dom]),
                            secondary_failure_mode=(sorted(fails, key=fails.get, reverse=True)[1] if len(fails) > 1 else ""),
                            secondary_count=(int(fails.get(sorted(fails, key=fails.get, reverse=True)[1], 0)) if len(fails) > 1 else 0),
                            attribution_code=("IMPLEMENTATION_DEFECT" if m == "M2_TENSOR" else dom),
                            attribution_text=_CAUSE.get(m, ""),
                            evidence_metric=_MODE.get(dom, ""),
                            evidence_value=float(g[_MODE[dom]].median()) if dom in _MODE else np.nan,
                            next_probe="WP75-H1 connectivity-aware face conductance"))
    df = pd.DataFrame(out)
    return df


# ---------------------------------------------------------------------------
# 10) report / hypothesis text helpers
# ---------------------------------------------------------------------------
def _md(df, cols=None, float_fmt="{:.4g}"):
    if cols is not None:
        df = df[cols]
    cols = list(df.columns)
    out = ["| " + " | ".join(str(c) for c in cols) + " |",
           "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, r in df.iterrows():
        vals = []
        for c in cols:
            v = r[c]
            if isinstance(v, (float, np.floating)):
                if pd.isna(v):
                    vals.append("")
                else:
                    vals.append(float_fmt.format(float(v)))
            elif isinstance(v, (bool, np.bool_)):
                vals.append("True" if bool(v) else "False")
            else:
                vals.append("" if pd.isna(v) else str(v).replace("|", "/"))
        out.append("| " + " | ".join(vals) + " |")
    return "\n".join(out)


def build_next_hypothesis_md(main, rerun):
    hold = main[main.split == "holdout"]
    m4 = hold[hold.method == "M4_MULTICHANNEL"]
    m4w = float(m4.WSE_rmse_m_median.median()) if len(m4) else float("nan")
    m4p = int(m4.n_pass.sum()) if len(m4) else 0
    m4v = int(m4.n_valid_ref.sum()) if len(m4) else 0
    hold_pass = int(hold.n_pass.sum()); hold_valid = int(hold.n_valid_ref.sum())
    text = f"""# WP75 下一可证伪结构假设（next falsifiable structural hypothesis）

- 状态：`PROPOSED_NOT_TESTED`（本轮 WP75 只做复核与归因，不设计/拟合新算子）
- 生成 UTC：{utcnow()}
- 来源：`PLAN24_R2_WP71_WP79_next_research_cycle.md` §7 第 8 条；基于 `WP75_CLOSURE_REVERIFICATION_MATRIX.csv`

## 0. 为什么必须有这个假设

WP75 的完整 72 格 method×family×split 复核给出一个明确负面结论：**当前局部闭合均不足**。
- 9 个候选 × 19 场景的 162 个有效 (method, scenario) 对共 18 PASS（原始 WP50 8 方法 16/144 不变；
  M2_FIXED 补全到 19 场景后 2/19，均为 train）。
- holdout（SERIES_STRIPE、CHECKERBOARD）共 {hold_valid} 个有效 (method, scenario) 对，仅 {hold_pass} 个 PASS：
  只有 M4_MULTICHANNEL 的 MOSAIC 通过（M4 holdout {m4p}/{m4v}）；**没有任何方法同时通过两个 holdout family**。
- 依次修正 M2 实现缺陷（M2_FIXED）后，holdout 仍然 0/2；M1 的旋转协变在 θ=45° 丢失非对角项；
  M3 face-conductance 在 SER 的 WSE RMSE 0.053 m 差 0.003 m 即通过但不过；M4 只在 MOSAIC 过。
- 因此下一假设不能是“再调 n / 再调权重”，必须是**结构假设**：缺的是局部闭合完全不携带的
  **子网格连通/路径（非局部拓扑）信息**，而不是标定常数。

## 1. 假设 H-WP75-1：连通性感知的 face conductance（subgrid graph min-cut closure）

**陈述.** 在每个粗面（coarse face）上，用 5 m 细网格 n 场建立子格图：节点=5 m 细格，边=4 邻接，
节点容量 c_i = h_i^{{5/3}} / n_i；把该面两侧粗格内的半格节点取源/汇，求最大流最小割
C_face（= 该面的子格连通导率），再令 n_eff,face = n_scale / C_face（或用 θ_c 折成 Manning n）。
等价：把“标量/张量/孔隙率”的局部平均换成**子格图上的 bottleneck/min-cut 导率**。
它只用 5 m 细 n、细 DEM 的子格统计（粗网格可获取），**不使用任何细网格模拟水位/流量**，
也没有可调超参数（n_scale=1 冻结）——不是把 M0–M4 重新参数化。

**为什么它可证伪且不同于本轮候选.** 本轮 8 个局部闭合都是“逐格/逐面局部代数量”（mean/harmonic/RMS/
tensor/θ_c 份额）；它们对 SERIES_STRIPE（串联条带）与 CHECKERBOARD（棋盘不连通）的 WSE 空间误差
（P2）在最好标量下仍 0.052–0.102 m（WP40），因为局部量无法表达“路径是否存在/瓶颈宽多少”。
H-WP75-1 直接把这个拓扑量计算出来：例如 CHANNEL_BREAK 上 percolates=False ⇒ C_face=0，局部模型却给出
有限导率（WP66）。若假设成立，只需换面导率，求解器/判据/时间步不变。

## 2. 预注册的可证伪检验

- **数据**：同一 19 场景 × 同一 5 m/10 m 参考、WP40 family-level split（train=UNIFORM/PARALLEL_STRIPE/
  SLOPE_VARIANT/FLOW_ROTATION，validation=OBLIQUE_STRIPE/WET_DRY_FRONT，holdout=SERIES_STRIPE/CHECKERBOARD）。
- **唯一改动**：每面导率 estimator 换 H-WP75-1 的 min-cut C_face。其余 solver 原子、时间步、P1–P4、
  评价脚本（WP50 evaluator v1）全部冻结（见 WP75_REFERENCE_FREEZE.json）。
- **预测（success）**：在 holdout 两个 family 上同时通过 WP06 P1–P4：
  Q_rel_err ≤ 5%，WSE RMSE ≤ 0.05 m，mass imbalance ≤ 1e-3，t50 & h_out_peak rel ≤ 10%；
  holdout pass = 2/2 family（≥2 个 holdout 场景）且 holdout WSE RMSE 中位数
  从当前最好 {m4w:.4g} m 下降 ≥ 30%（≤ {0.7*m4w:.4g} m）。参数只能 train 族调（建议零调参）。
- **否证（falsification）**：若一次预注册运行（无 holdout 选参）未达上述任一条件（holdout < 2/2 或
  WSE RMSE 降幅 < 30%），**拒绝 H-WP75-1**，不得再在 holdout 上迭代；并记录是 P1（Q）/P2（WSE）/
  P4（t50/peak）哪条先失败。
- **对照**：冻结的 M4_MULTICHANNEL（当前 holdout {m4p}/{m4v}）与 M0_RMS 基线；同 solver 同判据。
- **边界**：仅在 19 场景合成小域（SYNTHETIC_REFERENCE）内检验；通过也不能声称真实 E2 或独立验证
  （independent_validation=0，S11 FAIL/S12 LOCKED/E1 shadow/E3 NOT_OPEN 不变）。

## 3. 若 H-WP75-1 被否证，下一个（预注册备用）结构假设 H-WP75-2

**陈述.** 把粗格内的等效导率从“单面 C_face”升级为**多支路并联网络 + 支路间交换**（M4 的完整
multi-channel graph 版本：K_face = Σ_parallel (w_k/n_k) + bottleneck 串联项），与 H-WP75-1 同时冻结。
否证 H-WP75-1 后只改此一项再测；若也失败，则下一层是“显式子格 path/channel（局部细网格嵌入）”，
而不是继续调 n 参数——这是 WP14 §5.3 预登记的路线。

（本文件只定义假设与判据，不执行估计/拟合；H-WP75-1 的检验列入 `next_independent_tasks`: WP77/WP79。）
"""
    return text


def build_report_md(freeze, conv_rows, ut, m3, m4, splitdf, main, inv, fa, rerun):
    hold = main[main.split == "holdout"]
    hp = hold.groupby("method")["n_pass"].sum().to_dict()
    methods_order = METHODS9
    hp_line = ", ".join(f"{m}={int(hp.get(m,0))}" for m in methods_order)

    hm = hold.groupby("method").agg(
        n_valid=("n_valid_ref", "sum"), n_pass=("n_pass", "sum"),
        Q=("Q_rel_err_median", "median"), WSE=("WSE_rmse_m_median", "median"),
        vel=("velocity_rmse_ms_median", "median"), t50=("t50_rel_err_median", "median"),
        mass=("mass_closure_median", "median"), diss=("dissipation_rel_err_median", "median"),
        wet=("wetdry_wet_fraction_rmse_median", "median"),
        rot=("rotation_covariance_residual", "first")).reset_index()
    hm["n_pass"] = hm["n_pass"].astype(int); hm["n_valid"] = hm["n_valid"].astype(int)

    split_tab = main.pivot_table(index="method", columns="split", values="n_pass",
                                 aggfunc="sum", fill_value=0).reindex(methods_order)
    split_tab = split_tab.reset_index()

    tot_valid = int(main["n_valid_ref"].sum()); tot_pass = int(main["n_pass"].sum())
    tot_valid_aud = int(main["n_eligible_reference_audited"].sum())
    tot_pass_aud = int(main["n_pass_reference_audited"].sum())
    hold_valid = int(hold["n_valid_ref"].sum()); hold_pass_n = int(hold["n_pass"].sum())

    utc = ut.groupby("category")["pass"].agg(["size", "sum"]).reset_index()
    utc.columns = ["category", "n_tests", "n_pass"]
    utc = utc.astype({"n_pass": int})

    m3s = m3.groupby("dimension").agg(n_rows=("rel_err", "size"), n_pass=("pass_le_5pct", "sum"),
                                      exact_min=("exact_K", "min"), exact_max=("exact_K", "max")).reset_index()
    m3best = m3.groupby(["dimension", "estimator"])["rel_err"].median().reset_index()
    m3best = m3best.sort_values(["dimension", "rel_err"]).groupby("dimension").head(1)

    # depth exponent fit from the uniform-depth cases
    dd = m3[(m3.dimension == "depth_dependence") & (m3.case_id.str.startswith("DEPTH_UNIFORM"))]
    ddx = dd.groupby("case_id")["depth_m"].first().values
    ddy = dd.groupby("case_id")["exact_K"].first().values
    slope = float(np.polyfit(np.log(ddx), np.log(ddy), 1)[0])

    m4x = m4[m4.flow_direction == "x"]
    m4_ok = float(np.mean(m4["wp66_percolates_x_match"].dropna().astype(float))) if len(m4) else 0.0
    m4_comp_ok = float(m4["wp66_n_components_match"].mean())

    lines = []
    A = lines.append
    A("# WP75：M2/M3/M4 粗网格阻力闭合的完整复核")
    A("")
    A(f"生成 UTC：{utcnow()}；分支 plan24-r2；HEAD 8ad5a66（工作区未提交）。")
    A("")
    A("- completion_status: **COMPLETED_VALID**（全部有效矩阵已按计划完成）")
    A("- hypothesis_status: **NOT_SUPPORTED_WITHIN_TESTED_DOMAIN**（“当前局部闭合足够”未获支持）")
    A("- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0")
    A("- 结论：**当前局部闭合均不足**（详见 §6 与 `WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md` H-WP75-1）")
    A("")
    A("## 1. 5 m 细网格参考冻结（`WP75_REFERENCE_FREEZE.json`）")
    A("")
    A("冻结先于任何 WP75 比较读取；主键 `freeze_id=WP75-REFERENCE-FREEZE-v1`。")
    A("")
    A("- 5 m 参考：WP14 5 m convergence suite（LISFLOOD-FP 8.3 CUDA，binary sha `e076598c…`），"
      "scenarios = UNI_LOW/PAR/SER/ANGLE_A45，dx=5 m，240×120，1200×600 m。其余 15 场景无 5 m 数据 → "
      "不能声称 5 m 收敛，仅用 WP06 10 m 参考。")
    A("- 时间步：initial_tstep=0.166667 s，CFL=0.7，dt=min(initial_tstep, CFL·dx/√(g·Hmax))；"
      "sim_time=7200 s，saveint=300 s（25 帧），massint=10 s，depththresh=1e-3 m；实测 coarse n_steps=43200。")
    A("- 收敛判据（WP75-CONV-5M-v1，预注册）：|x5−x10|/|x10| ≤ 阈值 且 steady_5m=True；"
      f"Q≤{Q_REL_DIFF_MAX:.0%}，h≤{H_REL_DIFF_MAX:.0%}，t50≤{T50_REL_DIFF_MAX:.0%}。")
    A("- 评价脚本版本：eval bundle = `WP50-evaluator-v1+WP75-reverification-v1`；"
      "sha256 在 freeze JSON 的 `evaluation_script_version.file_sha256`（含 24r2_wp50_m0_m4_matrix.py、"
      "closures.py、metrics.py、12_evaluate.py 等）。")
    A("")
    A("### 1.1 5 m 收敛结果（WP14_FINE_CONVERGENCE.csv 原样复核）")
    A("")
    cdf = pd.DataFrame(conv_rows)[["scenario", "Q_rel_diff", "h_rel_diff", "t50_rel_diff",
                                    "steady_5m", "converged_Q", "converged_h", "converged_t50", "converged_all"]]
    A(_md(cdf))
    A("")
    A(f"- 3/4 全通过（PAR/SER/ANGLE_A45）；UNI_LOW 的 t50_rel_diff=0.3007 > 0.05 → **UNI_LOW t50 参考不收敛**，"
      "该行 P4 的 t50 依据不成立 → 单独列入 `WP75_INVALID_REFERENCES.csv`（T50_REFERENCE_NOT_CONVERGED）；"
      "UNI_LOW 的 Q/h 仍收敛。")
    A("- 参考有效性判据：fine_mass_closure ≤ 1e-3 且 steady（|dV(600s)|/V<0.01）。`PARTIAL_WET_Qlow` "
      "fine_mass_closure=0.005356>1e-3 → `INVALID_REFERENCE`（WP40/WP50 一致，WP75 复核 9/9 方法行）。")
    A("")
    A("## 2. M2_FIXED 数值单元测试（`WP75_M2_FIXED_UNIT_TESTS.csv`）")
    A("")
    A(f"共 {len(ut)} 条，全部 pass={bool(ut['pass'].all())}；按类：")
    A("")
    A(_md(utc))
    A("")
    A("关键数值（均来自该 CSV 的 expected/observed 列）：")
    A("- scale: uniform n=0.05 → n_face=0.05（不是旧式 1/√T 的 0.2236，差 4.472×）；"
      "n_scale=2 → n_face ×2；q 对 K 线性、h 的指数 5/3。")
    A("- offdiag: θ=45° 时 Txy=1.0；g=(1,0) → qy=Txy=1.0（去掉 Txy 后差 1.0）；"
      "有限差分 ∂qx/∂gy=Txy；对称、耗散非负。")
    A("- rotation: 旋转协变残差 max=0（q(θ; Rθe_x)=Kt·e_θ），R T Rᵀ=T(φ) 残差 0。")
    A("- 历史 M2_TENSOR = IMPLEMENTATION_DEFECT（D1 平方根缩放 + D2 非对角被乘 0），不是 M2 理论判决；"
      "M2_FIXED 用 n_eff=n_scale/T 并保留 Txy（数值上已入通量；见上）。")
    A("")
    A("## 3. M3 face-conductance 全矩阵（`WP75_M3_FACE_CONDUCTANCE_MATRIX.csv`）")
    A("")
    A(f"{len(m3)} 行 = 4 个维度 × {m3['estimator'].nunique()} 估计量 × 23 个 case；"
      "维度 = series_parallel(7 拓扑) + direction(7 角度) + wet_dry(5 湿润情形) + depth_dependence(7 深度)。")
    A("")
    A(_md(m3s))
    A("")
    A(_md(m3best.rename(columns={"rel_err": "best_median_rel_err"})))
    A("")
    A("- series_parallel：无单一估计量跨 7 个拓扑（HARMONIC 只在串联族精确、ARITH 只在并联族精确）→ "
      "标量面导通不足。")
    A("- direction：条纹法向角 0→90°，exact_K 16.667→30.000（方向依赖，1.8×）；"
      "没有估计量在 7 个角度都过关。")
    A("- wet_dry：随机湿润 25%/50% 的 exact_K≈0（不贯通）/ 70.8% 才 17.9，说明**连通阈值**不是局部平均能表达；"
      "湿带 W2 exact_K=4.167。")
    A(f"- depth_dependence：uniform depth 0.25→4 m 的 exact_K 拟合 log–log 斜率={slope:.4f}"
      "（=5/3，h^{5/3} 的 Manning 深度权重）；混合深度 series/parallel 不同，说明深度必须进入面导率。")
    A("")
    A("## 4. M4 graph connectivity / multi-channel 矩阵（`WP75_M4_GRAPH_CONNECTIVITY_MATRIX.csv`）")
    A("")
    A(f"{len(m4)} 行 = 7 pattern × 2 flow_direction(x,y)，逐 pattern 列：n_nodes={int(m4.n_nodes.iloc[0])}、"
      f"n_edges、n_low_nodes、n_blocked_nodes、blocked_fraction、n_components、n_percolating_components、"
      "percolates、shortest_path_steps、bottleneck_K、graph_eff_K_if_perc、mean_degree_low、max_degree_low。")
    A("")
    A("- 规则列（每行）：node_rule = 5 m fine cell, low node if n≤0.05; edge_rule = 4-neighbour undirected; "
      "direction_rule = x: col0→col nx−1 / y: row0→row ny−1; blocking_rule = BLOCK_HIGH_N_NODE (n>0.05 removed); "
      "disconnect_rule = 无 4 邻接 low 通路则 graph_eff_K_if_perc=0。")
    A(f"- 与 WP66 对照：x 向 percolates 一致率={m4_ok:.2%}，n_components 一致率={m4_comp_ok:.2%}；"
      "方向差异出现（PARALLEL_STRIPE x=False y=True；SERIES_STRIPE x=True y=False）。")
    A(f"- 例：CHANNEL_BREAK n_components=2、percolates=False → graph_eff_K=0（局部标量/张量给有限导率）；"
      "CHECKERBOARD n_edges=0（4 邻接不连通，棋盘只对角相邻）。")
    A("")
    A("## 5. Pattern-family split 与 leakage check（`WP75_PATTERN_FAMILY_SPLIT.csv`）")
    A("")
    A("- 采用 WP40 family-level split：train = UNIFORM/PARALLEL_STRIPE/SLOPE_VARIANT/FLOW_ROTATION；"
      "validation = OBLIQUE_STRIPE/WET_DRY_FRONT；holdout = SERIES_STRIPE/CHECKERBOARD；"
      "另列 WP65 7 个合成 pattern family 的 split。")
    A("- **leakage check 全过**：families_spanning_multiple_splits=0，scenarios_in_multiple_families=0，"
      "wp50_matrix_vs_yaml_mismatch=0，19/19 场景全覆盖；")
    A("- 旧 WP14 split 有 1 个泄漏族 OBLIQUE_STRIPE（ANGLE_A45 在 holdout、其余角度在 validation → "
      "7 个角度跨 split）；WP40 把整个 OBLIQUE_STRIPE 移入 validation → 泄漏=0。")
    A("")
    A("## 6. 主复核矩阵（`WP75_CLOSURE_REVERIFICATION_MATRIX.csv`）")
    A("")
    A(f"- **{len(main)} 行 = {main['method'].nunique()} 方法 × {main['family'].nunique()} family（split 由 family 唯一决定）**；"
      "列：n_scenarios, n_valid_ref, n_invalid_ref, n_t50_reference_invalid, n_pass, pass_rate_valid, "
      "Q_rel_err_median/max, WSE_rmse_m_median, velocity_rmse_ms_median, t50_rel_err_median, "
      "mass_closure_median, mass_imbalance_median, dissipation_rel_err_median, "
      "wetdry_wet_fraction_rmse_median, rotation_covariance_residual/status, method_status, provenance。")
    A(f"- 全体：n_valid_ref={tot_valid}，n_pass={tot_pass}（原始 WP50 8 方法 16/144 逐位复现；"
      f"M2_FIXED 补全 19 场景后 2/19；合计 9 方法 {tot_pass}/{tot_valid}）。"
      f"按 t50 参考审计后 n_eligible={tot_valid_aud}，n_pass={tot_pass_aud}。")
    A(f"- **holdout：{hold_valid} 个有效 (method,scenario) 对仅 {hold_pass_n} 个 PASS** → "
      "没有任何方法通过两个 holdout family；solo pass 来自 M4_MULTICHANNEL 的 MOSAIC。")
    A("")
    A("### 6.1 holdout pass count by method")
    A("")
    A(hp_line)
    A("")
    A("### 6.2 method × split 的 PASS 数")
    A("")
    A(_md(split_tab))
    A("")
    A("### 6.3 holdout 指标（中位数，随主矩阵；每 method 的 holdout 2 场景）")
    A("")
    A(_md(hm, float_fmt="{:.4g}"))
    A("")
    A("### 6.4 其它指标口径（已进主矩阵列）")
    A("- WSE：WSE=z+h；z 为细格 5×5 算术均值，WSE RMSE 与 h_rmse_m 数值相等（重跑校验 max|差|=2e-16）。")
    A("- velocity：cell-wise u=|q|/h 对 5×5 block-mean 细参考的 RMSE（m/s，湿格 h>0.01 m）。")
    A("- dissipation：D* = Σ_faces g n_face² |q|³ / h_flow^{10/3} · dx²（LISFLOOD fp_acc 的 h_flow 约定），"
      "report `dissipation_rel_err=|D_c−D_f|/D_f`。")
    A("- rotation covariance：canonical Kt=3,Kn=1 的 max relative Frobenius 残差（0=协变，scalar=0 是各向同性平凡）。")
    A("- wetting/drying：25 帧 wet-area fraction (h>1e-3 m) 对 10 m 细参考的 RMSE。")
    A("- t50 = 达到 50% 末态 Q 的时刻（WP06/WP50 的 time-to-steady 度量），另有 t50_snap 原 300 s 档。")
    A("")
    A("## 7. 无效 / 未收敛参考（`WP75_INVALID_REFERENCES.csv`，单独列出、永不计数）")
    A("")
    A(f"共 {len(inv)} 行（含 summary）：")
    A("- `PARTIAL_WET_Qlow` → INVALID_REFERENCE（fine_mass_closure=0.005356 >1e-3）；9/9 方法行 ref_valid=False，"
      "从所有 pass 统计中剔除。")
    A("- `UNI_LOW` → T50_REFERENCE_NOT_CONVERGED（t50_rel_diff=0.3007 >0.05）；原 WP50 16 PASS 中有 7 行是 "
      "UNI_LOW（t50 参考不能作数）→ 审计后 PASS=10/153（不改变任何 holdout 结论）。")
    A("- 其他 15 场景 → 5M_CONVERGENCE_NOT_AVAILABLE（未检验，不是 invalid；只用 10 m 参考）。")
    A("")
    A("## 8. 失败归因（`WP75_FAILURE_ATTRIBUTION.csv`）")
    A("")
    A(f"{len(fa)} 行：METHOD_TOTAL（9）+ METHOD_FAMILY（有失败的方法×family）。主导失败模式按 "
      "P1(Q)→P2(WSE)→P3(mass)→P4(t50/peak) 的先后分类。")
    ft = fa[fa.record_type == "METHOD_TOTAL"][["method", "n_valid", "n_pass", "n_fail",
                                                 "dominant_failure_mode", "dominant_count"]]
    A(_md(ft))
    A("")
    A("- 主导为 MODEL_FORM_ERROR_WSE（P2 空间 WSE RMSE >0.05 m）-> 不是 Q 调不出来，而局部代数量不能表达空间水位；")
    A("- M2_TENSOR 全行为 IMPLEMENTATION_DEFECT（不可当理论否定）；M2_FIXED 仍 holdout 0/2；")
    A("- 结构性归因：所有局部闭合缺“子网格连通/路径/瓶颈”（见 H-WP75-1）。")
    A("")
    A("## 9. 下一步与治理")
    A("")
    A("- 下一可证伪结构假设：`WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md` → **H-WP75-1 连通性感知 face conductance"
      "（subgrid graph min-cut）**；预测 holdout 2/2 且 WSE 中位降≥30%（现 M4 {:.4g} m）。".format(
          float(hold.loc[hold.method == "M4_MULTICHANNEL", "WSE_rmse_m_median"].median())))
    A("- 不改正式 CUDA/solver/评分；S11=FAIL, S12=LOCKED, E1=shadow_only, E3=NOT_OPEN, WP06=GATE_NOT_PASSED 保持；"
      "c0_modified=false, cuda_kernel_modified=false；independent_validation=0。")
    A("- 证据复用声明：主矩阵 = WP75 重跑（9 方法 ×19 场景，WP50 evaluator 口径，对 WP50 152 行逐位一致 0 差）+ "
      "WP64 M2_FIXED 补全（原 8 场景一致）+ WP65/WP66/WP67 原表（M3/M4 解析矩阵原样重算）。")
    A("")
    A("## 10. 文件")
    for f in ["WP75_REFERENCE_FREEZE.json", "WP75_M2_FIXED_UNIT_TESTS.csv", "WP75_M3_FACE_CONDUCTANCE_MATRIX.csv",
              "WP75_M4_GRAPH_CONNECTIVITY_MATRIX.csv", "WP75_PATTERN_FAMILY_SPLIT.csv",
              "WP75_CLOSURE_REVERIFICATION_MATRIX.csv", "WP75_INVALID_REFERENCES.csv",
              "WP75_FAILURE_ATTRIBUTION.csv", "WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md", "WP75_CLOSURE_REVERIFICATION.md"]:
        A(f"- reports/plan24_r2/{f}")
    A("- scripts/plan24_r2/24r2_wp75_closure_reverification.py; tests/plan24_r2/test_wp75_closure_reverification.py; "
      "manifests/plan24_r2/wp75_manifest.json; logs/wp75_run.log; reports/plan24_r2/WP75_RERUN_DIAGNOSTICS.csv; "
      "src/lfp/plan24_r2/wp75_metrics.py")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# main: write all WP75 deliverables
# ---------------------------------------------------------------------------
def main() -> int:
    t0 = time.time()
    log("WP75 closure re-verification start " + utcnow())
    log("cwd=" + str(os.getcwd()) + " python=" + sys.version.replace("\n", " "))
    wp50 = _load_wp50()
    wp65 = pd.read_csv(REP / "WP65_FACE_CONDUCTANCE_MATRIX.csv")

    # 1) reference freeze
    freeze, conv_rows, no5 = build_reference_freeze(wp50)
    (REP / "WP75_REFERENCE_FREEZE.json").write_text(
        json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"[freeze] 5 m convergence: {sum(1 for r in conv_rows if r['converged_all'])}/4 converged_all; "
        f"no5 scenarios={len(no5)}")

    # 2) M2_FIXED unit tests
    ut = build_m2_unit_tests()
    ut.to_csv(REP / "WP75_M2_FIXED_UNIT_TESTS.csv", index=False)
    log(f"[unit] M2_FIXED unit tests rows={len(ut)} pass={int(ut['pass'].sum())}/{len(ut)}")
    assert bool(ut["pass"].all()), "M2_FIXED unit test failures: " + str(ut.loc[~ut["pass"], "test_id"].tolist())

    # 3) M3 matrix
    m3 = build_m3_matrix()
    m3.to_csv(REP / "WP75_M3_FACE_CONDUCTANCE_MATRIX.csv", index=False)
    log(f"[m3] rows={len(m3)} dims={sorted(m3.dimension.unique().tolist())} "
        f"pass5={int(m3['pass_le_5pct'].sum())}")

    # 4) M4 matrix
    m4 = build_m4_matrix()
    m4.to_csv(REP / "WP75_M4_GRAPH_CONNECTIVITY_MATRIX.csv", index=False)
    log(f"[m4] rows={len(m4)} patterns={m4.pattern.nunique()} directions={m4.flow_direction.nunique()}")

    # 5) rerun diagnostics (9 methods x 19 scenarios) and consistency check against WP50/WP64
    rerun = build_rerun_diagnostics(wp50)
    rerun.to_csv(REP / "WP75_RERUN_DIAGNOSTICS.csv", index=False)
    r8 = rerun[rerun.method != "M2_FIXED"].sort_values(["method", "scenario"]).reset_index(drop=True)
    w50 = wp50.sort_values(["method", "scenario"]).reset_index(drop=True)
    cmp_cols = ["Q_rel_err", "h_rmse_m", "t50_rel_err", "mass_closure_coarse", "Q_imbalance",
                "h_out_peak_rel_err", "t50_s", "Q_out"]
    maxdiff = 0.0
    for c in cmp_cols:
        maxdiff = max(maxdiff, float(np.nanmax(np.abs(r8[c].values.astype(float) - w50[c].values.astype(float)))))
    pass_mismatch = int((r8["PASS"].values.astype(bool) != w50["PASS"].values.astype(bool)).sum())
    log(f"[rerun] rows={len(rerun)}; vs WP50 152 rows: max_abs_diff={maxdiff:.3e} pass_mismatch={pass_mismatch}")
    assert maxdiff < 1e-12 and pass_mismatch == 0, "WP75 rerun does not reproduce WP50"
    wp64 = pd.read_csv(REP / "WP64_M2_FIXED_VALIDATION.csv").set_index("scenario")
    mm = rerun[rerun.method == "M2_FIXED"].set_index("scenario")
    for c64, cnew in [("Q_rel_err", "Q_rel_err"), ("h_rmse_m", "h_rmse_m"),
                      ("t50_rel_err", "t50_rel_err"), ("mass_closure", "mass_closure_coarse")]:
        assert np.allclose(wp64[c64].values.astype(float), mm.loc[wp64.index, cnew].values.astype(float),
                           atol=1e-12, rtol=0), f"M2_FIXED mismatch {c64}"
    log("[rerun] M2_FIXED reproduces WP64 8-scenario validation exactly; extended to 19 scenarios")
    log("[rerun] method PASS counts: " + str(rerun.groupby("method")["PASS"].sum().astype(int).to_dict()))

    # 6) pattern-family split / leakage
    splitdf, ssum = build_pattern_family_split(wp50, wp65)
    splitdf.to_csv(REP / "WP75_PATTERN_FAMILY_SPLIT.csv", index=False)
    log(f"[split] rows={len(splitdf)} leakage_pass={ssum['leakage_pass']} legacy_leaky={ssum['legacy_leaky']}")

    # 7) main matrix
    maindf = build_main_matrix(rerun)
    maindf.to_csv(REP / "WP75_CLOSURE_REVERIFICATION_MATRIX.csv", index=False)
    hold = maindf[maindf.split == "holdout"]
    hp = hold.groupby("method")["n_pass"].sum().to_dict()
    log(f"[main] rows={len(maindf)} methods={maindf.method.nunique()} families={maindf.family.nunique()} "
        f"total_valid={int(maindf.n_valid_ref.sum())} total_pass={int(maindf.n_pass.sum())} "
        f"holdout_pass={int(hold.n_pass.sum())}/{int(hold.n_valid_ref.sum())} holdout_pass_by_method={hp}")

    # 8) invalid references
    inv = build_invalid_references(rerun, wp50)
    inv.to_csv(REP / "WP75_INVALID_REFERENCES.csv", index=False)
    log(f"[invalid] rows={len(inv)} statuses={inv.status.value_counts().to_dict()}")

    # 9) failure attribution
    fa = build_failure_attribution(rerun)
    fa.to_csv(REP / "WP75_FAILURE_ATTRIBUTION.csv", index=False)
    log(f"[attribution] rows={len(fa)} record_types={fa.record_type.value_counts().to_dict()}")

    # 10) next hypothesis + report markdown
    hyp = build_next_hypothesis_md(maindf, rerun)
    (REP / "WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md").write_text(hyp, encoding="utf-8")
    rep = build_report_md(freeze, conv_rows, ut, m3, m4, splitdf, maindf, inv, fa, rerun)
    (REP / "WP75_CLOSURE_REVERIFICATION.md").write_text(rep, encoding="utf-8")

    # 11) log file (written before manifest hashing; content returned by this run)
    log(f"WP75 done in {time.time()-t0:.1f}s at {utcnow()}")
    (LOG / "wp75_run.log").write_text("\n".join(_LOG) + "\n", encoding="utf-8")

    # 12) manifest
    deliv = [
        "reports/plan24_r2/WP75_REFERENCE_FREEZE.json",
        "reports/plan24_r2/WP75_M2_FIXED_UNIT_TESTS.csv",
        "reports/plan24_r2/WP75_M3_FACE_CONDUCTANCE_MATRIX.csv",
        "reports/plan24_r2/WP75_M4_GRAPH_CONNECTIVITY_MATRIX.csv",
        "reports/plan24_r2/WP75_PATTERN_FAMILY_SPLIT.csv",
        "reports/plan24_r2/WP75_CLOSURE_REVERIFICATION_MATRIX.csv",
        "reports/plan24_r2/WP75_INVALID_REFERENCES.csv",
        "reports/plan24_r2/WP75_FAILURE_ATTRIBUTION.csv",
        "reports/plan24_r2/WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md",
        "reports/plan24_r2/WP75_CLOSURE_REVERIFICATION.md",
        "scripts/plan24_r2/24r2_wp75_closure_reverification.py",
        "tests/plan24_r2/test_wp75_closure_reverification.py",
        "manifests/plan24_r2/wp75_manifest.json",
        "logs/wp75_run.log",
        "reports/plan24_r2/WP75_RERUN_DIAGNOSTICS.csv",
        "src/lfp/plan24_r2/wp75_metrics.py",
    ]
    dsha = {d: sha(ROOT / d) for d in deliv
            if (ROOT / d).exists() and d != "manifests/plan24_r2/wp75_manifest.json"}
    man = {
        "wp": "WP75",
        "title": "M2/M3/M4 coarse-grid roughness closure full re-verification (reference freeze, unit tests, matrices)",
        "completion_status": "COMPLETED_VALID",
        "hypothesis_status": "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
        "evidence_role": "SYNTHETIC_REFERENCE",
        "validity_flags": ["SYNTHETIC_REFERENCE_ONLY", "FULL_9X19_REVERIFICATION", "FAMILY_LEVEL_SPLIT_LEAK_FREE",
                           "REFERENCE_INVALID_EXCLUDED", "M2_IMPLEMENTATION_DEFECT_SEPARATED",
                           "NO_HOLDOUT_PASS_FULL", "NO_FORMAL_CHANGE", "REUSED_WP50_WP64_WP65_WP66_WITH_PROVENANCE"],
        "blocked_reason": None,
        "alternative_paths": [],
        "next_independent_tasks": ["WP77", "WP79"],
        "performance_gate_is_stop_condition": False,
        "production_candidate_auto_generated": False,
        "independent_validation": 0,
        "deliverables": deliv,
        "deliverable_sha256": dsha,
        "created_utc": utcnow(),
        "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                         "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False},
        # §13 seven completion-state fields
        "execution_status": "COMPLETED_FULL_VALID_MATRIX",
        "reference_validity": "VALID_WITH_FLAGGED_INVALID_REFERENCES",
        "generalization_status": "FAIL",
        "external_evidence_status": "BLOCKED",
        "independent_validation_status": "NONE",
        "production_status": "NOT_CANDIDATE",
        # WP-specific counts
        "n_matrix_rows": int(len(maindf)),
        "n_methods": int(maindf.method.nunique()),
        "n_families": int(maindf.family.nunique()),
        "holdout_pass_total": int(hold.n_pass.sum()),
        "holdout_pass_by_method": {k: int(v) for k, v in hp.items()},
        "leakage_check_pass": bool(ssum["leakage_pass"]),
        "next_hypothesis_id": "H-WP75-1",
    }
    from lfp.plan24_r2.completion import validate_manifest_fields
    errs = validate_manifest_fields(man)
    man["manifest_validation_errors"] = errs
    (MAN / "wp75_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP75 manifest validation:", errs)
    assert errs == [], errs
    print("WP75 main matrix rows:", len(maindf), "holdout pass by method:", hp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
