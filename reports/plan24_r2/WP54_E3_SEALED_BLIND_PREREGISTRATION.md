# WP54 E3 封存盲验证预注册与密码学承诺记录

- **三轴状态**：`completion_status = COMPLETED_VALID`（承诺计算、哈希绑定、封存记录落盘、篡改负测试与 `verify_seal` 独立校验均已执行完成）；`hypothesis_status = SUPPORTED_WITHIN_TESTED_DOMAIN`（指“可在不接触、不开放任何 E3 观测的前提下，对盲验证输入 schema、指标契约、处理脚本、冻结超参数和二进制身份建立不可篡改的 SHA-256 承诺”这一命题成立）；`evidence_role = DIAGNOSTIC`（协议与治理产物，非水文模拟实验）。
- **核心不变量**：`E3 = NOT_OPEN`、`e3_open = false`、`allow_e3_execution = false`、`independent_validation = 0`。E1 依然 `shadow_only`（`allow_e1_execution: false`），S11 依然 `FAIL`（C0 E2 `E_mass = 0.002465 > 0.001`），S12 依然 `LOCKED`。
- **诚实边界声明（重要）**：工作区中目前不存在、本 Agent 也从未获取任何 E3 原始水文观测。因此：
  - 本 WP **没有**给“不存在的 E3 观测文件”伪造 SHA-256 哈希；
  - 我们对**盲输入清单的确定性 schema 模板**（规定未来哪些文件角色必须填哈希、垂直基准必须闭合、站点角色必须纯独立验证）做了哈希 `intended_blind_input_schema_sha256 = a87ab09f904ef02b6d8b37dc584bf9efcb750929232f552f025782dc29be0737`；
  - 未来当且仅当人类管理员开启 E3 时，才能把真实盲输入文件的哈希填进 schema 角色并在非 Agent 环境中核对承诺。在此之前任何“E3 已通过验证”的说法都是不可能的。

## 1. 密码学承诺参数与验证结果

| 项 | 值 |
|---|---|
| 承诺记录路径 | `manifests/plan24_r2/e3_sealed_commitment_record.json`（写一次即拒绝覆盖） |
| 承诺算法 | SHA-256 over UTF-8 canonical JSON（`sort_keys=True, separators=(",",":")`, `ensure_ascii=False`） |
| **`commitment_sha256`** | **`cb85e7360e866374f7a5706d49c6d329c847c6110eb77c257754561b35d9d625`** |
| 随机抗碰撞盐 `nonce` | `60607f58c8bbb9db573b544a912715adcf6fa13e5d776e4b184aba31ea3197ad`（公开写入 payload，任何人可用公开字段重算哈希验证未被篡改） |
| 绑定的契约/脚本/冻结超参数/二进制文件数 | **17**（逐一计算当前 SHA-256） |
| 盲输入 schema 模板哈希 | `a87ab09f904ef02b6d8b37dc584bf9efcb750929232f552f025782dc29be0737` |
| `verify_seal()` 独立重算 | `commit_match=True, files_ok=True, valid=True` |
| 篡改负测试 | 将 `commitment_payload.e3_open` 由 `False` 改为 `True` 后，重算 SHA-256 与承诺哈希不同（**篡改被 100% 检出**） |

第三方无需信任本 Agent 即可用下面命令独立重算承诺哈希（包含公开 nonce）：

```bash
python -c "import json,hashlib; from pathlib import Path; r=json.loads(Path('manifests/plan24_r2/e3_sealed_commitment_record.json').read_text()); p=r['commitment_payload']; h=hashlib.sha256(json.dumps(p,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(); print('recomputed:',h); print('recorded  :',r['commitment_sha256']); print('MATCH:', h==r['commitment_sha256'])"
```

## 2. 绑定的文件与 SHA-256（节选前缀，完整 64 位在 `bound_file_sha256` 与 CSV 中）

