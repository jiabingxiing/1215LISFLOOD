# P24R2-02 E2 C0 基线重现与锁定

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`。正式门禁：**S11 仍 FAIL**（E_mass=0.002465 > 1e-3）；S12 LOCKED；本包全部结果 `DIAGNOSTIC_ONLY`。
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_02_c0_reproduce.py`（rc=0）；求解器 `models/lisflood-fp-8.3/build/lisflood -v run.par（CUDA_VISIBLE_DEVICES=2，rc=0）；models/build-plan24r2-acc-AB/lisflood -v run.par（CUDA_VISIBLE_DEVICES=2，rc=0）`；评分 `scripts/12_evaluate.py <run> --event E2`（原样运行，rc=0、0）。
3. **代码与配置：** 新增 `src/lfp/plan24_r2/{pipeline,hoo_extract}.py`、`scripts/plan24_r2/24r2_02_c0_reproduce.py`；未修改正式配置、阈值、测站或观测口径。评分口径沿用 `scripts/12_evaluate.py::evaluate_run` 与 `lfp.metrics`（峰时差符号：正=模型偏晚；时区 +08:00；采样规则未改），只把 ASCII 读取换成逐位等价的快速实现（等价性见第 6 项）。
4. **正式文件未改证明：** 冻结 C0 目录 `runs/E2/50m-s11best-imerg` 只读；新运行写入新目录 `runs/plan24_r2/P24R2-C0-E2-BASE{,-FIXAB}`；8 个求解器输入 SHA-256 与 P24-R1 冻结哈希逐项一致（`input_hashes_match_r1_freeze`=True）；生产二进制 SHA 不变。
5. **输入/输出 SHA-256：** `manifests/plan24_r2/C0_run_manifest.json`（暂存门禁、二进制、逐文件输出摘要、评分脚本原始输出哈希）。
6. **测试：** 新增 `tests/plan24_r2/test_c0_reproduction.py`；全量结果见 P24R2-11。快速读取与 `numpy.loadtxt` 抽检逐位一致：{'P24R2-C0-E2-BASE': True, 'P24R2-C0-E2-BASE-FIXAB': True}；原样评分脚本输出与快速评估逐字段相等：{'P24R2-C0-E2-BASE': True, 'P24R2-C0-E2-BASE-FIXAB': True}。
7. **量化结果：** 新 C0（生产二进制）与冻结 C0 的 1443 个快照文件（wd/Qx/Qy）SHA-256 全部一致（1443/1443），`eval.json` 逐字段相等；E_mass=0.002465；县城 80704100 NSE_rise=0.870、RMSE_rise=1.010 m、峰时差=+8.05 h；宁明 80704000 NSE_rise=0.8755、RMSE_rise=1.2348 m、峰时差=+1.47 h；NaN/Inf/负水深=0（481 快照）。修复二进制 C0-FIXAB：E_mass=0.002614，与生产输出逐位一致=False（402/1443）。
8. **证据等级：** `REPRODUCED`（逐位复现冻结基线）；`OBSERVED`（本次 GPU 运行）。
9. **未解决问题：** 正式 E_mass 未达 1e-3（PLAN23 已分解为主要来自记账口径，R02 仅占约 6 %）；RMSE_rise 两站均超 0.30 m、县城峰时差 8 h 超 3 h；宁明河曲真实测验断面 UNKNOWN。见 §8。
10. **下一步允许性：** C0 已复现并锁定，允许进入 P24R2-03；后续候选全部标记 `DIAGNOSTIC_ONLY`。

## 1. 正式配置逐项校验（冻结 manifest ↔ 磁盘文件 ↔ 基线锁）

| 检查项 | 结果 |
|---|---|
| event | True |
| resolution_m | True |
| grid | True |
| sim_start_tz | True |
| event_window_tz | True |
| n_hours_spinup | True |
| solver_params_frozen | True |
| run_par_equals_manifest_params | True |
| boundary_inflow_points | True |
| boundary_outlets_north_free | True |
| no_south_east_free | True |
| dem_header_grid | True |
| dem_no_nodata | True |
| input_hashes_match_r1_freeze | True |
| calibration_params_frozen | True |

