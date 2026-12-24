# WP72：降雨—净雨—产流的物理闭环与模型比较

生成 UTC：2026-12-23T13:11:19+00:00；分支 `plan24-r2`；实际 HEAD `8ad5a66`（plan24-r2）。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（不存在一个在全部预注册场景类上都占优的普适产流结构；2/6 分支质量闭合失败）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0
- execution_status: `EXECUTED`；reference_validity: `SYNTHETIC_ANALYTIC_VALID`；generalization_status: `NOT_TESTED`；external_evidence_status: `BLOCKED`；independent_validation_status: `NONE`；production_status: `NOT_CANDIDATE`
- 真实 E2 强迫只作 CONDITIONAL_DIAGNOSTIC，不把缺少的实测雨量计补成真值；本 WP 所有数值为合成解析参考。

## 1. 范围：从 WP59 55 行矩阵升级为可追溯闭环

- WP59 的 55 行矩阵只比较 `net_depth` 一个产出量，并把 XAJ/karst 的**汇流后**出流也当作 `net_depth`；WP72 把它拆为 `P(t) → F(t) → R_e(t) → Q_runoff(t) → V_runoff` 五个显式量，矩阵 185 行（35 个场景 × 6 分支，soil_texture 类只对 Green-Ampt 5 行），长序列 4980 行。
- 比较分支（`branch`）：CN event / SMA-CN / MCN-TVR / Green-Ampt / XAJ / karst scenario；karst 仅是先验/情景（无实测证据）。
- 读列：`P(t)=P_mm_h`，`F(t)=F_mm_h`（= P − R_e，入渗/截留损失率），`R_e(t)=R_e_mm_h`（净雨率，产流生成，未汇流），`Q_runoff(t)=Q_runoff_mm_h`（出口产流率，汇流后）；`V_runoff = ∫Q_runoff dt`。`r_e_total_mm`/`v_runoff_mm` 为积分。`mass_closure_residual_mm = p_total − f_ledger_total − r_e_total`。

## 2. 预注册场景类（WP72_EXPERIMENT_DESIGN.csv）

| design_id | scenario_class | design_factor | n_scenarios | n_matrix_rows | primary_audit_targets |
| --- | --- | --- | --- | --- | --- |
| D01 | constant_intensity | rain intensity level (constant profile) | 3 | 18 | A1;A3;A6 |
| D02 | pulse_rain | pulse depth and duration (single pulse) | 2 | 12 | A4 |
| D03 | double_peak | two-pulse timing sequence (equal vs unequal peaks) | 2 | 12 | A4 |
| D04 | intermittent | burst sequence (8x15 mm/h; 4x30 mm/h) | 2 | 12 | A5 |
| D05 | antecedent_wet | initial soil-water state w0 (wet level) | 1 | 6 | A2 |
| D06 | antecedent_dry | initial soil-water state w0 (dry level = 0) | 1 | 6 | A2 |
| D07 | multiple_durations | duration at fixed 5 mm/h (3,6,12,24,48 h) | 5 | 30 | A4;A6 |
| D08 | multiple_intensities | intensity at fixed 12 h (1,2,5,10,20 mm/h) | 5 | 30 | A4 |
| D09 | different_soil_textures | Green-Ampt soil prior scenario ensemble (5 soil texture classes) | 5 | 5 | A4 |
| D10 | different_time_steps | time step dt in {0.25,0.5,1,2,4} h for the same storm | 5 | 30 | A4 |
| D11 | inter_event_gap | inter-event dry gap in {0,6,24,72} h (two equal storms) | 4 | 24 | A5 |

- 必需的 10 类（constant intensity、pulse rain、double-peak、intermittent、antecedent wet/dry、multiple durations、multiple intensities、different soil textures、different time steps）全部出现在 `WP72_RUNOFF_CLOSURE_MATRIX.csv` 的 `scenario_class`；另加 `inter_event_gap` 用于 A5。
- `WP72_EXPERIMENT_DESIGN.csv` 每类都记录 levels / purpose / falsification_criterion / pre_registered=true。

## 3. 主结果：基线 constant_intensity (C01, 5 mm/h × 24 h, P=120 mm)

