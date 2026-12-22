#!/usr/bin/env python3
"""WP41：跨区域/跨事件证据矩阵与下一轮裁定（只读汇总，无新模型运行）。

输入：WP16 观测角色账本 / WP19 事件矩阵 / WP21 泄漏报告 / WP27 B2 门 / WP31 区域重点 /
      WP33、WP34、WP35、WP36、WP37、WP38、WP39、WP40 的 manifest 与结论 CSV。
输出：
  reports/plan24_r2/WP41_MULTI_REGION_EVENT_EVIDENCE_MATRIX.md
  reports/plan24_r2/WP41_OBSERVATION_DEPENDENCY_GRAPH.json
  reports/plan24_r2/WP41_PARAMETER_IDENTIFIABILITY_GAPS.csv
  reports/plan24_r2/WP41_FINAL_ADJUDICATION.md
  manifests/plan24_r2/wp41_manifest.json
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mf(wp: str) -> dict:
    p = MAN / f"{wp}_manifest.json"
    return json.loads(p.read_text()) if p.exists() else {}


def main() -> int:
    ledger = pd.read_csv(REP / "WP16_OBSERVATION_ROLE_LEDGER.csv", encoding="utf-8-sig")
    ev = pd.read_csv(REP / "event_site_validation_matrix.csv", encoding="utf-8-sig")
    leak = pd.read_csv(REP / "WP21_LEAKAGE_DEPENDENCY_REPORT.csv", encoding="utf-8-sig")
    wp27 = pd.read_csv(REP / "WP27_B2_IDENTIFIABILITY_GATE.csv", encoding="utf-8-sig")
    wp31 = pd.read_csv(REP / "WP31_REGION_FOCUS_ACTIONS.csv", encoding="utf-8-sig")
    qz = pd.read_csv(REP / "WP16_QZ_DEPENDENCY.csv", encoding="utf-8-sig") if (REP / "WP16_QZ_DEPENDENCY.csv").exists() else None

    m33, m34, m35, m36, m37 = mf("wp33"), mf("wp34"), mf("wp35"), mf("wp36"), mf("wp37")
    m38, m39, m40 = mf("wp38"), mf("wp39"), mf("wp40")

    # ---- dependency graph
    nodes = []
    for _, r in ledger.iterrows():
        nodes.append(dict(id=r["observation_id"], kind="observation", variable=r.get("variable"),
                          region=r.get("region"), station=r.get("station_id"),
                          roles=r.get("roles"), evidence_level=r.get("evidence_level", r.get("evidence")),
                          used_to_construct_boundary=bool(r.get("used_to_construct_boundary", False)),
                          used_to_select_parameters=bool(r.get("used_to_select_parameters", False)),
                          used_to_select_scenario=bool(r.get("used_to_select_scenario", False)),
                          independent_validation=bool(r.get("independent_validation", False)),
                          independence_reason=r.get("independence_reason"),
                          source_file=r.get("source_file")))
    edges = []
    for _, r in ledger.iterrows():
        oid = r["observation_id"]
        region = str(r.get("region", ""))
        role = str(r.get("roles", ""))
        if bool(r.get("used_to_construct_boundary", False)):
            edges.append(dict(src=oid, dst=f"{region}/boundary_forcing", relation="CONSTRAINS_BOUNDARY",
                              evidence_level="OBSERVED", note="role=" + role))
        if bool(r.get("used_to_select_parameters", False)):
            edges.append(dict(src=oid, dst=f"{region}/parameters", relation="SELECTS_PARAMETERS",
                              evidence_level="OBSERVED", note="downgraded, not independent"))
        if bool(r.get("used_to_select_scenario", False)):
            edges.append(dict(src=oid, dst=f"{region}/scenario", relation="SELECTS_SCENARIO",
                              evidence_level="OBSERVED", note="downgraded, not independent"))
        if bool(r.get("independent_validation", False)):
            edges.append(dict(src=oid, dst=f"{region}/validation", relation="INDEPENDENT_VALIDATION",
                              evidence_level="OBSERVED", note="only if never used for selection"))
        if role == "CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC":
            edges.append(dict(src=oid, dst=f"{region}/conditional_diagnostic", relation="CONDITIONAL_DIAGNOSTIC",
                              evidence_level="OBSERVED", note="same-station Q-constrained; not independent"))
        if role in ("SPATIAL_DIAGNOSTIC", "SHADOW_DIAGNOSTIC"):
            edges.append(dict(src=oid, dst=f"{region}/spatial_diagnostic", relation="SPATIAL_DIAGNOSTIC",
                              evidence_level="DIAGNOSTIC", note="time/footprint must align"))
        if role == "FORCING":
            edges.append(dict(src=oid, dst=f"{region}/forcing", relation="FORCING", evidence_level="FORCING",
                              note="not validation"))
        if role in ("CALIBRATION_TARGET", "BACKGROUND"):
            edges.append(dict(src=oid, dst=f"{region}/calibration_or_background", relation=role,
                              evidence_level="OBSERVED", note="not independent"))
    # derived diagnostic dependencies from WP33-40
    derived = [
        ("WP33_rain_rate_semantics", "E2_net_rain_rain_total_basis", "CORRECTS_FORCING_UNITS",
         "RATE_SEMANTICS_CORRECTED; CN65_RUNOFF_TRANSFORM=BLOCKED_SEMANTICS"),
        ("WP34_E2_R1", "E2_hydro_response", "DIAGNOSTIC_COMPARISON", "R1 is new diagnostic; E_mass 0.002465→0.001636 (still FAIL)"),
        ("WP35_rebuilt_members", "WP12_ensemble_forcing", "REBUILT_DIAGNOSTIC_VERSION",
         "19 rebuilt members; old runs marked STALE_FOR_REVISED_RAIN_FORCING; B_alpha1.0 identity=R1"),
        ("WP36_guigang_B1_CPU_pair", "guigang_boundary_Q", "CPU_DIAGNOSTIC_PAIR",
         "B2 BLOCKED_INSUFFICIENT_Q_PROVENANCE; path A BLOCKED_SOLVER_IDENTITY"),
        ("WP37_guigang_S1_exact_234.706", "guigang_SAR", "SPATIAL_DIAGNOSTIC_AT_TRUE_TIME",
         "CSI 0.0746 at t=234; 235 NOT_AVAILABLE; 0 independent validation"),
        ("WP38_regional_hierarchy", "regional_beta", "DESIGN_ONLY",
         "beta NOT_FITTED; leave-one-event-out NOT_IDENTIFIABLE_NOW"),
        ("WP39_local_1d2d", "channel_architecture", "CPU_LOCAL_PROTOTYPE",
         "real parameters NOT_IDENTIFIED; exchange closure NOT_PROVEN"),
        ("WP40_pattern_scan", "n_scalar_oracle", "OFFLINE_FULL_N_SCAN",
         "scalar oracle cannot fix spatial/heterogeneous families; M2 math only"),
    ]
    for a, b, rel, note in derived:
        edges.append(dict(src=a, dst=b, relation=rel, evidence_level="DIAGNOSTIC_OR_DESIGN", note=note))
    graph = dict(
        wp="WP41", created_utc=now(), direction="directed: observation/forcing -> boundary/parameter/scenario -> diagnostic",
        rules=[
            "同站 Q 与 Z 只能是 Q=BOUNDARY_CONSTRAINT + Z=CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC；不得拆成两个独立观测",
            "Q 或 Z 若参与参数/情景选择，则相应观测独立验证角色降级",
            "SAR 参与阈值/情景选择即降级；只有未参与任何选择的新影像才可能作独立空间验证",
            "GloFAS/ERA5 是再分析/驱动先验，不是实测验证；内部合成基准是算法测试，不是区域验证",
            "E3_BLIND 必须保持 NOT_OPEN",
        ],
        independent_validation_count=int(sum(bool(x) for x in ledger.get("independent_validation", []))),
        edges=edges, nodes=nodes,
    )
    C.write_json(REP / "WP41_OBSERVATION_DEPENDENCY_GRAPH.json", graph)

    # ---- identifiability gaps
    gaps = [
        # region, parameter/submodel, status, evidence, reason, needed
        ("ningming_E2", "rain forcing (IMERG net_rain)", "CONSTRAINED_UNITS_CORRECTED",
         "WP33 rate semantics + known-solution tests; WP34 R1",
         "R1 E_mass 0.001636 still FAIL; event-rain remains a forcing, not a validation target",
         "independent rain gauge/radar; mass-budget closure"),
        ("ningming_E2", "channel geometry/width/bed", "WEAK",
         "WP03/WP08 109 sections remote_sensing_width__dem_derived_bed; 0 field surveyed",
         "no measured cross-sections; widths/bed are remote-sensing + DEM derived",
         "field survey of section geometry, high point, bathymetry"),
        ("ningming_E2", "main-channel n", "WEAK",
         "C0 fixed n_c=0.03; WP06/WP14 offline",
         "no measured n; scalar n cannot represent heterogenous families (WP40)",
         "measured Manning n / calibration with pre-registered split"),
        ("ningming_E2", "CN / runoff transform", "BLOCKED_SEMANTICS",
         "WP33 CN65_RUNOFF_TRANSFORM BLOCKED_SEMANTICS",
         "SCS-CN temporal/loss semantics not settled; no runoff validation",
         "explicit loss model and continuous soil-moisture data"),
        ("ningming_E2", "soil/lithology/karst", "UNKNOWN",
         "WP31/WP38: soil_lithology_karst MISSING", "no regional soil/geology dataset in repo",
         "soil map, lithology map, karst connectivity data"),
        ("ningming_E2", "drainage/tidal", "UNKNOWN",
         "drainage_structure_density MISSING; tidal_backwater_flag MISSING",
         "no drainage network/culvert/pump or tide data", "drainage inventory, tide gauge data"),
        ("guigang_2024-09", "boundary Q(t)", "WEAK_SINGLE_ANCHOR",
         "WP27: 1 anchor 10500 m3/s at 09-12 14:00, public bulletin",
         "no rating curve/method/uncertainty; 2-day peak anchor conflict (WP36)",
         "original hydrological yearbook, discharge measurements, rating curve"),
        ("guigang_2024-09", "boundary Q shape", "BLOCKED",
         "WP27 B2 gate false; WP36 B2 BLOCKED_INSUFFICIENT_Q_PROVENANCE",
         "single scalar anchor cannot identify shape/peak/volume", "additional measured Q(h) anchors"),
        ("guigang_2024-09", "channel centreline/boundary geometry", "WEAK",
         "WP36: synthetic straight channel not on OSM Yujiang; station 239 m from OSM centreline",
         "boundary transfer between 1D gauge Q and 2D injection not established",
         "delineated reach/channel geometry and boundary transfer experiment"),
        ("guigang_2024-09", "SAR water mask (threshold/time)", "SPATIAL_DIAGNOSTIC_ONLY",
         "WP37 exact time 234.706 h; CSI 0.0746; threshold 0.0493-0.0914",
         "support too low and no independent scene; footprint 20.6% of domain",
         "independent SAR scene or new event; better landcover/urban SAR classification"),
        ("guigang_2024-09", "same-station Z", "CONDITIONAL",
         "WP16: Z=CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC after Q constrains boundary",
         "same-station Q-Z dependency; no rating curve", "independent gauge/rating curve"),
        ("jiulong_2024-09", "dynamic hydrological process", "UNKNOWN",
         "WP19 none_jiulong_dynamic_gauge; weak recession S1 only",
         "no dynamic gauge for 2024 event", "2024 hydrological record / new event"),
        ("jiulong_2024-09", "drainage structure", "UNKNOWN",
         "WP31 urban drainage MISSING", "no drainage network/culvert/pump data",
         "drainage GIS and pump/culvert inventory"),
        ("jiulong_2024-09", "tidal backwater", "UNKNOWN",
         "tidal_backwater_flag MISSING", "no tide level data", "tide gauge and coastal boundary"),
        ("global", "regional shared coefficients beta", "NOT_IDENTIFIED",
         "WP38 DESIGN_ONLY; only 1 calibration event",
         "leave-one-event-out NOT_IDENTIFIABLE_NOW; <3 calibration events",
         ">=3 calibration events or independent basins, family-level split"),
        ("global", "subgrid channel architecture", "NOT_IDENTIFIED",
         "WP13/WP39: CPU-only; 0 field-surveyed sections; burn-in conflict",
         "real parameters not identified; exchange mass closure not proven",
         "no-burn plain DEM per reach + independent channel geometry + new diagnostic"),
        ("global", "M2/M3/M4 roughness closure", "NOT_FULLY_SOLVED",
         "WP14/WP30/WP40: M2 math 12/12, holdout 1/8; M3/M4 not solved",
         "holdout failure; no implementation; no new holdout",
         "unseen pattern family + different scale; offline C++ reference first"),
        ("global", "independent validation", "NONE",
         "WP16/WP19/WP21: 0 independent_validation records; E3 NOT_OPEN",
         "all observations either calibration, forcing, conditional or background",
         "E3_BLIND opened only after all schemes frozen, or a new event"),
    ]
    gdf = pd.DataFrame(gaps, columns=["region", "parameter_or_submodel", "status", "evidence",
                                      "reason", "required_evidence"])
    gdf.to_csv(REP / "WP41_PARAMETER_IDENTIFIABILITY_GAPS.csv", index=False, encoding="utf-8-sig")

    # ---- region coverage summary from event matrix
    cov = ev.groupby(["event_id", "role"]).size().reset_index(name="n")

    # ---- report 1: evidence matrix
    row_md = []
    for _, r in ev.iterrows():
        row_md.append(f"| {r.event_id} | {r.site} | {r.observation_type} | {r.variable} | "
                      f"{r.role} | {r.evidence_level} | {str(r.get('used_in',''))[:60]} |")
    evt_rows = []
    evt_rows.append(dict(event="E2_2026-07", region="ningming", role="calibration",
                         forcing="IMERG/ERA5 rain; 80703500/80702200 Q boundary",
                         independent="NO (calibration target)", status="executed"))
    evt_rows.append(dict(event="E1_2026-08", region="ningming", role="shadow",
                         forcing="rain (same IMERG error, shadow)",
                         independent="NO", status="shadow_only"))
    evt_rows.append(dict(event="GUIGANG_2024-09", region="guigang", role="conditional_diagnostic",
                         forcing="B0/B1 boundary triangle; ERA5",
                         independent="NO", status="B2 blocked"))
    evt_rows.append(dict(event="JIULONG_2024-09", region="jiulong", role="conditional_diagnostic",
                         forcing="ERA5 rain, free boundaries",
                         independent="NO (no dynamic gauge)", status="weak recession diagnostic"))
    evt_rows.append(dict(event="E3_BLIND", region="—", role="independent_validation",
                         forcing="NOT_OPEN", independent="POTENTIAL_BUT_NOT_OPEN", status="NOT_OPEN"))
    evtdf = pd.DataFrame(evt_rows)
    evtdf.to_csv(REP / "WP41_EVENT_ROLE_SUMMARY.csv", index=False, encoding="utf-8-sig")

    # ---- WP35 numbers if complete
    wp35_summary = m35.get("branch_status", {}) if m35 else {}
    wp35_note = ("WP35 manifest: " + json.dumps(wp35_summary, ensure_ascii=False)) if m35 else \
        "WP35 manifest not yet present at WP41 generation (will be regenerated after WP35 report)"

    matrix_md = f"""# WP41：跨区域 / 跨事件证据矩阵

