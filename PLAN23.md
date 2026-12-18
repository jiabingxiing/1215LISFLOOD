# PLAN23：CUDA ACC 质量守恒机制诊断与多求解器对照研究

| 项目 | 内容 |
|---|---|
| 计划编号 | PLAN23 |
| 上位计划 | `PLAN.md`、`PLAN22_S11_1.md` |
| 项目 | 1215LISFLOOD：明江（宁明）2026 年洪水二维水动力推演 |
| 当前基线 | `runs/E2/50m-s11best-imerg` |
| 当前状态 | S11 = FAIL；正式 S12/E1 = LOCKED；PLAN23 仅允许诊断研发 |
| 文档用途 | 供代码 Agent / DSH Agent 按工作包顺序执行的实施计划 |
| 核心目标 | 查明 E_mass≈0.002 的实际来源；验证 CUDA ACC 的逐步守恒；对照 CPU/GPU 与 ACC/FV1/DG2；独立审计观测不确定性 |
| 计划原则 | 不放宽任何既有门限；不覆盖失败基线；不以观测/参数修饰掩盖数值问题；不将诊断运行冒充正式率定或盲验证 |

---

## 0. Agent 执行总指令

本文件是执行规范，不是建议清单。Agent 必须按工作包顺序执行、逐项留证，并遵守本节的停止规则。

### 0.1 本计划允许 Agent 做什么

1. 读取、审计和测试现有 Python/CUDA/C++ 代码。
2. 新建 PLAN23 专用脚本、模块、测试、配置和报告。
3. 在独立源码工作树中增加**仅用于诊断的质量账本 instrumentation**。
4. 构建独立的 CPU ACC、CUDA ACC、CUDA FV1；在源码和构建能力确认后，可增加 FV2/DG2。
5. 使用合成算例和冻结的 E2 输入开展 `diagnostic_only=true` 运行。
6. 开展 QVAR、降雨、测站水位、时间戳、垂向基准和缺测质量审计。
7. 独立实现 E07-B 下游计算域扩展的工程能力，但不得因此自动启动 E1。

### 0.2 本计划禁止 Agent 做什么

1. **禁止修改** `PLAN.md`、`PLAN22_S11_1.md` 中的正式门限，禁止修改 `config/plan22.yaml` 的 `allow_e1_execution: false`。
2. 禁止运行正式 E1/S12；禁止生成或写入正式 `frozen_params.yaml`；禁止将任何 PLAN23 结果标记为 S11 PASS。
3. 禁止覆盖 `runs/E2/50m-s11best-imerg`、P22 快照、任何已有 `.mass/.Qx/.Qy/.wd`、manifest 或报告。
4. 禁止在原始上游 LISFLOOD-FP 工作树中直接开发；禁止覆盖当前生产二进制 `models/lisflood-fp-8.3/build/lisflood`。
5. 禁止在同一轮对照中同时改变 DEM、河槽、糙率、降雨、QVAR、时间步、求解器等多个因素。
6. 禁止通过修改雨量、QVAR、测站水位或时间轴来“使 E_mass 通过”。输入不确定性只能作为有来源的独立情景报告。
7. 禁止因某个求解器的 E2 指标更好，就直接宣布它是正式候选；必须完成数值基准、守恒审计、输入复核和原 S11 门禁。
8. 禁止使用 `rm -rf`、`git clean -fdx`、`git reset --hard`、覆盖式复制等破坏性命令清理运行目录。
9. 禁止并行启动多个大型 GPU 任务。默认一次只运行一个水动力算例；GPU 设备必须在运行前动态检查。
10. 禁止把“质量守恒通过”表述为“洪水预测正确”；质量守恒与水动力精度是两个独立判断。

### 0.3 Agent 的执行方式

- 严格按 P23-00 → P23-10 执行；可将 P23-08（E07-B 工程扩展）作为独立并行分支，但不能阻塞求解器诊断主线。
- 每个工作包开始前，读取该工作包输入与停止条件；结束后先生成报告，再进入下一包。
- 前一工作包 FAIL 时：允许继续执行明确标注为 `independent` 的后续诊断；不得跨越其阻塞的依赖工作包。
- 所有运行必须有唯一 `run_id`、独立输出目录、输入 SHA256、源码 commit、二进制 SHA256、运行命令、完整 stdout/stderr、环境信息。
- 遇到数据缺失、源码版本不匹配、构建能力不满足、GPU 故障或需要改变正式门限时，停止对应工作包并提交阻塞报告；不得猜测、补造或自动改口径。
- Agent 不得要求用户重复提供仓库中已有的信息。仅在需要用户裁定且本计划没有默认选项时，才在工作包结束后汇报问题。

---

## 1. 问题定义与现状

### 1.1 已知的 S11 失败基线

失败基线由 P22-00 通过 `eval.json` 指标反向唯一锁定：

`runs/E2/50m-s11best-imerg`

| 指标 | 宁明县城 80704100 | 宁明站 80704000 | 既有门限 |
|---|---:|---:|---:|
| NSE_rise | 0.870 | 0.876 | ≥ 0.70 |
| RMSE_rise | 1.010 m | 1.235 m | ≤ 0.30 m |
| 峰现时差（sim−obs） | +8.05 h | +1.47 h | 绝对值 ≤ 3 h |
| E_mass（S11 eval 口径） | — | — | ≤ 0.001；当前 0.002465 |
| NaN / 负水深 | — | — | 0 |

P22-03 另有基于 wd 储量的 `E_mass=0.002316`。同输入加密保存间隔的诊断重跑得到：600 s 为 0.002095，300 s 为 0.002032。加密采样改善了结果，但并未达到门限。

### 1.2 当前可确认与不可确认的结论

**可以确认：**

- P22 的外部质量账本以 `.wd` 或 `res.mass` 储量、`.bdy` 输入、`.rain` 降雨和 `.Qx/.Qy` 计算域外边界通量构成。
- 300 s、600 s 和原始保存间隔的结果均未达到 `E_mass≤1e-3`。
- 现有走廊和 R2 分段 D 单因素试验没有找到能同时改善两站的解释性结构。
- E1 没有运行；P22 工作包的结构试验均为诊断运行。

**目前不能确认：**

- 不能仅凭首个保存快照出现残差，就认定求解器首个内部时间步已经不守恒。P22 高频试验的首个记录分别位于约 300.6 s 和 601.2 s，属于首个输出快照，不是首个内部步。
- 不能仅凭外部 `.Qx/.Qy` 快照重建的质量残差，就直接认定 CUDA ACC 内核整体不守恒。
- 不能把 0.23% 残差直接解释成 ACC 近似方程的理论误差。连续方程的离散质量守恒与动量方程的近似程度是不同问题。
- 不能认定宁明站 QVAR、测站水位或 IMERG 降雨完全无不确定性；也不能在没有原始站点资料和评级曲线的情况下认定观测错误。

### 1.3 本计划新增的重点源码假设

根据当前公开的 LISFLOOD-FP 8.3 源码路径，存在若干需要优先验证、但尚不能直接定性为根因的实现细节：

1. `cuda_boundary.cu` 的 ACC `update_H` 中，dry-check 会在单个网格单元内把局部变量 `qxptr0/qxptr1/qyptr0/qyptr1` 按比例缩放，然后更新该单元水深；代码片段显示这些局部缩放值没有在该函数中写回共享的 `Qx/Qy` 数组。如果相邻单元对同一共享面采用不同缩放系数，单元逐一更新时内部通量可能不再严格两两抵消；而外部 Python 账本读取的 `.Qx/.Qy` 可能仍是未缩放面通量。必须用小算例验证，不能未经验证直接修改算法。
2. 同一个 `update_H` 在更新后对负水深执行 `hptr=0`。这类 positivity clipping 可能引入可计算的质量修正量，必须计量而不能隐去。
3. `drain_nodata_waterACC` 会把 NoData 单元中的水深置零并作为负源项记入内部 `MassStats`。当前 Python 外部账本的主要方程没有显式的 NoData 内部排水项；需要检查实际算例是否启用 `drain_nodata`、NoData 单元是否含水，以及该项是否参与 E_mass 定义。
4. CUDA ACC 主循环中，NetCDF `DynamicRain::updateACC` 的调用位置在 `dynamic_dt.update_dt_ACC()` 之前；若 E2 实际启用这条动态降雨路径，需要确认雨量使用的是前一时间步还是当前步长。若 E2 使用的是 `.rain` 均匀时序降雨，则该假设不适用于 E2 主路径，但仍应在独立小算例验证。
5. `StatsCollector::volume()` 使用 `NUMERIC_TYPE` 作为 CUB 求和类型；当前 PLAN 记录的原构建 `_NUMERIC_MODE=0` 为单精度。单精度缩减与 ASCII 输出精度可能影响外部账本，必须用 FP64 独立核算对照。
6. `StatsCollector::accumulate_mass()` 每调用一次都会增加一次 `cumulative_time`；CUDA ACC 主循环中可见两次调用。需要核实 `.mass` 中 `Qerror` 的时间归一化口径是否因此重复计时。该问题可能影响 `.mass` 派生统计，但不等同于 Python 外部 E_mass 的根因。

