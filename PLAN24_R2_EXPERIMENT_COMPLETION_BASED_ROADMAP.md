# PLAN24-R2：实验完成制（Experiment Completion-Based）执行规范与下一阶段算法路线图

版本：2026-12-22  
适用分支：`plan24-r2`  
依据：用户提供的 WP32–WP41 执行结果、历史 WP05R–WP31 结果，以及截至 2026-12-22 的公开研究资料。  
目的：将研究阶段的执行逻辑从“指标达标才继续”改为“技术可执行则完成实验、完整报告正负结果”；同时保留生产系统严格准入制度。

---

## 0. 给 Agent 的总原则

本计划采用 **Experiment Completion-Based（实验完成制）**，而不是 Performance Gate-Based（效果门槛制）。

### 0.1 研究阶段的硬要求

只要一项实验在技术上可执行，Agent 就应完成其预先定义的研究范围，不得因为结果没有超过基线、指标变差、出现负面结果或某个候选方法没有优势而提前停止。

每个可执行实验必须尽可能交付：

1. 研究问题、假设、变量和对照组；
2. 代码实现或明确说明复用的实现；
3. 单元测试、数值测试和输入契约测试；
4. 预注册的完整实验矩阵；
5. 所有技术可执行的训练/求解/验证运行；
6. 全部指标、诊断量、误差条和计算成本；
7. 与基线及参考解的比较；
8. 正面、负面、无差异和不确定结果分析；
9. 失败场景、根因、剩余未知量及下一条替代路线；
10. 运行日志、SHA-256 manifest、环境、二进制、终态表和可复现命令。

### 0.2 什么不能成为停止研究的理由

以下情况不能单独作为停止后续研究的理由：

- 指标未超过 baseline；
- NSE、CSI、F1、RMSE 或 E_mass 未达到生产门限；
- 某个模型形式不如另一种；
- 参数敏感性很小；
- 某个区域暂时没有观测；
- 某个候选方案出现负面结果；
- 一个工作包的某条路径被技术阻塞。

遇到这些情况，应将结果归类并完成分析，再继续所有不依赖该阻塞的任务。

### 0.3 仍然必须遵守的实验有效性条件

实验完成制不等于可以忽略数值正确性。以下属于“结果能否被解释”的有效性条件，而不是模型效果优劣门槛：

- 输入单位、时间支持、坐标、数据语义必须明确；
- 比较实验必须保证对照变量定义正确；
- 不同求解器二进制不得伪装成单因素对照；
- 参考解必须有收敛证据；参考解无效时，实验结果可交付为 `REFERENCE_INVALID`，但不能用于精度结论；
- 质量守恒、数值稳定性、NaN、负水深、共享面通量等问题必须测量并报告；
- 对不满足正式质量门限的运行，仍可用于探索性分析，但必须标为诊断结果，不得进入生产。

如果某个实验的有效性条件不成立，Agent 应完成“问题定位、最小复现、可行替代方案、剩余阻塞”四项工作，并继续其他独立任务。

### 0.4 研究准入与生产准入分离

- **研究阶段：** 允许探索性方案、负面结果、失败算法、不同物理假设和未达生产门限的结果；以实验完整性为核心。
- **生产阶段：** 必须经过代码审查、输入许可审查、数值稳定性、质量守恒、独立事件验证、性能和运行可靠性审查；原 S11/S12/E1/E3 规则不得被研究分支自行改写。
- 任何研究结果不得自动成为正式模型默认配置。
- 研究分支的算法失败不等于研究失败；但生产候选必须有与用途相匹配的证据。

---

## 1. 最新 WP32–WP41 结果的事实基线

本节采用用户提供的执行结果，不代表本计划作者已直接读取服务器所有产物。

| 主题 | 用户报告的结果 | 当前应作的解释 |
|---|---|---|
| IMERG / E2 | 修正雨量后 E_mass 0.002465→0.001636，仍高于 0.001；县城 NSE 0.870→0.893，宁明 NSE 0.8755→0.8465 | 降雨变化显著影响结果，但不是所有站点同时改善；不能仅凭 E_mass 改善宣布输入/模型已正确 |
| CN65 | `BLOCKED_SEMANTICS` | 净雨/产流变换的时序语义没有闭合；这是降雨物理链的重要未决问题 |
| WP12 | 旧 20 成员标记 stale；新 19 个成员 240 h 运行完成 | 新集合比旧集合一致性更好，但需继续审计成员假设、锚点和水量账本；缺测数据不得补成实测 |
| Guigang B1 | 同一 Linux CPU full-double 二进制 B0/B1 配对；B1 Q 锚点缩放后 WSE 峰值差约 -0.058 m，峰时相同 | 这是同求解器 CPU 诊断；不能外推为历史 Windows/GPU 求解器结果，也不能从单锚点识别唯一完整 Q(t) |
| Guigang B2 | `BLOCKED_INSUFFICIENT_Q_PROVENANCE` | “唯一最优边界”不可识别；但可继续完成边界情景响应面/不确定性实验，不把它称作观测率定 |
| Guigang SAR | t=234.706 h；CSI 0.0746，阈值敏感 0.0493–0.0914；67.1% footprint 单元无变化图覆盖 | 需先分清有效观测区、未覆盖/不可判读区与真实干区；低 CSI 是诊断结果，不能直接归因于某个参数 |
| WP13 | 1D–2D/SGC 84 个 CPU 局部算例已复用；真实断面 0；交换质量闭合未证明 | 架构概念和参数响应已探索，耦合守恒与真实参数仍需完整研究 |
| WP14/WP40 | M2 性质测试通过但未实现；M3/M4 未完整求解；342 个正值 n 扫描中有 9 场景标量 oracle、9 场景模型形式失败、1 个参考无效；严格 family holdout 证据不足 | 不可因为 M2 性质通过而生产化，也不可因为部分场景失败而终止 M2/M3/M4 全部研究 |
| WP38/WP41 | 区域参数化只有设计；`independent_validation=0`，E3 NOT_OPEN | 可继续建立区域参数体系、开展诊断和研究；不能声称已完成跨流域泛化验证 |
| 软件质量 | 214 tests passed；分支提交 e9f0685 | 证明测试范围内的软件契约通过，不证明物理模型准确或生产准入 |

