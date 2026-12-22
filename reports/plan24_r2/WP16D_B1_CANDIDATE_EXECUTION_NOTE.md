# WP16-D B1 候选执行记录（用户授权后） — **已作废（SOLVER BINARY 不一致）**

> **2026-12-21 更正**：本记录的 B1-H1 run 已 **job_kill 终止、结果作废**（只到 res-0000.wd，不得引用）。
> 原因：所用 `gpu/bin/lisflood-fp-8.1-cpu-full-double-reference`（sha 067376a6…）≠ B0 基线 `lisflood.exe`（sha 65130608…），
> 除 yujiang.bdy 外还改了求解器 → 单因素门禁 FAIL。详见 `WP16D_B1_SINGLE_FACTOR_INCIDENT.md`。B1 状态：`BLOCKED_SOLVER_IDENTITY`。

- 指令：用户 2026-12-21 22:07 左右「后续都执行！」+「这些计划中要做的，都执行」→ 按用户授权启动 B1 候选（B1 为贵港 80701600 Q 约束边界）。
- 候选：`B1-H1_anchor_scale` — 将 B0 基线三角 Q 线整体乘系数 0.9281768，使 `Q(2024-09-12 14:00 CST)=10500 m3/s`（唯一 Q 锚点）。
  - baseline 在 230 h 的插值 = 11312.5 m3/s；scale=10500/11312.5。
  - 缩放后基线 1000→928.18, 峰 11500→10674.03, 峰时保持 228 h，退水端 2500→2320.44 / 2000→1856.35。
- 目录：`runs/plan24_r2/P24R2-WP16-B1-H1_anchor_scale/`（dem.asc, bci.bci, rain.rain, run.par 与 B0 基线 **SHA-256 逐位相等**；仅 `yujiang.bdy` 不同 → 满足边界参数白名单）。
- 输入哈希核对：`b1_candidate_meta.json` 的 `input_sha_checks` 四项 all equal=true；权重文件无（guigang fpfric 在 run.par 内，未改）。
- 状态：**背景已启动 full 336 h run（job bash-cfceb4ed2d2948f5）**；本报告时点尚无结果，不写任何数字（不伪造）。
- 6h GPU smoke 试验：GPU 8.1 binary 6h（21600 s）180 s timeout 内未完成（只到 res-0000.wd）→ 说明 full 需较长时间；不据此判定失败。
- 仍待：run 完成后按 B1 指标协议（Q 过程 + Z 条件诊断 + mass ledger + WP18 SAR）评定；G7 未闭合 → absolute WSE RMSE/MAE 仍为 null。
