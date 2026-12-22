# WP22：1D–2D 河道架构局部原型（设计 / 预注册）

- 状态：`PROTOTYPE_PLAN_ONLY__NO_NEW_RUNS`
- 配套：`config/experiments/plan24_r2/wp22_local_prototype_matrix.yaml`、`WP22_PROTOTYPE_MATRIX.csv`
- 前置证据：WP13（CPU 局部 84 算例只证明可运行；SGC/Supergrid CPU-only；真实断面参数未识别）；WP03/WP08（109 断面全为遥感河宽+DEM 推导河床，无实测断面）

## 1. 背景（§8.1）

WP13 的 CPU 局部算例证明 Raster2D、SGC、Supergrid 和混合结构可以执行，但不证明真实断面参数已识别或 GPU 耦合已经验证。
**109 个断面全部是遥感宽×DEM 推导河床，没有实测断面**——不得把 12.5 m DEM 视为真实水下河床。

## 2. 原型目标（§8.2）

- 宁明河段选 2–3 个代表性 reach/断面：覆盖窄河道、宽河道、弯道/汇流等类型。
- 用**参数范围**（不是单一假定断面）比较：
  - Raster 2D
  - Sub-grid channel
  - Super-grid 1D channel + 2D floodplain
  - 如必要：2D + 等效断面 / 分布边界候选
- 参数区间来自 `data_catalog/plan24_r2/channel_section_parameter_ranges.csv`（WP13），以区间而非点估计为输入。

## 3. 比较项目（§8.3）

`A(eta)`、`P(eta)`、`R(eta)`、`K(eta)`、`V(eta)`；河道储水量与水位—面积关系；河道—洪泛区交换量及共享边界守恒；洪峰传播与退水；参数不确定性传播；CPU/GPU 耦合通信与同步开销；多断面和多场景稳定性。

## 4. 限制与门禁（§8.4）

- 不将 12.5 m DEM 视为真实水下河床。
- 不以单一站点 RMSE 或单个 SAR CSI 选架构。
- 不修改正式 CUDA ACC 内核。
- 先完成 CPU 原型 + 解析/细网格参考，再评估 GPU 化。
- 未取得足够断面资料时，报告**参数不可识别性**（不得硬选）。

## 5. 预注册原型矩阵（`WP22_PROTOTYPE_MATRIX.csv`）

| 类别 | reach 类（2–3 个） | 4 架构 | 状态 |
|---|---|---|---|
| P22-01..12 | 窄河道 / 宽河道 / 弯道-汇流 | Raster2D, SGC, Supergrid 1D+2D floodplain, 2D-equivalent-section | NOT_RUN（本轮只设计） |

- 沿用 WP13 结果（`WP13_LOCAL_ARCH_RESULTS.csv`, 84 CPU 算例）作为已有可行性证据；**不重跑**。
- 本轮未执行新原型，无新 run；参数不可识别性已记录。
