# WP33-A：IMERG V07 半小时产品时间支持与单位审计

- 状态：`PASS`（只读审计）；生成：`2026-12-22T07:54:29+00:00`
- 脚本：`scripts/plan24_r2/24r2_wp33_forcing_semantics_audit.py`
- 输入：`data/raw/imerg/E2/*.HDF5`（593 文件）、`data/raw/imerg/E1/*.HDF5`（545 文件）
- 逐文件表：`WP33_IMERG_FILE_TIME_SUPPORT.csv`；日产品交叉核验：`WP33_IMERG_DAILY_CROSSCHECK.csv`

## 1. 产品识别（逐文件重读，不是只读一个样例）

E2/E1 全部文件逐字段统计：

| 项目 | E2 | E1 |
|---|---|---:|
| 文件数 | 593 | 545 |
| 产品版本（FileHeader:ProductVersion） | 07B×593 | 07B×545 |
| AlgorithmID | 3IMERGHH×593 | 3IMERGHH×545 |
| ProcessingSystem | PPS-NRT×593 | PPS-NRT×545 |
| TimeInterval | HALF_HOUR×593 | HALF_HOUR×545 |
| `Grid/precipitation` units | mm/hr×593 | mm/hr×545 |
| `_FillValue` | -9999.900390625×593 | -9999.900390625×545 |
| scale_factor / offset | 均未设置（float32 原值） | 均未设置 |
| shape | [1, 3600, 1800]×593 | [1, 3600, 1800]×545 |
| `Grid/time` units | seconds since 1980-01-06 00:00:00 UTC×593 | seconds since 1980-01-06 00:00:00 UTC×545 |
| 文件名版本 | V07C×593 | V07C×545 |
| DOI | 10.5067/GPM/IMERG/3B-HH-L/07×593 | 10.5067/GPM/IMERG/3B-HH-L/07×545 |

**结论**：两事件全部文件都是 GPM IMERG Late Run 半小时产品（3IMERGHH，HALF_HOUR，
`mm/hr`，fill −9999.9），不是半小时累计深度，不是两个 tile/重复文件/不同版本拼接。
文件名 `V07C` 而 `FileHeader:ProductVersion=07B`（PPS-NRT 即时处理标签），两者不矛盾，
但**写报告时必须注明处理侧版本是 07B**；本审计不把 NRT 07B 等同于延迟 Final 07。

## 2. 时间戳语义与覆盖

- `Grid/time` = seconds since 1980-01-06 00:00:00 UTC；`Grid/time_bnds` = [start, start+1800]。
- 每个文件 `time_bnds[0] == Grid/time[0]`，宽度 1800 s；文件名 `S` 时刻等于该起始时刻，
  `E` 时刻 = 起始 + 1799 s。逐文件：`all_time_equals_bnds_start=True`、
  `width1800=True`、`end=start+1799s=True`。
- **时间代表性**：该半小时的雨率代表区间起点标记的 [t, t+30min) 半小时，不是瞬时值也不是区间终点。

E2：文件 593，唯一时间戳 593（重复 0），
窗口 [window_utc）内 576 片，窗口外 17 片（最早 2026-07-12T16:00:00，最晚 2026-07-13T00:00:00）；
窗口内 288 小时，按片数分布 {2: 288}，相邻间隔集合 [1800] s。

E1：文件 545，窗口内 528 片、窗口外 17 片；
小时数 264，分布 {2: 264}，间隔 [1800] s。

**manifest 不一致登记**：原始下载 manifest 的 `n_granules`（E2 577 / E1 529）
比实际文件数少 16（E2 593 / E1 545）；
实际 593/545 个文件时间戳唯一、全部可读，窗口内 576/528 与 WP17 一致。
本审计**不修改**原始 manifest；在契约中规定以「实际文件逐文件 SHA + 窗口筛选」为准。

**窗口边界**：本地日界 [00:00, 次日 00:00) 转 UTC 后为 [前一日 16:00, 当日 16:00)；
E2 窗口内 2026-06-30 UTC 只有 16:30 前 16 片、2026-07-12 UTC 32 片（16:00 截断），E1 同理。
边界UTC日不完整是事件窗口设计所致，不是数据缺失；完整 UTC 日的核验见下节。

## 3. 独立量级核验（官方 3B-DAY-L / Early 日产品，不是区域自证）

用固定的 AOI（6×10，lat 21.9500–22.4500，
lon 106.8500–107.7500，cos(lat) 权重）比较
「窗口内半小时率 × 0.5 h 求和」与 NASA 日产品 `precipitation (mm/day)`：

| 事件 | 源 | 完整 UTC 日核验 | 最大 |diff| (mm) | 不完整日 |
|---|---|---:|---:|---|
| E2 | Late 3B-HHR-L vs 3B-DAY-L | 11 天一致 | 7.6e-07 | 2 天（窗口截断/无日产品） |
| E1 | Late 3B-HHR-L vs 3B-DAY-L | 7 天一致 | 5.41e-06 | 5 天 |
| E2（独立 Early 产品） | Early 3B-HHR-E vs 3B-DAY-E | 1 天一致 | 1.7e-07 | 0705 仅 1 片（部分日） |

完整日（48 片/日）与官方日产品逐日对齐到 1e-6 mm 量级；边界日因窗口截断、仅 16/32 片，
**不能**与全日产品直接比较。E2 Late 缺失日产品的窗口日为 0701–0712 全部具备（0630/0713 无日文件），
E1 下载日产品仅 0817–0824（窗口内 0825–0827 无下载，不能声称已核验）。

这对旧结论的影响：旧 `scripts/07_imerg.py` 把两片 `mm/hr` 直接相加（`hourly[k]=stack[idx].sum(axis=0)`），
在 units=mm/hr 下等价于 2× 高估的小时平均雨率；`E2_aoi_meta.json` 的
`unit="IMERG precipitation = mm per 30-min; 2 slices summed -> mm/h"` 是错误的旧解释。
**不覆盖旧文件**（历史证据保留），新契约改用 `mean`（等价于 ×0.5 h 的深度积分）。

## 4. 边界与局限

- 处理侧版本 07B（NRT）与产品名 V07C 的差别已登记；没有改判为 Final。
- 日产品交叉核验只在已下载日期上进行；E1 0825–0827 未下载，未核验。
- 半小时率的时间代表性只由产品元数据（`TimeInterval=HALF_HOUR`）与官方日产品积分一致性支持，
  没有独立的分钟级雨量计对照。
- 本审计不改任何历史输入/评分；`LEGACY_E2` 仍按原样归档，`RATE_SEMANTICS_CORRECTED` 只登记为诊断分支。
