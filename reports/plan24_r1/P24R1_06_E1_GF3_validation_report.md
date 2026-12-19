# P24R1-06 E1 GF-3 影子验证报告

> **SHADOW_DIAGNOSTIC**：本报告不改变 S11/S12 门禁，不宣称 E1 盲验证通过，未用 E1 调参。若根据本报告修改模型，E1 即成为开发诊断数据，未来盲验证需另选事件（如 E3）。

## 1. 运行与冻结

| 项 | 值 |
|---|---|
| run | runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base |
| 模式 | diagnostic_only=true / shadow_diagnostic=true |
| 参数 | n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75（冻结 E2 参数） |
| solver | /data/xiongjiabing/Projects/1215LISFLOOD/models/lisflood-fp-8.3/build/lisflood |
| solver_sha256 | e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16 |
| GPU | 2 |
| 开始(本地) | 2026-12-19T10:47:27 |
| 墙钟 | 103 s |
| 快照数 | 435 |
| 日志 | runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base/run.log |

### 1.1 本运行在计划中的归类（重要）

| 项 | 值 |
|---|---|
| 运行标签 | FROZEN_PARAM_DIAGNOSTIC_BASELINE（冻结 E2 参数的诊断基线） |
| 满足‘冻结 E2 参数’ | 是（n_c=0.03,k_c=1.0,k_f=0.8,dscale=0.75；solver_sha256=e076598c5120… 已冻结） |
| 满足‘原始 E1 地形’ | 否（使用当前 builder 的 12.5m burn 后走廊最小床面；旧 E1 为 dem_channel 4×4 均值，20557 格不同；manning 705543 格不同） |
| 满足‘原始 E1 糙率’ | 否（当前 builder 99 值、n_c=0.03/k_f=0.8；旧 E1 为 manning max 聚合 6 值、n_c=0.035/k_f=1.0） |
| 满足‘原始 E1 初场/预热’ | 否（当前为 144 h 稳态预热；旧 E1 为 S3 设计断面 h×0.5、无稳态预热） |
| 是否计划要求的完整影子基线 | **否**。PLAN §P24R1-06 第 5 条要求同时满足‘冻结 E2 参数/原始地形’；本运行只满足前者。原 E1 输入回放（P24R1_06_E1_original_case_replay.md）只满足后者。两者并列、各缺一项，均不得单独当作完整影子基线或 GF-3 验证结论。 |
| 结论用途 | 仅作冻结参数下的诊断；不改变 S11/S12，不用于调参 |

## 2. 前置检查与可复现性

