# WP62：SAR 多时相与空间不确定性观测算子

生成 UTC：2026-12-23T08:52:12+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（观测算子时空/掩膜契约可复算）
- evidence_role: `DIAGNOSTIC`；independent_validation=0

## 1. 逐景时间线（`WP62_SAR_SCENE_TIMELINE.csv`）

从 WP16 SAR 元数据 + WP18 catalog 汇总：UTC/local 时间、轨道方向、极化、入射角、处理级别、配准误差、
valid footprint。贵港 S1 20240912 成像 2024-09-12 10:42:22 UTC = 18:42:22 CST，距 2024-09-14 05:00 洪峰
**34 h 17 min ≈ −34.29 h**（不是“峰前 3 小时”，旧时区混读已撤回）。

## 2. 四类掩膜与 67.1% 未观测（`WP62_SAR_MASK_ACCOUNTING.csv`）

- 模型网格 370×669×100m，总 247530 格。
- S1 0912 有效 footprint 51082 格
  （20.6% 域）。
- **无 change 图覆盖 = 67.09% footprint 格
  (34270 cells) → `UNOBSERVED`，不得当干地**
  （与 WP37 的 67.1% / 34,279 一致）。
- 分类规则：永久水体 / 事件新增水 / 非水（真干） / 不可观测（植被、城市、雷达阴影叠掩、水体边缘、无变化图）。
- 只有有效掩膜内的像元才进入 TP/FP/FN/TN；SD 未覆盖不得当干地稀释。

## 3. 44 条 hydrograph 的相对洪峰阶段（`WP62_SAR_PHASE_BY_HYDROGRAPH.csv`）

影像时刻 t=234.706 h 对 44 条 WP47 模型 hydrograph 逐条算 Δ=t−t_peak 并分类（PRE_PEAK/RISING/NEAR_PEAK/RECESSION）：
**{'RISING': 15, 'NEAR_PEAK': 13, 'RECESSION': 13, 'PRE_PEAK': 3}** —— 不能对整个矩阵统一叫“退水期”。

## 4. 阈值族与块 bootstrap

- `WP62_SAR_THRESHOLD_FAMILY.csv`：−19…−15 dB 的 CSI 范围（n=5 档）：
  min=0.031 … max=0.090，阈值选择不以单 run CSI 最大化为目标。
- `WP62_SAR_BOOTSTRAP_SUMMARY.csv`：块 bootstrap（1 km/2 km，B=300）95% CI；
  不把百万像元当独立样本（空间相关用 1/2 km 分块）。

## 5. 地类/坡度分层（`WP62_SAR_STRATIFIED_METRICS.csv`）

B0 / S1_GG 0912 / −17 dB 主口径：WorldCover 类别（tree/grass/crop/built_up/bare/permanent_water）+ 坡度
（<2° / 2–5° / ≥5°）分别给 n_valid、TP/FP/FN、CSI/POD/FAR。**低 CSI/FAR 高主要由 FP 主导**（城市/植被类
FP 占比不可忽视）；未给出独立验证。channel/open floodplain 需要河道掩膜 → `UNRESOLVED`。

## 6. 完成定义与负面结果

- 每景有成像—模型时刻映射、可观测 mask、阈值区间、分区指标和不确定性；
- 低 CSI/FAR 如实保留（S1_GG 主模型 CSI ~0.05–0.07，FAR ~0.92），不作为单一停机理由；
- `independent_validation = 0`（E1 shadow 为 0.27–0.34 CSI，不能宣称验证）。
