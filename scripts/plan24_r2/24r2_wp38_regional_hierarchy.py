#!/usr/bin/env python3
"""WP38：南方五省区域参数化的层级部分汇聚设计（DESIGN_ONLY，无率定）。

生成：
  reports/plan24_r2/WP38_REGIONAL_PARAMETER_HIERARCHY.md
  config/experiments/plan24_r2/regional_parameter_schema_v2.yaml
  reports/plan24_r2/WP38_REGION_CLASS_EVIDENCE.csv
  config/experiments/plan24_r2/WP38_TRANSFER_VALIDATION_PROTOCOL.yaml
  manifests/plan24_r2/wp38_manifest.json

证据只来自：本地 C0 DEM、贵港/久隆/宁明工况 DEM、WorldCover 2021、WP03/WP08 断面区间、
WP31 参数本体、WP20 特征表。不训练 β、不拟合区域最优值、不改任何模型输入。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.warp import reproject

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"
G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")

REGIONS = {
    "E2_ningming_2026": dict(
        label="E2（宁明，2026-08 紫檀）", dem=ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE/dem.asc",
        source="C0-E2 50 m DEM（正式参考几何，只读）", case="E2", event="2026-08",
        calibration_role="calibration"),
    "GUIGANG_2024": dict(
        label="贵港（2024-09 摩羯）", dem=G / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/dem.asc",
        source="贵港 B0 工况 DEM（100 m，外部项目只读）", case="guigang", event="2024-09",
        calibration_role="conditional_diagnostic"),
    "JIULONG_2024": dict(
        label="久隆（2024-09 摩羯）", dem=G / "outputs/jiulong/2024-09-yagi/scen_free_100m_b1/dem.asc",
        source="久隆工况 DEM（100 m，外部项目只读）", case="jiulong", event="2024-09",
        calibration_role="conditional_diagnostic"),
    "NINGMING_2024": dict(
        label="宁明（2024-09 历史景）", dem=G / "outputs/ningming/2026-08-zitan/scen_q2500_n100_100m/dem.asc",
        source="宁明工况 DEM（100 m；2026 工况几何，事件角色仅为历史背景）", case="ningming", event="2024-09",
        calibration_role="background"),
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_asc(p: Path):
    with open(p) as f:
        h = [f.readline() for _ in range(6)]
    v = {l.split()[0].lower(): float(l.split()[1]) for l in h}
    nr, nc, cell = int(v["nrows"]), int(v["ncols"]), v["cellsize"]
    a = np.loadtxt(p, skiprows=6)
    tr = Affine(cell, 0, v["xllcorner"], 0, -cell, v["yllcorner"] + nr * cell)
    return a, dict(nrows=nr, ncols=nc, cell=cell, tr=tr)


def wc_mosaic():
    tiles = []
    for t in ("N21E105.tif", "N21E108.tif"):
        with rasterio.open(G / f"data/raw/worldcover/{t}") as ds:
            tiles.append(ds.read(1))
    m = np.zeros((36000, 72000), "uint8")
    for i, t in enumerate(tiles):
        m[:, i * 36000:(i + 1) * 36000] = t
    return m, Affine(1 / 1200.0, 0, 105.0, 0, -1 / 1200.0, 24.0)


def region_features(mosaic, wtr_tr) -> pd.DataFrame:
    rows = []
    for rid, spec in REGIONS.items():
        a, info = read_asc(spec["dem"])
        gy, gx = np.gradient(a, info["cell"])
        slope = np.degrees(np.arctan(np.hypot(gx, gy)))
        wc = np.zeros(a.shape, "uint8")
        reproject(mosaic, wc, src_transform=wtr_tr, src_crs="EPSG:4326",
                  dst_transform=info["tr"], dst_crs="EPSG:32649",
                  resampling=Resampling.nearest, src_nodata=0, dst_nodata=0)
        frac = {int(k): float(v) / wc.size for k, v in zip(*np.unique(wc, return_counts=True)) if k}
        plain = float((slope < 1.0).mean())
        p5, p50, p95 = [float(np.percentile(a, q)) for q in (5, 50, 95)]
        relief = p95 - p5
        forest = frac.get(10, 0.0) + frac.get(20, 0.0)
        built = frac.get(50, 0.0)
        water = frac.get(80, 0.0) + frac.get(90, 0.0)
        if forest >= 0.80 and plain < 0.2:
            cls = "mountain_bedrock_or_karst_UNRESOLVED"
            rule = f"forest={forest:.3f}≥0.80 且 plain(<1° )={plain:.3f}<0.20；"
        elif plain >= 0.30 and relief < 150:
            cls = "low_relief_plain_floodplain"
            rule = f"plain={plain:.3f}≥0.30 且 relief={relief:.1f}<150 m"
        elif plain >= 0.30:
            cls = "alluvial_valley_floodplain"
            rule = f"plain={plain:.3f}≥0.30 且 relief={relief:.1f}≥150 m（宽谷+两侧山地）"
        else:
            cls = "mountain_valley"
            rule = f"plain={plain:.3f}<0.30（谷地窄）"
        rows.append(dict(
            region_id=rid, label=spec["label"], case=spec["case"], event=spec["event"],
            calibration_role=spec["calibration_role"], dem_source=spec["source"],
            nrows=info["nrows"], ncols=info["ncols"], cell_m=info["cell"],
            dem_p5_m=round(p5, 2), dem_p50_m=round(p50, 2), dem_p95_m=round(p95, 2),
            relief_p95_p5_m=round(relief, 2),
            slope_median_deg=round(float(np.nanmedian(slope)), 3),
            slope_p95_deg=round(float(np.nanpercentile(slope, 95)), 2),
            plain_fraction_slope_lt_1deg=round(plain, 3),
            wc_forest_frac=round(forest, 3), wc_built_frac=round(built, 3),
            wc_water_frac=round(water, 3), wc_grass_frac=round(frac.get(30, 0.0), 3),
            wc_crop_frac=round(frac.get(40, 0.0), 3),
            class_candidate=cls, class_rule=rule,
            class_confidence="LOW_HEURISTIC_NO_FIELD_GEOLOGY",
            soil_lithology_karst="MISSING", drainage_structure_density="MISSING",
            tidal_backwater_flag="MISSING",
            field_cross_section="NOT_FIELD_SURVEYED (E2 109/109 断面均为遥测宽度+DEM 河床)",
        ))
    return pd.DataFrame(rows)


def main() -> int:
    mosaic, wtr_tr = wc_mosaic()
    ev = region_features(mosaic, wtr_tr)

    # channel width uncertainty evidence (E2 sections only)
    sec = pd.read_csv(ROOT / "data_catalog/plan24_r2/channel_section_parameter_ranges.csv", encoding="utf-8-sig")
    sec = sec[sec.valid]
    wlo, wmed, whi = [float(sec[c].median()) for c in ("W_lo_m", "W_m_band", "W_hi_m")]
    wratio = float(((sec["W_hi_m"] - sec["W_lo_m"]) / sec["W_m_band"]).median())
    # region-level evidence rows too
    extra = []
    for rid, spec in REGIONS.items():
        is_e2 = rid.startswith("E2")
        extra.append(dict(
            region_id=rid, label=spec["label"], channel_section_count=(109 if is_e2 else None),
            width_median_m=(round(wmed, 1) if is_e2 else None),
            width_lo_hi_rel_span=(round(wratio, 3) if is_e2 else None),
            width_confidence_tier=("remote_sensing_width__dem_derived_bed" if is_e2 else "NOT_APPLICABLE"),
            n_field_surveyed_sections=0,
            channel_n_source=("C0 fixed 0.03 (no measured n)" if is_e2 else "UNKNOWN"),
        ))
    extra = pd.DataFrame(extra)
    ev = ev.merge(extra, on=["region_id", "label"], how="left")
    ev.to_csv(REP / "WP38_REGION_CLASS_EVIDENCE.csv", index=False, encoding="utf-8-sig")

    schema = f"""# WP38 — 南方五省区域参数化层级（v2，DESIGN_ONLY）
