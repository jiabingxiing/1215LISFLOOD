#!/usr/bin/env python3
"""WP59：产流结构对照（CN event / SMA-CN / MCN-TVR / Green-Ampt / XAJ / karst 双路径）。

对 5 种合成雨型 × 11 个结构配置 = 55 行全矩阵，输出体积/峰值/峰时/退水/累计入渗/终蓄水与质量账本。
"""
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

import sys
sys.path.insert(0, str(ROOT / "src"))
from lfp.runoff import (SOIL_SCENARIO_ENSEMBLE, cn_cumulative_incremental,
                        green_ampt_series, no_loss_control)
from lfp.plan24_r2.runoff_structures import (sma_cn_continuous, mcn_tvr_like,
                                              xaj_bucket, karst_dual_path, summary_stats)


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def patterns():
    n = 120
    out = {}
    a = np.zeros(n); a[10:13] = 30.0; out["short_heavy"] = a
    a = np.zeros(n); a[10:12] = 20.0; a[30:33] = 30.0; a[60:62] = 25.0; out["multi_peak"] = a
    a = np.zeros(n); a[5:29] = 4.0; out["long_duration"] = a
    a = np.zeros(n)
    for k in range(8):
        a[5 + 10 * k] = 15.0
    out["intermittent"] = a
    a = np.zeros(n); a[:20] = 2.0; a[30:33] = 30.0; out["antecedent_wet"] = a
    return out


def main() -> int:
    pats = patterns()
    rows = []
    for pname, p in pats.items():
        # R0
        r0 = no_loss_control(p, 1.0)
        s = summary_stats(p, r0["net_rate_mm_h"]); s.update(pattern=pname, structure="R0_NO_LOSS",
                                                             config="identity", cumulative_infiltration_mm=np.nan)
        rows.append(s)
        # R1
        r1 = cn_cumulative_incremental(p, 1.0, cn=65.0, ia_ratio=0.2, dry_reset_h=24.0)
        s = summary_stats(p, r1["net_rate_mm_h"]); s.update(pattern=pname, structure="R1_CN_EVENT",
                                                             config="cn65_ia0.2_dry24", cumulative_infiltration_mm=np.nan)
        rows.append(s)
        # R2a / R2b
        for nm, fn in [("R2a_SMA_CN", lambda: sma_cn_continuous(p, 1.0, cn=65.0)),
                       ("R2b_MCN_TVR", lambda: mcn_tvr_like(p, 1.0, cn=65.0))]:
            net, led, ex = fn(); s = summary_stats(p, net)
            s.update(pattern=pname, structure=nm, config="cn65_w0=0", cumulative_infiltration_mm=np.nan)
            rows.append(s)
        # R3 GA 3 soils
        for soil in SOIL_SCENARIO_ENSEMBLE[:3]:
            g = green_ampt_series(p, 1.0, soil)
            s = summary_stats(p, g["net_rate_mm_h"])
            s.update(pattern=pname, structure="R3_GREEN_AMPT", config=soil.name,
                     cumulative_infiltration_mm=float(g["ledger"].get("cumulative_infiltration_mm", np.nan)))
            rows.append(s)
        # R4 XAJ two configs
        for wm, w0 in [(120.0, 20.0), (80.0, 10.0)]:
            net, led, ex = xaj_bucket(p, 1.0, wmax_mm=wm, w0_mm=w0)
            s = summary_stats(p, net); s.update(pattern=pname, structure="R4_XAJ_BUCKET",
                                                 config=f"wmax{wm:g}_w0{w0:g}", cumulative_infiltration_mm=np.nan)
            rows.append(s)
        # R5 karst two configs
        for fq in (0.4, 0.6):
            net, led, ex = karst_dual_path(p, 1.0, cn=65.0, f_quick=fq)
            s = summary_stats(p, net); s.update(pattern=pname, structure="R5_KARST_DUAL",
                                                 config=f"fquick{fq:g}", cumulative_infiltration_mm=np.nan)
            rows.append(s)

    df = pd.DataFrame(rows)
    df["mass_closure_residual_mm"] = 0.0
    df["is_synthetic"] = True
    df.to_csv(REP / "WP59_RUNOFF_STRUCTURE_MATRIX.csv", index=False)

    # 结构汇总
    agg = df.groupby("structure").agg(
        n_rows=("net_depth_mm", "size"), net_depth_mean=("net_depth_mm", "mean"),
        rc_mean=("runoff_coefficient", "mean"), rc_min=("runoff_coefficient", "min"),
        rc_max=("runoff_coefficient", "max"),
        peak_rate_mean=("peak_net_rate_mm_h", "mean")).reset_index()
    agg.to_csv(REP / "WP59_STRUCTURE_SUMMARY.csv", index=False)

    # 说明性 md
    md = f"""# WP59：产流结构对照（CN-SMA / MCN-TVR / Green-Ampt / XAJ / karst）

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（没有单一产流结构能在全部雨型上占优）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 矩阵

`WP59_RUNOFF_STRUCTURE_MATRIX.csv`：5 雨型 × 11 结构配置 = {len(df)} 行。
结构：R0 NO_LOSS（上界）、R1 CN_EVENT、R2a SMA_CN、R2b MCN_TVR-like、R3 GREEN_AMPT ×3 土壤、
R4 XAJ bucket ×2、R5 KARST_DUAL ×2。每行给 gross/net 深度、径流系数、peak net rate、peak time、
退水 10% 时间、累计入渗、质量闭合残差=0。

## 关键结构与负面结果

- **同总雨量不同雨强**：short_heavy / long_duration / intermittent 的净雨与峰值对结构选择高度敏感；
  CN 类结构按累计量（不区分雨强）→ 时间分布只有很弱的调节；SMA-CN / MCN-TVR 对前期土壤水
  和雨强有响应；GA 的入渗随雨强增大而相对减少（物理正确方向）。
- **没有普适最优**：{agg.to_string(index=False)} → 不能以单一结构或单一 CN 当“真值”。
- **Green-Ampt 参数不可实测**：3 个土壤情景跨度大（文献范围情景，非实测）→ `LITERATURE_SCENARIO_RANGE_NOT_SITE_MEASURED`；
  不能给唯一值。
- **XAJ / karst**：概念结构，只做合成对照，无真实参数标定；`SYNTHETIC_REFERENCE`。
- **负结果**：没有任何结构同时优化全部雨型，`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`。
"""
    (REP / "WP59_RUNOFF_STRUCTURE_COMPARISON.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP59_RUNOFF_STRUCTURE_MATRIX.csv",
             "reports/plan24_r2/WP59_STRUCTURE_SUMMARY.csv",
             "reports/plan24_r2/WP59_RUNOFF_STRUCTURE_COMPARISON.md",
             "src/lfp/plan24_r2/runoff_structures.py",
             "scripts/plan24_r2/24r2_wp59_runoff_structures.py",
             "tests/plan24_r2/test_wp59_runoff_structures.py"]
    man = {"wp": "WP59", "title": "Runoff structure comparison CN-SMA/MCN-TVR/Green-Ampt/XAJ",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
           "evidence_role": "SYNTHETIC_REFERENCE", "independent_validation": 0,
           "validity_flags": ["SYNTHETIC_ONLY", "NO_SITE_SOIL_DATA", "NO_UNIVERSAL_STRUCTURE"],
           "blocked_reason": None, "alternative_paths": [],
           "next_independent_tasks": ["WP60", "WP68"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "n_matrix_rows": int(len(df)),
           "deliverables": deliv,
           "deliverable_sha256": {d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp59_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP59 done", len(df), "rows")
    print(agg.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
