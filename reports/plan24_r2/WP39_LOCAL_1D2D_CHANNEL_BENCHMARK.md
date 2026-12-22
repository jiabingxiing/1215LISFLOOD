# WP39：局部 1D–2D / SGC 原型的证据升级（CPU 局部原型，只读复用）

- 状态：`LOCAL_PROTOTYPE_DIAGNOSTIC_REUSE`；时间 2026-12-22T10:16:10+00:00
- 脚本 `scripts/plan24_r2/24r2_wp39_local_1d2d_benchmark.py`；**不新增 GPU/CUDA 运行**，
  复用 WP13 既有 84 个 CPU 局部算例与 WP03/WP08 断面区间；不把原型当真实河段精度。
- 关键边界：`subgrid_channel` 与 `supergrid_channel_1d` 都 **CPU-only**（CUDA 源码去注释后 channel 关键词 0 次）；
  109 个真实断面全部 `remote_sensing_width__dem_derived_bed` / **NOT_FIELD_SURVEYED**。

## 1. 代表河段（5 个原型，来自 WP03 多维标签，不是单一宽度阈值）

| 原型 | 类型 | W (m) | 网格宽 | 设计床深 (m) | 走向角 (°) | 适用问题 |
|---|---|---:|---:|---:|---:|---|
| P1_narrow_1cell | 窄于网格 | 77.5 | 1.55 格 | 0.26 | 52.8 | 亚网格宽度/量化误差 |
| P2_2cell | 约 2–3 格宽 | 110.0 | 2.20 | 1.77 | 14.6 | 部分湿/网格离散 |
| P3_wide_5cell | 宽于网格 | 205.0 | 4.10 | 5.33 | 19.1 | 大宽深比/多行表示 |
| P4_bend_R292m | 弯道 | 150.0 | 3.00 | 3.22 | 78.0 | 二次流/横向输水被忽略 |
| P5_confluence | 汇流口 | 162.5 | 3.25 | 2.57 | 74.4 | 拓扑/汇流未识别 |

## 2. C0 burn-in 与独立 1D/SGC 通道的冲突（必须显式处理）

- C0 的 50 m DEM 是**烧槽**过的（`bed_aggregation`：格内有走廊子格→取走廊内最小床面）；
  WP13 的 A 架构 = 在 50 m DEM 上直接烧槽 + 单点源。
- `subgrid_channel`（SGCwidth/SGCbed/SGCbank）与 `supergrid_channel_1d`（riverfile）假定 2D DEM 是**无槽滩地**。
  若在 C0 烧槽 DEM 上再开 SGC/1D，会出现**同一河槽储水被 2D 栅格和 1D 通道双重计入**。
- 本轮 WP13 原型已按此处理：B/C/D 的 `dem.asc` = `zb`（滩地，未烧槽），A 才烧槽；
  `WP39` 不改这一处理，也不把“无槽 DEM”冒充成真实河段地形。
- 结论：正式推进 `subgrid_channel`/`supergrid_channel_1d` 前，必须为**每个真实河段**重建无烧槽滩地 DEM 与
  独立 channel 几何/断面；不能直接复用 C0 烧槽 DEM。这仍是**结构前置条件**，本轮只登记，不实施。

## 3. 断面曲线（带不确定性，不写成真实断面）

- `WP39_STAGE_AREA_CONVEYANCE_CURVES.csv`：在 5 原型 × 4 个 h_frac 上，以矩形等效给 A(η)/P(η)/R(η)/K(η)
  的中央值，并用 WP03 的 W_lo/W_hi、depth_lo/depth_hi、主槽 n∈{0.02,0.03,0.05} 做**区间传播**。
  这是“参数不确定性带”，不是把某个值当真实断面。
- 实测状态：5 个原型都是合成解析断面；**109 个真实断面没有一条实测**（0 条 field survey）。
  因此这些曲线只用于**结构/量级灵敏度**，不能支持“某河段真实输水能力”的声明。
- 另：`WP13_SECTION_STAGE_CURVES.csv` 的 109×32 曲线基于 C0 烧槽 DEM 与遥感宽度，同样不是实测。

## 4. 1D–2D 与河滩交换、守恒（来自既有 CPU 原型结果）

