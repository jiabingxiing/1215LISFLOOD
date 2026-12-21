# WP15：E_mass 外部账本、时间/采样/边界积分与未来事件协议分离（只读）

## 0. 交付格式（10 项）

1. **状态：** `READONLY_AUDIT_COMPLETE`。**原 E2 正式 `E_mass=0.002465`、旧外部审计脚本、residual −4,915,552.8 m³ 与 S11 FAIL 全部保留；门限未改，不用内部闭合覆盖外部 E_mass。** E2 原始评分仅作为旧协议的历史事实，不被本轮重定义。
2. **执行命令：** `PYTHONPATH=src .venv/bin/python scripts/plan24_r2/24r2_wp10_wp11_wp15_readonly_audit.py`（rc=0；只读；未运行求解器/GPU）。
3. **代码/配置：** 共用只读审计脚本；新增 `config/experiments/plan24_r2/future_event_metric_contract.yaml`（未来 E3 预注册，未执行）；未改 `scripts/12_evaluate.py`、`src/lfp/metrics.py` 或门限。
4. **正式文件未改证明：** 只读 `runs/plan24_r2/P24R2-C0-E2-BASE/{eval_official.json,res.mass,start.wd,net_rain.rain,model.bdy,run.log,res-*.Qx/Qy}`、`runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/*`、`reports/plan24_r2/P24R2_02_boundary_ledger_prod.csv`；未写回任何正式文件。`eval_official.json` SHA 与冻结/WP09 一致。
5. **输入/输出 SHA-256：** `manifests/plan24_r2/wp15_manifest.json`（外部/内部/边界输入哈希，输出哈希）。
6. **测试：** 共用 WP10/WP11/WP15 测试；覆盖 E_mass/S11 保持不变、S11 FAIL、V0 来源、P24R2_02 生产账本与正式账本区别、时间轴契约、边界积分、481 区间分解闭合、drycheck/clip 分类、future contract 与 E2 分离。
7. **量化结果：** 外部 E_mass=0.002465（复算 0.00246497），residual=−4,915,552.8 m³，S11 FAIL；外部 V0=212,525,017.5（start.wd）、V_end=695,570,000（res.mass 末行，3 位有效）；Qin=1,498,090,651.1、Rain=496,070,338.5、Qout=1,506,200,454.3（north 100%）；内部 ΣR_step=3,842.463 m³。gap −4,919,395.3 m³ 分解（见 §3）逐区间闭合到 −2.5e-9 m³。0.443% 时钟漂移 −2,162,421.9（占 E_mass 43.99%、=0.001084）；采样/定义 −3,049,406.8（62.0%）；dV 舍入 +3,406.95；drycheck+clip +289,026.47。**绝对值合计/E_mass=1.1205（>100%）是正负抵消的正常结果，不能把分配比例相加当门禁贡献。**
8. **证据等级：** `OBSERVED`（正式 JSON、res.mass、start.wd、run.log、Qx/Qy、逐 step 账本）；`REPRODUCED`（外部账本/内部恒等式/边界积分/逐区间重构）；`INFERRED`（0.443% 全局常数 r 的按比例分摊）；`UNKNOWN`（时钟缺陷的同步修复方案、采样差逐源码行归属、输出精度与精确体积误差的最终来源）。
9. **未解决问题：** ①solver.t 是 float32 累计、与物理时间 dt 累计不等；本审计不修（改 solver 属 CUDA/构建改动，不能在本批）；②采样/定义差 −3.05 Mm³ 是多种约定混合，不能唯一归到单源码行；③P24R2_02 生产账本用 V0=212,530,000（res.mass 首行），和正式 V0=212,525,017.5（start.wd）差 4,982.5 m³；其 residual −4,920,535.34 与 E_mass 0.002467471 是**旧的另一账本**，不是正式 eval；④res.mass 末 Vol=695,570,000 与最终 .wd 网格求和 695,799,285 差 229,285 m³，为输出精度/体积账本差，正式使用 res.mass；⑤未来 E3 的站点坐标/垂向基准/观测质量标识仍需预注册。
10. **下一步：** 只提交报告、future contract、CSV、manifest、tests 并停止等人工审查；不修改 E2 正式结果、门限或旧审计；不启动 WP12+ GPU、不改 CUDA/C0。

