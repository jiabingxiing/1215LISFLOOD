# WP75：M2/M3/M4 粗网格阻力闭合的完整复核

生成 UTC：2026-12-23T13:19:14+00:00；分支 plan24-r2；HEAD 8ad5a66（工作区未提交）。

- completion_status: **COMPLETED_VALID**（全部有效矩阵已按计划完成）
- hypothesis_status: **NOT_SUPPORTED_WITHIN_TESTED_DOMAIN**（“当前局部闭合足够”未获支持）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0
- 结论：**当前局部闭合均不足**（详见 §6 与 `WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md` H-WP75-1）

## 1. 5 m 细网格参考冻结（`WP75_REFERENCE_FREEZE.json`）

冻结先于任何 WP75 比较读取；主键 `freeze_id=WP75-REFERENCE-FREEZE-v1`。

- 5 m 参考：WP14 5 m convergence suite（LISFLOOD-FP 8.3 CUDA，binary sha `e076598c…`），scenarios = UNI_LOW/PAR/SER/ANGLE_A45，dx=5 m，240×120，1200×600 m。其余 15 场景无 5 m 数据 → 不能声称 5 m 收敛，仅用 WP06 10 m 参考。
- 时间步：initial_tstep=0.166667 s，CFL=0.7，dt=min(initial_tstep, CFL·dx/√(g·Hmax))；sim_time=7200 s，saveint=300 s（25 帧），massint=10 s，depththresh=1e-3 m；实测 coarse n_steps=43200。
- 收敛判据（WP75-CONV-5M-v1，预注册）：|x5−x10|/|x10| ≤ 阈值 且 steady_5m=True；Q≤1%，h≤5%，t50≤5%。
- 评价脚本版本：eval bundle = `WP50-evaluator-v1+WP75-reverification-v1`；sha256 在 freeze JSON 的 `evaluation_script_version.file_sha256`（含 24r2_wp50_m0_m4_matrix.py、closures.py、metrics.py、12_evaluate.py 等）。

### 1.1 5 m 收敛结果（WP14_FINE_CONVERGENCE.csv 原样复核）

| scenario | Q_rel_diff | h_rel_diff | t50_rel_diff | steady_5m | converged_Q | converged_h | converged_t50 | converged_all |
|---|---|---|---|---|---|---|---|---|
| UNI_LOW | 0.0002661 | 8.563e-05 | 0.3007 | True | True | True | False | False |
| PAR | 7.869e-05 | 0.02179 | 0.02008 | True | True | True | True | True |
| SER | 0.00017 | 0.008835 | 0.004326 | True | True | True | True | True |
| ANGLE_A45 | 8.544e-05 | 0.002426 | 0.001655 | True | True | True | True | True |

- 3/4 全通过（PAR/SER/ANGLE_A45）；UNI_LOW 的 t50_rel_diff=0.3007 > 0.05 → **UNI_LOW t50 参考不收敛**，该行 P4 的 t50 依据不成立 → 单独列入 `WP75_INVALID_REFERENCES.csv`（T50_REFERENCE_NOT_CONVERGED）；UNI_LOW 的 Q/h 仍收敛。
- 参考有效性判据：fine_mass_closure ≤ 1e-3 且 steady（|dV(600s)|/V<0.01）。`PARTIAL_WET_Qlow` fine_mass_closure=0.005356>1e-3 → `INVALID_REFERENCE`（WP40/WP50 一致，WP75 复核 9/9 方法行）。

## 2. M2_FIXED 数值单元测试（`WP75_M2_FIXED_UNIT_TESTS.csv`）

共 18 条，全部 pass=True；按类：

| category | n_tests | n_pass |
|---|---|---|
| offdiag | 8 | 8 |
| rotation | 4 | 4 |
| scale | 6 | 6 |

关键数值（均来自该 CSV 的 expected/observed 列）：
- scale: uniform n=0.05 → n_face=0.05（不是旧式 1/√T 的 0.2236，差 4.472×）；n_scale=2 → n_face ×2；q 对 K 线性、h 的指数 5/3。
- offdiag: θ=45° 时 Txy=1.0；g=(1,0) → qy=Txy=1.0（去掉 Txy 后差 1.0）；有限差分 ∂qx/∂gy=Txy；对称、耗散非负。
- rotation: 旋转协变残差 max=0（q(θ; Rθe_x)=Kt·e_θ），R T Rᵀ=T(φ) 残差 0。
- 历史 M2_TENSOR = IMPLEMENTATION_DEFECT（D1 平方根缩放 + D2 非对角被乘 0），不是 M2 理论判决；M2_FIXED 用 n_eff=n_scale/T 并保留 Txy（数值上已入通量；见上）。

