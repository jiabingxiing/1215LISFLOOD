# WP79：WP71–WP78 综合结果裁定与生产隔离

生成 UTC：2026-12-23T13:33:43+00:00；分支 plan24-r2；HEAD `8ad5a66f946b`；master `a61a24481f05`。
**全程未 commit/push/merge，未改正式 C0 / CUDA / 官方评分器 / S11/S12/E1/E3 门禁；E3 = NOT_OPEN。**

## 0. 一句话结论

WP71–WP78 的 8 个 WP 全部 `COMPLETED_VALID`（技术完成），但 **independent_validation = 0、
production_candidate = False、无生产候选、无自动晋升**。所有可执行矩阵（含失败、无效参考、模型形式不足、
不确定性）均已跑完并留档；剩余的是外部证据缺口（§5）。

## 1. 七个必答问题

1. **哪些模型结构在数学/数值上有效？** WP74 的 1D–2D 局部原型 18 格（3 原型类型 × 6 场景）全部
   守恒到机器精度（max interface mismatch 4.63e-10 m³，三本账 max closure_rel 2.28e-10），
   34/34 解析检验通过，收敛阶 time 1.59 / grid 2.06 → 数值/结构可行。WP75 的 M2_FIXED 18/18 单元
   测试通过（缩放/非对角/旋转进入通量）；M3 面导通 130 行矩阵几何自洽；M4 图连通 7 模式也自洽。
   **但「数值有效」不等于「泛化」。**
2. **哪些结构在合成 holdout 上泛化？** **没有。** WP75 的 72 格中 holdout 仅 1/18 通过
   （M4_MULTICHANNEL 的 MOSAIC）；没有任何方法同时通过两个 holdout family → 「当前局部闭合均不足」。
   WP72 的 185 行产流矩阵也没有普适结构（NOT_SUPPORTED）。
3. **哪些结构有真实区域条件性证据？** 无独立验证：WP76 8/8 景 SAR 全部 used_for_selection →
   `CONDITIONAL_DIAGNOSTIC`；WP77 的所有可辨识性均为合成/WP44 surrogate；WP74 0/109 实测断面；
   WP73 边界情景全为 hypothetical。`independent_validation = 0`，E3 NOT_OPEN。
4. **哪些参数可辨识，哪些存在补偿简并？** 可辨识：仅单锚点 Q(230)=10500 的 1 个标量；
   条件性 WSE→peak_scale 区间。存在补偿简并：n–Q（单 h 观测 post_corr 0.9994，单观测 Jacobian 秩 1
   cond inf；联合 3 obs 仍 0.961）；5 参复合 Jacobian rank 2/5（n/Q 幅值/width/bed 近零空间 3 维）；
   宽度/河床 0/109 实测；n_floodplain、产流、结构物参数全部 UNKNOWN。
5. **哪些问题必须依靠外部观测/现场测量？** 见 `WP79_EXTERNAL_BLOCKERS.csv`（B01–B10）：E2 雨量计、
   实测断面 0/109、贵港 10500 m³/s Q 来源/评级曲线、G7 垂直基准、土壤/岩性/喀斯特、E3 独立盲事件、
   久隆排水/潮位、SAR 独立样本、多锚点 Q(t) 区间、实测 n/河床。
6. **哪些结果是论文方法贡献，哪些只是工程审计？**
   - 方法贡献（方法学层）：WP72 的「雨—净雨—产流 8 项审计 + 185 行物理闭合矩阵」；
     WP73 的「边界可辨识性图谱 + 尺度归一化 Jacobian/SVD」；WP74 的「1D–2D 三控制体 + 接口交换原型」；
     WP75 的「pattern-family 无泄漏 holdout + 下一可证伪结构假设」；WP77 的「n–Q–几何可辨识性 +
     多目标 Pareto 诊断」。
   - 工程审计：WP71 测试治理修复、WP76 观测算子审计、WP78 外部证据优先级计划（设计类）。
7. **若全部研究候选未通过 holdout，下一轮最小可证伪假设是什么？** `WP79_NEXT_HYPOTHESES.csv` 的
   **H-WP75-1**：连通性感知 face conductance（子格图 min-cut C_face，n_eff=n_scale/C_face）；
   预注册判据 holdout SERIES_STRIPE+CHECKERBOARD 同时过 P1–P4 且 holdout WSE RMSE 中位降 ≥30%；
   若一次预注册运行未达 → 拒绝，不得在 holdout 上迭代。

## 2. WP71–WP78 交付一览（`WP79_EVIDENCE_MATRIX.csv`）

