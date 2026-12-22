# WP31 / P7：区域参数化与独立验证体系（设计复核，DESIGN_ONLY）

- 状态：`DESIGN_ONLY__NO_CALIBRATION__DIAGNOSTIC_ONLY`；时间 2026-12-21T14:48:04+00:00
- 依据：WP20 `regional_parameter_ontology.yaml` + WP21 `calibration_validation_split.yaml`；
  本轮只复核层级结构与硬规则，**不率定、不跑模型、不改任何参数**。

## 1. 层级结构（不得三个案例各自自由调一套）

`theta(region, reach, event) = f(global_coefficients, hydrogeomorphic_features) + regional_effect + event_forcing`

| layer | 跨区汇聚 | 状态 |
|---|---|---|
| solver_global | global_fixed_no_calibration | FROZEN_BY_SOLVER_DESIGN |
| channel_class | partial_pooling_by_channel_class | PRIOR_ONLY |
| floodplain_landcover | partial_pooling_by_landcover_class | PRIOR_ONLY |
| soil_geology_runoff | regional_type_prior | PRIOR_ONLY |
| urban_drainage | regional_type_prior | DATA_MISSING_NO_CALIBRATION |
| event_forcing | not_a_static_parameter__never_compensated_by_n | FORCING |
| observation_operator | not_a_parameter | FREEZE_REQUIRED |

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
