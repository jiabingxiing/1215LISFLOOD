# P24R1-04 GF-3 原始产品溯源与获取时间审计

本报告只依据本地交付文件与公开发布记录；不对原始产品重命名、移动或改写。工具：`src/lfp/diagnostics/plan24_r1/gf3_metadata.py`，脚本：`scripts/plan24_r1/24r1_04_gf3_metadata_audit.py`。

## 1. 原始交付清单

目录：`/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/data/raw/ningming_validation/淹没深度验证数据-崇左宁明县`

共 42 个文件；逐文件大小与 SHA256 见 `data/processed/plan24_r1/gf3_product_inventory.csv`。

| 文件 | 大小_mb | 尺寸 | 类型 | 日期标签 |
|---|---|---|---|---|
| 宁明县8月6日SAR影像.tif | 96.2 | 10870×8780 | ['uint8'] | 2026-08-06 |
| 宁明县8月24日SAR.tif | 122.7 | 10870×11249 | ['uint8'] | 2026-08-24 |
| GF3_8月6日水体_宁明县.shp |  | 矢量 | water mask (value) | 2026-08-06 |
| GF3_8月24日水体_宁明县.shp |  | 矢量 | water type=second | 2026-08-24 |
| GF3_8月6_24日水体淹没范围_宁明县.shp |  | 矢量 | suspect difference | 2026-08-06/24 |

## 2. 元数据可得性与时间结论

- 交付目录仅有 TIFF、TFW、`.tif.aux.xml`（GDAL/ArcGIS 统计数据）、`.ovr`、`.vat.dbf`、SHP 及其 `.shp.xml`（ArcGIS 处理记录）。**没有** `*.meta.xml`、`*.incidence.xml`、RPC、轨道或缩略图文件。
- TIFF 标签只有 `AREA_OR_POINT=Area`、`DataType=Generic`、统计量；没有获取时间。`.aux.xml` 的 Histograms 是像元值直方图，不是时间。
- SHP 的 `.shp.xml` 只记录 2026-09-04 的 Clip/Erase/ExportFeatures 处理时间；这是二次处理日期，不是 SAR 成像时间。
- 两期 acquire time **不可恢复**。唯一可用时间证据是文件名日期（2026-08-06、2026-08-24），精度=date_only。旧项目登记 2026-08-24 08:00 本地 ±6 h 仅为不确定性假设（`ningming_gf3_20260824.json`），**不是观测精度**。
- 因此本轮不报告精确过境时刻；时间窗检验用日期级时间窗（见 P24R1-06 协议）。

## 3. 成像属性与可比性

- 单波段 uint8，DN 0–254；0 占约 46%（8/6 44,416,904 像元）与 42%（8/24），0 被当作 NoData/无效，但**没有** nodata 标记；255 也存在（8/6 约 75 万像元），需在掩膜处理中单独识别。
- 极化、成像模式、入射角、观测方向、处理级别、辐射定标、几何校正状态均**未记录**（NOT_RECORDED/UNKNOWN）。两期虽同为同一交付目录的单波段 uint8、同 CRS/分辨率/宽度（10870 列），但不能证明同模式、同极化或相近入射角，**固定阈值比较强度的可比性风险必须保留**；因此在 P24R1-05 中只做阈值敏感性，不把单阈值当唯一真值。
- 8/6 有 8780 行、8/24 有 11249 行；北界一致（22.3779°N）、西/东界一致；8/24 向南多 3.55 km（更覆盖下游），8/6 缺少该南段。共同有效区由两期`raw>0` 取交（P24R1-05）。

## 4. 8/6→8/24 差值 SHP 的内部来源

SHPXML 处理链直接显示：

1. `Clip GF3-8月24日水体 宁明县-行政边界`（2026-09-04 11:12:18）
2. `Erase GF3_8月24日水体 GF3_8月6日水体`（2026-09-04 11:13:28）
3. `ExportFeatures GF3_8月6_24日水体淹没范围 → GF3_8月24日水体_宁明县.shp`（2026-09-04 11:36:57）

而所谓“8月6_24日水体淹没范围”的 SHP 自身的 `.shp.xml` 也记录同一 Clip + Erase 链（11:13:28 / 11:36:21）。这解释了 P24-01 发现的“差值 SHP 与 8/24 水体 SHP 逐要素相同（7,924 个 type='second'，面积约 130.1 km²）”：它不是 8/6—8/24 差分，而是 8/24 水体剪除 8/6 水体后再被覆盖导出到 8/24 命名文件的副本。**本轮不使用该 SHP 作为差分**，全部从两期原始 TIFF 重新生成。

## 5. 与 E1 / 官方峰值 / SWOT 的时间对齐

| source | kind | time_local | time_utc | precision | note |
|---|---|---|---|---|---|
| GF-3 scene label 2026-08-06 | date_only | 2026-08-06 | nan | date_only | 文件名日期；不是过境时刻；窗口=整日未知 |
| GF-3 scene label 2026-08-24 | date_only | 2026-08-24 | nan | date_only | 文件名日期；不是过境时刻；旧项目约定 08:00±6h 仅为假设 |
| E1 Excel hourly table 宁明 peak | hourly | 2026-08-24 23:00 | 2026-08-24 15:00 | 1 h (整点) | E1 小时表最大值；与公开 00:40 差 1 h40 min，不自动修正 |
| Official/public 宁明 peak | instant | 2026-08-25 00:40 | 2026-08-24 16:40 | 10 min (公开表述) | 广西水利厅/政府网公开峰现 |
| Official/public 宁明县城 peak | instant | 2026-08-25 07:30 | 2026-08-24 23:30 | 10 min (公开表述) | 仅官方峰值；E1 无连续小时过程 |
| Official/public 龙州 peak | instant | 2026-08-25 03:10 | 2026-08-24 19:10 | 10 min (公开表述) | 左江龙州站，下游边界参考 |
| E1 simulation window start/end | hourly | 2026-08-20 00:00 → 2026-08-27 00:00 | 2026-08-19 16:00 → 2026-08-26 16:00 | 1 h | E1 事件窗口（Asia/Shanghai） |
| SWOT 2026 passes (E1-period candidates) | date_only | 2026-08-01..2026-08-27 | nan | pass time in filename (UTC) | Reach/Node 文件 time_str 为 UTC 过境时刻；与 GF-3 日期同日者见 P24R1_SWOT_field_audit.md |

要点：GF-3 2 期只有日期；E1 宁明小时表峰值 8/24 23:00 与官方实测 8/25 00:40 相差 1 h40 min（不同时间定义，不自动修正）；E1 无县城/那堪逐时序列，县城只有官方峰值 8/25 07:30；SWOT 过境时刻来自文件名/DBF UTC，与 E1 期间存在 8 月的 pass（见 SWOT 审计）。

## 6. 主要结论与限制

1. 精确 acquisition time：**不可恢复**（停止条件触发），只保留日期与 ±6 h 来源明确的不确定性假设；不编造具体时刻。
2. 原产品未被改名/移动；全部哈希见 provenance manifest。
3. 两期可比性风险（模式/极化/入射角未知）已登记；分类必须做阈值敏感性。
4. 差值 SHP 已确认是 8/24 的副本链；P24R1-05 重新生成独立掩膜与差分。
5. E1 时间轴与公开峰值的 1 h40 min 差异不自动修正；GF-3 时刻不选 CSI 最优。
