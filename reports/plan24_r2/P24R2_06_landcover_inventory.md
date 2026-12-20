# P24R2-06 CLCD 与 Esri 本地数据清点和元数据审计

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_06_landcover_inventory.py`（rc=0）。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_06_landcover_inventory.py`；未修改任何原始数据文件（全部只读）。
4. **正式文件未改证明：** 两个数据目录递归清单 + SHA-256（`clcd_inventory.csv`、`esri_inventory.csv`）只读采集；压缩包完整性 OK。
5. **输入/输出哈希：** 全部原始文件 SHA-256 见两份 inventory CSV；汇总 `manifests/plan24_r2/landcover_source_manifest.json`。
6. **测试：** `tests/plan24_r2/test_landcover_inventory.py`；全量结果见 P24R2-11。
7. **量化结果：** 见 §1–§3。
8. **证据等级：** `OBSERVED`（本地文件、随附工作簿、栅格元数据、直方图）；类别语义（Esri）与许可 `UNKNOWN`/`INFERRED`（本地无说明文件，须人工核验）；产品版本/年份字段 `UNKNOWN`（文件名供参考，非依据）。
9. **未解决问题：** 见 §4。
10. **下一步允许性：** 允许进入 P24R2-07（统一分类与面积分数）：两源均有可用于映射的类别体系与域内有效覆盖；无效/云像元已独立标记。

## 1. 文件清单（摘要）

- CLCD：37 个文件（全图 tif、广西省切片 tif、34 省切片 zip、分类体系 xlsx）；zip 完整性 OK（34 条目）。
- Esri：8 个图幅（47/48/49/50Q+R，20250101–20251231）。
- 完整清单：`reports/plan24_r2/clcd_inventory.csv`、`reports/plan24_r2/esri_inventory.csv`。

## 2. 栅格元数据与域覆盖

| 源 | 分辨率 | CRS | dtype | NoData | 域四角全含 | 域内 NoData 占比 | 域内 Cloud 占比 |
|---|---|---|---|---|---|---:|---:|
| CLCD v01（广西切片） | 30 m | Albers（自定义） | uint8 | 0 | True | 0.000002 | —（无云类） |
| Esri 48Q | 10 m | EPSG:32648 | uint8 | 0 | True | 0.000000 | 0.000083 |

- 其余 Esri 图幅（47Q/49Q/50Q、*R）域四角不全含（跨 UTM 带；域框已按各图幅真实 CRS 变换后判定），不进入域统计。
- CLCD 全图（Albers 等积）与广西切片域覆盖一致；域内 NoData ≈ 1.8e-6（边缘）。

## 3. 类别体系与语义（映射依据）

| CLCD 代码 | 类名 | Esri 代码 | 类名 |
|---|---|---|---|
| 0 | NoData | 0 | NoData |
| 1 | Cropland | 1 | Water |
| 2 | Forest | 2 | Trees |
| 3 | Shrub | 3 |  |
| 4 | Grassland | 4 | Flooded vegetation |
| 5 | Water | 5 | Crops |
| 6 | Snow/Ice | 6 |  |
| 7 | Barren | 7 | Built area |
| 8 | Impervious | 8 | Bare ground |
| 9 | Wetland | 9 | Snow/ice |
| 10 |  | 10 | Clouds |

- CLCD 类别表来源：随附工作簿 `CLCD_classificationsystem.xlsx`（OBSERVED；1–9 类 + 0=NoData）。
- Esri 类别语义：本地无说明文件，按公开产品文档转写（INFERRED，需人工核验）；云类=10 已作为有效性掩膜单列。
- 两源年份（文件名均 2025）与语义不同：只能作为 2026-07 事件的**静态土地覆盖代理**，不能表示洪水时刻瞬时地表状态。

## 4. 许可与未解决问题

- **许可 UNKNOWN：** 两个数据目录均无许可/README 文件；CLCD（武汉大学/CLCD 团队）与 Esri（Esri/Impact Observatory）的使用与再分发条款须人工核对后才可对外发布派生产品。
- 版本/观测年份字段 UNKNOWN（无内嵌元数据）；Esri 类别语义需人工核验。
- Esri 无本地 9 类说明文件 → `Flooded vegetation`（4）与 `Rangeland`（11）的语义边界需在 P24R2-07 crosswalk 中保守映射。
- 未下载任何外部数据；未修改原始文件。
