# PLAN24-R1：水文观测算子、GF-3 时空验证与河曲拓扑联合修复实施计划

- 项目：`1215LISFLOOD`
- 计划编号：`PLAN24-R1`
- 版本：`1.0`
- 编制日期：2026-12-19
- 执行对象：具备本地文件系统、Python/GIS 环境和命令行权限的代码 Agent（DeepSeek-V4.1 Flash 可执行；复杂判断必须以脚本输出和可复核证据为准）
- 计划性质：**诊断、数据治理、观测算子开发、候选几何修复和影子验证**；不是正式率定计划
- 正式门禁：不修改 S11、S12、E1 正式验证的任何预注册门限或锁定逻辑

---

## 0. 计划目标与边界

### 0.1 总目标

在不依赖新增现场测量的前提下，利用现有站点资料、DEM、MERIT-Hydro、GRWL、GF-3、SWOT RiverSP Version D 和现有模型输出，完成三项可复核工作：

1. 建立 Hydrological Observation Operator（HOO，水文观测算子），明确“官方站点坐标—可能的实际测验断面—二维模型水位/流量提取位置”之间的关系，避免把岸上站房坐标直接当成河道水位取样点。
2. 重建 E1 的 GF-3 产品元数据、过境时间证据、共同有效观测范围和新增水体掩膜；按过境时间不确定性开展冻结参数的 E1 影子诊断准备，条件允许时执行一次不调参影子运行。
3. 修复宁明—县城河段已发现的约 1.9 km 河曲颈部人工河槽连通问题，建立基于河网拓扑和局部链程的河槽走廊生成方法，形成不覆盖正式 DEM 的候选几何及回归测试。

### 0.2 本轮不做的事情

本轮禁止：

- 不修改 `PLAN.md` 中 S11 的门限，不修改 S12 的解锁条件。
- 不将诊断性 `E_mass=0.000639` 改写为正式 E_mass PASS。
- 不以模型 RMSE 最小化为依据移动测站坐标、选择 HOO 候选或决定河网拓扑。
- 不把宁明站的 `Qx`、`Qy` 全局分量解释为两条河流或两条支流；河段流量必须沿断面法向计算。
- 不在本轮反演唯一“真实河床”，不运行 PINN 河床反演，不放开 D、n 联合寻优。
- 不因 P24-01 发现河道采样偏移而直接把正式站点坐标移到河槽中心线。
- 不把 GF-3 日期标签当成精确过境时间；不将无数据、雷达阴影、城区 layover 或无效像元判为干地。
- 不把 SWOT WSE 直接与现有 DEM 或站点水位做绝对高程比较；垂向基准转换未闭合前，只允许同一基准内的相对水面变化和经审查的沿程相对量分析。
- 不把 `wse > -999999` 作为 SWOT 质量筛选的唯一条件。
- 不覆盖任何正式 DEM、正式河槽、`config/` 正式文件、`runs/E2/50m-s11best-imerg`、原始 E1 输入或 P22/P23 结果。
- 不自动宣称 E1 盲验证通过。本轮 E1 若运行，只标记为 `E1_SHADOW_DIAGNOSTIC`；一旦 E1 输出被用于模型结构修改或参数开发，E1 即成为开发诊断数据，未来正式盲验证需另选未使用事件（例如 E3）。

### 0.3 关键决策原则

所有候选均并列保存；不得只保留“最好看”或 RMSE 最低的候选。每项结论必须标注：

- `OBSERVED`：直接观测或正式数据产品；
- `DERIVED`：由明确算法从观测/地形计算得到；
- `INFERRED`：依赖假设或模型推断；
- `UNKNOWN`：现有资料无法确认。

每项输入和输出必须保存来源、版本、CRS、单位、时间基准、哈希和生成脚本版本。

---

## 1. 已知基线与本轮需要继承的事实

以下作为计划输入事实，执行 Agent 必须先核验本机文件和报告，不得在核验前覆盖。

### 1.1 P24-01 站点审计结果

- `80704000` 宁明：官方编码、现有配置、E2 表和官方属性样本中的坐标一致；坐标约 `107.2000E, 22.1167N`。站点实体在岸上，至最近模型河槽约 `422.6 m`、至中心线约 `460.0 m`。
- `80704100` 宁明县城：坐标约 `107.0719E, 22.1403N`，至河槽约 `23.0 m`、至中心线约 `66.7 m`。
- `80703500` 那堪：配置/E2 坐标与旧 SHP 坐标相差约 `1,845.9 m`；本轮不得擅自改写配置，需将其保留为坐标来源冲突。
- 先前“宁明站探针位于支汊、Q≈304 m³/s”的解释已被 P24-01 否证。`Qx≈3054.7 m³/s`、`Qy≈3068.7 m³/s` 是曲流不同方向上的全局分量；`Qy` 横向分量约 301.3 m³/s，不可当作独立支汊流量。
- 官方站房坐标与模型主槽代表水位位置相距数百米；主槽与原 5×5 采样区域的模型水位差中位数约 `0.494 m`，洪峰期约 `0.9–1.0 m`。这属于观测代表位置/算子问题的强诊断线索，但尚不能证明实际测验断面位置。
- 现有主槽取样候选使宁明站指标有所改善，但 RMSE 仍约 `1.145 m`，远未达到 `0.30 m` 门限，不能认为 HOO 修复已解决 S11。
- 宁明—县城河道路径长度约 `27.25 km`；县城下游至左江汇流约 `45.98 km`；宁明上游至那堪约 `78.11 km`（以 P24-01 D8 河网核验口径为准）。
- 宁明站 `80704000` 坐标与河道归属证据应分开评级：坐标可为 A 级，实际测验断面仍为未确认/候选；不能把综合等级 A− 误解为测验断面 A 级。

### 1.2 P24-01 GF-3 结果

- 原项目登记的 GF-3 `2026-08-06` 与 `2026-08-24` 水体 SHP 曾被发现字节/要素相同，是副本，不是真正差分结果。
- GF-3 TIFF 标签没有提供可靠的实际过境时刻；旧项目默认本地 08:00、或简单采用 ±6 h 只是约定/不确定性假设，不是已证实时间。
- E1 宁明站 Excel 是整点小时序列；`2026-08-24 23:00` 为小时序列最大记录。公开部门瞬时洪峰记录为 `2026-08-25 00:40`，两者差 1 h 40 min，且水位/流量值相同或接近。它们属于不同时间分辨率的记录，不是时区错误。
- E1 县城站公开洪峰记录为 `2026-08-25 07:30`，但 E1 小时表不包含县城、那堪和板祝的完整逐时过程。因此本轮县城只能做官方峰值约束，不能计算小时 RMSE。
- 龙州/崇左数据必须按测站编码和河流归属区分；龙州与宁明/县城不属于同一断面，不能直接当成宁明河段的流量边界。

### 1.3 已下载 SWOT 数据

本机路径：

```text
/data/xiongjiabing/Datasets/洪涝相关数据/SWOT/
├── river_reach_D/
├── river_node_D/
├── ningming_reach_timeseries.csv
└── ningming_node_timeseries.csv
```

用户提供的完整性统计：

- Reach：宁明扩大区域 4 个 pass、235 个 granule；另有早期测试文件需标记，不得误混为同一批次。
- Node：234 个 granule。
- 时间覆盖：2023-07-30 至 2026-12-13。
- Reach CSV：6,883 行，有效 WSE 4,049 行，82 个 distinct reach。
- Node CSV：302,404 行，有效 WSE 160,608 行；模型域内有效节点 WSE 67,277 行。
- Ming River 专项：23 个河段、2,387 条记录、1,349 条有效 WSE、149 个观测日期。
- Ming River WSE 中位数约 108–171 m，沿程总体与地形/河道比降方向一致；`wse_u` 中位数约 0.12–0.34 m。
- 所有数字在本轮 P24-R1-00 中必须通过读取本机 CSV/Granule 重算，不把用户汇报值直接硬编码为最终统计。

