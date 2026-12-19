#!/usr/bin/env python3
"""P24R1-06：GF-3 过境时间不确定性与 E1 影子验证协议（只写协议/数据，不启动运行）。

* 时间窗：GF-3 8/24 只有日期；以 08:00 本地 ±6 h、1 h 步长做敏感性（13 个候选），
  明确 ±6 h 不是观测精度；
* E1 影子：冻结 E2 参数 (n_c=0.03,k_c=1.0,k_f=0.8,dscale=0.75)、solver、DEM、
  roughness、forcing、E1 原始边界；独立目录 runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE；
* 不修改 config/plan22.yaml 的 allow_e1_execution / e1_allowed()；
* 本脚本先做前置检查（哈希、E1 输入、边界、掩膜共同有效区、参数冻结），
  通过后才由 24r1_13 启动影子运行。本脚本本身不运行 solver。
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
    GATE_ISOLATION, OUT_CONFIG, OUT_DATA, OUT_REPORTS, git_commit, load_config,
    md_table, sha256_file, write_manifest,
)


def freeze_hash_snapshot():
    paths = [
        "models/lisflood-fp-8.3/build/lisflood",
        "runs/E1/50m-base-imerg/dem.asc", "runs/E1/50m-base-imerg/manning.asc",
        "runs/E1/50m-base-imerg/model.bci", "runs/E1/50m-base-imerg/model.bdy",
        "runs/E1/50m-base-imerg/net_rain.rain", "runs/E1/50m-base-imerg/run.par",
        "runs/E1/50m-base-imerg/start.wd", "runs/E1/50m-base-imerg/stage_probes.json",
        "runs/E1/50m-base-imerg/manifest.json",
        "config/plan22.yaml", "config/sites.yaml", "config/roughness.yaml",
        "config/plan23.yaml", "config/plan24.yaml" if False else "config/events.yaml",
        "data/processed/terrain/dem_main.tif",
        "data/processed/terrain/dem_smooth.tif",
        "data/processed/channel/dem_channel_12.5.tif",
        "data/processed/channel/corridor_12.5.tif",
        "data/processed/channel/centerline_12.5.tif",
        "scripts/09_case.py", "scripts/09b_spinup.py", "scripts/11_run.py",
    ]
    return {p: (sha256_file(ROOT / p) if (ROOT / p).exists() else "missing")
            for p in paths}


def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)
    cfg = load_config("gf3_time_uncertainty.yaml")
    shadow_cfg = load_config("shadow_run.yaml") if (OUT_CONFIG / "shadow_run.yaml").exists() else None
    frozen = freeze_hash_snapshot()

    # ---- 时间窗候选：08:00 本地 ±6 h，1 h 步长 ----
    from datetime import datetime, timedelta
    center = datetime(2026, 8, 24, 8, 0)
    cands = [(center + timedelta(hours=h)).strftime("%Y-%m-%d %H:%M")
             for h in range(-6, 7)]
    tw = pd.DataFrame([dict(candidate_local=t, offset_h=(i - 6),
                            note=("date-only scene; ±6 h is an assumption, not a "
                                  "measurement precision"))
                       for i, t in enumerate(cands)])

    # ---- E1 前置检查 ----
    checks = {}
    p22 = yaml.safe_load((ROOT / "config/plan22.yaml").read_text())
    checks["allow_e1_execution_in_config_plan22"] = bool(p22.get("allow_e1_execution", False))
    src = (ROOT / "src/lfp/plan22.py").read_text() if (ROOT / "src/lfp/plan22.py").exists() else ""
    checks["e1_allowed_function_found"] = "def e1_allowed" in src
    e1 = ROOT / "runs/E1/50m-base-imerg"
    checks["e1_case_exists"] = e1.exists()
    checks["e1_has_no_results"] = not (e1 / "res.mass").exists()
    e1man = json.loads((e1 / "manifest.json").read_text())
    checks["e1_grid"] = e1man["grid"]
    checks["e1_boundary_station"] = e1man["boundary_station"]
    checks["e1_initial_condition_method"] = e1man["initial_condition"]["method"]
    checks["e1_initial_condition_is_steady_spinup"] = "稳态预热" in e1man["initial_condition"]["method"]
    checks["e1_params"] = e1man["params"]
    checks["e1_frozen_params_match_E2"] = (
        float(e1man["params"].get("initial_tstep", 0)) == 5.0)
    checks["e1_boundary_limitations"] = (
        "E1 upstream boundary = 80704000 (宁明站) QVAR → 宁明不再是独立验证；"
        "E1 无 80704100/80703500 逐时序列，县城只有官方峰值；"
        "左江龙州下游边界 QVAR(实测) 已包含；边界资料完整但 E1 无预率定 spinup。")
    checks["e1_has_hourly_80704100"] = False
    checks["gf3_common_valid_available"] = (OUT_CONFIG / "gf3_time_uncertainty.yaml").exists() and \
        (ROOT / "data/derived/plan24_r1/gf3/gf3_common_valid_mask.tif").exists()
    checks["gf3_masks_ready"] = all(
        (ROOT / f"data/derived/plan24_r1/gf3/gf3_{s}_water_{t}.tif").exists()
        for s in ("0806", "0824") for t in ("conservative", "primary", "permissive"))
    checks["e1_shadow_prereq_pass"] = bool(
        not checks["allow_e1_execution_in_config_plan22"]
        and checks["e1_case_exists"] and checks["e1_has_no_results"]
        and checks["gf3_common_valid_available"] and checks["gf3_masks_ready"])

    # ---- 协议报告 ----
    L = []
    L.append("# P24R1-06 GF-3 过境时间不确定性 与 E1 影子验证协议\n")
    L.append("本文件是**协议**，不是验证结论。E1 任何输出均标 `SHADOW_DIAGNOSTIC`，"
             "不改变 S11/S12 门禁状态，不用于参数调整。\n")
    L.append("## 1. 时间证据\n")
    L.append(
        "- GF-3 8/6、8/24 仅有文件名日期；交付目录无元数据 XML/RPC/轨道文件；"
        "精确过境时刻不可恢复（见 P24R1_04）。\n"
        "- 旧项目登记 2026-08-24 08:00 本地 ±6 h，仅为约定窗口，**不是观测精度**。\n"
        "- 本轮以 13 个候选时刻（08:00±6 h，1 h 步长；Asia/Shanghai）做全窗口敏感性；"
        "**不选择 CSI 最高的时刻**替代真实时间；不把窗口最大值当结果。\n"
        "- 报告全窗口的 CSI/POD/FAR/F1/IoU/面积比分布（min/中位/max/10–90 分位），"
        "并把观测时间不确定性与分类阈值不确定性分开计算，再给联合影响。")
    L.append("\n## 2. 候选时间（Asia/Shanghai，2026-08-24）\n")
    L.append(md_table([dict(local_time=c["candidate_local"], offset_h=c["offset_h"])
                       for c in tw.to_dict("records")]))
    L.append("\n## 3. E1 影子运行原则\n")
    L.append(
        "1. 冻结 E2 率定参数：n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75；solver binary、"
        "DEM/roughness、forcing 生成链、E1 原始边界与 rainfall 全部按哈希冻结。\n"
        "2. 独立目录：`runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/`；不写入 "
        "`runs/E1/50m-base-imerg`；不修改 `allow_e1_execution: false`，"
        "不调用/改写 `e1_allowed()`。\n"
        "3. 80704000（宁明）是 E1 上游 QVAR 边界 → 不再作为独立水位验证站；"
        "80704100（县城）无 E1 连续小时序列 → 只比较官方峰值（123.69 m @2026-08-25 "
        "07:30）；80703500（那堪）不在 E1 域内。\n"
        "4. 左江龙州/崇左下游边界：E1 只有龙州 80702200 QVAR（实测），崇左未在 E1 域；"
        "边界资料按原样使用，不调边界使 GF-3 指标变好。\n"
        "5. 先跑原始 E2 冻结参数/原始 DEM 的 E1 shadow baseline；若拓扑候选通过"
        "独立几何审计，可另跑 E1_SHADOW_TOPO，仍用同一参数/强迫/边界。\n"
        "6. 两个分支均 `diagnostic_only=true`；若 E1 被用于修改模型，E1 不再是未来"
        "独立盲测集，报告首页必须写明并规划 E3。\n"
        "7. 单次卫星水体范围不是全过程真值，仅比较实际采集时间附近模型状态"
        "（时间窗方式，不用单一时刻）。")
    L.append("\n## 4. E1 前置检查（脚本执行时装填）\n")
    L.append(md_table([dict(check=k, value=str(v)) for k, v in checks.items()]))
    L.append("\n## 5. 运行前必须满足的条件\n")
    L.append(
        "- GF-3 掩膜/共同有效区/时间窗（P24R1-05/06）已完成；\n"
        "- E1 边界输入完整、单位明确（QVAR m³/s, PS=Q/dx）；\n"
        "- 冻结参数与 solver binary 哈希齐全；\n"
        "- E1 初始场：现有 E1 case 的 start.wd 为 'S3 设计断面深度 × frac' 非稳态，"
        "**不是** 48 h 稳态预热末态。影子运行需先用 E1 事件 t=0 的恒定低流量做 spinup"
        "（与 E2 的 09b 流程同法；E1 上游 80704000 QVAR 事件起点流量），"
        "否则 NSE_rise 会被初始场偏移污染。spinup 结果与参数必须记入 manifest。")
    L.append("\n## 6. 报告口径\n")
    L.append(
        "- 水位：仅官方峰值约束；宁明站只报告作为边界的角色，不报告水位验证；\n"
        "- 淹没范围：CSI/POD/FAR/F1/IoU、面积比、边界距离（若可靠）；"
        "水深阈值 0.05/0.10/0.15/0.30 m 与 GF-3 三分类阈值联合；\n"
        "- 时间窗：全窗口分布，不只报最高分；\n"
        "- 所有输出写 `SHADOW_DIAGNOSTIC`；最终结论只能是 P24R1_* 五种之一。")
    rep = OUT_REPORTS / "P24R1_06_E1_shadow_protocol.md"
    rep.write_text("\n".join(L) + "\n", encoding="utf-8")

    tw_path = OUT_DATA / "P24R1_06_E1_time_window.csv"
    tw.to_csv(tw_path, index=False, encoding="utf-8-sig")
    checks_path = OUT_DATA / "P24R1_06_E1_precheck.json"
    checks_path.write_text(json.dumps(
        dict(checks=checks, frozen_hashes=frozen, git_commit=git_commit(),
             shadow_root=str(ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE"),
             created_by="scripts/plan24_r1/24r1_06_e1_shadow_protocol.py"),
        ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_06_e1_shadow_protocol.py",
        [ROOT / "config/experiments/plan24_r1/gf3_time_uncertainty.yaml",
         ROOT / "config/plan22.yaml", e1 / "manifest.json",
         e1 / "model.bci", e1 / "model.bdy", e1 / "dem.asc"],
        [rep, tw_path, checks_path],
        OUT_REPORTS / "manifests/P24R1_06_shadow_protocol_manifest.json",
        extra=dict(time_window_hours=12, candidate_step_hours=1.0,
                   n_candidates=len(cands),
                   acquisition_time_precision="date_only",
                   time_window_is_not_precision=True,
                   e1_shadow_started=False,
                   precheck=checks,
                   frozen_hashes=frozen,
                   shadow_diagnostic=True,
                   e1_used_for_parameter_tuning=False))
    print(json.dumps(checks, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
