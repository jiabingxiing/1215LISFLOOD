# P24R1-00：冻结、盘点和可复现性基线

- 生成时间：2026-12-19T00:02:13+00:00 (UTC)
- 仓库：`/data/xiongjiabing/Projects/1215LISFLOOD`
- Git：branch `plan24-r1`，HEAD `1c889d75694ff598c10299018dd8554eb69a0411`，`1c889d7 PLAN23: record exit codes, honest unknown audit binary hash for pre-rebuild v3 runs, final test outputs`
- 工作区未提交改动：19 条（明细见 manifest；本轮未 stash/reset/checkout 丢弃用户更改）
- 本轮分支：`plan24-r1`（隔离分支）

## 1. 计划/P24-01 产物哈希

| 文件 | SHA256 |
|---|---|
| `PLAN.md` | `da22e14f9ae2993f…` |
| `PLAN22_S11_1.md` | `ef7f9fae70d6f02e…` |
| `PLAN23.md` | `b72c7fec50fc1821…` |
| `PLAN_24_R1.md` | `78795dff19eadda6…` |
| `reports/plan24/P24_01_CDR2_inventory.md` | `e6461a578e9cb950…` |
| `reports/plan24/P24_01_E1_timestamp_audit.md` | `ae08d999d64344e0…` |
| `reports/plan24/P24_01_station_geolocation.md` | `cc26108cf52f4705…` |

完整哈希见 `P24R1_00_hashes.sha256`。

## 2. E2 基线
- 目录：`runs/E2/50m-s11best-imerg`，文件 1461 个，总字节 14,071,267,036。
- 关键输入哈希：

| 文件 | SHA256 |
|---|---|
| `dem.asc` | `38910793c9fd2a304be49549e1b7f08c9b63284f599bb9e965ad7c52785b7806` |
| `manning.asc` | `0a95625adeb87c456de26621dbb60ddc7014962852a731ba4202833a8b5378fe` |
| `start.wd` | `74543e4d8ab38344ee30c5bf679a59ea978739096f8f67ac94775042c2cf618a` |
| `model.bci` | `d19c8f37254e2f334e6e940cc196d7af66e38499fe7a2d29812747ca44bd10c4` |
| `model.bdy` | `a7eaa657f7e4a444f9a29a357a999cb49f87655b348f02cbd612308db00c85c0` |
| `net_rain.rain` | `6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341` |
| `run.par` | `b896fd2ca02741e148ff6c99dac1037e343440f12797db29012870c8d72fb131` |
| `stage.stage` | `6208e7642fcf792823624bb8e8c4604c279eba8665a06ed301debc04a8a4e0b7` |
| `manifest.json` | `2a948a06825783acf3d162a00a6dfc4f52b4e46bfbfefcf2664d9fc2965a1cd9` |
- solver binary SHA256：`e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`（`models/lisflood-fp-8.3/build/lisflood`）。
- 输入栅格/降雨/边界/参数快照均在 `P24R1_00_hashes.sha256` 中。
- E2 参数快照（来自其 manifest）：{"n_c": 0.03, "k_c": 1.0, "k_f": 0.8, "dscale": 0.75, "rain_kind": "net_scs", "source": "imerg"}

## 3. 正式输入只读证明（执行后复核）

| 文件 | SHA256 |
|---|---|
| `data/processed/terrain/dem_main.tif` | `081b330b0af677334812dcb56a032bd46860a7965c43e5ec0a37238c5ff24435` |
| `data/processed/terrain/dem_smooth.tif` | `4111dac3ffc1c033588e9b3887708a3df2ea7aad54b6ae89bfd4bab17a007440` |
| `data/processed/terrain/dem.asc` | `3357cc6b82e7c6d1fde6100c3f4544466451e9ee7eb55fba47f642942a431df1` |
| `data/processed/channel/dem_channel_12.5.tif` | `11444fd51795469da177ae51a51eae6791a2578ab0ba585d967e2c7cb744f7e4` |
| `data/processed/channel/corridor_12.5.tif` | `a2bcfd662e117fd73a4bf2a345a5317e467a64eda9d0fcdca08c075b7a24ab5b` |
| `data/processed/channel/centerline_12.5.tif` | `c759fc6ce1af26a42beaef9a5108280551c68ec464da28b97a9e221ac6ba6ab5` |
| `data/processed/channel/channel_mask_12.5.tif` | `0c96b8a5cae2d7d80187cd69dd30c10101bbd8c3c51c13e9b653e188c1715c5e` |
| `data/processed/channel/width_12.5.tif` | `51edcab8518440ac604878dc7ad5dbf2224a09c6393dc5117753f1ad25783baa` |
| `config/sites.yaml` | `2ab97284afc9f9e5df91cb27f423c0e762919174aaf0f9a017a867a2b7ca6c64` |
| `config/channel.yaml` | `997db64b3bb963ba07ab1753e51b2a9ff990e0fdb4dd2e23e4a663c32b98491d` |
| `config/plan22.yaml` | `97f12a89156076b7d602e025535ed5b007e7a7b9fc06ed1b892282805cb4a645` |
| `config/plan23.yaml` | `21b57cef696ee95b07f393ebbedf5715e35df25f091ab1e4527544e7a3afcea5` |
| `config/events.yaml` | `5c89aa93ceadc7b28c39bc7357bdf0817098fa56cb320ee5e02a1cb286b47738` |
| `config/roughness.yaml` | `69080ccb5b7b75c8971f4ae1ebd1cdafde8ce6e9fc5edde0d493df2a75d8c0d4` |
| `reports/plan22/P22_10_S11_gate.json` | `567ce201ee5ecfee7325c5fe5e073cbd28f51b572f8ffaf90f222e6396d94643` |