## 3. M3 face-conductance 全矩阵（`WP75_M3_FACE_CONDUCTANCE_MATRIX.csv`）

130 行 = 4 个维度 × 5 估计量 × 23 个 case；维度 = series_parallel(7 拓扑) + direction(7 角度) + wet_dry(5 湿润情形) + depth_dependence(7 深度)。

| dimension | n_rows | n_pass | exact_min | exact_max |
|---|---|---|---|---|
| depth_dependence | 35 | 28 | 1.984 | 201.6 |
| direction | 35 | 5 | 16.67 | 30 |
| series_parallel | 35 | 12 | 11.46 | 30 |
| wet_dry | 25 | 7 | 1.557e-06 | 50 |

| dimension | estimator | best_median_rel_err |
|---|---|---|
| depth_dependence | ARITH_K | 2.014e-15 |
| direction | HARMONIC_K | 0.1921 |
| series_parallel | HARMONIC_K | 0.08036 |
| wet_dry | HARMONIC_K | 0.5899 |

- series_parallel：无单一估计量跨 7 个拓扑（HARMONIC 只在串联族精确、ARITH 只在并联族精确）→ 标量面导通不足。
- direction：条纹法向角 0→90°，exact_K 16.667→30.000（方向依赖，1.8×）；没有估计量在 7 个角度都过关。
- wet_dry：随机湿润 25%/50% 的 exact_K≈0（不贯通）/ 70.8% 才 17.9，说明**连通阈值**不是局部平均能表达；湿带 W2 exact_K=4.167。
- depth_dependence：uniform depth 0.25→4 m 的 exact_K 拟合 log–log 斜率=1.6667（=5/3，h^{5/3} 的 Manning 深度权重）；混合深度 series/parallel 不同，说明深度必须进入面导率。

## 4. M4 graph connectivity / multi-channel 矩阵（`WP75_M4_GRAPH_CONNECTIVITY_MATRIX.csv`）

14 行 = 7 pattern × 2 flow_direction(x,y)，逐 pattern 列：n_nodes=576、n_edges、n_low_nodes、n_blocked_nodes、blocked_fraction、n_components、n_percolating_components、percolates、shortest_path_steps、bottleneck_K、graph_eff_K_if_perc、mean_degree_low、max_degree_low。

- 规则列（每行）：node_rule = 5 m fine cell, low node if n≤0.05; edge_rule = 4-neighbour undirected; direction_rule = x: col0→col nx−1 / y: row0→row ny−1; blocking_rule = BLOCK_HIGH_N_NODE (n>0.05 removed); disconnect_rule = 无 4 邻接 low 通路则 graph_eff_K_if_perc=0。
- 与 WP66 对照：x 向 percolates 一致率=100.00%，n_components 一致率=100.00%；方向差异出现（PARALLEL_STRIPE x=False y=True；SERIES_STRIPE x=True y=False）。
- 例：CHANNEL_BREAK n_components=2、percolates=False → graph_eff_K=0（局部标量/张量给有限导率）；CHECKERBOARD n_edges=0（4 邻接不连通，棋盘只对角相邻）。

## 5. Pattern-family split 与 leakage check（`WP75_PATTERN_FAMILY_SPLIT.csv`）

- 采用 WP40 family-level split：train = UNIFORM/PARALLEL_STRIPE/SLOPE_VARIANT/FLOW_ROTATION；validation = OBLIQUE_STRIPE/WET_DRY_FRONT；holdout = SERIES_STRIPE/CHECKERBOARD；另列 WP65 7 个合成 pattern family 的 split。
- **leakage check 全过**：families_spanning_multiple_splits=0，scenarios_in_multiple_families=0，wp50_matrix_vs_yaml_mismatch=0，19/19 场景全覆盖；
- 旧 WP14 split 有 1 个泄漏族 OBLIQUE_STRIPE（ANGLE_A45 在 holdout、其余角度在 validation → 7 个角度跨 split）；WP40 把整个 OBLIQUE_STRIPE 移入 validation → 泄漏=0。

## 6. 主复核矩阵（`WP75_CLOSURE_REVERIFICATION_MATRIX.csv`）