| WP | completion | hypothesis | evidence_role | generalize | independent | production |
|---|---|---|---|---|---|---:|---:|
| WP71 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | DIAGNOSTIC | NOT_TESTED | 0 | NOT_CANDIDATE |
| WP72 | COMPLETED_VALID | NOT_SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | NOT_TESTED | 0 | NOT_CANDIDATE |
| WP73 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | CONDITIONAL_DIAGNOSTIC | NOT_TESTED | 0 | NOT_CANDIDATE |
| WP74 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | NOT_TESTED | 0 | NOT_CANDIDATE |
| WP75 | COMPLETED_VALID | NOT_SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | FAIL | 0 | NOT_CANDIDATE |
| WP76 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | CONDITIONAL_DIAGNOSTIC | NOT_TESTED | 0 | NOT_CANDIDATE |
| WP77 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | CONDITIONAL_DIAGNOSTIC | NOT_TESTED | 0 | NOT_CANDIDATE |
| WP78 | COMPLETED_VALID | UNDERDETERMINED | DIAGNOSTIC | NOT_TESTED | 0 | NOT_CANDIDATE |

## 3. 全部矩阵（可复算 CSV）

WP72_RUNOFF_CLOSURE_MATRIX.csv (185) · WP72_TIME_SERIES.csv (4980) · WP72_AUDIT_CHECKLIST.csv (8) ·
WP72_UNCERTAINTY.csv · WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv · WP73_BOUNDARY_CURVE_DECOMPOSITION.csv ·
WP73_CURVE_PAIRWISE_DIFF.csv · WP73_ANCHOR_SCENARIO_SET.csv · WP73_SENSITIVITY_MATRIX.csv (30) ·
WP73_JACOBIAN_SVD.csv (4 blocks) · WP73_PARAMETER_CORRELATION.csv · WP73_CONSTRAINED_VS_UNIDENTIFIABLE.csv (28) ·
WP74_PROTOTYPE_MATRIX.csv (18) · WP74_SECTION_GEOMETRY.csv (491) · WP74_ANALYTIC_TESTS.csv (34) ·
WP74_CONTROL_VOLUME_LEDGER.csv · WP74_INTERFACE_EXCHANGE_LEDGER.csv (34,560) · WP74_CONVERGENCE.csv ·
WP75_CLOSURE_REVERIFICATION_MATRIX.csv (72) · WP75_M2_FIXED_UNIT_TESTS.csv (18) ·
WP75_M3_FACE_CONDUCTANCE_MATRIX.csv (130) · WP75_M4_GRAPH_CONNECTIVITY_MATRIX.csv ·
WP75_PATTERN_FAMILY_SPLIT.csv · WP76_SAR_METRICS.csv (38) · WP76_SAR_SCENE_CONTRACT.csv (8) ·
WP76_SAR_MASK_ACCOUNTING.csv (43) · WP76_SAR_THRESHOLD_SENSITIVITY.csv (43) ·
WP77_PARAMETER_GROUPING.csv (21) · WP77_OBSERVATION_PARAMETER_SENSITIVITY.csv (10) ·
WP77_LOCAL_SENSITIVITY_SVD.csv · WP77_ENSEMBLE_POSTERIOR.csv · WP77_PROFILE_LIKELIHOOD.csv ·
WP77_PARETO_FRONTIER_E2.csv (51) · WP77_PARETO_FRONTIER_GUIGANG.csv (44) · WP77_TWO_STATION_RESPONSE.csv ·
WP78_REGIONAL_TYPOLOGY.csv (10) · WP78_EXTERNAL_EVIDENCE_PRIORITY.csv (12) · WP78_REGIONAL_FEATURE_DATABASE.csv (114)

## 4. manifest 与 SHA-256

- 各 WP manifest: `manifests/plan24_r2/wp71_manifest.json` … `wp78_manifest.json`，本报告 `wp79_manifest.json`。
- 总索引 `WP79_MANIFEST_SHA256_INDEX.csv`：逐文件 SHA-256（含 WP71–WP79 全部 deliverables）。
- `WP79_FINAL_STATUS.json` 记录最终不变量；`WP79_FINAL_INVARIANTS.json`：C0 8 输入哈希与 WP16_WP24 一致=True，
  门禁与 WP32_WP41 一致=True，全部 manifest 合法=True，
  independent_validation_total=0，production_candidate_count=0。

## 5. 外部证据阻塞清单（`WP79_EXTERNAL_BLOCKERS.csv`）

B01–B10：E2 雨量计 · 实测断面 0/109 · 贵港 Q 来源/评级曲线 · G7 基准 · 土壤/岩性 ·
E3 独立盲事件 NOT_OPEN · 久隆排水 · SAR 独立样本 · 多锚点 Q(t) 区间 · 实测 n/河床。
**所有阻塞状态 STILL_BLOCKED；E3 保持 NOT_OPEN。**

## 6. 负面结果清单（`WP79_NEGATIVE_RESULTS.csv`）

N71-01 … N78-01 共 18 条，逐条给 evidence 与 classification。重点：WP75 holdout 1/18、
WP77 n–Q 补偿 post_corr 0.999、WP73 单锚不可辨识、WP74 0/109 断面、WP76 全部 used_for_selection。

## 7. 生产隔离与硬约束（未变）

S11 FAIL（E_mass 0.002465）/ S12 LOCKED / E1 shadow_only / E3 NOT_OPEN / WP06 GATE_NOT_PASSED；
C0 8 输入哈希不变；正式 CUDA、scripts/12_evaluate.py、src/lfp/metrics.py 未改；未 commit/push/merge。
