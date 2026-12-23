# WP60：正确强迫下的 E2 因果响应矩阵

生成 UTC：2026-12-23T09:01:09+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`
- evidence_role: `DIAGNOSTIC`；independent_validation=0

## 1. 因果响应矩阵（`WP60_CAUSAL_RESPONSE_MATRIX.csv`）

WP44 51 行的统一因果标签：RAIN_SEMANTICS（F0 legacy 2× vs F1 corrected）、RUNOFF_STRUCTURE（F2/F3/F4）、
RAIN_PRODUCT（F5）、BOUNDARY_SCALE（ATTR_QUP）、BOUNDARY_PROCESS_WP12_MEMBER（P_/C1..C3）、
TWO_FACTOR_INTERACTION（4 条 `A_CN65_k9__F2/F4`）。
每行附 ledger：inflow_boundary_m3 / inflow_rain_m3 / inflow_total_m3 / outflow_total_m3 / volume_dv_m3 /
ledger_residual_rel，以及 nse 双站、E_mass、inund area。

## 2. 响应分解与双向反向（`WP60_RESPONSE_DECOMPOSITION.csv`）

- 以 F1_CN65 为基线，共 48 个对比；`same_sign` = 两站 NSE 同向的比例 = 20.83%；
  **反向 38/48** → 不存在同时改善两站的单一因子（这是关键负面结论）。
- 无单因子同时满足 NSE↑ 双站；E_mass 变化见列。

## 3. 两因素交互（`WP60_TWO_FACTOR_INTERACTION.csv`）

4 条 `BOUNDARY_MEMBER × RUNOFF_STRUCTURE` 的 combined − additive interaction 已计算：
若 interaction ≠ 0 则说明单一因子可加性不成立，需按矩阵而非单因素叠加。

## 4. 指标

- rate-integral E_mass 与官方 E_mass 并列（emass_official_convention_mismatch_flag 标出 F5_HALF_PIECEWISE）。
- 所有矩阵成员均完整输出（不因 NSE/CSI 差而剔除）；两站反向是对照设计应暴露的物理事实。
