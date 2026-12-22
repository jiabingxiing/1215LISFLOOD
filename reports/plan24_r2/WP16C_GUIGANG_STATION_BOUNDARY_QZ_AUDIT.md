# WP16-C：贵港站 80701600 位置、边界关系与 Q-Z 依赖审计

- 状态：只读审计完成；裁定见 WP16-F（`DUAL_ROLE_ACCEPTED_WITH_DEPENDENT_QZ`，带 `Q_PROVENANCE_INSUFFICIENT` 限定）
- 证据：`reports/plan24_r2/WP16_SITE_BOUNDARY_RELATION.csv`、`WP16_QZ_DEPENDENCY.csv`、`WP16_ASSET_INVENTORY.csv`
- 来源（只读）：`2d_hydro_project/data/catalog/gauge_validation/station_spatial_audit.json`、`configs/gauges/guigang_stations.yaml`、`outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/{meta.json,run.par,bci.bci,yujiang.bdy}`

## 1. 站点位置与模型网格（逐项）

| 项 | 值 | 依据 |
|---|---|---|
| 站名/站码 | 贵港水文站 / 80701600 | guigang_stations.yaml |
| 配置坐标（gauge_yaml） | 109.6000, 23.1100 | guigang_stations.yaml |
| 官方快照坐标（采用） | 109.61667, 23.08333 | station_spatial_audit.json |
| 坐标冲突 | **3411.282 m**（>100 m 阈值，`coordinate_conflict=true`） | 同上；以官方快照坐标为审计基准并登记冲突 |
| UTM(EPSG:32649) | 358311.801, 2553415.118 | 同上 |
| 模型域内 | **是**（`in_model_domain=true`, domain_distance_m=0.0） | 同上 |
| 距最近边界 | **11099.818 m**（11.10 km） | `boundary_distance_m` |
| 距边界注入口 | **33583.314 m**（33.58 km） | `injection_distance_m` |
| 所在 100 m 格 | row 259, col 325 | 同上 |
| ground_dem | 26.0 m | 同上 |
| 主探针（snapped_channel） | row 257, col 327（358472.356, 2553592.477），ground_dem 20.0 m，snap 239.236 m | `probes[is_primary]` |
| 次探针（raw_anchor） | row 259, col 325（358311.801, 2553415.118），ground_dem 26.0 m | `probes` |
| 测验断面状态 | `cross_section_status = not_measured`（无实测断面证据） | 同上 |
| 垂向基准 | `datum_status = g7_unclosed`（G7 未闭合） | 同上 |
| 原定角色 | `validation_primary`（旧口径；本轮改记 `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`） | 同上 |
| 案例状态 | `boundary_confounded`（`boundary_assessment.boundary_candidates=[]`） | 同上 |

## 2. 边界施加的是 Q 还是水位？是否直接水位边界？

- **bci.bci 第 1 行：`P 325787.9 2561783.8 QVAR yujiang`** → 注入为 west 边界 `col 0, row 175` 的 **P 点源（QVAR）**，是**流量**边界，不是水位边界。
- 其余边界：`E ... FREE 0.00015` / `W ... FREE 0.0001` / `N ... FREE` / `S ... FREE`。**没有任何 `HVAR`/水位边界**。
- `yujiang.bdy`（188 B）：`yujiang` / `5 seconds` / (10.0, 0) → (10.0, 432000) → (**115.0, 820800**) → (25.0, 1166400) → (20.0, 1209600)。
  - 注释：`file_value = Q_m3s / cellsize`（该场景 cellsize=100 m → 115.0 ↔ 11500 m3/s，即 q_peak）；
  - 时间 820800 s = **228 h**（模型 09-12 12:00 CST，峰值）。
- **判定：** 80701600 位于计算域内部（距边界 11.10 km、距注入口 33.58 km），**不在**边界断面或邻近位置；模型边界**只施加流量**，没有直接水位边界 → **不存在“同断面直接水位边界重合”**（`is_direct_water_level_boundary=false`）。
- 站点模拟水位不是边界直接指定量：它是**内部水动力传播**的响应（但第 3 方边界 Q 由同站 Q 锚定时，仍属边界约束后的条件性诊断，非独立验证）。
- 「直接水位边界碰撞」不成立 → 不能用该理由把同断面模拟水位标独立验证（因为**本来就没有**独立验证）。

