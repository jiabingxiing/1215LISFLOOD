# WP34：E2 降雨单位/时间支持修正后的物理响应与水文指标对照

- 状态：`EXECUTED_DIAGNOSTIC`（R1 为 WP17R 诊断版本；R2 为未验证 CN 敏感性）；生成：2026-12-22T08:38:23+00:00
- 脚本：`scripts/plan24_r2/24r2_wp34_rain_correction_hydro_response.py`
- R0：`runs/plan24_r2/P24R2-C0-E2-BASE`（历史，2× 高估雨量，只读）
- R1：`runs/plan24_r2/P24R2-WP17R-E2-RAIN-SEM-DIAG`（修正雨量 + SCS-CN65，单因素）
- R2：CN60/CN80/CN100 修正雨量敏感性（**未验证参数敏感性，不是率定/验证**）
- 求解器：同一 `models/lisflood-fp-8.3/build/lisflood`（GPU CUDA acc，sha256 `e076598c5120c963…`）；R0/R1/R2 均 0–240 h、481 快照、rc=0。
- 门禁未动：S11 **FAIL**（R0 E_mass 0.002465；R1 0.001636 仍 > 1e-3）；S12 LOCKED；E1 shadow；E3 NOT_OPEN。

## 1. 单因素可比性（先证明，再比较）

- R1：仅差异输入 = ['net_rain.rain']；binary=True，eval=True，run.par=True，HOO 提取器=True，HOO 算子=True，河段定义=True。
- R2_CN60：仅差异输入 = ['net_rain.rain']；binary=True，eval=True，run.par=True，HOO 提取器=True，HOO 算子=True，河段定义=True。
- R2_CN80：仅差异输入 = ['net_rain.rain']；binary=True，eval=True，run.par=True，HOO 提取器=True，HOO 算子=True，河段定义=True。
- R2_CN100：仅差异输入 = ['net_rain.rain']；binary=True，eval=True，run.par=True，HOO 提取器=True，HOO 算子=True，河段定义=True。

其余 7 个 solver 输入（dem/manning/start.wd/model.bci/model.bdy/run.par/stage.stage）逐位一致。

## 2. 雨量与水量账本

| 变体 | 修正后（net/gross） | 模型 240 h 文件雨量 mm | rain_m3 | boundary_m3 | dV m3 | Qout m3 | E_mass |
|---|---|---:|---:|---:|---:|---:|---:|
| R0_LEGACY_E2_2X_RAIN | net/gross=0.531 | 124.2648 | 496,070,338.5 | 1,498,090,651.1 | 483,044,982.5 | 1,506,200,454.3 | 0.002465 |
| R1_RATE_CORRECTED_CN65 | net/gross=0.303 | 35.4633 | 141,583,696.0 | 1,498,090,651.1 | 163,054,982.5 | 1,473,936,916.8 | 0.001636 |
| R2_CN60_UNVALIDATED_SENSITIVITY | net/gross=0.234 | 27.3481 | 109,189,256.3 | 1,498,090,651.1 | 132,644,982.5 | 1,472,174,224.4 | 0.001531 |
| R2_CN80_UNVALIDATED_SENSITIVITY | net/gross=0.554 | 64.7880 | 258,634,700.2 | 1,498,090,651.1 | 271,164,982.5 | 1,482,165,335.5 | 0.001933 |
| R2_CN100_UNVALIDATED_SENSITIVITY | net/gross=1.000 | 116.9526 | 466,831,932.2 | 1,498,090,651.1 | 454,124,982.5 | 1,505,977,200.3 | 0.002453 |

口径说明：`eval.inflow.rain_m3` 用 241 行文件全和（含 t=240 端点同名重复）
`rain_ledger` 同时给出 240 行和、241 行和、trapz 与 applied，**不得混比**；R0 的 gross 233.9031 mm 与 R1 116.9516 mm 来自 C0 6×9 全域 cos(lat) 面平均（WP17R）。

## 3. 水文站点（同评分器/同观测/同窗口）

