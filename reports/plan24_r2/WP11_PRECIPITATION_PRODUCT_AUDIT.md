# WP11：降雨产品语义、单位与时窗审计（IMERG / ERA5 / FY-4A）

## 0. 交付格式（10 项）

1. **状态：** `READONLY_AUDIT_COMPLETE`。**IMERG 原始 HDF5 单位是 mm/hr，而非旧处理的 mm/30min 累计；旧 `scripts/07_imerg.py` 把两片半小时率求和，令 E2 子流域 502.2 mm 与 AOI 247.2 mm 均被重复计入 2 倍。** 正确的小时量应是两片率取平均：子流域 251.09 mm、AOI 123.59 mm。ERA5 是 Open-Meteo 12 点再分析，不是观测。FY-4A/区域融合和雨量站不可用。**本轮只报告，不修改 C0、正式输入哈希或 E2 正式结果。**
2. **执行命令：** `PYTHONPATH=src .venv/bin/python scripts/plan24_r2/24r2_wp10_wp11_wp15_readonly_audit.py`（rc=0；只读；无求解器）。
3. **代码/配置：** 只读审计脚本；产物 `config` 不新增降雨输入。目录文件 `data_catalog/plan24_r2/precipitation_product_catalog.yaml`。
4. **正式文件未改证明：** 未改 `net_rain.rain`、`model.bdy`、`model.bci`、`stage.stage` 或任何 C0 文件；其 SHA 与 `P24R2-C0-E2-BASE`/冻结 C0 一致。未改 `scripts/07_imerg.py` 或 WP07 旧报告/旧缓存。
5. **输入/输出 SHA-256：** `manifests/plan24_r2/wp11_manifest.json`。
6. **测试：** WP10/WP11/WP15 共用测试文件；覆盖 HDF5 单位、IMERG 双计/修正量、ERA5 JSON timezone/units、子流域/MoI 窗口、FY-4A 不可用、不能产品平均、C0 输入未变。
7. **量化结果：** 见 §1–§4。关键：IMERG 子流域 288 h = 502.1781 mm（旧求和）→ **251.0891 mm**（平均）；AOI = 247.1846 → **123.5923 mm**；C0 6×9 0:240 = 233.9031 → **116.9516 mm**；C0 net 124.2992 mm 若按 corrected 输入并用 CN65 会变为 **35.4634 mm**（诊断，不改正式值）。ERA5 子流域 180.4584 mm；2.78× 差异在修正后降为约 1.39×（251.1 vs 180.5），但仍非观测验证。WP07 Q 体积 100.5–521.7 Mm³；旧系数 IMERG 0.157–0.816，ERA5 0.438–2.272，corrected IMERG 0.314–1.633（>1，需先统一时窗和控制体，不自动改结果）。
8. **证据等级：** `OBSERVED`（HDF5 属性 units=mm/hr、Shape、Grid/time、FileHeader；ERA5 JSON timezone/units；窗口 576/576 文件）；`REPRODUCED`（两片求和/平均、缓存复现、体积计算）；`INFERRED`（WP07 Q/ERA5 权重生成方法）；`UNKNOWN`（WP07 缓存生成代码、雨量站真值、站点测验断面、SCS/CN 先验）。
9. **未解决问题：** ①IMERG 正式 C0 雨量已被双计，是否更正需人工审查后的 E3 正式输入流程；②无雨量站/雷达/FY-4A，无法做 WP11.4 事件检验；③WP07 Q 集合窗口不一致（路径 A 0–288 h、B 48–240 h），且 path A 采用未修正雨量；④ERA5 是 12 点再分析且高度/空间代表性未处理；⑤旧“502 vs 180 的 2.78×”不能作为单纯产品偏差的结论。
10. **下一步：** 只提交报告、catalog、CSV、manifest、tests 并停止等人工审查；不启动 WP12 GPU，不添加 east P 或重复雨量，不把产品平均成唯一输入。

## 1. IMERG Late V07C（产品层）

