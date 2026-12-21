# WP05R 运行来源复核：6 个全事件 run 是缓存复用还是本轮新算

## 0. 复核结论（先说答案）

1. **6 个全事件 run 不是 WP05 本轮新算，但也不是"本轮之前早就存在的缓存"**：它们是 **2026-12-20 当天 00:10–12:05（本地 CST）** 由 `P24R2-04`（几何单因素水动力对照）实际执行并写入 `runs/plan24_r2/` 的；`WP05` 的 runner `24r2_04_geometry_hydro.py` 按 `res.mass` 存在即跳过的幂等逻辑**复用了它们**，`WP05` 本轮在 GPU 上唯一新执行的是 **6h C2a 现场验证 `P24R2-WP05-C2A-REP6H`**（17:21:43 CST，5.38 s，rc=0，13 快照）。
2. **"缓存复用"在事实层面成立**：`WP05` manifest 的 `created_utc = 2026-12-20T10:01:48+00:00`（= 18:01:48 CST）**晚于**全部 6 个全事件 run 的 `started`（C0 为 2026-12-19T16:10Z、C2/C2a 为 2026-12-20T03:44–04:02Z），因此"6 run 已存在、WP05 只复用"与时间线一致。**此前会话中曾把 UTC 的 manifest 时间与 CST 的 run 时间直接比较、误以为 manifest 早于 C2/C2a run；换算到同一时区后该矛盾不存在，特此更正。**
3. **6 个全事件 run 的输入/二进制/评分口径完整可核**：每个 run 的 `run_manifest.json` 记录了 8 个求解器输入 SHA-256、二进制 SHA-256、GPU、`started/finished`、`wall_s`、`returncode=0`；`eval_official.json` 存在且由同一官方脚本 `scripts/12_evaluate.py`（SHA `23191f937000152b…`）产出。
4. **6h 验证不能等同于 6 个全事件新跑**：`P24R2-WP01-REP6H` 与 `P24R2-WP05-C2A-REP6H` 均为 `sim_time=21600 s`、13 快照、`output_precision=6`（全事件为 `output_precision=3`）；它们只用于验证当前 GPU 环境与输入健康，不替代全事件复现。

## 1. 逐个 run 的清单

来源：`reports/plan24_r2/WP05R_RUN_PROVENANCE.csv`（本 WP 重算，字段来自各 run 的 `run_manifest.json`、`run.log`、`eval_official.json`）。

| run_id | 二进制 | 二进制 SHA-256 | started（本地，无时区） | started（按 CST→UTC） | wall_s | rc | wd 快照 | 输入哈希数 |
|---|---|---|---:|---:|---:|---:|---:|---:|
| P24R2-C0-E2-BASE | prod | `e076598c5120…` | 2026-12-20T00:10:13 | 2026-12-19T16:10:13Z | 123.95 | 0 | 481 | 8 |
| P24R2-C0-E2-BASE-FIXAB | fixAB | `f79f719bdd84…` | 2026-12-20T00:12:18 | 2026-12-19T16:12:18Z | 153.91 | 0 | 481 | 8 |
| P24R2-C2-E2-GEOM | prod | `e076598c5120…` | 2026-12-20T11:44:10 | 2026-12-20T03:44:10Z | 124.82 | 0 | 481 | 8 |
| P24R2-C2-E2-GEOM-FIXAB | fixAB | `f79f719bdd84…` | 2026-12-20T11:50:09 | 2026-12-20T03:50:09Z | 154.02 | 0 | 481 | 8 |
| P24R2-C2A-E2-GEOM | prod | `e076598c5120…` | 2026-12-20T11:56:33 | 2026-12-20T03:56:33Z | 124.41 | 0 | 481 | 8 |
| P24R2-C2A-E2-GEOM-FIXAB | fixAB | `f79f719bdd84…` | 2026-12-20T12:02:28 | 2026-12-20T04:02:28Z | 152.25 | 0 | 481 | 8 |
| P24R2-WP01-REP6H | prod | `e076598c5120…` | 2026-12-20T16:16:05 | 2026-12-20T08:16:05Z | 4.98 | 0 | 13 | 8 |
| P24R2-WP05-C2A-REP6H | prod | `e076598c5120…` | 2026-12-20T17:21:43 | 2026-12-20T09:21:43Z | 5.38 | 0 | 13 | 8 |

