# WP12：无测站上游入流集合重建（1272.4 km²，`WP12_UNGAUGED_INFLOW_ENSEMBLE`）

## 0. 工作包交付格式（10 项）

1. **状态：** `DIAGNOSTIC_ONLY__COMPLETE__STOPPED_FOR_HUMAN_REVIEW`（未提交）。
   本报告只做**无测站上游入流的结构化集合**（不是独立观测）：**集合不是独立边界观测**；
   不声称它为真值，也不在 C0/正式评分里使用（无新的正式 E2）。
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp12_full_transit.py build`（rc=0）→
   `run`（19 新 240 h 运行，rc=0 全部）→ `post`（rc=0）；`24r2_wp12_summary.py` / `24r2_wp12_manifest.py` rc=0。
   B_alpha1.0 只读复用 C0（不重跑，逐字节恒等，`identity_note.json`）。
3. **代码与配置：** `scripts/plan24_r2/24r2_wp12_full_transit.py`（build/run/post）、`24r2_wp12_summary.py`、
   `24r2_wp12_manifest.py`；预注册矩阵 `config/experiments/plan24_r2/wp12_inflow_matrix.yaml`。
4. **正式文件未改证明：** 未改 `runs/plan24_r2/P24R2-C0-E2-BASE/*`、`eval_official.json`、正式输入/评分；
   未改 `reach_definition.json`（不重建）；未加 east P；未把 1272.4 km² 当独立边界再注入。
5. **SHA-256：** `manifests/plan24_r2/wp12_manifest.json`（含 20 成员 outputs、以及 inputs）。
6. **测试：** `tests/plan24_r2/test_wp12_full_transit.py`。
7. **量化结果：** 12 个结构成员（9 个 A 网格 + A_ERA5 + B_alpha0.7 + B_alpha1.0）跨度：
   total_peak 4505–5964 m³/s、total_peak_t 116 h、`eval_emass` 0.00246–0.00258；
   80704100 NSE 0.83–0.961；见 §3–§5。
8. **证据等级：** `DIAGNOSTIC_ONLY`（240 h 全传播窗口诊断运行）；`REPRODUCED`（sha/rc）。
   **不能**当独立观测；**不得**称“已解决无测站入流”。
9. **未解决问题：** 见 §6。
10. **下一步允许性：** 只可人工审阅；不得改 C0 或正式评分、不得以本集合跑“新 E2”。不提交。

---

## 1. 设计：输入分解与“不重复计量”

- 目标：重建 1272.4 km² 无测站上游（那堪—宁明区间）的 Q(t) 集合。
- **分解（全窗口 0–240 h，481 快照，1 小时单位）**：
  `T(t) = Q_obs_nakan(t) − Q_ref_1272(t) + Q_member(t)`
  `Q_ref_1272(t) = Q_obs_80703400(t) · (1269.4 / 1880)`（在妙 80703400 的面积比区域化, α=1）。
  `b0 = Q_ref_1272(48 h) = 73.60 m³/s`，**全部成员在 t=48 h 锚定**：`T(48 h) = 206 m³/s`（那堪）。
- **只改 upstream QVAR**：其余 C0 输入逐字节一致（单因素门禁；`bdy_upstream_block_sha256` 记在
  `WP12_BOUNDARY_LEDGER.csv`）。**没有加 east P**；east_boundary_volume=0、east_rainfall_added=0
  （`WP11` 已说明 east 是另计，不重复）。
- **不重复计量规则**：`no_double_count_rule = "measured 1272.4 component removed from gauged total before inserting member"`；
  实测那堪总量不变；Q_ref_1272 的基流只做扣除不重注入。**没有同时反演降雨/径流/n/河道**：
  只换 upstream QVAR，n 不动（n_c=0.03、n_fp=0.0659 原值），河道不反演。

## 2. 两套独立结构（结构 A / 结构 B）

**结构 A：事件降雨—径流（SCS-CN + Nash 单位线）**（9 个网格 + 1 个 ERA5）

- `Q_member(t) = b0 + Nash(SCS(rain, CN), k)`，`Q_member` 以 `F=1269.4e6/3.6e6=352.611` 换算（净雨 mm → m³/s）。
- 降雨产品：`IMERG_corrected`（**已把 WP07 旧版本的双计 /2 修正**：`imerg_catch_hourly.npy[:288]/2`）或 ERA5 面均。
  面均雨量（0–240 h）：IMERG 246.43 mm（0–288 251.09；48–240 220.80）；ERA5 174.90 mm。
- CN ∈ {60, 65, 75}；Nash 滞后 k ∈ {5, 9, 14} h；**t<48 h 有效降雨置零**（锚定 b0）；
  `effective_rain_mm = (e−ep)[:240].sum()`（如 IMERG CN65 = 134.87 mm）。
- 10 个成员：A_CN{60,65,75}_k{5,9,14}（9）+ A_ERA5_CN65_k9（1）。

**结构 B：在妙实测流量的区域化**（独立结构，非降雨—径流）

- `Q_member(t) = b0 + (Q_obs_80703400(t) − Q_obs_80703400(48h)) · α^0.7`，
  α=0.7（B_alpha0.7）；α=1.0（B_alpha1.0）**与 C0 upstream 逐字节恒等**（只读复用、不重写 C0 文件）。
- 说明：B 是“用区间内实测站流量的区域化”这一独立结构的另一套假定，**不是**独立观测。

**集合构成**：A 组 10 + B 2 = **12 个结构成员**（`WP12_MEMBER_SUMMARY.csv` family 列）。
**单因素扰动**（在 A_CN65_k9 的异常过程上做）：P_PEAK_PLUS20（峰 +20%）、P_VOL_MINUS20（体积 −20%）、
P_WIDTH_X1P5（峰宽 ×1.5）、P_EARLY4 / P_LATE4（提前/推后 4 h）；**来源配对组合**：
C1_IMERG_CN65_PEAK20_WIDTH150、C2_ERA5_CN65_PEAK20、C3_IMERG_CN75_EARLY4。
→ 20 个成员全跑 240 h（19 新 + B_alpha1.0 复用 C0），`DIAGNOSTIC_ONLY`，**未提交**。

## 3. 结果表（`WP12_MEMBER_SUMMARY.csv` / `WP12_TRANSIT_SENSITIVITY.csv` 全量）

几个关键成员（total_peak 为 `T(t)` 的峰值，total_peak_t 为峰时；NSE 是 80704100 县城站的跌水/涨水 NSE）：

| member | 结构 | total_peak m³/s | total_peak_t h | Q_member_peak m³/s | NSE 80704100 | peak_lag h | eval_emass |
|---|---:|---:|---:|---:|---:|---:|---:|
| A_CN60_k5 | A | 5091.9 | 116 | 1220.2 | 0.929 | 11.87 | 0.00253 |
| A_CN65_k9 | A | 5088.9 | 116 | 1049.0 | 0.909 | 12.92 | 0.00251 |
| A_CN75_k14 | A | 5016.1 | 116 | 1035.8 | 0.850 | 15.23 | 0.00250 |
| A_ERA5_CN65_k9 | A | 4505.0 | 116 | 531.7 | 0.961 | 7.23 | 0.00258 |
| B_alpha0.7 | B | 5964.4 | 116 | 1935.5 | 0.830 | 14.08 | 0.00246 |
| B_alpha1.0 | B | 5760.0 | 116 | 1728.5 | 0.870 | 13.58 | 0.00247 |

- **集合 spread**（`WP12_ENSEMBLE_SPREAD.csv`）：12 个结构成员 total_peak min 4505 / 中位 5090.4 / max 5964.4
  （std 422.5，range 1459.4）；NSE 80704100 0.83–0.961；peak_lag 7.23–15.23 h。
- **解释方差**（9 个 A 网格）：CN 单独 R²=0.42、k 单独 R²=0.58、CN+k 可加模型 R²=0.996 →
  峰值跨度几乎全部由 CN 与 Nash 滞后 k 解释（两个都是先验，不是校准）。
- **单因素扰动**（`WP12_SINGLE_FACTOR_COMPARISON.csv`，相对 A_CN65_k9）：
  P_PEAK_PLUS20 Δpeak +3.8%；P_VOL_MINUS20 +5.1%；P_WIDTH_X1P5 +0.1%；P_EARLY4 −0.1%；P_LATE4 −0.5%；
  组合 C1 的 80704100 NSE 降到 0.69（最差），C2（ERA5）NSE 0.956，C3（IMERG CN75 EARLY4）0.84（Δpeak +4.3%，lag 14.38 h）。
  *注意*：单因素扰动只改“异常过程”，b0 与总 T 均为同一契约。

## 4. 边界账本（逐成员，`WP12_BOUNDARY_LEDGER.csv`）

- 每成员：`upstream_volume_m3`（≈1.49e9）、`zuojiang_volume_m3`（9.079e8）、
  `rain_volume_m3`（4.961e8）、`east_boundary_volume_m3=0`、`east_rainfall_added=0`，`pre_event_upstream_m3s=206`、
  `upstream_at_48h_m3s=206`、`q_member_peak_m3s`、`q_member_peak_t_h`、`q_member_volume_0_240_m3`、
  `total_peak_m3s`、`total_peak_t_h`、`bdy_upstream_block_sha256`、`no_double_count_rule`。
- 所有成员 `upstream_at_48h=206`（锚定不变）；`rain_cum`（reach）=496.0 Mm³。
- 账本闭合：`inflow_total_m3`、`boundary_m3`、`outflow_total_m3`、`volume_dv_m3` 在 `WP12_MEMBER_METRICS.json`
  每成员有；`eval_emass` 全部在一个量级（0.00246–0.00258，均 `eval_emass_pass=False`，与 C0 0.002465
  的 E_mass 门禁同标准：**不改门禁**）。
- **不做**“外部台账替代”（WP9/WP15 是外部的），本表是 WP12 的边界账本，不当作正式 ledger。

## 5. 传播窗口与到达（与 `WP12_FULL_TRANSIT_SENSITIVITY.md` 配套）

- 全传播窗口 **0–240 h、481 快照（1800 s）**：包含 起涨前基线 0–48 h、上游涨水（48–116 h）、
  到宁明（80704000）和县城（80704100）、峰值（total_peak_t 116 h）、退水（至 240 h）。
  `6 h 不够`：见 `WP10_T50_RAW_INTERP_AUDIT.csv` 的 6 小时窗缺失（由 WP10 归因）。
- 传播指标：`peak_lag_h`（80704100−80704000，7.23–15.23 h）、`rise50_lag_h`（5.7–?）、`qpeak_lag_h`（河段
  法向断面 Q_n 上下游峰时差）在每个成员的 `WP12_TRANSIT_SENSITIVITY.csv` 中全量有；
  观测 t50/pk: 80704000 t50 113 h、peak 137 h；80704100 t50 119 h、peak 144 h（作为对照列，未据以调参）。
- **法向断面通量 / 河段蓄量**：`reach_S_max_delta_Mm3` 27.97–31.29 Mm³（结构 12 成员的 range）；
  `reach_transect_in/out_Mm3` 同量级；`qpeak_upstream_k0_m3s`、`qpeak_downstream_m3s`、`max_abs_Qn_m3s` 有。
- **HOO 候选**：每成员 `wp12_hoo_metrics.csv` 存 **全部候选/坐标不确定性**（`n_hoo_candidates`=40、16 几何 ID）,
  **不选最优**（`hoo_summary` 的类别汇总并列保留）。
- **集合不是独立边界观测**：`no_double_count_rule` 与 `boundary_ledger` 说明它是“结构先验的集合”，
  不是对 1272.4 km² 的独立测量。

## 6. 已知问题 / 不丢掉的修正

- **WP07 旧数字已弃用**（本 WP 全量纠正，旧报告保留不删）：
  ① 旧 IMERG 小时雨量双计（已 /2，`imerg_catch_hourly.npy[:288]/2`）；
  ② 旧路线 A/B 窗口不一致（统一 0–240 h 全窗口）；
  ③ 旧 `mass_balance_error=0` 是无效占位，**不再使用**；改用 `eval_emass`（0.00246–0.00258）与
  `WP15` 的外/内 ledger；
  ④ 旧 6 h 窗口的“未锚定”集合数字作废，改 48 h 锚定（b0）。
- **未将 1272.4 独立边界再注入**；未加 east P；未调 n；未改 reach_definition。
- **开放问题**：无独立真值 → 只能给“多结构先验区间”，不能给概率；A 结构的 CN/k 是分档先验（非校准）；
  B 结构的 alpha 是对在妙实测的区域化假设（α=1 即 C0）。
- **下一步允许性**：只可人审；不得把本集合当作新 E2 的正式输入（会违反正式门禁）；
  S11 保持 FAIL、S12 保持 LOCKED、E1 仅 shadow、WP06 保持 GATE_NOT_PASSED。
