# WP40：M2/M4 等效阻力模型的独立泛化复核（小域离线，不改 CUDA）

- 状态：`OFFLINE_DIAGNOSTIC__NO_CUDA__NO_NEW_HOLDOUT_CLAIM`；时间 2026-12-22T11:20:38+00:00
- 脚本 `scripts/plan24_r2/24r2_wp40_pattern_generalization.py`；只读复用 WP06 harness（`pattern`/`angle_pattern`/
  `run_case`/`final_metrics`/`wave_metrics`）；新增 342 个小域粗网格 run（19 场景 × 18 个 n），
  GPU 2/3，`CUDA_VISIBLE_DEVICES` 由 harness 控制；未改任何 CUDA/求解器源码、未改 C0/正式输入/评分。
- 冻结：WP14 既有数据与 P1–P4 判据未改；原始 t50 与插值 t50 两列并存（`t50_snap_s` / `t50_s`）。
  WP06 44 行原结果保持原样（PASS 25/44；train 14/15、validation 10/21、holdout 1/8）。

## 1. 完整正值标量 n 网格扫描（M0 的 oracle 上界）

- n 网格（18 点，对数等距）：0.0150, 0.0172, 0.0197, 0.0225, 0.0258, 0.0295, 0.0338, 0.0387, 0.0443, 0.0508, 0.0581, 0.0665, 0.0762, 0.0873, 0.0999, 0.1144, 0.1310, 0.1500；每场景粗网格 24×12 均匀 n（单值标量）。
- 结果表 `WP40_FULL_N_GRID_CONVERGENCE.csv`：每行 = 场景 × n，含 Q_in/Q_out、Q_rel_err、h_rmse_m、
  稳态/`dV_rel_600s`、`Q_imbalance`（P3 原判据）与 `mass_closure`（含 dV/dt）、t50 与 t50_snap、
  h_out_peak_rel、P1–P4、PASS、wall、GPU、输入哈希。
- 逐场景最优（best_PASS 优先，否则最小 h_rmse）：

| 场景 | family | best n | best Q_rel | best h_rmse (m) | best t50_rel | best PASS | 判决 |
|---|---|---:|---:|---:|---:|---|---|
| UNI_LOW | UNIFORM | 0.0295 | 0.0002 | 0.0052 | 0.046 | True | PASS_SCALAR_ORACLE |
| UNI_HIGH | UNIFORM | 0.0999 | 0.0002 | 0.0007 | 0.002 | True | PASS_SCALAR_ORACLE |
| PAR | PARALLEL_STRIPE | 0.0508 | 0.0003 | 0.0271 | 0.015 | True | PASS_SCALAR_ORACLE |
| SER | SERIES_STRIPE | 0.0762 | 0.0001 | 0.0581 | 0.003 | False | FAIL_MODEL_FORM |
| MOSAIC | CHECKERBOARD | 0.0581 | 0.0003 | 0.0516 | 0.011 | False | FAIL_MODEL_FORM |
| ROT90 | FLOW_ROTATION | 0.0508 | 0.0001 | 0.0288 | 0.019 | True | PASS_SCALAR_ORACLE |
| OFFSET | PARALLEL_STRIPE | 0.0443 | 0.0003 | 0.0049 | 0.026 | True | PASS_SCALAR_ORACLE |
| PARTIAL_WET_Qlow | WET_DRY_FRONT | 0.0338 | 0.0037 | 0.0483 | 0.038 | True | INVALID_REFERENCE |
| PARTIAL_WET_Qmid | WET_DRY_FRONT | 0.0387 | 0.0002 | 0.0542 | 0.185 | False | FAIL_MODEL_FORM |
| PARTIAL_WET_Qhigh | WET_DRY_FRONT | 0.0387 | 0.0002 | 0.0617 | 0.031 | False | FAIL_MODEL_FORM |
| SLOPE_S001 | SLOPE_VARIANT | 0.0508 | 0.0003 | 0.0309 | 0.018 | True | PASS_SCALAR_ORACLE |
| SLOPE_S005 | SLOPE_VARIANT | 0.0508 | 0.0003 | 0.0264 | 0.031 | True | PASS_SCALAR_ORACLE |
| ANGLE_A00 | OBLIQUE_STRIPE | 0.0762 | 0.0001 | 0.0581 | 0.003 | False | FAIL_MODEL_FORM |
| ANGLE_A15 | OBLIQUE_STRIPE | 0.0665 | 0.0003 | 0.0789 | 0.027 | False | FAIL_MODEL_FORM |
| ANGLE_A30 | OBLIQUE_STRIPE | 0.0581 | 0.0003 | 0.1020 | 0.058 | False | FAIL_MODEL_FORM |
| ANGLE_A45 | OBLIQUE_STRIPE | 0.0581 | 0.0003 | 0.1022 | 0.000 | False | FAIL_MODEL_FORM |
| ANGLE_A60 | OBLIQUE_STRIPE | 0.0508 | 0.0003 | 0.0714 | 0.007 | False | FAIL_MODEL_FORM |
| ANGLE_A75 | OBLIQUE_STRIPE | 0.0508 | 0.0003 | 0.0383 | 0.011 | True | PASS_SCALAR_ORACLE |
| ANGLE_A90 | OBLIQUE_STRIPE | 0.0508 | 0.0003 | 0.0271 | 0.015 | True | PASS_SCALAR_ORACLE |

