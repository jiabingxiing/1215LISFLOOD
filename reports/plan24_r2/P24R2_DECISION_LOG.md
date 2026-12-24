# P24-R2 决策日志（append-only）

每条决策写明：证据、反证、未解决问题、人工确认点。预合并离线阶段的旧条目原文保留在文末“历史条目”中，均已作废。

## 2026-12-19 / MERGE-01 后置状态
- **事实：** PR #1 `jiabingxiing/1215LISFLOOD#1`（head `e47a4263…`，base `master`）已由人工创建并合并，merge commit `a61a24481f05c34ae127a74b35a90b5cf007b054`（mergedAt 2026-12-19T12:39:48Z）。预合并审查产物（diff 分层、敏感项、门禁、45 项哈希、132 测试）保留于 `reports/merge_audit/`，其“PR 未创建”状态由本条更新为已合并。
- **未解决问题：** 无。P24-R1 仍为 `P24R1_COMPLETE_DIAGNOSTIC_ONLY`，S11 FAIL / S12 LOCKED / `allow_e1_execution=false` 未变。

## 2026-12-19 / P24R2-00 合并后初始化
- **决策：** 分支 `plan24-r2` 以 merge commit `a61a244` 为起点（HEAD == origin/master）；预合并离线阶段的全部 R2 产物作废，逐 WP 重做。证据：`P24R2_00_initialization.md`、`P24R2_BASELINE_LOCK.json`（28 个正式文件与 P24-R1 冻结哈希逐项一致）。
- **决策：** 预注册实验编号与单因素门禁（`P24R2_experiment_registry.json`）：几何阶段唯一变化文件 = `dem.asc`；糙率阶段唯一变化文件 = `manning.asc`；其余求解器输入 SHA-256 必须与 C0 逐位一致，否则拒绝启动。
- **决策：** C3（E1 影子事件）与 C2 共用同一走廊栅格，对 E2 不是独立几何，E2 不重复运行；C3 的含义放到 P24R2-12 的 E1 影子一致性复核。
- **环境事实：** GPU 0/1 为他人训练任务占用，不触碰；本项目只用显存 ≤ 2000 MiB 且利用率 ≤ 10 % 的设备（实际用 GPU 2），每次运行前重新读取 `nvidia-smi`；E2 全事件单次约 2 分钟。
- **人工确认点：** 无（计划已规定）。

## 2026-12-19 / P24R2-01 数值内核复核
- **发现（OBSERVED）：** 生产二进制 R02 在 GPU 上复现——薄水膜/干湿邻接的 9 个闭域算例凭空增水（N1：5 → 150,055 m³；M04-B：900 → 217,410 m³）；audit 二进制给出内部面失配（M04-B 112,320 m³）。块边缘、域边界、数组边界的机制与内部相同，未发现 R09 型块边缘索引错误。initcheck 发现首步读未初始化 `dt_field`。
- **决策：** 按计划第 7 条，修复以独立补丁提交（`models/patches/plan24_r2/0001`、`0002`），隔离源码树与构建目录，**生产二进制不覆盖**（C0 基线与正式评分仍以它为准）。证据：`P24R2_01_cuda_kernel_audit.md`、`tests/plan24_r2/test_kernel_audit.py`（12 项）。
- **决策：** 后续物理对照采用“生产二进制主矩阵 + 修复二进制 `-FIXAB` 同输入稳健性矩阵”；结论若在 `-FIXAB` 下改变，降级为依赖 R02 的数值伪影。反证/限制：E2 前 6 h 修复 AB 与生产逐位一致，说明 R02 在 E2 上的实际影响可能很小——全事件影响量在 P24R2-02 用 C0 vs C0-FIXAB 量化。
- **更正记录：** 修复 AB 在本 WP 内经三次构建。v1（`249d41da…`）链式抽干仍不守恒；v2（`70f496fe…`）y 面系数索引错一行，N3/N6 残留造水，被干湿矩阵发现；v3（`f79f719b…`）改正索引并把传播公式改为与 CPU `DryCheck` 相同的净亏缺权重。只有 v3 进入报告与后续工作包。
- **未解决问题：** racecheck 对 ACC 为空真（只查共享内存）；CPU/GPU 时间步序列不同导致限流算例不逐位一致；NoData 路径差异未处理（E2 域内无 NoData）。
- **人工确认点：** 是否在将来重建生产二进制时纳入 0001/0002（本计划不做；属于求解器版本变更，须单独审查和回归）。

---

## 历史条目（2026-12-19 预合并、离线、无 GPU 的会话；已作废，仅供追溯）

### 当时的 P24R2-00 初始化
- 分支 `plan24-r2` 自 `plan24-r1` `e47a4263c5e78318054ba64f5eaa99664010828a` 创建；`master`/`origin/master` 仍为 `a61a24481f05c34ae127a74b35a90b5cf007b054`，未修改。
- **门禁偏差记录**：MERGE-01 本地审查、132 测试、45 项哈希全部通过，但执行环境无 `gh`/GitHub API 凭据，无法创建 PR 或由人工合并。按“不自动合并/不推送 master”红线，保留 master 不动；为继续离线可审计工作，在 plan24-r1 相同内容基线上开展 R2 离线工作包，全部结论标注 `CONDITIONAL_PRE_MERGE` / `DIAGNOSTIC_ONLY`。
- **GPU 实时探测**：`gpu_available=True`；`nvidia-smi` 返回 4 张 RTX PRO 5000 Blackwell；当时执行容器 `/dev/nvidia*` 不存在，无法执行 CUDA ACC 240 h 对照；涉及求解器的 WP 统一标 `BLOCKED`。（后经核实为沙箱限制，非机器状态。）
- 正式门禁不变：S11 仍 FAIL；S12 仍 LOCKED；`allow_e1_execution=false`；E1 仅影子诊断，不用于调参。
- 冻结基线：`runs/E2/50m-s11best-imerg`（不重跑覆盖；如需重跑须新唯一目录）。
- 单因素规则：几何对照仅改河槽几何；糙率对照仅改漫滩 n；其他输入 SHA-256 必须一致。
- 不改变观测口径/测站/门限；HOO 候选全部并列；`Q_n` 为局部法向断面积分流量。

### 当时的阶段执行记录（全部被 2026-12-19 合并后重做取代）
- P24R2-01：R02 源码确认（CUDA local WDweight 不写回），GPU 缺失导致 CUDA 测试/sanitizer 无法执行；CPU M04-B 通过并与历史逐位一致；维持 BLOCKED。
- P24R2-02：C0 独立评估完全复现（E_mass=0.002465，两站指标差 0，481 帧无 NaN/负水深）；无 GPU 不做新 240h 重跑。
- P24R2-03：发现 C2/C3 为同一拓扑几何（仅事件 E2/E1 不同），且冻结 50m 候选混入 partitioned 聚合差；派生单因素 C2a（95 格变化，max 34.29m），不覆盖 R1。
- P24R2-05：无水动力证据，按规则保留 C0；冻结 C0 几何与主槽保护掩膜。
- P24R2-06/07：CLCD/Esri 全量哈希与面积分数完成；守恒误差<2e-7；两源主类不一致 26.4%；Esri 元数据/图例缺失标 UNKNOWN。
- P24R2-08/09：主方法=并联输水能力调和；R0 逐位复用基线，R1/R2 生成并通过主槽保护；R3 因语义/元数据融合不足 NOT_GENERATED。
- P24R2-04/10：无 GPU，240h 单因素水动力对照保持 BLOCKED，不伪造指标。
- P24R2-11：DIAGNOSTIC_ONLY 阶段总结；S11 FAIL/S12 LOCKED/E1 影子属性不变。

## 2026-12-20 / P24R2-02 E2 C0 基线重现与锁定
- **结果（REPRODUCED）：** 冻结 C0（`runs/E2/50m-s11best-imerg`）在新的唯一目录 `runs/plan24_r2/P24R2-C0-E2-BASE{,-FIXAB}` 逐位复现：1443/1443 快照 SHA-256 一致；eval.json 与冻结 eval 完全相等；`scripts/12_evaluate.py` 原样运行与快速评估逐字段相等；快速读取器抽检逐位一致。E_mass prod=0.002465 / fixAB=0.002614，两站指标与 P24-R1 报告一致（宁明 0.8755/1.2348/+1.47 h；县城 0.8700/1.0103/+8.05 h）。481 帧无 NaN/Inf/负水深。
- **决策：** 以 prod run 作为 P24R2-04/10 的对照基线；C0-FIXAB 差值（E_mass +6.0e-5，县城峰时 −0.07 h，RMSE −0.0001 m）作为全事件数值包络（max|Δh|≈0.50 m，0.19 % 格次水深有差）。R02 修复对 E2 全事件影响小但不为零，全部候选对照需在两种二进制下同号且超出包络才可归因。
- **未解决问题：** 正式 E_mass 仍 > 1e-3 → S11 FAIL 状态不变，全部对照标 `DIAGNOSTIC_ONLY`。
- **人工确认点：** 无。

