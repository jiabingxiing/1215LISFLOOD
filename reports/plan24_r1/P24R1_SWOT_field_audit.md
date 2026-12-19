# P24R1 SWOT 字段与质量审计（§8；仅数据审计）

> 本轮不做河床反演；本报告为 P24-R2 建立数据目录与质量元数据。

## 1. 盘点与版本

| 项 | 值 |
|---|---|
| Reach granule（inventory） | 2821 |
| Node granule（inventory） | 234 |
| 磁盘 Node zip | 1041 |
| 版本 token（缓存 version_token 列） | {"PID0": 1468, "PGD0": 1319, "nan": 189, "PID2": 73, "PIC2": 6} |
| 版本 token（按文件名重新解析，准） | {"PID0": 1582, "PGD0": 1386, "PID2": 81, "PIC2": 6} |
| 非 PID0（以文件名为准） | 1473；缓存列 Excel 为空导致少计 75 行（189 行 version_token 为 NaN，其中 75 行文件名是 PGD0/PID2/PIC2） |
| inventory is_early_test | 1398（与文件名 token!=PID0 计数 1473 不一致；缓存标志已过时；两者并列报告，不混用） |
| Ming River reach ID | 34 个（062_AS 的 21 个 ID 全部包含在 这 34 个内；新增 pass 不新增 ID） |
| Ming reach 记录 | 4967 行（4 个 pass；299_AS 无 Ming 记录，062_AS 与 577_AS 覆盖 2026 事件窗口） |
| Ming node 记录（AOI） | 109820 行 |
| 真实字段数（reach / node） | 94 / 29 |
| wse_qual 字段 | **不存在**（reach 126 字段、node 均无 wse_qual） |
| 质量字段 | overall `reach_q`/`node_q`（0 good/1 suspect/2 degraded/3 bad，flag_meanings 来自 SHP XML）；`reach_q_b`/`node_q_b` 位掩码；变量级无 wse_qual |

## 2. 23 vs 34 reach ID 核对

- 5 个宁明相关 pass（062/271/299/340/577）全部 Ming River reach ID：34 个；062_AS 的 21 个 ID 与既有 34 个完全重合，299_AS 无 Ming 记录。
- 既有样本 `ningming_reach_timeseries.csv` 中重合：23 个。
- 不在样本内的 11 个 ID 是采样 AOI（106.70–107.90E / 21.75–22.65N）之外的上下游 Ming River 河段；加上样本内 23 个 = 34，差值可解释（样本内这 23 个 ID 的 p_lon/p_lat 全部落在该 AOI）。

| product | pass | granule |
|---|---|---|
| node | 271_AS | 56 |
| node | 299_AS | 65 |
| node | 340_AS | 60 |
| node | 577_AS | 53 |
| reach | 062_AS | 53 |
| reach | 271_AS | 56 |
| reach | 299_AS | 65 |
| reach | 340_AS | 61 |
| reach | 577_AS | 54 |

## 3. 字段映射

| 项 | 值 |
|---|---|
| reach 实际字段数 | 101 |
| 是否含 wse_qual | False |
| 变量级质量字段 | 不存在（RiverSP 用 overall + 位掩码） |
| overall 质量字段 | reach_q / node_q |
| 位掩码字段 | reach_q_b / node_q_b |
| 缺失的预期字段 | ['load_tidep', 'ice_thick', 'ice_rough', 'n_dark', 'n_med', 'n_bright', 'n_total', 'p_width_var', 'p_area', 'p_area_var', 'p_slope', 'p_slope_var', 'p_dschg', 'p_dschg_var', 'p_dark', 'p_dark_var'] |
| wse_u 存在 | True |

说明：字段清单来自本地 granule 的真实 DBF 列名；未假定 `wse_qual`。`reach_q_b` flag_meanings（SHP XML 证据）示例：classification_qual_suspect、geolocation_qual_suspect、few_wse_observations、no_wse_observations、no_observations。Node 另有 wse_sm_q/wse_sm_q_b（平滑后 WSE）。

## 4. 质量标志频次与三档集合

| 档 | 定义 | 用途 |
|---|---|---|
| strict | overall_q==0 且 wse/wse_u 有效（u>0）且无 no_observations/no_wse_observations/bad 位； | 主分析（避免 suspect） |
| inclusive | overall_q∈{0,1} 且 wse 有效（排除 bad/degraded）； | 敏感性（保留 suspect） |
| raw-audit | 全部记录保留并标注质量； | 标志传播/覆盖率检查 |

各 pass Ming River reach 三档计数：

| pass_ | n | strict | inclusive | raw_audit | wse_u_valid |
|---|---|---|---|---|---|
| 062_AS | 1092 | 0 | 399 | 1092 | 730 |
| 271_AS | 1064 | 5 | 287 | 1064 | 514 |
| 340_AS | 1380 | 9 | 511 | 1380 | 803 |
| 577_AS | 1431 | 0 | 536 | 1431 | 892 |

频次表见 `swot_quality_flag_frequency.csv`（含 reach_q/reach_q_b/node_q/node_q_b 值频次、wse/wse_u 缺失率、给定 reach_q 的 wse_u 中位数）。

## 5. 时间与稀疏性

- 时间列：`time_str`（UTC，Z 结尾）；`time`/`time_tai` 为 2000-01-01 UTC 秒（TAI−UTC=37 s 已核对）；保留 raw `time_str`，新增 `time_utc` 与 `time_local`（Asia/Shanghai）。
- SWOT 是离散过境，**不做任何时间插值**；不做逐小时 WSE 重建。

事件窗口覆盖（Ming River 记录）：

| event | n_records | n_passes | n_reaches | passes |
|---|---|---|---|---|
| E2 | 1958 | 1 | 21 | ['577_AS'] |
| E1 | 1008 | 2 | 21 | ['062_AS', '577_AS'] |

## 6. 2026 事件覆盖

| product | pass_ | n | time_min | time_max | n_reach |
|---|---|---|---|---|---|
| all | 062_AS | 54 | 2026-07-12 17:15:22+08:00 | 2026-08-23 10:45:37+08:00 | 18 |
| all | 271_AS | 388 | 2026-07-20 04:40:43+08:00 | 2026-08-30 22:10:57+08:00 | 16 |
| all | 340_AS | 887 | 2026-07-01 18:52:36+08:00 | 2026-08-12 12:22:47+08:00 | 22 |
| all | 577_AS | 3904 | 2026-07-10 06:18:31+08:00 | 2026-08-20 23:48:43+08:00 | 21 |

## 7. 结论与限制

- 34 个 Ming River reach ID 已全部纳入 crosswalk；23 vs 34 差异是 AOI 采样，不是数据缺失；
- RiverSP 无 `wse_qual`；质量用 overall `reach_q`/`node_q` 与位掩码；
- 版本 token 混杂（PID0/PGD0/PID2/PIC2）；缓存 inventory 的 version_token 有 189 行 NaN（其中 75 行文件名是 PGD0/PID2/PIC2），以文件名重新解析的非 PID0=1473（缓存列为 1398，is_early_test=1398）。不得混用不同 processing baseline；
- 本轮仅审计、未做分类/率定；
- Node 的 DBF `lon`/`lat` 有非法 -999999999999，AOI 用几何坐标；
- SWOT 是稀疏离散观测，不能做逐小时插值，也不能替代宁明 QVAR；
- 本轮不执行河床反演。
