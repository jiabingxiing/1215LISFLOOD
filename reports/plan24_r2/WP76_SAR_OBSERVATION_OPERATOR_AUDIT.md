# WP76：SAR / 水位观测算子的审计与独立数据保留

生成 UTC：2026-12-23T13:18:15+00:00；plan24-r2；HEAD 8ad5a66；全部数值来自本节所列既有派生表（只读），未改任何原始 SAR/评分/正式输入。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: **SUPPORTED_WITHIN_TESTED_DOMAIN**（“现有 8 景 SAR 已全部进入过诊断/选型，只能作为 CONDITIONAL_DIAGNOSTIC，不能宣称独立验证”成立）
- evidence_role: **CONDITIONAL_DIAGNOSTIC**；independent_validation = **0**
- **classification: CONDITIONAL_DIAGNOSTIC**；**E3: NOT_OPEN**（WP57 E3 承诺哈希校验仍 SEAL_VALID__E3_NOT_OPEN）

## 0. 一页结论

1. **8/8 景**都有机器可读的观测元数据 + 评分合同（`WP76_SAR_SCENE_CONTRACT.csv`），逐景固定 acquisition time / orbit / footprint / projection / resolution / processing version 与评分规则。
2. **掩膜记账**：`WP76_SAR_MASK_ACCOUNTING.csv` 把 永久水体 / 事件新增水 / 可能淹没 / 不可观测（NoData）分开；**NoData=unobservable，`counts_as_tn` 恒为 False，不计 TN**。主景（GG 0912）互斥分区：unobservable 196435、permanent_water 188、event_new_water 82、lost_water 60、true_dry 16270、change_compare_unavailable 33600、uncertain 895（其中 possibly_inundated 715）。
3. **定时刻取状态**：`WP76_SAR_TIMING_CONTRACT.csv` 用成像时刻→模型快照 index（如 GG 0912: t=234.7061 h → 1 h 快照 index 234 / 235，f=0.7061 水深线性插值），**`csi_max_frame_used` 全 False**，绝不按 CSI 最大时刻选帧。
4. **固定主阈值 + 敏感性区间**：S1 主阈值固定 **−17 dB**（敏感性 −19…−15 dB，全区间 CSI 0.0484–0.0914）；GF-3 主阈值 DN≤20（候选 10/20/40）。**不按事件选择最优阈值**（`per_event_optimal_selected` 全 False）。
5. **全指标**：`WP76_SAR_METRICS.csv` 输出 CSI、IoU、POD、FAR、Precision、F1、area_bias、边界距离、FSS 5 档与 1/2 km 空间块 bootstrap 区间（另见 `WP76_SAR_FSS_SCALE_CURVE.csv`、`WP76_SAR_BOOTSTRAP.csv`）。
6. **独立性**：8 景都已参加过前期的诊断/选型（WP16/18/37/48/62）→ `WP76_INDEPENDENCE_LEDGER.csv` 全标 **CONDITIONAL_DIAGNOSTIC**，reserved_for_independent_validation 全 False，**E3 NOT_OPEN**，不宣称 independent validation。

## 1. 逐景观测元数据与评分合同（WP76_SAR_SCENE_CONTRACT.csv）

8 景（6 景 S1 + 2 景 GF-3）：`sar_s1_guigang_20240905`, `sar_s1_guigang_20240912`, `sar_s1_jiulong_20240905`, `sar_s1_jiulong_20240917`, `sar_s1_ningming_20240910`, `sar_s1_ningming_20240912`, `gf3_ningming_20260806`, `gf3_ningming_20260824`。

- 每景固定：`acquisition_utc` / `acquisition_local` / `time_precision`、`orbit_direction` / `orbit_absolute` / `relative_orbit` / `polarisation` / `incidence_angle_mid_deg`、`projection` / `epsg` / `resolution_m`、`footprint_wkt` / `native_valid_area_km2`、`processing_level` / `processing_version` / `registration_error`、`water_semantics`。
- 每景评分合同字段：`main_threshold_*`, `threshold_sensitivity_*`, `mask_policy_primary` = EXCLUDE_M3_UNCERTAIN, `valid_domain_definition` = valid_observation_mask ∩ scene_footprint ∩ model_AOI ∩ valid_terrain_model_mask, `state_time_rule`, `scoring_contract_id`=WP76_SCORING_CONTRACT_V1, `scoring_status`, `independent_validation_eligible`=False, `evidence_class`=CONDITIONAL_DIAGNOSTIC。
- 数据缺口如实记录：`file_sha256` 全空（NOT_RECORDED）；`incidence_angle_mid_deg` 仅 GG 0912 有 39.17（其余 NOT_RECORDED）；GF-3 无 footprint_wkt（用 valid_common bbox 代替并标 basis）、无 acquisition time（date_only ±6h 假设）；`registration_error` 全 UNKNOWN；resolution/EPSG 从实际栅格读出（S1 20 m，GF-3 30 m）。
- **scoring_status 分布**：SCORED_* 3 景（GG 0912、GF3 0824、JL 0905基期参考）；其余 5 景：GG 0905 仅事件前参照、JL 0917 BLOCKED_BEYOND_SIM_TIME（4 行）、NM 0910/0912 EXCLUDED_OBSERVATION_ONLY、GF3 0806 BLOCKED_OUTSIDE_MODEL_TIME_WINDOW。

