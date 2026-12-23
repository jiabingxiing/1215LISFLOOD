# PLAN24-R2：WP57–WP70 第一性原理算法推进路线图

**版本**：1.0  
**日期**：2026-12-23  
**适用分支**：`plan24-r2`  
**研究制度**：Experiment Completion-Based；Production Qualification 独立准入  
**依据**：WP42–WP56 执行汇报、P24-R2 现有门禁与历史决策记录，以及截至 2026-12-23 可检索的公开研究。

---

## 0. 本计划的核心目的

WP42–WP56 已经完成了大规模研究矩阵，但结果没有支持“现有模型已可生产”或“某个新闭合已普遍成立”。当前最重要的科学结论是：

1. E2 历史降雨存在约 2 倍的时间语义错误；修正显著改变了模型响应，但尚未使 S11 通过，也没有同时改善两个水文站。
2. 单个贵港 Q 锚点不能识别完整边界过程。即使 6 条边界过程均满足同一个指定时刻流量，峰时与总入流量仍有很大差异。
3. 50 m 二维栅格无法普遍表达细尺度河道/地表异质性；1D–2D 河道耦合原型已证明数值接口可做到机器精度级质量闭合，但真实断面与双计问题仍未解决。
4. M0 标量、M1 对角方向模型、M2 张量、M3 面导通与 M4 多通道模型均未获得跨异质场景的普遍泛化证据。M2 还有已定位的实现缺陷，不能把当前失败当成其理论失败。
5. SAR 数据可成为重要空间约束，但贵港 S1 现有 CSI 很低、FAR 很高，且 67.1% footprint 单元没有变化检测覆盖；当前无独立验证样本。
6. 部分池化依赖先验正确性；先验错配会使其比局部拟合更差。现阶段不具备拟合南方五省区域参数回归系数的真实观测基础。

因此，本阶段不再以“找出一个同时改善所有指标的参数组合”为目标，而应形成可审计的多模块物理模型：

**降雨率 → 产流/入渗 → 上游及侧向流量过程 → 1D 河道输水与储水 → 2D 洪泛区传播 → SAR/水文站观测算子 → 不确定性与可辨识性。**

本计划将可执行研究分为 WP57–WP70。每个工作包的验收依据是实验是否按预注册方案完整实施、结果是否可复现、负面结果是否分析充分，而不是指标是否超过旧基线。

## 1. 当前证据基线与必须保留的结论

### 1.1 WP42–WP56 关键事实（来自用户提供的执行报告）

| 项目 | 当前结果 | 解释边界 |
|---|---|---|
| 测试 | 274 passed | 证明测试覆盖范围内的软件契约成立，不等于物理模型验证通过 |
| E2 降雨 | 旧 IMERG 处理约 2 倍偏差；修正后 C0 rain_total 116.95 mm、CN65 net 35.46 mm | 需继续完成 CN65 的时间分配和产流语义；旧 E2 必须保留 |
| E2 指标 | E_mass 0.002465→0.001636；县城 NSE 0.870→0.893，宁明 NSE 0.8755→0.8465 | 不能只报告改善站点；两个站的响应方向相反 |
| 评分口径 | 亚小时 knot 的官方 row-sum 可能错误积分 mm/h；示例官方 0.307597、rate-integral 0.001847 | 历史 scorer 不覆盖；未来指标必须版本化并采用时间积分 |
| 贵港边界 | 6 条曲线满足同一个 Q(230 h)=10500 m³/s，站点峰时 212–281 h，总入流量相差 2.13 倍 | 单锚点不足以识别完整 Q(t) |
| 贵港 SAR | CSI 0.068–0.084、FAR 约 0.92；67.1% footprint 单元没有变化图覆盖 | 需按逐 run 洪水阶段与有效观测掩膜解释，不是独立验证 |
| 1D–2D | 局部接口原型残差约 7.28e-11 m³ | 仅证明原型接口数值守恒；不证明真实断面/交换参数正确 |
| M0–M4 | M4 在 MOSAIC 有局部通过；严格 holdout 证据不足；M2 实现有缩放/非对角项缺陷 | 不能将缺陷实现的失败等同于理论失败 |
| 区域化 | 合成测试中正确先验部分池化有效，错误先验会恶化 | 当前没有真实独立验证数据，不能拟合区域 β |
| 盲验证 | E3 NOT_OPEN，承诺哈希已封存 | 不读入、不试算、不用于选择模型或观测算子 |

### 1.2 不允许回写的历史结论

- 历史 E2、旧 WP12、旧评分器结果永久保留；新物理输入与新指标只能使用新 run ID 和版本化 evaluator。
- S11 仍为 FAIL，S12 仍为 LOCKED；E1 仍为 shadow-only；E3 仍为 NOT_OPEN。
- `master`、C0 8 项正式输入哈希、生产 CUDA、官方历史评分脚本不得被本计划自动修改。
- 任何 `COMPLETED_VALID` 只表示其 manifest/运行/报告符合工作包完成契约，不代表假设成立、结果能解释、能泛化或可生产。

