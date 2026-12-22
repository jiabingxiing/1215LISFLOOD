# WP32：工作区保护、哈希快照、run index 与正式门禁核验

- 状态：**PASS**（只读 + 安全归档；未 reset/clean/覆盖/commit/push）
- created_utc：2026-12-22T00:57:26+00:00
- branch：`plan24-r2`；HEAD `bfc4435537a9442bf0367732ae083a2bb51fff00`
- origin/plan24-r2 `bfc4435537a9442bf0367732ae083a2bb51fff00`（与 HEAD 一致：True）
- master `a61a24481f05c34ae127a74b35a90b5cf007b054`；merge-base `a61a24481f05c34ae127a74b35a90b5cf007b054`；master...HEAD = 0/36
- 工作区：146 个 modified/untracked 文件，813,974 B，全部 SHA-256 记录于 `WP32_WORKTREE_FILE_HASHES.csv` 与 `manifests/plan24_r2/wp32_workspace_snapshot.json`
- 只读快照目录：`runs/plan24_r2/P24R2-WP32-WORKSPACE-SNAPSHOT`（146 个文件已复制，不改原文件）
- run index：84 个 run（`WP32_RUN_INDEX.csv`）

## 1. Tracked 修改文件

| 文件 | 状态 | bytes | 现 sha256 | HEAD sha256 |
|---|---|---:|---|---|
| `reports/plan24_r2/P24R2_DECISION_LOG.md` | M | 49600 | `a8863d750323d6cd0579efabf36fef5036d822e9098f3e750629f7f25e354532` | `5a1d99c931a3662e44052bf0b8f9866a2c366bee6f759188d8e72ccee33d0c7e` |
| `reports/plan24_r2/STATUS.md` | M | 19140 | `93f13af0d3402c3d47af01ab4e28322054c3a67c40fc9c8f7328de97978be5ce` | `2ca3ebc3890455c1403286dd3788b2d7aa257f416de24581241ee0d8d32de757` |

## 2. 未跟踪文件按顶层目录分组

| 目录 | 文件数 | bytes |
|---|---:|---:|
| `.workbuddy/memory` | 1 | 1440 |
| `PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md` | 1 | 18636 |
| `PLAN24_R2_INTEGRATED_WP16_WP24_agent_plan.md` | 1 | 31290 |
| `PLAN24_R2_WP10_WP16_next_algorithm_tasks.md` | 1 | 31870 |
| `PLAN24_R2_WP32_WP41_next_execution_plan.md` | 1 | 32995 |
| `config/experiments` | 8 | 53519 |
| `manifests/plan24_r2` | 21 | 62166 |
| `reports/plan24_r2` | 80 | 211577 |
| `runs/plan24_r2` | 11 | 73428 |
| `scripts/plan24_r2` | 13 | 207597 |
| `tests/plan24_r2` | 6 | 20716 |

## 3. 正式门禁与 C0 不变量

- C0 8 项输入哈希与 WP25/WP31 invariant 逐项一致：**True**
- C0 输入与历史 E2 目录（runs/E2/50m-s11best-imerg）逐项一致：**True**
- `net_rain.rain` sha256：`6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341`（未改）
- C0 eval E_mass：0.002465（S11 FAIL 未变）
- 门禁：S11 FAIL；S12 LOCKED；E1 shadow_only / allow_e1_execution=false；E3 NOT_OPEN；WP06 GATE_NOT_PASSED
- C0 / CUDA / 正式输入 / 历史 E2 均未修改。

## 4. Run index 概览

| 类别 | 数量 |
|---|---:|
| BACKGROUND | 30 |
| DIAGNOSTIC_ONLY | 46 |
| FORMAL_HISTORICAL | 7 |
| INVALIDATED | 1 |

统一 run index 字段：run_id / path / kind / event_window / evidence_class / solver / solver_sha256 / rain_sha256 / bdy_sha256 / run_status / returncode / wall_s / gpu_index / note。runs/plan24_r2 下 WP12 成员、WP17R 修正雨诊断、WP26 CPU B0/B1、WP16-D 作废 run 与历史 E2/E1、外部 2d_hydro_project 贵港 run 均已登记。

## 5. 测试

- 命令：`/data/xiongjiabing/Projects/1215LISFLOOD/.venv/bin/python -m pytest tests/plan24_r2 -q`
- 退出码：0；尾部输出：`........................................................................ [ 82%] | ..............................                                           [100%] | 174 passed in 6.72s`
- 环境：python 3.12.3；numpy 2.5.5；pandas 3.1.2；pytest 9.2.0

## 6. 只读保护

- 未执行 git reset --hard / git clean / checkout 覆盖 / stash pop / commit / push。
- 未修改任何被保护文件；快照只复制到独立目录。

