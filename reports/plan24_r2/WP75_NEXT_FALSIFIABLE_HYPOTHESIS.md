# WP75 下一可证伪结构假设（next falsifiable structural hypothesis）

- 状态：`PROPOSED_NOT_TESTED`（本轮 WP75 只做复核与归因，不设计/拟合新算子）
- 生成 UTC：2026-12-23T13:19:14+00:00
- 来源：`PLAN24_R2_WP71_WP79_next_research_cycle.md` §7 第 8 条；基于 `WP75_CLOSURE_REVERIFICATION_MATRIX.csv`

## 0. 为什么必须有这个假设

WP75 的完整 72 格 method×family×split 复核给出一个明确负面结论：**当前局部闭合均不足**。
- 9 个候选 × 19 场景的 162 个有效 (method, scenario) 对共 18 PASS（原始 WP50 8 方法 16/144 不变；
  M2_FIXED 补全到 19 场景后 2/19，均为 train）。
- holdout（SERIES_STRIPE、CHECKERBOARD）共 18 个有效 (method, scenario) 对，仅 1 个 PASS：
  只有 M4_MULTICHANNEL 的 MOSAIC 通过（M4 holdout 1/2）；**没有任何方法同时通过两个 holdout family**。
- 依次修正 M2 实现缺陷（M2_FIXED）后，holdout 仍然 0/2；M1 的旋转协变在 θ=45° 丢失非对角项；
  M3 face-conductance 在 SER 的 WSE RMSE 0.053 m 差 0.003 m 即通过但不过；M4 只在 MOSAIC 过。
- 因此下一假设不能是“再调 n / 再调权重”，必须是**结构假设**：缺的是局部闭合完全不携带的
  **子网格连通/路径（非局部拓扑）信息**，而不是标定常数。

## 1. 假设 H-WP75-1：连通性感知的 face conductance（subgrid graph min-cut closure）

**陈述.** 在每个粗面（coarse face）上，用 5 m 细网格 n 场建立子格图：节点=5 m 细格，边=4 邻接，
节点容量 c_i = h_i^{5/3} / n_i；把该面两侧粗格内的半格节点取源/汇，求最大流最小割
C_face（= 该面的子格连通导率），再令 n_eff,face = n_scale / C_face（或用 θ_c 折成 Manning n）。
等价：把“标量/张量/孔隙率”的局部平均换成**子格图上的 bottleneck/min-cut 导率**。
它只用 5 m 细 n、细 DEM 的子格统计（粗网格可获取），**不使用任何细网格模拟水位/流量**，
也没有可调超参数（n_scale=1 冻结）——不是把 M0–M4 重新参数化。

**为什么它可证伪且不同于本轮候选.** 本轮 8 个局部闭合都是“逐格/逐面局部代数量”（mean/harmonic/RMS/
tensor/θ_c 份额）；它们对 SERIES_STRIPE（串联条带）与 CHECKERBOARD（棋盘不连通）的 WSE 空间误差
（P2）在最好标量下仍 0.052–0.102 m（WP40），因为局部量无法表达“路径是否存在/瓶颈宽多少”。
H-WP75-1 直接把这个拓扑量计算出来：例如 CHANNEL_BREAK 上 percolates=False ⇒ C_face=0，局部模型却给出
有限导率（WP66）。若假设成立，只需换面导率，求解器/判据/时间步不变。

## 2. 预注册的可证伪检验

- **数据**：同一 19 场景 × 同一 5 m/10 m 参考、WP40 family-level split（train=UNIFORM/PARALLEL_STRIPE/
  SLOPE_VARIANT/FLOW_ROTATION，validation=OBLIQUE_STRIPE/WET_DRY_FRONT，holdout=SERIES_STRIPE/CHECKERBOARD）。
- **唯一改动**：每面导率 estimator 换 H-WP75-1 的 min-cut C_face。其余 solver 原子、时间步、P1–P4、
  评价脚本（WP50 evaluator v1）全部冻结（见 WP75_REFERENCE_FREEZE.json）。
- **预测（success）**：在 holdout 两个 family 上同时通过 WP06 P1–P4：
  Q_rel_err ≤ 5%，WSE RMSE ≤ 0.05 m，mass imbalance ≤ 1e-3，t50 & h_out_peak rel ≤ 10%；
  holdout pass = 2/2 family（≥2 个 holdout 场景）且 holdout WSE RMSE 中位数
  从当前最好 0.07063 m 下降 ≥ 30%（≤ 0.04944 m）。参数只能 train 族调（建议零调参）。
- **否证（falsification）**：若一次预注册运行（无 holdout 选参）未达上述任一条件（holdout < 2/2 或
  WSE RMSE 降幅 < 30%），**拒绝 H-WP75-1**，不得再在 holdout 上迭代；并记录是 P1（Q）/P2（WSE）/
  P4（t50/peak）哪条先失败。
- **对照**：冻结的 M4_MULTICHANNEL（当前 holdout 1/2）与 M0_RMS 基线；同 solver 同判据。
- **边界**：仅在 19 场景合成小域（SYNTHETIC_REFERENCE）内检验；通过也不能声称真实 E2 或独立验证
  （independent_validation=0，S11 FAIL/S12 LOCKED/E1 shadow/E3 NOT_OPEN 不变）。

## 3. 若 H-WP75-1 被否证，下一个（预注册备用）结构假设 H-WP75-2

**陈述.** 把粗格内的等效导率从“单面 C_face”升级为**多支路并联网络 + 支路间交换**（M4 的完整
multi-channel graph 版本：K_face = Σ_parallel (w_k/n_k) + bottleneck 串联项），与 H-WP75-1 同时冻结。
否证 H-WP75-1 后只改此一项再测；若也失败，则下一层是“显式子格 path/channel（局部细网格嵌入）”，
而不是继续调 n 参数——这是 WP14 §5.3 预登记的路线。

（本文件只定义假设与判据，不执行估计/拟合；H-WP75-1 的检验列入 `next_independent_tasks`: WP77/WP79。）
