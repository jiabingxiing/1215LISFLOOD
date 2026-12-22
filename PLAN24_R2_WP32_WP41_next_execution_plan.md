# PLAN24-R2 WP32–WP41：降雨语义闭环、流量集合重建、SAR 时空验证与区域算法推进计划

**版本：** 1.0  
**适用分支：** `plan24-r2`  
**依据：** 用户提供的 WP25–WP31 最新执行状态、既有 WP16–WP24 综合计划、Agent 连续执行控制协议。  
**总体执行模式：** `CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE`。  
**当前正式状态：** S11 FAIL；S12 LOCKED；E1 仅 shadow；E3 NOT_OPEN；WP06 GATE_NOT_PASSED。上述状态均不得改变。

---

## 0. 本轮目标与不可变边界

本轮不以“提高某一个 CSI / NSE”为唯一目标，而是完成三个可审计闭环：

1. **降雨输入闭环：** 从 IMERG 原始产品的时间支持、单位、时区和字段定义，一直追踪到 `net_rain.rain`、求解器实际施加的降雨体积与 E2 模拟响应。
2. **水文边界闭环：** 修复 WP12 中降雨、Q 成员、时间锚点和边界账本不一致的问题；贵港 B1 只作为同一 CPU 二进制下的条件性边界诊断，不把它冒充历史 GPU 对照，也不在 Q 来源不充分时启动 B2。
3. **遥感空间验证闭环：** 将贵港 Sentinel-1 成像时刻精确映射到模型时间，固定 footprint、掩膜语义和不确定性范围，解释低 CSI 的空间来源，而不是直接对阈值或糙率寻优。

### 绝对禁止

- 不覆盖、不重算覆盖、不改写历史 E2 / E1 / C0 正式结果。
- 不修改正式 C0 的 8 项输入哈希、C0 参考几何或正式评分脚本。
- 不修改 S11/S12 的阈值、公式、事件窗口和锁定状态。
- 不打开 E1 正式执行或 E3 盲验证。E3 一旦提前用于调参，即失去盲验证资格。
- 不修改正式 CUDA ACC 内核；不因 M2 的代数性质通过就接入 GPU。
- 不将 `DIAGNOSTIC_ONLY`、`CONDITIONAL_DIAGNOSTIC`、CPU 配对试验称为独立验证或正式验收。
- 不执行 `git reset --hard`、`git clean`、覆盖式 checkout、强推或自动合并。
- 不将未知许可的 CLCD/Esri 派生栅格、原始遥感数据或大型运行结果推送到公共 GitHub。

### 连续执行规则

- 完成一个 WP 后，自动进入所有依赖已满足的后续 WP。
- 单项被阻塞时，记录 `BLOCKED` 原因、解锁证据和复核命令，继续其他无依赖任务。
- GPU/CPU 作业必须持续跟踪到 `SUCCESS / FAILED / KILLED / TIMEOUT` 明确终态；“已启动”不算交付。
- 只有正式基线、门禁、数据安全、不可逆操作或需要用户提供外部资料时，才暂停对应子任务。不得因局部阻塞停止整批工作。
- 不自动 commit/push；只有用户明确授权后才提交或推送。

---

# 1. 最新结果的工作假设与裁定

以下为本计划的输入事实，均来自用户提供的执行汇报，Agent 应在 WP32 中核对本地文件和 manifest，不得把本段当作已经独立复核的服务器事实。

| 项目 | 已报告结果 | 本计划裁定 |
|---|---|---|
| WP17R corrected rain | 240 h 成功；`E_mass` 0.002465 → 0.001636；仍 FAIL | 重要诊断结果，必须补齐物理单位/求解器积分契约及水位、淹没响应评价 |
| IMERG | 旧处理两片率值直接求和；新处理两片取平均 | 新处理只有在“相邻两个 30 min rate 聚合为 1 h mean rate”且模型以 mm/hr 读取时才成立；要核验原始时间标签及求解器读取路径 |
| WP26 Path A | 历史 Windows PE solver 无法在 Linux 运行 | 保持 `BLOCKED_SOLVER_IDENTITY`，不伪造等价性 |
| WP26 Path B | 同一 Linux CPU full-double 二进制 B0/B1 配对；B1 输入只改 `yujiang.bdy` | 可用于这对 CPU 运行之间的相对边界敏感性诊断，不可与历史 GPU B0 混为同一求解器比较 |
| WP27 | 贵港 Q 单锚点、来源评级不足，B2 条件不满足 | 接受 Q/Z 双重角色；B2 保持未执行 |
| WP28 | 20/20 模型 2D `net_rain` 仍旧；16/20 Q 成员基于 corrected IMERG；3/20 锚点不一致；漏 80703400 discharge 账目 | 当前 WP12 集合 `STALE_FOR_COMPARATIVE_REUSE`，须先重建契约和清单 |
| WP29 | S1 成像 18:42:22 CST；模型 t=234.706 h；t=234 CSI=0.0746；阈值敏感性 0.0507–0.0931 | 时间更正有效；需 bracket 234/235 和空间误差分解，不能只按一个快照或阈值调参 |
| WP30 | M2 代数/性质 19/19 PASS；pattern-family split 泛化较弱，holdout 1/8 | 不可接入 CUDA；需要修订训练/验证/测试划分并补足独立模式族 |
| WP31 | 7 层参数本体与验证协议，仅 DESIGN_ONLY | 保持为区域参数化框架，不进行无约束局部率定 |

