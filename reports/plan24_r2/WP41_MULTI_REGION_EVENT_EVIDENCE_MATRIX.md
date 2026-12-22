# WP41：跨区域 / 跨事件证据矩阵

- 状态：`READONLY_SYNTHESIS__NO_NEW_MODEL_RUN__DIAGNOSTIC_ONLY`；时间 2026-12-22T11:22:10+00:00
- 输入：WP16 观测角色账本（35 条）、WP19 事件矩阵（24 行）、WP21 泄漏报告、
  WP27 B2 门、WP31 区域重点、WP33–WP40 的 manifest 与结论表。
- **关键计数：`independent_validation=true` = 0 条；E3 = NOT_OPEN。**

## 1. 事件—区域—角色

| 事件 | 区域 | 角色 | 强迫/边界 | 独立验证 | 当前状态 |
|---|---|---|---|---|---|
| E2_2026-07 | ningming | calibration | IMERG/ERA5 rain; 80703500/80702200 Q boundary | NO (calibration target) | executed |
| E1_2026-08 | ningming | shadow | rain (same IMERG error, shadow) | NO | shadow_only |
| GUIGANG_2024-09 | guigang | conditional_diagnostic | B0/B1 boundary triangle; ERA5 | NO | B2 blocked |
| JIULONG_2024-09 | jiulong | conditional_diagnostic | ERA5 rain, free boundaries | NO (no dynamic gauge) | weak recession diagnostic |
| E3_BLIND | — | independent_validation | NOT_OPEN | POTENTIAL_BUT_NOT_OPEN | NOT_OPEN |

## 2. 观测角色矩阵（WP19 原表，24 行）

| 事件 | 站点 | 类型 | 变量 | 角色 | 证据等级 | used_in |
|---|---|---|---|---|---|---|
| E2_2026-07 | ningming | gauge | discharge | BOUNDARY_CONSTRAINT | OBSERVED | E2 上游边界 QVAR |
| E2_2026-07 | ningming | gauge | discharge | BOUNDARY_CONSTRAINT | OBSERVED | E2 西边界 QVAR |
| E2_2026-07 | ningming | gauge | water_level | CALIBRATION_TARGET | OBSERVED | E2 过程验证（校准） |
| E2_2026-07 | ningming | gauge | water_level | CALIBRATION_TARGET | OBSERVED | E2 过程验证（校准） |
| E2_2026-07 | ningming | gauge | water_level | BACKGROUND | BACKGROUND | area_scaling 候选（未启用） |
| E2_2026-07 | ningming | rainfall | rainfall | FORCING | FORCING | E2 C0 net_rain.rain |
| E2_2026-07 | ningming | rainfall | rainfall | FORCING | FORCING | E2 对照 |
| E2_2026-07 | ningming | SAR | sar_water_mask | INVALID_OR_EXCLUDED | — | — |
| E1_2026-08 | ningming | gauge | discharge | BOUNDARY_CONSTRAINT | SHADOW_DIAGNOSTIC | E1 影子 |
| E1_2026-08 | ningming | gauge | water_level | CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC | SHADOW_DIAGNOSTIC | E1 影子 |
| E1_2026-08 | ningming | SAR | sar_water_mask | SPATIAL_DIAGNOSTIC | DIAGNOSTIC | E1 GF-3 时间窗诊断 |
| E1_2026-08 | ningming | SAR | sar_water_mask | SPATIAL_DIAGNOSTIC | DIAGNOSTIC | E1 GF-3 时间窗诊断 |
| GUIGANG_2024-09 | guigang | gauge | discharge | BOUNDARY_CONSTRAINT | HYDROLOGICAL_BULLETIN_REPORTED | Guigang B1 边界锚点 |
| GUIGANG_2024-09 | guigang | gauge | water_level | CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC | HYDROLOGICAL_BULLETIN_REPORTED | Guigang 条件性诊断 |
| GUIGANG_2024-09 | guigang | gauge | water_level | CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC | HYDROLOGICAL_BULLETIN_REPORTED | Guigang 条件性诊断 |
| GUIGANG_2024-09 | guigang | gauge | discharge | FORCING | HYDROLOGICAL_BULLETIN_REPORTED | 驱动锚定 |
| GUIGANG_2024-09 | guigang | SAR | sar_water_mask | SPATIAL_DIAGNOSTIC | DIAGNOSTIC | Guigang S1 诊断 |
| GUIGANG_2024-09 | guigang | SAR | sar_water_mask | BACKGROUND | BACKGROUND | 事件前常水参照 |
| GUIGANG_2024-09 | guigang | rainfall | rainfall | FORCING | FORCING | Guigang 毛雨 |
| JIULONG_2024-09 | jiulong | gauge | water_level | INVALID_OR_EXCLUDED | — | — |
| JIULONG_2024-09 | jiulong | SAR | sar_water_mask | SPATIAL_DIAGNOSTIC | DIAGNOSTIC | 退水方向/结构诊断 |
| JIULONG_2024-09 | jiulong | SAR | sar_water_mask | BACKGROUND | BACKGROUND | 事件前常水参照 |
| JIULONG_2024-09 | jiulong | rainfall | rainfall | FORCING | FORCING | 久隆雨 |
| E3_BLIND | — | none | — | INDEPENDENT_VALIDATION | NOT_OPEN | — |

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
| `WP41_OBSERVATION_DEPENDENCY_GRAPH.json` | 观测/强迫 → 边界/参数/情景 → 诊断的有向图（37 条边） |
| `WP41_EVENT_ROLE_SUMMARY.csv` | 5 个事件的角色汇总 |
| `WP41_PARAMETER_IDENTIFIABILITY_GAPS.csv` | 逐区域/子模型可辨识性缺口（18 行） |
| `WP41_FINAL_ADJUDICATION.md` | 最终裁定 |
| `wp41_manifest.json` | manifest |
