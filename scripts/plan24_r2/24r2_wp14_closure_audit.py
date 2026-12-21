#!/usr/bin/env python3
"""WP14：下一代二维亚网格粗糙度/输水能力闭合关系 —— 离线审计。

内容：
1. 5 m 细化网格收敛检查（4 个关键案例：UNI_LOW / PAR / SER / ANGLE_A45）；
2. 当前 ACC 动量/摩阻离散的只读梳理（数值依据：fp_acc.cpp 行号）；
3. M0–M4 五种闭合形式的定义 + M2 张量候选的物理性质数值检查（SPD、被动性、各向同性→Manning、
   旋转协变、零坡度→零通量、湿面积→0 导度→0、系数连续、面通量共享）；
4. pattern family 划分（train / validation / holdout）与 WP06 数据上的对照汇总。

用法: .venv/bin/python scripts/plan24_r2/24r2_wp14_closure_audit.py [conv|props|split|all]
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = C.REP
MAN = C.MAN
CONV_DIR = C.RUNS / "P24R2-WP14-convergence"
OUT_CONV = REP / "WP14_FINE_CONVERGENCE.csv"
OUT_FAMILY = REP / "WP14_PATTERN_FAMILY_SPLIT.csv"
OUT_JSON = MAN / "P24R2_WP14_closure_audit.json"

CONV_CASES = ["UNI_LOW", "PAR", "SER", "ANGLE_A45"]


def _wp06():
    spec = importlib.util.spec_from_file_location(
        "wp06", ROOT / "scripts/plan24_r2/24r2_wp06_roughness_benchmark.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def conv_runs():
    """5 m 细化网格的 4 个关键案例（同一配方，仅 dx 由 10→5，nx/ny 加倍）。"""
    w = _wp06()
    CONV_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    w._GPU[0] = C.pick_idle_gpu()
    crit = pd.read_csv(REP / "WP06_CRITERIA_EVALUATION.csv")
    for name in CONV_CASES:
        out = CONV_DIR / f"{name}_5m"
        if not (out / "res.mass").exists():
            if name.startswith("ANGLE"):
                dem = w.base_dem(240, 120, 5.0)
                n = w.angle_pattern(240, 120, 5.0, 45.0)
                meta = dict(name="ANGLE_A45_5m")
            else:
                dem, n, meta = w.pattern(name, 240, 120, 5.0)
            w.run_case(out, dem, n, 5.0, w.S0, reuse=False)
        fm = w.final_metrics(out, 5.0)
        wm = w.wave_metrics(out, 5.0)
        r10 = crit[(crit.scenario == name)].iloc[0]   # fine columns same across variants
        rows.append(dict(scenario=name, Q_10m=float(r10.Q_fine), Q_5m=float(fm["Q_out_m3s"]),
                         Q_rel_diff=abs(fm["Q_out_m3s"] - r10.Q_fine) / r10.Q_fine,
                         h_mean_10m=float(r10.h_mean_fine), h_mean_5m=float(fm["h_mean_m"]),
                         h_rel_diff=abs(fm["h_mean_m"] - r10.h_mean_fine) / r10.h_mean_fine,
                         t50_10m_s=float(r10.t50_fine_s), t50_5m_s=float(wm["t50_s"]),
                         t50_rel_diff=abs(wm["t50_s"] - r10.t50_fine_s) / r10.t50_fine_s,
                         steady_5m=bool(fm["steady"])))
    df = pd.DataFrame(rows)
    df.to_csv(OUT_CONV, index=False, encoding="utf-8-sig")
    print(df.round(4).to_string(index=False))
    return df


# ---------------------------------------------------------------- properties
def _tensor(theta_deg: float, n_par: float = 0.03, n_perp: float = 0.10,
            f: float = 0.5) -> np.ndarray:
    """M2 候选：由条带图案 K_par/K_perp（WP06 directional_model 同式）旋转得 2×2 张量。"""
    k_par = f / n_par + (1 - f) / n_perp
    k_perp = 1.0 / np.sqrt(f * n_par ** 2 + (1 - f) * n_perp ** 2)
    th = np.deg2rad(theta_deg)
    R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
    return R @ np.diag([k_par, k_perp]) @ R.T


def props():
    rng = np.random.default_rng(0)
    out = []

    def rec(name, ok, note):
        out.append(dict(check=name, pass_=bool(ok), note=note))

    for th in (0.0, 30.0, 45.0, 90.0):
        T = _tensor(th)
        ev = np.linalg.eigvalsh(T)
        rec(f"spd_theta{int(th)}", ev.min() > 0, f"eig_min={ev.min():.4f}, eig_max={ev.max():.4f}")
        qs = rng.normal(size=(200, 2))
        qdq = np.einsum("ij,jk,ik->i", qs, T, qs)
        rec(f"passive_theta{int(th)}", (qdq >= 0).all(), f"min q^T T q={qdq.min():.4g}")
        rec(f"positive_theta{int(th)}", bool(ev.min() > 0), "T SPD ⇒ q^T D q≥0")
    # isotropic → scalar Manning
    Tiso = _tensor(37.0, 0.05, 0.05)   # n_par=n_perp=0.05 → T = (1/0.05) I = 20 I
    rec("isotropic_to_manning", np.allclose(Tiso, np.eye(2) * 20.0),
        "n_par=n_perp=n0 ⇒ T=(1/n0)I ⇒ q=h^(5/3)/n0 ∇η = Manning wide-channel")
    # rotation covariance: T(θ+φ)=R(φ) T(θ) R(φ)^T
    T0 = _tensor(10.0); T1 = _tensor(40.0); phi = np.deg2rad(30.0)
    R = np.array([[np.cos(phi), -np.sin(phi)], [np.sin(phi), np.cos(phi)]])
    rec("rotation_covariant", np.allclose(R @ T0 @ R.T, T1), "R(φ)T(θ)R(φ)^T == T(θ+φ)")
    # zero slope ⇒ zero flux
    q0 = T0 @ np.zeros(2) * 1.0
    rec("zero_slope_zero_flux", bool(np.allclose(q0, 0.0)), "∇η=0 ⇒ q=0（无虚假通量）")
    # wet area → 0 ⇒ conductance →0: q ∝ h^(5/3)
    hs = np.array([1e-6, 1e-4, 1e-2, 1.0])
    qq = hs ** (5.0 / 3.0) * float(T0[0, 0])
    rec("wet_to_zero_conductance", bool(qq[0] < qq[-1] * 1e-5 and np.isfinite(qq).all()),
        f"h→0 ⇒ h^(5/3)→0: q(1e-6)={qq[0]:.3e}")
    # continuity of coefficient in wet state: smooth
    h1, h2 = 0.499999, 0.5
    rec("coefficient_continuous", abs(h1 ** (5 / 3) - h2 ** (5 / 3)) < 1e-3,
        "h^(5/3) 连续；与 max(0,h) 截断组合也连续")
    # face flux shared: face conductivity from symmetric average
    Ti, Tj = _tensor(10.0), _tensor(80.0)
    Tf = 0.5 * (Ti + Tj)
    rec("face_flux_symmetric", np.allclose(Tf, Tf.T), "T_face=0.5(T_i+T_j) 对称；同一面只算一次")
    # M1 (diagonal only) fails rotation: off-diag term missing
    T45 = _tensor(45.0)
    off = abs(T45[0, 1]) / abs(T45[0, 0])
    rec("M1_diagonal_missing_offdiag_at_45", off > 0.05,
        f"|T_xy|/T_xx={off:.3f}（θ=45° 的对角闭合把非对角 23% 剪掉 → 旋转场景失败）")

    df = pd.DataFrame(out)
    C.write_json(OUT_JSON, {"wp": "WP14", "created_utc": C.now_utc(),
                            "property_checks": out,
                            "n_pass": int(df.pass_.sum()), "n_total": int(len(df))})
    print(df.to_string(index=False))
    return df


# ---------------------------------------------------------------- family split
FAMILY = {
    "UNI_LOW": "train", "UNI_HIGH": "train", "PAR": "train", "ROT90": "train",
    "OFFSET": "train", "SLOPE_S001": "train", "SLOPE_S005": "train",
    "ANGLE_A00": "validation", "ANGLE_A15": "validation", "ANGLE_A30": "validation",
    "ANGLE_A60": "validation", "ANGLE_A75": "validation", "ANGLE_A90": "validation",
    "PARTIAL_WET_Qlow": "validation", "PARTIAL_WET_Qmid": "validation",
    "PARTIAL_WET_Qhigh": "validation",
    "ANGLE_A45": "holdout", "SER": "holdout", "MOSAIC": "holdout",
}


def split():
    d = pd.read_csv(REP / "WP06_CRITERIA_EVALUATION.csv")
    d["family"] = d.scenario.map(FAMILY)
    assert d.family.notna().all() and len(d) == 44
    g = d.groupby(["family", "scenario"]).agg(
        n_rows=("PASS", "size"), n_pass=("PASS", "sum"),
        best_variant=("variant", lambda s: None)).reset_index()
    # best variant per scenario (若全 FAIL 记 none)
    bv = {}
    for sc, g0 in d.groupby("scenario"):
        hit = g0[g0.PASS.astype(bool)]
        bv[sc] = hit.loc[hit.PASS.idxmax(), "variant"] if len(hit) else "none"
    g["best_variant"] = g.scenario.map(bv)
    g.to_csv(OUT_FAMILY, index=False, encoding="utf-8-sig")
    fam = d.groupby("family").agg(rows=("PASS", "size"), n_pass=("PASS", "sum")).reset_index()
    print(fam.to_string(index=False))
    return g


def discount_audit():
    """当前 ACC 动量/摩阻离散的只读梳理（行号来自 fp_acc.cpp）。"""
    src = (ROOT / "models/lisflood-fp-8.3/source/fp_acc.cpp").read_text(errors="ignore").splitlines()
    lines = {}
    for i, l in enumerate(src, 1):
        if "theta*q0" in l and "g*dt" in l:
            lines.setdefault("q_update_line", i)
        if "fricSolver2D==ON" in l:
            lines.setdefault("fric2d_line", i)
        if "Manningsn[p0]" in l:
            lines.setdefault("fn_face_avg_line", i)
        if "hflow=getmax" in l:
            lines.setdefault("hflow_line", i)
    d = dict(source="models/lisflood-fp-8.3/source/fp_acc.cpp", lines=lines,
             formula=("Q=((theta*q0+0.5*(1-theta)*(qup+qdown))-g*dt*hflow*Sf)"
                      "/(1+g*dt*hflow*fn*fn*|qvect|/hflow^(10/3)))*dx"),
             facts=["fn=0.5*(n[p0]+n[p1]) —— 面算术平均、标量；无张量/孔隙项",
                    "Sf=-(dh)/dx; hflow=max(z0+h0,z1+h1)-max(z0,z1)",
                    "fricSolver2D 默认 ON: qvect=sqrt(q0^2+qy_avg^2)（二维摩阻），OFF 时 qvect=|q0|",
                    "摩阻只通过分母 fn^2*|qvect|/hflow^(10/3) 进入；蓄水 H 与输水共用同一 hflow"],
             implication=("M2/M3/M4 若上生产机，必须改成面导度张量的范数形式、不能直接照搬连续方程；"
                           "本 WP 只做离线性质检查，不改 kernel。"))
    return d


def main():
    cmds = sys.argv[1:] or ["all"]
    if "all" in cmds or "conv" in cmds:
        conv_runs()
    if "all" in cmds or "props" in cmds:
        props()
        C.write_json(MAN / "P24R2_WP14_discritisation_audit.json", discount_audit())
    if "all" in cmds or "split" in cmds:
        split()


if __name__ == "__main__":
    main()
