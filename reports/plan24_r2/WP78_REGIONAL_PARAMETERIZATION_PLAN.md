# WP78：区域参数化与外部证据获取计划

PLAN24_R2_WP71_WP79_next_research_cycle.md §10 | plan24-r2 | base HEAD 8ad5a66

- completion_status: **COMPLETED_VALID**
- hypothesis_status: **UNDERDETERMINED**
- evidence_role: **DIAGNOSTIC**（合成子块 SYNTHETIC_REFERENCE）
- generalization_status: **NOT_TESTED**
- external_evidence_status: **BLOCKED**
- independent_validation_status: **NONE**（independent_validation=0）
- production_status: **NOT_CANDIDATE**

## 0. 范围与硬规则

本工作包只完成 §10 允许的前置材料：区域特征数据库、物理属性分型、参数本体与先验范围、外部证据优先级表、以及**仅合成**的迁移实验。**不拟合任何真实区域 β，不声称可迁移性**；当前真实迁移协议仍为 `NOT_EXECUTABLE` / `BLOCKED_EXTERNAL_EVIDENCE`（WP69_TRANSFER_PROTOCOL.csv 原样保留）。

- 区域差异**不按行政区划**硬分：行政区名称只作管理标签；所有类别由可复算的物理属性（河宽/网格比、地形起伏与坡度、土壤地质、地表覆盖、城市化、潮汐属性）触发。`administrative_boundary_used` 在 WP78_REGIONAL_TYPOLOGY.csv 全部为 0。
- 事件强迫不是静态参数，不得用 Manning n 补偿；观测算子（站点探针/SAR mask/成像时间/垂直基准）是冻结项，不是参数。
- 未改 C0、正式 CUDA、官方评分脚本；未改 S11/S12/E1/E3；未 commit/push。

## 1. 物理属性区域分型（WP78_REGIONAL_TYPOLOGY.csv）

共 10 行：4 个 REGION_CANDIDATE 行（覆盖 宁明/贵港/久隆 四个区域条目，其中宁明有 2 个条目） + 6 个 GENERIC_CLASS 行；9 个不同 class。

### 1.1 三个区域候选分型（低置信启发式，不是已验证水文地貌分类）

| typology_id | region_id | typology_class | width_to_grid_ratio_band | relief_band_m | slope_band_deg | plain_fraction_band | assignment_status |
|---|---|---|---|---|---|---|---|
| T01 | E2_ningming_2026 | mountain_forest_headwater_undifferentiated | 2.95 median [1.25, 4.55] (50 m grid; 108/109 valid sections) | 273.44 | 8.749 | 0.040 | HEURISTIC_CANDIDATE__SOIL_GEOLOGY_UNRESOLVED |
| T02 | GUIGANG_2024 | alluvial_valley_floodplain | 2.5-3.2 PRIOR (width 250-320 m / 100 m grid; NOT measured) | 303.00 | 1.215 | 0.424 | HEURISTIC_CANDIDATE |
| T03 | JIULONG_2024 | low_relief_plain_floodplain | UNKNOWN (no width data; 100 m grid) | 85.34 | 1.887 | 0.347 | HEURISTIC_CANDIDATE__WIDTH_AND_DRAINAGE_MISSING |
| T04 | NINGMING_2024 | mountain_forest_headwater_undifferentiated | UNKNOWN (no section data; 100 m grid) | 254.18 | 4.608 | 0.125 | HEURISTIC_CANDIDATE__SOIL_GEOLOGY_UNRESOLVED |

关键物理属性：宁明（E2 50 m）W 中位 147.5 m、W_ratio_grid 中位 2.95（1.25–4.55，108/109 有效）、起伏 273 m、坡度中位 8.75°、林地 0.900；贵港（100 m）平原 0.424、起伏 303 m、坡度 1.22°、林地 0.749（宽度 250–320 m 仅为公开先验）；久隆（100 m）起伏 85 m、平原 0.347、坡度 1.89°、林地 0.789。**土壤/岩性/喀斯特、排水结构密度、潮汐属性三列在三个区域全部 MISSING**，类别置信度统一 LOW_HEURISTIC_NO_FIELD_GEOLOGY。

### 1.2 通用类别（GENERIC_CLASS，无区域指派）