---

# WP32：工作区保护、实验依赖冻结与状态总账

**优先级：P0。类型：只读 + 安全归档。**

## 目标

在任何后续修改前，保护当前未提交的 WP16–WP31 资产，并建立本轮唯一可信的起始状态。

## 步骤

1. 记录 `git rev-parse HEAD`、`git rev-parse origin/plan24-r2`、`git status --short`、`git diff --stat`、`git diff --cached --stat`。
2. 逐一列出所有 modified / untracked 文件，计算 SHA-256；不得假设此前 WP25 快照仍覆盖当前工作区。
3. 生成只读快照目录和 `wp32_workspace_snapshot.json`，记录快照文件路径、字节数、SHA-256、Git 状态和创建时间 UTC。
4. 核对 `WP25_WP31_GATE_INVARIANT.json`、当前 C0 8 项输入哈希、baseline lock、S11/S12/E1/E3/WP06 状态。
5. 对 WP17R、WP26 CPU B0/B1、WP28 20 成员、WP29 SAR 输出建立统一 run index；每条标注 solver hash、rain hash、bdy hash、run status、事件窗、用途类别。
6. 重跑现有测试 `tests/plan24_r2/`，保存完整命令、环境、用例数与退出码。若失败，不覆盖此前 174 passed 记录，单独定位并继续无依赖任务。

## 交付

- `reports/plan24_r2/WP32_WORKSPACE_AND_RUN_INVENTORY.md`
- `reports/plan24_r2/WP32_WORKTREE_FILE_HASHES.csv`
- `manifests/plan24_r2/wp32_manifest.json`
- `reports/plan24_r2/WP32_GATE_INVARIANT.json`

## PASS 条件

- 所有当前改动文件均已被枚举和哈希；
- 无清理、重置、覆盖或历史记录改写；
- baseline 和正式门禁核验完成；
- 测试结果可追溯。

---

# WP33：IMERG V07 时间支持、单位与 LISFLOOD forcing 语义最终裁决

**优先级：P0。类型：只读源码审计 + 小型量纲实验。WP34 的前置门禁。**

## 科学问题

现有“两个半小时率值取平均”的处理，是否确实生成了求解器所要求的一小时平均降雨率？`net_rain.rain` 中存储的到底是 mm/hr、mm/30min，还是 mm/timestep？模型内部如何乘以 `dt`？SCS-CN65 在时序上如何转换为净雨，是否与求解器内的入渗/损失选项重复？

## 关键物理关系

NASA IMERG V07 半小时产品提供的是代表该半小时的降雨率，单位 mm/hr。对一个半小时区间：

\[
P_i = R_i \times 0.5\;\mathrm{h}
\]

两个相邻半小时的小时累计深度为：

\[
P_{1h}=0.5R_1+0.5R_2
\]

相应的一小时平均降雨率为：

\[
\bar R_{1h}=\frac{R_1+R_2}{2}
\]

因此，“取平均”只有在它被写入一个按 mm/hr 解释的一小时 forcing 槽位时，才能代表上述小时累计量。若输出是半小时累计深度，则必须每个半小时分别乘 0.5 h；不能把两个率值直接相加作为降雨深度。

LISFLOOD-FP 的经典 `.rain` 输入规范使用时间变化降雨率 mm hr⁻¹，并在时间步上插值；但项目当前使用的自定义 GPU/raster forcing 路径必须以本地源码为准，不能只凭经典 `.rain` 文档推断。

## 步骤

### WP33-A：原始产品识别

1. 对 E2/E1 使用的每个 IMERG 文件记录产品名、版本、Final/Early/Late、变量名、`units` 属性、填充值、scale/offset、时间戳语义和空间分辨率。
2. 识别“两片”究竟是相邻时间片、同一时间片的两个 tile、重复文件、不同产品版本，还是空间拼接。若不是相邻的两个 30 min 时间片，禁止直接用平均公式。
3. 统一 UTC 时间轴，检查重复、缺失、时段边界和文件覆盖；输出每个源文件的时间支持表。
4. 任选若干像元和若干强降雨时段，与 NASA Giovanni / 官方产品文档统计值进行独立量级核验；不能仅用区域总量自证。