**时间戳口径（必须注明）：** `run_manifest.started/finished` 由 `src/lfp/plan24_r2/common.py:195` 用 `datetime.fromtimestamp(t0).isoformat()` 生成，**是不带时区的服务器本地时间**；服务器 `date` 显示 CST（Asia/Shanghai, UTC+8），因此表中"按 CST→UTC"列 = 本地时间 − 8 h。WP05 与 WP03/WP04 的 `created_utc` 则是 `datetime.now(timezone.utc)`，**带 +00:00**。两类时间混用时必须换算后再比较——这正是此前会话出现"manifest 早于 run"误判的原因。

**几何/DEM 哈希（单因素证据）：**
- C0：`dem.asc` `38910793c9fd2a30…`，prod 与 fixAB 完全相同。
- C2：`9c4b586a350ab7a7…`（C2a 的前身）。
- C2a：`7c8172543842cd2d…`，prod 与 fixAB 完全相同；与 `P24R2-WP05-C2A-REP6H` 的 dem 一致。
- `run.par` 六个 run 完全相同（`b896fd2ca027…`）；6h 两个 run 的 `run.par` 相同（`fb8587a1…`，仅 `sim_time` 与 `output_precision` 与全事件不同）。
- `manning.asc` 六个 run 相同（单因素门禁）；其余输入见各 `run_manifest.json` 的 `solver_input_sha256`（8 项）。

## 2. 缓存复用 vs 新算的判定证据

| 证据 | 内容 | 判定 |
|---|---|---|
| runner 逻辑 | `24r2_04_geometry_hydro.py` 调 `S.ensure(rid, do_run=not skip_run)`，`res.mass` 存在即不重跑 | 复用 |
| `WP05` manifest | `runner.tail` 显示 `wall_s=953.1`、6 个 run 的 E_mass 全部回显；`WP05` 报告 §0.2 写"既有 6 run（C0/C2a × prod/fixAB 等）manifest 齐备 rc=0" | 复用 |
| 文件 mtime | 6 个全事件 run 的 `res-0000.wd` 等 mtime 为 00:10–12:05（CST）；`WP05` 报告 mtime 18:01（CST） | 复用了当天早些时候的输出 |
| `run_manifest.started` | 见 §1 表；C2/C2a 四个 run 在 03:44–04:02Z，早于 `P24R2-04` manifest（04:27Z）与 `WP05` manifest（10:01Z） | 复用 |
| 6h run | `P24R2-WP05-C2A-REP6H` `started=09:21:43Z`（17:21 CST），早于 `WP05` manifest（10:01Z） | 本轮新算的唯一 GPU 运行 |

## 3. 时间线（按 UTC 统一）

| UTC 时间 | 事件 | 证据 |
|---|---|---|
| 2026-12-19T16:10–16:14Z | C0 prod + fixAB 全事件执行 | `run_manifest.started` 换算；`res.mass` mtime |
| 2026-12-20T02:22–02:29Z | C0 两 run 的 `eval.json` / `eval_official.json` 重评 | 文件 mtime |
| 2026-12-20T02:36Z | C2/C2a 的 `dem.asc` 派生写出 | `dem.asc` mtime |
| 2026-12-20T03:44–04:02Z | C2/C2a × prod/fixAB 四个全事件 run 执行 | `run_manifest.started` 换算；`res.mass` mtime |
| 2026-12-20T04:27:05Z | `P24R2_04_geometry_hydro_manifest.json` `created_utc` | manifest |
| 2026-12-20T04:34:09Z | `geometry_freeze.json` / `P24R2_05_geometry_decision.md` | mtime |
| 2026-12-20T08:16Z | `P24R2-WP01-REP6H`（6h）执行 | run manifest |
| 2026-12-20T09:21Z | `P24R2-WP05-C2A-REP6H`（6h）执行 | run manifest |
| 2026-12-20T10:01:48Z | `P24R2_WP05_geometry_comparison.json` / `E2_GEOMETRY_COMPARISON_REPORT.md` 写出 | manifest `created_utc`、mtime |

