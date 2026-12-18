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

## 合成基准（§11.1–11.4）

| 算例 | 描述 | ACC 末储量 (m³) | FV1 末储量 (m³) | FV1/ACC | max |Δh| (m) | RMSE (m) | 湿单元 ACC/FV1 |
|---|---|---:|---:|---:|---:|---:|---|
| S1 | straight channel + upstream QVAR + downstream FREE (backwater/outflow) | 22,536,000.1 | 22,535,994.8 | 1.0000 | 0.223 | 0.0247 | 17542/20828 |
| S2 | wet/dry front on steep thin film (dry-check / negative clip path) | 892,410.0 | 21,600.3 | 0.0242 | 2.882 | 0.1519 | 29280/8760 |
| S3 | internal NoData hole + point-source QVAR + drain_nodata | 20,258,048.8 | 18,747,975.0 | 0.9255 | 0.613 | 0.0232 | 21817/21600 |

- S1（直槽/回水）：两 solver 末储量差 1e-4 量级，但湿单元数与局部水深差明显（FV1 湿单元更多、最大 Δh 0.22 m），说明数值扩散/湿干处理不同。
- S2（薄层陡坡湿干前沿）：ACC 保持 0.89 Mm³，FV1 只剩 0.022 Mm³（2.4%），max Δh 2.88 m——FV1 在极薄层上大量丢失水体（与 M04-B 同类路径）。
- S3（NoData 孔洞）：ACC 末储量 20.26 Mm³，FV1 18.75 Mm³（−7.5%）；两者均无负水深。

## 效率指标（§11.5）

| 运行 | loop time (s) | 输出体量 (MB) | 输出文件数 |
|---|---:|---:|---:|
| acc_original | 121.0 | 14027.208 | 1449 |
| acc_audit | 2027.0 | 14027.208 | 1449 |
| fv1 | 305.0 | 14381.188 | 1446 |

- E2 240 h：ACC/FV1 loop time 比 0.397（ACC 121.0 s，FV1 305.0 s）。
- audit 开销比（audit 构建/原始 ACC）：16.752（2027.0 s vs 121.0 s）。

| 算例 | solver | wall (s) | GPU 峰值 (MB) | GPU util max/mean (%) | CPU util max/mean (%) | 输出 (MB) |
|---|---|---:|---:|---:|---:|---:|
| S1 | acc | 3.8 | 500.0 | 75.0/50.4 | 137.7/90.8 | 10.02 |
| S1 | fv1 | 3.758 | 496.0 | 80.0/71.2 | 145.3/91.6 | 8.59 |
| S2 | acc | 2.801 | 492.0 | 75.0/60.25 | 149.6/90.9 | 10.21 |
| S2 | fv1 | 1.801 | 488.0 | 57.0/55.0 | 138.1/86.1 | 9.02 |
| S3 | acc | 3.292 | 484.0 | 76.0/68.4 | 136.7/91.3 | 9.96 |
| S3 | fv1 | 3.662 | 480.0 | 80.0/71.6 | 151.4/92.0 | 8.59 |

- GPU 峰值显存为整卡 `nvidia-smi` 采样（GPU 2 空闲，基线 ~100 MB，增量 384 MB 即本进程）；SM 利用率为 `nvidia-smi pmon` 按 PID 采样；CPU 利用率为 `/proc/<pid>/stat`（多线程可 >100%）。

## 判定

- **不建议切换到 FV1**：同输入不调参下两站误差全面恶化，且质量记账尚不可比；FV1 若作为候选，须先补齐独立质量账本与合成基准。
- 继续使用 ACC 诊断，但不得用切换 solver 绕开 S11 门禁。