### WP33-B：forcing 读取路径审计

1. 从 `net_rain.rain` 的 writer 一直追踪至实际 ACC rain-on-grid 或项目自定义降雨 kernel：文件格式、数据类型、空间/时间维度、单位、时间插值、内部 `dt` 乘法、缺测值处理。
2. 检查模型是读取 rate 还是 depth per step；检查动态雨量的时间戳是否位于区间起点、中心或终点。
3. 对 GPU 和 CPU 路径分别确认雨量实际体积计算方式，不能只检查预处理文件。
4. 对 `rain_total`、`net_rain`、`rain_m3` 的统计定义给出单位方程和对应代码位置。

### WP33-C：量纲与已知解小算例

建立不修改正式求解器的最小实验：

- 一个无空间梯度、无流出、无入渗的均匀小域；
- 施加已知恒定 rate，例如 10 mm/hr，运行 2 h；
- 期望累计降雨深度为 20 mm（按实际求解器变量的 SI 转换核对）；
- 另测试两个半小时率值 R1、R2，验证 1 h 累计为 `0.5*R1 + 0.5*R2` mm；
- 对齐模型 `dt`、输入 forcing knot 与记录输出，验证累计体积等于面积积分。

### WP33-D：SCS-CN 时序离散审计

1. 确认 CN=65 的来源：是实测率定、土壤/土地覆盖先验，还是仅一个诊断情景。不得把 65 当作已验证参数。
2. 核验采用的 SCS-CN 方程、初损系数 λ、CN 空间/季节条件、AMC/前期湿润状态、初始抽象和事件累计范围。
3. 若将事件累计降雨 P 转换为直接径流 Q，检查是否先计算累计 `Q(P_cum)`，再通过相邻时刻差分生成每个区间 `ΔQ`；禁止无依据地对每个半小时增量独立套用事件累计公式。
4. 检查求解器是否又执行 `infiltration`、`infinity`、`dist_inf` 或其他水损失。若 `net_rain` 已扣除损失，再启用同一物理损失会造成双重扣除；必须用输入输出账本证明没有重复计算。

### WP33-E：形成 forcing 裁决

分别归档：
- `LEGACY_E2`：历史旧输入，永远不覆盖；
- `RATE_SEMANTICS_CORRECTED`：只修正时间支持/单位；
- `CN65_RUNOFF_TRANSFORM`：在单位语义正确后单独评估 CN65 转换；
- 如有依据，再建立 `LOSS_MODEL_ALTERNATIVE`，但不得与单位修正混成同一个单因素试验。

## 交付

- `WP33_IMERG_TIME_SUPPORT_AND_UNIT_AUDIT.md`
- `WP33_SOLVER_RAIN_INPUT_PATH.md`
- `WP33_RAIN_KNOWN_SOLUTION_TESTS.csv`
- `WP33_SCSCN_TEMPORAL_DISCRETIZATION.md`
- `precipitation_forcing_contract_v2.yaml`
- `wp33_manifest.json`

## PASS 条件

- 源产品时间支持、变量单位、输出 rate/depth 定义完全闭合；
- 求解器内部累计雨量与外部积分在规定数值容限内一致；
- 无重复入渗/损失；
- 若仍存在不确定性，明确标为 `BLOCKED_SEMANTICS`，不得进入 WP34 的全事件比较。

---

# WP34：E2 降雨修正的物理响应与水文指标对照

**优先级：P0。依赖 WP33 PASS。类型：单因素水动力诊断。**

## 目标

确认 WP17R 的 corrected rainfall 是否使水位过程、洪峰时刻、洪水体积和空间淹没范围更接近可用观测；不要用 E_mass 单一改善宣称算法精度提高。

## 实验设计

在求解器二进制完全相同的前提下，对比：

- R0：历史 E2 原始雨量输入（只读复用历史结果，若有必要重跑必须标明新的 solver identity）；
- R1：WP33 通过的单位/时间支持修正，除降雨输入外其他输入完全相同；
- R2：如果 CN65 的损失转换与单位修正能拆开，则另做 CN65 敏感性诊断；若无法拆开，R2 不运行。

每一组都要核验 DEM、Bdy、run.par、初始场、摩阻、求解器二进制、评分代码、时间窗口和 HOO 算子哈希。任何一项不一致都不得标记为单因素对照。

## 评价指标

1. 水量：gross rain volume、net rain volume、边界流入/流出、初末储水、内部 ledger、外部 E_mass（仍按正式旧契约和未来契约并列报告）。
2. 水文：宁明/县城可用 WSE 或相对涨水过程、NSE_rise、RMSE_rise、峰值幅度、峰时差、涨水斜率、退水时间；数据不完整的指标标 `NOT_MEASURED`，不插值伪造观测。
3. 水动力：河段法向通量、河道蓄水、漫滩交换、最大水深、流速、湿润时长。
4. 空间：只有同一事件、同一 SAR 成像时刻和有效 footprint 的影像才能对比；不将 E1/GF-3 或其他事件影像错配到 E2。
5. 不确定性：对雨量产品、CN、成像时间和阈值的影响分开量化。