## 2. 第一性原理：下一轮要解决的方程链

### 2.1 降雨率到降雨深度

IMERG half-hourly `precipitation` 是代表半小时的降雨率，单位 mm/hr。对区间长度 \(\Delta t_i\)（小时），累计降雨深度应为：

\[
P=\sum_i R_i\Delta t_i.
\]

如果两个连续半小时率值 \(R_1,R_2\) 要形成一小时平均率，则：

\[
\bar R_{1h}=\frac{R_1+R_2}{2},\qquad P_{1h}=\bar R_{1h}\times 1h.
\]

对不规则时步/缺片，不得简单按行求和或无条件取相邻两个值平均；必须根据文件时间戳、半小时支持区间、UTC 时间和缺测掩膜按区间积分。

### 2.2 降雨深度不等于净雨深度

模型输入的面源有效降雨应由产流/入渗模型产生：

\[
r_e(x,y,t)=\mathcal H\big(P(x,y,0:t),\,S_0,\,\theta_{soil},\,LULC,\,\text{karst},\ldots\big).
\]

事件型 SCS-CN 的累计直接径流常用形式为：

\[
S=\frac{25400}{CN}-254\quad (mm),\qquad
Q_d(P)=\begin{cases}
0,&P\le I_a,\\
\frac{(P-I_a)^2}{P-I_a+S},&P>I_a.
\end{cases}
\]

对于时间序列，至少应由同一事件累计曲线生成单调的累计径流，再计算非负增量 \(\Delta Q_{d,i}=Q_d(P_i)-Q_d(P_{i-1})\)。但这仍是事件累计方法，不自动等价于连续的土壤水分、入渗和产流状态模型。事件切分、初始损失、前期含水量和事件重置必须显式定义。

### 2.3 产流到河网边界

对每个无测站子流域，需明确：

- 面雨量 → 有效降雨；
- 有效降雨 → 子流域径流体积；
- 子流域径流 → 汇流过程线；
- 过程线 → 河网节点/边界位置；
- 河网传播 → 测站位置的 Q(t)。

测站与模型注入口不重合时，不得把测站同一时刻流量直接当作边界同一时刻流量。应考虑两者之间的传播、侧向汇入、河道储水和取样时刻。

### 2.4 1D 河道与 2D 洪泛区的控制体守恒

一维河道连续方程可抽象为：

\[
\frac{\partial A}{\partial t}+\frac{\partial Q}{\partial x}=q_{lat}+q_{ex},
\]

其中 \(A\) 为过水面积，\(Q\) 为纵向流量，\(q_{lat}\) 为支流/侧向来流，\(q_{ex}\) 为与 2D 洪泛区之间的交换流量。2D 洪泛区必须获得等值反号的交换通量。全局控制体需满足：

\[
\Delta V_{1D}+\Delta V_{2D}
=V_{in}-V_{out}+V_{rain}-V_{loss}
\]

接口代码残差接近机器精度仅证明数值交换配对；仍需证明几何分区、交换位置、堤顶/岸顶和储水分配在物理上合理。

### 2.5 粗网格阻力闭合

细网格局部地表结构粗化后，目标不是找到一个“最好的静态 n”，而是寻找能近似细网格参考关系的闭合算子：

\[
\mathbf q_{eff}=\mathcal G(h,\nabla\eta,\theta,\phi_{wet},\mathcal C),
\]

其中包含水深、能量坡降、流向、湿润比例和子网格空间结构。非标量闭合必须满足旋转协变、非负耗散、湿干连续和共享面通量一致。若单元局部闭合无法表达串联/非局部连通结构，应评估多通道或邻域耦合，而不是继续增加任意自由参数。

## 3. 前沿文献给出的方向与适用边界

### 3.1 SCS-CN 的时变产流问题

Wang & Chu (2023), *A Modified SCS Curve Number Method for Temporally Varying Rainfall Excess Simulation*, Water 15(13), 2374. DOI: 10.3390/w15132374。

研究指出传统/基于 SMA 的 SCS-CN 在时间变化雨强的径流超量模拟上有结构局限，提出 MCN-TVR，将累计径流和土壤水分记账联系起来；在其案例中，对短于汇流时间的降雨事件，传统 SMA-CN 对直接径流模拟表现不足。此文支持“必须研究 CN 的时序化实现”，不意味着其参数可以直接迁移到明江。

### 3.2 1D–2D 超网格河道

Rong et al. (2024), *GPU-Accelerated Urban Flood Modeling Using a Nonuniform Structured Grid and a Super Grid Scale River Channel*, Water Resources Research. DOI: 10.1029/2023WR036128。

提出将河道中心线/断面作为独立 1D 表示，将洪泛区保持为 2D 网格，并处理河道—洪泛区显式交换；论文包括 GPU 实现。该研究证明这种架构值得借鉴，但其源码与当前项目 CUDA ACC 并非同一实现。不能把文献的 GPU 能力视为当前分支已具备。

### 3.3 河宽/河床不确定性

