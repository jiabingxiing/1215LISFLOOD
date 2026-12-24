# WP73：多锚点边界过程与 n–Q 可辨识性图谱

- 生成 UTC：2026-12-23T13:16:11+00:00
- 依据：`PLAN24_R2_WP71_WP79_next_research_cycle.md` §5（WP73）
- `completion_status`: **COMPLETED_VALID**
- `hypothesis_status`: **SUPPORTED_WITHIN_TESTED_DOMAIN**
- `evidence_role`: **CONDITIONAL_DIAGNOSTIC**；`independent_validation = 0`
- formal_guard：S11 FAIL、S12 LOCKED、E1 shadow_only、E3 NOT_OPEN、WP06 GATE_NOT_PASSED、c0_modified=false、cuda_kernel_modified=false
- **核心声明：本 WP 不声称任何唯一真实 Q(t)；所有结果均为条件诊断。**

## 0. 结论摘要

1. 六条 Q(230 h)=10500 m³/s 严格相等的曲线，峰值 10500–15000 m³/s（1.43×）、峰时 205–250 h、总入流体积 3.01–6.41×10⁹ m³（**2.13×**）、退水时间尺度 30–343 h。单锚点是 1 个标量约束，形状自由度不可辨识。
2. 边界参数化情景集合：ONE_ANCHOR 6/6（构造上必然满足）；MULTI_ANCHOR 1/6（假设第二锚点 Q(205)=15000）；RATING_CURVE_INTERVAL 4/6（假设 Q_peak∈[9200,13800]）；TOTAL_RUNOFF_VOLUME_PRIOR 2/6（假设 V∈[4.5,6.0]×10⁹ m³）。**后三类全部是 HYPOTHETICAL，不是观测**。
3. 同求解器同物理配置：WP47 44/44 run 同一 binary sha `067376a6…`，dem/bci/rain/run.par 全同、仅 yujiang.bdy 不同。全窗 WSE 峰 28.27..28.55 (span 0.274) m；站点峰时 212..281 (span 69) h；S1 快照 28.22..28.37 (span 0.1545) m。绝不以跨求解器结果做单因素对照。
4. 灵敏度（尺度归一化，dln target / prior sd）：`q_peak_amplitude_scale`→wse_peak 0.003899、→max_wet_area 0.04609、→CSI -0.01789；`q_peak_time_shift_h`→CSI 0.01904、→max_wet_area -0.01526。
5. 尺度归一化 Jacobian/SVD：同求解器 3 参数边界 Jacobian 奇异值 [0.130029;0.0536174;0.0136285]，条件数 9.54，最弱方向为幅度–峰宽补偿；WP53 n–Q 联合 3 观测 Jacobian 奇异值 [1146.83;100.736]、条件数 11.38，而单 h_mean 观测是秩 1（post_corr=0.999）。5 参数复合 Jacobian 数值秩 2、条件数 inf（非零子空间 12.53）、近零空间维 3。
6. 「能约束」只有：单锚点标量 Q(230)=10500，以及条件性的 WSE→peak_scale 区间等；「不能唯一识别」：完整 Q(t)、峰值、峰时、体积、涨水/退水尺度、n 与 Q 的分离、河宽、河床。见 §8 与 `WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv`。

## 1. 数据来源与求解器身份（不混跨求解器单因素对照）

输入：WP47 44 条 2D 响应面运行（`WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv`、`..._RUN_TERMINALS.csv`、各 run `run_manifest.json`）；WP61 六条同锚曲线（同批 WP47 的 `yujiang.bdy`，读法同 `WP61.load_curve`：value×100=Q m³/s，1 h 采样 0–336 h）；WP53 25 点 n×Q 网格；WP68 可辨识性矩阵；WP63 几何不确定性；WP08 宽度/基准审计。

求解器身份分组（`WP73_SOLVER_IDENTITY_GROUPS.csv`）要点：

- **G1_WP47_CPU_FULL_DOUBLE**: 44 runs，`binary_sha256=067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674`，1 个 solver hash，`dem.asc/bci.bci/rain.rain/run.par` 全部同 sha，仅 `yujiang.bdy` 44 个不同；returncode 非 0=0，TERMINAL_SUCCESS=44，快照 337/337。**唯一用于 WP73 同求解器单因素诊断的组**。
- **G0_WP26_HISTORICAL_WIN_EXE** (sha 65130608…，历史 Windows PE)：不同 solver 二进制，**排除**，不做跨二进制比较（WP26 Path A BLOCKED_SOLVER_IDENTITY）。
- **G2_WP26_CPU_FULL_DOUBLE_REF**：同 binary sha 但 saveint=6 h（WP47=1 h）→ 不同采样配置，不并入 WP47 诊断。
- **G3_WP53_NUMBA_LOCAL_INERTIAL**：Numba 局部惯性 PAR 粗网格 25 点，仅用于 n–Q Jacobian block，**明确不同 solver**，不是 WP47 单因素对照。