## 2. 掩膜记账与有效域覆盖（WP76_SAR_MASK_ACCOUNTING.csv / WP76_SAR_REGION_COVERAGE.csv）

- **NoData=UNOBSERVABLE，绝不是 TN**：`counts_as_tn=False`，也不进入 TP/FP/FN 的分母；`m4_true_dry` 才是 TN（仅 valid_used 内）。
- 观测原生（20 m / 30 m）类：`unobservable_nodata`、`observed_water_total`、`observed_dry`、`possibly_inundated`（−17<σ≤−14 不确定性带，不入主分母）、GF-3 的 `permanent_water` / `event_new_water` / `uncertain_terrain` 等。原生类表中`possibly_inundated` 等非互斥类带 `partition_exclusive=False`；只有 `partition_exclusive=True` 的行才可相加（GG 0912 互斥重算之和 = 247530 域）。
- 计分网格（100 m/50 m，来自 WP48 M1–M4）：`m1_effective_footprint`、`m2_unobservable_nodata`、`m3_uncertain`、`m4_true_dry`、`observed_water_in_valid_used`、`n_cells_unobserved_sim_wet`。
- **主景 GG 0912 互斥分区（重算）**：unobservable 196435 (79.36% 域) / permanent_water 188 / event_new_water 82 / lost_water 60 / true_dry 16270 / change_compare_unavailable 33600 / uncertain 895（possibly_inundated 715、layover-only 180）。注意原 WP37 分层有重叠（和 248427≠247530，+897），WP76 另给互斥重算并保留原层 `partition_exclusive=False`。
- **每区域 valid-domain coverage（`WP76_SAR_REGION_COVERAGE.csv`）**：
  - guigang: S1_GG_0912，domain 247530，valid 51082，**coverage 0.20637**，unobs 196448 (0.7936)，M3 836 (1.64% valid)，valid_used 50246，obs 7.8 km²；阈值敏感性 CSI 0.0493–0.0914；时间窗 0.0735–0.0746；bootstrap 1 km 0.0–0.4667。
  - jiulong: S1_JL_0905 (pre-event baseline only)，domain 110960，valid 110960，coverage 1.0，M3 1182，valid_used 109778，obs 2.62 km²；0917 超 120 h 模拟窗 → 无覆盖、无分数。
  - ningming: GF-3 0824 外部 100 m grid，domain 54656，valid 51746，**coverage 0.94676**，M3 16433 (31.76% valid)，obs 87.72 km²（E1 shadow 50 m grid: 707350→393852, 0.55680）；GF3 date_only ±6h，E1 shadow 时间窗 CSI 0.3375–0.3398。
  - **观测不确定性**：阈值带、time bracket（234/240: 0.0735–0.0746）、GF3 ±6h、空间块 bootstrap（CI 宽 [0,0.47] 等）与 M3 不确定占比逐区域列出。

## 3. 时间合同（WP76_SAR_TIMING_CONTRACT.csv）

- 主行（8 景，一景一行）给 `acquisition_t_h`、`snapshot_index_before/after`、`snapshot_t_before_h/after_h`、`interpolation_fraction`、`timing_status`、`csi_max_frame_used=False`、`selection_basis=ACQUISITION_TIME_FIXED_PRE_SCORING_NOT_CSI_MAX`。
- GG 0912 例：acquisition 2024-09-12T10:42:22.387643Z → t=234.7061 h → 1 h 快照 index 234→235，f=0.7061（**不是** CSI 最大帧；234/240/234.706 三帧 CSI 相近但按成像时刻固定）。
- **WP48 两个时间口径错误已审计并修正**（见 `WP76_SAR_AUDIT_FINDINGS.csv`）：(a) WP47_B0 1h 记录 time_interp_method=interp_172.00_173.00_h 与 337 个 1 h 快照矛盾，重算为 234/235；(b) S1_JL_0905 model_t_h=10.84 是 UTC 钟面混读，compat matrix/local 应为 18.8394。
- JL 0917：t=306.84 h 超出 120 h → BLOCKED_BEYOND_SIM_TIME；GF3 0806：−280 h → BLOCKED_OUTSIDE_MODEL_TIME_WINDOW；NM 0910/0912：无 2024 模型 → OBSERVATION_ONLY。