Nguyen et al. (2026), *Quantifying uncertainty in flood predictions due to river bathymetry estimation*, HESS 30, 183–202. DOI: 10.5194/hess-30-183-2026。

其 Waikanae 案例发现河宽估计误差对河床推断与洪水预测不确定性的贡献较大，随后为流量、坡度；作者建议资源受限时优先获取对预测影响更大的河宽和流量资料。案例结论不可直接当作宁明的敏感性排序，但支持 WP08 的断面宽度研究。

### 3.4 SWOT/河网反演的可辨识性

Larnier et al. (2025), *Estimating Channel Parameters and Discharge at River Network Scale Using Hydrological-Hydraulic Models, SWOT and Multi-Satellite Data*, Water Resources Research 61, e2024WR038455. DOI: 10.1029/2024WR038455。

论文明确指出仅凭水面高程同时反演流量、河床和摩阻是病态问题，需引入水文模型上游流量先验、空间/时间正则和多源观测。该结论直接支持本项目先明确降雨—径流—边界，再开展 WSE 同化；不能用一景 SAR 或稀疏 SWOT 独自反演全部参数。

### 3.5 SAR 观测不确定性

Gao et al. (2026), *Validation of flood inundation modelling using multi-source SAR imagery*, Water Research, 15 May 2026. DOI: 10.1016/j.watres.2026.125590。

使用 GF-3 与 Sentinel-1 验证二维洪水范围，并做参数敏感性；该 Nanyang 案例报告其模型中 hydraulic conductivity 比 Manning roughness 更敏感。这里只能借鉴多源 SAR 验证和变量敏感性设计，不能据此认定贵港/宁明的入渗参数必然最敏感。

Khanh & Le (2026), *An uncertainty-aware framework for flood extent and depth mapping from Sentinel-1 SAR via multi-event calibration under limited reference conditions*, Environmental Research Communications 8, 075024. DOI: 10.1088/2515-7620/ae88de。

提出用多事件校准提高 Sentinel-1 阈值稳定性，并明确指出其仅有两个标注事件且来自同一洪水季，尚不足以证明广泛空间迁移。这支持本项目采用跨事件阈值稳定性评估，但不要单事件挑阈值。

Sadana et al. (2026), *Validation of the open-source hydrodynamic model SFINCS on historical river floods at the global scale*, HESS 30, 5491–5520. DOI: 10.5194/hess-30-5491-2026。

其全球实验中，模型化流量驱动的平均 CSI 低于观测流量驱动；论文也指出永久水体掩膜错误会人为增加虚警、降低命中率，卫星观测对快速洪水/植被覆盖有漏检风险。模型、地区和卫星产品不同，因此数值不能作为本项目目标值，但其证据支持优先改善流量输入和观测掩膜。

### 3.6 城市排水/涵洞耦合

Oberauer et al. (2026), *Methodological approaches for numerical integration of culverts in 2D surface models in urban flood analysis*, Journal of Hydrology 665, 134728. DOI: 10.1016/j.jhydrol.2025.134728。

对 terrain opening、显式 1D culvert、短 1D sewer 元件以及仅允许漫顶的表示进行情景比较，报告不同处理对水深、流量时序和体积平衡有明显影响。支持久隆未来把涵洞/排水作为结构元素研究，而不是用地表糙率代替。

### 3.7 跨流域可微水文模型

Chai et al. (2026), *A differentiable Xin’anjiang model incorporating transfer learning for cross-basin flood prediction under data scarcity*, Journal of Hydrology 679, 136321. DOI: 10.1016/j.jhydrol.2026.136321。

该研究用 18 个安徽流域、663 场洪水事件评估可微新安江模型和迁移学习。它支持未来在多流域事件积累后研究物理约束区域迁移；其数据量远高于当前宁明/贵港/久隆证据，不能据此立即训练区域网络。

## 4. 新工作包总体安排

| WP | 名称 | 核心交付 | 可并行性 |
|---|---|---|---|
| WP57 | 证据与指标合同复核 | 结果血缘、评分器 v0/v1 区分、观测角色/运行索引 | 首先执行 |
| WP58 | 降雨率—累计雨量—净雨语义闭环 | 单位测试、时间积分、CN 增量、SMA 状态合同 | WP57 后 |
| WP59 | 产流模型结构对照 | CN event、SMA-CN/MCN-TVR、Green-Ampt、概念水文模型对照 | WP58 后；合成可先行 |
| WP60 | 降雨/产流/边界的因果响应矩阵 | 正确强迫下分因素实验、完整传播时窗、两站响应 | WP58/59 后 |
| WP61 | Q(t) 可辨识与站点—边界传递 | 单锚点零空间、河道传播和边界响应面 | WP57 后，可与 59 并行 |
| WP62 | SAR 时空观测算子 | 有效观测掩膜、洪水阶段、概率掩膜、指标区间 | WP57 后 |
| WP63 | 1D–2D 河槽原型第二轮 | 无双计、显式交换 Q、真实不确定断面、全控制体守恒 | WP57 后 |
| WP64 | M2 正确实现与验证 | 修复缩放/非对角项、旋转协变和正耗散 | WP57 后 |
| WP65 | M3 面导通闭合 | 面级导通、方向/湿润状态和多尺度基准 | WP64 定义并行 |
| WP66 | M4 多通道闭合 | 连通图/并联-串联路径、pattern-family 全矩阵 | WP64/65 后 |
| WP67 | 阻力模型统一比较 | M0–M4 统一训练/验证/holdout、消融和误差分解 | WP64–66 后 |
| WP68 | 观测设计与参数可辨识性 | Jacobian/SVD/Fisher 信息、观测组合与信息增益 | WP60–67 结果可逐步汇入 |
| WP69 | 区域参数化与迁移 | 分层先验、部分池化风险、留一流域/事件验证协议 | WP57 后可做设计，拟合需数据 |
| WP70 | 综合归因与研究/生产隔离裁定 | 跨 WP 证据矩阵、负面结果、后续论文/生产候选清单 | 最后 |

