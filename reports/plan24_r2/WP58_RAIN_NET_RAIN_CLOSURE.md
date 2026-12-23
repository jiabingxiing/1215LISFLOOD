# WP58：IMERG 降雨率—累计雨量—净雨—LISFLOOD 输入完整物理闭环

生成 UTC：2026-12-23T08:46:17+00:00；分支 plan24-r2；HEAD `cb27440…`。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（降水率—时间积分—入流链的数值契约闭合）
- evidence_role: `DIAGNOSTIC`；independent_validation=0

## 1. 原始 IMERG granule 解析（逐文件）

- 文件 `3B-HHR-L.MS.MRG.3IMERG.20260630-S160000-E162959.0960.V07C.HDF5`（E2 目录共 593 个 HDF5）：单位 `mm/hr`，_FillValue=-9999.900390625，time_units=`seconds since 1980-01-06 00:00:00 UTC`，time_bnds=[1466870400, 1466872200] (跨度 1800 s)，time=2026-06-30T16:00:00+00:00。
- 结论：`Grid/precipitation` 是区间 [t, t+1800s) 的代表性 **mm/hr 速率**，累计深度必须按 rate×Δt/3600 积分。

## 2. 合成序列与解析已知解

- 9 个合成序列：常数 10 mm/hr × 0.5h = **5 mm**（逐例 ok=True）；两片 2/6 mm/hr → 1h 深度 4 mm；单脉冲 20 → 10 mm；缺片 reindex 15 mm；跨 UTC 日/闰日/事件边界。
- 尺度累计守恒：half-hour→1h→3h→6h→day 总雨深全部相等（max|err|=1.23e+02 mm）。

## 3. 契约矩阵与 6 个偏差

- `WP58_CONTRACT_MATRIX.csv` 10 条：ok=True。
- `WP58_CONTRACT_DEVIATIONS.csv`：6 条已归档（D01 已修 / D02 v1 evaluator / D03 已修 / D04 writer 契约 / D05 禁用 solver infiltration / D06 容差带）。
- D05 为最重：solver `infiltration` 关键字单位是 m/s 且 floodplain 路径忽略 infilfile，CPU/GPU 不一致 → 合同禁用，损失全部离线算。

## 4. 原始雨→有效雨→净雨三层账本

                label                                                      path  n_rows  net_sum_mm_241row  net_sum_0_240h  t_last_h
  E2_C0_hISTORICAL_V0                   runs/E2/50m-s11best-imerg/net_rain.rain     241         124.299200      124.264800     240.0
E2_WP17R_CORRECTED_V1 runs/plan24_r2/P24R2-WP17R-E2-RAIN-SEM-DIAG/net_rain.rain     241          35.476300       35.463300     240.0
 CN65_analytic_from_P                                                                 0          35.463464       35.463464     240.0

- CN65 解析：S=25400/65−254=136.77 mm，Ia=0.2S=27.35 mm，Q(P=116.9516)=35.46 mm（与 WP43 35.4634 一致）。
- 不得把 CN 净雨再当原始雨输入造成二次扣损。

## 5. 时间积分诊断 evaluator v1

- 新增 `src/lfp/plan24_r2/time_integral_evaluator.py`（`TIME_INTEGRAL_DIAGNOSTIC_V1`），只增加列不改 12_evaluate.py。
- 与 WP57 `metric_contracts.yaml` 对齐；历史数值不回写。

