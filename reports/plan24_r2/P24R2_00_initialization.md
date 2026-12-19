# P24R2-00 合并后初始化与基线冻结

## 0. 工作包交付格式（10 项）
1. **状态：** `PASS`
2. **实际执行命令：** `.venv/bin/python scripts/plan24_r2/24r2_00_init.py`（cwd 仓库根，退出码 0）；`bash scripts/plan24_r2/24r2_01_build_solver_fixes.sh`（隔离构建，见 P24R2-01）。
3. **代码与配置：** 新增 `src/lfp/plan24_r2/common.py`、本脚本、`scripts/plan24_r2/24r2_01_*`；.gitignore 增加 `models/lisflood-fp-8.3-p24r2/`、`models/build-plan24r2-*/`；未修改任何正式配置。
4. **正式文件未改证明：** 28 个正式文件（PLAN.md、config/*.yaml、S11 gate JSON、冻结 E2 输入/评估、生产二进制、R1 候选）与 P24-R1 冻结哈希 `reports/plan24_r1/P24R1_00_hashes.sha256` 逐项一致，差异数 0；详见 `P24R2_BASELINE_LOCK.json`。
5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_BASELINE_LOCK.json`（formal_inputs_vs_r1_freeze / r2_inputs）。
6. **测试：** 既有全量测试在 P24R2-11 统一复跑并记录；本 WP 无新增测试。
7. **量化结果：** E2 域 1075×1485 @ 50 m，EPSG:32648，240 h；`saveint=1800 s`、`massint=60 s`、`initial_tstep=1.8 s`、`cfl=0.7`；冻结参数 n_c=0.03、k_c=1.0、k_f=0.8、dscale=0.75；实时可见 GPU 4 张（cuda_available=True）。
8. **证据等级：** `REPRODUCED`（哈希/配置读取）；GPU/合并状态 `OBSERVED`。
9. **未解决问题：** 无阻塞项；R02/R09 数值风险的处置见 P24R2-01。
10. **下一步允许性：** 允许进入 P24R2-01。

## 1. 仓库状态（MERGE-01 后置状态）
- MERGE-01 的 PR 已由人工创建并合并：PR #1 `jiabingxiing/1215LISFLOOD#1`，merge commit `a61a24481f05c34ae127a74b35a90b5cf007b054`，`origin/plan24-r1`=`e47a4263c5e78318054ba64f5eaa99664010828a`，`plan24-r1`=`e47a4263c5e78318054ba64f5eaa99664010828a`，is-ancestor=True。
- 上一轮（预合并、离线）产出的报告与 manifest 在本分支被逐个工作包重做；旧结论状态（BLOCKED_NO_GPU / CONDITIONAL_PRE_MERGE）作废，决策日志保留其原文为历史条目。
- `master` / `origin/master` 未修改；分支 `plan24-r2` 直接基于合并后的 master。
```
a61a244 (HEAD -> plan24-r2, origin/master, master) Merge pull request #1 from jiabingxiing/plan24-r1
e47a426 (origin/plan24-r1, plan24-r1) PLAN24 R1: 水文观测算子、GF-3 水体掩膜与河曲拓扑诊断（P24R1-00~14）及 PLAN24 前置审计
1c889d7 PLAN23: record exit codes, honest unknown audit binary hash for pre-rebuild v3 runs, final test outputs
fcc72da PLAN23: audit v2 full fields, gap decomposition, FV1 synthetic benchmarks, efficiency, manifests, tests
853da28 PLAN23: 更新最终测试输出（49 passed）
c9814fb PLAN23: 报告状态行与 §18 模板对照索引
200092a PLAN23: 保留短时/合成账本测试夹具；补充 P23-09 输入哈希与停止条件
b0cdf4e PLAN23: CUDA ACC mass-ledger diagnosis, solver comparison and +5 km domain extension
```

## 2. 环境与 GPU 实时探测（执行时读取）
- Python 3.12.3；numpy 2.5.5；nvcc: Build cuda_12.0.r12.0/compiler.32267302_0
- GPU 0 NVIDIA RTX PRO 5000 72GB Blackwell UUID GPU-cac37e1c-6672-cf8d-e495-5ce7cdfcc978：显存 67406/73415 MiB，利用率 100 %，驱动 620.73.04
- GPU 1 NVIDIA RTX PRO 5000 72GB Blackwell UUID GPU-4786cfce-fa31-9f8d-096d-c93da8960772：显存 65728/73415 MiB，利用率 100 %，驱动 620.73.04
- GPU 2 NVIDIA RTX PRO 5000 72GB Blackwell UUID GPU-7c76b7eb-8038-e42a-663c-b02aef943f86：显存 98/73415 MiB，利用率 0 %，驱动 620.73.04
- GPU 3 NVIDIA RTX PRO 5000 72GB Blackwell UUID GPU-827f7463-1fab-f5f4-e5be-fd41d68d56b6：显存 90/73415 MiB，利用率 0 %，驱动 620.73.04
- 设备节点：nvidia-caps, nvidia-modeset, nvidia-uvm, nvidia-uvm-tools, nvidia0, nvidia1, nvidia2, nvidia3, nvidiactl
- CUDA 运行时自检（numba.cuda.is_available）：True
- 规则：每次长任务前重新读取 nvidia-smi；只使用显存 ≤ 2000 MiB 且利用率 ≤ 10 % 的设备（候选 2、3）；不终止他人进程。

## 3. 冻结输入摘要
| 项 | 路径 | SHA-256 | 与 R1 冻结一致 |
|---|---|---|---|
| 求解器输入 | `runs/E2/50m-s11best-imerg/dem.asc` | `38910793c9fd2a30…` | True |
| 求解器输入 | `runs/E2/50m-s11best-imerg/manning.asc` | `0a95625adeb87c45…` | True |
| 求解器输入 | `runs/E2/50m-s11best-imerg/start.wd` | `74543e4d8ab38344…` | True |
| 求解器输入 | `runs/E2/50m-s11best-imerg/model.bci` | `d19c8f37254e2f33…` | True |
| 求解器输入 | `runs/E2/50m-s11best-imerg/model.bdy` | `a7eaa657f7e4a444…` | True |
| 求解器输入 | `runs/E2/50m-s11best-imerg/net_rain.rain` | `6e20d61d1a6f04b1…` | True |
| 求解器输入 | `runs/E2/50m-s11best-imerg/run.par` | `b896fd2ca02741e1…` | True |
| 求解器输入 | `runs/E2/50m-s11best-imerg/stage.stage` | `6208e7642fcf7928…` | True |
| 求解器输入 | `models/lisflood-fp-8.3/build/lisflood` | `e076598c5120c963…` | True |

## 4. 预注册实验编号
| run_id | WP | 唯一变化因子 | 变化文件 | 二进制 |
|---|---|---|---|---|
| `P24R2-C0-E2-BASE` | P24R2-02 | none（C0 冻结输入原样复制） | — | prod |
| `P24R2-C2-E2-GEOM` | P24R2-04 | 河槽几何（拓扑候选，冻结构建器口径） | dem.asc | prod |
| `P24R2-C3-E2-GEOM` | P24R2-04 | — | — | prod |
| `P24R2-R0-E2-BASE` | P24R2-10 | none（冻结几何 + 基准糙率） | — | prod |
| `P24R2-R1-E2-CLCD` | P24R2-10 | 漫滩 Manning n（CLCD 面积分数等效 n） | manning.asc | prod |
| `P24R2-R2-E2-ESRI` | P24R2-10 | 漫滩 Manning n（Esri 面积分数等效 n） | manning.asc | prod |
| `P24R2-R3-E2-FUSION` | P24R2-10 | 漫滩 Manning n（融合） | manning.asc | prod |

- 数值稳健性重复矩阵（修复二进制，同输入）：`P24R2-C0-E2-BASE-FIXAB`, `P24R2-C2-E2-GEOM-FIXAB`, `P24R2-R1-E2-CLCD-FIXAB`, `P24R2-R2-E2-ESRI-FIXAB`。
- 预注册决策规则见 `manifests/plan24_r2/P24R2_experiment_registry.json`（与 PLAN24-R2 §P24R2-05/§P24R2-11 一致）。

## 5. 门禁标志（未改）
- `allow_e1_execution=False`；S11 `s11_pass=False`（E_mass=0.002465）；`allow_s12=False`；`hard_gates={'e_mass_max': 0.001, 'nse_rise_min': 0.7, 'rmse_rise_max_m': 0.3, 'peak_lag_abs_max_h': 3.0, 'nan_count': 0, 'negative_depth_count': 0}`。
