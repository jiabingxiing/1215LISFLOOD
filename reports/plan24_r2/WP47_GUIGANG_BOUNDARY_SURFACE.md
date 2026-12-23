# WP47：贵港边界情景响应面与单锚点不可识别性实验

- `completion_status`: **`COMPLETED_VALID`**（44/44 个情景全部在完全相同的 Linux CPU full-double 二进制下跑满 336 h；无一因 CSI 低或 NSE 差而停止）；
- `hypothesis_status`:
  - 对“边界 Q 幅值与峰时对站点水位和 SAR 有单调、可区分响应”：`SUPPORTED_WITHIN_TESTED_DOMAIN`（但响应面存在强耦合脊）；
  - 对“可由 10500 m³/s 单锚点识别唯一边界过程 Q(t) 并因此提高独立验证能力”：**`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**（被锚点等效族严格反证）；
- `evidence_role`: `CONDITIONAL_DIAGNOSTIC`（情景响应面，不是观测率定，也不识别唯一最优边界，`independent_validation=0`）；
- 垂直基准未闭合（G7：模型 WSE 与站水位存在 ~15 m 量级的基准差且随时段变化），因此水位只比较**相对变化与涨水幅度**，不把绝对差当 datum 修正。

## 1. 求解器身份与对照有效性（严格遵守单因素契约）

- 本轮**全部 44 个 run 的 solver SHA-256 = `067376a68e5992ab…`（完整 `067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674`）**，与 WP26 `B0_CPU_CONTROL` 完全一致；只改变 `yujiang.bdy`（以及所有情景统一改为 `saveint=3600 s` 以加密快照）。
- `saveint` 从 6 h 改为 1 h 是否改变水动力轨迹？核验：本批 `B0_SAMEGRID_CONTROL` 末体积 = 1,758,290,714.5 m³，WP26 `B0_CPU_CONTROL`（6 h saveint）末体积 = 1,758,292,323.7 m³，相对差 = **9.152e-07**。
- 历史 Windows `lisflood.exe`（sha `65130608…`）在 Linux 不可用，**本 WP 所有 ΔCSI、ΔWSE 均相对本批 `B0_SAMEGRID_CONTROL` 同二进制计算**，绝不拿历史 Windows 运行做单因素对照。
- 终态审计（`WP47_GUIGANG_BOUNDARY_SURFACE_RUN_TERMINALS.csv`）：returncode 非 0 数 = 0，快照数非 337 的 run 数 = 0，二进制哈希唯一数 = 1。

## 2. B0 同二进制参考值（`B0_SAMEGRID_CONTROL`）

| 指标 | 值 |
|---|---|
| 峰值输入 Q（峰时） | 11500 m³/s（228.0 h） |
| 输入边界累计体积 | 5.3784 × 10⁹ m³ |
| 站点锚点窗口湿格最高 WSE（峰时） | **28.338 m**（t = **235.0 h**） |
| 相对前期基面（48–120 h p10）涨幅 | 5.059 m |
| SAR 精确时刻 t=234.706 h 的 CSI / F1 / POD / FAR | **0.0741 / 0.1379 / 0.6625 / 0.9231** |
| SAR 阈值敏感性（sigma −19/−18/−17/−16/−15 dB） | 0.0350 / 0.0540 / 0.0637 / 0.0709 / 0.0786 |
| 内部质量账本 E_mass | 6.100e-05 |

注：上表 SAR 精确时刻主指标使用官方烧录 `water20m`（−17 dB）掩膜（B0 CSI = 0.0741），下方 `CSI_sigma_thr_*` 列是用重采样连续 `sigma` 阈值重算的敏感性序列（−17 dB 处 0.0637，因双线性重采样 sigma 与离散类别图边界略有差异，趋势一致，不能混用当完全相等）。WP47 主 CSI 为原生 1 h 快照线性插值结果，略高于 WP48 用 M3 掩膜剔除后从部分模型得到的 0.048–0.068（掩膜口径差异见 WP48 §2）。

注：S1 成像时刻 t=234.706 h 对应北京时间 09-12 18:42:22，B0 三角线输入峰在 t≈228 h（与 09-12 14:00 的 10500 m³/s 转引锚点 t=230 h 不同相位）；S1 观测的是峰后/退水段状态，这是贵港 CSI 与相位敏感的核心原因。另有 `WIDTH`（4 组）、`SHAPE`（5 组）、`AMPLITUDE_EXT`（2 组）、`SHIFT_EXT`（2 组）共 13 组扩展情景结果全部写入 `WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv`（扩展族 WSE 跨度 [27.936, 28.637] m）。

## 3. 二维响应面（peak_scale × timing_shift，5×5 网格全跑完）

- 二次多项式拟合决定系数：峰值 WSE 的 R² = **0.9999**；S1 CSI 的 R² = **0.9732**。
- 幅值与峰时的耦合脊：曲面系数 `(c0=27.372, c_ps=1.189, c_sh≈0)`。补充 2D 网格内 Pearson 相关系数：`Q_peak_input` vs `wse_peak_m` = **0.999**，`shift_h` vs `wse_peak_m` = **-0.000**；而 `Q_peak_input` vs `CSI` = **-0.585**，`shift_h` vs `CSI` = **0.784**。这揭示了清晰的物理分离：站点最大 WSE 几乎只由输入峰值决定（r=0.999），而 S1 退水期成像时刻的 CSI 对峰时平移远比峰值缩放敏感（|r_shift|=0.784 vs |r_ps|=0.585）。两类目标对边界形状的不同敏感方向正是它们无法互相唯一约束、且沿等值脊可互相补偿的原因。
- 全矩阵（含扩展族）S1 CSI 范围 **[0.0676, 0.0840]**。部分幅值放大或峰时后移情景的 CSI 低于 B0（负面结果如实保留）：S1 成像在退水段，加大峰值并不保证在成像时刻维持足迹内淹没面积。

## 4. 单锚点不可识别族（6 条 Q(t) 全部严格满足 Q(230 h)=10500 m³/s）

全部 6 条过程在 t=230 h 的值与 10500 m³/s 的最大绝对偏差 = **0.000000 m³/s**（严格等价）。

| 情景 | 实际输入峰值 Q（峰时） | Q(230h) | 输入总体积 (×10⁹ m³) | 站点峰 WSE (m) | 站点峰时 t (h) | t=234.7 h CSI |
|---|---|---|---|---|---|---|
| `ANCHOR_EQ_P1_LATE_PEAK14000` | 14000 (250h) | 10500.0 | 6.07 | 28.499 | 258.0 | 0.0759 |
| `ANCHOR_EQ_P2_EARLY_PEAK15000` | 15000 (205h) | 10500.0 | 6.41 | 28.545 | 212.0 | 0.0706 |
| `ANCHOR_EQ_P3_SHARP_EARLY` | 12500 (225h) | 10500.0 | 3.01 | 28.323 | 232.0 | 0.0837 |
| `ANCHOR_EQ_P4_BROAD_PLATEAU` | 10800 (250h) | 10500.0 | 5.24 | 28.314 | 255.0 | 0.0775 |
| `ANCHOR_EQ_P5_DOUBLE_PEAK` | 12000 (210h) | 10500.0 | 6.16 | 28.383 | 252.0 | 0.0728 |
| `ANCHOR_EQ_P6_SLOW_RISE_LONG_TAIL` | 10500 (230h) | 10500.0 | 5.26 | 28.271 | 281.0 | 0.0840 |

- 这 6 条锚点严格相等的过程，站点峰 WSE 跨度达 **0.274 m**，站点峰时从 **212 h 到 281 h**，累计输入边界水量最大/最小比达 **2.13 倍**。
- **结论**：不能由单锚点 Q(230 h)=10500 m³/s 唯一反演 Q(t)；“B2 唯一最优边界”的不可识别性是**结构性物理不可识别**，不是优化算法不够好。任何单锚点反演都只是人为选定了未观测的形状自由度。该结论直接输入 WP53 的结构性不可识别分析。

## 5. 负面结果与归因总结

1. **S1 CSI 普遍偏低**：全矩阵最高 CSI 仅 **0.0840**（B0 为 0.0741）。原因：
   - S1 覆盖的是 09-12 18:42（退水段）而非洪峰期；
   - 贵港 B0 采用 `choff_realdem`（未人工刻槽）100 m 网格，河道与滩地水位梯度平缓，模型在 SAR footprint 内的湿面积（`sim_area_in_valid_km2` 常远大于观测水体面积）显著偏大，FAR 高（FP 主导）；
   - footprint 外区域（M2）不计入 TP/FP/FN/TN。
2. **G7 垂直基准未闭合与 Q 来源未闭合**：Q 锚点溯源不足（`Q_PROVENANCE_INSUFFICIENT`），因此所有结果 `evidence_role = CONDITIONAL_DIAGNOSTIC`，不进入生产校准，也不更新 S11/S12。
3. 全部产物：主结果 CSV、诊断 CSV、运行终态 CSV、`data/wp47_wse_timeseries.parquet`、`data/wp47_results_summary.parquet`、图 `figures/plan24_r2/WP47_boundary_surface/WP47_RESPONSE_SURFACE_AND_ANCHOR_EQUIVALENCE.png`。
