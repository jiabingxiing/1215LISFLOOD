# S10 基准与实现验证（进入 S11 率定的前置门禁）

**结论**：8/8 通过（`runs/baseline/gate.json`，`all_pass=true`）。记录于 2026-12-16。
**这些基准只证明"实现/单位/账目"正确，不证明真实事件预测正确**（见 PLAN §14 与
"表述红线"）。

产物：
- `scripts/10_benchmarks.py`（可重跑，耗时约 40 s，输出 `runs/baseline/`）
- `runs/baseline/{static_lake,closed_rain,manning_channel,qvar_units,dry_wet_front,cpu_vs_gpu,outlet_flux,ritter_{20,10,5}m}/`、`results.json`、`gate.json`
- 求解器实测结论：`reports/solver_findings_s10.md`
- `.rain` 时间序列约定：`reports/rain_time_series_convention.md`

## 0. 门禁判定

| # | 基准 | 判据 | 实测 | 结果 |
|---|---|---|---|---|
| 1 | 静水湖 | 水深不变、无虚假流动、E_mass≈0 | drift 0.000 m；Verror=0（去掉启动首行） | PASS |
| 2 | 闭域均匀降雨 | ΔVol = 雨×面积×时长，误差 <0.1% | 3.6 mm × 4.0 km² = 14 400 m³；实测 14 400.0 m³，误差 0.000% | PASS |
| 3 | 恒定流直槽 vs Manning | 正常水深误差 <2% | h_num=0.8685 m，解析 0.8685 m，误差 0.00% | PASS |
| 4 | 单点 QVAR 体积闭合 | 反推 QVAR 单位 | value=10 → 注入 1.8e6 m³ = 10×dx(50)×3600 s，ratio 1.000 | PASS |
| 5 | 干湿前沿 | 无负水深/NaN，湿格单调扩张 | 220→340→400→460→500→540，全部有限且非负 | PASS |
| 6 | CPU vs GPU | 同算例末态一致 | max abs diff 1e-5 m（两条实现一致） | PASS |
| 7 | 出口通量核对 | `.Qx` 积分 vs −dV/dt | 346.38 vs 346.67 m³/s，相对误差 0.08% | PASS |
| 8 | Ritter 干床溃坝 | L1 随加密收敛 | 20 m 0.07168 → 10 m 0.06730 → 5 m 0.06641，单调 | PASS |

## 1. 静水湖（`static_lake`）

40×40 @ 50 m，平面 h0=1.0 m，闭域无强迫，模拟 600 s。水深最大漂移 0.000 m，
无 NaN，`Qin=Qout=0`。`Verror` 首行为 −4 000 000 m³ 的**启动瞬态**（第一步 `vol1`
未初始化），第 2 行起为 0 → 判 E_mass 时应丢弃首行，已写入脚本注释。

## 2. 闭域均匀降雨（`closed_rain`）——验证 `.rain` 单位与施加量

40×40 @ 50 m，h0=0，`rain.rain` = `(0h, 3.6 mm/h)`、`(1h, 3.6 mm/h)`，模拟 1 h。

- 期望：3.6 mm/h × 1 h × 4.0 km² = **14 400 m³**（等价平均水深 3.600 mm）
- 实测：14 400.0 m³，平均水深 0.003600 m，`vol_ratio = 1.000000`，相对误差 0.000%
- 同时确认：**干域照常施加均匀降雨**（不要求初始有水）

**单位确认**：`.rain` 是 mm/h。`LoadRain` 除以 1000×3600；CUDA acc
`Rainfall_uniform.h` 同样 `/=(1000*3600)`。若误当 m/s 会差 3.6e6 倍，本基准能立刻发现。