以上均是 **P23 待证假设**，任何一项只有在最小化实验中得到可重复证据后，才可写入根因结论。

---

## 2. 正式门禁、诊断门禁与状态机

### 2.1 正式门禁（不可修改）

以下标准来自 `PLAN.md` 和 `config/plan22.yaml`，本计划原样继承：

| 类别 | 指标 | 正式门限 |
|---|---|---:|
| 水量 | E_mass | ≤ 1e-3 |
| 水位 | 两站 NSE_rise | 各自 ≥ 0.70 |
| 水位 | 两站 RMSE_rise | 各自 ≤ 0.30 m |
| 水位 | 两站峰现时差绝对值 | 各自 ≤ 3.0 h |
| 数值 | NaN 数量 | 0 |
| 数值 | 负水深数量 | 0 |
| 边界 | 进口/出口体积 | 账目完整、无未解释的捷径排水 |

任何正式候选必须同时满足全部适用门限。NSE 通过不能抵消 RMSE 失败；E_mass 通过不能抵消水位失败。

### 2.2 PLAN23 诊断门禁

PLAN23 仅允许生成以下状态，不得伪装成正式 S11：

- `diagnostic_pass`：某项诊断流程或数值基准通过；不代表 S11 通过。
- `diagnostic_fail`：诊断明确未通过。
- `diagnostic_inconclusive`：数据或机制证据不足。
- `blocked_environment`：编译、驱动、设备、依赖等环境阻塞。
- `blocked_data`：缺少必要原始观测/强迫资料。
- `blocked_source_mismatch`：当前本地求解器源码与计划假定版本不一致，需重新核对。

### 2.3 S12/E1 解锁规则

- `config/plan22.yaml` 的 `allow_e1_execution` 保持 `false`。
- `src/lfp/plan22.py:e1_allowed()` 的正式门禁逻辑不得被绕过或修改为允许诊断 E1。
- PLAN23 的 E2 求解器对照运行必须使用独立 run 标签与报告。
- E1 Case Builder 可以开发、单元测试、生成不含真实运行输出的 dry-run manifest；不得提交正式 E1 求解器作业。
- 如用户另行批准 E1 探索性运行，必须使用新事件身份（例如 `E1_SHADOW_DIAGNOSTIC`），且不得将其称为盲验证；本计划默认不执行该选项。

---

## 3. PLAN23 总体执行图

```text
P23-00 冻结基线 / 环境 / 源码版本
          |
          v
P23-01 源码时序与质量路径静态审计
          |
          v
P23-02 仅诊断 instrumentation（逐内部步账本）
          |
          v
P23-03 M01-M06 合成最小算例
          |
          +------------------------------+
          |                              |
          v                              v
P23-04 CPU ACC vs CUDA ACC       P23-06 测站与 QVAR / 降雨审计
          |                              |
          v                              |
P23-05 dry-check / NoData /             |
       rain / precision 根因判定         |
          |                              |
          +---------------+--------------+
                          v
               P23-07 ACC vs FV1（必要时 FV2/DG2）
                          |
                          v
               P23-08 冻结 E2 对照运行
                          |
                          +------ P23-09 E07-B 域扩展（独立分支）
                          |
                          v
               P23-10 综合裁决 / S11 复核建议
                          |
                          v
               若正式 S11 全部门禁通过 -> 由既有 gate 决定 S12
               否则保持 S12/E1 LOCKED
```

---

## 4. P23-00：基线、源码与运行环境冻结

**优先级：P0。**

### 4.1 目标

确保后续诊断可以与 P22 失败基线逐项比较；防止 Agent 在不知情情况下使用不同源码、二进制、输入或配置。

### 4.2 输入

- `config/plan22.yaml`
- `reports/plan22/P22_00_baseline_manifest.json`
- `reports/plan22/P22_00_baseline_hashes.sha256`
- `reports/plan22/P22_execution_summary.md`
- `reports/plan22/P22_03_mass_balance_audit.md`
- `reports/plan22/P22_10_S11_gate.json`
- 基线目录 `runs/E2/50m-s11best-imerg`
- `PLAN.md` 中记录的 LISFLOOD-FP 8.3 源码、构建和 GPU 环境信息

### 4.3 Agent 操作步骤

1. 确认当前仓库根路径及工作区状态：

   ```bash
   pwd
   git rev-parse --show-toplevel
   git rev-parse HEAD
   git status --short
   ```

2. 读取 P22 manifest，核对基线目录、输入哈希、运行配置和求解器二进制哈希。
3. 对以下文件重新计算 SHA256：
   - 基线 solver binary；
   - 基线 `run.par`；
   - `dem.asc`、`manning.asc`、`start.wd`；
   - `model.bci`、`model.bdy`、`net_rain.rain`；
   - 与基线相关的 `events.yaml`、参数文件和预处理配置。
4. 找出当前实际参与编译的 8.3 源码根目录。不得仅凭目录名判断版本。记录：
   - Git remote / URL；
   - commit SHA；
   - branch/tag；
   - 本地 dirty diff；
   - `CMakeCache.txt` 中的关键构建选项；
   - `_NUMERIC_MODE`、`_NETCDF`、`_DISABLE_WET_DRY`、`_ONLY_RECT`、CUDA 架构、编译器版本。
5. 记录 `nvidia-smi`、驱动版本、CUDA runtime / toolkit、GPU 可用显存与占用。PLAN.md 当前记录 GPU 0/1 不可用、GPU 2/3 优先，但 Agent 必须重新检查，不能使用过期的设备状态。
6. 若工作区有未提交修改，先完整记录 `git diff --binary` 和 `git status`；不得自动 reset、stash pop 或丢弃。新开发使用独立 worktree 或克隆副本。
7. 建立 `reports/plan23/P23_00_baseline_and_environment.json` 与 `.md`。

### 4.4 产物

```text
reports/plan23/
  P23_00_baseline_and_environment.md
  P23_00_baseline_and_environment.json
  P23_00_source_commit.txt
  P23_00_binary_hashes.sha256
  P23_00_input_hashes.sha256
  P23_00_git_status.txt
  P23_00_cmake_cache_excerpt.txt
  P23_00_gpu_environment.txt
```

### 4.5 通过条件

- 基线 manifest 与输入文件哈希一致；
- 原始基线目录仍只读、未被覆盖；
- 源码 commit 和 solver binary SHA256 明确；
- CUDA、驱动、GPU 使用情况明确；
- PLAN23 使用独立工作树。

### 4.6 停止条件

- 任一基线输入哈希不一致或关键输入缺失；
- 当前 solver binary 与 P22 记录 SHA256 不同，且无法确认差异原因；
- 源码工作树存在未记录改动；
- GPU 驱动异常或设备不可用。

触发停止时，先提交 `blocked_source_mismatch` 或 `blocked_environment` 报告，不得直接以“当前版本应该相同”继续。

---

## 5. P23-01：CUDA ACC 源码执行顺序和质量账本静态审计

**优先级：P0；不启动真实洪水运行。**

### 5.1 目标

把每一个会改变水量的代码位置、时间步变量、边界通量和质量统计变量对应起来，形成一张经源码确认的执行路径图。此工作包完成后，Agent 才能确定 P23-02 instrumentation 应插入的正确位置。

### 5.2 重点源码位置

Agent 必须以 P23-00 冻结的本地源码为准，以下为公开 8.3 源码的核查线索：

| 文件 | 重点函数/范围 | 审计内容 |
|---|---|---|
| `source/cuda/acc/cuda_acc_simulate.cu` | `Simulation::run()` 主循环 | 雨量更新时间、dt 更新时间、Q 计算、NoData 排水、降雨、边界更新、统计、时间推进顺序 |
| `source/cuda/cuda_boundary.cu` | `update_H` kernel | 质量通量散度、dry-check、负水深截断、实际面通量 |
| `source/cuda/cuda_boundary.cu` | `drain_nodata_waterACC` | NoData 单元水量被清除的条件、体积及记账方式 |
| `source/cuda/cuda_boundary.cu` | `update_point_sources_Q/H` | 点源 QVAR/HVAR 的实际增水与质量累计 |
| `source/cuda/acc/cuda_acc_solver.cu` | `update_uniform_rain_func` | `.rain` 均匀降雨是否直接修改 H、使用何种 dt |
| `source/cuda/cuda_rain.cu` | `DynamicRain::updateACC` | NetCDF 动态降雨映射、时序和当前 dt |
| `source/cuda/cuda_stats.cu` | `StatsCollector` | 储量 reduction、MassStats、累计时间、误差计算 |
| `source/cuda/stats.h/.cpp` | `MassStats/StatsEntry/Stats::write` | `.mass` 字段的实际定义和精度 |
| `src/lfp/mass_balance.py` | `storage_volume/emass/mass_balance_summary` | 外部质量账本是否含内部 NoData sink、点源、雨量掩膜和正确边界 |

### 5.3 必须完成的逐项核查

#### A. 确认 E2 实际降雨路径

从基线 `run.par`、manifest、输入文件和启动日志确认：