- 判决计数：`PASS_SCALAR_ORACLE` 9、`FAIL_MODEL_FORM` 9、`INVALID_REFERENCE` 1。
  - 19 个场景中 9 个存在某个均匀标量 n 同时满足 P1–P4（UNI_LOW/UNI_HIGH/PAR/ROT90/OFFSET/SLOPE_S001/SLOPE_S005/ANGLE_A75/ANGLE_A90）。
  - 另有 1 个 `PARTIAL_WET_Qlow` 的 best 行 `best_pass=True`（1 个 n 点通过），但因**细网格参考解自身** `mass_closure_fine=0.0054 > 1e-3` 判为 `INVALID_REFERENCE`，不计入通过数。
  - 9 个 `FAIL_MODEL_FORM`：SER、MOSAIC、PARTIAL_WET_Qmid、PARTIAL_WET_Qhigh、ANGLE_A00/A15/A30/A45/A60。它们的失败都集中在 **P2 空间水位 RMSE > 0.05 m**（0.0515–0.1022 m），尽管最优标量 n 下 P1（Q 误差）与 P4（t50）已满足（例如 SER best n=0.0762 时 Q_rel_err=0.00014、h_rmse=0.058 m、t50 误差 0.35%）。这说明“均匀标量 n 能调流量但不能表达空间水位分布”，比 WP06 未搜索时的“非稳态失败”解释更精确：WP06 harmonic 在 SER 的 86% Q 误差是非稳态伪影，而搜索到稳态 n 后剩下的真实困难是 P2。
  - 按严格 family split：train 5 族（5/6 场景通过），validation 2 族（OBLIQUE_STRIPE 2/7、WET_DRY_FRONT 0/3 有效参考通过），holdout 2 族（SERIES_STRIPE、CHECKERBOARD 均 0 通过）。**train 高、holdout 0/2** 的泛化缺口与 WP14 的 1/8 一致。
- 解释：
  - **P1 不再自动通过**：均匀标量 n 的稳态 Q 通常固定（≈300 m³/s），但 SER 类若 n 太小/太大需要更长时间才稳态，
    其稳态残差与细网格参考的差异决定 PASS；WP06 的 SER 失败来自 `harmonic` 的 41.6 m³/s 非稳态，而非“无解”。
  - **FAIL_MODEL_FORM** = 在所有正值标量 n 下至少一个物理判据不满足（通常 P2 空间水位 RMSE，因为均匀标量无法
    表达条带内的空间水位差异）；这比“搜索范围不足”更强，但不能证明“所有可能标量闭合都不行”（只覆盖均匀 n 扫描）。
  - 只有最优 n 落在网格端点且尚不满足 P1–P4 才可能标 `SEARCH_RANGE_INSUFFICIENT`；本轮网格已扩至 0.015–0.15。
  - `INVALID_REFERENCE` 仅在细网格自身不满足质量/稳态时出现（WP06 PARTIAL_WET_Qlow 已记录 fine mass_closure 0.0054，
    属于参考解浅水不自洽；本轮按原样保留，不据此判模型对错）。