| typology_id | typology_class | physical_rule | assignment_status |
|---|---|---|---|
| T05 | karst_covered_mountain_valley | mountain_forest_headwater_undifferentiated AND karst_flag=1 | DEFINED_GENERIC_CLASS__UNASSIGNED_GEOLOGY_MISSING |
| T06 | bedrock_mountain_valley | mountain_forest_headwater_undifferentiated AND karst_flag=0 | DEFINED_GENERIC_CLASS__UNASSIGNED_GEOLOGY_MISSING |
| T07 | urban_drainage_plain | relief<150 AND plain>=0.30 AND urban_impervious_fraction>=0.20 AND drainage_structure_density present -> urban_drainage_plain | DEFINED_GENERIC_CLASS__NO_CASE_ASSIGNED |
| T08 | tidal_backwater_reach | low-relief plain AND tidal_backwater_flag=1 -> tidal_backwater_reach | DEFINED_GENERIC_CLASS__NO_CASE_ASSIGNED |
| T09 | wide_channel_subgrid_dominated | width_to_grid_ratio>=5 -> wide_channel_subgrid_dominated (within-region minority class) | WITHIN_E2_MINORITY_CLASS |
| T10 | narrow_headwater_subgrid_channel | width_to_grid_ratio<=1 -> narrow_headwater_subgrid_channel (within-region minority class) | WITHIN_E2_MINORITY_CLASS |

说明：T05 karst / T06 bedrock 因 soil_lithology_karst MISSING 不得二选一硬分；T07 urban_drainage_plain、T08 tidal_backwater_reach 在现三区无案例（排水/潮位 MISSING）；T09/T10 仅为 E2 断面内少数类（wide_ge5 8.3%、narrow_le2 22.2%），不是区域级类别。

## 2. 区域特征数据库（WP78_REGIONAL_FEATURE_DATABASE.csv）

长表：114 行，4 个 region_id，39 个 feature，11 个 attribute_group。availability 计数：{'AVAILABLE': 77, 'MISSING': 23, 'DERIVED': 8, 'PARTIAL_PROXY': 4, 'PRIOR_ONLY': 2}。

- 可用：DEM/地形（p5/p50/p95、起伏、坡度、平原比例）、WorldCover 五类覆盖、E2 109 断面宽/宽深统计（108 valid）、E2 width_to_grid_ratio 中位 2.95。
- 关键缺失（全区域）：`soil_lithology_karst`、`drainage_structure_density`、`tidal_backwater_flag`、`channel_section_count`（非 E2）、`width_median_m`（非 E2）、`n_field_surveyed_sections`（0/109）。
- 贵港宽度 250–320 m 与 width/grid 2.5–3.2 仅是 PRIOR_ONLY（公开环评），不是实测；久隆宽度 MISSING。

## 3. 参数本体与先验范围（WP78_PARAMETER_ONTOLOGY_PRIORS.csv）

28 行，7 层：solver_global / channel_class / floodplain_landcover / soil_geology_runoff / urban_drainage / event_forcing / observation_operator。prior_status 计数：{'PRIOR_ONLY': 9, 'UNKNOWN_NO_PRIOR': 6, 'DATA_MISSING_NO_CALIBRATION': 4, 'FORCING': 4, 'FREEZE_REQUIRED': 4, 'FROZEN_BY_SOLVER_DESIGN': 1}

- channel_class：n_main_channel 0.020–0.050 (mode 0.030)、width_m 62.5–320 (class-specific)、bankfull_depth_m 10–19、cross_section_shape trapezoid、side_slope_z 2.0；bed_slope UNKNOWN。
- floodplain_landcover：n_floodplain 0.030–0.100 (mode 0.0659)；其余为数据派生/UNKNOWN。
- soil_geology_runoff：cn_scs 60–75、k_nash_h 5–14 h；soil_depth/karst_flag/antecedent_wetness/ksat MISSING。
- urban_drainage：全部 UNKNOWN（DATA_MISSING_NO_CALIBRATION）；event_forcing 为 FORCING 非静态参数；observation_operator 全部 FREEZE_REQUIRED。
- 这些先验只给范围和适用证据，**不拟合 β**；样方不足时不得做本地自由率定。

## 4. 外部证据优先级（WP78_EXTERNAL_EVIDENCE_PRIORITY.csv）

共 12 项：6 项 §10 主优先级（priority_rank 1–6，原序）+ 6 项支撑。

