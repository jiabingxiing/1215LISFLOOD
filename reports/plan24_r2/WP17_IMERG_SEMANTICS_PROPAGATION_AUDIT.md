# WP17：IMERG 单位/时间积分错误传播审计

- 状态：`PROPAGATED_TO_OFFICIAL_E2` — 只读/离线复算完成，**未改任何历史输入/结果**
- 执行：`.venv/bin/python scripts/plan24_r2/24r2_wp17_imerg_semantics.py`（rc=0；无求解器、无 GPU）
- 产出：`WP17_IMERG_PROPAGATION_MATRIX.csv`、`WP17_IMERG_RECOMPUTE.csv`、`WP17_RAIN_VOLUME_CONTROL.csv`、`config/experiments/plan24_r2/e2_rain_semantics_diagnostic.yaml`
- 证据来源：`data/raw/imerg/**/*.HDF5` HDF5 属性；`data/interim/imerg/*_aoi_meta.json`；`data/processed/forcing/*.rain`；`runs/plan24_r2/P24R2-C0-E2-BASE/manifest.json`（`rain` 段）；`scripts/07_imerg.py`、`scripts/09_case.py`、`scripts/08_forcing.py`、`scripts/plan24_r2/24r2_wp12_full_transit.py::_rain()`

## 1. 原始产品单位/时间语义（原始 HDF5 实测）

| 属性 | 实测值 |
|---|---|
| `Grid/precipitation` units | **`b'mm/hr'`**（`Units=b'mm/hr'`），LongName "Complete merged microwave-infrared … precipitation estimate" |
| TimeInterval | `HALF_HOUR`（FileHeader）；文件名 `...S160000-E162959` = 16:00:00→16:29:59 |
| `Grid/time` units | `seconds since 1980-01-06 00:00:00 UTC` |
| ProductVersion / Algorithm | 07B / 3IMERGHH 7.0 |
| 完整性（E2） | 576 个半小时文件 → 288 h × 2；`n_hours_with_2=288`, `n_hours_with_1=0`（无重复/无缺测） |
| 完整性（E1） | 528 个 → 264 h × 2；`n_hours_with_2=264`, `n_hours_with_1=0` |
| 时间窗（E2） | 本地 2026-07-01 00:00 → 2026-07-13 00:00；UTC 2026-06-30 16:00 → 2026-07-12 16:00（时区换算一致） |
| 时间窗（E1） | 本地 2026-08-18 00:00 → 2026-08-29 00:00；UTC 2026-08-17 16:00 → 2026-08-28 16:00 |

**语义：** 每个 30 min 文件给出的是**该半小时的雨率 mm/hr**，不是该半小时累计深度。
`rate(mm/hr) × 0.5 h = 该半小时深度(mm)`。**正确的小时深度 = 两片的 `mean(r1,r2)`（×1 h 时间积分；等价 (r1+r2)×0.5）**，不是 `r1+r2`。
旧 `scripts/07_imerg.py` 把两个半小时率**直接相加**（注释写 "mm per 30-min; 2 slices summed"），把 1 小时深度放大为 2 倍 → 见 §3 复算。

## 2. 传播矩阵（逐事件、逐输入）— 完整见 WP17_IMERG_PROPAGATION_MATRIX.csv

