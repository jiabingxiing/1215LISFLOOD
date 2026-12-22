# WP16-D：贵港 B0/B1/B2 条件性边界实验契约（只立契约，不执行）

- 状态：`DRAFT_CONTRACT_ONLY__NOT_EXECUTED__HUMAN_AUTHORIZATION_REQUIRED`
- 主件：`config/experiments/plan24_r2/wp16_guigang_boundary_experiment_contract.yaml`
- 前置：WP16-A/B/C 只读审计通过 + WP17 输入审计完成 + 数据角色和观测算子经人工审阅

## 1. 三个实验的边界（按 §2.4）

| 实验 | 内容 | 状态 |
|---|---|---:|
| **B0** | 历史边界基准（`HISTORICAL_FROZEN_RESULT`）：`scen_yagi_q11500_100m_dt2p5_choff_realdem`，历史三处一致（config default_run_id / guigang_phase4_scenarios baseline_realdem / baseline_snapshot source_run）→ 不是按指标挑最优 | 只读复用，未重跑 |
| **B1** | 贵港站 80701600 Q 约束边界：10500 m3/s @ 09-12 14:00；同 B0 的 P 点源断面；其它参数/DEM/糙率/入渗/下游边界/初始场/求解器/评分器全冻结 | **未授权，未执行** |
| **B2** | 仅边界自由度的受限优化：流量倍率/时间平移/峰宽/基流/过程线族；**绝对禁止** Manning n、DEM/河宽、入渗、结构物、下游边界、观测算子；**需单独授权** | **未授权，未执行** |

## 2. 关键约束（机器检查在 test_09）

- **B0/B1/B2 只允许边界参数白名单差异**：`allowed_diff_files = ["yujiang.bdy"]`；`dem.asc, manning.asc, start.wd, model.bci, rain.rain, run.par` 必须与 B0 逐位一致（SHA-256）。
- **不得新增 east P 边界，不得重复计入 WP12 那堪 QVAR 已含的来水，不得重复注入降雨/初水量**。
- 只有一个 Q 锚点：**不得拟合高自由度完整过程线**；候选过程线族记 基流/峰值/峰时/峰宽/退水/总径流量/不确定性。
- G7 垂向基准未闭合：**绝对 WSE RMSE/MAE = null**；只有稀疏两点 → 不得生成完整 NSE/KGE/峰时差。
- **B2 停止规则**：自由度不可辨识 / 径流体积不可闭合 / 边界入口位置不明确 / 数据源不可靠 → 不执行 B2，保留候选集合 + `INCONCLUSIVE`。

## 3. 比较指标（§2.4）

Q 过程（总量、峰值、峰时、峰宽、基流、形状）；Z 响应（相对涨水、可观测时间段单点/过程误差、峰现时间仅在采样足够时）；质量（内/外/边界账本）；空间（SAR 有效 footprint，WP18 负责）。

## 4. 未执行声明

本契约不构成授权。**本轮未生成 B0/B1/B2 run、未改任何 yujiang.bdy 或其它输入**。等人工审阅 WP16-A/B/C + WP17 后按 §11 Phase 4 决定。