## 重要限制

- R1 结果是新的诊断版本，不回写 E2 正式指标。
- 若 corrected rainfall 让 E_mass 变小，但水位/SAR变差，必须如实报告；不得挑一个指标宣布成功。
- 不通过改变糙率补偿降雨输入差异。

## 交付

- `WP34_E2_RAIN_CORRECTION_HYDRO_RESPONSE.md`
- `WP34_R0_R1_METRIC_DELTA.csv`
- `WP34_RAIN_AND_MASS_LEDGER.csv`
- `WP34_RUN_COMPARABILITY.json`
- `wp34_manifest.json`

---

# WP35：WP12 20 成员流量集合的 forcing 一致性修复与重建

**优先级：P1。依赖 WP33；全量运行依赖 WP34 的 forcing 裁决。**

## 步骤

### WP35-A：清理数据契约而非历史结果

1. 将旧 20 个 WP12 run 标记为 `STALE_FOR_REVISED_RAIN_FORCING`，保留全部历史输出与哈希。
2. 为 20 个成员逐一记录 Q(t) 生成所用的降雨源版本、径流损失参数、模型 2D rain forcing 版本、边界文件哈希和运行二进制。
3. 明确 16/20 corrected Q 成员与 4/20 非 corrected 成员分别属于何种结构；不得只按文件名猜测。
4. 将 3/20 `upstream_at_48h != 206` 标记为违反既有锚定契约；核对是时间插值、时间轴、计算公式还是源成员不一致。不得手工覆盖数值。
5. 对 80703400 discharge 缺失建立显式 `MISSING_NOT_AVAILABLE` 记录。不得用邻站或平均值冒充该站实测。

### WP35-B：重建统一的成员集合

1. 对每个 Q(t) 成员，确保与其对应的 net-rain 使用相同降雨产品、时窗、CN/损失模型和空间掩膜。
2. 对 20 成员重新计算雨量总量、净雨体积、径流体积、峰值、峰时、到达时间和边界总入流。
3. 只有在控制体水量闭合和锚定契约均通过后，才进入模型运行。
4. 先运行 2–3 个代表性 smoke（低/中/高流量或结构端元），核验 solver binary 与输入哈希，再分批运行 240 h 全窗口成员。
5. 每个成员单独记录 GPU 号、运行耗时、rc、输出完整性、NaN/负水深、质量账本和输出哈希。

## 交付

- `WP35_WP12_MEMBER_FORCING_RECONCILIATION.md`
- `WP35_MEMBER_DEPENDENCY_LEDGER.csv`
- `WP35_REVISED_MEMBER_SUMMARY.csv`
- `WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv`
- `wp35_manifest.json`

## PASS 条件

- 每个 run 的 Q(t)、2D rain、时间窗和成员身份一致；
- 48 h 锚点符合预注册定义，或被显式标为不适用并说明；
- 所有缺失站点都有缺失标记；
- 不再把旧 rain 的 20 个 run 用作 corrected-rain 结果。

---

# WP36：贵港 B0/B1 求解器身份与 Q 来源的条件性边界诊断

**优先级：P1。与 WP35 可并行。**

## 当前允许的结论

- 历史 Windows PE solver 与 Linux CPU full-double solver 不同，Path A 继续 `BLOCKED_SOLVER_IDENTITY`。
- Path B 的 B0_CPU_CONTROL/B1_CPU 使用同一个 Linux CPU 二进制，因此两者内部可以比较边界缩放的相对响应。
- 其 WSE peak 约变化 −0.058 m、峰时相同，仅说明该特定 CPU、特定 336 h、特定边界缩放场景的响应；不是历史 GPU 结果，也不是独立验证。
- 单个 10500 m³/s 公报锚点、Q_PROVENANCE_INSUFFICIENT 和空间位置偏差不足以识别任意时变 B2 边界。

## 步骤

