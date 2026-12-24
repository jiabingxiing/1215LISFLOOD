# PLAN24-R2 状态（合并后执行；每个 WP 完成时更新）

来源计划：仓库根 `PLAN24-R2：河槽拓扑水动力验证与土地覆盖驱动的糙率重构.md`（用户输入，未入库）。执行摘要：`plans/PLAN24_R2.md`。决策：`P24R2_DECISION_LOG.md`。

| WP | 状态 | 证据 / 备注 |
|---|---|---|
| MERGE-01 | DONE（PR #1 已由人工合并） | 预合并审查 `reports/merge_audit/`；merge commit `a61a244` |
| P24R2-00 | PASS | `P24R2_00_initialization.md`；`P24R2_BASELINE_LOCK.json`（28 正式文件哈希一致）；`P24R2_experiment_registry.json` |
| P24R2-01 | PASS（修复已验证）；生产路径 R02 复现 | `P24R2_01_cuda_kernel_audit.md`；22 算例 × 5 二进制；sanitizer 4 工具；E2 6 h；`tests/plan24_r2/test_kernel_audit.py` 12 passed |
| P24R2-02 | PASS | `P24R2_02_C0_reproduction.md`；C0 逐位复现（1443/1443 快照）；E_mass prod 0.002465 / fixAB 0.002614；无 NaN/负水深；`test_c0_reproduction.py` 15 passed |
| P24R2-03 | PASS | `P24R2_03_geometry_candidate_audit.md`；C2a 派生（95 格、全回填）；拓扑指标与 R1 门禁逐项一致；`test_geometry_audit.py` 9 passed |
| P24R2-04 | PASS | `P24R2_04_geometry_hydrodynamic_comparison.md`；C0/C2/C2a × {prod, fixAB} 6 run（GPU 2 串行，rc=0）；单因素门禁全部通过；C2 两站反向权衡，C2a 变化限于预期断面附近；`test_geometry_hydro.py` 10 passed |
| P24R2-05 | PASS | `P24R2_05_geometry_decision.md`；保留 C0（拒绝 C2/C2a，C3 无独立对象）；`geometry_freeze.json`；`test_geometry_decision.py` 6 passed |
| P24R2-06 | PASS | `P24R2_06_landcover_inventory.md`；37+8 文件 SHA-256 清单；域覆盖=48Q（跨带按真实 CRS 判定）；CLCD 表 OBSERVED/Esri 语义 INFERRED/许可 UNKNOWN；`test_landcover_inventory.py` 4 passed |
| P24R2-07 | PASS | `P24R2_07_landcover_crosswalk.md`；10 m 对齐子格 5×5 计数，守恒 ≤1.2e-7；两源主类一致率 73.5%；主槽保护叠加已记录；`test_landcover_fraction.py` 6 passed |
| P24R2-08 | PASS | `P24R2_08_roughness_homogenization.md`；ACC 摩阻审计 OBSERVED；微基准 18 run REPRODUCED（PAR=rms 0.017/SER=harmonic 0.032/MOSAIC=harmonic 0.007）；主方法 harmonic、对照 rms；`test_roughness_aggregation.py` 8 passed |
| P24R2-09 | PASS | `P24R2_09_roughness_scenarios.md`；R0 逐位复用；R1/R2/R3 n∈[0.025,0.15]、主槽保护、无效保持原值；R3 融合预注册条件触发；`test_roughness_scenarios.py` 7 passed |
| P24R2-10 | PASS | `P24R2_10_landcover_roughness_e2_comparison.md`；R1/R2/R3(+FIXAB) 5 run GPU 2 串行 rc=0；单因素门禁+主槽保护通过；R1 两站微幅改善、R2/R3 峰时提前但宁明 RMSE 恶化（站点权衡）；`test_roughness_e2.py` 6 passed |
| P24R2-11 | PASS | `P24R2_11_final_adjudication.md`；11 WP 全 PASS；几何保留 C0、糙率暂不替代 R0（R2/R3 站点权衡）、融合不设为默认；S11 FAIL/S12 LOCKED/E1 影子不变 |
| P24R2-12 | NOT_RUN（可选） | E1 输入域 1075×658 与 C0 几何 1075×1485 不兼容，重跑不成立；以 R1 冻结影子一致性为准（E_mass 0.001297 修正口径）；`P24R2_12_e1_shadow.md` |
| 新路线图 WP00 | PASS（等人工审查） | `BRANCH_AUDIT.md` + `MERGE_SCOPE.yaml`：624 文件 diff 审计、A/B/C/D 分类、215 测试、42+6+2+1 哈希重建、门禁未变；裁定**不整体合并**（A 类可整理 P24R2-ENG PR，C 类许可 UNKNOWN 不推 GitHub）；发现路线图 §0 与仓库进度差异（D1–D3） |
| 新路线图 WP01 | PASS | `P24R2_WP01_experiment_contract.md` + `manifests/plan24_r2/C0_C2a_EXPERIMENT_CONTRACT.json` + `C0_C2a_INPUT_DIFF.csv`：单因素门禁（仅 dem.asc 不同）、run.par/二进制/评分/算子锁定、C2a 派生谱系闭合、6h 重复性逐位一致（REP6H 13/13）+ 全事件引用 P24R2-02（1443/1443） |
| 新路线图 WP02 | PASS | `ACC_APPLICABILITY_REPORT.md` + `wp02/FROUDE_REACH_PROFILE.csv` 等：走廊主槽 p95 Fr≈0.28 亚临界、全域 Fr>1 分层归属（zuojiang 射流 + 北出口跌水 + 干湿前锋）、109 断面风险分区（OK 32/FRONT 76/CAUTION_LOCAL 1）、P23-07 ACC-FV1 证据重核、DG2 不可用记录 |
| 新路线图 WP03 | PASS | `CHANNEL_GEOMETRY_AUDIT_REPORT.md` + `wp03/CHANNEL_{CROSS_SECTION,LONGITUDINAL,WIDTH_RESOLUTION}_AUDIT.csv` + 2 图：108/109 断面有效、河宽中位 147.5 m（22.2% 断面 <3 格 → SGC 评估建议）、C2a 95 格全抬升无洪泛区意外改动、bankfull 储水 Δ −0.22 Mm³、纵剖面与 P24R2-03 一致 |
| 新路线图 WP04 | PASS | `GAUGE_OBSERVATION_OPERATOR.md` + `wp04/E2_FORCING_AUDIT.csv` + `E2_MASS_BUDGET_RECONCILIATION.md` + `E2_BOUNDARY_UNCERTAINTY.yaml`：强迫 5 分量档案（明江上游 UNKNOWN 主导）、HOO 40 候选并列（宁明距河槽 460 m）、E_mass 对账（记账口径主导、内部 1e-7）、不确定性预注册 |
| 新路线图 WP05 | PASS | `E2_GEOMETRY_COMPARISON_REPORT.md` + `manifests/plan24_r2/P24R2_WP05_geometry_comparison.json`：前置 WP01–WP04 全 PASS、官方 runner 幂等复用 6 全事件 run + 6h C2a 现场验证（rc=0）；裁定 **KEEP_BOTH_NO_DISTINCTION**（指标变化 ≤0.002 ≪ 包络）→ 保留 C0 参考几何；S11 FAIL 不变；R1/R2 本轮不启动 |
| 新路线图 WP05R | PASS（复核完成）；裁定 `STOP_C2A_EXPANSION__KEEP_CANDIDATE` | `WP05R_DECISION.md` + `WP05R_C2A_ACTIVE_CELL_ATTRIBUTION.csv` + `WP05R_CROSS_SECTION_RATING_CURVES.parquet`：95 格 66 活动（69%）、K/V 变化小（93 站点 |ΔK/K| 中位 0.96%，活动站点 ≤7%，109 断面仅 k=68 非零 ≤3.1%）；只读、无新求解器 run；`test_wp05r_activity.py` 8 passed |
| 新路线图 WP06 | **FAIL（GATE_NOT_PASSED，门禁未通过）** | `WP06_ROUGHNESS_EQUIVALENCE_REPORT.md` + `WP06_ROUGHNESS_BENCHMARK_RESULTS.csv` + `WP06_CRITERIA_EVALUATION.csv`：19 场景×44 对照 25 PASS，13/19 场景有解；SER、ANGLE_A00/A15/A30/A45、PARTIAL_WET_Qlow 6 场景无解（SER harmonic Q 误差 86%）；方向 n_x/n_y 仅差 6.9%、未成算子；**不启动 R1/R2**；`test_wp06_roughness_benchmark.py` 6 passed |
| 新路线图 WP07 | PASS（先验集合） | `WP07_CATCHMENT_FORCING_AUDIT.md` + `WP07_RAINFALL_ENSEMBLE.parquet` + `WP07_QUP_ENSEMBLE.csv` + `WP07_BOUNDARY_UNCERTAINTY.yaml` + `WP07_SHORT_WINDOW_SENSITIVITY_REPORT.md`：1270 km² 流域 D8 1272 km²，IMERG 502 mm/ERA5 180 mm；12 成员 Q 集合 100–522 Mm³/458–3788 m³/s；6h 短窗 ±20% 边界 ≤0.02 m（窗太短）；`test_wp07_catchment_forcing.py` 5 passed |
| 新路线图 WP08 | PASS；建议 WP12 | `WP08_WIDTH_RESOLUTION_AUDIT.md` + `WP08_SECTION_HYDRAULIC_GEOMETRY.csv` + `WP08_RATING_CURVE_SCALE_TESTS/`：109 断面（108 有效）全部遥感+DEM 先验；24 断面 <3 格；50m vs 12.5m |ΔK/K| 中位 9.5%、P90 23.3%、50 个 >10%（8 个 >25%）；方位角实验 1.8% / 45° 最差 8.4%；建议启动 WP12（SGC），不得调 n 掩盖；`test_wp08_section_geometry.py` 5 passed |
| 新路线图 WP09 | PASS（对账，S11 仍 FAIL） | `WP09_MASS_BALANCE_RECONCILIATION.md` + `WP09_TIME_AXIS_CONTRACT.json` + 3 账本 CSV + gap 分解：E_mass 0.002465 复现，内部 ΣR_step 3,842 m³，gap −4,919,395 m³ 完全重构（时钟漂移 0.443% 占 44%、采样差 62%、drycheck 5.9%）；门限未改；`test_wp09_mass_ledger.py` 6 passed |
| 第1批 WP10 | 只读审计完成（等人工审查） | `WP10_WP06_FAILURE_ATTRIBUTION.md` + `WP10_SCENARIO_STATUS.csv` + `WP10_T50_RAW_INTERP_AUDIT.csv` + `WP10_RUN_EVIDENCE.csv` + `wp10_manifest.json`：WP06 保持 GATE_NOT_PASSED/25 PASS；6 场景分归 NO_CONVERGENCE_COARSE(2)、FAIL_SCALAR_ERROR(3)、INVALID_COMPARISON(1)；撤回“长跑不稳态⇒阻力过大/形式不足”；t50_raw 12、t50_interp 5、翻转 7；P5/baseline 审计缺口登记；未写 NO_FEASIBLE_SCALAR；closure study 仅预注册；13 passed |
| 第1批 WP11 | 只读审计完成（等人工审查） | `WP11_SUBBASIN_CONTROL_VOLUME.md` + `WP11_PRECIPITATION_PRODUCT_AUDIT.md` + `WP11_RAINFALL_VOLUME_BALANCE.csv` + catalog + manifest：D8 159,550 格；C0 内 0；经在妙至那堪，那堪 QVAR 已覆盖；**不加 east P、不重复计入**；IMERG 原值为 mm/hr，旧两片求和双计（502.2→251.1 mm），只报告不改 C0/E2；ERA5 为 12 点再分析；FY-4A/雨量站不可用；不平均产品；13 passed |
| 第1批 WP15 | 只读审计完成（等人工审查） | `WP15_MASS_LEDGER_AND_METRIC_CONTRACT.md` + `WP15_INTERVAL_CONTRIBUTIONS.csv` + `future_event_metric_contract.yaml` + manifest：E_mass 0.002465、S11 FAIL 保留；481 区间 gap 分解闭合（误差 −2.5e-9）；时钟 −2,162,421.87、采样 −3,049,406.84、dV 舍入 +3,406.95、drycheck+clip +289,026.47；正式 V0 与旧生产账本区别；drycheck/clip 归 solver 更新；E3 契约仅预注册；13 passed |