---

## 5. WP57：证据、结果与评分合同复核

### 目标

将 WP42–WP56 的 712 个 run manifest、WP50 内部闭合终态、关键 CSV、两类 E_mass 口径、SAR 时相和边界曲线统一到一个证据索引，防止“同名指标不同语义”再次混用。

### 步骤

1. 对 `cb27440` 及工作区实际 HEAD 核实本地、origin、master 关系；不得假定报告中的 SHA 一定是当前 HEAD。
2. 保护工作区，不 reset/clean/stash，不覆盖未提交产物。
3. 生成 `WP57_EVIDENCE_LINEAGE.csv`：每个结果追踪到原始输入、run id、solver SHA、配置 SHA、evaluator 版本和观测角色。
4. 生成 `METRIC_CONTRACTS.yaml`，分别记录：历史官方 evaluator、时间积分诊断 evaluator、未来 E3 evaluator。历史值不回写。
5. 检查所有亚小时/不规则 knot 流量与降雨字段：统一用时间间隔积分，不得使用单位速率行求和。
6. 将所有 `COMPLETED_VALID` 转译为技术完成状态，另设 `hypothesis_status`、`interpretability_status`、`generalization_status` 和 `production_status`。
7. 验证 E3 commitment 文件和哈希；不得打开 E3 数据。

### 交付

- `WP57_EVIDENCE_LINEAGE.csv`
- `WP57_METRIC_CONTRACT_AUDIT.md`
- `config/experiments/plan24_r2/metric_contracts.yaml`
- `manifests/plan24_r2/wp57_manifest.json`

### 完成定义

所有已有结果都可以追溯到对应 solver/input/evaluator；历史值和新诊断口径并列保留；无法追溯项标为 `PROVENANCE_INCOMPLETE`，不得自动删除。

## 6. WP58：降雨率—累计雨量—净雨闭环

### 目标

把 IMERG `mm/hr` 到 `.rain` 文件，再到求解器累计入水量的链路做成可单元测试、可独立复核的物理契约；并拆开“降雨单位修正”与“产流方法修正”。

### 步骤

1. 选取原始 IMERG granule，逐文件解析时间戳、半小时支持区间、字段名称、单位、NoData、质量标志和版本。
2. 构造解析合成序列：常数率、单脉冲、两片不同强度、缺片、非连续片、跨 UTC 日期、闰日/事件边界。
3. 对每个像元与 AOI，按 `rate × interval_hours` 做保守积分；比较半小时、小时、3h、6h、日累计量。
4. 逐行追踪 `.rain` 写入和求解器读取：确认 time knot 解释、单位、插值、端点包含关系、模型时间步积分及空间单位转换。
5. 构造已知解析解：常数降雨 10 mm/hr 持续 0.5 h 应产生 5 mm；脉冲/间断序列应精确回收预期累计深度。
6. 分开记录 raw rain、effective rain、infiltration/loss、runoff excess，不得把 CN 净雨再作为原始雨量输入后重复扣减损失。
7. 对 CN-SMA/事件累计 CN，测试事件起止、初损、前期湿润、事件重置、累计径流增量非负和总体水量守恒。
8. 对亚小时 knot evaluator，保留旧 `12_evaluate.py` 结果；增加版本化时间积分诊断，不能静默修复历史评分器。

### 完成定义

单位/时间支持/积分/求解器读取路径每一环都有独立测试；任何 6 个契约偏差要么修复，要么以原因、影响和适用范围归档；不要求 CN65 相对旧基线表现更好。

## 7. WP59：产流结构对照（不把 CN65 当作真值）

### 目标

研究南方湿润、季风、喀斯特与土壤异质条件下不同产流结构的适用范围，建立多结构集合，而不是用一个 CN 值覆盖所有地区。

### 比较结构

