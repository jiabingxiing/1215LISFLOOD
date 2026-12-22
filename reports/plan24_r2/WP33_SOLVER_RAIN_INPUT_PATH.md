# WP33-B：net_rain.rain 从 writer 到 LISFLOOD-FP CPU/CUDA rain-on-grid 的读取路径

- 状态：`PASS`（静态源码审计 + 小型量纲算例，见 `WP33_RAIN_KNOWN_SOLUTION_TESTS.csv`）；生成：`2026-12-22T07:54:29+00:00`
- CPU 二进制 `models/lisflood-fp-8.3/build-cpu/lisflood` sha256 `da32cda8e82a67268264f45e796aee14b169b957a1d21353657e42a9b7b6d3ab`；
  CUDA 二进制 `models/lisflood-fp-8.3/build/lisflood` sha256 `e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`（与 C0 E2 同一 GPU 二进制）。
- 只读审计，未改任何求解器源码。

## 1. writer 端

`scripts/09_case.py`（C0 E2 生成器）写 `net_rain.rain`：
- 第 1 行 `#` 注释（含 `mm/h`）；第 2 行 `<N+1> hours`（N=240，末点追加在 t=240）；
- 之后每行 `值<TAB>小时`，值是 **mm/h 率**（`scs_net_rain` 对逐时雨率的结果），不是 mm/step。
- 末端约定：sim_time=240 h 时在 t=240 追加末端点（值=末值），否则 CUDA 路径在最后一个 knot 之后会自动清零。

C0 证据：`C0/net_rain.rain` 241 行、末 knot t=240 h、
第 2 行 `241 hours`；C0 `run.par` 的 `rainfall net_rain.rain`，`sim_time=864000` s。
C0 的实际雨量账本 = 241 行矩形和 × 面积 = 496,070,338.5 m³，
与 `eval_official.json` 的 `inflow.rain_m3=496,070,338.5` 一致（差 <1 m³）。
修正版文件 241 行和 35.4763 mm → 141,583,696.0 m³，
与 WP17R `eval.json` 的 141,583,696.0 m³ 一致。
线性插值在 [0,240] 上的积分（trapz）为 C0 124.282 mm / 修正 35.4698 mm；
与 241 行和的差 0.0172 mm 来自末点重复，属**定义口径差**，
报告时不得混用（见 `WP17R_DEFINITION_CHECK.csv`）。

## 2. CPU 读取路径（源码行号）

| 步骤 | 位置 | 行为 |
|---|---|---|
| 读取 .rain | `source/input.cpp:2146` `LoadRain` | 调 `LoadTimeSeries` |
| 解析 header/time | `source/input.cpp:2154` 起 | 第 2 行 `<count> hours`；每行 `value time`；单位 `hours`→时间×3600 |
| 单位转换 | `source/input.cpp:2159`（`source/input.cpp:2157` 注释 "convert rainfall rate from mm/hr to m/second"） | `value /= (1000*3600)`：**mm/h → m/s** |
| 时间插值 | `source/boundary.cpp:1422` `InterpolateTimeSeries` | 线性；`t < times[0]` 取首值、`t >= times[last]` 取末值（1440） |
| 施加 | `source/infevap.cpp:91` `Rainfall` | `rain_rate`（96）× `Tstep` 得深度（105），加到 H；累加 RainTotalLoss（124） |
| 调用条件 | `source/iterateq.cpp:129` | 仅 `rainfall==ON && routing==OFF` |
| 质量列 | `source/iterateq.cpp:222`、`261` | Verror 含 RainTotalLoss；末列 `Rain-(Inf+Evap)` 可用 |

**结论**：CPU 读的是率（mm/h），按 mm/h÷3.6e6 变 m/s，然后乘以以秒计的 Tstep；
时间上线性插值并在两端 clamp；所以 `net_rain.rain` 必须是**一小时槽位上的平均率**。
C0 未启用 infiltration/evaporation/routing（`run.par` 无这些关键字），因此 SCS-CN 已扣的损失
不会被 CPU 再扣一次——**无重复损失**（见第 4 节）。