1. 追溯 10500 m³/s 的原始官方公报、站点、时间、单位、发布者、是实测还是水位流量关系推算值、评级曲线版本和适用水位范围。
2. 核查 Q 与同站 Z 是否统计依赖；若 Q 由 Z 推算，在依赖图中记录，不把两者当作独立观测。
3. 明确模型注入口、站点和边界断面的坐标、沿河距离、上下游关系及期间支流/闸坝/侧向输入。
4. 建立观测站 Q 到模型边界 Q 的 1D 转移关系：路由时滞、区间侧向来流、蓄泄变化；禁止把下游站单点 Q 直接当作边界 Q。
5. 只有取得足够的完整 Q(t) 或多个独立时间锚点，并能约束路由/侧向来流时，才重新审查 B2 可识别性。
6. 若来源不足，则保留 B1 CPU 诊断，B2 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`，继续其他工作。

## 交付

- `WP36_GUIGANG_Q_PROVENANCE_AND_BOUNDARY_TRANSFER.md`
- `WP36_STATION_BOUNDARY_GEOMETRY.csv`
- `WP36_B1_CPU_PAIR_DIAGNOSTIC.md`
- `wp36_manifest.json`

---

# WP37：贵港 Sentinel-1 的成像时刻、空间 footprint 与误差分区验证

**优先级：P1。依赖 SAR 原始元数据已可读取；与 WP35 并行。**

## 时间契约

当前校正后的成像时刻为 2024-09-12 18:42:22 CST，对应模型时间约 234.706 h。不得继续使用旧 228 h 或“峰值前 3 h”描述。

如果模型快照按整小时输出，必须同时评估 t=234 h 与 t=235 h。若有状态变量可在这两时刻之间插值，应在水深/水量状态上插值后再做阈值；不允许直接对两个 CSI 分数插值，也不能挑选分数更高的时间作为观测时刻。

## 步骤

1. 锁定原始 Sentinel-1 产品 ID、轨道方向、relative orbit、成像时刻、极化、入射角、处理级别和 geolocation/RTC 来源。
2. 生成 acquisition footprint 与模型 AOI 的严格交集；footprint 外像元标记 `UNOBSERVED`，绝不当作 dry。
3. 将永久水体、事件新增淹没、可能水体、layover/shadow、植被/城区不确定像元分开；固定一份主观测掩膜和不确定性掩膜。
4. 对 −19…−15 dB 的阈值结果并列保留，不以单一阈值最大化 CSI；评估阈值稳定性、区域分层和空间块不确定性。
5. 对 t=234、t=235 以及观测时刻夹逼结果，分别计算 CSI/IoU、POD、FAR、Precision、F1、Area Bias、边界距离和 FSS。
6. 输出 TP/FP/FN/TN 空间位置图，按主槽、漫滩、城乡、植被、永久水体和阴影分层统计。
7. 检查模型误差是整体过淹/欠淹、河槽错位、洪泛区连通错误、局部遮挡还是 DEM/排水结构缺失。
8. 对比 B0 和 B1 时，必须声明 B1 的 CPU solver identity；不得把 CPU 与历史 GPU 的 CSI 差异归因于边界条件。

## 交付

- `WP37_GUIGANG_S1_EXACT_TIME_VALIDATION.md`
- `WP37_S1_MASK_UNCERTAINTY.csv`
- `WP37_S1_FOOTPRINT_AND_QC.geojson`（如许可允许）
- `WP37_SAR_MODEL_CONFUSION_MAPS/`
- `wp37_manifest.json`

---

# WP38：南方五省区域参数化从“分区自由调参”转为“层级部分汇聚”

**优先级：P2。只做数据和方法设计，不开展大规模率定。**

## 参数体系

### 全域共享层

- 数值格式、时间推进、质量守恒和稳定性控制；
- 已验证的物理方程和单位契约；
- 通用 SAR 观测计算方法。

### 水文地貌类别层

按物理属性而非行政区划建立 classes：喀斯特山区、基岩山区、冲积宽谷、平原漫滩、城市排水、感潮河段等。类别要由 DEM/坡度/河网/地质/土壤/土地覆盖支持，不得凭地区名称手工指定。

### 区域/河段层

- 主槽宽度、床高、岸顶和断面曲线；
- 主槽糙率与洪泛区糙率；
- 产流/入渗参数；
- 城市排水结构和局部控制工程。

### 事件驱动层

- 降雨场、上游/侧向 Q(t)、下游水位、闸坝/泵站操作和初始状态。
- 事件强迫不可通过局部 Manning n 进行补偿。

## 方法

采用层级/部分汇聚思路，例如：

\[
\theta_{r}=f(\mathbf{x}_{r};\beta)+u_r
\]

其中 `x_r` 为土壤、地质、河宽、坡度、土地覆盖和城市化等物理特征，`β` 为跨区域共享关系，`u_r` 为有强收缩先验的局地偏差。

在现阶段样本不足时只生成先验范围和适用证据，不拟合 `β`，不分别自由调出宁明/贵港/久隆三套“最优值”。

## 验证设计

- Leave-one-event-out；
- Leave-one-basin-out；
- Leave-one-hydrogeomorphic-class-out；
- 有足够样本时再评估跨省迁移。

2025 年 CPPR 区域化研究显示，基于土壤/地质空间特征的条件概率区域化可以减少逐流域独立率定造成的参数斑块化；该研究是 RRI 降雨径流模型，不是对当前 LISFLOOD-FP 的直接精度保证，只借鉴其区域化方法学。

## 交付

- `WP38_REGIONAL_PARAMETER_HIERARCHY.md`
- `regional_parameter_schema_v2.yaml`
- `WP38_REGION_CLASS_EVIDENCE.csv`
- `WP38_TRANSFER_VALIDATION_PROTOCOL.yaml`
- `wp38_manifest.json`

---

# WP39：局部 1D–2D / SGC 原型的证据升级

**优先级：P2。CPU 小域为主，不改正式 CUDA。**

## 目标

把 WP13 的“架构可行、真实参数未识别”推进到可复核的断面水力学对照，不追求 E2 调参排名。

## 步骤

1. 选 3–5 个代表河段：窄于网格、约 2–3 格宽、宽于网格、弯道/汇流口、河槽-漫滩交换显著区。
2. 复核 C0 已烧槽 DEM 与独立 1D channel 的冲突；在 prototype 中明确 floodplain DEM 是否要移除 burn-in，防止同一河槽储水被 Raster DEM 和 1D channel 双重计入。
3. 给每个断面建立不确定性带，而不是单个“真实”断面。当前 109 断面均为遥感宽度与 DEM 派生河床，全部标记 `NOT_FIELD_SURVEYED`。
4. 建立 stage-area、stage-wetted-perimeter、stage-storage、stage-conveyance 曲线。
5. 比较 Raster 2D、SGC、Super-grid 1D channel + 2D floodplain；先使用解析/合成断面，再使用现场区域候选数据。
6. 逐时检查 1D–2D exchange flux 的守恒、岸顶溢流方向、正负通量、干湿切换、河道蓄水与洪泛区蓄水。
7. 进行断面参数上下界、河宽误差、床高误差和岸顶误差敏感性分析。
8. 记录 CPU 计算成本、通信开销和输出差异；不把 CPU 原型直接与历史 GPU 正式结果作精度胜负比较。
9. 若结构物/弯道/汇流口控制传播，应列为单独拓扑或局部结构问题，不让粗糙度参数代替。

## 交付

- `WP39_LOCAL_1D2D_CHANNEL_BENCHMARK.md`
- `WP39_STAGE_AREA_CONVEYANCE_CURVES.csv`
- `WP39_EXCHANGE_MASS_LEDGER.csv`
- `WP39_ARCHITECTURE_UNCERTAINTY.csv`
- `wp39_manifest.json`

---

# WP40：M2/M4 等效阻力模型的独立泛化复核

**优先级：P2。离线或小域，不改 CUDA。**

## 目标

解释 WP14 中 M2 的代数性质通过但 pattern-family 泛化不足，避免从 1/8 holdout 外推可用性。

## 步骤

1. 冻结 WP14 既有数据与 P1–P4 判据；原始 t50 与插值 t50 两列同时保留。
2. 核验 5 m fine reference 的收敛性；目前仅 4 个收敛例，不能把它们视为覆盖所有物理结构。
3. 为 SER、ANGLE、PARTIAL_WET、CHECKERBOARD、MIXED_ORIENTATION、FLOW_ROTATION、WET_DRY_FRONT 等 pattern family 建立严格 family-level split，不能把同一模式的轻微旋转版本随机拆到 train 和 test。
4. 对每个场景扫描完整正值 n 网格；保存 `Q(n)`、水位、流量、稳态残差和时间收敛轨迹。
5. 明确区分 `NO_CONVERGENCE_FINE`、`NO_CONVERGENCE_COARSE`、`INVALID_REFERENCE`、`SEARCH_RANGE_INSUFFICIENT` 和 `FAIL_MODEL_FORM`。未完成充分搜索时不得宣称不存在标量解。
6. 比较 M0 标量、M2 SPD 张量、M3 face conductance/porosity、M4 多通道闭合；所有模型用相同数据、相同目标和相同 holdout。
7. M2 必须满足 SPD、被动耗散、各向同性极限、旋转协变、共享面唯一通量、湿干连续性；这些性质通过只表示数学必要条件，不表示对真实地表有效。
8. 必须在未参与模型设计的 pattern family 和不同尺度上验证；若 holdout 仍失败，保留失败结论，不推进 CUDA。

## 交付

- `WP40_PATTERN_FAMILY_GENERALIZATION.md`
- `WP40_FULL_N_GRID_CONVERGENCE.csv`
- `WP40_FAMILY_SPLIT.yaml`
- `WP40_M0_M2_M3_M4_COMPARISON.csv`
- `wp40_manifest.json`

---

# WP41：跨区域/跨事件证据矩阵与下一轮裁定

**优先级：P2。综合裁定。**

## 步骤

1. 更新 Ningming / Guigang / Jiulong 事件矩阵；每条事件分别标注 forcing、boundary constraint、conditional diagnostic、independent validation、background。
2. 区分水文站、SAR、降雨、GloFAS、内部合成 benchmark 的证据等级。
3. 对贵港站继续采用：Q = `BOUNDARY_CONSTRAINT`；Z = `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`。同站 Q-Z 若存在 rating-curve 依赖必须记录。
4. 对未参与模型选择的 SAR 影像/区域或新事件，才保留独立空间验证角色；如果参与阈值或参数选择，相应降级为校准/条件诊断。
5. 对每个区域分别列出已约束参数、弱约束参数和完全未知参数；不生成无证据的全区最优参数集。
6. 提出下一轮是否可以开展受约束率定的证据需求和通过条件。

## 交付

- `WP41_MULTI_REGION_EVENT_EVIDENCE_MATRIX.md`
- `WP41_OBSERVATION_DEPENDENCY_GRAPH.json`
- `WP41_PARAMETER_IDENTIFIABILITY_GAPS.csv`
- `WP41_FINAL_ADJUDICATION.md`
- `wp41_manifest.json`

---

# 2. 依赖关系和连续执行顺序

```text
WP32 workspace freeze
  └── WP33 IMERG / net_rain / solver unit semantics
        ├── WP34 E2 corrected-rain hydro response
        └── WP35 WP12 ensemble forcing rebuild
              └── WP35 staged 240 h ensemble runs