- `.rain` 是否启用；
- NetCDF `DynamicRain` 是否 enabled；
- 两种降雨路径是否同时启用；
- 雨量栅格是否空间变化；
- 有效降雨面积是否与 Python `rain_volume()` 使用面积一致；
- 降雨尾端是否覆盖全模拟时段；
- 求解器内部的雨量单位和时间插值是否与 Python 积分一致。

不得凭文件名 `imerg` 就假定运行时启用 NetCDF dynamic-rain 路径。

#### B. 确认真实 dt 使用时序

逐项记录：

- 初始 `cuda::dt` 值；
- `dynamic_dt.update_dt_ACC()` 前后的 dt；
- 每一步 `solver.t`、`dt_old`、`dt_new`、`t_end`；
- `DynamicRain::updateACC`、`update_uniform_rain` 分别使用哪个 dt；
- `.bdy` 时序在 `solver.t` 还是 `solver.t+dt` 采样；
- 仿真实际结束时间是否精确覆盖强迫数据尾端。

如 E2 使用 `DynamicRain::updateACC`，必须单独检验“先用旧 dt 加雨、后更新 dt”是否造成每步降雨体积偏差；若 E2 未使用该分支，将其登记为非 E2 根因，不得把它当作当前 E2 的解释。

#### C. 确认 dry-check 与 positivity clipping

从实际运行参数和源码确认 `states.drychecking` 的真实取值。

审计 `update_H` 的过程：

1. 原始四面 `Qx/Qy` 读入局部变量；
2. 计算 `cv+dV`；
3. 若小于零，计算 `WDweight` 并缩放局部出流；
4. 重新计算 dV；
5. 更新 H；
6. 若 H 仍小于零，将 H 截断到 0。

特别核对：dry-check 缩放后的面通量有没有写回共享 `Qx/Qy` 数组；相邻两个网格是否会对同一个内部面采用不同的 limiter 系数；保存到 `.Qx/.Qy` 的值是不是实际参与 H 更新的有效通量。

#### D. 确认 NoData drainage

从 `run.par` 核实 `drain_nodata` 是否开启。若开启：

- 统计 NoData 像元数量及空间分布；
- 检查 NoData 单元 H 是否会在每个内部步被清零；
- 统计被清零的水深总量；
- 检查 `MassStats` 是否把它记为 sink；
- 检查 Python 外部 E_mass 是否单独读取并报告该 sink；
- 检查有效域内单元流向 NoData 单元的内部界面通量是否可以识别。

不得将 NoData 排水静默并入普通外边界出流，也不得在没有物理依据时把所有 NoData sink 视为合理排水。

#### E. 精度与储量

检查：

- `NUMERIC_TYPE` 实际为 float 还是 double；
- `StatsCollector::volume()` 的输入类型、CUB reduction 类型；
- `MassStats` 的数值类型；
- `.wd/.Qx/.Qy` 输出精度和格式；
- Python 读取时是否将 NoData、负值、有限值正确处理；
- 初始储量 V0 是否来自 t=0 的真实场，而不是首个保存时刻；
- 储量统计是否包含 ghost cells、NoData cells 或边界辅助格。

#### F. `.mass` 统计口径

CUDA ACC 主循环里 `StatsCollector::accumulate_mass()` 的调用次数及 `cumulative_time` 更新次数必须对照统计。检查首次写 `.mass` 时 `previous_volume` 是否已经初始化为初始水体体积。把该项与 Python E_mass 分开报告，不可混为同一个问题。

### 5.4 新建脚本与模块

建议创建：

- `scripts/23_01_static_solver_audit.py`
- `src/lfp/solver_source_audit.py`
- `tests/test_solver_source_audit.py`

静态审计不要求复杂 C++ AST；可以使用明确的文件/函数存在性检查、源码片段定位、版本 hash 和人工审核表，但不得只依赖脆弱的固定行号。

### 5.5 产物

```text
reports/plan23/P23_01_solver_execution_path.md
reports/plan23/P23_01_solver_execution_path.json
reports/plan23/P23_01_mass_terms_table.csv
reports/plan23/P23_01_open_hypotheses.md
```

### 5.6 通过条件

- E2 的雨量分支、dry-check、NoData 开关和 numeric precision 均已确认；
- 每个水量修改路径都能对应到代码位置；
- 明确列出模型储量域、输入、外边界输出、内部 sink/source 的符号和单位；
- 明确指出 `.Qx/.Qy` 是否等同于 H 更新使用的面通量。

### 5.7 停止条件

本地源码与 P23-00 版本不一致、无法定位实际执行分支、或运行参数缺失时，工作包为 `blocked_source_mismatch`。不得直接开始修改 CUDA 代码。

---

## 6. P23-02：增加仅诊断的逐内部时间步质量账本

**优先级：P0；这是本计划的核心开发工作包。**

### 6.1 目标

在每个真实内部时间步记录存量、输入、输出、内部掩膜排水、wet/dry limiter 修正和负水深截断。最终得到可以解释每个时间步水量变化的守恒账本，而不是依靠稀疏快照插值反推。

### 6.2 代码隔离要求

- 在 LISFLOOD-FP 独立 worktree 或单独源码副本中实现。
- 新增编译宏/诊断编译选项，例如 `PLAN23_MASS_AUDIT`，默认关闭。
- 诊断功能必须由独立环境变量或诊断配置显式开启；生产二进制在未开启时的计算路径、参数、输出和性能不得变化。
- 诊断二进制命名为 `lisflood-plan23-audit`，不得覆盖原 `lisflood`。
- 所有代码差异保存为 patch：`models/patches/plan23/0001-stepwise-mass-audit.patch`；记录上游 commit、patch hash 和 build hash。
- 初始 instrumentation 只观察和累计，不允许改 H、Q、边界、dt、dry-check 或求解器物理逻辑。

### 6.3 账本时间定义

每条记录必须给出：

- `iteration`：求解器内部步编号；
- `t0_s`：本步开始模拟时刻；
- `dt_old_s`：更新本步 dt 前的 dt；
- `dt_used_s`：本步水动力更新实际使用的 dt；
- `t1_s=t0_s+dt_used_s`：本步结束时刻；
- `dt_next_s`：下一步可用 dt（如果在该时刻已更新）；
- `solver`、`precision`、`drychecking`、`drain_nodata`、`rain_mode`。

时间必须来自求解器内部变量，不能从保存文件序号或名义 `saveint` 推算。

### 6.4 必须记录的体积项

所有体积以 m³ 记录，内部累计使用 FP64（double）诊断 accumulator。不得使用 `NUMERIC_TYPE=float` 的简单全域求和作为唯一质量基准。

| 字段 | 定义 | 正负约定 |
|---|---|---|
| `V_valid_before` | 步开始时所有有效 DEM 单元的水体体积 | 非负 |
| `V_valid_after` | 步结束时所有有效 DEM 单元的水体体积 | 非负 |
| `dV_valid_storage` | `after-before` | 增水为正 |
| `V_nodata_before/after` | NoData 单元 H 的诊断体积 | 非负，仅诊断 |
| `V_rain_uniform_actual` | `.rain` 更新对 H 的实际增量 | 增水为正 |
| `V_rain_dynamic_actual` | NetCDF dynamic-rain 更新对 H 的实际增量 | 增水为正 |
| `V_rain_expected` | 当前有效掩膜、实际 dt 和实际雨强下理论施加量 | 增水为正 |
| `V_point_source_net` | 点源 QVAR/HVAR 的实际净增量 | 增水为正 |
| `V_external_boundary_net` | 计算域外边界的净输入；流入为正 | 流入正、流出负 |
| `V_nodata_drain` | NoData 单元被 drain kernel 清除的体积 | 作为 sink，记录为正的流出量 |
| `V_valid_to_nodata_net` | 有效单元与 NoData 单元界面上的净通量（从有效域流入 NoData 为正） | 有效域的内部掩膜边界流出为正 |
| `V_drycheck_delta` | `sum(dV_limited - dV_raw)`，dry-check 后实际更新相对原始通量更新的有符号体积差 | 有正负 |
| `V_negative_clip_correction` | `sum((H_after_clip - H_before_clip) * cell_area)`，原始更新深度小于 0 后钳为 0 的有符号修正体积 | 通常为正 |
| `V_internal_divergence_sum` | 对所有有效单元实际用于更新 H 的通量散度求和 | 净增水正 |
| `V_internal_face_mismatch` | 内部共享面在两个相邻单元的有效通量不一致所产生的净差 | 有正负 |
| `V_massstats_in/out` | 原求解器 MassStats 的本步输入/输出体积 | 分开记录 |
| `R_step` | 完整分项后仍未解释的逐步残差 | 有正负 |
| `R_cumulative` | 从 t=0 累计的未解释残差 | 有正负 |

### 6.5 质量方程和双重记账检查

必须建立两套互不混淆的域账本：

**A. 有效 DEM 计算域账本**（NoData 单元不计入储量）：

