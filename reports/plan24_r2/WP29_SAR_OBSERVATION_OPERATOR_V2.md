# WP29 / P5：SAR 观测算子 v2（贵港 S1 全指标 + 阈值/时间不确定性 + 多区域证据）

- 状态：`DIAGNOSTIC_ONLY`（不是独立验证/不作精度结论）；时间 2026-12-21T14:47:09+00:00
- 脚本 `scripts/plan24_r2/24r2_wp29_sar_observation_operator_v2.py`；只读，不跑模型。

## 1. 时间口径修正（必须）：18:42:22 CST，不是“峰前3小时”

- 贵港 S1 2024-09-12：SAFE startTime 10:42:22Z → **18:42:22 +08**；距 09-14 05:00 洪峰 **34 h 17 min 38 s**。
- 从 09-03 00:00 CST 起算 t_image = 234.71 h → 模型快照 **234 h / 240 h** 两个允许时刻（234=18:00 前 42 min，240=00:00 后 5h18）。
- **旧 WP18-A/validate_guigang_s1 的 `t_model_h=228`、scene=`2024-09-12T10:42` 是把 UTC 10:42 当本地时** → 已改为 234/240 区间，不择最优点（`WP29_SAR_TIME_WINDOW_GUIGANG.csv`。
- 时间窗指标：t=234 CSI 0.0746（POD 0.6616, FAR 0.9225, area_sim_in_footprint 96.33 km²）；
  t=240 CSI 0.0735；旧 228 的 CSI 0.0762 仅为遗留参考，不作主口径。

## 2. 全指标（只用 valid footprint ∩ 可观测 mask；footprint 外不计 TN）

- valid_footprint = 51095 cells = 510.95 km²（20.6% 域）；obs water = 1129 cells = 11.29 km²。
- t=234 全指标：**TP 747 FP 8886 FN 382 TN 41080**，CSI 0.0746, IoU 0.0746,
  POD 0.6616, FAR 0.9225, Precision 0.0775, F1 0.1388, area bias 7.532（sim_in_footprint / obs −1）。
- 边界距离 & 邻域 FSS 在 `WP29_SAR_METRIC_SUITE_GUIGANG.csv`（含 234/240/228 三帧全量）。
- **TN 只在 valid 内**：`TN 41080 = valid 内 ~sim&~obs`；footprint 外无观测，不计干地/假警报。

## 3. 阈值敏感性（sigma0 dB；不把 −17 单阈值当真值）

| threshold dB | obs cells | CSI | POD | FAR | F1 | area_bias |
|---:|---:|---:|---:|---:|---:|---:|
| -19 | 668 | 0.0507 | 0.7171 | 0.9483 | 0.0965 | 12.867 |
| -18 | 950 | 0.0677 | 0.6821 | 0.93 | 0.1269 | 8.751 |
| -17 | 1169 | 0.0781 | 0.6467 | 0.9184 | 0.1449 | 6.924 |
| -16 | 1369 | 0.0865 | 0.618 | 0.9087 | 0.1591 | 5.766 |
| -15 | 1588 | 0.0931 | 0.5819 | 0.9002 | 0.1703 | 4.833 |

- CSI 区间 0.0507–0.0931（−19→−15，单调）。官方 −17 dB water mask 主口径 CSI（t=234）0.0746。
- 注意：sigma 栅格阈值 −17 重算的 obs cells 1169 ≠ 官方 water mask 1129（差 ~3.5%）
  → 阈值曲线仅作敏感性指示，主口径仍用官方 −17 dB mask（其生成脚本不在本仓）。
- 不把任一阈值/时段最优 CSI 选作验证口径（合约要求）。

## 4. 多区域证据等级（来自 WP19 matrix，无新增数据）

- 贵港 S1 0912 = SPATIAL_DIAGNOSTIC（DIAGNOSTIC）；0905 = BACKGROUND；久隆 S1 0917 = SPATIAL_DIAGNOSTIC（弱退水，非洪峰验证）；
  宁明 GF-3 0806/0824 = DIAGNOSTIC（date_only ±6h、新增淹没语义、不是总水体）；E2 无 SAR = INVALID_OR_EXCLUDED。
- 完整表 `WP29_SAR_REGION_EVIDENCE_LEVELS.csv`。**0 条 INDEPENDENT_VALIDATION。**

## 5. 局限

- G17 风浪/淹没植被偏保守；footprint 仅 20.6% 域；CSI/POD/FAR 是重叠度指标，不是水深/水位精度；
  单阈值、单景、无连通域；GF-3 date-only ±6h 的时间不确定性应按多个模型时刻报区间，不选最优。
- 不改变 S11 FAIL/S12 LOCKED/E1 shadow/E3 NOT_OPEN/WP06 GATE_NOT_PASSED，未改任何 SAR 原文件或模型。