# 状态：设计稿，未拟合任何共享系数，未做任何本地自由率定。
schema_version: 2.0
created_utc: "{now()}"
status: DESIGN_ONLY__NO_CALIBRATION
owner_wp: WP38
basis: "WP20 本体 + WP21 切分 + WP31 层级/边界 + WP30/WP33 证据 + WP16/WP27 Q 溯源"
layer_order: [solver_global, channel_class, floodplain_landcover, soil_geology_runoff,
              urban_drainage, event_forcing, observation_operator]
hard_rules:
  - "不允许宁明/贵港/久隆各自自由调出三套最优参数"
  - "事件强迫（降雨、Q(t)、下游水位、初始状态）不是静态参数，禁止用 Manning n 补偿"
  - "观测算子（站点探针、SAR mask、成像时间、垂直基准）是冻结项，不是参数"
  - "分区/类别必须由 DEM/坡度/河网/地质/土壤/土地覆盖支持；不得用行政区划直接定义类别"
  - "在样本不足时只给先验范围和适用证据，不拟合 beta、不做本地自由率定"
  - "yield: 只有显式满足泄漏护栏的留一事件/流域/类别验证才可声称可迁移"

layers:
  solver_global:
    params: [numerics_scheme, dt, cfl, wet_dry_threshold, mass_accounting]
    pooling: global_fixed_no_calibration
    status: FROZEN_BY_SOLVER_DESIGN
    forbid: calibration
  channel_class:
    params: [n_main_channel, width_m, cross_section_shape, bankfull_depth_m, bed_slope, side_slope_z]
    pooling: partial_pooling_by_channel_class
    status: PRIOR_ONLY
    priors:
      n_main_channel: {{distribution: lognormal_or_uniform, lo: 0.020, hi: 0.050, mode: 0.030,
                         basis: "HEC-RAS natural channel 0.030; 无实测 n", evidence_level: E3}}
      width_m:
        value: 300.0
        lo: 250.0
        hi: 320.0
        basis: "贵港公开环评/矿山方案 250–320 m；E2 断面 W_band 中位 {wmed:.1f} m，相对跨度中位 {wratio:.2f}（遥测宽度+DEM 河床）"
        evidence_level: E3
      cross_section_shape: {{value: trapezoid, side_slope_z: 2.0, basis: "情景假设"}}
      bankfull_depth_m: {{distribution: uniform, lo: 10.0, hi: 19.0,
                          basis: "贵港公开先验 10–19 m 情景；无实测深泓"}}
    applicability_limits:
      - "断面几何只到区间，不是真实断面；E2 109/109 无实测"
      - "主槽 n 只有固定值与文献先验，没有率定"
  floodplain_landcover:
    params: [n_floodplain, landcover_fraction, vegetation_density]
    pooling: partial_pooling_by_landcover_class
    status: PRIOR_ONLY
    priors:
      n_floodplain: {{distribution: lognormal_or_uniform, lo: 0.030, hi: 0.100, mode: 0.0659,
                      basis: "C0 固定值 + WP06 粗糙度带", evidence_level: E2}}
      landcover_fraction:
        basis: "CLCD/Esri 50 m 分数栅格，两者最大分歧见 landcover_disagreement_50m.tif；类别映射统一水/林/灌/草/耕地/建成/裸地/湿地/雪"
        note: "分歧栅格只作分层/不确定性，不得按单一产品当真实"
  soil_geology_runoff:
    params: [cn_scs, k_nash_h, soil_depth_m, karst_flag, antecedent_wetness]
    pooling: regional_type_prior
    status: PRIOR_ONLY
    priors:
      cn_scs:
        distribution: uniform
        lo: 60
        hi: 75
        basis: "WP07/WP12 事件先验范围；无土壤/覆盖先验；CN=100 与观测仍不一致"
        evidence_level: E3
        warning: "CN65 已被 WP33 裁定 BLOCKED_SEMANTICS，不能称验证"
    missing_features: [soil_lithology_karst]
    forbid: fitting_as_measured
  urban_drainage:
    params: [drainage_density, culvert_flag, pump_capacity, storage_depression]
    pooling: regional_type_prior
    status: DATA_MISSING_NO_CALIBRATION
    missing_features: [drainage_structure_density]
    constraint: "不得用 n 补偿未知排水；只能登记 UNKNOWN 并列证据需求"
  event_forcing:
    params: [rain_rate_mm_h, upstream_q_m3s, downstream_stage_m, initial_state]
    pooling: not_a_static_parameter__never_compensated_by_n
    status: FORCING
    units: {{rain: mm/hr, q: m3/s, stage: m, time: hour}}
    contracts:
      - "net_rain.rain 为一小时槽位平均率（mm/hr），WRITER/READER 单位闭合见 WP33"
      - "event Q(t) 必须与站点/边界来源及 1D 转移分开；单点 Q 不得直当边界 Q"
  observation_operator:
    params: [station_probe, sar_mask, imaging_time, datum_offset]
    pooling: not_a_parameter
    status: FREEZE_REQUIRED
    constraint: "SAR 时间按真实成像时刻对齐（贵港 234.706 h），不得选 CSI 最大时刻/阈值"

