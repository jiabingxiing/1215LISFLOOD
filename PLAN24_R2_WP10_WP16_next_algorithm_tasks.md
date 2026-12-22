# PLAN24-R2 WP10–WP16：基于 WP05R–WP09 结果的下一阶段算法改进与 Agent 执行计划

**文档性质：** 研发执行计划（不改变任何正式验收门限）  
**适用分支：** `plan24-r2`（沿用现有长期研发分支，不新建 WP 专属分支）  
**基准提交：** 用户报告的 `a8fa475`；Agent 开始前必须核实本地与远端 HEAD  
**当前正式状态：** S11 = FAIL；S12 = LOCKED；`allow_e1_execution=false`；E1 仅影子诊断  
**当前关键状态：** WP05R PASS；WP06 GATE_NOT_PASSED；WP07 PASS（先验集合）；WP08 PASS（审计）；WP09 PASS（账本重构，正式 E_mass 仍 FAIL）

---

## 0. 本轮总裁定

本轮不是继续扩大 R0/R1/R2 参数实验，而是进入**河道表示结构、二维粗网格水力闭合、无测站上游来流约束**三个方向的算法研究。

当前证据支持以下决策：

1. C0 保持 E2 预注册参考几何。C2a 保留为稳健性候选，不继续开展无明确假设的烧槽高程搜索。
2. WP06 的静态标量等效 Manning `n_eq` 未通过门禁。不得启动 R1/R2 全尺度水动力矩阵，不得将 `n_x(eta)/n_y(eta)` 直接接入正式 GPU ACC 内核。
3. WP07 的 1272.4 km² 子流域存在重要未约束来流问题，但当前 6 h ±20% QVAR 实验短于已知约 22 h 的那堪—宁明传播时间，不能据此判定上游流量不重要。
4. WP08 显示 50 m 与 12.5 m 断面输水能力存在显著差异，值得评估河道亚网格/超网格表达；但 12.5 m 数据并非实测真值，差异应称为“分辨率/构建方案敏感性”，不能直接称为真实误差。
5. WP09 已解释内外部账本差异的重要来源，但正式外部 `E_mass=0.002465` 仍超过 `1e-3`，S11 保持 FAIL。
6. 下一步优先评估 1D 河道—2D 洪泛区（Super-grid channel）和/或 Sub-grid channel 表示，并行建立上游来流集合与二维等效阻力的新闭合关系。

### 本轮最重要的科学问题

- **河道问题：** 当前 50 m Raster 2D 能否表达宽度约 1–3 个网格的河段的真实断面输水能力、储水量和河道—漫滩交换？
- **洪泛区阻力问题：** 10 m 内部粗糙度的方向、串并联结构和部分湿润状态，能否用一个局部标量 `n_eq` 表示？WP06 已显示部分场景不行。
- **边界问题：** 明江上游 1272.4 km² 的来流究竟是模型域外来流、模型域内降雨径流、还是已部分包含在初始场/其他边界中？必须先画清控制体与河网拓扑，禁止重复注入。

---

## 1. 不可变约束与 Git 管理

### 1.1 正式门禁

以下设置不得由 Agent 修改：

- S11 原预注册门限：`E_mass <= 1e-3`、`NSE_rise >= 0.70`、`RMSE_rise <= 0.30 m`、洪峰时间绝对差不超过 3 h；
- S11 当前 FAIL；
- S12 LOCKED；
- `allow_e1_execution=false`；
- E1 仅为已暴露的影子诊断，不得重新命名为盲验证；
- E2 正式事件窗、正式评分脚本、HOO 候选集合和正式输入哈希；
- C0 作为当前 E2 预注册参考几何。

所有本轮新 run 统一标注 `DIAGNOSTIC_ONLY`，除非既有正式协议明确授权。

### 1.2 分支管理

继续在现有 `plan24-r2` 长期研发分支工作，不需要每个 WP 新建分支。当前 139 文件、+27,286/−1 的提交已经推送；后续不要为了方便就把整个分支合并 `master`。

Agent 开始时执行只读 Git 核验：

```bash
git status --short --branch
git rev-parse HEAD
git ls-remote --heads origin plan24-r2
git merge-base HEAD origin/master
git log --oneline --decorate -12
```

如本地 HEAD 与 `a8fa475` 或远端分支不一致，停止写操作并报告，不自行 reset、rebase、force-push。

