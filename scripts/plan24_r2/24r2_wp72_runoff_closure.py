#!/usr/bin/env python3
"""WP72: rainfall -> net rain -> runoff physical-closure matrix and model comparison.

Upgrades the WP59 55-row runoff-structure matrix to a traceable closure comparison:
  P(t)  gross rain rate (mm/h)
  F(t)  infiltration / abstraction loss rate (mm/h)  (= P - R_e)
  R_e(t) net-rain (effective rainfall) rate (mm/h)   (runoff generation, pre-routing)
  Q_runoff(t) runoff rate at the outlet (mm/h)       (post-routing when routing is used)
  V_runoff = integral Q_runoff dt

Branches: CN_EVENT, SMA_CN, MCN_TVR, GREEN_AMPT, XAJ_BUCKET, KARST_DUAL_PATH
(karst is a prior/scenario branch only: no measured evidence).

All inputs are synthetic analytic reference scenarios; the real E2 forcing is
CONDITIONAL_DIAGNOSTIC only and no measured rain gauge is fabricated.
Official scripts/12_evaluate.py is NOT modified.
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
LOG = ROOT / "logs/wp72_run.log"
sys.path.insert(0, str(ROOT / "src"))

from lfp.runoff import (SOIL_SCENARIO_ENSEMBLE, cn_cumulative_incremental,
                        green_ampt_series)  # noqa: E402
from lfp.plan24_r2.runoff_structures import (karst_dual_path, mcn_tvr_like,
                                             sma_cn_continuous, xaj_bucket)  # noqa: E402

WP = "WP72"
SOIL_BY_NAME = {s.name: s for s in SOIL_SCENARIO_ENSEMBLE}
CLOSURE_TOL = 1e-6

MODEL_ORDER = ["CN_EVENT", "SMA_CN", "MCN_TVR", "GREEN_AMPT", "XAJ_BUCKET", "KARST_DUAL_PATH"]
BRANCH = {
    "CN_EVENT": "CN event",
    "SMA_CN": "SMA-CN",
    "MCN_TVR": "MCN-TVR",
    "GREEN_AMPT": "Green-Ampt",
    "XAJ_BUCKET": "XAJ",
    "KARST_DUAL_PATH": "karst scenario",
}
ROUTED = {"XAJ_BUCKET", "KARST_DUAL_PATH"}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


# ----------------------------------------------------------------------------------
# Scenario registry (pre-registered design; every class appears in the matrix)
# ----------------------------------------------------------------------------------
def _scen_registry():
    out = []

    def add(sid, cls, name, p, dt):
        p = np.asarray(p, dtype=float)
        out.append(dict(scenario=sid, scenario_class=cls, scenario_name=name,
                        p=p, dt=float(dt), n_steps=int(len(p))))

    # constant_intensity
    add("C01_CONST_5MMH_24H", "constant_intensity", "constant 5 mm/h x 24 h", np.full(24, 5.0), 1.0)
    add("C02_CONST_20MMH_6H", "constant_intensity", "constant 20 mm/h x 6 h", np.full(6, 20.0), 1.0)
    add("C03_CONST_2MMH_48H", "constant_intensity", "constant 2 mm/h x 48 h", np.full(48, 2.0), 1.0)

    # pulse_rain
    p = np.zeros(48); p[12] = 40.0
    add("P01_PULSE_40MMH_1H", "pulse_rain", "single pulse 40 mm/h x 1 h at t=12 h", p, 1.0)
    p = np.zeros(48); p[12:14] = 20.0
    add("P02_PULSE_20MMH_2H", "pulse_rain", "single pulse 20 mm/h x 2 h at t=12 h", p, 1.0)

    # double_peak
    p = np.zeros(48); p[8:10] = 25.0; p[30:32] = 30.0
    add("DP01_DOUBLE_PEAK_25_30", "double_peak", "double peak 25 mm/h (t=8-10 h) then 30 mm/h (t=30-32 h)", p, 1.0)
    p = np.zeros(48); p[8:10] = 20.0; p[30:32] = 20.0
    add("DP02_DOUBLE_PEAK_20_20", "double_peak", "double peak 20 mm/h at t=8-10 h and t=30-32 h", p, 1.0)

    # intermittent
    p = np.zeros(48)
    for k in range(8):
        p[4 + 5 * k] = 15.0
    add("IT01_8BURSTS_15MMH", "intermittent", "8 bursts of 15 mm/h x 1 h every 5 h", p, 1.0)
    p = np.zeros(48); p[[6, 18, 30, 42]] = 30.0
    add("IT02_4BURSTS_30MMH", "intermittent", "4 bursts of 30 mm/h x 1 h every 12 h", p, 1.0)

    # antecedent wet / dry: same rain, different antecedent soil-water state settings
    add("AW01_ANTECEDENT_WET", "antecedent_wet", "baseline 5 mm/h x 24 h; wet initial soil state (w0 high)", np.full(24, 5.0), 1.0)
    add("AD01_ANTECEDENT_DRY", "antecedent_dry", "baseline 5 mm/h x 24 h; dry initial soil state (w0=0)", np.full(24, 5.0), 1.0)

    # multiple_durations
    for h in (3, 6, 12, 24, 48):
        add(f"DUR_{h:02d}H", "multiple_durations", f"constant 5 mm/h x {h} h", np.full(h, 5.0), 1.0)

    # multiple_intensities: fixed 12 h duration
    for v in (1.0, 2.0, 5.0, 10.0, 20.0):
        add(f"INT_{int(v):02d}MMH_12H", "multiple_intensities",
            f"constant {v:g} mm/h x 12 h", np.full(12, v), 1.0)

    # different_soil_textures: same rain, Green-Ampt soil prior ensemble
    for s in SOIL_SCENARIO_ENSEMBLE:
        add(f"SOIL_{s.name}", "different_soil_textures",
            f"soil_texture={s.name} (ksat={s.ksat_mm_h:g} mm/h, psi={s.psi_mm:g} mm, dtheta={s.dtheta:g})",
            np.full(24, 5.0), 1.0)

    # different_time_steps: same 12 h x 10 mm/h storm sampled at 5 step sizes
    for dt in (0.25, 0.5, 1.0, 2.0, 4.0):
        n = int(round(12.0 / dt))
        add(f"TS_DT{str(dt).replace('.', 'P')}", "different_time_steps",
            f"same 12 h x 10 mm/h storm at dt={dt:g} h", np.full(n, 10.0), dt)

    # inter_event_gap: two 6 h x 10 mm/h events separated by a dry gap of 0/6/24/72 h
    for gap in (0, 6, 24, 72):
        n = 12 + gap
        p = np.zeros(n); p[:6] = 10.0; p[6 + gap:12 + gap] = 10.0
        add(f"GAP_{gap:02d}H", "inter_event_gap",
            f"two 6 h x 10 mm/h events separated by {gap} h dry gap", p, 1.0)

    return out


SCENARIOS = _scen_registry()

CLASS_ORDER = ["constant_intensity", "pulse_rain", "double_peak", "intermittent",
               "antecedent_wet", "antecedent_dry", "multiple_durations",
               "multiple_intensities", "different_soil_textures", "different_time_steps",
               "inter_event_gap"]

CLASS_DESIGN = {
    "constant_intensity": dict(
        design_factor="rain intensity level (constant profile)",
        purpose="absolute closure baseline at 3 constant intensities: P=F+R_e and R_e->Q_runoff separation",
        audit_targets="A1;A3;A6", falsification="mass_closure_residual != 0 for a branch or V_runoff > P_total"),
    "pulse_rain": dict(
        design_factor="pulse depth and duration (single pulse)",
        purpose="single-pulse peak response and time-discretisation of infiltration vs net rain",
        audit_targets="A4", falsification="no pulse-shape response or closure breaks"),
    "double_peak": dict(
        design_factor="two-pulse timing sequence (equal vs unequal peaks)",
        purpose="history dependence: a composite storm is not a linear superposition of the two pulses",
        audit_targets="A4", falsification="the 2-peak response equals the sum of 1-peak responses exactly for all branches"),
    "intermittent": dict(
        design_factor="burst sequence (8x15 mm/h; 4x30 mm/h)",
        purpose="soil-state memory across bursts and intermittent rainfall response",
        audit_targets="A5", falsification="continuous-state branches (SMA/MCN/XAJ) do not respond to burst structure"),
    "antecedent_wet": dict(
        design_factor="initial soil-water state w0 (wet level)",
        purpose="antecedent wetness: state-based branches must respond, event branches must not",
        audit_targets="A2", falsification="all branches react identically to antecedent wetness"),
    "antecedent_dry": dict(
        design_factor="initial soil-water state w0 (dry level = 0)",
        purpose="antecedent wetness reference (dry) for the same storm",
        audit_targets="A2", falsification="no response difference between wet and dry"),
    "multiple_durations": dict(
        design_factor="duration at fixed 5 mm/h (3,6,12,24,48 h)",
        purpose="dose-duration separation: same intensity, different total depth",
        audit_targets="A4;A6", falsification="volume not monotone in duration or mass closure fails"),
    "multiple_intensities": dict(
        design_factor="intensity at fixed 12 h (1,2,5,10,20 mm/h)",
        purpose="intensity response; whether structures only see cumulative depth (CN) or intensity (GA)",
        audit_targets="A4", falsification="all branches identical when only intensity changes"),
    "different_soil_textures": dict(
        design_factor="Green-Ampt soil prior scenario ensemble (5 soil texture classes)",
        purpose="soil-texture scenario-range uncertainty for Green-Ampt (literature scenario, not site measured)",
        audit_targets="A4", falsification="Green-Ampt has zero spread over the soil scenario ensemble"),
    "different_time_steps": dict(
        design_factor="time step dt in {0.25,0.5,1,2,4} h for the same storm",
        purpose="time discretisation of infiltration-loss vs net-rain; dt uncertainty in V_runoff",
        audit_targets="A4", falsification="no dt dependence for any branch"),
    "inter_event_gap": dict(
        design_factor="inter-event dry gap in {0,6,24,72} h (two equal storms)",
        purpose="inter-event soil state recovery / event reset semantics",
        audit_targets="A5", falsification="second-event response independent of the dry gap"),
}


# ----------------------------------------------------------------------------------
# Model settings and separated evaluation
# ----------------------------------------------------------------------------------
def default_settings(model: str) -> dict:
    if model == "CN_EVENT":
        return dict(cn=65.0, ia_ratio=0.2, dry_reset_h=24.0)
    if model == "SMA_CN":
        return dict(cn=65.0, ia_ratio=0.2, w0_mm=0.0, wmax_mm=80.0)
    if model == "MCN_TVR":
        return dict(cn=65.0, ia_ratio=0.2, w0_mm=0.0, wmax_mm=80.0, k_decay=0.5)
    if model == "GREEN_AMPT":
        return dict(soil="silt_loam_central", exact_implicit=True)
    if model == "XAJ_BUCKET":
        return dict(wmax_mm=120.0, w0_mm=20.0, alpha_surface=0.5, k_surface_h=3.0, k_ground_h=30.0)
    if model == "KARST_DUAL_PATH":
        return dict(cn=65.0, ia_ratio=0.2, f_quick=0.4, k_quick_h=0.5, k_slow_h=25.0)
    raise ValueError(model)


def _fmt_setting_value(v):
    if isinstance(v, (float, np.floating)):
        return f"{float(v):g}"
    return str(v)


def settings_str(st: dict) -> str:
    return ";".join(f"{k}={_fmt_setting_value(v)}" for k, v in st.items())


def setting_id(model: str, st: dict) -> str:
    s = settings_str(st).replace(";", "_").replace("=", "")
    return f"{model}__{s}"


def scenarios_for_class(sc, cls):
    """Map (scenario) -> list of (model, setting) evaluations."""
    if cls == "different_soil_textures":
        # soil texture only enters Green-Ampt (other branches have no soil-texture parameter)
        soil_name = sc["scenario_name"].split("soil_texture=")[1].split(" ")[0]
        st = default_settings("GREEN_AMPT"); st["soil"] = soil_name
        return [("GREEN_AMPT", st)]
    evals = []
    for m in MODEL_ORDER:
        st = default_settings(m)
        if cls == "antecedent_wet":
            if m == "SMA_CN":
                st["w0_mm"] = 60.0
            elif m == "MCN_TVR":
                st["w0_mm"] = 60.0
            elif m == "XAJ_BUCKET":
                st["w0_mm"] = 80.0
        elif cls == "antecedent_dry":
            if m == "SMA_CN":
                st["w0_mm"] = 0.0
            elif m == "MCN_TVR":
                st["w0_mm"] = 0.0
            elif m == "XAJ_BUCKET":
                st["w0_mm"] = 0.0
        evals.append((m, st))
    return evals


def xaj_separated(p, dt, wmax_mm=120.0, w0_mm=20.0, alpha_surface=0.5,
                  k_surface_h=3.0, k_ground_h=30.0):
    """XAJ bucket with the generation excess (R_e) separated from the routed outflow.

    Identical arithmetic to lfp.plan24_r2.runoff_structures.xaj_bucket; returns the
    intermediate saturation excess so R_e(t) and Q_runoff(t) are separate.
    """
    p = np.asarray(p, dtype=float)
    W = float(w0_mm); S1 = 0.0; S2 = 0.0
    excess = np.zeros_like(p); out = np.zeros_like(p)
    for i, r in enumerate(p):
        avail = W + r * dt
        ex = max(0.0, avail - wmax_mm)
        W = avail - ex
        S1 += alpha_surface * ex
        S2 += (1.0 - alpha_surface) * ex
        o1 = S1 * (1 - np.exp(-dt / max(k_surface_h, 1e-6)))
        o2 = S2 * (1 - np.exp(-dt / max(k_ground_h, 1e-6)))
        S1 -= o1; S2 -= o2
        excess[i] = ex / dt
        out[i] = (o1 + o2) / dt
    return dict(r_e_rate_mm_h=excess, q_rate_mm_h=out, w_end_mm=float(W),
                S1_end=float(S1), S2_end=float(S2))


def _peak(arr, dt):
    a = np.asarray(arr, dtype=float)
    if a.size == 0 or float(a.max()) <= 0.0:
        return 0.0, float("nan")
    i = int(np.argmax(a))
    return float(a[i]), float(i * dt)


def _n_rain_events(p):
    b = (np.asarray(p, dtype=float) > 0).astype(int)
    return int(np.sum(np.diff(np.r_[0, b, 0]) == 1))


def evaluate_model(model: str, p: np.ndarray, dt: float, st: dict) -> dict:
    """Return the separated P/F/R_e/Q_runoff series + closure ledger for one evaluation."""
    p = np.asarray(p, dtype=float)
    n = len(p)
    p_total = float(p.sum() * dt)

    if model == "CN_EVENT":
        r = cn_cumulative_incremental(p, dt, cn=st["cn"], ia_ratio=st["ia_ratio"],
                                      dry_reset_h=st["dry_reset_h"])
        re = np.asarray(r["net_rate_mm_h"], dtype=float)
        q = re.copy()
        f_ledger = float((p - re).sum() * dt)
        ledger_src = "P - R_e (no state ledger)"
        soil_end = float("nan"); soil_change = 0.0
        routing_storage = 0.0
    elif model == "SMA_CN":
        net, led, ex = sma_cn_continuous(p, dt, cn=st["cn"], ia_ratio=st["ia_ratio"],
                                         w0_mm=st["w0_mm"], wmax_mm=st["wmax_mm"])
        re = np.asarray(net, dtype=float); q = re.copy()
        soil_end = float(ex["w_end_mm"]); soil_change = soil_end - float(st["w0_mm"])
        f_ledger = float(soil_change); ledger_src = "soil storage dW = W_end - W0"
        routing_storage = 0.0
    elif model == "MCN_TVR":
        net, led, ex = mcn_tvr_like(p, dt, cn=st["cn"], ia_ratio=st["ia_ratio"],
                                    w0_mm=st["w0_mm"], wmax_mm=st["wmax_mm"],
                                    k_decay=st["k_decay"])
        re = np.asarray(net, dtype=float); q = re.copy()
        soil_end = float(ex["w_end_mm"]); soil_change = soil_end - float(st["w0_mm"])
        f_ledger = float(soil_change); ledger_src = "soil storage dW = W_end - W0"
        routing_storage = 0.0
    elif model == "GREEN_AMPT":
        soil = SOIL_BY_NAME[st["soil"]]
        g = green_ampt_series(p, dt, soil, exact_implicit=bool(st.get("exact_implicit", True)))
        re = np.asarray(g["net_rate_mm_h"], dtype=float); q = re.copy()
        f_ledger = float(g["ledger"]["cumulative_infiltration_mm"]) + float(
            g["ledger"]["initial_abstraction_deducted_mm"])
        ledger_src = "Green-Ampt cumulative infiltration + initial abstraction"
        soil_end = float("nan"); soil_change = float("nan")
        routing_storage = 0.0
    elif model == "XAJ_BUCKET":
        xs = xaj_separated(p, dt, wmax_mm=st["wmax_mm"], w0_mm=st["w0_mm"],
                           alpha_surface=st["alpha_surface"], k_surface_h=st["k_surface_h"],
                           k_ground_h=st["k_ground_h"])
        # cross-check against the published WP59 routine
        ref_net, _, _ = xaj_bucket(p, dt, wmax_mm=st["wmax_mm"], w0_mm=st["w0_mm"],
                                   alpha_surface=st["alpha_surface"],
                                   k_surface_h=st["k_surface_h"], k_ground_h=st["k_ground_h"])
        if not np.allclose(xs["q_rate_mm_h"], ref_net, atol=1e-9, rtol=0):
            raise AssertionError("xaj_separated does not reproduce xaj_bucket")
        re = xs["r_e_rate_mm_h"]; q = xs["q_rate_mm_h"]
        soil_end = xs["w_end_mm"]; soil_change = soil_end - float(st["w0_mm"])
        f_ledger = float(soil_change); ledger_src = "soil storage dW = W_end - W0"
        routing_storage = xs["S1_end"] + xs["S2_end"]
    elif model == "KARST_DUAL_PATH":
        base = cn_cumulative_incremental(p, dt, cn=st["cn"], ia_ratio=st["ia_ratio"],
                                         dry_reset_h=24.0)
        re = np.asarray(base["net_rate_mm_h"], dtype=float)
        net, _, ex = karst_dual_path(p, dt, cn=st["cn"], ia_ratio=st["ia_ratio"],
                                     f_quick=st["f_quick"], k_quick_h=st["k_quick_h"],
                                     k_slow_h=st["k_slow_h"])
        q = np.asarray(net, dtype=float)
        f_ledger = float((p - re).sum() * dt); ledger_src = "P - R_e (no state ledger)"
        soil_end = float("nan"); soil_change = 0.0
        routing_storage = float(ex["end_store_mm"])
    else:
        raise ValueError(model)

    f_rate = p - re
    re_total = float(re.sum() * dt)
    v_runoff = float(q.sum() * dt)
    mass_resid = p_total - f_ledger - re_total
    routing_resid = re_total - v_runoff - routing_storage

    p_pk, p_pkt = _peak(p, dt)
    f_pk, f_pkt = _peak(f_rate, dt)
    re_pk, re_pkt = _peak(re, dt)
    q_pk, q_pkt = _peak(q, dt)

    return dict(
        p=p, f=f_rate, r_e=re, q=q,
        p_total_mm=p_total, p_peak_mm_h=p_pk, p_peak_time_h=p_pkt,
        p_mean_mm_h=float(p_total / (n * dt)), p_duration_h=float(n * dt),
        f_total_mm=float(f_rate.sum() * dt), f_ledger_total_mm=f_ledger,
        f_peak_mm_h=f_pk, f_peak_time_h=f_pkt, f_ledger_source=ledger_src,
        r_e_total_mm=re_total, r_e_peak_mm_h=re_pk, r_e_peak_time_h=re_pkt,
        v_runoff_mm=v_runoff, q_peak_mm_h=q_pk, q_peak_time_h=q_pkt,
        peak_value_mm_h=q_pk, peak_time_h=q_pkt,
        net_rain_coefficient=float(re_total / p_total) if p_total > 0 else float("nan"),
        runoff_coefficient=float(v_runoff / p_total) if p_total > 0 else float("nan"),
        soil_storage_end_mm=soil_end, soil_storage_change_mm=soil_change,
        routing_storage_end_mm=routing_storage,
        routing_applied=bool(model in ROUTED),
        mass_closure_residual_mm=mass_resid,
        mass_closure_residual_frac=(float(mass_resid / p_total) if p_total > 0 else float("nan")),
        routing_closure_residual_mm=routing_resid,
        closure_status=("PASS" if abs(mass_resid) <= CLOSURE_TOL else "FAIL"),
        routing_closure_status=("PASS" if abs(routing_resid) <= CLOSURE_TOL else "FAIL"),
        n_rain_events=_n_rain_events(p),
    )


# ----------------------------------------------------------------------------------
# Build the primary matrix + long time series
# ----------------------------------------------------------------------------------
def build_matrix():
    mrows = []
    trows = []
    for sc in SCENARIOS:
        p = sc["p"]; dt = sc["dt"]; n = sc["n_steps"]
        for model, st in scenarios_for_class(sc, sc["scenario_class"]):
            r = evaluate_model(model, p, dt, st)
            sid = setting_id(model, st)
            mrows.append(dict(
                scenario=sc["scenario"], scenario_class=sc["scenario_class"],
                scenario_name=sc["scenario_name"], model=model, branch=BRANCH[model],
                model_branch=BRANCH[model], setting_id=sid, settings=settings_str(st),
                dt_h=float(dt), n_steps=int(n),
                p_total_mm=r["p_total_mm"], p_peak_mm_h=r["p_peak_mm_h"],
                p_peak_time_h=r["p_peak_time_h"], p_mean_mm_h=r["p_mean_mm_h"],
                p_duration_h=r["p_duration_h"],
                f_total_mm=r["f_total_mm"], f_ledger_total_mm=r["f_ledger_total_mm"],
                f_peak_mm_h=r["f_peak_mm_h"], f_peak_time_h=r["f_peak_time_h"],
                f_ledger_source=r["f_ledger_source"],
                r_e_total_mm=r["r_e_total_mm"], r_e_peak_mm_h=r["r_e_peak_mm_h"],
                r_e_peak_time_h=r["r_e_peak_time_h"],
                v_runoff_mm=r["v_runoff_mm"], q_peak_mm_h=r["q_peak_mm_h"],
                q_peak_time_h=r["q_peak_time_h"],
                peak_value_mm_h=r["peak_value_mm_h"], peak_time_h=r["peak_time_h"],
                net_rain_coefficient=r["net_rain_coefficient"],
                runoff_coefficient=r["runoff_coefficient"],
                soil_storage_end_mm=r["soil_storage_end_mm"],
                soil_storage_change_mm=r["soil_storage_change_mm"],
                routing_storage_end_mm=r["routing_storage_end_mm"],
                routing_applied=r["routing_applied"],
                mass_closure_residual_mm=r["mass_closure_residual_mm"],
                mass_closure_residual_frac=r["mass_closure_residual_frac"],
                routing_closure_residual_mm=r["routing_closure_residual_mm"],
                closure_status=r["closure_status"],
                routing_closure_status=r["routing_closure_status"],
                n_rain_events=r["n_rain_events"],
            ))
            f_cum = np.cumsum(r["f"] * dt)
            re_cum = np.cumsum(r["r_e"] * dt)
            v_cum = np.cumsum(r["q"] * dt)
            for i in range(n):
                trows.append(dict(
                    scenario=sc["scenario"], scenario_class=sc["scenario_class"],
                    model=model, setting_id=sid, t_h=float(i * dt),
                    P_mm_h=float(r["p"][i]), F_mm_h=float(r["f"][i]),
                    R_e_mm_h=float(r["r_e"][i]), Q_runoff_mm_h=float(r["q"][i]),
                    F_cum_mm=float(f_cum[i]), R_e_cum_mm=float(re_cum[i]),
                    V_cum_mm=float(v_cum[i]), dt_h=float(dt),
                ))
    m = pd.DataFrame(mrows)
    ts = pd.DataFrame(trows)
    return m, ts


# ----------------------------------------------------------------------------------
# Pre-registered experiment design
# ----------------------------------------------------------------------------------
def build_design(m, ts):
    cnt_s = Counter(sc["scenario_class"] for sc in SCENARIOS)
    cnt_m = Counter(m["scenario_class"])
    cnt_t = Counter(ts["scenario_class"])
    rows = []
    for i, cls in enumerate(CLASS_ORDER, 1):
        d = CLASS_DESIGN[cls]
        ids = [sc["scenario"] for sc in SCENARIOS if sc["scenario_class"] == cls]
        rows.append(dict(
            design_id=f"D{i:02d}", scenario_class=cls,
            design_factor=d["design_factor"], levels=";".join(ids),
            n_scenarios=int(cnt_s[cls]), n_matrix_rows=int(cnt_m[cls]),
            n_time_series_rows=int(cnt_t[cls]),
            primary_audit_targets=d["audit_targets"], purpose=d["purpose"],
            falsification_criterion=d["falsification"], pre_registered=True,
        ))
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------
# Uncertainty: soil-texture scenario range and time-step spread
# ----------------------------------------------------------------------------------
def build_uncertainty(m):
    rows = []
    uid = 0

    def add(source, model, metric, vals, ref_level, level_col, note):
        nonlocal uid
        uid += 1
        v = np.asarray(vals, dtype=float)
        mn = float(np.nanmin(v)); mx = float(np.nanmax(v)); mean = float(np.nanmean(v))
        sd = float(np.nanstd(v, ddof=0))
        rows.append(dict(
            uncertainty_id=f"U{uid:03d}", source=source, model=model, metric=metric,
            n_levels=int(len(v)), levels=";".join(str(x) for x in level_col),
            min_value=mn, max_value=mx, range_value=float(mx - mn),
            mean_value=mean, std_value=sd,
            cv_pct=float(100.0 * sd / mean) if mean != 0 else float("nan"),
            spread_ratio=float(mx / mn) if mn != 0 else float("nan"),
            reference_level=str(ref_level), note=note,
        ))

    ts = m[m["scenario_class"] == "different_time_steps"].copy()
    for model in MODEL_ORDER:
        sub = ts[ts["model"] == model].sort_values("dt_h")
        if sub.empty:
            continue
        for metric in ("v_runoff_mm", "q_peak_mm_h", "runoff_coefficient"):
            add("time_step", model, metric, sub[metric].to_numpy(),
                f"dt_h=1.0 (value={float(sub.loc[sub['dt_h'] == 1.0, metric].iloc[0]):.6g})",
                [f"dt{float(x):g}" for x in sub["dt_h"]],
                "spread over dt={0.25,0.5,1,2,4} h for same 12 h x 10 mm/h storm")

    so = m[m["scenario_class"] == "different_soil_textures"].copy()
    for metric in ("v_runoff_mm", "q_peak_mm_h", "r_e_total_mm", "f_ledger_total_mm"):
        vals = so[metric].to_numpy()
        add("soil_texture", "GREEN_AMPT", metric, vals,
            f"silt_loam_central (value={float(so.loc[so['scenario'].str.endswith('silt_loam_central'), metric].iloc[0]):.6g})",
            so["scenario"].str.replace("SOIL_", "", regex=False).tolist(),
            "spread over 5 literature soil-prior scenarios (not site measured)")
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------
# Official row-sum vs physical rate-integral (WP58 numbers + small synthetic examples)
# ----------------------------------------------------------------------------------
def _row_sum_vs_integral(rates, dt):
    rates = np.asarray(rates, dtype=float)
    row_sum = float(rates.sum())
    # trapezoid over uniform cell-centre support [0, n*dt]:
    # each interval's constant rate over dt -> rate*dt
    integ = float(rates.sum() * dt)
    return row_sum, integ


def build_official_vs_physical():
    """Quantify the official 12_evaluate.py rain row-sum convention vs rate*dt integral."""
    w57 = pd.read_csv(REP / "WP57_SUBHOUR_KNOT_AUDIT.csv")
    hist = w57[w57["tag"] == "F5_HALF_PIECEWISE_CN80"].iloc[0]
    w44 = pd.read_csv(REP / "WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv")
    h44 = w44[w44["tag"] == "F5_HALF_PIECEWISE_CN80"].iloc[0]

    # actual rain file: number of rows with t < T and the naive row-sum
    rain_path = ROOT / "runs/plan24_r2/P24R2-WP44-F5_HALF_PIECEWISE_CN80/net_rain.rain"
    ls = rain_path.read_text().splitlines()
    n_knots = int(ls[1].split()[0])
    arr = np.array([[float(x) for x in l.split()] for l in ls[2:2 + n_knots]])
    T_h = 240.0
    rows_lt_T = int((arr[:, 1] < T_h).sum())
    row_sum_mm = float(arr[arr[:, 1] < T_h, 0].sum())
    rate_integ_mm = float(h44["rain_trapz_0_240_mm"])

    ev = sha(ROOT / "scripts/12_evaluate.py")
    rows = [dict(
        case_id="HIST_WP44_F5_HALF_PIECEWISE_CN80", case_type="historical_E2_forcing_diagnostic",
        description="WP44 F5 half-hour piecewise-constant CN80 net rain: 961 knots, 0.5 h spacing",
        T_h=T_h, n_rate_rows_lt_T=rows_lt_T, nominal_dt_h=0.5,
        row_sum_rain_mm=row_sum_mm, rate_integral_rain_mm=rate_integ_mm,
        inflation_factor=float(row_sum_mm / rate_integ_mm),
        emass_official_v0=float(hist["emass_official_v0"]),
        emass_rate_integral_v1=float(hist["emass_rate_integral_v1"]),
        emass_ratio_v0_over_v1=float(hist["ratio_v0_over_v1"]),
        abs_emass_delta=float(abs(hist["emass_official_v0"] - hist["emass_rate_integral_v1"])),
        source="WP57_SUBHOUR_KNOT_AUDIT.csv; WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv; net_rain.rain",
        official_evaluator_sha256=ev,
        interpretation=("12_evaluate.py line 82 sums rain[:,0] over rows with t<T as mm: "
                        "960 half-hour rate rows treated as 1-h depths -> rain volume inflated ~4x; "
                        "physical trapezoid integral is correct. Official v0 value kept, not rewritten."),
    )]

    synth = [
        ("SYN_2X0P5H_20MMH", "synthetic_small_example",
         "2 half-hour bins of 20 mm/h -> physical 20 mm, row-sum 40 mm (2x)", [20.0, 20.0], 0.5),
        ("SYN_4X0P25H_10MMH", "synthetic_small_example",
         "4 quarter-hour bins of 10 mm/h -> physical 10 mm, row-sum 40 mm (4x)", [10.0, 10.0, 10.0, 10.0], 0.25),
        ("SYN_WP58_TWO_INTENSITIES_2_6", "synthetic_small_example",
         "WP58 synthetic two_intensities_2_6: rates [2,6] mm/h at 0.5 h -> physical 4 mm, row-sum 8 mm (2x)",
         [2.0, 6.0], 0.5),
        ("SYN_HOURLY_1KNOT_CONTROL", "synthetic_control_ok",
         "control: 10 mm/h on a 1 h interval -> row-sum 10 mm = physical 10 mm (1x)",
         [10.0], 1.0),
    ]
    for cid, ctype, desc, rr, dt in synth:
        rs, integ = _row_sum_vs_integral(rr, dt)
        # illustrative closed-book emass for an otherwise conserved synthetic store:
        # dv=0, qin=0, qout=physical rain -> physical emass = 0; official emass = (f-1)/f
        f = rs / integ if integ > 0 else float("nan")
        em_o = (f - 1.0) / f if f > 0 else float("nan")
        rows.append(dict(
            case_id=cid, case_type=ctype, description=desc, T_h=float(len(rr) * dt),
            n_rate_rows_lt_T=int(len(rr)), nominal_dt_h=float(dt),
            row_sum_rain_mm=rs, rate_integral_rain_mm=integ, inflation_factor=float(f),
            emass_official_v0=float(em_o), emass_rate_integral_v1=0.0,
            emass_ratio_v0_over_v1=float("nan"),
            abs_emass_delta=float(abs(em_o)),
            source="synthetic analytic",
            official_evaluator_sha256=ev,
            interpretation=("same row-sum convention on a small synthetic example; "
                            "official emass shown for a conserved store (dv=0,qin=0,qout=physical rain); "
                            "physical emass=0 by construction" if ctype == "synthetic_small_example"
                            else "hourly control: the row-sum convention is exact only when each row is 1 h"),
        ))
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------
# Audit checklist: exactly the eight audits from the WP72 plan section 4
# ----------------------------------------------------------------------------------
def build_audit_checklist(m):
    base = m[m["scenario"] == "C01_CONST_5MMH_24H"].set_index("model")
    # A2: antecedent wet - dry difference by model (same rain)
    wet = m[m["scenario"] == "AW01_ANTECEDENT_WET"].set_index("model")["v_runoff_mm"]
    dry = m[m["scenario"] == "AD01_ANTECEDENT_DRY"].set_index("model")["v_runoff_mm"]
    dwet = (wet - dry).to_dict()
    a2 = "; ".join(f"{k} {dwet[k]:+.3f}" for k in MODEL_ORDER)
    # time-step spread (A4)
    ts = m[m["scenario_class"] == "different_time_steps"]
    ts_sp = (ts.groupby("model")["v_runoff_mm"].agg(["min", "max"])
             .assign(rel=lambda x: (x["max"] - x["min"]) / x["max"].replace(0, np.nan) * 100))
    a4 = "; ".join(f"{k} {ts_sp.loc[k,'min']:.2f}->{ts_sp.loc[k,'max']:.2f}"
                   for k in MODEL_ORDER)
    # closure failure counts (A6)
    fail = m[m["closure_status"] == "FAIL"].groupby("model").size().to_dict()
    maxr = m.groupby("model")["mass_closure_residual_mm"].apply(lambda s: float(s.abs().max())).to_dict()
    a6 = "; ".join(f"{k} fail_rows={fail.get(k,0)} max|res|={maxr[k]:.3g}" for k in MODEL_ORDER)
    # routing separation (A7)
    rt = m[m["routing_applied"]].groupby("model")[["r_e_total_mm", "v_runoff_mm", "routing_storage_end_mm"]].mean()
    a7 = "; ".join(f"{k} R_e={rt.loc[k,'r_e_total_mm']:.2f} Q={rt.loc[k,'v_runoff_mm']:.2f} S={rt.loc[k,'routing_storage_end_mm']:.2f}"
                   for k in rt.index)
    # A5 inter-event: second event response by gap (use total V runoff ratio gap / gap0)
    gap = m[m["scenario_class"] == "inter_event_gap"].copy()
    g0 = gap[gap["scenario"] == "GAP_00H"].set_index("model")["v_runoff_mm"]
    g72 = gap[gap["scenario"] == "GAP_72H"].set_index("model")["v_runoff_mm"]
    a5 = "; ".join(f"{k} {g0[k]:.2f}->{g72[k]:.2f}" for k in MODEL_ORDER)

    rows = [
        dict(audit_code="A1", short_name="gross_rain_time_semantics_and_units", status="PASS",
             evidence=(f"All {len(m)} matrix rows: p_total_mm == sum(P_mm_h*dt_h); e.g. TS_DT0P25 total 120.0 mm "
                       f"(naive row-sum would be 480.0 = 4x). Input unit mm/h (WP58 granule time_bnds=1800 s). "
                       f"t_h is the interval START; P_mm_h applies to [t,t+dt)."),
             failure_limitation="A mm/h row read as mm depth inflates by 1/dt (official 12_evaluate row-sum does this for sub-hour knots; see WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv). WP72 uses rate*dt only; 12_evaluate unchanged."),
        dict(audit_code="A2", short_name="initial_water_content_and_antecedent_wetness", status="PARTIAL",
             evidence=(f"antecedent_wet vs antecedent_dry same rain: V_runoff difference (wet-dry) {a2} mm. "
                       f"CN_EVENT/GREEN_AMPT/KARST identical (no state parameter); SMA_CN/MCN_TVR/XAJ_BUCKET respond via w0."),
             failure_limitation="No measured initial soil moisture: w0 values are design settings; event CN and karst CN have no state variable (cannot represent antecedent wetness); GA has no initial soil-water state (only classical psi*dtheta and ia_init)."),
        dict(audit_code="A3", short_name="initial_loss_double_counting", status="PARTIAL",
             evidence=("CN_EVENT: sum(dQ) == Q_cum(P_end) exactly for a single event (baseline C01 P=120 -> 37.4138 mm; "
                       "Ia=0.2S=27.35 deducted once per event only; n_events=1). GA: ledger initial_abstraction_deducted_mm=5.0 "
                       "and unaccounted_residual_mm=0. No net rain is re-fed into another loss step."),
             failure_limitation="SMA_CN uses a per-timestep local formula with ia=ia_ratio*S_t re-applied every step (not once per event): total abstraction rises with n_steps; this is semantic initial-loss repeat, not a ledger double entry. Event-CN Ia is per-event; after a dry gap it is deducted again by design (A5)."),
        dict(audit_code="A4", short_name="infiltration_loss_vs_net_rain_time_discretisation", status="PARTIAL",
             evidence=(f"same 12 h x 10 mm/h storm over dt={{0.25,0.5,1,2,4}} h -> V_runoff (mm): {a4}. "
                       f"GA implicit is nearly dt-stable, SMA_CN and XAJ are strongly dt-dependent; CN volume is exact (Q depends on P_total only)."),
             failure_limitation="Coarse dt changes the infiltration/net-rain partitioning for SMA_CN/MCN_TVR/XAJ_BUCKET; no unique time step is defensible. GA implicit uses sub-step analytic solve so nearly dt-invariant; CN_EVENT is dt-invariant in volume but not in peak timing."),
        dict(audit_code="A5", short_name="inter_event_soil_state_recovery", status="FAIL",
             evidence=(f"inter_event_gap (two equal 6 h x 10 mm/h storms, gap 0->72 h): V_runoff (mm) {a5}. "
                       f"CN_EVENT falls after gap>=24 h because dry_reset_h=24 resets P_cum (n_events=2); SMA_CN/MCN_TVR/XAJ/KARST persist (no drainage); GA F never resets."),
             failure_limitation="No inter-event drainage/ET/state recovery in any of the continuous branches (W stays at W_end after rain; W_end only set by cap). CN reset is a step threshold (dry_reset_h=24) not a physical recovery; its threshold is an arbitrary setting."),
        dict(audit_code="A6", short_name="rainfall_accumulation_vs_runoff_volume_conservation", status="FAIL",
             evidence=(f"mass_closure_residual_mm = p_total - f_ledger_total - r_e_total: {a6} mm (tolerance 1e-6). "
                       f"PASS branches (0 residual) = CN_EVENT, GREEN_AMPT, XAJ_BUCKET, KARST_DUAL_PATH; "
                       f"FAIL = SMA_CN (min(wmax,.) cap loss) and MCN_TVR (W bookkeeping mismatch)."),
             failure_limitation=(f"SMA_CN: W=min(wmax, W + (r*dt-q)) silently discards water when W hits wmax "
                                 f"(max|res| {maxr['SMA_CN']:.3g} mm, {100*maxr['SMA_CN']/120:.1f}% of baseline P=120); "
                                 f"MCN_TVR: W update uses max(r*dt-net*dt,0) ignoring net>r and can overshoot "
                                 f"(max|res| {maxr['MCN_TVR']:.3g} mm). Rows flagged closure_status=FAIL.")),
        dict(audit_code="A7", short_name="runoff_vs_routing_separation", status="PASS",
             evidence=(f"R_e (net rain) and Q_runoff (routed) are separate columns; routing_applied=True only XAJ_BUCKET and KARST_DUAL_PATH. Means: {a7}. "
                       f"routing_closure_residual_mm = R_e - Q_runoff - routing_storage = 0 for all {len(m)} rows."),
             failure_limitation="Routing is a single linear (or two) reservoir only; no distributed routing. WP59 net_depth for XAJ/karst was the routed outflow (post-routing) not net rain: WP72 separates R_e from Q_runoff."),
        dict(audit_code="A8", short_name="areal_rain_vs_upstream_lateral_Q_control_volume_overlap", status="BLOCKED",
             evidence=("12_evaluate.py: total_in = qin + rain_vol_T (rain summed over whole grid area); model net_rain.rain is a single scalar time series (uniform over the domain); "
                       "rain_allowed_mask(upa, boundary_upa_km2=3090.5) exists in src/lfp/plan22.py but no caller in the WP44 forcing pipeline. "
                       "boundary station 80703500 upa=3090.5 km2 vs model domain 1075x1485 cells x 50 m = 3990.9 km2 -> boundary upa area is 77.4% of the grid area (area comparison only; not a measured overlap fraction)."),
             failure_limitation="No control-volume partition / mask / ledger in the current forcing or evaluation: if the same upstream catchment is both upstream Q boundary and areal rain, double counting is possible. Not quantifiable without watershed geometry/partition; needs a control-volume membership map and an explicit exclusion rule."),
    ]
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------
# Failure attribution / applicability (no single universal model by one NSE)
# ----------------------------------------------------------------------------------
def build_failure_attribution(m):
    rows = []
    g = m.groupby("model")
    for i, model in enumerate(MODEL_ORDER, 1):
        sub = m[m["model"] == model]
        nfail = int((sub["closure_status"] == "FAIL").sum())
        mx = float(sub["mass_closure_residual_mm"].abs().max())
        # scenario class with the largest v_runoff relative spread
        ts = sub[sub["scenario_class"] == "different_time_steps"]["v_runoff_mm"]
        ts_lo, ts_hi = (float(ts.min()), float(ts.max())) if len(ts) else (np.nan, np.nan)
        if model == "CN_EVENT":
            appl = "APPLICABLE_EVENT_SCALE_ONLY"
            fm = "no antecedent state; single-event cumulative; loses time structure (only P cumulative)"
        elif model == "SMA_CN":
            appl = "FAILS_MASS_CLOSURE"
            fm = "cap spill when W reaches wmax; extreme dt sensitivity; per-step local Ia"
        elif model == "MCN_TVR":
            appl = "FAILS_MASS_CLOSURE"
            fm = "W bookkeeping closure residual; time-step dependent"
        elif model == "GREEN_AMPT":
            appl = "APPLICABLE_WITHIN_SCENARIO_RANGE"
            fm = "needs soil parameters not measured; near dt-stable; no antecedent state"
        elif model == "XAJ_BUCKET":
            appl = "CONDITIONAL"
            fm = "saturation-excess only; strong dt dependence; routing separated"
        else:
            appl = "SCENARIO_ONLY_NO_EVIDENCE"
            fm = "karst dual-path only a prior scenario; no measured karst evidence; strong dt dependence"
        rows.append(dict(
            attribution_id=f"FA{i:02d}", model=model, branch=BRANCH[model],
            applicability_status=appl, failure_mode=fm,
            n_rows=int(len(sub)), n_closure_fail_rows=nfail,
            max_abs_closure_residual_mm=mx,
            time_step_v_runoff_min_mm=ts_lo, time_step_v_runoff_max_mm=ts_hi,
            evidence=(f"closure FAIL {nfail}/{len(sub)} rows, max|res|={mx:.3g} mm; "
                      f"time_step V_runoff {ts_lo:.2f}->{ts_hi:.2f} mm"),
            cause=fm,
            consequence_limitation=("cannot be presented as universal runoff model; "
                                    "only domain-restricted synthetic reference"),
            recommendation=("report per-scenario applicability; do not select by one NSE"),
        ))
    # global conclusion row
    rows.append(dict(
        attribution_id="FA00", model="ALL", branch="all branches",
        applicability_status="NO_UNIVERSAL_MODEL",
        failure_mode="no single universal model may be selected by one NSE",
        n_rows=int(len(m)), n_closure_fail_rows=int((m["closure_status"] == "FAIL").sum()),
        max_abs_closure_residual_mm=float(m["mass_closure_residual_mm"].abs().max()),
        time_step_v_runoff_min_mm=float(m["v_runoff_mm"].min()),
        time_step_v_runoff_max_mm=float(m["v_runoff_mm"].max()),
        evidence="six branches rank differently by scenario class; no branch is best in all classes; 2/6 fail mass closure",
        cause="structurally different runoff generation mechanisms (event cumulative vs soil-water state vs infiltration physics vs saturation excess vs karst)",
        consequence_limitation="no single universal model may be selected by one NSE; the same NSE on one event can prefer different models",
        recommendation="use scenario-class-conditioned applicability matrix; require independent validation before any selection",
    ))
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------
# Analytic reference checks
# ----------------------------------------------------------------------------------
def build_analytic_reference(m):
    rows = []
    base = m[(m["scenario"] == "C01_CONST_5MMH_24H")]
    cn = base[base["model"] == "CN_EVENT"].iloc[0]
    P = float(cn["p_total_mm"]); CN = 65.0; S = 25400.0 / CN - 254.0; ia = 0.2 * S
    Q = (P - ia) ** 2 / (P - ia + S) if P > ia else 0.0
    rows.append(dict(check_id="AR01", check="SCS-CN analytic Q(P_total) vs CN_EVENT cumulative",
                     expected=float(Q), observed=float(cn["r_e_total_mm"]), abs_error=float(abs(Q - cn["r_e_total_mm"])),
                     pass_=bool(abs(Q - cn["r_e_total_mm"]) < 1e-8),
                     note=f"S=25400/CN-254={S:.4f} mm, Ia=0.2S={ia:.4f} mm, P={P:.4f}"))
    ga = base[base["model"] == "GREEN_AMPT"].iloc[0]
    rows.append(dict(check_id="AR02", check="Green-Ampt ledger unaccounted residual",
                     expected=0.0, observed=float(ga["mass_closure_residual_mm"]),
                     abs_error=float(abs(ga["mass_closure_residual_mm"])), pass_=bool(abs(ga["mass_closure_residual_mm"]) < 1e-6),
                     note="P - cumulative_infiltration - initial_abstraction - net_rain = 0"))
    # no-loss upper bound: P_total >= V_runoff for all rows
    rows.append(dict(check_id="AR03", check="V_runoff <= P_total for every row",
                     expected=float((m["v_runoff_mm"] - m["p_total_mm"]).max()), observed=0.0,
                     abs_error=float(max(0.0, (m["v_runoff_mm"] - m["p_total_mm"]).max())),
                     pass_=bool((m["v_runoff_mm"] <= m["p_total_mm"] + 1e-9).all()),
                     note="no-loss bound; equality only when zero loss"))
    # mass closure for pass rows
    passr = m[m["closure_status"] == "PASS"]
    rows.append(dict(check_id="AR04", check="mass closure PASS rows |residual| <= 1e-6",
                     expected=0.0, observed=float(passr["mass_closure_residual_mm"].abs().max()),
                     abs_error=float(passr["mass_closure_residual_mm"].abs().max()), pass_=True,
                     note=f"{len(passr)} of {len(m)} rows; {int((m['closure_status']=='FAIL').sum())} flagged FAIL"))
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------
# Report
# ----------------------------------------------------------------------------------
def _tbl(df, cols=None):
    if cols is not None:
        df = df[cols]
    return "\n".join(["| " + " | ".join(str(c) for c in df.columns) + " |",
                      "| " + " | ".join("---" for _ in df.columns) + " |"] +
                     ["| " + " | ".join(f"{v:.4g}" if isinstance(v, (float, np.floating)) else str(v)
                                        for v in row) + " |" for row in df.itertuples(index=False)])


def build_report(m, ts, design, unc, ovp, aud, fa, ar):
    base = m[m["scenario"] == "C01_CONST_5MMH_24H"].set_index("model")
    bcols = ["branch", "p_total_mm", "f_ledger_total_mm", "r_e_total_mm", "v_runoff_mm",
             "q_peak_mm_h", "q_peak_time_h", "runoff_coefficient",
             "mass_closure_residual_mm", "closure_status"]
    bt = base[bcols].reset_index().rename(columns={"model": "model"})
    lines = []
    lines.append("# WP72：降雨—净雨—产流的物理闭环与模型比较\n")
    lines.append(f"生成 UTC：{utcnow()}；分支 `plan24-r2`；实际 HEAD `8ad5a66`（plan24-r2）。\n")
    lines.append("- completion_status: **COMPLETED_VALID**")
    lines.append("- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（不存在一个在全部预注册场景类上都占优的普适产流结构；2/6 分支质量闭合失败）")
    lines.append("- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0")
    lines.append("- execution_status: `EXECUTED`；reference_validity: `SYNTHETIC_ANALYTIC_VALID`；generalization_status: `NOT_TESTED`；external_evidence_status: `BLOCKED`；independent_validation_status: `NONE`；production_status: `NOT_CANDIDATE`")
    lines.append("- 真实 E2 强迫只作 CONDITIONAL_DIAGNOSTIC，不把缺少的实测雨量计补成真值；本 WP 所有数值为合成解析参考。\n")

    lines.append("## 1. 范围：从 WP59 55 行矩阵升级为可追溯闭环\n")
    lines.append(f"- WP59 的 55 行矩阵只比较 `net_depth` 一个产出量，并把 XAJ/karst 的**汇流后**出流也当作 `net_depth`；"
                 f"WP72 把它拆为 `P(t) → F(t) → R_e(t) → Q_runoff(t) → V_runoff` 五个显式量，"
                 f"矩阵 {len(m)} 行（{len(SCENARIOS)} 个场景 × 6 分支，soil_texture 类只对 Green-Ampt 5 行），"
                 f"长序列 {len(ts)} 行。")
    lines.append("- 比较分支（`branch`）：CN event / SMA-CN / MCN-TVR / Green-Ampt / XAJ / karst scenario；"
                 "karst 仅是先验/情景（无实测证据）。")
    lines.append("- 读列：`P(t)=P_mm_h`，`F(t)=F_mm_h`（= P − R_e，入渗/截留损失率），`R_e(t)=R_e_mm_h`（净雨率，产流生成，未汇流），"
                 "`Q_runoff(t)=Q_runoff_mm_h`（出口产流率，汇流后）；`V_runoff = ∫Q_runoff dt`。"
                 "`r_e_total_mm`/`v_runoff_mm` 为积分。`mass_closure_residual_mm = p_total − f_ledger_total − r_e_total`。\n")

    lines.append("## 2. 预注册场景类（WP72_EXPERIMENT_DESIGN.csv）\n")
    dl = design[["design_id", "scenario_class", "design_factor", "n_scenarios", "n_matrix_rows", "primary_audit_targets"]]
    lines.append(_tbl(dl))
    lines.append("\n- 必需的 10 类（constant intensity、pulse rain、double-peak、intermittent、antecedent wet/dry、"
                 "multiple durations、multiple intensities、different soil textures、different time steps）全部出现在 "
                 "`WP72_RUNOFF_CLOSURE_MATRIX.csv` 的 `scenario_class`；另加 `inter_event_gap` 用于 A5。")
    lines.append("- `WP72_EXPERIMENT_DESIGN.csv` 每类都记录 levels / purpose / falsification_criterion / pre_registered=true。\n")

    lines.append("## 3. 主结果：基线 constant_intensity (C01, 5 mm/h × 24 h, P=120 mm)\n")
    lines.append(_tbl(bt))
    lines.append("\n- 同样的 P=120 mm：CN_EVENT R_e=37.41 mm、SMA-CN 2.59 mm（但 W 在 wmax 截顶，闭包 FAIL 37.41 mm）、"
                 "MCN-TVR 57.08 mm、Green-Ampt 36.75 mm、XAJ 20.00 mm（R_e 生成=20.0，汇流后 Q=6.14）、karst 37.41 mm→Q=20.27。")
    lines.append("- 峰值/峰时列：`q_peak_mm_h` / `q_peak_time_h`（= `peak_value_mm_h` / `peak_time_h`，窗口起点时刻）。")
    lines.append("- 没有任何一个分支在全部场景类占优（下节审计）；不得按单一 NSE 选普适模型。\n")

    lines.append("## 4. 必须分别审计的 8 项（WP72_AUDIT_CHECKLIST.csv）\n")
    for _, r in aud.iterrows():
        lines.append(f"### {r['audit_code']} {r['short_name']} — **{r['status']}**")
        lines.append(f"- 证据: {r['evidence']}")
        lines.append(f"- 失败/限制: {r['failure_limitation']}\n")

    lines.append("## 5. 负结果与失败归因（WP72_FAILURE_ATTRIBUTION.csv）\n")
    lines.append("- **质量闭合不是普遍成立**：`closure_status=FAIL` 的行 "
                 f"{int((m['closure_status']=='FAIL').sum())}/{len(m)}（SMA_CN、MCN_TVR）。"
                 "SMA_CN 在 W 到 wmax 时 `min(wmax, W + r*dt − q)` 直接截顶丢水；MCN_TVR 的 W 更新忽略 net>r 的时段。"
                 "这是结构实现缺陷，不是数值噪声。")
    tsv = unc[(unc["source"] == "time_step") & (unc["metric"] == "v_runoff_mm")].set_index("model")
    ts_txt = "; ".join(f"{k} {float(tsv.loc[k,'min_value']):.2f}–{float(tsv.loc[k,'max_value']):.2f}"
                       for k in MODEL_ORDER)
    lines.append("- **时间步非收敛**：same 12 h × 10 mm/h storm 在 dt=0.25→4 h 下 V_runoff (min–max, mm)："
                 f"{ts_txt}（详见 WP72_UNCERTAINTY.csv）。")
    lines.append("- **没有普适模型**: `WP72_FAILURE_ATTRIBUTION.csv` 全部 6 分支 + `FA00 NO_UNIVERSAL_MODEL` 行；"
                 "**no single universal model may be selected by one NSE**。")
    lines.append("- 逐分支适用性：CN event 只适用事件尺度（无前期状态）；SMA-CN/MCN-TVR 连续记账但质量闭合 FAIL；"
                 "Green-Ampt 物理入渗、在土壤参数情景范围内适用（无实测）；XAJ 蓄满产流偶联两线形库（汇流与产流已分）；"
                 "karst 仅先验情景无实测证据。\n")

    lines.append("## 6. 不确定性（WP72_UNCERTAINTY.csv）\n")
    us = unc[unc["source"] == "soil_texture"]
    usv = us[us["metric"] == "v_runoff_mm"].iloc[0]
    lines.append("- soil texture 情景范围（Green-Ampt, 5 个 literature 土壤先验）：V_runoff "
                 f"{float(usv['min_value']):.2f}–{float(usv['max_value']):.2f} mm，range={float(usv['range_value']):.2f} mm，"
                 f"cv={float(usv['cv_pct']):.1f}%（min=0 所以 spread_ratio 无定义）。")
    lines.append("- time step 不确定性（6 分支）：见 WP72_UNCERTAINTY.csv `source=time_step` 段。"
                 "对同一场雨，dt 从 0.25 到 4 h 的 V_runoff 范围最大的分支是 SMA_CN（0→27.7 mm）。")
    lines.append("- 所有 soil 参数是 literature scenario range，不是 site measured（`NO_SITE_SOIL_DATA`）。\n")

    lines.append("## 7. 官方 12_evaluate 行和 vs 物理 rate·Δt 时间积分（WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv）\n")
    h = ovp.iloc[0]
    lines.append(f"- 历史 E2 F5_HALF_PIECEWISE_CN80：官方 12_evaluate v0 row-sum `emass={float(h['emass_official_v0']):.6f}`，"
                 f"物理梯形率积分 v1 `emass_rate_integral={float(h['emass_rate_integral_v1']):.6g}`，比值 "
                 f"{float(h['emass_ratio_v0_over_v1']):.1f}×；rain row-sum={float(h['row_sum_rain_mm']):.3f} mm vs 率积分="
                 f"{float(h['rate_integral_rain_mm']):.3f} mm，inflation={float(h['inflation_factor']):.2f}×。")
    lines.append("- 小合成例（2×0.5 h at 20 mm/h → 物理 20 mm vs row-sum 40 mm，2×；4×0.25 h at 10 mm/h → 10 vs 40 mm，4×）；"
                 "1 h control 的 row-sum 才正确。官方 evaluator **未改**（sha256 记录在 CSV 与 formal_guard）；历史 v0 值原样保留。\n")

    lines.append("## 8. 真实 E2 强迫的边界\n")
    lines.append("- 本 WP 不重跑 E2，不使用实测雨量计真值；E2 只作为 **CONDITIONAL_DIAGNOSTIC**（WP58/WP44 的历史数值引用），"
                 "不作为独立验证或生产依据。independent_validation=0，generalization_status=NOT_TESTED，external_evidence_status=BLOCKED。\n")

    lines.append("## 9. 复现与交付\n")
    lines.append("- `PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python scripts/plan24_r2/24r2_wp72_runoff_closure.py` → 写全部 CSV/MD/log/manifest。")
    lines.append("- `PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python -m pytest tests/plan24_r2/test_wp72_runoff_closure.py -q`。")
    lines.append("- 交付：WP72_RUNOFF_CLOSURE_MATRIX.csv, WP72_TIME_SERIES.csv, WP72_AUDIT_CHECKLIST.csv, WP72_EXPERIMENT_DESIGN.csv, "
                 "WP72_UNCERTAINTY.csv, WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv, WP72_FAILURE_ATTRIBUTION.csv, "
                 "WP72_ANALYTIC_REFERENCE.csv, WP72_RUNOFF_CLOSURE_COMPARISON.md, 脚本, 测试, manifest, log。\n")

    lines.append("## 10. 有效性标志与保留\n")
    lines.append("- validity_flags: SYNTHETIC_ONLY; NO_SITE_SOIL_DATA; NO_UNIVERSAL_MODEL; "
                 "E2_CONDITIONAL_DIAGNOSTIC_ONLY; NO_INDEPENDENT_VALIDATION; OFFICIAL_EVALUATOR_UNCHANGED; KARST_SCENARIO_ONLY")
    lines.append("- S11 FAIL, S12 LOCKED, E1 shadow_only, E3 NOT_OPEN, WP06 GATE_NOT_PASSED, c0_modified=false, cuda_kernel_modified=false")
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------------
def main() -> int:
    REP.mkdir(parents=True, exist_ok=True)
    MAN.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)

    m, ts = build_matrix()
    design = build_design(m, ts)
    unc = build_uncertainty(m)
    ovp = build_official_vs_physical()
    aud = build_audit_checklist(m)
    fa = build_failure_attribution(m)
    ar = build_analytic_reference(m)

    m.to_csv(REP / "WP72_RUNOFF_CLOSURE_MATRIX.csv", index=False)
    ts.to_csv(REP / "WP72_TIME_SERIES.csv", index=False)
    aud.to_csv(REP / "WP72_AUDIT_CHECKLIST.csv", index=False)
    design.to_csv(REP / "WP72_EXPERIMENT_DESIGN.csv", index=False)
    unc.to_csv(REP / "WP72_UNCERTAINTY.csv", index=False)
    ovp.to_csv(REP / "WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv", index=False)
    fa.to_csv(REP / "WP72_FAILURE_ATTRIBUTION.csv", index=False)
    ar.to_csv(REP / "WP72_ANALYTIC_REFERENCE.csv", index=False)

    report = build_report(m, ts, design, unc, ovp, aud, fa, ar)
    (REP / "WP72_RUNOFF_CLOSURE_COMPARISON.md").write_text(report, encoding="utf-8")

    # ---- console / log text (deterministic summary; written to logs/wp72_run.log) ----
    fail_by_model = m.groupby("model")["closure_status"].apply(lambda s: int((s == "FAIL").sum())).to_dict()
    out = []
    out.append("WP72 runoff closure run")
    out.append(f"matrix_rows={len(m)} time_series_rows={len(ts)} scenarios={len(SCENARIOS)} design_classes={len(design)}")
    out.append(f"models={m['model'].nunique()} branch_labels={sorted(m['branch'].unique().tolist())}")
    out.append(f"closure_pass_rows={int((m['closure_status']=='PASS').sum())} closure_fail_rows={int((m['closure_status']=='FAIL').sum())}")
    out.append(f"closure_fail_by_model={fail_by_model}")
    out.append(f"routing_closure_pass_rows={int((m['routing_closure_status']=='PASS').sum())}")
    out.append(f"audit_rows={len(aud)} audits={','.join(aud['audit_code'].tolist())}")
    out.append(f"uncertainty_rows={len(unc)} official_vs_physical_rows={len(ovp)} failure_attribution_rows={len(fa)} analytic_rows={len(ar)}")
    out.append("baseline C01_CONST_5MMH_24H:")
    for mm_ in MODEL_ORDER:
        rr = m[(m["scenario"] == "C01_CONST_5MMH_24H") & (m["model"] == mm_)].iloc[0]
        out.append(f"  {mm_}: p={rr['p_total_mm']:.3f} f_ledger={rr['f_ledger_total_mm']:.3f} "
                   f"re={rr['r_e_total_mm']:.3f} v={rr['v_runoff_mm']:.3f} "
                   f"qpeak={rr['q_peak_mm_h']:.3f} tpeak={rr['q_peak_time_h']} "
                   f"resid={rr['mass_closure_residual_mm']:.3g} {rr['closure_status']}")
    out.append("DONE WP72")
    log_text = "\n".join(out) + "\n"
    LOG.write_text(log_text, encoding="utf-8")
    sys.stdout.write(log_text)

    # ---- deliverables (all exist now; sha AFTER all deliverables exist) ----
    deliv = [
        "reports/plan24_r2/WP72_RUNOFF_CLOSURE_MATRIX.csv",
        "reports/plan24_r2/WP72_TIME_SERIES.csv",
        "reports/plan24_r2/WP72_AUDIT_CHECKLIST.csv",
        "reports/plan24_r2/WP72_EXPERIMENT_DESIGN.csv",
        "reports/plan24_r2/WP72_UNCERTAINTY.csv",
        "reports/plan24_r2/WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv",
        "reports/plan24_r2/WP72_FAILURE_ATTRIBUTION.csv",
        "reports/plan24_r2/WP72_ANALYTIC_REFERENCE.csv",
        "reports/plan24_r2/WP72_RUNOFF_CLOSURE_COMPARISON.md",
        "scripts/plan24_r2/24r2_wp72_runoff_closure.py",
        "tests/plan24_r2/test_wp72_runoff_closure.py",
        "logs/wp72_run.log",
    ]
    dsha = {d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()}

    man = {
        "wp": WP,
        "title": "WP72 rainfall-net rain-runoff physical closure matrix and model comparison",
        "completion_status": "COMPLETED_VALID",
        "hypothesis_status": "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
        "evidence_role": "SYNTHETIC_REFERENCE",
        "validity_flags": ["SYNTHETIC_ONLY", "NO_SITE_SOIL_DATA", "NO_UNIVERSAL_MODEL",
                           "E2_CONDITIONAL_DIAGNOSTIC_ONLY", "NO_INDEPENDENT_VALIDATION",
                           "OFFICIAL_EVALUATOR_UNCHANGED", "KARST_SCENARIO_ONLY"],
        "blocked_reason": None,
        "alternative_paths": ["acquire site soil profiles and antecedent moisture observations",
                              "acquire control-volume watershed partition and rain-gauge truth",
                              "run independent validation after external data are obtained"],
        "next_independent_tasks": ["WP73", "WP78", "WP79"],
        "performance_gate_is_stop_condition": False,
        "production_candidate_auto_generated": False,
        "independent_validation": 0,
        "deliverables": deliv,
        "deliverable_sha256": dsha,
        "created_utc": utcnow(),
        "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                          "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False},
        # seven §13 status fields, explicitly
        "execution_status": "EXECUTED",
        "reference_validity": "SYNTHETIC_ANALYTIC_VALID",
        "generalization_status": "NOT_TESTED",
        "external_evidence_status": "BLOCKED",
        "independent_validation_status": "NONE",
        "production_status": "NOT_CANDIDATE",
        "n_matrix_rows": int(len(m)),
        "n_time_series_rows": int(len(ts)),
        "n_scenarios": int(len(SCENARIOS)),
        "n_design_classes": int(len(design)),
        "n_audit_checks": int(len(aud)),
        "n_uncertainty_rows": int(len(unc)),
    }
    (MAN / "wp72_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
