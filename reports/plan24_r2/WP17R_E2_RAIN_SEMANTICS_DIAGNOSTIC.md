# WP17-R：正式 E2 降雨语义修正的独立诊断（E2_RAIN_SEMANTICS_DIAGNOSTIC）

- 状态：`EXECUTED_DIAGNOSTIC`（DIAGNOSTIC_ONLY；**非正式验收**）
- 执行：`2026-12-21T14:35:10+00:00`；脚本 `scripts/plan24_r2/24r2_wp17r_rain_semantics_diag.py`
- 运行：`P24R2-WP17R-E2-RAIN-SEM-DIAG`（0–240 h，全 481 快照）；smoke: `P24R2-WP17R-E2-RAIN-SEM-DIAG-SMOKE6H`、`...-SMOKE48H`
- 求解器：`models/lisflood-fp-8.3/build/lisflood`（sha256 `e076598c…60ab16`，与 C0 E2 基线同一二进制）
- 门禁：S11 **FAIL 仍未变**；S12 LOCKED；E1 shadow；E3 NOT_OPEN；WP06 GATE_NOT_PASSED；未改任何历史 E2 文件/哈希/评分。

## 1. 做了什么（唯一改动：降雨语义）

1. **原始 IMERG 复核**（本轮直接从 HDF5 读取）：`Grid/precipitation` units = **`mm/hr`**，`FileHeader:TimeInterval = HALF_HOUR`，
   `Grid/time` = `seconds since 1980-01-06 00:00:00 UTC`，ProductVersion 07B。每个 30 min 文件是**该半小时的雨率 mm/hr**，不是深度。
   正确小时深度 = 两片 rate 平均（× 0.5 h）= `mean(r1,r2)`，而不是旧 `r1+r2`（2× 高估）。见 `WP17R_IMERG_RAW_METADATA_CHECK.csv`。
2. **从 C0 E2 基线复制新目录** `P24R2-WP17R-E2-RAIN-SEM-DIAG`：只替换 `net_rain.rain`（旧 `net_scs` 基于 `r1+r2` 的 233.9031 mm → 新 `mean(r1,r2)` + SCS-CN65 的 116.9516 mm）；
   `dem.asc / manning.asc / start.wd / model.bci / model.bdy / run.par / stage.stage` 逐位与 C0 基线相同（单因素门禁 PASS，见 `staging_manifest.json`）。
   未改 C0 任何文件、未改评分器、未改时间窗、未改任何其他物理因素。
3. **检查依赖输入**：初始场来自 48 h 稳态预热，其 net_rain 全 0（`spinup` 不受影响，WP17 已证）；本算例的产流/入渗只有通过 `net_rain.rain`（SCS-CN65 已含初损）这一条路径，
   无独立下渗/产流文件可改；`model.bdy`（边界）、DEM、糙率、`stage.stage` 与 `run.par` 均与基线逐位相同。故除 `net_rain.rain` 外无漏改依赖项。
4. **smoke**：6 h → rc=0；48 h → rc=0（覆盖降雨开始后段），随后完整 0–240 h。三次运行同一 binaries、同 GPU。
5. **完整 0–240 h**：rc=0，wall=123.02 s，gpu=2；快照 481 个，NaN=0，负水深=0，健康=True。`eval_official == eval.json`: True。

## 2. 雨量差异（逐像元/逐时段/子流域/全域）

| 范围 | old mm | corrected mm | delta |
|---|---:|---:|---:|
| C0 6×9 0–240（模型实际降雨，rain_total） | 233.9031 | 116.9516 | −116.9515 (×0.5) |
| C0 6×9 0–240 net_scs（CN65，240 个逐时值解析和） | 124.2654 | 35.4634 | −88.8019 |
| C0 6×9 0–240 net_scs（241 行文件含 t=240 端点） | 124.2992 | 35.4763 | −88.8229 |
| C0 6×9 0–240 net_scs（applied 积分 0.5v0+…+1.5v239） | 124.2826 | 35.4699 | −88.8127 |
| E2 AOI 6×10 0–288 | 247.1846 | 123.5923 | ×0.5 |
| 1272.4 km² 子流域（C0 域外，WP12 /2 已修正） | 502.1781 | 251.0891 | ×0.5 |

**定义核对（`WP17R_DEFINITION_CHECK.csv`）：** 233.9031/116.9516 是 240 个逐时 rain_total 之和（6×9，cos(lat) 权重，不含 t=240 端点）；
124.2992 是 241 行 `net_rain.rain` 文件之和（含 09_case 追加的 t=240 端点值）；35.4634 是 corrected 的 240 个逐时 scs_net_rain 之和，
与 124.2992 不同口径（同口径 corrected=35.4763）。三个净雨口径一并列出，避免混比。

