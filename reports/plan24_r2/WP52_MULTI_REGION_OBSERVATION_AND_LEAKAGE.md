# WP52 多区域观测矩阵、依赖图与泄漏依赖更新（EXECUTED）

- **三轴状态**：`completion_status = COMPLETED_VALID`；`hypothesis_status = SUPPORTED_WITHIN_TESTED_DOMAIN`（指“当前所有站点/传感器观测在严格执行边界—验证互斥与事件匹配规则后，独立验证数量均为 0”这一审计判断得到支持）；`evidence_role = DIAGNOSTIC`。
- **`independent_validation = 0`**：WP16 原始台账 35 行中 `independent_validation` 已全为 `False`；本 WP 加入观测算子/基准假设审计后共 38 项，严格复核后独立验证仍为 **0**。E1 影子模型在 WP48 中所有行显式补充 `is_independent_validation=False`、`evidence_role_e1_shadow=True`。

## 1. 多区域/多事件观测矩阵概览

| 事件分组 | 条目数 | 边界构造记录数 | 率定目标记录数 | 原表独立验证数 | WP52 复核独立验证数 |
|---|---:|---:|---:|---:|---:|
| 2024-09_YAGI | 11 | 1 | 0 | 0 | 0 |
| 2026-07_E2 | 14 | 2 | 2 | 0 | 0 |
| 2026-08_E1 | 6 | 1 | 0 | 0 | 0 |
| UNSPECIFIED | 7 | 0 | 0 | 0 | 0 |

### WP52 新增登记的观测算子/基准约束条目（防止隐含假设被当作独立证据）

- `OP_S1_0912_orbit84_cross_orbit_vs_0905_orbit157`：跨相对轨道（157→84）视角差异污染差分新增水，只能作条件空间诊断
- `OP_GF3_date_only_assumed_0800_cst`：GF-3 仅日期标签（evidence_grade=C），08:00±6h 是假设非实测过境时刻；E1 shadow_only
- `OP_G7_vertical_datum_unclosed_guigang`：G7 垂直基准未闭合（站水位 43–44 m vs 模型 WSE ~28 m），禁止绝对水位残差直接当验证误差

## 2. 边界与验证站互斥审计（逐站逐事件）

严格互斥规则：`used_to_construct_boundary=True` 的站点上，即使另一变量（例如水位 Z）不是直接边界值，它仍受同一断面来流边界与同一水文控制断面条件约束，**禁止标记为独立验证**（只能标条件水动力诊断）。率定目标站（`CALIBRATION_TARGET`）同样非独立。

**互斥违规数（声称独立验证但同时存在边界/率定/参数选择污染）：0**（为 0 表示现台账无自相矛盾的独立验证声明；同时也是 0 个真正独立验证）。

| 事件 | 站点 | 边界记录 | 率定目标 | 条件诊断 | 原表独立声明 | 审计判定 |
|---|---|---:|---:|---:|---:|---|
| 2024-09_YAGI | 80700200 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2024-09_YAGI | 80701600 | 1 | 0 | 2 | 0 | MUTUAL_EXCLUSIVE_ENFORCED_SAME_STATION_HAS_BOUNDARY_RECORDS_NO_INDEPENDENT_VALIDATION_ALLOWED |
| 2024-09_YAGI | S1_AOI | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-07_E2 | 80702200 | 1 | 0 | 0 | 0 | MUTUAL_EXCLUSIVE_ENFORCED_SAME_STATION_HAS_BOUNDARY_RECORDS_NO_INDEPENDENT_VALIDATION_ALLOWED |
| 2026-07_E2 | 80702400 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-07_E2 | 80702600 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-07_E2 | 80702800 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-07_E2 | 80703300 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-07_E2 | 80703400 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-07_E2 | 80703500 | 1 | 0 | 0 | 0 | MUTUAL_EXCLUSIVE_ENFORCED_SAME_STATION_HAS_BOUNDARY_RECORDS_NO_INDEPENDENT_VALIDATION_ALLOWED |
| 2026-07_E2 | 80704000 | 0 | 1 | 0 | 0 | CALIBRATION_TARGET_EXCLUDED_FROM_INDEPENDENT_VALIDATION |
| 2026-07_E2 | 80704100 | 0 | 1 | 0 | 0 | CALIBRATION_TARGET_EXCLUDED_FROM_INDEPENDENT_VALIDATION |
| 2026-07_E2 | 80704400 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-07_E2 | 807F6505 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-08_E1 | 80702200 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-08_E1 | 80702400 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-08_E1 | 80702600 | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-08_E1 | 80704000 | 1 | 0 | 0 | 0 | MUTUAL_EXCLUSIVE_ENFORCED_SAME_STATION_HAS_BOUNDARY_RECORDS_NO_INDEPENDENT_VALIDATION_ALLOWED |
| 2026-08_E1 | 80704100 | 0 | 0 | 1 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |
| 2026-08_E1 | GF3_AOI | 0 | 0 | 0 | 0 | NO_INDEPENDENT_VALIDATION_CLAIM |