本轮继续工作产生的通用代码可在未来单独整理为工程 PR；未明确授权前，不推送原始栅格、许可未知的派生栅格或大型 run 输出。报告、脚本和 JSON manifest 可以纳入研发分支，但必须检查绝对路径、环境信息、凭据和数据许可字段。

### 1.3 WP06 门禁语义

`WP06 = GATE_NOT_PASSED` 保持不变。必须保留：

- 原始 300 s 快照的离散 `t50_raw`；
- 插值 `t50_interp`；
- 两者差异和插值适用条件；
- 初始预注册 P1–P4 口径；
- 若曾在看到结果后调整 t50 评价方式，必须把调整后指标标为敏感性/诊断结果，不能追溯性替代原始门禁。

对六个“无解”场景，首先区分 `NOT_CONVERGED`、`REFERENCE_INVALID`、`NO_FEASIBLE_SCALAR_IN_PREDECLARED_RANGE` 和 `MODEL_FORM_INADEQUATE`。只有细网格参考解与粗网格解均达到稳态/瞬态比较条件、参数搜索范围足够、数值误差足够小，才可作出“给定结构下标量 n 无可行解”的结论。不得把“未达到稳态”直接写成数学意义上的“不存在解”。

---

## 2. WP10：WP06 失败归因与二维有效阻力研究设计审计

**目的：** 确认 WP06 失败究竟来自等效形式不足、数值未收敛、参数搜索范围、参考解误差，还是评价口径；并定义下一代候选算子，但本 WP 不改 GPU 内核。

**执行方式：** 先只读已有 63 个 run、44 条对照、19 个场景；仅对确实无法归因的场景补少量微基准，不重跑全事件。

### WP10.1 复核 63 个 run 的证据链

逐个核验：

- 输入栅格、糙率图、初始水深、边界坡降/流量、网格大小和时间步；
- 10 m 参考与 50 m 粗网格是否具有相同的外部水力条件；
- 参考算例是否真的达到稳态，或采用相同物理时刻的瞬态过程比较；
- 水量、入流/出流、平均水位变化和断面通量残差；
- `t50_raw`、`t50_interp`、存盘频率及 300 s 快照误差；
- 原始 P1–P4 条件是否在每个场景中完整应用。

每个场景输出以下一个主状态：

- `PASS_SCALAR`；
- `FAIL_SCALAR_ERROR`；
- `NO_CONVERGENCE_REFERENCE`；
- `NO_CONVERGENCE_COARSE`；
- `NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE`；
- `INVALID_COMPARISON`。

不得将多种原因合并成一个“标量 n 不存在”。

### WP10.2 对六个失败场景进行针对性复核

重点场景：`SER`、`ANGLE_A00/A15/A30/A45`、`PARTIAL_WET_Qlow`。

1. 对 `SER`，区分流向串联阻力、局部流深变化、数值未稳态和参数范围不足；检查沿流向水面坡降是否分段累加。
2. 对 `ANGLE_*`，检查同一物理图案旋转后，误差是否随网格方向变化；确认图案旋转与边界条件同步旋转，不引入额外网格/边界差异。
3. 对 `PARTIAL_WET_Qlow`，检查湿润区域拓扑是否连通、最小水深阈值、存盘分辨率和近零流量数值噪声是否影响 `t50`。
4. 对每个失败场景，在预注册的正值糙率范围内生成完整 `Q(n)` 或 `H(n)` 响应曲线，不只比较少数几个候选 n。
5. 对低流量或慢收敛场景，延长计算直到质量/水位收敛标准满足，或者明确标注算例不适合作为稳态基准。

### WP10.3 解释 `n_x(eta)/n_y(eta)` 候选结果

方向模型把推断 n_eff 误差从 26.1% 降至 6.9%，仅作为候选。必须回答：

- 误差定义、样本范围和基准是否与 26.1% 同口径？
- A00/A15/A30/A45 的改善是否一致？
- 方向旋转后，模型是否保持物理旋转一致性？
- x/y 两个标量是否仅拟合了网格方向，而不是实际地表主方向？
- 在独立图案（训练未见过的条带/斑块）上是否仍有改善？

不允许仅凭 6.9% 一个数字决定实现方向。

### WP10.4 输出

- `reports/plan24_r2/WP10_WP06_FAILURE_ATTRIBUTION.md`
- `reports/plan24_r2/WP10_SCENARIO_STATUS.csv`
- `reports/plan24_r2/WP10_T50_RAW_INTERP_AUDIT.csv`
- `manifests/plan24_r2/wp10_manifest.json`
- `config/experiments/plan24_r2/wp10_closure_study.yaml`