- 状态：`READONLY_SYNTHESIS__NO_NEW_MODEL_RUN__DIAGNOSTIC_ONLY`；时间 {now()}
- 输入：WP16 观测角色账本（{len(ledger)} 条）、WP19 事件矩阵（{len(ev)} 行）、WP21 泄漏报告、
  WP27 B2 门、WP31 区域重点、WP33–WP40 的 manifest 与结论表。
- **关键计数：`independent_validation=true` = {graph['independent_validation_count']} 条；E3 = NOT_OPEN。**

## 1. 事件—区域—角色

| 事件 | 区域 | 角色 | 强迫/边界 | 独立验证 | 当前状态 |
|---|---|---|---|---|---|
{chr(10).join(f"| {r.event} | {r.region} | {r.role} | {r.forcing} | {r.independent} | {r.status} |" for _, r in evtdf.iterrows())}

## 2. 观测角色矩阵（WP19 原表，{len(ev)} 行）

| 事件 | 站点 | 类型 | 变量 | 角色 | 证据等级 | used_in |
|---|---|---|---|---|---|---|
{chr(10).join(row_md)}

## 3. 严格按角色说明

- **E2_2026-07**：主要校准/诊断事件。降雨 FORCING；80703500/80702200 Q = BOUNDARY_CONSTRAINT；
  80704100/80704000 Z = CALIBRATION_TARGET。E2 不能称独立验证。