| 站 | nse_rise R0→R1 | RMSE_rise m R0→R1 | 峰时差 h R0→R1 | sim_peak_m R0→R1 |
|---|---|---|---|---|
| 80704100 | 0.87 → 0.893 | 1.0103 → 0.9168 | 8.05 → 7.57 | 14.802 → 14.562 |
| 80704000 | 0.8755 → 0.8465 | 1.2348 → 1.3711 | 1.47 → 0.67 | 12.384 → 12.252 |

站点观测单位/基准仍为旧协议（datum_closed=False），只有相对涨水指标；**不把 NSE 改善单独宣称算法精度提高**（E_mass 仍超限，RMSE 峰值门限仍不通过）。

## 4. 水动力/淹没描述量（无 E2 独立淹没观测，不得称验证）

| 量 | R0 | R1 | 变化 |
|---|---:|---:|---:|
| wd_max | 37.5180 | 37.3990 | -0.1190 |
| wd_max_t_h | 160.5003 | 159.5004 | -0.9999 |
| volume_grid_last | 695,799,285.0000 | 375,833,242.5000 | -319,966,042.5000 |
| 淹没面积 h_gt_0.1 km² | 370.452 | 256.065 | -114.387 |
| 淹没面积 h_gt_0.3 km² | 329.798 | 203.63 | -126.168 |
| 淹没面积 h_gt_0.5 km² | 293.548 | 158.735 | -134.813 |

| 河段量 | R0 | R1 |
|---|---:|---:|
| S_at_event_Mm3 | 8.6377 | 8.6376 |
| S_max_delta_Mm3 | 30.7822 | 30.3048 |
| S_end_delta_Mm3 | -0.2230 | -1.4028 |
| rain_cum_Mm3 | 496.0003 | 141.5574 |
| transect_in_cum_Mm3 | 607.4017 | 588.3704 |
| transect_out_cum_Mm3 | 601.8440 | 577.5348 |
| qpeak_upstream_k0_m3s | 3,099.2584 | 3,049.6817 |
| qpeak_downstream_m3s | 2,586.5891 | 2,518.3268 |
| qpeak_lag_h | 10.0000 | 1.4998 |
| face_closure_max_abs_Mm3 | 494.8271 | 141.0676 |

E2 无可用 SAR 影像（WP19），因此 **空间淹没范围没有独立观测验证**；E1 的 GF-3 是不同事件且 date-only，禁止错配到 E2。

## 5. R2（未验证 CN 敏感性，不是率定）

- CN60：rain_m3 109,189,256.3，dV 132,644,982.5，E_mass 0.001531，wd_max 37.393 m；80704100 nse_rise 0.8938。
- CN80：rain_m3 258,634,700.2，dV 271,164,982.5，E_mass 0.001933，wd_max 37.431 m；80704100 nse_rise 0.888。
- CN100：rain_m3 466,831,932.2，dV 454,124,982.5，E_mass 0.002453，wd_max 37.525 m；80704100 nse_rise 0.8684。

WP33 已判定：CN65 是在旧 2× 雨量上标定的单一情景，修正后 CN65 净雨 35.46 mm（C0 6×9）远低于观测净雨 136.5 mm；CN=100 无损失也只有 116.95 mm。故 R2 **只能作参数敏感性**，不得称“修正雨量后率定通过”，也不得用它替代 R0/R1。

## 6. 裁决与限制

- 单因素可比性：PASS（仅 `net_rain.rain` 不同，其余输入/二进制/评分代码/时间窗/HOO/河段定义一致；见 `WP34_RUN_COMPARABILITY.json`）。
- R1 为**新的诊断版本**；不回写正式 E2，不改 S11/S12/E1/E3 门禁，不改 C0。
- 判读：R1 使雨量体积、dV 和 E_mass 大幅下降，同时站点 NSE/RMSE 有小幅改善（80704100 NSE 0.870→0.893，RMSE 1.0103→0.9168），但 E_mass 仍高于 1e-3、RMSE 峰值门限仍不通过，且无独立水位/流量或 SAR 验证；不足以宣称“更准确”。
- 旧 E2 与旧 WP12 输出永久保留；R2 的输出只作诊断。
- 未做：无独立验证、无 E2 SAR、无 CN65 新率定、无正式基线替换。

