# WP10：WP06 失败归因与二维有效阻力研究设计审计（只读）

## 0. 交付格式（10 项）

1. **状态：** `READONLY_AUDIT_COMPLETE`，**WP06 仍为 `GATE_NOT_PASSED`（未改判 PASS）**。19 场景中 13 场景有候选通过（原 P1–P4，25/44 行），6 场景无通过：`SER`、`ANGLE_A00`、`ANGLE_A15`、`ANGLE_A30`、`ANGLE_A45`、`PARTIAL_WET_Qlow`。本次只读复核，不运行求解器、不新增 GPU 算例、不改 CUDA/门限/正式输入。
2. **执行命令与退出码：** `PYTHONPATH=src .venv/bin/python scripts/plan24_r2/24r2_wp10_wp11_wp15_readonly_audit.py`（rc=0；只读；输出 CSV/JSON/YAML）。13 个初始目标交付中，本 WP 另生成 `WP10_SCENARIO_STATUS.csv`、`WP10_T50_RAW_INTERP_AUDIT.csv` 和 `config/experiments/plan24_r2/wp10_closure_study.yaml`。
3. **代码与配置：** 新增审计脚本（WP10/WP11/WP15 共用一个只读入口）；本 WP 设计文件 `config/experiments/plan24_r2/wp10_closure_study.yaml`。未改任何求解器、配置或旧报告。
4. **正式文件未改证明：** 只读 `runs/plan24_r2/P24R2-WP06_roughness_benchmark/` 全部 63 个 run、`reports/plan24_r2/WP06_*`、`reports/plan24_r2/WP06_FINE_COARSE_REFERENCE/`、`manifests/plan24_r2/P24R2_WP06_roughness_benchmark.json`。没有写回 WP06 报告/CSV，没有改动 C0、S11/S12/E1 门限。
5. **输入/输出 SHA-256：** 见 `manifests/plan24_r2/wp10_manifest.json`（输入清单：WP06 原始 CSV、manifest、63 个 run 的关键输入/输出；输出清单：本报告、两个 CSV、closure study YAML）。
6. **测试：** 新增 `tests/plan24_r2/test_wp10_wp11_wp15_readonly_audit.py`；覆盖原 P1–P4/25 行 PASS 保留、19 场景状态分类、t50_raw/t50_interp 两列、7 个 raw→interp 翻转、SER/A00 粗网格未收敛、不得写 `NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE`、方向模型误差口径和 P1/P5 审计标记。
7. **量化结果：** 原 P1–P4 PASS = **25/44**；原 t50_raw 超限 12 行、t50_interp 超限 5 行；interp 相对 raw 新增 PASS 4 行（另有 3 行仅 t50 通过但其余判据仍失败，合计 7 个 raw-fail→interp-pass 翻转）。六个失败场景的主状态见 §2。SER/A00 粗网格在 7200 s 未稳态；已有 43,200/86,400 s 长跑仍升水/不闭合，故**不能**作稳态对照。方向模型 `n_x` 最大误差 6.87%，`n_y` 最大 53.64%，仅 7 个角度、解析式、无独立 holdout，不能据此宣称方向闭合已验证。
8. **证据等级：** `OBSERVED`（63 个 run 文件、t50 两列、稳态布尔、closure）；`REPRODUCED`（从原 CSV/run log 重算计数、状态、原始 t50 差）；`INFERRED`（粗网格长跑诊断的收敛趋势归类）；`UNKNOWN`（完整正值 n 响应曲线、未运行的标量候选、独立图案 holdout）。
9. **未解决问题：** 六个失败场景均**未完成**“完整正值 n 范围 Q(n)/H(n) 响应曲线”；`ANGLE_A15/A30/A45` 只知已试 harmonic/rms 失败，**不能**写成 `NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE`；`SER/A00` 为粗网格未收敛，**不能**写成“等效阻力过大已证明”或“模型闭合形式不足”；`PARTIAL_WET_Qlow` 参考解自身 closure/浅水问题，`INVALID_COMPARISON`。
10. **下一步允许性：** 只提交报告、CSV、YAML、manifest 和 tests，**停止等待人工审查**；未启动 WP12、WP13、WP14、R1/R2，未改 CUDA；不把 WP06 改判 PASS。

## 1. 证据链复核（63 个 run → 44 条对照 → 19 场景）