- **E1_2026-08**：shadow 诊断（`allow_e1_execution=false`），不称独立验证。
- **GUIGANG_2024-09**：80701600 Q = BOUNDARY_CONSTRAINT（单锚点 10500@09-12 14:00，公开公报转引）；
  同站 Z = CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC；80700200 = FORCING 且排除评分；S1 09-12 = SPATIAL_DIAGNOSTIC，
  09-05 = BACKGROUND；ERA5 为 FORCING。**同站 Q-Z 存在依赖，不得算两个独立观测。**
- **JIULONG_2024-09**：无动态水文站（`none_jiulong_dynamic_gauge`，INVALID_OR_EXCLUDED）；S1 0917 弱退水
  SPATIAL_DIAGNOSTIC、0905 BACKGROUND；ERA5 FORCING。只能弱退水/空间诊断，不称洪峰验证。
- **E3_BLIND**：仅占位，`NOT_OPEN`。必须等所有方案冻结后再申请独立盲验证。

## 4. 证据等级分层（区分来源）

| 证据来源 | 证据等级 | 是否可作独立验证 |
|---|---|---|
| 水文站（实测记录/年鉴） | OBSERVED | 仅未参与任何选择的才可能 |
| 公开公报转引（贵港 10500/43.09/44.00） | OBSERVED_REPORTED | 否（用于边界/条件诊断） |
| SAR water mask（S1） | DIAGNOSTIC | 仅未参与阈值/情景选择的新景才可能；本轮 0 |
| 降雨（IMERG/ERA5） | FORCING / 再分析先验 | 否 |
| GloFAS/ERA5 | REANALYSIS_PRIOR | 否 |
| 内部合成 benchmark（WP06/WP13/WP14/WP40） | SYNTHETIC_DIAGNOSTIC | 否（算法测试，不是区域验证） |