- R0：现有正确单位的降雨直接输入/当前净雨基准（按其真实含义标识，不冒充物理产流模型）。
- R1：事件累计 CN，逐时间步取累计径流增量。
- R2：SMA-CN / MCN-TVR 类时间变化产流。
- R3：Green-Ampt 入渗，显式使用饱和导水率、湿润锋吸力、含水量亏缺和初始水分。
- R4：一个可获得数据支持的概念水文模型（如 XAJ/GR4H/Nash 汇流组合）；若数据不足则完成合成与结构实验并记录外部阻塞。
- R5：喀斯特双路径/快速地下通道的结构敏感性情景，只作为结构研究，不把缺少岩性/土壤资料的参数当实测。

### 步骤

1. 先用合成雨型覆盖短历时暴雨、多峰雨、长历时雨、间歇雨、前期湿润/干燥状态。
2. 用相同总雨量、不同雨强时间分布，检查模型是否产生物理合理的径流峰值和时滞。
3. 在相同土壤参数下，与 Green-Ampt 或解析/高分辨率参考结果对照；参考模型自身不守恒或不收敛时标为 `INVALID_REFERENCE`。
4. 检查产流体积、峰值、峰现时间、退水时间、累计入渗、初始/最终土壤蓄水。
5. 做参数范围扫描和结构不确定性，不用两站水位反向自由率定所有产流参数。
6. 如果取得 E2 2026-07 实测雨量计档案，加入独立雨量验证；若没有，保持 `BLOCKED_EXTERNAL_EVIDENCE`，不能用 ERA5/Open-Meteo 作为观测真值。

### 完成定义

每种可执行结构都有完整雨型矩阵、参数来源、质量账、敏感性和负面结果；不以某个模型最好为停止条件。

## 8. WP60：正确强迫下的 E2 因果响应矩阵

### 目标

把“降雨输入”“净雨模型”“上游边界”“洪泛区损失”拆成可归因因素。

### 试验设计

冻结 C0 几何、R0 主槽/洪泛区糙率、下游边界、solver、评分窗口和站点观测算子；先做 CPU 可复现的缩短窗口，再按预算做全事件诊断。

至少包括：

- 雨量处理语义：旧历史 rain（仅作基线）/正确 rate-integral；
- 产流结构：R1/R2/R3/R4 中可执行候选；
- 边界过程：固定基准、物理约束的不同 volume/peak/time/width 成员；
- 单因素与必要的两因素交互，不做无约束联合优化。

### 指标

- 两站水位相对涨水曲线、峰值、峰时、涨水/退水斜率；
- 入流、侧向流、降雨、损失、出流、储水的独立 ledger；
- rate-integral E_mass 与历史官方 E_mass 并列；
- 关键河段法向通量与 0.5–1 km 传播剖面；
- SAR 只有在时间/掩膜契约满足时作为条件性空间诊断。

### 完成定义

完成预注册矩阵中所有可执行成员；所有指标完整输出；对站点指标反向变化进行分解；不强求一个方案同时优化全部指标。

## 9. WP61：边界过程可辨识性与站点到模型边界的传递

### 目标

解释 44 条 Q(t) 在同一锚点下仍产生巨大峰时和体积差异，并研究从贵港站/水文站到模型边界的正确映射。

### 步骤

1. 对每条 Q(t) 计算锚点值、体积、峰值、峰时、涨水宽度、退水尾部、累计差异。
2. 以 `Q(t*)` 单点条件为例，显式展示时序函数剩余自由度；生成同锚点不同体积/不同形状的曲线族。
3. 建立边界点—站点之间的河网连接图，核实真实河道中心线、坐标冲突、河段长度、支流和入流位置。
4. 对站点到边界的传递加入 1D routing/storage/侧向汇流，而不是时间点直接等同。
5. 贵港 10500 m³/s 日期冲突和 Q 来源/评级曲线不充分必须保持标记；没有原始来源不解锁 B2。
6. 用水量范围、降雨—径流先验和传播时间约束边界曲线，不用单点锚点自由缩放整条 hydrograph。
7. 比较不同边界函数族：Nash/gamma、三角形、分段幂函数、观测过程线（若可获得），报告结构不确定性。

### 完成定义

形成可辨识参数数目、不可辨识方向、边界响应面和外部证据需求；若仍无法唯一确定 Q(t)，结果仍算完整研究，不强制输出所谓唯一最优边界。

## 10. WP62：SAR 时空观测算子升级

### 目标

使每张 SAR 影像只约束其真实成像时刻、真实覆盖区域和可观测地表，避免低 CSI 被误读为纯模型误差。

### 步骤