- 63 个合成微基准 run：19 场景 ×（1 个 10 m fine + 粗网格候选数）；每个 run 均有 5 个输入文件、`run_manifest.json`、`res.mass`、`run.log` 和 25 个快照（7200 s/300 s），全部 return code=0。原始 5 个输入文件逐 run SHA-256 与 run manifest 一致，fine/coarse 对的边界条件与 run.par 字节一致（除网格/糙率外无额外差异）。这些来自 WP06 的 63 个既有 run，本 WP 未重跑。
- 粗/细外部水力条件：同一 QVAR 入流/出口、同一坡降 S0=0.002、同一 1200×600 m 域；粗化只改变网格（10→50 m）和等效 n。`ROT90` 的两个变体使用 y 向流/边界；其余为 x 向流。
- 参考解：fine 的稳态判据为最后 600 s 的 `|ΔV|/V_end < 0.01`；粗网格同判据。**SER/A00 粗网格 `steady_coarse=False`**（dV_rel 0.087/0.047/0.091），不能作为稳态等效。其他失败场景 fine/coarse 均 `steady=True`（除按原判据的布尔值）。
- 质量/断面通量：原 CSV 的 `mass_closure_fine/coarse` 与 `Q_imbalance_coarse` 保留原值；`PARTIAL_WET_Qlow` fine closure=0.005356（>1e-3），粗网格 closure=0.002394–0.002499；因此该场景优先是参考解/比较有效性问题，不是标量候选失败。
- t50：原列 `t50_*_snap_s` 是首达 50% 的快照档位（300 s 快照），`t50_*_s` 是相邻快照线性插值。两者均完整保留在新 CSV，未用 interp 覆盖 raw。
- 原始 P1–P4：按 WP06 原代码，`PASS = P1 & P2 & P3 & P4`。**P5 仅对 `UNI_*` 计算，且未进入 `PASS`；P1 中的“优于静态 n_eq 基线”没有实现**。这是本 WP 的审计发现，不能静默修补；WP06 的历史 25/44 PASS 和 `GATE_NOT_PASSED` 保持原样。

## 2. 19 场景主状态（`WP10_SCENARIO_STATUS.csv`）

状态枚举来自路线图 WP10.1；`PASS_SCALAR` 仅表示原 P1–P4 至少一个候选通过，**不表示 WP06 门禁 PASS**。主状态按本次复核重新归类，不覆盖 WP06 原 verdict。

| 场景 | 原 PASS/变体 | 主状态 | 次状态/依据 |
|---|---:|---|---|
| SER | 0/3 | **NO_CONVERGENCE_COARSE** | 粗网格 7200 s 未稳态（dV_rel 0.047–0.091）；长跑 43.2k/86.4k s 后 V 仍增、Qout 仍向 300 m³/s 靠近但未闭合，不能判稳态 |
| ANGLE_A00 | 0/2 | **NO_CONVERGENCE_COARSE** | 旋转 0° 与 SER 同物理图案；粗网格未稳态；不是“标量 n 不存在” |
| ANGLE_A15 | 0/2 | **FAIL_SCALAR_ERROR** | fine/coarse 稳态；harmonic 失败 P2+P4，rms 通过 P2 但失败 P4（peak 0.184）；无完整 n 响应曲线 |
| ANGLE_A30 | 0/2 | **FAIL_SCALAR_ERROR** | fine/coarse 稳态；harmonic 仅失败 P2（t50/peak 通过），rms 失败 P2+P4；无完整 n 响应曲线 |
| ANGLE_A45 | 0/2 | **FAIL_SCALAR_ERROR** | fine/coarse 稳态；harmonic 失败 P2+P4（peak 0.105），rms 失败 P2+P4；无完整 n 响应曲线 |
| PARTIAL_WET_Qlow | 0/3 | **INVALID_COMPARISON** | fine closure=0.005356>1e-3，浅水参考解；三变体仅 P3 失败；不能得出标量失败结论 |
| 其余 13 场景 | 有通过 | **PASS_SCALAR**（原 P1–P4） | 保留原 25 行 PASS；不是新门禁通过，P5/静态基线改进未实现 |

> **明确更正（旁路观察者意见）：** WP06 报告/决策日志中“SER 长跑到 43,200/86,400 s 仍升水 → 不是没跑够，是等效阻力过大/无静态公式”这一推断**不支持**。长跑只证明当前粗网格仍未稳态（时间越长、体积越升、closure 仍 0.011–0.025、dVrel600 仅 0.0019/0.0021），**不能证明**模型形式不足或数学上不存在某个正值 n。本 WP 将 `SER`、`ANGLE_A00` 归为 `NO_CONVERGENCE_COARSE`；只把长跑视为收敛诊断，不把非稳态当作不存在证据。已有 43,200/86,400 s 结果未被写成新的稳态参考。

### 2.1 六个重点场景的数值证据

