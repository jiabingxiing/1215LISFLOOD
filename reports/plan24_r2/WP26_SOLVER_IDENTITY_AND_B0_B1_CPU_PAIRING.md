# WP26 / P2：求解器身份与贵港 B0/B1 同二进制 CPU 配对（DIAGNOSTIC_ONLY）

- 状态：Path A `BLOCKED_SOLVER_IDENTITY`；Path B `EXECUTED_DIAGNOSTIC`（仅相对敏感性，不是历史 B0 的续算）
- 时间：2026-12-21T14:58:12+00:00
- 脚本：`scripts/plan24_r2/24r2_wp26_solver_identity.py`
- 门禁：S11 FAIL 未变；S12 LOCKED；E1 shadow；E3 NOT_OPEN；WP06 GATE_NOT_PASSED；未改任何正式输入。

## 1. Path A — 与历史 B0 完全同二进制的 B1（严格单因素）

- B0 历史 run_manifest 的 `input_hashes.lisflood_exe`：path `models/lisflood-fp-8.1/LISFLOOD-FP-trunk/lisflood.exe`，
  bytes 1,336,106，sha256 `651306080e20529dc6a72c8113037a4333c943c7d6adad712457d41f4d321ee8`。
- 现文件存在，sha 一致；`file` = PE32+ executable (console) x86-64, for MS Windows; 权限 `-rw-rw-r--`（非可执行位）。
  同 sha 的 `_baseline_20261030/lisflood_baseline.exe` 也在（同哈希）。
- 本机 Linux：`wine`/`wine64` 无，`qemu-x86_64` 无，`mono` 无。复制到 /tmp + chmod +x 直接执行 → shell 无法解析 PE（exit 2）。
- 历史 B0 事实：`run.log loop time 5258.000000`（Windows 主机，cpu_count 16，dem_source path 为 `D:\…` 盘符）。
  → **无同一可执行二进制环境 → 严格 B1 状态 `BLOCKED_SOLVER_IDENTITY`；不做跨二进制比较。**
- 未为了让 B1 可跑而放宽 solver hash 门禁。

## 2. Path B — 同 Linux CPU full-double reference 的 B0_CPU_CONTROL / B1_CPU 配对

- 二进制 `gpu/bin/lisflood-fp-8.1-cpu-full-double-reference`，sha256 `067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674`，590744 bytes，profile full-physics。
- 新建：`runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL`、`_B1_CPU`；输入与历史 B0 的 dem.asc/bci.bci/rain.rain/run.par 逐位同哈希
  （`wp26_staging_manifest.json`；B0_CPU_CONTROL ≡ 历史 B0 输入）。B1_CPU 与 B0_CPU_CONTROL 仅 `yujiang.bdy` 不同
  （B1-H1 anchor scale: Q(09-12 14:00 CST)=10500 m³/s 的三角线，来自 WP16-D 候选）。
- 同二进制的 6h smoke `P24R2-WP26-B0_CPU_CONTROL-SMOKE6H` rc=0，wall=4.4 s，用于测速/链路（非结论）；随后 336h 全窗（OMP_NUM_THREADS=16）：
  B0_CPU_CONTROL rc=0 wall=869.2 s；B1_CPU rc=0 wall=869.5 s；两者各 57 快照。
  **注意**：本 CPU 参考求解器为 8.1 full-physics double，不是历史 B0 的 Windows exe，也不是正式 8.3 ACC solver；
  结果只用于「该 CPU 参考求解器下边界扰动方向/相对敏感性」，不得与历史 B0 绝对指标混比、不得代替 GPU 正式结果。

## 3. 结果（DIAGNOSTIC_ONLY）

| 量 | B0_CPU_CONTROL | B1_CPU | Δ |
|---|---:|---:|---:|
| v_end (m³) | 1,758,292,324 | 1,695,979,223 | -62,313,101 |
| v_rain (m³) | 335,403,150 | 335,403,150 | 0 |
| e_mass | 6.055e-05 | 7.972e-05 | — |
| wse_peak_m (贵港 anchor) | 28.336 | 28.278 | -0.058 |
| wse_peak_time_h | 234.0 | 234.0 | 0.0 |
| max_wet_cells | 41.0 | 41.0 | 0.0 |

- 相对变化见 `WP26_B0_CPU_CONTROL_VS_B1_CPU.csv`；与历史 B0 的差见 `WP26_B0_CPU_CONTROL_VS_HISTORICAL_B0.csv`。
  该差异用于登记「B0_CPU_CONTROL 与历史 B0 不一致」的来源限制，不判相对实验无效。
- 与历史 B0（verify.json）对照：v_in 完全相同，v_end Δ=394.5 m³，e_mass 6.055e-05 vs 6.241e-05
  （Δ-1.86e-06），wse_peak 28.336 vs 28.34（Δ-0.004），峰时同为 234 h
  → CPU 参考 B0 与历史 B0 数值几乎一致（差在舍入/精度），但**二进制不同**（8.1 Linux CPU full-double vs 8.1 Windows exe）
  → 按 Path B 的限制解释，不能当历史 B0 的直接续算/替代。B1_CPU 相对 B0_CPU_CONTROL：v_in −7.18%, v_end −3.54%,
  wse_peak −0.058 m, peak time 234 h 不变；方向和相对敏感性只用此 CPU 参考解读。
- **解释边界**：B1_CPU 与 B0_CPU_CONTROL 的差只能说明「在这个 CPU 参考求解器下，把边界换到 10500 m³/s 的 B1-H1 候选的方向」；
  不是历史 B0 的直接续算，也不是 GPU 正式 solver 的结果，不进入正式验收。
- 裁决：`NEEDS_MORE_EVIDENCE`（Path B 仅为独立诊断）。下一步：若要正式 B1，须先取得可运行的历史同二进制（Path A 解锁条件），
  或用户批准新的同二进制新基线契约；B2 未授权未执行。