### 1.4 SWOT 数据的科学约束

SWOT L2 RiverSP Version D 为 PRD/SWORD 预定义 Reach 和 Node 提供 WSE、宽度、面积、坡度、流量估计等属性；WSE 参考 WGS84 椭球高程。NASA PO.DAAC 文档和质量标志示例必须纳入本轮数据契约。

质量筛选至少要检查：

- overall `reach_q` / `node_q`（若文件字段实际存在）；
- 对应变量质量字段及 `_q_b` / bitwise 字段（以实际属性表为准，不得猜字段名）；
- `wse_u`、WSE 有效值、观测时间、pass/granule、河段/节点 ID；
- NASA 质量标志示例中常见的 0=good、1=suspect、2=degraded、3=bad；具体字段解释必须对照 Version D PDD/ATBD。

`wse > -999999` 只能作为缺失值第一层筛选，不能替代质量标记和不确定性筛选。为避免过度传播标志导致样本被全部误删，应同时输出严格质量组、扩展质量组和未筛选审计组，不得只输出一个“过滤后”序列。

### 1.5 正式项目门禁继承

公开 `PLAN.md` 规定：

- `E_mass ≤ 1e-3`；
- `NSE_rise ≥ 0.70`；
- `RMSE_rise ≤ 0.30 m`；
- 峰现时差 `≤ 3 h`；
- NaN/负水深必须为 0；
- S11 不通过不进入正式 S12。

上述条件完整保留。P24-R1 内所有新运行均为 `diagnostic_only=true` 或 `shadow_diagnostic=true`，不得修改 gate 状态。

---

## 2. 执行前强制准备

### P24R1-00：冻结、盘点和可复现性建立

**目标**：将本轮所有现有输入、P24-01 结果、SWOT Granule 和当前代码状态冻结为只读基线。

**输入**：

- 项目根目录：`/data/xiongjiabing/Projects/1215LISFLOOD`（先检查实际路径；若不存在，停止并报告，不要自动猜测其他仓库）。
- P24-01 报告及数据：`reports/plan24/`、`data/processed/plan24/`、`figures/plan24/`、`scripts/plan24/`、`tests/test_plan24.py`。
- SWOT 目录：上述路径。
- GF-3 原始文件和现有分类成果：从仓库和数据盘检索，不假设其具体目录。
- E2 基准：`runs/E2/50m-s11best-imerg`。
- E1 输入准备目录：按当前 `config/plan22.yaml` 和 E1 case builder 实际路径定位；不得运行前修改正式 `config/`。

**步骤**：

1. 执行 `pwd`、`git status --short`、`git rev-parse HEAD`、`git branch --show-current`、`git log -1 --oneline`。
2. 若工作区存在未提交改动，先完整记录并停止任何可能覆盖文件的操作；不得自行 stash、reset 或 checkout 丢弃用户更改。
3. 记录 PLAN.md、PLAN22、PLAN23、P24-01 报告的 SHA256。
4. 记录 E2 基线目录完整文件清单与 SHA256；明确二进制、输入栅格、降雨、边界、参数快照。
5. 对 SWOT Reach/Node Granule 逐文件记录路径、大小、CRC/SHA256、pass、日期、版本标识及早期测试文件标识。
6. 对 `ningming_reach_timeseries.csv`、`ningming_node_timeseries.csv` 检查列、dtype、时区、唯一键、重复值、缺失编码和字段统计。
7. 定位 GF-3 原始产品目录，枚举 TIFF、`*.meta.xml`、incidence XML、RPC、轨道/辅助文件、压缩包、文件名及现有 SHP；若只找到处理后 TIFF/SHP，明确记录原始元数据缺失。
8. 创建隔离工作分支或 worktree：建议 `plan24-r1`。不得在正式基线分支直接覆盖正式输入。
9. 创建输出目录：

```text
reports/plan24_r1/
data/processed/plan24_r1/
data/derived/plan24_r1/
figures/plan24_r1/
scripts/plan24_r1/
src/lfp/diagnostics/plan24_r1/
tests/plan24_r1/
runs/diagnostics/PLAN24-R1/
```

10. 生成 `P24R1_00_inventory.md`、`P24R1_00_manifest.json`、`P24R1_00_hashes.sha256`。

**运行配置**：CPU 数据盘处理优先；不得启动 GPU 水动力模拟。

**产物**：上述清单、哈希、目录、环境快照、输入版本表。

**通过条件**：所有实际使用的文件均可追溯，P24-01 结果可读取，SWOT 版本可识别，正式基线未被改写。

**停止条件**：项目路径不明、正式基线被修改、原始输入文件哈希与报告不一致且无法解释、P24-01 产物不完整。停止后只汇报，不自动修复正式数据。

---

## 3. 主线 A：HOO 水文观测算子

### P24R1-01：观测对象和模型量的定义

**目标**：明确站点观测值和二维模型输出代表的物理量，避免用“官方站房点坐标”直接抽取一个 DEM 网格值。

**物理定义**：

- 水文站观测通常是某个测验断面/水尺/自记井所代表的水位序列，不必然是站房坐标下一个 raster cell 的局部水面高程。
- 当前项目垂向基准没有完整闭合，因此本轮主要比较相对水位异常：

\[
\Delta Z_{obs}(t)=Z_{obs}(t)-Z_{obs}(t_0)
\]

\[
\Delta Z_{mod,k}(t)=Z_{mod,k}(t)-Z_{mod,k}(t_0)
\]

其中 `k` 是事先定义的 HOO 候选。不得通过拟合结果选择 k。

- 站点坐标、站房位置、真实测验断面位置、代表河段是不同实体，必须分别存储。
- 不能对岸上站址所在像元的 `DEM+h` 直接宣称为河流水位；若该像元为干地、NoData 或不属于水力连通主流，应将其标记为不可直接观测。

**候选观测算子**：

| ID | 定义 | 用途 | 限制 |
|---|---|---|---|
| HOO-A | 现有官方坐标附近原 5×5 采样算法 | 基准复现 | 保留原结果，不认为它一定代表真实测验断面 |
| HOO-B | P24-01 识别的主流代表带/候选主流横断面 | 检查主流代表性 | 证据为 B 级或推断，不能自动升级为正式位置 |
| HOO-C | 以候选测验断面为中心，沿河道法向提取主槽水面稳健统计值 | 断面代表水位候选 | 需要断面方向与河槽拓扑可信 |
| HOO-D | 同一候选断面内按有效主槽单元加权的 WSE/水深统计 | 评估横向水面梯度和数值离散影响 | 仅用于诊断，权重定义固定且可追溯 |

对于 `80704000`，必须将官方岸上坐标、现有探针 5×5、曲流东/西腿主槽候选、断面中心和上下游候选点并列保存。不得只输出主流候选的较优结果。

对于 `80704100`，因站址距河槽约23 m，仍需审查主槽位置、近岸格网、断面法向和是否受局部弯道/岸边地形控制。

对于 `80703500`，保留 config/E2 与旧 SHP 两套坐标候选，直到证据消除约1.85 km冲突；本轮不修改正式配置。

### P24R1-02：HOO 数据模型与实现

**代码建议**（先检查现有模块，能扩展则扩展，不重复造轮子）：