| model | branch | p_total_mm | f_ledger_total_mm | r_e_total_mm | v_runoff_mm | q_peak_mm_h | q_peak_time_h | runoff_coefficient | mass_closure_residual_mm | closure_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CN_EVENT | CN event | 120 | 82.59 | 37.41 | 37.41 | 3.183 | 23 | 0.3118 | 0 | PASS |
| SMA_CN | SMA-CN | 120 | 80 | 2.595 | 2.595 | 0.3217 | 17 | 0.02162 | 37.41 | FAIL |
| MCN_TVR | MCN-TVR | 120 | 62.92 | 57.08 | 57.08 | 4.273 | 23 | 0.4756 | 0 | PASS |
| GREEN_AMPT | Green-Ampt | 120 | 83.25 | 36.75 | 36.75 | 2.371 | 23 | 0.3063 | 0 | PASS |
| XAJ_BUCKET | XAJ | 120 | 100 | 20 | 6.14 | 2.153 | 23 | 0.05116 | 0 | PASS |
| KARST_DUAL_PATH | karst scenario | 120 | 82.59 | 37.41 | 20.27 | 1.96 | 23 | 0.1689 | 0 | PASS |

- 同样的 P=120 mm：CN_EVENT R_e=37.41 mm、SMA-CN 2.59 mm（但 W 在 wmax 截顶，闭包 FAIL 37.41 mm）、MCN-TVR 57.08 mm、Green-Ampt 36.75 mm、XAJ 20.00 mm（R_e 生成=20.0，汇流后 Q=6.14）、karst 37.41 mm→Q=20.27。
- 峰值/峰时列：`q_peak_mm_h` / `q_peak_time_h`（= `peak_value_mm_h` / `peak_time_h`，窗口起点时刻）。
- 没有任何一个分支在全部场景类占优（下节审计）；不得按单一 NSE 选普适模型。

## 4. 必须分别审计的 8 项（WP72_AUDIT_CHECKLIST.csv）

### A1 gross_rain_time_semantics_and_units — **PASS**
- 证据: All 185 matrix rows: p_total_mm == sum(P_mm_h*dt_h); e.g. TS_DT0P25 total 120.0 mm (naive row-sum would be 480.0 = 4x). Input unit mm/h (WP58 granule time_bnds=1800 s). t_h is the interval START; P_mm_h applies to [t,t+dt).
- 失败/限制: A mm/h row read as mm depth inflates by 1/dt (official 12_evaluate row-sum does this for sub-hour knots; see WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv). WP72 uses rate*dt only; 12_evaluate unchanged.

### A2 initial_water_content_and_antecedent_wetness — **PARTIAL**
- 证据: antecedent_wet vs antecedent_dry same rain: V_runoff difference (wet-dry) CN_EVENT +0.000; SMA_CN +3.860; MCN_TVR +7.629; GREEN_AMPT +0.000; XAJ_BUCKET +43.223; KARST_DUAL_PATH +0.000 mm. CN_EVENT/GREEN_AMPT/KARST identical (no state parameter); SMA_CN/MCN_TVR/XAJ_BUCKET respond via w0.
- 失败/限制: No measured initial soil moisture: w0 values are design settings; event CN and karst CN have no state variable (cannot represent antecedent wetness); GA has no initial soil-water state (only classical psi*dtheta and ia_init).

### A3 initial_loss_double_counting — **PARTIAL**
- 证据: CN_EVENT: sum(dQ) == Q_cum(P_end) exactly for a single event (baseline C01 P=120 -> 37.4138 mm; Ia=0.2S=27.35 deducted once per event only; n_events=1). GA: ledger initial_abstraction_deducted_mm=5.0 and unaccounted_residual_mm=0. No net rain is re-fed into another loss step.
- 失败/限制: SMA_CN uses a per-timestep local formula with ia=ia_ratio*S_t re-applied every step (not once per event): total abstraction rises with n_steps; this is semantic initial-loss repeat, not a ledger double entry. Event-CN Ia is per-event; after a dry gap it is deducted again by design (A5).

### A4 infiltration_loss_vs_net_rain_time_discretisation — **PARTIAL**
- 证据: same 12 h x 10 mm/h storm over dt={0.25,0.5,1,2,4} h -> V_runoff (mm): CN_EVENT 37.41->37.41; SMA_CN 0.00->27.71; MCN_TVR 55.59->57.18; GREEN_AMPT 63.36->65.64; XAJ_BUCKET 3.37->8.61; KARST_DUAL_PATH 16.92->19.46. GA implicit is nearly dt-stable, SMA_CN and XAJ are strongly dt-dependent; CN volume is exact (Q depends on P_total only).
- 失败/限制: Coarse dt changes the infiltration/net-rain partitioning for SMA_CN/MCN_TVR/XAJ_BUCKET; no unique time step is defensible. GA implicit uses sub-step analytic solve so nearly dt-invariant; CN_EVENT is dt-invariant in volume but not in peak timing.