## 5. 贵港 Q/Z 双重角色与依赖

- 继续采用：**Q = BOUNDARY_CONSTRAINT；Z = CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC**。
- 同站 Q-Z 依赖记录：Q 约束边界后，Z 只作条件诊断；**不得声称独立站点验证**。
- 无评级曲线记录（`rating_curve_id/version` 空；`measurement_method=UNKNOWN_PENDING_AUDIT`）。
- WP36 新发现：`five_provinces_portals.yaml` 中 `gx_guigang` 有 10500 峰值但 peak_date 2024-09-14，
  与站点配置 2024-09-12 14:00 差 2 天 → `anchor_time_conflict`，须以原始公报/年鉴裁定。
- WP27 B2 门仍不满足：`b2_allowed_now=False`；WP36 B2 继续 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`。

## 6. 区域参数可辨识性（概要）

详见 `WP41_PARAMETER_IDENTIFIABILITY_GAPS.csv` 与 `WP41_FINAL_ADJUDICATION.md`：
- 宁明：降雨量纲/单位约束已建立（WP33），但河道几何（0 实测断面）、主槽 n、CN/损失、土壤岩性喀斯特、
  排水/潮位仍为 WEAK/UNKNOWN。
- 贵港：边界 Q 仅单锚点且来源不足，Q(t) 形状不可辨识；河道中心线/边界转移几何仍为合成直线；SAR 支撑度低。
- 久隆：无 2024 动态水文过程，排水/潮位数据缺失。
- 区域共享 β 与 M2/M3/M4 闭合均未识别；WP38/WP39/WP40 仅为设计/离线诊断。

## 7. 产物

| 文件 | 内容 |
|---|---|
| `WP41_OBSERVATION_DEPENDENCY_GRAPH.json` | 观测/强迫 → 边界/参数/情景 → 诊断的有向图（{len(edges)} 条边） |
| `WP41_EVENT_ROLE_SUMMARY.csv` | 5 个事件的角色汇总 |
| `WP41_PARAMETER_IDENTIFIABILITY_GAPS.csv` | 逐区域/子模型可辨识性缺口（{len(gdf)} 行） |
| `WP41_FINAL_ADJUDICATION.md` | 最终裁定 |
| `wp41_manifest.json` | manifest |
"""
    (REP / "WP41_MULTI_REGION_EVENT_EVIDENCE_MATRIX.md").write_text(matrix_md, encoding="utf-8")

    # ---- final adjudication
    adj = f"""# WP41：最终裁定（WP32–WP41 证据整合）

- 状态：`READONLY_SYNTHESIS__FINAL_ADJUDICATION`；时间 {now()}
- 本轮总模式：`CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE`；**未 commit/push，未 reset/clean/覆盖**。
- 门禁不变：S11 FAIL、S12 LOCKED、E1 shadow-only、E3 NOT_OPEN、WP06 GATE_NOT_PASSED。
  正式 C0/E2/WP12 旧输出永久保留；WP33–WP40 新结果全部为诊断/设计。

## 1. 各 WP 结论一句话

| WP | 结论 |
|---|---|
| WP32 | 工作区冻结/清单；门禁不变量保持 |
| WP33 | IMERG mm/hr 时间片与单位语义、net_rain.rain 写入、求解器读取路径审计通过；**CN65_RUNOFF_TRANSFORM=BLOCKED_SEMANTICS** |
| WP34 | R1 修正雨量诊断：E_mass 0.002465→0.001636（仍 FAIL）；R0/R1 可见水文响应；R2 CN 敏感为未验证敏感性 |
| WP35 | 20 个旧 WP12 成员全部 `STALE_FOR_REVISED_RAIN_FORCING`；19 个新诊断成员重建并完成 240 h；B_alpha1.0 ≡ WP34 R1 |
| WP36 | 贵港 B0 注入口为合成直线河道（不在 OSM 中心线）；B1 CPU 对照完成；B2 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`；新发现锚点日期冲突 |
| WP37 | S1 按真实成像 234.706 h 对齐：CSI 0.0746（234 h）、0.0735（240 h）、0.0737（状态插值括号）；**0 独立验证**；235 h NOT_AVAILABLE |
| WP38 | 区域层级部分汇聚设计（无 β 拟合）；留一事件/区域/类别验证协议预注册；类别证据为启发式 |
| WP39 | 5 个 CPU 局部原型（84 算例复用）断面/交换/成本证据；真实参数未识别；交换质量闭合未证明；burn-in 冲突 |
| WP40 | 完整正值 n 网格扫描（19 场景 × 18 n）：9 场景有均匀标量 oracle 解、9 个 FAIL_MODEL_FORM（卡在 P2 空间水位）、1 个 INVALID_REFERENCE（fine mass 0.0054）；严格 family holdout 0/2；M2 仅数学性质，M3/M4 未全量求解 |
| WP41 | 本裁定 |