## 4. 阈值敏感性（WP76_SAR_THRESHOLD_SENSITIVITY.csv）

| 家族 | 说明 |
|---|---|
| WP37_S1_OFFICIAL_MASK_RETHRESHOLD | GG 0912，−19…−15 dB × 234/240/234.706；t=234 CSI 0.0493–0.0914 |
| WP48_SIGMA_GRID_THRESHOLD | GG 0912 四个模型 × 5 阈值（expanded sigma grid） |
| WP62_WP47_SURFACE_44RUN_THRESHOLD_FAMILY | 44 条 WP47 surface run 的 CSI min/median/max |
| GF3_DN_THRESHOLD_CANDIDATE | DN 10/20/40（主 20）；WP48 诊断行全 NaN → 标 GAP |

主阈值固定 −17 dB（S1，预注册/抽取链固定）；敏感性区间 −19…−15 dB。**没有对单事件挑选最优阈值**（`per_event_optimal_selected=False` 全表）。

## 5. 全指标（WP76_SAR_METRICS.csv / FSS / bootstrap）

主例（GG 0912，WP47_B0_SAMEGRID_1h_snapshots，EXCLUDE_M3_UNCERTAIN，−17 dB）：CSI 0.04751, IoU 0.04751, POD 0.7859, FAR 0.95186, Precision 0.04814, F1 0.09071, area_bias 15.33, bd_sim→obs mean 1.7232 km (p95 4.0212), bd_obs→sim mean 0.0461 km, FSS n3..n17 0.1282..0.13822, bootstrap 1km CI [0.0,0.4667], 2km [0.0,0.3669]。
主例（GF3 0824，NM_2026_scen_q6000_n100（external），EXCLUDE_M3_UNCERTAIN，total-water）：CSI 0.47625, POD 0.65834, FAR 0.3674, area_bias 0.04, boost 1km CI [0.0,0.9459]。

- `WP76_SAR_METRICS.csv`：WP48 结果全表 38 行（32 EVALUATED + 2 pre-event baseline + 4 blocked）+ 派生 IoU、Precision、area_bias、边界距离别名、bootstrap 别名；`classification=CONDITIONAL_DIAGNOSTIC`、`independent_validation=False`。
- `WP76_SAR_FSS_SCALE_CURVE.csv`：160 行（32 有分场景 × n3/5/7/11/17），含 scale_n、cell_m、scale_km。
- `WP76_SAR_BOOTSTRAP.csv`：64 行（32 × 1km/2km），block_km、ci_level=0.95、n_boot=200、seed、ci_low/high/sd；块级汇总 TP/FP/FN，不把像元当独立样本。
- 边界距离：bidirectional mean/p95 + hausdorff；FSS：n=3/5/7/11/17。
- 全表 38 行中 CSI 非空 34 行（32 EVALUATED + 2 pre-event baseline CSI=0）；blocked 4 行（JL 0917）为空，不删除。

## 6. 独立性 ledger（WP76_INDEPENDENCE_LEDGER.csv）

- 8 景 `used_for_selection=True`、`used_for_threshold_selection=True`、`used_for_model_comparison=True`、`used_for_final_scoring_only=False`、`reserved_for_independent_validation=False`、`independent_validation_eligible=False`。
- 全 8 景 `classification=CONDITIONAL_DIAGNOSTIC`、`e3_status=NOT_OPEN`、`e3_open=False`。
- 理由：所有 8 景均已在 WP16/18/37/48/62 中用于诊断、阈值/掩膜约定查看或模型比较；没有未使用的独立保留景。 → 只能 CONDITIONAL_DIAGNOSTIC，**E3 保持封存**，不得宣称 independent validation。

## 7. 审计发现与限制（WP76_SAR_AUDIT_FINDINGS.csv）