### 1.1 当前最重要的科学判断

当前研究不应该再被一个“单一性能门槛”牵着走。应当同时完成以下四条线：

1. 降雨率—累计量—净雨—产流—边界流量的一致物理输入链；
2. 1D 河道与 2D 洪泛区耦合的几何、通量和储水表达；
3. 粗网格异质地表的标量、方向性、面导通和多通道阻力闭合；
4. 多区域观测算子与参数区域化体系。

其中有些方法可能最终不适合生产，有些可能会得到负面结果；研究任务仍然应完成。

---

## 2. 证据等级与结果状态：统一词汇

禁止把 `PASS/FAIL` 同时用于“任务是否完成”和“模型效果是否达到目标”。

### 2.1 工作包状态

| 状态 | 含义 | 是否视为工作包已完成 |
|---|---|---|
| `COMPLETED_VALID` | 实验按定义执行，数据和数值有效 | 是 |
| `COMPLETED_NEGATIVE` | 实验完整，结果不支持假设或性能不优 | 是 |
| `COMPLETED_NO_DISTINCTION` | 方法差异小于可识别范围 | 是 |
| `COMPLETED_INCONCLUSIVE` | 实验执行完整，但证据不能区分假设 | 是 |
| `COMPLETED_REFERENCE_INVALID` | 实验完整暴露参考解无效；另附参考解修复/替代任务 | 是，但不能给精度结论 |
| `COMPLETED_NUMERICAL_FAILURE` | 运行按计划完成并复现数值失败，根因/范围已报告 | 是 |
| `BLOCKED_TECHNICAL` | 缺二进制、数据、授权、硬件等，已有最小复现和替代路径 | 当前路径完成阻塞裁定；其他路径继续 |
| `BLOCKED_EXTERNAL_EVIDENCE` | 缺外部证据，已明确所需证据和可做的情景研究 | 当前观测识别任务阻塞；情景实验继续 |
| `NOT_RUN` | 尚未执行 | 否 |
| `DEFERRED` | 明确暂缓，写明触发条件 | 不算完成 |

### 2.2 假设/方法结论状态

每个研究假设另用以下标签：

- `SUPPORTED_WITHIN_TESTED_DOMAIN`
- `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`
- `NO_IDENTIFIABLE_DIFFERENCE`
- `UNDERDETERMINED`
- `INVALID_REFERENCE`
- `NOT_TESTED`

例如：M2 可以是 `COMPLETED_VALID`（性质测试完成），而其泛化假设是 `UNDERDETERMINED`；二者不冲突。

### 2.3 每个实验的完成定义（Definition of Done）

一个实验只有在以下项目完成后才可标为 completed：

- [ ] 问题、假设、变量、对照、输出和预期诊断写入 experiment card；
- [ ] 所有输入有来源、时间、单位、CRS、空间支持和 SHA-256；
- [ ] 明确 solver binary/source commit/compiler/runtime/GPU/CPU；
- [ ] 所有可执行矩阵完成，无法运行的场景逐项记录，不得悄悄删减；
- [ ] 所有 run 达到终态，保存 return code、日志、快照、输出校验和；
- [ ] 计算预注册全部指标，不因指标差而省略；
- [ ] 提供原始指标、归一化指标、误差/不确定性与有效样本数；
- [ ] 对负面结果提供物理解释候选和不能下结论的边界；
- [ ] 与基线比较，但不把“必须超过基线”作为继续条件；
- [ ] 更新 decision log、status、manifest 和可复现命令；
- [ ] 标注是否可用于校准、诊断、独立验证或生产。

### 2.4 允许的停止条件

仅以下情形可以停止某个具体实验路径：

1. 法律、许可、凭据、数据安全或用户授权限制；
2. 硬件/软件/二进制客观不可运行，且已给出证据；
3. 参考解无效，且当前资源不能构建替代参考解；
4. 所需外部数据不存在或没有权限获取；
5. 实验将破坏正式基线或不可恢复的历史数据；
6. 用户明确要求停止。

即使该路径停止，也要继续执行所有不依赖它的任务。

---

## 3. 第一性原理：当前模型误差必须拆成四层

洪水模型输出可抽象为：

\[
Y = \mathcal{H}(\theta_{hyd},\theta_{geom},\theta_{rough},\theta_{struct};\,P,Q_{up},Q_{lat},Z_{down},S_0) + \epsilon_{num}
\]

其中：

