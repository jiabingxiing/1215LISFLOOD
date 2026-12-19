# P24R1-09 候选 mask 与烧槽隔离决策

**Gate**：PASS

| 项 | 值 |
|---|---|
| ROI shortcut 基线→候选 | 12 → 0 |
| 中心线格丢失 | 0 |
| 真实汇流保留 | 76/83 |
| collision 显式 | 601 格（ROI 7） |
| 同一 reach 多分量（基线→候选） | 11 → 14（基线已存在，非本算法新增；已如实报告） |
| 候选走廊格 / 面积 | 433382 / 67.72 km²（基线 436502 / 68.20 km²） |
| REMOVED | 3120 cells |
| 候选 12.5m 烧槽（0.75） | 259.15 Mm³ |
| 正式 DEM/配置改写 | 否（仅写 data/derived/plan24_r1/topology/） |

## 50 m 聚合变体

| variant | burn_volume_Mm3 | mask_area_km2 | n_channel_cells | mean_incision_m |
|---|---|---|---|---|
| mean | 347.2 | 85.94 | 34374 | 4.012 |
| min_baseline | 601.3 | 85.94 | 34374 | 6.314 |
| partitioned | 544.4 | 85.94 | 34374 | 6.314 |

**决策**：本候选（gap removal + 50 m partitioned）通过几何门禁：ROI/全图非相邻 shortcut=0、中心线丢失=0、D8 汇流接触 76/83（基线 76/83）；12.5 m collision 601 格已显式输出。候选只作诊断候选，不覆盖正式 DEM；C2（E2 diagnostic replay）与 C3（E1 shadow topo candidate）在 WP11 中按可选运行登记，本轮不把候选升级为正式几何。