完整表：`WP52_STATION_BOUNDARY_VALIDATION_EXCLUSIVITY.csv`。

## 3. 依赖图（节点—边）与更新后的泄漏台账

- 依赖图规模：**59 个节点，45 条边**（文件：`WP52_DEPENDENCY_GRAPH_NODES.csv`、`WP52_DEPENDENCY_GRAPH_EDGES.csv`）。
- 节点类型：观测/算子条目（`OBSERVATION_OR_OPERATOR_ITEM`）、物理变量（`PHYSICAL_VARIABLE`）、模型边界输入（`MODEL_BOUNDARY_INPUT`）、模型模拟状态（`MODEL_SIMULATED_STATE`）。
- 关键泄漏/依赖边类别：
  - `LEAKAGE_EDGE_BOUNDARY`（`4` 条）：观测流量直接写入 `.bdy` 边界 → 同站 `sim:Z` 的误差部分反映边界强迫输入精度；
  - `CONDITIONAL_STATISTICAL_DEPENDENCE_NOT_INDEPENDENT`（`1` 条）：同一水文断面报告的 Q 与 Z（或 Q–Z 率定关系假设未建立，`WP16_QZ_DEPENDENCY` E05/E06 `HYPOTHESIS_NOT_ESTABLISHED`），因此 Q 输入下的同站 Z 诊断具有统计—水力双重条件依赖；
  - 事件跨配隔离：WP48 64 组观测×模型时间相容矩阵中的 **4 组** `FORBIDDEN_EVENT_MISMATCH`（2024-09 S1 vs 2026 模型）已全部拒绝输出 CSI；超出模型 `sim_time` 的久隆 09-17（t≈306.8 h > 120 h）与超出模型起点前的 GF-3 08-06 也全部零 CSI 输出。
- 更新后的泄漏分类汇总（`WP52_LEAKAGE_DEPENDENCY_UPDATED.csv`）：
  - `NO_INDEPENDENT_CLAIM_MADE`：**25** 项
  - `SHADOW_OR_ASSUMPTION_ONLY`：**5** 项
  - `BOUNDARY_INPUT_NEVER_INDEPENDENT`：**4** 项
  - `CONDITIONAL_SAME_STATION_QZ_DEPENDENCE`：**2** 项
  - `CALIBRATION_TARGET_NOT_INDEPENDENT`：**2** 项

> 与 WP21 原表 `leakage_flag=CLEAN` 的关系：WP21 的 `CLEAN` 表示“未把该观测用作边界、参数率定或情景选择”，这一原判据在 WP21 范围内成立。本 WP 在其上叠加了**条件统计依赖**（`CONDITIONAL_SAME_STATION_QZ_DEPENDENCE`）与**影子/算子假设**类别：它们不是狭义上的边界泄漏，但也绝不能被下游误读为 `INDEPENDENT_VALIDATION`。

## 4. 对下游 WP53 / WP54 的直接约束

1. WP53 的敏感性、可识别性与 UQ 分析只能使用站点/观测进行**率定内（in-sample）或条件诊断**解释，不能把 `80704000/80704100`（E2 `CALIBRATION_TARGET`）或贵港 `80701600` 当作独立验证证据；任何模型选择或参数率定后的站点表现若用于 WP53，都必须在输出中保持 `independent_validation=0`。
2. WP54 的 E3 盲验证封存预注册必须基于尚未打开/未用于参数选择的盲目标，继续封存到授权评审开启，且在本轮保持 `E3 = NOT_OPEN`。