```text
R_valid = dV_valid_storage
          - V_rain_actual
          - V_point_source_net
          - V_external_boundary_net
          + V_valid_to_nodata_net
          - V_other_documented_source
          + V_other_documented_sink
          - V_drycheck_delta
          - V_negative_clip_correction
```

其中 `V_valid_to_nodata_net` 是有效域通过内部 mask 界面流入 NoData 的净体积，按流出有效域为正；如果 NoData 单元被排除在储量之外，该界面通量才是有效域账本中的对应流出项。不能把 NoData 单元被清零的体积再重复计入有效域方程。`V_drycheck_delta` 与 `V_negative_clip_correction` 均定义为实际存量变化相对未修正通量更新的有符号差，因此在残差式中扣除。

**B. 全部存储数组账本**（诊断性地统计 NoData 单元 H）：

```text
R_all = dV_all_storage
        - V_rain_actual
        - V_point_source_net
        - V_external_boundary_net
        + V_nodata_drain
        - V_other_documented_source
        + V_other_documented_sink
        - V_drycheck_delta
        - V_negative_clip_correction
```

该账本用于确认 NoData cells 中暂存的水是否被 drain kernel 清除。`V_nodata_drain` 不能再与已经计入 `V_valid_to_nodata_net` 的同一份水量重复计量。全存储账本必须在相同的 H 数组定义下同时计算 `V_all_storage` 和 `V_nodata_drain`。

注：`V_external_boundary_net` 已包含通过 QVAR 外边界面进入或离开的水，不得再次把相同 QVAR 面流量作为独立 `V_point_source_net` 加入；只有真正的点源类型才计入 `V_point_source_net`。

dry-check 和 clip 的处理必须分两层报告：

1. **物理/边界账本**：使用实际执行的面通量、源项和 sink；
2. **离散修正账本**：dry-check 和 positivity clipping 相对于未修正离散更新造成的改变量；按本计划公式将其作为数值修正项单独扣除，不能藏进物理输入。

不得把 limiter 修正直接当作雨量或 QVAR 输入。

### 6.6 对 `update_H` 的特别 instrumentation 要求

必须在不改变数值结果的前提下，记录：

- 每个单元原始四面通量；
- 原始 `dV_raw`；
- dry-check 后局部四面通量；
- dry-check 后 `dV_limited`；
- `WDweight`、触发次数和被限制总面数；
- 更新前 H、未经截断的 `H_raw`；
- 负水深截断次数与 `V_negative_clip_correction`；
- 有效单元内部共享面的左右/上下两个单元使用的有效通量差。

优先采用每个 block 的 partial reduction，再由单一 reduction 汇总；不要对每个网格执行高竞争的 global atomicAdd。仅在诊断构建中允许额外开销。

**关键测试：**同一内部共享面从两个相邻单元视角计算出的有效通量必须相等且符号相反。如果 dry-check 对共享面做了不一致的局部缩放，必须在报告中直接展示该面及其两个相邻单元的记录。

### 6.7 FP64 储量核算要求

- 水深状态仍保持原 solver 的 `NUMERIC_TYPE`，不因 instrumentation 自动变成 double。
- 诊断求和应将每个 H 转为 double 后再累计，或使用经验证的 FP64 reduction。
- 同时记录 solver 原始精度下的 volume，和诊断 FP64 volume。
- 两套结果的差值单列为 `V_reduction_precision_delta`。
- 对小算例，可额外把 H 拷贝到 host 后用 Python `float64` 复算，作为独立交叉核对；真实 E2 每步不得将全域 H 拷贝到 CPU。

### 6.8 输出文件格式

建议：

```text
runs/diagnostics/PLAN23/<run_id>/
  plan23_mass_steps.csv       # 一行一个真实内部步，缓冲写入
  plan23_mass_summary.json
  plan23_mass_terms.csv
  plan23_mass_events.csv      # dry-check、clip、NoData 等异常事件
  stdout.log
  stderr.log
  manifest.json
```

如完整 E2 的步数过多，可在保持逐步数据完整的前提下将 CSV gzip；不能只输出每 300 s/600 s 一行后仍称“逐内部步账本”。

### 6.9 验收与停止条件

**通过条件：**

- 逐步时间和 dt 无缺行、负值或时间倒退；
- 所有体积字段单位统一为 m³；
- 源项、外边界、NoData sink、wet/dry 修正均能区分；
- instrumentation 开/关两次相同小算例的 H/Q 结果在原构建数值精度范围内一致；
- FP64 volume 与 host 复算在小算例中一致；
- 原始二进制和原始输入未改变。

**停止条件：**

- 诊断代码导致 H/Q 结果改变；
- 多 GPU atomic/reduction 引起无法复现的状态修改；
- CSV 记录并非每个内部步；
- 无法确认面通量与 H 更新使用的是同一时间层。

---

## 7. P23-03：M01–M06 最小合成算例

**优先级：P0；必须先于完整 E2 内部审计。**

### 7.1 通用运行配置

- 使用与基线相同版本的 LISFLOOD-FP 8.3。
- 网格从小矩形开始（例如 32×32 或 64×64），并建立一个较大规模的压力测试。
- 对比测试默认 50 m 等距网格；解析解适用时按解析条件设定物理参数。
- 初始水深、边界、降雨、NoData 掩膜全部由脚本生成并保存 hash。
- 输出每内部步质量账本；所有算例分别使用独立目录。
- 每个算例先运行 CPU ACC，再运行 CUDA ACC；如 solver build 支持，之后运行 FV1。

### 7.2 M01：封闭静水湖

**目的：**隔离内部虚假流动、边界 ghost 更新、储量 reduction 和静水状态保持问题。

输入：

- 平坦或有微地形但满足静水平衡的 DEM；
- 空间常数水面高程，初始水深由 `WSE-DEM` 构造；
- 四周封闭边界；
- 无 QVAR、无雨、无点源；
- 无 NoData，随后增加带 NoData 的变体。

实验变体：

- M01-A：无 NoData、无强迫；
- M01-B：内部 NoData 孔洞、`drain_nodata` 关闭；
- M01-C：同一 NoData 孔洞、`drain_nodata` 开启。

输出：水位/流速变化、逐步储量、残差、NoData 清除量。

通过条件：

- M01-A 水体储量不发生系统漂移；
- 若 M01-B/C 出现差别，必须由 NoData 路径解释；
- 静水状态的流速和水深误差按基准数值精度报告。

停止条件：M01-A 即出现显著漂移时，暂停 E2 运行，先修复最小算例。

### 7.3 M02：封闭域均匀降雨

**目的：**独立验证 `.rain` 施加量、面积掩膜、dt 积分和雨量输出口径。

输入：

- 封闭域；
- 初始干地与初始有水两种情况；
- 常数雨率和分段线性雨率两种 `.rain`；
- 无 QVAR、无 NoData。

理论输入：

```text
V_rain_expected = sum_over_valid_cells(rain_rate_i(t) * cell_area * dt)
```

实验变体：

- M02-A：恒定雨强、固定 dt；
- M02-B：时变雨强、固定 dt；
- M02-C：时变雨强、自适应 dt；
- M02-D：若 NetCDF dynamic rain 是本项目实际路径，额外测试 dynamic-rain 变体。

通过条件：储量增加与实际雨量施加体积一致；`.rain` 线性插值、起止端点和超出时间范围行为与源码一致。

停止条件：实际雨量路径和理论积分时间定义不一致时，先修复雨量时序解释，不得进入 QVAR 复杂测试。

### 7.4 M03：边界流量与点源分离测试

**目的：**检验 QVAR 侧边界、QVAR 点源、内部边界共享面及输出 Qx/Qy 符号。

输入：

- 矩形直槽；
- 上游 QVAR、下游 FREE 或固定合理出口；
- 单独点源 QVAR 变体；
- 不同时序：常量、线性上升、线性下降。

必须分别建立：

- M03-A：只有侧边界 QVAR；
- M03-B：只有点源 QVAR；
- M03-C：侧边界 QVAR + 出流；
- M03-D：流量方向反转（如果格式和 solver 支持）。

通过条件：源项账本与真实水深变化相匹配；边界方向、单宽流量和点源流量换算分别正确；不存在重复计量。

停止条件：侧边界 QVAR 与点源 QVAR 混用、或输入体积误差无法定位。

### 7.5 M04：干湿转换与 positivity limiter 测试

**目的：**定位 dry-check、DepthThresh、负水深 clip、共享面通量一致性。

输入：

- 一段由湿区向干区推进的浅水波；
- 低水深坡面；
- 设计一个容易触发局部水量不足的网格组合；
- 保持所有其他输入不变。

变体：

- M04-A：`drychecking` 关闭；
- M04-B：`drychecking` 开启；
- M04-C：在可保持稳定的前提下改变 `DepthThresh`（原值 1e-3 m、1e-4 m、1e-5 m）；
- M04-D：对照原始输出 Q 与 dry-check 后实际采用 Q。

不得默认 `drychecking` 关闭一定更正确；它可能产生负水深或不稳定。该变体只用于隔离质量机制。

通过条件：