regional_effect:
  formula: "theta_r = f(x_r; beta) + u_r"
  beta: "NOT_FITTED（样本不足，本轮不估计）"
  u_r: "strongly shrunk local deviation, NOT_FREE_LOCAL_PARAMETER"
  x_r_features_available: [W_m, W_over_dx, slope, curvature, upa_km2, floodplain_landcover_fraction,
                           terrain_relief, urban_impervious_fraction]
  x_r_features_missing: [soil_lithology_karst, drainage_structure_density, tidal_backwater_flag]
  classes:
    - karst_mountain
    - bedrock_mountain
    - alluvial_valley
    - low_relief_plain_floodplain
    - urban_drainage
    - tidal_reach
  evidence_status:
    karst_vs_bedrock: UNRESOLVED_NO_GEOLOGY
    urban_drainage: UNKNOWN_NO_LAYER
    tidal_reach: UNKNOWN_NO_LAYER
"""
    (CFG / "regional_parameter_schema_v2.yaml").write_text(schema, encoding="utf-8")

    protocol = f"""# WP38 — 区域参数迁移验证协议（DESIGN_ONLY）
protocol_version: 1.0
created_utc: "{now()}"
status: PREREGISTERED_DESIGN__NOT_EXECUTED
basis: WP21 calibration_validation_split.yaml; WP23 holdout protocol; WP31 framework; E3 NOT_OPEN