| target | 事件 | 是否 IMERG | 旧总深 mm | corrected | 传播裁定 |
|---|---|---:|---:|---:|---|
| **E2 C0 正式 `net_rain.rain`** | E2 | 是 | 124.2992 | 35.4634 | **AFFECTED__PROPAGATED_TO_OFFICIAL_E2** |
| E2 C0 降雨总量（6×9 0:240） | E2 | 是 | 233.9031 | 116.9516 | AFFECTED__PROPAGATED_TO_OFFICIAL_E2 |
| E2 IMERG 强迫文件（rain_total/net_scs/net_ga） | E2 | 是 | 247.1847 | 123.5923 | AFFECTED__PROPAGATED_TO_OFFICIAL_E2 |
| E1 IMERG 强迫 / E1 50m-base-imerg `net_rain.rain` | E1 | 是 | 781.78 → 653.0 net | 390.89 | AFFECTED__E1_SHADOW_ONLY（E1 仅影子） |
| E2 预热/初始场（spinup net_rain） | E2 | 否 | 0.0 | 0.0 | NOT_AFFECTED__ZERO_RAIN_SPINUP |
| WP12 上游 1272.4 km² 子流域 forcing | E2 | 是 | 502.18 | 251.09 | **CORRECTED_AT_USE__NOT_AFFECTED**（`_rain()` 读 cache[:288]/2.0） |
| 贵港 2024-09 降雨 | guigang | 否 | — | — | NOT_IMERG__ERA5_ONLY |
| 久隆 2024-09 降雨 | jiulong | 否 | — | — | NOT_IMERG__ERA5_ONLY |
| plan23_ext 扩展 E2 IMERG 强迫 | E2 | 是 | 237.59 | 118.8 | AFFECTED__EXTENSION_ONLY_NOT_FORMAL（非 C0 正式） |
| E2 ERA5 对照强迫 | E2 | 否 | 164.8 | 164.8 | NOT_IMERG__UNAFFECTED |

**逐项回答：**
- **正式 E2 C0 降雨输入：受影响**（`PROPAGATED_TO_OFFICIAL_E2`）——`runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain` 的 124.2992 mm 为旧的 `net_scs`；`manifest.rain.total_mm=233.9, net_mm=124.3`。旧 E2 所有文件、hash、指标保持原样（未覆盖）。
- **E2 预热/初始场：不受影响**（spinup net_rain 全 0，145 行 sum 0）。
- **WP12 上游子流域：不受影响**：`24r2_wp12_full_transit.py::_rain()` 取 `imerg_catch_hourly.npy[:288] / 2.0` → 251.089（=WP11 corrected）。缓存本身仍是旧求和 502.18，须记「cache 旧、使用处修正」。
- **贵港 2024、久隆 2024：不受影响**——两处所有 `rain.rain` 首行均为 `# ERA5 … anchor hourly uniform rain (degraded)`（贵港毛雨 135.50 mm），非 IMERG。
- **其它**：E1 同错同样受影响（E1 只 shadow）；plan23_ext 扩展 E2 也受影响（非正式目录）；ERA5 对照无此语义。

## 3. 旧流程 vs 正确流程复算（WP17_IMERG_RECOMPUTE.csv）

| 范围 | n 半小时 | n 小时 | 旧求和 mm | 正确平均 mm | 比值 |
|---|---:|---:|---:|---:|---:|
| E2 AOI 6×10 | 576 | 288 | **247.1846** | **123.5923** | 2.0 |
| E1 AOI 6×10 | 528 | 264 | **781.7798** | **390.8899** | 2.0 |
| E2 C0 6×9 0:240（沿用 WP11 复算） | — | 240 | **233.9031** | **116.9516** | 2.0 |

- `old_hourly_array_equals_sum=True`：`data/interim/imerg/E2_aoi_hourly.npy` 与 `a.reshape(288,2,6,10).sum(1)` 完全相等 → **旧流程可逐位复算**。
- 正确流程 = 同`a` 的 `reshape(...,2,...).mean(1)` 的 cos(lat) 面平均 → 与 WP11 的独立复算 251.0891 一致（子流域 288 h）。
- 时间积分因子：`mean(r1,r2)` 本质 = `(r1+r2) * 0.5`，即半个小时的 0.5 h 时间间隔因子已包含；不能把两个 rate 样本当作两个累计深度相加。
- 重复/缺失：`n_hours_with_2=288/288`（E2）、`264/264`（E1）；`n_hours_with_1=0`；无重复；无缺测（`fill_pixels_set_to_zero=0`）。时区、区间边界：window UTC 与 local 换算一致，半小时文件 startTime 以起始时刻标记。
- 所有数字由 `WP17_IMERG_RECOMPUTE.csv` 逐项列出；`WP17_IMERG_PROPAGATION_MATRIX.csv` 有每行的 evidence。