## 3. CUDA ACC 读取路径

| 步骤 | 位置 | 行为 |
|---|---|---|
| include | `source/cuda/acc/cuda_acc_simulate.cu:17` | 使用 `source/rain/Rainfall_uniform.h` |
| 每步更新 | `...acc/cuda_acc_simulate.cu:207` | `rainfall_uniform.update_rainfall(filename, solver.t)` |
| 施加 | `...acc/cuda_acc_simulate.cu:209` → `...acc/cuda_acc_solver.cu:970` | `update_uniform_rain_func` 中 `cell_rain = rain_rate * cuda::dt`（156），加到 H，跳过 nodata，**无负值截断** |
| 解析 | `source/rain/Rainfall_uniform.h:25` | 只读两行（第 2 行 `%d %s`；单位仅影响 `time_multiplier`） |
| 单位 | `.../Rainfall_uniform.h:54`、`91` | seconds/minute/hour → ×1/60/3600；最后 `/3.6e6` 到 m/s |
| 末端 | `.../Rainfall_uniform.h:84`、`87` | `if (row+1 >= num_rows_timeseries) { row--; value=0; }`：**最后一个 knot 之后不再下雨** |
| 插值 | `.../Rainfall_uniform.h:90` | `value_1 + (value_2-value_1)/((t_2-t_1)*mult)*(time_now-t_1*mult)`；**没有对 t<first knot 的 clamp**，首 knot 非 0 时会出现负/错误率 |

**与旧文档的关键差异**：`scripts/08_forcing.py` 的注释和旧 `rainfall.md` 说
「CUDA acc 只在 [t_first, t_last] 施加，t_last 之后为 0」——**只在首 knot 为 0 时成立**；
`t_first>0` 时 GPU 把线性式外推到 t< t_first（K5/K6 实测体积为 0 到 t=1 h，且前期为负贡献）。
因此契约 v2 把「首 knot 必须 t=0、末 knot 必须 ≥ sim_time」设为**硬性格式要求**。

## 4. 质量账本与雨量列

- **CPU**：mass 末列 `Rain-(Inf+Evap)` 由 `RainTotalLoss` 累积（m³），修约到 4 位；Verror 含
  `RainTotalLoss - RainLoss`（222），所以 CPU 上雨量列可与外部积分对账。
- **GPU**：`Verror` 为 0 的原因不同——`cuda_stats` 的 `volume_error = net_source_flux - volume_change`，
  而均匀雨 `update_uniform_rain_func` 直接改 H，**不进入 `net_source_flux`**；且 GPU 的
  `Qout` 与 `Rain-(Inf+Evap)` 列在 CUDA run 中为硬编码 0（见 `cuda/stats.cpp`）。
  因此 **GPU 的 Rain/Verror 列不能用于雨量账本**，只能以 `Vol` 的时序差做外部积分核对；
  本 WP 的已知解结论对 GPU 用 `Vol`，对 CPU 同时用 `Vol` 与 Rain 列。
- C0 无 `infiltration`/`evaporation`/`routing`（`False/False/False`），
  故不会与 SCS-CN 的损失重复。若未来启用 `infiltration`、`infinity`、`dist_inf`，必须先做新的账本与
  单因素契约；不得同时把已扣损失的 `net_rain` 再喂给入渗模块。

## 5. 单位方程

`rain_total[mm/h]`（AOI 面平均）→ `net_scs[mm/h]`（SCS-CN 对累积 P 的事件变换，按小时率输出）
→ `.rain` 每行 `mm/h` → CPU：`×(1/3.6e6)[m/s] × Tstep[s] = m`；GPU：同一换算在
`Rainfall_uniform.h` 内完成后 `× cuda::dt`。外部积分（mm）与模型体积（m³）关系：
`V = Σ (rate_mm_h × Δt_h) × A × 1e-3`（A 为 m²；mm×A×1e-3 = m³）。
