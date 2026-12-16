# S10 实测修正：求解器路径、`.rain` 时间序列、边界通量记账

（本文件记录 S10 门禁期间的实测发现，替代此前基于 `sgm_fast.cpp` 的推断。）

## 1. `cuda` 关键字切换到独立求解器

`lisflood.cpp:420-456`：当 `.par` 含 `cuda` 且 `acceleration` 时，走
`lis::cuda::acc::Simulation`（`source/cuda/acc/cuda_acc_simulate.cu`），
**不经过** `sgm_fast.cpp` / `sgm_fast.h` 的 OpenMP 路径。

因此此前在 `sgm_fast.cpp` 里读到的 `wet_dry_bounds`、降雨施加、`Qin/Qout` 逻辑
**都不适用于本项目 GPU 算例**；以 GPU 二进制实测为准。CPU 二进制（build-cpu）
才走 OpenMP/SGC 路径。

## 2. `.rain` 时间序列约定（CUDA acc 实测，9 组）

`Rainfall_uniform.h::update_rainfall` 每时间步重读文件，线性插值；实测：

| 文件 | 模拟时长 | 实测水深 | 结论 |
|---|---|---|---|
| `[(0h,3.6),(1h,3.6)]` | 2 h | 3.605 mm | 只积分 [0,1]；**t_last 之后为 0** |
| `[(0h,3.6),(1h,3.6),(2h,3.6)]` | 3 h | 7.205 mm | 积分 [0,2] |
| `[(0h,3.6)]` 单点 | 1/2 h | 0.0 mm | 单点无时间跨度 → 不降雨 |
| `[(0h,0),(1h,101)]` | 1 h | 50.43 mm | 线性插值，∫=50.5 |
| `[(0h,3.6),(1h,3.6),(2h,0)]` | 3 h | 5.397 mm | ∫=3.6+1.8 |
| `[(0h,0),(0h?),(2h,101)]` | 3 h | 50.71 mm | 末端之后停，不 clamp |

**结论：**
1. 雨率在时间点之间**线性插值**；
2. 只在 `[t_first, t_last]` 施加；**t_last 之后为 0**（不是保持末值）；
3. 单点文件 = 零降雨（S10 首次 `closed_rain` "干域不降雨" 实为单点文件所致，已证伪）；
4. 因此 `.rain` 最后一个时间点必须至少等于模拟结束时刻，否则末段无雨。

## 3. 干域降雨：正常

`closed_rain` 用 2 点文件（t=0、t=1h）从 h0=0 起算 → 得到 3.6 mm，说明
CUDA acc 对**干域照常施加均匀降雨**（`update_uniform_rain_func` 只跳过 nodata）。

## 4. 侧边界 QVAR 单位（CUDA acc）

`update_ghost_cells`：`case QVAR5: qptr = -sign * BC_value * dx;`
每个边界格都赋相同 q，总流量 = `value × dx × n_cells = value × 边界长度`。
即侧边界 `QVAR value` 是**单宽流量 m²/s**（时间序列值）。点源 `P` 的 QVAR 仍是
`value = Q/dx`（`update_point_sources_H`：`dV = discharge*dx*dt`）。
Manning 基准用 `W` 边界 `value=q'`、`fpfric=0.05`，解析解 `h_n=(q'n/√S)^(3/5)`。

## 5. 边界通量记账：`res.mass` 的 `Qin/Qout` 只含点源

`cuda_boundary.cu` 中只有 `update_point_sources*` 调 `accumulate_point_source_stats`；
侧边界（`FREE`/`QVAR`）的 `update_ghost_cells` **不**累加 `mass_stats`。
`cuda_acc_simulate.cu` 的 `update_flow_variables` 不接收/不累加 mass_stats。

后果：
- `res.mass` 的 `Qin` = 点源入流（E2 的 upstream/zuojiang）；`Qout` 恒为 0（FREE 出口不计）；
- 真实算例（含降雨、侧边界出口）的 `Rain` 列在 CUDA stats 中恒为 0，`Verror` 不可用；
- **E_mass 必须自算**：`Qin(点源累计) + 降雨体积 − ΔVol`，或直接用 `qoutput` 输出的
  `.Qx/.Qy` 对出口断面通量积分得到 Qout，再核对 `VolIn − VolOut − ΔVol`。
- 之前 E2 违规跑里 `Qout=0` 是**记账缺失**，不是出口不出流；独立算例 `diag_free_out`
  证明 FREE 边界确实排水（见 §6）。

## 6. FREE 出口实测

- 平底 h=1 m、N 边 FREE -1：600 s 后 h 仍 1.0（水量 3e6→3e6），说明平底静水在
  FREE -1（局地水面坡降=0）下不出流，符合预期；
- 有坡（S=3e-4）、E 边 FREE -1：体积以 ≈346 m³/s 下降，出口正常排水，但 `Qout`
  列仍为 0 → 证实 §5 的记账缺口。

## 7. 待办（S10 收尾）

- [x] 修正 `.rain` 写入：在 `t=N` 追加末端点（值=末值），避免最后一小时无雨；
- [x] 修正 `model.bdy` 时间序列末端到 `sim_time`；
- [x] `manning_channel` 加 `fpfric` 并改侧 QVAR 为单宽值；
- [x] `closed_rain` 改为 2 点文件；
- [x] `ritter` 设 `fpfric=0`；
- [x] `cpu_vs_gpu` 的 CPU 运行去掉 `cuda` 关键字；
- [x] 用手算体积收支替代 `Verror` 判 E_mass。
