# WP30 / P6：WP13 河道架构 + WP14 阻力闭合的离线后续（只读汇总）

- 状态：`READONLY_SYNTHESIS__NO_NEW_RUNS__DIAGNOSTIC_ONLY`；时间 2026-12-21T14:47:51+00:00
- 只汇总既有 WP13/WP14（无新模型、无新 run），核实的可执行前置门仍关闭。

## 1. WP14 pattern-family split 的解释（这是 P6 的首要问题）

`WP14_PATTERN_FAMILY_SPLIT.csv`（19 个 scenario 聚合）→ `WP30_WP14_PATTERN_FAMILY_SUMMARY.csv`：

| family | n_rows | n_pass | pass_rate |
|---|---:|---:|---:|
| holdout | 8 | 1 | 0.125 |
| train | 15 | 14 | 0.933 |
| validation | 21 | 10 | 0.476 |

逐 scenario：`WP30_WP14_PATTERN_FAMILY_DETAIL.csv`：
| family | scenario | n_rows | n_pass | best_variant |
|---|---|---:|---:|---|
| holdout | ANGLE_A45 | 2 | 0 | none |
| holdout | MOSAIC | 3 | 1 | arithmetic |
| holdout | SER | 3 | 0 | none |
| train | OFFSET | 1 | 1 | harmonic |
| train | PAR | 3 | 3 | harmonic |
| train | ROT90 | 1 | 1 | harmonic |
| train | SLOPE_S001 | 2 | 1 | harmonic |
| train | SLOPE_S005 | 2 | 2 | harmonic |
| train | UNI_HIGH | 3 | 3 | harmonic |
| train | UNI_LOW | 3 | 3 | harmonic |
| validation | ANGLE_A00 | 2 | 0 | none |
| validation | ANGLE_A15 | 2 | 0 | none |
| validation | ANGLE_A30 | 2 | 0 | none |
| validation | ANGLE_A60 | 2 | 1 | harmonic |
| validation | ANGLE_A75 | 2 | 1 | harmonic |
| validation | ANGLE_A90 | 2 | 2 | harmonic |
| validation | PARTIAL_WET_Qhigh | 3 | 3 | harmonic |
| validation | PARTIAL_WET_Qlow | 3 | 0 | none |
| validation | PARTIAL_WET_Qmid | 3 | 3 | harmonic |

- 结论：**train 14/15 高，validation 10/21 掉到 ~48%，holdout 1/8（12.5%）几乎全败**（SER 0/6, ANGLE_A45 0/2, MOSAIC 1/2）。
  同条带附近角度的 validation 不泛化到未见过的斜向 45°/串联/棋盘结构。
  → 不能拿 train/validation 的 pass 声称泛化；证明必须过的 **预先注册 holdout** 才能谈。
- **M1 对角闭合不采用**（θ=45° 丢 |T_xy|/T_xx=23.1%）。**M2 数学性质（19/19 或 12/12）通过 ≠ 水动力 holdout 通过**。
  当前 holdout 1/8 说明需要 M4 或显式 subgrid path/channel。**M2/M4 未获准实装**（不得改 CUDA）。
- 若继续：先 C++ 离线参考算子 → 局部 GPU 原型 → 才可能申请正式 CUDA；缺一不可。

## 2. WP13 channel architecture 后续（离线/局部）

- WP13 已证：`subgrid_channel` 与 `supergrid_channel_1d` 均 **CPU-only**（CUDA 源码去注释后 channel 0 词），
  109 断面全部 `confidence_tier={'remote_sensing_width__dem_derived_bed': 108, 'unknown': 1}`（无实测断面）；84 个 50 m 局部算例 rc0=**84/84**。
- **参数未识别**：断面几何是 `remote_sensing_width__dem_derived_bed` → 以区间/集合表示，不写成真实断面；
  在参数未识别前**不得**移植到正式 GPU 模型。
- 下一步只允许局部原型：比 A(η)/P(η)/K(η)/储水/河洪交换/数值稳定性，尤其 `supergrid_channel_1d` 的 confluence 局部爆
  值已标 INVALID；`subgrid_channel` 的 `is_large` 分支未覆盖（不要当全流域能力）。
- 汇总（`WP30_WP13_BY_ARCH_SUMMARY.csv`）：arch median verr_rel 等。
| arch | n | rc0 | verr_median | h_mid_median |
|---|---:|---:|---:|---:|
| A | 21 | 21 | 0.00933677 | 2.904 |
| B | 21 | 21 | 8.68918e-07 | 2.287 |
| C | 21 | 21 | 0.0105243 | 3.333 |
| D | 21 | 21 | 0.00659665 | 3.444 |

## 3. 不允许的动作（硬边界）

- 未改 CUDA / 未改 `models/lisflood-fp-8.3/source/**`；未改 C0/正式输入/评分；
  S11 FAIL、S12 LOCKED、E1 shadow、E3 NOT_OPEN、WP06 GATE_NOT_PASSED 未变。
- 没有新 run（`WP13_LOCAL_ARCH_RESULTS.csv` 84 行为既有）；无新的全尺度 SGC/1D 矩阵。
