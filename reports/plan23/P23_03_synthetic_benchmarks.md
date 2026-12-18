# P23-03 M01–M06 最小合成质量算例

- 状态：**diagnostic_pass**（diagnostic_only；仅为合成基准诊断，不进入正式门禁）
- 求解器：LISFLOOD-FP 8.3，ACC；CUDA audit 构建（`PLAN23_MASS_AUDIT` +
  `PLAN23_AUDIT_DIR`）与 CPU ACC 构建；float（`_NUMERIC_MODE=0`）。
- 全部算例 50 m 网格、独立目录、输入脚本生成并哈希登记；
  每内部步账本见 `runs/diagnostics/PLAN23/M*/input_cuda_acc_audit/plan23_mass_steps.csv`。

## 通过条件自检

| 检查 | 结果 | 细节 |
|---|---|---|
| M01-A storage drift | PASS | R=0.025331974029486982, V=2560000.02533 |
| M02-B rain ledger closed | PASS | R=-0.0004167773681752987 |
| M04-B drycheck triggered | PASS | dry=1230, clip=630 |
| M04-B face mismatch quantified | PASS | mismatch=112320.39585848535 |
| M05-B drain_nodata path separated | PASS | drain=28811971.235523373 |

## 逐算例结果

| 算例 | 内部步 | R_step 累计 (m³) | R_all 累计 (m³) | dry-check/clip 次数 | CUDA−CPU 最大水深差 (m) |
|---|---:|---:|---:|---:|---:|
| M01-A | 720 | 0.025332 | 0.025332 | 0/0 | 2e-05 |
| M01-B | 14255 | 0.393532 | 36.814685 | 16/0 | 980.652 |
| M01-C | 1403 | -0.003890 | -0.951275 | 14367/0 | 0.42376 |
| M02-A | 720 | 12.515648 | 12.515648 | 0/0 | 0 |
| M02-B | 720 | -0.000417 | -0.000417 | 0/0 | 0 |
| M02-C | 3600 | -0.854204 | -0.854204 | 0/0 | 0 |
| M03-A | 720 | -0.039123 | -0.039123 | 0/0 | 1e-05 |
| M03-B | 720 | 0.018622 | 0.018622 | 0/0 | 1e-05 |
| M03-C | 720 | -0.039123 | -0.039123 | 0/0 | 1e-05 |
| M03-D | 720 | 0.003021 | 0.003021 | 2616/0 | 0.00069 |
| M04-A | 538 | -0.000135 | -0.000135 | 0/1230 | 0 |
| M04-B | 538 | 0.016276 | 0.016276 | 1230/630 | 2.87278 |
| M04-C | 538 | 0.575767 | 0.575767 | 1230/630 | 2.87046 |
| M04-D | 538 | 0.070595 | 0.070595 | 1230/630 | 2.87191 |
| M05-A | 766 | -0.027342 | -0.041767 | 3060/0 | 3.13476 |
| M05-B | 764 | 0.013838 | -0.025674 | 11400/0 | 5.30988 |

说明：
- R_step 为有效 DEM 计算域账本残差（逐步累计）；R_all 为全存储数组账本残差。
- dry-check 次数、clip 次数为逐内部步计数；NoData 排水的体积在 audit CSV 的
  `V_nodata_drain` 列单独统计（m³）。
- M04-A（drycheckoff）与 M04-B/C/D（drychecking 开、DepthThresh 1e-3/1e-5/1e-4）
  均成功触发限幅/截断；CUDA 的单元局部 WDweight 使同一共享面两侧有效通量
  出现失配（`V_face_mismatch_valid`），这是 R02 的直接证据。
- M06（dynamic-rain）在当前 E2 配置中未启用（无 `dynamicrainfile`），按计划
  标记 `not_applicable_to_E2`；未为执行 M06 改动 E2 输入路径。
- CPU ACC 在相同输入下运行无 audit CSV；本表的 CUDA−CPU 最大水深差来自最终
  快照对比。更多 CPU/CUDA 对照见 P23-04。
- 结论：CUDA 与 CPU ACC 在**封闭/降雨/QVAR 路径**上质量账本闭合、结果一致
  （差值在数值精度量级）；但在**薄层湿干与 NoData 路径**上两者差异显著
  （M01-B 最大 Δh 980.65 m，M04-B/C/D 2.87 m，M05-A/B 3–5 m），
  不能笼统称为“一致”。dry-check 共享面失配是 CUDA ACC 局部 limiter 的真实
  离散修正机制（与 R02 一致），需在 P23-05 评估保守 limiter。
- **勘误（P23-04 复核）**：原稿将整体结论写成“CUDA 与 CPU ACC 一致”不准确；
  逐算例表已显示 M01-B/M04-B/M05-A 的大差异。E2 前 6 h/24 h 的 CUDA−CPU
  最大 Δh 为 2.28e-4 m / 2.83e-4 m，但该一致性不能外推到极端薄层/NoData 构图。
