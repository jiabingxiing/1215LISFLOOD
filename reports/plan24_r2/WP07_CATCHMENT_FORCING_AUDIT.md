# WP07：明江上游 1270 km² 来流不确定性——流域/强迫审计与流量集合

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`（审计+集合建成；`provisional_diagnostic_ensemble`）。**没有宣称该 1270 km² 已有实测约束**——原 UNKNOWN 转为"可量化的先验集合"。
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp07_catchment_forcing.py`（rc=0，离线，~40 s（含 593 个 IMERG HDF5 0.1°子集读取 17 s））；`24r2_wp07_short_window.py`（rc=0，14 个 6 h GPU 3 run 各 5.2–7.2 s）。无全事件 run。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_wp07_catchment_forcing.py`、`24r2_wp07_short_window.py`；D8=`/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif`；该 1270 km² 流域用**东边界 12.5 m 行 3474–3518、列 6719 的 45 格入流段**做 D8 上游 BFS。
4. **正式文件未改证明：** 只读 `data/processed/channel/upa_12.5.tif`、`data/raw/imerg/E2/*.HDF5`、`data/raw/era5/E2/*`、`data/processed/forcing/E2_*`、`data/processed/hydro/E2_hydro_long.csv`、C0 `stage_probes.json`；只写 `reports/plan24_r2/WP07_*`、`manifests/plan24_r2/P24R2_WP07_catchment_forcing.json` 与 `runs/plan24_r2/P24R2-WP07-{CACHE,SHORT}/`（scratch）。C0 参考几何、S11/S12、E1、正式输入哈希未动。
5. **输入/输出 SHA-256：** `manifests/plan24_r2/P24R2_WP07_catchment_forcing.json`（输出 3 文件哈希 + ensemble 范围）。
6. **测试：** `tests/plan24_r2/test_wp07_catchment_forcing.py`（流域面积≈upa、降雨集合结构、Q 集合字段/范围、YAML、短窗 CSV）。
7. **量化结果：** 见 §1–§5。关键：**1270 km² 流域实测=无站（UNKNOWN）**；D8 子流域 159,550 格≈**1,272.4 km²**（边界 upa=1,269.4）；IMERG 子流域面雨 **502.2 mm**（288 h） vs ERA5 180.5 mm（比 2.78），峰值 53.0 vs 7.9 mm/h；12 成员集合 volume 100.5–521.7 Mm³、peak 458–3,788 m³/s、峰时 112–123 h；**最要命的事实：C0 的 bci 无 east 边界，1270 km² 未注入**（并净雨/初场）。
8. **证据等级：** `OBSERVED`（upa、D8、边界段、IMERG/ERA5 数值）；`REPRODUCED`（D8 面积≈upa、集合闭合）；`DIAGNOSTIC`（SCS-Nash 与面积比均为先验，不是率定）；`INFERRED`（subbasin 面积权重）；`UNKNOWN`（真实 1270 来流过程、真实 CN/汇流、雨量站缺失）。
9. **未解决问题：** ①**1270 km² 来流在 C0 中没有作为边界注入**（bci 无 east P 边界，流域主要在模型域外，出界段仅 0.55 km），实际并入 net_rain/初场——**这是本项的最大未解**；②无雨量站/雷达观测可校核，IMERG 与 ERA5 的 2.78 倍差异只反映降雨源间偏差；③SCS-CN 的 CN 与 Nash k 无本流域率定资料（取自先验范围）；④短窗 6 h 对边界扰动不敏感（见 WP07_SHORT_WINDOW_SENSITIVITY_REPORT §）；⑤所有为 DIAGNOSTIC，不能宣称 S11 已受边界约束。
10. **下一步允许性：** 不得据此宣布 S11 PASS；不得优先调 n（裁定：若边界高度敏感优先完善水文输入）。**不得启动 R1/R2 全尺度矩阵**（WP06 未过）；本 WP 未改 C0 输入。下一项：把本集合作为 **单因素边界敏感性** 的候选（长窗或 R1/R2 阶段），先按 WP06 门禁要求。

## 1. 1270 km² 子流域的几何（D8 反推）

| 项目 | 值 |
|---|---:|
| 东边界入流段（12.5 m 网格） | 行 3474–3518，列 6719（45 格，0.55 km）；upa = 1269.4 km² |
| D8 上游 BFS（MERIT n20e105，1 ESI） | **159,550 格 × 约 7,970 m² = 1,272.4 km²**（与 upa 1269.4 一致，差 0.24%） |
| 范围 | lon 107.70–108.17°E，lat 21.87–22.25°N；质心 107.94°E,22.07°N |
| 与模型域的关系 | 流域主要**在模型域外**（模型东边界≈107.72°E）；只有出口一小段在域内 |
| 汇流方向 | D8 自东向西汇到边界段（入流方向向东边界内），河网沿沟谷 |

**关键事实（WP04 复述，已独立核）：** C0 的 `model.bci` **没有 east 边界的 P 边界**（只有 `upstream`=那堪 80703500 与 `zuojiang`=龙州 80702200 两个 QVAR 点源与 n/s 闭合/FREE）；即 **1270 km² 来流在 C0 正式 run 中未作为边界注入**（其产流并入 `net_rain.rain` 面雨/初场假定）。因此本 WP 的 1270 km² "来流"不是一个已启用的边界。

## 2. 降雨资料与时间语义（逐项）

| 源 | 空间/时间分辨率 | 时区 / 语义 | 缺测 | 子流域总量 | 峰值 |
|---|---:|---|---:|---:|---:|
| IMERG Late V07C（593 个 HDF5，30 min） | 0.1°×0.1°，30 min → 逐时 | 文件名 UTC；值=mm/30min 累加→mm/h | 0（576/576 全 2 片） | **502.2 mm**（288 h；48–288 h 450.9） | 53.0 mm/h @ h=96 |
| ERA5（open-meteo，12 点） | 点，逐时；`time` 无时区（meta `utc_offset_seconds=28800` → Asia/Shanghai） | mm/h | 0 | **180.5 mm** | 7.9 mm/h |
| 域内面积均值（对照，`E2_imerg.rain`） | — | — | 0 | 247.2 mm | 9.4 mm/h（域均） |
| ERA5 域内面积均值 | — | — | 0 | 164.8 mm | 4.45 mm/h |
| 雨量站 / 雷达 | **无可用逐时雨量站序列、无雷达** | — | — | — | — |

- **面积权重（非等权）：** IMERG 用 D8 mask 落到 0.1° 格的面积分数（23 格非零，最大格 9.1%）；ERA5 12 点按到质心的反距离平方权重（最大 34.5%）。**NoData 设 0** 按面积比例归一。
- **时间统一**：`epoch_s = sim0(1782835200)+h*3600`，`time_local` 为 UTC+8 ISO；详见 `WP09_TIME_AXIS_CONTRACT.json`。
- **偏差**：子流域 IMERG/ERA5 = 2.78（AOI 1.50）；这是"降雨偏差"不确定性的直接量（不做单一 ±%）。
- 邻近/下游站可用于区域化的资料（**不是本流域观测**）：在妙 80703400（upa 1880）、那堪 80703500（3087）、宁明 80704000（4280）、县城 80704100（6088），E2 有 191–192 h 的 Q/Z 序列。

## 3. 两条独立先验路径（Q 集合）

交付：`WP07_QUP_ENSEMBLE.csv`（12 成员）。每条字段：volume_m3、peak_m3s、peak_time_h、rise_slope_m3s_per_h、peak_width_h、recession_tau_h、effective_rain_mm、runoff_coeff、mass_balance_error。

- **路径 A：SCS-CN + Nash 单位线**（事件降雨—径流；IMERG 子流域雨，9 成员 CN∈{60,65,75}×k∈{5,9,14}，另 1 个 ERA5 分支）：
  - CN 60→75 的 effective rain 343.9→413.2 mm（runoff coeff 0.68→0.82）；volume 428→522 Mm³；peak 1,925–3,788 m³/s；峰时 112–123 h。
  - ERA5 分支（CN65,k9）：effective rain 80.9 mm、volume 100.5 Mm³、peak 458 m³/s。
- **路径 B：在妙 80703400 观测按面积比** `Q1270 = Q_在妙 × (1270/1880)^α`，α∈{1.0,0.7}：
  - volume 206.6 / 232.4 Mm³；peak 1,729 / 1,945 m³/s；峰时 114 h。
- **全体 12 成员：** volume **100.5–521.7 Mm³**（不含 ERA5 分支 206.6–521.7）；peak **458–3,788 m³/s**（不含 ERA5 1,729–3,788）；峰时 **112–123 h**。
- 分解的不确定性：rainfall bias（IMERG vs ERA5 ×2.78）、runoff coefficient（CN 60–75 0.68–0.82）、concentration time（k 5–14 h → 峰时 112–123）、time shift（±3 h 短窗）、model structure（A vs B）；**不加总成单一 ±%**。
- `WP07_BOUNDARY_UNCERTAINTY.yaml`：以上结构与范围（`provisional_diagnostic_ensemble`，不是概率分布）。
- `WP07_RAINFALL_ENSEMBLE.parquet`：288 行×10 列（hour_idx/time_local/time_utc/epoch_s/imerg_catch_mm_h/era5_catch_mm_h/imerg_aoi_mm_h/era5_aoi_mm_h/两个 cum）。

## 4. 短窗敏感性（摘要，详见 `WP07_SHORT_WINDOW_SENSITIVITY_REPORT.md`）

冻结 C0/R0/求解器，仅改 `upstream` QVAR：W1=136–142 h、W2=150–156 h（6 h），7 个成员×2 窗=14 run（GPU 3，rc=0）。**结果：±20% 边界幅值在 6 h 内对两站水位影响 ≤0.02 m**（W1 县城 +0.013 m/−0.012 m；W2 县城 +0.018 m/-0.017 m），时间移位 ±3 h ≤0.04 m——**6 h 关键洪峰窗对上游边界不敏感（那堪→宁明传播 ~22 h）**；不能据此说边界不重要，只是 6h 窗不足以判别。短窗 E_mass 2.4–7.4% 是快照初值/账本口径，不能与 S11 0.0025 比较。

## 5. 裁定（按路线图）

- 既有 `UNKNOWN（主导）` 现在有可量化先验区间（§3），但仍以 `DIAGNOSTIC` 级别使用。
- **若模型输出对边界成员高度敏感，优先完善水文输入；不得优先调 n。** 本轮短窗未检出敏感（时间窗限制），不下敏感/不敏感判断。
- 多个边界成员水量/降雨先验都合理，但无法同时解释两站 → 后续转观测算子/模型结构排查。
- 没有启动 R1/R2 全尺度矩阵（WP06 未过）。

## 6. 产物

| 文件 | 内容 |
|---|---|
| `WP07_CATCHMENT_FORCING_AUDIT.md` | 本文件 |
| `WP07_RAINFALL_ENSEMBLE.parquet` | 288 h：IMERG/ERA5 子流域+AOI 面积平均降雨（含 cum）|
| `WP07_QUP_ENSEMBLE.csv` | 12 成员 Q 先验（A/B 路径）+ 全部必需字段 |
| `WP07_BOUNDARY_UNCERTAINTY.yaml` | 边界不确定性结构（非概率）|
| `WP07_SHORT_WINDOW_SENSITIVITY_REPORT.md` / `.csv` | 14 个 6h 短窗（见另行）|
| `manifests/plan24_r2/P24R2_WP07_catchment_forcing.json` | 汇总 manifest |
