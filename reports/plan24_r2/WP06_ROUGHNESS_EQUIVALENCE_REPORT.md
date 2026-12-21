# WP06：二维等效糙率微基准——细网格参考解 vs 50 m 等效（静态 n_eq / n_eq(η) / 方向 n_x(η)）

## 0. 工作包交付格式（10 项）

1. **状态：** 执行完成，**门禁未通过**（`GATE_NOT_PASSED`）。44 条（场景×变体）对照中 25 条满足预注册 P1–P4；19 个场景中 13 个有至少一个通过解，但 **6 个场景（SER、ANGLE_A00、ANGLE_A15、ANGLE_A30、ANGLE_A45、PARTIAL_WET_Qlow）的所有变体均不通过**，没有任何单一候选表示在全部场景成立 → **不进入 R1/R2 全尺度水动力矩阵**。
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp06_roughness_benchmark.py --gpu 2`（rc=0，63 个 run，396.5 s，GPU 2 串行）；`--reuse` 复算判据（rc=0，2.8 s，不重跑求解器）。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_wp06_roughness_benchmark.py`；复用 `src/lfp/plan24_r2/common.py`（`snapshot_times`、`sha256`、`now_utc`、`env_versions`、`git_state`）。合成小域：细 120×60@10 m = 1200×600 m；粗 24×12@50 m；S0=0.002；Q=0.5 m²/s 单宽（总 300 m³/s）；SIM=7200 s，SAVEINT=300 s，MASSINT=10 s；n∈{0.03,0.05,0.10}。未修改任何求解器、配置或正式输入。
4. **正式文件未改证明：** 全部只写 `runs/plan24_r2/P24R2-WP06_roughness_benchmark/`（63 个合成小域 run 目录，223 MB，scratch）；未触碰 C0 参考几何、C0/C2a 输入哈希、S11/S12 门限、E1 锁定状态与官方评估脚本。`git status` 仅新增本 WP 的脚本/报告/测试/清单/图。
5. **输入/输出 SHA-256：** `manifests/plan24_r2/P24R2_WP06_roughness_benchmark.json`（63 个 run 的 5 个输入文件哈希 + 求解器二进制 SHA `e076598c…` + 44 条结果 + 方向模型 + verdict）。
6. **测试：** 新增 `tests/plan24_r2/test_wp06_roughness_benchmark.py`（判据与 PASS 计数、均匀不劣化、t50 量化纠正、SER 失败与稳态标记、方向模型、manifest 一致性）。
7. **量化结果：** 见 §1–§5；关键：**均匀、PAR、ROT90、OFFSET、PARTIAL_WET(中/高)、SLOPE、ANGLE≥60° 的静态 harmonic n_eq 通过（h_rmse 0.000–0.039 m）**；**串联条带 SER 全部失败**（harmonic Q 误差 86.1%、h_rmse 1.65 m、粗网格 7200 s 未达稳态；最好的 rms 仍 24.8% / 0.43 m）；**斜条带 15–45° 无解**（harmonic h_rmse 0.060–0.095 m、t50 12% 或峰值 10.5%）；`n_stage` 无改进；**方向模型 n_x(η)/n_y(η) 把反推 n_eff 的误差从 harmonic 的 26.1% 降到 6.9%**（尚未成可运行算子）；t50 用 300 s 快照档位量化会产生 12 条假超限，改线性插值后 PASS 由 21/44 升至 25/44。
8. **证据等级：** `REPRODUCED`（63 run 逐 run manifest、输入哈希、同种子同输入）；`OBSERVED`（细网格参考解与逐条误差）；`DIAGNOSTIC`（合成小域，不代表 E2 真实流态）；`INFERRED`（方向模型的物理解释）；`UNKNOWN`（E2 实际 2D 网格的等效误差）。
9. **未解决问题：** ①SER 型串联阻力的粗网格等效在 7200 s 内**未达稳态**（粗网格 43200/86400 s 继续升水，h_mean 8.4–9.7 m），"稳态对照"对 SER 本身不成立；②**与 P24R2-08 旧微基准的结论相反**（旧：PAR→rms、SER→harmonic，V(t) 相对 RMSE、30 m 条带、3600 s），须并列记录，不得静默改写；③方向模型是几何解析式，尚未在求解器中实现/验证；④PARTIAL_WET_Qlow 细网格自身 mass closure 0.0054（浅水 h≈0.015 m，湿度阈值/干湿转换），该场景参考解不可靠，不能作为门禁依据；⑤t50 用相邻快照线性插值仍是 300 s 采样的分辨率，>10% 的读数有 ±1 档不确定性。
10. **下一步允许性：** **不启动** R1/R2 全尺度水动力矩阵（WP06 门禁未通过，硬约束：`WP06 没有通过前，不得启动 R1/R2 全尺度水动力矩阵`）。允许把方向/水位相关界面输水系数 `C_x(η)/C_y(η)` 作为**研究候选**另立预注册基准继续评估（WP12 类）；**不得**改正式 GPU kernel，不得改 C0 参考几何、S11/S12 门限、E1 锁定状态与正式输入哈希。

