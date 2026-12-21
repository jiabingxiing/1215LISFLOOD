# PLAN24-R2 WP06+ 第一性原理复盘：本轮执行报告（WP05R / WP06 / WP07 / WP08 / WP09）

日期：2026-12-20 · 状态：**本轮工作完成，已按指令停止，等待人工审阅**。
执行依据：`PLAN24_R2_WP06plus_first_principles_review.md`（用户输入）。

## 0. 一句话结论

| WP | 结果 | 最关键数字 / 裁定 |
|---|---|---|
| **WP05R** | PASS（复核）| 66/95 格 E2 活动；|ΔK/K| 中位 0.96%、活动站点 ≤7%、官方断面 ≤3.1%；**`STOP_C2A_EXPANSION__KEEP_CANDIDATE`**（只读，无新求解器 run）|
| **WP06** | **FAIL（GATE_NOT_PASSED）** | 44 条对照 25 PASS、13/19 场景有解；6 场景无解（SER 最差 86%）；**不启动 R1/R2 全尺度矩阵** |
| **WP07** | PASS（先验集合）| 1270 km² 无站 → 12 成员 Q 集合（100–522 Mm³、458–3,788 m³/s）；**C0 未注入 1270 km² 来流**是最大未解 |
| **WP08** | PASS（审计）| 50 m vs 12.5 m |ΔK/K| 中位 9.5%、46% 断面 >10%；**建议启动 WP12（SGC）**，不得调 n 掩盖 |
| **WP09** | PASS（对账）| E_mass 0.002465 复现；gap 完全重构，**0.443% 时钟漂移占 44%**；**S11 仍 FAIL、门限未改** |

**未触碰的硬约束：** 未启动 R1/R2 全尺度水动力矩阵（WP06 未过）；C0 参考几何、S11/S12 门限、E1 锁定状态、正式输入哈希均未改；未改正式事件窗/评分脚本/质量审计定义；未重跑 WP05R 全事件 GPU 模拟。S11 **FAIL**（E_mass 2.465e-3）、S12 **LOCKED**、`allow_e1_execution=false` 全程不变；本阶段全部水动力结果 `DIAGNOSTIC_ONLY`。

## 1. WP05R — C2a 95 格 E2 活动归因 + 断面 A/P/K/V 曲线（只读）

产物：`WP05R_DECISION.md`、`WP05R_C2A_ACTIVE_CELL_ATTRIBUTION.csv`、`WP05R_ACTIVITY_CLASSES.csv`、
`WP05R_CROSS_SECTION_RATING_CURVES.parquet`、`WP05R_SECTION_STAGE_METRICS.csv`、`WP05R_95CELL_FLUX_SHARE.csv`、
`WP05R_RUN_PROVENANCE.csv`、`WP05R_RUN_PROVENANCE_AUDIT.md`、`WP05R_PEAK_TIMING_SIGN_AUDIT.csv`、
图 3 张、manifest `P24R2_WP05R_geometry_activity.json`；`tests/plan24_r2/test_wp05r_activity.py` 8 passed。

- 95 格 dz 0.02–34.29 m（中位 0.89，+0.354 Mm³）；**66/95 活动**（C0：29 始终干、20 偶发、12 洪峰、34 主槽持续）。
- 活动格最大水深中位 5.70 m、最大速度 3.37 m/s、|Qn| 中位 198 m³/s（47 格 >100）。
- K(η)/V(η) 变化小：93 站点 |ΔK/K| 中位 0.96%、P90 4.66%、最大 31.8%（7 站 >5%、1 站 >10%）；活动站点中位 1.6%、最大 7.0%、无一 >10%；109 官方断面仅 k=68 非零（≤3.1%）；顺流向通量份额中位 3.5%（最大 37.6%）。
- 裁定 `STOP_C2A_EXPANSION__KEEP_CANDIDATE`；来源审计更正：manifest created_utc 晚于 6 全事件 run 是 UTC/CST 混读（6 run 由 P24R2-04 执行、WP05 幂等复用）。