- 共享内部面有效通量能两两抵消，或所有 limiter 引入的净修正被明确量化；
- negative clip 的体积修正与未解释残差分离；
- DepthThresh 改变时质量差异能被量化。

停止条件：发现单元级 limiter 让同一共享面两侧的有效通量不一致时，立即停止参数调节，转入 P23-05 的保守 limiter 设计评估；不能直接在当前 CUDA 代码中单边写回共享 Q。

### 7.6 M05：NoData / drain_nodata 测试

**目的：**量化 NoData 掩膜是否成为未记录内部水量 sink。

输入：

- 与 M03 相同的入流条件；
- 一个已知面积和形状的 NoData 孔洞；
- 关闭/开启 `drain_nodata`；
- 分别让水流接近但不接触、接触、穿过 NoData 边界。

输出：

- NoData 单元 H 的时间序列；
- 被清零水量总和；
- 有效单元流入 NoData 的界面通量；
- 外部边界通量；
- 质量账本残差。

通过条件：NoData 内部排水与计算域边界出流可区分，并可完整闭合；若存在非物理泄漏，应在地形/掩膜定义上修复，而不是把它作为“正常排水”隐藏。

### 7.7 M06：dt 变化下的动态降雨时间序列

**仅当实际 E2 使用 NetCDF dynamic-rain，或代码审计发现该分支影响当前构建时执行。**

目的：检验 `DynamicRain::updateACC` 在 dt 更新前运行时使用的 `cuda::dt` 是否对应当前物理积分区间。

输入：

- 空间雨量场在若干时间片间突变；
- 构造使 CFL dt 明显变化的水深场；
- 对比固定 dt 与自适应 dt。

输出：每步 `rain_rate(t)`, `dt_old`, `dt_used`, 实际增水和理论增水。

停止条件：若当前 E2 未使用此路径，则将 M06 标记 `not_applicable_to_E2`，不得为了执行 M06 改动 E2 输入路径。

### 7.8 测试套件产物

```text
scripts/23_03_run_mass_benchmarks.py
config/experiments/p23_mass_benchmarks.yaml
src/lfp/plan23_benchmarks.py
tests/test_plan23_mass_ledger.py
reports/plan23/P23_03_synthetic_benchmarks.md
reports/plan23/P23_03_synthetic_benchmarks.json
runs/diagnostics/PLAN23/M01-*/ ... M06-*/
```

---

## 8. P23-04：CPU ACC 与 CUDA ACC 一致性诊断

**优先级：P0。**

### 8.1 目标

判断质量残差是否只出现在 CUDA 实现、是否源自 CPU/GPU 两条路径的不同 wet/dry、边界、掩膜或精度逻辑。

### 8.2 输入与构建

- P23-00 冻结的相同 LISFLOOD-FP 源码 commit；
- CPU OpenMP ACC 构建；
- CUDA ACC 构建；
- M01–M05 全部合成输入；
- E2 基线输入，仅在合成测试通过后运行。

必须从原构建 `CMakeCache.txt` 派生独立 build 目录；不要猜测 CMake 选项。任何必要的 CPU/CUDA 不同编译宏都写入报告。

建议输出二进制：

```text
models/build-plan23-cpu-acc/lisflood
models/build-plan23-cuda-acc-audit/lisflood-plan23-audit
```

### 8.3 实验矩阵

| ID | 输入 | CPU ACC | CUDA ACC | 目的 |
|---|---|---:|---:|---|
| C04-01 | M01-A 静水 | 是 | 是 | 基础状态保持 |
| C04-02 | M02-A/B 降雨 | 是 | 是 | 雨量积分 |
| C04-03 | M03-A/B QVAR | 是 | 是 | 边界/点源 |
| C04-04 | M04-A/B 湿干 | 是 | 是 | limiter 与 clip |
| C04-05 | M05 NoData | 是 | 是 | 掩膜排水 |
| C04-06 | E2 冻结输入 | 是 | 是 | 全过程实际行为 |

### 8.4 比较量

- 每步/累计 FP64 守恒残差；
- 最终水量储量；
- 水深栅格差异（MAE、RMSE、最大绝对差）；
- 边界流量过程；
- 湿格数量和负水深/NaN；
- dry-check 次数、clip 体积、NoData sink；
- 模拟时长、内部步数、最小 dt。

### 8.5 通过/停止条件

- 如果 CPU 守恒、CUDA 不守恒：将问题归入 `cuda_path_specific`，暂停 E2 率定和求解器排名，先定位 GPU 实现差异。
- 如果 CPU/CUDA 均出现同样残差：继续调查共同算法/源项/掩膜逻辑，不得把它归结为 CUDA 专有问题。
- 如果两者均守恒但外部 P22 账本不守恒：转向外部输出重建、输出精度或账本定义问题。
- CPU/CUDA 状态差异若超出数值精度可解释范围，先完成一致性定位，禁止用 E2 率定吸收差异。

### 8.6 产物

```text
reports/plan23/P23_04_cpu_gpu_comparison.md
reports/plan23/P23_04_cpu_gpu_comparison.csv
reports/plan23/P23_04_cpu_gpu_comparison.json
models/patches/plan23/0001-stepwise-mass-audit.patch
```

---

## 9. P23-05：数值机制根因定位与保守性修复评估

**优先级：P0；只在 P23-02 至 P23-04 有证据后执行。**

### 9.1 根因分类

Agent 必须按以下分类给出证据，不得用“数值误差”作为笼统结论：

| 根因 ID | 机制 | 证明证据 | 处理方向 |
|---|---|---|---|
| R01 | 外部 `.Qx/.Qy` 快照未反映 dry-check 实际 limiter 通量 | 共享面 effective/raw flux 对照 | 外部账本读取有效通量，或输出 effective Q；不能改输入参数 |
| R02 | dry-check 对同一共享面两侧使用不同 limiter 系数 | 面两侧 limiter audit | 设计单面统一 limiter 或采用已验证求解路径 |
| R03 | positivity clipping 造成可计量的体积修正 | `V_negative_clip_correction` 与 R_step 同步 | 修复正性处理或采用保守限制；不能直接忽略 clip 量 |
| R04 | NoData drainage 是未计入账本的内部 sink | `V_nodata_drain` 与残差闭合 | 明确模型边界/NoData 处理；非物理泄漏应消除 |
| R05 | dynamic-rain 使用错误 dt | 雨量增水与 `dt_old/dt_used` 对照 | 若确认，调整时间更新顺序并补回归测试 |
| R06 | FP32 reduction / ASCII 输出舍入 | FP64 vs FP32 vs ASCII 的体积差 | 质量审计使用高精度数据源；必要时独立评估 double build |
| R07 | `.mass` 统计的时间归一化或初始储量口径错误 | `StatsCollector` 复算差异 | 修复统计输出，不改变水动力方程 |
| R08 | Python 外部质量账本缺项/重复计量 | 独立 Python 复算与逐步 ledger 对照 | 修复账本，更新方法说明，不改变原始结果 |
| R09 | CUDA 并行竞争/同步或索引错误 | CPU/GPU 差异、CUDA sanitizer 或最小复现 | 定位并修复 CUDA 内核 |
| R10 | 当前数据/源项实际不闭合 | 用模型真实施加量仍不能闭合 | 继续拆解 source / boundary，不将其转嫁给观测误差 |

### 9.2 修复原则

- 优先修复**质量记账/输出报告**与**实际数值状态更新**之间的差异。
- 如确实是非守恒的 dry-check 共享面 limiter，不得通过简单地把缩放后的局部 Q 写回共享数组解决，因为两个单元可能竞争写入同一面。必须设计每个共享面唯一 limiter 系数，并对相邻两个单元采用同一个有效通量。
- positivity correction 必须单独统计；不得把截断产生的体积差消失在 H 更新中。
- NoData sink 如属于物理域外排水，必须定义清楚的边界面和流量；如只是无效像元漏水，必须从几何/掩膜构建上处理，不能将其合法化为“无解释 sink”。
- 更改求解器物理更新逻辑前，先保存最小复现、原始结果、数学推导、源码 patch 和回归测试。
- 一个 patch 只修复一个已证明的问题。不要在同一个 patch 中同时改 limiter、rain timing、NoData 和 precision。

### 9.3 修复验收

任何修复 patch 必须：

1. 通过 M01–M06 对应回归测试；
2. 通过原 LISFLOOD-FP `quick_test.sh` 与 `run_suite.sh`（若环境支持）；
3. 在 CPU/CUDA 对照中不引入新的不可解释差异；
4. 对不涉及的求解器路径不产生行为变化；
5. 输出 patch hash 和修复前后逐项差异。

---

## 10. P23-06：宁明测站与水文强迫数据独立质量审计

**优先级：P0；与数值诊断并行，不改任何原始输入。**

### 10.1 目标

判断观测资料和边界强迫的不确定性是否足以解释当前水位误差；明确模型数值误差、输入不确定性与观测不确定性三者的边界。

### 10.2 数据源清单

Agent 从基线 manifest、`data/`、`reports/` 和事件配置中定位原始文件，制作一份 file lineage：

