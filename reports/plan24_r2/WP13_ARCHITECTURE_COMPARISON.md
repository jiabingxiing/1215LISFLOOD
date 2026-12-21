# WP13：channel representation 局部原型架构对照（A / B / C / D）

## 0. 工作包交付格式（10 项）

1. **状态：** `LOCAL_PROTOTYPE_DIAGNOSTIC_COMPLETE`（`DIAGNOSTIC_ONLY`，未提交，待人工审查）。
   **架构可行性已验证、真实参数未识别。** 不声称 `subgrid_channel` / `supergrid_channel_1d` 已提高 E2。
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp13_local_arch.py build`（rc=0）
   → `run`（rc=0，84/84，wall 121 s，16 路 CPU）→ `post`（rc=0）。CPU 二进制
   `models/lisflood-fp-8.3/build-cpu/lisflood`，`OMP_NUM_THREADS=1`、`CUDA_VISIBLE_DEVICES=''`，未用 GPU。
3. **代码与配置：** `scripts/plan24_r2/24r2_wp13_local_arch.py`；
   `config/experiments/plan24_r2/wp13_local_architecture_matrix.yaml`（`PREREGISTERED_BEFORE_RUNS__DIAGNOSTIC_ONLY`，含
   原型/架构/场景/指标定义与 84 run 清单）。
4. **正式文件未改证明：** 未改 `models/**` 任何源码、未改 `runs/plan24_r2/P24R2-C0-E2-BASE/*`、未改 WP08 输入/输出、
   未改 `reach_definition.json`；全部为新目录 `runs/plan24_r2/P24R2-WP13-local/**` 内的合成算例。
5. **SHA-256：** `manifests/plan24_r2/wp13_manifest.json`（每条 run 的 input/run_manifest、solver sha `da32cda8…`）。
6. **测试：** `tests/plan24_r2/test_wp13_channel_representation.py`。
7. **量化结果：** 见 §2–§5；`reports/plan24_r2/WP13_LOCAL_ARCH_RESULTS.csv`（84 行）、`WP13_STATIC_SECTION_METRICS.csv`（80 行）。
8. **证据等级：** `DIAGNOSTIC`（合成 50 m 局部原型，非实测断面、非全流域）；`REPRODUCED`（rc=0 / sha256）。
9. **未解决问题：** 见 §6。
10. **下一步允许性：** 仅可按本报告结论做“局部原型”级工作；不得据此改 CUDA、不得开全流域 SGC/1D 矩阵、不得调 n。

---

## 1. 局部原型设计（wp13_local_architecture_matrix.yaml，预注册）

- 5 个原型河段（来自 `data_catalog/plan24_r2/channel_section_parameter_ranges.csv` 的多维标签，**非单一宽度阈值**）：
  P1_narrow_1cell (k=33, W=77.5 m, 1 格, 夹角 52.8°)、P2_2cell (k=4, W=110, 2 格)、
  P3_wide_5cell (k=9, W=205, 5 格)、P4_bend_R292m (k=59, 曲率最大 200 deg/km, R=292 m, 3 格)、
  P5_confluence (k=89, 4 格, upa 跳变 +34.9%)。
- 局部域：60×20 格 @50 m = 3 km × 1 km，示意直槽（中心 y=525 m），`z_bank(x)=100+S0_design*(L−x)`，
  `S0_design` 取 C0 快照 res-0288 的 WSE 沿链程斜率（P1 3.56e-4 … P5 1.33e-4）。
  断面用矩形（宽 W_m_band，bankfull 深 depth_bf_C0_m），**四架构同一断面**；n_channel=0.03、n_floodplain=0.0659（C0 值，不调）；
  初值 h0=0.5·Qbf 的矩形断面正常水深。**全部是合成理想断面，不是 measured cross-section。**
- 四个架构（显式名称）：
  - **A = current 50 m raster 2D（C0 式）**：50 m DEM 逐格烧槽，西边界**单点源**（C0 上游边界做法）。
  - **B = `subgrid_channel`**：2D DEM=滩地（无烧槽），`SGCwidth`/`SGCbank`/`SGCbed`/`SGCn`/`SGCchan=1`；
    宽 W>45 m 时把总宽均摊到 `ceil(W/45)` 行（每行 ≤45 m，避免 `is_large` 分支），带内分布式 W 边界。
  - **C = `supergrid_channel_1d`**：`riverfile` 60 节点（x y w n z，首节点 QVAR inflow），2D DEM=滩地，开 `profiles` 取 1D WaterDepth/Flow。
  - **D = 现有 2D + 更合理断面/边界**：2D 栅格 + WP03 `area_bf_C0_m2` 的 V 形等效断面（`depth_j=Hmax·(1−|y−yc|/(W/2))`，
    `Σdepth_j·50=A_bf`），带内分布式 W 边界。**不引入 subgrid_channel/supergrid_channel_1d**。
- 场景（84 run = 5×4×4 + P5×4 confluence）：`inbank`（0.5·Qbf 常流量 4 h）、`floodwave`（0.2→1.5→0.2 Qbf，24 h）、
  `overbank`（2·Qbf，4 h）、`backwater`（0.5·Qbf + E 边界 HFIX 抬高 1.2·d）、`confluence`（P5：主 0.25+支 0.75 Qbf）。
  同一原型内四架构同一 Q(t)；W 边界按 `input.cpp` 的 BCi1/BCi2 截断公式校准（wbc=实测格数，`bdy=Q/(wbc·dx)`），
  校准后四架构 `qin_end` 一致（如 P3 inbank 757.86 / 757.86 / 757.86 / 757.86）。

## 2. 静态断面水力几何（`WP13_STATIC_SECTION_METRICS.csv`，h_frac=1.0 即 bankfull）

| 原型 | A: A(m²)/K(m³/s) | B=C: A/K | D: A/K |
|---|---:|---:|---:|
| P1_narrow_1cell | 13.0 / 174.5 | 20.1 / 271.1 | 4.1 / 25.4 |
| P2_2cell | 265.5 / 12,749 | 194.7 / 9,297 | 97.8 / 2,414 |
| P3_wide_5cell | 1,332.2 / 131,755 | 1,092.4 / 107,397 | 627.2 / 37,401 |
| P4_bend_R292m | 482.3 / 34,057 | 482.3 / 34,056 | 206.6 / 8,344 |
| P5_confluence | 384.9 / 23,515 | 417.0 / 25,518 | 228.0 / 9,820 |

（每原型另有 h_frac=0.25/0.5/1.25 四档 A, P, R, K；`P_bf_m/R_bf_m/K_bf_50m` 也在 `channel_section_parameter_ranges.csv`）
要点：50 m 栅格（A）的 A/K 与解析矩形（B=C）差异随 W 的栅格化倍数而变（P1 的 1 格把 77.5 m 量化成 50 m，A 只有 13 m²）；
D 用 WP03 `area_bf_C0_m2` 做 V 形等效后 bankfull 面积最小（恰=A_bf），K 也最低 —— **“更合理断面”的结论取决于用哪套
断面先验，真实参数未识别**。

## 3. 动态结果（`WP13_LOCAL_ARCH_RESULTS.csv`；数值=该 run 的汇总，未列全）

**inbank（0.5·Qbf 稳态）河道中心最大水深 h_mid_max（m）**（qout_end≈qin_end 表示接近稳态）：

| 原型 | A | B | C | D |
|---|---:|---:|---:|---:|
| P1_narrow_1cell | 0.22 | 0.17 | 0.17 | 0.11 |
| P2_2cell | 1.19 | 1.17 | 1.17 | 1.71 |
| P3_wide_5cell | 3.67 | 3.49 | 3.49 | 5.92 |
| P4_bend_R292m | 2.27 | 2.11 | 2.12 | 2.81 |
| P5_confluence | 1.80 | 1.69 | 1.69 | 2.62 |

**floodwave 传播（t50_down−t50_up，s）**与**滩地最大蓄水（fp_store_max，Mm³）**：

| 原型 | lag A/B/C/D | fp_store A/B/C/D |
|---|---:|---:|
| P1 | 5485 / 6886 / 5309 / 30259 | 0.1 / 0.0 / 0.0 / 0.2 |
| P2 | 2205 / 2082 / 2070 / 9698 | 0.0 / 0.2 / 0.6 / 1.4 |
| P3 | 1045 / 700 / 991 / 2880 | 0.5 / 0.0 / 2.2 / 4.4 |
| P4 | 1142 / 1083 / 1168 / 4346 | 1.1 / 0.4 / 1.4 / 3.5 |
| P5 | 1812 / 1479 / 1983 / 6918 | 0.8 / 0.0 / 1.1 / 2.2 |

- **overbank（2·Qbf）** fp_store_max(Mm³): P2 0.4/0.7/1.2/1.7; P3 2.2/0.7/3.9/5.9; P4 2.2/1.3/2.5/4.3; P5 1.5/0.5/1.9/2.7。
  说明 A/D 的 2D 漫滩与 B/C 的（subgrid_channel / 1D 交换）滩地蓄水量同量级但**差 2–3 倍** → “河道储水/滩地交换合理”**不能**单看 WSE。
- **backwater** h_fp_max(m)（E 边界 HFIX 抬高）：P2 1.9/1.9/1.6/1.9; P3 6.9/6.8/5.7/7.1; P4 3.8/3.7/3.1/3.7; P5 3.1/3.1/2.7/3.0
  → 下游回水在四架构都出现，但 `C` 的 backwater `qin_end` 把 HFIX 边界流入算入 `Qin`（值 1.3–8.2×0.5Qbf），
  说明 `qin_end` 不可作 backwater 的归一判据。
- **confluence（P5，1.0·Qbf 总入流）**：A qin 294.2→qout 289.6、h 2.59；B 294.2→294.2、h 1.91；
  D 294.2→248.1、h 3.02、fp 0.92 Mm³。**C 的 confluence 数值爆掉**（qin 11107、h 25 m）→ 标 `INVALID`，不作结论。
- **质量守恒**：`verr_rel = |Verror|/Vol_end` 中位：A 0.93%、B ~0（1e-7）、C 1.05%、D 0.66%；
  `subgrid_channel` 的守恒最好（SGC 体积/水位换算闭合），2D 系（A/C/D）0.4–2.4% 由其 wet/dry 处理而来（`depththresh=1e-3`）。
- **连通性**：`conn_faces_peak`（河槽-滩地界面上 |q|>0 的面数）A=0（inbank 全在槽内，无界面通量）、
  D 104–120（V 形断面出槽）；说明**“是否出槽/交换”可以以界面前通量计数直接看出**。
- **成本**：wall_s 中位 A 5.2 / B 3.1 / C 5.8 / D 5.4 s；rss 12.5–13.3 MB（1200 格 50 m，16 路 CPU）。
  `subgrid_channel` CPU 最便宜（无 2D 漫滩流），`supergrid_channel_1d` 与 2D 同阶。

## 4. 网格旋转 / 断面方向敏感性

- 使用 WP08 的合成方位角实验（同 W 档、θ=0–90°、10/25/50 m、5 个宽度）：
  `|ΔK/K|` 中位 1.8%、P90 6.3%、最大 24.8%；**θ=45° 最差（中位 8.4%）** vs θ=0/90° 1.7%；
  50 m 的方位角误差约 10 m 的 1.15 倍。→ 断面-河道夹角 21 个 ≥60°（中位 33.1°，最大 89.8°）：**斜交断面（含本原型
  P4 78°、P5 74.4°）在 50 m 栅格上的 A/K 误差最大可达 ~10–25%**，不能归因于 n。
- 本轮**没有**做“旋转网格的 3D 求解”：网格旋转影响= WP08 方位角表 + 本表的角度标签（可复算），
  属静态几何，不含 `subgrid_channel` 内方向性（`SGCd8/SGCdirnfile` 未启用）。

## 5. 结论（按 §5 要求逐条）

1. **架构可行性已验证**：四个架构（含 `subgrid_channel`、`supergrid_channel_1d`）都能在 50 m 局部 CPU 域建起来、
   与同一 Q(t) 边界一起跑、出 A/P/R/K/V、WSE/Q(t)、槽/滩蓄水、交换、连通、质量守恒、传播时间、成本。
2. **真实参数未识别**：断面先验全部 `remote_sensing_width__dem_derived_bed`，无实测断面/测深/实测 n；
   A/B/C/D 的差别量级与 W、depth、`area_bf_C0_m2` 的先验选择绑定 → 不能出“谁最正确”的排序。
3. **不以 WSE RMSE 选架构**：必须并列看（表中）槽蓄量、滩蓄、交换、传播时间、质量守恒、成本；
   例如 P3 floodwave 的 h_mid_max 四种差 <2 倍但 fp_store 差 8 倍。
4. **不能宣传 SGC 改进 E2**：没有全流域、没动 C0/评分；S11 FAIL、S12 LOCKED、E1 shadow、WP06 GATE_NOT_PASSED 保持原样。
5. 允许下一步：人工审阅 → 若继续，只可在“局部原型”级增加（如 `subgrid_channel` 方向性 `SGCd8`、
   `supergrid_channel_1d` 汇口的正确配置）。不得据此改 CUDA、不得启动全流域矩阵。