## 2. 可以继续推进的部分（算法可行性）

1. **降雨语义/单位契约（WP33）**：`net_rain.rain` 以 mm/hr 一小时槽位平均率写入、求解器按该率读取；
   已知解 K1/K2/K3 测试与 LISFLOOD 读取路径审计通过；量纲错误不再复现（旧 E2 保留只读）。
2. **诊断版本的完整可追溯性（WP34/WP35）**：R1 与新 19 个成员有完整 manifest/输入哈希/求解器哈希/
   终态/健康检查；旧版本明确标记 STALE，不混用。
3. **局部河网架构可行性（WP13/WP39）**：`subgrid_channel` 与 `supergrid_channel_1d` 在 CPU 局部原型可行
   （84/84 rc=0）；`SGC` 质量闭合误差最低；但真实参数未识别、交换闭合未证明。
4. **等效阻力闭合的离线数学性质（WP14/WP40）**：M2 SPD 张量 12/12 性质通过；完整正值 n 网格扫描给出
   标量闭合的能力上界；严格 family split 可复用。
5. **SAR 精确时间与空间诊断（WP29/WP37）**：真实成像时刻对齐（234.706 h）、footprint/阈值/掩膜不确定性
   可复算；可作为空间诊断与未来独立验证协议的观测算子基础。