## 2026-12-20 / P24R2-03 几何候选审计
- **结果（REPRODUCED）：** P24-R1 冻结候选 7 个栅格哈希与 `P24R1_11_candidate_versions.json` 逐项一致；`scripts/09_case.py` 冻结构建器原样重建 C0 全部输出逐位一致（True）。
- **发现（OBSERVED）：** R1 冻结 C2 50 m 栅格叠加了"候选占比<0.25 改用 16 子格均值"的聚合规则：5884 个窄河槽格被均值化（最大壅高 57.64 m、回填 52.8 Mm³），其中 407 格反而低于天然面（陡坡段均值低于窄槽最小床面）。该规则 S11 已证明会抹平明江深槽——C2 对 E2 不是纯几何因子。
- **决策：** 按"任何修正创建新版本"规则派生 C2a（R1 候选走廊 12.5 m + C0 同一构建器聚合规则；改变 95 格、全回填、max 34.29 m、K0=K3=0、符号违例 0），登记为 `P24R2-C2A-E2-GEOM{,-FIXAB}`；P24R2-04 以 C2a 为单因素主候选、C2 原样用于说明聚合规则的影响。C3 与 C2 同走廊栅格，对 E2 不是独立几何，不重复运行。
- **未解决问题：** 真实测验断面 UNKNOWN；垂向基准未闭合；12.5 m collision 601 格在 50 m 单床面下不可表达；剖面逆坡/洼地只标记未平滑。
- **人工确认点：** C2a 为派生新版本（非替换 R1 冻结件），符合计划第 8 条。

## 2026-12-20 / P24R2-04 几何单因素水动力对照（6 run 完成，PASS）
- **结果（OBSERVED，DIAGNOSTIC_ONLY）：** C0/C2/C2a × {prod, fixAB} 全部 rc=0、481 帧健康、无 NaN/负水深；单因素门禁：除 dem.asc 外全部求解器输入 SHA-256 与 C0 逐位一致，候选 dem.asc 与 P24R2-03 审计对象一致。
- **C2（R1 冻结 partitioned 原样）：** 宁明改善（NSE +0.0167、RMSE −0.086 m）但县城全面恶化（NSE −0.024、RMSE +0.090 m、峰时 +0.72 h）——站点间权衡；max|Δh| 12.24 m（包络 0.499 m）、|Δh|≥0.1 m 面积 85.4 km²；逆链程穿面峰值 1045→2623 m³/s（×2.5，指向聚合规则制造的壅高门槛泄流）。HOO 候选指标 125 项恶化 / 57 项改善 / 18 项包络内。
- **C2a（单因素走廊几何）：** 两站官方指标变化 ≤0.002（宁明 NSE +0.0002、RMSE −0.0006；县城 NSE −0.0004、RMSE +0.0015），多数在包络内或刚超包络；水位改变断面 80 个中预期段仅 2、其上游 41、下游 37——廊道内变化沿河道上传，量级小；max|Δh| 3.996 m 集中于改造格附近；HOO 汇总 82 恶化 / 61 改善 / 57 包络内，无一致改善信号。孤立水体/振荡/面闭合与 C0 同量级（面闭合 0.11 %，连续方程闭合）。
- **初步判读（供 P24R2-05 裁定）：** C2 的"改善"与"恶化"同源于 partitioned 聚合规则（第二因子），不是走廊拓扑本身的贡献；C2a 证明纯走廊几何对两站指标的净影响接近数值噪声，无多指标一致改善。按计划决策规则 1/3，倾向保留 C0；正式裁定在 P24R2-05 报告给出。
- **未解决问题：** 正式 E_mass 未达标（全部候选仍 >1e-3）；RMSE_rise 与县城峰时差距门限远（1.01 m vs 0.30 m、8.0 h vs 3 h）——几何不是这两个误差的主导因子。
- **人工确认点：** P24R2-05 的采纳/拒绝裁定。

## 2026-12-20 / P24R2-05 河槽几何决策与冻结
- **决策（REPRODUCED，机械应用计划规则）：** 保留 C0；拒绝 C2 与 C2a；C3 与 C2 同走廊栅格，对 E2 无独立裁定对象。规则命中：规则2（C2 改善宁明/恶化县城的站点权衡，机制=partitioned 聚合规则第二因子而非走廊拓扑）；规则1（C2a 无多指标一致改善，两站官方指标变化 ≤0.002、方向不一致）；规则5（全部 run 正式 E_mass > 1e-3 → 裁定 DIAGNOSTIC_ONLY，S11 FAIL 不变）。
- **冻结：** `geometry_freeze.json`：C0 dem.asc `38910793…` + 走廊 `corridor_12.5.tif`；构建器 `scripts/09_case.py` 逐位重建=True；主槽保护掩膜 `channel_protection_mask_50m_C0.tif`（33283 糙率主槽格）。
- **对下一阶段的约束：** P24R2-06 起糙率实验固定 C0 几何，唯一允许变化文件 = `manning.asc`。
- **反证/限制：** 几何候选未改善 RMSE_rise（县城 1.01 m vs 门限 0.30 m）与县城峰时差（8.05 h vs 3 h）——几何不是这两个误差的主导因子；真实验证断面 UNKNOWN，几何结论受观测算子不确定性限制。
- **人工确认点：** 无（规则机械应用）。

## 2026-12-20 / P24R2-06 土地覆盖数据审计
- **事实（OBSERVED）：** CLCD 目录 37 个文件（含随附分类工作簿与省切片 zip，zip 完整性 OK）；Esri 8 图幅。CLCD 类别表来自随附工作簿（1–9 类）；Esri 本地无说明 → 类别语义按公开文档转写（INFERRED、需人工核验）；两源许可均 UNKNOWN（本地无许可文件）。
- **发现：** Esri 图幅分属 UTM 47/48/49/50 带；域四角全含的仅 48Q（按各图幅真实 CRS 变换域框后判定——初版脚本误用固定 32648 判定，已修正并复跑）。
- **决策：** 域内使用 CLCD 广西切片（30 m，Albers）+ Esri 48Q（10 m，EPSG:32648）；两源都只作 2026-07 事件的静态土地覆盖代理（年份语义不一致、非瞬时地表状态）。许可 UNKNOWN → 派生产品不得对外再分发，须人工核对许可。
- **人工确认点：** Esri 类别语义与许可的核验。

## 2026-12-20 / P24R2-07 统一分类与面积分数
- **决策（方法）：** 最近邻重投影到与 50 m 网格对齐的 10 m 子格（GDAL warp；处理 CLCD Albers↔UTM ~0.6° 网格旋转）→ 5×5 子格精确计数得类别面积分数；面积守恒按构造成立（Σf_k = valid_fraction，实测最大偏差 ≤1.2e-7）。不做最近邻"类别码"重采样到 50 m（那是计划明确禁止的做法）。
- **事实（OBSERVED）：** CLCD 域内 valid=1.0000（NoData 仅边缘 1.8e-6）；Esri valid=0.99991、Cloud=8.3e-5；有效面积 3990.8/3990.6 km²。两源 50 m 主类一致率 73.5%（主槽内 66.4%）——主要系统性差异为 CLCD crop/grass 细分 vs Esri rangeland 广义类。
- **决策：** crosswalk 显式保留 UNKNOWN（NoData/Clouds/未定义类）；Esri `Flooded vegetation` 与 `Rangeland` 单列（置信 low、needs_review=true），不并入 wetland/bare；R3 融合只能在语义层按质量权重处理，不得按类 ID 平均。
- **人工确认点：** 低置信映射（flooded_veg/rangeland）在进入 R3 前需人工核验。

## 2026-12-20 / P24R2-08 等效糙率算法与微基准
- **ACC 摩阻审计（OBSERVED）：** 面上 n=0.5(n_owner+n_nghbr)（compute_q.cu:133-141）；摩阻项 q_new=(θq−g·dt·h·Sf)/(1+g·dt·h·n²|q|/h^(10/3))·length（:237）；LoadManningsn（input.cpp:914，NoData→FPn）；non_uniform_n=nfilename 非空（cuda_acc_nugrid_simulate.cu:110-112）。结论：等效 n 聚合作用于格尺度 n 场，面平均语义不修改。
- **微基准（REPRODUCED）：** 10 m 细网格真值 vs 50 m 聚合（3600 s、恒定 2 m³/s 入流、GPU 实跑 18 run）：PAR=rms(0.0174)＜arithmetic(0.0292)＜harmonic(0.0971)；SER=harmonic(0.0320)＜arith(0.0848)＜rms(0.1007)；MOSAIC=harmonic(0.0070)；CHAN_FP/均匀场对公式不敏感（<0.8%）。均匀保持/置换不变/NoData 不参与/n∈[n_min,n_max] 全部通过单元测试。
- **与经典理论的偏差（INFERRED，如实报告）：** 稳态等深理论预测并联→harmonic 最优、串联→rms 最优；瞬态 ACC 实测相反。机制候选：瞬态波前分段阻力、ACC 面平均算术语义、斑块水深不等。不构成选优依据，只构成不确定性。
- **决策：** 主方法=harmonic（并联输水能力守恒；E2 洪泛区为非组织化斑块镶嵌，该情形经验最优且物理可解释），对照方法=rms（串联阻力）。两法构成 R1/R2/R3 的不确定性包络；若两法结论不同则按计划保留不确定性、不进入精细率定。
- **人工确认点：** 无（方法选择有微基准与物理解释双重依据）。

