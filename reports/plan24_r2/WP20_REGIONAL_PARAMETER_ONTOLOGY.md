# WP20：区域参数本体与部分汇聚设计（暂不率定）

- 状态：`CLASSIFICATION_PRIOR_AND_DATA_AVAILABILITY_REVIEW_ONLY__NO_CALIBRATION`
- 主件：`config/experiments/plan24_r2/regional_parameter_ontology.yaml`
- 表：`WP20_FEATURE_TABLE.csv`、`WP20_PARAMETER_PRIOR_TABLE.csv`、`WP20_ZONING_LAYER.csv`

## 1. 原则（§6.1）

不采用全南方五省完全相同的局地参数场，也不允许宁明、贵港、久隆各自自由率定互不约束的参数集。

```text
theta(region, reach, event) = f(global_coefficients, hydrogeomorphic_features)
                              + regional_effect + event_forcing
```

- 区域偏差采用收缩 / 部分汇聚；数据不足时回归**区域类型先验**，而不是自由搜索。
- **本轮只做分类、先验和数据可用性审查；不训练最终区域参数，不优化最终水动力模型。**
- 事件驱动量（降雨、上游Q、潮位、初场）**不是**可用糙率补偿的局地静态参数。

## 2. 参数层次（§6.2，7 层）

| layer_id | 内容 | 跨区汇聚 | 状态 |
|---|---|---|---:|
| `solver_global` | 数值离散、时间推进、干湿处理、共享面通量、质量记账；全域统一 | global_fixed_no_calibration | FROZEN |
| `channel_class` | 主槽糙率、河宽、断面、岸顶、河床 | partial_pooling_by_channel_class | PRIOR_ONLY |
| `floodplain_landcover` | 洪泛区土地覆盖、植被/建筑/粗糙地表 | partial_pooling_by_landcover_class | PRIOR_ONLY |
| `soil_geology_runoff` | 土壤、岩性、喀斯特、前期湿润、产流 | regional_type_prior | PRIOR_ONLY |
| `urban_drainage` | 管网、暗渠、泵站、闸门、涵洞、排水结构 | regional_type_prior | DATA_MISSING_NO_CALIBRATION |
| `event_forcing` | 降雨、上游 Q(t)、下游水位/潮位、初始状态、工况 | 非静态参数 | FORCING |
| `observation_operator` | 站点映射、SAR mask、成像时间、垂向基准 | 不是参数 | FREEZE_REQUIRED |

## 3. 区域特征（§6.3）

候选特征 11 项（`WP20_FEATURE_TABLE.csv`）：河宽/网格比、河道坡降、河网级别、曲率/弯曲度、断面不确定性、洪泛区覆盖、地形起伏、土壤/岩性/喀斯特、城市不透水率、排水结构密度、感潮/回水标记。
- 可用性：PARTIAL（可算 5 项 + landcover/terrain/urban 3 项）；**MISSING**：soil_lithology_karst、drainage_structure_density、tidal_backwater_flag。
- **行政区划只作管理标签，不替代水文地貌分区**（`administrative_boundary_rule`）。
- 候选分区图层：Z1 ningming_mingjiang_corridor / Z2 guigang_yujiang / Z3 jiulong_qinjiang（均 `CANDIDATE_ZONE__DATA_LIMITED`）。

## 4. 参数先验表（`WP20_PARAMETER_PRIOR_TABLE.csv`）

- P01 solver_global: dt/CFL/wet-dry（FROZEN，不率定）
- P02/P04 channel/floodplain n 先验区间 0.025–0.15（WP09/R1–R3 prior；非拟合）
- P03 width/bankfull depth from DEM（uncertain）
- P05 CN 60–75、k 5–14 h（WP12 members）
- P06 urban_drainage：UNKNOWN（无数据）
- P07 event_forcing：非静态参数；P08 observation_operator：FREEZE_REQUIRED

## 5. 输出与限制（§6.4）

- 交付：`regional_parameter_ontology.yaml`、特征表、参数先验表、分区图层。
- 当前**不训练**最终区域参数、不优化最终水动力模型；特征值/先验未填真实数值（data availability registry only）。
- 未进行任何率定、未跑模型、未改任何正式输入。