```text
src/lfp/diagnostics/plan24_r1/
  observation_operator.py
  station_candidates.py
  cross_section_geometry.py
  section_flux.py
  stage_anomaly.py
  hoo_manifest.py
scripts/plan24_r1/
  24r1_01_build_station_candidates.py
  24r1_02_extract_hoo_timeseries.py
  24r1_03_compare_hoo_candidates.py
```

**输入**：

- `station_channel_assignment.csv`；
- `station_cross_sections.gpkg`；
- 官方站点坐标与来源表；
- 12.5m 与 50m DEM（只读）；
- 当前河槽 mask、中心线、D8/flow direction、河网拓扑；
- E2 基准输出中的 `H`、`Qx`、`Qy`、时间轴；
- E2 观测水位与流量原始表。

**步骤**：

1. 将所有站点和河网统一投影到以米为单位的本地投影 CRS，记录原始 CRS 和转换参数；不得对经纬度直接使用米制距离。
2. 对每站生成候选区：站址附近、主流沿拓扑路径的上下游区段、支流/汇流候选区；候选由 P24-01 的证据生成，不允许使用 RMSE 反向选候选。
3. 为每个候选断面生成局部切线 `t=(tx,ty)` 和法线 `n=(-ty,tx)`。断面应尽量垂直于局部主流方向，并完整跨越主槽；对曲流不可用固定东西/南北方向替代局部法线。
4. 把断面与模型 staggered grid 的 Qx/Qy 面相交，按真实面长度和法向方向计算：

\[
Q_n(t)=\sum_f (q_{x,f}n_x+q_{y,f}n_y)\,L_f
\]

其中 `q_x/q_y` 为对应网格面的单位宽流量，`L_f` 为断面与网格面的有效交长。必须先核实当前输出是单位宽流量还是总流量，并进行单位测试；不能直接将 Qx、Qy 两个空间方向分量相加作为断面总流量。

5. 对每个 HOO 候选提取水面高程。若求解器输出只有水深 `h`，则使用同一候选栅格上的地面高程 `z+h`；但对于 DEM 垂向基准未闭合，只输出相对异常，不报告绝对水位误差。
6. 统计候选断面有效主槽格网的中位数、均值、加权均值、分位数、最小/最大值、横向梯度；同时输出有效格网数量、干湿状态和 NoData 占比。
7. 对每个候选分别计算相对涨水过程、涨水幅度、相关性、Bias、RMSE、NSE、KGE 分量、25/50/75%涨幅时间、argmax 峰时差、峰顶平台时间和退水指标。
8. 报告 Q 峰时差时，明确 Q 是独立实测还是由评级曲线推算。若 Q 来自 rating curve，不得将 Z 和 Q 当作统计独立的观测重复加权。
9. 所有时间戳统一为 Asia/Shanghai 或带时区 UTC 时间对象；原始 naive datetime 必须保留 `source_timezone_unknown` 标志，不能直接假设 UTC。
10. 对 HOO 的所有候选产生结果，不允许仅保存最优项。

**输出**：

```text
reports/plan24_r1/P24R1_01_HOO_method.md
reports/plan24_r1/P24R1_01_HOO_results.md
reports/plan24_r1/P24R1_01_station_decision_register.csv
data/processed/plan24_r1/hoo_candidates.gpkg
data/processed/plan24_r1/hoo_station_timeseries.parquet
 data/processed/plan24_r1/hoo_section_flux.parquet
figures/plan24_r1/hoo_station_map.png
figures/plan24_r1/hoo_cross_section_profiles.png
figures/plan24_r1/hoo_stage_timeseries_overlay.png
figures/plan24_r1/hoo_stage_difference_heatmap.png
figures/plan24_r1/hoo_section_normal_flux.png
```

**停止条件**：

- 断面无法确定为同一河道/同一水力通道；
- 断面穿过两个不相关河道却未能区分；
- 断面无法完整截获主流或有效面长度不足；
- Qx/Qy 的物理单位、网格面位置或数组方向未核实；
- 候选位置仅凭更低 RMSE 得出。

**通过条件**：HOO 算子有数学定义、空间定义、证据等级、数据来源、时间轴和单元测试；结果能稳定复现；正式站点坐标未改。

### P24R1-03：HOO 自动化测试

至少建立以下测试：

1. 直线河道，流量向量沿河道方向时 `Q_n` 等于已知输入流量。
2. 45°斜向河道，法向流量计算不依赖全局 Qx/Qy 单方向。
3. 弯道断面测试，局部法线旋转后流量符号正确。
4. 断面反向时 `Q_n` 只改变符号，不改变绝对值。
5. 断面切过双河道时应触发 ambiguous/multiple-channel 标志。
6. NoData/干格不应参与 WSE 稳健统计。
7. 岸上站点不能自动使用其所在陆地格网的 `DEM+h` 作为观测水位。
8. 同一过程加常数垂向偏移后，相对水位异常不变。
9. 时间序列重复时间戳、缺测和非均匀时间间隔正确处理。
10. 候选列表排序不能以 RMSE 自动改变证据等级或正式候选身份。

---

## 4. 主线 B：GF-3 数据、过境时间与 E1 影子诊断

### P24R1-04：GF-3 原始产品溯源和时间审计

**目标**：找回 2026-08-06 与 2026-08-24 GF-3 原始数据产品的 acquisition time、轨道、成像模式、极化和处理等级。无法找回时明确保留时间区间，不编造具体时刻。

**输入**：

- 原始 GF-3 交付目录（由 Agent 从服务器数据盘检索）；
- 现有 8/6、8/24 TIFF、SHP、GeoTIFF、PNG、分类结果；
- 压缩包、数据下载记录、产品清单/订单记录；
- 相关 GF-3 元数据 XML（如 `*.meta.xml`、incidence XML）及原始文件名。

**步骤**：

1. 递归搜索 GF3 文件，按文件名和大小生成清单；不得重命名或移动原始产品。
2. 检查原始产品是否包含 `*.meta.xml`、`*.incidence.xml`、RPC、轨道文件和缩略图。GF-3 产品常以 `.meta.xml` 作为主元数据入口；若仅有 TIFF，应报告原始元数据未获得。
3. 使用 XML 解析器提取所有时间相关字段；先完整保存原始字段名和值，再映射到统一字段：`acquisition_start_utc`、`acquisition_end_utc`、`scene_center_time_utc`、`local_time`（若有）、`time_source`、`time_precision`。
4. 不预设 XML 节点名称。遍历全部字段并通过单位/格式/上下文识别时间；任何自动映射都要输出原始 XML 路径和字段。
5. 解析产品文件名日期只作为交叉验证，不得仅靠文件名日期构造精确时刻。
6. 检查成像模式、极化（HH/HV/VV/VH）、入射角、分辨率、观测方向、处理级别、辐射定标状态、几何校正状态和影像条带编号。
7. 如果 8/6、8/24 两期不是同模式/同极化/相近入射角，必须记录分类可比性风险；不得直接用固定阈值比较强度。
8. 查找原始数据提供方产品目录/下载记录作为次级时刻证据。第三方页面/新闻发布时间不是影像获取时刻。
9. 分别核对 GF-3 日期、E1 Excel 小时表（整点）、官方瞬时洪峰时刻和 SWOT 过境时刻。统一保存 UTC 与 Asia/Shanghai 两列，时区明确，不覆盖原始时间。
10. 如精确 acquisition time 最终无法恢复，记录时间区间（例如已有项目提出的 ±6 h 仅为不确定性区间），并说明该区间的证据来源。不得选一个使 CSI 最高的时刻作为“真实过境时刻”。

**输出**：