## 2. WP06 — 二维等效糙率微基准（预注册门禁：**未通过**）

产物：`WP06_ROUGHNESS_EQUIVALENCE_REPORT.md`、`WP06_ROUGHNESS_BENCHMARK_RESULTS.csv`、
`WP06_CRITERIA_EVALUATION.csv`、`WP06_ANGLE_DIRECTIONAL_MODEL.csv`、`WP06_FINE_COARSE_REFERENCE/`、
`WP06_ROUGHNESS_BENCHMARK_TESTS/`、图 1 张、manifest `P24R2_WP06_roughness_benchmark.json`；
`tests/plan24_r2/test_wp06_roughness_benchmark.py` 6 passed。

- 63 个 10 m（120×60）vs 50 m（24×12）合成小域 run，S0=0.002、300 m³/s、7200 s、GPU 2 串行、rc=0；19 场景×44 条（harmonic/rms/arithmetic/n_stage）。
- **25/44 PASS（P1–P4）**；13/19 场景有解；**无解 6 场景**：SER、ANGLE_A00、A15、A30、A45、PARTIAL_WET_Qlow。静态 harmonic 12/19（PAR 最优，h_rmse 0.0033；SER 86% Q 误差、1.65 m、未稳态，最好的 rms 仍 24.8%）。
- 方向模型 n_x(η)/n_y(η) 把推断 n_eff 误差由 harmonic 26.1% 降到 **6.9%**（未成可运行算子，仅研究候选）；`n_stage` 无改进。
- **t50 量化纠正（旁路观察者指出）**：300 s 快照原值 12 条超限均恰 1 档（300.1 s）；相邻快照线性插值后 21→25 PASS。
- **与 P24R2-08 旧微基准矛盾（旧 PAR→rms / SER→harmonic）如实并列，不静默改写**（旧=瞬态 V(t) RMSE、30 m 条带、3600 s）。
- **裁定 GATE_NOT_PASSED → 不启动 R1/R2 全尺度水动力矩阵**；不改正式 kernel、不改 C0。

## 3. WP07 — 明江上游 1270 km² 来流不确定性集合

产物：`WP07_CATCHMENT_FORCING_AUDIT.md`、`WP07_RAINFALL_ENSEMBLE.parquet`、`WP07_QUP_ENSEMBLE.csv`、
`WP07_BOUNDARY_UNCERTAINTY.yaml`、`WP07_SHORT_WINDOW_SENSITIVITY_REPORT.md` + `.csv`、
manifest `P24R2_WP07_catchment_forcing.json`；`tests/plan24_r2/test_wp07_catchment_forcing.py` 5 passed。

- D8 反推 1270 km² 子流域：159,550 格 ≈ **1,272.4 km²**（upa 1269.4 ✓）；**C0 bci 无 east P 边界 → 1270 km² 未注入**（并入净雨/初场，最大未解）。
- IMERG 子流域面雨 **502.2 mm**（288 h，峰 53.0 mm/h）vs ERA5 **180.5 mm**；AOI 247.2/164.8。
- 12 成员 Q 先验（A=SCS-CN+Nash UH；B=在妙 80703400 面积比 α∈{1.0,0.7}）：volume 100–522 Mm³、peak 458–3,788 m³/s、峰时 112–123 h。
- 6h 短窗（14 run，GPU 3，仅改 upstream QVAR）：±20% 边界 → 两站水位 ≤0.02 m（那堪→宁明时滞 22 h，窗太短不能判边界不重要）。
- 未调 n；未启动 R1/R2。

## 4. WP08 — 河宽/断面/储水表达审计

产物：`WP08_WIDTH_RESOLUTION_AUDIT.md`、`WP08_SECTION_HYDRAULIC_GEOMETRY.csv`、`WP08_RATING_CURVE_SCALE_TESTS/`
（by_resolution / 50m_vs_12.5m_error / orientation_experiment CSV）、图 2 张、manifest
`P24R2_WP08_section_geometry.json`；`tests/plan24_r2/test_wp08_section_geometry.py` 5 passed。