| priority_rank | evidence_id | evidence_item | constrains | current_status | blocking_condition | required_for |
|---|---|---|---|---|---|---|
| 1 | EV01 | E2 同期实测雨量计/雨量站逐时档案（2026-07 事件窗口） | rain_rate_mm_h 时间分布与面雨量量级; 产流闭合(CN/k); 降雨时间积分语义; rain-forcing 分型 | BLOCKED_EXTERNAL_EVIDENCE | 仓内无 2026-07 逐时雨量站档案（rainfall.sqlite 仅 2026-12-07/08，窗口外）；无雷达 QPE；需向气象/水文部门申请 | WP72 降雨—产流闭合; WP73 边界可辨识性; WP78 强迫特征; WP79 |
| 2 | EV02 | 宁明/贵港河段实测流量过程及 rating curve 原始资料 | boundary Q(t) 形状/总量与 rating-curve 的 stage→Q 语义; Q 边界不确定度; measured discharge | BLOCKED_DATA_PROVENANCE | 贵港 10500 m3/s 仅公开公报转引（无测流方法/无评级曲线/无不确定度）；宁明仅有年鉴 Q 序列，无 rating curve 原始资料；无测验不确定度 | WP73 边界过程; WP61; WP78 Q boundary constraint; WP79 |
| 3 | EV03 | 3–5 个代表性河段的 RTK/ADCP 横断面与水尺基准联测 | cross-section geometry W/Bank/Bed/area/conveyance K; n_eff; 水尺与垂直基准 | BLOCKED_EXTERNAL_EVIDENCE | 0/109 E2 断面实测（全部为遥测宽度+DEM 河床）；无 RTK/ADCP 联测；无水尺基准联测（贵港 G7 基准另列 EV09） | WP74 1D–2D 原型; WP77 几何可辨识性; WP78 channel_class 先验; WP79 |
| 4 | EV04 | 贵港河道中心线、闸坝/堤防/桥涵数据 | 贵港河道中心线; 闸坝/堤防/桥涵等控制结构; 下游边界条件与河道连通性 | BLOCKED_EXTERNAL_EVIDENCE | 无河道中心线/闸坝/堤防/桥涵台账（仓内无数据）；无调度/运行记录 | WP74 局部原型; WP78 alluvial_valley_floodplain 类参数; WP79 |
| 5 | EV05 | 久隆排水管网、泵站、涵洞、潮位和运行记录 | 久隆 drainage_density/culvert_flag/pump_capacity/storage_depression; tidal_backwater_flag; 城市排水与感潮边界 | BLOCKED_EXTERNAL_EVIDENCE | drainage_structure_density MISSING; tidal_backwater_flag MISSING; 无管网/泵站/潮位运行记录 | WP78 urban_drainage/tidal 类; WP74; WP79 |
| 6 | EV06 | 至少一个未参与模型选择的独立事件及同日期 SAR/高分影像 | 任何区域迁移结论的 independent validation; generalization | GOVERNANCE_NOT_OPEN | E3 独立盲事件 NOT_OPEN（WP54 承诺哈希离线保存 + 人工审批）；E1 仅 shadow；独立 SAR 标注缺失（B08） | independent_validation>0; WP79 下一轮裁定; generalization claim |

支撑项：
| priority_rank | evidence_id | evidence_item | constrains | current_status |
|---|---|---|---|---|
| 7 | EV07 | 实测土壤/岩性/喀斯特地质图（Ksat、孔隙度、岩性） | soil_geology_runoff: cn_scs/k_nash/soil_depth/karst_flag; 区分 karst vs bedrock 山区类 | BLOCKED_EXTERNAL_EVIDENCE |
| 8 | EV08 | 实测河床/岸滩糙率或糙率标定记录（measured n） | n_main_channel / n_floodplain 的实测先验（当前只有文献 prior / C0 固定 0.03） | BLOCKED_EXTERNAL_EVIDENCE |
| 9 | EV09 | 贵港 G7 垂直基准联测（统一 1985 高程基准） | 垂直基准 offset; stage 与高程比较 | BLOCKED_EXTERNAL_EVIDENCE |
| 10 | EV10 | 独立 SAR 洪水范围标注 / 同日期高分影像 | SAR 观测算子 mask; 淹没范围独立验证 | BLOCKED_EXTERNAL_EVIDENCE |
| 11 | EV11 | 上游 1270 km² 来流逐时 Q 观测（那堪/在妙等站） | 上游 1270 km² 来流边界; C0 east 边界未注入的补全 | BLOCKED_EXTERNAL_EVIDENCE |
| 12 | EV12 | 历史洪水调查/洪痕（high-water marks） | 历史洪水位/洪痕作为独立水位约束 | BLOCKED_EXTERNAL_EVIDENCE |

所有项均为 BLOCKED_EXTERNAL_EVIDENCE / BLOCKED_DATA_PROVENANCE / GOVERNANCE_NOT_OPEN；“what it constrains / current status / blocking condition / required for” 每行齐全。

## 5. 合成迁移实验（WP78_SYNTHETIC_TRANSFER_MATRIX.csv）

10 个合成场景（Gaussian random-effects，R=200 reps，规范化参数 RMSE）。**全部 evidence_role=SYNTHETIC_REFERENCE，real_beta_fitted=False，independent_validation=0，generalization_claim_allowed=NO**；无任何真实区域 β 拟合。

