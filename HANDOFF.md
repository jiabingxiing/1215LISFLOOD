# HANDOFF：1215LISFLOOD / PLAN24-R2 项目交接

> **给接管 Agent 的第一句话：** 你接手的是一个「研究执行、证据治理与候选诊断已经做得非常系统，但正式门禁仍未通过、没有任何生产候选、独立验证仍为 0」的洪水水动力项目。你的价值不在于马上再调一组参数，而在于读懂证据、帮 PI 判断下一步研究方向，并守住已有门禁和证据链。
>
> **交接基准（Asia/Shanghai）：** 2026-12-24（最近核验 10:00）。分支 `plan24-r2` 已包含 WP71–WP79 与本 Handoff；核验时 HEAD = `origin/plan24-r2` = `eacff2713980ce4f13c2386343684977b6175df8`（在本文件本次更新 commit 之前；最新指针始终以分支为准）；`master` = `origin/master` = `a61a24481f05c34ae127a74b35a90b5cf007b054`。
>
> **关键状态：** WP71–WP79 研究成果、本 Handoff 以及 2026-12-24 的 **GPU 2/3 可并行规则修订** 均已提交并推送到公开 `plan24-r2`，网页端可直接访问。默认分支 `master` 仍停在 R1 合并提交 `a61a244`，落后 `plan24-r2` 48 个提交（截至本次推送）。
>
> **本文件不是执行授权。** 不要据此自动跑模型、改正式输入、改门禁、commit/push/merge，或打开 E3。

---

## 0. 一页纸结论

- 项目：用官方 LISFLOOD-FP 8.3（CUDA ACC）做广西明江（崇左宁明段）2026 年 7 月洪水的 50 m 二维水动力推演，事件代号 E2；2026 年 8 月“紫檀”事件为 E1，只做影子诊断。
- 基线：C0 = `runs/E2/50m-s11best-imerg`（以及复现目录 `runs/plan24_r2/P24R2-C0-E2-BASE`）；1075×1485 格、50 m、EPSG:32648、240 h；核心参数 `n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75`，IMERG `net_scs`。
- 正式门禁：**S11 FAIL**（`E_mass=0.002465 > 1e-3`）；**S12 LOCKED**；`allow_e1_execution=false`；**E1 = shadow_only**；**E3 = NOT_OPEN**；**WP06 = GATE_NOT_PASSED**。
- 生产裁决：**`production_candidate = False`，`independent_validation = 0`，无任何生产候选，无自动晋升。**
- 研究执行状态：WP42–WP79 的大多数工作包为 `COMPLETED_VALID`，但这只表示「按预注册矩阵完成、记录和哈希可查」，**不表示假设成立或模型可用**。科研结论维度另有 `hypothesis_status`。
- 最重要的硬结论：降雨量纲/时间积分错误已定位并做诊断性修正，但修正后两站 NSE 反向；单锚点 Q(t) 不可辨识；0/109 实测断面；M0–M4 粗网格阻力闭合没有 holdout 通过；8 景 SAR 全部已用于诊断/选型、不能宣称独立验证；n–Q 后验高度补偿（约 0.999）。
- 目前真正的瓶颈：外部证据缺失（实测雨量、实测断面、流量评级曲线、独立盲事件等），而不是再多跑一些纯合成实验。
- 如果只读 GitHub：先按本文 §1 的链接进入 `plan24-r2`；**不要看默认分支 `master`**，它只到 P24-R1 合并时点。WP71–WP79 的摘要见本文 §6，完整交付也已在该分支。

---

## 1. 可直接访问的 GitHub 入口（2026-12-24 已核验公开可读）

| 用途 | 链接 | 说明 |
|---|---|---|
| 仓库主页 | https://github.com/jiabingxiing/1215LISFLOOD | 公开仓库，无需登录 |
| 研发分支 | https://github.com/jiabingxiing/1215LISFLOOD/tree/plan24-r2 | **看到最新公开研究的地方**（含 WP71–WP79、最新 Handoff、GPU 2/3 规则） |
| 本 Handoff 在线版 | https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/HANDOFF.md | 网页端直接打开阅读，无需本地环境 |
| 最新提交历史 | https://github.com/jiabingxiing/1215LISFLOOD/commits/plan24-r2 | 查看 `plan24-r2` 上最新的提交指针 |
| 最近完整研究快照 | https://github.com/jiabingxiing/1215LISFLOOD/commit/eacff2713980ce4f13c2386343684977b6175df8 | 2026-12-24 交接核验时的公开 HEAD（含 GPU 2/3 规则） |
| 默认分支 | https://github.com/jiabingxiing/1215LISFLOOD/tree/master | 仅到 `a61a244`（P24-R1 合并），**不是最新研究** |

**公开可读的关键报告**（均已核对 HTTP 200）：

- [STATUS.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/STATUS.md)：主状态表，已更新到 WP71–WP79。
- [WP70_CROSS_WP_SYNTHESIS_REPORT.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/WP70_CROSS_WP_SYNTHESIS_REPORT.md)：WP57–WP70 综合裁定，最推荐先读。
- [WP56_PRODUCTION_CANDIDATE_ASSESSMENT.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/WP56_PRODUCTION_CANDIDATE_ASSESSMENT.md)：生产候选准入审查，解释为什么「无生产候选」。
- [PLAN24_R2_COMPLETION_BASED_FINAL_REPORT.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/PLAN24_R2_COMPLETION_BASED_FINAL_REPORT.md)：WP42–WP56 完成制总结。
- [plans/PLAN24_R2.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/plans/PLAN24_R2.md)：项目内执行约束摘要（已同步 GPU 2/3 并行规则）。
- [WP79_CROSS_WP_ADJUDICATION.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/WP79_CROSS_WP_ADJUDICATION.md)：最新一轮 WP71–WP79 综合裁定。
- [P24R2_DECISION_LOG.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/P24R2_DECISION_LOG.md)：决策日志（含 2026-12-24 GPU 规则变更与过程更正）。
- [PLAN24-R2：河槽拓扑水动力验证与土地覆盖驱动的糙率重构.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/PLAN24-R2%EF%BC%9A%E6%B2%B3%E6%A7%BD%E6%8B%93%E6%89%91%E6%B0%B4%E5%8A%A8%E5%8A%9B%E9%AA%8C%E8%AF%81%E4%B8%8E%E5%9C%9F%E5%9C%B0%E8%A6%86%E7%9B%96%E9%A9%B1%E5%8A%A8%E7%9A%84%E7%B3%99%E7%8E%87%E9%87%8D%E6%9E%84.md)：用户输入的 R2 原始计划。

**重要：GitHub 上「看不到」什么**

