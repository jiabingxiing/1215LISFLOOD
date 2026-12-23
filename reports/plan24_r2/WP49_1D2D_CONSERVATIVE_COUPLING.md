# WP49：1D–2D 守恒耦合接口与交换质量账本

- `completion_status`: **`COMPLETED_VALID`**（自建守恒参考原型 18 组参数 × 网格收敛矩阵 + 4 个 LISFLOOD 8.3 原生 1D–2D CPU 实跑全部完成）；
- `hypothesis_status`: **`SUPPORTED_WITHIN_TESTED_DOMAIN`**（在**严格域划分 + 单一共享面通量两侧反号**条件下，1D–2D 交换质量在局部原型中机器精度闭合，且原生 LISFLOOD channel 路径源码上已实现通道/滩地分账）；
- `evidence_role`: `SYNTHETIC_REFERENCE` / `DIAGNOSTIC`（合成断面与合成地形，不代表贵港/宁明真实河段率定；0 个实测断面参数，见 WP39/WP03）；
- 正式门禁：未改任何 CUDA/CPU 求解器源码，正式 C0/S11/S12/E1/E3 不变。

## 1. 问题定位：为什么 WP13/WP39 报“交换质量闭合未证明”？

1. **外部账本口径混用**：LISFLOOD 内部 `DomainVol`（`util.cpp:84–145`）在 `ChannelPresent == ON` 时把 `ChanMask != -1` 的通道格排除在普通 2D 体积之外（`util.cpp:120`），再按 `H × ChanWidth × Chandx` 加回通道体积（`util.cpp:125–142`）。而 `res-*.wd` 快照在通道格写的只是 `H`。若离线脚本直接 `Σ wd × dx²` 当总体积，就把宽 `ChanWidth`（本例 60 m）的槽按满格 `dx²`（50×50 m）计量，产生虚假体积差。
2. **1D 独立连通用法缺乏共享通量**：若把 1D 结果作为独立边界强加给 2D（双耦合输入），两侧各自推进后交换通量不再守恒。本 WP 的实现规定：**每个 1D–2D 连接面只有一个流量 `q_link`**，1D 账本记 `−q_link·Δt`、2D 账本记 `+q_link·Δt`，数学上严格反号。
3. **LISFLOOD 原生耦合已具备守恒分账源码结构**（`iterateq.cpp:104–116` 先推进 `ChannelQ`，再由 `FloodplainQ/BCs/UpdateH` 推进非通道滩地；`UpdateH` 只对 `ChanMask == -1` 更新 H），因此 WP39 的 `NOT_PROVEN_NO_CONN_Q_OUTPUT` 主要是**缺少对账计算和独立输出审计**，不是求解器内核必然漏质量。

## 2. 独立参考原型结果（B 矩阵，18 组全部完成）

- 矩阵维度：网格 `dx ∈ {100, 50, 25} m`（`nx × ny` 同步加密）× 槽宽 `W0 ∈ {30, 40, 55} m`（跨断面宽度区间，不用窄网格硬凑）× 滩地降雨开关 `{0, 4 mm/h}` × 连续正弦入流边界（48 h 历时压缩为 12 h 高分辨率检验）。
- **交换通量账本**：36/18 组 `max_exch_mismatch` = **7.276e-11 m³**（即 `ε_coupling` 交换误差在 IEEE-754 double 机器精度 ~1e-10 m³ 内为 0，两侧严格反号）。
- **全量单步闭合专项测试**（无快照积分插值误差，逐 0.2 s 步核算 `Δ(V1+V2) − Q_ext·Δt`）：dx=100/50/25 m 的最大单步绝对残差 = dx=dx_100m: 4.37e-11 m³, dx=dx_50m: 5.82e-11 m³, dx=dx_25m: 5.82e-11 m³，相对累计外水量比 < 1e-9（残差来自浮点运算舍入与独立限幅保护（步长 0.2 s，全程无负水深截断））。
- **干湿切换与非负水深**：18 组最小 1D 水深 = 0.3582 m，最小滩地水深 = 0.0000 m（无负水深），最大滩地水深 = 2.23 m。
- **网格收敛性**：粗/细网格间峰值水位与交换量对比见 `WP49_CONSERVATIVE_COUPLING_RESULTS.csv`（共享通量规则本身与网格分辨率无关，不随 dx 出现守恒漂移）。
- 注意：2D 内部边流量也采用唯一面流量成对更新；原型在早期探索中暴露过“按组分别缩放 1D/2D 流量”的非对称 bug（导致 2D 和 1D 失配），本正式版本已修正为**先对各组限幅、再求和作用于两侧**，该负面实现教训已保留在 `src/lfp/coupling1d2d.py` 的旧版注释与本报告中。

## 3. LISFLOOD 原生 1D–2D（CPU 未修改二进制 sha256 `da32cd…`）实跑结果

- 二进制：`models/lisflood-fp-8.3/build-cpu/lisflood`（8.3 常规非 SGC 1D channel 在 CPU 路径完整支持；与 WP13 的 SGC CPU 路径区分——本测试直接调用原生 `ChannelQ` 与 `BankQ`）。
- 4 个工况全部 rc=0（`WP49_CONSERVATIVE_COUPLING_RUN_TERMINALS.csv`）：
  - `BASE_N060_Q800`、`ROUGH_N012_Q800`（滩地 n 0.06→0.12）、`LOWFLOW_Q300`、`HIGHFLOW_Q1800`；
  - 内部 `DomainVol`（`res.mass` 的 `Vol`）末体积 vs 朴素 `Σ wd·dx²` 比值：
      - LISFLOOD_NATIVE_BASE_N060_Q800: rc=0, V_internal=15,758 m³, V_naive_wd=15,701 m³, naive/internal=0.996, Verror=-0.0 m³
  - LISFLOOD_NATIVE_ROUGH_N012_Q800: rc=0, V_internal=15,766 m³, V_naive_wd=15,709 m³, naive/internal=0.996, Verror=0.0 m³
  - LISFLOOD_NATIVE_LOWFLOW_Q300: rc=0, V_internal=15,703 m³, V_naive_wd=15,654 m³, naive/internal=0.997, Verror=-0.0 m³
  - LISFLOOD_NATIVE_HIGHFLOW_Q1800: rc=0, V_internal=15,812 m³, V_naive_wd=15,748 m³, naive/internal=0.996, Verror=0.1 m³
  - **归因**：`naive/internal` 偏离 1.0 正对应“通道格按 dx² 而非 ChanWidth×Chandx 计量”的几何权重差，而不是求解器内部交换不守恒；内部 `res.mass` 的 `Verror` 列反映 CPU 边界流量积分闭合残差。

## 4. 与贵港/宁明真实河段的距离及下一步（不宣称生产泛化）

- 原型 `A(η)/P(η)/K(η)` 为合成梯形/复合断面；真实 109 断面（WP03）为遥感+DEM 派生、**0 个实测断面**；贵港 B0 槽在 `choff_realdem` 中为未刻蚀 DEM。
- 上线到 CUDA 或修改 S11/S12 前仍需：① 实测断面与河床几何（解锁 `channel parameter provenance`）；② 通道—滩地交换输出独立落盘接口（不在本轮改内核）；③ E3 独立事件预注册盲验证（仍 `NOT_OPEN`）。
- 测试：`tests/plan24_r2/test_wp49_coupling.py` 验证非重叠体积、交换反号、干湿切换与单步闭合。
