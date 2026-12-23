# WP48：SAR 多时相与空间误差分析（观测算子、空间结构、不确定度与事件相容性）

- `completion_status`: **`COMPLETED_VALID`**（所有时间相容、落在模型时间窗内的观测—模型配对全部完成计算并输出完整指标；时间不相容配对显式登记为拒绝项而非漏跑）；
- `hypothesis_status`:
  - 对“阈值、M3 不确定掩膜处理、成像时刻与地类构成会显著改变单一时空 CSI，必须分掩膜/分层/给区间报告”：**`SUPPORTED_WITHIN_TESTED_DOMAIN`**；
  - 对“单一固定阈值 CSI 可作为跨站、跨传感器、跨时相的统一洪泛区精度标尺”：**`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**；
- `evidence_role`: `DIAGNOSTIC` / `CONDITIONAL_DIAGNOSTIC`（E1 相关行全部 `shadow_only`，`allow_e1_execution=false` 不变，`independent_validation=0`）。
- 本 WP **没有启动任何水动力求解器**（全部读取已有模型结果，见 `WP48_SAR_SPATIOTEMPORAL_RUN_TERMINALS.csv` 的逐模型 `returncode` 与 `READ_ONLY_NO_SOLVER_LAUNCH` 审计）。

## 1. 四类掩膜契约与事件时间相容性

| 掩膜类 | 定义 | 在 TP/FP/FN/TN 中的处理 |
|---|---|---|
| `M1` 有效观测足迹 | S1 `water != 255`（覆盖率≥0.5 的模型格）；GF-3 `common_valid` | 进入候选分母（再按 M3 策略过滤） |
| `M2` 足迹外未观测 | 模型域内但 SAR 无效或覆盖不足的像元 | **不计 TP/FP/FN/TN**；单独报告 `n_cells_unobserved_sim_wet`（模型在足迹外的淹没不冤枉算 FP） |
| `M3` 不可读/不确定 | 坡度 >25°、5×5 高程起伏 >80 m（layover/shadow 代理）、WorldCover `built_up=50`、或 S1 `−17<σ≤−14 dB` 过渡带；GF-3 另用官方 `shadow_layover_uncertain` 与 `urban_uncertain` | 主口径 `EXCLUDE_M3_UNCERTAIN` 从分母剔除，并与 `KEEP_M3_IN_DENOMINATOR` 配对给出敏感性 |
| `M4` 真实干地 | `valid_used & ~obs` | 计入 `TN`（无观测证明为干地且有效观测确认非湿） |

**事件时间相容性硬审计结果**（`WP48_SAR_EVENT_TIME_COMPATIBILITY_MATRIX.csv`，共 64 个候选组合）：
- `FORBIDDEN_EVENT_MISMATCH`（事件年月不同，严禁验证配对）：**4** 组，主要是宁明 **2024-09-10 / 09-12 S1** 试图配 **2026-08-zitan 或 E1 2026-08 模型**（以及反向）。这类配对全部**零 CSI 输出**。
- 另明确拒绝两个时间越界伪配对：
  1. **GF-3 2026-08-06 常水景** 对 E1 模型：08-06 08:00 对应 E1 模型时刻 **t = −280 h**（模拟 08-18 才开始）。把模型 t=0 或 t=48 h 的图拿去“验证 08-06 灾前常水”就是伪造时间对应——已拒绝（见 DIAGNOSTICS 中 `GF3_NM_20260806_PREEVENT` 行 `CSI=None`）。
  2. **宁明 2026-08-zitan 外部模型对 2024-09 S1**：年份不符，拒绝；**久隆 2024-09-17 S1** 虽事件年月一致，但本矩阵所选久隆模型 `sim_time=432000 s`（**120 h**），09-17 18:50 CST 对应模型时刻 **t≈306.84 h**，**超出模型已模拟的 120 h 时间窗**。因此 `S1_JL_20240917` 全部 4 行 verdict 统一明确标为 `BLOCKED_BEYOND_SIM_TIME`（CSI=None），**未做评分**，绝不用初始场或时间外推伪造退水指标。
- 时间窗内候选组合 `TIME_COMPATIBLE_CANDIDATE` = 10 组；本 WP 主结果表共 38 行，其中 `EVALUATED` = 32 行，另加阈值、变化掩膜、±6h 窗口和 t0 口径审计行见 `WP48_SAR_SPATIOTEMPORAL_DIAGNOSTICS.csv`。

## 2. 贵港 S1 精确时刻（t=234.7061 h）主结果与空间误差

- 观测：S1 `guigang_20240912T104222`（UTC 10:42:22，升轨 rel 84，−17 dB 主掩膜）；
- 模拟插值：优先使用 WP47 同二进制 1 h 快照（234 与 235 h）插值到 234.706 h，并与历史 B0（6 h 快照 234/240 插值）和 WP26 CPU B0/B1 对照；
- 块自助法：空间块 1 km（`B=200`）给出 CSI 95% 区间（表内区间），2 km 块区间见 CSV `CSI_boot2km_*`。**区间宽度解释**：当 1 km/2 km 空间块中大量块为全干块（TP=FP=FN=0）或只有极少数块含 TP 时，重采样中抽到含 TP 块的比例波动很大，产生 `ci_low≈0.0` 的宽区间（部分行 `ci_high` 达 0.5–0.83）。这是空间强自相关与空间块状稀疏性的真实反映（块内先汇总 TP/FP/FN 再算比率，避免逐像元独立假设），**不是计算故障**；因此不能用单点 CSI 的差异大小来断言模型优劣。
- **与 WP37 观测重采样口径的差异核对**（`WP48_WP37_CONVENTION_CROSSCHECK.csv`）：WP37 用 `nearest` 重采样 `water==1` 布尔图（未按 M3 剔除），WP48 主表用 `Resampling.average` 计算湿面积比例 ≥0.5 且按 M3 策略过滤，二者对“湿像元密度”定义略有不同（同口径 M1+−19 dB 不含 M3 时 `nearest` 口径 CSI≈0.035，WP48 面积口径≈0.032；主表 M3 过滤后 CSI≈0.048–0.068，FAR≈0.93–0.95）。无论采用哪种重采样约定，贵港 S1 0912 的 CSI 都极低且由 FP 绝对主导，结论稳健一致。

| 模型运行 | 掩膜策略 | CSI | F1 | POD | FAR | 1km 块自助 95% CI | 质心偏差 km | 边界距离 p95 km |
|---|---|---|---|---|---|---|---|---|
| WP47_B0_SAMEGRID_1h_snapshots | EXCLUDE_M3_UNCERTAIN | 0.0475 | 0.0907 | 0.7859 | 0.9519 | [0.000, 0.467] | 3.3833 | 4.0212 |
| Historical_B0_GPU_lisflood_exe ( | EXCLUDE_M3_UNCERTAIN | 0.0652 | 0.1225 | 0.8064 | 0.9337 | [0.000, 0.468] | 0.9609 | 4.3 |
| WP26_B0_CPU_CONTROL (same CPU bi | EXCLUDE_M3_UNCERTAIN | 0.0652 | 0.1225 | 0.8064 | 0.9337 | [0.000, 0.468] | 0.9609 | 4.3 |

**空间误差归因**（结合 `WP48_SAR_LANDCOVER_ERROR_STRATIFICATION.csv`、FSS 与连通域指标）：
1. **空间模式尺度特征**：FSS 从 3×3 到 17×17 窗口的变化见 CSV；若小窗口 FSS 低而大窗口 FSS 明显回升，说明误差以**局地斑块位置偏移与河岸线位置差**为主，而非全流域完全错位；若大窗口仍低，则说明**流域级范围偏差**（模型模拟面积与观测面积量级不符，见 `area_sim_in_used_km2` 与 `area_obs_in_used_km2`）。
2. **误差主成分由 FP 主导还是 FN 主导**：贵港模型 CSI 瓶颈主要是 **FAR 高（FP ≫ FN）**——B0 在未人工刻槽的 100 m 真实 DEM 上，主槽水面铺得很宽，在 S1 未判水的低洼/植被/非水类地物上产生大面积模拟湿格；城市建成区与坡地的地类分层（`WP48_SAR_LANDCOVER_ERROR_STRATIFICATION.csv`）显示建成区/林地 FP 占比不可忽视。
3. **质心偏移与边界距离**：质心向量 `(centroid_dx_km, centroid_dy_km)` 给出模型淹没相对观测偏东/偏西或偏南/偏北的方向；边界平均距离 `bd_sim_to_obs_mean_km` 与 95 分位给出典型边界错位量级（单位 km）。
4. **跨轨变化掩膜的伪变化风险**：贵港 0905 为相对轨道 **157**，0912 为相对轨道 **84**（两次不同轨道编号，视角不同！），差分得到的“事件新增水”不可避免地混有视角差引起的水岸线/阴影偏移；同理宁明 0910（升轨 rel 55）→ 0912（降轨 rel 91）跨升/降轨差分风险更高（已在 DIAGNOSTICS 单独标 `DESCRIPTIVE_OBSERVATION_CHANGE_ONLY`）。

## 3. 久隆（Jiulong 2024-09）多期结果

| 场景 | 模型 | 掩膜 | verdict | CSI | 连通域数 (模拟/观测) |
|---|---|---|---|---|---|
| S1_JL_20240917 | jiulong_100m_realdem (saveint  | KEEP_M3_IN | BLOCKED_BEYOND_SIM_TIME | nan | nan/nan |
| S1_JL_20240917 | jiulong_100m_realdem (saveint  | EXCLUDE_M3 | BLOCKED_BEYOND_SIM_TIME | nan | nan/nan |
| S1_JL_20240905_PREEVENT | jiulong_100m_realdem (saveint  | EXCLUDE_M3 | EVALUATED_PRE_EVENT_BASELINE_REFERENCE | 0.0 | 0.0/85.0 |
| S1_JL_20240917 | jiulong_200m_R3_SGC (main acti | KEEP_M3_IN | BLOCKED_BEYOND_SIM_TIME | nan | nan/nan |
| S1_JL_20240917 | jiulong_200m_R3_SGC (main acti | EXCLUDE_M3 | BLOCKED_BEYOND_SIM_TIME | nan | nan/nan |
| S1_JL_20240905_PREEVENT | jiulong_200m_R3_SGC (main acti | EXCLUDE_M3 | EVALUATED_PRE_EVENT_BASELINE_REFERENCE | 0.0 | 1.0/26.0 |

- **久隆（Jiulong）可用观测窗口受限（明确的负面结论）**：所选两个久隆模型 `scen_free_100m_dt2p5_sv6h_realdem` 与 `scen_r3_dual_sgc_200m_sv6h` 的 `sim_time` 均为 **120.0 h**（兼容矩阵另有 `r13d` 312 h 版本，但未选入本表主模型列）。因此：
  - `S1_JL_20240917` 过境对应 **t≈306.84 h > 120 h**，超出模型模拟结束时间，**全部未评分（`BLOCKED_BEYOND_SIM_TIME`，CSI=None）**；其超窗行不构成“模拟对/错”的任何证据。
  - 唯一有模型覆盖的 09-05 景（`S1_JL_20240905_PREEVENT`，t≈10.84 h）为事件初段/灾前常水参照（`is_validation_eligible=False`），其结果 **CSI = 0.0**（模型在该时刻域内水体 ≈ 0 或 0.04 km²，观测常水 1.28–2.62 km²，`POD=0`）。这是一个**真实的基期/初始场不匹配负面发现**：模型采用 `09-05 00:00` 起步且无初始地表积水（`start.wd` 初始），在 S1 09-05 过境时模型尚未建立起常水河槽/洼地水体，且 10.8 h 的积分处于洪峰前的起涨阶段，**既不能用来证明模型洪峰好，也不能用外推 09-17 来验证退水**。若要对久隆做有效洪峰/退水验证，必须将久隆模型积分延长至至少 `t ≥ 315 h`（13 天）并以实测起算水位作为初始条件。

## 4. 宁明 2026-08（GF-3 date-only 标签、外部情景模型与 E1 影子模型）

**外部 2026-08-zitan 模型（原生 t0=2026-08-21 00 CST，08-24 08:00 → t=80 h，EXCLUDE M3）**：

| 外部模型情景 | GF-3 语义 | CSI | F1 | 模拟湿面积 vs 观测湿面积 (km²，有效域内) |
|---|---|---|---|---|
| NM_2026_scen_q6000_n100 (exter | GF3_0824_total_water_primary | 0.4763 | 0.6452 | 91.3 vs 87.7 |
| NM_2026_scen_q6000_n100 (exter | GF3_0824_NEW_water_primary (model m | 0.3412 | 0.5088 | 69.5 vs 84.5 |
| NM_2026_choff_eclosed (externa | GF3_0824_total_water_primary | 0.5598 | 0.7178 | 110.3 vs 87.7 |
| NM_2026_choff_eclosed (externa | GF3_0824_NEW_water_primary (model m | 0.4073 | 0.5788 | 84.8 vs 84.5 |
| NM_2026_Q2500 (lower inflow sc | GF3_0824_total_water_primary | 0.4023 | 0.5738 | 80.5 vs 87.7 |
| NM_2026_Q2500 (lower inflow sc | GF3_0824_NEW_water_primary (model m | 0.2872 | 0.4462 | 61.7 vs 84.5 |
| NM_2026_Q6000 (high inflow sce | GF3_0824_total_water_primary | 0.4763 | 0.6452 | 91.3 vs 87.7 |
| NM_2026_Q6000 (high inflow sce | GF3_0824_NEW_water_primary (model m | 0.3412 | 0.5088 | 69.5 vs 84.5 |

**E1 影子模型（`MODEL_START=2026-08-18 00 CST`，假设过境 08-24 08:00±6h → t=146/152/158 h 全算，EXCLUDE M3）**：

| E1 影子运行 | GF-3 语义 | CSI | F1 | 1km 块自助 95% CI |
|---|---|---|---|---|
| E1_SHADOW_BASELINE (spinup | GF3_0824_water_primary (semantics A: t | 0.3445 | 0.5124 | [0.000, 0.830] |
| E1_SHADOW_BASELINE (spinup | GF3_new_water_primary (semantics B: NE | 0.2749 | 0.4312 | [0.000, 0.689] |
| E1_SHADOW_FULL_BASE (no st | GF3_0824_water_primary (semantics A: t | 0.3401 | 0.5076 | [0.000, 0.834] |
| E1_SHADOW_FULL_BASE (no st | GF3_new_water_primary (semantics B: NE | 0.2722 | 0.4279 | [0.000, 0.682] |

**宁明多义性与敏感性要点**：
1. **GF-3 语义混淆曾导致跨报告分数不可比**：`0824_water_primary`（0824 水体）与 `new_water_primary`（新增淹没）不是同一目标。若用总水体模型输出（不扣 08-06 常水）去配新增水观测，会把河槽常水错算成 FP（本表两种语义并列给出，一目了然）；反之亦然。此外旧项目脚本把 GF-3 阈值分级 `conservative / primary / permissive`（DN≤10/20/40 或相反——具体 DN 方向已在派生文件名和数值范围核对）混用，本 WP 同时列出 DN 阈值敏感性行。
2. **t0 内部不一致（2 h）已审计**：外部 `ningming_scenario.py` 注释写事件窗 `2026-08-21 00:00`（此时 08-24 08:00 为 t=80 h），但 `ningming_ensemble.py` 把最近帧定为 `frame=13`（t=78 h）并注“78h(06:00) / 84h(12:00)”，隐含 `t0 = 2026-08-22 00:00`！本 WP 同时输出 t=72、78、80、84 h 四档切片（见 `T0_SENSITIVITY` 行），证明这 2 h 口径差不解释主要误差，但必须在报告中明确选定哪个时间基准。
3. **E1 时间标签与影子门禁**：GF-3 时间精度只有 `date_only`（文件名为 8 月 24 日，无过境时刻；旧项目约定 08:00±6 h 只是**假设**）。±6 h 偏移下的 CSI 摆动范围见 DIAGNOSTICS 中 offset ±6 h 行——CSIs 在不同假设时刻下的差异与块自助区间宽度同量级甚至更大，说明 **GF-3 的时刻不确定性不能被当作精确时刻验证**。且 E1 本身 `shadow_only`，不改 S11/S12，不算独立验证（`independent_validation=0`）。

## 5. 负面结果与可用路径汇总

- 负面结果如实完整保留：
  - 贵港不同 B0/CPU/WP47 重复实现之间 CSI 差别不大（同一个相位偏差与地形展开问题主导），单纯“换用 CPU 二进制”或“加密快照”没有把 CSI 变成合格验证；
  - M3 掩膜剔除后 CSI 的变化方向与幅度在表内如实列出（有些场景提高、有些降低，因为剔除陡坡/建成区同时去掉了 FP 与部分 TP）；
  - 单锚点/阈值挑优没有进行：阈值 −19…−15 dB 全扫描列在 CSV，**不按最高 CSI 选阈值**（主阈值始终固定预注册的 −17 dB）。
- 对后续验证的有效路径：
  1. 获取同升/降轨、同相对轨道的**洪峰时刻附近** S1/SAR 时序（贵港当前只有 18:42 退水期一景洪期 SAR）；
  2. 获取 SAR 精确过境 UTC（SAFE manifest 级元数据）替代 GF-3 的 date-only 标签；
  3. 在有高程/潮位/基准闭合（G7）后再做绝对水深阈值转换。
