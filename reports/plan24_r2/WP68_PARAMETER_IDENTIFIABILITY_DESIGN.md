# WP68：多观测参数可辨识性与实验设计

生成 UTC：2026-12-23T09:01:10+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（单观测下 n–Q 强补偿不可辨识）
- evidence_role: `CONDITIONAL_DIAGNOSTIC`；independent_validation=0

## 1. 可辨识性矩阵（`WP68_IDENTIFIABILITY_MATRIX.csv`）

由 WP53 的 25 点 n×Q 精确局部求解器 + Sobol/Morris 结果派生：
- `h_domain_mean_only`：var_reduction_n=0.930 / q=0.069，post_corr=0.999 → **N_CONSTRAINED_Q_NOT**；
- `Q_end_only`：n 99.5% / q 0.15% → **Q_CONSTRAINED_N_NOT**；
- `joint_3obs_h_Qend_Q3600`：99.9%/98.5%，post95 area=0.045% 先验 → **BOTH_CONSTRAINED**（残余相关 0.96）；
- 贵港响应面 surrogate：wse_peak 的 sobol_ST peak_scale≈1.0；CSI 的 shift_h ST≈0.64。

## 2. 数据获取价值（`WP68_DATA_ACQUISITION_VALUE.csv`）

加一个水位站只约束 n 不约束 Q；加一个流量时序只约束 Q；联合观测才会同时约束两参数；测断面/雨量计/SAR 的可约束对象与缺口。

## 3. 关键限定

- **不得把 WP53 合成数据的 0.045% 不确定性椭圆结论当作真实案例结果**：必须用真实数据的误差模型重新计算；
- 观测设计为「最有信息增益的外部数据需求清单」，不是新数据已获得。
