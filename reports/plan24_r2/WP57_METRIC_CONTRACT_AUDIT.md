# WP57：证据血缘、评分合同、运行与观测证据复核

生成时间（UTC）：2026-12-23T09:03:48+00:00  
分支：`plan24-r2`  
实际 HEAD：`cb27440943b807a90f37177958b49a845f48695a`  
origin/plan24-r2：`e9f06857b274ed588c59bd625d946e3fea82f9e8`  
master：`a61a24481f05c34ae127a74b35a90b5cf007b054`

- `completion_status`: **COMPLETED_VALID**（证据索引/合同审计全部执行）
- `hypothesis_status`: `SUPPORTED_WITHIN_TESTED_DOMAIN`（审计命题：既有结果可溯源、两类 E_mass 口径可区分）
- `evidence_role`: `DIAGNOSTIC`；`independent_validation`: 0；未改任何正式门禁

## 1. 实际 git 血缘（不得沿用旧报告的 SHA 断言）

- 实际 HEAD `cb27440943b807a90f37177958b49a845f48695a`，origin/plan24-r2 `e9f06857b274ed588c59bd625d946e3fea82f9e8`，ahead=1 behind=0；merge-base with master = `a61a24481f05c34ae127a74b35a90b5cf007b054`。
- HEAD 提交：`PLAN24-R2 Experiment Completion-Based: complete WP42-WP56 research and audits`（author=dsh-agent，date=Wed Dec 23 13:55:06 2026 +0800）。
- **旧报告断言已过时**：`WP56_FORMAL_INVARIANTS_AND_GATES_AUDIT.csv` 写 `git_HEAD_unchanged_e9f0685` 且 `PLAN24_R2_COMPLETION_BASED_FINAL_REPORT.md` 写 “HEAD e9f0685 未移动、全程无 commit”；该断言在报告写就时为真，但随后用户侧创建了 commit `cb27440`，当前实际 HEAD 已前移 1 个 commit。WP57 以实际 HEAD 重新基线化。
- 工作区：tracked diff = 0 文件（应为 0）；未跟踪 = ['.workbuddy/memory/2026-12-19.md', 'PLAN24_R2_WP57_WP70_first_principles_roadmap.md', 'config/experiments/plan24_r2/metric_contracts.yaml', 'manifests/plan24_r2/wp57_manifest.json', 'manifests/plan24_r2/wp58_manifest.json', 'manifests/plan24_r2/wp59_manifest.json', 'manifests/plan24_r2/wp60_manifest.json', 'manifests/plan24_r2/wp61_manifest.json', 'manifests/plan24_r2/wp62_manifest.json', 'manifests/plan24_r2/wp63_manifest.json', 'manifests/plan24_r2/wp64_manifest.json', 'manifests/plan24_r2/wp65_manifest.json', 'manifests/plan24_r2/wp66_manifest.json', 'manifests/plan24_r2/wp67_manifest.json', 'manifests/plan24_r2/wp68_manifest.json', 'manifests/plan24_r2/wp69_manifest.json', 'manifests/plan24_r2/wp70_manifest.json', 'reports/plan24_r2/WP57_COMPLETED_TRANSLATION.csv', 'reports/plan24_r2/WP57_E3_COMMITMENT_VERIFY.json', 'reports/plan24_r2/WP57_EVIDENCE_LINEAGE.csv', 'reports/plan24_r2/WP57_GIT_LINEAGE.json', 'reports/plan24_r2/WP57_METRIC_CONTRACT_AUDIT.md', 'reports/plan24_r2/WP57_OBSERVATION_ROLE_AUDIT.csv', 'reports/plan24_r2/WP57_SUBHOUR_KNOT_AUDIT.csv', 'reports/plan24_r2/WP58_CONTRACT_DEVIATIONS.csv', 'reports/plan24_r2/WP58_CONTRACT_MATRIX.csv', 'reports/plan24_r2/WP58_GRANULE_PARSE.json', 'reports/plan24_r2/WP58_RAIN_CHAIN_LEDGER.csv', 'reports/plan24_r2/WP58_RAIN_NET_RAIN_CLOSURE.md', 'reports/plan24_r2/WP58_RAIN_SEQUENCE_SYNTHETIC.csv', 'reports/plan24_r2/WP58_SCALE_ACCUMULATION.csv', 'reports/plan24_r2/WP59_RUNOFF_STRUCTURE_COMPARISON.md', 'reports/plan24_r2/WP59_RUNOFF_STRUCTURE_MATRIX.csv', 'reports/plan24_r2/WP59_STRUCTURE_SUMMARY.csv', 'reports/plan24_r2/WP60_CAUSAL_RESPONSE_MATRIX.csv', 'reports/plan24_r2/WP60_E2_CAUSAL_RESPONSE_MATRIX.md', 'reports/plan24_r2/WP60_RESPONSE_DECOMPOSITION.csv', 'reports/plan24_r2/WP60_TWO_FACTOR_INTERACTION.csv', 'reports/plan24_r2/WP61_ANCHOR_NULLSPACE.csv', 'reports/plan24_r2/WP61_BOUNDARY_CURVE_STATS.csv', 'reports/plan24_r2/WP61_BOUNDARY_FAMILY_COMPARISON.csv', 'reports/plan24_r2/WP61_BOUNDARY_IDENTIFIABILITY_TRANSFER.md', 'reports/plan24_r2/WP61_NULLSPACE_SUMMARY.json', 'reports/plan24_r2/WP61_RIVER_NETWORK_CONNECTION.csv', 'reports/plan24_r2/WP61_TRANSFER_1D.csv', 'reports/plan24_r2/WP62_SAR_BOOTSTRAP_SUMMARY.csv', 'reports/plan24_r2/WP62_SAR_MASK_ACCOUNTING.csv', 'reports/plan24_r2/WP62_SAR_PHASE_BY_HYDROGRAPH.csv', 'reports/plan24_r2/WP62_SAR_SCENE_TIMELINE.csv', 'reports/plan24_r2/WP62_SAR_SPATIOTEMPORAL_UNCERTAINTY_OPERATOR.md', 'reports/plan24_r2/WP62_SAR_STRATIFIED_METRICS.csv', 'reports/plan24_r2/WP62_SAR_THRESHOLD_FAMILY.csv', 'reports/plan24_r2/WP63_1D2D_CONSERVATION_ROUND2.md', 'reports/plan24_r2/WP63_ANALYTIC_SECTION_TESTS.csv', 'reports/plan24_r2/WP63_ARCHITECTURE_COMPARISON.csv', 'reports/plan24_r2/WP63_CONTROL_VOLUME_ACCOUNTING.csv', 'reports/plan24_r2/WP63_GEOMETRY_UNCERTAINTY.csv', 'reports/plan24_r2/WP63_SCENARIO_MATRIX.csv', 'reports/plan24_r2/WP63_SINGLE_LINK_EXCHANGE_LEDGER.csv', 'reports/plan24_r2/WP64_M2_DEFECT_DIAGNOSIS.csv', 'reports/plan24_r2/WP64_M2_FIXED_VALIDATION.csv', 'reports/plan24_r2/WP64_M2_IMPLEMENTATION_FIX.md', 'reports/plan24_r2/WP64_ROTATION_COVARIANCE.csv', 'reports/plan24_r2/WP64_TENSOR_ANALYTIC_TESTS.csv', 'reports/plan24_r2/WP65_FACE_CONDUCTANCE_MATRIX.csv', 'reports/plan24_r2/WP65_FACE_CONDUCTANCE_PIVOT.csv', 'reports/plan24_r2/WP65_M3_FACE_CONDUCTANCE.md', 'reports/plan24_r2/WP66_M4_GRAPH_CONNECTIVITY_MATRIX.csv', 'reports/plan24_r2/WP66_M4_MULTICHANNEL_GRAPH.md', 'reports/plan24_r2/WP67_EXTRAPOLATION_BY_FAMILY.csv', 'reports/plan24_r2/WP67_FAILURE_MODE_CLASSIFICATION.csv', 'reports/plan24_r2/WP67_M0_M4_UNIFIED_COMPARISON.md', 'reports/plan24_r2/WP67_M2_FIXED_SUPPLEMENT.csv', 'reports/plan24_r2/WP67_METHOD_SUMMARY.csv', 'reports/plan24_r2/WP67_UNIFIED_COMPARISON_MATRIX.csv', 'reports/plan24_r2/WP68_DATA_ACQUISITION_VALUE.csv', 'reports/plan24_r2/WP68_IDENTIFIABILITY_MATRIX.csv', 'reports/plan24_r2/WP68_PARAMETER_IDENTIFIABILITY_DESIGN.md', 'reports/plan24_r2/WP69_DATA_REQUIREMENTS.csv', 'reports/plan24_r2/WP69_PARAMETER_HIERARCHY.csv', 'reports/plan24_r2/WP69_POOLING_EVIDENCE.csv', 'reports/plan24_r2/WP69_REGIONAL_TRANSFER.md', 'reports/plan24_r2/WP69_TRANSFER_PROTOCOL.csv', 'reports/plan24_r2/WP70_CROSS_WP_SYNTHESIS_REPORT.md', 'reports/plan24_r2/WP70_EVIDENCE_MATRIX.csv', 'reports/plan24_r2/WP70_EXTERNAL_BLOCKERS.csv', 'reports/plan24_r2/WP70_FINAL_STATUS.json', 'reports/plan24_r2/WP70_MANIFEST_SHA256_INDEX.csv', 'reports/plan24_r2/WP70_NEGATIVE_RESULTS.csv', 'scripts/plan24_r2/24r2_wp57_evidence_metric_contracts.py', 'scripts/plan24_r2/24r2_wp58_rain_closure.py', 'scripts/plan24_r2/24r2_wp59_runoff_structures.py', 'scripts/plan24_r2/24r2_wp60_causal_matrix.py', 'scripts/plan24_r2/24r2_wp61_boundary_identifiability.py', 'scripts/plan24_r2/24r2_wp62_sar_operator.py', 'scripts/plan24_r2/24r2_wp63_1d2d_conservation_v2.py', 'scripts/plan24_r2/24r2_wp64_m2_fix.py', 'scripts/plan24_r2/24r2_wp65_m3_face_conductance.py', 'scripts/plan24_r2/24r2_wp66_m4_graph.py', 'scripts/plan24_r2/24r2_wp67_unified_comparison.py', 'scripts/plan24_r2/24r2_wp68_identifiability_design.py', 'scripts/plan24_r2/24r2_wp69_regional_transfer.py', 'scripts/plan24_r2/24r2_wp70_cross_wp_synthesis.py', 'src/lfp/plan24_r2/m2_fixed.py', 'src/lfp/plan24_r2/runoff_structures.py', 'src/lfp/plan24_r2/time_integral_evaluator.py', 'tests/plan24_r2/test_wp57_evidence_contracts.py', 'tests/plan24_r2/test_wp58_rain_closure.py', 'tests/plan24_r2/test_wp59_runoff_structures.py', 'tests/plan24_r2/test_wp60_causal_matrix.py', 'tests/plan24_r2/test_wp61_boundary_identifiability.py', 'tests/plan24_r2/test_wp62_sar_operator.py', 'tests/plan24_r2/test_wp63_1d2d_v2.py', 'tests/plan24_r2/test_wp64_m2_fix.py', 'tests/plan24_r2/test_wp65_m3_face_conductance.py', 'tests/plan24_r2/test_wp66_m4_graph.py', 'tests/plan24_r2/test_wp67_unified_comparison.py', 'tests/plan24_r2/test_wp68_identifiability_design.py', 'tests/plan24_r2/test_wp69_regional_transfer.py', 'tests/plan24_r2/test_wp70_synthesis.py']。
- **旧测试的 HEAD 断言已过期（未修改旧测试，如实记录）**：`tests/plan24_r2/test_wp56_production_assessment.py::test_formal_git_cuda_c0_invariants_still_hold` 硬编码 `git_head == e9f0685`，在 commit cb27440 后必然失败（1 failed / 316 passed，其余全部通过）；e9f0685 是 HEAD 的直接父提交，其余不变量未变。未改旧测试以免掩盖。
- 受保护文件 SHA-256（未变）：`scripts/12_evaluate.py` = `23191f937000152b…`, `src/lfp/metrics.py` = `fa718edf08f2df1a…`, `config/plan22.yaml` = `97f12a89156076b7…`, `config/plan23.yaml` = `21b57cef696ee95b…`, `models/lisflood-fp-8.3/build/lisflood` = `e076598c5120c963…`