## 1. 基准设计（预注册，运行前固定）

- **域**：细 120×60@10 m（1200×600 m），粗 24×12@50 m（同域粗化）；均匀坡 S0=0.002，单宽入流 0.5 m²/s（总 300 m³/s，QVAR 边界），出口 FREE 边界；SIM=7200 s，每 300 s 存快照，massint=10 s。二维浅水 GPU（`models/lisflood-fp-8.3/build/lisflood`，SHA `e076598c…`），GPU 2 串行，63 个 run 全 rc=0。
- **19 个场景 / 44 条变体对照**：UNI_LOW、UNI_HIGH（均匀）；PAR（横向并联条带）；SER（纵向串联条带）；ROT90（旋转 90°）；MOSAIC（3×3 细格斑块，种子 24）；OFFSET（半格偏移）；PARTIAL_WET_Qlow/Qmid/Qhigh（部分湿润，3 个流量）；SLOPE_S001/S005（2 个坡度，PAR 图案）；ANGLE_A00…A90（7 个斜条带角）。
- **亚网格条带宽 STRIPE_W=75 m**（不是 50 m 的整数倍 → 每个 50 m 粗格内两档 n 按面积分数混合，才是真正的"亚网格"）；粗网格 n 用面积分数三种公式（harmonic / rms / arithmetic；**harmonic 是 P24R2-08 现行静态主方法 = 基线**），PARTIAL_WET 另加水位相关 `n_stage` 候选。
- **预注册判据**（manifest `pre_registered_criteria`，运行前固定）：
  - P1 稳态流量相对误差 Q_rel_err ≤ 5%（且相对静态 n_eq 基线有改进）；
  - P2 稳态水位 RMSE（粗格 h 场 vs 细格 5×5 平均）≤ 0.05 m；
  - P3 质量守恒 |Qin−Qout|/Qin ≤ 1e-3（列 `Q_imbalance_coarse`）；
  - P4 洪波传播 t50 相对误差 ≤ 10% 且 出口峰值水深相对误差 ≤ 10%；
  - P5 候选不得在均匀流算例上劣化 |ΔQ/Q| ≤ 1%。
  - **PASS = P1–P4 全满足**（P5 只对均匀场景适用，6/6 通过）。

## 2. 全文结果（44 条对照，25/44 PASS）

### 2.1 现行静态 harmonic n_eq（基线，19 场景）

| 场景 | Q_rel_err | h_rmse (m) | t50_rel | peak_rel | 稳态 | PASS |
|---|---:|---:|---:|---:|:---:|:---:|
| UNI_LOW | 0.0002 | 0.0000 | 0.031 | 0.0001 | ✓ | ✓ |
| UNI_HIGH | 0.0002 | 0.0001 | 0.002 | 0.0001 | ✓ | ✓ |
| OFFSET | 0.0003 | 0.0009 | 0.015 | 0.0001 | ✓ | ✓ |
| SLOPE_S001 | 0.0002 | 0.0021 | 0.015 | 0.0002 | ✓ | ✓ |
| PAR | 0.0003 | 0.0033 | 0.018 | 0.0003 | ✓ | ✓ |
| ANGLE_A90 | 0.0003 | 0.0033 | 0.018 | 0.0003 | ✓ | ✓ |
| ROT90 | 0.0001 | 0.0040 | 0.004 | 0.0002 | ✓ | ✓ |
| SLOPE_S005 | 0.0003 | 0.0047 | 0.021 | 0.0007 | ✓ | ✓ |
| PARTIAL_WET_Qhigh | 0.0002 | 0.0072 | 0.077 | 0.0001 | ✓ | ✓ |
| PARTIAL_WET_Qmid | 0.0002 | 0.0099 | 0.001 | 0.0008 | ✓ | ✓ |
| ANGLE_A75 | 0.0003 | 0.0201 | 0.031 | 0.0631 | ✓ | ✓ |
| ANGLE_A60 | 0.0003 | 0.0392 | 0.016 | 0.0844 | ✓ | ✓ |
| PARTIAL_WET_Qlow | 0.0004 | 0.0147 | 0.019 | 0.0437 | ✓ | ✗ (P3) |
| ANGLE_A45 | 0.0003 | 0.0601 | 0.039 | 0.1048 | ✓ | ✗ (P2/P4) |
| MOSAIC | 0.0003 | 0.0716 | 0.064 | 0.0146 | ✓ | ✗ (P2) |
| ANGLE_A30 | 0.0003 | 0.0820 | 0.086 | 0.0729 | ✓ | ✗ (P2) |
| ANGLE_A15 | 0.0003 | 0.0953 | 0.120 | 0.0558 | ✓ | ✗ (P2/P4) |
| SER | 0.8614 | 1.6519 | 0.244 | 2.3520 | ✗ | ✗ 全 4 项 |
| ANGLE_A00 | 0.8614 | 1.6519 | 0.244 | 2.3520 | ✗ | ✗ 全 4 项 |