| 内容 | 是否在公开仓库 | 说明 |
|---|---|---|
| 原始 DEM、IMERG、GF-3、CLCD/Esri、SWOT 等大数据 | 否 | 本机 `/data/xiongjiabing/Datasets`；公开仓库规则禁止把原始/许可不明大文件入库 |
| LISFLOOD-FP 8.3 完整源码与编译产物 | 否 | `.gitignore` 排除；仓库只有补丁 `models/patches/...` 和清单。网页端不能靠克隆仓库重跑求解器 |
| C0 正式输入栅格/状态文件 | 否 | 例如 `dem.asc`、`manning.asc`、`start.wd`、`net_rain.rain`、`model.bci/bdy`、`run.par` 不在公开树中；只留 manifest/eval/hash 证据 |
| 大体积 run 输出 | 大部分否 | 仅少量 manifest、eval 与必要元数据入库 |
| WP71–WP79 最新交付 | **是（已提交/推送）** | 已随本 Handoff 提交到 `plan24-r2`；公开页面可读 |
| 本 Handoff | **是（已提交/推送）** | 在仓库根目录 `HANDOFF.md` |

**本次交接已按 PI 的要求把 WP71–WP79 与 Handoff 推送到 `plan24-r2`。** 推送范围仅限研究交付物与本文件；未改 `master`、未自动合并 PR、未改正式门禁/C0/CUDA。后续任何新的推送仍应获得明确授权，并继续只走研发分支。

**测试状态提醒：** 在 `8ad5a66`（WP57–WP70）上 `tests/plan24_r2/` 曾有 **316 passed, 1 failed**，失败项是 `test_wp56_production_assessment.py` 中硬编码 `HEAD == e9f0685` 的过期断言。WP71 已将其改为稳定保护不变量；本次提交后的全量测试为 **402 passed**。这是测试治理问题，不是水动力算法失败。

---

## 2. 项目是什么（30 秒版）

- 研究目标：用官方 LISFLOOD-FP 8.3 GPU 二维水动力模型，重建明江（宁明县城—宁明站河段）2026 年 7 月洪水的淹没范围、水深、到达/持续时间和站点水位过程，并用独立观测验证。
- 主事件 E2：2026 年 7 月暴雨洪水，仿真窗口 240 h（`config/events.yaml` 中 IMERG 下载窗口为 2026-07-01 至 2026-07-13，含预热；模型时间轴从 2026-07-01 00:00 +08 起算）。
- 影子事件 E1：2026 年 8 月台风“紫檀”洪水，只做 `shadow_only` 诊断；E1 已经用于影子诊断，不再是未暴露独立验证。
- 预留盲事件 E3：`NOT_OPEN`，有 WP54 的 SHA-256 承诺封存记录，但未打开。
- 计算域：1075×1485 格，50 m，EPSG:32648，约 3,990.9 km²；`master` 是 R1 合并提交，R2 研发在 `plan24-r2` 分支。
- 观测与强迫：IMERG Late V07 半小时降雨、ERA5 对照、那堪/宁明/县城等水文站、左江/右江相关站点、GF-3 SAR、SWOT 水位审计、CLCD/Esri 土地覆盖。
- 项目的工作方式：**预注册 → 单因素实验 → 保留负面结果 → SHA-256 血缘 → 正式门禁独立于研究结论**。这也是为什么会有大量 WP、CSV、manifest 和「不自动晋升」的结论。

### 当前 C0 的核心口径

- 正式基线：`runs/E2/50m-s11best-imerg`，简称 C0；复现对照：`runs/plan24_r2/P24R2-C0-E2-BASE`。
- C0 正式输入的 8 个哈希在 `reports/plan24_r2/WP79_FINAL_INVARIANTS.json` 和 `config/experiments/plan24_r2/wp71_protected_invariants.json` 里。关键值：
  - `dem.asc`：`38910793c9fd2a304be49549e1b7f08c9b63284f599bb9e965ad7c52785b7806`
  - `manning.asc`：`0a95625adeb87c456de26621dbb60ddc7014962852a731ba4202833a8b5378fe`
  - `net_rain.rain`：`6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341`
  - `run.par`：`b896fd2ca02741e148ff6c99dac1037e343440f12797db29012870c8d72fb131`
- 生产 CUDA 二进制：`models/lisflood-fp-8.3/build/lisflood`，SHA-256 `e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`。
- 数值稳健性对照二进制：补丁 0001+0002 的 `models/build-plan24r2-acc-AB/lisflood`，SHA-256 `f79f719bdd8451baeacd28b260951edababe1866db4f755308d26023fe003b2b`，只用于 `-FIXAB` 稳健性矩阵，**不覆盖生产二进制**。

---

## 3. 来龙去脉（时间线）

| 阶段 | 时间（2026） | 主要工作 | 结果/裁决 |
|---|---|---|---|
| S0–S11 | 12-15 ~ 12-17 | 建环境、下载/处理 DEM/IMERG/站点、烧槽、边界、C0 构建、首次 S11 率定 | S11 未通过；`E_mass=0.002465`，县城 RMSE≈1.0105 m、峰时 +8.05 h；宁明 RMSE≈1.2348 m、峰时 +1.47 h |
| PLAN22（S11.1） | 12-17 | 结构误差归因、走廊/分段河床/支流/出口等单因素诊断 | 无法同时改善两站；S11 仍 FAIL，S12/E1 锁死 |
| PLAN23 | 12-17 ~ 12-18 | CUDA ACC 质量账本、R02 共享面 limiter、时钟/采样/float32 等根因审计、CPU/GPU/FV1 对照 | 内部逐步账本闭合；外部正式 `E_mass` 仍 FAIL；补丁 AB 产生 `-FIXAB` 轴；FV1 指标恶化，不切换 |
| PLAN24-R1 | 12-19 | HOO 观测算子、GF-3 时空/掩膜、河曲拓扑候选、E1 影子、SWOT 审计；PR #1 被人工合并 | `P24R1_COMPLETE_DIAGNOSTIC_ONLY`；merge commit `a61a244`；S11/S12 不变 |
| PLAN24-R2 原始 WP00–WP12 | 12-19 ~ 12-20 | C0 复现、ACC 内核审计、几何 C2/C2a 对照、土地覆盖糙率 R0–R3、E1 影子复核 | 几何保留 C0；糙率暂不替代 R0；S11 FAIL；S12 LOCKED；E1 shadow |
| R2 新路线图 WP00–WP09 | 12-20 | 分支审计、实验契约、ACC 适用性、几何/观测算子、糙率微基准、上游集水区、宽度分辨率、质量账本 | WP06 二维糙率等效性门禁 `GATE_NOT_PASSED`；不得用调 n 掩盖宽度误差 |
| WP10–WP15 | 12-21 | WP06 失败归因、1272 km² 上游审计、无测站入流集合、河道表示审计、离线闭合、历元质量契约 | 全部 DIAGNOSTIC；east P 不加、不重复计量；1D/SGC 只能 CPU |
| WP16–WP24 | 12-21 | 仓库/资产审计、IMERG 语义传播、贵港 B0/B1 预注册、SAR 算子、区域本体、率定/验证划分、E3 预注册 | 无新独立验证；E3 准备但未打开 |
| WP25–WP31 | 12-21 ~ 12-22 | 工作区 checkpoint、E2 修正雨诊断、贵港 B0/B1 CPU 对照、SAR v2、区域框架 | 修正雨 `E_mass` 0.002465→0.001636；仍 FAIL；B2 仍阻塞 |
| WP32–WP41 | 12-22 | CN/SMA-CN/GA/XAJ/karst 降雨—产流语义、贵港 Q 溯源、SAR 精确时刻、区域层级、模式族泛化 | 0 独立验证；E3 NOT_OPEN；`PARTIAL_PROGRESS_WITH_BLOCKERS` |
| WP42–WP56 | 12-23 | Experiment Completion-Based：完整矩阵、贵港 44 场景、1D–2D、M0–M4、区域参数、泄漏、E3 封装、生产审查 | 全部技术完成；`production_candidate=False`；无独立验证 |
| WP57–WP70 | 12-23 | 第一性原理：事件血缘/指标契约、IMERG 率—深度、产流结构、边界可辨识、SAR 时空、1D–2D、M2 缺陷、M3/M4、n–Q 可辨识、区域迁移、综合 | 14 个 WP 全 `COMPLETED_VALID`；仍无生产候选；**提交 `8ad5a66`** |
| WP71–WP79 | 12-23 | 测试治理修复、产流闭合、边界可辨识、1D–2D 原型、M2/M3/M4 复核、SAR 审计、n–Q–几何、区域外部证据、综合 | 9 个 WP 技术完成；**已提交/推送**（`cecc51c`）；402 tests passed；仍无生产候选 |
| GPU 规则修订与交接同步 | 12-24 | 用户修订 GPU 使用限制为 GPU 2、GPU 3 且可并行；Handoff 同步提交与过程更正 | 文档层已生效并推送；代码调度 helper 未改（详见 §10.6） |