## 3. 观测算子（模型水位 ↔ 站点）

- `probe_policy.primary = snapped_channel`（主）→ 最近中心线格 5×5 窗口？本审计按 `station_spatial_audit.json` 的 `probes`: `snapped_channel` `row 257, col 327`，`snap_distance_m 239.236`；`raw_anchor`（次）`row 259, col 325`。
- 站点坐标是**官方快照坐标**（不是配置中的 109.6/23.11），`coordinate_source=official_snapshot`。
- 站点坐标的来源/性质（测验断面 vs 站房）：**无验证材料** → `cross_section_status=not_measured`（不得把坐标当测验断面）。
- 模型水位观测算子 = 主探针（`snapped_channel`，中心线最近格 ±2 格 5×5 窗口内湿格最大水深，见 P24R2-02/04 的 HOO 口径；本审计只确认 `station_spatial_audit.json` 的 primary probe 与站位）。
- 垂向基准 `g7_unclosed` → **绝对 WSE RMSE/MAE 必须为 null**，只报相对（stage_rise）指标。

## 4. 10500 m³/s 的来源与 Q-Z 依赖

| 问题 | 结果 |
|---|---|
| 10500 m³/s 来源 | `guigang_stations.yaml`：`source: 广西水文中心公开报道`；`meta.json evidence: 贵港站 09-12T14 43.09m/10500m3/s（公开转引）` → 类型 **`HYDROLOGICAL_BULLETIN_REPORTED`**（公开公报转引，非直接测验） |
| 是否直接测验 | **UNKNOWN**（无原始测验记录；`measurement_method=UNKNOWN_PENDING_AUDIT`） |
| 评级曲线 | **未找到任何评级曲线记录**：`rating_curve_id=null`, `rating_curve_version=null`（全库关键词检索 0 条）→ 不能确认“Q 由 Z 评级曲线推算”这条路径；若未来确认，须按依赖图 E05/E06 登记 Q-Z 统计依赖 |
| 不确定度 | **null**（公开报道未给；不编造） |
| Q 的有效性 | 可作**情景锚点**（BOUNDARY_CONSTRAINT），但 **降低证据等级 + 扩大不确定性**（`Q_PROVENANCE_INSUFFICIENT`） |

- 同站 Z 两条记录（43.09 m @09-12 14:00；44.00 m @09-14 05:00 洪峰）与 Q 分别建记录（不合并）。
- Q 与 Z 同刻同站：`independent_validation=false`；`independence_reason = same-station Z after boundary constrained by same-station Q: conditional diagnostic only`。
- **80700200 南宁（三）站**：`role=upstream_reference`、`in_model_domain=false`、`boundary_status=requires_routing`、`exclude_from_validation=true`（`coordinate_conflict_m=8714.459`）→ **始终只作驱动锚定、并在验证结果中排除**；已登记 2 条 `FORCING`。
- **80701200**：`upstream_reference`、`in_model_domain=false`、`exclude_from_validation=true`（同为排除）。

## 5. 结论（裁定用语，供 WP16-F 引用）

> 在贵港站观测资料有限的条件下，本研究使用 80701600 站可追溯的流量信息约束模型边界，并使用同站水位观测对边界约束后的水动力响应开展条件性诊断。由于流量来源为公开报道转引（评级曲线未建立、测量方法未知），且站点距边界 11.10 km / 距注入口 33.58 km（非直接水位边界），该结果不作为独立站点验证。

- 未发现 `BOUNDARY_OBSERVATION_COLLISION_UNRESOLVED`：station 不在 water-level boundary；boundary 是 QVAR。
- 发现 `Q_PROVENANCE_INSUFFICIENT` → 作为限定项，扩大不确定性并降低证据等级。
- 所有数值只读自既有审计；本轮未改任何模型输入。