| 绑定文件（相对路径） | 当前 SHA-256（前 20 位） |
|---|---|
| `config/experiments/plan24_r2/calibration_validation_split.yaml` | `dcbb5e5e1d4ad3bfe22c…` |
| `config/experiments/plan24_r2/future_event_metric_contract.yaml` | `d8c4ce0e888cb8b0dbe2…` |
| `config/experiments/plan24_r2/wp24_e3_blind_preregistration.yaml` | `47e7b9325db3948da642…` |
| `config/plan23.yaml` | `21b57cef696ee95b07f3…` |
| `models/lisflood-fp-8.3/build/lisflood` | `e076598c5120c963ac8e…` |
| `reports/plan24_r2/WP16_OBSERVATION_ROLE_LEDGER.csv` | `35012ed9aa0c8eae91c6…` |
| `reports/plan24_r2/WP18_SAR_METRIC_CONTRACT.csv` | `8f26270364f29e20bac7…` |
| `reports/plan24_r2/WP24_E3_BLIND_VALIDATION_PREREGISTRATION.md` | `6e3d67b0308b3b8d924f…` |
| `reports/plan24_r2/WP52_MULTI_REGION_OBSERVATION_AND_LEAKAGE.md` | `52c69d77aabcab9180bc…` |
| `reports/plan24_r2/WP53_PARAMETER_IDENTIFIABILITY_UQ.md` | `219a3b11beea9b2143de…` |
| `reports/plan24_r2/WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS.csv` | `b9677de7a81291c33deb…` |
| `runs/plan24_r2/_wp50_control/frozen_closure_parameters.json` | `17e0eb022c911b2dd4f7…` |
| `scripts/12_evaluate.py` | `23191f937000152b5f76…` |
| `src/lfp/metrics.py` | `fa718edf08f2df1a4218…` |
| `src/lfp/plan24_r2/completion.py` | `c29e7a82907f6c0058d5…` |
| `src/lfp/plan24_r2/forcing_ops.py` | `f4c247b7ca4d8cb7ae51…` |
| `src/lfp/runoff.py` | `923585e60af30ade66c3…` |

## 3. 未来 E3 盲验证的开启前硬条件（全部满足前 `E3 = NOT_OPEN`）

1. **承诺锚点外部留存**：`commitment_sha256` 必须由人类负责人保存在离线/不可由 Agent 修改的介质中（当前仓库内记录仅供可复现核验，不能防止拥有写权限者整体重写记录——因此测试与协议明确要求外部比对这串 64 位哈希值）。
2. **盲输入 schema 全部填满且与哈希绑定**：降雨单位必须按 WP43 核验后的半小时速率均值规则（mm/h，禁止两片直接相加造成 2× 误差）；`.rain` 多 knot 文件必须注明积分时间约定（避免 WP44 中 `12_evaluate.py` 对亚小时 knot 按行累加产生 `E_mass` 口径误判——E3 评分时须预先明确约定是使用官方 1 h knot 文件还是率积分账本，本承诺预注册**推荐 E3 使用整小时 241-knot 文件**以保持 `12_evaluate.py` 原样口径完全自洽！）。
3. **垂直基准与率定曲线闭合**：G7（贵港模型 WSE 与站水位差约 15 m）未闭合前，绝对水位验证站必须避开存在垂直基准冲突的断面；若启用流量反演水位站点，率定曲线版本必须登记，不得标 `HYPOTHESIS_NOT_ESTABLISHED`。
4. **不可复用已暴露事件**：E2（已率定）、E1（已做 shadow 诊断，且 `allow_e1_execution: false`）、贵港 2024-09（Q 已作边界约束、SAR 已参与情景对比）**均永远不能充当 E3 盲验证**。只有未来全新、未向 Agent 泄露观测的 E3 事件满足条件。
5. **一次性使用规则**：E3 一旦开启评分，若参数、闭合、阈值、mask 或指标定义因此修改，该版本盲验证立即失效；修改后的新版本必须等待下一个独立留出事件。

## 4. 与 C0/E2、CUDA、门禁隔离的核验

- 正式 C0 8 个输入文件 SHA-256 与基线完全一致（见 `guardrail_c0_8_file_sha256` 核验全部 `True`）；
- 正式 CUDA 二进制 SHA-256 = `e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`（与基线 `e076598c5120…` 相同，前缀/全串均一致）；
- 未启动任何 E3 模型，未读取任何 E3 观测目录，未修改 `scripts/12_evaluate.py`、`src/lfp/metrics.py`、`config/plan22.yaml` 或 `config/plan23.yaml`。