> 更细的逐 WP 状态、证据文件名和数字：先看 `reports/plan24_r2/STATUS.md`（已含 WP71–79），再看本文件 §6 和 `reports/plan24_r2/WP79_CROSS_WP_ADJUDICATION.md`。

---

## 4. 当前正式状态（唯一权威口径）

### 4.1 门禁

| 门禁 | 状态 | 含义 |
|---|---|---|
| S11 | **FAIL** | 正式质量门未通过；`E_mass=0.002465 > 1e-3`，且站点 RMSE/峰时也未达门限 |
| S12 | **LOCKED** | 未解锁第二轮正式率定/验证 |
| E1 | **shadow_only** | 2026-08 事件只作影子诊断，不允许作为独立盲测；`allow_e1_execution=false` |
| E3 | **NOT_OPEN** | 独立盲验证预留事件，承诺哈希已封存但未打开；`e3_open=false`、`allow_e3_execution=false` |
| WP06 | **GATE_NOT_PASSED** | 二维等效糙率微基准未通过；不得用未验证闭合替换正式糙率 |
| `independent_validation` | **0** | 全项目没有一条通过角色审计的独立验证 |
| `production_candidate` | **False** | 8 项生产准入轴全部未获通过；不自动晋升 |

### 4.2 预注册门限（不要改）

| 类别 | 指标 | 门限 |
|---|---|---|
| 水量 | `E_mass` | ≤ 1e-3 |
| 水位 | `NSE_rise` | ≥ 0.70 |
| 水位 | `RMSE_rise` | ≤ 0.30 m |
| 水位 | 峰现时差 `|t_peak_sim − t_peak_obs|` | ≤ 3 h |
| 数值 | NaN / 负水深 | 0 / 0 |
| 范围 | CSI/POD/FAR/F1/面积比 | 全部如实报告；不设单一通过线 |
| 边界 | 进出口体积 | 逐项核对、可解释 |

### 4.3 C0 正式指标

| 站点 | `NSE_rise` | `RMSE_rise` | 峰时差（sim−obs） |
|---|---:|---:|---:|
| 80704100 宁明县城 | 0.8700 | 1.0105 m | +8.05 h |
| 80704000 宁明站 | 0.8755 | 1.2348 m | +1.47 h |

C0 的 `E_mass=0.002465`。**注意**：NSE 已超过 0.70 门限，但 RMSE 和县城峰时严重超限，且质量门未过，所以 S11 整体仍 FAIL。

### 4.4 质量账本的关键事实

- 内部逐步账本（审计版）是闭合的：`ΣR_step ≈ 3,842 m³`（内部 `E_mass≈1.9e-6`）。
- 外部正式账本 `E_mass=0.002465` 的缺口（约 −4.92 Mm³）已被分解为：时钟漂移 `solver.t` float32 累积（0.443%，约 −2.16 Mm³）、采样/定义差（约 −3.05 Mm³）、dry-check/clip 等更新（约 +0.29 Mm³）等项；**外部账本口径与内部账本口径不是同一件事**。正式门禁仍以外部门禁为准。
- 官方 `scripts/12_evaluate.py` 对亚小时 knot 的 row-sum 可能把 mm/h 当 mm 累加；WP44/WP72 给出过极端示例：官方 0.307597 vs 率积分 0.001847（约 166.5 倍）。这是**评分/积分口径问题，不是已经改过的历史结果**；`12_evaluate.py` 与 `src/lfp/metrics.py` 均未修改。
- 这些问题足以支持「质量门口径需要独立预注册审查」，但**不能**据此宣布 S11 PASS。

---

## 5. 结果地图：证明了什么、没有证明什么

