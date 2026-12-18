"""PLAN23 P23-03 合成基准结果的汇总、校验与报告数据生成。

读取 `runs/diagnostics/PLAN23/M*/input_*/` 输出与 audit CSV，输出机器可读
汇总（供 `reports/plan23/P23_03_synthetic_benchmarks.*` 使用）。本模块只读
运行结果，不接触求解器或原始数据。
"""
from __future__ import annotations

import glob
import json
from pathlib import Path

import numpy as np

from .mass_balance_step import read_ledger, summarize

CASES = ["M01-A", "M01-B", "M01-C",
         "M02-A", "M02-B", "M02-C",
         "M03-A", "M03-B", "M03-C", "M03-D",
         "M04-A", "M04-B", "M04-C", "M04-D",
         "M05-A", "M05-B", "M07-stress", "M08-stress"]

# audit v2 重跑目录（含 §6.3/§6.4 全字段、事件、host 复算）；优先使用。
V3_SUBDIR = "input_cuda_acc_audit_v3"


def audit_dir(base: Path) -> Path:
    v3 = base / V3_SUBDIR
    if (v3 / "plan23_mass_steps.csv").exists():
        return v3
    return base / "input_cuda_acc_audit"


def _last_wd(d: Path):
    from .metrics import read_asc_plain
    fs = sorted(glob.glob(str(d / "res-*.wd")))
    if not fs:
        return None
    return read_asc_plain(fs[-1])[0]


def summarize_cases(out_root: Path) -> dict:
    cases = {}
    for c in CASES:
        base = out_root / c
        ca = audit_dir(base)
        cp = base / "input_cpu_acc"
        rec = dict(case=c, present=dict(
            cuda=(ca / "plan23_mass_steps.csv").exists(),
            cpu=any(cp.glob("res-*.wd")) if cp.exists() else False))
        if rec["present"]["cuda"]:
            df = read_ledger(ca / "plan23_mass_steps.csv")
            s = summarize(df)
            rec.update(
                steps=s["validation"]["n_steps"],
                R_step_m3=s["sums"]["R_step"],
                R_step_all_m3=float(df["R_step_all"].sum()),
                max_abs_R_step_m3=s["sums"]["max_abs_R_step"],
                drycheck_count=int(df["n_drycheck"].sum()),
                clip_count=int(df["n_clip"].sum()),
                V_drycheck_delta_m3=s["sums"]["V_drycheck_delta"],
                V_negative_clip_correction_m3=s["sums"]["V_negative_clip_correction"],
                V_face_mismatch_valid_m3=s["sums"]["V_face_mismatch_valid"],
                V_nodata_drain_m3=s["sums"]["V_nodata_drain"],
                V_rain_actual_m3=s["sums"]["V_rain_actual"],
                V_point_source_net_m3=s["sums"]["V_point_source_net"],
                V_external_boundary_net_valid_m3=s["sums"][
                    "V_external_boundary_net_valid"],
                n_valid=s["sums"]["n_valid"], n_nodata=s["sums"]["n_nodata"],
                identity_max_abs_m3=s["validation"]["identity_max_abs_m3"],
                V_all_fp64_last_m3=s["sums"]["V_all_fp64_last"],
                audit_dir=str(ca.relative_to(out_root)),
                audit_version=("v2" if ca.name == V3_SUBDIR else "v1"),
                V_rain_uniform_actual_m3=s["sums"]["V_rain_uniform_actual"],
                V_rain_dynamic_actual_m3=s["sums"]["V_rain_dynamic_actual"],
                V_rain_expected_m3=s["sums"]["V_rain_expected"],
                V_internal_divergence_sum_m3=s["sums"]["V_internal_divergence_sum"],
                V_internal_face_mismatch_m3=s["sums"]["V_internal_face_mismatch"],
                V_massstats_in_m3=s["sums"]["V_massstats_in"],
                V_massstats_out_m3=s["sums"]["V_massstats_out"],
                V_external_boundary_net_m3=s["sums"]["V_external_boundary_net"],
                V_reduction_precision_delta_last_m3=s["sums"].get(
                    "V_reduction_precision_delta_last"),
                n_valid_cells=int(df["n_valid"].iloc[-1]),
                dt_min_s=s["validation"]["dt_min"],
                dt_max_s=s["validation"]["dt_max"],
                t0_last_s=s["validation"]["t0_last"],
            )
            evp = ca / "plan23_mass_events.csv"
            if evp.exists() and evp.stat().st_size > 100:
                try:
                    import pandas as pd
                    ev = pd.read_csv(evp)
                    rec["events"] = {str(k): int(v) for k, v in
                                     ev["kind"].value_counts().items()}
                except Exception:  # noqa: BLE001
                    pass
            # §7.5 M04-D：原始输出 Q vs dry-check 后有效 Q
            if c in ("M04-B", "M04-D"):
                rec["raw_vs_effective_q"] = _raw_vs_effective(evp)
        a = _last_wd(ca) if ca.exists() else None
        b = _last_wd(cp) if cp.exists() else None
        if a is not None and b is not None and a.shape == b.shape:
            rec["cuda_vs_cpu"] = dict(
                wd_max_abs_diff_m=float(np.abs(a - b).max()),
                wd_rmse_m=float(np.sqrt(np.mean((a - b) ** 2))),
                cuda_sum_m3=float(a.sum()) * 2500.0,
                cpu_sum_m3=float(b.sum()) * 2500.0,
                cuda_wet_cells=int((a > 0).sum()),
                cpu_wet_cells=int((b > 0).sum()),
                cuda_negative=int((a < 0).sum()),
                cpu_negative=int((b < 0).sum()),
            )
        cases[c] = rec
    return cases