**时间线自洽性：** 四个 C2/C2a run（03:44–04:02Z）早于 `P24R2_04` manifest（04:27Z）与 `geometry_freeze`（04:34Z），后者又早于 6h 验证（08:16Z、09:21Z）与 `WP05` manifest（10:01Z）——"run 完成 → manifest → 冻结 → 6h 验证 → WP05 汇总"顺序完整，无矛盾。**更正记录：** 此前会话曾把 UTC 的 `WP05` manifest 时间（10:01Z）与 CST 的 C2/C2a run 时间（11:44–12:02）直接比较而误判"manifest 早于 run"；换算到同一时区后该矛盾不存在。
- 同时保留另一处真实的历史：`P24R2_04` manifest 的 `git.head` 为 `ee90e6ec…`，`WP05` manifest 的 `git_head` 为 `912f419…`，`geometry_freeze.json` 为 `d30f0d8…`；三者是不同时点的提交，说明 manifest 曾随幂等重跑刷新。`e1f2668` 提交说明"恢复 runner 幂等重跑刷新的 P24R2_04 manifest/reach 定义/6 run reach_manifest 至 24170a2 冻结版本（内容逐字段一致仅去时间戳刷新）"——与幂等刷新行为一致。

## 4. `fixAB` 峰时差符号定义复核

- 官方定义（`src/lfp/metrics.py:217`）：`peak_timing_h = round(sim_peak_t − obs_peak_t, 2)`，即**有符号偏差**（模拟峰时 − 观测峰时），正值=模拟滞后；门限 `|peak_timing_h| ≤ 3.0 h`（`gate_check` 用 `le=True` 对原值判断，实际等价于绝对值，因为只接受 ≤3）。
- 复核结果见 `reports/plan24_r2/WP05R_PEAK_TIMING_SIGN_AUDIT.csv`：C0 prod 宁明 +1.47 h、县城 +8.05 h；C2a prod 宁明 +1.52 h、县城 +7.98 h；C0 fixAB 宁明 +1.47、县城 +7.98；C2a fixAB 宁明 +1.50、县城 +8.05。
- **"fixAB 反号"的准确含义：** 县城站 C2a−C0 的峰时差在 prod 为 **−0.07 h**、在 fixAB 为 **+0.07 h**——是**候选−基准差值**反号，不是峰时差本身反号（两者均为正，模拟滞后）。宁明站 prod +0.05、fixAB +0.03 未反号。
- 正式比较统一报告**绝对峰时误差**（`peak_timing_abs_h` 列），同时保留 `peak_timing_signed_h` 原始字段，不做符号转换覆盖。

## 5. 仍为 UNKNOWN 的事项

- `run_manifest.json` 未记录服务器时区；"本地=CST"依据 `date` 命令与文件 mtime 交叉验证，属 **INFERRED**（高置信但非 manifest 显式字段）。
- `WP05` 报告写"6 run 全部缓存复用"没有逐 run 列出 `started`；本 WP 补齐了该证据，但**不能证明** WP05 执行当时是否真的没有再触碰这些目录（只能证明当前文件状态与 runner 幂等逻辑一致）。
- 6 个全事件 run 的 GPU 均为 `CUDA_VISIBLE_DEVICES=2`；当前环境 GPU 2 空闲，与当时一致（`run_manifest.gpu_snapshot` 有记录）。

## 6. 证据等级

- `OBSERVED`：manifest 字段、文件 mtime、`run.log`、`eval_official.json`、SHA-256。
- `REPRODUCED`：8 项输入哈希、二进制哈希、6h 与全事件 `run.par` 差异。
- `INFERRED`：`started` 的时区（本地=CST）。
- `UNKNOWN`：WP05 执行当时是否对 6 个目录做过任何写入（当前无写入痕迹，仅能确认文件 mtime 早于 WP05 报告）。