- **72 行 = 9 方法 × 8 family（split 由 family 唯一决定）**；列：n_scenarios, n_valid_ref, n_invalid_ref, n_t50_reference_invalid, n_pass, pass_rate_valid, Q_rel_err_median/max, WSE_rmse_m_median, velocity_rmse_ms_median, t50_rel_err_median, mass_closure_median, mass_imbalance_median, dissipation_rel_err_median, wetdry_wet_fraction_rmse_median, rotation_covariance_residual/status, method_status, provenance。
- 全体：n_valid_ref=162，n_pass=18（原始 WP50 8 方法 16/144 逐位复现；M2_FIXED 补全 19 场景后 2/19；合计 9 方法 18/162）。按 t50 参考审计后 n_eligible=153，n_pass=10。
- **holdout：18 个有效 (method,scenario) 对仅 1 个 PASS** → 没有任何方法通过两个 holdout family；solo pass 来自 M4_MULTICHANNEL 的 MOSAIC。

### 6.1 holdout pass count by method

M0_HARMONIC=0, M0_RMS=0, M0_ARITHMETIC=0, M0_ORACLE=0, M1_DIAGONAL=0, M2_TENSOR=0, M2_FIXED=0, M3_POROSITY=0, M4_MULTICHANNEL=1

### 6.2 method × split 的 PASS 数

| method | train | validation | holdout |
|---|---|---|---|
| M0_HARMONIC | 2 | 0 | 0 |
| M0_RMS | 2 | 0 | 0 |
| M0_ARITHMETIC | 2 | 0 | 0 |
| M0_ORACLE | 2 | 0 | 0 |
| M1_DIAGONAL | 2 | 0 | 0 |
| M2_TENSOR | 0 | 0 | 0 |
| M2_FIXED | 2 | 0 | 0 |
| M3_POROSITY | 2 | 1 | 0 |
| M4_MULTICHANNEL | 2 | 0 | 1 |

### 6.3 holdout 指标（中位数，随主矩阵；每 method 的 holdout 2 场景）

| method | n_valid | n_pass | Q | WSE | vel | t50 | mass | diss | wet | rot |
|---|---|---|---|---|---|---|---|---|---|---|
| M0_ARITHMETIC | 2 | 0 | 0.177 | 0.2918 | 0.1476 | 0.08442 | 0.0129 | 0.2945 | 0.03311 | 0 |
| M0_HARMONIC | 2 | 0 | 0.4052 | 0.7529 | 0.2345 | 0.1486 | 0.001049 | 0.4979 | 0.05391 | 0 |
| M0_ORACLE | 2 | 0 | 0.3878 | 0.6772 | 0.2202 | 0.1271 | 0.002174 | 0.4869 | 0.04945 | 0 |
| M0_RMS | 2 | 0 | 0.01152 | 0.1215 | 0.09329 | 0.07891 | 0.0008979 | 0.1116 | 0.02932 | 0 |
| M1_DIAGONAL | 2 | 0 | 0.4052 | 0.7529 | 0.2345 | 0.1486 | 0.001049 | 0.4979 | 0.05391 | 0.4472 |
| M2_FIXED | 2 | 0 | 0.01151 | 0.1028 | 0.08038 | 0.02295 | 0.0009024 | 0.1403 | 0.03623 | 0 |
| M2_TENSOR | 2 | 0 | 0.2344 | 1.067 | 0.3701 | 0.9175 | 0.0126 | 0.2178 | 0.1185 | 0 |
| M3_POROSITY | 2 | 0 | 9.04e-05 | 0.03924 | 0.05613 | 0.02183 | 5.515e-05 | 0.02199 | 0.03196 | 0 |
| M4_MULTICHANNEL | 2 | 1 | 0.007287 | 0.07063 | 0.05979 | 0.01562 | 0.0008911 | 0.09099 | 0.03623 | 0 |

### 6.4 其它指标口径（已进主矩阵列）
- WSE：WSE=z+h；z 为细格 5×5 算术均值，WSE RMSE 与 h_rmse_m 数值相等（重跑校验 max|差|=2e-16）。
- velocity：cell-wise u=|q|/h 对 5×5 block-mean 细参考的 RMSE（m/s，湿格 h>0.01 m）。
- dissipation：D* = Σ_faces g n_face² |q|³ / h_flow^{10/3} · dx²（LISFLOOD fp_acc 的 h_flow 约定），report `dissipation_rel_err=|D_c−D_f|/D_f`。
- rotation covariance：canonical Kt=3,Kn=1 的 max relative Frobenius 残差（0=协变，scalar=0 是各向同性平凡）。
- wetting/drying：25 帧 wet-area fraction (h>1e-3 m) 对 10 m 细参考的 RMSE。
- t50 = 达到 50% 末态 Q 的时刻（WP06/WP50 的 time-to-steady 度量），另有 t50_snap 原 300 s 档。

## 7. 无效 / 未收敛参考（`WP75_INVALID_REFERENCES.csv`，单独列出、永不计数）

