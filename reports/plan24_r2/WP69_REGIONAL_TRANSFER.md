# WP69：区域参数化与跨区域迁移

生成 UTC：2026-12-23T09:01:10+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `UNDERDETERMINED`（无真实独立数据不能检验迁移）
- evidence_role: `SYNTHETIC_REFERENCE` / `DESIGN_ONLY`；independent_validation=0

## 1. 层级参数本体（`WP69_PARAMETER_HIERARCHY.csv`）

7 层：solver_global / channel_class / floodplain_landcover / soil_geology / landcover / asset / event。
数值参数共享；河道按 reach、地表按 landcover/水深、产流按 soil/geology、局部结构按 asset、边界按 event。
**当前分类器为启发式 DEM/WorldCover 类别，不是已验证水文地貌分类。**

## 2. 合成部分池化证据（`WP69_POOLING_EVIDENCE.csv`，WP51 原样）

- 先验正确（well_specified_class）：HIERARCHICAL_PARTIAL_POOLING RMSE 0.039 < LOCAL 0.787，覆盖 0.956；
- 先验错配（misspecified_prior_1region）：HIERARCHICAL 0.042 < LOCAL 0.769 但相对局部误差比 0.055 → 仍可接受。
  **（WP51 另有：错配区收缩误差在多数试验中比局部自由率定更大，负面结果）**
- 合成数据 400 组（R=200×2），非现场验证。

## 3. 迁移协议（`WP69_TRANSFER_PROTOCOL.csv`）

- leave-one-event-out / leave-one-basin-out：均 `NOT_EXECUTABLE`（仅 E2 单事件，E3 NOT_OPEN 不得用于选择）。
- 真实区域 β `BLOCKED_EXTERNAL_EVIDENCE`：不拟合。
- 未来协议要求：同站边界数据参与驱动即不得再作独立验证；三区域物理专题分别保留（宁明山区产流、贵港大河洪泛、
  久隆城市排水）。
- 数据需求见 `WP69_DATA_REQUIREMENTS.csv`。
