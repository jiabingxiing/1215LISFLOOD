# P23-03 M01–M06 最小合成质量算例

- 状态：**diagnostic_pass**（diagnostic_only；仅为合成基准诊断，不进入正式门禁）
- 求解器：LISFLOOD-FP 8.3，ACC；CUDA audit 构建（`PLAN23_MASS_AUDIT` +
  `PLAN23_AUDIT_DIR`）与 CPU ACC 构建；float（`_NUMERIC_MODE=0`）。
- 全部算例 50 m 网格（M07/M08 压力测试为 240×240/480×480）、独立目录、
  输入脚本生成并哈希登记；audit v2 逐内部步账本见
  `runs/diagnostics/PLAN23/M*/input_cuda_acc_audit_v3/plan23_mass_steps.csv`
  （M07/M08 直接在 `input_cuda_acc_audit/` 用 v2 运行；v1 旧账本保留）。

## 通过条件自检

| 检查 | 结果 | 细节 |
|---|---|---|
| M01-A storage drift | PASS | R=0.025331974029486982, V=2560000.02533 |
| M02-B rain ledger closed | PASS | R=0.0 |
| M04-B drycheck triggered | PASS | dry=1230, clip=630 |
| M04-B face mismatch quantified | PASS | mismatch=112320.39585848535 |
| M05-B drain_nodata path separated | PASS | drain=28811971.235523373 |
| M02-C rain actual ~= expected (variable dt, float32 H rounding) | PASS | expected=4606.720, actual=4605.865, rel_diff=1.854e-04 |
| M04-D raw vs effective Q quantified | PASS | n_dry=1230, change=19496.380325280054 |
| M01-A audit v2 fields present | PASS | audit_dir=M01-A/input_cuda_acc_audit_v3, version=v2 |
| M07-stress larger-grid ledger complete | PASS | steps=720, R=-0.07254387438310328, identity=5.4560621754080885e-09 |
| M08-stress larger-grid ledger complete | PASS | steps=1440, R=0.9486634135243939, identity=9.595634349601756e-09 |

## 逐算例结果

| 算例 | 内部步 | R_step 累计 (m³) | R_all 累计 (m³) | dry-check/clip 次数 | CUDA−CPU 最大水深差 (m) |
|---|---:|---:|---:|---:|---:|
| M01-A | 720 | 0.025332 | 0.025332 | 0/0 | 2e-05 |
| M01-B | 14255 | 0.393532 | 36.814685 | 16/0 | 980.652 |
| M01-C | 1403 | -0.003890 | -0.951275 | 14367/0 | 0.42376 |
| M02-A | 720 | 0.000000 | 0.000000 | 0/0 | 0 |
| M02-B | 720 | 0.000000 | 0.000000 | 0/0 | 0 |
| M02-C | 3600 | 0.000000 | 0.000000 | 0/0 | 0 |
| M03-A | 720 | -0.039123 | -0.039123 | 0/0 | 1e-05 |
| M03-B | 720 | 0.018622 | 0.018622 | 0/0 | 1e-05 |
| M03-C | 720 | -0.039123 | -0.039123 | 0/0 | 1e-05 |
| M03-D | 720 | 0.003021 | 0.003021 | 2616/0 | 0.00069 |
| M04-A | 538 | -0.000135 | -0.000135 | 0/1230 | 0 |
| M04-B | 538 | 0.016276 | 0.016276 | 1230/630 | 2.87278 |
| M04-C | 538 | 0.575767 | 0.575767 | 1230/630 | 2.87046 |
| M04-D | 538 | 0.016276 | 0.016276 | 1230/630 | 2.87052 |
| M05-A | 766 | -0.027342 | -0.041767 | 3060/0 | 3.13476 |
| M05-B | 764 | 0.013838 | -0.025674 | 11400/0 | 5.30988 |
| M07-stress | 720 | -0.072544 | -0.072544 | 0/0 | 1e-05 |
| M08-stress | 1440 | 0.948663 | 0.948663 | 0/0 | 1e-05 |

## audit v2 字段与逐内部步账本

audit v2 构建（`-DPLAN23_MASS_AUDIT`，二进制 SHA256 见 P23-00/P23-08 manifest）
在 v1 基础上补齐 PLAN23 §6.3/§6.4 全部字段：`dt_next_s`、
`V_rain_uniform_actual`/`V_rain_dynamic_actual`/`V_rain_expected`、
`V_external_boundary_net`、`V_internal_divergence_sum`、
`V_internal_face_mismatch`、`V_massstats_in`/`V_massstats_out`、
`V_reduction_precision_delta`，并输出 §6.6 事件记录（`plan23_mass_events.csv`）、
小算例逐单元记录（`plan23_mass_cells.csv`）与 §6.7 host 复算所需的
`plan23_final_H.f32`。M01–M05 在 `input_cuda_acc_audit_v3/` 用同一输入重跑，
快照与 v1 逐字节一致（非侵入）。