| 求解器输入 | SHA-256 | 与 P24-R1 冻结一致 |
|---|---|---|
| `dem.asc` | `38910793c9fd2a30…` | True |
| `manning.asc` | `0a95625adeb87c45…` | True |
| `start.wd` | `74543e4d8ab38344…` | True |
| `model.bci` | `d19c8f37254e2f33…` | True |
| `model.bdy` | `a7eaa657f7e4a444…` | True |
| `net_rain.rain` | `6e20d61d1a6f04b1…` | True |
| `run.par` | `b896fd2ca02741e1…` | True |
| `stage.stage` | `6208e7642fcf7928…` | True |

边界（model.bci）：`P 769739.84 2444372.62 QVAR upstream`；`P 695539.84 2471072.62 QVAR zuojiang`；`N 726564.84 726664.84 FREE -1`；`N 743414.84 743664.84 FREE -1`；`N 744164.84 744514.84 FREE -1`；`N 744664.84 745864.84 FREE -1`。DEM 头：{'xll': 695514.844, 'yll': 2431397.62, 'xur': 769764.844, 'yur': 2485147.62}；域内 NoData 格 0。

## 2. HOO 观测算子版本

| 文件/模块 | SHA-256 | 与 P24-R1 冻结一致 |
|---|---|---|
| `data/processed/plan24_r1/hoo_candidates.gpkg` | `4239f3c47dd2a222…` | True |
| `data/processed/plan24_r1/hoo_candidate_metrics.csv` | `50774464b61b5661…` | True |
| `data/processed/plan24_r1/hoo_station_timeseries.parquet` | `70a167a00cca6f82…` | True |
| `data/processed/plan24_r1/hoo_section_flux.parquet` | `e4580f5b1314ccd3…` | True |
| `data/processed/plan24_r1/station_decision_register.csv` | `5b0c991fec6b5e0a…` | True |
| `lfp/diagnostics/plan24_r1/stage_anomaly.py` | `c0a3dd3cfcc96f42…` | （代码版本登记） |
| `lfp/diagnostics/plan24_r1/section_flux.py` | `2033c924cc6ae850…` | （代码版本登记） |
| `lfp/diagnostics/plan24_r1/observation_operator.py` | `ad51f5ef390c40a6…` | （代码版本登记） |
| `lfp/diagnostics/plan24_r1/section_geometry.py` | `167d59fd3bdb5d64…` | （代码版本登记） |
| `lfp/diagnostics/plan24_r1/hoo_compare.py` | `871fc0e44ef13667…` | （代码版本登记） |
| `lfp/diagnostics/plan24_r1/station_candidates.py` | `04391562241c7683…` | （代码版本登记） |
| `lfp/plan24_r2/hoo_extract.py` | `13ffe38f2f8f3ab0…` | （R2 提取器：与 P24-R1-02 同算法，只参数化运行目录） |

## 3. 运行

| run_id | 二进制 | GPU | 用时 (s) | rc | 快照 | NaN/Inf/负 |
|---|---|---:|---:|---:|---:|---|
| `P24R2-C0-E2-BASE` | `models/lisflood-fp-8.3/build/lisflood` (`e076598c…`) | 2 | 124 | 0 | 481 | 0/0/0 |
| `P24R2-C0-E2-BASE-FIXAB` | `models/build-plan24r2-acc-AB/lisflood` (`f79f719b…`) | 2 | 154 | 0 | 481 | 0/0/0 |

## 4. 正式评分（`scripts/12_evaluate.py::evaluate_run`，口径未改）