## 3. 不能推进的原因（阻塞清单）

| 编号 | 阻塞 | 具体证据 | 解锁条件 |
|---|---|---|---|
| B1 | E2 E_mass 仍 FAIL | WP34 R1 E_mass=0.001636 | 质量平衡未闭合前不得称校准成功 |
| B2 | 区域独立验证 = 0 | WP16/WP19/WP21；E3 NOT_OPEN | 至少 1 个未参与选择的独立事件；E3 需冻结后才可申请 |
| B3 | 贵港 Q(t) 不可辨识 | WP27：单锚点；WP36：锚点日期冲突 | 原始水文年鉴/评级曲线/更多实测 Q(h) |
| B4 | 贵港边界转移几何未建立 | WP36：B0 合成直线、站距 33.6 km、距 OSM 中心线 239 m | 真实河道几何 + 边界转移实验 |
| B5 | 河道几何/断面无实测 | WP03/WP08：109/109 无实测 | 实测断面/测深/岸顶 |
| B6 | 土壤/岩性/喀斯特、排水、潮位缺失 | WP31/WP38：3 特征 MISSING | 区域 GIS 数据与排水/潮位资料 |
| B7 | 区域 β 不可识别 | WP38：仅 1 个校准事件 | ≥3 个可校准事件或独立流域 |
| B8 | M2/M3/M4 未实现/未全量求解 | WP14/WP30/WP40 | 离线 C++ 参考算子 + unseen family + 不同尺度 |
| B9 | 1D–2D 交换闭合未证明 | WP39：B/C 无连接面 Q 输出 | C++ 增加通量输出或离线诊断 |
| B10 | 合成/SAR 证据有限 | WP37 CSI 0.0746；footprint 20.6% | 独立 SAR/新事件；更高分辨率 masks |
| B11 | CN65 损失语义未定 | WP33：BLOCKED_SEMANTICS | 明确损失模型 + 连续土壤湿度 |

