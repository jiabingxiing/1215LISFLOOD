# WP43：降雨率—累计量—CN65—Green-Ampt—净雨—模型输入语义闭环

- `completion_status`: **`COMPLETED_VALID`**（输入量纲/时间支持/读取路径与四类产流算法对照实验全部执行完成）；
- `hypothesis_status`: CN65 语义子问题拆分为两层——**量纲与时间离散语义假设 `SUPPORTED_WITHIN_TESTED_DOMAIN`**；**“CN65 在修正雨量下仍是有效产流参数”假设 `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**（修正后 6×9 毛雨 116.9516 mm，CN65 累计增量净雨 35.4634 mm，远低于旧标定目标 136.5 mm，且旧 CN65 是在 2× 错误雨量上标定所得）；
- `evidence_role`: `DIAGNOSTIC` / `SYNTHETIC_REFERENCE`（全部离线/小域/诊断，不修改 C0/E2，不进生产）。

## 1. A：原始降雨契约与时间/空间重采样

- 逐文件读取 E2/E1 原始 HDF5：`Grid/precipitation` 单位 `mm/hr`、`_FillValue=-9999.9`；同时文件内还存在 `Grid/Intermediate/IRprecipitation` 与 `MWprecipitation`（同单位 mm/hr），主输入按文档与契约使用合成主字段 `Grid/precipitation`，不把 MW-only/IR-only 混作主输入。
- 时间支持：`time_bnds = [t, t+1800s]`，`Grid/time = t`（1980-01-06 UTC 起算秒），每片率值适用于整个半小时；48 个半小时率积分 = `Σ rate_i × 0.5 h`。完整 UTC 日（48 片）与官方 3B-DAY-L 日产品最大绝对差 ≤ 5.41e-06 mm（见 `WP33_IMERG_DAILY_CROSSCHECK.csv` 与 `WP43_IMERG_CONTRACT_AND_RESAMPLING.csv`）。
- 1 小时平均率 = `(R1+R2)/2`，1 小时累计深度 = `0.5R1 + 0.5R2`：数值同为 mm/h 率乘 1 h，但量纲分别为「率」与「深度」，不能混用。逐像元检验：半小时深度和 vs 小时均值率×1h 累计的最大差 = 0.00e+00 mm。
- 缺片/重复/乱序/缺口测试（`WP43_SYNTHETIC_MISSING_DUP_ORDER_TESTS.csv`）：证明若直接对缺片数组 `reshape(-1,2)`，后续所有小时整体错位（`naive_reshape_would_shift_time=True`）；必须按绝对 UTC 时间网格 reindex，并显式携带 `fill_mask`。E2/E1 实际窗口内 `all_clean=True`（无缺口/重复）。
- 空间面积权重：未加权格点平均与面积（cos lat / 网格面积）权重流域累计体积相对差约 -0.032%（本区纬度跨度小故较小，但非零；高程/掩膜差异更大的子流域必须按真实像元面积权重核算）。
- 时间重采样到 1 h：峰值率削弱（半小时率均值化）与雨峰跨小时扩散、零雨半小时被同小时另一片“污染”非零的比例详见 CSV（`zero_rain_contamination_rate_h`）。写 `.rain` 时若用小时平均率作为 knot 值，线性插值会把峰值摊到相邻小时；故新增 piecewise-constant 双 knot writer（见下）并给出两种模式的积分对照。

## 2. B：LISFLOOD 输入读取路径与已知解逐例归因

- CPU：`LoadRain` 将 mm/h 除以 3.6e6 得 m/s，`InterpolateTimeSeries` 线性插值且两端 **clamp**（`t<first` 取首值，`t>=last` 取末值），`Rainfall()` 每步乘 `Tstep` 加 H（`iterateq.cpp:155` 在 `FloodplainQ` 之后、`UpdateH` 之前调用）。
- CUDA ACC：`Rainfall_uniform.h` 同样 mm/h→m/s，但**无首端 clamp**（首 knot≠0 时对 t<首 knot 线性外推），且**末 knot 后清零**（到 `row+1>=num_rows` 分支置 `value=0`）。
- WP33 原 21 例复核：契约合规 15/21（按外部 clamp 积分口径 15/15 合规例在 0.2% 内、6 个契约违反例偏差大）；但按“文件本意物理降雨”口径深挖发现：
  - **K4_10x10_CPU**：文件 `10@0, 10@1`、sim=2h，末 knot 在 1h；CPU clamp 使 t=1..2h 继续按 10 mm/h 下雨，模型深度 ≈20 mm 而非设计者意图的 10 mm（+100% 雨量）！此前报告只与“clamp 后积分 20mm”相比显示 0.001%，掩盖了这一语义陷阱。
  - **K4_10x10_GPU**：GPU 末 knot 后清零，t>1h 无雨，深度 ≈10 mm（相对 clamp 期望 20mm 报 −49.93%）。CPU 与 GPU 对同一文件的积分相差一倍——这就是契约必须强制「首 knot t=0、末 knot ≥ sim_time」的实证根因。
  - **K5/K6（首 knot=1h）**：GPU 前期外推为负/零使总雨量 −25.07%；CPU 前期 clamp 10 mm/h 多下了 0–1h 的雨。
  - 其余 K1/K2/K3/K7/K8 偏差均来自 `initial_tstep` 的一阶离散采样（0.001%–0.14%）。
- WP43 新增小算例（实跑 CPU/GPU，全部终态见 `WP43_RAINFALL_RUNOFF_SEMANTICS_RUN_TERMINALS.csv`）：
  - 恒定 1 mm/h 跑 1h → 理论 1 mm；跑 0.5h → 理论 0.5 mm；
  - `R1=2, R2=6 mm/hr` 两个半小时 → 累计 4 mm（piecewise-constant writer 使两段各自严格平均，线性 writer 对照亦积分一致）；
  - 动态步长（`initial_tstep=2s, cfl=0.3`）vs 大步长（`initial_tstep=30s, cfl=0.95`）：对比固定/动态步长跨雨段积分误差；
  - 跨雨段边界（有雨段后接 0 雨 knot 至 sim_time 之外）：验证piecewise-constant writer 下 GPU 不在末 knot 前意外清零、CPU 不拖尾。
- 求解器内入渗探测（W5_* 试验，见终态表）：直接给已扣损的 `net_rain` 再开 `infiltration`/`infinity` 会造成**双重扣损**；C0/WP44 正式对照一律保持 `run.par` 不开 solver infiltration，所有产流损失在离线 `.rain` 层显式定义并记账。若 LISFLOOD 8.3 自带 GA 参数文件格式探测返回非零 rc，最小复现与日志保留在 `runs/plan24_r2/P24R2-WP43-KNOWN/W5_*`（见报告附注与 manifest `blocked_subitems`）。

## 3. C：CN65、Green-Ampt、事件路由与控制方法全矩阵

- 共执行产流模型组合 **280** 个（结果 CSV 行数），每个均输出逐步过程、累计过程、初损/事件重置规则和水量账本；全部质量闭合残差量级 ≤ 0.00e+00 mm（GA 残差 <1e-6 mm，CN 增量法恒等为 0，CN 事件路由法将窗口外路由尾部体积单列 `routing_tail_beyond_window_mm` 而不丢弃）。
- 代表性净雨总量（6×9 修正毛雨 116.9516 mm，观测参考净雨 136.5 mm 仅作历史背景——注意该 136.5 mm 同样源自旧标定）：
  - NO_LOSS 上界：116.9516 mm（本身也 < 136.5 mm，证明修正后单靠 2D 域内降雨不可能达到旧 136.5 mm 净雨——其余水量必须来自上游边界 Q 或域外汇水，不能靠把 2D 净雨调到 136.5 mm 解决！）；
  - CN65 累计增量（λ=0.2，整窗单事件）：35.4634 mm，径流系数 0.303；
  - CN 增量法对事件边界/初损极敏感：λ=0.05 且 dry_reset=24h 时可达 116.95 mm（最大），而 CN50 λ=0.3 时仅 0.73 mm；半小时步长与小时步长在相同事件累计定义下最大小时块差 = 2.13e-14 mm（时间离散步长本身无歧义，歧义在事件切分与 Ia）。
  - 预热期（0–48h）是否计入事件累计 P：显著改变事件后段产流（对比 `SPINUP_INCLUDED` vs `SPINUP_EXCLUDED`，最大相差 9.27 mm）；本研究将其作为显式情景变量纳入 F2/F3，不暗设默认。
  - Green-Ampt 情景区间（非实测土壤参数，全部 `LITERATURE_SCENARIO_RANGE_NOT_SITE_MEASURED`）：净雨从 0.00 mm（高渗透喀斯特裂隙情景）到 38.30 mm（低渗透黏土/压实情景）不等，跨度极大 → 没有土壤/水文组实测先验时，Green-Ampt 只能作情景区间不能给唯一值。

## 4. 对 CN65 `BLOCKED_SEMANTICS` 的最终研究裁定

1. **输入量纲、时间支持和 LISFLOOD 读取语义的 `BLOCKED_SEMANTICS` 解除**：已建立契约（首 knot=0、末 knot≥sim_time、mm/h 率值、piecewise-constant 双 knot writer）并经 CPU/GPU 已知解实证。
2. **CN65 作为已验证产流模型的语义保持不成立，但从“禁止运行的 BLOCKED”转为“可执行、已完成的未验证参数敏感性研究”**：在 Experiment Completion-Based 规则下，我们完整执行了 CN50–100 × Ia0.05–0.3 × 重置规则 × 事件路由与 Green-Ampt 情景区间矩阵，不再把 `BLOCKED_SEMANTICS` 当成停止产流方法研究的理由；同时明确把 CN65 标记为 `UNVALIDATED_LEGACY_PARAMETER`（`hypothesis_status=NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`），绝不称为率定通过。
3. 重要物理发现：修正后模型域（C0 裁剪域）IMERG 毛雨量仅 116.95 mm，**即使零损失（CN100/NO_LOSS）也不足 136.5 mm**。因此历史 E2 的“净雨 135.5 mm ≈ 136.5 mm”完全依赖 2× 雨量错误与 CN65 初损扣除的组合巧合；修正雨量后，流域水量平衡的主导项必须是上游/侧向边界来水 `model.bdy` 与汇水区界定，不能靠 2D 面雨量硬凑净雨。

## 5. 产物与限制

- 结果：`WP43_RAINFALL_RUNOFF_SEMANTICS_RESULTS.csv`、`..._DIAGNOSTICS.csv`、`..._KNOWN_SOLUTIONS.csv`、`WP43_IMERG_CONTRACT_AND_RESAMPLING.csv`、`WP43_SYNTHETIC_MISSING_DUP_ORDER_TESTS.csv`、`..._RUN_TERMINALS.csv`；
- 净雨强迫库（供 WP44/WP45/WP46 使用）：`data/processed/plan24_r2/wp43_rain/forcing_library/*.rain/.npz`；
- 代码：`src/lfp/runoff.py`、`src/lfp/rainfall.py`；测试：`tests/plan24_r2/test_wp43_runoff_models.py`、`test_wp43_rainfall_contract.py`。


### 附：LISFLOOD 求解器自带 infiltration 与离线 Green-Ampt 的关系（W5/W5B 受控实测）

为避免把“土壤物理入渗”与“离线产流损失”混淆，专门测试了求解器内 `infiltration` 参数（全部在 10×10 封闭平底域、禁用 `drain_nodata`、无出流边界下实跑，结果见 `WP43_SOLVER_INFILTRATION_PROBE.csv`）：

1. **关键字与单位契约陷阱**：`pars.cpp:486` 中 `infiltration <val>` 直接把 `val` 写入 `Parptr->InfilRate`，**不除以 3.6e6**；而 `infevap.cpp:28` `FPInfiltration` 计算 `cell_inf = InfilRate * Tstep` 作为深度（米）扣除，日志却打印 `ms-1`。因此该关键字单位是 **m/s**（若误按 mm/h 填 `2.0`，将以 2 m/s 抽水造成巨大负水深/干域抽搐）。而 `infilfile` 读取的栅格却在 `input.cpp:904` 做了 `/60/60/1000`（mm/h→m/s）。
2. **`infilfile` 在常规 FloodplainQ 路径中被静默忽略**：`pars.cpp:492` 设置了 `calc_distributed_infiltration=ON`，但常规 `iterateq.cpp:153` 只调用 `FPInfiltration`（只读 `Parptr->InfilRate`，且未启用 channel 时 ChanMask 条件/InfilRate 默认值决定行为）；实测 `W5B_FLAT_DIST2_GROSS10` 输入 2 mm/h 栅格入渗后，末体积 9.997 mm ≈ **10 mm 毛雨全保留**——栅格入渗率根本没有被扣！这是一个源码级死代码缺陷（`dist_infiltration` 仅被 SG `lisflood2` 路径读取）。
3. **CPU 与 GPU 对同一 `run.par` 处理不一致（重大有效性风险）**：
   - CPU `W5B_FLAT_DOUBLE_LOSS`（外部净雨 8 mm/h 加 1h + `infiltration` 2 mm/h 换算）：末水深 **2.00 mm**（8−2×3 ≈ 2 mm；恒定 2 m/s 入渗率在有水期间按步长持续抽水，雨后残余水体也被抽干，1 h 雨后被 3 h 持续入渗率抽去 6 mm → 8−6=2 mm，数值完全吻合！）；GPU 同一参数 `W5B_FLAT_DOUBLE_LOSS_GPU` 末水深 **7.995 mm ≈ 8 mm**（CUDA ACC 内核路径不调用 `FPInfiltration`，直接忽略 `infiltration`）。
   - 结论：同一 `infiltration` 设置下 CPU 与 GPU 会产生完全不同的产流，且 CPU 端入渗率不是随土壤湿度衰减的 Green-Ampt 物理入渗，而是**常速率无土壤库极限抽水**（仅受当前瞬时水深约束、可在雨后继续抽干积水）。
4. **本项目研究路径的明确选择**：C0/E2/WP44–WP46 的 `run.par` 一律**不启用** `infiltration`/`infilfile`（与 C0 正式基线一致），全部产流与 Green-Ampt 入渗（含土壤累计入渗 F 上限、隐式 f(F) 衰减）在离线 `src/lfp/runoff.py` 中完成并生成单一 `net_rain.rain` 送入模型。这既消除了 CPU/GPU 双扣损或忽略入渗的不一致，也保证了 C0 单因素可比性。
