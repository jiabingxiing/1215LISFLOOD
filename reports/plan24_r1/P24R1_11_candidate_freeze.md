# P24R1-11 候选集冻结与单因素比较矩阵

本报告只做**候选冻结与矩阵登记**；不启动模型、不改变正式门禁。同一对照组只改变一个主要因素。

## 1. C0–C3 矩阵

| case | HOO | corridor | gf3 | model_run | run_status | attribution |
|---|---|---|---|---|---|---|
| C0 | HOO-A（当前基线） | 当前基线 mask（corridor_12.5） | 新审计 GF-3 掩膜（P24R1-05） | 不重跑；复用 E2 基线 eval.json | reused | 基准对照：无新运行 |
| C1 | HOO-A/B/C 并列 | 当前基线 mask | 新审计 GF-3 掩膜 | 不重跑；仅从 E2 快照提取不同 HOO 序列 | extracted | 唯一改变因素 = HOO 观测算子（模型场相同） |
| C2 | 固定同一 HOO 集合（HOO-A） | topology candidate（corridor_topology_v1_12p5m） | 新审计 GF-3 掩膜 | E2 diagnostic-only replay（可选；需拓扑门禁通过） | eligible_not_run | 唯一改变因素 = 河槽走廊几何（参数/强迫/GF-3 不变） |
| C3 | 固定同一 HOO 集合（HOO-A） | topology candidate | 新审计 GF-3 掩膜 | E1 shadow candidate（需拓扑门禁通过 + 前置条件） | eligible_not_run | 唯一改变因素 = 河槽走廊几何（冻结 E2 参数/强迫/边界不变） |

**说明**：C2/C3 的拓扑候选只有在拓扑门禁通过（shortcut=0、主槽连续、真实汇流保留、collision 显式）后才允许运行；当前门禁状态：`found at data/processed/plan24_r1/P24R1_09_topology_gate.json passed=True`。

## 2. 版本化输入（SHA256）

| name | exists | sha256 |
|---|---|---|
| hoo_candidates_gpkg | True | 4239f3c47dd2a222… |
| hoo_candidate_metrics | True | 50774464b61b5661… |
| hoo_station_timeseries | True | 70a167a00cca6f82… |
| hoo_section_flux | True | e4580f5b1314ccd3… |
| station_decision_register | True | 5b0c991fec6b5e0a… |
| baseline_corridor_12p5m | True | a2bcfd662e117fd7… |
| baseline_centerline_12p5m | True | c759fc6ce1af26a4… |
| baseline_width_12p5m | True | 51edcab8518440ac… |
| gf3_common_valid | True | e91201d88a2476da… |
| gf3_0824_primary | True | 0164c07f6356b78f… |
| gf3_new_primary | True | 647e3aa4c48330a4… |
| topology_corridor_v1 | True | ec801b2460af444d… |
| topology_segment_id | True | 8ab169acd1304b8b… |
| topology_collision | True | c7e943d013ad0cd1… |
| topology_graph_edges | True | 5c7c8f48bf507c38… |
| burn_candidate_12p5m | True | abd63ce88462793c… |
| burn_candidate_50m | True | fb9890201c097cef… |
| e2_baseline_manifest | True | 2a948a06825783ac… |
| e2_baseline_eval | True | d9ec2cf4b0cd4fcc… |
| e1_shadow_baseline_run_manifest | True | 8fed1c2a07be0ceb… |
| e1_shadow_full_baseline_run_manifest | True | e646d18acadb8f32… |
| e1_shadow_full_baseline_manifest | True | f14d42d5c2c8a2ce… |
| e1_shadow_full_spinbase_run_manifest | True | 6aff679233792ba6… |
| e1_shadow_full_spinbase_manifest | True | 04748970092cca73… |

完整哈希见 `P24R1_11_candidate_versions.json`。

## 3. E1 shadow baseline 状态

- `E1_SHADOW_BASELINE`：`runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base`（eval 存在：True）— 冻结 E2 参数诊断（当前 builder 地形/糙率/144h 预热，**不是**原 E1）。
- `E1_SHADOW_FULL_BASE`：`runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base`（run_manifest 存在：True）— PLAN §P24R1-06 第 5 条定义的完整 baseline：旧 builder 聚合原始地形/糙率 + 冻结 E2 参数 + 原始 E1 边界/降雨/初场（未做 144h 稳态预热）。
- `E1_SHADOW_FULL_SPINBASE`：`runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_SPINBASE/base`（run_manifest 存在：True）— 同上但初场为 144h 稳态预热末态；与 E1_SHADOW_FULL_BASE 只差初场，用于检查初场影响。
- 注意：完整 baseline 保留原始初场（不预热）；如果要求‘原始地形+冻结参数+144h 预热’，需另跑对照；本轮未做。
- C2/C3 拓扑候选已满足几何门禁（gate passed=True），但本轮未运行模型；若后续运行，须仅改变 corridor 几何，其余参数/强迫/边界冻结，并保存 solver hash/输入 hash/GPU/日志。

## 4. 结论

- C0/C1 可复用已有 E2 快照与 HOO 提取结果，无需重跑；
- C2/C3 因拓扑门禁尚未通过而不运行（不满足“一次只改一个因素 + 拓扑门禁”的前提）；
- 因此本轮没有 E2/E1 的 topology-candidate 运行结果；这是**有意的门禁停止**，不是遗漏。