| experiment_id | experiment_family | prior_spec | heterogeneity_tau | n_per_class | rmse_local_free | rmse_partial_pooling_eb | rel_partial_to_local | coverage_partial_95 | transfer_gate |
|---|---|---|---|---|---|---|---|---|---|
| S01 | A_SHARED_CLASS_EFFECT | CORRECT | 0.05 | 4 | 0.0498 | 0.037 | 0.742 | 0.93 | PARTIAL_POOLING_GAIN |
| S02 | A_SHARED_CLASS_EFFECT | CORRECT | 0.05 | 1 | 0.0998 | 0.0445 | 0.446 | 0.954 | PARTIAL_POOLING_GAIN |
| S03 | A_SHARED_CLASS_EFFECT | CORRECT | 0.05 | 25 | 0.0198 | 0.0183 | 0.924 | 0.95 | MARGINAL_GAIN |
| S04 | B_STRONG_HETEROGENEITY | CORRECT | 0.2 | 4 | 0.052 | 0.0499 | 0.96 | 0.945 | NO_GAIN |
| S05 | B_WEAK_HETEROGENEITY | CORRECT | 0.01 | 4 | 0.0489 | 0.0097 | 0.199 | 0.953 | PARTIAL_POOLING_GAIN |
| S06 | C_PRIOR_MISSPECIFICATION | SHIFTED | 0.05 | 4 | 0.0493 | 0.0418 | 0.848 | 0.912 | MARGINAL_GAIN |
| S07 | C_PRIOR_MISSPECIFICATION | SHIFTED | 0.05 | 4 | 0.0505 | 0.0613 | 1.214 | 0.708 | NEGATIVE_TRANSFER |
| S08 | C_PRIOR_MISSPECIFICATION | SIGN_FLIP | 0.05 | 4 | 0.0494 | 0.0554 | 1.12 | 0.778 | NEGATIVE_TRANSFER |
| S09 | D_OUT_OF_FAMILY | CORRECT | 0.05 | 4 | 0.0508 | 0.0599 | 1.178 | 0.722 | NEGATIVE_TRANSFER |
| S10 | E_NO_TARGET_OBSERVATION | CORRECT | 0.05 | 0 | nan | 0.0502 | nan | nan | NOT_EXECUTABLE_NO_TARGET_DATA |

- 增益场景：5 个（其中 CORRECT prior 4 个）partial pooling RMSE 低于 local free；S01 (n=4) partial 0.037 vs local 0.0498。
- 负迁移：3 个场景（prior shift 2τ / sign flip / out-of-family）partial 反而差于 local；先验错配时不得声称可迁移。
- 结论：合成证据只能作为设计参考（存在性/边界），**不能作为任何真实区域可迁移的证据**；真实 generalized 检验继续 NOT_TESTED。

## 6. 阻塞与解锁路径

- 当前状态：`external_evidence_status = BLOCKED`；`WP69_TRANSFER_PROTOCOL.csv` 中 leave-one-event-out / leave-one-basin-out / real_region_fit 仍 NOT_EXECUTABLE / BLOCKED_EXTERNAL_EVIDENCE。
- 解锁前提（按优先级）：E2 逐时雨量站档案 → 实测 Q + rating curve → 3–5 河段 RTK/ADCP 断面 + 基准 → 贵港中心线/闸堤桥 → 久隆排水/潮位 → 独立盲事件 + 同日 SAR；再叠加土壤地质/糙率/基准等支撑项。
- 在资料到位前只做：区域特征数据库、参数本体、先验范围、合成迁移实验；不得拟合真实 β。

## 7. §13 完成状态字段

| field | value |
|---|---|
| execution_status | EXECUTED_AS_PLANNED |
| reference_validity | NOT_APPLICABLE_NO_REFERENCE_SOLUTION |
| hypothesis_status | UNDERDETERMINED |
| generalization_status | NOT_TESTED |
| external_evidence_status | BLOCKED |
| independent_validation_status | NONE |
| production_status | NOT_CANDIDATE |

## 8. 产物

- `reports/plan24_r2/WP78_REGIONAL_TYPOLOGY.csv`
- `reports/plan24_r2/WP78_EXTERNAL_EVIDENCE_PRIORITY.csv`
- `reports/plan24_r2/WP78_REGIONAL_FEATURE_DATABASE.csv`
- `reports/plan24_r2/WP78_PARAMETER_ONTOLOGY_PRIORS.csv`
- `reports/plan24_r2/WP78_SYNTHETIC_TRANSFER_MATRIX.csv`
- `reports/plan24_r2/WP78_REGIONAL_PARAMETERIZATION_PLAN.md`
- `scripts/plan24_r2/24r2_wp78_regional_external_evidence.py`
- `tests/plan24_r2/test_wp78_regional_external_evidence.py`
- `manifests/plan24_r2/wp78_manifest.json`
- `logs/wp78_run.log`

