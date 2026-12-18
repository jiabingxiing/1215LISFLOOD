# P23-10 总体验收、根因裁决与正式 S11 重新进入条件

- 状态：**diagnostic_pass**（PLAN23 诊断执行完成）
- S11 正式门禁：**仍 FAIL**；S12/E1：**LOCKED**（未改写任何正式门禁）。
- 引用：`P22_10_S11_gate.json` s11_pass=False、allow_s12=False。

## 1. 结论摘要

- 逐内部步账本：ΣR_step = **3,842 m³**，恒等式最大偏差 1.047e-07 m³（见 P23-02）。
- 外部 P22 残差：**-4,617,613 m³**，E_mass_wd=**0.002315649294410173**（> 1e-3）。
- 内部→外部缺口：**-4,621,455 m³**，已由五项口径差完全重构（误差 2.041e-04 m³），不是新的数值损失 → 分支 A 部分成立，但未满足“正式口径一致”条件。
- 已确认根因：R02（共享面两侧 limiter 不同）、R03（clip 体积极小 0.033 m³）、R07（`.mass` Qout=0、时间归一化错误）、R11（float32 雨量增量舍入 0.86 Mm³）、时钟漂移 3828.9 s。
- 已排除为 E2 主因：R04（E2 drain=0）、R05（未用 dynamic rain）、R06（FP32 小量）。
- R10 已归因：外部−内部残差差 4.62 Mm³ 由五项口径差完全重构（误差 2e-4 m³），不是新的数值损失；外部账本改用物理时间轴并采用审计实际源项后诊断性 E_mass=0.000639（<0.001），但该口径未经审查、非正式口径，不据此宣布 PASS。
- R09（CUDA 竞争/索引）仍 unresolved（CUDA wet/dry/NoData 路径与 CPU 结构性不同）。
- P23-09：北界 +5 km 扩展已构建并运行 OUT-A/OUT-B/OUT-BR 各 240 h；外部 E_mass 0.002317/0.002306/0.002339，站点与水位指标几乎不变；同雨对照证明微小差异来自域平均雨量而非出口位置。

## 2. 逐工作包状态

| 工作包 | 状态 | 报告 |
|---|---|---|
| P23-00 | PASS（基线/环境冻结） | `reports/plan23/P23_00_baseline_and_environment.md` |
| P23-01 | PASS（源码静态审计） | `reports/plan23/P23_01_solver_execution_path.md` |
| P23-02 | PASS（audit v2 逐内部步账本闭合：恒等式 1.05e-7 m3） | `reports/plan23/P23_02_mass_audit_validation_v3.md` |
| P23-03 | PASS（M01–M05 + M07/M08 压力基准；M06 not_applicable_to_E2） | `reports/plan23/P23_03_synthetic_benchmarks.md` |
| P23-04 | PASS（E2 6 h/24 h CPU≈CUDA；合成 wet/dry/NoData 差异显著） | `reports/plan23/P23_04_cpu_gpu_comparison.md` |
| P23-05 | PASS（根因证据）/ R10 归因为账本口径差；R11 float32 雨量舍入 | `reports/plan23/P23_05_root_cause_analysis.md` |
| P23-06 | PASS（观测 QC）/ 评级曲线与不确定性 blocked_data | `reports/plan23/P23_06_station_forcing_data_lineage.md` |
| P23-07 | PASS（ACC 优于 FV1；合成基准与效率指标补齐；不建议切换） | `reports/plan23/P23_07_solver_comparison.md` |
| P23-08 | PASS（audit 非侵入；未生成 Fix_Rxx） | `reports/plan23/P23_08_full_event_runs.md` |
| P23-09 | PASS（+5 km 扩展已构建；OUT-A/OUT-B/OUT-BR 240 h 完成；指标几乎不变，差异来自域平均雨量） | `reports/plan23/P23_09_domain_extension.md` |

## 3. 根因裁决表