正式门禁（全程不变）：S11 **FAIL**（E_mass 2.465e-3 > 1e-3）；S12 **LOCKED**；`allow_e1_execution=false`；E1 仅影子诊断。本阶段全部水动力结果为 `DIAGNOSTIC_ONLY`。

测试合计：`tests/plan24_r2/` **126 passed**（2026-12-21，第1批 WP10/WP11/WP15 后全量；16 个测试文件：c0_reproduction 15 / kernel_audit 12 / geometry_audit 9 / geometry_hydro 10 / geometry_decision 6 / landcover_inventory 4 / landcover_fraction 6 / roughness_aggregation 8 / roughness_scenarios 7 / roughness_e2 6 / wp05r_activity 8 / wp06_roughness_benchmark 6 / wp07_catchment_forcing 5 / wp08_section_geometry 5 / wp09_mass_ledger 6 / wp10_wp11_wp15_readonly_audit 13）。

## 2026-12-21 / 第 2 批 WP12/WP13/WP14（完成后停止，等人工审查）

| WP | 状态 | 证据 / 备注 |
|---|---|---|
| 第2批 WP12 | DIAGNOSTIC_ONLY 完成（等人工审查） | `WP12_UNGAUGED_INFLOW_ENSEMBLE.md` + `WP12_FULL_TRANSIT_SENSITIVITY.md` + `WP12_MEMBER_SUMMARY.csv`/`TRANSIT_SENSITIVITY`/`SINGLE_FACTOR_COMPARISON`/`BOUNDARY_LEDGER`/`ENSEMBLE_SPREAD` + `wp12_inflow_matrix.yaml` + `wp12_manifest.json`：1272.4 km² 无测站上游入流 12 结构成员（A SCS-CN+Nash 9+1、B 区域化 2）+5 单因素+3 组合，20 成员 240 h 全窗口 481 快照；b0=73.60 锚定 48 h、T(48)=206；不加 east P、不重复计量；全部 DIAGNOSTIC_ONLY |
| 第2批 WP13 | 只读审计 + 局部原型 DIAGNOSTIC 完成（等人工审查） | `WP13_CHANNEL_REPRESENTATION_AUDIT.md` + `WP13_ARCHITECTURE_COMPARISON.md` + `channel_section_parameter_ranges.csv` + `wp13_local_architecture_matrix.yaml` + `wp13_manifest.json`：`subgrid_channel` 与 `supergrid_channel_1d` 均 CPU-only（CUDA 源码去注释后 0 channel 词）；109 断面全 `remote_sensing_width__dem_derived_bed`；5 原型×4 架构×4 场景+confluence=84 个 CPU 局部算例；**架构可行性已验证、真实参数未识别** |
| 第2批 WP14 | 离线闭合审计完成（等人工审查） | `WP14_EFFECTIVE_RESISTANCE_CLOSURE.md` + `WP14_ROTATION_AND_DISSIPATION_AUDIT.md` + `WP14_FINE_CONVERGENCE.csv` + `WP14_PATTERN_FAMILY_SPLIT.csv` + `wp14_closure_matrix.yaml` + `wp14_manifest.json`：5 m 收敛 Q≤0.03%/h≤2.2%（t50 仅浅水 UNI_LOW 例外 30%）；M2 SPD 张量 19/19 性质 PASS，M1 θ45 丢 23.1% 非对角 → 不采用 M1；family split train 14/15、val 10/21、holdout 1/8；仅离线、未改 CUDA |

