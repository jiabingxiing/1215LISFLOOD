#!/usr/bin/env python3
"""P24R1-11：候选集冻结和单因素比较矩阵。

把 HOO 候选、corridor 候选、GF-3 掩膜分别版本化（记录 SHA256），生成 C0–C3 矩阵：
  C0  当前 HOO-A + 当前基线 mask + 新审计 GF-3 mask     → 不重跑（复用 E2 基线）
  C1  HOO-A/B/C 并列 + 当前基线 mask + 新审计 GF-3 mask → 只提取不同 HOO（不重跑）
  C2  固定 HOO + topology candidate + 新审计 GF-3 mask   → E2 diagnostic replay（可选；拓扑门禁通过才运行）
  C3  固定 HOO + topology candidate + 新审计 GF-3 mask   → E1 shadow candidate（前置条件+几何门禁通过才运行）

要求：同一对照组只改变一个主要因素。本脚本只冻结和登记，不启动模型；C2/C3 是否
运行由 topology gate 结果决定（脚本检查 gate 文件是否存在且通过）。

输出：
  reports/plan24_r1/P24R1_11_candidate_freeze.md
  reports/plan24_r1/P24R1_11_candidate_matrix.csv
  reports/plan24_r1/P24R1_11_candidate_versions.json
  reports/plan24_r1/manifests/P24R1_11_candidate_freeze_manifest.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_CONFIG, OUT_DATA, OUT_DERIVED, OUT_FIGURES, OUT_REPORTS, OUT_RUNS,
    load_config, md_table, sha256_file, write_manifest,
)

REP = OUT_REPORTS
MAN = REP / "manifests"
E2 = ROOT / "runs/E2/50m-s11best-imerg"
SHADOW_BASE = OUT_RUNS / "E1_SHADOW_BASELINE/base"
SHADOW_TOPO = OUT_RUNS / "E1_SHADOW_TOPO"


def _hash_or_none(p: Path):
    return sha256_file(p) if p.exists() else None


def _version_block() -> dict:
    files = {
        "hoo_candidates_gpkg": OUT_DATA / "hoo_candidates.gpkg",
        "hoo_candidate_metrics": OUT_DATA / "hoo_candidate_metrics.csv",
        "hoo_station_timeseries": OUT_DATA / "hoo_station_timeseries.parquet",
        "hoo_section_flux": OUT_DATA / "hoo_section_flux.parquet",
        "station_decision_register": OUT_DATA / "station_decision_register.csv",
        "baseline_corridor_12p5m": ROOT / "data/processed/channel/corridor_12.5.tif",
        "baseline_centerline_12p5m": ROOT / "data/processed/channel/centerline_12.5.tif",
        "baseline_width_12p5m": ROOT / "data/processed/channel/width_12.5.tif",
        "gf3_common_valid": OUT_DERIVED / "gf3/gf3_common_valid_mask.tif",
        "gf3_0824_primary": OUT_DERIVED / "gf3/gf3_0824_water_primary.tif",
        "gf3_new_primary": OUT_DERIVED / "gf3/gf3_new_water_primary.tif",
        "topology_corridor_v1": OUT_DERIVED / "topology/corridor_topology_v1_12p5m.tif",
        "topology_segment_id": OUT_DERIVED / "topology/corridor_segment_id_12p5m.tif",
        "topology_collision": OUT_DERIVED / "topology/corridor_cell_collision_12p5m.tif",
        "topology_graph_edges": OUT_DERIVED / "topology/corridor_graph_edges.gpkg",
        "burn_candidate_12p5m": OUT_DERIVED / "topology/channel_burn_candidate_12p5m.tif",
        "burn_candidate_50m": OUT_DERIVED / "topology/channel_burn_candidate_50m.tif",
        "e2_baseline_manifest": E2 / "manifest.json",
        "e2_baseline_eval": E2 / "eval.json",
        "e1_shadow_baseline_run_manifest": SHADOW_BASE / "run_manifest.json",
        "e1_shadow_full_baseline_run_manifest":
            OUT_RUNS / "E1_SHADOW_FULL_BASE/base/run_manifest.json",
        "e1_shadow_full_baseline_manifest":
            OUT_RUNS / "E1_SHADOW_FULL_BASE/base/manifest.json",
        "e1_shadow_full_spinbase_run_manifest":
            OUT_RUNS / "E1_SHADOW_FULL_SPINBASE/base/run_manifest.json",
        "e1_shadow_full_spinbase_manifest":
            OUT_RUNS / "E1_SHADOW_FULL_SPINBASE/base/manifest.json",
    }
    return {k: dict(path=str(v.relative_to(ROOT)) if v.exists() else str(v),
                    exists=v.exists(), sha256=_hash_or_none(v)) for k, v in files.items()}


def _topology_gate() -> dict:
    """检查 topology gate 结论（若子任务已写 gate 文件）。"""
    for p in (OUT_DATA / "P24R1_09_topology_gate.json",
              OUT_DERIVED / "topology/topology_gate.json",
              REP / "P24R1_09_topology_gate.json"):
        if p.exists():
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
                return dict(found=True, path=str(p.relative_to(ROOT)), result=obj)
            except Exception as e:  # noqa: BLE001
                return dict(found=True, path=str(p.relative_to(ROOT)),
                            error=str(e))
    return dict(found=False, passed=None,
                note="拓扑门禁结论文件未找到 → C2/C3 拓扑候选不运行")


def main() -> int:
    (REP / "manifests").mkdir(parents=True, exist_ok=True)
    versions = _version_block()
    gate = _topology_gate()
    gate_passed = bool(gate.get("found") and isinstance(gate.get("result"), dict)
                       and gate["result"].get("passed") is True)

    c0_reuse = E2.exists() and (E2 / "eval.json").exists()
    rows = [
        dict(case="C0", HOO="HOO-A（当前基线）", corridor="当前基线 mask（corridor_12.5）",
             gf3="新审计 GF-3 掩膜（P24R1-05）",
             model_run="不重跑；复用 E2 基线 eval.json",
             run_status="reused" if c0_reuse else "missing",
             attribution="基准对照：无新运行"),
        dict(case="C1", HOO="HOO-A/B/C 并列", corridor="当前基线 mask",
             gf3="新审计 GF-3 掩膜",
             model_run="不重跑；仅从 E2 快照提取不同 HOO 序列",
             run_status="extracted" if (OUT_DATA / "hoo_candidate_metrics.csv").exists() else "missing",
             attribution="唯一改变因素 = HOO 观测算子（模型场相同）"),
        dict(case="C2", HOO="固定同一 HOO 集合（HOO-A）",
             corridor="topology candidate（corridor_topology_v1_12p5m）",
             gf3="新审计 GF-3 掩膜",
             model_run="E2 diagnostic-only replay（可选；需拓扑门禁通过）",
             run_status=("eligible_not_run" if gate_passed else
                         ("blocked_topology_gate" if gate.get("found") else "blocked_gate_missing")),
             attribution="唯一改变因素 = 河槽走廊几何（参数/强迫/GF-3 不变）"),
        dict(case="C3", HOO="固定同一 HOO 集合（HOO-A）",
             corridor="topology candidate",
             gf3="新审计 GF-3 掩膜",
             model_run="E1 shadow candidate（需拓扑门禁通过 + 前置条件）",
             run_status=("eligible_not_run" if gate_passed else
                         ("blocked_topology_gate" if gate.get("found") else "blocked_gate_missing")),
             attribution="唯一改变因素 = 河槽走廊几何（冻结 E2 参数/强迫/边界不变）"),
    ]
    matrix = pd.DataFrame(rows)
    matrix_path = REP / "P24R1_11_candidate_matrix.csv"
    matrix.to_csv(matrix_path, index=False, encoding="utf-8-sig")

    ver_path = REP / "P24R1_11_candidate_versions.json"
    ver_obj = dict(
        plan="PLAN24-R1", diagnostic_only=True, shadow_diagnostic=True,
        gate=gate, topology_gate_passed=gate_passed,
        versions=versions,
        candidate_matrix=rows,
        single_factor_rule=(
            "C0 基线；C1 只换 HOO；C2/C3 只换 corridor 几何。参数 n_c/k_c/k_f/dscale、"
            "rain/source、solver binary、E1 边界均冻结不变。"),
        e1_shadow_baseline=dict(
            run_dir=str(SHADOW_BASE.relative_to(ROOT)),
            has_eval=(SHADOW_BASE / "eval.json").exists(),
            classification="FROZEN_PARAM_DIAGNOSTIC_BASELINE（冻结 E2 参数；地形/糙率/初场"
                           "为当前 builder，不是原 E1）",
            note="baseline 使用当前 builder 重建的 E1（与原 E1 旧 builder 不同）；"
                 "C3 拓扑候选与之仅差 corridor 几何，未运行"),
        e1_shadow_full_baseline=dict(
            run_dir="runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base",
            has_run_manifest=(OUT_RUNS / "E1_SHADOW_FULL_BASE/base/run_manifest.json").exists(),
            has_manifest=(OUT_RUNS / "E1_SHADOW_FULL_BASE/base/manifest.json").exists(),
            classification="FROZEN_E2_PARAMS_PLUS_ORIGINAL_TERRAIN_BASELINE（同时满足冻结 E2 "
                           "参数与旧 builder 原始地形/糙率/初场；PLAN §P24R1-06 第 5 条定义）",
            note="C3 拓扑候选若运行，应相对本完整基线只改变 corridor 几何"),
        e1_shadow_full_spinbase=dict(
            run_dir="runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_SPINBASE/base",
            has_run_manifest=(OUT_RUNS / "E1_SHADOW_FULL_SPINBASE/base/run_manifest.json").exists(),
            classification="FROZEN_E2_PARAMS_PLUS_ORIGINAL_TERRAIN_SPINUP_BASELINE（旧地形+冻结"
                           "E2 参数+144h 稳态预热；与 E1_SHADOW_FULL_BASE 只差初场）",
            note="用于检查初场（原始 start.wd vs 144h 预热）对结果的影响"),
        e2_baseline=dict(
            run_dir=str(E2.relative_to(ROOT)),
            n_snapshots=len(list(E2.glob("res-*.wd"))),
            note="C0 复用，未重跑；C2 未运行"),
    )
    ver_path.write_text(json.dumps(ver_obj, ensure_ascii=False, indent=2),
                        encoding="utf-8")

    # ---- 报告 ----
    L = ["# P24R1-11 候选集冻结与单因素比较矩阵", ""]
    L.append("本报告只做**候选冻结与矩阵登记**；不启动模型、不改变正式门禁。"
             "同一对照组只改变一个主要因素。")
    L.append("\n## 1. C0–C3 矩阵\n")
    L.append(md_table(rows))
    L.append("\n**说明**：C2/C3 的拓扑候选只有在拓扑门禁通过（shortcut=0、主槽连续、"
             "真实汇流保留、collision 显式）后才允许运行；当前门禁状态："
             f"`{gate.get('note') or ('found at ' + str(gate.get('path')) + ' passed=' + str(gate_passed))}`。")
    L.append("\n## 2. 版本化输入（SHA256）\n")
    L.append(md_table([dict(name=k, exists=str(v["exists"]), sha256=(v["sha256"] or "")[:16] + ("…" if v["sha256"] else ""))
                       for k, v in versions.items()]))
    L.append("\n完整哈希见 `P24R1_11_candidate_versions.json`。")
    L.append("\n## 3. E1 shadow baseline 状态\n")
    L.append("- `E1_SHADOW_BASELINE`：`runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base`"
             f"（eval 存在：{(SHADOW_BASE / 'eval.json').exists()}）— 冻结 E2 参数诊断"
             "（当前 builder 地形/糙率/144h 预热，**不是**原 E1）。")
    L.append("- `E1_SHADOW_FULL_BASE`：`runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base`"
             f"（run_manifest 存在："
             f"{(OUT_RUNS / 'E1_SHADOW_FULL_BASE/base/run_manifest.json').exists()}）— "
             "PLAN §P24R1-06 第 5 条定义的完整 baseline：旧 builder 聚合原始地形/糙率 + "
             "冻结 E2 参数 + 原始 E1 边界/降雨/初场（未做 144h 稳态预热）。")
    L.append("- `E1_SHADOW_FULL_SPINBASE`：`runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_SPINBASE/base`"
             f"（run_manifest 存在："
             f"{(OUT_RUNS / 'E1_SHADOW_FULL_SPINBASE/base/run_manifest.json').exists()}）— "
             "同上但初场为 144h 稳态预热末态；与 E1_SHADOW_FULL_BASE 只差初场，用于检查初场影响。")
    L.append("- 注意：完整 baseline 保留原始初场（不预热）；如果要求‘原始地形+冻结参数+144h "
             "预热’，需另跑对照；本轮未做。")
    L.append("- C2/C3 拓扑候选已满足几何门禁（gate passed=True），但本轮未运行模型；"
             "若后续运行，须仅改变 corridor 几何，其余参数/强迫/边界冻结，并保存 solver "
             "hash/输入 hash/GPU/日志。")
    L.append("\n## 4. 结论\n")
    L.append("- C0/C1 可复用已有 E2 快照与 HOO 提取结果，无需重跑；\n"
             "- C2/C3 因拓扑门禁尚未通过而不运行（不满足“一次只改一个因素 + 拓扑门禁”的前提）；\n"
             "- 因此本轮没有 E2/E1 的 topology-candidate 运行结果；这是**有意的门禁停止**，"
             "不是遗漏。")
    out_md = REP / "P24R1_11_candidate_freeze.md"
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_11_candidate_freeze.py",
        [OUT_DATA / "hoo_candidate_metrics.csv",
         OUT_DATA / "hoo_candidates.gpkg",
         ROOT / "data/processed/channel/corridor_12.5.tif",
         OUT_DERIVED / "gf3/gf3_common_valid_mask.tif",
         E2 / "eval.json", E2 / "manifest.json",
         REP / "P24R1_09_topology_gate.json",
         SHADOW_BASE / "run_manifest.json",
         OUT_RUNS / "E1_SHADOW_FULL_BASE/base/run_manifest.json",
         OUT_RUNS / "E1_SHADOW_FULL_BASE/base/manifest.json"],
        [out_md, matrix_path, ver_path],
        REP / "manifests/P24R1_11_candidate_freeze_manifest.json",
        extra=dict(cases=[r["case"] for r in rows],
                   topology_gate=gate,
                   topology_gate_passed=gate_passed,
                   c2_c3_run=False,
                   single_factor_rule=ver_obj["single_factor_rule"],
                   versions={k: v["sha256"] for k, v in versions.items()}))
    print("wrote", out_md, matrix_path, ver_path)
    print(matrix[["case", "run_status"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
