# WP77：n–Q–几何 参数可辨识性与多目标诊断

生成 UTC：2026-12-23T13:28:18+00:00；分支 plan24-r2；HEAD 8ad5a66 工作区。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（n–Q 补偿不可辨识 + 多目标权衡存在；不是性能主张）
- evidence_role: `CONDITIONAL_DIAGNOSTIC`；independent_validation = 0
- 关键原则：**不同时自由率定 n 与 Q**（除 WP53 合成联合观测上界 3 obs），不伪造唯一最佳参数。

## 0. 结论摘要

1. **参数按物理来源分 6 组**（`WP77_PARAMETER_GROUPING.csv`）：BOUNDARY_Q_INPUT / GEOMETRY_WIDTH_BED /
   ROUGHNESS_MAIN_CHANNEL / ROUGHNESS_FLOODPLAIN / RUNOFF_PARAMETERS / STRUCTURE_PARAMETERS，
   共 21 个参数条目。仅 5 项有“外部可测”可能（都是 PARTIAL：遥感宽度 / DEM 深度 / 土地覆盖先验），
   **0 项有实测**；结构物/土壤/岩性/喀斯特/潮汐全部 UNKNOWN。**没有可独立固定的参数**（除假设性外部先验）。
2. **观测—参数灵敏度**（`WP77_OBSERVATION_PARAMETER_SENSITIVITY.csv`，来自 WP68/WP53）：
   单 h_domain_mean：var_reduction n=0.930 / q=0.069, post_corr=0.9994 → **N_CONSTRAINED_Q_NOT**；
   Q_end_only：n 0.995 / q 0.0015；Q_3600_only：n 0.977 / q 0.019；
   联合 3 obs：n 0.999 / q 0.985, post_corr 0.961, post95 area 0.000449 → BOTH_CONSTRAINED（残余相关 0.96 未消失）。
3. **局部 Jacobian/SVD**（`WP77_LOCAL_JACOBIAN_MATRIX.csv`, `WP77_LOCAL_SENSITIVITY_SVD.csv`）：
   h-only 单观测 Jacobian **秩 1 → 条件数 inf**，零空间方向 (n_scale, q_scale) 载荷约
   [-0.284946045437186, -0.958543557273069]；
   joint 3 obs 的 2×2 标准化 Jacobian 奇异值 173.929834;9.073883
   （条件数 19.2）。
   WP73 同求解器 3 参边界块 cond=9.54，WP73 5 参复合块 rank 2/5（near-null 3 维，含 n/Qampl/width/bed）。
4. **profile likelihood / ensemble posterior**（`WP77_PROFILE_LIKELIHOOD.csv`, `WP77_ENSEMBLE_POSTERIOR*.csv`）：
   WP53：peak_scale 在 WSE±0.01m 下 profile [0.988,1.012]、shift_h 在整先验 [-18,18] h 内无约束；
   单 h 的 n_scale 95% CI ~ [0.944,1.056]、q_scale [0.859,1.141] 但相关 0.999。
   25 点离散网格 profile 只能允许真值点（网格太粗，sigma 0.005 m），故同时报告 linearized Laplace 近似。
5. **多目标 Pareto**（`WP77_PARETO_FRONTIER_E2.csv` / `..._GUIGANG.csv`）：
   E2 51-run 的 WP44 6 目标前沿 18/51（与 WP44 on_joint_pareto_front 完全复现，agreement=1.00）；
   扩展 9 目标（+emass+CSI+flood area）非支配 43/51。
   贵港 44-run 5 目标（CSI/FAR/area bias/peak timing/WSE peak）前沿 9/44。
   **不存在同时最大化两站 NSE 或同时最优的单点**：两站 NSE 反向 38/48（79.2%）,
   dNSE 两站相关 r=-0.797 → 不能加权成单一总分。
6. **两站 NSE 反向响应的归因**（`WP77_TWO_STATION_RESPONSE.csv`）：主要来自 BOUNDARY_SCALE / RAIN_PRODUCT /
   BOUNDARY_PROCESS_WP12_MEMBER 类**强迫误差**（上游 Q 缩放 10% → 80704100 −0.079, 80704000 +0.042），
   不是单一空间结构误差。须用多目标空间约束，不得用单站 NSE 选模型。
7. **引用的 WP73/74/75/76 输出**：`WP77_CROSS_WP_INPUTS.csv`。
   WP75 表明 9 个粗网格闭合方法 holdout 仅 1/18 通过 → 没有任何阻力闭合可由本数据证成；
   WP76 表明所有 8 景 SAR 都 used_for_selection → CONDITIONAL_DIAGNOSTIC（0 independent）；
   WP74 0/109 断面实测；WP73 的条件数/零空间为上界而非真实识别。
8. **能约束 vs 不能唯一识别**：能约束的是单锚点 Q(230)=10500 的 1 个标量，以及条件性 WSE→peak_scale 区间；
   不能唯一识别的是完整 Q(t)、峰值、峰时、体积、涨水/退水尺度、n 与 Q 的分离、河宽、河床、n 主槽/漫滩、
   产流参数与结构物参数。**结论：现有观测下不存在唯一可识别率定解；只能交付参数范围与预测区间。**

## 1. 方法

- 参数分组 → `WP77_PARAMETER_GROUPING.csv`（group_id/physical_group/measurement_status/prior_range/identifiability_status）；
- 观测—参数灵敏度 → `WP77_OBSERVATION_PARAMETER_SENSITIVITY.csv`（WP68 10 行 + direction）；
- 局部 Jacobian/SVD → `WP77_LOCAL_JACOBIAN_MATRIX.csv`（3 目标 ×2 参）与 `WP77_LOCAL_SENSITIVITY_SVD.csv`
  （4 个 WP77 重算 block + WP73 引用 block）；
- posterior/profile → `WP77_ENSEMBLE_POSTERIOR.csv`（WP53 报告）、`WP77_ENSEMBLE_POSTERIOR_RECOMPUTE.csv`
  （25 点网格 Laplace 重算）、`WP77_PROFILE_LIKELIHOOD.csv`；
- Pareto → `WP77_PARETO_FRONTIER_E2.csv`（51 rows, 9 objectives flags）与 `WP77_PARETO_FRONTIER_GUIGANG.csv`；
- 两站反向 → `WP77_TWO_STATION_RESPONSE.csv` + `WP77_TWO_STATION_INVERSE_CASES.csv`；
- 独立先验固定情景 → `WP77_PRIOR_FIX_REGIMES.csv`（R0–R6，逐条给出可否打断补偿的条件）。
- 细节数字见 `WP77_SUMMARY.json`。

## 2. 负面结果（不可省略）

- 单观测 h 约束 n 而不约束 Q（post_corr 0.999）；单 Q_end 约束 n 而非 Q（WP53/WP68 原话），
  **不能把任何一个参数标为“率定成功”**。
- 联合 3 obs 后相关仍 0.961（未完全打断）；5 参复合 Jacobian 条件数 inf（rank 2/5）。
- 0/109 实测断面；n_floodplain / 土壤 / 结构物参数全无先验；外部观测（雨量计、评级曲线、
  RTK/ADCP、独立事件）全部 BLOCKED_EXTERNAL_EVIDENCE。
- WP75 的 holdout 只有 1/18 通过；WP76 的观测是 CONDITIONAL_DIAGNOSTIC。