测试：新增 `test_wp12_full_transit.py`（5）、`test_wp13_channel_representation.py`（6）、`test_wp14_closure_audit.py`（4）→ `tests/plan24_r2/` 全量 **141 passed**（2026-12-21 第2批后）。
门禁不变：S11 FAIL、S12 LOCKED、E1 shadow、WP06 GATE_NOT_PASSED；全部新结果为 `DIAGNOSTIC_ONLY`，未提交。


## 2026-12-21 / PLAN24_R2 综合计划 WP16–WP24（WP16 第一阶段只读审计 + WP17–WP24 只读/离线设计，等人工审查）

| WP | 状态 | 证据 / 备注 |
|---|---|---|
| WP16-A | PASS（只读审计） | `WP16A_REPO_WORKSPACE_ASSET_AUDIT.md` + `WP16_GIT_STATE.json` + `WP16_ASSET_INVENTORY.csv`：HEAD bfc4435 / origin 同 / master a61a244 / 36 commits·1072 files；a8fa475 是祖先；工作区仅 3 未跟踪输入+1 脚本；2d_hydro_project 独立仓（main 6cd1f93）可访问，SOURCE_NOT_MOUNTED 未触发；41 assets 有哈希 |
| WP16-B | PASS（只读审计） | `config/experiments/plan24_r2/observation_role_ledger.yaml`（35 observations，0 条 INDEPENDENT_VALIDATION）+ `WP16_OBSERVATION_ROLE_LEDGER.csv` + `WP16_QZ_DEPENDENCY.csv`（19 边）：80701600 Q=BOUNDARY_CONSTRAINT / 同站 Z=CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC；80700200=FORCING 排除 |
| WP16-C | PASS（读审） | `WP16C_GUIGANG_STATION_BOUNDARY_QZ_AUDIT.md` + `WP16_SITE_BOUNDARY_RELATION.csv`：域内，距边界 11099.8 m、距注入口 33583.3 m，bci P 点源 QVAR（非水位边界）；坐标冲突 3411.3 m；无评级曲线；Q_PROVENANCE_INSUFFICIENT |
| WP16-D | CONTRACT_ONLY（未执行） | `config/experiments/plan24_r2/wp16_guigang_boundary_experiment_contract.yaml`：B0 baseline=`scen_yagi_q11500_100m_dt2p5_choff_realdem`（三处同证，非按指标挑）；B1/B2 未授权未执行；边界白名单仅 yujiang.bdy |
| WP16-E | PASS（读审） | `WP16E_GUIGANG_SAR_METADATA_AUDIT.md` + `WP16_SAR_METADATA.csv`/`WP16_SAR_TIME_EVIDENCE.csv`：10:42:22 UTC=18:42:22 CST，距洪峰 34 h 17 min 38 s（非峰值前3h；3h17m38s=14:00 钟面当 UTC 的时区混读）；valid footprint 510.95 km² |
| WP16-F | 裁定 `DUAL_ROLE_ACCEPTED_WITH_DEPENDENT_QZ`（+Q_PROVENANCE_INSUFFICIENT） | `WP16F_FIRST_PHASE_ADJUDICATION.md`：READONLY_AUDIT_COMPLETE，等人工审阅；未运行模型 |
| WP17 | `PROPAGATED_TO_OFFICIAL_E2` | `WP17_IMERG_SEMANTICS_PROPAGATION_AUDIT.md` + 3 CSV + `e2_rain_semantics_diagnostic.yaml`：E2 C0 net_rain 124.2992→35.4634 mm（rain_total 233.9031→116.9516）；E1 same error (shadow)；WP12 /2 已修正；预热/贵港/久隆 unaffected；E2 旧文件/评分未改 |
| WP18 | WP18-A+B 完成（契约） | `WP18_SAR_OBSERVATION_OPERATOR.md` + `WP18_SAR_SCENE_CATALOG.csv` + `WP18_SAR_METRIC_CONTRACT.csv`：8 景元数据、valid intersection 口径、−19..−15 dB 敏感、GF-3 新增淹没/date_only |
| WP19 | PASS | `WP19_EVENT_SITE_VALIDATION_MATRIX.md` + `event_site_validation_matrix.csv`（24 行，event×site×image） |
| WP20 | 分类/先验审查（不率定） | `WP20_REGIONAL_PARAMETER_ONTOLOGY.md` + 3 CSV + `regional_parameter_ontology.yaml`：7 层、11 特征、3 zoning |
| WP21 | 划分协议已冻结 | `WP21_CALIBRATION_VALIDATION_SPLIT.md` + `calibration_validation_split.yaml` + `WP21_LEAKAGE_DEPENDENCY_REPORT.csv`（35 条 CLEAN，0 claim） |
| WP22 | 设计/预注册 | `WP22_CHANNEL_ARCHITECTURE_LOCAL_PROTOTYPE.md` + `WP22_PROTOTYPE_MATRIX.csv` + `wp22_local_prototype_matrix.yaml`（12 原型槽，NOT_RUN） |
| WP23 | 预注册 | `WP23_EFFECTIVE_RESISTANCE_HOLDOUT.md` + `WP23_PATTERN_FAMILY_HOLDOUT_SPLIT.csv` + `wp23_holdout_protocol.yaml` |
| WP24 | 预注册（E3 NOT_OPEN） | `WP24_E3_BLIND_VALIDATION_PREREGISTRATION.md` + `wp24_e3_blind_preregistration.yaml` |