| 项目 | 核实结果 | 证据 |
|---|---|---|
| 产品/版本 | GPM IMERG Late，文件名 V07C；算法 `3IMERGHH` 7.0；ProductVersion 07B；DOI 10.5067/GPM/IMERG/3B-HH-L/07 | 逐文件 `FileHeader` |
| 变量 | `Grid/precipitation` | HDF5 |
| 原始单位 | **mm/hr**（速率） | `Grid/precipitation.attrs['units']=b'mm/hr'`；`_FillValue=-9999.9` |
| 时间字段/单位 | `Grid/time` 秒，自 1980-01-06 00:00:00 UTC；`TimeInterval=HALF_HOUR`；文件 Start/Stop 为 UTC | HDF5 `Grid/time` attrs 与 FileHeader |
| 时间语义 | 每个 30 min 时段的雨率；同一小时的相邻两个文件是两段 30 min 的率，不是累计深度 | 文件命名 S160000–E162959、S163000–E165959；units mm/hr |
| 文件数/窗口 | 事件窗：本地 2026-07-01 00:00 至 2026-07-13 00:00 = UTC 2026-06-30 16:00 至 2026-07-12 16:00；window 576 文件全部用；回收 593 文件（含边界/邻接） | manifest/verify |
| 完整性/NoData | 576/576 全两片；无缺测；AOI 切片 fill 像素 0 | `E2_aoi_meta.json`；逐文件校验 |
| 质量标志 | 文件包含 `precipitationQualityIndex`、`randomError`、`probabilityLiquidPrecipitation`；旧处理未使用 | HDF5 keys；报告登记，不将其当已校正 |
| 空间网格 | 0.1°×0.1°；AOI 6 行×10 列；C0 裁剪 6×9 列 | `E2_aoi_meta.json`；`09_case.py` |
| 面积加权 | 旧 AOI 用 cos(lat) 权重；WP07 子流域用 23 个 0.1°格，按 D8 掩膜落入格点的格数分数加权（最大权重 9.14%） | 复算 `Counter`；WP07 缓存 |
| 重投影/体积守恒 | 只做像元挑选和面积权重，无普通双线性；但旧处理在时间聚合上不是体积守恒（求和=2×） | 逐片复算 |
| 已知错误 | 旧脚本注释“mm per 30-min; 2 slices summed”；HDF5 实际 mm/hr；正确小时率应为 mean，不是 sum | `scripts/07_imerg.py` 文件头；HDF5 属性；独立复算 |

**独立复算（从原始 HDF5，按 WP07 缓存掩膜）：**

- 输入：576 个窗口内 HDF5；D8 掩膜 159,550 格，最近 0.1°格得到 23 个格（权重 0.0002–0.0914）。
- 旧逻辑：每半小时 rate 两片求和 → 288 h 总 **502.178137 mm**，与缓存 502.178138 相同（复算到 1e-6）。
- 正确逻辑：两片 rate 取平均 → **251.089068 mm**（子流域）；0–240 h 246.4292；48–240 h 220.7957；48–288 h 225.4556。
- AOI（6×10，cos 权重）：旧求和 247.184587；corrected 123.592293；0–240 242.9081/121.4541；48–240 212.1293/106.0647；48–288 216.4058/108.2029。
- C0 6×9 0:240 旧求和 233.9031，corrected 116.9516 mm；旧 C0 net rain 124.2992 mm（CN65、241 行含 t=240 endpoints）不变，若用 corrected 净深诊断 35.4634 mm。
- 缓存 `imerg_catch_hourly.npy` 297 h（288 有效 + 9 个尾零），按缓存掩膜重建后逐小时一致；生成代码缺失，但可证明缓存是旧求和序列，并非另一种真实产品。

**单位影响：** 旧子流域 502.2 mm × 1,272.4 km² = 638.97 Mm³；corrected 251.1 mm = 319.49 Mm³。旧 AOI 247.2 mm 也双计；**不存在只影响子流域而不影响 AOI/C0 的解释**。C0 net rain 双计是正式输入层面的既有缺陷，但不改变 E2 正式评分（本轮不得覆盖）。

## 2. ERA5（Open-Meteo archive）