- 宁明站（80704000）原始逐时/逐分钟水位数据；
- 宁明县城站（80704100）原始水位数据；
- 站点基准高程、零点高程、仪器量程/校准资料；
- QVAR 输入序列的来源；
- 若 QVAR 由 Z-Q 关系推算，调取评级曲线及其版本、适用区间和实测流量测验点；
- 上涨/退水阶段是否存在水位—流量滞回或评级曲线分支；
- IMERG 原始文件、V07C 版本、时间覆盖、单位、空间重采样和净雨处理；
- E2 的时区、UTC/Asia/Shanghai 转换和夏令时假设；
- 9 h 缺测的准确起止时间、插补点和质量标记。

### 10.3 QVAR 审计

必须先确认宁明 QVAR 属于以下哪一种：

A. 直接流量观测；
B. 水位经单值评级曲线换算；
C. 水位经分时段/分支评级曲线换算；
D. 其他水文模型或人工整理结果。

若属于 B/C，报告：

- 评级曲线建立与更新时间；
- 曲线有效水位/流量范围；
- E2 洪峰是否超出观测标定范围；
- 是否存在外推；
- 高水位区观测点密度；
- 河床冲淤或测站改造记录；
- 评级曲线不确定性或可追溯误差范围。

不得默认 QVAR±10% 就是合理不确定性。只有原始评级曲线、测验误差或主管部门数据质量说明支持时，才生成范围情景。

### 10.4 水位序列审计

每个站点至少生成：

- 原始水位与质量标记；
- 清洗后水位；
- 未插补数据 mask；
- 缺测时间区间；
- 原始时间戳和转换后 Asia/Shanghai 时间；
- 涨水开始、峰值、退水开始候选时刻；
- 峰值附近数据完整性；
- 测站零点/高程基准及来源。

9 h 缺测必须判断是否覆盖涨水、峰顶或退水段。若覆盖峰值附近，报告峰现时刻区间，不得用插补序列宣称精确峰现时刻；若缺测在事件外，应明确说明它不能解释当前峰现时差。

### 10.5 水位误差分解

除原 S11 指标外，增加以下诊断量：

- 绝对水位 Bias；
- 相对初始水位的 anomaly RMSE；
- 涨幅（peak rise）误差；
- 峰值幅度误差；
- 峰现时差；
- 涨水斜率/涨水历时差；
- 退水斜率/退水历时差；
- KGE 的相关性、均值比和变异系数比三个分量。

原 S11 指标口径必须原样保留；新增指标仅用于诊断，不替代正式门禁。

### 10.6 输入不确定性试验

只有在获得来源支持的误差界限后才做情景：

- QVAR 中心估计、下界、上界；
- 若评级曲线有上涨/退水不同分支，做分支对照；
- IMERG 对照不同时间/空间处理，但必须保留 V07C 原始版本和基线；
- 若有独立雨量站资料，比较事件累计雨量与峰值时段雨强。

每个情景均为 `diagnostic_only=true`，不可用某一情景把观测重新定义成模型拟合目标。

### 10.7 产物

```text
scripts/23_06_station_forcing_qc.py
src/lfp/station_qc.py
reports/plan23/P23_06_station_forcing_data_lineage.md
reports/plan23/P23_06_rating_curve_audit.md
reports/plan23/P23_06_water_level_qc.md
reports/plan23/P23_06_forcing_uncertainty.md
reports/plan23/P23_06_station_metrics_decomposition.csv
```

### 10.8 停止条件

- 原始评级曲线/原始水位数据无法获得：标记 `blocked_data`，不得编造误差范围；
- 站点基准未闭合：不报告绝对水位精度，但仍可报告相对涨水过程；
- 缺测覆盖关键峰值而无法确定峰时：将峰时门禁状态标记为观测不确定性待裁定，不得擅自删除该门限。

---

## 11. P23-07：ACC 与 FV1（必要时 FV2/DG2）受控对照

**优先级：P1；必须先完成 P23-03 的合成基准。**

### 11.1 目标

检验 ACC 的局部惯性近似是否影响宁明洪水传播精度，并确定是否有理由切换求解器。该工作不以“哪个 solver 更容易拟合”为目标。

### 11.2 求解器范围

第一轮只比较：

- ACC / `acceleration`；
- FV1 / `fv1`。

若当前本地 8.3 源码、GPU 构建和 S10 测试证明 FV2 或 DG2 可运行，再扩展比较。不得只凭上游代码存在某个 dispatch 分支就认为本地二进制支持。

### 11.3 控制变量

对每个 solver 必须完全相同：

- DEM 和 grid origin；
- `manning.asc`；
- `start.wd`；
- `.bci/.bdy`；
- `.rain` / dynamic rain 输入；
- simulation time；
- `initial_tstep`、CFL、DepthThresh；
- wet/dry、NoData 设置；
- 边界和输出时刻；
- 数值精度构建设置（若不同，必须另列精度因子，不可混在 solver 对照里）。

不同 solver 不得独立率定 n、D 或 QVAR。

### 11.4 实验顺序

1. 合成直槽/回水基准：ACC vs FV1；
2. 湿干前沿和 NoData 基准：ACC vs FV1；
3. E2 50 m 短时段对照（必须覆盖问题出现的时间段前置状态）；
4. 若短时段发现明显差异，再运行完整 E2 240 h 对照。

P22 记录残差在约 100–140 h 增长，因此真实事件诊断不能只跑最初 24 h。若不完整跑 240 h，至少应运行到残差发生增长和回落的完整窗口，并确保初始状态、强迫和时间连续性一致。

### 11.5 评价指标

数值：

- 每内部步 R_step / R_cumulative；
- E_mass；
- NaN、负水深、wet/dry 修正量；
- 最大 CFL / 最小 dt / 内部步数。

水动力：

- 两站原始 S11 的 NSE_rise、RMSE_rise、峰现时差；
- 水位异常过程差异；
- 河道流量传播时间；
- 涨水与退水过程。

效率：

- 运行时间；
- GPU 峰值显存；
- CPU/GPU 利用率；
- 输出体量。

### 11.6 判定原则

- FV1 的 E_mass 更好，不自动意味着 FV1 水位更准确；
- FV1 的站点误差更好但存在数值扩散/不稳定时，不得直接选用；
- ACC 与 FV1 都有相同的质量残差时，继续调查共同源项/边界/掩膜；
- ACC 只有在快速变化、急流或强回水局部表现出系统性偏差时，才有证据认为局部惯性近似不适用；
- 若 FV1/DG2 通过数值基准且 E2 表现更好，可生成新的诊断候选，但仍须按原 S11 标准重新率定和验收。

### 11.7 产物

```text
config/experiments/p23_solver_comparison.yaml
scripts/23_07_compare_solvers.py
src/lfp/solver_compare.py
reports/plan23/P23_07_solver_comparison.md
reports/plan23/P23_07_solver_comparison.csv
reports/plan23/P23_07_solver_comparison.json
runs/diagnostics/PLAN23/S07-*/
```

---

## 12. P23-08：冻结 E2 全事件对照运行

**优先级：P1；P23-03/04/05 完成且基线可复现后执行。**

### 12.1 目标

在相同 E2 条件下，对比“原始 ACC”“仅修复已证实的数值问题的 ACC”“FV1（及可选 DG2）”，判断质量残差和水位误差是否分别得到改善。

### 12.2 候选类型

- `E2_ACC_ORIGINAL_DIAGNOSTIC`：原始二进制/原始配置，必须复现 P22 基线；
- `E2_ACC_AUDIT_ONLY`：仅增加 instrumentation，不修改物理；
- `E2_ACC_FIX_Rxx`：每次仅带一个已证实根因的修复 patch；
- `E2_FV1_DIAGNOSTIC`：同输入 FV1；
- `E2_DG2_DIAGNOSTIC`：仅在前置合成基准通过且资源允许时执行。

### 12.3 固定输入和配置

除 solver 或已验证修复 patch 外，其余所有文件 SHA256 必须与 P22 基线一致。不得把不同网格、不同雨量或重新生成的 DEM 混入同一求解器比较。

### 12.4 输出与验收

- 完整 run manifest；
- 每步质量账本（audit build）；
- 输出快照和站点水位；
- 与 P22 基线差分；
- 原 S11 指标复算；
- 质量项分解图；
- solver 运行性能报告。

该工作包的结论只可为 `diagnostic_pass` 或 `diagnostic_fail`。不得直接改写 `P22_10_S11_gate.json`，不得生成 E1 运行。

---

## 13. P23-09：E07-B 下游 5 km 域扩展（独立工程分支）

**优先级：P1；不依赖 S11 通过，可与 P23-06/P23-07 并行开发。**

### 13.1 目标

补足 P22-07 未执行的下游计算域延伸能力，评估县城水位过程是否受到当前出口几何影响。

### 13.2 代码范围

先审计现有 `09_case.py` / case builder / DEM crop-resample 模块；尽量扩展现有实现，不重复创建第二套不兼容 case builder。

必须保证：