| 量 | C0 生产（本次） | 冻结 C0 eval.json | C0-FIXAB | 门限 |
|---|---:|---:|---:|---|
| E_mass | 0.002465 | 0.002465 | 0.002614 | ≤ 1e-3（FAIL） |
| ΔV (Mm³) | 483.045 | — | 482.795 | |
| 边界入流 (Mm³) | 1498.091 | — | 1498.091 | |
| 降雨 (Mm³) | 496.070 | — | 496.070 | |
| 出流 (Mm³) | 1506.200 | — | 1506.153 | |
| 非设计出口占比 | 0.0 | — | 0.0 | |
| 县城 80704100 NSE_rise / RMSE_rise (m) / 峰时差 (h) | 0.8700 / 1.0103 / +8.05 | 0.8700 / 1.0103 / +8.05 | 0.8700 / 1.0102 / +7.98 | NSE≥0.70=True，RMSE≤0.30=False，|峰时|≤3=False |
| 宁明 80704000 NSE_rise / RMSE_rise (m) / 峰时差 (h) | 0.8755 / 1.2348 / +1.47 | 0.8755 / 1.2348 / +1.47 | 0.8755 / 1.2348 / +1.47 | NSE≥0.70=True，RMSE≤0.30=False，|峰时|≤3=True |

峰时差符号为既有定义（正 = 模型峰值晚于观测）；模拟起点 2026-07-01 00:00 +08:00，事件起点 +48 h。

## 5. 与冻结 C0 的逐位比较

- 快照文件（wd/Qx/Qy）：1443/1443 一致；总摘要一致 = True。小文件（res.stage/mass/max/…）：{'res.stage': True, 'res.mass': True, 'res.max': True, 'res.inittm': True, 'res.totaltm': True, 'res.maxtm': True}。
- `eval.json` 逐字段相等 = True（冻结 `d9ec2cf4b0cd4fcc…`，本次 `0f8bb7bd12f3957b…`）。
- **修复二进制（C0-FIXAB）vs 生产：** 快照逐位一致 = False（402/1443）；max|Δh|=5.750e-01 m（660225 格次不同）、max|ΔQx|=9.000e-01、max|ΔQy|=5.020e-01 m²/s（抽检 13 个快照）。
P24R2-01 的 6 h 窗口内两者逐位一致；全事件 240 h 内出现差异 = R02（薄水膜/干湿邻接格的质量产生）在 E2 中的实际影响量级。后续任何候选—C0 差异都必须同时小于该数值敏感包络才可归因于物理因子，且须在两种二进制下同向复现（见各候选 WP）。

## 6. 两站全部 HOO 候选（并列；不选优）

**prod**（逐候选指标 `P24R2_02_hoo_metrics_prod.csv`）

| 站 | HOO 类 | 候选数 | NSE 中位 [min, max] | RMSE 中位 [min, max] (m) | 峰时中位 [min, max] (h) | Bias 中位 (m) |
|---|---|---:|---|---|---|---:|
| 80703500 | HOO-A | 2 | 0.271 [-0.188, 0.730] | 2.310 [1.373, 3.247] | +49.75 [+6.50, +93.00] | +0.762 |
| 80703500 | HOO-B | 3 | 0.694 [0.631, 0.723] | 1.457 [1.386, 1.599] | +6.50 [+6.00, +6.50] | +0.417 |
| 80703500 | HOO-C | 3 | 0.697 [0.632, 0.755] | 1.451 [1.303, 1.598] | +6.50 [+6.00, +6.50] | +0.372 |
| 80703500 | HOO-D | 3 | 0.696 [0.631, 0.755] | 1.453 [1.304, 1.599] | +6.50 [+6.00, +6.50] | +0.376 |
| 80704000 | HOO-A | 1 | 0.876 [0.876, 0.876] | 1.235 [1.235, 1.235] | +1.50 [+1.50, +1.50] | -0.778 |
| 80704000 | HOO-B | 6 | 0.888 [0.878, 0.894] | 1.173 [1.142, 1.225] | +0.75 [+0.00, +1.50] | -0.711 |
| 80704000 | HOO-C | 6 | 0.887 [0.877, 0.893] | 1.178 [1.143, 1.228] | +0.75 [+0.00, +2.00] | -0.714 |
| 80704000 | HOO-D | 6 | 0.887 [0.877, 0.893] | 1.177 [1.144, 1.228] | +0.75 [+0.00, +2.00] | -0.714 |
| 80704100 | HOO-A | 1 | 0.870 [0.870, 0.870] | 1.010 [1.010, 1.010] | +8.00 [+8.00, +8.00] | +0.646 |
| 80704100 | HOO-B | 3 | 0.870 [0.864, 0.878] | 1.009 [0.978, 1.035] | +8.00 [+8.00, +8.50] | +0.646 |
| 80704100 | HOO-C | 3 | 0.871 [0.864, 0.878] | 1.007 [0.978, 1.034] | +8.00 [+8.00, +8.50] | +0.643 |
| 80704100 | HOO-D | 3 | 0.871 [0.864, 0.878] | 1.007 [0.978, 1.034] | +8.00 [+8.00, +8.50] | +0.643 |