## 1. 时间轴契约复核（承 WP09，不改变）

**规范：** UTC epoch 秒；`sim0 = 1782835200`（2026-07-01 00:00:00+08:00 = 2026-06-30T16:00:00Z）；sim_time_s = epoch_s − 1782835200。E2 事件窗本地 07-03 00:00 至 07-10 23:00（+08）对应 sim 172,800–864,000 s（48 h spin-up）；仿真末时刻 t_end=864,000.25 s。

| 源 | 字段/单位 | 语义/端点 | 时区 |
|---|---|---|---|
| `model.bdy`（240 行） | s，0→860,400 | 瞬时边界值；分段线性；t≥860400 钳制；积分 [0,T] | 相对 s |
| `net_rain.rain`（241 行） | h，0→240 | 每 h 的 mm/h，作用 [t,t+1h)；阶跃；eval 使用 `time < T/3600` 取到 t=240 行 | 相对 h |
| `res.mass`（14,401 行） | Time s，1.8→864,000.25 | solver 时钟，float32 累计 | 相对 s |
| `run.log` 快照（481） | s，1.8→864,000.25 | solver.t 快照；间隔 1,799.8125 s（非整 1800） | 相对 s |
| E2_hydro | ISO +08:00；192 个时刻/2,111 行 | 小时观测；t_obs=(time−sim0)/3600 | Asia/Shanghai |
| IMERG | UTC 文件名/Grid/time 1980-01-06 UTC | 半小时率，见 WP11；本 WP 只登记时间 | UTC |
| ERA5 | 无时区 npz 字符串，对应 JSON timezone=Asia/Shanghai +28800 | 小时值；时刻语义为本地 | 本地 +08（JSON 证实） |
| plan23_mass_steps（477,873 行） | t0,t1,dt_used s | 内部逐步；dt≈1.79999995 | 相对 s |

**端点与采样：** rain 241 行包含 t=240 的 0.0344 mm/h，正式 eval 因 T/3600=240.0000694 把它计入，贡献 137,288.25 m³；按名义 240 h 只应取 0..239。**这是正式定义的一部分，保留不改**；若要排除，仅可作为未来 E3 的预注册选择。Qout 以 481 个快照时刻梯形积分（不是 res.mass 的 Qout，ACC 累积为 0）；Qin 以分段线性+末值钳制（`cumulative_inflow`）；E_mass 分母为 Qin+Rain（`scripts/12_evaluate.py` 把 total_in 传入 emass）。

## 2. 正式外部账本（保留原结果）

| 项 | 正式值（m³） | 复算/定义 |
|---|---:|---|
| V0 | 212,525,017.5 | `sum(start.wd)*2500`；**不是** res.mass 首行 212,530,000 |
| V_end | 695,570,000.0 | `res.mass` 末行（3 位有效）；末 .wd 网格求和 695,799,285 不同，见 §5 |
| ΔV | 483,044,982.5 | V_end−V0 |
| Qin | 1,498,090,651.1 | upstream+zuojiang `cumulative_inflow` 分段线性/末值钳制 |
| Rain | 496,070,338.5 | 241 行净雨，area=3,990,937,500 m²；含 t=240 的 137,288.25 |
| Total in | 1,994,160,989.6 | Qin+Rain |
| Qout | 1,506,200,454.3 | 481 快照北边界 Qy 梯形积分；north share 1.0；res.mass Qout=0 不用 |
| residual | **−4,915,552.8** | ΔV−(Qin+Rain−Qout)；复算 −4,915,552.8356 |
| **E_mass** | **0.002465** | |residual|/(Qin+Rain)=0.00246497；S11 FAIL（>0.001，未改） |

