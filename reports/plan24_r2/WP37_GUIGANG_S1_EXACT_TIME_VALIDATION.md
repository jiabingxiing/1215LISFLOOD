# WP37：贵港 Sentinel-1 精确成像时刻、footprint 与误差分区验证

- 状态：`DIAGNOSTIC_ONLY`；时间为 2026-12-22T09:46:31+00:00；脚本 `scripts/plan24_r2/24r2_wp37_s1_exact_time_validation.py`
- 只读，不跑模型；不改 SAR 原文件/掩膜/评分；不作独立验证结论。

## 1. 场景锁定（精确时间）

- 场景：`S1A_IW_GRDH_1SDV_20240912T104222_20240912T104247_055631_06CAB0_5344.SAFE.zip`；
  ASCENDING，absolute orbit 55631，relative orbit 84，VV+VH，入射角 39.17°，L1 GRD。
- 成像时刻：UTC 10:42:22.387643；**本地 2024-09-12 18:42:22 +08**；相对 09-03 00:00 +08 的
  **t_model = 234.706 h**。不是旧口径 228 h / “峰值前 3 小时”。
- 处理级别 L1 GRD；**无 RTC/geolocation 校正记录，配准误差 UNKNOWN**；水体处理链为
  `stage3/s1_water_extract v2 (fixed -17 dB)`，其生成脚本不在本仓 → 掩膜不可独立重生成。
- 洪水峰值 2024-09-14 05:00 +08；成像早于峰 34 h 17 min 38 s。

## 2. 时间支持：234/240 与“235 不存在”

模型 6 h 快照；**没有 235 h 快照**。因此：
- 真实快照 t=234 h（图像前 42.3 min）与 t=240 h（图像后 5 h 17.6 min）**两帧并列保留**；
- 在 `t=234` 与 `t=240` 的**水深状态**上按 f=0.11769 线性插值到 234.706 h 再取阈值（状态插值），
  不是对 CSI 插值；这是**夹逼诊断**，不是真实快照；
- `t=235` 在 `WP37_S1_TIME_WINDOW_METRICS.csv` 中显式记为 `NOT_AVAILABLE`（TP/FP/FN/TN/CSI 均为空），
  绝不用 234/240 冒充，也不选 CSI 更高的时刻当观测时刻。

| 时刻 | 说明 | TP | FP | FN | TN | CSI | POD | FAR | F1 | Area bias |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 228 (legacy) | UTC 当时区混读的旧口径，仅参照 | 736.0 | 8527.0 | 393.0 | 41439.0 | 0.0762 | 0.6519 | 0.9205 | 0.1416 | 7.205 |
| 234 | 图像前真实快照 | 747.0 | 8886.0 | 382.0 | 41080.0 | 0.0746 | 0.6616 | 0.9225 | 0.1388 | 7.532 |
| 240 | 图像后真实快照 | 751.0 | 9082.0 | 378.0 | 40884.0 | 0.0735 | 0.6652 | 0.9236 | 0.137 | 7.709 |
| 234.706 | 状态夹逼（非快照） | 749.0 | 9030.0 | 380.0 | 40936.0 | 0.0737 | 0.6634 | 0.9234 | 0.1373 | 7.662 |
| 235 | **NOT_AVAILABLE** | — | — | — | — | — | — | — | — | — |

- 三帧 CSI 在 234/240/234.706 间变化很小（0.0746 / 0.0735 / 0.0737），
  但**不据此**选择时刻；主报告同时给出。
- TN 只在 valid footprint 内定义；footprint 外（约 79.4% 模型域）为 UNOBSERVED，不计干地/假警报。

## 3. Footprint 与掩膜语义

- valid footprint = **51095 格 / 510.95 km² = 模型域 20.6%**；
  obs water（官方 −17 dB total water）= 1129 格 / 11.29 km²。
- 分层（均为 t=234 的 TP/FP/FN/TN）：永久水（0905/0912 均为水）、事件新增水（0905 陆→0912 水）、
  失水、陆地、**possible water（−17<σ≤−14 dB）**、**layover/shadow 代理**（100 m DEM 坡度>25° 或 5×5 起伏>80 m）、
  WorldCover 地类（50 建筑、10/20/30/40/90/95 植被/湿地）。明细见 `WP37_S1_REGION_STRATIFICATION.csv`。