- 109 断面（108 有效；k=32 无效）**全部 remote_sensing_width__dem_derived_bed（无实测断面）**；W_band 中位 147.5 m；**24 断面（22.2%）<3 格**；断面-中心线夹角中位 32.8°（83/108 >15°）。
- **50 m vs 12.5 m：|ΔK/K| 中位 9.5%、P90 23.3%、最大 61.6%；50 断面（46%）>10%、8 个 >25%**；|ΔA/A| 中位 5.9%。
- 合成方位角实验：|ΔK/K| 中位 1.8%、45° 最差 8.4%；10→50 m 分辨率 1.7→1.9%。
- **裁定：建议启动 WP12（SGC/1D–2D 架构评估）；不得用调 n 掩盖宽度量化误差。**

## 5. WP09 — E_mass 外部与内部账本统一

产物：`WP09_MASS_BALANCE_RECONCILIATION.md`、`WP09_TIME_AXIS_CONTRACT.json`、`WP09_INTERNAL_LEDGER.csv`、
`WP09_EXTERNAL_LEDGER.csv`、`WP09_BOUNDARY_LEDGER.csv`、`WP09_GAP_DECOMPOSITION.csv`、
manifest `P24R2_WP09_mass_ledger.json`；`tests/plan24_r2/test_wp09_mass_ledger.py` 6 passed。

- 时间轴契约：UTC epoch（sim0=1782835200）；bdy 分段线性+末值钳制；rain [t,t+1h) 左闭右开（eval 多取 t=240 行 137,288 m³）；**clock_defect：solver.t float32 累计 864,000.24 vs Σdt 860,171.38 → 0.443%**。
- 外部 E_mass **0.002465**（0.002464973 自算复现）；residual −4,915,552.8；内部 ΣR_step 3,842.463（1.9e-6）；drycheck 289,026、face mismatch 249,705（ref）。
- **gap −4,919,395.3 完全重构：时钟漂移 −2,162,422（占 E_mass 44.0%，等价 0.001084）、采样/定义差 −3,049,407（62.0%）、dV 舍入 +3,407、drycheck+clip +289,026（5.9%）、R_step +3,842。**
- 未改门限/旧定义；**S11 仍 FAIL**。

## 6. 测试与状态

- 全量 `tests/plan24_r2`：**113 passed**（15 个测试文件，含新 5 个：wp05r_activity 8、wp06 6、wp07 5、wp08 5、wp09 6）。
- `reports/plan24_r2/STATUS.md` 已追加 WP05R–WP09 5 行；`P24R2_DECISION_LOG.md` 已追加 5 条决策。
- 新脚本：`scripts/plan24_r2/24r2_wp05r_geometry_activity.py`、`24r2_wp06_roughness_benchmark.py`、`24r2_wp07_catchment_forcing.py`、`24r2_wp07_short_window.py`、`24r2_wp08_section_geometry.py`、`24r2_wp09_mass_ledger.py`。
- 所有新 run（WP06 63 + WP07 14）均在 `runs/plan24_r2/` scratch 目录，可复现（`--reuse`）。

## 7. 下一步（等待人工审阅后决定）

1. WP06 门禁未过 → **不得**启动 R1/R2 全尺度矩阵。可另立预注册基准评估方向/水位相关界面输水系数 `C_x(η)/C_y(η)`（WP12 类研究候选，先不改正式 GPU kernel）。
2. WP08 已建议启动 WP12（SGC/1D–2D）架构评估（触发条件已满足）。
3. WP07 的 1270 km² 来流仍是最大 UNKNOWN：它是"未注入"的假设，不是已启用边界；任何敏感性评估需长窗。
4. 所有结论 `DIAGNOSTIC_ONLY`；S11 FAIL / S12 LOCKED / E1 锁定 不变。