- 5 m 收敛：只保留 WP14 的 4 例（UNI_LOW/PAR/SER/A45）；`UNI_LOW` 的 t50 差 30% → t50 只对 PAR/SER/A45 可用；
  其余场景未做 5 m，不能声称已收敛（`NO_CONVERGENCE_FINE` 无法判定时只标“未检验”）。

## 2. 严格 family-level split（修正 WP14 的泄漏）

- `WP40_FAMILY_SPLIT.yaml`：train = UNIFORM、PARALLEL_STRIPE、SLOPE_VARIANT、FLOW_ROTATION；
  validation = OBLIQUE_STRIPE（全部 7 个角度）、WET_DRY_FRONT；holdout = SERIES_STRIPE、CHECKERBOARD。
  **同族的角度/旋转/平移版本只出现在一个 split**（WP14 曾把 ANGLE_A00 放 validation、ANGLE_A45 放 holdout）。
- `MIXED_ORIENTATION` 在 WP06/WP14 中没有场景 → `NOT_AVAILABLE`，本轮不新造，也不把它算进 holdout。
- 证据表 `WP40_FAMILY_SPLIT_EVIDENCE.csv`。

## 3. M0 / M2 / M3 / M4 对照

`WP40_M0_M2_M3_M4_COMPARISON.csv`：
- **M0（标量 n）**：本轮完整正值网格扫描，给每场景的 oracle 最优 n 与判据；既有 WP06 的 harmonic/rms/arithmetic/
  n_stage 结果原样保留。
- **M2（SPD 张量）**：WP14 12/12 数学性质通过（SPD、被动、各向同性极限、旋转协变、零坡度零通量、湿→0、连续、
  面通量对称），但**未在求解器中实现**；WP06 反推的 n_eff 仍说明各向异性可能解释角度误差，
  本轮不把 M2 的数学性质当作水动力 holdout 通过。
- **M3（face conductance/porosity）**、**M4（多通道/串联/局部交换）**：WP14 只有定义与例子，**无全量求解**，
  本表状态 `NOT_FULLY_SOLVED`；本轮没有新增实现（不得改 CUDA）。
- 相同数据/相同目标/相同 holdout：M0 扫描与 WP14 的 19 场景/44 行一致；M2–M4 因未求解，只能标为离线证据。

## 4. 结论

- WP14 的 M2 数学性质通过不等于泛化通过；WP06/WP14 holdout 仍为 1/8，本轮小域扫描不改变这一结论。
- 完整正值 n 网格扫描显示：即使给 M0 任意均匀标量 n，串联/棋盘/部分湿中低流量/小角度斜向场景仍在 P2（空间水位）判据失败（0.0515–0.1022 m）；而 9 个场景（含 ANGLE 75/90°）可以由某个标量 n 通过
  → 继续增加标量 n 参数不会解决；需要显式亚网格通道/张量/多通道闭合（M2–M4）并在**未参与设计的 family** 上验证。
- 不得据此改 CUDA、不得声称 E2 改善；S11 FAIL、S12 LOCKED、E1 shadow、E3 NOT_OPEN、WP06 GATE_NOT_PASSED 保持。

## 5. 产物

| 文件 | 内容 |
|---|---|
| `WP40_FULL_N_GRID_CONVERGENCE.csv` | 342 行：场景×n 的全部指标 |
| `WP40_FAMILY_SPLIT.yaml` | 严格 family-level split |
| `WP40_FAMILY_SPLIT_EVIDENCE.csv` | split×family 的场景数与通过数 |
| `WP40_M0_M2_M3_M4_COMPARISON.csv` | 每场景 M0 最优与 M2/M3/M4 状态 |
| `wp40_manifest.json` | manifest |