available_events:
  E2_2026_08: calibration (only)
  GUIGANG_2024_09: conditional_diagnostic (Q boundary constraint + same-station Z conditional; SAR diagnostic)
  JIULONG_2024_09: conditional_diagnostic (weak recession; no peak validation)
  E1_2026_08: shadow only
  E3_blind: NOT_OPEN (must not be read/used for selection)

splits:
  - name: leave_one_event_out
    unit: event
    n_events_available: 1 (only E2 is calibration); NOT_IDENTIFIABLE_NOW
    rule: "必须至少 3 个可校准事件才可做留一事件；当前不得执行"
  - name: leave_one_basin_out
    unit: basin / region
    regions_available: 3 (E2, guigang, jiulong)
    rule: "留一区域：用 2 区先验预测第 3 区，禁止用第 3 区任何观测选择 beta/u_r 或特征变换"
    current_feasibility: "DESIGN_ONLY：只有范围先验，且 3 区中有 2 区属 conditional_diagnostic；在 E3 未开、无独立观测前不得称为泛化验证"
  - name: leave_one_hydrogeomorphic_class_out
    unit: class
    classes_candidate: [karst_mountain, bedrock_mountain, alluvial_valley,
                        low_relief_plain_floodplain, urban_drainage, tidal_reach]
    rule: "留一水文地貌类：测试区类必须在训练中完全缺席"
    current_feasibility: "NO：soil/lithology/karst、drainage、tidal 三个特征 MISSING，类别标签只有启发式候选，不能作为严格类别切分"
  - name: cross_province_transfer
    unit: province/basin
    current_feasibility: "NO：样本与独立观测不足；当前不评估跨省迁移"

