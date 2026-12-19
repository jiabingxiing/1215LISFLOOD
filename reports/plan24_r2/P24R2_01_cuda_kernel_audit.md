# P24R2-01 CUDA ACC 数值内核复核（R02 / R09）

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`（判定项全部通过）；生产二进制路径的闭域守恒/共享面记账：**未通过——R02 在 GPU 上复现**（薄水膜/干湿邻接算例凭空产生水体）。按计划第 7 条处置：修复以独立补丁提交（0001/0002，隔离构建，生产二进制未覆盖），回归测试与小域 CPU/GPU 对照已做；生产二进制保持冻结，物理对照用生产二进制主矩阵 + 修复二进制稳健性矩阵（见 §9）。
2. **实际执行命令与退出码：** `bash scripts/plan24_r2/24r2_01_build_solver_fixes.sh`（rc=0）；`bash scripts/plan24_r2/24r2_01_sanitizer_env.sh`（rc=0）；`.venv/bin/python scripts/plan24_r2/24r2_01_kernel_audit.py`（rc=0；GPU 2，运行前读取 nvidia-smi）；`.venv/bin/python -m pytest tests/plan24_r2 -q`（见第 6 项）。
3. **代码与配置变更：** `models/patches/plan24_r2/0001-acc-zero-init-dt-field.patch`（dt_field 零初始化）、`0002-acc-face-unique-drycheck-limiter.patch`（逐面唯一 dry-check limiter，系数公式=CPU `util.cpp::DryCheck`）、`scripts/plan24_r2/24r2_01_build_solver_fixes.sh`、`24r2_01_sanitizer_env.sh`、`24r2_01_kernel_audit.py`；`.gitignore` 增加 `models/lisflood-fp-8.3-p24r2/`、`models/build-plan24r2-*/`。未修改任何正式配置、阈值、测站或观测口径。
4. **正式文件未改证明：** 生产二进制 `models/lisflood-fp-8.3/build/lisflood` SHA-256 `e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`（与 P24R2_BASELINE_LOCK 一致）；生产源码目录只读；隔离源码树基线与生产源码 4 个关键文件逐位一致（`base_tree_equals_prod_source`）。
5. **输入/输出 SHA-256：** 二进制、补丁、算例输入与逐变体输出哈希见 `manifests/plan24_r2/P24R2_01_kernel_manifest.json`；算例输入哈希见 `P24R2_01_drywet_cases.csv`；sanitizer 工具哈希见 `runs/plan24_r2/P24R2_01_sanitizer_tool/tool.sha256`。
6. **测试：** 新增 `tests/plan24_r2/test_kernel_audit.py`（存储输出回归：闭域守恒、修复 A 与生产逐位一致、补丁静态检查、修复二进制 CPU 对照）；结果见 `P24R2_test_output.txt`（P24R2-11 汇总）。
7. **量化结果：** 干湿算例 22 个 × 5 个二进制；生产二进制在 9 个闭域算例不守恒（最大凭空增水 327790 m³）；修复 AB 在全部闭域算例守恒；修复 A 与生产逐位一致；E2 6 h：修复 AB 与生产逐位一致、与 CPU 的 max|Δh| 复现 PLAN23 的 2.320e-04 m；sanitizer：memcheck/synccheck 0 错误，initcheck 生产 2 → 修复后 0。
8. **证据等级：** `OBSERVED`（GPU 实跑与 sanitizer）、`REPRODUCED`（PLAN23 回归值逐项复现）、`DIAGNOSTIC`（修复二进制对照）。
9. **未解决问题：** 见 §10（生产二进制 R02 未替换；CPU/GPU 时间步序列不同；racecheck 空真；DepthThresh 门控差异；NoData 路径差异）。
10. **下一步允许性：** 允许进入 P24R2-02（修复已验证；候选结论须同时给出修复二进制稳健性矩阵）。

## 1. 静态定位（当前源码，不引用旧行号）

- R02 实现：`models/lisflood-fp-8.3/source/cuda/cuda_boundary.cu` `update_H` 第 [219] 行；单元局部 `WDweight = -cv / dV` 第 [251] 行；仅缩放西/南出流面的本地副本：第 [252, 255] 行；负值裁剪第 [261] 行。文件 SHA-256 `623f028bc40e8e88…`。
- CPU 参照 `util.cpp::DryCheck` 第 [17] 行（串行、就地写回共享 Q；只检查 h>DepthThresh 的格）。
- R09（竞争/索引）：`dt_field` 分配第 [68] 行，源码中无零初始化（memset 行数 0）；读取点 `cuda/acc/cuda_acc_solver.cu::update_dt_per_element`。
- 补丁：0001 SHA `8eda5ea680e9c713…`（memset 行 [12]）；0002 SHA `9a32f7ea03b0bf09…`（limiter_coeff 行 [36]，face_set_x [105]，face_set_y [138]，删除原 WDweight 行 [184, 215, 216, 217, 218, 219]）；两补丁可顺序应用到基线：True；基线树==生产源码：{'cuda/cuda_boundary.cu': True, 'cuda/cuda_solver.templates.cu': True, 'util.cpp': True, 'cuda/acc/cuda_acc_solver.cu': True}。

## 2. 干湿邻接测试配置

全部算例为闭域（N7 除外：FREE 出口）合成小域，`output_precision=6`；每个算例用 CPU 生产、GPU 生产、修复 A、修复 AB、PLAN23 audit 五个二进制运行同一输入。

| 算例 | 网格 | 邻接类型 | 说明 |
|---|---|---|---|
| N1_drywet_interior | 40×40 | 干/湿 + 湿/干（单元内部共享面；块内部） | 单个 2 mm 薄水膜格 (20,20)，陡坡向东：出流体积>>储量，触发 limiter；四个内部面均为干湿界面 |
| N2_block_edge | 40×40 | 干/湿 + 湿/干（西、北面正好在 16×16 GPU 块边界） | 薄水膜格 (16,16)：西面 col15|16、北面 row15|16 为线程块边缘 |
| N3_domain_boundary | 40×40 | 域边界 + 数组边界（首/末行列） | 四个角/边上的薄水膜格 (0,0),(0,20),(39,39),(39,0)：域边界面与首末索引 |
| N4_wetwet_drydry | 40×40 | 湿/湿（不触发 limiter）+ 干/干 | 0.5 m 厚水带 col10–19 在 3 m/格 陡坡上向东流动：内部为湿/湿面，前端格排干触发 limiter |
| N4b_wetwet_thresh0 | 40×40 | 湿/湿 + 干/干（depththresh=1e-9） | N4 同输入，depththresh=1e-9：区分 R02 与 DepthThresh 门控语义差 |
| N5_chain_block_edge | 40×40 | 链式抽干（跨 col15|16 块边缘） | 8 格 2 mm 薄水带 col12–19：上游限制逐格向上传播（多轮迭代） |
| N6_checkerboard | 40×40 | 干/湿、湿/干、干/干、湿/湿 同时存在 | 棋盘格薄水膜：四种邻接类型在全域同时出现 |
| N8_rain_on_dry | 40×40 | 干→湿（降雨润湿，无初始水） | 全域初始干 + 均匀降雨 36 mm/h 持续 600 s：干湿前缘由降雨生成 |
| S1_sanitizer_min | 34×34 | sanitizer 最小输入（20 步） | 34×34、200 s、dt=10 s：仅用于 compute-sanitizer |
| N7_free_outlet | 40×40 | 域边界出流面（FREE 出口）+ 干/湿 | 0.02 m 薄水带 col0–2 缓坡向东，东边界 rows10–29 为 FREE 出口：出口面限制 |

PLAN23 M01–M05 最小合成算例（输入复制自 `runs/diagnostics/PLAN23/<M>`，run.par 取 audit 版）同法复跑；输入哈希见 `P24R2_01_drywet_cases.csv`。

## 3. 正性与闭域体积守恒

判定：求解器逐 massint 自报的 `Vol`，闭域须 `|V(t)−V0(start.wd)−累计降雨| ≤ max(1e-3 m³, 1e-4·V)`（float32 统计噪声）；降雨记录间按求解器口径线性插值；降雨算例改为与 CPU 的偏差之差 ≤ 同一容差（时序口径在 CPU/GPU 间抵消）。快照外部复算（k≥1、相对 `start.wd` 真实初值）列在 `P24R2_01_kernel_matrix.csv` 作对照。开域、含 NoData、drycheckoff 的算例记 N/A。

| 算例（类别） | CPU | GPU 生产 | 修复 A | 修复 AB | 生产最大偏差 (m³) | 修复 AB 最大偏差 (m³) | 生产 audit 面失配 (m³) | 生产 dry-check 增水 (m³) |
|---|---|---|---|---|---:|---:|---:|---:|
| N1_drywet_interior (CLOSED) | PASS | FAIL | FAIL | PASS | 1.501e+05 | 0 | 8.731e+04 | 1.501e+05 |
| N2_block_edge (CLOSED) | PASS | FAIL | FAIL | PASS | 1.501e+05 | 0 | 8.731e+04 | 1.501e+05 |
| N3_domain_boundary (CLOSED) | PASS | FAIL | FAIL | PASS | 3.278e+05 | 0 | 1.437e+05 | 3.278e+05 |
| N4_wetwet_drydry (CLOSED) | PASS | FAIL | FAIL | PASS | 1.987e+05 | 0 | 5.251e+04 | 1.987e+05 |
| N4b_wetwet_thresh0 (CLOSED) | PASS | FAIL | FAIL | PASS | 1.987e+05 | 0 | 5.251e+04 | 1.987e+05 |
| N5_chain_block_edge (CLOSED) | PASS | FAIL | FAIL | PASS | 2.899e+05 | 0 | 1.498e+05 | 2.899e+05 |
| N6_checkerboard (CLOSED) | PASS | FAIL | FAIL | PASS | 1.438e+04 | 0 | 3107 | 1.438e+04 |
| N8_rain_on_dry (CLOSED) | PASS | PASS | PASS | PASS | 0 | 0 | 0 | 0 |
| N7_free_outlet (OPEN) | N/A_OPEN | N/A_OPEN | N/A_OPEN | N/A_OPEN | — | — | 0 | 0 |
| M01-A (CLOSED) | PASS | PASS | PASS | PASS | 0 | 0 | 0 | 0 |
| M01-B (NODATA) | N/A_NODATA | N/A_NODATA | N/A_NODATA | N/A_NODATA | — | — | 0 | 3.922e+07 |
| M01-C (NODATA) | N/A_NODATA | N/A_NODATA | N/A_NODATA | N/A_NODATA | — | — | 15.1 | 5.609e+07 |
| M02-A (CLOSED) | PASS | PASS | PASS | PASS | 59.2 | 59.2 | 0 | 0 |
| M02-C (CLOSED) | PASS | PASS | PASS | PASS | 52.32 | 52.32 | 0 | 0 |
| M03-A (OPEN) | N/A_OPEN | N/A_OPEN | N/A_OPEN | N/A_OPEN | — | — | 0 | 0 |
| M03-C (OPEN) | N/A_OPEN | N/A_OPEN | N/A_OPEN | N/A_OPEN | — | — | 0 | 0 |
| M03-D (OPEN) | N/A_OPEN | N/A_OPEN | N/A_OPEN | N/A_OPEN | — | — | 0 | 1.163e+05 |
| M04-A (DRYCHECKOFF) | N/A_DRYCHECKOFF | N/A_DRYCHECKOFF | N/A_DRYCHECKOFF | N/A_DRYCHECKOFF | — | — | 0 | 0 |
| M04-B (CLOSED) | PASS | FAIL | FAIL | PASS | 2.174e+05 | 0 | 1.123e+05 | 2.174e+05 |
| M04-C (CLOSED) | PASS | FAIL | FAIL | PASS | 2.174e+05 | 0 | 1.123e+05 | 2.174e+05 |
| M05-A (NODATA) | N/A_NODATA | N/A_NODATA | N/A_NODATA | N/A_NODATA | — | — | 0.3808 | 1.245e+06 |
| M05-B (NODATA) | N/A_NODATA | N/A_NODATA | N/A_NODATA | N/A_NODATA | — | — | 0.5561 | 1.212e+07 |

N/A 算例的末体积（求解器自报）与 CPU 之比：N7_free_outlet/gpu_prod 1.0000；N7_free_outlet/gpu_fixAB 1.0000；M01-B/gpu_prod 16.5643；M01-B/gpu_fixAB 1.0000；M01-C/gpu_prod 1.0112；M01-C/gpu_fixAB 1.0106；M03-A/gpu_prod 1.0000；M03-A/gpu_fixAB 1.0000；M03-C/gpu_prod 1.0000；M03-C/gpu_fixAB 1.0000；M03-D/gpu_prod 1.0009；M03-D/gpu_fixAB 1.0009；M04-A/gpu_prod 1.0000；M04-A/gpu_fixAB 1.0000；M05-A/gpu_prod 2.3088；M05-A/gpu_fixAB 1.0000；M05-B/gpu_prod 1.0994；M05-B/gpu_fixAB 1.0002。M04-A（drycheckoff，负面对照）CPU/GPU 均不守恒是预期行为；M01-B/C、M05 含 NoData 单元，水进入 NoData 的记账 CPU/GPU 本就不同（PLAN23 已记录）。

NaN/Inf/负水深：全部算例 × 全部二进制均为 0（`no_nan_inf`=True，`no_negative_depth`=True）。快照无负值是因为 `h<0` 裁剪属于既有格式步骤；裁剪所“造”的水在 audit 列以 `V_negative_clip_correction` 单列（例如 M04-B 生产 0.34 m³、N3 0.0047 m³），不以此掩盖守恒失败。

**结论：** 生产二进制在全部 9 个触发限流的闭域算例（N1–N6、N4b、M04-B/C）上不守恒，凭空增水可达初始体积的 3×10⁴ 倍（N1：5 → 150,055 m³）；在开域/NoData 类算例 M05-A/B 上末体积为 CPU 的 2.31/1.10 倍（修复 AB：1.000/1.0002）。机制与 R02 一致：单元只缩放本地通量副本且只处理西/南出流面，东/北出流面无人限制，邻格仍用未限通量记账。N2（16×16 线程块边缘）与 N1（块内）结果相同 → 未发现块边缘特有的索引/竞争错误；N3（域边界/数组边界）与内部机制相同。修复 AB 在全部闭域算例守恒；N2、N3、M04-C 与 CPU 逐位一致。

## 4. 共享面通量反对称性

audit 二进制（PLAN23 v3，SHA `7290c6cd…`）逐记录统计内部共享面两侧有效通量不等所产生的净差（`V_internal_face_mismatch`）与 dry-check 增水（`V_drycheck_delta`）。生产二进制：N1 87,307 m³、N3 143,694 m³、N5 149,763 m³、N6 3,107 m³、M04-B/C 112,320 m³、M05-A 1.24×10⁶、M05-B 1.21×10⁷ m³；无限流触发的算例（N7、N8、M01-A、M02、M03-A/C、M04-A）为 0；M03-D（开域 QVAR）面失配 0 但 dry-check 增水 1.16×10⁵ m³。修复二进制没有 audit 插桩，其守恒性由第 3 节体积账本证明。

## 5. compute-sanitizer（2025.2.1.0，最小输入 S1：34×34、200 s、2 个薄水膜格）

| 二进制 | memcheck | racecheck | initcheck | synccheck |
|---|---|---|---|---|
| 生产 | ERROR SUMMARY: 0 errors | RACECHECK SUMMARY: 0 hazards displayed (0 errors, 0 warnings) | ERROR SUMMARY: 2 errors | ERROR SUMMARY: 0 errors |
| 修复 AB | ERROR SUMMARY: 0 errors | RACECHECK SUMMARY: 0 hazards displayed (0 errors, 0 warnings) | ERROR SUMMARY: 0 errors | ERROR SUMMARY: 0 errors |

- 应用均跑完主循环（`loop time` 行存在）；日志 `reports/plan24_r2/P24R2_01_sanitizer/*.log`。
- initcheck（生产）：2 处 `Uninitialized __global__ memory read`，均在 `cuda_acc_solver.cu:121 update_dt_per_element`、线程 (8,8)/(9,9)（=S1 的两个湿格）→ 首步读取未初始化的 `dt_field`。实际无害（新分配显存为 0，首步按 `initial_tstep`），但属真实缺陷，补丁 0001 修复后为 0。此前在 M04-B 上同一问题报 180 处（湿格数更多），同一来源。
- racecheck 0 hazards：**仅覆盖共享内存**；ACC 内核不使用共享内存，因此该结果为空真，不能作为全局内存竞争不存在的证明。全局内存面的竞争/索引风险由第 3、6 节的逐位与守恒测试间接覆盖（结论限于“本轮测试未复现”）。
- 系统 compute-sanitizer 2022.4.1 在本机因注入库分目录且缺 `TreeLauncherSubreaper` 助手无法运行（上一轮 exit 13 的真实原因，与有无 GPU 无关）；本 WP 用 PyPI `nvidia-cuda-sanitizer-api-cu12==12.9.79` 组装私有目录解决，未改系统、未改项目 .venv。

## 6. CPU / GPU 对照

`max|Δh|` 取全部快照、有效单元（NoData 单元单独统计，CPU/GPU 对 NoData 单元的输出表示本就不同）。

| 算例 | 生产 vs CPU | 修复 AB vs CPU | 生产末快照 | PLAN23 P23-04 末快照 | 复现 |
|---|---:|---:|---:|---:|---|
| N1_drywet_interior | 2.166 | 1e-06 | — | — | — |
| N2_block_edge | 1.68 | 0 | — | — | — |
| N3_domain_boundary | 4.337 | 0 | — | — | — |
| N4_wetwet_drydry | 1.031 | 1.037 | — | — | — |
| N4b_wetwet_thresh0 | 1.031 | 1.037 | — | — | — |
| N5_chain_block_edge | 2.882 | 0.001754 | — | — | — |
| N6_checkerboard | 0.02665 | 0.01166 | — | — | — |
| N8_rain_on_dry | 0 | 0 | — | — | — |
| N7_free_outlet | 0 | 0 | — | — | — |
| M01-A | 2e-05 | 2e-05 | 2e-05 | 2e-05 | True |
| M01-B | 0.01302 | 0.01383 | 980.652 | 980.652 | True |
| M01-C | 0.05083 | 0.1027 | 0.42376 | 0.42376 | True |
| M02-A | 0 | 0 | 0 | 0 | True |
| M02-C | 0 | 0 | 0 | 0 | True |
| M03-A | 1e-05 | 1e-05 | 1e-05 | 1e-05 | True |
| M03-C | 1e-05 | 1e-05 | 1e-05 | 1e-05 | True |
| M03-D | 0.00069 | 0.00069 | 0.00069 | 0.00069 | True |
| M04-A | 0 | 0 | 0 | 0 | True |
| M04-B | 2.873 | 0.00078 | 2.87278 | 2.87278 | True |
| M04-C | 2.87 | 0 | 2.87046 | 2.87046 | True |
| M05-A | 0.01212 | 0.00971 | 3.13476 | 3.13476 | True |
| M05-B | 0.01139 | 0.00971 | 5.30988 | 5.30988 | True |

- 回归：生产二进制的 CPU/GPU 差异与 PLAN23 P23-04 逐项一致（`cpu_gpu_regression_vs_plan23`=True）。
- 修复 A 与生产逐位一致（全部算例）：True；A0（原样重建）输出与生产一致、二进制哈希不同。
- 修复 AB 把限流主导算例的 CPU/GPU 差距从米级降到毫米级（M04-B 2.87 → 0.0008 m，N5 2.88 → 0.002 m，M05-A 3.13 → 0.01 m），N2/N3/M04-C 逐位一致；残余差异不要求消失，原因是 CPU 与 GPU 的时间步序列不同（如 N4：CPU 恒 8.487 s，GPU 首步 20 s 后约 6.6 s），且 CPU DryCheck 串行顺序相关（N6 棋盘）。N4b 把 depththresh 降到 1e-9 后 CPU 结果不变，说明 N4 的差异不来自 DepthThresh 门控，主要是时间步序列不同。体积守恒是必须一致的量，已一致。
- 未修复的既有差异：NoData 路径（M01-B：NoData 单元输出表示不同；M01-C 有效单元 0.10 m）与 PLAN23 相同，不属于 R02/R09，E2 模型域内无 NoData 单元（见 §10）。

## 7. E2 冻结输入 6 h 对照

- CPU 参照：PLAN23 `P23_C04E2_cpu_acc_2e5f0ba_20261218T083400`（求解器输入与 C0 逐位一致：True；run.par 仅差 `cuda` 行：True）。
- 生产 GPU vs CPU：max|Δh| = 0.000232 m（PLAN23：2.320000e-04；复现=True），RMSE 2.05e-06 m。
- 修复 AB vs CPU：max|Δh| = 0.000232 m；修复 AB vs 生产：逐位一致 = True（13 个快照，0 个单元不同）。即 E2 前 6 h 干检查未触发任何改变 H 的限流；全事件差异在 P24R2-02 的 C0-FIXAB 运行中给出。

## 8. 修复补丁（独立提交，生产二进制未覆盖）

- 修复提交：`da2456e PLAN24 R2 P24R2-01（数值修复，隔离提交）: CUDA ACC 逐面唯一 dry-check limiter（0002）与 dt_field 零初始`（补丁 0001/0002 与隔离构建脚本同一提交，不含任何地理/物理参数改动）。
- 0001：`DynamicTimestepACC` 构造后 `cudaMemset(dt_field, 0, …)`。数值中性（与生产逐位一致）。
- 0002：逐面唯一 limiter。每个面只有一个有效通量 `g·q`，两侧单元共用：逐格算 CPU DryCheck 同一权重（首轮 `c=−cv/dV` 用原算术；之后 `c=cv/(outflow−inflow)`，入流已按上游系数缩减），写入该格全部出流面；CPU 的串行顺序传播改为迭代（上限 `P24R2_MAX_REFINE=4096`，无系数下降即停）。无格触发限流时系数全为 1，`update_H` 与原内核算术相同。
- 构建：隔离源码树 `models/lisflood-fp-8.3-p24r2`（基线 = 生产源码状态 `lisflood-fp-8.3-p23@7ab2474`）→ `models/build-plan24r2-acc-{A0,A,AB}`；cmake 选项与 PLAN23 相同（sm_90、Release、float）。
- **更正记录（如实保留）：** 本 WP 内修复 AB 经三次构建。v1（SHA `249d41da…`）单遍逐面权重在链式抽干算例仍不守恒；v2（`70f496fe…`）加入迭代后 x 向守恒，但 y 面系数索引与求解器原生布局错一行，N3/N6 残留造水，被本轮矩阵发现；v3（`f79f719b…`，本报告全部结果）改正索引并把传播公式改为 CPU 同一净亏缺权重。v1/v2 的任何结果未进入任何物理对照。

## 9. 对后续工作包的含义

- 生产二进制保持冻结（P24R2-02 的 C0 必须用它复现）；所有候选的主矩阵用生产二进制，另跑同输入的 `-FIXAB` 稳健性矩阵（预注册于 `P24R2_experiment_registry.json`）。
- 任何几何/糙率结论若在 `-FIXAB` 下改变，必须降级为“依赖 R02 的数值伪影”。
- 本 WP 的数值修复与后续地理/物理参数改动分开提交。

## 10. 未解决风险与结论边界

1. 生产二进制 R02 仍在（薄水膜/干湿邻接格的东/北出流无人限制）；E2 全事件 dry-check 触发 557,572 次（PLAN23），前 6 h 不改变 H；全事件影响量以 P24R2-02 的 C0 vs C0-FIXAB 为准。
2. racecheck 对 ACC 为空真；全局内存竞争“本轮测试未复现”，不能写成“不存在”。
3. CPU/GPU 在限流主导算例上不逐位一致：时间步序列不同 + CPU DryCheck 串行顺序相关（既有行为，未改）；E2 6 h 差异 2.3e-4 m 与 PLAN23 相同。
4. NoData 路径差异（M01-B/C）与 PLAN23 相同，未处理；E2 域内 DEM 无 NoData（P24R2-02 核对）。
5. 修复 0002 的迭代上限 4096：极端长链单步内未收敛时残留负值仍由既有裁剪处理（本矩阵未出现）。