## 2. 六条同锚 Q(t) 曲线的功能分解（`WP73_BOUNDARY_CURVE_DECOMPOSITION.csv`）

定义：`q_base=min Q`（六条均为 1000 m³/s，等于 Q(0)）；`peak_amplitude = q_peak − q_base`；`rise_duration_10pct = t_peak − t(10% amplitude)`；`rise_10_90_width` 同时给 WP61 绝对值口径（绝对 10/90% q_peak）与 above-base 口径；`recession_tau_fit` 为峰后 excess=q−q_base ≥5% amp 的 log-线性拟合 q−qb∝exp(−(t−tp)/τ)；`volume` 梯形积分；`centroid_time` 为 Q 加权时间重心；`n_local_maxima` 识别双峰（P5）。

| shape | q_peak_m3s | peak_amplitude_m3s | t_peak_h | rise_duration_10pct_h | recession_tau_fit_h | recession_fit_r2 | volume_1e9 | q_end_m3s | n_local_maxima |
|---|---|---|---|---|---|---|---|---|---|
| LATE | 14000.0 | 13000.0 | 250.0 | 114.0 | 40.440351976064115 | 0.9103819214212493 | 6.0678 | 2000.0 | 1 |
| EARLY | 15000.0 | 14000.0 | 205.0 | 76.0 | 60.61803044099028 | 0.9396309867511063 | 6.4125 | 2000.0 | 1 |
| SHARP | 12500.0 | 11500.0 | 225.0 | 28.0 | 30.472600448661606 | 0.9593416396956199 | 3.0087 | 1000.0 | 1 |
| BROAD | 10800.0 | 9800.0 | 250.0 | 93.0 | 43.86694124011383 | 0.9259137317289386 | 5.24304 | 2000.0 | 1 |
| DOUBLE | 12000.0 | 11000.0 | 210.0 | 81.0 | 68.00288238471009 | 0.8007322006367366 | 6.16374 | 2000.0 | 2 |
| SLOW | 10500.0 | 9500.0 | 230.0 | 45.0 | 342.8733203985079 | 0.9840644143473367 | 5.25924 | 8000.0 | 1 |

- 同一锚点下：峰值 10500–15000、峰时 205–250 h、体积比 **2.13×**、涨水 10%→峰 28–114 h、τ 30.5–342.9 h（P5 双峰 R²=0.80 标 POOR_FIT）。
- 结论：单锚 Q(t*) 是 1 维标量约束，完整函数自由度（峰幅/峰时/宽/退水/体积）不可辨识。

## 3. 两两差异（`WP73_CURVE_PAIRWISE_DIFF.csv`，15 对）

- 最大体积比：P2_vs_P3（2.131×，ΔV=3.40×10⁹ m³，L1=3.43×10⁹ m³）。
- 最大峰值差：P2_vs_P6（Δ=4500 m³/s）；最大峰时差：P1_vs_P2（Δ=45 h）。
- 最小/最大 mean|ΔQ|：P4_vs_P5 780 m³/s；P2_vs_P6 2923 m³/s。Pearson r 范围 0.485–0.968。
- 每行含 volume_ratio_max_min、q_peak_ratio_max_min、t_peak_abs_diff_h、l1_volume_m3、rms_diff_m3s、pearson_r 等；`same_anchor_230h=True` 全部。

## 4. 边界参数化情景集合（`WP73_ANCHOR_SCENARIO_SET.csv` / `WP73_ANCHOR_SCENARIO_SUMMARY.csv` / `WP73_CONSTRAINT_DEFINITIONS.csv`）

统一候选成员库＝六条 WP61 同锚曲线（同一组 Q(t)）。对每个 `constraint_set`（4 类）逐成员给出 `satisfies_single_anchor` / `satisfies_multi_anchor` / `satisfies_rating_curve_interval` / `satisfies_total_volume_prior` 布尔列、`satisfied`（是否通过所属 constraint_set 的判据）、`satisfied_constraints` / `violated_constraints` 列表列、`n_constraints_satisfied`。