共 18 行（含 summary）：
- `PARTIAL_WET_Qlow` → INVALID_REFERENCE（fine_mass_closure=0.005356 >1e-3）；9/9 方法行 ref_valid=False，从所有 pass 统计中剔除。
- `UNI_LOW` → T50_REFERENCE_NOT_CONVERGED（t50_rel_diff=0.3007 >0.05）；原 WP50 16 PASS 中有 7 行是 UNI_LOW（t50 参考不能作数）→ 审计后 PASS=10/153（不改变任何 holdout 结论）。
- 其他 15 场景 → 5M_CONVERGENCE_NOT_AVAILABLE（未检验，不是 invalid；只用 10 m 参考）。

## 8. 失败归因（`WP75_FAILURE_ATTRIBUTION.csv`）

72 行：METHOD_TOTAL（9）+ METHOD_FAMILY（有失败的方法×family）。主导失败模式按 P1(Q)→P2(WSE)→P3(mass)→P4(t50/peak) 的先后分类。
| method | n_valid | n_pass | n_fail | dominant_failure_mode | dominant_count |
|---|---|---|---|---|---|
| M0_HARMONIC | 18 | 2 | 16 | MODEL_FORM_ERROR_WSE | 8 |
| M0_RMS | 18 | 2 | 16 | MODEL_FORM_ERROR_WSE | 10 |
| M0_ARITHMETIC | 18 | 2 | 16 | MODEL_FORM_ERROR_WSE | 7 |
| M0_ORACLE | 18 | 2 | 16 | MODEL_FORM_ERROR_WSE | 8 |
| M1_DIAGONAL | 18 | 2 | 16 | MODEL_FORM_ERROR_WSE | 8 |
| M2_TENSOR | 18 | 0 | 18 | MODEL_FORM_ERROR_WSE | 9 |
| M2_FIXED | 18 | 2 | 16 | MODEL_FORM_ERROR_WSE | 7 |
| M3_POROSITY | 18 | 3 | 15 | MODEL_FORM_ERROR_Q | 7 |
| M4_MULTICHANNEL | 18 | 3 | 15 | MODEL_FORM_ERROR_WSE | 6 |

- 主导为 MODEL_FORM_ERROR_WSE（P2 空间 WSE RMSE >0.05 m）-> 不是 Q 调不出来，而局部代数量不能表达空间水位；
- M2_TENSOR 全行为 IMPLEMENTATION_DEFECT（不可当理论否定）；M2_FIXED 仍 holdout 0/2；
- 结构性归因：所有局部闭合缺“子网格连通/路径/瓶颈”（见 H-WP75-1）。

## 9. 下一步与治理

- 下一可证伪结构假设：`WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md` → **H-WP75-1 连通性感知 face conductance（subgrid graph min-cut）**；预测 holdout 2/2 且 WSE 中位降≥30%（现 M4 0.07063 m）。
- 不改正式 CUDA/solver/评分；S11=FAIL, S12=LOCKED, E1=shadow_only, E3=NOT_OPEN, WP06=GATE_NOT_PASSED 保持；c0_modified=false, cuda_kernel_modified=false；independent_validation=0。
- 证据复用声明：主矩阵 = WP75 重跑（9 方法 ×19 场景，WP50 evaluator 口径，对 WP50 152 行逐位一致 0 差）+ WP64 M2_FIXED 补全（原 8 场景一致）+ WP65/WP66/WP67 原表（M3/M4 解析矩阵原样重算）。

## 10. 文件
- reports/plan24_r2/WP75_REFERENCE_FREEZE.json
- reports/plan24_r2/WP75_M2_FIXED_UNIT_TESTS.csv
- reports/plan24_r2/WP75_M3_FACE_CONDUCTANCE_MATRIX.csv
- reports/plan24_r2/WP75_M4_GRAPH_CONNECTIVITY_MATRIX.csv
- reports/plan24_r2/WP75_PATTERN_FAMILY_SPLIT.csv
- reports/plan24_r2/WP75_CLOSURE_REVERIFICATION_MATRIX.csv
- reports/plan24_r2/WP75_INVALID_REFERENCES.csv
- reports/plan24_r2/WP75_FAILURE_ATTRIBUTION.csv
- reports/plan24_r2/WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md
- reports/plan24_r2/WP75_CLOSURE_REVERIFICATION.md
- scripts/plan24_r2/24r2_wp75_closure_reverification.py; tests/plan24_r2/test_wp75_closure_reverification.py; manifests/plan24_r2/wp75_manifest.json; logs/wp75_run.log; reports/plan24_r2/WP75_RERUN_DIAGNOSTICS.csv; src/lfp/plan24_r2/wp75_metrics.py