## 4. SWOT 盘点
- Reach granule 文件 2821 个；Node 234 个（含下载日志等非 zip 已单独计数）。
- 宁明覆盖的 4 个 pass 的 granule 数：{'271_AS': 112, '299_AS': 130, '340_AS': 121, '577_AS': 107}（其它 pass 为五省区全量下载，单独留在归档中，不混入宁明时序）。
- pass 种类数：48；最大 pass 的 granule 数：130。
- granule version tokens：{'PGD0': 1319, None: 189, 'PIC2': 6, 'PID0': 1468, 'PID2': 73}
- **非 PID0 处理版本（早期测试/非当前处理基线）**：1398 个；示例：['SWOT_L2_HR_RiverSP_Reach_001_161_AS_20230726T231709_20230726T232514_PGD0_01.zip', 'SWOT_L2_HR_RiverSP_Reach_001_174_AS_20230727T100608_20230727T101744_PGD0_01.zip', 'SWOT_L2_HR_RiverSP_Reach_001_187_AS_20230727T213519_20230727T214521_PGD0_01.zip', 'SWOT_L2_HR_RiverSP_Reach_001_200_AS_20230728T082205_20230728T083056_PGD0_01.zip', 'SWOT_L2_HR_RiverSP_Reach_001_215_AS_20230728T213535_20230728T214553_PGD0_01.zip']
- 字节级重复组 0 组。

### SWOT CSV 字段/质量检查

| 文件 | 行数 | 列 | 时间范围 | 有效 WSE | 唯一 ID | 重复键行 |
|---|---|---|---|---|---|---|
| `ningming_reach_timeseries.csv` | 6883 | reach_id, river_name, time_str, wse, wse_u, slope, width, width_u, area_total, p_lon, p_lat | 2023-07-30T21:36:39Z – no_data | 4049 | 82 | 1966 |
| `ningming_node_timeseries.csv` | 302404 | reach_id, node_id, river_name, time_str, wse, wse_u, width, lon, lat, node_q | 2023-07-30T21:36:33Z – no_data | 160608 | 89 | 294276 |

说明：CSV 仅保留 P24-01 使用的子集字段，不含 `reach_q`/`node_q_b`/`wse_u` 质量位（Reach CSV 有 wse_u、Node 有 wse_u，但无变量质量标志）；质量字段需回到 granule 属性表（见 P24R1 SWOT 专项报告）。

## 5. GF-3 定位
- 旧项目交付目录：`/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/data/raw/ningming_validation/淹没深度验证数据-崇左宁明县`；文件清单（含 TIFF/aux.xml/shp/xml）：见 `data/processed/plan24_r1/gf3_product_inventory_00.csv`。
- 旧 Sen2GF3Floods 切片目录：`/data/xiongjiabing/Datasets/Sen2GF3Floods`（85932 个文件；256×256 切片，非宁明单一场景）。
- 原始 `.meta.xml` / incidence.xml / RPC：**未找到（原始元数据缺失）**。
- 仅找到 GeoTIFF 与其 PAM aux.xml（无采集时刻）；文件名只带日期。
- 旧项目归档 rar：`/data/xiongjiabing/移植1209/Sen2GF3Floods.rar`（存在=True，未解包改写）。

## 6. 结论与停止条件检查
- 项目路径存在；P24-01 产物完整（16 个数据/报告/图文件均可读）；SWOT Version D 可识别（PID0，早期 PGD0 单独标记）。
- 未改写正式 DEM、正式 config、E2 基线或 E1 原始输入；未启动求解器。
- P24R1-01/04/07/SWOT 审计可继续；GF-3 精确过境时刻不可恢复（转入时间区间方案）。

## 7. 产物
- `reports/plan24_r1/P24R1_00_inventory.md`（本文件）
- `reports/plan24_r1/P24R1_00_manifest.json`
- `reports/plan24_r1/P24R1_00_hashes.sha256`
- `data/processed/plan24_r1/swot_granule_inventory.csv`
- `data/processed/plan24_r1/gf3_product_inventory_00.csv`
- `config/experiments/plan24_r1/*.yaml`（5 个配置）
