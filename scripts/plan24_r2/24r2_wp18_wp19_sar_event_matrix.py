#!/usr/bin/env python3
"""WP18-A / WP18-B SAR 观测算子契约 + WP19 三案例事件—站点—影像验证矩阵。

只读：从既有 catalog/审计表汇总，不重算 SAR 掩膜、不读大栅格、不跑模型。
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def scene_catalog() -> list[dict]:
    # 值来自 data/catalog/s1_compare.json / guigang_s1_validation.json / P24R1-05 报告
    rows = [
        dict(scene_id="sar_s1_guigang_20240912", site="guigang", sensor="Sentinel-1A",
             date_label="2024-09-12T10:42:22Z", time_precision="second (SAFE manifest startTime)",
             utc_start="2024-09-12T10:42:22Z", utc_stop="2024-09-12T10:42:47Z",
             local_start="2024-09-12 18:42:22 +08", orbit_direction="ASCENDING",
             orbit_absolute=55631, relative_orbit=84, polarisation="VV+VH",
             incidence_angle_mid_deg=39.17, aoi_coverage_frac=0.743,
             valid_footprint_km2=510.95, valid_footprint_cells=51095,
             obs_water_km2_in_footprint=11.29, threshold_db=-17.0,
             water_semantics="total water mask (-17 dB)"),
        dict(scene_id="sar_s1_guigang_20240905", site="guigang", sensor="Sentinel-1A",
             date_label="2024-09-05T10:50:22Z", time_precision="second (SAFE manifest startTime)",
             utc_start="2024-09-05T10:50:22Z", utc_stop="2024-09-05T10:50:47Z",
             local_start="2024-09-05 18:50:22 +08", orbit_direction="ASCENDING",
             orbit_absolute=55529, relative_orbit=157, polarisation="VV+VH",
             incidence_angle_mid_deg=None, aoi_coverage_frac=0.578,
             valid_footprint_km2=None, valid_footprint_cells=None,
             obs_water_km2_in_footprint=None, threshold_db=-17.0,
             water_semantics="total water mask (-17 dB) — 事件前常水参照"),
        dict(scene_id="sar_s1_jiulong_20240917", site="jiulong", sensor="Sentinel-1A",
             date_label="2024-09-17T10:50:23Z", time_precision="second (SAFE manifest startTime)",
             utc_start="2024-09-17T10:50:23Z", utc_stop="2024-09-17T10:50:48Z",
             local_start="2024-09-17 18:50:23 +08", orbit_direction="ASCENDING",
             orbit_absolute=55704, relative_orbit=157, polarisation="VV+VH",
             incidence_angle_mid_deg=None, aoi_coverage_frac=1.0,
             valid_footprint_km2=None, valid_footprint_cells=None,
             obs_water_km2_in_footprint=None, threshold_db=-17.0,
             water_semantics="total water mask — 弱退水/结构诊断（非洪峰验证）"),
        dict(scene_id="sar_s1_jiulong_20240905", site="jiulong", sensor="Sentinel-1A",
             date_label="2024-09-05T10:50:22Z", time_precision="second (SAFE manifest startTime)",
             utc_start="2024-09-05T10:50:22Z", utc_stop="2024-09-05T10:50:47Z",
             local_start="2024-09-05 18:50:22 +08", orbit_direction="ASCENDING",
             orbit_absolute=55529, relative_orbit=157, polarisation="VV+VH",
             incidence_angle_mid_deg=None, aoi_coverage_frac=1.0,
             valid_footprint_km2=None, valid_footprint_cells=None,
             obs_water_km2_in_footprint=None, threshold_db=-17.0,
             water_semantics="total water mask — 事件前常水参照"),
        dict(scene_id="sar_s1_ningming_20240910", site="ningming", sensor="Sentinel-1A",
             date_label="2024-09-10T10:58:33Z", time_precision="second (SAFE manifest startTime)",
             utc_start="2024-09-10T10:58:33Z", utc_stop="2024-09-10T10:58:58Z",
             local_start="2024-09-10 18:58:33 +08", orbit_direction="ASCENDING",
             orbit_absolute=55602, relative_orbit=55, polarisation="VV+VH",
             incidence_angle_mid_deg=None, aoi_coverage_frac=1.0,
             valid_footprint_km2=None, valid_footprint_cells=None,
             obs_water_km2_in_footprint=44.28, threshold_db=-17.0,
             water_semantics="total water mask — 2024-09 历史景（非 2026-08）"),
        dict(scene_id="sar_s1_ningming_20240912", site="ningming", sensor="Sentinel-1A",
             date_label="2024-09-12T22:50:45Z", time_precision="second (SAFE manifest startTime)",
             utc_start="2024-09-12T22:50:45Z", utc_stop="2024-09-12T22:51:14Z",
             local_start="2024-09-13 06:50:45 +08", orbit_direction="DESCENDING",
             orbit_absolute=55638, relative_orbit=91, polarisation="VV+VH",
             incidence_angle_mid_deg=None, aoi_coverage_frac=1.0,
             valid_footprint_km2=None, valid_footprint_cells=None,
             obs_water_km2_in_footprint=19.08, threshold_db=-17.0,
             water_semantics="total water mask — 2024-09 历史景（非 2026-08）"),
        dict(scene_id="gf3_ningming_20260806", site="ningming", sensor="GF-3",
             date_label="2026-08-06 (date only)", time_precision="date_only (no acquisition time)",
             utc_start=None, utc_stop=None, local_start=None, orbit_direction="UNKNOWN",
             orbit_absolute=None, relative_orbit=None, polarisation="UNKNOWN",
             incidence_angle_mid_deg=None, aoi_coverage_frac=None,
             valid_footprint_km2=None, valid_footprint_cells=None,
             obs_water_km2_in_footprint=48.41,
             threshold_db=None,
             water_semantics="水体掩膜（threshold primary DN<=20; 阈值敏感性 DN 10/20/40）— 基准"),
        dict(scene_id="gf3_ningming_20260824", site="ningming", sensor="GF-3",
             date_label="2026-08-24 (date only)", time_precision="date_only (±6 h stated assumption, NOT measurement)",
             utc_start=None, utc_stop=None, local_start=None, orbit_direction="UNKNOWN",
             orbit_absolute=None, relative_orbit=None, polarisation="UNKNOWN",
             incidence_angle_mid_deg=None, aoi_coverage_frac=None,
             valid_footprint_km2=None, valid_footprint_cells=None,
             obs_water_km2_in_footprint=90.15,
             threshold_db=None,
             water_semantics="NEW water (新增淹没) 语义 — 不是总水体；new_water 65.21 km2 @primary；valid_common 2758.27 km2"),
    ]
    fields = list(rows[0].keys())
    with open(REP / "WP18_SAR_SCENE_CATALOG.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    return rows


def metric_contract() -> list[dict]:
    rows = [
        ("TP", "true positive: observed water & simulated wet", "obs_water & sim_wet & valid", "—",
         "only valid intersection cells", "valid = valid observation mask ∩ footprint ∩ model AOI ∩ valid terrain/model mask"),
        ("FP", "false positive: simulated wet & observed not water", "sim_wet & ~obs_water & valid", "—",
         "only valid intersection cells", "never count outside footprint/nodata as FP"),
        ("FN", "false negative: observed water & simulated dry", "obs_water & ~sim_wet & valid", "—",
         "only valid intersection cells", ""),
        ("TN", "true negative: simulated dry & observed not water", "~sim_wet & ~obs_water & valid", "—",
         "only valid intersection cells", "NoData/shadow/layover/unknown ARE NOT dry and NOT TN"),
        ("CSI", "critical success index", "TP", "TP+FP+FN", "valid intersection", ""),
        ("IoU", "intersection over union", "TP", "TP+FP+FN", "valid intersection", "same as CSI for binary water"),
        ("POD", "probability of detection", "TP", "TP+FN", "valid intersection", ""),
        ("FAR", "false alarm ratio", "FP", "TP+FP", "valid intersection", ""),
        ("Precision", "precision", "TP", "TP+FP", "valid intersection", ""),
        ("F1", "F1 score", "2*TP", "2*TP+FP+FN", "valid intersection", ""),
        ("area_bias", "area bias (area_sim - area_obs)/area_obs", "area_sim_in_footprint - area_obs", "area_obs",
         "only area_sim_in_footprint, not area_sim whole domain", "must use in-footprint area"),
        ("boundary_distance", "mean boundary distance and tolerance hit rate", "—", "—", "valid intersection",
         "report boundary-distance distribution; tolerance must be pre-registered"),
        ("FSS", "fractional skill score / neighbourhood CSI", "—", "—", "valid intersection",
         "report only as auxiliary, not for threshold choice"),
        ("threshold_curve", "threshold sensitivity curve −19 to −15 dB", "—", "—", "valid intersection",
         "report whole curve/range; never pick max-CSI threshold as independent"),
        ("imaging_time_uncertainty", "range over model snapshots within time uncertainty (±6 h for GF-3)",
         "—", "—", "—", "report metric range; must not search max-CSI snapshot"),
        ("valid_coverage", "valid coverage fraction of AOI", "valid cells", "AOI cells", "—", ""),
        ("stratified", "land-cover / terrain stratified metrics", "—", "—", "valid intersection",
         "vegetation and urban separately reported as observable/uncertain"),
        ("block_bootstrap_CI", "spatial-block bootstrap CI", "—", "—", "valid intersection",
         "block by spatial blocks; never treat pixels as independent samples"),
    ]
    out = [dict(metric_id=a, definition=b, numerator=c, denominator=d, domain=e, notes=f)
           for a, b, c, d, e, f in rows]
    with open(REP / "WP18_SAR_METRIC_CONTRACT.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    return out


def event_matrix() -> list[dict]:
    """WP19 三案例事件—站点—影像验证矩阵（逐事件逐观测）。"""
    rows = []

    def add(**kw):
        base = dict(matrix_id=f"M{len(rows)+1:03d}", event_id=None, site=None, observation_type=None,
                    observation_id=None, variable=None, window_utc=None, time_precision=None,
                    spatial_extent=None, role=None, evidence_level=None, used_in=None,
                    quality=None, restriction=None)
        base.update(kw); rows.append(base)

    # ---- E2 2026-07 (宁明) ----
    add(event_id="E2_2026-07", site="ningming", observation_type="gauge",
        observation_id="e2_80703500_d_20260703_20260710", variable="discharge",
        window_utc="2026-07-02T16:00Z..2026-07-10T15:00Z", time_precision="hourly",
        spatial_extent="那堪站（边界）", role="BOUNDARY_CONSTRAINT", evidence_level="OBSERVED",
        used_in="E2 上游边界 QVAR", quality="QC 0 缺测 240 条", restriction="边界站")
    add(event_id="E2_2026-07", site="ningming", observation_type="gauge",
        observation_id="e2_80702200_d_20260703_20260710", variable="discharge",
        window_utc="2026-07-02T16:00Z..2026-07-10T15:00Z", time_precision="hourly",
        spatial_extent="龙州站（西边界）", role="BOUNDARY_CONSTRAINT", evidence_level="OBSERVED",
        used_in="E2 西边界 QVAR", quality="0 缺测", restriction="边界站")
    add(event_id="E2_2026-07", site="ningming", observation_type="gauge",
        observation_id="e2_80704100_w_20260703_20260710", variable="water_level",
        window_utc="2026-07-02T16:00Z..2026-07-10T15:00Z", time_precision="hourly",
        spatial_extent="宁明县城站（validation_primary）", role="CALIBRATION_TARGET",
        evidence_level="OBSERVED", used_in="E2 过程验证（校准）", quality="192 点",
        restriction="E2 已用于率定/过程验证，不得称独立验证；垂向 G7 未闭合→相对指标")
    add(event_id="E2_2026-07", site="ningming", observation_type="gauge",
        observation_id="e2_80704000_w_20260703_20260710", variable="water_level",
        window_utc="2026-07-02T16:00Z..2026-07-10T15:00Z", time_precision="hourly",
        spatial_extent="宁明站（validation_secondary）", role="CALIBRATION_TARGET",
        evidence_level="OBSERVED", used_in="E2 过程验证（校准）", quality="191 点",
        restriction="同上")
    add(event_id="E2_2026-07", site="ningming", observation_type="gauge",
        observation_id="e2_80703400_z_20260703_20260710", variable="water_level",
        window_utc="2026-07-02T16:00Z..2026-07-10T15:00Z", time_precision="hourly",
        spatial_extent="在妙（参考）", role="BACKGROUND", evidence_level="BACKGROUND",
        used_in="area_scaling 候选（未启用）", quality="—", restriction="参考站")
    add(event_id="E2_2026-07", site="ningming", observation_type="rainfall",
        observation_id="forcing_E2_imerg_rain", variable="rainfall",
        window_utc="2026-06-30T16:00Z..2026-07-12T16:00Z", time_precision="hourly (from half-hour)",
        spatial_extent="AOI 6×10 IMERG cells", role="FORCING", evidence_level="FORCING",
        used_in="E2 C0 net_rain.rain", quality="WP17: 旧求和 2× 高估（见 WP17）",
        restriction="WP17 PROPAGATED_TO_OFFICIAL_E2；非观测真值")
    add(event_id="E2_2026-07", site="ningming", observation_type="rainfall",
        observation_id="forcing_E2_era5_rain", variable="rainfall",
        window_utc="2026-07-01T00:00+08..2026-07-13 00:00+08", time_precision="hourly",
        spatial_extent="12 点 ERA5 再分析", role="FORCING", evidence_level="FORCING",
        used_in="E2 对照", quality="再分析，非观测", restriction="非独立验证")
    add(event_id="E2_2026-07", site="ningming", observation_type="SAR",
        observation_id="none_2026_07", variable="sar_water_mask",
        window_utc="—", time_precision="—", spatial_extent="—", role="INVALID_OR_EXCLUDED",
        evidence_level="—", used_in="—", quality="无 2026-07 同期 SAR",
        restriction="无观测；不得用 2024 S1 或 2026-08 GF3 代替")

    # ---- E1 2026-08 (宁明) ----
    add(event_id="E1_2026-08", site="ningming", observation_type="gauge",
        observation_id="e1_80704000_d_20260820_20260827", variable="discharge",
        window_utc="2026-08-19T16:00Z..2026-08-26T15:00Z", time_precision="hourly",
        spatial_extent="宁明站（E1 上游边界）", role="BOUNDARY_CONSTRAINT",
        evidence_level="SHADOW_DIAGNOSTIC", used_in="E1 影子", quality="288 点",
        restriction="E1 仅 shadow；allow_e1_execution=false")
    add(event_id="E1_2026-08", site="ningming", observation_type="gauge",
        observation_id="e1_80704100_w_20260820_20260827", variable="water_level",
        window_utc="2026-08-19T16:00Z..2026-08-26T15:00Z", time_precision="hourly",
        spatial_extent="宁明县城站", role="CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC",
        evidence_level="SHADOW_DIAGNOSTIC", used_in="E1 影子", quality="—",
        restriction="E1 只影子诊断")
    add(event_id="E1_2026-08", site="ningming", observation_type="SAR",
        observation_id="sar_gf3_ningming_20260806_water", variable="sar_water_mask",
        window_utc="2026-08-06 (date only)", time_precision="date_only",
        spatial_extent="GF-3 宁明 8/6", role="SPATIAL_DIAGNOSTIC",
        evidence_level="DIAGNOSTIC", used_in="E1 GF-3 时间窗诊断",
        quality="threshold sensitivity 10/20/40; 无元数据", restriction="日期级 ±6h 假设；非总水体")
    add(event_id="E1_2026-08", site="ningming", observation_type="SAR",
        observation_id="sar_gf3_ningming_20260824_water", variable="sar_water_mask",
        window_utc="2026-08-24 (date only)", time_precision="date_only",
        spatial_extent="GF-3 宁明 8/24", role="SPATIAL_DIAGNOSTIC",
        evidence_level="DIAGNOSTIC", used_in="E1 GF-3 时间窗诊断",
        quality="新增淹没语义 (new water 65.21 km2 primary), valid_common 2758.27 km2",
        restriction="不是总水体；日期级 ±6h；不得当独立验证")

    # ---- 贵港 2024-09 ----
    add(event_id="GUIGANG_2024-09", site="guigang", observation_type="gauge",
        observation_id="guigang_80701600_q_20240912_1400", variable="discharge",
        window_utc="2024-09-12T06:00Z", time_precision="snapshot (1 点)",
        spatial_extent="贵港水文站 80701600", role="BOUNDARY_CONSTRAINT",
        evidence_level="HYDROLOGICAL_BULLETIN_REPORTED", used_in="Guigang B1 边界锚点",
        quality="10500 m3/s；公开报道转引；无评级曲线；uncertainty null",
        restriction="Q_PROVENANCE_INSUFFICIENT；非直接测验")
    add(event_id="GUIGANG_2024-09", site="guigang", observation_type="gauge",
        observation_id="guigang_80701600_z_20240912_1400", variable="water_level",
        window_utc="2024-09-12T06:00Z", time_precision="snapshot (1 点)",
        spatial_extent="贵港水文站 80701600", role="CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC",
        evidence_level="HYDROLOGICAL_BULLETIN_REPORTED", used_in="Guigang 条件性诊断",
        quality="43.09 m；同站；无垂向基准", restriction="非独立；垂向 G7 未闭合")
    add(event_id="GUIGANG_2024-09", site="guigang", observation_type="gauge",
        observation_id="guigang_80701600_z_20240914_0500", variable="water_level",
        window_utc="2024-09-13T21:00Z", time_precision="snapshot (1 点)",
        spatial_extent="贵港水文站 80701600", role="CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC",
        evidence_level="HYDROLOGICAL_BULLETIN_REPORTED", used_in="Guigang 条件性诊断",
        quality="44.00 m 官方洪峰", restriction="非独立")
    add(event_id="GUIGANG_2024-09", site="guigang", observation_type="gauge",
        observation_id="guigang_80700200_q_20240912_1930", variable="discharge",
        window_utc="2024-09-12T11:30Z", time_precision="snapshot",
        spatial_extent="南宁水文站 80700200（域外）", role="FORCING",
        evidence_level="HYDROLOGICAL_BULLETIN_REPORTED", used_in="驱动锚定",
        quality="11900 m3/s", restriction="in_model_domain=false; exclude_from_validation=true")
    add(event_id="GUIGANG_2024-09", site="guigang", observation_type="SAR",
        observation_id="sar_s1_guigang_20240912", variable="sar_water_mask",
        window_utc="2024-09-12T10:42:22Z", time_precision="second (SAFE manifest)",
        spatial_extent="S1 足迹 ∩ 模型 AOI：510.95 km2 (20.6% 域)", role="SPATIAL_DIAGNOSTIC",
        evidence_level="DIAGNOSTIC", used_in="Guigang S1 诊断",
        quality="valid_footprint 51095 cells; obs_water 11.29 km2; -17 dB; G17 漏提",
        restriction="只在 footprint 内算；阈值 −19..−15 敏感；不得选最优阈值")
    add(event_id="GUIGANG_2024-09", site="guigang", observation_type="SAR",
        observation_id="sar_s1_guigang_20240905", variable="sar_water_mask",
        window_utc="2024-09-05T10:50:22Z", time_precision="second (SAFE manifest)",
        spatial_extent="S1 视野 AOI coverage 0.578", role="BACKGROUND",
        evidence_level="BACKGROUND", used_in="事件前常水参照", quality="—",
        restriction="参照景，不用于评分")
    add(event_id="GUIGANG_2024-09", site="guigang", observation_type="rainfall",
        observation_id="forcing_guigang_era5_rain", variable="rainfall",
        window_utc="2024-09-03..2024-09-16", time_precision="hourly",
        spatial_extent="ERA5 市区锚点", role="FORCING", evidence_level="FORCING",
        used_in="Guigang 毛雨", quality="135.50 mm", restriction="ERA5，非 IMERG，不受 WP17 影响")

    # ---- 久隆 2024-09 ----
    add(event_id="JIULONG_2024-09", site="jiulong", observation_type="gauge",
        observation_id="none_jiulong_dynamic_gauge", variable="water_level",
        window_utc="—", time_precision="—", spatial_extent="—", role="INVALID_OR_EXCLUDED",
        evidence_level="—", used_in="—", quality="2024 事件无可用动态水文站过程",
        restriction="2026 久隆站观测不得混入 2024 事件")
    add(event_id="JIULONG_2024-09", site="jiulong", observation_type="SAR",
        observation_id="sar_s1_jiulong_20240917", variable="sar_water_mask",
        window_utc="2024-09-17T10:50:23Z", time_precision="second (SAFE manifest)",
        spatial_extent="S1 久隆 AOI coverage 1.0", role="SPATIAL_DIAGNOSTIC",
        evidence_level="DIAGNOSTIC", used_in="退水方向/结构诊断",
        quality="—", restriction="弱退水诊断，不称洪峰验证")
    add(event_id="JIULONG_2024-09", site="jiulong", observation_type="SAR",
        observation_id="sar_s1_jiulong_20240905", variable="sar_water_mask",
        window_utc="2024-09-05T10:50:22Z", time_precision="second (SAFE manifest)",
        spatial_extent="S1 久隆 AOI coverage 1.0", role="BACKGROUND",
        evidence_level="BACKGROUND", used_in="事件前常水参照", quality="—", restriction="—")
    add(event_id="JIULONG_2024-09", site="jiulong", observation_type="rainfall",
        observation_id="forcing_jiulong_era5_rain", variable="rainfall",
        window_utc="2024-09", time_precision="hourly", spatial_extent="ERA5 锚点",
        role="FORCING", evidence_level="FORCING", used_in="久隆雨",
        quality="—", restriction="ERA5，非 IMERG")

    # ---- E3 未开放 ----
    add(event_id="E3_BLIND", site="—", observation_type="none",
        observation_id="E3_NOT_OPEN", variable="—", window_utc="—", time_precision="—",
        spatial_extent="—", role="INDEPENDENT_VALIDATION", evidence_level="NOT_OPEN",
        used_in="—", quality="—", restriction="E3 未开放；仅预注册，不向校准 Agent 开放")
    fields = list(rows[0].keys())
    with open(REP / "event_site_validation_matrix.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    return rows


def main() -> int:
    sc = scene_catalog(); mc = metric_contract(); em = event_matrix()
    print("WP18/19 done", len(sc), len(mc), len(em))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