## 2026-12-20 / P24R2-09 糙率场 R0/R1/R2/R3
- **R0：** 冻结基准 manning.asc 逐位复用（SHA 断言通过），不顺手修正。
- **方法修正（过程记录）：** 初版 harmonic 公式在部分覆盖（Σf<1）下给出 n>0.15 的非物理值；改为部分覆盖正确式 n_eff=Σw f/Σ(w f/n)（自然夹紧到贡献类别 [n_min,n_max]）。初版 ASCII 写出方向与项目约定（io.py write_asc，内存 row0=文件首行）不一致导致主槽保护在"读回校验"中失败；改回项目约定后 33283 个主槽格逐位保护通过（channel_protected=True）。
- **R1/R2/R3：** n∈[0.025,0.15]；改变格 ~155 万（漫滩全覆盖更新）；无效覆盖格保持 R0 原值（预注册策略，不填补）。R3 融合条件（预注册、先于模型表现）：同年 2025=True、语义覆盖率 1.0≥0.95、有效率 1.0/0.99991≥0.99 → 触发生成；权重 CLCD=覆盖率、Esri=覆盖率×0.9（flooded_veg/rangeland 置信 low 的整体折扣）。n 先验=PLAN §10.1 区间 + ADR-0005/config 采用值（n_prior.csv 逐条带来源；wetland 区间端点为经验扩展，需人工核验）。
- **人工确认点：** wetland/flooded_veg/rangeland 的 n 区间端点与 Esri 语义折扣 0.9（先验设定，非拟合）。

## 2026-12-20 / P24R2-10 固定几何的糙率对照
- **结果（OBSERVED，DIAGNOSTIC_ONLY）：** R1/R2/R3(+R1/R2 FIXAB) 5 run 全部 rc=0、481 帧健康；单因素门禁（除 manning.asc 外逐位=C0）与主槽逐位保护通过。E_mass：R1 0.002492 / R2 0.002488 / R3 0.002490（C0 0.002465）。
- **多指标判读：** R1 两站 RMSE 微幅改善（−0.002/−0.010 m，包络边缘）；R2/R3 峰时两站同时提前 0.37–0.70 h（生产与 FIXAB 同号，系统性信号）但宁明 RMSE 恶化 +0.035/+0.018 m——峰时改善与幅度权衡并存。河段槽蓄/面闭合/淹没面积与 C0 同量级。
- **过程更正：** 初版门禁逻辑把无因子基准（C0/C0-FIXAB）也要求 factor_file==manning.asc 导致误 FAIL；修正为基准预期 factor_file=None。另：C0-FIXAB 缺席 ORDER 使 hoo_delta 崩溃一次；reach_peaks 未在重入路径计算崩溃一次。均修复后全链 PASS（83 测试）。

## 2026-12-20 / P24R2-11 阶段裁定
- **裁定（机械引用上游 manifest，不新造指标）：** 11 个 WP 全 PASS。几何：保留 C0（拒绝 C2/C2a）；糙率：暂不替代 R0（R1 无稳定多目标优势、R2/R3 站点间反向权衡），R1/R2/R3 保留为诊断证据；融合：R3 未优于单源清晰度 → 不作默认。正式状态不变：S11 FAIL / S12 LOCKED / `allow_e1_execution=false` / E1 仅影子。
- **主导误差指向：** 县城 RMSE 1.01 m（门限 0.30）与峰时 +8.0 h（门限 3）远超门限，几何与糙率候选均未改善 → 指向河道水力学结构性误差（断面形状/坡降/下游控制/槽滩交换参数化），是下一阶段（E3 前）单因素诊断的优先方向。
- **人工确认点：** 下一阶段方向选择（真实断面调查/垂向基准闭合/独立淹没观测/结构性试验）。

## 2026-12-20 / P24R2-12（可选）E1 影子一致性复核
- **决策：** NOT_RUN。E1 事件输入网格（1075×658，R1 旧 builder 域）与本阶段冻结 C0 几何（1075×1485）不兼容——边界/初场/出口识别全部不匹配，"旧 builder 地形 + 当前几何"的拼接被计划明确禁止。本阶段以 R1 冻结影子运行（E1_SHADOW_FULL_SPINBASE）的一致性结果为准（E_mass 0.001297 修正出口符号口径；县城 WSE 峰 102.38 m @ +34.4 h；SHADOW_DIAGNOSTIC）。
- **过程更正（如实记录）：** 首次尝试的运行目录误复制了 R1 res.mass（复制循环未排除求解器输出），防覆盖保护拒跑，eval 误基于旧输出——污染目录已删除；该事件验证了 run_solver 防覆盖保护与"每 run 唯一目录"约定的必要性。
- **E3 前提：** 若未来做 E1 域重构（658→1485 列对齐 C0），必须先做边界/初场的域映射审计并单因素验证；E3 才是真正未暴露的独立验证事件。
- **人工确认点：** E1 域重构是否纳入下一阶段（涉及新 builder，需单独审查）。

## 2026-12-20 / 新路线图 WP00：分支审查和分阶段合并策略
- **来源：** `PLAN24_R2_next_algorithm_roadmap.md`（用户输入，未入库；本 WP 先于其入库提交提交于 plan24-r2）。
- **裁定：** 不整体合并 plan24-r2 → master。分类：A（代码/测试/工具，36 文件 0.50 MB，可整理 P24R2-ENG PR）/ B（manifests/reports，112 文件 31.35 MB，待矩阵冻结）/ C（派生栅格与 run 元数据，476 文件 57.17 MB，含 CLCD/Esri 派生 → 许可 UNKNOWN 不推公开 GitHub）/ D（0，未发现原始数据/凭据入库）。
- **核验：** master 无独有提交（0⟵22 fast-forward）；624 文件/44.4 万行 diff 逐类归档；215 项测试（132+83）干净复测通过；42+6+2+1 哈希本地重建全部一致；S11 FAIL / S12 LOCKED / E1 锁 / 事件窗 / 门限未变。
- **计划与仓库差异（报告不覆盖）：** 路线图称"C0 vs C2a、R0 vs R1/R2 对照尚未完成"，但 P24R2-04/05/10（同日早些时候）已完成并裁定（保留 C0、拒绝 C2/C2a；R1/R2/R3 暂不替代 R0）。路线图 §0 的"当前已知状态"以 P24R2-00 时点为底，晚于实际进度。已在 BRANCH_AUDIT §6.3 与 MERGE_SCOPE.yaml `plan_vs_repository_discrepancies` 登记。
- **C2a_bed_50m_e2.tif 发现：** 路线图点名的该文件是 2026-12-19 21:13 的预备版（未入库、无 manifest 哈希、量化与仿射和正式 C2a_builder_50m_E2.tif 不同、无 run 引用）；正式谱系见 P24R2-03。MERGE_SCOPE 登记 D3。
- **禁止事项：** 未 push、未合并、未改门限；WP00 产物仅 reports/plan24_r2/（提交 567c710）。

## 2026-12-20 / 新路线图 WP01：C0/C2a 实验契约和基线复现
- **契约闭合（PASS）：** 单因素门禁成立——C0 与 C2a 的 8 个求解器输入中仅 dem.asc 不同（38910793… vs 7c817254…，现场重算与 manifest 一致）；run.par 参数字典逐项相同；同一生产二进制（e076598c…，C0/C2a/基线锁三处一致；C2a-FIXAB 为独立稳健性轴）；评分脚本与 HOO 算子 5 项与 R1 冻结哈希一致。
- **C2a 派生谱系：** R1 冻结 12.5 m 走廊（ec801b24…）+ 候选床面（abd63ce8…）→ 冻结构建器 09_case.py → C2a_builder_50m_E2.tif（5b4365e8…）+ C2a_dem_50m_E2.asc（= run 输入 7c817254…）。预备版 C2a_bed_50m_e2.tif 标记 UNKNOWN，不进契约。
- **重复性：** 当前 GPU 环境 6h 短窗重跑（P24R2-WP01-REP6H，GPU 2，rc=0）与 2026-12-19 23:36 历史锚点 P24R2_01_E2_6H/gpu_prod 13/13 快照逐位一致（wd/Qx/Qy max|Δ|=0）；全事件重复性沿用 P24R2-02（1443/1443 快照逐位、eval.json 逐字段相等）。
- **浮点容限预登记：** 同二进制同 GPU 期望逐位一致；fixAB vs prod 全事件包络 max|Δh|≈0.575 m（任何候选−C0 差异须小于该包络才可归因物理因子）。
- **对既有 run 的覆盖裁定：** 既有 P24R2-04 的 C0/C2A run manifest 满足本契约（同一契约逐项核验通过）；WP05 启动裁定推迟到 WP02–WP04 完成后统一给出。
- **过程更正：** 初版契约把 C2a-FIXAB（修复二进制）也要求与生产二进制一致 → 误 FAIL；修正为"正式对照轴同二进制、FIXAB 独立登记"。6h 历史锚点 run.log 无快照时间行（不带 -v），比较改按快照文件索引。