**WP10 不得把 WP06 改判为 PASS。**

---

## 3. WP11：1272.4 km² 子流域空间拓扑、降雨产品与时间口径审计

**目的：** 先确认上游流量究竟从哪里进入当前计算控制体，再解释 IMERG 502.2 mm 与 ERA5 180.5 mm 的 2.78 倍差异。不要先生成一个“最优”降雨产品。

### WP11.1 控制体与空间拓扑

使用实际 C0 DEM、MERIT D8、河网、计算域 mask、BCI 文件和所有降雨输入，绘制：

1. 1272.4 km² 子流域边界；
2. 子流域出口/汇流节点；
3. 子流域与模型 DEM 计算域的交叠比例；
4. 子流域产生的水在模型边界、内部河网和观测断面之间的实际路径；
5. 既有 BCI 中每条边界的输入变量、方向、符号和时间序列。

将面积明确分为：

- 模型域外、通过边界进入；
- 模型域内、由降雨或初始状态表示；
- 模型域内但没有正确连入河网；
- 已经由其他上游边界/支流输入覆盖；
- 归属不确定。

**禁止仅因为“缺少 east P 边界”就自动添加一条东向流量边界。** 必须证明该流域是该入口的有效汇水区，并排除重复计入降雨、初始水量或其他边界流量。

### WP11.2 降雨产品语义核验

对 IMERG、ERA5 以及可获得的 FY-4A/区域融合产品，逐项确认：

- 产品版本、变量名、单位（mm、mm/h、kg m-2 s-1 等）；
- 时间语义（瞬时、区间累计、半小时累计、小时累计、UTC/BJT）；
- 起止事件窗及完整累计边界；
- NoData、质量标志、缺测填补和裁切 mask；
- 经纬网格、像元面积、重投影方法和面积加权；
- 重采样是否保持流域总降雨体积；
- 同一数据是否被重复累计或漏累计。

降雨累计量重投影时必须使用守恒/面积权重方法；不得对累计量直接使用不守恒的普通双线性插值而不做体积核验。瞬时雨强和累计深度必须分开处理。

### WP11.3 体积合理性检查

按当前报告的面积和流域平均降雨量作一个条件性量级核验：

- 1272.4 km² × 502.2 mm ≈ 639.0 Mm³ 降雨体积；
- 1272.4 km² × 180.5 mm ≈ 229.7 Mm³ 降雨体积。

将这两个数与 WP07 的 100–522 Mm³ 流量过程总量逐一按**同一事件窗、同一子流域、同一水量控制体**比较，计算径流系数范围。若同一水量定义下出现大于 1 的径流系数，必须检查：时间窗错位、产品单位、流域面积、地表/地下初始蓄水、其他来水或 Q 体积的计算定义。此检查是诊断，不可直接认定原计算有错误。

### WP11.4 事件级降雨评估

如果有可用实测雨量站：

- 采用逐站留一或空间 block holdout，不允许同一空间邻域同时进入训练和验证；
- 评价事件起止、累计雨量、最大 1 h/3 h/6 h 强度、峰值时刻和空间雨带位置；
- 对极端降雨使用 POD、FAR、偏差和事件误差分解，不只用相关系数或日累计 RMSE。

如果没有流域内部站点：

- 使用邻近站作为区域先验，但明确其空间外推误差；
- 对 IMERG、ERA5、FY-4A 各自保留独立情景；
- 不直接把三个产品平均成唯一降雨输入；
- 可生成来源明确的降雨集合，供 WP12 传播不确定性。

### WP11.5 输出

- `reports/plan24_r2/WP11_SUBBASIN_CONTROL_VOLUME.md`
- `reports/plan24_r2/WP11_PRECIPITATION_PRODUCT_AUDIT.md`
- `reports/plan24_r2/WP11_RAINFALL_VOLUME_BALANCE.csv`
- `data_catalog/plan24_r2/precipitation_product_catalog.yaml`
- `manifests/plan24_r2/wp11_manifest.json`

---

## 4. WP12：无测站上游流量集合重建与完整传播时间敏感性试验

**目的：** 把 WP07 的 12 条候选 Q(t) 从“先验集合”变成有明确降雨、产流、汇流和流域面积依据的可审计输入集合，并检验它是否能解释宁明—县城水位残差。