## 4. 控制体水量比较（不直接起 GPU 矩阵）— WP17_RAIN_VOLUME_CONTROL.csv

| 量 | 旧 | corrected | Δ |
|---|---:|---:|---:|
| 降雨体积（E2 C0 eval_official inflow.rain_m3） | 496.07 Mm³ | 141.53 Mm³ | −354.54 Mm³（−71.5%） |
| 占总入流比（boundary+rain） | 24.88% | 7.10% | −17.78 pp |
| rain_total 深（6×9 0:240） | 233.9031 mm | 116.9516 mm | −116.95 |
| net_scs 深（CN65） | 124.2992 mm | 35.4634 mm | −88.84（SCS 非线性放大 3.5×） |
| V0 初蓄 / boundary_inflow / E_mass 正式 | 212.525 Mm³ / 1498.09 Mm³ / 0.002465 | 同左（未改） | 0 |

**含义**：E2 C0 的正式降雨被高估约 2 倍（净雨 3.5 倍），雨量体积从 496 Mm³→142 Mm³，占总量从 24.9%→7.1%。**这是正式 E2 输入层面的既有缺陷**——**不改动**旧 E2 任何文件/哈希/评分；只建 `E2_RAIN_SEMANTICS_DIAGNOSTIC`（`config/experiments/plan24_r2/e2_rain_semantics_diagnostic.yaml`，`PREREGISTERED_NOT_EXECUTED__HUMAN_REVIEW_REQUIRED`）：只改雨量语义重新算 SCS，其它 C0 输入须逐位一致。
后续：先比深度/体积与控制体（本报告已完成）→ 再由人工决定是否短窗诊断/是否修正 E3 正式输入。**未运行任何新模型**；S11 = FAIL 原样。

## 5. 检查项清单（§3.2）

| 步骤 | 结果 |
|---|---|
| 1. 原始文件单位/半小时定义/时间标签/缺测 | `mm/hr`；`HALF_HOUR`；`Grid/time` seconds since 1980-01-06 UTC；fill -9999.9→0（`fill_pixels_set_to_zero=0`）；ProductVersion 07B |
| 2. 所有降雨处理脚本/配置/manifest 审计 | `07_imerg.py`（旧：两片求和）、`08_forcing.py`（SCS-CN 25… CN65）、`09_case.py`（6×9 裁剪域）、`24r2_wp12_full_transit.py::_rain()`（/2 修正）；guigang/jiulong rain 首行 ERA5 |
| 3. 逐事件依赖图 `raw -> temporal_integral -> spatial -> model -> run` | 见 WP17_IMERG_PROPAGATION_MATRIX；E2 的 `raw E2 hdf5 -> 07_imerg aoi_hourly(sum) -> 09_case 6x9 -> C0 net_rain -> C0 run` |
| 4. 复算旧/正确（×0.5 时间因子） | 见 §3；`old == sum` 已验证；corrected = mean 与 WP11 一致 |
| 5. 时区、区间边界、重复/缺失、权重、掩膜 | 通过；无重复/缺测；cos-lat weights 与 07_imerg 一致 |
| 6. 正式 E2 受影响时保持旧文件/哈希/指标，另建诊断 | `E2_RAIN_SEMANTICS_DIAGNOSTIC` 已预注册（未执行）；旧 E2 不动 |
| 7. 先比雨深/体积/控制体，不直接起 GPU | 已做 §4（深度/体积/占比）；未新 GPU |

## 6. 结论与停止点

- **正式 E2 → `PROPAGATED_TO_OFFICIAL_E2`**；E1 同错（shadow）；WP12 / 预热 / 贵港 / 久隆 **不受影响**；`plan23_ext` 扩展也受影响但非正式。
- 未改 C0、`net_rain.rain`、`model.bdy`、`stage.stage` 或任何 hash/评分；S11 FAIL / S12 LOCKED / `allow_e1_execution=false` 未变。
- 新产出仅报告/CSV/YAML/manifest/tests；**停止等人工审查**。