测试：新增 `tests/plan24_r2/test_wp16_wp24_governance.py`（14）→ `tests/plan24_r2/` 全量 **155 passed**（2026-12-21；141+14）。
门禁不变：S11 FAIL、S12 LOCKED、allow_e1_execution=false、E1 shadow、WP06 GATE_NOT_PASSED；全部新结果 `DIAGNOSTIC_ONLY`，未提交。WP16-D/WP22/WP23/WP24 均只预注册未执行。`WP16_WP24_GATE_INVARIANT.json` 证明 C0 8 输入哈希=baseline lock 且 0 tracked 修改。


## 2026-12-21 / PLAN24_R2 执行控制协议 P0–P7 连续执行（WP25–WP31 + WP17R；全部 DIAGNOSTIC_ONLY，未提交）

| WP | 状态 | 证据 / 备注 |
|---|---|---|
| WP25 / P0 | PASS | `WP25_WORKSPACE_CHECKPOINT.md` + `wp25_workspace_checkpoint_manifest.json`：64 未提交文件快照（2 tracked M / 62 untracked，453,842 B，全 SHA-256）；HEAD=origin/plan24-r2=bfc4435，master=a61a244，master...HEAD 0/36；未 reset/clean/stash/commit/push |
| WP17R / P1 | PASS（EXECUTED_DIAGNOSTIC；decision NEEDS_MORE_EVIDENCE） | `WP17R_E2_RAIN_SEMANTICS_DIAGNOSTIC.md` + 10 CSV + `WP17R_DEFINITION_CHECK.csv`：`P24R2-WP17R-E2-RAIN-SEM-DIAG` 240 h 481 快照 gpu2 rc=0 (123s)，只改 net_rain.rain（rain_total 233.9031→116.9516 mm；net 240h 124.2654→35.4634 / 241 行 124.2992→35.4763）；rain_m3 496.07→141.58 Mm³；E_mass 0.002465→0.001636（仍 FAIL）；站点/淹没对比；6h/48h smoke rc0；单因素门禁 PASS；旧 E2 未改 |
| WP26 / P2 | Path A `BLOCKED_SOLVER_IDENTITY`；Path B `EXECUTED_DIAGNOSTIC` | `WP26_SOLVER_IDENTITY_AND_B0_B1_CPU_PAIRING.md` + 4 CSV：B0 exe 651306… Windows PE 不能在本 Linux 跑（无 wine/qemu）→ 严格 B1 阻塞；Path B 同 Linux CPU full-double（067376…）B0_CPU_CONTROL rc0/869s vs B1_CPU rc0/869s，v_in −7.18%、v_end −3.54%、wse_peak 28.336→28.278（−0.058 m）、峰时 234 h 同；B0_CPU_CONTROL 与历史 B0 几乎一致（v_end Δ394.5 m³）但二进制不同→仅相对诊断；仅 yujiang.bdy 不同；6h smoke rc0 |
| WP27 / P3 | PASS（READONLY_REVIEW_COMPLETE） | `WP27_B1_OBSERVATION_CONSTRAINT_REVIEW.md` + 4 CSV：10500=公开公报转引（source_type HYDROLOGICAL_BULLETIN_REPORTED, method UNKNOWN_PENDING_AUDIT, 无评级曲线, 无不确定度）→ Q_PROVENANCE_INSUFFICIENT；贵港可用 Q 锚点 1 条；B0 三角 1000→11500@228h，体积 5378.4 Mm³，半峰宽 110 h；H1 仅单锚点尺度；B2 门未满足 → 不执行 |
| WP28 / P4 | PASS（READONLY_REVIEW_COMPLETE；NEEDS_REVISION_BEFORE_REUSE） | `WP28_WP12_RAIN_SEMANTICS_CONSISTENCY.md` + 5 CSV：WP12 Q_member 16/20 用 corrected IMERG，但 20/20 model net_rain 仍 C0 旧（496.0 Mm³）；锚定 17/20=206（3 偏离 P_WIDTH_X1P5 211.69 / C1 212.83 / C3 206.02）；B 用 80703400 非那堪 QVAR 但同序列重复、ledger 无 80703400 discharge；east=0 |
| WP29 / P5 | PASS（DIAGNOSTIC_ONLY） | `WP29_SAR_OBSERVATION_OPERATOR_V2.md` + 4 CSV：改 18:42:22 CST → t=234.706 h → snapshots 234/240（不是 228）；t=234 CSI .0746 (POD .662, FAR .923)，含 IoU/Precision/F1/边界距/FSS 全指标；阈值 −19..−15 CSI .0507–.0931；TN 只在 valid；0 独立验证 |
| WP30 / P6 | PASS（READONLY_SYNTHESIS） | `WP30_WP13_WP14_OFFLINE_FOLLOWUP.md` + 3 CSV：WP14 split train 14/15 (.933) → val 10/21 (.476) → holdout 1/8 (.125)；M1 不采用；WP13 84 CPU 局部 rc0，参数未识别；无新 run |
| WP31 / P7 | DESIGN_ONLY（未率定） | `WP31_REGIONAL_PARAMETERIZATION_VALIDATION_FRAMEWORK.md` + 2 CSV：7 层 hierarchy、event Q 不得用 n 补偿、区域重点、E3 NOT_OPEN |

