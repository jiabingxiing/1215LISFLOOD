# WP16-D B1 执行更正：单因素门禁被求解器二进制破坏 → 已停机

- 起因：旁路观察者指出「若为提速改用 gpu/bin 的 GPU 版 LISFLOOD-FP 8.1，求解器二进制就变了，B1 与 B0 的差异无法归因到边界条件」。
- **观察者是对的，且问题同样适用于我实际使用的 CPU 参考二进制。**
   - B0 基线 `run_manifest.json::input_hashes.lisflood_exe` = `models/lisflood-fp-8.1/LISFLOOD-FP-trunk/lisflood.exe`，**sha256 651306080e20529dc6a72c8113037a4333c943c7d6adad712457d41f4d321ee8**，1,336,106 bytes（Windows PE）。
   - 我上一轮启动 B1-H1 实际用的是 `gpu/bin/lisflood-fp-8.1-cpu-full-double-reference`，**sha256 067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674**（Linux ELF，8.1.0 double）。
   - 两者不是同一二进制 → 除 `yujiang.bdy` 外还有「solver binary」这一差异 → **B1 单因素门禁 FAIL，不能与 B0 直接比较、不能归因到边界条件**。
- **处置：**
   - `bash-cfceb4ed2d2948f5` 的 B1-H1 full 336 h run **立即 job_kill / 终止**（只到 res-0000.wd）；该部分输出**不用于任何结论**，不复述其数值。
   - 同前用于测速的 6 h GPU smoke（/tmp/b1_gpu_smoke，`gpu/bin/lisflood-fp-8.1-gpu-rect-double-sm90`）也只是可行性试跑，非 B1 证据，已作废。
   - **B1 状态改回 `BLOCKED_SOLVER_IDENTITY`（未完成，不可比）**；未产生可报告的 B1 结果。
- **恢复条件（必须预先满足，否则不得执行）**：
   1. 使用与 B0 基线**同一**求解器二进制（sha 651306… 的 Windows exe）→ 本 Linux 主机无法直接运行该 PE；若无法取得等价可运行原二进制，B1 不成立。
   2. 或另立**同二进制新基线**：同一 Linux 二进制先重跑 B0 输入（新 ID，`B0_LINUX_CONTROL`）并**验证其与 B0 结果一致**（否则不可替代），再用同一二进制跑 B1，两个比较物同二进制；这一步也需登记新 ID/新 manifest，不能把它叫做历史 B0 的直接续算（flag DIAGNOSTIC）。
   3. 把 `solver binary` 明写进 `all_other_inputs_must_equal_b0` 并做 SHA-256 断言：任何 B1/B2 候选都必须逐项校验（含 binary hash），否则 FAIL。
- 已改 `config/experiments/plan24_r2/wp16_guigang_boundary_experiment_contract.yaml` 的 `boundary_parameter_whitelist` 补上 solver binary 的 sha 约束与 Guigang 实际输入名（dem.asc, bci.bci, rain.rain, run.par）；原稿用了 1215 的通用名（manning.asc 等）不适用于贵港，一并更正。