| 问题 | 回答 | 判定 |
|---|---|---|
| E_mass 的 0.002–0.0025 是真实数值损失还是外部记账差异？ | 内部逐内部步账本 ΣR_step = 3,842 m3（E_mass≈1.938e-06），外部 P22 残差 = -4,617,613 m3（E_mass=0.002316）。两者相差 -4,621,455 m3 已按五项口径差完全重构（误差 2.041e-04 m3）：solver 时钟漂移积分窗、雨量/QVAR 采样约定、float32 雨量舍入（R11，0.86 Mm3）、ASCII 储量精度、dry-check 仅入内部账本。把外部账本改到物理时间轴（Σdt 累计）并采用审计的求解器实际源项后，诊断性 E_mass=0.000639（< 0.001 门限），但该重建依赖内部审计量、未经审查、与 PLAN23 正式质量口径不一致。**结论：外部−内部差是记账口径差，不是新的数值损失；正式 E_mass 仍 0.002316 > 0.001，按 §14.2 不据此宣布 S11 PASS。** | resolved_as_accounting_difference_but_formal_E_mass_fails |
| dry-check 是否改变共享面质量通量？ | 是。CUDA 单元局部 WDweight 使同一共享面两侧有效通量失配；E2 审计 V_face_mismatch_valid=249,705 m3，V_drycheck_delta=289,026 m3，drycheck 触发 557,572 次。 | confirmed |
| negative depth clipping 有多少体积影响？ | V_negative_clip_correction=0.033178 m3，n_clip=110,873；占输入 1.67e-11。 | confirmed_tiny |
| NoData drainage 是否产生未计量 sink？ | E2 审计 V_nodata_drain=0、n_nodata=0（E2 域无 NoData 格）；但合成 M01-B/M05-B 出现 CUDA 侧向 NoData 泄漏（P23-04）。E2 未触发，合成路径未修复。 | not_in_E2_but_real_for_synthetic |
| 动态降雨 dt 顺序是否影响 E2？ | E2 未使用 dynamicrainfile（R05 not_applicable_to_E2）；rainfall_uniform 用 solver.t 与当前 dt。 | not_applicable |
| FP32/ASCII 精度影响多大？ | 末步 FP64−FP32 体积差 -1.866 m3；float32 H 累加使小雨量增量被舍入，累计雨量差 863,923 m3（R11，占输入 4.4e-4）；ASCII precision=3 快照储量差 0.23 Mm3（占输入 1.2e-4）；时钟漂移 3828.9 s 是强迫/输出时间对齐问题。 | small_but_clock_drift_confirmed |
| CPU 与 CUDA ACC 是否一致？ | E2 6 h/24 h 最大 Δh 2.32e-4/4.11e-4 m，RMSE 2.2e-6/2.35e-6 m；但合成 M01-B 980.65 m、M04 2.87 m、M05 3–5 m，wet/dry 与 NoData 路径结构性不同；CPU Q 单位 m3/s vs CUDA m2/s。 | consistent_on_E2_but_not_all_paths |
| FV1 是否改善水动力结果？ | 否。同输入不调参：80704100 NSE −1.0108/RMSE 3.9736/峰差 +37.63 h；80704000 NSE 0.2972/RMSE 2.9343/+12.6 h；FV1 储量偏大（末 1005.9 vs 695.8 Mm³）。不建议切换。 | rejected |
| 宁明 QVAR / 两站水位是否存在可量化不确定性？ | 观测：80704000 原 183 行→191 行（8 h 插补，峰未被缺测覆盖），80704100 完整；绝对水位基准未闭合。QVAR：无评级曲线/测验点/版本 → blocked_data，无可量化误差带。 | qc_pass_rating_blocked |
| 当前出口是否稳定？ | 已评估：北界 +5 km 扩展（22.5066°N）已实际构建并跑完 240 h；OUT-B 的 E_mass=0.002306 vs OUT-A 0.002317（均超 0.001），站点指标 NSE/RMSE/峰差变化 <0.01/<0.02 m/<0.1 h；出口仍 100% 在北边界。同雨对照 OUT-BR 完全复现 OUT-A 指标，证明 OUT-B 与 OUT-A 的微小差异来自 AOI 变化后的域平均雨量（124.3→116.9 mm），不是出口位置。出口下移 5 km 不是站点误差主因。 | outlet_not_main_cause |

## 4. E_mass 分支判定

