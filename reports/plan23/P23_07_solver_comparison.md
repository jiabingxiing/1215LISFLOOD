# P23-07 ACC 与 FV1 受控对照

- 状态：**diagnostic_pass**（diagnostic_only）
- 输入：E2 基线同输入，仅 solver 标志不同；无独立调参。
- 精度：CUDA + float（`_NUMERIC_MODE=0`）；相同 initial_tstep/CFL/DepthThresh/输出时刻。

## 输入冻结校验

| 文件 | ACC SHA256 | FV1 SHA256 | 相同 |
|---|---|---|---:|
| dem.asc | `38910793c9fd2a30…` | `38910793c9fd2a30…` | True |
| manning.asc | `0a95625adeb87c45…` | `0a95625adeb87c45…` | True |
| start.wd | `74543e4d8ab38344…` | `74543e4d8ab38344…` | True |
| model.bci | `d19c8f37254e2f33…` | `d19c8f37254e2f33…` | True |
| model.bdy | `a7eaa657f7e4a444…` | `a7eaa657f7e4a444…` | True |
| net_rain.rain | `6e20d61d1a6f04b1…` | `6e20d61d1a6f04b1…` | True |

- 全部非 solver 输入一致：**True**（空白/缺文件会显示 False）。

## 站点指标（window-wet-max depth，base=48 h）

| solver | 站 | NSE_rise | RMSE_rise (m) | 峰现时差 (h) |
|---|---|---:|---:|---:|
| acc | 80704100 宁明县城 | 0.8700 | 1.0103 | +8.05 |
| acc | 80704000 宁明 | 0.8755 | 1.2348 | +1.47 |
| fv1 | 80704100 宁明县城 | -1.0108 | 3.9736 | +37.63 |
| fv1 | 80704000 宁明 | 0.2972 | 2.9343 | +12.60 |

## 储量

- ACC：首 212.53 Mm³ → 末 695.80 Mm³
- FV1：首 212.53 Mm³ → 末 1005.85 Mm³

| 快照 | FV1 储量 (Mm³) | ACC 储量 (Mm³) | max |Δh| (m) | RMSE (m) |
|---:|---:|---:|---:|---:|
| 0 | 212.53 | 212.53 | 0.82 | 0.001 |
| 120 | 323.92 | 210.01 | 28.99 | 0.293 |
| 240 | 826.74 | 689.30 | 27.76 | 0.317 |
| 360 | 1056.78 | 659.87 | 8.48 | 0.721 |
| 480 | 1005.85 | 695.80 | 9.19 | 0.656 |

## .mass 口径缺陷（R07）

- ACC `.mass` 的 `Qout` 在 `stats.cpp` 中硬编码为 0；`accumulate_mass` 每步调用两次，`cumulative_time` 被累加两次，`Qerror` 的时间归一化错误。
- FV1 `.mass` 末行 Qin=1.970 Qout=2162.210 （量级等于边界流量，不是体积）；`accumulate_mass` 同样每步两次。
- 因此两个 solver 的 `.mass` 都**不能**直接用于 E_mass；质量比较必须独立重建（ACC 已有逐内部步账本；FV1 尚无）。
- FV1 `.Qx/.Qy` 为 cell-centered（ny×nx），ACC 为面通量（ny×(nx+1)）；直接用首/末行求和会漏掉边界面差异，P23-07 不把该近似用于正式 E_mass。

## 判定

- **不建议切换到 FV1**：同输入不调参下两站误差全面恶化，且质量记账尚不可比；FV1 若作为候选，须先补齐独立质量账本与合成基准。
- 继续使用 ACC 诊断，但不得用切换 solver 绕开 S11 门禁。
