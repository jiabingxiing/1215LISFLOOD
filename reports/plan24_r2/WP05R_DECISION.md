# WP05R：复核 C0/C2a 几何结果的物理含义（裁定）

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`（复核完成）。**裁定：`STOP_C2A_EXPANSION__KEEP_CANDIDATE`**——C2a 本轮停止扩展，保留为稳健性候选；不扩大任意抬升幅度；下一步改为有断面资料约束的候选方案（与 WP08 衔接）。
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp05r_geometry_activity.py`（rc=0，294.7 s；仅读取既有 C0/C2a E2 快照与锁定输入，**未运行任何求解器**）；缓存复用重跑 `--reuse-cache`（rc=0，24.3 s）。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_wp05r_geometry_activity.py`（只读）；复用 `src/lfp/plan24_r2/common.py`（`read_asc_fast`/`snapshot_times`）、`src/lfp/diagnostics/plan24_r1/section_geometry.py`（`build_transect`/`sample_cell_centered`/`runs_from_wet`/`main_run`）、`section_flux.py`；断面几何口径与 WP03 完全一致（走廊占比≥0.25 的主槽连续段 ±150 m，2.5 m 采样）。未修改任何求解器输入、配置或官方脚本。
4. **正式文件未改证明：** 只读 `runs/plan24_r2/P24R2-C0-E2-BASE`、`P24R2-C2A-E2-GEOM`、`data/derived/plan24_r2/geometry/{diff_C2a_minus_C0_50m_E2.tif,channel_protection_mask_50m_C0.tif,centerline_sites_12p5.parquet}`、`data/derived/plan24_r2/reach/reach_definition.json`；`git status` 仅新增本 WP 的脚本/报告/图/缓存（`runs/plan24_r2/P24R2-WP05R-CACHE/` 为 scratch）。C0 `dem.asc` `38910793…`、C2a `7c817254…`、`manning.asc` 逐位一致（单因素）。
5. **输入/输出 SHA-256：** `manifests/plan24_r2/P24R2_WP05R_geometry_activity.json`（锁定输入 11 项 + 输出 7 项 + 图 3 张 + 证据等级）。
6. **测试：** 新增 `tests/plan24_r2/test_wp05r_activity.py`（活动分类定义、95 格/93 站点一致性、A/K/V 单调性与非负、K=A R^(2/3)/n、曲线 C0↔C2a 差异一致性、峰时差符号与绝对值字段、来源审计时间换算）。
7. **量化结果：** 见 §1–§6；关键：**66/95 个改动格在 E2 中活动**（29 始终干燥、20 偶发、12 洪峰活跃、34 主槽持续活跃），活动格最大水深中位 5.70 m、最大速度 3.37 m/s、最大法向通量中位 198 m³/s；但 **K(η)/V(η) 变化仍小**（93 站点 |ΔK/K| 中位 0.96%、P90 4.66%、最大 31.8%，仅 7 站 >5%、1 站 >10%；活动站点中位 1.6%、最大 7.0%、无一 >10%；109 官方断面仅 k=68 非零、最大 3.1%；|ΔV/V| 中位 0.7%、活动站点中位 1.36%）。改动格所在 250 m 截面的顺流向通量占该处断面 Q_n 中位仅 3.5%（P90 25.5%，最大 37.6%）。
8. **证据等级：** `OBSERVED`（快照重算、活动统计、通量份额）；`REPRODUCED`（输入/输出哈希、时间线换算、6h 与全事件 `run.par` 差异）；`DIAGNOSTIC`（A/P/R/K/V 曲线为固定 C0 糙率下的几何-水力函数，非新模拟）；`INFERRED`（`run_manifest.started` 的时区=CST）；`UNKNOWN`（WP05 执行当时是否触碰过 6 个 run 目录的写入痕迹）。
9. **未解决问题：** ①C2a 的 95 格中 **94 格不在官方 109 断面重点河段（宁明→县城）内**（仅 1 格在 k=68 附近 43 m），因此官方两站指标对 C2a 不敏感是"位置 + 幅度"共同结果，不能外推到"烧槽几何整体无效"；②活动格与 K 变化不呈单调关系（活动格 dz 中位 0.675 m 小于干燥格 1.0 m）；③K 曲线的湿周采用栅格"阶梯 + 端点竖向"定义，与 WP08 的投影湿周口径需并列说明；④P/R 的绝对精度受 50 m 栅格与 12.5 m 先验限制。
10. **下一步允许性：** 允许进入 WP08（横断面/河宽分辨率审计）与 WP06（等效糙率微基准）。**不启动** R1/R2 全尺度糙率矩阵；不扩展 C2a 的抬升幅度；S11 保持 FAIL、S12 LOCKED、E1 不解锁。

## 1. 95 个改动格点的空间清单

来源：`reports/plan24_r2/WP05R_C2A_ACTIVE_CELL_ATTRIBUTION.csv`（95 行；字段 `cell_id,x,y,z_C0,z_C2a,dz,reach_id,section_id,site_id,dist_to_centerline_m,cluster_id,official_reach_k,official_reach_dist_m` + C0/C2a 两套活动统计）。

- 95 格全部为抬升（`dz` 0.02–34.29 m，中位 0.89 m），净体积 **+0.354 Mm³**；与 WP03/P24R2-03 一致。
- 最近中心线站点 **93 个**（2 个站点各吸附 2 个改动格）；跨 **17 个 reach_id**、**86 个 250 m 截面聚类**。
- 距中心线：最小 8.8 m、中位 **118.9 m**、最大 203.3 m——全部在 400 m 走廊带内，但多数在"主槽带"外侧的漫滩/边滩一侧。
- 距官方 109 断面重点河段：**仅 1/95 格在 2 km 内**（k=68，43 m），其余 94 格距重点河段 4–41 km；`official_reach_k` 仅作参照，不用于定义断面。

## 2. E2 活动统计（C0 输出；湿阈值 0.05 m；481 快照）

| 分类 | C0 n | C2a n | C0 dz 中位 (m) | C0 最大水深中位 (m) |
|---|---:|---:|---:|---:|
| 始终干燥 `always_dry` | 29 | 36 | 1.00 | 0.003 |
| 偶发湿润 `occasional_wet`（湿时<25%） | 20 | 19 | 1.19 | 1.36 |
| 洪峰活跃 `flood_peak_active`（25–90%） | 12 | 10 | 0.75 | 5.28 |
| 主槽持续活跃 `main_channel_persistent_active`（≥90%） | 34 | 30 | 0.57 | 7.68 |

- **66/95（69%）在 E2 中活动**，29/95 始终干燥；C0 平均湿时比例 0.458。
- 活动格（66）最大水深中位 5.70 m、最大 22.85 m；最大流速 3.37 m/s；最大法向通量中位 198 m³/s、最大 1018.9 m³/s；47 格峰值 |Q_n|>100 m³/s、54 格 >10 m³/s。
- **36 格 `dz` 大于其 C0 峰值水深**（其中 29 格始终干燥、7 格活动）——对这部分格点，抬升把河床抬到水面以上，物理上等价于"提前干出"，但它们在 E2 中本就不输水。
- 活动格 `dz/最大水深` 中位仅 **0.107**：抬升幅度相对过水深度小，是水动力不敏感的几何原因之一。
- 95 格合计储水变化：最大 **+0.134 Mm³**（t=149.5 h），末态 +0.066 Mm³；相对河段储水峰值 30.78 Mm³ 为 0.4%。与 WP05 的 `S_max_delta` 0.001 Mm³（河段控制体口径）量级不同但方向一致（此处仅 95 格，不含控制体交换）。

## 3. 改动格点的输水份额

`WP05R_95CELL_FLUX_SHARE.csv`：分子 = 同一 250 m 截面内改动格点顺流向正通量之和（C0），分母 = 该站点局地断面 `Q_n`（同断面几何，C0 峰时帧）。

- 93 站点（87 个有非零份额）：**中位 3.5%**，P10 0%，P90 25.5%，最大 **37.6%**；无站点 >100%。
- 最高份额站点为 reach `20474949`（s≈21.3 km，2 格）、`19688401`（35.0 km）、`19178298`（5.3 km）等——均非官方重点河段。
- 结论：**改动格点确实参与输水，但只承担所在断面的一小部分**；它们不是"死格"，也不是"主槽控制断面"。

## 4. 断面 A/P/R/K/V 曲线（C0 vs C2a）

交付物：`WP05R_CROSS_SECTION_RATING_CURVES.parquet`（16,871 行：93 站点 + 109 官方断面 × 80 水位 × C0/C2a 宽表）与 `WP05R_SECTION_STAGE_METRICS.csv`（606 行：洪峰前/峰值/退水三水位）。

定义：`A=∫(η−z)dl`；`P=湿采样段床面长度+各段两端竖向水深`；`R=A/P`；`K=A R^(2/3)/n`，n 固定为 C0 走廊糙率中位（0.03）；`V=A×250 m`（250 m 河段单元储水，m³）；`Q_n` 为官方断面法向通量。

- **93 站点**（每个站点取三水位 |ΔK/K| 最大值）：中位 **0.96%**、P90 **4.66%**、最大 **31.8%**（site 3877，reach `17762674`，s=23.2 km，该格在 C0 始终干燥、dz=0.83 m）；**7 站 >5%，1 站 >10%**。
- **活动站点（64）**：|ΔK/K| 中位 1.6%、最大 7.0%，**无一 >10%**；`|ΔV/V|` 中位 1.36%（峰值水位）。
- **109 官方断面**：仅 **k=68** 非零（该断面 1 个改动格），|ΔK/K| 峰值 2.62%、洪峰前 2.88%、退水 3.12%；`|ΔV/V|` 1.58–1.89%；`ΔW_wet=0`（抬升未改变湿宽）。其余 108 断面 ΔK=ΔV=0（断面带内无改动格）。
- `A(η)`、`V(η)` 随 η 单调不减，且 C2a ≤ C0（抬升只会减少过水面积/储水）；`K(η)` 大体随 η 增大但**不保证单调**（漫滩扩展时湿周跳增可使 K 回落），且抬升在少数水位下可使 `K` 小幅**上升**（A 减少但湿周 P 缩短更多）：16,160 个非空曲线行中 258 行（1.6%）`ΔK>0`，最大相对幅度 7.3%；三水位 606 行中 21 行 `ΔK>0`，最大 1.35%。这些行的共同特征是 `ΔP<0`，属湿周定义下的几何效应，不是数值噪声。

**判读：** 变化格点活动，但 **K(η)/V(η) 的变化（中位 ~1%，活动站点 ≤7%，官方断面 ≤3.1%）显著小于 WP05 的数值包络（0.499–0.575 m 水深）与观测/输入不确定性**，也小于 K 对 n 的不确定性（n 在 0.02–0.15 之间变化对应 K 的因子级变化）。因此 C2a 的"水动力不可分辨"不是数值假象，而是**几何改动的幅度与位置不足**。

## 5. 来源复核（摘要，详见 `WP05R_RUN_PROVENANCE_AUDIT.md`）

- 6 个全事件 run 由 `P24R2-04` 在 2026-12-20 00:10–12:05 CST（= 12-19T16:10Z–12-20T04:02Z）实际执行；WP05 的 runner 按幂等逻辑复用；**WP05 本轮唯一新跑的 GPU 运算是 6h C2a 验证 `P24R2-WP05-C2A-REP6H`**（09:21Z，5.38 s，rc=0，13 快照）。
- 时间线换算到 UTC 后自洽（manifest 10:01Z 晚于全部 6 run）；**更正**此前"manifest 早于 run"的判断（UTC/CST 混用）。
- `run_manifest.started` 为无时区本地时间（CST）；`created_utc` 为 UTC——已在 manifest 与本报告中固定口径。
- 官方峰时差 = 模拟峰时 − 观测峰时（有符号，`src/lfp/metrics.py:217`）；`WP05R_PEAK_TIMING_SIGN_AUDIT.csv` 同时给 `peak_timing_signed_h` 与 `peak_timing_abs_h`。**"fixAB 反号"指县城站候选−基准差值（prod −0.07 h / fixAB +0.07 h），不是峰时差本身反号**（两者均为正，模拟滞后）。

## 6. 裁定（按预注册规则）

规则（`PLAN24_R2_WP06plus_first_principles_review.md` §4）：
- (a) 绝大多数变化格不活动且 K/V 变化小 → 停止扩展；
- (b) **变化格活动但 A/K/V 变化仍小 → 当前候选幅度/位置不足以检验该机制，不代表 DEM 算法整体无效；下一步改为有断面资料约束的候选，不扩大任意抬升幅度**；
- (c) 影响集中在少数主槽断面 → 仅做局部断面候选（需测深/遥感/可靠断面先验）。

本 WP 证据：**66/95 活动**（不满足 (a) 的"绝大多数不活动"）；**活动站点 |ΔK/K| ≤7%、官方断面 ≤3.1%、|ΔV/V| 中位 1.4%**（满足 (b) 的"变化仍小"）；改动格跨 17 个 reach、86 个截面聚类，仅 1 格在官方重点河段（不满足 (c) 的"集中在少数主槽断面"）。

**裁定：`STOP_C2A_EXPANSION__KEEP_CANDIDATE`。**
- C2a 本轮**停止扩展**，保留为稳健性候选（与 `geometry_freeze.json` 的"保留 C0 为预注册参考几何"一致）。
- **不**扩大抬升幅度、**不**做全域烧槽调参。
- 下一步：由 **WP08** 给出有断面资料约束的候选（宽度/断面形状先验、分辨率敏感性）；若 WP08 判定 50 m 对主槽断面不可接受，转 WP12（SGC/1D–2D）评估。
- **S11 保持 FAIL、S12 LOCKED、E1 不解锁**；R1/R2 全尺度糙率矩阵在 WP06 通过前不启动。

## 7. 证据等级与局限

- `OBSERVED`：95 格空间清单、活动分类、通量份额、断面曲线、来源 manifest。
- `REPRODUCED`：输入/输出哈希、`run.par` 差异、时间线换算、6h 快照与全事件 `run.par` 一致性。
- `DIAGNOSTIC`：A/P/R/K/V 为**固定 C0 糙率**下的几何-水力函数；`Q_n` 与 `V` 为断面/单元尺度诊断，未做新水动力模拟；湿周采用栅格阶梯口径。
- `INFERRED`：`started` 时区=CST（`date` + mtime 交叉验证，非 manifest 字段）。
- `UNKNOWN`：WP05 执行当时对 6 个 run 目录是否有写入；真实测验断面几何（WP04 记 UNKNOWN）。

## 8. 产物清单

| 文件 | 内容 |
|---|---|
| `reports/plan24_r2/WP05R_C2A_ACTIVE_CELL_ATTRIBUTION.csv` | 95 格清单 + C0/C2a 活动统计 + 分类 |
| `reports/plan24_r2/WP05R_ACTIVITY_CLASSES.csv` | 四类活动统计（C0/C2a） |
| `reports/plan24_r2/WP05R_CROSS_SECTION_RATING_CURVES.parquet` / `.csv` | 202 个断面 × 80 水位 × C0/C2a 的 A/P/R/K/V/W_wet 曲线 |
| `reports/plan24_r2/WP05R_SECTION_STAGE_METRICS.csv` | 三水位 A/P/R/K/V/Q_n/V 对照（606 行） |
| `reports/plan24_r2/WP05R_95CELL_FLUX_SHARE.csv` | 93 站点处改动格通量占局地断面份额 |
| `reports/plan24_r2/WP05R_RUN_PROVENANCE.csv` | 8 个 run 的 manifest/哈希/时间 |
| `reports/plan24_r2/WP05R_PEAK_TIMING_SIGN_AUDIT.csv` | 6 run × 2 站有符号/绝对峰时差 |
| `reports/plan24_r2/WP05R_RUN_PROVENANCE_AUDIT.md` | 来源复核报告 |
| `reports/plan24_r2/WP05R_DECISION.md` | 本文件 |
| `figures/plan24_r2/WP05R_cells_activity_map.png` | 95 格活动分类空间图 |
| `figures/plan24_r2/WP05R_dz_vs_activity.png` | dz vs 湿时比例 / 最大水深分布 |
| `figures/plan24_r2/WP05R_rating_curves_representative.png` | 6 个代表断面 K(η) 曲线 |
| `manifests/plan24_r2/P24R2_WP05R_geometry_activity.json` | 汇总 manifest |
| `runs/plan24_r2/P24R2-WP05R-CACHE/extract.npz` | 提取缓存（scratch） |
