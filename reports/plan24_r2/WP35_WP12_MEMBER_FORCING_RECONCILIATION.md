# WP35：WP12 20 成员 forcing 一致性重建（新建诊断版本，历史输出保留）

- 状态：`DIAGNOSTIC_ONLY`；裁定 **旧 20 成员 `STALE_FOR_REVISED_RAIN_FORCING`**，新 19 成员已重建并跑完 240 h，
  `B_alpha1.0` 与 WP34 R1 恒等（只读复用）。时间 2026-12-22T10:58:48+00:00
- 脚本：`scripts/plan24_r2/24r2_wp35_member_forcing_rebuild.py`（build/smoke/run）、
  `scripts/plan24_r2/24r2_wp35_post.py`（eval/scan/report）
- 不覆盖、不改写任何历史 `P24R2-WP12-*` 文件；旧输出/哈希全部保留，标记只写中央账本
  （`manifests/plan24_r2/wp35_stale_marking.json`，不写历史目录）。

## 1. 旧 20 成员为什么 STALE（WP28 发现，本轮复核）

- 19/19 有求解器输入的旧成员，其模型 2D `net_rain` 都是 C0 旧文件（sha `6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341`），即修正前“两片率相加”造成的约 2× 高估；
  `B_alpha1.0` 旧目录只有 identity 说明/指标、无求解器输入与 `net_rain.rain`，属身份对照，不计入 20 个可执行成员；
- 旧成员 `net_rain.rain` 与 C0 逐字节相同（`WP35_MEMBER_DEPENDENCY_LEDGER.csv` 中 `old_rain_is_c0=19/19`，identity 成员为 NA）；
- 旧 Q(t) 层（模型边界）里 16/20 已使用 corrected IMERG/ERA5，B 成员为区域化 Q；于是 Q(t) 与 2D rain **语义不匹配**；
- 结论与 WP28 一致：旧 20 成员只能作历史记录，**不得再当作 corrected-rain 成员集合使用**。本轮新建 19 个
  `P24R2-WP35-*`，B_alpha1.0 复用 R1（修正 CN65 雨 + C0 upstream）。

## 2. 成员结构（不得按文件名猜）

| 结构 | 成员 | Q(t) 源 | Q 损失/CN | 2D rain |
|---|---|---|---|---|
| A_event_rainfall_runoff | A_CN60/65/75 × k5/9/14（9） | IMERG_corrected（Q 层） | SCS-CN 60/65/75 + Nash k | 同成员 CN 的 revised IMERG（逐时 mean，6×9 域） |
| A_event_rainfall_runoff | A_ERA5_CN65_k9（1） | ERA5 | SCS-CN 65 + Nash k9 | ERA5（12 点 AOI 面平均，非 6×9） |
| B_regionalization | B_alpha1.0 / B_alpha0.7（2） | 80703400 Q × 面积比 | 无损失模型（区域化） | revised IMERG CN65 |
| A_perturbation | P_*（5） | A_CN65_k9 扰动（峰/体积/宽度/±4h） | — | revised IMERG CN65 |
| A_interaction | C1 / C2 / C3（3） | A 结构交互 | — | C1/C3 revised IMERG（CN65/CN75）；C2 ERA5 |

- 逐成员来源、旧/新哈希、二进制、时间锚点在 `WP35_MEMBER_DEPENDENCY_LEDGER.csv`。
- 2D rain 与 Q(t) 的“同产品/同 CN/同时窗”约束：
  - A_CN*：Q 层用 corrected IMERG（WP12 已 /2），本轮 2D 用同一 corrected 6×9 IMERG + 同 CN；
  - A_ERA5 / C2：Q 层用 ERA5；2D 用 ERA5。**限制**：Q 层用 1272.4 km² 子流域 ERA5，2D 用 12 点 AOI 面平均，
    空间掩膜不同（WP07 已登记）；未重算 ERA5 6×9，属未解决数据溯源限制（见 `wp35_net_rain_era5.rain` 头注）。
  - B：Q 为 80703400 区域化（无雨量损失模型），2D 雨在本轮统一用 revised IMERG CN65（诊断标签，不是 B 的“同产品”匹配；
    B 的 Q 本就不来自雨量模型）。B_alpha1.0 = 修正雨 + C0 upstream，与 R1 完全相同，故只读复用。