测试：新增 `test_wp25_workspace_checkpoint.py`(3)、`test_wp17r_rain_semantics_diag.py`(5)、`test_wp26_solver_identity.py`(3)、`test_wp27_b1_obs_constraint_review.py`(4)、`test_wp28_wp31_round2.py`(4) → `tests/plan24_r2/` 全量 **174 passed**（155+19）。
本轮实际新 run：WP17R 3（2 smoke + 1 full 240h）+ WP26 Path B 3（1 smoke + 2 full 336h CPU）= 6，全部 rc=0；**无新 GPU 正式 run**。未改 C0/正式输入/评分；门禁不变：S11 FAIL、S12 LOCKED、E1 shadow、E3 NOT_OPEN、WP06 GATE_NOT_PASSED。`WP25_WP31_GATE_INVARIANT.json` 证明 C0 8 输入哈希=WP16_WP24 invariant 且门禁未变。


## 2026-12-22 / PLAN24_R2 综合计划 WP32–WP41（CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE；未提交）

| WP | 状态 | 证据 / 备注 |
|---|---|---|
| WP32 | PASS | 工作区/哈希/run index；C0 8 输入哈希与历史 E2 一致；门禁不变 |
| WP33 | PASS（CN65 损失语义 BLOCKED_SEMANTICS） | IMERG mm/hr 时间片与 rate 语义、net_rain 写入与求解器读取路径审计通过；已知解 K1–K8（15/21 满足契约、6 个 K3_10x10 口径偏差记录）；CN65_RUNOFF_TRANSFORM=BLOCKED_SEMANTICS |
| WP34 | EXECUTED_DIAGNOSTIC | R1 只改雨量语义：E_mass 0.002465→0.001636（仍 FAIL）；NSE 80704100 0.870→0.893、80704000 0.8755→0.8465；R2 CN60/80/100 敏感未验证 |
| WP35 | PASS_DIAGNOSTIC_REBUILD | 旧 WP12 20 成员全部 STALE_FOR_REVISED_RAIN_FORCING（19 个可执行成员旧 net_rain=C0，B_alpha1.0 旧目录为纯 identity 说明无求解器输入）；19 新成员重建 240h 全 rc=0（481 快照、0 NaN）；B_alpha1.0 恒等复用 R1；3/20 锚定偏离为结构性保留（P_WIDTH_X1P5 211.69 / C1 212.83 / C3 206.02）；80703400 discharge role record=MISSING_NOT_AVAILABLE；ERA5 空间掩膜不一致未解 |
| WP36 | PASS_READONLY_AUDIT | 贵港 B0 注入口为合成直线河道（不在 OSM 中心线）；B1 CPU 对（同二进制 067376…）完成；B2 BLOCKED_INSUFFICIENT_Q_PROVENANCE；新发现 five_provinces 峰日期 09-14 与站点配置 09-12 冲突 |
| WP37 | PASS_DIAGNOSTIC_ONLY | S1 真实成像 2024-09-12 18:42:22 CST = t234.706 h：CSI 0.0746 (234h) / 0.0735 (240h) / 0.0737 (状态插值)；t235 无快照 NOT_AVAILABLE；阈值敏感 0.0493–0.0914；67.1% 域 change_compare_unavailable；0 独立验证 |
| WP38 | DESIGN_ONLY | 层级部分汇聚 schema v2 + 迁移验证协议预注册（无 β 拟合）；soil/karst、drainage、tidal 三特征 MISSING；类别为启发式 |
| WP39 | PASS_LOCAL_DIAGNOSTIC_REUSE | 5 原型（CPU 局部 84 算例复用）+ 参数区间 A/P/R/K 曲线；0/109 实测断面；burn-in 冲突；B/C 无独立连接面 Q 输出 → 交换闭合未证明 |
| WP40 | PASS_OFFLINE_DIAGNOSTIC | 19 场景 × 18 个正值 n 全网格扫描（342 run 全 rc=0）：9 场景有均匀标量 oracle 解、9 个 FAIL_MODEL_FORM（卡在 P2 空间水位）、1 个 INVALID_REFERENCE（PARTIAL_WET_Qlow fine mass 0.0054）；严格 family split holdout 0/2；M2 仅数学性质通过、M3/M4 NOT_FULLY_SOLVED |
| WP41 | PASS_READONLY_SYNTHESIS | 跨区域事件矩阵、观测依赖图（0 independent_validation）、参数可辨识性缺口、最终裁定 PARTIAL_PROGRESS_WITH_BLOCKERS |