### A5 inter_event_soil_state_recovery — **FAIL**
- 证据: inter_event_gap (two equal 6 h x 10 mm/h storms, gap 0->72 h): V_runoff (mm) CN_EVENT 37.41->12.58; SMA_CN 10.44->10.44; MCN_TVR 56.86->57.08; GREEN_AMPT 65.64->65.64; XAJ_BUCKET 4.34->4.34; KARST_DUAL_PATH 17.80->8.71. CN_EVENT falls after gap>=24 h because dry_reset_h=24 resets P_cum (n_events=2); SMA_CN/MCN_TVR/XAJ/KARST persist (no drainage); GA F never resets.
- 失败/限制: No inter-event drainage/ET/state recovery in any of the continuous branches (W stays at W_end after rain; W_end only set by cap). CN reset is a step threshold (dry_reset_h=24) not a physical recovery; its threshold is an arbitrary setting.

### A6 rainfall_accumulation_vs_runoff_volume_conservation — **FAIL**
- 证据: mass_closure_residual_mm = p_total - f_ledger_total - r_e_total: CN_EVENT fail_rows=0 max|res|=1.07e-14; SMA_CN fail_rows=21 max|res|=150; MCN_TVR fail_rows=10 max|res|=35.3; GREEN_AMPT fail_rows=0 max|res|=0; XAJ_BUCKET fail_rows=0 max|res|=0; KARST_DUAL_PATH fail_rows=0 max|res|=1.07e-14 mm (tolerance 1e-6). PASS branches (0 residual) = CN_EVENT, GREEN_AMPT, XAJ_BUCKET, KARST_DUAL_PATH; FAIL = SMA_CN (min(wmax,.) cap loss) and MCN_TVR (W bookkeeping mismatch).
- 失败/限制: SMA_CN: W=min(wmax, W + (r*dt-q)) silently discards water when W hits wmax (max|res| 150 mm, 124.7% of baseline P=120); MCN_TVR: W update uses max(r*dt-net*dt,0) ignoring net>r and can overshoot (max|res| 35.3 mm). Rows flagged closure_status=FAIL.

### A7 runoff_vs_routing_separation — **PASS**
- 证据: R_e (net rain) and Q_runoff (routed) are separate columns; routing_applied=True only XAJ_BUCKET and KARST_DUAL_PATH. Means: KARST_DUAL_PATH R_e=30.96 Q=17.11 S=13.84; XAJ_BUCKET R_e=22.33 Q=9.36 S=12.98. routing_closure_residual_mm = R_e - Q_runoff - routing_storage = 0 for all 185 rows.
- 失败/限制: Routing is a single linear (or two) reservoir only; no distributed routing. WP59 net_depth for XAJ/karst was the routed outflow (post-routing) not net rain: WP72 separates R_e from Q_runoff.

### A8 areal_rain_vs_upstream_lateral_Q_control_volume_overlap — **BLOCKED**
- 证据: 12_evaluate.py: total_in = qin + rain_vol_T (rain summed over whole grid area); model net_rain.rain is a single scalar time series (uniform over the domain); rain_allowed_mask(upa, boundary_upa_km2=3090.5) exists in src/lfp/plan22.py but no caller in the WP44 forcing pipeline. boundary station 80703500 upa=3090.5 km2 vs model domain 1075x1485 cells x 50 m = 3990.9 km2 -> boundary upa area is 77.4% of the grid area (area comparison only; not a measured overlap fraction).
- 失败/限制: No control-volume partition / mask / ledger in the current forcing or evaluation: if the same upstream catchment is both upstream Q boundary and areal rain, double counting is possible. Not quantifiable without watershed geometry/partition; needs a control-volume membership map and an explicit exclusion rule.

## 5. 负结果与失败归因（WP72_FAILURE_ATTRIBUTION.csv）