- `P`：降雨强迫；
- `Q_up/Q_lat`：上游与侧向流量；
- `Z_down`：下游水位/控制条件；
- `S0`：初始储水状态；
- `theta_geom`：河宽、床高、岸顶、断面和网格表示；
- `theta_rough`：主槽与洪泛区摩阻；
- `theta_struct`：桥梁、堤防、涵洞、泵站、排水网络等；
- `theta_hyd`：水动力模型结构/方程近似；
- `epsilon_num`：离散误差、时间步、共享面通量、干湿处理等数值误差。

观测不是 `Y` 本身，而是通过观测算子：

\[
 y_{obs}=\mathcal{O}(Y;\,t_{obs},\,footprint,\,datum,\,support)+\epsilon_{obs}
\]

因此，下一阶段禁止直接以 `CSI` 或站点 `RMSE` 反向调一个 `n`。需要先确定差异来自输入、物理参数、模型结构、数值实现还是观测映射。

### 3.1 当前结果对应的因果链

1. IMERG 修正影响雨量/净雨和产流过程；
2. CN65 的时间语义未闭合，净雨时序仍不应视为最终物理输入；
3. 新 WP12 的流量成员应与同一降雨版本、同一流域控制体配套；
4. 贵港 B1 的同求解器 CPU 对照只识别边界缩放条件下的局部响应；
5. SAR 通过观测算子约束特定成像时间、footprint 和可观测像元，而不是整个模型域；
6. 1D–2D 耦合必须先解决河槽/洪泛区体积和接口通量守恒；
7. M2/M3/M4 要通过独立 pattern-family 测试，不以数学性质单测替代求解器实现验证。

---

## 4. 下一阶段工作包总览（WP42–WP56）

所有工作包均遵循实验完成制。下表中的“依赖”表示物理结果可解释所需的先决条件，不表示未达性能指标就停止。

| WP | 工作包 | 主要任务 | 依赖 | 交付终态 |
|---|---|---|---|---|
| WP42 | Research Completion Governance | 将连续执行协议升级为实验完成制状态机 | 无 | policy、schema、tests |
| WP43 | Rainfall–Runoff Semantics | 完成 IMERG、net_rain、CN65 及替代产流方法的量纲和时序语义 | WP33/WP17R | 已知解、全矩阵、对照报告 |
| WP44 | Corrected Forcing Event Ensemble | 建立一致降雨版本下的 E2 和 WP12 成员集合 | WP43 | 全成员 run/指标/质量账本 |
| WP45 | Rainfall & Runoff Uncertainty | 比较降雨产品和产流模型结构不确定性 | WP43 | forcing ensemble 和响应面 |
| WP46 | E2 Rainfall Impact Attribution | 对 R1 及站点相反响应做全量归因 | WP44 | 过程线、Pareto、空间分析 |
| WP47 | Guigang Boundary Scenario Completion | 完成 B1 诊断和边界情景响应面，不伪称唯一率定 | WP26/27/36 | 同二进制配对、响应面、限制 |
| WP48 | SAR Observation Operator Completion | 完成 S1/GF-3 的时空掩膜、不确定性和多指标分析 | WP29/37 | 多时相观测算子、空间误差图 |
| WP49 | 1D–2D Channel Coupling Prototype | 完成守恒接口、无双计河道体积的局部原型 | WP13/39 | 解析基准、CPU原型、守恒账本 |
| WP50 | M2/M3/M4 Closure Completion | 完成张量/面导通/多通道闭合算法及全部可行测试 | WP14/40 | 完整实现、family holdout、负面报告 |
| WP51 | Regional Parameterization Study | 建立物理类别层级和跨区域迁移诊断，不强行拟合区域系数 | WP38 | 特征、先验、敏感性与迁移报告 |
| WP52 | Multi-site Event Evaluation Matrix | 统一宁明/贵港/久隆的事件角色、数据与验证统计 | WP18/19/37/41 | 事件矩阵、指标矩阵、数据缺口 |
| WP53 | Parameter Identifiability & UQ | 做局部/全局敏感性、参数相关、可辨识性与预测不确定性 | WP44/47/48 | Jacobian/SVD/UQ报告 |
| WP54 | E3 Readiness Package | 完成盲验证数据流程与预注册，但不打开 E3 | WP52/53 | blind protocol、sealed manifest |
| WP55 | Integrated Research Synthesis | 综合对照全部候选方法并明确研究结论 | WP43–WP54 | 总报告、论文素材、路线裁定 |
| WP56 | Production Candidate Assessment | 仅评估研究产物能否进入生产候选，不自动升级 | WP55 | 生产候选审查报告 |

---

## 5. WP42：实验完成制治理规则落地

### 5.1 目标

把本文件的状态与 Definition of Done 写入项目，使 Agent 不再以“没有超过基线”作为停止理由。

### 5.2 实施

1. 检查当前 `CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE` 协议；
2. 新增 `RESEARCH_COMPLETION_POLICY.md`；
3. 新增 `experiment_status.schema.json` 或项目等价 schema；
4. 每个 experiment manifest 增加：`completion_status`、`hypothesis_status`、`evidence_role`、`validity_flags`、`blocked_reason`、`next_independent_tasks`；
5. 测试：`COMPLETED_NEGATIVE` 不阻止下游独立 WP；`BLOCKED_TECHNICAL` 自动释放非依赖任务；`PRODUCTION_CANDIDATE` 不能从研究指标自动生成；
6. 建立 work-package DAG，由依赖关系而不是简单编号决定执行顺序。

