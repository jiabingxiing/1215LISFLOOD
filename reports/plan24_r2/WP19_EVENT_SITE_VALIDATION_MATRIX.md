# WP19：三案例事件矩阵与补充观测计划

- 状态：`READONLY_AUDIT_COMPLETE`（事件—站点—影像矩阵建立，不跑模型）
- 主件：`reports/plan24_r2/event_site_validation_matrix.csv`（24 行 × 14 列）
- 配套：`WP18_SAR_SCENE_CATALOG.csv`、`WP18_SAR_METRIC_CONTRACT.csv`、`WP16_OBSERVATION_ROLE_LEDGER.csv`
- 列：`matrix_id, event_id, site, observation_type, observation_id, variable, window_utc, time_precision, spatial_extent, role, evidence_level, used_in, quality, restriction`

## 1. 矩阵总览（event × role）

| event_id | 事件 | 行数 | 角色概要 |
|---|---|---:|---|
| E2_2026-07 | 2026-07 宁明洪水（主要校准/诊断） | 8 | 4 观测站点（Q boundary 2；Z calibration 2；background 1）+ 2 降雨 FORCING + SAR 无 |
| E1_2026-08 | 2026-08 台风“紫檀”宁明 | 4 | 80704000 Q boundary；80704100 Z 条件诊断；GF-3 2 景 SPATIAL_DIAGNOSTIC（date-only） |
| GUIGANG_2024-09 | 2024-09 贵港郁江 | 7 | 80701600 Q BOUNDARY_CONSTRAINT + Z CONDITIONAL×2；80700200 FORCING；S1 0912/0905；ERA5 |
| JIULONG_2024-09 | 2024-09 久隆 | 4 | 无动态水文站；S1 0917 弱退水；S1 0905 背景；ERA5 |
| E3_BLIND | 未开放 | 1 | 仅占位；`E3_NOT_OPEN`，不得向校准 Agent 开放 |

## 2. 宁明（§5.1）

- 2026-08（E1）**只作为影子/诊断**；2026-07（E2）**主要校准/诊断案例，不是独立泛化验证**。
- 继续争取：县城、宁明、那堪逐时水位/流量、真实测验断面和站基资料（当前 `cross_section_status=not_measured`，无实测断面）。
- 核实 GF-3 采集时间与新增淹没语义：**date_only（无粗到刻）** + 8/24 是新增淹没（不是总水体）→ 只能时间窗诊断。
- 检索同流域不同年份的独立洪水及 SAR 场景：2024-09 S1 两景等为历史参考，**不得当 2026-08 观测**（`INVALID_OR_EXCLUDED`）。
- 不把 2026-09 S1 跨期用于 2026-08 事件验证（无该景，登记为 `INVALID_OR_EXCLUDED`）。
- E2 降雨：IMERG 双计已由 WP17 确认（`PROPAGATED_TO_OFFICIAL_E2`）。

## 3. 贵港（§5.2）

- 80701600 **Q = `BOUNDARY_CONSTRAINT`，Z = `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`**（同站双重角色接受，见 WP16-B/C）。
- 若 Z 用于 B2 边界选择，需标 `CALIBRATION_TARGET`（当前未做 B2，未标）。
- 不因双重角色删除贵港资料，但**不得将同站结果称为独立站点验证**。
- 80700200 按实际配置作为驱动锚定（`FORCING`、`exclude_from_validation=true`），不用于同一事件独立评分。
- SAR 只在有效 footprint 内评价；参与参数/情景筛选的影像不得独立验证（本轮无独立验证）。
- 有效观测：80701600 Q 1 点（10500）、Z 2 点（43.09、44.00）；S1 09-12 valid footprint 510.95 km²（20.6%）。

## 4. 久隆（§5.3）

- 2024 事件**缺乏可用动态水文站过程**（`none_jiulong_dynamic_gauge`，`INVALID_OR_EXCLUDED`）；**2026 久隆站观测不得混入 2024 事件**。
- 9/17 S1 为**弱退水 / 空间诊断**（`SPATIAL_DIAGNOSTIC`，不是洪峰验证）；9/5 为事件前背景。
- 优先收集：排水管网、暗渠、泵站、涵洞、闸门、潮位/回水、降雨资料 → 未获得（`UNKNOWN`，记录在本轮）。
- **结构资料不足时，不以调低 Manning n 强行拟合退水**。

## 5. 证据等级（§5.4，统一）

`INDEPENDENT_VALIDATION` / `CONDITIONAL_DIAGNOSTIC` / `CALIBRATION` / `WEAK_DIAGNOSTIC` / `FORCING_ONLY` / `BACKGROUND_ONLY` / `INVALID_OR_EXCLUDED`

- 本矩阵中 `evidence_level` 与 `role` 对应：`OBSERVED`（站点观测）/`FORCING` /`DIAGNOSTIC` /`SHADOW_DIAGNOSTIC` /`BACKGROUND` /`EXCLUDED` /`NOT_OPEN`。
- **`INDEPENDENT_VALIDATION` 记录数 = 0**（除未开放的 E3 占位外，无任何观测满足独立条件）。
- 规则：同事件中未用于优化的后续时刻可称时间留出诊断，但不等同独立洪水事件；GloFAS/ERA5 是再分析/驱动先验，不是实测验证；合成数据只用于算法测试。

## 6. 补充观测计划（缺口清单）

| 优先级 | 缺口 | 现状 | 建议 |
|---|---|---|---|
| 1 | 宁明县城/宁明/那堪逐时水位流量 + 实测断面 + 站基 | HOO 候选 40 并列/无实测断面 | 向水文部门争取逐时档案/测验断面 |
| 1 | 贵港 80701600 逐时 Z/Q 原始记录 + 评级曲线 | 仅 2 个时点公开报道 | 申请原始水文年鉴/评级曲线 |
| 2 | 久隆 2024 动态水文过程 / 排水管网 / 暗渠 / 泵站 / 潮位 | 无 | 收集；结构资料不足不调 n |
| 2 | 同流域其它年份独立洪水 + SAR | 仅 2024 S1 历史景；2026-09 无 | 检索 |
| 3 | GF-3 采集时间/极化/入射角 | date_only / NOT_RECORDED | 原厂元数据申请 |
| 3 | 雨量站/雷达/FY-4A | 不可用 | 申请；不得产品平均 |

## 7. 状态

- 只读矩阵；无模型运行；无配置改动。
- 所有 `role` 与 `WP16_OBSERVATION_ROLE_LEDGER.csv` 对应（同一枚举）。矩阵不新造证据等级。