**fixAB**（逐候选指标 `P24R2_02_hoo_metrics_fixAB.csv`）

| 站 | HOO 类 | 候选数 | NSE 中位 [min, max] | RMSE 中位 [min, max] (m) | 峰时中位 [min, max] (h) | Bias 中位 (m) |
|---|---|---:|---|---|---|---:|
| 80703500 | HOO-A | 2 | 0.271 [-0.188, 0.730] | 2.310 [1.373, 3.247] | +49.75 [+6.50, +93.00] | +0.762 |
| 80703500 | HOO-B | 3 | 0.694 [0.631, 0.723] | 1.457 [1.386, 1.599] | +6.50 [+6.00, +6.50] | +0.417 |
| 80703500 | HOO-C | 3 | 0.697 [0.632, 0.755] | 1.451 [1.303, 1.598] | +6.50 [+6.00, +6.50] | +0.372 |
| 80703500 | HOO-D | 3 | 0.696 [0.631, 0.755] | 1.453 [1.304, 1.599] | +6.50 [+6.00, +6.50] | +0.376 |
| 80704000 | HOO-A | 1 | 0.876 [0.876, 0.876] | 1.235 [1.235, 1.235] | +1.50 [+1.50, +1.50] | -0.778 |
| 80704000 | HOO-B | 6 | 0.888 [0.878, 0.894] | 1.173 [1.142, 1.225] | +0.75 [+0.00, +1.50] | -0.711 |
| 80704000 | HOO-C | 6 | 0.887 [0.877, 0.893] | 1.178 [1.143, 1.228] | +0.75 [+0.00, +2.00] | -0.714 |
| 80704000 | HOO-D | 6 | 0.887 [0.877, 0.893] | 1.177 [1.144, 1.228] | +0.75 [+0.00, +2.00] | -0.714 |
| 80704100 | HOO-A | 1 | 0.870 [0.870, 0.870] | 1.010 [1.010, 1.010] | +8.00 [+8.00, +8.00] | +0.646 |
| 80704100 | HOO-B | 3 | 0.870 [0.864, 0.878] | 1.009 [0.978, 1.035] | +8.00 [+8.00, +8.00] | +0.645 |
| 80704100 | HOO-C | 3 | 0.871 [0.864, 0.878] | 1.007 [0.978, 1.034] | +8.00 [+8.00, +8.50] | +0.643 |
| 80704100 | HOO-D | 3 | 0.871 [0.864, 0.878] | 1.007 [0.978, 1.034] | +8.00 [+8.00, +8.50] | +0.643 |

修复二进制对 HOO 指标的影响：max|ΔNSE|=1.00e-04，max|ΔRMSE|=1.00e-04 m（40 个候选）。

HOO-A（官方窗口）与 `eval.json` 同口径；HOO-B/C/D 为断面候选。宁明河曲断面的真实测验断面仍 UNKNOWN，各候选并列报告。

## 7. 宁明河曲断面 `Q_n`（局部法向通量；`Q_n = Σ(qx·tx − qy·ty)·dl`）

**prod**（`P24R2_02_hoo_qpeak_prod.csv`）