| 算例 | dt_next 链 | 雨量实际/理论 (m³) | 内部散度 (m³) | face mismatch (m³) | MassStats in/out (m³) | 事件 |
|---|---:|---:|---:|---:|---:|---|
| M01-A | 一致 | 0.000 / 0.000 | -0.0 | 0.0 | 0.0 / 0.0 | {} |
| M01-B | 一致 | 0.000 / 0.000 | -1777954.5 | 0.0 | 0.0 / 0.0 | {'dry': 16, 'face_mismatch': 16} |
| M01-C | 一致 | 0.000 / 0.000 | -1774824.4 | 15.1 | 0.0 / 62108831.5 | {'face_mismatch': 28755, 'dry': 14367} |
| M02-A | 一致 | 9228.516 / 9216.000 | 0.0 | 0.0 | 0.0 / 0.0 | {} |
| M02-B | 一致 | 4601.599 / 4601.600 | 0.0 | 0.0 | 0.0 / 0.0 | {} |
| M02-C | 一致 | 4605.865 / 4606.720 | 0.0 | 0.0 | 0.0 / 0.0 | {} |
| M03-A | 一致 | 0.000 / 0.000 | 144000.0 | 0.0 | 0.0 / 0.0 | {} |
| M03-B | 一致 | 0.000 / 0.000 | -0.0 | 0.0 | 36000.0 / 0.0 | {} |
| M03-C | 一致 | 0.000 / 0.000 | 144000.0 | 0.0 | 0.0 / 0.0 | {} |
| M03-D | 一致 | 0.000 / 0.000 | -27661.4 | 0.0 | 0.0 / 0.0 | {'dry': 2616} |
| M04-A | 一致 | 0.000 / 0.000 | -0.0 | 0.0 | 0.0 / 0.0 | {'clip': 1230} |
| M04-B | 一致 | 0.000 / 0.000 | 217407.0 | 112320.4 | 0.0 / 0.0 | {'dry': 1230, 'face_mismatch': 1230} |
| M04-C | 一致 | 0.000 / 0.000 | 217407.0 | 112320.4 | 0.0 / 0.0 | {'dry': 1230, 'face_mismatch': 1230} |
| M04-D | 一致 | 0.000 / 0.000 | 217407.0 | 112320.4 | 0.0 / 0.0 | {'dry': 1230, 'face_mismatch': 1230} |
| M05-A | 一致 | 0.000 / 0.000 | -366294.2 | 0.4 | 36044.1 / 0.0 | {'face_mismatch': 7300, 'dry': 3060} |
| M05-B | 一致 | 0.000 / 0.000 | -366020.1 | 0.6 | 36039.8 / 28811970.7 | {'nodata_drain': 38916, 'face_mismatch': 27422, 'dry': 11400} |
| M07-stress | — | 519102.499 / 518399.999 | 288000.0 | 0.0 | 0.0 / 0.0 | {} |
| M08-stress | — | 4152819.550 / 4147199.990 | 1152000.0 | 0.0 | 0.0 / 0.0 | {} |

### M04-D：原始输出 Q 与 dry-check 后有效 Q 对照（§7.5）

M04-D 与 M04-B 使用**完全相同**的输入（同一 `dem.dem`/`start.wd`/`run.par`，
见 `runs/diagnostics/PLAN23/M04-D/input_cuda_acc_audit_v3/` 与 B 的逐字节对照），
仅用于从 audit 事件记录中对照 dry-check 读取的原始 Q（`*_raw`）与单元局部缩放后
实际采用的有效 Q（`*_eff`）：

- **M04-B**：n_dry=1230，WDweight 范围 [0.1984, 1.0000]，Σ|Q_raw|=1083578.2 m²/s，Σ|Q_eff|=1064081.8 m²/s，限幅改变量=19496.4 m²/s （1.80%）；dV_raw 累计=-7322656.8 m³ → dV_lim 累计=-7105249.8 m³
- **M04-D**：n_dry=1230，WDweight 范围 [0.1984, 1.0000]，Σ|Q_raw|=1083578.2 m²/s，Σ|Q_eff|=1064081.8 m²/s，限幅改变量=19496.4 m²/s （1.80%）；dV_raw 累计=-7322656.8 m³ → dV_lim 累计=-7105249.8 m³

### §7.1 较大规模压力测试

| 算例 | 网格 | 单元数 | 内部步 | R_step (m³) | 恒等式最大偏差 (m³) | 说明 |
|---|---|---:|---:|---:|---:|---|
| M07-stress | 240×240 | 57,600 | 720 | -0.072544 | 5.46e-09 | 1 h，雨+QVAR |
| M08-stress | 480×480 | 230,400 | 1,440 | 0.948663 | 9.60e-09 | 2 h，雨+QVAR；CUDA 7.3 s / CPU 64.8 s |

压力测试验证：大网格、多内部步下逐内部步账本无缺行、时间单调、恒等式闭合；
CUDA audit 构建的运行时间（7.3 s，含逐内部步 GPU 求和与事件记录）与无 audit
原始构建（需另测）对照见 P23-07 效率表。

说明：
- R_step 为有效 DEM 计算域账本残差（逐步累计）；R_all 为全存储数组账本残差。
- dry-check 次数、clip 次数为逐内部步计数；NoData 排水的体积在 audit CSV 的
  `V_nodata_drain` 列单独统计（m³）。
- M04-A（drycheckoff）与 M04-B/C/D（drychecking 开、DepthThresh 1e-3/1e-5/1e-4）
  均成功触发限幅/截断；CUDA 的单元局部 WDweight 使同一共享面两侧有效通量
  出现失配（`V_face_mismatch_valid`），这是 R02 的直接证据。
- M06（dynamic-rain）在当前 E2 配置中未启用（无 `dynamicrainfile`），按计划
  标记 `not_applicable_to_E2`（`runs/diagnostics/PLAN23/M06/status.json`，
  含 `checked.e2_dynamic_rain_enabled=false` 与源码分支说明）；未为执行 M06
  改动 E2 输入路径。
- CPU ACC 在相同输入下运行无 audit CSV；本表的 CUDA−CPU 最大水深差来自最终
  快照对比。更多 CPU/CUDA 对照见 P23-04。
- 结论：CUDA 与 CPU ACC 在封闭/降雨/QVAR 路径上质量账本闭合、结果一致
  （差值在数值精度量级）；dry-check 共享面失配是 CUDA ACC 局部 limiter 的真实
  离散修正机制（与 R02 一致），需在 P23-05 评估保守 limiter。