| constraint_set | 判据（假设） | n评/6 | 通过 | 证据状态 |
|---|---|---:|---:|---|
| ONE_ANCHOR | abs(Q(230h)−10500)≤1 | 6 | 6 | 观测（公告值，provenance 不足） |
| MULTI_ANCHOR | Q(230)=10500 且 Q(205)=15000 | 6 | 1 | HYPOTHETICAL（第二锚点不存在） |
| RATING_CURVE_INTERVAL | Q_peak∈[9200,13800]（0.8–1.2×11500） | 6 | 4 | HYPOTHETICAL（rating_curve_id=null，0 条） |
| TOTAL_RUNOFF_VOLUME_PRIOR | V∈[4.5,6.0]×10⁹ m³ | 6 | 2 | HYPOTHETICAL（B0 体量先验） |

- 通过成员：RATING_CURVE_INTERVAL→P3,P4,P5,P6；TOTAL_RUNOFF_VOLUME_PRIOR→P4,P6；MULTI_ANCHOR→P2（只在假设锚点下）。
- **没有一类的 n_satisfy==1 且为观测**；仅假设第二锚点可以把等价类压到 1（且形状族不确定性仍在 WP61 family 中）。所以情形集合的作用是展示“假设能排除谁”，不是把假设当观测。

## 5. 同求解器同配置 local/full-window 诊断（`WP73_SAME_SOLVER_WINDOW_DIAGNOSTICS.csv`）

全部只取 G1（同 solver sha、同物理配置、仅 yujiang.bdy 变）的 `SINGLE_ANCHOR_EQUIVALENCE` 6 条（时间序列来自 `data/processed/plan24_r2/wp47_wse_timeseries.parquet`）：

- 全窗 0–336 h：`wse_peak_m` 28.27..28.55 (span 0.274) m；`wse_peak_t_h` 212..281 (span 69)；`max_wet_area` 126.6..157 (span 30.41) km²。
- 局部窗：EVENT 200–280 h max wse 28.27..28.55 (span 0.277)；PEAK 225–245 h 28.27..28.46 (span 0.191)；S1 快照 `wse_at_S1_t234p706h` 28.22..28.37 (span 0.1545)；`wse_at_230h` 28.13..28.41 (span 0.28)；PRE_EVENT 48–120 h p10 23.28..23.28 (span 0)。
- 局部与全窗排名不一致：Spearman(wse_peak_m, wse_at_S1)=0.600；Spearman(wse_peak_m, wse_at_230h)=0.600 → 同一组同锚曲线在全窗和局部窗口的“哪个更像”完全不同，说明不能拿单快照排序当可辨识证据。
- **跨求解器不混**：WP53（Numba）、WP26 历史 Windows（不同 sha）各自单列，绝不作为与 WP47 的单因素对照。

## 6. 灵敏度矩阵（`WP73_SENSITIVITY_MATRIX.csv`，`WP73_SENSITIVITY_GAPS.csv`）

行＝(边界参数, 目标)；`target_category` ∈ WATER_LEVEL / DISCHARGE / FLOOD_EXTENT / MASS_LEDGER；列=`sensitivity_per_unit`、`scale_normalized_sensitivity`（dln y per prior sd）、method、evidence_grade、solver_group_id。3 个可估参数（WP47 同求解器）：
- q_peak_amplitude_scale (prior sd .15)：→wse_peak 0.003899、→max_wet_area 0.04609、→CSI -0.01789；
- q_peak_time_shift_h (sd 9 h)：→CSI 0.01904、→max_wet_area -0.01526；对 wse_peak 0；
- hydrograph_width_scale (sd .214)：见 CSV。
不能估的（`WP73_SENSITIVITY_GAPS.csv`）：q_base（所有 44 run 恒 1000，无 sweep）、recession_tau_scale、rise_duration 独立分量；river_width、riverbed、n_scale 无贵港同求解器 sweep（仅 WP53/WP63 条件证据）。

## 7. 尺度归一化 Jacobian/SVD 与参数相关性（`WP73_JACOBIAN_SVD.csv`, `..._SPECTRUM.csv`, `..._VECTORS.csv`, `WP73_PARAMETER_CORRELATION.csv`）