### WP12.1 流量过程生成

至少保留两类相互独立的模型结构，不要把所有成员都建立在同一套 runoff coefficient 上：

- 事件型降雨—径流模型（结合华南湿润区特点和现有资料选择 XAJ/简化新安江或其他合理结构）；
- 独立的单位线/汇流时间或区域化方法，作为结构不确定性对照。

具体模型由 Agent 先审计所需数据与可辨识参数后提出，不预先强制某个模型胜出。

对每个成员记录：降雨产品、空间聚合、产流参数先验、初始土壤/蓄水状态、汇流时滞、河道传播模型、流域出口、总径流体积、峰值、峰时、峰宽和退水时间尺度。

不得使用下游水位观测同时反演全部降雨、产流参数、河道糙率和河床；这会产生参数补偿。需要校准时，一次只释放一个物理参数组，并保留其他组先验。

### WP12.2 注入位置与防重复计量

依据 WP11 控制体图决定如何表示来流：

- 域外汇水区：用边界 Q(t) 或离散河道入口；
- 域内汇水区：检查现有雨量和地表径流机制是否已表示，不重复再注入完整 Q(t)；
- 部分在域内、部分在域外：按控制体划分来水，分别计量。

每个成员必须有单独的 boundary ledger，确保一个雨滴/径流体积只进入模型一次。

### WP12.3 完整传播窗口

此前 6 h 的敏感性试验不能回答约 22 h 传播时滞的问题。

新的短窗必须覆盖：

1. 输入流量开始变化前的稳定基线；
2. 上游入流涨水；
3. 传播至宁明的到达窗口；
4. 传播至县城的到达窗口；
5. 洪峰及至少足够的退水段。

运行长度根据上游出口至两测站的传播时间集合确定。若约 22 h 传播时间适用于目标路径，48–72 h 可作为初始试验规划范围，但不是硬性门限；最终时长由流量成员的高分位到达时刻和事件退水长度决定。

### WP12.4 单因素与交互作用

先做单因素：

- Q(t) 成员变化；
- 降雨产品变化（如果降雨仍直接作用于域内）；
- 上游流量峰时偏移；
- 峰值/体积/峰宽独立扰动。

再做少量有物理意义的组合情景。对同一降雨产品衍生的 Q(t)，应保留来源配对，不得任意交叉拼接成物理上不一致的组合。

固定 C0、现有 R0、ACC、下游边界和评分算子。不得调整 Manning n 以迎合流量成员。

### WP12.5 评价指标

- 宁明和县城全时段 WSE 过程；
- 峰值、峰时、涨水速率、退水时间；
- 两站之间传播时滞；
- 上下游断面法向通量；
- 沿程蓄水变化；
- 外部/内部水量账本；
- 不同 Q(t) 成员对观测差异的解释比例。

测站 HOO 候选和坐标代表性不确定性必须继续并列保留，不能挑一个最有利的 HOO 结果作为唯一真值。

### WP12.6 输出

- `reports/plan24_r2/WP12_UNGAUGED_INFLOW_ENSEMBLE.md`
- `reports/plan24_r2/WP12_FULL_TRANSIT_SENSITIVITY.md`
- `config/experiments/plan24_r2/wp12_inflow_matrix.yaml`
- `manifests/plan24_r2/wp12_manifest.json`

---

## 5. WP13：河槽表示架构评估——Raster 2D、Sub-grid channel、Super-grid channel

**目的：** 决定 50 m 网格下哪些河段应该保持二维栅格表示，哪些适合独立 1D 河道表示，并验证河道—洪泛区交换。

### WP13.1 先区分两类 SGC 术语

文献中存在容易混淆的命名：

- **Sub-grid channel（亚网格河道）**：河宽小于计算网格，利用子网格断面/输水信息表达河槽；
- **Super-grid scale river channel（超网格河道）**：河道宽度超过一个或多个计算网格，但河道本身改用独立 1D 中心线和断面输水计算，洪泛区仍用 2D 网格。

Agent 必须在代码、报告和配置中显式使用 `subgrid_channel` 与 `supergrid_channel_1d` 两个名称，不得只用含糊缩写 `SGC`。

### WP13.2 源码与运行时能力审计

检查当前项目实际使用的 LISFLOOD-FP 版本/commit、编译选项、输入解析器、CUDA ACC 内核和边界结构：

