# P24R1-06 补充：原始 E1 输入回放（E1_ORIGINAL_CASE_REPLAY）

> **SHADOW_DIAGNOSTIC**。本文件是对 `runs/E1/50m-base-imerg` 原始静态输入的回放诊断，不改变 S11/S12，不用于调参。

> **基线归类（重要）**：本回放 = `ORIGINAL_CASE_REPLAY_DIAGNOSTIC`，满足‘原始地形/糙率/初场’，但**不满足‘冻结 E2 参数’**（n_c=0.035/k_f=1.0/dscale=1.0，无 144 h 稳态预热）。`E1_SHADOW_BASELINE` = `FROZEN_PARAM_DIAGNOSTIC_BASELINE`，满足冻结 E2 参数但地形/糙率/初场不是原 E1。**两者各缺一项，均不能单独作为 PLAN §P24R1-06 第 5 条要求的完整 E1 影子基线，也不能单独当作 GF-3 验证结论。**

## 1. 为什么有这次回放

原 E1 由 S9 旧 `09_case.py` 生成（DEM=12.5 m dem_channel 的 4×4 均值、manning=max 聚合 6 个值、初始条件 h=0.5 设计断面、无 144 h 稳态预热、initial_tstep=5、n_c=0.035/k_f=1.0/dscale=1.0）；当前 builder 已改为 12.5 m burn + 走廊最小床面 + 稳态预热 + 99 值糙率。`E1_SHADOW_BASELINE` 用的是**当前 builder + 冻结 E2 参数**，不是原 E1 的复现。为回答“原始地形下结果如何”，这里把原始 E1 静态输入**逐字节复制**到 `runs/diagnostics/PLAN24-R1/E1_SHADOW_ORIGINAL_INPUT_QOUTPUT/base` 并仅追加 `qoutput` 做一次回放。

## 2. 输入一致性与逻辑核对

| 项 | 值 |
|---|---|
| 与原 E1 文件逐字节相同 | dem.asc=是, manning.asc=是, start.wd=是, model.bci=是, model.bdy=是, net_rain.rain=是, stage.stage=是 |
| run.par 仅追加 qoutput | True |
| qoutput 不改变水力（5 个快照与无 Q 回放相同） | [True, True, True, True, True] |
| solver binary sha256 | e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16 |
| GPU / 墙钟 | 2 / 110 s |
| 开始(本地) | 2026-12-19T11:55:37 |
| 快照数 / 末时刻 | 435 / 217.0 h |
| NaN / 负水深（抽查 5 个快照） | 0 / 0 |
| 最大水深 | 55.79 m @ (434, (187, 344)) |

## 3. 水量质量账本

| 项 | 值 |
|---|---|
| v0 (m³) | 1.091e+07 |
| v_end (m³) | 3.295e+09 |
| ΔV (m³) | 3.284e+09 |
| 边界入流 (m³) | 4.018e+09 |
| 降雨 (m³) | 1.155e+09 |
| 出流 (m³) | 1.888e+09 |
| 出流按边 | {'east': 1887769554.8, 'west': 0.0, 'north': 0.0, 'south': 0.0} |
| E_mass（修正出口符号） | 0.00016 |
| 门限 | 1e-3 → PASS |

原始 E1 算例的设计出口是**东边界** rows 219–222（FREE）；evaluator 的 `-trapz` 符号约定对本几何错误，故这里按东/南 +trapz、西/北 −trapz 重算（与 `E1_SHADOW_BASELINE` 同法）。原始回放 E_mass≈1.6e-4，通过 1e-3；这是数值质量结论，不代表模型有效。

## 4. 县城（80704100）与上游边界（80704000）

| 项 | 值 |
|---|---|
| 县城 5×5 窗口最大水深 | 30.90 m @ 217.0 h（2026-08-27 约） |
| 对应模型 WSE | 106.57 m（DEM 垂向基准未知） |
| 48 h 水深 | 8.06 m |
| 模型涨幅 | 22.84 m |
| 官方瞬时峰值 | 123.69 m @ 2026-08-25 07:30 |
| 80704000 边界格最大 WSE | 106.94 m @ 206.5 h |
| 80704000 官方瞬时峰值 | 124.59 m @ 2026-08-25 00:40（QVAR 边界，不独立） |

模型 WSE 峰值出现在模拟末段（217 h 附近，仍可能未退水/受初始条件影响）；绝对值与观测的差主要来自垂向基准未闭合，不能解释为水位误差。

## 5. GF-3 时间窗（原始算例复现参照，**不是**冻结参数影子基线，majority，0.05 m）

> 本节指标来自旧参数（n_c=0.035/k_f=1.0/dscale=1.0）+ 无稳态预热的原始 E1 算例复现；**不可**作为‘冻结 E2 参数’的 GF-3 验证结果引用。

共同有效 50 m 格 349857；13 个候选时刻；不选择 CSI 最高时刻。

| gf3_class_threshold | csi_min | csi_median | csi_max | pod_median | far_median | area_ratio_median |
|---|---|---|---|---|---|---|
| conservative | 0.0914 | 0.0966 | 0.0972 | 0.6264 | 0.8975 | 6.111 |
| permissive | 0.2311 | 0.242 | 0.2429 | 0.5872 | 0.7084 | 2.013 |
| primary | 0.1421 | 0.1498 | 0.1506 | 0.6179 | 0.8349 | 3.742 |

完整长表见 `P24R1_06_E1_original_replay_time_window_metrics.csv`，汇总见 `P24R1_06_E1_original_replay_time_window_summary.csv`。

## 6. 与 E1_SHADOW_BASELINE 的关系与结论

- 两个运行都是诊断，且**各只满足一半条件**：`E1_SHADOW_BASELINE` = 当前 builder + 冻结 E2 参数（缺原始地形/糙率/初场）；本回放 = 原始 E1 静态输入（旧 builder，n_c=0.035/k_f=1.0/dscale=1.0，无稳态预热；缺冻结 E2 参数）。
- 因此**没有一个运行同时满足 PLAN §P24R1-06 第 5 条的‘冻结 E2 参数/原始地形’**；不能把它们任一个单独当作 E1 影子基线或 GF-3 验证结论。
- 因此 GF-3 指标差异同时包含地形/糙率/预热/参数差异，**不能**归因为单一因素；两者只作为范围上的参照，不是对照实验。
- 原始回放 E_mass 通过 1e-3，说明原 E1 几何/边界在数值上是闭合的；但县城模型峰值仍偏晚且涨幅与官方峰值不可比（垂向基准未闭合）。
- 无论哪一个运行，都不改变 S11 FAIL / S12 LOCKED 的门禁状态；E1 不用于调参。
