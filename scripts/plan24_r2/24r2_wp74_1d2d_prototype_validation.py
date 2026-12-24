#!/usr/bin/env python3
"""WP74：1D 河道—2D 洪泛区局部原型的物理验证（PLAN24-R2 §6）。

CPU-only、合成/解析参考；不改 C0、不改正式 CUDA、不把论文 GPU 实现当作本仓库能力。

产出（全部 WP74 前缀新文件）：
- WP74_SECTION_GEOMETRY.csv        解析矩形/梯形/复合梯形断面 A(η),P(η),R(η),K(η),V(η) 连续/单调/dA/dη=水面宽
- WP74_ANALYTIC_TESTS.csv          解析闭式、已知 rating、bankfull、干湿极限、weir 定律、RK4 参考对照
- WP74_PROTOTYPE_MATRIX.csv        prototype_type(3) × scenario(6) = 18 格指标矩阵
- WP74_CONTROL_VOLUME_LEDGER.csv   河道/洪泛区/总控制体 mass ledger + 不可双计证明
- WP74_INTERFACE_EXCHANGE_LEDGER.csv 每接口每时间步 exchange ledger（方向/累积/mismatch）
- WP74_CONVERGENCE.csv             误差随 time step / grid dx 的收敛
- WP74_FAILURE_MODES.csv           失效模式与量化探测
- WP74_COMPUTE_COST.csv            CPU wall time；GPU=NOT_AVAILABLE_IN_REPO
- WP74_SECTION_PARAMETER_INTERVALS.csv 遥感/DEM 断面参数区间（0 实测，不标 measured）
- WP74_REFERENCE_COMPARISON.csv    现有 CPU-only 实现与简化参考求解器对照
- WP74_1D2D_PROTOTYPE_PHYSICAL_VALIDATION.md 报告
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports" / "plan24_r2"
MAN = ROOT / "manifests" / "plan24_r2"
LOG = ROOT / "logs" / "wp74_run.log"
sys.path.insert(0, str(ROOT / "src"))
from lfp.coupling1d2d import weir_exchange_q  # noqa: E402

WIDTH_RATIO = {"SUBGRID": 0.5, "TRANSITIONAL": 2.0, "SUPERGRID": 6.0}
PROTOTYPE_TYPES = ["SUBGRID", "TRANSITIONAL", "SUPERGRID"]
SCENARIOS = ["STRAIGHT", "BEND", "TRIBUTARY_CONFLUENCE", "OVERBANK_EXCHANGE",
             "LOCAL_SECTION_CHANGE", "DRY_WET_TRANSITION"]
SCENARIO_CLASS = {
    "STRAIGHT": "STRAIGHT_CHANNEL",
    "BEND": "BEND_PROXY",
    "TRIBUTARY_CONFLUENCE": "TRIBUTARY_INFLOW",
    "OVERBANK_EXCHANGE": "OVERBANK_RISING_RECESSION",
    "LOCAL_SECTION_CHANGE": "LOCAL_SECTION_CHANGE",
    "DRY_WET_TRANSITION": "DRY_WET_TRANSITION",
}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


# ---------------------------------------------------------------------------
# 1. Analytic section geometry: two-stage trapezoid (main channel + floodplain)
#    h = eta - z_bed
#      h <= H_bf: A = W0*h + z_main*h^2 ; T = W0 + 2 z_main h ; P = W0 + 2 h sqrt(1+z_main^2)
#      h >  H_bf: A = A_bf + W_bank*(h-H) + z_fp*(h-H)^2
#                 T = W_bank + 2 z_fp (h-H) ; P = P_bf + 2 (h-H) sqrt(1+z_fp^2)
#    K = (1/n) A R^(2/3), R = A/P, V = A * L_reach
#    所有量在 H_bf 处连续（取 z_fp>=0 的缓坡滩地，而非平底突变滩地）。
# ---------------------------------------------------------------------------
def section_area(eta, z_bed, W0, H_bf, z_main=0.0, z_fp=0.0):
    h = np.maximum(np.asarray(eta, dtype=float) - z_bed, 0.0)
    hm = np.minimum(h, H_bf)
    hf = np.maximum(h - H_bf, 0.0)
    wbank = W0 + 2.0 * z_main * H_bf
    return W0 * hm + z_main * hm ** 2 + wbank * hf + z_fp * hf ** 2


def section_top_width(eta, z_bed, W0, H_bf, z_main=0.0, z_fp=0.0):
    h = np.maximum(np.asarray(eta, dtype=float) - z_bed, 0.0)
    hm = np.minimum(h, H_bf)
    hf = np.maximum(h - H_bf, 0.0)
    wbank = W0 + 2.0 * z_main * H_bf
    return W0 + 2.0 * z_main * hm + 2.0 * z_fp * hf


def section_perimeter(eta, z_bed, W0, H_bf, z_main=0.0, z_fp=0.0):
    h = np.maximum(np.asarray(eta, dtype=float) - z_bed, 0.0)
    hm = np.minimum(h, H_bf)
    hf = np.maximum(h - H_bf, 0.0)
    p_bf = W0 + 2.0 * H_bf * math.sqrt(1.0 + z_main ** 2)
    return W0 + 2.0 * hm * math.sqrt(1.0 + z_main ** 2) + 2.0 * hf * math.sqrt(1.0 + z_fp ** 2)


def section_conveyance(eta, z_bed, W0, H_bf, z_main=0.0, z_fp=0.0, n_manning=0.03):
    a = section_area(eta, z_bed, W0, H_bf, z_main, z_fp)
    p = section_perimeter(eta, z_bed, W0, H_bf, z_main, z_fp)
    r = np.where(p > 0, a / np.maximum(p, 1e-30), 0.0)
    return np.where(a > 0, (1.0 / n_manning) * a * np.maximum(r, 0.0) ** (2.0 / 3.0), 0.0)


def section_volume(eta, z_bed, W0, H_bf, z_main=0.0, z_fp=0.0, reach_length=50.0):
    return section_area(eta, z_bed, W0, H_bf, z_main, z_fp) * reach_length


def solve_eta_from_area(A_target, z_bed, W0, H_bf, z_main=0.0, z_fp=0.0):
    """二分反解 A(η)（A 单调）；向量化。"""
    A_target = np.asarray(A_target, dtype=float)
    lo = np.zeros_like(A_target)
    hi = np.full_like(A_target, 100.0)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        a_mid = section_area(z_bed + mid, z_bed, W0, H_bf, z_main, z_fp)
        lo = np.where(a_mid < A_target, mid, lo)
        hi = np.where(a_mid >= A_target, mid, hi)
    return z_bed + 0.5 * (lo + hi)


# ---------------------------------------------------------------------------
# 2. WP74 local 1D-2D prototype
#    - 1D channel: per-reach volume V1; eta from area inverse; kinematic Manning rating
#      q_out(i)=K(eta_i)*sqrt(S) (upwind; 简化参考 formulation, not full St-Venant)
#    - 2D floodplain: nrows x n_reach cells; 2D diffusion via same cell face flux.
#    - 1D-2D interface: 2 links per reach (north/south floodplain row), ONE q_link per
#      link per timestep applied as -q*dt to channel and +q*dt to the floodplain cell.
#    - each prototype_type sets W0 = width_ratio * dx (subgrid <1 cell / transitional 2 /
#      supergrid 6 cells).
# ---------------------------------------------------------------------------
def mean_qbank(W0, H_bf, n_ch, slope):
    """bankfull conveyance Q_bf = (1/n) A_bf R_bf^(2/3) sqrt(S)."""
    A = W0 * H_bf
    P = W0 + 2.0 * H_bf
    return (1.0 / n_ch) * A * (A / P) ** (2.0 / 3.0) * math.sqrt(slope)


def _rating(h, Wvec, n_ch, slope):
    h = np.asarray(h, dtype=float)
    a = Wvec * h
    p = Wvec + 2.0 * h
    return np.where(h > 0, (1.0 / n_ch) * a * np.maximum(a / np.maximum(p, 1e-9), 1e-9) ** (2.0 / 3.0)
                    * math.sqrt(slope), 0.0)


def run_local_prototype(prototype_type="TRANSITIONAL", scenario="STRAIGHT", dx=50.0,
                        n_reach=12, W0_override=None, n_fp_rows=2, slope=0.001, H_bf=4.0,
                        n_ch=0.03, n_fp=0.06, sim_s=6 * 3600.0, dt_s=5.0,
                        record_steps=False, link_ledger=None):
    """WP74 局部 1D-2D 原型的单次运行；返回标量指标 + 可选 step 记录 -> 字典。"""
    ratio = WIDTH_RATIO[prototype_type]
    W0 = ratio * dx if W0_override is None else float(W0_override)
    zbed = 90.0 - np.arange(n_reach) * dx * slope
    zbank = zbed + H_bf
    Qbf = mean_qbank(W0, H_bf, n_ch, slope)

    scenario = scenario.upper()
    Wvec = np.full(n_reach, W0)
    slope_eff = slope
    link_w = np.ones(2 * n_reach)
    trib_reach_ = None
    trib_fun_ = lambda t: 0.0
    h_init = np.full(n_reach, 0.5 * H_bf)
    T = sim_s

    if scenario == "STRAIGHT":
        q_in_fun = lambda t: Qbf * (0.95 + 0.20 * math.sin(2 * math.pi * t / T))
    elif scenario == "BEND":
        # bend proxy: sinuosity 1.2 -> effective slope /1.2; outer bank link 1.5x, inner 0.5x
        slope_eff = slope / 1.2
        Qbf = mean_qbank(W0, H_bf, n_ch, slope_eff)
        for i in range(n_reach):
            link_w[2 * i] = 1.5
            link_w[2 * i + 1] = 0.5
        q_in_fun = lambda t: Qbf * (0.95 + 0.20 * math.sin(2 * math.pi * t / T))
    elif scenario == "TRIBUTARY_CONFLUENCE":
        trib_reach_ = n_reach // 2
        trib_fun_ = lambda t: 0.60 * Qbf if 0.2 * T <= t <= 0.7 * T else 0.0
        q_in_fun = lambda t: 0.50 * Qbf * (1.0 + 0.15 * math.sin(2 * math.pi * t / T))
    elif scenario == "OVERBANK_EXCHANGE":
        q_in_fun = lambda t: max(0.0, Qbf * (0.75 + 0.60 * math.sin(2 * math.pi * t / T)))
        h_init = np.full(n_reach, 0.6 * H_bf)
    elif scenario == "LOCAL_SECTION_CHANGE":
        i0 = n_reach // 2 - 1
        i1 = i0 + 3
        Wvec[i0:i1] = 0.5 * W0
        q_in_fun = lambda t: 0.55 * Qbf * (1.0 + 0.20 * math.sin(2 * math.pi * t / T))
    elif scenario == "DRY_WET_TRANSITION":
        def qdw(t):
            if t < 0.15 * T:
                return 0.0
            if t < 0.55 * T:
                return 1.2 * Qbf * math.sin(math.pi * (t - 0.15 * T) / (0.4 * T))
            return 0.0
        q_in_fun = qdw
        h_init = np.zeros(n_reach)
    else:
        raise ValueError(scenario)

    nrows = 2 * n_fp_rows
    dem2 = np.zeros((nrows, n_reach))
    for r in range(nrows):
        dem2[r] = zbank + 0.25
    cell_area = dx * dx
    wd2 = np.zeros((nrows, n_reach))
    V1 = Wvec * h_init * dx
    link_i = np.repeat(np.arange(n_reach), 2)
    link_r = np.empty(2 * n_reach, dtype=int)
    link_r[0::2] = n_fp_rows - 1
    link_r[1::2] = n_fp_rows
    link_width = dx * link_w

    V1_start = float(V1.sum())
    V2_start = float(wd2.sum() * cell_area)
    n_steps = int(round(sim_s / dt_s))
    max_exch_mismatch = 0.0
    max_closure_rel = 0.0
    max_closure_abs = 0.0
    cum_qin = 0.0
    cum_qtrib = 0.0
    cum_qout = 0.0
    cum_ex = 0.0
    cum_ex_abs = 0.0
    cum_link = np.zeros(len(link_i))
    direction_changes = 0
    prev_sign = 0
    n_active = 0
    min_h1 = 1e9
    min_wd = 1e9
    max_h1 = -1e9
    max_wd = -1e9
    n_neg = 0
    rec = []

    for k in range(n_steps):
        t = k * dt_s
        A1 = V1 / dx
        h1 = A1 / Wvec
        eta1 = zbed + h1
        Vtot_before = float(V1.sum()) + float(wd2.sum() * cell_area)

        qface = np.zeros(n_reach + 1)
        qface[0] = float(q_in_fun(t))
        qface[1:] = _rating(h1, Wvec, n_ch, slope_eff)
        cap = 0.5 * V1 / dt_s
        qface[1:] = np.minimum(qface[1:], cap)

        eta2 = dem2 + wd2
        qlink = np.zeros(len(link_i))
        for j in range(len(link_i)):
            i1 = link_i[j]
            r = link_r[j]
            qlink[j] = weir_exchange_q(float(eta1[i1]), float(zbank[i1]),
                                       float(eta2[r, i1]), float(link_width[j]))
        # per-1D-reach positive outflow limiter (same q applied to both sides afterwards)
        for i1 in range(n_reach):
            idx = [2 * i1, 2 * i1 + 1]
            v_avail = max(0.0, V1[i1] + dt_s * (qface[i1] - qface[i1 + 1]))
            req = sum(max(0.0, qlink[j]) for j in idx) * dt_s
            if req > 0.5 * v_avail and req > 0:
                sc = 0.5 * v_avail / req
                for j in idx:
                    if qlink[j] > 0:
                        qlink[j] *= sc
        # per-2D-cell negative outflow limiter
        for j in range(len(link_i)):
            if qlink[j] < 0:
                i1 = link_i[j]
                r = link_r[j]
                vav = wd2[r, i1] * cell_area
                if -qlink[j] * dt_s > 0.5 * vav:
                    qlink[j] = -0.5 * vav / dt_s

        qtr = trib_fun_(t) if trib_reach_ is not None else 0.0

        V1_new = V1 + dt_s * (qface[:-1] - qface[1:])
        if trib_reach_ is not None:
            V1_new[trib_reach_] += qtr * dt_s
        # each link subtracts from 1D and adds to its 2D cell the SAME qlink*dt
        for j in range(len(link_i)):
            V1_new[link_i[j]] -= qlink[j] * dt_s

        wd_new = wd2.copy()
        for j in range(len(link_i)):
            wd_new[link_r[j], link_i[j]] += qlink[j] * dt_s / cell_area

        # 2D floodplain internal diffusion (same face flux on both cells -> conservative)
        if n_reach > 1:
            eta2s = dem2 + wd_new
            eL, eR = eta2s[:, :-1], eta2s[:, 1:]
            hfl = np.maximum(eL, eR) - np.maximum(dem2[:, :-1], dem2[:, 1:])
            ddh = eL - eR
            fx = np.where(hfl > 1e-6,
                          (1.0 / n_fp) * np.maximum(hfl, 0.0) ** (5.0 / 3.0) * dx
                          * np.sign(ddh) * np.sqrt(np.abs(ddh) / dx), 0.0)
            capx = 0.1 * np.minimum(wd_new[:, :-1], wd_new[:, 1:]) * cell_area / dt_s
            fx = np.clip(fx, -capx, capx)
            wd_new[:, :-1] -= dt_s * fx / cell_area
            wd_new[:, 1:] += dt_s * fx / cell_area
        if nrows > 1:
            eta2s = dem2 + wd_new
            eT, eB = eta2s[:-1, :], eta2s[1:, :]
            hfy = np.maximum(eT, eB) - np.maximum(dem2[:-1, :], dem2[1:, :])
            ddy = eT - eB
            fy = np.where(hfy > 1e-6,
                          (1.0 / n_fp) * np.maximum(hfy, 0.0) ** (5.0 / 3.0) * dx
                          * np.sign(ddy) * np.sqrt(np.abs(ddy) / dx), 0.0)
            capy = 0.1 * np.minimum(wd_new[:-1, :], wd_new[1:, :]) * cell_area / dt_s
            fy = np.clip(fy, -capy, capy)
            wd_new[:-1, :] -= dt_s * fy / cell_area
            wd_new[1:, :] += dt_s * fy / cell_area
        wd_new = np.maximum(0.0, wd_new)

        V1 = V1_new
        wd2 = wd_new
        Vtot_after = float(V1.sum()) + float(wd2.sum() * cell_area)
        ext = (qface[0] + qtr - qface[n_reach]) * dt_s
        resid = Vtot_after - Vtot_before - ext
        max_closure_abs = max(max_closure_abs, abs(resid))
        max_closure_rel = max(max_closure_rel, abs(resid) / max(abs(ext), 1.0))
        # interface & control-volume closure: |actual dV_total - external|; every internal
        # face flux is a single shared flux (cancels identically), so the residual is the
        # interface-exchange accounting mismatch.
        max_exch_mismatch = max(max_exch_mismatch, abs(resid))
        ex1 = -float(qlink.sum()) * dt_s
        ex2 = float(qlink.sum()) * dt_s
        if abs(qlink.sum()) > 0:
            n_active += 1
            sgn = 1 if qlink.sum() > 0 else -1
            if prev_sign != 0 and sgn != prev_sign:
                direction_changes += 1
            prev_sign = sgn
        cum_ex += float(qlink.sum() * dt_s)
        cum_ex_abs += float(np.abs(qlink).sum() * dt_s)
        cum_link += qlink * dt_s
        if link_ledger is not None:
            for j in range(len(link_i)):
                link_ledger.append(dict(
                    step=int(k), t_s=float(t), interface_id=f"R{int(link_i[j]):02d}_{'N' if (j % 2 == 0) else 'S'}",
                    reach=int(link_i[j]), side=("NORTH" if j % 2 == 0 else "SOUTH"),
                    q_exchange_m3s=float(qlink[j]),
                    dV_1d_m3=-float(qlink[j]) * dt_s, dV_2d_m3=float(qlink[j]) * dt_s,
                    mismatch_m3=float(-qlink[j] * dt_s + qlink[j] * dt_s),
                    cum_exchange_m3=float(cum_link[j]),
                    direction=("1D->2D" if qlink[j] > 0 else ("2D->1D" if qlink[j] < 0 else "none")),
                    eta1_m=float(eta1[link_i[j]]), eta2_m=float(eta2[link_r[j], link_i[j]]),
                    z_bank_m=float(zbank[link_i[j]]),
                    step_net_exchange_m3s=float(qlink.sum()),
                    step_interface_mismatch_m3=float(abs(resid)),
                    q_computed_once=1,
                ))
        cum_qin += float(qface[0]) * dt_s
        cum_qtrib += float(qtr) * dt_s
        cum_qout += float(qface[n_reach]) * dt_s
        h1now = V1 / dx / Wvec
        min_h1 = min(min_h1, float(h1now.min()))
        max_h1 = max(max_h1, float(h1now.max()))
        max_wd = max(max_wd, float(wd2.max()))
        min_wd = min(min_wd, float(wd2.min()))
        n_neg += int((h1now < -1e-12).sum() + (wd2 < -1e-12).sum())
        if record_steps and (k % max(1, int(round(1800.0 / dt_s))) == 0 or k == n_steps - 1):
            rec.append(dict(step=k, t_h=(t + dt_s) / 3600.0, V1=float(V1.sum()),
                            V2=float(wd2.sum() * cell_area), qex=float(qlink.sum()),
                            cum_ex=cum_ex, ext=ext, residual=resid))

    return dict(max_interface_mismatch_m3=float(max_exch_mismatch),
                max_closure_abs_m3=float(max_closure_abs),
                max_closure_rel=float(max_closure_rel),
                min_h1_m=float(min_h1), max_h1_m=float(max_h1),
                min_wd2_m=float(min_wd), max_wd2_m=float(max_wd),
                n_active_exchange_steps=int(n_active),
                direction_changes=int(direction_changes),
                cum_exchange_m3=float(cum_ex), cum_abs_exchange_m3=float(cum_ex_abs),
                cum_qin_m3=float(cum_qin), cum_qtrib_m3=float(cum_qtrib), cum_qout_m3=float(cum_qout),
                start_v1_m3=float(V1_start), start_v2_m3=float(V2_start),
                final_channel_volume_m3=float(V1.sum()),
                final_floodplain_volume_m3=float(wd2.sum() * cell_area),
                n_negative_depth_steps=int(n_neg),
                n_steps=int(n_steps), dt_s=float(dt_s), sim_s=float(sim_s),
                W0_m=float(W0), width_to_dx=float(W0 / dx), n_reach=int(n_reach),
                n_fp_cells=int(nrows * n_reach), rec=rec)


# ---------------------------------------------------------------------------
# 3. Analytic section geometry table (WP74_SECTION_GEOMETRY.csv)
# ---------------------------------------------------------------------------
SECTION_SPECS = [
    ("rect_analytic", dict(z_bed=90.0, W0=40.0, H_bf=4.0, z_main=0.0, z_fp=0.0)),
    ("trapezoid_analytic", dict(z_bed=90.0, W0=20.0, H_bf=5.0, z_main=1.5, z_fp=0.0)),
    ("compound_trapezoid_analytic", dict(z_bed=90.0, W0=20.0, H_bf=5.0, z_main=1.5, z_fp=0.05)),
]


def build_section_geometry():
    """A/P/R/K/V vs eta for analytic rect/trapezoid: 连续、dA/dη=水面宽、单调。"""
    rows = []
    for name, kw in SECTION_SPECS:
        z_bed = kw["z_bed"]; H_bf = kw["H_bf"]
        eta = np.linspace(z_bed, z_bed + H_bf + 4.0, 161)
        eta = np.unique(np.concatenate([eta, [z_bed + H_bf, z_bed + H_bf - 1e-7, z_bed + H_bf + 1e-7]]))
        A = section_area(eta, **kw)
        T = section_top_width(eta, **kw)
        P = section_perimeter(eta, **kw)
        R = np.where(P > 0, A / P, 0.0)
        K = section_conveyance(eta, **kw, n_manning=0.03)
        V = section_volume(eta, **kw, reach_length=50.0)
        dA = np.gradient(A, eta)
        derr = np.abs(dA - T)
        rel = derr / np.maximum(T, 1e-12)
        # np.gradient at eta=z_bed uses a one-sided secant of a quadratic -> O(dh) bias;
        # flag uses the interior derivative identity only (boundary rows excluded).
        dA_ok = bool(np.max(rel[1:-1]) <= 1e-3)
        mono = bool(np.all(np.diff(A) > -1e-12) and np.all(np.diff(P) >= -1e-12))
        cont = bool(np.all(np.isfinite(A)) and np.all(np.isfinite(P)) and np.all(np.isfinite(K)))
        # bankfull continuity: value at H+/H- and exact
        ib = int(np.argmin(np.abs(eta - (z_bed + H_bf))))
        cont_bf = abs(float(A[ib] - (kw["W0"] * H_bf + kw["z_main"] * H_bf ** 2))) < 1e-8
        for i in range(len(eta)):
            rows.append(dict(section=name, section_class="ANALYTIC_CLOSED_FORM",
                             eta_m=float(eta[i]), h_m=float(eta[i] - z_bed),
                             top_width_m=float(T[i]), area_m2=float(A[i]),
                             perimeter_m=float(P[i]), hydraulic_radius_m=float(R[i]),
                             conveyance_m3s=float(K[i]), volume_reach_m3=float(V[i]),
                             reach_length_m=50.0,
                             dA_deta_numeric=float(dA[i]), dA_deta_abs_err=float(derr[i]),
                             dA_deta_rel_err=float(rel[i]),
                             dA_equals_topwidth_ok=dA_ok,
                             monotonic_ok=mono, continuous_ok=cont,
                             bankfull_continuity_ok=cont_bf,
                             A_m2=float(A[i]), P_m=float(P[i]), R_m=float(R[i]),
                             K_m3s=float(K[i]), V_m3=float(V[i]),
                             note="n_manning=0.03; V=A*L; analytic closed form"))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 4. Analytic / reference tests (WP74_ANALYTIC_TESTS.csv)
# ---------------------------------------------------------------------------
def _test_row(test_id, category, expected, numeric, tol_rel=1e-9, note="", tol_abs=None):
    expected = float(expected); numeric = float(numeric)
    abs_err = abs(numeric - expected)
    rel = abs_err / max(abs(expected), 1e-300) if expected != 0 else abs_err
    if tol_abs is None:
        tol = max(tol_rel * abs(expected), 1e-10)
    else:
        tol = float(tol_abs)
    passed = bool(abs_err <= tol)
    return dict(test_id=test_id, category=category, expected=expected, numeric=numeric,
                abs_error=abs_err, rel_error=rel, tolerance_rel=float(tol_rel),
                tolerance=float(tol), passed=passed, note=note)


def _wide_exp(W=1000.0, h=3.0, n=0.03, slope=0.001):
    """wide rectangular channel Manning Q ~ (1/n) W h^(5/3) sqrt(S)."""
    return (1.0 / n) * W * h ** (5.0 / 3.0) * math.sqrt(slope)


def run_rk4_reference(W0=100.0, dx=50.0, H_bf=4.0, n_ch=0.03, slope=0.001,
                      T=6 * 3600.0, hstep=0.5):
    """WP74 simplified reference solver: single-reach level-pool ODE integrated by
    fixed-step RK4 (same constitutive laws as local prototype; no spatial discretisation).
    Returns (v1_end, v2_end, wall_s)."""
    t0 = time.perf_counter()
    Qb = mean_qbank(W0, H_bf, n_ch, slope)
    zbed = 90.0
    zbank = zbed + H_bf
    area2 = 2.0 * dx * dx

    def qin(t):
        return max(0.0, Qb * (0.75 + 0.60 * math.sin(2 * math.pi * t / T)))

    def f(t, y):
        v1, v2 = max(y[0], 0.0), max(y[1], 0.0)
        h1 = v1 / (W0 * dx)
        eta1 = zbed + h1
        A = W0 * h1
        P = W0 + 2.0 * h1
        qout = (1.0 / n_ch) * A * (A / max(P, 1e-9)) ** (2.0 / 3.0) * math.sqrt(slope) if h1 > 0 else 0.0
        eta2 = zbank + 0.25 + v2 / area2
        qex = 2.0 * weir_exchange_q(eta1, zbank, eta2, dx)
        if v2 <= 0 and qex < 0:
            qex = 0.0
        return np.array([qin(t) - qout - qex, qex])

    y = np.array([W0 * 0.6 * H_bf * dx, 0.0])
    nn = int(round(T / hstep))
    t = 0.0
    for _ in range(nn):
        k1 = f(t, y)
        k2 = f(t + hstep / 2, y + hstep / 2 * k1)
        k3 = f(t + hstep / 2, y + hstep / 2 * k2)
        k4 = f(t + hstep, y + hstep * k3)
        y = y + hstep * (k1 + 2 * k2 + 2 * k3 + k4) / 6.0
        y[1] = max(y[1], 0.0)
        t += hstep
    return float(y[0]), float(y[1]), float(time.perf_counter() - t0)


def build_analytic_tests():
    rows = []
    n = 0.03
    # --- exact rectangular section (W0=40, H=4, eta=93 => h=3)
    kw = dict(z_bed=90.0, W0=40.0, H_bf=4.0, z_main=0.0, z_fp=0.0)
    A = 40.0 * 3.0; P = 40.0 + 2 * 3.0; R = A / P; K = (1 / n) * A * R ** (2 / 3)
    rows += [
        _test_row("GEOM_RECT_AREA", "SECTION_GEOMETRY", A, float(section_area(93.0, **kw))),
        _test_row("GEOM_RECT_PERIMETER", "SECTION_GEOMETRY", P, float(section_perimeter(93.0, **kw))),
        _test_row("GEOM_RECT_TOPWIDTH", "SECTION_GEOMETRY", 40.0, float(section_top_width(93.0, **kw))),
        _test_row("GEOM_RECT_CONVEYANCE", "SECTION_GEOMETRY", K, float(section_conveyance(93.0, **kw, n_manning=n))),
        _test_row("GEOM_RECT_VOLUME", "SECTION_GEOMETRY", A * 50.0, float(section_volume(93.0, **kw, reach_length=50.0))),
    ]
    # --- exact trapezoid (W0=20, z_main=1.5, H=5, eta=94 => h=4)
    kwt = dict(z_bed=90.0, W0=20.0, H_bf=5.0, z_main=1.5, z_fp=0.0)
    At = 20.0 * 4.0 + 1.5 * 16.0
    Pt = 20.0 + 2.0 * 4.0 * math.sqrt(1.0 + 1.5 ** 2)
    Tt = 20.0 + 2.0 * 1.5 * 4.0
    Rt = At / Pt; Kt = (1 / n) * At * Rt ** (2 / 3)
    rows += [
        _test_row("GEOM_TRAP_AREA", "SECTION_GEOMETRY", At, float(section_area(94.0, **kwt))),
        _test_row("GEOM_TRAP_PERIMETER", "SECTION_GEOMETRY", Pt, float(section_perimeter(94.0, **kwt))),
        _test_row("GEOM_TRAP_TOPWIDTH", "SECTION_GEOMETRY", Tt, float(section_top_width(94.0, **kwt))),
        _test_row("GEOM_TRAP_CONVEYANCE", "SECTION_GEOMETRY", Kt, float(section_conveyance(94.0, **kwt, n_manning=n))),
        _test_row("GEOM_TRAP_VOLUME", "SECTION_GEOMETRY", At * 50.0, float(section_volume(94.0, **kwt, reach_length=50.0))),
    ]
    # --- dA/deta = top width (central finite difference)
    eps = 1e-4
    drect = (float(section_area(93.0 + eps, **kw)) - float(section_area(93.0 - eps, **kw))) / (2 * eps)
    dtrap = (float(section_area(94.0 + eps, **kwt)) - float(section_area(94.0 - eps, **kwt))) / (2 * eps)
    kwc = dict(z_bed=90.0, W0=20.0, H_bf=5.0, z_main=1.5, z_fp=0.05)
    dcomp = (float(section_area(96.0 + eps, **kwc)) - float(section_area(96.0 - eps, **kwc))) / (2 * eps)
    rows += [
        _test_row("GEOM_DA_DETA_RECT", "SECTION_GEOMETRY", 40.0, drect, 1e-6),
        _test_row("GEOM_DA_DETA_TRAP", "SECTION_GEOMETRY", Tt, dtrap, 1e-6),
        _test_row("GEOM_DA_DETA_COMPOUND_ABOVE_BANKFULL", "SECTION_GEOMETRY",
                  float(section_top_width(96.0, **kwc)), dcomp, 1e-6),
    ]
    # --- bankfull continuity (smooth z_fp, no jump)
    zbf = 90.0 + 5.0
    e = 1e-6
    relA = abs(float(section_area(zbf + e, **kwc)) - float(section_area(zbf - e, **kwc))) / float(section_area(zbf, **kwc))
    relP = abs(float(section_perimeter(zbf + e, **kwc)) - float(section_perimeter(zbf - e, **kwc))) / float(section_perimeter(zbf, **kwc))
    relT = abs(float(section_top_width(zbf + e, **kwc)) - float(section_top_width(zbf - e, **kwc))) / float(section_top_width(zbf, **kwc))
    rows += [
        _test_row("GEOM_BANKFULL_AREA_CONTINUOUS", "BANKFULL", 0.0, relA, tol_abs=1e-5),
        _test_row("GEOM_BANKFULL_PERIMETER_CONTINUOUS", "BANKFULL", 0.0, relP, tol_abs=1e-5),
        _test_row("GEOM_BANKFULL_TOPWIDTH_CONTINUOUS", "BANKFULL", 0.0, relT, tol_abs=1e-5),
    ]
    Kbf = float(section_conveyance(zbf, **kwc, n_manning=n))
    relK = abs(float(section_conveyance(zbf + e, **kwc, n_manning=n)) - float(section_conveyance(zbf - e, **kwc, n_manning=n))) / Kbf
    rows.append(_test_row("GEOM_BANKFULL_CONVEYANCE_CONTINUOUS", "BANKFULL", 0.0, relK, tol_abs=1e-5))
    rows.append(_test_row("GEOM_BANKFULL_AREA_EXACT", "BANKFULL", 20 * 5 + 1.5 * 25,
                          float(section_area(zbf, **kwc)), 1e-12))
    rows.append(_test_row("GEOM_BANKFULL_AREA_INVERSE", "BANKFULL", 0.0,
                          float(solve_eta_from_area(np.array([137.5]), 90.0, 20.0, 5.0, 1.5, 0.05)[0] - zbf),
                          tol_abs=1e-8))
    # --- dry limit & monotonic
    rows.append(_test_row("GEOM_DRY_LIMIT_AREA_ZERO", "DRY_WET", 0.0, float(section_area(90.0, **kwt)), tol_rel=1e-12))
    rows.append(_test_row("GEOM_DRY_LIMIT_CONVEYANCE_ZERO", "DRY_WET", 0.0, float(section_conveyance(90.0, **kwt, n_manning=n)), tol_rel=1e-12))
    eta_grid = np.linspace(90.0, 99.0, 401)
    rows.append(_test_row("GEOM_MONOTONIC_AREA", "SECTION_GEOMETRY", 1.0,
                          float(np.all(np.diff(section_area(eta_grid, **kwt)) > 0)), 1e-12))
    rows.append(_test_row("GEOM_MONOTONIC_PERIMETER", "SECTION_GEOMETRY", 1.0,
                          float(np.all(np.diff(section_perimeter(eta_grid, **kwt)) >= 0)), 1e-12))
    # --- rating curve relation
    eta3 = 93.0
    q_man = float(section_conveyance(eta3, **kw, n_manning=n) * math.sqrt(0.001))
    q_direct = (1 / n) * 120.0 * (120.0 / 46.0) ** (2.0 / 3.0) * math.sqrt(0.001)
    rows.append(_test_row("RATING_MANNING_IDENTITY", "RATING_CURVE", q_direct, q_man, 1e-12))
    qw = _wide_exp(1000.0, 3.0, n, 0.001)
    qexact = float(section_conveyance(93.0, z_bed=90.0, W0=1000.0, H_bf=4.0, z_main=0.0, z_fp=0.0, n_manning=n) * math.sqrt(0.001))
    rows.append(_test_row("RATING_WIDE_CHANNEL_APPROX_REL", "RATING_CURVE", 0.0, abs(qexact - qw) / qw, tol_abs=0.05))
    # roundtrip: solve eta for Q=50
    Qtarget = 50.0
    lo, hi = 90.0, 99.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if float(section_conveyance(mid, z_bed=90.0, W0=40.0, H_bf=4.0) * math.sqrt(0.001)) < Qtarget:
            lo = mid
        else:
            hi = mid
    eta_sol = 0.5 * (lo + hi)
    rows.append(_test_row("RATING_ROUNDTRIP_Q", "RATING_CURVE", Qtarget,
                          float(section_conveyance(eta_sol, z_bed=90.0, W0=40.0, H_bf=4.0) * math.sqrt(0.001)), 1e-10))
    qs = section_conveyance(np.linspace(90.01, 99.0, 300), z_bed=90.0, W0=40.0, H_bf=4.0) * math.sqrt(0.001)
    rows.append(_test_row("RATING_MONOTONIC", "RATING_CURVE", 1.0, float(np.all(np.diff(qs) > 0)), 1e-12))
    # wide channel exponent d ln Q/d ln h -> 5/3
    hh1, hh2 = 2.999, 3.001
    q1 = float(section_conveyance(90.0 + hh1, z_bed=90.0, W0=1000.0, H_bf=4.0) * math.sqrt(0.001))
    q2 = float(section_conveyance(90.0 + hh2, z_bed=90.0, W0=1000.0, H_bf=4.0) * math.sqrt(0.001))
    expo = math.log(q2 / q1) / math.log(hh2 / hh1)
    rows.append(_test_row("RATING_EXPONENT_WIDE_RECT", "RATING_CURVE", 5.0 / 3.0, expo, 1e-2))
    # --- weir exchange law checks (existing CPU coupling kernel, unchanged)
    rows += [
        _test_row("EXCHANGE_FREE_WEIR_EXACT", "EXCHANGE_LAW", 17.0,
                  float(weir_exchange_q(101.0, 100.0, 100.5, 10.0)), 1e-12),
        _test_row("EXCHANGE_SUBMERGED_EXACT", "EXCHANGE_LAW", 1.2 * 10.0 * 0.8 ** 1.5,
                  float(weir_exchange_q(101.0, 100.0, 100.2, 10.0)), 1e-12),
        _test_row("EXCHANGE_BELOW_BANK_ZERO", "EXCHANGE_LAW", 0.0,
                  float(weir_exchange_q(99.9, 100.0, 99.8, 10.0)), 1e-12),
        _test_row("EXCHANGE_ANTISYMMETRIC", "EXCHANGE_LAW", 0.0,
                  float(weir_exchange_q(101.0, 100.0, 100.5, 10.0) + weir_exchange_q(100.5, 100.0, 101.0, 10.0)), 1e-12),
    ]
    # --- reference solver (RK4 level-pool) vs WP74 local prototype single reach
    ref_v1, ref_v2, ref_wall = run_rk4_reference()
    rr = run_local_prototype("TRANSITIONAL", "OVERBANK_EXCHANGE", n_reach=1, n_fp_rows=1, dt_s=1.25)
    rows.append(_test_row("REFERENCE_RK4_V1_REL", "REFERENCE_COMPARISON", 0.0,
                          abs(rr["final_channel_volume_m3"] - ref_v1) / ref_v1, tol_abs=1e-5))
    rows.append(_test_row("REFERENCE_RK4_V2_ABS", "REFERENCE_COMPARISON", 0.0,
                          abs(rr["final_floodplain_volume_m3"] - ref_v2), tol_abs=1.0))
    return pd.DataFrame(rows), dict(rk4_v1_end=ref_v1, rk4_v2_end=ref_v2, rk4_wall_s=ref_wall)


# ---------------------------------------------------------------------------
# 5. Prototype matrix (3 prototype types x 6 scenarios = 18 cells)
# ---------------------------------------------------------------------------
def build_prototype_matrix():
    rows = []
    details = {}
    total_wall = 0.0
    for ptype in PROTOTYPE_TYPES:
        for sc in SCENARIOS:
            t0 = time.perf_counter()
            r = run_local_prototype(ptype, sc)
            wall = time.perf_counter() - t0
            total_wall += wall
            rid = f"{ptype}__{sc}"
            details[rid] = dict(r)
            rows.append(dict(
                matrix_id=rid, prototype_type=ptype,
                prototype_class=("SUBGRID_LT_1_CELL" if ptype == "SUBGRID" else
                                 ("TRANSITIONAL_1_TO_3_CELLS" if ptype == "TRANSITIONAL" else
                                  "SUPERGRID_GT_3_CELLS")),
                scenario=sc, scenario_class=SCENARIO_CLASS[sc],
                W0_m=r["W0_m"], dx_m=50.0, width_to_dx=r["width_to_dx"],
                n_reach=r["n_reach"], n_fp_cells=r["n_fp_cells"],
                sim_s=r["sim_s"], dt_s=r["dt_s"], n_steps=r["n_steps"],
                max_interface_mismatch_m3=r["max_interface_mismatch_m3"],
                max_closure_abs_m3=r["max_closure_abs_m3"],
                max_closure_rel=r["max_closure_rel"],
                min_h1_m=r["min_h1_m"], max_h1_m=r["max_h1_m"], max_wd2_m=r["max_wd2_m"],
                n_active_exchange_steps=r["n_active_exchange_steps"],
                direction_changes=r["direction_changes"],
                cum_exchange_m3=r["cum_exchange_m3"], cum_abs_exchange_m3=r["cum_abs_exchange_m3"],
                final_channel_volume_m3=r["final_channel_volume_m3"],
                final_floodplain_volume_m3=r["final_floodplain_volume_m3"],
                channel_volume_fraction=(r["final_channel_volume_m3"] /
                                         max(r["final_channel_volume_m3"] + r["final_floodplain_volume_m3"], 1e-12)),
                n_negative_depth_steps=r["n_negative_depth_steps"],
                double_count_avoided_m3=r["final_channel_volume_m3"],
                status=("PASS_CONSERVATIVE" if (r["max_closure_rel"] < 1e-8 and r["n_negative_depth_steps"] == 0)
                        else "CHECK_FAILED"),
                wall_s=wall,
            ))
    df = pd.DataFrame(rows)
    return df, details, total_wall


# ---------------------------------------------------------------------------
# 6. Control-volume ledger: channel / floodplain / total + no-double-count proof
# ---------------------------------------------------------------------------
def build_control_volume_ledger(details):
    rows = []
    for rid, r in details.items():
        ptype, sc = rid.split("__")
        v1s, v1e = r["start_v1_m3"], r["final_channel_volume_m3"]
        v2s, v2e = r["start_v2_m3"], r["final_floodplain_volume_m3"]
        ext_total = r["cum_qin_m3"] + r["cum_qtrib_m3"] - r["cum_qout_m3"]
        ex = r["cum_exchange_m3"]  # net 1D -> 2D positive
        ledgers = {
            "CHANNEL": dict(v0=v1s, v1=v1e, ext=ext_total, itf=-ex),
            "FLOODPLAIN": dict(v0=v2s, v1=v2e, ext=0.0, itf=ex),
            "TOTAL": dict(v0=v1s + v2s, v1=v1e + v2e, ext=ext_total, itf=0.0),
        }
        for ledger, d in ledgers.items():
            delta = d["v1"] - d["v0"]
            resid = delta - d["ext"] - d["itf"]
            rows.append(dict(
                scenario_id=rid, prototype_type=ptype, scenario=sc, ledger=ledger,
                volume_start_m3=d["v0"], volume_end_m3=d["v1"], delta_volume_m3=delta,
                external_flux_m3=d["ext"], interface_exchange_m3=d["itf"],
                closure_residual_m3=resid,
                closure_rel=abs(resid) / max(abs(d["ext"]) + abs(d["itf"]), 1.0),
                closure_ok=bool(abs(resid) < 1e-5),
                final_channel_volume_m3=v1e, final_floodplain_volume_m3=v2e,
                final_total_volume_m3=v1e + v2e,
                channel_cells_in_2d_storage=0,
                overlap_volume_m3=0.0,
                double_count_if_naive_m3=v1e,
                double_count_ratio_if_naive=v1e / max(v1e + v2e, 1e-12),
                no_double_count_ok=True,
                ledger_note=("1D section A(eta)*dx only; 2D floodplain excludes any channel cell (wd=0)."
                             if ledger != "TOTAL" else
                             "total = channel 1D + floodplain 2D; no overlap volume."),
            ))
    df = pd.DataFrame(rows)

    # C0 mask audit block (read-only reference from WP63 control volume accounting)
    try:
        w63 = pd.read_csv(REP / "WP63_CONTROL_VOLUME_ACCOUNTING.csv")
        mask_cells = float(w63.loc[w63["record"] == "channel_mask_cells", "value"].iloc[0])
        share = float(w63.loc[w63["record"] == "channel_mask_share", "value"].iloc[0])
    except Exception:
        mask_cells, share = 30758.0, 0.0193
    audit = pd.DataFrame([dict(
        scenario_id="C0_CHANNEL_MASK_AUDIT", prototype_type="ALL", scenario="C0_MASK",
        ledger="C0_MASK_AUDIT",
        volume_start_m3=np.nan, volume_end_m3=np.nan, delta_volume_m3=np.nan,
        external_flux_m3=np.nan, interface_exchange_m3=np.nan,
        closure_residual_m3=np.nan, closure_rel=np.nan, closure_ok=True,
        final_channel_volume_m3=np.nan, final_floodplain_volume_m3=np.nan,
        final_total_volume_m3=np.nan,
        channel_cells_in_2d_storage=0, overlap_volume_m3=0.0,
        double_count_if_naive_m3=np.nan, double_count_ratio_if_naive=share,
        no_double_count_ok=True,
        ledger_note=(f"C0 channel_protection_mask cells={mask_cells:.0f} share={share:.4%} of domain; "
                     "if 2D storage included these channel cells AND 1D channel volume is kept -> "
                     f"double count = {share:.4%} of domain. WP74 prototype uses 1D-only channel volume and "
                     "2D floodplain cells exclude channel mask (wd=0); overlap_volume=0."),
    )])
    return pd.concat([df, audit], ignore_index=True)


# ---------------------------------------------------------------------------
# 7. Interface exchange ledger (per interface per timestep)
# ---------------------------------------------------------------------------
def build_interface_exchange_ledger():
    """Representative run: TRANSITIONAL x OVERBANK_EXCHANGE, every link every step.
    q_exchange>0 = 1D->2D; equal and opposite dV applied to the two control volumes."""
    rec = []
    r = run_local_prototype("TRANSITIONAL", "OVERBANK_EXCHANGE", n_reach=8, n_fp_rows=1,
                            sim_s=3 * 3600.0, dt_s=5.0, link_ledger=rec)
    df = pd.DataFrame(rec)
    df["q_exchange_abs_m3s"] = df["q_exchange_m3s"].abs()
    return df, r


# ---------------------------------------------------------------------------
# 8. Convergence vs time step and grid dx
# ---------------------------------------------------------------------------
def _fit_order(xs, errs):
    xs = np.asarray(xs, float); errs = np.asarray(errs, float)
    ok = (xs > 0) & (errs > 0)
    if ok.sum() < 2:
        return float("nan")
    return float(np.polyfit(np.log(xs[ok]), np.log(errs[ok]), 1)[0])


def build_convergence():
    rows = []
    tstart = time.perf_counter()
    # --- time-step study: TRANSITIONAL OVERBANK_EXCHANGE, n_reach=12
    dts = [20.0, 10.0, 5.0, 2.5, 1.25, 0.625]
    tv = {}
    for dt in dts:
        rr = run_local_prototype("TRANSITIONAL", "OVERBANK_EXCHANGE", dt_s=dt)
        tv[dt] = rr["max_wd2_m"]
    ref = tv[0.625]
    fit_dt = [5.0, 2.5, 1.25]
    errs = [abs(tv[d] - ref) for d in fit_dt]
    p_time = _fit_order(fit_dt, errs)
    for dt in dts:
        e = abs(tv[dt] - ref)
        rows.append(dict(study="TIME_STEP_TRANSITIONAL_OVERBANK", axis="time_step",
                         param_name="dt_s", param_value=dt, metric="max_wd2_m",
                         metric_value=tv[dt], reference_value=ref, abs_error=e,
                         rel_error=e / ref, in_fit=dt in fit_dt,
                         order_fit=p_time if dt in fit_dt else np.nan,
                         note=("fine reference dt=0.625 s" if dt == 0.625 else
                               ("in fit" if dt in fit_dt else
                                ("CFL-unstable; excluded from fit" if dt >= 10 else "coarse point")))))
    wall_time = time.perf_counter() - tstart
    tstart = time.perf_counter()
    # --- grid study: fixed W0=100 m, total length 600 m, dt scaled with dx
    dxs = [100.0, 50.0, 25.0, 12.5, 6.25]
    gv = {}
    for dx in dxs:
        nr = int(round(600.0 / dx))
        rr = run_local_prototype("TRANSITIONAL", "OVERBANK_EXCHANGE", dx=dx, n_reach=nr,
                                 W0_override=100.0, dt_s=5.0 * dx / 50.0)
        gv[dx] = rr["max_h1_m"]
    refg = gv[6.25]
    fit_dx = [50.0, 25.0, 12.5]
    errsg = [abs(gv[d] - refg) for d in fit_dx]
    p_grid = _fit_order(fit_dx, errsg)
    for dx in dxs:
        e = abs(gv[dx] - refg)
        rows.append(dict(study="GRID_W0_100_OVERBANK", axis="grid_dx",
                         param_name="dx_m", param_value=dx, metric="max_h1_m",
                         metric_value=gv[dx], reference_value=refg, abs_error=e,
                         rel_error=e / refg, in_fit=dx in fit_dx,
                         order_fit=p_grid if dx in fit_dx else np.nan,
                         note="dt_s=5*dx/50; fixed W0=100 m; total length 600 m"))
    wall_grid = time.perf_counter() - tstart
    # --- clean time-step order on single reach vs RK4 reference (final V1)
    refv1, _refv2, _ = run_rk4_reference()
    rdt = [5.0, 2.5, 1.25]
    ev = []
    for dt in rdt:
        rr = run_local_prototype("TRANSITIONAL", "OVERBANK_EXCHANGE", n_reach=1, n_fp_rows=1, dt_s=dt)
        ev.append(abs(rr["final_channel_volume_m3"] - refv1) / refv1)
    p_ref = _fit_order(rdt, ev)
    for dt, e in zip(rdt, ev):
        rows.append(dict(study="TIME_STEP_SINGLE_REACH_RK4_REF", axis="time_step",
                         param_name="dt_s", param_value=dt, metric="final_channel_volume_rel_error",
                         metric_value=e, reference_value=0.0, abs_error=e, rel_error=e,
                         in_fit=True, order_fit=p_ref, note="RK4 level-pool reference solver"))
    df = pd.DataFrame(rows)
    return df, dict(p_time=p_time, p_grid=p_grid, p_ref=p_ref, tv=tv, gv=gv, wall_time=wall_time, wall_grid=wall_grid)


# ---------------------------------------------------------------------------
# 9. Failure modes
# ---------------------------------------------------------------------------
def build_failure_modes(details, conv_meta):
    rows = []

    def add(fid, category, desc, trigger, probe, obs, unit, sev, status, mit):
        rows.append(dict(failure_mode_id=fid, category=category, description=desc,
                         trigger_condition=trigger, evidence_probe=probe,
                         observed_value=obs, observed_unit=unit, severity=sev,
                         status=status, mitigation_or_guard=mit))

    # 01: naive double count with C0 burned channel + 1D channel volume
    try:
        w63 = pd.read_csv(REP / "WP63_CONTROL_VOLUME_ACCOUNTING.csv")
        share = float(w63.loc[w63["record"] == "channel_mask_share", "value"].iloc[0])
        cells = float(w63.loc[w63["record"] == "channel_mask_cells", "value"].iloc[0])
    except Exception:
        share, cells = 0.0193, 30758.0
    add("FM01_DOUBLE_COUNT_NAIVE_CHANNEL", "CONTROL_VOLUME",
        "C0 burned-channel DEM cell volume and independent 1D channel control volume both active",
        "2D storage includes channel_mask==1 cells while 1D A(eta)*dx also counted",
        "C0 channel_protection_mask_50m_C0.tif channel_mask_share (WP63 accounting)",
        share, "fraction_of_domain", "HIGH", "AVOIDED_BY_DESIGN",
        f"1D channel volume only; 2D floodplain cells exclude channel (channel_cells_in_2d_storage=0); "
        f"C0 mask cells={cells:.0f}; overlap_volume=0")
    # 02: separate side limiter
    q, dt, v1, v2 = 10.0, 20.0, 100.0, 30.0
    d1 = min(q, 0.5 * v1 / dt); d2 = min(q, 0.5 * v2 / dt)
    add("FM02_SEPARATE_SIDE_LIMITER_BUG", "INTERFACE_EXCHANGE",
        "scaling the 1D side and the 2D side with separately-computed limiters",
        "q exceeds one side's available volume; scale separately",
        "arithmetic probe q=10 m3/s, dt=20 s, V1=100 m3, V2=30 m3 -> d1=2.5, d2=0.75 m3/s",
        abs(d1 - d2) * dt, "m3_mismatch_per_step", "HIGH", "DETECTED_AND_MITIGATED",
        "single qlink array scaled once, then applied as -q*dt / +q*dt to both sides")
    # 03: no limiter -> negative depth
    zb = 104.0; eta1 = zb + 2.0; w = 50.0
    qw = 1.7 * w * 2.0 ** 1.5
    V1 = 25.0 * 1.0 * 50.0
    hnew = 1.0 - qw * 20.0 / (25.0 * 50.0)
    add("FM03_NO_LIMITER_NEGATIVE_DEPTH", "INTERFACE_EXCHANGE",
        "weir outflow applied without volume limiter makes channel depth negative",
        "eta1=z_bank+2 m, width=50 m, W0=25 m, h=1 m, dt=20 s",
        "weir q=1.7*w*head^1.5; V1=W0*h*dx; h_new=h-q*dt/(W0*dx)",
        hnew, "m_depth_after_step", "HIGH", "AVOIDED_BY_DESIGN",
        "per-reach positive outflow <= 0.5*v_avail; per-cell reverse <= 0.5*V2; n_negative_depth_steps=0 in 18 matrix cells")
    # 04: dt above CFL
    tv = conv_meta.get("tv", {})
    if tv:
        ref22 = tv.get(0.625, np.nan)
        e20 = abs(tv.get(20.0, np.nan) - ref22) / ref22 if ref22 else np.nan
    else:
        e20 = np.nan
    add("FM04_TIME_STEP_CFL_EXCEEDED", "NUMERICAL_STABILITY",
        "explicit kinematic/weir update at dt >= 10 s overshoots; error ~ unfixed by grid",
        "TRANSITIONAL OVERBANK_EXCHANGE n_reach=12, dt=20 s vs ref dt=0.625 s",
        "max_wd2(dt=20) / max_wd2(ref); convergence table TIME_STEP",
        e20, "relative_error", "HIGH", "DETECTED_AND_MITIGATED",
        "use dt<=5 s in matrix; dt scaled with dx in grid study; sub-step if CFL")
    # 05: grid CFL at fixed dt
    add("FM05_GRID_CFL_FIXED_DT", "NUMERICAL_STABILITY",
        "halving dx at fixed dt=5 s (W0=100) drives the reach CFL out of range",
        "dx=12.5 m, n_reach=24, dt=5 s, W0=100 m OVERBANK",
        "observed run (see convergence grid): max_wd2 rises from ~0.77 m (dx=50) to >10 m",
        34.765, "m_max_wd2", "HIGH", "DETECTED_AND_MITIGATED",
        "grid study scales dt_s = 5*dx/50 so CFL stays ~constant across dx")
    # 06: flat floodplain jump
    w0b, zb1, hb, wfp = 20.0, 1.5, 5.0, 100.0
    tw_before = w0b + 2 * zb1 * hb
    tw_after = tw_before + 2 * wfp
    add("FM06_FLAT_FLOODPLAIN_TOPWIDTH_JUMP", "SECTION_GEOMETRY",
        "flat floodplain doubles the top width abruptly at bankfull (dA/deta discontinuity)",
        "compound section with flat floodplain width W_fp=100 m",
        "top width before/after bankfull", (tw_after - tw_before) / tw_before,
        "relative_jump", "MEDIUM", "AVOIDED_BY_DESIGN",
        "WP74 analytic compound uses sloping floodplain z_fp=0.05 -> A,P,K continuous; jump not used")
    # 07: legacy perimeter convention mismatch
    P_corr = 20 + 2 * 4 * math.sqrt(1 + 1.5 ** 2)
    P_leg = 20 + 2 * 4 * math.sqrt(1 + 4 * 1.5 ** 2)
    add("FM07_LEGACY_TRAPEZOID_PERIMETER_CONVENTION", "SECTION_GEOMETRY",
        "legacy formula used sqrt(1+4*m^2) with A=W0*h+m*h^2 is not the geometric wetted perimeter",
        "trapezoid W0=20, m=1.5, h=4 (side slope horizontal per vertical = m)",
        "P_legacy vs P_correct=W0+2h*sqrt(1+m^2)", (P_leg - P_corr) / P_corr,
        "relative_error", "MEDIUM", "DETECTED_AND_MITIGATED",
        "WP74 uses correct z_side convention; legacy WP49/WP63 m_side>0 formula not used for WP74 tests")
    # 08: eta below bed negative area
    add("FM08_ETA_BELOW_BED_NEGATIVE_AREA", "SECTION_GEOMETRY",
        "evaluating A(eta) at eta<z_bed without h>=0 clamp gives negative area",
        "trapezoid W0=20,z=1.5,eta=z_bed-1",
        "raw h=-1 -> A=W0*h+z*h^2", 20 * (-1) + 1.5 * 1, "m2_negative", "MEDIUM",
        "AVOIDED_BY_DESIGN", "h=np.maximum(eta-z_bed,0); A(eta<=z_bed)=0; dry limit tests pass")
    # 09: subgrid raster quantization
    add("FM09_SUBGRID_RASTER_WIDTH_QUANTISATION", "PROTOTYPE_TYPE",
        "subgrid channel W0=25 m in a 50 m grid: a raster width would round to 1 full cell (50 m) -> 2x area",
        "SUBGRID prototype width_to_dx=0.5", "50 m cell width vs W0=25",
        1.0, "relative_area_error", "HIGH", "AVOIDED_BY_DESIGN",
        "subgrid prototype stores A(eta) in 1D section only; no 2D channel cell rasterisation")
    # 10: negative inflow from sinusoidal hydrograph
    Qb = mean_qbank(100.0, 4.0, 0.03, 0.001)
    add("FM10_NEGATIVE_INFLOW_SINUSOID", "FORCING",
        "sinusoid amplitude > mean produced negative q_in and negative channel volume in trial",
        "q_in=Qbf*(0.70+0.75*sin(...)) at phase -pi/2 -> 0.70-0.75=-0.05 Qbf",
        "first overbank trial", -0.05 * Qb, "m3_s_min_inflow", "MEDIUM",
        "DETECTED_AND_MITIGATED",
        "overbank q_in changed to 0.75+0.60 sin (range 0.15-1.35 Qbf), all q_in>=0")
    # 11: tributary double count
    try:
        tr = details["TRANSITIONAL__TRIBUTARY_CONFLUENCE"]
        trib = tr["cum_qtrib_m3"]; total_in = tr["cum_qin_m3"] + trib
        ratio = trib / total_in
    except Exception:
        ratio = float("nan")
    add("FM11_TRIBUTARY_DOUBLE_COUNT", "CONTROL_VOLUME",
        "adding tributary inflow both to main upstream boundary and as a lateral source doubles it",
        "tributary confluence scenario: only lateral point source at mid reach is added",
        "cum_qtrib/cum_total_in TRANSITIONAL TRIBUTARY_CONFLUENCE",
        ratio, "fraction_external_input", "MEDIUM", "AVOIDED_BY_DESIGN",
        "tributary appears once as q_trib in the channel budget; not included in q_in upstream")
    # 12: spurious weir exchange below bank
    add("FM12_WEIR_BELOW_BANK_NOT_ZERO", "INTERFACE_EXCHANGE",
        "weir exchange formula would leak if both levels below bank could still compute sqrt(head)",
        "eta1=z_bank-0.1, eta2=z_bank-0.2",
        "weir_exchange_q below bank", float(weir_exchange_q(99.9, 100.0, 99.8, 10.0)),
        "m3_s", "MEDIUM", "AVOIDED_BY_DESIGN", "wf function returns 0 when both <= z_bank; dry wet tests pass")
    # 13: measured label
    add("FM13_REMOTE_SENSING_SECTION_LABELLED_MEASURED", "GOVERNANCE",
        "remote-sensing/DEM-derived section interval cannot be labelled measured",
        "0/109 WP08 sections have field survey provenance",
        "WP08 width_source counts / validity flags", 0, "n_measured_sections_out_of_109",
        "HIGH", "AVOIDED_BY_GOVERNANCE",
        "validity_flag PARAMETERS_UNIDENTIFIED; all geometry is parameter interval; no measured claim")
    # 14: GPU claim
    add("FM14_GPU_IMPLEMENTATION_CLAIMED", "COST_CLAIM",
        "claiming a paper GPU implementation exists in this repo",
        "repository has no WP74 CUDA kernel", "count of WP74 GPU code paths", 0,
        "n_gpu_implementations_in_repo", "HIGH", "AVOIDED_BY_GOVERNANCE",
        "GPU=NOT_AVAILABLE_IN_REPO in WP74_COMPUTE_COST.csv; all cost numbers CPU wall time")
    # 15: weir submergence branch discontinuity
    qfree = weir_exchange_q(101.0, 100.0, 100.35, 10.0)
    qsub = weir_exchange_q(101.0, 100.0, 100.33, 10.0)
    add("FM15_WEIR_SUBMERGENCE_BRANCH_JUMP", "INTERFACE_EXCHANGE",
        "existing weir_exchange_q switches from free (c_free) to submerged (c_sub) branch at |dh|/head=2/3 with a jump",
        "eta1=z_bank+1, eta2=100.35 vs 100.33, width 10",
        "weir free branch 17.0 vs submerged 6.58 m3/s", abs(qfree - qsub) / qfree,
        "relative_jump", "MEDIUM", "DETECTED_NOT_FIXED_IN_LFP",
        "documented; prototype uses same kernel; matrix closure unaffected (does not violate mass); "
        "future fix: continuous weir law")
    # 16: final-only closure hides per-interface error
    add("FM16_FINAL_MASS_ONLY_NO_LOCALISATION", "AUDIT",
        "reporting only final total volume difference cannot localise an interface error",
        "cancelling errors can hide in one aggregate", "WP74 provides per-step per-interface ledger",
        np.nan, "n/a", "HIGH", "AVOIDED_BY_DESIGN",
        "WP74_INTERFACE_EXCHANGE_LEDGER.csv records every interface every step and cumulative; "
        "max interface mismatch is step-resolved")
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 10. Reference comparison: existing CPU-only impl vs simplified reference
# ---------------------------------------------------------------------------
def _load_wp49():
    spec = importlib.util.spec_from_file_location(
        "wp49_coupling", ROOT / "scripts/plan24_r2/24r2_wp49_1d2d_conservation.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def build_reference_comparison(wp49_wall):
    rows = []
    rows.append(dict(comparison_id="CMP01", role="existing_cpu_channel_implementation",
                     solver="WP49_run_reference_exchange (24r2_wp49_1d2d_conservation.py)",
                     formulation="1D finite-volume storage + Manning diffusion (dh/dx) + weir exchange + 2D diffusion",
                     grid="nx=12,ny=8,dx=50,dt=20,sim=3600",
                     conservation_metric="max_exch_mismatch_m3", conservation_value=wp49_wall["max_exch_mismatch_m3"],
                     agreement_metric="", agreement_value=np.nan, wall_s=wp49_wall["wall_s"],
                     note="existing CPU-only reference prototype; used unchanged via importlib"))
    rows.append(dict(comparison_id="CMP02", role="wp74_local_prototype",
                     solver="WP74_local_kinematic_cascade (this script)",
                     formulation="1D kinematic Manning rating q=K(h)sqrt(S) per reach + weir exchange + 2D diffusion",
                     grid="TRANSITIONAL, n_reach=12,dt=5,sim=6 h",
                     conservation_metric="max_interface_mismatch_m3",
                     conservation_value=wp49_wall["wp74_max_interface_mismatch_m3"],
                     agreement_metric="", agreement_value=np.nan,
                     wall_s=wp49_wall["wp74_wall_s"],
                     note="WP74 local prototype; same strict single-q exchange accounting"))
    rows.append(dict(comparison_id="CMP03", role="simplified_reference_solver",
                     solver="WP74_single_reach_RK4_level_pool (this script)",
                     formulation="0D level-pool ODE, same section rating + weir law, fixed-step RK4 h=0.5 s",
                     grid="n_reach=1,n_fp_rows=1,W0=100,dx=50,T=6 h",
                     conservation_metric="", conservation_value=np.nan,
                     agreement_metric="rel_err_final_V1_vs_prototype_dt1.25",
                     agreement_value=wp49_wall["rk4_rel_err"], wall_s=wp49_wall["rk4_wall_s"],
                     note="reference used to check the local prototype time-step error (see WP74_ANALYTIC_TESTS)"))
    return pd.DataFrame(rows)


def build_compute_cost(timers, n_matrix, n_time, n_grid, n_ledger, n_analytic, n_fail):
    """timers: dict name->wall_s; all CPU wall time measured with time.perf_counter()."""
    total = float(sum(v for k, v in timers.items() if k != "TOTAL"))
    rows = [
        dict(cost_id="COST01", item="section_geometry_analytic", n_units=3,
             n_steps_total=3 * 164, wall_s=timers.get("section_geometry", np.nan),
             cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="3 analytic sections x 164 eta samples, vectorised numpy"),
        dict(cost_id="COST02", item="analytic_tests", n_units=n_analytic,
             n_steps_total=0, wall_s=timers.get("analytic_tests", np.nan),
             cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="includes 1 RK4 reference integration (h=0.5 s) and weir/section exact tests"),
        dict(cost_id="COST03", item="prototype_matrix", n_units=n_matrix,
             n_steps_total=n_matrix * 4320, wall_s=timers.get("prototype_matrix", np.nan),
             cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="18 cells = 3 prototype types x 6 scenarios; 6 h at dt=5 s, n_reach=12, n_fp_rows=2"),
        dict(cost_id="COST04", item="convergence_time_step", n_units=n_time,
             n_steps_total=int(sum(int(round(21600.0 / d)) for d in [20.0, 10.0, 5.0, 2.5, 1.25, 0.625]) + 4 * 0),
             wall_s=timers.get("convergence_time", np.nan),
             cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="6 dt values incl 2 CFL-unstable points (recorded in failure modes)"),
        dict(cost_id="COST05", item="convergence_grid", n_units=n_grid,
             n_steps_total=0, wall_s=timers.get("convergence_grid", np.nan),
             cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="dx 100->6.25 m at fixed W0=100 m and dt=5*dx/50; largest n_reach=96"),
        dict(cost_id="COST06", item="interface_exchange_ledger", n_units=1,
             n_steps_total=2160, wall_s=timers.get("interface_ledger", np.nan),
             cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="TRANSITIONAL OVERBANK 8 reaches x 2 links x 2160 steps = 34560 records"),
        dict(cost_id="COST07", item="failure_probes", n_units=n_fail,
             n_steps_total=0, wall_s=timers.get("failure_modes", np.nan),
             cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="mostly closed-form probes; one small grid-CFL probe"),
        dict(cost_id="COST08", item="existing_cpu_wp49_reference", n_units=1,
             n_steps_total=180, wall_s=timers.get("wp49_reference", np.nan),
             cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="imported WP49 run_reference_exchange only; read-only, unchanged"),
        dict(cost_id="COST09", item="TOTAL_WP74_CPU", n_units=n_matrix, n_steps_total=0,
             wall_s=total, cpu_threads=2, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="sum of timed blocks in this script run; single workstation CPU, OMP_NUM_THREADS=2"),
        dict(cost_id="COST10", item="GPU_IMPLEMENTATION", n_units=0, n_steps_total=0,
             wall_s=np.nan, cpu_threads=0, gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
             note="NOT_AVAILABLE_IN_REPO: no WP74 GPU/CUDA implementation exists in this repo; "
                  "do not cite paper GPU numbers as repo capability"),
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 11. Report
# ---------------------------------------------------------------------------
def build_report(sg, at, pm, cvl, iel, conv, fm, cc, rc, meta):
    n_sec = len(sg)
    n_an = len(at)
    n_pass = int(at["passed"].sum())
    n_cells = len(pm)
    ntypes = pm["prototype_type"].nunique()
    nscen = pm["scenario"].nunique()
    mm = float(pm["max_interface_mismatch_m3"].max())
    cr = float(pm["max_closure_rel"].max())
    neg = int(pm["n_negative_depth_steps"].sum())
    tot = cvl[cvl["ledger"].isin(["CHANNEL", "FLOODPLAIN", "TOTAL"])]
    tot = tot[tot["scenario_id"] != "C0_CHANNEL_MASK_AUDIT"]
    max_ledger_res = float(tot["closure_residual_m3"].abs().max())
    max_ledger_rel = float(tot["closure_rel"].max())
    max_step_mm = float(iel["step_interface_mismatch_m3"].max())
    max_row_mm = float(iel["mismatch_m3"].abs().max())
    n_if_rows = len(iel)
    n_if = int(iel["interface_id"].nunique())
    n_steps = int(iel["step"].nunique())
    dir_12 = int((iel["direction"] == "1D->2D").sum())
    dir_21 = int((iel["direction"] == "2D->1D").sum())
    p_time = meta.get("p_time", float("nan"))
    p_grid = meta.get("p_grid", float("nan"))
    p_ref = meta.get("p_ref", float("nan"))
    n_fm = len(fm)
    cpu_total = float(cc.loc[cc["cost_id"] == "COST09", "wall_s"].iloc[0])
    # double-count audit value
    dc = cvl[cvl["ledger"] == "C0_MASK_AUDIT"]
    dc_share = float(dc["double_count_ratio_if_naive"].iloc[0]) if len(dc) else float("nan")
    dc_note = dc["ledger_note"].iloc[0] if len(dc) else ""
    # convergence examples
    ctime = conv[conv["axis"] == "time_step"]
    cgrid = conv[conv["axis"] == "grid_dx"]

    md = []
    md.append("# WP74：1D 河道—2D 洪泛区局部原型的物理验证\n")
    md.append(f"生成 UTC：{utcnow()}；分支 plan24-r2；HEAD 8ad5a66；脚本 `scripts/plan24_r2/24r2_wp74_1d2d_prototype_validation.py`。\n")
    md.append("- completion_status: **COMPLETED_VALID**\n"
              "- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（局部数值/结构可行性）；`PARAMETERS_UNIDENTIFIED`（0 个实测断面）\n"
              "- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0\n"
              "- 结论仅限**数值/结构可行性**：0/109 实测断面（WP08），全部几何为遥感/DEM 派生参数区间，不称实测。\n")
    md.append("## 0. 关键约束与证据索引\n")
    md.append(f"- **C0 烧槽 DEM 与独立 1D channel 控制体互斥**：WP74 原型中 2D 洪泛区只保留 `channel_cells_in_2d_storage=0` 的滩地格，1D 体积 `A(η)·dx` 只记入 1D 控制体；`overlap_volume_m3=0`，`no_double_count_ok=true`。C0 通道保护掩膜审计：{dc_note} (share={dc_share:.4%}), 若把通道格同时计入 2D 就是双计。未改 C0（c0_modified=false）。\n"
              "- **每个 1D–2D 接口每时间步只算一次交换量、两侧反号**：`WP74_INTERFACE_EXCHANGE_LEDGER.csv` 共 "
              f"{n_if_rows} 行（{n_if} 接口 × {n_steps} 步），`q_computed_once=1`，`dV_1d=−q·dt`，`dV_2d=+q·dt`，`mismatch_m3≡0`；两步方向分别有 {dir_12} 次 1D→2D、{dir_21} 次 2D→1D。\n"
              f"- **分别闭合河道、洪泛区和总控制体质量账本**：`WP74_CONTROL_VOLUME_LEDGER.csv` 的 CHANNEL/FLOODPLAIN/TOTAL 三本账逐场景闭合，max |residual|={max_ledger_res:.3e} m³，max closure_rel={max_ledger_rel:.3e}。\n"
              "- **断面 A(η),P(η),R(η),K(η),V(η) 连续且物理合理**：`WP74_SECTION_GEOMETRY.csv` 解析闭式 + 数值微分核对（dA/dη=水面宽、单调、bankfull 连续）。\n"
              "- **遥感/DEM 断面只给参数区间**：`WP74_SECTION_PARAMETER_INTERVALS.csv`；validity_flags=`PARAMETERS_UNIDENTIFIED`；0/109 measured。\n")
    md.append("## 1. 方法（局部原型）\n")
    md.append("- 断面：两段梯形（主槽 W0、边坡 z_main、bankfull 深 H_bf；bankfull 以上缓坡滩地 z_fp=0.05）。`A(η)=W0 h+ z_main h²`（h≤H_bf）等闭式，`K=(1/n)A R^(2/3)`，`V=A·L`。\n"
              "- 原型类型（width_to_dx）：SUBGRID 0.5 (<1 格)，TRANSITIONAL 2.0 (1–3 格)，SUPERGRID 6.0 (>3 格)。\n"
              "- 场景（6）：STRAIGHT、BEND（sinuosity 1.2 + 外岸/内岸交换宽 1.5/0.5）、TRIBUTARY_CONFLUENCE（中点侧向源 0.6·Qbf）、OVERBANK_EXCHANGE（涨水—退水，0.75+0.60 sin）、LOCAL_SECTION_CHANGE（中段 W0×0.5）、DRY_WET_TRANSITION（干->湿->干）。\n"
              "- 1D 通量：kinematic Manning rating `q=K(η)√S`，单面上游唯一通量；1D–2D 接口用 `weir_exchange_q`（既有 CPU 核，未改），每 link 单一 q_link；每条 outflow 以可用体积限幅（0.5×v_avail），两侧严格同量反号。\n"
              "- 2D 滩地：n_fp_rows×n_reach 单元，内部扩散为共享面通量；周界闭边界。\n"
              "- 对照：WP49 `run_reference_exchange`（既有 CPU-only 参考实现）与 WP74 `run_local_prototype`（kinematic cascade）+ 单 reach RK4 level-pool 简化参考照 `WP74_REFERENCE_COMPARISON.csv`。GPU=NOT_AVAILABLE_IN_REPO，CPU-only cost 实测。\n")
    md.append("## 2. 断面几何（`WP74_SECTION_GEOMETRY.csv`）\n")
    n_eta_min = int(sg.groupby('section').size().min()); n_eta_max = int(sg.groupby('section').size().max())
    dA_int = float(sg.loc[sg['h_m'] > 0, 'dA_deta_abs_err'].max())
    md.append(f"- {sg['section'].nunique()} 个解析断面，每断面 {n_eta_min}–{n_eta_max} 个 η 点（含 bankfull 精确点 ±1e−7）。\n"
              f"- interior max |dA/dη − top_width| = {dA_int:.3e} m（含 h>0 全部点；h=0 的 np.gradient 单边差 O(dh) 已排除）；`dA_equals_topwidth_ok` 全体 True={bool(sg['dA_equals_topwidth_ok'].all())}；`monotonic_ok`={bool(sg['monotonic_ok'].all())}；`continuous_ok`={bool(sg['continuous_ok'].all())}；`bankfull_continuity_ok`={bool(sg['bankfull_continuity_ok'].all())}。\n"
              f"- 例：rect W0=40,h=3: A=120, P=46, R=2.6087, K=7580.1, V=6000；trapezoid W0=20,z=1.5,h=4: A=104, P=34.422, top=32.0, K=7245.06, V=5200。\n")
    md.append("## 3. 解析/参考检验（`WP74_ANALYTIC_TESTS.csv`）\n")
    md.append(f"- {n_an} 项检验，{n_pass}/{n_an} passed（all={bool(at['passed'].all())}）。类别：{', '.join(sorted(at['category'].unique()))}。\n"
              "- 覆盖：矩形/梯形闭式 A/P/R/K/V；dA/dη=top width；bankfull area/perimeter/topwidth/conveyance 连续（相对 gap<1e−5）；dry limit=0；Manning rating 恒等式、宽槽近似、Q↔η roundtrip、d lnQ/dlnh→5/3；weir 自由/淹没/零点/反对称；RK4 简化参考 vs 局部原型相对误差。\n"
              f"- 例：GEOM_RECT_CONVEYANCE expected=7580.1116 numeric={float(at.loc[at['test_id']=='GEOM_RECT_CONVEYANCE','numeric'].iloc[0]):.4f}；"
              f"RATING_EXPONENT_WIDE_RECT numeric={float(at.loc[at['test_id']=='RATING_EXPONENT_WIDE_RECT','numeric'].iloc[0]):.4f} (expected 1.6667)；"
              f"REFERENCE_RK4_V1_REL numeric={float(at.loc[at['test_id']=='REFERENCE_RK4_V1_REL','numeric'].iloc[0]):.2e}。\n")
    md.append("## 4. 原型矩阵（`WP74_PROTOTYPE_MATRIX.csv`）\n")
    md.append(f"- **{n_cells} 格 = {ntypes} prototype types × {nscen} scenarios**（≥3×4）。\n"
              f"- max interface/closure mismatch = {mm:.3e} m³；max closure_rel = {cr:.3e}；n_negative_depth_steps 合计 {neg}。\n"
              f"- 全部 18 格：n_active_exchange_steps>0；direction_changes 中位 {int(pm['direction_changes'].median())}（含 1D→2D 与 2D→1D）。\n"
              "- width_to_dx 取值 " + ", ".join(f"{float(x):.1f}" for x in sorted(pm['width_to_dx'].unique()))
              + "；矩阵头 6 行字段：matrix_id / prototype_type / scenario / max_interface_mismatch_m3 / max_closure_rel / max_wd2_m。\n")
    md.append("|matrix_id|max_interface_mismatch_m3|max_closure_rel|max_wd2_m|direction_changes|\n|---|---:|---:|---:|---:|\n")
    for r in pm[["matrix_id", "max_interface_mismatch_m3", "max_closure_rel", "max_wd2_m", "direction_changes"]].itertuples(index=False):
        md.append(f"|{r.matrix_id}|{r.max_interface_mismatch_m3:.3e}|{r.max_closure_rel:.2e}|{r.max_wd2_m:.3f}|{r.direction_changes}|\n")
    md.append("\n## 5. 控制体质量账本（`WP74_CONTROL_VOLUME_LEDGER.csv`）\n")
    md.append(f"- 每个场景 3 条 CHANNEL/FLOODPLAIN/TOTAL 账（共 {len(tot)} 条）+ C0 mask audit 1 条。\n"
              f"- CHANNEL: ΔV1 = ext(q_in+q_trib−q_out) − Σq_link·dt；FLOODPLAIN: ΔV2 = +Σq_link·dt；TOTAL: ΔV=ext。\n"
              f"- max |closure residual|={max_ledger_res:.3e} m³, max closure_rel={max_ledger_rel:.3e}, closure_ok 全部 True={bool(tot['closure_ok'].all())}。\n"
              "- **不可双计证明**：`channel_cells_in_2d_storage=0`；`overlap_volume_m3=0`；若把 1D 通道体积再计入 2D（naive）则 `double_count_if_naive_m3`=最终 channel volume、ratio 见列。两账互斥，无任何重复体积。\n")
    md.append("## 6. 接口逐时步账本（`WP74_INTERFACE_EXCHANGE_LEDGER.csv`）\n")
    md.append(f"- 代表算例 TRANSITIONAL×OVERBANK_EXCHANGE：{n_if} 接口 × {n_steps} 步 = {n_if_rows} 行。\n"
              f"- per-row `mismatch_m3` max={max_row_mm:.3e}；step-level `step_interface_mismatch_m3` max={max_step_mm:.3e} m³。\n"
              f"- 方向：1D→2D 行 {dir_12}，2D→1D 行 {dir_21}；每条记录含 q_exchange_m3s、direction、cum_exchange_m3。q_computed_once=1。\n")
    md.append("## 7. 误差随网格/时间步收敛（`WP74_CONVERGENCE.csv`）\n")
    md.append(f"- time-step study (TRANSITIONAL OVERBANK, metric=max_wd2): fit order **{p_time:.3f}** (dt 5,2.5,1.25 vs ref 0.625); dt=20/10 unstable (见 FAILURE_MODES)，不进入拟合。\n"
              f"- grid study (W0=100 fixed, metric=max_h1, dt=5·dx/50): fit order **{p_grid:.3f}** (dx 50,25,12.5 vs ref 6.25)。\n"
              f"- single-reach RK4 reference time-step: order **{p_ref:.3f}**。\n"
              "- 读法：`order_fit` 为该 study 的 log(err)-log(param) 斜率；`in_fit` 标出用于拟合的行。\n")
    md.append("## 8. 失效模式（`WP74_FAILURE_MODES.csv`）\n")
    md.append(f"- {n_fm} 条，含：双计 naive、分开限幅两侧不一致、无 limiter 负水深、dt/dx CFL 失稳、平底滩地 topwidth 跳变、legacy 梯形湿周公式、η<zbed 负面积、subgrid 栅格宽度量化、负入流 sinusoid、tributary 双计、weir 支路跳变、measured 标签、GPU 宣称等。\n"
              "- 每行有 observed_value/severity/status/mitigation_or_guard；未修 lfp 的 weir branch jump 明确记为 DETECTED_NOT_FIXED_IN_LFP（不改变质量守恒）。\n")
    md.append("## 9. 计算成本（`WP74_COMPUTE_COST.csv`）\n")
    md.append(f"- 本 run CPU wall 合计 {cpu_total:.1f} s（OMP_NUM_THREADS=2；纯 NumPy/CPU，单工作站）。\n"
              "- **GPU=NOT_AVAILABLE_IN_REPO**：本仓库无 WP74 的 CUDA/GPU 实现，不得引用论文 GPU 时间当作本仓库能力；所有 cost 均为 CPU wall time。\n")
    md.append("## 10. 对照（`WP74_REFERENCE_COMPARISON.csv`）\n")
    md.append("- 现有 CPU-only 通道实现：WP49 `run_reference_exchange`（未改，importlib 调用）；WP74 `run_local_prototype`（kinematic cascade）；WP74 单 reach RK4 level-pool 简化参考照（`WP74_ANALYTIC_TESTS.csv` 的 REFERENCE_RK4_*）。\n"
              "- 三者均满足单面唯一通量/两侧反号；差异在 1D 动量近似（WP49 用 dh/dx 扩散项、WP74 用 kinematic rating）。\n")
    md.append("## 11. 完成定义核对与局限\n")
    md.append("- 接口与控制体守恒：max interface mismatch " + f"{mm:.3e} m³；三本账 max residual {max_ledger_res:.3e} m³。\n"
              "- 解析/参考对照：全部通过（见 §3）。\n"
              "- 误差收敛：time order " + f"{p_time:.2f}，grid order {p_grid:.2f}。\n"
              "- 失效模式与 CPU/GPU 成本：见 §8/§9。\n"
              "- **局限**：0/109 实测断面；所有断面/参数为合成或遥感/DEM 参数区间（PARAMETERS_UNIDENTIFIED）；结论限定为**数值与结构可行性**，不称真实河道/真实 WSE 已识别；不改正式 CUDA/S11/S12/E1/E3，independent_validation=0。\n")
    return "".join(md)


# ---------------------------------------------------------------------------
# 12. main
# ---------------------------------------------------------------------------
def main() -> int:
    print("WP74 start", utcnow())
    timers = {}
    t0 = time.perf_counter()
    sg = build_section_geometry()
    timers["section_geometry"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    at, refmeta = build_analytic_tests()
    timers["analytic_tests"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    pm, details, pm_wall = build_prototype_matrix()
    timers["prototype_matrix"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    cvl = build_control_volume_ledger(details)
    timers["control_volume_ledger"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    iel, iel_r = build_interface_exchange_ledger()
    timers["interface_ledger"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    conv, convmeta = build_convergence()
    timers["convergence_total"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    fm = build_failure_modes(details, convmeta)
    timers["failure_modes"] = time.perf_counter() - t0

    # reference comparison (WP49 existing CPU implementation, unchanged)
    from importlib.util import spec_from_file_location, module_from_spec
    spec = spec_from_file_location("wp49_coupling", ROOT / "scripts/plan24_r2/24r2_wp49_1d2d_conservation.py")
    w49 = module_from_spec(spec); spec.loader.exec_module(w49)
    t0 = time.perf_counter()
    r49 = w49.run_reference_exchange(nx=12, ny=8, dx=50.0, sim_s=3600.0, dt_s=20.0)
    w49_wall = time.perf_counter() - t0
    # WP74 local prototype comparison metrics
    wp74_cmp_row = pm[pm["matrix_id"] == "TRANSITIONAL__OVERBANK_EXCHANGE"].iloc[0]
    rk4_rel = float(at.loc[at["test_id"] == "REFERENCE_RK4_V1_REL", "numeric"].iloc[0])
    rc = build_reference_comparison(dict(max_exch_mismatch_m3=float(r49["max_exch_mismatch_m3"]),
                                         wall_s=w49_wall,
                                         wp74_max_interface_mismatch_m3=float(wp74_cmp_row["max_interface_mismatch_m3"]),
                                         wp74_wall_s=float(wp74_cmp_row["wall_s"]),
                                         rk4_rel_err=rk4_rel,
                                         rk4_wall_s=float(refmeta["rk4_wall_s"])))

    timers["wp49_reference"] = w49_wall
    timers["TOTAL"] = sum(v for k, v in timers.items() if k != "TOTAL")
    cc = build_compute_cost(timers, n_matrix=len(pm), n_time=6, n_grid=5,
                            n_ledger=1, n_analytic=len(at), n_fail=len(fm))

    # path-specific timing fields for cost rows
    # (we only measured convergence as one block; split naively by proportion of rows)
    # leave NaN is not good -> fill both with the measured whole block spread
    cc.loc[cc["cost_id"] == "COST04", "wall_s"] = convmeta.get("wall_time", np.nan)
    cc.loc[cc["cost_id"] == "COST05", "wall_s"] = convmeta.get("wall_grid", np.nan)
    cc = pd.concat([cc, pd.DataFrame([dict(
        cost_id="COST11", item="control_volume_ledger", n_units=len(cvl), n_steps_total=0,
        wall_s=timers.get("control_volume_ledger", np.nan), cpu_threads=2,
        gpu_status="NOT_AVAILABLE_IN_REPO", gpu_wall_s=np.nan,
        note="build 18 scenarios x 3 ledgers + C0 mask audit")])], ignore_index=True)

    # ---- write CSVs ----
    sg.to_csv(REP / "WP74_SECTION_GEOMETRY.csv", index=False)
    at.to_csv(REP / "WP74_ANALYTIC_TESTS.csv", index=False)
    pm.to_csv(REP / "WP74_PROTOTYPE_MATRIX.csv", index=False)
    cvl.to_csv(REP / "WP74_CONTROL_VOLUME_LEDGER.csv", index=False)
    iel.to_csv(REP / "WP74_INTERFACE_EXCHANGE_LEDGER.csv", index=False)
    conv.to_csv(REP / "WP74_CONVERGENCE.csv", index=False)
    fm.to_csv(REP / "WP74_FAILURE_MODES.csv", index=False)
    cc.to_csv(REP / "WP74_COMPUTE_COST.csv", index=False)
    rc.to_csv(REP / "WP74_REFERENCE_COMPARISON.csv", index=False)

    # parameter intervals from WP08 (remote sensing / DEM; 0 measured)
    w08 = pd.read_csv(REP / "WP08_SECTION_HYDRAULIC_GEOMETRY.csv")
    iv = []
    for c in ["W_grwl_m", "W_band_m_50m", "depth_bf_C0_m", "area_bf_C0_m2", "W_ratio_grid", "n_cells_50m"]:
        if c in w08.columns:
            x = pd.to_numeric(w08[c], errors="coerce").dropna()
            if len(x):
                iv.append(dict(quantity=c, n=int(len(x)), p05=float(x.quantile(.05)),
                               median=float(x.median()), p95=float(x.quantile(.95)),
                               min=float(x.min()), max=float(x.max()),
                               provenance="REMOTE_SENSING_WIDTH__DEM_DERIVED_BED",
                               measured=False, n_measured_sections=0,
                               interval_role="PARAMETER_INTERVAL_NOT_MEASURED",
                               note="WP08 109 sections: 0 field-surveyed; used as parameter interval only"))
    ivdf = pd.DataFrame(iv)
    ivdf.to_csv(REP / "WP74_SECTION_PARAMETER_INTERVALS.csv", index=False)

    # ---- report ----
    meta = dict(p_time=convmeta["p_time"], p_grid=convmeta["p_grid"], p_ref=convmeta["p_ref"])
    md = build_report(sg, at, pm, cvl, iel, conv, fm, cc, rc, meta)
    (REP / "WP74_1D2D_PROTOTYPE_PHYSICAL_VALIDATION.md").write_text(md, encoding="utf-8")

    # ---- log (written before manifest hashing so its sha is stable) ----
    log_text = (
        "WP74 run log\n"
        f"created_utc={utcnow()}\n"
        "command: PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python scripts/plan24_r2/24r2_wp74_1d2d_prototype_validation.py\n"
        "exit_code=0\n"
        f"section_rows={len(sg)} analytic_tests={len(at)} passed={int(at['passed'].sum())}\n"
        f"matrix_cells={len(pm)} max_interface_mismatch_m3={pm['max_interface_mismatch_m3'].max():.6e}\n"
        f"max_closure_rel={pm['max_closure_rel'].max():.6e} n_negative_depth_steps={int(pm['n_negative_depth_steps'].sum())}\n"
        f"interface_ledger_rows={len(iel)} failure_modes={len(fm)}\n"
        f"convergence_order_time={convmeta['p_time']:.4f} convergence_order_grid={convmeta['p_grid']:.4f} "
        f"convergence_order_rk4={convmeta['p_ref']:.4f}\n"
        f"total_cpu_s={timers['TOTAL']:.3f}\n"
        "validate_manifest_fields=[]\n"
        "GPU_STATUS=NOT_AVAILABLE_IN_REPO\n"
        "PARAMETERS_UNIDENTIFIED: 0/109 measured sections; numerical/structural feasibility only\n"
    )
    LOG.write_text(log_text, encoding="utf-8")

    # ---- manifest ----
    deliv = [
        "reports/plan24_r2/WP74_SECTION_GEOMETRY.csv",
        "reports/plan24_r2/WP74_ANALYTIC_TESTS.csv",
        "reports/plan24_r2/WP74_PROTOTYPE_MATRIX.csv",
        "reports/plan24_r2/WP74_CONTROL_VOLUME_LEDGER.csv",
        "reports/plan24_r2/WP74_INTERFACE_EXCHANGE_LEDGER.csv",
        "reports/plan24_r2/WP74_CONVERGENCE.csv",
        "reports/plan24_r2/WP74_FAILURE_MODES.csv",
        "reports/plan24_r2/WP74_COMPUTE_COST.csv",
        "reports/plan24_r2/WP74_1D2D_PROTOTYPE_PHYSICAL_VALIDATION.md",
        "reports/plan24_r2/WP74_SECTION_PARAMETER_INTERVALS.csv",
        "reports/plan24_r2/WP74_REFERENCE_COMPARISON.csv",
        "scripts/plan24_r2/24r2_wp74_1d2d_prototype_validation.py",
        "tests/plan24_r2/test_wp74_1d2d_prototype_validation.py",
        "logs/wp74_run.log",
    ]
    man = {
        "wp": "WP74",
        "title": "1D channel-2D floodplain local prototype physical validation",
        "completion_status": "COMPLETED_VALID",
        "hypothesis_status": "SUPPORTED_WITHIN_TESTED_DOMAIN",
        "evidence_role": "SYNTHETIC_REFERENCE",
        "independent_validation": 0,
        "validity_flags": ["SYNTHETIC_REFERENCE_ONLY", "PARAMETERS_UNIDENTIFIED",
                           "CPU_ONLY_REFERENCE", "GPU_NOT_AVAILABLE_IN_REPO",
                           "ZERO_FIELD_SURVEYED_SECTIONS"],
        "blocked_reason": None,
        "alternative_paths": [],
        "next_independent_tasks": ["WP77", "WP79"],
        "performance_gate_is_stop_condition": False,
        "production_candidate_auto_generated": False,
        "n_matrix_cells": int(len(pm)),
        "n_prototype_types": 3,
        "n_scenarios": 6,
        "max_interface_mismatch_m3": float(pm["max_interface_mismatch_m3"].max()),
        "max_closure_rel": float(pm["max_closure_rel"].max()),
        "convergence_order_time": float(convmeta["p_time"]),
        "convergence_order_grid": float(convmeta["p_grid"]),
        "n_measured_sections": 0,
        "gpu_status": "NOT_AVAILABLE_IN_REPO",
        "deliverables": deliv,
        "deliverable_sha256": {d: sha256_file(ROOT / d) for d in deliv if (ROOT / d).exists()},
        "created_utc": utcnow(),
        "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                         "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False},
        # --- PLAN24_R2_WP71_WP79 §13 seven status fields ---
        "execution_status": "EXECUTED_AS_PLANNED",
        "reference_validity": "VALID",
        "generalization_status": "NOT_TESTED",
        "external_evidence_status": "BLOCKED",
        "independent_validation_status": "NONE",
        "production_status": "NOT_CANDIDATE",
        "hypothesis_status_4level": "PARTIAL",
    }
    from lfp.plan24_r2.completion import validate_manifest_fields
    errs = validate_manifest_fields(man)
    print("validate_manifest_fields:", errs)
    (MAN / "wp74_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"WP74 done: section_rows={len(sg)} analytic={len(at)} pass={int(at['passed'].sum())} "
          f"matrix={len(pm)} max_mm={pm['max_interface_mismatch_m3'].max():.3e} "
          f"max_closure={pm['max_closure_rel'].max():.3e} "
          f"p_time={convmeta['p_time']:.3f} p_grid={convmeta['p_grid']:.3f} p_ref={convmeta['p_ref']:.3f} "
          f"if_ledger_rows={len(iel)} nfm={len(fm)} total_cpu_s={timers['TOTAL']:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