## 2026-12-20 / 新路线图 WP02：ACC 适用性和求解器结构误差
- **Fr 剖面（OBSERVED，生产二进制 C0 全事件 481 快照只读）：** 研究河段走廊（109 断面）主槽 p95 Fr≈0.28 亚临界（涨/峰/退三阶段一致）；洪泛区 Fr p95 ≤ 0.12。全域 Fr>1 格：峰顶 24 / 退水 107，其中深水（h≥0.3 m）12/17、薄水膜 12/90。
- **深水急流归属（dem.asc 头部坐标 + model.bci 线段距离）：** (a) zuojiang（左江）QVAR 入流点 (695539,2471072) 下游 ~2.3 km 河道 6 格持续 Fr 1.5–2.1（u 5.5–8.7 m/s）——入流射流未消能；(b) 北侧 FREE 出口段 25–276 m 跌水带 5–6 格。河段走廊内部仅 k=64 孤立格（CAUTION_LOCAL）。
- **风险分区：** OK 32 / FRONT_THIN_FILM 76 / CAUTION_LOCAL 1（109 断面）。薄水膜旗为干湿前锋正常形态；P23-07 S2 已证 ACC/FV1 在该区结构分歧最大（储量比 0.024），列入谨慎证据。
- **solver 对照裁定（预注册不重跑）：** P23-07 全域 ACC vs FV1（同二进制 e076598c = 当前生产，同输入仅 solver 标志）重核哈希一致；FV1 站点 NSE 恶化且储量 +310 Mm³，两求解器均不合观测 → 差异不能单独归因 ACC；DG2 在本 CUDA fork 源码不可用（grep 无 dg2）→ 如实记录，不做不等价替代。正式对照轴沿用 ACC。
- **过程更正（如实）：** 初版 Fr 漏除 h（把单位宽流量当速度）高估 ~h 倍；两轮临时定位脚本坐标基准错误（N 段当点、GeoTIFF 顶边 Y 当 yll +13.75 km），错误中间结论均未进入产物，最终以头部坐标+线段距离+深水/薄水分层为准。
- **交接 WP04：** zuojiang 与 upstream 双 QVAR 入流的幅值/时程/重复计入审计为必查项。

## 2026-12-20 / 新路线图 WP03：河宽、断面和河槽几何审计
- **109 固定 chainage 断面（P24-R1 冻结断面库，250 m 间距）：** 有效 108（k=32 急弯切向掠过窄走廊，band 定义局限，走廊未缺失）；主槽带宽中位 147.5 m（62.5–227.5），与 P24R2-03 站点锚定断面 115–195 m 一致。
- **SGC 评估：** 横断面不同 50 m 格数中位 3（1–6）；**22.2% 断面 <3 格**。结论（评估性，非门限）：河宽处于 50 m 网格边界分辨率，烧槽可表达平面连通与储水但窄断面形状必然失真；若 WP05 差异落包络内，按路线图优先评估 SGC/1D–2D 耦合而非继续调烧槽参数。
- **纵剖面：** 平均坡降 −3.01e-4；38 个局部逆坡（最大 +3.8e-3）、最大相邻跳变 1.10 m，与 P24R2-03 profile_flags 一致（同走廊床面）；C0↔C2a thalweg 0 断面差异（95 格改动全是带内回填抬升）。
- **C2a 改动范围：** 95 格全部抬升（max 34.29 m 局部回填），走廊内 87 / 走廊外 8（后者经 P24R2-03 K0–K3 审计在候选设计足迹内；"走廊外"系糙率保护掩膜更窄口径 vs 候选足迹口径的口径差）→ 无洪泛区意外改动，不触发 BLOCK。
- **储水：** 走廊控制体 bankfull Δ −0.222 Mm³（−0.012%）；烧槽口径 Δ −0.35 Mm³（P24R2-03 账本）。两种口径一致：C2a 净储水影响 ≤0.07%，量级与 P24R2-04/05"接近包络"裁定一致。
- **过程更正：** 初版 n_cells_50m 误用 2.5 m 采样点数（40 格假象）→ 更正为不同 50 m 格计数（中位 3），SGC 结论随之修正；12.5 m 分数栅格（1680 列）与 E2 域（1485 列）不对齐无法直接差值，如实记录并以 P24R2-03 构建器逐位复现为聚合一致性依据。

## 2026-12-20 / 新路线图 WP04：边界条件、支流和测站观测算子审计
- **强迫档案（E2_FORCING_AUDIT.csv，5 分量）：** 上游=那堪 80703500 实测 QVAR（35–5760 m³/s，0 缺测）；左江=龙州 80702200 实测 QVAR（584–1380）；明江上游 1270 km² 无实测站——area_scaling 外推（α∈{1.0,0.7}）已登记但 E2 未启用注入（东边界 closed，域外汇水并入净雨/初场假定）→ **边界幅值不确定性主导未解项 UNKNOWN**；净雨=IMERG v07 net_scs（241 h，AOI 已修正）；初始场=48 h 稳态预热（哈希锁定）。bci 与冻结 manifest 一致。
- **测站观测算子（GAUGE_OBSERVATION_OPERATOR.md）：** 宁明官方坐标距最近河槽中心线 460 m（路线图点名问题已量化）、县城 67 m、那堪 189 m（坐标证据 B 级冲突保留）；HOO-A/B/C/D 40 候选并列（R1 冻结哈希 5 项重核一致）；真实测验断面 UNKNOWN；垂向基准 delta 低水反解 ±0.26 m、县城豁免（S≈1e-5 回水不可识别）、绝对水位不可报、沿河插值禁止。
- **E_mass 对账（E2_MASS_BUDGET_RECONCILIATION.md）：** 外部 0.002465（FAIL 未变）主归因=记账口径（solver.t float 时钟漂移 3828.9 s=0.443% + 边界插值），内部恒等式残差 1.0e-7 m³，R02 数值机制 ~6%（dry-check 289,026 m³ + 面失配 249,705 m³）；内部账本闭合 ≠ 外部门禁通过。
- **不确定性（E2_BOUNDARY_UNCERTAINTY.yaml 预注册）：** 每项标 UNKNOWN/OBSERVED/INFERRED，只登记可辩护范围，不当调参区间。
- **强迫输入冻结条件：** 满足（时间轴/单位/哈希齐备）；测站映射审计留并行（观测不确定性已在案）。

## 2026-12-20 / 新路线图 WP05：正式单因素 C0 vs C2a 全尺度对照裁定
- **前置门禁全部 PASS：** WP01 契约闭合（仅 dem.asc 不同、run.par/二进制/评分/算子锁定、6h 重复性逐位）→ WP02 ACC 诊断（走廊亚临界、对照证据汇编）→ WP03 几何审计（C2a 改动范围/储水/分辨率闭合）→ WP04 强迫冻结（5 分量档案+不确定性预注册）。
- **执行：** 官方 runner `24r2_04_geometry_hydro.py` 幂等重跑 rc=0——既有 6 run（C0/C2a × prod/fixAB 全事件 481 快照）全部缓存复用、矩阵完整；当前 GPU 环境补 6h C2a 现场验证（P24R2-WP05-C2A-REP6H，GPU 2，rc=0，13 快照，vs 6h C0 max|Δh|=2.99 m 局限于改造格下游、无 NaN）。
- **裁定（决策规则）：** KEEP_BOTH_NO_DISTINCTION——两站官方指标变化 ≤0.002（NSE ±0.0004 / RMSE ≤0.0016 m / 峰时差 ≤0.07 h 且 fixAB 轴反号），全部 ≪ 数值包络 0.499–0.575 m 与观测/输入不确定性（垂向 ±0.26 m 为下界，明江上游来水 UNKNOWN 主导）；109 断面峰时差中位 0、非零仅 3 个（≤快照间隔 0.5 h）；河槽储水 Δ +0.001 Mm³、面闭合 0.113–0.114% 同量级。**差异不可归因 → 保留 C0 为预注册参考几何（与 P24R2-05 冻结一致），C2a 留作稳健性候选。**
- **S11 含义：** 不变——两几何 E_mass 0.002465/0.002466 均 >1e-3，RMSE_rise 与县城峰时同在 FAIL 域；不以相对改善代替绝对达标。
- **R1/R2 边界：** 本轮不启动（用户指令与路线图 WP06 门禁）；既有 P24R2-10 五 run 为 DIAGNOSTIC 先例，WP07 启动时复用/核验，WP06 二维等效性未验证前不宣称普适。
- **过程更正：** runner 幂等重跑刷新 reach_definition 自哈希与时间戳（内容逐字段一致，109 断面零移动，如实入库）；station_id 需 dtype=str 读取（int64 索引曾致 KeyError）；官方 deltas 表无 delta 列（用 delta_prod 别名）。