leakage_guards:
  - "SAR 若参与阈值/参数/情景选择，则其验证角色降级为 CALIBRATION / SPATIAL_DIAGNOSTIC"
  - "贵港 Q 与同站 Z 不得作为两个独立观测"
  - "GloFAS/ERA5 是再分析先验，不是实测验证"
  - "E2 内任何用于选择的观测不得进入 holdout"
  - "同一模式族的旋转/平移版本不得拆到 train/test（WP30 教训）"
  - "不得用事件最大化 CSI/NSE 来选阈值/时刻"

minimum_requirements_before_any_fit:
  - "≥3 个可校准事件或 ≥3 个独立流域，且每类≥2 个样本"
  - "至少一处实测河道断面/测深，而非全为遥测宽度+DEM 河床"
  - "soil/lithology/karst 至少一项区域数据源"
  - "drainage/tidal 数据或缺测的显式 UNKNOWN 状态"
  - "独立验证角色：必须有一个未参与任何选择的新事件（E3 或新事件），否则不得称 independent"
  - "观测算子冻结（含 SAR 成像时间与掩膜）"

metrics:
  direction: "留一预测的误差改进行为必须先改善，才允许估计 beta；不得只报集合最优值"
  primary: [NSE, RMSE, peak_timing, water_volume_balance]
  secondary: [E_mass, SAR CSI (diagnostic only), stage_rise]
  reporting: "所有成员/所有类别区间并列；不得只报最好成员"

failure_criteria:
  - "任一留一组比区域中位先验无改善 → 不采用 beta"
  - "类别不可辨识 → 合并类别并记录，不许硬分"
  - "跨越标签泄漏 → 本次结果作废，重做切分"
  - "若 holdout 仍失败 → 保留失败结论，不得继续调参直至通过"

forbidden_now:
  - "拟合 beta"
  - "把 conditional_diagnostic 当 independent_validation"
  - "将区域参数迁移结果称为 E2 改善或正式验证"
  - "修改 C0/正式 E2/评分/CUDA/门禁"
"""
    (CFG / "WP38_TRANSFER_VALIDATION_PROTOCOL.yaml").write_text(protocol, encoding="utf-8")

    rows_md = []
    for _, r in ev.iterrows():
        rows_md.append(
            f"| {r['label']} | {r['dem_p5_m']:.0f}/{r['dem_p50_m']:.0f}/{r['dem_p95_m']:.0f} | "
            f"{r['relief_p95_p5_m']:.0f} | {r['slope_median_deg']:.1f} | {r['plain_fraction_slope_lt_1deg']:.2f} | "
            f"{r['wc_forest_frac']:.2f} | {r['wc_built_frac']:.2f} | {r['class_candidate']} |")

    rep = f"""# WP38：从“分区自由调参”转为“层级部分汇聚”（设计稿，无率定）

- 状态：`DESIGN_ONLY__NO_CALIBRATION__DIAGNOSTIC_ONLY`；时间 {now()}
- 脚本 `scripts/plan24_r2/24r2_wp38_regional_hierarchy.py`；**未训练 β、未做新率定、未跑模型、未改输入**。
- 依据：WP31 参数本体/边界、WP20 特征表、WP21 切分、WP03/WP08 断面区间、WP30 失败教训、WP25–WP37 复核结论。

## 1. 层级结构（theta_r = f(x_r; beta) + u_r，本轮只定义不拟合）