1. 对每景 SAR 固定 UTC 时间、北京时间、轨道方向、极化、入射角、产品级别、地形校正、配准误差和 footprint。
2. 建立永久水体、事件新增水、非水、不可观测四类，特别区分植被、城市、雷达阴影、叠掩和水体边缘。
3. 对“67.1% footprint 无变化图覆盖”的单元，标记为 `UNOBSERVED`，不得当作干地。
4. 对 44 条模型 hydrograph 分别计算影像时刻相对于各自峰时的阶段：pre-peak/rising/near-peak/recession。不得对整个矩阵统一叫“退水期”。
5. 234.706 h 的影像时刻使用相邻模型状态进行水深状态插值或输出精确时刻；不得在 CSI 指标之间插值代替空间状态插值。
6. 生成 SAR 概率/置信掩膜与阈值族；阈值选择不以某个水动力 run 的 CSI 最大化为目标。
7. 输出 CSI、IoU、POD、FAR、Precision、F1、面积偏差、Boundary distance、FSS；所有指标在有效观测 mask 上计算。
8. 分层报告河道、开阔洪泛区、城市、植被、坡地和永久水体结果。
9. 用空间块 bootstrap 或相关长度尺度处理像元空间相关，不把百万像元当作百万独立样本。

### 完成定义

每景影像都有完整的成像—模型时刻映射、可观测 mask、阈值区间、分区指标和不确定性；低 CSI/FAR 如实保留，不作为单一停机理由。

## 11. WP63：1D–2D 河道—洪泛区原型深化

### 目标

从“接口数值守恒”推进到“真实几何与交换关系物理正确”。

### 步骤

1. 先用解析矩形/梯形断面、已知水位—面积—湿周曲线验证 1D 河道求解。
2. 建立河道/洪泛区互斥控制体：对 C0 已烧槽格点做体积归属，避免 2D DEM 与 1D channel 重复存储/输水。
3. 明确 2D channel mask、中心线、1D 断面沿程插值、岸顶高程、 bankfull 状态和交换连接面。
4. 输出每个接口每步的 `Q_exchange`、累积交换体积、正反方向和控制体 residual；不能只有最终总质量差。
5. 测试涨水越岸、退水回流、局部漫顶、支流汇入、干湿重连、出口边界和极端流量。
6. 比较 Raster 2D、Sub-grid channel、Super-grid/1D channel–2D floodplain，不按宽度单一阈值自动决定模型；按断面可辨识性、河道弯曲、侧向流和横向流动需求分类。
7. 用河宽/河床/岸顶的区间先验做几何集合，明确全部 109 断面为遥感宽度+DEM 派生、无实测断面。
8. 仅在 CPU full-double 参考环境做完整原型；保持生产 CUDA 不变。形成独立接口模块，待有充分证据后再讨论 GPU 移植。

### 完成定义

完成解析基准、接口交换曲线、局部真实地形案例、误差分解、算力成本和几何不确定性；若真实参数不可识别，标记 `PARAMETERS_UNIDENTIFIED`，不声称真实案例已改进。

## 12. WP64–WP67：M2/M3/M4 闭合模型研究

### WP64：修正 M2 实现

1. 回溯 M2 conductance square-root scaling 与 off-diagonal 项失效的原因。
2. 建立各向同性退化、旋转 0/15/30/45/90 度协变、SPD、非负耗散、零坡度零通量和湿干极限解析测试。
3. 先用合成张量直接验证通量，再连接细网格反演，不允许只验证矩阵正定。
4. 同时保留错误实现历史结果作为 `IMPLEMENTATION_DEFECT`，不得回写旧结果。

### WP65：M3 面导通/输水孔隙率

1. 定义网格界面的方向导通系数，明确与 cell-centered n 的关系。
2. 比较串联/并联、斜向、棋盘、随机斑块、通道断裂和多尺度连通。
3. 在同样的细网格参考解下校准局部闭合，训练/验证/holdout 按 pattern family 分组。
4. 输出湿润面积、界面流量、通量方向、耗散和储水，不能只比较最终总流量。

### WP66：M4 多通道/图连通闭合

1. 将细网格水流路径抽象为局部连通图或多个并联/串联通道。
2. 比较图连通参数化与标量/张量/面导通模型的表达能力。
3. 研究路径断连、瓶颈、连通阈值、不同水深下路径激活和方向旋转。
4. 在保留计算复杂度的同时，记录图规模、构建时间、运行时间和内存。

### WP67：M0–M4 统一比较

1. 同一组 fine reference、同一数值容差、同一时段和同一 pattern family 重新比较。
2. 严格划分训练、validation、holdout 家族；旋转后的同一基础图案不得跨集合泄漏。
3. 将“reference invalid”“not converged”“model-form error”“implementation error”“range insufficient”分别记录。
4. 做外推测试：未见过的方向、斑块尺度、糙率对比度、坡度、水深和 wet fraction。
5. 交付模型适用域图谱，而不是只给一个总体排名。
6. 不修改正式 CUDA ACC。若某闭合稳定且在多个家族上表现出物理一致性，再形成独立 GPU 移植提案。

## 13. WP68：多观测参数可辨识与实验设计

### 目标

解释为什么单站/单锚点存在参数补偿，哪些新观测最能减少不确定性。

### 步骤