- 原始 DEM、河槽烧槽 DEM 和 manning 栅格使用完全相同的新 extent、分辨率和 grid origin；
- 河网、NoData、mask 和边界位置同步扩展；
- 原域像元在新域中位置不变，不能重采样后平移半格；
- QVAR 上游边界、降雨覆盖和 startfile 的时间与空间范围正确；
- 下游新增地形有来源和 hash；
- 不把崇左测站基准差 17–30 m 的资料当作已校准 HVAR。

### 13.3 运行设计

- OUT-A：当前域当前出口；
- OUT-B：沿下游河道延伸约 5 km 的候选域；
- 如 5 km 仍位于潜在回水区，增加有证据支持的延伸距离，不得机械固定 5 km；
- HVAR 只有在出口控制水位及垂向基准可信时才可运行。

### 13.4 对照指标

- 县城与宁明水位过程差异；
- 峰现时差差异；
- 出口累计流量；
- NoData/侧向边界排水；
- E_mass；
- 域延伸前后原域内每格水深差。

### 13.5 产物

```text
scripts/23_09_extend_domain.py
src/lfp/domain_builder.py
tests/test_domain_extension.py
reports/plan23/P23_09_domain_extension.md
runs/diagnostics/PLAN23/OUT-*/
```

---

## 14. P23-10：总体验收、根因裁决与正式 S11 重新进入条件

**优先级：P0；所有主线工作包结束后执行。**

### 14.1 根因裁决表

最终报告必须逐项回答：

| 问题 | 必须给出的答案 |
|---|---|
| E_mass 的 0.002–0.0025 是真实数值损失还是外部记账差异？ | 用逐内部步账本和 FP64 储量证明 |
| dry-check 是否改变共享面质量通量？ | 提供触发次数、共享面两侧通量对照及体积影响 |
| negative depth clipping 有多少体积影响？ | 给出累计 m³ 和占输入比例 |
| NoData drainage 是否产生未计量 sink？ | 给出累计 sink、空间分布和外部账本处理 |
| 动态降雨 dt 顺序是否影响 E2？ | 明确 E2 实际分支；若未使用，明确排除 |
| FP32/ASCII 精度影响多大？ | FP64、FP32、ASCII 三方体积对照 |
| CPU 与 CUDA ACC 是否一致？ | 合成/真实算例差值和质量残差 |
| FV1 是否改善水动力结果？ | 相同输入、无独立调参的对照结果 |
| 宁明 QVAR / 两站水位是否存在可量化不确定性？ | 来源、范围、峰值时段和影响 |
| 当前出口是否稳定？ | 如 E07-B 完成，给出域扩展敏感性 |

### 14.2 E_mass 的处理裁决

按以下分支裁决：

**分支 A：逐步内部账本通过，外部快照账本失败。**

- 明确是快照/边界输出/储量精度或账本定义差异；
- 修复独立质量核算方法，保留原始快照结果；
- 新账本必须能由求解器实际更新路径独立复核；
- 重新用同一个基线 run 计算 E_mass；
- 只有经审查的质量口径与 PLAN 正式口径一致，才允许用其参加 S11 门禁；不得仅因改口径而宣布 PASS。

**分支 B：逐步账本显示真实非守恒，且根因是源代码实现。**

- 用一个 patch 修复一个根因；
- 完成 M01–M06 回归和 CPU/GPU 对照；
- 用相同 E2 输入生成新的诊断 run；
- 重新计算水位指标和 E_mass；
- 只有全部原正式门限通过才可申请更新正式 S11 gate。

**分支 C：逐步账本显示主要差异来自明确的 NoData/内部 sink。**

- 证明该 sink 是物理边界排水还是无效掩膜泄漏；
- 物理边界排水必须作为独立出口列入质量账本，并解释其空间位置；
- 非物理泄漏必须修复 DEM/mask 或求解器边界处理；
- 不允许把 NoData sink 加入公式后就自动将模型质量门判为通过。

**分支 D：数值守恒通过，但两站 RMSE/峰差仍失败。**

- 结束质量门根因追查；
- 不再通过修改质量统计来优化水位；
- 转入水文边界、站点数据、河道结构和模型结构不确定性研究；
- 继续不启动 S12。

**分支 E：ACC 存在难以合理修复的局部近似局限，但 FV1/DG2 更适合且通过基准。**

- 形成求解器切换技术论证；
- 新 solver 仍需独立完成全部 S10 基准和 S11 正式门限；
- 不将“替代 solver”视为绕开正式门禁。

### 14.3 正式 S11 再进入条件

只有全部满足以下条件，才允许启动一轮新的正式 S11 受限率定：

1. 当前选定 solver 的合成数值基准通过；
2. 内部质量账本机制已闭合，或外部质量核算被证明与真实求解器更新完全等价；
3. 质量审计项、NoData sink、wet/dry correction、rain 和 QVAR 的计量定义明确；
4. CPU/GPU 或目标部署路径的实现一致性满足可接受误差；
5. E2 的数据和强迫文件哈希冻结；
6. 所有试验结构参数不再处于未解释变化状态；
7. 站点数据缺测和评级曲线的不确定性已如实报告；
8. 重新率定仍只允许按原计划逐参数调整，不得多参数任意搜索。

### 14.4 正式 S11 PASS 条件

重新生成正式 E2 run 后，同时满足：

- `E_mass ≤ 0.001`；
- 宁明县城和宁明站各自 `NSE_rise ≥ 0.70`；
- 两站各自 `RMSE_rise ≤ 0.30 m`；
- 两站各自 `|peak_timing_h| ≤ 3.0 h`；
- NaN=0、负水深=0；
- 边界通量和内部 sink/source 完整可解释；
- 原始强迫和观测口径未被为达标而修改。

任一项不满足，S11 仍为 FAIL，S12/E1 仍锁定。

---

## 15. 配置与目录规范

### 15.1 新配置

新增 `config/plan23.yaml`，至少包含：

```yaml
plan_id: PLAN23
parent_plan: [PLAN.md, PLAN22_S11_1.md]
mode: diagnostic_only
allow_threshold_change: false
allow_formal_s11_promotion: false
allow_e1_execution: false
allow_s12_execution: false
allow_overwrite: false

baseline:
  run_id: 50m-s11best-imerg
  run_dir: runs/E2/50m-s11best-imerg
  manifest: reports/plan22/P22_00_baseline_manifest.json
  gate_json: reports/plan22/P22_10_S11_gate.json
  require_hash_match: true

runtime:
  parallel_gpu_runs: 1
  gpu_selection: runtime_checked_free_gpu
  preserve_original_solver_binary: true
  diagnostic_output_every_internal_step: true

experiments:
  source_audit: true
  stepwise_mass_audit: true
  synthetic_M01_M05: true
  dynamic_rain_M06: auto_if_active
  cpu_gpu_compare: true
  solver_compare: [acc, fv1]
  optional_solver_compare: [fv2, dg2]
  station_forcing_qc: true
  downstream_domain_extension: true
```

上述配置是建议模板。Agent 应将字段与现有配置风格对齐，但不得删除或放松 `allow_e1_execution=false` 等安全字段。

### 15.2 目录

```text
PLAN23.md
config/
  plan23.yaml
  experiments/
    p23_mass_benchmarks.yaml
    p23_cpu_gpu.yaml
    p23_solver_comparison.yaml
    p23_e2_diagnostic.yaml
scripts/
  23_00_preflight.py
  23_01_static_solver_audit.py
  23_02_validate_mass_audit.py
  23_03_run_mass_benchmarks.py
  23_04_compare_cpu_gpu.py
  23_06_station_forcing_qc.py
  23_07_compare_solvers.py
  23_09_extend_domain.py
  23_10_finalize.py
src/lfp/
  plan23.py
  solver_source_audit.py
  mass_balance_step.py
  plan23_benchmarks.py
  station_qc.py
  solver_compare.py
  domain_builder.py       # 若复用现有模块则不重复创建
models/patches/plan23/
  0001-stepwise-mass-audit.patch
  0002-<one-confirmed-fix>.patch
reports/plan23/
runs/diagnostics/PLAN23/
tests/
  test_plan23.py
  test_plan23_mass_ledger.py
  test_solver_source_audit.py
  test_domain_extension.py
```

如果现有项目结构已有同等功能模块，优先扩展，不要为了匹配文件名而重复实现。

---

## 16. 自动化测试要求

至少新增以下测试。测试可用合成小数组或 fixture，不依赖大 GPU run：

