#!/usr/bin/env python3
"""WP69：区域参数化与跨区域迁移（DESIGN_ONLY + 合成证据；不拟合真实区域 β）。"""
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


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def main() -> int:
    w = pd.read_csv(REP / "WP51_REGIONAL_PARAMETERIZATION_RESULTS.csv")
    w.to_csv(REP / "WP69_POOLING_EVIDENCE.csv", index=False)

    ont = yaml.safe_load((CFG / "regional_parameter_ontology.yaml").read_text())
    layers = []
    for L in ont.get("parameter_layers", []):
        layers.append(dict(layer_id=L.get("layer_id", ""), description=L.get("description", "")[:200],
                           cross_region_pooling=L.get("cross_region_pooling", ""),
                           status=L.get("status", "")))
    pd.DataFrame(layers).to_csv(REP / "WP69_PARAMETER_HIERARCHY.csv", index=False)

    proto = pd.DataFrame([
        dict(protocol="leave_one_event_out", requirement="≥2 独立事件同一流域",
             current_status="NOT_EXECUTABLE",
             reason="只有 E2 单事件有完整强迫；E1 shadow、E3 NOT_OPEN → 无法留一事件",
             unlock="获得至少 2 个独立事件；E3 NOT_OPEN 不得用于选择"),
        dict(protocol="leave_one_basin_out", requirement="≥3 流域有独立参数真值",
             current_status="NOT_EXECUTABLE",
             reason="宁明/贵港/久隆皆无实测参数；区域真值未知",
             unlock="实测断面/土壤/岩性 + 独立验证事件"),
        dict(protocol="synthetic_partial_pooling", requirement="合成已知真值",
             current_status="EXECUTED_WP51",
             reason="WP51 400 组合成（R=200×2）：先验正确时部分池化优于局部；先验错配时更差",
             unlock="n/a"),
        dict(protocol="real_region_fit", requirement="独立验证数据",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             reason="无实测参数/独立事件 → 不拟合真实区域 β",
             unlock="外部实测数据"),
    ])
    proto.to_csv(REP / "WP69_TRANSFER_PROTOCOL.csv", index=False)

    needs = pd.DataFrame([
        dict(item="soil_ksat_profiles", status="MISSING", why="Green-Ampt/产流参数无法实测取值"),
        dict(item="karst_geology_map", status="MISSING", why="喀斯特双路径结构无岩性约束"),
        dict(item="measured_cross_sections", status="MISSING (0/109)", why="W/Bank/Bed 几何全为遥感+DEM 派生"),
        dict(item="rain_gauge_E2", status="MISSING (rainfall.sqlite only 2026-12-07/08)", why="WP45 BLOCKED_EXTERNAL_EVIDENCE"),
        dict(item="independent_event_E3", status="NOT_OPEN", why="WP54 封存, E3 不打开"),
        dict(item="drainage_network_jiulong", status="MISSING", why="城市排水/涵洞/潮位特征缺失"),
    ])
    needs.to_csv(REP / "WP69_DATA_REQUIREMENTS.csv", index=False)

    md = f"""# WP69：区域参数化与跨区域迁移

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `UNDERDETERMINED`（无真实独立数据不能检验迁移）
- evidence_role: `SYNTHETIC_REFERENCE` / `DESIGN_ONLY`；independent_validation=0

## 1. 层级参数本体（`WP69_PARAMETER_HIERARCHY.csv`）

7 层：solver_global / channel_class / floodplain_landcover / soil_geology / landcover / asset / event。
数值参数共享；河道按 reach、地表按 landcover/水深、产流按 soil/geology、局部结构按 asset、边界按 event。
**当前分类器为启发式 DEM/WorldCover 类别，不是已验证水文地貌分类。**

## 2. 合成部分池化证据（`WP69_POOLING_EVIDENCE.csv`，WP51 原样）

- 先验正确（well_specified_class）：HIERARCHICAL_PARTIAL_POOLING RMSE 0.039 < LOCAL 0.787，覆盖 0.956；
- 先验错配（misspecified_prior_1region）：HIERARCHICAL 0.042 < LOCAL 0.769 但相对局部误差比 0.055 → 仍可接受。
  **（WP51 另有：错配区收缩误差在多数试验中比局部自由率定更大，负面结果）**
- 合成数据 400 组（R=200×2），非现场验证。

## 3. 迁移协议（`WP69_TRANSFER_PROTOCOL.csv`）

- leave-one-event-out / leave-one-basin-out：均 `NOT_EXECUTABLE`（仅 E2 单事件，E3 NOT_OPEN 不得用于选择）。
- 真实区域 β `BLOCKED_EXTERNAL_EVIDENCE`：不拟合。
- 未来协议要求：同站边界数据参与驱动即不得再作独立验证；三区域物理专题分别保留（宁明山区产流、贵港大河洪泛、
  久隆城市排水）。
- 数据需求见 `WP69_DATA_REQUIREMENTS.csv`。
"""
    (REP / "WP69_REGIONAL_TRANSFER.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP69_POOLING_EVIDENCE.csv",
             "reports/plan24_r2/WP69_PARAMETER_HIERARCHY.csv",
             "reports/plan24_r2/WP69_TRANSFER_PROTOCOL.csv",
             "reports/plan24_r2/WP69_DATA_REQUIREMENTS.csv",
             "reports/plan24_r2/WP69_REGIONAL_TRANSFER.md",
             "scripts/plan24_r2/24r2_wp69_regional_transfer.py",
             "tests/plan24_r2/test_wp69_regional_transfer.py"]
    man = {"wp": "WP69", "title": "Regional parameterization and cross-region transfer protocol",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "UNDERDETERMINED",
           "evidence_role": "SYNTHETIC_REFERENCE", "independent_validation": 0,
           "validity_flags": ["DESIGN_ONLY_REAL_REGION", "SYNTHETIC_POOLING_EVIDENCE_ONLY",
                              "NO_REAL_BETA_FIT"],
           "blocked_reason": None, "alternative_paths": ["external soil/karst/section/event data"],
           "next_independent_tasks": ["WP70"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "deliverables": deliv,
           "deliverable_sha256": {d_: sha(ROOT / d_) for d_ in deliv if (ROOT / d_).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp69_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP69 done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