| 断面 | Q 峰 (m³/s) | 峰时 (h，自模拟起点) | 基线 Q (m³/s) | 观测 Q 峰时 (h) |
|---|---:|---:|---:|---:|
| 80704000_WEST_LEG | 3062.2 | 136.0 | 206.1 | 135 |
| 80704000_WEST_LEG_UPSTREAM_1KM | 3064.0 | 136.0 | 205.7 | 135 |
| 80704000_WEST_LEG_DOWNSTREAM_1KM | 3060.3 | 136.0 | 206.1 | 135 |
| 80704000_EAST_LEG | 3068.4 | 135.0 | 206.0 | 135 |
| 80704000_EAST_LEG_UPSTREAM_1KM | 3072.0 | 135.0 | 206.2 | 135 |
| 80704000_EAST_LEG_DOWNSTREAM_1KM | 3065.0 | 135.0 | 206.0 | 135 |
观测 Q 来源未核实（P24-R1：无评级曲线/测流方法换算，Q 与 Z 不独立），只作诊断。

**fixAB**（`P24R2_02_hoo_qpeak_fixAB.csv`）

| 断面 | Q 峰 (m³/s) | 峰时 (h，自模拟起点) | 基线 Q (m³/s) | 观测 Q 峰时 (h) |
|---|---:|---:|---:|---:|
| 80704000_WEST_LEG | 3062.2 | 136.0 | 206.1 | 135 |
| 80704000_WEST_LEG_UPSTREAM_1KM | 3064.0 | 136.0 | 205.7 | 135 |
| 80704000_WEST_LEG_DOWNSTREAM_1KM | 3060.3 | 136.0 | 206.1 | 135 |
| 80704000_EAST_LEG | 3068.3 | 135.0 | 206.0 | 135 |
| 80704000_EAST_LEG_UPSTREAM_1KM | 3072.0 | 135.0 | 206.2 | 135 |
| 80704000_EAST_LEG_DOWNSTREAM_1KM | 3065.0 | 135.0 | 206.0 | 135 |


## 8. 质量账本与淹没统计（描述性；E2 无独立遥感淹没观测）

| run | 末时刻 V (Mm³) | Qin (Mm³) | Rain (Mm³) | Qout (Mm³) | 残差 (Mm³) | E_mass(末) | 最大水深 (m) | 最大淹没面积 h>0.1 / >0.3 / >0.5 m (km²) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 生产 | 695.570 | 1498.091 | 496.070 | 1506.200 | -4.921 | 0.002467 | 37.52 | 370.452 / 329.798 / 293.548 |
| FIXAB | 695.320 | 1498.091 | 496.070 | 1506.153 | -5.218 | 0.002616 | 37.52 | 370.41 / 329.743 / 293.52 |

逐快照账本：`P24R2_02_boundary_ledger_{prod,fixAB}.csv`（V(t)、累计 Qin/Rain/各边 Qout、残差、E_mass(t)，与正式评分同一口径）。内部面通量账本（dry-check 增水、面失配）只有 PLAN23 audit 二进制能给出：全事件 dry-check 增水 289,026 m³（占输入 1.46e-4，约 E_mass 缺口的 6 %，PLAN23 P23-02 v3）。生产二进制的 res.mass `Qout` 列恒 0，不用于判 E_mass。

图：`figures/plan24_r2/P24R2_02_C0_hydrographs_{prod,fixAB}.png`、`P24R2_02_C0_Qn_{prod,fixAB}.png`；过程线 CSV：`P24R2_02_station_timeseries_{prod,fixAB}.csv`。

## 9. 结论

1. 冻结输入下 C0 在新目录逐位复现（求解器输入哈希、全部快照 SHA-256、`eval.json` 逐字段相等）；C0 作为后续所有候选的对照基线锁定。
2. 正式指标未变：E_mass 2.465e-3（FAIL）；宁明 NSE 0.876 / RMSE 1.235 m / 峰时 +1.47 h；县城 NSE 0.870 / RMSE 1.010 m / 峰时 +8.05 h。S11 保持 FAIL，全部候选结果只能作诊断比较。
3. 修复二进制（R02 补丁）对 C0 的影响：见 §5。