**Block B1（WP47 同求解器 3 参数，经验，scale-normalized）**：参数 q_peak_amplitude_scale/t_peak_shift_h/hydrograph_width_scale；奇异值 [0.130029;0.0536174;0.0136285]，条件数 9.54，数值秩 3。最弱方向 loading=[0.795244, 0.173129, -0.581045] → **幅度–峰宽补偿**（列余弦 0.964）。
**Block B2（WP53 单 h_domain_mean 观测 n–Q，秩 1）**：奇异值 [1128.68;0]，条件数 inf，近零空间维 1，近零方向 [[0.342291, 0.939594]] → dlnQ/dlnn≈2.75。
**Block B3（WP53 联合 3 观测 n–Q）**：奇异值 [1146.83;100.736]，条件数 11.38；复现 WP53 报告值 [1146.83,100.74]/11.38。
**Block B4（5 参数复合，SVD 诊断）**：参数 [n_scale, q_peak_amplitude_scale, q_peak_time_shift_h, river_width_scale, riverbed_shift_m]；奇异值 [0.519237;0.0414404;5.63194e-17;2.64283e-18;2.5607e-19]；数值秩 2，近零空间维 3，条件数 inf（非零子空间 12.53）；近零空间主参数 n_scale;q_peak_amplitude_scale;river_width_scale;riverbed_shift_m。**注意**：n、width、bed 列由 Manning 一阶弹性（3/5）与垂向基准 ±0.26 m 拼成，是 SEMI_ANALYTIC_COMPOSITE_DIAGNOSTIC，不是单因素实验；其秩 2 体现“n、Q 幅值、河宽、河床只通过同一过水断面方向补偿”。
参数相关性（`WP73_PARAMETER_CORRELATION.csv`）：WP53 单 h_domain_mean n–q **0.99936**；Q_end −0.540；Q3600 −0.905；joint 3obs 0.9608；WP47 2D 响应面 Q_peak_input–wse_peak 0.999、shift–CSI 0.784、amp–CSI −0.585；同锚 6 条 wse_peak_t–wse_at_S1 **−0.990**；B1 列余弦 amp–width 0.964；B4 列余弦触 0.95 的多对见表。

## 8. 现有观测能约束的 vs 不能唯一识别的（`WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv`）

**能约束（CONSTRAINED_BY_EXISTING_OBSERVATIONS）**：只有 ① 单锚点 Q(230h)=10500 m³/s 一个标量（公告值，provenance 不足）；② 条件性/模型内的 WSE→peak_scale 剖面（peak_scale 0.988–1.012 仅在假设 WSE±0.01 m 下）；③ WP53 合成 h_domain_mean→n 的 93% 方差缩减（条件于 Q 固定）以及 joint 3obs 才同时约束 n、Q（post corr 仍 .961）；④ 假设性 volume/rating interval 只能部分留下 2/6、4/6。
**不能唯一识别**：完整 Q(t)、峰值幅度、峰时、总入流体积、涨水历时、退水时间尺度、n–Q 的分离（post_corr 0.999）、河宽、河床（0/109 实测）等。**不得把任一条当作真实 Q(t)。**

## 9. 解锁条件

要打破补偿：≥2 个独立时刻 Q 锚点 + 原始测验—评级曲线 + 实测断面（测深）+ 传播时间约束（同 WP61）；以及独立事件另测。当前 external_evidence_status=BLOCKED，independent_validation_status=NONE，production_status=NOT_CANDIDATE，generalization_status=NOT_TESTED。

## 10. 文件索引

- `WP73_BOUNDARY_CURVE_DECOMPOSITION.csv`, `WP73_CURVE_PAIRWISE_DIFF.csv`
- `WP73_ANCHOR_SCENARIO_SET.csv`, `WP73_ANCHOR_SCENARIO_SUMMARY.csv`, `WP73_CONSTRAINT_DEFINITIONS.csv`
- `WP73_SOLVER_IDENTITY_GROUPS.csv`, `WP73_SAME_SOLVER_WINDOW_DIAGNOSTICS.csv`
- `WP73_SENSITIVITY_MATRIX.csv`, `WP73_SENSITIVITY_GAPS.csv`
- `WP73_JACOBIAN_MATRIX.csv`, `WP73_JACOBIAN_SVD.csv`, `WP73_JACOBIAN_SVD_SPECTRUM.csv`, `WP73_JACOBIAN_SVD_VECTORS.csv`
- `WP73_PARAMETER_CORRELATION.csv`, `WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv`
- `scripts/plan24_r2/24r2_wp73_boundary_identifiability_v2.py`, `tests/plan24_r2/test_wp73_identifiability.py`, `manifests/plan24_r2/wp73_manifest.json`, `logs/wp73_run.log`
