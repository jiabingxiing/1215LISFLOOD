# WP38：从“分区自由调参”转为“层级部分汇聚”（设计稿，无率定）

- 状态：`DESIGN_ONLY__NO_CALIBRATION__DIAGNOSTIC_ONLY`；时间 2026-12-22T10:10:33+00:00
- 脚本 `scripts/plan24_r2/24r2_wp38_regional_hierarchy.py`；**未训练 β、未做新率定、未跑模型、未改输入**。
- 依据：WP31 参数本体/边界、WP20 特征表、WP21 切分、WP03/WP08 断面区间、WP30 失败教训、WP25–WP37 复核结论。

## 1. 层级结构（theta_r = f(x_r; beta) + u_r，本轮只定义不拟合）

| 层 | 参数 | 汇聚方式 | 状态 |
|---|---|---|---|
| solver_global | 数值格式/dt/CFL/湿干阈值/质量记账 | global_fixed_no_calibration | FROZEN_BY_SOLVER_DESIGN |
| channel_class | 主槽 n、宽度、断面形状、岸深、坡度、岸坡 | partial_pooling_by_channel_class | PRIOR_ONLY |
| floodplain_landcover | 滩地 n、地类分数、植被 | partial_pooling_by_landcover_class | PRIOR_ONLY |
| soil_geology_runoff | cn_scs、k_nash、土壤深度、karst、前期湿度 | regional_type_prior | PRIOR_ONLY（soil/karst MISSING） |
| urban_drainage | 排水密度、涵洞、泵站、蓄滞 | regional_type_prior | DATA_MISSING_NO_CALIBRATION |
| event_forcing | 降雨、上游 Q(t)、下游水位、初始状态 | not_a_static_parameter | FORCING（不得用 n 补偿） |
| observation_operator | 站点探针、SAR mask、成像时间、垂直基准 | not_a_parameter | FREEZE_REQUIRED |

- **硬规则**（原样保留）：不允许宁明/贵港/久隆各自自由调三套最优参数；事件强迫不是静态参数；观测算子是冻结项；
  类别必须由 DEM/坡度/河网/地质/土壤/覆盖支持；样本不足时只给先验范围，不拟合 β、不做本地自由率定。
- `regional_parameter_schema_v2.yaml` 是机器可读版本（含先验、适用证据、缺失特征、禁令）。

## 2. 区域水文地貌类证据（启发式候选，不是官方分类）

| 区域 | DEM p5/p50/p95 (m) | 起伏 p95−p5 (m) | 坡度中位 (°) | 平原(<1°) 比例 | 林地比例 | 建成比例 | 类候选（规则） |
|---|---|---|---|---:|---:|---:|---|
| E2（宁明，2026-08 紫檀） | 91/162/365 | 273 | 8.7 | 0.04 | 0.90 | 0.00 | mountain_bedrock_or_karst_UNRESOLVED |
| 贵港（2024-09 摩羯） | 21/37/324 | 303 | 1.2 | 0.42 | 0.75 | 0.01 | alluvial_valley_floodplain |
| 久隆（2024-09 摩羯） | 0/10/86 | 85 | 1.9 | 0.35 | 0.79 | 0.00 | low_relief_plain_floodplain |
| 宁明（2024-09 历史景） | 90/150/345 | 254 | 4.6 | 0.12 | 0.95 | 0.00 | mountain_bedrock_or_karst_UNRESOLVED |