**S11/S12/E1 状态未改：** S11 FAIL；S12 LOCKED；E1 锁定；本次没有用内部闭合、没有改门限/降雨定义。旧 `eval_official.json` 与 WP09 账本原样保留。

## 3. 内部账本与 gap 逐项（`WP15_INTERVAL_CONTRIBUTIONS.csv`）

内部逐 step 恒等式（477,873 步，最大逐 step 误差 1.047e-7 m³）：
`R_step = dV_valid − V_rain_actual − V_point_source_net − V_ext_net + V_to_nodata − V_drycheck − V_clip`。
合计：dV 483,041,575.547；rain actual 491,768,079.201（expected 492,632,001.83，差 863,922.63 = float32 雨量增量舍入）；point 1,490,560,405.427；ext −1,499,579,778.012；drycheck 289,026.434；clip 0.0332；**ΣR_step=3,842.463**。

gap = 外部 residual − 内部 ΣR_step = **−4,919,395.26**；逐分量：

| 分量 | 体积 (m³) | 绝对值/E_mass | 说明 |
|---|---:|---:|---|
| 内部 R_step | +3,842.463 | 0.00000193 | 内部恒等式残差 |
| 时钟漂移 0.443% | **−2,162,421.874** | **0.0010844** | 按常数 r=Σdt/solver_t_last=0.995568449 对外部 Qin/Rain/Qout 缩放（不是逐步 r） |
| 采样/定义 | −3,049,406.845 | 0.0015292 | 左矩形/分段线性/端点/include 等混合；不可唯一归因 |
| dV ASCII/res.mass 舍入 | +3,406.953 | 0.00000171 | 外部 V_end−V0 与内部 dV 的差 |
| drycheck+clip | +289,026.467 | 0.00014494 | 仅内部账本项，非外部 E_mass |
| 合计（重构） | **−4,919,395.299** | 0.0024669 | 与 gap 差 −2.5e-9 m³ |

**0.443% 时钟漂移逐项：** Rain −2,198,360.88；Qin −6,638,864.74；Qout +6,674,803.74；净 −2,162,421.87 m³。采用**全局常数 r** 分摊（与 WP09 一致）；若用逐区间 r 会得到合计 −3,353,873.75，与 WP09 不闭合，故只作为敏感性诊断，不进入正式分解。

**逐区间重构：** 481 个快照区间，用 run.log 的 step 段计数把内部 step 归到区间；各区间分量（显式保存在 `WP15_INTERVAL_CONTRIBUTIONS.csv`）求和 = 外部 residual −4,915,552.8356，重构误差 −2.5e-9。区间级各项可能正负抵消（例如采样项最大区间绝对达 9.47e6 m³），因此**绝对值贡献可超过 100% 的 E_mass**；必须逐列保留，不可只给总百分比。时间轴上外部 V 在快照时刻由 res.mass 线性取值（首点用正式 V0、末点用正式 V_end），Qin 用边界逐时刻分段线性，Rain 按 `t<T/3600` 行求和；这些规则与正式 eval 独立复算一致。

## 4. 边界积分与分段/采样

- **北边界：** Qout=−∫Qy[0,:]·dx dt；481 快照梯形；累计 1,506,200,454.2644 m³；north=1.0；south/west/east 均为 0（形式 JSON 的 −0.0 保留）。**不采用 res.mass 的 Qout=0**（CUDA ACC 累积字段恒 0）。
- **入流边界：** Qin 来自 `model.bdy` 的两条 QVAR（upstream 那堪、zuojiang 龙州），值=Q/dx，×50；`cumulative_inflow` 线性插值并在 t≥860400 用末值；与官方 `evaluate_run` 一致。正式边界体积：upstream 590,224,333.6、zuojiang 907,866,317.5（合计 1,498,090,651.1）。
- **边界账本（`WP15_BOUNDARY_INTEGRATION.csv`）：** 北边界是 design edge（share 1.0）；其余 3 边零/闭合；东边界闭合，不是 WP11 的 east P 问题（WP11 已证明不增添）。Qout 仅由快照通量积分，不由 res.mass 的 Qout 字段。
- **采样/重构：** 快照间隔实际 1,799.8125 s、481 个时刻；`res.mass` 每约 60 s、14,401 行；逐 step dt≈1.8 s。边界 Q/Qin 分段线性、快照梯形、rain 阶跃是**不同采样约定**，这就是 sampling/definition −3.05 Mm³ 的一部分，不能合并成单一数值误差。