- 是否包含 2012/2023 类型的 sub-grid channel 支持；
- 当前 GPU ACC 路径是否真正调用该能力；
- 是否有可用的 1D channel vector / super-grid channel 模块；
- 是否仅存在 CPU 实现；
- 河道—洪泛区通量、储水和干湿交换在 GPU 端如何处理；
- 当前 C0 中的 50 m DEM 和河槽 burn-in 是否与独立 channel representation 冲突。

只读审计完成前不得修改 CUDA 内核。

### WP13.3 河段分级和断面不确定性

使用 WP08 的 109 个断面与河网，对每个断面计算：

- `W / dx`；
- 河道方向与网格方向夹角；
- 曲率/弯道半径和中心线偏移；
- 断面面积、湿周、输水能力和储水量随水位的曲线；
- 两岸/岸顶高程不确定性；
- 河宽、河床和 Manning n 的来源与置信范围。

不使用单一河宽阈值机械分类。至少比较以下候选：

A. 当前 50 m Raster 2D C0；  
B. 对宽度小于网格的河段使用 sub-grid channel；  
C. 对适宜河段使用独立 1D super-grid channel + 2D floodplain；  
D. 保持现有二维结构但增加更合理的断面/边界表达。

由于现有断面全部为遥感宽度与 DEM 派生河床，不得把它们标记为 measured cross-sections。对梯形、复合断面等参数化形状建立区间集合，不预设唯一真值。

### WP13.4 局部原型场景

先选 3–5 个代表性河段，不做全流域实现：

- 约 1–2 格宽的河道；
- 约 2–4 格宽的河道；
- 宽河道；
- 明显弯道；
- 支流汇入口或河道—漫滩交换显著位置。

每个场景至少比较：

1. 正常河道内流；
2. 上涨洪水波传播；
3. bankfull 溢流；
4. 洪泛区回流/退水；
5. 下游回水；
6. 多支流汇合（若场景存在）。

### WP13.5 验收指标

- 断面 A(eta)、P(eta)、R(eta)、K(eta)；
- 同一边界条件下的水位线和 Q(t)；
- 河槽蓄水、洪泛区储水及交换体积；
- 河道与洪泛区连接连续性；
- 局部质量守恒；
- 洪峰传播时间；
- 网格旋转和断面方向敏感性；
- 计算耗时和内存成本。

不能只以水位 RMSE 选择架构；河道储水和交换量必须合理。若没有足够断面先验，结论应是“架构可行性已验证、真实参数未识别”，不能说 SGC 已经提高 E2 精度。

### WP13.6 输出

- `reports/plan24_r2/WP13_CHANNEL_REPRESENTATION_AUDIT.md`
- `reports/plan24_r2/WP13_ARCHITECTURE_COMPARISON.md`
- `data_catalog/plan24_r2/channel_section_parameter_ranges.csv`
- `config/experiments/plan24_r2/wp13_local_architecture_matrix.yaml`
- `manifests/plan24_r2/wp13_manifest.json`

---

## 6. WP14：下一代二维亚网格粗糙度/输水能力闭合关系

**目的：** 以细网格水动力为参考，验证静态标量、对角方向系数、旋转张量、界面输水孔隙率/导通系数和多通道闭合的表达能力。

**前置：** WP10 完成失败归因。WP14 仍是微基准和离线算法研究，不进入正式 GPU ACC 内核。

### WP14.1 建立可复现的细网格参考算例

- 固定地形、边界、初始水深、湿干参数和粗糙度；
- 至少对部分关键案例做 10 m 与更细网格/解析解收敛检查，确认 10 m 可作为参考的适用范围；
- 对细网格和 50 m 网格采用同样的外部水力条件；
- 参考算例记录完整水量、通量、阶段水位、速度和空间流线；
- 分别构造稳态与瞬态测试，不能只用一个终态流量代表所有洪水阶段。

### WP14.2 对比至少五种闭合形式

- **M0：** 当前标量 `n_eq`，作为负/基线对照；
- **M1：** 对角方向闭合 `n_x(h), n_y(h)`；
- **M2：** 旋转协变的对称正定张量阻力/导通表达，包含非对角项；
- **M3：** cell-face conveyance porosity / face conductance，分别表达储水与输水可用比例；
- **M4：** 多通道/多孔隙闭合，显式保留并联通道、串联阻力和局部连通交换。

不要求五种方案全部实现到生产代码。先做离线参考与数学性质检查。

