# P24R1-14 最终裁定报告

> 本报告为 PLAN24-R1 的最终裁定。**结论只从允许的五个值中选一个**；不输出任何正式门禁通过类裁定（S11/S12 门禁状态保持原样）。

## 0. 最终结论

**裁定：`P24R1_COMPLETE_DIAGNOSTIC_ONLY`**

三个科学问题的回答：

1. **观测算子**：已建立不依赖任意移动站点的 HOO-A/B/C/D 候选体系，全部并列报告；岸上站址（`station_anchors usable=false`）与测验断面/代表河段分开；局部法向断面积分 Q_n 替代 Qx/Qy 单方向；官方坐标未改；HOO-A 复现 E2 NSE（差 <=0.0002）；但真实测验断面仍 UNKNOWN，不按 RMSE 选位置。
2. **GF-3 时空观测**：已从两期原始 SAR 独立重建 conservative/primary/permissive 水体与新增水体掩膜，共同有效区 2,758.27 km²；过境时刻只能到日期（date_only），±6 h 只是约定窗口不是精度；13 个时间窗候选、4 个水深阈值、3 档分类阈值的分布全部报告，不选 CSI 最优时刻；城市/植被/阴影/永久水体独立成层。
3. **河曲拓扑**：固定 1.9 km ROI 的 12 条非相邻 shortcut 边已降到 0（全图 1,974→0），中心线格零丢失，真实 D8 汇流接触 76/83 与基线一致，collision 601 格显式输出；全图 50 m 正式 DEM 未改。

**未达到**：本轮不等于正式 S11 通过、不等于 S12 解锁、不等于模型验证有效。

## 1. 逐工作包状态表

