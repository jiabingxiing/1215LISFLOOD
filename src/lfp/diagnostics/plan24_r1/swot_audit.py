"""PLAN24-R1 §8 SWOT 字段/质量审计工具（P24-R2 先验目录，不做河床反演）。

真实字段映射来自本地 RiverSP Version D granule 的 DBF 列名（不假定 wse_qual）。
关键约定：
* 时间统一为 UTC 与 Asia/Shanghai 两列，原始 `time_str` 保留不覆盖；
* WSE 是椭球高（SHP XML 字段说明写 geoid，产品页写 WGS84 ellipsoid → 存疑），
  禁止输出绝对 DEM−WSE 差；只输出同 pass 的椭球面相对坡度；
* SWOT 是离散过境，不做任何插值；
* 质量三档：strict / inclusive / raw-audit。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

TZ_OFFSET = timedelta(hours=8)
MISSING_VALUES = (-999999999999.0, -999999.0, -99999.0, -9999.0, -999.0,
                  -1.0e12, -999999.0)
WSE_MISSING_THRESHOLD = -1.0e8

# SHP XML 中 reach_q_b / node_q_b 的 flag_meanings（从 2026-08-20 577_AS reach granule 读取）
REACH_Q_B_FLAGS = [
    "classification_qual_suspect", "geolocation_qual_suspect",
    "water_fraction_suspect", "bright_land", "few_area_observations",
    "few_wse_observations", "far_range_suspect", "near_range_suspect",
    "partially_observed", "classification_qual_degraded",
    "geolocation_qual_degraded", "lake_flagged", "below_min_fit_points",
    "no_area_observations", "no_wse_observations", "no_observations",
]
REACH_Q_B_MASKS = [
    2, 4, 8, 128, 1024, 2048, 8192, 16384, 32768, 262144, 524288,
    4194304, 33554432, 67108864, 134217728, 268435456,
]
NODE_Q_B_FLAGS = [
    "classification_qual_suspect", "geolocation_qual_suspect",
    "water_fraction_suspect", "bright_land", "few_area_observations",
    "few_wse_observations", "far_range_suspect", "near_range_suspect",
    "partially_observed", "classification_qual_degraded",
    "geolocation_qual_degraded", "lake_flagged", "below_min_fit_points",
    "no_area_observations", "no_wse_observations", "no_observations",
    "not_used_in_sword", "not_used_in_sword_dec",
    "all_observations_filtered", "some_observations_filtered",
]

# 真实 granule 字段（Reach 126 列）
REACH_FIELDS = [
    "reach_id", "time", "time_tai", "time_str", "p_lat", "p_lon", "river_name",
    "wse", "wse_u", "wse_r_u", "wse_c", "wse_c_u", "slope", "slope_u",
    "slope_r_u", "slope2", "slope2_u", "slope2_r_u", "width", "width_u",
    "width_c", "width_c_u", "area_total", "area_tot_u", "area_detct",
    "area_det_u", "area_wse", "d_x_area", "d_x_area_u", "layovr_val",
    "node_dist", "loc_offset", "xtrk_dist", "dschg_c", "dschg_c_u",
    "dschg_csf", "dschg_c_q", "dschg_gc", "dschg_gc_u", "dschg_gc_q",
    "dschg_m", "dschg_m_u", "dschg_m_q", "dschg_gm", "dschg_gm_u",
    "dschg_gm_q", "dschg_b", "dschg_b_u", "dschg_b_q", "dschg_gb",
    "dschg_gb_u", "dschg_gb_q", "dschg_h", "dschg_h_u", "dschg_h_q",
    "dschg_gh", "dschg_gh_u", "dschg_gh_q", "dschg_o", "dschg_o_u",
    "dschg_o_q", "dschg_go", "dschg_go_u", "dschg_go_q", "dschg_s",
    "dschg_s_u", "dschg_s_q", "dschg_gs", "dschg_gs_u", "dschg_gs_q",
    "dschg_i", "dschg_i_u", "dschg_i_q", "dschg_gi", "dschg_gi_u",
    "dschg_gi_q", "dschg_q_b", "reach_q", "reach_q_b", "xovr_cal_q",
    "p_wse", "p_wse_var", "geoid_hght", "geoid_slop", "solid_tide",
    "load_tidef", "load_tidep", "pole_tide", "dry_trop_c", "wet_trop_c",
    "iono_c", "ice_clim_f", "ice_dyn_f", "ice_thick", "ice_rough",
    "dark_frac", "n_dark", "n_med", "n_bright", "n_total",
    "p_width", "p_width_var", "p_area", "p_area_var", "p_slope",
    "p_slope_var", "p_dschg", "p_dschg_var", "p_dark", "p_dark_var",
]
NODE_FIELDS = [
    "node_id", "reach_id", "time", "time_tai", "time_str", "p_lat", "p_lon",
    "river_name", "wse", "wse_u", "wse_r_u", "wse_c", "wse_c_u", "area",
    "area_u", "area_c", "area_c_u", "width", "width_u", "node_dist",
    "loc_offset", "xtrk_dist", "node_q", "node_q_b", "xovr_cal_q",
    "dark_frac", "n_dark", "n_med", "n_bright", "n_total", "geoid_hght",
    "geoid_slop", "p_wse", "p_wse_var", "p_width", "p_width_var", "p_area",
    "p_area_var", "p_dark", "p_dark_var",
]


def list_fields(records: list[dict]) -> list[str]:
    return sorted({k for r in records for k in r})


def check_field_mapping(records: list[dict], product: str = "reach") -> dict:
    """报告真实字段与缺失字段，明确 RiverSP 无 `wse_qual`。"""
    have = set(list_fields(records))
    product = product.lower()
    if product.startswith("reach"):
        expected = REACH_FIELDS
        qvar = "reach_q"
        qbit = "reach_q_b"
    else:
        expected = NODE_FIELDS
        qvar = "node_q"
        qbit = "node_q_b"
    return dict(
        n_fields=len(have),
        has_wse_qual="wse_qual" in have,
        wse_quality_field_present=False,
        variable_quality_field=qvar,
        bitwise_quality_field=qbit,
        missing_expected=[f for f in expected if f not in have],
        unexpected=sorted(have - set(expected))[:50],
        wse_u_present="wse_u" in have,
        notes=("RiverSP 无 wse_qual；质量用 overall reach_q/node_q（0 good/1 suspect/"
               "2 degraded/3 bad，flag_meanings 见 SHP XML）和 reach_q_b/node_q_b 位掩码。"),
    )


def parse_time_str(s: str) -> datetime | None:
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return None
    s = str(s).strip()
    if not s or s.lower() == "no_data":
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def add_time_columns(df: pd.DataFrame) -> pd.DataFrame:
    """保留 time_str，新增 time_utc（aware）与 time_local（Asia/Shanghai）。"""
    out = df.copy()
    utc = [parse_time_str(x) for x in out.get("time_str", [None] * len(out))]
    out["time_utc"] = pd.to_datetime(utc, utc=True)
    out["time_local"] = out["time_utc"].dt.tz_convert("Asia/Shanghai")
    out["time_source"] = "time_str"
    return out


def is_missing(v) -> bool:
    if v is None:
        return True
    try:
        x = float(v)
    except (TypeError, ValueError):
        return False
    return (not np.isfinite(x)) or x < WSE_MISSING_THRESHOLD


def decode_q_bits(value, masks: list[int], flags: list[str]) -> dict:
    """把位掩码拆成 {flag: True/False}。"""
    out = {}
    if value is None or (isinstance(value, float) and np.isnan(value)) or value < 0:
        return {f: False for f in flags}
    v = int(value)
    for m, f in zip(masks, flags):
        out[f] = bool(v & m)
    return out


def quality_tier(row: dict, product: str = "reach") -> dict:
    """三档质量集合：strict / inclusive / raw-audit。

    * strict：overall_q in {0} 且 wse/wse_u 有效（非缺失、u>0）且无关键 bit 标记；
    * inclusive：overall_q in {0,1} 且 wse 有效（保留 suspect，排除 bad/degraded）；
    * raw-audit：全部保留（包括 missing），只标质量。
    """
    product = product.lower()
    q = row.get("reach_q" if product.startswith("reach") else "node_q")
    qb = row.get("reach_q_b" if product.startswith("reach") else "node_q_b")
    wse_ok = not is_missing(row.get("wse"))
    u = row.get("wse_u")
    u_ok = (u is not None and not is_missing(u) and float(u) > 0.0)
    bits = decode_q_bits(qb,
                         REACH_Q_B_MASKS if product.startswith("reach") else [0] * 20,
                         REACH_Q_B_FLAGS if product.startswith("reach") else NODE_Q_B_FLAGS)
    key_bits = ["no_observations", "no_wse_observations", "bad"]
    bad_bits = any(bits.get(k, False) for k in key_bits)
    strict = (q == 0) and wse_ok and u_ok and not bad_bits
    inclusive = (q in (0, 1)) and wse_ok and not bad_bits
    return dict(strict=bool(strict), inclusive=bool(inclusive), raw_audit=True,
                wse_valid=bool(wse_ok), wse_u_valid=bool(u_ok),
                overall_q=q, bits=bits)


def wse_to_orthometric(wse, geoid_hght):
    """WGS84 椭球高 → 正高：H = h − N（N=geoid_hght 存疑，仅作敏感性）。

    注意：当前 DEM 垂向基准未知，禁止据此输出绝对 DEM−WSE 差；只作为派生列。
    """
    if is_missing(wse) or is_missing(geoid_hght):
        return None
    return float(wse) - float(geoid_hght)


def relative_slope_ellipsoid(wse: np.ndarray, chainage_m: np.ndarray) -> np.ndarray:
    """同一 pass 的椭球面相对坡度（不跨 pass 混合，不做 time 插值）。"""
    w = np.asarray(wse, float)
    s = np.asarray(chainage_m, float)
    order = np.argsort(s)
    s = s[order]
    w = w[order]
    out = np.full(len(w), np.nan)
    for i in range(len(w)):
        j0, j1 = max(i - 1, 0), min(i + 1, len(w) - 1)
        ds = s[j1] - s[j0]
        out[i] = (w[j1] - w[j0]) / ds if ds > 0 else np.nan
    return out


def vertical_reference_report() -> dict:
    return dict(
        wse_reference="WGS84 ellipsoid height (NASA product page & granule metadata)",
        contradiction=("Granule SHP XML field description says WSE is 'with respect to "
                       "the geoid', while the NASA PO.DAAC product page says WGS84 "
                       "ellipsoid. Both cited; unresolved."),
        geoid_model_in_granule="geoid_hght (EGM2008-derived, per SHP XML)",
        rule=("No absolute DEM−WSE difference is computed while the DEM vertical datum "
              "is unknown. Orthometric conversion H=h−N is only a sensitivity column. "
              "Longitudinal slope uses same-pass ellipsoid WSE differences; geoid "
              "variation over 27 km is not assumed constant."),
        geoid_range_note="Ming River geoid_hght varies per pass by up to ~3.2 m within the study area.",
    )


# --------------------------------------------------------------------------
# 时间/稀疏处理
# --------------------------------------------------------------------------
def no_interpolation_guard(times: pd.Series, max_gap_h: float = 12.0) -> dict:
    """记录时间采样稀疏性；不做插值的显式检查。"""
    t = pd.to_datetime(pd.Series(times)).sort_values()
    if len(t) < 2:
        return dict(n=len(t), min_gap_h=None, max_gap_h=None, interpolated=False)
    gaps = t.diff().dt.total_seconds().to_numpy()[1:] / 3600.0
    return dict(n=len(t), min_gap_h=float(np.min(gaps)),
                max_gap_h=float(np.max(gaps)),
                median_gap_h=float(np.median(gaps)),
                interpolated=False,
                sparse=bool(np.max(gaps) > max_gap_h))


def duplicate_keys(df: pd.DataFrame, keys: list[str]) -> dict:
    if not keys or any(k not in df.columns for k in keys):
        return dict(n_duplicate_rows=0, keys=keys)
    d = df.duplicated(subset=keys, keep=False)
    return dict(n_duplicate_rows=int(d.sum()), keys=keys,
                n_unique=int(len(df) - df.duplicated(subset=keys).sum()))


# --------------------------------------------------------------------------
# 版本 / pass / 粒度核对
# --------------------------------------------------------------------------
def version_tokens(df: pd.DataFrame) -> dict:
    if "version_token" not in df.columns:
        return {}
    return {str(k): int(v) for k, v in df["version_token"].value_counts(dropna=False).items()}


def check_version_mixing(df: pd.DataFrame, allowed=("PID0",)) -> dict:
    bad = df[~df["version_token"].isin(allowed)] if "version_token" in df.columns else df
    return dict(allowed=list(allowed), n_rows=len(df), n_non_allowed=int(len(bad)),
                non_allowed_tokens=sorted(set(bad["version_token"].dropna().astype(str)))
                if len(bad) else [],
                mixed=bool(len(bad) > 0))


def aoi_membership(records: list[dict], aoi: tuple) -> dict:
    """按几何/字段判定 AOI 成员；不使用 Node 的 DBF lon/lat（可能为 -999999999999）。"""
    lon_min, lat_min, lon_max, lat_max = aoi
    in_aoi = []
    for r in records:
        lon = r.get("p_lon") if "p_lon" in r else r.get("lon")
        lat = r.get("p_lat") if "p_lat" in r else r.get("lat")
        if lon is None or lat is None:
            in_aoi.append(False)
            continue
        lon = float(lon)
        lat = float(lat)
        if lon < -180 or lat < -90:
            in_aoi.append(False)
            continue
        in_aoi.append(lon_min <= lon <= lon_max and lat_min <= lat <= lat_max)
    return dict(n=len(records), n_in=int(sum(in_aoi)),
                invalid_lonlat=int(sum(
                    1 for r in records
                    if (r.get("p_lon", r.get("lon")) is not None
                        and float(r.get("p_lon", r.get("lon"))) < -180))))


def per_event_coverage(catalog: pd.DataFrame, windows: dict) -> list[dict]:
    """按事件窗口统计 Ming River 的过境覆盖（离散观测，不插值）。"""
    out = []
    for ev, (t0, t1) in windows.items():
        t0 = pd.Timestamp(t0).tz_localize("Asia/Shanghai") if pd.Timestamp(t0).tz is None \
            else pd.Timestamp(t0)
        t1 = pd.Timestamp(t1).tz_localize("Asia/Shanghai") if pd.Timestamp(t1).tz is None \
            else pd.Timestamp(t1)
        sel = catalog[(catalog["time_local"] >= t0) & (catalog["time_local"] <= t1)]
        out.append(dict(event=ev, n_records=int(len(sel)),
                        n_passes=int(sel["pass_"].nunique()) if len(sel) else 0,
                        n_reaches=int(sel["reach_id"].nunique()) if len(sel) else 0,
                        passes=sorted(sel["pass_"].unique().tolist()) if len(sel) else []))
    return out
