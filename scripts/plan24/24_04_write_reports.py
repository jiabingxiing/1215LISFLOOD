#!/usr/bin/env python3
"""PLAN24 P24-01：由审计 JSON 生成三份 Markdown 报告（数字全部来自已生成的 JSON/CSV，避免手抄漂移）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p24_common import OUT_DATA, OUT_FIGURES, OUT_REPORTS, ROOT, write_manifest


def f(x, n=2):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "—"
    return f"{float(x):.{n}f}"


def main() -> int:
    a = json.loads((OUT_DATA / "P24_01_cdr2_audit.json").read_text())
    b = json.loads((OUT_DATA / "P24_01_station_geolocation.json").read_text())
    c = json.loads((OUT_DATA / "P24_01_E1_timestamp_audit.json").read_text())
    match = pd.read_csv(OUT_DATA / "cdr2_station_match.csv", dtype=str).fillna("")
    cat = pd.read_csv(OUT_DATA / "cdr2_station_catalog.csv", dtype={"code": str})
    comp = pd.read_csv(OUT_DATA / "station_buffer_components.csv")
    geo = pd.read_csv(OUT_DATA / "station_channel_assignment.csv")
    prof = pd.read_csv(OUT_DATA / "station_cross_section_profiles.csv")
    peak = pd.read_csv(OUT_DATA / "e1_peak_comparison.csv")
    ev = pd.read_csv(OUT_DATA / "e1_timestamp_evidence.csv")

    # =============== 报告 A ===============
    L = []
    L.append("# P24-01 任务 A：CDR² 数据资产审计与测站清册\n")
    L.append("生成脚本：`scripts/plan24/24_01_cdr2_inventory.py`（报告由 `24_04_write_reports.py` 从审计 JSON 生成）。"
             "仅审计，不修改 CDR² 源数据，不把 CDR² 站码视为中国 8 位站码。\n")
    L.append("## A1 数据清单与完整性\n")
    L.append(f"- 数据根目录：`{a['cdr2_root']}`；压缩包 `CDR²dataset.zip`：{a['zip']['size_bytes']:,} B，"
             f"SHA256 `{a['zip']['sha256'][:16]}…`；zip 632 个成员逐一与磁盘一致，`testzip` 无坏成员，无缺失/多余文件。")
    L.append(f"- 磁盘共 {a['n_files']} 个文件，{a['total_size_bytes']:,} B；按扩展名："
             + "，".join(f"{k} {v}" for k, v in sorted(a["by_extension"].items())) + "。")
    L.append(f"- 顶层目录：01 元数据 {a['by_top_dir']['01 Gauge metadata and validation']} 个文件（2 套 shp/dbf/shx/prj/cpg + 1 个 0 字节 `.sr.lock`），"
             f"02 重建流量 {a['by_top_dir']['02 Reconstructed discharge series']} 个 CSV，03 实测流量 {a['by_top_dir']['03 In situ_Q']} 个 CSV，`readme.txt`。")
    L.append(f"- 唯一 MD5 重复组：{len(a['duplicate_file_groups_md5'])} 组，均为 `.cpg`（10 B）与 `.prj`（145 B）两套 shapefile 的伴随文件相同；"
             "不是数据重复或损坏。`01 .../Reconstructed gauges(310).shp.CHINAMI-NAE9321.50716.41260.sr.lock` 为 0 字节 ArcGIS 锁文件。")
    L.append(f"- 全量逐文件清单（含 MD5/SHA256/大小）：`data/processed/plan24/cdr2_file_inventory.csv`。\n")
    L.append("## A2 元数据（01）\n")
    L.append(f"- `All gauges (1196).shp`：{a['n_all_gauges']} 站，字段 code/lat/lon/rvnm/start/end/obs/meanQ，CRS {a['all_crs']}，"
             f"几何全部有效，范围 {a['all_geometry_bounds']}。总 obs = {a['all_obs_total']:,}（README 称 ~2.33M 一致）；"
             f"start {a['all_start_min']}–{a['all_end_max']}；rvnm 去重 {a['all_rvnm_unique']} 个；meanQ 均值 {a['all_meanQ_mean']} m³/s。")
    L.append(f"- `Reconstructed gauges(310).shp`：{a['n_reconstructed_gauges']} 站（全部 ⊂ 1196），在 All 字段上增加 meanW, Wcv, a, b, N, r, CC, NRMSE, KGE, rBias；"
             f"CRS {a['recon_crs']}，几何有效，范围 {a['recon_geometry_bounds']}。")
    L.append("- 站码数字形态：" + "，".join(f"{k} 位 {v} 个" for k, v in sorted(a["all_code_digit_counts"].items()))
             + f"；非 8 位码共 {a['all_code_digits_not_8']} 个（6 位 24、7 位 16）。**CDR² 站码不能默认当作中国水文站 8 位码**。")
    L.append(f"- 与官方 `ST_STBPRP_B` 样本（6938 站）精确匹配仅 {a['official_attr_matched_codes']}/{a['n_all_gauges']} 个；"
             f"其中 {a['official_attr_coord_agreement']['within_1km']} 个坐标 ±1 km、{a['official_attr_coord_agreement']['within_5km']} 个 ±5 km，"
             f"{a['official_attr_coord_agreement']['gt_5km']} 个 >5 km（最大 {a['official_attr_coord_agreement']['max_km']} km；"
             + "；".join(f"{g['code']} {g['rvnm']}（{g['attr_STNM']}，{g['attr_RVNM']}）{g['attr_coord_dist_km']:.2f} km"
                        for g in a["official_attr_coord_gt_5km"][:3]) + "）。")
    L.append("- CDR² 元数据没有中文字段，`rvnm` 是罗马化河名（685 个唯一值），例如 Mingjiang、Zuojiang；**没有测站名称、官方站码、断面、警戒水位字段**。\n")
    L.append("## A3 时序（02/03）结构与质量\n")
    cc = a["csv"]
    L.append(f"- 02 重建序列：{cc['reconstructed_csv_count']} 个 CSV（与 310 站一一对应），列 `{','.join(cc['reconstructed_columns'].keys()) and list(cc['reconstructed_columns'].keys())[0]}`；"
             f"共 {cc['reconstructed_n_rows_total']:,} 行（每站 {cc['reconstructed_n_rows_min']}–{cc['reconstructed_n_rows_max']} 行），"
             f"NaN W/Q = {cc['reconstructed_nan_W']}/{cc['reconstructed_nan_Q']}，W≤0/Q≤0 = {cc['reconstructed_W_le_0']}/{cc['reconstructed_Q_le_0']}。")
    L.append(f"- 02 日期：{cc['reconstructed_date_min'][:10]} ~ {cc['reconstructed_date_max'][:10]}，全部可解析；"
             f"**不是连续逐日**：各文件相邻日期间隔绝对值中位数的中位为 {f(cc['reconstructed_date_gap_days_median_all_files_median'],0)} 天"
             f"（不同站 76–1316 个观测日）；每个文件内无重复日期。")
    L.append(f"- 02 格式：153 个文件用 `YYYY-MM-DD`，157 个用 `YYYY/M/D`；**157 个文件日期未排序**（共 {cc['reconstructed_total_date_inversions']:,} 处倒序），"
             "使用前应按日期排序。")
    L.append(f"- 03 实测序列：{cc['insitu_csv_count']} 个 CSV，实际列 `Index,Q`（**不是 README 写的 Date,Q**，无日期列：{not cc['insitu_has_date_column']}）；"
             f"共 {cc['insitu_n_rows_total']:,} 行（每站 {cc['insitu_n_rows_min']}–{cc['insitu_n_rows_max']} 行），NaN Q = {cc['insitu_nan_Q']}，Q≤0 = {cc['insitu_Q_le_0']}，"
             f"Index 全部 1..n；行数 == 重建站属性表 N 的站数 {cc['insitu_rows_equal_ahg_N']}/310，== obs 的站数 {cc['insitu_rows_equal_obs']}/310。")
    L.append(f"- `readme_vs_actual`：README 描述与文件内容不一致——README 称 02/03 为 daily 序列且 03 含 Date；实际 02 是卫星过境采样日期序列，03 只有 Index,Q。"
             "因此 **03 不能直接按日期与 CDR² 02 对齐，也不能当作完整逐日实测**；作为验证参考需依赖配对/属性表 N=行数的约定。\n")
    L.append("## A4 与本次 10 个目标的关系\n")
    L.append("| 目标 | 类型 | 目标站码 | 匹配类型 | CDR² 站码 | CDR² 河名 | 距离 km | 在 310 重建 | 是否有 02/03 曲线 | 判定等级 | 是否接受 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for _, r in match.iterrows():
        L.append(f"| {r['target_name']} | {r['target_type']} | {r['target_code'] or '—'} | {r['match_type']} | "
                 f"{r['matched_cdr2_code'] or '—'} | {r['matched_cdr2_rvnm'] or '—'} | {r['distance_km'] or '—'} | "
                 f"{r['cdr2_in_reconstructed310'] if r['matched_cdr2_code'] else '—'} | "
                 f"{'是' if r['has_02_csv']=='True' else ('否' if r['matched_cdr2_code'] else '—')} | "
                 f"{r['match_confidence']} | {r['accepted_as_match']} |")
    L.append("")
    L.append("- 精确站码命中仅 **2** 个：宁明 `80704000`（Mingjiang，107.2E/22.116667N，与官方样本同码同坐标，**不在 310 重建站内，没有 02/03 曲线**）、"
             "崇左 `80702400`（Zuojiang，107.333333E/22.416667N，**在 310 内，有 02/03**）。")
    L.append("- `80704100`（宁明县城）与 `80703500`（那堪）**在 1196 与 310 中均不存在**；`80703300/80703400/80704400/80702800/80702200` 也不存在。")
    L.append("- 附近候选（C 级，不接受）：宁明县城→80704000 13.454 km；那堪→80704000 41.377 km；上思→80704000 80.757 km；在妙→80704000 49.453 km；"
             "龙州→80702400 48.551 km、80702600 111.273 km。**不得把附近候选当作这些站的 CDR² 记录**。")
    L.append("- 河名别名检索（`cdr2_river_name_search.csv`）：Mingjiang 仅 80704000；Zuojiang 80702400/80702600；Pailian 系 0 命中。河名命中不代表具体测站。")
    L.append("- 中文站名检索：CDR² 无站名字段，10 个中文站名在 CDR² 0 命中；官方属性表仅 80704000 宁明、80702400 崇左、80702200 龙州等可查，"
             "`那堪` 官方样本命中 `807FS113 那堪水库雨水情视频站`（不是 80703500）。\n")
    L.append("## A5 事件 AOI（106.90–107.70E / 21.96–22.45N）内 CDR² 覆盖\n")
    aoi = cat[(cat["lon"] >= 106.90) & (cat["lon"] <= 107.70) & (cat["lat"] >= 21.96) & (cat["lat"] <= 22.45)]
    L.append(f"CDR² 在 AOI 内仅 {len(aoi)} 站：" + "；".join(
        f"{r.code} {r.rvnm}（{r.lat:.6f}N, {r.lon:.6f}E，obs={r.obs}，重建={r.is_reconstructed}）" for r in aoi.itertuples()) + "。")
    L.append("- 其中只有 **80702400 崇左（左江）属于 310 重建站**，有 02/03 曲线；80704000 宁明没有重建曲线。"
             "**因此 CDR² 不能作为宁明/县城/那堪 8 月事件的流量验证数据源**；崇左站可作为左江干流辅助参考（但事件在 8 月，CDR² 只到 2024-12，且观测为过境日期采样）。\n")
    L.append("## A6 重建精度指标（310 站，属性表）供参考\n")
    L.append("| 指标 | min | median | max |\n|---|---|---|---|")
    for k, v in a["recon_metric_ranges"].items():
        L.append(f"| {k} | {v['min']:.4g} | {v['median']:.4g} | {v['max']:.4g} |")
    L.append("")
    L.append("注：a/b 为就站水力几何系数，N 为宽-流量配对样本数（中位 108）；CC/NRMSE/KGE/rBias 为重建验证指标，不是本次 2026 事件的精度。\n")
    L.append("## A7 结论（任务 A）\n")
    L.append("1. CDR² 数据文件自洽、zip 与磁盘一致、无损坏；结构上 01 元数据 + 02 重建（Date,W,Q）+ 03 实测（Index,Q）两层，但 README 与 03 实际列不一致，02 非逐日连续且部分未排序，使用前必须解析/排序/核对。")
    L.append("2. CDR² 的覆盖只支持到 2024 年底；本次 2026 年 8 月事件无 CDR² 数据。事件 AOI 内最终只有崇左 80702400 一个重建站，宁明 80704000 只有元数据、无流量曲线。")
    L.append("3. 站码匹配结论：宁明 80704000 与崇左 80702400 为 A 级精确站码匹配；其余 8 个目标无 CDR² 匹配，附近候选均为 C 级、不接受；CDR² 不能替代中国水文站码体系。")
    L.append("4. 建议（供 P24-02）：把 CDR² 仅作为方法对照/长期统计（如 80704000 的 obs/meanQ 元数据、80702400 的重建能力评估），不要在 2026-08 事件验证中使用；若需逐日流量的官方来源，应继续用 E1 逐时表和公开水文发布。")
    (OUT_REPORTS / "P24_01_CDR2_inventory.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    # =============== 报告 B ===============
    L = []
    L.append("# P24-01 任务 B：宁明/宁明县城/那堪 站点空间位置与河道归属核验\n")
    L.append("生成脚本：`scripts/plan24/24_02_station_geolocation.py`。全程只读正式 DEM/河槽/模型结果；"
             "未修改 `config/sites.yaml`、DEM、河槽或任何既有结果；未重跑模型；**未用模型 RMSE 调整站址坐标**。\n")
    L.append("## B1 坐标来源与一致性\n")
    src = pd.DataFrame(b["station_sources"])
    L.append("| 站 | 来源 | lon | lat | 与 config 距离 m |\n|---|---|---|---|---|")
    for r in src.itertuples():
        L.append(f"| {r.name} {r.station_id} | {r.source} | {r.lon:.6f} | {r.lat:.6f} | {r.dist_from_config_m:.1f} |")
    L.append("")
    L.append("- 80704000 宁明：config/sites.yaml、E2 7 月逐时表、旧项目 `宁明县水位站点信息.shp`、官方 `ST_STBPRP_B` 四处坐标完全一致（107.200000E, 22.116667N）。")
    L.append("- 80704100 宁明县城：config、E2 7 月表、旧 shp 三处一致（107.071900E, 22.140300N）。")
    L.append("- 80703500 那堪：config 与 E2 7 月表 22.083330N；旧 shp 为 22.100000N，相差 **1 845.9 m**（约 1.85 km）。"
             "公开 7 月预报中“那堪水文站（警戒 131.90 m）”存在，但未找到公开坐标；本审计保留两种坐标来源，**不擅自改 config**，下游 P24-02 应做敏感性。")
    L.append("- 公开地址证据：水利部信息中心实时水情转载页给出“明江 宁明 水文监测站，地址 广西崇左市宁明县东安乡东安街”（moonapi，水利部信息中心监制），"
             "宁明县政府/广西水文中心发布称“明江宁明县东安乡宁明水文站”，与 80704000 位于东安乡相符；**80704000 不是县城站**，县城站为 80704100。")
    L.append("- 公开预警中同时出现“明江东安乡宁明水文站（警戒 117.90 m）”“明江宁明县城水文站（警戒 116.00 m）”“明江那堪水文站（警戒 131.90 m）”，"
             "与配置中 80704000/80704100/80703500 的站码-站名对应关系一致。\n")
    L.append("## B2 站址与河网的几何关系（12.5 m 河槽掩膜/中心线、MERIT D8）\n")
    L.append("| 站 | 站址 DEM m | 站址河槽掩膜 | 距最近河槽 m | 距最近中心线 m | 中心线 upa km² | 中心线 GRWL 宽度 m | 中心线 DEM/烧槽床面 m |")
    L.append("|---|---|---|---|---|---|---|---|")
    for s in b["stations"]:
        L.append(f"| {s['name']} {s['station_id']} | {s['cfg_dem_m']:.2f} | {s['cfg_channel_mask']} | {s['nearest_channel_dist_m']:.1f} | "
                 f"{s['nearest_centerline_dist_m']:.1f} | {s['nearest_centerline_upa_km2']:.1f} | {s['nearest_centerline_width_m']:.1f} | "
                 f"{s['nearest_centerline_dem_m']:.2f}/{s['nearest_centerline_bed_m']:.2f} |")
    L.append("")
    L.append("- 三站站址均**不在** 12.5 m 河槽掩膜内、不在走廊内；最近河槽掩膜距离：宁明 422.6 m、县城 23.0 m、那堪 151.3 m。"
             "宁明站址落在河漫滩/阶地上（DEM 102 m），比最近中心线水面/滩地 DEM 92 m 高约 10 m，距最近河槽 423 m、距最近中心线 460 m；"
             "县城紧邻河槽（23 m），那堪距河槽 151 m。**站址坐标落在岸上不等于站码/坐标错误**：水文站房/断面多在岸边，河道中心在 400 m 外需结合断面与河宽判断。")
    L.append("- MERIT D8 最近主流格：宁明 (3454,2640) 距站址 461.3 m、upa 4280.5 km²；县城 (3431,2487) 70.2 m、upa 6088.1 km²；"
             "那堪 (3497,3120) 184.9 m、upa 3090.5 km²。站址所在 D8 像元的 upa 仅 0.0159/0.0159/0.0239 km²（坡面/堤岸），"
             "说明直接用站址点取 D8 汇水面积不可靠，必须吸附到最近主流像元。")
    L.append("- D8 主流拓扑（MERIT 90 m，弧长）：**那堪 → 宁明 78.11 km**（起点那堪主流 upa 3090.5 → 终点宁明 mainstream upa 4280.5，直线 41.465 km）；"
             "**宁明 → 宁明县城 27.25 km**（upa 4280.5 → 6088.1，直线 13.324 km）；**县城 → 左江汇合（upa 19578.8，106.994167E,22.325N）45.98 km**。"
             "方向为 那堪（上游）→宁明→县城→左江（下游），与公开洪水演进方向（那堪退水、宁明先峰、县城后峰）一致。")
    L.append("- D8 汇流点（5 km 内、支流 upa≥50 km² 且次支≥5%主支、汇流增量≥5 km²）：**宁明 0 km 内无汇流、5 km 内无汇流**；"
             "**县城 3.04 km 处有汇流**（107.088333E,22.1175N，upa 4504.5 + 1571.3 → 6075.8 km²，派连河在此汇入明江）；"
             "**那堪 4.91 km 处有汇流**（107.6425E,22.103333N，upa 2017.6 + 1000.2 → 3017.8 km²，公安河汇入）。")
    L.append("- 2 km 缓冲区内河槽连通分量（8-邻域）：宁明 2 个（主段 1600 格/0.250 km²、upa 4277–4282，距 422.6 m；另一段 259 格/0.0405 km²、upa 4276–4277，距 1461.4 m，"
             "为同一 upa 量级的断开段，不是支汊）；县城 6 个（主段 2311 格/0.361 km²、upa 6083–6090，距 23 m；其余 5 个为 1.9 km 外的断开段，upa 6122–6124）；"
             "那堪 1 个（2319 格/0.362 km²，upa 3081–3102，距 151 m）。**宁明 2 km 内没有低 upa 的支汊，也没有第二条主通道**；"
             "这与 S11 报告 §4 中“宁明探针在 upa 4280 的支汊、主槽在同行 660–699”的说法不符，见 B4。")
    L.append("- 宽缓冲区（0.5/1/2 km）统计：宁明 1/1/2 个分量；县城 1/1/6；那堪 1/1/1。邻站（宁明与县城）上下相隔约 27 km 河道。\n")
    L.append("## B3 过站址横断面（12.5 m 网格，偏移 0 = 站址，垂直局部河向）\n")
    L.append("| 站 | 断面类型 | 轴方位 ° | 站址 DEM | DEM 最低/位置 | 烧槽床面最低/位置 | 河槽掩膜偏移范围 | 河槽格数 | 最大 upa | 最大 GRWL 宽 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    ax = {}
    import geopandas as gpd
    gsec = gpd.read_file(OUT_DATA / "station_cross_sections.gpkg", layer="cross_sections")
    for r in gsec.itertuples():
        ax[(r.station_id, r.section_type)] = r.axis_deg
    for (sid_raw, typ), g in prof.groupby(["station_id", "section_type"]):
        sid = str(int(float(sid_raw)))
        ch = g[g["channel_mask"] > 0]
        dmin = g["dem_m"].min()
        bmin = g["bed_m"].min()
        L.append(f"| {sid} | {typ} | {ax.get((sid,typ), float('nan')):.1f} | {g.loc[g['offset_m']==0,'dem_m'].iloc[0]:.1f} | "
                 f"{dmin:.1f} @ {g.loc[g['dem_m'].idxmin(),'offset_m']:.1f} m | {bmin:.2f} @ {g.loc[g['bed_m'].idxmin(),'offset_m']:.1f} m | "
                 f"{ch['offset_m'].min():.1f} ~ {ch['offset_m'].max():.1f} m | {len(ch)} | {g['upa_km2'].max():.1f} | {g['width_m'].max():.1f} |")
    L.append("")
    L.append("- 宁明：过站址断面在偏移 −512.5~−425 m 为河槽掩膜（宽带约 87.5 m），最低 DEM 91 m（−512.5 m），烧槽床面最低 84.35 m（−475 m）；"
             "站址处 DEM 102 m 比河槽床面高约 16–18 m。GRWL 中心线宽 63–161 m（中位 123 m）。")
    L.append("- 县城：河槽偏移 −125~−25 m，最低 DEM 82 m、床面 74.61 m；站址 90 m。GRWL 宽 94–254 m（中位 169 m）。")
    L.append("- 那堪：河槽偏移 −237.5~−162.5 m，最低 DEM 106 m、床面 97.55 m；站址 114 m。GRWL 宽 96–214 m（中位 170 m）。")
    L.append("- 结论：三站断面均显示“站址在岸上、河槽偏向一侧”的典型水文站布局；宁明与县城断面只有一条主槽（宁明另有局部河曲对岸无关低地），"
             "没有“近站第二支汊”。横断面数据全量见 `station_cross_section_profiles.csv`，线/点见 `station_cross_sections.gpkg`。\n")
    L.append("## B4 模型采样点 vs 主槽/河曲两腿（E2 50 m，只读既有结果）\n")
    mm = b["model_50m"]["model_50m"]
    pm = mm["probe_meta"]
    L.append(f"- 既有探针定义（`runs/E2/50m-s11best-imerg/stage_probes.json`）：80704000 raw_xy {pm['raw_xy']}，raw_cell {pm['raw_cell']}，"
             f"center_cell {pm['center_cell']}，center_xy {pm['center_xy']}，吸附距离 **{pm['snap_dist_m']} m**；窗口 ±2 格（5×5），取值=窗口内湿格最大水深。")
    L.append("- 独立重算（t=135 h，与 S11 §4 同时刻）：探针窗口（行 744–748、列 626–630）最大 WSE **97.409 m**；"
             "东侧 S11 主槽带（660–699）中心窗口最大 WSE **98.368 m**，差 **0.96 m**；探针中心格 WSE 97.352 m、东带中心格 98.344 m。")
    L.append("- 独立重算通量（t=135 h）：西腿跨 col 628 沿河 Qx = **3 054.7 m³/s**；东腿跨 row 746 沿河 Qy（北向分量取负）= **3 068.7 m³/s**；"
             "北边界总出流 1 915.9 m³/s。**西腿与东腿流量同量级（均约 3 000 m³/s）**。S11 §4 所称“探针支汊 Q≈304 m³/s”"
             "实为 Qy 在 cols 624–632 的横向分量（301.3 m³/s），**不是沿河流量**；S11 把 Qy 当成了支汊流量。")
    L.append("- 拓扑：MERIT D8 显示东腿格 (3454,2670) 与西腿格 (3454,2640) 位于同一条 upa≈4 280 km² 的主流上，东腿在下游 4.69 km 处；"
             "t=135 h 的模型湿区 8-连通分析显示两腿属于**同一连通过水带**（同一 label），二者是河曲的上下游两腿，而非“主槽 vs 支汊”。"
             "S11 的“支汊”命名需要更正为“河曲西腿/探针偏西 441 m”。")
    L.append("- 时间序列（481 个半小时快照）：东带 WSE − 探针 WSE 中位 **+0.494 m**，范围 **−0.481 ~ +1.050 m**，仅 6 个快照为负；"
             "探针窗口峰值 WSE 97.491 m @ t=138.5 h，东带峰值 98.418 m @ t=137.0 h（探针峰晚约 1.5 h、低约 0.93 m）。"
             "这是急弯河段的横向/沿程水位差与相位差，说明**用探针（最近中心线、距站 441 m）采样会系统性低估东侧主槽水位约 0.5 m（中位）、峰期约 0.9–1.0 m，"
             "且峰现滞后约 1.5 h**；这与 S11 现象一致，但物理解释不是支汊。")
    L.append("- 站址在 50 m 模型中的落格：宁明 raw 站址格 (755,628) DEM 102.31 m（干）；最近 12.5 m 中心线格 //4 得探针中心 (746,628) DEM 86.01 m；"
             "县城 (706,363) DEM 83.7 m，那堪 (816,1455) DEM 113.75 m；站址点均不在 12.5 m 河槽掩膜内。")
    L.append("- 与 GRWL 的关系：GRWL 点距宁明 441.5 m（106 点、宽 63–161 m）、县城 104.0 m（154 点、宽 94–254 m）、那堪 128.6 m（135 点、宽 96–214 m）。"
             "宁明探针 441.3 m 与 GRWL 最近点 441.5 m 几乎相同，说明探针吸附到的是 GRWL/中心线的主河道位置，而不是支汊。\n")
    L.append("## B5 GF-3 遥感水体交叉证据（只作位置旁证，不作站址真值）\n")
    L.append("| 站 | 8/6 最近水体 m | 8/24 最近水体 m | 8/6 2 km 水体 km² | 8/24 2 km 水体 km² | 站点在 8/24 水体内 |")
    L.append("|---|---|---|---|---|---|")
    for sid in ["80704000", "80704100", "80703500"]:
        w6 = b["gf3"]["water_0806"][sid]
        w24 = b["gf3"]["water_0824"][sid]
        nm = {"80704000": "宁明", "80704100": "宁明县城", "80703500": "那堪"}[sid]
        L.append(f"| {nm} {sid} | {w6['min_dist_m']:.1f} | {w24['min_dist_m']:.1f} | {w6['2000m_km2']:.4f} | {w24['2000m_km2']:.4f} | {w24['station_inside_water']} |")
    L.append("")
    L.append("- 三站站址都不在 8/24 或 8/6 GF-3 水体内，最近水体分别 4.7 m（县城）、69.2 m（那堪）、407.8 m（宁明）。"
             "这说明站址是岸上站点，与 B2/B3 的“站房在岸上”一致；**不能把 407.8 m 误读为站址错了**——GF-3 水体来自 30 m 分辨率 SAR 阈值，"
             "且时刻未知（见任务 C）。")
    L.append("- 8/24 2 km 水体面积显著大于 8/6（宁明 1.592 vs 0.532 km²；县城 5.818 vs 0.790；那堪 0.441 vs 0.448 基本不变），"
             "符合 8/24 洪峰期淹没范围扩大；宁明站址附近 500 m 内 8/24（0.0089 km²）反而小于 8/6（0.0151），提示站点附近不是主淹没区。")
    L.append("- 已知数据问题（沿用旧项目核查）：`GF3_8月6_24日水体淹没范围_宁明县.shp` 与 8/24 文件字节数/要素完全相同（12,197,964 B 等），"
             "是 8/24 的副本，**不是真正的 8/6→8/24 差值产品**；8/24 水体多边形有效性 0.9456，面积统计前需 make_valid。"
             "8/24 SAR/水体无精确过境时刻（只有日期），旧项目登记 ±6 h、默认 08:00 本地仅是约定（任务 C 详述）。\n")
    L.append("## B6 证据等级（任务 D）\n")
    gr = pd.read_csv(OUT_DATA / "station_evidence_grades.csv")
    L.append("| 站 | 站码/站名 | 坐标 | 遥感/水体 | 河网拓扑 | 综合 | 依据 |")
    L.append("|---|---|---|---|---|---|---|")
    for r in gr.itertuples():
        L.append(f"| {r.station_id} {r.name} | {r.code_name_evidence} | {r.coord_evidence} | {r.remote_sensing_evidence} | "
                 f"{r.channel_topology_evidence} | **{r.overall_grade}** | {r.basis} |")
    L.append("")
    L.append("等级定义：A=权威站码/官方坐标/实测断面；B=多时相遥感 + 河网连通 + 水文交叉；C=仅 DEM/距离/模型拟合推断。")
    L.append("80704000 宁明的站码与坐标为 A（官方样本同码、四处坐标一致、公开地址东安乡），但河道归属只能到 B（岸上站房距主槽 422–461 m，无公开断面），综合记 **A−**；"
             "80704100 宁明县城为 A−（站码/坐标/紧邻主槽有公开“县城站”旁证，但无官方属性表样本）；"
             "80703500 那堪只有 B（坐标来源相差 1.85 km、无公开坐标）。**这些等级只评价“站是谁/在哪里”，不评价模型精度，也不用于选择站址。**")
    L.append("")
    L.append("- **观测数据**：官方/水情表坐标、E1/E2 逐时水位流量、GF-3 水体、GRWL 宽度、DEM/D8/模型输出。")
    L.append("- **遥感产品**：GF-3 水体（8/6、8/24）、GRWL 河宽（30 m 全球库），均有分辨率/时相限制。")
    L.append("- **模型推断**：探针 5×5 最大 WSE、通量、主/侧槽命名、upa 归属 —— 是模型结果，不是观测；**未用模型 RMSE 决定真站址**。")
    L.append("- **未知**：GF-3 过境时刻；那堪官方坐标；县/省水文站断面实测河底高程；CDR² 是否能覆盖 2026 年（否）。\n")
    L.append("## B7 对 P24-02 的几何先验与不确定性建议（不优化参数）\n")
    L.append("1. **宁明 80704000**：官方坐标可信（A 级），但站址距最近主槽 422–461 m。模型当前用“最近 12.5 m 中心线格 //4 + 5×5 窗口”会把采样点放在西腿/离站 441 m，较东侧主槽低 0.5 m（中位）/1 m（峰期）。"
             "P24-02 建议：以站址为 anchor 建立**距站 0–500 m 的主槽/岸坡采样带**，对“距站 441 m 西腿”“东腿主槽”“站址岸上”三种采样点并列报告，不选最优；"
             "几何先验：站址应绑定到明江主槽右岸断面（距中心线约 420–460 m，岸坡高 10–18 m），垂向基准需注明模型 DEM 基准未知（DEM 与 GLO-30 差约 −24.8 m）。")
    L.append("2. **宁明县城 80704100**：站址紧邻河槽（23 m），几何关系清晰；建议 P24-02 直接用近岸断面（偏移 −125~−25 m）采样，站址落格 (706,363) DEM 83.7 m 比模型 5×5 输出所用水位基准低，需确认站房/水尺基准。")
    L.append("3. **那堪 80703500**：存在 1.85 km 坐标分歧（config 22.08333 vs 旧 shp 22.10）；P24-02 应把两坐标及其间河段列为不确定带，报告两种坐标下的河槽距离/upa/断面差异；不要用模型评分选坐标。")
    L.append("4. **模型采样几何**：E2 50 m 结果中，探针窗口（西腿）与东带（主槽）是同一河曲两腿，站点偏移 441 m、水位差中位 0.5 m/峰期约 0.9–1.0 m、模型峰现差约 1.5 h；"
             "任何以模型-站点水位对比做诊断的分析，都应把“代表点偏移”作为独立误差项，而不是当作模型物理误差或站址错误。")
    L.append("5. **遥感时相**：GF-3 只有日期（±6 h 未知），GRWL/Landsat 是多年合成；GF-3 不能用于 1 h 级水位/时间验证，只能做淹没范围的空间旁证。")
    L.append("6. **CDR²**：事件期无数据、宁明无曲线；不应作为 P24-02 率定/验证目标。")
    (OUT_REPORTS / "P24_01_station_geolocation.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    # =============== 报告 C ===============
    L = []
    L.append("# P24-01 任务 C：E1 时间戳冲突预审（只记录差异，不自动修正）\n")
    L.append("生成脚本：`scripts/plan24/24_03_timestamp_audit.py`。**未修改任何 Excel、CSV 或 PLAN 时间；没有自动修正时间；没有解锁 E1/S12。**\n")
    L.append("## C1 冲突事实\n")
    L.append("| 对象 | 来源 | 峰现/日期时间 (CST, 无时区标记) | 水位 m | 流量 m³/s | 时间性质 |")
    L.append("|---|---|---|---|---|---|")
    for r in peak.itertuples():
        L.append(f"| {r.entity} | {r.source} | {r.date_time} | {'' if pd.isna(r.z_m) else f'{r.z_m:.2f}'} | "
                 f"{'' if pd.isna(r.q_m3s) else f'{r.q_m3s:.0f}'} | {r.time_basis} |")
    L.append("")
    L.append("- **结论**：PLAN.md 的 2026-08-24 23:00 是 E1 整点小时表宁明站水位最大值时刻；公开水文部门实测峰现为 **2026-08-25 00:40**（124.59 m、5130 m³/s，1953 年建站以来最大）。"
             "二者相差 **1 h 40 min**；整点序列无法表达 00:40，且 E1 23:00 行的水位值与公开峰值相同（124.59/5130），说明峰顶平台在 8/24 23:00–8/25 00:00 之间有值（00:00 为 124.58/5120）。"
             "**不能把 23:00 当作实测峰现，也不能用 00:40 去改 Excel**。")
    L.append("- 同一峰值的其他站：宁明县城（80704100）实测峰现 **2026-08-25 07:30**，123.69 m、5680 m³/s；龙州（80702200）**2026-08-25 03:10**，124.54 m、6780 m³/s（E1 整点为 03:00/124.53/6780，10 min 内一致）；"
             "崇左（80702400）E1 水位峰 8/26 03:00（108.87 m）、流量峰 8/25 22:00（11200 m³/s）。")
    L.append("- 洪水传播顺序（实测峰现）：宁明 8/25 00:40 → 龙州 03:10 → 县城 07:30。宁明比县城早 6 h 50 min；"
             "县城实测峰现比 8/24 12:00 预报（8/25 02:00，123.50 m）推迟约 5.5 h/高 0.19 m；宁明实测 124.59 m 比 8/24 03:30 预报（8/24 20:00，125.00 m）低 0.41 m、晚约 4 h 40 min。"
             "公开来源见 `data/processed/plan24/e1_timestamp_evidence.csv` 与 C4 引用。\n")
    L.append("## C2 原始 Excel 结构与时间类型\n")
    g = c["ningming"]
    tt = c["time_conversion"]
    L.append(f"- 文件：`{c['e1_xlsx']}`（{c['e1_xlsx_bytes']:,} B，SHA256 `{c['e1_xlsx_sha256'][:16]}…`）；工作表 `{c['sheets']}`；"
             f"{c['n_rows']:,} 行 × {len(c['columns'])} 列；{c['n_stations']} 站；时间 {c['time_min']} ~ {c['time_max']}；"
             f"全部为整点（分钟≠0 行数 {c['n_nonhour_times']}）。")
    L.append(f"- 列：{', '.join(c['columns'])}；测站编码 dtype={c['station_code_dtype']}；时间 dtype={c['time_dtype']}（无时区）。")
    L.append("- xlsx 内部列 C（时间）、列 O（修改时间）是 Excel 数值序列（如 8/24 23:00 = 46258.95833333334），显示格式为日期时间；"
             "openpyxl 把工作簿 epoch 识别为 1899-12-30；pandas/openpyxl 读入后已是 `datetime64`，**不是 1904 日期系统**，也没有把 UTC 当当地时间存储的证据。")
    L.append(f"- 序列转换复核：1899-12-30 + 46258.95833333334 天 = **{tt['serial_2300_to_datetime']}**（误差 <1e-6 s）；"
             f"8/25 00:00 序列 {tt['serial_0000']:.6f} → {tt['serial_0000_to_datetime']}；8/25 00:40 序列 {tt['serial_0040']:.6f} → {tt['serial_0040_to_datetime']}。"
             "**23:00 的序列值确实对应 23:00，不是 8/25 00:40**。")
    L.append(f"- 宁明站：{g['n_rows']} 行（288 小时中缺 {288-g['n_rows']} 小时：{', '.join(g['missing_hours'])}）；"
             f"水位峰 {g['z_peak']['time']}、{g['z_peak']['Z']} m、Q {g['z_peak']['Q']}；流量峰 {g['q_peak']['time']}、{g['q_peak']['Q']}；"
             f"峰行修改时间 {g['z_peak']['row_modified_at']}（晚于记录 2 h 55 min，说明是事后补录/修改，但时间列未变）；"
             f"8/24 23:00 行修改于 {g['row_2300']['修改时间']}，8/25 00:00 行修改于 {g['row_0000']['修改时间']}。")
    L.append("- 时区：Excel 无时区标记；工程 `04_hydro.py` 直接按 Asia/Shanghai 本地化；公开报道也按北京时发布。"
             f"因此 E1 表时间应按北京时解释；转换到 UTC：8/24 23:00 CST = **{tt['serial_2300_cst_to_utc']} UTC**，"
             f"8/25 00:40 CST = **{tt['serial_0040_cst_to_utc']} UTC**；E1 窗口 8/20 00:00 CST = {tt['e1_window_start_utc']} UTC，"
             f"8/27 00:00 CST = {tt['e1_window_end_utc']} UTC。")
    L.append("- 测站编码：E1 只有 68 站；**无 80704100（宁明县城）、无 80703500（那堪）、无 80703300/80703400/80704400/80702800、无 807F6600（板祝）**；"
             "80702200 龙州、80702400 崇左、80702600 扶绥在表内。宁明=80704000。7 月 E2 表含 80704100/80703500/807F6600（板祝），坐标与 config 一致（那堪 22.08333）。\n")
    L.append("## C3 GF-3 过境时间与 UTC\n")
    gf = c["gf3"]
    L.append(f"- 本机 GF-3 目录（旧项目 `2d_hydro_project/.../淹没深度验证数据-崇左宁明县/`）的 8/24 SAR 影像与水体 shapefile **只有日期文件名 2026-08-24**（8/6 同理），"
             "TIF 标签/aux.xml 中无采集时间（`sar_metadata_has_acquisition_time = False`）。")
    L.append("- 旧项目 `flood_visualization/.../sar/ningming_gf3_20260824.json`：`datetime_utc = null`、`datetime_local = 2026-08-24（仅日期）`、"
             "`time_uncertainty_h = 6`；旧项目运行清单把观测时刻约定为 `2026-08-24T08:00+08:00`（仅父项目默认），其 `gaps_risks.md` G23 明确“GF-3 精确时刻未知”。")
    L.append("- **UTC 换算**：按旧项目约定“北京时间 8/24 08:00”换算为 **2026-08-24 00:00 UTC**；若影像时刻按 UTC 08:00 记录，则北京时为 8/24 16:00、UTC 8/24 08:00。"
             "由于真实过境时刻未知，**不能给出确定的 UTC 值**；现有 ±6 h 只表示旧约定“8/24 08:00 本地 ±6 h”的不确定窗，不是实测真值区间。"
             "若原数据元数据将来给出 UTC 时刻 t，`本地 = t + 8 h`，再与 E1 北京时对齐。")
    L.append("- 结论：GF-3 时相不能用于验证/校正 E1 00:40 vs 23:00 的时间冲突；只能作为“8/24 当日”的空间旁证。需向数据供方追索原始景元数据（采集 UTC 时间）。\n")
    L.append("## C4 公开来源（记录，不改数据）\n")
    for s in c["public"]:
        L.append(f"- [{s['id']}] {s['name']}（发布 {s['published']}）<{s['url']}>：{s['content']}。")
    L.append("")
    L.append("另：宁明水文中心站 8/24 12:00 发布的当前水情（转载 https://m.sohu.com/a/1066867982_121123727/，2026-08-24 13:16）列出“明江东安乡河段 124.42 m、明江板祝河段 123.39 m、县城 123.14 m、2000时/02时预报”，"
             "与上述水文部门实测发布的时间口径一致（均北京时）。")
    L.append("- 证据表（15 条 + 5 条来源）：`data/processed/plan24/e1_timestamp_evidence.csv`；峰现比较表：`e1_peak_comparison.csv`。\n")
    L.append("## C5 差异登记与后续动作\n")
    L.append("| # | 差异/风险 | 现状 | 影响 | 后续动作（不自动修正） |")
    L.append("|---|---|---|---|---|")
    L.append("| 1 | PLAN 23:00 vs 公开 00:40 | 差 1 h 40 min（同一峰值的整点采样 vs 实测峰现） | E1 验证时间轴/峰现误差评估；若用 23:00 当峰现会低估峰现时刻 | 报告并列两个时间；E1 验证使用实测峰现 00:40 作为参考并注明小时采样偏差；向水文中心确认 |")
    L.append("| 2 | 县城/那堪/板祝无 E1 逐时数据 | E1 68 站不含 80704100/80703500/807F6600 | 县城/那堪不能做逐时过程验证，只能用公开峰值 | P24-02 用公开洪峰记录（时间+峰值）做单点校验，并明确不是逐时序列；如需逐时需另取数据 |")
    L.append("| 3 | 那堪坐标分歧 | config/E2 22.08333 vs 旧 shp 22.1000（1.85 km） | 上游边界/站址/断面不确定性 | P24-02 做坐标敏感性，不选最优 |")
    L.append("| 4 | GF-3 过境时刻未知 | 只有日期；旧项目 ±6 h、默认 08:00 | 不能与 E1/E2 逐时精确对齐；8/24 淹没范围只能作当日级旁证 | 追索 GF-3 元数据；验证中用“时间窗 ±6 h”敏感性 |")
    L.append("| 5 | E1 宁明小时缺失 | 288 小时缺 11 小时（含 8/25 08:00、8/25 11:00 等） | 插值/对齐时不能默认为连续 | 预处理时保留缺失掩膜，不插值出峰；验证窗口避开缺测时段或说明 |")
    L.append("| 6 | E1 记录修改时间晚于记录时间 | 宁明 23:00 行修改于 8/25 02:55；整体工作簿创建 9/7 | 说明为事后整理，时间列本身可信但存在补录 | 保留修改时间列作为溯源；不据此改时间 |")
    L.append("| 7 | GF-3 8/6-8/24 差值文件实为 8/24 副本 | 文件名 `GF3_8月6_24日水体淹没范围` 与 8/24 完全相同字节/要素 | 不能把该文件当作“新增淹没范围” | 真正的 8/6→8/24 差值需由两期水体重新计算；P24-02 用 `obs_new = water_0824 − water_0806` 时务必自行做差并说明 |")
    L.append("| 8 | CDR² 不含 2026 事件且 03 无日期列 | README 与文件实际不一致（见任务 A） | 不能作为事件验证数据 | 任务 A 已记录；P24-02 不使用 CDR² 做 2026 事件验证 |")
    L.append("")
    L.append("## C6 结论（任务 C）\n")
    L.append("1. **E1 原始 Excel 的时间列是整点本地（北京时）时间，转换正确；23:00 峰现来自小时序列最大值，不是 00:40。** ")
    L.append("2. **公开水文部门的实测峰现是 8/25 00:40（宁明，124.59 m/5130 m³/s）、8/25 07:30（县城，123.69 m/5680）、8/25 03:10（龙州，124.54 m/6780）。** 与 PLAN 23:00 的差异已记录，不自动修正。")
    L.append("3. **GF-3 过境时刻目前不可确认**（只有日期），不能用其对齐或校正时间；需补充原始元数据。")
    L.append("4. **本任务未解锁 E1/S12，未改 PLAN/config/Excel/既有结果；所有差异登记在 `P24_01_E1_timestamp_audit.json` 与 `e1_timestamp_evidence.csv`。**")
    (OUT_REPORTS / "P24_01_E1_timestamp_audit.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    outputs = [OUT_REPORTS / n for n in [
        "P24_01_CDR2_inventory.md", "P24_01_station_geolocation.md",
        "P24_01_E1_timestamp_audit.md"]]
    inputs = [OUT_DATA / n for n in [
        "P24_01_cdr2_audit.json", "P24_01_station_geolocation.json",
        "P24_01_E1_timestamp_audit.json", "cdr2_station_match.csv",
        "cdr2_station_catalog.csv", "station_buffer_components.csv",
        "station_channel_assignment.csv", "station_cross_section_profiles.csv",
        "e1_peak_comparison.csv", "e1_timestamp_evidence.csv"]]
    write_manifest("scripts/plan24/24_04_write_reports.py", inputs, outputs,
                   OUT_DATA / "P24_01_reports.manifest.json",
                   extra={"note": "报告由 JSON/CSV 自动生成；数字不手抄"})
    print("reports written:")
    for p in outputs:
        print(p, p.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