| check | value |
|---|---|
| allow_e1_execution_in_config_plan22 | False |
| e1_allowed_function_found | True |
| e1_case_exists | True |
| e1_has_no_results | True |
| e1_grid | {'ny': 1075, 'nx': 658, 'trim_to_col': 658} |
| e1_boundary_station | 80704000 |
| e1_initial_condition_method | S3 设计断面深度 × frac（非干格起算） |
| e1_initial_condition_is_steady_spinup | False |
| e1_params | {'resroot': 'res', 'dirroot': '.', 'DEMfile': 'dem.asc', 'manningfile': 'manning.asc', 'startfile': 'start.wd', 'bcifile': 'model.bci', 'bdyfile': 'model.bdy', 'rainfall': 'net_rain.rain', 'sim_time': |
| e1_frozen_params_match_E2 | True |
| e1_boundary_limitations | E1 upstream boundary = 80704000 (宁明站) QVAR → 宁明不再是独立验证；E1 无 80704100/80703500 逐时序列，县城只有官方峰值；左江龙州下游边界 QVAR(实测) 已包含；边界资料完整但 E1 无预率定 spinup。 |
| e1_has_hourly_80704100 | False |
| gf3_common_valid_available | True |
| gf3_masks_ready | True |
| e1_shadow_prereq_pass | True |

- **重要**：旧 E1 case `runs/E1/50m-base-imerg` 由 S9 时期旧 builder 生成（4×4 均值聚合河床、manning max 聚合、n_c=0.035、k_f=1.0、dscale=1.0、无稳态预热），当前 `09_case.py` 已改为 12.5 m burn + 角点 min 聚合 + 稳态 spinup。**当前 builder 不能逐位重建旧 E1**（实测 dem 有 20557/707350 格差异、manning 有 705543 格差异）。本报告没有声称复现旧 E1；影子运行是用当前 builder + 冻结 E2 参数显式新建。该差异登记为可复现性限制。

## 3. 边界限制

- 东边界 80704000（宁明）QVAR 是上游入流 → 宁明站不能作为独立水位验证；此处只报告来自边界的诊断。
- 西边界 80702200（龙州）QVAR；东边界另有出流段（左江下游，upa≈26789），北边界短槽（upa≈6254）FREE。evaluator 的 `-trapz` 出口符号对东边界出流是错的，重算后 E_mass 仍超限。
- 80704100（县城）无 E1 逐时数据 → 只比较官方峰值；80703500（那堪）不在 E1 域。
- 影子算例是显式新建的（不是旧 E1 原目录），原始 `runs/E1/50m-base-imerg` 未被写入。

## 4. 运行完整性 / 质量账本

| 项 | 值 |
|---|---|
| NaN 计数(抽查 7 个快照) | 0 |
| 负水深计数(抽查 7 个快照) | 0 |
| v0 (m³) | 1.141e+08 |
| v_end (m³) | 2.434e+09 |
| ΔV (m³) | 2.32e+09 |
| 边界入流 (m³) | 4.018e+09 |
| 降雨入流 (m³) | 1.155e+09 |
| 出流 (m³) | 2.846e+09 |
| E_mass 正式 evaluator | 1.101 |
| E_mass 修正出口符号后 | 0.001297 |
| 门限 | 1e-3（二者均未通过） |

## 5. GF-3 时间窗结果（只在共同有效区内）

模型域内共同有效 50 m 格 349857 个 = 874.64 km²。候选时刻 14 个（08:00±6 h，1 h 步长），模型快照 0.5 h；未插入/外推观测。时间窗的 08:00±6 h 是旧约定，不是观测精度；不选择 CSI 最高时刻。

### 5.1 时间窗分布（minor 阈值 0.05 m，majority，8/24 水体）

| gf3_class_threshold | csi_min | csi_median | csi_max | pod_median | far_median | area_ratio_median |
|---|---|---|---|---|---|---|
| conservative | 0.0959 | 0.0998 | 0.1006 | 0.6181 | 0.8934 | 5.77 |
| permissive | 0.2397 | 0.2468 | 0.2487 | 0.5776 | 0.698 | 1.901 |
| primary | 0.1486 | 0.154 | 0.1554 | 0.609 | 0.8286 | 3.533 |

完整的 min/中位/max/10–90 分位见 `reports/plan24_r1/P24R1_06_E1_time_window_summary.csv`；逐候选、逐阈值的长表见 `P24R1_06_E1_time_window_metrics.csv`。

### 5.2 分类阈值与水深阈值（8/24 08:00，majority）

| gf3_class_threshold | depth_threshold_m | csi | pod | far | area_ratio |
|---|---|---|---|---|---|
| conservative | 0.05 | 0.1005 | 0.6181 | 0.8929 | 5.77 |
| conservative | 0.1 | 0.1018 | 0.616 | 0.8913 | 5.669 |
| conservative | 0.15 | 0.1025 | 0.6138 | 0.8905 | 5.603 |
| conservative | 0.3 | 0.105 | 0.6113 | 0.8875 | 5.435 |
| permissive | 0.05 | 0.2486 | 0.5776 | 0.6962 | 1.901 |
| permissive | 0.1 | 0.2512 | 0.5757 | 0.6918 | 1.868 |
| permissive | 0.15 | 0.2526 | 0.5739 | 0.6891 | 1.846 |
| permissive | 0.3 | 0.2571 | 0.5708 | 0.6813 | 1.791 |
| primary | 0.05 | 0.1552 | 0.609 | 0.8276 | 3.533 |
| primary | 0.1 | 0.1571 | 0.607 | 0.8251 | 3.471 |
| primary | 0.15 | 0.1581 | 0.6049 | 0.8237 | 3.431 |
| primary | 0.3 | 0.1617 | 0.6023 | 0.819 | 3.328 |

### 5.3 观测新增水体 vs 模型事件以来新增水体

GF-3 `new_water` 是 8/24 相对 8/6 的新增；模型 `new_since_event_start` 是候选时刻相对 8/20 00:00（事件开始）的新增，两者基线不同，只能作为诊断对照。

| simulated | gf3_class_threshold | csi_median | pod_median | far_median | area_ratio_median |
|---|---|---|---|---|---|
| new_since_event_start | conservative | 0.0934 | 0.4974 | 0.8965 | 4.763 |
| new_since_event_start | permissive | 0.2158 | 0.466 | 0.7119 | 1.604 |
| new_since_event_start | primary | 0.141 | 0.4929 | 0.8344 | 2.953 |

**解释限制**：CSI 很低且面积比约 1.9–5.8，显示影子算例在 8/24 时间窗模拟的淹没范围远大于 GF-3 观测；不能据此评价模型有效性，只能说明：①在冻结 E2 参数下 E1 事件的范围偏差很大；②单期 GF-3 仅能作为时间窗诊断。

## 6. 官方峰值比较（与整点序列分开）

| comparison | observed | observed_time | observed_kind | model | model_time | model_kind | timing_diff_h | datum_note | rise_note |
|---|---|---|---|---|---|---|---|---|---|
| 80704100 WSE (datum unclosed) | 123.7 | 2026-08-25 07:30 | official_instantaneous | 102.4 | 2026-08-26 17:54:00 | window max WSE (wet cells >0.05 m) | 34.4 | DEM vertical datum unknown; absolute model−observed WSE not comparable | county has no E1 hourly series; official peak only |
| 80704000 WSE (upstream QVAR boundary, not independent) | 124.6 | 2026-08-25 00:40 | official_instantaneous | 103.4 | 2026-08-26 08:00:00.937500 | upstream boundary cell WSE | 31.33 | boundary cell; station is QVAR inflow → not a validation target | model WSE rise from event start 89.74 to 103.4 = 13.66 m; hourly observed rise 124.59−111.09 = 13.50 m |
| 80704000 hourly peak (E1 table) | 124.6 | 2026-08-24 23:00 | hourly_max | 103.4 | 2026-08-26 08:00:00.937500 | upstream boundary cell WSE | 33 | hourly table maximum; official instantaneous 8/25 00:40 differs 1 h 40 min | not automatically corrected |

**垂向基准**：模型 WSE = 模型 DEM 高程 + 水深；DEM 垂向基准未知，与水文站 Z 的绝对高程不可直接比较，上表绝对差无物理意义；只报告时间差和相对涨幅，且须保留基准未闭合。


## 7. 结论（诊断，不是验证 PASS）

- 在冻结 E2 参数下，E1 诊断运行完成且无数值异常；**但地形/糙率/初场不是原 E1**，因此本运行不满足 PLAN §P24R1-06 第 5 条‘冻结 E2 参数/原始地形’的完整影子基线定义，只能称为冻结参数诊断基线；
- E_mass 仍超 1e-3（修正出口符号后 0.0013）；正式 evaluator 的 1.1009 是东边界出口符号错误导致，已记录、不修改 evaluator；
- 县城模型峰值时间比官方瞬时峰值晚约 34.4 h；宁明为 QVAR 边界、不独立；
- GF-3 8/24 时间窗 CSI 中位数：conservative 0.0998、primary 0.1540、permissive 0.2468（0.05 m、50 m majority）；面积比中位数 5.77/3.53/1.90；分类阈值影响大于时间窗影响；
- 时间窗、阈值敏感性与共同有效区均已报告；未选择最优时刻；
- 不改变 S11/S12；E1 未用于调参。
