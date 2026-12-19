# P24R1-13 正式门禁隔离审计

- 结论：**PASS（隔离成立）**
- 本审计只读；不修改 `config/plan22.yaml`、`e1_allowed()`、正式 DEM/配置、E2 基准或 E1 输入。
- 正式 S11 仍为 FAIL、S12 仍 LOCKED；本轮任何输出均未改门禁。

| 检查 | 结果 |
|---|---|
| manifests_all_have_gate_isolation | PASS |
| manifest_outputs_inside_allowed_dirs | PASS |
| formal_inputs_unchanged | PASS |
| allow_e1_execution_still_false | PASS |
| e1_allowed_function_present | PASS |
| no_forbidden_verdict_strings | PASS |
| formal_e1_dir_has_no_run_outputs | PASS |
| diagnostic_run_dirs | PASS |
| plan24r1_configs_marked_diagnostic | PASS |

## 1. manifest 门禁字段

共检查 16 个 manifest；失败 0 条。

## 2. 正式输入哈希复核

逐项复核 20 个正式路径；变化/缺失 0 条。

## 3. 禁止字串扫描

扫描 `reports/plan24_r1/` 下 md/json/csv；命中 0 条。（这些字符串只存在于“不得输出”的说明中时也应改写，避免歧义。）

## 4. 运行目录

`E1_SHADOW_BASELINE`、`E1_SHADOW_FULL_BASE`、`E1_SHADOW_FULL_SPIN`、`E1_SHADOW_FULL_SPINBASE`、`E1_SHADOW_ORIGINAL_INPUT`、`E1_SHADOW_ORIGINAL_INPUT_QOUTPUT`

## 5. 本轮配置标记

| file | diagnostic_only | shadow_diagnostic |
|---|---|---|
| gf3_processing.yaml | True | True |
| gf3_time_uncertainty.yaml | True | True |
| hoo_candidates.yaml | True | True |
| shadow_run.yaml | True | True |
| topology_corridor.yaml | True | True |

## 6. 正式 E1 目录

`runs/E1/50m-base-imerg` 未出现运行输出：True