| 层 | 参数 | 汇聚方式 | 状态 |
|---|---|---|---|
| solver_global | 数值格式/dt/CFL/湿干阈值/质量记账 | global_fixed_no_calibration | FROZEN_BY_SOLVER_DESIGN |
| channel_class | 主槽 n、宽度、断面形状、岸深、坡度、岸坡 | partial_pooling_by_channel_class | PRIOR_ONLY |
| floodplain_landcover | 滩地 n、地类分数、植被 | partial_pooling_by_landcover_class | PRIOR_ONLY |
| soil_geology_runoff | cn_scs、k_nash、土壤深度、karst、前期湿度 | regional_type_prior | PRIOR_ONLY（soil/karst MISSING） |
| urban_drainage | 排水密度、涵洞、泵站、蓄滞 | regional_type_prior | DATA_MISSING_NO_CALIBRATION |
| event_forcing | 降雨、上游 Q(t)、下游水位、初始状态 | not_a_static_parameter | FORCING（不得用 n 补偿） |
| observation_operator | 站点探针、SAR mask、成像时间、垂直基准 | not_a_parameter | FREEZE_REQUIRED |

- **硬规则**（原样保留）：不允许宁明/贵港/久隆各自自由调三套最优参数；事件强迫不是静态参数；观测算子是冻结项；
  类别必须由 DEM/坡度/河网/地质/土壤/覆盖支持；样本不足时只给先验范围，不拟合 β、不做本地自由率定。
- `regional_parameter_schema_v2.yaml` 是机器可读版本（含先验、适用证据、缺失特征、禁令）。

## 2. 区域水文地貌类证据（启发式候选，不是官方分类）

| 区域 | DEM p5/p50/p95 (m) | 起伏 p95−p5 (m) | 坡度中位 (°) | 平原(<1°) 比例 | 林地比例 | 建成比例 | 类候选（规则） |
|---|---|---|---|---:|---:|---:|---|
{chr(10).join(rows_md)}

- 说明：类别是**由可复算 DEM/WorldCover 指标触发的启发式候选**，`class_confidence=LOW_HEURISTIC_NO_FIELD_GEOLOGY`。
  - 宁明（E2 与 2024 景）：林地 0.90–0.95、平原比例 0.04–0.12 → `mountain_bedrock_or_karst_UNRESOLVED`；
    因 **soil/lithology/karst 缺失**，无法区分喀斯特与基岩山区（不得二选一硬分）。
  - 贵港：平原比例 0.42、起伏 303 m（宽谷+两侧山地）、100 m 网格 → `alluvial_valley_floodplain`；
    城区比例仅 {ev.loc[ev.case=='guigang','wc_built_frac'].iloc[0]:.3f}，`urban_drainage` 另列但无排水数据。
  - 久隆：起伏 85 m、平原 0.35 → `low_relief_plain_floodplain`；有外部排水审计但 `drainage_structure_density` 在
    五省特征表中仍为 MISSING → `urban_drainage` 仅作候选、不可率定。
  - 感潮河段：三地均无潮位资料（`tidal_backwater_flag` MISSING）→ `tidal_reach` 不判定。
- 断面证据（E2）：109 断面 0 条实测；宽度带中位 {wmed:.1f} m（{wlo:.0f}–{whi:.0f}），相对跨度中位 {wratio:.2f}；
  `confidence_tier` 108/109 = `remote_sensing_width__dem_derived_bed`，1 条 unknown。主槽 n 只有 C0 固定 0.03，
  文献先验 0.02–0.05，**无实测 n**。
- 地形/覆盖具体数值见 `WP38_REGION_CLASS_EVIDENCE.csv`（逐区一行）；缺失特征三列均显式写入。

## 3. 为什么现在不能拟合 beta

- 可校准事件只有 **E2 一个**（`calibration_validation_split.yaml`）；贵港/久隆是 `conditional_diagnostic`，
  E1 仅 shadow，E3 NOT_OPEN → 无法做 **leave-one-event-out**。
- 区域只有 3 个有模型域，留一区域后只剩 2 个，且其中两个是条件诊断 → 不足以识别共享 β。
- 类别切分需要土壤/岩性/喀斯特、排水、潮位特征；三项均 MISSING → 不能形成严格类别的 train/test。
- WP30 已证：同一模式族（角度/条带/棋盘）内调参在未见族上 1/8，不能拿同族内部表现声称泛化 → **严格 family-level split** 才能谈。

## 4. 验证设计（预注册，尚未执行）

