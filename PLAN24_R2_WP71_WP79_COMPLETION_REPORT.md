# PLAN24-R2：WP71–WP79 下一轮研究周期完成报告

生成 UTC：2026-12-23T13:33:43+00:00；分支 plan24-r2；HEAD `8ad5a66f946b`；master `a61a24481f05`。
**全程未 commit/push/merge，未改正式 C0 / 正式 CUDA / 官方评分器 / S11/S12/E1/E3 门禁；E3 = NOT_OPEN。**

## 0. 一句话结论

WP71–WP79 九个工作包全部 `COMPLETED_VALID`（技术完成）。**independent_validation = 0、
production_candidate = False、无生产候选、无自动晋升。** 所有可执行矩阵（含负面结果、无效参考、
模型形式不足、不确定性）均已完成并留档；剩余的是外部证据缺口（`WP79_EXTERNAL_BLOCKERS.csv`）。

## 1. 本轮交付

| WP | 状态 | 关键产出 |
|---|---|---|
| WP71 | COMPLETED_VALID | 过期 HEAD 断言修复为稳定保护不变量（7 个正反模拟全对；全量测试见 logs/wp79_full_pytest.log）；`WP71_TEST_GOVERNANCE_REPAIR.md` |
| WP72 | COMPLETED_VALID | 185 行产流闭合矩阵（35 场景×6 分支，11 scenario classes），8 项审计，官方 vs 物理时间积分 166.5× |
| WP73 | COMPLETED_VALID | 6 条同锚 Q(t) 分解（volume 2.13×），锚点情景集，尺度归一化 Jacobian/SVD（cond 9.54/11.38/inf，5 参 rank 2/5） |
| WP74 | COMPLETED_VALID | 1D–2D 18 格原型（3 类型×6 场景），max mismatch 4.63e-10 m³，收敛阶 1.59/2.06，0/109 实测 |
| WP75 | COMPLETED_VALID | 72 格 M2_FIXED/M3/M4 复核，holdout 1/18，泄漏检查 PASS，下一可证伪假设 H-WP75-1 |
| WP76 | COMPLETED_VALID | 8 景 SAR 观测算子审计，全部 CONDITIONAL_DIAGNOSTIC，E3 NOT_OPEN |
| WP77 | COMPLETED_VALID | n–Q–几何可辨识性 + 多目标 Pareto（18/51 前沿），两站反向 38/48 |
| WP78 | COMPLETED_VALID | 物理属性区域分型 10 类、外部证据 12 项，0 真实 β 拟合 |
| WP79 | COMPLETED_VALID | 跨 WP 裁定（7 问）、证据矩阵、负面清单、阻塞清单、SHA 索引、最终状态 |

## 2. 核心数字

- 全量测试：见 `logs/wp79_full_pytest.log`；WP71 修复后全绿。
- WP74 接口守恒：max interface mismatch 4.63e-10 m³；三控制体 max closure_rel 2.28e-10。
- WP75 holdout：1/18 通过（仅 M4 MOSAIC）；无方法 2/2 → 当前局部闭合均不足。
- WP73/WP77 可辨识性：单 h 观测 n–Q post_corr 0.9994、单观测 Jacobian rank 1 cond inf；
  joint 3 obs cond 11.38（WP53）/19.17（WP77 重算），post_corr 仍 0.961；5 参复合 rank 2/5。
- WP72：closure PASS 154/185；official E_mass 0.3076 vs physical 0.00185（166.5×）。

## 3. 硬约束（未变）

S11 FAIL（E_mass 0.002465）· S12 LOCKED · E1 shadow_only · E3 NOT_OPEN · WP06 GATE_NOT_PASSED；
C0 8 输入哈希与 WP16_WP24 一致；正式 CUDA、官方评分器未改；未 commit/push/merge。
详见 `reports/plan24_r2/WP79_CROSS_WP_ADJUDICATION.md`、`WP79_EVIDENCE_MATRIX.csv`、
`WP79_NEGATIVE_RESULTS.csv`、`WP79_EXTERNAL_BLOCKERS.csv`、`WP79_NEXT_HYPOTHESES.csv`。