| finding_id | severity | category | finding |
|---|---|---|---|
| WP76-F01 | HIGH | timing_contract | WP48 WP47_B0 1h snapshot time_interp_method is interp_172.00_173.00_h; actual 1h run has 337 res-*.wd files and run.par saveint=3600 -> t array 0..336 h -> acquisition 234.706 h lies between index 234 and 235. |
| WP76-F02 | HIGH | timing_contract | WP48_SAR_SPATIOTEMPORAL_RESULTS gives S1_JL_20240905_PREEVENT model_t_h=10.84 (UTC-clock typo; time_note says 09-05 10:50 UTC), while WP48_SAR_EVENT_TIME_COMPATIBILITY_MATRIX gives 18.8394 (local clock, 09-05 00:00+08 t0). Correct t_h=18.8394. |
| WP76-F03 | MEDIUM | mask_accounting | WP37_S1_REGION_STRATIFICATION layers are overlapping (not a partition): sum 248427 > domain 247530 (+897). Recomputed exclusive partition for GG 0912 t=234: unobservable 196435, uncertain 895 (possibly_inundated 715 incl. 2 overlap, layover-only 180), permanent water 188, event new water 82, lost water 60, true dry/other 16270, change-compare-unavailable 33600. |
| WP76-F04 | MEDIUM | coverage_gap | WP48_SAR_LANDCOVER_ERROR_STRATIFICATION.csv exists but is empty (4-byte BOM only); the land-cover error stratification promised in WP48 report is not available in the derived table. |
| WP76-F05 | MEDIUM | coverage_gap | WP48 diagnostics rows GF3_NM_20260824_DN_THR (3 rows) and GF3_NM_20260824_T0_SENSITIVITY (4 rows) carry verdict labels but all metric columns are NaN -> GF3 DN-threshold / T0 sensitivity not numerically populated. |
| WP76-F06 | MEDIUM | metadata_gap | WP16_SAR_METADATA has file_sha256 empty (0/8), incidence_angle_mid_deg empty (0/8; WP18 has 39.17 only for GG 0912), footprint_wkt 6/8 (GF3 missing), registration_error UNKNOWN 8/8, projection only generic WGS84 (SAFE); no resolution field. Resolution/EPSG derived from the actual rasters (S1 20 m EPSG:32649/32648; GF3 30 m EPSG:32648). |
| WP76-F07 | LOW | convention_difference | Two resampling conventions differ: WP37 nearest valid footprint 51095 cells / 510.95 km2 vs WP48 area-fraction>=0.5 M1 51082 / 510.82 km2 (13 cells). WP37 area_obs 11.29 km2 vs WP48 area_obs_in_used 7.8 km2 (EXCLUDE M3) -> not interchangeable. |
| WP76-F08 | MEDIUM | coverage_gap | Only 3 of 8 scenes have any numeric metric record (S1_GG_20240912 8 rows; GF3_NM_20260824 24 rows; S1_JL_20240905_PREEVENT 2 rows; 32 EVALUATED + 2 pre-event baseline). S1_GG_20240905 has no WP48 result row; S1_JL_20240917 BLOCKED_BEYOND_SIM_TIME (4 rows); S1_NM_20240910/12 OBSERVATION_ONLY; GF3_0806 BLOCKED_OUTSIDE_MODEL_TIME_WINDOW. |
| WP76-F09 | LOW | evidence_semantics | WP48 is_validation_eligible=True for 36/38 rows incl. E1 shadow rows; but evidence_role_e1_shadow True 8 rows and is_independent_validation False for all 38 -> is_validation_eligible is not independent validation. |
| WP76-F10 | MEDIUM | mask_accounting | WP48 M4_true_dry_eligible_cells uses valid_used & ~obs after EXCLUDE_M3 (e.g. GG 0912 M4 49466 vs KEEP policy 50110), so TN differs by mask policy; use same mask policy for numerator and denominator. |

## 8. 文件清单

- reports/plan24_r2/WP76_SAR_SCENE_CONTRACT.csv
- reports/plan24_r2/WP76_SAR_MASK_ACCOUNTING.csv
- reports/plan24_r2/WP76_SAR_TIMING_CONTRACT.csv
- reports/plan24_r2/WP76_SAR_THRESHOLD_SENSITIVITY.csv
- reports/plan24_r2/WP76_SAR_METRICS.csv
- reports/plan24_r2/WP76_SAR_FSS_SCALE_CURVE.csv
- reports/plan24_r2/WP76_SAR_BOOTSTRAP.csv
- reports/plan24_r2/WP76_INDEPENDENCE_LEDGER.csv
- reports/plan24_r2/WP76_SAR_REGION_COVERAGE.csv
- reports/plan24_r2/WP76_SAR_AUDIT_FINDINGS.csv
- reports/plan24_r2/WP76_SAR_OBSERVATION_OPERATOR_AUDIT.md
- scripts/plan24_r2/24r2_wp76_sar_operator_audit.py
- tests/plan24_r2/test_wp76_sar_operator_audit.py
- manifests/plan24_r2/wp76_manifest.json
- logs/wp76_run.log