### 5.3 验收

- 负面结果可以完成工作包；
- 性能阈值不作为研究执行停止规则；
- 生产准入单独管理；
- 所有阻塞项有替代路径和继续任务清单。

---

## 6. WP43：降雨率—净雨—CN65 语义闭环

### 6.1 核心科学问题

IMERG 半小时产品是代表半小时的降雨率（mm/hr），不是每半小时累计深度。NASA GPM FAQ 明确建议将该率应用于整个半小时；半小时累计量为 `rate × 0.5 h`。IMERG V07 的 `precipitation` 变量单位为 mm/hr，时间支持是文件名/元数据标注的第一或第二个 UTC 半小时。参见：

- NASA GPM FAQ：https://gpm.nasa.gov/resources/faq/how-intensity-precipitation-distributed-within-given-data-value-imerg
- IMERG V07 FAQ：https://gpm.nasa.gov/sites/default/files/2025-02/FAQ%20for%20IMERG%20V07%20Applications%20Users_202502.pdf

若将两个连续半小时率转换为一小时平均率：

\[
R_{1h}=\frac{R_1+R_2}{2}
\]

若转换为累计深度：

\[
P_{1h}=0.5R_1+0.5R_2
\]

二者数值单位不同，不能混用。

### 6.2 必须完成的实现路径

**A. 原始降雨输入契约**

- 逐文件读取时间戳、UTC时间窗、变量名、units、scale/offset、fill value；
- 区分 `precipitation`、microwave-only、IR-only 等字段；默认主输入应使用文档推荐的完整 precipitation 字段，除非实验另有假设；
- 证明 48 个半小时 rate 片段积分等于对应 24 h 降雨深度；
- 对缺片、重复片、乱序、时间间隔缺口分别测试；
- 重采样到模型网格时分别核算像元面积权重前后的流域体积；
- 对时间重采样记录峰值削弱、雨峰扩散和零雨时段污染。

**B. LISFLOOD 输入读取路径**

- 审计 `.rain` 每行/每时间片的时间支持；
- 追踪求解器将 rate 转为深度的时间步积分位置；
- 建立单像元解析测试：恒定 1 mm/hr 运行 1 h，理论降雨深度 1 mm；0.5 h 应为 0.5 mm；
- 建立双时段测试：`R1=2 mm/hr`、`R2=6 mm/hr`，两个半小时累计应为 4 mm；
- 对动态 timestep、固定 timestep、跨雨段边界分别验证；
- 21 个已知解中 15 PASS、6 偏差的每个案例逐项完成原因归因，不因剩余偏差停止。

**C. CN65 语义和替代产流方法**

必须把 SCS-CN 视作事件总量关系，不得无说明地把 CN 直接解释成每个 timestep 的瞬时入渗率。

常见事件总量形式：

\[
Q(P)=\begin{cases}
0, & P\le I_a\\
\frac{(P-I_a)^2}{P-I_a+S}, & P>I_a
\end{cases}
\]

其中 `P` 为事件累计降雨、`Ia` 为初损、`S=25400/CN-254`（mm）为潜在最大滞蓄量（采用公制形式）。必须记录初损 `Ia` 取值假设、土壤水文组、前期湿润条件和事件重置规则。

完成至少四类可执行比较：

1. `CN_EVENT_TOTAL_ROUTED`：事件总径流深度由 CN 计算，再通过 Nash/单位线等方法形成时间过程；
2. `CN_CUMULATIVE_INCREMENTAL`：使用累计雨量 `P_cum` 计算累计径流 `Q(P_cum)`，每步增量为 `ΔQ=Q(P_t)-Q(P_{t-1})`，初损只能按事件规则处理一次；
3. `GREEN_AMPT` 或其他有明确土壤参数的物理入渗方案；土壤参数不明时采用情景区间，不伪造点值；
4. `NO_LOSS/RUNOFF_CONTROL`：作为水量上界/机制对照，不作为实际推荐值。

若当前代码实现的某条路径技术上不可执行，输出最小复现和阻塞证明，并继续其他可执行路径。

### 6.3 交付

- 21 个已知解逐例报告；
- rate/depth/flux 单位转换测试；
- 产流总量和逐步产流过程；
- 事件边界重置规则；
- 质量账本；
- CN/Green-Ampt/control 的输入响应和运行对照；
- 对 CN65 `BLOCKED_SEMANTICS` 的最终裁定，不要求必须“PASS”。

---

## 7. WP44–WP46：统一强迫集合、降雨影响归因与全过程对比

### WP44：新强迫版本

建立版本化 forcing：

- `F0_LEGACY_E2`：历史 E2，完全只读；
- `F1_IMERG_RATE_CORRECTED`：仅修正 IMERG 半小时率积分/聚合；
- `F2_RUNOFF_CN_EVENT`：F1 + 事件 CN 总量路由；
- `F3_RUNOFF_CN_INCREMENTAL`：F1 + 累计 CN 增量；
- `F4_GREEN_AMPT_ENSEMBLE`：F1 + 有来源范围的土壤入渗集合；
- `F5_RAIN_PRODUCT_ENSEMBLE`：可用降雨产品/误差成员，不把不同产品简单求平均。

每个版本必须生成 `rain_depth_total`、`net_rain_depth_total`、`runoff_volume`、空间累计图、时间过程、有效率和缺测掩膜。