### WP14.3 张量候选的物理约束

若研究 `D_eff` 型阻力矩阵，至少要求：

- 对称正定（或有明确的物理被动性条件）；
- 摩阻耗散非负，例如候选形式需满足 `q^T D_eff q >= 0`；
- 均匀各向同性地表退化为当前标量 Manning 模型；
- 旋转地表图案时，系数按坐标变换规律旋转，而不是固定绑在 x/y 轴；
- 零水面坡降不产生虚假通量；
- 湿润面积趋近零时不出现非物理无限导通；
- 系数随水位/湿润状态变化连续、可解释；
- 面通量在相邻单元间唯一共享，不能产生内部质量源汇。

候选公式仅供研究，必须先检查当前 ACC 真实的动量更新与摩阻离散，再决定如何映射。不得直接将一个连续方程张量公式照搬到 GPU kernel。

### WP14.4 训练/测试按结构划分

不能把同一条带结构的相邻角度同时当作训练和测试后宣称泛化。建议按 pattern family 分割：

- train：一部分并联/条带图案；
- validation：不同流向和不同湿润比例；
- holdout：未见过的斜向、串联、棋盘和混合连通图案。

场景覆盖：

- 并联、串联、棋盘和孤立斑块；
- 0–90° 方向旋转；
- 不同水深和水面坡降；
- 部分湿润、干湿前锋；
- 低流量和较高流量；
- 不同面积比例和地表糙率反差。

### WP14.5 评价

- 流量/通量相对误差；
- 水位/水深误差；
- 波前传播时间；
- 稳态达到时间；
- 水量守恒；
- 能量/摩阻耗散；
- 旋转不变性；
- 参数可辨识性与对图案的外推能力；
- 与基准模型相比的计算代价。

原 P1–P4 门限保持原样。新增指标作为补充，不得用新增指标替换原门禁。原始离散 `t50` 与插值 `t50` 同时报告。

### WP14.6 研究决策

- 若 M1 只在轴对齐场景有效、旋转场景失败，不采用 M1；
- 若 M2 满足旋转和正耗散，但 M4 明显更好，优先研究 M4；
- 若任何局部闭合均无法表达串联/复杂连通结构，则转为显式 subgrid path/channel 或局部细网格，而不是继续增加 n 参数；
- 若不同地表方向/湿润状态下的有效关系变化很小，维持标量模型并缩小适用场景即可。

### WP14.7 输出

- `reports/plan24_r2/WP14_EFFECTIVE_RESISTANCE_CLOSURE.md`
- `reports/plan24_r2/WP14_ROTATION_AND_DISSIPATION_AUDIT.md`
- `config/experiments/plan24_r2/wp14_closure_matrix.yaml`
- `manifests/plan24_r2/wp14_manifest.json`

---

## 7. WP15：外部质量账本、正式评分与未来事件协议分离

**目的：** 保留 E2 原始正式评分事实，同时为未来新事件建立更严格的时间和通量契约。

1. 原 E2 官方 `E_mass=0.002465`、旧外部审计脚本和 S11 FAIL 结果不可覆盖。
2. WP09 的 UTC epoch、internal ledger、external ledger、boundary ledger 分开保存，并将所有差异分解保留为有符号体积项。
3. 对 0.443% 时间漂移及采样/定义差异，输出逐时间区间的贡献，不只给总量和百分比；注意正负抵消会造成贡献百分比合计超过 100%。
4. 对 dry-check、clip、负水深裁剪、wet/dry cell 处理逐项核对，确认它们属于数值更新、输出重构还是审计侧处理。
5. 新事件 E3 的时间轴、雨量累计定义、Q 积分、采样和质量公式必须在运行前预注册；E2 只能作为旧协议下的历史结果和新口径诊断，不可事后重定义以通过旧门槛。
6. 对未来 E3，建立观测质量标识、站点位置不确定性和垂向基准不确定性，不把单一 HOO 候选当作无误差真值。

交付：

- `reports/plan24_r2/WP15_MASS_LEDGER_AND_METRIC_CONTRACT.md`
- `config/experiments/plan24_r2/future_event_metric_contract.yaml`
- `manifests/plan24_r2/wp15_manifest.json`

---

## 8. WP16：阶段整合与是否允许启动全尺度算法实验的裁定

WP16 是决策工作包，不自动启动全事件 GPU 矩阵。

### 可以推进全尺度试验的必要条件

