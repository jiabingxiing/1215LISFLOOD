# WP71：仓库与回归测试卫生修复（过期 HEAD 断言）

生成 UTC：2026-12-23T13:01:45+00:00；分支 plan24-r2；HEAD `8ad5a66f946b`；master `a61a24481f05`。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（测试治理修复；不涉及水动力假设）
- evidence_role: `DIAGNOSTIC`；independent_validation=0

## 1. 问题与根因

`tests/plan24_r2/test_wp56_production_assessment.py::test_formal_git_cuda_c0_invariants_still_hold`
第 36 行硬编码 `assert git_head == "e9f06857b274ed588c59bd625d946e3fea82f9e8"`。
该断言写于 WP56（当时 HEAD=e9f0685）；其后用户侧提交 `cb27440`、`8ad5a66` 使 HEAD 正常前移，
断言变成过期常量 → `tests/plan24_r2/` **316 passed, 1 failed**。
**这是测试断言设计问题（过期 HEAD 固定），不是水动力算法失败**（WP57 已记录，旧测试当时未改）。

## 2. 修复（用稳定受保护不变量替代 HEAD 相等）

- 新增 `src/lfp/plan24_r2/governance_invariants.py`：`observe_current()` + `evaluate(golden, observed)`；
  黄金值存 `config/experiments/plan24_r2/wp71_protected_invariants.json`。
- 新断言检查（跨任何正常提交前移都成立）：
  1. 分支 = plan24-r2；`master` = 冻结基线合并提交 `a61a244…`；
  2. 历史证据提交 `e9f0685` (WP41 轮) / `cb27440` (WP42–56) / `8ad5a66` (WP57–70) **仍是 HEAD 的祖先**；
  3. C0 八个正式输入 SHA-256；
  4. 正式 CUDA 二进制 `models/lisflood-fp-8.3/build/lisflood` 哈希；
  5. 官方评分器 `scripts/12_evaluate.py`、`src/lfp/metrics.py` 哈希；
  6. 门禁状态：S11 FAIL（e_mass 0.002465, e_mass_pass=false）/ S12 LOCKED / E1 shadow_only /
     E3 NOT_OPEN（e3_open=false, allow_e3_execution=false）/ WP06 GATE_NOT_PASSED /
     allow_e1_execution=false；
  7. 受保护源码/配置路径（`models/lisflood-fp-8.3/source`, `scripts/12_evaluate.py`,
     `src/lfp/metrics.py`, `config/plan22.yaml`, `config/plan23.yaml`）无 diff。
- **未把 e9f0685 简单替换为 8ad5a66**（避免再次制造过期断言）：HEAD 从不出现在断言里。

## 3. 正反模拟（`WP71_PROTECTED_INVARIANTS.json` → simulations）

| 模拟 | 期望 | 结果 |
|---|---:|---:|
| HEAD 正常前移（任意新 sha，祖先链不变） | ok=True | True |
| C0 正式输入哈希被改 | ok=False | False |
| 正式 CUDA 二进制哈希被改 | ok=False | False |
| 官方评分器哈希被改 | ok=False | False |
| 历史证据提交被覆盖（祖先缺失） | ok=False | False |
| 门禁状态被改（S11→PASS） | ok=False | False |
| 受保护路径出现 diff | ok=False | False |
| 当前仓库实际状态 | ok=True | True |

模拟全部符合预期：7/7。

## 4. 当前不变量（golden 实测）

- HEAD `8ad5a66f946b099c108255853403839319840680`；分支 `plan24-r2`；master `a61a24481f05c34ae127a74b35a90b5cf007b054`；祖先 72 个含全部 3 个证据祖先。
- C0 八输入哈希 = 历史 E2 与 WP32_WP41 gate invariant 一致（8 项）。
- formal CUDA sha256 = `e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`。
- 评分器 sha256 = `{'scripts/12_evaluate.py': '23191f937000152b5f7641acd68a747233e7b3daa1958a28f24fa81b86f99b36', 'src/lfp/metrics.py': 'fa718edf08f2df1a42186bcea53d80fa4378546233f87ddd007a56ac31a38b5c'}`。
- 门禁：{'S11': 'FAIL', 'S12': 'LOCKED', 'E1': 'shadow_only', 'E3': 'NOT_OPEN', 'WP06': 'GATE_NOT_PASSED', 'allow_e1_execution': False, 'allow_s12_execution': False, 'e3_open': False, 'allow_e3_execution': False, 'S11_e_mass': 0.002465, 'S11_e_mass_pass': False}
- 受保护路径 diff：`(empty)`

## 5. 结果

- 修复前：`tests/plan24_r2/` 316 passed, 1 failed（唯一失败 = 过期 HEAD 断言）。
- 修复后：见 `logs/wp71_full_pytest.log`（全量 0 failed）。
- 未改任何正式输入、正式 CUDA、官方评分器、S11/S12/E1/E3 门禁；未 commit/push/merge。

## 6. 差异说明

| 文件 | 动作 |
|---|---|
| `tests/plan24_r2/test_wp56_production_assessment.py` | 修改 1 个测试：删除 HEAD==e9f0685 断言，改为 `governance_invariants.check_current_repo()['ok']` |
| `src/lfp/plan24_r2/governance_invariants.py` | 新增：稳定不变量 observe/evaluate |
| `tests/plan24_r2/test_wp71_test_governance_repair.py` | 新增：正反模拟测试 |
| `config/experiments/plan24_r2/wp71_protected_invariants.json` | 新增：golden 不变量 |
| `reports/plan24_r2/WP71_PROTECTED_INVARIANTS.json` | 新增：证据 (evaluation+simulations) |
| `scripts/plan24_r2/24r2_wp71_test_governance_repair.py` | 新增：生成脚本 |