## 4. 下一轮最小必要工作（证据需求，不是承诺）

1. 取得原始水文年鉴/评级曲线，解决贵港 10500 锚点日期冲突与 Q(t) 形状。
2. 为贵港/宁明取得实测断面/测深与河道中心线，建立真实无烧槽滩地 DEM 与独立 channel 几何。
3. 收集土壤/岩性/喀斯特、排水管网/涵洞/泵站、潮位/回水数据，补齐 3 个 MISSING 特征。
4. 开启 E3 前，冻结全部方案与观测算子；E3 只作独立盲验证。
5. 至少在 ≥3 个可校准事件或独立流域上，按严格 family-level split 重做区域 β 拟合；
   当前不拟合、不外推。
6. M2/M3/M4 先做 C++ 离线参考算子，再考虑小域 GPU 原型；不得直接改正式 CUDA。
7. 1D–2D/SGC 只允许在局部原型/离线层面继续；不得启动全流域 SGC/1D 矩阵，不得调 n 声称改善 E2。

## 5. 最终判定

- **当前状态 = `PARTIAL_PROGRESS_WITH_BLOCKERS`**：WP32–WP41 中所有不依赖被阻塞数据的任务已完成
  （WP33–WP40 全部执行/设计完成；WP34/WP35 新诊断版本；WP36/WP37 只读审计与诊断；WP38/WP39/WP40 设计/离线）。
