# RESEARCH_COMPLETION_POLICY（PLAN24-R2 Experiment Completion-Based 治理策略）

版本：2026-12-22  
适用分支：`plan24-r2`  
地位：取代研究阶段「效果门槛制」（Performance Gate-Based）作为执行停止规则；**不替代、不放宽**任何生产门禁。

## 1. 两种制度分离

| 层面 | 判定标准 | 结果标签 | 失败/负面结果后果 |
|---|---|---|---|
| 研究阶段 | 实验是否按预注册矩阵完成、数值与单位是否有效、指标是否完整报告 | `completion_status`（`COMPLETED_VALID` / `COMPLETED_NEGATIVE` / `COMPLETED_NO_DISTINCTION` / `COMPLETED_INCONCLUSIVE` / `COMPLETED_REFERENCE_INVALID` / `COMPLETED_NUMERICAL_FAILURE` / `BLOCKED_*`） | 完整记录负面结果、根因与替代路线，继续所有不依赖该阻塞的任务 |
| 假设判断 | 证据是否支持科学假设 | `hypothesis_status`（`SUPPORTED_WITHIN_TESTED_DOMAIN` / `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN` / `NO_IDENTIFIABLE_DIFFERENCE` / `UNDERDETERMINED` / `INVALID_REFERENCE` / `NOT_TESTED`） | 与实验完成状态独立；`COMPLETED_VALID` 可以对应 `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN` |
| 生产准入 | 代码/许可/守恒/数值稳定性/S11/S12/E1/E3/跨区域独立验证/可回滚 | 由用户授权后的独立审查决定 | 研究指标（含 NSE/E_mass 改善）**绝不自动生成** `PRODUCTION_CANDIDATE` |

## 2. 硬规则

1. 以下原因**不得**作为停止研究的理由：NSE/CSI/F1 下降、RMSE 变大、`E_mass` 未达标（如 0.001636 > 0.001）、候选算法不如基线、holdout 失败、参数敏感性小。
2. **实验有效性条件**必须如实保留：
   - 求解器二进制身份不一致：不得做单因素精度对照（标 `BLOCKED_SOLVER_IDENTITY` 或限制为同二进制相对诊断）；
   - 参考解不收敛或质量不闭合：标 `INVALID_REFERENCE` / `COMPLETED_REFERENCE_INVALID`，不据此判候选精度对错；
   - 输入量纲、时间支持、CRS、datum 不明：标 `validity_flags`，补最小复现与契约测试。
3. 遇到技术阻塞必须交付：问题定位、最小复现、替代路径、剩余解锁条件，并释放所有非依赖任务（见 `src/lfp/plan24_r2/completion.py` 的 DAG 状态机）。
4. 所有后台 run 必须记录 PID/job id、stdout/stderr、输入与二进制 SHA-256、returncode、wall time，并追踪到终态（成功或明确失败）；**启动 ≠ 完成**。
5. 禁止自动修改 `master`、正式 C0/E2 输入、CUDA 正式内核、S11/S12/E1/E3 门禁；禁止自动 `git reset/clean/stash/commit/push/merge`；E3 只做准备并保持 `NOT_OPEN`。

## 3. 交付契约

每个 WP 交付：
- `reports/plan24_r2/WPxx_<NAME>.md`
- `reports/plan24_r2/WPxx_<NAME>_RESULTS.csv`
- `reports/plan24_r2/WPxx_<NAME>_DIAGNOSTICS.csv`
- `reports/plan24_r2/WPxx_<NAME>_RUN_TERMINALS.csv`
- `config/experiments/plan24_r2/wpXX_matrix.yaml`（或 `WPXX_MATRIX.yaml`）
- `manifests/plan24_r2/wpXX_manifest.json`（含 `completion_status`、`hypothesis_status`、`evidence_role`、`validity_flags`、`blocked_reason`、`next_independent_tasks`）

Schema：`config/experiments/plan24_r2/experiment_status.schema.json`。  
依赖 DAG 与状态转换测试：`src/lfp/plan24_r2/completion.py`、`tests/plan24_r2/test_wp42_completion_policy.py`。
