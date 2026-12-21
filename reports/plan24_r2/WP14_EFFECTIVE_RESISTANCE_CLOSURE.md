# WP14：下一代二维亚网格粗糙度 / 输水能力闭合关系（离线评估）

## 0. 工作包交付格式（10 项）

1. **状态：** `OFFLINE_CLOSURE_AUDIT_COMPLETE__DIAGNOSTIC_ONLY`（未提交，待人工审查）。
   本轮只做“离线参考 + 数学性质检查”，**未改任何 CUDA 内核/求解器**，**未进正式生产**。
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp14_closure_audit.py conv|props|split`
   （rc=0；conv 用 WP06 的 GPU 二进制跑 4 个 5 m 收敛算例，38 s；props/split 纯离线 <1 s）。
3. **代码与配置：** `scripts/plan24_r2/24r2_wp14_closure_audit.py`（复用 WP06 harness 的 `pattern` /
   `angle_pattern` / `run_case` / `final_metrics` / `wave_metrics`，未改 WP06 文件）；
   `config/experiments/plan24_r2/wp14_closure_matrix.yaml`（预注册）。
4. **正式文件未改证明：** 未改 `models/**`、未改 C0/正式评分、未改 WP06 输出；新结果只在
   `runs/plan24_r2/P24R2-WP14-convergence/`（4 个 5 m 算例）与 3 个报告/Csv。
5. **SHA-256：** `manifests/plan24_r2/wp14_manifest.json`。
6. **测试：** `tests/plan24_r2/test_wp14_closure_audit.py`。
7. **量化结果：** 见 §1–§4；关键：5 m 收敛（Q 相对差 ≤0.03%、h ≤2.18%，但 UNI_LOW 的 t50 差 30% →
   t50 参考只在 PAR/SER/A45 适用）；M2 张量 12/12 性质检查通过（SPD、被动、各向同性→Manning、
   旋转协变、零坡度零通量、湿→0导度→0、连续、面通量对称），M1 在 θ=45° 丢 |T_xy|/T_xx=23.1% → 弃 M1；
   family split: train 14/15 PASS、validation 10/21、holdout 1/8 → 标量闭合泛化失败。
8. **证据等级：** `REPRODUCED`（5 m 收敛的 rc=0/sha）；`DIAGNOSTIC`（WP06 44 行 + 性质检查）；`UNKNOWN`
   （没有实测的粗糙度图、无全流域验证）。
9. **未解决问题：** ①M2 的 K_par/K_perp 取法是从 WP06 的 directional_model 同式（不是拟合）；真实可辨识性仍低；
   ②M3/M4 未做全量求解，只给数学定义与例子；③5 m 收敛只做 4 例，t50 在浅水 UNI_LOW 不收敛；
   ④“动量/摩阻离散”只做只读检查，未改 kernel。
10. **下一步允许性：** 只可继续离线/小域研究；**不得**据此改 CUDA、不得把离线闭合结果说成 E2 改善。

---

## 1. 细网格参考与 10 m 收敛检查（WP14.1）

- 参考：**WP06 的 10 m 细网格**（120×60 @10 m = 1200×600 m；S0=0.002；Q_unit=0.5 m²/s=总 300 m³/s；
  sim 7200 s，saveint 300 s），地形/边界/初始/湿干/n 全固定。**10 m 与 50 m 同外部水力条件**。
- 5 m 收敛（`WP14_FINE_CONVERGENCE.csv`，同配方 dx 5 m：240×120；4 个关键案例）：

| 案例 | Q_10m | Q_5m | ΔQ/Q | h_10m | h_5m | Δh/h | t50_10m | t50_5m | Δt50/t50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| UNI_LOW | 299.924 | 300.004 | 0.03% | 0.5192 | 0.5192 | 0.01% | 1228.4 | 1597.7 | **30.1%** |
| PAR | 299.973 | 299.996 | 0.01% | 0.6888 | 0.6738 | 2.18% | 1633.5 | 1600.7 | 2.01% |
| SER | 299.921 | 299.972 | 0.02% | 0.9220 | 0.9139 | 0.88% | 2054.9 | 2046.0 | 0.43% |
| ANGLE_A45 | 299.967 | 299.993 | 0.01% | 0.7480 | 0.7461 | 0.24% | 1751.9 | 1749.0 | 0.17% |

→ **10 m 可作为 Q / h / 稳态的参考**（ΔQ≤0.03%、Δh≤2.2%）。**t50 参考有适用范围**：
PAR/SER/A45 的 Δt50≤2%，但 UNI_LOW（浅水 0.5 m、稳态均匀流）差 30% —— 该例的 t50 依赖起动瞬态，
**不能用 10 m 的 t50 作为该场景的“真值”**。原始离散 t50（`t50_*_snap_s`，300 s 档位）与插值 t50（`t50_s`）在
WP06 的 44 行结果里**两列并列**（本轮未改）。

## 2. 先检查当前 ACC 的动量与摩阻离散（不能直接照搬连续方程）

`models/lisflood-fp-8.3/source/fp_acc.cpp`（只读；见 `P24R2_WP14_discritisation_audit.json`）：

- `fp_acc.cpp:88`（也见 182）更新式：
  `Q = ( θ·q0 + 0.5(1−θ)(qup+qdown) − g·dt·hflow·Sf ) / ( 1 + g·dt·hflow·fn²·|qvect| / hflow^(10/3) ) · dx`
- `Sf = −(y0−y1)/dx`（水面梯度）；`hflow = max(z0+h0, z1+h1) − max(z0,z1)`（`fp_acc.cpp:66`）；
  `fn = 0.5·(n[p0]+n[p1])`（**面算术平均、标量**，`fp_acc.cpp:58`）；
  `fricSolver2D` 默认 ON（`lisflood.cpp:188`）→ `qvect = sqrt(q0² + qy_avg²)`（`fp_acc.cpp:45`）。
- **含义**：摩阻只通过分母 `fn²·|qvect| / hflow^(10/3)` 进入；`fn` 是一个**标量**、面算术平均；
  蓄水 H 与输水共用同一个 `hflow`（没有蓄水/输水分离）。
  → 若把 M2/M3/M4 上生产机，必须把面导度写成“对面范数”的形式，**不能**把一个连续方程的 D_eff 张量
  直接抄进 kernel。本轮**只**做离线数学性质检查（不改 kernel）。

## 3. 五种闭合形式（WP14.2–14.3）

| 编号 | 闭合 | 定义 | 已有证据 |
|---|---|---|---|
| **M0** | 当前标量 `n_eq`（负/基线对照） | harmonic/rms/arithmetic/n_stage 聚合 n → 标量 Manning | WP06 44 行：PASS 25/44；SER 全败、ANGLE 15–45 败 |
| **M1** | 对角方向 `n_x(h), n_y(h)` | q_x=−(1/n_x(h))h^{5/3}∂η/∂x 等 | WP06_ANGLE_DIRECTIONAL_MODEL：K_xx,K_yy；**θ=45° 丢 |T_xy|/T_xx=23.1%** → 旋转失败 → 不采用 |
| **M2** | 旋转协变 SPD 张量（含非对角） | q=−h^{5/3}T∇η, T=R(θ)diag(K_par,K_perp)R(θ)^T | 性质检查 12/12 通过（下） |
| **M3** | cell-face conveyance porosity / face conductance（蓄水与输水分离） | S=θ_s h dA；face flux=−θ_c h^{5/3}/n·Δη，θ_s≠θ_c | 定义 + `PARTIAL_WET` 场景可用（WP06 部分湿） |
| **M4** | 多通道/多孔隙（并联/串联/局部交换） | 并联 K_eff=ΣK_k；串联 1/K_eff=Σ1/K_k；局部交换项 | 概念上一对一解释 SER / MOSAIC 的失败 |

**M2 的物理约束数值检查（`P24R2_WP14_closure_audit.json`, 19 条全 PASS）**：
SPD（eig 13.55–21.67 >0, θ=0/30/45/90）、被动性（200 个随机 q 的 q^T T q≥0，最小 0.013）、
各向同性→Manning（n_par=n_perp ⇒ T=(1/n0)I，与宽槽 Manning 一致）、旋转协变（R(φ)T(θ)R(φ)^T=T(θ+φ)）、
零坡度→零通量、湿面积→0 ⇒ q∝h^{5/3}→0（h=1e-6 时 q=2.1e-9）、系数随湿状态连续、面导度 0.5(T_i+T_j) 对称共享。
**仅有 M1 被判失败**（θ=45° 对角 vs 非对角差 23.1%）。

## 4. pattern family 划分与评估（WP14.4–14.5）

`WP14_PATTERN_FAMILY_SPLIT.csv`（`family` 列）：

- **train** (7场景)：UNI_LOW, UNI_HIGH, PAR, ROT90, OFFSET, SLOPE_S001, SLOPE_S005 → 15 行，**14 PASS**
- **validation** (9场景)：ANGLE_A00/A15/A30/A60/A75/A90, PARTIAL_WET_Qlow/mid/high → 21 行，**10 PASS**
- **holdout** (3场景)：ANGLE_A45, SER, MOSAIC → 8 行，**1 PASS**（仅 MOSAIC 的 arithmetic 1 条）
- **leakage guard**：train 不含任何 ANGLE_* / PARTIAL_WET_*（同条带结构的角度族整体归 validation，holdout=未见
  过的斜向 45°/串联/棋盘）。

→ **标量闭合在 holdout 几乎全失败（1/8）**：SER 0/6、ANGLE_A45 0/2、MOSAIC 1/2。这说明“同族调参后在
相邻角度/未见结构上并不泛化”——**不能用同一条带相邻角度当训练+测试声称泛化**。
原 **P1–P4 门限保持原样**（`WP06_CRITERIA_EVALUATION.csv` 的 4 个布尔列）；新增指标（Q_rel_err、h_rmse_m、
t50_rel_err、t50_snap_rel_err、steady、mass_closure、rotation_invariance、identifiability、cost）
只作补充、**不替换原门禁**；**t50 原始离散与插值两列同时报告**（`t50_*_snap_s` vs `t50_*_s`）。

## 5. 研究决策（WP14.6）

1. **M1 只在轴对齐场景有效、旋转场景失败 → 不采用 M1。**（θ=45° 非对角 23.1% 被剪）
2. **M2 满足旋转 + 正耗散（12/12 性质）；但 M4 显著更好（能表达 SER / MOSAIC 的串联/棋盘）→ 优先研究 M4。**
3. 局部闭合若不能表达**串联/复杂连通**（SER 0/6、MOSAIC 1/2 的失败正属此类）→ **转为显式 subgrid path/channel
   或局部细网格，而不是继续加 n 参数**。
4. 不同地表方向/湿润状态下的有效关系变化**并不小**（validation 10/21、holdout 1/8）→ 不能“维持标量模型并缩小
   适用场景”就收工。
5. 以上全为离线结论；未改 CUDA、未做生产内核、未改 E2/门禁。