WP32
  ├── WP36 Guigang Q provenance / B1 CPU diagnostic
  ├── WP37 Guigang SAR exact-time & footprint validation
  ├── WP38 regional parameter hierarchy
  ├── WP39 local 1D-2D / SGC benchmark
  └── WP40 M2/M4 pattern-family generalization

WP34 + WP35 + WP36 + WP37 + WP38 + WP39 + WP40
  └── WP41 cross-region/event adjudication
```

## 执行策略

- WP32 完成后，WP33、WP36、WP37、WP38、WP39、WP40 中没有数据依赖的只读/离线部分可以并行。
- WP33 没有 PASS 前，不启动新的 240 h corrected-rain production-like diagnostic。
- WP34 先完成少数代表性 smoke 和一个 matched full-window run，再决定是否扩展。
- WP35 先完成 20 成员数据/forcing 一致性重建；成员 run 可分批，不要求一次并发跑完。
- WP36 若缺少官方 Q 来源/多时点 Q(t)，则 B2 保持 BLOCKED，继续 WP37–WP40。
- WP40 不得因 M2 19/19 性质检查通过就实装 CUDA。
- 所有 run 需资源评估和 serial/limited-concurrency 调度，避免 GPU 争抢造成运行不可比较。

---

# 3. 正式决策门禁

| 对象 | 状态/条件 | 本轮处理 |
|---|---|---|
| 历史 E2 | 已发布旧协议结果 | 永远只读，不覆盖 |
| Corrected E2 | 新的 DIAGNOSTIC | 可以比较，但不能替代正式历史结果 |
| S11 | FAIL | 门限与公式不改 |
| S12 | LOCKED | 不执行 |
| E1 | SHADOW_ONLY | 不升级为盲测 |
| E3 | NOT_OPEN | 不读取或用于调参；保持独立 |
| WP06 | GATE_NOT_PASSED | 不启动 R1/R2 全尺度矩阵 |
| C0 | 参考几何 | 不改、不重烧槽 |
| CUDA ACC | 正式 solver | 不修改 kernel |
| Guigang B2 | 数据可识别性未满足 | BLOCKED，不运行 |
| M2/M4 | holdout 泛化不足 | 离线研究，不接入正式求解器 |

---

# 4. 完成标准与最终 Agent 行为

本轮视为完成的条件不是所有 WP 都 PASS，而是：

1. 所有可执行工作包都运行到可解释的终态；
2. 所有阻塞项有具体原因、依赖、解锁条件和替代工作；
3. 旧、新输入和输出均可区分和复现；
4. 所有模型 run 有完整 manifest、输入哈希、solver hash、运行终态和质量检查；
5. 174 项原有测试及新增测试的结果均如实记录；
6. 没有改变正式基线或门禁；
7. 输出一份综合报告，列出算法可继续推进的证据、不能推进的原因和下一批最小必要工作。

Agent 最终必须给出：

- `WP32_WP41_EXECUTION_STATUS.md`
- `WP32_WP41_DECISION_LOG.md`
- `WP32_WP41_GATE_INVARIANT.json`
- 所有 WP 独立 manifest
- 修改文件列表和工作区哈希清单
- GPU/CPU run 终态总表
- 测试命令、退出码和结果
- 下一轮 `READY / BLOCKED / NOT_JUSTIFIED` 清单

除非发生正式基线/门禁/数据安全等硬阻塞，否则不要在一个 WP 完成后整体停止。所有独立可执行任务完成后再做最终裁定；不自动提交或推送 GitHub。

---

# 5. 给 Agent 的启动指令

```text
请按 PLAN24_R2_WP32_WP41_next_execution_plan.md 执行。