| 主题 | 当前最稳妥的结论 | 证据/角色 | 明确不要声称 |
|---|---|---|---|
| IMERG 降雨语义 | 原始 `precipitation` 是 mm/hr 速率；旧 C0 处理存在约 2× 双计。修正后 E2 gross 约 116.95 mm，CN65 net 约 35.46 mm | OBSERVED + REPRODUCED + DIAGNOSTIC；WP17/WP33/WP58 | 不声称修正雨已验证为真值；不覆盖历史 C0 |
| 修正雨后的模型响应 | `E_mass` 0.002465→0.001636（仍 FAIL）；NSE 80704100 提升、80704000 下降；两站反向 | WP34/WP44；DIAGNOSTIC | 不能只报改善站点；不能把两站反向当作「噪声」 |
| 产流结构 | CN event / SMA-CN / MCN-TVR / Green-Ampt / XAJ / karst 无普适最优；部分分支质量闭合 FAIL | WP59/WP72；SYNTHETIC_REFERENCE | 不能按单一事件 NSE 选「通用产流模型」 |
| 边界可辨识性 | 单锚点 Q(230)=10500 m³/s 不能唯一确定完整 Q(t)；6 条曲线水量相差 2.13 倍、峰值/峰时/退水显著不同；贵港 44 条同二进制响应面对应不同峰时 | WP61/WP73/WP77；CONDITIONAL_DIAGNOSTIC | 不能把某一条曲线称为真实边界；不能称单锚点已识别 |
| 参数可辨识性 | n–Q 强补偿；单 h 观测 Jacobian 秩 1、条件数无穷；联合 3 观测后仍相关约 0.96；5 参复合块 rank 2/5 | WP53/WP68/WP77；SYNTHETIC/CONDITIONAL | 不能同时自由率定 n 与 Q 后宣称唯一解 |
| 河槽几何 | C0 几何保留；C2a 95 格抬升在 E2 上指标变化 ≤0.002、落在数值包络附近，无法归因；C2 的改善/恶化同源于聚合规则 | WP04/WP05/WP05R 等；DIAGNOSTIC | 不能称 C2/C2a 已改善模型；不能把「几何」当河床真值 |
| 土地覆盖糙率 | CLCD/Esri 可构建 R1/R2/R3，但 R1/R2/R3 存在站点间/峰时权衡；R0 暂保留；二维等效性 WP06 门禁未过 | P24R2-08~11、WP06；DIAGNOSTIC | 不能把土地覆盖 n 当率定结果；不能因 R1 某个指标好就替换 R0 |
| 河宽/断面 | 109 断面 0 实测；22.2% 断面 <3 格；50 m 与 12.5 m 断面 K 的中位差约 9.5% | WP03/WP08/WP13/WP74；OBSERVED/DIAGNOSTIC | 不能称真实断面已识别；不能用调 n 掩盖宽度误差 |
| 1D–2D / 河道表示 | SGC/1D 通道在 CUDA 实现中不可用（CPU-only）；局部原型接口守恒到 ~1e-10 m³，收敛阶 1.59/2.06 | WP13/WP39/WP49/WP63/WP74；SYNTHETIC_REFERENCE | 不能称真实 1D–2D 耦合已验证；0 实测断面 |
| M0–M4 阻力闭合 | M2 的代码缩放/非对角缺陷已定位，`M2_FIXED` 解析全过；但 9 方法 × 8 族矩阵 holdout 仅 1/18 通过，无方法 2/2 | WP14/WP50/WP64/WP65/WP66/WP67/WP75；SYNTHETIC_REFERENCE | 不能把 M2 的「实现修复」当作理论成立；不能部署到 CUDA |
| 贵港边界/SAR | 10500 m³/s 仅公开公报转引，无评级曲线、无原始测验；SAR 8 景全部已用于诊断/选型，只能 `CONDITIONAL_DIAGNOSTIC`；NoData 不算 TN | WP16/WP18/WP27/WP37/WP47/WP62/WP76；CONDITIONAL | 不能称贵港为独立验证；不能按最大 CSI 选帧；不能把未观测像元当干地 |
| 区域参数化 | 7 层本体、合成部分池化有存在性证据；真实区域 β **0 个被拟合**；区域特征中土壤/岩性/喀斯特、排水、潮汐大量 MISSING | WP31/WP38/WP51/WP69/WP78；SYNTHETIC/DESIGN | 不能把合成迁移结果当真实区域可迁移；不能违背「无数据不拟合 β」 |
| 生产准入 | 8 项生产轴全未通过；无生产候选；正式门禁与 C0/CUDA/评分器未改 | WP56；AUDIT | 不能把 `COMPLETED_VALID` 当生产许可 |

### 5.1 关键负面结果（必读）

`reports/plan24_r2/WP79_NEGATIVE_RESULTS.csv` 共 18 条（N71-01 至 N78-01），重点包括：

- 单锚点边界不可辨识（`N73-01`）；
- 5 参复合 Jacobian rank 2/5（`N73-02`）；
- 0/109 实测断面（`N74-01`）；
- holdout 仅 1/18，无方法 2/2（`N75-01`）；
- M2 修复≠形式成立（`N75-02`）；
- SAR 8/8 均 used_for_selection（`N76-01`）；
- n–Q 补偿（`N77-01`）；
- 0 个真实区域 β 拟合（`N78-01`）；
- 官方评分器亚小时 knot 口径与率积分相差 166.5 倍（`N72-03`）。

### 5.2 上游 1270 km² 的口径提醒

- WP07 曾把「明江上游约 1270 km² 无实测站」作为主要未解决不确定性；WP11 进一步核查后认为该区域经**在妙→那堪 QVAR**间接进入 C0，**不新增 east P、不重复计量**。
- 但 WP78 的 EV11 仍把「上游 1270 km² 逐时 Q 观测」列为外部证据缺口。
- 这两个表述并不必然矛盾（一个是「当前 QVAR 已覆盖」，另一个是「缺少高质量、可分割的逐时观测」），但接手时**应先与 PI 确认口径**，不要自行新增 east P 或修改边界。

---

## 6. WP71–WP79：最新一轮（已完成并推送）

> 本轮生成时间：2026-12-23 UTC；计划文件：`PLAN24_R2_WP71_WP79_next_research_cycle.md`。  
> 状态：9 个工作包全部技术完成；本次交接时全量测试 **402 passed**；WP71–WP79 交付物和本 Handoff 已提交到 `plan24-r2` 并推送。

| WP | 核心内容 | 关键结果 | 证据等级/限制 |
|---|---|---|---|
| WP71 | 测试治理修复 | 删除过期 `HEAD == e9f0685` 断言，改为稳定保护不变量（master、祖先链、C0 八哈希、CUDA 二进制、评分器、门禁、受保护路径 diff）；7 个正反模拟全对；修复后全量测试恢复 | DIAGNOSTIC；不是算法修复 |
| WP72 | 降雨—净雨—产流物理闭合 | 185 行矩阵（35 场景×6 分支，11 类场景）；closure PASS 154/185、FAIL 31；无普适结构；官方 vs 物理时间积分 166.5× | SYNTHETIC_REFERENCE；`NOT_SUPPORTED` |
| WP73 | 多锚点边界与 n–Q 可辨识性 | 6 条同锚 Q(t)：volume 2.13×、peak 10500–15000、t_peak 205–250 h；SVD cond 9.54/11.38/inf；5 参复合 rank 2/5；所有情景均条件诊断 | CONDITIONAL_DIAGNOSTIC；单锚不可辨识 |
| WP74 | 1D–2D 局部原型 | 18 格（SUBGRID/TRANSITIONAL/SUPERGRID × 6 场景）；max interface mismatch 4.63e-10 m³；三本账 max closure_rel 2.28e-10；收敛阶 1.59/2.06；0/109 实测断面 | SYNTHETIC_REFERENCE；只证数值/结构可行性 |
| WP75 | M2_FIXED / M3 / M4 全复核 | 72 格；holdout 1/18（仅 M4_MULTICHANNEL 的 MOSAIC）；无方法 2/2；泄漏检查 PASS；提出下一可证伪假设 H-WP75-1 | SYNTHETIC_REFERENCE；`NOT_SUPPORTED` |
| WP76 | SAR 观测算子审计 | 8/8 场景合同；NoData 不算 TN；按成像时刻固定取帧而非 CSI 最大帧；所有 8 景均 used_for_selection；主景 GG0912 CSI 0.0475、FAR 0.9519 | CONDITIONAL_DIAGNOSTIC；`E3 NOT_OPEN` |
| WP77 | n–Q–几何可辨识性与多目标 | 6 个物理组/21 个参数；单 h 观测秩 1、post_corr 0.9994；联合 3 obs 条件数 19.17（WP53 11.38）；Pareto E2 18/51；两站反向 38/48（r=−0.797） | CONDITIONAL_DIAGNOSTIC；不可唯一率定 |
| WP78 | 区域化与外部证据获取计划 | 10 行区域分型/9 类；12 项外部证据优先级；114 行区域特征库；28 行参数本体；0 真实 β 拟合；外部证据 BLOCKED | DIAGNOSTIC；`UNDERDETERMINED` |
| WP79 | 跨 WP 综合裁定 | 7 个必答问题；证据矩阵；负面清单；外部阻塞 B01–B10；下一假设；约 122 文件 SHA-256 索引；`WP79_FINAL_STATUS.json`、`WP79_FINAL_INVARIANTS.json` | SYNTHESIS；无生产候选 |