def _raw_vs_effective(evp: Path) -> dict:
    """统计 dry-check 事件中原始 Q 与有效 Q 的差异（§7.5 M04-D）。"""
    import pandas as pd
    if not evp.exists() or evp.stat().st_size < 100:
        return {}
    ev = pd.read_csv(evp)
    dry = ev[ev["kind"] == "dry"]
    if dry.empty:
        return dict(n_dry=0)
    cols_raw = ["qx0_raw", "qx1_raw", "qy0_raw", "qy1_raw"]
    cols_eff = ["qx0_eff", "qx1_eff", "qy0_eff", "qy1_eff"]
    raw_abs = sum(dry[c].abs().sum() for c in cols_raw)
    eff_abs = sum(dry[c].abs().sum() for c in cols_eff)
    diff = sum((dry[a] - dry[b]).abs().sum() for a, b in zip(cols_raw, cols_eff))
    return dict(
        n_dry=int(len(dry)),
        wd_weight_min=float(dry["wd_weight"].min()),
        wd_weight_median=float(dry["wd_weight"].median()),
        wd_weight_max=float(dry["wd_weight"].max()),
        sum_abs_flux_raw_m2s=float(raw_abs),
        sum_abs_flux_effective_m2s=float(eff_abs),
        sum_abs_flux_change_m2s=float(diff),
        fraction_of_raw_flux_limited=float(diff / raw_abs) if raw_abs else None,
        dV_raw_sum_m3=float(dry["dV_raw"].sum()),
        dV_lim_sum_m3=float(dry["dV_lim"].sum()),
        note=("原始 Q = update_H 读取的 .Qx/.Qy（raw）；有效 Q = dry-check 后"
              "单元局部缩放采用的通量（eff）。二者差即 V_drycheck_delta 的来源。"),
    )


def acceptance(cases: dict) -> dict:
    """按 PLAN23 §7 通过条件做最小自动判定（diagnostic status only）。"""
    checks = []
    def add(name, ok, detail):
        checks.append(dict(check=name, pass_=bool(ok), detail=detail))
    c = cases.get("M01-A", {})
    vtot = abs(c.get("V_all_fp64_last_m3", 0.0))
    add("M01-A storage drift",
        abs(c.get("R_step_m3", 1e9)) < 1e-6 * max(1.0, vtot),
        f"R={c.get('R_step_m3')}, V={vtot}")
    c = cases.get("M02-B", {})
    add("M02-B rain ledger closed", abs(c.get("R_step_m3", 1e9)) < 1e-3,
        f"R={c.get('R_step_m3')}")
    c = cases.get("M04-B", {})
    add("M04-B drycheck triggered", c.get("drycheck_count", 0) > 0,
        f"dry={c.get('drycheck_count')}, clip={c.get('clip_count')}")
    add("M04-B face mismatch quantified",
        "V_face_mismatch_valid_m3" in c,
        f"mismatch={c.get('V_face_mismatch_valid_m3')}")
    c = cases.get("M05-B", {})
    add("M05-B drain_nodata path separated",
        c.get("V_nodata_drain_m3", 0.0) > 0 or c.get("n_nodata", 0) > 0,
        f"drain={c.get('V_nodata_drain_m3')}")
    # v2 新增检查：§6.3 dt_next、§6.4 全字段、§6.7 host 复算、§7.1 压力测试
    c = cases.get("M02-C", {})
    exp = c.get("V_rain_expected_m3") or 0.0
    act = c.get("V_rain_uniform_actual_m3") or 0.0
    rel = abs(exp - act) / exp if exp else 0.0
    add("M02-C rain actual ~= expected (variable dt, float32 H rounding)",
        rel < 1e-3,
        f"expected={exp:.3f}, actual={act:.3f}, rel_diff={rel:.3e}")
    c = cases.get("M04-D", {})
    rv = c.get("raw_vs_effective_q") or {}
    add("M04-D raw vs effective Q quantified",
        bool(rv.get("n_dry", 0) > 0 and rv.get("sum_abs_flux_change_m2s", 0) > 0),
        f"n_dry={rv.get('n_dry')}, change={rv.get('sum_abs_flux_change_m2s')}")
    c = cases.get("M01-A", {})
    add("M01-A audit v2 fields present",
        c.get("audit_version") == "v2" and c.get("V_rain_expected_m3") is not None,
        f"audit_dir={c.get('audit_dir')}, version={c.get('audit_version')}")
    for stress in ("M07-stress", "M08-stress"):
        c = cases.get(stress, {})
        add(f"{stress} larger-grid ledger complete",
            bool(c.get("steps", 0) > 0 and c.get("identity_max_abs_m3", 1e9) < 1e-6
                 and abs(c.get("R_step_m3", 1e9)) < 10.0),
            f"steps={c.get('steps')}, R={c.get('R_step_m3')}, "
            f"identity={c.get('identity_max_abs_m3')}")
    return dict(checks=checks,
                status="diagnostic_pass" if all(x["pass_"] for x in checks)
                else "diagnostic_inconclusive")


def load_or_empty(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}