- 观测 Q 角色缺口：**80703400 discharge 在 `observation_role_ledger.yaml` 中 MISSING_NOT_AVAILABLE**
  —— ledger 仅有 `e2_80703400_z_20260703_20260710` 水位记录，无 discharge 角色/测量记录。
  **序列本身存在**：`data/processed/hydro/E2_hydro_long.csv` 有 192 条逐时 Q（46.9–2560 m³/s，无缺测/无非缺测插值），
  WP12 Q_ref 与 B 成员使用它；缺口是“角色登记缺失”，不是观测缺失。本轮按 `MISSING_NOT_AVAILABLE` 记录，未编造 role。
- 锚定：48 h 上游 = 206 m³/s 的契约在 17/20 成立；3/20 违反（P_WIDTH_X1P5 211.6938、
  C1 212.8325、
  C3 206.0190）。
  **根因（公式）**：`T(t)=Q_obs_nakan(t)−Q_ref_1272(t)+Q_member(t)`，而 `Q_member(t)=b0+a(t)` 的扰动 `a(t)` 被
  `np.where(t>=48, …, 0)` 限制在 t≥48 才非零；P_WIDTH 的 `stretch` 用 `np.interp(..., left=0.0)`、C1 对 stretch(a*1.2)、
  C3 的 `shift(..., -4)` 把 t=48 之后的异常左移 4 h 到 t=44。这些实现使 t<48 出现非零 a(t)：
  P_WIDTH_X1P5 在 t=48 前最大偏离 +5.4978、C1 +6.5974、C3 +0.0156（t=48 值分别 211.6938/212.8325/206.0190）。
  属于**扰动定义的边界实现错误（结构性）**，不是时间轴/插值/源数据错误。本轮**不手工覆盖数值**；新成员按原
  WP12 Q(t) 原样重建并在账本显式标记 `anchor_ok=False`。三成员仍标记 `ANCHOR_CONTRACT_VIOLATION__NOT_REUSABLE_AS_ANCHORED`。
- 另外 `B_alpha1.0` 无 `res.mass`、无 solver 输入（WP12 identity-only）；本轮用 R1 身份复用，不新跑。

## 3. 新的重建集合（240 h）

- 19 个新成员：`runs/plan24_r2/P24R2-WP35-<member>`。单因素对照：
  - 对 C0：`model.bdy`（成员 Q）+ `net_rain.rain`（修正语义）两文件不同，其余 solver 输入逐位相同（staging_manifest 断言）；
  - 对旧 WP12 同成员：**只** `net_rain.rain` 不同（`model.bdy` 逐位相同）；
  - 对 WP34 R1：**只** `model.bdy` 不同（`net_rain.rain` 同为修正 CN65）；
  - 二进制 `e076598c…`（C0/正式 GPU），GPU 2/3 各一半，rc=0。
- 240 h 输出完整性：`WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv` 列有 `output_passed/wd_nan/wd_negative/res_mass_sha256/...`；
  通过 19/19，异常 无，481 快照、last time 240 h。
- 3 个 96 h smoke 先跑（低/中/高流量端元 A_CN60_k5、A_CN65_k9、B_alpha0.7）：rc=0，wall 44 s，`res.mass` 存在；
  只验证链路（雨从 t=48 开始），不作全事件结论（`WP35_SMOKE_CHAIN.csv`）。
- 雨量账本：新 2D 净雨（240 h 行和）CN60 27.3481 / CN65 35.4633 / CN75 54.1663 mm；ERA5 65.3081 mm；
  旧 C0 124.2992 mm（241 行）。`eval.inflow.rain_m3` 用 241 行全和，`WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv` 同时列出
  240/241/trapz/applied 四种口径，**不得混比**。
- 边界：`east=0`；upstream 总入流 = 那堪实测 − 1272 参考 + 成员 Q；`WP35_MEMBER_DEPENDENCY_LEDGER.csv` 逐成员给出
  Q 源/CN/损失模型/旧新 hash。B 成员使用 80703400 序列与 Q_ref 同一序列（重复出现，不是新独立观测）。

## 4. 结果（DIAGNOSTIC_ONLY；不改正式 E2）