测试：全量 `tests/plan24_r2/` **214 passed**（rc=0，python 3.12，含 WP33 6、WP34 4、WP35 4、WP36 4、WP37 4、WP38 4、WP39 3、WP40 4、WP41 4 等新增测试）。
终态新 run（WP32–WP41 范围登记）= 370 个含 res.mass、rc=0（WP33 K8×2、WP34 R1+3 R2、WP35 19 新+3 smoke、WP40 342 n-scan）；WP33 K1–K7 已知解小算例在临时目录记录于 wp33_manifest（known_solution_dirs=19）。
门禁不变：S11 FAIL、S12 LOCKED、E1 shadow、E3 NOT_OPEN、WP06 GATE_NOT_PASSED；CUDA/C0 未改；未 reset/clean/commit/push。
详见 `WP32_WP41_EXECUTION_STATUS.md`、`WP32_WP41_DECISION_LOG.md`、`WP32_WP41_GATE_INVARIANT.json`。


## 2026-12-23 / PLAN24_R2 WP57–WP70 第一性原理推进轮（CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE；未提交）

| WP | 状态 | 证据 / 备注 |
|---|---|---|
| WP57 | COMPLETED_VALID | 14 条结果血缘、metric_contracts.yaml v0/v1/v2、实际 HEAD 重核 cb27440（旧 WP56 HEAD 断言过期并已记录）、E3 承诺核验、COMPLETED 四轴转译 |
| WP58 | COMPLETED_VALID | IMERG 率—深度—净雨闭环，10 条契约检查 + 9 合成序列 + 6 契约偏差归档 + time_integral_evaluator v1 |
| WP59 | COMPLETED_VALID | 5 雨型 × 11 结构（CN event/SMA-CN/MCN-TVR/GA/XAJ/karst）= 55 行；无普适最优（NOT_SUPPORTED） |
| WP60 | COMPLETED_VALID | 51 行 E2 因果响应矩阵、响应分解（两站反向 38/48）、两因素交互 |
| WP61 | COMPLETED_VALID | 44 曲线统计、单锚点零空间（volume 2.13×, peak 10500–15000, tpeak 205–258 h）、1D 传递、函数族 |
| WP62 | COMPLETED_VALID | 8 景时间线、67.1% 未观测 mask、44 hydrograph 阶段、阈值族、bootstrap、分层 |
| WP63 | COMPLETED_VALID | 解析断面、C0 互斥控制体、7 场景守恒矩阵（max exch 3.5e-10）、单接口 720 步 ledger、几何不确定性 |
| WP64 | COMPLETED_VALID | M2 缺陷 D1 平方根缩放（0.2236 vs 0.05）+ D2 offdiag=0；解析测试全过；M2_FIXED 8 场景 |
| WP65 | COMPLETED_VALID | 7 pattern family × 5 estimator = 35 面导通矩阵；无跨 family 最优 |
| WP66 | COMPLETED_VALID | 7 图连通 pattern 的 percolation/最短路径/瓶颈/规模账 |
| WP67 | COMPLETED_VALID | WP50 152 行统一比较、失败模式分类、family 外推、M2_FIXED 补充 |
| WP68 | COMPLETED_VALID | n–Q 可辨识矩阵（post_corr 0.999）、数据获取价值表 |
| WP69 | COMPLETED_VALID | 7 层本体、部分池化证据、迁移协议（NOT_EXECUTABLE）、数据需求 |
| WP70 | COMPLETED_VALID | 跨 WP 综合报告、证据矩阵、负面结果 N01–N12、外部阻塞 B01–B08、总 SHA-256 索引 |