1. `test_mass_equation_sign_convention`：流入为正、流出为负，符号唯一。
2. `test_shared_face_cancellation`：相邻两格使用同一面通量时内部通量严格抵消。
3. `test_cell_local_limiter_detects_shared_face_mismatch`：模拟两侧 limiter 不同，必须检测到 mismatch。
4. `test_negative_depth_clip_volume`：负深截断体积修正计算正确。
5. `test_nodata_drain_sink_accounting`：NoData 排水作为独立 sink 计入，不重复计量。
6. `test_qvar_boundary_not_double_counted`：边界 QVAR 不得同时算入 external boundary 和 point source。
7. `test_point_source_qvar_units`：点源 `Q/dx` 的体积换算正确。
8. `test_uniform_rain_variable_dt`：按实际 dt 积分雨量。
9. `test_dynamic_rain_old_dt_detection`：能识别旧 dt/当前 dt 不一致。
10. `test_fp64_storage_reduction`：FP64 reduction 与 host reference 一致。
11. `test_storage_nodata_mask`：NoData 单元不进入有效储量。
12. `test_mass_ledger_step_cumulative_consistency`：逐步残差累计等于累计账本残差。
13. `test_mass_ledger_time_monotonic`：时间连续、dt 正值。
14. `test_no_overwrite_plan23_run_dir`：已存在的目录必须拒绝覆盖。
15. `test_plan23_cannot_unlock_e1`：PLAN23 不能更改 S12/E1 锁定状态。
16. `test_solver_comparison_hash_invariants`：不同 solver run 的非 solver 输入 hash 必须相同。
17. `test_source_audit_matches_local_commit`：报告必须绑定当前源代码 commit。
18. `test_diagnostic_run_cannot_be_formal_gate`：diagnostic_only 产物不能写入正式 S11 gate。

每次完成代码工作包执行：

```bash
uv run pytest tests/test_plan22.py tests/test_plan23.py -q
```

并保留测试输出文件。

---

## 17. 运行命名、manifest 与可复现性

### 17.1 run_id 规则

```text
P23_M01A_<solver>_<sourcehash8>_<timestamp>
P23_M04B_<solver>_<sourcehash8>_<timestamp>
P23_C04E2_<solver>_<patchhash8>_<timestamp>
P23_S07E2_<solver>_<sourcehash8>_<timestamp>
P23_OUTB_<solver>_<sourcehash8>_<timestamp>
```

禁止使用 `best`、`final`、`production` 等容易与正式候选混淆的命名。

### 17.2 manifest 必须字段

- `plan_id=PLAN23`；
- `diagnostic_only=true`；
- run_id、开始时间、结束时间、退出码；
- git repo commit、dirty diff hash；
- LISFLOOD 上游 commit、patch hash；
- solver binary SHA256；
- 编译器、CUDA toolkit、driver、GPU 型号；
- solver 名称、NUMERIC_TYPE 精度；
- DEM、manning、startfile、bdy、bci、rain、event config 的 SHA256；
- `.par` 完整副本和 SHA256；
- drychecking、drain_nodata、depththresh、cfl、initial_tstep、saveint、massint；
- 每个输入源项和输出量的体积定义及单位；
- 执行命令与工作目录；
- stdout、stderr、性能数据路径；
- 结果摘要与限制。

### 17.3 运行资源策略

- 一次只启动一个大型 GPU run；
- 每次运行前 `nvidia-smi` 检查空闲设备；
- 默认选择当前空闲且未被其他用户占用的设备；
- 不终止任何已有 GPU 进程；
- 驱动报错（如 CUDA error 999）时，停止本批次，不自动循环重试；等待环境恢复后先跑 M01 smoke test。

---

## 18. Agent 每个工作包的报告模板

每个工作包结束时必须输出一份 `reports/plan23/P23_xx_*.md`，包含：

1. **状态**：PASS / FAIL / INCONCLUSIVE / BLOCKED。
2. **目标与结论**：回答工作包要解决的问题，不只罗列文件。
3. **输入**：逐项列出路径和 SHA256。
4. **代码改动**：文件、函数、行段、patch hash；若无改动明确写“无”。
5. **运行配置**：solver、precision、CFL、dt、DepthThresh、drychecking、NoData、rain mode、GPU。
6. **实际命令**：完整命令、cwd、退出码。
7. **产物**：文件路径和大小。
8. **定量结果**：使用表格、单位和误差定义。
9. **与预期差异**：说明是否出现新问题。
10. **根因判断**：confirmed / rejected / unresolved，附证据。
11. **停止条件**：是否触发；如何处理。
12. **下一步**：只列计划允许的后续工作包。

报告不能把 stdout 作为唯一证据；必须有机器可读 JSON/CSV。

---

## 19. 推荐 Agent 启动指令

将以下指令连同本文件交给 DSH / Claude Code / Codex Agent：

```text
请严格按照仓库根目录 PLAN23.md 执行 PLAN23。

执行要求：
1. 先完整阅读 PLAN.md、PLAN22_S11_1.md、PLAN23.md，以及 reports/plan22 下的 P22_execution_summary、P22_03_mass_balance_audit、P22_10_S11_gate 和 P22_00 baseline manifest。
2. 严格从 P23-00 开始，逐工作包执行；每完成一个工作包先生成 Markdown + JSON/CSV 证据，再进入下一包。
3. 不得修改任何正式验收门限，不得启动正式 S12/E1，不得改变 config/plan22.yaml 中的 E1 lock。
4. 不得覆盖已有 runs、P22 报告、生产 solver binary 或原始数据。所有运行写入 runs/diagnostics/PLAN23/<unique_run_id>/。
5. 优先核查 CUDA ACC 的实际执行路径，重点验证 dry-check 单元局部通量缩放、负水深截断、NoData drainage、dynamic-rain dt 顺序、FP32 reduction 和 .mass 统计口径。它们目前只是待证假设，必须通过小算例证实后才能定性。
6. 先实现只观察、不改变物理状态的逐内部时间步 FP64 质量账本；完成 M01-M05（M06 按实际 rain path 决定）后，才做 CPU/GPU 对照与 ACC/FV1 对照。
7. 对照实验严格冻结非求解器输入；不得独立调参以追求更好拟合。
8. 并行 GPU 作业数为 1；启动前动态检查设备占用；不得终止其他进程。
9. 若前置 gate 失败，只允许继续 PLAN23 明确标记为 independent 的诊断工作；遇到数据、源码或环境阻塞时，生成阻塞报告，不得猜测或绕过。
10. 最后按 P23-10 输出根因裁决和重新进入 S11 的条件。只有全部原正式门限满足，才能建议 S11 PASS；否则明确保持 S11 FAIL、S12/E1 LOCKED。

不要只给执行建议；要实际完成当前环境可执行的代码、测试、构建、合成算例与报告，并逐包更新执行状态。不得承诺后台执行或以后交付。
```

---

## 20. 参考资料与源码核查入口

以下资料用于 Agent 理解源码和数值方法。执行时以 P23-00 实际锁定的源码 commit 为准，网页当前 `main` 不能代替本地源码版本。

1. 项目基线计划：<https://github.com/jiabingxiing/1215LISFLOOD/blob/master/PLAN.md>
2. PLAN22 执行总结：<https://github.com/jiabingxiing/1215LISFLOOD/blob/master/reports/plan22/P22_execution_summary.md>
3. PLAN22 质量审计：<https://github.com/jiabingxiing/1215LISFLOOD/blob/master/reports/plan22/P22_03_mass_balance_audit.md>
4. PLAN22 失败门禁：<https://github.com/jiabingxiing/1215LISFLOOD/blob/master/reports/plan22/P22_10_S11_gate.json>
5. 外部质量账本实现：<https://github.com/jiabingxiing/1215LISFLOOD/blob/master/src/lfp/mass_balance.py>
6. LISFLOOD-FP 8.3 上游源码：<https://github.com/ihaseeburrehman/LISFLOOD-FP-8.3>
7. CUDA ACC 时间循环：<https://github.com/ihaseeburrehman/LISFLOOD-FP-8.3/blob/main/source/cuda/acc/cuda_acc_simulate.cu>
8. CUDA ACC solver：<https://github.com/ihaseeburrehman/LISFLOOD-FP-8.3/blob/main/source/cuda/acc/cuda_acc_solver.cu>
9. CUDA boundary / wet-dry / NoData：<https://github.com/ihaseeburrehman/LISFLOOD-FP-8.3/blob/main/source/cuda/cuda_boundary.cu>
10. CUDA statistics：<https://github.com/ihaseeburrehman/LISFLOOD-FP-8.3/blob/main/source/cuda/cuda_stats.cu>
11. LISFLOOD-FP 8.0 数值求解器论文：<https://gmd.copernicus.org/articles/14/3577/2021/>

---

## 21. 最终执行裁定

本计划不是再次尝试通过调参降低 E_mass，而是先回答质量门禁背后的真实问题。

**第一优先级：**确认外部质量账本是否遗漏 NoData sink、dry-check 实际有效通量、negative clipping、降雨实际施加量和精度误差；在此基础上建立逐内部步账本。

**第二优先级：**用 M01–M06 将各机制拆开，再对照 CPU ACC 与 CUDA ACC，区分求解器共同机制和 GPU 专属实现。

**第三优先级：**完成 ACC/FV1 对照，判断局部惯性近似是否适合宁明事件；必要时再评估 FV2/DG2。

**第四优先级：**对宁明 QVAR 评级曲线和两站水位观测开展独立不确定性审计；数据不确定性不能替代数值质量守恒。

**第五优先级：**在原 E2 输入和原 S11 门限下重新评估候选 solver。若未通过，保持 S11 FAIL；E1 正式盲验证继续锁定。E07-B 等独立工程工作可以继续推进。

最终原则：**允许研发流程前进，不允许正式验收口径后退。**