| 成员 | 雨(m³,241行) | 边界(m³) | dV(m³) | E_mass | NSE 80704100 | NSE 80704000 | GPU | wall(s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A_CN60_k5 | 109,189,256 | 1,488,482,473 | 144,994,982 | 0.0016 | 0.9450 | 0.8233 | 2 | 142 |
| A_CN60_k9 | 109,189,256 | 1,484,362,133 | 141,514,982 | 0.0016 | 0.9488 | 0.8307 | 3 | 142 |
| A_CN60_k14 | 109,189,256 | 1,480,523,933 | 141,034,982 | 0.0016 | 0.9531 | 0.8258 | 2 | 122 |
| A_CN65_k5 | 141,583,696 | 1,509,248,725 | 178,874,982 | 0.0017 | 0.9285 | 0.8482 | 3 | 121 |
| A_CN65_k9 | 141,583,696 | 1,504,866,719 | 176,044,982 | 0.0017 | 0.9338 | 0.8574 | 2 | 209 |
| A_CN65_k14 | 141,583,696 | 1,500,773,827 | 174,354,982 | 0.0017 | 0.9375 | 0.8530 | 3 | 209 |
| A_CN75_k5 | 216,238,572 | 1,549,425,728 | 253,154,982 | 0.0018 | 0.8699 | 0.8856 | 2 | 295 |
| A_CN75_k9 | 216,238,572 | 1,544,639,063 | 250,854,982 | 0.0018 | 0.8791 | 0.9014 | 3 | 295 |
| A_CN75_k14 | 216,238,572 | 1,540,147,633 | 249,764,982 | 0.0018 | 0.8854 | 0.8971 | 2 | 287 |
| A_ERA5_CN65_k9 | 260,640,545 | 1,434,242,625 | 281,324,982 | 0.0020 | 0.9615 | 0.7552 | 3 | 287 |
| B_alpha1.0 | 141,583,696 | 1,498,090,651 | 163,054,982 | 0.0016 | 0.8930 | 0.8465 | 2 | 123 |
| B_alpha0.7 | 141,583,696 | 1,517,555,436 | 164,284,982 | 0.0016 | 0.8608 | 0.8715 | 2 | 306 |
| P_PEAK_PLUS20 | 141,583,696 | 1,537,355,836 | 182,344,982 | 0.0017 | 0.8966 | 0.8937 | 3 | 304 |
| P_VOL_MINUS20 | 141,583,696 | 1,537,337,523 | 183,314,982 | 0.0017 | 0.8957 | 0.8926 | 2 | 305 |
| P_WIDTH_X1P5 | 141,583,696 | 1,565,209,934 | 183,114,982 | 0.0017 | 0.8612 | 0.9156 | 3 | 305 |
| P_EARLY4 | 141,583,696 | 1,505,136,212 | 174,704,982 | 0.0017 | 0.9351 | 0.8543 | 2 | 317 |
| P_LATE4 | 141,583,696 | 1,502,586,937 | 174,534,982 | 0.0017 | 0.9271 | 0.8552 | 3 | 318 |
| C1_IMERG_CN65_PEAK20_WIDTH150 | 141,583,696 | 1,609,767,633 | 190,094,982 | 0.0017 | 0.7625 | 0.9428 | 2 | 280 |
| C2_ERA5_CN65_PEAK20 | 260,640,545 | 1,452,606,824 | 286,304,982 | 0.0021 | 0.9622 | 0.7811 | 3 | 281 |
| C3_IMERG_CN75_EARLY4 | 216,238,572 | 1,544,933,258 | 249,304,982 | 0.0018 | 0.8792 | 0.8919 | 2 | 145 |

- 口径：`eval_dv_m3` 来自 `res.mass`；`eval_rain_m3` 为评估器 241 行全和；`rain_volume_240_m3` 为 240 行和；
  两者差是 t=240 末端重复的**定义口径差**（WP33）。
- 以上为诊断集合：不能替代正式 C0/E2 历史结果，不进入 S11/S12/E1/E3 门禁；T=48 锚点违反的 3 个成员不得当锚定合格的
  Q 集合；修正雨仅表示“雨量语义正确”，不等于验证通过（WP34 已显示 E_mass 仍 >1e-3、站点方向不一致）。

## 5. 结论与状态

- WP12 旧 20 成员：`STALE_FOR_REVISED_RAIN_FORCING`（历史保留）。
- WP35 新 19 成员：`REBUILT_240H`（诊断），`B_alpha1.0`：`IDENTITY_REUSE_WP34_R1`。
- anchors：17/20 通过；3/20 违反（结构性，已解释，未覆盖）。
- 80703400 discharge：`MISSING_NOT_AVAILABLE`（角色登记缺失；序列存在）。
- 2D 雨与 Q(t) 匹配：IMERG 组已对齐（6×9 修正 + 同 CN）；ERA5 组掩膜不一致（登记限制）；B 组无雨量损失模型（标签诊断）。
- 未改 C0/正式 E2/CUDA/S11/S12/E1/E3/WP06；未自动 commit/push。
