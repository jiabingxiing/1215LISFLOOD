# WP32–WP41 决策日志（本轮）

- 生成：2026-12-22T11:23:27+00:00；模式 CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE。
- 工作区保护：未 reset/clean/覆盖；未自动 commit/push；旧 E2、旧 WP12 输出只读保留。

## 决定（按 WP）

- **WP32**：工作区冻结与清单，门禁/哈希不变量保持；C0 8 输入哈希与历史 E2 一致。
- **WP33**：IMERG 时间片与单位语义审计通过；净雨率（mm/hr）写入与求解器读取路径闭合；
  已知解 K1/K2/K3 + daily crosscheck 通过；**CN65 径流变换仍 BLOCKED_SEMANTICS**，不称验证。
- **WP34**：E2 仅改净雨语义的诊断版本 R1：E_mass 0.002465→0.001636（仍 FAIL）；R1 不可替代正式历史 E2；
  R2 CN60/80/100 只是未验证敏感性。
- **WP35**：旧 WP12 20 成员全部 `STALE_FOR_REVISED_RAIN_FORCING`；19 成员重建并跑完 240 h，
  3 个 SMOKE96H；`B_alpha1.0` 用 WP34 R1（身份对照，不重建）；3 个锚定偏离为结构性保留。
- **WP36**：贵港 B0 注入口为合成直线河道（不在 OSM 中心线）；B1 CPU 对完成；B2 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`；
  新发现 `five_provinces_portals.yaml` 峰日期 09-14 与站点配置 09-12 冲突。
- **WP37**：S1 真实成像 18:42:22 CST = t 234.706 h；t=234 CSI 0.0746、t=240 0.0735、状态插值括号 0.0737；
  t=235 无快照 `NOT_AVAILABLE`；不选 CSI 最大时刻/阈值；0 独立验证。
- **WP38**：区域层级部分汇聚设计（v2 schema），不拟合 β；留一事件/区域/类别协议预注册；
  类别为 DEM/WorldCover 启发式；soil/karst、drainage、tidal 缺失显式标注。
- **WP39**：5 原型（CPU 局部）证据升级；复用 84 算例；真实参数未识别；burn-in 冲突；
  1D–2D 交换闭合未证明（B/C 无连接面 Q 输出）。
- **WP40**：19 场景 × 18 个正值 n 的全网格扫描；严格 family-level split（修正 WP14 角度族泄漏）；
  M2 只有数学性质通过（未实现）；M3/M4 未全量求解；WP06 GATE 不变。
- **WP41**：跨区域/事件矩阵；观测依赖图；可辨识性缺口；0 独立验证；最终裁定
  `PARTIAL_PROGRESS_WITH_BLOCKERS`。

## 未改（硬约束）

- 未改 C0/正式历史 E2/正式评分/WP12 旧输出/模型源码/CUDA/S11/S12/E1/E3/WP06 门禁。
- 未 commit/push。

## 下一轮 READY / BLOCKED / NOT_JUSTIFIED

见 `WP32_WP41_EXECUTION_STATUS.md` §6。