- `P24R1_04_GF3_product_inventory.csv`
- `P24R1_04_GF3_metadata_fields.json`
- `P24R1_04_GF3_acquisition_time_audit.md`
- `P24R1_04_E1_timestamp_alignment.csv`
- `P24R1_04_GF3_provenance_manifest.json`

**停止条件**：缺少原始文件、产品版本不明、时间字段存在多义而无法确认时，停止精确过境时间声明，但继续完成可做的空间数据审计。

### P24R1-05：GF-3 几何一致性和原始水体掩膜重建

**目标**：从两期原始数据或可追溯的处理产品重新生成水体掩膜，彻底替换已确认是副本的所谓 8/6—8/24 差分 SHP。

**原则**：

- 不在原始分类文件上原位修改。
- 两期影像必须在同一投影 CRS、像元网格、空间分辨率和有效观测掩膜下比较。
- SAR 水体分类需考虑城市双次反射、雷达阴影、layover、植被淹没、斑点噪声和常年水体。
- `NoData` 不等于 `dry`；影像未覆盖区域不得进入混淆矩阵。
- 只有两期都有效的像元才能参与严格的新增水体差分。

**步骤**：

1. 审查原始影像校准与地形校正状态。尽可能使用经辐射定标、噪声处理和地形校正的同级产品；不对已定标产品再次重复校准。
2. 检查两期影像 CRS、transform、pixel size、数据类型、nodata、polarization、incidence angle 和覆盖范围。
3. 若网格不同，选择共同目标网格进行重投影/配准；记录重采样方法。分类掩膜使用 nearest-neighbor，不对类别值做 bilinear；后向散射强度可按数据性质使用适当连续值插值。
4. 通过道路/建筑等稳定目标或影像控制点估计配准残差；输出误差统计和配准图。若残差明显超过目标像元尺寸的可接受比例，应停止精细差分并报告。
5. 分别建立 8/6 与 8/24 水体分类结果。保留原来 `type=second` 与 `value=1` 两种字段语义的审计，不得混用。先打印所有字段和值频次，明确哪个字段是类别、哪个是置信度/概率/类型。
6. 生成分类敏感性版本：保守阈值、主阈值、宽松阈值；保留各自阈值与参数，不挑选最符合模型的一组。
7. 构造永久/常年水体掩膜，可参考 JRC Global Surface Water 或多时相 pre-event 影像，但记录数据集时期、分辨率和分类不确定性。不得直接把单次 8/6 水体当作全年的永久水体。
8. 构造 layover/shadow/无效区域掩膜。若产品未提供现成掩膜，应根据轨道方向、入射角与 DEM 几何估计，并将“估计”标注为低可信度。山地和城市区域不能只按暗像元识别水体。
9. 定义共同有效观测区：`valid_common = valid_0806 AND valid_0824`。
10. 定义新增水体的严格计算：

```text
new_water = water_0824 AND NOT water_0806 AND valid_common
```

11. 另行输出可能洪水植被、城市疑似水体、永久水体变化、分类不确定区；不得将它们无条件并入/排除主掩膜。
12. 对面积计算使用等面积投影或基于像元真实地表面积的计算，不能在经纬度栅格上直接用常数像元面积。
13. 输出新增水体连通斑块、面积、周长、最小斑块筛选敏感性，保留原始未滤波掩膜。
14. 对 8/6—8/24 两期做空间配准、变化检测和 QA 复核，生成地图供人工视觉审核。

**输出**：

```text
data/derived/plan24_r1/gf3/
  gf3_0806_water_conservative.tif
  gf3_0806_water_primary.tif
  gf3_0806_water_permissive.tif
  gf3_0824_water_conservative.tif
  gf3_0824_water_primary.tif
  gf3_0824_water_permissive.tif
  gf3_common_valid_mask.tif
  gf3_permanent_water_mask.tif
  gf3_shadow_layover_uncertain_mask.tif
  gf3_new_water_conservative.tif
  gf3_new_water_primary.tif
  gf3_new_water_permissive.tif
  gf3_urban_uncertain_mask.tif
  gf3_vegetation_flood_candidate_mask.tif
```

以及：

- `P24R1_05_GF3_water_mask_method.md`
- `P24R1_05_GF3_area_accounting.csv`
- `P24R1_05_GF3_classification_sensitivity.csv`
- `P24R1_05_GF3_registration_report.md`
- `P24R1_05_GF3_mask_review.png`

**验收条件**：两期掩膜来自可追溯独立产品；空间网格一致；共同有效区明确；nodata 不当作干地；差分不是副本；分类阈值敏感性已报告。

### P24R1-06：GF-3 过境时间不确定性和 E1 影子验证设计

**目标**：即使精确时刻不可得，也能进行诚实、可量化的时间窗验证，而不是选择对模型最有利的时刻。

**时间规则**：

- 若从原始 GF-3 `meta.xml` 或正式产品目录找到精确采集起止时间，使用该时间和场景覆盖时间；按条带/子场景区分时间。
- 若只能恢复到日期，使用“日期级未知时刻”，不得默认为当地08:00。
- 若有可靠证据给出 ±6 h 窗口，则以窗口方式计算；±6 h 不能被误称为观测精度。
- 对每个候选时刻按固定采样步长（建议 15 min 或 1 h，取决于可用模型输出；若需重新运行，使用原边界和冻结参数）比较模型范围。
- 主要报告整个允许时间窗的 CSI/POD/FAR/F1、IoU、面积比的分布、范围、中位数和 10/90 分位数；不得只报窗口最高分。
- 将观测时间不确定性和分类不确定性分开计算，再报告联合影响。

**E1 影子运行原则**：

1. 运行前冻结 E2 率定参数、solver binary、DEM、roughness、forcing 生成脚本、E1 原始边界、E1 rainfall、case builder commit。
2. `E1_SHADOW_DIAGNOSTIC` 使用独立目录，不写入 `runs/E1/50m-base-imerg` 原目录，不修改 `allow_e1_execution` 和 `e1_allowed()`。
3. 需要明确宁明站作为上游 QVAR 边界后，不再将其计入独立水位验证；县城无连续小时过程则仅报告官方峰值约束。
4. 审核左江龙州/崇左下游边界与明江汇流关系。若边界资料不足，先运行基准边界并标记限制，不得通过调边界使 GF-3 指标变好。
5. 首先跑原始 E2 冻结参数/原始地形的 E1 shadow baseline；如拓扑候选已通过独立几何审计，可另外跑 `E1_SHADOW_TOPO_CANDIDATE`，仍使用同一参数、同一强迫和边界，不做 E1 参数调整。
6. 两个 shadow 分支都必须标记 `diagnostic_only=true`。若 E1 结果用于修改模型，则 E1 不再是未来的独立盲测集；应在报告首页写明，并规划 E3。
7. 不把单次卫星水体范围当作全过程真值；仅比较实际采集时间附近模型状态。

**输出**：

- `P24R1_06_E1_shadow_protocol.md`
- `P24R1_06_E1_time_window_metrics.csv`
- `P24R1_06_E1_GF3_validation_report.md`
- `P24R1_06_E1_shadow_run_manifest.json`
- `runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/`（若通过运行前置检查）
- `runs/diagnostics/PLAN24-R1/E1_SHADOW_TOPO/`（候选拓扑独立通过几何门禁后才允许）

**停止条件**：E1 上游/下游边界输入不完整或单位不明、GF-3 掩膜共同有效区无法确定、E1 case 输入不能复现、冻结参数哈希不完整时，只做协议和数据报告，不启动模型运行。

---

## 5. 主线 C：河曲颈部拓扑约束河槽走廊重建

### P24R1-07：原始几何缺陷定量复核