**河道架构线：** WP13 的局部原型通过质量守恒、河道—洪泛区交换、传播与水位线检查，且断面不确定性清楚；如未通过，只报告架构不确定性，不更改 C0。

**糙率闭合线：** WP14 至少有一种候选在全部预注册必要场景及独立 holdout 上达到门限；否则继续保留 `GATE_NOT_PASSED`，不启动 R1/R2 全尺度矩阵。

**上游边界线：** WP11/12 证明来流的空间路径、时间窗、降雨语义和防重复计量；若仍无法确定，只能以流量集合做 DIAGNOSTIC sensitivity，不能率定糙率补偿。

**质量账本线：** WP15 原正式门限未变，差异来源可追溯；新的 E3 口径需独立预注册。

### 全尺度实验的最小顺序

当且仅当前置门禁满足时：

1. 固定 C0、R0 和原始边界，作为参考；
2. 只更换一个已通过微基准的粗糙度闭合，做局部短窗口；
3. 验证局部结果后才扩大到全事件；
4. 河道架构与粗糙度闭合不得在同一试验中同时改变；
5. R1/R2 的土地覆盖来源分别运行，不直接融合；
6. 所有结果先标记 `DIAGNOSTIC_ONLY`；
7. 不能因为 E2 相对改善而解除 S11/S12/E1 门禁。

---

## 9. Agent 执行节奏与停止条件

### 第 1 批（只读/低算力，立即执行）

- WP10：WP06 失败归因与 t50 口径审计；
- WP11：1272.4 km² 控制体拓扑、降雨产品时空语义和体积核验；
- WP15：E_mass 账本和正式指标契约核对。

完成后输出报告并停止，等待人工审阅。此批不改 CUDA、不跑全事件 GPU。

### 第 2 批（局部水动力/可并行）

- WP12：完整传播窗口的上游流量敏感性；
- WP13：Sub-grid/Super-grid/Raster 2D 河道表示架构局部原型；
- WP14：静态 n、方向模型、张量/孔隙率/多通道闭合的离线微基准。

每个工作包先提交设计与小算例计划，再运行有限 GPU/CPU 实验。严禁无界参数扫描。

### 第 3 批（决策）

WP16 汇总 WP10–WP15，明确：

- 哪个误差来源证据最强；
- 哪个算法方向通过独立 holdout；
- 哪些因素仍然不可辨识；
- 是否允许做局部 GPU 集成；
- 是否允许启动 R1/R2 全尺度实验；
- 仍有哪些正式门禁未通过。

### 每个 WP 的强制交付

- `REPORT.md`：目的、输入、方法、结果、局限和裁定；
- `manifest.json`：脚本、配置、输入、输出 SHA-256 和工具版本；
- `decision_log`：保留成功、失败、修正和停止原因；
- tests：对新增核心逻辑建立单元测试；
- 无原始大体积输出提交到公共 Git；
- 不覆盖旧报告，不静默改变预注册标准。

---

## 10. 给 Agent 的第一条启动指令

```text
请在现有 plan24-r2 分支继续工作，不要新建 WP 专属分支，不要触碰 master。

先阅读本文件及仓库中的：
- reports/plan24_r2/WP06PLUS_CONSOLIDATED_REPORT.md
- reports/plan24_r2/WP06/WP07/WP08/WP09 相关详细报告（以仓库实际文件为准）
- reports/plan24_r2/P24R2_DECISION_LOG.md
- config/experiments/plan24_r2/ 当前矩阵
- manifests/plan24_r2/ 当前基线与运行 manifest

第一批只执行 WP10、WP11、WP15 的只读审计：
1. WP10：区分 WP06 的未收敛、参考解失效、搜索范围不足和标量闭合形式不足；保留原始 P1–P4、t50_raw 与 t50_interp，不得把 WP06 改判 PASS。
2. WP11：绘制 1272.4 km² 子流域相对于模型域的控制体与河网关系；核对 IMERG/ERA5 的版本、单位、累计窗、时区、面积加权和降雨体积；不得自动增加 east P 边界，也不得重复计入降雨。
3. WP15：完整复核 E_mass 时间、采样、clip 和账本契约；保持 E2 原正式 E_mass 和 S11 FAIL，不得修改门限。

只读审计完成后生成报告、CSV/YAML、manifest 和 tests，停止并提交阶段总结。

未经人工审查，不启动 WP12 全传播窗口 GPU 运行，不修改 CUDA，不实现张量摩阻，不启动 R1/R2 全尺度矩阵，不改变 C0、正式输入哈希、S11/S12/E1 门禁。
```