### WP45：多源降雨及产流不确定性

完成：

- IMERG Final V07 与项目已有 ERA5/Open-Meteo 再分析驱动的同窗同单位比较；
- 若可获取，评估 FY-4A/区域融合产品，但无数据时明确 BLOCKED_EXTERNAL_EVIDENCE；
- 不把 ERA5/Open-Meteo 再分析称为实测；
- 有雨量站时做留站验证；无站时仅做产品间差异与水量范围分析；
- 生成事件累计、小时强度、雨峰时刻、空间重心、面积平均和子流域平均的全量统计。

### WP46：E2 响应归因

对可执行的 F0–F5 运行完整诊断矩阵。至少分析：

- `E_mass` 正式旧口径和内部账本（并列，不混写）；
- 宁明80704000、县城80704100完整过程线；
- 涨水量、洪峰值、峰时、退水时间、NSE、RMSE、MAE；
- 河段水位线、断面法向通量和存储；
- 若有有效 SAR 时间，计算空间指标及观测掩膜；
- 每个输入方案的 runtime 和数值稳定性。

对县城 NSE 改善、宁明 NSE 变差的响应，必须报告两站联合 Pareto 图和沿程水力原因，不得只挑改善站点。

性能不超过 F0 或正式门限，不影响实验完成状态。

---

## 8. WP47：贵港边界诊断——从单锚点扩展为场景响应面

### 8.1 角色约定

贵港站 80701600 保持：

- Q：`BOUNDARY_CONSTRAINT`；
- 同站 Z：`CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`；
- 不得称为独立站点验证。

继续核查 10500 m³/s 的日期冲突（门户 09-14 vs 站点配置 09-12 14:00）、Q 来源、评级曲线、是否由同一水位关系推算，以及站点与边界注入口的河道空间映射。

### 8.2 不把单个 Q 锚点冒充完整水文过程

B1 CPU 配对可用于同 Linux CPU full-double 求解器下的边界缩放响应分析；不得外推为历史 Windows/GPU 求解器的直接数值结论。

在数据允许的情况下，完成一个**情景响应面**，而非“唯一最优边界率定”：

- 幅值：若干预注册相对比例；
- 峰时：提前/滞后情景；
- 峰宽：窄峰/宽峰；
- 过程形态：三角、分段线性、区域化水文过程；
- 体积：保持相同体积与改变体积两种实验。

若单点 Q 只约束某一时刻，则幅值锚定与形状参数需分别报告可辨识性。不得用同一观测选择自由度后再称其为独立验证。

### 8.3 全部可执行实验完成

- B0/B1 同 CPU 二进制配对；
- 多种 B1 情景；
- 统一对照评分；
- 若能获得原 Windows 二进制运行环境，补充 Path A；
- 若不能，明确 `BLOCKED_SOLVER_IDENTITY`，继续 Path B 及情景研究。

---

## 9. WP48：SAR 观测算子完整研究

### 9.1 观测掩膜

每景影像必须区分：

1. `OBS_WATER_CONFIDENT`；
2. `OBS_NONWATER_CONFIDENT`；
3. `OBS_AMBIGUOUS`；
4. `OBS_NO_COVERAGE_OR_INVALID`。

第 3、4 类不得计为 dry pixels。所有指标报告实际有效样本数和有效面积比例。

### 9.2 时间匹配

- 使用产品准确成像时刻及 acquisition time；
- 模型输出若没有精确时刻，优先重跑该时刻输出；
- 只能对连续状态变量（水深/水位）进行物理一致的时间插值，再形成水体判别；不允许插值 CSI 或直接挑最高 CSI 时间；
- 记录轨道方向、极化、入射角、处理级别、配准误差和有效 footprint。

### 9.3 阈值与空间指标

对阈值/分类器做完整敏感性研究，至少统计：

- CSI/IoU、POD、FAR、Precision、F1；
- Area Bias、面积比；
- Boundary Distance/HD95；
- FSS/多邻域尺度评分；
- 按河道、农田、植被、城市、阴影/叠掩区域分层的指标；
- spatial block bootstrap 或等价空间不确定性区间。

贵港当前 67.1% footprint 无变化图覆盖必须明确列入 NoData/unknown，不得把它当作无洪水区域。

### 9.4 研究完成规则

低 CSI、强阈值敏感性或影像不适用均是有效研究结果。继续完成误差空间归因和适用条件分析，不因指标低而终止 SAR 路线。

---

## 10. WP49：1D–2D / SGC 局部耦合原型

### 10.1 首要问题：河槽体积不能被 1D 和 2D 重复表示

C0 DEM 已烧槽。若增加独立 1D channel 而仍让 2D channel cells 保留同一河槽储水/输水，则可能发生容量或通量双计。

必须在架构层明确：

- 哪些 channel cells 从 2D floodplain domain 排除或如何扣除对应体积；
- 1D 断面的床高、宽度、岸顶和水位—面积关系；
- 1D reach 的上下游连接与汇流节点；
- 1D channel 与 2D floodplain 之间的交换界面；
- 交换流量的方向、符号、限幅和 wet/dry 行为。

### 10.2 守恒接口

构建 1D–2D 交换项 `Q_cf`，每个时间步必须做到 1D 出流与 2D 入流严格反号、同值。检查：

