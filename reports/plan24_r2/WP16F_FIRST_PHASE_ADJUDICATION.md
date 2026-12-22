# WP16-F：WP16 第一阶段只读审计裁定与人工门禁

- 阶段：**Phase 1 只读审计**（WP16-A、WP16-B、WP16-C，附 WP16-E 初步元数据核对）
- 状态：**READONLY_AUDIT_COMPLETE__WAITING_HUMAN_REVIEW**
- **本轮不运行水动力模型 / 不跑 GPU / 不改配置 / 不改 C0/R0 / 不改 CUDA / 不改 E2 历史结果 / 不改输入哈希和正式门禁 / 不提交、不推送**

## 1. 逐项状态

| 子项 | 结果 | 证据 |
|---|---|---|
| WP16-A 仓库、工作区与历史资产只读审计 | PASS | `WP16A_REPO_WORKSPACE_ASSET_AUDIT.md`、`WP16_GIT_STATE.json`、`WP16_ASSET_INVENTORY.csv` |
| WP16-B 全项目观测角色台账 | PASS | `config/experiments/plan24_r2/observation_role_ledger.yaml`、`WP16_OBSERVATION_ROLE_LEDGER.csv`、`WP16B_OBSERVATION_ROLE_LEDGER.md`、`WP16_QZ_DEPENDENCY.csv` |
| WP16-C 贵港 80701600 位置、边界关系、Q-Z 依赖 | PASS | `WP16C_GUIGANG_STATION_BOUNDARY_QZ_AUDIT.md`、`WP16_SITE_BOUNDARY_RELATION.csv` |
| WP16-E 贵港 SAR 时间与 footprint 初步元数据 | PASS | `WP16E_GUIGANG_SAR_METADATA_AUDIT.md`、`WP16_SAR_METADATA.csv`、`WP16_SAR_TIME_EVIDENCE.csv` |
| WP16-D B0/B1/B2 实验契约 | **CONTRACT_ONLY，未执行** | `config/experiments/plan24_r2/wp16_guigang_boundary_experiment_contract.yaml` |
| B0/B1/B2 执行 | **未授权，未执行** | 需人工授权；B2 需单独授权 |

## 2. 裁定（WP16-F 允许的裁定项）

- **主裁定：`DUAL_ROLE_ACCEPTED_WITH_DEPENDENT_QZ`**
- **限定：`Q_PROVENANCE_INSUFFICIENT`**（贵港 80701600 的 10500 m³/s 为广西水文中心公开报道转引——`HYDROLOGICAL_BULLETIN_REPORTED`；无直接测验记录、无评级曲线记录、`measurement_method=UNKNOWN_PENDING_AUDIT`、`uncertainty=null` → 作为情景锚点接受但降低证据等级、扩大不确定性）
- 未触发 `BOUNDARY_OBSERVATION_COLLISION_UNRESOLVED`：站点距最近边界 11.10 km、距注入口 33.58 km；边界是 `QVAR` 流量边界，不是直接水位边界（`is_direct_water_level_boundary=false`）
- 未触发 `SAR_TIME_OR_FOOTPRINT_UNRESOLVED`：SAFE manifest `startTime=2024-09-12T10:42:22.387643 UTC` → 北京时间 18:42:22；与官方洪峰 09-14 05:00 差 **34 h 17 min 38 s**；「峰值前3小时」是时区混读（14:00 钟面当 UTC 得 3 h 17 min 38 s），已更正
- 未到 `CONDITIONAL_DIAGNOSTIC_COMPLETE`（只读审计阶段，B1/B2 未执行）

**正式用语（照 §14）**：在贵港站观测资料有限的条件下，本研究使用 80701600 站可追溯的流量信息约束模型边界，并使用同站水位观测对边界约束后的水动力响应开展条件性诊断。由于流量可能由水位—流量关系推算，且站点测验断面与模型边界的空间关系需单独核实，该结果不作为独立站点验证。

## 3. WP16 冻结的 6 条裁定要素

1. 80701600 Q = `BOUNDARY_CONSTRAINT`（used_to_construct_boundary=true）；同站 Z = `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`；**independent_validation=false**（全员 0 条）。
2. 80700200 南宁（三）站 = `upstream_reference`/FORCING，`in_model_domain=false`、`exclude_from_validation=true` → 仅驱动锚定，验证结果中排除。
3. 贵港站坐标冲突 3411.282 m（config 109.6/23.11 vs 官方快照 109.61667/23.08333）→ 以官方快照为准并登记冲突；`cross_section_status=not_measured`；`datum_status=g7_unclosed`（绝对 WSE 不得报，RMSE/MAE=null）。
4. Q 来源 `HYDROLOGICAL_BULLETIN_REPORTED`（公开报道转引）→ `Q_PROVENANCE_INSUFFICIENT`，扩大不确定性、降低证据等级。
5. 无评级曲线记录（`rating_curve_id/version=null`）→ 依赖图把“Q 由 Z 评级曲线推算”标为 `HYPOTHESIS_NOT_ESTABLISHED`；若确认，必须登记 Q-Z 统计依赖。
6. SAR：valid footprint ∩ model AOI ∩ valid terrain mask；-17 dB 主口径；09-12 10:42:22 UTC ≠ 峰前 3 h，是峰前 34 h 17 min 38 s。

## 4. 人工门禁（必须等人工审阅）

- WP16-A/B/C 第一阶段只读审计通过后，**仍需人工授权才能运行 B0/B1/B2**。本文件/契约不构成授权。
- WP16-D 已按 `DRAFT_CONTRACT_ONLY__NOT_EXECUTED__HUMAN_AUTHORIZATION_REQUIRED` 建立；任何 B1 需人工审阅；B2 需单独授权。
- 下一步（人工审阅后）：Phase 2 WP17（IMERG 单位/时间积分错误传播审计，只读/离线）→ Phase 3 WP18-A + WP19 → Phase 4 WP16-D 实验契约 → Phase 5 WP18-B/WP20/WP21 → Phase 6 WP22/WP23 → Phase 7 WP24 E3。
- 门禁与哈希不变证明：见 `manifests/plan24_r2/wp16_manifest.json` 的 `formal_guard`（S11 FAIL / S12 LOCKED / allow_e1_execution=false / E1 shadow / WP06 GATE_NOT_PASSED；C0 8 输入哈希逐位一致）。