- **冻结链保护更正（WP05 后）：** 官方 runner 幂等重跑刷新了 P24R2_04_geometry_hydro_manifest.json / reach_definition.json / reach_sections.gpkg / 6 个 run 的 derived/reach_manifest.json 的时间戳与自哈希（内容逐字段一致），破坏 geometry_freeze.json（P24R2-05 冻结，不可改）登记的 wp04_manifest_sha256=21d7b9a37a30… 审计链 → 已全部恢复到 24170a2 冻结版本，回归测试 215 passed 恢复。教训：幂等 runner 的"重算自哈希"会污染冻结链，后续重跑前须先冻结派生链文件或让 runner 保留原时间戳。

## 2026-12-20 / 分支推送（负责人指示）
- **指令：** 执行 git commit 并推送到 GitHub（origin/plan24-r2）。未触碰 master；符合 WP00 禁止事项（不 push master/不强推——本分支非 master）。
- **入库范围更正：** 原审计将 C2_R1frozen_dem_50m_E2.asc / C2a_dem_50m_E2.asc 描述为"被 .gitignore 覆盖"——实际是未跟踪；二者为 P24R2-03 正式派生的 run 输入副本（哈希已锁 7c817254…/fb989020…），按负责人指示随分支入库；data/derived/plan24_r2/landcover/ 4 个面积分数栅格按 P24R2-09 糙率场入库惯例一并入库；.workbuddy/（外部工具记忆文件）不入库。BRANCH_AUDIT/MERGE_SCOPE 已同步更正（C 类 482 文件 84.3 MB）。
- **预备版 C2a_bed_50m_e2.tif 维持不入库**（data/processed/ 全目录忽略；谱系 UNKNOWN，见 WP00-D3/WP01）。
- 6h 验证 run（P24R2-WP01-REP6H / P24R2-WP05-C2A-REP6H）按 .gitignore runs 元数据白名单仅入库 run_manifest.json。

## 2026-12-20 / 新路线图 WP05R：C0/C2a 95 格 E2 活动归因与断面 A/P/K/V 曲线
- **只读复核（无新求解器 run）：** 95 格抬升来自 C2a（dz 0.02–34.29 m，中位 0.89），66/95 在 E2 中活动（29 始终干、20 偶发、12 洪峰、34 主槽持续）；活动格最大水深中位 5.70 m、最大流速 3.37 m/s、|Qn| 中位 198 m³/s；95 格储水最大 +0.134 Mm³。
- **断面 A/P/R/K/V 曲线（93 站点+109 官方断面 × 80 水位）：** 93 站点 |ΔK/K| 中位 0.96%、P90 4.66%、最大 31.8%（7 站>5%、1 站>10%），活动站点中位 1.6%、最大 7.0%、无一>10%；109 官方断面仅 k=68 非零（≤3.1%）；顺流向通量占比中位 3.5%（最大 37.6%）。
- **裁定 `STOP_C2A_EXPANSION__KEEP_CANDIDATE`：** 变化格确实活动但 K/V 变化（中位 ~1%）≪ 数值包络与观测不确定性；94/95 格不在 109 官方断面重点河段 → 不扩 C2a。**修正：** WP05 manifest created_utc 晚于 6 个全事件 run 系 UTC/CST 混读——6 run 由 P24R2-04 执行、WP05 幂等复用；"fixAB 反号"是候选−基线在县城的差 ±0.07 而非峰时差符号。S11 FAIL 不变。

## 2026-12-20 / 新路线图 WP06：二维等效糙率微基准 → **门禁未通过（GATE_NOT_PASSED）**
- 63 个 10 m vs 50 m 合成小域 run（120×60 / 24×12，S0=0.002，300 m³/s，7200 s，GPU2 串行，rc=0）；19 场景（均匀/并联 PAR/串联 SER/旋转 ROT90/斑块 MOSAIC/OFFSET/部分湿润三流量/两坡度/7 角度）×44 对照。
- **25/44 PASS（P1–P4）；13/19 场景有解，6 场景无解（SER、ANGLE_A00、A15、A30、A45、PARTIAL_WET_Qlow）。** 静态 harmonic 12/19：PAR 最优（h_rmse 0.0033），SER 全部失败（harmonic Q 86%、h 1.65 m、未稳态；最好 rms 24.8%）；oblique 15–45 无解。**方向模型 n_x/n_y 把推断 n_eff 误差由 26% 降至 6.9%（未成算子）**；n_stage 无改进。**t50 300 s 快照量化**：原 12 条超限均为恰 1 档（300.1 s），改线性插值后 21→25 PASS。**与 P24R2-08 旧结果矛盾（旧 PAR→rms/SER→harmonic；新 PAR→harmonic/SER→rms），如实并列。**
- **裁定：不启动 R1/R2 全尺度水动力矩阵**（硬约束）；未改 C0 几何/S11/S12/E1。产物 `WP06_ROUGHNESS_EQUIVALENCE_REPORT.md` 等。

## 2026-12-20 / 新路线图 WP07：明江上游 1270 km² 来流不确定性集合
- **D8 反推 1270 km² 子流域**（东边界段 12.5m 行3474–3518 列6719）159,550 格≈1,272.4 km²（upa 1269.4 ✓）；**C0 bci 无 east P 边界 → 1270 km² 未注入、并入净雨/初场**（最大未解）。IMERG 子流域面雨 502.2 mm（288 h，峰 53.0 mm/h） vs ERA5 180.5 mm（2.78×）；AOI 均值 247.2/164.8。
- **两条独立路径 12 成员 Q 集合：** A=SCS-CN + Nash UH（CN 60–75, k 5–14 h）volume 428–522 Mm³ peak 1.9–3.8k；ERA5 分支 100 Mm³/458；B=在妙 80703400×(1270/1880)^α volume 207–232 Mm³ peak 1,729–1,945，峰时 114 h。全体 volume 100–522 Mm³ / peak 458–3,788 m³/s / 峰时 112–123 h。
- **6h 短窗敏感性（14 run, GPU3, 仅改 upstream QVAR）：** W1 136–142 h、W2 150–156 h；±20% → 两站水位 ≤0.02 m（6h 窗 < 那堪→宁明 22h 时滞）→**不能判边界不重要**；短窗 E_mass 2.4–7.4% 非正式口径不可比。未调 n，未 R1/R2。

## 2026-12-20 / 新路线图 WP08：河宽/断面分辨率审计 → 建议 WP12
- 109 断面（108 有效）**全部 remote_sensing_width__dem_derived_bed（无实测断面）**；W_band 中位 147.5 m，24 断面（22.2%）<3 格；断面-中心线夹角中位 32.8°（83/108 >15°）。
- **50 m vs 12.5 m（同带）：** |ΔK/K| 中位 **9.5%**、P90 23.3%、最大 61.6%，**50 断面（46%）>10%、8 个>25%**；|ΔA/A| 中位 5.9%；w 带宽度不变（误差来自床面高程离散化）。合成方位角实验：|ΔK/K| 1.8% 中位、45° 最差 8.4%、分辨率影响 1.7→1.9%（10→50 m）。
- **裁定：建议启动 WP12（SGC/1D–2D 架构评估）**；**不得用调 n 掩盖宽度量化误差**。未启动 R1/R2。

## 2026-12-20 / 新路线图 WP09：E_mass 外部/内部账本统一（S11 仍 FAIL）
- **时间轴契约**（`WP09_TIME_AXIS_CONTRACT.json`）：UTC epoch；sim0=1782835200（2026-07-01 00:00 +08:00）；bdy 分段线性+末值钳制；rain 左闭右开 [t,t+1h)，eval 多取 t=240 行（137,288 m³）；无缺测。**clock_defect：solver.t float32 累计 864,000.24 s vs Σdt 860,171.38 s = 0.443%**。
- **外部账本**：E_mass **0.002465**（=0.002464973 自算复现）；residual −4,915,552.8；V0 212,525,017.5、dV 483,044,982.5、Qin 1,498,090,651.1、Rain 496,070,338.5、Qout 1,506,200,454.3。**内部账本 ΣR_step 3,842.463（1.9e-6）**，dycheck 289,026、face mismatch 249,705（ref）。
- **gap −4,919,395.3 完全重构（误差 0）：** 时钟漂移 −2,162,422（**占 E_mass 44.0%，等价 0.001084**）、采样/定义差 −3,049,407（62%）、dV 舍入 +3,407、drycheck+clip +289,026（5.9%）、R_step +3,842。
- **门限未改、旧审计定义未删、未用内部闭合覆盖外部 E_mass、未改 DEM/n → S11 FAIL 不变。**