\[
\Delta V_{1D}+\Delta V_{2D}-V_{external}=\epsilon_{coupling}
\]

对静水、涨水、漫顶、退水、干湿切换、支流汇流和弯道连接分别做解析或高分辨率参考测试。

### 10.3 架构比较

完成当前 Raster 2D、SGC、Super-grid 1D channel + 2D floodplain、以及其他可执行的混合表达比较。

指标包括：水量守恒、断面 A/P/R/K、洪峰传播、河槽储水、漫滩交换、计算成本和几何数据需求。

目前真实断面数量为 0，因此所有本地原型必须标注 `PARAMETER_UNIDENTIFIED`。不因某种架构在 CPU 合成算例表现较好就宣称其对 E2 最优。

---

## 11. WP50：M2/M3/M4 等效阻力闭合完整研究

### 11.1 现有证据的解释

- M1 对角闭合丢失交叉项，当前证据不支持将其作为通用方法；仍保留失败结果。
- M2 的 SPD、被动性、旋转协变、各向同性极限等性质测试通过，只证明这些数学性质，不证明它能重现细网格水动力。
- M3/M4 尚未完整求解，继续完成其可执行实现和对照。
- WP40 的 1 个 `INVALID_REFERENCE` 场景需要修复参考解或作为无精度结论案例保留。
- 9 个 scalar-oracle 场景和 9 个 `FAIL_MODEL_FORM` 场景均应保留，不能挑选性删除。

### 11.2 算法候选

按仓库既有定义推进，不擅自改写 M3/M4 语义：

- M0：标量 Manning `n_eff`；
- M1：对角方向性 `n_x/n_y`；
- M2：对称正定阻力张量；
- M3：面导通/输水孔隙率闭合；
- M4：多通道/多孔隙闭合。

### 11.3 测试矩阵

所有可执行候选都要完成：

- uniform isotropic；
- parallel stripes；
- serial stripes；
- checkerboard；
- rotated patterns；
- partial wetting；
- dry/wet transitions；
- multiple depths/slopes/discharges；
- non-square patterns；
- topology/connectivity changes。

必须按 `pattern_family` 分组切分 train/validation/holdout，不能让同一几何图案的旋转或平移版本跨集合泄漏。

### 11.4 除拟合误差外的物理指标

- discharge error；
- stage/WSE spatial RMSE；
- hydrograph timing；
- total volume error；
- face flux continuity；
- energy dissipation/passivity；
- rotational covariance；
- isotropic limit；
- dry/wet stability；
- unseen family generalization；
- runtime/memory cost。

所有候选完成后再比较，不允许“当前 M2 不好，所以不做 M3/M4”；M2/M3/M4 的研究结果可以均为负面，但实验必须完成。

---

## 12. WP51–WP53：区域参数化、事件矩阵与可辨识性

### 12.1 区域化不等于每个区域自由率定

共享的是物理方程、数值算法和变量定义；变化的是由真实地貌、水文、土壤、城市排水和河道结构决定的参数场。

建议的层级：

1. 数值参数：全域统一；
2. 河道几何/主槽糙率：河段或河道类型；
3. 洪泛区糙率：土地覆盖/植被/建筑类型；
4. 产流与入渗：土壤、岩性、喀斯特、前期湿润状态；
5. 城市排水：管网、泵站、闸门和涵洞；
6. 下游控制：潮位、回水和水工结构；
7. 事件驱动：降雨、上游流量、初始状态。

### 12.2 当前只能建立区域先验，不应强行拟合 β

WP38 目前只有启发式区域分类，soil/karst、drainage、tidal 缺失。当前 independent_validation=0。

所以 WP51 应完成：

- 特征数据目录与缺失矩阵；
- 宁明、贵港、久隆及未来区域的水文地貌属性描述；
- 每个参数的物理范围、来源和证据等级；
- 分层参数结构和 partial pooling 方案；
- 留一事件/留一流域验证协议的模拟测试；
- 对缺资料参数输出范围，不生成虚假的单点“最优值”。

如果以后观测足够，再使用层级贝叶斯/混合效应/区域化回归估计共享关系；目前只做可辨识性设计与敏感性排序。

### 12.3 事件角色

- `FORCING`：驱动输入；
- `CALIBRATION`：参与参数/边界选择；
- `CONDITIONAL_DIAGNOSTIC`：在已约束输入条件下观察输出；
- `INDEPENDENT_VALIDATION`：未参与任何参数、边界、时间或阈值选择；
- `BACKGROUND`：背景资料；
- `SYNTHETIC_REFERENCE`：合成/解析基准。

贵港 80701600 Q/Z 继续允许双重角色：Q 为 `BOUNDARY_CONSTRAINT`，Z 为 `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`。不能为了追求形式独立而丢弃资料；但不得将同一 Z 的回代评价称为独立验证。

### 12.4 可辨识性分析

构建输出向量：

\[
\mathbf y=[Z_{gauge}(t),Q_{section}(t),A_{inund}(t),CSI,FSS,V_{storage},t_{peak},\ldots]
\]

对参数向量做局部 Jacobian、SVD 和相关性分析，识别：

- 哪些参数对现有观测几乎无敏感性；
- 哪些参数对输出产生相似响应；
- 哪些组合可辨识但单独参数不可辨识；
- 哪些观测算子增加了新的独立信息。

如果参数不可辨识，输出等效参数集合和不确定性，不强行产生唯一最优参数。