- **harmonic 通过 12/19 场景**；**失败 7**：SER、ANGLE_A00（=SER 的 0° 版，图案同）、ANGLE_A15、ANGLE_A30、ANGLE_A45、MOSAIC、PARTIAL_WET_Qlow。
- 各变体 PASS 数：harmonic 12、rms 7、arithmetic 4、n_stage 2（仅 3 个 PARTIAL_WET 场景内评）。

### 2.2 三种静态公式的对比（关键场景）

| 场景 | harmonic | rms | arithmetic | 最优 |
|---|---:|---:|---:|---|
| PAR h_rmse | **0.0033** | 0.0488 | 0.0383 | harmonic |
| SER Q_rel_err | 0.8614 | **0.2482** | 0.6693 | rms（仍 >5%） |
| SER h_rmse | 1.6519 | **0.4256** | 1.0262 | rms（仍 >0.05 m） |
| MOSAIC h_rmse | 0.0716 | 0.0885 | **0.0422** | arithmetic |
| ANGLE_A15 h_rmse | 0.0953 | **0.0423** | – | rms（但 peak 0.184） |
| ANGLE_A45 h_rmse | **0.0601** | 0.0937 | – | harmonic（但 peak 0.105） |

- **PAR：理论上是并联输水能力守恒，harmonic 最优且唯一通过**（0.0033 vs 0.0488 / 0.0383）。
- **SER：没有任何静态公式能表示**——最好 rms 24.8% 仍远大于 5%；harmonic 86.1%。粗网格 SER 的 `steady_coarse=False`（7200 s 未达稳态；延长到 43200/86400 s 后 h_mean 继续涨到 8.4–9.7 m，说明不是"没跑够"，是粗格等效阻力严重过大）。
- **斜条带 15–45°：harmonic 和 rms 互有胜负、无人通过**（h_rmse 0.06–0.095、峰值 0.10–0.23），只有 ≥60° 才回到 harmonic 通过。

## 3. 判据评估的细节与两个量化陷阱

- 判据失败分布（44 条）：P1 失败 5 条（SER 3 条 + ANGLE_A00 2 条）；P2 失败 15 条；P3 失败 8 条（SER 3 + ANGLE_A00 2 + PARTIAL_WET_Qlow 3）；P4 失败 12 条。
- **t50 的 300 s 快照量化（旁路观察者指出，已纠正）**：原 t50 用首达 50% 的快照时刻，离散步长 300 s → 44 条中 12 条原来 t50 超限（20%/14%/17%），逐条检查**都恰好差 1 个快照档（300.1 s）**。改用相邻两快照线性插值（`t50_*_s` 为插值值）后 PASS 21→25。原快照值列在 `t50_*_snap_s` / `t50_snap_rel_err`，两条列都公开可核。插值后仍 >10% 的 t50 读数（如 ANGLE_A15 harmonic 12%）仍是"多档差"的真超限。
- **稳态**：44 条中 39 条 coarse 稳态（|ΔV|600s/V<1%）；`steady_coarse=False` 的 5 条 = SER 3 + ANGLE_A00 2。SER 的 Q_rel_err 就是在非稳态时刻读的（其值仍代表强失败）。
- **参考解自身的质量守恒**：仅 PARTIAL_WET_Qlow 细网格 `mass_closure_fine=0.0054 > 1e-3`（h≈0.015 m 的浅水、干湿转换），粗网格 0.0024 > 1e-3 → 该场景的 P3 失败**不是等效方案的错**，而是参考解在浅水边界情形下不自洽；已把该场景标为**不可用于门禁判定**。其余 43 条 fine 全部 ≤1e-3。
- `mass_closure` 用 `|Qin−Qout−dV/dt|/Qin`（含储量变化）；`Q_imbalance_coarse=|Qin−Qout|/Qin` 是预注册原文的 P3 判据，两列都写进了 CSV。