## 2026-12-21 / 第 1 批只读审计 WP10/WP11/WP15（完成后停止，等人工审查）
- **WP10（WP06 失败归因）：** 保留 WP06 `GATE_NOT_PASSED`、25/44 PASS 与原始 P1–P4；19 场景 13 通过、6 未通过。SER/A00 判为 **NO_CONVERGENCE_COARSE**（粗网格 7200 s 未稳态；43.2k/86.4k s 长跑仍不闭合，只作收敛诊断），**撤回**“延长后仍升水 ⇒ 不是没跑够/等效阻力过大/模型形式不足”的推断；A15/A30/A45 为 FAIL_SCALAR_ERROR 但 `parameter_search_sufficient=false`；PARTIAL_WET_Qlow 为 **INVALID_COMPARISON**（fine closure 0.005356、浅水参考解）。**不写 NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE**。t50_raw 超限 12、t50_interp 超限 5；raw→interp 翻转 7、PASS 得 4（21→25），两套列均保留。审计发现 WP06 PASS 未含 P5、P1 的静态 baseline 改进未实现（记录、不改历史 PASS）；方向 n_x 最大误差 6.87% 但 n_y 53.6%，仅 7 角度解析式，无独立 holdout，不能据此实装。完整正值 n 网格/收敛/参考有效性/t50 双轨已预注册于 `wp10_closure_study.yaml`，未执行。
- **WP11（1272.4 km² 拓扑与降雨产品）：** D8 159,550 格；C0 内 0 格、原生 DEM 内 268 格、实际 AOI 内 804 格（约 6.38 km²）；6 个源点均经在妙至那堪 80703500（24.2–24.6 km），那堪 QVAR 已把该流域水带入 C0。**裁定不新增 east P、不重复计入降雨/初场**；旧 WP07/决策日志/WP09“未注入”表述更正为“经那堪 QVAR 间接注入，east P 未用”（不改旧文件/BCI）。**IMERG 原始单位 mm/hr**，旧处理两片求和致 502.2 mm 双计；独立复算正确 mean 为 251.09 mm（AOI 123.59 mm，C0 0:240 116.95 mm；C0 正式 net 124.2992 mm 未改），正式 C0 雨量受影响但 E2/S11 不覆盖；ERA5 为 Open-Meteo 12 点再分析（非观测）；FY-4A/雨量站不可用；不平均产品不新增边界。
- **WP15（E_mass 账本与未来契约）：** 保留正式 E_mass **0.002465**、residual −4,915,552.8、S11 FAIL；内部 ΣR_step 3,842.463；gap −4,919,395.3 以 481 个快照区间逐项重构（误差 −2.5e-9）：时钟 0.443% −2,162,421.87、采样/定义 −3,049,406.84、dV 舍入 +3,406.95、drycheck+clip +289,026.47、R_step +3,842.46；绝对值贡献和可达 112% E_mass（正负抵消，不得相加当门禁）。drycheck/clip 均为 solver 数值更新，非审计侧；正式 V0=start.wd 212,525,017.5，旧 P24R2_02 生产账本用 res.mass 首行 212,530,000（residual −4,920,535.34）仅为另一口径；res.mass 末 695,570,000 与 .wd 网格 695,799,285 差 229,285（输出精度，正式用 res.mass）。未来 E3 契约（时间轴/单位/雨量/积分/采样/质量/站点坐标与垂向基准）已预注册，E2 仅历史结果，不回写。
- **停止状态：** 只提交报告/CSV/YAML/catalog/manifest/tests，**停止等待人工审查**；未改 CUDA/C0/正式输入哈希/门限，未运行全尺度 GPU，未启动 WP12–WP14。新增测试 13 passed。

## 2026-12-21 / 第 2 批：WP12 无测站入流集合 + WP13 channel representation 审计 + WP14 闭合关系（全部 DIAGNOSTIC_ONLY，未提交，等人工审查）

- **WP12（无测站上游入流 1272.4 km² 集合）：** 全窗口 0–240 h（481 快照，1.8 h 快照）分解 `T(t)=Q_obs_nakan−Q_ref_1272+Q_member`，`Q_ref_1272=Q_obs_80703400·1269.4/1880`，`b0=73.60`、t=48 h 锚定 `T=206`。**两套独立结构**：A=事件降雨—径流（SCS-CN CN 60/65/75 × Nash k 5/9/14 h；IMERG_corrected（旧双计已 /2）/ERA5；t<48 有效雨 0），B=在妙 80703400 区域化（α=0.7；α=1.0 与 C0 逐字节恒等、只读复用）。12 结构成员 + 5 单因素（峰+20%、体积−20%、峰宽×1.5、±4h）+ 3 来源配对组合，共 20 成员（19 新 240 h GPU run rc=0，B_alpha1.0 复用 C0）。**不加 east P、不重复计量、不调 n、未反演河道**；逐成员边界账本（east=0、upstream_at_48h=206）；全部 HOO 候选并列保留（40/成员）。**修正弃用 WP07 旧数字**：IMERG 双计、窗口不一、`mass_balance_error=0` 占位、6h 未锚定集合。集合**不是独立观测**，不得当新 E2 正式输入。
- **WP13（channel representation 审计 + 局部原型）：** 只读源码审计：`subgrid_channel`（SGC*，通道形 1–7、SGCwidth/bank/bed/n/chan）与 `supergrid_channel_1d`（riverfile/ChannelPresent/ChannelQ）**都只存在 CPU 实现**；CUDA 分支（lisflood.cpp:420–456）只认 fv1/fv2/dg2/acc/acc_nugrid/adaptive，CUDA 源码去注释后 channel 词 **0**；C0 `run.par` 无 SGC/riverfile，C0 50 m DEM **烧槽** ⇒ 与独立 channel representation 冲突。109 断面全部 `remote_sensing_width__dem_derived_bed`（无实测），多维标签（1格4/2格20/3格43/4格32/5+9、夹角21个≥60°、弯道 top10% 11个、conf 1个）；`channel_section_parameter_ranges.csv` 给区间。**5 原型×4 架构（A 当前 50m 2D｜B subgrid_channel｜C supergrid_channel_1d｜D 2D+V形等效断面+带内分布边界）×4 场景+confluence=84 个 50m CPU 局部算例**（1200 格，rc=0）。结论 **架构可行性已验证、真实参数未识别**；不以 WSE RMSE 选架构；**不声称 SGC 改进 E2**；未改 CUDA。
- **WP14（闭合关系，仅离线）：** 5 m 收敛 4 例（UNI_LOW/PAR/SER/ANGLE_A45，Q Δ≤0.03%、h≤2.2%；t50 仅 UNI_LOW 差 30% → 10m 参考的适用范围受限）；只读检查 ACC 离散（fp_acc.cpp:88 `Q=(θq0+…−g·dt·hflow·Sf)/(1+g·dt·hflow·fn²|qvect|/hflow^(10/3))·dx`，fn 面算术平均标量）。M0 标量基线、**M1 对角 n_x/n_y → θ=45° 丢 |T_xy|/T_xx=23.1% → 不采用 M1**、**M2 旋转 SPD 张量 → 19/19 性质 PASS**（SPD/被动/各向同性→Manning/旋转协变/零坡度零通量/湿→0/连续/面通量对称）、M3 面输水孔隙率（蓄水输水分离）、M4 多通道。分族：train 14/15、validation 10/21、holdout 1/8（SER 0/6、A45 0/2、MOSAIC 1/2）→ 优先 M4，否则显式 subgrid path/channel。**原 P1–P4 不变；t50 原始/插值两列并列；未改 CUDA、不进生产。**
- **停止：** 只提交报告/CSV/YAML/catalog/manifest/tests，**停止等待人工审查**；门禁不变（S11 FAIL、S12 LOCKED、E1 shadow、WP06 GATE_NOT_PASSED），未改 C0/正式输入/评分。


## 2026-12-21 / PLAN24_R2 综合计划 WP16–WP24（WP16 第一阶段只读审计 + WP17–WP24 只读/离线设计）

