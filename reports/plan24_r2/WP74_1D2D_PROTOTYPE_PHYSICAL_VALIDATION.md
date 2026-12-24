# WP74：1D 河道—2D 洪泛区局部原型的物理验证
生成 UTC：2026-12-23T13:24:17+00:00；分支 plan24-r2；HEAD 8ad5a66；脚本 `scripts/plan24_r2/24r2_wp74_1d2d_prototype_validation.py`。
- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（局部数值/结构可行性）；`PARAMETERS_UNIDENTIFIED`（0 个实测断面）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0
- 结论仅限**数值/结构可行性**：0/109 实测断面（WP08），全部几何为遥感/DEM 派生参数区间，不称实测。
## 0. 关键约束与证据索引
- **C0 烧槽 DEM 与独立 1D channel 控制体互斥**：WP74 原型中 2D 洪泛区只保留 `channel_cells_in_2d_storage=0` 的滩地格，1D 体积 `A(η)·dx` 只记入 1D 控制体；`overlap_volume_m3=0`，`no_double_count_ok=true`。C0 通道保护掩膜审计：C0 channel_protection_mask cells=30758 share=1.9267% of domain; if 2D storage included these channel cells AND 1D channel volume is kept -> double count = 1.9267% of domain. WP74 prototype uses 1D-only channel volume and 2D floodplain cells exclude channel mask (wd=0); overlap_volume=0. (share=1.9267%), 若把通道格同时计入 2D 就是双计。未改 C0（c0_modified=false）。
- **每个 1D–2D 接口每时间步只算一次交换量、两侧反号**：`WP74_INTERFACE_EXCHANGE_LEDGER.csv` 共 34560 行（16 接口 × 2160 步），`q_computed_once=1`，`dV_1d=−q·dt`，`dV_2d=+q·dt`，`mismatch_m3≡0`；两步方向分别有 5176 次 1D→2D、25656 次 2D→1D。
- **分别闭合河道、洪泛区和总控制体质量账本**：`WP74_CONTROL_VOLUME_LEDGER.csv` 的 CHANNEL/FLOODPLAIN/TOTAL 三本账逐场景闭合，max |residual|=2.331e-07 m³，max closure_rel=1.369e-10。
- **断面 A(η),P(η),R(η),K(η),V(η) 连续且物理合理**：`WP74_SECTION_GEOMETRY.csv` 解析闭式 + 数值微分核对（dA/dη=水面宽、单调、bankfull 连续）。
- **遥感/DEM 断面只给参数区间**：`WP74_SECTION_PARAMETER_INTERVALS.csv`；validity_flags=`PARAMETERS_UNIDENTIFIED`；0/109 measured。
## 1. 方法（局部原型）
- 断面：两段梯形（主槽 W0、边坡 z_main、bankfull 深 H_bf；bankfull 以上缓坡滩地 z_fp=0.05）。`A(η)=W0 h+ z_main h²`（h≤H_bf）等闭式，`K=(1/n)A R^(2/3)`，`V=A·L`。
- 原型类型（width_to_dx）：SUBGRID 0.5 (<1 格)，TRANSITIONAL 2.0 (1–3 格)，SUPERGRID 6.0 (>3 格)。
- 场景（6）：STRAIGHT、BEND（sinuosity 1.2 + 外岸/内岸交换宽 1.5/0.5）、TRIBUTARY_CONFLUENCE（中点侧向源 0.6·Qbf）、OVERBANK_EXCHANGE（涨水—退水，0.75+0.60 sin）、LOCAL_SECTION_CHANGE（中段 W0×0.5）、DRY_WET_TRANSITION（干->湿->干）。
- 1D 通量：kinematic Manning rating `q=K(η)√S`，单面上游唯一通量；1D–2D 接口用 `weir_exchange_q`（既有 CPU 核，未改），每 link 单一 q_link；每条 outflow 以可用体积限幅（0.5×v_avail），两侧严格同量反号。
- 2D 滩地：n_fp_rows×n_reach 单元，内部扩散为共享面通量；周界闭边界。
- 对照：WP49 `run_reference_exchange`（既有 CPU-only 参考实现）与 WP74 `run_local_prototype`（kinematic cascade）+ 单 reach RK4 level-pool 简化参考照 `WP74_REFERENCE_COMPARISON.csv`。GPU=NOT_AVAILABLE_IN_REPO，CPU-only cost 实测。
## 2. 断面几何（`WP74_SECTION_GEOMETRY.csv`）
- 3 个解析断面，每断面 163–164 个 η 点（含 bankfull 精确点 ±1e−7）。
- interior max |dA/dη − top_width| = 2.812e-03 m（含 h>0 全部点；h=0 的 np.gradient 单边差 O(dh) 已排除）；`dA_equals_topwidth_ok` 全体 True=True；`monotonic_ok`=True；`continuous_ok`=True；`bankfull_continuity_ok`=True。
- 例：rect W0=40,h=3: A=120, P=46, R=2.6087, K=7580.1, V=6000；trapezoid W0=20,z=1.5,h=4: A=104, P=34.422, top=32.0, K=7245.06, V=5200。
## 3. 解析/参考检验（`WP74_ANALYTIC_TESTS.csv`）
- 34 项检验，34/34 passed（all=True）。类别：BANKFULL, DRY_WET, EXCHANGE_LAW, RATING_CURVE, REFERENCE_COMPARISON, SECTION_GEOMETRY。
- 覆盖：矩形/梯形闭式 A/P/R/K/V；dA/dη=top width；bankfull area/perimeter/topwidth/conveyance 连续（相对 gap<1e−5）；dry limit=0；Manning rating 恒等式、宽槽近似、Q↔η roundtrip、d lnQ/dlnh→5/3；weir 自由/淹没/零点/反对称；RK4 简化参考 vs 局部原型相对误差。
- 例：GEOM_RECT_CONVEYANCE expected=7580.1116 numeric=7580.1116；RATING_EXPONENT_WIDE_RECT numeric=1.6627 (expected 1.6667)；REFERENCE_RK4_V1_REL numeric=1.04e-07。
## 4. 原型矩阵（`WP74_PROTOTYPE_MATRIX.csv`）
- **18 格 = 3 prototype types × 6 scenarios**（≥3×4）。
- max interface/closure mismatch = 4.629e-10 m³；max closure_rel = 2.283e-10；n_negative_depth_steps 合计 0。
- 全部 18 格：n_active_exchange_steps>0；direction_changes 中位 1019（含 1D→2D 与 2D→1D）。
- width_to_dx 取值 0.5, 2.0, 6.0；矩阵头 6 行字段：matrix_id / prototype_type / scenario / max_interface_mismatch_m3 / max_closure_rel / max_wd2_m。
|matrix_id|max_interface_mismatch_m3|max_closure_rel|max_wd2_m|direction_changes|
|---|---:|---:|---:|---:|
|SUBGRID__STRAIGHT|3.010e-11|2.61e-11|0.291|1185|
|SUBGRID__BEND|3.459e-11|2.29e-11|0.295|1133|
|SUBGRID__TRIBUTARY_CONFLUENCE|2.692e-11|1.55e-11|0.398|1557|
|SUBGRID__OVERBANK_EXCHANGE|4.877e-11|4.13e-11|1.397|1217|
|SUBGRID__LOCAL_SECTION_CHANGE|2.194e-11|1.94e-11|1.880|3651|
|SUBGRID__DRY_WET_TRANSITION|3.595e-11|1.11e-11|0.458|571|
|TRANSITIONAL__STRAIGHT|1.171e-10|7.95e-11|0.164|617|
|TRANSITIONAL__BEND|1.132e-10|5.71e-11|0.162|721|
|TRANSITIONAL__TRIBUTARY_CONFLUENCE|9.527e-11|7.14e-11|0.237|1211|
|TRANSITIONAL__OVERBANK_EXCHANGE|1.842e-10|5.18e-11|0.762|725|
|TRANSITIONAL__LOCAL_SECTION_CHANGE|1.039e-10|7.32e-11|1.144|2471|
|TRANSITIONAL__DRY_WET_TRANSITION|1.614e-10|4.57e-11|0.309|177|
|SUPERGRID__STRAIGHT|4.629e-10|2.28e-10|0.128|473|
|SUPERGRID__BEND|3.888e-10|2.07e-10|0.126|905|
|SUPERGRID__TRIBUTARY_CONFLUENCE|3.215e-10|1.90e-10|0.194|1223|
|SUPERGRID__OVERBANK_EXCHANGE|4.597e-10|1.56e-10|0.638|779|
|SUPERGRID__LOCAL_SECTION_CHANGE|3.133e-10|1.81e-10|0.643|2202|
|SUPERGRID__DRY_WET_TRANSITION|3.811e-10|1.86e-10|0.258|371|