## 5. 与旧生产账本（P24R2_02）的区别与重影

- `reports/plan24_r2/P24R2_02_boundary_ledger_prod.csv` 的 481 行使用 `V0=212,530,000`（res.mass 首行 Vol，3 位有效），而非正式 V0=212,525,017.5（start.wd）；因此末行 dV=483,040,000、residual=−4,920,535.34、emass_cum=0.002467471。**这是独立的生产账本，不是正式 eval_official.json**；其 Qout=1,506,200,454.2644、Rain=496,070,338.5 与正式一致。V0 差 4,982.5 m³，residual 差 4,982.5356 m³。
- 正式 eval 的 V0 来自 start.wd；V_end 来自 res.mass 末行。`res.mass` 末 Vol=695,570,000 与最终 `res-0480.wd` 网格求和 695,799,285 相差 229,285 m³，是输出精度/体积账本的差异；正式使用 res.mass，**旧生产账本不能覆盖正式评分**。本 WP 不改生产账本，只在新报告中登记其口径；WP09 的独立账本使用 start.wd V0，和正式一致。
- 内部审计最终有效体积 695,566,593.009，与 res.mass 末 695,570,000 只差约 3,407 m³（res.mass 的 3 位有效/舍入与 dV 账本），进一步说明三方不能混用：正式外部（res.mass 末行）、内部 step 合计、网格 ASCII 输出。

## 6. dry-check / clip / wet-dry 归类

| 项 | 值/位置 | 归类 |
|---|---|---|
| dry-check | 289,026.434 m³；`drychecking=1`；C0 run.par 无 `drycheckoff` | **solver 数值更新**：`cuda_boundary.cu::update_H` 中 flux 限幅/干湿处理，是内部账本项；不是输出重构，也不是审计侧修正 |
| negative clip | 0.03318 m³；110,873 个 clipped step（非零 78,957） | **solver 数值更新**：`hptr=max(0,h)` 的投影；内部账本项；不是审计后处理 |
| to_nodata/drain | 0（C0 无 NoData；n_valid=1,596,375；n_nodata=0；drycheck=on） | solver 路径；不等于审计侧 |
| wet/dry cell | 部分湿/干湿锋；C0 初始 22,086 wet（manifest）；C0 的 drycheck/负深均为 solver 更新 | 分类：solver 侧；WP06 PARTIAL_WET_Qlow 的参考解问题属于 WP06 合成算例，不是 C0 账本的 drycheck |
| R_step | 3,842.463 m³，占输入 1.93e-6 | 审计侧内部恒等式残差 |
| internal face mismatch | 249,705.069 m³（ref） | 审计侧参考诊断，不进 R_step/外部 E_mass |
| face/volume fp precision | V_rain expected−actual=863,922.63；V_all fp64−fp32 等 | 数值精度/输出；不进外部账本 |

**重要：** drycheck+clip 是数值更新，不是审计侧改正；不能把它们当成“通过内部闭合”或“审计已把水补回”。它们在外−内 gap 中是 +289,026.47 m³ 的内部项，外部 E_mass 分母/分子不变。S11 仍 FAIL。

## 7. 未来 E3 指标契约（`config/experiments/plan24_r2/future_event_metric_contract.yaml`）

已预注册、尚未执行、与 E2 旧协议严格分离。要点（完整文件为准）：