- **WP16-A：** 实测 HEAD `bfc4435`（origin 同）、master `a61a244`、merge-base=a61a244、master..HEAD 36 commits/1072 files（+505154）；`a8fa475` 是 HEAD 祖先但不最新（用户记录被实测更正）；工作区无 tracked 修改（3 未跟踪输入 + 本轮脚本）；`1215LISFLOOD` 与 `2d_hydro_project` 是两个独立 git 仓（无 submodule/worktree），后者 main 6cd1f93、150 条未提交改动（既有，未动）、52 GB/116,141 files、可访问（SOURCE_NOT_MOUNTED 未触发）；41 条资产哈希。
- **WP16-B：** `observation_role_ledger.yaml` 35 条（0 条 INDEPENDENT_VALIDATION）；Q/Z 分开建记录，80701600 Q=BOUNDARY_CONSTRAINT（used_to_construct_boundary=true）、同站 Z=CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC；80700200 是 FORCING（in_model_domain=false, exclude_from_validation=true）；19 条依赖边。
- **WP16-C：** 80701600 域内（domain_distance 0），距边界 11099.818 m、距注入口 33583.314 m；bci 是 P 点源 QVAR（流量，不是水位边界）→ is_direct_water_level_boundary=false；坐标冲突 3411.282 m（config vs 官方快照，采用官方快照）；cross_section not_measured；g7_unclosed；10500 是公开报道转引（无评级曲线/无直接测验）→ Q_PROVENANCE_INSUFFICIENT。
- **WP16-E：** SAFE startTime 2024-09-12T10:42:22.387643Z→北京 18:42:22；距 09-14 05:00 洪峰 34h17m38s（不是“峰值前3小时”，3h17m38s 是 14:00 钟面当 UTC 的时区混读）；valid footprint 510.95 km²/51095 cells=20.6%域；阈值 −17 dB 主口径（−19..−15 敏感由 WP18 契约）。
- **WP16-F 裁定：** `DUAL_ROLE_ACCEPTED_WITH_DEPENDENT_QZ`（限定 `Q_PROVENANCE_INSUFFICIENT`）；READONLY_AUDIT_COMPLETE，等人工审阅；**未运行模型，B0/B1/B2 未授权未执行**。
- **WP17：** IMERG 原始 attrs=mm/hr、TimeInterval=HALF_HOUR、Grid/time=seconds since 1980-01-06 UTC；旧两片求和→E2 AOI 247.1846 vs 正确 mean 123.5923（2×）；E2 C0 net_rain 124.2992→35.4634 mm；**PROPAGATED_TO_OFFICIAL_E2**；E1 同错（shadow）；WP12 `_rain()` /2 已修正（251.09）；spinup/贵港/久隆 ERA5 不受影响；plan23_ext 受影响非正式；rain volume 496.07→141.53 Mm³（占总入流 24.9→7.1%）；旧 E2 未改，另预注册 `E2_RAIN_SEMANTICS_DIAGNOSTIC`。
- **WP18/WP19：** 8 景 SAR 元数据/时间/footprint；valid=valid mask∩footprint∩AOI∩terrain；TN 只在 valid；−17 dB 主口径；GF-3 8/24 新增淹没非总水体、date_only；`event_site_validation_matrix.csv` 24 行（E2 8、E1 4、贵港 7、久隆 4、E3 1 占位），0 条独立验证。
- **WP20/WP21：** 7 层参数本体+11 特征+3 zoning（只分类不率定）；`calibration_validation_split.yaml` 冻结（E2=calibration, 贵港/E1=conditional diagnostic, E3=independent NOT_OPEN）；leakage report 35 CLEAN/0 claim。
- **WP22/WP23/WP24：** 1D–2D 局部原型设计（12 槽 NOT_RUN）；pattern-family holdout 预注册（沿用 WP14 分族 + 缺口；不改 CUDA/不启 R1R2）；E3 盲验证预注册（NOT_OPEN）。
- **状态：** 新增 `test_wp16_wp24_governance.py` 14 → 全量 155 passed；门禁不变（S11 FAIL/S12 LOCKED/E1 shadow/WP06 GATE_NOT_PASSED）；全部 DIAGNOSTIC_ONLY；未提交。


## 2026-12-21 / PLAN24_R2 执行控制协议 P0–P7 连续执行（WP25–WP31 + WP17R）

- **WP25 / P0：** 工作区 checkpoint：64 未提交文件（2 modified docs + 62 untracked，453,842 B）全 SHA-256 快照；HEAD=origin=bfc4435、master=a61a244、36 commits；未做 reset/clean/stash/commit/push。
- **WP17R / P1：** E2_RAIN_SEMANTICS_DIAGNOSTIC 执行：只改 net_rain.rain 的 IMERG 语义（两片 mm/hr 取 mean → rain_total 233.9031→116.9516 mm, net 35.4634 mm）。`P24R2-WP17R-E2-RAIN-SEM-DIAG` 240h/481 快照 rc=0（GPU2, 123 s），小窗 6h/48h smoke rc0；单因素门禁 PASS。rain_m3 496.07→141.58 Mm³，E_mass 0.002465→0.001636（仍 FAIL），站点/淹没/账本对比见 WP17R_*.csv。定义核对：124.2992 为 241 行 net 和，35.4634 为 240 h 解析和（同口径 corrected 35.4763）。旧 E2 未改，裁决 NEEDS_MORE_EVIDENCE。
- **WP26 / P2：** Path A：B0 历史 exe（651306…，Windows PE）在本 Linux 无法运行（无 wine/qemu/mono）→ 严格 B1 BLOCKED_SOLVER_IDENTITY。Path B：同 Linux CPU full-double（067376…）新跑 B0_CPU_CONTROL / B1_CPU（各 rc0，57 快照，869s）；只改 yujiang.bdy。v_in −7.18%、v_end −3.54%、wse_peak 28.336→28.278（−0.058 m）、峰时 234 h 同；B0_CPU_CONTROL 与历史 B0 几乎一致（v_end Δ394.5 m³、e_mass 6.055e-05 vs 6.241e-05）但非同二进制 → 只作相对诊断。
- **WP27 / P3：** 10500 m³/s 为公开报道转引（无测流方法、无评级曲线、无不确定度）→ Q_PROVENANCE_INSUFFICIENT；贵港 Q 锚点 1 条；B0 三角体积 5378.4 Mm³ 半峰宽 110 h 峰时 228 h；H1 只单锚点尺度；B2 门未满足不执行。
- **WP28 / P4：** WP12 Q_member 16/20 corrected IMERG，但 20/20 模型 net_rain 仍是 C0 旧值 496.0 Mm³（未被修正）；新发现 3/20 锚定偏离 206（P_WIDTH_X1P5 211.69, C1 212.83, C3 206.02）；B 用 80703400 非那堪 QVAR 但同序列重复；ledger 无 80703400 discharge 记录；east=0。裁定 NEEDS_REVISION_BEFORE_REUSE。
- **WP29 / P5：** SAR v2：贵港 S1 时间改 18:42:22 CST→t=234.706→snapshots 234/240（旧 228 是 UTC 当本地时）；t=234 CSI 0.0746, POD 0.662, FAR 0.923，新增 IoU/Precision/F1/边界距/FSS；阈值 −19..−15 CSI 0.0507–0.0931；TN 只在 valid。
- **WP30 / P6：** WP14 split train 14/15 → validation 10/21 → holdout 1/8（0.125），M1 不采用；WP13 84 CPU 局部 rc0、参数未识别；无新 run。
- **WP31 / P7：** 区域参数化/独立验证设计复核（7 层 hierarchy、event Q 不得用 n 补偿、E3 NOT_OPEN）；DESIGN_ONLY 未率定。
- **总：** 新 run 6（WP17R 3 + WP26 Path B 3），全 rc=0；全量测试 174 passed；门禁不变（S11 FAIL/S12 LOCKED/E1 shadow/E3 NOT_OPEN/WP06 GATE_NOT_PASSED）；全部 DIAGNOSTIC_ONLY；未提交。


## 2026-12-22 / WP32–WP41（降雨量纲修复与下游复核轮）

