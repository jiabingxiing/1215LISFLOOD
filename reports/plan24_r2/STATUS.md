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

正式门禁（全程不变）：S11 **FAIL**（E_mass 2.465e-3 > 1e-3）；S12 **LOCKED**；`allow_e1_execution=false`；E1 仅影子诊断。本阶段全部水动力结果为 `DIAGNOSTIC_ONLY`。

测试合计：`tests/plan24_r2/` **83 passed**（2026-12-20 15:35，P24R2-12 后最终全量；9 个测试文件：c0_reproduction 15 / kernel_audit 12 / geometry_audit 9 / geometry_hydro 10 / geometry_decision 6 / landcover_inventory 4 / landcover_fraction 6 / roughness_aggregation 8 / roughness_scenarios 7 / roughness_e2 6）。
