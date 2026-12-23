#!/usr/bin/env python3
"""WP67：M0–M4 阻力闭合统一比较（基于 WP50 152 行 + WP64 修正 M2 的补充）。"""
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


def classify(row):
    if not bool(row.get("ref_valid", True)):
        return "REFERENCE_INVALID"
    if bool(row.get("PASS", False)):
        return "PASS"
    if not bool(row.get("P1_Q_rel_err_le5pct", False)):
        return "MODEL_FORM_ERROR_Q"
    if not bool(row.get("P2_h_rmse_le0p05m", False)):
        return "MODEL_FORM_ERROR_H"
    if not bool(row.get("P3_mass_imbalance_le1e3", False)):
        return "MASS_CLOSURE_UNRESOLVED"
    if not bool(row.get("P4_t50_le10pct_and_peak_le10pct", False)):
        return "MODEL_FORM_ERROR_T50"
    if not bool(row.get("P5_uniform_no_degradation", False)):
        return "MODEL_FORM_ERROR_UNIFORM"
    return "OTHER"


def main() -> int:
    d = pd.read_csv(REP / "WP50_M0_M4_CLOSURES_RESULTS.csv")
    d["failure_mode"] = d.apply(classify, axis=1)

    # 统一比较矩阵：method × split 的 PASS 与有效参考
    g = d.groupby(["method", "split"]).agg(n=("PASS", "size"), n_valid=("ref_valid", "sum"),
                                             pass_count=("PASS", "sum")).reset_index()
    g["pass_rate_valid"] = g["pass_count"] / g["n_valid"].replace(0, np.nan)
    g.to_csv(REP / "WP67_UNIFIED_COMPARISON_MATRIX.csv", index=False)

    # failure mode 分类
    fm = d.groupby(["method", "failure_mode"]).size().reset_index(name="n")
    fm.to_csv(REP / "WP67_FAILURE_MODE_CLASSIFICATION.csv", index=False)

    # family × method pass
    fam = d.pivot_table(index="family", columns="method", values="PASS", aggfunc="sum", fill_value=0)
    fam.to_csv(REP / "WP67_EXTRAPOLATION_BY_FAMILY.csv")

    # split-only summary by method
    sm = d.groupby("method").agg(n=("PASS", "size"), n_valid=("ref_valid", "sum"),
                                   pass_count=("PASS", "sum"),
                                   q_rel_err_median=("Q_rel_err", "median"),
                                   h_rmse_median=("h_rmse_m", "median"),
                                   mass_closure_median=("mass_closure_coarse", "median")).reset_index()
    sm.to_csv(REP / "WP67_METHOD_SUMMARY.csv", index=False)

    # 修正 M2（WP64）补充行：仅作附加，不与旧 M2 行混列为同一方法
    fv = REP / "WP64_M2_FIXED_VALIDATION.csv"
    extra = None
    if fv.exists():
        x = pd.read_csv(fv)
        extra = x[[c for c in ("scenario", "method", "Q_rel_err", "h_rmse_m", "t50_rel_err", "mass_closure") if c in x.columns]].copy()
        extra.to_csv(REP / "WP67_M2_FIXED_SUPPLEMENT.csv", index=False)

    md = f"""# WP67：M0–M4 阻力闭合统一比较与适用域

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（无方法跨 family/holdout 取得普遍通过）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 统一矩阵（`WP67_UNIFIED_COMPARISON_MATRIX.csv`）

- WP50 152 行（8 方法 × 19 场景）统一按 method × split 汇总；有效参考行 144（8 行 `PARTIAL_WET_Qlow` 参考无效 →
  `COMPLETED_REFERENCE_INVALID`，永不计 PASS）。pass_count 全为 0 的 holdout 说明无泛化。
- `WP67_FAILURE_MODE_CLASSIFICATION.csv`：REFERENCE_INVALID / MODEL_FORM_ERROR_Q / MODEL_FORM_ERROR_H /
  MASS_CLOSURE_UNRESOLVED / MODEL_FORM_ERROR_T50 / MODEL_FORM_ERROR_UNIFORM 逐方法计数。
- `WP67_EXTRAPOLATION_BY_FAMILY.csv`：family × method 的 PASS 透视表（外推测试：角度/坡度/湿润/旋转）。
- `WP67_METHOD_SUMMARY.csv`：方法级 Q 相对误差、h_rmse、mass_closure 中位数。
- `WP67_M2_FIXED_SUPPLEMENT.csv`：WP64 修正 M2 的 8 场景补充（另表，不与旧 M2 混列——旧 M2 = IMPLEMENTATION_DEFECT）。
- 适用域图谱：见 family 透视表（无一个方法在 holdout 全过）。
"""
    (REP / "WP67_M0_M4_UNIFIED_COMPARISON.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP67_UNIFIED_COMPARISON_MATRIX.csv",
             "reports/plan24_r2/WP67_FAILURE_MODE_CLASSIFICATION.csv",
             "reports/plan24_r2/WP67_EXTRAPOLATION_BY_FAMILY.csv",
             "reports/plan24_r2/WP67_METHOD_SUMMARY.csv",
             "reports/plan24_r2/WP67_M2_FIXED_SUPPLEMENT.csv",
             "reports/plan24_r2/WP67_M0_M4_UNIFIED_COMPARISON.md",
             "scripts/plan24_r2/24r2_wp67_unified_comparison.py"]
    man = {"wp": "WP67", "title": "M0-M4 roughness closure unified comparison and applicability domain",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
           "evidence_role": "SYNTHETIC_REFERENCE", "independent_validation": 0,
           "validity_flags": ["UNIFIED_152_ROW_MATRIX", "REFERENCE_INVALID_8_ROWS", "NO_HOLDOUT_PASS"],
           "blocked_reason": None, "alternative_paths": [], "next_independent_tasks": ["WP68", "WP69", "WP70"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "deliverables": deliv,
           "deliverable_sha256": {d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp67_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP67 done")
    print(sm.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