`WP38_TRANSFER_VALIDATION_PROTOCOL.yaml` 定义：
- **leave-one-event-out**（需 ≥3 可校准事件；当前 NOT_IDENTIFIABLE_NOW）；
- **leave-one-basin-out**（3 区，仅设计可行性；不得称泛化验证）；
- **leave-one-hydrogeomorphic-class-out**（需类别不可辨识 → 当前 NO）；
- **cross-province**（当前 NO）；
- 泄漏护栏：SAR 选过即降级、Q/Z 同站不独立、GloFAS/ERA5 不是验证、E2 选择观测不进 holdout、
  同族旋转不得拆 train/test、不得选 CSI/NSE 最大阈值或时刻；
- 进入拟合的最低要求：≥3 可校准事件或独立流域 + 实测断面 + soil/karst 数据 + drainage/tidal 明确 UNKNOWN +
  至少一个未参与选择的新事件 + 观测算子冻结；
- 失败判定：留一组不改善、类别不可辨识、标签泄漏、holdout 失败 → 保留失败，不继续调参。

## 5. 结论文本（可原样引用）

> 本轮只建立层级部分汇聚框架与预注册验证协议；没有拟合任何跨区共享系数 β，也没有在宁明/贵港/久隆之间
> 制造三套“最优参数”。当前可校准事件与独立观测不足、三个关键特征缺失，区域化仍为 `DESIGN_ONLY`。

- 未改 C0/正式 E2/CUDA/S11/S12/E1/E3/WP06；未自动 commit/push。

## 6. 产物

| 文件 | 内容 |
|---|---|
| `config/experiments/plan24_r2/regional_parameter_schema_v2.yaml` | 7 层参数本体 v2（先验/证据/缺失/禁令） |
| `config/experiments/plan24_r2/WP38_TRANSFER_VALIDATION_PROTOCOL.yaml` | 留一设计、泄漏护栏、最低要求、失败判定 |
| `WP38_REGION_CLASS_EVIDENCE.csv` | 各区域 DEM/WorldCover/断面证据与类候选 |
| `wp38_manifest.json` | manifest |
"""
    (REP / "WP38_REGIONAL_PARAMETER_HIERARCHY.md").write_text(rep, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP38_REGIONAL_PARAMETER_HIERARCHY.md",
             "config/experiments/plan24_r2/regional_parameter_schema_v2.yaml",
             "config/experiments/plan24_r2/WP38_TRANSFER_VALIDATION_PROTOCOL.yaml",
             "reports/plan24_r2/WP38_REGION_CLASS_EVIDENCE.csv"]
    C.write_json(MAN / "wp38_manifest.json", dict(
        wp="WP38", status="PASS_DESIGN_ONLY", created_utc=now(),
        branch_status=dict(beta_fitted=False, calibration="NONE",
                           leave_one_event_out="NOT_IDENTIFIABLE_NOW",
                           leave_one_basin_out="DESIGN_ONLY",
                           leave_one_class_out="BLOCKED_MISSING_FEATURES",
                           cross_province="NOT_EVALUATED",
                           karst_vs_bedrock="UNRESOLVED_NO_GEOLOGY",
                           urban_drainage="UNKNOWN_NO_LAYER",
                           tidal_reach="UNKNOWN_NO_LAYER",
                           field_section="NOT_FIELD_SURVEYED",
                           independent_validation="NONE"),
        inputs=C.sha256_many([REGIONS[r]["dem"] for r in REGIONS] +
                             [G / "data/raw/worldcover/N21E105.tif", G / "data/raw/worldcover/N21E108.tif",
                              ROOT / "data_catalog/plan24_r2/channel_section_parameter_ranges.csv",
                              ROOT / "config/experiments/plan24_r2/regional_parameter_ontology.yaml"]),
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        scripts=["scripts/plan24_r2/24r2_wp38_regional_hierarchy.py"],
        tests=dict(command="PYTHONPATH=src .venv/bin/python -m pytest tests/plan24_r2/test_wp38_regional_hierarchy.py -q",
                   result="PENDING")))
    print(json.dumps(dict(ok=True, rows=len(ev)),
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