测试：新增 43 项 → 全量 `tests/plan24_r2/` **316 passed, 1 failed**（唯一失败 = WP56 旧测试硬编码 HEAD e9f0685，commit cb27440 后过期，已在 WP57 记录，旧测试未改）；日志 logs/wp70_full_pytest.log。
门禁不变：S11 FAIL、S12 LOCKED、E1 shadow_only、E3 NOT_OPEN、WP06 GATE_NOT_PASSED；C0/CUDA/评分器零修改；未 commit/push。


## 2026-12-23 / PLAN24_R2 WP71–WP79 下一轮研究周期（Experiment Completion-Based；未提交）

| WP | 状态 | 证据 / 备注 |
|---|---|---|
| WP71 | COMPLETED_VALID | 过期 HEAD 断言修复为稳定保护不变量（golden + 7 个正反模拟全对）；`WP71_TEST_GOVERNANCE_REPAIR.md`；修复后 325 passed / 0 failed |
| WP72 | COMPLETED_VALID | 185 行产流闭合矩阵（35 场景×6 分支、11 scenario classes）、8 项审计、官方 vs 物理时间积分 166.5×；无普适结构 |
| WP73 | COMPLETED_VALID | 6 条同锚 Q(t) 分解（volume 2.13×、peak 10500–15000、t_peak 205–250）、锚点情景集、尺度归一化 Jacobian/SVD（cond 9.54/11.38/inf；5 参 rank 2/5） |
| WP74 | COMPLETED_VALID | 1D–2D 18 格原型（3 类型×6 场景）、max interface mismatch 4.63e-10 m³、收敛阶 1.59/2.06、0/109 实测断面 |
| WP75 | COMPLETED_VALID | 72 格 M2_FIXED/M3/M4 复核、holdout 1/18 通过、泄漏检查 PASS、下一可证伪假设 H-WP75-1 |
| WP76 | COMPLETED_VALID | 8 景 SAR 观测算子审计：8/8 场景合同、全部 used_for_selection → CONDITIONAL_DIAGNOSTIC、E3 NOT_OPEN |
| WP77 | COMPLETED_VALID | n–Q–几何 可辨识性：h-only rank1 cond inf、joint 3obs cond 19.17（WP53 11.38）、Pareto E2 18/51、两站反向 38/48 |
| WP78 | COMPLETED_VALID | 物理属性区域分型 10 类/9 classes、外部证据 12 项、114 行特征库、28 行本体、0 真实 β 拟合 |
| WP79 | COMPLETED_VALID | 跨 WP 裁定 7 问、证据矩阵 8 行、N71-01…N78-01 负面清单、B01–B10 外部阻塞、H-WP75-1 下一假设、SHA 索引 121 文件、FINAL_STATUS/INVARIANTS |

测试：新增 85 项（WP71 8 + WP72 10 + WP73 12 + WP74 11 + WP75 9 + WP76 14 + WP77 8 + WP78 8 + WP79 5）→ 全量 `tests/plan24_r2/` **402 passed**（`logs/wp79_full_pytest.log`）。
改动：仅修改 `tests/plan24_r2/test_wp56_production_assessment.py`（过期 HEAD 断言）与 `tests/plan24_r2/test_wp16_wp24_governance.py`（允许该受控修改）；其余为新增交付。未改 C0/正式 CUDA/官方评分器/门禁。
门禁不变：S11 FAIL、S12 LOCKED、E1 shadow_only、E3 NOT_OPEN、WP06 GATE_NOT_PASSED；未 commit/push。