| 分支 | 名称 | 支持度 | 理由 |
|---|---|---|---|
| A | 逐步账本通过、外部快照账本失败 | partially | 内部 R=+3,842 m3（E_mass≈1.9e-6）闭合；外部 P22 账本 4.62 Mm3 未过 0.001；差已完全重构为时钟/采样/float32/ASCII/dry-check 口径差；外部账本改用物理时间轴并采用审计实际源项后诊断性 E_mass=0.000639（<0.001），但该口径未经审查、非正式口径。按 §14.2 分支 A 需“经审查的质量口径与正式口径一致”才可用，本轮只登记独立重建方法，不据此宣布 PASS。 |
| B | 真实非守恒 + 源码根因 | partially | R02/R03/R07 已确认，但无单根因修复 patch 通过 M01–M06；face mismatch 0.25 Mm3 量级不足以解释 4.62 Mm3。 |
| C | NoData/内部 sink | no | E2 V_nodata_drain=0；非 E2 主因。 |
| D | 守恒通过但站点误差仍失败 | no | 守恒本身未通过（外部 E_mass 0.002316 > 0.001；内部虽闭合但不等价）。 |
| E | FV1/DG2 更好 | no | FV1 指标全面恶化；DG2 未运行（无本地支持证据）。 |

- 裁决：**分支 A 部分成立但未满足其“正式口径一致”条件**：内部逐内部步账本闭合，外部 P22 账本失败；外部−内部差已完全归因于时钟漂移积分窗、雨量/QVAR 采样约定、float32 雨量舍入（R11）、ASCII 储量精度与 dry-check 仅入内部账本，不是新的数值损失。但正式 E_mass 仍 0.002316 > 0.001，且无经审查并替换正式口径的独立质量核算方法；按 §14.2 不宣布 PASS，不进入 S12/E1。

## 5. 正式 S11 再进入条件

| 条件 | 现状 | 结论 |
|---|---|---|
| 合成数值基准通过 | 部分：M01–M05 + M07/M08 压力基准完成、M06 不适用；M01-B/NoData 与 FV1 S2 路径仍显示结构差异 | 部分满足 |
| 内部账本闭合或外部等价 | 内部闭合（1.9e-6）但外部不等价；差已归因于时钟/采样/float32/ASCII 口径，非新数值损失 | 部分满足 |
| 计量定义明确 | R01/R02/R03/R07/R11 已确认、定义明确但未修 | 部分满足 |
| CPU/GPU 一致性 | E2 一致；wet/dry/NoData 路径不一致 | 部分满足 |
| E2 数据/强迫哈希冻结 | 已冻结（P23-00/P23-08） | 满足 |
| 结构参数不再未解释变化 | P22/P23 未再改动结构参数 | 满足 |
| 站点缺测与评级曲线报告 | 缺测已报；评级曲线 blocked_data | 部分满足 |
| 重新率定仅按计划逐参数 | P23 未率定 | 未启动 |

## 6. 门禁与安全

- 未修改 `reports/plan22/P22_10_S11_gate.json`、`config/plan22.yaml`、`config/plan23.yaml`。
- 未启动 S12/E1；`allow_e1_execution` 保持 false。
- 未覆盖 `runs/E2/50m-s11best-imerg`、既有 `.mass/.Qx/.Qy/.wd` 或生产二进制。
- 一次只运行一个大型 GPU run；未终止任何其他用户的进程。

## 7. 下一步（只列允许项）

- 按 R02 设计单面统一 limiter 的独立 patch，并跑 M01–M06 + quick_test 回归；
- 修复 `.mass` 报告口径（R07），不改水动力方程；
- 补齐跨 solver 单位归一（R08）与 FV1 独立质量账本（如仍考虑 FV1）；
- 获得评级曲线/测验资料后再做 QVAR 不确定性；
- P23-09 已完成 +5 km 扩展并表明出口位置不是误差主因；后续若继续，应针对站点水位误差与外部/内部账本缺口，而非再加长域。

## 8. 报告模板（§18）对照索引

- 12 项必需元素及各自落点见 `P23_10_final_adjudication.json` 的 `report_template_compliance`。
- 状态/输入哈希：各报告首部 + 运行 manifest + `P23_00_input_hashes.sha256`；
- 代码改动：P23-01/P23-08/P23-09 报告、`models/patches/plan23/`、git 提交；
- 运行配置/命令：`plan23_run_manifest.json` 的 `params`/`command`/`cwd`/`stdout`/`stderr`；
- 产物/定量结果：P23-00..09 报告表格与同名 JSON/CSV；
- 与预期差异/根因/停止条件/下一步：P23-04 §保留意见、P23-05 §5/§8、P23-09 §8/§10、本报告 §3/§7；机器可读结果：`reports/plan23/P23_*.json`。