1. 定义低维参数组：产流参数、上游 Q 参数、河宽/断面尺度、主槽糙率、漫滩阻力、下游边界参数。
2. 对输出特征建立统一向量：站点水位时序/峰时、SAR 面积/边界、断面通量、蓄水量。
3. 计算有限差分或可用自动微分 Jacobian；对量纲标准化后做 SVD。
4. 输出秩、奇异值、参数相关性、局部敏感性和近似不可辨识方向。
5. 设计数据增加的价值：新增一个水位站、一个流量时序、一条实测断面、一个 SAR 时相或一组雨量站，分别能约束哪些参数。
6. 不把 WP53 合成数据的 0.045% 不确定性椭圆结论直接当成真实案例结果；必须用真实数据误差模型重新计算。

### 完成定义

形成参数可辨识矩阵和“最有信息增益的外部数据需求清单”；若某些参数仍简并，报告需要冻结其中一个或新增观测的具体原因。

## 14. WP69：区域参数化与跨区域迁移

### 目标

共享统一物理方程与数值机制，但允许河道/地表/产流参数依照水文地貌差异变化；避免每个区域独立自由率定。

### 步骤

1. 保留已有 7 层参数本体；明确数值参数共享、河道参数按 reach、地表阻力按 landcover/水深、产流参数按 soil/geology/karst、局部结构按 asset、边界按 event。
2. 将当前启发式 DEM/WorldCover 类别标记为候选标签，不当作已验证水文地貌分类。
3. 在合成数据上研究 pooling strength、错误先验、混合先验、鲁棒层级模型和 out-of-domain 检测。
4. 设计 `no pooling / partial pooling / robust partial pooling / mixture-of-experts` 对照。
5. 若真实事件不足，不拟合真实区域 β；只生成数据需求和参数可辨识计划。
6. 未来必须进行 leave-one-event-out 与 leave-one-basin-out；同一站点边界数据参与驱动时，不可再作为独立验证。
7. 对宁明、贵港、久隆分别保留物理专题：河道/山区产流、大河与洪泛区、城市排水/涵洞/泵站/潮位。

### 完成定义

输出参数空间层级、先验来源、池化失败条件、迁移评价协议和缺失资料清单；没有独立事件时，状态保持 `DESIGN_ONLY` 或 `SYNTHETIC_VALIDATED_ONLY`。

## 15. WP70：综合研究裁定

形成跨 WP 报告，至少回答：

1. 降雨率与净雨变换是否在数值和物理语义上闭合？
2. 上游/侧向边界的可辨识程度如何？
3. 1D–2D 模型是否在所有控制体上守恒，真实参数是否有证据？
4. M0–M4 各自在哪些 pattern family、流态和湿润状态下有效？
5. 哪些参数可以共享，哪些必须局部化，哪些因缺观测不可辨识？
6. SAR 低 CSI/FAR 中多少来自模型、输入、时间阶段和观测掩膜？
7. 哪些负结果已经充分研究，哪些仍因缺少外部证据未能研究？
8. 研究成果是否有候选进入生产评估？即使无候选，也应明确证据缺口。

---

## 16. 运行与资源管理规则

### 16.1 Experiment Completion-Based

- 不因 NSE、CSI、RMSE、E_mass 不优于基线而停止独立研究路线。
- 可执行矩阵必须实际完成并追踪到终态；仅生成配置或启动后台 job 不算完成。
- 失败必须分类：输入错误、单位/时间语义错误、求解器身份不一致、参考解无效、不收敛、搜索范围不足、模型形式不足、实现缺陷、观测缺失。
- 一个 WP 阻塞时，继续所有无依赖关系的 WP。
- 不以事后修改门限、插值规则、样本划分或指标定义来把失败变成通过。

### 16.2 实验有效性条件仍然严格

以下不是性能门槛，不可放宽：

- solver binary SHA、编译配置和输入身份；
- 参考解质量和收敛；
- 单因素对照仅改变预注册变量；
- 时间积分、单位和时区契约；
- 共享面通量和 1D–2D 交换守恒；
- 数据角色/数据泄漏与 SAR 有效覆盖掩膜；
- 完整 run terminal state、manifest 和日志。

### 16.3 GPU 运行

- 先 CPU/synthetic 验证，再申请 GPU；不自动占用 GPU 0/1 或其他用户进程。
- 运行批次需要明确 GPU、并发、显存、预计输出体积和 checkpoint。
- 所有后台任务必须跟踪至 `SUCCESS/FAILED/KILLED` 等明确终态。
- 不得仅依据 `returncode=0` 判定物理模拟有效；需检查输出长度、NaN、质量账本、配置与 run_manifest。

### 16.4 数据/版本保护

- 不覆盖旧 E2、旧 WP12 和历史 evaluator。
- 新 rain、new runoff、new boundary、new solver、new observation operator 使用独立 run ID 和哈希。
- 原始 IMERG/SAR/DEM/商业数据按许可和大小留在受控数据资产，不因轻量 manifest 许可就公开原始派生栅格。
- 本计划默认不 commit/push/merge；先交付报告和 manifest，提交由用户另行决策。
- E3 保持 NOT_OPEN；承诺哈希在仓库外另行保存。

## 17. 推荐执行调度

### 第一批：WP57、WP58、WP61、WP62（可并行）

这批以数据和合同核验为主，不需要全面 GPU。

