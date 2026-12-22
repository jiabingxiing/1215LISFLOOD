# WP16-E：贵港 SAR 时间与足迹元数据初步核对

- 状态：`PASS`（只读；`SAR_TIME_OR_FOOTPRINT_UNRESOLVED` **未触发**）
- 证据：`reports/plan24_r2/WP16_SAR_METADATA.csv`（8 景）、`WP16_SAR_TIME_EVIDENCE.csv`、`WP16_ASSET_INVENTORY.csv`
- 原始：`2d_hydro_project/data/S1_gxhydro/sentinel1/guigang/S1A_IW_GRDH_1SDV_20240912T104222_20240912T104247_055631_06CAB0_5344.SAFE.zip`（1.7 GB，SHA 见清单）
- 读法：S1 SAFE `manifest.safe` 的 `safe:startTime`＝**2024-09-12T10:42:22.387643 UTC**，`stopTime`＝2024-09-12T10:42:47.385294 UTC

## 1. 场景 UTC 时间 → 北京时间

| 量 | 值 |
|---|---|
| SAFE startTime (UTC) | 2024-09-12T10:42:22.387643 (截到秒 10:42:22) |
| 北京时间 (UTC+8) | **2024-09-12 18:42:22** |
| 轨道/方向 | ascending，绝对轨道 55631，相对轨道 84，S1A，IW GRDH 1SDV（VV+VH），GRD |
| 入射角（annotation 中点） | 39.17°（VH 文件）；仅作参考 |
| footprint（4 顶点） | (23.546858,109.730522) (23.970835,112.207443) (22.464344,112.498627) (22.037149,110.049690) |

## 2. 与水文记录的时间差（可复现）

| 对照 | UTC | 本地 +08 | 与 scene 的差 |
|---|---|---|---:|
| scene | 2024-09-12T10:42:22 | 2024-09-12 18:42:22 | 0 |
| 记录 43.09 m / 10500 m³/s | 2024-09-12T06:00:00Z | 2024-09-12 14:00:00 | **−4 h 42 min 22 s**（记录早于 scene） |
| 官方洪峰 44.00 m | 2024-09-13T21:00:00Z | 2024-09-14 05:00:00 | **+34 h 17 min 38 s**（scene 早于峰） |

**→ 正确表述：场景在洪峰前 34 h 17 min 38 s（123,458 s），不是“峰值前 3 小时”。**

## 3. “峰值前3小时”旧口径的追查

- 在 1215LISFLOOD 与 2d_hydro_project 的可检索文本（md/json/yaml/py）中**未找到**“峰值前3小时”字样；`s1_compare.json` 的注记是“贵港站 09-12T14 洪峰段 43.09m/10500m3/s，景 09-12T10:42 略前于峰”，`s1_validation.md` 也写“洪峰期景（略前于峰）”。→ 旧“3 小时”无源文本，属于误转述。
- **候选来源（可复现的算式）：** 把 14:00（本地钟面）当作 UTC 去减 10:42:22 UTC，得 **3 h 17 min 38 s**（11,858 s）。把 43.09 m/10500 m³/s 的“洪峰段”误当洪峰，也会把这个差值说成“峰值前3小时”。这就是旧口径最可能的时区混读来源。
- 其它候选：模型 t_model_h=228 h → 09-12 12:00 CST（模型时刻的 Q peak）；scene 在其后 6 h 42 min；官方洪峰 09-14 05:00 → 34 h 17 min 38 s。没有一个候选支持“3 h”。
- **更正叙述**（不改任何原始元数据/旧文件）：`2024-09-12 18:42:22 CST` 的 S1 场景在官方洪峰 `09-14 05:00 CST` 前 **34 h 17 min 38 s**；与 09-12 14:00 的 43.09 m 记录相差 4 h 42 min 22 s（记录在前）。旧“峰值前3小时”是时区混读（14:00 当地钟面当 UTC → 3 h 17 min 38 s）。

## 4. 足迹、有效覆盖与模型交集（既有审计值，只读）

| 项 | guigang 09-12 | guigang 09-05 |
|---|---:|---:|
| AOI 覆盖率 | 0.743 | 0.578 |
| 有效 footprint cells | 51,095 | — |
| 有效 footprint km² | 510.95 | — |
| footprint_frac_of_domain | 0.206 | — |
| 观测水 cells | 1,129 | — |
| 观测水面积 in footprint | 11.29 km² | — |
| 阈值 | −17 dB（固定主口径） | −17 dB |

- 模型同刻：`t_model_h=228.0` → `res-0038.wd`（模型 09-12 12:00 CST；最近帧，与 scene 18:42 差 6 h 42 min 的离散步长，已登记）。
- **只在 SAR valid observation mask ∩ scene footprint ∩ model AOI ∩ valid terrain/model mask 的并集/交集内计算**；footprint 外不充 TN。
- 阈值敏感性（−19 到 −15 dB）与 foot 的 valid/invalid 由 WP18 系统处理（本轮只登记，不复算），**不得事后选 CSI 最大阈值作独立验证口径**。
- 历史 `-17 dB` 阈值仅复现主口径；`G17` 风浪/淹没植被漏提已登记。

## 5. 其他 SAR 景（WP16-E 汇总）

- 贵港 09-05：SAFE startTime 2024-09-05T10:50:22.737 UTC → 18:50:22 CST；ascending，orbit 55529，rel 157。
- 久隆 09-17：2024-09-17T10:50:23.432 UTC；久隆 09-05：2024-09-05T10:50:22.737 UTC。
- 宁明 S1 2024-09-10 10:58:33 UTC / 2024-09-12 22:50:45 UTC（DESCENDING，orbit 55638）。
- **宁明 GF-3（2026-08-06、2026-08-24）只有日期级标签，无 acquisition time/极化/入射角元数据**（P24R1-04：不可恢复，date_only；无 `*.meta.xml`） → 不得生成精确时刻；时间窗按日期级 ±6 h 假设，`SPATIAL_DIAGNOSTIC`。
- 全部 8 景的元数据见 `WP16_SAR_METADATA.csv`（含 file_sha256 未填 → 见 WP16_ASSET_INVENTORY 的 SAFE 完整哈希；GF-3 原 TIFF 哈希见 P24R1-04 清单）。

## 6. 限制

- 入射角只取到 VH 注释文件的 `incidenceAngleMid=39.17°`（另一极化注释值未逐项列出）；配准误差 UNKNOWN；许可 UNKNOWN。
- 「场景 09-12 10:42 UTC 与水文记录的时间」核查只基于 SAFE manifest + guigang_stations.yaml 的公开记录；无更原始水文档案可核。
- 未改任何原始元数据；未重算任何 SAR 指标。