**目标**：把“1.9 km 人工连通”从图像描述转化为可重复的拓扑和水力几何指标。

**输入**：

- 原始 12.5 m DEM；
- 原始 GRWL centerline/width；
- MERIT-Hydro D8 / flow direction / upstream area；
- P22/P24 既有 corridor mask；
- 正式 50 m channel-burn DEM（只读）；
- P24-01 station network、cross section；
- 1.9 km neck 区域多边形或其原始定位记录。

**步骤**：

1. 将 1.9 km 区域作为固定 regression ROI，记录其精确边界和源报告。
2. 重新构建河道中心线有向图，节点/边均保存唯一 ID、上/下游关系、河流归属、chainage、局部切线、河宽来源和证据等级。
3. 识别曲流中平面距离很近、但沿河道 chainage 距离很远的 segment pairs；输出最近距离、chainage 差、切线方向差和网络图距离。
4. 对每一对非相邻河段检查原始 12.5 m mask 是否连接；区分真实汇流、河曲颈部缓冲重叠、栅格角接触、河道与洪泛区自然连通。
5. 分别使用 4-neighbor（面接触）和 8-neighbor（角/面接触）计算连通分量。水动力有限体积通量沿共享网格面交换，因此仅角接触不构成直接的共享面流路；报告中必须区分几何8连通和水力4连通。
6. 计算原始 corridor 的面积、格网数、沿程宽度、channel burn volume、非相邻 segment overlap 数、shortcut connected path 数、河曲颈部最短通路长度。
7. 复核 50 m 聚合方法，分别重算最小值聚合、平均聚合及原正式方法的河槽烧蚀量。既有 `545.2 Mm³` 与先验 `238.5 Mm³` 只作为对照参考，不得将后者自动视为真值。
8. 画出 12.5 m 原始 DEM、河槽 mask、中心线、GRWL 宽度、50 m 网格和人工连接处的叠加图；输出局部横断面和纵剖面。

**输出**：

- `P24R1_07_topology_baseline_audit.md`
- `P24R1_07_neck_shortcut_pairs.csv`
- `P24R1_07_corridor_metrics.csv`
- `P24R1_07_channel_burn_volume.csv`
- `P24R1_07_topology_baseline.gpkg`
- `figures/plan24_r1/neck_shortcut_baseline.png`
- `figures/plan24_r1/neck_longitudinal_profile.png`
- `figures/plan24_r1/neck_cross_sections.png`

**通过条件**：能够精确定位原始捷径由哪些中心线段、缓冲范围和栅格连接构成；能够重复算出基线面积、体积和连通指标。

### P24R1-08：拓扑约束河槽走廊算法设计

**目标**：替代“各中心线段独立 buffer 后 union”的无约束策略，建立 river-graph/chainage-aware corridor builder。

**设计输入**：

- 有向中心线图 G=(V,E)；
- 每条 edge 的 chainage 区间；
- 局部河宽 W(s) 及其来源/误差；
- 12.5 m 基础 DEM；
- MERIT D8 上下游拓扑；
- GRWL/水体边界支持信息；
- 可疑曲流颈部/相邻河道 ROI。

**推荐算法框架**：

1. 将每条主河道/支流拆分为拓扑唯一的 reach segments，不能只根据空间距离合并。
2. 沿中心线按 chainage 采样，在每个样点计算局部切线和法线；法线方向需连续，避免曲线拐点法线翻转。
3. 根据局部宽度生成横断面左右边界，构造 segment corridor；宽度只用 GRWL/影像有据可查的值，缺失区间用插值并标记不确定性。
4. 对相邻 chainage segments 允许端点处连续连接；对非相邻但空间接近的河段，即使几何 buffer 重叠，也必须保留独立 segment labels，不能自动 union 为同一条永久河槽。
5. 检查候选 cell 同时被多个非相邻 river segments 分配的情况。若两个曲流腿投影到同一 12.5 m 栅格单元，记录 `cell_collision`，不要通过取最低高程或并集掩盖冲突。
6. 生成 raster channel graph。节点为 channel cells，边为求解器可通过共享面交换通量的 cardinal adjacency（N/S/E/W）。纯对角接触不能被视为水动力连通。
7. 对每条 river graph edge 检查 raster path 是否存在一条连续的面邻接通路；若无法表达，应报告需要更细网格或显式 channel-link/subgrid 支持，不能人为开槽造连接。
8. 对河曲颈部的两条非相邻腿，检查 raster graph 是否产生跨腿 shortcut；如果产生，算法必须分离标签/屏蔽错误边，不能以 DEM 最小值将其连成一槽。
9. 对真实支流汇合点，必须依靠 MERIT/GRWL 上下游 topology 或独立影像证据明确建立 confluence edge；不得仅用欧氏距离阈值建立连接。
10. 河槽掩膜生成后，先输出未烧槽的 mask 和 topology graph；通过拓扑测试后才允许生成诊断性 burn candidate。
11. 新算法必须保留主河道连通性，保留河曲的上游—下游顺序；不能为消除 shortcut 而切断真实主流。
12. 对河槽—洪泛平原边界采用明确的分层标签：`main_channel`、`tributary_channel`、`seasonal_waterway_candidate`、`floodplain`、`uncertain`。本轮不把季节性漫滩通道自动烧成永久槽。

**重要可表示性限制**：当前二维栅格求解器每个 cell 只有一个地形/水深状态。如果两条彼此独立的曲流腿在同一粗分辨率 cell 内重叠，单一 raster DEM 无法同时表达两套独立河槽床面。此时必须报告当前分辨率不可表示；候选处理顺序为局部提高分辨率、采用合法的显式河道链接/SGC 能力（仅在实际求解器支持时）、或调整计算域/网格。禁止以人工挖槽伪造连接。

### P24R1-09：候选 mask 与 DEM 烧槽隔离

**本轮只生成候选，不覆盖正式 DEM。**

候选输出至少包含：

- `corridor_topology_v1_12p5m.tif`：拓扑约束 mask；
- `corridor_segment_id_12p5m.tif`：河道 segment ID；
- `corridor_cell_collision_12p5m.tif`：非相邻 segment 同 cell 冲突标识；
- `corridor_graph_edges.gpkg`：水力/栅格邻接边；
- `channel_burn_candidate_12p5m.tif`：诊断性烧槽高程；
- `channel_burn_candidate_50m.tif`：仅在有完整聚合规则时生成的诊断性候选；
- `channel_burn_volume_accounting.csv`：逐 reach 烧槽体积账本。

**规则**：

1. mask 先行、burn 后行；拓扑 gate 未通过不生成 burn DEM。
2. 烧槽深度沿用当前经过审核的候选 profile，不在本工作包调整 D 或 n。
3. burn 仅作用于经 topology graph 指定的 main/tributary channel cells，不作用于河曲颈部的普通陆地区域。
4. 过渡区采用有界连续过渡，不制造不合理的单像元垂直台阶；过渡宽度和算法参数必须入配置。
5. 不允许只用 `Z50=min(Z12.5)` 形成新的 50 m 正式地形；本轮可以重现该方案作负面对照。
6. 对 50 m 候选，分别保留普通 mean、现有 min baseline、channel/floodplain 分区候选；每个方案输出河槽体积、宽度、纵坡、断面形态和 shortcut 指标。
7. 本轮不认定 `238.5 Mm³` 是实测真值，也不强制新算法把体积调整到该数值；物理可行性需通过断面/水面约束后续确定。

### P24R1-10：拓扑硬性回归测试

至少建立：