### 第二批：WP59、WP63、WP64（并行研究）

- WP59 进行产流结构对照；
- WP63 完成局部 1D–2D 交换/双计原型；
- WP64 修复并重新验证 M2，不依赖 WP59 的模型效果。

### 第三批：WP60、WP65、WP66

在 forcing 语义稳定后开展完整因果矩阵；同时完成 M3/M4 和 pattern family 研究。

### 第四批：WP67、WP68、WP69

整合阻力闭合比较、参数可辨识性和区域化方案。

### 第五批：WP70

综合总结；E3 仍不开放。

若某个子项因外部数据缺失被阻塞，应记录最小复现、替代合成实验和解锁条件，不能因此停止其余工作。

## 18. 给 Agent 的启动指令

```text
请先完整阅读：
PLAN24_R2_WP57_WP70_first_principles_roadmap.md
PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md

继续使用 plan24-r2，不创建 WP 专属分支。
采用 CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE。

先保护工作区和所有未提交资产；禁止 reset/clean/stash/覆盖。
按 WP57–WP70 依赖关系连续执行。

本轮研究的验收方式是 Experiment Completion-Based：
所有技术上可执行的实验都要完成代码、测试、完整矩阵、实际运行、
指标统计、基线对照、误差归因、负面结果和报告。
不以“是否优于基线”决定是否继续。

优先并行启动 WP57、WP58、WP61、WP62。
完成输入和指标合同后，执行 WP59、WP63、WP64；
随后执行 WP60、WP65、WP66；最后 WP67–WP70。

必须区分：技术完成、假设支持、结果可解释、跨场景可泛化、生产准入。
参考解无效、求解器不一致、质量不闭合等结果不能通过降低门限获得 PASS。

禁止覆盖历史 E2/WP12/评分器；禁止改变 C0 输入、正式 CUDA、
S11/S12/E1/E3 门禁；E3 不得打开。
本轮不得自动 commit/push/merge。

每个 WP 完成后立即更新 STATUS/DECISION_LOG/manifest，
但除非所有 WP 均完成或阻塞，否则不停止整个研发流程。
全部完成后交付总报告、矩阵、所有 run 终态、SHA-256 清单、
测试日志、负面结果与外部证据缺口。
```

## 19. 参考文献与技术资料

1. NASA GES DISC (2025), IMERG half-hourly rate semantics: https://forum.earthdata.nasa.gov/viewtopic.php?p=22980&sid=680f78f2f1b41f727a2f7f888b7fcaf1&t=6810
2. NASA GPM, IMERG V07 applications FAQ: https://gpm.nasa.gov/sites/default/files/2025-02/FAQ%20for%20IMERG%20V07%20Applications%20Users_202502.pdf
3. Wang, N. & Chu, X. (2023), A Modified SCS Curve Number Method for Temporally Varying Rainfall Excess Simulation, Water, 15(13), 2374. https://doi.org/10.3390/w15132374
4. Rong, Y. et al. (2024), GPU-Accelerated Urban Flood Modeling Using a Nonuniform Structured Grid and a Super Grid Scale River Channel, Water Resources Research. https://doi.org/10.1029/2023WR036128
5. Nguyen, M. et al. (2026), Quantifying uncertainty in flood predictions due to river bathymetry estimation, HESS, 30, 183–202. https://doi.org/10.5194/hess-30-183-2026
6. Larnier, K. et al. (2025), Estimating Channel Parameters and Discharge at River Network Scale Using Hydrological-Hydraulic Models, SWOT and Multi-Satellite Data, Water Resources Research, 61, e2024WR038455. https://doi.org/10.1029/2024WR038455
7. Gao, D. et al. (2026), Validation of flood inundation modelling using multi-source SAR imagery, Water Research. https://doi.org/10.1016/j.watres.2026.125590
8. Khanh, D. X. & Le, X.-H. (2026), An uncertainty-aware framework for flood extent and depth mapping from Sentinel-1 SAR via multi-event calibration under limited reference conditions, Environmental Research Communications, 8, 075024. https://doi.org/10.1088/2515-7620/ae88de
9. Sadana, T. et al. (2026), Validation of the open-source hydrodynamic model SFINCS on historical river floods at the global scale, HESS, 30, 5491–5520. https://doi.org/10.5194/hess-30-5491-2026
10. Oberauer, M. et al. (2026), Methodological approaches for numerical integration of culverts in 2D surface models in urban flood analysis, Journal of Hydrology, 665, 134728. https://doi.org/10.1016/j.jhydrol.2025.134728
11. Chai, Y. et al. (2026), A differentiable Xin’anjiang model incorporating transfer learning for cross-basin flood prediction under data scarcity, Journal of Hydrology, 679, 136321. https://doi.org/10.1016/j.jhydrol.2026.136321

---

**本计划的最终目标不是预先指定某一种算法获胜，而是把雨洪输入、边界、河槽、洪泛区阻力与遥感观测分别研究完整，识别适用域与不确定性，再决定哪些方法值得进入生产候选。**