- **SER**（3 个候选）：Q_rel=`0.861438/0.248243/0.669301`；h_rmse=`1.651911/0.425564/1.026245 m`；t50_interp_rel=`0.244247/0.057923/0.180933`；peak_rel=`2.351994/0.858696/1.669614`；fine steady=True，coarse steady=False；coarse closure=`0.001106/0.018306/0.014121`。harmonic/rms/arithmetic 都未通过；当前不能区分“未收敛”与“候选不足”。
- **ANGLE_A00**：与 SER 的数值完全相同（0° 旋转即同一图案）；coarse 未稳态，故与 SER 同归 `NO_CONVERGENCE_COARSE`。
- **ANGLE_A15**：harmonic Q_rel=0.000271、h=0.095316 m、t50=0.120001、peak=0.055767；rms Q_rel=0.000293、h=0.042276 m、t50=0.007150、peak=0.184000；两候选 fine/coarse 稳态、closure≤0.000385；harmonic 失败 P2/P4（h、t50、peak），rms 的 h 与 t50 达标但 peak 失败（P4）。完整 Q(n)/H(n) 曲线尚未跑。
- **ANGLE_A30**：harmonic h=0.081963、t50=0.086049、peak=0.072927；rms h=0.070275、t50=0.030054、peak=0.178206；两候选稳态；harmonic 仅 P2 失败（t50 0.086、peak 0.073 均过），rms 失败 P2/P4（peak 0.178）。
- **ANGLE_A45**：harmonic h=0.060090、t50=0.038739、peak=0.104812；rms h=0.093703、t50=0.080507、peak=0.227684；两候选稳态；harmonic 仅 P2 失败（t50 0.086、peak 0.073 均过），rms 失败 P2/P4（peak 0.178）。
- **PARTIAL_WET_Qlow**：Q_in=120 m³/s；三个候选 Q_rel≈0.0004、h_rmse≈0.0147 m、t50≈0.019 h、peak_rel≈0.043；fine closure=0.005356（失败），coarse closure=0.002394–0.002499；预测末态湿单元 7200/7200，但平均水深仅 0.3165 m、最小湿深约 0.1036 m，流量小、浅水/干湿转换敏感，参考解不能作为“标量不存在”依据。full positive n curve 未建立。

**判据边界：** 本 WP 没有把上述 6 场景改写成 `NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE`。要作该判断，必须同时满足路线图 §1.3：fine/coarse 都稳态或瞬态可比、正值 n 搜索充分、数值误差足够小；目前至少一项不满足。

## 3. t50_raw / t50_interp 审计（`WP10_T50_RAW_INTERP_AUDIT.csv`）

- 原 PASS 25/44；若完全用 raw 快照值（保留原 P1–P4）则 PASS 21/44。改 interp 后新增 PASS 4 行（UNI_LOW harmonic/rms/arithmetic、MOSAIC arithmetic），另有 3 行只让 t50 达标但 P2/P4 仍失败（ANGLE_A30 harmonic、ANGLE_A45 rms、ANGLE_A60 rms） → **raw-fail→interp-pass 共 7 行**。没有反向翻转。
- raw t50 超限 12 行、interp t50 超限 5 行。12 个 raw 超限并非都“恰好等于 300.1 s”：fine/coarse 的 raw t50 绝对差从 300.093 到 300.132 s，是否超限还取决于分母；7 个翻转的原始相对误差为 0.142909–0.200049，插值后为 0.030669–0.092135。应把 **原始量化误差与相对百分比判据**分开看。
- 300 s 量化不能作为唯一解释：raw t50 差恰好落在相邻快照档位是观测事实；但 interp 后 ANGLE_A15 harmonic 仍为 12.0%、SER harmonic 24.4% 等，属于“多档/真实超限”。模型快照间隔实际为 299.987 s（run.log），与名义 300 s 有微小差异，也应保留。
- 结论：保留 `t50_raw` 和 `t50_interp` 两套列；原 WP06 PASS 用 interp，本 WP 不改 PASS/门禁。未来实验必须在预注册中同时报告两套，不得只报 interp。

## 4. 方向模型 `n_x(η)/n_y(η)` 复核

- 误差口径：`WP06_ANGLE_DIRECTIONAL_MODEL.csv` 以 fine 网格稳态反推 `n_eff_inferred` 为参考，`n_x`/`n_y` 是解析张量旋转后的对角线，比较的是 7 个角度的平均误差。样本仅 7 个角度（0°–90°，15° 步长），且这些角度正是 WP06 的同一批斜条带算例，**不是独立 holdout**。
- 结果：`n_x` 最大误差 6.872% 出现在 15°（相对 `n_eff_inferred`），`n_y` 最大 53.636%（90°）；作为对照，harmonic 最大 26.062%，rms 最大 45.503%，arithmetic 最大 40.128%。`n_x` 之所以接近 `n_eff`，是因为流向沿 x、`n_eff` 本来就主要约束流向；`n_y` 没有同口径的独立观测。
- A00/A15/A30/A45 的改善不一致：harmonic 误差分别为 −22.48%、−15.37%、−7.23%、+2.59%；`n_x` 在 15° 仍 6.87% 且 A15–A45 的静态候选仍失败 P2/P4。只有 6.9% 一个汇总数字**不足以**决定实现方向。
- 旋转一致性：7 个角度只检验了网格轴 0–90° 的解析映射；没有将同一物理图案在任意角度/不同网格上做旋转协变测试，也没有独立图案（未训练条带/斑块）验证。因此不能宣称方向模型已保持物理旋转一致性，更不能把它当成已验证的 2-D 闭合。
- 当前状态：仅离线候选，未在求解器中实现；WP07 后未开展独立 holdout；不能据此启动 WP14 或实现张量摩阻。

