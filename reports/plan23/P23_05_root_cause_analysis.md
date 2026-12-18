# P23-05 数值机制根因定位与保守性修复评估

- 状态：**diagnostic_pass**（证据充分）/ R10 已归因为两套账本口径差
- 输入账本：`runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/plan23_mass_steps.csv` (477873 行，SHA256 `4a177885d16ccb43dc5bfedad266c983f7e9753814d145e742e47b219f3a6064`)
- 求解器：CUDA ACC audit 构建，float（`_NUMERIC_MODE=0`），CFL 0.7，dt 1.8 s，drychecking 开，drain_nodata 开。

## 1. 内部账本

| 项 | 累计 (m3) | 占输入比 |
|---|---:|---:|
| dV_valid_storage | 483,041,576 | - |
| ΣR_step | 3842.463 | 1.94e-06 |
| V_face_mismatch_valid | 249,705 | 1.26e-04 |
| V_drycheck_delta | 289,026 | 1.46e-04 |
| V_negative_clip_correction | 0.033 | 1.67e-11 |
| V_rain_actual | 491,768,079 | - |
| V_point_source_net | 1,490,560,405 | - |
| V_external_boundary_net_valid | -1,499,579,778 | - |

- 恒等式最大偏差 1.047e-07 m3；迭代 477873 步；t0 从 0.0 到 863998.438 s。

## 2. 时钟漂移

- `solver.t` 末值 863998.438 s；dt 物理累计 860171.376 s；漂移 3828.862 s (864000 s 的 0.443%)。
- 机制：solver.t 为 NUMERIC_TYPE(float)，逐步 += cuda::dt（float）；477873 步 × 1.79999995 s 的物理时间累计只有 860171.38 s，而 solver 时钟走到 864000.24 s，多出 3828.86 s。强迫/输出用 solver.t 采样，于是物理时间轴被拉长/错位。

## 3. 相关性（逐内部步 R_step 与机制项）

| 项 | Pearson r |
|---|---:|
| V_rain_actual | -0.080 |
| V_point_source_net | -0.027 |
| V_external_boundary_net_valid | -0.185 |
| V_face_mismatch_valid | -0.034 |
| V_drycheck_delta | -0.033 |
| V_negative_clip_correction | -0.041 |
| n_drycheck | -0.040 |
| n_clip | -0.041 |

相关性弱（|r| 多 <0.2），说明 R_step 不是由单一可见项线性驱动；噪声/舍入/多机制耦合需在更细粒度定位。

## 4. 逐日 R_step

| 天 | R_step (m3) | dry 次数 | dry 体积 (m3) | face mismatch (m3) |
|---:|---:|---:|---:|---:|
| 0 | 72.2 | 0 | -0 | 0 |
| 1 | 26.3 | 0 | -0 | 0 |
| 2 | -80.9 | 3928 | 2,101 | 1,820 |
| 3 | -100.6 | 41798 | 21,572 | 18,620 |
| 4 | -98.6 | 214090 | 111,835 | 96,663 |
| 5 | 349.3 | 86244 | 44,659 | 38,550 |
| 6 | 2,986.2 | 32783 | 16,666 | 14,414 |
| 7 | 193.7 | 42223 | 21,493 | 18,590 |
| 8 | -15.9 | 95066 | 49,398 | 42,635 |
| 9 | 510.6 | 41440 | 21,303 | 18,414 |

## 5. R01–R10 判定

