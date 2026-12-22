#!/usr/bin/env python3
"""WP31 / P7：区域参数化与独立验证体系 —— 设计层复核（不改任何参数/不率定）。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main():
    ont = yaml.safe_load((CFG / "regional_parameter_ontology.yaml").read_text())
    layers = ont["parameter_layers"]
    pd.DataFrame([{k: (v if not isinstance(v, (list, dict)) else str(v)) for k, v in l.items()} for l in layers]).to_csv(
        REP / "WP31_PARAMETER_LAYER_TABLE.csv", index=False, encoding="utf-8-sig")

    focus = [
        dict(region="ningming_E2", phase="calibration/process", focus="河道传播、上游来流、河床断面、GF-3",
             allowed_evidence="E2 calibration target (not independent)", forbid="不得把 E2 当独立验证"),
        dict(region="guigang_2024-09", phase="conditional_diagnostic", focus="Q 约束 + Z 条件诊断 + SAR 空间证据",
             allowed_evidence="BOUNDARY_CONSTRAINT; CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC; SPATIAL_DIAGNOSTIC",
             forbid="Z 不得当独立验证；SAR 选过参数则降级"),
        dict(region="jiulong_2024-09", phase="conditional_diagnostic", focus="城市排水网络、暗渠、泵站、涵洞、退水过程",
             allowed_evidence="weak recession diagnostic only", forbid="不称洪峰验证；排水资料缺失记 UNKNOWN"),
        dict(region="E3_blind", phase="independent_validation", focus="必须等所有方案冻结后再申请独立盲验证",
             allowed_evidence="NOT_OPEN", forbid="不得打开 E3、不得提前用"),
    ]
    pd.DataFrame(focus).to_csv(REP / "WP31_REGION_FOCUS_ACTIONS.csv", index=False, encoding="utf-8-sig")

    txt = f"""# WP31 / P7：区域参数化与独立验证体系（设计复核，DESIGN_ONLY）

- 状态：`DESIGN_ONLY__NO_CALIBRATION__DIAGNOSTIC_ONLY`；时间 {now()}
- 依据：WP20 `regional_parameter_ontology.yaml` + WP21 `calibration_validation_split.yaml`；
  本轮只复核层级结构与硬规则，**不率定、不跑模型、不改任何参数**。

## 1. 层级结构（不得三个案例各自自由调一套）

`theta(region, reach, event) = f(global_coefficients, hydrogeomorphic_features) + regional_effect + event_forcing`

| layer | 跨区汇聚 | 状态 |
|---|---|---|
"""
    for l in layers:
        txt += f"| {l['layer_id']} | {l['cross_region_pooling']} | {l['status']} |\n"
    txt += f"""
- **禁止无约束各自调参**：允许的层级结构 = `shared parameter law + regional hydrogeomorphic features + local shrinkage deviation`。
- 分层：`solver_global`（固定）→ `channel_class` / `floodplain_landcover`（partial pooling）→
  `soil_geology_runoff` / `urban_drainage`（regional type prior；urban 数据 MISSING 无率定）→
  `event_forcing`（非静态参数）→ `observation_operator`（冻结，不是参数）。
- **事件 Q(t) 不得通过改 Manning n 补偿**（hard rule，`event_driven_is_not_a_static_parameter`）。
- 数据可用性：11 特征中 soil_lithology_karst / drainage_structure_density / tidal_backwater_flag 为 MISSING。
- **分区只作候选/管理标签，不得用行政区划替代水文地貌分区**。

## 2. 区域重点（`WP31_REGION_FOCUS_ACTIONS.csv`）

- **宁明**：河道传播、上游来流、河床断面、GF-3（E2 = calibration，非独立）。
- **贵港**：Q 约束 + Z 条件诊断，结合 SAR 空间证据（CONDITIONAL；Z 不得独立验证）。
- **久隆**：城市排水网络、暗渠、泵站、涵洞、退水过程（弱退水诊断，不称洪峰验证）。
- **新事件 E3**：保持 **NOT_OPEN**，所有方案冻结后再申请独立盲验证。

## 3. 独立验证协议（WP21 已冻结）

- split：E2=calibration；贵港 2024-09 与 E1 2026-08=conditional_diagnostic；E3_BLIND=independent_validation 且 **NOT_OPEN**。
- 0 条 `independent_validation=true` 观测（WP21 leakage report 35 CLEAN / 0 claim）。
- 规则：任何参数/情景选择用过的观测不得再称独立；若 Z 用于选 B2 → `CALIBRATION_TARGET`；
  GF-3 若参与选择 → 降级；GloFAS/ERA5 是再分析先验，不是实测验证。

## 4. 本轮不做的（边界）

- 未训练区域参数、未做新率定、未改任何 C0/正式输入/评分/门禁
  （S11 FAIL、S12 LOCKED、E1 shadow、E3 NOT_OPEN、WP06 GATE_NOT_PASSED 未变）。
"""
    (REP / "WP31_REGIONAL_PARAMETERIZATION_VALIDATION_FRAMEWORK.md").write_text(txt, encoding="utf-8")

    outs = ["reports/plan24_r2/WP31_REGIONAL_PARAMETERIZATION_VALIDATION_FRAMEWORK.md",
            "reports/plan24_r2/WP31_PARAMETER_LAYER_TABLE.csv",
            "reports/plan24_r2/WP31_REGION_FOCUS_ACTIONS.csv",
            "scripts/plan24_r2/24r2_wp31_regional_param_framework.py"]
    man = dict(wp="WP31", created_utc=now(), status="DESIGN_ONLY__NO_CALIBRATION",
               outputs={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in outs if (ROOT / p).exists()})
    (MAN / "wp31_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP31 done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
