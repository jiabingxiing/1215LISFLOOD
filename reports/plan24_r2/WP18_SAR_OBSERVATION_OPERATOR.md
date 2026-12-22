# WP18：统一 SAR 观测算子（宁明、贵港、久隆）

- 状态：`WP18-A`（元数据/时间/footprint 审计）完成；`WP18-B`（mask/metrics 契约）完成（未重算大栅格、未跑模型）
- 产出：`WP18_SAR_SCENE_CATALOG.csv`、`WP18_SAR_METRIC_CONTRACT.csv`、`WP16_SAR_METADATA.csv`、`WP16_SAR_TIME_EVIDENCE.csv`
- 来源（只读）：`data/catalog/s1_compare.json`、`data/catalog/guigang_s1_validation.json`、`data/catalog/s1_water_masks.json`、`reports/plan24_r1/P24R1_04_GF3_acquisition_time_audit.md`、`reports/plan24_r1/P24R1_05_GF3_water_mask_method.md`

## 1. 元数据与空间支持（§4.1）

每景登记：原始文件、处理级别、UTC 成像时间、轨道方向、极化、入射角、投影、footprint、配准误差、处理链版本、来源与许可 → 见 `WP18_SAR_SCENE_CATALOG.csv`（8 景：贵港 S1×2、久隆 S1×2、宁明 S1×2、宁明 GF-3×2）与 `WP16_SAR_METADATA.csv`。

**所有 SAR 指标只在以下交集内计算（强制口径）：**

```text
SAR valid observation mask
  ∩ scene footprint
  ∩ model AOI
  ∩ valid terrain/model mask
```

- **NoData、阴影、叠掩、无法判读区不得当作干地或 TN**（`TN` 仅在 `valid` 内定义）。
- 植被区和城区单独评估可观测性（CLCD class 8 urban、class 2/3/4/9 vegetation，只作分层，不并入主掩膜）。
- 贵港 09-12：`valid_footprint_cells=51095`，`valid_footprint_km2=510.95`，`footprint_frac_of_domain=0.206`，`obs_water_cells=1129`，`area_obs_km2_in_footprint=11.29`；观测水面积必须用 **in-footprint** 口径（`area_sim_in_footprint_km2`），不能用全域名。
- 宁明 GF-3 目标网格 30 m，2643×2923，`valid_common=2758.27 km²`；`valid=DN>0`（0 无效，不当作干地），`water(thr)=valid & DN<=thr`，thr=10/20/40（conservative/primary/permissive，先验固定，不按 CSI 选）。
- 配准误差：GF-3 相对配准 <0.02 像元，绝对定位未知；S1 未登记→UNKNOWN。

## 2. 水体语义（§4.2）

- 尽量区分：**永久水体 / 事件新增水体 / 总水体 / 可能淹没 / 不可观测-不确定**。
- **宁明 GF-3 8/24 图层按“新增淹没”（new water）语义审计，不能直接当总水体**：`new_water = water_0824 AND NOT water_0806 AND valid_common`（primary: 65.21 km²；water_0824=90.15；common valid 2758.27）；8/6 为基准。
- 永久水体用 GRWL 多时相数据（27.02 km²）而非单次 8/6 影像；`layover/shadow` 仅为地形代理（坡度>25°或 5×5 起伏>80 m），不是真实 SAR 几何。
- 宁明 GF-3 时间 **±6 h 不确定性必须映射到多个模型快照，报告指标范围，不能搜索最大 CSI 时刻**（GF-3 实际只有 date_only）。
- 宁明 2026-09 S1 不能作为 2026-08 同期观测（无该景，`INVALID_OR_EXCLUDED`）；2024-09 的 S1 也不得用于 2026-08。

## 3. 贵港场景（§4.3）

- 复核 `2024-09-12T10:42:22 UTC` 原始 SAFE startTime → **北京时间 18:42:22**；与 `09-14 05:00` 洪峰差 **34 h 17 min 38 s**，不是“峰值前3小时”（旧口径为 14:00 钟面当 UTC 的时区混读 → 3 h 17 min 38 s；见 WP16-E）。
- 复核不同洪峰定义：官方洪峰 44.00 m@09-14 05:00（唯一正确定义）；`09-12 14:00 43.09 m/10500` 是“洪峰段”不是峰。
- 只在 AOI ∩ 有效 footprint 计算；保留历史 −17 dB 复现；报告 **−19 至 −15 dB 敏感区间**；不得事后选 CSI 最大阈值做独立验证口径。
- 既有 −17 dB 基线（`guigang_s1_validation.json`, t=228h=res-0038.wd）：CSI 0.076 / POD 0.652 / FAR 0.921 / area_sim_in_footprint 92.63 km² vs obs 11.29 km²。**仅诊断，不作模型精度结论**（G17 风浪/淹没植被偏保守；footprint 仅 20.6% 域）。
- 阈值敏感性 / 时间不确定性：本轮只给契约（`WP18_SAR_METRIC_CONTRACT.csv`），未重算；不得把 −17 dB 当唯一真值。
- 若该 SAR 曾用于选参数/情景/最优 run → 降级 `SPATIAL_DIAGNOSTIC`/`CALIBRATION_TARGET`，不能再称独立空间验证（本台账 0 条 INDEPENDENT_VALIDATION）。

## 4. 久隆和宁明（§4.4）

- 久隆 9/17 影像**仅用于退水方向/结构诊断**，不称洪峰验证；检查地下排水/暗渠/泵站/涵洞/潮位/回水资料是否可获得 → 未获得（记录为 UNKNOWN）。
- 宁明 2026-09 S1 不是 2026-08 同期；GF-3 时间与新增水体语义保持不确定性标记（date-only ±6h；new-water）。
- 宁明 2024 S1 两景 = INVALID_OR_EXCLUDED（跨期不可用）。

## 5. 指标与不确定性（§4.5，`WP18_SAR_METRIC_CONTRACT.csv`）

- 在有效 footprint 内输出：TP/FP/FN/TN、CSI、IoU、POD、FAR、Precision、F1、面积偏差、边界距离/容差、必要时的 FSS/邻域 CSI。
- 必报：阈值敏感性曲线/区间（−19…−15 dB）、成像时间不确定性区间、有效覆盖比例、地类/地形分层、可行时空间-block bootstrap 置信区间（不把相邻像元当独立样本）。
- `TN` 只在 valid 内：footprint 外、NoData、阴影、叠掩、无法判读 **不计 TN/FN/FP/TP**。
- 本报告不发起新的栅格计算；所有既有数值仅作“既有值引用”，新的阈值/时间/分层敏感性标 PENDING，并在 WP18-B 契约中定义。

## 6. 限制与状态

- WP18-A 审计 = PASS（元数据齐全，GF-3 的精度=date_only 已如实登记）。
- WP18-B = 契约冻结，未执行新指标计算（不将历史 −17 dB 值当独立验证）。
- 未改任何 SAR 原文件/掩膜/评分；未跑模型。
