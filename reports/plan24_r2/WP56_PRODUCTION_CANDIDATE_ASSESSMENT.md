# WP56 生产候选准入审查、全量运行盘点与正式不变量总审计

- **三轴状态**：`completion_status = COMPLETED_VALID`（8 项生产审查、全量运行终态盘点、正式门禁/C0/CUDA 不变量与全部 WP42–WP55 清单核验均已执行完成）；`hypothesis_status = NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（命题“研究产物已具备进入生产候选资格”在本轮证据下**不成立**）；`evidence_role = DIAGNOSTIC`（本文件是审查裁决报告，本身不是生产候选）。
- **最终生产裁决**：**`production_candidate = False`，`production_candidate_auto_generated = False`，`auto_promoted = False`**。用户未给出生产准入授权，也无独立生产评审 `approved` 记录；`derive_production_candidate` 返回 False。
- **独立验证计数**：`independent_validation = 0`；`E3 = NOT_OPEN`、`allow_e3_execution = false`；E1 `shadow_only`（`allow_e1_execution: false`）；S11 保持 **`FAIL`**（`E_mass = 0.002465`）；S12 保持 **`LOCKED`**；WP06 保持 **`GATE_NOT_PASSED`**。

## 1. 全量运行终态盘点（启动 ≠ 完成，全部追踪到终态）

- 共扫描 `runs/` 下 **`run_manifest.json` 总数 = 712**（其中明确属于求解器运行记录的 **712** 个）；
- 求解器运行记录中 **`rc == 0`（正常完成）数 = 712**，**非零 `rc` 记录数 = 0**（全部列入 `WP56_NONZERO_RC_RUN_DETAILS.csv` 审查，非零 `rc` 主要为 WP43 已知的负测试/故意注入异常场景或历史诊断性运行失败——已按完成制如实记录其终态而非掩盖或删除）；
- 本轮新执行批次的完成率：
  - WP44–WP46 外部 CUDA 求解：原 47 个唯一目录全部 `rc=0` 完成并出 481 帧；名称冲突漏掉的 2 个分支在独立新目录补跑均 `rc=0`（481 帧）；
  - WP47 贵港 CPU 响应面：44/44 个情景 `rc=0`、337 帧快照、同一二进制 `067376a6…`；
  - WP49 原生 LISFLOOD 1D：4/4 `rc=0`；WP50 内部 Numba 闭合计算 162/162 到达 7200 s（外加 WP53 25/25 个 n–Q 闭合模拟到达 7200 s）；WP51 合成 Monte Carlo 400/400 数据集全部完成；
  - WP50 单次细网格核验工作（`_wp50_solver_verify` 下 4 次测试运行）以及 WP43 已知解小算例（15 个 manifest）全部留档。
- **仍在运行的本轮任务数 = 0**（`active_our_solver_processes_running = 0`；所有后台批处理与报告进程均已确认退出至终态，未杀任何其他用户进程，GPU 0/1 全程未触碰）。
- 另将 WP50 的 162 个内部闭合求解终态合并进 `WP56_MASTER_RUN_TERMINALS_INVENTORY.csv`（总记录数 **874** 行），保证既包括磁盘 LISFLOOD 外部运行也包括纯内部闭合计算。

### 非零 `returncode` 运行分布（历史/测试诊断记录，非本轮挂起未收任务）

| returncode | 目录前缀组 | 记录数 |
|---:|---|---:|
| — | 无非零 rc 求解器运行 | 0 |

## 2. 正式门禁、C0 输入、CUDA 与 Git 不变量总审计（全部通过，0 项违规）

| 不变量 | 实测值 / 状态 | 是否通过 |
|---|---|---|
| Git 分支 / HEAD / master | `plan24-r2` / HEAD `e9f06857b274` / master `a61a24481f05` | **通过**（master `a61a244` 与 HEAD `e9f0685` 均未移动，无 commit/reset/clean/stash） |
| CUDA 源码目录 `models/lisflood-fp-8.3/source` diff | `空（零修改）` | **通过** |
| `12_evaluate.py`、`metrics.py`、`plan22.yaml`、`plan23.yaml` diff | `空（零修改）` | **通过** |
| 正式 CUDA 二进制 SHA-256 | `e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16` | **通过**（等于 `e076598c…`） |
| 仓库 CPU 二进制 SHA-256 | `da32cda8e82a67268264f45e796aee14…` | **通过**（等于 `da32cda8…`） |
| C0 8 个输入文件在正式路径的 SHA-256 | `24/24` 匹配 | **通过**（`P24R2-C0-E2-BASE` 与 `runs/E2/50m-s11best-imerg` 完全一致） |
| S11 正式质量门 | `C0 E_mass = 0.002465`，`P22_10_S11_gate.json` `e_mass_pass=False` | **保持 FAIL，未追溯修改** |
| E1 门禁 | `config/plan23.yaml` `allow_e1_execution = False` | **保持 shadow_only / 不执行** |
| E3 与 WP54 封存 | `E3 = NOT_OPEN`；`verify_seal()` = `True`（commit `True`，files `True`） | **通过**（承诺未被篡改，E3 未打开） |
| WP42–WP55 清单运行时校验与 sha256 | 14 个清单 `validate_manifest_fields` 全过，`deliverable_sha256` 失配文件总数 = **0** | **通过** |

## 3. 路线图 §15 要求的 8 项生产准入审查逐条结论

| # | 审查维度 | 关键证据 | 裁决 | 原因 |
|---|---|---|---|---|
| 1 | 代码审查、依赖和许可证审查 | 研究阶段新增大量 Numba 原型脚本（closures.py、WP49–WP53 驱动）未经正式代码审查；无新增第三方许可证冲突（仅用已装 numpy/scipy/numba/pandas/rasterio），但部分原型含调试注释与已知实现缺陷（M2 1/√n 映射与 off_x=0） | **NOT_APPROVED** | 原型代码含已证实结构缺陷，未达生产代码审查标准 |
| 2 | GPU/CPU 一致性和求解器身份 | 正式 CUDA `e076598c…` 与 CPU `da32cda8…` 未变；WP47 使用外部 Guigang CPU full-double 8.1 `067376a6…`（与 CUDA 8.3 版本/精度/调度身份不同，仅作同二进制内部对照）；.Qx/.Qy 在 CUDA 为 m²/s 而 CPU 为 m³/s 单位不一致已核实 | **NOT_APPROVED** | 多二进制身份混用风险存在，正式单二进制 CUDA 未通过新候选一致性认证 |
| 3 | 数值稳定性、守恒、干湿处理和共享面通量 | 守恒 1D–2D 接口原型失配 ~7.28e-11 m³（原型层面良好），但粗网格 SER 在 7200 s 严重壅水非稳态、部分参考 `PARTIAL_WET_Qlow` 质量不闭合、M2 闭合 P3 仅 1/18 通过 | **NOT_APPROVED** | 粗网格闭合在若干异质族上守恒/传播动力学失真 |
| 4 | 正式质量门限（S11 E_mass ≤ 0.001 等） | 正式 C0 `E_mass = 0.002465`（S11 gate `e_mass_pass=False` → FAIL）；修正雨 F1 外部 E_mass=0.001636 仍超 0.001；WP50 未使 WP06 门通过（保持 GATE_NOT_PASSED） | **NOT_APPROVED** | 正式 E_mass 门未通过，且 S11 历史结果不得追溯改写 |
| 5 | 多事件、跨区域独立验证 | 按 WP52 严格互斥审计 `independent_validation=0`；E2 是率定目标且两站反应相反；贵港受 Q 边界约束且 G7 未闭合；E1 为 shadow；E3 `NOT_OPEN` | **NOT_APPROVED** | 当前没有任何独立验证支持跨区域泛化声明 |
| 6 | SAR 观测误差和水文观测角色审查 | 贵港 S1 CSI 全矩阵 0.068–0.084（FAR≈0.92 FP 主导）；久隆预事件 CSI=0、0917 超 sim_time；GF-3 date_only 为假设时刻（grade C）；E2 无 SAR；Q–Z 率定曲线来源未建立（WP16 E05/E06） | **NOT_APPROVED** | 空间观测误差结构未解决，观测角色不满足独立验证条件 |
| 7 | 性能、内存和运行可靠性 | 原型层 Numba 闭合计算快（单次秒级），但未实现到正式 CUDA 内核中；M2 时间推进长时不稳/收敛慢（t50 偏差>120%）；环境 I/O 争用下长批任务曾出现进程 I/O 等待，所有批均追踪至 rc=0 终态 | **NOT_APPROVED** | 尚未证明候选在正式 CUDA 生产代码路径中的性能与可靠性 |
| 8 | 可回滚、版本锁和数据追踪 | 所有输入与清单均绑定 SHA-256；WP54 承诺记录已写入并验证；E3 承诺仍须人类离线保管哈希锚点；`master` 保持在 a61a244 未动，分支 plan24-r2 HEAD e9f0685 未 commit | **NOT_APPROVED_AS_CANDIDATE_AUDITABILITY_PARTIAL** | 追踪与回滚基础扎实（未污染 master/正式件），但仍需人类离线保存承诺与正式授权流程才能谈准入 |

### 为什么 WP56 本身的工作包 `completion_status` 是 `COMPLETED_VALID`，但 `production_candidate` 是 `False`？

这正体现了实验完成制与效果门槛制的核心分离：
- 作为研究治理任务的 WP56（“完成生产准入审查并出具证据化裁决报告”），其任务矩阵与 8 项检查全部执行完毕、数据与哈希零错误，因此工作包本身 **`COMPLETED_VALID`**；
- 作为生产准入命题（“现有研究产物符合生产准入标准”）的 `hypothesis_status`，答案是明确的 **`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**，所以**没有任何候选被升级为 `PRODUCTION_CANDIDATE`**。这也与 WP55 的统一方法对照表结论完全一致。