1. 直线单河道：mask 和中心线连续，主流只有一条拓扑路径。
2. 标准 U 形/Ω形曲流：两条近邻河腿不因 buffer overlap 产生捷径。
3. 两条相距很近但互不连通的平行河道：不合并。
4. 真实 tributary confluence：仅在定义的节点连接。
5. 曲流颈部：1.9 km 基线 ROI 不出现跨非相邻河段永久连通。
6. 河道端点：上游/下游方向不被反转。
7. 4-neighbor/hydraulic connectivity：无纯角接触冒充面通量路径。
8. cell collision：同一 cell 被非相邻河段占用时触发明确标记。
9. 河宽收缩/扩张：局部宽度不超出输入先验范围。
10. 不规则 NoData 边界：不产生跨 NoData shortcut。
11. 栅格平移半个像元敏感性：至少报告 mask/topology 变化，不将某一对齐方案自动当作真实。
12. 12.5m 到 50m 聚合：检查两条近邻河道是否被聚合进同一个粗格网，并触发不可表示标志。
13. 河槽烧槽体积：逐 reach 可追溯，所有体积变化可重建。
14. 不改写正式 DEM：执行后正式 DEM SHA256 与 P24R1-00 相同。

**拓扑验收条件**：

- 1.9 km 颈部中非相邻河道造成的 shortcut edge 数为 0；
- 主河道真实上下游路径保持连续；
- 真实河道汇流关系未被破坏；
- cell collision 全部显式报告；
- 所有水力连通使用面邻接定义；
- 无证据的临时通道/漫滩不被烧成永久河槽。

若任何一项失败，不得将候选 burn DEM 用于 E2/E1 shadow simulation。

---

## 6. 主线 D：三项工作的联合诊断与影子试验

### P24R1-11：候选集冻结和单因素比较

候选几何、HOO、GF-3 掩膜均各自版本化。至少形成以下矩阵：

| Case | HOO | Corridor | GF-3 | 模型运行 |
|---|---|---|---|---|
| C0 | 当前 HOO-A | 当前基线 mask | 新审计 mask | 不重跑/复用基线 |
| C1 | HOO-A/B/C 并列 | 当前基线 mask | 新审计 mask | 只提取不同 HOO |
| C2 | 固定同一 HOO 集合 | topology candidate | 新审计 mask | E2 diagnostic-only（可选） |
| C3 | 固定同一 HOO 集合 | topology candidate | 新审计 mask | E1 shadow baseline/candidate（满足前置条件才运行） |

**要求**：

- 同一个对照组只能改变一个主要因素；如同时改变 HOO、河槽 mask、roughness、forcing，则该对照无归因价值。
- C2 E2 diagnostic replay 使用当前 E2 参数和强迫，不进行率定；只是评估几何候选变化。
- C3 E1 shadow 使用冻结 E2 参数，不使用 E1 进行参数优化。
- 任何运行必须保存 solver binary hash、输入 hash、参数、起止时间、GPU 型号、日志和 run manifest。

### P24R1-12：统一结果评价

**HOO 水位过程**：

- anomaly RMSE、NSE、Bias、KGE 分量；
- rise start、25/50/75%上涨时间；
- argmax peak time（正式旧口径，不能改变）；
- plateau center/centroid（辅助指标）；
- peak magnitude 与 rise amplitude；
- recession duration 和退水形态；
- 不同 HOO 候选之间的离散度。

**河道输水**：

- local-normal section flux；
- Q peak time 和幅值衰减；
- 沿程断面 Q(s,t)；
- 横断面 WSE 梯度；
- 主槽和漫滩储量/交换量；
- 水量质量账本。

**GF-3 范围**：

- CSI、POD、FAR、F1、IoU；
- simulated/observed area ratio；
- boundary distance/边界偏差（若实现可靠）；
- 不同水深阈值 0.05/0.10/0.15/0.30 m 的结果；
- 不同 GF-3 时间窗、掩膜置信层和城区/植被排除区域敏感性。

**严禁**：仅报告一个最高 CSI；不报告共同有效区域；把 no-data 当 dry；用 GF-3 反向选择河道 mask；把相同数据既用于调参又作为独立验证而不声明。

### P24R1-13：正式门禁隔离检查

本轮全部 run 的 manifest 必须包含：

```json
{
  "plan": "PLAN24-R1",
  "diagnostic_only": true,
  "shadow_diagnostic": true,
  "formal_s11_gate_modified": false,
  "formal_s12_unlocked": false,
  "e1_used_for_parameter_tuning": false,
  "official_dem_overwritten": false,
  "official_config_overwritten": false
}
```

若任何输出试图改变正式 gate 状态、覆盖正式 DEM/config 或把 E1 标记为盲验证 PASS，立即停止并报告。

---

## 7. 文件与代码实现规范

### 7.1 建议新增脚本

先盘点现有 `scripts/plan24/`；若已有等效脚本则扩展，不重复实现。新增脚本可按下列命名：

```text
scripts/plan24_r1/
  24r1_00_inventory.py
  24r1_01_build_hoo_candidates.py
  24r1_02_extract_hoo_timeseries.py
  24r1_03_section_normal_flux.py
  24r1_04_gf3_metadata_audit.py
  24r1_05_gf3_coregister.py
  24r1_06_gf3_water_masks.py
  24r1_07_gf3_difference.py
  24r1_08_gf3_time_window.py
  24r1_09_topology_baseline_audit.py
  24r1_10_build_topology_corridor.py
  24r1_11_rasterize_channel_graph.py
  24r1_12_burn_candidate.py
  24r1_13_run_shadow_case.py
  24r1_14_compare_candidates.py
  24r1_15_write_reports.py
```

### 7.2 建议新增模块

```text
src/lfp/diagnostics/plan24_r1/
  __init__.py
  observation_operator.py
  section_geometry.py
  section_flux.py
  gf3_metadata.py
  gf3_registration.py
  gf3_water_mask.py
  gf3_temporal_uncertainty.py
  channel_graph.py
  topology_corridor.py
  raster_channel_graph.py
  channel_burn_audit.py
  candidate_metrics.py
  manifest.py
```

### 7.3 配置规范

新增配置仅放：

```text
config/experiments/plan24_r1/
  hoo_candidates.yaml
  gf3_processing.yaml
  gf3_time_uncertainty.yaml
  topology_corridor.yaml
  shadow_run.yaml
```

这些配置必须显式声明：

- 输入文件路径和哈希；
- CRS、单位、垂向基准；
- HOO 候选位置及证据等级；
- GF-3 分类阈值、掩膜、过境时间精度；
- SWOT 字段映射和质量策略（仅数据审计）；
- corridor width 来源、chainage 间距和 connectivity 规则；
- burn 参数来源；
- run 模式 `diagnostic_only` / `shadow_diagnostic`。

不得在正式 `config/` 中直接改原始配置。

### 7.4 依赖管理

尽量复用现有环境和依赖。新增 GIS 依赖需先执行 import/version 检查：

- `rasterio` / GDAL；
- `geopandas` / `shapely`；
- `pyproj`；
- `networkx`；
- `numpy` / `scipy` / `pandas`；
- `matplotlib`；
- 可选 `rioxarray` / `xarray` / `dask`（仅在大文件处理需要时）。

不得为了一个脚本无必要地升级项目核心环境或 CUDA/PyTorch/LISFLOOD 依赖。

---

## 8. SWOT 数据在 P24-R1 中的使用范围

本轮不执行河床 PINN 反演，但必须为下一阶段建立正确数据目录和元数据表。

### 8.1 必须进行的 SWOT 数据检查