- **WP33**：IMERG V07 `precipitation` 属性确为 mm/hr、TimeInterval=1800 s；正确做法是相邻两片取 **mean** 而非 sum。已知解测试 21 个算例中 15 个满足速率契约（容差 0.2%，最大误差 0.14%），6 个契约违规均记录在案。CN65 的 SCS-CN 时间离散/损失语义仍 BLOCKED_SEMANTICS，不能据此宣称产流验证。
- **WP34**：R1 仅替换净雨文件（其他 7 个 C0 输入哈希不变）→ 雨入流 496.07→141.58 Mm³，E_mass 0.002465→0.001636 仍未达 S11 门限；80704100 NSE 升 0.023、80704000 降 0.029；不做正式基线替换。R2 CN60/80/100 只作敏感性。
- **WP35**：新建 19 个修正雨诊断成员（imerg60/65/75 与 era5 四套净雨文件），B_alpha1.0 与 R1 恒等复用；旧 WP12 成员目录一字不改，只在中央账本标 STALE。3 个锚定违规是 `t<48` 置零后再拉伸/平移的结构性泄漏，保留原样。B 成员 Q 是区域化（非 SCS-CN），2D 雨用 revised IMERG CN65 仅为诊断标签。
- **WP36**：贵港 B0 的注入口在 (325787.9, 2561783.8)，距 80701600 站 33.58 km；B0 的“河道”是过该点的参数化直线（方位 100°）而非郁江实际中心线；B2 在单锚点（10500 m³/s 公报转引、无评级曲线）下不可辨识，保持阻塞；发现 portal 配置 09-14 与站点配置 09-12 两个 10500 日期冲突。
- **WP37**：按真实 S1 成像时刻（2024-09-12 18:42:22 CST，t=234.706 h）对齐：234/240 真实快照与 234–240 状态线性插值括号三口径并列；t=235 无快照不冒充；−17 dB 主口径 CSI 约 0.074，阈值区间 CSI 0.049–0.091；0905-vs-0912 变化图只覆盖 32.9% footprint 单元 → 不声称洪泛新增面积独立验证。
- **WP38**：区域参数用层级部分汇聚而非分区自由调参；样本不足只给先验区间，不拟合 β；无实测断面、土壤/岩性/喀斯特与排水/潮位数据缺失均写入 schema。
- **WP39**：沿用 CPU 局部原型（SGC 与 1D 通道均为 CPU-only，不移植 CUDA）；强调 C0 烧槽 DEM 与独立 1D/SGC 通道的双计冲突；交换闭合因缺连接面 Q 输出而未证明。
- **WP40**：19 场景 × 18 个正值 n 扫描（0.015–0.15，342 run）区分了“非稳态伪影”与“模型形式失败”：SER 最优均匀标量 n≈0.0762 时 Q 误差 0.014%，但 h_rmse=0.058 m>0.05 m 的 P2 失败；修正 family split 把全部 ANGLE 角度统一归入 validation，消除 WP14 的 A00/A45 跨 split 泄漏。M2 只有数学性质通过；M3/M4 未实现。不改 CUDA。
- **WP41**：0 条 independent_validation；E3 保持 NOT_OPEN；裁定 `PARTIAL_PROGRESS_WITH_BLOCKERS`。下一轮 READY/BLOCKED/NOT_JUSTIFIED 见 `WP32_WP41_EXECUTION_STATUS.md`。


## 2026-12-23 / WP57–WP70 第一性原理推进轮（全部 DIAGNOSTIC_ONLY；未提交）

- **WP57**：实际 HEAD cb27440（origin e9f0685，ahead 1）；旧 WP56 报告的 e9f0685 HEAD 断言过期已撤回并按实际 HEAD 重核；14 条结果血缘；metric_contracts.yaml v0/v1/v2（v0 冻结、v1 仅诊断、v2 E3 NOT_OPEN）。
- **WP58**：IMERG mm/hr→深度（Σrate·Δt）→净雨→LISFLOOD 输入闭环 10 检查/9 合成/6 偏差；time_integral_evaluator v1。
- **WP59**：CN event / SMA-CN / MCN-TVR / Green-Ampt / XAJ / karst 55 行结构矩阵；无普适最优。
- **WP60**：51 行 E2 因果矩阵；两站 NSE 反向 38/48；两因素交互。
- **WP61**：单锚 Q(230)=10500 零空间 6 条曲线 volume 2.13×；station→inlet 1D 传递；B2 不解锁。
- **WP62**：SAR 8 景时间线、67.1% UNOBSERVED、44 hydrograph phase、阈值/bootstrap/分层；CSI 0.05–0.07 如实保留。
- **WP63**：1D–2D 第二轮：解析断面、互斥体、7 场景（3.5e-10 m³）、单接口 720 步 ledger；0/109 实测断面。
- **WP64**：M2 缺陷 D1/D2＋修正 M2_FIXED；解析全过；旧 M2 结果 = IMPLEMENTATION_DEFECT。
- **WP65–67**：M3 面导通 35 行、M4 图连通、M0–M4 152 行统一比较；holdout 无通过。
- **WP68–69**：n–Q 可辨识（post_corr 0.999）+ 数据获取价值；区域 7 层本体与迁移 NOT_EXECUTABLE。
- **WP70**：跨 WP 综合报告、证据矩阵、负面结果 N01–N12、外部阻塞 B01–B08、总 SHA 索引。
- 总：全量测试 316 passed / 1 failed（WP56 旧 HEAD 断言过期，未改旧测试），门禁不变，未 commit/push。


## 2026-12-23 / PLAN24_R2 WP71–WP79 下一轮研究周期（Experiment Completion-Based；全部 DIAGNOSTIC_ONLY；未提交）

- **WP71**：过期 HEAD 断言（`test_wp56_production_assessment::test_formal_git_cuda_c0_invariants_still_hold` 硬编码 e9f0685）改为稳定保护不变量（master 基线/祖先链/C0 8 哈希/CUDA 二进制/评分器/门禁/受保护路径 diff），7 个正反模拟全对；修复后全量 325 passed。
- **WP72**：185 行产流闭合矩阵（35 场景×6 分支、11 scenario classes）：8 项审计、G/A/XAJ/MCN-TVR/SMA-CN/karst 对照；closure PASS 154/185、FAIL 31；官方 vs 物理时间积分 166.5×；无普适产流结构。
- **WP73**：6 条同锚 Q(t) 分解（volume 2.13×、peak 10500–15000、t_peak 205–250）、ONE/MULTI/RATING/VOLUME 情景集、同一求解器身份分组、尺度归一化 Jacobian/SVD（cond 9.54；n–Q 单 h rank1 inf；joint 11.38；5 参复合 rank 2/5）。
- **WP74**：1D–2D 局部原型 18 格（SUBGRID/TRANSITIONAL/SUPERGRID × 6 场景），max interface mismatch 4.63e-10 m³、三本账 max closure_rel 2.28e-10、收敛阶 1.59/2.06、0/109 实测断面。
- **WP75**：M2_FIXED/M3/M4 全复核 72 格，holdout 仅 1/18（M4 MOSAIC）、无方法 2/2、泄漏检查 PASS → 当前局部闭合均不足；下一可证伪假设 H-WP75-1（连通性感知 face conductance）。
- **WP76**：8 景 SAR 观测算子审计：8/8 场景合同、四类掩膜（NoData 不算 TN）、acquisition-time 对齐、阈值敏感性、FSS/bootstrap；全部 used_for_selection → CONDITIONAL_DIAGNOSTIC；E3 NOT_OPEN。
- **WP77**：n–Q–几何 可辨识性与多目标诊断：6 物理组/21 参数、单 h 观测 post_corr 0.9994、局部 SVD 秩 1 cond inf、联合 3 obs cond 11.38/19.17、Pareto E2 18/51、两站反向 38/48（r=−0.797）。
- **WP78**：物理属性区域分型 10 行/9 class、外部证据优先级 12 项、区域特征数据库 114 行、参数本体 28 行；0 真实 β 拟合、外部证据 BLOCKED。
- **WP79**：跨 WP 综合裁定 7 问、证据矩阵、负面结果 N71-01…N78-01、外部阻塞 B01–B10、下一假设表、121 文件 SHA 索引、FINAL_STATUS/FINAL_INVARIANTS。
- 总：全量测试 402 passed（新增 85 项）；门禁不变（S11 FAIL / S12 LOCKED / E1 shadow_only / E3 NOT_OPEN / WP06 GATE_NOT_PASSED）；未 commit/push。

## 2026-12-24 / GPU 使用规则变更（用户指示）

- **事实：** 用户明确指示：项目 GPU 使用限制改为 **使用 GPU 2、GPU 3，且可同时使用这两张卡**。此前 Handoff/执行摘要中的「通常用 GPU 2；单次只跑一个重型 GPU 任务」与 `plans/PLAN24_R2.md` 的「串行」规则作废。
- **处置：** 更新 `HANDOFF.md`、`plans/PLAN24_R2.md` 与 R2 原计划的 GPU 条款。`PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md` 因 WP25 checkpoint 哈希记录保持不变，未改动。代码层面的 GPU helper/行为未改。
- **过程更正：** 本轮修改过程中曾一度在工作记录里写「已同步修改控制协议与源码注释」；经复核，为保护 WP25 checkpoint 的协议快照哈希与既有源码哈希血缘，这两处已回退，最终均未改动。源码 docstring 仍保留旧的「串行/空闲设备」表述，实际执行新规则时以本条为准。
- **历史文件：** `PLAN22_S11_1.md`、`PLAN23.md`、`PLAN_24_R1.md` 中的「单卡串行/禁止并行大型 GPU 任务」是当时规则，已被本条取代（历史文件原文不改）。
- **未变：** 正式门禁（S11 FAIL / S12 LOCKED / E1 shadow_only / E3 NOT_OPEN / WP06 GATE_NOT_PASSED）、C0、正式 CUDA、官方评分器未改；未运行新 GPU 任务。