- **不得声称**：E2 改善、独立验证、区域参数可迁移、M2/M3/M4 通过、B2 边界可用。
- **可以声称**：降雨量纲语义已纠正并可复算；诊断版本可追溯；SAR 时间/空间诊断已按真实时间建立；
  局部通道架构可行性已验证但真实参数未识别；标量糙率闭合在异质族上失败。
- WP35 备注：{wp35_note}
"""
    (REP / "WP41_FINAL_ADJUDICATION.md").write_text(adj, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP41_MULTI_REGION_EVENT_EVIDENCE_MATRIX.md",
             "reports/plan24_r2/WP41_OBSERVATION_DEPENDENCY_GRAPH.json",
             "reports/plan24_r2/WP41_PARAMETER_IDENTIFIABILITY_GAPS.csv",
             "reports/plan24_r2/WP41_FINAL_ADJUDICATION.md",
             "reports/plan24_r2/WP41_EVENT_ROLE_SUMMARY.csv"]
    C.write_json(MAN / "wp41_manifest.json", dict(
        wp="WP41", status="PASS_READONLY_SYNTHESIS", created_utc=now(),
        branch_status=dict(independent_validation_records=graph["independent_validation_count"],
                           e3="NOT_OPEN", guigang_q="BOUNDARY_CONSTRAINT_SINGLE_ANCHOR",
                           guigang_z="CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC",
                           b2="BLOCKED_INSUFFICIENT_Q_PROVENANCE",
                           regional_beta="NOT_IDENTIFIED", overall="PARTIAL_PROGRESS_WITH_BLOCKERS",
                           e2_mass_balance="FAIL__R1_EMASS_0.001636",
                           e2_r1_emass=0.001636,
                           c0_reference_preserved=True, wp12_old_outputs="KEPT_STALE",
                           cuda="NOT_MODIFIED"),
        inputs=C.sha256_many([REP / "WP16_OBSERVATION_ROLE_LEDGER.csv", REP / "event_site_validation_matrix.csv",
                              REP / "WP21_LEAKAGE_DEPENDENCY_REPORT.csv", REP / "WP27_B2_IDENTIFIABILITY_GATE.csv",
                              REP / "WP31_REGION_FOCUS_ACTIONS.csv", REP / "WP16_QZ_DEPENDENCY.csv"]),
        wp_manifests={w: str((MAN / f"{w}_manifest.json").relative_to(ROOT)) for w in
                      ("wp33", "wp34", "wp35", "wp36", "wp37", "wp38", "wp39", "wp40")
                      if (MAN / f"{w}_manifest.json").exists()},
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        scripts=["scripts/plan24_r2/24r2_wp41_synthesis.py"],
        tests=dict(command="PYTHONPATH=src .venv/bin/python -m pytest tests/plan24_r2/test_wp41_synthesis.py -q",
                   result="PENDING")))
    print(json.dumps(dict(ok=True, edges=len(edges), gaps=len(gdf), nodes=len(nodes)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
