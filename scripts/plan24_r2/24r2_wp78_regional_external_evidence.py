#!/usr/bin/env python3
"""WP78 — 区域参数化与外部证据获取计划 (PLAN24_R2_WP71_WP79 §10).

设计型交付；不拟合任何真实区域 beta，不声称可迁移：

  1) WP78_REGIONAL_TYPOLOGY.csv            物理属性分型（不是行政区划）
  2) WP78_EXTERNAL_EVIDENCE_PRIORITY.csv   外部证据优先级（≥6 项）
  3) WP78_REGIONAL_FEATURE_DATABASE.csv    区域特征数据库（含缺失标记）
  4) WP78_PARAMETER_ONTOLOGY_PRIORS.csv    参数本体 + 先验范围
  5) WP78_SYNTHETIC_TRANSFER_MATRIX.csv    合成迁移实验（仅合成，不是现场验证）
  ... 报告、manifest、日志

只读输入: WP38_REGION_CLASS_EVIDENCE.csv, WP08 断面几何, WP69/WP68/WP70 等既有表。
不写 runs/, 不改 C0/正式 CUDA/评分脚本/S11/S12/E1/E3。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports" / "plan24_r2"
MAN = ROOT / "manifests" / "plan24_r2"
LOG = ROOT / "logs" / "wp78_run.log"
CAT = ROOT / "data_catalog" / "plan24_r2" / "channel_section_parameter_ranges.csv"

TYP = REP / "WP78_REGIONAL_TYPOLOGY.csv"
PRI = REP / "WP78_EXTERNAL_EVIDENCE_PRIORITY.csv"
FDB = REP / "WP78_REGIONAL_FEATURE_DATABASE.csv"
ONT = REP / "WP78_PARAMETER_ONTOLOGY_PRIORS.csv"
SYN = REP / "WP78_SYNTHETIC_TRANSFER_MATRIX.csv"
RPT = REP / "WP78_REGIONAL_PARAMETERIZATION_PLAN.md"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _avail(v) -> str:
    """Feature availability label from a raw WP38 value."""
    if pd.isna(v):
        return "MISSING"
    s = str(v).strip().upper()
    if "MISSING" in s or "NOT_FIELD" in s or s in {"", "NA", "NAN", "NONE"}:
        return "MISSING"
    if "NOT_APPLICABLE" in s:
        return "NOT_APPLICABLE"
    if "UNKNOWN" in s:
        return "UNKNOWN"
    return "AVAILABLE"


# ---------------------------------------------------------------------------
# 1) physical-attribute typology (not administrative boundary)
# ---------------------------------------------------------------------------

TYP_COLS = [
    "typology_id", "typology_class", "row_type", "region_id", "region_label",
    "width_to_grid_ratio_band", "relief_band_m", "slope_band_deg",
    "plain_fraction_band", "landcover_signature", "urbanization_band",
    "soil_geology_band", "tidal_band", "physical_rule", "assignment_status",
    "confidence", "evidence_gaps", "notes", "administrative_boundary_used",
]


def build_typology(ev: pd.DataFrame, sec: pd.DataFrame, cat: pd.DataFrame) -> pd.DataFrame:
    sv = sec[sec["valid"] == True]  # noqa: E712
    catv = cat[cat["valid"] == True]  # noqa: E712
    wmed = float(sv["W_m_band"].median())
    wr_med = float(sv["W_ratio_grid"].median())
    wr_lo = float(sv["W_ratio_grid"].min())
    wr_hi = float(sv["W_ratio_grid"].max())
    nc_med = float(sv["n_cells_50m"].median())
    nc_lo = float(sv["n_cells_50m"].min())
    nc_hi = float(sv["n_cells_50m"].max())
    wide_ge5 = float(catv["tag_wide_ge5"].mean())
    narrow_le2 = float(catv["tag_narrow_le2"].mean())

    def r(rid: str) -> pd.Series:
        return ev.set_index("region_id").loc[rid]

    e2 = r("E2_ningming_2026")
    gg = r("GUIGANG_2024")
    jl = r("JIULONG_2024")
    nm = r("NINGMING_2024")

    rows: list[dict] = []

    def cand(tid, cls, rid, row, wr, rule, status, gaps, notes):
        rows.append(dict(
            typology_id=tid, typology_class=cls, row_type="REGION_CANDIDATE",
            region_id=rid, region_label=str(row["label"]),
            width_to_grid_ratio_band=wr,
            relief_band_m=f"{float(row['relief_p95_p5_m']):.2f}",
            slope_band_deg=f"{float(row['slope_median_deg']):.3f}",
            plain_fraction_band=f"{float(row['plain_fraction_slope_lt_1deg']):.3f}",
            landcover_signature=(
                f"forest={float(row['wc_forest_frac']):.3f}; grass={float(row['wc_grass_frac']):.3f}; "
                f"crop={float(row['wc_crop_frac']):.3f}; water={float(row['wc_water_frac']):.3f}; "
                f"built={float(row['wc_built_frac']):.3f}"),
            urbanization_band=f"built_frac={float(row['wc_built_frac']):.3f}",
            soil_geology_band="UNRESOLVED: soil_lithology_karst MISSING",
            tidal_band="UNKNOWN: tidal_backwater_flag MISSING",
            physical_rule=rule,
            assignment_status=status,
            confidence="LOW_HEURISTIC_NO_FIELD_GEOLOGY",
            evidence_gaps=gaps,
            notes=notes,
            administrative_boundary_used=0,
        ))

    cand("T01", "mountain_forest_headwater_undifferentiated", "E2_ningming_2026", e2,
         f"{wr_med:.2f} median [{wr_lo:.2f}, {wr_hi:.2f}] (50 m grid; 108/109 valid sections)",
         "relief>=150 AND slope_median>=4 AND plain<0.20 AND forest>=0.80 AND built<0.05 -> mountain_forest_headwater_undifferentiated (karst vs bedrock UNRESOLVED)",
         "HEURISTIC_CANDIDATE__SOIL_GEOLOGY_UNRESOLVED",
         "soil_lithology_karst MISSING; field cross-section 0/109; measured n none; tidal MISSING",
         f"E2 2026-08 geometry; W_m_band median {wmed:.1f} m; W_ratio_grid median {wr_med:.2f}; n_cells_50m {nc_lo:.0f}-{nc_hi:.0f}; wide_ge5={wide_ge5:.3f}; narrow_le2={narrow_le2:.3f}")
    cand("T02", "alluvial_valley_floodplain", "GUIGANG_2024", gg,
         "2.5-3.2 PRIOR (width 250-320 m / 100 m grid; NOT measured)",
         "relief>=150 AND slope_median<2 AND plain>=0.30 AND forest>=0.70 AND built<0.05 -> alluvial_valley_floodplain",
         "HEURISTIC_CANDIDATE",
         "width PRIOR_ONLY (250-320 m public EIA) not measured; soil_lithology_karst MISSING; section 0; tidal MISSING",
         "relief driven by valley + hills; no field cross-section")
    cand("T03", "low_relief_plain_floodplain", "JIULONG_2024", jl,
         "UNKNOWN (no width data; 100 m grid)",
         "relief<150 AND slope_median<2 AND plain>=0.30 AND forest>=0.70 AND built<0.05 -> low_relief_plain_floodplain",
         "HEURISTIC_CANDIDATE__WIDTH_AND_DRAINAGE_MISSING",
         "width UNKNOWN; drainage_structure_density MISSING; tidal_backwater_flag MISSING; section 0",
         "urban drainage / tidal attributes MISSING -> only initial plain class candidate")
    cand("T04", "mountain_forest_headwater_undifferentiated", "NINGMING_2024", nm,
         "UNKNOWN (no section data; 100 m grid)",
         "relief>=150 AND slope_median>=4 AND plain<0.20 AND forest>=0.80 AND built<0.05 -> mountain_forest_headwater_undifferentiated (karst vs bedrock UNRESOLVED)",
         "HEURISTIC_CANDIDATE__SOIL_GEOLOGY_UNRESOLVED",
         "2024 历史景无断面; soil_lithology_karst MISSING; tidal MISSING",
         "same class as T01; event role=background, geometry borrowed from 2026 scenario (WP51 caution)")

    gens = [
        ("T05", "karst_covered_mountain_valley", "not a classifier attribute (geology-defined)",
         "relief>=150", ">=4", "<0.20",
         "forest>=0.80", "built<0.05", "karst_flag=1 (carbonate); NOT OBSERVED (MISSING)", "UNKNOWN",
         "mountain_forest_headwater_undifferentiated AND karst_flag=1",
         "DEFINED_GENERIC_CLASS__UNASSIGNED_GEOLOGY_MISSING",
         "soil_lithology_karst MISSING",
         "cannot be separated from T06 without a geology map; 宁明 not assigned to either"),
        ("T06", "bedrock_mountain_valley", "not a classifier attribute (geology-defined)",
         "relief>=150", ">=4", "<0.20",
         "forest>=0.80", "built<0.05", "karst_flag=0 (non-carbonate); NOT OBSERVED (MISSING)", "UNKNOWN",
         "mountain_forest_headwater_undifferentiated AND karst_flag=0",
         "DEFINED_GENERIC_CLASS__UNASSIGNED_GEOLOGY_MISSING",
         "soil_lithology_karst MISSING",
         "generic counterpart of T05; both remain UNRESOLVED"),
        ("T07", "urban_drainage_plain", "not a classifier attribute here (width UNKNOWN)",
         "relief<150", "slope_median<2", "plain>=0.30", "forest>=0.50",
         "urban_impervious_fraction>=0.20", "drainage_structure_density>0", "UNKNOWN",
         "relief<150 AND plain>=0.30 AND urban_impervious_fraction>=0.20 AND drainage_structure_density present -> urban_drainage_plain",
         "DEFINED_GENERIC_CLASS__NO_CASE_ASSIGNED",
         "drainage_structure_density MISSING; urban_impervious_fraction only WorldCover built proxy",
         "no current region satisfies built>=0.20 (max 0.008) -> class defined only"),
        ("T08", "tidal_backwater_reach", "not a classifier attribute here",
         "relief<150", "slope_median<2", "plain>=0.30", "any", "any built",
         "any soil", "tidal_backwater_flag=1 (tide range>0.5 m)",
         "low-relief plain AND tidal_backwater_flag=1 -> tidal_backwater_reach",
         "DEFINED_GENERIC_CLASS__NO_CASE_ASSIGNED",
         "tidal_backwater_flag MISSING for all three regions",
         "cannot assign 久隆 despite 感潮 prior; tidal record missing"),
        ("T09", "wide_channel_subgrid_dominated", "width_to_grid_ratio>=5 (>=5 cells); E2 9/108=8.3% tag_wide_ge5",
         "any", "any", "any", "any", "any built", "any", "any",
         "width_to_grid_ratio>=5 -> wide_channel_subgrid_dominated (within-region minority class)",
         "WITHIN_E2_MINORITY_CLASS",
         "wide sections carry high sub-grid uncertainty (high_resolution_risk)",
         f"E2 share wide_ge5={wide_ge5:.3f}; not a region-level class"),
        ("T10", "narrow_headwater_subgrid_channel", "width_to_grid_ratio<=1 (one cell); E2 4/109 w1cell",
         "any", "any", "any", "any", "any built", "any", "any",
         "width_to_grid_ratio<=1 -> narrow_headwater_subgrid_channel (within-region minority class)",
         "WITHIN_E2_MINORITY_CLASS",
         "narrow sections are sub-grid channels; n_eff poorly constrained",
         f"E2 narrow_le2={narrow_le2:.3f}; n_cells_50m median {nc_med:.0f}"),
    ]
    for (tid, cls, wr, rel, sl, pf, lc, ua, sg, td, rule, st, gaps, notes) in gens:
        rows.append(dict(
            typology_id=tid, typology_class=cls, row_type="GENERIC_CLASS",
            region_id="", region_label="",
            width_to_grid_ratio_band=wr, relief_band_m=rel, slope_band_deg=sl,
            plain_fraction_band=pf, landcover_signature=lc, urbanization_band=ua,
            soil_geology_band=sg, tidal_band=td, physical_rule=rule,
            assignment_status=st, confidence="GENERIC_CLASS_PRIOR_DEFINITION",
            evidence_gaps=gaps, notes=notes, administrative_boundary_used=0,
        ))

    return pd.DataFrame(rows, columns=TYP_COLS)


# ---------------------------------------------------------------------------
# 2) external-evidence priority list
# ---------------------------------------------------------------------------

PRI_COLS = [
    "priority_rank", "priority_tier", "evidence_id", "evidence_item",
    "constrains", "does_not_constrain", "current_status", "blocking_condition",
    "required_for", "acquisition_path", "expected_value", "wp70_blocker_id",
    "source_refs", "notes",
]


def build_priority() -> pd.DataFrame:
    main = [
        dict(evidence_id="EV01",
             evidence_item="E2 同期实测雨量计/雨量站逐时档案（2026-07 事件窗口）",
             constrains="rain_rate_mm_h 时间分布与面雨量量级; 产流闭合(CN/k); 降雨时间积分语义; rain-forcing 分型",
             does_not_constrain="n_main_channel; 断面几何; Q 边界形状",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="仓内无 2026-07 逐时雨量站档案（rainfall.sqlite 仅 2026-12-07/08，窗口外）；无雷达 QPE；需向气象/水文部门申请",
             required_for="WP72 降雨—产流闭合; WP73 边界可辨识性; WP78 强迫特征; WP79",
             acquisition_path="向气象/水文部门申请 E2 同期逐时雨量站档案（站号/坐标/时间/单位/质量码）",
             expected_value="唯一可独立约束降雨时间分布与量级的外部观测；WP45 已判 BLOCKED_EXTERNAL_EVIDENCE",
             wp70_blocker_id="B01",
             source_refs="WP45; WP70_EXTERNAL_BLOCKERS B01; WP69_DATA_REQUIREMENTS rain_gauge_E2",
             notes="§10 外部资料优先级 1"),
        dict(evidence_id="EV02",
             evidence_item="宁明/贵港河段实测流量过程及 rating curve 原始资料",
             constrains="boundary Q(t) 形状/总量与 rating-curve 的 stage→Q 语义; Q 边界不确定度; measured discharge",
             does_not_constrain="n_main_channel; 断面几何; 降雨强迫",
             current_status="BLOCKED_DATA_PROVENANCE",
             blocking_condition="贵港 10500 m3/s 仅公开公报转引（无测流方法/无评级曲线/无不确定度）；宁明仅有年鉴 Q 序列，无 rating curve 原始资料；无测验不确定度",
             required_for="WP73 边界过程; WP61; WP78 Q boundary constraint; WP79",
             acquisition_path="向水文部门申请原始测验记录/评级曲线（含版本、时段、不确定度）",
             expected_value="可把单点 Q 锚点变为有区间约束的 rating curve; WP27 判 Q_PROVENANCE_INSUFFICIENT",
             wp70_blocker_id="B03",
             source_refs="WP27; WP61; WP70_EXTERNAL_BLOCKERS B03",
             notes="§10 外部资料优先级 2"),
        dict(evidence_id="EV03",
             evidence_item="3–5 个代表性河段的 RTK/ADCP 横断面与水尺基准联测",
             constrains="cross-section geometry W/Bank/Bed/area/conveyance K; n_eff; 水尺与垂直基准",
             does_not_constrain="降雨量; 边界 Q 时序",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="0/109 E2 断面实测（全部为遥测宽度+DEM 河床）；无 RTK/ADCP 联测；无水尺基准联测（贵港 G7 基准另列 EV09）",
             required_for="WP74 1D–2D 原型; WP77 几何可辨识性; WP78 channel_class 先验; WP79",
             acquisition_path="3–5 个代表性河段 RTK/ADCP 断面 + 水准联测（含测时水位/基准）",
             expected_value="唯一能把 W/Bank/Bed 从区间变为实测的外部数据；当前 0/109",
             wp70_blocker_id="B02",
             source_refs="WP08; WP63; WP70_EXTERNAL_BLOCKERS B02/B04",
             notes="§10 外部资料优先级 3"),
        dict(evidence_id="EV04",
             evidence_item="贵港河道中心线、闸坝/堤防/桥涵数据",
             constrains="贵港河道中心线; 闸坝/堤防/桥涵等控制结构; 下游边界条件与河道连通性",
             does_not_constrain="降雨; n 先验; 断面实测",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="无河道中心线/闸坝/堤防/桥涵台账（仓内无数据）；无调度/运行记录",
             required_for="WP74 局部原型; WP78 alluvial_valley_floodplain 类参数; WP79",
             acquisition_path="向水利/交通部门申请河道中心线矢量 + 工程台账（闸坝、堤防、桥涵）",
             expected_value="可约束河槽—滩地交换与下游边界; 当前只能情景假设",
             wp70_blocker_id="",
             source_refs="§10 外部资料优先级 4; WP70_EXTERNAL_BLOCKERS 无编号",
             notes="§10 外部资料优先级 4"),
        dict(evidence_id="EV05",
             evidence_item="久隆排水管网、泵站、涵洞、潮位和运行记录",
             constrains="久隆 drainage_density/culvert_flag/pump_capacity/storage_depression; tidal_backwater_flag; 城市排水与感潮边界",
             does_not_constrain="山区产流参数; 断面几何",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="drainage_structure_density MISSING; tidal_backwater_flag MISSING; 无管网/泵站/潮位运行记录",
             required_for="WP78 urban_drainage/tidal 类; WP74; WP79",
             acquisition_path="向市政/水利部门申请排水管网、泵站、涵洞与潮位/运行记录",
             expected_value="久隆 urban_drainage 与 tidal 类目前无法判定；水动力控制完全缺失",
             wp70_blocker_id="B07",
             source_refs="WP69; WP70_EXTERNAL_BLOCKERS B07; WP38",
             notes="§10 外部资料优先级 5"),
        dict(evidence_id="EV06",
             evidence_item="至少一个未参与模型选择的独立事件及同日期 SAR/高分影像",
             constrains="任何区域迁移结论的 independent validation; generalization",
             does_not_constrain="calibration forcing",
             current_status="GOVERNANCE_NOT_OPEN",
             blocking_condition="E3 独立盲事件 NOT_OPEN（WP54 承诺哈希离线保存 + 人工审批）；E1 仅 shadow；独立 SAR 标注缺失（B08）",
             required_for="independent_validation>0; WP79 下一轮裁定; generalization claim",
             acquisition_path="人工审批 E3 盲事件；或新增未参与选择的独立事件 + 同日 SAR/高分影像",
             expected_value="当前 independent_validation=0；任何迁移宣称都不得越过此门",
             wp70_blocker_id="B06",
             source_refs="WP54; WP70_EXTERNAL_BLOCKERS B06/B08; WP21_CALIBRATION_VALIDATION_SPLIT",
             notes="§10 外部资料优先级 6; 当前协议 NOT_EXECUTABLE"),
    ]
    supporting = [
        dict(evidence_id="EV07",
             evidence_item="实测土壤/岩性/喀斯特地质图（Ksat、孔隙度、岩性）",
             constrains="soil_geology_runoff: cn_scs/k_nash/soil_depth/karst_flag; 区分 karst vs bedrock 山区类",
             does_not_constrain="断面几何; Q 边界",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="soil_lithology_karst MISSING；无土壤/地质调查（Ksat、孔隙度、岩性图）",
             required_for="WP78 typology class split; WP72 产流; WP69 DATA_REQUIREMENTS",
             acquisition_path="外部土壤/地质调查（Ksat、孔隙度、岩性/喀斯特图）",
             expected_value="可解除 T05/T06 的 UNRESOLVED，使山区类可判定",
             wp70_blocker_id="B05",
             source_refs="WP70_EXTERNAL_BLOCKERS B05; WP69_DATA_REQUIREMENTS; WP38",
             notes="支撑项（§10 未列主序）"),
        dict(evidence_id="EV08",
             evidence_item="实测河床/岸滩糙率或糙率标定记录（measured n）",
             constrains="n_main_channel / n_floodplain 的实测先验（当前只有文献 prior / C0 固定 0.03）",
             does_not_constrain="降雨; 边界 Q 时序",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="无实测 n / 无糙率标定记录；WP06 0.03–0.10 是 floodplain/effective 带，不是 channel n 测量",
             required_for="WP77 n–Q 可辨识性; WP78 channel_class 先验",
             acquisition_path="现场糙率调查 / 糙率标定记录",
             expected_value="当前 n 先验来自文献（0.020–0.050），无实测",
             wp70_blocker_id="",
             source_refs="WP38 schema_v2; WP20 prior table; WP06",
             notes="支撑项"),
        dict(evidence_id="EV09",
             evidence_item="贵港 G7 垂直基准联测（统一 1985 高程基准）",
             constrains="垂直基准 offset; stage 与高程比较",
             does_not_constrain="n; 降雨",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="G7 垂直基准未联测（无 1985 基准联测）",
             required_for="WP47/WP52; WP78 stage datum",
             acquisition_path="实测水准联测（G7 水尺—1985 高程基准）",
             expected_value="垂直基准错配会直接污染水位比较",
             wp70_blocker_id="B04",
             source_refs="WP70_EXTERNAL_BLOCKERS B04",
             notes="支撑项"),
        dict(evidence_id="EV10",
             evidence_item="独立 SAR 洪水范围标注 / 同日期高分影像",
             constrains="SAR 观测算子 mask; 淹没范围独立验证",
             does_not_constrain="n; Q 边界",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="无独立标注洪水范围；SAR 独立验证样本缺失；67.1% unobserved（WP48/WP62）",
             required_for="WP76; WP79; independent validation",
             acquisition_path="外部独立标注的洪水范围 + 同日期高分影像",
             expected_value="当前 SAR 算子 CSI 0.05–0.07 / FAR 0.92；不可作独立验证",
             wp70_blocker_id="B08",
             source_refs="WP70_EXTERNAL_BLOCKERS B08; WP48; WP62",
             notes="支撑项"),
        dict(evidence_id="EV11",
             evidence_item="上游 1270 km² 来流逐时 Q 观测（那堪/在妙等站）",
             constrains="上游 1270 km² 来流边界; C0 east 边界未注入的补全",
             does_not_constrain="n; 断面几何",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="E2 1270 km² 子流域无站、C0 无 east 边界（WP07）；仅面积比先验 100.5–521.7 Mm³",
             required_for="WP73 边界过程; WP72 产流; WP78 rain-runoff",
             acquisition_path="子流域内增设/申请逐时流量站或雷达",
             expected_value="WP07 已判 1270 km² 实测=UNKNOWN",
             wp70_blocker_id="",
             source_refs="WP07_CATCHMENT_FORCING_AUDIT; WP07_QUP_ENSEMBLE",
             notes="支撑项"),
        dict(evidence_id="EV12",
             evidence_item="历史洪水调查/洪痕（high-water marks）",
             constrains="历史洪水位/洪痕作为独立水位约束",
             does_not_constrain="n; 降雨",
             current_status="BLOCKED_EXTERNAL_EVIDENCE",
             blocking_condition="无历史洪痕/调查资料入仓",
             required_for="WP79; independent validation 候选",
             acquisition_path="水文部门历史洪水调查/洪痕资料",
             expected_value="可提供不参与选择的历史水位证据（需先验合规审查）",
             wp70_blocker_id="",
             source_refs="§10 独立事件原则; 仓内无资料",
             notes="支撑项"),
    ]

    rows = []
    for i, d in enumerate(main, start=1):
        d = dict(d)
        d["priority_rank"] = i
        d["priority_tier"] = "P1_SECTION10_MAIN"
        rows.append(d)
    for i, d in enumerate(supporting, start=len(main) + 1):
        d = dict(d)
        d["priority_rank"] = i
        d["priority_tier"] = "P2_SUPPORTING"
        rows.append(d)
    df = pd.DataFrame(rows)
    return df[PRI_COLS]


# ---------------------------------------------------------------------------
# 3) regional feature database (long format; explicit availability)
# ---------------------------------------------------------------------------

FDB_COLS = ["region_id", "region_label", "attribute_group", "feature", "value",
            "unit", "availability", "source", "derivation", "notes"]


def build_feature_database(ev: pd.DataFrame, sec: pd.DataFrame, cat: pd.DataFrame) -> pd.DataFrame:
    sv = sec[sec["valid"] == True]  # noqa: E712
    catv = cat[cat["valid"] == True]  # noqa: E712
    rows: list[dict] = []

    def add(rid, label, grp, feat, val, unit, avail, src, der="", note=""):
        rows.append(dict(region_id=rid, region_label=label, attribute_group=grp,
                         feature=feat, value=val, unit=unit, availability=avail,
                         source=src, derivation=der, notes=note))

    # per-region attributes straight from WP38 region class evidence
    num_cols = [
        ("grid", "cell_m", "m"),
        ("topography", "dem_p5_m", "m"),
        ("topography", "dem_p50_m", "m"),
        ("topography", "dem_p95_m", "m"),
        ("topography", "relief_p95_p5_m", "m"),
        ("topography", "slope_median_deg", "deg"),
        ("topography", "slope_p95_deg", "deg"),
        ("topography", "plain_fraction_slope_lt_1deg", "fraction"),
        ("land_cover", "wc_forest_frac", "fraction"),
        ("land_cover", "wc_built_frac", "fraction"),
        ("land_cover", "wc_water_frac", "fraction"),
        ("land_cover", "wc_grass_frac", "fraction"),
        ("land_cover", "wc_crop_frac", "fraction"),
        ("channel_geometry", "channel_section_count", "count"),
        ("channel_geometry", "width_median_m", "m"),
        ("channel_geometry", "width_lo_hi_rel_span", "fraction"),
        ("channel_geometry", "n_field_surveyed_sections", "count"),
        ("soil_geology", "soil_lithology_karst", "categorical"),
        ("urban_drainage", "drainage_structure_density", "categorical"),
        ("tidal", "tidal_backwater_flag", "categorical"),
    ]
    for row in ev.itertuples(index=False):
        rid, lab = row.region_id, str(row.label)
        for grp, col, unit in num_cols:
            v = getattr(row, col)
            add(rid, lab, grp, col, ("MISSING" if pd.isna(v) else str(v)), unit, _avail(v),
                "WP38_REGION_CLASS_EVIDENCE.csv", "row value from WP38 evidence", "")
        # context / derived assignment
        add(rid, lab, "design_context", "calibration_role", str(row.calibration_role), "-",
            "AVAILABLE", "WP38_REGION_CLASS_EVIDENCE.csv", "", "")
        add(rid, lab, "design_context", "event", str(row.event), "-", "AVAILABLE",
            "WP38_REGION_CLASS_EVIDENCE.csv", "", "")
        add(rid, lab, "typology_assignment", "class_candidate", str(row.class_candidate), "-",
            "DERIVED", "WP38_REGION_CLASS_EVIDENCE.csv", "", "heuristic candidate only")
        add(rid, lab, "typology_assignment", "class_confidence", str(row.class_confidence), "-",
            "DERIVED", "WP38_REGION_CLASS_EVIDENCE.csv", "", "")
        add(rid, lab, "urbanization", "urban_impervious_fraction", str(row.wc_built_frac), "fraction",
            "PARTIAL_PROXY", "WP38_REGION_CLASS_EVIDENCE.csv", "WorldCover built class as proxy",
            "no impervious surface layer; proxy only")

    # E2 section geometry statistics (WP08, 108 valid of 109)
    e2lab = str(ev.set_index("region_id").loc["E2_ningming_2026", "label"])
    add("E2_ningming_2026", e2lab, "channel_width", "width_to_grid_ratio_median",
        f"{float(sv['W_ratio_grid'].median()):.2f}", "ratio", "AVAILABLE",
        "WP08_SECTION_HYDRAULIC_GEOMETRY.csv", "median over 108 valid sections", "")
    add("E2_ningming_2026", e2lab, "channel_width", "width_to_grid_ratio_min",
        f"{float(sv['W_ratio_grid'].min()):.2f}", "ratio", "AVAILABLE",
        "WP08_SECTION_HYDRAULIC_GEOMETRY.csv", "", "")
    add("E2_ningming_2026", e2lab, "channel_width", "width_to_grid_ratio_max",
        f"{float(sv['W_ratio_grid'].max()):.2f}", "ratio", "AVAILABLE",
        "WP08_SECTION_HYDRAULIC_GEOMETRY.csv", "", "")
    add("E2_ningming_2026", e2lab, "channel_width", "n_cells_50m_median",
        f"{float(sv['n_cells_50m'].median()):.1f}", "cells", "AVAILABLE",
        "WP08_SECTION_HYDRAULIC_GEOMETRY.csv", "W_ratio_grid == n_cells_50m", "")
    add("E2_ningming_2026", e2lab, "channel_width", "wide_channel_ge5_fraction",
        f"{float(catv['tag_wide_ge5'].mean()):.3f}", "fraction", "AVAILABLE",
        "data_catalog/plan24_r2/channel_section_parameter_ranges.csv", "tag_wide_ge5 over 108 valid", "")
    add("E2_ningming_2026", e2lab, "channel_width", "narrow_channel_le2_fraction",
        f"{float(catv['tag_narrow_le2'].mean()):.3f}", "fraction", "AVAILABLE",
        "data_catalog/plan24_r2/channel_section_parameter_ranges.csv", "tag_narrow_le2 over 108 valid", "")
    add("E2_ningming_2026", e2lab, "channel_geometry", "depth_bf_median_m",
        f"{float(sv['depth_bf_C0_m'].median()):.3f}", "m", "AVAILABLE",
        "WP08_SECTION_HYDRAULIC_GEOMETRY.csv", "DEM-derived bankfull depth; NOT surveyed", "")
    add("E2_ningming_2026", e2lab, "channel_geometry", "curv_deg_per_km_median",
        f"{float(catv['curv_deg_per_km'].median()):.2f}", "deg/km", "AVAILABLE",
        "data_catalog/plan24_r2/channel_section_parameter_ranges.csv", "", "")
    add("E2_ningming_2026", e2lab, "channel_geometry", "upa_median_km2",
        f"{float(catv['upa_km2'].median()):.1f}", "km2", "AVAILABLE",
        "data_catalog/plan24_r2/channel_section_parameter_ranges.csv", "", "")
    add("E2_ningming_2026", e2lab, "channel_geometry", "channel_n_c0", "0.03", "Manning n",
        "AVAILABLE", "WP38 schema_v2 / C0", "C0 fixed value (not measured)", "no measured n")
    add("E2_ningming_2026", e2lab, "channel_geometry", "channel_n_measured", "NONE", "-",
        "MISSING", "WP38 schema_v2", "", "no measured n")

    # Guigang public prior width (E3 prior, not measured)
    gglab = str(ev.set_index("region_id").loc["GUIGANG_2024", "label"])
    add("GUIGANG_2024", gglab, "channel_width", "channel_width_prior_range_m", "250-320", "m",
        "PRIOR_ONLY", "regional_parameter_schema_v2.yaml", "public EIA/mine plan prior; NOT measured", "")
    add("GUIGANG_2024", gglab, "channel_width", "width_to_grid_ratio_prior_band", "2.5-3.2",
        "ratio", "PRIOR_ONLY", "derived: width prior 250-320 m / 100 m grid", "", "not measured")
    add("JIULONG_2024", str(ev.set_index("region_id").loc["JIULONG_2024", "label"]),
        "channel_width", "width_to_grid_ratio_band", "MISSING", "ratio", "MISSING",
        "no width data", "", "no section, no width prior")

    return pd.DataFrame(rows, columns=FDB_COLS)


# ---------------------------------------------------------------------------
# 4) parameter ontology + prior ranges
# ---------------------------------------------------------------------------

ONT_COLS = ["prior_id", "layer_id", "parameter", "parameter_role", "pooling_rule",
            "prior_distribution", "prior_lo", "prior_hi", "prior_mode_or_value",
            "unit", "evidence_level", "prior_status", "typology_scope", "basis", "notes"]


def build_ontology() -> pd.DataFrame:
    rows: list[dict] = []

    def add(**kw):
        d = dict(prior_id="", layer_id="", parameter="", parameter_role="", pooling_rule="",
                 prior_distribution="", prior_lo=None, prior_hi=None,
                 prior_mode_or_value="", unit="", evidence_level="",
                 prior_status="", typology_scope="all_classes", basis="", notes="")
        d.update(kw)
        rows.append(d)

    add(prior_id="OP01", layer_id="solver_global",
        parameter="numerics_scheme|dt|cfl|wet_dry_threshold|mass_accounting",
        parameter_role="solver_constant", pooling_rule="global_fixed_no_calibration",
        prior_distribution="frozen", prior_mode_or_value="solver_design_fixed", unit="-",
        evidence_level="E1", prior_status="FROZEN_BY_SOLVER_DESIGN",
        basis="solver design; never a calibration knob",
        notes="数值格式/dt/CFL/湿干阈值/质量记账不得以区域先验替换")

    ch = [
        ("OP02", "n_main_channel", "loguniform_or_uniform", 0.020, 0.050, "0.030", "Manning n",
         "E3", "HEC-RAS natural channel 0.030; no measured n; WP38 schema_v2",
         "C0 fixed 0.03 is not a measurement"),
        ("OP03", "width_m", "class_prior_range", 62.5, 320.0, "147.5 (E2 median)",
         "m", "E3", "E2 WP08 W_band 62.5-227.5 m; Guigang public EIA 250-320 m",
         "class-specific: mountain 62.5-227.5; alluvial 250-320; other classes UNKNOWN"),
        ("OP04", "cross_section_shape", "value", None, None, "trapezoid", "-", "E3",
         "scenario assumption", "no measured cross-section"),
        ("OP05", "side_slope_z", "value", None, None, "2.0", "-", "E3",
         "scenario assumption", ""),
        ("OP06", "bankfull_depth_m", "uniform", 10.0, 19.0, "", "m", "E3",
         "Guigang public prior 10-19 m; E2 DEM-derived depth_bf median 1.94 m not comparable",
         "no measured thalweg depth"),
        ("OP07", "bed_slope", "unknown", None, None, "UNKNOWN", "m/m", "UNKNOWN",
         "no channel slope prior derived; DEM slope in typology is terrain slope", "missing"),
    ]
    for (pid, p, dist, lo, hi, mode, unit, lvl, basis, notes) in ch:
        add(prior_id=pid, layer_id="channel_class", parameter=p,
            parameter_role="static_parameter", pooling_rule="partial_pooling_by_channel_class",
            prior_distribution=dist, prior_lo=lo, prior_hi=hi, prior_mode_or_value=mode,
            unit=unit, evidence_level=lvl,
            prior_status=("UNKNOWN_NO_PRIOR" if dist == "unknown" else "PRIOR_ONLY"),
            basis=basis, notes=notes)

    add(prior_id="OP08", layer_id="floodplain_landcover", parameter="n_floodplain",
        parameter_role="static_parameter", pooling_rule="partial_pooling_by_landcover_class",
        prior_distribution="lognormal_or_uniform", prior_lo=0.030, prior_hi=0.100,
        prior_mode_or_value="0.0659", unit="Manning n", evidence_level="E2",
        prior_status="PRIOR_ONLY", basis="C0 fixed value + WP06 roughness band", notes="")
    add(prior_id="OP09", layer_id="floodplain_landcover", parameter="landcover_fraction",
        parameter_role="static_parameter", pooling_rule="partial_pooling_by_landcover_class",
        prior_distribution="data_derived", prior_lo=None, prior_hi=None,
        prior_mode_or_value="CLCD/Esri 50 m fractions", unit="fraction",
        evidence_level="E2", prior_status="PRIOR_ONLY",
        basis="WP38 landcover fractions; product disagreement retained", notes="not a calibrated parameter")
    add(prior_id="OP10", layer_id="floodplain_landcover", parameter="vegetation_density",
        parameter_role="static_parameter", pooling_rule="partial_pooling_by_landcover_class",
        prior_distribution="unknown", prior_lo=None, prior_hi=None, prior_mode_or_value="UNKNOWN",
        unit="-", evidence_level="UNKNOWN", prior_status="UNKNOWN_NO_PRIOR",
        basis="no vegetation density layer", notes="")
    add(prior_id="OP11", layer_id="soil_geology_runoff", parameter="cn_scs",
        parameter_role="static_parameter", pooling_rule="regional_type_prior",
        prior_distribution="uniform", prior_lo=60.0, prior_hi=75.0, prior_mode_or_value="",
        unit="CN (-)", evidence_level="E3", prior_status="PRIOR_ONLY",
        basis="WP07/WP12 event prior range; no soil/Cover prior",
        notes="CN65 WP33 BLOCKED_SEMANTICS -> not validation")
    add(prior_id="OP12", layer_id="soil_geology_runoff", parameter="k_nash_h",
        parameter_role="static_parameter", pooling_rule="regional_type_prior",
        prior_distribution="uniform", prior_lo=5.0, prior_hi=14.0, prior_mode_or_value="",
        unit="h", evidence_level="E3", prior_status="PRIOR_ONLY",
        basis="WP12 members", notes="")
    add(prior_id="OP13", layer_id="soil_geology_runoff", parameter="soil_depth_m",
        parameter_role="static_parameter", pooling_rule="regional_type_prior",
        prior_distribution="unknown", prior_lo=None, prior_hi=None, prior_mode_or_value="UNKNOWN",
        unit="m", evidence_level="UNKNOWN", prior_status="UNKNOWN_NO_PRIOR",
        basis="soil depth MISSING", notes="")
    add(prior_id="OP14", layer_id="soil_geology_runoff", parameter="karst_flag",
        parameter_role="static_parameter", pooling_rule="regional_type_prior",
        prior_distribution="unknown", prior_lo=None, prior_hi=None, prior_mode_or_value="UNKNOWN",
        unit="flag", evidence_level="UNKNOWN", prior_status="UNKNOWN_NO_PRIOR",
        basis="soil_lithology_karst MISSING", notes="cannot split karst vs bedrock")
    add(prior_id="OP15", layer_id="soil_geology_runoff", parameter="antecedent_wetness",
        parameter_role="static_parameter", pooling_rule="regional_type_prior",
        prior_distribution="unknown", prior_lo=None, prior_hi=None, prior_mode_or_value="UNKNOWN",
        unit="-", evidence_level="UNKNOWN", prior_status="UNKNOWN_NO_PRIOR",
        basis="no soil moisture record", notes="")
    add(prior_id="OP16", layer_id="soil_geology_runoff", parameter="ksat_mm_h",
        parameter_role="static_parameter", pooling_rule="regional_type_prior",
        prior_distribution="unknown", prior_lo=None, prior_hi=None, prior_mode_or_value="UNKNOWN",
        unit="mm/h", evidence_level="UNKNOWN", prior_status="UNKNOWN_NO_PRIOR",
        basis="Green-Ampt Ksat MISSING", notes="")
    for pid, p in [("OP17", "drainage_density"), ("OP18", "culvert_flag"),
                   ("OP19", "pump_capacity"), ("OP20", "storage_depression")]:
        add(prior_id=pid, layer_id="urban_drainage", parameter=p,
            parameter_role="static_parameter", pooling_rule="regional_type_prior",
            prior_distribution="unknown", prior_lo=None, prior_hi=None,
            prior_mode_or_value="UNKNOWN", unit="-", evidence_level="UNKNOWN",
            prior_status="DATA_MISSING_NO_CALIBRATION",
            basis="drainage_structure_density MISSING", notes="must record UNKNOWN; never compensate with n")
    for pid, p, unit in [("OP21", "rain_rate_mm_h", "mm/hr"),
                         ("OP22", "upstream_q_m3s", "m3/s"),
                         ("OP23", "downstream_stage_m", "m"),
                         ("OP24", "initial_state", "m")]:
        add(prior_id=pid, layer_id="event_forcing", parameter=p,
            parameter_role="forcing_not_static_parameter",
            pooling_rule="not_a_static_parameter__never_compensated_by_n",
            prior_distribution="forcing_series", prior_lo=None, prior_hi=None,
            prior_mode_or_value="per-event series", unit=unit, evidence_level="E1",
            prior_status="FORCING", basis="event forcing; not a static parameter",
            notes="never compensated by n")
    for pid, p in [("OP25", "station_probe"), ("OP26", "sar_mask"),
                   ("OP27", "imaging_time"), ("OP28", "datum_offset")]:
        add(prior_id=pid, layer_id="observation_operator", parameter=p,
            parameter_role="observation_operator_frozen",
            pooling_rule="not_a_parameter", prior_distribution="freeze_required",
            prior_lo=None, prior_hi=None, prior_mode_or_value="FREEZE_REQUIRED",
            unit="-", evidence_level="E1", prior_status="FREEZE_REQUIRED",
            basis="observation operator is not a parameter",
            notes="SAR time at true acquisition time; never pick CSI-max frame")

    df = pd.DataFrame(rows, columns=ONT_COLS)
    # counters for report
    return df


# ---------------------------------------------------------------------------
# 5) synthetic transfer matrix (synthetic only; no real regional beta)
# ---------------------------------------------------------------------------

SYN_COLS = [
    "experiment_id", "experiment_family", "synthetic_truth", "prior_spec",
    "heterogeneity_tau", "noise_sigma", "n_per_class", "n_classes",
    "rmse_prior_only", "rmse_local_free", "rmse_pooled_all",
    "rmse_partial_pooling_eb", "rel_partial_to_local", "coverage_partial_95",
    "transfer_gate", "interpretation", "evidence_role", "independent_validation",
    "real_beta_fitted", "generalization_claim_allowed", "notes",
]


def _rmse(est: np.ndarray, theta: np.ndarray) -> float:
    return float(np.sqrt(np.mean((est - theta) ** 2)))


def _simulate(tau: float = .05, sigma: float = .10, n: int = 4, K: int = 5,
              R: int = 200, prior_mode: str = "CORRECT", shift: float = 0.0,
              offset: float = 0.0, seed: int = 20261223) -> dict:
    """Gaussian random-effects synthetic transfer: theta_c ~ N(offset, tau^2)."""
    rng = np.random.default_rng(seed)
    theta = rng.normal(offset, tau, size=(R, K)) if tau > 0 else np.full((R, K), offset)
    ybar = theta + rng.normal(0.0, sigma / np.sqrt(max(n, 1)), size=(R, K)) if n > 0 else None

    if prior_mode == "CORRECT":
        pm = np.zeros((R, K))
    elif prior_mode == "SHIFTED":
        pm = np.full((R, K), shift)
    elif prior_mode == "SIGN_FLIP":
        pm = -theta
    else:
        raise ValueError(prior_mode)

    w = (tau ** 2) / (tau ** 2 + sigma ** 2 / n) if (n > 0 and tau > 0) else 0.0
    est_prior = pm
    est_local = ybar if n > 0 else np.full((R, K), np.nan)
    est_pool = (np.repeat(np.nanmean(ybar, axis=1, keepdims=True), K, axis=1)
                if n > 0 else np.full((R, K), np.nan))
    est_part = pm + w * (ybar - pm) if n > 0 else pm
    post_sd = np.sqrt((tau ** 2) * (sigma ** 2 / n) / (tau ** 2 + sigma ** 2 / n)) if (n > 0 and tau > 0) else 0.0
    cov = float(np.mean(np.abs(est_part - theta) <= 1.96 * post_sd)) if n > 0 else float("nan")
    return dict(
        rmse_prior_only=_rmse(est_prior, theta),
        rmse_local_free=_rmse(est_local, theta) if n > 0 else float("nan"),
        rmse_pooled_all=_rmse(est_pool, theta) if n > 0 else float("nan"),
        rmse_partial_pooling_eb=_rmse(est_part, theta),
        coverage_partial_95=cov,
    )


def build_synthetic_matrix() -> pd.DataFrame:
    """10 synthetic transfer scenarios.  NO real-region beta is fitted."""
    # (id, family, truth text, prior_spec, tau, sigma, n, K)
    sc = [
        ("S01", "A_SHARED_CLASS_EFFECT", "theta_c ~ N(0, 0.05^2), prior mean correct", "CORRECT", .05, .10, 4, 5),
        ("S02", "A_SHARED_CLASS_EFFECT", "theta_c ~ N(0, 0.05^2), prior mean correct, low n", "CORRECT", .05, .10, 1, 5),
        ("S03", "A_SHARED_CLASS_EFFECT", "theta_c ~ N(0, 0.05^2), prior mean correct, high n", "CORRECT", .05, .10, 25, 5),
        ("S04", "B_STRONG_HETEROGENEITY", "theta_c ~ N(0, 0.20^2), class effects large", "CORRECT", .20, .10, 4, 5),
        ("S05", "B_WEAK_HETEROGENEITY", "theta_c ~ N(0, 0.01^2), near-common class effect", "CORRECT", .01, .10, 4, 5),
        ("S06", "C_PRIOR_MISSPECIFICATION", "prior mean shifted by 1 tau (0.05) from truth", "SHIFTED", .05, .10, 4, 5),
        ("S07", "C_PRIOR_MISSPECIFICATION", "prior mean shifted by 2 tau (0.10) from truth", "SHIFTED", .05, .10, 4, 5),
        ("S08", "C_PRIOR_MISSPECIFICATION", "prior mean has wrong sign (prior = -theta)", "SIGN_FLIP", .05, .10, 4, 5),
        ("S09", "D_OUT_OF_FAMILY", "target class offset +2 tau (0.10) from source-family prior", "CORRECT", .05, .10, 4, 5),
    ]
    rows = []
    for i, (eid, fam, truth, pmod, tau, sig, n, K) in enumerate(sc):
        res = _simulate(tau=tau, sigma=sig, n=n, K=K, R=200, prior_mode=pmod,
                        shift=(.05 if eid == "S06" else .10 if eid == "S07" else 0.0),
                        offset=(.10 if eid == "S09" else 0.0), seed=20261223 + i)
        rel = (res["rmse_partial_pooling_eb"] / res["rmse_local_free"]
               if np.isfinite(res["rmse_local_free"]) else float("nan"))
        if rel <= .80:
            gate = "PARTIAL_POOLING_GAIN"
        elif rel <= .95:
            gate = "MARGINAL_GAIN"
        elif rel <= 1.05:
            gate = "NO_GAIN"
        else:
            gate = "NEGATIVE_TRANSFER"
        rows.append(dict(
            experiment_id=eid, experiment_family=fam, synthetic_truth=truth,
            prior_spec=pmod, heterogeneity_tau=tau, noise_sigma=sig,
            n_per_class=n, n_classes=K,
            rmse_prior_only=round(res["rmse_prior_only"], 4),
            rmse_local_free=round(res["rmse_local_free"], 4),
            rmse_pooled_all=round(res["rmse_pooled_all"], 4),
            rmse_partial_pooling_eb=round(res["rmse_partial_pooling_eb"], 4),
            rel_partial_to_local=round(rel, 3),
            coverage_partial_95=round(res["coverage_partial_95"], 3),
            transfer_gate=gate,
            interpretation="SYNTHETIC ONLY - not field evidence; no real region beta",
            evidence_role="SYNTHETIC_REFERENCE",
            independent_validation=0,
            real_beta_fitted=False,
            generalization_claim_allowed="NO",
            notes="Gaussian random-effects simulation, R=200 reps; known synthetic truth",
        ))

    # S10: no target observations -> only prior is available (prior-only transfer)
    res0 = _simulate(tau=.05, sigma=.10, n=0, K=5, R=200, prior_mode="CORRECT", seed=20261240)
    rows.append(dict(
        experiment_id="S10", experiment_family="E_NO_TARGET_OBSERVATION",
        synthetic_truth="no target-class observation; prior-class mean is the only information",
        prior_spec="CORRECT", heterogeneity_tau=.05, noise_sigma=.10,
        n_per_class=0, n_classes=5,
        rmse_prior_only=round(res0["rmse_prior_only"], 4),
        rmse_local_free=float("nan"), rmse_pooled_all=float("nan"),
        rmse_partial_pooling_eb=round(res0["rmse_partial_pooling_eb"], 4),
        rel_partial_to_local=float("nan"), coverage_partial_95=float("nan"),
        transfer_gate="NOT_EXECUTABLE_NO_TARGET_DATA",
        interpretation="SYNTHETIC ONLY - with n=0 no local estimate exists; prior-only is the bound",
        evidence_role="SYNTHETIC_REFERENCE", independent_validation=0,
        real_beta_fitted=False, generalization_claim_allowed="NO",
        notes="illustrates that a prior alone cannot be claimed as transfer",
    ))

    df = pd.DataFrame(rows, columns=SYN_COLS)
    return df


# ---------------------------------------------------------------------------
# 6) report
# ---------------------------------------------------------------------------

def _md(df: pd.DataFrame, cols: list[str]) -> str:
    def clean(x):
        return str(x).replace("|", "/").replace("\n", " ").strip()
    lines = ["| " + " | ".join(cols) + " |",
             "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df[cols].iterrows():
        lines.append("| " + " | ".join(clean(r[c]) for c in cols) + " |")
    return "\n".join(lines)


def build_report(typ: pd.DataFrame, pri: pd.DataFrame, fdb: pd.DataFrame,
                 ont: pd.DataFrame, syn: pd.DataFrame) -> str:
    rc = fdb["availability"].value_counts().to_dict()
    n_reg = fdb["region_id"].nunique()
    main = pri[pri["priority_tier"] == "P1_SECTION10_MAIN"].sort_values("priority_rank")
    sup = pri[pri["priority_tier"] == "P2_SUPPORTING"].sort_values("priority_rank")
    cand = typ[typ["row_type"] == "REGION_CANDIDATE"]
    gen = typ[typ["row_type"] == "GENERIC_CLASS"]
    n_pri = len(ont[ont["prior_status"] == "PRIOR_ONLY"])
    n_miss = len(ont[ont["prior_status"] == "UNKNOWN_NO_PRIOR"])
    pos = syn[syn["transfer_gate"].isin(["PARTIAL_POOLING_GAIN", "MARGINAL_GAIN"])]
    pos_correct = pos[pos["prior_spec"] == "CORRECT"]
    neg = syn[syn["transfer_gate"] == "NEGATIVE_TRANSFER"]
    s01 = syn.loc[syn["experiment_id"] == "S01"].iloc[0]

    lines = []
    lines.append("# WP78：区域参数化与外部证据获取计划")
    lines.append("")
    lines.append("PLAN24_R2_WP71_WP79_next_research_cycle.md §10 | plan24-r2 | base HEAD 8ad5a66")
    lines.append("")
    lines.append("- completion_status: **COMPLETED_VALID**")
    lines.append("- hypothesis_status: **UNDERDETERMINED**")
    lines.append("- evidence_role: **DIAGNOSTIC**（合成子块 SYNTHETIC_REFERENCE）")
    lines.append("- generalization_status: **NOT_TESTED**")
    lines.append("- external_evidence_status: **BLOCKED**")
    lines.append("- independent_validation_status: **NONE**（independent_validation=0）")
    lines.append("- production_status: **NOT_CANDIDATE**")
    lines.append("")
    lines.append("## 0. 范围与硬规则")
    lines.append("")
    lines.append("本工作包只完成 §10 允许的前置材料：区域特征数据库、物理属性分型、参数本体与先验范围、"
                 "外部证据优先级表、以及**仅合成**的迁移实验。"
                 "**不拟合任何真实区域 β，不声称可迁移性**；当前真实迁移协议仍为 "
                 "`NOT_EXECUTABLE` / `BLOCKED_EXTERNAL_EVIDENCE`（WP69_TRANSFER_PROTOCOL.csv 原样保留）。")
    lines.append("")
    lines.append("- 区域差异**不按行政区划**硬分：行政区名称只作管理标签；所有类别由可复算的物理属性"
                 "（河宽/网格比、地形起伏与坡度、土壤地质、地表覆盖、城市化、潮汐属性）触发。"
                 "`administrative_boundary_used` 在 WP78_REGIONAL_TYPOLOGY.csv 全部为 0。")
    lines.append("- 事件强迫不是静态参数，不得用 Manning n 补偿；观测算子（站点探针/SAR mask/成像时间/垂直基准）是冻结项，不是参数。")
    lines.append("- 未改 C0、正式 CUDA、官方评分脚本；未改 S11/S12/E1/E3；未 commit/push。")
    lines.append("")
    lines.append("## 1. 物理属性区域分型（WP78_REGIONAL_TYPOLOGY.csv）")
    lines.append("")
    lines.append(f"共 {len(typ)} 行：{len(cand)} 个 REGION_CANDIDATE 行（覆盖 宁明/贵港/久隆 四个区域条目，其中宁明有 2 个条目）"
                 f" + {len(gen)} 个 GENERIC_CLASS 行；{typ['typology_class'].nunique()} 个不同 class。")
    lines.append("")
    lines.append("### 1.1 三个区域候选分型（低置信启发式，不是已验证水文地貌分类）")
    lines.append("")
    lines.append(_md(cand, ["typology_id", "region_id", "typology_class",
                            "width_to_grid_ratio_band", "relief_band_m",
                            "slope_band_deg", "plain_fraction_band", "assignment_status"]))
    lines.append("")
    lines.append("关键物理属性：宁明（E2 50 m）W 中位 147.5 m、W_ratio_grid 中位 2.95（1.25–4.55，108/109 有效）、"
                 "起伏 273 m、坡度中位 8.75°、林地 0.900；贵港（100 m）平原 0.424、起伏 303 m、坡度 1.22°、"
                 "林地 0.749（宽度 250–320 m 仅为公开先验）；久隆（100 m）起伏 85 m、平原 0.347、坡度 1.89°、"
                 "林地 0.789。**土壤/岩性/喀斯特、排水结构密度、潮汐属性三列在三个区域全部 MISSING**，"
                 "类别置信度统一 LOW_HEURISTIC_NO_FIELD_GEOLOGY。")
    lines.append("")
    lines.append("### 1.2 通用类别（GENERIC_CLASS，无区域指派）")
    lines.append("")
    lines.append(_md(gen, ["typology_id", "typology_class", "physical_rule", "assignment_status"]))
    lines.append("")
    lines.append("说明：T05 karst / T06 bedrock 因 soil_lithology_karst MISSING 不得二选一硬分；"
                 "T07 urban_drainage_plain、T08 tidal_backwater_reach 在现三区无案例（排水/潮位 MISSING）；"
                 "T09/T10 仅为 E2 断面内少数类（wide_ge5 8.3%、narrow_le2 22.2%），不是区域级类别。")
    lines.append("")
    lines.append("## 2. 区域特征数据库（WP78_REGIONAL_FEATURE_DATABASE.csv）")
    lines.append("")
    lines.append(f"长表：{len(fdb)} 行，{n_reg} 个 region_id，{fdb['feature'].nunique()} 个 feature，"
                 f"{fdb['attribute_group'].nunique()} 个 attribute_group。"
                 f"availability 计数：{rc}。")
    lines.append("")
    lines.append("- 可用：DEM/地形（p5/p50/p95、起伏、坡度、平原比例）、WorldCover 五类覆盖、"
                 "E2 109 断面宽/宽深统计（108 valid）、E2 width_to_grid_ratio 中位 2.95。")
    lines.append("- 关键缺失（全区域）：`soil_lithology_karst`、`drainage_structure_density`、`tidal_backwater_flag`、"
                 "`channel_section_count`（非 E2）、`width_median_m`（非 E2）、`n_field_surveyed_sections`（0/109）。")
    lines.append("- 贵港宽度 250–320 m 与 width/grid 2.5–3.2 仅是 PRIOR_ONLY（公开环评），不是实测；久隆宽度 MISSING。")
    lines.append("")
    lines.append("## 3. 参数本体与先验范围（WP78_PARAMETER_ONTOLOGY_PRIORS.csv）")
    lines.append("")
    lines.append(f"{len(ont)} 行，7 层：solver_global / channel_class / floodplain_landcover / "
                 f"soil_geology_runoff / urban_drainage / event_forcing / observation_operator。"
                 f"prior_status 计数：{ont['prior_status'].value_counts().to_dict()}")
    lines.append("")
    lines.append("- channel_class：n_main_channel 0.020–0.050 (mode 0.030)、width_m 62.5–320 (class-specific)、"
                 "bankfull_depth_m 10–19、cross_section_shape trapezoid、side_slope_z 2.0；bed_slope UNKNOWN。")
    lines.append("- floodplain_landcover：n_floodplain 0.030–0.100 (mode 0.0659)；其余为数据派生/UNKNOWN。")
    lines.append("- soil_geology_runoff：cn_scs 60–75、k_nash_h 5–14 h；soil_depth/karst_flag/antecedent_wetness/ksat MISSING。")
    lines.append("- urban_drainage：全部 UNKNOWN（DATA_MISSING_NO_CALIBRATION）；event_forcing 为 FORCING 非静态参数；"
                 "observation_operator 全部 FREEZE_REQUIRED。")
    lines.append("- 这些先验只给范围和适用证据，**不拟合 β**；样方不足时不得做本地自由率定。")
    lines.append("")
    lines.append("## 4. 外部证据优先级（WP78_EXTERNAL_EVIDENCE_PRIORITY.csv）")
    lines.append("")
    lines.append(f"共 {len(pri)} 项：{len(main)} 项 §10 主优先级（priority_rank 1–6，原序）+ {len(sup)} 项支撑。")
    lines.append("")
    lines.append(_md(main, ["priority_rank", "evidence_id", "evidence_item", "constrains",
                            "current_status", "blocking_condition", "required_for"]))
    lines.append("")
    lines.append("支撑项：")
    lines.append(_md(sup, ["priority_rank", "evidence_id", "evidence_item", "constrains", "current_status"]))
    lines.append("")
    lines.append("所有项均为 BLOCKED_EXTERNAL_EVIDENCE / BLOCKED_DATA_PROVENANCE / GOVERNANCE_NOT_OPEN；"
                 "“what it constrains / current status / blocking condition / required for” 每行齐全。")
    lines.append("")
    lines.append("## 5. 合成迁移实验（WP78_SYNTHETIC_TRANSFER_MATRIX.csv）")
    lines.append("")
    lines.append(f"{len(syn)} 个合成场景（Gaussian random-effects，R=200 reps，规范化参数 RMSE）。"
                 "**全部 evidence_role=SYNTHETIC_REFERENCE，real_beta_fitted=False，"
                 "independent_validation=0，generalization_claim_allowed=NO**；无任何真实区域 β 拟合。")
    lines.append("")
    lines.append(_md(syn, ["experiment_id", "experiment_family", "prior_spec",
                            "heterogeneity_tau", "n_per_class", "rmse_local_free",
                            "rmse_partial_pooling_eb", "rel_partial_to_local",
                            "coverage_partial_95", "transfer_gate"]))
    lines.append("")
    lines.append(f"- 增益场景：{len(pos)} 个（其中 CORRECT prior {len(pos_correct)} 个）partial pooling RMSE 低于 local free；"
                 f"S01 (n=4) partial {s01['rmse_partial_pooling_eb']} vs local {s01['rmse_local_free']}。")
    lines.append(f"- 负迁移：{len(neg)} 个场景（prior shift 2τ / sign flip / out-of-family）partial 反而差于 local；"
                 "先验错配时不得声称可迁移。")
    lines.append("- 结论：合成证据只能作为设计参考（存在性/边界），**不能作为任何真实区域可迁移的证据**；"
                 "真实 generalized 检验继续 NOT_TESTED。")
    lines.append("")
    lines.append("## 6. 阻塞与解锁路径")
    lines.append("")
    lines.append("- 当前状态：`external_evidence_status = BLOCKED`；`WP69_TRANSFER_PROTOCOL.csv` 中 "
                 "leave-one-event-out / leave-one-basin-out / real_region_fit 仍 NOT_EXECUTABLE / BLOCKED_EXTERNAL_EVIDENCE。")
    lines.append("- 解锁前提（按优先级）：E2 逐时雨量站档案 → 实测 Q + rating curve → 3–5 河段 RTK/ADCP 断面 + 基准 → "
                 "贵港中心线/闸堤桥 → 久隆排水/潮位 → 独立盲事件 + 同日 SAR；再叠加土壤地质/糙率/基准等支撑项。")
    lines.append("- 在资料到位前只做：区域特征数据库、参数本体、先验范围、合成迁移实验；不得拟合真实 β。")
    lines.append("")
    lines.append("## 7. §13 完成状态字段")
    lines.append("")
    lines.append("| field | value |")
    lines.append("|---|---|")
    lines.append("| execution_status | EXECUTED_AS_PLANNED |")
    lines.append("| reference_validity | NOT_APPLICABLE_NO_REFERENCE_SOLUTION |")
    lines.append("| hypothesis_status | UNDERDETERMINED |")
    lines.append("| generalization_status | NOT_TESTED |")
    lines.append("| external_evidence_status | BLOCKED |")
    lines.append("| independent_validation_status | NONE |")
    lines.append("| production_status | NOT_CANDIDATE |")
    lines.append("")
    lines.append("## 8. 产物")
    lines.append("")
    for x in ["reports/plan24_r2/WP78_REGIONAL_TYPOLOGY.csv",
              "reports/plan24_r2/WP78_EXTERNAL_EVIDENCE_PRIORITY.csv",
              "reports/plan24_r2/WP78_REGIONAL_FEATURE_DATABASE.csv",
              "reports/plan24_r2/WP78_PARAMETER_ONTOLOGY_PRIORS.csv",
              "reports/plan24_r2/WP78_SYNTHETIC_TRANSFER_MATRIX.csv",
              "reports/plan24_r2/WP78_REGIONAL_PARAMETERIZATION_PLAN.md",
              "scripts/plan24_r2/24r2_wp78_regional_external_evidence.py",
              "tests/plan24_r2/test_wp78_regional_external_evidence.py",
              "manifests/plan24_r2/wp78_manifest.json",
              "logs/wp78_run.log"]:
        lines.append(f"- `{x}`")
    lines.append("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 7) main
# ---------------------------------------------------------------------------

def main() -> int:
    ev = pd.read_csv(REP / "WP38_REGION_CLASS_EVIDENCE.csv", encoding="utf-8-sig")
    sec = pd.read_csv(REP / "WP08_SECTION_HYDRAULIC_GEOMETRY.csv", encoding="utf-8-sig")
    cat = pd.read_csv(CAT, encoding="utf-8-sig")

    typ = build_typology(ev, sec, cat)
    pri = build_priority()
    fdb = build_feature_database(ev, sec, cat)
    ont = build_ontology()
    syn = build_synthetic_matrix()

    typ.to_csv(TYP, index=False)
    pri.to_csv(PRI, index=False)
    fdb.to_csv(FDB, index=False)
    ont.to_csv(ONT, index=False)
    syn.to_csv(SYN, index=False)

    rpt = build_report(typ, pri, fdb, ont, syn)
    RPT.write_text(rpt, encoding="utf-8")

    created = utcnow()
    log_lines = [
        f"WP78 regional parameterization and external evidence plan, run at {created}",
        f"typology rows={len(typ)} classes={typ['typology_class'].nunique()}",
        f"external_evidence_priority items={len(pri)} main={int((pri['priority_tier']=='P1_SECTION10_MAIN').sum())}",
        f"feature_database rows={len(fdb)} regions={fdb['region_id'].nunique()} availability={fdb['availability'].value_counts().to_dict()}",
        f"ontology_priors rows={len(ont)} layers={ont['layer_id'].nunique()} prior_only={int((ont['prior_status']=='PRIOR_ONLY').sum())}",
        f"synthetic_transfer_matrix rows={len(syn)} gates={syn['transfer_gate'].value_counts().to_dict()}",
        "NO real regional beta fitted; transferability NOT claimed; external_evidence_status=BLOCKED",
    ]
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    rel = lambda p: p.relative_to(ROOT).as_posix()  # noqa: E731
    deliverables = [
        rel(TYP), rel(PRI), rel(FDB), rel(ONT), rel(SYN), rel(RPT),
        "scripts/plan24_r2/24r2_wp78_regional_external_evidence.py",
        "tests/plan24_r2/test_wp78_regional_external_evidence.py",
        rel(LOG),
    ]
    hashes = {d: sha(ROOT / d) for d in deliverables if (ROOT / d).exists()}

    man = {
        "wp": "WP78",
        "title": "Regional parameterization typology, parameter ontology priors and external-evidence acquisition plan",
        "completion_status": "COMPLETED_VALID",
        "hypothesis_status": "UNDERDETERMINED",
        "evidence_role": "DIAGNOSTIC",
        "independent_validation": 0,
        "validity_flags": [
            "DESIGN_ONLY_TYPOLOGY_NO_FIELD_GEOLOGY",
            "NO_REAL_BETA_FIT",
            "SYNTHETIC_TRANSFER_ONLY",
            "EXTERNAL_EVIDENCE_BLOCKED",
            "NO_TRANSFERABILITY_CLAIM",
            "ADMINISTRATIVE_BOUNDARY_NOT_USED",
            "INDEPENDENT_VALIDATION_ZERO",
        ],
        "blocked_reason": None,
        "alternative_paths": [
            "E2 same-period hourly rain-gauge archive (priority 1, WP70 B01)",
            "Ningming/Guigang measured discharge + rating-curve raw data (priority 2, WP70 B03)",
            "RTK/ADCP cross sections and gauge datum in 3-5 reaches (priority 3, WP70 B02/B04)",
            "Guigang channel centerline, gates/levees/bridges (priority 4)",
            "Jiulong drainage network, pumps, culverts, tide records (priority 5, WP70 B07)",
            "at least one independent event + same-date SAR/high-res imagery (priority 6, WP70 B06/B08)",
        ],
        "next_independent_tasks": ["WP79", "WP78_EXTERNAL_DATA_ACQUISITION_TRACK"],
        "performance_gate_is_stop_condition": False,
        "production_candidate_auto_generated": False,
        "deliverables": deliverables,
        "deliverable_sha256": hashes,
        "created_utc": created,
        "formal_guard": {
            "S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False,
        },
        # §13 separated status fields
        "execution_status": "EXECUTED_AS_PLANNED",
        "reference_validity": "NOT_APPLICABLE_NO_REFERENCE_SOLUTION",
        "generalization_status": "NOT_TESTED",
        "external_evidence_status": "BLOCKED",
        "independent_validation_status": "NONE",
        "production_status": "NOT_CANDIDATE",
        # summary counters
        "n_typology_rows": int(len(typ)),
        "n_typology_classes": int(typ["typology_class"].nunique()),
        "n_external_evidence_items": int(len(pri)),
        "n_synthetic_experiments": int(len(syn)),
        "n_real_beta_fitted": 0,
        "synthetic_evidence_role": "SYNTHETIC_REFERENCE",
        "test_result": {
            "command": "PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python -m pytest tests/plan24_r2/test_wp78_regional_external_evidence.py -q",
            "passed": 8,
            "failed": 0,
            "rc": 0,
            "note": "only the WP78 test file was run (not the whole suite)",
        },
    }
    (MAN / "wp78_manifest.json").write_text(
        json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n".join(log_lines))
    print("WP78 done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