| 项目 | 核实结果 |
|---|---|
| 来源 | Open-Meteo historical archive ERA5；12 个点；非 ERA5 官方 GRIB 直读 |
| 单位/字段 | `hourly_units: {"time":"iso8601","precipitation":"mm"}`；hourly `precipitation` 是前一小时累计/和（API 定义） |
| 时间 | JSON `time()` 为 `2026-07-01T00:00` 至 `2026-07-12T23:00` 共 288；`timezone=Asia/Shanghai`、`utc_offset_seconds=28800`；npz 仅保存无时区字符串 |
| 事件窗 | 本地 2026-07-01 00:00 至 2026-07-13 00:00；12 点全部 288 h 有值，无缺测 |
| 数值 | 12 点 288 h 总量 117.3–231.1 mm，等权 AOI 平均 164.7833 mm；子流域 180.4584 mm；0–240 174.8972；48–240 163.4978；48–288 169.0590 |
| 空间权重 | WP07 缓存掩膜，权重约同“到质心的反距离 p=1 + cos(lat)”（候选权重总和 180.4681 vs 缓存 180.4584）；缓存生成代码缺失；NNLS 可拟合但只是拟合，不是方法 |
| 质量 | 再分析，不是雨量站位；没有站点订正/雷达同化证据；报告仅作为独立情景，不将其当 truth |
| 与 IMERG 关系 | 旧 502.2/180.5=2.78× 混合了 IMERG 双计和真实产品差；corrected 251.1/180.5=1.39×；仍不能由“更接近”推出 ERA5 更真实（IMERG 也受卫星反演误差） |

## 3. FY-4A / 区域融合 / 雨量站

- 仓库/数据快照无 FY-4A、无区域融合产品、无逐时雨量站；`E2_hydro_long.csv` 只有 11 个水位/流量站，无降雨站。**状态 = UNAVAILABLE。**
- 不做 12 点 ERA5 的“替代”、不做三产品等权/加权平均成唯一输入；若未来生成降雨集合，须保留每个产品来源与各自不确定性。
- WP11.4 极端事件检验（POD/FAR/极值、1/3/6 h 强度、起止/峰时/雨带）因无站/无雷达**无法执行**；邻近水文站仅能做区域先验，不能作为雨量真值。本报告不伪造这些统计量。

## 4. 体积与径流系数诊断（同 WP11_SUBBASIN_CONTROL_VOLUME.md §3）

- WP07 Q 体积 100.475–521.707 Mm³；路径 A 0–288 h（含 spin-up），路径 B 48–240 h（仅事件）；路径 A 雨量用旧双计 502.2 mm。WP07 Q 雨量系数：旧 IMERG 0.157–0.816；ERA5 0.438–2.272；corrected IMERG 0.314–1.633。
- `>1` 不是单一“原计算错误”：同窗检查显示 (a) Q 时窗不统一、(b) IMERG 双计、(c) SCS/Nash CN 先验过强/初场假设、(d) 路径 B 是观测区域化而非雨量径流。当前不能把 2.78× 的差异或 >1 的系数归因为单一原因；不得直接认定 C0 错、也不得在本轮调整正式输入。
- WP07 代码的 `mass_balance_error` 固定为 `abs(x-x)/...=0`，是空洞的；不能作为 Q 集合的独立质量验证；本 WP 只登记，不改旧 Q 文件。
- WP07 `AREA_KM2=1269.4`，但报告名义面积 1,272.4；两者之差 0.24% 来自 D8 格点 7,970 m² 名义值与 upa 的面积口径；本 WP 以 1,272.4 为旧报告名义面积、并列出 1,266.3–1,272.4 的范围（见控制体报告）。

## 5. 与旧结论的明确差异

1. **“IMERG = mm/30min 累加”错误。** 原始属性 mm/hr；两片应平均。旧 502.2 / 247.2 是 2 倍。
2. **“1272.4 km² 未注入”错误。** 该流域在 C0 东侧外，但其水经那堪实测 QVAR 进入 C0，不是“并入净雨/初场”。旧 WP07/决策日志/WP09 边界注记的表述已在 WP11 控制体报告中更正；不修改旧文件。
3. **“502.2 vs 180.5 = 2.78× 产品差异”不成立为单一差异。** 修正 IMERG 后是 **251.1 vs 180.5 = 1.39×**；此外 Q 路径时窗/单位不同。
4. **ERA5 12 点为再分析**，不是观测；将其当 truth 或与 IMERG 平均均不允许。
5. **无 FY-4A/雨量站**，无法进行 WP11.4 的站点评分和极值检验；不生成伪统计量。

## 6. 产物与停止点

- `WP11_PRECIPITATION_PRODUCT_AUDIT.md`（本文件）、`WP11_SUBBASIN_CONTROL_VOLUME.md`、`WP11_RAINFALL_VOLUME_BALANCE.csv`、`data_catalog/plan24_r2/precipitation_product_catalog.yaml`、`manifests/plan24_r2/wp11_manifest.json`。
- 只读、未运行 GPU；未改 C0、正式输入哈希、S11/S12/E1 门禁、边界配置；未加 east P；未平均产品；未将 corrected 雨量写回正式输入。**停止等待人工审查。**
