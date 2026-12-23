#!/usr/bin/env python3
"""WP68：多观测参数可辨识性与观测设计（基于 WP53 结果 + 数据获取价值表）。"""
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


def main() -> int:
    d = pd.read_csv(REP / "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS.csv").copy()

    def status(r):
        if pd.isna(r.get("variance_reduction_n", np.nan)):
            st = r.get("sobol_ST_1", np.nan); st2 = r.get("sobol_ST_2", np.nan)
            if pd.isna(st):
                return "SOBOL_ONLY"
            return "SOBOL_DOMINANT" if (st or 0) > 0.5 else "SOBOL_WEAK"
        vn, vq = float(r["variance_reduction_n"]), float(r["variance_reduction_q"])
        if vn >= 0.9 and vq < 0.1:
            return "N_CONSTRAINED_Q_NOT"
        if vq >= 0.9 and vn < 0.1:
            return "Q_CONSTRAINED_N_NOT"
        if vn >= 0.9 and vq >= 0.9:
            return "BOTH_CONSTRAINED"
        return "PARTIAL"

    d["identifiability_status"] = d.apply(status, axis=1)
    cols = ["domain", "target", "parameter_pair", "variance_reduction_n", "variance_reduction_q",
            "post_corr_n_q", "post95_area_ratio_to_prior", "sobol_S_1", "sobol_ST_1",
            "sobol_S_2", "sobol_ST_2", "surrogate_r2", "identifiability_status"]
    cols = [c for c in cols if c in d.columns]
    d[cols].to_csv(REP / "WP68_IDENTIFIABILITY_MATRIX.csv", index=False)

    # 数据获取价值表：从 WP53 已有数字派生（非新实验）
    acq = [
        dict(candidate_observation="ADD_ONE_WATER_LEVEL_STATION (h_domain_mean)",
             constrains="n_scale", not_constrains="Q_scale",
             evidence="WP53: var_reduction_n=0.930, q=0.069, post_corr=0.999",
             value="n_scale 可约束到 93% 方差缩减；Q 仅 6.9%"),
        dict(candidate_observation="ADD_ONE_DISCHARGE_TIME_SERIES (Q_end_only)",
             constrains="Q_scale", not_constrains="n_scale",
             evidence="WP53: var_reduction_n=0.995, q=0.0015, post_corr=-0.540",
             value="Q 约束强，n 仍弱"),
        dict(candidate_observation="JOINT h + Q_end + Q_3600",
             constrains="n_scale and Q_scale", not_constrains="residual corr 0.96 remains",
             evidence="WP53: var_reduction_n=0.9989, q=0.9846, post95 area=0.000449",
             value="联合后两参数方差缩减 99.9%/98.5%（但仍高相关 0.96）"),
        dict(candidate_observation="MEASURED_CROSS_SECTION (109 sections 0 measured)",
             constrains="n_eff geometry (W/Bank/Bed)", not_constrains="",
             evidence="WP63: 0/109 实测断面；WP08 W_m_band 区间", value="几何不确定性主通道"),
        dict(candidate_observation="RAIN_GAUGE_E2_2026_07",
             constrains="rain forcing magnitude", not_constrains="",
             evidence="WP45: BLOCKED_EXTERNAL_EVIDENCE (rainfall.sqlite only 2026-12-07/08)",
             value="无法计算信息增益：数据缺失"),
        dict(candidate_observation="ADD_ONE_SAR_DATE",
             constrains="spatial water footprint", not_constrains="",
             evidence="WP48/WP62: CSI 0.05-0.07, FAR 0.92; 67.1% unobserved",
             value="当前观测算子有效信息有限"),
    ]
    pd.DataFrame(acq).to_csv(REP / "WP68_DATA_ACQUISITION_VALUE.csv", index=False)

    md = f"""# WP68：多观测参数可辨识性与实验设计

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（单观测下 n–Q 强补偿不可辨识）
- evidence_role: `CONDITIONAL_DIAGNOSTIC`；independent_validation=0

## 1. 可辨识性矩阵（`WP68_IDENTIFIABILITY_MATRIX.csv`）

由 WP53 的 25 点 n×Q 精确局部求解器 + Sobol/Morris 结果派生：
- `h_domain_mean_only`：var_reduction_n=0.930 / q=0.069，post_corr=0.999 → **N_CONSTRAINED_Q_NOT**；
- `Q_end_only`：n 99.5% / q 0.15% → **Q_CONSTRAINED_N_NOT**；
- `joint_3obs_h_Qend_Q3600`：99.9%/98.5%，post95 area=0.045% 先验 → **BOTH_CONSTRAINED**（残余相关 0.96）；
- 贵港响应面 surrogate：wse_peak 的 sobol_ST peak_scale≈1.0；CSI 的 shift_h ST≈0.64。

## 2. 数据获取价值（`WP68_DATA_ACQUISITION_VALUE.csv`）

加一个水位站只约束 n 不约束 Q；加一个流量时序只约束 Q；联合观测才会同时约束两参数；测断面/雨量计/SAR 的可约束对象与缺口。

## 3. 关键限定

- **不得把 WP53 合成数据的 0.045% 不确定性椭圆结论当作真实案例结果**：必须用真实数据的误差模型重新计算；
- 观测设计为「最有信息增益的外部数据需求清单」，不是新数据已获得。
"""
    (REP / "WP68_PARAMETER_IDENTIFIABILITY_DESIGN.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP68_IDENTIFIABILITY_MATRIX.csv",
             "reports/plan24_r2/WP68_DATA_ACQUISITION_VALUE.csv",
             "reports/plan24_r2/WP68_PARAMETER_IDENTIFIABILITY_DESIGN.md",
             "scripts/plan24_r2/24r2_wp68_identifiability_design.py",
             "tests/plan24_r2/test_wp68_identifiability_design.py"]
    man = {"wp": "WP68", "title": "Multi-observation parameter identifiability and experimental design",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "SUPPORTED_WITHIN_TESTED_DOMAIN",
           "evidence_role": "CONDITIONAL_DIAGNOSTIC", "independent_validation": 0,
           "validity_flags": ["DEMONSTRATES_N_Q_COMPENSATION", "SYNTHETIC_KEYS_NOT_REAL_CASE"],
           "blocked_reason": None, "alternative_paths": [], "next_independent_tasks": ["WP69", "WP70"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "deliverables": deliv,
           "deliverable_sha256": {d_: sha(ROOT / d_) for d_ in deliv if (ROOT / d_).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp68_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP68 done", len(d))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
