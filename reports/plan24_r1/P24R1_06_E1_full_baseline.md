# P24R1-06 补充：同时满足‘冻结 E2 参数 + 原始 E1 地形’的影子基线

> **SHADOW_DIAGNOSTIC**。本文件是 PLAN §P24R1-06 第 5 条要求的 E1 shadow baseline 的补做：旧 builder 聚合地形/糙率 + 冻结 E2 参数 + 原始 E1 边界/降雨/初场。不改变 S11/S12，不用于调参。

## 1. 归类与设计

| 项 | 值 |
|---|---|
| 运行标签 | FROZEN_E2_PARAMS_PLUS_ORIGINAL_TERRAIN_BASELINE |
| 冻结 E2 参数 | n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75 |
| 原始地形口径 | 旧 builder：DEM=12.5m dem_channel 的 4×4 均值（冻结 dscale 后）；manning=12.5m manning 的 4×4 max（n_c/k_f 在 12.5m 施加） |
| 初始条件 | 原始 E1 start.wd（S3 设计断面深度×0.5，无 144h 稳态预热） |
| 边界/降雨 | 原始 E1 model.bci / model.bdy / net_rain.rain 原样 |
| 裁剪 | 658 列（原始 E1 东边界设计出口） |
| 与原始算例差异 | {'dem_cells_different': 532520, 'manning_cells_different': 707350, 'dem_max_abs_diff': 2.8852, 'manning_max_abs_diff': 0.03} |
| 与 E1_SHADOW_BASELINE 差异 | 地形/糙率/初场（旧 builder）；其余相同 |
| 与 E1_ORIGINAL_CASE_REPLAY 差异 | 参数 n_c/k_f/dscale 改为冻结 E2 值；其余（原始地形/初场/边界）相同 |

**为什么不做 144 h 稳态预热**：‘原始地形’包含原始 E1 的初场；144 h 稳态预热是当前 builder 为 E2 新增的步骤，不是冻结 E2 率定参数。保留原始初场使本运行相对原始算例只改变参数（n_c/k_f/dscale）；若需要“原始地形+冻结参数+预热”的对照，可另跑，本报告未做。


## 2. 运行与完整性

| 项 | 值 |
|---|---|
| solver / sha256 | /data/xiongjiabing/Projects/1215LISFLOOD/models/lisflood-fp-8.3/build/lisflood / e076598c5120c963… |
| GPU / 墙钟 | 2 / 100 s |
| 开始(本地) | 2026-12-19T15:03:24 |
| 快照数 / 末时刻 | 435 / 217.0 h |
| NaN / 负水深（抽查 5 快照） | 0 / 0 |
| 最大水深 | 54.98 m @ (434, (187, 344)) |

## 3. 质量账本

| 项 | 值 |
|---|---|
| v0 / v_end / ΔV (m³) | 10908535.0 / 3026700000.0 / 3015791465.0 |
| 边界入流 / 降雨 (m³) | 4018284190.0 / 1154697061.6 |
| 出流按边 (m³) | {'east': 2157828443.2, 'west': 0.0, 'north': 0.0, 'south': 0.0} |
| E_mass（修正出口符号） | 0.000123 |
| 门限 | 1e-3 → PASS |

## 4. 县城与上游边界

| 项 | 值 |
|---|---|
| 县城 5×5 最大水深 / 时刻 | 28.05 m @ 211.5 h |
| 对应模型 WSE | 105.53 m（DEM 垂向基准未知） |
| 48 h 水深 / 模型涨幅 | 7.12 m / 20.93 m |
| 官方瞬时峰值 | 123.69 m @ 2026-08-25 07:30 |

## 5. GF-3 时间窗（majority，0.05 m）

共同有效 50 m 格 349857；13 个候选时刻；不选择 CSI 最高时刻。

| gf3_class_threshold | csi_min | csi_median | csi_max | pod_median | far_median | area_ratio_median |
|---|---|---|---|---|---|---|
| conservative | 0.0924 | 0.0974 | 0.0978 | 0.6267 | 0.8966 | 6.063 |
| permissive | 0.2334 | 0.2435 | 0.2444 | 0.587 | 0.7061 | 1.998 |
| primary | 0.1436 | 0.151 | 0.1516 | 0.6181 | 0.8335 | 3.712 |

完整长表/汇总见 `P24R1_06_E1_full_baseline_time_window_{metrics,summary}.csv`。

## 6. 结论

- 本运行同时满足‘冻结 E2 参数’与‘原始 E1 地形/糙率/初场（旧 builder 聚合）’，是 PLAN §P24R1-06 第 5 条定义的 E1 shadow baseline。
- 但它仍是 SHADOW_DIAGNOSTIC；E1 不能作为未来盲验证，不用于调参；若据此修改模型，E1 成为开发诊断数据，未来盲测需 E3 等未用事件。
- 与另两次运行的关系：`E1_SHADOW_BASELINE` 缺原始地形/糙率/初场；`E1_ORIGINAL_CASE_REPLAY` 缺冻结 E2 参数；本运行补齐参数与地形两项（保留原始初场，无 144h 稳态预热）。
- 无论哪一个运行，都不改变 S11 FAIL / S12 LOCKED。
