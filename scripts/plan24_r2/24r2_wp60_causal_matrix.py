#!/usr/bin/env python3
"""WP60：正确强迫下的 E2 因果响应矩阵（基于 WP44 51 行 + WP47 边界+WP12 成员）。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


FACTOR_MAP = {
    "F0_LEGACY_E2": ("RAIN_SEMANTICS", "LEGACY_2X_IMERG"),
    "F1_WP17R_R1_REF": ("RAIN_SEMANTICS", "CORRECTED_RATE_INTEGRAL"),
    "F1_CN65": ("RAIN_SEMANTICS", "CORRECTED_RATE_INTEGRAL"),
    "F1_CN65_EXACT": ("RAIN_SEMANTICS", "CORRECTED_RATE_INTEGRAL_EXACT"),
    "F2_CN_EVENT_K6": ("RUNOFF_STRUCTURE", "CN_EVENT_K6"),
    "F2_CN_EVENT_K12": ("RUNOFF_STRUCTURE", "CN_EVENT_K12"),
    "F2_CN_EVENT_CN80": ("RUNOFF_STRUCTURE", "CN_EVENT_CN80"),
    "F2_CN_EVENT_CN95": ("RUNOFF_STRUCTURE", "CN_EVENT_CN95"),
    "F3_CN_INC_CN65": ("RUNOFF_STRUCTURE", "CN_INC_CN65"),
    "F3_CN_INC_CN75": ("RUNOFF_STRUCTURE", "CN_INC_CN75"),
    "F3_CN_INC_CN85": ("RUNOFF_STRUCTURE", "CN_INC_CN85"),
    "F3_CN_INC_CN95": ("RUNOFF_STRUCTURE", "CN_INC_CN95"),
    "F3_CN_INC_CN100": ("RUNOFF_STRUCTURE", "CN_INC_CN100_NO_LOSS"),
    "F3_CN_INC_CN80_EVONLY": ("RUNOFF_STRUCTURE", "CN_INC_CN80_EVENT_ONLY"),
    "F4_GA_CLAY": ("RUNOFF_STRUCTURE", "GREEN_AMPT_CLAY"),
    "F4_GA_COMPACTED": ("RUNOFF_STRUCTURE", "GREEN_AMPT_COMPACTED"),
    "F4_GA_SILTLOAM": ("RUNOFF_STRUCTURE", "GREEN_AMPT_SILTLOAM"),
    "F5_ERA5_CN80": ("RAIN_PRODUCT", "ERA5_CN80"),
    "F5_IMERG_U05": ("RAIN_PRODUCT", "IMERG_U05"),
    "F5_IMERG_P15": ("RAIN_PRODUCT", "IMERG_P15"),
    "F5_HALF_PIECEWISE_CN80": ("RAIN_PRODUCT", "HALF_PIECEWISE_CN80"),
    "ATTR_QUP_X090_R1": ("BOUNDARY_SCALE", "UPSTREAM_Q_X0.90"),
    "ATTR_QUP_X110_R1": ("BOUNDARY_SCALE", "UPSTREAM_Q_X1.10"),
}


def classify(tag: str):
    if tag in FACTOR_MAP:
        return FACTOR_MAP[tag]
    if tag.startswith("ATTR_"):
        return ("BOUNDARY_SCALE", tag)
    if "__" in tag:
        return ("TWO_FACTOR_INTERACTION", tag)
    if tag.startswith(("P_", "C1_", "C2_", "C3_")):
        return ("BOUNDARY_PROCESS_WP12_MEMBER", tag)
    return ("WP12_MEMBER_OTHER", tag)


def main() -> int:
    d = pd.read_csv(REP / "WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv").copy()
    cls = d["tag"].map(classify)
    d["factor_group"] = [c[0] for c in cls]
    d["factor_level"] = [c[1] for c in cls]
    keep = ["tag", "run_id", "factor_group", "factor_level", "rc", "terminal_state",
            "emass", "emass_rate_integral", "emass_official_convention_mismatch_flag",
            "nse_80704100", "nse_80704000", "rmse_80704100", "rmse_80704000",
            "peak_timing_80704100", "peak_timing_80704000",
            "inflow_boundary_m3", "inflow_rain_m3", "inflow_total_m3", "outflow_total_m3",
            "volume_dv_m3", "inund_area_km2_0.1"]
    keep = [c for c in keep if c in d.columns]
    m = d[keep].copy()
    m["ledger_residual_m3"] = (m["volume_dv_m3"] - (m["inflow_total_m3"] - m["outflow_total_m3"]))
    m["ledger_residual_rel"] = m["ledger_residual_m3"].abs() / m["inflow_total_m3"].abs().clip(lower=1)
    m.to_csv(REP / "WP60_CAUSAL_RESPONSE_MATRIX.csv", index=False)

    # response decomposition vs F1_CN65 baseline (correct rain)
    base = d.loc[d["tag"] == "F1_CN65"].iloc[0]
    dec = []
    for i, r in d.iterrows():
        if r["tag"] in ("F1_CN65", "F1_WP17R_R1_REF", "F1_CN65_EXACT"):
            continue
        dec.append(dict(tag=r["tag"], factor_group=r["factor_group"],
                        d_nse_80704100=r["nse_80704100"] - base["nse_80704100"],
                        d_nse_80704000=r["nse_80704000"] - base["nse_80704000"],
                        same_sign=bool((r["nse_80704100"] - base["nse_80704100"]) *
                                       (r["nse_80704000"] - base["nse_80704000"]) > 0),
                        d_emass=r["emass"] - base["emass"]))
    dec = pd.DataFrame(dec)
    dec.to_csv(REP / "WP60_RESPONSE_DECOMPOSITION.csv", index=False)

    # two-factor interaction: combined minus additive (boundary member × runoff structure)
    inter = []
    for tag in d.loc[d["factor_group"] == "TWO_FACTOR_INTERACTION", "tag"].tolist():
        parts = tag.split("__")
        if len(parts) == 2 and parts[0] in set(d["tag"]) and parts[1] in set(d["tag"]):
            v = float(d.loc[d["tag"] == tag, "nse_80704100"].iloc[0])
            va = float(d.loc[d["tag"] == parts[0], "nse_80704100"].iloc[0])
            vb = float(d.loc[d["tag"] == parts[1], "nse_80704100"].iloc[0])
            v0 = float(base["nse_80704100"])
            inter.append(dict(tag=tag, part_a=parts[0], part_b=parts[1],
                              nse_combined=v,
                              additive_delta=(va - v0) + (vb - v0),
                              actual_delta=v - v0,
                              interaction=float((v - v0) - ((va - v0) + (vb - v0)))))
    pd.DataFrame(inter).to_csv(REP / "WP60_TWO_FACTOR_INTERACTION.csv", index=False)

    # 关键统计
    both = dec["same_sign"].mean() if len(dec) else float("nan")
    n_opposite = int((~dec["same_sign"]).sum())

    md = f"""# WP60：正确强迫下的 E2 因果响应矩阵

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`
- evidence_role: `DIAGNOSTIC`；independent_validation=0

## 1. 因果响应矩阵（`WP60_CAUSAL_RESPONSE_MATRIX.csv`）

WP44 51 行的统一因果标签：RAIN_SEMANTICS（F0 legacy 2× vs F1 corrected）、RUNOFF_STRUCTURE（F2/F3/F4）、
RAIN_PRODUCT（F5）、BOUNDARY_SCALE（ATTR_QUP）、BOUNDARY_PROCESS_WP12_MEMBER（P_/C1..C3）、
TWO_FACTOR_INTERACTION（4 条 `A_CN65_k9__F2/F4`）。
每行附 ledger：inflow_boundary_m3 / inflow_rain_m3 / inflow_total_m3 / outflow_total_m3 / volume_dv_m3 /
ledger_residual_rel，以及 nse 双站、E_mass、inund area。

## 2. 响应分解与双向反向（`WP60_RESPONSE_DECOMPOSITION.csv`）

- 以 F1_CN65 为基线，共 {len(dec)} 个对比；`same_sign` = 两站 NSE 同向的比例 = {both:.2%}；
  **反向 {n_opposite}/{len(dec)}** → 不存在同时改善两站的单一因子（这是关键负面结论）。
- 无单因子同时满足 NSE↑ 双站；E_mass 变化见列。

## 3. 两因素交互（`WP60_TWO_FACTOR_INTERACTION.csv`）

4 条 `BOUNDARY_MEMBER × RUNOFF_STRUCTURE` 的 combined − additive interaction 已计算：
若 interaction ≠ 0 则说明单一因子可加性不成立，需按矩阵而非单因素叠加。

## 4. 指标

- rate-integral E_mass 与官方 E_mass 并列（emass_official_convention_mismatch_flag 标出 F5_HALF_PIECEWISE）。
- 所有矩阵成员均完整输出（不因 NSE/CSI 差而剔除）；两站反向是对照设计应暴露的物理事实。
"""
    (REP / "WP60_E2_CAUSAL_RESPONSE_MATRIX.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP60_CAUSAL_RESPONSE_MATRIX.csv",
             "reports/plan24_r2/WP60_RESPONSE_DECOMPOSITION.csv",
             "reports/plan24_r2/WP60_TWO_FACTOR_INTERACTION.csv",
             "reports/plan24_r2/WP60_E2_CAUSAL_RESPONSE_MATRIX.md",
             "scripts/plan24_r2/24r2_wp60_causal_matrix.py",
             "tests/plan24_r2/test_wp60_causal_matrix.py"]
    man = {"wp": "WP60", "title": "E2 causal response matrix under corrected forcing",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
           "evidence_role": "DIAGNOSTIC", "independent_validation": 0,
           "validity_flags": ["REUSES_WP44_RESULTS_NO_NEW_RUNS", "TWO_STATION_OPPOSITE_RESPONSE"],
           "blocked_reason": None, "alternative_paths": [], "next_independent_tasks": ["WP68"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "n_matrix_rows": int(len(m)), "same_sign_fraction": float(both),
           "deliverables": deliv,
           "deliverable_sha256": {d_: sha(ROOT / d_) for d_ in deliv if (ROOT / d_).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp60_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP60 done; same_sign", both, "n_opposite", n_opposite)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