| ID | 机制 | 判定 | 证据 |
|---|---|---|---|
| R01 | 外部快照 Q 未反映 dry-check 有效通量 | confirmed_for_audit_definition | 审计 V_face_mismatch_valid=249705.069 m3 （占输入 1.26e-04）；外部快照账本读的是原始 Q，未含 limiter 有效通量。 |
| R02 | dry-check 共享面两侧 limiter 系数不同（CUDA cell-local WDweight） | confirmed | 源码 cuda_boundary.cu::update_H 只对单元局部 qxptr/qyptr 缩放，不写回共享 Q；audit face_kernel 两侧使用各自 cell_w。E2 审计 V_drycheck_delta=289026.434 m3。 |
| R03 | negative depth clipping 的体积修正 | confirmed_but_tiny | V_negative_clip_correction=0.033178 m3 （占输入 1.67e-11），n_clip=110873。 |
| R04 | NoData drainage 计入 sink | confirmed_generic_but_not_E2 | E2 审计 V_nodata_drain=0、n_nodata=0；但合成 M01-B/M05-B 触发 NoData 泄漏（P23-04）。 |
| R05 | dynamic-rain 使用错误 dt | not_applicable_to_E2 | E2 无 dynamicrainfile；rainfall_uniform 用 solver.t 与当前 dt。 |
| R06 | FP32 reduction / ASCII 精度 | confirmed_small | 审计 V_all_fp64_last − V_all_fp32_last = -1.866 m3（末步）；ASCII precision=3 的快照储量与 FP64 有万分之一量级差，不是 4.6 Mm3 残差主因。 |
| R07 | .mass 统计的时间归一化/初始储量口径错误 | confirmed | stats.cpp Qout 恒 0；accumulate_mass 每步调用两次使 cumulative_time 双倍累加，Qerror 用累计时间归一化；ACC Qerror 末值 747.86。FV1 同样每步两次。 |
| R08 | Python 外部账本缺项/重复计量 | partially_confirmed | CPU Q 输出单位 m3/s 与 CUDA m2/s 不同（P23-04）；P22 外部账本用 .Qx/.Qy 面通量、对 CUDA 正确，但对 CPU 需 /dx。另有 P22 逐时外推 vs 审计逐内部步积分的口径差。 |
| R09 | CUDA 并行竞争/同步或索引错误 | unresolved | E2 CPU/CUDA 6 h 最大 Δh=2.28e-4 m，无 CUDA 专有质量误差证据；但 M01-B （NoData 洞）CUDA 980.65 m vs CPU 0、M04 2.87 m，说明 CUDA 的 wet/dry+NoData 路径与 CPU 结构性不同；未做 compute-sanitizer，不能判定为竞争错误。 |
| R10 | 外部 P22 残差与内部逐内部步账本口径不一致 | resolved_as_accounting_difference | 外部−内部残差差 -4621455 m³ 由五项口径差完全重构（重构误差 2.041e-04 m³）：solver 时钟积分窗、雨量/QVAR 采样约定（左矩形 vs 分段线性）、float32 雨量增量舍入（R11，863923 m³）、ASCII 储量精度、dry-check 修正仅入内部账本。这不是新的数值损失。把外部账本改到物理时间轴（Σdt 累计）并用审计的求解器实际源项后，诊断性 E_mass=0.000639（< 0.001 门限），但这依赖内部审计量且未经审查、与 PLAN23 正式质量口径不一致；按 §14.2 分支 A，不得据此宣布 S11 PASS，正式门禁未改。 |
| R11 | float32 H 累加使小雨量增量被舍入（rain_actual < rain_expected） | confirmed | Σ(V_rain_expected−V_rain_uniform_actual)=863922.6 m³，占输入 4.36e-04；逐步雨量增量 ~3e-7 m，在 H≈3.6 m 时仅为 float32 ulp(2.4e-7 m) 的 1.2 倍。 |

## 6. 与外部 P22 账本对照

- P22 外部残差：-4,617,613 m3；E_mass_wd=0.002315649294410173。
- 审计雨量 491,768,079 vs P22 496,001,704 (差 -4,233,625)；
- 审计点源 1,490,560,405 vs P22 1,498,088,228 (差 -7,527,823)；
- 审计边界净入流 -1,499,579,778 m³ (负=流出) vs P22 出流 1,506,200,454 m³ (差 6,620,676)。

## 7. 外部−内部残差分解（R10 归因）

- 外部 P22 残差 -4,617,613 m3（E_mass 0.002316）；内部 ΣR_step 3,842 m3（E_mass 1.938e-06）；差 -4,621,455 m3。
- solver 时钟末值 864000.24 s vs 物理积分时间 860171.38 s（漂移 3828.86 s，比值 0.995568448）。

| 项 | 差值 (m3) | 其中：时钟积分窗 | 其中：采样/定义 |
|---|---:|---:|---:|
| ASCII 储量 − 内部储量 | 230,289.5 | - | - |
| rain 外部−内部 | 4,233,624.7 | 2,198,057.3 | 2,035,567.4 |
| qin 外部−内部 | 7,527,822.9 | 6,638,855.7 | 888,967.1 |
| out 外部−内部 | 6,620,676.3 | 6,674,805.5 | -54,129.2 |
| V_drycheck_delta（仅内部账本） | 289,026.4 | - | - |
| V_negative_clip_correction | 0.033 | - | - |

- 重构：-4,621,455.407 m3，误差 2.041e-04 m3。
- 雨量采样再拆分：P22 分段线性 vs 求解器左矩形 1,171,645 m3；float32 增量舍入损失 863,923 m3（R11）。
- 结论：外部−内部残差差 -4621455 m³ 由五项口径差完全重构（重构误差 2.041e-04 m³）：solver 时钟积分窗、雨量/QVAR 采样约定（左矩形 vs 分段线性）、float32 雨量增量舍入（R11，863923 m³）、ASCII 储量精度、dry-check 修正仅入内部账本。这不是新的数值损失。把外部账本改到物理时间轴（Σdt 累计）并用审计的求解器实际源项后，诊断性 E_mass=0.000639（< 0.001 门限），但这依赖内部审计量且未经审查、与 PLAN23 正式质量口径不一致；按 §14.2 分支 A，不得据此宣布 S11 PASS，正式门禁未改。

## 8. 结论与保守性修复评估

- 不做物理修复（无单根因 patch 通过 M01–M06 的完整证据链）；本轮只登记已确认缺陷。
- 优先处理顺序：① R02 单面统一 limiter（需设计+回归）；② R07 `.mass` 报告口径；③ R08 跨 solver 单位归一；④ R11 float32 雨量舍入（float64 构建可消除）。
- **不得**通过改质量统计口径让 S11 通过；S11 仍 FAIL，S12/E1 锁定。