- 掩膜不确定性：阈值 −19…−15 dB 的 CSI 区间（t=234 主口径）0.0493–0.0914，
  单调；official −17 dB mask 与 sigma 阈值重算的 obs 格数略有差异（见 CSV），主口径固定为官方 mask。
  **不按 CSI 最大选阈值或时刻**。
- **覆盖限制：** 0905-vs-0912 变化检测栅格只覆盖 valid footprint 的一部分（footprint 内 16,816 格有变化分类，
  **34,279 格（67.1%）为 255 无对比覆盖**），且 official −17 dB obs water 1,129 格中仅 257 格落在变化检测覆盖内。
  → 永久水/事件新增/失水/陆地分层只在变化检测可对比区内解释，不能当作全 footprint 分层；其余单列为
  `change_compare_unavailable`（即“变化检测覆盖不足”，不是陆地/干地）。报告主指标 CSI 不依赖该分层。
- 分层结论（数值见 CSV）：在变化检测可对比区内，**FP 远大于 FN**（整体过淹/错位），且集中在永久水与事件新增水层；
  植被层 FP 高，部分可能是植被/建成区造成 SAR 低后向散射与模型淹没语义错配（未辨明，列为不确定）；不足部分是
  变化检测未覆盖区（`change_compare_unavailable`），其误差不能归因于永久水/地类。
  layover/shadow 代理在 footprint 内 182 格；因 100 m DEM 平滑，真实 SAR 叠掩/阴影几何未复算，
  以 UNKNOWN 登记。

## 4. 误差分区与空间形态

- t=234 边界距离：sim→obs 平均 25.82 km（p95 46.116），
  obs→sim 平均 0.038 km（p95 0.1）；
  FSS n=3/5/7/9/11 = 0.2258/0.2412/0.2417/0.2401/0.2387。
- 形态：FP 远高于 FN 且边界距离大 → **模拟淹没范围远大于 SAR 总水体且河槽/洪泛区位置错配**；
  不是“单纯局部缺失”。存在局部遮挡/植被/建成区误判成分，但不能解释主误差。模型 DEM/河道为参数化/100 m 平滑，
  易把河谷平原整体判为可淹没；SAR 风浪/淹没植被会压低后向散射（G17 已登记）——两者都被保留为不确定，不作阈值调参。
- **未识别**：真实 SAR 叠掩/阴影、入射角/极化影响、RTC/配准误差（UNKNOWN）；因此不作绝对精度/独立验证结论。

## 5. B0/B1 对比与 CPU 身份（只读引用 WP26）

- 历史 B0 与 B1-H1 是不同二进制（Path A `BLOCKED_SOLVER_IDENTITY`）；
- 可比较的只有 `P24R2-WP26-B0_CPU_CONTROL` 与 `P24R2-WP26-B1_CPU`（同一 Linux CPU 全双精度 8.1 二进制、仅 yujiang.bdy 不同）。
  两 run 的 SAR t=234/240 指标见 `WP37_S1_CPU_IDENTITY_COMPARISON.csv`；B1 的差异**不得**归因于边界条件而推广到
  历史 GPU，也不得作为独立验证。该表只证明：在该 CPU 参考下边界缩放对 SAR 重叠度的影响方向/量级。
- 历史 B0 GPU 的数值仅作参考列在同一 CSV 的 `B0_historical_GPU` 行，不与 CPU 行混为同一 solver。

## 6. 产物

| 文件 | 内容 |
|---|---|
| `WP37_S1_SCENE_LOCK.csv` | 场景/轨道/极化/入射角/地理定位/处理链/许可 |
| `WP37_S1_TIME_WINDOW_METRICS.csv` | 228/234/240/234.706/235 的时间窗口与全指标、FSS、边界距离 |
| `WP37_S1_THRESHOLD_SENSITIVITY.csv` | −19…−15 dB × 234/240/bracket |
| `WP37_S1_MASK_UNCERTAINTY.csv` | footprint/未观测/可能水/代理/阈值与时间口径 |
| `WP37_S1_REGION_STRATIFICATION.csv` | 永久水/新增/失水/陆地/可能水/代理/WorldCover 分层 |
| `WP37_S1_FOOTPRINT_AND_QC.geojson` | valid footprint、obs water、永久/新增、代理、模型域 bbox |
| `WP37_SAR_MODEL_CONFUSION_MAPS/` | 三帧 TP/FP/FN/TN 图 + 分层误差柱状图 |
| `WP37_S1_CPU_IDENTITY_COMPARISON.csv` | 同二进制 CPU 配对 + GPU 参考 |
| `wp37_manifest.json` | manifest |
