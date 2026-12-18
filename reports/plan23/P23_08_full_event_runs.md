# P23-08 冻结 E2 全事件对照运行

- 状态：**diagnostic_pass**（diagnostic_only）
- 所有运行 manifest 补齐为 `plan23_run_manifest.json`（见各运行目录）。
- 未改写/覆盖任何已有运行；未写正式门禁。

## 候选与状态

| 候选 | 状态 | 说明 |
|---|---|---|
| E2_ACC_ORIGINAL_DIAGNOSTIC | 参照/未执行 | runs/E2/50m-s11best-imerg（原二进制基线，未重跑） |
| E2_ACC_AUDIT_ONLY | 已执行 | P23_E2AUDIT_full240h_v3（audit v2：50 列账本 + 事件 + final H；与基线相同输入，快照与 res.mass 逐字节一致） |
| E2_FV1_DIAGNOSTIC | 已执行 | P23_S07E2_fv1_5d9b579e_20261218T084800_full |
| E2_ACC_FIX_Rxx | 参照/未执行 | 未执行——P23-05 未给出通过 M01–M06 的单根因修复 patch |
| E2_ACC_OUT_B | 已执行 | P23_OUTB_cuda_acc_e076598c_20261218121500（P23-09 扩展域；诊断对照，不作为候选） |

## 运行清单

| run_id | solver | exit | 快照 | audit CSV | 输入=基线 |
|---|---|---:|---:|---:|---:|
| P23_E2AUDIT_full240h_v3 | cuda_acc_audit_v2 | 0 | 481 | True | True |
| P23_E2AUDIT_short6h_v3 | cuda_acc_audit_v2 | 0 | 13 | True | True |
| P23_E2AUDIT_short6h_p6_v3 | cuda_acc_audit_v2 | 0 | 13 | True | True |
| P23_C04E2_cuda_acc_24h_v3 | cuda_acc_audit_v2 | 0 | 49 | True | True |
| P23_E2AUDIT_full240h_v2 | cuda_acc_audit | None | 481 | True | True |
| P23_E2AUDIT_full240h | cuda_acc_audit | None | 481 | True | True |
| P23_E2AUDIT_short6h | cuda_acc_audit | None | 13 | True | True |
| P23_E2AUDIT_short6h_p6 | cuda_acc_audit | None | 13 | True | True |
| P23_C04E2_cpu_acc_2e5f0ba_20261218T083000 | cpu_acc | 255 | 0 | False | True |
| P23_C04E2_cpu_acc_2e5f0ba_20261218T083400 | cpu_acc | 0 | 13 | False | True |
| P23_C04E2_cpu_acc_2e5f0ba_20261218T083500 | cpu_acc | 143 | 4 | False | True |
| P23_C04E2_cpu_acc_2e5f0ba_20261218T104500 | cpu_acc | 0 | 49 | False | True |
| P23_C04E2_cuda_acc_0efa279d_20261218105000 | cuda_acc_audit | 0 | 49 | True | True |
| P23_S07E2_fv1_5d9b579e_20261218T084500 | cuda_fv1 | 0 | 13 | False | True |
| P23_S07E2_fv1_5d9b579e_20261218T084800_full | cuda_fv1 | 0 | 481 | False | True |
| P23_OUTA_cuda_acc_e076598c_20261218121500 | cuda_acc | 0 | 481 | False | False |
| P23_OUTB_cuda_acc_e076598c_20261218121500 | cuda_acc | 0 | 481 | False | False |
| P23_OUTBR_cuda_acc_e076598c_20261218130000 | cuda_acc | 0 | 481 | False | False |

## 输入一致性说明

- `inputs_identical_to_baseline` 中，OUT-A/OUT-B 为 False 属设计预期（P23-09 扩展域：dem/manning/startfile/rain 均来自独立扩展目录），它们不参与 `all_core_inputs_identical_all_runs` 的判定。

## 基线复现校验

- `res-0000.wd`: 与 P22 基线逐字节相同 = **True**
- `res-0001.wd`: 与 P22 基线逐字节相同 = **True**
- `res-0100.wd`: 与 P22 基线逐字节相同 = **True**
- `res-0240.wd`: 与 P22 基线逐字节相同 = **True**
- `res-0300.wd`: 与 P22 基线逐字节相同 = **True**
- `res-0480.wd`: 与 P22 基线逐字节相同 = **True**
- `res.mass`: 与 P22 基线逐字节相同 = **True**
- audit v2 全 240 h 运行（`P23_E2AUDIT_full240h_v3`）与基线 `runs/E2/50m-s11best-imerg` 的 `res-*.wd`/`res.mass` 逐字节一致，确认 v2 插桩非侵入。
- **已知限制**：`P23_E2AUDIT_full240h_v3` 与 `P23_E2AUDIT_short6h_v3` 于 16:48–16:49 启动，audit 二进制在 16:51:53 因最后一步 `dt_next` 回退逻辑被重建；运行目录未保存当时二进制哈希，故这两个 manifest 的 `solver_binary.sha256=null`、`run_binary_sha256_known=false`，并给出 `current_build_sha256=7290c6cd…`。已用当前二进制复现 short6h_v3：`res-*.wd`/`res.mass` 逐字节一致，账本仅差 float32 atomicAdd 归约噪声（ΣR 差 <1e-6 m³）；full v3 的 481 个快照与 `res.mass` 与基线逐字节一致。`short6h_p6_v3`、`24h_v3` 在重建后运行，二进制哈希已知。

## 补丁可复现性

- `models/patches/plan23/0001-stepwise-mass-audit.patch`：audit v1（`fcfa365`，39/40 列账本），在 P23 baseline（`7ab2474`）上 `git apply` 通过。
- `models/patches/plan23/0002-audit-v2-fields-events.patch`：v1→v2 增量（50 列账本、§6.3/§6.4 全字段、事件、cells、final H、C++ 汇总），在 `fcfa365` 上 `git apply` 通过；两级叠加后 `source/` 与 `f3bc11a` （运行所用工作树）逐字节相同。
- 0001 SHA256 `048b3f4dfedcbd17d0ae76145134830ae5f1715d335fe7b4b145b23b645bbd70`；0002 SHA256 `24f216b2c857263e1d7d5247612138c207616af9433f4aa3c36cd86e28597a94`。
- audit v2 二进制 SHA256 `7290c6cd73fefe0b21e5cb6836140cddf069eaec379cbad614a9d87035f69a16`；生产二进制未变 `e076598c…`。

## 结论

- `P23_E2AUDIT_full240h_v3`（audit v2）的键快照与 `res.mass` 与基线byte-identical，证明 audit instrumentation 非侵入。
- FV1 同输入已跑完 240 h；结果见 P23-07（不建议切换）。
- 由于没有已证实的单根因修复 patch，未生成 E2_ACC_FIX_Rxx。
- 唯一可进入下一步的是质量口径/边界单位等记账修正，不是物理修复。