---

## 11. 关键研究文献与实现参考

1. Rong, Y., Bates, P., Neal, J. (2024). **GPU-Accelerated Urban Flood Modeling Using a Nonuniform Structured Grid and a Super Grid Scale River Channel.** *Water Resources Research*, 60(6), e2023WR036128. DOI: https://doi.org/10.1029/2023WR036128. 重点：Super-grid 1D channel、2D floodplain、河道独立宽度/床高/岸顶/糙率及 GPU 实现。
2. Rong, Y., Bates, P., Neal, J. (2023). **An improved subgrid channel model with upwind-form artificial diffusion for river hydrodynamics and floodplain inundation simulation.** *Geoscientific Model Development*, 16, 3291–3311. DOI: https://doi.org/10.5194/gmd-16-3291-2023. 重点：Sub-grid channel、局部惯性方程、自适应人工扩散及低阻力区域数值稳定性。
3. Nguyen, M. et al. (2026). **Quantifying uncertainty in flood predictions due to river bathymetry estimation.** *Hydrology and Earth System Sciences*, 30, 183–203. DOI: https://doi.org/10.5194/hess-30-183-2026. 重点：河宽、河床坡度与 bankfull flow 误差对 LISFLOOD-FP 洪水预测的影响。
4. Viero, D. P. & Valipour, M. (2017). **Modeling anisotropy in free-surface overland and shallow inundation flows.** *Advances in Water Resources*, 104. DOI: https://doi.org/10.1016/j.advwatres.2017.03.007. 重点：代表性面积、方向性底部剪切应力与粗网格各向异性模型。
5. Özgen, I., Liang, D., Hinkelmann, R. (2016). **Shallow water equations with depth-dependent anisotropic porosity for subgrid-scale topography.** *Applied Mathematical Modelling*. DOI: https://doi.org/10.1016/j.apm.2015.12.012. 重点：水深相关各向异性孔隙率、储水/输水面积表达。
6. Wang, G. et al. (2026). **Multi-source fusion for high-precision quantitative precipitation estimation in the Pearl River Basin.** *Journal of Hydrology: Regional Studies*, 65, 103520. DOI: https://doi.org/10.1016/j.ejrh.2026.103520. 重点：FY-4A、站点、ERA5 融合；独立留站验证；局地强降雨仍有不确定性。
7. **Event-based evaluation of IMERG for extreme precipitation in China: Insights from an error decomposition approach.** (2025). *Journal of Hydrology: Regional Studies*, 61, 102657. DOI: https://doi.org/10.1016/j.ejrh.2025.102657. 重点：中国 2100 余站逐小时事件验证，虚报、漏报、事件时长和极值强度误差。
8. Rong, Y. et al. (2026). **Advancing river bathymetry mapping through physics-informed neural networks and SWOT satellite observations.** *Remote Sensing of Environment*, 342, 115481. DOI: https://doi.org/10.1016/j.rse.2026.115481. 重点：SWOT 多时相 WSE + GVF 物理约束；河床反演需要预先约束 Manning n、流量和河宽。
9. **LISFLOOD-FP model structure (University of Bristol).** https://www.bristol.ac.uk/geography/research/hydrology/models/lisflood/structure/ 重点：1D channel section 与 2D floodplain 的参数及交换机制。
10. **Environment Agency (8 May 2026), Represent river channels, floodplains and pipe networks.** https://www.gov.uk/government/publications/river-modelling-technical-standards-and-assessment/represent-river-channels-floodplains-and-pipe-networks-pathway 重点：断面与河网数据、测量要求、断面布设和水工结构表达。

---

## 12. 最终原则

本轮不追求“尽快让一个指标下降”，而是要明确模型粗化以后哪些物理量必须保留：

- 河道的断面几何、输水能力和储水量；
- 河道与洪泛区的交换；
- 异质地表对二维输水方向和能量耗散的影响；
- 上游流域降雨—径流—汇流的体积和时间过程；
- 正式外部质量账本与内部数值守恒之间的口径关系。

若某种简化在部分场景中不存在可行闭合，就应提升模型结构，而不是通过无界调参掩盖它。任何新结构都必须先在解析/合成场景和局部实测约束下验证，再进入 E2 诊断，最后才考虑 E3 独立事件验证。