## 5. 控制体质量账本（`WP74_CONTROL_VOLUME_LEDGER.csv`）
- 每个场景 3 条 CHANNEL/FLOODPLAIN/TOTAL 账（共 54 条）+ C0 mask audit 1 条。
- CHANNEL: ΔV1 = ext(q_in+q_trib−q_out) − Σq_link·dt；FLOODPLAIN: ΔV2 = +Σq_link·dt；TOTAL: ΔV=ext。
- max |closure residual|=2.331e-07 m³, max closure_rel=1.369e-10, closure_ok 全部 True=True。
- **不可双计证明**：`channel_cells_in_2d_storage=0`；`overlap_volume_m3=0`；若把 1D 通道体积再计入 2D（naive）则 `double_count_if_naive_m3`=最终 channel volume、ratio 见列。两账互斥，无任何重复体积。
## 6. 接口逐时步账本（`WP74_INTERFACE_EXCHANGE_LEDGER.csv`）
- 代表算例 TRANSITIONAL×OVERBANK_EXCHANGE：16 接口 × 2160 步 = 34560 行。
- per-row `mismatch_m3` max=0.000e+00；step-level `step_interface_mismatch_m3` max=6.617e-11 m³。
- 方向：1D→2D 行 5176，2D→1D 行 25656；每条记录含 q_exchange_m3s、direction、cum_exchange_m3。q_computed_once=1。
## 7. 误差随网格/时间步收敛（`WP74_CONVERGENCE.csv`）
- time-step study (TRANSITIONAL OVERBANK, metric=max_wd2): fit order **1.593** (dt 5,2.5,1.25 vs ref 0.625); dt=20/10 unstable (见 FAILURE_MODES)，不进入拟合。
- grid study (W0=100 fixed, metric=max_h1, dt=5·dx/50): fit order **2.056** (dx 50,25,12.5 vs ref 6.25)。
- single-reach RK4 reference time-step: order **1.001**。
- 读法：`order_fit` 为该 study 的 log(err)-log(param) 斜率；`in_fit` 标出用于拟合的行。
## 8. 失效模式（`WP74_FAILURE_MODES.csv`）
- 16 条，含：双计 naive、分开限幅两侧不一致、无 limiter 负水深、dt/dx CFL 失稳、平底滩地 topwidth 跳变、legacy 梯形湿周公式、η<zbed 负面积、subgrid 栅格宽度量化、负入流 sinusoid、tributary 双计、weir 支路跳变、measured 标签、GPU 宣称等。
- 每行有 observed_value/severity/status/mitigation_or_guard；未修 lfp 的 weir branch jump 明确记为 DETECTED_NOT_FIXED_IN_LFP（不改变质量守恒）。
## 9. 计算成本（`WP74_COMPUTE_COST.csv`）
- 本 run CPU wall 合计 59.9 s（OMP_NUM_THREADS=2；纯 NumPy/CPU，单工作站）。
- **GPU=NOT_AVAILABLE_IN_REPO**：本仓库无 WP74 的 CUDA/GPU 实现，不得引用论文 GPU 时间当作本仓库能力；所有 cost 均为 CPU wall time。
## 10. 对照（`WP74_REFERENCE_COMPARISON.csv`）
- 现有 CPU-only 通道实现：WP49 `run_reference_exchange`（未改，importlib 调用）；WP74 `run_local_prototype`（kinematic cascade）；WP74 单 reach RK4 level-pool 简化参考照（`WP74_ANALYTIC_TESTS.csv` 的 REFERENCE_RK4_*）。
- 三者均满足单面唯一通量/两侧反号；差异在 1D 动量近似（WP49 用 dh/dx 扩散项、WP74 用 kinematic rating）。
## 11. 完成定义核对与局限
- 接口与控制体守恒：max interface mismatch 4.629e-10 m³；三本账 max residual 2.331e-07 m³。
- 解析/参考对照：全部通过（见 §3）。
- 误差收敛：time order 1.59，grid order 2.06。
- 失效模式与 CPU/GPU 成本：见 §8/§9。
- **局限**：0/109 实测断面；所有断面/参数为合成或遥感/DEM 参数区间（PARAMETERS_UNIDENTIFIED）；结论限定为**数值与结构可行性**，不称真实河道/真实 WSE 已识别；不改正式 CUDA/S11/S12/E1/E3，independent_validation=0。