- **质量闭合不是普遍成立**：`closure_status=FAIL` 的行 31/185（SMA_CN、MCN_TVR）。SMA_CN 在 W 到 wmax 时 `min(wmax, W + r*dt − q)` 直接截顶丢水；MCN_TVR 的 W 更新忽略 net>r 的时段。这是结构实现缺陷，不是数值噪声。
- **时间步非收敛**：same 12 h × 10 mm/h storm 在 dt=0.25→4 h 下 V_runoff (min–max, mm)：CN_EVENT 37.41–37.41; SMA_CN 0.00–27.71; MCN_TVR 55.59–57.18; GREEN_AMPT 63.36–65.64; XAJ_BUCKET 3.37–8.61; KARST_DUAL_PATH 16.92–19.46（详见 WP72_UNCERTAINTY.csv）。
- **没有普适模型**: `WP72_FAILURE_ATTRIBUTION.csv` 全部 6 分支 + `FA00 NO_UNIVERSAL_MODEL` 行；**no single universal model may be selected by one NSE**。
- 逐分支适用性：CN event 只适用事件尺度（无前期状态）；SMA-CN/MCN-TVR 连续记账但质量闭合 FAIL；Green-Ampt 物理入渗、在土壤参数情景范围内适用（无实测）；XAJ 蓄满产流偶联两线形库（汇流与产流已分）；karst 仅先验情景无实测证据。

## 6. 不确定性（WP72_UNCERTAINTY.csv）

- soil texture 情景范围（Green-Ampt, 5 个 literature 土壤先验）：V_runoff 0.00–80.87 mm，range=80.87 mm，cv=90.6%（min=0 所以 spread_ratio 无定义）。
- time step 不确定性（6 分支）：见 WP72_UNCERTAINTY.csv `source=time_step` 段。对同一场雨，dt 从 0.25 到 4 h 的 V_runoff 范围最大的分支是 SMA_CN（0→27.7 mm）。
- 所有 soil 参数是 literature scenario range，不是 site measured（`NO_SITE_SOIL_DATA`）。

## 7. 官方 12_evaluate 行和 vs 物理 rate·Δt 时间积分（WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv）

- 历史 E2 F5_HALF_PIECEWISE_CN80：官方 12_evaluate v0 row-sum `emass=0.307597`，物理梯形率积分 v1 `emass_rate_integral=0.00184733`，比值 166.5×；rain row-sum=259.154 mm vs 率积分=64.789 mm，inflation=4.00×。
- 小合成例（2×0.5 h at 20 mm/h → 物理 20 mm vs row-sum 40 mm，2×；4×0.25 h at 10 mm/h → 10 vs 40 mm，4×）；1 h control 的 row-sum 才正确。官方 evaluator **未改**（sha256 记录在 CSV 与 formal_guard）；历史 v0 值原样保留。

## 8. 真实 E2 强迫的边界

- 本 WP 不重跑 E2，不使用实测雨量计真值；E2 只作为 **CONDITIONAL_DIAGNOSTIC**（WP58/WP44 的历史数值引用），不作为独立验证或生产依据。independent_validation=0，generalization_status=NOT_TESTED，external_evidence_status=BLOCKED。

## 9. 复现与交付

- `PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python scripts/plan24_r2/24r2_wp72_runoff_closure.py` → 写全部 CSV/MD/log/manifest。
- `PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python -m pytest tests/plan24_r2/test_wp72_runoff_closure.py -q`。
- 交付：WP72_RUNOFF_CLOSURE_MATRIX.csv, WP72_TIME_SERIES.csv, WP72_AUDIT_CHECKLIST.csv, WP72_EXPERIMENT_DESIGN.csv, WP72_UNCERTAINTY.csv, WP72_OFFICIAL_VS_PHYSICAL_INTEGRATION.csv, WP72_FAILURE_ATTRIBUTION.csv, WP72_ANALYTIC_REFERENCE.csv, WP72_RUNOFF_CLOSURE_COMPARISON.md, 脚本, 测试, manifest, log。

## 10. 有效性标志与保留

- validity_flags: SYNTHETIC_ONLY; NO_SITE_SOIL_DATA; NO_UNIVERSAL_MODEL; E2_CONDITIONAL_DIAGNOSTIC_ONLY; NO_INDEPENDENT_VALIDATION; OFFICIAL_EVALUATOR_UNCHANGED; KARST_SCENARIO_ONLY
- S11 FAIL, S12 LOCKED, E1 shadow_only, E3 NOT_OPEN, WP06 GATE_NOT_PASSED, c0_modified=false, cuda_kernel_modified=false