继续使用当前 plan24-r2 分支，不创建 WP 专属分支。
执行模式为 CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE。

第一步执行 WP32：保护当前未提交工作区，建立新的文件哈希快照、run index 和正式门禁核验。禁止 reset、clean、覆盖或 stash 未经授权的文件。

随后优先执行 WP33：逐字段审计 IMERG V07 半小时率值、两个输入片的真实时间关系、net_rain.rain 的单位、LISFLOOD-FP 实际 rain-on-grid 读取路径、dt 积分和 SCS-CN 时间离散。NASA 半小时产品 mm/hr 语义与项目文件实际语义必须分别证明。只有量纲小算例通过，WP33 才能 PASS。

WP33 PASS 后执行 WP34：对历史 E2 和 corrected-rain 诊断结果做同求解器单因素对照，报告质量账本、水位过程、峰时、通量、蓄水和空间指标。历史 E2 永远不覆盖。

并行执行 WP36、WP37、WP38、WP39、WP40 中不依赖 WP33 的审计/离线部分。WP12 的 20 成员旧输出标记 stale，先修复 forcing 依赖、48h 锚点和缺站账本；WP33/35 门禁通过后再分批重建。

贵港 Q/Z 双重角色继续接受：Q=BOUNDARY_CONSTRAINT，Z=CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC。B2 只有取得可信多时点 Q(t)、rating-curve provenance 和站点到边界的水力转移约束后才允许重审。