## 2. 结果血缘（`WP57_EVIDENCE_LINEAGE.csv`）

- 登记 14 个 WP43–WP56 结果族 CSV；provenance_status={'COMPLETE': 14}。
- 所有结果族都能回溯到 `deliverable_sha256`（WP56 已重算 132/132 匹配）、对应 config 矩阵、evaluator 版本和 evidence_role；run 级运行证据来自 `WP56_MASTER_RUN_TERMINALS_INVENTORY.csv`（712 个磁盘 run manifest rc=0 全终态 + 162 个 WP50 内部闭合终态）。
- 无法追溯项：0；如出现将标 `PROVENANCE_INCOMPLETE`，不自动删除。

## 3. 评分合同（`config/experiments/plan24_r2/metric_contracts.yaml`）

| 合同 | 版本 | 状态 | 语义 |
|---|---|---|---|
| `E2_OFFICIAL_EVALUATOR_V0` | v0 | HISTORICAL_FROZEN（scripts/12_evaluate.py 未改） | E_mass=|dV−(Qin+Rain−Qout)|/(Qin+Rain)，rain 列按 1 h knot 的 row-sum 约定 |
| `TIME_INTEGRAL_DIAGNOSTIC_V1` | v1 | DIAGNOSTIC_ONLY，不替代 v0 门限 | rain_true=∫rate·dt（梯形积分，亚小时 knot 用实际区间长度）→ `emass_rate_integral` |
| `E3_FUTURE_EVALUATOR_V2_PREREGISTERED` | v2-preregistered | PREREGISTERED_NOT_OPEN | future_event_metric_contract.yaml；E3=NOT_OPEN |

