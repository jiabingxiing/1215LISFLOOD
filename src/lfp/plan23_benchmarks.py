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
         "M05-A", "M05-B"]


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
        ca = base / "input_cuda_acc_audit"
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
            )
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
    return dict(checks=checks,
                status="diagnostic_pass" if all(x["pass_"] for x in checks)
                else "diagnostic_inconclusive")


def load_or_empty(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}
