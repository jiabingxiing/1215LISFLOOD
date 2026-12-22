# WP28 / P4：WP12 上游流量集合与降雨修正一致性复核

- 状态：`READONLY_REVIEW_COMPLETE` → `NEEDS_REVISION_BEFORE_REUSE`
- 时间：2026-12-21T14:48:49+00:00；脚本 `scripts/plan24_r2/24r2_wp28_wp12_rain_semantics_consistency.py`
- 只读复核，不跑模型、不改任何 WP12 结果。

## 1. 20 个成员的 IMERG 语义（分层看，不能一句话说“都对”）

| 层 | 结论 |
|---|---|
| **上游 Q_member 的降雨—径流计算 (`_rain()`)** | ✅ 用的是 **corrected** IMERG：`imerg_catch_hourly.npy[:288]/2.0` → 0–240 h = **246.4292 mm**（旧 sum 492.8583）。16/20 成员依赖它（9 A_CN(60, 65, 75)_k + 5 A 扰动 + C1/C3）；A_ERA5 与 C2 用 ERA5（2）；B 2 个不用降雨。 |
| **模型 2D 降雨输入 `net_rain.rain`** | ❌ **仍是 C0 旧值（未修）**：20/20 成员的 `rain_cum_Mm3 = 496.000 Mm³`（= C0 旧 net_rain 文件，124.2992 mm net, 233.9031 mm total 的旧求和语义）。WP12 单因素只改 model.bdy，未改 net_rain。 |
| 所以“20 个成员是否均基于正确 IMERG 语义” | **Q_member 层正确；但 2D rainfall forcing 层 0/20 正确。** 必须显式区分，不能只引 WP12 report 的 `rain=IMERG_corrected` 字段。 |

- **provenance 表**：`WP28_WP12_RAIN_PROVENANCE_AUDIT.csv`（逐成员 q_member_rain_source / model_net_rain_semantics）。
- 修前/后：`old sum` 492.8583 mm ↔ `corrected mean` 246.4292 mm（0–240 h, 1272.4 km², ratio 2.0）。
  体积 627.1 → 313.6 Mm³（`WP28_WP12_RAIN_VOLUME_RECONCILIATION.csv`）。
- **该不一致的后果**：WP12 20 成员的 2D 雨量仍是 C0 旧的双计 233.9 mm；其 Q_member 已修正 251.09 → 若把 WP12 集合当作“修正后降雨场景”读取会产生口径混淆。
  WP12 的“相对 C0 单因素差值”因 C0 基线同样带旧 net_rain 仍然成立，但**不得**把 WP12 集合当作已经应用修正雨量的全量集合。

## 2. 降雨体积 / 径流系数 / 流量体积 / 峰现时间一致性

- 有效降雨（0–240 h，SCS-CN65）= 134.87 mm → 降雨体积 171.6 Mm³；CN60 118.31→150.5，CN75 166.84→212.3。
- **径流系数**（(Q_member 体积 − b0 体积)/有效降雨体积）：CN60 0.946, CN65 0.95, CN75 0.955（≈0.95，一致，符合 SCS-CN）。
  `WP28_WP12_RUNOFF_COEFFICIENT.csv`。b0 = 73.60 m³/s（48 h 锚定）。
- 流量体积：q_member_volume_0_240 155.8–331.4 Mm³（20 成员）；upstream_volume 1.434–1.610e9 m³。
- 峰现时间：total_peak_t_h 19/20 = 116 h，1 个 A_CN75_k5 = 111 h（范围 111–116 h）；`s80704100_peak_t_h` 142.3–154.7 h。
- `WP28_WP12_ENSEMBLE_IMPACT.csv`：12 结构成员 total_peak 4505–5964 m³/s、s80704100_nse 0.83–0.961、eval_emass 0.00246–0.00258。
- **不选唯一最优 Q(t)**：保留 12 结构成员 + 5 单因素 + 3 组合（不是“选出最好”）；集合不是独立观测。

## 3. B 区域化与 C0 / 那堪 QVAR 的重复用观测检查（`WP28_WP12_B_REGIONALIZATION_OVERLAP.csv`）

- B 用的是 **80703400（在妙）Q**（E2_hydro_long.Q），**不是** 80703500 那堪 QVAR → 与 C0 QVAR 不重复。
- 但 **80703400 Q 已经在 Q_ref_1272（减法项）里使用**：T=Q_obs_nakan−Q_ref_1272+Q_member，B 成员是同一序列的另一种缩放 → **同一观测重复出现（不是新独立观测）**。B_alpha1.0 与 C0 上游逐字节相等（恒等对照，非新成员）。
- **治理缺口**：observation_role_ledger 中 **80703400 只有 water_level 一条**，没有 discharge 记录 → WP12 使用其 Q 却未登记角色（`NO_RECORD (only e2_80703400_z water_level)`）。
- 东边界：20/20 成员 `east_boundary_volume_m3=0`, `east_rainfall_added=0`（未加 east P，未重复注入 1272.4）。
- **锚定不一致（新发现）**：`upstream_at_48h` 只有 **17/20 = 206.0**；3 个偏离（P_WIDTH_X1P5 211.69, C1 212.83, C3 206.02）
  → WP12 report “全部成员 t=48 锚定 206” 不成立（仅这 3 个）。保留原结果，不改。
- 结论：**WP12 的 Q_member 降雨语义修正只到 Q 序列层，2D 雨量层仍为旧 C0** → 若要把 WP12 纳入下一轮，须先把 net_rain 雨量语义修正（不同 WP 处理），本轮只登记一致性，不改数。
