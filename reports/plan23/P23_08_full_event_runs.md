# P23-08 冻结 E2 全事件对照运行

- 状态：**diagnostic_pass**（diagnostic_only）
- 所有运行 manifest 补齐为 `plan23_run_manifest.json`（见各运行目录）。
- 未改写/覆盖任何已有运行；未写正式门禁。

## 候选与状态

| 候选 | 状态 | 说明 |
|---|---|---|
| E2_ACC_ORIGINAL_DIAGNOSTIC | 参照/未执行 | runs/E2/50m-s11best-imerg（原二进制基线，未重跑） |
| E2_ACC_AUDIT_ONLY | 已执行 | P23_E2AUDIT_full240h_v2（与基线相同输入，逐字节快照一致） |
| E2_FV1_DIAGNOSTIC | 已执行 | P23_S07E2_fv1_5d9b579e_20261218T084800_full |
| E2_ACC_FIX_Rxx | 参照/未执行 | 未执行——P23-05 未给出通过 M01–M06 的单根因修复 patch |
| E2_ACC_OUT_B | 已执行 | P23_OUTB_cuda_acc_e076598c_20261218121500（P23-09 扩展域；诊断对照，不作为候选） |

## 运行清单

| run_id | solver | exit | 快照 | audit CSV | 输入=基线 |
|---|---|---:|---:|---:|---:|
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

## 补丁可复现性

- `models/patches/plan23/0001-stepwise-mass-audit.patch` 已按 CRLF 源码重新生成（原版本因 patch 内为 LF、树内为 CRLF 无法 `git apply`）。
- 校验：在 `models/lisflood-fp-8.3-p23` 的 HEAD（P23 baseline）上 `git apply --check` 通过，且应用后 `source/` 与运行所用工作树逐字节相同；重新构建的二进制 SHA256 仍为 `0efa279d…`（未变）。
- 各 run manifest 的 `patch_hash` 已同步为 `048b3f4dfedcbd17d0ae76145134830ae5f1715d335fe7b4b145b23b645bbd70`。

## 结论

- `P23_E2AUDIT_full240h_v2` 的 6/6 个键快照与基线 byte-identical，证明 audit instrumentation 非侵入。
- FV1 同输入已跑完 240 h；结果见 P23-07（不建议切换）。
- 由于没有已证实的单根因修复 patch，未生成 E2_ACC_FIX_Rxx。
- 唯一可进入下一步的是质量口径/边界单位等记账修正，不是物理修复。
