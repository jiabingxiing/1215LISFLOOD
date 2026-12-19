# P24R1-06 GF-3 过境时间不确定性 与 E1 影子验证协议

本文件是**协议**，不是验证结论。E1 任何输出均标 `SHADOW_DIAGNOSTIC`，不改变 S11/S12 门禁状态，不用于参数调整。

## 1. 时间证据

- GF-3 8/6、8/24 仅有文件名日期；交付目录无元数据 XML/RPC/轨道文件；精确过境时刻不可恢复（见 P24R1_04）。
- 旧项目登记 2026-08-24 08:00 本地 ±6 h，仅为约定窗口，**不是观测精度**。
- 本轮以 13 个候选时刻（08:00±6 h，1 h 步长；Asia/Shanghai）做全窗口敏感性；**不选择 CSI 最高的时刻**替代真实时间；不把窗口最大值当结果。
- 报告全窗口的 CSI/POD/FAR/F1/IoU/面积比分布（min/中位/max/10–90 分位），并把观测时间不确定性与分类阈值不确定性分开计算，再给联合影响。

## 2. 候选时间（Asia/Shanghai，2026-08-24）

| local_time | offset_h |
|---|---|
| 2026-08-24 02:00 | -6 |
| 2026-08-24 03:00 | -5 |
| 2026-08-24 04:00 | -4 |
| 2026-08-24 05:00 | -3 |
| 2026-08-24 06:00 | -2 |
| 2026-08-24 07:00 | -1 |
| 2026-08-24 08:00 | 0 |
| 2026-08-24 09:00 | 1 |
| 2026-08-24 10:00 | 2 |
| 2026-08-24 11:00 | 3 |
| 2026-08-24 12:00 | 4 |
| 2026-08-24 13:00 | 5 |
| 2026-08-24 14:00 | 6 |

## 3. E1 影子运行原则

1. 冻结 E2 率定参数：n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75；solver binary、DEM/roughness、forcing 生成链、E1 原始边界与 rainfall 全部按哈希冻结。
2. 独立目录：`runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/`；不写入 `runs/E1/50m-base-imerg`；不修改 `allow_e1_execution: false`，不调用/改写 `e1_allowed()`。
3. 80704000（宁明）是 E1 上游 QVAR 边界 → 不再作为独立水位验证站；80704100（县城）无 E1 连续小时序列 → 只比较官方峰值（123.69 m @2026-08-25 07:30）；80703500（那堪）不在 E1 域内。
4. 左江龙州/崇左下游边界：E1 只有龙州 80702200 QVAR（实测），崇左未在 E1 域；边界资料按原样使用，不调边界使 GF-3 指标变好。
5. 先跑原始 E2 冻结参数/原始 DEM 的 E1 shadow baseline；若拓扑候选通过独立几何审计，可另跑 E1_SHADOW_TOPO，仍用同一参数/强迫/边界。
6. 两个分支均 `diagnostic_only=true`；若 E1 被用于修改模型，E1 不再是未来独立盲测集，报告首页必须写明并规划 E3。
7. 单次卫星水体范围不是全过程真值，仅比较实际采集时间附近模型状态（时间窗方式，不用单一时刻）。

## 4. E1 前置检查（脚本执行时装填）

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
| e1_params | {'resroot': 'res', 'dirroot': '.', 'DEMfile': 'dem.asc', 'manningfile': 'manning.asc', 'startfile': 'start.wd', 'bcifile': 'model.bci', 'bdyfile': 'model.bdy', 'rainfall': 'net_rain.rain', 'sim_time': '781200', 'initial_tstep': '5', 'cfl': '0.7', 'depththresh': '1e-3', 'massint': '60', 'saveint': '1800', 'maxint': '781200', 'nodata_elevation': '-9999.0', 'drain_nodata': None, 'ascii_out': None, 'output_precision': '3', 'acceleration': None, 'cuda': None, 'stagefile': 'stage.stage'} |
| e1_frozen_params_match_E2 | True |
| e1_boundary_limitations | E1 upstream boundary = 80704000 (宁明站) QVAR → 宁明不再是独立验证；E1 无 80704100/80703500 逐时序列，县城只有官方峰值；左江龙州下游边界 QVAR(实测) 已包含；边界资料完整但 E1 无预率定 spinup。 |
| e1_has_hourly_80704100 | False |
| gf3_common_valid_available | True |
| gf3_masks_ready | True |
| e1_shadow_prereq_pass | True |

## 5. 运行前必须满足的条件

- GF-3 掩膜/共同有效区/时间窗（P24R1-05/06）已完成；
- E1 边界输入完整、单位明确（QVAR m³/s, PS=Q/dx）；
- 冻结参数与 solver binary 哈希齐全；
- E1 初始场：现有 E1 case 的 start.wd 为 'S3 设计断面深度 × frac' 非稳态，**不是** 48 h 稳态预热末态。影子运行需先用 E1 事件 t=0 的恒定低流量做 spinup（与 E2 的 09b 流程同法；E1 上游 80704000 QVAR 事件起点流量），否则 NSE_rise 会被初始场偏移污染。spinup 结果与参数必须记入 manifest。

## 6. 报告口径

- 水位：仅官方峰值约束；宁明站只报告作为边界的角色，不报告水位验证；
- 淹没范围：CSI/POD/FAR/F1/IoU、面积比、边界距离（若可靠）；水深阈值 0.05/0.10/0.15/0.30 m 与 GF-3 三分类阈值联合；
- 时间窗：全窗口分布，不只报最高分；
- 所有输出写 `SHADOW_DIAGNOSTIC`；最终结论只能是 P24R1_* 五种之一。