**重要实现修正**：首版基准用单点文件 `(0h, 3.6)`，模拟 1 h → 测得 0 mm。不是"干域不降雨"，
而是 CUDA acc `Rainfall_uniform.h`：`if (row+1 >= num_rows) value = 0`，
**雨只在 [t_first, t_last] 施加，t_last 之后为 0；单点文件 = 零降雨**。
故 `08_forcing.py` 与 `09_case.py` 现在都追加末端点 `(t=N, 值=末时刻值)`。
详见 `reports/rain_time_series_convention.md`（9 组实测）。

## 3. 恒定流直槽 vs Manning（`manning_channel`）——验证 QVAR 单位与摩阻

20×120 @ 50 m，S=1e-3，`fpfric=0.05`，西边界 `QVAR q'=0.5 m²/s`（20 格 × dx 50 m =
1000 m 宽 → 总流量 500 m³/s），东边界 `FREE -1`，初始 h=h_n，模拟 100 h。

- 解析：h_n = (q'·n/√S)^(3/5) = (0.5×0.05/√1e-3)^0.6 = **0.8685 m**
- 实测：中段（避开进出口）平均 0.8685 m，误差 0.00%，段内 std=0.0000 m

**单位确认（关键）**：侧边界 `QVAR` 的 value 是**单宽流量 m²/s**：
`update_ghost_cells` 里 `qptr = -sign*BC_value*dx`，每个边格注入 value×dx，
总流量 = value×边界长度。**不要**用 `Q_total/dx` 填侧边界（那会放大边界长度倍）。
点源 `P` 的 QVAR 仍是 `value = Q/dx`（另见 §4）。

**教训**：首版把侧边界 QVAR 填成 `Q_total/dx` → 实际注入 20 倍流量，实测 h=5.846 m；
且未设 `fpfric`，默认 n=0.06。两个错误叠加被本基准同时抓出。

## 4. 单点 QVAR 单位（`qvar_units`）——点源 value = Q/dx

40×40 @ 50 m，h0=0.5 m，单点 `P ... QVAR` value=10，模拟 3600 s。

- 期望（若 value=Q/dx）：注入 = 10×50×3600 = **1.8e6 m³**
- 实测注入（扣初始 5e5 m³）= 1 800 000 m³，**ratio = 1.000**
- `qin_last = 500` = value×dx = 10×50（`.mass` 的点源入流列）

结论：点源 QVAR = Q/dx；`.mass` 的 `Qin` 对点源正确累加。

## 5. 干湿前沿（`dry_wet_front`）

30×60 @ 50 m，左侧 h=2 m、右侧干床（S 很小），纯惯性+摩阻推进。6 个快照湿格数
220→340→400→460→500→540 **严格单调增加**，无负水深、无 NaN。

## 6. CPU vs GPU 一致性（`cpu_vs_gpu`）

30×60 @ 50 m，左半 h=2 m、右半干，坡度 1e-3，`fpfric=0.05`，1200 s。

- GPU：`cuda` 关键字 → CUDA acc 求解器；CPU：**必须去掉 `cuda` 关键字**
  （`build-cpu` 无 CUDA 支持，带 `cuda` 会直接 `ERROR: lisflood has not been compiled
  with CUDA support. Aborting`），走 OpenMP/SGC 路径。
- 末态 max |Δh| = **1.0e-5 m**，mean |Δh| = 5.0e-7 m。

注：两条路径是不同实现（不是逐位对照），1e-5 m 的一致性属合理量级；判据取 1e-2 m。

## 7. 出口通量核对（`outlet_flux`）——补丁 `res.mass` 的记账缺口

20×60 @ 50 m，S=3e-4，h0=1 m，东边界 `FREE -1`，`qoutput` 开，模拟 600 s。

- `.Qx` 东边界列各面单宽流量之和 × dx = **346.38 m³/s**
- 同期 `−dV/dt` = **346.67 m³/s**，相对误差 0.08%
- **同时实测 `res.mass` 的 `Qout` 列恒为 0.0**

**这证实了 `reports/solver_findings_s10.md §5` 的记账缺口**：CUDA acc 的
`StatsCollector` 只在点源/BC 通量处累加 `mass_stats`，**侧边界 FREE/QVAR 通量不入账**。
因此真实算例的：
- `E_mass` 必须**自算**：`E_mass = |VolIn + RainVol − VolOut − ΔVol| / VolIn`，
  其中 `VolOut` 从 `.Qx/.Qy` 对出口断面积分得到（不能读 `.mass` 的 `Qout`）；
- `Rain` 列在 CUDA stats 中恒 0、`Verror` 对降雨算例不可用。

`outlet_flux` 基准就是这套自算方法的可复现验证；S11/S12 的 `res.mass` 解析会照此实现。

## 8. Ritter 干床溃坝（`ritter_dambreak`）

400 m 长 × 20 m 宽，x<0 h=1 m、x>0 干床，`fpfric=0`（解析解无摩阻），t=20 s，
解析解 `h(x,20)` 用 Ritter 公式；3 个分辨率 20/10/5 m。

| 网格 | L1 (m) | L1 归一 | 湿格(数值/解析) | h_max | 判 |
|---|---|---|---|---|---|
| 20 m | 0.07168 | 0.143 | 13 / 16 | 1.0 | PASS |
| 10 m | 0.06730 | 0.135 | 26 / 32 | 1.0 | PASS |
| 5 m | 0.06641 | 0.133 | 50 / 64 | 1.0 | PASS |

L1 **单调下降**（0.0717→0.0673→0.0664）。说明：
- 实现稳定（无 NaN、h_max 恒为 1.0）；
- 数值前沿比解析略慢（干床激波捕捉的已知特性，湿格数略少于解析）。

**教训**：首版 `initial_tstep=5` 在 5 m 网格上一开始就违反 CFL（`dt=5` 而
`cfl·dx/√(g·h)=0.7×5/3.13≈1.1 s`），导致 5 m 出现 h=9.8 的数值爆炸、20 m 却"没动"；
现按 `dt0 = min(0.5, 0.5·cfl·res/√(g·h0))` 初始化。

## 9. 对真实算例的影响（S11/S12 必做）

1. `.rain` 与 `.bdy` 时间序列**必须覆盖到模拟末时刻**。实测边界序列（`linear_interpolate`）
   在 `t≥t_last` **保持末值**（钳制），与降雨"t_last 后为 0"行为不同——已在 S10 测试
   （QVAR 侧边界 `[0,1h]` 模拟 2 h → 注入 7.2e7 = 2 h 量，确认钳制）。现有 E2/E1 的
   `model.bdy` 正好有 240/217 个点，末点 t=239/216 h，`t≥t_last` 钳制到末值——
   **正确，无需改**。但 `net_rain.rain` 原缺末端点（少半段末小时雨：E2 0.02 mm、
   E1 0.73 mm），现已在 `09_case.py`/`08_forcing.py` 修复并重新生成 E1/E2 算例。
   另：线性插值使模型实际施加量 = 梯形积分，与逐时求和相差 `0.5(v_last−v0)`：
   E2 124.26→124.28 mm（+0.02），E1 651.50→652.24 mm（+0.11%），已记入
   `manifest.rain.applied_net_mm`。重复时间戳的分段常数写法会触发 dt=0→NaN，已实测排除。
2. 出口通量核对与"从出口直接排走比例"必须用 `.Qx/.Qy` 自算（§7），并在 S11/S12
   对 E2 北边界 3 段、E1 东边界 1 段分别给出比例；**非设计出口比例 >60% 即中止**
   （PLAN §17 的旧项目教训）。
3. `E_mass` 用自算账目，并在报告中同时给出 `Qin`、`RainVol`、`Qout(Qx)`、`ΔVol`。

## 10. 门禁状态

```
S10 GATE: PASS  (8/8)
```
下一步：S11 E2 率定（仅 k_c、k_f，范围 0.8–1.2，加边界 α 不确定性），前提是
PLAN §15 与 S5 的 Q_bankfull 限制仍满足。
