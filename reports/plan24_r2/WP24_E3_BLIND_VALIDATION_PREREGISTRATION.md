# WP24：真正独立 E3 盲验证 — 预注册与冻结协议

- 状态：`PREREGISTRATION_ONLY__E3_NOT_OPEN`
- 配套：`config/experiments/plan24_r2/wp24_e3_blind_preregistration.yaml`
- **E3 原始观测和事件细节在算法/参数冻结前不得向校准 Agent 开放。**

## 1. 预注册规则（§10，逐条）

1. **E3 原始观测和事件细节在算法/参数冻结前不得向校准 Agent 开放**；本文件不得填写 E3 的观测值/事件细节。
2. 预先锁定：降雨、边界、SAR 场景、站点角色、时间窗、垂向基准、mask、metric contract。
3. 冻结：代码版本、区域参数本体、架构、参数先验、事件输入处理规则。
4. 不改变参数进行完整事件重放；只允许**预注册的事件驱动输入更新**。
5. 同时报告：水位过程、洪峰时刻、SAR 空间范围、质量守恒、不确定性区间。
6. E3 结果一旦用于调整算法 → 不再该版本盲验证；调整后须等另一个留出事件。

## 2. 冻结清单（必须全部锁定后才 `E3_OPEN`）

| 项 | 状态 |
|---|---|
| 降雨输入（产品/单位/时间积分） | SEALED — 待冻结（WP17 已给 corrected 语义） |
| 边界（Q(t)/水位） | SEALED |
| SAR 场景 / 阈值 / footprint | SEALED |
| 站点角色（变量×站点×时间窗×实验） | SEALED — 用 WP16-B 枚举 |
| 时间窗 | SEALED |
| 垂向基准 | SEALED — G7 未闭合 → 绝对 WSE 仍 null |
| mask + metric contract | SEALED — 用 WP18 契约 |
| 代码版本 / 区域参数本体 / 架构 / 先验 / 事件输入处理规则 | SEALED — 用 WP20/WP21/WP22/WP23 的冻结件 |

## 3. 允许/禁止

- 允许：预注册的事件驱动输入更新（只改预注册的 forcing）。
- 禁止：看到 E3 结果后改参数/改阈值/改 mask；把 E3 当调参集；用同一 E3 两次；E3 结果用于调整后再称同版本盲验证。
- 与 E1 的区别：E1 已暴露（shadow diagnostic），**不是**盲验证。E3 是唯一留出的独立验证候选。

## 4. 状态

- 只做预注册文件；未开放 E3；未接触 E3 观测；未运行任何 E3 模型。
- `E3_OPEN = false`；`allow_e3_execution = false`（未开放）。
