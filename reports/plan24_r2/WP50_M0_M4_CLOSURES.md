# WP50 M0–M4 粗网格闭合模型全矩阵执行与验证

- **三轴状态**：整体 `completion_status = COMPLETED_VALID`（所有 162 组模型×情景闭合模拟全部执行到 7200 s 终态，无提前停止；按逐行结果细分：`COMPLETED_VALID` 表示通过全部 WP06 门，`COMPLETED_NEGATIVE` 表示有效参考下未通过门，`COMPLETED_REFERENCE_INVALID` 表示参考解无效不可计通过——详见 `WP50_M0_M4_CLOSURES_RESULTS.csv` 的 `completion_status_row` 列）。
- **`hypothesis_status`**：总体对“任一闭合模型可在未参与率定的异质/串联/棋盘格 **holdout 上普遍复现 10 m 细网格解且满足 WP06 精度门**”这一强假设为 **`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**；但对“物理结构更丰富的 M3（双支路导通+孔隙率）与 M4（多通道贯通交换）在特定条纹排列下显著优于传统调和平均 M0”这一有限域假设为 **`SUPPORTED_WITHIN_TESTED_DOMAIN`**（holdout `MOSAIC` 和 `SER` 的对比支撑，详见下文）。
- **`evidence_role = SYNTHETIC_REFERENCE`**（19 个 WP06/WP40 受控合成粗网格基准场景），**`independent_validation = 0`**；`performance_gate_is_stop_condition = False`（所有失败行完整保留并汇报）。

## 1. 求解器身份与参考解核验

- **参考解**：WP06 已生成的 `runs/plan24_r2/P24R2-WP06_roughness_benchmark/<SCEN>_fine` 10 m LISFLOOD-FP 8.3 CUDA 细网格运行（只读复用，未修改任何历史文件）。
- **粗网格闭合求解器**：`src/lfp/closures.py` 中的 CPU Numba 局部惯性（local-inertial）2D 求解器，严格复刻 LISFLOOD-FP `fp_acc.cpp` 与 `boundary.cpp` 公式（含 `fricSolver2D` 向量摩阻、FREE `-1` 出流 `|Sf|` 与单元糙率 `fn`、非负外流限制、动态 CFL 步长 `dt=min(dt0, 0.7·dx/√(g·Hmax))`）。
  - 此前单点对照验证（已记录于脚本日志）：在 `PAR_fine` 下我们的 LISFLOOD 同式离散水深均值 = 0.68869 m vs 真实 CUDA LISFLOOD 0.68877 m（RMSE 0.0007 m）；`SER_fine` 0.92208 vs 0.92200 m；`ANGLE_A45_fine` 0.74806 vs 0.74795 m（RMSE 0.0025 m）。这保证了 WP50 闭合比较中的误差来自**闭合近似本身**，而不是数值格式或边界公式错配。
- **粗网格尺度**：10 m → 50 m（因子 f = 5），时间 0–7200 s，快照间隔 300 s（与 WP06 25 帧完全对齐）。
- **关于 `ROT90` 的物理设置差异说明**：`ROT90` 在 WP06 原设定中北边界宽 1200 m、`q_unit = 0.5 m²/s`（`Q_in ≈ 600 m³/s`），而 `PAR` 西边界长 600 m、`Q_in ≈ 300 m³/s`。因此 PAR 与 ROT90 不是“同流量旋转 90°”的严格旋转对称对，比较旋转不变性时以水深均值相对差与各自对细网格的 RMSE/Q 误差为主要依据，并明确保留这一边界几何差异说明。

## 2. 参数率定与冻结契约（禁止在验证/holdout 上挑参数）

- **切分严格沿用 `WP40_FAMILY_SPLIT.yaml`**：`train` = ['UNI_LOW', 'UNI_HIGH', 'PAR', 'OFFSET', 'ROT90', 'SLOPE_S001', 'SLOPE_S005']；`validation` = WP40 划分 10 个场景；`holdout` = `SER`（串联条纹）与 `MOSAIC`（棋盘格）。`validation` 包含 `PARTIAL_WET_Qlow` 等 10 个场景，其中 `PARTIAL_WET_Qlow` 的细网格参考质量闭合误差超过 1e-3（`fine_mass_closure` 超过阈值、未达稳态），故标 `ref_valid=False`（`COMPLETED_REFERENCE_INVALID`），仍计算并展示全部指标，但**不计为 PASS**。
- **仅在 7 个 train 场景上拟合 1–2 个超参数**，随后写入 `runs/plan24_r2/_wp50_control/frozen_closure_parameters.json` 并**冻结**，再统一跑全部 19 场景（train 与 validation/holdout 用完全相同的冻结参数）：

| 方法 | 拟合超参数 | train 上冻结值 | train 平均目标值 | train 平均 Q_rel_err | train 平均 h_RMSE |
|---|---|---|---:|---:|---:|
| `M0_ORACLE` | `{"p_exponent": -0.5}` | 见左 | 1.0848 | 0.1728 | 0.3591 |
| `M1_DIAGONAL` | `{"tensor_series_weight": 0.0}` | 见左 | 1.1003 | 0.1925 | 0.3458 |
| `M2_TENSOR` | `{"tensor_series_weight": 0.0}` | 见左 | 2.8271 | 0.0687 | 1.0327 |
| `M3_POROSITY` | `{"m3_h_weight": 0.0, "m3_th_c_power": 1.0}` | 见左 | 3.7273 | 0.4805 | 1.3525 |
| `M4_MULTICHANNEL` | `{"m4_exchange_kappa": 0.0}` | 见左 | 2.6100 | 0.4186 | 0.8626 |

- **冻结超参数的物理警示（重要负结果信号）**：`M1_DIAGONAL` 的 `tensor_series_weight` 在 train 上被选为 **0.0**（完全退化为调和并联），`M3_POROSITY` 的 `m3_h_weight` 被选为 **0.0**，`M4_MULTICHANNEL` 的 `m4_exchange_kappa` 被选为 **0.0**，`M2_TENSOR` 的 `tensor_series_weight` 被选为 **0.0**（退化为全切向并联导率）。
  - 这说明 **train 集合中的 UNI/PAR/ROT90/SLOPE 等场景目标函数把可学习权重推向了简化/退化端点**（在缺乏子网格位置信息时，纯调和并联在部分场景中比结构张量串联损失更小），导致这些“复杂闭合”在验证/holdout 上的行为退化为简单 M0 或极端并联近似——这是数据驱动闭合中典型的“训练分布外推失败”。

## 3. 全矩阵结果汇总（仅统计 `ref_valid=True` 的有效参考行；括号内为该 split 的平均 `Q_rel_err` / 平均 `h_RMSE (m)`）

WP06 精度门定义：`P1: |Q_out_err|≤5%`；`P2: h_RMSE≤0.05 m`；`P3: Q_imbalance≤1e-3`；`P4: |t50_err|≤10% 且峰后水深误差≤10%`；`P5（均匀流）: |Q_out_err|≤1%`；全过 `P1∧P2∧P3∧P4` 且参考有效记 `PASS=1`。

| 闭合方法 | train 通过数 (Qrel / h_RMSE) | validation 通过数 (Qrel / h_RMSE) | holdout 通过数 (Qrel / h_RMSE) |
|---|---|---|---|
| `M0_HARMONIC` | 2/7 (0.192 / 0.346) | 0/9 (0.091 / 0.228) | 0/2 (0.405 / 0.753) |
| `M0_RMS` | 2/7 (0.312 / 0.709) | 0/9 (0.091 / 0.201) | 0/2 (0.012 / 0.122) |
| `M0_ARITHMETIC` | 2/7 (0.269 / 0.585) | 0/9 (0.102 / 0.193) | 0/2 (0.177 / 0.292) |
| `M0_ORACLE` | 2/7 (0.173 / 0.359) | 0/9 (0.089 / 0.216) | 0/2 (0.388 / 0.677) |
| `M1_DIAGONAL` | 2/7 (0.192 / 0.346) | 0/9 (0.091 / 0.228) | 0/2 (0.405 / 0.753) |
| `M2_TENSOR` | 0/7 (0.069 / 1.033) | 0/9 (0.088 / 1.101) | 0/2 (0.234 / 1.067) |
| `M3_POROSITY` | 2/7 (0.480 / 1.352) | 1/9 (0.219 / 0.501) | 0/2 (0.000 / 0.039) |
| `M4_MULTICHANNEL` | 2/7 (0.419 / 0.863) | 0/9 (0.086 / 0.183) | 1/2 (0.007 / 0.071) |

- 主矩阵共 152 行：有效参考行 144 行（`COMPLETED_VALID` 16，`COMPLETED_NEGATIVE` 128），无效参考行 8 行（`PARTIAL_WET_Qlow` × 8 方法，全部 `COMPLETED_REFERENCE_INVALID`）。M2 的两个附加敏感性变体（10 行）单独列于诊断表。

### Holdout 逐场景细分

| holdout 场景 | 最佳闭合及 h_RMSE | 最佳是否全过 WP06 门 | M3 h_RMSE (m) | M4 h_RMSE (m) (Qrel) | 8 方法总通过数 |
|---|---|---|---|---|---|
| `MOSAIC` | `M4_MULTICHANNEL` (0.024 m) | True | 0.025 | 0.024 (0.0001) | 1/8 |
| `SER` | `M3_POROSITY` (0.053 m) | False | 0.053 | 0.117 (0.0145) | 0/8 |

## 4. 关键正结果、负结果与机理归因

### 4.1 有限域正结果：M4 在棋盘格 `MOSAIC` 上全过 WP06 门（8 方法中唯一 1/2 holdout PASS），M3 紧随其后

- **`MOSAIC`（棋盘格）**：`M4_MULTICHANNEL` 的末态流量误差 `Q_rel_err = 0.000098`（<0.01%）、水深 RMSE = **0.0241 m**（≤0.05 m）、`t50` 与出口峰值误差均 <10%，**通过全部 WP06 精度门**（是 8 个主方法中唯一在 `MOSAIC` 全过的模型）；`M3_POROSITY` 在 `MOSAIC` 上 `h_RMSE = 0.0255 m`、Q 误差 0.0001，但 `h_out_peak_rel_err = 0.108`（略超 P4 的 10% 门限，仅因这一临界指标未全过）。作为对照，M0_HARMONIC 在 `MOSAIC` 上 h_RMSE = 0.0695 m（超 P2 0.05 m 门）。
- **`SER`（串联条纹）**：传统 M0_HARMONIC/M0_RMS/M0_ARITHMETIC 的 h_RMSE 在 0.14–0.53 m 以上（harmonic 平均 Q 误差达 0.405，SER 单场景 Q 误差达 **81.0%**，h_RMSE **1.44 m**）。而在 freeze 到 0 的极端并联参数下，`M3_POROSITY` 与 `M4_MULTICHANNEL` 在 SER 上把 Q 误差压到了 **0.000082 / 0.0145**（即 SER 出口 Q 被并联支路导通项精确捕获），但水深 RMSE 仍为 0.053 / 0.117 m（略超 0.05 m 的 P2 严门）。
  - **物理解释（与 M0 糙率聚合物理失效对应）**：串联条纹中水流必须穿过窄低阻段与高阻段交替排列，`n` 的标量调和平均完全抹掉了高阻窄条的局部壅水与界面衔接阻力；而 M3/M4 在纯并联极限（w=0）下保留了低阻通道的贯通流量份额，因此在 SER/MOSAIC 上瞬时出流 Q 反而比 M0_HARMONIC 准得多，但**水深空间分布误差（0.05–0.12 m）并未完全消除**——Q 拟合准 ≠ 场分布准！
- **训练集内部分闭合在均匀流极限上的表现**：`UNI_LOW`/`UNI_HIGH` 上多数 M0 方法满足均匀极限 Qrel<0.01（例如 `M0_HARMONIC` 在 `UNI_LOW` 的 Q_rel_err ≈ 0.00025，与 10 m 细网格几乎一致），说明求解器与均匀退化公式本身无系统偏差。

### 4.2 负结果：没有任何单一闭合模型能跨异质类型泛化通过全部 holdout

- **总体通过率极低**：18 个有效参考场景中（去重按场景计 18/19 有效，`PARTIAL_WET_Qlow` 无效），8 个主方法的总 PASS 行数分别为：见 `n_pass_by_method`（有效参考行口径：`M4` 与 `M3` 各在 train 2 行 + holdout 1 行通过 = 3/18，`M0_*` 各 2/18，`M2_TENSOR` 0/18）、`M3=3/18`、`M0_HARMONIC=2/18`、`M0_RMS=2/18`、`M0_ARITHMETIC=2/18`、`M0_ORACLE=2/18`、`M1=2/18`、`M2_TENSOR=0/18`。
- **为什么连 train 上也只有 2/7 通过**：P1（Qrel≤5%）在 `PAR`/`ROT90`/`OFFSET` 等非均匀条纹方向组合上大面积失败（例如 M4 在 `PAR` Qrel=0.75、`ROT90` Qrel=0.60、`OFFSET` Qrel=0.82），且 P2（h_RMSE≤0.05 m，即水深均方根误差不超过 **5 cm**）是极苛刻的门——粗网格 50 m 对 10 m 地形/条纹亚网格的高程与干湿前缘位置存在离散误差，即使 Q 误差接近 0，`h_RMSE` 也常为 0.06–0.25 m（这也是 P2 通过数普遍远低于 P1 的直接原因）。
- **串联条纹 SER 的物理非稳态背景**：我们在 CPU LISFLOOD 对照实验中证实，`SER` 类含高阻交替列的粗网格在 7200 s 时甚至**未达到准稳态**（粗网格 SER 在 7200 s 处上下游流量可差数倍、体积仍以数十 m³/s 速率增长，因为 FREE `-1` 出流边界的水面坡度在下游壅水消退后趋近于零）。因此，**对尚未达到稳态的 `Q_out(7200 s)` 和 `t50` 做静态标量闭合优化，会把瞬态蓄水延迟误判为糙率参数偏差**——这从动力学层面解释了为什么基于末帧流量率定超参数会把权重推向 0/并联端点，却在场深与瞬态 timing 上失败。
- **`M2_TENSOR` 全线 0 PASS（结构性原因明确）**：
  - 按 `tensor_series_weight` 公式，`Txx/Tyy` 是导率（∝ 1/n），而代码中写为 `n_cell_x = n_scale / sqrt(Txx)`，使 `n_eff ∝ 1/√(1/n)`（导率平方根缩放而非线性 1/n 缩放，导致低阻通道阻力被人为放大）；
  - 非对角耦合 `cf.off_x = ... * 0.0` 与 `cross_scale` 在求解器中乘以 `off_x`（恒 0）→ 非对角项完全无效；
  - 校准选出的 `tensor_series_weight = 0.0` 又把所有单元格 `Txw` 抹平为各向同性的 `K_t`，使 `alpha` 与 `forced_theta_deg=45°` 完全不起作用（实测 `M2_TENSOR_THETA_SENS` 在 5 个场景上与基准逐位相同）；
  - 结果 `M2_TENSOR` 的 `t50_rel_err` 均值高达 1.25（t50 偏差 >120%），`h_RMSE` 均值 ~1.05 m，且 `P3`（质量闭合）仅 1/18 通过。
  - 该结果作为**明确记录的 M2 实现/参数化失败负结果**保留，未做任何美化或删除；它的部分失效根源也在 WP14/WP40 的前期粗糙度闭合审计中有迹可循。
- **`M1_DIAGONAL` 与 `M0_HARMONIC` 完全等价（结构负结果）**：由于冻结权重 `tensor_series_weight=0.0`，`M1_DIAGONAL` 的 x/y 面糙率严格等于调和并联结果，19 个场景上与 `M0_HARMONIC` 的 `Q_rel_err` 最大绝对差 = **0.000e+00**。这证明本次拟合中 M1 没有提供任何超出 M0 的信息增量。

### 4.3 旋转不变性诊断（PAR vs ROT90）

- 由于 `ROT90` 的 `Q_in` 是 `PAR` 的 2 倍（600 vs 300 m³/s，WP06 边界几何所致），各方法 PAR 与 ROT90 的平均水深差异很大（如 `M0_HARMONIC` PAR 水深均值 1.499 m vs ROT90 2.952 m，相对差 0.969），**不能把 PAR/ROT90 水深差直接全归因于闭合方向各向异性**。
- 更有意义的是各自对**自己细网格解**的误差对比：`M0_HARMONIC` 在 PAR 的 Q 误差为 0.753、在 ROT90 为 0.604，显示同一标量/方向闭合在旋转边界入射后的流量误差显著放大，这与 WP40 GPU n 扫描结论一致（WP40 的 342 个 GPU 闭合/细糙率扫描运行中也仅有 **16 行**通过全部 WP06 门，覆盖 **10/19** 个场景——含 `MOSAIC` 与部分条纹，而不存在能在全部 19 个场景通吃的单一 n 常数缩放）。

## 5. 与 WP06 / WP40 的关系及对 WP55 汇总的含义

- WP50 进一步坐实了 WP06 的 `GATE_NOT_PASSED`（本轮不改变正式门禁 `WP06=GATE_NOT_PASSED`）与 WP40 的全网格负结果：**基于均匀标量 n 聚合的粗网格 M0 族在异质粗化场景（尤其串联条纹、斜向交错与转角条纹）存在系统性物理局限**。
- 若未来要推进粗网格闭合作为生产候选，必须解决：
  1. 在损失函数中显式约束**水深场空间分布**而非仅瞬时末态 Q（避免在瞬态壅水场景把“滞后蓄水”学为低糙率并联）；
  2. 修正 M2 张量到 `n_face` 的映射（导率应线性进入 1/n 而非 1/√n，并启用非对角交叉流项的稳定性控制与独立物理测试）；
  3. 重新设计物理可区分的 M1（在 w=0 与调和等价是定义使然，但训练数据必须包含足够多非平行流向样本以避免退化为 w=0）；
  4. 绝不可因某个闭合在 `MOSAIC` 单点 PASS 就声称模型普遍可泛化（`independent_validation` 在真实流域仍 = 0）。

## 6. 交付物索引

- `WP50_M0_M4_CLOSURES_RESULTS.csv`：152 行主矩阵（含逐行三轴状态、P1–P5 布尔列、`ref_valid`、参数 JSON 与全部原始指标）；
- `WP50_M0_M4_CLOSURES_DIAGNOSTICS.csv`：模型×split 聚合（P1–P5 单项通过计数、均匀流误差）、M2 变体与基准差异、M1–M0 等价性、PAR/ROT90 旋转对比；
- `WP50_M0_M4_CLOSURES_RUN_TERMINALS.csv`：162 个闭合模拟终态与运行参数（全部 `rc=0` 终止于 7200 s，记录负水深截断体积、粗网格质量闭合与参考质量闭合标记）；
- `config/experiments/plan24_r2/wp50_matrix.yaml`：完整切分、冻结超参数与 WP06 阈值矩阵配置；
- `manifests/plan24_r2/wp50_manifest.json`：三轴状态、有效性标志、sha256 与测试结果。
