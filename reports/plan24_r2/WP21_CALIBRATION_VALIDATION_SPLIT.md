# WP21：校准、条件性诊断与独立验证划分协议

- 状态：`FROZEN_SPLIT_PROTOCOL__BEFORE_NEW_CALIBRATION__NOT_CALIBRATED`
- 主件：`config/experiments/plan24_r2/calibration_validation_split.yaml`
- 验收：`WP21_LEAKAGE_DEPENDENCY_REPORT.csv`（逐观测独立性依据）

## 1. 冻结的划分（在任何新率定前，§7.1）

| split | 事件 | 说明 | 允许的证据等级 |
|---|---|---|---|
| `calibration` | E2 2026-07 宁明 | 主要校准/过程验证（**不是独立泛化验证**） | CALIBRATION_TARGET |
| `conditional_diagnostic` | 贵港 2024-09 | 80701600 Q 边界约束 + 同站 Z 条件性诊断 | CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC |
| `conditional_diagnostic` | E1 2026-08 宁明 | shadow diagnostic only (`allow_e1_execution=false`) | SHADOW_DIAGNOSTIC |
| `independent_validation` | **E3_BLIND（未开放）** | 唯一真正独立盲验证；只预注册 | NOT_OPEN |
| 排除 | 2024-09 宁明 S1 两景 / 2026-09 S1 | 跨期，无同期 | INVALID_OR_EXCLUDED |

- 事件留出：E3 是唯一候选（未开放）；E1 已暴露、不再为盲验证；E2 已用于校准。
- 流域留出：无第二个完整流域的同步观测 → **不宣称**。
- 空间分区留出：跨区非同水系且数据有限 → 只报 **case study**，不夸大泛化。
- 样本不足 → 只报告 case study。

## 2. 不可违反的规则（§7.2–7.7）

1. 任何新率定前冻结 `calibration_validation_split.yaml`；不因结果修改。
2. 贵港 80701600 Q 用于边界约束 → 同一 Q 不是独立验证；同站 Z 可做条件性水动力诊断；**若 Z 用于选 B2 → 登记 `CALIBRATION_TARGET`**。
3. 宁明 2026 单事件不能同时承担最终校准和独立验证；GF-3 若参与情景/参数筛选 → 降级为校准/诊断。
4. 贵港 SAR 若用于选情景/参数 → 降级；未参与选择的另一时相/新事件 SAR 才可作为独立空间验证候选。
5. 同事件未用于优化的后续时刻 → 时间留出诊断（**不等同独立洪水事件**）。
6. GloFAS、ERA5/Open-Meteo → 再分析/驱动先验，**不是**实测验证；合成数据只用于算法测试。
7. 独立验证要求：未参与该实验的边界构造、参数选择、场景选择和阈值选择；否则降级并解释。

## 3. 数据泄漏 / 依赖报告（验收）

`WP21_LEAKAGE_DEPENDENCY_REPORT.csv`：基于 WP16-B 台账 35 条逐条给 `roles` / `used_to_construct_boundary` / `used_to_select_parameters` / `used_to_select_scenario` / `independent_validation` / `independence_basis` / `leakage_flag`。

- `leakage_flag` = `CLEAN` 35 / `INDEPENDENT_VALIDATION_CLAIM` 0。
- **本方案没有任何 `independent_validation=true` 观测**（除未开放的 E3 占位）。
- 逐条独立性要点：guigang 80701600 Q → boundary constraint（用其约束边界 → 同一 Q 不是独立验证）；同站 Z → conditional diagnostic only；80700200 → upstream_reference，exclude；E1 全部 shadow；GF-3 已用于 E1 诊断 → 非独立。

## 4. 说明

- 该文件是「协议」而非新实验；未启动新率定，未改任何模型输入。
- 后续若做新实验，必须引用本文件 split，并保持 leakage report 同步。
