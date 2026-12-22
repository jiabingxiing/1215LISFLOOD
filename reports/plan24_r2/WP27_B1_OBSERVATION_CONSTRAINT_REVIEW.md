# WP27 / P3：贵港 B1 观测约束是否足够（10500 m³/s 溯源与单锚点可辨识性）

- 状态：`READONLY_REVIEW_COMPLETE`；裁定 `KEEP_H1_AS_SINGLE_ANCHOR_SCALE_SCENARIO__NO_B2`
- 时间：2026-12-21T14:44:06+00:00；脚本 `scripts/plan24_r2/24r2_wp27_b1_obs_constraint_review.py`
- 不跑模型、不改任何输入；所有结论为只读审计。

## 1. 10500 m³/s 的原始来源、方法与不确定性

| 项 | 值 |
|---|---|
| 值 / 单位 | 10500.0 m³/s @ 2024-09-12 14:00 +08（06:00Z） |
| source_type | `HYDROLOGICAL_BULLETIN_REPORTED` |
| 来源 | `guigang_stations.yaml` `observations[0].discharge_m3s: 10500.0`，note「广西水文中心公开报道」；B0 meta evidence「贵港站 09-12T14 43.09m/10500m3/s（公开转引）」 |
| measurement_method | `UNKNOWN_PENDING_AUDIT`（UNKNOWN_PENDING_AUDIT，无原始测验记录） |
| rating_curve | `rating_curve_id=null`, `rating_curve_version=null`（全库无评级曲线记录：WP16-C 检索 0 条）→ 不能确认 Q 由 Z 评级曲线推算 |
| uncertainty | `None`（公开报道未给，不编造） |
| 证据等级 | `OBSERVED_REPORTED_UNDATED_PROVENANCE` |
| 角色 | ['BOUNDARY_CONSTRAINT']（`independent_validation=false`） |
| 同刻同站 Z | 43.09 m；role = CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC；Q/Z 有依赖关系（WP16_QZ_DEPENDENCY E04/E05/E06） |

- **结论：`Q_PROVENANCE_INSUFFICIENT` 维持。** 10500 是公开报道转引，不是直接测验、无测验断面（cross_section_status=not_measured）、无评级曲线、无不确定度。
- 是否 rating-curve-derived from Z：**未能建立**（HYPOTHESIS_NOT_ESTABLISHED）；若未来确认须登记 Q-Z 统计依赖。
- 可用 Q 锚点总数（贵港 80701600 discharge）：**1 条**（`WP27_AVAILABLE_Q_ANCHORS.csv`）。80700200（11900@19:30）是域外上游参考 FORCING，不可作边界锚点。

## 2. B0 三角过程先验（形状/峰时/体积/宽度）

| | B0 baseline | B1-H1 anchor-scale |
|---|---:|---:|
| q_base (m³/s) | 1000 | 928.2 |
| q_peak (m³/s) | 11500 | 10674.0 |
| peak_time_h (sim) | 228（09-12 12:00） | 228 |
| Q(230h=09-12 14:00) | 11312.5 | 10500.0 |
| volume (Mm³) | 5378.4 | 4992.11 |
| half-peak width (h) | 110.0 | 110.0 |

- B0 是「三角情景线」而非实测：1000 → 11500 @228h → 2500 @324h → 2000 @336h；体积 5378.4 Mm³，
  半峰宽 110.0 h。**它没有独立观测依据**（meta 明确：上游 Q 为情景三角线，无逐时实测）。
- B1-H1 只做整体倍率 0.928177（=10500/11312.5），使 Q(14:00)=10500；峰仍 12:00=10674.
  **峰时 12:00 早于锚点 14:00，峰高 10674 > 10500** —— 这是继承 B0 形状的假设，不是观测。

## 3. 单锚点可辨识性 & B2 门

| gate | 是否满足 | 证据 |
|---|---:|---|
| additional_Q_anchor_exists | False | 仅 1 条 10500@09-12 14:00；无第二条 Q(h) |
| reliable_regionalization_prior_exists | False | 无（WP12 是上游子流域 Q，不是贵港边界） |
| preregistered_low_dim_dof_exists | False | 未预注册可辨识低维自由度 |
| single_anchor_can_identify_full_Q_t | False | 1 标量只能定某刻幅值，无法定 shape/peak/volume |
| **b2_allowed_now** | **False** | → 不执行 B2，保留候选 + INCONCLUSIVE |

- **H1 只能作为单锚点尺度情景**（其唯一自由度为整体倍率），不得称为真实完整 Q(t) 过程线。
- **B2 现在不做**：只有存在额外 Q 锚点 / 可靠区域化先验 / 明确预注册低维自由度才允许。
- 若将来 B2 被授权：只许动边界自由度（倍率/时间平移/峰宽/基流/过程线族），绝不改 n、DEM、入渗、下游水位或地表参数；
  且若用贵港 Z 选参数 → Z 结果必须标 `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`（条件性校准，不是独立验证）。
- 下一步：B1 的严格执行仍被 solver identity 阻塞（见 WP26）；本轮未运行 B2。