### 6.1 WP71–WP79 的最终一句话

**技术完成，不是科学成功。** 所有可执行的矩阵（含负面结果、无效参考、模型形式不足、不确定性）都跑完并留档；`independent_validation=0`、`production_candidate=False`、无自动晋升。剩余的主要是外部证据缺口。

### 6.2 下一可证伪假设 H-WP75-1

- 来源：`reports/plan24_r2/WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md`。
- 假设：当前局部闭合缺少**子网格连通性/瓶颈信息**；用 5 m 细网格 n 场建立子格图、求每粗面的 max-flow min-cut `C_face`，再令 `n_eff,face = n_scale / C_face`；无额外可调超参数。
- 预注册检验：同一 19 场景、同一 family split（holdout = SERIES_STRIPE + CHECKERBOARD）；同时通过 P1–P4，且 holdout WSE RMSE 中位下降 ≥30%。
- 现状：`PROPOSED_NOT_TESTED`。**尚未执行**。

---

## 7. 当前真正的科学瓶颈与外部阻塞

`reports/plan24_r2/WP79_EXTERNAL_BLOCKERS.csv` 的 B01–B10：

| 编号 | 缺什么 | 为什么会卡住 |
|---|---|---|
| B01 | E2 2026-07 实测雨量计档案 | 当前只有 IMERG/ERA5 再分析；无法独立检验面雨量、CN/土壤参数 |
| B02 | 实测河道断面（0/109） | 全部是遥感宽度 + DEM 推河床；无法识别 A/P/R/K/V 和 1D–2D 真实参数 |
| B03 | 贵港 10500 m³/s 来源/评级曲线 | 单锚点来自公开公报，缺原始测验；B2 无法解锁 |
| B04 | 贵港 G7 垂直基准 | 水位绝对高程不可比；只能报告相对变化 |
| B05 | 实测土壤/岩性/喀斯特 | 产流参数与区域分型缺真实约束 |
| B06 | E3 独立盲事件 | 治理未开；需人工审批 + 承诺哈希离线保存 |
| B07 | 久隆排水/涵洞/潮位 | 城市感潮河段无法正确参数化 |
| B08 | SAR 独立验证样本 | 8 景都已参与诊断/选型，0 保留 |
| B09 | 多锚点 Q(t) 实测/评级曲线区间 | 单锚不能识别 Q(t)；多锚是基本解锁条件 |
| B10 | 实测 Manning n / 河床实测高程 | 无法把 n–Q–几何补偿拆开 |

**优先级（WP78 的 EV01–EV06）**：E2 雨量计 → 实测流量/评级曲线 → RTK/ADCP 断面 → 贵港河道中心线/控制结构 → 久隆排水/潮位 → 独立盲事件与同日 SAR。  
**结论：** 在没有这些外部数据之前，继续增加纯合成实验的边际科学价值正在下降；更有价值的是让 PI 决定是否投入资料获取，或用 H-WP75-1 做一次干净的结构证伪。

---

## 8. 供你与 PI 讨论的 8 个问题

1. **下一步优先级？** A) 把 WP71–WP79 提交并公开审阅；B) 执行 H-WP75-1（合成、可证伪）；C) 外部数据获取（B01/B02/B03）；D) 准备 E3 治理审批；E) 先做质量账本/评分口径的独立预注册审查。请 PI 给排序。
2. **S11 的长期态度？** 是把 S11 FAIL 作为永久正式边界、只在诊断层继续研究；还是希望设计一套新的、预注册的质量核算协议（不得改动历史 S11 结果），以解决外部账本与内部账本口径差？
3. **E3 是否考虑打开？** 若打开，需要谁审批、承诺哈希如何保管、何时冻结模型版本？在 E3 打开前，任何使用 E1 或 8 景 SAR 的结果都不能称为独立验证。
4. **贵港/久隆是否继续？** 目前贵港 B2 阻塞、久隆排水/潮位缺失；是继续做响应面诊断，还是等外部资料？
5. **H-WP75-1 是否值得跑？** 它能在没有新外业数据的情况下满足「可证伪」，但仍是合成小域；如果目标是真实 E2，收益有限，但能回答「局部闭合是否结构上足够」。
6. **1272 km² 上游口径如何固定？** 当前 WP11 认为那堪 QVAR 已间接携带、不新增 east P；WP78 仍列上游观测缺口。建议 PI 确认最终口径后再动边界。
7. **是否接受“只交付参数范围/预测区间”？** 现有观测下不存在唯一可识别率定解；若 PI 需要的是业务化预测，可能必须换目标（例如洪水范围概率、数据同化）而不是追求唯一参数。
8. **WP71–WP79 + Handoff 已推送到 `plan24-r2`；是否要再开 PR 到 `master`？** 推送研发分支不等于合并。当前不建议整分支合入 `master`（详见 `BRANCH_AUDIT.md` 的 A/B/C 分类与许可风险）；是否需要整理一个只含代码/测试/文档的工程 PR，请 PI 决定。

### 推荐的研究讨论切入点

- **科学层：** 「在 0/109 实测断面、单锚边界、无独立验证的现实下，什么才是可辩护的结论？」——可以讨论从“确定性率定”转向“条件诊断 + 预测区间 + 观测价值（value of information）”。
- **方法层：** 「局部闭合是否在结构上缺了连通性信息？」——H-WP75-1 是当前最干净的可证伪假设。
- **数据层：** 「哪一项外部资料解锁的假设最多？」——雨量计/多锚 Q/实测断面三者的价值可用 WP68/WP78 的证据优先级表讨论。
- **治理层：** 「如何让研究完成制与生产门禁互不污染？」——现有 `RESEARCH_COMPLETION_POLICY.md` 已给出框架，可以讨论 E3 的审批与承诺保存。
- **复现层：** 「公开仓库缺少哪些数据/二进制，网页端能做什么、不能做什么？」——适合先确认可访问范围和权限。

---

## 9. 接手边界：必须遵守的治理规则

### 9.1 硬红线

1. **不改** S11/S12/E1/E3 门限、状态或锁；不修改 `config/plan22.yaml`、`config/plan23.yaml`、`config/events.yaml`等正式配置。
2. **不改** 正式 C0/E2 输入、`runs/E2/50m-s11best-imerg`、正式 CUDA 源码与二进制、`scripts/12_evaluate.py`、`src/lfp/metrics.py`。
3. **不执行** E3；不通过 E1 或已有 SAR 宣称独立验证。
4. **不自动** `git reset/clean/stash/commit/push/merge`；不直接改 `master`；不自动合并 PR。
5. **不覆盖** 历史 run 和报告；新候选必须写独立版本目录。
6. **不为了改善指标** 改门限、移动测站、切换时区/采样、改变观测算子、把 `Qx/Qy` 当河道流量。
7. **不把** `COMPLETED_VALID`、`E_mass` 变小、NSE 改善、CSI 提高直接解释为「模型已验证」或「生产可用」。
8. **不把** NoData/阴影/城市 layover 当作干地；不按 CSI 最大帧选 SAR 时刻；不将 GF-3 date-only 当作精确过境时刻。
9. **不跨二进制** 做单因素精度对照；求解器身份不同必须标 `BLOCKED_SOLVER_IDENTITY` 或明确降级为相对诊断。
10. **未经许可不推送** 含许可不明的 CLCD/Esri/派生栅格、原始 SAR、DEM 或凭据到公共 GitHub。