---

## 13. WP54：E3 盲验证准备

E3 当前保持 `NOT_OPEN`。本工作包只完成流程和密封资产准备：

- 明确事件进入盲验证的条件；
- 冻结模型版本、数据处理、观测算子、指标定义和参数；
- 建立 sealed manifest；
- 明确由谁保管真值和何时揭盲；
- 禁止从 E3 数据泄漏到参数、阈值、时间对齐、空间配准的选择。

本计划不授权打开 E3。是否开启由用户另行决定。研究其他事件/诊断案例不受 E3 未打开影响。

---

## 14. WP55：综合研究裁定

对所有方法使用统一表格：

| 方法 | 实现状态 | 数值有效性 | 参考解有效性 | 训练表现 | 验证表现 | Holdout | 生产适用性 | 失败/未知 |
|---|---|---|---|---|---|---|---|---|

必须分别给出：

- “实验完成了吗？”
- “当前假设是否得到支持？”
- “是否可解释？”
- “是否能泛化？”
- “是否可以进入生产候选？”

禁止将这五个问题压缩成一个 PASS/FAIL。

---

## 15. WP56：生产准入与研究结果隔离

只有用户明确授权后，才可以将研究候选移入生产候选。生产审查至少包括：

1. 代码审查、依赖和许可证审查；
2. GPU/CPU 一致性和求解器身份；
3. 数值稳定性、守恒、干湿处理和共享面通量；
4. 正式质量门限；
5. 多事件、跨区域独立验证；
6. SAR 观测误差和水文观测角色审查；
7. 性能、内存和运行可靠性；
8. 可回滚、版本锁和数据追踪。

研究阶段可出现 `COMPLETED_NEGATIVE`，但不得自动转为生产候选。S11/S12/E1/E3 原门禁继续保持，任何修订必须走独立的预注册/授权流程。

---

## 16. Agent 连续执行方式和调度依赖

### 16.1 默认执行模式

`CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE`

- 一个 WP 失败，不停止整个计划；
- 一个 solver binary 路径阻塞，继续同 solver 可做的配对和其他路径；
- 缺少真实断面，继续解析/合成/不确定性原型，但不能声称参数已识别；
- SAR 不可用，继续其他站点/场景；
- E3 未开，继续历史诊断和盲验证准备；
- 性能没有超过 baseline，仍完成剩余矩阵。

### 16.2 建议并行关系

**并行组 A：** WP42 + WP43（语义和治理）；WP48（SAR观测算子）；WP51（参数本体/数据缺口）；WP54（E3流程准备）。

**并行组 B：** WP44/WP45/WP46（强迫与降雨响应）；WP47（贵港边界场景响应面）；WP50（M2/M3/M4）；WP49（1D–2D守恒原型）。

**汇总组：** WP52/WP53，依赖前述输出；WP55 综合裁定；WP56 只作生产候选评估。

如果 GPU 资源冲突，按 GPU 时间预算排队，而不是删去某个研究方法。CPU/offline/synthetic 可执行任务先继续。

### 16.3 实验队列管理

每次 Agent 循环：

1. 读取 `STATUS.md`、decision log 和 DAG；
2. 找到所有依赖已满足且状态不是 completed 的 WP；
3. 对每个 WP 判断是否技术可执行；
4. 执行可执行任务；
5. 阻塞任务写 `blocked_reason`、复现证据、替代路径；
6. 自动调度所有与阻塞无依赖的任务；
7. 对后台作业轮询到终态；
8. 完成每个任务后写报告、manifest、测试；
9. 直到所有可行任务完成或明确需要用户决策。

### 16.4 不得自作主张的边界

- 不修改历史 E2/C0 及其哈希；
- 不修改正式评分脚本、S11/S12 门限；
- 不解锁 E1/E3；
- 不把历史 Windows/GPU solver 与不同 Linux CPU solver 的输出当作单因素比较；
- 不覆盖或清理用户未提交工作区；
- 不自动 commit/push/merge，除非用户单独授权；
- 不将原始数据、许可未知的派生数据推送公共仓库。

---

## 17. 本轮交付结构

建议每个 WP 统一输出：

```text
reports/plan24_r2/WPxx_<NAME>.md
reports/plan24_r2/WPxx_<NAME>_RESULTS.csv
reports/plan24_r2/WPxx_<NAME>_DIAGNOSTICS.csv
reports/plan24_r2/WPxx_<NAME>_RUN_TERMINALS.csv
manifests/plan24_r2/wpXX_manifest.json
config/experiments/plan24_r2/wpXX_matrix.yaml
```

并更新：

- `reports/plan24_r2/STATUS.md`
- `reports/plan24_r2/P24R2_DECISION_LOG.md`
- 全局 DAG / experiment registry
- 测试
- SHA-256 清单

大体积运行栅格、原始 SAR 和许可不明数据仍按项目数据管理规则处理，不直接进入公开 Git。

---

## 18. 给 Agent 的总启动指令