## 5. 机制归因（证据强度分层）

| 归因 | 证据 | 当前裁定 |
|---|---|---|
| 粗网格数值未收敛 | SER/A00 7200 s 未稳态；43.2k/86.4k s 仍升水、closure 0.011–0.025 | 对 SER/A00 **成立**；不得泛化到所有场景 |
| 参考解失效 | PARTIAL_WET_Qlow fine closure 0.005356、浅水 | 对该场景 **成立**；不能用于判断标量不存在 |
| 参数搜索不足 | 六场景均没有完整正值 n 曲线；A15/A30/A45 仅 harmonic/rms；SER 只有 3 个候选 | **全部六场景均未完成**；不得写成搜索充分 |
| 模型闭合形式不足 | 没有独立 holdout、没有完整响应曲线、没有稳态等价；方向模型只有 7 角度解析检验 | **UNKNOWN/未证明**；不得把未收敛或未搜索写成“模型形式不足” |
| 标量不存在 | 需要稳态 + 充分搜索 + 小数值误差三项同时满足 | **未达到**；不写 `NO_FEASIBLE_SCALAR_IN_DECLARED_RANGE` |
| P1–P4 口径 | 原代码无视 P5、无静态基线改进；P1 文本与实现不一致 | **口径缺口已确认**；保留原 25/44，不改判 PASS |

## 6. 下一步闭合研究设计（只预注册，未执行）

`config/experiments/plan24_r2/wp10_closure_study.yaml` 已写入，但 `status=DRAFT_PREREGISTRATION_ONLY__NO_RUNS_EXECUTED`。设计要点：

1. **正值 n 全网格**：预注册 `n∈[0.020,0.150]` 的完整 17 点网格，逐点输出 Q(n)、H(x,y,n)、t50(n)、peak(n)、closure(n)；不只比较少数候选。先经人工审查再决定是否补点，严禁无界扫描。
2. **收敛/稳态契约**：最后 600 s |ΔV|/V<0.01，Q 不平衡≤1e-3，两个窗口检查；fine/coarse 必须用同一契约；若参考只能瞬态，必须按同物理时刻比较。长跑沿用 WP06 原型只作诊断，不能作为稳态依据。
3. **参考解有效性**：fine 稳态、closure、最小 wet 深度/连通性、出口非干/噪声主导；PARTIAL_WET_Qlow 必须先把参考解问题解决，当前标记无效。
4. **t50 契约**：raw 与 interp 双轨；记录 300 s 档位带；未来 PASS 必须同时报告两套，不能只取 interp。
5. **判据 P1–P5**：P1 必须计算静态 n_eq 基线改进；P5 纳入总判定；聚合层必须检验“单一候选表示在所有 19 场景”而不是逐场景 any-pass 的并集。原 WP06 的 25/44 和 `GATE_NOT_PASSED` 不改。
6. **候选与 holdout**：静态 n_eq、n_x/n_y 解析候选、未来张量（本轮不实施）；在未见条带/斑块/宽度/角度/坡度的独立 fold 上评价；先证明旋转一致性和网格轴拟合 vs 地形主方向，不凭 6.9% 决定实现。
7. **停止门禁**：WP10 人工审查前不跑 GPU；不改 CUDA；不启动 WP12/13/14/R1/R2；不把 WP06 改判 PASS。

## 7. 结论与停止点

- **WP06 失败并非已经归因到单一原因。** SER/A00 是粗网格未收敛；A15/A30/A45 是已试标量候选失败但搜索不足；PARTIAL_WET_Qlow 是参考解/比较无效；三者的“参数不足”“形式不足”“标量不存在”都不能混写。其余 13 场景只是原 P1–P4 有候选通过，不能据此宣布门禁通过。
- WP06 原报告、CSV、manifest、63 run 全部保留；本 WP 只新增审计产物；没有修改 C0、正式输入哈希、S11/S12/E1 门禁或 CUDA。
- **停止等待人工审查。** 未运行全尺度 GPU、未改求解器/配置、未启动第 2/3 批工作包。