### 9.2 三个容易混的概念

| 概念 | 粒度 | 例 |
|---|---|---|
| `completion_status` | 研究任务是否按预注册完成 | `COMPLETED_VALID`、`COMPLETED_REFERENCE_INVALID`、`BLOCKED_*` |
| `hypothesis_status` | 证据是否支持科学命题 | `SUPPORTED_WITHIN_TESTED_DOMAIN`、`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`、`UNDERDETERMINED` |
| `production_status` | 是否进入生产候选 | `NOT_CANDIDATE`（当前全部）；需人工生产审查，绝不会自动生成 |

### 9.3 证据标签

`OBSERVED` / `REPRODUCED` / `DIAGNOSTIC` / `INFERRED` / `UNKNOWN`；新工作包还使用 `evidence_role`（如 `SYNTHETIC_REFERENCE`、`CONDITIONAL_DIAGNOSTIC`）。讨论时请让每个结论都能落回一个标签和一个文件/哈希。

### 9.4 项目工作风格（从文档中观察到）

- 优先要**可复核证据**：输入哈希、二进制哈希、命令、退出码、日志、manifest、逐项数字。
- 允许负面结果，但要求**解释失败原因、最小复现和替代路径**；不得因指标差而停掉所有独立任务。
- 对「未被证明」保持明确措辞，禁止把诊断当验证。
- 用户常以「继续/完整执行」要求把所有可执行任务做完；这不等于授权改门禁或自动推送。
- 接手后先复述理解、给出选项和代价，再动手；不要一上来启动重型 GPU 任务。

---

## 10. 环境、复现与当前工作区

### 10.1 本机环境（交接时）

- 工程根：`/data/xiongjiabing/Projects/1215LISFLOOD`
- 数据根（只读）：`/data/xiongjiabing/Datasets`
- 参考旧工程（只读）：`/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟`
- Python：3.12.3；虚拟环境 `.venv`；numpy 2.5.5、pandas 3.1.2、scipy 1.18.1。
- GPU：4× NVIDIA RTX PRO 5000 72GB；项目使用 GPU 2、GPU 3，并允许同时使用这两张卡并行运行任务；GPU 0/1 经常被其他任务占用，不得触碰。启动前仍用 `nvidia-smi` 记录设备状态，不终止他人进程。规则细节见 §10.6。
- Git 身份是 `dsh-agent` 的本地配置；不要因此擅自改身份或代签提交。
- 工作区应保持干净；`.workbuddy/` 是本地外部工具目录，不入库。

### 10.2 当前测试命令与结果

```bash
cd /data/xiongjiabing/Projects/1215LISFLOOD
PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python -m pytest tests/plan24_r2/ -q
# 2026-12-24 本地实测：402 passed
```

- `8ad5a66` 时期的 1 个失败是过期 HEAD 断言；WP71 已修复，当前全量 402 passed。
- 测试日志 `logs/wp79_full_pytest.log` 仍被 `.gitignore` 的 `logs/` 排除，但 manifest 引用了它；如果公开/复现时找不到日志，可用上面的命令重跑。不要删除或伪造日志。

### 10.3 验证正式不变量

```bash
PYTHONPATH=src .venv/bin/python - <<'PY'
from lfp.plan24_r2.governance_invariants import check_current_repo
r = check_current_repo()
print(r["ok"], r["violations"])
PY
```

- 该检查会验证 master 基线、祖先链、C0 八哈希、CUDA 二进制、官方评分器、门禁状态、受保护路径无 diff。
- 不要把它当作允许修改的理由。它是保护机制，不是执行入口。

### 10.4 常用脚本入口

- 求解器运行：`scripts/11_run.py`；评分：`scripts/12_evaluate.py`；建例：`scripts/09_case.py`；预热：`scripts/09b_spinup.py`。
- 具体历史 run 的复现命令请以各 run 的 `run_manifest.json`、`command` 字段和报告为准，不要凭猜测重跑。
- 网页端如果没有本机数据/求解器，**不要尝试**执行上述脚本；可以读代码和报告、提设计、检查文档逻辑。
- `run_id`/目录必须唯一，禁止覆盖已有 run；GPU 任务必须记录 PID、stdout/stderr、输入与二进制 SHA-256、returncode、wall time，并追踪到终态。

### 10.5 影响网页端可执行性的关键限制

- 公开仓库不含 LISFLOOD-FP 源码/二进制、原始栅格、运行输入；仅凭 GitHub 无法复现完整水动力实验。
- 网页端可以做：读报告/CSV/Markdown、审阅代码与测试、验证哈希/路径一致性、设计假设与实验矩阵、提出数据需求、检查文档口径。
- 网页端不能做（除非 PI 另传数据/环境）：跑 CUDA 求解器、打开本地 `runs/`、调用本地数据、读取 `.workbuddy/` 或本机日志。

---

### 10.6 GPU 使用规则（2026-12-24 用户修订）

- 项目使用 **GPU 2、GPU 3**；允许**同时使用这两张卡**并行运行任务。
- **GPU 0/1 不使用**（经常被其他任务占用，不得触碰或终止其进程）。
- 启动前用 `nvidia-smi` 记录设备状态即可；不再要求「只挑显存/利用率空闲卡」或「单次只跑一个重型任务」。
- 仍必须：每个 run 唯一目录、完整命令/退出码/输入与二进制哈希/日志/终态记录；追踪后台任务至终态；不覆盖正式输入或历史 run；不改 S11/S12/E1/E3 门禁。
- 历史计划（`PLAN22_S11_1.md`、`PLAN23.md`、`PLAN_24_R1.md`）中的「单卡串行/禁止并行大型 GPU 任务」是当时规则，已被本条取代；引用时以本条为准。
- **当前代码尚未改造（关键执行陷阱）：** `pick_idle_gpu()` 仍按「显存 ≤ 2000 MiB 且利用率 ≤ 10%」挑选 GPU 2/3 中的**单张**卡（遇到不空闲直接抛错，不排队、不杀进程）；源码 docstring 也仍保留旧的「串行/空闲设备」表述（为保护历史哈希血缘未改）。`common.run_solver` 默认 `gpu=2`，`pipeline.run_case` 在 `gpu=None` 时调 `pick_idle_gpu()`。
- **并行执行的正确做法：** 并行跑独立任务时必须为每个任务**显式指定不同设备**（`--gpu 2` 与 `--gpu 3`，或 `CUDA_VISIBLE_DEVICES=2` / `3`），或使用已有的带锁池（WP44 `24r2_wp44_45_46_forcing_ensemble.py` 中的 `GPU2Pool` 只跑 GPU 2/3、有锁避免撞卡）。**不要在未指定 GPU 的情况下同时启动多个脚本**，否则它们可能竞态选中同一张卡。
- **快照保护约束（接手易踩坑）：** 测试 `test_wp16_wp24_governance.py::test_10_wp17_old_new_reproducible_no_overwrite` 要求 `git status --porcelain` 中非 `??` 的已跟踪修改必须属于白名单（`STATUS.md`、`P24R2_DECISION_LOG.md`、`test_wp56_production_assessment.py`、`test_wp16_wp24_governance.py`）。因此**修改其他已跟踪文件后若不提交，全量测试会出现 1 failed**；提交后工作树干净即恢复全绿。这不是科学算法失败。
- **未改的文件：** `PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md` 保持原文（其中没有 GPU 2/3 或串行条款，本次不冲突）；该文件受 WP25 checkpoint 快照哈希约束。若将来要把新规则写入协议，应走单独、可追溯的版本化变更，不要静默改写这个快照文件。
- 该修订只涉及资源调度说明，不改变正式结论、门禁、C0、CUDA 或评分器。