- **时间轴：** 必须用 UTC epoch + 显式事件窗；sim0/首末时刻/采样时刻/大端/时区固化；禁止用无时区字符串；E3 的 rain、Qin、Qout、dV 均按预注册积分窗；E2 的 241 行 t=240 端点、float32 solver.t、快照间隔 1,799.8125 s 只能作为历史事实，不自动继承为 E3 约定。
- **雨量：** 产品版本/变量/单位/时间语义/累计边界；mm/hr vs mm/累计严格区分；小时率由两片率的算术平均；面积/NoData/质量标志/裁切 mask；累计量重投影必须守恒或面积权重；先对总雨量做权重，再应用 SCS 损失；写入 `.rain` 前校验体积与端点。
- **Q 积分/采样：** 出口 Q 以显式边界面通量四边积分，统一四边符号（出流正）；积分方法（梯形/矩形）和快照时间表预注册；不得使用 res.mass 的 ACC Qout=0；所有边界 Q 线性插值/末值规则固定；t50 的 raw 和 interp 两套都报告，快照量化带登记；drycheck/clip 作为 solver 数值更新单独登记，不能做审计侧补量。
- **质量公式：** E_mass 的分子/分母定义、是否含 Rain、门限 1e-3 在运行前固定；另外报告体积账本各分量；不事后改公式通过旧门。
- **观测质量/不确定度：** 站点坐标来源与测站/河槽偏移（如那堪 189 m 的 HOO 候选），高程/垂向基准（如宁明 delta 不确定性）、传感器/时序qc、缺测填补/插值 flag；不得把单一 HOO 候选当无误差真值；留出/站点空间 block 验证预注册。
- **E2 分离：** E2 结果按旧协议保留为历史；E3 新口径只能在未来事件/新协议下报告；禁止用新办法回写 E2 正式 `eval_official.json`/S11 状态；任何输入/公式变更需人工批准与 manifest 新哈希。

## 8. 裁定（保留旧结论，不改变门禁）

- **正式 E2：** E_mass=0.002465、residual=−4,915,552.8、S11 FAIL，**原样保留**；门限 1e-3 未改。S12 LOCKED、E1 锁定不变。
- **内部/外部：** 内部 ΣR_step 3,842.46（1.9e-6 输入）不能代替外部 E_mass；gap 4.92 Mm³ 完全分解到 0.443% 时钟、采样/定义、dV 舍入、drycheck+clip、R_step；绝对值贡献之和可达 112% E_mass，因正负抵消，不能相加当门禁。
- **旧生产账本：** P24R2_02 用 res.mass 首行 V0，和正式 start.wd V0 相差 4,982.5 m³；其 residual/emass 是另一口径，不覆盖正式。res.mass 末 Vol 与最终 .wd 网格求和相差 229,285 m³；正式使用 res.mass。
- **下一步：** 仅提交本轮报告/CSV/future contract/manifest/tests；**停止等人工审查**；未改 C0/DEM/n/输入哈希/门限，未运行全尺度 GPU，未启动 WP12-14。未来 E3 的输入修正（如 IMERG 单位）与所有公式变更需另行走人工批准+哈希+运行流程。

## 9. 产物

| 文件 | 内容 |
|---|---|
| `WP15_MASS_LEDGER_AND_METRIC_CONTRACT.md` | 本报告 |
| `WP15_INTERVAL_CONTRIBUTIONS.csv` | 481 快照区间：dV/Qin/Rain/Qout、residual、R_step、时钟/采样/dV/dryclip 逐区间贡献及重构误差 |
| `WP15_BOUNDARY_INTEGRATION.csv` | 北边界/三边/ res.mass Qout 的积分口径与体积 |
| `WP15_LEDGER_SUMMARY.json` | 区间求和/时钟 r/drift/正式 residual 摘要 |
| `config/experiments/plan24_r2/future_event_metric_contract.yaml` | E3 预注册契约（未执行） |
| `manifests/plan24_r2/wp15_manifest.json` | 输入/输出哈希 |
