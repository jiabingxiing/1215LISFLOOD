# Measured .rain convention (LISFLOOD-FP 8.3 GPU, batch 2026-12-16)

Test: closed 40x40@50m domain, area=4e6 m2, rain value 3.6 mm/h.

| file points (time h -> value) | sim | measured depth | interpretation |
|---|---|---|---|
| [0->3.6, 1->3.6] | 2h | 3.605 mm | integral over [0,1] only; **zero after t_last** |
| [0->3.6, 1->3.6] | 3h | 3.605 mm | same, no more rain after 1h |
| [0->3.6, 1->3.6, 2->3.6] | 3h | 7.205 mm | integral over [0,2] |
| [0->3.6, 1->3.6, 2->3.6, 3->3.6] | 4h | 10.805 mm | integral over [0,3] |
| [0->3.6] (single point) | 1h,2h | 0.0 mm | zero-length interval -> no rain |
| [0->0, 1->101] | 1h | 50.43 mm | linear interp, trapz=50.5 |
| [0->3.6, 1->3.6, 2->0] | 3h | 5.397 mm | trapz 3.6+1.8=5.4 |
| [0->0, 1->3.6, 2->3.6] | 3h | 5.402 mm | trapz 1.8+3.6=5.4 |

CONVENTION:
1. rate is **linearly interpolated** between the listed time points;
2. rain is applied only on [t_first, t_last]; **before t_first and after t_last it is ZERO**
   (not clamped);
3. a single-point file produces zero rain (zero-length interval);
4. therefore the last timestamp must be at (or beyond) the end of the simulated rain period,
   otherwise the final portion is silently dry.

## 施加到项目的修正（S10 落地）

- `scripts/08_forcing.py:write_rain` 与 `scripts/09_case.py` 现在都在 `t = N`
  追加末端点（值 = 末时刻值），保证 `[0, N]` 全时段有雨。
- 边界时间序列（QVAR/HVAR，`source/cuda/cuda_boundary.cu:linear_interpolate`）行为**不同**：
  `t < times[0]` 返回首值、`t >= times[last]` 返回末值 → **两端钳制**。
  已实测侧边界 QVAR `[0h,1h]` 模拟 2 h：注入 2 h 量 → 确认钳制。
  现有 E2/E1 的 `model.bdy` 恰有 240/217 个点（末点 t=239/216 h），
  `t≥t_last` 钳制到末值，**无需追加末端点**。
- 线性插值使模型实际施加量 = 梯形积分 `0.5*v0 + v1 + ... + v_{N-2} + 1.5*v_{N-1}`，
  与逐时求和相差 `0.5*(v_last - v0)`：E2 +0.02 mm（124.26→124.28），
  E1 +0.73 mm（651.50→652.24，+0.11%）。已记入 `manifest.rain.applied_net_mm`；
  影响远小于降雨产品不确定性，不再另作处理（重复时间戳的分段常数写法会触发 dt=0 → NaN，不可用）。
- 重复时间戳（用于分段常数表达）实测会产生 NaN，**禁止**使用。