## 11. 文件地图与阅读顺序

### 11.1 最先读的 8 个文件

1. 本文件（`HANDOFF.md`）。
2. [STATUS.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/STATUS.md)（含 WP71–79）。
3. [WP70_CROSS_WP_SYNTHESIS_REPORT.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/WP70_CROSS_WP_SYNTHESIS_REPORT.md)。
4. [WP56_PRODUCTION_CANDIDATE_ASSESSMENT.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/WP56_PRODUCTION_CANDIDATE_ASSESSMENT.md)。
5. [WP79_CROSS_WP_ADJUDICATION.md](https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/reports/plan24_r2/WP79_CROSS_WP_ADJUDICATION.md)。
6. `reports/plan24_r2/WP79_EXTERNAL_BLOCKERS.csv`、`WP79_NEGATIVE_RESULTS.csv`、`WP79_NEXT_HYPOTHESES.csv`。
7. `reports/plan24_r2/WP75_NEXT_FALSIFIABLE_HYPOTHESIS.md`。
8. `RESEARCH_COMPLETION_POLICY.md`（公开）。

如果时间有限，只读 1、2、3、6 就足够开始和 PI 讨论；如果要做技术判断，再读 4、5、7、8。

### 11.2 目录/文件说明

| 路径 | 内容 | 建议 |
|---|---|---|
| `PLAN.md` | 原始 S0–S11 总计划、门限、数据与环境事实 | 理解项目起点和数据事实 |
| `PLAN22_S11_1.md`、`PLAN23.md` | S11 失败后的结构诊断与质量审计 | 理解为什么质量门至今未过 |
| `PLAN_24_R1.md` | HOO / GF-3 / 河曲拓扑计划 | 理解观测算子与几何来源 |
| `PLAN24-R2：河槽拓扑水动力验证与土地覆盖驱动的糙率重构.md` | 用户输入的 R2 计划 | R2 的任务/红线 |
| `PLAN24_R2_*`（多个） | 各轮路线图、执行控制协议、综合计划、完成报告 | 按阶段阅读，注意日期 |
| `plans/PLAN24_R2.md` | 执行约束摘要 | 快速查门禁/编号/运行规则 |
| `reports/plan24_r2/STATUS.md` | 主状态表 | 入口 |
| `reports/plan24_r2/P24R2_DECISION_LOG.md` | append-only 决策日志，含过程更正 | 理解「为什么这么做」和已撤回的推断 |
| `reports/plan24_r2/WP*_*.md/.csv/.json` | 各 WP 报告/矩阵/manifest 证据 | 按主题查 |
| `reports/plan24_r2/WP79_*` | 最新综合、负面、阻塞、下一假设、SHA 索引 | 最新入口 |
| `config/experiments/plan24_r2/` | 矩阵、契约 schema、预注册配置、受保护不变量 | 查实验设计/阈值 |
| `manifests/plan24_r2/` | 各 WP manifest（状态/哈希/证据角色） | 查证据完整性 |
| `src/lfp/` | Python 模型构建、评估、观测算子、闭合原型 | 读实现；注意 CUDA 路径不在其中 |
| `src/lfp/plan24_r2/` | R2 专用模块（completion、governance、forcing、runoff、m2_fixed 等） | 代码入口 |
| `scripts/`、`scripts/plan24_r2/` | 顶层流程与 R2 工作包脚本 | 复现命令参考 |
| `tests/plan24_r2/` | R2 测试套件（402 项） | 回归与治理 |
| `runs/` | 本机 run 输入/输出/manifest；体量很大（约 1.8T） | 仅本地；不要清理/覆盖 |
| `data/`、`data_catalog/` | 原始/派生数据与目录 | 仅本地；许可和体积限制 |
| `models/` | 求解器子树/构建/补丁；源码与二进制被 gitignore | 公开仓库只有补丁和清单 |
| `.workbuddy/` | 外部工具记忆文件，不应入库 | 忽略 |

### 11.3 各主题的"第一站"文件

- 初始状态/门限：`PLAN.md` + `reports/plan22/P22_10_S11_gate.json` + `reports/plan24_r2/STATUS.md`。
- 为什么 S11 没通过：`reports/plan23/P23_10_final_adjudication.md`。
- 为什么无生产候选：`reports/plan24_r2/WP56_PRODUCTION_CANDIDATE_ASSESSMENT.md`。
- 降雨语义/量纲：`reports/plan24_r2/WP17_IMERG_SEMANTICS_PROPAGATION_AUDIT.md`、WP33、WP58。
- 边界不可辨识：WP61、WP73、WP77。
- 1D–2D：WP74、WP63、WP49。
- 阻力闭合：WP75、WP64、WP67（及 WP06）。
- SAR：WP76、WP62、WP37、WP48。
- 区域化：WP69、WP78、WP51。
- 最新综合：WP79。
- E3 与盲验证：WP54、`manifests/plan24_r2/e3_sealed_commitment_record.json`。

---

## 12. 接管后头 30 分钟 checklist

- [ ] 打开 `plan24-r2`，确认已包含 WP71–WP79 与 `HANDOFF.md` 的最新提交；不要看 `master` 当最新。
- [ ] 读本文件 §0–§6；读 `STATUS.md`、WP70、WP56。
- [ ] 熟悉三条主线：**降雨/产流 → 边界/河道 → 2D/闭合/观测算子**。
- [ ] 记住「`COMPLETED_VALID` ≠ 假设成立」；所有结论看 `hypothesis_status` 和 `evidence_role`。
- [ ] 明确当前四道硬状态：S11 FAIL / S12 LOCKED / E1 shadow / E3 NOT_OPEN。
- [ ] 判断你能访问的是「仅 GitHub」还是「本地目录 + GitHub」；据此选择能否跑测试、看原始数据。
- [ ] 确认你看到的是 `plan24-r2` 上包含 WP71–WP79 与 `HANDOFF.md` 的最新提交，而不是 `master`。
- [ ] 与 PI 讨论前，先准备 3 个问题：下一步优先级、哪些外部资料可获取、E3 是否保持关闭。
- [ ] 在未获授权前：不跑 GPU、不 commit/push、不改 C0/门禁、不删除/覆盖任何文件。
- [ ] 如果只做讨论：给出你的理解 + 证据路径 + 2–3 个可选方向及代价，不要只给「可以继续优化」这类空话。