```text
从现在开始，本项目研究阶段采用 Experiment Completion-Based。

请先阅读：
PLAN24_R2_EXPERIMENT_COMPLETION_BASED_ROADMAP.md
PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md
以及当前分支的 STATUS.md、P24R2_DECISION_LOG.md。

核心规则：
1. 不以是否超过 baseline、是否达到 CSI/NSE/RMSE/E_mass 性能目标决定是否继续实验。
2. 任何技术上可执行的研究路径，都应完成代码实现、测试、预注册矩阵、训练/求解、完整指标、负面结果分析和报告。
3. 某个路径技术阻塞时，记录复现证据、阻塞条件和替代方案，继续全部不依赖该路径的工作。
4. 区分实验完成状态、科学假设结论、数值有效性和生产准入；不得用一个 PASS/FAIL 替代。
5. 所有后台 run 必须追踪到成功/失败/明确终态；不得把“启动”报告为“完成”。

按 WP42–WP56 的依赖 DAG 连续推进：
- 优先闭合 IMERG rate -> rain depth -> net rain -> runoff -> model forcing 的量纲和时间语义；
- 完成 CN event-total、incremental CN、Green-Ampt 和 control 方案的可执行对照；
- 用统一 corrected forcing 重建 E2/WP12 成员并做完整响应归因；
- 完成贵港 B1/B2 情景响应面，但不得把单点 Q 锚称为唯一真实边界；
- 完成 SAR 真实成像时刻和有效观测掩膜下的全指标分析；
- 完成 1D–2D 耦合守恒原型及 M2/M3/M4 全方法对照；
- 完成区域参数体系和参数可辨识性研究，但无观测约束的参数不得伪造唯一值；
- E3 只做密封预注册，不得打开。

实验结果无论正面、负面、无差异或不确定，都必须完成交付。

生产边界：
不得修改正式 C0/E2 历史数据、正式评分、S11/S12 门限、E1/E3 状态、CUDA 正式内核；不得自动 commit/push/merge；不得清理用户工作区；不得公开许可未知的大数据资产。

持续执行，直至所有可执行 WP 完成，或每个剩余阻塞均有明确外部依赖和复现证据。最后输出全局总报告、DAG 状态、所有 run 终态、完整指标矩阵、负面结果总结、剩余阻塞、manifest 和测试结果。
```

---

## 19. 关键文献和官方资料（用于研究设计，不代表本项目已验证）

1. **IMERG 半小时降雨率语义**：NASA GPM FAQ 指出 IMERG 每个半小时值以 mm/hr 表示，通常假设该率适用于整个半小时；半小时累计量应率值乘以 0.5 h。  
   https://gpm.nasa.gov/resources/faq/how-intensity-precipitation-distributed-within-given-data-value-imerg
2. **IMERG V07 文档**：`precipitation` 变量单位 mm/hr，半小时时间窗及变量说明。  
   https://gpm.nasa.gov/resources/documents/imerg-v07-technical-documentation
3. **Larnier et al. (2025), WRR**：将半分布式水文模型与 1D Saint-Venant 河网模型耦合，用 SWOT WSE 同化估计来流、有效河床和空间糙率；论文指出仅凭测高观测反演多种参数是病态问题。 DOI: 10.1029/2024WR038455.  
   https://doi.org/10.1029/2024WR038455
4. **Rong et al. (2024), WRR**：GPU-Accelerated Urban Flood Modeling Using a Nonuniform Structured Grid and a Super Grid Scale River Channel；给出 1D channel + 2D floodplain 与 channel/floodplain 显式连接思路。 DOI: 10.1029/2023WR036128.  
   https://doi.org/10.1029/2023WR036128
5. **Viero & Valipour (2017), Advances in Water Resources**：二维自由表面流中的方向性阻力和代表性面积（REA）亚网格表达。 DOI: 10.1016/j.advwatres.2017.03.007.  
   https://doi.org/10.1016/j.advwatres.2017.03.007
6. **SWOT-Fitted River Bathymetry (2026), GRL**：强调先去除传感器/空间代表性偏差，再对河床施加 DEM 和最小水深约束修正。 DOI: 10.1029/2026GL125708.  
   https://doi.org/10.1029/2026GL125708
7. **Mesh elevation modifications and upstream boundary adjustment (2026), Hydrological Sciences Journal**：将网格几何修正和上游边界调整作为糙率率定的替代/补充路线，强调不要让粗糙率承担所有误差补偿。 DOI: 10.1080/02626667.2026.2669185.  
   https://doi.org/10.1080/02626667.2026.2669185
8. **SCS-CN 方法背景**：SCS-CN 是事件累计降雨—直接径流关系，CN 不应未经时间分配/状态约定就被当作瞬时入渗率。示例参考手册：  
   https://www.fest.polimi.it/reference/infiltration.html

---

## 20. 本路线的最终原则

研究阶段的正确问题不是“这个算法有没有超过 baseline”，而是：

- 假设是否被完整检验？
- 结果是否可复现？
- 正/负结果能否由物理机制解释？
- 哪些条件下算法成立，哪些条件下不成立？
- 失败是数值实现、参考解、数据输入还是模型形式？
- 是否有替代路径可以继续研究？
- 结论能否迁移到另一个流域或事件？

生产阶段才回答“它是否满足正式发布和业务使用要求”。

**因此，WP06 的 GATE_NOT_PASSED 不应终止 M2/M3/M4 研究；WP40 的 holdout 失败不应终止闭合方法研究；WP34 某个站点变差不应终止降雨修正研究；WP47 的观测资料不足不应终止边界情景分析。它们都应作为完整实验交付。**

同时，不能把研究完成等同于科学假设成立，更不能把局部成功等同于生产可用。该区分是本项目后续所有算法研发的基本纪律。