## 4. 剩余阻塞与解锁条件汇总（移交人类负责人）

1. **S11 质量守恒门未过**（C0 `E_mass = 0.002465 > 0.001`，修正雨也 ~0.0016–0.0025）：解锁需要定位 C0 在 CUDA ACC 数值格式/干湿处理下的外账本差异，或在独立预注册下评估新核算口径（不得改历史 S11 结果）。
2. **E2 2026-07 实测雨量计外部阻塞**（WP45 子项 `BLOCKED_EXTERNAL_EVIDENCE`）：需要外部水利/气象部门提供该时段站点实测雨量与来源证明；当前只能依赖 IMERG/ERA5 驱动。
3. **贵港 G7 垂直基准未闭合与 Q 来源不足**：需要实测断面基准联测与上游流量测验原始资料闭合，关闭 `Q_PROVENANCE_INSUFFICIENT`。
4. **独立盲验证缺失（`independent_validation = 0`）**：E3 是唯一预留盲验证候选，WP54 的 `commitment_sha256` 必须由人类离线保管；任何开启 E3 的行为必须经过非 Agent 隔离环境与人类显式审批。开启后若据此修改参数，则该版本盲验证立即作废。
5. **粗网格闭合 M0–M4 尚未跨族泛化（WP06 `GATE_NOT_PASSED`）**：若继续研究，需修复 M2 导率映射与非对角耦合、用全时段水深场+流量过程而非非稳态末帧 Q 标定，并在全新留出场景族上重测。