---

## 13. 可直接投喂给网页端 Agent 的开场词

下面这段可以复制给接管 Agent：

> 你接手的是 `1215LISFLOOD` 的 PLAN24-R2 洪水水动力研究。请先读：
>
> 1. GitHub 仓库：https://github.com/jiabingxiing/1215LISFLOOD  
> 2. 分支：https://github.com/jiabingxiing/1215LISFLOOD/tree/plan24-r2  
> 3. 本交接文档在线版：https://github.com/jiabingxiing/1215LISFLOOD/blob/plan24-r2/HANDOFF.md （分支最新提交历史：https://github.com/jiabingxiing/1215LISFLOOD/commits/plan24-r2 ）  
> 4. 必读：`HANDOFF.md`、`reports/plan24_r2/STATUS.md`、`reports/plan24_r2/WP79_CROSS_WP_ADJUDICATION.md`、`reports/plan24_r2/WP70_CROSS_WP_SYNTHESIS_REPORT.md`、`reports/plan24_r2/WP56_PRODUCTION_CANDIDATE_ASSESSMENT.md`、`RESEARCH_COMPLETION_POLICY.md`。
>
> 当前硬状态：S11 FAIL（E_mass 0.002465）、S12 LOCKED、E1 shadow_only、E3 NOT_OPEN、WP06 GATE_NOT_PASSED；production_candidate=False、independent_validation=0。WP71–WP79 和 `HANDOFF.md` 已推送到 `plan24-r2`，可直接读取；`master` 落后，不要把它当最新。
>
> 你的定位是研究搭档而不是自动执行器：先复述你对项目来龙去脉的理解，列出 3 个关键未解问题（边界单锚不可辨识、0/109 实测断面、M0–M4 holdout 未过/独立验证为 0），再向 PI 提出 2–3 个可选下一步及代价；不要自动跑模型、改门禁、改 C0 或 commit/push/merge。除非 PI 明确授权，否则不打开 E3、不使用 E1 或现有 SAR 宣称独立验证。若涉及 GPU，规则已改为使用 GPU 2、3 且可同时并行，但代码 helper 尚未改造，须显式分卡。
>
> 读完后再进入讨论；需要运行求解器或查看原始栅格时，请 PI 提供本地目录或授权。

---

## 14. 术语表

| 术语 | 含义 |
|---|---|
| E2 | 2026 年 7 月明江洪水，正式研究/率定事件（主案例） |
| E1 | 2026 年 8 月台风“紫檀”洪水，已做影子诊断，不是独立验证 |
| E3 | 预留的独立盲验证事件，`NOT_OPEN` |
| C0 | 冻结基线：`runs/E2/50m-s11best-imerg`；1075×1485 @50 m，240 h |
| C2 / C2a | R1/R2 河曲几何候选；C2a 为由 C0 同构建器派生的单因素走廊几何（95 格变化） |
| R0–R3 | 糙率场景：R0 为基准；R1/R2/R3 为 CLCD/Esri/融合的土地覆盖派生 n 场；均未正式替换 R0 |
| S11 / S12 | 正式质量门 / 正式的第二轮阶段门；当前 FAIL / LOCKED |
| HOO | Hydrological Observation Operator，站点—断面—模型提取位置的水文观测算子 |
| WP06 | 二维等效糙率微基准工作包，门禁 `GATE_NOT_PASSED` |
| FIXAB | 应用 R02 dry-check/limiter 补丁后的数值稳健性二进制轴，不是物理因子 |
| M0–M4 | 粗网格阻力闭合方法族：标量 / 对角张量 / 旋转张量 / 面导通 / 多通道图 |
| H-WP75-1 | 下一可证伪假设：连通性感知 face conductance（min-cut） |
| `COMPLETED_VALID` | 工作包按预注册完成且记录有效，不代表假设成立 |
| `DIAGNOSTIC_ONLY` | 仅诊断用途，不转写为正式通过 |
| `CONDITIONAL_DIAGNOSTIC` | 条件诊断；受观测/模型/选型暴露限制，不是独立验证 |
| `SYNTHETIC_REFERENCE` | 合成参考/小域实验，不能直接外推到真实事件 |
| `BLOCKED_EXTERNAL_EVIDENCE` | 外部数据/审批缺失造成的阻塞 |
| `PRODUCTION_CANDIDATE` | 生产候选标签；当前数量为 0 |

---

## 15. 已知口径差异与文档维护提示

1. **公开状态已同步**：`plan24-r2` 已包含 WP71–WP79 与本 Handoff；`STATUS.md`、`P24R2_DECISION_LOG.md` 已追加 WP71–79。`master` 仍是旧基线，不要误用。
2. **WP79 SHA 索引计数**：`WP79_FINAL_STATUS.json` 写 `n_manifest_sha_indexed_files=122`，`STATUS.md`/部分报告写「121 文件」；以 CSV 实际行数（122 条数据行）为准。接手时如要引用，建议核对。
3. **边界峰时范围**：WP70 综合中写「205–258 h」，WP73 对 6 条同锚曲线的复核写 `t_peak 205–250 h`；讨论时使用 WP73 的逐曲线表（205–250）并注明早期汇总口径有差异。
4. **上游 1270 km² 的边界语义**：见 §5.2；WP07/WP11/WP78 的表述需 PI 统一。
5. **测试失败**：`8ad5a66` 时期的一个失败是过期 HEAD 断言；WP71 已修复。不要把历史测试红灯当成水动力算法失败。
6. **日志**：WP71–79 的多个 manifest 引用 `logs/...`，但 `logs/` 被 `.gitignore` 排除；当前只有 `logs/wp70_full_pytest.log` 被跟踪。复现时以测试命令为准，不要伪造日志。
7. **本文件状态**：已提交/推送；内容基于 2026-12-24 的最新核验快照（`pytest tests/plan24_r2/` 402 passed，`governance_invariants.check_current_repo()` 返回 `ok=True`，公开链接 HTTP 200）。若之后有新的 commit，请先核对 `STATUS.md`、`P24R2_DECISION_LOG.md`、WP79 状态和本文件 §1/§10.6。
8. **GPU 规则与代码状态不一致**：新规则允许 GPU 2/3 并行，但 `pick_idle_gpu()` 仍是旧空闲选卡逻辑、部分脚本默认串行；`PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md` 因 WP25 快照哈希未改（本身无冲突条款）。详见 §10.6。

---

### 交接签名

- 前序执行者：本机 DSH/研究 agent；已按 PI 本次要求把 WP71–WP79 与本 Handoff 推送到 `plan24-r2`。
- 交接依据：`git` 状态、`reports/plan24_r2/` 报告/CSV、`manifests/plan24_r2/`、`tests/plan24_r2/` 当前全量 402 passed、公开仓库链接核验（2026-12-24）。
- 建议的下一步：围绕 §8 的 8 个问题与 PI 展开讨论，再决定是否执行 H-WP75-1、是否整理工程 PR 或启动外部数据获取。
