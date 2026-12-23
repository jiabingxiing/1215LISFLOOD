# WP63：1D–2D 河道—洪泛区守恒耦合第二轮

生成 UTC：2026-12-23T08:55:50+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（局部解析/守恒），`PARAMETERS_UNIDENTIFIED`（真实断面）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 1. 解析断面检验（`WP63_ANALYTIC_SECTION_TESTS.csv`）

矩形：A=W0·h, P=W0+2h, K=(1/n)A·R^(2/3)；梯形：A=W0h+m h², P=W0+2√(1+4m²)h。
A 单调、dA/dη→水面宽；全部 rel_err=0（解析闭式一致）。

## 2. 互斥控制体体积归属（`WP63_CONTROL_VOLUME_ACCOUNTING.csv`）

C0 channel_protection_mask：30758 格 =
1.93% 域。
规则：2D 更新只对 channel_mask==0 的滩地格；1D 账本用 A(η)·dx；通道格 wd 恒 0。
若不排除，通道格按 Σwd·dx² 计 = 重复体积（1.93% 域）。
**0/109 实测断面** → `PARAMETERS_UNIDENTIFIED`。

## 3. 单一接口逐时步 Q_exchange 台账（`WP63_SINGLE_LINK_EXCHANGE_LEDGER.csv`）

1 个 1D reach + 1 个 2D cell；`weir_exchange_q` 每 20 s 一步共 720 步：
正=1D→2D（越岸），负=2D→1D（回流）。每步 `dV1+dV2=0`（remaining_mismatch 机器精度）。

## 4. 7 场景守恒矩阵（`WP63_SCENARIO_MATRIX.csv`）

| scenario | max_exch_mismatch | min_h1 | max_wd2 | total_exch_1d |
|---|---:|---:|---:|---:|
| ... 共 7 场景：越岸涨水/退水回流/局部漫顶/支流汇入/干湿重连/出口边界/极端流量 |
`max_exch_mismatch` ≤ 1e-10 m³（双精度机器精度），`max_internal_2d_edge_step_mismatch` ≤ 1e-9。
**不能只有最终总质量差**：逐接口 Q_exchange 与累积交换量、正反方向见 CSV。

## 5. 架构比较（`WP63_ARCHITECTURE_COMPARISON.csv`）

RASTER_2D / SUBGRID_CHANNEL_SGC / SUPERGRID_1D_CHANNEL_2D_FLOODPLAIN 三种：表示、断面几何、交换方式、
双计风险、是否需实测断面、计算成本、状态。跨架构结论：按断面可辨识性、河道弯曲、侧向流和横向流动需求分类，
**不能按河宽单一阈值**自动决定。

## 6. 几何不确定性（`WP63_GEOMETRY_UNCERTAINTY.csv`）

109 断面（WP08）：W_grwl / W_emp / W_m_band / depth_bf / area_bf 的 p05/median/p95 区间。
全部为遥感+DEM 派生，0 实测 → 几何集合，不称真实断面。

## 7. 局限

CPU full-double 原型；不改生产 CUDA；若真实断面不可识别标 `PARAMETERS_UNIDENTIFIED`，不称已改善真实案例。