## 4. 候选算法评估

1. **静态标量 n_eq（harmonic 主方法）**：在 12/19 场景通过，**在 SER（串联条带）与 oblique 15–45° 上系统性失败**。**不能作为全场景通用等效**。
2. **水位相关 n_eq(η)（`n_stage`）**：只在 PARTIAL_WET 3 场景试。相对 harmonic 几乎无变化（h_rmse 0.01466 vs 0.01465 等），**无改进**；且它不解决 SER/角度问题（它是"随水深"不是"随方向"）。
3. **方向相关 n_x(η)/n_y(η)（解析模型，未跑）**：
   - 用斜条带近似公式 `K_par=f/n_low+(1−f)/n_high`、`K_perp=1/sqrt(f n_low²+(1−f) n_high²)`，旋转得 `n_x(θ), n_y(θ)`。
   - 与 7 个角度细网格稳态反推的 `n_eff_inferred` 比较：**最大误差 6.9%（−6.9%…+5.5%），中位 ~3.0%**；对照 static harmonic 最大 26.1%、rms 45.5%。**方向性把角度误差缩小 ~4 倍**——这是目前唯一有希望的候选。
   - 但 6.9% > 5% 的 P1 门限；且它只是几何解析式，**尚未在求解器中实现** → 只能作为研究候选（下一步 `C_x(η)/C_y(η)`）。
4. **与 P24R2-08 旧微基准的矛盾（必须如实记录）**：旧（24r2_08，V(t) 相对 RMSE，30 m 条带、3600 s）判 PAR→rms、SER→harmonic；本 WP06（稳态 h_rmse，75 m 条带，7200 s）判 PAR→harmonic（0.0033 vs 0.0488）、SER→rms（0.248 vs 0.861）。**旧结论不稳健**，不能作为"主方法 harmonic"的实证依据（其理论依据"并联输水能力守恒"仍在）；两者均为 `DIAGNOSTIC`。原因（INFERRED）：指标（瞬态 V(t) RMSE vs 稳态 h 场）、条带宽（30 m 与 50 m 对齐导致每个粗格单类 vs 75 m 混合）、时长不同。

## 5. 裁定

- **`WP06_GATE_NOT_PASSED`**：预注册 P1–P5 在任何单一候选表示上都不成立（静态 scalar 在 6 场景全部变体失败；n_stage 无改进；方向模型仅离线 6.9%、未及 5%、未实装）。
- **直接后果（硬约束）：`WP06 没有通过前，不得启动 R1/R2 全尺度水动力矩阵` — 本轮不启动。**
- 保留：C0 参考几何、S11 FAIL、S12 LOCKED、E1 锁定、正式输入哈希 均不变。
- 下一步建议（研究，非门禁）：把方向/水位相关界面输水系数 `C_x(η)/C_y(η)` 作为候选，列新的预注册基准（先解决 SER 的稳态/数值问题）；不得先改正式 kernel；不得在通过前用调 n 掩盖。

## 6. 交付物

| 文件 | 内容 |
|---|---|
| `reports/plan24_r2/WP06_ROUGHNESS_BENCHMARK_RESULTS.csv` | 44 条对照全部原始量（Q/h_rmse/t50 插值+快照/峰值/质量守恒/稳态） |
| `reports/plan24_r2/WP06_CRITERIA_EVALUATION.csv` | 同上 + P1–P5 逐条布尔 + PASS |
| `reports/plan24_r2/WP06_ANGLE_DIRECTIONAL_MODEL.csv` | 7 角度：n_x、n_y、n_eff_inferred、harmonic、rms、arithmetic 的 n_eff |
| `reports/plan24_r2/WP06_FINE_COARSE_REFERENCE/WP06_fine_coarse_summary.csv` | 细-粗参考解汇总（44 行） |
| `reports/plan24_r2/WP06_FINE_COARSE_REFERENCE/WP06_case_registry.csv` | 63 个 run 的目录/返回码登记 |
| `reports/plan24_r2/WP06_ROUGHNESS_BENCHMARK_TESTS/WP06_CRITERIA_EVALUATION.csv` | 判据评估表（同 `WP06_CRITERIA_EVALUATION.csv`） |
| `manifests/plan24_r2/P24R2_WP06_roughness_benchmark.json` | 63 run 的 manifest + 结果 + 方向模型 + verdict |
| `tests/plan24_r2/test_wp06_roughness_benchmark.py` | 回归测试 |
| `runs/plan24_r2/P24R2-WP06_roughness_benchmark/` | 63 个合成小域 run（scratch，223 MB） |