- 总账：`WP39_EXCHANGE_MASS_LEDGER.csv`（84 行）；每行含 qin/qout、vol、verr_rel、
  河槽蓄水 `ch_store_max_m3`、滩地蓄水 `fp_store_max_m3`、连接面 `conn_faces_peak`、CPU wall/RSS、rc。
- 架构汇总（全场景；median 见 `WP39_ARCHITECTURE_UNCERTAINTY.csv`）：

| 架构 | n | rc=0 | verr_rel median | verr max | 河槽/滩地交换可观测性 |
|---|---:|---:|---:|---:|---|
| A（烧槽 2D） | 21 | 21 | 9.34e-03 | 2.50e-02 | 2D 内部，无独立 channel |
| B（SGC） | 21 | 21 | 8.69e-07 | 2.21e-06 | 河槽蓄水由 Vol−fp_store 推算；**无独立连接面 Q 输出**（conn_faces 全 NaN: True） |
| C（1D supergrid） | 21 | 21 | 1.05e-02 | 8.64e-02 | 1D profile Flow/Storage 可得；**2D 连接面 conn 也全 NaN**（True） |
| D（2D+V 断面） | 21 | 21 | 6.60e-03 | 2.38e-02 | 含连接面计数 |

- 守恒：B 的 `verr_rel` 中位 8.69e-07 最低（SGC 通道为有限体积闭合写法），
  A/D 为 2D ACC 通路；C 的 profile 与 2D 之间没有统一面通量输出，`verr_rel` 高于 B。
- **交换量可观测性不足**：B 的 `conn_faces` 无输出、C 的连接面通量缺失；本轮能给的只有
  “蓄水划分/剖面流量”而非真正的 1D–2D 通量闭合。因此不能判定“交换质量账本闭合”。
  这是 WP39 的核心阻塞项（`EXCHANGE_MASS_LEDGER` 存在但 **闭合证据不足**）。
- 有单独汇流/回水局部爆值：WP13 记录 `C` 的 confluence 出现不稳定，本表 `q_peak_out` 中位 463.1
  只是汇总，不能当真实；个别 run 的极端值须单独列（见 `EXCHANGE_MASS_LEDGER.csv` 按 `q_peak_out_m3s` 排序的末端行）。
- CPU 成本（全场景汇总）：A 5.2 s / B 3.1 s /
  C 5.8 s / D 5.4 s（每算例，微基准）。
  **不与历史 GPU 正式结果作精度胜负比较**。

## 5. 断面参数敏感性（上下界、宽/深/岸顶）

- 已在 stage-A-K 曲线中对 W、depth、n 三组上下界做解析传播（`variant` 列）。
  K 的区间随 W/depth 变化明显（详见 CSV 的 central/narrow_shallow/wide_deep/n_low/n_high 行）。
- **缺**：真实河床高程、真实断面形状、真实岸顶、真实 main-channel n、真实深泓。岸顶/床高误差的现场检验
  需实测断面；本轮不可做，只登记 `NOT_FIELD_SURVEYED`。
- 结构物/弯道/汇流口控制传播（P4/P5）：拓扑与局部结构问题已列为独立类别，未用粗糙度参数替代。

## 6. 结论（允许的用语）

- 架构可行性（CPU 原型）已验证，**真实参数仍未识别**；`subgrid_channel`/`supergrid_channel_1d` 都未获准移植到正式 GPU。
- 1D–2D 交换质量闭合**未证明**：B/C 均无独立连接面 Q 输出；需要 C++ 侧增加通量输出或离线诊断后再谈闭合。
- burn-in 冲突仍需逐真实河段重建无烧槽滩地 DEM 与独立 channel 几何。
- 未改 CUDA/模型源码、未改 C0/正式输入/评分、未改 S11/S12/E1/E3/WP06 门禁。

## 7. 产物

| 文件 | 内容 |
|---|---|
| `WP39_STAGE_AREA_CONVEYANCE_CURVES.csv` | 5 原型 × h_frac × 参数上下界的 A/P/R/K 曲线 |
| `WP39_EXCHANGE_MASS_LEDGER.csv` | 84 个 CPU 原型的交换/蓄水/守恒/成本账本 |
| `WP39_ARCHITECTURE_UNCERTAINTY.csv` | 架构 × 场景的统计与不确定性 |
| `wp39_manifest.json` | manifest |