- 亚小时 knot 计价陷阱：`F5_HALF_PIECEWISE_CN80` 官方 `emass=0.307597`，而率积分 `emass_rate_integral=0.001847`，比值 ≈166×；这是 `12_evaluate.py` 把 mm/h 当 mm 的行求和约定与半小时多 knot 文件不匹配，**不是求解器数值崩溃**。历史官方值原样保留、不回写；比较用 `emass_rate_integral` 列（见 `WP57_SUBHOUR_KNOT_AUDIT.csv`）。
- 审计确认：`scripts/12_evaluate.py`、`src/lfp/metrics.py` 的 SHA-256 未变，所有历史 E2 值（E_mass=0.002465，S11 FAIL）保持原样。

## 4. COMPLETED_VALID → 技术完成/假设/可解释/泛化/生产 五轴转译（`WP57_COMPLETED_TRANSLATION.csv`）

- 15 个 WP42–WP56 manifest 全部 `completion_status=COMPLETED_VALID`，但 `hypothesis_status` 分布：{'SUPPORTED_WITHIN_TESTED_DOMAIN': 8, 'NOT_SUPPORTED_WITHIN_TESTED_DOMAIN': 7}。
- 四个附加轴均为：`interpretability_status` ∈ {受解释/负面结果已解释}；`generalization_status=NOT_ESTABLISHED_INDEPENDENT_VALIDATION_0`；`production_status=NO_PRODUCTION_CANDIDATE`。
- 关键含义：`COMPLETED_VALID` 只说明实验按定义完成，不说明假设成立，也不构成生产准入。

## 5. 观测角色复核（`WP57_OBSERVATION_ROLE_AUDIT.csv`）

- 观测台账 35 条；`independent_validation=True` 条数 = 0（必须为 0）。
- 贵港 80701600 的 Q 为 `BOUNDARY_CONSTRAINT`、同站 Z 为 `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`（依赖 Q/Z，非独立验证）。

## 6. E3 承诺核验（`WP57_E3_COMMITMENT_VERIFY.json`）

- commitment_sha256=cb85e7360e866374f7a5706d49c6d329c847c6110eb77c257754561b35d9d625；recomputed match=True；bound files 17 个 mismatch=0；E3=NOT_OPEN；未读任何 E3 观测数据。
- verdict: **SEAL_VALID__E3_NOT_OPEN**

## 7. 完成定义核对

- [x] 所有已有结果都可以追溯到对应 solver/input/evaluator；
- [x] 历史值和新诊断口径并列保留（v0 原值未被改写）;
- [x] 无法追溯项标 `PROVENANCE_INCOMPLETE`（本次 0）;
- [x] 实际 HEAD 重核（cb27440）并显式撤回旧报告的 HEAD 断言。