1. 重新扫描本地 Reach/Node 目录和 Granule；区分 4 个 pass 的正式文件与早期测试文件。
2. 核对 23 条 Ming River reach ID、Node 的 PRD reach association、沿河顺序和重复记录。
3. 检查 Reach/Node CSV 是否由同一 Version D 处理版本导出；不得将不同版本/不同 processing baseline 混入同一个时序。
4. 字段映射必须基于本地文件真实列名生成，不得假定 `wse_qual` 一定存在于 RiverSP；PO.DAAC 资料中 Raster 与 RiverSP 的 flag 字段命名可能不同。
5. 输出所有质量字段的值频次、缺失率、与 `wse_u` 的关系。
6. 建立至少三套质量集合：
   - strict：对应变量质量 good，overall good，且 WSE/不确定度有效；
   - inclusive：保留 suspect，但排除明确 bad/nodata，作为敏感性；
   - raw-audit：保留所有值并标注质量，只用于检查标志传播和覆盖率。
7. 不得把 `reach_q != 0` 或 `node_q != 0` 简单全部丢弃后就声称数据不存在；要核对 Version D 质量说明和对应变量质量标志。
8. 将所有时间字段统一为 UTC，并额外生成 Asia/Shanghai 展示时间；不覆盖原始 `time_str`。
9. WSE 为 WGS84 椭球高。若要转正高，按明确的大地水准面模型和符号约定转换（一般关系 `h_ellipsoid = H_orthometric + N_geoid`，即 `H = h - N`）；需记录 geoid model、版本、网格和插值误差。当前 DEM 垂向基准未知时，不输出绝对 DEM-WSE 差。
10. 在沿河相对坡度分析中，不能默认 27 km 范围内大地水准面起伏为严格常数；若计算正高坡度，必须先做空间 geoid correction。若仅比较同一 pass 的椭球 WSE 相对变化，应明确它是椭球面相对坡度。
11. SWOT 观测是离散过境，不是逐时水文过程；不得对稀疏 SWOT 时序做无物理约束插值，伪造逐小时 WSE。
12. 不用 SWOT discharge estimate 替代宁明实时 QVAR；若该量受历史 gauge constraints 影响，必须识别它是否与现有水文站数据存在同化/先验依赖，不能作为完全独立验证。

### 8.2 本轮 SWOT 输出

- `P24R1_SWOT_field_audit.md`
- `swot_reach_node_crosswalk.csv`
- `swot_quality_flag_frequency.csv`
- `swot_ming_river_longitudinal_profiles.parquet`
- `swot_wse_vertical_reference.md`
- `swot_observation_catalog.parquet`

仅供 P24-R2（河床反演先验设计）使用，不在本轮执行河床参数反演。

---

## 9. 运行顺序、依赖与并行策略

### 9.1 必须串行

```text
P24R1-00 freeze/inventory
  ├── P24R1-01/02/03 HOO
  ├── P24R1-04/05/06 GF-3
  ├── P24R1-07/08/09/10 topology
  └── SWOT catalog/quality audit
           ↓
P24R1-11 candidate freeze
           ↓
P24R1-12 diagnostic comparison
           ↓
P24R1-13 formal-gate isolation audit
           ↓
P24R1-14 final adjudication
```

### 9.2 可并行工作

- HOO 数据模型与代码实现可与 GF-3 元数据审计并行。
- GF-3 影像配准可与 topology baseline audit 并行。
- SWOT 字段/质量审计可并行，但本轮不得启动 bathymetry inversion。
- 拓扑算法设计必须等待 baseline ROI 和中心线版本冻结。
- E1 shadow simulation 必须等待 GF-3 掩膜、时间不确定性、E1 边界和参数哈希审计通过。

### 9.3 GPU 使用

本轮绝大多数任务为 CPU/GIS I/O 工作，不应长期占用 GPU。

只有满足下列条件才允许运行 E2/E1 diagnostic case：

- 输入和参数已冻结；
- 运行前 gate checklist 通过；
- 使用独立 diagnostics 目录；
- GPU 资源与现有项目规约一致；
- 一次只跑一组明确对照；
- 运行后自动核验 NaN、负水深、质量账本和输出完整性。

---

## 10. 最终验收标准

### 10.1 HOO 完成标准

- 官方站点坐标不被修改；
- 宁明、县城、那堪各自具有证据分级的候选取样对象；
- 宁明站主槽与岸上站房空间差异明确；
- Qn 使用局部断面法向积分，不再用 Qx/Qy 单方向代表河流流量；
- 原 HOO-A 与新候选全部并列报告；
- 观测算子实现、测试和数据清单可复现；
- 不以 RMSE 选取正式测站位置。

### 10.2 GF-3 完成标准

- 原始产品来源、产品模式、极化、校准/几何处理、时间字段完成审计；
- 8/6 与 8/24 不再使用重复副本作为差分；
- 建立共同有效观测区；
- no-data、城区干扰、layover/shadow、植被不确定区已独立标记；
- 生成 conservative/primary/permissive 三组水体和新增水体掩膜；
- 过境时刻精确值或不确定性区间有证据；
- 评价结果包含时间窗敏感性，不选择最高分时刻替代真实时间。

### 10.3 河曲拓扑完成标准

- 固定 1.9 km ROI 的错误跨腿连接被识别并修复；
- 主河道真实上下游路径连续；
- 真实支流汇流关系不受损；
- 非相邻曲流腿没有 shortcut edge；
- 纯对角接触不被误判为水动力面连接；
- 12.5 m 和 50 m 的同 cell collision 被显式检测；
- burn 体积、mask 面积、沿程宽度、床面纵剖面均有账本；
- 候选 DEM 与正式 DEM 完全隔离。

### 10.4 E1 shadow 诊断标准

- 运行参数、二进制、输入和代码版本冻结；
- GF-3 时间精确值或时间窗不确定性明确；
- E1 上游和下游边界的限制被记录；
- 不对 E1 参数进行优化；
- 输出 CSI/POD/FAR/F1/IoU、面积比、阈值敏感性和时间窗敏感性；
- 官方峰值信息与小时序列峰值分开比较；
- 报告明确写明 `SHADOW_DIAGNOSTIC`，不改变 S12 状态。

### 10.5 自动化测试

本轮新增测试应至少覆盖：

- HOO 数学/空间/时间测试 10 项；
- GF-3 时间、配准、共同有效掩膜、NoData 和分类差分测试 10 项；
- channel topology / cell adjacency / meander shortcut / confluence / collision 测试 14 项；
- SWOT field mapping / quality tiers / vertical datum / time handling 测试 8 项；
- manifest / hash / official-file immutability / gate isolation 测试 8 项。

目标不少于 50 项新增/扩展测试；所有旧测试必须继续通过。测试通过数不替代物理验收。

### 10.6 最终门禁

本轮结论只能为：

- `P24R1_COMPLETE_DIAGNOSTIC_ONLY`；
- `P24R1_PARTIAL_BLOCKED_DATA`；
- `P24R1_BLOCKED_GEOMETRY`；
- `P24R1_BLOCKED_TIME_METADATA`；
- `P24R1_BLOCKED_TOPOLOGY`。

不得输出 `S11_PASS`、`S12_PASS` 或 `MODEL_VALIDATED`。

---

## 11. 最终交付目录