逐像元(54 cells) `WP17R_RAIN_DIFF_BY_CELL.csv`；逐时(240 h) `WP17R_RAIN_DIFF_BY_HOUR.csv`；逐时段(24h block+pre/event/total) `WP17R_RAIN_DIFF_BY_PERIOD.csv`。
差异网格 `data/processed/plan24_r2/rain_semantics/wp17r_rain_diff_grid.npz`。**整域均匀 ×0.5**（每格 old→new），无格点被特殊处理。

## 3. 新旧雨量水量对照（0–240 h）

| 量 | C0 基线 | 诊断 | Δ / % |
|---|---:|---:|---:|
| inflow.rain_m3 | 496,070,338.5 | 141,583,696.0 | -354,486,642.5 (-71.46%) |
| inflow.boundary_m3 | 1,498,090,651.1 | 1,498,090,651.1 | 0.0 |
| inflow.total_m3 | 1,994,160,989.6 | 1,639,674,347.1 | -17.78% |
| outflow.total_m3 | 1,506,200,454.3 | 1,473,936,916.8 | -2.14% |
| volume.dv | 483,044,982.5 | 163,054,982.5 | -66.24% |
| **E_mass** | 0.002465 | 0.001636 | -0.000829 |

## 4. 站点水位/洪峰（同评分器、同观测、同窗口）

| 站 | 指标 | 基线 | 诊断 | Δ |
|---|---|---|---:|
| 80704100 | nse_rise | 0.87 | 0.893 | 0.023 |
| 80704100 | rmse_rise_m | 1.0103 | 0.9168 | -0.0935 |
| 80704100 | peak_timing_h | 8.05 | 7.57 | -0.48 |
| 80704100 | sim_peak_m | 14.802 | 14.562 | -0.24 |
| 80704100 | sim_peak_t_h | 152.05 | 151.57 | -0.48 |
| 80704100 | sim_rise_m | 9.451 | 9.21 | -0.241 |
| 80704000 | nse_rise | 0.8755 | 0.8465 | -0.029 |
| 80704000 | rmse_rise_m | 1.2348 | 1.3711 | 0.1363 |
| 80704000 | peak_timing_h | 1.47 | 0.67 | -0.8 |
| 80704000 | sim_peak_m | 12.384 | 12.252 | -0.132 |
| 80704000 | sim_peak_t_h | 138.47 | 137.67 | -0.8 |
| 80704000 | sim_rise_m | 8.149 | 8.019 | -0.13 |

## 5. 淹没/水量账本（描述性；E2 无 SAR 观测）

E2 无同期 SAR（WP19 `event_site_validation_matrix.csv` M008 = `none_2026_07`，不得用 2024 S1 / 2026-08 GF-3 代替），
因此“SAR 时刻淹没范围”对 E2 不适用；以下为 `pipeline.scan` 描述性阈值统计（0.1/0.3/0.5 m），**不是观测验证**：

- max extent h>0.1: 370.452 → 256.065 km²
- max extent h>0.3: 329.798 → 203.63 km²
- max extent h>0.5: 293.548 → 158.735 km²
- `wd_max` 37.518 → 37.399；`n_wd_nan` 0→0，负水深 0→0

## 6. 结论与裁决

- **裁定：`NEEDS_MORE_EVIDENCE`（DIAGNOSTIC_ONLY）**：本诊断只回答“把 IMERG 语义错误按正确语义修正后，2016 E2 C0 的水动力结果会变多少”，
  它**不是**正式验收，不得回写旧 E2、不得改 S11 FAIL。
- **方向**：降雨净输入由 124.30 → 35.46 mm（−71.5%），降雨体积 496.07 → 141.53 Mm³（=总入流 24.9% → 7.1%）；
  见 `WP17R_RUN_COMPARISON.csv` / `WP17R_STATION_COMPARISON.csv` / `WP17R_INUNDATION_COMPARISON.csv`。
- 限制：只做单次确定性诊断（一个 CN=65、一个求解器、一个窗口），不是重标定，不构成新验证；旧 E2、S11、正式门禁一字未改。
- 下一步：若需把修正语义提升为正式，须用户授权并重预注册 E3 输入（E3 仍 NOT_OPEN）；不据此把 S11 改 PASS 或改门限。