- 说明：类别是**由可复算 DEM/WorldCover 指标触发的启发式候选**，`class_confidence=LOW_HEURISTIC_NO_FIELD_GEOLOGY`。
  - 宁明（E2 与 2024 景）：林地 0.90–0.95、平原比例 0.04–0.12 → `mountain_bedrock_or_karst_UNRESOLVED`；
    因 **soil/lithology/karst 缺失**，无法区分喀斯特与基岩山区（不得二选一硬分）。
  - 贵港：平原比例 0.42、起伏 303 m（宽谷+两侧山地）、100 m 网格 → `alluvial_valley_floodplain`；
    城区比例仅 0.008，`urban_drainage` 另列但无排水数据。
  - 久隆：起伏 85 m、平原 0.35 → `low_relief_plain_floodplain`；有外部排水审计但 `drainage_structure_density` 在
    五省特征表中仍为 MISSING → `urban_drainage` 仅作候选、不可率定。
  - 感潮河段：三地均无潮位资料（`tidal_backwater_flag` MISSING）→ `tidal_reach` 不判定。
- 断面证据（E2）：109 断面 0 条实测；宽度带中位 147.5 m（110–169），相对跨度中位 0.43；
  `confidence_tier` 108/109 = `remote_sensing_width__dem_derived_bed`，1 条 unknown。主槽 n 只有 C0 固定 0.03，
  文献先验 0.02–0.05，**无实测 n**。
- 地形/覆盖具体数值见 `WP38_REGION_CLASS_EVIDENCE.csv`（逐区一行）；缺失特征三列均显式写入。

## 3. 为什么现在不能拟合 beta

- 可校准事件只有 **E2 一个**（`calibration_validation_split.yaml`）；贵港/久隆是 `conditional_diagnostic`，
  E1 仅 shadow，E3 NOT_OPEN → 无法做 **leave-one-event-out**。
- 区域只有 3 个有模型域，留一区域后只剩 2 个，且其中两个是条件诊断 → 不足以识别共享 β。
- 类别切分需要土壤/岩性/喀斯特、排水、潮位特征；三项均 MISSING → 不能形成严格类别的 train/test。
- WP30 已证：同一模式族（角度/条带/棋盘）内调参在未见族上 1/8，不能拿同族内部表现声称泛化 → **严格 family-level split** 才能谈。

## 4. 验证设计（预注册，尚未执行）

`WP38_TRANSFER_VALIDATION_PROTOCOL.yaml` 定义：
- **leave-one-event-out**（需 ≥3 可校准事件；当前 NOT_IDENTIFIABLE_NOW）；
- **leave-one-basin-out**（3 区，仅设计可行性；不得称泛化验证）；
- **leave-one-hydrogeomorphic-class-out**（需类别不可辨识 → 当前 NO）；
- **cross-province**（当前 NO）；
- 泄漏护栏：SAR 选过即降级、Q/Z 同站不独立、GloFAS/ERA5 不是验证、E2 选择观测不进 holdout、
  同族旋转不得拆 train/test、不得选 CSI/NSE 最大阈值或时刻；
- 进入拟合的最低要求：≥3 可校准事件或独立流域 + 实测断面 + soil/karst 数据 + drainage/tidal 明确 UNKNOWN +
  至少一个未参与选择的新事件 + 观测算子冻结；
- 失败判定：留一组不改善、类别不可辨识、标签泄漏、holdout 失败 → 保留失败，不继续调参。

## 5. 结论文本（可原样引用）

> 本轮只建立层级部分汇聚框架与预注册验证协议；没有拟合任何跨区共享系数 β，也没有在宁明/贵港/久隆之间
> 制造三套“最优参数”。当前可校准事件与独立观测不足、三个关键特征缺失，区域化仍为 `DESIGN_ONLY`。

- 未改 C0/正式 E2/CUDA/S11/S12/E1/E3/WP06；未自动 commit/push。

## 6. 产物

| 文件 | 内容 |
|---|---|
| `config/experiments/plan24_r2/regional_parameter_schema_v2.yaml` | 7 层参数本体 v2（先验/证据/缺失/禁令） |
| `config/experiments/plan24_r2/WP38_TRANSFER_VALIDATION_PROTOCOL.yaml` | 留一设计、泄漏护栏、最低要求、失败判定 |
| `WP38_REGION_CLASS_EVIDENCE.csv` | 各区域 DEM/WorldCover/断面证据与类候选 |
| `wp38_manifest.json` | manifest |