```text
reports/plan24_r1/
  P24R1_00_inventory.md
  P24R1_01_HOO_method.md
  P24R1_01_HOO_results.md
  P24R1_04_GF3_acquisition_time_audit.md
  P24R1_05_GF3_water_mask_method.md
  P24R1_06_E1_shadow_protocol.md
  P24R1_07_topology_baseline_audit.md
  P24R1_08_topology_algorithm.md
  P24R1_09_candidate_geometry_decision.md
  P24R1_SWOT_field_audit.md
  P24R1_14_final_adjudication.md
  manifests/
  figures/

data/processed/plan24_r1/
  hoo_candidates.gpkg
  station_channel_assignment.csv
  station_cross_sections.gpkg
  hoo_station_timeseries.parquet
  hoo_section_flux.parquet
  gf3_product_inventory.csv
  gf3_time_evidence.csv
  swot_reach_node_crosswalk.csv
  swot_quality_flag_frequency.csv

data/derived/plan24_r1/
  gf3/
  topology/
  channel_burn_candidates/

scripts/plan24_r1/
src/lfp/diagnostics/plan24_r1/
tests/plan24_r1/
runs/diagnostics/PLAN24-R1/
```

最终报告必须附：Git commit、Python 环境、主要库版本、solver binary hash、输入数据 hash、脚本 hash、配置 hash、实际命令、开始/结束时间、运行日志、测试结果。

---

## 12. Agent 执行启动指令

将以下内容作为 Agent 的任务入口：

> 请完整阅读仓库根目录 `PLAN.md`、`PLAN22_S11_1.md`、`PLAN23.md`、当前 `reports/plan24/` 下所有 P24-01 产物，以及本文件 `PLAN24-R1_水文观测算子_GF3与河曲拓扑联合修复实施计划.md`。严格按 P24R1-00 至 P24R1-14 的依赖顺序执行。开始前先检查工作区状态和所有输入哈希。先完成只读审计，再开发隔离脚本和测试。不得覆盖正式 DEM、正式配置、E2 基准或 E1 原始输入。不得根据 RMSE 选择站点位置、断面或拓扑。所有模型运行均为 diagnostic/shadow，S11/S12 门禁保持原样。遇到资料缺失、算法不可表示或单位/坐标/垂向基准不明确时，停止对应子任务并生成明确的 blocked report，不得编造数据或自动补齐。每个工作包完成后先运行测试、生成 manifest 和报告，再进入下一包。完成后给出逐工作包状态表、关键证据、尚未解决问题、实际运行命令和下一阶段建议。

### Agent 每个工作包的输出格式

每完成一个工作包，必须先写：

1. `状态`：PASS / PARTIAL / BLOCKED / FAIL；
2. `实际执行的命令`；
3. `修改的代码文件`；
4. `未修改的正式文件证明`；
5. `输入和输出 hash`；
6. `测试数和失败项`；
7. `主要数值结果`；
8. `证据等级`；
9. `未确认问题`；
10. `是否允许下一工作包启动`及理由。

不得仅输出自然语言总结而不附具体文件和数值产物。

---

## 13. 本计划的主要学术与技术依据

1. **NASA SWOT RiverSP Version D 产品说明**：Reach/Node 产品包含 WSE、河宽、面积、坡度、流量估计以及 PRD/SWORD 预定义河网拓扑；WSE 参考 WGS84 椭球高程。数据使用必须记录版本和高程参考。  
   - PO.DAAC RiverSP D：<https://podaac.jpl.nasa.gov/dataset/SWOT_L2_HR_RiverSP_D>  
   - Reach D：<https://podaac.jpl.nasa.gov/dataset/SWOT_L2_HR_RiverSP_reach_D>  
   - NASA Open Data Node D：<https://data.nasa.gov/dataset/swot-level-2-river-single-pass-vector-data-product-version-d>
2. **NASA PO.DAAC SWOT Quality Flag 示例**：RiverSP 有 overall `reach_q`/`node_q` 和变量级质量标记；典型值 0=good、1=suspect、2=degraded、3=bad。字段必须按具体产品说明映射。  
   - <https://podaac.github.io/tutorials/notebooks/datasets/SWOT_quality_flag_demo.html>
3. **SWOT Version D 转换公告**：Version D 使用更新的处理算法、校准参数和地球物理模型，不能混用 C/D 版本而不做版本记录。  
   - <https://podaac.jpl.nasa.gov/announcements/2025-04-24-SWOT-Science-Data-Products-Transitioning-from-Version-C-to-Version-D-on-April-28-2025>
4. **Altenau et al. (2021), SWORD: A Global River Network for Satellite Data Products**：SWOT RiverSP 的河段/节点基于 SWORD 河网；PRD ID 与 MERIT-Hydro/GRWL ID 不能未经 crosswalk 直接等同。  
   - <https://doi.org/10.1029/2021WR030054>
   - SWORD 官方记录：<https://zenodo.org/records/15299138>
5. **Uhe et al. (2021), Model cascade from meteorological drivers to river flood hazard: flood-cascade v1.0, GMD**：河网粗化会把空间上接近后又分离的 tributaries 错误合并；通过显式指定 channel-cell links 可避免不希望的通道连接，尤其适用于 meandering river sections。该思想为本计划拓扑硬约束的直接依据。  
   - <https://gmd.copernicus.org/articles/14/4865/2021/>
6. **LISFLOOD-FP subgrid channel research (2023), GMD**：河槽和洪泛区的有效水力表达不能仅依赖粗网格 DEM；需显式处理河道与洪泛区的水量交换。  
   - <https://gmd.copernicus.org/articles/16/3291/2023/>
7. **Advancing river bathymetry mapping through physics-informed neural networks and SWOT satellite observations (2026), Remote Sensing of Environment**：多时相 SWOT WSE、河宽、流量和 Manning 先验可用于河床反演，但问题具有可辨识性限制；糙率不确定性会显著影响河床反演。该研究支持后续 P24-R2，不支持在本轮无约束反演。  
   - <https://doi.org/10.1016/j.rse.2026.115481>
8. **Satellite Video Remote Sensing for Flood Model Validation (2024), Water Resources Research**：边界流量不确定性会影响模拟淹没范围和验证指标，卫星观测时刻不匹配也是重要不确定性。因此 E1 必须同时报告 forcing 与观测时间窗敏感性。  
   - <https://doi.org/10.1029/2023WR034545>
9. **Flood Detection with SAR: A Review of Techniques and Datasets (2024), Remote Sensing**：植被双次反射、城市 layover/shadow 和地形阴影会使 SAR 水体分类产生误判，需建立不确定/排除区。  
   - <https://www.mdpi.com/2072-4292/16/4/656>
10. **GF-3 产品结构说明**：原始产品通常包含主 `*.meta.xml`、影像、入射角 XML 及其他辅助文件；必须尽量从原始元数据恢复采集时间和成像模式，不能只依据 GeoTIFF 标签。  
    - <https://catalyst.earth/catalyst-system-files/professional-help/references/gdb_r/Gaofen-3.html>
11. **LISFLOOD-FP 原项目计划**：S11/S12 门禁和评价要求以仓库当前 `PLAN.md` 为准；P24-R1 不得修改。  
    - <https://github.com/jiabingxiing/1215LISFLOOD/blob/master/PLAN.md>

---

## 14. 最终裁定原则

本轮成功不以“让 S11 通过”为定义，而以三个科学问题是否得到更清晰、可复核的答案为定义：

1. 我们是否建立了一个不依赖任意移动站点、能够表达岸上站址与测验断面差异的观测算子？
2. 我们是否获得了真正可追溯的 E1 GF-3 时空观测掩膜，并量化了过境时间和 SAR 分类的不确定性？
3. 我们是否消除了河曲颈部非物理河槽捷径，同时不破坏真实河网连通性？

如三项均完成，P24-R1 可以判为 `P24R1_COMPLETE_DIAGNOSTIC_ONLY`，然后再进入 P24-R2：SWOT 纵向水面线与多源约束河床候选反演，以及局部 12.5 m 水动力试验。

S11 正式 FAIL 状态、S12 正式 LOCKED 状态继续保持，除非后续按原有正式门禁独立通过。