| WP | 状态 | 关键产物 | 测试 | 允许下一包 |
|---|---|---|---|---|
| P24R1-00 | PASS | P24R1_00_inventory.md / manifest / hashes | 0 新增（基线 freeze） | 是 |
| P24R1-01 | PASS | hoo_candidates.gpkg / P24R1_01_HOO_method.md | join test_hoo.py 22 | 是 |
| P24R1-02 | PASS | hoo_station_timeseries.parquet / hoo_section_flux.parquet | test_hoo.py | 是 |
| P24R1-03 | PASS | P24R1_01_HOO_results.md / 测试 | test_hoo.py 22 全过 | 是 |
| P24R1-04 | PASS（含限制） | P24R1_04_GF3_acquisition_time_audit.md / gf3_product_inventory.csv | test_gf3.py | 是 |
| P24R1-05 | PASS（含限制） | gf3/*.tif、area_accounting、registration_report、mask_review.png | test_gf3.py 11 全过 | 是 |
| P24R1-06 | PASS（SHADOW_DIAGNOSTIC） | E1 shadow protocol + baseline run + original-input replay + E1_SHADOW_FULL_BASE（旧地形+冻结 E2 参数） | test_manifest_gate.py（6 项）+ test_gf3.py | 是（诊断） |
| P24R1-07 | PASS | P24R1_07_topology_baseline_audit.md / metrics / gpkg / 图 | test_topology.py 14 全过 | 是 |
| P24R1-08 | PASS | P24R1_08_topology_algorithm.md / corridor_topology_v1_12p5m.tif | test_topology.py | 是 |
| P24R1-09 | PASS（几何门禁通过；未运行模型） | P24R1_09_topology_gate.json / burn candidates / variant ledger | test_topology.py | 是（可选模型对照） |
| P24R1-10 | PASS | tests/plan24_r1/test_topology.py（14 项） | 14 全过 | 是 |
| P24R1-11 | PASS | P24R1_11_candidate_freeze.md / matrix / versions | test_manifest_gate.py | 是 |
| P24R1-12 | PASS | P24R1_12_diagnostic_comparison.md + 8 个 CSV | test_hoo.py / test_gf3.py | 是 |
| P24R1-13 | PASS | P24R1_13_gate_isolation_audit.md/json | test_manifest_gate.py | 是 |
| P24R1-14 | PASS | P24R1_14_final_adjudication.md | 132 passed in 5.47s | 不适用（收尾） |
| SWOT（§8） | PASS | P24R1_SWOT_field_audit.md / crosswalk / quality / profiles / catalog | test_swot.py 8 全过 | 是（仅 P24-R2 设计） |

（每个 WP 的详细 10 项输出格式——状态/命令/代码文件/正式文件未改证明/输入输出 hash/测试数/数值结果/证据等级/未确认问题/下一 WP——见各 WP 报告与 manifest。）

## 2. 关键数值结果

### 2.1 HOO（E2 基准，全部候选并列）

| 项 | 值 |
|---|---|
| HOO-A 80704100 NSE/RMSE/峰时 | 0.8700 / 1.0105 m / +8.0 h |
| HOO-A 80704000 NSE/RMSE/峰时 | 0.8756 / 1.2347 m / +1.5 h |
| HOO-A 80703500（E2 上游边界，不独立） | 0.7301 / 1.3734 m / +6.5 h |
| HOO 总候选 | 19 几何 / 40 候选（A1+B6+C6+D6 等按站汇总） |
| HOO-C 80704000 东腿 | 0.8930 / 1.1451 m / +0.5 h |
| Q_n 验证（t=135 h） | 西腿 3062 m³/s、东腿 3068 m³/s（局部法向积分） |

### 2.2 GF-3

| 项 | 值 |
|---|---|
| 目标网格 | EPSG:32648 30 m，2643×2923，原点 (697290, 2477100) |
| 有效像元（8/6 / 8/24） | 3,126,178 / 4,064,639，2,811.91 / 3,656.03 km² |
| 共同有效 | 3,066,545 px = 2,758.27 km² |
| 新增水体 primary | 65.21 km²（conservative/permissive 见 CSV） |
| 过境时间 | date_only；08:00±6 h 为约定窗口，不是精度；13 候选 |
| 差异 SHP | 与 8/24 完全相同的副本，未使用 |
| 相对配准 | dx=-240 m、dy=0；绝对地理定位未知 |

### 2.3 E1 完整基线 / 冻结参数诊断 / 原始输入回放

> **基线归类**：`E1_SHADOW_FULL_BASE` = 旧 builder 聚合原始地形/糙率 + 冻结 E2 参数 + 原始 E1 边界/降雨/初场（未做 144 h 预热），**同时满足** PLAN §P24R1-06 第 5 条‘原始 E2 冻结参数/原始地形’，是该条要求的 E1 shadow baseline。`E1_SHADOW_FULL_SPINBASE` = 同一地形/参数 + 144 h 稳态预热初场，与前者只差初场；其 E_mass、县城 WSE 峰、GF-3 指标几乎一致（见下）。`E1_SHADOW_BASELINE`（当前 builder+冻结参数）与 `E1_ORIGINAL_CASE_REPLAY`（旧参数+原始输入）各只满足一半，仅作对照。四者均为 SHADOW_DIAGNOSTIC，不改变 S11/S12，不用于调参。

| 项 | 值 |
|---|---|
| E1 完整 baseline（旧 builder 原始地形/糙率 + 冻结 E2 参数 + 原始初场；PLAN §P24R1-06 第 5 条） | E_mass 0.000123；县城 WSE 峰 105.52 m；GF-3 CSI 中位 cons 0.0974 / primary 0.1510 / permissive 0.2435；面积比中位 6.06 / 3.71 / 2.00；435 快照；墙钟 100 s；GPU 2 |
| E1 完整 baseline + 144h 预热（E1_SHADOW_FULL_SPINBASE；只差初场） | E_mass 0.000189；县城 WSE 峰 105.52 m；GF-3 CSI 中位 cons 0.0974 / primary 0.1510 / permissive 0.2435；面积比中位同完整 baseline |
| E1 shadow baseline（当前 builder，冻结 E2 参数；只满足冻结参数） | n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75；144 h 稳态预热；435 快照；墙钟 103 s；GPU 2 |
| E1 shadow E_mass（正式 evaluator / 修正出口符号） | 1.1009 / 0.001297（均 >1e-3，不通过） |
| E1 shadow 县城 WSE 峰 | 102.38 m @ 2026-08-26 17:54（官方 123.69 @ 8/25 07:30；垂向基准未闭合，绝对差不具物理意义；峰时 +34.4 h） |
| E1 shadow GF-3（majority，0.05 m）CSI 中位 | cons 0.0998 / primary 0.1540 / permissive 0.2468；面积比中位 5.77 / 3.53 / 1.90 |
| E1 原始输入回放 E_mass | 0.000160（通过 1e-3） |
| E1 原始输入回放 GF-3 CSI 中位 | cons 0.0966 / primary 0.1498 / permissive 0.2420；面积比中位 6.11 / 3.74 / 2.01 |
| E1 原算例 vs 当前 builder | DEM 20,557 格不同；糙率 705,543 格不同；无预热 vs 144 h；**不能声称 E1_SHADOW_BASELINE 是原 E1 的复现** |

### 2.4 河曲拓扑

| 项 | 值 |
|---|---|
| ROI 固定 | rows 2895–2930, cols 1450–1640（12.5 m）；2,174 走廊格；145 中心线格；1 个 reach |
| ROI 链程跨度 / 300 m 内最大链程差 | 2,516.8 m / 389.9 m（不存在 >1 km 的非相邻对） |
| ROI 非相邻 shortcut（基线→候选） | 12 → 0 |
| 全图非相邻 shortcut（基线→候选） | 1,974 → 0 |
| 中心线丢失 / 真实 D8 汇流接触 | 0 / 76 of 83（基线同为 76/83） |
| 12.5 m collision / ROI | 601 / 7 格（显式输出，未掩盖） |
| 同一 reach 多分量（基线→候选） | 11 → 14；基线已有分裂，候选未新增解释外的分裂，需在结论保留 |
| 烧槽体积（12.5 m dscale 0.75 全图 / 1.0 / E1 trim） | 260.37 / 347.16 / 150.18 Mm³ |
| 50 m 正式口径（全图 / E1 trim / E2 trim） | 601.66 / 329.50 / 545.19 Mm³（与 S11 545.2 吻合） |
| 50 m 变体（mean / min_baseline / partitioned） | 347.16 / 601.30 / 544.38 Mm³ |
| 候选 12.5 m 烧槽 | 259.15 Mm³（逐 reach 账本 60 行） |

### 2.5 SWOT

| 项 | 值 |
|---|---|
| Ming River reach ID | 34（样本 23 是 AOI 子集；062/271/340/577 四 pass） |
| Reach / Node 记录（Ming，AOI） | 4,967 / 109,820 |
| 版本 token（缓存列 / 文件名） | PID0 1,468 / 1,582；PGD0 1,319 / 1,386；PID2 73 / 81；PIC2 6 / 6；缓存列有 189 行 NaN（其中 75 行实为 PGD0/PID2） |
| wse_qual | 不存在；质量用 reach_q/node_q + 位掩码 |
| 三档（strict/inclusive/raw-audit） | Ming reach 4,967 行：strict 14、inclusive 1,733、raw 4,967 |
| 时间 | UTC + Asia/Shanghai；不插值；E2 窗口 1 pass（577_AS，21 reach），E1 窗口 2 passes（062_AS+577_AS，21 reach） |
| 垂向基准 | WSE 参考 WGS84 椭球（产品页）/ geoid（SHP XML）矛盾；禁止绝对 DEM−WSE 差；geoid_hght 仅敏感性 |

## 3. 测试与质量门禁

- 全量 pytest：**132 passed in 5.47s**
- 新增/扩展测试：HOO 22、GF-3 11（含 temporal 测试）、topology 14、SWOT 8、manifest/gate 11，共 66 项（PLAN24-R1 要求 ≥50）
- 门禁隔离审计：all_ok=True，16 个 manifest 全部含 §6 门禁字段；正式路径哈希与 P24R1-00 一致；`allow_e1_execution` 仍为 false。
- 正式文件未修改证明：P24R1-00 冻结的正式输入哈希逐项复核通过；E1 原目录无 `res.mass`/`eval.json`/`run.log`；S11 gate 仍 FAIL、allow_s12=false；本轮未写正式 `config/`（仅 config/experiments/plan24_r1/）。
- 本轮报告/JSON/CSV 不含任何被禁止的正式门禁通过类字样（P24R1-13 扫描，0 命中）。

## 4. 未确认问题（不得掩盖）

1. **E1 三次运行分属不同基线定义，不能混用**：`E1_SHADOW_FULL_BASE`（旧 builder 聚合原始地形/糙率 + 冻结 E2 参数 + 原始边界/降雨/初场，未做 144h 预热）同时满足PLAN §P24R1-06 第 5 条的‘原始 E2 冻结参数/原始地形’，是本轮计划的 E1 shadow baseline；`E1_SHADOW_BASELINE`（当前 builder 地形/糙率/144h 预热 + 冻结参数）只满足参数冻结；`E1_ORIGINAL_CASE_REPLAY`（旧参数+原始输入）只满足原始地形。三者只可并列作诊断，不得任选一个写成模型验证结论；完整 baseline 保留原始初场，未做 144h 稳态预热，这一点需在 P24-R2 继续确认是否影响结论。
2. **E1 不能逐位复现原始算例**：原始 E1 由旧 builder 生成（均值床面、max 糙率 6 值、无预热、n_c=0.035/k_f=1.0/dscale=1.0）；当前 builder 已改为 burn/min/预热/冻结 E2 参数；DEM 有 20,557 格不同、manning 有 705,543 格不同。
3. **E1 垂向基准未闭合**：模型 WSE 与水文站 Z 不可比绝对高程；只报告时间与相对变化；E1 县城只有官方峰值（123.69 m @ 2026-08-25 07:30），无逐时序列。
4. **GF-3 过境时刻只能到日期**：精确时刻不可恢复；±6 h 是假设不是精度；单期 SAR 不能代表全过程；城区/植被/阴影不确定性独立成层，未并入主掩膜。
5. **拓扑候选的 collision / 多分量 reach**：12.5 m 仍有 601 个 collision 格（ROI 7）；同一 reach 在候选 mask 中多分量 14 个（基线 11），不是本算法新引入，但不能宣称“每个 reach 严格单连通”；现行 50 m 单一 DEM 对两条非相邻腿同格不可表示。
6. **C2/C3 未运行模型**：拓扑候选已过几何门禁，但本轮没有 E2/E1 的 topology-candidate 水动力结果；C2/C3 仅登记为可选。
7. **SWOT 版本混杂**：PID0/PGD0/PID2/PIC2 并存；缓存 inventory 的 version_token 有 189 行 NaN（其中 75 行文件名非 PID0）；本轮未做分类/率定，也未做河床反演。
8. **Q 非独立**：工作簿无评级曲线；Q 与 Z 不独立；SWOT discharge 未用于替代 QVAR。
9. **SWOT WSE 垂向参考矛盾**：产品页 WGS84 椭球 vs SHP XML geoid；未解决。

## 5. 实际执行命令（本轮关键）

```
.venv/bin/python scripts/plan24_r1/24r1_00_inventory.py
.venv/bin/python scripts/plan24_r1/24r1_01_build_hoo_candidates.py
.venv/bin/python scripts/plan24_r1/24r1_02_extract_hoo_timeseries.py
.venv/bin/python scripts/plan24_r1/24r1_03_compare_hoo_candidates.py
.venv/bin/python scripts/plan24_r1/24r1_04_gf3_metadata_audit.py
.venv/bin/python scripts/plan24_r1/24r1_05_gf3_water_masks.py
.venv/bin/python scripts/plan24_r1/24r1_06_e1_shadow_protocol.py
.venv/bin/python scripts/09b_spinup.py --case runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base --tag E1_SHADOW_BASELINE --hours 144 --run --gpu 2
.venv/bin/python scripts/11_run.py runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base --gpu 2 --log run.log
.venv/bin/python scripts/12_evaluate.py runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base --event E1 --out eval.json
.venv/bin/python scripts/plan24_r1/24r1_07_e1_shadow_analysis.py
.venv/bin/python scripts/11_run.py runs/diagnostics/PLAN24-R1/E1_SHADOW_ORIGINAL_INPUT_QOUTPUT/base --gpu 2 --log run.log
.venv/bin/python scripts/plan24_r1/24r1_08_e1_original_replay.py
.venv/bin/python scripts/plan24_r1/24r1_08b_e1_full_baseline.py
.venv/bin/python scripts/plan24_r1/24r1_09_topology_baseline_audit.py
.venv/bin/python scripts/plan24_r1/24r1_11_candidate_freeze.py
.venv/bin/python scripts/plan24_r1/24r1_12_unified_diagnostic_comparison.py
.venv/bin/python scripts/plan24_r1/24r1_13_gate_isolation_audit.py
.venv/bin/python scripts/plan24_r1/24r1_14_swot_field_audit.py
.venv/bin/python -m pytest tests -q
```

## 6. 环境与哈希

| 项 | 值 |
|---|---|
| Git branch / HEAD | plan24-r1 / 1c889d75694ff598c10299018dd8554eb69a0411 |
| Python | 3.12.3 |
| platform | Linux-7.0.0-31-generic-x86_64-with-glibc2.39 |
| 库版本 | numpy 2.5.5, scipy 1.18.1, pandas 3.1.2, rasterio 1.5.2, geopandas 1.2.1, shapely 2.2.0, pyproj 3.8.0, matplotlib 3.11.2, pyarrow 26.0.1 |
| solver binary | models/lisflood-fp-8.3/build/lisflood |
| solver SHA256 | e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16 |
| GPU | NVIDIA RTX PRO 5000 72GB Blackwell；本轮用 GPU 2（0/1 被占用） |
| 正式输入哈希 | 与 P24R1-00 冻结一致（P24R1-13 复核 20 项正式路径） |
| 本轮配置哈希 | 见 P24R1_00_hashes.sha256 与各 manifest.script_sha256 |

## 7. 交付物索引

- 报告：`reports/plan24_r1/`（00/01/04/05/06/07/08/09/11/12/13/14 + SWOT）
- 数据：`data/processed/plan24_r1/`、`data/derived/plan24_r1/{gf3,topology}`
- 脚本：`scripts/plan24_r1/`；模块：`src/lfp/diagnostics/plan24_r1/`
- 测试：`tests/plan24_r1/`（5 个文件，66 项；全量 pytest 共 132 项）
- 运行：`runs/diagnostics/PLAN24-R1/`（E1_SHADOW_BASELINE、E1_SHADOW_ORIGINAL_INPUT、E1_SHADOW_ORIGINAL_INPUT_QOUTPUT、E1_SHADOW_FULL_BASE、E1_SHADOW_FULL_SPINBASE；**均为 SHADOW_DIAGNOSTIC**）
- manifest：`reports/plan24_r1/manifests/`

## 8. 下一阶段建议（P24-R2）

1. 用 SWOT 纵向水面线（34 个 Ming reach，同 pass 椭球相对坡度）+ 多源约束做河床候选反演；本轮不执行，但 quality tiers/crosswalk/geoid 说明已就绪。
2. 如需报告 C2/C3，另开单因素对照：固定 HOO-A、GF-3 掩膜与强迫，仅替换 corridor 几何，运行 E2/E1 诊断；提前冻结参数与 hash。
3. E1 需解决原始 builder 可复现性与垂向基准问题（或改用新事件 E3 作为未来盲测集）。
4. GF-3 若能找回原始 meta.xml/RPC/轨道，可替换 date_only 为精确过境时刻；否则保持时间窗方式。
5. 拓扑 collision 601 格与同 reach 多分量需要更细网格或显式 channel-link/SGC 支持，不能靠 DEM 最小高程掩盖。

S11 正式 FAIL、S12 正式 LOCKED 保持不变；本轮不改正式门禁。