SAR 必须按 2024-09-12 18:42:22 CST、t=234.706 h 对齐；至少比较 t=234 和 235 两个快照或有物理依据的状态插值。不得挑选 CSI 最大时刻或阈值。

不得修改 C0、R0、CUDA、正式输入哈希、历史 E2、S11/S12/E1/E3 门禁；不得宣称独立验证通过。不得自动 commit/push。

遇到任一 WP BLOCKED，写清依赖和解锁条件，然后继续所有无依赖任务。GPU run 必须跟踪到明确终态。全部可执行任务完成后，输出 WP32_WP41_EXECUTION_STATUS.md、总决策日志、manifest 和门禁不变量报告。
```

---

# 6. 本计划参考的公开方法和文档

1. NASA GPM, IMERG FAQ：半小时 IMERG 值为 mm/hr 的半小时代表性降雨率，半小时累计深度需乘 0.5 h。https://gpm.nasa.gov/resources/faq/how-intensity-precipitation-distributed-within-given-data-value-imerg
2. NASA Earthdata Forum, GES DISC 回复（2025）：IMERG half-hourly rate 不是半小时累计量；估计半小时累计量使用 rate × 0.5。https://forum.earthdata.nasa.gov/viewtopic.php?t=6811
3. LISFLOOD-FP User Manual v5.9.6：`.rain` 文件值为 mm hr⁻¹，并按时间插值。https://www.bristol.ac.uk/media-library/sites/geography/migrated/documents/lisflood-manual-v5.9.6.pdf
4. Sharifian et al. (2023), *LISFLOOD-FP 8.1: new GPU-accelerated solvers for faster fluvial/pluvial flood simulations*, GMD, DOI: 10.5194/gmd-16-2391-2023. https://gmd.copernicus.org/articles/16/2391/2023/
5. Rong et al. (2024), *GPU-Accelerated Urban Flood Modeling Using a Nonuniform Structured Grid and a Super Grid Scale River Channel*, WRR, DOI: 10.1029/2023WR036128. https://agupubs.onlinelibrary.wiley.com/doi/10.1029/2023WR036128
6. Sayama et al. (2025), *Parameter regionalization of large-scale distributed rainfall–runoff models using a conditional probability method*, Progress in Earth and Planetary Science, DOI: 10.1186/s40645-025-00691-w. https://link.springer.com/article/10.1186/s40645-025-00691-w
7. Do Xuan Khanh & Le (2026), *An uncertainty-aware framework for flood extent and depth mapping from Sentinel-1 SAR via multi-event calibration under limited reference conditions*, Environmental Research Communications, DOI: 10.1088/2515-7620/ae88de. https://iopscience.iop.org/article/10.1088/2515-7620/ae88de
8. Gao et al. (2026), *Validation of flood inundation modelling using multi-source SAR imagery*, Water Research 296, 125590, DOI: 10.1016/j.watres.2026.125590. https://doi.org/10.1016/j.watres.2026.125590
9. *Advancing Ensemble Streamflow Prediction Through Satellite-Based Precipitation Product and Model Parameter Uncertainty Quantification* (2025), DOI: 10.1029/2025MS004953. https://agupubs.onlinelibrary.wiley.com/doi/10.1029/2025MS004953

文献中的结果只用于支持方法设计，不代表其参数或精度可以直接移植到宁明、贵港或久隆。
